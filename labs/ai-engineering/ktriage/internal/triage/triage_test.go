package triage

import (
	"context"
	"errors"
	"io"
	"os"
	"strings"
	"testing"

	"example.com/ktriage/internal/llm"
)

const input = `2026-09-23T09:41:07Z Warning BackOff pod/checkout-6d8f9c7b5d-x2x9k -n shop x62: Back-off restarting failed container checkout
`

// scripted returns canned replies in order and records every request.
type scripted struct {
	replies []llm.Reply
	got     []llm.Request
}

func (s *scripted) Complete(_ context.Context, req llm.Request) (llm.Reply, error) {
	s.got = append(s.got, req)
	if len(s.got) > len(s.replies) {
		return llm.Reply{}, errors.New("unexpected call")
	}
	return s.replies[len(s.got)-1], nil
}

func (s *scripted) Stream(ctx context.Context, req llm.Request, _ io.Writer) (llm.Reply, error) {
	return s.Complete(ctx, req)
}

const (
	valid = `{"summary":"checkout is crash looping.","suspects":[{"object":"pod/checkout-6d8f9c7b5d-x2x9k",
		"reason":"container exits","evidence":"Back-off restarting failed container checkout"}],
		"next_commands":["kubectl logs checkout-6d8f9c7b5d-x2x9k -n shop --previous"]}`
	invented = `{"summary":"checkout is missing DB_URL.","suspects":[{"object":"pod/checkout-6d8f9c7b5d-x2x9k",
		"reason":"missing env","evidence":"DB_URL is not set"}],"next_commands":[]}`
)

func TestRun(t *testing.T) {
	tests := []struct {
		name      string
		replies   []llm.Reply
		wantCalls int
		wantErr   string
	}{
		{name: "valid first time", replies: []llm.Reply{{Text: valid}}, wantCalls: 1},
		{name: "repaired on retry", replies: []llm.Reply{{Text: invented}, {Text: valid}}, wantCalls: 2},
		{name: "invalid twice", replies: []llm.Reply{{Text: invented}, {Text: invented}}, wantCalls: 2, wantErr: "failed validation twice"},
		{name: "truncated", replies: []llm.Reply{{Text: `{"summary":"chec`, Truncated: true}}, wantCalls: 1, wantErr: "raise MaxOutputTokens"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			c := &scripted{replies: tt.replies}
			res, err := Run(context.Background(), c, input)
			if len(c.got) != tt.wantCalls {
				t.Fatalf("calls = %d, want %d", len(c.got), tt.wantCalls)
			}
			if tt.wantErr != "" {
				if err == nil || !strings.Contains(err.Error(), tt.wantErr) {
					t.Fatalf("err = %v, want %q", err, tt.wantErr)
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if res.Report.Suspects[0].Object != "pod/checkout-6d8f9c7b5d-x2x9k" {
				t.Errorf("report = %+v", res.Report)
			}
			if len(res.Replies) != tt.wantCalls {
				t.Errorf("replies kept = %d, want %d", len(res.Replies), tt.wantCalls)
			}
		})
	}
}

// The repair call keeps the same instructions and appends the validation error to the input.
func TestRepairRequest(t *testing.T) {
	c := &scripted{replies: []llm.Reply{{Text: invented}, {Text: valid}}}
	if _, err := Run(context.Background(), c, input); err != nil {
		t.Fatal(err)
	}
	first, second := c.got[0], c.got[1]
	if first.Instructions != second.Instructions {
		t.Error("instructions changed between calls; the cached prefix is lost")
	}
	if !strings.HasPrefix(second.Input, input) || !strings.Contains(second.Input, "evidence is not copied verbatim") {
		t.Errorf("repair input = %q", second.Input)
	}
}

// Every example in the note uses the sample events; keep the fixture reply valid against them.
func TestFixtureReplyIsValid(t *testing.T) {
	reply, err := os.ReadFile("../../testdata/report-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	c := &scripted{replies: []llm.Reply{{Text: string(reply)}}}
	f, err := os.Open("../../testdata/events-shop.json")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	compacted := compactForTest(t, f)
	if _, err := Run(context.Background(), c, compacted); err != nil {
		t.Fatal(err)
	}
}

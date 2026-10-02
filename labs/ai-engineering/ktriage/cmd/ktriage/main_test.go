package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"

	"example.com/ktriage/internal/report"
)

// serve answers every request with one fixture file.
func serve(t *testing.T, file, contentType string) string {
	t.Helper()
	body, err := os.ReadFile("../../internal/llm/testdata/" + file)
	if err != nil {
		t.Fatal(err)
	}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", contentType)
		_, _ = w.Write(body)
	}))
	t.Cleanup(srv.Close)
	return srv.URL + "/"
}

func runWithEvents(t *testing.T, args ...string) (stdout, stderr string, err error) {
	t.Helper()
	events, err := os.Open("../../testdata/events-shop.json")
	if err != nil {
		t.Fatal(err)
	}
	defer events.Close()
	var out, errOut bytes.Buffer
	err = run(args, events, &out, &errOut)
	return out.String(), errOut.String(), err
}

func TestRunReport(t *testing.T) {
	t.Setenv("OPENAI_API_KEY", "test")
	t.Setenv("ANTHROPIC_API_KEY", "test")
	tests := []struct {
		provider, fixture, wantUsage string
	}{
		{"openai", "openai-response.json", "call 1: gpt-5.4-mini-2026-03-17 input=604 (cached 0) output=412 cost=$0.00143"},
		{"anthropic", "anthropic-response.json", "call 1: claude-haiku-4-5-20251001 input=590 (cached 0) output=298 cost=$0.00119"},
		{"ollama", "ollama-response.json", "call 1: qwen3:8b input=611 (cached 0) output=305 cost=$0.00122"},
	}
	for _, tt := range tests {
		t.Run(tt.provider, func(t *testing.T) {
			url := serve(t, tt.fixture, "application/json")
			// Made-up prices ($1 in, $0.10 cached, $2 out per 1M tokens) to check the arithmetic.
			stdout, stderr, err := runWithEvents(t, "-provider", tt.provider, "-base-url", url,
				"-price-in", "1", "-price-cached", "0.1", "-price-out", "2")
			if err != nil {
				t.Fatalf("run: %v\nstderr: %s", err, stderr)
			}
			var rep report.EventReport
			if err := json.Unmarshal([]byte(stdout), &rep); err != nil {
				t.Fatalf("stdout is not a report: %v\n%s", err, stdout)
			}
			if len(rep.Suspects) != 3 || rep.Suspects[0].Object != "pod/checkout-6d8f9c7b5d-x2x9k" {
				t.Errorf("suspects = %+v", rep.Suspects)
			}
			// cost = (uncached input x 1 + cached x 0.1 + output x 2) / 1M
			if !strings.Contains(stderr, tt.wantUsage) {
				t.Errorf("stderr = %q, want %q", stderr, tt.wantUsage)
			}
		})
	}
}

func TestRunExplainStreams(t *testing.T) {
	t.Setenv("OPENAI_API_KEY", "test")
	url := serve(t, "openai-stream.txt", "text/event-stream")
	stdout, _, err := runWithEvents(t, "-explain", "-base-url", url)
	if err != nil {
		t.Fatal(err)
	}
	if strings.TrimSpace(stdout) != "checkout is crash looping; cart cannot pull its image." {
		t.Errorf("stdout = %q", stdout)
	}
}

func TestPrintInput(t *testing.T) {
	stdout, stderr, err := runWithEvents(t, "-print-input")
	if err != nil {
		t.Fatal(err)
	}
	if n := strings.Count(stdout, "\n"); n != 5 {
		t.Errorf("lines = %d, want 5 warnings", n)
	}
	if !strings.HasPrefix(stderr, "5 events, ") {
		t.Errorf("stderr = %q", stderr)
	}
}

func TestRecord(t *testing.T) {
	t.Setenv("OPENAI_API_KEY", "test")
	url := serve(t, "openai-response.json", "application/json")
	dir := t.TempDir()
	if _, stderr, err := runWithEvents(t, "-base-url", url, "-record", dir); err != nil {
		t.Fatalf("%v\n%s", err, stderr)
	}
	got, err := os.ReadFile(dir + "/01-200.json")
	if err != nil {
		t.Fatal(err)
	}
	want, _ := os.ReadFile("../../internal/llm/testdata/openai-response.json")
	if !bytes.Equal(got, want) {
		t.Error("recorded body differs from the served body")
	}
}

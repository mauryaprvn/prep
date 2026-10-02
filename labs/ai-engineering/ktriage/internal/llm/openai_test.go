package llm

import (
	"context"
	"errors"
	"strings"
	"testing"

	"github.com/openai/openai-go/v3"
	"github.com/openai/openai-go/v3/option"
)

func newTestOpenAI(url string, opts ...option.RequestOption) *OpenAI {
	return NewOpenAI("gpt-5.4-mini", append([]option.RequestOption{option.WithBaseURL(url), option.WithAPIKey("test")}, opts...)...)
}

func TestOpenAIComplete(t *testing.T) {
	url, requests := replay(t, "/responses", step{status: 200, file: "openai-response.json"})
	reply, err := newTestOpenAI(url).Complete(context.Background(), testReq)
	if err != nil {
		t.Fatal(err)
	}

	body := requests()[0]
	checks := map[string]struct{ got, want any }{
		"model":                   {at(body, "model"), "gpt-5.4-mini"},
		"instructions":            {at(body, "instructions"), testReq.Instructions},
		"input":                   {at(body, "input"), testReq.Input},
		"store":                   {at(body, "store"), false},
		"max_output_tokens":       {at(body, "max_output_tokens"), float64(4096)},
		"text.format.type":        {at(body, "text", "format", "type"), "json_schema"},
		"text.format.name":        {at(body, "text", "format", "name"), "event_report"},
		"text.format.strict":      {at(body, "text", "format", "strict"), true},
		"text.format.schema.type": {at(body, "text", "format", "schema", "type"), "object"},
	}
	for name, c := range checks {
		if c.got != c.want {
			t.Errorf("request %s = %v, want %v", name, c.got, c.want)
		}
	}

	if !strings.HasPrefix(reply.Text, `{"summary":`) || reply.Truncated {
		t.Errorf("reply text = %.40q, truncated = %v", reply.Text, reply.Truncated)
	}
	if want := (Usage{InputTokens: 604, OutputTokens: 412}); reply.Usage != want {
		t.Errorf("usage = %+v, want %+v", reply.Usage, want)
	}
	if reply.Model != "gpt-5.4-mini-2026-03-17" {
		t.Errorf("model = %q", reply.Model)
	}
}

func TestOpenAITruncated(t *testing.T) {
	url, _ := replay(t, "/responses", step{status: 200, file: "openai-incomplete.json"})
	reply, err := newTestOpenAI(url).Complete(context.Background(), testReq)
	if err != nil {
		t.Fatal(err)
	}
	if !reply.Truncated {
		t.Error("status incomplete with max_output_tokens: want Truncated")
	}
}

func TestOpenAIRetries(t *testing.T) {
	rateLimited := step{status: 429, body: `{"error":{"message":"Rate limit reached","type":"requests","code":"rate_limit_exceeded"}}`}

	t.Run("two 429s, then success", func(t *testing.T) {
		url, requests := replay(t, "/responses", rateLimited, rateLimited, step{status: 200, file: "openai-response.json"})
		if _, err := newTestOpenAI(url).Complete(context.Background(), testReq); err != nil {
			t.Fatal(err)
		}
		if n := len(requests()); n != 3 {
			t.Errorf("requests = %d, want 3 (the SDK retries twice by default)", n)
		}
	})

	t.Run("retries off", func(t *testing.T) {
		url, requests := replay(t, "/responses", rateLimited)
		_, err := newTestOpenAI(url, option.WithMaxRetries(0)).Complete(context.Background(), testReq)
		var apiErr *openai.Error
		if !errors.As(err, &apiErr) || apiErr.StatusCode != 429 {
			t.Fatalf("err = %v, want *openai.Error with status 429", err)
		}
		if n := len(requests()); n != 1 {
			t.Errorf("requests = %d, want 1", n)
		}
	})
}

func TestOpenAIStream(t *testing.T) {
	url, _ := replay(t, "/responses", step{status: 200, file: "openai-stream.txt", contentType: "text/event-stream"})
	var out strings.Builder
	reply, err := newTestOpenAI(url).Stream(context.Background(), testReq, &out)
	if err != nil {
		t.Fatal(err)
	}
	const want = "checkout is crash looping; cart cannot pull its image."
	if out.String() != want || reply.Text != want {
		t.Errorf("streamed %q, reply %q, want %q", out.String(), reply.Text, want)
	}
	if reply.Usage.InputTokens != 820 || reply.Usage.OutputTokens != 14 {
		t.Errorf("usage = %+v", reply.Usage)
	}
}

package llm

import (
	"context"
	"errors"
	"strings"
	"testing"

	"github.com/anthropics/anthropic-sdk-go"
	"github.com/anthropics/anthropic-sdk-go/option"
)

func newTestAnthropic(url string, opts ...option.RequestOption) *Anthropic {
	return NewAnthropic("claude-haiku-4-5", append([]option.RequestOption{option.WithBaseURL(url), option.WithAPIKey("test")}, opts...)...)
}

func TestAnthropicComplete(t *testing.T) {
	url, requests := replay(t, "/v1/messages", step{status: 200, file: "anthropic-response.json"})
	reply, err := newTestAnthropic(url).Complete(context.Background(), testReq)
	if err != nil {
		t.Fatal(err)
	}

	body := requests()[0]
	checks := map[string]struct{ got, want any }{
		"model":                        {at(body, "model"), "claude-haiku-4-5"},
		"max_tokens":                   {at(body, "max_tokens"), float64(4096)},
		"system[0].text":               {at(body, "system", 0, "text"), testReq.Instructions},
		"system[0].cache_control.type": {at(body, "system", 0, "cache_control", "type"), "ephemeral"},
		"messages[0].role":             {at(body, "messages", 0, "role"), "user"},
		"messages[0].content[0].text":  {at(body, "messages", 0, "content", 0, "text"), testReq.Input},
		"output_config.format.type":    {at(body, "output_config", "format", "type"), "json_schema"},
		"output_config.format.schema":  {at(body, "output_config", "format", "schema", "type"), "object"},
	}
	for name, c := range checks {
		if c.got != c.want {
			t.Errorf("request %s = %v, want %v", name, c.got, c.want)
		}
	}

	if !strings.HasPrefix(reply.Text, `{"summary":`) || reply.Truncated {
		t.Errorf("reply text = %.40q, truncated = %v", reply.Text, reply.Truncated)
	}
	if want := (Usage{InputTokens: 590, OutputTokens: 298}); reply.Usage != want {
		t.Errorf("usage = %+v, want %+v", reply.Usage, want)
	}
}

func TestAnthropicTruncated(t *testing.T) {
	url, _ := replay(t, "/v1/messages", step{status: 200, file: "anthropic-max-tokens.json"})
	reply, err := newTestAnthropic(url).Complete(context.Background(), testReq)
	if err != nil {
		t.Fatal(err)
	}
	if !reply.Truncated {
		t.Error("stop_reason max_tokens: want Truncated")
	}
}

func TestAnthropicRetries(t *testing.T) {
	// 529 is Anthropic's "overloaded"; the SDK retries every 5xx.
	overloaded := step{status: 529, body: `{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}`}

	t.Run("two 529s, then success", func(t *testing.T) {
		url, requests := replay(t, "/v1/messages", overloaded, overloaded, step{status: 200, file: "anthropic-response.json"})
		if _, err := newTestAnthropic(url).Complete(context.Background(), testReq); err != nil {
			t.Fatal(err)
		}
		if n := len(requests()); n != 3 {
			t.Errorf("requests = %d, want 3", n)
		}
	})

	t.Run("retries off", func(t *testing.T) {
		url, _ := replay(t, "/v1/messages", overloaded)
		_, err := newTestAnthropic(url, option.WithMaxRetries(0)).Complete(context.Background(), testReq)
		var apiErr *anthropic.Error
		if !errors.As(err, &apiErr) || apiErr.StatusCode != 529 {
			t.Fatalf("err = %v, want *anthropic.Error with status 529", err)
		}
	})
}

func TestAnthropicStream(t *testing.T) {
	url, _ := replay(t, "/v1/messages", step{status: 200, file: "anthropic-stream.txt", contentType: "text/event-stream"})
	var out strings.Builder
	reply, err := newTestAnthropic(url).Stream(context.Background(), testReq, &out)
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

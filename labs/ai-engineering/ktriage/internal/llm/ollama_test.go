package llm

import (
	"context"
	"strings"
	"testing"
)

func TestOllamaComplete(t *testing.T) {
	url, requests := replay(t, "/chat/completions", step{status: 200, file: "ollama-response.json"})
	reply, err := NewOllama("qwen3:8b", url).Complete(context.Background(), testReq)
	if err != nil {
		t.Fatal(err)
	}
	body := requests()[0]
	if got := at(body, "response_format", "type"); got != "json_schema" {
		t.Errorf("response_format.type = %v", got)
	}
	if got := at(body, "messages", 0, "role"); got != "system" {
		t.Errorf("messages[0].role = %v", got)
	}
	if !strings.HasPrefix(reply.Text, `{"summary":`) {
		t.Errorf("reply text = %.40q", reply.Text)
	}
	if reply.Usage.InputTokens != 611 || reply.Usage.OutputTokens != 305 {
		t.Errorf("usage = %+v", reply.Usage)
	}
}

package mcpserver

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"testing"
	"time"

	"example.com/first-mcp-server/events"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestDiscoverAndCallOverHTTP(t *testing.T) {
	httpServer := httptest.NewServer(NewHandler())
	defer httpServer.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	client := mcp.NewClient(&mcp.Implementation{Name: "test-client", Version: "1.0.0"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: httpServer.URL + "/mcp"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer session.Close()
	if got := session.InitializeResult().ProtocolVersion; got != "2026-07-28" {
		t.Fatalf("protocol version = %q, want 2026-07-28", got)
	}

	var names []string
	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			t.Fatal(err)
		}
		names = append(names, tool.Name)
	}
	if len(names) != 1 || names[0] != "get_pod_events" {
		t.Fatalf("discovered tools: %v", names)
	}

	result, err := session.CallTool(ctx, &mcp.CallToolParams{
		Name: "get_pod_events", Arguments: events.Input{Namespace: "payments", Pod: "checkout-1"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if result.IsError {
		t.Fatalf("tool rejected allowed call: %+v", result.Content)
	}
	data, err := json.Marshal(result.StructuredContent)
	if err != nil {
		t.Fatal(err)
	}
	var out events.Output
	if err := json.Unmarshal(data, &out); err != nil {
		t.Fatal(err)
	}
	if out.Source != "saved_pod_events" || len(out.Events) != 1 || out.Events[0].Reason != "FailedScheduling" {
		t.Fatalf("unexpected result: %+v", out)
	}

	denied, err := session.CallTool(ctx, &mcp.CallToolParams{
		Name: "get_pod_events", Arguments: events.Input{Namespace: "identity", Pod: "login-1"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if !denied.IsError {
		t.Fatal("out-of-scope call succeeded")
	}
}

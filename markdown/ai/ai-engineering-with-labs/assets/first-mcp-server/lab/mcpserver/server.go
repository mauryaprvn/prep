package mcpserver

import (
	"context"
	"net/http"

	"example.com/first-mcp-server/events"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// NewHandler exposes one MCP tool at /mcp over Streamable HTTP.
func NewHandler() http.Handler {
	server := mcp.NewServer(&mcp.Implementation{
		Name: "saved-k8s-events", Version: "1.0.0",
	}, nil)

	mcp.AddTool(server, &mcp.Tool{
		Name:        "get_pod_events",
		Description: "Read saved events for payments/checkout-1. This does not query a live cluster.",
	}, func(_ context.Context, _ *mcp.CallToolRequest, in events.Input) (*mcp.CallToolResult, events.Output, error) {
		out, err := events.GetPodEvents(in)
		return nil, out, err
	})

	transport := mcp.NewStreamableHTTPHandler(
		func(*http.Request) *mcp.Server { return server },
		&mcp.StreamableHTTPOptions{JSONResponse: true, Stateless: true},
	)
	mux := http.NewServeMux()
	mux.Handle("/mcp", transport)
	return mux
}

package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"time"

	"example.com/first-mcp-server/events"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func main() {
	endpoint := "http://127.0.0.1:8080/mcp"
	if len(os.Args) > 1 {
		endpoint = os.Args[1]
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	client := mcp.NewClient(&mcp.Implementation{Name: "lesson-client", Version: "1.0.0"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: endpoint}, nil)
	if err != nil {
		log.Fatal(err)
	}
	defer session.Close()
	fmt.Println("protocol:", session.InitializeResult().ProtocolVersion)

	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			log.Fatal(err)
		}
		fmt.Println("discovered:", tool.Name)
	}

	result, err := session.CallTool(ctx, &mcp.CallToolParams{
		Name:      "get_pod_events",
		Arguments: events.Input{Namespace: "payments", Pod: "checkout-1"},
	})
	if err != nil {
		log.Fatal(err)
	}
	if result.IsError {
		log.Fatalf("tool rejected call: %+v", result.Content)
	}
	data, err := json.MarshalIndent(result.StructuredContent, "", "  ")
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println("tool result:", string(data))
}

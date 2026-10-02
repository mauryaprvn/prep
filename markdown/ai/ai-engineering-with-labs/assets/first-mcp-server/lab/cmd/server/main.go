package main

import (
	"log"
	"net/http"

	"example.com/first-mcp-server/mcpserver"
)

func main() {
	const address = "127.0.0.1:8080"
	log.Printf("MCP endpoint: http://%s/mcp", address)
	log.Fatal(http.ListenAndServe(address, mcpserver.NewHandler()))
}

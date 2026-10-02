package main

// Run this package with "go run ." so Go includes client.go as well.

import (
	"context"
	"fmt"
	"log"
	"os"
	"time"
)

func main() {
	client := Client{
		APIKey: os.Getenv("OPENAI_API_KEY"),
		Model:  os.Getenv("OPENAI_MODEL"),
	}
	if client.APIKey == "" || client.Model == "" {
		log.Fatal("set OPENAI_API_KEY and OPENAI_MODEL before running")
	}

	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()

	result, err := client.Explain(ctx, Event{
		Namespace: "payments",
		Pod:       "checkout-1",
		Reason:    "BackOff",
	})
	if err != nil {
		log.Fatal(err)
	}

	fmt.Println(result.Text)
	log.Printf("model=%s request_id=%s response_id=%s duration=%s input_tokens=%d output_tokens=%d",
		result.Model, result.RequestID, result.ResponseID, result.Duration,
		result.InputTokens, result.OutputTokens)
}

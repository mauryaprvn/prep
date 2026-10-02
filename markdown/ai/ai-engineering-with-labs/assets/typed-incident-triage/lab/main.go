package main

import (
	"context"
	"encoding/json"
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

	result, err := client.Triage(ctx, Event{
		Namespace: "payments",
		Pod:       "checkout-1",
		Reason:    "BackOff",
	})
	if err != nil {
		log.Fatal(err)
	}

	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result.Triage); err != nil {
		log.Fatal(err)
	}
	log.Printf("model=%s request_id=%s response_id=%s duration=%s input_tokens=%d output_tokens=%d",
		result.Model, result.RequestID, result.ResponseID, result.Duration,
		result.InputTokens, result.OutputTokens)
}

package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"time"
)

func main() {
	client := Client{APIKey: os.Getenv("OPENAI_API_KEY"), Model: os.Getenv("OPENAI_MODEL")}
	if client.APIKey == "" || client.Model == "" {
		log.Fatal("set OPENAI_API_KEY and OPENAI_MODEL before running")
	}
	store := Store{
		Events: []PodEvent{
			{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff", Message: "Back-off restarting failed container checkout"},
			{Namespace: "payments", Pod: "checkout-1", Reason: "Pulled", Message: "Container image already present on node"},
			{Namespace: "identity", Pod: "login-1", Reason: "OOMKilled", Message: "Container exceeded memory limit"},
		},
		Runbooks: map[string]string{
			"BackOff": "A restart backoff records repeated container failures. Inspect previous container logs and termination state. The event alone does not identify the application error.",
		},
	}
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	result, err := (Runner{Client: client}).Run(ctx,
		Scope{AllowedNamespace: "payments", Pod: "checkout-1"}, store)
	for _, step := range result.Trace {
		log.Printf("step=%d response_id=%s request_id=%s tool=%s call_id=%s duration=%s",
			step.Step, step.ResponseID, step.RequestID, step.Tool, step.CallID, step.Duration)
	}
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(result.Answer)
}

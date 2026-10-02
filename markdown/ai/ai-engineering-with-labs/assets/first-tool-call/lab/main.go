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
	store := Store{Events: []PodEvent{
		{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff", Message: "Back-off restarting failed container checkout"},
		{Namespace: "payments", Pod: "checkout-1", Reason: "Pulled", Message: "Container image already present on node"},
		{Namespace: "identity", Pod: "login-1", Reason: "OOMKilled", Message: "Container exceeded memory limit"},
	}}
	scope := Scope{AllowedNamespace: "payments", Pod: "checkout-1"}
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()

	answer, err := client.Ask(ctx, scope, store)
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(answer.Text)
	log.Printf("call_id=%s first_request_id=%s final_request_id=%s events=%d duration=%s",
		answer.CallID, answer.FirstRequestID, answer.FinalRequestID, len(answer.Events), answer.Duration)
}

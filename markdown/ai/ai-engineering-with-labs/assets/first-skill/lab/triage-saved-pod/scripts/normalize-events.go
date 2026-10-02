package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"strings"
)

type event struct {
	Reason  string `json:"reason"`
	Message string `json:"message"`
}

type toolResult struct {
	Source string  `json:"source"`
	Events []event `json:"events"`
}

type fact struct {
	ID      string `json:"id"`
	Reason  string `json:"reason"`
	Message string `json:"message"`
}

type evidence struct {
	Source string `json:"source"`
	Facts  []fact `json:"facts"`
}

func normalize(r io.Reader) (evidence, error) {
	data, err := io.ReadAll(io.LimitReader(r, (64<<10)+1))
	if err != nil {
		return evidence{}, fmt.Errorf("read tool result: %w", err)
	}
	if len(data) > 64<<10 {
		return evidence{}, errors.New("tool result exceeds 64 KiB")
	}
	dec := json.NewDecoder(strings.NewReader(string(data)))
	dec.DisallowUnknownFields()
	var input toolResult
	if err := dec.Decode(&input); err != nil {
		return evidence{}, fmt.Errorf("decode tool result: %w", err)
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return evidence{}, errors.New("expected exactly one JSON object")
	}
	if input.Source != "saved_pod_events" {
		return evidence{}, fmt.Errorf("unexpected source %q", input.Source)
	}
	if input.Events == nil || len(input.Events) > 5 {
		return evidence{}, errors.New("events must be an array of at most five items")
	}
	out := evidence{Source: input.Source, Facts: make([]fact, 0, len(input.Events))}
	for i, item := range input.Events {
		reason, message := strings.TrimSpace(item.Reason), strings.TrimSpace(item.Message)
		if reason == "" || message == "" || len(message) > 500 {
			return evidence{}, fmt.Errorf("event %d needs a reason and a message of at most 500 bytes", i+1)
		}
		out.Facts = append(out.Facts, fact{ID: fmt.Sprintf("e%d", i+1), Reason: reason, Message: message})
	}
	return out, nil
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: go run ./triage-saved-pod/scripts/normalize-events.go <tool-result.json>")
		os.Exit(2)
	}
	f, err := os.Open(os.Args[1])
	if err == nil {
		defer f.Close()
		var out evidence
		out, err = normalize(f)
		if err == nil {
			enc := json.NewEncoder(os.Stdout)
			enc.SetIndent("", "  ")
			err = enc.Encode(out)
		}
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

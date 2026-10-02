package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"strings"
)

const (
	eventsToolName  = "get_pod_events"
	runbookToolName = "get_runbook"
	maxEvents       = 5
	maxMessageRunes = 200
	maxRunbookRunes = 2000
)

type Scope struct {
	AllowedNamespace string
	Pod              string
}

type PodEvent struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
	Reason    string `json:"reason"`
	Message   string `json:"message"`
}

type Store struct {
	Events   []PodEvent
	Runbooks map[string]string
}

type functionTool struct {
	Type        string         `json:"type"`
	Name        string         `json:"name"`
	Description string         `json:"description"`
	Parameters  map[string]any `json:"parameters"`
	Strict      bool           `json:"strict"`
}

type eventArguments struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
}

type runbookArguments struct {
	Reason string `json:"reason"`
}

type validatedCall struct {
	Name       string
	Signature  string
	EventArgs  eventArguments
	RunbookArg runbookArguments
}

func availableTools() []functionTool {
	return []functionTool{
		{
			Type: "function", Name: eventsToolName, Strict: true,
			Description: "Read saved events for the caller's pod. Returns observations, not a diagnosis.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"namespace": map[string]any{"type": "string"},
					"pod":       map[string]any{"type": "string"},
				},
				"required": []string{"namespace", "pod"}, "additionalProperties": false,
			},
		},
		{
			Type: "function", Name: runbookToolName, Strict: true,
			Description: "Read a saved diagnostic runbook by Kubernetes event reason. Does not inspect or change a cluster.",
			Parameters: map[string]any{
				"type": "object",
				"properties": map[string]any{
					"reason": map[string]any{"type": "string"},
				},
				"required": []string{"reason"}, "additionalProperties": false,
			},
		},
	}
}

func decodeArguments[T any](raw string) (T, error) {
	var value T
	decoder := json.NewDecoder(strings.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&value); err != nil {
		return value, fmt.Errorf("decode tool arguments: %w", err)
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return value, fmt.Errorf("tool arguments contain trailing data")
	}
	return value, nil
}

func validateCall(name, raw string, scope Scope) (validatedCall, error) {
	call := validatedCall{Name: name}
	var canonical any

	switch name {
	case eventsToolName:
		args, err := decodeArguments[eventArguments](raw)
		if err != nil {
			return validatedCall{}, err
		}
		if args.Namespace == "" || args.Pod == "" {
			return validatedCall{}, fmt.Errorf("namespace and pod are required")
		}
		if args.Namespace != scope.AllowedNamespace || args.Pod != scope.Pod {
			return validatedCall{}, fmt.Errorf("pod event request is outside caller scope")
		}
		call.EventArgs = args
		canonical = args

	case runbookToolName:
		args, err := decodeArguments[runbookArguments](raw)
		if err != nil {
			return validatedCall{}, err
		}
		args.Reason = strings.TrimSpace(args.Reason)
		if args.Reason == "" {
			return validatedCall{}, fmt.Errorf("reason is required")
		}
		call.RunbookArg = args
		canonical = args

	default:
		return validatedCall{}, fmt.Errorf("unknown tool %q", name)
	}

	argumentJSON, err := json.Marshal(canonical)
	if err != nil {
		return validatedCall{}, fmt.Errorf("encode canonical arguments: %w", err)
	}
	call.Signature = name + "\x00" + string(argumentJSON)
	return call, nil
}

func (s Store) Execute(call validatedCall) ([]byte, error) {
	var output any
	switch call.Name {
	case eventsToolName:
		args := call.EventArgs
		events := make([]PodEvent, 0)
		for _, event := range s.Events {
			if event.Namespace != args.Namespace || event.Pod != args.Pod {
				continue
			}
			event.Message = truncateRunes(event.Message, maxMessageRunes)
			events = append(events, event)
			if len(events) == maxEvents {
				break
			}
		}
		output = struct {
			Source string     `json:"source"`
			Events []PodEvent `json:"events"`
		}{Source: "saved_pod_events", Events: events}

	case runbookToolName:
		args := call.RunbookArg
		text, found := s.Runbooks[args.Reason]
		output = struct {
			Source  string `json:"source"`
			Reason  string `json:"reason"`
			Found   bool   `json:"found"`
			Runbook string `json:"runbook,omitempty"`
		}{Source: "saved_runbook", Reason: args.Reason, Found: found,
			Runbook: truncateRunes(text, maxRunbookRunes)}

	default:
		return nil, fmt.Errorf("unknown validated tool %q", call.Name)
	}

	outputJSON, err := json.Marshal(output)
	if err != nil {
		return nil, fmt.Errorf("encode tool output: %w", err)
	}
	if len(outputJSON) > 4<<10 {
		return nil, fmt.Errorf("tool output exceeds 4 KiB")
	}
	return bytes.Clone(outputJSON), nil
}

func truncateRunes(value string, limit int) string {
	if limit < 1 {
		return ""
	}
	runes := []rune(value)
	if len(runes) > limit {
		return string(runes[:limit-1]) + "…"
	}
	return value
}

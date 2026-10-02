package main

import (
	"encoding/json"
	"fmt"
	"io"
	"strings"
)

const toolName = "get_pod_events"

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
	Events []PodEvent
}

type toolArguments struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
}

type toolResult struct {
	Namespace string     `json:"namespace"`
	Pod       string     `json:"pod"`
	Events    []PodEvent `json:"events"`
}

type functionTool struct {
	Type        string         `json:"type"`
	Name        string         `json:"name"`
	Description string         `json:"description"`
	Parameters  map[string]any `json:"parameters"`
	Strict      bool           `json:"strict"`
}

func podEventsTool() functionTool {
	return functionTool{
		Type:        "function",
		Name:        toolName,
		Description: "Read saved Kubernetes events for one pod. Returns observations only; it does not change the cluster.",
		Strict:      true,
		Parameters: map[string]any{
			"type": "object",
			"properties": map[string]any{
				"namespace": map[string]any{"type": "string", "description": "Kubernetes namespace of the pod."},
				"pod":       map[string]any{"type": "string", "description": "Pod name to inspect."},
			},
			"required":             []string{"namespace", "pod"},
			"additionalProperties": false,
		},
	}
}

func validateToolCall(name, rawArguments string, scope Scope) (toolArguments, error) {
	if name != toolName {
		return toolArguments{}, fmt.Errorf("unknown tool %q", name)
	}
	decoder := json.NewDecoder(strings.NewReader(rawArguments))
	decoder.DisallowUnknownFields()
	var arguments toolArguments
	if err := decoder.Decode(&arguments); err != nil {
		return toolArguments{}, fmt.Errorf("decode tool arguments: %w", err)
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return toolArguments{}, fmt.Errorf("tool arguments contain trailing data")
	}
	if arguments.Namespace == "" || arguments.Pod == "" {
		return toolArguments{}, fmt.Errorf("tool arguments require namespace and pod")
	}
	if arguments.Namespace != scope.AllowedNamespace || arguments.Pod != scope.Pod {
		return toolArguments{}, fmt.Errorf("tool arguments are outside caller scope")
	}
	return arguments, nil
}

func (s Store) GetPodEvents(arguments toolArguments) toolResult {
	const maxEvents = 5
	result := toolResult{
		Namespace: arguments.Namespace,
		Pod:       arguments.Pod,
		Events:    make([]PodEvent, 0),
	}
	for _, event := range s.Events {
		if event.Namespace != arguments.Namespace || event.Pod != arguments.Pod {
			continue
		}
		result.Events = append(result.Events, event)
		if len(result.Events) == maxEvents {
			break
		}
	}
	return result
}

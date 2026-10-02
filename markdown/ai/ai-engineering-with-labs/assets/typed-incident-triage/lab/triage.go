package main

import (
	"fmt"
	"slices"
	"strings"
)

type Event struct {
	Namespace string
	Pod       string
	Reason    string
}

func validateEvent(event Event) error {
	if strings.TrimSpace(event.Namespace) == "" || strings.TrimSpace(event.Pod) == "" || strings.TrimSpace(event.Reason) == "" {
		return fmt.Errorf("event namespace, pod, and reason are required")
	}
	return nil
}

type IncidentTriage struct {
	Category       string   `json:"category"`
	Severity       string   `json:"severity"`
	ObservedReason string   `json:"observed_reason"`
	Summary        string   `json:"summary"`
	Unknowns       []string `json:"unknowns"`
	NextCheck      string   `json:"next_check"`
}

var (
	categories = []string{"restart", "scheduling", "resource", "unknown"}
	severities = []string{"low", "medium", "high", "unknown"}
)

func triageSchema() map[string]any {
	return map[string]any{
		"type": "object",
		"properties": map[string]any{
			"category": map[string]any{
				"type": "string", "enum": categories,
			},
			"severity": map[string]any{
				"type": "string", "enum": severities,
			},
			"observed_reason": map[string]any{
				"type": "string", "description": "Copy the event reason exactly as supplied.",
			},
			"summary": map[string]any{
				"type": "string", "description": "One sentence about what the event indicates, without claiming a root cause.",
			},
			"unknowns": map[string]any{
				"type": "array", "items": map[string]any{"type": "string"},
			},
			"next_check": map[string]any{
				"type": "string", "description": "One read-only diagnostic check.",
			},
		},
		"required":             []string{"category", "severity", "observed_reason", "summary", "unknowns", "next_check"},
		"additionalProperties": false,
	}
}

func validateTriage(triage IncidentTriage, event Event) error {
	if !slices.Contains(categories, triage.Category) {
		return fmt.Errorf("category %q is not allowed", triage.Category)
	}
	if !slices.Contains(severities, triage.Severity) {
		return fmt.Errorf("severity %q is not allowed", triage.Severity)
	}
	if triage.ObservedReason != event.Reason {
		return fmt.Errorf("observed_reason %q does not match input reason %q", triage.ObservedReason, event.Reason)
	}
	if strings.TrimSpace(triage.Summary) == "" {
		return fmt.Errorf("summary is empty")
	}
	if len(triage.Unknowns) == 0 {
		return fmt.Errorf("unknowns must name at least one missing fact")
	}
	for _, unknown := range triage.Unknowns {
		if strings.TrimSpace(unknown) == "" {
			return fmt.Errorf("unknowns contains an empty item")
		}
	}
	if strings.TrimSpace(triage.NextCheck) == "" {
		return fmt.Errorf("next_check is empty")
	}
	return nil
}

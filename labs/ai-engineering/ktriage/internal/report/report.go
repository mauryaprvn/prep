// Package report defines what ktriage asks the model for, and checks what comes back.
package report

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"
)

type EventReport struct {
	Summary      string    `json:"summary"`
	Suspects     []Suspect `json:"suspects"`
	NextCommands []string  `json:"next_commands"`
}

type Suspect struct {
	Object   string `json:"object"`   // kind/name as written in the input, e.g. "pod/checkout-6d8f9c7b5d-x2x9k"
	Reason   string `json:"reason"`   // why this object is failing
	Evidence string `json:"evidence"` // an event message copied verbatim from the input
}

// Schema is the JSON Schema both providers enforce during decoding. Strict mode
// needs every property listed in required and additionalProperties set to false.
func Schema() map[string]any {
	str := func(desc string) map[string]any { return map[string]any{"type": "string", "description": desc} }
	return map[string]any{
		"type":                 "object",
		"additionalProperties": false,
		"required":             []string{"summary", "suspects", "next_commands"},
		"properties": map[string]any{
			"summary": str("At most two sentences: what is failing and why."),
			"suspects": map[string]any{
				"type": "array",
				"items": map[string]any{
					"type":                 "object",
					"additionalProperties": false,
					"required":             []string{"object", "reason", "evidence"},
					"properties": map[string]any{
						"object":   str("kind/name exactly as written in the input."),
						"reason":   str("Why this object is failing."),
						"evidence": str("One event message copied verbatim from the input."),
					},
				},
			},
			"next_commands": map[string]any{
				"type":        "array",
				"items":       map[string]any{"type": "string"},
				"description": "Read-only kubectl commands (get, describe, logs, top, events) that would confirm the cause.",
			},
		},
	}
}

// readOnlyVerbs are the kubectl subcommands a suggested command may use.
var readOnlyVerbs = map[string]bool{"get": true, "describe": true, "logs": true, "top": true, "events": true}

var objectPattern = regexp.MustCompile(`^[a-z]+/[a-z0-9][a-z0-9.-]*$`)

// Parse decodes a reply and validates it against the input the model was given.
// The error text is written for the model: triage sends it back on the retry.
func Parse(reply, input string) (EventReport, error) {
	var r EventReport
	dec := json.NewDecoder(bytes.NewReader([]byte(reply)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&r); err != nil {
		return EventReport{}, fmt.Errorf("reply is not a valid EventReport JSON object: %w", err)
	}
	return r, r.Validate(input)
}

// Validate checks what the schema cannot express: every claim must point at the input.
func (r EventReport) Validate(input string) error {
	var errs []error
	if strings.TrimSpace(r.Summary) == "" {
		errs = append(errs, errors.New("summary is empty"))
	}
	if len(r.Suspects) > 5 {
		errs = append(errs, fmt.Errorf("%d suspects; list at most 5", len(r.Suspects)))
	}
	for i, s := range r.Suspects {
		if !objectPattern.MatchString(s.Object) || !strings.Contains(input, " "+s.Object+" ") {
			errs = append(errs, fmt.Errorf("suspects[%d].object %q is not a kind/name from the input", i, s.Object))
		}
		if s.Evidence == "" || !strings.Contains(input, s.Evidence) {
			errs = append(errs, fmt.Errorf("suspects[%d].evidence is not copied verbatim from the input", i))
		}
	}
	for i, c := range r.NextCommands {
		f := strings.Fields(c)
		if len(f) < 2 || f[0] != "kubectl" || !readOnlyVerbs[f[1]] {
			errs = append(errs, fmt.Errorf("next_commands[%d] %q is not a read-only kubectl command (get, describe, logs, top, events)", i, c))
		}
	}
	return errors.Join(errs...)
}

package main

import (
	"strings"
	"testing"
)

func TestNormalize(t *testing.T) {
	tests := []struct {
		name      string
		input     string
		wantFacts int
		wantError bool
	}{
		{"valid", `{"source":"saved_pod_events","events":[{"reason":"FailedScheduling","message":"Insufficient cpu"}]}`, 1, false},
		{"empty", `{"source":"saved_pod_events","events":[]}`, 0, false},
		{"wrong source", `{"source":"live_cluster","events":[]}`, 0, true},
		{"missing events", `{"source":"saved_pod_events"}`, 0, true},
		{"unknown field", `{"source":"saved_pod_events","events":[],"ignore":true}`, 0, true},
		{"multiple objects", `{"source":"saved_pod_events","events":[]} {}`, 0, true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := normalize(strings.NewReader(tt.input))
			if (err != nil) != tt.wantError {
				t.Fatalf("error = %v, wantError %v", err, tt.wantError)
			}
			if err == nil && len(got.Facts) != tt.wantFacts {
				t.Fatalf("facts = %d, want %d", len(got.Facts), tt.wantFacts)
			}
		})
	}
}

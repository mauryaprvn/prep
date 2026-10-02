package main

import (
	"bytes"
	"strings"
	"testing"
)

func TestReplayScores(t *testing.T) {
	tests := []struct {
		label, wantLine string
		minPass         string
		wantErr         bool
	}{
		{label: "example-good", wantLine: "example-good: 5 of 5 cases passed every run", minPass: "5"},
		{label: "example-weak", wantLine: "example-weak: 2 of 5 cases passed every run", minPass: "5", wantErr: true},
	}
	for _, tt := range tests {
		t.Run(tt.label, func(t *testing.T) {
			var out bytes.Buffer
			err := run([]string{"-cases", "../../testdata/cases", "-replay", tt.label, "-min-pass", tt.minPass}, &out)
			if (err != nil) != tt.wantErr {
				t.Fatalf("err = %v, wantErr %v\n%s", err, tt.wantErr, out.String())
			}
			if !strings.Contains(out.String(), tt.wantLine) {
				t.Errorf("output missing %q:\n%s", tt.wantLine, out.String())
			}
		})
	}
}

func TestLabelFor(t *testing.T) {
	if got := labelFor("ollama", "qwen3:8b"); got != "ollama-qwen3_8b" {
		t.Errorf("labelFor = %q", got)
	}
	if got := labelFor("openai", ""); got != "openai-gpt-5.4-mini" {
		t.Errorf("labelFor default = %q", got)
	}
}

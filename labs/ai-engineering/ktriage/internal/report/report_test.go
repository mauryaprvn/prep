package report

import (
	"strings"
	"testing"
)

const input = `2026-09-23T09:22:16Z Warning Failed pod/cart-7b9c5f6d4-mq8zt -n shop x4: Error: ErrImagePull
2026-09-23T09:41:07Z Warning BackOff pod/checkout-6d8f9c7b5d-x2x9k -n shop x62: Back-off restarting failed container checkout in pod checkout-6d8f9c7b5d-x2x9k_shop(9b1e4c2a)
`

func TestParse(t *testing.T) {
	tests := []struct {
		name    string
		reply   string
		wantErr string // substring; empty means valid
	}{
		{
			name: "valid",
			reply: `{"summary":"checkout is crash looping.","suspects":[{"object":"pod/checkout-6d8f9c7b5d-x2x9k","reason":"container exits",
				"evidence":"Back-off restarting failed container checkout in pod checkout-6d8f9c7b5d-x2x9k_shop(9b1e4c2a)"}],
				"next_commands":["kubectl logs checkout-6d8f9c7b5d-x2x9k -n shop --previous"]}`,
		},
		{
			name:    "not JSON",
			reply:   "The checkout pod is crash looping.",
			wantErr: "not a valid EventReport JSON object",
		},
		{
			name:    "unknown field",
			reply:   `{"summary":"x","suspects":[],"next_commands":[],"confidence":0.9}`,
			wantErr: `unknown field "confidence"`,
		},
		{
			name: "invented evidence",
			reply: `{"summary":"x","suspects":[{"object":"pod/checkout-6d8f9c7b5d-x2x9k","reason":"r",
				"evidence":"DB_URL is not set"}],"next_commands":[]}`,
			wantErr: "suspects[0].evidence is not copied verbatim",
		},
		{
			name: "object not in input",
			reply: `{"summary":"x","suspects":[{"object":"pod/payments-1","reason":"r",
				"evidence":"Error: ErrImagePull"}],"next_commands":[]}`,
			wantErr: `suspects[0].object "pod/payments-1" is not a kind/name from the input`,
		},
		{
			name:    "write command",
			reply:   `{"summary":"x","suspects":[],"next_commands":["kubectl delete pod checkout-6d8f9c7b5d-x2x9k -n shop"]}`,
			wantErr: "is not a read-only kubectl command",
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			_, err := Parse(tt.reply, input)
			switch {
			case tt.wantErr == "" && err != nil:
				t.Fatalf("unexpected error: %v", err)
			case tt.wantErr != "" && (err == nil || !strings.Contains(err.Error(), tt.wantErr)):
				t.Fatalf("error = %v, want it to contain %q", err, tt.wantErr)
			}
		})
	}
}

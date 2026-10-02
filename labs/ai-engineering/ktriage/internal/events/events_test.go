package events

import (
	"os"
	"strings"
	"testing"
)

func TestCompact(t *testing.T) {
	tests := []struct {
		name         string
		opts         Options
		wantKept     int
		wantFirst    string
		wantContains string
	}{
		{
			name:      "warnings only, oldest first",
			opts:      Options{WarningsOnly: true},
			wantKept:  5,
			wantFirst: "2026-09-23T09:22:16Z Warning Failed pod/cart-7b9c5f6d4-mq8zt -n shop x4: Failed to pull image",
		},
		{
			name:         "series events use lastObservedTime and series.count",
			opts:         Options{WarningsOnly: true},
			wantKept:     5,
			wantContains: "2026-09-23T09:39:47Z Warning Unhealthy pod/payments-5f4d8b9c6-7kq2w -n shop x9:",
		},
		{
			name:      "limit keeps the newest",
			opts:      Options{WarningsOnly: true, Limit: 2},
			wantKept:  2,
			wantFirst: "2026-09-23T09:40:31Z Warning Failed pod/cart-7b9c5f6d4-mq8zt -n shop x31: Error: ImagePullBackOff",
		},
		{
			name:      "all events",
			opts:      Options{},
			wantKept:  10,
			wantFirst: "2026-09-23T09:02:11Z Normal ScalingReplicaSet deployment/checkout -n shop x1:",
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			f, err := os.Open("../../testdata/events-shop.json")
			if err != nil {
				t.Fatal(err)
			}
			defer f.Close()

			text, kept, err := Compact(f, tt.opts)
			if err != nil {
				t.Fatal(err)
			}
			if kept != tt.wantKept {
				t.Fatalf("kept = %d, want %d\n%s", kept, tt.wantKept, text)
			}
			if first, _, _ := strings.Cut(text, "\n"); !strings.HasPrefix(first, tt.wantFirst) {
				t.Errorf("first line = %q, want prefix %q", first, tt.wantFirst)
			}
			if !strings.Contains(text, tt.wantContains) {
				t.Errorf("output missing %q:\n%s", tt.wantContains, text)
			}
		})
	}
}

func TestCompactClusterScoped(t *testing.T) {
	f, err := os.Open("../../testdata/cases/oomkilled/events.json")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	text, _, err := Compact(f, Options{WarningsOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	const want = "2026-09-23T10:05:41Z Warning SystemOOM node/orders-worker x6: System OOM encountered"
	if !strings.HasPrefix(text, want) {
		t.Errorf("first line = %q, want prefix %q", text, want)
	}
}

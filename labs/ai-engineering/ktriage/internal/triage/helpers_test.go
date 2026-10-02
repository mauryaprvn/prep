package triage

import (
	"io"
	"testing"

	"example.com/ktriage/internal/events"
)

func compactForTest(t *testing.T, r io.Reader) string {
	t.Helper()
	text, _, err := events.Compact(r, events.Options{WarningsOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	return text
}

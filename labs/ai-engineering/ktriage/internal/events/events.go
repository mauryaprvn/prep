// Package events turns `kubectl get events -o json` into the short text a model reads.
package events

import (
	"encoding/json"
	"fmt"
	"io"
	"sort"
	"strings"
	"time"
)

type Options struct {
	WarningsOnly bool // drop Normal events (Scheduled, Pulled, Started, ...)
	Limit        int  // keep the most recent Limit events; 0 keeps all
}

type list struct {
	Items []event `json:"items"`
}

type event struct {
	Type           string     `json:"type"`
	Reason         string     `json:"reason"`
	Message        string     `json:"message"`
	Count          int        `json:"count"`
	LastTimestamp  *time.Time `json:"lastTimestamp"`
	EventTime      *time.Time `json:"eventTime"`
	InvolvedObject struct {
		Kind      string `json:"kind"`
		Namespace string `json:"namespace"`
		Name      string `json:"name"`
	} `json:"involvedObject"`
	Series *struct {
		Count            int        `json:"count"`
		LastObservedTime *time.Time `json:"lastObservedTime"`
	} `json:"series"`
}

// Compact returns one line per event, oldest first:
//
//	2026-09-23T09:41:07Z Warning BackOff pod/checkout-6d8f9c7b5d-x2x9k -n shop x62: Back-off restarting ...
//
// Older events carry count and lastTimestamp; newer ones carry eventTime and series.
// Both shapes come out the same.
func Compact(r io.Reader, opts Options) (text string, kept int, err error) {
	var l list
	if err := json.NewDecoder(r).Decode(&l); err != nil {
		return "", 0, fmt.Errorf("decode events: %w", err)
	}

	type line struct {
		at   time.Time
		text string
	}
	var lines []line
	for _, e := range l.Items {
		if opts.WarningsOnly && e.Type != "Warning" {
			continue
		}
		at, count := e.seen()
		obj := strings.ToLower(e.InvolvedObject.Kind) + "/" + e.InvolvedObject.Name
		if ns := e.InvolvedObject.Namespace; ns != "" {
			obj += " -n " + ns // nodes and other cluster-scoped objects have none
		}
		lines = append(lines, line{at, fmt.Sprintf("%s %s %s %s x%d: %s",
			at.UTC().Format(time.RFC3339), e.Type, e.Reason, obj, count, e.Message)})
	}

	sort.SliceStable(lines, func(i, j int) bool { return lines[i].at.Before(lines[j].at) })
	if opts.Limit > 0 && len(lines) > opts.Limit {
		lines = lines[len(lines)-opts.Limit:]
	}

	var b strings.Builder
	for _, l := range lines {
		b.WriteString(l.text)
		b.WriteByte('\n')
	}
	return b.String(), len(lines), nil
}

// seen returns when the event last happened and how many times.
func (e event) seen() (time.Time, int) {
	if e.Series != nil && e.Series.LastObservedTime != nil {
		return *e.Series.LastObservedTime, e.Series.Count
	}
	count := max(e.Count, 1)
	switch {
	case e.LastTimestamp != nil:
		return *e.LastTimestamp, count
	case e.EventTime != nil:
		return *e.EventTime, count
	}
	return time.Time{}, count
}

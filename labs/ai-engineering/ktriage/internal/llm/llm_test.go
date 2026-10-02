package llm

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"sync"
	"testing"
)

// step is one canned HTTP response.
type step struct {
	status      int
	file        string // body from testdata/
	body        string // inline body when file is empty
	contentType string
}

// replay starts a server that answers requests on path with steps in order and
// records each request body as a generic JSON map.
func replay(t *testing.T, path string, steps ...step) (url string, requests func() []map[string]any) {
	t.Helper()
	var mu sync.Mutex
	var got []map[string]any
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != path {
			t.Errorf("request path = %s, want %s", r.URL.Path, path)
		}
		var body map[string]any
		raw, _ := io.ReadAll(r.Body)
		_ = json.Unmarshal(raw, &body)

		mu.Lock()
		got = append(got, body)
		s := steps[min(len(got), len(steps))-1]
		mu.Unlock()

		payload := []byte(s.body)
		if s.file != "" {
			var err error
			if payload, err = os.ReadFile("testdata/" + s.file); err != nil {
				t.Fatal(err)
			}
		}
		ct := s.contentType
		if ct == "" {
			ct = "application/json"
		}
		w.Header().Set("Content-Type", ct)
		w.Header().Set("Retry-After-Ms", "1") // keep SDK backoff short in tests
		w.WriteHeader(s.status)
		_, _ = w.Write(payload)
	}))
	t.Cleanup(srv.Close)
	return srv.URL + "/", func() []map[string]any {
		mu.Lock()
		defer mu.Unlock()
		return got
	}
}

// at walks a decoded JSON body: at(body, "text", "format", "type").
func at(v any, keys ...any) any {
	for _, k := range keys {
		switch k := k.(type) {
		case string:
			m, _ := v.(map[string]any)
			v = m[k]
		case int:
			s, _ := v.([]any)
			if k >= len(s) {
				return nil
			}
			v = s[k]
		}
	}
	return v
}

var testReq = Request{
	Instructions:    "You triage Kubernetes events.",
	Input:           "2026-09-23T09:41:07Z Warning BackOff pod/checkout -n shop x62: Back-off",
	SchemaName:      "event_report",
	Schema:          map[string]any{"type": "object"},
	MaxOutputTokens: 4096,
}

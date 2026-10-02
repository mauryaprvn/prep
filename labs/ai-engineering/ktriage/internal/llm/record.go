package llm

import (
	"bytes"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sync/atomic"
)

// Recorder is an http.RoundTripper that saves every response body to Dir as
// 01-200.json, 02-429.json, ... so a live run can become a replay test.
// It reads each body fully before returning it, so streamed replies arrive all at once.
type Recorder struct {
	Dir  string
	Next http.RoundTripper // nil means http.DefaultTransport
	n    atomic.Int64
}

func (r *Recorder) RoundTrip(req *http.Request) (*http.Response, error) {
	next := r.Next
	if next == nil {
		next = http.DefaultTransport
	}
	res, err := next.RoundTrip(req)
	if err != nil {
		return nil, err
	}
	body, err := io.ReadAll(res.Body)
	res.Body.Close()
	if err != nil {
		return nil, err
	}
	name := filepath.Join(r.Dir, fmt.Sprintf("%02d-%d.json", r.n.Add(1), res.StatusCode))
	if err := os.WriteFile(name, body, 0o600); err != nil {
		return nil, err
	}
	res.Body = io.NopCloser(bytes.NewReader(body))
	return res, nil
}

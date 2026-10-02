// Package health holds the probe endpoints Kubernetes calls.
package health

import "net/http"

// Healthz reports that the process is up. The chart uses it for the liveness probe.
func Healthz() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok\n"))
	})
}

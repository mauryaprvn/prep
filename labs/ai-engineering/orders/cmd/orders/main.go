// Command orders serves the lab's orders API: a liveness endpoint and one route that needs the database.
package main

import (
	"errors"
	"log"
	"net/http"
	"os"
	"time"

	"example.com/orders/internal/health"
	"example.com/orders/internal/store"
)

func main() {
	pool := store.New(envOr("DB_ADDR", "localhost:5432"))

	mux := http.NewServeMux()
	mux.Handle("GET /healthz", health.Healthz())
	mux.HandleFunc("GET /orders", func(w http.ResponseWriter, r *http.Request) {
		if err := pool.Ping(r.Context()); err != nil {
			http.Error(w, "database unavailable", http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte("[]\n"))
	})

	srv := &http.Server{Addr: envOr("LISTEN_ADDR", ":8080"), Handler: mux, ReadHeaderTimeout: 5 * time.Second}
	log.Printf("orders listening on %s", srv.Addr)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

package events

import (
	"encoding/json"
	"net/http"
	"strings"
)

type Event struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
	Reason    string `json:"reason"`
}

type Handler struct {
	events []Event
}

func NewHandler(events []Event) http.Handler {
	return &Handler{events: append([]Event(nil), events...)}
}

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		w.Header().Set("Allow", http.MethodGet)
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}

	namespace := strings.TrimSpace(r.URL.Query().Get("namespace"))
	if namespace == "" {
		http.Error(w, "namespace is required", http.StatusBadRequest)
		return
	}

	matches := make([]Event, 0)
	for _, event := range h.events {
		matches = append(matches, event)
	}

	body, err := json.Marshal(matches)
	if err != nil {
		http.Error(w, "encode events", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_, _ = w.Write(append(body, '\n'))
}

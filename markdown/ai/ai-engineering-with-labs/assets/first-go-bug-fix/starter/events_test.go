package events

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"reflect"
	"testing"
)

func TestListEventsFiltersByNamespace(t *testing.T) {
	handler := NewHandler([]Event{
		{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"},
		{Namespace: "identity", Pod: "login-1", Reason: "OOMKilled"},
		{Namespace: "payments", Pod: "checkout-2", Reason: "FailedScheduling"},
	})

	tests := []struct {
		name       string
		namespace  string
		wantEvents []Event
	}{
		{
			name:      "only requested namespace",
			namespace: "payments",
			wantEvents: []Event{
				{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"},
				{Namespace: "payments", Pod: "checkout-2", Reason: "FailedScheduling"},
			},
		},
		{
			name:       "unknown namespace has no events",
			namespace:  "unknown",
			wantEvents: []Event{},
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			request := httptest.NewRequest(http.MethodGet, "/events?namespace="+tt.namespace, nil)
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, request)

			if response.Code != http.StatusOK {
				t.Fatalf("status = %d, want 200", response.Code)
			}

			var got []Event
			if err := json.Unmarshal(response.Body.Bytes(), &got); err != nil {
				t.Fatalf("decode response: %v", err)
			}
			if !reflect.DeepEqual(got, tt.wantEvents) {
				t.Fatalf("events = %#v, want %#v", got, tt.wantEvents)
			}
		})
	}
}

func TestListEventsRejectsMissingNamespace(t *testing.T) {
	request := httptest.NewRequest(http.MethodGet, "/events", nil)
	response := httptest.NewRecorder()
	NewHandler(nil).ServeHTTP(response, request)

	if response.Code != http.StatusBadRequest {
		t.Fatalf("status = %d, want 400", response.Code)
	}
}

func TestListEventsRejectsOtherMethods(t *testing.T) {
	request := httptest.NewRequest(http.MethodPost, "/events?namespace=payments", nil)
	response := httptest.NewRecorder()
	NewHandler(nil).ServeHTTP(response, request)

	if response.Code != http.StatusMethodNotAllowed {
		t.Fatalf("status = %d, want 405", response.Code)
	}
	if got := response.Header().Get("Allow"); got != http.MethodGet {
		t.Fatalf("Allow = %q, want GET", got)
	}
}

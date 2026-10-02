package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
)

func TestAskExecutesOneScopedToolCallAndReturnsItsResult(t *testing.T) {
	requestCount := 0
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requestCount++
		if r.Method != http.MethodPost || r.URL.Path != "/v1/responses" {
			t.Errorf("request = %s %s", r.Method, r.URL.Path)
		}
		if got := r.Header.Get("Authorization"); got != "Bearer test-key" {
			t.Errorf("Authorization = %q", got)
		}
		switch requestCount {
		case 1:
			var request firstRequest
			if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
				t.Fatalf("decode first request: %v", err)
			}
			if request.ToolChoice != (forcedToolChoice{Type: "function", Name: toolName}) || request.ParallelToolCalls || !request.Store {
				t.Errorf("tool control = %#v, parallel = %v, store = %v", request.ToolChoice, request.ParallelToolCalls, request.Store)
			}
			if len(request.Tools) != 1 || !request.Tools[0].Strict || request.Tools[0].Parameters["additionalProperties"] != false {
				t.Errorf("tool schema = %#v", request.Tools)
			}
			if got := request.Tools[0].Parameters["required"]; !reflect.DeepEqual(got, []any{"namespace", "pod"}) {
				t.Errorf("required = %#v", got)
			}
			w.Header().Set("X-Request-ID", "req_first")
			_, _ = w.Write([]byte(`{"id":"resp_first","status":"completed","output":[{"type":"reasoning"},{"type":"function_call","name":"get_pod_events","call_id":"call_1","arguments":"{\"namespace\":\"payments\",\"pod\":\"checkout-1\"}"}]}`))
		case 2:
			var request followupRequest
			if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
				t.Fatalf("decode follow-up request: %v", err)
			}
			if request.PreviousResponseID != "resp_first" || request.ToolChoice != "none" || request.Instructions != instructions {
				t.Errorf("follow-up state = %#v", request)
			}
			if len(request.Input) != 1 || request.Input[0].Type != "function_call_output" || request.Input[0].CallID != "call_1" {
				t.Fatalf("tool output item = %#v", request.Input)
			}
			var output toolResult
			if err := json.Unmarshal([]byte(request.Input[0].Output), &output); err != nil {
				t.Fatalf("decode tool output: %v", err)
			}
			if output.Namespace != "payments" || output.Pod != "checkout-1" || len(output.Events) != 2 {
				t.Fatalf("tool output = %#v", output)
			}
			for _, event := range output.Events {
				if event.Namespace != "payments" || event.Pod != "checkout-1" {
					t.Fatalf("out-of-scope event = %#v", event)
				}
			}
			w.Header().Set("X-Request-ID", "req_final")
			_, _ = w.Write([]byte(`{"id":"resp_final","status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"The saved events show a restart backoff; check the container logs for the cause."}]}]}`))
		default:
			t.Fatalf("unexpected request %d", requestCount)
		}
	}))
	store := Store{Events: []PodEvent{
		{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"},
		{Namespace: "identity", Pod: "login-1", Reason: "OOMKilled"},
		{Namespace: "payments", Pod: "checkout-1", Reason: "Pulled"},
	}}
	answer, err := client.Ask(context.Background(), Scope{AllowedNamespace: "payments", Pod: "checkout-1"}, store)
	if err != nil {
		t.Fatal(err)
	}
	if requestCount != 2 || len(answer.Events) != 2 || answer.CallID != "call_1" || answer.FirstRequestID != "req_first" || answer.FinalRequestID != "req_final" {
		t.Fatalf("answer = %#v, requests = %d", answer, requestCount)
	}
}

func TestAskRejectsOutOfScopeCallBeforeSecondRequest(t *testing.T) {
	requestCount := 0
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		requestCount++
		_, _ = w.Write([]byte(`{"id":"resp_first","status":"completed","output":[{"type":"function_call","name":"get_pod_events","call_id":"call_1","arguments":"{\"namespace\":\"identity\",\"pod\":\"login-1\"}"}]}`))
	}))
	_, err := client.Ask(context.Background(), Scope{AllowedNamespace: "payments", Pod: "checkout-1"}, Store{})
	if err == nil || !strings.Contains(err.Error(), "outside caller scope") || requestCount != 1 {
		t.Fatalf("error = %v, requests = %d", err, requestCount)
	}
}

func TestValidateToolCallRejectsBadArguments(t *testing.T) {
	scope := Scope{AllowedNamespace: "payments", Pod: "checkout-1"}
	tests := []struct {
		name      string
		tool      string
		arguments string
	}{
		{"unknown tool", "delete_pod", `{"namespace":"payments","pod":"checkout-1"}`},
		{"malformed JSON", toolName, `{"namespace":`},
		{"missing pod", toolName, `{"namespace":"payments"}`},
		{"extra field", toolName, `{"namespace":"payments","pod":"checkout-1","force":true}`},
		{"second JSON value", toolName, `{"namespace":"payments","pod":"checkout-1"}{}`},
		{"different pod", toolName, `{"namespace":"payments","pod":"checkout-2"}`},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if _, err := validateToolCall(test.tool, test.arguments, scope); err == nil {
				t.Fatal("expected tool call to be rejected")
			}
		})
	}
}

func TestStoreCapsMatchingEvents(t *testing.T) {
	store := Store{Events: []PodEvent{{Namespace: "identity", Pod: "login-1", Reason: "other"}}}
	for i := range 8 {
		store.Events = append(store.Events, PodEvent{Namespace: "payments", Pod: "checkout-1", Reason: fmt.Sprintf("event-%d", i)})
	}
	result := store.GetPodEvents(toolArguments{Namespace: "payments", Pod: "checkout-1"})
	if len(result.Events) != 5 || result.Events[0].Reason != "event-0" || result.Events[4].Reason != "event-4" {
		t.Fatalf("events = %#v", result.Events)
	}
}

func TestAskRejectsMissingFunctionCall(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{"id":"resp_first","status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"No tool needed"}]}]}`))
	}))
	_, err := client.Ask(context.Background(), Scope{AllowedNamespace: "payments", Pod: "checkout-1"}, Store{})
	if err == nil || !strings.Contains(err.Error(), "expected one function call") {
		t.Fatalf("error = %v", err)
	}
}

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(request *http.Request) (*http.Response, error) {
	return f(request)
}

func mockClient(handler http.Handler) Client {
	httpClient := &http.Client{Transport: roundTripFunc(func(request *http.Request) (*http.Response, error) {
		if err := request.Context().Err(); err != nil {
			return nil, err
		}
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, request)
		return response.Result(), nil
	})}
	return Client{APIKey: "test-key", Model: "test-model", HTTPClient: httpClient, endpoint: "https://example.test/v1/responses"}
}

package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestRunReadsEventsThenRunbookThenAnswers(t *testing.T) {
	requests := 0
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests++
		if r.Method != http.MethodPost || r.URL.Path != "/v1/responses" {
			t.Errorf("request = %s %s", r.Method, r.URL.Path)
		}
		if r.Header.Get("Authorization") != "Bearer test-key" {
			t.Errorf("Authorization = %q", r.Header.Get("Authorization"))
		}
		var request responseRequest
		if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
			t.Fatal(err)
		}
		if request.Instructions != instructions || request.ToolChoice != "auto" || request.ParallelToolCalls || request.Store {
			t.Errorf("loop controls = %#v", request)
		}
		if len(request.Tools) != 2 || !request.Tools[0].Strict || !request.Tools[1].Strict {
			t.Errorf("tools = %#v", request.Tools)
		}
		w.Header().Set("X-Request-ID", fmt.Sprintf("req_%d", requests))
		switch requests {
		case 1:
			if len(request.Input) != 1 {
				t.Fatalf("first input items = %d", len(request.Input))
			}
			writeResponse(t, w, "resp_1", json.RawMessage(`{"type":"reasoning","id":"rs_1","encrypted_content":"opaque"}`),
				toolCall(eventsToolName, "call_events", `{"namespace":"payments","pod":"checkout-1"}`))
		case 2:
			if len(request.Input) != 4 || !strings.Contains(string(request.Input[1]), `"encrypted_content":"opaque"`) {
				t.Fatalf("second input does not replay all output: %#v", request.Input)
			}
			var output functionCallOutput
			if err := json.Unmarshal(request.Input[3], &output); err != nil {
				t.Fatal(err)
			}
			if output.CallID != "call_events" || !strings.Contains(output.Output, `"source":"saved_pod_events"`) || strings.Contains(output.Output, "identity") {
				t.Fatalf("event output = %#v", output)
			}
			writeResponse(t, w, "resp_2", toolCall(runbookToolName, "call_runbook", `{"reason":"BackOff"}`))
		case 3:
			if len(request.Input) != 6 {
				t.Fatalf("third input items = %d", len(request.Input))
			}
			var output functionCallOutput
			if err := json.Unmarshal(request.Input[5], &output); err != nil {
				t.Fatal(err)
			}
			if output.CallID != "call_runbook" || !strings.Contains(output.Output, `"source":"saved_runbook"`) {
				t.Fatalf("runbook output = %#v", output)
			}
			writeResponse(t, w, "resp_3",
				json.RawMessage(`{"type":"message","role":"assistant","phase":"commentary","content":[{"type":"output_text","text":"I am checking the result."}]}`),
				textItem("Saved pod events show BackOff. Check previous container logs; the cause is still unknown."))
		default:
			t.Fatalf("unexpected request %d", requests)
		}
	}))
	store := Store{
		Events: []PodEvent{
			{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"},
			{Namespace: "identity", Pod: "login-1", Reason: "OOMKilled"},
		},
		Runbooks: map[string]string{"BackOff": "Inspect previous container logs."},
	}
	result, err := (Runner{Client: client}).Run(context.Background(), testScope(), store)
	if err != nil {
		t.Fatal(err)
	}
	if requests != 3 || result.ToolCalls != 2 || len(result.Trace) != 3 || !strings.Contains(result.Answer, "Check previous container logs") {
		t.Fatalf("result = %#v, requests = %d", result, requests)
	}
	if result.Trace[0].Tool != eventsToolName || result.Trace[1].Tool != runbookToolName || result.Trace[2].Tool != "" {
		t.Fatalf("trace = %#v", result.Trace)
	}
}

func TestRunStopsBeforeAnUnneededToolRead(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		writeResponse(t, w, "resp_1", toolCall(eventsToolName, "call_1", `{"namespace":"payments","pod":"checkout-1"}`))
	}))
	result, err := (Runner{Client: client, MaxModelSteps: 1}).Run(context.Background(), testScope(), Store{})
	if !errors.Is(err, ErrStepLimit) || result.ToolCalls != 0 || len(result.Trace) != 1 {
		t.Fatalf("result = %#v, error = %v", result, err)
	}
}

func TestRunRequiresEventEvidence(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		writeResponse(t, w, "resp_1", textItem("Maybe the application crashed."))
	}))
	_, err := (Runner{Client: client}).Run(context.Background(), testScope(), Store{})
	if !errors.Is(err, ErrNeedEvidence) {
		t.Fatalf("error = %v", err)
	}
}

func TestRunKeepsRequestIDOnHTTPFailure(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("X-Request-ID", "req_limited")
		w.WriteHeader(http.StatusTooManyRequests)
	}))
	result, err := (Runner{Client: client}).Run(context.Background(), testScope(), Store{})
	if err == nil || !strings.Contains(err.Error(), "HTTP 429") || len(result.Trace) != 1 || result.Trace[0].RequestID != "req_limited" {
		t.Fatalf("result = %#v, error = %v", result, err)
	}
}

func TestRunRejectsOutOfScopeCallBeforeAnotherRequest(t *testing.T) {
	requests := 0
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		requests++
		writeResponse(t, w, "resp_1", toolCall(eventsToolName, "call_1", `{"namespace":"identity","pod":"login-1"}`))
	}))
	result, err := (Runner{Client: client}).Run(context.Background(), testScope(), Store{})
	if err == nil || !strings.Contains(err.Error(), "outside caller scope") || requests != 1 || result.ToolCalls != 0 {
		t.Fatalf("result = %#v, error = %v, requests = %d", result, err, requests)
	}
}

func TestRunRejectsDuplicateToolCall(t *testing.T) {
	requests := 0
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		requests++
		writeResponse(t, w, fmt.Sprintf("resp_%d", requests),
			toolCall(eventsToolName, fmt.Sprintf("call_%d", requests), `{"namespace":"payments","pod":"checkout-1"}`))
	}))
	result, err := (Runner{Client: client}).Run(context.Background(), testScope(), Store{})
	if !errors.Is(err, ErrDuplicateCall) || result.ToolCalls != 1 || requests != 2 {
		t.Fatalf("result = %#v, error = %v, requests = %d", result, err, requests)
	}
}

func TestRunEnforcesToolBudget(t *testing.T) {
	requests := 0
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		requests++
		if requests == 1 {
			writeResponse(t, w, "resp_1", toolCall(eventsToolName, "call_1", `{"namespace":"payments","pod":"checkout-1"}`))
			return
		}
		writeResponse(t, w, "resp_2", toolCall(runbookToolName, "call_2", `{"reason":"BackOff"}`))
	}))
	result, err := (Runner{Client: client, MaxToolCalls: 1}).Run(context.Background(), testScope(), Store{})
	if !errors.Is(err, ErrToolLimit) || result.ToolCalls != 1 || requests != 2 {
		t.Fatalf("result = %#v, error = %v, requests = %d", result, err, requests)
	}
}

func TestValidateCallRejectsExtraFieldsAndStoreCapsResults(t *testing.T) {
	if _, err := validateCall(eventsToolName, `{"namespace":"payments","pod":"checkout-1","force":true}`, testScope()); err == nil {
		t.Fatal("expected extra field to fail")
	}
	call, err := validateCall(eventsToolName, `{"namespace":"payments","pod":"checkout-1"}`, testScope())
	if err != nil {
		t.Fatal(err)
	}
	store := Store{Events: []PodEvent{{Namespace: "identity", Pod: "login-1", Reason: "other"}}}
	for i := range 8 {
		store.Events = append(store.Events, PodEvent{Namespace: "payments", Pod: "checkout-1", Reason: fmt.Sprintf("event-%d", i)})
	}
	output, err := store.Execute(call)
	if err != nil {
		t.Fatal(err)
	}
	var parsed struct {
		Events []PodEvent `json:"events"`
	}
	if err := json.Unmarshal(output, &parsed); err != nil {
		t.Fatal(err)
	}
	if len(parsed.Events) != maxEvents || parsed.Events[0].Reason != "event-0" || parsed.Events[4].Reason != "event-4" {
		t.Fatalf("events = %#v", parsed.Events)
	}
}

func TestToolOutputMarksTruncation(t *testing.T) {
	call, err := validateCall(runbookToolName, `{"reason":"BackOff"}`, testScope())
	if err != nil {
		t.Fatal(err)
	}
	output, err := (Store{Runbooks: map[string]string{"BackOff": strings.Repeat("x", maxRunbookRunes+1)}}).Execute(call)
	if err != nil {
		t.Fatal(err)
	}
	var parsed struct {
		Runbook string `json:"runbook"`
	}
	if err := json.Unmarshal(output, &parsed); err != nil {
		t.Fatal(err)
	}
	if len([]rune(parsed.Runbook)) != maxRunbookRunes || !strings.HasSuffix(parsed.Runbook, "…") {
		t.Fatalf("runbook length = %d, suffix missing = %v", len([]rune(parsed.Runbook)), !strings.HasSuffix(parsed.Runbook, "…"))
	}
}

func testScope() Scope {
	return Scope{AllowedNamespace: "payments", Pod: "checkout-1"}
}

func toolCall(name, callID, arguments string) json.RawMessage {
	data, _ := json.Marshal(map[string]string{
		"type": "function_call", "name": name, "call_id": callID, "arguments": arguments,
	})
	return data
}

func textItem(value string) json.RawMessage {
	data, _ := json.Marshal(map[string]any{
		"type": "message", "role": "assistant", "phase": "final_answer", "content": []map[string]string{
			{"type": "output_text", "text": value},
		},
	})
	return data
}

func writeResponse(t *testing.T, w http.ResponseWriter, id string, items ...json.RawMessage) {
	t.Helper()
	w.Header().Set("Content-Type", "application/json")
	if err := json.NewEncoder(w).Encode(responseBody{ID: id, Status: "completed", Output: items}); err != nil {
		t.Fatal(err)
	}
}

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(request *http.Request) (*http.Response, error) {
	return f(request)
}

func mockClient(handler http.Handler) Client {
	return Client{
		APIKey: "test-key", Model: "test-model", endpoint: "https://example.test/v1/responses",
		HTTPClient: &http.Client{Transport: roundTripFunc(func(request *http.Request) (*http.Response, error) {
			if err := request.Context().Err(); err != nil {
				return nil, err
			}
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, request)
			return response.Result(), nil
		})},
	}
}

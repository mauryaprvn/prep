package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
)

func TestTriageSendsStrictSchemaAndReturnsStruct(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/v1/responses" {
			t.Errorf("request = %s %s", r.Method, r.URL.Path)
		}
		if got := r.Header.Get("Authorization"); got != "Bearer test-key" {
			t.Errorf("Authorization = %q", got)
		}
		var request responseRequest
		if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
			t.Fatalf("decode request: %v", err)
		}
		if request.Model != "test-model" || !strings.Contains(request.Input, "Reason: BackOff") {
			t.Errorf("model = %q, input = %q", request.Model, request.Input)
		}
		format := request.Text.Format
		if format.Type != "json_schema" || format.Name != "incident_triage" || !format.Strict {
			t.Errorf("format = %#v", format)
		}
		if format.Schema["additionalProperties"] != false {
			t.Errorf("additionalProperties = %v", format.Schema["additionalProperties"])
		}
		if got := format.Schema["required"]; !reflect.DeepEqual(got, []any{"category", "severity", "observed_reason", "summary", "unknowns", "next_check"}) {
			t.Errorf("required = %#v", got)
		}
		properties, ok := format.Schema["properties"].(map[string]any)
		if !ok {
			t.Fatalf("properties = %#v", format.Schema["properties"])
		}
		category, ok := properties["category"].(map[string]any)
		if !ok || !reflect.DeepEqual(category["enum"], []any{"restart", "scheduling", "resource", "unknown"}) {
			t.Errorf("category schema = %#v", properties["category"])
		}

		w.Header().Set("X-Request-ID", "req_test")
		_, _ = w.Write(modelResponse(validTriageJSON))
	}))
	result, err := client.Triage(context.Background(), Event{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"})
	if err != nil {
		t.Fatal(err)
	}
	if result.Triage.Category != "unknown" || result.Triage.ObservedReason != "BackOff" {
		t.Fatalf("triage = %#v", result.Triage)
	}
	if result.RequestID != "req_test" || result.InputTokens != 40 || result.OutputTokens != 30 {
		t.Fatalf("metadata = %#v", result)
	}
}

func TestDecodeTriageRejectsBadContent(t *testing.T) {
	event := Event{Reason: "BackOff"}
	tests := []struct {
		name string
		text string
	}{
		{"malformed JSON", `{"category":`},
		{"unknown field", strings.Replace(validTriageJSON, `"next_check":"Read container logs"`, `"next_check":"Read container logs","action":"restart"`, 1)},
		{"invalid category", strings.Replace(validTriageJSON, `"category":"unknown"`, `"category":"magic"`, 1)},
		{"wrong observed reason", strings.Replace(validTriageJSON, `"observed_reason":"BackOff"`, `"observed_reason":"OOMKilled"`, 1)},
		{"no unknowns", strings.Replace(validTriageJSON, `"unknowns":["Cause of retry delay"]`, `"unknowns":[]`, 1)},
		{"trailing JSON", validTriageJSON + `{}`},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if _, err := decodeTriage(test.text, event); err == nil {
				t.Fatal("expected invalid triage to fail")
			}
		})
	}
}

func TestTriageHandlesIncompleteAndRefusal(t *testing.T) {
	tests := []struct {
		name string
		body string
		want error
	}{
		{"incomplete", `{"status":"incomplete","incomplete_details":{"reason":"max_output_tokens"}}`, ErrIncomplete},
		{"refusal", `{"status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"refusal","refusal":"Cannot help"}]}]}`, ErrRefused},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				_, _ = w.Write([]byte(test.body))
			}))
			_, err := client.Triage(context.Background(), Event{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"})
			if !errors.Is(err, test.want) {
				t.Fatalf("error = %v, want %v", err, test.want)
			}
		})
	}
}

func TestTriageReportsHTTPStatus(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("X-Request-ID", "req_denied")
		w.WriteHeader(http.StatusUnauthorized)
		_, _ = w.Write([]byte(`{"error":{"message":"invalid API key"}}`))
	}))
	_, err := client.Triage(context.Background(), Event{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"})
	if err == nil || !strings.Contains(err.Error(), "HTTP 401") || !strings.Contains(err.Error(), "req_denied") {
		t.Fatalf("error = %v", err)
	}
}

func TestTriageRejectsMissingInputBeforeHTTP(t *testing.T) {
	client := mockClient(http.HandlerFunc(func(_ http.ResponseWriter, _ *http.Request) {
		t.Fatal("HTTP should not run for an invalid event")
	}))
	_, err := client.Triage(context.Background(), Event{Namespace: "payments", Reason: "BackOff"})
	if err == nil || !strings.Contains(err.Error(), "pod") {
		t.Fatalf("error = %v", err)
	}
}

func TestTriageRejectsSemanticallyInvalidModelResponse(t *testing.T) {
	invalid := strings.Replace(validTriageJSON, `"observed_reason":"BackOff"`, `"observed_reason":"OOMKilled"`, 1)
	client := mockClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write(modelResponse(invalid))
	}))
	_, err := client.Triage(context.Background(), Event{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"})
	if !errors.Is(err, ErrInvalidOutput) {
		t.Fatalf("error = %v, want ErrInvalidOutput", err)
	}
}

const validTriageJSON = `{"category":"unknown","severity":"unknown","observed_reason":"BackOff","summary":"The event shows a retry delay, but not its cause.","unknowns":["Cause of retry delay"],"next_check":"Read container logs"}`

func modelResponse(outputText string) []byte {
	encodedText, _ := json.Marshal(outputText)
	return []byte(fmt.Sprintf(`{"id":"resp_test","model":"test-model","status":"completed","output":[{"type":"reasoning"},{"type":"message","role":"assistant","content":[{"type":"output_text","text":%s}]}],"usage":{"input_tokens":40,"output_tokens":30}}`, encodedText))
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

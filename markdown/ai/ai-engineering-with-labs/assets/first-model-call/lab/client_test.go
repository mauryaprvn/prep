package main

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestExplainSendsRequestAndReadsText(t *testing.T) {
	httpClient := fakeHTTPClient(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/v1/responses" {
			t.Errorf("request = %s %s", r.Method, r.URL.Path)
		}
		if got := r.Header.Get("Authorization"); got != "Bearer test-key" {
			t.Errorf("Authorization = %q", got)
		}
		if got := r.Header.Get("Content-Type"); got != "application/json" {
			t.Errorf("Content-Type = %q", got)
		}

		var body responseRequest
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Fatalf("decode request: %v", err)
		}
		if body.Model != "test-model" || body.Instructions != instructions {
			t.Errorf("model = %q, instructions = %q", body.Model, body.Instructions)
		}
		if !strings.Contains(body.Input, "Namespace: payments") || !strings.Contains(body.Input, "Reason: BackOff") {
			t.Errorf("input = %q", body.Input)
		}

		w.Header().Set("X-Request-ID", "req_test")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{
			"id":"resp_test","model":"test-model","status":"completed",
			"output":[
				{"type":"reasoning"},
				{"type":"message","role":"assistant","content":[{"type":"output_text","text":"Check the container logs."}]}
			],
			"usage":{"input_tokens":25,"output_tokens":9}
		}`))
	}))

	client := Client{APIKey: "test-key", Model: "test-model", HTTPClient: httpClient, endpoint: "https://example.test/v1/responses"}
	result, err := client.Explain(context.Background(), Event{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"})
	if err != nil {
		t.Fatal(err)
	}
	if result.Text != "Check the container logs." || result.RequestID != "req_test" || result.ResponseID != "resp_test" {
		t.Fatalf("result = %#v", result)
	}
	if result.InputTokens != 25 || result.OutputTokens != 9 {
		t.Fatalf("usage = %d/%d", result.InputTokens, result.OutputTokens)
	}
}

func TestExplainReportsHTTPError(t *testing.T) {
	httpClient := fakeHTTPClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("X-Request-ID", "req_denied")
		w.WriteHeader(http.StatusUnauthorized)
		_, _ = w.Write([]byte(`{"error":{"message":"invalid API key"}}`))
	}))

	client := Client{APIKey: "test-key", Model: "test-model", HTTPClient: httpClient, endpoint: "https://example.test/v1/responses"}
	_, err := client.Explain(context.Background(), Event{})
	if err == nil || !strings.Contains(err.Error(), "HTTP 401") || !strings.Contains(err.Error(), "req_denied") {
		t.Fatalf("error = %v", err)
	}
}

func TestExplainRejectsIncompleteResponse(t *testing.T) {
	httpClient := fakeHTTPClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"status":"incomplete","incomplete_details":{"reason":"max_output_tokens"},"output":[]}`))
	}))

	client := Client{APIKey: "test-key", Model: "test-model", HTTPClient: httpClient, endpoint: "https://example.test/v1/responses"}
	_, err := client.Explain(context.Background(), Event{})
	if err == nil || !strings.Contains(err.Error(), "max_output_tokens") {
		t.Fatalf("error = %v", err)
	}
}

func TestExplainRespectsCancellation(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	client := Client{APIKey: "test-key", Model: "test-model", HTTPClient: fakeHTTPClient(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))}
	_, err := client.Explain(ctx, Event{})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("error = %v, want context.Canceled", err)
	}
}

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(request *http.Request) (*http.Response, error) {
	return f(request)
}

func fakeHTTPClient(handler http.Handler) *http.Client {
	return &http.Client{Transport: roundTripFunc(func(request *http.Request) (*http.Response, error) {
		if err := request.Context().Err(); err != nil {
			return nil, err
		}
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, request)
		return response.Result(), nil
	})}
}

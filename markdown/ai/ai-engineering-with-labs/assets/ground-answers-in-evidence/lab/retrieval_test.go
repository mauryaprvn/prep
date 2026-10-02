package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestKeywordMissAndExactHit(t *testing.T) {
	docs := visibleDocs("payments", corpus)
	if got := keywordSearch("workload placement blocked by compute capacity", docs, 1); len(got) != 0 {
		t.Fatalf("expected a lexical miss, got %+v", got)
	}
	got := keywordSearch("FailedScheduling Insufficient cpu", docs, 1)
	if len(got) != 1 || got[0].Doc.ID != "runbook-cpu" {
		t.Fatalf("expected CPU runbook, got %+v", got)
	}
}

func TestScopeAndGrounding(t *testing.T) {
	docs := visibleDocs("payments", corpus)
	for _, doc := range docs {
		if doc.ID == "runbook-auth" {
			t.Fatal("identity runbook crossed scope boundary")
		}
	}
	hits, err := vectorSearch([]float64{0.9, 0.1}, docs, toyVectors(docs), 1)
	if err != nil || len(hits) != 1 || hits[0].Doc.ID != "runbook-cpu" {
		t.Fatalf("wrong vector result: %+v, %v", hits, err)
	}
	event := Event{"e1", "payments", "checkout-1", "FailedScheduling", "Insufficient cpu"}
	if got := report(event, hits); !strings.Contains(got, "[e1]") || !strings.Contains(got, "[runbook-cpu]") {
		t.Fatalf("missing source IDs: %s", got)
	}
	if got := report(event, []Hit{{Doc: corpus[1]}}); !strings.Contains(got, "more evidence is needed") {
		t.Fatalf("wrong runbook should not justify guidance: %s", got)
	}
}

func TestEmbeddingWireContract(t *testing.T) {
	transport := roundTripFunc(func(r *http.Request) (*http.Response, error) {
		if r.URL.Path != "/v1/embeddings" || r.Header.Get("Authorization") != "Bearer test-key" {
			t.Errorf("wrong request path or authorization")
		}
		var body struct {
			Model string   `json:"model"`
			Input []string `json:"input"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Model != embeddingModel || len(body.Input) != 2 {
			t.Errorf("wrong request body: %+v, %v", body, err)
		}
		return &http.Response{
			StatusCode: http.StatusOK,
			Body:       io.NopCloser(strings.NewReader(`{"model":"text-embedding-3-small","data":[{"index":1,"embedding":[0,1]},{"index":0,"embedding":[1,0]}]}`)),
			Header:     make(http.Header),
		}, nil
	})
	client := EmbeddingClient{APIKey: "test-key", HTTP: &http.Client{Transport: transport}}
	vectors, err := client.Embed(context.Background(), []string{"cpu", "image"})
	if err != nil || vectors[0][0] != 1 || vectors[1][1] != 1 {
		t.Fatalf("embedding index mapping failed: %v, %v", vectors, err)
	}
}

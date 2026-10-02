package main

import (
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"unicode"
)

type Document struct {
	ID        string
	Scope     string
	AppliesTo string
	Text      string
	NextCheck string
	ToyVector []float64
}

type Event struct {
	ID, Namespace, Pod, Reason, Message string
}

type Hit struct {
	Doc   Document
	Score float64
}

// The corpus is saved training data. None of these statements describes a live pod.
var corpus = []Document{
	{
		ID: "runbook-cpu", Scope: "payments", AppliesTo: "FailedScheduling",
		Text:      "FailedScheduling Insufficient cpu: compare the pod CPU request with eligible nodes' allocatable and requested CPU.",
		NextCheck: "Compare the pod CPU request with eligible nodes' allocatable and requested CPU.",
		ToyVector: []float64{1, 0},
	},
	{
		ID: "runbook-image", Scope: "payments", AppliesTo: "ImagePullBackOff",
		Text:      "ImagePullBackOff: inspect the image name, registry access, and image pull events.",
		NextCheck: "Inspect the image name and image pull events.",
		ToyVector: []float64{0, 1},
	},
	{
		ID: "runbook-auth", Scope: "identity", AppliesTo: "Unauthorized",
		Text:      "Unauthorized: inspect service-account permissions and authentication failures.",
		NextCheck: "Inspect the service-account permissions.",
		ToyVector: []float64{0.7, 0.7},
	},
}

func visibleDocs(scope string, docs []Document) []Document {
	var out []Document
	for _, doc := range docs {
		if doc.Scope == scope {
			out = append(out, doc)
		}
	}
	return out
}

var stop = map[string]bool{
	"a": true, "and": true, "by": true, "for": true, "is": true,
	"of": true, "the": true, "to": true, "with": true,
}

func terms(s string) map[string]bool {
	words := strings.FieldsFunc(strings.ToLower(s), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsDigit(r)
	})
	out := make(map[string]bool, len(words))
	for _, word := range words {
		if !stop[word] {
			out[word] = true
		}
	}
	return out
}

func keywordSearch(query string, docs []Document, limit int) []Hit {
	queryTerms := terms(query)
	var hits []Hit
	for _, doc := range docs {
		count := 0
		docTerms := terms(doc.Text)
		for term := range queryTerms {
			if docTerms[term] {
				count++
			}
		}
		if count > 0 {
			hits = append(hits, Hit{Doc: doc, Score: float64(count)})
		}
	}
	sortHits(hits)
	return take(hits, limit)
}

func cosine(a, b []float64) (float64, error) {
	if len(a) == 0 || len(a) != len(b) {
		return 0, errors.New("vectors must have the same nonzero dimension")
	}
	var dot, aa, bb float64
	for i := range a {
		if math.IsNaN(a[i]) || math.IsNaN(b[i]) || math.IsInf(a[i], 0) || math.IsInf(b[i], 0) {
			return 0, errors.New("vector contains a nonfinite value")
		}
		dot += a[i] * b[i]
		aa += a[i] * a[i]
		bb += b[i] * b[i]
	}
	if aa == 0 || bb == 0 {
		return 0, errors.New("zero vector has no cosine similarity")
	}
	return dot / (math.Sqrt(aa) * math.Sqrt(bb)), nil
}

func vectorSearch(query []float64, docs []Document, vectors [][]float64, limit int) ([]Hit, error) {
	if len(docs) != len(vectors) {
		return nil, errors.New("each document needs one vector")
	}
	var hits []Hit
	for i, doc := range docs {
		score, err := cosine(query, vectors[i])
		if err != nil {
			return nil, fmt.Errorf("score %s: %w", doc.ID, err)
		}
		hits = append(hits, Hit{Doc: doc, Score: score})
	}
	sortHits(hits)
	return take(hits, limit), nil
}

func toyVectors(docs []Document) [][]float64 {
	out := make([][]float64, len(docs))
	for i, doc := range docs {
		out[i] = doc.ToyVector
	}
	return out
}

func sortHits(hits []Hit) {
	sort.Slice(hits, func(i, j int) bool {
		if hits[i].Score == hits[j].Score {
			return hits[i].Doc.ID < hits[j].Doc.ID
		}
		return hits[i].Score > hits[j].Score
	})
}

func take(hits []Hit, limit int) []Hit {
	if limit < 0 {
		limit = 0
	}
	if limit < len(hits) {
		return hits[:limit]
	}
	return hits
}

func report(event Event, hits []Hit) string {
	observed := fmt.Sprintf("Saved event [%s] for %s/%s reports %s: %s.",
		event.ID, event.Namespace, event.Pod, event.Reason, event.Message)
	for _, hit := range hits {
		if hit.Doc.Scope == event.Namespace && hit.Doc.AppliesTo == event.Reason {
			return observed + fmt.Sprintf(" Runbook [%s] suggests: %s The runbook is guidance, not a current cluster observation.",
				hit.Doc.ID, hit.Doc.NextCheck)
		}
	}
	return observed + " No retrieved runbook supports a next check; more evidence is needed."
}

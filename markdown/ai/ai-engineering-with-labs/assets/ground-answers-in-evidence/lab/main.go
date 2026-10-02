package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"os"
	"time"
)

func main() {
	mode := flag.String("mode", "keyword", "keyword, toy, or openai")
	query := flag.String("query", "workload placement blocked by compute capacity", "search query")
	flag.Parse()

	event := Event{
		ID: "e1", Namespace: "payments", Pod: "checkout-1",
		Reason: "FailedScheduling", Message: "Insufficient cpu",
	}
	visible := visibleDocs("payments", corpus)
	var hits []Hit
	var err error

	switch *mode {
	case "keyword":
		hits = keywordSearch(*query, visible, 1)
	case "toy":
		// These coordinates are hand-written for the geometry exercise.
		hits, err = vectorSearch([]float64{0.9, 0.1}, visible, toyVectors(visible), 1)
	case "openai":
		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		defer cancel()
		client := EmbeddingClient{APIKey: os.Getenv("OPENAI_API_KEY")}
		texts := make([]string, 0, len(visible)+1)
		for _, doc := range visible {
			texts = append(texts, doc.Text)
		}
		texts = append(texts, *query)
		vectors, embedErr := client.Embed(ctx, texts)
		if embedErr != nil {
			log.Fatal(embedErr)
		}
		hits, err = vectorSearch(vectors[len(vectors)-1], visible, vectors[:len(visible)], 1)
	default:
		log.Fatalf("unknown mode %q", *mode)
	}
	if err != nil {
		log.Fatal(err)
	}
	if len(hits) == 0 {
		fmt.Println("retrieved: none")
	} else {
		for _, hit := range hits {
			fmt.Printf("retrieved: %s score=%.3f\n", hit.Doc.ID, hit.Score)
		}
	}
	fmt.Println(report(event, hits))
}

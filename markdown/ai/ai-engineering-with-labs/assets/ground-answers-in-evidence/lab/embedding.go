package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

const embeddingModel = "text-embedding-3-small"

type EmbeddingClient struct {
	APIKey   string
	Endpoint string // Optional test endpoint. The default is OpenAI's API.
	HTTP     *http.Client
}

func (c EmbeddingClient) Embed(ctx context.Context, texts []string) ([][]float64, error) {
	if c.APIKey == "" {
		return nil, errors.New("OPENAI_API_KEY is required for openai mode")
	}
	if len(texts) == 0 {
		return nil, errors.New("no texts to embed")
	}
	for _, text := range texts {
		if strings.TrimSpace(text) == "" {
			return nil, errors.New("empty text cannot be embedded")
		}
	}
	body, err := json.Marshal(struct {
		Model          string   `json:"model"`
		Input          []string `json:"input"`
		EncodingFormat string   `json:"encoding_format"`
	}{embeddingModel, texts, "float"})
	if err != nil {
		return nil, err
	}
	endpoint := c.Endpoint
	if endpoint == "" {
		endpoint = "https://api.openai.com/v1/embeddings"
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+c.APIKey)
	req.Header.Set("Content-Type", "application/json")
	client := c.HTTP
	if client == nil {
		client = &http.Client{Timeout: 15 * time.Second}
	}
	resp, err := client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("embedding request: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("embedding API returned HTTP %d (request ID %s)",
			resp.StatusCode, resp.Header.Get("x-request-id"))
	}
	var result struct {
		Model string `json:"model"`
		Data  []struct {
			Index     int       `json:"index"`
			Embedding []float64 `json:"embedding"`
		} `json:"data"`
	}
	dec := json.NewDecoder(io.LimitReader(resp.Body, 8<<20))
	if err := dec.Decode(&result); err != nil {
		return nil, fmt.Errorf("decode embedding response: %w", err)
	}
	if result.Model != embeddingModel || len(result.Data) != len(texts) {
		return nil, errors.New("embedding model or result count changed")
	}
	vectors := make([][]float64, len(texts))
	seen := make([]bool, len(texts))
	for _, item := range result.Data {
		if item.Index < 0 || item.Index >= len(texts) || seen[item.Index] || len(item.Embedding) == 0 {
			return nil, errors.New("invalid embedding index or empty vector")
		}
		seen[item.Index] = true
		vectors[item.Index] = item.Embedding
	}
	for i := range vectors {
		if len(vectors[i]) != len(vectors[0]) {
			return nil, errors.New("embedding dimensions differ")
		}
	}
	return vectors, nil
}

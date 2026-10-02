package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

const (
	responsesURL     = "https://api.openai.com/v1/responses"
	maxResponseBytes = 1 << 20
	instructions     = "Explain this saved Kubernetes event in one sentence. Say what you would check next. Do not claim a root cause from the event alone."
)

type Event struct {
	Namespace string
	Pod       string
	Reason    string
}

type Client struct {
	APIKey     string
	Model      string
	HTTPClient *http.Client
	endpoint   string // Tests replace the real endpoint with an httptest server.
}

type Result struct {
	Text         string
	RequestID    string
	ResponseID   string
	Model        string
	InputTokens  int
	OutputTokens int
	Duration     time.Duration
}

type responseRequest struct {
	Model        string `json:"model"`
	Instructions string `json:"instructions"`
	Input        string `json:"input"`
}

type responseBody struct {
	ID                string `json:"id"`
	Model             string `json:"model"`
	Status            string `json:"status"`
	IncompleteDetails *struct {
		Reason string `json:"reason"`
	} `json:"incomplete_details"`
	Output []struct {
		Type    string `json:"type"`
		Role    string `json:"role"`
		Content []struct {
			Type    string `json:"type"`
			Text    string `json:"text"`
			Refusal string `json:"refusal"`
		} `json:"content"`
	} `json:"output"`
	Usage struct {
		InputTokens  int `json:"input_tokens"`
		OutputTokens int `json:"output_tokens"`
	} `json:"usage"`
}

func (c Client) Explain(ctx context.Context, event Event) (Result, error) {
	if c.APIKey == "" || c.Model == "" {
		return Result{}, fmt.Errorf("API key and model are required")
	}

	endpoint := c.endpoint
	if endpoint == "" {
		endpoint = responsesURL
	}
	httpClient := c.HTTPClient
	if httpClient == nil {
		httpClient = http.DefaultClient
	}

	input := fmt.Sprintf("Namespace: %s\nPod: %s\nReason: %s", event.Namespace, event.Pod, event.Reason)
	requestJSON, err := json.Marshal(responseRequest{
		Model: c.Model, Instructions: instructions, Input: input,
	})
	if err != nil {
		return Result{}, fmt.Errorf("encode request: %w", err)
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(requestJSON))
	if err != nil {
		return Result{}, fmt.Errorf("create request: %w", err)
	}
	request.Header.Set("Authorization", "Bearer "+c.APIKey)
	request.Header.Set("Content-Type", "application/json")

	started := time.Now()
	response, err := httpClient.Do(request)
	if err != nil {
		return Result{}, fmt.Errorf("send request: %w", err)
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, maxResponseBytes+1))
	if err != nil {
		return Result{}, fmt.Errorf("read response: %w", err)
	}
	if len(data) > maxResponseBytes {
		return Result{}, fmt.Errorf("response exceeds %d bytes", maxResponseBytes)
	}
	requestID := response.Header.Get("X-Request-ID")
	if response.StatusCode != http.StatusOK {
		var apiError struct {
			Error struct {
				Message string `json:"message"`
			} `json:"error"`
		}
		_ = json.Unmarshal(data, &apiError)
		message := apiError.Error.Message
		if message == "" {
			message = http.StatusText(response.StatusCode)
		}
		return Result{}, fmt.Errorf("API HTTP %d (request ID %q): %s", response.StatusCode, requestID, message)
	}

	var body responseBody
	if err := json.Unmarshal(data, &body); err != nil {
		return Result{}, fmt.Errorf("decode response: %w", err)
	}
	if body.Status != "completed" {
		reason := ""
		if body.IncompleteDetails != nil {
			reason = body.IncompleteDetails.Reason
		}
		return Result{}, fmt.Errorf("response status %q (reason %q, request ID %q)", body.Status, reason, requestID)
	}

	var parts []string
	for _, item := range body.Output {
		if item.Type != "message" || item.Role != "assistant" {
			continue
		}
		for _, content := range item.Content {
			if content.Type == "refusal" {
				return Result{}, fmt.Errorf("model refused the request (request ID %q): %s", requestID, content.Refusal)
			}
			if content.Type == "output_text" && strings.TrimSpace(content.Text) != "" {
				parts = append(parts, content.Text)
			}
		}
	}
	if len(parts) == 0 {
		return Result{}, fmt.Errorf("completed response has no text (request ID %q)", requestID)
	}

	return Result{
		Text:         strings.Join(parts, "\n"),
		RequestID:    requestID,
		ResponseID:   body.ID,
		Model:        body.Model,
		InputTokens:  body.Usage.InputTokens,
		OutputTokens: body.Usage.OutputTokens,
		Duration:     time.Since(started),
	}, nil
}

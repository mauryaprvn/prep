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

const (
	responsesURL     = "https://api.openai.com/v1/responses"
	maxResponseBytes = 1 << 20
	instructions     = "Triage this saved Kubernetes event. Use unknown when the event cannot establish a category or severity. Do not claim a root cause from one event. Name at least one missing fact and one read-only next check."
)

var (
	ErrIncomplete    = errors.New("model response incomplete")
	ErrRefused       = errors.New("model refused")
	ErrInvalidOutput = errors.New("invalid model output")
)

type Client struct {
	APIKey     string
	Model      string
	HTTPClient *http.Client
	endpoint   string // Tests replace the real endpoint with an in-memory transport.
}

type Result struct {
	Triage       IncidentTriage
	RequestID    string
	ResponseID   string
	Model        string
	InputTokens  int
	OutputTokens int
	Duration     time.Duration
}

type responseRequest struct {
	Model        string             `json:"model"`
	Instructions string             `json:"instructions"`
	Input        string             `json:"input"`
	Text         responseTextConfig `json:"text"`
}

type responseTextConfig struct {
	Format responseFormat `json:"format"`
}

type responseFormat struct {
	Type   string         `json:"type"`
	Name   string         `json:"name"`
	Strict bool           `json:"strict"`
	Schema map[string]any `json:"schema"`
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

func (c Client) Triage(ctx context.Context, event Event) (Result, error) {
	if c.APIKey == "" || c.Model == "" {
		return Result{}, fmt.Errorf("API key and model are required")
	}
	if err := validateEvent(event); err != nil {
		return Result{}, err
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
		Model:        c.Model,
		Instructions: instructions,
		Input:        input,
		Text: responseTextConfig{Format: responseFormat{
			Type: "json_schema", Name: "incident_triage", Strict: true, Schema: triageSchema(),
		}},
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
	if body.Status == "incomplete" {
		reason := ""
		if body.IncompleteDetails != nil {
			reason = body.IncompleteDetails.Reason
		}
		return Result{}, fmt.Errorf("%w (reason %q, request ID %q)", ErrIncomplete, reason, requestID)
	}
	if body.Status != "completed" {
		return Result{}, fmt.Errorf("response status %q (request ID %q)", body.Status, requestID)
	}

	var outputTexts []string
	for _, item := range body.Output {
		if item.Type != "message" || item.Role != "assistant" {
			continue
		}
		for _, content := range item.Content {
			if content.Type == "refusal" {
				return Result{}, fmt.Errorf("%w (request ID %q): %s", ErrRefused, requestID, content.Refusal)
			}
			if content.Type == "output_text" && strings.TrimSpace(content.Text) != "" {
				outputTexts = append(outputTexts, content.Text)
			}
		}
	}
	if len(outputTexts) != 1 {
		return Result{}, fmt.Errorf("%w: expected one JSON text item, got %d (request ID %q)", ErrInvalidOutput, len(outputTexts), requestID)
	}
	triage, err := decodeTriage(outputTexts[0], event)
	if err != nil {
		return Result{}, fmt.Errorf("%w (request ID %q): %v", ErrInvalidOutput, requestID, err)
	}

	return Result{
		Triage:       triage,
		RequestID:    requestID,
		ResponseID:   body.ID,
		Model:        body.Model,
		InputTokens:  body.Usage.InputTokens,
		OutputTokens: body.Usage.OutputTokens,
		Duration:     time.Since(started),
	}, nil
}

func decodeTriage(text string, event Event) (IncidentTriage, error) {
	decoder := json.NewDecoder(strings.NewReader(text))
	decoder.DisallowUnknownFields()
	var triage IncidentTriage
	if err := decoder.Decode(&triage); err != nil {
		return IncidentTriage{}, fmt.Errorf("decode triage JSON: %w", err)
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return IncidentTriage{}, fmt.Errorf("triage JSON contains trailing data")
	}
	if err := validateTriage(triage, event); err != nil {
		return IncidentTriage{}, fmt.Errorf("validate triage: %w", err)
	}
	return triage, nil
}

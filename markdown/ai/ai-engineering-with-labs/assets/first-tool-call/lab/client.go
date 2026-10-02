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
	instructions     = "Use saved pod events as evidence. State only what the events support, and name what remains unknown. Do not propose a cluster change."
)

type Client struct {
	APIKey     string
	Model      string
	HTTPClient *http.Client
	endpoint   string // Tests use an in-memory HTTP transport.
}

type Answer struct {
	Text           string
	Events         []PodEvent
	CallID         string
	FirstRequestID string
	FinalRequestID string
	Duration       time.Duration
}

type forcedToolChoice struct {
	Type string `json:"type"`
	Name string `json:"name"`
}

type firstRequest struct {
	Model             string           `json:"model"`
	Instructions      string           `json:"instructions"`
	Input             string           `json:"input"`
	Tools             []functionTool   `json:"tools"`
	ToolChoice        forcedToolChoice `json:"tool_choice"`
	ParallelToolCalls bool             `json:"parallel_tool_calls"`
	Store             bool             `json:"store"`
}

type functionCallOutput struct {
	Type   string `json:"type"`
	CallID string `json:"call_id"`
	Output string `json:"output"`
}

type functionCall struct {
	Name      string
	CallID    string
	Arguments string
}

type followupRequest struct {
	Model              string               `json:"model"`
	Instructions       string               `json:"instructions"`
	PreviousResponseID string               `json:"previous_response_id"`
	Input              []functionCallOutput `json:"input"`
	Tools              []functionTool       `json:"tools"`
	ToolChoice         string               `json:"tool_choice"`
	Store              bool                 `json:"store"`
}

type responseBody struct {
	ID     string `json:"id"`
	Status string `json:"status"`
	Output []struct {
		Type      string `json:"type"`
		Name      string `json:"name"`
		CallID    string `json:"call_id"`
		Arguments string `json:"arguments"`
		Role      string `json:"role"`
		Content   []struct {
			Type    string `json:"type"`
			Text    string `json:"text"`
			Refusal string `json:"refusal"`
		} `json:"content"`
	} `json:"output"`
}

func (c Client) Ask(ctx context.Context, scope Scope, store Store) (Answer, error) {
	if c.APIKey == "" || c.Model == "" {
		return Answer{}, fmt.Errorf("API key and model are required")
	}
	if scope.AllowedNamespace == "" || scope.Pod == "" {
		return Answer{}, fmt.Errorf("caller namespace and pod are required")
	}

	started := time.Now()
	tools := []functionTool{podEventsTool()}
	first, firstRequestID, err := c.createResponse(ctx, firstRequest{
		Model:             c.Model,
		Instructions:      instructions,
		Input:             fmt.Sprintf("What do the saved events show for pod %s in namespace %s?", scope.Pod, scope.AllowedNamespace),
		Tools:             tools,
		ToolChoice:        forcedToolChoice{Type: "function", Name: toolName},
		ParallelToolCalls: false,
		Store:             true,
	})
	if err != nil {
		return Answer{}, err
	}
	if first.Status != "completed" || first.ID == "" {
		return Answer{}, fmt.Errorf("first response status %q or ID is invalid", first.Status)
	}
	var calls []functionCall
	for _, item := range first.Output {
		if item.Type == "function_call" {
			calls = append(calls, functionCall{Name: item.Name, CallID: item.CallID, Arguments: item.Arguments})
		}
	}
	if len(calls) != 1 || calls[0].CallID == "" {
		return Answer{}, fmt.Errorf("expected one function call with a call_id, got %d", len(calls))
	}
	call := calls[0]
	arguments, err := validateToolCall(call.Name, call.Arguments, scope)
	if err != nil {
		return Answer{}, fmt.Errorf("reject tool call: %w", err)
	}

	result := store.GetPodEvents(arguments)
	toolJSON, err := json.Marshal(result)
	if err != nil {
		return Answer{}, fmt.Errorf("encode tool result: %w", err)
	}
	final, finalRequestID, err := c.createResponse(ctx, followupRequest{
		Model:              c.Model,
		Instructions:       instructions, // Top-level instructions do not carry over.
		PreviousResponseID: first.ID,
		Input: []functionCallOutput{{
			Type: "function_call_output", CallID: call.CallID, Output: string(toolJSON),
		}},
		Tools:      tools,
		ToolChoice: "none",
		Store:      true,
	})
	if err != nil {
		return Answer{}, err
	}
	if final.Status != "completed" {
		return Answer{}, fmt.Errorf("final response status %q", final.Status)
	}
	var texts []string
	for _, item := range final.Output {
		if item.Type == "function_call" {
			return Answer{}, fmt.Errorf("unexpected second function call")
		}
		if item.Type != "message" || item.Role != "assistant" {
			continue
		}
		for _, content := range item.Content {
			if content.Type == "refusal" {
				return Answer{}, fmt.Errorf("model refused: %s", content.Refusal)
			}
			if content.Type == "output_text" && strings.TrimSpace(content.Text) != "" {
				texts = append(texts, content.Text)
			}
		}
	}
	if len(texts) != 1 {
		return Answer{}, fmt.Errorf("expected one final text item, got %d", len(texts))
	}
	return Answer{
		Text:           texts[0],
		Events:         result.Events,
		CallID:         call.CallID,
		FirstRequestID: firstRequestID,
		FinalRequestID: finalRequestID,
		Duration:       time.Since(started),
	}, nil
}

func (c Client) createResponse(ctx context.Context, payload any) (responseBody, string, error) {
	requestJSON, err := json.Marshal(payload)
	if err != nil {
		return responseBody{}, "", fmt.Errorf("encode request: %w", err)
	}
	endpoint := c.endpoint
	if endpoint == "" {
		endpoint = responsesURL
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(requestJSON))
	if err != nil {
		return responseBody{}, "", fmt.Errorf("create request: %w", err)
	}
	request.Header.Set("Authorization", "Bearer "+c.APIKey)
	request.Header.Set("Content-Type", "application/json")
	httpClient := c.HTTPClient
	if httpClient == nil {
		httpClient = http.DefaultClient
	}
	response, err := httpClient.Do(request)
	if err != nil {
		return responseBody{}, "", fmt.Errorf("send request: %w", err)
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, maxResponseBytes+1))
	if err != nil {
		return responseBody{}, "", fmt.Errorf("read response: %w", err)
	}
	if len(data) > maxResponseBytes {
		return responseBody{}, "", fmt.Errorf("response exceeds %d bytes", maxResponseBytes)
	}
	requestID := response.Header.Get("X-Request-ID")
	if response.StatusCode != http.StatusOK {
		return responseBody{}, requestID, fmt.Errorf("API HTTP %d (request ID %q)", response.StatusCode, requestID)
	}
	var body responseBody
	if err := json.Unmarshal(data, &body); err != nil {
		return responseBody{}, requestID, fmt.Errorf("decode response: %w", err)
	}
	return body, requestID, nil
}

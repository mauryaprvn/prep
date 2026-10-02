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
	responsesURL    = "https://api.openai.com/v1/responses"
	maxResponseSize = 1 << 20
	maxHistorySize  = 256 << 10
	instructions    = "Inspect saved pod events before answering. You may read the saved runbook for an observed event reason. Cite saved_pod_events or saved_runbook when using them. State one safe next diagnostic check and what remains unknown. Do not claim a root cause from these fixtures or propose a cluster change."
)

var (
	ErrStepLimit     = errors.New("model step limit reached")
	ErrToolLimit     = errors.New("tool call limit reached")
	ErrDuplicateCall = errors.New("duplicate tool call")
	ErrNeedEvidence  = errors.New("final answer without pod event evidence")
)

type Client struct {
	APIKey     string
	Model      string
	HTTPClient *http.Client
	endpoint   string // Tests use an in-memory HTTP transport.
}

type Runner struct {
	Client        Client
	MaxModelSteps int // Defaults to 4: two reads, a final answer, and one spare step.
	MaxToolCalls  int // Defaults to 2.
}

type TraceStep struct {
	Step       int
	ResponseID string
	RequestID  string
	Tool       string
	CallID     string
	Duration   time.Duration
}

type RunResult struct {
	Answer    string
	Trace     []TraceStep
	ToolCalls int
}

type responseRequest struct {
	Model             string            `json:"model"`
	Instructions      string            `json:"instructions"`
	Input             []json.RawMessage `json:"input"`
	Tools             []functionTool    `json:"tools"`
	ToolChoice        string            `json:"tool_choice"`
	ParallelToolCalls bool              `json:"parallel_tool_calls"`
	Store             bool              `json:"store"`
}

type responseBody struct {
	ID     string            `json:"id"`
	Status string            `json:"status"`
	Output []json.RawMessage `json:"output"`
}

type outputItem struct {
	Type      string `json:"type"`
	Name      string `json:"name"`
	CallID    string `json:"call_id"`
	Arguments string `json:"arguments"`
	Role      string `json:"role"`
	Phase     string `json:"phase"`
	Content   []struct {
		Type    string `json:"type"`
		Text    string `json:"text"`
		Refusal string `json:"refusal"`
	} `json:"content"`
}

type functionCallOutput struct {
	Type   string `json:"type"`
	CallID string `json:"call_id"`
	Output string `json:"output"`
}

func (r Runner) Run(ctx context.Context, scope Scope, store Store) (RunResult, error) {
	result := RunResult{Trace: make([]TraceStep, 0)}
	if r.Client.APIKey == "" || r.Client.Model == "" {
		return result, fmt.Errorf("API key and model are required")
	}
	if scope.AllowedNamespace == "" || scope.Pod == "" {
		return result, fmt.Errorf("caller namespace and pod are required")
	}
	maxSteps, maxCalls := r.MaxModelSteps, r.MaxToolCalls
	if maxSteps == 0 {
		maxSteps = 4
	}
	if maxCalls == 0 {
		maxCalls = 2
	}
	if maxSteps < 1 || maxCalls < 1 {
		return result, fmt.Errorf("model and tool budgets must be positive")
	}

	userItem, err := json.Marshal(struct {
		Role    string `json:"role"`
		Content string `json:"content"`
	}{Role: "user", Content: fmt.Sprintf(
		"What do the saved events show for pod %s in namespace %s? What should I check next?",
		scope.Pod, scope.AllowedNamespace,
	)})
	if err != nil {
		return result, fmt.Errorf("encode user input: %w", err)
	}
	history := []json.RawMessage{userItem}
	seenCalls := make(map[string]struct{})
	seenIDs := make(map[string]struct{})
	readEvents := false

	for step := 1; step <= maxSteps; step++ {
		if err := ctx.Err(); err != nil {
			return result, err
		}
		if historySize(history) > maxHistorySize {
			return result, fmt.Errorf("conversation history exceeds %d bytes", maxHistorySize)
		}
		body, requestID, duration, err := r.Client.createResponse(ctx, responseRequest{
			Model: r.Client.Model, Instructions: instructions, Input: history,
			Tools: availableTools(), ToolChoice: "auto",
			ParallelToolCalls: false, Store: false,
		})
		if err != nil {
			if duration > 0 || requestID != "" {
				result.Trace = append(result.Trace, TraceStep{
					Step: step, RequestID: requestID, Duration: duration,
				})
			}
			return result, err
		}
		trace := TraceStep{Step: step, ResponseID: body.ID, RequestID: requestID, Duration: duration}
		result.Trace = append(result.Trace, trace)
		if body.Status != "completed" || body.ID == "" {
			return result, fmt.Errorf("model response status %q or ID is invalid", body.Status)
		}

		var calls []outputItem
		var texts []string
		for _, raw := range body.Output {
			var item outputItem
			if err := json.Unmarshal(raw, &item); err != nil {
				return result, fmt.Errorf("decode output item: %w", err)
			}
			if item.Type == "function_call" {
				calls = append(calls, item)
			}
			if item.Type == "message" && item.Role == "assistant" && (item.Phase == "" || item.Phase == "final_answer") {
				for _, content := range item.Content {
					if content.Type == "refusal" {
						return result, fmt.Errorf("model refused: %s", content.Refusal)
					}
					if content.Type == "output_text" && strings.TrimSpace(content.Text) != "" {
						texts = append(texts, content.Text)
					}
				}
			}
		}
		if len(calls) > 1 {
			return result, fmt.Errorf("expected at most one tool call, got %d", len(calls))
		}
		if len(calls) == 0 {
			if len(texts) == 0 {
				return result, fmt.Errorf("completed response has no answer or tool call")
			}
			if !readEvents {
				return result, ErrNeedEvidence
			}
			result.Answer = strings.Join(texts, "\n")
			return result, nil
		}

		if step == maxSteps {
			return result, ErrStepLimit // No model step remains to use this tool result.
		}
		if result.ToolCalls == maxCalls {
			return result, ErrToolLimit
		}
		call := calls[0]
		if call.CallID == "" {
			return result, fmt.Errorf("function call has no call_id")
		}
		if _, repeated := seenIDs[call.CallID]; repeated {
			return result, fmt.Errorf("%w: call_id %q", ErrDuplicateCall, call.CallID)
		}
		validated, err := validateCall(call.Name, call.Arguments, scope)
		if err != nil {
			return result, fmt.Errorf("reject tool call: %w", err)
		}
		if _, repeated := seenCalls[validated.Signature]; repeated {
			return result, fmt.Errorf("%w: %s", ErrDuplicateCall, call.Name)
		}
		toolJSON, err := store.Execute(validated)
		if err != nil {
			return result, fmt.Errorf("execute tool: %w", err)
		}
		seenIDs[call.CallID] = struct{}{}
		seenCalls[validated.Signature] = struct{}{}
		result.ToolCalls++
		if call.Name == eventsToolName {
			readEvents = true
		}
		result.Trace[len(result.Trace)-1].Tool = call.Name
		result.Trace[len(result.Trace)-1].CallID = call.CallID

		// Replay every output item, including reasoning items, before the tool result.
		history = append(history, body.Output...)
		toolItem, err := json.Marshal(functionCallOutput{
			Type: "function_call_output", CallID: call.CallID, Output: string(toolJSON),
		})
		if err != nil {
			return result, fmt.Errorf("encode tool result item: %w", err)
		}
		history = append(history, toolItem)
	}
	return result, ErrStepLimit
}

func historySize(items []json.RawMessage) int {
	size := 0
	for _, item := range items {
		size += len(item)
	}
	return size
}

func (c Client) createResponse(ctx context.Context, payload responseRequest) (responseBody, string, time.Duration, error) {
	requestJSON, err := json.Marshal(payload)
	if err != nil {
		return responseBody{}, "", 0, fmt.Errorf("encode request: %w", err)
	}
	endpoint := c.endpoint
	if endpoint == "" {
		endpoint = responsesURL
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(requestJSON))
	if err != nil {
		return responseBody{}, "", 0, fmt.Errorf("create request: %w", err)
	}
	request.Header.Set("Authorization", "Bearer "+c.APIKey)
	request.Header.Set("Content-Type", "application/json")
	httpClient := c.HTTPClient
	if httpClient == nil {
		httpClient = http.DefaultClient
	}
	started := time.Now()
	response, err := httpClient.Do(request)
	if err != nil {
		return responseBody{}, "", time.Since(started), fmt.Errorf("send request: %w", err)
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, maxResponseSize+1))
	if err != nil {
		return responseBody{}, "", time.Since(started), fmt.Errorf("read response: %w", err)
	}
	if len(data) > maxResponseSize {
		return responseBody{}, "", time.Since(started), fmt.Errorf("response exceeds %d bytes", maxResponseSize)
	}
	requestID := response.Header.Get("X-Request-ID")
	if response.StatusCode != http.StatusOK {
		return responseBody{}, requestID, time.Since(started),
			fmt.Errorf("API HTTP %d (request ID %q)", response.StatusCode, requestID)
	}
	var body responseBody
	if err := json.Unmarshal(data, &body); err != nil {
		return responseBody{}, requestID, time.Since(started), fmt.Errorf("decode response: %w", err)
	}
	return body, requestID, time.Since(started), nil
}

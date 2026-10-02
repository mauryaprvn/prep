package llm

import (
	"context"
	"errors"
	"fmt"
	"io"

	"github.com/openai/openai-go/v3"
	"github.com/openai/openai-go/v3/option"
	"github.com/openai/openai-go/v3/shared"
)

// Ollama calls a local model through Ollama's OpenAI-compatible Chat Completions endpoint.
type Ollama struct {
	client openai.Client
	model  string
}

// NewOllama talks to baseURL, usually http://localhost:11434/v1/. Ollama ignores the API key.
func NewOllama(model, baseURL string, opts ...option.RequestOption) *Ollama {
	opts = append([]option.RequestOption{option.WithBaseURL(baseURL), option.WithAPIKey("ollama")}, opts...)
	return &Ollama{client: openai.NewClient(opts...), model: model}
}

func (o *Ollama) Complete(ctx context.Context, req Request) (Reply, error) {
	p := openai.ChatCompletionNewParams{
		Model: o.model,
		Messages: []openai.ChatCompletionMessageParamUnion{
			openai.SystemMessage(req.Instructions),
			openai.UserMessage(req.Input),
		},
	}
	if req.Schema != nil {
		p.ResponseFormat = openai.ChatCompletionNewParamsResponseFormatUnion{
			OfJSONSchema: &shared.ResponseFormatJSONSchemaParam{
				JSONSchema: shared.ResponseFormatJSONSchemaJSONSchemaParam{
					Name:   req.SchemaName,
					Schema: req.Schema,
					Strict: openai.Bool(true),
				},
			},
		}
	}
	resp, err := o.client.Chat.Completions.New(ctx, p)
	if err != nil {
		return Reply{}, fmt.Errorf("ollama: %w", err)
	}
	if len(resp.Choices) == 0 {
		return Reply{}, errors.New("ollama: reply has no choices")
	}
	return Reply{
		Text:      resp.Choices[0].Message.Content,
		Model:     resp.Model,
		Truncated: resp.Choices[0].FinishReason == "length",
		Usage:     Usage{InputTokens: resp.Usage.PromptTokens, OutputTokens: resp.Usage.CompletionTokens},
	}, nil
}

// Stream is not wired for Ollama in this lab; it falls back to one blocking call.
func (o *Ollama) Stream(ctx context.Context, req Request, w io.Writer) (Reply, error) {
	reply, err := o.Complete(ctx, req)
	if err != nil {
		return Reply{}, err
	}
	_, err = io.WriteString(w, reply.Text)
	return reply, err
}

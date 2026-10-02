package llm

import (
	"context"
	"errors"
	"fmt"
	"io"
	"strings"

	"github.com/anthropics/anthropic-sdk-go"
	"github.com/anthropics/anthropic-sdk-go/option"
)

// Anthropic calls the Messages API.
type Anthropic struct {
	client anthropic.Client
	model  anthropic.Model
}

// NewAnthropic reads ANTHROPIC_API_KEY from the environment unless opts set a key.
func NewAnthropic(model string, opts ...option.RequestOption) *Anthropic {
	return &Anthropic{client: anthropic.NewClient(opts...), model: anthropic.Model(model)}
}

func (a *Anthropic) params(req Request) anthropic.MessageNewParams {
	p := anthropic.MessageNewParams{
		Model:     a.model,
		MaxTokens: req.MaxOutputTokens,
		// cache_control marks the end of the prefix to cache: here, the instructions.
		System: []anthropic.TextBlockParam{{
			Text:         req.Instructions,
			CacheControl: anthropic.NewCacheControlEphemeralParam(),
		}},
		Messages: []anthropic.MessageParam{
			anthropic.NewUserMessage(anthropic.NewTextBlock(req.Input)),
		},
	}
	if req.Schema != nil {
		p.OutputConfig = anthropic.OutputConfigParam{
			Format: anthropic.JSONOutputFormatParam{Schema: req.Schema},
		}
	}
	return p
}

func (a *Anthropic) Complete(ctx context.Context, req Request) (Reply, error) {
	msg, err := a.client.Messages.New(ctx, a.params(req))
	if err != nil {
		return Reply{}, fmt.Errorf("anthropic: %w", err)
	}
	return anthropicReply(msg)
}

func (a *Anthropic) Stream(ctx context.Context, req Request, w io.Writer) (Reply, error) {
	stream := a.client.Messages.NewStreaming(ctx, a.params(req))
	defer stream.Close()

	var msg anthropic.Message
	for stream.Next() {
		ev := stream.Current()
		if err := msg.Accumulate(ev); err != nil {
			return Reply{}, fmt.Errorf("anthropic stream: %w", err)
		}
		if ev.Type == "content_block_delta" && ev.Delta.Type == "text_delta" {
			if _, err := io.WriteString(w, ev.Delta.Text); err != nil {
				return Reply{}, err
			}
		}
	}
	if err := stream.Err(); err != nil {
		return Reply{}, fmt.Errorf("anthropic stream: %w", err)
	}
	return anthropicReply(&msg)
}

func anthropicReply(msg *anthropic.Message) (Reply, error) {
	if msg.StopReason == anthropic.StopReasonRefusal {
		return Reply{}, errors.New("anthropic: model refused the request")
	}
	var text strings.Builder
	for _, block := range msg.Content {
		if block.Type == "text" {
			text.WriteString(block.Text)
		}
	}
	u := msg.Usage
	return Reply{
		Text:      text.String(),
		Model:     string(msg.Model),
		Truncated: msg.StopReason == anthropic.StopReasonMaxTokens,
		Usage: Usage{
			// input_tokens excludes cache reads and writes, so add them back.
			InputTokens:       u.InputTokens + u.CacheReadInputTokens + u.CacheCreationInputTokens,
			CachedInputTokens: u.CacheReadInputTokens,
			OutputTokens:      u.OutputTokens,
		},
	}, nil
}

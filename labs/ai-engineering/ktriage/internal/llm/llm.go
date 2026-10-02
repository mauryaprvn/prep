// Package llm hides each provider SDK behind one small interface: one request in, one reply out.
package llm

import (
	"context"
	"io"
)

// Request is one model call. Instructions stay the same across calls, so they
// form the cacheable prefix; Input is the part that changes.
type Request struct {
	Instructions    string
	Input           string
	SchemaName      string         // name the provider reports for the schema
	Schema          map[string]any // JSON Schema for the reply; nil means plain text
	MaxOutputTokens int64          // reasoning tokens count against this too
}

type Reply struct {
	Text      string
	Model     string // the exact model snapshot that answered
	Truncated bool   // stopped at MaxOutputTokens; Text is incomplete
	Usage     Usage
}

// Usage is normalised across providers: InputTokens always includes cached tokens.
type Usage struct {
	InputTokens       int64
	CachedInputTokens int64
	OutputTokens      int64
}

// Price is USD per million tokens. Copy the numbers from the provider's pricing page.
type Price struct {
	Input, CachedInput, Output float64
}

func (u Usage) Cost(p Price) float64 {
	uncached := u.InputTokens - u.CachedInputTokens
	return (float64(uncached)*p.Input + float64(u.CachedInputTokens)*p.CachedInput + float64(u.OutputTokens)*p.Output) / 1e6
}

type Client interface {
	// Complete waits for the whole reply.
	Complete(ctx context.Context, req Request) (Reply, error)
	// Stream writes text to w as it arrives and returns the finished reply.
	Stream(ctx context.Context, req Request, w io.Writer) (Reply, error)
}

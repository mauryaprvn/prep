package llm

import (
	"testing"

	"github.com/anthropics/anthropic-sdk-go"
	"github.com/openai/openai-go/v3/responses"
)

// The two APIs count cached input differently. Usage always includes it in InputTokens.
func TestUsageIncludesCachedTokens(t *testing.T) {
	// OpenAI: input_tokens already includes cached_tokens.
	openAI := openAIReply(&responses.Response{Usage: responses.ResponseUsage{
		InputTokens:        1870,
		InputTokensDetails: responses.ResponseUsageInputTokensDetails{CachedTokens: 1536},
		OutputTokens:       412,
	}})
	if want := (Usage{InputTokens: 1870, CachedInputTokens: 1536, OutputTokens: 412}); openAI.Usage != want {
		t.Errorf("openai usage = %+v, want %+v", openAI.Usage, want)
	}

	// Anthropic: input_tokens counts only what follows the cache breakpoint.
	claude, err := anthropicReply(&anthropic.Message{Usage: anthropic.Usage{
		InputTokens:          312,
		CacheReadInputTokens: 4608,
		OutputTokens:         298,
	}})
	if err != nil {
		t.Fatal(err)
	}
	if want := (Usage{InputTokens: 4920, CachedInputTokens: 4608, OutputTokens: 298}); claude.Usage != want {
		t.Errorf("anthropic usage = %+v, want %+v", claude.Usage, want)
	}
}

func TestCost(t *testing.T) {
	u := Usage{InputTokens: 4920, CachedInputTokens: 4608, OutputTokens: 298}
	p := Price{Input: 1, CachedInput: 0.1, Output: 5} // made-up prices, USD per 1M tokens
	// (312 x 1 + 4608 x 0.1 + 298 x 5) / 1M
	if got, want := u.Cost(p), 0.0022628; got < want-1e-9 || got > want+1e-9 {
		t.Errorf("cost = %v, want %v", got, want)
	}
}

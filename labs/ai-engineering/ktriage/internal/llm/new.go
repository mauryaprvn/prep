package llm

import (
	"fmt"
	"net/http"
	"time"

	"github.com/anthropics/anthropic-sdk-go"
	aoption "github.com/anthropics/anthropic-sdk-go/option"
	"github.com/openai/openai-go/v3"
	"github.com/openai/openai-go/v3/option"
)

// DefaultModels is what each provider uses when Config.Model is empty.
var DefaultModels = map[string]string{
	"openai":    openai.ChatModelGPT5_4Mini,
	"anthropic": string(anthropic.ModelClaudeHaiku4_5),
	"ollama":    "qwen3:8b",
}

type Config struct {
	Provider       string // openai, anthropic or ollama
	Model          string // empty means DefaultModels[Provider]
	BaseURL        string // empty means the provider's public API (Ollama: localhost)
	HTTPClient     *http.Client
	MaxRetries     int           // SDK retries on 408, 409, 429 and 5xx
	AttemptTimeout time.Duration // deadline for each HTTP attempt
}

// New builds the client for cfg.Provider.
func New(cfg Config) (Client, error) {
	if cfg.Model == "" {
		cfg.Model = DefaultModels[cfg.Provider]
	}
	if cfg.HTTPClient == nil {
		cfg.HTTPClient = http.DefaultClient
	}
	switch cfg.Provider {
	case "openai":
		opts := []option.RequestOption{
			option.WithHTTPClient(cfg.HTTPClient),
			option.WithMaxRetries(cfg.MaxRetries),
			option.WithRequestTimeout(cfg.AttemptTimeout),
		}
		if cfg.BaseURL != "" {
			opts = append(opts, option.WithBaseURL(cfg.BaseURL))
		}
		return NewOpenAI(cfg.Model, opts...), nil
	case "anthropic":
		opts := []aoption.RequestOption{
			aoption.WithHTTPClient(cfg.HTTPClient),
			aoption.WithMaxRetries(cfg.MaxRetries),
			aoption.WithRequestTimeout(cfg.AttemptTimeout),
		}
		if cfg.BaseURL != "" {
			opts = append(opts, aoption.WithBaseURL(cfg.BaseURL))
		}
		return NewAnthropic(cfg.Model, opts...), nil
	case "ollama":
		if cfg.BaseURL == "" {
			cfg.BaseURL = "http://localhost:11434/v1/"
		}
		return NewOllama(cfg.Model, cfg.BaseURL,
			option.WithHTTPClient(cfg.HTTPClient),
			option.WithMaxRetries(cfg.MaxRetries),
			option.WithRequestTimeout(cfg.AttemptTimeout),
		), nil
	}
	return nil, fmt.Errorf("unknown provider %q (want openai, anthropic or ollama)", cfg.Provider)
}

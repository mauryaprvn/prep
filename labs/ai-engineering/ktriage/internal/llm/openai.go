package llm

import (
	"context"
	"fmt"
	"io"

	"github.com/openai/openai-go/v3"
	"github.com/openai/openai-go/v3/option"
	"github.com/openai/openai-go/v3/responses"
)

// OpenAI calls the Responses API.
type OpenAI struct {
	client openai.Client
	model  string
}

// NewOpenAI reads OPENAI_API_KEY from the environment unless opts set a key.
func NewOpenAI(model string, opts ...option.RequestOption) *OpenAI {
	return &OpenAI{client: openai.NewClient(opts...), model: model}
}

func (o *OpenAI) params(req Request) responses.ResponseNewParams {
	p := responses.ResponseNewParams{
		Model:           o.model,
		Instructions:    openai.String(req.Instructions),
		Input:           responses.ResponseNewParamsInputUnion{OfString: openai.String(req.Input)},
		MaxOutputTokens: openai.Int(req.MaxOutputTokens),
		Store:           openai.Bool(false), // don't keep the conversation server-side
	}
	if req.Schema != nil {
		p.Text = responses.ResponseTextConfigParam{
			Format: responses.ResponseFormatTextConfigUnionParam{
				OfJSONSchema: &responses.ResponseFormatTextJSONSchemaConfigParam{
					Name:   req.SchemaName,
					Schema: req.Schema,
					Strict: openai.Bool(true),
				},
			},
		}
	}
	return p
}

func (o *OpenAI) Complete(ctx context.Context, req Request) (Reply, error) {
	resp, err := o.client.Responses.New(ctx, o.params(req))
	if err != nil {
		return Reply{}, fmt.Errorf("openai: %w", err)
	}
	return openAIReply(resp), nil
}

func (o *OpenAI) Stream(ctx context.Context, req Request, w io.Writer) (Reply, error) {
	stream := o.client.Responses.NewStreaming(ctx, o.params(req))
	defer stream.Close()

	var reply Reply
	for stream.Next() {
		ev := stream.Current()
		switch ev.Type {
		case "response.output_text.delta":
			if _, err := io.WriteString(w, ev.Delta); err != nil {
				return Reply{}, err
			}
		case "response.completed", "response.incomplete":
			reply = openAIReply(&ev.Response)
		}
	}
	if err := stream.Err(); err != nil {
		return Reply{}, fmt.Errorf("openai stream: %w", err)
	}
	return reply, nil
}

func openAIReply(resp *responses.Response) Reply {
	return Reply{
		Text:  resp.OutputText(),
		Model: resp.Model,
		Truncated: resp.Status == responses.ResponseStatusIncomplete &&
			resp.IncompleteDetails.Reason == "max_output_tokens",
		Usage: Usage{
			InputTokens:       resp.Usage.InputTokens, // already includes cached tokens
			CachedInputTokens: resp.Usage.InputTokensDetails.CachedTokens,
			OutputTokens:      resp.Usage.OutputTokens,
		},
	}
}

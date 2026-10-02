// Package triage turns compacted events into a validated EventReport.
package triage

import (
	"context"
	"errors"
	"fmt"

	"example.com/ktriage/internal/llm"
	"example.com/ktriage/internal/report"
)

// Instructions never change between runs, so providers can cache them as a prefix.
const Instructions = `You triage Kubernetes events for an on-call engineer.
The input has one event per line: last seen time, type, reason, kind/name, -n namespace, count, message.

Return JSON that matches the schema.
- suspects: the objects most likely behind the failures, worst first, at most 5.
- object: kind/name exactly as written in the input.
- evidence: one event message copied verbatim from the input.
- next_commands: read-only kubectl commands (get, describe, logs, top, events) that would confirm
  the cause. Always include -n <namespace>.
Events rarely show root causes. When they do not, say what to check instead of guessing.`

// MaxOutputTokens leaves room for reasoning tokens, which count against the limit.
const MaxOutputTokens = 4096

func Request(input string) llm.Request {
	return llm.Request{
		Instructions:    Instructions,
		Input:           input,
		SchemaName:      "event_report",
		Schema:          report.Schema(),
		MaxOutputTokens: MaxOutputTokens,
	}
}

// ExplainRequest asks for plain text, for streaming to a terminal.
func ExplainRequest(input string) llm.Request {
	return llm.Request{
		Instructions:    "Explain these Kubernetes events to an on-call engineer in at most five sentences: what is failing, the likely cause, what to run next.",
		Input:           input,
		MaxOutputTokens: MaxOutputTokens,
	}
}

type Result struct {
	Report  report.EventReport
	Replies []llm.Reply // one per call, for usage and cost
}

// Run makes one call and, if the reply fails validation, one repair call that
// includes the validation error. It never retries more than once: a model that
// fails twice on the same input needs a better prompt, not a third attempt.
func Run(ctx context.Context, c llm.Client, input string) (Result, error) {
	var res Result
	req := Request(input)
	var lastErr error
	for attempt := 1; attempt <= 2; attempt++ {
		reply, err := c.Complete(ctx, req)
		if err != nil {
			return res, err
		}
		res.Replies = append(res.Replies, reply)
		if reply.Truncated {
			return res, fmt.Errorf("reply stopped at %d output tokens; raise MaxOutputTokens", MaxOutputTokens)
		}

		rep, err := report.Parse(reply.Text, input)
		if err == nil {
			res.Report = rep
			return res, nil
		}
		lastErr = err
		req.Input = input + "\n\nYour previous reply was rejected:\n" + err.Error() + "\nReply again with corrected JSON."
	}
	return res, errors.Join(errors.New("reply failed validation twice"), lastErr)
}

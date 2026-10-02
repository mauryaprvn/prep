// Command ktriage reads `kubectl get events -o json` on stdin and asks a model
// which objects are failing and why.
//
//	kubectl get events -n shop -o json | ktriage
//	kubectl get events -n shop -o json | ktriage -provider anthropic
//	kubectl get events -n shop -o json | ktriage -explain
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"time"

	"example.com/ktriage/internal/events"
	"example.com/ktriage/internal/llm"
	"example.com/ktriage/internal/triage"
)

func main() {
	if err := run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr); err != nil {
		fmt.Fprintln(os.Stderr, "ktriage:", err)
		os.Exit(1)
	}
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) error {
	fs := flag.NewFlagSet("ktriage", flag.ContinueOnError)
	fs.SetOutput(stderr)
	provider := fs.String("provider", "openai", "openai, anthropic or ollama")
	model := fs.String("model", "", "model name (default depends on -provider)")
	baseURL := fs.String("base-url", "", "API base URL; for proxies, Ollama on another host, and tests")
	timeout := fs.Duration("timeout", 60*time.Second, "deadline for the whole call, retries included")
	attemptTimeout := fs.Duration("attempt-timeout", 30*time.Second, "deadline for each HTTP attempt")
	retries := fs.Int("max-retries", 2, "SDK retries on 408, 409, 429 and 5xx")
	allEvents := fs.Bool("all-events", false, "keep Normal events, not only Warnings")
	printInput := fs.Bool("print-input", false, "print the compacted events the model would see, then exit")
	explain := fs.Bool("explain", false, "stream a plain-text explanation instead of a JSON report")
	record := fs.String("record", "", "directory to save raw API responses, for replay tests")
	var price llm.Price
	fs.Float64Var(&price.Input, "price-in", 0, "USD per 1M input tokens (from the provider's pricing page)")
	fs.Float64Var(&price.CachedInput, "price-cached", 0, "USD per 1M cached input tokens")
	fs.Float64Var(&price.Output, "price-out", 0, "USD per 1M output tokens")
	if err := fs.Parse(args); err != nil {
		return err
	}

	input, kept, err := events.Compact(stdin, events.Options{WarningsOnly: !*allEvents, Limit: 50})
	if err != nil {
		return err
	}
	if *printInput {
		fmt.Fprint(stdout, input)
		fmt.Fprintf(stderr, "%d events, %d bytes, roughly %d tokens\n", kept, len(input), len(input)/4)
		return nil
	}
	if kept == 0 {
		fmt.Fprintln(stderr, "no matching events; nothing to send")
		return nil
	}

	httpClient := &http.Client{}
	if *record != "" {
		if err := os.MkdirAll(*record, 0o700); err != nil {
			return err
		}
		httpClient.Transport = &llm.Recorder{Dir: *record}
	}
	client, err := llm.New(llm.Config{
		Provider:       *provider,
		Model:          *model,
		BaseURL:        *baseURL,
		HTTPClient:     httpClient,
		MaxRetries:     *retries,
		AttemptTimeout: *attemptTimeout,
	})
	if err != nil {
		return err
	}

	ctx, cancel := context.WithTimeout(context.Background(), *timeout)
	defer cancel()

	if *explain {
		reply, err := client.Stream(ctx, triage.ExplainRequest(input), stdout)
		fmt.Fprintln(stdout)
		if err != nil {
			return err
		}
		printUsage(stderr, []llm.Reply{reply}, price)
		return nil
	}

	res, err := triage.Run(ctx, client, input)
	printUsage(stderr, res.Replies, price)
	if err != nil {
		return err
	}
	enc := json.NewEncoder(stdout)
	enc.SetIndent("", "  ")
	return enc.Encode(res.Report)
}

func printUsage(w io.Writer, replies []llm.Reply, price llm.Price) {
	var total float64
	for i, r := range replies {
		u := r.Usage
		fmt.Fprintf(w, "call %d: %s input=%d (cached %d) output=%d", i+1, r.Model, u.InputTokens, u.CachedInputTokens, u.OutputTokens)
		if price != (llm.Price{}) {
			fmt.Fprintf(w, " cost=$%.5f", u.Cost(price))
			total += u.Cost(price)
		}
		fmt.Fprintln(w)
	}
	if len(replies) > 1 && total > 0 {
		fmt.Fprintf(w, "total cost=$%.5f\n", total)
	}
}

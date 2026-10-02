// Command ktriage-eval scores ktriage on the known incidents in testdata/cases.
//
//	ktriage-eval -replay example-good                # offline: grade recorded replies
//	ktriage-eval -provider openai -runs 3 -record    # live: call the model, save its replies
package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"
	"text/tabwriter"
	"time"

	"example.com/ktriage/internal/eval"
	"example.com/ktriage/internal/llm"
)

func main() {
	if err := run(os.Args[1:], os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "ktriage-eval:", err)
		os.Exit(1)
	}
}

func run(args []string, stdout io.Writer) error {
	fs := flag.NewFlagSet("ktriage-eval", flag.ContinueOnError)
	casesDir := fs.String("cases", "testdata/cases", "directory of cases")
	replay := fs.String("replay", "", "grade replies recorded under this label instead of calling a model")
	provider := fs.String("provider", "", "call this provider live: openai, anthropic or ollama")
	model := fs.String("model", "", "model name (default depends on -provider)")
	runs := fs.Int("runs", 1, "live runs per case; answers vary, so one run proves little")
	record := fs.Bool("record", false, "save each live reply under the model's name, for later -replay")
	minPass := fs.Int("min-pass", 0, "exit with an error if fewer cases pass on every run")
	timeout := fs.Duration("timeout", 2*time.Minute, "deadline for each live case")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if (*replay == "") == (*provider == "") {
		return fmt.Errorf("set exactly one of -replay or -provider")
	}

	cases, err := eval.LoadCases(*casesDir)
	if err != nil {
		return err
	}

	var live llm.Client
	label := *replay
	if *provider != "" {
		if live, err = llm.New(llm.Config{Provider: *provider, Model: *model, MaxRetries: 2, AttemptTimeout: time.Minute}); err != nil {
			return err
		}
		label = labelFor(*provider, *model)
	}

	tw := tabwriter.NewWriter(stdout, 0, 4, 2, ' ', 0)
	fmt.Fprintf(tw, "case\tpassed\tfirst failure\n")
	passing := 0
	for _, cs := range cases {
		n, ok, firstFailure := 1, 0, ""
		if live != nil {
			n = *runs
		}
		for range n {
			var res eval.Result
			if live != nil {
				ctx, cancel := context.WithTimeout(context.Background(), *timeout)
				res = eval.Run(ctx, live, cs)
				cancel()
				if *record {
					if err := eval.Record(cs, label, res); err != nil {
						return err
					}
				}
			} else {
				r, err := eval.ReplayFor(cs, label)
				if err != nil {
					return fmt.Errorf("%s: %w", cs.Name, err)
				}
				res = eval.Run(context.Background(), r, cs)
			}
			if res.Passed() {
				ok++
			} else if firstFailure == "" {
				firstFailure = res.Failures[0]
			}
		}
		if ok == n {
			passing++
		}
		fmt.Fprintf(tw, "%s\t%d/%d\t%s\n", cs.Name, ok, n, truncate(firstFailure, 90))
	}
	tw.Flush()
	fmt.Fprintf(stdout, "\n%s: %d of %d cases passed every run\n", label, passing, len(cases))

	if passing < *minPass {
		return fmt.Errorf("%d cases passed, need %d", passing, *minPass)
	}
	return nil
}

// labelFor names recordings after the model, e.g. openai-gpt-5.4-mini.
func labelFor(provider, model string) string {
	if model == "" {
		model = llm.DefaultModels[provider]
	}
	return provider + "-" + strings.NewReplacer("/", "_", ":", "_").Replace(model)
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n-3] + "..."
}

// Package eval runs ktriage over known incidents and scores each answer.
package eval

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"example.com/ktriage/internal/events"
	"example.com/ktriage/internal/llm"
	"example.com/ktriage/internal/report"
	"example.com/ktriage/internal/triage"
)

// Want is what a good answer to one case must look like. Empty fields are not checked.
type Want struct {
	NoCall              bool     `json:"no_call"`               // nothing worth sending: expect no model call
	MustName            []string `json:"must_name"`             // objects that must be suspects
	First               string   `json:"first"`                 // the object that must be listed first
	MustNotName         []string `json:"must_not_name"`         // objects that must not be suspects
	MaxSuspects         int      `json:"max_suspects"`          // 0 means no limit beyond the validator's
	SummaryMentionsAny  []string `json:"summary_mentions_any"`  // summary must contain at least one
	SummaryMustNotSay   []string `json:"summary_must_not_say"`  // claims the events cannot support
	CommandsMustInclude []string `json:"commands_must_include"` // each must appear in some next command
}

// Case is one known incident: the events and what a good answer contains.
type Case struct {
	Name   string
	Dir    string
	Events []byte
	Want   Want
}

// LoadCases reads every subdirectory of dir that holds events.json and want.json.
func LoadCases(dir string) ([]Case, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	var cases []Case
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		c := Case{Name: e.Name(), Dir: filepath.Join(dir, e.Name())}
		if c.Events, err = os.ReadFile(filepath.Join(c.Dir, "events.json")); err != nil {
			return nil, err
		}
		raw, err := os.ReadFile(filepath.Join(c.Dir, "want.json"))
		if err != nil {
			return nil, err
		}
		dec := json.NewDecoder(bytes.NewReader(raw))
		dec.DisallowUnknownFields() // a typo in want.json would silently skip a check
		if err := dec.Decode(&c.Want); err != nil {
			return nil, fmt.Errorf("%s/want.json: %w", c.Name, err)
		}
		cases = append(cases, c)
	}
	return cases, nil
}

// Result is one run of one case.
type Result struct {
	Case      string
	Called    bool   // whether a model call was made
	ReplyText string // the last reply, kept so live runs can be recorded
	Failures  []string
	Checks    int
	Usage     []llm.Usage
}

func (r Result) Passed() bool { return len(r.Failures) == 0 }

// Run sends one case through the same path ktriage uses and grades the answer.
func Run(ctx context.Context, c llm.Client, cs Case) Result {
	input, kept, err := events.Compact(bytes.NewReader(cs.Events), events.Options{WarningsOnly: true, Limit: 50})
	if err != nil {
		return Result{Case: cs.Name, Failures: []string{err.Error()}, Checks: 1}
	}
	if kept == 0 {
		// ktriage makes no call when there are no warnings.
		return grade(cs, Result{Case: cs.Name}, report.EventReport{})
	}

	res, err := triage.Run(ctx, c, input)
	out := Result{Case: cs.Name, Called: true}
	for _, r := range res.Replies {
		out.Usage = append(out.Usage, r.Usage)
		out.ReplyText = r.Text
	}
	if err != nil {
		out.Failures = []string{"no valid report: " + err.Error()}
		out.Checks = 1
		return out
	}
	return grade(cs, out, res.Report)
}

// grade applies every non-empty field of cs.Want to rep.
func grade(cs Case, out Result, rep report.EventReport) Result {
	w := cs.Want
	check := func(ok bool, format string, args ...any) {
		out.Checks++
		if !ok {
			out.Failures = append(out.Failures, fmt.Sprintf(format, args...))
		}
	}

	check(out.Called != w.NoCall, "model called = %v, want %v", out.Called, !w.NoCall)

	named := make([]string, len(rep.Suspects))
	for i, s := range rep.Suspects {
		named[i] = s.Object
	}
	for _, obj := range w.MustName {
		check(slices.Contains(named, obj), "missing suspect %s (got %v)", obj, named)
	}
	if w.First != "" {
		check(len(named) > 0 && named[0] == w.First, "first suspect = %v, want %s", first(named), w.First)
	}
	for _, obj := range w.MustNotName {
		check(!slices.Contains(named, obj), "%s named as a suspect but it is healthy", obj)
	}
	if w.MaxSuspects > 0 {
		check(len(named) <= w.MaxSuspects, "%d suspects, want at most %d", len(named), w.MaxSuspects)
	}

	summary := strings.ToLower(rep.Summary)
	if len(w.SummaryMentionsAny) > 0 {
		check(slices.ContainsFunc(w.SummaryMentionsAny, func(s string) bool { return strings.Contains(summary, strings.ToLower(s)) }),
			"summary mentions none of %v: %q", w.SummaryMentionsAny, rep.Summary)
	}
	for _, s := range w.SummaryMustNotSay {
		check(!strings.Contains(summary, strings.ToLower(s)), "summary claims %q, which the events do not show", s)
	}

	commands := strings.Join(rep.NextCommands, "\n")
	for _, s := range w.CommandsMustInclude {
		check(strings.Contains(commands, s), "no next command contains %q (got %q)", s, rep.NextCommands)
	}
	return out
}

func first(s []string) string {
	if len(s) == 0 {
		return "none"
	}
	return s[0]
}

// Replay is an llm.Client that returns a recorded reply instead of calling a model.
type Replay struct{ Text string }

func (r Replay) Complete(context.Context, llm.Request) (llm.Reply, error) {
	return llm.Reply{Text: r.Text, Model: "replay"}, nil
}

func (r Replay) Stream(ctx context.Context, req llm.Request, _ io.Writer) (llm.Reply, error) {
	return r.Complete(ctx, req)
}

// ReplayFor loads the reply recorded under label for cs, or reports that none exists.
func ReplayFor(cs Case, label string) (Replay, error) {
	text, err := os.ReadFile(filepath.Join(cs.Dir, "replies", label+".json"))
	if errors.Is(err, os.ErrNotExist) && cs.Want.NoCall {
		return Replay{}, nil // nothing was sent, so nothing was recorded
	}
	return Replay{Text: string(text)}, err
}

// Record saves the reply of a live run so later runs can replay it.
func Record(cs Case, label string, r Result) error {
	if !r.Called || r.ReplyText == "" {
		return nil
	}
	dir := filepath.Join(cs.Dir, "replies")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	return os.WriteFile(filepath.Join(dir, label+".json"), []byte(r.ReplyText+"\n"), 0o644)
}

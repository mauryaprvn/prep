package eval

import (
	"context"
	"strings"
	"testing"

	"example.com/ktriage/internal/report"
)

const casesDir = "../../testdata/cases"

func loadCases(t *testing.T) []Case {
	t.Helper()
	cases, err := LoadCases(casesDir)
	if err != nil {
		t.Fatal(err)
	}
	if len(cases) != 5 {
		t.Fatalf("loaded %d cases, want 5", len(cases))
	}
	return cases
}

// replayAll grades the replies recorded under label for every case.
func replayAll(t *testing.T, label string) map[string]Result {
	t.Helper()
	results := map[string]Result{}
	for _, cs := range loadCases(t) {
		r, err := ReplayFor(cs, label)
		if err != nil {
			t.Fatal(err)
		}
		results[cs.Name] = Run(context.Background(), r, cs)
	}
	return results
}

func TestExampleGoodPassesEveryCase(t *testing.T) {
	for name, r := range replayAll(t, "example-good") {
		if !r.Passed() {
			t.Errorf("%s: %v", name, r.Failures)
		}
	}
}

// Every weak reply is valid JSON with verbatim evidence; the grader must still catch it.
func TestExampleWeakIsCaught(t *testing.T) {
	wantFailure := map[string]string{
		"crashloop-no-cause": `summary claims "out of memory"`,
		"image-tag-missing":  "summary mentions none of [tag image]",
		"two-failures":       "missing suspect pod/cart-7b9c5f6d4-mq8zt",
		"oomkilled":          "", // this one is fine
		"healthy":            "",
	}
	for name, r := range replayAll(t, "example-weak") {
		want := wantFailure[name]
		got := strings.Join(r.Failures, "; ")
		switch {
		case want == "" && !r.Passed():
			t.Errorf("%s: unexpected failures: %s", name, got)
		case want != "" && !strings.Contains(got, want):
			t.Errorf("%s: failures = %q, want one containing %q", name, got, want)
		}
	}
}

func TestGrade(t *testing.T) {
	two := report.EventReport{Suspects: []report.Suspect{{Object: "pod/b"}, {Object: "pod/a"}}}
	tests := []struct {
		name   string
		called bool
		want   Want
		rep    report.EventReport
		fail   string // substring of the expected failure; empty means pass
	}{
		{name: "order matters", called: true, want: Want{First: "pod/a"}, rep: two, fail: "first suspect = pod/b"},
		{name: "healthy object named", called: true, want: Want{MustNotName: []string{"pod/b"}}, rep: two, fail: "pod/b named as a suspect"},
		{name: "too many", called: true, want: Want{MaxSuspects: 1}, rep: two, fail: "2 suspects, want at most 1"},
		{name: "unexpected call", called: true, want: Want{NoCall: true}, fail: "model called = true, want false"},
		{name: "summary is case-insensitive", called: true, want: Want{SummaryMentionsAny: []string{"oom"}},
			rep: report.EventReport{Summary: "Killed by the OOM killer"}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			r := grade(Case{Want: tt.want}, Result{Called: tt.called}, tt.rep)
			got := strings.Join(r.Failures, "; ")
			if tt.fail == "" && got != "" || tt.fail != "" && !strings.Contains(got, tt.fail) {
				t.Errorf("failures = %q, want %q", got, tt.fail)
			}
		})
	}
}

func TestRecordThenReplay(t *testing.T) {
	cases := loadCases(t)
	cs := cases[0]
	cs.Dir = t.TempDir()
	good, err := ReplayFor(Case{Dir: casesDir + "/" + cs.Name}, "example-good")
	if err != nil {
		t.Fatal(err)
	}

	live := Run(context.Background(), good, cs) // stands in for a live model
	if err := Record(cs, "some-model", live); err != nil {
		t.Fatal(err)
	}
	replayed, err := ReplayFor(cs, "some-model")
	if err != nil {
		t.Fatal(err)
	}
	if strings.TrimSpace(replayed.Text) != strings.TrimSpace(good.Text) {
		t.Error("replayed reply differs from the recorded one")
	}
}

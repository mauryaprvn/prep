package lrucache

import (
	"bytes"
	"io"
	"strings"
	"testing"
)

func run(t *testing.T, policy string, in io.Reader) string {
	t.Helper()
	var out bytes.Buffer
	r := NewRunner(newCache(t, policy, 2), &out)
	r.Echo = true
	if err := r.Run(in); err != nil {
		t.Fatal(err)
	}
	return out.String()
}

const demoLRU = `> PUT a 1
OK
> PUT b 2
OK
> GET a
1
> GET a
1
> GET b
2
> PUT c 3
OK, evicted a
> GET a
NOT FOUND
> GET b
2
> GET c
3
> DELETE c
DELETED
> SIZE
1
`

const demoLFU = `> PUT a 1
OK
> PUT b 2
OK
> GET a
1
> GET a
1
> GET b
2
> PUT c 3
OK, evicted b
> GET a
1
> GET b
NOT FOUND
> GET c
3
> DELETE c
DELETED
> SIZE
1
`

// The same static script gives a different eviction under each policy.
func TestDemoScript(t *testing.T) {
	if got := run(t, "lru", strings.NewReader(DemoScript)); got != demoLRU {
		t.Fatalf("LRU transcript:\n%s\nwant:\n%s", got, demoLRU)
	}
	if got := run(t, "lfu", strings.NewReader(DemoScript)); got != demoLFU {
		t.Fatalf("LFU transcript:\n%s\nwant:\n%s", got, demoLFU)
	}
}

// Dynamic input arrives one line at a time, like a person who types. The
// transcript must equal the static run of the same lines.
func TestTypedInputMatchesScript(t *testing.T) {
	pr, pw := io.Pipe()
	go func() {
		for _, line := range strings.Split(DemoScript, "\n") {
			io.WriteString(pw, line+"\n")
		}
		pw.Close() // Ctrl-D
	}()
	if got := run(t, "lru", pr); got != demoLRU {
		t.Fatalf("typed input transcript:\n%s\nwant:\n%s", got, demoLRU)
	}
}

func TestBadLinesDoNotStopTheRun(t *testing.T) {
	in := strings.NewReader("FETCH a\nPUT a\nput a 1\nGET a extra\nget a\n")
	want := `> FETCH a
ERROR: unknown command "FETCH"
> PUT a
ERROR: PUT takes 2 argument(s), got 1
> put a 1
OK
> GET a extra
ERROR: GET takes 1 argument(s), got 2
> get a
1
`
	if got := run(t, "lru", in); got != want {
		t.Fatalf("transcript:\n%s\nwant:\n%s", got, want)
	}
}

func TestExitStopsTheRun(t *testing.T) {
	in := strings.NewReader("PUT a 1\nEXIT\nGET a\n")
	want := "> PUT a 1\nOK\n> EXIT\n"
	if got := run(t, "lru", in); got != want {
		t.Fatalf("transcript %q, want %q", got, want)
	}
}

func TestParse(t *testing.T) {
	cases := []struct {
		line string
		want Command
		err  bool
	}{
		{"PUT k v", Command{OpPut, "k", "v"}, false},
		{"  get   K  ", Command{OpGet, "K", ""}, false},
		{"Delete k", Command{OpDelete, "k", ""}, false},
		{"SIZE", Command{Op: OpSize}, false},
		{"exit", Command{Op: OpExit}, false},
		{"", Command{}, true},
		{"PUT k", Command{}, true},
		{"SIZE 3", Command{}, true},
		{"PEEK k", Command{}, true},
	}
	for _, c := range cases {
		got, err := Parse(c.line)
		if (err != nil) != c.err || got != c.want {
			t.Errorf("Parse(%q) = %+v, %v; want %+v, error %v", c.line, got, err, c.want, c.err)
		}
	}
}

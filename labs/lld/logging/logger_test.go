package logging

import (
	"bytes"
	"encoding/json"
	"strings"
	"sync"
	"testing"
	"time"
)

var t0 = time.Date(2026, 10, 2, 10, 0, 0, 0, time.UTC)

// capture keeps every record it gets. It is the test double for Sink.
type capture struct {
	mu   sync.Mutex
	recs []Record
}

func (c *capture) Write(r Record) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.recs = append(c.recs, r)
	return nil
}
func (c *capture) Flush() error { return nil }
func (c *capture) Close() error { return nil }

func newTestRegistry(root Level) (*Registry, *capture) {
	c := &capture{}
	r := NewRegistry(root, c)
	r.now = func() time.Time { return t0 }
	return r, c
}

func TestLevelFilterSkipsBeforeBuildingRecord(t *testing.T) {
	reg, c := newTestRegistry(Info)
	log := reg.Logger("app")
	log.Debug("hidden")
	log.Info("shown")
	if len(c.recs) != 1 || c.recs[0].Msg != "shown" {
		t.Fatalf("got %+v", c.recs)
	}
	allocs := testing.AllocsPerRun(100, func() { log.Debug("hidden", F("k", 1)) })
	if allocs != 0 {
		t.Fatalf("disabled Debug allocated %v times", allocs)
	}
}

func TestDottedNamesInheritLevels(t *testing.T) {
	reg, _ := newTestRegistry(Warn)
	reg.SetLevel("app.db", Debug)
	cases := map[string]Level{
		"app":         Warn,  // no rule: root
		"app.db":      Debug, // exact rule
		"app.db.pool": Debug, // inherits app.db
		"app.dbx":     Warn,  // "app.db" is not a dotted prefix of "app.dbx"
	}
	for name, want := range cases {
		if got := Level(reg.Logger(name).level.Load()); got != want {
			t.Errorf("%s: level %v, want %v", name, got, want)
		}
	}
}

func TestSetLevelReachesExistingLoggers(t *testing.T) {
	reg, c := newTestRegistry(Info)
	pool := reg.Logger("app.db.pool") // built before the change
	pool.Debug("before")
	reg.SetLevel("app.db", Debug)
	pool.Debug("after")
	reg.SetLevel("app", Off)
	pool.Error("muted") // the closer rule app.db still wins
	reg.SetLevel("app.db", Off)
	pool.Error("off")
	var got []string
	for _, r := range c.recs {
		got = append(got, r.Msg)
	}
	if strings.Join(got, ",") != "after,muted" {
		t.Fatalf("got %v", got)
	}
}

func TestWithChildrenDoNotShareFields(t *testing.T) {
	reg, c := newTestRegistry(Debug)
	base := reg.Logger("api").With(F("svc", "orders"))
	a := base.With(F("req", "a"))
	b := base.With(F("req", "b")) // with a plain append, b could overwrite a's field
	a.Info("x")
	b.Info("y")
	base.Info("z")
	if got := c.recs[0].Fields[1].Value; got != "a" {
		t.Fatalf("a's field changed to %v", got)
	}
	if len(c.recs[2].Fields) != 1 {
		t.Fatalf("parent gained fields: %v", c.recs[2].Fields)
	}
}

func TestRecordDoesNotAliasCallerSlice(t *testing.T) {
	reg, c := newTestRegistry(Debug)
	log := reg.Logger("api")
	fs := []Field{F("user", "alice")}
	log.Info("login", fs...)
	fs[0].Value = "mallory" // the caller reuses its slice
	if got := c.recs[0].Fields[0].Value; got != "alice" {
		t.Fatalf("record changed after the call: %v", got)
	}
}

func TestTextEncoderQuotesNewlines(t *testing.T) {
	r := Record{Time: t0, Level: Info, Logger: "api", Msg: "login ok\n2026 ERROR fake",
		Fields: []Field{F("user", "bob"), F("took", 12*time.Millisecond)}}
	got := string(TextEncoder{}.Encode(nil, r))
	want := `2026-10-02T10:00:00Z INFO api "login ok\n2026 ERROR fake" user=bob took=12ms` + "\n"
	if got != want {
		t.Fatalf("got  %q\nwant %q", got, want)
	}
	if strings.Count(got, "\n") != 1 {
		t.Fatal("one record must be one line")
	}
}

func TestJSONEncoderIsValidJSON(t *testing.T) {
	r := Record{Time: t0, Level: Error, Logger: "api", Msg: "bad \"quote\"\n\x01",
		Fields: []Field{F("n", 3), F("ok", false), F("err", bytes.ErrTooLarge), F("m", map[string]int{"a": 1})}}
	line := JSONEncoder{}.Encode(nil, r)
	var m map[string]any
	if err := json.Unmarshal(line, &m); err != nil {
		t.Fatalf("invalid JSON %s: %v", line, err)
	}
	if m["msg"] != "bad \"quote\"\n\x01" || m["n"] != 3.0 || m["level"] != "ERROR" {
		t.Fatalf("got %v", m)
	}
}

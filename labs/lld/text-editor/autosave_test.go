package texteditor

import (
	"strings"
	"sync"
	"testing"
	"time"
)

// While the writer is busy with v1, the editor offers v2 and then v3. The
// writer writes v3 next and never writes v2.
func TestAutosaveKeepsNewest(t *testing.T) {
	started, release := make(chan struct{}), make(chan struct{})
	var mu sync.Mutex
	var wrote []string
	a := NewAutosaver(func(s Snapshot) error {
		mu.Lock()
		wrote = append(wrote, s.String())
		first := len(wrote) == 1
		mu.Unlock()
		if first {
			close(started)
			<-release // a slow disk
		}
		return nil
	})
	a.Offer(NewDocument("v1").Snapshot())
	<-started
	a.Offer(NewDocument("v2").Snapshot())
	a.Offer(NewDocument("v3").Snapshot()) // replaces v2, and does not block
	close(release)
	if err := a.Close(); err != nil {
		t.Fatal(err)
	}
	if got := strings.Join(wrote, " "); got != "v1 v3" {
		t.Fatalf("wrote %s, want v1 v3", got)
	}
}

// dirty is the Listener that the event loop uses to know that the text
// changed since the last autosave.
type dirty bool

func (d *dirty) Changed(Delta) { *d = true }

// The editor goroutine types 3,000 keys while the autosave goroutine writes
// snapshots. Run with -race: the two goroutines share only the buffers, and
// the editor never writes an index that a Snapshot can read.
func TestTypingWhileAutosave(t *testing.T) {
	var mu sync.Mutex
	var last string
	saver := NewAutosaver(func(s Snapshot) error {
		var b strings.Builder
		if err := (HTML{}).Export(&b, s); err != nil {
			return err
		}
		mu.Lock()
		last = s.String()
		mu.Unlock()
		return nil
	})

	keys := make(chan string)
	tick := make(chan time.Time)
	go func() {
		for i := range 3000 {
			keys <- string(rune('a' + i%26))
			if i%50 == 0 {
				tick <- time.Time{}
			}
		}
		close(keys)
	}()

	e, _ := newEditor(fox)
	var changed dirty
	e.Subscribe(&changed)
	runLoop(e, keys, tick, saver, &changed)

	if err := saver.Close(); err != nil {
		t.Fatal(err)
	}
	if want := e.Document().String(); last != want {
		t.Fatalf("last autosave has %d runes, the text has %d", len([]rune(last)), len([]rune(want)))
	}
}

// runLoop is the editor goroutine of an app: it owns e, and it hands the
// autosave goroutine a Snapshot when the text changed. It offers a last
// snapshot when the keys end.
func runLoop(e *Editor, keys <-chan string, tick <-chan time.Time, saver *Autosaver, changed *dirty) {
	for {
		select {
		case k, ok := <-keys:
			if !ok {
				saver.Offer(e.Snapshot())
				return
			}
			e.Type(k)
		case <-tick:
			if *changed {
				saver.Offer(e.Snapshot())
				*changed = false
			}
		}
	}
}

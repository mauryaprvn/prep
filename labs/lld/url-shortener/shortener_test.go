package urlshortener

import (
	"errors"
	"fmt"
	"sync"
	"testing"
	"time"
)

const (
	post   = "https://blog.example/posts/go-generics?utm_source=newsletter"
	flyer  = "https://meetup.example/go/2026-10"
	launch = "https://shop.example/launch"
)

type clock struct{ t time.Time }

func (c *clock) now() time.Time          { return c.t }
func (c *clock) advance(d time.Duration) { c.t = c.t.Add(d) }

type world struct {
	s      *Shortener
	store  *MemoryStore
	blocks *MemoryBlocks
	clicks *ClickCounter
	stats  *MemoryClicks
	clock  *clock
}

// setup matches the note: the sequence already handed out one million ids,
// and each instance reserves 1000 ids at a time.
func setup(t *testing.T) *world {
	t.Helper()
	w := &world{store: NewMemoryStore(), blocks: NewMemoryBlocks(1_000_000), stats: NewMemoryClicks(),
		clock: &clock{time.Date(2026, 10, 2, 9, 0, 0, 0, time.UTC)}}
	w.clicks = NewClickCounter(w.stats, 100_000, 0)
	t.Cleanup(func() { w.clicks.Close() })
	s, err := New(Config{BaseURL: "https://s.example/"}, w.store, NewCounterGenerator(w.blocks, 1000), w.clicks, w.clock.now)
	if err != nil {
		t.Fatal(err)
	}
	w.s = s
	return w
}

func noErr(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func create(t *testing.T, s *Shortener, req CreateRequest) Link {
	t.Helper()
	l, err := s.Create(req)
	noErr(t, err)
	return l
}

func resolve(t *testing.T, s *Shortener, c Code) string {
	t.Helper()
	long, err := s.Resolve(c)
	noErr(t, err)
	return long
}

func stored(t *testing.T, store *MemoryStore, c Code) Link {
	t.Helper()
	l, err := store.Get(c)
	noErr(t, err)
	return l
}

func wantErr(t *testing.T, err, want error) {
	t.Helper()
	if !errors.Is(err, want) {
		t.Fatalf("got error %v, want %v", err, want)
	}
}

// The running example from the note, one step at a time.
func TestStory(t *testing.T) {
	w := setup(t)

	// Alice: a generated code from id 1,000,000.
	alice := create(t, w.s, CreateRequest{LongURL: post, Owner: "alice"})
	if alice.Code != "ZiKOg2Q" || w.s.ShortURL(alice.Code) != "https://s.example/ZiKOg2Q" {
		t.Fatalf("alice got %s", alice.Code)
	}

	// Bob: a custom alias for a printed flyer.
	bob := create(t, w.s, CreateRequest{LongURL: flyer, Owner: "bob", Alias: "go-tips"})
	if bob.Code != "go-tips" {
		t.Fatalf("bob got %s", bob.Code)
	}

	// Carol wants the same alias. Bob's link must not change.
	_, err := w.s.Create(CreateRequest{LongURL: launch, Owner: "carol", Alias: "go-tips"})
	wantErr(t, err, ErrAliasTaken)
	if got := resolve(t, w.s, "go-tips"); got != flyer {
		t.Fatalf("go-tips now points to %s", got)
	}

	// Carol takes a generated code with a 7-day TTL: id 1,000,001.
	carol := create(t, w.s, CreateRequest{LongURL: launch, Owner: "carol", TTL: 7 * 24 * time.Hour})
	if carol.Code != "BCtC8qL" {
		t.Fatalf("carol got %s", carol.Code)
	}

	// Three clicks on Alice's link, then a flush.
	for range 3 {
		if got := resolve(t, w.s, alice.Code); got != post {
			t.Fatalf("resolve: %s", got)
		}
	}
	noErr(t, w.clicks.Flush())
	if n := w.stats.Count(alice.Code); n != 3 {
		t.Fatalf("alice clicks = %d", n)
	}

	// Seven days later Carol's link is Expired; Alice's link has no TTL.
	w.clock.advance(7 * 24 * time.Hour)
	_, err = w.s.Resolve(carol.Code)
	wantErr(t, err, ErrGone)
	resolve(t, w.s, alice.Code)

	// Only Bob can delete go-tips. After the delete, the alias stays taken.
	wantErr(t, w.s.Delete("go-tips", "carol"), ErrForbidden)
	noErr(t, w.s.Delete("go-tips", "bob"))
	_, err = w.s.Resolve("go-tips")
	wantErr(t, err, ErrGone)
	_, err = w.s.Create(CreateRequest{LongURL: launch, Owner: "carol", Alias: "go-tips"})
	wantErr(t, err, ErrAliasTaken)

	// Unknown code.
	_, err = w.s.Resolve("nope123")
	wantErr(t, err, ErrNotFound)
}

func TestRejectsBadURLs(t *testing.T) {
	w := setup(t)
	long := "https://a.example/" + string(make([]byte, MaxURLLen))
	for _, raw := range []string{
		"", "   ", "javascript:alert(1)", "data:text/html,hi", "ftp://files.example/x",
		"https://", "blog.example/no-scheme", "https://bank.example@evil.example/login",
		"https://s.example/ZiKOg2Q", "https://S.EXAMPLE/abc", long,
	} {
		_, err := w.s.Create(CreateRequest{LongURL: raw, Owner: "alice"})
		if !errors.Is(err, ErrInvalidURL) {
			t.Errorf("%.40q: got %v, want ErrInvalidURL", raw, err)
		}
	}
	l := create(t, w.s, CreateRequest{LongURL: "  HTTPS://Blog.Example/Posts?q=1 ", Owner: "alice"})
	if l.LongURL != "https://blog.example/Posts?q=1" {
		t.Fatalf("normalized to %s", l.LongURL)
	}
	_, err := w.s.Create(CreateRequest{LongURL: post, Owner: "alice", TTL: -time.Second})
	wantErr(t, err, ErrInvalidTTL)
}

func TestRejectsBadAliases(t *testing.T) {
	w := setup(t)
	for _, a := range []Code{"abc", "admin", "Links", "has space", "slash/x", "dot.x", "ünï", Code(make([]byte, 33))} {
		_, err := w.s.Create(CreateRequest{LongURL: post, Owner: "alice", Alias: a})
		if !errors.Is(err, ErrInvalidAlias) {
			t.Errorf("%q: got %v, want ErrInvalidAlias", a, err)
		}
	}
	create(t, w.s, CreateRequest{LongURL: post, Owner: "alice", Alias: "Go_Tips-2026"})
}

// 100 goroutines ask for the same alias at once. Exactly one wins, and the
// alias points to the winner's URL.
func TestConcurrentAliasOneWinner(t *testing.T) {
	w := setup(t)
	var wg sync.WaitGroup
	var mu sync.Mutex
	wins, taken := []string{}, 0
	for i := range 100 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			url := fmt.Sprintf("https://shop.example/%d", i)
			_, err := w.s.Create(CreateRequest{LongURL: url, Owner: UserID(fmt.Sprint(i)), Alias: "launch"})
			mu.Lock()
			defer mu.Unlock()
			switch {
			case err == nil:
				wins = append(wins, url)
			case errors.Is(err, ErrAliasTaken):
				taken++
			default:
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if len(wins) != 1 || taken != 99 {
		t.Fatalf("wins=%d taken=%d", len(wins), taken)
	}
	if got := resolve(t, w.s, "launch"); got != wins[0] {
		t.Fatalf("launch points to %s, winner was %s", got, wins[0])
	}
}

// Two instances share the store and the sequence, each with its own
// generator. 8 goroutines on each create 500 links: every code is different.
func TestTwoInstancesNeverShareACode(t *testing.T) {
	store, blocks := NewMemoryStore(), NewMemoryBlocks(1_000_000)
	clicks := NewClickCounter(NewMemoryClicks(), 10, 0)
	defer clicks.Close()
	now := func() time.Time { return time.Unix(0, 0) }
	var instances []*Shortener
	for range 2 {
		s, _ := New(Config{BaseURL: "https://s.example/"}, store, NewCounterGenerator(blocks, 100), clicks, now)
		instances = append(instances, s)
	}
	var wg sync.WaitGroup
	codes := make(chan Code, 8000)
	for _, s := range instances {
		for g := range 8 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for i := range 500 {
					l, err := s.Create(CreateRequest{LongURL: fmt.Sprintf("https://a.example/%d/%d", g, i), Owner: "u"})
					if err != nil {
						t.Error(err)
						return
					}
					codes <- l.Code
				}
			}()
		}
	}
	wg.Wait()
	close(codes)
	seen := map[Code]bool{}
	for c := range codes {
		if seen[c] {
			t.Fatalf("duplicate code %s", c)
		}
		seen[c] = true
	}
	if len(seen) != 8000 {
		t.Fatalf("got %d codes", len(seen))
	}
	// Each instance uses 4000 ids, so it reserves exactly 40 blocks of 100.
	if n := blocks.Calls(); n != 80 {
		t.Fatalf("reserved %d blocks", n)
	}
}

// Case 3: an alias already holds the next generated code. Create skips it.
func TestGeneratedCodeSkipsAnAlias(t *testing.T) {
	w := setup(t)
	next := encode(scramble(1_000_000)) // "ZiKOg2Q"
	create(t, w.s, CreateRequest{LongURL: flyer, Owner: "dave", Alias: next})
	l := create(t, w.s, CreateRequest{LongURL: post, Owner: "alice"})
	if l.Code != encode(scramble(1_000_001)) {
		t.Fatalf("got %s", l.Code)
	}
	if got := resolve(t, w.s, next); got != flyer {
		t.Fatalf("dave's alias now points to %s", got)
	}
}

type scripted struct {
	codes []Code
	i     int
}

func (g *scripted) Next() (Code, error) {
	c := g.codes[g.i%len(g.codes)]
	g.i++
	return c, nil
}

func TestRetriesThenExhausted(t *testing.T) {
	w := setup(t)
	gen := &scripted{codes: []Code{"aaaaaaa", "aaaaaaa", "bbbbbbb"}}
	s, _ := New(Config{BaseURL: "https://s.example/", MaxRetries: 3}, w.store, gen, w.clicks, w.clock.now)

	a := create(t, s, CreateRequest{LongURL: post, Owner: "alice"})
	b := create(t, s, CreateRequest{LongURL: flyer, Owner: "bob"}) // collides once, then gets bbbbbbb
	if a.Code != "aaaaaaa" || b.Code != "bbbbbbb" || gen.i != 3 {
		t.Fatalf("a=%s b=%s calls=%d", a.Code, b.Code, gen.i)
	}

	stuck := &scripted{codes: []Code{"aaaaaaa"}}
	s, _ = New(Config{BaseURL: "https://s.example/", MaxRetries: 3}, w.store, stuck, w.clicks, w.clock.now)
	_, err := s.Create(CreateRequest{LongURL: launch, Owner: "carol"})
	wantErr(t, err, ErrExhausted)
	if stuck.i != 3 {
		t.Fatalf("tried %d times", stuck.i)
	}
}

func TestStatusRules(t *testing.T) {
	w := setup(t)
	l := create(t, w.s, CreateRequest{LongURL: post, Owner: "alice", TTL: time.Hour})

	noErr(t, w.s.Disable(l.Code))
	_, err := w.s.Resolve(l.Code)
	wantErr(t, err, ErrGone)
	noErr(t, w.s.Restore(l.Code))
	resolve(t, w.s, l.Code)

	// Restored after its TTL: the stored status is Active, the reader sees Expired.
	noErr(t, w.s.Disable(l.Code))
	w.clock.advance(2 * time.Hour)
	noErr(t, w.s.Restore(l.Code))
	got := stored(t, w.store, l.Code)
	if got.Status != Active || got.StatusAt(w.clock.now()) != Expired {
		t.Fatalf("stored %v, read %v", got.Status, got.StatusAt(w.clock.now()))
	}

	// An expired link can still be deleted. Deleted is final.
	noErr(t, w.s.Delete(l.Code, "alice"))
	noErr(t, w.s.Delete(l.Code, "alice")) // a second delete changes nothing
	wantErr(t, w.s.Disable(l.Code), ErrGone)
	wantErr(t, w.s.Restore(l.Code), ErrGone)

	// An anonymous link cannot be deleted by an anonymous caller.
	anon := create(t, w.s, CreateRequest{LongURL: flyer})
	wantErr(t, w.s.Delete(anon.Code, ""), ErrForbidden)
	wantErr(t, w.s.Delete("missing", "alice"), ErrNotFound)
}

// An owner deletes while an admin disables. With Get-then-Put the disable
// could write Disabled over Deleted, and a Restore would bring the link back.
// Update runs each change against the current row, so Deleted always wins.
func TestDeleteAndDisableRace(t *testing.T) {
	w := setup(t)
	for i := range 200 {
		l := create(t, w.s, CreateRequest{LongURL: fmt.Sprintf("https://a.example/%d", i), Owner: "alice"})
		var wg sync.WaitGroup
		wg.Add(2)
		go func() { defer wg.Done(); w.s.Delete(l.Code, "alice") }()
		go func() { defer wg.Done(); w.s.Disable(l.Code) }()
		wg.Wait()
		w.s.Restore(l.Code)
		if got := stored(t, w.store, l.Code); got.Status != Deleted {
			t.Fatalf("round %d: status %v", i, got.Status)
		}
	}
}

func BenchmarkResolve(b *testing.B) {
	clicks := NewClickCounter(NewMemoryClicks(), 100_000, 0)
	defer clicks.Close()
	s, _ := New(Config{BaseURL: "https://s.example/"}, NewMemoryStore(), NewCounterGenerator(NewMemoryBlocks(1_000_000), 1000), clicks, time.Now)
	l, _ := s.Create(CreateRequest{LongURL: post, Owner: "alice"})
	b.RunParallel(func(pb *testing.PB) {
		for pb.Next() {
			s.Resolve(l.Code)
		}
	})
}

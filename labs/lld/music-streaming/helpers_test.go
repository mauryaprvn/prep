package musicstreaming

import (
	"math/rand/v2"
	"sync"
	"testing"
	"time"
)

var t0 = time.Date(2026, 10, 3, 9, 0, 0, 0, time.UTC)

type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.now = c.now.Add(d)
}

// scriptRand returns the scripted values in order, then 0.
type scriptRand struct {
	mu   sync.Mutex
	vals []int
}

func (r *scriptRand) IntN(n int) int {
	r.mu.Lock()
	defer r.mu.Unlock()
	if len(r.vals) == 0 {
		return 0
	}
	v := r.vals[0]
	r.vals = r.vals[1:]
	if v < 0 || v >= n {
		panic("scripted value out of range")
	}
	return v
}

// lockedRand is a seeded source that many goroutines can share.
type lockedRand struct {
	mu sync.Mutex
	r  *rand.Rand
}

func newLockedRand(seed uint64) *lockedRand {
	return &lockedRand{r: rand.New(rand.NewPCG(seed, seed+1))}
}

func (r *lockedRand) IntN(n int) int {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.r.IntN(n)
}

type memCatalog struct {
	tracks map[TrackID]Track
	albums map[AlbumID]Album
}

func (c *memCatalog) Album(id AlbumID) (Album, error) {
	a, ok := c.albums[id]
	if !ok {
		return Album{}, ErrNotFound
	}
	return a, nil
}

func (c *memCatalog) Tracks(ids []TrackID) map[TrackID]Track {
	out := map[TrackID]Track{}
	for _, id := range ids {
		if t, ok := c.tracks[id]; ok {
			out[id] = t
		}
	}
	return out
}

type recNotifier struct {
	mu     sync.Mutex
	pushes map[DeviceID][]StateView
}

func (n *recNotifier) Push(_ UserID, d DeviceID, v StateView) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.pushes[d] = append(n.pushes[d], v)
}

// newest returns the push with the highest version, as a device keeps it.
func (n *recNotifier) newest(d DeviceID) StateView {
	n.mu.Lock()
	defer n.mu.Unlock()
	var best StateView
	for _, v := range n.pushes[d] {
		if v.Version > best.Version {
			best = v
		}
	}
	return best
}

type recLog struct {
	mu     sync.Mutex
	seen   map[string]bool
	events []PlayEvent
}

func (l *recLog) Record(e PlayEvent) {
	l.mu.Lock()
	defer l.mu.Unlock()
	key := string(e.User) + "/" + string(e.Play)
	if l.seen[key] {
		return
	}
	l.seen[key] = true
	l.events = append(l.events, e)
}

func (l *recLog) count() int {
	l.mu.Lock()
	defer l.mu.Unlock()
	return len(l.events)
}

const (
	maya   UserID   = "maya"
	ravi   UserID   = "ravi"
	phone  DeviceID = "phone"
	laptop DeviceID = "laptop"
)

func track(id string, d time.Duration, markets ...Country) Track {
	return Track{ID: TrackID(id), Title: id, Duration: d, Markets: markets}
}

type fixture struct {
	t        *testing.T
	svc      *Service
	clock    *fakeClock
	rnd      *scriptRand
	store    *PlaylistStore
	push     *recNotifier
	log      *recLog
	roadTrip PlaylistID
	entries  []EntryID
}

// newFixture builds the running example. Maya, in India, has a phone and a
// laptop. Her collaborative playlist "Road Trip" holds A, B, C, D and E, each
// 3:00 long. X is a 3:30 track for the user queue. Z is licensed only in the US.
func newFixture(t *testing.T, plan Plan) *fixture {
	t.Helper()
	min3 := 3 * time.Minute
	cat := &memCatalog{tracks: map[TrackID]Track{}, albums: map[AlbumID]Album{}}
	for _, tr := range []Track{
		track("A", min3, "IN", "US"), track("B", min3, "IN", "US"), track("C", min3, "IN", "US"),
		track("D", min3, "IN", "US"), track("E", min3, "IN", "US"),
		track("X", 3*time.Minute+30*time.Second, "IN", "US"), track("Z", min3, "US"),
	} {
		cat.tracks[tr.ID] = tr
	}
	cat.albums["album-1"] = Album{ID: "album-1", Title: "Album", Tracks: []TrackID{"A", "B", "C"}}

	f := &fixture{
		t: t, clock: &fakeClock{now: t0}, rnd: &scriptRand{}, store: NewPlaylistStore(),
		push: &recNotifier{pushes: map[DeviceID][]StateView{}},
		log:  &recLog{seen: map[string]bool{}},
	}
	f.svc = NewService(DefaultConfig(), Deps{
		Clock: f.clock, Rand: f.rnd, Catalog: cat, Playlists: f.store,
		Access: RegionAccess{}, Notifier: f.push, PlayLog: f.log,
	})
	f.svc.AddUser(User{ID: maya, Plan: plan, Country: "IN"})
	f.svc.AddUser(User{ID: ravi, Plan: Premium, Country: "IN"})
	f.roadTrip = f.store.Create(maya, "Road Trip", true)
	for _, id := range []TrackID{"A", "B", "C", "D", "E"} {
		e, err := f.store.Add(f.roadTrip, maya, id)
		f.must(err)
		f.entries = append(f.entries, e)
	}
	f.must(f.svc.Connect(maya, phone, "Maya's phone"))
	f.must(f.svc.Connect(maya, laptop, "Maya's laptop"))
	return f
}

func (f *fixture) must(err error) {
	f.t.Helper()
	if err != nil {
		f.t.Fatal(err)
	}
}

func (f *fixture) state() StateView {
	f.t.Helper()
	v, err := f.svc.State(maya)
	f.must(err)
	return v
}

// play starts Road Trip at start on the phone and reports BufferReady.
func (f *fixture) play(start int) StateView {
	f.t.Helper()
	f.must(f.svc.Play(maya, phone, ContextRef{PlaylistContext, string(f.roadTrip)}, start))
	f.ready()
	return f.state()
}

// ready reports BufferReady for the current play from the active device.
func (f *fixture) ready() {
	f.t.Helper()
	v := f.state()
	f.must(f.svc.Report(maya, DeviceEvent{Device: v.Device, Kind: BufferReady, Play: v.Play}))
}

// report sends an event about the current play from the active device.
func (f *fixture) report(k DeviceEventKind) error {
	v := f.state()
	return f.svc.Report(maya, DeviceEvent{Device: v.Device, Kind: k, Play: v.Play})
}

func (f *fixture) next() {
	f.t.Helper()
	f.must(f.svc.Next(maya, phone, f.state().Play))
	f.ready()
}

func (f *fixture) expect(track TrackID, state PlayerState, upNext ...TrackID) {
	f.t.Helper()
	v := f.state()
	if v.Track != track || v.State != state {
		f.t.Fatalf("got %s in state %d, want %s in state %d", v.Track, v.State, track, state)
	}
	if upNext != nil && !equalIDs(v.UpNext, upNext) {
		f.t.Fatalf("up next: got %v, want %v", v.UpNext, upNext)
	}
}

func equalIDs(a, b []TrackID) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

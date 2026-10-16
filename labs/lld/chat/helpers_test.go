package chat

import (
	"errors"
	"slices"
	"sync"
	"testing"
	"time"
)

const (
	alice UserID = "alice"
	bob   UserID = "bob"
	carol UserID = "carol"
	dave  UserID = "dave"

	phone  DeviceID = "phone"
	laptop DeviceID = "laptop"
)

var t0 = time.Date(2026, 10, 3, 9, 0, 0, 0, time.UTC)

type notice struct {
	User UserID
	Seq  Seq
}

// fakeNotifier records each notification.
type fakeNotifier struct {
	mu      sync.Mutex
	notices []notice
}

func (f *fakeNotifier) Notify(u UserID, m Message) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.notices = append(f.notices, notice{u, m.Seq})
}

func (f *fakeNotifier) all() []notice {
	f.mu.Lock()
	defer f.mu.Unlock()
	return slices.Clone(f.notices)
}

// trip is the running example of the note: the group Trip with Alice (admin),
// Bob and Carol. Bob has a phone and a laptop.
type trip struct {
	t      *testing.T
	srv    *Server
	notes  *fakeNotifier
	now    time.Time
	id     ChatID
	alice  *Client
	bobP   *Client // Bob's phone
	bobL   *Client // Bob's laptop
	carol  *Client
	online []*Client
}

// newTrip builds the state of the first figure:
//
//	Seq 1 alice "Land at 9"
//	Seq 2 bob   "I'll pick up"   (Bob's laptop goes to sleep after this one)
//	Seq 3 alice "Thanks"
//	Seq 4 carol "Snacks?"        (Carol goes offline after this one)
//	Seq 5 alice "Done"
//
// Cursors: Alice Read 5; Bob Delivered 5, Read 3; Carol Delivered 4, Read 4.
func newTrip(t *testing.T) *trip {
	t.Helper()
	f := &trip{t: t, notes: &fakeNotifier{}, now: t0}
	f.srv = NewServer(f.notes, func() time.Time { return f.now })
	f.id = f.srv.CreateGroup(alice, bob, carol)
	f.alice = NewClient(f.srv, alice, phone)
	f.bobP = NewClient(f.srv, bob, phone)
	f.bobL = NewClient(f.srv, bob, laptop)
	f.carol = NewClient(f.srv, carol, phone)
	for _, cl := range []*Client{f.alice, f.bobP, f.bobL, f.carol} {
		f.connect(cl)
	}

	f.send(f.alice, "Land at 9")
	f.send(f.bobP, "I'll pick up")
	f.disconnect(f.bobL)
	f.send(f.alice, "Thanks")
	f.send(f.carol, "Snacks?")
	f.must(f.srv.MarkRead(f.id, bob, 3))
	f.must(f.carol.MarkRead(f.id))
	f.disconnect(f.carol)
	f.send(f.alice, "Done")
	f.must(f.alice.MarkRead(f.id))
	f.drain()
	return f
}

func (f *trip) must(err error) {
	f.t.Helper()
	if err != nil {
		f.t.Fatal(err)
	}
}

func (f *trip) connect(cl *Client) {
	f.t.Helper()
	f.must(cl.Connect())
	if !slices.Contains(f.online, cl) {
		f.online = append(f.online, cl)
	}
	f.drain()
}

func (f *trip) disconnect(cl *Client) {
	cl.Disconnect()
	f.online = slices.DeleteFunc(f.online, func(o *Client) bool { return o == cl })
}

// drain lets every online device handle its queue.
func (f *trip) drain() {
	f.t.Helper()
	for _, cl := range f.online {
		f.must(cl.Drain())
	}
}

// send sends text from cl, then lets every online device handle its queue.
func (f *trip) send(cl *Client, text string) Message {
	f.t.Helper()
	m, err := cl.Send(f.id, text)
	f.must(err)
	f.drain()
	return m
}

func (f *trip) status(seq Seq) Status {
	f.t.Helper()
	st, err := f.srv.Status(f.id, seq)
	f.must(err)
	return st
}

func (f *trip) member(u UserID) Member {
	c, _ := f.srv.chat(f.id)
	c.mu.Lock()
	defer c.mu.Unlock()
	return *c.members[u]
}

// fullLog returns every message of chat id that u may see.
func fullLog(t *testing.T, srv *Server, id ChatID, u UserID) []Message {
	t.Helper()
	var all []Message
	var after Seq
	for {
		page, err := srv.Sync(id, u, after, PageSize)
		if err != nil {
			t.Fatal(err)
		}
		all = append(all, page...)
		if len(page) < PageSize {
			return all
		}
		after = page[len(page)-1].Seq
	}
}

// checkCopy fails unless the device holds exactly the server's messages, in order.
func checkCopy(t *testing.T, cl *Client, id ChatID) {
	t.Helper()
	want := fullLog(t, cl.srv, id, cl.User)
	got := cl.msgs[id]
	if len(got) != len(want) {
		t.Fatalf("%s/%s holds %d messages, want %d", cl.User, cl.Device, len(got), len(want))
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("%s/%s message %d = %+v, want %+v", cl.User, cl.Device, i, got[i], want[i])
		}
	}
}

func seqs(ms []Message) []Seq {
	out := make([]Seq, len(ms))
	for i, m := range ms {
		out[i] = m.Seq
	}
	return out
}

// queued returns the events in the queue of cl without handling them.
func queued(cl *Client) []Event {
	var evs []Event
	for {
		select {
		case ev, ok := <-cl.conn.Events():
			if !ok {
				return evs
			}
			evs = append(evs, ev)
		default:
			return evs
		}
	}
}

func receiptsFrom(cl *Client, u UserID) []Receipt {
	var out []Receipt
	for _, r := range cl.receipts {
		if r.User == u {
			out = append(out, r)
		}
	}
	return out
}

func isClosed(err error) bool { return errors.Is(err, ErrClosed) }

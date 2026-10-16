package chat

import (
	"fmt"
	"math/rand/v2"
	"sync"
	"testing"
	"time"
)

// Twenty goroutines retry one send at the same time. One message is stored.
func TestConcurrentRetriesStoreOnce(t *testing.T) {
	f := newTrip(t)
	var wg sync.WaitGroup
	got := make([]Seq, 20)
	for i := range got {
		wg.Add(1)
		go func() {
			defer wg.Done()
			m, err := f.srv.Send(f.id, alice, "phone/42", "Gate 4")
			if err != nil {
				t.Error(err)
			}
			got[i] = m.Seq
		}()
	}
	wg.Wait()
	for _, s := range got {
		if s != 6 {
			t.Fatalf("a retry got Seq %d, want 6", s)
		}
	}
	if n := len(fullLog(t, f.srv, f.id, alice)); n != 6 {
		t.Fatalf("the log holds %d messages, want 6", n)
	}
}

// Each device runs in its own goroutine and does random actions: send, read,
// type, drain its queue, and drop its connection. A device can fall behind and
// lose its connection. Afterward every device holds the log with no gaps and
// no duplicates, and every cursor obeys Read <= Delivered <= last.
func TestRandomDevicesConverge(t *testing.T) {
	srv := NewServer(&fakeNotifier{}, func() time.Time { return t0 })
	users := []UserID{alice, bob, carol, dave}
	group := srv.CreateGroup(alice, bob, carol, dave)
	direct := srv.Direct(alice, bob)
	var clients []*Client
	for _, u := range users {
		for _, d := range []DeviceID{phone, laptop} {
			cl := NewClient(srv, u, d)
			if err := cl.Connect(); err != nil {
				t.Fatal(err)
			}
			clients = append(clients, cl)
		}
	}

	var wg sync.WaitGroup
	for i, cl := range clients {
		wg.Add(1)
		go func() {
			defer wg.Done()
			rnd := rand.New(rand.NewPCG(uint64(i), 7))
			for n := range 400 {
				id := group
				if (cl.User == alice || cl.User == bob) && rnd.IntN(3) == 0 {
					id = direct
				}
				var err error
				switch r := rnd.IntN(100); {
				case r < 40:
					_, err = cl.Send(id, fmt.Sprintf("%s/%s #%d", cl.User, cl.Device, n))
				case r < 50:
					err = cl.MarkRead(id)
				case r < 55:
					err = srv.Typing(id, cl.User)
				case r < 58:
					cl.Disconnect()
				default:
					err = cl.Drain()
				}
				if isClosed(err) {
					err = cl.Connect()
				}
				if err != nil {
					t.Error(err)
					return
				}
			}
		}()
	}
	wg.Wait()

	for _, cl := range clients {
		if err := cl.Connect(); err != nil {
			t.Fatal(err)
		}
		if err := cl.Drain(); err != nil {
			t.Fatal(err)
		}
		checkCopy(t, cl, group)
		if cl.User == alice || cl.User == bob {
			checkCopy(t, cl, direct)
		}
	}
	for _, cl := range clients { // the syncs above moved cursors; take the last Ticks
		if err := cl.Drain(); err != nil {
			t.Fatal(err)
		}
		for id, msgs := range cl.msgs {
			for _, m := range msgs {
				want, _ := srv.Status(id, m.Seq)
				if m.From == cl.User && cl.Status(id, m.Seq) != want {
					t.Errorf("%s/%s shows %v on %s Seq %d, the server %v", cl.User, cl.Device, cl.Status(id, m.Seq), id, m.Seq, want)
				}
			}
		}
	}
	for _, id := range []ChatID{group, direct} {
		c, _ := srv.chat(id)
		c.mu.Lock()
		for u, m := range c.members {
			if !(m.Read <= m.Delivered && m.Delivered <= c.lastLocked()) {
				t.Errorf("%s in %s: Read %d, Delivered %d, last %d", u, id, m.Read, m.Delivered, c.lastLocked())
			}
		}
		c.mu.Unlock()
	}
}

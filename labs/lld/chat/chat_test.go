package chat

import (
	"errors"
	"slices"
	"testing"
	"time"
)

// The first figure of the note.
func TestTripCursorsAndTicks(t *testing.T) {
	f := newTrip(t)
	for u, want := range map[UserID][2]Seq{alice: {5, 5}, bob: {5, 3}, carol: {4, 4}} {
		m := f.member(u)
		if m.Delivered != want[0] || m.Read != want[1] {
			t.Errorf("%s: Delivered %d, Read %d; want %d, %d", u, m.Delivered, m.Read, want[0], want[1])
		}
	}
	for seq, want := range map[Seq]Status{1: Read, 3: Read, 5: Sent} {
		if got := f.status(seq); got != want {
			t.Errorf("status(%d) = %v, want %v", seq, got, want)
		}
	}
	for _, cl := range []*Client{f.alice, f.bobP} {
		checkCopy(t, cl, f.id)
	}
}

// Requirement: one order. Every device holds the same messages in Seq order.
func TestEveryDeviceHasTheSameOrder(t *testing.T) {
	f := newTrip(t)
	f.send(f.bobP, "On my way")
	f.send(f.alice, "See you")
	f.connect(f.bobL)
	f.connect(f.carol)
	for _, cl := range []*Client{f.alice, f.bobP, f.bobL, f.carol} {
		checkCopy(t, cl, f.id)
	}
	if got := seqs(f.carol.msgs[f.id]); !slices.Equal(got, []Seq{1, 2, 3, 4, 5, 6, 7}) {
		t.Fatalf("Carol holds %v", got)
	}
}

// Requirement: safe retry (Case 1 and Case 2).
func TestRetryReturnsTheFirstMessage(t *testing.T) {
	f := newTrip(t)
	first, err := f.srv.Send(f.id, alice, "phone/9", "Gate 4")
	f.must(err)
	again, err := f.srv.Send(f.id, alice, "phone/9", "Gate 4")
	f.must(err)
	if first != again || first.Seq != 6 {
		t.Fatalf("retry got %+v, first %+v", again, first)
	}
	if n := len(queued(f.bobP)); n != 1 {
		t.Fatalf("Bob's phone got %d pushes, want 1", n)
	}
	if len(fullLog(t, f.srv, f.id, alice)) != 6 {
		t.Fatal("the retry added a message")
	}
}

// Requirement: offline delivery. Carol is offline at Seq 5.
func TestOfflineUserIsNotifiedAndSyncs(t *testing.T) {
	f := newTrip(t)
	if got := f.notes.all(); !slices.Equal(got, []notice{{carol, 5}}) {
		t.Fatalf("notifications %v, want Carol for Seq 5", got)
	}
	f.connect(f.carol)
	checkCopy(t, f.carol, f.id)
	if f.status(5) != Delivered {
		t.Fatalf("status(5) = %v, want Delivered", f.status(5))
	}
	if got := f.alice.Status(f.id, 5); got != Delivered {
		t.Fatalf("Alice's phone shows %v on Seq 5, want Delivered", got)
	}
}

// Bob's ack alone does not give two ticks: Carol is still at Seq 4. When
// Alice removes Carol, Carol no longer holds the ticks back.
func TestTicksWaitForEveryOtherMember(t *testing.T) {
	f := newTrip(t)
	f.send(f.alice, "Boarding") // Seq 6; Bob's phone acks it at once
	if got := f.alice.Status(f.id, 6); got != Sent {
		t.Fatalf("Alice's phone shows %v on Seq 6 while Carol is offline, want Sent", got)
	}
	if got := f.alice.Status(f.id, 3); got != Read {
		t.Fatalf("Alice's phone shows %v on Seq 3, want Read", got)
	}
	f.must(f.srv.RemoveMember(f.id, alice, carol))
	f.drain()
	if got := f.alice.Status(f.id, 6); got != Delivered {
		t.Fatalf("Alice's phone shows %v on Seq 6 after Carol left, want Delivered", got)
	}
}

// Requirement: several devices. Bob reads on his phone; his laptop is open.
func TestReadOnOneDeviceTellsTheOthers(t *testing.T) {
	f := newTrip(t)
	f.connect(f.carol)
	f.connect(f.bobL)
	f.bobL.receipts = nil

	f.must(f.bobP.MarkRead(f.id))
	f.drain()
	want := Receipt{f.id, bob, 5}
	if got := receiptsFrom(f.bobL, bob); !slices.Equal(got, []Receipt{want}) {
		t.Fatalf("Bob's laptop got %v, want %v to clear its badge", got, want)
	}
	if got := f.alice.Status(f.id, 5); got != Delivered {
		t.Fatalf("Alice's phone shows %v on Seq 5, want Delivered: Carol has not read it", got)
	}

	f.must(f.bobL.MarkRead(f.id)) // the laptop also opens the chat
	f.drain()
	if got := queued(f.alice); len(got) != 0 {
		t.Fatalf("Alice got %v after a repeated read, want nothing", got)
	}
	f.must(f.carol.MarkRead(f.id))
	f.drain()
	if got := f.alice.Status(f.id, 5); got != Read || f.status(5) != Read {
		t.Fatalf("Alice's phone shows %v, the server %v; want Read", got, f.status(5))
	}
}

// A receipt only moves a cursor forward, and a read message is delivered.
func TestReceiptRules(t *testing.T) {
	f := newTrip(t)
	if err := f.srv.Ack(f.id, bob, 9); !errors.Is(err, ErrBadSeq) {
		t.Fatalf("Ack past the log: %v, want ErrBadSeq", err)
	}
	f.must(f.srv.Ack(f.id, bob, 4)) // older than Bob's Delivered 5
	f.must(f.srv.MarkRead(f.id, bob, 2))
	if got := queued(f.alice); len(got) != 0 {
		t.Fatalf("old receipts reached Alice: %v", got)
	}
	if err := f.srv.MarkRead(f.id, dave, 1); !errors.Is(err, ErrNotMember) {
		t.Fatalf("MarkRead by a non-member: %v", err)
	}

	f.must(f.srv.MarkRead(f.id, carol, 5)) // Carol reads on the web; her Delivered was 4
	if m := f.member(carol); m.Read != 5 || m.Delivered != 5 {
		t.Fatalf("Carol: %+v, want Read 5 and Delivered 5", m)
	}
}

// Case 3 and Case 4: the push of Seq 6 reaches Bob's laptop while it syncs.
func TestPushDuringSyncIsDroppedAsDuplicate(t *testing.T) {
	f := newTrip(t)
	f.bobL.conn = f.srv.Connect(bob, laptop) // step 1 of Connect: the queue is open
	f.send(f.alice, "Boarding")              // Seq 6 goes into the laptop's queue
	f.must(f.bobL.sync(f.id))                // step 2: Sync returns 3, 4, 5 and 6
	if got := seqs(f.bobL.msgs[f.id]); !slices.Equal(got, []Seq{1, 2, 3, 4, 5, 6}) {
		t.Fatalf("after sync the laptop holds %v", got)
	}
	f.must(f.bobL.Drain()) // the push of Seq 6 is a duplicate
	checkCopy(t, f.bobL, f.id)
}

// Case 5: Dave is added at Seq 6. His first push is a gap.
func TestNewMemberSyncsFromTheAddedMessage(t *testing.T) {
	f := newTrip(t)
	d := NewClient(f.srv, dave, phone)
	f.connect(d)
	if err := f.srv.AddMember(f.id, bob, dave); !errors.Is(err, ErrNotAdmin) {
		t.Fatalf("Bob added Dave: %v, want ErrNotAdmin", err)
	}
	f.must(f.srv.AddMember(f.id, alice, dave))
	f.drain()
	if got := seqs(d.msgs[f.id]); !slices.Equal(got, []Seq{6}) {
		t.Fatalf("Dave holds %v, want [6]", got)
	}
	if m := d.msgs[f.id][0]; m.Kind != Added || m.Member != dave || m.From != alice {
		t.Fatalf("Dave's first message: %+v", m)
	}
	if f.status(5) != Sent {
		t.Fatal("Dave changed the ticks of a message from before he joined")
	}
	if _, ok := f.srv.Chats(dave)[f.id]; !ok {
		t.Fatal("Trip is not in Dave's chats")
	}
}

func TestRemovedMemberGetsNoMore(t *testing.T) {
	f := newTrip(t)
	f.connect(f.carol)
	f.must(f.srv.RemoveMember(f.id, alice, carol))
	f.drain()
	last := f.carol.msgs[f.id][len(f.carol.msgs[f.id])-1]
	if last.Kind != Removed || last.Member != carol {
		t.Fatalf("Carol's last message: %+v", last)
	}
	f.send(f.alice, "Carol left")
	if got := f.carol.last[f.id]; got != 6 {
		t.Fatalf("Carol holds up to %d, want 6", got)
	}
	if _, err := f.srv.Sync(f.id, carol, 0, 10); !errors.Is(err, ErrNotMember) {
		t.Fatalf("Carol synced after removal: %v", err)
	}
	if _, ok := f.srv.Chats(carol)[f.id]; ok {
		t.Fatal("Trip is still in Carol's chats")
	}
	if f.status(5) != Delivered { // only Bob counts now
		t.Fatalf("status(5) = %v, want Delivered", f.status(5))
	}
	f.must(f.srv.RemoveMember(f.id, bob, bob)) // a member may leave
}

func TestDirectIsOnePerPair(t *testing.T) {
	srv := NewServer(&fakeNotifier{}, func() time.Time { return t0 })
	a := srv.Direct(alice, bob)
	if b := srv.Direct(bob, alice); a != b {
		t.Fatalf("Direct gave %s and %s", a, b)
	}
	if err := srv.AddMember(a, alice, carol); !errors.Is(err, ErrDirect) {
		t.Fatalf("AddMember to a direct chat: %v", err)
	}
}

func TestTypingIsNotStored(t *testing.T) {
	f := newTrip(t)
	f.connect(f.carol)
	f.must(f.srv.Typing(f.id, bob))
	f.drain()
	want := []Typing{{f.id, bob}}
	if !slices.Equal(f.alice.typing, want) || !slices.Equal(f.carol.typing, want) {
		t.Fatalf("Alice %v, Carol %v", f.alice.typing, f.carol.typing)
	}
	if len(f.bobP.typing) != 0 {
		t.Fatal("Bob's own phone got his typing event")
	}
	if len(fullLog(t, f.srv, f.id, alice)) != 5 {
		t.Fatal("a typing event went into the log")
	}
}

// Requirement: a slow device. Bob's laptop stops reading its queue.
func TestSlowDeviceIsClosedAndSyncs(t *testing.T) {
	f := newTrip(t)
	f.bobL.conn = f.srv.Connect(bob, laptop)
	f.must(f.bobL.sync(f.id))
	for i := range QueueSize + 1 {
		f.send(f.alice, string(rune('a'+i%26))) // drains Alice and Bob's phone, not the laptop
	}
	if err := f.bobL.Drain(); !isClosed(err) {
		t.Fatalf("the laptop's Drain: %v, want ErrClosed", err)
	}
	checkCopy(t, f.bobP, f.id) // nobody else waited or lost a message
	f.must(f.bobL.Connect())
	f.must(f.bobL.Drain())
	checkCopy(t, f.bobL, f.id)
}

func TestSyncPages(t *testing.T) {
	f := newTrip(t)
	for range 2*PageSize + 50 {
		f.send(f.alice, "x")
	}
	f.connect(f.carol)
	checkCopy(t, f.carol, f.id)
	if m := f.member(carol); m.Delivered != f.carol.last[f.id] {
		t.Fatalf("Carol Delivered %d, holds up to %d", m.Delivered, f.carol.last[f.id])
	}
}

func TestPresenceAndReplacedConnection(t *testing.T) {
	f := newTrip(t)
	if on, seen := f.srv.Presence(carol); on || !seen.Equal(t0) {
		t.Fatalf("Carol: online %v, last seen %v", on, seen)
	}
	c1 := f.srv.Connect(carol, phone)
	c2 := f.srv.Connect(carol, phone) // the phone reconnects before c1 closes
	if _, ok := <-c1.Events(); ok {
		t.Fatal("the replaced connection is still open")
	}
	f.srv.Disconnect(c1) // late close of the old connection
	if on, _ := f.srv.Presence(carol); !on {
		t.Fatal("closing the old connection took Carol offline")
	}
	f.srv.Disconnect(c2)
	if on, _ := f.srv.Presence(carol); on {
		t.Fatal("Carol is online with no connection")
	}
}

// Serve ends when the queue closes, and its Disconnect takes the user offline.
func TestServeStopsWhenTheQueueCloses(t *testing.T) {
	f := newTrip(t)
	c := f.srv.Connect(carol, phone)
	release := make(chan struct{})
	done := make(chan struct{})
	go func() {
		f.srv.Serve(c, func(Event) error { <-release; return nil })
		close(done)
	}()
	for range QueueSize + 2 {
		f.send(f.alice, "x")
	}
	close(release)
	<-done
	if on, _ := f.srv.Presence(carol); on {
		t.Fatal("Carol is online after Serve ended")
	}
}

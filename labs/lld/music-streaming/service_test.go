package musicstreaming

import (
	"errors"
	"testing"
	"time"
)

// The running example: Maya starts Road Trip at B, adds X to the queue, and
// turns shuffle on and off.
func TestRunningExample(t *testing.T) {
	f := newFixture(t, Premium)
	v := f.play(1)
	if v.Device != phone || v.Play != "play-1" {
		t.Fatalf("the phone must be active with play-1: %+v", v)
	}
	f.expect("B", Playing, "C", "D", "E")
	f.must(f.svc.AddToQueue(maya, laptop, "X"))
	f.expect("B", Playing, "X", "C", "D", "E")

	f.rnd.vals = []int{1, 2, 0} // B first, then E, A, D, C
	f.must(f.svc.SetShuffle(maya, laptop, true))
	f.expect("B", Playing, "X", "E", "A", "D", "C")
	f.must(f.svc.SetShuffle(maya, laptop, false))
	f.expect("B", Playing, "X", "C", "D", "E")
	if f.state().Play != "play-1" {
		t.Fatal("a shuffle toggle must not start a new play")
	}
}

func TestLazyPosition(t *testing.T) {
	f := newFixture(t, Premium)
	f.must(f.svc.Play(maya, phone, ContextRef{PlaylistContext, string(f.roadTrip)}, 0))
	f.clock.Advance(2 * time.Second) // the phone loads the audio
	if p := f.state().Position; p != 0 {
		t.Fatalf("Buffering must not move the position: %v", p)
	}
	f.ready()
	f.clock.Advance(42 * time.Second)
	if p := f.state().Position; p != 42*time.Second {
		t.Fatalf("position %v, want 42s", p)
	}
	f.must(f.svc.Pause(maya, laptop))
	f.clock.Advance(time.Hour)
	if v := f.state(); v.Position != 42*time.Second || v.Reason != ByUser {
		t.Fatalf("Paused must freeze the position: %+v", v)
	}
}

func TestQueueThenContext(t *testing.T) {
	f := newFixture(t, Premium)
	f.play(1)
	f.must(f.svc.AddToQueue(maya, phone, "X"))
	f.next()
	f.expect("X", Playing, "C", "D", "E")
	f.next()
	f.expect("C", Playing, "D", "E")
}

func TestEndOfContext(t *testing.T) {
	f := newFixture(t, Premium)
	f.play(4) // E
	f.must(f.report(TrackEnded))
	if v := f.state(); v.State != Idle || v.Play != "" {
		t.Fatalf("RepeatOff: the session must go Idle: %+v", v)
	}
	if err := f.svc.Resume(maya, phone); !errors.Is(err, ErrWrongState) {
		t.Fatalf("Resume in Idle: %v", err)
	}

	f.must(f.svc.SetRepeat(maya, phone, RepeatAll))
	f.play(4)
	f.must(f.report(TrackEnded))
	f.expect("A", Buffering, "B", "C", "D", "E")
}

func TestRepeatOne(t *testing.T) {
	f := newFixture(t, Premium)
	f.must(f.svc.SetRepeat(maya, phone, RepeatOne))
	v := f.play(1)
	f.must(f.report(TrackEnded))
	w := f.state()
	if w.Track != "B" || w.Play == v.Play {
		t.Fatalf("a track end must start a new play of B: %+v", w)
	}
	f.ready()
	f.next()
	f.expect("C", Playing)
}

func TestPrevious(t *testing.T) {
	f := newFixture(t, Premium)
	f.play(2) // C
	f.clock.Advance(10 * time.Second)
	v := f.state()
	f.must(f.svc.Previous(maya, phone, v.Play))
	if w := f.state(); w.Track != "C" || w.Play != v.Play || w.Position != 0 {
		t.Fatalf("after 3 s, Previous must restart the same play: %+v", w)
	}
	f.clock.Advance(2 * time.Second)
	f.must(f.svc.Previous(maya, phone, v.Play))
	f.expect("B", Buffering, "C", "D", "E")

	f.ready()
	f.must(f.svc.AddToQueue(maya, phone, "X"))
	f.next() // X
	f.must(f.svc.Previous(maya, phone, f.state().Play))
	f.expect("B", Buffering, "C", "D", "E")
}

// Two devices press Next for the same play. The session skips one track and
// counts one skip.
func TestTwoDevicesPressNext(t *testing.T) {
	f := newFixture(t, Free)
	v := f.play(1) // B is play-1
	errPhone := f.svc.Next(maya, phone, v.Play)
	errLaptop := f.svc.Next(maya, laptop, v.Play)
	if errPhone != nil || !errors.Is(errLaptop, ErrStale) {
		t.Fatalf("phone %v, laptop %v", errPhone, errLaptop)
	}
	// The phone sent TrackEnded(play-1) before it read the push.
	err := f.svc.Report(maya, DeviceEvent{Device: phone, Kind: TrackEnded, Play: v.Play})
	if !errors.Is(err, ErrStale) {
		t.Fatalf("late TrackEnded: %v", err)
	}
	f.expect("C", Buffering, "D", "E")
	if n := len(f.svc.session(maya).skips); n != 1 {
		t.Fatalf("skips %d, want 1", n)
	}
}

func TestFreeSkipLimit(t *testing.T) {
	f := newFixture(t, Free)
	f.must(f.svc.SetRepeat(maya, phone, RepeatAll))
	f.play(0)
	for range 6 {
		f.clock.Advance(time.Minute)
		f.next()
	}
	f.clock.Advance(time.Minute)
	before := f.state()
	if err := f.svc.Next(maya, phone, before.Play); !errors.Is(err, ErrSkipLimit) {
		t.Fatalf("the 7th skip in an hour: %v", err)
	}
	if after := f.state(); after.Version != before.Version {
		t.Fatal("a refused skip must change nothing")
	}
	f.must(f.report(TrackEnded)) // a track end is not a skip
	f.ready()
	f.clock.Advance(54 * time.Minute) // 61 min: the first skip, at 1 min, left the window
	f.next()
}

// With 1 s of B left, Maya moves playback to the laptop. The phone ends B
// before it reads the push. Only the laptop's TrackEnded moves on, so C plays.
func TestTransfer(t *testing.T) {
	f := newFixture(t, Premium)
	v := f.play(1)
	f.clock.Advance(179 * time.Second) // 2:59
	f.must(f.svc.Transfer(maya, laptop, laptop))
	w := f.state()
	if w.Device != laptop || w.State != Buffering || w.Position != 179*time.Second || w.Play != v.Play {
		t.Fatalf("after transfer: %+v", w)
	}
	f.clock.Advance(time.Second)
	err := f.svc.Report(maya, DeviceEvent{Device: phone, Kind: TrackEnded, Play: v.Play})
	if !errors.Is(err, ErrStale) {
		t.Fatalf("the old device's TrackEnded: %v", err)
	}
	f.ready()
	f.clock.Advance(time.Second)
	f.must(f.report(TrackEnded)) // the laptop ends B
	f.expect("C", Buffering, "D", "E")
}

// The phone goes into a tunnel at 1:40. The sweep puts it offline, and the
// session pauses at 1:40, not at the sweep time.
func TestDeviceLost(t *testing.T) {
	f := newFixture(t, Premium)
	f.play(1)
	for range 10 {
		f.clock.Advance(10 * time.Second)
		f.must(f.svc.Heartbeat(maya, phone))
		f.must(f.svc.Heartbeat(maya, laptop))
	}
	f.clock.Advance(30 * time.Second) // 2:10: the phone is silent for 30 s, not more
	f.must(f.svc.Heartbeat(maya, laptop))
	f.svc.SweepDevices()
	if f.state().Device != phone {
		t.Fatal("30 s of silence must not drop the device")
	}
	f.clock.Advance(5 * time.Second) // 2:15: silent for 35 s
	f.svc.SweepDevices()
	v := f.state()
	if v.State != Paused || v.Reason != DeviceLost || v.Position != 100*time.Second || v.Device != "" {
		t.Fatalf("after the sweep: %+v", v)
	}
	f.clock.Advance(5 * time.Second) // 2:20: the phone is out of the tunnel
	if err := f.svc.Heartbeat(maya, phone); !errors.Is(err, ErrUnknownDevice) {
		t.Fatalf("a lost device must connect again: %v", err)
	}
	f.clock.Advance(time.Second)
	f.must(f.svc.Connect(maya, phone, "Maya's phone"))
	if f.state().Device != "" {
		t.Fatal("a device that comes back must not become active")
	}
	f.clock.Advance(9 * time.Second) // 2:30
	f.must(f.svc.Resume(maya, laptop))
	if w := f.state(); w.Device != laptop || w.State != Buffering || w.Position != 100*time.Second {
		t.Fatalf("after Resume on the laptop: %+v", w)
	}
}

func TestLoadFailures(t *testing.T) {
	f := newFixture(t, Premium)
	f.must(f.svc.Play(maya, phone, ContextRef{PlaylistContext, string(f.roadTrip)}, 0))
	f.must(f.report(LoadFailed))
	f.expect("B", Buffering)
	f.must(f.report(LoadFailed))
	f.expect("C", Buffering)
	f.must(f.report(LoadFailed))
	if v := f.state(); v.State != Paused || v.Reason != TooManyFailures || v.Track != "C" {
		t.Fatalf("the third failure in a row must pause: %+v", v)
	}
	f.must(f.svc.Resume(maya, phone))
	f.ready()
	f.expect("C", Playing)
	if n := f.svc.session(maya).failures; n != 0 {
		t.Fatalf("BufferReady must reset the failures: %d", n)
	}
}

// A play counts after 30 s of listened time. A seek moves the position, not
// the listened time.
func TestPlayCount(t *testing.T) {
	f := newFixture(t, Premium)
	v := f.play(0)
	f.clock.Advance(25 * time.Second)
	f.must(f.svc.Seek(maya, phone, v.Play, 2*time.Minute))
	f.clock.Advance(4 * time.Second)
	f.must(f.svc.Pause(maya, phone)) // position 2:04, listened 29 s
	if f.log.count() != 0 {
		t.Fatal("29 s of listened time must not count")
	}
	f.must(f.svc.Resume(maya, phone))
	f.ready()
	f.clock.Advance(6 * time.Second)
	f.must(f.svc.Pause(maya, phone)) // listened 35 s
	if f.log.count() != 1 || f.log.events[0].Listened != 35*time.Second {
		t.Fatalf("count %d, events %+v", f.log.count(), f.log.events)
	}
	f.must(f.svc.Resume(maya, phone))
	f.ready()
	f.clock.Advance(50 * time.Second)
	f.must(f.report(TrackEnded))
	if f.log.count() != 1 {
		t.Fatal("one play must count once")
	}
}

// A seek near the end does not make a play count.
func TestSeekToEndDoesNotCount(t *testing.T) {
	f := newFixture(t, Premium)
	v := f.play(0)
	f.clock.Advance(5 * time.Second)
	f.must(f.svc.Seek(maya, phone, v.Play, 2*time.Minute+55*time.Second))
	f.clock.Advance(5 * time.Second)
	f.must(f.report(TrackEnded))
	if f.log.count() != 0 {
		t.Fatal("10 s of listened time must not count")
	}
}

func TestEventsForOldPlaysAreStale(t *testing.T) {
	f := newFixture(t, Premium)
	v := f.play(0)
	f.next()
	err := f.svc.Report(maya, DeviceEvent{Device: phone, Kind: TrackEnded, Play: v.Play})
	if !errors.Is(err, ErrStale) {
		t.Fatalf("an event about play-1 after Next: %v", err)
	}
	if err := f.svc.Seek(maya, laptop, v.Play, time.Second); !errors.Is(err, ErrStale) {
		t.Fatalf("a seek on play-1 after Next: %v", err)
	}
	f.expect("B", Playing)
}

func TestTrackEndedWhilePaused(t *testing.T) {
	f := newFixture(t, Premium)
	f.play(0)
	f.must(f.svc.Pause(maya, laptop))
	f.must(f.report(TrackEnded))
	f.expect("A", Paused)
}

func TestPlaylistEditDoesNotChangeTheContext(t *testing.T) {
	f := newFixture(t, Premium)
	f.play(0)
	f.must(f.store.Remove(f.roadTrip, ravi, f.entries[2])) // Ravi removes C
	f.expect("A", Playing, "B", "C", "D", "E")
	f.play(0)
	f.expect("A", Playing, "B", "D", "E")
}

func TestLicensing(t *testing.T) {
	f := newFixture(t, Premium)
	_, err := f.store.Add(f.roadTrip, ravi, "Z")
	f.must(err)
	f.play(0)
	f.expect("A", Playing, "B", "C", "D", "E")
	err = f.svc.Play(maya, phone, ContextRef{PlaylistContext, string(f.roadTrip)}, 5)
	if !errors.Is(err, ErrNotLicensed) {
		t.Fatalf("Play from Z: %v", err)
	}
	if err := f.svc.AddToQueue(maya, phone, "Z"); !errors.Is(err, ErrNotLicensed) {
		t.Fatalf("AddToQueue Z: %v", err)
	}
}

func TestAlbumContext(t *testing.T) {
	f := newFixture(t, Premium)
	f.must(f.svc.Play(maya, laptop, ContextRef{AlbumContext, "album-1"}, 0))
	f.expect("A", Buffering, "B", "C")
	if f.state().Device != laptop {
		t.Fatal("with no active device, the sender becomes active")
	}
}

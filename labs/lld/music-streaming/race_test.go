package musicstreaming

import (
	"errors"
	"math/rand/v2"
	"sync"
	"testing"
	"time"
)

// Twenty goroutines press Next for the same play. Exactly one wins.
func TestConcurrentNextSkipsOnce(t *testing.T) {
	f := newFixture(t, Premium)
	v := f.play(0)
	var wg sync.WaitGroup
	var mu sync.Mutex
	wins := 0
	for i := range 20 {
		dev := phone
		if i%2 == 1 {
			dev = laptop
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			err := f.svc.Next(maya, dev, v.Play)
			if err == nil {
				mu.Lock()
				wins++
				mu.Unlock()
			} else if !errors.Is(err, ErrStale) {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if wins != 1 {
		t.Fatalf("%d skips succeeded, want 1", wins)
	}
	f.expect("B", Buffering)
}

// Three devices send random commands and events with views that can be old.
// Afterward the session invariants hold, and each online device, which keeps
// only the push with the highest version, shows the final state.
func TestRandomCommandsKeepInvariants(t *testing.T) {
	f := newFixture(t, Free)
	f.svc.rnd = newLockedRand(42)
	tablet := DeviceID("tablet")
	f.must(f.svc.Connect(maya, tablet, "Maya's tablet"))
	f.must(f.svc.SetRepeat(maya, phone, RepeatAll))
	f.play(0)
	ref := ContextRef{PlaylistContext, string(f.roadTrip)}

	devices := []DeviceID{phone, laptop, tablet}
	var wg sync.WaitGroup
	for g := range 6 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			r := rand.New(rand.NewPCG(uint64(g), 99))
			for range 400 {
				dev := devices[r.IntN(len(devices))]
				v, _ := f.svc.State(maya)
				switch r.IntN(14) {
				case 0:
					f.svc.Play(maya, dev, ref, r.IntN(5))
				case 1:
					f.svc.Pause(maya, dev)
				case 2:
					f.svc.Resume(maya, dev)
				case 3:
					f.svc.Next(maya, dev, v.Play)
				case 4:
					f.svc.Previous(maya, dev, v.Play)
				case 5:
					f.svc.Seek(maya, dev, v.Play, time.Duration(r.IntN(170))*time.Second)
				case 6:
					f.svc.AddToQueue(maya, dev, "X")
				case 7:
					f.svc.SetShuffle(maya, dev, r.IntN(2) == 0)
				case 8:
					f.svc.Transfer(maya, dev, devices[r.IntN(len(devices))])
				case 9:
					kinds := []DeviceEventKind{BufferReady, BufferEmpty, TrackEnded, LoadFailed}
					f.svc.Report(maya, DeviceEvent{Device: dev, Kind: kinds[r.IntN(4)], Play: v.Play})
				case 10:
					f.svc.Disconnect(maya, dev)
				case 11:
					f.svc.Connect(maya, dev, string(dev))
				case 12:
					f.clock.Advance(time.Duration(r.IntN(20)) * time.Second)
					f.svc.Heartbeat(maya, dev)
				case 13:
					f.svc.SweepDevices()
				}
			}
		}()
	}
	wg.Wait()
	checkInvariants(t, f.svc.session(maya), f.svc.cfg)

	final := f.state()
	for _, d := range final.Devices {
		if d.Status == Offline {
			continue
		}
		if got := f.push.newest(d.ID); got.Version != final.Version {
			t.Fatalf("device %s shows version %d, want %d", d.ID, got.Version, final.Version)
		}
	}
}

func checkInvariants(t *testing.T, ss *Session, cfg Config) {
	t.Helper()
	ss.mu.Lock()
	defer ss.mu.Unlock()
	if ss.active != "" && !ss.devices[ss.active].Online {
		t.Fatalf("the active device %s is offline", ss.active)
	}
	idle := ss.state == Idle
	if idle != (ss.order == nil) || idle != (ss.play == "") {
		t.Fatalf("state %d, order %v, play %q disagree", ss.state, ss.order != nil, ss.play)
	}
	if !idle && ss.offset > ss.duration() {
		t.Fatalf("position %v after the end of the track", ss.offset)
	}
	if (ss.state == Playing || ss.state == Buffering) && ss.active == "" {
		t.Fatal("audio plays with no active device")
	}
	if len(ss.skips) > ss.user.Plan.SkipLimit {
		t.Fatalf("%d skips in the window", len(ss.skips))
	}
	if ss.failures > cfg.MaxLoadFailures {
		t.Fatalf("%d load failures", ss.failures)
	}
}

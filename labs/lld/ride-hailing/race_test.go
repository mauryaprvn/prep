package ridehailing

import (
	"fmt"
	"math/rand"
	"sync"
	"testing"
	"time"
)

// Accept, rider cancel and the offer timer race for one offer. Any order must
// leave the ride Cancelled and every driver free.
func TestAcceptCancelTimerRace(t *testing.T) {
	for i := 0; i < 200; i++ {
		w := newWorld(t, 10)
		w.cast()
		id := w.request("asha")
		o := w.offeredTo(id, "farid")
		var wg sync.WaitGroup
		wg.Add(3)
		go func() { defer wg.Done(); w.svc.AcceptOffer("farid", o.ID) }()
		go func() { defer wg.Done(); w.svc.CancelByRider("asha", id) }()
		go func() { defer wg.Done(); w.clock.Advance(15 * time.Second) }()
		wg.Wait()
		w.check()
		if v := w.ride(id); v.State != Cancelled {
			t.Fatalf("run %d: %+v", i, v)
		}
		for _, d := range []DriverID{"farid", "meena", "ravi"} {
			if w.status(d) != Available {
				t.Fatalf("run %d: %s is %v", i, d, w.status(d))
			}
		}
	}
}

// Many riders and drivers act at once. No driver may ever hold two rides.
func TestNoDoubleBooking(t *testing.T) {
	w := newWorld(t, 5)
	rng := rand.New(rand.NewSource(1))
	var drivers []DriverID
	for i := 0; i < 20; i++ {
		id := DriverID(fmt.Sprintf("d%02d", i))
		drivers = append(drivers, id)
		w.driver(id, Sedan, Point{rng.Intn(6000), rng.Intn(6000)}, time.Duration(1+rng.Intn(9))*time.Minute)
	}

	var wg sync.WaitGroup
	rides := make([]RideID, 40)
	for i := range rides {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			q, _ := w.svc.Quote(RiderID(fmt.Sprintf("r%02d", i)), pickup, drop, Sedan)
			rides[i], _ = w.svc.RequestRide(q.ID)
		}(i)
	}
	wg.Wait()

	stop := make(chan struct{})
	var clockDone sync.WaitGroup
	clockDone.Add(1)
	go func() { // the offer timers fire while the drivers act
		defer clockDone.Done()
		for {
			select {
			case <-stop:
				return
			default:
				w.clock.Advance(time.Second)
			}
		}
	}()
	for n, d := range drivers {
		wg.Add(1)
		go func(d DriverID, seed int64) {
			defer wg.Done()
			rng := rand.New(rand.NewSource(seed))
			for step := 0; step < 200; step++ {
				st, rideID, _ := w.svc.DriverStatus(d)
				if st != Offered {
					continue
				}
				v, err := w.svc.Ride(rideID)
				if err != nil || v.Offer.Driver != d {
					continue
				}
				if rng.Intn(3) == 0 {
					w.svc.DeclineOffer(d, v.Offer.ID)
				} else {
					w.svc.AcceptOffer(d, v.Offer.ID)
				}
			}
		}(d, int64(n))
	}
	for i := range rides {
		if i%4 == 0 {
			wg.Add(1)
			go func(i int) {
				defer wg.Done()
				w.svc.CancelByRider(RiderID(fmt.Sprintf("r%02d", i)), rides[i])
			}(i)
		}
	}
	wg.Wait()
	close(stop)
	clockDone.Wait()
	w.check()

	assigned := map[DriverID]RideID{}
	for _, id := range rides {
		v := w.ride(id)
		if v.State == Assigned {
			if prev, dup := assigned[v.Driver]; dup {
				t.Fatalf("%s holds %s and %s", v.Driver, prev, id)
			}
			assigned[v.Driver] = id
		}
	}
	if len(assigned) == 0 {
		t.Fatal("no ride was assigned; the test exercised nothing")
	}
}

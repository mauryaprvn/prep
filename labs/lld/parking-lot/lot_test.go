package parkinglot

import (
	"errors"
	"reflect"
	"testing"
)

// The visit from the note: enter 10:00, pay 12:50, leave 13:05.
func TestVisit(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	if tk.Spot.ID != "F0-2" {
		t.Fatalf("spot %s; want F0-2", tk.Spot.ID)
	}
	if freeOf(l, 0, Medium) != 1 {
		t.Fatal("board still counts F0-2 as free")
	}

	clock.at("12:50")
	if d, _ := l.Due(tk.ID); d != 150*Rupee {
		t.Fatalf("due %d; want ₹150", d)
	}
	got, err := l.Pay(tk.ID)
	must(t, err)
	if got != 150*Rupee {
		t.Fatalf("paid %d; want ₹150", got)
	}

	clock.at("13:05") // 3 h 05 m would be 4 hours, but the exit window holds the fee
	if _, err := l.Exit(tk.ID); err != nil {
		t.Fatalf("exit inside the window: %v", err)
	}
	if freeOf(l, 0, Medium) != 2 {
		t.Fatal("F0-2 is not free after exit")
	}
	if !reflect.DeepEqual(pay.keys, []string{"T1/0"}) {
		t.Fatalf("keys %v", pay.keys)
	}
}

func TestExitWindowExpires(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("12:50")
	_, err := l.Pay(tk.ID)
	must(t, err)

	clock.at("13:20") // 30 minutes after the payment
	d, err := l.Exit(tk.ID)
	if !errors.Is(err, ErrDue) || d != 50*Rupee {
		t.Fatalf("Exit = %d, %v; want ₹50, ErrDue", d, err)
	}
	if got, _ := l.Pay(tk.ID); got != 50*Rupee {
		t.Fatalf("top-up %d; want ₹50", got)
	}
	_, err = l.Exit(tk.ID)
	must(t, err)
	if pay.total() != 200*Rupee {
		t.Fatalf("charged %d in total; want ₹200 for 4 hours", pay.total())
	}
	if !reflect.DeepEqual(pay.keys, []string{"T1/0", "T1/15000"}) {
		t.Fatalf("keys %v", pay.keys)
	}
}

// The window is over, but the whole stay is still three started hours.
// A separate fee from PaidAt would charge ₹50 more here.
func TestLateExitInsidePaidHours(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("12:10")
	if got, _ := l.Pay(tk.ID); got != 150*Rupee {
		t.Fatalf("paid %d; want ₹150", got)
	}
	clock.at("12:40")
	_, err := l.Exit(tk.ID)
	must(t, err)
	if pay.total() != 150*Rupee {
		t.Fatalf("charged %d; want ₹150", pay.total())
	}
}

func TestFreeMinutes(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("10:10")
	_, err := l.Exit(tk.ID)
	must(t, err)
	if len(pay.keys) != 0 {
		t.Fatal("a free stay called Charge")
	}
}

func TestExitBeforePaying(t *testing.T) {
	l, clock, _ := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("11:00")
	if d, err := l.Exit(tk.ID); !errors.Is(err, ErrDue) || d != 50*Rupee {
		t.Fatalf("Exit = %d, %v; want ₹50, ErrDue", d, err)
	}
	if freeOf(l, 0, Medium) != 1 {
		t.Fatal("a refused exit freed the spot")
	}
}

func TestTicketUsedTwice(t *testing.T) {
	l, _, _ := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	_, err := l.Exit(tk.ID)
	must(t, err)
	if _, err := l.Exit(tk.ID); !errors.Is(err, ErrClosed) {
		t.Fatalf("second exit: %v; want ErrClosed", err)
	}
	if _, err := l.Pay(tk.ID); !errors.Is(err, ErrClosed) {
		t.Fatalf("pay after exit: %v; want ErrClosed", err)
	}
	if freeOf(l, 0, Medium) != 2 {
		t.Fatal("medium count is off after a second exit")
	}
}

func TestDeclinedCardThenRetry(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("11:30")
	pay.decline = true
	if _, err := l.Pay(tk.ID); !errors.Is(err, errDeclined) {
		t.Fatalf("Pay: %v; want errDeclined", err)
	}
	if got, _ := l.Ticket(tk.ID); got.State != Active || got.Paid != 0 {
		t.Fatalf("after decline: %+v", got)
	}
	if _, err := l.Exit(tk.ID); !errors.Is(err, ErrDue) {
		t.Fatalf("exit after decline: %v; want ErrDue", err)
	}
	pay.decline = false
	_, err := l.Pay(tk.ID)
	must(t, err)
	if !reflect.DeepEqual(pay.keys, []string{"T1/0", "T1/0"}) {
		t.Fatalf("keys %v; a retry must reuse the key", pay.keys)
	}
}

// While Charge runs, the ticket is Paying and the lock is free.
func TestPayingBlocksSecondPaymentNotTheLot(t *testing.T) {
	l, clock, pay := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	clock.at("12:50")
	pay.hold = make(chan struct{})
	pay.started = make(chan struct{}, 1)

	done := make(chan Money)
	go func() {
		m, _ := l.Pay(tk.ID)
		done <- m
	}()
	<-pay.started // the first Charge is in progress

	if _, err := l.Pay(tk.ID); !errors.Is(err, ErrPaying) {
		t.Fatalf("second Pay: %v; want ErrPaying", err)
	}
	if _, err := l.Exit(tk.ID); !errors.Is(err, ErrPaying) {
		t.Fatalf("Exit during Charge: %v; want ErrPaying", err)
	}
	mustEnter(t, l, "KA02CD5678", Car) // another lane is not blocked

	close(pay.hold)
	if m := <-done; m != 150*Rupee {
		t.Fatalf("first Pay charged %d; want ₹150", m)
	}
	if len(pay.keys) != 1 {
		t.Fatalf("Charge ran %d times; want 1", len(pay.keys))
	}
}

func TestSamePlateTwice(t *testing.T) {
	l, _, _ := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	if _, err := l.Enter(Vehicle{"KA01AB1234", Car}); !errors.Is(err, ErrInside) {
		t.Fatalf("second Enter: %v; want ErrInside", err)
	}
	_, err := l.Exit(tk.ID)
	must(t, err)
	mustEnter(t, l, "KA01AB1234", Car) // allowed again after exit
}

func TestLostTicket(t *testing.T) {
	l, clock, _ := newLot()
	tk := mustEnter(t, l, "KA01AB1234", Car)
	id, err := l.TicketFor("KA01AB1234")
	must(t, err)
	if id != tk.ID {
		t.Fatalf("TicketFor = %s; want %s", id, tk.ID)
	}
	clock.at("10:05")
	_, err = l.Exit(id)
	must(t, err)
	if _, err := l.TicketFor("KA01AB1234"); !errors.Is(err, ErrNoTicket) {
		t.Fatalf("TicketFor after exit: %v; want ErrNoTicket", err)
	}
}

func TestFullForTrucksOnly(t *testing.T) {
	l, _, _ := newLot()
	mustEnter(t, l, "TRUCK1", Truck)
	mustEnter(t, l, "TRUCK2", Truck)
	if _, err := l.Enter(Vehicle{"TRUCK3", Truck}); !errors.Is(err, ErrFull) {
		t.Fatalf("third truck: %v; want ErrFull", err)
	}
	mustEnter(t, l, "CAR1", Car) // medium spots are still free
}

func TestInvalidVehicle(t *testing.T) {
	l, _, _ := newLot()
	for _, v := range []Vehicle{{"", Car}, {"X", VehicleType(9)}} {
		if _, err := l.Enter(v); !errors.Is(err, ErrInvalid) {
			t.Fatalf("Enter(%+v): %v; want ErrInvalid", v, err)
		}
	}
}

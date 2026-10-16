// Package moviebooking is the lab for markdown/lld/movie-ticket-booking-lld.md.
package moviebooking

import (
	"errors"
	"fmt"
	"strings"
	"time"
)

type (
	ShowID    string
	SeatID    string // "B4": row letter and number
	BookingID string // made by the client; a retry sends the same ID
	UserID    string
)

// Money is an amount in paise. ₹250 is 25000.
type Money int64

const Rupee Money = 100

// Tier is the price class of a seat in the screen layout.
type Tier uint8

const (
	Regular Tier = iota
	Premium
)

// BookingState is the lifecycle of one booking. See the state machine in the note.
type BookingState uint8

const (
	Held      BookingState = iota // seats kept for the user until HeldUntil
	Paying                        // a charge is in progress; the seats stay kept
	Confirmed                     // paid; the seats are sold
	Expired                       // the hold time ran out before a payment
	Cancelled                     // the user gave the seats back before a payment
)

func (s BookingState) String() string {
	return [...]string{"Held", "Paying", "Confirmed", "Expired", "Cancelled"}[s]
}

// SeatStatus is what the seat map shows for one seat. It is derived on read.
type SeatStatus uint8

const (
	SeatFree SeatStatus = iota
	SeatHeld
	SeatBooked
)

const (
	MaxSeats = 10               // seats in one booking
	HoldFor  = 10 * time.Minute // how long a hold keeps its seats
)

var (
	ErrNoShow    = errors.New("no such show")
	ErrNoBooking = errors.New("no such booking")
	ErrInvalid   = errors.New("invalid request")
	ErrTaken     = errors.New("seats taken")
	ErrPaying    = errors.New("payment in progress")
	ErrExpired   = errors.New("hold expired")
	ErrCancelled = errors.New("booking cancelled")
	ErrConfirmed = errors.New("booking confirmed")
	ErrDeclined  = errors.New("payment declined") // a definite no from the provider
)

// TakenError lists the requested seats that another booking keeps.
// errors.Is(err, ErrTaken) is true for it.
type TakenError struct{ Seats []SeatID }

func (e *TakenError) Error() string {
	ids := make([]string, len(e.Seats))
	for i, s := range e.Seats {
		ids[i] = string(s)
	}
	return fmt.Sprintf("seats taken: %s", strings.Join(ids, ", "))
}

func (e *TakenError) Is(target error) bool { return target == ErrTaken }

// Seat is one seat of the screen layout. It never changes.
type Seat struct {
	ID   SeatID
	Tier Tier
}

// ShowInfo is the catalog data of one show. It never changes after creation.
type ShowInfo struct {
	ID      ShowID
	Movie   string
	City    string
	Theater string
	Screen  string
	Start   time.Time
}

// HoldRequest is what a client sends to BookingService.Hold.
type HoldRequest struct {
	Show    ShowID
	Booking BookingID
	User    UserID
	Seats   []SeatID
}

// Pricing is called by Show.Hold; implemented by TierPricing.
// It gives the price of one seat for one show.
type Pricing interface {
	Price(show ShowInfo, seat Seat) Money
}

// Payments is called by BookingService.Pay without a lock; implemented by a provider adapter.
// The provider charges at most once for one key. A definite refusal returns ErrDeclined;
// any other error, such as a timeout, means the result is unknown.
type Payments interface {
	Charge(key string, amount Money) error
}

// Notifier is called by BookingService after the show lock is released; implemented by a push or email sender.
type Notifier interface {
	Notify(user UserID, event string, id BookingID)
}

// ShowStore is called by BookingService; implemented by MemoryStore.
type ShowStore interface {
	Get(id ShowID) (*Show, error)
	Find(movie, city string) []ShowInfo
}

// Clock is called by BookingService; implemented by a wall clock and by a fake in tests.
type Clock interface {
	Now() time.Time
}

// Booking is one user's claim on seats of one show. Show guards it;
// callers get copies.
type Booking struct {
	ID        BookingID
	User      UserID
	Show      ShowID
	Seats     []SeatID
	Amount    Money // frozen at hold time
	State     BookingState
	HeldUntil time.Time
	Attempt   int // payment attempts that the provider declined; part of the payment key
}

// holds reports whether b keeps its seats at time now.
func (b *Booking) holds(now time.Time) bool {
	switch b.State {
	case Paying, Confirmed:
		return true
	case Held:
		return now.Before(b.HeldUntil)
	}
	return false
}

func (b *Booking) copy() Booking {
	c := *b
	c.Seats = append([]SeatID(nil), b.Seats...)
	return c
}

package library

import (
	"errors"
	"fmt"
	"math/rand"
	"sync"
	"testing"
	"time"
)

// One member borrows 20 different books from 20 goroutines at once.
// Exactly MaxLoans borrows succeed.
func TestConcurrentLoanLimit(t *testing.T) {
	w := newWorld(t)
	for i := range 20 {
		isbn := ISBN(fmt.Sprintf("book-%02d", i))
		must(t, w.lib.AddBook(BookInfo{ISBN: isbn, Title: string(isbn)}))
		_, err := w.lib.AddCopy(isbn, Barcode(isbn+"/1"))
		must(t, err)
	}
	var wg sync.WaitGroup
	var mu sync.Mutex
	won, limited := 0, 0
	for i := range 20 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := w.lib.Borrow("alice", Barcode(fmt.Sprintf("book-%02d/1", i)))
			mu.Lock()
			defer mu.Unlock()
			switch {
			case err == nil:
				won++
			case errors.Is(err, ErrLimit):
				limited++
			default:
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if won != MaxLoans || limited != 20-MaxLoans {
		t.Fatalf("%d borrows, %d refused; want %d and %d", won, limited, MaxLoans, 20-MaxLoans)
	}
	w.checkInvariants(t)
}

// Case 3 of the note: a return and a hold for the same book arrive at once.
// Either the hold comes first and gets the copy, or the return comes first
// and the hold is refused. Bob never waits while a copy is on the open shelf.
func TestReturnRacesHold(t *testing.T) {
	for i := range 300 {
		w := newWorld(t)
		w.lib.Borrow("alice", "ddia-1")
		w.lib.Borrow("carol", "ddia-2")
		w.clock.set(oct(10))

		var wg sync.WaitGroup
		var pos int
		var holdErr error
		wg.Add(2)
		go func() { defer wg.Done(); w.lib.Return("ddia-2") }()
		go func() { defer wg.Done(); pos, holdErr = w.lib.PlaceHold("bob", ddia) }()
		wg.Wait()

		state, holder := w.state(t, "ddia-2")
		switch {
		case holdErr == nil && pos == 1 && state == OnHoldShelf && holder == "bob":
		case errors.Is(holdErr, ErrAvailable) && state == Available:
		default:
			t.Fatalf("run %d: hold (%d, %v), ddia-2 %v for %q", i, pos, holdErr, state, holder)
		}
		w.checkInvariants(t)
	}
}

// Many members borrow, return, renew and hold many books at once. The test
// fails on a deadlock (timeout) or a broken invariant.
func TestNoDeadlock(t *testing.T) {
	w := newWorld(t)
	var codes []Barcode
	var isbns []ISBN
	for i := range 6 {
		isbn := ISBN(fmt.Sprintf("book-%d", i))
		isbns = append(isbns, isbn)
		must(t, w.lib.AddBook(BookInfo{ISBN: isbn, Title: string(isbn)}))
		for j := range 2 {
			code := Barcode(fmt.Sprintf("%s/%d", isbn, j))
			codes = append(codes, code)
			_, err := w.lib.AddCopy(isbn, code)
			must(t, err)
		}
	}
	members := []MemberID{"alice", "bob", "carol", "dev"}

	done := make(chan struct{})
	go func() {
		defer close(done)
		var wg sync.WaitGroup
		for g := range 16 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				r := rand.New(rand.NewSource(int64(g)))
				for range 2000 {
					m := members[r.Intn(len(members))]
					code := codes[r.Intn(len(codes))]
					switch r.Intn(6) {
					case 0, 1:
						w.lib.Borrow(m, code)
					case 2:
						w.lib.Return(code)
					case 3:
						w.lib.Renew(m, code)
					case 4:
						w.lib.PlaceHold(m, isbns[r.Intn(len(isbns))])
					case 5:
						w.lib.CancelHold(m, isbns[r.Intn(len(isbns))])
					}
				}
			}()
		}
		wg.Wait()
	}()
	select {
	case <-done:
	case <-time.After(20 * time.Second):
		t.Fatal("deadlock: the workers did not finish")
	}
	w.checkInvariants(t)
}

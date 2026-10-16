package library

import "testing"

// One borrow and one return of the same copy: two Book lock holds,
// each with one Member lock hold inside.
func BenchmarkBorrowReturn(b *testing.B) {
	w := newWorld(b)
	for range b.N {
		if _, err := w.lib.Borrow("alice", "ddia-1"); err != nil {
			b.Fatal(err)
		}
		if _, err := w.lib.Return("ddia-1"); err != nil {
			b.Fatal(err)
		}
	}
}

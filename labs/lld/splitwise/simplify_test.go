package splitwise

import (
	"fmt"
	"math/rand"
	"testing"
)

// settles reports whether payments bring every net amount to zero.
func settles(net map[UserID]Money, payments []Debt) bool {
	left := make(map[UserID]Money)
	for u, n := range net {
		left[u] = n
	}
	for _, p := range payments {
		if p.Amount <= 0 {
			return false
		}
		left[p.From] += p.Amount
		left[p.To] -= p.Amount
	}
	for _, n := range left {
		if n != 0 {
			return false
		}
	}
	return true
}

func moved(payments []Debt) Money {
	var total Money
	for _, p := range payments {
		total += p.Amount
	}
	return total
}

func positive(net map[UserID]Money) Money {
	var total Money
	for _, n := range net {
		total += max(n, 0)
	}
	return total
}

// bruteMinimum tries every line-up of the people with a nonzero net:
// payments = k − (times the running sum returns to zero).
func bruteMinimum(net map[UserID]Money) int {
	var users []UserID
	for _, u := range sortedUsers(net) {
		if net[u] != 0 {
			users = append(users, u)
		}
	}
	best := len(users)
	var walk func(used int, running Money, closes int)
	walk = func(used int, running Money, closes int) {
		if used == 1<<len(users)-1 {
			best = min(best, len(users)-closes)
			return
		}
		for i, u := range users {
			if used&(1<<i) == 0 {
				next := running + net[u]
				c := closes
				if next == 0 {
					c++
				}
				walk(used|1<<i, next, c)
			}
		}
	}
	walk(0, 0, 0)
	return best
}

func TestFewestPaymentsBeatsGreedy(t *testing.T) {
	net := map[UserID]Money{"A": -8, "B": -7, "C": -5, "X": 12, "Y": 8}
	greedy, fewest := Greedy{}.Simplify(net), FewestPayments{}.Simplify(net)
	if len(greedy) != 4 || len(fewest) != 3 || !settles(net, fewest) {
		t.Fatalf("greedy %v, fewest %v", greedy, fewest)
	}
	t.Logf("fewest: %v", fewest)
}

func TestTripSimplifiesTheSameEitherWay(t *testing.T) {
	net := map[UserID]Money{"Alice": 200, "Bob": -100, "Carol": -100}
	if g, f := (Greedy{}).Simplify(net), (FewestPayments{}).Simplify(net); len(g) != 2 || len(f) != 2 {
		t.Fatalf("greedy %v, fewest %v", g, f)
	}
}

func TestSimplifiersOnRandomGroups(t *testing.T) {
	r := rand.New(rand.NewSource(1))
	for round := 0; round < 400; round++ {
		k := 2 + r.Intn(6)
		net := make(map[UserID]Money)
		var total Money
		for i := 0; i < k-1; i++ {
			n := Money(r.Intn(11) - 5) // small values make zero-sum groups common
			net[UserID(fmt.Sprint("u", i))] = n
			total += n
		}
		net[UserID(fmt.Sprint("u", k-1))] = -total

		greedy, fewest := Greedy{}.Simplify(net), FewestPayments{}.Simplify(net)
		if !settles(net, greedy) || !settles(net, fewest) {
			t.Fatalf("does not settle %v: %v / %v", net, greedy, fewest)
		}
		if len(fewest) != bruteMinimum(net) || len(fewest) > len(greedy) {
			t.Fatalf("%v: fewest %d, brute %d, greedy %d", net, len(fewest), bruteMinimum(net), len(greedy))
		}
		// Nobody both pays and receives, so the money moved is the least possible.
		if moved(greedy) != positive(net) || moved(fewest) != positive(net) {
			t.Fatalf("moved more money than needed: %v", net)
		}
	}
}

func TestFewestFallsBackForLargeGroups(t *testing.T) {
	net := make(map[UserID]Money)
	for i := 0; i <= MaxExact; i++ {
		net[UserID(fmt.Sprintf("u%02d", i))] = 1
	}
	net["z"] = -Money(MaxExact + 1)
	if got := (FewestPayments{}).Simplify(net); len(got) != MaxExact+1 || !settles(net, got) {
		t.Fatalf("fallback: %v", got)
	}
}

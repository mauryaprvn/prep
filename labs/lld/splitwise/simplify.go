package splitwise

import (
	"math/bits"
	"slices"
)

// A Simplifier turns net amounts (which sum to zero) into payments that settle everyone.
type Simplifier interface {
	Simplify(net map[UserID]Money) []Debt
}

// Greedy pairs debtors with creditors in user-ID order: at most k−1 payments
// for k people with a nonzero net. Fast for any group size.
type Greedy struct{}

func (Greedy) Simplify(net map[UserID]Money) []Debt { return matchDebts(net) }

// FewestPayments finds the minimum number of payments. Its cost doubles with
// each person, so above MaxExact people with a nonzero net it falls back to Greedy.
type FewestPayments struct{}

const MaxExact = 20

func (FewestPayments) Simplify(net map[UserID]Money) []Debt {
	var users []UserID
	for _, u := range sortedUsers(net) {
		if net[u] != 0 {
			users = append(users, u)
		}
	}
	k := len(users)
	if k > MaxExact {
		return matchDebts(net)
	}
	full := 1<<k - 1

	// sum[mask] = total net of the people in mask.
	sum := make([]Money, full+1)
	for mask := 1; mask <= full; mask++ {
		lowest := bits.TrailingZeros(uint(mask))
		sum[mask] = sum[mask&(mask-1)] + net[users[lowest]]
	}

	// groups[mask] = most zero-sum groups the people in mask can be cut into.
	// Line the people up in some order; a group closes each time the running
	// sum returns to zero. Try every person as the last one in line.
	groups := make([]int, full+1)
	for mask := 1; mask <= full; mask++ {
		for i := 0; i < k; i++ {
			if mask&(1<<i) != 0 {
				groups[mask] = max(groups[mask], groups[mask&^(1<<i)])
			}
		}
		if sum[mask] == 0 {
			groups[mask]++
		}
	}

	// Walk back from everyone to recover a line-up that reaches that count.
	var order []UserID
	for mask := full; mask != 0; {
		closes := 0
		if sum[mask] == 0 {
			closes = 1
		}
		for i := 0; i < k; i++ {
			rest := mask &^ (1 << i)
			if mask&(1<<i) != 0 && groups[rest]+closes == groups[mask] {
				order = append(order, users[i]) // users[i] is last in line for mask
				mask = rest
				break
			}
		}
	}
	slices.Reverse(order)

	// Cut the line where the running sum hits zero and settle each group on its own.
	var debts []Debt
	group := make(map[UserID]Money)
	var running Money
	for _, u := range order {
		group[u] = net[u]
		running += net[u]
		if running == 0 {
			debts = append(debts, matchDebts(group)...)
			group = make(map[UserID]Money)
		}
	}
	return debts
}

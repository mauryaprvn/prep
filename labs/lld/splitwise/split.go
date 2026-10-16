package splitwise

import "sort"

// Splitter turns an expense total into what each person owes.
type Splitter interface {
	Split(total Money) ([]Share, error)
}

type EqualSplit struct{ Users []UserID }
type ExactSplit struct{ Amounts map[UserID]Money }
type PercentSplit struct{ Percents map[UserID]int64 } // basis points: 3333 = 33.33%
type WeightSplit struct{ Weights map[UserID]int64 }   // "2 shares, 1 share, 1 share"

func (s EqualSplit) Split(total Money) ([]Share, error) {
	weights := make(map[UserID]int64, len(s.Users))
	for _, u := range s.Users {
		weights[u] = 1
	}
	if len(weights) != len(s.Users) {
		return nil, ErrInvalid // a user listed twice
	}
	return splitByWeight(total, weights)
}

func (s ExactSplit) Split(total Money) ([]Share, error) {
	var shares []Share
	for _, u := range sortedUsers(s.Amounts) {
		if s.Amounts[u] < 0 || s.Amounts[u] > total {
			return nil, ErrInvalid
		}
		shares = append(shares, Share{u, s.Amounts[u]})
	}
	if sum(shares) != total {
		return nil, ErrInvalid
	}
	return shares, nil
}

func (s PercentSplit) Split(total Money) ([]Share, error) {
	var points int64
	for _, p := range s.Percents {
		points += p
	}
	if points != 10_000 {
		return nil, ErrInvalid
	}
	return splitByWeight(total, s.Percents)
}

func (s WeightSplit) Split(total Money) ([]Share, error) {
	return splitByWeight(total, s.Weights)
}

const maxWeight = 1_000_000 // with MaxTotal, total*weight stays below 1e18

// splitByWeight gives each user total*weight/sum, rounded down, then hands the
// leftover paise out one at a time, largest remainder first (ties: smaller user ID).
func splitByWeight(total Money, weights map[UserID]int64) ([]Share, error) {
	var weightSum int64
	for _, w := range weights {
		if w < 0 || w > maxWeight {
			return nil, ErrInvalid
		}
		weightSum += w
	}
	if total <= 0 || total > MaxTotal || weightSum == 0 {
		return nil, ErrInvalid
	}

	users := sortedUsers(weights)
	shares := make([]Share, len(users))
	remainders := make([]int64, len(users))
	for i, u := range users {
		exact := int64(total) * weights[u]
		shares[i] = Share{u, Money(exact / weightSum)}
		remainders[i] = exact % weightSum
	}

	order := make([]int, len(users)) // indexes, largest remainder first
	for i := range order {
		order[i] = i
	}
	sort.SliceStable(order, func(a, b int) bool { return remainders[order[a]] > remainders[order[b]] })

	leftover := total - sum(shares) // always fewer than len(users) paise
	for i := 0; Money(i) < leftover; i++ {
		shares[order[i]].Amount++
	}
	return shares, nil
}

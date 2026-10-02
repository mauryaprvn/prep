package splitwise

// netPositions returns paid − owed for each person.
// Positive: should get money back. Negative: owes money. The values sum to zero.
func netPositions(paid, owed []Share) map[UserID]Money {
	net := make(map[UserID]Money)
	for _, s := range paid {
		net[s.User] += s.Amount
	}
	for _, s := range owed {
		net[s.User] -= s.Amount
	}
	return net
}

// matchDebts turns net positions that sum to zero into debts.
// It pairs debtors with creditors in user-ID order. Each step settles at least
// one person, so k people with a nonzero position need at most k−1 debts.
func matchDebts(net map[UserID]Money) []Debt {
	var debtors, creditors []Share // amounts still to pay / still to receive
	for _, u := range sortedUsers(net) {
		if net[u] < 0 {
			debtors = append(debtors, Share{u, -net[u]})
		}
		if net[u] > 0 {
			creditors = append(creditors, Share{u, net[u]})
		}
	}

	var debts []Debt
	i, j := 0, 0
	for i < len(debtors) && j < len(creditors) {
		amount := min(debtors[i].Amount, creditors[j].Amount)
		debts = append(debts, Debt{From: debtors[i].User, To: creditors[j].User, Amount: amount})
		debtors[i].Amount -= amount
		creditors[j].Amount -= amount
		if debtors[i].Amount == 0 {
			i++
		}
		if creditors[j].Amount == 0 {
			j++
		}
	}
	return debts
}

package moviebooking

import "time"

// TierPricing gives each seat the base price of its tier, plus an extra
// amount for a show that starts on a Saturday or a Sunday.
type TierPricing struct {
	Base    map[Tier]Money
	Weekend Money
}

func (p TierPricing) Price(show ShowInfo, seat Seat) Money {
	price := p.Base[seat.Tier]
	if d := show.Start.Weekday(); d == time.Saturday || d == time.Sunday {
		price += p.Weekend
	}
	return price
}

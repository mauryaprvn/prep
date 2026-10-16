package library

import "time"

// PerDayFine charges Rate for each started day after the due date, up to Cap for one loan.
type PerDayFine struct {
	Rate Money
	Cap  Money
}

func (p PerDayFine) Fine(l Loan, returned time.Time) Money {
	late := returned.Sub(l.Due)
	if late <= 0 {
		return 0
	}
	const day = 24 * time.Hour
	days := Money((late + day - 1) / day)
	return min(days*p.Rate, p.Cap)
}

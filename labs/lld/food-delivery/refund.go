package fooddelivery

// StandardRefund gives everything back when the restaurant or the platform
// fails the order. A customer who cancels after the kitchen starts gets only
// the delivery fee back.
type StandardRefund struct{}

func (StandardRefund) Refund(st OrderState, by Party, b Bill) Money {
	switch {
	case st == Pending:
		return 0 // the charge did not succeed, so no money came in
	case by != ByCustomer:
		return b.Total // the restaurant or the platform failed the order
	case st == Placed:
		return b.Total // the kitchen has not started
	default:
		return b.DeliveryFee // Preparing or Ready: the food is cooked; the trip did not happen
	}
}

package splitwise

// Notifier tells members about a change. It runs after the group lock is released.
type Notifier interface {
	Notify(groupID, what, id string)
}

type ExpenseService struct {
	groups   GroupStore
	notifier Notifier
}

func NewExpenseService(groups GroupStore, notifier Notifier) *ExpenseService {
	return &ExpenseService{groups: groups, notifier: notifier}
}

type AddExpenseRequest struct {
	GroupID     string
	ExpenseID   string // made by the client; a retry sends the same ID
	Description string
	Total       Money
	Paid        []Share
	Split       Splitter
}

func (s *ExpenseService) AddExpense(req AddExpenseRequest) error {
	group, err := s.groups.Get(req.GroupID)
	if err != nil {
		return err
	}
	owed, err := req.Split.Split(req.Total)
	if err != nil {
		return err
	}
	added, err := group.AddExpense(Expense{ID: req.ExpenseID, Description: req.Description,
		Total: req.Total, Paid: req.Paid, Owed: owed})
	if err != nil {
		return err
	}
	if added { // a retry does not notify twice
		s.notifier.Notify(group.ID, "expense added", req.ExpenseID)
	}
	return nil
}

func (s *ExpenseService) RecordPayment(groupID string, p Payment) error {
	group, err := s.groups.Get(groupID)
	if err != nil {
		return err
	}
	added, err := group.RecordPayment(p)
	if err != nil {
		return err
	}
	if added {
		s.notifier.Notify(group.ID, "payment recorded", p.ID)
	}
	return nil
}

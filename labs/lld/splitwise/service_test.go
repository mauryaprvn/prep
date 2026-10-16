package splitwise

import (
	"fmt"
	"reflect"
	"sync"
	"testing"
)

const rupee Money = 100 // paise

type recorder struct {
	mu     sync.Mutex
	events []string
}

func (r *recorder) Notify(groupID, what, id string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.events = append(r.events, what+" "+id)
}

func setup() (*Group, *ExpenseService, *recorder) {
	trip := NewGroup("trip", "Alice", "Bob", "Carol")
	events := &recorder{}
	return trip, NewExpenseService(NewMemoryStore(trip), events), events
}

var everyone = []UserID{"Alice", "Bob", "Carol"}

func dinner() AddExpenseRequest {
	return AddExpenseRequest{GroupID: "trip", ExpenseID: "dinner", Total: 900 * rupee,
		Paid: []Share{{"Alice", 900 * rupee}}, Split: EqualSplit{everyone}}
}

func groceries() AddExpenseRequest {
	return AddExpenseRequest{GroupID: "trip", ExpenseID: "groceries", Total: 600 * rupee,
		Paid: []Share{{"Bob", 400 * rupee}, {"Carol", 200 * rupee}}, Split: EqualSplit{everyone}}
}

func taxi() AddExpenseRequest {
	return AddExpenseRequest{GroupID: "trip", ExpenseID: "taxi", Total: 300 * rupee,
		Paid: []Share{{"Carol", 300 * rupee}}, Split: EqualSplit{everyone}}
}

func mustDebts(t *testing.T, g *Group, want ...Debt) {
	t.Helper()
	got, _ := g.Balances()
	if len(got) == 0 && len(want) == 0 {
		return
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("debts\n got %v\nwant %v", got, want)
	}
	if rebuilt := g.Rebuild(); !reflect.DeepEqual(rebuilt, want) {
		t.Fatalf("rebuild differs from live balances: %v", rebuilt)
	}
}

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

// The running example from the note, one step at a time.
func TestTripStory(t *testing.T) {
	trip, service, events := setup()

	must(t, service.AddExpense(dinner()))
	mustDebts(t, trip, Debt{"Bob", "Alice", 300 * rupee}, Debt{"Carol", "Alice", 300 * rupee})

	must(t, service.AddExpense(groceries()))
	if got := trip.expenses["groceries"].Debts; !reflect.DeepEqual(got, []Debt{{"Alice", "Bob", 200 * rupee}}) {
		t.Fatalf("groceries debts: %v", got)
	}
	mustDebts(t, trip, Debt{"Bob", "Alice", 100 * rupee}, Debt{"Carol", "Alice", 300 * rupee})

	must(t, service.RecordPayment("trip", Payment{ID: "p1", From: "Bob", To: "Alice", Amount: 100 * rupee}))
	mustDebts(t, trip, Debt{"Carol", "Alice", 300 * rupee})

	must(t, service.AddExpense(taxi()))
	mustDebts(t, trip, Debt{"Bob", "Carol", 100 * rupee}, Debt{"Carol", "Alice", 200 * rupee})

	_, net := trip.Balances()
	if net["Alice"] != 200*rupee || net["Bob"] != -100*rupee || net["Carol"] != -100*rupee {
		t.Fatalf("net: %v", net)
	}
	if got := trip.SuggestPayments(Greedy{}); !reflect.DeepEqual(got, []Debt{{"Bob", "Alice", 100 * rupee}, {"Carol", "Alice", 100 * rupee}}) {
		t.Fatalf("suggestions: %v", got)
	}
	mustDebts(t, trip, Debt{"Bob", "Carol", 100 * rupee}, Debt{"Carol", "Alice", 200 * rupee}) // suggesting wrote nothing

	// Groceries were entered by mistake. Bob's payment stays.
	must(t, trip.DeleteExpense("groceries"))
	mustDebts(t, trip, Debt{"Bob", "Alice", 200 * rupee}, Debt{"Bob", "Carol", 100 * rupee}, Debt{"Carol", "Alice", 200 * rupee})

	if len(events.events) != 4 {
		t.Fatalf("events: %v", events.events)
	}
}

// Following both suggestions leaves a zero-net cycle and nothing more to pay.
func TestFollowingSuggestionsSettlesGroup(t *testing.T) {
	g, s, _ := setup()
	for _, r := range []AddExpenseRequest{dinner(), groceries()} {
		must(t, s.AddExpense(r))
	}
	must(t, s.RecordPayment("trip", Payment{ID: "p1", From: "Bob", To: "Alice", Amount: 100 * rupee}))
	must(t, s.AddExpense(taxi()))
	for i, p := range g.SuggestPayments(Greedy{}) {
		must(t, s.RecordPayment("trip", Payment{ID: fmt.Sprint("s", i), From: p.From, To: p.To, Amount: p.Amount}))
	}
	mustDebts(t, g, Debt{"Alice", "Bob", 100 * rupee}, Debt{"Bob", "Carol", 100 * rupee}, Debt{"Carol", "Alice", 100 * rupee})
	if len(g.SuggestPayments(Greedy{})) != 0 {
		t.Fatal("a zero-net cycle needs no payments")
	}
}

func TestEditIsOneStep(t *testing.T) {
	trip, service, _ := setup()
	must(t, service.AddExpense(dinner()))
	fixed := Expense{ID: "dinner-v2", Total: 600 * rupee, Paid: []Share{{"Alice", 600 * rupee}},
		Owed: []Share{{"Alice", 200 * rupee}, {"Bob", 200 * rupee}, {"Carol", 200 * rupee}}}
	if _, err := trip.EditExpense("dinner", fixed); err != nil {
		t.Fatal(err)
	}
	mustDebts(t, trip, Debt{"Bob", "Alice", 200 * rupee}, Debt{"Carol", "Alice", 200 * rupee})

	bad := fixed
	bad.ID, bad.Owed = "dinner-v3", []Share{{"Alice", 600 * rupee}, {"Dan", 0}}
	if _, err := trip.EditExpense("dinner-v2", bad); err != ErrNotMember {
		t.Fatalf("want ErrNotMember, got %v", err)
	}
	mustDebts(t, trip, Debt{"Bob", "Alice", 200 * rupee}, Debt{"Carol", "Alice", 200 * rupee}) // unchanged
}

func TestRetryAppliesOnce(t *testing.T) {
	trip, service, events := setup()
	must(t, service.AddExpense(dinner()))
	must(t, service.AddExpense(dinner()))
	mustDebts(t, trip, Debt{"Bob", "Alice", 300 * rupee}, Debt{"Carol", "Alice", 300 * rupee})
	if len(events.events) != 1 {
		t.Fatalf("notified %d times", len(events.events))
	}
}

func TestBadExpenseChangesNothing(t *testing.T) {
	trip, service, _ := setup()
	req := dinner()
	req.Paid = []Share{{"Alice", 800 * rupee}} // paid total does not match the expense
	if err := service.AddExpense(req); err != ErrInvalid {
		t.Fatalf("want ErrInvalid, got %v", err)
	}
	mustDebts(t, trip)
}

func TestSplits(t *testing.T) {
	cases := []struct {
		name  string
		split Splitter
		total Money
		want  []Money // Alice, Bob, Carol
	}{
		{"equal ₹10", EqualSplit{everyone}, 1000, []Money{334, 333, 333}},
		{"exact", ExactSplit{map[UserID]Money{"Alice": 500, "Bob": 300, "Carol": 200}}, 1000, []Money{500, 300, 200}},
		{"percent", PercentSplit{map[UserID]int64{"Alice": 5000, "Bob": 3000, "Carol": 2000}}, 1000, []Money{500, 300, 200}},
		{"thirds", PercentSplit{map[UserID]int64{"Alice": 3334, "Bob": 3333, "Carol": 3333}}, 1000, []Money{334, 333, 333}},
		{"weights 2:1:1", WeightSplit{map[UserID]int64{"Alice": 2, "Bob": 1, "Carol": 1}}, 1001, []Money{501, 250, 250}},
	}
	for _, c := range cases {
		shares, err := c.split.Split(c.total)
		if err != nil {
			t.Fatalf("%s: %v", c.name, err)
		}
		for i, s := range shares {
			if s.User != everyone[i] || s.Amount != c.want[i] {
				t.Fatalf("%s: %v", c.name, shares)
			}
		}
	}
	if _, err := (PercentSplit{map[UserID]int64{"Alice": 5000, "Bob": 4999}}).Split(1000); err != ErrInvalid {
		t.Fatal("99.99% must be rejected")
	}
	if _, err := (ExactSplit{map[UserID]Money{"Alice": 600, "Bob": 500}}).Split(1000); err != ErrInvalid {
		t.Fatal("exact amounts above the total must be rejected")
	}
}

func TestOverpaymentFlipsDirection(t *testing.T) {
	b := NewBalances()
	b.Add(Debt{"Bob", "Alice", 300})
	b.Add(Debt{"Alice", "Bob", 500}) // e.g. Bob pays Alice 500
	if got := b.Debts(); !reflect.DeepEqual(got, []Debt{{"Alice", "Bob", 200}}) {
		t.Fatalf("got %v", got)
	}
}

// Greedy matching settles everyone but is not always the fewest payments.
func TestGreedyIsNotMinimal(t *testing.T) {
	net := map[UserID]Money{"A": -8, "B": -7, "C": -5, "X": 12, "Y": 8}
	got := matchDebts(net)
	want := []Debt{{"A", "X", 8}, {"B", "X", 4}, {"B", "Y", 3}, {"C", "Y", 5}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v", got)
	}
}

func TestConcurrentAdds(t *testing.T) {
	trip, service, _ := setup()
	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			req := taxi()
			req.ExpenseID = fmt.Sprintf("taxi-%d", i)
			if err := service.AddExpense(req); err != nil {
				t.Error(err)
			}
		}(i)
	}
	wg.Wait()
	mustDebts(t, trip, Debt{"Alice", "Carol", 50 * 100 * rupee}, Debt{"Bob", "Carol", 50 * 100 * rupee})
}

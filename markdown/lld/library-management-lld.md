# Library Management System LLD

## 1. Interview Positioning

- Copies: a copy comes back through the book drop. Whose loan closes?
- Limit: a kiosk and the desk lend a member a fifth and sixth loan at once. What stops it?
- Handoff: a member waits for a book. Where does the next returned copy go?
- Race: a hold and a return of the same book arrive at once. Can a member wait while a copy sits on the shelf?
- Locks: a borrow changes a copy and a member. In which order do the locks go?
- Fines: when is a late fine computed, and from what?
- Pickup: a member does not collect a held copy. Who moves it, and when?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a library management system. Members search the catalog by title, author or subject. They borrow copies of books and return them. A member can have at most 5 loans of 14 days each, and can renew a loan when nobody waits for the book. When every copy of a book is out, a member can place a hold. The next copy that comes back goes to the first member in the hold queue. A late return costs a fine for each day. The library adds books and copies.

The design is the core of one library branch: catalog search, loans, returns, renewals, holds and fines. Member sign-up and card payments are out of scope; a fine payment arrives as an amount. Several branches and e-books are extensions.

![The components of the library system](assets/library-management-lld/00-components.svg)

One book is the running example. The library has two copies of *Designing Data-Intensive Applications* (DDIA), with the barcodes `ddia-1` and `ddia-2`. Alice, Bob and Carol use them in October 2026:

![DDIA in October 2026: two copies, three members](assets/library-management-lld/01-running-example.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Search` | Find the books that match every word of a query, with the copy counts at that moment. | No |
| `Borrow` | Lend a scanned copy to a member for 14 days. | Yes |
| `Return` | Close the loan, add a fine if late, and tell the desk which shelf the copy goes to. | Yes |
| `Renew` | Add 14 days to a loan when nobody waits for the book. | Yes |
| `PlaceHold` | Put a member in the hold queue of a book whose copies are all out. | Yes |
| `CancelHold` | Take a member out of the queue, or give up a copy on the hold shelf. | Yes |
| `Loans` | List the loans of a member, earliest due date first. | No |
| `PayFine` | Take a payment and return what the member still owes. | Yes |
| `ReportLost` | Close the loan of a lost copy and charge its price. | Yes |
| `AddBook` / `AddCopy` / `AddMember` | Add a book, a copy or a member. A new copy goes to the first member who waits. | Yes |
| `ExpireHolds` | Once a day, move each hold-shelf copy whose pickup deadline passed, and print the pull list. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Book | One title in one edition, found by its ISBN. It owns its copies and its hold queue. |
| Copy | One physical item of a book, found by its barcode. |
| Loan | One copy lent to one member, with a due date and a count of renewals. |
| Hold | The request of a member for the next copy of a book that comes back. |
| Hold queue | The members who wait for a book, first in line first. |
| Hold shelf | The shelf behind the desk. A copy waits there for one member until the pickup deadline. |
| Open shelf | The shelves from which any member can take a copy to the desk. |
| Pickup deadline | `PickupBy`: 3 days after a copy reaches the hold shelf. |
| Handoff | The step that gives a copy to the first member in the hold queue, or puts it on the open shelf when nobody waits. |
| Good standing | The member owes less than ₹100 and has no overdue loan. |
| Fine | ₹10 for each started day after the due date, at most ₹200 for one loan. |
| Sweep | The daily `ExpireHolds` run. It moves the hold-shelf copies whose pickup deadline passed. |
| Pull list | The list of copies that the sweep moved. The staff move them on the shelves. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Does a return name a book or an item? | An item, by its barcode. So each copy has its own record. Layer 1. |
| How many loans can a member have? | 5 loans of 14 days. The limit lives on `Member`. Layer 2. |
| Is a hold for a book or for one copy? | For a book. Any copy that comes back can serve it, so the queue lives on `Book`. Layers 3 and 4. |
| Can a member place a hold while a copy is on the open shelf? | No. They get `ErrAvailable` and take the copy. Layer 4. |
| What stops a borrow? | Fines of ₹100 or more, an overdue loan, or 5 loans. `Member` checks all three in one lock hold. Layer 5. |
| How is the fine calculated? | ₹10 for each started day after the due date, at most ₹200 for one loan. Layer 6. |
| What if the member does not collect a held copy in 3 days? | The daily sweep gives it to the next member, or puts it on the open shelf, and prints a pull list. Layer 7. |
| Can a member renew? | Up to 2 times, only when nobody waits and the member is in good standing. |
| What if a member loses a copy? | They pay the price of the book. The copy becomes `Lost`, and the loan closes. |
| Does search show live copy counts? | Yes. The index holds catalog data only; `Library` reads the counts from each book. |

**Assumptions:** one process holds one branch in memory; money is in integer paise; the desk scans the barcode of a copy to lend or return it; a member collects a hold at the desk; a busy branch sees tens of calls each second.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Borrow a copy | Alice borrows `ddia-1` on 1 Oct. | A loan due on 15 Oct. `ddia-1` is `OnLoan`. |
| Return the right copy | Carol returns `ddia-2` on 17 Oct while Alice has `ddia-1`. | Carol's loan closes; Alice's stays open. |
| Limit the loans | Alice has 4 loans. A kiosk and the desk each lend her a copy at the same moment. | One borrow succeeds. The other gets `ErrLimit`. |
| Hand a returned copy to the queue | Carol returns `ddia-2` while Bob waits. | The receipt says "hold shelf for Bob until 20 Oct". Dev cannot borrow `ddia-2`. |
| Refuse a hold when a copy is free | Dev asks for a hold while `ddia-1` is on the open shelf. | `ErrAvailable`. Dev takes `ddia-1` to the desk. |
| No deadlock | Many members borrow and return at once from every terminal. | Every call finishes. |
| Fine a late return | Carol returns `ddia-2` on 17 Oct. It was due on 15 Oct. | A fine of ₹20 on Carol. |
| Expire a hold that nobody collects | Bob does not come by 20 Oct, and Dev waits behind him. | The 20 Oct sweep gives `ddia-2` to Dev until 23 Oct and puts it on the pull list. |
| Refuse a renewal when a member waits | Carol asks to renew on 14 Oct, and Bob waits. | `ErrHoldsWaiting`. Carol's due date stays 15 Oct. |
| Search the catalog | Bob searches "data intensive" on 3 Oct. | DDIA, 2 copies, 0 on the open shelf. |
| Charge for a lost copy | Carol reports `ddia-2` lost. | Carol owes the price, ₹1,500. `ddia-2` is `Lost`. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: A Record for Each Copy

**Requirement:** Alice and Carol each have a copy of DDIA. On 17 Oct a copy comes back through the book drop. Carol's loan closes with a fine, and Alice's loan stays open until 29 Oct.

**First attempt: a count of free copies on the book.**

```text
Book DDIA      total 2, free 0
Alice          loans [DDIA, due 29 Oct]
Carol          loans [DDIA, due 15 Oct]
17 Oct         book drop scans a DDIA copy: free = 1
               whose loan closes? the label says ddia-2
```

**Fails because:** no record says who has `ddia-2`, so the system cannot close the right loan or fine the right member. That breaks Return the right copy.

**Invariant (safety):** a copy is in exactly one state, and an `OnLoan` copy matches exactly one open loan of its holder.

**Smallest change:** the entity `Copy` with a barcode, a state and a holder, owned by `Book`, and the entity `Loan`, owned by `Member`:

```go
// CopyState is the lifecycle of one copy.
type CopyState uint8
const (
	Available   CopyState = iota // on the open shelf
	OnLoan                       // a member has it until Loan.Due
	OnHoldShelf                  // kept for one member until PickupBy
	Lost                         // the borrower reported it lost and paid its price
)

// Copy is one physical copy. Book guards it.
type Copy struct {
	Barcode  Barcode
	State    CopyState
	holder   *Member   // the borrower when OnLoan; the member it is kept for when OnHoldShelf
	pickupBy time.Time // OnHoldShelf only
}
```

The book keeps catalog data and the hold queue; a copy keeps its place. A loan names a copy, so the due date and the fine belong to the item that the member has. A hold names a book, so any copy can serve it.

> [!IMPORTANT]
> **P1. Keep state on the thing that the event names.** Holds when events name items one by one, such as a barcode at a scanner.

## 7. Layer 2: The Loan Limit

**Requirement:** Alice has 4 loans. At the same moment, a kiosk lends her book A and the desk lends her book B. One borrow succeeds, and the other gets `ErrLimit`.

**First attempt: check the limit under the member lock, then lend under the book lock.**

```text
kiosk   lock alice: 4 < 5, OK; unlock
desk    lock alice: 4 < 5, OK; unlock
kiosk   lock book A: lend a-1; lock alice: add loan   5 loans
desk    lock book B: lend b-1; lock alice: add loan   6 loans
```

**Fails because:** the check and the write are in two lock holds, so both terminals pass the check. That breaks Limit the loans.

**Invariant (safety):** a member never has more than 5 loans, from any number of terminals, and never borrows while not in good standing.

**Smallest change:** the aggregate `Member` with one lock over its loans and fines. `addLoan` checks the standing and the limit and adds the loan in one lock hold:

```go
// addLoan records l if the member may borrow.
func (m *Member) addLoan(l Loan, now time.Time) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if err := m.standing(now); err != nil { // owes under ₹100, no overdue loan
		return err
	}
	if len(m.loans) >= MaxLoans {
		return ErrLimit
	}
	m.loans[l.Copy] = &l
	return nil
}
```

The copy changes state only after `addLoan` succeeds, so a borrow holds the member lock while the copy changes. A borrow then holds two locks; Layer 5 sets their order.

> [!IMPORTANT]
> **P2. One lock per aggregate: check everything, then apply.** Holds when one rule reads several parts of one aggregate, and the aggregate gets few writes per second.

## 8. Layer 3: Hand a Returned Copy to the Queue

**Requirement:** Bob placed a hold on 3 Oct. Carol returns `ddia-2` on 17 Oct. The copy goes to the hold shelf for Bob, and Dev, who is in the library at that moment, cannot borrow it.

**First attempt: put the returned copy on the open shelf, then notify the queue.**

```text
10:00   Carol returns ddia-2: open shelf; notify Bob
10:05   Dev finds ddia-2 on the open shelf and borrows it
18:00   Bob arrives: no copy; he waited 14 days
```

**Fails because:** the queue order holds only if the copy goes to the hold shelf before any member can see it. That breaks Hand a returned copy to the queue.

**Invariant (safety):** a copy that comes back goes to the first member in the queue before any other member can borrow it.

**Smallest change:** `Book.Return` closes the loan and calls `handOff` in the same lock hold. `handOff` is the only code that makes a copy `Available`:

![Carol returns late, then Bob collects the copy](assets/library-management-lld/03-return-and-collect.svg)

```go
func (b *Book) Return(code Barcode, fines FinePolicy, now time.Time) (Receipt, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	if c == nil {
		return Receipt{}, ErrNoCopy
	}
	if c.State != OnLoan { // a second scan adds no second fine
		return Receipt{}, ErrNotOnLoan
	}
	loan, fine := c.holder.closeLoan(code, fines, now) // Layer 6
	return Receipt{Loan: loan, Fine: fine, Next: b.handOff(c, now)}, nil
}

// handOff gives the copy to the first member in the queue, or puts it on the
// open shelf when nobody waits. The caller holds b.mu.
func (b *Book) handOff(c *Copy, now time.Time) Shelving {
	if len(b.queue) == 0 {
		c.State, c.holder, c.pickupBy = Available, nil, time.Time{}
		return Shelving{Copy: c.Barcode}
	}
	m := b.queue[0]
	b.queue = b.queue[1:]
	c.State, c.holder, c.pickupBy = OnHoldShelf, m, now.Add(PickupWindow)
	return Shelving{Copy: c.Barcode, HeldFor: m.ID, PickupBy: c.pickupBy}
}
```

`Library.Return` sends the notice to Bob after the book lock is released (step 6), so a slow email provider never holds the book lock. The receipt tells the desk to put the copy in Bob's slot whether or not the notice arrives. `AddCopy` and `CancelHold` also end in `handOff`.

### Your turn

Bob and then Dev wait for DDIA. The library adds `ddia-3`. Where does it go?

<details><summary>Answer</summary>To the hold shelf for Bob, until 3 days later. AddCopy calls handOff, which takes the first member in the queue. Dev stays first in the queue for the next copy.</details>

> [!IMPORTANT]
> **P3. Hand a freed resource to the next waiter in the same step that frees it.** Holds when waiters have a queue order, and others can see the resource as soon as it is free.

## 9. Layer 4: A Hold and a Return at Once

**Requirement:** on 3 Oct, Bob places a hold on the website at the moment that Carol drops `ddia-2` in the book drop. Bob never waits in the queue while a copy sits on the open shelf.

**First attempt: the queue and the copies under two separate locks.**

```text
t1   PlaceHold(bob)   no copy on the open shelf: will add Bob
t2   Return(ddia-2)   the queue is empty: ddia-2 to the open shelf
t3   PlaceHold(bob)   queue = [Bob]
```

**Fails because:** Bob waits while `ddia-2` sits on the open shelf, and nothing hands it to him until Alice returns on 29 Oct. Each call reads the state that the other call writes. That breaks Refuse a hold when a copy is free.

**Invariant (safety):** while the hold queue of a book is not empty, no copy of that book is `Available`.

**Smallest change:** the queue lives on `Book`, under the same lock as the copies. `PlaceHold` refuses when a copy is `Available`, so the queue only grows while every copy is out:

```go
func (b *Book) PlaceHold(m *Member) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	for _, c := range b.copies {
		if c.State == Available { // the return came first
			return 0, ErrAvailable
		}
		if c.holder == m {
			return 0, ErrHasCopy
		}
	}
	if i := slices.Index(b.queue, m); i >= 0 {
		return i + 1, nil // a retry keeps its place
	}
	b.queue = append(b.queue, m) // the hold came first: Return will hand it the copy
	return len(b.queue), nil
}
```

If the hold takes the lock first, Bob joins the queue and the return hands him `ddia-2`. If the return takes it first, `ddia-2` goes to the open shelf and Bob gets `ErrAvailable`. `Renew` reads the same queue under the same lock, and returns `ErrHoldsWaiting` when it is not empty.

> [!IMPORTANT]
> **P4. Put a queue and the resource that it waits for under one lock.** Holds when one call writes the queue after it reads the resource, and another call does the reverse.

## 10. Layer 5: The Lock Order

**Requirement:** many members borrow and return at once, from desks, kiosks, the book drop and the website. Every call finishes.

**First attempt: `Borrow` locks the member first, `Return` locks the book first.**

```text
G1   Borrow(alice, ddia-1)   lock alice   then wants book DDIA
G2   Return(ddia-2)          lock DDIA    holder is alice: wants alice
G1   waits for DDIA; G2 waits for alice
```

**Fails because:** two goroutines take the same two locks in opposite orders, and both wait for ever. That breaks No deadlock. `Return` starts from a barcode and must read the copy to find the borrower, so it cannot lock the member first.

**Invariant (safety):** a call takes at most one book lock, and the member lock is the last lock it takes. No notice runs under a lock.

**Smallest change:** `Book` methods take the book lock and call `Member` methods, which take only their own lock and call nothing. `Lend` holds the book lock and calls `addLoan` from Layer 2:

```go
func (b *Book) Lend(code Barcode, m *Member, now time.Time) (Loan, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	c := b.find(code)
	switch {
	case c == nil:
		return Loan{}, ErrNoCopy
	case c.State == OnLoan && c.holder == m:
		return m.loan(code), nil // the desk scanned the same borrow two times
	case c.State == OnHoldShelf && c.holder != m:
		return Loan{}, ErrReserved
	case c.State == OnLoan || c.State == Lost:
		return Loan{}, ErrNotAvailable
	}
	l := Loan{Copy: code, Book: b.Info.ISBN, Member: m.ID, Borrowed: now, Due: now.Add(LoanPeriod)}
	if err := m.addLoan(l, now); err != nil { // Book, then Member
		return Loan{}, err // the copy stays where it was
	}
	c.State, c.holder, c.pickupBy = OnLoan, m, time.Time{}
	return l, nil
}
```

> [!IMPORTANT]
> The member lock is a leaf lock. A goroutine that holds it never takes another lock, and the call graph enforces it.

> [!IMPORTANT]
> **P5. Take locks in one fixed order, and make the inner lock a leaf.** Holds when every call can find the outer object first, and the inner object calls nothing back.

## 11. Layer 6: Late Fines

**Requirement:** Carol returns `ddia-2` on 17 Oct. It was due on 15 Oct. She owes ₹20, once.

**First attempt: a nightly job that adds ₹10 for each overdue loan.**

```text
15 Oct 23:00   job: ddia-2 not due yet            fine 0
16 Oct 23:00   job: overdue                        fine 10
17 Oct 09:00   Carol returns                       fine stays 10
                job missed on 16 Oct               fine 0
```

**Fails because:** the fine depends on when the job ran, not on when the copy came back, and a missed run loses a day. That breaks Fine a late return.

**Invariant (safety):** a loan closes once, and its fine is computed from its due date and its return time and added in the same member lock hold.

**Smallest change:** the strategy `FinePolicy`, which `Member.closeLoan` calls when the loan closes. `PerDayFine` counts started days, so a return one minute late costs ₹10:

```go
func (m *Member) closeLoan(code Barcode, fines FinePolicy, now time.Time) (Loan, Money) {
	m.mu.Lock()
	defer m.mu.Unlock()
	l := *m.loans[code] // Book saw the copy OnLoan to m, so the loan exists
	delete(m.loans, code)
	fine := fines.Fine(l, now)
	m.owed += fine
	return l, fine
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
```

`FinePolicy` runs under two locks, so it must do no I/O and take no lock. A second scan of the same return gets `ErrNotOnLoan` from Layer 3 and adds no fine.

### Your turn

A loan is due at 10:00 on 15 Oct. The copy comes back at 10:01 on 15 Oct, and another at 10:00 on 25 Oct. What are the fines?

<details><summary>Answer</summary>₹10 for the first: one started day. ₹100 for the second: 10 started days at ₹10, under the cap of ₹200.</details>

> [!IMPORTANT]
> **P6. Compute a charge from the times of the event, not with a periodic job.** Holds when the charge is a function of the start and the end of an interval.

## 12. Layer 7: The Pickup Deadline

**Requirement:** Bob does not collect `ddia-2` by 20 Oct, and Dev waits behind him. The 20 Oct sweep gives `ddia-2` to Dev until 23 Oct and puts it on the pull list.

**First attempt: expire the hold on the next call that sees the copy.**

```text
20 Oct 10:00   pickup deadline passes; nothing runs
20 Oct 11:00   Dev asks: the record moves ddia-2 to Dev
               the physical copy still sits in Bob's slot
20 Oct 11:05   the desk looks in Dev's slot: empty
```

**Fails because:** the record moves, but a person must move the physical copy, and nobody tells the person. That breaks Expire a hold that nobody collects.

**Invariant (safety):** only `handOff` gives a copy away, so no copy goes to two members. **Liveness:** a held copy whose deadline passed moves to the next member at the next sweep, while the sweep runs once a day.

**Smallest change:** `Book.ExpireHolds`, which the daily sweep calls on each book. It hands each copy whose deadline passed to the next member and returns the pull list:

```go
func (b *Book) ExpireHolds(now time.Time) []Shelving {
	b.mu.Lock()
	defer b.mu.Unlock()
	var moves []Shelving
	for _, c := range b.copies {
		if c.State == OnHoldShelf && !now.Before(c.pickupBy) {
			moves = append(moves, b.handOff(c, now))
		}
	}
	return moves
}
```

Until the sweep runs, the copy stays with its member: Bob can still collect it after `PickupBy`, because nobody else has a claim on it yet. A timer for each hold would die with the process and would still need the book lock.

> [!IMPORTANT]
> **P7. When a person must move a physical item, change the record in a batch that prints a list for that person.** Holds when the record and the physical world must agree, and only a person can move the item.

## 13. How We Derive the Entities

**Nouns:** library, member, catalog, title, author, subject, book, copy, loan, hold, fine; from the requirements: book info, hold shelf, shelving, receipt, availability, due date, pickup deadline, renewal, fine policy, per-day fine, notifier, store, memory store, index catalog, clock.

| Noun | Becomes | Reason |
|---|---|---|
| Book | Entity → `Book` | Layers 3 and 4: the aggregate root for its copies and hold queue, under one lock. Without it, a hold and a return miss each other. |
| Copy | Entity → `Copy` | Layer 1: a barcode and a state that changes. Without it, a return cannot close the right loan. |
| Member | Entity → `Member` | Layer 2: loans and fines under one lock. Without it, two terminals pass the limit together. |
| Loan | Entity → `Loan` | Layer 1: one copy lent to one member. Its due date changes on renewal. |
| Library | Entity → `Library` | The one entry point. It finds the book and the member, reads the clock, and sends notices after the locks. |
| Hold | Attribute → `Book.queue` | A hold that waits is a member in the queue; a hold that is ready is a copy in `OnHoldShelf`. A `Hold` type would copy that state. |
| Hold shelf | Attribute → `Copy.State` | The state `OnHoldShelf`, with the member in `Copy.holder` and the deadline in `Copy.pickupBy`. |
| Book info | Value Object → `BookInfo` | The catalog data and the price of one book. |
| Shelving | Value Object → `Shelving` | Layers 3 and 7: where a copy goes, the open shelf or the hold shelf for a member. |
| Receipt | Value Object → `Receipt` | Layer 3: the closed loan, its fine and the next place of the copy. |
| Catalog | Interface → `Catalog` | A port to the search index. It holds catalog data and no copy counts. |
| Index catalog | Implementation → `IndexCatalog` | Implements `Catalog`: each word of a title, an author or a subject maps to its books. |
| Availability | Value Object → `Availability` | One search result: catalog data and copy counts at the time of the call. |
| Fine | Attribute → `Member.owed` | Layer 6: the amount that late returns cost. |
| Fine policy | Interface → `FinePolicy` | Layer 6: a strategy. The rate and the cap change from library to library. |
| Per-day fine | Implementation → `PerDayFine` | Implements `FinePolicy`: a rate for each started day late, up to a cap. |
| Notifier | Interface → `Notifier` | Layer 3: a port. A failed message must not undo a return. |
| Store | Interface → `Store` | A port that finds a book by ISBN or barcode, and a member by ID. |
| Memory store | Implementation → `MemoryStore` | Implements `Store`: books, barcodes and members in memory. |
| Clock | Interface → `Clock` | A port. Tests set the date to check due dates, fines and pickup deadlines. |
| Due date | Attribute → `Loan.Due` | A time that `Borrow`, `Renew` and `Return` compare with the clock. |
| Pickup deadline | Attribute → `Copy.pickupBy` | Layer 7: a time that the daily sweep compares with the clock. |
| Renewal | Attribute → `Loan.Renewals` | A count on the loan. A renewal moves `Loan.Due`. |
| Title | Attribute → `BookInfo.Title` | Catalog data. The index reads it. |
| Author | Attribute → `BookInfo.Authors` | Catalog data. The index reads it. |
| Subject | Attribute → `BookInfo.Subjects` | Catalog data. The index reads it. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Library       find the book and the member, read the clock, send notices after the book lock
Book          keep the copies and the hold queue of one title under one lock
Copy          record where one copy is: open shelf, on loan, hold shelf or lost
Member        keep one member's loans and fines under one lock; call no other aggregate
Loan          record one copy lent to one member, with its due date and renewals
Store         find a book by ISBN or by barcode, and a member by ID
MemoryStore   keep books, barcodes and members in memory
Catalog       find the books that match every word of a query
IndexCatalog  map each word of a title, an author or a subject to its books
FinePolicy    give the fine for one loan at the time of its return
PerDayFine    charge a rate for each started day late, up to a cap
Notifier      tell a member that a copy waits on the hold shelf
Clock         give the current time; tests use a fake
BookInfo      hold the catalog data and the price of one book
Shelving      tell the desk where a copy goes: the open shelf, or the hold shelf for a member
Receipt       carry the closed loan, its fine and the next place of the copy
Availability  carry one search result: catalog data and copy counts
Money         hold an amount in integer paise
```

## 14. Core Types

The full code, with a test for each example in this note, is in [labs/lld/library](../../labs/lld/library/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type (
	ISBN     string // one book: a title in one edition
	Barcode  string // one physical copy: "ddia-1"
	MemberID string
)

// Money is an amount in paise. ₹10 is 1000.
type Money int64

const Rupee Money = 100

// CopyState is the lifecycle of one copy.
type CopyState uint8
const (
	Available   CopyState = iota // on the open shelf
	OnLoan                       // a member has it until Loan.Due
	OnHoldShelf                  // kept for one member until PickupBy
	Lost                         // the borrower reported it lost and paid its price
)

const (
	MaxLoans     = 5                   // loans that one member can have at a time
	LoanPeriod   = 14 * 24 * time.Hour // a loan, and each renewal
	MaxRenewals  = 2                   // renewals of one loan
	PickupWindow = 3 * 24 * time.Hour  // how long the hold shelf keeps a copy
	BlockAt      = 100 * Rupee         // a member who owes this much cannot borrow
)
```

### Value Types

```go
// BookInfo is the catalog data of one book. Immutable after AddBook.
type BookInfo struct {
	ISBN     ISBN
	Title    string
	Authors  []string
	Subjects []string
	Price    Money // what a member pays for a lost copy
}

// Shelving tells the desk where a copy goes. HeldFor is empty for the open shelf. Immutable.
type Shelving struct {
	Copy     Barcode
	HeldFor  MemberID
	PickupBy time.Time
}

// Receipt is the result of a return. Immutable.
type Receipt struct {
	Loan Loan
	Fine Money
	Next Shelving
}

// Availability is a search result: catalog data and copy counts at the time of the call. Immutable.
type Availability struct {
	Book    BookInfo
	Copies  int // copies that are not lost
	OnShelf int // copies on the open shelf
	Waiting int // members in the hold queue
}
```

### Interfaces

```go
// Store is called by Library; implemented by MemoryStore.
// It returns the same *Book and *Member for one ID, because the locks live in them.
type Store interface {
	AddBook(b *Book) error
	AddMember(m *Member) error
	LinkCopy(code Barcode, isbn ISBN) error // BookOf(code) finds the book after this
	Book(isbn ISBN) (*Book, error)
	BookOf(code Barcode) (*Book, error)
	Member(id MemberID) (*Member, error)
	Books() []*Book
}

// Catalog is called by Library.Search and Library.AddBook; implemented by IndexCatalog.
type Catalog interface {
	Add(info BookInfo)
	Search(query string) []ISBN
}

// FinePolicy is called by Member.closeLoan under the book and member locks; implemented by PerDayFine.
// It must not do I/O or take a lock.
type FinePolicy interface {
	Fine(l Loan, returned time.Time) Money
}

// Notifier is called by Library after the locks are released; implemented by a push or email sender.
type Notifier interface {
	Notify(to MemberID, msg string)
}

// Clock is called by Library; implemented by a wall clock and by a fake in tests.
type Clock interface {
	Now() time.Time
}
```

### Entities

```go
// Book is the aggregate root for one title: its copies and its hold queue.
// Book calls Member methods under its lock, and Member calls nothing back.
type Book struct {
	mu     sync.Mutex
	Info   BookInfo
	copies []*Copy   // a few copies, in the order they were added
	queue  []*Member // the hold queue, first in line first
}

// Copy is one physical copy. Book guards it.
type Copy struct {
	Barcode  Barcode
	State    CopyState
	holder   *Member   // the borrower when OnLoan; the member it is kept for when OnHoldShelf
	pickupBy time.Time // OnHoldShelf only
}

// Member is the aggregate root for the loans and fines of one member.
// Its methods take only its own lock and call no other aggregate.
type Member struct {
	mu    sync.Mutex
	ID    MemberID
	Name  string
	loans map[Barcode]*Loan
	owed  Money
}

// Loan is one copy lent to one member. Member guards it; callers get copies.
type Loan struct {
	Copy     Barcode
	Book     ISBN
	Member   MemberID
	Borrowed time.Time
	Due      time.Time
	Renewals int
}

// Library is the entry point. It holds no lock.
type Library struct {
	store    Store
	catalog  Catalog
	fines    FinePolicy
	notifier Notifier
	clock    Clock
}

// PerDayFine charges Rate for each started day after the due date, up to Cap for one loan.
type PerDayFine struct {
	Rate Money
	Cap  Money
}

// MemoryStore keeps books, copies and members in memory. Its lock guards only its maps.
type MemoryStore struct {
	mu        sync.RWMutex
	books     map[ISBN]*Book
	byBarcode map[Barcode]*Book
	members   map[MemberID]*Member
}

// IndexCatalog maps each lower-case word of a title, an author or a subject to its books.
type IndexCatalog struct {
	mu    sync.RWMutex
	index map[string]map[ISBN]bool
	title map[ISBN]string
}
```

## 15. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Store {
        <<interface>>
        +AddBook(b *Book) error
        +AddMember(m *Member) error
        +LinkCopy(code Barcode, isbn ISBN) error
        +Book(isbn ISBN) (*Book, error)
        +BookOf(code Barcode) (*Book, error)
        +Member(id MemberID) (*Member, error)
        +Books() []*Book
    }
    class Catalog {
        <<interface>>
        +Add(info BookInfo) void
        +Search(query string) []ISBN
    }
    class FinePolicy {
        <<interface>>
        +Fine(l Loan, returned Time) Money
    }
    class Notifier {
        <<interface>>
        +Notify(to MemberID, msg string) void
    }
    class Clock {
        <<interface>>
        +Now() Time
    }
    %% ── Concrete classes ──
    class Library {
        -store Store
        -catalog Catalog
        -fines FinePolicy
        -notifier Notifier
        -clock Clock
        +Search(query string) []Availability
        +Borrow(member MemberID, code Barcode) (Loan, error)
        +Return(code Barcode) (Receipt, error)
        +Renew(member MemberID, code Barcode) (Loan, error)
        +PlaceHold(member MemberID, isbn ISBN) (int, error)
        +CancelHold(member MemberID, isbn ISBN) error
        +Loans(member MemberID) ([]Loan, error)
        +PayFine(member MemberID, amount Money) (Money, error)
        +ReportLost(member MemberID, code Barcode) (Money, error)
        +AddBook(info BookInfo) error
        +AddCopy(isbn ISBN, code Barcode) (Shelving, error)
        +AddMember(id MemberID, name string) error
        +ExpireHolds() []Shelving
        -announce(info BookInfo, s Shelving) void
    }
    class Book {
        -mu sync.Mutex
        +Info BookInfo
        -copies []*Copy
        -queue []*Member
        +Lend(code Barcode, m *Member, now Time) (Loan, error)
        +Return(code Barcode, fines FinePolicy, now Time) (Receipt, error)
        +Renew(code Barcode, m *Member, now Time) (Loan, error)
        +PlaceHold(m *Member) (int, error)
        +CancelHold(m *Member, now Time) (Shelving, error)
        +ReportLost(code Barcode, m *Member) (Money, error)
        +AddCopy(code Barcode, now Time) Shelving
        +ExpireHolds(now Time) []Shelving
        +Availability() Availability
        -find(code Barcode) *Copy
        -handOff(c *Copy, now Time) Shelving
    }
    class Copy {
        +Barcode Barcode
        +State CopyState
        -holder *Member
        -pickupBy Time
    }
    class Member {
        -mu sync.Mutex
        +ID MemberID
        +Name string
        -loans map of Barcode to Loan
        -owed Money
        +Pay(amount Money) (Money, error)
        +Loans() []Loan
        +Owed() Money
        -standing(now Time) error
        -addLoan(l Loan, now Time) error
        -loan(code Barcode) Loan
        -closeLoan(code Barcode, fines FinePolicy, now Time) (Loan, Money)
        -renew(code Barcode, now Time) (Loan, error)
        -closeLost(code Barcode, price Money) void
    }
    class Loan {
        +Copy Barcode
        +Book ISBN
        +Member MemberID
        +Borrowed Time
        +Due Time
        +Renewals int
    }
    class MemoryStore {
        -mu sync.RWMutex
        -books map of ISBN to Book
        -byBarcode map of Barcode to Book
        -members map of MemberID to Member
        +AddBook(b *Book) error
        +AddMember(m *Member) error
        +LinkCopy(code Barcode, isbn ISBN) error
        +Book(isbn ISBN) (*Book, error)
        +BookOf(code Barcode) (*Book, error)
        +Member(id MemberID) (*Member, error)
        +Books() []*Book
    }
    class IndexCatalog {
        -mu sync.RWMutex
        -index map of word to ISBN set
        -title map of ISBN to string
        +Add(info BookInfo) void
        +Search(query string) []ISBN
    }
    class PerDayFine {
        +Rate Money
        +Cap Money
        +Fine(l Loan, returned Time) Money
    }
    %% ── Value types ──
    class BookInfo {
        +ISBN ISBN
        +Title string
        +Authors []string
        +Subjects []string
        +Price Money
    }
    class Shelving {
        +Copy Barcode
        +HeldFor MemberID
        +PickupBy Time
    }
    class Receipt {
        +Loan Loan
        +Fine Money
        +Next Shelving
    }
    class Availability {
        +Book BookInfo
        +Copies int
        +OnShelf int
        +Waiting int
    }
    %% ── Realizations ──
    MemoryStore ..|> Store
    IndexCatalog ..|> Catalog
    PerDayFine ..|> FinePolicy
    %% ── Aggregations and compositions ──
    Library o-- "1" Store
    Library o-- "1" Catalog
    Library o-- "1" FinePolicy
    Library o-- "1" Notifier
    Library o-- "1" Clock
    MemoryStore o-- "*" Book
    MemoryStore o-- "*" Member
    Book "1" *-- "1" BookInfo
    Book "1" *-- "*" Copy
    Member "1" *-- "*" Loan
    %% ── Associations ──
    Copy "*" --> "0..1" Member : holder
    Book "*" --> "*" Member : queue
    %% ── Dependencies ──
    Member ..> FinePolicy : closeLoan
    Book ..> Receipt : Return returns
    Book ..> Shelving : handOff returns
    Book ..> Availability : Availability returns
```

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Aggregate | `Book` | A return changes a copy and the queue in one step, so a new hold cannot run between them (Layers 3 and 4). |
| Aggregate | `Member` | The loan limit, the fine block and the overdue check are one rule over the data of one member (Layer 2). |
| Facade | `Library` | Desks, kiosks and the website call one small API. Behind it sit the store, the catalog, the fine rule, the notifier and the clock, which share no interface. |
| Strategy | `FinePolicy`: `PerDayFine` | Fine rules differ between libraries. A flat fee or a rule for each member type is a new type (Layer 6). |
| Repository | `Store`: `MemoryStore` | `Library` finds books and members by ID and does not know whether they live in memory or in a database. |
| Value Object | `BookInfo`, `Shelving`, `Receipt`, `Availability` | They never change after creation, so a copy is safe to give to another goroutine. |

### SOLID in This Design

**Single Responsibility:** `Book` changes when the rules for copies and holds change. `Member` changes when the borrow limits change. `Library` changes when the order of calls changes. `PerDayFine` changes when the fine rate changes. `IndexCatalog` changes when search changes.

**Open/Closed:** a fine amnesty week adds a `FinePolicy` type that returns 0 on its dates. Email and SMS notices add `Notifier` adapters. A search engine adds a `Catalog` adapter. `Book`, `Member` and `Library` do not change.

**Liskov Substitution:** every `FinePolicy` returns 0 or more, does no I/O and takes no lock, because `Member.closeLoan` calls it under two locks. Every `Store` returns the same `*Book` and `*Member` for one ID, because the locks live in them. A `Notifier` can fail, and `Library` ignores the failure.

**Interface Segregation:** `FinePolicy`, `Notifier` and `Clock` have one method each. `Store` has 7 methods in three groups: books, copies and members. If member accounts grow, move the member methods to a `Members` interface. `Catalog` already stands apart from `Store`.

**Dependency Inversion:** `New` receives the store, the catalog, the fine rule, the notifier and the clock. `Library` passes the fine rule and the time down into `Book`. No business method calls `time.Now()`.

## 17. State Machine: Copy

![State machine: Copy](assets/library-management-lld/02-copy-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | AddCopy | nobody waits | Available | |
| [*] | AddCopy | a member waits | OnHoldShelf | give it to the first member; PickupBy = now + 3 days; notify |
| Available | Borrow | member in good standing with fewer than 5 loans | OnLoan | Due = now + 14 days |
| Available | PlaceHold | | Available | return ErrAvailable |
| Available | Return | | Available | return ErrNotOnLoan |
| OnLoan | Return | nobody waits | Available | close the loan; add the fine if late |
| OnLoan | Return | a member waits | OnHoldShelf | close the loan; add the fine if late; give it to the first member; notify |
| OnLoan | Renew | nobody waits, borrower in good standing, fewer than 2 renewals | OnLoan | Due + 14 days |
| OnLoan | Renew | a member waits | OnLoan | return ErrHoldsWaiting |
| OnLoan | Borrow | by the borrower | OnLoan | return the same loan |
| OnLoan | Borrow | by another member | OnLoan | return ErrNotAvailable |
| OnLoan | ReportLost | by the borrower | Lost | close the loan; charge the price |
| OnHoldShelf | Borrow | by the holder, in good standing, fewer than 5 loans | OnLoan | Due = now + 14 days |
| OnHoldShelf | Borrow | by another member | OnHoldShelf | return ErrReserved |
| OnHoldShelf | Sweep (now ≥ PickupBy) or CancelHold | a member waits | OnHoldShelf | give it to the next member; notify |
| OnHoldShelf | Sweep (now ≥ PickupBy) or CancelHold | nobody waits | Available | put it on the pull list |
| OnHoldShelf | Return | | OnHoldShelf | return ErrNotOnLoan |
| Lost | Borrow | | Lost | return ErrNotAvailable |
| Lost | Return | | Lost | return ErrNotOnLoan |

Only the handoff makes a copy `Available`, and only when nobody waits (Layer 3). Only `PlaceHold` adds to the queue, and only when no copy is `Available` (Layer 4). A borrow that fails a guard changes nothing: if Bob owes ₹150 when his hold is ready, `Lend` returns `ErrBlocked`, and the copy stays on the hold shelf for him until `PickupBy`.

## 18. Concurrency Model

```text
 desk, kiosks, book drop, website: a goroutine per request              daily sweep
   │ Borrow, Return, Renew, PlaceHold, CancelHold, ReportLost            │ ExpireHolds
   ▼                                                                     ▼
 Library      holds no lock; reads the clock; finds the book and member in Store
   │                                       │
   ▼ lock 1                                ▼ lock 1
 ┌──────────────────────────┐        ┌──────────────────────────┐
 │ Book DDIA   sync.Mutex   │        │ Book SICP   sync.Mutex   │   one book lock per call
 │ copies, hold queue       │        │ copies, hold queue       │
 └────────────┬─────────────┘        └────────────┬─────────────┘
              │ lock 2: Book calls Member         │ lock 2
              ▼                                   ▼
        ┌──────────────────────────────────────────────┐
        │ Member Alice   sync.Mutex                    │   leaf: takes no other lock
        │ loans, fines                                 │
        └──────────────────────────────────────────────┘
 PayFine, Loans: the member lock alone
 Notifier.Notify: after every lock is released
```

`BenchmarkBorrowReturn` in the lab measures about 0.33 µs for one borrow and one return. `MemoryStore` and `IndexCatalog` take their own `sync.RWMutex` and release it before they return, so a caller never holds a store lock with a book lock. In a database, `SELECT ... FOR UPDATE` on the book row first and the member row second replaces the two mutexes; with the fixed order, no deadlock forms, so no transaction pays the detection time of PostgreSQL or a retry.

**Ownership invariant:** only a goroutine that holds `Book.mu` reads or writes the copies and the hold queue of that book. Only a goroutine that holds `Member.mu` reads or writes the loans and fines of that member. A goroutine holds at most one book lock, and the member lock is the last lock it takes.

## 19. Key Design Decisions and Rejected Alternatives

### Book owns the hold queue and the copies

**Chosen:** one `Book` aggregate, with one lock over its copies and its queue.

**Rejected: the queue in its own type, with its own lock.** A hold and a return read what the other writes, and Bob waits while a copy is free. Layer 4.

**Rejected: a hold for one copy.** Bob would wait for `ddia-1` while `ddia-2` comes back first and goes to the open shelf.

### Book lock first, member lock second

**Chosen:** `Book` methods take the book lock and call `Member` methods, which take the member lock and call nothing.

**Rejected: the member lock first in `Borrow`.** `Return` must lock the book first, so the two calls can deadlock. Layer 5.

**Rejected: one lock for the whole library.** Correct at 20 calls a second, but each call waits on every other call in the branch.

### A returned copy goes to the hold shelf at once

**Chosen:** `Return` calls `handOff` under the same lock, and the receipt tells the desk which shelf.

**Rejected: the open shelf, then a notice.** Another member takes the copy first. Layer 3.

### A daily sweep expires uncollected holds

**Chosen:** `ExpireHolds` runs once a day and prints a pull list.

**Rejected: expire on the next call that sees the copy.** The record moves, but the physical copy stays in the old slot. Layer 7.

### The fine is a strategy, applied at the return

**Chosen:** `Member.closeLoan` asks `FinePolicy` when the loan closes.

**Rejected: a nightly job that adds ₹10 for each overdue loan.** The fine depends on when the job ran. Layer 6.

### Search apart from loans

**Chosen:** the index holds titles, authors and subjects; `Search` reads the copy counts from each book under its lock.

**Rejected: copy counts in the index.** Every loan and return would write the index, and a search engine that lags by seconds would show wrong counts.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| One member borrows book A while a copy of book B on loan to them comes back | Each call takes its own book lock, then the member lock. The member lock is the last lock in both, so no cycle forms. |
| The desk scans a borrow two times | The copy is `OnLoan` to the same member, so `Lend` returns the same loan. |
| Bob comes after `PickupBy` but before the sweep | Bob gets the copy. Nobody else has a claim on it yet. |
| Alice asks to renew a loan that is already overdue | `standing` returns `ErrOverdue`. She must return the copy, and the fine posts. |
| A member places the same hold two times | The second call returns the first place in the queue. |
| Two copies reach the pickup deadline in the same sweep, and one member waits | The first copy goes to that member. The second goes to the open shelf. |
| A member pays more than they owe | `Pay` returns `ErrAmount` and changes nothing. |
| The notice service is down | The return is complete, and the receipt tells the desk the hold shelf. |
| Every copy of a book is lost | `PlaceHold` still works. The queue waits for `AddCopy`, which gives the new copy to the first member. |

## 21. Extension Points

| Extension | What changes |
|---|---|
| Several branches | `Copy` gets a `Branch` field, and a hold names a pickup branch. `Book.handOff` returns a transfer when the copy is at another branch. |
| Rules for each member type, such as 10 loans for staff | `Member` gets a `Rules` value with the limit and the loan period, which `addLoan` reads. |
| Reminders before the due date | The daily sweep reads `Member.Loans` and sends a notice for each loan due in 2 days. |
| A lost copy comes back | `Book` gets a `Found` method: `Lost` to `handOff`. `Member` gets a refund of the price. |
| E-books with a fixed number of licences | One `Copy` for each licence. The sweep ends each loan at `Loan.Due`, because nobody returns a file. |
| A limit on holds for each member | `Member` gets a hold count. `Book.PlaceHold` calls `Member` to check it, which keeps the lock order. |

## 22. Staff-Level Summary

```text
INPUT    desk, kiosk, book drop, website                 daily sweep: ExpireHolds
              │                                                │
              ▼                                                ▼
SERVICE  Library            Facade; holds no lock; reads Clock; Repository: Store
              │             Search: Catalog for ISBNs, then each Book for counts
              ▼  lock 1
CORE     Book               Aggregate: copies and hold queue, one mutex per book
              │             Copy states: Available, OnLoan, OnHoldShelf, Lost
              │             handOff: the only way to Available, queue first
              ▼  lock 2
         Member             Aggregate: loans and fines, one mutex; leaf lock
              └──►  FinePolicy   Strategy: PerDayFine, at the return only

OUTPUT   Notifier.Notify    port; after every unlock
         Receipt, pull list tell the staff where each copy goes
```

### Invariants

1. **One place per copy.** A copy is in exactly one state. An `OnLoan` copy matches exactly one open loan of its holder. Safety.
2. **No free copy while members wait.** If the hold queue of a book is not empty, no copy of that book is `Available`. Safety.
3. **Queue order.** A copy that comes back goes to the first member in the queue before any other member can borrow it. Safety.
4. **Loan limit.** A member never has more than 5 loans, from any number of terminals. Safety.
5. **Lock order.** A call takes at most one book lock, and the member lock is the last lock it takes. No notice runs under a lock. Safety.
6. **One fine per loan.** A loan closes once, and its fine is added in the same member lock hold. Safety.

### Sources

- [awesome-low-level-design: Library Management System](https://github.com/ashishps1/awesome-low-level-design/blob/main/problems/library-management-system.md): the common interview requirements. Its model keeps the availability on the book, which Layer 1 rejects.
- [PostgreSQL: Explicit Locking, Deadlocks](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-DEADLOCKS): row locks taken in one order, and how PostgreSQL detects and aborts a deadlock.

## 23. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. The library has three branches, and a hold names a pickup branch.
2. Staff members may have 10 loans of 28 days.
3. Members may place at most 3 holds.
4. A lost copy can come back after the member paid for it.

<details><summary>Answers</summary>1. The first decision is where handOff sends a copy: Copy gets a Branch field, and handOff returns a transfer when the copy is at another branch; Queue order still holds. 2. Member gets a Rules value with the limit and the period, which addLoan reads under the member lock; Loan limit still holds. 3. Member gets a hold count; Book.PlaceHold calls Member to check it under the book lock, so the member lock stays a leaf and Lock order holds. 4. Book gets a Found method that moves Lost to handOff, and Member gets a refund; One place per copy still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the equipment desk of a university gym. The gym has several units of each item, such as 6 rowing machines and 20 yoga mats, each with a tag. A student can hold at most 2 items at a time and must bring each back within 2 hours; a late return costs ₹20 for each started hour. When every unit of an item is out, a student can join a wait list, and the next unit that comes back is kept at the desk for them for 15 minutes. Several desks and a self-service kiosk serve students at the same time.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. Each unit has its own record with its tag, state and holder; the item type owns the units and the wait list. 2. The limit of 2 is checked and the item added in one lock hold on the student. 3. A returned unit goes to the first student on the wait list in the same lock hold as the return. 4. The wait list and the units of one item share one lock, so a join and a return never miss each other. 5. Every call locks the item first and the student second, and the student lock is a leaf. 6. The late fee is computed at the return from the due time and the return time. Where a rule of this note does not apply as it is: the desk staff stand next to the held unit, so a held unit can expire on the next call that sees it, with no daily sweep and no pull list. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the core again: the types, `Book.Lend`, `Member.addLoan`, `Book.Return`, `handOff`, `Book.PlaceHold` and `Book.ExpireHolds`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Why does each copy have its own record?</summary>A return names an item by its barcode, so only a record per copy says whose loan closes. Counterexample: a count of free copies cannot tell Alice's copy from Carol's.</details>

<details><summary>P2. What stops a sixth loan from two terminals?</summary>Member.addLoan checks the limit and adds the loan in one lock hold. Counterexample: a check in one hold and a write in another lets both terminals pass.</details>

<details><summary>P3. Where does a returned copy go when a member waits?</summary>To the hold shelf for the first member, in the same lock hold as the return. Counterexample: the open shelf, then a notice, lets Dev take the copy.</details>

<details><summary>P4. A hold and a return arrive at once. What stops a wait beside a free copy?</summary>The queue and the copies share the book lock; a hold is refused while a copy is Available. Counterexample: two locks let the hold join after the return saw an empty queue.</details>

<details><summary>P5. In which order are the locks taken?</summary>Book first, member second; the member lock is a leaf. Counterexample: Borrow locks Alice first while Return locks DDIA first, and both wait.</details>

<details><summary>P6. When is a late fine computed?</summary>When the loan closes, from the due date and the return time. Counterexample: a nightly job gives ₹10 or ₹0 for the same return, by the time that the job ran.</details>

<details><summary>P7. Bob misses his pickup deadline. What moves the copy?</summary>The daily sweep: it hands the copy to the next member and prints a pull list for the staff. Counterexample: expiry on the next call moves the record while the copy sits in Bob's slot.</details>

<details><summary>Invariant: One place per copy</summary>A copy is in one state, and an OnLoan copy matches one open loan. Counterexample: a free count loses which member has which copy.</details>

<details><summary>Invariant: No free copy while members wait</summary>A non-empty queue means no copy is Available. Counterexample: a hold and a return under separate locks.</details>

<details><summary>Invariant: Queue order</summary>A returned copy goes to the first member before anyone can borrow it. Counterexample: the open shelf, then a notice.</details>

<details><summary>Invariant: Loan limit</summary>Never more than 5 loans. Counterexample: two terminals that pass the check in separate lock holds.</details>

<details><summary>Invariant: Lock order</summary>One book lock at most, then the member lock, which is last. Counterexample: member first in Borrow deadlocks with Return.</details>

<details><summary>Invariant: One fine per loan</summary>A loan closes once, with its fine in the same lock hold. Counterexample: a second return scan without a state check fines Carol two times.</details>

## 24. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Keep state on the thing that the event names | Events name items one by one, such as a barcode at a scanner. | None yet |
| P2. One lock per aggregate: check everything, then apply | One rule reads several parts of one aggregate, and the aggregate gets few writes per second. | [Splitwise](splitwise-expense-sharing-lld.md), [Movie ticket booking](movie-ticket-booking-lld.md), [Parking lot](parking-lot-lld-new.md) |
| P3. Hand a freed resource to the next waiter in the same step that frees it | Waiters have a queue order, and others can see the resource as soon as it is free. | None yet |
| P4. Put a queue and the resource that it waits for under one lock | One call writes the queue after it reads the resource, and another call does the reverse. | None yet |
| P5. Take locks in one fixed order, and make the inner lock a leaf | Every call can find the outer object first, and the inner object calls nothing back. | None yet |
| P6. Compute a charge from the times of the event, not with a periodic job | The charge is a function of the start and the end of an interval. | [Parking lot](parking-lot-lld-new.md): the fee of a whole stay. |
| P7. When a person must move a physical item, change the record in a batch that prints a list for that person | The record and the physical world must agree, and only a person can move the item. | None yet |

## 25. Evidence

The lab is [labs/lld/library](../../labs/lld/library/). `go test -race ./...` passes all 19 tests.

| Claim | Test | Status |
|---|---|---|
| The timeline of the running example: borrows, a hold, a late return with a fine, the handoff to Bob (Layers 1, 3 and 6). | `TestRunningExample` | Passes |
| Borrow rules: limit, block, overdue, a reserved copy, a second scan (Layers 2 and 5). | `TestBorrowRules` | Passes |
| 20 concurrent borrows by one member give exactly `MaxLoans` loans (Layer 2). | `TestConcurrentLoanLimit` | Passes |
| A second return scan adds no fine (Layers 3 and 6). | `TestReturnTwice` | Passes |
| A new copy goes to the first member who waits (Layer 3). | `TestAddCopyWhileMembersWait` | Passes |
| Hold rules: refused while a copy is free, refused for a member with a copy, a retry keeps its place (Layer 4). | `TestHoldRules` | Passes |
| A return and a hold race end in one of the two allowed orders (Layer 4). | `TestReturnRacesHold` | Passes |
| Many members borrow, return, renew and hold at once with no deadlock and no broken invariant (Layer 5). | `TestNoDeadlock` | Passes |
| The fine counts started days up to the cap (Layer 6). | `TestPerDayFine` | Passes |
| The pickup deadline passes, and the sweep hands the copy on (Layer 7). | `TestPickupDeadline` | Passes |
| The holder can take the copy after the deadline until the sweep (Layer 7). | `TestHolderBeforeSweep` | Passes |
| Two copies expire in one sweep while one member waits (Layer 7). | `TestSweepTwoCopiesOneMember` | Passes |
| A blocked holder keeps the hold (Layer 7). | `TestBlockedHolderKeepsHold` | Passes |
| Renew rules, cancel a hold, report a lost copy, and search. | `TestRenewRules`, `TestCancelHold`, `TestReportLost`, `TestSearch` | Passes |
| One borrow and one return take about 0.33 µs. | `BenchmarkBorrowReturn` is a benchmark, not a test. | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

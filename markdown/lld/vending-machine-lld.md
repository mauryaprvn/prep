# Vending Machine LLD

## Interview Positioning

Vending Machine LLD looks small, but strong interviewers use it to test whether the
candidate can model a **transactional state machine** without mixing inventory,
payment, hardware, and UI concerns.

A shallow answer gives classes such as `Product`, `Slot`, `Coin`, and
`VendingMachine`. A rigorous answer handles the traps:

- When is inventory decremented: selection, payment, motor start, or item-drop
  confirmation?
- How do we avoid taking cash when the machine cannot make change?
- How do we separate card authorization from capture?
- What happens if dispensing fails after payment succeeds?
- Who owns mutable transaction state when multiple hardware events arrive
  concurrently?
- How do admin restock, service mode, and customer transactions interact?

The staff-level signal is **transaction ownership**: one coordinator owns the
customer transaction FSM, inventory is reserved before payment and committed only
after a confirmed dispense, payment is captured only after the item is delivered,
and all hardware is behind adapters.

---

## What Are We Designing?

A software controller for a single physical vending machine:

- Show available products, prices, and out-of-stock status.
- Accept one customer transaction at a time.
- Let a customer select a product slot.
- Accept cash or card payment.
- Return change or reject cash when change cannot be made.
- Dispense the selected item and confirm delivery through a drop sensor.
- Refund or void payment if dispensing fails.
- Track slot inventory, disabled slots, jammed dispensers, and service mode.
- Support admin restock and price updates.

Not in scope: fleet management, remote telemetry analytics, supply-chain planning,
cloud sync, loyalty accounts, tax accounting, or distributed database design. Those
belong to HLD or product-surface design.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Cash, card, or both? | Determines whether the design needs cash escrow, change-making, card auth/capture, or all of them. |
| Is exact change required? | If not, the machine needs a bounded change-making algorithm and must reject cash it cannot safely change. |
| Is there an item-drop sensor? | Without it, dispense success is inferred from motor completion; with it, inventory and payment can commit after real delivery. |
| Can one customer buy multiple items in one transaction? | Adds cart state, partial dispense failures, multi-item reservations, and split refunds. |
| Is the controller single-process on the machine? | Single-process allows an in-memory event loop with durable journaling; distributed control needs leases and remote command APIs. |
| Are product prices mutable at runtime? | Requires admin commands, price snapshots inside each transaction, and no mid-transaction price changes. |
| Can admins restock while a transaction is active? | Requires service-mode locking or inventory operations that do not mutate reserved slots. |
| What payment failure behavior is required? | Card timeouts, duplicate callback events, and cash-refund failures change the transaction recovery paths. |
| What does "out of service" mean? | Can mean no inventory, no change, card reader down, dispenser jam, door open, or any safety fault. |

**Assumptions for this design:** single-machine controller, one active customer
transaction at a time, cash and card supported, one item per transaction, item-drop
sensor available, cash escrow available, bounded denomination inventory for change,
card authorization before dispense and capture after confirmed dispense, admin
restock requires service mode.

---

## How We Derive the Entities

Start from problem-domain nouns, then filter. This prevents an interview answer
from becoming a pile of physical objects with no software ownership.

**Step 1 - Nouns from the problem statement:**

> Vending machine, customer, product, slot, shelf, button, display, coin, bill,
> card reader, inventory, dispenser, coil motor, drop sensor, change tray, payment,
> refund, transaction, admin, service door, price, receipt.

**Step 2 - Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| Vending machine | Yes, as facade/coordinator | Owns transaction state and exposes the public API to UI and hardware adapters. |
| Customer | No | No identity is needed; customer actions become commands such as `SelectProduct` and `Cancel`. |
| Product | Yes, value type | Immutable catalog data: name, price, allergens, metadata. |
| Slot | Yes | Physical inventory resource with product, quantity, capacity, and dispenser health. |
| Shelf | Config only | Physical grouping; no behavior unless UI displays products by shelf. |
| Button | No | Hardware input becomes a typed command or event. |
| Display | Yes, output sink | The controller pushes state, errors, and prompts to it. |
| Coin / bill | Yes, value type | Cash units need denomination, currency, and validation source. |
| Card reader | Adapter | External device that produces authorization callbacks and accepts cancel/refund commands. |
| Inventory | Yes | Owns slot quantities and reservation/commit/release rules. |
| Dispenser / coil motor | Adapter | Hardware command boundary; software sends dispense intent and receives sensor events. |
| Drop sensor | Event source | Converts physical item detection into `ItemDetected` events. |
| Change tray | Adapter detail | Output path for cash return; modeled through `ChangeBank` and `CashEscrow`. |
| Payment | Yes | Tracks cash credit or card authorization for the active transaction. |
| Refund | Yes, behavior | Must be an explicit transition, not an afterthought. |
| Transaction | Yes | Unit of customer work; ties selection, quote, payment, dispense, and recovery together. |
| Admin | Actor only | Admin actions become commands such as `RestockSlot` and `EnterServiceMode`. |
| Service door | Event source | Door-open event forces service mode and blocks customer transactions. |
| Price | Yes, value type | Price must be snapshotted at selection time. |
| Receipt | Yes, value type | Immutable record of captured card payment or completed cash purchase. |

**Step 3 - One responsibility per surviving entity:**

```text
MachineController -> orchestrate the transaction FSM and own active transaction state
InventoryStore    -> own slot quantity, reservation, commit, release, and restock rules
Product/PriceQuote -> carry immutable product and price metadata for the transaction
ChangeBank        -> own available cash denominations and reserve change atomically
CashEscrow        -> hold inserted cash until dispense success or refund
PaymentProcessor  -> authorize, capture, void, or refund a payment method
Dispenser         -> command physical dispensing and publish delivery/failure events
Display           -> show prompts, prices, errors, and service status
TransactionJournal -> persist critical state transitions for crash recovery
MachineEvent      -> typed hardware or payment callback entering the FSM
MachineCommand    -> typed customer or admin intent entering the FSM
TransactionSnapshot -> immutable read model for UI, tests, and monitoring
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| State Machine | `MachineController` transaction lifecycle | Selection, payment, dispense, change return, refund, fault, and service mode have legal transitions. Flags such as `hasPaid` and `isDispensing` are too easy to combine illegally. |
| Strategy | `PaymentProcessor`, `ChangeBank` implementation, optional `PricingPolicy` | Cash and card differ. Bounded DP and exact-change-only policies differ. Pricing can later add promos without rewriting transaction flow. |
| Adapter | `Dispenser`, `Display`, `CardReader`, `CashValidator` | Hardware devices are external systems. The core FSM should see typed events and commands, not vendor APIs. |
| Repository / Journal | `TransactionJournal`, `InventoryStore` | The controller can recover an active transaction after restart and can test business logic without a real database. |
| Command | `MachineCommand` channel | UI and admin inputs are serialized into one controller event loop instead of racing on shared state. |
| Observer | event publisher to display and telemetry | Display and metrics react to state changes without owning the transaction. |
| Snapshot / Value Object | `TransactionSnapshot`, `SlotSnapshot`, `PriceQuote` | External readers get immutable copies. They never hold locks or mutate live state. |
| Facade | `VendingService` | Touchscreen UI, button panel, admin panel, and tests call one coherent API. |

### SOLID in This Design

**Single Responsibility** - `MachineController` changes when transaction workflow
changes. `InventoryStore` changes when slot reservation rules change. `ChangeBank`
changes when cash denomination and change-reservation rules change.
`PaymentProcessor` changes when payment provider behavior changes. `Dispenser`
changes when hardware integration changes. No type owns both money movement and
physical dispensing.

**Open / Closed** - adding Apple Pay means implementing another
`PaymentProcessor`. Adding exact-change-only mode means injecting a different
`ChangePlanner` or `ChangeBank`. Adding promotional pricing means injecting a
`PricingPolicy`. The controller still asks for a quote, authorizes payment, and
dispenses the reserved slot the same way.

**Liskov Substitution** - every `PaymentProcessor` must guarantee that
`Authorize` is idempotent by transaction ID, `Capture` is safe to retry, and
`VoidOrRefund` leaves the customer whole. Every `Dispenser` must publish exactly
one terminal outcome per dispense command: delivered, jammed, timeout, or unknown.
Every `InventoryStore` implementation must make `Reserve` and `CommitDispense`
atomic for a slot.

**Interface Segregation** - the display does not expose payment methods, and the
payment processor does not expose dispenser commands. `HardwareAdapter` is
intentionally not a single broad interface because card reader, cash validator,
motor, door sensor, and display have different lifecycles and test fakes.

**Dependency Inversion** - the FSM depends on interfaces: `InventoryStore`,
`PaymentProcessor`, `Dispenser`, `Display`, `ChangeBank`, and
`TransactionJournal`. Wiring happens at construction time. Business methods do not
call `new StripeClient`, `new MDBCoinChanger`, or `new CoilMotorDriver`.

---

## Core Types

### Primitives and Enums

```go
type ProductID string
type SlotID string
type TransactionID string
type PaymentID string
type ReceiptID string
type Denomination int64 // cents

type PaymentMethod int

const (
    PaymentCash PaymentMethod = iota
    PaymentCard
)

type MachineState int

const (
    StateIdle MachineState = iota
    StateAwaitingPayment
    StateAuthorizingPayment
    StateReadyToDispense
    StateDispensing
    StateReturningChange
    StateRefunding
    StateCompleted
    StateServiceMode
    StateFaulted
)

type PaymentState int

const (
    PaymentNone PaymentState = iota
    PaymentCollectingCash
    PaymentAuthorized
    PaymentCaptured
    PaymentVoided
    PaymentRefunded
    PaymentFailed
)

type DispenseState int

const (
    DispenseNotStarted DispenseState = iota
    DispenseCommanded
    DispenseItemDetected
    DispenseRetrying
    DispenseFailed
)

type SlotStatus int

const (
    SlotActive SlotStatus = iota
    SlotEmpty
    SlotDisabled
    SlotJammed
)

type CommandType int

const (
    CmdSelectProduct CommandType = iota
    CmdInsertCash
    CmdSwipeCard
    CmdCancel
    CmdRestockSlot
    CmdEnterServiceMode
    CmdExitServiceMode
)

type EventType int

const (
    EventCardAuthorized EventType = iota
    EventCardDeclined
    EventCashValidated
    EventCashRejected
    EventItemDetected
    EventDispenseTimeout
    EventMotorJammed
    EventChangeDispensed
    EventRefundCompleted
    EventDoorOpened
    EventDoorClosed
)
```

### Value Types (Immutable)

```go
// Money is immutable. All methods return new values instead of mutating in place.
type Money struct {
    Currency string
    Cents    int64
}

// Product is immutable catalog data.
type Product struct {
    ID    ProductID
    Name  string
    Price Money
}

// CashUnit is immutable input from the cash validator.
type CashUnit struct {
    Denom    Denomination
    Currency string
    Serial   string // optional for bills; empty for coins
}

// Selection captures the customer's intent at selection time.
type Selection struct {
    SlotID SlotID
    At     time.Time
}

// PriceQuote is snapshotted into the transaction. Later admin price changes do
// not affect this active transaction.
type PriceQuote struct {
    ProductID ProductID
    SlotID    SlotID
    Price     Money
    QuotedAt  time.Time
}

// SlotSnapshot is immutable read data for UI, allocation, and tests.
type SlotSnapshot struct {
    ID        SlotID
    Product   Product
    Quantity  int
    Reserved  int
    Capacity  int
    Status    SlotStatus
    UpdatedAt time.Time
}

// ChangePlan is immutable. It is created while the ChangeBank lock is held and
// then stored as a reservation by transaction ID.
type ChangePlan struct {
    Amount Money
    Units  map[Denomination]int
}

// PaymentReceipt is immutable proof of a successful capture or cash completion.
type PaymentReceipt struct {
    ID        ReceiptID
    PaymentID PaymentID
    Amount    Money
    Method    PaymentMethod
    CreatedAt time.Time
}

// TransactionSnapshot is the externally visible read model of the active or most
// recently completed transaction.
type TransactionSnapshot struct {
    ID             TransactionID
    State          MachineState
    PaymentState   PaymentState
    DispenseState  DispenseState
    Selection      *Selection
    Quote          *PriceQuote
    Paid           Money
    ChangeDue      Money
    Receipt        *PaymentReceipt
    FailureReason  string
    LastTransition time.Time
}

// MachineCommand is customer or admin intent entering the controller event loop.
type MachineCommand struct {
    Type      CommandType
    TxID      TransactionID
    Selection Selection
    Cash      CashUnit
    CardToken string
    Restock   RestockRequest
    Reply     chan CommandResult
    At        time.Time
}

// MachineEvent is asynchronous external reality entering the controller.
type MachineEvent struct {
    Type      EventType
    TxID      TransactionID
    SlotID    SlotID
    PaymentID PaymentID
    Cash      CashUnit
    Error     string
    At        time.Time
}

type RestockRequest struct {
    SlotID    SlotID
    Product   Product
    Quantity  int
    NewStatus SlotStatus
}

type CommandResult struct {
    Snapshot TransactionSnapshot
    Err      error
}
```

### Interfaces

```go
// VendingService is called by UI panels, admin tools, and tests.
type VendingService interface {
    SelectProduct(ctx context.Context, selection Selection) (TransactionSnapshot, error)
    InsertCash(ctx context.Context, unit CashUnit) (TransactionSnapshot, error)
    SwipeCard(ctx context.Context, cardToken string) (TransactionSnapshot, error)
    Cancel(ctx context.Context) (TransactionSnapshot, error)
    RestockSlot(ctx context.Context, req RestockRequest) (TransactionSnapshot, error)
    Snapshot() TransactionSnapshot
}

// InventoryStore is implemented by in-memory or persistent inventory storage.
type InventoryStore interface {
    Reserve(ctx context.Context, txID TransactionID, selection Selection) (PriceQuote, error)
    CommitDispense(ctx context.Context, txID TransactionID) error
    Release(ctx context.Context, txID TransactionID) error
    Restock(ctx context.Context, req RestockRequest) error
    Snapshot(slotID SlotID) (SlotSnapshot, error)
}

// ChangeBank is implemented by the cash changer. It owns denomination inventory.
type ChangeBank interface {
    ReserveChange(ctx context.Context, txID TransactionID, amount Money) (ChangePlan, error)
    DispenseReserved(ctx context.Context, txID TransactionID) error
    CommitReserved(ctx context.Context, txID TransactionID) error
    ReleaseReserved(ctx context.Context, txID TransactionID) error
}

// CashEscrow is implemented by the cash validator/escrow device.
type CashEscrow interface {
    Accept(ctx context.Context, txID TransactionID, unit CashUnit) error
    ReturnAll(ctx context.Context, txID TransactionID) error
    Commit(ctx context.Context, txID TransactionID) error
}

// PaymentProcessor is implemented by cash and card processors.
type PaymentProcessor interface {
    Method() PaymentMethod
    Authorize(ctx context.Context, txID TransactionID, amount Money, token string) (PaymentID, error)
    Capture(ctx context.Context, paymentID PaymentID, amount Money) (PaymentReceipt, error)
    VoidOrRefund(ctx context.Context, paymentID PaymentID, amount Money) error
}

// Dispenser is implemented by the motor/drop-sensor adapter.
type Dispenser interface {
    Dispense(ctx context.Context, txID TransactionID, slotID SlotID) error
}

// Display is implemented by the customer-facing UI.
type Display interface {
    ShowIdle(ctx context.Context, slots []SlotSnapshot)
    ShowPrice(ctx context.Context, quote PriceQuote, paid Money)
    ShowPaymentProgress(ctx context.Context, quote PriceQuote, paid Money)
    ShowDispensing(ctx context.Context, slotID SlotID)
    ShowError(ctx context.Context, message string)
    ShowServiceMode(ctx context.Context, message string)
}

// TransactionJournal is implemented by append-only local storage.
type TransactionJournal interface {
    Append(ctx context.Context, tx TransactionSnapshot) error
    RestoreActive(ctx context.Context) (TransactionSnapshot, bool, error)
    MarkClosed(ctx context.Context, txID TransactionID) error
}

// Clock is implemented by real time in production and fake time in tests.
type Clock interface {
    Now() time.Time
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% -- Interfaces ------------------------------------------------------
    class VendingService {
      <<interface>>
      +SelectProduct(selection Selection) TransactionSnapshot
      +InsertCash(unit CashUnit) TransactionSnapshot
      +SwipeCard(cardToken string) TransactionSnapshot
      +Cancel() TransactionSnapshot
      +RestockSlot(req RestockRequest) TransactionSnapshot
      +Snapshot() TransactionSnapshot
    }

    class InventoryStore {
      <<interface>>
      +Reserve(txID TransactionID, selection Selection) PriceQuote
      +CommitDispense(txID TransactionID) void
      +Release(txID TransactionID) void
      +Restock(req RestockRequest) void
      +Snapshot(slotID SlotID) SlotSnapshot
    }

    class ChangeBank {
      <<interface>>
      +ReserveChange(txID TransactionID, amount Money) ChangePlan
      +DispenseReserved(txID TransactionID) void
      +CommitReserved(txID TransactionID) void
      +ReleaseReserved(txID TransactionID) void
    }

    class CashEscrow {
      <<interface>>
      +Accept(txID TransactionID, unit CashUnit) void
      +ReturnAll(txID TransactionID) void
      +Commit(txID TransactionID) void
    }

    class PaymentProcessor {
      <<interface>>
      +Method() PaymentMethod
      +Authorize(txID TransactionID, amount Money, token string) PaymentID
      +Capture(paymentID PaymentID, amount Money) PaymentReceipt
      +VoidOrRefund(paymentID PaymentID, amount Money) void
    }

    class Dispenser {
      <<interface>>
      +Dispense(txID TransactionID, slotID SlotID) void
    }

    class Display {
      <<interface>>
      +ShowIdle(slots SlotSnapshot[]) void
      +ShowPrice(quote PriceQuote, paid Money) void
      +ShowPaymentProgress(quote PriceQuote, paid Money) void
      +ShowDispensing(slotID SlotID) void
      +ShowError(message string) void
      +ShowServiceMode(message string) void
    }

    class TransactionJournal {
      <<interface>>
      +Append(tx TransactionSnapshot) void
      +RestoreActive() TransactionSnapshot
      +MarkClosed(txID TransactionID) void
    }

    %% -- Concrete classes -----------------------------------------------
    class MachineController {
      -inventory InventoryStore
      -changeBank ChangeBank
      -cashEscrow CashEscrow
      -payments map~PaymentMethod,PaymentProcessor~
      -dispenser Dispenser
      -display Display
      -journal TransactionJournal
      -commands chan~MachineCommand~
      -events chan~MachineEvent~
      -safetyEvents chan~MachineEvent~
      -state TransactionSnapshot
      +SelectProduct(selection Selection) TransactionSnapshot
      +InsertCash(unit CashUnit) TransactionSnapshot
      +SwipeCard(cardToken string) TransactionSnapshot
      +Cancel() TransactionSnapshot
      +RestockSlot(req RestockRequest) TransactionSnapshot
      +Snapshot() TransactionSnapshot
      +Run() void
    }

    class InMemoryInventory {
      -slots map~SlotID,SlotRecord~
      -reservations map~TransactionID,SlotID~
      +Reserve(txID TransactionID, selection Selection) PriceQuote
      +CommitDispense(txID TransactionID) void
      +Release(txID TransactionID) void
      +Restock(req RestockRequest) void
      +Snapshot(slotID SlotID) SlotSnapshot
    }

    class BoundedChangeBank {
      -available map~Denomination,int~
      -reserved map~TransactionID,ChangePlan~
      +ReserveChange(txID TransactionID, amount Money) ChangePlan
      +DispenseReserved(txID TransactionID) void
      +CommitReserved(txID TransactionID) void
      +ReleaseReserved(txID TransactionID) void
    }

    class CardProcessor {
      -reader CardReaderAdapter
      +Method() PaymentMethod
      +Authorize(txID TransactionID, amount Money, token string) PaymentID
      +Capture(paymentID PaymentID, amount Money) PaymentReceipt
      +VoidOrRefund(paymentID PaymentID, amount Money) void
    }

    class CashProcessor {
      -escrow CashEscrow
      +Method() PaymentMethod
      +Authorize(txID TransactionID, amount Money, token string) PaymentID
      +Capture(paymentID PaymentID, amount Money) PaymentReceipt
      +VoidOrRefund(paymentID PaymentID, amount Money) void
    }

    class CoilDispenser {
      -motor MotorAdapter
      -dropSensor DropSensorAdapter
      +Dispense(txID TransactionID, slotID SlotID) void
    }

    class LCDDisplay {
      +ShowIdle(slots SlotSnapshot[]) void
      +ShowPrice(quote PriceQuote, paid Money) void
      +ShowPaymentProgress(quote PriceQuote, paid Money) void
      +ShowDispensing(slotID SlotID) void
      +ShowError(message string) void
      +ShowServiceMode(message string) void
    }

    class AppendOnlyJournal {
      -path string
      +Append(tx TransactionSnapshot) void
      +RestoreActive() TransactionSnapshot
      +MarkClosed(txID TransactionID) void
    }

    %% -- Value types -----------------------------------------------------
    class TransactionSnapshot {
      +ID TransactionID
      +State MachineState
      +PaymentState PaymentState
      +DispenseState DispenseState
      +Selection Selection
      +Quote PriceQuote
      +Paid Money
      +ChangeDue Money
      +FailureReason string
    }

    class PriceQuote {
      +ProductID ProductID
      +SlotID SlotID
      +Price Money
      +QuotedAt time.Time
    }

    class ChangePlan {
      +Amount Money
      +Units map~Denomination,int~
    }

    class SlotSnapshot {
      +ID SlotID
      +Product Product
      +Quantity int
      +Reserved int
      +Capacity int
      +Status SlotStatus
    }

    class MachineCommand {
      +Type CommandType
      +Selection Selection
      +Cash CashUnit
      +CardToken string
      +Reply chan~CommandResult~
    }

    class MachineEvent {
      +Type EventType
      +TxID TransactionID
      +SlotID SlotID
      +PaymentID PaymentID
      +Cash CashUnit
      +Error string
    }

    %% -- Realizations ----------------------------------------------------
    MachineController ..|> VendingService
    InMemoryInventory ..|> InventoryStore
    BoundedChangeBank ..|> ChangeBank
    CardProcessor ..|> PaymentProcessor
    CashProcessor ..|> PaymentProcessor
    CoilDispenser ..|> Dispenser
    LCDDisplay ..|> Display
    AppendOnlyJournal ..|> TransactionJournal

    %% -- Aggregations and associations ----------------------------------
    MachineController "1" o-- "1" InventoryStore : inventory
    MachineController "1" o-- "1" ChangeBank : change
    MachineController "1" o-- "1" CashEscrow : escrow
    MachineController "1" o-- "*" PaymentProcessor : payments
    MachineController "1" o-- "1" Dispenser : dispenser
    MachineController "1" o-- "1" Display : display
    MachineController "1" o-- "1" TransactionJournal : journal
    MachineController "1" --> "0..1" TransactionSnapshot : current
    InMemoryInventory "1" --> "*" SlotSnapshot : slots
    BoundedChangeBank "1" --> "*" ChangePlan : reservations

    %% -- Dependencies ----------------------------------------------------
    MachineController ..> MachineCommand : consumes
    MachineController ..> MachineEvent : consumes
    MachineController ..> PriceQuote : creates
    MachineController ..> ChangePlan : reserves
```

---

## Conceptual Foundation: Transactional FSM

A vending machine should be modeled as a transactional finite state machine:

1. **Finite states** - the active transaction is in exactly one state, such as
   `Idle`, `AwaitingPayment`, `Dispensing`, or `Refunding`.
2. **Guarded transitions** - an event can move the FSM only when its guard is true,
   such as "payment is enough" or "item-drop sensor fired for the current slot".
3. **Ordered side effects** - journal and state changes happen before external
   effects when recovery depends on them; hardware calls happen outside locks.

The naive alternative is boolean flags:

```go
hasSelection := true
hasPaid := true
isDispensing := true
needsRefund := true
```

Those flags can represent impossible combinations, for example paid and refunding
while also accepting new cash. An FSM makes illegal combinations unrepresentable.

In Go, the controller is usually one goroutine with two channels:

```text
UI/Admin commands ---> commands chan ---> MachineController event loop
Hardware callbacks -> events chan ----/
```

The event loop is the sole writer of active transaction state. External readers get
snapshots copied under a small read lock.

---

## External Inputs to the System

| Physical signal or callback | Software event or command | Why it matters |
|---|---|---|
| Customer presses slot button | `CmdSelectProduct` | Starts a transaction and reserves one item. |
| Coin/bill validator accepts unit | `EventCashValidated` or `CmdInsertCash` | Adds to escrow only if the controller allows that unit. |
| Cash validator rejects unit | `EventCashRejected` | Display can explain invalid denomination or unreadable bill. |
| Card reader returns auth success | `EventCardAuthorized` | Moves from `AuthorizingPayment` to `ReadyToDispense`. |
| Card reader returns decline | `EventCardDeclined` | Leaves selection intact and asks for another payment method. |
| Motor command started | internal event | Moves dispense sub-FSM to commanded state. |
| Drop sensor detects item | `EventItemDetected` | Commits inventory and captures payment. |
| Dispense timeout | `EventDispenseTimeout` | Retries if budget remains; otherwise refunds and marks slot jammed. |
| Motor current spike | `EventMotorJammed` | Immediate failure, refund, and slot disabled. |
| Change tray sensor confirms return | `EventChangeDispensed` | Completes cash transaction. |
| Service door opened | `EventDoorOpened` | Enters service mode; blocks customer commands. |
| Service door closed | `EventDoorClosed` | Allows admin to exit service mode after health checks. |

The adapters translate vendor APIs into this narrow event vocabulary. The core FSM
never calls a card-reader SDK directly and never parses raw motor error codes.

```go
// Hardware adapters publish MachineEvent values. The controller validates whether
// the event applies to the active transaction before changing state.
type EventPublisher interface {
    PublishEvent(ctx context.Context, event MachineEvent) error
}
```

---

## Main Transaction State Machine

```mermaid
stateDiagram-v2
    [*] --> Idle

    Idle --> AwaitingPayment: CmdSelectProduct [slot active and qty > reserved] / reserve inventory, snapshot quote
    Idle --> ServiceMode: EventDoorOpened / block customer commands
    Idle --> Faulted: healthCheckFailed / show out-of-service

    AwaitingPayment --> AwaitingPayment: EventCashValidated [paid + unit < price] / accept into escrow, update paid
    AwaitingPayment --> ReadyToDispense: EventCashValidated [paid + unit == price] / accept escrow
    AwaitingPayment --> ReadyToDispense: EventCashValidated [paid + unit > price and change reserved] / accept escrow, reserve change
    AwaitingPayment --> AwaitingPayment: EventCashValidated [paid + unit > price and no change] / reject unit
    AwaitingPayment --> AuthorizingPayment: CmdSwipeCard / request authorization
    AwaitingPayment --> Refunding: CmdCancel [cash inserted] / return escrow, release inventory
    AwaitingPayment --> Idle: CmdCancel [no cash inserted] / release inventory
    AwaitingPayment --> ServiceMode: EventDoorOpened / refund if needed, release inventory

    AuthorizingPayment --> ReadyToDispense: EventCardAuthorized / store payment authorization
    AuthorizingPayment --> AwaitingPayment: EventCardDeclined / show decline
    AuthorizingPayment --> Refunding: CmdCancel / void auth if present, release inventory

    ReadyToDispense --> Dispensing: beginDispense / send motor command
    Dispensing --> ReturningChange: EventItemDetected [cash overpaid] / commit inventory, commit escrow, dispense reserved change
    Dispensing --> Completed: EventItemDetected [card or exact cash] / commit inventory, capture payment
    Dispensing --> Dispensing: EventDispenseTimeout [retry budget remains] / retry motor
    Dispensing --> Refunding: EventDispenseTimeout [retry budget exhausted] / mark slot jammed, release inventory, refund
    Dispensing --> Refunding: EventMotorJammed / mark slot jammed, release inventory, refund

    ReturningChange --> Completed: EventChangeDispensed / commit change reservation
    ReturningChange --> Faulted: changeReturnFailed / stop accepting customers, require service

    Refunding --> Idle: EventRefundCompleted / close transaction
    Refunding --> Faulted: refundFailed / require service intervention

    Completed --> Idle: cleanup / close journal record, show idle
    ServiceMode --> Idle: CmdExitServiceMode [door closed and health ok] / refresh inventory display
    Faulted --> ServiceMode: CmdEnterServiceMode / allow technician workflow
```

The transition order is deliberate. Inventory is reserved at selection, but it is
not committed until `EventItemDetected`. Card payment is authorized before dispense,
but captured only after confirmed delivery. Cash is held in escrow until delivery.

---

## Dispense Lifecycle

The dispenser is the most failure-prone sub-component because it bridges software
intent and physical uncertainty. A motor can spin without dropping an item, the
drop sensor can miss an item, the item can wedge in the coil, and the controller can
timeout while the customer has already paid.

```mermaid
stateDiagram-v2
    [*] --> NotStarted
    NotStarted --> Commanded: Dispense(txID, slotID) / start motor, start timer
    Commanded --> Delivered: ItemDetected [matching txID and slotID] / stop motor, publish delivered
    Commanded --> Retrying: Timeout [attempt < maxRetries] / stop motor, increment attempt
    Retrying --> Commanded: retry / start motor, restart timer
    Commanded --> Failed: Timeout [attempt == maxRetries] / stop motor, mark slot jammed
    Commanded --> Failed: MotorJammed / stop motor, mark slot jammed
    Delivered --> [*]
    Failed --> [*]
```

Normal path:

```text
[ReadyToDispense]
  -- beginDispense / journal state, display "dispensing"
  v
[DispenseCommanded]
  -- motorStarted / timer=5s
  v
[WaitingForDropSensor]
  -- EventItemDetected / stop motor
  v
[Delivered]
  -- commit inventory, capture/commit payment
  v
[Completed or ReturningChange]
```

Error and retry sequence:

```text
attempt=1, timer fires -> stop motor, attempt=2, retry
attempt=2, timer fires -> stop motor, attempt=3, retry
attempt=3, motor current spike -> mark slot jammed, release reservation, refund
attempt=3, timer fires -> mark slot jammed, release reservation, refund
```

Tuning knobs:

| Knob | Too low | Too high |
|---|---|---|
| `dispenseTimeout` | False failures for slow motors or heavy items. | Customer waits too long before refund. |
| `maxRetries` | Good items are abandoned after transient sensor misses. | Machine may grind a jammed coil and damage hardware. |
| `sensorDebounce` | Duplicate sensor events can double-complete a transaction. | Real item-drop events can be ignored. |

The parent transaction snapshot includes `DispenseState` and `FailureReason`. The
controller uses those fields to decide whether to capture payment, refund, or enter
service mode.

---

## Why Not a Simple Approach?

### Naive Approach 1: Decrement Inventory at Selection

Input:

```text
slot A1 quantity = 1
customer selects A1
customer cancels before payment
```

Naive flow:

```text
select A1       -> quantity becomes 0
cancel          -> transaction ends
next customer   -> sees sold out
```

The machine lost a salable item without dispensing it. The correct model separates
**reserved** from **committed** inventory:

```text
select A1       -> quantity=1, reserved=1, salable=0
cancel          -> quantity=1, reserved=0, salable=1
item detected   -> quantity=0, reserved=0, salable=0
```

### Naive Approach 2: Accept Overpayment Before Proving Change

Input:

```text
price = 125 cents
customer inserts 200 cents
change due = 75 cents
change bank = 10c x 2, 5c x 0, 25c x 0
```

Naive flow:

```text
accept 200      -> paid=200
try change 75   -> impossible
dispense?       -> unfair, customer loses 75
refund?         -> may not be able to return exact inserted units unless escrow exists
```

The correct controller asks the change bank to reserve change atomically before it
accepts the overpaying unit into escrow. If no plan exists, the unit is rejected or
returned immediately.

### Naive Approach 3: Greedy Change With Bounded Coins

Input:

```text
change due = 30
available = 25c x 1, 10c x 3, 1c x 0
```

Greedy by largest denomination:

```text
take 25 -> remaining 5
no 5c or 1c coins
fail
```

But a valid answer exists:

```text
10 + 10 + 10 = 30
```

A real vending machine has bounded denomination inventory. Greedy is safe only for
some canonical coin systems with unlimited coins. The safer interview answer is a
bounded dynamic-programming change planner.

---

## Chosen Algorithm: Bounded Change-Making

The change bank must answer one question atomically:

> Can I reserve a concrete set of physical coins for this transaction's change?

The answer is not a boolean. It must return the exact units and reserve them before
another transaction or admin action can consume them.

### Visualized

Example:

```text
change due = 30
available:
  25c: 1
  10c: 3
   1c: 0
```

Reachable amounts after each denomination:

```text
start:
  reachable = {0}

after 25c x 1:
  reachable = {0, 25}

after 10c x 3:
  from 0:  10, 20, 30
  from 25: 35, 45, 55

  reachable = {0, 10, 20, 25, 30, 35, 45, 55}
                         ^^
                         target found with 10 + 10 + 10
```

The geometric intuition: build every reachable amount using at most the physical
coin counts available, then choose the target plan if it exists.

### Code

```go
var (
    ErrNoChangeAvailable = errors.New("no exact change available")
    ErrDuplicateReserve  = errors.New("change already reserved for transaction")
)

type boundedChangeBank struct {
    mu        sync.Mutex
    currency  string
    available map[Denomination]int
    reserved  map[TransactionID]ChangePlan
}

func (b *boundedChangeBank) ReserveChange(
    ctx context.Context,
    txID TransactionID,
    amount Money,
) (ChangePlan, error) {
    if amount.Cents == 0 {
        return ChangePlan{Amount: amount, Units: map[Denomination]int{}}, nil
    }
    if amount.Currency != b.currency {
        return ChangePlan{}, ErrNoChangeAvailable
    }

    b.mu.Lock()
    defer b.mu.Unlock()

    if _, exists := b.reserved[txID]; exists {
        return ChangePlan{}, ErrDuplicateReserve
    }

    plan, err := b.planLocked(amount)
    if err != nil {
        return ChangePlan{}, err
    }

    // Reserve while still holding the lock. A later dispense can fail and release
    // this reservation, but no other transaction can take these coins meanwhile.
    for denom, count := range plan.Units {
        b.available[denom] -= count
    }
    b.reserved[txID] = plan
    return plan, nil
}

func (b *boundedChangeBank) planLocked(amount Money) (ChangePlan, error) {
    target := int(amount.Cents)
    dp := make([]map[Denomination]int, target+1)
    dp[0] = map[Denomination]int{}

    for denom, count := range b.available {
        value := int(denom)
        next := clonePlans(dp)

        for current := 0; current <= target; current++ {
            if dp[current] == nil {
                continue
            }
            for used := 1; used <= count; used++ {
                candidate := current + used*value
                if candidate > target {
                    break
                }
                if next[candidate] != nil {
                    continue
                }

                plan := clonePlan(dp[current])
                plan[denom] += used
                next[candidate] = plan
            }
        }

        dp = next
    }

    if dp[target] == nil {
        return ChangePlan{}, ErrNoChangeAvailable
    }
    return ChangePlan{Amount: amount, Units: dp[target]}, nil
}

func clonePlans(src []map[Denomination]int) []map[Denomination]int {
    dst := make([]map[Denomination]int, len(src))
    for i, plan := range src {
        if plan != nil {
            dst[i] = clonePlan(plan)
        }
    }
    return dst
}

func clonePlan(src map[Denomination]int) map[Denomination]int {
    dst := make(map[Denomination]int, len(src))
    for denom, count := range src {
        dst[denom] = count
    }
    return dst
}
```

Complexity is acceptable for a physical machine. If max change is $20 and cents are
the unit, the DP table has 2000 entries. If the machine supports many currencies or
large values, switch to denomination-normalized units or binary-split bounded
knapsack.

---

## Communication Protocol

The controller accepts commands from UI/admin code and events from hardware/payment
adapters. Customer-facing commands are non-blocking so a stuck controller does not
freeze the UI thread. Safety events get a separate small priority channel.

```go
type controller struct {
    commands     chan MachineCommand // buffered: 64 UI/admin commands
    events       chan MachineEvent   // buffered: 128 hardware/payment callbacks
    safetyEvents chan MachineEvent   // buffered: 8 door-open, motor-jam, hard faults

    snapshotMu sync.RWMutex
    snapshot   TransactionSnapshot

    state activeTransaction // written only by Run's goroutine
}

func newController(...) *controller {
    return &controller{
        commands:     make(chan MachineCommand, 64),
        events:       make(chan MachineEvent, 128),
        safetyEvents: make(chan MachineEvent, 8),
    }
}
```

Exact non-blocking send:

```go
var ErrControllerBusy = errors.New("controller command queue is full")

func (c *controller) submit(
    ctx context.Context,
    cmd MachineCommand,
) (TransactionSnapshot, error) {
    cmd.Reply = make(chan CommandResult, 1)

    select {
    case c.commands <- cmd:
    default:
        return c.Snapshot(), ErrControllerBusy
    }

    select {
    case result := <-cmd.Reply:
        return result.Snapshot, result.Err
    case <-ctx.Done():
        return c.Snapshot(), ctx.Err()
    }
}
```

Receiver run loop:

```go
func (c *controller) Run(ctx context.Context) {
    for {
        // Safety events get priority without starving normal events forever.
        select {
        case event := <-c.safetyEvents:
            c.handleEvent(ctx, event)
            continue
        default:
        }

        select {
        case cmd := <-c.commands:
            result := c.handleCommand(ctx, cmd)
            if cmd.Reply != nil {
                cmd.Reply <- result
            }
        case event := <-c.events:
            c.handleEvent(ctx, event)
        case event := <-c.safetyEvents:
            c.handleEvent(ctx, event)
        case <-ctx.Done():
            return
        }
    }
}
```

Command handler rule: mutate in-memory state and append a journal record before
triggering external I/O. Do not hold `snapshotMu` while calling hardware.

```go
func (c *controller) handleSelect(
    ctx context.Context,
    cmd MachineCommand,
) CommandResult {
    if c.state.machineState != StateIdle {
        return CommandResult{Snapshot: c.Snapshot(), Err: ErrTransactionInProgress}
    }

    txID := newTransactionID()
    quote, err := c.inventory.Reserve(ctx, txID, cmd.Selection)
    if err != nil {
        return CommandResult{Snapshot: c.Snapshot(), Err: err}
    }

    c.state = activeTransaction{
        id:            txID,
        machineState:  StateAwaitingPayment,
        paymentState:  PaymentNone,
        dispenseState: DispenseNotStarted,
        selection:     cmd.Selection,
        quote:         quote,
        paid:          Money{Currency: quote.Price.Currency},
    }

    snap := c.state.snapshot(c.clock.Now())
    _ = c.journal.Append(ctx, snap)
    c.publishSnapshot(snap)

    // External I/O after state mutation and journaling.
    c.display.ShowPrice(ctx, quote, snap.Paid)
    return CommandResult{Snapshot: snap}
}
```

Why not a shared mutex around everything? A vending machine is not high-throughput,
but hardware callbacks are timing-sensitive. Holding one global lock while calling
a card provider, motor driver, display, or journal risks deadlock and long UI
pauses. The event loop gives a stronger invariant: active transaction state is
written by exactly one goroutine.

---

## Payment and Dispense Flow

Cash and card use different payment mechanics, but the controller normalizes them
into the same transaction contract:

1. Reserve item.
2. Satisfy payment.
3. Dispense item.
4. Commit inventory.
5. Capture or commit payment.
6. Return change if needed.
7. Close transaction.

### Cash Flow

```mermaid
sequenceDiagram
    participant UI
    participant Controller
    participant Inventory
    participant Escrow
    participant ChangeBank
    participant Dispenser

    UI->>Controller: SelectProduct(A1)
    Controller->>Inventory: Reserve(tx, A1)
    Inventory-->>Controller: PriceQuote(125)
    UI->>Controller: InsertCash(200)
    Controller->>ChangeBank: ReserveChange(tx, 75)
    ChangeBank-->>Controller: ChangePlan
    Controller->>Escrow: Accept(tx, 200)
    Controller->>Dispenser: Dispense(tx, A1)
    Dispenser-->>Controller: EventItemDetected
    Controller->>Inventory: CommitDispense(tx)
    Controller->>Escrow: Commit(tx)
    Controller->>ChangeBank: DispenseReserved(tx)
    ChangeBank-->>Controller: EventChangeDispensed
    Controller->>ChangeBank: CommitReserved(tx)
```

If `ReserveChange` fails, the controller rejects the overpaying cash unit and
stays in `AwaitingPayment`.

### Card Flow

```mermaid
sequenceDiagram
    participant UI
    participant Controller
    participant Inventory
    participant Card
    participant Dispenser

    UI->>Controller: SelectProduct(A1)
    Controller->>Inventory: Reserve(tx, A1)
    Inventory-->>Controller: PriceQuote(125)
    UI->>Controller: SwipeCard(token)
    Controller->>Card: Authorize(tx, 125, token)
    Card-->>Controller: EventCardAuthorized(paymentID)
    Controller->>Dispenser: Dispense(tx, A1)
    Dispenser-->>Controller: EventItemDetected
    Controller->>Inventory: CommitDispense(tx)
    Controller->>Card: Capture(paymentID, 125)
```

If the dispenser fails after card authorization, the controller releases inventory
and voids the authorization. If capture fails after item delivery, the transaction
is operationally complete but financially unresolved; the journal keeps it for
retry and reconciliation.

---

## Notification and Output Flow

The display is a passive output sink. It never decides state.

| Controller state | Display behavior |
|---|---|
| `Idle` | Show product grid, prices, sold-out badges, exact-change/card status. |
| `AwaitingPayment` | Show selected item, price, paid amount, remaining amount. |
| `AuthorizingPayment` | Show card authorization progress and cancel availability. |
| `ReadyToDispense` | Brief "processing" state; customers should not be allowed to add cash. |
| `Dispensing` | Show dispensing progress and selected slot. |
| `ReturningChange` | Show change amount and wait for tray confirmation. |
| `Refunding` | Show refund progress and do not accept new selection. |
| `ServiceMode` | Show unavailable message; admin UI may show inventory details. |
| `Faulted` | Show out-of-service and technician code. |

This separation matters in interviews: UI should reflect the FSM, not be the FSM.

---

## Concurrency Model

```text
Touch UI goroutine       Admin goroutine        Hardware adapter goroutines
       |                       |                         |
       | MachineCommand        | MachineCommand          | MachineEvent
       v                       v                         v
    commands chan (64) ------------------------------> events chan (128)
                    \                                  /
                     \                                /
                      v                              v
                 MachineController.Run single writer goroutine
                              |
                              | immutable copy
                              v
                    TransactionSnapshot under RWMutex
                              |
                              v
                    UI polling, metrics, tests
```

Ownership invariant:

```text
activeTransaction is written by exactly one goroutine: MachineController.Run.
InventoryStore owns slot mutation behind its own lock.
ChangeBank owns denomination mutation behind its own lock.
Hardware adapters own physical retries but not business state.
```

Rejected global-mutex approach:

```text
UI thread holds lock -> calls card reader -> waits 3s
drop sensor callback wants lock -> blocked
cancel button wants lock -> blocked
machine appears frozen
```

Even with low event volume, the worst-case lock duration would be the slowest
external dependency. The event loop keeps business-state mutation short and
serial, and pushes slow work through explicit commands and callbacks.

---

## Key Design Decisions and Rejected Alternatives

### Inventory Commit Point

**Chosen:** reserve inventory at selection and commit only after item-drop
confirmation.

**Rejected: decrement at selection.** Cancel or payment failure creates phantom
stock loss unless every path restores quantity perfectly.

**Rejected: decrement at motor start.** Motor start does not prove delivery; jams
would charge the customer and lose stock.

### Payment Commit Point

**Chosen:** authorize card before dispense, capture after confirmed delivery; hold
cash in escrow until confirmed delivery.

**Rejected: capture card before dispensing.** A jam then requires refund and creates
customer trust and reconciliation work.

**Rejected: dispense before authorization.** The machine can give away items when
authorization fails or times out.

### Change Handling

**Chosen:** reserve a concrete change plan atomically before accepting overpayment.

**Rejected: call `CanMakeChange` then later `DispenseChange`.** Another operation
could consume the same coins between check and use.

**Rejected: greedy change.** Bounded coin inventory can make greedy fail even when a
valid plan exists.

### State Ownership

**Chosen:** a controller event loop is the sole writer of active transaction state.

**Rejected: every adapter mutates transaction state through a shared mutex.** Slow
hardware calls and callbacks create lock contention, deadlock risk, and illegal
interleavings.

### Service Mode

**Chosen:** service-door events force service mode and block customer commands until
health checks pass.

**Rejected: allow restock during active transaction.** Admin quantity changes can
overwrite reservations or re-enable a jammed slot mid-dispense.

### Recovery

**Chosen:** journal critical state transitions and recover active transactions on
restart.

**Rejected: in-memory only.** A crash after card authorization but before dispense
would leave inventory reserved and payment unresolved.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Customer selects the last item and then cancels. | `InventoryStore.Release(txID)` clears the reservation; quantity remains unchanged. |
| Customer inserts an overpaying bill but no change plan exists. | Controller does not accept the unit into escrow; it rejects or immediately returns that unit. |
| Cash inserted equals price exactly. | No change reservation needed; transition directly to `ReadyToDispense`. |
| Card is authorized, then dispenser jams. | Release inventory reservation, mark slot jammed, void authorization, show refund/error path. |
| Item drops after timeout refund started. | Event carries `txID` and `slotID`; controller ignores stale events unless they match the active dispense state. Recovery journal flags the case for service review. |
| Capture fails after item delivered. | Inventory stays committed; journal records financial capture pending for retry/reconciliation. Do not try to pull the item back. |
| Duplicate `EventItemDetected` arrives from sensor bounce. | Dispense sub-FSM accepts the first matching event only; later duplicates are ignored because state is no longer `Dispensing`. |
| Door opens during payment. | Enter service mode, stop accepting input, refund cash or void card auth, release inventory. |
| Admin restocks a jammed slot. | Allowed only in service mode; restock updates quantity and explicitly sets `SlotStatus`. |
| Machine has products but card reader and change bank are both unavailable. | Health check enters `Faulted` or exact-change-only mode depending on policy. |
| Two UI taps arrive quickly for different slots. | Commands are serialized; once first selection moves state from `Idle`, second receives `ErrTransactionInProgress`. |
| Power loss after cash accepted but before dispense. | Journal plus escrow state determine whether to refund escrow or resume transaction; inventory was only reserved, not committed. |

---

## Extension Points

| Extension | What changes |
|---|---|
| Multi-item cart | Replace single `Selection` with `CartLine[]`, make `InventoryStore.Reserve` reserve multiple slots atomically, keep payment and dispenser interfaces unchanged. |
| Exact-change-only machine | Inject a `ChangeBank` that only accepts zero change due; controller flow remains unchanged. |
| Mobile wallet | Add another `PaymentProcessor`; no inventory or dispenser changes. |
| Promotions or coupons | Add `PricingPolicy` before `PriceQuote`; quote snapshot still protects active transactions from price changes. |
| Remote telemetry | Add observer subscribed to snapshots/events; it must not mutate FSM state. |
| Temperature-sensitive products | Add `HealthPolicy` that can mark slots unavailable based on sensor events; inventory reservation rules remain the same. |
| Multi-currency support | Add currency to product prices and denomination inventory; `ChangeBank` rejects cross-currency change plans. |
| Offline card mode | Add a card processor with risk limits and deferred capture; transaction ordering remains authorize-like before dispense. |

---

## Staff-Level Summary

```text
Customer/Admin/Hardware input
        |
        v
MachineController facade + command/event loop
        |        patterns: Facade, Command, FSM, Snapshot
        |
        +--> InventoryStore
        |       patterns: Repository, Reservation
        |
        +--> PaymentProcessor + CashEscrow + ChangeBank
        |       patterns: Strategy, Adapter, Bounded DP
        |
        +--> Dispenser + Display
                patterns: Adapter, Observer
```

Invariants to say clearly in the interview:

1. Active transaction state is written by exactly one controller goroutine.
2. Inventory is reserved at selection and committed only after confirmed item
   delivery.
3. Card payment is authorized before dispense and captured only after delivery.
4. Cash overpayment is accepted only after a concrete change plan is reserved.
5. Every dispense command has one terminal outcome: delivered, failed, jammed, or
   unknown requiring service.
6. Hardware adapters publish typed events; they never own business state.

If the interviewer pushes for code, start with the FSM, then inventory reservation,
then bounded change-making. If they push for production readiness, talk about the
journal, idempotent payment capture, stale hardware events, and service-mode
recovery.

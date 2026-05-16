# LLD Note Instructions

Instructions for creating and maintaining Low-Level Design notes in this folder.
These complement the root `AGENTS.md` and take precedence for LLD topics.

---

## What Counts as LLD (vs HLD)

**LLD** is about software internals: domain model, interfaces, types, algorithms in
code, state machines, concurrency ownership, and design patterns. The right question
is "how is this implemented?" not "how does the system scale?"

**HLD** is about distributed architecture: services, APIs between them, data stores,
message queues, scale estimation, availability trade-offs. It belongs in
`markdown/system-design/`.

Common confusion: problems stated as "design an X" are almost always LLD when X is
a self-contained object or control system (elevator, parking lot, ATM, vending
machine, chess game, library system). They are HLD when X is a distributed platform
(rate limiter at scale, URL shortener, notification service, ride-sharing backend).
When in doubt, ask: does the answer need a database choice, a message queue, or a
capacity estimate? If yes, it is HLD. If the answer needs interfaces, a state
machine, and a scheduling algorithm, it is LLD.

---

## Canonical Section Order

Every LLD note should follow this reading arc. Sections may be combined or split
further, but this sequence must be preserved — it mirrors the mental order an
interviewer expects.

```
1.  Interview Positioning
2.  What Are We Designing?
3.  Clarifying Questions
4.  How We Derive the Entities
5.  Design Patterns Used (and Why)
    └── SOLID in This Design
6.  Core Types
    ├── Primitives and Enums
    ├── Value Types (immutable)
    └── Interfaces
7.  Entity and Communication Diagram   ← class diagram immediately after types
8.  Conceptual foundations needed before behaviour
    (e.g. "What Is a Finite State Machine", "What Is an Event Loop")
9.  External inputs to the system
    (e.g. Sensors, Hardware Adapters, Event Sources)
10. Core state machine or behaviour diagram
11. Sub-component lifecycle
    (e.g. Door State, Transaction State — anything with its own retry/timer logic)
12. Why Not a Simple/Naive Approach?   ← algorithm motivation before algorithm
13. Chosen Algorithm — Visualised      ← all cases drawn before any code
14. Chosen Algorithm — Code
15. Communication Protocol             ← how components talk across goroutine/thread boundaries
16. Notification / Output Flow         ← how the system tells the outside world
17. Concurrency Model
18. Key Design Decisions and Rejected Alternatives
19. Edge Cases the Interviewer Will Probe
20. Extension Points
21. Staff-Level Summary
```

---

## Section-by-Section Rules

### Interview Positioning

Open with what the interviewer is *actually* testing — not what the problem appears
to be about on the surface. Name the real dimensions (state management, concurrency,
algorithm selection). State the staff-level signal in one sentence: what separates a
shallow answer from a rigorous one.

### Clarifying Questions

Use a two-column table: `Question | What it changes`. The second column must be
concrete — it should say what design decision pivots on that answer, not just "it
matters". End with a clear **Assumptions** line so the reader knows exactly what the
rest of the note assumes.

### How We Derive the Entities

Always show the entity derivation, not just the final list. Use three steps:

1. List every noun from the problem statement verbatim.
2. Filter: a table with columns `Noun | Keep? | Reason`. Reason must explain what
   the entity *does* in software, or why hardware/physics entities collapse to events.
3. Assign a single sentence responsibility to each surviving entity.

The filter step is where the staff-level thinking shows. Collapsing "Button" to a
`HallCall` event, or "Motor" to a hardware interface boundary, signals that the
candidate models software intent, not physical reality.

### Design Patterns

Table: `Pattern | Where | Why it fits`. The "Why" column must justify the pattern
for *this* problem, not restate the pattern definition. If the pattern solves a
specific hazard (e.g. Command pattern prevents blocking the sender while the
receiver is busy), name the hazard.

Follow the table immediately with the **SOLID** paragraph. Ground every principle in
specific types from this design — no generic statements. For each principle:

- **SRP**: name the one reason each type would change.
- **OCP**: give a concrete extension scenario that requires zero changes to existing
  code.
- **LSP**: state the substitutability contract — what every implementation of each
  interface must guarantee.
- **ISP**: identify any interface that is at risk of growing and should be split.
  This signals awareness of future maintenance cost.
- **DIP**: confirm that no high-level type calls `new()` on a low-level type inside
  business logic. All wiring happens at construction time.

### Core Types

Show Go types in this order: primitives and enums, then value/immutable types, then
interfaces. Add a one-line comment to each interface explaining who calls it and who
implements it. Value types should be clearly marked as immutable in the comment — it
sets up the snapshot pattern explanation later. Do not mix concrete struct fields
into the interfaces section.

### Entity and Communication Diagram (Class Diagram)

The class diagram must be UML-compliant Mermaid. Rules:

- Interfaces carry `<<interface>>` stereotype.
- Concrete classes that implement an interface must show both their private fields
  *and* the public methods they implement (not just internals).
- Value/immutable types appear as plain classes with all-public fields.
- Relationship types must be precise:
  - `..|>` realization: class implements interface.
  - `o--` aggregation with multiplicity: injected dependency, independent lifecycle.
  - `*--` composition: owner creates and destroys the contained object.
  - `-->` association: holds a reference as a field, neither of the above.
  - `..>` dependency: used only as a parameter or return value, not held as a field.
- Generic types use `~T~` notation (renders as `<T>`): `chan~SensorEvent~`.
- Multiplicity is required on aggregation/association ends: `"1"`, `"*"`, `"0..1"`.
- Return types on all methods: use `void` for Go functions that return nothing.
- Group the diagram with `%% ── Section name ─` comments: interfaces, concrete
  classes, value types, realizations, aggregations, dependencies.

Place the class diagram immediately after the interfaces — it acts as the canonical
reference for the rest of the note. Do not move it later in the document.

### Conceptual Foundations

Before using a concept (FSM, event loop, CRDT, etc.), dedicate a short section to
explaining what it is and why it is the right tool. Include:

- The definition (3 properties, not a dictionary entry).
- A "why not the naive alternative" contrast (flags vs. FSM, polling vs. event loop).
- The implementation pattern in Go (the goroutine event loop, the select, the
  channel structure).

This prevents the interviewer having to ask "so how does the FSM actually run?".

### External Inputs

When the system has a hardware or external boundary (sensors, network, file system),
dedicate a section to how that boundary is modelled:

- A table mapping physical signals to typed software events.
- The event struct with all fields and field-level comments.
- The adapter pattern: an interface that the production implementation wraps and
  that tests replace with an in-memory fake.
- A short prose paragraph on how the adapter feeds the core FSM — no details of the
  FSM itself yet, just the channel flow.

### State Machine Diagram

Use `stateDiagram-v2` Mermaid. Every state must appear. Every transition must carry:
- the triggering event,
- a guard condition in square brackets if the transition is conditional,
- a side effect after `/` if there is one.

Include all failure states (Fault, FireService, etc.) and show how they are reached
and exited. For complex sub-components (e.g. door), draw a separate sub-state
machine in its own section rather than cramming it into the main diagram.

### Sub-Component Lifecycle

For any component with its own state, timer, retry budget, or error escalation path,
write a dedicated section with:

1. An opening paragraph naming *why* this sub-component is the most fault-prone or
   complex part of the system (context before mechanics).
2. Its own Mermaid state diagram — separate from the parent FSM.
3. A normal-path walk-through using an annotated ASCII box diagram. Each box is a
   state; transitions are labelled with the event name; side effects are listed
   inline (commands sent, timers started, display updates fired).
4. An error / retry sequence — show the counter incrementing step by step, show the
   threshold being crossed, show the escalation to Fault. One line per event.
5. Any configurable tuning knobs (timer duration, retry budget) with their too-low
   and too-high consequences.
6. How the sub-component's state appears in the parent's snapshot and how the
   coordinator (Dispatcher, Controller) uses it.

### Why Not the Naive Approach?

Before presenting the chosen algorithm, reject the obvious alternatives with
evidence — not opinion. Use ASCII diagrams to show exactly why the naive approach
fails on a concrete input sequence:

- Show the input.
- Show what the naive approach does (step by step, with floor numbers).
- Count the wasted work (floors traveled, time wasted).
- Repeat for each rejected alternative.

The chosen algorithm then inherits its motivation from the rejections.

### Algorithm — Visualised

Draw the algorithm before writing a line of code. For algorithms with case
structure (like LOOK's four cost cases), draw each case separately:

- Label with the case name and conditions.
- Show a floor number line with annotated positions (car, call, reversal point).
- Show the formula and compute it for the specific example.
- State the geometric intuition in one sentence.

Only after all cases are drawn, write the code. The code should map directly onto
the drawn cases with case-number comments.

### Communication Protocol

When components live in separate goroutines or threads, this section is mandatory.
It must cover:

- The command type (a typed enum, not a string or interface{}).
- The channel setup (buffered size and reason for that size).
- The exact send call — show whether it is blocking or non-blocking (`select
  { default: }`), and explain why the choice was made (non-blocking to prevent the
  sender from stalling; blocking only for safety-critical commands).
- The receiver's run loop — the full `select` statement.
- The command handler — show that the lock is acquired only for state mutation and
  released before any I/O or side effects.
- A clear answer to "why not a shared mutex?" — quantified (events/sec, lock
  duration, risk of starvation or deadlock).

### Concurrency Model

Draw the goroutine boundary as an ASCII diagram showing:
- Which goroutine is the sender.
- The channel in the middle (label: buffered, capacity).
- Which goroutine is the receiver and sole writer of state.

Then contrast with the rejected global-mutex approach, quantified: events per
second, worst-case lock duration, contention risk.

State the ownership invariant explicitly: "`CarState` is written by exactly one
goroutine per car."

### Key Design Decisions and Rejected Alternatives

Each decision is its own `###` subsection. Format:

```
**Chosen:** what was chosen and why in one sentence.

**Rejected: [alternative A].** why it fails — data race / stale data /
contention / dropped events / operational hazard.

**Rejected: [alternative B].** same format.
```

Aim for 4–6 decisions. They should cover: state ownership, algorithm placement,
failure handling (re-queue vs. drop), safety-critical bypasses, and testability
(injectable strategies vs. hardcoded logic).

### Edge Cases

A two-column table: `Scenario | Handling`. The scenario column should name the
exact failure mode or race condition — not a vague category. The handling column
must name the specific code path or invariant that makes it correct. Include at
least one concurrency edge case (two callers hitting the same car simultaneously)
and one failure escalation (all cars unavailable).

### Extension Points

A two-column table: `Extension | What changes`. The "What changes" column must be
specific: which interface is replaced, which field is added, which module is
untouched. The goal is to show that the design is open for extension without
modification — a direct demonstration of OCP.

### Staff-Level Summary

Close with:

1. A short ASCII layer diagram: input → coordinator → actor → hardware/output.
   Annotate each layer with the patterns it applies.
2. A numbered list of invariants — the non-negotiable properties that must hold for
   the design to be correct. State them as the interviewer would check them:
   "X is written by exactly one Y", "Z always bypasses W", "V is never silently
   dropped". Target 4–6.

---

## Diagram Standards

| Diagram type | Mermaid syntax | When to use |
|---|---|---|
| Class diagram | `classDiagram` | Entity relationships, UML-compliant structure |
| State machine | `stateDiagram-v2` | FSM with states, transitions, guards, side effects |
| Sequence | `sequenceDiagram` | End-to-end flow across components over time |
| ASCII box flow | Plain code fence | Component lifecycle with inline side effects |
| ASCII floor line | Plain code fence | Algorithm comparison (FIFO vs LOOK, etc.) |
| Hand-authored SVG | `assets/<topic>/NN-name.svg` | Cognitive-load reducer for data-layout, before/after pointer walks, lock-scope timelines, sharding pictures — anything where colour, spatial layout, and arrows beat text |

Never use a Mermaid diagram for algorithm comparison — ASCII floor lines are far
clearer. Never use ASCII for state machines — Mermaid renders them better and is
required by the PDF pipeline.

### SVG Diagram Tip — reduce cognitive load with hand-authored SVGs

ASCII and Mermaid carry structure but not emphasis. When a section forces the
reader to hold several moving parts in their head at once — two data structures
sharing memory, a pointer walk across three states, a critical section vs. a
post-lock side effect — ship a **hand-authored SVG** alongside the prose. The
goal is not decoration; it is to externalise the working memory the reader
would otherwise spend on parsing your text.

Rules of thumb:

- **Author SVGs by hand**, not via tooling. Inline `<rect>`, `<line>`,
  `<text>`, and a small palette is enough. Hand-authored SVGs are diffable,
  searchable, lightweight, and render identically in every PDF/browser. No
  external dependencies. No image bloat.
- **Store under `assets/<topic-slug>/NN-name.svg`** — numeric prefix so the
  filesystem order matches the reading order. Mirror this in markdown
  references with `![alt](assets/<topic>/NN-name.svg)`.
- **One SVG, one idea.** If you find yourself drawing two unrelated concepts,
  split into two files. Each SVG should be summarisable in one sentence.
- **Place SVGs immediately above the prose that uses them**, not in a gallery
  at the end. The reader sees the picture, then reads the explanation that
  references it.
- **Annotate inside the SVG**, not in a caption. Labels, arrows, and
  side-callouts (e.g. "invariant: …", "rejected — deadlock") should live in
  the SVG so the picture stands alone if a reader skims.
- **Use a consistent palette** across a topic's SVGs: one colour for the
  primary data structure, one for the rejected alternative, one for the lock
  boundary, one for warnings. Consistency cuts the second-pass cognitive cost
  to near zero.
- **Show before / during / after** for any algorithm step that mutates state.
  A single "after" picture forces the reader to reconstruct the transition;
  three frames make it obvious.

Topics where an SVG almost always pays off:

- Data-layout diagrams that show **shared identity** (map + list pointing to
  the same `*Entry`, child pointers crossing levels, ring-buffer indices).
- **Pointer walks** for unlink/insert/rotate — draw the before state, the
  detached state with arrows highlighted, and the final state.
- **Lock-scope timelines** — what runs inside the critical section vs.
  outside, with the unlock point marked.
- **Sharding / partitioning** pictures — N independent boxes with the hash
  arrow making it visually obvious that no shared state exists.
- **Why-not-naive** comparisons — three small panels, each with a red
  highlight on the O(n) operation that kills it.

When in doubt: if explaining the section to a colleague would have you
reaching for a whiteboard, draw the SVG.

---

## Code Standards

- Write Go. Use idiomatic Go: typed constants over bare integers, named return
  types on interfaces, `sync.RWMutex` over `sync.Mutex` when reads dominate.
- Show real implementation code for key methods, not pseudocode. Key methods are:
  the FSM run loop, the algorithm scorer, the non-blocking send, the snapshot copy,
  and any retry logic.
- Acquire locks only for state mutation. Release before I/O, channel sends, or
  calls to other interfaces. Note this rule in a comment or prose when the lock
  scope is non-obvious.
- For methods that implement an interface, show the full signature matching the
  interface — not a shorthand.
- Error types should be named constants (`ErrCarUnavailable`, `ErrCapacityFull`),
  not `fmt.Errorf` strings.

---

## Interview Prep Framing

Every note is interview prep, not documentation. Keep this frame active:

- **Intuition before mechanics.** Explain why a pattern or algorithm exists before
  showing how it works. The interviewer is testing whether you understand the
  problem, not whether you memorised the solution.
- **Name the hazard first.** Before showing the solution to a concurrency problem,
  name the specific hazard it prevents (data race, starvation, deadlock, stale
  read). The solution is only meaningful in relation to the hazard.
- **Rejected alternatives prove depth.** An answer that considers and dismisses
  alternatives is always stronger than one that goes straight to the answer. Include
  at least one rejected alternative for every major decision.
- **Invariants are the interview deliverable.** The interviewer wants to leave the
  session knowing what guarantees the design provides. The staff-level summary's
  invariant list is what they will remember.
- **Extension points signal senior thinking.** Flagging where the design is open
  for extension (and which interface is the extension point) shows that you
  distinguish between solving today's problem and designing for tomorrow's without
  over-engineering it now.
- **ISP violations are worth flagging.** If an interface is at risk of bloating
  (e.g. `HardwareAdapter` growing to include lighting and HVAC), say so unprompted.
  It shows maintenance awareness, not just design correctness.

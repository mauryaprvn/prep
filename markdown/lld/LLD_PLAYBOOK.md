# LLD Playbook

Detailed rules for LLD notes. `AGENTS.md` in this folder routes here and holds the
section order. Each `###` under Section Rules has the exact heading text of one note
section. For a focused edit, read only that `###` block.

Most blocks end with a **Render shape** list. The reader site parses that shape into
a visual, so follow it exactly. Typora and the PDF show the same content as plain
Markdown.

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

## Section Rules

### Interview Positioning

Open with what the interviewer is *actually* testing — not what the problem appears
to be about on the surface. Name the real dimensions (state management, concurrency,
algorithm selection). State the staff-level signal in one sentence: what separates a
shallow answer from a rigorous one.

**Render shape**
- A bullet list. One graded signal in each bullet.
- Then one paragraph that starts with `**Staff signal:**`, in one sentence.
- Renders as a strip of short signal labels, the selected signal in full, and a
  staff-signal banner. A label is the bullet's text up to its first colon, full stop
  or comma, so start each bullet with a short phrase.

### What Are We Designing?

State the scope in one short paragraph: the actions the system supports and what it
leaves out.

**Render shape**
- One short paragraph.
- Optional table: `Action | What it does | Writes?`. `Writes?` is `Yes` or `No`.
- Renders as one bar split into writes and reads, each part as wide as its share of
  the actions. Pointing at an action shows what it does.

### Glossary

Put the glossary directly after `## What Are We Designing?`. Define only repeated or
ambiguous terms, in one plain sentence each. Use the exact term after that.

**Render shape**
- Table: `Term | Meaning in this design`.
- Renders as a word cloud. The size of a term shows how often the note uses it.
  Pointing at a term shows its meaning.
- Each use of the term in the note also gets a hover definition.

### Clarifying Questions

The second column must be concrete — it should say what design decision pivots on
that answer, not just "it matters". End with a clear assumptions line so the reader
knows exactly what the rest of the note assumes.

**Render shape**
- Table: `Question | What it changes`.
- Then one paragraph that starts with `**Assumptions:**`.
- Renders as numbered stops on a line, one card for the selected question, and an
  assumption strip.

### Requirements and Use Cases

Put this section after clarifying questions and before entity derivation. Include the
normal path and the boundary or failure case that changes the design. Do not
introduce types, interfaces, or patterns here.

**Render shape**
- Table: `Requirement | Primary use case | Observable result`.
- Renders as a list of requirements. The selected requirement shows its use case and
  its observable result beside the list.

### How We Derive the Entities

Always show the entity derivation, not just the final list. Use three steps:

1. List every noun from the problem statement verbatim.
2. Filter the nouns in a table. Reason must explain what the entity *does* in
   software, or why hardware/physics entities collapse to events.
3. Assign a single sentence responsibility to each surviving entity.

The filter step is where the staff-level thinking shows. Collapsing "Button" to a
`HallCall` event, or "Motor" to a hardware interface boundary, signals that the
candidate models software intent, not physical reality.

**Render shape**
- One paragraph that starts with `**Nouns:**`, then the nouns in lower case,
  separated by commas.
- Table: `Noun | Becomes | Reason`. Start each `Becomes` cell with one of these
  standard terms, then `→` and the backticked type:
  - `Entity`: has an identity and a lifecycle (DDD). Example: `` Entity → `Group` ``.
  - `Value Object`: no identity; equal when the fields are equal; immutable (DDD).
    Example: `` Value Object → `Money` ``.
  - `Interface`: behaviour behind an interface. Say in the reason whether it is a
    port (the edge: storage, notification, hardware) or a strategy (a swappable
    rule). Example: `` Interface → `Splitter` ``.
  - `Attribute`: the noun becomes a field or a role inside another type. Example:
    `` Attribute → `Expense.Paid` ``.
  - `Derived`: calculated from other data and rebuilt on demand, not a source of
    truth (UML derived attribute, CQRS read model). Example: `` Derived → `Balances` ``.
  - `Synonym`: the same thing as another noun. Merge it. Example:
    `` Synonym → `Expense` `` for "bill".
  - `Event`: an immutable record that something happened, such as a hardware
    signal (DDD domain event). Example: `` Event → `HallCall` ``.
- Give each noun its own row, so each row has one answer.
- Then the line `**Responsibilities:** each type that the design keeps, with its one
  responsibility.`, and a ```` ```text ```` block, one line for each kept type: the
  type name, two or more spaces, and one sentence of responsibility.
- Renders as a noun sorter. The first five terms are always shown as bins;
  `Synonym` and `Event` appear only when the table uses them. A click on a sorted
  noun puts it back in the pool. The responsibility block renders as a labelled
  list, and each line also shows when the reader points at that class in the class
  diagram.

### Core Types

Show Go types in this order: primitives and enums, then value/immutable types, then
interfaces, then entities. Add a one-line comment to each interface explaining who
calls it and who implements it. Value types should be clearly marked as immutable in
the comment — it sets up the snapshot pattern explanation later. Do not mix concrete
struct fields into the interfaces section.

**Render shape**
- Subsections in this order: `### Primitives and Enums`, `### Value Types`,
  `### Interfaces`, `### Entities`. Each holds Go code blocks.
- Start each interface with the comment
  `// <Name> is called by <Caller>; implemented by <Implementer>.`
- Renders as tabs.

### Entity and Communication Diagram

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

Place the class diagram directly after all Core Types. It is the reference for the
rest of the note.

**Render shape**
- Exactly one Mermaid `classDiagram`. Every type from Core Types appears in it,
  except primitives.
- Renders as a live diagram. Pointing at a class shows its links, its
  responsibility, and its patterns.

### Design Patterns Used

Put this section after the class diagram. The "Why it fits" column must justify the
pattern for *this* problem, not restate the pattern definition. If the pattern
solves a specific hazard (e.g. Command pattern prevents blocking the sender while
the receiver is busy), name the hazard.

Follow the table immediately with SOLID. Ground every principle in specific types
from this design — no generic statements:

- Single Responsibility: name the one reason each type would change.
- Open/Closed: give a concrete extension scenario that requires zero changes to
  existing code.
- Liskov Substitution: state the substitutability contract — what every
  implementation of each interface must guarantee.
- Interface Segregation: identify any interface that is at risk of growing and
  should be split. This signals awareness of future maintenance cost.
- Dependency Inversion: confirm that no high-level type calls `new()` on a
  low-level type inside business logic. All wiring happens at construction time.

**Render shape**
- Table: `Pattern | Where | Why it fits`. The `Where` cell lists backticked type
  names. One pattern can have more than one row.
- The `Pattern` cell names a pattern from
  [Design Patterns in Go](../golang/design-patterns.md), in the Go form that note
  teaches: functional options are Builder, and a `func` can be a Strategy. That
  note is the source of truth for pattern names and recognition rules. These names
  are also allowed: Factory, Repository, Value Object, Aggregate, Null Object,
  Specification, Registry and Optimistic concurrency.
- Use `State` only when it matches that note's recognition rule: each state is its
  own type, and its methods return the next state. An enum with a `switch` is a
  state machine, and the State Machine section covers it.
- Put the other concurrency patterns (Producer-consumer, Active Object, Actor, Lock
  striping, Copy-on-write) in the Concurrency Model section.
- Do not list techniques, data-structure tricks or design decisions, such as a
  sentinel node, a tombstone or an idempotency key. Explain them where the note
  uses them.
- Then `### SOLID in This Design` with five paragraphs. Start them with exactly
  `**Single Responsibility:**`, `**Open/Closed:**`, `**Liskov Substitution:**`,
  `**Interface Segregation:**`, and `**Dependency Inversion:**`.
- Renders as pattern chips linked to the diagram, and SOLID tabs that highlight the
  named types.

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

### State Machine

Draw the machine as a hand-authored SVG. Every state must appear. Every transition
must carry:

- the triggering event,
- a guard condition in square brackets if the transition is conditional,
- a side effect after `/` if there is one.

Include all failure states (Fault, FireService, etc.) and show how they are reached
and exited. For complex sub-components (e.g. door), draw a separate sub-state
machine in its own section rather than cramming it into the main diagram.

**Render shape**
- Heading: `## State Machine: <Thing>`.
- The SVG first.
- Then the table `From | Event | Guard | To | Effect`. Write `[*]` in `From` for the
  start state. Leave `Guard` or `Effect` empty when there is none. Include every
  failure transition. The table and the SVG show the same transitions.
- Renders the SVG, with the transitions table folded under it. A click opens the
  table.

### Sub-Component Lifecycle

For any component with its own state, timer, retry budget, or error escalation path,
write a dedicated section with:

1. An opening paragraph naming *why* this sub-component is the most fault-prone or
   complex part of the system (context before mechanics).
2. Its own state machine SVG and transitions table, separate from the parent FSM.
3. A normal-path walk-through using an annotated ASCII box diagram. Each box is a
   state; transitions are labelled with the event name; side effects are listed
   inline (commands sent, timers started, display updates fired).
4. An error / retry sequence — show the counter incrementing step by step, show the
   threshold being crossed, show the escalation to Fault. One line per event.
5. Any configurable tuning knobs (timer duration, retry budget) with their too-low
   and too-high consequences.
6. How the sub-component's state appears in the parent's snapshot and how the
   coordinator (Dispatcher, Controller) uses it.

**Render shape**
- Heading: `## Sub-Component Lifecycle: <Thing>`.
- The same SVG and `From | Event | Guard | To | Effect` table as `### State Machine`.

### Why Not the Naive Approach?

Before presenting the chosen algorithm, reject the obvious alternatives with
evidence — not opinion. Use ASCII diagrams to show exactly why the naive approach
fails on a concrete input sequence:

- Show the input.
- Show what the naive approach does (step by step, with floor numbers).
- Count the wasted work (floors traveled, time wasted).
- Repeat for each rejected alternative.

The chosen algorithm then inherits its motivation from the rejections.

**Render shape**
- One `### Naive N: <title>` subsection for each rejected approach.
- Each holds a ```` ```text ```` block with the input and the steps, then one
  paragraph that starts with `**Fails because:**`.
- Renders one approach at a time: the trace, the reason under it as a red margin
  note, and arrows to step through the approaches.

### Chosen Algorithm: Visualised

Draw the algorithm before writing a line of code. For algorithms with case
structure (like LOOK's four cost cases), draw each case separately:

- Label with the case name and conditions.
- Show a floor number line with annotated positions (car, call, reversal point).
- Show the formula and compute it for the specific example.
- State the geometric intuition in one sentence.

**Render shape**
- One `### Case N: <title>` subsection for each case.
- Each holds a ```` ```text ```` block, then one paragraph that starts with
  `**Result:**`.
- Renders as a row of every case title, with one case open at a time. A click on a
  title opens that case.

### Chosen Algorithm: Code

Write the code only after all cases are drawn. The code maps directly onto the drawn
cases.

**Render shape**
- Go code. Mark each case with a `// Case N` comment that matches the case number in
  `## Chosen Algorithm: Visualised`.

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

**Render shape**
- A Mermaid `sequenceDiagram` for the message order first, then the prose and code.
- Renders as message-by-message playback.

### Notification Flow

Show how the system tells the outside world about a change: who emits, who listens,
and what happens when a listener fails.

**Render shape**
- The same as `### Communication Protocol`: a `sequenceDiagram` first.

### Concurrency Model

Draw the goroutine boundary as an ASCII diagram showing:

- Which goroutine is the sender.
- The channel in the middle (label: buffered, capacity).
- Which goroutine is the receiver and sole writer of state.

Then contrast with the rejected global-mutex approach, quantified: events per
second, worst-case lock duration, contention risk.

State the ownership invariant explicitly: "`CarState` is written by exactly one
goroutine per car."

**Render shape**
- A ```` ```text ```` block for the goroutine and channel boundary.
- Then one paragraph that starts with `**Ownership invariant:**`.
- Optional: a `**Concurrency patterns:**` line, then one bullet for each pattern:
  `- <Pattern>, in <types>: <why it fits>`.
- Renders with the invariant as a banner.

### Key Design Decisions and Rejected Alternatives

Each decision is its own `###` subsection. Format:

```markdown
**Chosen:** what was chosen and why in one sentence.

**Rejected: [alternative A].** why it fails — data race / stale data /
contention / dropped events / operational hazard.

**Rejected: [alternative B].** same format.
```

Aim for 4–6 decisions. They should cover: state ownership, algorithm placement,
failure handling (re-queue vs. drop), safety-critical bypasses, and testability
(injectable strategies vs. hardcoded logic).

**Render shape**
- One `### <decision>` subsection for each decision. Do not use a table.
- Renders as decision cards: the chosen option on the front, the rejected options
  on the back.

### Edge Cases the Interviewer Will Probe

The scenario column should name the exact failure mode or race condition — not a
vague category. The handling column must name the specific code path or invariant
that makes it correct. Include at least one concurrency edge case (two callers
hitting the same car simultaneously) and one failure escalation (all cars
unavailable).

**Render shape**
- Table: `Scenario | Handling`.
- Renders as a filter and a quiz.

### Extension Points

The "What changes" column must be specific: which interface is replaced, which field
is added, which module is untouched. The goal is to show that the design is open for
extension without modification — a direct demonstration of OCP.

**Render shape**
- Table: `Extension | What changes`. `What changes` names the backticked interface or
  type that changes.
- Renders as cards linked to the diagram.

### Staff-Level Summary

Close with:

1. A short ASCII layer diagram: input → coordinator → actor → hardware/output.
   Annotate each layer with the patterns it applies.
2. A numbered list of invariants — the non-negotiable properties that must hold for
   the design to be correct. State them as the interviewer would check them:
   "X is written by exactly one Y", "Z always bypasses W", "V is never silently
   dropped". Target 4–6.

**Render shape**
- A ```` ```text ```` layer diagram.
- Then `### Invariants` as a numbered list. Start each item with a bold name that ends
  in a full stop, for example `1. **Single writer.** ...`.
- Renders as the layer diagram and an invariant checklist.

---

## Diagram Standards

| Diagram type      | Syntax                       | When to use                                                  |
| ----------------- | ---------------------------- | ------------------------------------------------------------ |
| Class diagram     | `classDiagram`               | Entity relationships, UML-compliant structure                |
| State machine     | SVG + transitions table      | One component's lifecycle: states, events, guards, effects   |
| Sequence          | `sequenceDiagram`            | Time-ordered messages between objects, goroutines, adapters  |
| ASCII box flow    | Plain code fence             | Component lifecycle with inline side effects                 |
| ASCII floor line  | Plain code fence             | Algorithm comparison (FIFO vs LOOK, etc.)                    |
| Hand-authored SVG | `assets/<note>/NN-name.svg`  | Cognitive-load reducer for data-layout, before/after pointer walks, lock-scope timelines, sharding pictures — anything where colour, spatial layout, and arrows beat text |

Never use a Mermaid diagram for algorithm comparison — ASCII floor lines are far
clearer. Do not use a sequence diagram as a state machine, and do not infer time
order from a class diagram.

### Hand-Authored SVGs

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
- **Store under `assets/<note-name>/NN-name.svg`** — numeric prefix so the
  filesystem order matches the reading order. Mirror this in markdown
  references with `![alt](assets/<note-name>/NN-name.svg)`.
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

- Write Go. Use idiomatic Go.
- Show real implementation code for key methods, not pseudocode. Key methods are:
  the FSM run loop, the algorithm scorer, etc.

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

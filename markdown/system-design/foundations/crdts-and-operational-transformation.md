# CRDTs and Operational Transformation — From First Principles

> Foundation node **F14** in the staff system design curriculum (`adr.md`).
> Depends on **F7 — Consistency and transactions** and **F9 — Messaging and streams**.
> Feeds every collaborative-editing or offline-first HLD: the **Google-Docs-style
> editor**, the **collaborative whiteboard / Figma clone**, **multiplayer cursors**,
> **offline-first mobile sync**, **multi-master geo-replicated key-value stores**
> (Riak, Redis Active-Active, Cosmos DB), and the **notes/calendar sync** family.
>
> Source material: Ellis & Gibbs, *Concurrency Control in Groupware Systems*
> (dOPT / GROVE, 1989); Nichols et al., *High-Latency, Low-Bandwidth Windowing
> in the Jupiter Collaboration System* (1995); Sun & Ellis, *Operational
> Transformation in Real-Time Group Editors* (1998); Imine et al. on TP2
> correctness (2003); Shapiro, Preguiça, Baquero, Zawirski, *A Comprehensive
> Study of Convergent and Commutative Replicated Data Types* (INRIA, 2011) and
> *Conflict-free Replicated Data Types* (SSS 2011); the sequence-CRDT lineage
> (WOOT 2006, Treedoc 2009, Logoot 2009, RGA 2011, LSEQ 2013, YATA 2016,
> Fugue 2022); Kleppmann et al., *Interleaving anomalies in collaborative
> text editors* (2019) and the *Local-first software* essay (2019); the Yjs and
> Automerge codebases; the Figma engineering blog *How Figma's multiplayer
> technology works* (2019); and a decade of sync engines that quietly lost a
> user's edit and called it "eventual consistency."

---

## The opening lie

Two people open the same document. Both put their cursor at the start of the
same line. Both type a word at the same instant. The product promises them
something it cannot physically deliver: *"your edits and theirs will both be
there, and the result will make sense."*

The lie is subtle. We are not promising that no write is lost — a database does
that. We are promising something harder. We are promising that **two writers
who never coordinated, possibly on opposite sides of the planet, possibly one
of them offline on a plane for three hours, will end up looking at the same
document, and that document will reflect what each of them meant.**

There is no leader to serialize them. The whole point of collaborative editing
is that you do *not* wait for a round trip before your own keystroke appears —
local edits must be instant, or the product feels broken. So every replica
applies its own writes immediately, optimistically, before it has any idea what
anyone else is doing. Divergence is not a failure mode here. **Divergence is the
normal operating state.** The job is to guarantee that divergence is always
temporary, and that the reconciliation never needs a human to resolve a merge
conflict.

> **This note is the opposite of the consensus note (F16).** Consensus says:
> *only one writer at a time, everyone else waits, we serialize.* That is
> correct and it is slow, and it falls over the moment a user is offline or a
> round trip is 150 ms. F14 says: *let everyone write locally and immediately,
> accept that replicas diverge, and design the data so the divergence always
> heals into the same state without a coordinator and without asking the user.*

That property has a name, and it is the whole document:

> **Strong Eventual Consistency (SEC):** any two replicas that have received
> the *same set* of updates are in the *same state* — regardless of the order
> in which those updates arrived, regardless of duplicates, with no consensus
> round and no conflict prompt.

There are exactly two families of techniques that achieve this, and they attack
it from opposite ends:

1. **Operational Transformation (OT)** — keep operations in terms of positions
   ("insert `x` at index 5"), but when a remote operation arrives against a
   state that has already moved on, *transform* it so it still lands where the
   author meant. The cleverness lives in the transformation function. Ships
   small operations; in practice leans on a central server to stay correct.
2. **Conflict-free Replicated Data Types (CRDTs)** — change the data type itself
   so that concurrent operations *commute*: applying them in any order yields
   the same result. No transformation needed, because the design makes order
   irrelevant. Works peer-to-peer and offline; pays for it in metadata.

> If you take one mental model from this note: **OT fixes the operation to fit
> the world; CRDTs fix the world so the operation always fits.** OT transforms
> intent onto a moving target. CRDTs remove the moving target by giving every
> piece of data a stable, order-independent identity. Everything below is a
> consequence of that one difference.

### Journey map

| # | Beat | What you walk away with |
|---|------|-------------------------|
| 1 | The lost update that motivates everything | Why locking and last-write-wins both fail for collaboration |
| 2 | The two honest goals | Convergence vs intention preservation, and SEC defined precisely |
| 3 | Why positions are the enemy | The index-shift problem that breaks naive diff/patch |
| 4 | OT — transform the operation | The transform function `T`, insert-vs-insert worked out |
| 5 | TP1, TP2, and the correctness graveyard | Why peer-to-peer OT is famously buggy |
| 6 | Jupiter — OT with a referee | How Google Docs actually dodges TP2 |
| 7 | CRDTs — make operations commute | State-based vs op-based, the join-semilattice |
| 8 | State-based CRDTs (CvRDT) | G-Counter, PN-Counter, sets — merge as least upper bound |
| 9 | Op-based CRDTs (CmRDT) | Why this is where F9 (causal broadcast) earns its keep |
| 10 | The hard one — sequences and text | Dense position identifiers, RGA, YATA, Fugue |
| 11 | Tombstones, garbage, and metadata bloat | The dirty secret nobody puts in the demo |
| 12 | Causal stability and version vectors | How you know an op is finally safe to forget |
| 13 | OT vs CRDT — the real tradeoff | When to reach for which, and the hype correction |
| 14 | Rich data — maps, registers, move, undo | JSON CRDTs and the operations that stay genuinely hard |
| 15 | Case studies | Google Docs, Figma, Yjs, Automerge, Riak, Redis Active-Active |
| 16 | Production failure modes | What actually breaks: bloat, interleaving, convergent-but-wrong |
| 17 | Interview framing | How to answer "design Google Docs" without hand-waving |

---

## Beat 1 — The lost update that motivates everything

Start with the failure we are trying to avoid, because the whole field is
defined by it.

A document holds the text `cat`. Alice and Bob both load it. Alice changes it to
`cart` (insert `r` at index 2). Bob, at the same time, changes it to `cats`
(insert `s` at index 3). Both hit save.

If the system uses **last-write-wins** — whoever's save lands second overwrites
the document — then one of `cart` or `cats` simply vanishes. A user typed
something, saw it on their screen, got a success response, and it is gone. This
is the *lost update* problem, and for collaborative software it is fatal: the
trust contract is "what I typed stays typed."

The classic database answer is **locking** or **a serialized transaction**: Bob
waits until Alice commits, then edits the new state. That is exactly the
consensus/serialization approach from F16, and it is wrong here for two reasons:

- **Latency.** You cannot take a network round trip on every keystroke. At
  100 ms RTT, locked editing means your own letters appear a tenth of a second
  late. The product is unusable. Local edits *must* be optimistic and instant.
- **Offline.** Bob is on a plane. He edits for three hours with no network. A
  lock-based system either refuses his edits (unacceptable) or lets him edit a
  stale copy and then cannot reconcile when he lands.

So we throw out the lock. Every replica applies local edits immediately. Now the
two replicas genuinely hold different states (`cart` and `cats`) and there is no
authority that has seen both. The question that created this entire field:

> **Given two replicas that diverged with no coordination, how do we merge them
> back to one state that contains both intentions — automatically, every time,
> with no human picking a winner?**

The obvious-but-wrong answer is "merge the text like Git does." Git's three-way
merge *fails* on conflict and asks a human. That is precisely what we are not
allowed to do on every keystroke. We need a merge that is *total* (defined for
every pair of states) and *automatic*. That requirement is the seed of both OT
and CRDTs.

![Two replicas diverge from "cat": Alice makes "cart", Bob makes "cats". Naive last-write-wins drops one edit; the goal is to converge to "carts" containing both intentions.](assets/crdts-and-operational-transformation/01-lost-update.svg)

---

## Beat 2 — The two honest goals

Before any algorithm, name precisely what "correct" means. There are two
properties, and the two families weight them differently.

**Goal 1 — Convergence (a.k.a. eventual consistency, the CRDT obsession).**
Any two replicas that have applied the same set of operations are byte-for-byte
in the same state. This is the property you can prove mathematically, and it is
the one CRDTs guarantee by construction.

**Goal 2 — Intention preservation (the OT obsession).** The *effect* of an
operation, once merged, should still reflect what the user meant when they
issued it. If Alice bolded the word "urgent", after merge the word "urgent"
should be bold — not some other word that drifted into that character range
because of Bob's concurrent edits. Convergence alone does not give you this:
two replicas can converge on a state that *neither user intended*. Convergent
but wrong is a real and common bug.

The precise convergence property both families target is **Strong Eventual
Consistency**:

> A replicated object is **SEC** if (1) it is eventually consistent — replicas
> that stop receiving updates eventually reach the same state — and (2) any two
> replicas that have delivered the **same set** of updates have **equivalent
> state**, immediately, without further coordination.

The phrase "same *set* of updates" is doing enormous work. It means order does
not matter, duplicates do not matter, only the *set* matters. If you can
guarantee that, you have eliminated the need for consensus on the data path. The
two ways to guarantee it:

- **OT:** reorder/transform operations so that, after transformation, applying
  them in different orders yields the same result and preserves intent.
- **CRDTs:** design operations that *already* commute and are idempotent, so the
  set-not-sequence property holds for free.

> **The exit-criteria one-liner.** "Collaboration is the art of letting everyone
> write at once and still converging. OT converges by transforming operations
> against the ones they raced; CRDTs converge by designing operations that
> commute so order never mattered. Convergence is the easy half — preserving the
> *intention* behind an edit is the half that ships bugs."

---

## Beat 3 — Why positions are the enemy

Here is the concrete reason naive approaches fail, and it is worth feeling in
your hands because it motivates *both* families.

Represent edits as **positional operations**: `insert(index, char)` and
`delete(index)`. This is how every text buffer works locally, so it is the
natural first idea for sync too. Ship the operation, replay it on the other
replica.

It breaks immediately under concurrency. Take `"HELLO"`:

- Alice does `insert(0, 'X')` → `"XHELLO"`.
- Bob, concurrently, does `delete(1)` (delete the `E`) → `"HLLO"`.

Now each receives the other's raw operation and replays it:

- Alice applies Bob's `delete(1)` to `"XHELLO"` → deletes the `H` → `"XELLO"`. **Wrong** — Bob meant the `E`.
- Bob applies Alice's `insert(0, 'X')` to `"HLLO"` → `"XHLLO"`. Correct by luck.

The replicas now hold `"XELLO"` and `"XHLLO"`. They diverged *and* corrupted the
intent. The root cause: **an index is only meaningful relative to a specific
state, and concurrent operations have moved the state out from under it.** Bob's
"index 1" referred to a buffer that no longer exists on Alice's side.

There are exactly two ways out, and they are the two families:

1. **Adjust the index to the new reality.** Bob's `delete(1)` should become
   `delete(2)` on Alice's side, because Alice's insert at 0 pushed everything
   right by one. That is **Operational Transformation**: rewrite the operation's
   parameters so they mean the same thing against the moved state.
2. **Stop using indices entirely.** Give each character a permanent, unique
   identity that never shifts, and address operations by identity, not position.
   "Delete the character with id `7@bob`," not "delete index 1." That is the
   **CRDT** approach: identity is position-free, so nothing shifts.

Hold onto this fork. Every design decision downstream is a consequence of which
exit you took.

---

## Beat 4 — OT: transform the operation

Operational Transformation takes exit #1. Keep positional operations, but
introduce a **transformation function** `T(o_a, o_b)` that rewrites operation
`o_a` so that it has the *same intended effect* when applied after the
concurrent operation `o_b` has already been applied.

The canonical pair is two concurrent inserts:

```
T(insert(p1, c1), insert(p2, c2)):
    if p1 < p2:           # my insert is to the left of theirs
        return insert(p1, c1)          # unaffected
    else if p1 > p2:      # my insert is to the right
        return insert(p1 + 1, c1)      # shift right by the char they inserted
    else:                 # same position — concurrent insert at the same spot
        if site_id(c1) < site_id(c2):  # deterministic tie-break
            return insert(p1, c1)
        else:
            return insert(p1 + 1, c1)
```

The tie-break in the `p1 == p2` branch is the crux: when two users insert at the
exact same position, *something* must decide the order, and it must decide the
**same way on every replica**. A site id (or any total order on replicas) does
it. Without a deterministic tie-break you do not converge.

Walk the `"HELLO"` example through OT. Alice's `insert(0,'X')` and Bob's
`delete(1)` are concurrent. When Alice receives Bob's op she transforms it
against her own already-applied insert:

```
T(delete(1), insert(0,'X')) = delete(2)   # the insert at 0 pushed the E to index 2
```

Alice applies `delete(2)` to `"XHELLO"` → deletes the `E` → `"XHLLO"`. Bob
applies Alice's (transformed-against-his-delete) insert and also lands on
`"XHLLO"`. They converged *and* preserved intent. That is OT working.

![OT insert-vs-insert: Alice inserts at index 2 while Bob inserts at index 1; Bob's op is transformed to index 3 on Alice's replica so both converge to the same string with both characters.](assets/crdts-and-operational-transformation/02-ot-transform.svg)

The appeal of OT is real: operations stay tiny (a position and a character), the
document itself carries **no extra per-character metadata**, and the model maps
cleanly onto how editors already think. This is why OT shipped first and powered
the first generation of real collaborative editors.

The pain is also real, and it is the next beat.

---

## Beat 5 — TP1, TP2, and the correctness graveyard

OT's correctness rests on two transformation properties. They look innocent and
they have generated two decades of buggy papers.

**TP1 (convergence).** For two concurrent operations `a` and `b` applied to the
same starting state, transforming each against the other must yield the same
final state regardless of which you apply first:

```
apply(apply(s, a), T(b, a)) == apply(apply(s, b), T(a, b))
```

This is the "diamond" property — two divergent paths must rejoin. TP1 is
required by *every* OT system.

**TP2 (transformation order independence).** When you transform an operation
against *two* other concurrent operations, the result must not depend on the
order in which you transform:

```
T(T(c, a), T(b, a)) == T(T(c, b), T(a, b))
```

TP2 is only needed when **three or more** sites can edit concurrently in a
peer-to-peer mesh, because then an operation may be transformed against
different concurrent operations in different orders on different replicas.

Here is the trap, and the staff-level point:

> **TP1 is tractable. TP2 is brutally hard to satisfy.** Writing a transform
> function that provably satisfies TP2 for a non-trivial data type is so error
> prone that a parade of *published, peer-reviewed* OT algorithms were later
> shown to be wrong. Imine, Rusinowitch, Oster, and Molli (2003) used automated
> theorem proving to demonstrate that several well-known transformation
> functions — including ones in widely cited papers — **violate TP2** and can
> diverge. The original dOPT algorithm (1989) had a known counterexample. The
> field spent years patching, re-patching, and re-discovering bugs.

So if peer-to-peer OT with ≥3 sites is a correctness minefield, how did real
products ship? They cheated, brilliantly, by refusing to need TP2 at all.

---

## Beat 6 — Jupiter: OT with a referee

The Jupiter system (Xerox PARC, 1995) made the observation that rescued OT for
production: **if every client only ever synchronizes with one central server,
you never need TP2.**

The reasoning: TP2 is only required because an operation can be transformed
against concurrent operations in different orders. But if there is a single
server that imposes a **total order** on all operations, then every client is
effectively doing OT against exactly one other party — the server — and the
server linearizes everyone's ops into one sequence. Each client maintains a
small state space of "operations I've sent but the server hasn't acknowledged"
and transforms incoming server operations against that pending tail. You only
ever need TP1.

![Jupiter / central-server OT: each client transforms only against the server's linearized op stream, reducing the problem to a two-party transform that needs only TP1. Peer-to-peer OT (right) requires every pair to transform, needing the hard TP2 property.](assets/crdts-and-operational-transformation/03-jupiter-vs-p2p.svg)

This is the model that powers the products you have actually used:

- **Google Wave** and then **Google Docs** use server-mediated OT. The Docs
  editor maintains pending local ops, the server linearizes, clients transform
  incoming ops against their pending tail. TP2 never enters the picture.
- **Apache Wave**, **ShareDB / ot.js**, and **Etherpad** (with its changeset
  model, a close cousin of OT) all use a single authoritative server.

> **The staff insight to say out loud:** "Production OT is almost never the
> peer-to-peer OT of the textbook. It is Jupiter-model OT: a central server
> linearizes operations so each client only needs the easy convergence property
> (TP1). The hard property (TP2) is what you take on if you want true
> serverless, peer-to-peer editing — and that difficulty is a big part of why
> CRDTs got invented."

That last clause is the bridge. CRDTs were born to make peer-to-peer,
multi-master, offline-capable collaboration tractable *without* a linearizing
server and *without* TP2.

---

## Beat 7 — CRDTs: make operations commute

CRDTs take exit #2 from Beat 3. Instead of transforming operations to fit a
moving state, **redesign the data type so concurrent operations commute** —
applying them in any order, any number of times, yields the same result. If
order never matters, you never transform anything, and "same set of updates"
trivially implies "same state." That is SEC by construction.

There are two formulations, and the distinction is one of the most testable
things in this entire topic.

**State-based — Convergent Replicated Data Type (CvRDT).** Replicas exchange
their *entire state*. On receipt, a replica **merges** the incoming state with
its own using a `merge` function. For convergence, `merge` must form a
**join-semilattice**: it must be

- **commutative:** `merge(a, b) == merge(b, a)`
- **associative:** `merge(a, merge(b, c)) == merge(merge(a, b), c)`
- **idempotent:** `merge(a, a) == a`

and state must evolve **monotonically** (only ever moves "up" the lattice).
Under those algebraic laws, it does not matter what order states arrive in,
whether they arrive twice, or whether the network reorders or duplicates them.
Merge is the **least upper bound** of the two states. This is why CvRDTs are
robust over the flakiest possible transport: gossip, anti-entropy, "resend
everything periodically" — duplication and reordering are *free* because merge
is idempotent and commutative.

**Operation-based — Commutative Replicated Data Type (CmRDT).** Replicas ship
*operations* rather than whole state. For convergence, all **concurrent**
operations must commute. In exchange for smaller messages, op-based CRDTs demand
more from the network: operations must be delivered **reliably, exactly once,
in causal order** (an op's causal predecessors arrive first). That delivery
guarantee is exactly **causal broadcast** — and that is where this note plugs
into **F9 (Messaging and streams)**.

![The CvRDT join-semilattice: merge is the least upper bound. Whatever order replica states arrive in, and however many times, merge climbs to the same top state — the algebraic reason state-based CRDTs converge.](assets/crdts-and-operational-transformation/04-semilattice.svg)

> **The cleanest interview framing of the duality:** "State-based CRDTs put the
> work in the merge function and demand almost nothing of the network — gossip
> the whole state, merge is a least-upper-bound, duplicates and reordering are
> harmless. Op-based CRDTs put the work in the network — ship small ops, but you
> owe them reliable, exactly-once, causal delivery. They are provably equivalent
> in expressiveness; you pick based on whether your bottleneck is bandwidth or
> delivery guarantees."

---

## Beat 8 — State-based CRDTs, concretely

Make the algebra real with the canonical types. Internalize the counter and the
sets; everything richer is a composition of these moves.

**G-Counter (grow-only counter).** A counter that only increments, replicated
across `N` replicas. The trick: do not store a single integer (you could never
merge two integers without losing increments). Store a **vector**, one slot per
replica:

```
state:  P = [p_0, p_1, ..., p_{N-1}]   # p_i = increments made by replica i
value:  sum(P)
inc()   on replica i:  P[i] += 1
merge(P, Q):  for each i: R[i] = max(P[i], Q[i])   # elementwise max
```

Elementwise `max` is commutative, associative, and idempotent — a perfect
semilattice. Replica `i` is the *only* writer of slot `i`, so no one ever
overwrites anyone's count; merge just takes the furthest-along value each
replica has seen for each slot. Two replicas that each incremented twice merge
to a total of four, no matter the order, even if the same state arrives ten
times.

![G-Counter merge: each replica owns one slot of the vector; merge takes the elementwise maximum, so concurrent increments on different replicas both survive and the totals converge.](assets/crdts-and-operational-transformation/05-gcounter.svg)

**PN-Counter (increment and decrement).** You cannot decrement a G-Counter
(`max` would lose it). So keep *two* G-Counters: `P` for increments, `N` for
decrements. Value is `sum(P) - sum(N)`. Merge each elementwise. Composition: a
type you cannot build directly becomes two copies of a type you can.

**G-Set (grow-only set).** `merge = set union`. Union is commutative,
associative, idempotent. Trivially a CRDT. But you can never remove an element.

**2P-Set (two-phase set).** Add a second G-Set of *tombstones* (removed
elements). An element is present iff it is in the add-set and not in the
remove-set. Now you can remove — but once removed, an element can never be
re-added (its tombstone is permanent). This is your **first encounter with
tombstones**, and with their cost (Beat 11).

**LWW-Element-Set / LWW-Register.** Attach a timestamp to each add and remove;
on conflict the higher timestamp wins. Deterministic, commutative *if* you have
a total order on timestamps (e.g., a Lamport clock plus replica-id tie-break —
note the dependency on F7's logical clocks). The cost: a genuinely concurrent
add and remove resolve by clock, so one user's action is silently discarded —
"convergent but an intention was dropped."

**MV-Register (multi-value register).** Instead of picking a winner on
concurrent writes, *keep all concurrent values* and surface them to the
application (this is what Dynamo/Riak siblings are). Convergence is preserved;
the conflict is handed to the app or user to resolve. The honest choice when
silently dropping a value is unacceptable.

> The pattern across all of these: **make each replica the sole owner of the
> part of the state it mutates, then make merge a per-part least-upper-bound.**
> When that is impossible (decrement, remove, overwrite), you either add
> tombstones, add per-write metadata (timestamps/dots), or keep multiple values.
> There is no free lunch — every "remove" or "overwrite" you want costs metadata
> that lives forever or until you can prove it safe to drop (Beat 12).

---

## Beat 9 — Op-based CRDTs and why F9 shows up here

Op-based CRDTs ship operations, not whole states. An op-based counter just
broadcasts `+1`; a replica applies every `+1` it receives. Tiny messages. But
look at what correctness now requires:

- **Exactly-once delivery.** If a `+1` is delivered twice, the counter is wrong.
  (Contrast the state-based counter, where re-merging the same state is a no-op —
  idempotence made duplicates free. Op-based gives that up.)
- **Causal-order delivery.** For richer types, an operation may reference state
  created by an earlier operation — "delete the element that op X added." If the
  delete is delivered before the add, the replica has nothing to delete. So
  operations must arrive after their causal predecessors.

Both requirements are precisely the contract of **reliable causal broadcast**,
the messaging primitive from F9. This is the seam between the two foundations
and a great thing to name in an interview: *"an op-based CRDT is only as correct
as the delivery layer underneath it; it assumes exactly-once causal broadcast,
which is why op-based designs lean on a log or a broadcast protocol that
guarantees causal order — Kafka with per-key ordering, a CRDT-aware sync
protocol, or vector-clock-tagged messages that a receiver buffers until causally
ready."*

**Delta-state CRDTs (the production middle ground).** Pure state-based CRDTs are
correct but wasteful — gossiping a 10 MB document state to propagate one
keystroke is absurd. **Delta-CRDTs** (Almeida, Shoker, Baquero, 2018) ship only
the small *delta* of the state that changed, while keeping the state-based merge
semantics (so they retain idempotent, order-independent merge and tolerate a
lossy network via periodic full anti-entropy). This is what most serious
production CRDT systems actually use — including the internals of libraries like
Yjs, which propagate compact incremental updates but reconcile like a
state-based type. Know the three points on the spectrum: **pure state-based
(robust, fat), pure op-based (lean, demanding network), delta-state (the
pragmatic blend).**

---

## Beat 10 — The hard one: sequences and text

Counters and sets are warm-ups. The reason this topic is hard — the reason
papers are still being published in the 2020s — is **ordered sequences**: text,
lists, the actual document in a document editor.

The challenge from Beat 3: indices shift. The CRDT answer: **give every element
a globally unique, immutable identifier that encodes its position via a *dense
total order*** — meaning between any two identifiers you can always mint a new
identifier that sorts strictly between them. Then:

- **Insert** between neighbors `L` and `R` = mint a new id strictly between
  `id(L)` and `id(R)`, attach the character. Position is intrinsic to the id and
  never shifts when other characters are inserted or deleted elsewhere.
- **Delete** = mark the element's id as a tombstone. You cannot physically
  remove it yet, because a concurrent insert might reference it as a neighbor.
- **Read** = sort all non-tombstoned elements by id; emit the characters.

Because ids are unique and totally ordered, two replicas that have seen the same
set of inserts/deletes sort to the same string. No transformation. SEC by
construction.

![Sequence CRDT: every character gets a unique, densely-ordered position identifier. Inserting between two characters mints a new id strictly between their ids, so concurrent inserts never shift existing positions and all replicas sort to the same string.](assets/crdts-and-operational-transformation/06-sequence-crdt.svg)

The whole zoo of sequence CRDTs is just different schemes for minting those
dense identifiers and resolving same-spot ties:

- **WOOT** (2006) — the first; characters reference their left/right neighbors
  directly. Correct but heavy.
- **Treedoc** (2009) — ids are paths in a binary tree; insert = pick a child
  path between neighbors. Needs periodic rebalancing.
- **Logoot / LSEQ** (2009 / 2013) — ids are lists of integers ("fractional"
  position vectors); allocate a new integer list between two existing ones. LSEQ
  adapts the allocation strategy to keep ids from growing too fast.
- **RGA — Replicated Growable Array** (2011) — each element has a unique
  timestamp id and a reference to the element it was inserted after; widely
  used (Automerge's text is RGA-flavored).
- **YATA — Yet Another Transformation Approach** (2016) — the algorithm behind
  **Yjs**, optimized to keep metadata small and integration fast.
- **Fugue** (2022) — designed specifically to eliminate the *interleaving
  anomaly* (next paragraph) while staying efficient.

> **The interleaving anomaly — a beautiful, subtle, very askable bug.** Two
> users concurrently type two different words at the *same* cursor position.
> Alice types `"Hello"`, Bob types `"World"`, both starting between the same two
> characters. A correct merge keeps each word intact: `"HelloWorld"` or
> `"WorldHello"`. A *naive* dense-id scheme can produce `"HWeolrllod"` —
> character-level interleaving of the two words into nonsense. Kleppmann et al.
> (2019), *Interleaving anomalies in collaborative text editors*, showed that
> Logoot and LSEQ suffer the worst form, RGA is better, and motivated
> interleaving-free designs like Fugue. This is the textbook example of
> **"convergent but wrong"**: every replica agrees on `"HWeolrllod"`, so SEC is
> satisfied — and the result is garbage no human meant. Convergence is necessary,
> not sufficient. Intention preservation is a separate, harder bar.

---

## Beat 11 — Tombstones, garbage, and metadata bloat

This is the beat that separates someone who read a blog post from someone who
has operated a CRDT system. Demos never show it; production lives and dies by it.

**Why you cannot just delete.** In a sequence CRDT, deleting a character means
tombstoning it, not removing it, because a concurrent insert on another replica
may name that character as its left/right neighbor. Physically remove it and the
arriving insert dangles. So deleted elements linger as tombstones. A document
that a user has edited heavily for a year can carry **far more tombstones than
live characters** — the live document is 5 KB and the CRDT state is 5 MB.

**The metadata-per-character problem.** Every live character also carries its
unique id, its origin replica, a logical timestamp, neighbor references. For a
single Latin character (one byte of "real" content) the metadata can be tens of
bytes. Early Automerge famously turned a few hundred KB of text into hundreds of
MB of in-memory structure before the columnar-encoding rewrite. The fixes are
real engineering, not a footnote:

- **Run-length / columnar encoding.** Consecutive characters typed by the same
  author with sequential ids compress into a single run. Automerge's binary
  format and Yjs both do aggressive structure-sharing and run encoding. This is
  the difference between CRDT text being a toy and being shippable.
- **Tombstone compaction.** Once you can *prove* no future operation will ever
  reference a tombstone, you may physically remove it. Proving that needs causal
  stability (Beat 12).

**The version-vector / per-replica metadata problem.** Many CRDTs track a
counter or vector entry per replica id. Spin up a fresh replica id on every
browser tab, every mobile reinstall, every CI run, and the vector grows
unbounded. This is **actor/replica-id explosion**, and it has taken down real
systems. Riak's early CRDT work hit *sibling explosion* — concurrent writes
spawning ever-more conflicting versions — and the fix was **dotted version
vectors** (next beat), which track causality precisely enough to prune. The
operational rule: **treat replica/actor ids as a scarce, long-lived resource;
never mint a new one per session.**

> **The staff line:** "CRDTs move the cost you can see (a merge conflict prompt)
> into a cost you cannot see until it pages you: unbounded metadata and tombstone
> growth. The real engineering in a production CRDT is not the merge function —
> it is the encoding, the garbage collection, and proving when state is finally
> safe to forget."

---

## Beat 12 — Causal stability and version vectors

To garbage-collect a tombstone or prune metadata, you must answer one question:
**"has every replica seen this operation, such that no future operation can ever
depend on or arrive before it?"** When yes, the operation is **causally stable**
and its bookkeeping can be collapsed.

The machinery is logical clocks from F7:

- **Version vector / vector clock.** Each replica tracks, per replica, the
  highest operation counter it has seen from that replica. Comparing two vectors
  tells you whether one happened-before the other or they are **concurrent**.
  This is how a CRDT decides two operations raced (and therefore both must be
  kept / merged) versus one supersedes the other.
- **Dotted version vectors (DVV).** A version vector summarizes a *contiguous*
  prefix of an replica's history; it cannot represent "I have ops 1, 2, and 4
  but not 3." A **dot** is a single `(replica, counter)` event; a DVV is a
  version vector plus a set of dots for the gaps. DVVs let a system track exactly
  which writes are causally dominated and which are true concurrent siblings —
  which is precisely what stopped Riak's sibling explosion. Know the name and the
  problem it solves.
- **Causal stability cut.** Take the elementwise *minimum* across all replicas'
  version vectors: every operation below that watermark has been seen by
  everyone. Those are safe to compact. This requires knowing the full replica
  set and hearing from all of them — which is exactly why an offline replica
  that never comes back (a phone thrown in a drawer) **blocks compaction
  forever** and is a real operational headache. Systems bound this with replica
  expiry / eviction policies.

> **The interview move:** when asked "how does a CRDT garbage-collect," do not
> say "it deletes old data." Say: "it can only reclaim state once an operation is
> *causally stable* — seen by every replica so nothing can reference it again. It
> proves stability with version vectors, takes the minimum watermark across
> replicas, and compacts below it. The hard part is a replica that goes dark: it
> pins the watermark and blocks GC, so you need replica eviction policies. This
> is the same logical-clock machinery from the consistency foundation,
> repurposed for safe forgetting."

---

## Beat 13 — OT vs CRDT: the real tradeoff

Now you can run the comparison like a staff engineer instead of a fanboy of
either camp.

| Dimension | OT (Jupiter-model, server-mediated) | CRDT |
|---|---|---|
| **Topology** | Wants a central server to linearize (dodge TP2) | Peer-to-peer, multi-master, offline-first — no authority needed |
| **Per-element metadata** | Minimal; document is plain text | Significant; ids, clocks, tombstones per element |
| **Operation size** | Tiny (position + char) | Small (op) to large (state), depends on flavor |
| **Network demands** | Server provides ordering | Op-based needs causal broadcast; state-based tolerates anything |
| **Correctness risk** | TP1 easy; TP2 (P2P, ≥3 sites) a known minefield | Correct by construction once the type is proven a semilattice / commutative |
| **Intention (move, format)** | Explicit transforms can encode rich intent | "Move" and "undo" are genuinely hard; format ranges are tricky |
| **Garbage** | Server holds canonical state; little client-side bloat | Tombstone + metadata growth is the dominant operational cost |
| **Offline** | Awkward — long offline divergence is hard to transform back | Native strength — diverge for hours, merge cleanly |

**The hype correction (say this and you sound calibrated).** Around 2016 there
was a loud "CRDTs will make OT obsolete" wave. The reality settled into
nuance:

- For a **centralized web app where everyone is online** (Google Docs, an
  internal tool), **server-mediated OT or even server-authoritative
  last-write-wins per property is simpler and lighter** than a CRDT. You already
  have a server imposing order; the metadata tax of a CRDT buys you peer-to-peer
  and offline that you are not using. **Figma**, tellingly, did *not* use a
  classic CRDT or OT — they built a central server with **last-write-wins per
  object-property** plus **fractional indexing** for ordering, and explicitly
  said a full CRDT was more machinery than they needed.
- For **offline-first, local-first, peer-to-peer, or decentralized** products —
  a mobile notes app that syncs after hours offline, a local-first tool, a
  collaborative app with no always-on server — **CRDTs are the right tool**, and
  modern libraries (Yjs, Automerge) finally made the metadata costs survivable
  via columnar encoding and delta sync. The *Local-first software* essay (2019)
  is the manifesto for this camp.

> **The decision sentence:** "If I already have an always-online central server,
> I reach for server-mediated OT or even per-field last-write-wins — it is
> lighter and the conflict surface is small. If I need offline editing,
> peer-to-peer sync, or no central authority, I reach for a CRDT and budget for
> the metadata and garbage-collection work up front. The mistake is paying CRDT's
> metadata tax to get offline/P2P capability a centralized product never uses."

---

## Beat 14 — Rich data: maps, registers, move, undo

Real apps are not just text. You need maps, lists of objects, rich-text
formatting, nested JSON. CRDTs compose to handle these, and a few operations
stay stubbornly hard — knowing *which* is a strong signal.

**JSON / document CRDTs.** Compose the primitives: a map CRDT whose values are
themselves CRDTs (registers, sequences, nested maps). **Automerge** gives you a
JSON-shaped document where every nested field is a CRDT; **Yjs** offers shared
types (`Y.Map`, `Y.Array`, `Y.Text`) you compose. Concurrent edits to *different*
fields merge trivially; concurrent edits to the *same* register fall back to
LWW or multi-value.

**Rich text formatting.** Bold/italic over a *range* is hard because the range
is defined by endpoints that concurrent edits can move — the intention-preservation
problem again. The robust approach attaches formatting as **marks anchored to
character identities** (start/end anchored to specific element ids), not to
integer offsets, so a concurrent insert inside a bold range stays bold. Peritext
(Litt et al., 2022) is the reference design here.

**The two operations that stay genuinely hard:**

- **Move / reorder.** Moving an item in a list seems trivial but is a notorious
  CRDT trap. Two replicas concurrently move the same item to different places →
  naively you can get the item *duplicated* (delete-and-reinsert) or *lost*.
  Correct move CRDTs (Kleppmann's *moving elements in replicated lists*, 2020)
  treat move as a first-class operation with last-writer-wins on the item's
  position, not delete+insert.
- **Undo / redo.** Selective undo in a multi-user CRDT — "undo *my* last action,
  not the document's last action" — requires tracking inverse operations and
  their causal context. It is solvable but easily gotten wrong, and a frequent
  source of "the document jumped" bugs.

> **The signal:** naming move and undo as the hard cases — and knowing the fix
> for move is "model it as a position register with LWW, never delete+reinsert" —
> tells an interviewer you have been past the demo and into the bug tracker.

---

## Beat 15 — Case studies in one page

Be precise about what real systems actually do; vague claims here are a tell.

**Google Docs / Google Wave — server-mediated OT.** Classic Jupiter model. A
central server linearizes operations into a total order; clients hold a pending
tail and transform incoming ops against it; only TP1 is needed. The canonical
"OT in production at scale" example.

**Etherpad — changesets, server-authoritative.** A changeset model (close cousin
of OT) reconciled through an authoritative server. Same shape: central referee,
clients send compact diffs.

**Figma — central server, LWW per property + fractional indexing (not classic
OT/CRDT).** Figma's engineering blog is explicit: each object is a map of
properties; on conflict the server applies **last-write-wins per property**;
object ordering uses **fractional indexing** (a position string between
neighbors — the same dense-order idea as sequence CRDTs). They deliberately
chose *not* to implement a full CRDT or OT because, with an always-online server,
it was more machinery than the problem needed. Great example of "the pragmatic
non-CRDT."

**Yjs — op/delta-based CRDT (YATA), peer-to-peer capable.** The most widely
deployed open-source CRDT for collaborative editing; powers many editors
(ProseMirror/TipTap integrations, code editors). Heavy engineering on compact
encoding and fast integration; supports multiple network providers (WebRTC,
WebSocket, p2p).

**Automerge — state/op JSON CRDT, local-first.** JSON-shaped document CRDT, RGA-
flavored text, columnar binary encoding to tame the metadata blow-up that the
early versions suffered. The flagship of the local-first movement.

**Riak — state-based CRDTs (Riak DT) for a distributed KV store.** Production
counters, sets, maps, registers built on Shapiro et al.'s CvRDTs; dotted version
vectors to control sibling explosion. The canonical "CRDTs in a database" case.

**Redis Enterprise Active-Active (CRDB) — state-based CRDTs for geo-replication.**
Multi-master across regions with conflict-free types (counters, sets, etc.) so
each region writes locally and converges — F6 (replication) and F14 meeting.

**Cosmos DB / DynamoDB global tables / Cassandra — LWW registers.** Multi-master
KV with last-write-wins by timestamp (an LWW-Register CRDT, the simplest one).
Convergent, at the cost of silently dropping the losing concurrent write —
acceptable for many KV workloads, fatal for a text document.

---

## Beat 16 — Production failure modes catalog

What actually pages you. Treat these as first-class, not an appendix.

- **Tombstone / metadata bloat.** State grows without bound as users edit and
  delete. The 5 KB document backed by 5 MB of CRDT. Symptom: sync payloads and
  load times creep up over a document's lifetime. Fix: columnar encoding,
  causal-stability-driven compaction, and bounding document lifetime.
- **Replica/actor-id explosion.** A fresh replica id per tab/session/reinstall
  inflates every version vector forever. Symptom: per-document overhead grows
  with *historical* user count, not active users. Fix: stable, reused, evictable
  replica ids.
- **Compaction blocked by a dark replica.** One replica that synced once and
  vanished pins the causal-stability watermark; nothing can be GC'd. Fix:
  replica expiry/eviction with a policy for what happens if it ever returns.
- **Interleaving anomaly.** Concurrent same-position inserts shred two words into
  character soup. SEC holds; the result is nonsense. Fix: interleaving-resistant
  sequence CRDT (RGA-family, YATA, Fugue), not Logoot/LSEQ for prose.
- **Convergent-but-wrong / lost intention.** LWW silently drops a concurrent
  edit; a "move" implemented as delete+insert duplicates or loses an item; a
  format range drifts onto the wrong text. Every replica agrees — on the wrong
  thing. Fix: multi-value registers where dropping is unacceptable, first-class
  move/format-anchor operations, and treating intention as a test target.
- **Causal-delivery violation (op-based).** The delivery layer reorders or drops
  an op-based message; a delete arrives before its add and is lost, or a
  duplicate double-applies. Fix: buffer until causally ready, dedupe by op id,
  or use a state-based/delta merge that tolerates the network.
- **Clock-driven mis-resolution (LWW).** Skewed wall clocks make a stale write
  win an LWW conflict. Fix: logical clocks (Lamport/HLC) with replica-id
  tie-break, never raw wall-clock for ordering — straight from F7.
- **Initial-sync cost.** A new peer must download the full history/state of a
  long-lived document. Symptom: slow first open. Fix: snapshots + incremental
  delta sync, server-side compacted baselines.

---

## Beat 17 — Interview framing

When a problem lands in this space, lead with the north-star sentence, then
specialize:

> *"Collaboration means letting every replica write locally and immediately, then
> converging without a coordinator and without asking the user to resolve a
> conflict. The two tools are OT — transform operations to fit the moved state,
> easy with a central server, hard peer-to-peer — and CRDTs — design the data so
> concurrent ops commute, native to offline and P2P, at the cost of metadata and
> garbage collection. Convergence is the easy half; preserving what the user
> *meant* is the half that ships bugs."*

**"Design Google Docs / a collaborative text editor."**
Always-online, centralized → **server-mediated OT (Jupiter model)** is the
classic answer: clients edit optimistically, hold a pending tail, the server
linearizes and clients transform incoming ops against the tail (TP1 only). State
a CRDT alternative (Yjs over WebSocket) and why you might *not* need its P2P/
offline powers if you have a server. Mention cursors/presence as a separate,
ephemeral, last-write-wins channel — do not run them through the document CRDT.

**"Design a collaborative whiteboard / Figma clone."**
Objects with properties → **central server with LWW per property + fractional
indexing for z-order/lists**, exactly Figma's model. Cheaper than a full CRDT,
and "two people drag the same shape" resolving to one position is acceptable
product behavior. Call out that fractional indexing is the same dense-order idea
as a sequence CRDT, minus the tombstones.

**"Offline-first mobile notes / local-first app."**
Now offline divergence for hours is the requirement → **CRDT (Automerge/Yjs-
style)**. Budget explicitly for metadata, columnar encoding, tombstone GC, and
stable replica ids. This is where CRDTs earn their tax.

**"Multi-master geo-replicated key-value store."**
Per-key conflict-free types → **state-based CRDTs** (Riak DT, Redis Active-Active)
or **LWW registers** (Cosmos, Cassandra) if silently dropping a concurrent write
is acceptable for the data. Tie to F6 (replication) and F7 (consistency): this is
"AP with automatic, deterministic conflict resolution."

**"Why not just use a transaction / lock?"**
Because it serializes writers and needs a round trip, which kills local-edit
latency and forbids offline editing. Locking is F16's world (serialize, one
writer); F14's world is "everyone writes, converge after." Different invariant.

**"How does it garbage-collect / why does my CRDT doc keep growing?"**
Tombstones and per-element metadata accumulate; you can only reclaim once an op
is **causally stable** (seen by all replicas, via version vectors / min
watermark). A dark replica blocks GC. Production fix: columnar encoding + replica
eviction + compacted snapshots.

**"Two users edited the same word at the same spot and got garbage."**
The interleaving anomaly — your sequence CRDT (likely Logoot/LSEQ) interleaves at
the character level. Switch to an RGA-family / YATA / Fugue design. Note that
this is "convergent but wrong": SEC is not the same as intention preservation.

---

## Staff signals (S1–S5)

From `rubric.md`, what an interviewer is reading for on this topic:

- **S1 — Vocabulary.** Strong eventual consistency, convergence vs intention
  preservation, join-semilattice (commutative/associative/idempotent merge),
  CvRDT vs CmRDT, TP1/TP2, Jupiter model, tombstone, dense position identifier /
  fractional indexing, version vector / dotted version vector, causal stability,
  interleaving anomaly. Mixing up "converges" with "preserves intent," or
  claiming peer-to-peer OT is easy, is a tell.
- **S2 — The OT↔CRDT duality stated cleanly.** OT transforms the operation to
  fit a moved state (easy with a server, TP2-hard without); CRDTs make operations
  commute so order never mattered (native P2P/offline, metadata cost). Candidates
  who think CRDTs are strictly "newer and better" miss why Google Docs and Figma
  deliberately did not use them.
- **S3 — Failure mode named first.** Lead with the cost: "to support offline
  editing we accept a CRDT, which means budgeting for tombstone bloat and
  causal-stability-based GC." Naming tombstone bloat, replica-id explosion, and
  the interleaving anomaly unprompted is the senior→staff jump.
- **S4 — Production calibration.** Cite what real systems actually do, accurately:
  Google Docs = server-mediated OT; Figma = central LWW-per-property + fractional
  indexing, *not* a classic CRDT; Yjs (YATA) and Automerge for local-first; Riak
  DT and Redis Active-Active for state-based KV CRDTs; Cassandra/Cosmos = LWW
  registers. Getting Figma's "we chose not to use a full CRDT" right is a strong
  signal.
- **S5 — Where it breaks at scale.** Metadata growth over a document's lifetime,
  GC blocked by a dark replica, initial-sync cost for long-lived docs,
  interleaving and convergent-but-wrong, the cost of causal broadcast for
  op-based types. The signal is that you have *operated* a sync engine, not only
  read the Shapiro paper.

---

## One sentence to take with you

**OT fixes the operation to fit a world that moved; CRDTs fix the world so the
operation always fits. Both buy you "everyone writes, then converges with no
coordinator" — OT pays in a central referee and transform-function correctness,
CRDTs pay in metadata and garbage collection — and convergence is never the same
thing as preserving what the user meant.**

That is the entire note. Everything above is the proof.

---

## Further reading

- Ellis & Gibbs, *Concurrency Control in Groupware Systems* (1989) — dOPT / the
  origin of OT, and the algorithm later shown to have a TP2 counterexample.
- Nichols, Curtis, Dixon, Lamping, *High-Latency, Low-Bandwidth Windowing in the
  Jupiter Collaboration System* (1995) — the central-server model that made OT
  shippable.
- Sun & Ellis, *Operational Transformation in Real-Time Group Editors* (CSCW
  1998) — the TP1/TP2 framing.
- Imine, Rusinowitch, Oster, Molli, *Proving correctness of transformation
  functions in real-time groupware* (2003) — automated proof that published OT
  transforms violate TP2.
- Shapiro, Preguiça, Baquero, Zawirski, *A Comprehensive Study of Convergent and
  Commutative Replicated Data Types* (INRIA RR-7506, 2011) and *Conflict-free
  Replicated Data Types* (SSS 2011) — the foundational CRDT papers; CvRDT/CmRDT,
  SEC, the semilattice.
- Almeida, Shoker, Baquero, *Delta State Replicated Data Types* (2018) — the
  production-grade middle ground.
- The sequence-CRDT lineage: WOOT (Oster et al. 2006), Treedoc (Préguiça et al.
  2009), Logoot (Weiss et al. 2009), RGA (Roh et al. 2011), LSEQ (Nédelec et al.
  2013), YATA (Nicolaescu et al. 2016 — Yjs), Fugue (Weidner et al. 2022).
- Kleppmann, Gomes, Mulligan, Beresford, *Interleaving anomalies in collaborative
  text editors* (PaPoC 2019) — the interleaving bug, formalized.
- Kleppmann et al., *Local-first software: you own your data, in spite of the
  cloud* (Onward! 2019) — the manifesto for the CRDT/offline-first camp.
- Kleppmann, *Moving elements in list CRDTs* (PaPoC 2020) — the correct "move"
  operation.
- Litt, Lim, Kleppmann, van Hardenberg, *Peritext: A CRDT for Rich-Text
  Collaboration* (2022) — formatting anchored to character identity.
- Figma Engineering, *How Figma's multiplayer technology works* (Wallace, 2019) —
  the pragmatic central-server, LWW-per-property, fractional-indexing design.
- The Yjs and Automerge documentation and source — the two CRDT codebases worth
  reading to see the metadata-and-encoding engineering up close.

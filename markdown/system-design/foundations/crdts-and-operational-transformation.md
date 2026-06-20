# CRDTs and Operational Transformation — From First Principles

> **Foundation F14** in the staff system-design curriculum (`adr.md`).
> Builds on **F7 — Consistency and transactions** (logical clocks, isolation)
> and **F9 — Messaging and streams** (causal broadcast). It feeds every
> collaborative-editing or offline-first design: Google-Docs-style editors,
> Figma-style whiteboards, multiplayer cursors, offline mobile sync, and
> multi-master geo-replicated stores (Riak, Redis Active-Active, Cosmos DB).
> Papers and source code are listed under **Further reading** at the end.

This note builds the two techniques — **Operational Transformation (OT)** and
**Conflict-free Replicated Data Types (CRDTs)** — from the problem they solve.
We start with the problem and define what "correct" means, let the two
approaches fall out of a single design choice, then go deep on each: how they
work, where they break in production, and which one to reach for.

## How to read this

The note runs in four movements. Read them in order; each one assumes the last.

| Section | Movement | What you walk away with |
|---|---|---|
| 1–2 | **The problem** | The lost-update failure, and what "correct" means: convergence vs. intention preservation, SEC defined precisely |
| 3 | **The fork** | The index-shift problem that breaks naive sync, and the two ways out — which *are* OT and CRDTs |
| 4–6 | **OT in depth** | The transform function, TP1/TP2, and how a central server (Jupiter) makes OT shippable |
| 7–12 | **CRDTs in depth** | State- vs op-based, counters and sets, sequences and text, tombstones, and safe garbage collection |
| 13–17 | **Practice** | The real tradeoff, rich data, case studies, production failure modes, and interview framing |

---

## 1. The problem: two people, one document, no referee

A document holds the text `cat`. Alice and Bob both open it. Alice changes it to
`cart` (insert `r` at index 2). At the same moment, Bob changes it to `cats`
(insert `s` at index 3). Both hit save.

What should the system do? The honest answer everyone wants is `carts` — both
edits, kept, in a result that makes sense. Getting there is the entire field.

**The naive answer loses data.** If the system uses **last-write-wins** — whoever
saves second overwrites the document — then one of `cart` or `cats` simply
vanishes. A user typed something, watched it appear on screen, got a success
response, and it is gone. This is the **lost update** problem, and for
collaborative software it is fatal. The contract is "what I typed stays typed."

**The database answer doesn't fit.** The classic fix is a **lock** or a
**serialized transaction**: Bob waits until Alice commits, then edits the new
state. That is the consensus/serialization approach from F16, and it fails here
for two concrete reasons:

- **Latency.** You cannot take a network round trip on every keystroke. At a
  100 ms round-trip time, locked editing means your own letters appear a tenth
  of a second after you press them. The product feels broken. Local edits *must*
  be optimistic and instant.
- **Offline.** Bob is on a plane with no network. He edits for three hours. A
  lock-based system either refuses his edits (unacceptable) or lets him edit a
  stale copy and then has no way to reconcile when he lands.

So we drop the lock. **Every replica applies its own edits immediately, before it
has heard from anyone else.** Now the two replicas genuinely hold different text
(`cart` and `cats`), and no single authority has seen both. That is not a bug to
be designed away — it is the normal operating state of a collaborative system.
The real question is what to do about it:

> **Given two replicas that diverged with no coordination, how do we merge them
> back into one state that contains both intentions — automatically, every time,
> with no human picking a winner?**

Note what we are *not* allowed to do. Git's three-way merge handles divergence,
but on a conflict it gives up and asks a human to resolve it. We cannot prompt a
human on every keystroke. We need a merge that is **total** (defined for every
pair of states) and **automatic** (never asks). That requirement is the seed of
both OT and CRDTs.

> **Contrast with consensus (F16).** Consensus says: *one writer at a time,
> everyone else waits, we serialize.* It is correct, and it is slow, and it falls
> over the moment a user is offline or a round trip is 150 ms. This note says the
> opposite: *let everyone write locally and immediately, accept that replicas
> diverge, and design the data so the divergence always heals back to the same
> state — with no coordinator and without asking the user.*

![Two replicas diverge from "cat": Alice makes "cart", Bob makes "cats". Naive last-write-wins drops one edit; the goal is to converge to "carts" containing both intentions.](assets/crdts-and-operational-transformation/01-lost-update.svg)

---

## 2. What "correct" means: converge *and* preserve intention

Before any algorithm, pin down what we are trying to guarantee. There are two
separate properties, and the two families weight them differently.

**Goal 1 — Convergence.** Any two replicas that have applied the same set of
operations end up in the same state, byte for byte. This is the property you can
prove mathematically, and it is the one CRDTs guarantee by construction.

**Goal 2 — Intention preservation.** The *effect* of an edit, after merging,
should still reflect what the user meant when they made it. If Alice bolds the
word "urgent", then after merge the word "urgent" should be bold — not some other
word that drifted into those character positions because of Bob's concurrent
edits.

These are not the same goal, and that gap is where bugs live. Two replicas can
**converge on a state that neither user intended.** "Convergent but wrong" is a
real and common failure — we will see a vivid example with text in Section 10.
Convergence is necessary; it is not sufficient.

The precise version of the convergence goal has a name:

> **Strong Eventual Consistency (SEC).** A replicated object is SEC if (1) it is
> eventually consistent — replicas that stop receiving updates eventually reach
> the same state — and (2) any two replicas that have delivered the **same set**
> of updates have **equivalent state** immediately, with no further coordination.

The phrase "same *set* of updates" is doing the heavy lifting. It means **order
does not matter and duplicates do not matter** — only the set matters. If you can
guarantee that, you have removed the need for consensus on the data path
entirely. There are exactly two ways to guarantee it, and they are the two
families this note is about:

- **OT** reorders and rewrites operations so that, after the rewrite, applying
  them in different orders yields the same result and preserves intent.
- **CRDTs** design operations that *already* commute and are idempotent, so the
  "set, not sequence" property holds for free.

In one sentence: *collaboration is letting everyone write at once and still
converging. OT converges by transforming operations against the ones they raced;
CRDTs converge by designing operations that commute so order never mattered.
Convergence is the easy half — preserving the **intention** behind an edit is the
half that ships bugs.*

---

## 3. Why positions are the enemy — and the two ways out

Here is the concrete reason naive sync fails. It is worth working through by hand,
because it motivates *both* families and the choice between them.

Represent edits the way every text buffer does locally: as **positional
operations**, `insert(index, char)` and `delete(index)`. The obvious idea is to
ship each operation to the other replica and replay it. Take `"HELLO"`:

- Alice does `insert(0, 'X')` → `"XHELLO"`.
- Bob, concurrently, does `delete(1)` (delete the `E`) → `"HLLO"`.

Now each replica receives the other's raw operation and replays it as-is:

- Alice applies Bob's `delete(1)` to `"XHELLO"` → deletes the `H` → `"XELLO"`.
  **Wrong** — Bob meant to delete the `E`.
- Bob applies Alice's `insert(0, 'X')` to `"HLLO"` → `"XHLLO"`. Correct, by luck.

The replicas now hold `"XELLO"` and `"XHLLO"`. They diverged *and* corrupted the
intent. The root cause is one sentence worth memorizing:

> **An index is only meaningful relative to a specific state, and concurrent
> operations have moved the state out from under it.**

Bob's "index 1" referred to a buffer (`"HELLO"`) that no longer exists on Alice's
side. There are exactly two ways out of this, and they are the two families:

1. **Adjust the index to the new reality.** Bob's `delete(1)` should become
   `delete(2)` on Alice's side, because Alice's insert at 0 pushed everything
   one position to the right. Rewrite the operation's parameters so it still means
   the same thing against the moved state. This is **Operational Transformation**.
2. **Stop using indices at all.** Give every character a permanent, unique
   identity that never shifts, and address operations by identity instead of
   position: *"delete the character with id `7@bob`,"* not *"delete index 1."*
   Nothing shifts, because identity is position-free. This is the **CRDT**
   approach.

That fork is the whole topic. Everything downstream is a consequence of which
exit you took. The shortest way to hold the difference in your head:

> **OT fixes the operation to fit the world. CRDTs fix the world so the operation
> always fits.** OT transforms intent onto a moving target. CRDTs remove the
> moving target by giving every piece of data a stable, order-independent
> identity.

The next three sections take exit #1 (OT) to its conclusion. The six after that
take exit #2 (CRDTs).

---

## 4. OT: transform the operation

Operational Transformation keeps positional operations but adds a
**transformation function** `T(o_a, o_b)`. It rewrites operation `o_a` so it has
the *same intended effect* when applied *after* a concurrent operation `o_b` has
already landed.

The canonical case is two concurrent inserts. Read it as "rewrite my insert so it
still lands where I meant, given that their insert already happened":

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

The `p1 == p2` branch is the subtle one. When two users insert at the *exact same
position*, something has to decide the order — and it must decide **the same way
on every replica**, or they will not converge. A site id (or any agreed total
order on replicas) does it. Without a deterministic tie-break, OT diverges.

Now walk the `"HELLO"` failure from Section 3 through OT. Alice's `insert(0,'X')`
and Bob's `delete(1)` are concurrent. When Alice receives Bob's delete, she
transforms it against her own already-applied insert:

```
T(delete(1), insert(0,'X')) = delete(2)   # the insert at 0 pushed the E to index 2
```

Alice applies `delete(2)` to `"XHELLO"` → deletes the `E` → `"XHLLO"`. Bob
applies Alice's insert (transformed against his delete) and also lands on
`"XHLLO"`. They converged *and* preserved intent. That is OT working.

![OT insert-vs-insert: Alice inserts at index 2 while Bob inserts at index 1; Bob's op is transformed to index 3 on Alice's replica so both converge to the same string with both characters.](assets/crdts-and-operational-transformation/02-ot-transform.svg)

OT's appeal is real: operations stay tiny (a position and a character), the
document carries **no extra per-character metadata**, and the model maps cleanly
onto how text editors already think. That is why OT shipped first and powered the
first generation of real collaborative editors. The pain shows up next.

---

## 5. Why peer-to-peer OT is hard: TP1 and TP2

OT lives or dies by one function, `T`. For it to converge, `T` has to satisfy two
properties. They look harmless written down, and getting the second one right has
defeated a string of published papers.

**TP1 — convergence (transform against one concurrent op).** Two replicas start
from the same state, each applies its own op, then each receives and transforms
the other's op. TP1 says both must end up identical:

```
apply(apply(s, a), T(b, a)) == apply(apply(s, b), T(a, b))
```

Walk it with a concrete pair. Shared state `s = "abc"`. Alice does
`a = insert(0, 'X')`; Bob concurrently does `b = insert(1, 'Y')`.

- **Alice's path.** She applied `a` → `"Xabc"`. Bob's `b` arrives. The `X` she
  inserted at index 0 sits to the left of Bob's index 1, so his op has to shift
  right by one: `T(b, a) = insert(2, 'Y')`. Apply to `"Xabc"` → **`"XaYbc"`**.
- **Bob's path.** He applied `b` → `"aYbc"`. Alice's `a` arrives. Her insert at 0
  is left of his at 1, so it is unaffected: `T(a, b) = insert(0, 'X')`. Apply to
  `"aYbc"` → **`"XaYbc"`**.

Both land on `"XaYbc"`. The two divergent paths rejoined — that is the "diamond,"
and every OT system needs it. (Same shape as the worked example in Section 4, now
stated as a law.)

**TP2 — order independence (transform against two).** Now add a third site. Carol,
concurrently, does `c = insert(2, 'Z')`. Carol's op has to be folded in *after*
both `a` and `b` — and here is the problem: different replicas may have folded `a`
and `b` in different orders before `c` shows up. A replica that integrated `a`
then `b` computes `T(T(c, a), T(b, a))`; one that integrated `b` then `a` computes
`T(T(c, b), T(a, b))`. TP2 is the demand that both land `c` in the *same* place:

```
T(T(c, a), T(b, a)) == T(T(c, b), T(a, b))
```

![TP1 closes a diamond after one transform: "abc" with insert(0,X) and insert(1,Y) converges to "XaYbc" by either path. TP2 asks a third op c=insert(2,Z) to land in the same place whether a replica folded a-then-b or b-then-a.](assets/crdts-and-operational-transformation/07-tp1-tp2.svg)

Two things make TP2 the hard one:

- **It only appears peer-to-peer, with three or more sites.** With two sites there
  is never "two other ops to fold against." And with a central server (next
  section) every replica integrates in the *server's* order, so the two sides of
  the equation never both occur. TP2 is precisely the tax for having no referee.
- **A position is a lossy fingerprint of intent.** Once you transform `c` past
  `a`, you overwrite `c`'s stored position with a new integer and throw away the
  record of where it began. Folding it past `b` next can need exactly the
  information you just discarded. For inserts alone, a careful and globally agreed
  tie-break survives this; the moment you add deletes and overlapping ranges, the
  cases multiply and the "right" transform stops being obvious.

How bad is it in practice? Bad enough that you cannot verify it by eye:

> **TP1 is tractable. TP2 is brutally hard to satisfy.** Imine, Rusinowitch,
> Oster, and Molli (2003) fed several *published, peer-reviewed* transform
> functions to an automated theorem prover and found that they **violate TP2** and
> can diverge — the bugs were subtle enough to pass both human review and peer
> review. The original dOPT algorithm (1989) shipped with a known counterexample.
> Correct peer-to-peer OT for real text is a research problem, not an afternoon's
> work.

So how did real products ship on OT at all? They arranged never to need TP2.

---

## 6. Jupiter: OT with a central server

The Jupiter system (Xerox PARC, 1995) made the observation that rescued OT for
production: **if every client only ever synchronizes with one central server, you
never need TP2.** The server imposes a single total order, every client integrates
ops in that one order, so the two sides of the TP2 equation never both occur. Each
client only ever transforms against *one* other party — the server — which is just
TP1.

But "transform against the server" hides the actual mechanism, and the mechanism
is the whole point. Here it is concretely, reusing the edits from Section 5.

**Setup.** Shared document `"abc"` at revision 0. Alice will insert `X` at index 0;
Bob will insert `Y` at index 1; they type at the same instant. Each client keeps a
**pending list** — ops it has applied locally and sent, but that the server has not
yet acknowledged.

1. **Local edit, instant.** Alice applies `a = insert(0,'X')` to her own screen →
   `"Xabc"`, and sends `a` to the server tagged *"based on revision 0."* Her
   pending list is `[a]`. Bob, at the same moment, applies `b = insert(1,'Y')` →
   `"aYbc"`, sends it *"based on revision 0,"* pending `[b]`. Neither waited for a
   round trip — that is the product requirement from Section 1.
2. **The server linearizes.** Say `a` reaches the server first. The server applies
   it to `"abc"` → `"Xabc"` and stamps it **revision 1**. Then `b` arrives, still
   tagged *"based on revision 0"* — but the server has already moved to revision 1.
   So it transforms `b` against everything that landed since revision 0 (just `a`):
   `T(b, a) = insert(2,'Y')`. It applies that → `"XaYbc"` and stamps it
   **revision 2**. The server's order is now fixed: `a`, then `b'`.
3. **Bob receives `a` (revision 1).** Bob still has `b` pending, so he cannot apply
   `a` blindly — his local text already contains `b`. He transforms the incoming op
   against his pending list, *and* his pending list against the incoming op:
   - `T(a, b) = insert(0,'X')` (index 0 is left of 1, unaffected) → apply to
     `"aYbc"` → **`"XaYbc"`**.
   - His pending `b` is rebased onto the new reality: `T(b, a) = insert(2,'Y')`.
     When the server later acks it as revision 2, it matches and pending empties.
4. **Alice receives `b'` (revision 2)** plus the ack for `a`. The ack clears `a`
   from her pending list, so there is nothing left to transform against; she
   applies `b' = insert(2,'Y')` to `"Xabc"` → **`"XaYbc"`**.

Everyone ends at `"XaYbc"`, and **no step ever transformed against more than one op
at a time.** That is the whole trick: the server's total order means each client
only reconciles its own small pending tail against one incoming op — TP1, never
TP2.

![Jupiter exchange timeline: Alice and Bob edit "abc" locally and instantly; the server linearizes a (rev 1) then b'=T(b,a) (rev 2); each client transforms the incoming op against its own pending ops and converges on "XaYbc" using only pairwise (TP1) transforms.](assets/crdts-and-operational-transformation/08-jupiter-exchange.svg)

**What if Alice and Bob edit the same spot?** The walkthrough above was the easy
case: the two inserts were at different indices (0 and 1), so the transform was a
plain shift and nothing had to decide an order. The interesting case is when both
target the *same* index, because then the transform has to decide *whose character
goes first* — and the server's ordering alone does not answer that. This is where
the deterministic tie-break from Section 4 earns its keep.

Run it. Shared `"abc"` at revision 0. Both insert at index 1, concurrently: Alice
`a = insert(1,'X')`, Bob `b = insert(1,'Y')`. Fix the tie-break exactly as in
Section 4 — "lower site id keeps the position, higher one shifts right" — with
Alice < Bob.

1. **Local, instant.** Alice → `"aXbc"`, pending `[a]`. Bob → `"aYbc"`, pending `[b]`.
2. **Server.** `a` arrives first → apply, revision 1, state `"aXbc"`. Then `b`
   arrives based on revision 0, so it is transformed against `a`. Same position, and
   Bob > Alice, so `b` shifts: `T(b, a) = insert(2,'Y')`. Apply → `"aXYbc"`,
   revision 2.
3. **Bob receives `a` (revision 1)** with `b` still pending. He transforms the
   incoming op against his pending op using the *same* rule: same position, Alice <
   Bob, so `a` keeps the spot — `T(a, b) = insert(1,'X')`. Apply to his `"aYbc"` →
   `"aXYbc"`. (His pending `b` rebases to `insert(2,'Y')`, which the revision-2 ack
   then matches.)
4. **Alice receives `b'` (revision 2)** after her `a` is acked: apply
   `insert(2,'Y')` to `"aXbc"` → `"aXYbc"`.

Both converge on `"aXYbc"` — Alice's `X` before Bob's `Y`. What made them agree is
*not* the server's order by itself; it is that **the server and every client apply
the same deterministic tie-break.** Drop it and they diverge: a replica that naively
"puts the other person's character after mine" would leave Bob at `"aYXbc"` while
Alice sits at `"aXYbc"` — identical edits, two different documents. So the division
of labor is: the server linearizes *which* op is transformed against which, and the
tie-break decides the *order at a tie*. You need both. (CRDTs solve this exact
sub-problem in Section 10 by baking a site id into each character's position id —
same tie-break, different machinery.)

The conceptual contrast — one client/server channel versus an all-pairs mesh — is
the earlier picture:

![Jupiter / central-server OT: each client transforms only against the server's linearized op stream, reducing the problem to a two-party transform that needs only TP1. Peer-to-peer OT (right) requires every pair to transform, needing the hard TP2 property.](assets/crdts-and-operational-transformation/03-jupiter-vs-p2p.svg)

This is the model behind the products you have actually used:

- **Google Wave**, then **Google Docs**, use server-mediated OT exactly as above:
  the editor holds a pending tail of unacknowledged local ops, the server
  linearizes, and clients transform incoming ops against that tail. TP2 never
  enters the picture.
- **Apache Wave**, **ShareDB / ot.js**, and **Etherpad** (whose changeset model
  is a close cousin of OT) all rely on a single authoritative server running this
  loop.

What does the server cost you, and what does it buy? It buys away the entire TP2
problem, and it gives you a canonical state for free — snapshots, history, and
access control all live in one place. It costs you the very thing CRDTs are about
to give back: **you cannot edit while partitioned from the server for long.** A
client can buffer a few seconds of pending ops and transform them on reconnect,
but a three-hour offline session produces a pending tail the server's linear
history has no clean way to fold back in. The server that makes OT easy is the same
server that makes OT bad at offline.

> **The key point.** Production OT is almost never the peer-to-peer OT of the
> textbook. It is Jupiter-model OT: a central server linearizes operations so
> each client needs only the easy convergence property (TP1). The hard property
> (TP2) is the price of true serverless, peer-to-peer editing — and that
> difficulty, together with the offline limitation above, is a big part of why
> CRDTs were invented.

That last clause is the bridge. CRDTs were created to make peer-to-peer,
multi-master, offline-capable collaboration tractable *without* a linearizing
server and *without* TP2.

---

## 7. CRDTs: make operations commute

Take exit #2 from Section 3, and start from the exact race Jupiter just solved with
a server. Shared `"abc"`; Alice inserts `X` and Bob inserts `Y` at the **same spot**
(index 1), concurrently. OT needed a central server to linearize them and a
tie-break to order them. CRDTs need neither. Here is the same race, solved the CRDT
way, in three moves.

**Move 1 — give every character a stable identity.** Stop addressing characters by
index. Store the document as a *set of elements*, each a pair `(id, char)`, where
the `id` sorts the character into reading order *and never changes*. Picture `"abc"`
as three elements whose ids sort `a < b < c`. Reading the document means: sort the
elements by id, emit the characters. (How you mint these ids — so you can always
squeeze a new one strictly between two existing ones — is the real machinery, and it
is Section 10. For now just assume such ids exist, and that each carries the site id
of whoever created it, to break ties.)

**Move 2 — make each edit create an element, addressed by id, not index.**

- Alice's insert is "add element `(idX, 'X')`," where `idX` sorts strictly between
  `id(a)` and `id(b)` and carries Alice's site id.
- Bob's insert is "add element `(idY, 'Y')`," where `idY` also sorts between
  `id(a)` and `id(b)` and carries Bob's site id.

Both new ids land between `a` and `b`. They would tie — except the site id inside
each breaks it: Alice < Bob, so `idX < idY`.

**Move 3 — watch it converge with no server and no transform.**

- Alice applies her own insert → `{a, X, b, c}`. Bob's element `(idY,'Y')` arrives;
  she adds it to the set → `{a, X, Y, b, c}`. Sort by id → `"aXYbc"`.
- Bob applies his own insert → `{a, Y, b, c}`. Alice's element `(idX,'X')` arrives;
  he adds it → `{a, X, Y, b, c}`. Sort by id → `"aXYbc"`.

Both reach `"aXYbc"` — the *same* answer Jupiter computed — but notice what is gone.
No server, no revision numbers, no pending list, no transform function. Each replica
just **added an element to a set and sorted.** And because the result is a set
ordered by stable ids:

- **Order does not matter.** Whether Alice's element or Bob's arrives first, set
  membership is identical.
- **Duplicates do not matter.** Adding `(idX,'X')` twice is the same as adding it
  once; a set already ignores repeats.

That is the whole idea: **design the operation so that concurrent operations
commute,** and "same set of updates" trivially implies "same state" — SEC by
construction. No transform is needed because the stable id removed the moving target
that made transforms necessary in the first place (Section 3).

The tie-break did not disappear; it *moved*. In OT, a function decided order at
merge time; in a CRDT, the order is frozen into each element's id the moment it is
created. That single move — **identity instead of position** — is what makes the
rest of CRDTs work. It is exactly the sub-problem from Section 6's punchline, now
solved by putting the tie-break inside the identity rather than computing it in a
transform.

Now, two ways to package this idea. Telling them apart is one of the most testable
things in the whole topic — and the same `"abc"` example shows both.

**State-based — Convergent Replicated Data Type (CvRDT).** Replicas exchange their
*entire state* and **merge**. For our example the state is the element set, and
`merge` is **set union**: Alice ships `{a, X, b, c}`, Bob ships `{a, Y, b, c}`, and
either side unions them into `{a, X, Y, b, c}` → `"aXYbc"`. For convergence, `merge`
must form a **join-semilattice** — it must be:

- **commutative:** `merge(a, b) == merge(b, a)`
- **associative:** `merge(a, merge(b, c)) == merge(merge(a, b), c)`
- **idempotent:** `merge(a, a) == a`

Set union satisfies all three, and the state only ever grows (it evolves
**monotonically** "up" the lattice). Under those laws it does not matter what order
states arrive in, whether they arrive twice, or whether the network reorders or
duplicates them. Merge is the **least upper bound** of the two states. This is why
CvRDTs survive the flakiest possible transport — gossip, anti-entropy, "resend
everything periodically": duplication and reordering are *free*, because merge is
idempotent and commutative.

**Operation-based — Commutative Replicated Data Type (CmRDT).** Instead of shipping
the whole set, ship the *operation* — "add element `(idX,'X')`" — and let each
replica apply it. Smaller messages, but the network now owes you more: operations
must be delivered **reliably, exactly once, in causal order** (an operation's causal
predecessors arrive before it). In our example, "delete the element `(idX,'X')`"
must never arrive before the add that created it, or the replica has nothing to
delete. That delivery guarantee is exactly **causal broadcast** — which is where
this note plugs into **F9 (Messaging and streams)**.

![The CvRDT join-semilattice: merge is the least upper bound. Whatever order replica states arrive in, and however many times, merge climbs to the same top state — the algebraic reason state-based CRDTs converge.](assets/crdts-and-operational-transformation/04-semilattice.svg)

> **The duality in one line.** State-based CRDTs put the work in the merge
> function and ask almost nothing of the network — gossip the whole state, merge
> is a least-upper-bound, duplicates and reordering are harmless. Op-based CRDTs
> put the work in the network — ship small operations, but you owe them reliable,
> exactly-once, causal delivery. The two are provably equivalent in
> expressiveness; you choose based on whether your bottleneck is bandwidth or
> delivery guarantees.

We took the laws on faith here using set union. The next section makes them
concrete on the two simplest types — counters and sets — so you can see the
semilattice in your hands, and Section 10 returns to the hard part this section
waved at: actually minting those dense, always-squeezable character ids.

---

## 8. State-based CRDTs, concretely

Section 7's merge was set union — add `(idX,'X')` to the element set, merge by
unioning two sets, done. Any operation that only *grows* a set fits this shape
perfectly. The moment you want something that *accumulates* — a **counter** —
set union breaks down, and you need to see why before you can see the fix.

Alice increments once from `0`; her counter is `1`. Bob increments once; his
counter is also `1`. You merge by... what? `max(1, 1) = 1` (wrong, you lost an
increment), or `sum(1, 1) = 2` (right here, but if both were gossiping the same
replica's state you just doubled it). The root issue: **a single integer does
not record who contributed each increment**, so you cannot tell two separate
increments from the same one seen twice.

**G-Counter (grow-only counter).** Stop sharing one number; start sharing
*attribution*. Store a vector, one slot per replica. Replica `i` is the *only*
writer of its own slot:

```
state:  P = [p_0, p_1, ..., p_{N-1}]   # p_i = increments made by replica i
value:  sum(P)
inc()   on replica i:  P[i] += 1
merge(P, Q):  for each i: R[i] = max(P[i], Q[i])   # elementwise max
```

Alice increments → `P = [1, 0]`. Bob increments → `Q = [0, 1]`. Merge →
`[max(1,0), max(0,1)] = [1, 1]`, value = 2. Receive the same gossip ten times?
`max(1,1) = 1` per slot — idempotent, still 2. Because each replica owns one
slot and no one overwrites anyone else's count, elementwise `max` is
commutative, associative, and idempotent — a clean semilattice by construction.

![G-Counter merge: each replica owns one slot of the vector; merge takes the elementwise maximum, so concurrent increments on different replicas both survive and the totals converge.](assets/crdts-and-operational-transformation/05-gcounter.svg)

**PN-Counter (increment and decrement).** You cannot decrement a G-Counter —
`max` would lose the decrement. So keep *two* G-Counters: `P` for increments, `N`
for decrements. The value is `sum(P) - sum(N)`; merge each one elementwise. This
is the core move: a type you cannot build directly becomes two copies of a type
you can.

**G-Set (grow-only set).** `merge = set union`, which is commutative, associative,
and idempotent. Trivially a CRDT — but you can never remove an element.

**2P-Set (two-phase set).** Add a second G-Set of *tombstones* (removed elements).
An element is present if and only if it is in the add-set and not in the
remove-set. Now you can remove — but once removed, an element can never be
re-added, because its tombstone is permanent. This is your **first encounter with
tombstones**, and with their cost (Section 11).

**LWW-Element-Set / LWW-Register.** Attach a timestamp to each add and remove; on
conflict, the higher timestamp wins. This is deterministic and commutative *if*
you have a total order on timestamps — for example a Lamport clock plus a
replica-id tie-break (note the dependency on F7's logical clocks). The cost: a
genuinely concurrent add and remove resolve by clock, so one user's action is
silently discarded. That is "convergent, but an intention was dropped."

**MV-Register (multi-value register).** Instead of picking a winner on concurrent
writes, *keep all concurrent values* and surface them to the application — this is
what Dynamo/Riak "siblings" are. Convergence is preserved; the conflict is handed
to the app or user to resolve. This is the honest choice when silently dropping a
value is unacceptable.

The pattern across all of these: **make each replica the sole owner of the part of
the state it mutates, then make merge a per-part least-upper-bound.** When that is
impossible — decrement, remove, overwrite — you either add tombstones, add
per-write metadata (timestamps or dots), or keep multiple values. There is no free
lunch: every "remove" or "overwrite" you want costs metadata that lives forever,
or until you can prove it safe to drop (Section 12).

---

## 9. Op-based CRDTs and why F9 shows up here

Op-based CRDTs ship operations, not whole states. An op-based counter just
broadcasts `+1`, and every replica applies every `+1` it receives. Tiny messages.
But look at what correctness now requires:

- **Exactly-once delivery.** If a `+1` is delivered twice, the counter is wrong.
  (Contrast the state-based counter, where re-merging the same state is a no-op —
  idempotence made duplicates free. Op-based gives that up.)
- **Causal-order delivery.** For richer types, an operation can reference state
  created by an earlier operation — "delete the element that op X added." If the
  delete arrives before the add, the replica has nothing to delete. So operations
  must arrive after their causal predecessors.

Concrete failure without causal order: Alice inserts `(idX,'X')` into the
sequence CRDT from Section 7 (op A1, timestamped first). She then deletes it
(op A2, referencing `idX`). Bob's network layer delivers A2 first. Bob has no
`(idX,'X')` in his element set, so the delete is silently a no-op. Then A1
arrives — Bob now has `(idX,'X')` permanently inserted, undeleted. Alice has
deleted it. Two replicas, different documents. Causal ordering (A1 must arrive
before A2 at every replica) is the only thing that prevents this.

Both requirements are exactly the contract of **reliable causal broadcast**, the
messaging primitive from F9. That seam is worth naming out loud: *an op-based CRDT
is only as correct as the delivery layer beneath it. It assumes exactly-once
causal broadcast, which is why op-based designs lean on a log or a broadcast
protocol that guarantees causal order — Kafka with per-key ordering, a CRDT-aware
sync protocol, or vector-clock-tagged messages that the receiver buffers until
they are causally ready.*

**Delta-state CRDTs — the production middle ground.** Pure state-based CRDTs are
correct but wasteful: gossiping a 10 MB document to propagate one keystroke is
absurd. **Delta-CRDTs** (Almeida, Shoker, Baquero, 2018) ship only the small
*delta* of the state that changed, while keeping state-based merge semantics — so
they retain idempotent, order-independent merge and tolerate a lossy network via
periodic full anti-entropy. This is what most serious production CRDT systems
actually use, including the internals of libraries like Yjs, which propagate
compact incremental updates but reconcile like a state-based type. Know the three
points on the spectrum: **pure state-based** (robust, fat), **pure op-based**
(lean, demanding network), **delta-state** (the pragmatic blend).

---

## 10. The hard case: sequences and text

Counters and sets are warm-ups. The reason this topic is genuinely hard — the
reason papers were still being published in the 2020s — is **ordered sequences**:
text, lists, the actual document inside a document editor.

The challenge from Section 3 is that indices shift. The CRDT answer: **give every
element a globally unique, immutable identifier that encodes its position through
a *dense total order*** — meaning that between any two identifiers you can always
mint a new one that sorts strictly between them. Then:

- **Insert** between neighbors `L` and `R` = mint a new id strictly between
  `id(L)` and `id(R)`, and attach the character. Position is baked into the id and
  never shifts when other characters are inserted or deleted elsewhere.
- **Delete** = mark the element's id as a tombstone. You cannot physically remove
  it yet, because a concurrent insert might reference it as a neighbor.
- **Read** = sort all non-tombstoned elements by id and emit their characters.

Because ids are unique and totally ordered, two replicas that have seen the same
set of inserts and deletes sort to the same string. No transformation. SEC by
construction.

**What does "mint an id between two others" actually look like?** Step through
the same `"abc"` example to make it concrete. Say the three elements already
have integer position ids: `id(a) = 10`, `id(b) = 20`, `id(c) = 30` (picked at
doc creation, arbitrary as long as they are ordered).

Alice wants to insert `X` between `a` and `b`. She picks any integer strictly
between 10 and 20 — say `15`. Her insert op is: add element `(15@Alice, 'X')`.
Reading order: `10 < 15 < 20 < 30` → characters `a, X, b, c` → `"aXbc"`.

Bob, concurrently, also inserts between `a` and `b` and also picks `15`.
His insert op: `(15@Bob, 'Y')`. Same integer, different site id — but both
replicas carry the compound key `(integer, site_id)` as the position id. Alice
< Bob by site id, so `(15@Alice) < (15@Bob)`. Reading order: `a (10), X (15@Alice),
Y (15@Bob), b (20), c (30)` → `"aXYbc"`. No server, no transform — same
answer as Jupiter's same-position case in Section 6.

Now the long-term problem. Keep inserting between `a` and `b`. Someone inserts
at 12, then between 12 and 15, then between 13 and 14. Eventually there is no
integer left between two neighbors: the gap is exhausted. Real systems solve this
by making ids *variable-length* (Logoot/LSEQ use lists of integers, so you can
always append another level: `[15, 7]` sits between `[15]` and `[16]`), or by
abandoning global position entirely and recording only *which element you inserted
after* (WOOT, RGA). The trade-off: variable-length ids stay unique and dense, but
grow with the depth of insertions; neighbor-reference ids stay small, but require
walking a linked structure to read order. Each of the algorithm families below
picks a different point on that trade-off.

![Sequence CRDT: every character gets a unique, densely-ordered position identifier. Inserting between two characters mints a new id strictly between their ids, so concurrent inserts never shift existing positions and all replicas sort to the same string.](assets/crdts-and-operational-transformation/06-sequence-crdt.svg)

The whole family of sequence CRDTs is just different schemes for minting those
dense identifiers and breaking same-spot ties:

- **WOOT** (2006) — the first; each character references its left/right neighbors
  directly. Correct but heavy.
- **Treedoc** (2009) — ids are paths in a binary tree; insert = pick a child path
  between neighbors. Needs periodic rebalancing.
- **Logoot / LSEQ** (2009 / 2013) — ids are lists of integers ("fractional"
  position vectors); allocate a new integer list between two existing ones. LSEQ
  adapts the allocation strategy to keep ids from growing too fast.
- **RGA — Replicated Growable Array** (2011) — each element has a unique timestamp
  id and a reference to the element it was inserted after; widely used (Automerge's
  text is RGA-flavored).
- **YATA — Yet Another Transformation Approach** (2016) — the algorithm behind
  **Yjs**, tuned to keep metadata small and integration fast.
- **Fugue** (2022) — designed specifically to avoid the *interleaving anomaly*
  (below) while staying efficient.

> **The interleaving anomaly — a subtle, very askable bug.** Two users
> concurrently type two different words at the *same* cursor position. Alice types
> `"Hello"`, Bob types `"World"`, both starting between the same two characters. A
> correct merge keeps each word intact: `"HelloWorld"` or `"WorldHello"`. A
> *naive* dense-id scheme can instead produce `"HWeolrllod"` — character-level
> interleaving of the two words into nonsense. Kleppmann et al. (2019),
> *Interleaving anomalies in collaborative text editors*, showed that Logoot and
> LSEQ suffer the worst form, that RGA is better, and motivated interleaving-free
> designs like Fugue. This is the textbook case of **"convergent but wrong"**:
> every replica agrees on `"HWeolrllod"`, so SEC is satisfied — and the result is
> garbage no human meant. Convergence is necessary, not sufficient; intention
> preservation is a separate, harder bar.

---

## 11. Tombstones, garbage, and metadata bloat

This is where production CRDT work actually lives. Demos never show it; a real
system depends on it.

**Why you cannot just delete.** In a sequence CRDT, deleting a character means
tombstoning it, not removing it, because a concurrent insert on another replica
may name that character as its left or right neighbor. Physically remove it and
the arriving insert dangles. So deleted elements linger as tombstones. A document
that a user has edited heavily for a year can carry **far more tombstones than
live characters** — the live document is 5 KB and the CRDT state is 5 MB.

**Metadata per character.** Every live character also carries its unique id, its
origin replica, a logical timestamp, and neighbor references. For a single Latin
character (one byte of "real" content), the metadata can be tens of bytes. Early
Automerge famously turned a few hundred KB of text into hundreds of MB of in-memory
structure before its columnar-encoding rewrite. The fixes are real engineering,
not a footnote:

- **Run-length / columnar encoding.** Consecutive characters typed by the same
  author with sequential ids compress into a single run. Automerge's binary format
  and Yjs both do aggressive structure-sharing and run encoding. This is the
  difference between CRDT text being a toy and being shippable.
- **Tombstone compaction.** Once you can *prove* no future operation will ever
  reference a tombstone, you may physically remove it. Proving that needs causal
  stability (Section 12).

**Per-replica metadata.** Many CRDTs track a counter or vector entry per replica
id. Spin up a fresh replica id on every browser tab, every mobile reinstall, every
CI run, and the vector grows without bound. This is **replica-id explosion**, and
it has taken down real systems. Riak's early CRDT work hit *sibling explosion* —
concurrent writes spawning ever more conflicting versions — and the fix was
**dotted version vectors** (next section), which track causality precisely enough
to prune. The operational rule: **treat replica/actor ids as a scarce, long-lived
resource; never mint a new one per session.**

> **The summary that matters.** CRDTs move the cost you can see — a merge-conflict
> prompt — into a cost you cannot see until it pages you: unbounded metadata and
> tombstone growth. The real engineering in a production CRDT is not the merge
> function. It is the encoding, the garbage collection, and proving when state is
> finally safe to forget.

---

## 12. Causal stability: when is it safe to forget?

To garbage-collect a tombstone or prune metadata, you have to answer one question:
**has every replica seen this operation, such that no future operation can ever
depend on it or arrive before it?** When the answer is yes, the operation is
**causally stable**, and its bookkeeping can be collapsed.

The machinery is the logical clocks from F7:

- **Version vector / vector clock.** Each replica tracks, per replica, the highest
  operation counter it has seen from that replica. Comparing two vectors tells you
  whether one happened-before the other, or whether they are **concurrent**. This
  is how a CRDT decides two operations raced (so both must be kept and merged)
  versus one supersedes the other.
- **Dotted version vectors (DVV).** A version vector summarizes a *contiguous*
  prefix of a replica's history; it cannot say "I have ops 1, 2, and 4 but not 3."
  A **dot** is a single `(replica, counter)` event; a DVV is a version vector plus
  a set of dots for the gaps. DVVs let a system track exactly which writes are
  causally dominated and which are true concurrent siblings — which is precisely
  what stopped Riak's sibling explosion. Know the name and the problem it solves.
- **Causal-stability cut.** Take the elementwise *minimum* across all replicas'
  version vectors: every operation below that watermark has been seen by everyone,
  and is therefore safe to compact. This requires knowing the full replica set and
  hearing from all of them — which is exactly why an offline replica that never
  comes back (a phone thrown in a drawer) **blocks compaction forever**. It is a
  real operational headache, and systems bound it with replica expiry / eviction
  policies.

**Worked trace — watch the watermark.** Three replicas: Alice (A), Bob (B),
Carol (C). A version vector `{A:n, B:m, C:k}` means "I have seen `n` ops from
Alice, `m` from Bob, `k` from Carol."

```
Start: all VVs = {A:0, B:0, C:0}

T1: Alice inserts (idX,'X').  op = (A, seq=1)
    Alice's VV → {A:1, B:0, C:0}

T2: Alice's op arrives at Bob and Carol.
    Bob's VV   → {A:1, B:0, C:0}
    Carol's VV → {A:1, B:0, C:0}

T3: Alice tombstones (idX,'X').  op = (A, seq=2)
    Alice's VV → {A:2, B:0, C:0}
    (Bob and Carol have not received this yet.)

Alice wants to GC the tombstone — can she?
  Stability watermark = elementwise min of all VVs:
    min({A:2,B:0,C:0}, {A:1,B:0,C:0}, {A:1,B:0,C:0})
    = {A:1, B:0, C:0}

  Ops up to A:1 are stable. The delete (A:2) is NOT yet stable —
  Bob and Carol have not confirmed they have seen it. Alice must wait.

T4: Alice's delete arrives at Bob and Carol.
    Bob's VV   → {A:2, B:0, C:0}
    Carol's VV → {A:2, B:0, C:0}

  New watermark = min({A:2,...}, {A:2,...}, {A:2,...}) = {A:2, B:0, C:0}

  Now the delete (A:2) is stable. Alice's tombstone is safe to GC.
```

Now imagine Carol's device goes offline after T2 and never syncs T3/T4:

```
  Carol's VV stays at {A:1, B:0, C:0}
  Watermark for A = min(2, 2, 1) = 1   ← pinned at 1 forever.
  The delete (A:2) is never stable. GC is blocked until Carol returns
  or is evicted from the replica set.
```

This is the dark-replica problem in concrete numbers.

> **In an interview**, when asked "how does a CRDT garbage-collect," don't say "it
> deletes old data." Say: it can only reclaim state once an operation is *causally
> stable* — seen by every replica, so nothing can reference it again. It proves
> stability with version vectors, takes the minimum watermark across replicas, and
> compacts below it. The hard part is a replica that goes dark: it pins the
> watermark and blocks GC, so you need a replica-eviction policy. This is the same
> logical-clock machinery from F7, repurposed for safe forgetting.

---

## 13. OT vs. CRDT: the real tradeoff

Now you can run the comparison properly, instead of taking sides.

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

Around 2016 there was a loud "CRDTs will make OT obsolete" wave. The reality
settled into something more nuanced:

- For a **centralized web app where everyone is online** (Google Docs, an internal
  tool), **server-mediated OT — or even server-authoritative last-write-wins per
  property — is simpler and lighter** than a CRDT. You already have a server
  imposing order; the metadata tax of a CRDT buys you peer-to-peer and offline
  capability you are not using. **Figma**, tellingly, used *neither* a classic CRDT
  *nor* OT — they built a central server with **last-write-wins per
  object-property** plus **fractional indexing** for ordering, and said outright
  that a full CRDT was more machinery than they needed.
- For **offline-first, local-first, peer-to-peer, or decentralized** products — a
  mobile notes app that syncs after hours offline, a local-first tool, a
  collaborative app with no always-on server — **CRDTs are the right tool**, and
  modern libraries (Yjs, Automerge) finally made the metadata costs survivable via
  columnar encoding and delta sync. The *Local-first software* essay (2019) is the
  manifesto for this camp.

> **The decision in one sentence.** If you already have an always-online central
> server, reach for server-mediated OT or even per-field last-write-wins — it is
> lighter and the conflict surface is small. If you need offline editing,
> peer-to-peer sync, or no central authority, reach for a CRDT and budget for the
> metadata and garbage-collection work up front. The mistake is paying CRDT's
> metadata tax to get offline/P2P capability a centralized product never uses.

---

## 14. Rich data: maps, registers, move, undo

Real apps are not just text. You need maps, lists of objects, rich-text
formatting, nested JSON. CRDTs compose to handle these — and a few operations stay
stubbornly hard. Knowing *which* is a strong signal.

**JSON / document CRDTs.** Compose the primitives: a map CRDT whose values are
themselves CRDTs (registers, sequences, nested maps). **Automerge** gives you a
JSON-shaped document where every nested field is a CRDT; **Yjs** offers shared
types (`Y.Map`, `Y.Array`, `Y.Text`) you compose. Concurrent edits to *different*
fields merge trivially; concurrent edits to the *same* register fall back to LWW or
multi-value.

**Rich-text formatting.** Bold or italic over a *range* is hard because the range
is defined by endpoints that concurrent edits can move — the
intention-preservation problem again. The robust approach attaches formatting as
**marks anchored to character identities** (start and end anchored to specific
element ids), not to integer offsets, so a concurrent insert inside a bold range
stays bold. Peritext (Litt et al., 2022) is the reference design here.

**The two operations that stay genuinely hard:**

- **Move / reorder.** Moving an item in a list seems trivial but is a notorious
  CRDT trap. Two replicas concurrently move the same item to different places, and
  a naive implementation (delete-and-reinsert) can *duplicate* or *lose* it.
  Correct move CRDTs (Kleppmann's *Moving elements in list CRDTs*, 2020) treat move
  as a first-class operation with last-writer-wins on the item's position — never
  delete plus insert.
- **Undo / redo.** Selective undo in a multi-user CRDT — "undo *my* last action,
  not the document's last action" — requires tracking inverse operations and their
  causal context. It is solvable but easily gotten wrong, and a frequent source of
  "the document jumped" bugs.

Naming move and undo as the hard cases — and knowing the fix for move is "model it
as a position register with LWW, never delete-and-reinsert" — is what tells an
interviewer you have been past the demo and into the bug tracker.

---

## 15. Case studies

Be precise about what real systems actually do. Vague claims here are a tell.

**Google Docs / Google Wave — server-mediated OT.** Classic Jupiter model. A
central server linearizes operations into a total order; clients hold a pending
tail and transform incoming operations against it; only TP1 is needed. The
canonical "OT in production at scale" example.

**Etherpad — changesets, server-authoritative.** A changeset model (close cousin
of OT) reconciled through an authoritative server. Same shape: a central referee,
clients sending compact diffs.

**Figma — central server, LWW per property + fractional indexing (not classic
OT/CRDT).** Figma's engineering blog is explicit: each object is a map of
properties; on conflict the server applies **last-write-wins per property**; object
ordering uses **fractional indexing** (a position string between neighbors — the
same dense-order idea as sequence CRDTs). They deliberately chose *not* to
implement a full CRDT or OT because, with an always-online server, it was more
machinery than the problem needed. A clean example of the pragmatic non-CRDT.

**Yjs — op/delta-based CRDT (YATA), peer-to-peer capable.** The most widely
deployed open-source CRDT for collaborative editing; powers many editors
(ProseMirror/TipTap integrations, code editors). Heavy engineering on compact
encoding and fast integration; supports multiple network providers (WebRTC,
WebSocket, p2p).

**Automerge — state/op JSON CRDT, local-first.** A JSON-shaped document CRDT,
RGA-flavored text, columnar binary encoding to tame the metadata blow-up the early
versions suffered. The flagship of the local-first movement.

**Riak — state-based CRDTs (Riak DT) for a distributed KV store.** Production
counters, sets, maps, and registers built on Shapiro et al.'s CvRDTs; dotted
version vectors to control sibling explosion. The canonical "CRDTs in a database"
case.

**Redis Enterprise Active-Active (CRDB) — state-based CRDTs for geo-replication.**
Multi-master across regions with conflict-free types (counters, sets, etc.), so
each region writes locally and converges — F6 (replication) and F14 meeting.

**Cosmos DB / DynamoDB global tables / Cassandra — LWW registers.** Multi-master
KV with last-write-wins by timestamp (an LWW-Register CRDT, the simplest one).
Convergent, at the cost of silently dropping the losing concurrent write —
acceptable for many KV workloads, fatal for a text document.

---

## 16. Production failure modes

What actually pages you. Treat these as first-class, not an appendix.

- **Tombstone / metadata bloat.** State grows without bound as users edit and
  delete — the 5 KB document backed by 5 MB of CRDT. Symptom: sync payloads and
  load times creep up over a document's lifetime. Fix: columnar encoding,
  causal-stability-driven compaction, bounding document lifetime.
- **Replica/actor-id explosion.** A fresh replica id per tab, session, or reinstall
  inflates every version vector forever. Symptom: per-document overhead grows with
  *historical* user count, not active users. Fix: stable, reused, evictable replica
  ids.
- **Compaction blocked by a dark replica.** One replica that synced once and
  vanished pins the causal-stability watermark; nothing can be garbage-collected.
  Fix: replica expiry/eviction, with a policy for what happens if it ever returns.
- **Interleaving anomaly.** Concurrent same-position inserts shred two words into
  character soup. SEC holds; the result is nonsense. Fix: an interleaving-resistant
  sequence CRDT (RGA-family, YATA, Fugue), not Logoot/LSEQ for prose.
- **Convergent-but-wrong / lost intention.** LWW silently drops a concurrent edit;
  a "move" implemented as delete+insert duplicates or loses an item; a format range
  drifts onto the wrong text. Every replica agrees — on the wrong thing. Fix:
  multi-value registers where dropping is unacceptable, first-class move and
  format-anchor operations, and treating intention as a test target.
- **Causal-delivery violation (op-based).** The delivery layer reorders or drops an
  op-based message; a delete arrives before its add and is lost, or a duplicate
  double-applies. Fix: buffer until causally ready, dedupe by op id, or use a
  state-based/delta merge that tolerates the network.
- **Clock-driven mis-resolution (LWW).** Skewed wall clocks let a stale write win an
  LWW conflict. Fix: logical clocks (Lamport/HLC) with a replica-id tie-break,
  never raw wall-clock for ordering — straight from F7.
- **Initial-sync cost.** A new peer must download the full history/state of a
  long-lived document. Symptom: slow first open. Fix: snapshots plus incremental
  delta sync, server-side compacted baselines.

---

## 17. Interview framing

When a problem lands in this space, lead with the framing sentence, then
specialize:

> *Collaboration means letting every replica write locally and immediately, then
> converging without a coordinator and without asking the user to resolve a
> conflict. The two tools are OT — transform operations to fit the moved state,
> easy with a central server, hard peer-to-peer — and CRDTs — design the data so
> concurrent operations commute, native to offline and P2P, at the cost of
> metadata and garbage collection. Convergence is the easy half; preserving what
> the user meant is the half that ships bugs.*

**"Design Google Docs / a collaborative text editor."** Always-online, centralized
→ **server-mediated OT (Jupiter model)** is the classic answer: clients edit
optimistically, hold a pending tail, the server linearizes, clients transform
incoming operations against the tail (TP1 only). State a CRDT alternative (Yjs over
WebSocket) and why you might *not* need its P2P/offline powers if you have a server.
Mention cursors/presence as a separate, ephemeral, last-write-wins channel — do not
run them through the document CRDT.

**"Design a collaborative whiteboard / Figma clone."** Objects with properties →
**central server with LWW per property + fractional indexing for z-order/lists**,
exactly Figma's model. Cheaper than a full CRDT, and "two people drag the same
shape" resolving to one position is acceptable product behavior. Call out that
fractional indexing is the same dense-order idea as a sequence CRDT, minus the
tombstones.

**"Offline-first mobile notes / local-first app."** Now offline divergence for
hours is the requirement → **CRDT (Automerge/Yjs-style)**. Budget explicitly for
metadata, columnar encoding, tombstone GC, and stable replica ids. This is where
CRDTs earn their tax.

**"Multi-master geo-replicated key-value store."** Per-key conflict-free types →
**state-based CRDTs** (Riak DT, Redis Active-Active) or **LWW registers** (Cosmos,
Cassandra) if silently dropping a concurrent write is acceptable for the data. Tie
it to F6 (replication) and F7 (consistency): this is "AP with automatic,
deterministic conflict resolution."

**"Why not just use a transaction or a lock?"** Because it serializes writers and
needs a round trip, which kills local-edit latency and forbids offline editing.
Locking is F16's world (serialize, one writer); F14's world is "everyone writes,
converge after." Different invariant.

**"How does it garbage-collect / why does my CRDT doc keep growing?"** Tombstones
and per-element metadata accumulate; you can only reclaim once an operation is
**causally stable** (seen by all replicas, via version vectors / min watermark). A
dark replica blocks GC. Production fix: columnar encoding + replica eviction +
compacted snapshots.

**"Two users edited the same word at the same spot and got garbage."** The
interleaving anomaly — your sequence CRDT (likely Logoot/LSEQ) interleaves at the
character level. Switch to an RGA-family / YATA / Fugue design. Note that this is
"convergent but wrong": SEC is not the same as intention preservation.

---

## Staff signals (S1–S5)

From `rubric.md`, what an interviewer is reading for on this topic:

- **S1 — Vocabulary.** Strong eventual consistency; convergence vs. intention
  preservation; join-semilattice (commutative/associative/idempotent merge); CvRDT
  vs. CmRDT; TP1/TP2; Jupiter model; tombstone; dense position identifier /
  fractional indexing; version vector / dotted version vector; causal stability;
  interleaving anomaly. Mixing up "converges" with "preserves intent," or claiming
  peer-to-peer OT is easy, is a tell.
- **S2 — The OT↔CRDT duality, stated cleanly.** OT transforms the operation to fit
  a moved state (easy with a server, TP2-hard without); CRDTs make operations
  commute so order never mattered (native P2P/offline, metadata cost). Candidates
  who think CRDTs are simply "newer and better" miss why Google Docs and Figma
  deliberately did not use them.
- **S3 — Failure mode named first.** Lead with the cost: "to support offline
  editing we accept a CRDT, which means budgeting for tombstone bloat and
  causal-stability-based GC." Naming tombstone bloat, replica-id explosion, and the
  interleaving anomaly unprompted is the senior→staff jump.
- **S4 — Production calibration.** Cite what real systems do, accurately: Google
  Docs = server-mediated OT; Figma = central LWW-per-property + fractional indexing,
  *not* a classic CRDT; Yjs (YATA) and Automerge for local-first; Riak DT and Redis
  Active-Active for state-based KV CRDTs; Cassandra/Cosmos = LWW registers. Getting
  Figma's "we chose not to use a full CRDT" right is a strong signal.
- **S5 — Where it breaks at scale.** Metadata growth over a document's lifetime, GC
  blocked by a dark replica, initial-sync cost for long-lived docs, interleaving
  and convergent-but-wrong, the cost of causal broadcast for op-based types. The
  signal is that you have *operated* a sync engine, not only read the Shapiro paper.

---

## One sentence to take with you

**OT fixes the operation to fit a world that moved; CRDTs fix the world so the
operation always fits.** Both buy you "everyone writes, then converges with no
coordinator" — OT pays in a central referee and transform-function correctness,
CRDTs pay in metadata and garbage collection — and convergence is never the same
thing as preserving what the user meant.

Everything above is the proof of that one sentence.

---

## Further reading

- Ellis & Gibbs, *Concurrency Control in Groupware Systems* (1989) — dOPT / the
  origin of OT, and the algorithm later shown to have a TP2 counterexample.
- Nichols, Curtis, Dixon, Lamping, *High-Latency, Low-Bandwidth Windowing in the
  Jupiter Collaboration System* (1995) — the central-server model that made OT
  shippable.
- Sun & Ellis, *Operational Transformation in Real-Time Group Editors* (CSCW 1998)
  — the TP1/TP2 framing.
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

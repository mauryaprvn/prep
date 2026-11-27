# CRDTs and Operational Transformation

Alice and Bob both have the document `cat` open. Alice types `r` and sees `cart`. In the same second Bob types `s` and sees `cats`. Each of them saw their own letter appear at once, so for a moment two different documents exist. The document everyone wants at the end is `carts`.

![Two copies of "cat": Alice's copy becomes "cart" and Bob's becomes "cats". Last write wins keeps "cats" and loses Alice's r; a merge gives "carts".](assets/crdts-and-operational-transformation/01-two-copies-diverge.svg)

The simplest way to combine the copies is **last write wins**: whoever saves second overwrites the other. The result is `cats`, and Alice's `r` is gone even though Alice watched it appear on screen. That is a **lost update**, and in an editor users notice it.

Locking is the next idea: Bob waits until Alice is done. That costs a network round trip on every keystroke. At a 100 ms round trip, each letter appears a tenth of a second after the key press, and typing feels broken. A user on a plane can't take the lock at all.

So every copy applies its own edits immediately and sends them to the others afterwards. Copies disagree for a while, and that is the normal state of a collaborative editor. You need a merge that works for any two copies, never asks a person to choose, and ends with every copy holding the same text with both edits in it. Operational transformation (OT) and conflict-free replicated data types (CRDTs) are the two ways to build that merge, and they differ in one choice: what an edit uses to say where it goes.

## 1. Why an index breaks when it travels

An editor stores an edit as a position and a character. `insert(2, 'r')` means "put `r` at index 2", and `delete(1)` means "remove the character at index 1". That is the natural format, because the text buffer on your screen works that way. The trouble starts when the edit is sent to another copy.

Take `HELLO`. Alice runs `insert(0, 'X')` and gets `XHELLO`. At the same moment Bob runs `delete(1)` to remove the `E` and gets `HLLO`. Each copy then applies the other's edit exactly as it was sent.

![Alice's copy after insert(0,'X') is "XHELLO", where E has moved to index 2. Bob's delete(1) applied as sent deletes H and gives "XELLO". Shifted to delete(2), it deletes E and gives "XHLLO", the same text as Bob.](assets/crdts-and-operational-transformation/02-index-shift.svg)

Bob's copy applies `insert(0, 'X')` to `HLLO` and gets `XHLLO`, which is right. Alice's copy applies `delete(1)` and removes the `H`, because Alice's `X` pushed every character one place to the right and index 1 now holds `H`. The copies end as `XELLO` and `XHLLO`. Two things went wrong at once: the copies differ, and Alice's copy deleted a letter nobody chose to delete.

Those two failures name the two goals every technique in this note is judged by.

- **Convergence**: any two copies that have applied the same edits hold the same text.
- **Intention preservation**: each edit still does what its author meant. Bob meant "delete the `E`".

Convergence can be proved for an algorithm. Intention preservation is harder to pin down, and it is where most bugs come from, because all copies can agree on a text that nobody wanted. Section 11 shows a case.

> [!IMPORTANT]
> An index means something only in the version of the text it was read from. Once another edit lands first, the same number points at a different character.

There are two ways out.

1. Keep indexes, and when an edit arrives, shift its index to account for the edits that landed before it. Bob's `delete(1)` becomes `delete(2)` in Alice's copy, which deletes the `E`. This is **operational transformation**.
2. Stop using indexes. Give every character an id that never changes, and write each edit against an id: "delete the character with id 7". Other edits can't move an id, so there is nothing to shift. This is the **CRDT** approach.

> [!TIP]
> OT repairs the edit when it arrives. A CRDT changes the address so that nothing needs repair.

## 2. Operational transformation: shift the index on arrival

A **transform** function takes your edit and an edit that has already been applied to the text, and returns your edit rewritten for the text as it is now. It is written `T(mine, theirs)`.

You don't need a table of cases to write it. One question decides almost everything: did their edit happen to the left of my index?

![My edit targets d at index 3. Their insert at 1 moves me to 4. Their delete at 1 moves me to 2. Their edit at 5 leaves me at 3. At the same index, two inserts need a fixed ordering rule and two deletes make the second one do nothing.](assets/crdts-and-operational-transformation/03-transform-rules.svg)

An insert to your left pushes your target one place right. A delete to your left pulls it one place left. Anything to your right leaves your index alone, because characters before your target didn't move.

The only cases that need thought are edits at the same index:

- **Two inserts at the same index.** Both characters stay, and one of them has to go first. Every copy must make the same choice, or the copies diverge. The usual rule compares the ids of the two sites (users or devices): the lower site id goes first, and the other insert shifts one place right.
- **Two deletes at the same index.** Both users deleted the same character. The second delete must do nothing, or it removes the neighbour.
- **My delete, their insert at the same index.** Their new character went in front of my target, so my delete shifts right by one.
- **My insert, their delete at the same index.** They removed the character after my cursor. My insert still goes at the same index.

In code, with a `Site` field used only to break ties:

```go
type Op struct {
    Insert bool // false means delete
    Pos    int
    Char   rune
    Site   int
}

// transform rewrites mine so that it can be applied after theirs.
// ok is false when mine has become a no-op.
func transform(mine, theirs Op) (out Op, ok bool) {
    switch {
    case theirs.Pos > mine.Pos: // their edit is to my right
        return mine, true
    case theirs.Pos < mine.Pos: // their edit is to my left
        if theirs.Insert {
            mine.Pos++
        } else {
            mine.Pos--
        }
        return mine, true
    }
    // Same index.
    switch {
    case mine.Insert && theirs.Insert:
        if mine.Site > theirs.Site { // lower site goes first
            mine.Pos++
        }
    case !mine.Insert && theirs.Insert:
        mine.Pos++ // their character landed in front of my target
    case !mine.Insert && !theirs.Insert:
        return mine, false // we deleted the same character
    }
    return mine, true
}
```

Run the `HELLO` example through it. In Alice's copy, `transform(delete(1), insert(0, 'X'))` finds the insert to the left, so the delete becomes `delete(2)` and removes the `E`. In Bob's copy, `transform(insert(0, 'X'), delete(1))` finds the delete to the right, so the insert stays `insert(0, 'X')`. Both copies end as `XHLLO`.

> [!TIP]
> When you transform by hand, follow the character, not the number. Bob meant the `E`. Find the `E` in Alice's copy and read its index: 2. The rules above do the same lookup for a program, which has only the number.

OT keeps edits tiny (a position and a character) and stores nothing extra in the document, and it matches how editors already represent text. That is why OT shipped first. Its cost is that the transform function has to be exactly right, and "right" turns out to mean two separate properties.

## 3. Two copies must agree: TP1

Alice's copy applies Alice's edit `a` and then `T(b, a)`. Bob's copy applies Bob's edit `b` and then `T(a, b)`. If those two sequences end on different text, the copies have diverged, and nothing later will bring them back together. So the transform must satisfy **TP1** (transformation property 1):

```text
apply(apply(s, a), T(b, a)) == apply(apply(s, b), T(a, b))
```

![From "abc", Alice applies insert(0,'X') then insert(2,'Y'); Bob applies insert(1,'Y') then insert(0,'X'). Both reach "XaYbc".](assets/crdts-and-operational-transformation/04-tp1-diamond.svg)

Start from `abc`. Alice's `a = insert(0, 'X')` gives `Xabc`. Bob's `b = insert(1, 'Y')` arrives; Alice's `X` is to its left, so it becomes `insert(2, 'Y')`, and Alice's copy reads `XaYbc`. On Bob's side, `b` gives `aYbc`. Alice's `a` arrives; Bob's `Y` is to its right, so it stays `insert(0, 'X')`, and Bob's copy reads `XaYbc` too. The two paths meet at the same text, which is all TP1 asks.

> [!TIP]
> Test TP1 by brute force. Generate a random string and two random edits, with ties at the same index included on purpose, and check the equation. A few million cases run in seconds and catch most transform bugs, including a missing tie-break.

With two copies, TP1 is enough. A third copy adds a requirement that is much harder to meet.

## 4. Three copies without a server: TP2

Suppose there is no server. Alice, Bob, and Carol each send their edits straight to the other two, and the network delivers them in any order. Now a copy can receive two foreign edits before a third arrives, and different copies apply the first two in different orders. Alice's edit `x` then has to be transformed past Bob's `d` and Carol's `y`, and copy P does it in the order `d, y` while copy Q does it in the order `y, d`. **TP2** requires both orders to put `x` in the same place:

```text
T(T(x, d), T(y, d)) == T(T(x, y), T(d, y))
```

The transform from section 2 fails it.

![Three edits to "abc": Alice insert(2,'x'), Bob delete(1), Carol insert(1,'y'). Copy P applies Bob then Carol; Alice's x lands at index 1, ties with y, and the tie-break puts x first: "axyc". Copy Q applies Carol then Bob and gets "ayxc".](assets/crdts-and-operational-transformation/05-tp2-divergence.svg)

Start from `abc`. Alice inserts `x` between `b` and `c` (`insert(2, 'x')`). Bob deletes `b` (`delete(1)`). Carol inserts `y` between `a` and `b` (`insert(1, 'y')`). The intended result keeps `y` left of where `b` was and `x` right of it: `ayxc`.

- Copy P applies Bob's delete, giving `ac`, then Carol's insert, still `insert(1, 'y')` because the delete was at the same index, giving `ayc`. Alice's `x` arrives. The delete was to its left, so `x` moves from 2 to 1. Carol's `y` is also at 1, so the tie-break decides, and Alice's lower site id puts `x` first: `axyc`.
- Copy Q applies Carol's insert, giving `aybc`, then Bob's delete shifted to `delete(2)`, giving `ayc`. Alice's `x` arrives. Carol's `y` was to its left, so `x` moves from 2 to 3. Bob's shifted delete at 2 was to its left, so `x` moves back to 2: `ayxc`.

Both copies held `ayc` when Alice's edit arrived, and they still put `x` in different places. Copy P lost information when it shifted `x` past the delete: `x` and `y` ended up at the same index, and nothing in an index records that `x` belonged to the right of `b` and `y` to the left. The tie-break had to guess. Swap the site ids and you can build the mirror example where the guess fails the other way, so no ordering of sites fixes it.

Correct transforms for this case need extra information inside the operation, such as keeping deleted characters around as markers. Getting that right has a poor record. Imine, Rusinowitch, Oster, and Molli (2003) gave several published transform functions to a theorem prover and found TP2 violations in them, and the original OT algorithm, dOPT (1989), had a known counterexample. The broken functions had passed peer review.

> [!CAUTION]
> Peer-to-peer OT with three or more copies needs TP2, and published transform functions have failed it. Treat it as a research problem. If a design needs editing without a central server, use a CRDT (section 6).

Products that ship OT avoid TP2 instead of solving it. They make every copy apply edits in a single order.

## 5. A server that picks the order: Jupiter

The Jupiter system (Xerox PARC, 1995) puts a server in the middle. Clients send edits only to the server, and the server decides one order for all of them. A client never has to fold two foreign edits in an order that another client might have chosen differently, so TP2 never comes up. Each client only ever transforms against the server's stream, which is a two-party problem, and two parties need only TP1.

Each client keeps a **pending list**: edits it has applied locally and sent, which the server has not yet acknowledged. Follow the edits from section 3 through it. The document is `abc` at revision 0, Alice types `X` at index 0, and Bob types `Y` at index 1 at the same moment.

![Jupiter exchange: Alice and Bob apply their own edits at once and send them. The server applies a as revision 1, shifts b to insert(2,'Y') as revision 2. Bob's client transforms a against its pending b; Alice, with nothing pending, applies insert(2,'Y') as sent. Both reach "XaYbc".](assets/crdts-and-operational-transformation/06-jupiter-exchange.svg)

1. Each client edits locally. Alice's screen shows `Xabc` at once, and Alice's client sends `a = insert(0, 'X')` marked "based on revision 0". Bob's screen shows `aYbc`, and Bob's client sends `b = insert(1, 'Y')`, also based on revision 0. Nobody waited for the network.
2. The server orders them. `a` arrives first and becomes revision 1. `b` arrives based on revision 0, but the server is at revision 1, so it transforms `b` against everything since revision 0, which is just `a`. The result, `insert(2, 'Y')`, becomes revision 2.
3. Bob's client receives revision 1. Its copy already contains `b`, which is still pending, so it can't apply `a` as sent. It transforms `a` against the pending `b`: `Y` is to the right of index 0, so `a` stays `insert(0, 'X')`, and the copy becomes `XaYbc`. It also rebases the pending `b` past `a`, giving `insert(2, 'Y')`, which matches what the server stored. The acknowledgement for revision 2 then clears it.
4. Alice's client receives the acknowledgement for `a`, then revision 2. The acknowledgement empties its pending list, so `insert(2, 'Y')` applies as sent, and the copy becomes `XaYbc`.

Edits at the same index work the same way, with the tie-break from section 2 deciding the order. If both type at index 1, the server and Bob's client both apply "lower site first", so Alice's character goes first everywhere. The server's order decides which edit is transformed against which, and the tie-break decides the order of characters at a tie. You need both.

> [!TIP]
> Many implementations keep at most one edit in flight per client. While an edit waits for its acknowledgement, new keystrokes are combined into a single buffered edit and sent when the acknowledgement arrives. The client is then always in one of three states (synchronized, waiting, or waiting with a buffer), and the server transforms each incoming edit against a short tail. ot.js names its client states this way, and Google Wave's OT protocol made the same rule.

This is the design behind Google Docs and Google Wave, and behind ShareDB and Etherpad (Etherpad's changesets are a close relative of OT). The server also gives you one authoritative copy, so history, snapshots, and access checks live in one place.

The server also limits what OT can do. No two copies can merge without it: two laptops on the same plane can't sync with each other, only with the server once they land. A long offline session still works for plain text, but every buffered edit has to be transformed against everything that happened since its base revision, and the longer the gap, the further the merged result can drift from what the user meant. If documents are end-to-end encrypted, the server can't read edits, so it can't transform them. Those are the cases CRDTs were built for.

## 6. CRDTs: give each character an id that never moves

Take the second way out from section 1. Store the document as a set of pairs `(id, character)`, where each id is a number that never changes and the ids sort into reading order. Reading the document means sorting the pairs by id and printing the characters.

Start `abc` with ids 10, 20, and 30. Alice inserts `X` between `a` and `b`, so Alice's copy picks a number between 10 and 20: 15. Bob, at the same moment, inserts `Y` in the same gap and also picks 15. To make ids unique, each one carries the site that created it, so the pairs are `(15@A, X)` and `(15@B, Y)`. When the numbers are equal, the site decides: A sorts before B.

![The document "abc" has ids 10, 20, 30. Alice adds (15@A, X) and Bob adds (15@B, Y). Each copy holds the same five pairs and sorts them by id into "aXYbc".](assets/crdts-and-operational-transformation/07-stable-ids.svg)

Alice's copy adds its own pair, then Bob's when it arrives. Bob's copy does the same in the opposite order. Both now hold the same five pairs, so both sort to `aXYbc`. There was no transform, no server, and no revision number, and the arrival order never entered the result.

The tie-break is still there; it moved. In OT a function chose the order of `X` and `Y` when the edits met. Here the order was fixed in each character's id when the character was created, so when two copies meet there is nothing left to decide.

> [!TIP]
> Ask what an edit points at. If it points at a position, the position goes stale when other edits land, and something must transform it. If it points at an id, nothing goes stale.

Two parts are still missing. Integers between 10 and 20 run out after a few inserts, and deleted characters can't simply disappear. Section 10 deals with ids and section 12 with deletes. Before that, it helps to see why "add to a set and sort" always converges whatever the network does, because the same three rules apply to every CRDT.

## 7. Why a CRDT always converges

A network does three things to messages that a merge has to survive. It delivers them in a different order on different copies. It delivers some of them twice, because a sender retried. And a copy often learns about an update second-hand, bundled with other updates by a third copy that merged them first. A merge that gives the same result in all three situations converges no matter what the network does.

Each situation maps to one algebraic rule for `merge`:

- **Commutative**: `merge(A, B) == merge(B, A)`. Different arrival order doesn't matter.
- **Associative**: `merge(A, merge(B, C)) == merge(merge(A, B), C)`. Hearing updates through a third copy doesn't matter.
- **Idempotent**: `merge(A, A) == A`. Duplicate delivery doesn't matter.

Set union satisfies all three, which is why the copies in section 6 agreed. A state that only grows, with a merge that returns the smallest state containing both inputs, is called a **join-semilattice**. The term matters less than the behaviour: every merge moves a copy upward, and all copies end at the same top state once they have seen the same updates.

The guarantee has a name. A system has **strong eventual consistency** (SEC) when any two copies that have received the same set of updates are in the same state, immediately, with no further messages. The word set carries the definition: order and duplicates don't count.

> [!TIP]
> A network reorders, regroups, and repeats messages. The three laws are one answer each: commutative for reordering, associative for regrouping, idempotent for repeats.

Text needs more machinery than a set, so the next section applies these rules to the simplest types first: counters, single values, and sets.

## 8. Counters, registers, and sets

### Counters

A post's like counter runs on two replicas. Alice's replica counted 3 likes and Bob's counted 2, so the true total is 5. The replicas exchange state, and Bob's state happens to be delivered twice.

![Merging a like counter: with one number merged by +, the resend gives 7. Merged by max, Bob's likes are lost and the result is 3. With one slot per replica and max per slot, the result is 5 every time.](assets/crdts-and-operational-transformation/08-g-counter.svg)

A single number can't be merged correctly. Adding the two gives 5 once and 7 after the resend, because addition isn't idempotent. Taking the maximum survives the resend but gives 3, because it throws Bob's likes away. The number doesn't record who counted what, so the merge can't tell two replicas' likes apart from one replica's likes seen twice.

A **G-Counter** (grow-only counter) keeps one slot per replica, and each replica increments only its own slot:

```text
state:      P = [p_A, p_B, ...]       p_i = increments made on replica i
value:      sum(P)
increment:  P[me] += 1
merge:      R[i] = max(P[i], Q[i])    for every slot i
```

Merging `[3, 0]` with `[0, 2]` gives `[3, 2]`, value 5, and merging `[0, 2]` again leaves it at `[3, 2]`. Max per slot is safe because only one replica writes each slot and its count only grows, so the larger value in a slot is always the newer one.

A **PN-Counter** supports decrements by keeping two G-Counters, one for increments (`P`) and one for decrements (`N`). The value is `sum(P) - sum(N)`, and each half merges by max per slot. When a type can't be made directly, building it from two copies of a type that can is a common move.

### Registers

A **register** holds one value, such as a document's title. A **last-writer-wins (LWW) register** stores the value with a timestamp, and merge keeps the value with the larger timestamp. The timestamp should be a logical clock (a Lamport counter) with the site id as tie-break; wall clocks drift, and a replica with a fast clock would win every conflict. LWW converges, but when two people change the title at the same time, one change disappears without a trace.

A **multi-value (MV) register** keeps every value written concurrently and hands all of them to the application, which shows both or asks the user. Dynamo-style stores call these values siblings. Use it when silently dropping a write is unacceptable.

### Sets

A **G-Set** (grow-only set) merges by union and can never remove anything. A **2P-Set** (two-phase set) adds a second grow-only set of removed elements: an element is present if it is in the added set and not in the removed set. That allows removal, but once removed an element can never come back, because its entry in the removed set is permanent.

Shopping lists need re-adding, which leads to the **add-wins set**, also called the **OR-Set** (observed-remove set). Every add creates a unique tag, and a remove deletes only the tags its author has seen.

![Both copies start with milk#a1. Alice removes milk, which removes the tag a1. Bob adds milk, which creates the tag b1. The merge keeps tags a1 and b1 minus removed a1, leaving b1, so milk stays on the list.](assets/crdts-and-operational-transformation/09-add-wins-set.svg)

Both copies have milk with tag `a1`. Alice bought it and removes milk, which removes tag `a1`. Bob, who hasn't seen that, adds milk again, which creates tag `b1`. After the merge, milk is present because tag `b1` was never removed. Alice's remove applied only to the add Alice had seen, so Bob's later intention survives. If Bob removes milk after the merge, Bob's copy has seen both tags and removes both.

The tag is a pair of replica id and counter, such as `(A, 1)`. A pair like that names one event, and it is called a **dot**. Dots come back in section 12.

> [!TIP]
> Every CRDT in this section follows one recipe: give each replica its own part of the state, and merge part by part. Increments and adds fit the recipe directly. Decrements, removes, and overwrites need extra data that stays in the state: a second counter, a removed set, a timestamp, or a tag per add.

## 9. Sending state, operations, or deltas

So far, replicas have exchanged their whole state and merged it. That design is a **state-based CRDT**, also called a CvRDT (convergent replicated data type). Because merge obeys the three laws from section 7, the network can reorder, duplicate, and delay messages freely. Copies can gossip their state at random intervals and still converge. The cost is size: sending a 10 MB document to deliver one keystroke wastes bandwidth.

An **operation-based CRDT** (CmRDT, commutative replicated data type) sends the operation instead: "increment", or "add `(15@A, X)`". Messages are small, but the network has to do more work, because operations are not idempotent the way merges are:

- **Exactly-once delivery.** An increment delivered twice counts twice. Deduplicate by operation id.
- **Causal delivery.** An operation must arrive after every operation its author had already seen.

Without causal delivery, this can happen: Alice inserts `(15@A, X)` and then deletes it. Bob's copy receives the delete first. It has no `X`, so the delete does nothing. Then the insert arrives, and Bob's copy shows an `X` that Alice deleted. The copies now differ permanently.

The fix is the one [Multi-Leader Replication](../05-scaling-data/04-multi-leader-replication.md) builds in section 4: every operation carries a **version vector**, a map from each replica to the number of that replica's operations the author had seen, such as `{A: 7, B: 3}`. The receiver holds an operation in a buffer until its own vector has caught up. Section 5 of the same note explains how comparing two version vectors tells "happened before" apart from "concurrent".

A **delta-state CRDT** (Almeida, Shoker, and Baquero, 2018) combines the two. A replica sends only the part of its state that changed, and the receiver merges it with the same idempotent, commutative merge as a full state. Small messages and a forgiving network both survive, and an occasional full-state exchange repairs anything that was lost. Most production systems, Yjs among them, work this way.

> [!NOTE]
> State-based CRDTs put the correctness work into the merge function. Operation-based CRDTs put it into the delivery layer. Delta CRDTs keep the merge function and send less data.

## 10. Ids for text that never run out

### The gap runs out

Section 6 placed `X` at 15, between 10 and 20. Keep typing between `a` and `X` and the next characters take 12, then 13, then 14. After that there is no integer between 14 and 15. Text editing inserts into the same spot constantly, because people type in runs, so integer ids run out almost immediately.

One fix makes ids variable-length lists of numbers, compared like words in a dictionary. Between `[14]` and `[15]` you can always create `[14, 5]`, and between `[14]` and `[14, 5]` you can create `[14, 2]`. Logoot (2009) works this way. It never runs out, but ids grow longer as people insert into the same spot, and every character carries its id.

### Record what each character was typed after

**RGA** (Replicated Growable Array, 2011) gives up on numbers that encode position. Each character records two things: its own id, and the id of the character it was typed after (its parent). The id is a pair of a counter and a site. The counter is a Lamport clock, so a character typed later by someone who has seen more of the document gets a larger counter.

The characters form a tree: each one hangs under its parent. Reading the document means walking the tree depth first, and when a character has several children, visiting the one with the largest id first.

![RGA tree for "abc" with X and Y typed after a. Under a, the children are Y (4,B), X (4,A), and b (2,S), read newest first; c hangs under b. Reading depth first gives "aYXbc".](assets/crdts-and-operational-transformation/10-inserted-after-tree.svg)

`abc` was typed in order by site S, so `a` is `(1,S)`, `b` is `(2,S)` under `a`, and `c` is `(3,S)` under `b`. Alice types `X` after `a`, getting `(4,A)`. Bob types `Y` after `a` at the same moment, getting `(4,B)`. Now `a` has three children: `b`, `X`, and `Y`. Sorted newest first, `(4,B)` beats `(4,A)` on the site tie-break, and both beat `(2,S)`. The walk reads `a`, `Y`, `X`, `b`, and then `c` under `b`: `aYXbc`.

Why newest first? Someone who types right after `a` wants the new character directly after `a`. The older children were already in the document, or being typed concurrently, so the new character goes in front of them. Typing a run of text doesn't create siblings at all: each character's parent is the one before it, so a word is a single chain.

Section 6 produced `aXYbc` for the same edits, and RGA produces `aYXbc`. Both are correct. The order of two characters inserted at the same spot at the same moment is arbitrary. The requirement is that every copy picks the same order, and both schemes guarantee that.

> [!TIP]
> Each character points at the character it was typed after, and siblings are read newest first. With those two rules you can rebuild any RGA example on paper.

Other algorithms make other trade-offs. Yjs uses YATA (2016), which stores the neighbours on both sides of the insertion point. Automerge's text is close to RGA. The next section shows the difference between these schemes that users actually notice.

## 11. Two words typed at the same spot

Alice types `Hi` right after `a`, and Bob types `Yo` at the same spot at the same moment. Any correct result keeps each word together: `aHiYobc` or `aYoHibc`.

![Left: position numbers between a = 10 and b = 20. Alice picks 13 and 16, Bob picks 12 and 15, and sorting gives "aYHoibc". Right: inserted-after links make each word one chain, and the result is "aYoHibc".](assets/crdts-and-operational-transformation/11-interleaving.svg)

With position numbers, each copy picks numbers in the gap between 10 and 20 without knowing the other's picks. Alice puts `H` at 13 and `i` at 16. Bob puts `Y` at 12 and `o` at 15. Sorting interleaves them: `aYHoibc`. Every copy agrees on that text, so convergence holds, and neither word survives. This is the **interleaving anomaly**, and Kleppmann et al. (2019) showed that Logoot and LSEQ produce it.

With inserted-after links, `i` hangs under `H` and `o` under `Y`, so each word is one chain. The walk visits all of `Y`'s chain before moving to `H`, giving `aYoHibc`.

RGA still interleaves in one case: text typed backwards, where each character is inserted in front of the previous one. Alice inserts `i` after `a` and then `H` after `a`; Bob inserts `o` and then `Y`, also after `a`. Now all four are siblings under `a`, sorted by counter, and the result is `aYHoibc` again. Fugue (Weidner and Kleppmann, 2023) adds a link to the right-hand neighbour so that runs typed in either direction stay together.

> [!WARNING]
> Convergence doesn't imply a sensible result. Every copy can agree on `aYHoibc`. When you choose a sequence CRDT for prose, check how it handles concurrent runs at the same spot, in both typing directions.

## 12. Deletes, tombstones, and when it is safe to forget

### Why a deleted character stays

Alice deletes `b` from `abc`. At the same moment Bob types `Z` after `b`, so `Z` records `b` as its parent. If Alice's copy had thrown `b` away, then when Bob's `Z` arrives, Alice's copy has no parent to hang it under and no way to place it. So a delete only marks the character as deleted. The marked character is a **tombstone**: it is skipped when reading and kept for placing future inserts.

A tombstone doesn't need its content. Yjs, for example, drops a deleted character's text right away and keeps a small record of its id, and runs of consecutive deleted ids collapse into one range. The id is the part another edit might refer to.

### How big the metadata gets

Every live character carries an id, a parent reference, and often more. One byte of text can carry tens of bytes of metadata. Joseph Gentle's 2021 [benchmark](https://josephg.com/blog/crdts-go-brrr/) replayed a real editing trace of about 260,000 keystrokes, producing a document of about 100 KB, and the Automerge of that time took minutes and close to a gigabyte of memory. Current Yjs and Automerge handle the same trace in a small fraction of that.

The main fix is run-length encoding. When Alice types `Hello`, the ids are `(4,A)`, `(5,A)`, `(6,A)`, `(7,A)`, `(8,A)`, each one the parent of the next. Store that as one run: "ids 4 to 8 from A, text `Hello`, parent `(1,S)`". Since people mostly type in runs, the metadata becomes proportional to the number of separate edits, not the number of characters. Automerge's columnar binary format and Yjs's encoding both depend on this.

### Causal stability

Even a small tombstone record can be removed only when no future operation could ever refer to it. That is true once every replica has seen the delete, because any later insert is created by a replica that already knows the character is gone. An operation that every replica has seen is **causally stable**.

Version vectors from section 9 prove it. Each replica reports its vector, and the elementwise minimum across all replicas is a watermark: every operation at or below it has been seen everywhere.

```text
Three replicas: A (Alice), B (Bob), C (Carol). {A:n, B:m, C:k} means
"I have seen n of A's operations, m of B's, k of C's."

T1  Alice inserts X                  op (A, 1)    Alice {A:1, B:0, C:0}
T2  X reaches Bob and Carol                       Bob   {A:1, B:0, C:0}
                                                  Carol {A:1, B:0, C:0}
T3  Alice deletes X                  op (A, 2)    Alice {A:2, B:0, C:0}

    watermark = min of all three = {A:1, B:0, C:0}
    The delete (A, 2) is above it. Bob or Carol could still insert after X.
    Keep the tombstone.

T4  the delete reaches Bob and Carol              Bob   {A:2, B:0, C:0}
                                                  Carol {A:2, B:0, C:0}
    watermark = {A:2, B:0, C:0}
    The delete is stable. The tombstone can go.
```

Now suppose Carol's phone goes into a drawer after T2 and never syncs again. Carol's vector stays at `{A:1, ...}`, the watermark for A stays at 1, and no tombstone created after that point can ever be removed. Systems handle this with an expiry policy: a replica that hasn't reported for some period is removed from the set, and if it returns it must download a fresh copy instead of merging its old state.

> [!TIP]
> A tombstone can be removed only after every replica has seen the delete, and the minimum of all version vectors tells you which deletes qualify. One replica that stops syncing holds the minimum down, so the cleanup design always includes an eviction rule.

The replica set itself needs the same care. If every browser tab or app reinstall creates a new replica id, every version vector gains an entry that never goes away, and per-document overhead grows with the number of devices that ever opened it. Keep replica ids stable per device and reuse them.

## 13. Beyond plain text

**Maps and JSON.** A map CRDT holds a register or another CRDT at each key, so a document becomes a tree of CRDTs. Automerge gives you a JSON document in which every field is a CRDT. Yjs gives you shared types (`Y.Map`, `Y.Array`, `Y.Text`) that you nest. Concurrent edits to different keys merge without conflict, and concurrent writes to the same key fall back to the register rule: LWW or multi-value.

**Formatting.** Bold over a range is defined by two endpoints, and if the endpoints are indexes, concurrent inserts move the bold onto the wrong words. Anchor each endpoint to a character id instead, so the range moves with its text. Peritext (Litt et al., 2022) works out the rules, including what happens to text typed at the edge of a bold range.

**Move.** Implementing "move item 3 to the top" as a delete plus an insert breaks when two people move the same item concurrently: each copy deletes it once and inserts it once per move, so the item is duplicated. Kleppmann (2020) models a move as an LWW register holding the item's position, so concurrent moves resolve to one winner and the item exists once.

**Undo.** "Undo my last edit" in a shared document means inverting your own operation while other people's later edits stay. It needs the operation's context, and naive implementations make text jump around.

**Cursors and presence.** Cursor positions and "who is online" change constantly and are worthless a few seconds later. Send them on a separate channel with last-writer-wins per user and no history, as Yjs does with its awareness protocol, and keep them out of the document's CRDT.

## 14. Choosing OT, a CRDT, or neither

The two families put the cost of coordination in different places. OT puts it in a server and in a transform function that has to be exactly right. CRDTs put it in metadata on every element and in the work of cleaning that metadata up.

| | OT with a central server | CRDT |
|---|---|---|
| Who merges | the server orders everything | any two copies, directly |
| Extra data per character | none | id, parent, tombstones |
| Network requirement | a connection to the server | none for state-based; causal delivery for op-based |
| Main correctness risk | the transform function (TP1, and TP2 without a server) | intention bugs such as interleaving |
| Offline and peer to peer | limited; merges only through the server | supported |
| Main operational cost | running the server | metadata growth and garbage collection |

Pick by topology. If every client talks to your server whenever it edits, use OT through that server, or something simpler, because the server already provides an order. If copies must merge without a server (offline-first apps, local-first software, peer-to-peer sync, end-to-end encrypted documents), use a CRDT library such as Yjs or Automerge, and plan the encoding and garbage collection work from the start.

Figma is a useful example of "something simpler". Its [multiplayer design](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) is a central server with last-writer-wins per object property, plus fractional indexing for the order of children. A fractional index is a position between two neighbours, the same idea as the ids in section 10, used for layers in a list. Two users dragging the same shape end up with one position, which is acceptable behaviour for a design tool, so a full CRDT would have been machinery with no user-visible benefit.

> [!IMPORTANT]
> Use a CRDT when copies must merge without your server. With an always-online server, server-ordered OT or per-field last-writer-wins is simpler, and a CRDT adds metadata cost for an ability the product doesn't use.

The same split appears in databases. Riak's data types and Redis Enterprise Active-Active use state-based CRDT counters, sets, and maps so that each region accepts writes locally. Cassandra, DynamoDB global tables, and Cosmos DB's default conflict policy use last-writer-wins per cell or item, which is an LWW register: it converges, and the losing concurrent write is dropped.

## 15. Incidents

### Document load time grows month after month

Signal: sync payload size and first-open time for old documents rise steadily, while the visible text stays the same size.

<details><summary>Cause and fix</summary><p>Tombstones and per-character metadata accumulate, as section 12 explains. Check that the library's run-length encoding is in use and that the document isn't being edited in a pattern that defeats it, such as a program that rewrites the whole text on every save. Add compaction driven by causal stability, and serve new clients a compacted snapshot plus recent deltas instead of the full history.</p></details>

### Garbage collection has removed nothing for weeks

Signal: the tombstone count only grows, and the stability watermark for one replica hasn't moved.

<details><summary>Cause and fix</summary><p>A replica stopped syncing and holds the minimum version vector down, as the Carol example in section 12 shows. Add an expiry rule that removes silent replicas from the stability calculation, and make a returning expired replica download a fresh copy instead of merging its old state.</p></details>

### Per-document overhead tracks every device that ever opened it

Signal: version vectors in old documents have thousands of entries, far more than the number of active editors.

<details><summary>Cause and fix</summary><p>Each tab, session, or reinstall created a new replica id, and section 12 explains why those entries never leave the vector. Persist one replica id per device and reuse it, and pair that with the expiry rule above.</p></details>

### Two words typed at the same spot came out mixed together

Signal: users report letters from two people's words interleaved, and every copy shows the same mixed text.

<details><summary>Cause and fix</summary><p>The interleaving anomaly from section 11. The sequence CRDT assigns positions independently in a shared gap. Switch to a design that keeps runs together (RGA-family, YATA, or Fugue for both typing directions). Existing documents keep the mixed text, because it converged.</p></details>

### A deleted item came back on one replica

Signal: one replica shows an element that every other replica has deleted, and the difference never resolves.

<details><summary>Cause and fix</summary><p>An operation-based CRDT received the delete before the insert it referred to, as section 9 describes. Buffer operations until their version vector is satisfied and deduplicate by operation id, or move to a delta-state design whose merge tolerates reordering.</p></details>

### A list item appears twice after two people dragged it

Signal: duplicates appear only after concurrent reordering, never after plain inserts.

<details><summary>Cause and fix</summary><p>Move is implemented as delete plus insert, and section 13 shows why two concurrent moves produce two inserts. Model move as an LWW register holding the item's position.</p></details>

### Peers diverged after adding a peer-to-peer mode to an OT editor

Signal: with three or more peers and no server, copies end with different text, and the difference never resolves.

<details><summary>Cause and fix</summary><p>The transform satisfies TP1 and fails TP2, as section 4 shows. Route edits through one ordering server, or replace OT with a CRDT for the peer-to-peer mode.</p></details>

## 16. What this does not solve

**Meaning.** Both techniques merge characters. If Alice rewrites a sentence to say "ship Friday" while Bob rewrites the same sentence to say "ship Monday", both edits survive and the merged sentence may contain both, or neither reading. Nothing in the merge knows what the sentence says.

**Invariants.** A CRDT can't enforce "balance never below zero" or "usernames are unique", because two copies can each make a valid change that is invalid together, and neither copy waits for the other. Those rules need coordination, which is the subject of [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md).

**Trust.** A peer-to-peer CRDT accepts operations from any replica. Permissions, validation, and protection against a malicious peer need a server that checks operations, or signed operations checked by every peer.

**Cost.** CRDTs exchange the merge-conflict dialog for metadata that grows with history. The growth is bounded only by the encoding and garbage collection from section 12.

## 17. Interview Use

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why not lock the document while someone types? | A lock costs a round trip per keystroke and fails offline. | Collaboration lets every copy write at once and merges later; locking serializes writers, which is a different guarantee. |
| What is the difference between OT and CRDTs? | OT shifts an edit's index when it arrives; a CRDT gives characters ids that never move. | OT needs a server to avoid TP2; a CRDT needs no server and pays in metadata and garbage collection. |
| Why does Google Docs use OT? | A central server orders edits, so clients need only TP1. | Every client is online with a server, so a CRDT's peer-to-peer ability would go unused. |
| How does a CRDT text editor place two inserts at the same spot? | Each character's id includes a site id, and ties sort by site. | The order is fixed at creation time; RGA reads siblings newest first, and the result differs between algorithms while each is deterministic. |
| Why does my CRDT document keep growing? | Deleted characters stay as tombstones. | A tombstone can go once the delete is causally stable, checked with the minimum of all version vectors; a silent replica blocks it, so you need expiry. |
| Design a whiteboard like Figma. | Central server, last-writer-wins per property. | Fractional indexing orders layers; a full CRDT adds metadata for offline and peer-to-peer support the product doesn't need. |
| Design an offline-first notes app. | Use a CRDT such as Automerge or Yjs. | Budget for run-length encoding, stable replica ids, and replica expiry from the start. |
| Two users typed at the same spot and got garbage. | The interleaving anomaly. | Copies converged, so convergence alone doesn't guarantee a readable result; choose a sequence CRDT that keeps runs together. |

## 18. Quick Reference

```text
Goals         convergence: same edits → same text everywhere
              intention:   each edit does what its author meant (harder)
1  index      an index is valid only in the version it was read from
2  OT         T(mine, theirs): edit to my left shifts me (+1 insert, -1 delete);
              to my right, nothing; same index: inserts tie-break by site,
              second delete becomes a no-op
3  TP1        apply(a, T(b,a)) == apply(b, T(a,b)); test by brute force
4  TP2        same result for any fold order with 3+ peers; published
              transforms fail it → avoid peer-to-peer OT
5  Jupiter    server orders edits; client transforms incoming edit against
              its pending list; only TP1 needed; needs the server
6  CRDT       (id, char) pairs, read = sort by id; tie-break fixed at creation
7  laws       commutative (reorder), associative (regroup), idempotent (repeat)
              → strong eventual consistency
8  types      G-Counter: slot per replica, max per slot; PN = two G-Counters
              LWW register drops a concurrent write; MV register keeps both
              add-wins set: tag per add, remove only the tags you have seen
9  shipping   state-based: any network; op-based: exactly-once + causal
              delivery; delta-state: small messages, state-style merge
10 text ids   variable-length position lists (Logoot) or inserted-after links
              (RGA: siblings newest first)
11 interleave position numbers mix concurrent words; chains keep them whole
12 deletes    tombstone keeps the id; remove once causally stable
              (min of version vectors); a silent replica blocks cleanup
13 rich data  formatting anchored to ids; move = LWW position; presence apart
14 choose     always-online server → OT or per-field LWW;
              merge without a server → CRDT
```

## 19. Related Notes

- [Multi-Leader Replication](../05-scaling-data/04-multi-leader-replication.md): causal delivery (section 4) and version vectors (section 5), which sections 9 and 12 use.
- [Leaderless Replication](../05-scaling-data/05-leaderless-replication.md): siblings, which the MV register in section 8 models.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the coordination a CRDT avoids, and the invariants that still need it.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): delivery guarantees for operation-based CRDTs.
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): the connections that carry edits and presence.
- [Collaborative Editing](../10-problems/09-collaborative-editing.md): the full system design built on this note.

### Papers and posts

- Ellis and Gibbs, *Concurrency Control in Groupware Systems* (1989): dOPT, the first OT algorithm.
- Nichols, Curtis, Dixon, and Lamping, *High-Latency, Low-Bandwidth Windowing in the Jupiter Collaboration System* (1995): the central-server model.
- Imine, Rusinowitch, Oster, and Molli, *Proving Correctness of Transformation Functions in Real-Time Groupware* (2003): machine-checked TP2 violations in published transforms.
- Shapiro, Preguiça, Baquero, and Zawirski, *Conflict-free Replicated Data Types* (2011): state-based and operation-based CRDTs, and strong eventual consistency.
- Roh, Jeon, Kim, and Lee, *Replicated Abstract Data Types* (2011): RGA.
- Almeida, Shoker, and Baquero, *Delta State Replicated Data Types* (2018).
- Kleppmann, Gomes, Mulligan, and Beresford, *Interleaving Anomalies in Collaborative Text Editors* (2019).
- Kleppmann, *Moving Elements in List CRDTs* (2020).
- Litt, Lim, Kleppmann, and van Hardenberg, *Peritext: A CRDT for Collaborative Rich Text Editing* (2022).
- Weidner and Kleppmann, *The Art of the Fugue: Minimizing Interleaving in Collaborative Text Editing* (2023).
- Kleppmann et al., *Local-First Software* (2019): the case for CRDT-based apps.
- Evan Wallace, [How Figma's multiplayer technology works](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) (2019).
- Joseph Gentle, [5000x faster CRDTs: An Adventure in Optimization](https://josephg.com/blog/crdts-go-brrr/) (2021).

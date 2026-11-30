# CRDTs and Operational Transformation

Alice and Bob both have the document `cat` open. Alice types `r` between `a` and `t` and sees `cart`. In the same second, Bob types `s` at the end and sees `cats`. Each browser tab holds its own full **copy** of the document and shows its user's letter at once, so for a moment two different documents exist. Together, the two edits should produce `carts`.

![Two copies of "cat": Alice's copy becomes "cart" and Bob's becomes "cats". Last write wins keeps "cats" and loses Alice's r; a merge gives "carts".](assets/crdts-and-operational-transformation/01-two-copies-diverge.svg)

The simplest way to combine the copies is **last write wins** on the whole document, where each save replaces the one before it. If Bob saves second, the result is `cats`. Alice saw the `r` appear on screen, and now it's gone. This is a **lost update**.

A lock prevents the lost update by letting one person edit at a time. If every keystroke takes the lock, every letter waits for a network round trip. With a 100 ms round trip, each letter appears a tenth of a second after the key press. If Alice takes the lock once and keeps it, Alice's letters appear at once, but Bob can't type until Alice releases it. Locking one paragraph instead of the document makes Bob wait less often, but Bob still waits whenever both want the same paragraph. Someone on a plane can't take either lock.

A collaborative editor lets each copy apply its user's edits immediately and send them to the other copies afterwards. Some of those edits are **concurrent**, which means that neither author's copy had received the other edit when the author made theirs. Clock time doesn't decide this. If Bob edits on a plane at 10:00 and Alice edits at the office at 11:00, before the plane's edits arrive, the two edits are concurrent. If Bob's edit reaches Alice's copy 50 ms before Alice types, the edits aren't concurrent. Bob's edit **happened before** Alice's.

Concurrent edits need a merge that works without asking a person to choose. Once every copy has received every edit, all copies must hold the same text, and that text must keep what each edit did. Operational transformation (OT) and conflict-free replicated data types (CRDTs) both provide such a merge. With OT, an edit says where it applies by index, and that index is adjusted when the edit reaches another copy. With a CRDT, an edit names a character by an id that never changes.

Papers also call a copy a replica or a site, and an edit an operation. Every copy has its own id. In the examples, Alice's copy is A, Bob's is B and Carol's is C.

## 1. Why an index breaks when it travels

A text editor describes an edit by position. `insert(2, 'r')` puts `r` at index 2, in the gap just before the character that was there. `delete(1)` removes the character at index 1. These indexes match the editor's own text buffer, and the problem starts when another copy receives them.

Take `HELLO`. Alice runs `insert(0, 'X')` and gets `XHELLO`. Concurrently, Bob runs `delete(1)` to remove the `E` and gets `HLLO`. Each copy then applies the other's edit exactly as it was sent.

![Alice's copy becomes "XHELLO" and Bob's becomes "HLLO". Bob's delete(1), applied as sent in Alice's copy, removes H and gives "XELLO". Alice's insert in Bob's copy gives "XHLLO". Shifted to delete(2), Bob's edit removes E in Alice's copy, and both copies hold "XHLLO".](assets/crdts-and-operational-transformation/02-index-shift.svg)

Bob's copy applies `insert(0, 'X')` to `HLLO` and gets `XHLLO`, which is right. In Alice's copy, the `X` has pushed every other character one place to the right, so index 1 now holds `H`. Applying `delete(1)` removes the `H` and gives `XELLO`. The copies are different, and Alice's copy has lost a letter that nobody chose to delete.

A merge has to prevent both failures, so it has two goals:

- **Convergence**: copies that have applied the same edits hold the same text.
- **Intention preservation**: each edit still does what its author meant. Bob meant to delete the `E`. In the opening example, Alice meant to put `r` between `a` and `t`.

A merge needs both. Deleting the whole document after every conflict would converge, because every copy would be empty. Convergence can be stated as an equation and tested. Intention is harder to define, because "what the author meant" depends on the kind of edit. Section 11 shows copies that agree on text neither author wanted.

> [!IMPORTANT]
> An index is valid only for the version of the text it was read from. After another edit is applied, the same number can point to a different character.

The same thing happens to row numbers in a shared spreadsheet and to positions in a shared to-do list. There are two ways to fix it:

1. Keep the indexes, and adjust each one when its edit reaches another copy. In Alice's copy, Bob's `delete(1)` becomes `delete(2)` and removes the `E`. This is OT, covered in sections 2 to 5.
2. Give every character an id that never changes, and name that id in each edit. Bob sends "delete the character with id 20", and inserting `X` can't change which character has id 20. This is the CRDT approach, covered from section 6.

## 2. Operational transformation: shift the index on arrival

A **transform** function, written `T(edit, other)`, takes two concurrent edits that were written against the same text. It returns `edit`, rewritten so it can be applied after `other`. Only the first input is rewritten.

The order doesn't depend on who made each edit. When an edit arrives at a copy that has already applied another one, the arriving edit goes first. In the `HELLO` example, Alice's copy has already applied Alice's insert when Bob's delete arrives, so it calls `T(Bob's delete, Alice's insert)`. Bob's copy has already applied Bob's delete when Alice's insert arrives, so it calls `T(Alice's insert, Bob's delete)`.

For most pairs, you only need to check whether `other` is to the left or right of `edit`. Same-index edits need separate rules. They're in the bottom half of the figure, and the next part explains them.

![With edit at index 3, an insert at 1 moves it to 4, a delete at 1 moves it to 2, and an insert at 5 leaves it at 3. At the same index: two inserts are ordered by copy id, a delete moves right past an insert, an insert stays at the same index past a delete, and the second delete of a character does nothing.](assets/crdts-and-operational-transformation/03-transform-rules.svg)

If `other` is an insert on the left, `edit` moves one place to the right. If `other` is a delete on the left, `edit` moves one place to the left. If `other` is on the right, the index in `edit` doesn't change.

### Edits at the same index

When both edits have the same index, remember that an insert names a gap and a delete names a character. Three of the four cases depend only on which edit is an insert and which is a delete:

- If `edit` is a delete and `other` is an insert, the new character landed in front of the one `edit` deletes. `edit` moves one place to the right.
- If `edit` is an insert and `other` is a delete, `other` removed the character just after the gap. The gap is still at the same index, so `edit` doesn't move.
- For two deletes, both users picked the same character. `edit` must do nothing, or it would remove the next character.

Two inserts at the same index also need a rule that every copy shares. Suppose Alice runs `insert(1, 'X')` on `abc` while Bob runs `insert(1, 'Y')`. Both put their letter between `a` and `b`, and nothing in the two positions says which letter goes first. From here on, examples name each edit after its author, so these are `alice` and `bob`. `T(bob, alice)` rewrites Bob's edit so it can be applied after Alice's.

![Alice inserts X and Bob inserts Y at index 1 of "abc". Left: if the arriving insert doesn't move, Alice's copy ends as "aYXbc" and Bob's as "aXYbc". Right: if the lower copy id goes first, Bob's insert moves to index 2 in Alice's copy, Alice's insert stays at index 1 in Bob's copy, and both end as "aXYbc".](assets/crdts-and-operational-transformation/03a-same-index-tie.svg)

On the left, the arriving insert doesn't move, so each copy puts it in front of its own letter. Alice's copy has `aYXbc`, and Bob's has `aXYbc`. They need to choose the same order, whichever edit arrives first.

This note uses a common rule: **the insert from the lower copy id goes first**, and the other insert moves one place to the right. A, B and C are in increasing order. A comes before B, so both copies put `X` first and end with `aXYbc`, as shown on the right. The rule works because each insert carries its author's copy id, so every copy compares the same two ids.

Here are all the rules in code. `Site` holds the copy id and is only used for ties:

```go
type Op struct {
    Insert bool // false means delete
    Pos    int
    Char   rune
    Site   int // the copy that made the edit: A = 1, B = 2, C = 3
}

// transform rewrites edit so that it can be applied after other.
// Both must be written against the same text.
// ok is false when edit no longer has anything to do.
func transform(edit, other Op) (out Op, ok bool) {
    switch {
    case other.Pos > edit.Pos: // other is to the right of edit
        return edit, true
    case other.Pos < edit.Pos: // other is to the left of edit
        if other.Insert {
            edit.Pos++
        } else {
            edit.Pos--
        }
        return edit, true
    }
    // Same index.
    switch {
    case edit.Insert && other.Insert:
        if edit.Site > other.Site { // lower copy id goes first
            edit.Pos++
        }
    case !edit.Insert && other.Insert:
        edit.Pos++ // the new character is in front of the one to delete
    case !edit.Insert && !other.Insert:
        return edit, false // both delete the same character
    }
    return edit, true
}
```

For the two `HELLO` calls, the one in Alice's copy finds an insert on the left and returns `delete(2)`, which removes the `E`. The one in Bob's copy finds a delete on the right, so the insert stays at index 0. Both copies end as `XHLLO`.

> [!TIP]
> When you work through a transform by hand, follow the character. Bob meant the `E`, and in Alice's copy the `E` is at index 2. The code finds the same answer without knowing which character Bob meant, because it has only the two indexes.

> [!NOTE]
> Real editors use operations that cover runs of text. In ot.js, an operation is a list such as `[retain 5, insert "Hi", delete 3]` that covers the whole document, and the transform walks two of these lists together. Ranges add one important case. If someone inserts text inside a range you delete, your delete must skip the new text, so it becomes two deletes with a gap between them.

### An edit made after seeing the other edit

Now suppose Alice's `X` reaches Bob's copy before Bob makes the delete. Bob sees `XHELLO`, with `E` at index 2, and sends `delete(2)`. That index already accounts for `X`, so Alice's copy must apply the delete as sent. Transforming it past `X` again would produce `delete(3)`, which removes an `L` and leaves `XHELO`.

The receiver can't tell these cases apart from the index alone. Each edit must also say which version of the text it was written against. Section 5 uses a revision number for this.

### Moving past more than one edit

So far, each edit has moved past only one other edit. Now follow **Alice's laptop** as it receives two. Alice, Bob and Carol all start with `abc` on their own laptops. Each makes one edit before receiving anyone else's:

| Laptop | Edit made there | Text on that laptop |
|---|---|---|
| Alice's | `insert(0, 'X')` | `Xabc` |
| Bob's | `insert(2, 'Y')`, to put `Y` between `b` and `c` | `abYc` |
| Carol's | `delete(1)`, to remove `b` | `ac` |

All three edits were written for `abc`. Bob's edit reaches Alice's laptop first, and then Carol's does. By then, the text on Alice's laptop has changed twice.

![Bob and Carol write their edits for "abc". On Alice's laptop, version 0 is "abc". Alice's insert(0,'X') makes version 1, "Xabc", and Bob's edit, changed to insert(3,'Y'), makes version 2, "XabYc". Carol's delete(1) is for version 0. It becomes delete(2) for version 1 and stays delete(2) for version 2, which gives "XaYc". Using Bob's original insert(2,'Y') compares a version 0 index with Carol's version 1 index, changes the delete to delete(3), and gives "Xabc".](assets/crdts-and-operational-transformation/03b-moving-past-two-edits.svg)

Call `abc` version 0. Every edit applied on Alice's laptop makes a new version:

1. Alice's edit is applied as soon as Alice types it. This makes **version 1**, `Xabc`.
2. Bob's `insert(2, 'Y')` arrives. Bob wrote it for version 0, but Alice's laptop now has version 1. `X` has moved the gap between `b` and `c` from index 2 to index 3, so the laptop changes the edit to `insert(3, 'Y')`. Applying it makes **version 2**, `XabYc`.

This is why Bob's edit has two forms. `insert(2, 'Y')` is written for version 0, and `insert(3, 'Y')` is written for version 1. They both put `Y` between `b` and `c`, but in different versions of the text. Alice's laptop keeps the second form, because that's the edit that turned version 1 into version 2.

Carol's `delete(1)` arrives next. It was written for version 0, but the laptop now has version 2. Alice's laptop updates it **one version at a time**, using the edit that made each new version:

| Update Carol's edit | Move it past | Both edits are written for | Carol's edit becomes |
|---|---|---|---|
| from version 0 to 1 | Alice's `insert(0, 'X')` | version 0 | `delete(2)` |
| from version 1 to 2 | Bob's `insert(3, 'Y')` | version 1 | `delete(2)` |

Carol's edit is now written for version 2, the text on Alice's laptop. `delete(2)` removes `b` and gives `XaYc`, which keeps both inserts and deletes `b`.

Each step uses the same rules as before. The choice that matters is **which form of Bob's edit** goes into the second step. Carol's edit is already written for version 1 by then, so Bob's must be too.

Suppose the laptop used the edit Bob sent, `insert(2, 'Y')`. Its index is for version 0, while Carol's `delete(2)` is for version 1. Both say index 2, but Carol's is `b` in `Xabc` and Bob's is the gap before `c` in `abc`. `T` can't see the versions, so it treats them as the same index and returns `delete(3)`. On version 2, that removes `Y` and leaves `Xabc`. Bob's `Y` is lost, and `b` is still there.

> [!IMPORTANT]
> `T` can only compare edits written for the same version of the text. To update an older edit, move it forward one version at a time. At each step, use the edit that made the next version, exactly as it was applied.

These version numbers belong only to Alice's laptop. Carol's laptop applies `delete(1)` first, so its version 1 is `ac`. Every laptop must still end with the same text, and section 3 covers what `T` must guarantee for that.

## 3. What T must guarantee: TP1 and TP2

Each copy applies its own edit first, so copies can apply the same concurrent edits in different orders. `T` has to rewrite the edits so that every copy still ends with the same text.

Two requirements cover this. Papers call them **transformation property 1 (TP1)** and **transformation property 2 (TP2)**:

| | TP1 | TP2 |
|---|---|---|
| Requirement | Two edits give the same text in either order | A third edit is rewritten the same way, whichever order it moves past the first two |
| Concurrent edits | two | three |
| When you need it | Whenever copies show their own edits immediately, **with or without a server**. | When copies can move the same edit past the same two edits in different orders. This can happen when three or more copies send edits directly to each other. **One server order prevents it.** |
| Does section 2's `T` meet it? | yes | no |

The rest of this section covers TP1. Section 4 covers TP2, and section 5 adds the server.

### TP1: two edits in either order

Start with `abc`. Alice and Bob each make one edit before receiving the other's:

| Name | Author | Edit | Meaning |
|---|---|---|---|
| `alice` | Alice | `insert(0, 'X')` | put `X` at the start |
| `bob` | Bob | `insert(1, 'Y')` | put `Y` between `a` and `b` |

![Alice's copy applies insert(0,'X') to "abc" and has "Xabc". When Bob's edit arrives, T(bob, alice) = insert(2,'Y') gives "XaYbc". Bob's copy applies insert(1,'Y') and has "aYbc". When Alice's edit arrives, T(alice, bob) = insert(0,'X') also gives "XaYbc".](assets/crdts-and-operational-transformation/04-tp1-diamond.svg)

- Alice's copy applies `alice` and has `Xabc`. When `bob` arrives, `X` is to its left. `T(bob, alice)` returns `insert(2, 'Y')`, and the text becomes `XaYbc`.
- Bob's copy applies `bob` and has `aYbc`. When `alice` arrives, `Y` is to its right. `T(alice, bob)` returns `insert(0, 'X')`, and the text also becomes `XaYbc`.

The copies applied the edits in opposite orders and ended with the same text, so `T` meets TP1 for this pair. TP1 requires this for every starting text `s` and every pair of concurrent edits:

```text
Alice's order:   apply(apply(s, alice), T(bob, alice))
Bob's order:     apply(apply(s, bob),   T(alice, bob))

TP1: both orders must give the same text
```

The tie example in section 2 was also a TP1 check, and `T` passes it only because the copies share a rule.

If TP1 fails, the copies have different text. The same index can then mean a different place in each copy, so later edits won't reliably bring them back together.

> [!TIP]
> Test TP1 with short strings and every possible pair of edits, including edits at the same index. This catches a missing tie rule. TP1 can't detect a transform that makes both copies delete the same wrong character. To test intention, give each character a hidden id and check that every delete removes the character its author chose.

## 4. TP2: a third edit past the same two edits

TP2 is about what happens when a third edit arrives. Suppose two copies have already applied the same two concurrent edits, but in **different orders**. A third concurrent edit now arrives at both. Each copy moves it past the first two in the order that copy applied them. **TP2 requires both copies to rewrite the third edit the same way.**

This can happen when copies send edits directly to each other, as in the next example.

### TP1 works, but TP2 fails

Alice, Bob and Carol all start with `abc`. Each makes one edit before receiving the others':

| Name | Author | Edit | Meaning |
|---|---|---|---|
| `alice` | Alice | `insert(2, 'X')` | put `X` between `b` and `c`, to the right of `b` |
| `bob` | Bob | `delete(1)` | remove `b` |
| `carol` | Carol | `insert(1, 'Y')` | put `Y` between `a` and `b`, to the left of `b` |

With `b` deleted, the text should be `aYXc`. Bob and Carol receive each other's edits first. Alice's edit reaches both of them last.

![Bob's copy applies delete(1), then T(carol, bob) = insert(1,'Y'). Carol's copy applies insert(1,'Y'), then T(bob, carol) = delete(2). Both have "aYc". When Alice's insert(2,'X') arrives, Bob's copy changes it to insert(1,'X'), where it ties with Y and goes first, giving "aXYc". Carol's copy changes it to insert(3,'X') and then insert(2,'X'), giving "aYXc".](assets/crdts-and-operational-transformation/05-tp2-divergence.svg)

Steps 1 and 2 work. Bob's copy applies `bob`, then `T(carol, bob)`. Carol's copy applies `carol`, then `T(bob, carol)`. Both have `aYc`, as TP1 requires.

Alice's edit arrives in step 3, and this is where the copies diverge. Both copies receive the same `insert(2, 'X')`, but they move it past the first two edits in different orders:

- Bob's copy moves it past `bob` first, and the index changes from 2 to 1. It then ties with Carol's `insert(1, 'Y')`. The tie rule leaves the index at 1, and the text becomes `aXYc`.
- Carol's copy moves it past `carol` first. `Y` is to the left, so the index changes from 2 to 3. It then moves past `delete(2)`, which is how Carol's copy applied Bob's edit. The index changes to 2, and the text becomes `aYXc`.

### TP2 as a formula

Each copy moves `alice` past the first two edits:

```text
Bob's copy:     T( T(alice, bob),   T(carol, bob)   )  =  insert(1,'X')
Carol's copy:   T( T(alice, carol), T(bob, carol)   )  =  insert(2,'X')

TP2: both results must be the same edit
```

These results are different, so section 2's `T` fails TP2. To follow the formula, read Bob's line from the inside. `T(alice, bob)` moves Alice's edit past Bob's. `T(carol, bob)` is Carol's edit as Bob's copy applied it. The outer `T` moves Alice's rewritten edit past that. Carol's line does the same thing with Carol's edit first.

TP2 must hold for every set of three concurrent edits written for the same text. If `T` meets both TP1 and TP2, and each copy tracks versions correctly, copies end with the same text whichever order they apply concurrent edits in.

### Why section 2's T fails

`b` kept Alice's and Carol's letters apart: `Y` was to its left, and `X` was to its right. Once Bob's copy moves `X` past the delete, nothing separates them. Both letters have index 1, and the indexes can't show which side of `b` each one came from. `T` sees an ordinary tie and puts `X` first because A is lower than C. That's the wrong order. Carol's copy moves `X` past `Y` while `b` is still between them, so it never sees a tie.

Changing the tie rule won't fix this. If the higher id went first, this example would work, but a similar one would fail. In that example, Alice inserts to the left of `b`, and Carol inserts to its right.

### What to do about TP2

You have three options:

1. Use a `T` that meets TP2. It needs more information than an index. Tombstone transformation functions (Oster et al., 2006) keep deleted characters in the text used by `T`, so `b` still separates `X` and `Y`. Check the proof carefully. When Imine et al. (2003) used a theorem prover on published transforms, they found errors in most of them. Their own simpler replacement was later shown to fail TP2.
2. Make sure copies never move the same edit past the same two edits in different orders. Then `T` doesn't need TP2. Section 5 does this with a server. Copies can also agree on one order without a server, but if an edit arrives late, they have to undo later edits and apply them again.
3. Don't use index transforms. A CRDT gives each character an id, so it doesn't need `T` (section 6).

## 5. A server that picks the order: Jupiter

A server provides the second option from section 4: one order for all edits. The editor app on each laptop is a **client**. It keeps that laptop's copy of the document and sends its edits to the server, which does three things:

1. It decides the edits' order.
2. It rewrites each edit past any earlier edits its author hadn't received.
3. It sends the rewritten edits to the other clients in that order. The author gets an acknowledgement at that edit's place in the order.

The Jupiter system (Xerox PARC, 1995) introduced this approach. The version here is also used by Google Wave and ot.js. Three terms describe its state:

- A **revision** is a numbered edit in the server's order. Revision 0 is the starting text, and the text at revision 2 includes revisions 1 and 2. Unlike the version numbers on Alice's laptop in section 2, revision numbers are the same for everyone.
- An edit's **base** is the last revision its client had received. It tells the server which text the edit was written for, as section 2 requires.
- An edit is **pending** until the server acknowledges it. Its author's laptop already shows it.

### Two edits through the server

Use the same edits as in the TP1 example. The document is `abc` at revision 0. Alice makes `alice = insert(0, 'X')`, and Bob concurrently makes `bob = insert(1, 'Y')`. Both edits have base 0.

![Alice sends insert(0,'X') and Bob sends insert(1,'Y'), both with base 0. The server stores Alice's edit as revision 1 and T(bob, alice) = insert(2,'Y') as revision 2. Bob's client applies T(alice, bob) = insert(0,'X') for revision 1 and rewrites its pending edit to insert(2,'Y'). Alice's client has nothing pending and applies revision 2 as received. All three end with "XaYbc".](assets/crdts-and-operational-transformation/06-jupiter-exchange.svg)

1. Alice's client shows `Xabc` and sends `alice`. Bob's client shows `aYbc` and sends `bob`. Both edits are pending.
2. The server receives `alice` first and stores it as revision 1. When `bob` arrives, its base is still 0, so Bob's client hadn't received revision 1. The server stores `T(bob, alice) = insert(2, 'Y')` as revision 2.
3. Bob's client receives revision 1. Both `alice` and its pending `bob` were written for revision 0, so it can rewrite each one past the other. To update the screen, it applies `T(alice, bob) = insert(0, 'X')`, and the text becomes `XaYbc`. It also changes the pending edit to `T(bob, alice) = insert(2, 'Y')`, which matches revision 2 on the server. Once revision 2 is acknowledged, the edit is no longer pending.
4. Alice's client receives the acknowledgement for revision 1 and has nothing pending. When revision 2 arrives, it applies `insert(2, 'Y')` as received. Its text also becomes `XaYbc`.

### Why TP1 is still needed

Bob's laptop didn't follow the server's order:

```text
Server and Alice:   alice, then T(bob, alice)      "XaYbc"
Bob:                bob,   then T(alice, bob)      "XaYbc"
```

These are the two orders from TP1. Bob's laptop showed `bob` before it received `alice`, and TP1 makes its text match the server's. Any laptop with a pending edit can be in this situation.

The server's order decides which edit is rewritten. It doesn't change the tie rule.

### Why TP2 isn't needed

Now send section 4's three edits through the server. They all have base 0: `alice = insert(2, 'X')`, `bob = delete(1)` and `carol = insert(1, 'Y')`. Suppose the server receives `bob`, then `carol`, then `alice`. It applies them to `abc`:

```text
revision 1   bob                                         delete(1)        "ac"
revision 2   T(carol, bob)                               insert(1,'Y')    "aYc"
revision 3   T( T(alice, bob), T(carol, bob) )           insert(1,'X')    "aXYc"
```

The server moves `alice` past `bob` and then `carol`. Alice's laptop uses the same order when it updates the pending edit, because it receives revisions 1 and 2 in order. Bob's and Carol's laptops **don't move `alice` past the other two edits themselves**. They receive revision 3 as `insert(1, 'X')`. By then their own edits have been acknowledged, so they apply it as received:

| | Bob's laptop | Carol's laptop |
|---|---|---|
| Section 4, no server | `aXYc` | `aYXc` |
| Server order: `bob`, `carol`, `alice` | `aXYc` | `aXYc` |

Only the `bob`-then-`carol` side of section 4's TP2 formula is calculated here, so there's no second result to disagree with it.

Alice's laptop showed `X` before receiving revisions 1 and 2. TP1 makes its text match too, so it also ends with `aXYc`.

### One order doesn't guarantee the intended text

All three laptops agree on `aXYc`, but the intended text was `aYXc`. One order makes them agree, but `T` still loses the information described in section 4.

If the server receives `alice` before `bob`, every laptop ends with `aYXc`. The server's order affects the result, but every laptop gets the same one. This problem needs three concurrent edits around one character, so a product may accept it. Otherwise, use a `T` that keeps more information, as in section 4's first option.

### Typing while an edit is pending

Return to the two-edit example, where Alice typed `X` and Bob typed `Y`. Bob might type more before `bob` is acknowledged. Suppose Bob types `Z` straight after `Y`, so the screen shows `aYZbc`. The client keeps `Z` in a **buffer** and doesn't send it yet. Edits have three stages: in the buffer, **in flight** (sent but not acknowledged), and acknowledged. Edits in the first two stages are pending.

| Event at Bob's client | Screen | In flight | Buffer |
|---|---|---|---|
| Bob has typed `Y` and `Z` | `aYZbc` | `insert(1,'Y')`, base 0 | `insert(2,'Z')` |
| Revision 1 arrives: `insert(0,'X')` | `XaYZbc` | `insert(2,'Y')` | `insert(3,'Z')` |
| Revision 2 is acknowledged, so the client sends `Z` | `XaYZbc` | `insert(3,'Z')`, base 2 | empty |
| Revision 3 is acknowledged | `XaYZbc` | empty | empty |

When revision 1 arrives, the client takes it past the pending edits in the order Bob made them. At each step, it transforms both edits so they remain written against the same text:

```text
Revision 1 and in-flight Y are both written against revision 0:
  Y becomes          T(Y, rev1)  = insert(2,'Y')
  rev1 becomes       T(rev1, Y)  = insert(0,'X')

That rev1 and buffered Z are both written against revision 0 plus Y:
  Z becomes          T(Z, rev1)  = insert(3,'Z')
  the client shows   T(rev1, Z)  = insert(0,'X')
```

The pending edits must change because later revisions will be written against text that contains `X`. If the client left `Z` as `insert(2, 'Z')` and sent it with base 2, the server would apply it to `XaYbc` and get `XaZYbc`. Bob's screen would still show `XaYZbc`.

While `Y` is in flight, Bob's client combines any new keystrokes in the buffer into one edit. It sends that edit after the server acknowledges `Y`. With one edit in flight, each edit's base is text that the server has already stored. If Bob sent `Z` immediately, it would be written against revision 0 plus `Y`, which the server never stored as a revision. The server would need to track extra state for every client to interpret it. The [Google Wave protocol](https://svn.apache.org/repos/asf/incubator/wave/trunk/whitepapers/operational-transform/operational-transform.html?p=1400000) makes clients wait for this reason, so its server keeps only one history of revisions. Google's 2010 description of Google Docs has the same rule. ot.js has three matching client states: synchronized, waiting, and waiting with a buffer.

Waiting doesn't affect Bob's screen, which updates at once. It can delay other people seeing the buffered text, because that text isn't sent until the acknowledgement reaches Bob.

### Reconnecting after a lost acknowledgement

Suppose Bob's connection drops after the client sends `bob`. The client can't tell whether the server stored `bob` and the acknowledgement was lost, or the edit never arrived. It must send `bob` again when it reconnects. Without a way to recognize the repeat, a server that already stored `bob` would insert `Y` again and produce `XaYYbc`.

Each edit therefore has a unique id, such as `(B, 1)` for Bob's first edit, and the server stores that id with the revision. After reconnecting, the client asks for every revision after 0 and resends `bob` with the same id. If the id is already stored, the server doesn't apply the edit again. The client receives revision 1 and transforms it past the pending edits. When it receives revision 2, it sees its own edit id and treats the revision as the missing acknowledgement. If the id isn't stored, the server handles `bob` as a new edit.

Two related details matter in production. To survive a browser crash, the client must save its pending edits to local storage. The server must keep every revision after a returning client's base, because it needs them to transform the client's edit. If those revisions are gone, the client has to load the current document. It can then compare its old text with the version it was based on and reapply the changes as new edits.

### Giving each document one order

There must be only one revision 2 for each document. If two servers each store a different revision 2, they create two histories, and their clients diverge. The server should insert the revision only if that number doesn't already exist. A database uniqueness constraint on `(document, revision)` does this. If the insert fails, the server reads the new revisions, transforms the edit past them, and tries the next number.

Most systems also assign each active document to one server, so these retries are rare. If that server fails, another takes over. The uniqueness check still prevents the old server from adding a second version of an existing revision. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) explains how to choose the new owner. [Collaborative Editing](../10-problems/09-collaborative-editing.md) builds the full service.

### Where this design fits

[Google described this protocol](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html) for Google Docs in 2010. Google Wave and ShareDB follow the same approach, and Etherpad uses a closely related one. The server keeps one ordered history, so access checks, version history and snapshots can all use it.

The server also limits the design in three ways:

- Two laptops on the same plane can't merge with each other. They have to wait until both can reach the server.
- A long offline session can be slow to merge. If a client has 5,000 separate pending edits and missed 20,000 revisions, taking each edit past each revision takes 5,000 × 20,000 = 100 million pairs of transforms. Combining edits reduces the work, but with separate edits the cost grows with the product of the two counts. In the [Eg-walker paper](https://arxiv.org/abs/2409.14252), one long-diverged editing history took an hour to merge with the authors' OT implementation.
- This server can't transform edits it can't read. In an end-to-end encrypted document it could still give encrypted edits an order, but the clients would have to transform them.

A CRDT lets copies merge directly, without a server to order their edits.

## 6. CRDTs: give each character an id that never moves

This is the second fix from section 1. Give every character in `HELLO` a number as its id, with gaps between the numbers:

```text
H=10   E=20   L=30   L=40   O=50
```

Each copy stores a set of `(id, character)` pairs. To show the text, it sorts the pairs by id and prints the characters. When Alice inserts `X` before `H`, Alice's copy needs an id below 10, so it adds `(5, X)`. The ids of the existing characters don't change.

The editor still reports an index, so the copy translates it. Bob's editor reports "delete index 1". Bob's copy sees that index 1 is the character with id 20 and sends "delete id 20". Alice's copy looks up id 20, finds it at index 2 after the `X`, and tells Alice's editor to remove index 2. Each index is used only inside the copy it came from. The message uses an id, which every copy understands the same way.

### Two inserts in the same gap

Now start with `abc`, with ids 10, 20 and 30. Alice inserts `X` between `a` and `b`, and Alice's copy uses the midpoint, 15. Bob concurrently inserts `Y` in the same gap and also gets 15. To keep the ids unique, each new id includes the id of the copy that created it. The pairs are `(15@A, X)` and `(15@B, Y)`. If the numbers are equal, the copy id decides the order, with A before B.

![Alice's copy adds (15@A, X) and then receives (15@B, Y). Bob's copy adds (15@B, Y) and then receives (15@A, X). Each copy sorts the same five pairs by id and shows "aXYbc".](assets/crdts-and-operational-transformation/07-stable-ids.svg)

Alice's copy adds its own pair and then receives Bob's. Bob's copy gets them in the opposite order. Both end with the same five pairs, so sorting gives both `aXYbc`. This needs no transform, server, or revision number.

There is still a tie-break. In OT, the transform chooses the order when the edits meet. Here, each id already contains everything needed to order the characters, so the arrival order can't change the result.

### Deletes are stored too

Suppose a delete simply removed the pair. Bob's copy removes `(20, E)` and then merges with a copy that still has it. Combining the sets adds `(20, E)` back, and the `E` reappears.

A copy instead keeps a second set containing the ids of deleted characters. Deleting `E` adds 20 to that set. To merge two copies, take the union of their character sets and the union of their deleted-id sets. To show the text, sort the pairs and skip the deleted ids. The second set still contains 20 after any merge, so the `E` stays deleted.

A copy must never reuse an id. Suppose Alice deletes `X` and then types a new character in the same gap. If the new character gets `15@A` again, every copy hides it, because that id is in the deleted set. Real id schemes also include a counter that increases with every character a copy creates, so the same copy never produces the same id twice.

Two problems remain. Midpoints run out after a few inserts, and the deleted-id set only grows. Sections 10 and 12 deal with them. Before that, the next three sections explain why taking the union converges, and how the same rules work for other kinds of data.

## 7. Why a CRDT converges

A network can deliver updates in a different order to each copy. It can deliver an update twice, because the sender retried. A copy can also receive several updates already combined by another copy. Here are all three cases with inserts `X`, `Y` and `Z`, where `+` means merge:

```text
Alice   {X} + {Y} + {Z}           = {X,Y,Z}
Bob     {Z} + {Y} + {Z} + {X}     = {X,Y,Z}    different order, and Z twice
Carol   {Z} + {X,Y}               = {X,Y,Z}    X and Y already combined by Alice
```

All three copies end in the same state because set union follows three laws:

| Law | What the network can do | A merge that breaks the law |
|---|---|---|
| **Commutative**: `merge(A, B) == merge(B, A)` | deliver updates in different orders | keep the incoming value: the result depends on which copy sent it |
| **Associative**: `merge(A, merge(B, C)) == merge(merge(A, B), C)` | deliver updates already combined | average: `avg(avg(0, 4), 8) = 5`, but `avg(0, avg(4, 8)) = 3` |
| **Idempotent**: `merge(A, A) == A` | deliver an update twice | add: `3 + 3 = 6` |

Local updates need a rule as well. Say state `B` **includes** state `A` when `merge(A, B) == B`. For sets, this means that `B` contains everything in `A`. Each local update must produce a state that includes the old one. Otherwise, merging with an older copy can undo the update. Section 6's first delete broke this rule: the set after the delete no longer included the set from before it. Adding an id to the deleted set follows the rule, because that set only grows.

Some states don't include each other, such as `{X}` and `{Y}`. Their merge is `{X, Y}`, the smallest state that includes both. Papers call a set of states a **join-semilattice** when any two have a smallest state that includes both, and they call that state the **join**. A state-based CRDT is this kind of data type, with a merge that returns the join and local updates that never drop anything already included.

Copies that have received the same updates are therefore in the same state. This property is called **strong eventual consistency** (SEC). The order of the updates doesn't matter, and neither do duplicates. Every update must still reach every copy eventually. Many systems described as "eventually consistent" let replicas disagree after receiving the same updates, then choose a winner or roll some changes back. With SEC, replicas that have the same updates already agree.

SEC guarantees that copies agree, but the result can still be wrong. The next section starts with a merge that follows all three laws but loses data.

## 8. Counters, registers, and sets

The rules also apply to data stored on servers. From here, a **replica** is any server or device that accepts writes to its own copy of the data. The document copies in the earlier sections were replicas too.

### Counters

A post's like counter is stored in two regions. Replica A has counted 3 likes, and replica B has counted 2, so the total should be 5. The replicas exchange state, and B's state reaches A twice.

![With one number merged with +, a resend gives 7. With one number merged with max, the result is 3 and B's likes are lost. With one slot per replica, A's slots 3,0 and B's slots 0,2 merge to 3,2, and a resend leaves them unchanged. More likes make the slots 4,2 and 3,4, which merge to 4,4, a total of 8.](assets/crdts-and-operational-transformation/08-g-counter.svg)

If each replica stores one number, addition gives 5 after the first merge and 7 after the resend, because addition isn't idempotent. Maximum follows all three laws, but it returns 3 and loses B's likes. A single number doesn't show which replica counted each like. The merge can't tell whether 3 and 2 describe five different likes or whether B's two likes are already included in the 3.

A **G-Counter** (grow-only counter) keeps one slot for each replica. A replica increases only its own slot:

```text
state:      P = [p_A, p_B, ...]       p_i = increments made on replica i
value:      sum(P)
increment:  P[me] += 1
merge:      R[i] = max(P[i], Q[i])    for every slot i
```

Merging `[3, 0]` and `[0, 2]` gives `[3, 2]`, which adds up to 5. Merging `[0, 2]` again changes nothing. Then A receives one more like and has `[4, 2]`, while B receives two more and has `[3, 4]`. Each replica's number for the other is now out of date. Taking the maximum in each slot gives `[4, 4]`, or 8, which is 5 + 1 + 2. Only one replica writes each slot, and the number only increases, so the larger value is always newer.

If a replica loses its storage, it can't restart its slot at 0. Until the new count passes the old one, the other replicas keep the larger old value and the new likes don't count. The replica must recover its slot from another replica or start again with a new id. Reading a peer's value is only safe if that peer had every update from the old slot. Otherwise, the replica should use a new id.

Suppose someone removes a like on A. A can't change its slot from 4 to 3, because the new state would no longer include the old one. B still has 4, so the next merge would undo the unlike. A **PN-Counter** (positive-negative counter) uses two G-Counters, with `P` for increments and `N` for decrements. Its value is `sum(P) - sum(N)`. The unlike changes `N` from `[0, 0]` to `[1, 0]`. With `P = [4, 4]`, the value is 8 - 1 = 7. Both G-Counters only grow, so each can be merged using the maximum.

### Registers

A **register** holds one value, such as a document's title. A **last-writer-wins (LWW) register** stores the value with a timestamp, and a merge keeps the value with the larger timestamp. With wall clocks, a replica whose clock is fast can beat writes made later by other replicas.

A **Lamport clock** is a counter that doesn't need a wall clock. It follows two rules:

- Before making a write, a replica adds 1 to its counter and stores the new value with the write.
- When it receives a write, a replica sets its counter to the larger of its own counter and the one it received.

If one write happened before another, its counter is smaller, because the second writer's counter had already reached the first one's value before it added 1. A replica's id breaks ties, so every write has its own `(counter, replica)` pair. Compare the counters first, and then the replica ids. In this example, Alice and Bob each have a replica of the document's title:

```text
                                   Alice's counter   Bob's counter
"Draft" from Alice       (1,A)            1                1      Bob receives it
Alice writes "Plan"      (2,A)            2                1
Bob writes "Roadmap"     (2,B)            2                2      concurrent with "Plan"
they exchange writes                      2                2      (2,B) > (2,A): "Roadmap" wins
Alice writes "Q3 plan"   (3,A)            3                3      Bob receives it, "Q3 plan" wins
```

"Q3 plan" beats "Roadmap" because Alice wrote it after receiving "Roadmap". A smaller counter doesn't prove that one write happened before another. "Plan" and a write numbered `(5,B)` could still be concurrent. Among concurrent writes, the winner is the one with the larger pair, which may not be the most recent. The register converges, but Alice's "Plan" is discarded with no record of the conflict.

A **multi-value (MV) register** keeps all the concurrent values and returns them to the application. The application can merge them or ask the user to choose. Dynamo-style stores call these values **siblings**. To find them, a replica needs to know whether one writer had already received the other write. Lamport clocks can't answer that, but a **version vector** can. It stores the number of updates seen from each replica, and a missing entry means 0:

```text
"Draft"       {A:1}          written by Alice
"Plan"        {A:2}          Alice had seen {A:1}, and this is Alice's update 2
"Roadmap"     {A:1, B:1}     Bob had seen {A:1}, and this is Bob's update 1
```

Vector V **covers** W when every entry in V is at least as large as the matching entry in W. `{A:2}` covers `{A:1}`, so "Plan" replaces "Draft". "Roadmap" also replaces "Draft". Neither new vector covers the other: `{A:2}` has the larger A entry, while `{A:1, B:1}` has the larger B entry. The writes are concurrent, so the register keeps both values. When Alice's app combines them into "Roadmap plan", its vector takes the larger value from each entry and increases Alice's own entry. The result, `{A:3, B:1}`, covers both siblings and replaces them.

Use an MV register when losing a concurrent write isn't acceptable and the application or a person can resolve the conflict. Use LWW when losing one is acceptable, such as for a window position or a status message.

### Sets

A **G-Set** (grow-only set) supports only adds and merges with union. A **2P-Set** (two-phase set) also has a grow-only set of removed elements. An element is in the result if it's in the added set but not the removed set. The characters in section 6 work this way. That's safe for characters because each id is added only once. A shopping list may need milk again, but a 2P-Set would keep it hidden because it's already in the removed set.

An **add-wins set**, also called an **OR-Set** (observed-remove set), gives every add its own tag. Removing an item removes only the tags that the replica has already seen.

![Both replicas start with milk tag (A,1). Alice removes milk, which adds (A,1) to the removed tags. Bob adds milk, which creates (B,1). After the merge, the added tags are (A,1) and (B,1), the removed tags are (A,1), and milk stays on the list because (B,1) wasn't removed.](assets/crdts-and-operational-transformation/09-add-wins-set.svg)

Both replicas start with milk under tag `(A,1)`. Alice buys milk and removes that tag. Bob hasn't received the remove and adds milk again, creating tag `(B,1)`. Merging takes the union of the added tags and the union of the removed tags. `(B,1)` was never removed, so milk stays on the list. If Alice receives Bob's add and then removes milk, the remove covers both tags and milk disappears.

A tag such as `(A,1)` is called a **dot**. It means "replica A's update 1", and it identifies that update on every replica. A remove is an update too, so Alice's remove is `(A,2)`. A vector entry of `{A:2}` means the replica has seen both `(A,1)` and `(A,2)`.

The set's rule must fit the product. Add-wins works for a shopping list, because buying milk twice is better than having none. It can be unsafe for a list of people who have access. Suppose one admin removes a contractor while another admin, who hasn't received the removal, adds the contractor again. The contractor keeps access. A **remove-wins** set would keep the contractor out. If neither admin's change should win automatically, the system needs coordination, such as a server that checks access changes before applying them.

> [!NOTE]
> A Lamport pair such as `(4,A)` gives updates an order. One replica's Lamport counters can skip values. A dot such as `(A,4)` counts A's updates without gaps. A version vector needs dots, because `{A:4}` means that every update from A, from 1 to 4, has been seen. In this note, Lamport pairs start with the counter and dots start with the replica id.

## 9. Sending state, operations, or deltas

In the examples so far, replicas have exchanged their full state. This is a **state-based CRDT**, also called a **CvRDT** (convergent replicated data type). The three laws make reordering and repeated messages safe. If a message is lost, a later one can still carry the update. For one new keystroke, however, a 10 MB document would mean sending a 10 MB message.

An **operation-based CRDT**, also called a **CmRDT** (commutative replicated data type), sends individual updates such as "increment" or "add milk with tag `(A,1)`". Its operations must meet three conditions:

- Concurrent operations must **commute**, so replicas get the same result whichever one they apply first. Two increments commute. "Set the title to Plan" and "set the title to Roadmap" don't, unless the rule compares their timestamps.
- Each operation must take effect once. Networks retry messages, so a replica needs a way to recognize duplicates.
- If one operation happened before another, every replica must apply them in that order. This is **causal delivery**.

Suppose Alice adds milk with `(A,1)` and then removes tag `(A,1)`. The remove is update `(A,2)`. An operation-based set stores only the current tags, so a remove with no matching tag does nothing. If Carol receives the remove first, it has no effect. The add then arrives, and only Carol's list shows milk. It stays there because the remove won't be sent again.

Each operation therefore carries its dot and a version vector of everything its author had already seen. The receiver compares both with its own vector:

```text
operation (r, n), with vector deps:
  n <= own[r]                            already applied, so drop it
  n == own[r] + 1 and own covers deps    apply it, then set own[r] = n
  otherwise                              hold it until those updates arrive

Carol, own = {}
  remove milk: (A,2), deps {A:1}    (A,1) is missing, so hold it
  add milk:    (A,1), deps {}       apply it, own = {A:1}
  held remove: (A,2), deps {A:1}    apply it, own = {A:2}; milk is gone
  add milk:    (A,1) again          1 <= 2, so drop it
```

The same check applies when an update depends on another replica. If Bob renames Alice's list after seeing `(A,1)`, the rename depends on `{A:1}`. A replica that receives the rename first waits for the list to arrive. [Multi-Leader Replication](../05-scaling-data/04-multi-leader-replication.md) shows the same method in a database.

If an earlier operation never arrives, every operation that depends on it keeps waiting. When Carol reconnects, the app sends Carol's vector to another replica. That replica returns the missing operations. The app should do the same if an operation waits too long, and alert someone if it still can't find the missing updates. Until every replica has an operation, at least one replica must keep it so it can be sent again.

A **delta-state CRDT** (Almeida, Shoker and Baquero, 2018) sends only the part of the state that changed. If A's G-Counter changes from `[4, 4]` to `[5, 4]`, A sends `{A:5}`. The receiver uses the normal merge and takes the maximum in that slot, so repeated or reordered deltas don't change the result. Replicas can send lost deltas again or occasionally exchange their full state.

| | What is sent | What the network layer must do | Cost |
|---|---|---|---|
| State-based | the full state | deliver a recent state eventually | large messages |
| Operation-based | one update | drop duplicates and apply in causal order | a delivery log, and a vector with each update |
| Delta-state | the changed part of the state | resend lost deltas or occasionally send the full state | tracking what each replica still needs |

Yjs has features of both the operation and delta approaches. Its [document updates](https://docs.yjs.dev/api/document-updates) contain only the changes, and applying them in a different order or more than once gives the same result. Each Yjs replica keeps a state vector. To synchronize, it sends that vector to another replica, which replies with the missing data. The vector doesn't count deletes, so Yjs sends a separate set of deleted ids. Yjs keeps updates that depend on missing data aside until that data arrives.

## 10. Ids for text that never run out

### Running out of midpoints

In section 6, `X` got id 15, the midpoint between 10 and 20. If you keep typing between `a` and `X`, rounding each midpoint down gives 12, 13 and 14. There's no integer between 14 and 15, so the next character can't get an id. This happens quickly because people usually type several characters in the same place.

One solution makes each id a list and compares lists in dictionary order, one item at a time. If one list is the start of another, the shorter list comes first. An id between `[14]` and `[15]` could be `[14, 5]`, and one between `[14]` and `[14, 5]` could be `[14, 2]`. Each item also includes a copy id. This makes it possible to insert between `[15@A]` and `[15@B]`: the id `[15@A, 7@C]` comes after the first and before the second. Logoot (2009) uses these lists, along with a counter that prevents ids from being reused. Ids can always be made, but they get longer when people keep inserting in the same place, and every character stores one.

### Recording which character came before

**RGA** (Replicated Growable Array, 2011) doesn't put a position in the id. Each character records its own id and the id of the character it was typed after, called its **parent**. A character typed at the start of the document has a special start marker as its parent. Each id is a Lamport pair, as in section 8. A character typed after others have been received therefore has a larger id than all of them.

The links form a tree. To read the document, start at the start marker and visit each character before its children. If a character has several children, visit the one with the largest id first and finish that entire branch before starting the next. This is a depth-first walk, with children ordered from newest to oldest.

![The start marker leads to a, id (1,S). Its children are Y (4,B), X (4,A), and b (2,S), and c (3,S) is under b. Reading children newest first gives "aYXbc". Reading them oldest first gives "abcXY", with both inserts at the end.](assets/crdts-and-operational-transformation/10-inserted-after-tree.svg)

Copy S typed `abc` in order. This made `a` `(1,S)` under the start marker, `b` `(2,S)` under `a`, and `c` `(3,S)` under `b`. Alice's and Bob's copies both have these characters, so both clocks are at 3. Alice types `X` after `a` and gets `(4,A)`. Concurrently, Bob types `Y` after `a` and gets `(4,B)`. From largest to smallest, the children of `a` are `Y`, `X` and `b`. The walk reads `a`, `Y`, `X`, `b` and then `c`, so the text is `aYXbc`.

The figure also shows why the largest id comes first. When Alice types `X` right after `a`, the new character should appear next to `a`. If the oldest child came first, the walk would read all of `b`'s branch before `X` and produce `abcXY`. Both new characters would be at the end of the document. The ids need Lamport counters for the same reason. If each copy started counting its own characters at 1, Alice's `X` would be `(1,A)`. Its id would be smaller than `b`'s, so it would again be placed after `c`.

Section 6's method gives `aXYbc`, while RGA gives `aYXbc`. Both are valid, because Alice's and Bob's edits don't say which of `X` and `Y` should come first. All copies just have to make the same choice.

### Placing a new character in the text

A copy doesn't need to rebuild the tree for every edit. It can keep characters in reading order, including deleted ones, and find the place for each new character:

```go
type ID struct {
    Counter int // Lamport counter
    Site    string
}

func (x ID) Greater(y ID) bool {
    if x.Counter != y.Counter {
        return x.Counter > y.Counter
    }
    return x.Site > y.Site
}

type Char struct {
    ID      ID
    Ch      rune
    Deleted bool
}

// Doc keeps characters in reading order. chars[0] is the start marker, ID{}.
type Doc struct {
    site  string
    clock int
    chars []Char
}

func NewDoc(site string) *Doc { return &Doc{site: site, chars: []Char{{}}} }

func (d *Doc) find(id ID) int {
    for i, c := range d.chars {
        if c.ID == id {
            return i
        }
    }
    return -1
}

// InsertAfter handles a local edit. The caller sends the returned id,
// the parent and the character to the other copies.
func (d *Doc) InsertAfter(parent ID, ch rune) ID {
    id := ID{d.clock + 1, d.site}
    d.Apply(id, parent, ch)
    return id
}

// Apply places a local or received insert. Its parent must already be here.
func (d *Doc) Apply(id, parent ID, ch rune) {
    if d.find(id) >= 0 {
        return // already applied
    }
    d.clock = max(d.clock, id.Counter)
    i := d.find(parent) + 1
    for i < len(d.chars) && d.chars[i].ID.Greater(id) {
        i++ // skip newer siblings and everything under them
    }
    d.chars = append(d.chars[:i], append([]Char{{ID: id, Ch: ch}}, d.chars[i:]...)...)
}

// Delete hides the character. Its record and id stay in place.
func (d *Doc) Delete(id ID) { d.chars[d.find(id)].Deleted = true }
```

`Apply` starts right after the parent and skips characters with larger ids. If a sibling has a larger id, everything under that sibling does too, because a character's id is always larger than its parent's. The loop skips the whole branch. It stops at the first character with a smaller id, or at the end of the list.

Follow both arrival orders. Alice's copy has `aXbc` when `Y` `(4,B)` arrives with `a` as its parent. The next character, `X` `(4,A)`, has a smaller id, so `Y` goes before it and the result is `aYXbc`. Bob's copy has `aYbc` when `X` arrives. The loop skips `Y` because `(4,B)` is larger, then stops at `b` `(2,S)`. The result is also `aYXbc`. These concurrent inserts commute, as section 9 requires.

`Apply` assumes the parent is present, and `Delete` assumes its target is present. Causal delivery, from section 9, makes sure of both. The example focuses on where characters go. A complete version would give every operation a dot, including deletes. A delete would also advance the Lamport clock on every copy that has it. The code scans the whole list, while production libraries use indexes to find ids and positions faster.

Other algorithms use similar links. Automerge lists and text record the character an insert comes after. Yjs uses a form of YATA (2016), which records the neighbours on both sides of the insertion point. The next section shows how these choices affect readers.

## 11. Two words typed at the same spot

Starting from `abc`, Alice types `Hi` right after `a`. Concurrently, Bob types `Yo` in the same place. To keep both words intact, the result should be either `aHiYobc` or `aYoHibc`.

![Left: each copy uses midpoints. H is 15@A, Y is 15@B, i is 17@A and o is 17@B, so sorting gives "aHYiobc". Right: o is under Y and i is under H, so the tree gives "aYoHibc".](assets/crdts-and-operational-transformation/11-interleaving.svg)

On the left, both copies use section 6's midpoint method. Alice's `H` gets `15@A`. The next gap runs from 15 to 20, so `i` gets its midpoint rounded down, `17@A`. Bob's `Y` and `o` get `15@B` and `17@B` in the same way. Sorting the ids gives `aHYiobc`. Every copy agrees, but the two words are mixed together. This is an **interleaving anomaly**. Kleppmann et al. (2019) showed that it can happen in position-based schemes, including Logoot and LSEQ.

On the right, RGA gives `H` id `(4,A)` and `Y` id `(4,B)`. Alice types `i` after `H`, so `H` is its parent. In the same way, Bob types `o` after `Y`, so `Y` is its parent. Each word is one branch. The walk finishes `Y`'s branch before starting `H`'s and gives `aYoHibc`.

### Typing in reverse

RGA can still mix text typed in reverse, with each new character placed before the last. This is unusual within a word. It's common in a to-do list where each new item goes at the top.

Starting from `abc` again, Alice types `i` after `a`, then returns to the same place and types `H`. Bob does the same with `o` and `Y`. Each person sees their word correctly on their own screen, but all four letters now have `a` as their parent:

```text
children of a, largest id first:
Y (5,B)   H (5,A)   o (4,B)   i (4,A)   b (2,S)        result "aYHoibc"
```

Fugue (Weidner and Kleppmann, 2023) lets a character be a child on either side of another one. When Alice types `H` just before `i`, `H` becomes a left child of `i`. Their branch is read as `Hi`, and it stays together even though `H` was typed second.

[The Fugue paper](https://arxiv.org/abs/2305.00583) compares whether concurrent runs of text can mix. "One copy" means that one copy types the entire run. In the last column, the run comes from several copies. This can happen when an app creates a new copy id each time the user reloads the page:

| Algorithm | Typed forward, one copy | Typed backward, one copy | Typed backward, several copies |
|---|---|---|---|
| Logoot, LSEQ | can mix | can mix | can mix |
| RGA | doesn't mix (proven) | can mix | can mix |
| Yjs | doesn't mix (proven) | no example found | can mix |
| Fugue | doesn't mix (proven) | doesn't mix (proven) | doesn't mix (proven) |

The paper found interleaving in several OT algorithms too, so choosing OT doesn't automatically prevent it.

> [!WARNING]
> Every copy can agree on text that no one meant to write. Before choosing an algorithm for text or ordered lists, test concurrent inserts in both directions. Include runs from several copies if your app changes copy ids.

## 12. Deletes, tombstones, and when it is safe to forget

### Why a deleted character stays

Alice deletes `b` from `abc`. Before Bob's copy receives the delete, Bob types `Z` after `b`. `Z` has `b` as its parent. If Alice's copy has discarded `b`'s record, it can't tell where to put `Z`. An RGA delete keeps the record and marks it as deleted. This record is called a **tombstone**. It doesn't appear in the text, but it keeps its place in the list so that characters can still be placed after it. In this example, every copy gets `aZc`.

A tombstone doesn't need the deleted text. Yjs normally discards a deleted character's content, but it keeps the ids and can store a run of them together.

### Removing items from a set without tombstones

The shopping list in section 8 keeps the tag of every removed item. A version vector can replace this growing set of removed tags. Each replica stores its current tags and a vector covering every update it has seen:

```text
                      current milk tags    updates seen
both start            (A,1)                {A:1}
Alice removes milk    none                 {A:2}
Bob adds milk         (A,1) (B,1)          {A:1, B:1}
```

During a merge, a tag held by both replicas stays. If only one replica has a tag, check whether the other replica's vector covers its dot. If it does, the other replica saw the add and later removed it, so the tag is dropped. If not, the other replica hasn't seen the add yet, so the tag stays.

Only Bob has `(A,1)`. Alice's vector, `{A:2}`, covers it, so Alice removed the tag and it's dropped. Only Bob has `(B,1)`, and Alice's vector doesn't cover it, so it's a new add and stays. The merged set contains `(B,1)`, and the vector is `{A:2, B:1}`, the largest value from each entry. The result matches section 8, but there's no set of removed tags. This is an **ORSWOT** (observed-remove set without tombstones), which Riak uses for sets.

Delta updates need more care here. Take a new set where A adds milk as `(A,1)` and eggs as `(A,2)`. A receiver misses the milk delta and gets only the eggs delta. If it sets its vector to `{A:2}`, the vector covers `(A,1)`, but the receiver doesn't have that tag. The next merge would treat milk as removed. To prevent this, send a delta with any earlier deltas the receiver doesn't have, or make the receiver hold it until they arrive.

This method doesn't replace tombstones in text. A vector can show that `b` was deleted, but it can't show where to put `Z`. RGA needs `b`'s record for that.

### How large the metadata gets

A well-known [editing trace](https://github.com/automerge/automerge-perf) contains 182,315 inserted characters and 77,463 deletions. Its final text has 104,852 characters. Suppose each character has an 8-byte counter and an 8-byte copy id, a 16-byte parent id, 1 byte of text, and 1 byte for its deleted flag. A simple layout would use 34 bytes for every inserted character, including deleted ones:

```text
182,315 characters × 34 bytes ≈ 6.2 MB
final text                    ≈ 0.1 MB
                                 about 59 times as large
```

This estimate leaves out pointers and other data-structure costs, which can be much larger. In a [2021 benchmark](https://josephg.com/blog/crdts-go-brrr/) of this trace, a preview of Automerge 1.0 took 291 seconds and used 880 MB of memory. Yjs 13.5.5 took 0.97 seconds and used 3.3 MB. Those results are for old versions, so don't use them to compare the current libraries. They show how much storage and indexing can affect the cost of a text CRDT.

**Run-length encoding** stores a series of similar records as one. When Alice types `Hello` after `a`, the characters have ids `(4,A)` to `(8,A)`, and each one is the parent of the next. Instead of five full records, a copy can store one run: "starts at `(4,A)`, length 5, first parent `(1,S)`, text `Hello`". Inserting a character after `(5,A)`, the `e`, splits the run in two, but none of the ids change. Deleting part of a run can also split it. Most people type several characters in a row, so this usually makes the metadata much smaller. Yjs and Automerge both store consecutive edits compactly. A program that replaces the whole text on every save loses much of the benefit, because each save creates a full set of inserts and deletes.

### When a tombstone can be removed

It isn't safe to remove a tombstone while any future update could still refer to it. If every replica has seen a delete, they all know not to use that character as a parent for new text. An insert made before the delete arrived might still be on its way.

Suppose Alice, Bob and Carol all have `X`, which Alice inserted as update `(A,1)`. Alice then deletes it in `(A,2)`. Before that delete reaches Bob, Bob types `Z` after `X` in `(B,1)`. The insert is delayed. After the delete reaches Bob and Carol, they send Alice their version vectors.

![Alice deletes X as (A,2). Before receiving the delete, Bob types Z after X as (B,1), and the insert to Alice is delayed. Bob reports {A:2, B:1}, and Carol reports {A:2}. The lowest A entry is 2, but Alice doesn't have (B,1), so it's too early to drop X. After Alice applies Z, Bob's report counts and the delete is stable.](assets/crdts-and-operational-transformation/12-stability-in-flight.svg)

The lowest A entry across the three vectors is 2, so every replica has seen the delete. If Alice discarded `X` now, the delayed `Z` would arrive with a parent Alice no longer has. Bob's report, `{A:2, B:1}`, says `(B,1)` exists, but Alice's vector, `{A:2}`, doesn't cover it. Alice must wait for that update before using Bob's report.

1. Keep the latest usable report from each replica. A report is usable once your own vector covers it, which means you have applied every update it includes.
2. If you don't have a usable report from every replica, wait.
3. Take the lowest value in each entry across those reports and your own vector. Updates covered by the result are stable.

Once Alice's copy applies `Z`, its vector becomes `{A:2, B:1}` and covers Bob's report. Every usable report includes `(A,2)`, so each replica had seen the delete when it sent its report. Alice's copy already has every update those replicas made before their reports. Any new update it receives from them was made later, after its author had seen the delete. The delete is now **causally stable** on Alice's copy, so no update still to arrive can use `X` as its parent.

### Checking the character on the right

Even after the delete is stable, removing a tombstone can change where section 10's `Apply` puts a later insert. Suppose `X`, with Lamport id `(4,A)`, is the tombstone, and `Z` comes right after it. One copy has removed `X`, another still has it, and both have received `Z`. Bob made many other edits before typing `Z`, so `Z` has id `(9,B)`. Alice's delete used counter 5. Carol has seen the delete, but not `Z` or Bob's other edits. Carol types `W` after `a` and gets the next counter, so its id is `(6,C)`:

```text
W is (6,C), and its parent is a

copy that kept X:      a   X (4,A)   Z (9,B)   b     stops at X, because 4 < 6   "aWZbc"
copy that removed X:   a   Z (9,B)   b               skips Z, because 9 > 6      "aZWbc"
```

The copies diverge. A copy using this list must also wait until the **insert** of the character on the tombstone's right is stable. If nothing is on the right, only the delete has to be stable. Once the insert of `Z` is stable, every insert that arrives later was made after its author saw `Z`, so it has a larger Lamport id. If a later insert reaches this spot, it stops before `Z`, just as it would have stopped before the tombstone. The exact rule depends on how an algorithm places characters, so don't use this rule for another CRDT without a proof.

### Replicas that stop reporting

Suppose Carol's phone goes offline before receiving `(A,2)` and never comes back. Its last usable report is `{A:1}`, so the minimum for A stays at 1. No later update from A can become stable. The system needs a list of active replicas and an **expiry rule** that removes one after it has been silent for a set time. Open peer-to-peer systems may not have such a list, so they can't use this method.

If an expired replica comes back, it must download a fresh copy instead of merging its old state, because its offline edits may refer to tombstones that are gone. To save those edits, the app can compare the replica's old text with the last version it synchronized. It can then make the same changes as new edits to the fresh copy. Some changes may need a person's help.

### What Yjs and Automerge do

Check how your library handles deletes before you plan any cleanup. The [Yjs README](https://github.com/yjs/yjs/#yjs-crdt-algorithm) explains that tombstones can't be removed while their order still matters. Yjs can discard deleted content, combine neighbouring records, and replace the children of a deleted object with a small placeholder. [Automerge documents](https://automerge.org/docs/reference/under-the-hood/merge-rules/) carry their history with them. Don't try to delete internal records from either library using the rules above.

If the history becomes too large, you can copy the current content into a new document with a new id. All replicas must switch to it. First, stop writes to the old document and collect any pending changes. Then copy the content and direct all clients to the new document. The old document's edits can't be merged into it, because their ids belong to a different history. Any late edits must be compared with the old content and made again as new changes. Copying only the current content also removes the old undo and version history, so keep an archive if users need it.

### Replica ids

Two writers must never use the same replica id at once. Suppose two browser tabs share id B and each has seen `{B:7}`. Both call their next edit `(B,8)`. When one tab receives the other's edit, it thinks it has already applied `(B,8)` and drops it. The tabs now diverge. Restoring an old phone backup can cause the same problem. If the phone gets its old id and counter back, it reuses the numbers of updates it has already sent.

A new id for each session avoids this, but each writer that makes an edit adds an entry to the version vector. If an entry takes 12 bytes, 10,000 writers add about 120 KB each time the full vector is sent. [Yjs uses a new client id for every session](https://docs.yjs.dev/api/faq) and warns about reusing one. If your CRDT supports reusing ids, the app must prevent two active writers from using the same id. It must also restore the id, its latest counter, and the matching document state together. If it can't, use a new id. Save any unsent edits before replacing the old id.

## 13. Beyond plain text

### Maps and JSON

A map CRDT stores a register or another CRDT under each key, so a JSON document becomes a tree of CRDTs. Automerge lets you edit the document as JSON. Yjs provides types such as `Y.Map`, `Y.Array` and `Y.Text` that can be nested. Changes to different keys can both be kept. If two replicas set the same key, a register rule decides what the app sees.

You also need a rule for one replica deleting a key while another changes it. Suppose Alice deletes a shape from a drawing while Bob changes its colour. If the delete wins, Bob's change is lost. If the update wins, the shape comes back. [Automerge keeps the updated value](https://automerge.org/docs/reference/under-the-hood/merge-rules/) when one side deletes a map key and the other sets it. Check the rules for nested objects separately, because setting a key and editing an object already stored there are different operations.

### Formatting

A bold range has a start and an end. If these are indexes, a concurrent insert can make the wrong words bold, for the same reason as in section 1. Attach each end to a character id instead, so it moves with that character. The app must also decide whether text typed at either edge should be bold. Peritext (Litt et al., 2022) gives rules for this and for overlapping formatting.

### Moving an item

If a move deletes an item and inserts it somewhere else, the item can be duplicated. Suppose Alice and Bob both move milk. Each deletes the original and inserts milk with a new id. After the merge, the original is gone, but both new items remain. Kleppmann (2020) instead gives the item an LWW register for its position. Each move sets that register, so the merge chooses one position for a single item. The position must be a stable list position, such as a CRDT position id, because a numeric index could still point to the wrong place.

Trees can also form cycles. Alice moves folder A into folder B while Bob moves folder B into folder A. Each move is valid by itself, but together they make a cycle that isn't connected to the root. A central server can reject the second move, as Figma does. Without a server, replicas need a move algorithm that prevents cycles in the same way on every replica (Kleppmann et al., 2021).

### Undo

Undo usually means reversing your own last edit while keeping other people's later changes. Suppose Alice inserts `X` at the start of `abc`, and Bob then inserts `Z` before it. The text is now `ZXabc`.

With OT, undoing Alice's insert starts as `delete(0)`. Bob's insert at index 0 changes it to `delete(1)`, so it removes `X`. Using `delete(0)` would remove `Z`. With a CRDT, Alice's undo names the id of `X`. If Alice later redoes the insert, the app must either create a new id or use a library that tracks which characters are visible. Removing the id from the deleted set would break the CRDT's rule that state only grows. Undoing a property change needs another rule when someone else has changed the property since. Often, the app should leave the newer value alone.

### Cursors and online status

Cursor positions and online status change often, and old values quickly become useless. Send them separately from document edits, keep only the latest value for each session, and remove values that haven't been updated recently. Yjs has a separate awareness protocol for this. Attach a cursor to a character id, or use the library's relative position, so that edits before the cursor don't put it in the wrong place. With OT, transform the cursor's index as each edit arrives. These temporary updates don't need to be in the document's history.

## 14. Choosing OT, a CRDT, or neither

First, decide whether copies have to merge without your server. If they do, use a CRDT. If every change can go through your server, compare all of these options:

| | Server-ordered OT | Rebase through a server | LWW for each property | Text CRDT |
|---|---|---|---|---|
| How conflicts are handled | the server transforms each late edit | the server rejects an out-of-date edit, and the client rebases it and tries again | the server keeps the last value it received | any two copies can merge |
| What it needs | one order for each document and correct transforms | one order for each document, and steps that can be adjusted to fit new changes | one order for writes to each property | a CRDT library, and dependable storage or replicas to pass on updates |
| Data for each character | none, but the server stores revisions | none, but the server stores steps | none | ids, links and tombstones, usually stored in runs |
| Long offline edits | need old revisions, and many transforms | may need many rebases, and some steps may no longer fit | property values may be overwritten | can merge, but the missing updates may be large |
| Good fit | text edited through a server | structured documents whose editor supports rebasing | shapes and settings where losing one conflicting value is acceptable | text that must merge directly between copies, or an editor with strong CRDT support |

Rebasing is useful when the editor already has operations that fit it. [ProseMirror's collaboration system](https://prosemirror.net/docs/guide/#collab) uses a central authority to accept steps in one order. If a client's step is based on an old version, the client gets the new steps, rebases its own, and sends them again. The authority doesn't transform steps for the client. Some steps can't be adjusted, for example when the content they changed has been deleted.

A CRDT can still be a good choice when every client connects to a server. A library may already support your editor, storage and offline work. With Yjs, the server can store and forward binary updates without assigning revision numbers, so different servers can receive updates for the same document. If the server must check permissions or validate parts of a document, it has to read and understand those updates. Compare that work with the cost of maintaining OT code and giving each document one order.

> [!IMPORTANT]
> Use a CRDT if copies must merge without your server. If your server handles every change, choose based on the data, how long users work offline, your editor's libraries, and who will maintain the system. Offline editing alone doesn't mean you need a CRDT.

Consider a checklist used offline on tablets and always synchronized through your server. The server could use LWW for its checkboxes if overwriting one of two conflicting changes is acceptable. Shared notes are different, because replacing the whole text could discard another person's work. They need a text merge, such as a text CRDT. If comments don't need shared editing, store each one separately with its own id. Different fields can use different methods.

### Figma: properties through a server

[Figma's 2019 design](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) gives each document its own server process and uses LWW for each object property. The server decides the order, so a write doesn't need a timestamp. Changes to different properties on the same shape can both be kept. If two people set the same property, the last value the server receives wins.

Clients show their changes immediately. If a client has sent a new colour that hasn't been acknowledged, it ignores older colour values from the server. Otherwise, the shape would briefly change back and cause a flicker. This is similar to pending edits in section 5. However, a property update replaces the value, so it doesn't need to be transformed.

For child order, Figma gives each object a **fractional index**, a position between its neighbours, similar to section 6's midpoints. It stores the parent and position as one property, so a move can't combine one person's parent with another person's position. The server rejects moves that would make a cycle. This method suits layers, where a person can easily fix the order. LWW still replaces the whole value when two people edit the same text, so at the time of the article, Figma didn't merge those text edits.

### An approach between OT and CRDTs

Eg-walker (Gentle and Kleppmann, 2025) stores index-based edits and which earlier edits each one had seen. Copies don't keep CRDT ids for every character in memory. If edits happen one after another, they can be applied using their indexes. To merge concurrent edits, Eg-walker temporarily builds CRDT data for the relevant history and discards it after the merge. The history described in section 5 took an hour to merge with the authors' OT implementation and 24 ms with Eg-walker. Copies can also merge directly. OT and CRDTs are useful models, but an algorithm can use ideas from both.

### Databases

Databases have to make the same choices. Riak's data types and Redis Software's Active-Active databases use CRDTs for data such as counters and sets, so each region can accept writes locally. Cassandra resolves regular cell conflicts using write timestamps. DynamoDB global tables use LWW for each item in their eventually consistent mode, and their strongly consistent mode works differently. Azure Cosmos DB uses LWW by default for conflicts between write regions, although some conflicts, such as deletes, have additional rules. With LWW, one of two conflicting values is lost, so check how much data each conflict replaces. Two changes to different fields in a DynamoDB item still conflict in this mode, because LWW applies to the whole item.

## 15. Incidents

### The same typing appears twice after reconnecting

A user types one character, loses the connection and reconnects. Now everyone sees that character twice. The server log has two revisions with the same content and base revision.

<details><summary>What should you check, and how do you fix it?</summary><p>Check the edit ids on both revisions. If one edit has two ids, the client created a new id when it tried again. If both revisions have the same id, the server didn't detect the duplicate. Save the id with the pending edit and reuse it for every retry. On the server, store the id with the revision in the same transaction and enforce uniqueness. Test a disconnect after the server saves the edit but before the client gets the acknowledgement.</p></details>

### Two browser tabs stop agreeing

Edits from one tab never appear in the other, even after both reload their updates. Both tabs use the same replica id, and different edits have the same dot.

<details><summary>What should you check, and how do you fix it?</summary><p>Compare the content of updates with the same dot. If the content differs, each tab may be treating the other's edit as a duplicate. Stop both tabs from writing with that id and save their unsent changes. Start from a trusted copy with a new id, then add the missing changes as new edits. Give each active writer its own id, as described in section 12.</p></details>

### Old documents take longer to load each month

Files and first-load times keep growing, even though the visible text stays about the same size.

<details><summary>What should you check, and how do you fix it?</summary><p>Compare the visible text with the number of inserts, deletes, stored runs and replica ids. Look for code that replaces the whole document on every save. If it does, change it to send only the edits. Check whether the library can combine or compress saved updates. If the history itself is too large, use the document switch described in section 12. Don't remove a library's tombstones yourself.</p></details>

### A custom CRDT hasn't removed any tombstones for weeks

This system uses the cleanup rules from section 12. Its tombstone count keeps rising, but its stability minimum hasn't changed.

<details><summary>What should you check, and how do you fix it?</summary><p>Find the replica that is holding back each entry in the minimum. It may have stopped reporting, or its latest report may cover updates this replica doesn't have. Fetch any missing updates first. Don't count a report until you have every update it covers. If the replica really is inactive, apply the expiry rule, and don't let it merge its old state later. Also check whether the insert on the tombstone's right is stable.</p></details>

### Version vectors keep growing

An old document has thousands of version vector entries but only a few current editors.

<details><summary>What should you check, and how do you fix it?</summary><p>Compare the number of replica ids with the number of sessions that made edits. The app may create an id for each tab or page load. This is normal in Yjs, so first measure whether the vector causes a problem. Don't force users to share ids. Only reuse an id if the library allows it and the app can meet section 12's rules. If the vector is too large, switch to a new document.</p></details>

### Letters from two words are mixed together

Every copy shows the same mixed text, and refreshing doesn't fix it.

<details><summary>What should you check, and how do you fix it?</summary><p>The copies converged, so check the insert operations. Find out where each word was inserted, which direction it was typed, and whether its copy id changed. Compare the algorithm with the table in section 11, and test the same edits on the version you use. A position-based algorithm may mix forward typing. RGA can mix reverse typing, and Yjs can mix reverse runs from several copies. Changing the algorithm usually needs a document migration. It won't fix text that has already been mixed, so a person must correct it.</p></details>

### A deleted item returns on one replica

Only one replica still shows the item. Its log shows that the remove arrived before the add.

<details><summary>What should you check, and how do you fix it?</summary><p>Check whether the remove included the add in its dependencies and whether the replica held it until the add arrived. If not, fix causal delivery as described in section 9. Delivery will work for new operations, but the old remove won't run again. Compare the affected replica with a trusted copy, then rebuild it or apply a repair update. Keep its unsent edits. Changing the message format alone won't fix the bug, because the receiver must also handle missing updates.</p></details>

### An item appears twice after two people move it

The duplicates appear only after two people move the same item concurrently.

<details><summary>What should you check, and how do you fix it?</summary><p>Check whether each move deletes the old item and inserts a new one. If so, the deletes combine, but both new items remain. Use one item id and one register for its position, as described in section 13. Remove the existing duplicates after deciding which copy to keep.</p></details>

### Copies differ after adding peer-to-peer editing to OT

The copies agreed when every edit went through the server. Now that three or more peers can exchange edits, some copies stay different.

<details><summary>What should you check, and how do you fix it?</summary><p>Run the same edits in different orders and check TP2. Passing TP1 isn't enough. Either send every edit through one server again, or move peer-to-peer editing to a system designed for it. To repair affected documents, choose a trusted copy or recover the intended edits. Changing the algorithm doesn't repair their current text.</p></details>

## 16. What this does not solve

**Meaning.** A text merge works on characters and operations. Alice might change a sentence to "ship Friday" while Bob changes it to "ship Monday". The merge can keep text from both without knowing that the sentence should give one date. The app may need to show the conflict or ask someone to review it.

**Rules across replicas.** Two replicas can each make a valid change that breaks a rule when combined. Suppose one item is left in stock, and the count is a PN-Counter with a value of 1. A and B each sell it before hearing from the other. Each adds 1 to its own slot in `N`, so after the merge, the stock is -1. The counter correctly kept both sales, but it couldn't enforce the stock limit.

The replicas could coordinate before each sale. Another option is **escrow**, where the available stock is divided between them in advance. If there are 10 items, A and B could each be allowed to sell 5. They can sell without checking with each other until they run out, but they must coordinate to move unused stock. Each sale and transfer must also be applied only once. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) covers coordination. Unique usernames need coordination or a way to resolve duplicates later.

**Security.** Convergence assumes that replicas follow the protocol. A malicious replica could reuse dots, send different updates with the same id, or make changes it isn't allowed to make. A server can check each update before passing it on. A peer-to-peer system needs authenticated updates, safe dependency checks, and permission rules that still work when permissions change concurrently. A signature can prove who created an update, but it can't prove that they were allowed to make it.

## 17. Interview use

These questions build on the main ideas. Use the last column when the interviewer asks for more detail.

| Question | Main answer | If asked for more detail |
|---|---|---|
| Why not lock the document? | A lock for each key press adds a network delay. A lock held while someone types makes other people wait. Neither works offline. | Smaller locks reduce conflicts, but people editing the same paragraph still have to wait. |
| What makes two edits concurrent? | Neither author had received the other's edit. | Clock time can't tell you this. Version vectors can. |
| How do OT and CRDTs differ? | OT adjusts an index when an edit arrives. A CRDT gives each update information that lets copies merge it in any allowed order. | `T` needs two edits based on the same text. CRDT merges also need each update to keep what the state already includes. |
| What do TP1 and TP2 guarantee? | TP1: two concurrent edits give the same text in either order. TP2: a third edit is rewritten the same way, whichever order it moves past the first two. | Copies that show their own edits immediately need TP1. They also need TP2 if they can move the same edit past the same two edits in different orders. One server order prevents that, so only TP1 is needed. Copies can still agree on text that loses an author's intention. |
| Why allow only one OT edit in flight? | Its base is always a revision the server has stored. | The server needs one history instead of separate state for each client. New typing waits in a buffer but appears on screen immediately. |
| What if an edit's acknowledgement is lost? | Send it again with the same edit id. | The server stores the id and revision together. The client recognizes its edit when the server sends that revision. |
| How does a text CRDT order two inserts at the same place? | RGA puts the larger Lamport id first and then visits that character's children. | A character's id is larger than its parent's, so the code can skip a whole branch. Other algorithms can choose a different order. |
| Does convergence mean the text is right? | No. Copies can all show the same mixed words. | Test text typed in both directions and runs from several copies. |
| When can you remove a tombstone? | Never while a future update could refer to it. | Use a report only after receiving every update it covers. The delete must be stable, and an algorithm like this RGA must also check the character on the right. Check what your library does first. |
| How would you design a whiteboard like Figma? | Put changes to each document in order on a server and use LWW for each property. | Ignore old server values while a local change is unacknowledged. Store a child's parent and position together. Choose another method for shared text. |
| How would you design an offline notes app? | If devices must merge directly, use a text CRDT. If they always use a server, compare a CRDT with OT and other options. | Find out how long users are offline and how large the edits are. Plan replica ids, storage, and how to recover unsent edits. |
| Can a CRDT keep stock above zero? | A PN-Counter can't do that by itself, because two replicas can sell the same item. | Coordinate each sale, or give each replica some stock to sell. |

## 18. Check yourself

Try each question before you open the answer.

<details><summary>1. From "abcde", Alice runs insert(2, 'X') while Bob runs delete(2). What does each copy do, and what is the final text?</summary><p>Alice's copy becomes abXcde. Bob's delete becomes delete(3) and removes c, which gives abXde. Bob's copy becomes abde. Alice's insert stays at index 2, because that gap didn't move, and this also gives abXde. Bob wanted to delete c, and Alice wanted X between b and c. Both edits did what their authors meant.</p></details>

<details><summary>2. Bob's client has delete(0) in flight on "abc", with base 4. Revision 5 then arrives. It is Alice's delete(0). What happens?</summary><p>Bob already sees bc. Both users deleted a, so revision 5 does nothing on Bob's client, and its pending delete also has nothing left to do. Bob still sees bc. When the server processes Bob's delete, it also has nothing to do. The server still needs to record its edit id and acknowledge it, perhaps as an empty revision. Otherwise, Bob's client could wait forever or send it again.</p></details>

<details><summary>3. Two regions use HyperLogLog to count unique visitors. Each has a fixed set of registers that only increase. They use the same settings and hash function, and merging keeps the larger value in each register. Is this a CRDT? Would one total page-view count per region also work if you added the totals when merging?</summary><p>HyperLogLog is a state-based CRDT. Taking the maximum in each register follows all three laws, and each update can only increase a register. The result is still an estimate. Adding two page-view totals isn't idempotent, so receiving one twice would count its views twice. Use a G-Counter with one slot for each region. The HyperLogLog note linked in section 20 explains the registers.</p></details>

<details><summary>4. Starting from "abc", Bob types Y after a, with id (4,B). Carol receives Y and types Z right after a. Alice hasn't seen either one and types X after a, with id (4,A). What id does Z get, and what does RGA show on every copy?</summary><p>Carol has seen counter 4, so Z is (5,C). The children of a are Z (5,C), Y (4,B), X (4,A), and b (2,S). Reading the largest first gives aZYXbc. Carol saw Y before typing Z right after a, so Z comes before Y as Carol intended.</p></details>

<details><summary>5. Alice's vector is {A:5, B:2, C:3}. It has just received Bob's report, {A:5, B:3, C:3}, and Carol's, {A:4, B:2, C:3}. Bob hasn't sent any earlier reports. Which of A's updates are stable on Alice's copy? What changes after Alice applies (B,3)?</summary><p>Alice can't use Bob's report yet, because it covers (B,3) and Alice doesn't have that update. There's no earlier report from Bob, so Alice can't mark any of A's updates as stable. After Alice applies (B,3), both reports are covered by Alice's vector. The lowest value for A is 4, so (A,1) to (A,4) are stable. Carol's report doesn't cover (A,5), so it isn't stable. To remove a text tombstone, Alice may also need to check the character on its right.</p></details>

<details><summary>6. An admin removes Dana from an access list. Another admin hasn't received the removal and adds Dana again. What happens with an add-wins set? What should you ask before choosing it?</summary><p>The new add has a tag that the removal didn't cover, so Dana still has access after the merge. Ask whether a removal must always block an add made without seeing it. If so, consider a remove-wins set, but decide how to give Dana access again later. If removal must take effect everywhere immediately, a CRDT alone isn't enough. The system must also stop offline devices from granting access based on old permissions.</p></details>

<details><summary>7. A field app works offline for a day. It has checkboxes and a shared notes field, and each device later synchronizes through your server. Do you need one CRDT for everything?</summary><p>No. Use LWW for each checkbox if replacing a conflicting value is acceptable. If every conflict must be reviewed, show both values to a user. The notes need a text merge so that one day's work doesn't replace someone else's. A text CRDT can do this, but you could also use server-ordered OT if it handles the longest expected offline sessions fast enough. Keep each device's unsent changes and make retries safe. If devices must also merge directly, all the shared data needs a way to merge without the server, such as CRDTs.</p></details>

## 19. Quick reference

```text
Concurrent   neither author had received the other's edit
Goals        convergence: same edits, same text
             intention: each edit does what its author meant

OT           T(edit, other): rewrite edit to apply after other
             both must be written for the same text
             insert on left: +1; delete on left: -1; edit on right: 0
             same index: two inserts use copy id; two deletes run once
             several edits: use each one as it was applied
TP1          two edits, either order, same text
             apply(apply(s, alice), T(bob, alice))
               == apply(apply(s, bob), T(alice, bob))
             needed when copies show their own edits immediately
TP2          a third edit past the same two edits, in either order:
             it must be rewritten the same way
             T(T(alice, bob), T(carol, bob))
               == T(T(alice, carol), T(bob, carol))
             needed if copies can move it in different orders
             one server order prevents that, so only TP1 is needed
             but every copy can still agree on the wrong text
OT server    revision = edit number; base = last revision received
             rewrite pending edits too; keep one edit in flight
             on reconnect: reuse edit id; server removes duplicates

CRDT         merge: commutative, associative, idempotent
             each update keeps what the old state included
             same updates, same state: strong eventual consistency
Counter      G-Counter: one slot per replica, merge by max
             PN-Counter: one G-Counter to add, one to subtract
Lamport      add 1 before writing; after receiving, take the larger value
Vector       updates seen from each replica; covers = every entry is >=
Register     LWW keeps one value; MV keeps concurrent values
Add-wins     each add has a tag; a remove covers only tags already seen
Operations   concurrent ones commute; apply once, in causal order
Deltas       merge like state; resend lost deltas

RGA          id = (Lamport counter, copy); parent = character before it
             visit larger ids first and finish each branch
             to insert: start after parent, skip larger ids
Mixed text   position ids can mix words; RGA can mix reverse typing
Tombstone    hides a character but keeps its place
Removal      use reports whose updates you already have
             delete must be stable on all active replicas
             this RGA: the insert on its right must be stable too
             an inactive replica can block cleanup
Replica id   never use one id for two active writers

Choose       copies merge without your server: CRDT
             every change uses your server: OT, rebase, LWW per property,
             or a CRDT if its library or offline support is a better fit
```

## 20. Related notes

- [Multi-Leader Replication](../05-scaling-data/04-multi-leader-replication.md): causal delivery and concurrent writes in a database.
- [Leaderless Replication](../05-scaling-data/05-leaderless-replication.md): how a database stores siblings.
- [HyperLogLog](05-hyperloglog.md): another data type that can merge by maximum.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): choosing one server and coordinating changes.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): retries and duplicate messages.
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): connections for edits and presence.
- [Collaborative Editing](../10-problems/09-collaborative-editing.md): a full system design that builds on this note.

### Papers and articles

- Ellis and Gibbs, *Concurrency Control in Groupware Systems* (1989): the original OT algorithm, dOPT.
- Nichols, Curtis, Dixon and Lamping, *High-Latency, Low-Bandwidth Windowing in the Jupiter Collaboration System* (1995): OT with a central server.
- Imine, Molli, Oster and Rusinowitch, *Proving Correctness of Transformation Functions in Real-Time Groupware* (2003): checking published transforms with a theorem prover.
- Oster, Molli, Urso and Imine, *Tombstone Transformation Functions for Ensuring Consistency in Collaborative Editing Systems* (2006).
- De Porre, Ferreira and Gonzalez Boix, [VeriFx: Correct Replicated Data Types for the Masses](https://arxiv.org/abs/2207.02502): discusses earlier checks of transforms.
- Shapiro, Preguiça, Baquero and Zawirski, *Conflict-Free Replicated Data Types* (2011): state-based and operation-based CRDTs and strong eventual consistency.
- Roh, Jeon, Kim and Lee, *Replicated Abstract Data Types* (2011): RGA.
- Almeida, Shoker and Baquero, *Delta State Replicated Data Types* (2018).
- Kleppmann, Gomes, Mulligan and Beresford, *Interleaving Anomalies in Collaborative Text Editors* (2019).
- Kleppmann, *Moving Elements in List CRDTs* (2020).
- Kleppmann, Mulligan, Gomes and Beresford, *A Highly-Available Move Operation for Replicated Trees* (2021).
- Litt, Lim, Kleppmann and van Hardenberg, *Peritext: A CRDT for Collaborative Rich Text Editing* (2022).
- Weidner and Kleppmann, [The Art of the Fugue](https://arxiv.org/abs/2305.00583) (2023): how often concurrent text can become mixed.
- Gentle and Kleppmann, [Collaborative Text Editing with Eg-walker](https://arxiv.org/abs/2409.14252) (2025).
- Kleppmann, Wiggins, van Hardenberg and McGranaghan, *Local-First Software* (2019): apps that work without a server.
- Evan Wallace, [How Figma's multiplayer technology works](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) (2019).
- Joseph Gentle, [5000x faster CRDTs: An Adventure in Optimization](https://josephg.com/blog/crdts-go-brrr/) (2021).

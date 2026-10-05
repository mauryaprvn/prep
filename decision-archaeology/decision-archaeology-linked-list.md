# Decision Archaeology: Linked List

Companion to `markdown/dsa/linked-list.md`. That note builds each problem as a small tweak on the previous one: delete with a dummy, reverse a whole list, reverse a window, reverse in groups, two pointers with a gap, build a new list with `dummy` + `tail`. This note plays the candidate deriving each of those answers cold: the first version that looks like a defensible reading of the tweak, the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-hashing.md`, and the rest of the family; same shared catalog in `markdown/dsa/pitfall-patterns.md`.

Linked-list bugs have a different flavor from sort-key or recurrence bugs. The algorithm is usually obvious ("reverse the window", "advance a gap pointer"). What goes wrong is **pointer bookkeeping**: the order two assignments run in, whether a link left behind still points into the structure you thought you cut loose, whether the first node needs special treatment, whether the loop's exit condition really means "done". And the failure is often loud and weird (a cycle, a nil dereference, a loop that never ends) rather than a plausible wrong number. Every counterexample below was run in Go; the outputs quoted are the real ones, not hand traces.

A second thing this note tracks, because it is just as useful: **variants that look wrong but are fine.** Several "obvious bugs" (a different middle-finder, a different insertion strategy, a different carry formulation) were tested and turned out to be correct. Knowing which forks are free choices and which are load-bearing is what stops you wasting interview time defending the wrong one.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which tweak from `linked-list.md` it uses.
2. Play the candidate: write the version that looks like the most natural reading, and say why it's tempting.
3. Break it with a concrete, verified input: the trace, the wrong output, the true output.
4. Repeat until the accepted solution is the only thing left standing.
5. Record the forks that were tested and turned out to be *free* (both choices correct).
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

Notation: lists are written `[1 2 3]`; `CYCLE` means a walk from the returned head revisits a node; `PANIC` means a nil-pointer dereference.

---

## Beat 1 — Remove Duplicates II: Who Owns The Head, And When `prev` May Move

### Remove Duplicates from Sorted List II ([LC 82](https://leetcode.com/problems/remove-duplicates-from-sorted-list-ii/))

Delete **every** value that appears more than once, keeping only values that appear exactly once. Tweak used: LC 83's "keep one copy" becomes "drop the whole run", which can drop the head.

**Attempt 1 — keep the LC 83 shape: `prev` starts at `head`, return `head`.** LC 83 never removes the head (the first copy always survives), so a candidate reuses its skeleton: `prev := head`, look at `prev.Next`, return `head`. It is tempting because the loop body (spot a run, skip it, relink `prev.Next`) is the part that is new, and the scaffolding feels settled.

Counterexamples (verified):

| input | expected | `prev := head` version |
|---|---|---|
| `[1 1 2]` | `[2]` | `[1 1 2]` (nothing removed) |
| `[1 1 1]` | `[]` | `[1]` |
| `[1 2 2 3 3 4]` | `[1 4]` | `[1 4]` (correct, the head was not in a run) |

**Why it's wrong:** the loop only ever inspects `prev.Next`, i.e. nodes *after* the head. A run that starts at the head has no `prev` to hang the relink on, so it is invisible. The third row is the trap: it passes, and that is the example most people hand-trace first.

**Attempt 2 — introduce the dummy, but advance `prev` after skipping a run.** After skipping a run, `prev.Next = cur` is done, so "move on" feels natural: `prev = cur`.

Counterexample (verified): `[1 2 2 3 3 4]` should give `[1 4]`. After the `2 2` run is skipped, `cur` is `3`, which *itself starts another run*. Moving `prev` onto it hides that run from the next iteration: result `[1 3 3 4]`. `[1 2 3 3 4 4 5]` gives `[1 2 4 4 5]` instead of `[1 2 5]`.

**Why it's wrong:** `cur` after a skip has only been proven *different from the run just removed*. It has not been proven *unique*. `prev` may only advance onto a node already known to survive, and that knowledge arrives only on the `else` branch (no duplicate ahead). So the rule is: `prev` moves in exactly one place.

**Attempt 3 — the LC 83 reflex: delete one copy at a time (`prev.Next = cur.Next`).** Verified: `[1 2 2 3]` gives `[1 2 3]`, `[1 1 1]` gives `[1]`. This is LC 83's answer. The problem changed from "dedupe" to "remove anything duplicated" and the copy-by-copy deletion was never re-derived.

**What survives:** a dummy owns the head, `prev` advances only when the node after it is proven unique, and a duplicate run is removed *entirely* by remembering its value and skipping to the first different node.

```go
func deleteDuplicates(head *ListNode) *ListNode {
	dummy := &ListNode{Next: head}
	prev := dummy // last node known to survive
	for prev.Next != nil {
		cur := prev.Next
		if cur.Next != nil && cur.Next.Val == cur.Val {
			v := cur.Val
			for cur != nil && cur.Val == v { // skip the whole run, including its first node
				cur = cur.Next
			}
			prev.Next = cur // prev stays put: cur is not yet proven unique
		} else {
			prev = cur // only here is cur proven to survive
		}
	}
	return dummy.Next
}
```

Verified on all five inputs above, including `[1 1 1]` giving `[]` and `[1 2 3 3 4 4 5]` giving `[1 2 5]`.

**Free fork (tested):** nothing else in this solution is a free choice; the "advance `prev` on the else branch only" rule is the whole point.

**Reusable moves:** tag P30 (a sentinel that absorbs the outermost operation) and a new P60 below (a pointer may only advance onto a node whose status is already proven).

---

## Beat 2 — Reverse Between: The Two Fix-Up Lines Are Ordered

### Reverse Linked List II ([LC 92](https://leetcode.com/problems/reverse-linked-list-ii/))

Reverse positions `left..right` (1-indexed). Tweak used: LC 206's three-pointer loop runs `right-left+1` times; two links outside the window must then be repaired.

**Attempt 1 — fix-ups in the "natural" order: connect the front first.** After the loop, `prev` is the window's new front and `cur` is the node after the window. The first thing a candidate wants to do is the visible link: `before.Next = prev`. Then "and the old front should point to `cur`", which they write as `before.Next.Next = cur`, reading `before.Next` as "the old front" out of habit.

Counterexample (verified): `[1 2 3 4 5]`, `left=2, right=4`, expected `[1 4 3 2 5]`. After `before.Next = prev`, `before.Next` is *the new front* (`4`), not the old front (`2`). The second line therefore sets `4.Next = 5`, which throws away the entire reversed window: result `[1 4 5]`. `[1 2 3 4 5]` with `1..3` gives `[3 4 5]`; with `3..5` gives `[1 2 5]`.

**Why it's wrong:** `before.Next` is a *moving name*. Before the first line it denotes the old front; after it, the new front. A line that reads through it silently changes meaning once the first line has run. This is the same bug class as overwriting `cur.Next` before saving it in the plain reversal, one level up. The dissection in `linked-list.md` section 6 warns about it in one sentence; the counterexample shows it destroys data instead of failing.

**Attempt 2 — the off-by-one in the loop bound.** Counting from `left`, `for i := left; i < right` runs `right-left` times, one fewer node than the window holds. Verified: `[1 2 3 4 5]`, `2..4` gives `[1 3 2 4 5]` (one swap short), and the degenerate `3..3` gives `[1 2]`: zero nodes reversed, `prev` is `nil`, and `before.Next = prev` *truncates the list at the cut point*. `[5]`, `1..1` gives `[]`.

**Why it's wrong:** the window has `right - left + 1` nodes and `i` runs over *positions*, so the inclusive bound `i <= right` is required. The `left == right` case is the one that proves it: a no-op reversal must still run the loop once.

**What survives:** a dummy before the window, an inclusive loop bound, and the two fix-ups in dependency order (read through the old front before overwriting the name that points at it). Alternatively, capture the old front in a local first so the order stops mattering.

```go
func reverseBetween(head *ListNode, left, right int) *ListNode {
	dummy := &ListNode{Next: head}
	before := dummy
	for i := 1; i < left; i++ {
		before = before.Next
	}
	oldFront := before.Next // named once, before anything moves
	var prev *ListNode
	cur := oldFront
	for i := left; i <= right; i++ {
		next := cur.Next
		cur.Next = prev
		prev = cur
		cur = next
	}
	oldFront.Next = cur // window's last node -> node after the window
	before.Next = prev  // node before the window -> new front
	return dummy.Next
}
```

**Free forks (tested, both correct):**

- **Head-insertion** instead of pointer-flip: keep `cur` fixed on the old front and repeatedly move `cur.Next` to just after `before`. Verified identical output on `2..4`, `1..3`, `3..3`, `3..5`, and `[5]` `1..1`. Neither form is "the" answer; pick the one whose invariant you can state.
- **No dummy with a `left == 1` special case** works too (verified), it just costs a branch. The dummy is a simplification, not a necessity.

**Reusable moves:** new P60 (read-before-overwrite across a renamed pointer); P35's spirit for the loop bound (derive inclusivity from the degenerate `left == right`).

---

## Beat 3 — Reverse k-Group: What Does The Short Tail Do, And Who Advances `before`

### Reverse Nodes in k-Group ([LC 25](https://leetcode.com/problems/reverse-nodes-in-k-group/))

Reverse each block of `k` nodes; a final block shorter than `k` stays as is. Tweak used: LC 92's window reversal, repeated.

**Attempt 1 — no scout; reverse until `cur == nil` or `k` nodes.** The reversal loop already guards `cur != nil`, so a candidate thinks the short tail "just reverses fewer nodes" and the code is simpler without a pre-check. It terminates and never crashes, which makes it feel safe.

Counterexample (verified): `[1 2 3 4 5]`, `k=3`, expected `[3 2 1 4 5]`. The no-scout version reverses the leftover `4 5` too: `[3 2 1 5 4]`. It passes `k=2` on `[1 2 3 4]` and `[1 2 3 4 5]` (the tail there happens to have length 1, where a reversal is a no-op), so the bug hides in the two most natural examples.

**Why it's wrong:** the statement is a *conditional*: reverse a block only if all `k` nodes exist. A reversal that tolerates "fewer than `k`" cannot also leave the block alone. You have to know there are `k` nodes **before** you start flipping pointers, because flipping is not undoable cheaply. That is why the working solution walks a scout `k` steps first.

**Attempt 2 — an off-by-one in the scout.** The scout starts at `before.Next` (the first node of the block) instead of `before`, so `k` steps reach node `k+1`. It then demands `k+1` nodes.

Counterexample (verified): `[1 2 3 4]`, `k=2` gives `[2 1 3 4]` (expected `[2 1 4 3]`): the final exact-fit block has no node after it, so the scout hits `nil` and refuses. `[1 2 3]`, `k=3` returns `[1 2 3]` unchanged instead of `[3 2 1]`.

**Why it's wrong:** this is the classic "`k` nodes" vs "`k` hops from the node before them" confusion. The scout must start where `before` starts, because `before` sits one node *behind* the block.

**Attempt 3 — forget to advance `before` after a block.** Everything else is right; the line `before = first` (the old front, now the block's last node) is missing, because the fix-up lines (`first.Next = cur`, `before.Next = prev`) feel like the end of the iteration.

Counterexample (verified, loop capped at 50 iterations): every input, including `k=1`, never terminates. `before` stays on the dummy, the scout keeps succeeding on the same prefix, and the same block is re-reversed forever. This fails **loudly and universally**, so it is caught by any test, but a candidate who "knows the loop is right" can spend minutes hunting it.

**What survives:** scout first (from `before`), reverse exactly `k`, repair both ends, then move `before` onto the old front.

```go
func reverseKGroup(head *ListNode, k int) *ListNode {
	dummy := &ListNode{Next: head}
	before := dummy
	for {
		check := before // starts at before, not before.Next
		for i := 0; i < k; i++ {
			check = check.Next
			if check == nil {
				return dummy.Next // fewer than k nodes remain: leave them alone
			}
		}
		var prev *ListNode
		cur := before.Next
		for i := 0; i < k; i++ {
			next := cur.Next
			cur.Next = prev
			prev = cur
			cur = next
		}
		first := before.Next // the old front is now this block's last node
		first.Next = cur
		before.Next = prev
		before = first // the next block's "node before" is this block's old front
	}
}
```

Verified: `[1 2 3 4 5]` with `k=3` gives `[3 2 1 4 5]`; `[1 2 3 4]` with `k=2` gives `[2 1 4 3]`; `[1 2 3]` with `k=3` gives `[3 2 1]`; `k=1` is the identity.

**Reusable moves:** tag P25 (a loop that terminates is not a loop that completed its job, here: a short tail that "reverses fine" is still wrong) and P60 below (the pointer that carries the cursor forward is a required step, not cleanup).

---

## Beat 4 — Remove Nth From End: Where The Gap Pointer Stops

### Remove Nth Node From End of List ([LC 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end in one pass. Tweak used: two pointers at the same speed, `fast` starting `n` ahead.

**Attempt 1 — no dummy: both pointers start at `head`.** The gap idea is the interesting part, and the dummy feels like a footnote.

Counterexamples (verified): `[1]`, `n=1` panics; `[1 2]`, `n=2` panics; `[1 2 3]`, `n=3` panics. Removing the head means `slow` must stop *before* the head, and there is no such node. `[1 2]`, `n=1` happens to work, which is why a single hand-trace feels fine.

**Attempt 2 — dummy, but stop the loop on `fast != nil` (not `fast.Next != nil`).** The "run `fast` to the end" phrasing feels like the natural stopping rule.

Counterexample (verified): `[1 2 3 4 5]`, `n=2`, expected `[1 2 3 5]`; this version gives `[1 2 3 4]` (it deleted `5`, the last node, not the 2nd-from-end). `[1 2]`, `n=2` gives `[1]`, and `[1]`, `n=1` panics. 

**Why it's wrong:** the gap between `slow` and `fast` is the invariant. With `fast` ending *on* the last node, `slow` sits one before the target; ending `fast` *past* the last node (`nil`) walks both pointers one extra step and `slow` lands on the target itself, which then gets skipped past. The loop condition and the gap are one decision, not two. (A binary-search-style version of this coupling is P34.)

**What survives:** dummy, `fast` advanced exactly `n`, loop while `fast.Next != nil`.

```go
func removeNthFromEnd(head *ListNode, n int) *ListNode {
	dummy := &ListNode{Next: head}
	slow, fast := dummy, dummy
	for i := 0; i < n; i++ {
		fast = fast.Next
	}
	for fast.Next != nil { // stop ON the last node: slow is then n behind it, one before the target
		slow = slow.Next
		fast = fast.Next
	}
	slow.Next = slow.Next.Next
	return dummy.Next
}
```

**Free fork (tested):** no dummy plus an explicit head special case works (verified on all five inputs):

```go
slow, fast := head, head
for i := 0; i < n; i++ { fast = fast.Next }
if fast == nil { return head.Next } // n == length: the head itself goes
```

`fast == nil` after exactly `n` advances means the target is the head. It is correct; it costs a branch the dummy absorbs.

**Reusable moves:** P30 (sentinel for the outermost operation), P34 (loop condition and shrink rule are one invariant).

---

## Beat 5 — Reorder List And Palindrome: Cut The Link, Pair The Middle

### Reorder List ([LC 143](https://leetcode.com/problems/reorder-list/)) and Palindrome Linked List ([LC 234](https://leetcode.com/problems/palindrome-linked-list/))

Both are "find middle, reverse second half, then do something with both halves". The only decisions are the middle-finder's loop condition, where the cut goes, and what the second half starts at.

**Attempt 1 (Reorder) — skip `slow.Next = nil`.** The second half is reversed (so the old last node is now the head of the second half and the old `slow.Next` becomes its tail), and the weave loop is driven by `second != nil`, so it seems the first half's length does not matter.

Counterexample (verified): `[1 2 3 4 5]` produces `[1 5 2 4 3 ...CYCLE]`. The first half was never cut, so `3.Next` still points at `4`, and `4.Next` points at `3` after the weave: a two-node cycle at the end. It appears on every length >= 2 (`[1 2]` also cycles). Only `[1]` survives.

**Why it's wrong:** reversing a suffix leaves the *predecessor's* link pointing into it. You cut a list by overwriting the link at the cut point, not by reversing what comes after. This is the same mistake as returning `head` after the head changed: the structure looks right from the front and is wrong at the seam.

**Attempt 2 (Reorder) — relink before saving the next pointers.** Weave with `first.Next = second` then `second.Next = first.Next`. The second line reads the *new* `first.Next`, which is `second` itself.

Counterexample (verified): `[1 2 3 4 5]` gives `[1 5 ...CYCLE]` (`5.Next = 5`). The correct weave saves both `Next` pointers into locals first, as `linked-list.md` section 1 warns.

**Attempt 3 (Palindrome) — mix the two middle-finders.** Reorder uses `fast.Next != nil && fast.Next.Next != nil` (first middle) and then reverses `slow.Next`. Palindrome uses `fast != nil && fast.Next != nil` (second middle, for even lengths) and reverses `slow`. A candidate who learned one from the other combines the first-middle loop with `reverse(slow)`.

Counterexample (verified): `[1 2 2 1]` panics. With the first-middle loop, `slow` stops at index 1; reversing from there makes index 1's `Next` nil, and the compare loop walks `p` off the end of the first half before `q` finishes. Odd-length `[1 2 3 2 1]` passes, so only even-length palindromes expose it.

**Why it's wrong:** the middle-finder's loop condition determines *which* node `slow` lands on for even lengths, and the reverse-start must be paired with that choice. They are one decision. Verified pairings:

| middle loop | reverse from | `[1 2 2 1]` | `[1 2 3 2 1]` |
|---|---|---|---|
| `fast != nil && fast.Next != nil` | `slow` | true | true |
| `fast.Next != nil && fast.Next.Next != nil` | `slow.Next` | true | true |
| `fast.Next != nil && fast.Next.Next != nil` | `slow` | **PANIC** | true |

**What survives (Reorder):** first-middle loop, `reverse(slow.Next)`, cut `slow.Next = nil`, weave with both `Next` pointers saved first.

**Free fork (tested):** Reorder List with the *palindrome* middle-finder (second middle) plus `reverse(slow.Next)` and the cut gives the same correct output on `[1 2 3 4 5]`, `[1 2 3 4]`, `[1 2 3 4 5 6]`, `[1 2]`, `[1]`. The halves differ in length by one, and the weave's `second != nil` driver absorbs it; the leftover middle just keeps its original `Next`. So for Reorder the choice of middle is free *as long as the cut follows it*.

**Reusable moves:** new P61 below (a seam you create must be explicitly cut or restored), P60 (read both `Next` pointers before the first write).

---

## Beat 6 — Copy List With Random Pointer: What Identifies A Node

### Copy List with Random Pointer ([LC 138](https://leetcode.com/problems/copy-list-with-random-pointer/))

Deep-copy a list where each node has `Next` and an arbitrary `Random`. Input used below: values `[7 13 11 10 1]`, random indexes `[nil 0 4 2 0]`.

**Attempt 1 — copy `Next` in one walk and reuse the original's `Random` pointer.** Walking once and building a new chain is easy; `Random` looks like "just carry it over".

Counterexample (verified): the copy's `Random` fields point at the **original** nodes (`[7,nil][13,?][11,?][10,?][1,?]`, where `?` means "points outside the copy"). It prints as the right shape if you only look at values, and it is not a deep copy: mutating the original's node changes what the copy's `Random` sees.

**Why it's wrong:** a deep copy needs a *copy* of the node `Random` points at. And you cannot find that node mid-walk, because `Random` may point forward to a node whose copy does not exist yet. This is why the original solution separates creating nodes from linking them.

**Attempt 2 — key the old-to-new map by value.** `map[int]*Node` is shorter to write and works on the textbook input.

Counterexample (verified): values `[1 1 1]` with randoms `[2 0 0]` give a copy that is a one-node cycle (`[1,0] ...CYCLE`). Three distinct nodes collapse into one map entry, so every `Next` and `Random` lands on that single node.

**Why it's wrong:** identity is the node, not its payload. Values repeat; addresses do not. The map must be keyed by the pointer, with `nil` seeded so a nil `Random` needs no branch.

**Attempt 3 (interleave variant) — unzip only the copy list.** The O(1)-space approach weaves copies between originals. A candidate "extracts" the copies and stops, since the copies are what the function returns.

Counterexample (verified): the returned copy is correct (`[7,nil][13,0][11,4][10,2][1,0]`), but the original now reads `[7,nil][7,nil][13,1][11,5][10,3][1,1]`: copies are still woven into it and its `Random` indexes have shifted. LeetCode explicitly requires the input list to be unchanged; this version silently corrupts the caller's data.

**Attempt 4 — drop the `Random != nil` guard in the second pass.** `cur.Next.Random = cur.Random.Next` is the single line that does the work, and a nil `Random` is not the first example anyone traces. Verified: on the input above (node 0's `Random` is `nil`) this panics.

**What survives (map form):**

```go
func copyRandomList(head *Node) *Node {
	copies := map[*Node]*Node{nil: nil} // keyed by address; nil -> nil removes a branch
	for cur := head; cur != nil; cur = cur.Next {
		copies[cur] = &Node{Val: cur.Val} // pass 1: every copy exists before anything links to one
	}
	for cur := head; cur != nil; cur = cur.Next {
		copies[cur].Next = copies[cur.Next]
		copies[cur].Random = copies[cur.Random]
	}
	return copies[head]
}
```

Verified: the shape matches the input exactly, including the duplicate-value case `[1 1 1]` with randoms `[2 0 0]`. The interleave variant with the full unzip (restore `cur.Next = cp.Next` for originals too) returns the same copy *and* leaves the original reading `[7,nil][13,0][11,4][10,2][1,0]`.

**Reusable moves:** P27 (a stand-in, here the value, for the real identity, here the node), P30 (the `nil: nil` sentinel), and P61 below (restore what you borrowed).

---

## Beat 7 — Add Two Numbers: When Is The Loop Finished

### Add Two Numbers ([LC 2](https://leetcode.com/problems/add-two-numbers/))

Digits stored least-significant first; return the sum as a list. Tweak used: LC 21's `dummy` + `tail` build, with an arithmetic carry.

**Attempt 1 — the merge loop's condition, `for a != nil && b != nil`, then attach the remainder.** LC 21's exit rule is "when one list runs out, attach the rest of the other". It carries over almost verbatim, with a trailing `if carry != 0` for the last digit.

Counterexample (verified, version that appends only the final carry): `[9 9] + [1]` should be `[0 0 1]`; this version gives `[0 1]`. The loop stops after one digit because `b` ran out, and the leftover `9` is never processed. `[9 9 9 9] + [9 9]` gives `[8 9 1]` instead of `[8 9 0 0 1]`. (Attaching the leftover digits unchanged instead is wrong too: the incoming carry has to be added into them, and it can ripple through every remaining `9`.)

**Why it's wrong:** unlike a merge, the remainder of the longer list is not independent of the shorter one. A carry can ripple through an arbitrary number of remaining digits, so "attach the rest" is only valid when `carry == 0`.

**Attempt 2 — `a != nil || b != nil` handles unequal lengths, but ignores a final carry.**

Counterexample (verified): `[5] + [5]` should be `[0 1]`; this gives `[0]`. `[9 9] + [1]` gives `[0 0]`. The loop condition reads "are there more digits to add", and the last carry is a digit that does not belong to either list.

**Why it's wrong:** P25. The loop's natural exit ("both lists exhausted") is not the same event as "no more output". The carry is a third source of digits, and the condition has to name all three.

**What survives:** `a != nil || b != nil || carry != 0`.

```go
func addTwoNumbers(a, b *ListNode) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	carry := 0
	for a != nil || b != nil || carry != 0 { // carry is a third source of digits
		sum := carry
		if a != nil {
			sum += a.Val
			a = a.Next
		}
		if b != nil {
			sum += b.Val
			b = b.Next
		}
		tail.Next = &ListNode{Val: sum % 10}
		tail = tail.Next
		carry = sum / 10
	}
	return dummy.Next
}
```

Verified: `[2 4 3] + [5 6 4]` gives `[7 0 8]`; `[9 9] + [1]` gives `[0 0 1]`; `[5] + [5]` gives `[0 1]`; `[0] + [0]` gives `[0]` (no spurious extra digit); `[9 9 9 9] + [9 9]` gives `[8 9 0 0 1]`.

**Free fork (tested):** starting each iteration from `sum := 0` and adding `carry` *after* the digit reads (instead of `sum := carry` first) gives identical output on every input above. It is arithmetic reordering, not a different algorithm.

**Reusable moves:** P25 (loop termination is not completion), P5 (do not import LC 21's boundary rule).

---

## Beat 8 — Rotate List: `k % n` And Its Zero Case

### Rotate List ([LC 61](https://leetcode.com/problems/rotate-list/))

Rotate right by `k`. Tweak used: close the list into a ring, cut after node `n - k`.

**Attempt 1 — skip `k %= n`.** The constraints say `k` is nonnegative and the test list is long; the offset `n-k-1` "just works".

Counterexamples (verified): `[1 2 3]`, `k=4`: expected `[3 1 2]`, got `[2 3 1]` (the `n-k-1` loop count is negative, so `newTail` stays at `head`, which cuts after the *first* node regardless of `k`). `[1 2]`, `k=0` gives `[]`; `[1]`, `k=99` gives `[]`.

**Why it's wrong:** `k` can exceed `n`, and rotating by `n` is the identity, so `k` is meaningful only modulo `n`. Without it, `n-k-1` is negative, the loop silently doesn't run, and the cut lands in the wrong place or empties the list.

**Attempt 2 — apply `k %= n` but skip the `k == 0` early return.** Now `k=4, n=3` is handled (verified `[3 1 2]`), which feels like the modulo is the whole fix.

Counterexample (verified): `[1 2 3]`, `k=3` gives `[]`. After the modulo `k=0`, the loop walks `n-1` steps to the tail, `newHead = tail.Next = nil`, and the function returns `nil`: the entire list vanished. `[1 2]`, `k=0` and `[1]`, `k=99` fail the same way.

**Why it's wrong:** P28. `k % n == 0` is the rule's stated degenerate case, and the "close the ring, cut after `n-k`" mechanism has no valid cut position for it (the cut would be after the tail). The identity rotation needs its own branch.

**Attempt 3 — close the ring but never cut it.** Verified: `[1 2 3 4 5]`, `k=2` yields `[4 5 1 2 3 ...CYCLE]`. The tail still points at the head and the new tail still points at the new head. Setting `newTail.Next = nil` is the cut; `tail.Next = head` alone only builds the ring.

**What survives:**

```go
func rotateRight(head *ListNode, k int) *ListNode {
	if head == nil {
		return nil
	}
	n, tail := 1, head
	for tail.Next != nil { // counting also finds the tail
		tail = tail.Next
		n++
	}
	k %= n
	if k == 0 {
		return head // identity: there is no valid cut
	}
	newTail := head
	for i := 0; i < n-k-1; i++ {
		newTail = newTail.Next
	}
	newHead := newTail.Next
	newTail.Next = nil // cut the ring
	tail.Next = head   // close the ring
	return newHead
}
```

Verified on all five inputs: `[1 2 3 4 5]`/2 gives `[4 5 1 2 3]`; `[1 2 3]`/4 gives `[3 1 2]`; `[1 2 3]`/3 gives `[1 2 3]`; `[1 2]`/0 gives `[1 2]`; `[1]`/99 gives `[1]`.

**Reusable moves:** P28 (a rule needs a branch for its own degenerate case), P61 (a ring is a temporary seam that must be cut).

---

## Beat 9 — What The Eight Beats Have In Common

Each decision above reduces to one of five questions to ask before committing to code on **any** pointer-surgery problem. Say them out loud:

```text
1. Who owns the first node? If the head can be removed, replaced, or rotated, a dummy
   owns it, and the function returns dummy.Next. The tell is any problem where the
   answer's first node can differ from the input's first node, or where you "look at
   prev.Next" in a loop that never inspects the head itself.

2. Read before overwrite, by name. Every pointer assignment destroys a link another line
   may still need. Before writing a.Next = x, ask which later line reads a.Next, and
   whether a name it reads through (before.Next, first.Next) will mean something else by
   then. Save the old value into a local first, and the ordering problem disappears.

3. A cursor advances only onto a node whose status is already proven, and a loop's
   exit condition is not its completion condition. prev moves on the "proven unique"
   branch only (LC 82). The scout reaches k nodes before any flip (LC 25). The adder's
   loop names carry as a third source of digits (LC 2). `before = first` is a step,
   not cleanup (LC 25).

4. Every seam you create must be cut or restored. Reversing a suffix leaves the
   predecessor's link pointing into it (LC 143); closing a ring needs a cut (LC 61);
   weaving copies into the original needs an unzip that restores it (LC 138). Ask:
   walk from the returned head, then from the original head. Does either revisit a node
   or contain a node it should not?

5. Identity is the node, not its value. Maps for old-to-new copies are keyed by pointer
   (LC 138). And the degenerate input (k % n == 0, left == right, a single node, an
   all-duplicates list) has to be pushed through the mechanism by hand, because the
   mechanism's normal path rarely handles it by accident.
```

Free forks worth remembering, because they are the first things a reviewer will challenge:

| Problem | Free choice (verified both ways) | Load-bearing choice |
|---|---|---|
| LC 92 | pointer-flip vs head-insertion; dummy vs `left == 1` branch | inclusive loop bound; fix-up order (or a saved `oldFront`) |
| LC 19 | dummy vs `fast == nil` head special case | `fast.Next != nil` as the loop condition once the gap is `n` |
| LC 143 | first middle vs second middle | the cut `slow.Next = nil`; saving both `Next`s before relinking |
| LC 234 | either middle | the middle loop and the reverse start must be a matched pair |
| LC 2 | `sum := carry` first vs adding `carry` last | `carry != 0` in the loop condition |
| LC 138 | map vs interleave | pointer-keyed identity; the interleave must be undone |

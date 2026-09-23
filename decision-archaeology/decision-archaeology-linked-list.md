# Decision Archaeology: Linked Lists

Companion to `linked-list.md`. That note builds every problem bottom-up from a small set of pointer moves — a dummy head, a saved `next`, a fast/slow gap, a map from original to copy — introduced one variation at a time. This note plays the candidate arriving there: the version that looks like a defensible reuse of the move just learned, the verified input that breaks it, and what's left once the wrong turns are ruled out. Linked-list bugs have a flavor the array-based tutorials don't: because a node is only reachable through the pointer that names it, most wrong turns here don't just compute the wrong number — they silently sever part of the structure, and the return value looks like a normal, shorter list with nothing to flag what fell off. Same method as `decision-archaeology.md` and the other companion notes; same shared catalog in `pitfall-patterns.md`. `Linked List Cycle II` and the fast/slow reset it turns on are already dissected in `decision-archaeology-two-pointers.md`, Beat 4, and aren't repeated here. `Merge k Sorted Lists`' heap (identity-erasure, nil-guard, tie-break) is already dissected in `decision-archaeology-priority-queue.md`, Beat 4; this note covers the same problem's simpler complexity trap instead, not the heap implementation.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which move from `linked-list.md` it's built from.
2. Play the candidate: write the version that looks like a natural reuse of that move, and say why it's tempting.
3. Break it with a concrete, verified counterexample — the input, what actually happens to the pointers, and the resulting (wrong) list or crash, checked by running the code.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation for a different kind of mistake: not "wrong idea," but "right idea, wrong pointer detail."
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Dummy Heads And Lookahead: When The Target Can Be The Head Itself

### Remove Duplicates from Sorted List II ([LeetCode 82](https://leetcode.com/problems/remove-duplicates-from-sorted-list-ii/))

The list is sorted. Remove every node whose value appears more than once, so only strictly-unique values survive.

**Attempt 1 — reuse LC83's dedup check verbatim.** `linked-list.md` builds this problem as a direct "what we tweak" from Remove Duplicates from Sorted List (LC83), which keeps the *first* copy of each value with a simple `cur.Next.Val == cur.Val` skip. The two problems read almost identically and sit one section apart in the same tutorial, so pasting LC83's loop in unmodified looks like it should already work — LC82 just sounds like "the same dedup, but more thorough."

Counterexample (verified): `[1,1,2]`. LC83's algorithm walks `cur` from the first `1`; `cur.Next.Val (1) == cur.Val (1)`, so it splices past the second `1`, leaving `cur` still on the first `1`, now pointing at `2`. The loop advances, sees `1 != 2`, and stops. Result: `[1,2]`. LC82 defines duplicated values as gone entirely, so the correct output is `[2]`; the first copy of `1` was never supposed to survive just because it happened to be first. **Why it's wrong:** LC83's invariant is "keep exactly one copy of each run." LC82's invariant is "keep a value only if its run has length one." Those are different predicates that happen to produce the same code on a list with no leading duplicate — which is exactly what makes reusing the code look safe until you test the case where the *first* node is itself part of a duplicate run.

**Attempt 2 — detect a duplicate run, but only skip the first two nodes of it.** Having learned that a run needs to vanish completely rather than shrink to one, the next natural fix is a lookahead check (`prev.Next.Val == prev.Next.Next.Val`) that splices out the pair it just found — treating "duplicate" as a strictly two-node event, the smallest case the check can see directly.

Counterexample (verified): `[1,1,1,2]`. The check fires on the first two `1`s and splices `prev.Next` to the third `1` — call it `n3` — skipping exactly two nodes. `n3` still holds value `1`, but the check only compared the first pair; nothing re-examines `n3` against the value it still shares with the nodes just removed. The loop advances past `n3` as if it were now a lone, legitimate survivor, and only then reaches `2`. Result: `[1,2]`. Correct: `[2]`, since every copy of `1` (three of them) must go. **Why it fails:** a duplicate run isn't bounded at two; the loop variable (one splice per detected pair) is monotonic, but the size of the run it needs to consume is not. This is the same shape as a sliding window's repair step: a single conditional correction assumes the violation is exactly one unit large, when the input can make it arbitrarily larger.

**What works: capture the value once, then walk past every node still equal to it — a `while`, not an `if`.**

```go
func deleteDuplicates(head *ListNode) *ListNode {
	dummy := &ListNode{Next: head}
	prev := dummy
	for prev.Next != nil {
		cur := prev.Next
		if cur.Next != nil && cur.Next.Val == cur.Val {
			v := cur.Val
			for cur != nil && cur.Val == v {
				cur = cur.Next
			}
			prev.Next = cur
		} else {
			prev = cur
		}
	}
	return dummy.Next
}
```

Verified against `[1,1,1,2]` → `[2]` and the tutorial's own example `[1,2,3,3,4,4,5]` → `[1,2,5]`.

**Why the dummy is load-bearing, not boilerplate:** LC83 never needs one, because the first copy of any value always survives, so the head never changes. LC82 can delete the head outright — `[1,1,2]` needs its very first node gone — and a node can't unlink itself; only its predecessor can. Without a predecessor for the real head, deleting it needs a special case; the dummy makes "the node before the real head" exist unconditionally, the same role `math.MinInt` plays as a running frontier's sentinel in `decision-archaeology.md`'s Non-overlapping Intervals, just applied to a structural predecessor instead of a numeric bound.

**Remaining implementation details:**

- **The outer loop must re-examine `prev.Next` after every splice**, not just advance past the whole run once — the working code's `for prev.Next != nil` re-enters the `if` on whatever node the splice landed on, so a second, unrelated duplicate run immediately after the first (`[1,1,2,2,3]`) is caught on the very next iteration rather than needing a separate pass.
- **A run at the very end of the list is safe.** `cur` walking off the end (`cur == nil`) is exactly the loop's own termination condition for the inner `while`, and `prev.Next = cur` correctly sets the tail to `nil`; no extra check is needed for "the duplicate run happens to be the suffix."

**Patterns surfaced:** P5 (Attempt 1 is a boundary/invariant copied wholesale from LC83, a problem close enough to trigger template recall, without re-deriving that "keep first" and "keep only if unique" are different rules that only coincide when there's no leading duplicate), P19 (Attempt 2's single-splice repair for a violation whose size isn't bounded at the case the check directly tests), P30 (the dummy exists because the head itself is a legitimate deletion target, the same "the thing being fixed can be the very first item" role a sentinel plays elsewhere in this catalog).

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end of the list, in one pass.

**Attempt 1 — reuse Middle of the List's fast/slow shape, but skip the dummy since "we're just removing a node."** `linked-list.md` builds this directly from the Middle of the List pattern: advance `fast` first, then walk both pointers together. Middle of the List never needed a dummy (it only ever reads a node, never unlinks one), so a candidate translating that shape over naturally carries the same head-first setup: `slow, fast := head, head`.

Counterexample (verified): `[1,2,3], n=3` — removing the 3rd-from-the-end node is removing the head itself. `fast` advances `n=3` times from `head`: `1 → 2 → 3 → nil`. The next loop, `for fast.Next != nil`, immediately tries to read `.Next` on a `nil` `fast`. Verified: this panics with `runtime error: invalid memory address or nil pointer dereference`. **Why it fails:** exactly like Middle of the List's own warning about checking `fast != nil` before `fast.Next`, but sharper here — this isn't a guard the loop condition can add defensively, because the *reason* `fast` goes fully off the end is that the node to remove has no predecessor to unlink it through. The dummy isn't there to prevent a crash in general; it's there because "remove the head" needs a predecessor that a headless list doesn't have.

**Attempt 2 — with the dummy in place, advance `fast` `n-1` times instead of `n`.** Once the dummy is in place, the exact size of the gap between `slow` and `fast` is easy to get subtly wrong; "leave a gap of `n`" and "advance the scout `n` steps" sound identical but are two different quantities to a candidate reasoning informally about how far ahead `fast` should start.

Counterexample (verified): `[1,2,3,4,5], n=2` — the 2nd-from-the-end node is `4`; the correct output is `[1,2,3,5]`. Advancing `fast` only `n-1 = 1` step from the dummy narrows the gap by one, so when the paired walk stops (`fast.Next == nil`), `slow` has landed one node later than it should — on `4` instead of `3`. `slow.Next = slow.Next.Next` then removes `5`, the actual last node, instead of `4`. Result: `[1,2,3,4]`. This is not a crash; it's a plausible-looking list, one element shorter than the input, with the wrong element missing. **Why it fails:** the gap between `slow` and `fast` *is* the value `n`; it isn't a detail to approximate. With the dummy occupying the "zeroth" position, `n` steps from the dummy is what makes `slow` land exactly on the predecessor of the target when the paired walk ends — one step less, and the whole walk is silently retargeted by one position from the end, not merely delayed.

**What works: dummy in place, advance `fast` exactly `n` times, then walk both to the end.**

```go
func removeNthFromEnd(head *ListNode, n int) *ListNode {
	dummy := &ListNode{Next: head}
	slow, fast := dummy, dummy
	for i := 0; i < n; i++ {
		fast = fast.Next
	}
	for fast.Next != nil {
		slow = slow.Next
		fast = fast.Next
	}
	slow.Next = slow.Next.Next
	return dummy.Next
}
```

Verified: `[1,2,3,4,5], n=2` → `[1,2,3,5]`; `[1,2,3], n=3` (remove the head) → `[2,3]`, no crash, no special case, because starting both pointers at the dummy makes "the node to remove is the head" fall out of the same arithmetic as every other position.

**Remaining implementation details:**

- **No length check is needed before starting.** LeetCode 19 guarantees `n` is valid for the given list, so `fast.Next` is never read past the point where it could be `nil` mid-advance; this is a domain guarantee the code relies on and doesn't verify, worth stating rather than assuming it generalizes to a variant with an unchecked `n`.
- **A one-node list with `n=1`** is the sharpest instance of "remove the head": `dummy → 1`. `fast` advances once to node `1`; the second loop never runs (`fast.Next` is already `nil`); `slow` is still the dummy; `slow.Next = slow.Next.Next = nil`. Returns `dummy.Next = nil`, the correct empty list, with the same code path as every other case.

**Patterns surfaced:** P30 (the dummy is required because the removal target can be the head, and without it the fast pointer running fully off the list has no predecessor to unlink through — the same shape as the previous problem, now producing a crash instead of a silent wrong list because the head-removal case here forces `fast` all the way to `nil`), P58 (the fast/slow gap is exactly the value `n`; advancing one step short doesn't degrade gracefully, it silently removes the node one position off from the intended target).

---

## Beat 2 — Reversal: Pointer Order And Window Boundaries

### Reverse Linked List ([LeetCode 206](https://leetcode.com/problems/reverse-linked-list/))

Reverse the list in place and return the new head.

**Attempt 1 — turn the arrow, then move on, without saving the rest first.** The mental model for reversal is "at each node, point its `Next` back at the node you just left." Written straight from that sentence, the natural first draft reassigns `cur.Next` as soon as `prev` is known, then advances — the saved-`next` variable feels like an extra step the mental model didn't ask for.

```go
func reverseListBroken(head *ListNode) *ListNode {
	var prev *ListNode
	cur := head
	for cur != nil {
		cur.Next = prev // turn the arrow immediately
		prev = cur
		cur = cur.Next // BUG: this field was just overwritten
	}
	return prev
}
```

Counterexample (verified): `[1,2,3]`. First iteration: `cur.Next = prev` sets node `1`'s `Next` to `nil` (the initial `prev`), *before* anything captured where node `1` used to point. `cur = cur.Next` then reads that same field — the one just set to `nil` — so `cur` becomes `nil` immediately. The loop exits after one iteration. Result: `prev` is node `1`, whose `Next` is `nil` — a single-node list, `[1]`. Nodes `2` and `3` are not merely unreversed; nothing in the program still references them, and they are silently gone from the output with no error. **Why it fails:** `cur.Next` was the *only* path to the rest of the list. Overwriting it before reading what it held doesn't reorder two independent steps — it destroys information the very next line depends on. This isn't a boundary miscalculation; it's writing over the one variable that still names "the rest of the input" before anything else has captured it.

**What works: save `next` before touching the field that holds it.**

```go
func reverseList(head *ListNode) *ListNode {
	var prev *ListNode
	cur := head
	for cur != nil {
		next := cur.Next // save the rest, before it's overwritten
		cur.Next = prev  // now safe to turn the arrow
		prev = cur
		cur = next
	}
	return prev
}
```

Verified: `[1,2,3]` → `[3,2,1]`.

**Remaining implementation details:**

- **Return `prev`, not `cur` or `head`.** After the loop, `cur` is `nil` (the loop's own exit condition) and `head` now refers to the *old* first node, which has become the new *last* node — both are the tutorial's own explicitly called-out traps, restated here because they're the same "which variable actually holds the answer once the loop's job is done" question this problem asks twice: once for the link (`next` vs. `cur.Next`), once for the return value.
- **Single-node and empty lists both fall out of the same loop**, with no special case: `head == nil` never enters the loop, returns `nil` = `prev`'s initial value; a one-node list runs the loop once and returns that node with `Next = nil`, which is already correct since a length-1 list is its own reverse.

**Patterns surfaced:** P57 (overwriting `cur.Next` before capturing the value it held severs the only remaining reference to the rest of the list — silent, not a crash, because every read afterward is still a valid pointer, just the wrong one).

### Reverse Linked List II ([LeetCode 92](https://leetcode.com/problems/reverse-linked-list-ii/))

Reverse only positions `left` to `right` (1-indexed) and reconnect the window to the rest of the list.

The window-reversal loop itself is identical to LC206's, applied to a slice of the list instead of the whole thing; the new difficulty is entirely in the two fix-up links at the window's boundary, which is exactly where the next two wrong turns live.

**Attempt 1 — reverse the window, reconnect the near end, forget the far end.** Having tracked `before` (the node just outside the window) through the earlier tweak from full reversal, a candidate can reasonably feel done the moment `before.Next` points at the window's new front — that's the visible, "does the output start right" check, and it's easy to stop there.

```go
// after the reversal loop: prev = new front, cur = first node after the window
before.Next = prev
// missing: before.Next.Next = cur
```

Counterexample (verified): `[1,2,3,4,5], left=2, right=4`. After the reversal loop, `prev` is `4` (new window front) and `cur` is `5` (first node after the window). Setting only `before.Next = prev` reconnects the near end correctly, but the old window front — node `2` — still holds whatever the reversal loop last wrote to its `Next` field, which is `nil` (the initial value of `prev` before the loop started, per LC206's own mechanics). Node `2`'s link to node `5` was never restored. Result: `[1,4,3,2]` — node `5` is completely missing from the output, not merely misplaced. **Why it fails:** the reversal loop, run verbatim from LC206, has no notion of "outside the window"; it correctly reverses the four internal links of the window but has no way to know it also owes a link to whatever comes *after* it. That reconnection is new work this problem adds, not something the borrowed loop already provides.

**Attempt 2 — reconnect both ends, but in the wrong order.** Having learned both links are needed, the two lines can be written in either order without anything about the syntax hinting that order matters:

```go
before.Next = prev     // fix the near end first
before.Next.Next = cur // then the far end
```

Counterexample (verified): same input, `[1,2,3,4,5], left=2, right=4`. `before.Next = prev` runs first, so `before.Next` now refers to node `4` (the new front) — not node `2` (the old front) anymore. The second line, `before.Next.Next = cur`, therefore reads *through node 4*, setting `4.Next = 5` directly, overwriting the link `4 → 3` that the reversal loop had just built. Result: `[1,4,5]` — nodes `3` and `2` are both silently orphaned; only the near and far ends of the window survive. **Why it fails:** the far-end fix-up needs to read the window's *old* front (node `2`) through `before.Next`, and that's only possible while `before.Next` still holds its pre-fix-up value. The moment the near-end line runs first, it overwrites the one field the far-end line needed to read from.

**What works: fix the far end first, while `before.Next` still names the old front — then overwrite the near end.**

```go
func reverseBetween(head *ListNode, left, right int) *ListNode {
	dummy := &ListNode{Next: head}
	before := dummy
	for i := 1; i < left; i++ {
		before = before.Next
	}
	var prev *ListNode
	cur := before.Next
	for i := left; i <= right; i++ {
		next := cur.Next
		cur.Next = prev
		prev = cur
		cur = next
	}
	before.Next.Next = cur // old front -> node after the window (reads before.Next while it's still old)
	before.Next = prev     // node before -> new front
	return dummy.Next
}
```

Verified: `[1,2,3,4,5], left=2, right=4` → `[1,4,3,2,5]`.

**Remaining implementation details:**

- **`left = 1` reverses starting at the head**, and the dummy absorbs it without a special case: `before` stays at the dummy itself (the `for i := 1; i < left` loop never runs), so `before.Next = prev` rewrites `dummy.Next`, which is exactly how a new head gets returned.
- **`left == right`** reverses a single node: the window loop runs exactly once, `prev` becomes that node and `cur` becomes the node after it, and both fix-up lines correctly leave the list unchanged in shape, just re-confirmed rather than mutated.

**Patterns surfaced:** P57 (both wrong turns are instances of the same shape as Reverse Linked List's: a link gets read, or fails to get read, at the wrong moment relative to when a nearby link is overwritten — Attempt 1 never captures the far-end connection at all, Attempt 2 captures it one line too late, after the value it needed to read through has already been replaced).

### Reverse Nodes in k-Group ([LeetCode 25](https://leetcode.com/problems/reverse-nodes-in-k-group/))

Reverse every block of `k` consecutive nodes; a final block shorter than `k` is left as-is.

**Attempt 1 — repeat the window-reversal from LC92 in a loop advancing by `k`, without checking how many nodes are actually left.** This is the most direct extension of the previous problem: instead of one fixed window, reverse windows of size `k` back to back until the list runs out. The reversal loop itself (`for i := 0; i < k; i++`) looks self-limiting — it just stops early if `cur` goes `nil` — so it's easy to assume that's enough protection against a short final group.

```go
for before.Next != nil {
	var prev *ListNode
	cur := before.Next
	count := 0
	for cur != nil && count < k { // stops early on a short group — but still reverses what it saw
		next := cur.Next
		cur.Next = prev
		prev = cur
		cur = next
		count++
	}
	first := before.Next
	first.Next = cur
	before.Next = prev
	before = first
}
```

Counterexample (verified): `[1,2,3,4,5], k=3`. The first group of three (`1,2,3`) reverses correctly to `3,2,1`. The second group only has two nodes left (`4,5`), fewer than `k`; the inner loop's `cur != nil` guard stops it from reading past the end, but it has already reversed those two nodes by the time it stops — there was nothing checking *before* the reversal began that a full group of `k` was even available. Result: `[3,2,1,5,4]`. The problem states a short final group "stays as it is"; the correct output is `[3,2,1,4,5]`. **Why it fails:** "the inner loop won't crash on a short group" and "the inner loop won't reverse a short group" are different guarantees. Bounding the loop by `cur != nil` only protects against reading off the end; it does nothing to detect, in advance, that the segment about to be mutated doesn't qualify for the mutation at all. By the time the loop notices there weren't `k` nodes, the partial reversal has already happened.

**What works: scout ahead for a full `k`-node window before reversing anything.**

```go
func reverseKGroup(head *ListNode, k int) *ListNode {
	dummy := &ListNode{Next: head}
	before := dummy
	for {
		check := before
		for i := 0; i < k; i++ {
			check = check.Next
			if check == nil {
				return dummy.Next // fewer than k nodes remain; leave them as-is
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
		first := before.Next
		first.Next = cur
		before.Next = prev
		before = first
	}
}
```

Verified: `[1,2,3,4,5], k=3` → `[3,2,1,4,5]`, matching the correct expectation and differing from the unscouted version exactly in the trailing group.

**Remaining implementation details:**

- **The scout and the reversal walk different pointers over the same nodes**, deliberately: `check` only counts, `cur`/`prev`/`next` only mutate, and the scout completes (or fails and returns) before a single link in the real window is touched. This separation is what makes "validate first, mutate second" possible; interleaving the count into the mutation loop is exactly what Attempt 1 did, and it's what let the mutation start before validation finished.
- **`k=1`** is a legal input where the scout always succeeds (any single node is a "full" group of size 1) and the reversal loop runs exactly once per node, producing the list unchanged — worth checking by hand rather than assuming, since a size-1 reversal is a no-op but still passes through every line of the mutation logic.

**Patterns surfaced:** P58 (the scout-ahead check *is* the invariant that licenses the mutation; omitting it doesn't make the code less correct in some vague sense, it specifically lets a group that fails the problem's own eligibility rule get mutated anyway), P57 (in the same family as the previous two problems: a destructive walk over `Next` fields whose safety depends on something being established before the first write, not inferred from how the write loop happens to terminate).

---

## Beat 3 — Fast/Slow: Which Middle, And Which Pointer Bounds The Walk

### Middle of the Linked List ([LeetCode 876](https://leetcode.com/problems/middle-of-the-linked-list/))

Return the middle node. On an even-length list, return the *second* of the two middles.

**Attempt 1 — start `fast` one node ahead, out of habit.** `linked-list.md` shows two valid fast/slow starting conventions side by side (`fast := head` finds the second middle; `fast := head.Next` finds the first) and explicitly flags that later sections need the *first*-middle form. A candidate who has just seen or written the first-middle version — for Sort List's split, say, or simply because "give the scout a head start" is the more common phrasing of the fast/slow idea — can default to it here too, without re-checking which middle *this* specific problem's stated tie-break actually wants.

Counterexample (verified): `[1,2,3,4]`. The correct, second-middle convention (`slow, fast := head, head`) walks `slow` to node `3`. Starting `fast` one node ahead instead (`slow, fast := head, head.Next`) walks `slow` only to node `2`. LeetCode 876 states explicitly that a two-middle list should return the second one, `3`; the shifted-start version returns `2`, a real node in the list and a plausible-looking wrong answer with no signal that anything went wrong. **Why it fails:** the two conventions aren't "close enough" variations of the same idea — they compute two different, both individually meaningful, quantities (first middle vs. second middle), and only one of them is what this problem's own return-value rule asks for. Nothing about the fast/slow *mechanism* prefers one over the other; only the problem statement does.

**What works: start both pointers at `head`, and let `fast != nil && fast.Next != nil` decide the stopping point.**

```go
func middleNode(head *ListNode) *ListNode {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
	}
	return slow
}
```

Verified: `[1,2,3,4]` → node `3` (the stated second middle); an odd-length list has only one middle regardless of which convention is used, so this problem's own distinguishing test case is specifically an even-length input.

**Remaining implementation details:**

- **Check `fast != nil` before `fast.Next != nil`**, in that order — the tutorial's own warning, and worth restating here because the next problem's compare loop is a second, sharper instance of "which side of an `&&` (or which pointer bounds a loop) actually protects against reading past the end of something shorter."

**Patterns surfaced:** P5 (two valid, differently-parameterized conventions for the same fast/slow shape, and picking the wrong one for *this* problem's tie-break is a boundary choice copied from the wrong neighboring case rather than re-derived from this problem's own stated rule — the tutorial even names which sections need which convention, which is exactly the kind of restatement this pattern's tell asks for).

### Palindrome Linked List ([LeetCode 234](https://leetcode.com/problems/palindrome-linked-list/))

Determine whether the list reads the same forwards and backwards, using `O(1)` extra space.

This problem chains two already-solved pieces — find the middle, reverse from there — and adds a new failure surface where they're stitched together: the two "halves" being compared are not the same length whenever the input has an odd count, and the walk that compares them has to be bounded by the *shorter* one.

**Attempt 1 — bound the compare loop by the original-list pointer, `p`, instead of the reversed-half pointer, `q`.** Once the middle is found and the second half reversed, the natural mental model is "walk from both ends toward the middle and compare" — and since `p` starts at the very first node of the whole input, it can read as the more natural "primary" pointer to drive the loop, with `q` just along for the ride.

```go
p, q := head, second // second = reverseList(slow)
for p != nil {        // BUG: bounds the loop by the longer walk
	if p.Val != q.Val {
		return false
	}
	p, q = p.Next, q.Next
}
return true
```

Counterexample (verified): `[1,2,2,1]`. The second-middle convention (this problem's own code, matching the tutorial) puts `slow` on the third node, so the reversed second half has length 2 (`4 → 3`, using 1-indexed node positions) while `p`'s full walk from `head` has length 4. After two iterations, `q` has been advanced past its own two nodes and is now `nil`; `p` still has nodes left, since its loop condition never looked at `q` at all. The third iteration reads `q.Val` on a `nil` `q`. Verified: this panics with `runtime error: invalid memory address or nil pointer dereference`, on an input (`[1,2,2,1]`) that is, in fact, a palindrome — the correct answer was `true`, and the buggy version never gets to return anything. **Why it fails:** the loop's termination has to be bounded by whichever of the two paired pointers is guaranteed not to run out first — and by construction (the middle-finding convention used here), that's always the reversed second half, never the full-length first-half walk. Bounding by the wrong side isn't a slower or less elegant version of the same check; it reads past the end of a structure that was never going to be as long as the other one.

**What works: bound the compare loop by `q`, the reversed (shorter-or-equal) half.**

```go
func isPalindrome(head *ListNode) bool {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
	}
	second := reverseList(slow)
	for p, q := head, second; q != nil; p, q = p.Next, q.Next {
		if p.Val != q.Val {
			return false
		}
	}
	return true
}
```

Verified: `[1,2,2,1]` → `true`; `[1,2,3,2,1]` (odd length) → `true`, with the loop naturally covering only 2 of `p`'s comparisons since `q`'s reversed half has length 2 and the shared middle node's own value never needs a second, redundant comparison against itself.

**Remaining implementation details:**

- **This mutates the input.** `reverseList(slow)` reverses the back half of the *original* list in place, which the tutorial itself flags: if the caller still needs the original structure afterward, the second half has to be reversed back before returning. This is not a correctness bug in the algorithm as specified (LC234 doesn't promise to preserve the input), but it's a real, silent side effect a candidate should say out loud rather than discover later.
- **A one-node list** (`fast` starts already failing `fast.Next != nil`) leaves `slow` at the only node; `reverseList` on a single node returns that same node; the compare loop runs zero iterations (`q` starts non-`nil`... actually starts at that one node and the loop body does run once, comparing the node to itself) and returns `true`, correctly, with no special case.

**Patterns surfaced:** P58 (which pointer bounds a paired walk of unequal length is exactly the invariant the middle-finding step set up; treating "loop while the first pointer is non-nil" as interchangeable with "loop while the second pointer is non-nil" ignores that the whole point of splitting at the second middle was to guarantee one side is never longer than the other).

---

## Beat 4 — Building An Output List: What The Loop Owes After It Stops

### Merge Two Sorted Lists ([LeetCode 21](https://leetcode.com/problems/merge-two-sorted-lists/))

Merge two sorted lists into one sorted list by relinking existing nodes.

**Attempt 1 — stop as soon as either list runs out.** The natural first draft of "compare the two fronts, take the smaller, repeat" is a single loop keyed on both lists still having nodes (`for a != nil && b != nil`), because that's the condition under which "compare the two fronts" is even a well-formed operation. It's easy to treat the loop's own termination as the point where merging is finished.

```go
func mergeTwoListsBroken(a, b *ListNode) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	for a != nil && b != nil {
		if a.Val <= b.Val {
			tail.Next = a
			a = a.Next
		} else {
			tail.Next = b
			b = b.Next
		}
		tail = tail.Next
	}
	return dummy.Next // missing: attach whichever list still has nodes left
}
```

Counterexample (verified): `a = [1,2,3], b = [1]`. The loop compares `1` (from `a`) against `1` (from `b`); the tie-break (`<=`) takes `a`'s node first, advancing `a` to `2`. Next comparison, `2` vs. `1`: `b`'s node is taken, and `b` becomes `nil`. The loop condition `a != nil && b != nil` is now false (`b` is `nil`), so it stops — but `a` still has two live nodes, `2` and `3`, that were never touched. Result: `[1,1]`. Correct: `[1,1,2,3]`. **Why it fails:** the driving loop terminating doesn't mean the merge is complete; it means the two-way comparison stopped being well-defined, because one side ran out. Whatever's left of the *other* side is still sorted and still belongs at the end of the output — it just doesn't need comparing against anything anymore, since it's already known to be `>=` everything already placed.

**What works: after the loop, attach whichever list is non-empty in one step.**

```go
func mergeTwoLists(a, b *ListNode) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	for a != nil && b != nil {
		if a.Val <= b.Val {
			tail.Next = a
			a = a.Next
		} else {
			tail.Next = b
			b = b.Next
		}
		tail = tail.Next
	}
	if a != nil {
		tail.Next = a
	} else {
		tail.Next = b
	}
	return dummy.Next
}
```

Verified: `a = [1,2,3], b = [1]` → `[1,1,2,3]`.

**Remaining implementation details:**

- **The `<=` vs. `<` tie-break is a safe tie, verified.** On `a = [1], b = [1]`, taking `a`'s node first (`<=`) or `b`'s node first (`<`) both produce the same output *values*, `[1,1]` — the two nodes are equal-valued and therefore interchangeable for anything the merged list's contents are graded on. (Which physical node ends up first differs between the two versions, but LeetCode 21 only specifies the output sequence of values, not node identity.)
- **No new nodes are created.** The existing nodes from both inputs are relinked in place, so this runs in `O(1)` extra space; a version that instead read both lists into a slice, sorted, and rebuilt a fresh list would still be correct but gives up that guarantee for no benefit, since both inputs are already individually sorted.

**Patterns surfaced:** P25 (the merge loop's own termination looks like completion because nothing crashes and there's no explicit error path, but "one side ran out" and "the whole job is done" are different conditions — this is the same shape already on record for Kahn's algorithm draining a BFS queue early on a graph with a cycle, now on a linked-list merge instead of a topological sort), P7 (the equal-value tie-break, confirmed safe by direct comparison of both orderings' output).

### Add Two Numbers ([LeetCode 2](https://leetcode.com/problems/add-two-numbers/))

Two numbers are stored as lists of digits, least significant digit first. Return their sum as a list in the same format.

**Attempt 1 — reuse Merge Two Sorted Lists' loop condition, `a != nil && b != nil`.** This problem is built as a direct tweak of the merge problem in `linked-list.md` — same dummy-and-tail output shape — and the merge loop's `&&` condition is the most recently seen template for "walk two lists together." Carrying it over reads as reusing a proven shape, not as making a new decision.

Counterexample (verified): `l1 = [9,9]` (99), `l2 = [1]` (1); correct sum is 100, i.e. `[0,0,1]`. With `for a != nil && b != nil`, the loop processes only the first digit pair (`9 + 1 = 10`, writes `0`, carries `1`) and then advances both lists; `b` is now `nil` (its single node consumed), so the `&&` condition is false and the loop stops immediately — before consuming `l1`'s second `9` at all, and before ever emitting the carry. Result: `[0]`, representing `0`. **Why it fails:** unlike a merge, where running out of one list means "nothing more to compare, but nothing more owed either," addition owes a digit for every position either input still has, plus however many more the accumulated carry demands — the shorter list running out doesn't mean the arithmetic is done.

**Attempt 2 — fix the loop condition to `||`, but still stop as soon as both lists are exhausted, without checking for a leftover carry.** Widening `&&` to `||` is the direct fix for "the shorter list shouldn't stop the loop," and it's tempting to consider the fix complete once both original lists are provably drained — the carry can feel like leftover internal bookkeeping rather than a source of another real digit.

Counterexample (verified): same inputs, `99 + 1`. `for a != nil || b != nil` correctly processes both digits of `99` against the single digit of `1`: position 0 is `9+1=10` (digit `0`, carry `1`), position 1 is `9+0=9`, plus the carried `1`, `=10` (digit `0`, carry `1`) — and now both `a` and `b` are `nil`, so the loop stops, with a live carry of `1` never written anywhere. Result: `[0,0]`, representing `00 = 0`. Correct: `[0,0,1] = 100`. **Why it fails:** the carry is not bookkeeping *about* the digits already emitted; it's the value of a digit that hasn't been emitted yet. Any leftover carry once both inputs are exhausted is exactly as real a digit as one produced while a list still had nodes — `99 + 1` needs a third output node for the same reason `9 + 1` alone needs a second one.

**What works: keep `carry != 0` in the loop condition, alongside both lists.**

```go
func addTwoNumbers(a, b *ListNode) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	carry := 0
	for a != nil || b != nil || carry != 0 {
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

Verified: `l1 = [9,9], l2 = [1]` → `[0,0,1]` (100), matching both the direct hand-computation and the tutorial's own stated example.

**Remaining implementation details:**

- **Digits with no carry and no leftover length still terminate correctly**, since `carry` is `0` and both lists are `nil` at exactly the same iteration where the arithmetic naturally produces no more work — the three-way `||` doesn't need to be "turned off" for the common case, it's simply false on all three arms at once.
- **New nodes are created for the output**, unlike Merge Two Sorted Lists' relinking — the output values (`sum % 10`) don't correspond to any single input node, so there's nothing to splice.

**Patterns surfaced:** P5 (Attempt 1 is a loop condition copied from the structurally similar, physically adjacent Merge Two Sorted Lists problem, without re-deriving that "stop when comparison is no longer well-defined" and "stop when there's no more value owed" are different rules), P6 (the carry is a domain fact this problem introduces that Merge Two Sorted Lists has no analogue for at all — treating the two problems as different parameterizations of one template, rather than as sharing only the dummy/tail output shape, is what both attempts get wrong in slightly different ways).

---

## Beat 5 — Identity, Not Value: When Two Nodes Only *Look* The Same

### Intersection of Two Linked Lists ([LeetCode 160](https://leetcode.com/problems/intersection-of-two-linked-lists/))

Two lists may converge and share a tail. Return the first node where they actually become the same node, or `nil`.

**Attempt 1 — walk both lists together and compare `.Val`.** Values are the only thing visibly printed when tracing a list by hand, so "find where they intersect" reads naturally as "find where the values start matching" — especially since the problem's own illustrations show the shared tail as a run of equal-looking numbers.

Counterexample (verified): two lists built independently, both `[8,4,5]`, sharing no memory at all — not the tutorial's example (which genuinely shares a tail), but two ordinary, separately-constructed lists that happen to contain the same values. Comparing `p.Val == q.Val` while walking both from their heads reports a "match" at the very first pair — value `8` vs. value `8` — and returns that node as "the intersection," even though these two lists have never touched each other's memory. **Why it fails:** `.Val` answers "do these nodes hold equal data," which is a completely different question from "are these the same node in memory." LC160 doesn't guarantee distinct values anywhere in either list, so any coincidental value match anywhere — not just at a genuine join — reads as a false intersection.

**What works: compare node identity (`==` on the pointers themselves), and equalize the walk lengths by switching lists at the end of each.**

```go
func getIntersectionNode(a, b *ListNode) *ListNode {
	p, q := a, b
	for p != q { // pointer identity, not value
		if p == nil {
			p = b
		} else {
			p = p.Next
		}
		if q == nil {
			q = a
		} else {
			q = q.Next
		}
	}
	return p
}
```

If the lists genuinely share a tail, both walks cover `len(A) - shared`, `len(B) - shared`, and then the shared tail, just in a different order, so they land on the true shared node — the same object, not merely an equal value — on the same step. If they never intersect, both walks cover `len(A) + len(B)` and land on `nil` together, and `p == q` (`nil == nil`) correctly ends the loop with a `nil` result.

**A second instance of the same value/identity confusion, off this problem but worth naming here rather than as a separate dissection: Linked List Cycle via a visited set keyed by value.** LC141 can be solved with a `seen` set instead of Floyd's two-pointer trick — walk the list, and if a node's key is already in the set, a cycle exists. Keying that set by `cur.Val` instead of `cur` (the pointer) has the identical failure mode: verified on the fully acyclic list `[1,2,1,3]` (four distinct nodes, no cycle at all), a value-keyed set reports a cycle the instant the second node holding `1` is reached, purely because that value was seen before. A pointer-keyed set (`map[*ListNode]bool`) on the same list correctly reports no cycle.

**Remaining implementation details:**

- **No shared tail** is handled without a special case: both walks run for exactly `len(A) + len(B)` steps and reach `nil` at the same time, satisfying `p == q` and returning `nil`.
- **The switch happens on `nil`, not on "reached the other list's head."** Using `p.Next == nil` as the switch trigger instead of `p == nil` would try to dereference `.Next` on the already-`nil` case one iteration too late; switching exactly when `p` (not `p.Next`) is `nil` is what keeps both walks the same total length without an off-by-one.

**Patterns surfaced:** P59 (both the intersection check and the value-keyed cycle-detection set ask "is this the specific node I mean" but answer with "does this hold the value I mean" instead — safe only in a domain that happens to guarantee distinct values everywhere, which neither LC160 nor LC141 does).

### Copy List with Random Pointer ([LeetCode 138](https://leetcode.com/problems/copy-list-with-random-pointer/))

Each node also has a `Random` pointer to any node in the list, or `nil`. Return a deep copy — new nodes throughout, matching the same `Next` and `Random` shape.

**Attempt 1 — copy everything in one forward pass, setting `Random` as each node is created.** `Next` is trivial to copy in a single walk (`newCur.Next = &Node{Val: cur.Next.Val}`), and it's natural to try to finish the job in that same pass by also setting `Random` right there — the one-pass version of "copy `Next`" looks structurally identical to the one-pass version of "copy `Random`," since both are just "point at the analogous place in the new structure."

```go
func copyRandomListBroken(head *Node) *Node {
	if head == nil {
		return nil
	}
	newHead := &Node{Val: head.Val}
	cur, newCur := head, newHead
	for cur.Next != nil {
		newCur.Next = &Node{Val: cur.Next.Val}
		newCur.Random = cur.Random // BUG: the ORIGINAL node, not its copy
		cur = cur.Next
		newCur = newCur.Next
	}
	newCur.Random = cur.Random
	return newHead
}
```

Counterexample (verified): a small list where node `2` (`11`)'s `Random` points at node `3` (`10`)... more simply, any node whose `Random` points at all: `newCur.Random = cur.Random` assigns the *original* node, because at the moment a node's copy is being built, "the copy of whatever `cur.Random` points at" is not a value this line has access to — only the original target is available. Verified directly: after running this on a list where a copy's `Random` should point at another copied node, the copy's `Random` field is the *same object* as the corresponding original node (`copyOfN2.Random == originalN0` is `true`). Mutating the original list afterward (`n0.Val = 999`) is then visible through the "copy" (`copyOfN2.Random.Val` reads `999`, not the original `7`), proving directly that the result isn't an independent structure at all — it's a new spine of `Next` links with every `Random` link still reaching back into the input. **Why it fails:** `Random` can point *forward*, to a node the walk hasn't reached yet — there is no single pass order that guarantees "the copy of whatever this points at" already exists at the moment it's needed, because that target could be anywhere in the list, including strictly ahead of the current position.

**What works: separate "create every copy" from "link every copy," using a map from original node to its copy.**

```go
func copyRandomList(head *Node) *Node {
	copies := map[*Node]*Node{nil: nil}
	for cur := head; cur != nil; cur = cur.Next {
		copies[cur] = &Node{Val: cur.Val}
	}
	for cur := head; cur != nil; cur = cur.Next {
		copies[cur].Next = copies[cur.Next]
		copies[cur].Random = copies[cur.Random]
	}
	return copies[head]
}
```

By the time the second pass runs, every original node already has a copy sitting in the map, regardless of whether that target lies before or after the current node in list order — the two-pass split is what removes the "does the target already exist yet" question entirely, rather than trying to answer it correctly within one pass.

**Remaining implementation details:**

- **`copies[nil] = nil` is seeded deliberately**, so that `copies[cur.Random]` works unconditionally even when `cur.Random` is `nil`, without an `if` — a lookup-table sentinel, the same role a seeded `count[0] = 1` plays for an empty prefix in prefix-sum counting problems elsewhere in this catalog, just keyed by node identity instead of a numeric value.
- **The `O(1)`-space interleaving variant** (splice each copy directly after its original, so "the copy of X" is always `X.Next`, then unzip) sidesteps the same forward-reference problem a different way: it doesn't resolve "where is the copy" through a lookup built in advance, it makes the copy's *position* derivable on demand from the original's position, at the cost of two extra full passes to interleave and then unzip instead of one map lookup pass.
- **The map is keyed by node pointer, not by value** — a second, structural reason this problem needs identity rather than value comparison (P59): two distinct nodes with the same `Val` must still get two distinct copies, which a value-keyed map would collapse into one.

**Patterns surfaced:** P60 (a `Random` field can reference a node the single forward pass hasn't visited yet, so no ordering of that one pass can guarantee the target's copy already exists; the fix is either building the whole lookup first or making the copy's location independent of visit order), P59 (the map's keys have to be node identities, not values, for the same reason the previous problem's intersection check does).

---

## Summary Table

| Problem | Tempting first move | What actually breaks | Fix | Patterns |
|---|---|---|---|---|
| Remove Duplicates from Sorted List II | Reuse LC83's keep-first-copy check | `[1,1,2]` keeps the first `1` instead of deleting the whole run | Detect a run, then splice past *all* of it, not just the first pair | P5, P19, P30 |
| Remove Nth Node From End | Skip the dummy / advance `fast` `n-1` times | Crashes when `n == len` (no predecessor for the head); off-by-one gap removes the wrong node | Dummy in place, advance `fast` exactly `n` times | P30, P58 |
| Reverse Linked List | Turn the arrow before saving `next` | List silently truncates to one node | Save `next`, then overwrite `cur.Next` | P57 |
| Reverse Linked List II | Skip the far-end fix-up, or fix up in the wrong order | Nodes inside or after the window go missing | Fix the far end first (while `before.Next` still names the old front), then the near end | P57 |
| Reverse Nodes in k-Group | Reverse every `≤k`-sized chunk, including the last one | A too-short final group gets reversed anyway | Scout ahead for a full window before mutating anything | P57, P58 |
| Middle of the Linked List | Start `fast` one step ahead by habit | Returns the first middle instead of the required second one | `slow, fast := head, head` | P5 |
| Palindrome Linked List | Bound the compare loop by the full-length pointer | Panics past the end of the shorter, reversed half | Bound the loop by the reversed half's pointer | P58 |
| Merge Two Sorted Lists | Stop the instant either list is empty | The non-exhausted list's remaining nodes never get attached | Attach whichever list is still non-`nil` after the loop | P25, P7 |
| Add Two Numbers | Reuse the merge loop's `&&`, or `\|\|` without the carry | Drops digits and the final carry entirely | Loop while either list has nodes, or a carry remains | P5, P6 |
| Intersection of Two Linked Lists | Compare `.Val` instead of the pointers themselves | Two unrelated, value-identical lists report a false intersection | Compare node identity, equalize walk length by switching lists | P59 |
| Copy List with Random Pointer | Set `Random` to `cur.Random` while copying in one pass | Every copy's `Random` points into the *original* list, not the copy | Two passes (or interleaving): build every copy first, then link | P60, P59 |

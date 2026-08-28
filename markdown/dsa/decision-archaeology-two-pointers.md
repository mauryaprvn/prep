# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the skeletons — converging pointers, read/write same-direction, three-way partition, one-pointer-per-sequence, fast/slow — and closes with a "Common Pitfalls" list that names several failure modes in one line each. This note is what that list looks like unpacked: the version of the code that reads as a small, defensible tweak on the skeleton, the verified input that breaks it, and the property of the skeleton the tweak quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

Two problems from the tutorial's §2 — Container With Most Water and Trapping Rain Water — already have full dissections elsewhere (`decision-archaeology.md` Beat 4, under greedy's "advance the shorter wall" framing) and are not repeated here.

Every counterexample below was traced against actual (buggy) code, cross-checked against a correct reference implementation — not eyeballed.

## 0. How Each Dissection Works

For every problem:

1. State the skeleton it's built on, from `two-pointers.md`.
2. Play the candidate — write the version of the code that looks like a small, natural tweak on that skeleton, and say why it looks safe.
3. Break it with a concrete, verified counterexample.
4. Repeat if there's a second plausible tweak worth ruling out separately.
5. Once the idea is right, stress-test the *implementation* for boundary and domain details the skeleton alone doesn't settle.
6. Name the reusable pattern(s), tagged `P#` against the catalog. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

---

## Beat 1 — Converging Pointers: The Comparison Against The Target Is What Licenses The Move

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Sorted 1-indexed array; return the 1-indexed positions of the two numbers that sum to `target`.

**Attempt — advance whichever pointer holds the smaller value, the way a merge advances whichever side is smaller.** `nums[left]` is always `<= nums[right]` in a sorted array, so once a candidate has internalized "the smaller side has more room to grow" from merge-style two-sequence problems, it reads as a safe, general converging rule: compare the two candidate values, move the smaller one forward, and let the comparison to `target` only decide when to stop (on a match).

Counterexample (verified): `nums = [2,7,11,15]`, `target = 9`. The correct pair is `(1,2)` — indices 0 and 1, values `2` and `7`. Under "move the smaller value": `left=0(2), right=3(15)` — `2 <= 15`, so `left` advances (not `right`, even though `2+15=17` badly overshoots `target`). `left=1(7), right=3(15)` — `7 <= 15`, `left` advances again. `left=2(11), right=3(15)` — `11 <= 15`, `left` advances a third time, and now `left == right`: loop ends, no match ever tested, despite one existing. **Why it fails:** relative magnitude between the two pointers says nothing about which one is *responsible* for the sum being wrong. Only comparing the sum to `target` tells you that: `sum < target` means the current `left` is too small to ever work with anything smaller than the current `right`, so advancing `left` is safe; a rule based on `nums[left]` vs `nums[right]` alone throws that information away and, on this input, never even reaches the pair that works.

**What survives: compare the sum to `target`, not the two candidates to each other.**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // smallest candidate is too small to ever reach target with anything smaller than nums[right]
		case sum > target:
			right-- // largest candidate is too big; pairing it with anything bigger than nums[left] is also too big
		}
	}
	return [2]int{-1, -1}
}
```

**Remaining implementation details:**

- **1-indexed return, verified against the boundary.** `nums=[2,7,11,15], target=9` returns `(1,2)` (`left+1, right+1`), not `(0,1)`. Restating a return-index convention from the problem's own wording, not assuming 0-indexed by default, matters here specifically because the problem statement deviates from the usual convention.
- **Sign-agnostic.** The proof only ever compares `sum` to `target`, never a value's sign or magnitude directly — a mixed-sign sorted array (`nums=[-3,-1,0,2,4], target=1`, pair `(-1,2)` at indices 2 and 4) needs no special handling.
- **No target match, verified.** `nums=[1,2,3], target=100` exhausts the loop (`left` and `right` converge without a match) and correctly returns `(-1,-1)` — no separate "not found" branch needed beyond the loop's own termination.

**Patterns surfaced:** P8 (a memorized shape — "smaller side advances" — borrowed from a neighboring problem family without re-deriving that *this* problem's safe move depends on the comparison to `target`, not on the relative size of the two candidates).

---

## Beat 2 — Symmetric Movement Still Has To Obey The Problem's Own Rules

### Valid Palindrome ([LeetCode 125](https://leetcode.com/problems/valid-palindrome/))

Return whether a string is a palindrome, considering only alphanumeric characters and ignoring case.

**Attempt 1 — skip non-alphanumeric characters on both sides, then compare the raw characters.** The converging skeleton (skip junk, compare, move both inward) is the right shape; the case-folding step reads like a cosmetic extra, easy to leave for "later" once the pointer mechanics are working, since the *movement* logic doesn't depend on it at all.

Counterexample (verified): `s = "Aa"`. Both characters are alphanumeric, nothing to skip; comparing raw bytes, `'A' != 'a'`, so the function reports `false`. The problem's own statement says "ignoring case," and `"Aa"` — same letter, differently cased — is exactly the input that separates "compare raw characters" from "compare case-folded characters": the correct answer is `true`. **Why it's tempting and wrong:** the pointer skeleton (skip, compare, converge) is entirely orthogonal to case-folding, so it's easy to get the movement right and simply forget a rule the problem statement states in plain English rather than encodes into the comparison structure itself — nothing about the pointer logic will flag that it's missing.

**Attempt 2 — skip loops bounded only by "is this character alphanumeric," not by the shared `left < right` frontier.** Having fixed the case-folding, a second natural simplification: the inner skip loops just need to walk until they land on a letter or digit, so their own condition (`!isAlnum(s[pos])`) looks like all the bounding they need.

Counterexample (verified): `s = ",,,"` — three punctuation characters, no alphanumeric content at all. The correct behavior treats this as a vacuous palindrome (the string, once non-alphanumeric characters are removed, is empty, and an empty string reads the same forward and backward) — the correct implementation returns `true`. A version whose inner skip loops check only `!isAlnum(s[left])` (with `right` symmetric) walks `left` off the end of the string entirely — index `0`, `1`, `2`, then `3`, one past the last valid index — and the next character read is out of bounds: a runtime panic, not a wrong boolean. **Why it fails:** the inner loop's own local condition ("keep skipping while this isn't alphanumeric") says nothing about where the *outer* invariant (`left < right`, or in this all-junk case, "still inside the string at all") stops being true. The loop that skips junk has to be bounded by the same frontier the outer loop is protecting, not just by its own stopping rule.

**What survives — fold case, and bound every inner skip loop by the same frontier as the outer one:**

```go
func isPalindrome(s string) bool {
	left, right := 0, len(s)-1
	for left < right {
		for left < right && !isAlnum(s[left]) {
			left++
		}
		for left < right && !isAlnum(s[right]) {
			right--
		}
		if toLower(s[left]) != toLower(s[right]) {
			return false
		}
		left++
		right--
	}
	return true
}
```

**Remaining implementation details:**

- **Single-character and already-equal-pointer inputs are trivially true**, since `left < right` never holds for a 0- or 1-alphanumeric-character input — no separate empty/singleton check is needed once the bound guard above is in place.

**Patterns surfaced:** P5 (dropping a rule the problem states in plain words — "ignoring case" — is the same shape P5 already names for boundary conventions: nothing crashes to flag it, and the fix is restating the rule from *this* problem's own wording rather than trusting the pointer mechanics to carry it), P22 (new — see below: the inner skip loop's own condition doesn't cover the frontier the outer loop is protecting).

---

## Beat 3 — Fix One, Converge Two: Duplicate Ownership Has Two Independent Sources

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets summing to zero.

**Attempt 1 — dedupe the outer loop, record every match the inner pointers find.** The outer `i > 0 && nums[i] == nums[i-1]` skip is the visible, easy-to-write dedup step; once it's in place, it reads as "duplicates are handled" — the inner pointers finding a match feels like it should only ever find each valid combination once, since a match consumes both `left` and `right`.

Counterexample (verified): `nums = [-1,-1,0,1,1,0]`, sorted `[-1,-1,0,0,1,1]`. With outer dedup only (no skip-past-duplicates after an inner match): for `i=0` (`-1`), the inner search finds `(left=2, right=5)` → `(-1,0,1)`, a match; advancing `left++, right--` without first skipping equal neighbors lands on `(left=3, right=4)`, which is `nums[3]=0, nums[4]=1` — the *same* triplet `(-1,0,1)` again, recorded a second time. The outer loop's dedup never fires again (`i=1` is skipped as a duplicate of `i=0`), but the damage is already done: the output contains `(-1,0,1)` twice from a single value of `i`.

**Attempt 2 — dedupe the inner pointers (skip equal neighbors after a match), leave the outer loop undeduped.** The opposite half-fix: the inner-pointer dedup is the one that visibly prevents the *same* `i` from re-recording its own match, so it's tempting to treat it as sufficient on its own.

Counterexample (verified), same input: with inner dedup restored but the outer `i > 0 && nums[i] == nums[i-1]` skip removed, `i=0` (`-1`) now correctly records `(-1,0,1)` exactly once. But `i=1` is also `-1` — an *identical* pivot value — and re-runs the identical inner search over the identical remaining subarray `[0,0,1,1]`, recording `(-1,0,1)` again. Two different values of `i`, same triplet, same reason: nothing told the outer loop that a pivot value it had already fully explored didn't need exploring again.

**Why both fixes are independently necessary:** the two dedup steps guard against two different re-visitation paths to the identical output combination — the inner pointers re-matching within one `i`, and the outer loop re-running an identical search across two equal values of `i`. Fixing only one leaves the other free to reproduce the exact same duplicate.

**What survives — dedupe at both levels:**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break // smallest is already positive, no triplet can sum to 0
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // duplicate pivot value already fully explored
		}
		left, right := i+1, len(nums)-1
		for left < right {
			sum := nums[i] + nums[left] + nums[right]
			switch {
			case sum < 0:
				left++
			case sum > 0:
				right--
			default:
				out = append(out, []int{nums[i], nums[left], nums[right]})
				for left < right && nums[left] == nums[left+1] {
					left++ // skip duplicate left
				}
				for left < right && nums[right] == nums[right-1] {
					right-- // skip duplicate right
				}
				left++
				right--
			}
		}
	}
	return out
}
```

**Remaining implementation details:**

- **The `nums[i] > 0` early break is a speed optimization, not a correctness requirement.** Once the smallest remaining value is positive, no triplet of three sorted values starting there can sum to zero — but a version that used `continue` instead of `break` would still be correct, just slower; this is worth distinguishing from the two dedup steps above, which are correctness-critical, not merely faster.
- **Complexity.** `O(n^2)` overall: the outer loop is `O(n)`, and each inner converging pass is `O(n)` — worth naming explicitly, since the dedup skips inside the inner loop don't change this bound, they only prevent redundant *output*, not redundant *work* in the worst case.

**Patterns surfaced:** P23 (new — see below: enumerating every valid combination needs a duplicate-skip at every level that can independently reach the same combination).

---

## Beat 4 — Three-Way Partition: The Swapped-In Value Is Unclassified

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/), Dutch National Flag)

Sort an array of `0`s, `1`s, and `2`s in place, in one pass.

**Attempt — treat all three cases symmetrically: classify the value at `mid`, act on it, advance `mid`.** Two of the three cases (`0` and `1`) really do work this way — after handling them, whatever is now at `mid` has already been accounted for, so advancing is safe. Extending the same "handle, then advance" rule to the third case reads as consistency, not a special exception.

Counterexample (verified): `nums = [2,0,2,0,2,0]`. The correct algorithm (advance `mid` on cases `0` and `1`, but *not* on case `2`) produces `[0,0,0,2,2,2]`. Advancing `mid` unconditionally, including after the case-`2` swap, produces `[0,0,2,0,2,2]` — not sorted. **Why it fails:** the case-`2` swap pulls a value in from `nums[high]`, a position that hasn't been examined yet — it could be a `0`, a `1`, or another `2`. Cases `0` and `1` never have this problem: the value that ends up at `mid` after their swaps is either the original `mid` value (case `1`, no swap) or a value from `nums[low]`, which was already known to be from the finalized `1`-region (case `0`) — genuinely pre-classified. Case `2`'s incoming value is the one exception, and it needs to be re-examined at the *same* `mid`, not skipped past.

**What survives — advance `mid` on cases `0` and `1`; leave it in place on case `2` so the swapped-in value gets re-classified:**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // mid stays: the value swapped in from high is still unclassified
		}
	}
}
```

**Remaining implementation details:**

- **Loop bound is `mid <= high`, not `mid < high`.** Verified: `nums = [1,0]` under the correct rule (`mid <= high`) reaches `mid=1` with `high=1`, still inside the loop, and correctly swaps it into the `0`-region, producing `[0,1]`. The same code with `mid < high` stops one iteration early (`mid=1, high=1`, `1 < 1` is false) and never classifies the last surviving element — index `1`'s value `0` is left stranded, producing `[1,0]`, unsorted. The final index needs to be reachable by `mid`, not just `low`/`high`.

**Patterns surfaced:** P8 (a second instance of the same shape as Two Sum II's Beat 1: a memorized "handle, then advance" rule from two of the three cases, mechanically extended to a third case without re-deriving that this case's swap brings in a value the other two never had to worry about).

---

## Beat 5 — Two Sequences, One Buffer: The Write Direction Has To Match Which End Has Slack

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has size `m+n`, with the first `m` entries valid and the rest zero-padded. Merge `nums2` (size `n`) into `nums1`, in place, in sorted order.

**Attempt — merge from the front, the direction the final sorted answer actually reads in.** Every earlier converging or read/write pattern in this note advances pointers forward; "write the smaller of the two current candidates, advance whichever pointer produced it" reads as the same in-place merge idea used everywhere else, just applied to two separate sequences instead of one.

Counterexample (verified): `nums1 = [1,2,3,0,0,0]` (`m=3`), `nums2 = [2,5,6]` (`n=3`). Correct output: `[1,2,2,3,5,6]`. A front-to-back in-place merge — comparing `nums1[i]` to `nums2[j]`, writing the smaller into `nums1[w]`, advancing `w` forward — produces `[1,2,2,0,0,0]`: at the step where `w=2`, `nums1[2]` still holds the un-read value `3` (it hasn't been compared or output yet), but the merge writes `nums2[j]=2` into that same cell first, permanently destroying the `3` before it's ever read. The rest of the merge then reads from the now-corrupted position, and `3`, `5`, and `6` never make it into the output at all. **Why it fails:** a forward-filling in-place merge is only safe when the write pointer can never catch up to positions the read pointers still need — true for a plain read/write same-direction filter (`write <= read` always, by construction), but false here, because `nums1`'s own unread suffix and the write pointer's forward path occupy the exact same cells from the start.

**What survives — merge from the back, where the zero-padding guarantees nothing unread is ever sitting behind the write pointer:**

```go
func merge(nums1 []int, m int, nums2 []int, n int) {
	i, j, w := m-1, n-1, m+n-1
	for i >= 0 && j >= 0 {
		if nums1[i] > nums2[j] {
			nums1[w] = nums1[i]
			i--
		} else {
			nums1[w] = nums2[j]
			j--
		}
		w--
	}
	for j >= 0 {
		nums1[w] = nums2[j]
		j--
		w--
	}
	// no need to drain i: if j is exhausted, the prefix of nums1 is already in place
}
```

**Remaining implementation details:**

- **The tail-drain loop only needs to handle `nums2`, not `nums1`, and this is structural, not an oversight.** If `j` is exhausted first, every remaining `nums1[0:i+1]` is already sitting in its final position (nothing has written past it), so there's nothing left to move — verified by the case above, where the main loop runs until `j` reaches `-1` and the drain loop for `j` never executes since `j` is already exhausted at that point.

**Patterns surfaced:** P24 (new — see below: when input and output share a buffer, the safe write direction is whichever end has already-consumed slack behind it, not the direction the final answer happens to read in).

---

## Beat 6 — Fast/Slow Pointers: The Guard And The Speed Are Both Part Of The Proof

### Linked List Cycle ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/)) And Its Cycle-Start Follow-Up ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle-ii/))

Detect whether a linked list has a cycle; as a follow-up, find the node where the cycle begins.

**Attempt 1 — guard the loop on `fast != nil` alone; `fast.next.next` is "just the next step."** The single-pointer guard reads as sufficient because it's the same shape as every ordinary linked-list walk (`for node != nil`); `fast` moving two steps per iteration doesn't visibly change what needs guarding, since the loop body is still "one step of movement" as far as the guard is concerned.

Counterexample (verified): an acyclic list of **odd** length, `[1,2,3]`. Correct code (`for fast != nil && fast.next != nil`) terminates cleanly and returns `false`: after one iteration `fast` lands on the last node (index 2), and the guard's `fast.next != nil` check — `nil` — stops the loop before the body runs again. The single-guard version (`for fast != nil`) doesn't check `fast.next` before dereferencing it: once `fast` is on the last node, `fast.next` is `nil`, and `fast.next.next` is a nil-pointer dereference — a crash. **The sharper trap:** the identical single-guard code does *not* crash on an **even**-length acyclic list (`[1,2,3,4]`) — there, `fast` lands exactly on `nil` itself (not on a node whose `.next` is `nil`), so `fast != nil` alone correctly stops the loop with no dereference to fail on. The same bug is a crash on some inputs and silently correct on others, purely as a function of list length parity — exactly the kind of bug that survives a quick manual test on the "obvious" input and only shows up later.

**What survives — guard both the pointer and the field the body is about to reach through:**

```go
func hasCycle(head *Node) bool {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			return true
		}
	}
	return false
}
```

**Attempt 2 (the cycle-start follow-up) — after finding the meeting point, reset `slow` to `head`, but keep advancing `fast` two steps per iteration in the second phase.** `fast` has been "the fast pointer" for the entire first phase; nothing about resetting `slow` visibly signals that `fast`'s own speed also needs to change once the second phase starts.

Counterexample (verified): the canonical list `[3,2,0,-4]` with the tail wired back to index `1` (cycle starts at the node holding `2`). The correct second phase — reset `slow` to `head`, then advance **both** pointers one step at a time until they meet — lands on the node holding `2`, the true cycle start. Keeping `fast` at its original speed-two in the second phase (advancing `slow` by one, `fast` by two) instead converges on the node holding `-4`, a node one full step *into* the cycle from the real start, not the start itself. **Why it fails:** the algebra that proves the reset-and-walk-together phase finds the cycle start (`distance from head to entry` equals `distance from the meeting point to entry, walking forward`) depends on both pointers covering that distance at the *same* rate. Carrying `fast`'s speed-two identity forward from phase one into phase two breaks the very equality the proof needs — the same "half-reversal" shape as reusing one comparator's direction after changing what the comparison is supposed to prove.

**What survives — reset `slow`, and drop both pointers to speed one for the second phase:**

```go
func detectCycle(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			break
		}
	}
	if fast == nil || fast.next == nil {
		return nil
	}
	slow = head
	for slow != fast {
		slow = slow.next
		fast = fast.next // fast now moves at the same speed as slow
	}
	return slow
}
```

**Remaining implementation details:**

- **The `fast == nil || fast.next == nil` check after the loop is what distinguishes "no cycle" from "found a cycle" — the loop's own exit alone doesn't say which.** The loop can end two ways: `slow == fast` (a cycle was found, and the `break` fires), or the guard fails naturally (no cycle). Without re-checking `fast`'s state after the loop, a no-cycle exit would fall straight into the second phase and attempt to walk pointers that are already `nil` or one step from it.

**Patterns surfaced:** P22 (new — see below: the guard `fast != nil` doesn't cover the second `.next` the body actually dereferences), P3 (a second instance of half-reversal: `fast`'s speed is state carried from phase one into phase two without re-deriving that phase two's correctness proof needs both pointers at the same rate).

---

## Beat 7 — Fixed Gap: The Offset Between The Pointers Is What Guarantees The Predecessor

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end of a singly linked list, in one pass.

**Attempt — open the gap between the two pointers to exactly `n`, and skip the dummy node since it "just adds indirection."** `n` is the number of nodes from the end, so advancing the lead pointer `n` steps before starting the second pointer reads as the literal translation of the problem statement — and since the trailing pointer is meant to land on the node *to remove*, a dummy head node in front of the real list looks like unnecessary machinery for a problem that's fundamentally about counting from the end.

Counterexample (verified): removing the 2nd-from-end of `[1,2]` (`n=2`) should remove the head itself (value `1`), leaving `[2]`. With a gap of `n` (not `n+1`) and no dummy node: `lead` and `trail` both start at `head`; `lead` advances `n=2` steps, walking off the end of the two-node list to `nil`. The subsequent loop (`for lead != nil && lead.next != nil { ... }`) never executes, since `lead` is already `nil` — `trail` never moves from `head`. The removal step (`trail.next = trail.next.next`) then removes `trail.next`, which is the *second* node, not the first — the result is `[1]`, exactly the wrong node removed, keeping the head that should have been deleted. **The sneaky part:** the same gap-of-`n`, no-dummy code gets `[1,2,3,4,5]` with `n=2` (an interior removal) exactly right — `[1,2,3,5]` — because interior removals never need `trail` to point at a virtual predecessor before the list's real first node. Only the head-removal case exposes the bug, and it's easy to never test that case by hand.

**Why the gap has to be `n+1`, with a dummy in front:** the trailing pointer's job is to land on the *predecessor* of the node being removed — one step before it — so that `trail.next = trail.next.next` can splice it out. To guarantee that, `lead` has to finish exactly `n+1` nodes ahead of `trail`, not `n`. When the node being removed is the real head, its "predecessor" doesn't exist in the real list at all — which is exactly what the dummy node supplies: a synthetic predecessor in front of the head, so the removal logic never needs a special case for "the node to remove has no predecessor."

**What survives — gap of `n+1`, starting from a dummy node:**

```go
func removeNthFromEnd(head *Node, n int) *Node {
	dummy := &Node{next: head}
	lead, trail := dummy, dummy
	for i := 0; i < n+1; i++ {
		lead = lead.next
	}
	for lead != nil {
		lead = lead.next
		trail = trail.next
	}
	trail.next = trail.next.next
	return dummy.next
}
```

**Remaining implementation details:**

- **Domain.** LeetCode guarantees `1 <= n <= (length of the list)`, so `lead`'s initial `n+1`-step walk never runs off a `nil` list — the code doesn't check this itself, and a hypothetical `n` larger than the list's length would walk `lead` into a nil-pointer dereference with nothing to catch it, worth naming explicitly rather than assuming the constraint always holds.

**Patterns surfaced:** P21 (a second instance, outside dynamic programming, of the same shape the DP note first named: the specific offset between two positions — here, `n+1` rather than `n` — is not an arbitrary implementation detail, it *is* the mechanism that guarantees `trail` lands on a genuine predecessor, including the dummy-supplied virtual one for the head-removal case; substituting a smaller offset doesn't degrade gracefully, it silently breaks exactly the boundary case that needed the guarantee).

---

## New catalog entries

### P22 — A guard must cover everything the loop body reaches, not just what the loop condition names

**The instinct:** write the loop guard to match the outer invariant that's easiest to name — "keep going while there's a next node," "keep going while inside the string" — and let the body perform whatever access it needs, trusting the guard already made it safe.
**Why it fails:** a guard only protects the specific check it names. If the body reaches one step further than the guard verified — a second `.next`, an inner loop that keeps scanning past the boundary the outer loop was protecting — that extra reach has no guard of its own, and nothing catches it until the input happens to be shaped so the reach lands outside valid data.
**Seen in:**
- Valid Palindrome — the inner "skip non-alphanumeric" loops need the same `left < right` bound as the outer loop, not just their own local scan condition; on an all-punctuation string (`",,,"`), a version that only checks "is this character alphanumeric" walks straight off the end of the string.
- Linked List Cycle Detection — the loop guard `fast != nil` alone protects one `.next` access, but the body performs `fast.next.next`, two hops ahead; on an odd-length acyclic list this dereferences `.next` on a `nil` node and panics, while the identical bug is silent (never triggered) on an even-length list, because `fast` happens to land exactly on `nil` instead of on the last real node.
**The tell:** for every access inside the loop body, ask "how many steps ahead of what the guard checked does this reach?" If the answer is more than zero, the guard needs to name that reach explicitly (`fast != nil && fast.next != nil`), not just the outermost one.

### P23 — Enumerating every combination needs a duplicate-skip at every level that can reach the same combination twice

**The instinct:** once one loop level dedupes equal values (the outer index, say), assume the whole enumeration is deduplicated — the repeated values were "handled."
**Why it fails:** in a nested search (fix one element, converge two pointers over the rest), equal values can produce the identical output combination through two independent paths: the outer loop revisiting the same value at a different starting index, and the inner two-pointer converge revisiting the same value at a different pointer position after a match. Deduping only one level leaves the other free to re-emit the same combination.
**Seen in:** 3Sum — on `[-1,-1,0,1,1,0]`, deduping only the outer index still reports `(-1,0,1)` twice, because the inner pointers walk past their own match without skipping the duplicate `0` and `1` on either side; deduping only the inner pointers, with the outer loop left free to re-run on both copies of `-1`, reports the same triplet twice for the opposite reason — two different `i` values reaching the identical inner search on the identical remaining subarray. Both dedup steps are independently necessary; neither alone is sufficient.
**The tell:** ask "if I fix which level dedupes, can either of the other levels still reach this exact same combination through a different index?" If yes, that level needs its own skip, not a shared one. (One problem so far surfacing it at two independent levels; general enough — any kSum or nested-enumeration problem is a candidate — to expect a second sighting across problems rather than fold it into an existing entry.)

### P24 — When input and output share a buffer, the write direction has to match which end has unread data behind it

**The instinct:** merge two sequences into a shared buffer the way you'd write out a merge in your head — left to right, in the order the final answer reads.
**Why it fails:** writing forward into a buffer that still holds unread source data means the write can land on a cell before it's been read, silently destroying it. The trick that keeps an in-place merge safe is filling from whichever end has open, already-consumed space behind it — normally the back, since the front is still full of both inputs' untouched values.
**Seen in:** Merge Sorted Array — filling `nums1` from the front overwrites `nums1[2]` (still holding the unread value `3`) with a smaller value from `nums2` before `3` is ever read; `[1,2,3,0,0,0]` merged with `[2,5,6]` should end `[1,2,2,3,5,6]` but the front-fill version reports `[1,2,2,0,0,0]`, silently losing `3`, `5`, and `6`. Filling from the back, where the pre-allocated zero-padding guarantees nothing unread is ever sitting behind the write pointer, avoids the collision entirely.
**The tell:** before choosing a merge direction, ask "at the moment I'm about to write this cell, has its current content already been read by something that still needs it?" If yes for a forward fill, the safe direction is backward instead — check which end actually has slack. (One instance so far; general enough — any in-place merge or shift into a shared buffer is a candidate — to expect a second sighting rather than fold it into an existing entry.)

---

*This note covers seven problems from `two-pointers.md`'s converging, kSum, three-way partition, two-sequence, and fast/slow sections. Container With Most Water and Trapping Rain Water, from the same tutorial's height-bounded section, are dissected in `decision-archaeology.md` Beat 4 instead. New shapes surfaced here (P22, P23, P24) are recorded in `pitfall-patterns.md` alongside every other tutorial's patterns — the catalog is shared across every tutorial this series ever covers, on purpose: a pitfall doesn't care which problem statement it shows up in next.*

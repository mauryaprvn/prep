# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the accepted shape for each pointer pattern — converging, same-direction read/write, three-way partition, one-pointer-per-sequence, fast/slow — and even names the most common slip inline (e.g. "why `mid` advances on case 0 but not case 2"). This note is where that slip gets dramatized: the wrong code written, run, and shown wrong on a concrete input, not just described in a sentence. A solution that works is the last draft, not the first; if you only ever read the accepted algorithm, you memorize a destination without the map that got there — and without the map, the same wrong turn resurfaces the moment the problem is disguised (an unsorted array instead of a sorted one, a linked list instead of an array, a swap partner instead of a fixed direction).

Every counterexample below was actually run — not eyeballed — in Go, and both the broken and correct outputs are the real program output, not a hand-simulated guess.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would.
2. Play the candidate — write the *first* approach that feels natural, and say why it feels natural.
3. Break the attempt with a concrete, verified counterexample — an actual input, run through actual code, producing the actual wrong answer.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* for a different kind of mistake: not "wrong idea," but "right idea, wrong detail" — boundaries, evaluation order, domain assumptions.
6. Name the reusable pattern(s), tagged `P#` against `pitfall-patterns.md`. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

> The accepted code and its one-paragraph invariant explanations live in `two-pointers.md`. This note doesn't repeat those explanations from scratch — it's upstream of them, showing the wrong code that made the invariant worth stating in the first place.

---

## Beat 1 — Which Way Does The Write Pointer Face?

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has length `m+n`: the first `m` slots hold real, sorted data, and the last `n` slots are zero-padding reserved for the merge. `nums2` has length `n`, also sorted. Merge `nums2` into `nums1` in place, producing one sorted array of length `m+n`.

**Attempt 1 — merge front-to-front, the way you'd merge into a brand-new array.** Every other merge you've ever written — merging two sorted lists into a fresh output, the classic merge step of merge sort — reads both inputs from the front and writes the output from the front. Nothing about "merge in place" visibly warns you that this time the output *is* one of the inputs, so the front-to-front habit transfers by default.

```go
func mergeFrontWrong(nums1 []int, m int, nums2 []int, n int) {
	i, j, k := 0, 0, 0
	for j < n {
		if i < m && nums1[i] <= nums2[j] {
			nums1[k] = nums1[i]
			i++
		} else {
			nums1[k] = nums2[j]
			j++
		}
		k++
	}
}
```

Counterexample (verified — actual program output): `nums1 = [1,2,3,0,0,0]`, `m=3`, `nums2 = [2,5,6]`, `n=3`. Expected: `[1,2,2,3,5,6]`. Running `mergeFrontWrong` produces:

```text
[1 2 2 2 5 6]
```

The `3` is gone, and `2` appears three times. **Why it fails:** trace the third step. `i=2` (pointing at `nums1[2]=3`), `j=0` (pointing at `nums2[0]=2`), `k=2`. Since `2 < 3`, the code writes `nums1[k]=nums1[2]=2` — but `k` is `2`, the same index `i` is still pointing at. The write overwrites `nums1[2]` (the `3`, not yet read) with a `2` a moment before the algorithm would have needed to compare against it. From that point on, index `2` no longer holds `3`; the value the rest of the merge needed has already been destroyed by the merge itself, and there's no way to recover it. This isn't a corner case — it happens on the very first collision between where you're writing and where you still need to read.

**What survives: fill from the back.** `nums1`'s free space is padded at the *end*, so if the write pointer starts at the last slot and moves backward, it can never reach a slot either read pointer still needs — by the time the write pointer arrives anywhere, both read pointers have already passed it, walking backward too.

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
}
```

Verified on the same input: `[1 2 2 3 5 6]`.

**One-line proof:** every write lands at index `w`, and `w` only ever decreases past indices that both `i` and `j` have already vacated (they started to its right, at `m-1` and `n-1`, and only move left too) — so no write can ever land on a slot a read pointer hasn't visited yet.

**Remaining implementation details:**

- **No drain loop is needed for `i`.** Verified: `nums1 = [4,5,6,0,0,0]`, `m=3`, `nums2 = [1,2,3]`, `n=3` → `[1 2 3 4 5 6]`. If `nums2` runs out first (`j < 0`), the remaining `nums1[0:i+1]` is already sitting in its final, correct position — it was never touched, because the invariant only ever moves *into* the tail. Writing an explicit "copy leftover `nums1`" loop is not wrong, just dead code.
- **The drain loop for `j` is not optional, though.** Verified: `nums1 = [0]`, `m=0`, `nums2 = [1]`, `n=1` → `[1]`. Here `i` starts at `-1`, so the main loop's `i >= 0` condition is false immediately and it never runs at all; without the second loop, `nums2`'s only element would never get copied in.
- **The asymmetry is the whole lesson.** Attempt 1's bug and this detail are the same fact seen from two sides: the reason back-to-front is safe is *exactly* the reason a leftover `nums1` needs no copying and a leftover `nums2` does — `nums1`'s own prefix was never a write target, `nums2` never had a home until the merge gave it one.

**Patterns surfaced:** P20 (new — a write pointer racing ahead of an unread read pointer overwrites data still needed; see `pitfall-patterns.md`).

---

## Beat 2 — A Swap Tells You Two Different Things

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/)) — Dutch National Flag

Array of `0`s, `1`s, and `2`s. Sort in place, in one pass, O(1) extra space.

**Attempt 1 — two-pass counting sort.** Count the zeros, ones, and twos, then overwrite the array in three blocks. Correct, and worth doing mentally first — it's the baseline every "one pass" claim gets checked against — but it reads the array twice, which the problem explicitly asks you not to need.

**Attempt 2 — three pointers (`low`, `mid`, `high`), but advance `mid` after every swap uniformly.** The natural three-pointer instinct is right: `low`/`high` mark the finalized 0-region and 2-region, `mid` scans the unknown middle and swaps a wrong value out to whichever side it belongs. Once `mid` has "handled" a position — swapped something out of it — advancing `mid` looks like the obvious next move regardless of which side the swap partner came from.

```go
func sortColorsWrong(a []int) {
	low, mid, high := 0, 0, len(a)-1
	for mid <= high {
		switch a[mid] {
		case 0:
			a[low], a[mid] = a[mid], a[low]
			low++
			mid++
		case 1:
			mid++
		case 2:
			a[mid], a[high] = a[high], a[mid]
			high--
			mid++ // <- the bug
		}
	}
}
```

Counterexample (verified — actual program output): `a = [1,2,0]`. `sortColorsWrong(a)` produces:

```text
[1 0 2]
```

not `[0 1 2]`. Tracing it: `mid=0`, `a[0]=1` → `mid=1`. `mid=1`, `a[1]=2` → swap with `high=2` (value `0`): array becomes `[1,0,2]`, `high=1`, and the wrong code also does `mid=2`. The loop condition `mid <= high` is now `2 <= 1`, false — the loop stops, having never looked at index `1` again, even though the value that just landed there (`0`) was never classified. It happens to still be a `0` that needed to move to `low`, but nothing checked; the algorithm got lucky that it didn't need to move further, not correct that it didn't.

**Why this is a different mistake than "always move the left pointer" in Container With Most Water:** that bug moves a *known-safe* pointer in a direction the proof doesn't license. This bug advances past a value the algorithm has never actually looked at. The swap with `low` and the swap with `high` are not symmetric: `low` only ever holds values `mid` has already walked past and classified as `1` (or the loop hasn't reached them at all, which can't happen since `low <= mid` always) — so a value arriving at `mid` from `low` is guaranteed already-known. A value arriving at `mid` from `high` came from the region `mid` hasn't scanned yet — it is, by construction, *unknown*.

**What survives — advance `mid` only when the incoming value is already known to be safe:**

```go
func sortColors(a []int) {
	low, mid, high := 0, 0, len(a)-1
	for mid <= high {
		switch a[mid] {
		case 0:
			a[low], a[mid] = a[mid], a[low]
			low++
			mid++
		case 1:
			mid++
		case 2:
			a[mid], a[high] = a[high], a[mid]
			high--
			// no mid++ — re-examine what just arrived
		}
	}
}
```

Verified on the same input: `[0 1 2]`.

**One-line proof (invariant):** `a[0:low]` is all `0`s, `a[low:mid]` is all `1`s, `a[mid:high+1]` is unclassified, `a[high+1:]` is all `2`s — every branch either extends a finalized region by one known-safe element or brings an unclassified value into `a[mid]` for the next iteration to judge; the loop terminates because `high - low` strictly shrinks or `mid` strictly grows on every iteration.

**Remaining implementation details:**

- **The 1-branch is the "obviously fine" case, worth stating why anyway.** `a[mid]==1` means `mid` already belongs where it is (inside the eventual `1`-region), so advancing costs nothing — there's no swap to second-guess.
- **Equal-partner swaps are self-resolving.** If `a[mid] == a[low]` when a 0-swap fires, the "swap" is a no-op in value but the pointer bookkeeping (`low++, mid++`) still needs to happen — the values being identical doesn't change which region owns which index.
- **Domain.** The algorithm never uses anything about `0/1/2` beyond three-way equality comparisons; the same three-pointer shape generalizes directly to "partition around a pivot" (quicksort's Lomuto/Hoare-adjacent 3-way step) with `<`, `==`, `>` in place of `0`, `1`, `2` — worth naming since it's the more general form this problem is secretly teaching.

**Patterns surfaced:** P21 (new — a swap's known-vs-unknown replacement decides whether the pointer that just acted may advance; see `pitfall-patterns.md`).

---

## Beat 3 — Convergence Needs An Order, And Finding A Match Isn't The Same As Finding It Once

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return every unique triplet `(a, b, c)` from `nums` with `a + b + c == 0`.

**Attempt 1 — fix `i` in an outer loop, converge two pointers on the rest, without sorting first.** Two Sum II already established "converging pointers eliminate a candidate every step" as a template; it's tempting to bolt that template directly onto whatever order the array arrives in, since the *logic* of "sum too small, move left up; sum too big, move right down" reads like it should work on any array.

```go
func threeSumNoSort(nums []int) [][]int {
	n := len(nums)
	var res [][]int
	for i := 0; i < n-2; i++ {
		l, r := i+1, n-1
		for l < r {
			sum := nums[i] + nums[l] + nums[r]
			switch {
			case sum < 0:
				l++
			case sum > 0:
				r--
			default:
				res = append(res, []int{nums[i], nums[l], nums[r]})
				l++
				r--
			}
		}
	}
	return res
}
```

Counterexample (verified — actual program output): `nums = [-1,0,1,2,-1,-4]`, which has two valid triplets, `[-1,-1,2]` and `[-1,0,1]`. Running `threeSumNoSort`:

```text
[]
```

Nothing. **Why it fails:** "move `l` up when the sum is too small" is only guaranteed to *increase* the sum if the array is sorted ascending in the region `l` walks through — `nums[l+1] > nums[l]`. On an unsorted array, advancing `l` can just as easily move to a smaller value, and there is no guarantee the walk ever passes through the sum you needed. The two-pointer *mechanics* were copied; the sortedness *precondition* that gives those mechanics meaning was not.

**Attempt 2 — sort, but descending, and leave the comparison logic untouched.** Having learned "sort first," a next natural move (especially if you're chasing "largest first" instincts from unrelated problems) is descending order — bigger numbers processed first feels like it should only help.

```go
sort.Sort(sort.Reverse(sort.IntSlice(nums))) // descending
// ... same l++/r-- logic as Attempt 1, unchanged
```

Counterexample (verified — actual program output), same array: sorted descending as `[2,1,0,-1,-1,-4]`, running the *unmodified* `sum < 0 → l++`, `sum > 0 → r--` logic:

```text
[]
```

Still nothing. **Why it fails the same way as Non-overlapping Intervals' descending half-reversal:** `l++` used to mean "move toward a larger value" because the array was ascending; on a descending array, `l++` moves toward a *smaller* value, so "increase the sum by moving `l`" now decreases it. The direction was flipped without re-deriving what each pointer move is supposed to accomplish.

**What survives: sort ascending, then converge — the direction the tutorial's accepted code already uses.**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue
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
					left++
				}
				for left < right && nums[right] == nums[right-1] {
					right--
				}
				left++
				right--
			}
		}
	}
	return out
}
```

Verified: `[[-1 -1 2] [-1 0 1]]` on the same input, both ways round-tripped (ascending sort scrambles input order, but the returned triplets are order-independent by value).

**One-line proof:** with the array sorted ascending, `left++` strictly increases `nums[left]` and `right--` strictly decreases `nums[right]`, so each move strictly changes the sum in the direction the branch needs — the pointer motion is a real search over a monotonic quantity, not a coin flip.

**A separate bug hiding inside the "right idea, wrong detail" zone — duplicate output, not duplicate reasoning.** Even with ascending sort and correct pointer direction, skipping duplicates only on the outer `i` (`if i > 0 && nums[i] == nums[i-1]`) and not on `left`/`right` after a match still produces repeated triplets:

```go
// same as threeSum above, but the two duplicate-skip `for` loops after
// `out = append(...)` are removed
```

Counterexample (verified — actual program output): `nums = [-2,0,0,2,2]`. Outer-only dedup:

```text
[[-2 0 2] [-2 0 2]]
```

Full dedup (both inner loops present):

```text
[[-2 0 2]]
```

**Why:** there are two `0`s and two `2`s in the array; after the pointers land on `(left=1, right=3)` → triplet `[-2,0,2]`, advancing to `(left=2, right=4)` finds the *identical* value pair (`0`, `2` again, just the other copies) and records the same triplet a second time. This isn't the sort-direction bug recurring — the direction and the match-finding are both already correct here — it's a separate omission: a converging search that records a match has to explicitly walk `left` and `right` past every remaining duplicate of the value it just used, or it will rediscover the same match from the next copy over.

**Remaining implementation details:**

- **The early `break` on `nums[i] > 0` is an optimization, not a correctness requirement** — once the smallest remaining value is already positive, no triplet from this `i` onward can sum to zero, but omitting it (using `continue` instead) would still produce correct, just slower, output. Worth distinguishing a real correctness fix from a prune.
- **Domain.** The `sum < target → move toward larger` logic never uses non-negativity or distinctness, only relative order — `nums` containing negatives (as in every example above) is precisely what the technique is built for, not an edge case bolted on.

**Patterns surfaced:** P8 (no-sort two-pointer template, borrowed mechanics without the sortedness precondition — the same shape as Boats to Save People's unsorted-extremes attempt), P3 (descending sort with unmodified comparison logic — the same shape as Non-overlapping Intervals' descending half-reversal). The duplicate-output bug above is a related but distinct failure — not a tie-break-safety question (P7), since both attempts here are already order-correct; it's a bookkeeping gap in what a match's own bookkeeping has to consume before continuing.

---

## Beat 4 — Two Speeds, One Guard, One Meeting Point

### Linked List Cycle ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/)) and Cycle II ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle-ii/))

Detect whether a singly linked list has a cycle; the harder follow-up asks for the node where the cycle begins.

**Attempt 1 — track "seen" values in a set, report a cycle the moment a value repeats.** A hashset of visited nodes is the standard O(n)-space baseline (and it's correct) — but a candidate reaching for "have I seen this before" sometimes keys the set by the node's *value* instead of the node itself, especially in a language where comparing struct values feels more natural than comparing pointers/references.

```go
func hasCycleByValue(head *Node) bool {
	seen := map[int]bool{}
	for cur := head; cur != nil; cur = cur.Next {
		if seen[cur.Val] {
			return true
		}
		seen[cur.Val] = true
	}
	return false
}
```

Counterexample (verified — actual program output): `1 -> 2 -> 2 -> 3 -> nil` — no cycle, but the value `2` occurs twice.

```text
by value (should be false): true
by identity (correctly false): false
```

**Why it fails:** the problem is about *structural* revisitation — walking onto a node you've already stood on — not about *value* repetition, which lists are entirely allowed to have without any cycle at all. Keying the seen-set by value silently assumes values are unique identifiers for nodes, an assumption the problem never makes and duplicate-value test data breaks immediately.

**What survives (O(n) space): key the seen-set by node identity, not value** — or better, the O(1)-space route the problem is really asking for:

```go
func hasCycle(head *Node) bool {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
		if slow == fast {
			return true
		}
	}
	return false
}
```

Verified: `false` on the same duplicate-value, no-cycle list, and `false` on an even-length cycle-free list `1->2->3->4->nil` too.

**One-line proof:** if there's no cycle, `fast` (moving 2 steps per iteration) reaches `nil` first and the loop simply ends; if there is a cycle of length `C`, once both pointers are inside it `fast` closes the gap to `slow` by exactly 1 node per iteration, so they collide within at most `C` iterations — comparing `slow == fast` is a pointer/reference comparison, which is exactly why value-collisions elsewhere in the list can never fool it.

**The implementation detail that isn't about the algorithm's idea at all — it's about operator evaluation order.** The loop guard has two parts, and their order is not stylistic:

```go
for fast != nil && fast.Next != nil {   // correct order
```

Counterexample (verified — actual program output), flipping the two operands with the same list `1->2->3->4->nil`:

```go
for fast.Next != nil && fast != nil {   // wrong order
```

produces a **panic**: `runtime error: invalid memory address or nil pointer dereference`. Tracing why: on this exact list, `fast` becomes `nil` after the second `fast = fast.Next.Next` step (an even-length list makes `fast` land exactly on `nil`, not merely `fast.Next`). The next loop check evaluates `fast.Next` *first* under the flipped order — but `fast` is already `nil` at that point, so dereferencing `.Next` on it crashes before the second half of the condition (`fast != nil`, which would have correctly been `false` and stopped the loop safely) ever gets the chance to run. `&&` short-circuits left to right; the operand whose truth makes the other one *safe* has to be the left one.

**Extension — finding the cycle's start (LC 142), and why resetting to `head` works.** Once `slow == fast` inside the cycle, resetting `slow` to `head` and advancing both pointers one step at a time makes them meet again exactly at the cycle's entry node. Let `L` = distance from `head` to the entry, `C` = cycle length, `k` = distance from the entry to the collision point. At collision: `slow` has traveled `L + k`; `fast` has traveled `2(L+k)`, which also equals `L + k + nC` for some integer `n` (the extra laps). Subtracting gives `L = nC - k` — so walking `L` more steps from the entry (which is `nC - k` steps around the cycle) lands back on the entry exactly, and that's also exactly how many steps the reset `slow` needs to reach the entry from `head`. Both walks are `L` steps long by construction; they're guaranteed to land on the same node.

**Remaining implementation details:**

- **`fast.Next.Next` needs `fast.Next` confirmed non-nil first, every single iteration** — not just once before the loop. The loop condition re-checks both parts on every pass specifically because `fast`'s nil-ness changes every iteration as it races ahead.
- **Domain.** Nothing about this proof depends on the values stored in the nodes at all — only on the *graph structure* the `Next` pointers form. That's precisely why value-based detection (Attempt 1) is solving a different, easier-to-fool problem than the one actually being asked.

**Patterns surfaced:** P6 (domain-assumption creep — assuming node values are unique stand-ins for node identity), P22 (new — short-circuit operand order matters when one operand's validity gates the other's safety; see `pitfall-patterns.md`).

---

## Beat 5 — A Fixed Gap Is Not The Same As A Fixed Count

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end of a singly linked list, in one pass.

**Attempt 1 — two passes: count the length `L`, then walk to node `L - n`.** Correct, and worth establishing first since it defines what "the answer" means before any one-pass cleverness gets checked against it. The reason to improve on it is purely the "in one pass" constraint, not a correctness problem with the two-pass version.

**Attempt 2 — one pass, fixed gap of `n` between a lead and trail pointer.** The natural translation of "the node `n` from the end" into a gap is: advance a lead pointer `n` steps ahead, then walk both together until the lead falls off the end — trail should now be sitting on the target.

```go
func removeNthWrongGap(head *Node, n int) *Node {
	dummy := &Node{Next: head}
	lead, trail := dummy, dummy
	for i := 0; i < n; i++ { // gap of n
		lead = lead.Next
	}
	for lead != nil {
		lead = lead.Next
		trail = trail.Next
	}
	trail.Next = trail.Next.Next
	return dummy.Next
}
```

Counterexample (verified — actual program output): list `[1,2,3,4,5]`, `n=2` (remove the 2nd-from-end, which is `4`; expected result `[1,2,3,5]`).

```text
correct, remove 2nd-from-end of [1..5]: [1 2 3 5]
wrong gap, same input:                  [1 2 3 4]
```

The wrong-gap version removes `5` (the last node) instead of `4`. **Why:** with a gap of exactly `n`, by the time `lead` reaches `nil`, `trail` has only been walked `n` steps behind where the *last* node is, not `n` steps behind where the *target* node is — the gap needs to be `n+1` so that `trail` ends on the node *before* the one to delete, one further back than a plain "count `n` from the end" reading suggests, because deletion works by rewriting a predecessor's `.Next`, and the predecessor of the target is one node earlier than the target itself.

**What survives: a gap of `n+1`.**

```go
func removeNthFromEnd(head *Node, n int) *Node {
	dummy := &Node{Next: head}
	lead, trail := dummy, dummy
	for i := 0; i < n+1; i++ {
		lead = lead.Next
	}
	for lead != nil {
		lead = lead.Next
		trail = trail.Next
	}
	trail.Next = trail.Next.Next
	return dummy.Next
}
```

Verified: `[1 2 3 5]` on the same input.

**One-line proof:** after the initial advance, `lead` is exactly `n+1` nodes ahead of `trail`; walking both together preserves that gap, so when `lead` reaches `nil` (one past the last node), `trail` is exactly `n+1` nodes back from "one past the end" — which is precisely the predecessor of the `n`th node from the end.

**A second, independent decision hiding in the same problem: why the dummy node isn't optional.** Removing the head itself (`n` equal to the list's length) is the case that exposes it. Deletion works by mutating `trail.Next`, which can only ever remove `trail`'s *successor* — never the node `trail` is sitting on. Without a dummy, `trail` starts at `head`, so there is no way to ever position `trail` one before the head; the very first node in the list has no predecessor a pointer can stand on.

Counterexample (verified — actual program output): list `[1,2,3]`, `n=3` (remove the head, `1`; expected `[2,3]`), using a no-dummy version that omits the explicit "target is the head" special case:

```text
with dummy, remove head (n=3) of [1,2,3]:  [2 3]
no dummy, WITH explicit head guard:        [2 3]
no dummy, WITHOUT the guard:               [1 3]
```

Without the guard, the no-dummy version deletes `2` instead of `1` — `trail` never advances (the loop that's supposed to move it together with `lead` exits immediately, since `lead` already hit `nil`), so `trail.Next = trail.Next.Next` fires from `head`, deleting `head`'s successor instead of `head` itself. A dummy node sidesteps the whole special case: with `dummy.Next = head`, the node "before the head" always exists, so `trail` can always land on a real predecessor regardless of whether the target is the head, the tail, or anywhere in between.

**Remaining implementation details:**

- **The two "off-by-one" bugs in this problem are not the same bug.** Attempt 2's gap-size mistake and the missing-dummy mistake both manifest as "deletes the wrong node," but they're independent: gap size determines *how far back* `trail` ends up; the dummy determines whether `trail` has anywhere valid to stand *at all* when the target is the head. Fixing one without the other still fails on the boundary the other one guards.
- **Domain.** `1 <= n <= length of list` is the guaranteed range on LeetCode; the gap-of-`n+1` walk relies on `lead` reaching exactly `nil` (not overshooting) within that range, which only holds because `n` is guaranteed not to exceed the list length.

**Patterns surfaced:** none of the existing catalog entries are a clean fit for either bug here — the gap-size mistake is a one-off arithmetic slip specific to this problem's "node before the target" requirement, and the missing-dummy issue is closely related to P5's "boundary convention" shape (restating what "remove" requires from this problem's own definition) without being a strict match. Left untagged rather than stretched into an existing entry.

---

## 6. Interview Script: The Fork Checklist

Five forks, one question each, asked *before* writing the pointer-update line:

1. **Merge Sorted Array (write direction):** does my destination overlap a source, and if so, which direction keeps every write permanently behind every read it could otherwise clobber?
2. **Sort Colors (swap provenance):** after this swap, do I already know what value just landed at my pointer, or did it arrive from territory I haven't examined yet?
3. **3Sum (precondition + duplicate ownership):** is the array actually sorted in the direction my comparison logic assumes — and separately, after recording a match, have I walked every pointer past every duplicate of the value it just used?
4. **Linked List Cycle (evaluation order + identity):** in a compound boundary check, which operand's truth is a precondition for the other's safety — and am I comparing the thing the problem actually means (structural identity), not a proxy for it (value)?
5. **Remove Nth From End (gap width + anchor existence):** is my gap sized for "the node before the target," not just "the target" — and does my anchor pointer have somewhere valid to stand even when the target is the very first node?

None of these are answered by recognizing "this is a two-pointer problem." Each is answered by re-deriving, for *this* problem's own read/write roles and directions, what a pointer move is actually allowed to assume about the pointer it's about to catch up to, swap with, or delete around.

# Decision Archaeology: Two Pointers, Beat By Beat

Companion to `two-pointers.md`. That note teaches the accepted skeleton for each shape — converging, read/write, three-way partition, two sequences, fast/slow — and names the pitfall in one line at the end of each section. This note plays the candidate arriving there anyway: the move that looks like a harmless variant of the taught skeleton, the verified input that breaks it, and what the skeleton actually depends on that the variant silently dropped. Same method as `decision-archaeology.md`, same shared catalog in `pitfall-patterns.md` — a shape only earns a new tag there once it has shown up more than once, on this tutorial or an earlier one; where a wrong turn below matches a pattern the greedy or monotonic-stack dissections already found, that's noted explicitly, because a pitfall that resurfaces in a third, structurally unrelated tutorial is exactly the signal the catalog exists to catch.

Every counterexample below was run against a reference implementation in Python before being written down.

---

## Beat 1 — Duplicate Ownership Is Not Automatic

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets that sum to zero.

**Attempt 1 — record a match, advance both pointers, skip the duplicate-skip.** The converging kernel from Two Sum II already handles `sum == target` by returning immediately; 3Sum's inner loop has to keep going instead of returning, so the natural first draft is "append the triplet, then do exactly what Two Sum II would have done next" — advance `left` and `right` by one and continue. Nothing about the match condition itself hints that more bookkeeping is needed.

Counterexample (verified): `nums = [-2, 0, 0, 2, 2]`. Sorted, the outer loop fixes `i = 0` (`nums[i] = -2`, and it is the first occurrence so the outer dedup does not skip it). Inner pointers start at `left = 1` (`0`), `right = 4` (`2`): sum is `0`, a match — the triplet `(-2, 0, 2)` is recorded, and `left`/`right` step to `2` and `3`. Both of those are also `0` and `2` respectively, so the *same* sum triggers *again*: `(-2, 0, 2)` is recorded a second time. The correct output has this triplet exactly once; the no-skip version reports it twice, and a caller who only guards against the outer loop's duplicate `i` never sees a reason to suspect the inner loop of the same defect.

**Why it's tempting and wrong:** the outer loop's `nums[i] == nums[i-1]` guard looks like it already "handles duplicates" for the problem, so a candidate who wrote that guard first can reasonably believe the duplicate question is closed. But the outer guard only stops the *same fixed element* from re-running the entire inner search; it says nothing about the inner pointers re-finding the identical pair of values inside a single run of that search, which is exactly what a run of equal values at `left` or `right` produces.

**What survives: after recording a match, walk each pointer past every value equal to the one it just used, before the normal single-step advance.**

```go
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
```

**Attempt 2 — carry the `nums[i] > 0` early break into a nonzero-target variant (3Sum Closest, LeetCode 16).** The break is correct and load-bearing for 3Sum itself: once the smallest remaining value is already positive, no triplet drawn from it and two larger values can reach `0`. 3Sum Closest reuses the identical converging kernel — same sort, same inner loop, same shape of code — so carrying the same break line across along with everything else looks like plain code reuse, not a new decision.

Counterexample (verified): `nums = [1, 2, 3, 4]`, `target = 100`. Every value is positive, so `nums[0] > 0` is true on the very first iteration of the outer loop and the break fires before a single triplet has been examined — the function returns whatever sentinel `best` was initialized to (here, unset/`nil`), never having looked at any of the four actual triplets. The true closest sum, confirmed by checking all four possible triplets by hand, is `2 + 3 + 4 = 9`. The break's correctness was never about "positive values can't be useful" in general — it specifically encoded "no triplet can reach exactly `0` once the smallest available value already exceeds it," a fact that has no equivalent when the goal is *closest*, not *exact*, and there is no target-crossing condition to break on at all.

**Remaining implementation details:**

- **The inner kernel's `sum < 0` / `sum > 0` branches are themselves a direct relabeling of Two Sum II's `sum < target` / `sum > target`**, correct because 3Sum's target is fixed at `0` — worth restating explicitly, the same discipline as re-deriving a boundary from the current problem's own statement rather than assuming a lookalike problem's convention still applies.
- **Sorting first is what makes the outer-loop dedup (`nums[i] == nums[i-1]`) a single equality check** instead of a hash-based duplicate scan; without the initial sort, "is this the second time I've fixed this value" would need its own bookkeeping.
- **Domain.** The exchange logic never inspects sign beyond the target-zero break itself — negative, positive, and mixed values all sort and compare the same way; the fragile part is specifically the break condition's dependency on the target being exactly `0`, not the converging comparisons around it.

**Patterns surfaced:** P14 (a second instance, now on kSum instead of a monotonic-stack ownership sum — recording a match without walking past every value tied with it lets the same triplet be claimed by more than one adjacent pointer position, exactly the "exact ownership needs asymmetric handling of ties" shape, just realized as a skip-forward instead of a strict/non-strict boundary), P6 (the `nums[i] > 0` break is a domain assumption — target is `0` — imported verbatim into a variant, 3Sum Closest, where that assumption never held).

---

## Beat 2 — Two Swaps That Look Alike, One Safe To Skip Past

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place in one pass (Dutch national flag partition).

**Attempt 1 — advance `mid` after every swap, case `0` and case `2` treated identically.** The loop body already has one clear rule for case `0` — swap, then step `mid` forward, because the region just vacated is finalized. Case `2` is also a swap. Two branches that both execute `swap-then-something` read as the same shape, and the "something" that worked for case `0` (advance `mid`) is the nearest available answer for case `2` too, especially before the three-region invariant has been fully internalized.

Counterexample (verified): `nums = [1, 2, 0]`. Correct trace: `mid` sees `1` (case 1, `mid++`), then sees `2` at index 1 (case 2, swap with `high=2` giving `[1,0,2]`, `high` becomes `1`, `mid` stays at `1`), then sees `0` at index 1 (case 0, swap with `low=0` giving `[0,1,2]`, both `low` and `mid` advance to `1`/`2`); loop ends (`mid=2 > high=1`) with the array correctly sorted. The wrong version, advancing `mid` on the case-`2` swap too, does the same first two steps but then also bumps `mid` to `2` right after the case-`2` swap — skipping past index `1`, whose value is now `0`, before it has ever been classified. Loop ends immediately (`mid=2 > high=1`) with the array left at `[1, 0, 2]`: still unsorted, and nothing about the loop's own termination condition flags it. A 2,000-trial randomized check against the correct partition (arrays up to length 8, values in `{0,1,2}`) found 517 mismatches — this is not a rare edge case, it is wrong on roughly a quarter of random inputs.

**Why it's wrong, not just "off by one":** the value that lands at `mid` after a case-`0` swap came from `nums[low]`, and everything at or before `low` was already known to be `1`s (that's the loop invariant) — so the incoming value is *known*, and stepping past it is safe. The value that lands at `mid` after a case-`2` swap came from `nums[high]`, which was sitting in the *unclassified* region a moment ago — the swap tells you nothing about what it is. Advancing `mid` there discards a value the algorithm has not yet looked at, which is exactly the information the next loop iteration needs.

**What survives: step `mid` only when the incoming value is already known — case `0` — and re-examine `mid` after case `2` instead.**

```go
case 0:
	nums[low], nums[mid] = nums[mid], nums[low]
	low++
	mid++
case 2:
	nums[mid], nums[high] = nums[high], nums[mid]
	high--
	// mid does NOT advance: the swapped-in value from nums[high] is unclassified
```

**Remaining implementation details:**

- **The invariant table is the actual proof, not decoration.** `nums[0:low]` is finalized `0`s, `nums[low:mid]` is finalized `1`s, `nums[mid:high+1]` is unknown, `nums[high+1:]` is finalized `2`s. Every branch has to be checked against "does this preserve exactly these four regions," not against "does this look like the same shape as the branch above it."
- **`mid <= high`, not `mid < high`, as the loop condition.** The unknown region is `[mid, high]` inclusive on both ends; stopping one early (`mid < high`) leaves the value at `high` unclassified when the loop exits, silently.
- **Domain.** The partition only ever compares against the literal values `0`, `1`, `2`; a variant with an arbitrary pivot value generalizes cleanly (this is the "partition around a pivot" variant the tutorial names), but the same asymmetry — swap-in-from-known-region advances, swap-in-from-unknown-region doesn't — has to be re-derived for whichever two regions are swapping, not assumed to carry over by shape alone.

**Patterns surfaced:** P3 (a new instance of the same mechanism as Queue Reconstruction's ascending-sort mistake and the monotonic-stack notes' half-reversals: two branches that are syntactically parallel — both are "swap, then advance a pointer" — are copied into looking identical without re-deriving that the swapped-in value's provenance, and therefore whether advancing past it is safe, differs between them).

---

## Beat 3 — Write Where You've Already Read

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has length `m + n`, with only the first `m` positions holding real data and the rest zero-padded. Merge `nums2` (length `n`) into `nums1` in place, in sorted order.

**Attempt 1 — merge front to back, the direction every earlier "merge two sorted things" problem trains.** Merging two sorted sequences by comparing their fronts and taking the smaller is the standard merge-step from mergesort, and it reads left to right everywhere it's taught. `nums1` already has slack at the back for the extra `n` elements, so it's natural to assume that slack is just "room to grow into" and merge into `nums1` starting at index `0`, same as any other merge.

Counterexample (verified): `nums1 = [1, 2, 3, 0, 0, 0]` (`m = 3`), `nums2 = [2, 5, 6]` (`n = 3`). Correct merged result is `[1, 2, 2, 3, 5, 6]`. Walking front to back with write cursor `w` starting at `0`: `w=0` writes `nums1[0]=1` (no-op, `nums1`-pointer advances to index `1`); `w=1` compares `nums1[1]=2` vs `nums2[0]=2`, ties go to `nums1`, writes `nums1[1]=2` (no-op, `nums1`-pointer advances to index `2`); `w=2` compares `nums1[2]=3` vs `nums2[0]=2` — `nums2` is smaller, so it writes `nums1[2] = 2`. But `nums1[2]` still held the real value `3`, which the `nums1`-side pointer has not read yet — that `3` is gone the instant the write lands. The next comparison reads `nums1[2]`, now `2` instead of the original `3`, against `nums2[1]=5`, and the corrupted value propagates forward. Final result: `[1, 2, 2, 2, 5, 6]` — the `3` never appears anywhere in the output, silently replaced by a duplicated `2`.

**Why it's wrong, precisely:** in a normal mergesort merge, the two input sequences and the output buffer are three separate arrays, so a write can never clobber an unread input. Here, one of the "inputs" (`nums1`'s own first `m` elements) and the output buffer are the *same array*. Writing front to back means the write cursor is always operating on or ahead of the read cursor for `nums1`, and the moment the write cursor reaches an index the read cursor hasn't passed yet, it overwrites data the algorithm still needs.

**What survives: merge from the back**, so the write cursor only ever lands on positions both read cursors have already passed:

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

Because `w` starts at the very last index and only ever writes to positions `>= i` and `>= j`'s corresponding shifted position, and both `i` and `w` (or `j` and `w`) only move toward each other from the trailing end, a write at `w` can only ever land on a slot at or beyond where the largest unread element could still be — never on one still holding data either pointer hasn't visited.

**Attempt 2 — having fixed the direction, assume the two post-loop drains are symmetric and skip whichever one seems non-essential.** The main loop stops the instant either `i` or `j` runs out. Skipping the trailing `for j >= 0 { ... }` cleanup looks like a safe simplification precisely *because* the mirror case — `nums1` running out first — genuinely needs no cleanup at all, and the two cases look like they should be interchangeable: "the loop already placed everything; whatever's left over must already be fine."

Counterexample (verified): `nums1 = [4, 5, 6, 0, 0, 0]` (`m = 3`), `nums2 = [1, 2, 3]` (`n = 3`). Correct merged result is `[1, 2, 3, 4, 5, 6]`. The main loop always finds `nums1[i] > nums2[j]` (every real `nums1` value is larger than every `nums2` value here), so it drains `i` from `2` down to `-1`, writing `6, 5, 4` into positions `5, 4, 3` — and stops there, with `j` still at `2` (all three of `nums2`'s elements unplaced) because the loop condition `i >= 0 && j >= 0` fails once `i` hits `-1`. Without the trailing `j`-drain, the array is left as `[4, 5, 6, 4, 5, 6]` — positions `0`–`2` were never touched by anything, and still hold the original `4, 5, 6` instead of `nums2`'s `1, 2, 3`.

**Why the two cases are not actually symmetric, even though the code that stops the loop is.** When `j` exhausts first (all of `nums2` placed), whatever remains at the front of `nums1` — indices `0` through `i` — is *already sitting in its final, correct position*: those are the smallest surviving values, they were never moved, and they belong at the front. Nothing needs to happen. When `i` exhausts first (all of `nums1`'s real values placed), the remaining `nums2` elements have never been written anywhere — they still only exist in the `nums2` array, and the corresponding front slots of `nums1` are the same stale zero-padding (or worse, an already-overwritten value) they started with. "The loop already placed everything" is true for one exhausted side and false for the other, and nothing in the loop's termination condition distinguishes which case just happened.

**Remaining implementation details:**

- **No `i`-drain is needed, and adding one would be harmless but dead code** — worth confirming this rather than assuming symmetry demands a matching loop; the comment in the accepted code (`// no need to drain i`) is a claim about the *invariant*, not a stylistic omission.
- **Boundary — `nums1[i] > nums2[j]` vs `>=`.** On a tie, the code above takes from `nums1`. Verified safe either way: two equal values are interchangeable in the final sorted order regardless of which array contributed which copy.
- **Domain.** `m` and `n` are guaranteed non-negative by the problem, and `m = 0` (nothing real in `nums1` yet) degenerates cleanly — the main loop never executes (`i` starts at `-1`), and the `j`-drain alone copies all of `nums2` across, which is exactly correct.

**Patterns surfaced:** P16 (new — see `pitfall-patterns.md`: an in-place transformation that reads and writes the same buffer is only safe if the write cursor can never reach a position the read cursor hasn't already passed; merging front to back violates this immediately, while merging from the back is safe by construction), P3 (the asymmetric-drain mistake is the same "carried state, not re-derived for the changed branch" shape as Sort Colors and Queue Reconstruction: the two post-loop cases look identical at the code level — "a pointer ran out" — but only one of them corresponds to an invariant that makes cleanup unnecessary).

---

## Beat 4 — The Gap Has To Include The Node You're About To Delete

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end of a singly linked list, in one pass.

**Attempt 1 — open a gap of exactly `n` nodes between the two pointers.** The problem asks for the node that is `n` positions from the end, so a gap of `n` between a leading and trailing pointer reads as the literal translation: when `lead` finishes, `trail` should be sitting `n` nodes behind it, which sounds like "at the target node."

Counterexample (verified): list `1 -> 2 -> 3 -> 4 -> 5`, `n = 2` (remove the 2nd-from-end, which is `4`; correct result `1 -> 2 -> 3 -> 5`). With a dummy node and a gap of `n = 2` (advance `lead` twice before starting the joint walk), both pointers walk together until `lead` runs off the end; `trail` ends up pointing at the node *before* the one that should be removed only when the gap is `n + 1`, not `n`. Traced with gap `n`: `trail` ends up one node too far forward, and `trail.next.next` splices out `5` instead of `4` — the result is `1 -> 2 -> 3 -> 4`, the wrong node removed, silently: the list is still a valid, correctly-shaped linked list, just missing the wrong element.

**Why the `+1` is required, not a stylistic buffer:** the operation is `trail.next = trail.next.next`, which needs `trail` to stop at the node *before* the target, not at the target itself — the classic "predecessor pointer" requirement for singly linked list deletion, where you can't look backward once you've arrived. Advancing `lead` by `n` positions before the joint walk begins puts `lead` exactly `n` nodes ahead of `trail` for the rest of the walk; when `lead` reaches the true end (`nil`), `trail` is `n` nodes behind the end, which is the target node itself, not its predecessor. The extra `+1` is what shifts `trail`'s final resting place one step earlier, onto the predecessor.

**What survives: advance the leading pointer `n + 1` times before starting the joint walk**, using a dummy node ahead of the real head:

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

**Attempt 2 — skip the dummy node, since it never seems to hold real data.** The dummy only exists, at first glance, to give `trail` somewhere to start; a candidate who hasn't yet hit the case where the node to remove *is* the head can reasonably conclude it's unnecessary bookkeeping and start both pointers at the real `head` instead.

Counterexample (verified): list `1 -> 2 -> 3`, `n = 3` (remove the 3rd-from-end — that's the head, `1`; correct result `2 -> 3`). Without a dummy, and without adding back a special case for "the target is the head," the mechanically transplanted version (`lead`/`trail` both start at `head`, `lead` advances `n + 1 = 4` times before the joint walk) runs off the end of a 3-node list while still trying to call `.next` on it — it raises immediately (`AttributeError: 'NoneType' object has no attribute 'next'` in a direct Python port of the same logic; a nil-pointer dereference in Go). The dummy isn't there to hold data; it's there so that "the node before the target" always exists as a real, addressable node, even when the target is the head and there would otherwise be no predecessor at all.

**Remaining implementation details:**

- **`lead` walking `n + 1` steps past the dummy can itself run past the end of the list if `n` exceeds the list's length** — the loop guards this only if the caller respects the problem's own constraint (`n` is guaranteed valid, `1 <= n <= length`); nothing in the code checks it, the same unstated-precondition shape as trusting a problem's own guarantees elsewhere in this catalog.
- **Domain — single-node list, `n = 1`.** `1 -> nil`, `n = 1`: `lead` advances twice from `dummy` (past the one real node and past `nil`... this requires the loop to tolerate `lead` becoming `nil` mid-advance only if `n+1 <= length+1`, which holds here since `n=1, length=1`); `trail` never moves off `dummy`, and `dummy.next.next` correctly becomes `nil`, returning an empty list. Worth tracing by hand once rather than assuming the general case covers it.

**Patterns surfaced:** P5 (the gap-of-`n`-vs-`n+1` boundary is a silent, crash-free wrong answer — the returned list is well-formed, just missing the wrong node, exactly the "boundary copied without re-deriving from what the pointer actually needs to point at" shape cataloged elsewhere), and a second, distinct failure mode worth naming precisely because it's the *loud* counterpart: dropping the dummy node removes a base case (a predecessor for the head) rather than shifting a boundary, and the failure is a crash, not a silently wrong list — the same loud/silent distinction P5's own entry already flags as worth telling apart.

---

*This note covers Two Sum II's converging kernel reused and modified for 3Sum, Sort Colors' three-way partition, Merge Sorted Array's back-to-front merge, and Remove Nth Node From End's fixed-gap fast/slow walk, from `two-pointers.md`. The new shape surfaced here (P16) is recorded in `pitfall-patterns.md` alongside the greedy and monotonic-stack/queue patterns — the catalog is shared across every tutorial this series ever covers, on purpose: a pitfall doesn't care which problem statement it shows up in next.*

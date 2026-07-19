# Decision Archaeology: Two Pointers, Roads Not Taken

Companion to `two-pointers.md`, in the same spirit as `decision-archaeology.md` (the greedy tutorial's dissection note). That note simulates the candidate arriving at each accepted two-pointer solution — the first instinct, why it's attractive, the counterexample that kills it, and what's left once the wrong turns are ruled out.

Two problems from `two-pointers.md` are skipped here because `decision-archaeology.md` Beat 4 already dissected them in full (Container With Most Water, Boats to Save People — both verified two-pointer counterexamples live there): this note picks up everywhere else the tutorial goes — height-bounded problems beyond a single container, kSum, three-way partition, merging two sequences in place, and fast/slow pointers on linked lists. Every counterexample below was run, not guessed; see `/tmp` scratch scripts referenced implicitly by "verified."

This note follows the same dissection method as its companion (see `decision-archaeology.md` §0) and tags reusable shapes against the same `pitfall-patterns.md` catalog — reusing a `P#` when the shape matches, proposing the next free number when it doesn't.

---

## Advance The Shorter Wall, Continued

### Trapping Rain Water ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/))

Given non-negative heights, compute the total water trapped after rain. The water sitting above any single slab rises to `min(leftMax, rightMax) - height[i]`, where `leftMax`/`rightMax` are the tallest bars to the left/right of that slab (inclusive).

This problem sits right next to Container With Most Water in the tutorial and shares its converging skeleton, which makes it a natural place for a candidate who just solved Container to reuse *pieces* of that solution without re-deriving what each piece now has to mean.

**Attempt 1 — track a single running `leftMax` in one left-to-right pass, and use it alone.** Container With Most Water is a converging two-pointer problem with no per-slab bookkeeping at all; the natural first instinct here, especially if you haven't yet reached for two pointers, is "sweep once, remember the tallest bar seen so far, and every slab's water is `leftMax - height[i]`." It feels complete because you *are* tracking a max, and the problem statement's own framing ("look left, note the tallest bar") makes `leftMax` sound like the whole answer.

Counterexample (verified): `heights = [5,1,6,1,1,1,2]`. The full two-boundary computation (`min(leftMax[i], rightMax[i]) - height[i]` at every index) gives **7**, confirmed by brute force. The `leftMax`-only pass gives **23** — more than triple. The mechanism: indices 3–5 (height 1) sit between a tall wall on the left (`leftMax = 6`) and a much shorter wall on the right (everything from index 2 onward tops out at 2, so `rightMax = 2` there). The true water level is capped by the *shorter* of the two boundaries, `min(6, 2) = 2`, not by `leftMax = 6` alone. A left-to-right-only pass has no way to know the right side ever gets short again — it just keeps crediting water up to whatever the left wall promised, indefinitely.

**Why the instinct is wrong, precisely:** whether a slab can hold water is a *bidirectional* constraint — it depends on the nearest sufficient wall on both sides, and a single-direction scan can only certify the half of that constraint whose direction matches the scan. This is the identical shape as Candy's left-to-right-only pass missing the right-neighbor rule, just on a numeric bound instead of a numeric increment.

**Attempt 2 — get the two-boundary logic right, but decide which pointer to move by comparing the running maxes instead of the live heights.** Once you know you need both `leftMax` and `rightMax`, and you're trying to collapse the two-array version into a single converging pass, "move whichever side has the smaller *running max* so far" looks like a direct generalization of "move whichever side has the smaller *current wall*" — after all, `leftMax`/`rightMax` are supposed to be the more informed version of the same idea.

Counterexample (verified): `heights = [4,2,3]`. The correct pass compares live heights (`heights[left]=4` vs `heights[right]=3`) and moves `right` first, finalizing one unit of water at index 1 (`min(leftMax=4, rightMax=3) - 2 = 1`), total **1**. Comparing running maxes instead — both start at `0`, tied — moves `left` first (arbitrary tie-break), setting `leftMax = 4` without ever having looked at the right side. By the time `right` finally gets processed, the pass has already advanced past the one slab that needed water, and the running total is **0**. The true trapped amount, brute-forced, is 1 — the buggy version misses it entirely.

**Why this is a different mistake from Attempt 1, not a restatement of it:** the two-boundary bookkeeping is fully present and correct here; what breaks is *which quantity licenses a move*. The exchange argument in the tutorial (`heights[left] < heights[right]` implies `rightMax >= heights[right] > heights[left]`, so the water level at `left` is already pinned) is stated in terms of the *live* height at the pointer, not the *running max accumulated so far* — and early in the pass, the running maxes are still `0` or otherwise lagging behind their true final values, so comparing them tells you nothing about which side is actually the bottleneck yet.

**What survives: converging pointers, comparing live heights to decide the move, running maxes only to finalize water at the moving side.**

```go
func trap(heights []int) int {
	left, right := 0, len(heights)-1
	leftMax, rightMax := 0, 0
	total := 0
	for left < right {
		if heights[left] < heights[right] {
			if heights[left] >= leftMax {
				leftMax = heights[left]
			} else {
				total += leftMax - heights[left]
			}
			left++
		} else {
			if heights[right] >= rightMax {
				rightMax = heights[right]
			} else {
				total += rightMax - heights[right]
			}
			right--
		}
	}
	return total
}
```

**One-line proof (from the tutorial):** whichever side currently has the smaller *live* height has its water level already pinned to its own running max — the taller side's eventual max, whatever it turns out to be, can only exceed the shorter live height, so it can never lower the bound — which is exactly why the comparison has to be on live heights, not on running maxes that haven't caught up yet.

**Remaining implementation details:**

- **Both wrong attempts are silent, not loud.** Neither crashes or returns an obviously-impossible number; `23` and `0` are both plausible-looking nonnegative integers. Nothing in the code flags either failure — only a brute-force cross-check does.
- **Single-boundary degenerate case.** A monotonically non-decreasing or non-increasing height array traps zero water either way; verified `[1,2,3,4,5]` and `[5,4,3,2,1]` both return `0` from the correct pass, with the loop simply advancing one side to completion without ever crediting water — no special case needed.
- **Contrast with the monotonic-stack solution** (already drawn out in the tutorial itself, `two-pointers.md` §2): that approach fills *horizontal slabs* bounded by the nearest taller wall, closing each slab only once a taller wall arrives on the right. The two-pointer version fills *vertical columns* bounded by the farthest running max, finalizing one column per visit. Both are correct; conflating "nearest taller wall" with "farthest running max" mid-derivation is a good way to end up with neither proof.

**Patterns surfaced:** P10 (a one-directional pass — `leftMax` alone — cannot certify the bidirectional "shorter of two boundaries" constraint; new instance alongside Candy and Partition Labels, this time on a max/min bound rather than an increment or a segment cut). P13 (new — see `pitfall-patterns.md`: comparing an accumulated running summary instead of the live value the proof is actually stated in terms of).

---

## Fix One, Converge The Other Two

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets from `nums` that sum to zero. The tutorial's accepted solution sorts, fixes an outer index `i`, and runs the converging two-pointer kernel from Two Sum II on the remainder — with two extra pieces bolted on: an outer duplicate skip and an early-termination break.

Both extra pieces are easy to under-implement in a way that still compiles, still runs, and still passes several test cases.

**Attempt 1 — skip duplicates only inside the two-pointer scan, not at the outer fixed index.** The tutorial's inner kernel already advances `left`/`right` past equal neighbors after recording a match; once that's in place, it's a reasonable (and wrong) inference that duplicates are "handled," since the phrase "skip duplicates" has already been implemented once in the function.

Counterexample (verified): `nums = [-1,-1,0,1]` (already sorted). With the outer skip in place, the correct output is a single triplet, `[(-1, 0, 1)]`. Remove only the outer `if i > 0 && nums[i] == nums[i-1] { continue }` line, keeping the inner skip logic byte-for-byte identical: the outer loop runs the *entire* inner two-pointer scan once for `i=0` (`nums[0]=-1`) and again for `i=1` (`nums[1]=-1`, the duplicate), and both runs independently discover and record the same triplet `(-1, 0, 1)` — output `[(-1, 0, 1), (-1, 0, 1)]`, a duplicate the inner skip logic never sees, because the inner skip only fires *after* a match inside one scan; it has no visibility into a different scan re-deriving the identical result from a repeated base element.

**Why this is a genuinely separate bug from a missing inner skip:** the inner skip protects against re-recording the *same* triplet found by shifting `left`/`right` past ties within a single scan; the outer skip protects against re-running the *entire scan* from a repeated base value and rediscovering the same triplet a second time. They guard two independent sources of duplication, and fixing one does nothing for the other.

**Attempt 2 — early-terminate on `nums[i] >= 0` instead of `nums[i] > 0`.** The tutorial states the break as "smallest is already positive, no triplet can sum to zero" — and a candidate reconstructing that reasoning from memory, rather than from the exact inequality, can easily round it to "once the base element isn't negative, we're done," since a zero base *feels* like it's already past the interesting region.

Counterexample (verified): `nums = [0,0,0]`. The correct triplet is `(0,0,0)` — the only one, found when `i=0` (`nums[0]=0`, which does **not** satisfy `nums[i] > 0`, so the loop proceeds and the inner scan finds `left=1, right=2` summing to `0`). Flip the break condition to `nums[i] >= 0`: at `i=0`, `nums[0]=0` satisfies `0 >= 0`, and the outer loop exits immediately — zero triplets reported, silently, for an input whose only valid answer requires the base element to be exactly zero.

**What survives: sort, fix `i` with its own duplicate skip, converge with the inner skip, break strictly on `nums[i] > 0`.**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break // smallest is already positive, no triplet can sum to 0
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // duplicate fixed element produces duplicate triplets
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

**Remaining implementation details:**

- **Zero itself is not a stopping condition, only strictly-positive is.** A base element of `0` can still be part of a valid triplet (all zeros, or paired with a positive and a negative that cancel it — though with a zero base the other two must themselves sum to zero). Verified above.
- **The outer skip and inner skip are not interchangeable in *where* they run, but are the same *idea* applied at two loop levels** — worth stating explicitly rather than assuming one implies the other, since "I already wrote a duplicate-skip" is exactly the trap that hides the missing second one.
- **3Sum Closest and 3Sum Smaller (variants named in the tutorial) inherit the outer-skip lesson differently.** 3Sum Closest doesn't need the outer skip at all for correctness (it tracks a single best difference, not a set of triplets, so a duplicate re-derivation just re-computes the same best — harmless, if wasteful); 3Sum Smaller (a count) actively must **not** skip duplicate base values, since each occurrence of a repeated base value contributes its own independent count. Copying the outer skip from plain 3Sum into either variant without re-checking whether *that* variant's objective still tolerates it is its own version of Attempt 1's mistake, aimed at the wrong target.

**Patterns surfaced:** P14 (new — see `pitfall-patterns.md`: a duplicate-skip rule needed independently at two loop levels, with the inner one's presence making the outer one's absence easy to miss). P5 (the `>=0`/`>0` boundary, silently dropping a whole class of valid all-zero-adjacent triplets with no signal of the miss).

---

## Three-Way Partition

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place in one pass. The tutorial names this problem's own trap up front: `mid` advances on a `0` swap but must *not* advance on a `2` swap, and calls the asymmetry "the most common interview slip in this problem." Worth verifying exactly how wrong the symmetric version is, rather than taking that on faith.

**Attempt 1 — advance `mid` on both the `0` case and the `2` case.** Case `0` and case `2` are both "swap and keep moving" in the problem's surface description ("classify the current element and move on"), and the Dutch-flag invariant table in the tutorial lists three regions with `mid` sitting between two of them — it reads as one boundary index that should just keep marching forward once a classification decision has been made, regardless of which one.

Counterexample (verified): `nums = [1,2,0]`. The correct pass: `mid=0`, `nums[0]=1` → case 1, `mid=1`. `mid=1`, `nums[1]=2` → swap with `high`, `nums = [1,0,2]`, `high=1`. `mid=1`, `nums[1]=0` → case 0, swap with `low=0`: `nums = [0,1,2]`, `low=1, mid=2`. Loop ends (`mid=2 > high=1`). Final: `[0,1,2]`, correct. The buggy version, identical except `mid++` also fires on case 2: after the `2`-swap at `mid=1` (`nums = [1,0,2]`, `high=1`), the buggy code *also* advances `mid` to `2` instead of re-examining index 1 — but index 1 now holds a `0` that was just swapped in from the unknown region and has never been classified. The loop ends immediately (`mid=2 > high=1`) having never looked at it. Final array: **`[1,0,2]`** — unsorted, with the misplaced `0` never moved to the front.

**Why the two cases are not actually symmetric:** case `0`'s swap pulls a value from `nums[low]`, and `nums[low]` is inside the already-finalized `1`-region (everything in `[low, mid)` is known to be `1` by the loop's own invariant) — so the value swapped *in* to `mid` is a known `1`, and it's safe to move past it immediately. Case `2`'s swap pulls a value from `nums[high]`, which is inside the **unknown** active region `[mid, high]` — the value swapped in to `mid` has never been classified, and treating it as done is exactly what drops it.

**What survives: `mid` advances on case 0 and case 1, but stays put on case 2 to re-examine the newly-arrived value.**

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
			high--
		}
	}
}
```

**Remaining implementation details:**

- **The bug is silent and input-dependent, not universal.** `[2,0,1]` and `[2,2,0]` both happen to produce the *same* final array whether `mid` advances on case 2 or not, verified — because in those specific traces the value swapped into `mid` from `high` turns out to already be classifiable correctly on a later pass anyway, or the loop terminates before it matters. `[1,2,0]` is the input where it actually diverges. A candidate who only hand-traces one or two small examples can walk away believing the symmetric version is correct.
- **`low == mid` is a safe no-op, not a special case.** Early in the pass, before any `1`s have been seen, the case-0 swap trades `nums[low]` with itself — harmless, and it's what makes the invariant hold from the very first element without a separate bootstrap branch.

**Patterns surfaced:** P3 (the carried invariant — "everything before `mid` is classified" — is broken by treating a swap-in from the unknown region the same as a swap-in from the already-classified region; the same half-reversal shape as Gas Station's un-rederived reset point, here applied to which branches share a "move forward" action instead of which direction a scan runs).

---

## Pointers On Two Sequences

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has length `m+n`, with only the first `m` elements holding real data and the rest zero-padded; merge `nums2` (length `n`) into `nums1` in place, in sorted order. The tutorial's own answer merges from the *back* specifically to avoid a named failure mode — worth tracing exactly what that failure mode does to the array.

**Attempt 1 — merge left-to-right, writing into `nums1` starting at index 0.** This is the default mental model for "merge two sorted lists" from literally every other version of the problem, where the output goes into a *new* array: read the smaller of the two current fronts, write it to the next output slot, advance. Nothing about "merge in place" superficially changes that story — `nums1` already has a designated output region (index `0` onward), so writing there from the front looks like exactly the same operation with one fewer allocation.

Counterexample (verified): `nums1 = [1,2,3,0,0,0]`, `m=3`, `nums2 = [2,5,6]`, `n=3`. The correct back-to-front merge produces `[1,2,2,3,5,6]`. The left-to-right version, using read pointers `i` (into `nums1[0:m]`), `j` (into `nums2`), and a write pointer `w` starting at `0`, plays out: `w=0`: compare `nums1[0]=1` vs `nums2[0]=2`, write `1` (no-op, same value), `w=1,i=1`. `w=1`: compare `nums1[1]=2` vs `nums2[0]=2`, write `2` (no-op), `w=2,i=2`. `w=2`: compare `nums1[2]=3` vs `nums2[0]=2` — `3 > 2`, so write `nums2[0]=2` into `nums1[2]`. But `nums1[2]` still held the original, **not-yet-read** value `3` — the read pointer `i` was sitting at index `2`, about to compare that very value on the next step, and it has just been overwritten. The final result: `[1,2,2,2,5,6]` — the `3` is gone, silently replaced by a duplicate `2`, and the array is wrong with no error raised anywhere.

**Why left-to-right specifically breaks here and not in `removeDuplicates`/`moveZeroes`:** those same-direction read/write problems maintain `write <= read` as an invariant by construction — the write pointer can only ever lag behind or equal the read pointer, because a value is only ever written *after* it's been read and classified. Here, the write target and one of the read sources are the *same array*, but the write index advances independently of which original index it's currently overwriting — nothing enforces `write <= i` when scanning forward, and the moment `write` catches up to `i`, it starts destroying values `i` hasn't consumed yet.

**What survives: merge back-to-front, so the write pointer only ever lands on cells whose contents have already been fully consumed (the disposable zero-padding, working backward).**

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

- **No draining loop for `i`.** If `nums2` is exhausted first (`j < 0`), whatever remains at the front of `nums1[0:i+1]` is already exactly where it needs to be — it was never touched, and it's already sorted relative to itself. Adding a `for i >= 0 { ... }` drain loop here isn't wrong, just dead code; verified `nums1=[4,5,6,0,0,0], m=3, nums2=[1,2,3], n=3` merges correctly to `[1,2,3,4,5,6]` with the `i`-loop never firing.
- **`n == 0`.** Nothing from `nums2` to merge; both loops' conditions are false immediately, `nums1[0:m]` is returned untouched — correct, no special case needed.
- **`m == 0`.** The first loop's `i >= 0` condition is false from the start (since `i = m-1 = -1`), so the second loop alone copies all of `nums2` into `nums1` — also correct without a special case, though worth tracing once rather than assuming.

**Patterns surfaced:** P15 (new — see `pitfall-patterns.md`: an in-place rewrite where the write pointer can catch up to and overtake unread input, because the write target and a read source share the same backing array without a `write <= read`-style invariant holding automatically).

---

## Fast And Slow Pointers

### Linked List Cycle Detection & Cycle Start ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/) / [142](https://leetcode.com/problems/linked-list-cycle-ii/))

Detect whether a linked list has a cycle (Floyd's tortoise and hare), and, as the staff follow-up, find the node where the cycle begins. Unlike the array-based problems above, the "instinct that's wrong" here isn't a competing algorithm — the algorithm is essentially forced once you commit to two pointers at different speeds. The failure mode is instead a dropped guard clause, and it fails by crashing rather than by returning a quietly wrong number.

**Attempt 1 — loop while `fast != nil`, without also checking `fast.next != nil`.** `fast` moves two steps per iteration (`fast = fast.next.next`), and the natural, minimal-looking guard is "keep going as long as `fast` hasn't run off the end" — a single nil check feels sufficient because it *is* sufficient for the ordinary one-step traversal every other pointer pattern in this tutorial uses.

Counterexample (verified): a 3-node acyclic list, `1 -> 2 -> 3 -> nil`. With the correct compound guard (`fast != nil && fast.next != nil`), the loop runs twice and then stops cleanly once `fast` reaches node 3 (whose `.next` is `nil`), correctly reporting no cycle. With only `fast != nil`: iteration 1 is identical (`fast` lands on node 3). Iteration 2 begins because `fast = node3 != nil` — but computing `fast = fast.next.next` requires evaluating `node3.next.next`, and `node3.next` is `nil`; dereferencing `.next` on that `nil` **panics** (`nil pointer dereference`), on an input that has no cycle at all and should have returned `false` cleanly.

**Why one nil check isn't enough here specifically:** `fast` advances by *two* hops per iteration, and the second hop (`.next.next`) is evaluated inside the same statement as the first — checking that `fast` itself is non-nil says nothing about whether `fast.next` (the intermediate node the second hop depends on) is also non-nil. Any list with an odd node count relative to where `fast` lands can hit this — it isn't a rare edge case, it's the generic shape of "the pointer that moves two steps needs its whole two-step path to be nil-checked, not just its starting point."

**Attempt 2 — for cycle-*start* finding, skip the "does a cycle even exist" check before resetting and walking to the meeting point.** The phase-2 derivation (reset `slow` to head, step both pointers by one, they meet at the cycle entry) is a clean, memorable piece of algebra once you've seen it — clean enough that it's tempting to run it unconditionally right after the first loop, rather than treating "the first loop actually found a meeting point via a real cycle" as a precondition to re-check.

Counterexample (verified): the same acyclic list, `1 -> 2 -> 3 -> nil`. The first loop (with the correct compound guard from Attempt 1's fix) exits normally because `fast` reaches `nil` — no cycle, and there was never a `slow == fast` collision. Skipping the guard `if fast == nil || fast.next == nil { return nil }` and proceeding straight into phase 2 anyway: reset `slow = head`, then loop `for slow != fast`. But `fast` is already `nil` (that's *why* the first loop exited) — the very first iteration of the phase-2 loop tries `fast = fast.next`, which is `nil.next`, and **panics** again, this time inside code that's supposed to be handling the "no cycle" case gracefully.

**Why this is a different mechanism from Attempt 1, not the same bug recurring:** Attempt 1 is a compound loop condition missing half of itself. Attempt 2 is a whole second phase of the algorithm — proven correct *only* under the assumption that a real collision inside a real cycle just happened — invoked without first confirming that assumption held. The phase-2 math (`L = nC - k`, walking `slow` from head and `fast` from the collision point meet at the entry) has no meaning at all if there was no collision; running it anyway isn't "using the formula on bad data," it's evaluating a formula on data that was never produced in the first place, and Go's nil semantics turn that straight into a crash rather than a silently wrong node.

**What survives: guard both hops of the fast pointer's movement, and check for an actual collision before trusting the reset-and-relocate phase.**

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
		return nil // the loop above exited because it ran off the end, not because it found a cycle
	}
	slow = head
	for slow != fast {
		slow = slow.next
		fast = fast.next
	}
	return slow
}
```

**Remaining implementation details:**

- **Both bugs fail loudly, not silently — worth naming as a deliberate contrast with most of this catalog.** Nearly every pitfall in `pitfall-patterns.md` produces a plausible wrong *number* with nothing to flag it; both linked-list bugs here instead crash outright on a perfectly ordinary, small, acyclic input. That's a property of Go's nil-pointer semantics, not of the algorithm — a language where dereferencing past the end of a chain returns a sentinel instead of panicking would turn these into silent-wrong-answer bugs of the usual flavor, which is arguably worse, since nothing would ever force you to notice.
- **Single-node lists.** `head` with no `next` (`fast.next` is `nil` immediately): the loop condition fails on its very first check, returns `false`/`nil` correctly, verified — no separate zero/one-node special case needed once the compound guard is right.
- **A cycle of length 1 (a node pointing to itself).** `slow` and `fast` both land back on that same node on the very first iteration (`fast.next.next` is the node itself when `node.next == node`); collision detected immediately, verified conceptually consistent with the general proof (`C=1`).

**Patterns surfaced:** P5 (an "entire safety condition" under-implemented, not a boundary operator flipped — the compound `fast != nil && fast.next != nil` guard, with only half of it kept). P6 (domain-assumption creep in a new flavor: the assumption isn't about the *input's* properties, it's about a precondition the function's own first phase is responsible for establishing before the second phase may rely on it — skipping the check trusts that establishment happened without confirming it did, the same shape as Jump Game II trusting LeetCode's external reachability guarantee, but here the guarantee was supposed to come from code one paragraph above, not from the problem statement).

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`-th node from the end of a linked list in one pass, using a fixed gap between two pointers instead of a speed difference: advance a `lead` pointer `n+1` steps ahead of a `trail` pointer (both starting from a dummy node before the head), then walk both to the end together — `trail` lands on the predecessor of the node to remove.

**Attempt 1 — advance `lead` by `n` steps instead of `n+1`.** The problem asks to find "the `n`-th node from the end," and the most literal translation of that phrase into "how far ahead should the lookout pointer be" is `n` — the `+1` is there for a reason that only becomes visible once you ask what `trail` needs to be pointing *at* when the walk finishes (the node *before* the target, not the target itself), which is easy to skip past if you're translating the problem statement directly into a gap size.

Counterexample (verified): `1 -> 2 -> 3 -> 4 -> 5`, `n=2` (remove the 2nd node from the end — node `4`). With the correct `n+1=3`-step head start, `lead` ends up 3 nodes ahead of `trail` throughout the joint walk, and `trail` finishes on node `3` — the true predecessor of node `4`. Splicing `trail.next = trail.next.next` correctly drops node `4`, producing `1 -> 2 -> 3 -> 5`. With only an `n=2`-step head start, the joint walk instead leaves `trail` on node `4` — one node too far forward. Splicing `trail.next = trail.next.next` at that position sets node `4`'s `next` to node `5`'s `next`, which is `nil` — silently detaching node `5` (the true tail) instead of node `4` (the true target). Final list: `1 -> 2 -> 3 -> 4`, with the wrong node removed and no error raised.

**Why it's silent rather than a crash, unlike the two Floyd's-cycle bugs above:** `trail.next.next` here evaluates to reading the `.next` field *of* a real, non-nil node (node `5`), which is a perfectly legal `nil` value to read — it just happens to be the wrong value to assign into `trail.next`. Nothing about this operation dereferences a nil pointer; it just silently rewires the list one node short of where the specification asked, and the returned list is a plausible-looking, correctly-formed, wrong-by-one linked list.

**Why the gap has to be `n+1`, restated precisely:** the walk terminates when `lead` becomes `nil`, i.e., after `lead` has taken exactly `length` total steps from the dummy node. For `trail` to end up on the predecessor of the `n`-th-from-end node (which sits at position `length - n` counting the dummy as position 0), `trail` must take `length - n - 1` steps during the joint walk — which only happens if `lead` started exactly `n + 1` steps ahead of `trail`, so that `lead`'s `length` total steps split into `n + 1` steps of head start plus `length - n - 1` steps of joint walking.

**What survives: an `n+1`-step head start, from a dummy node so the head-removal case needs no special branch.**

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

- **Removing the head is not a special case, precisely because of the dummy node.** Verified: `1 -> 2 -> 3`, `n=3` (remove the head, node `1`, the 3rd-from-end of a 3-node list). `lead` takes `n+1=4` steps from `dummy`, running off the end to `nil` before the joint-walk loop ever executes (`dummy -> 1 -> 2 -> 3 -> nil` is only 4 hops). `trail` never moves from `dummy`, so `trail.next = trail.next.next` sets `dummy.next` (the eventual return value) to `head.next` — correctly dropping node `1` without ever branching on "is this the head."
- **`n` equal to the list length is exactly the head-removal boundary above** — worth stating explicitly, since it's the one input where `lead` is guaranteed to exhaust the joint-walk loop in zero iterations, and it's precisely the case a missing dummy node would otherwise need a manual `if n == length` branch for.
- **The problem guarantees `1 <= n <= length`**, so `lead`'s initial `n+1`-step advance never itself runs off a `nil` — a variant that allowed `n > length` would need an explicit bounds check the code above doesn't have, the same "stated constraint the code silently leans on" shape as several `P6` entries elsewhere in this catalog.

**Patterns surfaced:** P5 (the gap size is a boundary/offset convention — `n+1`, not `n` — picked without re-deriving it from what the trailing pointer actually needs to be standing on when the walk ends; unlike both Floyd's-cycle bugs just above, this one is the catalog's usual *silent* flavor, not a crash).

---

*This note covers Trapping Rain Water, 3Sum, Sort Colors, Merge Sorted Array, Linked List Cycle Detection/Start, and Remove Nth Node From End from `two-pointers.md` — everything in that tutorial except Container With Most Water and Boats to Save People, both already dissected in `decision-archaeology.md` Beat 4. `pitfall-patterns.md` gained three new entries from this pass (P13, P14, P15) and picked up new confirming instances on P3, P5 (three separate problems), P6, and P10 — evidence that the shapes in that catalog keep recurring across pattern families, not just within the greedy tutorial they were first extracted from.*

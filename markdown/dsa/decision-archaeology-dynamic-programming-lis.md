# Decision Archaeology: Dynamic Programming — Longest Increasing Subsequence

Companion to `dynamic-programming-lis.md` (LIS, patience sorting, Number of LIS, and the sort-plus-predecessor-rule variants). That note teaches the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-two-pointers.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code and cross-checked against a brute-force / independently-correct reference — not eyeballed. Go is the tutorial's language; Python was used to search for and verify counterexamples quickly (including a 3,000-trial randomized stress test for the sign-agnostic claim in Beat 2), with the resulting numbers re-traced by hand against the Go recurrence.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which state or which predecessor rule it's built on.
2. Play the candidate — write the version that looks like the most natural reading of "ending at `i`," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently (brute force, or the tutorial's own accepted recurrence).
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — boundaries, the readout step, and domain assumptions.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — What Must "Ending At `i`" Actually Remember?

### Longest Increasing Subsequence — the O(n²) recurrence ([LeetCode 300](https://leetcode.com/problems/longest-increasing-subsequence/))

Given `nums`, return the length of the longest strictly increasing subsequence.

**Attempt 1 — only compare `nums[i]` against `nums[i-1]`.** "Ending at `i`" reads, on a first pass, like "the run that reaches `i` from wherever it was going" — and the most literal way to track a run is to check whether the very next element continues it, exactly the way Kadane's max-subarray DP only ever looks at its immediate predecessor. Subsequence and contiguous run sound close enough that carrying that one-step lookback over feels like reusing a solved shape, not guessing.

```go
// WRONG: only checks the immediately preceding index, not every valid earlier one
func lengthOfLISAdjacentOnly(nums []int) int {
	n := len(nums)
	dp := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		dp[i] = 1
		if i > 0 && nums[i] > nums[i-1] {
			dp[i] = dp[i-1] + 1
		}
		best = max(best, dp[i])
	}
	return best
}
```

Counterexample (verified): `nums = [1, 3, 2, 4]`. The adjacent-only walk gives `dp = [1, 2, 1, 2]` — `nums[2]=2` breaks the run against `nums[1]=3`, resets to `1`, and `nums[3]=4` only ever looks at `nums[2]=2`, missing that it could have extended the earlier `dp[1]=2` (since `nums[1]=3 < 4`) for a chain of `3`. Reported best: `2`. The true LIS is `3` — `[1, 3, 4]` or `[1, 2, 4]`. **Why the instinct is wrong:** a *subsequence* is allowed to skip elements; "ending at `i`" has to consider every earlier index `j` whose value is smaller, not only the one adjacent to `i` in the array. (This adjacent-only code isn't broken in the abstract — it's the *correct* algorithm for a different, easily-confused problem, Longest Continuous Increasing Subsequence, LeetCode 674, where "ending at `i`" genuinely does mean "unbroken back to `i-1`.")

**Attempt 2 — scan every earlier index, but drop the value check.** Having just been burned by looking back too narrowly, the natural overcorrection is to scan the *whole* prefix and take the best of everything seen so far — but in the rush to widen the lookback, it's easy to carry over "best of everything before me" without re-attaching the one condition that made it about an *increasing* subsequence in the first place.

```go
// WRONG: scans every earlier index but never checks nums[j] < nums[i]
func lengthOfLISUngated(nums []int) int {
	n := len(nums)
	dp := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		dp[i] = 1
		for j := 0; j < i; j++ {
			dp[i] = max(dp[i], dp[j]+1) // BUG: no nums[j] < nums[i] gate
		}
		best = max(best, dp[i])
	}
	return best
}
```

Counterexample (verified): `nums = [5, 4, 3, 2, 1]`, strictly decreasing. The ungated version reports `5` — every index happily "extends" every earlier one regardless of value, so `dp` climbs `1, 2, 3, 4, 5` no matter what the numbers actually do. The true LIS is `1` (no element is ever followed by something larger). **Why it fails:** this is the objective computed straight from "how many things came before," with no separate check for whether extending is actually legal — exactly the eligibility-gate omission the catalog already names.

**What survives: `dp[i] = 1 + max(dp[j] for j<i with nums[j] < nums[i], else just 1)`**, scanning the *entire* qualifying prefix, gated by value:

```go
func lengthOfLIS(nums []int) int {
	n := len(nums)
	if n == 0 {
		return 0
	}
	dp := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		dp[i] = 1
		for j := 0; j < i; j++ {
			if nums[j] < nums[i] {
				dp[i] = max(dp[i], dp[j]+1)
			}
		}
		best = max(best, dp[i])
	}
	return best
}
```

**Remaining implementation details:**

- **The answer is `max(dp)`, not `dp[n-1]` — verified, not just asserted.** `nums = [3, 4, 1]`: `dp = [1, 2, 1]`. `dp[n-1] = dp[2] = 1`, but the true LIS length is `2` (`[3, 4]`), which never touches the last index at all. Reading off the final cell silently assumes the optimal chain ends at the array's last element — true for some inputs (masking the bug on quick manual tests) and false whenever the LIS finishes early and everything after it is a dead end.
- **Duplicates are excluded correctly, without any extra code.** `nums = [2, 2]`: the strict test `nums[j] < nums[i]` is false for two equal values, so `dp = [1, 1]`, answer `1` — matching the problem's own "strictly increasing" wording. No special-casing needed; the gate that Attempt 2 dropped is exactly what handles this for free once it's back in place.
- **Sign and distinctness never matter.** The gate only ever compares two values' relative order (`<`), never their sign or magnitude directly — a variant with negative or mixed-sign values needs no change to the recurrence, only to whatever type carries the numbers.

**Patterns surfaced:** P37 *(new, see below)* — an "ending at `i`" subsequence recurrence needs an unbounded scan over every qualifying earlier index, not a fixed one-step lookback. P12 (the ungated attempt computes the objective from "how many predecessors exist" without modeling the eligibility test that decides whether extending is even legal — the same shape as ranking projects by profit alone with no capital gate). P38 *(new, see below)* — the objective can terminate at any state, so the readout has to be a `max` over every state, not the DP's last-filled cell.

---

## Beat 2 — The Tails Array: Why Keep the *Smallest*, and Why *Overwrite* At All

### LIS in O(n log n) — patience sorting

Same problem, sped up: for each reachable chain length, remember only the smallest value a chain of that length can end on, and binary-search a new value against that record.

**Attempt 1 — extend one running chain, greedily, and never look back.** The O(n²) recurrence already establishes "keep extending with something bigger"; the tempting greedy shortcut is to walk left to right holding a *single* chain and append to it whenever the next number is bigger than its current end — no bookkeeping beyond "what's my chain's last value," which reads as the natural greedy simplification of the DP idea rather than a different algorithm.

```go
// WRONG: one committed chain, appended to, never revised
func lengthOfLISGreedyAppendOnly(nums []int) int {
	chain := []int{}
	for _, x := range nums {
		if len(chain) == 0 || x > chain[len(chain)-1] {
			chain = append(chain, x)
		}
	}
	return len(chain)
}
```

Counterexample (verified): `nums = [1, 5, 2, 3, 4]`. Walking greedily: `1` starts the chain (`[1]`); `5 > 1` extends it (`[1, 5]`); `2` doesn't exceed `5`, discarded; `3` doesn't exceed `5`, discarded; `4` doesn't exceed `5`, discarded. Final chain length `2`. The true LIS is `4` — `[1, 2, 3, 4]`. **Why it fails:** committing to `5` forecloses everything smaller that arrives afterward, even though `2, 3, 4` together build a longer chain than `5` alone ever could. A single committed chain has no way to "un-append" `5` once a better use for that slot shows up — this is the same mechanism as always jumping to the farthest reachable index in Jump Game: collapsing a whole set of live options down to the one state a mechanical walk happened to land on.

**What survives, once you stop committing to one chain: keep the *smallest* tail achieved for each length**, in an array that's provably sorted, and binary-search each new value into it — the tutorial's `tails` idea. Before writing the search, though, a second instinct needs breaking.

**Attempt 2 — once a `tails`-like array is accepted, keep the *largest* tail per length instead of the smallest.** A tail is the thing new numbers get compared against; "bigger" reads as "stronger" — a chain of length 2 ending on `9` sounds like a better achievement than one ending on `2`, so overwriting a slot only when the incoming value is *larger* than what's already recorded there feels like it's protecting a hard-won record rather than throwing it away.

```go
// WRONG: overwrites a slot only when the new value is bigger, keeping the largest tail per length
func lengthOfLISKeepLargestTail(nums []int) int {
	tails := []int{}
	for _, x := range nums {
		lo := sort.SearchInts(tails, x)
		if lo == len(tails) {
			tails = append(tails, x)
		} else if x > tails[lo] { // BUG: only overwrite with something bigger
			tails[lo] = x
		}
		// else: x is smaller, discarded outright
	}
	return len(tails)
}
```

Counterexample (verified), same array as Attempt 1, `nums = [1, 5, 2, 3, 4]`: `1` appends (`tails=[1]`); `5` appends (`tails=[1,5]`); `2` lands at slot `1` (first tail `>= 2`, which is `5`) but `2 > 5` is false, so it's discarded, `tails` stays `[1,5]`; `3` — same slot, same discard; `4` — same slot, same discard. Final `tails = [1, 5]`, length `2`. Correct answer is still `4`, exactly as in Attempt 1 — a different bug (comparing the wrong direction on the overwrite) landing on the identical wrong output for the identical reason: the number that would have unlocked a longer chain later (`2`) never gets recorded because it looks "worse" than what's already there. **Why it fails:** a smaller tail dominates a larger one — everything a chain ending in `5` can extend into, a chain of the *same length* ending in `2` can also extend into, and more besides. "Bigger tail = stronger candidate" is the tail's face value; what actually matters is how much room it leaves for the rest of the array, exactly the intrinsic-property-vs-future-flexibility inversion that made "hoard the ten" wrong in Lemonade Change — a five looks smaller and less valuable, but it's the more flexible bill to keep.

**What survives: keep the *smallest* tail per length, and overwrite unconditionally at the first tail `>= x`** — read the overwrite as opening a door, not closing one:

```go
func lengthOfLIS(nums []int) int {
	tails := []int{}
	for _, x := range nums {
		lo := sort.SearchInts(tails, x) // first tail >= x
		if lo == len(tails) {
			tails = append(tails, x)
		} else {
			tails[lo] = x
		}
	}
	return len(tails)
}
```

**Attempt 3 — direction and target now correct, but the search boundary copied from the wrong sibling.** `sort.SearchInts` and hand-rolled binary search both come in a "first `>= x`" flavor (`lower_bound`) and a "first `> x`" flavor (`upper_bound`). Once a candidate has internalized "`x` needs to be *strictly* greater to extend a chain," reaching for the *strict* boundary (`upper_bound`, first tail `> x`) for the overwrite search reads as staying consistent with that same strictness — it isn't; it answers a different, related question (where does non-decreasing LIS need to search) and silently double-counts on this one.

Counterexample (verified): `nums = [1, 3, 3, 5]`. Correct (`lower_bound`, first tail `>= x`): `1` appends (`[1]`); `3` — no tail `>= 3` in `[1]`, appends (`[1, 3]`); the second `3` — first tail `>= 3` is index `1`, overwrite (`[1, 3]`, no-op); `5` appends (`[1, 3, 5]`). Length `3`, matching the true strict LIS `[1, 3, 5]`. Wrong (`upper_bound`, first tail `> x`): `1` appends (`[1]`); `3` — no tail `> 3` in `[1]`, appends (`[1, 3]`); the second `3` — no tail `> 3` in `[1, 3]` either (`3` is not `> 3`), so it *also* appends: `[1, 3, 3]`; `5` appends (`[1, 3, 3, 5]`). Length `4`. But `nums` has only one `5` and two `3`s, and a *strictly* increasing subsequence can use at most one of the tied `3`s — the true answer stays `3`. **Why it fails:** `lower_bound` finds the slot a value of *equal or greater* rank already occupies, which is exactly the slot a repeated value should overwrite (no new length created); `upper_bound` treats "not strictly greater than every tail" as "strictly greater than the tied one," handing the repeat a length it never earned. This is the same shape as Minimum Arrows copying Non-overlapping Intervals' boundary verbatim — two structurally similar searches, opposite correct answer to "does a tie count," with nothing that crashes to flag the swap.

**Remaining implementation details:**

- **`tails` is bookkeeping, not the answer's contents.** Its *length* is the LIS length; the values in it can be a chain that never actually co-occurred in the array (a smaller number can land in `tails` after a larger one already advanced a later slot). Only `parent`-pointer reconstruction, not reading `tails` directly, recovers an actual LIS.
- **Sign and mixed values don't matter — verified by stress test, not just asserted.** The comparisons are all relative-order (`<`, `>=`), so negative or mixed-sign arrays need no change: `nums = [-5, -1, -3, 0, -2]` gives `3` under both the O(n²) DP and patience sorting. A 3,000-trial randomized stress test over arrays drawn from `[-5, 5]` (allowing negatives, duplicates, and lengths `1..10`) found zero mismatches between patience sorting and the brute-force DP.

**Patterns surfaced:** P11 (single-chain, append-only commits to one state and discards every option that isn't the one a mechanical walk landed on — the same mechanism as always jumping to the farthest reachable index in Jump Game, now maintained across a scan instead of jumped across an array). P1 (keeping the *largest* tail per length is the same intrinsic-value-over-future-flexibility inversion as hoarding the ten in Lemonade Change — the number that looks more impressive on its own is the worse one to keep). P5 (the `lower_bound`/`upper_bound` boundary for strict-vs-non-decreasing LIS, copied from the wrong sibling of the same search family, silently miscounting ties with nothing that crashes to flag it). P6 (sign-agnostic comparisons, confirmed by stress test rather than assumed).

---

## Beat 3 — Counting the Optima, Not Just Measuring the Best

### Number of Longest Increasing Subsequences ([LeetCode 673](https://leetcode.com/problems/number-of-longest-increasing-subsequence/))

Count how many distinct subsequences achieve the maximum increasing length.

**Attempt 1 — accumulate every valid predecessor's count, unconditionally.** Once `length[i]` is being computed as a `max` over predecessors, it reads as natural — even generous — to also sum up `count[j]` for *every* `j` that's a legal predecessor (`nums[j] < nums[i]`), on the theory that each one represents a genuinely valid way to reach `i`, so none of them should be left out of the tally.

```go
// WRONG: sums every valid predecessor's count, whether or not it actually achieves the new best length
func findNumberOfLISAlwaysAccumulate(nums []int) int {
	n := len(nums)
	length := make([]int, n)
	count := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		length[i], count[i] = 1, 1
		for j := 0; j < i; j++ {
			if nums[j] < nums[i] {
				if length[j]+1 > length[i] {
					length[i] = length[j] + 1
				}
				count[i] += count[j] // BUG: added regardless of whether j set the new best
			}
		}
		best = max(best, length[i])
	}
	total := 0
	for i := 0; i < n; i++ {
		if length[i] == best {
			total += count[i]
		}
	}
	return total
}
```

Counterexample (verified, cross-checked against exhaustive enumeration of every increasing subsequence): `nums = [1, 3, 5, 4, 7]`. The true LIS length is `4`, reached by exactly `2` subsequences: `[1,3,4,7]` and `[1,3,5,7]`. The always-accumulate version reports `12`. Tracing index `4` (value `7`, where every earlier index qualifies as a predecessor): its count folds in `count[0]=1` (which only ever reaches length `2` through index `4`, not the eventual best of `4`), `count[1]=2`, `count[2]=4`, and `count[3]=4` — all four get summed into `count[4]` regardless of whether that predecessor's chain, extended by one, actually reaches the new best length or falls short of it. **Why it fails:** `length[j]+1 > length[i]` (a strictly longer chain just appeared) and `length[j]+1 == length[i]` (a tied chain of the already-best length) are two different events that need two different responses — the first means every count collected *before* this predecessor is now stale and has to be replaced (`count[i] = count[j]`, a restart), the second means the new predecessor's ways-to-arrive should be added to what's already there (`count[i] += count[j]`, an accumulation). Treating every valid predecessor as automatically accumulation-worthy folds in predecessors whose chains never reach the final best length at all, and — for chains that briefly held a *shorter*-than-final best — double-counts contributions that a later, longer predecessor should have overwritten instead of joined.

**What survives: restart on strictly-longer, accumulate on tied**, the tutorial's own recurrence:

```go
func findNumberOfLIS(nums []int) int {
	n := len(nums)
	length := make([]int, n)
	count := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		length[i], count[i] = 1, 1
		for j := 0; j < i; j++ {
			if nums[j] < nums[i] {
				if length[j]+1 > length[i] {
					length[i] = length[j] + 1
					count[i] = count[j] // strictly longer: this predecessor's counts replace what was here
				} else if length[j]+1 == length[i] {
					count[i] += count[j] // tied: this predecessor adds another way to reach the same length
				}
			}
		}
		best = max(best, length[i])
	}
	total := 0
	for i := 0; i < n; i++ {
		if length[i] == best {
			total += count[i]
		}
	}
	return total
}
```

**Remaining implementation details:**

- **The base case `count[i] = 1` is itself a "restart," not an addend.** Every index starts by representing exactly one way to form a length-`1` chain (itself, alone) — that's the same restart-not-accumulate discipline applied to the index's own trivial predecessor-free case, before any `j` is even considered.

**Patterns surfaced:** P39 *(new, see below)* — counting the number of ways to reach an optimum needs the recurrence to distinguish "this branch just became strictly better" (restart the count) from "this branch tied the existing best" (accumulate into it); treating every valid contribution as automatically additive folds in branches that never reach the true optimum at all.

---

## Beat 4 — Sort, Then Swap the Predecessor Rule: Largest Divisible Subset

### Largest Divisible Subset ([LeetCode 368](https://leetcode.com/problems/largest-divisible-subset/))

Return the largest subset in which every pair `(a, b)` satisfies `a % b == 0` or `b % a == 0`.

**Attempt 1 — reuse the LIS-ending-at-`i` scan directly on the input order.** The recurrence *looks* identical to LIS with the predecessor test swapped from `nums[j] < nums[i]` to `nums[i] % nums[j] == 0` — a candidate who just derived Beat 1's scan-every-earlier-index recurrence can reasonably believe the template travels as-is: scan backward, check the relation, take the best. Nothing about "check `nums[i] % nums[j]`" visibly announces that it also depends on the array being in ascending order first.

```go
// WRONG: reuses the backward-scan template without sorting first
func largestDivisibleSubsetUnsorted(nums []int) []int {
	n := len(nums)
	dp := make([]int, n)
	parent := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		dp[i], parent[i] = 1, -1
		for j := 0; j < i; j++ {
			if nums[i]%nums[j] == 0 && dp[j]+1 > dp[i] {
				dp[i] = dp[j] + 1
				parent[i] = j
			}
		}
		if dp[i] > dp[best] {
			best = i
		}
	}
	var res []int
	for i := best; i != -1; i = parent[i] {
		res = append(res, nums[i])
	}
	return res
}
```

Counterexample (verified): `nums = [4, 8, 2]`, in that original order. `i=0` (`4`): `dp[0]=1`. `i=1` (`8`): `j=0`, `8 % 4 == 0`, `dp[1] = 2`, chain so far `{4, 8}`. `i=2` (`2`): `j=0`, `2 % 4 != 0` (not divisible the direction the check requires); `j=1`, `2 % 8 != 0`. Neither qualifies, `dp[2] = 1`. Best chain reported: `{4, 8}`, size `2`. But `2 | 4`, `4 | 8`, and `2 | 8` — every pair among `{2, 4, 8}` satisfies the relation, so the true largest divisible subset (confirmed by brute-force enumeration over all subsets) is the full set, size `3`. **Why it fails:** the check `nums[i] % nums[j] == 0` only ever looks *backward* in the array for a value that `nums[i]` is a multiple of. Mathematically, divisibility doesn't care about array position — `2` divides `4` regardless of where either sits — but the DP's one-directional backward scan does: `2` appears *after* `4` in this array, so by the time index `2` (value `2`) is processed, the only relation it can test against an earlier index is "am I a multiple of it," never "does it divide into me." The smaller number that should have anchored the chain arrived too late for the scan to use it. This is the same sortedness precondition Boats to Save People and Magnetic Force Between Two Balls needed — a template borrowed without the ordering fact that makes "look only backward" complete.

**What survives: sort ascending first**, so every valid divisor in a chain is guaranteed to have already been processed by the time its multiple is reached:

```go
func largestDivisibleSubset(nums []int) []int {
	sort.Ints(nums)
	n := len(nums)
	if n == 0 {
		return nil
	}
	dp := make([]int, n)
	parent := make([]int, n)
	best := 0
	for i := 0; i < n; i++ {
		dp[i], parent[i] = 1, -1
		for j := 0; j < i; j++ {
			if nums[i]%nums[j] == 0 && dp[j]+1 > dp[i] {
				dp[i] = dp[j] + 1
				parent[i] = j
			}
		}
		if dp[i] > dp[best] {
			best = i
		}
	}
	var res []int
	for i := best; i != -1; i = parent[i] {
		res = append(res, nums[i])
	}
	return res
}
```

Sorted first, `nums` becomes `[2, 4, 8]`: `dp[0]=1`; `dp[1]` (`4`): `4 % 2 == 0`, `dp[1]=2`; `dp[2]` (`8`): `8 % 4 == 0` and `dp[1]+1=3 > 1`, so `dp[2]=3`, chain `{2, 4, 8}` — the verified optimum.

**Remaining implementation details:**

- **Transitivity is what makes the backward-only scan complete once sorted.** If `a % b == 0` and `b % c == 0` then `a % c == 0` always, for any positive integers — so once the array is ascending, a chain built by only ever checking the immediately-best qualifying predecessor never needs to "reach past" an intermediate value; the intermediate value's own `dp` entry already accounts for everything smaller that it could chain from.
- **`parent`-pointer reconstruction is the same mechanism as Beat 1's LIS,** just walked backward from whichever index holds the best `dp` value instead of from a fixed `n-1` — another instance of Beat 1's "the answer isn't necessarily the last cell" readout discipline.

**Patterns surfaced:** P8 (mechanical reuse of a backward-scan template without re-deriving the sortedness precondition that makes "look only backward" see every valid predecessor — the same shape as applying two-pointer mechanics to an unsorted array in Boats to Save People).

---

## New catalog entries

### P37 — A subsequence recurrence needs an unbounded scan over qualifying predecessors, not a fixed one-step lookback

**The instinct:** define a state as "the best answer ending at `i`," then fill it by checking only the immediately preceding index — because "ending at `i`" sounds like it's about what's adjacent to `i`, and a fixed one-step lookback is exactly how a *contiguous*-run DP (Kadane and its relatives) is supposed to work.
**Why it fails:** a subsequence, unlike a contiguous run, is allowed to skip elements — "ending at `i`" has to mean "the best chain, built from *any* earlier index that legally precedes `i`," which requires scanning every earlier index that satisfies the transition condition, not just the one physically next to it. A fixed-offset lookback silently turns the subsequence problem into a different, adjacency-based problem that happens to share a name.
**Seen in:** Longest Increasing Subsequence — checking only `nums[i-1]` instead of every `j < i` with `nums[j] < nums[i]`: `nums=[1,3,2,4]` reports `2` (missing that `4` could extend the earlier chain `[1,3]`) instead of the true `3`.
**The tell:** ask "does this problem let me skip elements between the ones I pick?" If yes, the lookback set for "ending at `i`" is every earlier index satisfying the transition test, not a fixed distance back — restate the transition as a scan with a condition, not a single indexed read.

### P38 — The objective can end anywhere; read off the max over every state, not the DP's last-filled cell

**The instinct:** once a table is filled left to right (or forward through whatever the natural fill order is), assume the final cell holds the answer — it's the last thing computed, and "last computed" easily gets conflated with "the answer."
**Why it fails:** a DP state anchored to "ending exactly at index `i`" only describes chains that terminate at `i`; when the objective is allowed to end at *any* index, the true answer is the best value across every state the table holds, and the specific index it happens to end at is not guaranteed to be the array's last one.
**Seen in:** Longest Increasing Subsequence — `dp[n-1]` on `nums=[3,4,1]` reads `1`, but the true LIS length is `2` (`[3,4]`), which ends at index `1`, not `2`. The tutorial's own recall card names the identical shape recurring in Kadane's max subarray, max-sum increasing subsequence, and longest common substring — anywhere a DP state is anchored to an endpoint but the objective isn't.
**The tell:** ask "does my state definition fix where the answer has to end, and does the problem's objective actually require that same ending point?" If the state says "ending at `i`" and the objective says "anywhere," the readout is a `max`/`min` over the whole table, never a single indexed cell.

### P39 — Counting optima needs restart-vs-accumulate, not blanket accumulation

**The instinct:** when a recurrence takes a `max` over several qualifying predecessors and also needs to count *how many* ways reach that max, sum every qualifying predecessor's count into the current count — each one represents a genuinely valid way to arrive, so it feels ungenerous to leave any of them out of the tally.
**Why it fails:** a predecessor that sets a *strictly new best* length invalidates every count accumulated from shorter-length predecessors before it — those counted a best that's no longer the best, and have to be replaced (restart), not added to. Only a predecessor that *ties* the already-established best length is a genuinely additional way to reach that same best, and should be accumulated. Summing both cases identically double-counts stale bests and folds in predecessors whose extended chain never reaches the true optimum at all.
**Seen in:** Number of Longest Increasing Subsequences — always accumulating instead of restarting on strictly-longer: `nums=[1,3,5,4,7]` reports `12` instead of the true `2` (verified against exhaustive enumeration of every increasing subsequence of the array).
**The tell:** for every predecessor a counting DP considers, ask "does this one set a strictly new best (the running count needs to be replaced, not added to), or does it merely tie the existing best (the running count genuinely gains a new way to arrive)?" Collapsing that distinction into one unconditional `+=` is the bug, whatever the specific recurrence.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, `stack-queue-decision-archaeology.md`, and `decision-archaeology-dynamic-programming-lis.md` grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P40`.

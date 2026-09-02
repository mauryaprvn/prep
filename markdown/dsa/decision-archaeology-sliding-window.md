# Decision Archaeology: Sliding Window

Companion to `sliding-window.md`. That note teaches the one primitive — right moves forward exactly once, the window state updates on entry, and left either falls out of a formula or moves forward to repair a violation — and lays out five boundary questions that turn the primitive into a named pattern (fixed vs. variable length, can left repair, longest vs. shortest, count vs. return one). This note plays the candidate meeting each boundary question for the first time: the version of the code that looks like a small, defensible reading of the primitive, the verified input that breaks it, and the property of the primitive the wrong version quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, and `decision-archaeology-binary-search.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced by hand against the actual (buggy) code, and cross-checked by enumerating every subarray of the small test input directly — not eyeballed.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which boundary question from `sliding-window.md`'s table it turns on.
2. Play the candidate — write the version that looks like the most literal reading of the primitive, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently (usually by enumerating every subarray).
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the algorithm is right, stress-test it against the assumption it never states out loud: does it still hold if the input violates a "nice" property the problem's stated constraints happen to guarantee?
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — The Cached-Position Fork: A Remembered Index Can Go Stale

### Longest Substring Without Repeating Characters ([LeetCode 3](https://leetcode.com/problems/longest-substring-without-repeating-characters/))

Given a string, return the length of the longest substring with no repeated character.

**Attempt 1 — remember the last index each character was seen, and jump `left` straight there.** A hash map already answers "have I seen this character before, and where" in O(1); the moment `s[right]` repeats a character, the obvious repair is to jump `left` directly past the earlier occurrence instead of walking it forward one step at a time. It's the literal reading of "left repairs the violation" from `sliding-window.md`'s own table, sped up.

```go
// WRONG: jumps left to a remembered index without checking it's still inside the window
func lengthOfLongestSubstringWrong(s string) int {
	lastSeen := make(map[byte]int)
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		if idx, ok := lastSeen[s[right]]; ok {
			left = idx + 1
		}
		lastSeen[s[right]] = right
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

Counterexample (verified): `s = "abba"`. `right=0 'a'`: not seen, `lastSeen[a]=0`, window `[0,0]`, best `1`. `right=1 'b'`: not seen, `lastSeen[b]=1`, window `[0,1]`, best `2`. `right=2 'b'`: seen at `1`, which is `>= left(0)`, so `left=2`; `lastSeen[b]=2`; window `[2,2]`, best stays `2`. `right=3 'a'`: `lastSeen[a]` is still `0` from the very first character — and `left` is currently `2`. The code jumps to `left = 0+1 = 1`, which moves `left` *backward*, from `2` to `1`. The reported window becomes `[1,3]`, i.e. `"bba"` — a string with a repeated `'b'` inside it — and its length, `3`, becomes the new best. The true answer for `"abba"` is `2` (`"ab"` or `"ba"`).

**Why the instinct is wrong:** `lastSeen[s[right]]` records where a character was found the *last time it entered the map*, not "the last time it was inside the *current* window." Once `left` has already moved past that recorded index for an unrelated reason (evicting a different repeat), the memory is stale — it points at a position the window no longer contains — and using it to move `left` treats "outside the window, in the past" as if it still means "inside the window, blocking a repeat."

**What survives: clamp the jump to never move `left` backward.**

```go
func lengthOfLongestSubstring(s string) int {
	lastSeen := make(map[byte]int)
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		if idx, ok := lastSeen[s[right]]; ok && idx >= left {
			left = idx + 1
		}
		lastSeen[s[right]] = right
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

Re-running `"abba"`: at `right=3`, `idx=0` but `left=2`, and `0 >= 2` is false, so the stale memory is ignored; `left` stays `2`, window `[2,3]` is `"ba"`, length `2` — best correctly stays `2`.

**Why the slower-looking sibling never had this bug.** The alternative implementation — keep a set of characters currently in the window, and evict from the *front* with a `while` loop until the incoming character is no longer present — never needs this guard, because it never remembers anything about a position after that position has left the window. Every value the set-based version consults is, by construction, a member of the window right now:

```go
func lengthOfLongestSubstringSet(s string) int {
	inWindow := make(map[byte]bool)
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		for inWindow[s[right]] {
			delete(inWindow, s[left])
			left++
		}
		inWindow[s[right]] = true
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

The jump-based version is asymptotically no better (both are O(n) amortized) — its only advantage is fewer map operations per repeat. That's a real but small win, and it's exactly the win that has to be paid for with an explicit staleness check. Reaching for the "faster-looking" version by default, without noticing it introduced a new failure mode the plain version didn't have, is the actual trap.

**Patterns surfaced:** new — a memoized position is only valid evidence about *the window that existed when it was written*, not about the current window; using it to move a boundary requires checking it still refers to something inside the current window, the same way `pitfall-patterns.md` P16 requires a binary-search anchor to hold at every iteration, not just the one it was true for.

---

## Beat 2 — The Shrink-Timing Fork: Record While Valid, Not After Invalid

### Minimum Size Subarray Sum ([LeetCode 209](https://leetcode.com/problems/minimum-size-subarray-sum/))

Given positive integers and a target, return the length of the shortest contiguous subarray whose sum is `>= target`, or `0` if none exists.

`sliding-window.md`'s own table names two different shrink skeletons: "shrink after invalid, record after repair" (for longest-with-an-upper-bound problems) and "record while valid, then shrink" (for shortest-with-a-lower-bound problems, this one). They share almost every line of code, which makes it easy to reach for the wrong one.

**Attempt 1 — shrink while the window is still valid, then record unconditionally.** The instinct: grow `right`, and whenever the window is over target, shrink it as far as possible without going invalid, then whatever's left is a candidate window length for this `right` — so record it.

```go
// WRONG: records every right, even when the window was never valid at all
func minSubArrayLenWrong(target int, nums []int) int {
	left, sum, best := 0, 0, math.MaxInt32
	for right := 0; right < len(nums); right++ {
		sum += nums[right]
		for sum >= target {
			sum -= nums[left]
			left++
		}
		length := right - left + 1
		if length < best {
			best = length
		}
	}
	if best == math.MaxInt32 {
		return 0
	}
	return best
}
```

Counterexample (verified): `nums = [2,3,1,2,4,3]`, `target = 7`. `right=0`: `sum=2`; the `for sum>=7` loop never runs (2 < 7), so `left` stays `0`; the code still falls through to `length = 0-0+1 = 1` and records `best = 1`, even though the window `[2]` never once summed to `7`. The true answer is `2` (`[4,3]`); the reported `1` doesn't correspond to any valid window at all. **Why it fails:** the record line was copied from the "longest" skeleton, where recording after every `right` is correct because an empty-ish window is *trivially* valid there (sum `<= limit` with nothing added is fine). Here, "valid" is a lower bound the window has to actively earn — recording has to be gated behind the window having actually reached the target at least once this `right`, and this version never checks that.

**Attempt 2 — fix the guard, but shrink with `if` instead of `while`.** Once it's clear the record has to live *inside* the validity check, a natural next draft moves the record inside a single `if sum >= target` block and does one repair step, on the reasoning that "shrink by one, we're done, move on":

```go
// WRONG: shrinks by at most one step per right, even when multiple steps are needed
func minSubArrayLenIf(target int, nums []int) int {
	left, sum, best := 0, 0, math.MaxInt32
	for right := 0; right < len(nums); right++ {
		sum += nums[right]
		if sum >= target {
			length := right - left + 1
			if length < best {
				best = length
			}
			sum -= nums[left]
			left++
		}
	}
	if best == math.MaxInt32 {
		return 0
	}
	return best
}
```

Counterexample (verified): `nums = [1,1,1,1,1,100]`, `target = 100`. Sum climbs `1,2,3,4,5` (never `>= 100`), then at `right=5` jumps to `105`. The `if` fires exactly once: records `length = 5-0+1 = 6`, `best = 6`; shrinks once (`sum -= nums[0]=1`, `sum=104`, `left=1`); loop moves to the next `right`, but there is none — the array is exhausted. Reported answer: `6`. The true answer is `1` — the single element `100` alone is already `>= target`. The window `[1,5]` (sum `104`) still had four more shrinkable steps sitting right there, each one still valid, each one shorter, and the `if` never took a second look.

**What survives: shrink with a `while`, and record inside it, once per step.**

```go
func minSubArrayLen(target int, nums []int) int {
	left, sum, best := 0, 0, math.MaxInt32
	for right := 0; right < len(nums); right++ {
		sum += nums[right]
		for sum >= target {
			if right-left+1 < best {
				best = right - left + 1
			}
			sum -= nums[left]
			left++
		}
	}
	if best == math.MaxInt32 {
		return 0
	}
	return best
}
```

Hand-traced on both counterexamples above, this returns `2` and `1` respectively — matching the true answers. **One-line proof:** the `for` guard means the record line only ever executes while `sum >= target` is true, so every recorded length corresponds to an actually-valid window (fixing Attempt 1), and it re-checks the guard after every single shrink step instead of assuming one step is enough (fixing Attempt 2) — the same window can contribute several shrinking, still-valid records before it finally drops below target.

**Patterns surfaced:** new — a repair loop bounded by an invariant ("still valid," "still over capacity," "still violates the rule") has to be a `while`/`for` re-checked after every step, not a single `if`; violations don't arrive one unit at a time just because the loop variable moves one step at a time. (Compare `pitfall-patterns.md` P13, which is about a stack never getting flushed at all — this is the narrower case where the repair runs, but stops one step too early.)

---

## Beat 3 — Stress-Testing The Accepted Solution: What Does It Assume About Sign?

### Minimum Size Subarray Sum, Revisited

Beat 2's accepted solution is correct — for the problem as LeetCode actually states it, which restricts `nums` to positive integers. That restriction is doing real work, and the proof never says so out loud. Stress-test it by asking, in the spirit of `pitfall-patterns.md` P6: does this algorithm's correctness use the sign of the numbers, or only their relative order?

Feed the accepted solution from Beat 2 an input with one negative number: `nums = [1,-1,1,1,1]`, `target = 3`.

Trace: `right=0`: `sum=1`, not `>=3`. `right=1`: `sum=1+(-1)=0`, not `>=3`. `right=2`: `sum=0+1=1`. `right=3`: `sum=1+1=2`. `right=4`: `sum=2+1=3`; the `while` fires once: records `length = 4-0+1 = 5`, `best=5`; shrinks (`sum -= nums[0]=1`, `sum=2`, `left=1`); loop ends (`2 < 3`). Reported answer: `5`.

Enumerate every subarray of `[1,-1,1,1,1]` directly to find the true answer: sums by span are `1, -1, 1, 1, 1` (length 1), `0, 0, 2, 2` (length 2), `1, 1, 3` (length 3), `2, 2` (length 4), `3` (length 5). The only length-3 span that reaches `3` is indices `2..4` (`1,1,1`), and no length-1 or length-2 span does. The true minimum length is `3`, not `5` — the algorithm missed a shorter, genuinely valid window.

**Why it fails:** the two-pointer shrink is only sound because, for a fixed `left`, growing `right` can only ever move `sum` up, and for a fixed `right`, growing `left` can only ever move `sum` down — both directions monotonic. That's exactly what "positive integers only" buys the proof. The moment one element is negative, growing `right` can *decrease* `sum` (as it does at `right=1`, where `sum` drops from `1` to `0`), which means a window that looked unpromising at one `right` can become the shortest valid answer at a *later* `right` without the algorithm ever revisiting the `left` positions it already shrank past. The window `[2,4]` is never tested at all — by the time `right` reaches `4`, `left` is still sitting at `0` from a shrink that hasn't happened yet, and the single shrink step available (`left: 0 -> 1`) isn't enough to reach it.

This is not a new failure shape — it's the same one `pitfall-patterns.md` P6 already names for Shortest Subarray With Sum At Least K (`decision-archaeology-monotonic-stack-queue.md`, Beat 8), which needs prefix sums and a monotonic deque specifically *because* its array can contain negatives. Minimum Size Subarray Sum is the same problem with the "possibly negative" constraint removed — remove the constraint, and the two-pointer stops being valid for exactly the reason P6 already documents. There is no two-pointer fix for this; the deque-based rewrite in `decision-archaeology-monotonic-stack-queue.md` Beat 8 is the actual answer once negatives are on the table.

**Patterns surfaced:** P6 (domain-assumption creep — a second confirmed instance: the same "possibly negative" constraint break, now on the plain two-pointer form of the problem rather than its deque-based sibling).

---

## Beat 4 — The Same Assumption, One More Way: Contribution Counting And Zero

### Subarray Product Less Than K ([LeetCode 713](https://leetcode.com/problems/subarray-product-of-less-than-k/))

Given positive integers and `k`, count the number of contiguous subarrays whose product is `< k`.

This problem turns on a different dimension than the first three beats: `sliding-window.md`'s "count windows instead of returning one" row. Once the window `[left, right]` is valid, every subarray *ending at `right` and starting anywhere from `left` to `right`* is also valid (shrinking a valid product-under-`k` window can only lower the product further) — so the contribution of this `right` is `right - left + 1` new subarrays, not `1`.

**Attempt 1 — count `1` per valid `right`, not the full contribution.** Having just gotten the shrink loop right, it's tempting to treat "did this `right` reach a valid state" as a yes/no fact worth one point, the same way a validity check reads in Beats 1–3.

Counterexample (verified): `nums = [10,5,2,6]`, `k = 100`, counting `1` per `right` instead of `right-left+1`. The window is never invalid at `right=0` (`product=10`) or `right=1` (`product=50`); at `right=2` it hits `100`, shrinks once to `10` (`left=1`); at `right=3` it's `60`. Counting one point per `right` gives `4`. The true count, enumerating all ten subarrays of a four-element array, is `8`: every subarray is valid except `[10,5,2]` (product `100`) and `[10,5,2,6]` (product `600`). Undercounting by half isn't a rounding error — it's a different quantity entirely, one that only ever answers "how many `right` positions were ever valid," not "how many subarrays were."

**What survives: `count += right - left + 1` inside the same shrink-then-count skeleton.**

```go
func numSubarrayProductLessThanK(nums []int, k int) int {
	if k <= 1 {
		return 0
	}
	left, product, count := 0, 1, 0
	for right := 0; right < len(nums); right++ {
		product *= nums[right]
		for product >= k {
			product /= nums[left]
			left++
		}
		count += right - left + 1
	}
	return count
}
```

Hand-traced on `[10,5,2,6]`, `k=100`: `right=0`→`+1` (`count=1`); `right=1`→`+2` (`count=3`); `right=2`→ shrink to `product=10`, `+2` (`count=5`); `right=3`→`+3` (`count=8`). Matches the enumerated true answer.

**Stress-test: does this algorithm's correctness use positivity, the same way Beat 3's did?** Feed it a zero. `nums = [6,0,2]`, `k = 3`. `right=0`: `product=6`, shrinks once (`product /= 6 = 1`, `left=1`), `1 < 3` stops the loop; `count += 0-1+1 = 0`. `right=1`: `product = 1*0 = 0`; `0 < 3`, no shrink; `count += 1-1+1 = 1` (`count=1`). `right=2`: `product = 0*2 = 0`; `count += 2-1+1 = 2` (`count=3`). Reported: `3`.

Enumerate the six subarrays of `[6,0,2]` directly: `[6]=6` (invalid), `[0]=0` (valid), `[2]=2` (valid), `[6,0]=0` (valid), `[0,2]=0` (valid), `[6,0,2]=0` (valid). True count: `5`. The algorithm undercounts by `2` — it never credits `[6,0]` or `[6,0,2]`, both of which are valid *only because the zero at index 1 makes their product zero*.

**Why it fails, and why it's the same shape as Beat 3:** the shrink loop advanced `left` from `0` to `1` at `right=0`, on the correct grounds that `[6]` alone is already `>= k`. That advance is permanent — the two-pointer never moves `left` backward. But at `right=1`, multiplying by `0` doesn't just fail to grow the product, it *collapses* it, making every subarray starting anywhere at or before `right=1` — including ones starting back at index `0`, which `left` has already abandoned — instantly valid. The proof that "shrinking is safe and never needs to be undone" depends on the product only ever moving up when `right` grows, which is what positive integers guarantee and what a single `0` (or a negative value, which would flip the product's sign instead of collapsing it) breaks. It is the identical mechanism as Beat 3 — monotonicity of the running aggregate as the window grows — surfacing through counting instead of through a missed shortest-length answer.

**Patterns surfaced:** P6 (domain-assumption creep — a third confirmed instance, and a variant worth naming on its own: here it isn't a negative value that breaks monotonicity, it's a *zero*, which collapses the aggregate instead of reversing its direction; a two-pointer's "never revisit `left`" guarantee depends on the aggregate never moving down when `right` grows, and both a negative addend and a zero factor violate that, by different arithmetic).

---

## 5. Interview Script: The Fork Checklist

State these out loud before writing sliding-window code, for this problem or any that resembles it:

```text
1. Boundary shape: fixed length (only right moves) or variable length (left repairs a violation)?
   Name it from sliding-window.md's table before writing the shrink condition.
2. If left ever jumps by more than one step using a remembered position (a last-seen index, a
   cached bound), does that position still refer to something inside the *current* window? A
   memoized value is evidence about the window that existed when it was written, not the current
   one — clamp the jump, don't trust the memory.
3. Longest-with-an-upper-bound and shortest-with-a-lower-bound share nearly every line of code but
   need opposite record timing: shrink-after-invalid/record-after-repair for the first, record-
   while-valid/then-shrink for the second. State which one this problem is before reusing a
   skeleton that looks familiar.
4. Is the repair step a while, re-checked after every single move, or an if that assumes one step
   is always enough? Violations don't arrive one unit at a time just because right advances one
   step at a time.
5. Does correctness ever rely on the running aggregate (sum, product, count) being monotonic as the
   window grows or shrinks? If so, name what guarantees that monotonicity in the problem's stated
   constraints (usually non-negativity), and ask what a zero or a negative value would do to it —
   a zero can collapse an aggregate instead of reversing it, which breaks a two-pointer's "never
   revisit left" guarantee by a different mechanism than a negative value does, but breaks it all
   the same.
6. If counting windows instead of returning one, is the contribution per right the full
   right-left+1, or did the count line quietly shrink back to a single validity check?
```

Every line above maps to one beat in this note, and lines 2 and 4 name failure shapes general enough that they've been promoted to `pitfall-patterns.md` as new entries. Line 5 is not new — it's `pitfall-patterns.md` P6, now confirmed a third time, twice in this note alone.

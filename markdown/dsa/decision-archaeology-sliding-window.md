# Decision Archaeology: Sliding Window — Roads Not Taken

Companion to `sliding-window.md`. That note teaches the accepted shape for each step of the sliding-window decision tree. This note simulates the candidate arriving there — the first instinct, why it's attractive, the counterexample that kills it, and what's left standing once the wrong turns are ruled out. `sliding-window.md` already lists its own pitfall table at the end; this note is where those one-line warnings get a concrete counterexample and a name in the shared catalog behind them.

This note follows the same method as `decision-archaeology.md` (the greedy companion): every wrong turn below is backed by a verified counterexample, not an assertion, and every dissection ends by naming which reusable shape it surfaced, tagged against `pitfall-patterns.md` — the same append-only catalog that note feeds. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would.
2. Play the candidate — write the *first* approach that feels natural, and say why it feels natural.
3. Break the attempt with a concrete, verified counterexample, including the step-by-step trace where the trace itself is the point.
4. Once the idea is right, stress-test the *implementation* for a different kind of mistake: not "wrong idea," but "right idea, wrong detail."
5. Name the reusable pattern(s), tagged `P#` against the catalog.

> The template proofs and the accepted code for these problems live in `sliding-window.md`. This note doesn't re-derive those — it's upstream of them, the messy search before the template was clean enough to name a step number.

---

## Step 4 — Map Jump: Longest Substring Without Repeating Characters (LeetCode 3)

Return the length of the longest substring of `s` with no repeated character.

**Attempt 1 — jump `left` the instant the incoming character has been seen before, without checking *where*.** The map-jump idea itself is the right one, and it is genuinely an upgrade over shrinking one step at a time: instead of removing characters from `left` one by one until the duplicate is gone, remember the last index each character was seen at and jump `left` straight past it. Once a candidate has that idea, the natural first line of code is `if prev, ok := last[c]; ok { left = prev + 1 }` — react to "have I seen this character at all," because that's the fact the map was built to answer.

```go
func buggyLengthOfLongestSubstring(s string) int {
	last := make(map[byte]int)
	left := 0
	best := 0
	for right := 0; right < len(s); right++ {
		c := s[right]
		if prev, ok := last[c]; ok {
			left = prev + 1 // BUG: no check that prev is still inside [left, right)
		}
		last[c] = right
		if length := right - left + 1; length > best {
			best = length
		}
	}
	return best
}
```

Counterexample (verified): `s = "abba"`. Trace: `right=0 ('a')` — unseen, `last['a']=0`, window `[0,0]`, length 1. `right=1 ('b')` — unseen, `last['b']=1`, window `[0,1]`, length 2, `best=2`. `right=2 ('b')` — seen at `1`, jump `left=2`, window `[2,2]`, length 1. `right=3 ('a')` — seen at `0`, jump `left=0+1=1`. But `left` was already `2` — the jump *moves `left` backward* to `1`. Window is now reported as `[1,3]` = `"bba"`, length 3, and `best` becomes 3. `"bba"` contains a duplicate `'b'` — the reported window isn't even valid, let alone longest. `sliding-window.md`'s own accepted code and a full brute-force scan both confirm the true answer is 2 (`"ab"` or `"ba"`).

**Why it's tempting and wrong:** the map records the *last* time a character was seen, full stop — it says nothing about whether that sighting is still inside the current window or was evicted by an earlier jump. `last['a'] = 0` is true and unambiguous as a fact about the string, but by the time `right` reaches index 3, `left` has already moved past index 0 for an unrelated reason (the `'b'` collision at index 2) — the character `'a'` at index 0 isn't in the window anymore, and jumping to it as if it still mattered runs `left` backward, which can never be correct: a valid window's left edge only ever moves forward.

**What survives — jump only if the remembered index is still live:**

```go
func lengthOfLongestSubstring(s string) int {
	last := make(map[byte]int)
	left := 0
	best := 0
	for right := 0; right < len(s); right++ {
		c := s[right]
		if prev, ok := last[c]; ok && prev >= left { // only jump if prev is inside the window
			left = prev + 1
		}
		last[c] = right
		if length := right - left + 1; length > best {
			best = length
		}
	}
	return best
}
```

Reasoning (from the tutorial): if `s[right]` last appeared at `prev` and `prev` is inside `[left, right-1]`, then every start from `left` through `prev` would create a duplicate, so the earliest valid start is `prev+1`. If `prev` is *not* inside the current window — it was evicted by some other jump already — then `s[right]` isn't actually a duplicate of anything currently in the window, and `left` must not move at all.

**Remaining implementation details:**

- **`left` is monotonic, and that's the invariant the bug actually breaks.** Every correct sliding-window pass in the tutorial relies on `left` only ever increasing — it's what makes the total work `O(n)` (each index enters and leaves the window at most once) and what makes "window `[left, right]`" a well-defined, non-overlapping-with-its-past-selves range. `prev >= left` is not a cosmetic guard; it's the single line standing between "monotonic pointer" and "pointer that can walk backward and silently re-admit an evicted region."
- **The bug is silent, not a crash.** `buggyLengthOfLongestSubstring` runs to completion and returns a plausible-looking integer (3, in this case) — a candidate who doesn't hand-trace a repeat-of-a-repeat case like `"abba"` can easily ship this. A single map lookup with no distinct-character repeats, e.g. `s = "abc"`, never exercises the bug at all (every `ok` is false), which is exactly why a shallow smoke test can pass while this is still broken.
- **Domain — byte-indexed map generalizes for free.** The proof only compares `prev` to `left` as integers; it never assumes ASCII, a fixed alphabet, or a `[256]int` array instead of a `map[byte]int`. Swapping the map for a fixed-size array (valid for the common byte-alphabet constraint) doesn't change any of the above — only the storage, not the liveness check.

**Patterns surfaced:** P13 (new — see `pitfall-patterns.md`: a cached position trusted without checking it's still live in the current window; the map here is the same shape as `last[]` in Partition Labels, but Partition Labels only ever reads its cache to *extend forward*, never to *jump `left` backward*, which is exactly the direction where staleness bites).

---

## Step 6 — Shortest Valid Window: Minimum Size Subarray Sum (LeetCode 209)

Given an array of positive integers and a target, return the length of the shortest contiguous subarray with sum `>= target`, or `0` if none exists.

**Attempt 1 — shrink while the window is valid, but record the length after the shrink loop instead of during it.** `sliding-window.md` is explicit that shortest-window problems shrink for a different reason than longest-window ones — not damage control, but optimization, since the window is already valid and shrinking looks for something smaller. A candidate who has correctly internalized "shrink while valid" but is still thinking in the longest-window shape (`repair, *then* record` — Step 3's pattern) reaches for the same layout out of habit: do the shrinking first, check the length once it's done.

```go
func buggyMinSubArrayLen(target int, nums []int) int {
	left := 0
	sum := 0
	best := len(nums) + 1
	for right := 0; right < len(nums); right++ {
		sum += nums[right]
		for sum >= target {
			sum -= nums[left]
			left++
		}
		length := right - left + 1 // BUG: recorded unconditionally, whether or not sum ever reached target
		if length > 0 && length < best {
			best = length
		}
	}
	if best == len(nums)+1 {
		return 0
	}
	return best
}
```

Counterexample (verified, minimal): `target=7, nums=[2,3,1,2,4,3]`. Trace: `right=0`, `sum=2`. `2 < 7`, so the `for sum >= target` loop body never runs even once — the window has never been valid. The buggy line still executes unconditionally afterward: `length = 0-0+1 = 1`, and `best` becomes `1`. No later step can beat a best of `1`, so the function returns `1`. The true minimum length (confirmed by both the tutorial's correct code and brute force over every subarray) is `2`, from `[4,3]`. **`1` isn't just wrong, it's not even a valid answer** — no single element in this array is `>= 7`.

Richer version (verified, random-search-discovered): `target=16, nums=[7,1,5,9,8,7,5]`. Same failure at the very first index: `sum=7 < 16`, shrink loop never fires, `length=1` gets recorded as if it were an answer, and `best` is pinned at `1` for the rest of the pass. Brute force confirms the true minimum is `2` (`[9,8]`, sum `17`).

**Why it fails:** the buggy line has no idea whether the `for sum >= target` loop ever executed. When it doesn't (the window was never valid at this `right`), `left` and `sum` are exactly what they were before — an *invalid* window — and computing `right-left+1` measures the length of that invalid window, not a real candidate. When the loop *does* execute one or more times, the line runs immediately after the last shrink, meaning it measures the window one step *past* the last valid state — the loop's own exit condition (`sum < target`) is proof that what's being measured is no longer valid either. There is no point at which code positioned after the loop is looking at a window the loop actually certified.

**What survives — record inside the loop, before each removal:**

```go
func minSubArrayLen(target int, nums []int) int {
	left := 0
	sum := 0
	best := len(nums) + 1
	for right := 0; right < len(nums); right++ {
		sum += nums[right]
		for sum >= target {
			if length := right - left + 1; length < best {
				best = length
			}
			sum -= nums[left]
			left++
		}
	}
	if best == len(nums)+1 {
		return 0
	}
	return best
}
```

Reasoning (from the tutorial): every positive-number array has the property that expanding `right` never decreases `sum` and removing `nums[left]` never increases it, so once `sum >= target`, every window along the shrink — right up until the last one that still satisfies the target — is a real, valid, strictly-shrinking candidate. Recording *before* each removal is what makes "shrink while valid" also mean "every shrink step is a checked candidate," not just a search for when to stop.

**Remaining implementation details:**

- **The bug and the fix agree exactly when the shrink loop runs at least once *and* the recorded window happens to still be the smallest — which is common enough to pass a weak test suite.** On an array that's valid from index `0` onward with no early invalid prefix (e.g. `target=3, nums=[1,2,3]` — `sum` hits `3` immediately at `right=1`), the buggy version's post-loop length can coincide with the correct minimum by accident. The two examples above were chosen specifically because the very first index is *not yet valid* — that's the condition that turns the coincidence into a visible, verified failure.
- **`best == len(nums)+1` as the sentinel, not `0` or `-1`.** Using `0` as "not found yet" would collide with a genuine (impossible, since lengths are always `>= 1`) zero-length window, and using a boolean flag is extra state the sentinel value avoids. `len(nums)+1` is guaranteed larger than any real window length, so the final comparison is a plain equality check with nothing else to special-case.
- **Domain — positivity is load-bearing, and the tutorial says so.** The whole "shrink while valid" proof depends on `sum` moving monotonically in each direction; `sliding-window.md` Step 15 covers what replaces this the moment negative numbers are allowed (prefix sums plus a monotonic deque). Worth restating before reusing this exact function on a variant that doesn't guarantee positive values.

**Patterns surfaced:** P14 (new — see `pitfall-patterns.md`: recording the answer at a point in the loop where the invariant that makes it valid no longer holds — whether because the loop never ran, or because it just ran one iteration too many). P6 (positivity is a stated domain guarantee this proof leans on directly, not incidentally).

---

## Step 11 — Fixed Window With A Monotonic Deque: Sliding Window Maximum (LeetCode 239)

Return the maximum value in every contiguous subarray of size `k`.

**Attempt 1 — build the decreasing deque correctly, but drop the expiry check.** The back-pop rule (`nums[deque[len(deque)-1]] <= nums[right]` pops the back) is the part of this technique that feels like the "real" idea — it's what makes the front of the deque the current maximum, and it's easy to convince yourself it's the whole mechanism. A candidate who derives that half correctly can plausibly skip the other half: nothing about "keep a decreasing deque of indexes" obviously screams that indexes can go stale just by the window sliding past them, if no back-pop ever removes them.

```go
func buggyMaxSlidingWindow(nums []int, k int) []int {
	deque := make([]int, 0, len(nums))
	ans := make([]int, 0, len(nums)-k+1)
	for right := 0; right < len(nums); right++ {
		for len(deque) > 0 && nums[deque[len(deque)-1]] <= nums[right] {
			deque = deque[:len(deque)-1]
		}
		deque = append(deque, right)
		// BUG: no `for len(deque) > 0 && deque[0] <= right-k { deque = deque[1:] }`
		if right >= k-1 {
			ans = append(ans, nums[deque[0]])
		}
	}
	return ans
}
```

Counterexample (verified): `nums = [5,3,2,1,1,1], k=3`. Trace: `right=0` pushes index `0` (val `5`), deque `[0]`. `right=1`, val `3`: back-pop checks `nums[0]=5 <= 3`? No — `3` never gets a chance to evict `5`. Push: deque `[0,1]`. `right=2`, val `2`: back is `nums[1]=3 <= 2`? No. Push: deque `[0,1,2]`. Window `[0,2]` is the first full window; `nums[deque[0]] = nums[0] = 5` — correct so far, since index `0` genuinely is inside `[0,2]`. `right=3`, val `1`: no back-pop, push: deque `[0,1,2,3]`. Window is now `[1,3]`, and index `0` is *outside* it — but without an expiry check, `deque[0]` is still `0`, and the function reports `nums[0] = 5` as the max of `[3,2,1]`. The true max of that window is `3`. This repeats for every remaining window: the buggy function returns `[5,5,5,5]` for all four windows; the tutorial's correct code and a brute-force max-per-window both return `[5,3,2,1]`.

**Why it's a sharper mistake than a boundary slip:** the back-pop rule alone is a complete, self-consistent piece of logic — it never crashes, never produces an out-of-range index, and on a description like *"a decreasing sequence never gets its front element replaced by the back-pop rule alone,"* it's easy to see why a candidate could believe the deque is already correctly maintained. The bug is a missing rule, not a broken one: nothing in the back-pop condition has any way to know that an index has aged out of the window by *position*, because back-pop only ever compares *values*.

**Why the canonical practice-ladder example doesn't catch this.** Run the same buggy function on `nums=[1,3,-1,-3,5,3,6,7], k=3` — the standard example this exact problem is usually taught with — and it returns `[3,3,5,5,6,7]`, identical to the correct output. In that specific array, every index that should have expired also happens to get evicted by a back-pop first, because the values are volatile enough that nothing stale ever survives to the front. A candidate who tests only against the one example memorized from the tutorial would ship this bug with a passing test.

**What survives — expire by index before maintaining the value invariant:**

```go
func maxSlidingWindow(nums []int, k int) []int {
	deque := make([]int, 0, len(nums))
	ans := make([]int, 0, len(nums)-k+1)
	for right := 0; right < len(nums); right++ {
		for len(deque) > 0 && deque[0] <= right-k { // expire by POSITION
			deque = deque[1:]
		}
		for len(deque) > 0 && nums[deque[len(deque)-1]] <= nums[right] { // maintain by VALUE
			deque = deque[:len(deque)-1]
		}
		deque = append(deque, right)
		if right >= k-1 {
			ans = append(ans, nums[deque[0]])
		}
	}
	return ans
}
```

Reasoning (from the tutorial): the deque is maintaining *two* separate invariants at once — indexes still inside the window (a positional fact, enforced by expiry) and values in decreasing order among what's left (a value fact, enforced by back-pop). They're independent checks over independent dimensions of the same stored index; dropping either one leaves the other's guarantee intact but incomplete.

**Remaining implementation details:**

- **Order between the two loops doesn't matter for correctness, only for which one runs first on a given index — verified.** Running the expiry check before or after the back-pop check on the same input produces identical output in both orders, because they operate on disjoint conditions (position vs. value) and a single index is never simultaneously the target of both on the same iteration in a way that changes the outcome.
- **Store indexes, not values — this note's counterexample depends on it.** If the deque stored raw values instead of indexes, there would be no `deque[0] <= right-k` check possible at all — the expiry check is only expressible because the deque remembers *where* each surviving candidate came from, not just what it was worth. This is exactly why `sliding-window.md` calls out "indexes tell you when an item expires" as a design decision, not an implementation detail.
- **`k > len(nums)` and `k <= 0` are guarded up front in the tutorial's version** (`return nil`), sidestepping a window that can never be filled; worth restating as a precondition check rather than trusting the loop's `right >= k-1` guard to somehow degrade gracefully — it does, but only because `ans` correctly stays empty, not because the deque logic itself handles it specially.

**Patterns surfaced:** P5 (dropping the entire expiry check, not a boundary operator inside it, is the same broadened shape already logged against Remove Duplicate Letters in `decision-archaeology.md` — a whole safety condition missing, with nothing that crashes to reveal it, and a canonical test input that happens not to exercise the gap).

---

*This note is a growing companion to `sliding-window.md`, the way `decision-archaeology.md` is to the greedy tutorial. It currently covers Steps 4, 6, and 11 of that tutorial's decision tree — the map-jump, shortest-window, and fixed-window-deque techniques. The remaining steps (frequency debt, at-most/at-least counting, exactly-K via subtraction, bitmask windows, complement windows, and the negative-number prefix-sum escape hatch) are open for a future pass. `pitfall-patterns.md` holds the reusable shapes extracted along the way — new problems from this note or any future one keep growing that catalog.*

# Decision Archaeology: Sliding Window, Repair By Repair

Companion to `sliding-window.md`. That note reduces every variant to one primitive — "`right` moves forward exactly once. window state is updated when `right` enters. `left` either is derived from `right`, or moves forward to repair the window" — and shows how each named problem is one small change to that primitive: fixed vs variable length, shrink-to-repair vs shrink-to-optimize, a scalar vs a frequency table, a step-by-step shrink vs a map jump. Once the shape is named, the code the tutorial shows is close to mechanical. What isn't mechanical is the repair step itself: exactly which index leaves, whether one repair is enough, whether a remembered position is still inside the window, whether "the requirement is met" means *present* or means *enough copies*. Every one of those is a place the tutorial's clean code hides a decision a candidate has to make correctly on their own, in real time, with nothing crashing to tell them they got it wrong.

The wrong turns below are not a checklist, for the reason `decision-archaeology.md` gives for its own: there is no complete list of ways a candidate can mis-repair a window, and there never will be. What's worth keeping is the shape underneath a wrong turn once it recurs. Every beat ends by naming the pattern(s) it surfaced, tagged `P#` against `pitfall-patterns.md` — the same append-only catalog `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, and `decision-archaeology-binary-search.md` feed. Three patterns below are new to that catalog (`P18`, `P19`, `P20`); the other two are sliding window wearing a shape the catalog already had a name for.

## 0. How Each Dissection Works

For every problem:

1. State it the way `sliding-window.md` does, and name which step of its five-question decision tree it sits on (fixed vs variable, repair-to-legal vs shrink-to-optimize, scalar vs frequency state).
2. Play the candidate — write the *first* thing that feels natural, and say why it's tempting. Reusing the previous section's idiom on the current problem isn't a dumb mistake; it's the most available tool in hand.
3. Break the attempt with a concrete, verified counterexample — an actual input, traced through the actual (buggy) code, with the actual wrong number or string it produces. Every counterexample below was run in Go, not eyeballed.
4. Repeat with the next instinct until the accepted solution — usually the tutorial's own code, quoted directly — is the only thing left standing.
5. Stress-test the surviving implementation for a second kind of mistake: not "wrong idea," but "right idea, quietly wrong detail."
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Fixed Window: A Boundary Decision That Isn't Supposed To Exist

### Maximum Sum Subarray of Size K

`sliding-window.md` states this as: "Find the maximum sum of any subarray of length k." It's the tutorial's first example specifically because a fixed window has no repair decision at all — `left` is never chosen, it's computed as `right - k`.

**Attempt 1 — apply the general variable-window skeleton (the tutorial's own Section 2 idiom) to a problem that doesn't need it.** Once a candidate has internalized "grow with `right`, repair with `left`," it's tempting to reach for that shape everywhere, including here: accumulate from `right := 0`, and gate the "subtract the outgoing element" step behind some condition that feels like it means "once a full window exists."

```go
// WRONG: manufactures a boundary decision the fixed-window problem doesn't have
func maxSumOfSizeKBuggy(nums []int, k int) int {
	sum, best := 0, 0
	first := true
	for right, v := range nums {
		sum += v
		if right > k { // meant "a full window has already passed"; off by one
			sum -= nums[right-k]
		}
		if right >= k-1 {
			if first || sum > best {
				best, first = sum, false
			}
		}
	}
	return best
}
```

Counterexample (verified): `nums = [2,1,5,1,3,2], k = 3`. Brute force, and the tutorial's own primed-window version, both give `9` (the window `[5,1,3]`). This version reports `11`.

Trace: at `right = 4`, the true window `[2,3,4]` sums to `5+1+3 = 9`. The buggy loop has only subtracted `nums[1]` by this point — `right > k` first fires at `right = 4`, one step later than it should — so the running `sum` still carries `nums[0]`. What gets reported as a length-3 window is actually `nums[0]+nums[2]+nums[3]+nums[4] = 2+5+1+3 = 11`: four elements, two of them not even adjacent to each other, masquerading as a window of size `k`.

**Why the instinct is genuinely tempting, not just careless:** the fixed-window shortcut (`right - k`, no conditional) only looks obvious in hindsight. A candidate who has just been taught "the window repairs itself with a condition on `left`" has to actively recognize that *this specific problem* has no invalid state to detect — the window is always exactly the right size by construction — and that recognizing this is itself the decision, not a detail to paper over with a threshold.

**What survives — the tutorial's own construction:** prime the sum with the first `k` elements before the loop starts, so `right - k` is pure arithmetic from the first iteration, never a threshold to guess at:

```go
func maxSumOfSizeK(nums []int, k int) int {
	if k <= 0 || k > len(nums) {
		return 0
	}
	sum := 0
	for i := 0; i < k; i++ {
		sum += nums[i]
	}
	best := sum
	for right := k; right < len(nums); right++ {
		sum += nums[right]   // enter
		sum -= nums[right-k] // leave
		if sum > best {
			best = sum
		}
	}
	return best
}
```

**One-line proof:** `right - k` is not a claim about when a window has "become full" that could be off by one — it is, by construction, the index exactly `k` behind `right`, true on every iteration once the loop itself starts at `right = k`. There is no threshold to get right because the arithmetic never needed one.

**Remaining implementation details:**

- `best` is initialized from the *first* complete window's sum, not `0` — with all-negative input, initializing at `0` would report a spurious empty-window max that no real window achieves.
- Negative numbers are safe here for the same reason they're safe in Non-overlapping Intervals' end-time sort (`decision-archaeology.md`, P6): the arithmetic only ever adds and subtracts specific elements, never depends on sign.
- `k > len(nums)` is a domain guard the fixed-window shape needs precisely because there's no repair loop to fail gracefully if the window can never form.

**Patterns surfaced:** P5 (an unstated boundary — "when does the leaving index start applying" — quietly picked by feel instead of derived from the loop's own arithmetic, the same shape as the Non-overlapping Intervals vs. Minimum Arrows convention mismatch, just self-inflicted here rather than borrowed from a neighboring problem).

---

## Beat 2 — Variable Window: A Remembered Position Can Be Behind The Live Edge

### Longest Substring Without Repeating Characters ([LeetCode 3](https://leetcode.com/problems/longest-substring-without-repeated-characters/))

Return the length of the longest substring of `s` with no repeated character. `sliding-window.md` Section 4 solves this by having a map do more than count — it remembers the *last seen index* of each character, so `left` can jump instead of walking one step at a time.

**Attempt 1 — jump `left` to `last[c] + 1` the moment `c` is seen again, unconditionally.** The map already stores exactly where the repeat happened; using that index directly to relocate `left` reads as a direct implementation of "no repeats allowed in `[left, right]`."

```go
// WRONG: trusts a remembered index even when it's stale (already left the window)
func lengthOfLongestSubstringBuggy(s string) int {
	last := map[byte]int{}
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		c := s[right]
		if idx, ok := last[c]; ok {
			left = idx + 1 // no check that idx is still >= left
		}
		last[c] = right
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

Counterexample (verified): `s = "abba"`. Correct answer is `2`. This version reports `3`.

Trace: `right=0 'a'` — nothing remembered, `left=0`. `right=1 'b'` — nothing remembered. `right=2 'b'` — remembered at `1`, so `left = 1+1 = 2`; window is now `[2,2] = "b"`. `right=3 'a'` — remembered at `0`, from *before* `left` moved to `2`. The buggy line sets `left = 0+1 = 1` anyway — moving `left` **backward**, from `2` to `1`. The reported window `[1,3] = "bba"` has length `3` and visibly contains a repeated `'b'`; it was never a valid answer at all, just an artifact of trusting a stale memory over the window's own current state.

**Why the instinct is tempting, and exactly where it stops being right:** the very first time a character repeats *inside* the live window, `last[c] + 1` is correct — that's precisely what makes this technique work at all instead of needing a step-by-step shrink. It only breaks once a character's last-seen index is left over from *before* the window's current start, i.e. once some other character's repair has already advanced `left` past it. At that point the "repeat" the map is reporting isn't inside the window anymore — it isn't a repeat.

**What survives — the tutorial's own guard**, which refuses the jump unless the remembered index is still live:

```go
func lengthOfLongestSubstring(s string) int {
	last := make(map[byte]int)
	left := 0
	best := 0
	for right := 0; right < len(s); right++ {
		c := s[right]
		if prev, ok := last[c]; ok && prev >= left {
			left = prev + 1
		}
		last[c] = right
		length := right - left + 1
		if length > best {
			best = length
		}
	}
	return best
}
```

Second confirmation (verified): `s = "tmmzuxt"` — correct answer `5` (`"mzuxt"`); the unguarded version reports `6`, for the same reason: the remembered index of the first `'t'` (position `0`) is stale by the time the second `'t'` appears at position `6`, and jumping to it directly overrides a `left` that has already moved well past it.

**Why the jump is safe once guarded:** if `s[right]` last appeared at `prev`, and `prev` is inside `[left, right-1]`, then every candidate start from `left` through `prev` would include that duplicate — so the earliest legal start is `prev + 1`. If `prev < left`, that duplicate already fell out of the window through some earlier repair, and the current `left` is already the tighter, correct bound; overwriting it with anything smaller is pure regression.

**Remaining implementation details:**

- An equivalent, slightly more defensive fix is `left = max(left, prev+1)` instead of a guarded `if` — same effect, and it reads correctly even if a future edit removes the `ok &&` check by accident.
- Empty string and single-character strings are trivially correct — the map starts empty, the guard never fires.
- Domain: the jump never inspects the *value* of `c`, only equality and position, so it generalizes untouched to runes, generic comparable types, or a two-pointer array variant — this is a P6-style observation (domain-agnostic proof) worth stating rather than assuming.

**Patterns surfaced:** P18 (new) — a remembered position pulled from a map is a historical fact, not a live one; using it to relocate a monotonically-advancing frontier is only safe once it's clamped against where the frontier currently stands, because the record can predate the frontier's last move.

---

## Beat 3 — Shrinking To Repair Is Not Shrinking To Optimize

### Minimum Size Subarray Sum ([LeetCode 209](https://leetcode.com/problems/minimum-size-subarray-sum/))

Given positive integers, find the minimum length of a contiguous subarray with sum `>= target`. `sliding-window.md` Section 6 names the fork explicitly: "for longest problems, shrinking is damage control... for shortest problems, shrinking is optimization: the window is already valid, so try to make it smaller."

**Attempt 1 — shrink once per `right`-step, the same cardinality as the longest-window family.** Sections 1–5 all train a single decision per growth step: grow, check, maybe repair once, move on. It's a reasonable generalization to carry that cardinality into the shortest-window family too — check whether the window is valid, and if so, do the obvious optimization: drop one element off the left and record.

```go
// WRONG: records only the first (widest) valid window at each right, not every one
func minSubArrayLenIf(nums []int, target int) int {
	left, sum, best := 0, 0, -1
	for right, v := range nums {
		sum += v
		if sum >= target {
			if best == -1 || right-left+1 < best {
				best = right - left + 1
			}
			sum -= nums[left]
			left++
		}
	}
	if best == -1 {
		return 0
	}
	return best
}
```

Counterexample (verified): `nums = [1,1,1,10,1,1], target = 10`. Brute force gives `1` (the singleton `[10]`). The `while`-based version below also gives `1`. This `if`-based version reports `4`.

Trace: at `right = 3` (value `10`), the window `[0,3]` sums to `13 >= 10` — valid. But so is `[1,3]` (sum `12`), `[2,3]` (sum `11`), and `[3,3]` (sum `10`, the true answer) — four *different* valid windows all end at `right = 3`, one for every position `left` can occupy before the sum finally drops under `10`. The `if` version checks validity once, records the widest of those four (`length 4`), shrinks by exactly one element, and moves on to `right = 4` — it never re-checks whether the now-narrower window is *still* valid, so it never sees the three narrower, better candidates sitting right behind it.

Second confirmation (verified) — LeetCode's own canonical example, not a contrived worst case: `nums = [2,3,1,2,4,3], target = 7`. Brute force and the `while` version both give `2`; the `if` version gives `4`.

**Why this is a different mistake than a longest-window `if`/`for` mix-up, not the same one in disguise:** in the *longest* family (`for zeros > k`, `for windowLen - maxFreq > k`), shrinking exists to restore a broken invariant, and the loop stops the instant it's restored — there's one thing to fix. In the *shortest* family, shrinking exists to explore every window that's already valid, in search of the narrowest one; each removal produces a brand-new candidate that has to be checked on its own terms, not just a repaired state to move on from. Reaching for a single conditional here isn't reusing the wrong operator — it's reusing the wrong *idiom*, damage-control cardinality applied to an optimization loop.

**What survives — the tutorial's own `for sum >= target` loop**, which keeps recording as long as the window stays valid, not just once:

```go
func minSubArrayLen(target int, nums []int) int {
	left := 0
	sum := 0
	best := len(nums) + 1
	for right := 0; right < len(nums); right++ {
		sum += nums[right]
		for sum >= target {
			length := right - left + 1
			if length < best {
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

**One-line proof:** because every value is positive, shrinking `left` strictly decreases `sum` and strictly decreases window length — so the sequence of windows produced while `sum >= target` holds is a strictly narrowing chain of valid candidates, and the loop only stops at the first one that would actually go invalid. Recording inside the loop, before that last shrink, catches every member of the chain; recording once outside it catches only the first.

**Remaining implementation details:**

- This proof is explicitly positive-only (`sliding-window.md` says so directly): with negative numbers, shrinking `left` no longer monotonically decreases `sum`, so a smaller window is no longer guaranteed reachable by shrinking further — the fix is prefix sums plus a monotonic deque, a different technique, not a patched two-pointer.
- The sentinel `len(nums)+1` (rather than `0` or `-1`) for "no valid window found" avoids a magic value colliding with a real answer, and is unwound explicitly before returning.
- Tie safety: if two different windows achieve the same minimal length, which one `best` ends up recording is irrelevant — the problem asks for a length, not a specific window, so this tie is safe by construction, no secondary key needed.

**Patterns surfaced:** P19 (new) — shrinking to repair a broken invariant (longest-window family) stops correctly at the first legal state reached; shrinking to optimize an already-valid window (shortest-window family) must keep recording every legal state encountered along the way, because more than one valid window can share the same `right`. Collapsing the second shape into the first — one check, one shrink, move on — silently drops every candidate narrower than the one first found.

---

## Beat 4 — Presence Is Not The Same Requirement As Count

### Minimum Window Substring ([LeetCode 76](https://leetcode.com/problems/minimum-window-substring/))

Return the smallest substring of `s` that contains every character *copy* required by `t` — `sliding-window.md` is explicit that this is "not a set membership problem, it is a multiset coverage problem": if `t = "AABC"`, the window needs two `A`s, not one.

**Attempt 1 — track which required characters have been *seen*, not how many copies are *owed*.** The natural first reading of "does the window contain everything `t` needs" is a presence check: has each distinct character in `t` shown up in the window at least once? It's attractive because it's simpler state (a boolean per character instead of a running count) and it's exactly correct for the version of this problem where `t` has no duplicate letters.

```go
// WRONG: "have I seen this required character" instead of "have I seen enough copies"
func minWindowBuggy(s, t string) string {
	need := map[byte]int{}
	for i := 0; i < len(t); i++ {
		need[t[i]]++
	}
	window := map[byte]int{}
	have, required := 0, len(need)
	left, bestLen, bestStart := 0, -1, 0
	for right := 0; right < len(s); right++ {
		c := s[right]
		window[c]++
		if _, ok := need[c]; ok && window[c] == 1 { // presence: fires once per character
			have++
		}
		for have == required {
			if bestLen == -1 || right-left+1 < bestLen {
				bestLen, bestStart = right-left+1, left
			}
			lc := s[left]
			window[lc]--
			if _, ok := need[lc]; ok && window[lc] == 0 { // presence: only clears at zero
				have--
			}
			left++
		}
	}
	if bestLen == -1 {
		return ""
	}
	return s[bestStart : bestStart+bestLen]
}
```

Counterexample (verified): `s = "aa", t = "aa"` — `t` needs two `'a'` copies. The correct answer is `"aa"`. This version reports `"a"`: the moment the first `'a'` enters the window, `window['a']` becomes `1`, the presence check fires (`have == required`), and the shrink loop immediately accepts a one-character window as satisfying a two-character requirement.

Second confirmation (verified), showing the failure isn't confined to a minimal case: `s = "aaaaaabbbbbcdad", t = "aabbc"` (needs two `a`s, two `b`s, one `c`). The correct minimum window is `"aabbbbbc"` (length 8). This version reports `"bcda"` — length 4, and it doesn't even contain two `a`s or two `b`s; it's not a valid covering window at all, just a string the presence check was fooled into accepting.

**Why the instinct survives as far as it does:** on any `t` with no repeated letters, "has each required character been seen" and "has each required character's full count been met" are the identical question — every entry needed is `1`. The bug is invisible until a test case has a repeated required character, which is exactly the case the tutorial calls out by name ("if `t = "AABC"`, the window must contain two A's, one B, and one C — a single A is not enough") and exactly the case a candidate is least likely to think to try first.

**What survives — track a running debt, not a running presence flag.** The tutorial's `need`/`missing` state records exactly how many more copies of each character the window still owes, and decrements `need[c]` even below zero to record *surplus* — because a surplus matters the moment `left` later removes a copy: losing a surplus copy shouldn't break coverage the way losing a copy that was actually needed does.

```go
func minWindow(s string, t string) string {
	if len(t) == 0 || len(s) < len(t) {
		return ""
	}
	need := make(map[byte]int)
	for i := 0; i < len(t); i++ {
		need[t[i]]++
	}
	left := 0
	missing := len(t)
	bestLeft, bestLen := 0, len(s)+1
	for right := 0; right < len(s); right++ {
		c := s[right]
		if _, ok := need[c]; ok {
			if need[c] > 0 {
				missing--
			}
			need[c]--
		}
		for missing == 0 {
			if right-left+1 < bestLen {
				bestLen, bestLeft = right-left+1, left
			}
			out := s[left]
			if _, ok := need[out]; ok {
				need[out]++
				if need[out] > 0 {
					missing++
				}
			}
			left++
		}
	}
	if bestLen == len(s)+1 {
		return ""
	}
	return s[bestLeft : bestLeft+bestLen]
}
```

**One-line proof:** `missing` is the exact number of required copies not yet covered by the window, kept exact in both directions (it rises when a copy that was actually load-bearing leaves, not merely when *a* copy of that character leaves) — so `missing == 0` is a precise multiset-coverage test, not an approximation of one.

**Remaining implementation details:**

- Characters outside `need` never touch `missing` at all (the `if _, ok := need[c]` guard) — they can freely sit inside the window without being tracked, which is correct, since the problem only constrains coverage of `t`'s characters, not the absence of anything else.
- `t` longer than `s` is rejected up front rather than discovered by an empty result at the end of a full scan — a cheap early exit, not a correctness requirement.
- This is the sharpest possible contrast to the "stale state is fine" lesson in Beat 5 below: here, `missing == 0` is read as the live, exact validity signal on every iteration, so nothing about this state is allowed to go stale in either direction.

**Patterns surfaced:** P6 (Domain-assumption creep) — the same shape as Lemonade Change modeling change as a fungible dollar sum instead of discrete five/ten counts (`decision-archaeology.md`, P6): collapsing a multiplicity requirement into a binary flag throws away exactly the information ("how many, not just whether") the problem's own statement calls out as the point.

---

## Beat 5 — Frequency State Must Be Un-Mutated On The Way Out — Except When It Doesn't Have To Be

### Longest Repeating Character Replacement ([LeetCode 424](https://leetcode.com/problems/longest-repeating-character-replacement/))

Given an uppercase string and a budget `k`, find the longest substring that can be turned into one repeated character using at most `k` replacements. `sliding-window.md` Section 5 derives the invariant: a window is valid when `windowLength - maxFrequencyInWindow <= k`, and then adds one dense optimization note without proving it: "a common O(n) version keeps a non-decreasing `maxFreq` instead of recomputing over 26 letters. That is fine here because the answer is only a maximum length. Do not blindly use stale max frequency for minimum-window problems." This dissection is that proof, plus the bug that shows up when a candidate tries to be "more correct" instead of trusting it.

**Attempt 1 — shrink with a full repair loop, symmetric to every other longest-window problem in this note, but drop the frequency decrement.** Every earlier longest-window example in `sliding-window.md` removes `nums[left]`'s contribution from the state on the way out (`zeros--` in Max Consecutive Ones III, `need[out]++` in Minimum Window Substring). It's an easy, silent slip to increment on entry and simply forget the mirrored decrement on exit — especially once the state is a 26-slot array instead of a single counter, where there's no obvious single line that "has to" balance the increment.

```go
// WRONG: increments count[] on entry, never decrements it on exit
func characterReplacementForgotDecrement(s string, k int) int {
	var count [26]int
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		count[s[right]-'A']++
		maxFreq := 0
		for i := 0; i < 26; i++ {
			if count[i] > maxFreq {
				maxFreq = count[i]
			}
		}
		for (right-left+1)-maxFreq > k {
			// BUG: no count[s[left]-'A']--
			left++
		}
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

Counterexample (verified): `s = "AABABBA", k = 1`. Brute force gives `4` (`"ABAB"` becomes `"AAAA"` — wait, correct window is `"AABA"` or `"ABBA"`, either replaceable to length 4 with one swap). The correct implementation gives `4`. This version reports `5`.

Trace: because `count[]` only ever grows, every character that has ever entered the window is still "present" as far as `maxFreq` is concerned, even long after `left` has moved past it. `maxFreq` ends up counting occurrences from *outside* the current window, which can only overstate how cheap the window is to convert — the window looks more affordable than it actually is, and `left` under-shrinks.

**Why this is a distinct mistake from Beat 3's `if`-vs-`while`, not the same thing again:** the loop condition here is a correctly-written `for`, not an `if` — the cardinality of shrinking is right. The bug is entirely in what the shrink step *does*: adding to a frequency table on entry creates an obligation to remove from it on exit, and skipping half of that obligation corrupts every future validity check for the rest of the scan, not just the current one.

**What survives — the tutorial's interview-clean version**, which does decrement symmetrically:

```go
func characterReplacement(s string, k int) int {
	var count [26]int
	left := 0
	best := 0
	for right := 0; right < len(s); right++ {
		count[s[right]-'A']++
		for right-left+1-maxCount26(count) > k {
			count[s[left]-'A']--
			left++
		}
		length := right - left + 1
		if length > best {
			best = length
		}
	}
	return best
}
```

**Now the tutorial's uncited optimization, proven.** The widely-used O(n) variant replaces the recomputed `maxCount26(count)` with a running `maxFreq` that only ever grows — the exact "staleness" that just caused a bug above, deliberately reintroduced:

```go
func characterReplacementNeverShrinksBelowMaxFreq(s string, k int) int {
	var count [26]int
	left, maxFreq, best := 0, 0, 0
	for right := 0; right < len(s); right++ {
		c := s[right] - 'A'
		count[c]++
		if count[c] > maxFreq {
			maxFreq = count[c]
		}
		if (right-left+1)-maxFreq > k {
			count[s[left]-'A']--
			left++
		}
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

Verified against brute force and the fully-repaired version on four cases, including the exact counterexample above: `"ABAB",k=2 -> 4`; `"AABABBA",k=1 -> 4` (matches; the *forgot-decrement* version alone diverges to `5`); `"ABCDE",k=1 -> 2`; `"AAAA",k=2 -> 4`.

**Why staleness is safe here and not in Beat 4's Minimum Window Substring:** every growth step adds exactly one character, so `windowLength - maxFreq` (the "badness" the invariant tracks) can increase by *at most one* per step — `windowLength` goes up by exactly `1`, and `maxFreq` either stays put or also goes up by `1`. If badness was `<= k` before this step, it's `<= k+1` after, and a *single* one-element shrink (`windowLength` down by `1`, `maxFreq` deliberately left untouched) brings it back to `<= k` — because the shrink can only ever need to cancel out the one unit of badness this one growth step introduced. `maxFreq` being allowed to overstate the window's true current best-character count doesn't corrupt this: `maxFreq` is a running *historical* peak, and every time `best` is updated, it's updated using a badness bound that provably held using a `maxFreq` value that was, at some point, an actually-true count in an actually-real window — so no length ever gets recorded that wasn't legitimately achievable. Minimum Window Substring's `missing` counter has no equivalent excuse: `missing == 0` is read as the live validity signal on the very same iteration it's computed, with no monotonic "best so far" absorbing the difference, so a stale surplus there directly produces a wrong *and returned* substring, not just a wrong length that happens to be corrected later.

**Remaining implementation details:**

- The never-shrinks-below-maxFreq version never *lowers* `windowLength` below where it's already been — `best` only ever grows across the whole scan, which is exactly what makes the historical-peak argument above hold; if the code ever shrank the window more than the strict one-step-at-a-time amount, the argument would need to be redone.
- All-one-character strings (`"AAAA"`) are trivially valid at any `k >= 0`; `maxFreq` tracks the full length from the start and the shrink condition never fires.
- Domain: `count` as a fixed 26-slot array assumes uppercase-only input, exactly as the problem states; a variant over full Unicode would need a map, with no change to the algorithm's logic.

**Patterns surfaced:** P20 (new) — window frequency state's correctness depends entirely on what the algorithm reads back from it. Symmetric mutation (every entry paired with an exit) is required wherever the *current* state is trusted as ground truth — a live validity check, an exact multiset, a reconstructed answer, as in Minimum Window Substring's `missing`. It is provably safe to let that same kind of state go stale in one direction wherever the algorithm only ever folds it into a monotonic running best, and the one-step-at-a-time growth bounds exactly how stale it can get before the next repair — as in this problem's `maxFreq`.

---

## Where This Leaves The Catalog

Three additions to `pitfall-patterns.md`: `P18` (stale remembered position vs. a live frontier), `P19` (shrink-to-repair vs. shrink-to-optimize cardinality), `P20` (symmetric mutation required for live-read state, safely skippable for monotonic-best-only state). `P5` and `P6` each pick up a new `Seen in` entry from this file instead of a new number, because Beat 1's boundary slip and Beat 4's presence-vs-count collapse are the same shapes `pitfall-patterns.md` already had names for, just wearing sliding-window clothes.

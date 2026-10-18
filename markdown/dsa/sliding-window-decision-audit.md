# Decision Audit: Sliding Window

Companion to: `sliding-window.md`, `pitfall-patterns.md` (P6, P18, P19), `monotonic-stack-queue-decision-audit.md` (LC 239 and LC 862 live there)

Every failing input below was found by exhaustive search against a brute-force checker. Inputs are tried shortest first, then in lexicographic order, so each one is the smallest input that breaks that choice. A row marked "safe" survived every input up to the stated length. The accepted Go code for each problem was checked against the same brute force.

Search domains: strings over `abc` for LC 3, 76 and 567 (pattern length up to 3), `AB` or `ABC` for LC 424, binary arrays for LC 1004, values `1..3` for LC 209, 713 and 992. Parameters are tried over a small range: `target` 1 to 7, `k` 0 to 3 for LC 424 and 1004, `k` 0 to 7 and 10 for LC 713, `k` 1 to 3 for LC 992.

| # | Problem | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|---|
| 1 | Longest Substring | stale cache | jump to `prev + 1` without `prev >= left` | `abba` | 2 | 3 |
| 2 | Longest Substring | clamp | `prev > left` | `aa` | 1 | 2 |
| 3 | Longest Substring | jump target | `left = prev` | `aa` | 1 | 2 |
| 4 | Longest Substring | width | `right - left` | `a` | 1 | 0 |
| 5 | Longest Substring | record time | only when a repeat is found | `a` | 1 | 0 |
| 6 | Longest Substring | map order | write `last[c]` before reading it | `aab` | 2 | 1 |
| 7 | Longest Substring | repair | clear the whole window on a repeat | `abac` | 3 | 2 |
| 8 | Longest Substring | repair | set eviction with `if` | `abbabac` | 3 | 2 |
| 9 | Longest Substring | repair | set eviction with `for` | none up to `n = 9` | safe | safe |
| 10 | Min Size Subarray Sum | repair | `if` instead of `for` | `[1,2]`, `target=2` | 1 | 2 |
| 11 | Min Size Subarray Sum | comparator | `sum > target` | `[1]`, `target=1` | 1 | 0 |
| 12 | Min Size Subarray Sum | record time | after the shrink loop | `[1]`, `target=1` | 1 | 0 |
| 13 | Min Size Subarray Sum | width | `right - left` | `[1]`, `target=1` | 1 | 0 |
| 14 | Min Size Subarray Sum | sentinel | `best` starts at `n` | `[1]`, `target=1` | 1 | 0 |
| 15 | Min Size Subarray Sum | no answer | return `best` unmapped | `[1]`, `target=2` | 0 | 2 |
| 16 | Min Size Subarray Sum | zeros | allow `0` values | none up to `n = 8` | safe | safe |
| 17 | Min Size Subarray Sum | negatives | allow negative values | `[-2,1]`, `target=1` | 1 | 0 |
| 18 | Max Consecutive Ones III | record time | before the repair | `[0]`, `k=0` | 0 | 1 |
| 19 | Max Consecutive Ones III | comparator | `zeros >= k` | `[0]`, `k=1` | 1 | 0 |
| 20 | Max Consecutive Ones III | state | no `zeros--` on exit | `[0,1]`, `k=0` | 1 | 0 |
| 21 | Max Consecutive Ones III | repair | `if` instead of `for` | none up to `n = 11` | safe | safe |
| 22 | Max Consecutive Ones III | answer | `if`, return final window length | none up to `n = 11` | safe | safe |
| 23 | Replacement | target letter | the incoming letter | `AAB`, `k=1` | 3 | 2 |
| 24 | Replacement | target letter | `s[left]` | `ABB`, `k=1` | 3 | 2 |
| 25 | Replacement | comparator | `len - max >= k` | `A`, `k=0` | 1 | 0 |
| 26 | Replacement | state | no `count--` on exit | `ABA`, `k=0` | 1 | 2 |
| 27 | Replacement | record time | before the repair | `AB`, `k=0` | 1 | 2 |
| 28 | Replacement | max frequency | never lowered, `for` | none up to `n = 8` | safe | safe |
| 29 | Replacement | max frequency | never lowered, `if` | none up to `n = 8` | safe | safe |
| 30 | Min Window Substring | debt | `missing--` for every letter of `t` | `aa`, `t=ab` | `""` | `a` |
| 31 | Min Window Substring | debt | `missing++` for every letter of `t` | `aab`, `t=ab` | `ab` | `aab` |
| 32 | Min Window Substring | repair | `if` instead of `for` | `ab`, `t=b` | `b` | `ab` |
| 33 | Min Window Substring | sentinel | `bestLen` starts at `len(s)` | `a`, `t=a` | `a` | `""` |
| 34 | Min Window Substring | record time | after the shrink loop | `a`, `t=a` | `a` | `""` |
| 35 | Min Window Substring | state | no `t` membership test | none up to `n = 7` | safe | safe |
| 36 | Permutation in String | fixed width | check, then evict `right - m` | `aa` in `aba` | false | true |
| 37 | Permutation in String | fixed width | evict `right - m + 1` | `a` in `a` | true | false |
| 38 | Permutation in String | state | compare letter sets | `abb` in `aab` | false | true |
| 39 | Permutation in String | debt | `missing--` for every letter of the pattern | `ab` in `aa` | false | true |
| 40 | Permutation in String | start | fill the first window by index | `aa` in `a` | false | panic |
| 41 | Subarray Product < K | guard | none for `k <= 1` | `[1]`, `k=0` | 0 | panic |
| 42 | Subarray Product < K | comparator | `product > k` | `[2]`, `k=2` | 0 | 1 |
| 43 | Subarray Product < K | width | `right - left` | `[1]`, `k=2` | 1 | 0 |
| 44 | Subarray Product < K | repair | `if` instead of `for` | `[1,2]`, `k=2` | 1 | 2 |
| 45 | Subarray Product < K | answer | longest, not count | `[1,1]`, `k=2` | 3 | 2 |
| 46 | Subarray Product < K | zeros | allow `0` values | `[0,1]`, `k=1` | 2 | 3 |
| 47 | Subarray Product < K | guard | `left <= right` instead of `k <= 1` | none up to `n = 7` | safe | safe |
| 48 | K Different Integers | count | one window, count when `distinct == k` | `[1,2]`, `k=2` | 1 | 2 |
| 49 | K Different Integers | count | add 1 per `right` | `[1,1]`, `k=1` | 3 | 2 |
| 50 | K Different Integers | state | no `distinct--` on exit | `[1]`, `k=1` | 1 | panic |
| 51 | K Different Integers | subtraction | `atMost(k) - atMost(k+1)` | `[1]`, `k=1` | 1 | 0 |
| 52 | K Different Integers | subtraction | `atMost(k) - atMost(k-2)` | `[1]`, `k=2` | 0 | 1 |
| 53 | K Different Integers | width | `right - left` in both calls | none up to `n = 8` | safe | safe |

Rows 1 to 9 are in section 1, 10 to 17 in section 2, 18 to 22 in section 3, 23 to 29 in section 4, 30 to 35 in section 5, 36 to 40 in section 6, 41 to 47 in section 7, 48 to 53 in section 8.

---

## 1. Longest Substring Without Repeating Characters

**Problem ([LC 3 Longest Substring Without Repeating Characters](https://leetcode.com/problems/longest-substring-without-repeating-characters/)):** return the length of the longest substring with no repeated character.

```text
Input:  s = "abcabcbb"
Output: 3
```

```go
func lengthOfLongestSubstring(s string) int {
	last := make(map[byte]int) // last index where each byte was seen
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		c := s[right]
		if prev, ok := last[c]; ok && prev >= left {
			left = prev + 1
		}
		last[c] = right
		if right-left+1 > best {
			best = right - left + 1
		}
	}
	return best
}
```

Argument: the window `s[left..right]` has no repeat. A new `c` repeats only if its previous copy sits inside the window, at index `prev >= left`. Then every start up to `prev` keeps both copies, so the earliest valid start is `prev + 1`.

Stale cache (row 1). `last[c]` records where `c` was last seen, which can be left of the window. `abba`: at the second `a`, `prev = 0` but `left` is already 2. Without the `prev >= left` test, `left` moves back to 1 and the window `bba` contains a repeat. The result is 3; the answer is 2. The sample `abcabcbb` never moves `left` past an old `prev`, so it passes (pitfall P18).

Clamp strictness (rows 2, 3). `prev >= left` includes the case `prev == left`, where the repeat is the first element of the window. `aa`: at the second `a`, `prev = 0 = left`. With `prev > left`, `left` stays and the window is `aa`, length 2. Setting `left = prev` has the same effect: the old copy stays inside the window.

Width and record time (rows 4, 5). The window `[left, right]` has `right - left + 1` elements. `right - left` returns 0 on `a`, and returns 2 on the sample. Recording only when a repeat is found misses the final window, and `a` has no repeat, so it returns 0. The sample passes this version, because its longest window `abc` is recorded when the second `a` arrives.

Map order (row 6). Writing `last[c] = right` before reading it makes `prev` equal to `right`, so on every repeat `left` jumps to `right + 1` and the window is empty. `aab` returns 1 where the answer is 2 (`ab`). The sample passes, because its longest window `abc` ends before the first repeat.

> [!WARNING]
> Read the old value, then write the new one. The order is one line and the sample does not detect it.

Clearing the window (row 7). On a repeat the window should drop everything up to and including the old copy, and keep what follows it. Clearing drops everything. `abac`: at the second `a` the window should become `ba`, and the clear leaves `a`. The result is 2; `bac` has length 3.

Set eviction (rows 8, 9). A set version evicts from the left until `c` is no longer in the set. With `if`, one eviction happens. If `s[left]` is not `c`, the duplicate stays in the window, and the set, which holds each letter once, no longer describes the window. `abbabac` returns 2; the answer is 3. With `for` the set always describes the window, and the version is safe up to length 9.

> [!NOTE]
> Compare section 2, where `if` for `for` is a bug, with section 3, where it is safe. The difference is whether the window state can represent an invalid window.

Other forks, argued but not counterexample-searched:

- A `map[byte]int` handles the LeetCode input, which is ASCII. For arbitrary Unicode, iterate runes.
- A zero-initialized `[128]int` cannot say "never seen", because `0` is a real index. Initialize it to `-1`, or store index plus one.

---

## 2. Minimum Size Subarray Sum

**Problem ([LC 209 Minimum Size Subarray Sum](https://leetcode.com/problems/minimum-size-subarray-sum/)):** given positive integers, return the length of the shortest subarray with sum at least `target`, or `0`.

```text
Input:  target = 7, nums = [2,3,1,2,4,3]
Output: 2
```

The accepted code is `minSubArrayLen` in `sliding-window.md`. It adds `nums[right]`, then records and shrinks while `sum >= target`.

Argument: all values are positive, so adding on the right never lowers the sum and removing on the left never raises it. Once `[left, right]` reaches the target, a shorter answer ending at `right` has a larger `left`, so the loop records the window and moves `left` while the window stays valid.

Repair (row 10). One new element can put the sum far over the target, and several elements may leave the window before it fails. `if` removes one. `[1,2]`, `target=2`: the window `[1,2]` has sum 3, is recorded with length 2, and one removal leaves `[2]`. It is still valid with length 1 and the loop is over. The result is 2 (pitfall P19). The sample returns 4 for this version.

Comparator (row 11). The target is reached at `sum >= target`, since "at least" includes equality. With `>`, `[1]`, `target=1` is never valid. The sample returns 3 instead of 2.

Record time and width (rows 12, 13). The length belongs to the window while it is valid: `right - left + 1`, computed before `left` moves. After the loop the window is invalid and one shorter than the last valid one. Writing `right - left` makes every length one smaller. Both return 0 on `[1]`, `target=1`, and both fail the sample.

Sentinel (rows 14, 15). `best` starts at `n + 1` because the whole array has length `n` and must be able to win. Starting at `n` makes `[1]`, `target=1` look like "no answer". Returning `best` without mapping the sentinel to `0` gives `n + 1` when no window reaches the target (`[1]`, `target=2` returns 2). The sample returns the right answer for both, because its answer is 2 and the array has 6 elements.

Zeros and negatives (rows 16, 17). Zeros keep the sum monotone, so the code is safe up to length 8 with values in `0..2`. A negative value breaks the argument: removing it raises the sum, and adding it lowers the sum. `[-2,1]`, `target=1`: the sum after `-2` is `-2`, after `1` is `-1`, and the loop never runs. The answer is `[1]`, with length 1. The window has to drop the `-2` first, and the loop only drops from the left once the target is reached. LC 862 (the monotonic audit, section 7) needs prefix sums and a deque.

---

## 3. Max Consecutive Ones III

**Problem ([LC 1004 Max Consecutive Ones III](https://leetcode.com/problems/max-consecutive-ones-iii/)):** return the length of the longest subarray that contains at most `k` zeros.

```text
Input:  nums = [1,1,1,0,0,0,1,1,1,1,0], k = 2
Output: 6
```

The accepted code is `longestOnes` in `sliding-window.md`. It counts zeros, shrinks while `zeros > k`, then records.

Argument: after the shrink loop, `[left, right]` is the longest valid window ending at `right`. Adding an element on the right never lowers the zero count, so a start further left would be invalid too.

Record time (row 18). Recording before the repair measures a window that may be invalid. `[0]`, `k=0` records length 1 and then shrinks. The answer is 0. The sample returns 7 instead of 6 for this version.

Comparator (row 19). A window may hold `k` zeros, so the repair triggers on `zeros > k`. With `>=`, `[0]`, `k=1` repairs a valid window and returns 0 instead of 1. For `k=0` the condition is always true, so the loop empties the window and needs a `left <= right` bound to avoid reading past the end.

State (row 20). Moving `left` past a zero without `zeros--` leaves the count high, so the loop keeps removing. `[0,1]`, `k=0` returns 0 where the answer is 1. Without a `left <= right` bound the loop reads past the end and panics.

`if` for `for` (rows 21, 22). Safe, and different from sections 2 and 7. With `if`, the window slides by one when it is invalid and keeps its length. It can hold `k + 1` zeros, but its length equals the best valid length seen so far. Proof: a window of length `L + 1` ending at `right` is exactly the one the code holds after adding `nums[right]`. If it is valid, `L + 1` is a new best and the window grows. If it is invalid, every longer window ending at `right` contains it and is invalid too, so `L` stays the best. Returning `n - left` at the end is therefore also correct (row 22). Both were verified for binary arrays up to length 11 and `k` in `0..3`.

> [!IMPORTANT]
> `if` works only for a longest-window answer where validity is monotone and the state stays correct for an invalid window. A shortest or counting answer needs the exact `left`, so it needs `for` (rows 10, 32, 44).

---

## 4. Longest Repeating Character Replacement

**Problem ([LC 424 Longest Repeating Character Replacement](https://leetcode.com/problems/longest-repeating-character-replacement/)):** at most `k` characters may be replaced; return the length of the longest substring that becomes one repeated letter.

```text
Input:  s = "AABABBA", k = 1
Output: 4
```

The accepted code is `characterReplacement` in `sliding-window.md`. A window needs `length - maxFrequency` replacements, and it shrinks while that exceeds `k`.

Target letter (rows 23, 24). The cheapest letter to keep is the most frequent one in the window. Any other choice overstates the cost. Using the count of the incoming letter, `AAB`, `k=1`: the window `AAB` has 2 `A` and 1 `B`; the incoming `B` has count 1, so the cost is 2 and the window shrinks. The answer is 3 (change `B`), and the code returns 2. Using `s[left]` fails the same way on `ABB`. The sample passes both.

Comparator and state (rows 25, 26). `k` replacements are allowed, so the repair triggers on `cost > k`. With `>=`, `A`, `k=0` shrinks a window that needs no replacement and returns 0. Forgetting `count[s[left]]--` leaves the window's counts too high, so `max` is too high and the window is not shortened enough. `ABA`, `k=0` returns 2 where the answer is 1.

Record time (row 27). Recording before the repair counts an invalid window. `AB`, `k=0` records 2 and returns 2; the answer is 1.

Stale maximum (rows 28, 29). Keeping a `maxFreq` that never decreases looks wrong, because after `left` moves the true maximum may be lower. It is safe, with `for` and with `if`. The reason: the answer only grows when some window has a higher maximum frequency than any earlier window did. Where the stored maximum is too high, the shrink test is too lenient and the window stays at its current length, which is not longer than the best answer so far. The window can be invalid in the stale case, but its length never exceeds the best valid length. The accepted code in the repo recomputes the maximum over 26 counters at each step; the stale-max version replaces that with one variable.

```go
func characterReplacement(s string, k int) int {
	var count [26]int
	left, maxFreq, best := 0, 0, 0
	for right := 0; right < len(s); right++ {
		count[s[right]-'A']++
		if count[s[right]-'A'] > maxFreq {
			maxFreq = count[s[right]-'A']
		}
		if right-left+1-maxFreq > k { // if: the window slides, it never shrinks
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

> [!CAUTION]
> With a stale `maxFreq` the window can be invalid. Only its length is the answer, so do not read the replacement letters from it.

---

## 5. Minimum Window Substring

**Problem ([LC 76 Minimum Window Substring](https://leetcode.com/problems/minimum-window-substring/)):** return the shortest substring of `s` that contains every character of `t`, counting duplicates, or `""`.

```text
Input:  s = "ADOBECODEBANC", t = "ABC"
Output: "BANC"
```

The accepted code is `minWindow` in `sliding-window.md`. `need[c]` is how many more copies of `c` the window owes, and `missing` is the total unpaid copies.

Entering rule (row 30). A letter pays debt only while `need[c] > 0`; after that it is surplus. Decrementing `missing` for every letter of `t` counts surplus as debt paid. `s = aa`, `t = ab`: the second `a` drives `missing` to 0 and the code returns `a`, but there is no `b`. The answer is `""`.

Leaving rule (row 31). A letter creates debt again only when `need[c]` becomes positive after the increment. Incrementing `missing` on every exit counts a surplus copy leaving as lost coverage. `aab`, `t=ab`: the window `aab` is valid and is recorded. Removing the first `a` leaves `ab`, which is still valid, but the code marks it broken and never records it. It returns `aab`; the answer is `ab`.

Repair (row 32). The window can stay valid after one removal. `ab`, `t=b`: the window `ab` is valid; `if` removes `a` once and exits without recording `b`. It returns `ab`.

Sentinel and record time (rows 33, 34). `bestLen` starts at `len(s) + 1` so a window equal to the whole string can win; starting at `len(s)` returns `""` for `a`, `t=a`. Recording the window after the shrink loop records an invalid window, which is one step too far. The sample passes the sentinel bug because its answer has length 4 in a string of 13. The record-after bug returns `ANC` on the sample.

No membership test (row 35). Decrementing `need[c]` for every letter of `s`, including letters not in `t`, is safe. Such a letter goes to `-1` on entry and back to `0` on exit, and the test `need[c] > 0` never counts it. It was verified up to length 7. The membership test only avoids growing the map.

Ties: LeetCode guarantees a unique answer, so `<` and `<=` on `bestLen` return the same string there. The search compared lengths and checked the returned string against the brute force.

---

## 6. Permutation In String

**Problem ([LC 567 Permutation in String](https://leetcode.com/problems/permutation-in-string/)):** return true if `text` contains a permutation of `pattern`.

```text
Input:  pattern = "ab", text = "eidbaooo"
Output: true
```

The accepted code is `checkInclusion` in `sliding-window.md`: a window of `m = len(pattern)` letters, with the same `need` and `missing` as section 5.

Window width (rows 36, 37). The window at `right` is `[right - m + 1, right]`. The outgoing letter is `right - m`, evicted after the window grows to `m + 1`, and the check comes after the eviction. Checking first (row 36) tests a window of `m + 1` letters, where the extra letter is not counted yet. `aa` in `aba`: at `right = 2` the window `aba` holds two `a`s, and the check, which runs before the eviction, answers true; the real windows of length 2 are `ab` and `ba`. Evicting `right - m + 1` (row 37) makes the window `m - 1` wide, and `a` in `a` never matches.

Letter sets (row 38). A permutation needs the same counts, not the same letters. `abb` in `aab` compares `{a,b}` with `{a,b}` and answers true.

Debt (row 39). The entering rule from section 5 applies: only a letter with `need > 0` pays debt. `ab` in `aa` counts both `a`s as paid and answers true.

Start (row 40). Building the first window by indexing `text[0:m]` panics when the text is shorter than the pattern, which LeetCode allows. `aa` in `a` panics. The accepted code checks the length first. The length check in the accepted code is also optional: on a text shorter than the pattern, `missing` cannot reach 0, so the loop still returns false.

> [!NOTE]
> The sample `ab` in `eidbaooo` has no repeated letter in the pattern and a match late in the text, so rows 36, 38, 39 and 40 all pass it.

---

## 7. Subarray Product Less Than K

**Problem ([LC 713 Subarray Product Less Than K](https://leetcode.com/problems/subarray-product-less-than-k/)):** count the contiguous subarrays whose product is strictly less than `k`. All values are at least 1.

```text
Input:  nums = [10,5,2,6], k = 100
Output: 8
```

The accepted code is `numSubarrayProductLessThanK` in `sliding-window.md`. After the repair, every suffix of `[left, right]` is valid, so it adds `right - left + 1`.

Guard (rows 41, 47). When `k <= 1`, even the product of a single element can be too large, and the shrink loop divides until `left` passes the end. `[1]`, `k=0` (and `k=1`) panics with an index out of range in Go. The code returns 0 early. A loop condition `product >= k && left <= right` is also safe up to length 7. With it, the empty window has product 1 and adds `right - left + 1 = 0`.

Comparator and width (rows 42, 43). The product must be less than `k`, so the repair triggers on `product >= k`. With `>` the product `k` is accepted, and `[2]`, `k=2` counts 1. Using `right - left` loses the one-element subarray, and `[1]`, `k=2` returns 0. Both fail the sample.

Repair (row 44). Same as section 2: one new element can need several removals. `[1,2]`, `k=2`: at `right = 1` the product is 2, `if` removes `1`, and the window `[2]` still has product 2. The code adds 1 for it and returns 2 in total. The answer is 1. The sample passes because no step there needs two removals.

Longest, not count (row 45). Using `max(right - left + 1)` is the section 3 answer. Counting adds every suffix, because each shorter suffix of a valid window is a distinct subarray. `[1,1]`, `k=2` has 3 subarrays and the longest has length 2.

Zeros (row 46). The code removes an element by dividing the product by it. A zero cannot be divided out: once the window holds a `0`, the product stays `0`, so the window never shrinks and every suffix is counted as valid. `[0,1]`, `k=1` counts `[0]`, `[0,1]` and `[1]` for 3, but `[1]` has product 1, which is not below 1. The answer is 2. LC 713 states `nums[i] >= 1`, which keeps the division exact.

Overflow: the product is below `k` before each multiplication and `k <= 10^6`, `nums[i] <= 1000`, so it stays below `10^9`. A 32-bit integer still holds it, and Go's `int` is 64-bit on the usual targets.

---

## 8. Subarrays With K Different Integers

**Problem ([LC 992 Subarrays with K Different Integers](https://leetcode.com/problems/subarrays-with-k-different-integers/)):** count the subarrays that have exactly `k` distinct values.

```text
Input:  nums = [1,2,1,2,3], k = 2
Output: 7
```

The accepted code is `subarraysWithKDistinct` in `sliding-window.md`: `atMost(k) - atMost(k - 1)`.

Argument: "at most `k`" is monotone under shrinking, so one repair loop handles it and each `right` adds `right - left + 1`. "Exactly `k`" is not monotone. A window with fewer than `k` distinct values becomes valid by growing, and one with more becomes valid by shrinking.

One window (rows 48, 49). After the repair the window has at most `k` distinct values. Counting `right - left + 1` only when it has exactly `k` includes suffixes with fewer. `[1,2]`, `k=2`: the window `[1,2]` has 2 distinct values, but its suffix `[2]` has 1. The code counts 2; the answer is 1. Counting 1 per `right` misses the earlier starts: `[1,1]`, `k=1` returns 2 where the answer is 3. The sample returns 11 and 4 for these two, and the answer is 7.

State (row 50). The distinct count must drop when a frequency reaches 0. Without it, `distinct` never falls, the repair loop never stops, and `left` runs past the end. `[1]`, `k=1` panics in Go on `atMost(0)`.

Subtraction bounds (rows 51, 52). The count with exactly `k` is the count with at most `k` minus the count with at most `k - 1`. `atMost(k) - atMost(k+1)` is the negative of the count with exactly `k + 1`. `atMost(k) - atMost(k-2)` counts the subarrays with `k` or `k - 1` distinct values. `[1]`, `k=2` returns 1 where the answer is 0.

Width (row 53). An off-by-one in the count, `right - left` instead of `right - left + 1`, is safe when the same code runs for both calls. The error is one per `right` in each term, and `n` cancels in the subtraction. It was verified up to length 8. It would not be safe in a single call, as in section 2.

`atMost(k - 1)` with `k = 1` is `atMost(0)`. The repair loop shrinks until the window is empty, so each `right` adds 0, and the result is 0. A guard for `k < 0` is needed only when `k = 0` is allowed, which LeetCode does not.

---

## 9. Wrong Versions The Sample Accepts

These return the right answer on the LeetCode sample used in this note and fail on a smaller input found by the search.

| Problem | Wrong version | Smallest failing input |
|---|---|---|
| Longest Substring | no `prev >= left` clamp | `abba` |
| Longest Substring | record only on a repeat | `a` |
| Longest Substring | write `last[c]` before reading it | `aab` |
| Longest Substring | clear the window on a repeat | `abac` |
| Longest Substring | set eviction with `if` | `abbabac` |
| Min Size Subarray Sum | `best` starts at `n` | `[1]`, `target=1` |
| Min Size Subarray Sum | no `0` mapping for "no answer" | `[1]`, `target=2` |
| Replacement | target letter is the incoming letter | `AAB`, `k=1` |
| Replacement | target letter is `s[left]` | `ABB`, `k=1` |
| Min Window Substring | `bestLen` starts at `len(s)` | `a`, `t=a` |
| Permutation in String | check before evicting | `aa` in `aba` |
| Permutation in String | compare letter sets | `abb` in `aab` |
| Permutation in String | `missing--` for every pattern letter | `ab` in `aa` |
| Permutation in String | fill the first window by index | `aa` in `a` |
| Subarray Product < K | no `k <= 1` guard | `[1]`, `k=0` |
| Subarray Product < K | `if` instead of `for` | `[1,2]`, `k=2` |

The Replacement sample here is `AABABBA`, `k=1`, the example used in `sliding-window.md`.

---

## 10. Checklist

```text
1. Is the answer longest, shortest, or a count? Longest tolerates an invalid window. Shortest and count need the exact left.
2. Does the window state still describe the window after one repair step? If not, the repair must be a for loop.
3. Is validity monotone when the window grows? If not (exactly k, negative values), build it from at-most counts or prefix sums.
4. Does a cached position, such as last[c], still lie inside the window? Compare it with left before using it.
5. Read the old value, then write the new one.
6. Comparator: "at most k" repairs on > k; "at least target" records on >= target.
7. Record the length while the window is valid: right - left + 1, before left moves.
8. Sentinel for "no answer" must lie outside the range of real answers (n + 1), and must be mapped back before returning.
9. Debt counters: change missing only when need crosses zero, on entry and on exit.
10. Fixed window: the outgoing index is right - m, and the check follows the eviction.
11. Division to remove an element needs a non-zero divisor. Check the value domain.
12. An off-by-one that is the same in both terms of a difference cancels. Do not rely on it.
```

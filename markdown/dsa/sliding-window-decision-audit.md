# Decision Audit: Sliding Window

Companion to: `sliding-window.md` (sections 3 to 10, 15), `pitfall-patterns.md` (P4, P17, P18, P19, P27)

Every counterexample below was run against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice. Rows marked "safe" had no failing input.

---

## 0. Choice Map

| Goal | Window rule | Record when | Problem |
|---|---|---|---|
| Shortest valid | shrink `while` valid | inside the shrink loop, before `left++` | LC 209, LC 76 |
| Longest valid | shrink `while` invalid | after the shrink loop | LC 1004, LC 424, LC 3 |
| Count valid | add `right - left + 1` after repair | every `right` | LC 713, LC 992 |

Every fork below is a place where the other column plausibly fits.

---

## 1. Shortest Subarray With Sum At Least Target (LC 209)

**Problem ([LC 209 Minimum Size Subarray Sum](https://leetcode.com/problems/minimum-size-subarray-sum/)):** all `nums[i] > 0`. Return the minimum length of a subarray with sum `>= target`, or `0`.

```text
Input:  target = 7, nums = [2,3,1,2,4,3]
Output: 2
```

```go
func minSubArrayLen(target int, nums []int) int {
	left, sum, best := 0, 0, len(nums)+1
	for right, x := range nums {
		sum += x
		for sum >= target {
			best = min(best, right-left+1)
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

Argument: with positive values, `sum` grows when `right` moves and falls when `left` moves. When `[left, right]` is valid, every longer window ending at `right` is also valid and longer, so the only useful move is to shrink.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Repair loop | `if sum >= target` | `target=2, [1,2]` | 1 | 2 |
| 2 | Shrink direction | shrink while `sum < target` (longest-window shape) | `target=2, [1,1]` | 2 | 0 |
| 3 | Where to record | after the shrink loop | `target=1, [1]` | 1 | 0 |
| 4 | Comparison | `sum > target` | `target=1, [1]` | 1 | 0 |
| 5 | Initial best | `best = 0` with `min` | `target=1, [1]` | 1 | 0 |
| 6 | Domain | allow negative values | `target=1, [-1,1]` | 1 | 0 |

**Fork 1.** One shrink step can leave the window valid. `[1,2]`, target 2: at `right = 1` the sum is 3, the code records 2 and drops `1`. The sum is 2, still valid, but `right` moves on and `[2]` is never recorded. This is P19: a repair loop bounded by an invariant needs a `while`.

**Fork 2.** Longest-window code shrinks while the window is invalid. For the shortest window, invalid means too small, and shrinking a too-small window only makes it smaller. `[1,1]`, target 2: at each `right` the sum is 1, the loop pops the lone element, the window is empty again, and `[1,1]` is never seen.

**Fork 3.** The loop exits only after the window became invalid, so `right - left + 1` after the loop is one short of the last valid length. `[1]`, target 1: after the loop `left = 1`, the length is 0, and the answer is 0.

> [!WARNING]
> Forks 3 to 5 all return `0` on a one-element input. A sample with a long answer, such as the LeetCode example, hides them. Test `[x]` with `target = x`.

**Fork 6.** With a negative value, `sum` is no longer monotone in either pointer, so shrinking can skip valid starts. `[-1,1]`, target 1: the sum is `-1`, then `0`, never reaches 1, but `[1]` is valid. See `sliding-window.md` section 15 and the LC 862 audit in `monotonic-stack-queue-decision-audit.md`.

---

## 2. Longest Substring Without Repeating Characters (LC 3)

**Problem ([LC 3 Longest Substring Without Repeating Characters](https://leetcode.com/problems/longest-substring-without-repeating-characters/)):** return the length of the longest substring without a repeated character.

```text
Input:  s = "abcabcbb"
Output: 3
```

```go
func lengthOfLongestSubstring(s string) int {
	last := make(map[byte]int) // index of the latest occurrence
	left, best := 0, 0
	for right := 0; right < len(s); right++ {
		if i, ok := last[s[right]]; ok && i >= left {
			left = i + 1
		}
		last[s[right]] = right
		best = max(best, right-left+1)
	}
	return best
}
```

Argument: a duplicate of `s[right]` inside the window forces `left` just past the earlier copy. Any smaller `left` keeps both copies.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Jump target | `left = last[c] + 1` with no `i >= left` check | `"abba"` | 2 | 3 |
| 2 | Set version | `if` instead of `while` when removing | `"abba"` | 2 | 3 |
| 3 | Record time | before the repair | `"aa"` | 1 | 2 |
| 4 | Map update | store only the first index | `"aaa"` | 1 | 2 |
| 5 | Answer | count distinct characters | `"abbc"` | 2 | 3 |
| 6 | Missing key | `max(left, last[c]+1)` with Go's zero value | `"ab"` | 2 | 1 |

**Fork 1.** `last[c]` can point before `left`: that copy was already dropped. Trace `"abba"`:

```text
r=0 a  last[a]=0  window [0,0]
r=1 b  last[b]=1  window [0,1]
r=2 b  left=2     window [2,2]
r=3 a  last[a]=0 -> left=1  window [1,3] = "bba"   length 3, wrong
```

`left` moved backward and the window contains `bb`. This is P18: a remembered position is valid only for the window that existed when it was recorded. The fix is the guard `i >= left`, or `left = max(left, i+1)`.

**Fork 2.** With a set, a duplicate may be deeper than the first element. One removal drops `s[left]`, not the earlier copy of `s[right]`. On `"abba"` at `right = 2` the code removes `a`, keeps `b`, then adds `b` again; the window `"bb"` is invalid. Use `for set[c] { delete(set, s[left]); left++ }`.

**Fork 3.** Recording before the repair counts the window that still holds the duplicate. `"aa"` records 2.

**Fork 4.** Updating `last` only at first sight keeps an old index, so `left` jumps to the first copy and never to the latest. `"aaa"` gives 2.

**Fork 6.** A Go map returns `0` for a missing key. `left = max(left, last[c]+1)` then treats every new character as if it last appeared at index 0, so `left` becomes 1 immediately. `"ab"` returns 1. Either test `ok`, or store `right + 1` (the next legal `left`) and leave `0` meaning "never seen".

---

## 3. Longest Window With At Most K Zeroes (LC 1004)

**Problem ([LC 1004 Max Consecutive Ones III](https://leetcode.com/problems/max-consecutive-ones-iii/)):** flip at most `k` zeroes in a binary array. Return the longest run of ones.

```text
Input:  nums = [1,1,1,0,0,0,1,1,1,1,0], k = 2
Output: 6
```

```go
func longestOnes(nums []int, k int) int {
	left, zeros, best := 0, 0, 0
	for right, x := range nums {
		if x == 0 {
			zeros++
		}
		for zeros > k {
			if nums[left] == 0 {
				zeros--
			}
			left++
		}
		best = max(best, right-left+1)
	}
	return best
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Repair loop | `if` instead of `while` | none up to `n = 7` | safe | safe |
| 2 | Record time | before the repair loop | `[0], k=0` | 0 | 1 |
| 3 | Counter update | `zeros--` for every removed element | `[1,0,1], k=0` | 1 | 2 |

**Fork 1 is safe.** Replace `for zeros > k` with `if zeros > k` and the window never shrinks: each `right` step that breaks the budget also moves `left` once, so the length stays the same. The window may hold `k+1` zeroes, but its length is never larger than the best valid length seen, so `best` is unaffected. Return `len(nums) - left` and no `best` is needed. This only works for the longest question.

> [!CAUTION]
> The `if` version is safe for longest-window problems only. Its window can be invalid, so any answer read from the window contents (the zero count, the sum, the substring) is wrong. LC 209 and LC 76 read the window, so they need `while`.

**Fork 2.** The window right after `zeros++` may be invalid. `[0]` with `k = 0` records length 1 before the repair empties it.

**Fork 3.** Only a removed zero frees budget. Decrementing for every removed element drops `zeros` below the true count. `[1,0,1]`, `k = 0`: at `right = 1` the loop removes the leading `1` and sets `zeros` to 0, but the window `[0]` still holds a zero. At `right = 2` the length reaches 2.

---

## 4. Longest Repeating Character Replacement (LC 424)

**Problem ([LC 424 Longest Repeating Character Replacement](https://leetcode.com/problems/longest-repeating-character-replacement/)):** replace at most `k` characters in one substring so it holds one repeated letter. Return the longest length.

```text
Input:  s = "AABABBA", k = 1
Output: 4
```

```go
func characterReplacement(s string, k int) int {
	var count [26]int
	left, maxFreq, best := 0, 0, 0
	for right := 0; right < len(s); right++ {
		count[s[right]-'A']++
		maxFreq = max(maxFreq, count[s[right]-'A'])
		if right-left+1-maxFreq > k {
			count[s[left]-'A']--
			left++
		}
		best = max(best, right-left+1)
	}
	return best
}
```

Valid means `length - mostFrequentCount <= k`. The window keeps the largest `maxFreq` ever seen.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Stale `maxFreq` | never lower it | none (strings over `ABC`, length 6) | safe | safe |
| 2 | `maxFreq` source | count of the newest letter only | `"AAB", k=1` | 3 | 2 |
| 3 | `maxFreq` on shrink | decrement it when the removed letter had the max | `"ABB", k=0` | 2 | 1 |
| 4 | Boundary | `>= k` | `"A", k=0` | 1 | 0 |
| 5 | Shrink bookkeeping | `left++` without `count[...]--` | `"ABA", k=0` | 1 | 2 |
| 6 | Repair loop | `while` with exact recomputed max | none | safe | safe |

**Fork 1 is safe.** A stale `maxFreq` can claim the window is valid when it is not. That only matters if the window length exceeds the best answer, and the length exceeds it only when `maxFreq` grows. The window slides at constant length while `maxFreq` is stale, so `best` never rises on a false window. This is the reasoning of LC 1004 fork 1: only the window length is read.

**Fork 2.** The newest letter is not always the most frequent. `"AAB"`, `k = 1`: at `B`, the count is 1, so `3 - 1 > 1` and the window shrinks to 2. The correct answer is 3 (change `B` to `A`).

**Fork 3.** After removing a letter that had the max count, another letter may hold the same count, and the smaller count is not a valid `maxFreq` for the new window. Not recomputing is safe (fork 1); decrementing by guess is not. `"ABB"`, `k = 0`: removing `A` (count 1 equals `maxFreq` 1 at the time) sets `maxFreq` to 0, and the loop shrinks again.

**Fork 5.** Without the decrement, `count` includes letters outside the window, so `maxFreq` overstates. `"ABA"`, `k = 0`: the first `A` is dropped but `count[A]` stays 1, the next `A` makes it 2, and the window `"BA"` passes as valid.

---

## 5. Minimum Window Substring (LC 76)

**Problem ([LC 76 Minimum Window Substring](https://leetcode.com/problems/minimum-window-substring/)):** return the shortest substring of `s` that holds every character of `t`, with multiplicity.

```text
Input:  s = "ADOBECODEBANC", t = "ABC"
Output: "BANC"
```

```go
func minWindow(s, t string) string {
	need := make(map[byte]int)
	for i := 0; i < len(t); i++ {
		need[t[i]]++
	}
	missing, left := len(t), 0
	bestStart, bestLen := 0, len(s)+1
	for right := 0; right < len(s); right++ {
		if need[s[right]] > 0 {
			missing--
		}
		need[s[right]]--
		if missing > 0 {
			continue
		}
		for need[s[left]] < 0 {
			need[s[left]]++
			left++
		}
		if right-left+1 < bestLen {
			bestStart, bestLen = left, right-left+1
		}
		need[s[left]]++
		missing++
		left++
	}
	if bestLen == len(s)+1 {
		return ""
	}
	return s[bestStart : bestStart+bestLen]
}
```

`need[c]` is the debt of letter `c`. It goes negative for surplus copies and for letters not in `t`. `missing` counts unpaid debt only.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Requirement | set of letters, ignore multiplicity | `s="A", t="AA"` | `""` | `"A"` |
| 2 | Trim | record, then drop one character | `s="AB", t="B"` | `"B"` | `"AB"` |
| 3 | Debt below zero | clamp `need[c]` at 0 | `s="AAB", t="AB"` | `"AB"` | `"AAB"` |

**Fork 1.** `t = "AAB"` needs two A's. A set records one A as enough. This is P27: an aggregate stands in for a typed count. `need` stores counts, and `missing` starts at `len(t)`, not at the number of distinct letters.

**Fork 2.** After the window first becomes valid, the leftmost characters may be surplus. Recording `[left, right]` before trimming keeps them. `s = "AB"`, `t = "B"`: `A` is surplus, the code records `"AB"`. The inner loop `for need[s[left]] < 0` strips surplus copies and letters outside `t` before recording.

**Fork 3.** The trim loop reads a negative `need` to know a left character is surplus. Clamping `need[c]` at 0 hides the surplus, nothing is trimmed, and the result is fork 2 again. `s = "AAB"`, `t = "AB"` returns `"AAB"`. `need` must go below zero for any letter.

After recording, the code removes `s[left]` and increments `missing`. The window is now invalid by exactly one character, so the outer loop continues from `right + 1`.

---

## 6. Subarray Product Less Than K (LC 713)

**Problem ([LC 713 Subarray Product Less Than K](https://leetcode.com/problems/subarray-product-less-than-k/)):** all `nums[i] >= 1`. Count the subarrays with product `< k`.

```text
Input:  nums = [10,5,2,6], k = 100
Output: 8
```

```go
func numSubarrayProductLessThanK(nums []int, k int) int {
	left, prod, count := 0, 1, 0
	for right, x := range nums {
		prod *= x
		for left <= right && prod >= k {
			prod /= nums[left]
			left++
		}
		count += right - left + 1
	}
	return count
}
```

Argument: after repair, every subarray ending at `right` and starting in `[left, right]` is valid, because removing positive values only lowers the product. That is `right - left + 1` new subarrays.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Count | `count++` per `right` | `[1,1], k=2` | 3 | 2 |
| 2 | Count | `right - left` | `[1], k=2` | 1 | 0 |
| 3 | Guard | `for prod >= k` with no `left <= right` | `[1], k=1` | 0 | panic |
| 4 | Comparison | `prod > k` | `[1], k=1` | 0 | 1 |
| 5 | Repair loop | `if` instead of `while` | `[1,2], k=2` | 1 | 2 |
| 6 | Domain | zeros allowed | `[0,5], k=3` | 2 | 3 |

**Fork 1.** The window counts every valid start, not one. `[1,1]`, `k = 2`: the new subarrays at `right = 1` are `[1]` and `[1,1]`.

**Fork 3.** When `k <= 1`, even a single element has product `>= k`, so the window must become empty. Without `left <= right`, `left` passes `right` and `nums[left]` reads out of range. In Go this is `index out of range [1] with length 1`. With the guard, `left = right + 1`, `prod` is back to 1, and `count += 0`.

**Fork 6.** A zero makes `prod` 0 for the rest of the scan, because the window never removes it. The "removing lowers the product" argument needs `nums[i] >= 1`. `[0,5]`, `k = 3`: `prod` stays 0 at `right = 1`, so the code counts `[5]`, whose product is 5.

---

## 7. Subarrays With Exactly K Distinct (LC 992)

**Problem ([LC 992 Subarrays with K Different Integers](https://leetcode.com/problems/subarrays-with-k-different-integers/)):** count the subarrays with exactly `k` distinct integers.

```text
Input:  nums = [1,2,1,2,3], k = 2
Output: 7
```

```go
func subarraysWithKDistinct(nums []int, k int) int {
	return atMostK(nums, k) - atMostK(nums, k-1)
}

func atMostK(nums []int, k int) int {
	count := make(map[int]int)
	left, total := 0, 0
	for right, x := range nums {
		count[x]++
		for len(count) > k {
			count[nums[left]]--
			if count[nums[left]] == 0 {
				delete(count, nums[left])
			}
			left++
		}
		total += right - left + 1
	}
	return total
}
```

"At most `k`" is monotone: removing from the left never breaks it. "Exactly `k`" is not, because removing from the left can drop the count to `k - 1`. The difference of two monotone counts gives the exact one.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Single window | shrink while distinct `> k`, add `right-left+1` when distinct `== k` | `[1,2], k=2` | 1 | 2 |
| 2 | Single window | add 1 per `right` when distinct `== k` | `[1,1], k=1` | 3 | 2 |
| 3 | Subtraction | `atMost(k+1) - atMost(k)` | `[1], k=1` | 1 | 0 |
| 4 | Subtraction | `atMost(k) - atMost(k-2)` | `[1], k=2` | 0 | 1 |
| 5 | Map cleanup | `count[x]--` without `delete` | `[1], k=1` | 1 | panic |
| 6 | Reset on overflow | when a third type arrives, restart from the previous element | `[1,2,3,2]` (LC 904) | 3 | 2 |

**Fork 1.** The window `[left, right]` has `k` distinct values, but a start further right can lose one. `[1,2]`, `k = 2`: the window has 2 distinct, the code adds 2, but `[2]` has only 1 distinct.

**Fork 2.** One per `right` ignores the other valid starts. `[1,1]`, `k = 1`: `right = 1` has two valid starts.

**Fork 3 and 4.** `atMost(k) - atMost(k-1)` leaves the subarrays with exactly `k`. `atMost(k+1) - atMost(k)` counts exactly `k+1`; `atMost(k) - atMost(k-2)` counts exactly `k` plus exactly `k-1`.

**Fork 5.** A key at zero count still counts in `len(count)`. At `k = 0` (from `atMostK(nums, k-1)` when `k = 1`) the loop `len(count) > 0` never ends, `left` runs past the array, and `nums[left]` panics. The same fork breaks LC 904 on `[1,2,3]`.

**Fork 6.** LC 904 keeps at most two types. Setting `left = right` when a third type arrives drops the run of the previous type. `[1,2,3,2]` has the longest run `[2,3,2]` (length 3); the restart at index 2 sees `[3,2]`.

---

## 8. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| A repair that must reach a valid window is a `while`. The `if` form is safe only when the answer is the window length and never the window contents. | LC 209 f1, LC 1004 f1, LC 424 f1, LC 76 f2 |
| Record the longest window after repair. Record the shortest window inside the shrink loop, before `left++`. | LC 209 f3, LC 3 f3, LC 1004 f2 |
| A stored index or counter is valid for the window that existed when it was written. Check it against the current `left`, or remove it when its owner leaves. | LC 3 f1, LC 1004 f3, LC 424 f5, LC 992 f5 |
| A map used as a set needs `delete` at zero when `len(map)` is the validity test. | LC 992 f5, LC 904 |
| Comparison strictness and the `left <= right` guard come from the edge case of the statement (`k <= 1`, `target = x`), not from the sample. | LC 713 f2 to f4, LC 209 f4 |
| The pointer argument needs one monotone quantity. Negative values (LC 209) and zeros (LC 713) remove it. | LC 209 f6, LC 713 f6 |

> [!TIP]
> After writing any window, run three one-element inputs: `[x]` with a threshold equal to `x`, one with the threshold above `x`, and one with the threshold below `x`. These hit most boundary forks above.

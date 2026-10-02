# Sliding Window In Go

Sliding window is a way to maintain state over a contiguous range while scanning once.

The pattern is built from one primitive:

```text
right moves forward exactly once.
window state is updated when right enters.
left either is derived from right, or moves forward to repair the window.
```

Read the note in this order:

| Step | Boundary question | Pattern created |
| --- | --- | --- |
| 1 | Is the length fixed? | only `right` moves; `left = right-k+1` |
| 2 | Can `left` repair violations? | variable window |
| 3 | Do we want the longest valid range? | shrink after invalid, record after repair |
| 4 | Do we want the shortest valid range? | record while valid, then shrink |
| 5 | Do we count windows instead of returning one? | count valid starts, valid ends, or exact K |

After that, the pattern is mostly about what state the window carries: sum, counts, last-seen indexes, frequency debt, a deque, a bitmask, or prefix sums.

![On [2,3,1,2,4,3] a fixed window slides rigidly, the longest window is repaired then recorded, the shortest is recorded then shrunk; left and right only move forward](assets/sliding-window/window-invariant.svg)

---

## 1. Fixed Window: Only `right` Really Moves

Start with the easiest version: the length is fixed at `k`.

There is no real `left` decision. Once `right` is known, the left boundary is:

```text
left = right - k + 1
```

When a new value enters at `right`, the value that leaves is at:

```text
right - k
```

**Problem:** find the maximum sum of any subarray of length `k`.

```text
Input:  nums = [2,1,5,1,3,2], k = 3
Output: 9          (5 + 1 + 3)
```

![Sliding a size-3 window over [2,1,5,1,3,2]: one value enters, one leaves, sums 8, 7, 9, 6, best 9](assets/sliding-window/fixed-window-sum.svg)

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

Invariant:

```text
Before each best update, sum is exactly the sum of the k values ending at right.
```

Interview details:

- This works with negative numbers because the window size is fixed.
- Initialize `best` from the first complete window, not `0`.
- You do not need `left++`; it is implicit in `right-k`.

### Fixed Window With Frequency State

The boundary rule stays the same, but the state changes from a scalar sum to character counts.

**Problem ([LC 567 Permutation in String](https://leetcode.com/problems/permutation-in-string/)):** return true if `text` contains any permutation of `pattern`.

```text
Input:  pattern = "ab", text = "eidbaooo"          (LeetCode calls them s1 and s2)
Output: true          ("ba" is a permutation of "ab")
```

![need and missing on pattern "ab" and text "eidbaooo": missing reaches 0 at right 4](assets/sliding-window/fixed-window-frequency.svg)

```go
func checkInclusion(pattern string, text string) bool {
	if len(pattern) > len(text) {
		return false
	}

	var need [26]int
	for i := 0; i < len(pattern); i++ {
		need[pattern[i]-'a']++
	}

	missing := len(pattern)
	for right := 0; right < len(text); right++ {
		in := text[right] - 'a'
		need[in]--
		if need[in] >= 0 {
			missing--
		}

		if right >= len(pattern) {
			out := text[right-len(pattern)] - 'a'
			need[out]++
			if need[out] > 0 {
				missing++
			}
		}

		if right >= len(pattern)-1 && missing == 0 {
			return true
		}
	}

	return false
}
```

Code diff from fixed-size sum:

```diff
- sum += nums[right]
- sum -= nums[right-k]
- answer from sum
+ need[text[right]-'a']--
+ if right >= len(pattern) {
+     need[text[right-len(pattern)]-'a']++
+ }
+ answer from missing == 0
```

The window length is still fixed. Only the maintained state changed.

## 2. Variable Window: `left` Becomes A Repair Pointer

Now remove the fixed length.

`right` still moves forward once. The difference is that `left` becomes an active pointer that repairs the invariant.

Base variable-window skeleton:

```go
left := 0
for right := 0; right < len(nums); right++ {
	// add nums[right] to state

	for windowIsInvalid {
		// remove nums[left] from state
		left++
	}

	// window [left, right] is valid here
}
```

To watch the loop run, take the longest subarray with sum at most `limit` on non-negative numbers:

```text
Input:  nums = [2,3,1,2,4,3], limit = 7
Output: 3          ([2,3,1], [3,1,2] or [1,2,4])
```

![Variable window on [2,3,1,2,4,3] with limit 7: add right, repair with left, then read the window; repairs happen at right 3, 4 and 5](assets/sliding-window/variable-window-repair.svg)

Code diff from fixed window:

```diff
- for right := k; right < len(nums); right++ {
-     sum += nums[right]
-     sum -= nums[right-k]
-     update answer
- }
+ left := 0
+ for right := 0; right < len(nums); right++ {
+     add nums[right]
+     for windowIsInvalid {
+         remove nums[left]
+         left++
+     }
+     update answer from repaired window
+ }
```

Most sliding-window interview problems use this version.

---

## 3. Longest Valid Window: Shrink Only After Invalid

For longest-window problems, the window is allowed to expand until it breaks. Then `left` repairs it.

**Problem ([LC 1004 Max Consecutive Ones III](https://leetcode.com/problems/max-consecutive-ones-iii/)):** find the longest subarray with at most `k` zeroes.

```text
Input:  nums = [1,1,1,0,0,0,1,1,1,1,0], k = 2
Output: 6          ([0,0,1,1,1,1])
```

![longestOnes on [1,1,1,0,0,0,1,1,1,1,0] with k 2: zeros use the budget, left repairs when the third zero enters, best window 6](assets/sliding-window/longest-window-ones.svg)

```go
func longestOnes(nums []int, k int) int {
	left := 0
	zeros := 0
	best := 0

	for right := 0; right < len(nums); right++ {
		if nums[right] == 0 {
			zeros++
		}

		for zeros > k {
			if nums[left] == 0 {
				zeros--
			}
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

Code diff from the generic variable-window skeleton:

```diff
  add nums[right]
- for windowIsInvalid {
+ for zeros > k {
      remove nums[left]
      left++
  }
- update answer from repaired window
+ best = max(best, right-left+1)
```

This creates:

| State | Invalid when | Problem family |
| --- | --- | --- |
| zero count | `zeros > k` | max consecutive ones with flips |
| distinct count | `distinct > k` | longest substring/subarray with at most k distinct |
| replacement count | `windowLen - maxFreq > k` | longest repeating character replacement |
| non-negative sum | `sum > target` | longest subarray with sum at most target |

The common shape is:

```text
expand until illegal, repair until legal, record maximum after repair
```

### Distinct-Count Window: A Map With Deletion

A zero count is one integer. Counting distinct values needs a count per value, so the state becomes a map, and `len(count)` is the distinct number.

**Problem ([LC 904 Fruit Into Baskets](https://leetcode.com/problems/fruit-into-baskets/)):** each `fruits[i]` is a type. Pick one contiguous run that holds at most two types and return the longest length.

```text
Input:  fruits = [1,2,3,2,2]
Output: 4          ([2,3,2,2])
```

![totalFruit on [1,2,3,2,2]: the map of counts, the third type entering at right 2, and left deleting type 1 when its count reaches 0](assets/sliding-window/distinct-count-map.svg)

```go
func totalFruit(fruits []int) int {
	count := make(map[int]int)
	left, best := 0, 0

	for right, f := range fruits {
		count[f]++

		for len(count) > 2 {
			count[fruits[left]]--
			if count[fruits[left]] == 0 {
				delete(count, fruits[left])
			}
			left++
		}

		best = max(best, right-left+1)
	}

	return best
}
```

Code diff from the zero-budget window:

```diff
- if nums[right] == 0 {
-     zeros++
- }
- for zeros > k {
-     if nums[left] == 0 {
-         zeros--
-     }
-     left++
- }
+ count[f]++
+ for len(count) > 2 {
+     count[fruits[left]]--
+     if count[fruits[left]] == 0 {
+         delete(count, fruits[left])
+     }
+     left++
+ }
```

> [!WARNING]
> `len(count)` counts keys. A key whose count reached 0 must be deleted, or the window looks like it holds three types when it holds two.

---

## 4. Map Jump: Uniqueness Without Step-By-Step Shrink

A map can do more than count frequencies. For "no duplicates", storing the last seen index lets `left` jump instead of moving one step at a time.

**Problem ([LC 3 Longest Substring Without Repeating Characters](https://leetcode.com/problems/longest-substring-without-repeating-characters/)):** return the length of the longest substring without repeated characters.

```text
Input:  s = "abcabcbb"
Output: 3          ("abc")

Input:  s = "abba"
Output: 2          ("ab" or "ba"; the second a must not move left backward)
```

![last-seen jumps on "abcabcbb", and why "abba" needs the prev >= left check](assets/sliding-window/last-seen-jump.svg)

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

Code diff from the longest-window repair loop:

```diff
  add s[right]
- for windowIsInvalid {
-     remove s[left]
-     left++
- }
+ if previous index of s[right] is inside the window {
+     left = previous index + 1
+ }
  best = max(best, right-left+1)
```

Why the jump is safe:

```text
If s[right] last appeared at prev inside [left, right-1],
then every start from left through prev creates a duplicate.
The earliest valid start is prev+1.
```

This is still sliding window. The repair step happens in one jump instead of many small steps.

---

## 5. Frequency Budget: Replacement Window

Some windows need a frequency table plus a derived statistic. This pattern is still a longest-valid-window problem, but the invalid condition is not a direct count like `zeros > k`.

**Problem ([LC 424 Longest Repeating Character Replacement](https://leetcode.com/problems/longest-repeating-character-replacement/)):** given an uppercase string `s` and an integer `k`, you may replace at most `k` characters in one substring. Return the length of the longest substring that can be turned into one repeated character.

```text
Input:  s = "AABABBA", k = 1
Output: 4          ("AABA" becomes "AAAA")
```

The key question is:

```text
For this window, what is the cheapest target character?
```

The cheapest target is the most frequent character already inside the window. Keep those copies and replace every other character.

For a window:

```text
replacements needed = window length - max frequency inside the window
```

Example:

```text
s = "AABABBA", k = 1
window "AABA":
  count(A) = 3
  count(B) = 1
  best target = A
  replacements needed = 4 - 3 = 1

So "AABA" is valid because one B can become A.
```

![characterReplacement on "AABABBA" with k 1: sage cells are the majority letter to keep, terracotta cells are replaced, repairs at right 4 and 6](assets/sliding-window/replacement-budget.svg)

If the window needs more than `k` replacements, expanding further cannot repair the current window. The only way to reduce the replacement need for this `right` is to move `left` and remove characters from the window.

Invariant:

```text
After the shrink loop, the current window can be converted into one repeated
character using at most k replacements.
```

Clean version:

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

func maxCount26(count [26]int) int {
	best := 0
	for _, v := range count {
		if v > best {
			best = v
		}
	}
	return best
}
```

Code diff from longest window with zero budget:

```diff
- if nums[right] == 0 {
-     zeros++
- }
- for zeros > k {
-     if nums[left] == 0 {
-         zeros--
-     }
-     left++
- }
+ count[s[right]-'A']++
+ for windowLen - maxCount26(count) > k {
+     count[s[left]-'A']--
+     left++
+ }
  best = max(best, right-left+1)
```

Optimization note: a common O(n) version keeps a non-decreasing `maxFreq` instead of recomputing over 26 letters. That is fine here because the answer is only a maximum length. Do not blindly use stale max frequency for minimum-window problems or exact output reconstruction.

---

## 6. Shortest Valid Window: Shrink While Still Valid

Shortest-window problems also shrink, but for a different reason, and the two are easy to mix up.

For longest problems, shrinking repairs the window: `right` made the window invalid.

For shortest problems, shrinking looks for a smaller answer: the window is already valid, so try to make it smaller.

| Goal | Shrink condition | Answer timing | Meaning |
| --- | --- | --- | --- |
| longest valid | while invalid | after repair | widest valid window ending at `right` |
| shortest valid | while valid | before each shrink | every valid shrink is a candidate |

**Problem ([LC 209 Minimum Size Subarray Sum](https://leetcode.com/problems/minimum-size-subarray-sum/)):** given positive integers, find the minimum length subarray with sum `>= target`.

```text
Input:  target = 7, nums = [2,3,1,2,4,3]
Output: 2          ([4,3])
```

![minSubArrayLen on [2,3,1,2,4,3] with target 7: eleven events, records 4, 4, 3, 3, 2, and where longest and shortest windows record](assets/sliding-window/shortest-window-sum.svg)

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

Code diff from longest valid window:

```diff
  add nums[right]
- for windowIsInvalid {
-     remove nums[left]
-     left++
- }
- best = max(best, right-left+1)
+ for windowIsValid {
+     best = min(best, right-left+1)
+     remove nums[left]
+     left++
+ }
```

Why this proof needs positive numbers:

```text
If every value is positive:
  expanding right never decreases sum
  moving left never increases sum

So once sum >= target, left can move forward until the window stops satisfying
the target. Every step before it breaks is a smaller valid candidate.
```

If negative numbers are allowed, this proof is false. Use prefix sums plus a monotonic deque instead.

---

## 7. Frequency Debt: Minimum Covering Window

Now combine the shortest-window pattern with a frequency map.

Instead of:

```text
valid when sum >= target
```

use:

```text
valid when all required character copies are covered
```

**Problem ([LC 76 Minimum Window Substring](https://leetcode.com/problems/minimum-window-substring/)):** given strings `s` and `t`, return the smallest substring of `s` that contains every character copy required by `t`. If `t = "AABC"`, the window must contain two A's, one B, and one C. A single A is not enough.

```text
Input:  s = "ADOBECODEBANC", t = "ABC"
Output: "BANC"
```

This is not a set membership problem. It is a multiset coverage problem:

```text
t = "AABC"
required debt at start:
  A -> 2
  B -> 1
  C -> 1
```

The map `need` means:

```text
need[c] = how many more copies of c the current window still owes
```

`missing` is the total number of required character copies still unpaid.

To see duplicates and surplus, trace a smaller input with `t = "AABC"`:

```text
Input:  s = "ABAACB", t = "AABC"
Output: "BAAC"
```

![minWindow on "ABAACB" with t "AABC": need counts what is owed, the third A goes to surplus, removing the surplus A keeps coverage and removing B breaks it](assets/sliding-window/min-window-debt.svg)

The incoming-character rule is:

```text
When c enters:
  if need[c] > 0, this c pays real debt, so missing--
  need[c]--
```

Why decrement even when `need[c]` is already zero or negative? Because that records surplus. Surplus matters when `left` later removes a character. If the window has extra A's, removing one A should not immediately break coverage.

The outgoing-character rule is:

```text
When c leaves:
  need[c]++
  if need[c] > 0, removing c created real debt, so missing++
```

So `missing == 0` is the same kind of validity test as `sum >= target` in the shortest positive-sum problem. Once the window is valid, record it and move `left` while it remains valid.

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
	bestLeft := 0
	bestLen := len(s) + 1

	for right := 0; right < len(s); right++ {
		c := s[right]
		if _, ok := need[c]; ok {
			if need[c] > 0 {
				missing--
			}
			need[c]--
		}

		for missing == 0 {
			length := right - left + 1
			if length < bestLen {
				bestLen = length
				bestLeft = left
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

The full run on the LeetCode sample:

![minWindow on "ADOBECODEBANC" with t "ABC": the smallest window recorded at each right, covers ADOBEC, CODEBA and BANC, answer BANC](assets/sliding-window/frequency-debt-trace.svg)

Code diff from shortest positive-sum window:

```diff
- sum += nums[right]
- for sum >= target {
-     best = min(best, right-left+1)
-     sum -= nums[left]
-     left++
- }
+ if s[right] is required {
+     if need[s[right]] > 0 {
+         missing--
+     }
+     need[s[right]]--
+ }
+ for missing == 0 {
+     best = min(best, right-left+1)
+     restore s[left] into need
+     if restoring creates debt {
+         missing++
+     }
+     left++
+ }
```

The important symmetry:

| Shortest sum window | Minimum covering window |
| --- | --- |
| `sum` tracks how much value the window has | `missing` tracks how much required debt remains |
| valid when `sum >= target` | valid when `missing == 0` |
| removing `nums[left]` may make sum too small | removing `s[left]` may create character debt |
| shrink while valid | shrink while covered |

Frequency debt meaning:

| `need[c]` | Meaning |
| --- | --- |
| `> 0` | still missing copies of `c` |
| `== 0` | exactly paid |
| `< 0` | surplus copies in the current window |

Note that `missing` counts total missing character copies, not distinct character types. That is what makes `t = "AABC"` work.

---

## 8. Count At Most Windows: Add All Valid Suffixes

Now keep the longest-window repair loop, but change the answer.

After repair, `[left, right]` is valid. If the predicate remains valid when removing items from the left, then every suffix ending at `right` is valid:

```text
[left, right]
[left+1, right]
[left+2, right]
...
[right, right]
```

That is `right-left+1` windows.

**Problem ([LC 713 Subarray Product Less Than K](https://leetcode.com/problems/subarray-product-less-than-k/)):** count subarrays with product less than `k`, where all `nums[i]` are positive.

```text
Input:  nums = [10,5,2,6], k = 100
Output: 8          ([10] [5] [2] [6] [10,5] [5,2] [2,6] [5,2,6])
```

![Product below 100 on [10,5,2,6]: right adds right minus left plus 1 subarrays, 1 + 2 + 2 + 3 = 8, and every suffix of the window has a smaller product](assets/sliding-window/count-at-most-suffixes.svg)

```go
func numSubarrayProductLessThanK(nums []int, k int) int {
	if k <= 1 {
		return 0
	}

	left := 0
	product := 1
	total := 0

	for right := 0; right < len(nums); right++ {
		product *= nums[right]

		for product >= k {
			product /= nums[left]
			left++
		}

		total += right - left + 1
	}

	return total
}
```

Code diff from longest valid window:

```diff
  add nums[right]
  for windowIsInvalid {
      remove nums[left]
      left++
  }
- best = max(best, right-left+1)
+ total += right - left + 1
```

This creates:

| Constraint | Why suffix count works |
| --- | --- |
| product `< k` with positive numbers | removing left factors cannot increase product |
| sum `<= k` with non-negative numbers | removing left values cannot increase sum |
| at most `k` distinct | removing values cannot create more distinct values |
| at most `k` odd numbers | removing values cannot create more odd numbers |

Do not use `right-left+1` unless every suffix of a valid window is also valid.

---

## 9. Count At Least Windows: Add All Right Extensions

The earlier counting pattern used:

```text
total += right - left + 1
```

That works for "at most" properties because every suffix of a valid window remains valid.

For "at least" properties, the direction flips. Once `[left, right]` is valid, extending `right` further cannot break the property. So every end position from `right` through `n-1` is valid:

```text
total += n - right
```

**Problem ([LC 1358 Number of Substrings Containing All Three Characters](https://leetcode.com/problems/number-of-substrings-containing-all-three-characters/)):** given a string containing only `a`, `b`, and `c`, count substrings containing at least one of each character.

```text
Input:  s = "abcabc"
Output: 10         (abc, abca, abcab, abcabc, bca, bcab, bcabc, cab, cabc, abc)
```

![numberOfSubstrings on "abcabc": each valid window adds every end from right to n minus 1, 4 + 3 + 2 + 1 = 10](assets/sliding-window/count-at-least-extensions.svg)

```go
func numberOfSubstrings(s string) int {
	var count [3]int
	left := 0
	total := 0
	n := len(s)

	for right := 0; right < n; right++ {
		count[s[right]-'a']++

		for count[0] > 0 && count[1] > 0 && count[2] > 0 {
			total += n - right
			count[s[left]-'a']--
			left++
		}
	}

	return total
}
```

Code diff from shortest covering window:

```diff
  add s[right] to coverage state
  for windowIsCovered {
-     best = min(best, right-left+1)
+     total += n - right
      remove s[left]
      left++
  }
```

Why `n - right` is correct:

```text
If [left, right] already contains a, b, and c,
then [left, right+1], [left, right+2], ... also contain them.
```

This creates:

| State | Valid when | Count contribution |
| --- | --- | --- |
| counts of `a`, `b`, `c` | all are positive | `n - right` |
| count of global max value | count `>= k` | `n - right` |
| number of equal pairs | pairs `>= k` | `n - right` |

The mirror rule:

```text
at most count  -> after repair, add valid starts: right-left+1
at least count -> while valid, add valid ends: n-right
```

---

## 10. Exactly K: Build It From Two At-Most Windows

Exact constraints often do not have one clean repair direction.

For example, "exactly k distinct" can be invalid because it has too few distinct values or too many distinct values. A single shrink loop naturally repairs only the "too many" side.

So count:

```text
exactly(k) = atMost(k) - atMost(k-1)
```

**Problem ([LC 992 Subarrays with K Different Integers](https://leetcode.com/problems/subarrays-with-k-different-integers/)):** count subarrays with exactly `k` distinct integers.

```text
Input:  nums = [1,2,1,2,3], k = 2
Output: 7          ([1,2] [2,1] [1,2] [1,2,1] [2,1,2] [1,2,1,2] [2,3])
```

![Exactly 2 distinct on [1,2,1,2,3]: atMost(2) is 12, atMost(1) is 5, the difference 7 is the cells with two distinct values](assets/sliding-window/at-most-to-exactly.svg)

```go
func subarraysWithKDistinct(nums []int, k int) int {
	return atMostKDistinct(nums, k) - atMostKDistinct(nums, k-1)
}

func atMostKDistinct(nums []int, k int) int {
	if k < 0 {
		return 0
	}

	freq := make(map[int]int)
	left := 0
	distinct := 0
	total := 0

	for right := 0; right < len(nums); right++ {
		x := nums[right]
		if freq[x] == 0 {
			distinct++
		}
		freq[x]++

		for distinct > k {
			y := nums[left]
			freq[y]--
			if freq[y] == 0 {
				delete(freq, y)
				distinct--
			}
			left++
		}

		total += right - left + 1
	}

	return total
}
```

Code diff from count-valid-windows:

```diff
- product *= nums[right]
- for product >= k {
-     product /= nums[left]
-     left++
- }
+ if freq[nums[right]] == 0 {
+     distinct++
+ }
+ freq[nums[right]]++
+ for distinct > k {
+     freq[nums[left]]--
+     if freq[nums[left]] == 0 {
+         delete(freq, nums[left])
+         distinct--
+     }
+     left++
+ }
  total += right - left + 1
```

What changed:

```text
The window state is no longer one scalar like sum or product.
It is a frequency map plus a distinct counter.
```

This same construction solves:

- subarrays with exactly `k` distinct integers
- binary subarrays with sum exactly `goal`
- count nice subarrays with exactly `k` odd numbers

For binary sum and odd-count problems, `atMost` can use a scalar count instead of a map.

---

## 11. Fixed Window With A Monotonic Deque

Fixed-size windows are easy for sums because subtraction gives O(1) updates. They are harder for maximum/minimum because removing the outgoing value does not reveal the next maximum.

Add a monotonic deque of indexes.

**Problem ([LC 239 Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/)):** return the maximum value in every subarray of size `k`.

```text
Input:  nums = [1,3,-1,-3,5,3,6,7], k = 3
Output: [3,3,5,5,6,7]
```

![maxSlidingWindow on [1,3,-1,-3,5,3,6,7] with k 3: the deque of index and value, pops at the back, expiry at the front, outputs 3,3,5,5,6,7](assets/sliding-window/deque-window-max.svg)

```go
func maxSlidingWindow(nums []int, k int) []int {
	if k <= 0 || k > len(nums) {
		return nil
	}

	deque := make([]int, 0, len(nums)) // indexes with decreasing values
	ans := make([]int, 0, len(nums)-k+1)

	for right := 0; right < len(nums); right++ {
		for len(deque) > 0 && deque[0] <= right-k {
			deque = deque[1:]
		}

		for len(deque) > 0 && nums[deque[len(deque)-1]] <= nums[right] {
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

Code diff from fixed-size sum:

```diff
  for right := 0; right < len(nums); right++ {
-     add nums[right]
-     remove nums[right-k]
-     answer from scalar sum
+     expire indexes where index <= right-k
+     remove smaller values from the deque back
+     push right
+     answer from nums[deque[0]]
  }
```

Why indexes, not values:

- indexes tell you when an item expires
- indexes still let you read values
- duplicate values need distinct positions

The back-pop proof:

```text
If nums[right] >= nums[old] and right is later,
old can never be the maximum of a future window that contains both.
The newer value dominates it.
```

## 12. Bitmask Window: Membership Without A Map

When the alphabet is "bit positions," a bitmask can replace a set or frequency map.

**Problem ([LC 2401 Longest Nice Subarray](https://leetcode.com/problems/longest-nice-subarray/)):** return the length of the longest subarray where every pair of elements has bitwise AND equal to 0.

```text
Input:  nums = [1,3,8,48,10]
Output: 3          ([3,8,48])
```

![Bitmask window on [1,3,8,48,10]: the mask is the OR of the window, an overlap with x means drop from the left, the window [3,8,48] reaches length 3](assets/sliding-window/bitmask-window.svg)

For the current valid window, `mask` is the OR of all numbers in it. If `mask & nums[right] != 0`, the incoming number shares a bit with some existing number, so the window is invalid.

```go
func longestNiceSubarray(nums []int) int {
	left := 0
	mask := 0
	best := 0

	for right, x := range nums {
		for mask&x != 0 {
			mask ^= nums[left]
			left++
		}

		mask |= x
		length := right - left + 1
		if length > best {
			best = length
		}
	}

	return best
}
```

Code diff from map-based uniqueness:

```diff
- if previous index of s[right] is inside the window {
-     left = previous index + 1
- }
+ for mask & nums[right] != 0 {
+     mask ^= nums[left]
+     left++
+ }
+ mask |= nums[right]
  best = max(best, right-left+1)
```

Why XOR removal is safe here:

```text
The maintained valid window has no overlapping set bits.
Therefore each set bit appears in at most one window element.
Removing nums[left] can toggle its bits out with XOR.
```

---

## 13. Complement Window: Pick Ends By Dropping The Middle

Some problems look like sliding window but the chosen elements are not contiguous.

**Problem ([LC 1423 Maximum Points You Can Obtain from Cards](https://leetcode.com/problems/maximum-points-you-can-obtain-from-cards/)):** you can pick exactly `k` cards from either the left end or the right end. Return the maximum score.

```text
Input:  cardPoints = [1,2,3,4,5,6,1], k = 3
Output: 12         (the last three cards: 5 + 6 + 1)
```

![maxScore on [1,2,3,4,5,6,1] with k 3: the left-behind middle window of size 4 has sums 10, 14, 18, 16, the smallest leaves 12](assets/sliding-window/complement-window.svg)

The picked cards are two edge blocks, not one window. Flip the problem:

```text
Instead of maximizing what you pick,
minimize the contiguous middle block you leave behind.
```

If `n` is the number of cards, leaving behind `n-k` cards means:

```text
answer = total sum - minimum sum of any fixed window of size n-k
```

```go
func maxScore(cardPoints []int, k int) int {
	n := len(cardPoints)
	total := 0
	for _, x := range cardPoints {
		total += x
	}

	keep := n - k
	if keep == 0 {
		return total
	}

	window := 0
	for i := 0; i < keep; i++ {
		window += cardPoints[i]
	}
	minWindow := window

	for right := keep; right < n; right++ {
		window += cardPoints[right]
		window -= cardPoints[right-keep]
		if window < minWindow {
			minWindow = window
		}
	}

	return total - minWindow
}
```

Code diff from fixed-size max sum:

```diff
- best = max(best, windowSum)
- return best
+ minWindow = min(minWindow, windowSum)
+ return total - minWindow
```

This same idea appears when an operation removes from the ends. If the remaining middle subarray is easier to reason about, solve for the middle.

---

## 14. Outside-Window Validity: The Window Is What You Replace

Usually the window state describes what is inside `[left, right]`. Some replacement problems are easier if the state describes what remains outside the window.

**Problem ([LC 1234 Replace the Substring for Balanced String](https://leetcode.com/problems/replace-the-substring-for-balanced-string/)):** given a string containing `Q`, `W`, `E`, and `R`, replace the shortest substring so the final string has each character exactly `n/4` times.

```text
Input:  s = "QQQW"
Output: 2          (replace "QQ" with "ER")
```

![balancedString on "QQQW": bars count the characters outside the window against the budget of 1, the window QQ is valid at length 2](assets/sliding-window/outside-window-balanced.svg)

A replacement window is valid when the outside characters are already not over budget:

```text
outside Q <= n/4
outside W <= n/4
outside E <= n/4
outside R <= n/4
```

Why? Because the chosen window can be replaced with whatever characters are missing.

```go
func balancedString(s string) int {
	n := len(s)
	target := n / 4
	var outside [128]int

	for i := 0; i < n; i++ {
		outside[s[i]]++
	}

	if outside['Q'] == target && outside['W'] == target &&
		outside['E'] == target && outside['R'] == target {
		return 0
	}

	left := 0
	best := n

	for right := 0; right < n; right++ {
		outside[s[right]]-- // s[right] enters the replacement window

		for left <= right &&
			outside['Q'] <= target &&
			outside['W'] <= target &&
			outside['E'] <= target &&
			outside['R'] <= target {
			length := right - left + 1
			if length < best {
				best = length
			}

			outside[s[left]]++ // s[left] leaves the replacement window
			left++
		}
	}

	return best
}
```

Code diff from minimum window substring:

```diff
- need tracks what the inside window must contain
- valid when inside window pays all debt
+ outside tracks what remains after removing the window
+ valid when outside has no over-budget character
```

What changed:

```text
Window validity can be about the complement of the window.
When replacing the window is allowed, ask whether the outside is already fixable.
```

---

## 15. When Plain Sliding Window Fails: Negative Numbers

The positive-sum shortest window worked because the sum moved monotonically:

```text
add right -> sum does not decrease
remove left -> sum does not increase
```

Negative numbers break that.

**Problem ([LC 862 Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/)):** given integers that may be negative, find the shortest non-empty subarray with sum `>= k`.

```text
Input:  nums = [2,-1,2], k = 3
Output: 3
```

![shortestSubarray on [2,-1,2] with k 3: the window sum is not monotone, prefix sums 0,2,1,3, index 1 is dominated by index 2, and 3 minus 0 gives length 3](assets/sliding-window/negative-prefix-deque.svg)

Use prefix sums plus a monotonic deque:

```go
func shortestSubarray(nums []int, k int) int {
	n := len(nums)
	prefix := make([]int64, n+1)
	for i := 0; i < n; i++ {
		prefix[i+1] = prefix[i] + int64(nums[i])
	}

	target := int64(k)
	deque := make([]int, 0, n+1) // prefix indexes with increasing prefix sums
	best := n + 1

	for right := 0; right <= n; right++ {
		for len(deque) > 0 && prefix[right]-prefix[deque[0]] >= target {
			length := right - deque[0]
			if length < best {
				best = length
			}
			deque = deque[1:]
		}

		for len(deque) > 0 && prefix[deque[len(deque)-1]] >= prefix[right] {
			deque = deque[:len(deque)-1]
		}

		deque = append(deque, right)
	}

	if best == n+1 {
		return -1
	}
	return best
}
```

This is not the same as the positive-sum sliding window. The diff is conceptual:

```diff
- maintain sum over [left, right]
- move left while sum >= target
+ maintain prefix sums P[i]
+ need P[right] - P[left] >= target
+ keep candidate left indexes in increasing prefix-sum order
```

Why the deque works:

```text
For a fixed right prefix P[right], a valid left has:
    P[right] - P[left] >= k

If a later left has a smaller or equal prefix sum than an older left,
the older left is dominated:
    later left gives shorter length
    smaller prefix gives larger sum
```

## The Data Structure Follows The Validity Test

Each section above picked one structure to answer one question about the window: a total, copies owed, distinct keys, the last index, the maximum, shared bits, or a prefix difference. The figure lists them with the snapshot each held on its sample.

![Window state by data structure: scalar, count array with missing, map of counts, last-seen map, monotonic deque, bitmask, prefix sums with a deque, and what right entering and left leaving do to each](assets/sliding-window/window-state-structures.svg)

## Interview Decision Tree

Use this order while reading the problem:

```text
1. Is the answer over contiguous ranges?
   If no, sliding window is probably not the main pattern.

2. Is the window length fixed?
   If yes, start with right-k to remove the outgoing item.

3. Is the length variable and the constraint repairable by moving left?
   If yes, use right to expand and left to repair.

4. Are you maximizing a valid window?
   Shrink only while invalid. Record after repair.

5. Does the invariant need membership or counts?
   Add a set, map, or fixed array.

6. Are you minimizing a valid window?
   Shrink while valid. Record before each shrink.

7. Are you counting all valid windows?
   After repair, add right-left+1 only if every suffix remains valid.

8. Are you counting windows with an at-least property?
   While valid, add n-right because every later end also works.

9. Is the problem asking exactly K?
   Try atMost(K) - atMost(K-1).

10. Does each fixed window need max/min?
    Add a monotonic deque.

11. Is membership naturally represented by occupied bits?
    Use a bitmask instead of a map.

12. Does the operation pick from both ends?
    Flip the problem into the middle window that remains.

13. Does the operation replace one substring?
    Track whether the outside of the window is already valid.

14. Do negative numbers break sum monotonicity?
    Use prefix sums, often with a deque or hash map.
```

## Common Interview Pitfalls

| Pitfall | Correct move |
| --- | --- |
| saying "two pointers" without naming the invariant | state exactly what the window guarantees |
| using a shrink loop for fixed-size windows | compute outgoing index as `right-k` |
| recording longest answer before repair | repair first, then record |
| recording shortest answer only after the shrink loop | record inside the valid loop before removing left |
| using `if` when multiple left moves may be required | use `for` unless one removal is provably enough |
| counting one valid window per `right` | use `right-left+1` for at-most starts or `n-right` for at-least ends |
| forcing exact K directly | try `atMost(k) - atMost(k-1)` |
| solving pick-from-ends directly with many cases | flip to the contiguous middle window |
| treating replacement substring problems as inside coverage only | check whether outside the window is already valid |
| using plain sum window with negative numbers | switch to prefix sums |
| storing values in a max-window deque | store indexes for expiry and duplicates |
| using a map when the state is just occupied bits | use a bitmask when overlap is the invariant |
| ignoring duplicate requirements in minimum window | count total missing copies, not just distinct keys |

## Practice Ladder

| Level | Problem | Pattern created |
| --- | --- | --- |
| 1 | Maximum Sum Subarray of Size K | fixed window, implicit left |
| 2 | [Max Consecutive Ones III](https://leetcode.com/problems/max-consecutive-ones-iii/) | longest valid under budget |
| 2 | [Permutation in String](https://leetcode.com/problems/permutation-in-string/) | fixed window plus frequency debt |
| 2 | [Minimum Size Subarray Sum](https://leetcode.com/problems/minimum-size-subarray-sum/) | shortest valid positive-sum window |
| 2 | [Subarray Product Less Than K](https://leetcode.com/problems/subarray-product-less-than-k/) | count all valid suffixes |
| 3 | [Longest Substring Without Repeating Characters](https://leetcode.com/problems/longest-substring-without-repeating-characters/) | last-seen jump map |
| 3 | [Fruit Into Baskets](https://leetcode.com/problems/fruit-into-baskets/) | at most two distinct with map |
| 3 | [Longest Repeating Character Replacement](https://leetcode.com/problems/longest-repeating-character-replacement/) | frequency array plus derived max |
| 3 | [Number of Substrings Containing All Three Characters](https://leetcode.com/problems/number-of-substrings-containing-all-three-characters/) | count all valid right extensions |
| 4 | [Minimum Window Substring](https://leetcode.com/problems/minimum-window-substring/) | shortest window plus frequency debt |
| 4 | [Subarrays with K Different Integers](https://leetcode.com/problems/subarrays-with-k-different-integers/) | exactly K via two at-most counts |
| 4 | [Count Number of Nice Subarrays](https://leetcode.com/problems/count-number-of-nice-subarrays/) | exactly K via at-most scalar count |
| 4 | [Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/) | fixed window plus monotonic deque |
| 4 | [Longest Nice Subarray](https://leetcode.com/problems/longest-nice-subarray/) | bitmask membership window |
| 4 | [Maximum Points You Can Obtain from Cards](https://leetcode.com/problems/maximum-points-you-can-obtain-from-cards/) | complement fixed window |
| 4 | [Replace the Substring for Balanced String](https://leetcode.com/problems/replace-the-substring-for-balanced-string/) | outside-window validity |
| 4 | [Count Subarrays Where Max Element Appears at Least K Times](https://leetcode.com/problems/count-subarrays-where-max-element-appears-at-least-k-times/) | count all valid right extensions |
| 5 | [Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/) | prefix sums plus monotonic deque |

## What To Say In A Strong Interview Explanation

```text
The answer is over contiguous ranges.
The right pointer is the scan pointer; it moves once.
The window state is ...
The invariant is ...
If the length is fixed, the outgoing index is right-k.
If the length is variable, left moves because ...
I update the answer when ...
Each element enters once and leaves once, so the time is O(n).
```

For exact K:

```text
Exact K has two invalid directions, too few and too many.
At-most K has one repair direction, so I will count atMost(K) and subtract atMost(K-1).
```

For shortest windows:

```text
I shrink while the window is valid, not because it is broken, but because every
valid shrink is a smaller candidate.
```

# Decision Audit: Two Pointers

Companion to: `two-pointers.md` (sections 1 to 7), `container-with-most-water-decision-audit.md` (the shorter-wall choice), `pitfall-patterns.md`

Every counterexample below was run against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice. Rows marked "safe" had no failing input, so they are alternatives that also work.

---

## 0. Choice Map

| Family | Pointer rule | Decision that is easy to get wrong | Problem |
|---|---|---|---|
| Converging on sorted input | the comparison removes a row or a column | which pointer moves, `<` or `<=` in the loop | LC 167, LC 15, LC 42 |
| Converging with a skip | both move on a match, junk is skipped | skip guard, what counts as a character | LC 125 |
| Read and write | `write` marks the end of the kept prefix | what `a[read]` is compared with, swap or assign | LC 26, LC 80, LC 283 |
| Three regions | `mid` classifies the unknown zone | which swap lets `mid` advance | LC 75 |
| One pointer per input | fill from the end, advance on a match | fill direction, draining the leftover | LC 88, LC 392 |
| Fast and slow | the gap between pointers is the signal | speeds, the check after the loop, the gap size | LC 141, LC 142, LC 876, LC 19 |

Every fork below is a place where the other column plausibly fits.

---

## 1. Two Sum II, Sorted Input (LC 167)

**Problem ([LC 167 Two Sum II](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/)):** `numbers` is sorted ascending. Return the 1-indexed pair that adds to `target`. Exactly one solution exists.

```text
Input:  numbers = [2,7,11,15], target = 9
Output: [1,2]
```

```go
func twoSum(nums []int, target int) []int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return []int{left + 1, right + 1}
		case sum < target:
			left++
		default:
			right--
		}
	}
	return nil
}
```

Argument: if `sum < target`, `nums[left]` plus any element at or before `right` is also too small, so `left` cannot be in the answer. The mirror holds for `right`. Each move discards one index that is provably not in the pair.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop bound | `left <= right`, solution guaranteed | none up to `n = 5` | safe | safe |
| 2 | Loop bound | `left <= right`, no solution possible | `[-1]`, `target = -2` | none | `[1,1]` |
| 3 | Mismatch | move both pointers | `[-2,-1,-1]`, `target = -2` | `[2,3]` | none |
| 4 | Directions | `sum < target` moves `right` | `[-2,-1,-1]`, `target = -2` | `[2,3]` | none |
| 5 | Input | unsorted | `[1,3,2]`, `target = 4` | `[1,2]` | none |
| 6 | Pruning | stop when `nums[left] > target` | `[-2,-1]`, `target = -3` | `[1,2]` | none |
| 7 | Domain | negative values, duplicates | none up to `n = 5` | safe | safe |
| 8 | Result | return 0-indexed | `[-2,-1]`, `target = -3` | `[1,2]` | `[0,1]` |

**Fork 1 and 2.** With one guaranteed solution, the real pair is inside `[left, right]` until it is found, so the pointers never reach the same index first and `<=` is harmless. Without the guarantee, `<=` pairs an element with itself: `[-1]`, target `-2` returns `[1,1]`. Inside 3Sum the inner call has no guarantee, so use `left < right`.

**Fork 3.** A failed compare rules out one index, not two. `[-2,-1,-1]`, target `-2`: the pair is the last two values. The first compare is `-2 + -1 = -3`, which is too small, so only `left` can be discarded. Moving `right` as well drops index 2, which is in the pair, and leaves `left = right = 1`.

**Fork 4.** Swapped directions move the pointer that cannot fix the sum. With `-3 < -2`, shrinking `right` makes the sum smaller again: `-2 + -1 = -3` twice, then the loop ends.

**Fork 5.** The row and column argument needs order. `[1,3,2]`, target 4: `1 + 2 = 3` is too small, so `left` moves past `1`, but `1 + 3` was the answer.

**Fork 6.** Pruning on `nums[left] > target` assumes values are non-negative. With negatives, a large positive can be cancelled by a negative later. `[-2,-1]` has `nums[left] = -2 > -3` and the loop never starts.

**Fork 7.** The argument never uses the sign of a value, so negatives and duplicates need no change. This differs from sliding window, where a negative removes the monotone sum (see `sliding-window-decision-audit.md`, LC 209 fork 6).

---

## 2. Valid Palindrome (LC 125)

**Problem ([LC 125 Valid Palindrome](https://leetcode.com/problems/valid-palindrome/)):** after lowercasing and removing non-alphanumeric characters, is `s` a palindrome?

```text
Input:  s = "A man, a plan, a canal: Panama"
Output: true
```

```go
func isPalindrome(s string) bool {
	left, right := 0, len(s)-1
	for left < right {
		for left < right && !isAlnum(s[left]) {
			left++
		}
		for left < right && !isAlnum(s[right]) {
			right--
		}
		if toLower(s[left]) != toLower(s[right]) {
			return false
		}
		left++
		right--
	}
	return true
}
```

Argument: after the two skip loops, `s[left]` and `s[right]` are the first and last characters that count, and a palindrome needs them equal.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Skip loops | no `left < right` guard | `",,"` | true | panic |
| 2 | Skip loops | `if` instead of `for` | `", "` | true | false |
| 3 | Compare | no case folding | `"aA"` | true | false |
| 4 | Character class | letters only | `"a0"` | false | true |

**Fork 1.** On `",,"`, `left` skips both commas and runs past the end of the string, so `s[left]` is an out-of-range read. The guard also keeps `left <= right` after skipping, which makes the comparison below it legal.

**Fork 2.** A single `if` skips one junk character per side. `", "`: `left` moves to index 1, `right` moves to index 0, the pointers have crossed, and the code compares two junk characters that are not equal.

**Fork 3.** `'a' != 'A'` as bytes.

**Fork 4.** Digits are alphanumeric. `"a0"` is not a palindrome, but if digits are skipped, only `a` remains and a single character is a palindrome.

---

## 3. Trapping Rain Water (LC 42)

**Problem ([LC 42 Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/)):** given non-negative heights, return the water trapped.

```text
Input:  height = [0,1,0,2,1,0,1,3,2,1,2,1]
Output: 6
```

```go
func trap(h []int) int {
	left, right := 0, len(h)-1
	leftMax, rightMax, total := 0, 0, 0
	for left < right {
		if h[left] < h[right] {
			if h[left] >= leftMax {
				leftMax = h[left]
			} else {
				total += leftMax - h[left]
			}
			left++
		} else {
			if h[right] >= rightMax {
				rightMax = h[right]
			} else {
				total += rightMax - h[right]
			}
			right--
		}
	}
	return total
}
```

Argument: if `h[left] < h[right]`, then `rightMax >= h[right] > h[left]`, so the level above `left` is `leftMax`, whatever lies between. The side with the lower wall is the side whose level is known.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Which side | process the taller side | `[0,0,1]` | 0 | 1 |
| 2 | Tie | `<=` instead of `<` | none up to `n = 7` | safe | safe |
| 3 | Compare | `leftMax < rightMax` instead of heights | none up to `n = 7` | safe | safe |
| 4 | Update order | `max` first, then add `max - h` | none up to `n = 7` | safe | safe |
| 5 | Loop bound | `left <= right` | none up to `n = 7` | safe | safe |
| 6 | Domain | negative heights, maxes start at 0 | `[-2,-2]` | 0 | 2 |
| 7 | Domain | negative heights, maxes start at the end walls | none up to `n = 5` | safe | safe |

**Fork 1.** Finalising the taller side uses that side's own max as the level, but the shorter side may have nothing tall behind it. `[0,0,1]`: `h[0] = 0` is not greater than `h[2] = 1`, so the code processes `right`. It sets `rightMax = 1`, and at index 1 adds `1 - 0 = 1`. There is no left wall, so no water. This is the same trap as in `container-with-most-water-decision-audit.md`: the pointer to move is the one with the known bound, which is the lower one.

**Fork 2.** On a tie both walls are equal, so either side's bound is known. Both choices pass.

**Fork 3.** The running maxes also tell which side is limiting, and moving the side with the smaller max passes. The note uses heights because `h[left] < h[right]` needs no extra state.

**Fork 4.** `leftMax = max(leftMax, h[left]); total += leftMax - h[left]` adds 0 for a new maximum and the same value otherwise. It is the `if/else` without the branch.

**Fork 5.** At `left == right` the extra pass visits the meeting column and adds 0 on every tested input. `left < right` skips that pass.

**Fork 6.** The statement says heights are non-negative, which is what makes `0` a valid start for the maxes. With `[-2,-2]`, `rightMax = 0` is above the real wall and the code adds `2`. Starting each max at its end wall fixes it (fork 7).

---

## 4. 3Sum (LC 15)

**Problem ([LC 15 3Sum](https://leetcode.com/problems/3sum/)):** return all unique triplets that sum to 0.

```text
Input:  nums = [-1,0,1,2,-1,-4]
Output: [[-1,-1,2],[-1,0,1]]
```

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

Argument: for a fixed smallest element, Two Sum II on the suffix finds every pair. Each value is used as the first element of a triplet at most once, and as the second and third element at most once per fixed first.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Outer duplicate | no skip | `[-2,-2,0,2]` | one triplet | two |
| 2 | Outer duplicate | skip when equal to the next | `[-1,-1,2]` | `[[-1,-1,2]]` | none |
| 3 | Inner duplicate | no skip after a match | `[-2,0,0,2,2]` | one triplet | two |
| 4 | After a match | skip duplicates, then `left++` only | none up to `n = 6` | safe | safe |
| 5 | Early exit | break at `nums[i] >= 0` | `[0,0,0]` | `[[0,0,0]]` | none |
| 6 | Early exit | none | none up to `n = 6` | safe | safe |
| 7 | Sort | missing | `[1,-2,1]` | `[[-2,1,1]]` | none |
| 8 | Outer bound | `i < n-3` | `[-2,0,2]` | `[[-2,0,2]]` | none |
| 9 | Outer bound | `i < n` | none up to `n = 6` | safe | safe |
| 10 | Inner start | `left = 0` | `[-1,2]` | none | `[[-1,-1,2]]` |
| 11 | Target `t` | break at `nums[i] > t`, target `-3` | `[-2,-2,1]` | `[[-2,-2,1]]` | none |
| 12 | Target `t` | break at `nums[i] > 0`, target `5` | `[1,1,3]` | `[[1,1,3]]` | none |
| 13 | Target `t` | break at `3*nums[i] > t` | none, targets `-3,-1,0,2,5` | safe | safe |

**Fork 1 and 3.** Duplicates in the output come from the same value being the first element twice (fork 1) or the same value being the second or third element twice (fork 3). `[-2,-2,0,2]` with no outer skip gives `[-2,0,2]` at `i = 0` and again at `i = 1`.

**Fork 2.** Compare with the previous element, not the next. A group of equal values is processed at its first index, where the suffix still contains the rest of the group. Skipping the first one loses the triplets that use two copies: for `[-1,-1,2]`, `i = 0` is skipped because `nums[1]` equals it, and at `i = 1` the suffix is `[2]`.

**Fork 4.** After a match, `left++` alone leaves `right` where it was. The next sum is then `> 0`, so `right--` runs on the next iteration. It costs one extra step and is correct.

**Fork 5.** `[0,0,0]` has `nums[0] = 0` and sums to 0. The break is valid only when `nums[i] > 0`, because three values `>= nums[i] > 0` cannot sum to 0.

**Fork 6.** The break only prunes. Without it the answer is unchanged.

**Fork 7.** The converging step and the `nums[i] > 0` break both need order. `[1,-2,1]` breaks at `nums[0] = 1` and returns nothing, though `-2 + 1 + 1 = 0`.

**Fork 8 and 9.** The last valid first element is index `n-3`, so `i < n-2` is tight. `i < n-3` stops one early. `i < n` is safe because `left < right` is false for the last two indexes.

**Fork 10.** `left = 0` re-uses the fixed element and earlier elements, so `[-1,2]` forms `-1, -1, 2` from a single `-1`.

**Fork 11 to 13.** The code's `nums[i] > 0` is specific to target 0. For target `t`, all three values are at least `nums[i]`, so the sum is at least `3*nums[i]`, and the safe break is `3*nums[i] > t`. `nums[i] > t` fails when values are negative (fork 11), and `nums[i] > 0` fails when `t` is positive (fork 12).

> [!WARNING]
> Forks 2, 5 and 8 each return an empty or short answer on the three-element input. The LeetCode sample has six elements and hides them. Test `[0,0,0]`, `[-1,-1,2]` and a bare `[-2,0,2]`.

---

## 5. Remove Duplicates (LC 26) and Allow Two (LC 80)

**Problem ([LC 26 Remove Duplicates from Sorted Array](https://leetcode.com/problems/remove-duplicates-from-sorted-array/)):** remove duplicates from a sorted array in place and return the new length.

```text
Input:  nums = [1,1,2]
Output: 2, nums = [1,2,_]
```

```go
func removeDuplicates(nums []int) int {
	if len(nums) == 0 {
		return 0
	}
	write := 1
	for read := 1; read < len(nums); read++ {
		if nums[read] != nums[read-1] {
			nums[write] = nums[read]
			write++
		}
	}
	return write
}
```

Argument: `nums[:write]` holds the distinct values seen so far. A value is new exactly when it differs from its predecessor, because the array is sorted.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Start | `write := 1` without the empty check | `[]` | 0 | 1 |
| 2 | Start | `read := 0`, compare with `nums[read-1]` | `[1]` | 1 | panic |
| 3 | Compare with | `nums[write]` | `[1,2]` | 2 | 1 |
| 4 | Compare with | `nums[write-1]` | none up to `n = 7` | safe | safe |
| 5 | Input | unsorted | `[1,2,1]` | 2 distinct | 3 |

**Fork 1.** The loop does not run for an empty array, and the function returns the initial `write = 1`.

**Fork 3.** `nums[write]` is the next free slot, not the last kept value. `[1,2]` at `read = 1` compares `2` with `nums[1]`, which is `2` itself, and skips it.

**Fork 4.** `nums[write-1]` is the last kept value. `nums[read-1]` is equally safe here, for the reason given under LC 80 fork 6.

**Fork 5.** Equal values must be adjacent for "differs from predecessor" to mean "new". `[1,2,1]` counts three.

**Problem ([LC 80 Remove Duplicates II](https://leetcode.com/problems/remove-duplicates-from-sorted-array-ii/)):** keep at most two copies of each value.

```text
Input:  nums = [1,1,1,2,2,3]
Output: 5, nums = [1,1,2,2,3,_]
```

**What we tweak:** the LC 26 test compared `nums[read]` with its predecessor; here the test looks two back in the kept prefix, so a value is kept if it differs from the second-to-last kept value.

```diff
- if nums[read] != nums[read-1] {
+ if write < 2 || nums[read] != nums[write-2] {
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 6 | Compare with | `nums[read-2]` | `[1,1,1,2,2]` | `[1,1,2,2]` | `[1,1,2]` |
| 7 | Compare with | `nums[write-1]` | `[1,2,2]` | `[1,2,2]` | `[1,2]` |
| 8 | Test | `nums[read] > nums[write-2]` | none up to `n = 7` | safe | safe |

**Fork 6.** `nums[read-2]` can be a slot that `write` has already overwritten. On `[1,1,1,2,2]`: `read = 2` is skipped (`1 == nums[0]`), `read = 3` writes `2` into index 2 (`nums[2]` was `1`). At `read = 4` the code compares `2` with `nums[2]`, now `2`, and drops the second `2`. The kept prefix is the only place to look.

This is why LC 26's `nums[read-1]` is safe: a slot `read-1` is overwritten only when `write - 1 == read - 1`, and then the value written is the value already there.

**Fork 7.** Comparing with `nums[write-1]` allows one copy. The k-copies rule compares with `nums[write-k]`.

---

## 6. Move Zeroes (LC 283)

**Problem ([LC 283 Move Zeroes](https://leetcode.com/problems/move-zeroes/)):** move all zeroes to the end in place, keeping the order of the non-zero values.

```text
Input:  nums = [0,1,0,3,12]
Output: [1,3,12,0,0]
```

```go
func moveZeroes(nums []int) {
	write := 0
	for read := range nums {
		if nums[read] != 0 {
			nums[write], nums[read] = nums[read], nums[write]
			write++
		}
	}
}
```

Argument: `nums[:write]` is the non-zero prefix in original order. `nums[write:read]` is all zeroes. A swap moves the zero at `write` to `read`, which keeps that gap all zeroes.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Move | assign, no zero fill | `[0,1]` | `[1,0]` | `[1,1]` |
| 2 | Move | assign, then fill zeros | none up to `n = 6` | safe | safe |
| 3 | Condition | swap when `nums[read] == 0` | `[0,1]` | `[1,0]` | `[0,1]` |
| 4 | Order | swap each zero with the last element | `[0,1,2]` | `[1,2,0]` | `[2,1,0]` |
| 5 | Self-swap | skip when `write == read` | none up to `n = 6` | safe | safe |

**Fork 1.** LC 26 may assign because the suffix is unspecified. Here the zeroes are part of the answer, so an assignment that does not write them back leaves stale values.

**Fork 4.** The statement requires the non-zero order. Swapping a zero with the last element moves `2` ahead of `1`.

---

## 7. Sort Colors (LC 75)

**Problem ([LC 75 Sort Colors](https://leetcode.com/problems/sort-colors/)):** sort an array of 0s, 1s and 2s in place.

```text
Input:  nums = [2,0,2,1,1,0]
Output: [0,0,1,1,2,2]
```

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

Argument: `nums[:low]` are 0s, `nums[low:mid]` are 1s, `nums[mid:high+1]` is unknown, `nums[high+1:]` are 2s. Each step classifies one element of the unknown zone.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Case 2 | `mid++` after the swap | `[1,2,0]` | `[0,1,2]` | `[1,0,2]` |
| 2 | Case 0 | `mid` stays after the swap | `[0]` | `[0]` | panic |
| 3 | Loop | `mid < high` | `[1,0]` | `[0,1]` | `[1,0]` |
| 4 | Loop | `mid < len(nums)` | `[2]` | `[2]` | panic |
| 5 | Loop | `for i` with `i++` every time | `[1,2,0]` | `[0,1,2]` | `[1,0,2]` |
| 6 | Alternative | two Move-Zeroes passes (0s, then 1s) | none up to `n = 7` | safe | safe |

**Fork 1 and 5.** The swap in case 2 brings `nums[high]` to `mid`, and that value comes from the unknown zone. It is not yet classified. `[1,2,0]`: `mid = 1` swaps the `2` with the `0`, giving `[1,0,2]`. If `mid` advances, the `0` is never looked at.

In case 0 the swap brings `nums[low]` to `mid`, and `nums[low:mid]` holds only 1s, so the arriving value is a known 1 (or the same element when `low == mid`).

**Fork 2.** If `mid` stays after a 0-swap, `low` moves ahead of `mid`, then the next swap with `nums[low]` reads outside the zone, and for `[0]` runs off the end.

**Fork 3.** When `mid == high` one unknown element is left. `<` stops before classifying it. `[1,0]`: `mid` moves past the `1`, the loop stops at `mid == high == 1`, and the `0` stays in place.

**Fork 4.** The unknown zone is empty when `mid > high`, not when `mid == len`. After `high` shrinks, `mid < len` keeps running on the 2 region. For `[2]`, `high` becomes `-1` and the next swap reads `nums[-1]`.

---

## 8. Merge Sorted Array (LC 88)

**Problem ([LC 88 Merge Sorted Array](https://leetcode.com/problems/merge-sorted-array/)):** `nums1` has `m` values followed by `n` zeros. Merge `nums2` into `nums1` in sorted order.

```text
Input:  nums1 = [1,2,3,0,0,0], m = 3, nums2 = [2,5,6], n = 3
Output: [1,2,2,3,5,6]
```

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

Argument: `nums1[w+1:]` holds the largest values, sorted. `w >= i + j + 1` always holds, so a write at `w` never lands on an unread `nums1` value.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Direction | fill from the front | `nums1=[1]`, `nums2=[0]` | `[0,1]` | `[0,0]` |
| 2 | Leftover | no drain of `nums2` | `nums1=[]`, `nums2=[1]` | `[1]` | `[0]` |
| 3 | Leftover | drain `nums1` too | none up to `m, n = 3` | safe | safe |
| 4 | Tie | `>=` instead of `>` | none up to `m, n = 3` | safe | safe |
| 5 | Loop | continue while either pointer is valid, no per-pointer check | `nums1=[]`, `nums2=[0]` | `[0]` | panic |
| 6 | Start | `i := len(nums1)-1` | `nums1=[2,0]`, `m=1`, `nums2=[1]` | `[1,2]` | `[2,1]` |
| 7 | Start | `w := m+n` | any with `n >= 1` | in range | panic |

**Fork 1.** Writing at index 0 destroys `nums1[0]` before it is read. `nums1 = [1, _]` (`m = 1`, one padding slot), `nums2 = [0]`: the first write puts `0` over the `1`, then the drain of `nums1` copies the overwritten `0`.

**Fork 2.** When `nums1` runs out first, the remaining `nums2` values have to be copied. When `nums2` runs out first, the rest of `nums1` is already in place: `w == i`, so draining it only copies each value onto itself (fork 3).

**Fork 6.** `len(nums1)-1` points into the zero padding, which is read as data. `[2,0]` with `m = 1`: `i = 1` reads the padding `0`, which is less than `1`, so `1` goes to the end and `2` is never moved.

---

## 9. Is Subsequence (LC 392)

**Problem ([LC 392 Is Subsequence](https://leetcode.com/problems/is-subsequence/)):** is `s` a subsequence of `t`?

```text
Input:  s = "abc", t = "ahbgdc"
Output: true
```

```go
func isSubsequence(s, t string) bool {
	i := 0
	for j := 0; j < len(t) && i < len(s); j++ {
		if s[i] == t[j] {
			i++
		}
	}
	return i == len(s)
}
```

Argument: matching the earliest occurrence of `s[i]` leaves the longest suffix of `t` for the rest. Any later match could be swapped for the earliest one without losing room.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop | no `i < len(s)` | `s=""`, `t="a"` | true | panic |
| 2 | Match | `strings.Contains` | `s="aa"`, `t="aba"` | true | false |
| 3 | Mismatch | reset `i = 0` | `s="aa"`, `t="aba"` | true | false |
| 4 | Result | `i > 0` | `s=""`, `t=""` | true | false |
| 5 | Order | compare letter counts | `s="ab"`, `t="ba"` | false | true |
| 6 | Direction | scan both from the back | none up to `len(s) = 3`, `len(t) = 4` | safe | safe |

**Fork 1.** When `i == len(s)`, `s[i]` is out of range on the next iteration. The check also ends the scan early.

**Fork 3.** A subsequence skips characters freely. Resetting on a mismatch is the substring reflex, and `"aba"` loses its first `a`.

**Fork 6.** Latest-match-from-the-back is the mirror image of earliest-match-from-the-front. Both are correct.

---

## 10. Floyd's Cycle Detection (LC 141, LC 142)

**Problem ([LC 141 Linked List Cycle](https://leetcode.com/problems/linked-list-cycle/)):** does the list have a cycle?

```text
Input:  head = [3,2,0,-4], pos = 1
Output: true
```

```go
func hasCycle(head *ListNode) bool {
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

Argument: with a cycle, both pointers enter it, and the gap between them changes by 1 per step, so it hits 0 within one cycle length.

Inputs are every shape with a tail of 0 to 7 nodes and a cycle of 0 to 7 nodes.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop | only `fast != nil` | one node, no cycle | false | panic |
| 2 | Compare | before moving | two nodes, no cycle | false | true |
| 3 | Compare | node values, not nodes | `0,1,0,1,0`, no cycle | false | true |
| 4 | Speeds | fast moves 3, slow moves 1 | none | safe | safe |
| 5 | Speeds | fast moves 4, slow moves 2 | none | safe | safe |

**Fork 1.** On a one-node list `fast.Next` is nil, and `fast.Next.Next` dereferences nil.

**Fork 2.** Both start at `head`, so they are equal before the first move.

**Fork 3.** Two nodes can hold the same value. Compare node addresses.

**Fork 4 and 5.** Any two different speeds detect a cycle. The speed `2` is needed for the next problem, not for this one.

**Problem ([LC 142 Linked List Cycle II](https://leetcode.com/problems/linked-list-cycle-ii/)):** return the node where the cycle starts, or `nil`.

```text
Input:  head = [3,2,0,-4], pos = 1
Output: the node with value 2
```

**What we tweak:** `hasCycle` returned at the first meeting; here the loop breaks, and `slow` restarts from `head` while both pointers move one step at a time.

```diff
- if slow == fast { return true }
+ if slow == fast { break }
+ ...
+ slow = head
+ for slow != fast { slow = slow.Next; fast = fast.Next }
+ return slow
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 6 | After the loop | no acyclic check | one node, no cycle | `nil` | the head |
| 7 | Second phase | `fast` still moves 2 | tail 1, cycle 2 | node 1 | node 2 |
| 8 | Fast speed | 3 steps, same reset | tail 1, cycle 2 | node 1 | node 2 |

**Fork 6.** Breaking out of the loop and leaving it by `fast == nil` look the same afterward unless the code checks. On a one-node list the loop never runs, `slow == fast == head`, and the reset loop returns the head.

**Fork 7.** The reset works because the meeting point satisfies `L = nC - k`, where `L` is the tail length, `C` the cycle length and `k` the distance from the entry to the meeting point. After the reset, `slow` needs `L` steps to reach the entry, and a pointer at the meeting point reaches the entry in `nC - k = L` steps only if it also moves one step at a time. At speed 2 it covers `2L` steps instead. Tail 1, cycle 2: the meeting point is node 2, and `fast` moving two steps from there lands on node 2 again while `slow` is on node 1.

**Fork 8.** The relation `L = nC - k` comes from `fast` covering exactly twice the distance of `slow`. At speed 3, `fast` covers three times: `3(L + k) - (L + k) = nC` gives `L + k = nC / 2`. A pointer that walks `L` steps from the meeting point ends `k + L = nC / 2` past the entry, which is the entry only when `n` is even. Tail 1, cycle 2 has `n` odd and returns node 2.

---

## 11. Middle of the List (LC 876) and Remove Nth from End (LC 19)

**Problem ([LC 876 Middle of the Linked List](https://leetcode.com/problems/middle-of-the-linked-list/)):** return the middle node, and the second one when there are two.

```text
Input:  head = [1,2,3,4,5]
Output: [3,4,5]
```

```go
func middleNode(head *ListNode) *ListNode {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
	}
	return slow
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop | `fast.Next != nil && fast.Next.Next != nil` | `[1,2]` | node 2 | node 1 |
| 2 | Loop | only `fast != nil` | `[1]` | node 1 | panic |

**Fork 1.** The condition stops one step earlier and returns the first middle. LC 876 asks for the second. Use the first middle when the list will be cut in two (merge sort, palindrome check).

**Problem ([LC 19 Remove Nth Node From End of List](https://leetcode.com/problems/remove-nth-node-from-end-of-list/)):** remove the `n`-th node from the end.

```text
Input:  head = [1,2,3,4,5], n = 2
Output: [1,2,3,5]
```

```go
func removeNthFromEnd(head *ListNode, n int) *ListNode {
	dummy := &ListNode{Next: head}
	fast, slow := dummy, dummy
	for i := 0; i < n; i++ {
		fast = fast.Next
	}
	for fast.Next != nil {
		fast = fast.Next
		slow = slow.Next
	}
	slow.Next = slow.Next.Next
	return dummy.Next
}
```

Argument: after `n` steps, `fast` is `n` nodes ahead of `slow`. When `fast` is on the last node, `slow` is on the node before the one to remove.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 3 | Start | no dummy node | `[1]`, `n = 1` | `[]` | panic |
| 4 | Gap | `n+1` steps, stop at `fast.Next == nil` | `[1,2]`, `n = 1` | `[1]` | `[2]` |
| 5 | Gap | `n+1` steps, stop at `fast == nil` | none | safe | safe |
| 6 | Gap | `n-1` steps | `[1]`, `n = 1` | `[]` | panic |
| 7 | Return | the original `head` | `[1]`, `n = 1` | `[]` | `[1]` |

**Fork 3.** Removing the head has no predecessor. The dummy node gives it one.

**Fork 4 and 5.** The gap and the stop condition move together. A gap of `n` stops when `fast.Next == nil`, and a gap of `n+1` stops when `fast == nil`. Mixing the two removes the node before the target.

**Fork 7.** If the head is removed, `head` still points at it. Return `dummy.Next`.

---

## 12. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| The row and column argument needs sorted input. It does not need positive values. Pruning conditions such as `nums[i] > t` do need them. | LC 167 f5 to f7, LC 15 f7, f11 to f13 |
| Move the pointer whose bound is known, which is the lower side. Moving the taller side uses a bound that is not there yet. | LC 167 f4, LC 42 f1, container audit |
| `left < right` versus `<=` depends on whether the meeting element is a valid answer by itself. A pair cannot reuse an element, a column with zero water is harmless, and an unclassified element needs a visit (`mid <= high`). | LC 167 f1 to f2, LC 42 f5, LC 75 f3 |
| A skip that must reach a valid state is a `for`, with the same bound as the outer loop. | LC 125 f1 to f2 |
| Deduplicate by ownership: compare with the previous element so the first copy of a group does the work. | LC 15 f1 to f3 |
| In read/write code, compare with the kept prefix (`write-1`, `write-k`). `read-k` for `k >= 2` can be an overwritten slot. | LC 26 f3, LC 80 f6 to f7 |
| Assign when the suffix is unspecified, swap or fill when the suffix is part of the answer. | LC 283 f1 |
| A swap that brings in a value from the unknown zone leaves the pointer in place. A swap that brings in a known value moves it. | LC 75 f1, f2 |
| When writes can overtake unread input, fill from the end. | LC 88 f1 |
| A gap and its stop condition are one choice. Change both or neither. | LC 19 f4 to f6 |
| Cycle detection works with any two speeds. The entry-point reset needs exactly 2:1. | LC 141 f4 to f5, LC 142 f7 to f8 |

> [!TIP]
> After writing any two-pointer loop, run three inputs: the empty or one-element input, a two-element input where the answer is the whole array, and an input where every element is equal. These hit most boundary forks above.

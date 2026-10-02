# Two Pointers In Go

## 1. Converging Pointers: The Sorted-Array Trick

Start with the basic case: the array is sorted, and we want a **pair** that satisfies some property.

Place pointers at the two ends:

```text
left = 0
right = n - 1
```

`nums[left]` is the smallest candidate still in play, and `nums[right]` is the largest. One comparison rules out either a whole row or a whole column of the `n x n` grid of pairs.

### [Two Sum II - Input Array Is Sorted](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/)

Problem:

```text
Given a 1-indexed sorted array, return indexes (1-indexed) of two numbers that add up to target.
```

```text
Input:  numbers = [1,3,4,6,8,11], target = 10
Output: [3,4]   (4 + 6 = 10, 1-indexed)
```

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // smallest candidate is too small to ever reach target with anything smaller than nums[right]
		case sum > target:
			right-- // largest candidate is too big; pairing it with anything bigger than nums[left] is also too big
		}
	}
	return [2]int{-1, -1}
}
```

![Every pair of a sorted array as a grid: each comparison rules out a whole row or column, so five comparisons cover fifteen pairs](assets/two-pointers/converging-twosum.svg)

Invariant:

```text
The optimal pair, if it exists, has both endpoints inside [left, right].
```

Why this is `O(n)` and not `O(n^2)`:

- If `sum < target`, every pair `(left, k)` with `k <= right` is also `< target`. The whole row is ruled out, so `left` advances.
- If `sum > target`, every pair `(k, right)` with `k >= left` is also `> target`. The whole column is ruled out, so `right` retreats.
- Each step eliminates `O(n)` candidate pairs while advancing only one index.

Interview details:

- This only works because the array is **sorted**. Without that, you would need a hash set.
- For "all pairs that sum to target", you need to skip duplicates after a match (see 3Sum).
- For `closest pair` problems, track `bestDiff` instead of returning on the first match.

### [Valid Palindrome](https://leetcode.com/problems/valid-palindrome/) (Converging With A Skip)

Same converging skeleton. The comparison rule changes: instead of "advance whichever side proves too small", we advance **both** when they match, and skip whichever side is a non-letter.

Problem:

```text
Return true if s is a palindrome considering only alphanumeric characters and ignoring case.
```

```text
Input:  s = "race a car"
Output: false   (e ≠ a once the space is skipped)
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

![Valid Palindrome on "race a car": compare the ends, skip spaces, stop at the first mismatch](assets/two-pointers/valid-palindrome.svg)

Code diff from `twoSumSorted`:

```diff
- if sum < target { left++ }
- if sum > target { right-- }
+ skip junk on the left
+ skip junk on the right
+ if mismatch { return false }
+ both pointers advance on match
```

What changed: both pointers now move together. A palindrome check needs **both ends** in every successful comparison, so both move inward on a match.

---

## 2. Advance The Shorter Wall (Height-Bounded Problems)

Same converging skeleton as §1, but there is no target to compare against. The comparison has to decide which pointer moves, and if you pick wrong, the answer is wrong with no error.

### [Container With Most Water](https://leetcode.com/problems/container-with-most-water/)

Problem: 

```text
Given heights[i], find two indexes i < j maximizing min(heights[i], heights[j]) * (j - i).
Each pair of lines defines a rectangle whose height is the shorter line and whose width is
the distance between them. Return the largest such rectangle.
```

```text
Input:  height = [1,8,6,2,5,4,8,3,7]
Output: 49   (walls 8 and 7 at indexes 1 and 8: 7 × 7)
```

The area is `min(heights[l], heights[r]) * (r - l)`. Start with `l = 0`, `r = n - 1`: the width is now as big as it will ever be. Every step from here shrinks the width, so the only way to beat the current best is to raise the `min`.

If `heights[l] < heights[r]`, the left wall limits the area. Move `l++`. Moving `r--` would shrink the width and *still* leave the area capped by the same short left wall, so every pair it would reach is worse. The same argument applies in reverse when the right wall is shorter.

It's the same converging move as `twoSumSorted`, except the shorter wall decides which pointer moves, instead of a target.

```go
func maxArea(heights []int) int {
	left, right := 0, len(heights)-1
	best := 0
	for left < right {
		h := heights[left]
		if heights[right] < h {
			h = heights[right]
		}
		if area := h * (right - left); area > best {
			best = area
		}
		if heights[left] < heights[right] {
			left++
		} else {
			right--
		}
	}
	return best
}
```

![Container With Most Water: the shorter wall caps every pair it is in, so it is the one that moves; the best area 49 appears at step 2](assets/two-pointers/container-water.svg)

Written out as an exchange argument:

```text
For every pair (i, j) where heights[i] is the shorter wall, any (i, j') with j' < j has width < (j - i)
and binding height <= heights[i]. So (i, j) dominates the whole row i for j' < j, and i can be discarded.
```

### [Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/)

Problem:

```text
Given non-negative heights, compute total water trapped after rain.
```

```text
Input:  height = [0,1,0,2,1,0,1,3,2,1,2,1]
Output: 6
```

Stand on any single slab of the floor. Look left and note the tallest bar you can see; that is `leftMax`. Look right and note the tallest bar; that is `rightMax`. The water column above your slab rises to `min(leftMax, rightMax)`, minus your own height. Do this for every slab and sum.

The straight-line way is two sweeps: build `leftMax[]` left-to-right, then `rightMax[]` right-to-left. `O(n)` time, `O(n)` space.

The two-pointer version does it in one pass. Whichever side currently has the shorter wall, that side's water level is already known.

- Say `heights[left] < heights[right]`. Then `rightMax >= heights[right] > heights[left]`, so `min(leftMax, rightMax)` is `leftMax`, whatever heights we haven't seen yet on the right.
- That means the column at `left` can be finalized now: water above it is `leftMax - heights[left]`. Advance `left`.
- Symmetric on the right.

The comparison gives you the missing bound, which is how space drops from `O(n)` to `O(1)`.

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

![Trapping Rain Water: water above a column is set by the lower of leftMax and rightMax, so the pointer on the shorter side finalizes its column each step](assets/two-pointers/trapping-rain-water.svg)

Each iteration finalizes one column, and each column is finalized once, so the total work is `O(n)`.

#### Contrast: how the monotonic stack solves the same problem

The [monotonic-stack](monotonic-stack-queue-recreated.md) fills water as **horizontal slabs** bounded by the *nearest* taller wall on each side, not the running max. Same input, `heights = [3, 0, 2, 0, 4]` (answer 7):

![Same heights, same total of 7: two pointers add three vertical columns, the monotonic stack adds three horizontal slabs](assets/two-pointers/trap-vs-stack.svg)

Both find the same three units above column 1. Two pointers adds them as one vertical column in a single visit; the stack adds two horizontal slabs as nearer taller walls arrive on the right.

| | two pointers | monotonic stack |
| --- | --- | --- |
| walls used | farthest running max on each side (`leftMax`, `rightMax`) | nearest taller wall on each side |
| shape it adds | vertical column at one index | horizontal slab across a range |
| when a column is finalized | at its single visit | after all slabs above it have closed |

---

## 3. Fix One, Converge The Other Two

**kSum** problems reuse converging pointers: an outer loop fixes some elements, and converging pointers find the rest.

### [3Sum](https://leetcode.com/problems/3sum/)

Problem:

```text
Return all unique triplets (a, b, c) from nums such that a + b + c = 0.
```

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
					left++ // skip duplicate left
				}
				for left < right && nums[right] == nums[right-1] {
					right-- // skip duplicate right
				}
				left++
				right--
			}
		}
	}
	return out
}
```

![3Sum on the sorted input: each fixed number runs Two Sum II on the window to its right, and a repeated fixed number is skipped](assets/two-pointers/three-sum.svg)

What is reused from §1:

- Sorting unlocks the converging-pointer comparison.
- `twoSumSorted` becomes the inner kernel; the outer loop picks the first element.

What is new:

- **Duplicate ownership**: when a triplet is recorded, both inner pointers must skip equal neighbors before advancing. Without this, you over-report. The outer loop does the same with `nums[i] == nums[i-1]`.
- **Early termination**: once `nums[i] > 0` the inner sum cannot be `0` since left and right are larger; break the outer loop.

Code diff from `twoSumSorted` for the inner kernel:

```diff
- sum == target -> return
+ sum == 0    -> append triplet, skip duplicates on both sides, advance both pointers
- sum < target -> left++
+ sum < 0    -> left++
- sum > target -> right--
+ sum > 0    -> right--
```

Variants:

- **[3Sum Closest](https://leetcode.com/problems/3sum-closest/)**: track `bestDiff = |sum - target|` instead of equality, never return early.
- **[3Sum Smaller](https://leetcode.com/problems/3sum-smaller/) (count)**: for each fixed `i` and `left`, all `right' in (left, right]` with `nums[i]+nums[left]+nums[right'] < target` are valid. Count is `right - left` per advance of `left`. This adds a counting step on top of the same loop.
- **[4Sum](https://leetcode.com/problems/4sum/)**: two outer loops, then converge. `O(n^3)` overall.

---

## 4. Same-Direction Pointers: Read And Write

Drop the "sorted input" assumption. Now both pointers move forward, and they represent **different roles**:

```text
read  = where we are scanning
write = where the next kept element will be placed
```

This lets you rewrite an array **in place**.

### [Remove Duplicates from Sorted Array](https://leetcode.com/problems/remove-duplicates-from-sorted-array/)

Problem:

```text
Given a sorted array, remove duplicates in-place. Return the new length.
```

```text
Input:  nums = [0,0,1,1,1,2,2,3,3,4]
Output: 5, nums = [0,1,2,3,4,_,_,_,_,_]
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

![Remove Duplicates: read scans every element and write marks the end of the kept prefix, which grows to 0 1 2 3 4](assets/two-pointers/fast-slow-write.svg)

Invariant:

```text
nums[0:write] is the deduplicated prefix.
nums[read:] is the unprocessed suffix.
The gap [write:read] is garbage we are allowed to overwrite.
```

Why this is `O(n)`:

- `read` advances every iteration. `write` advances only on keep.
- `write <= read` always, so writes never clobber unread input.

### [Move Zeroes](https://leetcode.com/problems/move-zeroes/)

Same skeleton. State: anything non-zero is kept, zeroes are deferred.

Problem:

```text
Move all zeroes to the end while preserving order of non-zero elements, in place.
```

```text
Input:  nums = [0,1,0,3,12]
Output: [1,3,12,0,0]
```

```go
func moveZeroes(nums []int) {
	write := 0
	for read := 0; read < len(nums); read++ {
		if nums[read] != 0 {
			nums[write], nums[read] = nums[read], nums[write]
			write++
		}
	}
}
```

![Move Zeroes: each nonzero swaps into write and the zero lands at read, so zeros pile up between the pointers and end at the back](assets/two-pointers/move-zeroes.svg)

Code diff from `removeDuplicates`:

```diff
- if nums[read] != nums[read-1] {
-     nums[write] = nums[read]
-     write++
- }
+ if nums[read] != 0 {
+     swap(nums[write], nums[read])
+     write++
+ }
```

Note the **swap**, not the assignment. The original `removeDuplicates` does not care what is in the garbage region; `moveZeroes` does, because trailing zeroes are part of the answer. Swapping preserves them.

Interview details:

- Think of it as a stable in-place filter. When the question says "in place, preserve order, remove/move some elements", use read/write pointers.
- For removing **all** occurrences of a value (LeetCode ["Remove Element"](https://leetcode.com/problems/remove-element/)), the swap is unnecessary; plain assignment suffices because the question does not constrain the suffix.

---

## 5. Three-Way Partition: Dutch National Flag

Sometimes you need **three regions**, not two. Add a third pointer.

### [Sort Colors](https://leetcode.com/problems/sort-colors/)

Problem:

```text
Sort an array of 0s, 1s, and 2s in place in one pass.
```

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

![Sort Colors: four zones, and mid classifies the unknown zone; a 2 swaps with high and mid stays because the arriving value is unclassified](assets/two-pointers/dutch-flag.svg)

Invariant (this is what makes the loop correct):

```text
nums[0:low]      = all 0s         (finalized)
nums[low:mid]    = all 1s         (finalized)
nums[mid:high+1] = unknown        (active region)
nums[high+1:]    = all 2s         (finalized)
```

Why `mid` advances on case 0 but not on case 2:

- Case 0: the swap brings a value from `nums[low]`, which was in the 1-region, so we already know it is a 1. Safe to step `mid`.
- Case 2: the swap brings a value from `nums[high]`, which was in the **unknown** region. We have not classified it yet. Stay at `mid` and re-examine.

Getting this difference wrong is the most common mistake in this problem.

Variants:

- **Partition around a pivot** (quicksort step): same idea with `< pivot`, `== pivot`, `> pivot`.
- **[Wiggle Sort](https://leetcode.com/problems/wiggle-sort/) I** (sort then interleave): a different problem shape; do not force this pattern.

---

## 6. Pointers On Two Sequences

Drop the "single array" assumption. Two pointers can also mean **one pointer per input**.

### [Merge Sorted Array](https://leetcode.com/problems/merge-sorted-array/) (In Place, Into nums1)

Problem:

```text
nums1 has size m+n with the first m elements valid. Merge nums2 (size n) into nums1 in sorted order.
```

```text
Input:  nums1 = [1,2,3,0,0,0], m = 3, nums2 = [2,5,6], n = 3
Output: [1,2,2,3,5,6]
```

Fill from the **back** so writes never overwrite input you haven't read yet.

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

![Merge Sorted Array: write the larger of nums1[i] and nums2[j] into the last free slot of nums1, so w stays ahead of unread input](assets/two-pointers/merge-two-arrays.svg)

Invariant:

```text
nums1[w+1:] is sorted and final.
nums1[0:i+1] and nums2[0:j+1] are the unmerged inputs, both still sorted.
```

Why right-to-left:

- The tail of `nums1` has reserved zero-padding. Writing largest-first into the back means `w` never points at an active value.
- Left-to-right would require shifting, turning the algorithm into `O((m+n)^2)`.

### [Is Subsequence](https://leetcode.com/problems/is-subsequence/)

Problem:

```text
Return true if s is a subsequence of t.
```

```text
Input:  s = "abc", t = "ahbgdc"
Output: true   (a, b, c appear in t in that order)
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

![Is Subsequence: t is scanned once and i advances only on a match; a missing letter leaves i short of len(s)](assets/two-pointers/is-subsequence.svg)

Why this is two pointers and not "find":

- `j` is the **driver** that scans `t` exactly once.
- `i` is the **progress** pointer on `s` that only advances on match.
- Each iteration commits `j`. The pointer pair is bounded by `len(t)` work.

Variants:

- **Backspace String Compare** ([LC 844](https://leetcode.com/problems/backspace-string-compare/)): two pointers from the back, skipping `#` characters and the corresponding live letters.
- **[Intersection of Two Arrays](https://leetcode.com/problems/intersection-of-two-arrays/)**: same skeleton as `merge`, but you only output on equality and advance both.

---

## 7. Fast And Slow Pointers (Same Direction, Different Speeds)

Same direction, but the rule changes: one pointer moves twice as fast as the other.

This is two pointers applied to a sequence where **random access is expensive** (linked lists), so instead of ruling out pairs by comparison, it uses the **distance** between the pointers.

### [Linked List Cycle](https://leetcode.com/problems/linked-list-cycle/) Detection (Floyd's Tortoise And Hare)

Problem:

```text
Return true if the linked list has a cycle.
```

```text
Input:  head = [3,2,0,-4], pos = 1   (the tail points back to index 1)
Output: true
```

```go
func hasCycle(head *Node) bool {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			return true
		}
	}
	return false
}
```

![Floyd's cycle detection: fast gains one node per round and meets slow inside the cycle; after a reset, both walk L steps and meet at the entry](assets/two-pointers/floyds-cycle.svg)

Why it works:

- If there is no cycle, `fast` reaches `nil` first. Done.
- If there is a cycle of length `C`, both pointers are eventually inside the cycle. Then `fast` gains `1` step on `slow` per iteration. They must collide within `C` iterations.

Finding the **cycle start** (a common follow-up), on the same list:

```text
Input:  head = [3,2,0,-4], pos = 1
Output: the node with value 2   (index 1, where the tail links back)
```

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
		return nil
	}
	// Reset slow to head. Step both by 1. They meet at the cycle entry.
	slow = head
	for slow != fast {
		slow = slow.next
		fast = fast.next
	}
	return slow
}
```

Why the reset works (interviewers often ask this):

```text
Let L = distance from head to cycle entry.
Let C = cycle length.
Let k = distance from cycle entry to the collision point.

When they collide:
    slow has traveled L + k.
    fast has traveled 2(L + k), and also L + k + nC for some n (it lapped n extra times).
    Subtracting:  L + k = nC,  so  L = nC - k.

After resetting slow to head and stepping both by 1:
    slow walks L steps to the entry.
    fast walks L steps inside the cycle from the collision point, which equals nC - k steps,
    landing exactly at the entry (after n full laps minus k).
```

### Find The [Middle of the Linked List](https://leetcode.com/problems/middle-of-the-linked-list/)

```text
Input:  head = [1,2,3,4,5]
Output: [3,4,5]   (the node with value 3)
```

```go
func middle(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
	}
	return slow // points at the second middle for even length
}
```

Same skeleton. The relationship `fast = 2 * slow` makes `slow` land at `n/2` when `fast` finishes.

### [Remove Nth Node From End of List](https://leetcode.com/problems/remove-nth-node-from-end-of-list/)

```text
Input:  head = [1,2,3,4,5], n = 2
Output: [1,2,3,5]   (node 4 is second from the end)
```

Use a **fixed gap** of `n + 1` links between the two pointers instead of a speed difference. When the leading pointer reaches `nil`, the trailing pointer is at the predecessor of the node to remove.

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

![Remove Nth Node From End: a gap of n + 1 between lead and trail leaves trail on the predecessor of the target when lead reaches nil](assets/two-pointers/remove-nth-from-end.svg)

Why a dummy node: it removes the special case of deleting the head. The trailing pointer always lands on the **predecessor** of the node to remove, even when that predecessor would otherwise be `nil`.

---

## 8. Recognition Map (Use Sparingly)

Use this only as a debugging aid after the mental model is in place.

| Signal in the problem | Likely shape |
| --- | --- |
| Sorted array + find pair/triplet | converging pointers, kSum |
| "Find the most/least area, the trapped water, the closest" | converging with comparison-driven movement |
| "In place, preserve order, remove/move some elements" | read/write same-direction |
| "Three categories / partition / colors / pivot" | Dutch flag with three pointers |
| Two sorted inputs to combine | one pointer per input, merge-style |
| Linked list cycle, middle, Nth from end | fast/slow same direction |
| "Find the closest difference between two sorted arrays" | converging on two inputs |

---

## 9. Common Pitfalls

- **Moving the wrong pointer on area problems.** Re-derive the exchange argument before coding: which side is the binding constraint?
- **Forgetting duplicate skip in kSum.** A correct sum match is not enough; you also have to advance past equal neighbors before the next iteration, otherwise duplicate triplets leak out.
- **Stepping `mid` on case 2 in Dutch Flag.** The value swapped in came from the unknown region; it has not been classified.
- **Left-to-right merge into a pre-padded array.** Writes clobber unread input. Always merge from the back.
- **Using `fast.next` without checking `fast.next != nil`.** Floyd's loop must guard both `fast` and `fast.next` because `fast` moves two steps.
- **Treating two pointers as a recognition trick rather than a proof.** If you cannot state what each pointer represents and what a single comparison eliminates, you do not yet have a correct algorithm.

---

## 10. Pattern Anatomy In One Page

```text
converging:        left ->            <- right          comparison decides who moves
same direction:    write ->  read ->                    read commits, write keeps
three-way:         low -> mid ->            <- high     mid classifies, edges absorb
two inputs:        i ->  (nums1)   j -> (nums2)         smaller advances, equal both
fast/slow:         slow ->  fast ->->                   speed difference proves cycle / midpoint
fixed gap:         trail ->     lead ->                 gap of n exposes Nth-from-end
```

Each variation keeps the same core promise:

```text
Total pointer movement is O(n) because every step either commits an answer cell
or eliminates a region that cannot contain the answer.
```

That guarantee is why two pointers beats brute force. Each section in this note uses it in a different way.

# Two Pointers In Go

Two pointers is a way to scan a sequence with two indexes whose **combined movement is bounded by `O(n)`**, because each step either commits a part of the answer or eliminates a region that can no longer contain the answer.

The pattern is built from one primitive:

```text
At every step, compare the values at the two pointers.
The comparison must prove that moving one specific pointer cannot lose the optimal answer.
That pointer moves. The other stays.
```

Read this note in this order:

| Step | Boundary question | Pattern created |
| --- | --- | --- |
| 1 | Is the input sorted (or monotone in some axis)? | converging pointers from both ends |
| 2 | Does the comparison directly tell us who to move? | two-sum on sorted, area, water |
| 3 | Do we fix one element and converge the other two? | 3Sum, 3Sum Closest, 4Sum |
| 4 | Are both pointers moving in the same direction? | read/write pointer for in-place rewrite |
| 5 | Do we partition into three regions? | Dutch National Flag |
| 6 | Are the pointers on two different sequences? | merge, is-subsequence, intersection |
| 7 | Does one pointer move faster than the other? | Floyd's cycle, middle, Nth-from-end |

After that, two pointers is mostly about **what each pointer represents** (a candidate value, a write slot, a boundary, a speed) and **what a single comparison eliminates**.

![Two pointers overview](assets/two-pointers/two-pointers-monotonicity.svg)

The key insight that makes two pointers `O(n)` instead of `O(n^2)`: a single comparison must let us **discard an entire row or column of the implicit pair matrix**. If the comparison only eliminates one pair, brute force is unavoidable.

---

## 1. Converging Pointers: The Sorted-Array Trick

Start with the canonical case: the array is sorted, and we want a **pair** that satisfies some property.

Place pointers at the two ends:

```text
left = 0
right = n - 1
```

This represents the implicit decision: `nums[left]` is the smallest candidate still in play, and `nums[right]` is the largest. One comparison eliminates either the smallest-row or the largest-column of the `n x n` pair grid.

### [Two Sum II - Input Array Is Sorted](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/)

Problem:

```text
Given a 1-indexed sorted array, return indexes (1-indexed) of two numbers that add up to target.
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

![Converging pair sum](assets/two-pointers/converging-twosum.svg)

Invariant:

```text
The optimal pair, if it exists, has both endpoints inside [left, right].
```

Why this is `O(n)` and not `O(n^2)`:

- If `sum < target`, every pair `(left, k)` with `k <= right` is also `< target`. The whole row is dead. So `left` advances.
- If `sum > target`, every pair `(k, right)` with `k >= left` is also `> target`. The whole column is dead. So `right` retreats.
- Each step eliminates `O(n)` candidate pairs while advancing only one index.

Interview details:

- This trick depends entirely on **sortedness**. Without it, you would need a hash set.
- For "all pairs that sum to target", you need to skip duplicates after a match (see 3Sum).
- For `closest pair` problems, track `bestDiff` instead of returning on the first match.

### [Valid Palindrome](https://leetcode.com/problems/valid-palindrome/) (Converging With A Skip)

Same converging skeleton. The comparison rule changes: instead of "advance whichever side proves too small", we advance **both** when they match, and skip whichever side is a non-letter.

Problem:

```text
Return true if s is a palindrome considering only alphanumeric characters and ignoring case.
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

Code diff from `twoSumSorted`:

```diff
- if sum < target { left++ }
- if sum > target { right-- }
+ skip junk on the left
+ skip junk on the right
+ if mismatch { return false }
+ both pointers advance on match
```

What changed conceptually: the decision is no longer asymmetric. A palindrome check requires **both ends to participate** in every successful comparison, so symmetric movement is what proves the invariant.

---

## 2. Which Pointer Moves Is The Whole Problem

For some converging problems, the answer is not "compare against a target". The comparison itself decides movement, and getting it wrong silently returns a wrong answer.

### [Container With Most Water](https://leetcode.com/problems/container-with-most-water/)

Problem:

```text
Given heights[i], find two indexes i < j maximizing min(heights[i], heights[j]) * (j - i).
```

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

![Container with most water](assets/two-pointers/container-water.svg)

Why move the **shorter** wall:

- Area is `min(left, right) * width`. The shorter wall is the binding constraint.
- If you move the **taller** wall inward, the width strictly shrinks and the binding `min` cannot increase past the current short wall. Every pair you would have explored is dominated.
- If you move the **shorter** wall, the new wall might be taller, which is the only way the binding `min` can improve.

This is the staff-level subtlety. The exchange argument is:

```text
For every pair (i, j) where heights[i] is the shorter wall, any (i, j') with j' < j has width < (j - i)
and binding height <= heights[i]. So (i, j) dominates the whole row i for j' < j, and i can be discarded.
```

So advancing `i` (the shorter side) is provably safe. The other choice loses the optimum.

### [Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/)

Same converging shape. State changes: track the running `leftMax` and `rightMax`.

Problem:

```text
Given non-negative heights, compute total water trapped after rain.
```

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

![Trapping rain water](assets/two-pointers/trapping-rain-water.svg)

Invariant (this is the crux, and it is asked at staff interviews):

```text
Whichever side has the smaller current height is the side whose water level is fully determined.
```

Why:

- Water above column `i` equals `min(maxLeft[i], maxRight[i]) - heights[i]`.
- When `heights[left] < heights[right]`, we know `rightMax >= heights[right] > heights[left]`. So `min(leftMax, rightMax)` is **bounded by `leftMax`**, regardless of what lies between.
- That means the column at `left` is safe to finalize: water there is `leftMax - heights[left]`.
- Symmetric on the right.

Interview details:

- The trick is that you do **not** need precomputed `leftMax[]` and `rightMax[]` arrays. The comparison gives you the missing information for free, dropping space from `O(n)` to `O(1)`.
- You finalize one column per iteration. Each column is finalized exactly once: total work is `O(n)`.

---

## 3. Fix One, Converge The Other Two

Once you internalize converging pointers, **kSum** problems collapse to: outer loop fixes elements, inner converging pointers do the rest.

### [3Sum](https://leetcode.com/problems/3sum/)

Problem:

```text
Return all unique triplets (a, b, c) from nums such that a + b + c = 0.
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

What is reused from §1:

- Sorting unlocks the converging-pointer comparison.
- `twoSumSorted` becomes the inner kernel; the outer loop just picks a base.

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

Variants that fall out:

- **[3Sum Closest](https://leetcode.com/problems/3sum-closest/)**: track `bestDiff = |sum - target|` instead of equality, never return early.
- **[3Sum Smaller](https://leetcode.com/problems/3sum-smaller/) (count)**: for each fixed `i` and `left`, all `right' in (left, right]` with `nums[i]+nums[left]+nums[right'] < target` are valid. Count is `right - left` per advance of `left`. This is a contribution trick layered on top.
- **[4Sum](https://leetcode.com/problems/4sum/)**: two outer loops, then converge. `O(n^3)` overall.

---

## 4. Same-Direction Pointers: Read And Write

Drop the "sorted input" assumption. Now both pointers move forward, and they represent **different roles**:

```text
read  = where we are scanning
write = where the next kept element will be placed
```

This is how two pointers becomes an **in-place rewrite** tool.

### [Remove Duplicates from Sorted Array](https://leetcode.com/problems/remove-duplicates-from-sorted-array/)

Problem:

```text
Given a sorted array, remove duplicates in-place. Return the new length.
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

![Read and write pointer](assets/two-pointers/fast-slow-write.svg)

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

- "Stable in-place filter" is the reusable mental model. Whenever the question says "in place, preserve order, remove/move some elements", reach for read/write pointers.
- For removing **all** occurrences of a value (LeetCode ["Remove Element"](https://leetcode.com/problems/remove-element/)), the swap is unnecessary; plain assignment suffices because the question does not constrain the suffix.

---

## 5. Three-Way Partition: Dutch National Flag

Sometimes you need **three regions**, not two. Add a third pointer.

### [Sort Colors](https://leetcode.com/problems/sort-colors/)

Problem:

```text
Sort an array of 0s, 1s, and 2s in place in one pass.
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

![Dutch national flag partition](assets/two-pointers/dutch-flag.svg)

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

This asymmetry is the most common interview slip in this problem.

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

The trick: fill from the **back** so writes never clobber unread input.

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

![Merge two sorted arrays from the back](assets/two-pointers/merge-two-arrays.svg)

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

This is two pointers applied to a sequence where **random access is expensive** (linked lists), so the comparison-elimination idea is replaced by a **distance-based** trick.

### [Linked List Cycle](https://leetcode.com/problems/linked-list-cycle/) Detection (Floyd's Tortoise And Hare)

Problem:

```text
Return true if the linked list has a cycle.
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

![Floyd's tortoise and hare](assets/two-pointers/floyds-cycle.svg)

Why it works:

- If there is no cycle, `fast` reaches `nil` first. Done.
- If there is a cycle of length `C`, both pointers are eventually inside the cycle. Then `fast` gains `1` step on `slow` per iteration. They must collide within `C` iterations.

Finding the **cycle start** (the staff follow-up):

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

Why the reset works (this is the question that catches candidates):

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

Use a **fixed gap** of `n` between the two pointers instead of a speed difference. When the leading pointer reaches the end, the trailing pointer is at the node to remove.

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

That guarantee is the entire reason two pointers beats brute force. Everything in this note is a different way of arranging that proof.

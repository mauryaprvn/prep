# Linked Lists In Go

Audience: Senior and staff interviews
Language: Go 1.22

Sections 1 to 4 cover the node, walking, and deleting. Sections 5 to 7 reverse. Sections 8 to 14 use two pointers. Sections 15 to 21 build new lists. Section 22 is the doubly linked list behind an LRU cache.

---

## 1. Nodes and pointers

A linked list is a chain of nodes. Each node holds a value and a pointer to the next node. The last node points to `nil`. You hold the list by a pointer to its first node, `head`.

![The list 1 → 2 → 3](assets/linked-list/anatomy.svg)

```go
type ListNode struct {
	Val  int
	Next *ListNode
}
```

Every walk over a list is this loop. `cur` starts at `head` and follows `Next` until it runs off the end:

```go
func length(head *ListNode) int {
	n := 0
	for cur := head; cur != nil; cur = cur.Next {
		n++
	}
	return n
}
```

Compared with an array, a list gives up indexing and gets cheap splicing. Reaching the `k`th node takes `k` steps, but once you hold a node, inserting or removing next to it is one pointer change.

| Operation | Array | Linked list |
| --- | --- | --- |
| read index `k` | `O(1)` | `O(k)` |
| insert or delete next to a node you hold | `O(n)` (shift) | `O(1)` |
| extra memory | none | one pointer per node |

Test inputs in this note are built with a small helper:

```go
func build(vals []int) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	for _, v := range vals {
		tail.Next = &ListNode{Val: v}
		tail = tail.Next
	}
	return dummy.Next
}
```

> [!IMPORTANT]
> Almost every linked-list bug is a lost pointer. Before you overwrite `x.Next`, save anything you still need to reach through it.

---

## 2. Deleting nodes with a dummy head

**Problem ([LC 203 Remove Linked List Elements](https://leetcode.com/problems/remove-linked-list-elements/)):** remove every node whose value is `val`.

```text
Input:  head = [1,2,6,3,4,5,6], val = 6
Output: [1,2,3,4,5]
```

A node can't remove itself. Its predecessor removes it by pointing past it: `prev.Next = prev.Next.Next`. So the walk keeps `prev`, the node before the one being checked.

The first node has no predecessor, which would force a special case for deleting the head, maybe several heads in a row (`6 → 6 → 1`). A dummy node placed before `head` removes that case: now every real node has a `prev`, and the answer is `dummy.Next`.

![Removing every 6 from 6 → 1 → 6 → 2](assets/linked-list/dummy-node.svg)

```go
func removeElements(head *ListNode, val int) *ListNode {
	dummy := &ListNode{Next: head}
	prev := dummy
	for prev.Next != nil {
		if prev.Next.Val == val {
			prev.Next = prev.Next.Next
		} else {
			prev = prev.Next
		}
	}
	return dummy.Next
}
```

> [!WARNING]
> Move `prev` only when you keep a node. After a deletion, `prev.Next` is a new, unchecked node. Moving `prev` anyway skips it, so `6 → 6` would keep the second 6.

> [!TIP]
> Reach for a dummy node whenever the head itself can change: deleting, inserting in front, or building a new list.

---

## 3. Remove Duplicates from Sorted List

**Problem ([LC 83 Remove Duplicates from Sorted List](https://leetcode.com/problems/remove-duplicates-from-sorted-list/)):** the list is sorted. Keep one copy of each value.

```text
Input:  head = [1,1,2,3,3]
Output: [1,2,3]
```

**What we tweak:** section 2 deleted nodes equal to a fixed `val`. Here a node is deleted when it equals the node before it, so the test becomes `cur.Next.Val == cur.Val`. The first copy of a value is always kept, so the head never changes and the dummy isn't needed.

```diff
- dummy := &ListNode{Next: head}
- prev := dummy
- for prev.Next != nil {
-     if prev.Next.Val == val {
+ cur := head
+ for cur != nil && cur.Next != nil {
+     if cur.Next.Val == cur.Val {
```

```go
func deleteDuplicates(head *ListNode) *ListNode {
	cur := head
	for cur != nil && cur.Next != nil {
		if cur.Next.Val == cur.Val {
			cur.Next = cur.Next.Next
		} else {
			cur = cur.Next
		}
	}
	return head
}
```

---

## 4. Remove Duplicates from Sorted List II

**Problem ([LC 82 Remove Duplicates from Sorted List II](https://leetcode.com/problems/remove-duplicates-from-sorted-list-ii/)):** remove every value that appears more than once, keeping only distinct values.

```text
Input:  head = [1,2,3,3,4,4,5]
Output: [1,2,5]
```

**What we tweak:** section 3 kept the first copy. Here the whole run goes, including the first copy, so the head can be deleted (`1 → 1 → 2` becomes `2`). The dummy from section 2 comes back, and when `prev.Next` starts a run, an inner loop skips to the first node with a different value.

```diff
+ dummy := &ListNode{Next: head}
+ prev := dummy
  ...
-     cur.Next = cur.Next.Next
+     v := cur.Val
+     for cur != nil && cur.Val == v {
+         cur = cur.Next
+     }
+     prev.Next = cur
```

```go
func deleteDuplicates(head *ListNode) *ListNode {
	dummy := &ListNode{Next: head}
	prev := dummy
	for prev.Next != nil {
		cur := prev.Next
		if cur.Next != nil && cur.Next.Val == cur.Val {
			v := cur.Val
			for cur != nil && cur.Val == v {
				cur = cur.Next
			}
			prev.Next = cur
		} else {
			prev = cur
		}
	}
	return dummy.Next
}
```

---

## 5. Reversing a list

**Problem ([LC 206 Reverse Linked List](https://leetcode.com/problems/reverse-linked-list/)):** reverse the list and return the new head.

```text
Input:  head = [1,2,3,4,5]
Output: [5,4,3,2,1]
```

Reversing means turning every arrow around. Do it by hand on `1 → 2 → 3`. You walk left to right, and at each node you point its `Next` back at the node you just left. The moment you overwrite `cur.Next`, you lose the rest of the list, so save it first. That gives three pointers: `prev` (the reversed part), `cur` (the node being turned), and `next` (the rest, saved).

![Reversing 1 → 2 → 3](assets/linked-list/reverse-trace.svg)

:: tab Iterative
```go
func reverseList(head *ListNode) *ListNode {
	var prev *ListNode
	cur := head
	for cur != nil {
		next := cur.Next // save the rest
		cur.Next = prev  // turn the arrow
		prev = cur       // move both one node right
		cur = next
	}
	return prev
}
```

:: tab Recursive
```go
func reverseList(head *ListNode) *ListNode {
	if head == nil || head.Next == nil {
		return head
	}
	newHead := reverseList(head.Next) // reverse everything after head
	head.Next.Next = head             // the old next now points back
	head.Next = nil
	return newHead
}
```

When the loop ends, `cur` is `nil` and `prev` is the old last node, which is the new head. The iterative version uses `O(1)` space. The recursive one uses `O(n)` stack.

> [!WARNING]
> Return `prev`, not `cur` or `head`. After the loop `cur` is `nil`, and `head` is now the last node.

---

## 6. Reverse Linked List II

**Problem ([LC 92 Reverse Linked List II](https://leetcode.com/problems/reverse-linked-list-ii/)):** reverse only positions `left` to `right` (1-indexed).

```text
Input:  head = [1,2,3,4,5], left = 2, right = 4
Output: [1,4,3,2,5]
```

**What we tweak:** section 5 reversed the whole list. Here the same loop runs only `right - left + 1` times, starting at position `left`. Two links outside the window then need fixing: the node before the window must point at the new front, and the old front (now the window's last node) must point at the node after the window. A dummy handles `left = 1`.

```diff
+ dummy := &ListNode{Next: head}
+ before := dummy
+ for i := 1; i < left; i++ {
+     before = before.Next
+ }
  var prev *ListNode
- cur := head
- for cur != nil {
+ cur := before.Next
+ for i := left; i <= right; i++ {
      next := cur.Next
      cur.Next = prev
      prev = cur
      cur = next
  }
+ before.Next.Next = cur // old front -> node after the window
+ before.Next = prev     // node before -> new front
```

![Reversing positions 2 to 4 of 1 → 2 → 3 → 4 → 5](assets/linked-list/reverse-between.svg)

After the loop, `prev` is the window's new front (`4`), `cur` is the first node after it (`5`), and `before.Next` still points at the old front (`2`).

```go
func reverseBetween(head *ListNode, left, right int) *ListNode {
	dummy := &ListNode{Next: head}
	before := dummy
	for i := 1; i < left; i++ {
		before = before.Next
	}
	var prev *ListNode
	cur := before.Next
	for i := left; i <= right; i++ {
		next := cur.Next
		cur.Next = prev
		prev = cur
		cur = next
	}
	before.Next.Next = cur
	before.Next = prev
	return dummy.Next
}
```

> [!WARNING]
> The two fix-up lines must run in this order. `before.Next.Next = cur` reads the old front through `before.Next`, so it has to run before `before.Next` is overwritten.

---

## 7. Reverse Nodes in k-Group

**Problem ([LC 25 Reverse Nodes in k-Group](https://leetcode.com/problems/reverse-nodes-in-k-group/)):** reverse every block of `k` nodes. A last block shorter than `k` stays as it is.

```text
Input:  head = [1,2,3,4,5], k = 2
Output: [2,1,4,3,5]
```

**What we tweak:** section 6 reversed one window. Here the same window reversal repeats. Each window is `k` nodes long, and after each one `before` moves to the window's last node, which is the old front. Before reversing, a scout checks that `k` nodes remain.

```diff
+ for {
+     check := before
+     for i := 0; i < k; i++ {
+         check = check.Next
+         if check == nil {
+             return dummy.Next
+         }
+     }
      ...reverse k nodes as in section 6...
+     first := before.Next
      first.Next = cur
      before.Next = prev
+     before = first
+ }
```

```go
func reverseKGroup(head *ListNode, k int) *ListNode {
	dummy := &ListNode{Next: head}
	before := dummy
	for {
		check := before
		for i := 0; i < k; i++ {
			check = check.Next
			if check == nil {
				return dummy.Next
			}
		}
		var prev *ListNode
		cur := before.Next
		for i := 0; i < k; i++ {
			next := cur.Next
			cur.Next = prev
			prev = cur
			cur = next
		}
		first := before.Next
		first.Next = cur
		before.Next = prev
		before = first
	}
}
```

`1 → 2 → 3 → 4 → 5` with `k = 2` gives `2 → 1 → 4 → 3 → 5`. Every node is scouted once and reversed once, so this is `O(n)` time and `O(1)` space.

---

## 8. Middle of the Linked List

**Problem ([LC 876 Middle of the Linked List](https://leetcode.com/problems/middle-of-the-linked-list/)):** return the middle node. With two middles, return the second.

```text
Input:  head = [1,2,3,4,5]
Output: [3,4,5]

Input:  head = [1,2,3,4,5,6]
Output: [4,5,6]      (two middles, return the second)
```

You could count the nodes, then walk half of them. One pass is enough: move `slow` one node per step and `fast` two. When `fast` reaches the end, `slow` has covered half the distance.

![slow and fast on 1 → 2 → 3 → 4 → 5](assets/linked-list/slow-fast.svg)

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

The loop condition decides which middle you get on an even list:

```text
1 → 2 → 3 → 4
for fast != nil && fast.Next != nil             -> slow stops at 3 (second middle)
for fast.Next != nil && fast.Next.Next != nil   -> slow stops at 2 (first middle)
```

Sections 13, 14 and 17 need the first middle, so the second form appears there.

> [!WARNING]
> Check `fast != nil` before `fast.Next != nil`. Go evaluates `&&` left to right, and `fast.Next` on a nil `fast` panics.

---

## 9. Linked List Cycle

**Problem ([LC 141 Linked List Cycle](https://leetcode.com/problems/linked-list-cycle/)):** does the list loop back on itself?

```text
Input:  head = [3,2,0,-4], pos = 1     (tail links back to index 1)
Output: true
```

**What we tweak:** section 8's loop, plus one check after each step: if `slow == fast`, there is a cycle. Without a cycle, `fast` reaches `nil` and the loop ends as before.

```diff
  for fast != nil && fast.Next != nil {
      slow = slow.Next
      fast = fast.Next.Next
+     if slow == fast {
+         return true
+     }
  }
- return slow
+ return false
```

Once both pointers are inside the cycle, `fast` gains one node on `slow` every step. The gap shrinks by one each step, so it reaches 0 within one lap and they land on the same node. `fast` can't jump over `slow`, because the gap goes down by exactly 1.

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

> [!NOTE]
> `slow == fast` compares pointers, meaning the same node, not equal values. Two different nodes can both hold 5.

---

## 10. Linked List Cycle II

**Problem ([LC 142 Linked List Cycle II](https://leetcode.com/problems/linked-list-cycle-ii/)):** return the node where the cycle starts, or `nil`.

```text
Input:  head = [3,2,0,-4], pos = 1
Output: the node at index 1 (value 2)
```

**What we tweak:** section 9 returned `true` at the meeting point. Here it starts a second phase: one pointer goes back to `head`, and both move one step at a time. They meet at the cycle start.

```diff
  if slow == fast {
-     return true
+     p := head
+     for p != slow {
+         p = p.Next
+         slow = slow.Next
+     }
+     return p
  }
```

Why this works comes down to distances. Say the path from head to the cycle start is `a` steps, the start to the meeting point is `b`, and the meeting point back round to the start is `c`. The cycle length is `L = b + c`.

![Finding where a cycle starts](assets/linked-list/cycle-start.svg)

At the meeting, `slow` has walked `a + b`. `fast` has walked twice that, and also `a + b` plus some whole laps `kL`. So `2(a + b) = a + b + kL`, which gives `a = kL - b = c + (k - 1)L`. A pointer walking `a` steps from `head` reaches the start. A pointer walking the same `a` steps from the meeting point walks `c` steps to the start, then whole laps that end at the start again. They arrive together.

```go
func detectCycle(head *ListNode) *ListNode {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
		if slow == fast {
			p := head
			for p != slow {
				p = p.Next
				slow = slow.Next
			}
			return p
		}
	}
	return nil
}
```

> [!TIP]
> [LC 287 Find the Duplicate Number](https://leetcode.com/problems/find-the-duplicate-number/) (`[1,3,4,2,2]` gives `2`) is this same code on an array: read `i → nums[i]` as a `Next` pointer. The duplicate value is the cycle start. See also [two pointers, section 7](two-pointers.md).

---

## 11. Remove Nth Node From End of List

**Problem ([LC 19 Remove Nth Node From End of List](https://leetcode.com/problems/remove-nth-node-from-end-of-list/)):** remove the `n`th node from the end, in one pass.

```text
Input:  head = [1,2,3,4,5], n = 2
Output: [1,2,3,5]
```

**What we tweak:** section 8's pointers moved at different speeds. Here they move at the same speed, one node per step, but `fast` starts `n` nodes ahead. The gap stays `n`, so when `fast` is on the last node, `slow` is `n` nodes behind it: just before the node to remove. Both start at a dummy, because the node to remove can be the head.

```diff
- slow, fast := head, head
- for fast != nil && fast.Next != nil {
-     slow = slow.Next
-     fast = fast.Next.Next
- }
+ dummy := &ListNode{Next: head}
+ slow, fast := dummy, dummy
+ for i := 0; i < n; i++ {
+     fast = fast.Next
+ }
+ for fast.Next != nil {
+     slow = slow.Next
+     fast = fast.Next
+ }
+ slow.Next = slow.Next.Next
```

![Removing the 2nd node from the end of 1 → 2 → 3 → 4 → 5](assets/linked-list/nth-from-end.svg)

```go
func removeNthFromEnd(head *ListNode, n int) *ListNode {
	dummy := &ListNode{Next: head}
	slow, fast := dummy, dummy
	for i := 0; i < n; i++ {
		fast = fast.Next
	}
	for fast.Next != nil {
		slow = slow.Next
		fast = fast.Next
	}
	slow.Next = slow.Next.Next
	return dummy.Next
}
```

---

## 12. Rotate List

**Problem ([LC 61 Rotate List](https://leetcode.com/problems/rotate-list/)):** rotate the list right by `k`.

```text
Input:  head = [1,2,3,4,5], k = 2
Output: [4,5,1,2,3]
```

Rotating right by `k` moves the last `k` nodes to the front. `k` can be larger than the list, and rotating by the length changes nothing, so first take `k %= n`. That needs `n`, and walking to count `n` also finds the tail. With the length known, the node before the cut is at position `n - k`, so there is no need for section 11's gap. Link the tail to the head to close a ring, then cut after node `n - k`.

```go
func rotateRight(head *ListNode, k int) *ListNode {
	if head == nil {
		return nil
	}
	n, tail := 1, head
	for tail.Next != nil {
		tail = tail.Next
		n++
	}
	k %= n
	if k == 0 {
		return head
	}
	newTail := head
	for i := 0; i < n-k-1; i++ {
		newTail = newTail.Next
	}
	newHead := newTail.Next
	newTail.Next = nil
	tail.Next = head
	return newHead
}
```

---

## 13. Palindrome Linked List

**Problem ([LC 234 Palindrome Linked List](https://leetcode.com/problems/palindrome-linked-list/)):** does the list read the same both ways? Use `O(1)` extra space.

```text
Input:  head = [1,2,2,1]
Output: true
```

A list can't be walked backwards, but half of it can be reversed. This needs no new loop, only three earlier pieces in a row: find the middle (section 8), reverse from there (section 5), then walk both halves together and compare.

```go
func isPalindrome(head *ListNode) bool {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
	}
	second := reverseList(slow)
	for p, q := head, second; q != nil; p, q = p.Next, q.Next {
		if p.Val != q.Val {
			return false
		}
	}
	return true
}
```

On `1 → 2 → 3 → 2 → 1`, `slow` stops at `3`, and the reversed second half is `1 → 2 → 3`. The first half is still `1 → 2 → 3`, since node 2 still points at 3. The compare loop stops when the shorter half ends.

> [!CAUTION]
> This changes the input list. If the caller still needs it, reverse the second half again before returning.

---

## 14. Reorder List

**Problem ([LC 143 Reorder List](https://leetcode.com/problems/reorder-list/)):** reorder `L0 → L1 → … → Ln` into `L0 → Ln → L1 → Ln-1 → …`, in place.

```text
Input:  head = [1,2,3,4,5]
Output: [1,5,2,4,3]
```

**What we tweak:** section 13 found the middle, reversed the second half, and compared. Here the compare loop becomes a weave loop, taking one node from each half in turn. The halves must also be cut apart. So the middle search stops at the first middle, and its `Next` is set to `nil`.

```diff
- for fast != nil && fast.Next != nil {
+ for fast.Next != nil && fast.Next.Next != nil {
      ...
  }
- second := reverseList(slow)
- ...compare p and q...
+ second := reverseList(slow.Next)
+ slow.Next = nil
+ ...weave first and second...
```

![Reordering 1 → 2 → 3 → 4 → 5 into 1 → 5 → 2 → 4 → 3](assets/linked-list/reorder.svg)

```go
func reorderList(head *ListNode) {
	if head == nil {
		return
	}
	slow, fast := head, head
	for fast.Next != nil && fast.Next.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
	}
	second := reverseList(slow.Next)
	slow.Next = nil
	first := head
	for second != nil {
		n1, n2 := first.Next, second.Next
		first.Next = second
		second.Next = n1
		first, second = n1, n2
	}
}
```

The weave saves both `Next` pointers before relinking, as section 1 warns.

---

## 15. Merge Two Sorted Lists

**Problem ([LC 21 Merge Two Sorted Lists](https://leetcode.com/problems/merge-two-sorted-lists/)):** merge two sorted lists into one sorted list.

```text
Input:  list1 = [1,2,4], list2 = [1,3,4]
Output: [1,1,2,3,4,4]
```

By hand: look at both front nodes, take the smaller, and repeat. The taken nodes go on the end of a new list, so keep a `tail` pointer to its last node. A dummy node holds the front of the new list, so the first append needs no special case. When one list runs out, attach the rest of the other in one step.

```go
func mergeTwoLists(a, b *ListNode) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	for a != nil && b != nil {
		if a.Val <= b.Val {
			tail.Next = a
			a = a.Next
		} else {
			tail.Next = b
			b = b.Next
		}
		tail = tail.Next
	}
	if a != nil {
		tail.Next = a
	} else {
		tail.Next = b
	}
	return dummy.Next
}
```

No new nodes are created. The existing nodes are relinked, so this is `O(1)` extra space.

> [!TIP]
> `dummy` plus `tail` is the standard way to build any output list. Sections 16, 18 and 20 all build their answers this way.

---

## 16. Partition List and Odd Even List

**Problem ([LC 86 Partition List](https://leetcode.com/problems/partition-list/)):** move every node with value less than `x` before the other nodes, keeping each group's original order.

```text
Input:  head = [1,4,3,2,5,2], x = 3
Output: [1,2,2,4,3,5]
```

**What we tweak:** section 15 had one output list. Here there are two, each with its own dummy and tail. Every node goes to one of them depending on `Val < x`. At the end, the first list's tail links to the second list's front.

```diff
- dummy := &ListNode{}
- tail := dummy
+ lessDummy, moreDummy := &ListNode{}, &ListNode{}
+ less, more := lessDummy, moreDummy
  ...
+ more.Next = nil
+ less.Next = moreDummy.Next
```

```go
func partition(head *ListNode, x int) *ListNode {
	lessDummy, moreDummy := &ListNode{}, &ListNode{}
	less, more := lessDummy, moreDummy
	for cur := head; cur != nil; cur = cur.Next {
		if cur.Val < x {
			less.Next = cur
			less = cur
		} else {
			more.Next = cur
			more = cur
		}
	}
	more.Next = nil
	less.Next = moreDummy.Next
	return lessDummy.Next
}
```

> [!WARNING]
> `more.Next = nil` is required. The last node moved to `more` still points at its old neighbour, which may now be in the `less` list, and that creates a cycle.

**Problem ([LC 328 Odd Even List](https://leetcode.com/problems/odd-even-linked-list/)):** put the nodes at odd positions first, then those at even positions.

```text
Input:  head = [1,2,3,4,5]
Output: [1,3,5,2,4]
```

This is the same two-list split, decided by position instead of value. Since odd and even nodes alternate, each list can link straight to the next node of its own kind:

```go
func oddEvenList(head *ListNode) *ListNode {
	if head == nil {
		return nil
	}
	odd, even, evenHead := head, head.Next, head.Next
	for even != nil && even.Next != nil {
		odd.Next = even.Next
		odd = odd.Next
		even.Next = odd.Next
		even = even.Next
	}
	odd.Next = evenHead
	return head
}
```

---

## 17. Sort List

**Problem ([LC 148 Sort List](https://leetcode.com/problems/sort-list/)):** sort the list in `O(n log n)` time.

```text
Input:  head = [4,2,1,3]
Output: [1,2,3,4]
```

Merge sort fits lists well: splitting is finding the middle (section 8), and combining is merging (section 15). Neither step needs indexing. Split at the first middle, cut, sort both halves, merge.

```go
func sortList(head *ListNode) *ListNode {
	if head == nil || head.Next == nil {
		return head
	}
	slow, fast := head, head.Next // first middle
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
	}
	second := slow.Next
	slow.Next = nil // cut
	return mergeTwoLists(sortList(head), sortList(second))
}
```

> [!WARNING]
> Split at the first middle. Starting `fast` at `head` instead of `head.Next` makes `slow` stop at the second middle. For a two-node list the "first half" then keeps both nodes and the recursion never ends.

> [!NOTE]
> This uses `O(log n)` stack. A bottom-up merge sort (merge runs of 1, then 2, then 4) avoids the stack, but it is rarely expected in an interview.

---

## 18. Merge k Sorted Lists

**Problem ([LC 23 Merge k Sorted Lists](https://leetcode.com/problems/merge-k-sorted-lists/)):** merge `k` sorted lists.

```text
Input:  lists = [[1,4,5],[1,3,4],[2,6]]
Output: [1,1,2,3,4,4,5,6]
```

**What we tweak:** section 15 chose the smaller of two front nodes. With `k` lists, a min-heap holds all the front nodes and returns the smallest in `O(log k)`. After taking a node, its `Next` goes into the heap. The `dummy` and `tail` stay the same.

```diff
- for a != nil && b != nil {
-     if a.Val <= b.Val { ... }
+ for h.Len() > 0 {
+     node := heap.Pop(h).(*ListNode)
+     tail.Next = node
+     tail = node
+     if node.Next != nil {
+         heap.Push(h, node.Next)
+     }
```

:: tab Min-heap
```go
type nodeHeap []*ListNode

func (h nodeHeap) Len() int            { return len(h) }
func (h nodeHeap) Less(i, j int) bool  { return h[i].Val < h[j].Val }
func (h nodeHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *nodeHeap) Push(x interface{}) { *h = append(*h, x.(*ListNode)) }
func (h *nodeHeap) Pop() interface{} {
	old := *h
	x := old[len(old)-1]
	*h = old[:len(old)-1]
	return x
}

func mergeKLists(lists []*ListNode) *ListNode {
	h := &nodeHeap{}
	for _, l := range lists {
		if l != nil {
			*h = append(*h, l)
		}
	}
	heap.Init(h)
	dummy := &ListNode{}
	tail := dummy
	for h.Len() > 0 {
		node := heap.Pop(h).(*ListNode)
		tail.Next = node
		tail = node
		if node.Next != nil {
			heap.Push(h, node.Next)
		}
	}
	return dummy.Next
}
```

:: tab Pairwise merge
```go
func mergeKLists(lists []*ListNode) *ListNode {
	if len(lists) == 0 {
		return nil
	}
	for len(lists) > 1 {
		var next []*ListNode
		for i := 0; i < len(lists); i += 2 {
			if i+1 < len(lists) {
				next = append(next, mergeTwoLists(lists[i], lists[i+1]))
			} else {
				next = append(next, lists[i])
			}
		}
		lists = next
	}
	return lists[0]
}
```

Both run in `O(N log k)` for `N` nodes in total. The pairwise version reuses section 15 unchanged: each round halves the number of lists, and each round touches every node once.

> [!CAUTION]
> Merging the lists one after another into a growing result is `O(Nk)`. The first list gets copied into every later merge.

---

## 19. Intersection of Two Linked Lists

**Problem ([LC 160 Intersection of Two Linked Lists](https://leetcode.com/problems/intersection-of-two-linked-lists/)):** two lists may join and share a tail. Return the first shared node, or `nil`.

```text
Input:  listA = [4,1,8,4,5], listB = [5,6,1,8,4,5]   (they share 8 → 4 → 5)
Output: the node with value 8
```

If both lists had the same length before the join, walking them in step would reach the shared node together. They usually don't. The fix is to make both walks the same length: `p` walks A and then B, and `q` walks B and then A. Each covers A's unshared part, B's unshared part and the shared tail, in a different order, so they reach the first shared node on the same step.

![Two lists that share a tail](assets/linked-list/intersection.svg)

```go
func getIntersectionNode(a, b *ListNode) *ListNode {
	p, q := a, b
	for p != q {
		if p == nil {
			p = b
		} else {
			p = p.Next
		}
		if q == nil {
			q = a
		} else {
			q = q.Next
		}
	}
	return p
}
```

With no shared node, both reach `nil` at the same step, after `len(A) + len(B)` moves, and the function returns `nil`.

---

## 20. Add Two Numbers

**Problem ([LC 2 Add Two Numbers](https://leetcode.com/problems/add-two-numbers/)):** two numbers are stored as lists of digits, least significant first (`342` is `2 → 4 → 3`). Return their sum as a list.

```text
Input:  l1 = [2,4,3], l2 = [5,6,4]
Output: [7,0,8]      (342 + 465 = 807)
```

**What we tweak:** section 15 built a list from existing nodes. Here each output node is new, holding `sum % 10`, and `sum / 10` is carried to the next digit. The loop continues while either list has digits or a carry remains.

```diff
- for a != nil && b != nil {
+ for a != nil || b != nil || carry != 0 {
+     sum := carry
+     ...add a.Val and b.Val if present...
-     tail.Next = a
+     tail.Next = &ListNode{Val: sum % 10}
+     carry = sum / 10
```

```go
func addTwoNumbers(a, b *ListNode) *ListNode {
	dummy := &ListNode{}
	tail := dummy
	carry := 0
	for a != nil || b != nil || carry != 0 {
		sum := carry
		if a != nil {
			sum += a.Val
			a = a.Next
		}
		if b != nil {
			sum += b.Val
			b = b.Next
		}
		tail.Next = &ListNode{Val: sum % 10}
		tail = tail.Next
		carry = sum / 10
	}
	return dummy.Next
}
```

> [!WARNING]
> Keep `carry != 0` in the loop condition. `99 + 1` needs a third digit after both lists end: `9 → 9` plus `1` is `0 → 0 → 1`.

> [!TIP]
> In [LC 445 Add Two Numbers II](https://leetcode.com/problems/add-two-numbers-ii/) the most significant digit comes first: `[7,2,4,3] + [5,6,4]` gives `[7,8,0,7]`. Reverse both lists (section 5), run this code, then reverse the result.

---

## 21. Copy List with Random Pointer

**Problem ([LC 138 Copy List with Random Pointer](https://leetcode.com/problems/copy-list-with-random-pointer/)):** each node also has a `Random` pointer to any node or `nil`. Return a deep copy.

```text
Input:  head = [[7,null],[13,0],[11,4],[10,2],[1,0]]   ([val, random index])
Output: [[7,null],[13,0],[11,4],[10,2],[1,0]]   (new nodes, same shape)
```

`Next` is easy to copy in one walk. `Random` is the problem: it can point forward to a node whose copy doesn't exist yet. So separate creating the nodes from linking them. First pass: create a copy of every node. Second pass: link the copies. To link them you need to find the copy of any original node, and a map from original to copy gives that.

```go
type Node struct {
	Val    int
	Next   *Node
	Random *Node
}
```

:: tab Map
```go
func copyRandomList(head *Node) *Node {
	copies := map[*Node]*Node{nil: nil}
	for cur := head; cur != nil; cur = cur.Next {
		copies[cur] = &Node{Val: cur.Val}
	}
	for cur := head; cur != nil; cur = cur.Next {
		copies[cur].Next = copies[cur.Next]
		copies[cur].Random = copies[cur.Random]
	}
	return copies[head]
}
```

:: tab Interleave, O(1) space
```go
func copyRandomList(head *Node) *Node {
	if head == nil {
		return nil
	}
	// A -> A' -> B -> B' ...: each copy sits right after its original.
	for cur := head; cur != nil; cur = cur.Next.Next {
		cur.Next = &Node{Val: cur.Val, Next: cur.Next}
	}
	// The copy of X is X.Next, so the copy of cur.Random is cur.Random.Next.
	for cur := head; cur != nil; cur = cur.Next.Next {
		if cur.Random != nil {
			cur.Next.Random = cur.Random.Next
		}
	}
	// Unzip the two lists.
	newHead := head.Next
	for cur := head; cur != nil; cur = cur.Next {
		cp := cur.Next
		cur.Next = cp.Next
		if cp.Next != nil {
			cp.Next = cp.Next.Next
		}
	}
	return newHead
}
```

The interleaved version replaces the map with position: a copy always sits directly after its original, so `X.Next` is the copy of `X`.

> [!NOTE]
> The `nil: nil` entry lets `copies[cur.Random]` work when `Random` is `nil`, without an `if`.

---

## 22. Doubly linked lists and LRU Cache

**Problem ([LC 146 LRU Cache](https://leetcode.com/problems/lru-cache/)):** build a cache with a fixed capacity. `get` and `put` must run in `O(1)`. When full, `put` evicts the least recently used key.

```text
LRUCache(2)
Put(1, 1)
Put(2, 2)
Get(1)    → 1
Put(3, 3)            evicts key 2
Get(2)    → -1
Put(4, 4)            evicts key 1
Get(1)    → -1
Get(3)    → 3
Get(4)    → 4
```

A map gives `O(1)` lookup but no order. A list keeps order of use, with the most recent at the front and the least recent at the back. Both operations also move a node from the middle of the list to the front. In a singly linked list, unlinking a node needs its predecessor, which takes `O(n)` to find. A doubly linked list stores `prev` in each node, so any node can unlink itself in `O(1)`. The map points straight at the nodes.

Two sentinel nodes, `head` and `tail`, sit at the ends. They are the dummy idea from section 2 at both ends: every real node always has a neighbour on each side, so `unlink` and `pushFront` need no `nil` checks.

![LRU cache: a map plus a doubly linked list](assets/linked-list/lru.svg)

```go
type dnode struct {
	key, val   int
	prev, next *dnode
}

type LRUCache struct {
	cap        int
	nodes      map[int]*dnode
	head, tail *dnode // sentinels
}

func Constructor(capacity int) LRUCache {
	head, tail := &dnode{}, &dnode{}
	head.next, tail.prev = tail, head
	return LRUCache{cap: capacity, nodes: map[int]*dnode{}, head: head, tail: tail}
}

func (c *LRUCache) unlink(n *dnode) {
	n.prev.next = n.next
	n.next.prev = n.prev
}

func (c *LRUCache) pushFront(n *dnode) {
	n.prev, n.next = c.head, c.head.next
	c.head.next.prev = n
	c.head.next = n
}

func (c *LRUCache) Get(key int) int {
	n, ok := c.nodes[key]
	if !ok {
		return -1
	}
	c.unlink(n)
	c.pushFront(n)
	return n.val
}

func (c *LRUCache) Put(key, value int) {
	if n, ok := c.nodes[key]; ok {
		n.val = value
		c.unlink(n)
		c.pushFront(n)
		return
	}
	if len(c.nodes) == c.cap {
		lru := c.tail.prev
		c.unlink(lru)
		delete(c.nodes, lru.key)
	}
	n := &dnode{key: key, val: value}
	c.nodes[key] = n
	c.pushFront(n)
}
```

> [!IMPORTANT]
> Each node stores its `key` as well as its value. Evicting starts from the list's last node and must also delete its map entry, and the key is the only way to find that entry.

> [!TIP]
> Go's `container/list` is a ready-made doubly linked list (`MoveToFront`, `Remove`, `Back`). Interviewers usually want the hand-written version, so know both.

---

## 23. Go pitfalls

> [!WARNING]
> Reading `.Next` or `.Val` through a nil pointer panics. Guard every access: `cur != nil` before `cur.Next`, and `fast != nil && fast.Next != nil` before `fast.Next.Next`.

> [!WARNING]
> Forgetting to cut a list leaves an old link in place. After splitting (sections 14, 17) or regrouping (section 16), set the last node's `Next` to `nil`, or you get a cycle and an endless loop.

> [!CAUTION]
> Returning `head` after the head changed is a silent wrong answer. When the head can change, build with a dummy and return `dummy.Next`.

> [!NOTE]
> Go has no pointer arithmetic, and `*ListNode` values compare by address. `p == q` asks "same node?", which is what cycle and intersection checks need.

---

## 24. Cheat sheet

```go
for cur := head; cur != nil; cur = cur.Next {}      // walk
dummy := &ListNode{Next: head}; ...; return dummy.Next // head may change
prev.Next = prev.Next.Next                           // delete the node after prev
next := cur.Next; cur.Next = prev; prev, cur = cur, next // reverse one step
for fast != nil && fast.Next != nil { slow, fast = slow.Next, fast.Next.Next } // middle (second)
for fast.Next != nil && fast.Next.Next != nil { ... } // middle (first), for splitting
tail.Next = node; tail = node                        // build an output list
```

| Signal | Technique |
| --- | --- |
| the head may be deleted or replaced | dummy node (2) |
| reverse all or part of a list | `prev`, `cur`, `next` (5, 6, 7) |
| middle, cycle, meeting point | slow and fast (8, 9, 10) |
| `k`th from the end, one pass | fixed gap between two pointers (11) |
| compare or pair the two halves | middle + reverse second half (13, 14) |
| combine sorted lists | dummy + tail merge, heap for `k` lists (15, 18) |
| sort a list | merge sort: middle + merge (17) |
| two lists join somewhere | switch heads at the end (19) |
| copy a list with extra pointers | map old to new, or interleave (21) |
| `O(1)` move-to-front or remove-any-node | doubly linked list + sentinels + map (22) |

---

## 25. Problem index

| # | Problem | Section | Idea |
| --- | --- | --- | --- |
| 203 | Remove Linked List Elements | 2 | dummy, move `prev` only when keeping |
| 83 | Remove Duplicates from Sorted List | 3 | compare with the previous node |
| 82 | Remove Duplicates from Sorted List II | 4 | dummy, skip the whole run |
| 206 | Reverse Linked List | 5 | `prev`, `cur`, `next` |
| 92 | Reverse Linked List II | 6 | reverse a window, fix two links |
| 25 | Reverse Nodes in k-Group | 7 | repeat the window, scout `k` first |
| 876 | Middle of the Linked List | 8 | slow and fast |
| 141 | Linked List Cycle | 9 | slow and fast meet |
| 142 | Linked List Cycle II | 10 | restart from head, `a = c + (k-1)L` |
| 287 | Find the Duplicate Number | 10 | cycle start on `i → nums[i]` |
| 19 | Remove Nth Node From End of List | 11 | gap of `n` |
| 61 | Rotate List | 12 | length, ring, cut |
| 234 | Palindrome Linked List | 13 | middle, reverse, compare |
| 143 | Reorder List | 14 | first middle, reverse, weave |
| 21 | Merge Two Sorted Lists | 15 | dummy + tail |
| 86 | Partition List | 16 | two dummy + tail lists |
| 328 | Odd Even List | 16 | split by position |
| 148 | Sort List | 17 | merge sort |
| 23 | Merge k Sorted Lists | 18 | heap or pairwise merge |
| 160 | Intersection of Two Linked Lists | 19 | switch heads |
| 2 | Add Two Numbers | 20 | new nodes + carry |
| 445 | Add Two Numbers II | 20 | reverse, add, reverse |
| 138 | Copy List with Random Pointer | 21 | map, or interleave |
| 146 | LRU Cache | 22 | doubly linked list + map |

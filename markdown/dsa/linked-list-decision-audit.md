# Decision Audit: Linked Lists

Companion to: `linked-list.md` (dummy head, reversal, slow and fast pointers, building new lists), `pitfall-patterns.md`

Every counterexample below was run against a brute-force checker over all small inputs: lists up to 5 to 7 nodes, values from a small alphabet, every `k`, `left`, `right`, and every cycle position. Each input is the smallest one that breaks the wrong choice, ordered by total size, then lexicographically. Rows marked "safe" had no failing input, so they are alternatives that also work. A result of `panic` is a nil dereference or index error. `hang` is a loop that never ends, and `cycle` is an output list that loops back on itself.

`ListNode`, `build` and `reverseList` are the ones from `linked-list.md`. Only the loop that makes the decisions is repeated here. In `[...]` lists, `[]` is the empty list.

---

## 0. Choice Map

| Family | What the pointers prove | Decision that is easy to get wrong | Problem |
|---|---|---|---|
| Delete with a predecessor | `prev.Next` is the next node to test | dummy head, when `prev` moves, sorted or not | LC 203, 83, 82 |
| Reversal | `prev` is the reversed part, `cur` the rest | what to save, what to return, the two outer links | LC 206, 92, 25 |
| Slow and fast | `slow` is half as far as `fast` | loop test, which middle, speed ratio, phase 2 | LC 876, 141, 142 |
| Gap pointers | `fast` is exactly `k` nodes ahead | gap size, start node, stop test | LC 19 |
| Length arithmetic | `n` is known after one walk | modulo, the cut position, the empty list | LC 61 |
| Reverse half and compare | the second half is reversed in place | which middle, where to cut, what to compare | LC 234, 143 |
| Build with dummy and tail | `tail` is the last node of the output | leftovers, advancing `tail`, comparator direction | LC 21, 148, 2 |
| Equal-length walk | both pointers cover the same total distance | where the swap happens, when the walk ends | LC 160 |

A list gives no indexing and no length. Each fork below is a place where a different pointer start, loop test or order of two assignments also looks plausible.

---

## 1. Remove Linked List Elements (LC 203)

**Problem ([LC 203 Remove Linked List Elements](https://leetcode.com/problems/remove-linked-list-elements/)):** remove every node whose value is `val`.

```text
Input:  head = [1,2,6,3,4,5,6], val = 6
Output: [1,2,3,4,5]
```

```go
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
```

Argument: `prev` is the last kept node, and `prev.Next` is the node under test. A deletion leaves a new untested node at `prev.Next`, so `prev` stays. The checker uses lists over `{1,2}` up to length 5 and both values of `val`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Head | no dummy, one `if` removes the head | `[1,1]`, `val = 1` | `[]` | `[1]` |
| 2 | Head | no dummy, a `for` removes leading matches | none up to `n = 5` | safe | safe |
| 3 | Step | `prev` moves after a deletion too | `[1,1]`, `val = 1` | `[]` | `[1]` |
| 4 | Loop | continue while `prev.Next.Next != nil` | `[1]`, `val = 1` | `[]` | `[1]` |
| 5 | Return | dummy, but return `head` | `[1]`, `val = 1` | `[]` | `[1]` |
| 6 | Pointer | only `cur`, skip matches by moving `cur` | `[1,2]`, `val = 2` | `[1]` | `[1,2]` |

**Fork 1 and 2.** The head can be a match, and after it is removed the new head can be one too. A single `if` handles one match. A `for` handles any number of them, and then the body that follows can assume the head is kept. The dummy replaces that loop with an invariant that never needs repair.

**Fork 3.** After `prev.Next = prev.Next.Next`, the node now at `prev.Next` has not been compared. Moving `prev` onto it skips the test, so two equal values in a row keep the second one.

**Fork 4.** The test `prev.Next.Next != nil` stops with one node left, and that node is never examined. The loop condition must say "there is a node to test", which is `prev.Next != nil`.

**Fork 5.** The old `head` may be a deleted node. Only `dummy.Next` is the head after deletions.

**Fork 6.** Moving `cur` past a match changes no pointer, so the list is unchanged. Removing a node means rewiring its predecessor. Without a predecessor the node cannot be removed.

---

## 2. Remove Duplicates From A Sorted List (LC 83)

**Problem ([LC 83 Remove Duplicates from Sorted List](https://leetcode.com/problems/remove-duplicates-from-sorted-list/)):** the list is sorted. Keep one copy of each value.

```text
Input:  head = [1,1,2,3,3]
Output: [1,2,3]
```

```go
cur := head
for cur != nil && cur.Next != nil {
	if cur.Next.Val == cur.Val {
		cur.Next = cur.Next.Next
	} else {
		cur = cur.Next
	}
}
return head
```

Argument: `cur` is the last kept node. Sorted order puts equal values next to each other, so comparing with the node right after `cur` finds every copy.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Step | `cur` advances after every step | `[1,1,1]` | `[1]` | `[1,1]` |
| 2 | Loop | test `cur.Next != nil` only | `[]` | `[]` | panic |
| 3 | Compare | compare with `head.Val` | `[1,2,2]` | `[1,2]` | `[1,2,2]` |
| 4 | Method | hash set of seen values | none up to `n = 5` | safe | safe |
| 5 | Input | the list is not sorted: adjacent compare | `[1,2,1]` | `[1,2]` | `[1,2,1]` |
| 6 | Input | the list is not sorted: hash set | none up to `n = 4` | safe | safe |

**Fork 1.** This is the same skipped test as LC 203 fork 3. With three copies, the first deletion leaves `[1,1]` after `cur`, and an advance moves past the remaining copy.

**Fork 2.** `cur` is `nil` for an empty list, and `cur.Next` panics. The test needs `cur != nil` first.

**Fork 3.** `head.Val` is the value of the first kept node only. After `cur` moves to `2`, a later `2` is compared with `1` and kept.

**Fork 4 to 6.** The adjacent compare is correct only because the input is sorted. For `[1,2,1]` the two `1`s are not neighbours. A hash set does not depend on order and costs O(n) space. If the problem does not promise a sorted list, the O(1) space answer does not exist, because a copy can be anywhere.

---

## 3. Remove Duplicates From A Sorted List II (LC 82)

**Problem ([LC 82 Remove Duplicates from Sorted List II](https://leetcode.com/problems/remove-duplicates-from-sorted-list-ii/)):** remove every value that appears more than once. Keep only values that appear once.

```text
Input:  head = [1,2,3,3,4,4,5]
Output: [1,2,5]
```

```go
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
```

Argument: `prev` is the last kept node. If `prev.Next` starts a run, the whole run is cut out and `prev` stays, because the node after the run is untested.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Head | no dummy, `prev` starts at `head` | `[1,1]` | `[]` | `[1,1]` |
| 2 | Run | inner loop stops on the last copy | `[1,1]` | `[]` | `[1]` |
| 3 | Step | `prev` moves after a skip | `[1,1,2,2]` | `[]` | `[2,2]` |
| 4 | Run | inner loop without `cur != nil` | `[1,1]` | `[]` | panic |
| 5 | Method | hash of counts, then delete | none up to `n = 6` | safe | safe |
| 6 | Input | the list is not sorted: run skip | `[1,2,1]` | `[2]` | `[1,2,1]` |
| 7 | Input | the list is not sorted: hash of counts | none up to `n = 4` | safe | safe |

**Fork 1.** The head belongs to the first run when it is duplicated. With `prev = head`, the head is treated as kept before anyone looked at it. This is the case LC 83 does not have, and the reason the dummy comes back.

**Fork 2.** Stopping on the last copy cuts out all copies but one. That is LC 83, and the problem here says to drop the value entirely.

**Fork 3.** After `prev.Next = cur`, the node at `prev.Next` begins a new, untested run. Moving `prev` onto it leaves `[2,2]` in place.

**Fork 4.** A run can end at the end of the list. `cur` becomes `nil`, and `cur.Val` panics. The inner loop needs `cur != nil` first.

**Fork 6.** The unsorted case behaves as in LC 83 fork 5. Run detection assumes equal values are adjacent.

---

## 4. Reverse Linked List (LC 206)

**Problem ([LC 206 Reverse Linked List](https://leetcode.com/problems/reverse-linked-list/)):** reverse the list and return the new head.

```text
Input:  head = [1,2,3,4,5]
Output: [5,4,3,2,1]
```

```go
var prev *ListNode
cur := head
for cur != nil {
	next := cur.Next
	cur.Next = prev
	prev = cur
	cur = next
}
return prev
```

Argument: `prev` is the reversed part, `cur` is the first node not yet turned, and `next` is the saved tail. The checker uses lists `[1..n]` for `n` up to 5, so every node is distinct.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Return | return `head` | `[1,2]` | `[2,1]` | `[1]` |
| 2 | Return | return `cur` | `[1]` | `[1]` | `[]` |
| 3 | Save | `next` not saved | `[1,2]` | `[2,1]` | `[1]` |
| 4 | Recursion | no `head.Next = nil` | `[1,2]` | `[2,1]` | cycle |
| 5 | Recursion | base case is only `head == nil` | `[1]` | `[1]` | panic |
| 6 | Recursion | both fixes: `head.Next = nil` and a last-node base case | none up to `n = 5` | safe | safe |

**Fork 1.** `head` is the old first node, and it is now the last node of the reversed list. It points at `nil`. Returning it gives a one-node list.

**Fork 2.** After the loop `cur` is `nil`. `prev` is the last node that was turned, which is the new head.

**Fork 3.** `cur.Next = prev` overwrites the only pointer to the rest of the list. Reading `cur.Next` afterwards reads `prev`, and the loop leaves after one node.

**Fork 4.** The recursive version sets `head.Next.Next = head`. The old `head.Next` still points forward, so the first two nodes form a two-node loop. Setting `head.Next = nil` breaks the old forward link.

**Fork 5.** The recursion reads `head.Next.Next` after the call returns. For a single node the call is `rec(nil)`, which returns `nil`, and `head.Next.Next` dereferences `nil`. The base case has to stop at the last node.

---

## 5. Reverse Linked List II (LC 92)

**Problem ([LC 92 Reverse Linked List II](https://leetcode.com/problems/reverse-linked-list-ii/)):** reverse positions `left` to `right`, counted from 1.

```text
Input:  head = [1,2,3,4,5], left = 2, right = 4
Output: [1,4,3,2,5]
```

```go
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
```

Argument: `before` is the node before the window. After the loop, `prev` is the new front, `cur` is the first node after the window, and `before.Next` is still the old front, now the window's last node. The checker uses `[1..n]` for `n` up to 6, with every `left <= right`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Fix-up | the two lines in the other order | `n=2`, `left=1`, `right=2` | `[2,1]` | `[2]` |
| 2 | Loop | `i < right` | `n=1`, `left=1`, `right=1` | `[1]` | `[]` |
| 3 | Start | `before` walks `left` steps | `n=1`, `left=1`, `right=1` | `[1]` | panic |
| 4 | Head | no dummy, `before` starts at `head` | `n=1`, `left=1`, `right=1` | `[1]` | panic |
| 5 | Method | move each next node to the front | none up to `n = 6` | safe | safe |
| 6 | Method | front insertion places the node before `cur` | `n=3`, `left=1`, `right=3` | `[3,2,1]` | `[3,1]` |

**Fork 1.** `before.Next.Next = cur` reads the old front through `before.Next`. If `before.Next = prev` runs first, `before.Next` is the new front, and the line sets the new front's `Next` to `cur`. The old front is lost, and so is every node between.

**Fork 2.** The window has `right - left + 1` nodes. With `i < right` the loop does one pass fewer. For `left = right`, zero passes leave `prev` as `nil`. `before.Next = prev` then cuts the whole tail off.

**Fork 3 and 4.** `before` is the node at position `left - 1`, which is the dummy when `left = 1`. A start at `head` or a walk of `left` steps puts it one node too late. Position 0 only exists with a dummy.

**Fork 5 and 6.** The other known method keeps the window's first node `cur` fixed and moves `cur.Next` to the front of the window, `right - left` times. The front is `before.Next`. Setting `nx.Next = cur` links to the fixed node, not to the current front, so earlier insertions fall out of the list.

---

## 6. Reverse Nodes In k-Group (LC 25)

**Problem ([LC 25 Reverse Nodes in k-Group](https://leetcode.com/problems/reverse-nodes-in-k-group/)):** reverse each block of `k` nodes. A last block shorter than `k` stays as it is.

```text
Input:  head = [1,2,3,4,5], k = 2
Output: [2,1,4,3,5]
```

```go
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
```

Argument: the scout proves that `k` nodes follow `before`. The reversal is LC 92's. The old front becomes the last node of the block, so it is the next `before`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Scout | needs `k + 1` nodes | `n=2`, `k=2` | `[2,1]` | `[1,2]` |
| 2 | Next block | `before = prev` | `n=3`, `k=2` | `[2,1,3]` | `[2,3,1]` |
| 3 | Scout | no scout, reverse what remains | `n=5`, `k=3` | `[3,2,1,4,5]` | `[3,2,1,5,4]` |

**Fork 1.** `check` starts at `before`, so `k` steps reach the last node of the block. Writing one more step demands a node after the block, and a list that ends exactly at a block boundary is left unreversed.

**Fork 2.** `prev` is the block's new front. The next block begins after the block's last node, which is the old front `first`.

**Fork 3.** The short tail has to be left alone. Without a pre-check, the reversal runs on the leftover nodes and the problem statement's last sentence is broken. Scouting before reversing is also the reason the reverse loop needs no `cur != nil` guard.

---

## 7. Middle Of The Linked List (LC 876)

**Problem ([LC 876 Middle of the Linked List](https://leetcode.com/problems/middle-of-the-linked-list/)):** return the middle node. With two middles, return the second.

```text
Input:  head = [1,2,3,4,5,6]
Output: [4,5,6]
```

```go
slow, fast := head, head
for fast != nil && fast.Next != nil {
	slow = slow.Next
	fast = fast.Next.Next
}
return slow
```

Argument: `fast` is twice as far as `slow`. When `fast` leaves the list, `slow` has covered half. The checker uses `[1..n]` for `n` from 1 to 7.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop | `fast.Next != nil && fast.Next.Next != nil` | `n=2` | `[2]` | `[1,2]` |
| 2 | Loop | `fast.Next != nil` only | `n=2` | `[2]` | panic |
| 3 | Order | `fast.Next != nil && fast != nil` | `n=2` | `[2]` | panic |
| 4 | Start | `fast` starts at `head.Next` | `n=2` | `[2]` | `[1,2]` |
| 5 | Method | count `n`, walk `n/2` | none up to `n = 7` | safe | safe |
| 6 | Method | count `n`, walk `(n-1)/2` | `n=2` | `[2]` | `[1,2]` |

**Fork 1 and 4.** Both give the first middle. The loop in fork 1 stops a step earlier, and starting `fast` one node ahead (fork 4) gets the same stop. The note uses the first middle in LC 143 and LC 148, where the list is cut in two and the first half must not be longer than the whole. The choice follows the problem: second middle here, first middle where the list is cut.

**Fork 2 and 3.** After `fast` moves two nodes, it can be `nil`. Both loops then evaluate `fast.Next` on `nil`. The guard `fast != nil` has to be tested first, and `&&` stops at the first false part.

**Fork 5 and 6.** For `n = 6`, index 3 is the second middle. `n/2` is index 3, and `(n-1)/2` is index 2. The two counting forms differ for every even `n`.

---

## 8. Cycle Detection (LC 141)

**Problem ([LC 141 Linked List Cycle](https://leetcode.com/problems/linked-list-cycle/)):** does the list loop back on itself?

```text
Input:  head = [3,2,0,-4], pos = 1
Output: true
```

```go
slow, fast := head, head
for fast != nil && fast.Next != nil {
	slow = slow.Next
	fast = fast.Next.Next
	if slow == fast {
		return true
	}
}
return false
```

Argument: inside the cycle, `fast` gains one node per step, so the gap closes to 0. The checker uses every list with up to 7 nodes, all with the same value, with the tail linked to each position or to `nil`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Compare | `slow.Val == fast.Val` | `n=3`, no cycle | `false` | `true` |
| 2 | Order | compare before the first move | `n=1`, no cycle | `false` | `true` |
| 3 | Loop | `fast != nil` only | `n=1`, no cycle | `false` | panic |
| 4 | Speed | slow 1, fast 1 | `n=2`, no cycle | `false` | `true` |
| 5 | Speed | slow 1, fast 3 | none up to `n = 14` | safe | safe |
| 6 | Speed | slow 1, fast 4 | none up to `n = 14` | safe | safe |
| 7 | Speed | slow 2, fast 3 | none up to `n = 14` | safe | safe |
| 8 | Speed | slow 3, fast 5 | none up to `n = 14` | safe | safe |

**Fork 1.** Two different nodes can hold the same value. The test is about the node, and a value compare reports a loop on any list with two equal values. The checker's lists are all `1`s to show it.

**Fork 2.** Both pointers start at `head`. A compare before the first move is true for any non-empty list.

**Fork 3.** `fast.Next.Next` needs `fast.Next` to exist. Without `fast.Next != nil` an odd-length list ends with `fast` on the last node, and the next step reads through `nil`.

**Fork 4.** With equal speeds the two pointers are always on the same node, so the compare is true on the first step. The speeds must differ.

**Fork 5 to 8.** After `t` steps the pointers are `d * t` nodes apart, where `d` is the speed difference. Inside a cycle of length `L`, they meet when `d * t` is a multiple of `L`, and every multiple of `L` that is at least the tail length works. Any two different speeds detect a cycle. The ratio 2 to 1 is the cheapest pair, and the next problem needs it.

---

## 9. Cycle Start (LC 142)

**Problem ([LC 142 Linked List Cycle II](https://leetcode.com/problems/linked-list-cycle-ii/)):** return the node where the cycle starts, or `nil`.

```text
Input:  head = [3,2,0,-4], pos = 1
Output: the node at index 1 (value 2)
```

```go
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
```

Argument: with `a` steps from `head` to the cycle start, `b` from the start to the meeting point, and `c` from the meeting point back to the start, `a = c + (k-1)L`. A pointer from `head` and a pointer from the meeting point, both moving one step at a time, meet at the start. The checker returns the node's position and compares it with the true start.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Answer | return the meeting point | `n=3`, tail to `1` | node `2` | node `3` |
| 2 | Phase 2 | reset `slow` to `head`, `fast` stays at the meeting point | none up to `n = 7` | safe | safe |
| 3 | Phase 2 | reset `slow` to `head`, `fast` still moves 2 | `n=3`, tail to `1` | node `2` | node `3` |
| 4 | Phase 2 | one step before the first compare | `n=2`, tail to `0` | node `1` | node `2` |
| 5 | Phase 1 | `fast` starts at `head.Next` | `n=2`, tail to `0` | node `1` | hang |
| 6 | Phase 1 | `fast` moves 3 per step | `n=2`, tail to `0` | node `1` | hang |

**Fork 1.** The meeting point is `b` steps into the cycle. It equals the start only when `b = 0`, which is when the tail attaches at `head`.

**Fork 2.** The two pointers are interchangeable. One walks `a` from `head`, the other walks `a` from the meeting point, and either name works.

**Fork 3.** The identity `a = c + (k-1)L` holds for two pointers with the same speed. If the second pointer still moves two nodes, it travels `2a` and does not land on the start.

**Fork 4.** The compare has to come before the step. When `a = 0` the start is `head` itself, and `p` equals `slow` before any step. Moving both first carries them one node past the start, and the compare returns that node.

**Fork 5.** `slow` starts at `head` and `fast` at `head.Next`. The meeting point shifts by one node. The distances `a`, `b` and `c` change, and the identity no longer holds. The second loop then walks two pointers that never meet, and it does not end.

**Fork 6.** With `fast` moving 3, `3(a+b) = (a+b) + kL`, which gives `2(a+b) = kL`. The identity needs `a+b = kL`. The meeting is real (LC 141 fork 5), and the phase 2 walk from it is not.

> [!IMPORTANT]
> Detection (LC 141) works for any two different speeds. Finding the start (LC 142) depends on the 2 to 1 ratio, because only then does the walk of `slow` equal the distance `a + b` that `fast` covers in half the time.

---

## 10. Remove Nth Node From End (LC 19)

**Problem ([LC 19 Remove Nth Node From End of List](https://leetcode.com/problems/remove-nth-node-from-end-of-list/)):** remove the `n`th node from the end, in one pass.

```text
Input:  head = [1,2,3,4,5], n = 2
Output: [1,2,3,5]
```

```go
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
```

Argument: `fast` is `n` nodes ahead of `slow`. When `fast` is the last node, `slow` is the node before the one to remove. The checker uses `[1..L]` for `L` up to 6 and every `n` from 1 to `L`. The length is written `L` here because `n` is the problem's own parameter.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Gap | gap `n + 1`, stop on `fast == nil` | none up to `L = 6` | safe | safe |
| 2 | Gap | gap `n + 1`, stop on `fast.Next == nil` | `L=1`, `n=1` | `[]` | panic |
| 3 | Start | no dummy, `slow` starts at `head` | `L=1`, `n=1` | `[]` | panic |
| 4 | Gap | gap `n - 1` | `L=1`, `n=1` | `[]` | panic |
| 5 | Stop | gap `n`, stop on `fast == nil` | `L=1`, `n=1` | `[]` | panic |
| 6 | Return | return `head` | `L=1`, `n=1` | `[]` | `[1]` |
| 7 | Method | count the length, walk `L - n` | none up to `L = 6` | safe | safe |

**Fork 1 and 2.** The gap and the stop test are one decision. A gap of `n` with a stop at `fast.Next == nil` leaves `slow` before the target. A gap of `n + 1` with a stop at `fast == nil` leaves it in the same place. Mixing a gap of `n + 1` with the `fast.Next` test reads past the end when `n = L`, where `fast` is already `nil`.

**Fork 3.** When `n = L` the node to remove is the head. `slow` has to stand before it, and only the dummy is before it.

**Fork 4 and 5.** Both leave `slow` on the node to remove instead of the node before it. `slow.Next.Next` then dereferences `nil` when the target is the last node.

**Fork 6.** The same trap as LC 203 fork 5. Removing the head changes what `head` means.

**Fork 7.** Two walks cost twice the pointer moves. The one-pass form is a constraint of the problem statement. The result is the same.

---

## 11. Rotate List (LC 61)

**Problem ([LC 61 Rotate List](https://leetcode.com/problems/rotate-list/)):** rotate the list to the right by `k`.

```text
Input:  head = [1,2,3,4,5], k = 2
Output: [4,5,1,2,3]
```

```go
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
```

Argument: the last `k` nodes move to the front. `newTail` is node `n - k` (1-indexed), and the loop takes `n - k - 1` steps from `head`. The checker uses `[1..n]` for `n` up to 4 and `k` from 0 to 9.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Modulo | no `k %= n` | `n=1`, `k=1` | `[1]` | `[]` |
| 2 | Zero | no `k == 0` return | `n=1`, `k=0` | `[1]` | `[]` |
| 3 | Cut | one node too late | `n=2`, `k=1` | `[2,1]` | `[]` |
| 4 | Cut | one node too early | `n=3`, `k=1` | `[3,1,2]` | `[2,3,1]` |
| 5 | Empty | no `head == nil` guard | `n=0`, `k=0` | `[]` | panic |
| 6 | Direction | rotate left by `k` | `n=3`, `k=1` | `[3,1,2]` | `[2,3,1]` |
| 7 | Method | ring first, walk `n - k` from the tail | none up to `n = 4` | safe | safe |

**Fork 1.** `k = n` is a full turn and changes nothing. Without the modulo, `n - k - 1` is negative and the loop does not run. The cut then happens after `head`, and for `n = 1` that leaves a list with no node.

**Fork 2.** With `k = 0` the cut would be after the last node, and `newHead` is `tail.Next`, which is `nil`. The early return keeps the list as it is.

**Fork 3 and 4.** The count `n - k - 1` is the number of steps from node 1 to node `n - k`. One step too many puts the cut after the last node. One too few rotates by `k + 1`.

**Fork 6.** Rotating left by `k` equals rotating right by `n - k`. A wrong sign gives the mirrored list, and it matches the right answer only when `k = n - k`.

**Fork 7.** Closing the ring first and cutting after node `n - k` removes the special case `k == 0`, because a walk of `n` steps returns to the tail.

---

## 12. Palindrome Linked List (LC 234)

**Problem ([LC 234 Palindrome Linked List](https://leetcode.com/problems/palindrome-linked-list/)):** does the list read the same both ways? Use O(1) extra space.

```text
Input:  head = [1,2,2,1]
Output: true
```

```go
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
```

Argument: `slow` stops at the second middle, and the reversed part has `ceil(n/2)` nodes. The compare ends when `q` ends. For odd `n`, the last pair is the middle node against itself. The checker uses every list over `{1,2}` up to length 6.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Middle | first middle, reverse from `slow.Next` | none up to `n = 6` | safe | safe |
| 2 | Middle | first middle, reverse from `slow` | `[1,1]` | `true` | panic |
| 3 | Middle | second middle, reverse from `slow.Next` | `[1,2]` | `false` | `true` |
| 4 | Loop | compare while `p != nil` | `[1,1]` | `true` | panic |
| 5 | Method | copy into a slice, two indexes | none up to `n = 6` | safe | safe |

**Fork 1 to 3.** The loop that finds the middle and the node where the reversal starts are one decision. The second middle pairs with a reversal from `slow`. The first middle pairs with a reversal from `slow.Next`. Mixing them fails either way. In fork 3, an even list drops its second middle from the compare, and `[1,2]` compares nothing and answers `true`. In fork 2, the first half still reaches the reversed nodes, and the compare walks off the end of one of them.

**Fork 4.** On an even list, `p` walks one node more than `q` before it stops, so `q` is `nil` while `p` is not, and `q.Val` panics.

**Fork 5.** A slice is simpler and uses O(n) space. The task says O(1).

> [!CAUTION]
> The reversal changes the input list. Reverse the second half again before returning if the caller still needs the list.

---

## 13. Reorder List (LC 143)

**Problem ([LC 143 Reorder List](https://leetcode.com/problems/reorder-list/)):** reorder `L0 → L1 → … → Ln` into `L0 → Ln → L1 → Ln-1 → …`, in place.

```text
Input:  head = [1,2,3,4,5]
Output: [1,5,2,4,3]
```

```go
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
```

Argument: after the cut, the first half has the same length as the second half or one more. The weave takes one node from each, so the second half ends first. The checker uses `[1..n]` for `n` from 0 to 7.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Middle | second middle, reverse from `slow.Next` | none up to `n = 7` | safe | safe |
| 2 | Cut | no `slow.Next = nil` | `n=2` | `[1,2]` | cycle |
| 3 | Weave | `first.Next` not saved | `n=2` | `[1,2]` | cycle |
| 4 | Empty | no `head == nil` guard | `n=0` | `[]` | panic |
| 5 | Middle | first middle, reverse from `slow` | `n=2` | `[1,2]` | panic |

**Fork 1.** Both middles work here, unlike LC 234. With the second middle the first half is longer, and the weave ends when `second` is `nil`. The extra first-half nodes stay linked at the end of the result, which is where they belong.

**Fork 2.** Without the cut, the last node of the first half still points into the reversed half. The weave sets `second.Next = n1`, and one of the nodes ends up pointing at itself or at an earlier node.

**Fork 3.** `first.Next = second` overwrites the saved link. Reading `first.Next` afterwards gives `second`, so `second.Next = first.Next` is a self-link.

**Fork 4.** The loop test `fast.Next` reads from `head`. An empty list has no `head`.

**Fork 5.** The note on LC 234 applies in reverse. The weave needs the cut at the first half's end, and reversing from `slow` leaves `slow` in both halves.

---

## 14. Merge Two Sorted Lists (LC 21)

**Problem ([LC 21 Merge Two Sorted Lists](https://leetcode.com/problems/merge-two-sorted-lists/)):** merge two sorted lists into one sorted list.

```text
Input:  list1 = [1,2,4], list2 = [1,3,4]
Output: [1,1,2,3,4,4]
```

```go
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
```

Argument: `tail` is the last node of the output. Each step moves the smaller front node to the output. When one list ends, the other is already sorted and goes on whole. The checker uses all pairs of non-decreasing lists over `{1,2,3}` up to length 3.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Ties | strict `<` | none up to length 3 | safe | safe |
| 2 | Leftover | no attach | `[]` and `[1]` | `[1]` | `[]` |
| 3 | Leftover | attach only `a`'s rest | `[]` and `[1]` | `[1]` | `[]` |
| 4 | Tail | `tail` not advanced | `[1]` and `[1]` | `[1,1]` | `[1]` |
| 5 | Loop | `a != nil \|\| b != nil`, plain compare | `[]` and `[1]` | `[1]` | panic |
| 6 | Loop | `a != nil \|\| b != nil`, `nil` counts as largest | none up to length 3 | safe | safe |
| 7 | Input | both lists descending, `a.Val >= b.Val` | none up to length 3 | safe | safe |
| 8 | Input | both lists descending, `a.Val <= b.Val` | `[1]` and `[2]` | `[2,1]` | `[1,2]` |

**Fork 1.** For equal values, the output holds the same values in either order. The two forms differ only in which node comes first. `<=` takes from `a` first, which keeps the merge stable. A problem that asks for a stable merge fixes this choice.

**Fork 2 and 3.** The loop ends when either list ends. The other list is not empty, and it has to be attached. If the first list is the one that ends, the remainder is in `b`.

**Fork 4.** Without `tail = tail.Next`, every append overwrites the previous one, and one node is left.

**Fork 5 and 6.** One loop for both lists needs a rule for a list that ended. A plain compare dereferences `nil`. Treating the ended list as infinitely large makes the guard part of the comparison. It is correct, and it runs a test on every step that the two-list form avoids.

**Fork 7 and 8.** The merge never checks sortedness. The comparator has to match the order of the inputs: ascending lists use `<=`, descending lists use `>=`. Reusing the ascending form on descending input returns a list that is neither.

---

## 15. Sort List (LC 148)

**Problem ([LC 148 Sort List](https://leetcode.com/problems/sort-list/)):** sort the list in O(n log n) time.

```text
Input:  head = [4,2,1,3]
Output: [1,2,3,4]
```

```go
if head == nil || head.Next == nil {
	return head
}
slow, fast := head, head.Next
for fast != nil && fast.Next != nil {
	slow = slow.Next
	fast = fast.Next.Next
}
second := slow.Next
slow.Next = nil
return mergeTwoLists(sortList(head), sortList(second))
```

Argument: every recursive call gets a strictly shorter list. The split needs the first half to be shorter than the whole, so for a two-node list it is one node. The checker uses lists over `{1,2,3}` up to length 6. A call counter stands in for stack overflow, which is fatal in Go and cannot be recovered.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Split | `fast` starts at `head` | `[1,1]` | `[1,1]` | hang |
| 2 | Split | no `slow.Next = nil` | `[1,1]` | `[1,1]` | hang |
| 3 | Base | only `head == nil` | `[1]` | `[1]` | hang |
| 4 | Method | bottom-up merge of runs of 1, 2, 4 | none up to `n = 6` | safe | safe |

**Fork 1.** With `fast` at `head`, a two-node list stops `slow` on the second node. The first half is both nodes, and the recursion receives the same list.

**Fork 2.** Without the cut, `head` still reaches every node. Both recursive calls sort a list that is as long as the input, and one of them is the input again.

**Fork 3.** A one-node list has `head.Next == nil`. Without that base case, the split gives an empty second half and the same one-node first half.

**Fork 4.** Bottom-up merging removes the recursion and uses O(1) space. It is longer to write, and it is correct.

---

## 16. Intersection Of Two Linked Lists (LC 160)

**Problem ([LC 160 Intersection of Two Linked Lists](https://leetcode.com/problems/intersection-of-two-linked-lists/)):** two lists may join and share a tail. Return the first shared node, or `nil`.

```text
Input:  listA = [4,1,8,4,5], listB = [5,6,1,8,4,5]   (they share 8 → 4 → 5)
Output: the node with value 8
```

```go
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
```

Argument: `p` walks A then B, and `q` walks B then A. Each covers both unshared parts and the shared part, so they reach the first shared node on the same step. With no shared node, both reach `nil` on the same step. The checker uses unshared lengths from 0 to 3 for each list and a shared tail of 0 to 3, with every node holding the value `1`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Swap | swap on the last node, not on `nil` | `a=1`, `b=1`, `shared=0` | `nil` | hang |
| 2 | Swap | no swap, stop when either list ends | `a=0`, `b=1`, `shared=1` | node `21` | `nil` |
| 3 | Compare | compare values | `a=1`, `b=0`, `shared=1` | node `21` | node `1` |
| 4 | Swap | swap once, return `nil` on the second `nil` | none up to 3 each | safe | safe |
| 5 | Method | skip the length difference, then walk together | none up to 3 each | safe | safe |
| 6 | Method | hash set of A's nodes | none up to 3 each | safe | safe |

**Fork 1.** Swapping on the last node never visits `nil`. With no shared tail, `p` and `q` can only become equal at `nil`, so the loop does not end. With an empty list, `p.Next` panics (`a=0`, `b=1`, `shared=0`).

**Fork 2.** Equal-speed walks reach the shared node together only when the two unshared parts have the same length. Otherwise the shorter list ends first and the loop stops.

**Fork 3.** The question is about one node, and values can repeat. The first node with an equal value is not the first shared node.

**Fork 4.** Allowing one swap per pointer is the same walk. The `nil` step is the second chance for both.

**Fork 5 and 6.** The length-difference method is the same as walking `A + B` and `B + A`. A hash set is simplest and costs O(len A) space.

---

## 17. Add Two Numbers (LC 2)

**Problem ([LC 2 Add Two Numbers](https://leetcode.com/problems/add-two-numbers/)):** two numbers are stored as lists of digits, least significant first. Return their sum as a list.

```text
Input:  l1 = [2,4,3], l2 = [5,6,4]
Output: [7,0,8]      (342 + 465 = 807)
```

```go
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
```

Argument: `carry` is 0 or 1 at the start of every step, and the new node holds `sum % 10`. The checker uses every pair of numbers from 0 to 199.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop | `a != nil \|\| b != nil` only | `1 + 9` | `[0,1]` | `[0]` |
| 2 | Carry | set to 1 when `sum >= 10`, never reset | `1 + 9` | `[0,1]` | hang |
| 3 | Carry | `carry = sum % 10` | `0 + 1` | `[1]` | hang |
| 4 | Method | convert to `int`, add, convert back | none up to 199 each | safe | safe |

**Fork 1.** `99 + 1` and `9 + 1` end with a carry and no digits left. The output needs one more node, and only a loop that tests `carry` makes it.

**Fork 2 and 3.** The loop runs while `carry != 0`, so a carry that never returns to 0 never ends the loop. The assignment `carry = sum / 10` both sets and clears it.

**Fork 4.** The conversion works for small numbers. LeetCode allows 100 digits. A run with 19 nines plus 1 in `int64` gives `-8446744073709551616`. The list code gives 19 zeros followed by a one. A list problem exists to avoid the number type.

---

## 18. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| If the head can be removed, replaced or built, start from a dummy node. One `if` for the head does not cover two matches in a row. | LC 203 f1 to f2, LC 82 f1, LC 92 f3 to f4, LC 19 f3 |
| After a deletion, the node now at `prev.Next` is untested. Move `prev` only when a node is kept. | LC 203 f3, LC 83 f1, LC 82 f3 |
| Test `cur != nil` before any read through `cur`. | LC 83 f2, LC 82 f4, LC 876 f2 to f3, LC 141 f3 |
| Adjacent-compare solutions assume the list is sorted. Without that guarantee, use a hash set and accept O(n) space. | LC 83 f5 to f6, LC 82 f6 to f7 |
| Return the node that is the head after the change: `prev` after a reversal, `dummy.Next` after a deletion. | LC 206 f1 to f2, LC 203 f5, LC 19 f6 |
| Save `next` before overwriting `.Next`. Two assignments that use the same old pointer have a fixed order. | LC 206 f3, LC 92 f1, LC 143 f3 |
| A recursive reversal needs `head.Next = nil` and a base case at the last node. | LC 206 f4 to f5 |
| A window reversal has `right - left + 1` passes and a `before` node at position `left - 1`. | LC 92 f2 to f4 |
| Scout before a destructive operation that needs `k` nodes. | LC 25 f1, f3 |
| The loop test of a slow and fast pair and the node where the next step starts are one decision. Change one, check the other. | LC 876 f1 to f4, LC 19 f1 to f2, LC 234 f1 to f3, LC 143 |
| Any two different speeds detect a cycle. The start of the cycle needs 2 to 1. | LC 141 f4 to f8, LC 142 f6 |
| A cut that splits a list in two needs `slow.Next = nil`. Without it both halves share nodes. | LC 143 f2, LC 148 f2 |
| A split that recurses needs a first half shorter than the whole. | LC 148 f1 to f3 |
| `k` larger than the length needs `k %= n`. The case `k % n == 0` needs its own return unless the method is a ring. | LC 61 f1 to f2, f7 |
| A merge assumes its inputs match its comparator. Descending lists need `>=`. | LC 21 f7 to f8 |
| In a loop that must emit a final carry, put the carry in the loop condition. | LC 2 f1 to f3 |
| Compare nodes by pointer, not by value, when the question is about a node. | LC 141 f1, LC 160 f3 |
| An equal-length walk ends at `nil` for both pointers. The swap happens on `nil`, one step later than the last node. | LC 160 f1 to f2 |

> [!TIP]
> After writing any linked-list solution, run five inputs: the empty list, one node, two nodes, a list where every value is equal, and a case that removes or moves the head. They hit the dummy, the loop test, the middle choice, the tie rule and the returned head.

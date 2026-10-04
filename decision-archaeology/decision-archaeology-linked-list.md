# Decision Archaeology: Linked Lists

Companion to `markdown/dsa/linked-list.md`. That note gives the accepted code for each list problem. This note replays the choices a candidate makes on the way to that code: the cursor rule, the loop condition, the pointer speed, the middle node, the cut. Each wrong choice comes with an input that breaks it. Every output below was produced by running the Go code, not worked out by hand. Same method as `decision-archaeology-two-pointers.md`; shared catalog in `markdown/dsa/pitfall-patterns.md` (entries P60 to P65 come from this note).

## 0. How Each Dissection Works

1. Name the problem and the section of `linked-list.md` it comes from.
2. Write the version that looks like a fair reading of that section.
3. Break it with an input, the wrong output, and the true output.
4. Ask which other knob could have been turned (other middle, other speed, other direction) and say whether it also works.
5. Tag the reusable pattern.

Two lists used throughout. `a → b → c` means each node points to the next one. `⟲ n` means the tail points back to node `n`.

---

## Beat 1: Deleting Nodes

### Remove Linked List Elements ([LC 203](https://leetcode.com/problems/remove-linked-list-elements/))

Remove every node whose value equals `val`. Accepted code: a dummy node before the head, a cursor `cur` that sits on the node before the one under test.

**Attempt 1: move the cursor after every step, including a deletion.** The loop body reads "if the next node matches, unlink it; then go to the next node", which is how a plain traversal looks.

```go
if cur.Next.Val == val {
	cur.Next = cur.Next.Next
}
cur = cur.Next // runs after a deletion too
```

`[1,2,2,3]`, `val = 2` returns `[1,2,3]`; the true answer is `[1,3]`. After the first `2` is unlinked, `cur.Next` is the second `2`. The cursor then steps onto that `2`, so the node is never tested. The cursor may move only when nothing was removed, because a removal puts a new, untested node at `cur.Next`.

**Attempt 2: no dummy node.** Start `cur` at `head` and test `cur.Next`. `[7,7,1]`, `val = 7` returns `[7,1]`; the true answer is `[1]`. The head is never tested, because only `cur.Next` is. A `while head.Val == val` loop before the main loop also fixes this, but it is a second copy of the delete logic. The dummy node makes the head an ordinary `cur.Next`.

Patterns: P60 (cursor advances after a removal), P30 (missing sentinel).

### Remove Duplicates from Sorted List II ([LC 82](https://leetcode.com/problems/remove-duplicates-from-sorted-list-ii/))

Delete every value that appears more than once, including the first copy.

| Attempt | Input | Wrong output | True output |
| --- | --- | --- | --- |
| Reuse the LC 83 loop (delete `cur.Next` when it equals `cur`) | `[1,2,3,3,4,4,5]` | `[1,2,3,4,5]` | `[1,2,5]` |
| Dummy node, but after cutting a run, step `prev` onto `prev.Next` | `[1,2,2,3,3,4]` | `[1,3,3,4]` | `[1,4]` |
| No dummy node | `[1,1,2]` | `[1,2]` | `[2]` |
| Delete one duplicate at a time | `[1,2,2,3]` | `[1,2,3]` | `[1,3]` |

Why each fails:

- LC 83 keeps the first copy of a run. This problem deletes the whole run, so the first copy must go too. That means the decision looks at `cur` and `cur.Next` together, and `prev` must stay behind `cur`.
- After a run is cut, `prev.Next` is a node nobody has looked at. In `[1,2,2,3,3,4]` it is the first `3`. Stepping `prev` onto it hides that `3` from the next test. This is the same rule as LC 203: `prev` moves only when `cur` is confirmed to stay.
- Deleting one duplicate at a time leaves the last copy of each run. Whether a node is a duplicate depends on its neighbours on both sides, so a run has to be removed as a unit: remember the value, skip while `cur.Val == v`.

Patterns: P60.

---

## Beat 2: Reversal

### Reverse Linked List ([LC 206](https://leetcode.com/problems/reverse-linked-list/))

**Attempt: turn the arrow, then read the next node from the node just changed.**

```go
cur.Next = prev
prev = cur
cur = cur.Next // cur.Next is now prev
```

`[1,2,3]` returns `[1]`. `cur.Next` was overwritten on the first line, so `cur` steps back to where it came from; here that is `nil`, and the loop ends after one node. The next node must be read into a variable before the overwrite. Patterns: P62.

### Reverse Linked List II ([LC 92](https://leetcode.com/problems/reverse-linked-list-ii/))

Reverse positions `left` to `right`. Input `[1,2,3,4,5]`, `left = 2`, `right = 4`, true output `[1,4,3,2,5]`.

| Attempt | Output | What went wrong |
| --- | --- | --- |
| Loop runs `right - left` times | `[1,3,2,4,5]` | The window `2..4` has `right - left + 1 = 3` nodes. One too few are turned. |
| Fix-ups in the order `before.Next = prev`, then `before.Next.Next = cur` | `[1,4,5]` | The second line now writes through the new front. It sets `4.Next = 5` and drops `3` and `2`. |
| No dummy node, `left = 1`, return `head` | `[1,4,5]` | The old head is now the window's last node. The new head is the old node at `right`, `3`, giving `[3,2,1,4,5]`. |

The first fix-up has to read the old front through `before.Next` before `before.Next` is overwritten. The dummy node returns the right head with no special case.

### Reverse Nodes in k-Group ([LC 25](https://leetcode.com/problems/reverse-nodes-in-k-group/))

Reverse every block of `k`; leave a short last block alone.

**Attempt 1: no look-ahead.** Reverse whatever remains, stopping when the list ends. `[1,2,3,4,5]`, `k = 3` returns `[3,2,1,5,4]`; the true answer is `[3,2,1,4,5]`. The loop cannot know a block is short until it has already reversed it, and undoing a reversal needs a second pass. The scout loop checks for `k` nodes first.

**Attempt 2: forget to move `before` to the old front.** `before` stays at the dummy, so every round reverses the same first block again. `[1,2,3,4]`, `k = 2`: round 1 gives `[2,1,3,4]`, round 2 gives `[1,2,3,4]`, and so on; the loop never ends. After a block is reversed, its old first node is its last node, and that node is the new `before`.

Patterns: P60 (`before` must advance by a block), P63 (no look-ahead).

---

## Beat 3: Fast And Slow Pointers

### Middle of the Linked List ([LC 876](https://leetcode.com/problems/middle-of-the-linked-list/))

Return the second middle on an even list. Two knobs: where `fast` starts, and the loop condition.

| Variant | `[1,2,3,4,5]` | `[1,2,3,4,5,6]` | Which problem it fits |
| --- | --- | --- | --- |
| `fast = head`, `for fast != nil && fast.Next != nil` | `3` | `4` | LC 876 (second middle) |
| `fast = head.Next`, same condition | `3` | `3` | Sort List and any "cut after the first half" code (first middle) |
| `for fast.Next != nil && fast != nil` | `3` | panic | none |

Both starts are correct; they answer different questions. The third variant tests `fast.Next` before `fast`. On an even list `fast` becomes `nil`, and `fast.Next` dereferences it. `[1,2]` and `[1,2,3,4]` both panic.

### Linked List Cycle ([LC 141](https://leetcode.com/problems/linked-list-cycle/))

**Attempt 1: loop `for slow != fast`.** It reads like the goal. Both pointers start at `head`, so the condition is false on the first check and the body never runs. The function then returns "equal", which says "cycle" for every list, including the acyclic `[1,2,3]`. The comparison must come after the first move, or the loop must be `for fast != nil && fast.Next != nil` with the check inside.

**Attempt 2: why speed 2 and not 3.** Moving `fast` three nodes per step still detects every cycle shape tried (2 to 8 nodes, every start). Inside the cycle the gap between the pointers grows by 2 each step. The gap on entry is `2a mod L` (`a` is the tail length, `L` the cycle length), so it is even whenever `L` is even, and it closes. With speed 2 the gap changes by exactly 1, so `fast` cannot step over `slow`, and the argument is one line. Speed 3 needs a parity argument. Where speed 3 really fails is the next problem.

### Linked List Cycle II ([LC 142](https://leetcode.com/problems/linked-list-cycle-ii/))

Return the node where the cycle starts. Phase 1 finds a meeting node. Phase 2 sends one pointer from `head` and one from the meeting node, both one step at a time.

**Attempt 1: return the meeting node.** On `0 → 1 → 2 → 3 ⟲ 1` the pointers meet at `3`; the cycle starts at `1`. The meeting node is `b` steps into the cycle, not at its start. When the cycle starts at the head (`⟲ 0`), `a = 0` and the meeting node is the start, so a sample with `pos = 0` passes and hides this bug.

**Attempt 2: reset `slow` to `head`, but leave `fast` moving two steps.** It returns `3` on the same list, and `5` on a 7-node list that starts its cycle at index `2`. The proof `a = c + (k-1)L` assumes the two pointers walk the same number of steps. Only equal speeds make them arrive together.

**Attempt 3: use the phase-2 reset after a speed-3 phase 1.** The meeting equation becomes `3(a+b) = a+b+kL`, so `2(a+b) = kL`, and the distance from head to start no longer equals the distance from the meeting node to start modulo `L`. For cycles of 2 to 12 nodes with every start, 24 of 77 shapes fail: the two walkers never meet (for example `0 → 1 ⟲ 0`) or meet in the wrong place. The standard version, checked for 2 to 40 nodes and every start, has no failures, including a long tail with a short cycle (`k > 1`), such as a 12-node list that loops at index 9.

Patterns: P63 (the exit test is already true at the start), P64 (speed changed without redoing the proof).

### Remove Nth Node From End of List ([LC 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Input `[1,2,3,4,5]`, `n = 2`, true output `[1,2,3,5]`. `fast` starts `n` nodes ahead of `slow`, both from a dummy node.

| Attempt | Output | Why |
| --- | --- | --- |
| Gap `n + 1` | `[1,2,4,5]` (and a panic for `n = 5`) | `slow` ends one node earlier, so the third from the end is removed. With `n = 5` `fast` runs off the end. |
| Stop when `fast == nil` instead of `fast.Next == nil` | `[1,2,3,4]` | `slow` ends one node later, on the node before `nil`, so the last node is removed. |
| No dummy node, `[1,2]`, `n = 2` | panic | The node to remove is the head, and `slow` has no node before it. |

The gap and the stop condition work as a pair: gap `n` goes with "stop when `fast` is on the last node". Changing one needs the other to change in the same direction. Patterns: P64.

---

## Beat 4: Rotate List ([LC 61](https://leetcode.com/problems/rotate-list/))

Rotate right by `k`. Accepted code: count `n`, set `k %= n`, return early when `k == 0`, close the ring, cut after node `n - k`.

| Attempt | Input | Wrong output | True output |
| --- | --- | --- | --- |
| Skip `k %= n` | `[1,2,3]`, `k = 4` | `[2,3,1]` | `[3,1,2]` |
| Cut after node `k` | `[1,2,3,4,5]`, `k = 2` | `[3,4,5,1,2]` | `[4,5,1,2,3]` |
| `k %= n` without the early return | `[1,2,3]`, `k = 3` | `[]` | `[1,2,3]` |

Without the modulo, `n - k - 1` is negative, the walk makes zero steps, and the cut lands after the head. Cutting after node `k` is a rotation to the left; rotating right moves the last `k` nodes to the front, so the cut is after node `n - k`. With `k % n == 0` the cut would be after the tail, the new head is `nil`, and the whole list is lost.

---

## Beat 5: Reusing Earlier Pieces

### Palindrome Linked List ([LC 234](https://leetcode.com/problems/palindrome-linked-list/))

**Attempt 1: reverse the whole list, then compare with `head`.** After an in-place reversal, `head` is the last node and its chain is one node long. `[1,2,3,1]` returns `true`; it is not a palindrome. Comparing a reversed list with itself needs a copy, which costs `O(n)` space. Reversing only the second half keeps the first half intact.

**Attempt 2: mix the two middles and the two reverse starts.** There are four combinations. Over all 510 lists of 0s and 1s with length 1 to 8:

| Middle | Reverse from | Result |
| --- | --- | --- |
| second (`fast = head`) | `slow` | correct on all 510 |
| first (`fast.Next != nil && fast.Next.Next != nil`) | `slow.Next` | correct on all 510 |
| first | `slow` | panics on 30 (for example `[0,0]`) |
| second | `slow.Next` | wrong answer on 30 (for example `[1,2,3,1]` gives `true`) |

The first-middle pairing reverses from `slow`, so `slow` is the tail of the reversed half and also the last node of the first half. The first half is never cut, and the compare loop walks off its end. The second-middle pairing with `slow.Next` drops one node of an even list from the right half, so a two-node comparison hides a mismatch in the middle. The rule: the node `slow` must belong to exactly one half.

### Reorder List ([LC 143](https://leetcode.com/problems/reorder-list/))

Which middle? Both work. On `[1,2,3,4,5,6]` the first middle and the second middle both give `[1,6,2,5,3,4]`. The weave loop runs until the second half is empty, so a one-node difference in the first half only changes which half holds the extra node.

What does break the code:

| Attempt | Input | Result |
| --- | --- | --- |
| Skip `slow.Next = nil` | `[1,2,3,4,5]` | `1 → 5 → 2 → 4 → 3 → 4 → 3 → 4 ...` (a cycle: node `3` still points at `4`) |
| `first.Next = second` before saving `first.Next` | `[1,2,3,4,5]` | `1 → 5 → 5 → 5 ...` (`second.Next = first.Next` now points at `second`) |

Patterns: P61, P62.

### Sort List ([LC 148](https://leetcode.com/problems/sort-list/))

Merge sort needs a first-middle split so each half is strictly smaller than the list.

**Attempt: `fast = head`, as in LC 876.** For `[2,1]`: `slow` ends on the second node, `second = slow.Next = nil`, the cut does nothing, and `sortList(head)` is called on the same two nodes again. The recursion never ends (a stack overflow in a real run; the test stopped at depth 50). For a list of 2 nodes the second-middle split gives a half of 2 and a half of 0, which is no progress. `fast = head.Next` gives `[1,2]`.

**Attempt: forget `slow.Next = nil`.** On `[4,2,1,3]` the left half still contains the right half, so `sortList(head)` receives the full list again and recurses forever.

Compare with LC 143: there the two middles are interchangeable. Here only the first middle is safe, because the recursion needs both halves to shrink. Patterns: P61, P64.

---

## Beat 6: Building Output Lists

### Merge Two Sorted Lists ([LC 21](https://leetcode.com/problems/merge-two-sorted-lists/))

| Attempt | Input | Result |
| --- | --- | --- |
| Do not attach the leftover list | `[1,2,4]` and `[1,3,4,9]` | `[1,1,2,3,4]` (true `[1,1,2,3,4,4,9]`) |
| Loop on `a != nil \|\| b != nil` | `[1]` and `[]` | nil dereference on `b.Val` |
| Forget `tail = tail.Next` | `[1,2]` and `[3]` | `[3]` |

The loop `a != nil && b != nil` stops as soon as one list is empty. The other list may still hold nodes, so it must be attached in one line. Using `||` removes the need to attach, but every comparison then reads a field of a possibly nil node. Patterns: P63.

### Partition List ([LC 86](https://leetcode.com/problems/partition-list/))

| Attempt | Input `[1,4,3,2,5,2]`, `x = 3` | Result |
| --- | --- | --- |
| Omit `more.Next = nil` | | `[1,2,2,4,3,5,2,4,3,5,...]` (cycle) |
| Set `cur.Next = nil` inside the loop to "detach" each node | | `[1]` |

In the example the last `more` node is `5`, and its old `Next` is the final `2`, which now sits in the `less` list; `more.Next = nil` ends the list there. In the second attempt, `cur.Next = nil` runs before the loop's step `cur = cur.Next`, so the walk stops after one node. The accepted code writes `Next` only on the two tails, never on `cur`.

### Odd Even Linked List ([LC 328](https://leetcode.com/problems/odd-even-linked-list/))

| Attempt | Input | Result |
| --- | --- | --- |
| Loop on `even != nil` | `[1,2,3,4]` | nil dereference: `odd` becomes `nil`, then `odd.Next` is read |
| Loop on `even.Next != nil` | `[1,2,3]` | nil dereference: `even` becomes `nil`, then `even.Next` is read |
| Splice with `odd.Next = head.Next` | `[1,2,3,4,5]` | `1 → 3 → 5 → 3 → 5 ...` (cycle) |

The loop body reads `even.Next` and then `odd.Next`, so both `even` and `even.Next` must be non-nil. `head.Next` changed during the loop and is no longer the first even node; save it as `evenHead` before the loop.

### Add Two Numbers ([LC 2](https://leetcode.com/problems/add-two-numbers/))

| Attempt | Input | Result | True |
| --- | --- | --- | --- |
| Loop while `l1 != nil \|\| l2 != nil` (carry ignored at the end) | `[5]` + `[5]` | `[0]` | `[0,1]` |
| Loop while `l1 != nil && l2 != nil` | `[9,9,9]` + `[1]` | `[0]` | `[0,0,0,1]` |

A pending carry is state that outlives both inputs, so it belongs in the loop condition: `l1 != nil || l2 != nil || carry != 0`. With `&&` the loop stops when the shorter list ends and drops the rest of the longer one. Patterns: P63.

---

## Beat 7: Identity Versus Value

### Intersection of Two Linked Lists ([LC 160](https://leetcode.com/problems/intersection-of-two-linked-lists/))

List A is `[4,1,8,4,5]`, list B is `[5,6,1,8,4,5]`, and the nodes `8,4,5` are shared. Expected: the node with value `8`.

**Attempt 1: align the lengths, then compare values.** Skip the first node of B (the length difference is 1). Compare `4` and `6`, then `1` and `1`: it returns the node with value `1`. The two `1` nodes are different nodes that happen to hold equal values. The comparison must be `pa == pb` on pointers. Patterns: P65.

**Attempt 2: the two-pointer switch, with variants.** The accepted code moves each pointer to the other list's head when it falls off the end, and the null step counts as a step.

| Variant | Disjoint `[1,2]` and `[3]` | Disjoint `[1,2]` and `[3,4]` | Intersecting list |
| --- | --- | --- | --- |
| accepted: switch after reaching `nil` | ends on `nil` | ends on `nil` | node `8` |
| switch when `pa.Next == nil` (never visit `nil`) | never terminates | never terminates | node `8` |
| reset each pointer to its own head | never terminates | never terminates | node `8` |

With the accepted version both pointers walk `lenA + lenB` nodes plus the null step, so they meet on the intersection or both on `nil`. Skipping `nil` removes the shared end state: with no intersection the pointers never become equal. The variants pass any sample that intersects, so the no-intersection case is the one to test.

### Copy List with Random Pointer ([LC 138](https://leetcode.com/problems/copy-list-with-random-pointer/))

**Attempt 1: copy `Next`, assign `Random` from the original.** `copy.Next.Random` points at an original node, so the clone shares nodes with the input and any change to one list changes the other. Each `Random` must point to a clone.

**Attempt 2: map from value to clone.** List `7 → 13 → 7`, where the second `7` has `Random` pointing at the first `7`. The map stores the last clone written for the value `7`, which is the third node's clone. The third node's random therefore points at itself instead of at the first node's clone. Nodes are the keys, not values.

Patterns: P65.

---

## Recall Sheet: Forks In Order Of Appearance

| Fork | Chosen | Rejected | What the rejected one breaks |
| --- | --- | --- | --- |
| Cursor after unlinking | stay put | move on | skips the node that took the deleted node's place |
| Head may be deleted | dummy node | special case for head | an extra copy of the delete logic |
| Delete whole run (LC 82) | skip while value equals `v` | delete one at a time | the last copy survives |
| Save `next` | before `cur.Next = prev` | after | the rest of the list is lost |
| Window loop count (LC 92) | `right - left + 1` | `right - left` | the last node of the window is not turned |
| k-group look-ahead | scout `k` nodes first | reverse, then check | a short last block is reversed |
| `before` after a block | old front | unchanged | same block reversed each round, no end |
| Middle node | `fast = head` for second, `fast = head.Next` for first | either, unthinking | wrong node, or endless recursion in Sort List |
| Loop test order | `fast != nil` before `fast.Next` | reversed | panic on even length |
| Cycle test position | after the first move | before | every list reads as cyclic |
| Fast speed | 2 | 3 | detection still works; the LC 142 reset trick fails on 24 of 77 shapes |
| Phase 2 | both at speed 1, one from `head`, one from the meeting node | return the meeting node; keep `fast` at speed 2 | wrong node unless the cycle starts at the head |
| Gap and stop (LC 19) | gap `n`, stop at `fast.Next == nil` | gap `n+1` or stop at `nil` | removes the wrong node |
| Rotation | `k %= n`, return if 0, cut after `n - k` | no modulo; cut after `k` | wrong rotation or the whole list lost |
| Palindrome halves | second middle with `reverse(slow)`, or first middle with `reverse(slow.Next)` | the mixed pairs | panic or false `true` on 30 of 510 lists |
| Reorder middle | either | none | no effect; the cut is what matters |
| Cut before recursion or weave | `slow.Next = nil` | no cut | cycle or endless recursion |
| Merge exit | attach the leftover | `\|\|` loop or no attach | dropped nodes or nil dereference |
| Carry | in the loop condition | after the loop | last digit lost |
| Intersection | pointer equality, `nil` counts as a step | value equality; skip `nil` | wrong node, or no end when disjoint |
| Clone map key | original node pointer | value | duplicate values collapse |

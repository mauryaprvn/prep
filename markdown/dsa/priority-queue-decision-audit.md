# Decision Audit: Priority Queue And Heap

Companion to: `priority-queue.md` (fixed-size top-k, two heaps, k-way merge, eligible set, best-first search), `pitfall-patterns.md`

Every counterexample below was run against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice. Rows marked "safe" had no failing input, so they are alternatives that also work.

Heap types (`MinHeap`, `MaxHeap`, cursor and state heaps) are the ones defined in `priority-queue.md`. Only the loop that makes the decisions is repeated here.

---

## 0. Choice Map

| Family | What the root proves | Decision that is easy to get wrong | Problem |
|---|---|---|---|
| Fixed-size top-k | the root is the weakest of the k kept values | min-heap or max-heap, when to evict, the starting heap | LC 215, LC 703 |
| Two heaps | the roots are the two middle values | which push, which rebalance, how to average | LC 295 |
| Cursor heap | the root is the smallest unmerged value | nil nodes, advancing the cursor, tie-breaking | LC 23 |
| Eligible set | the root is the best task that may run now | heap direction, when a cooldown ends, when to stop | LC 621 |
| Best-first search | the root is the closest unsettled node | stale entries, when a node is final, weights | LC 743 |

A heap gives the extreme value only. Each fork below is a place where a different heap direction, size or timing also looks plausible.

---

## 1. Kth Largest Element (LC 215)

**Problem ([LC 215 Kth Largest Element in an Array](https://leetcode.com/problems/kth-largest-element-in-an-array/)):** return the kth largest element of `nums`. Duplicates count separately.

```text
Input:  nums = [3,2,1,5,6,4], k = 2
Output: 5
```

```go
func findKthLargest(nums []int, k int) int {
	h := &MinHeap{}
	for _, v := range nums {
		heap.Push(h, v)
		if h.Len() > k {
			heap.Pop(h)
		}
	}
	return (*h)[0]
}
```

Argument: after each push the heap holds the `k` largest values seen so far. The smallest of them is the value that loses its place when a larger one arrives, so it is the one at the root of a min-heap. After the last value, that root is the kth largest.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Direction | max-heap of size `k` | `[-2,-1]`, `k = 1` | `-1` | `-2` |
| 2 | Eviction | evict when `Len() >= k` | `[-2]`, `k = 1` | `-2` | panic |
| 3 | Duplicates | skip values already seen | `[-2,-1,-1]`, `k = 2` | `-1` | `-2` |
| 4 | Direction | min-heap of all values, pop `k-1` | `[-2,-1]`, `k = 1` | `-1` | `-2` |
| 5 | Direction | max-heap of all values, pop `k-1` | none up to `n = 4` | safe | safe |
| 6 | Start | prefill the heap with `k` zeros | `[-2]`, `k = 1` | `-2` | `0` |
| 7 | Start | prefill the heap with `k` copies of a very small value | none up to `n = 4` | safe | safe |
| 8 | Ties | replace the root only if `v > root` | none up to `n = 4` | safe | safe |
| 9 | Ties | replace the root if `v >= root` | none up to `n = 4` | safe | safe |
| 10 | Sort | sort ascending, take index `k-1` | `[-2,-1]`, `k = 1` | `-1` | `-2` |

**Fork 1.** A max-heap puts the largest value at the root, and eviction removes the root. With `k = 1` and `[-2,-1]`, the heap keeps `-2` and throws away `-1`. A size cap keeps the values on the far side of the root from the one you evict, so keeping the largest means evicting from the small end.

**Fork 2.** Evicting at `Len() >= k` keeps `k-1` values, so the root is the `(k-1)`th largest. With `k = 1` the heap is empty at the end and `(*h)[0]` panics.

**Fork 3.** The problem counts the second `-1` as its own element. A set turns `[-2,-1,-1]` into `{-2,-1}`, whose second largest is `-2`. A deduplicated version answers a different problem: kth distinct value.

**Fork 4 and 10.** Both return the kth smallest. The kth largest of `n` values is the `(n-k+1)`th smallest, so a sorted-ascending array needs index `n-k`.

**Fork 5.** A max-heap of all values, popped `k-1` times, is the other direction of the same idea. It costs O(n log n) with pushes (O(n + k log n) with `heap.Init`) and O(n) space, against O(n log k) and O(k) for fork 1's right answer.

**Fork 6 and 7.** A prefill removes the "is the heap full" branch, because every value is compared with a root that already exists. The fill value must be smaller than any real input. Zero is not. For `[-2]`, `k = 1`, the heap starts as `[0]`, `-2 > 0` is false, and `0` is returned. The input domain is the constraint here: with negative values allowed, use the first `k` elements or the smallest representable integer. The unprefilled version has no such dependence.

**Fork 8 and 9.** An equal value replaces an equal value, so the multiset of kept values does not change. Skipping the replacement saves a heap operation.

> [!TIP]
> Quickselect answers this problem in O(n) average time and needs the whole array in memory. The heap works on a stream. That is the reason LC 703 exists.

---

## 2. Kth Largest In A Stream (LC 703)

**Problem ([LC 703 Kth Largest Element in a Stream](https://leetcode.com/problems/kth-largest-element-in-a-stream/)):** build the class from `k` and an initial array. `add(val)` returns the current kth largest.

```text
Input:  k = 3, nums = [4,5,8,2]
        add(3), add(5), add(10), add(9), add(4)
Output: 4, 5, 5, 8, 8
```

```go
func Constructor(k int, nums []int) KthLargest {
	kl := KthLargest{k: k, h: &MinHeap{}}
	for _, v := range nums {
		kl.Add(v)
	}
	return kl
}

func (kl *KthLargest) Add(val int) int {
	heap.Push(kl.h, val)
	if kl.h.Len() > kl.k {
		heap.Pop(kl.h)
	}
	return (*kl.h)[0]
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Constructor | push every initial value, trim only in `Add` | `k = 1`, `nums = [0,0]`, `add(0)`, `add(1)` | `0, 1` | `0, 0` |
| 2 | Constructor | trim while pushing the initial values | none up to `n = 3` | safe | safe |

**Fork 1.** The invariant is "the heap has at most `k` values". The constructor is a second place that can break it. With `nums = [0,0]` and `k = 1`, the heap starts with two values. Each `Add` pushes one and pops one, so the size stays at two and the root is the second largest. Routing the initial values through `Add` (fork 2) keeps one code path and one invariant.

---

## 3. Median Of A Stream (LC 295)

**Problem ([LC 295 Find Median from Data Stream](https://leetcode.com/problems/find-median-from-data-stream/)):** support `AddNum` and `FindMedian`.

```text
addNum(1), addNum(2), findMedian() → 1.5
addNum(3), findMedian()            → 2.0
```

```go
func (mf *MedianFinder) AddNum(num int) {
	heap.Push(&mf.lo, num)
	if mf.hi.Len() > 0 && mf.lo[0] > mf.hi[0] {
		heap.Push(&mf.hi, heap.Pop(&mf.lo))
	}
	if mf.lo.Len() > mf.hi.Len()+1 {
		heap.Push(&mf.hi, heap.Pop(&mf.lo))
	}
	if mf.hi.Len() > mf.lo.Len() {
		heap.Push(&mf.lo, heap.Pop(&mf.hi))
	}
}

func (mf *MedianFinder) FindMedian() float64 {
	if mf.lo.Len() > mf.hi.Len() {
		return float64(mf.lo[0])
	}
	return float64(mf.lo[0]+mf.hi[0]) / 2.0
}
```

`lo` is a max-heap of the smaller half, `hi` a min-heap of the larger half. The code keeps two facts true: every value in `lo` is at most every value in `hi`, and `len(lo)` is `len(hi)` or `len(hi)+1`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Order | drop the `lo[0] > hi[0]` check | add `-2,-2,-1` | `-2` | `-1` |
| 2 | Size | drop the `lo > hi+1` move | add `-2,-1` | `-1.5` | `-1` |
| 3 | Size | drop the `hi > lo` move | add `-2,-1,0` | `-1` | `-1.5` |
| 4 | Size | keep only the order check | add `-2,-1` | `-1.5` | `-1` |
| 5 | Route | send `num` to `lo` if `num <= lo[0]`, else to `hi`, then rebalance sizes | none up to 5 adds | safe | safe |
| 6 | Average | integer division | add `-2,-1` | `-1.5` | `-1` |
| 7 | Average | 32-bit sum | add `2147483647` twice | `2147483647` | `-1` |

**Fork 1.** The push into `lo` can land above `hi`'s root. After `-2,-2` the heaps are `lo=[-2]`, `hi=[-2]`. Adding `-1` puts it into `lo`, so the lower half now holds the largest value. The sizes are fine and the median is `-1`, but the sorted stream is `-2,-2,-1`. The size rules say how many values each half has. Only the order check says which ones.

**Fork 2 and 3.** The three `if` statements fix three different breaks. Starting from sizes `(h, h)` or `(h+1, h)`:

| Start (`lo`, `hi`) | After push into `lo` | After order move | Needs |
|---|---|---|---|
| `(h+1, h)` | `(h+2, h)` | `(h+1, h+1)` or unchanged `(h+2, h)` | size move `lo > hi+1` if the order check did not fire |
| `(h, h)` | `(h+1, h)` | `(h, h+1)` if the order check fired | size move `hi > lo` |

Each size move is reachable, so none can be dropped. A shorter version routes the value to the right heap first (fork 5), which makes the order check unnecessary. The size moves stay.

**Fork 4.** Without any size move, `lo` takes every value that does not cross the middle. After `-2,-1`, `lo` has two values and `hi` is empty. `FindMedian` sees `lo` longer and returns its root `-1`.

**Fork 6.** The two halves hold integers but the median of an even count is a half. In Go, `(a+b)/2` on `int` truncates toward zero, so `(-2 + -1)/2` is `-1`.

**Fork 7.** In Go the `int` is 64 bits and `lo[0] + hi[0]` cannot overflow for 32-bit inputs. In Java or C++ with `int`, `2147483647 + 2147483647` wraps to `-2`, and the median prints as `-1`. Add as `long`, or compute `lo + (hi - lo)/2` as a double.

---

## 4. Merge K Sorted Lists (LC 23)

**Problem ([LC 23 Merge k Sorted Lists](https://leetcode.com/problems/merge-k-sorted-lists/)):** merge `k` sorted linked lists into one sorted list.

```text
Input:  lists = [[1,4,5],[1,3,4],[2,6]]
Output: [1,1,2,3,4,4,5,6]
```

```go
func mergeKLists(lists []*ListNode) *ListNode {
	h := &ListCursorHeap{}
	for i, node := range lists {
		if node != nil {
			heap.Push(h, ListCursor{value: node.Val, list: i, node: node})
		}
	}
	dummy := &ListNode{}
	tail := dummy
	for h.Len() > 0 {
		cur := heap.Pop(h).(ListCursor)
		tail.Next = cur.node
		tail = tail.Next
		if cur.node.Next != nil {
			next := cur.node.Next
			heap.Push(h, ListCursor{value: next.Val, list: cur.list, node: next})
		}
	}
	return dummy.Next
}
```

Argument: each list is sorted, so the smallest unmerged value overall is the head of some list. The heap holds one head per list. Popping the root is the next output value, and pushing the successor from the same list restores one head per list.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Start | push a cursor for a nil head | `[[]]` | `[]` | panic |
| 2 | Advance | push `cur.node.Next` without a nil check | `[[0]]` | `[0]` | panic |
| 3 | Advance | never push the successor | `[[1],[0,0]]` | `[0,0,1]` | `[0,1]` |
| 4 | Ties | `Less` breaks ties by list index | none up to `k = 3` | safe | safe |
| 5 | Ties | `Less` uses `<=` | none up to `k = 3` | safe | safe |

**Fork 1 and 2.** A cursor is a pointer plus a cached value, so building one reads `node.Val`. Both the initial pushes and the successor push need a nil guard. Empty input lists are a normal LeetCode case (`[]` and `[[]]`).

**Fork 3.** Without the successor push the heap drains after one value per list. `[[1],[0,0]]` outputs `0` from the second list and `1` from the first, and the second `0` is never seen.

**Fork 4 and 5.** The output is a list of values, and equal values are interchangeable, so the heap does not need a tie-break. The list index in `ListCursorHeap.Less` is only useful when the nodes carry other data and equal keys must keep their list order. `Less` with `<=` is not a strict ordering, and the checker found no wrong output with it. Prefer `<` so equal entries do not swap.

---

## 5. Task Scheduler (LC 621)

**Problem ([LC 621 Task Scheduler](https://leetcode.com/problems/task-scheduler/)):** the same task type must be separated by at least `n` slots. Return the minimum number of slots, idle slots included.

```text
Input:  tasks = ["A","A","A","B","B","B"], n = 2
Output: 8        (A B idle A B idle A B)
```

```go
func leastInterval(tasks []byte, n int) int {
	// h: max-heap of remaining counts for tasks that may run now
	// cooldown: FIFO of {remainingCount, availableAt}
	time := 0
	for h.Len() > 0 || len(cooldown) > 0 {
		time++
		if len(cooldown) > 0 && cooldown[0][1] == time {
			heap.Push(h, cooldown[0][0])
			cooldown = cooldown[1:]
		}
		if h.Len() > 0 {
			remaining := heap.Pop(h).(int) - 1
			if remaining > 0 {
				cooldown = append(cooldown, [2]int{remaining, time + n + 1})
			}
		}
	}
	return time
}
```

Argument: a task run at slot `t` may run again at slot `t+n+1`. At each slot, run the eligible type with the most remaining copies. The type with the most copies is the one that will otherwise create the most idle time at the end.

The checker is a breadth-first search over (remaining counts, cooldown left per type) for up to 6 tasks of types `A`, `B`, `C` and `n` from 0 to 3.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Direction | min-heap, run the rarest type first | `"AAB"`, `n = 1` | `3` | `4` |
| 2 | Cooldown | available at `time + n` | `"AA"`, `n = 1` | `3` | `2` |
| 3 | Stop | loop `while h.Len() > 0` | `"AA"`, `n = 1` | `3` | `1` |
| 4 | Release | release with a `for` loop instead of `if` | none | safe | safe |
| 5 | Pick | run the first eligible letter, no heap | `"ABB"`, `n = 1` | `3` | `4` |
| 6 | Formula | `(maxFreq-1)*(n+1) + 1` | `"AABB"`, `n = 2` | `5` | `4` |
| 7 | Formula | drop the `max(len(tasks), ...)` | `"AAB"`, `n = 0` | `3` | `2` |

**Fork 1.** `"AAB"`, `n = 1`. The rare type `B` runs first, then `A` at slot 2, then the second `A` must wait until slot 4: `B A _ A`, 4 slots. Running the frequent type first gives `A B A`, 3 slots. The type with the most copies has the longest chain of cooldowns, so it must start early.

**Fork 2.** A task run at slot `t` blocks slots `t+1` through `t+n`, and is free at `t+n+1`. Using `time + n` frees it one slot early. With `"AA"` and `n = 1`, the second `A` would run at slot 2, directly after the first.

**Fork 3.** Stopping when the heap is empty drops tasks that are still cooling down. After the first `A`, the heap is empty but one `A` is in the cooldown queue, and the answer is `1`. The loop must run until both containers are empty.

**Fork 4.** At most one type enters the cooldown queue per slot, and all of them wait the same `n+1` slots. So at most one type leaves per slot, and `if` is enough.

**Fork 5.** Order by letter rather than count is the min-heap mistake in disguise. `"ABB"`, `n = 1`: it runs `A`, `B`, then `B` has to wait one slot, giving `A B _ B`. Running `B A B` takes 3.

**Fork 6 and 7.** The closed form is `max(len(tasks), (maxFreq-1)*(n+1) + numMaxFreq)`. The first part is the frame of the most frequent type: `maxFreq-1` full rows of length `n+1`, plus a last row holding every type that ties for the maximum. `"AABB"`, `n = 2`: the frame is `A B _ A B`, so 5, not 4. The `len(tasks)` term covers the case where the idle slots are all filled and the slot count is the task count. With `n = 0` the frame has no gaps and the frame count is below `len(tasks)`.

---

## 6. Network Delay Time (LC 743)

**Problem ([LC 743 Network Delay Time](https://leetcode.com/problems/network-delay-time/)):** a signal starts at node `k`. Return the time until all `n` nodes receive it, or `-1`.

```text
Input:  times = [[2,1,1],[2,3,1],[3,4,1]], n = 4, k = 2
Output: 2
```

```go
h := &StateHeap{{node: k, dist: 0}}
for h.Len() > 0 {
	cur := heap.Pop(h).(State)
	if cur.dist != dist[cur.node] {
		continue
	}
	for _, edge := range graph[cur.node] {
		nextDist := cur.dist + edge.weight
		if nextDist < dist[edge.to] {
			dist[edge.to] = nextDist
			heap.Push(h, State{node: edge.to, dist: nextDist})
		}
	}
}
// answer: the largest dist[1..n], or -1 if any dist is inf
```

Argument: with non-negative weights, the unsettled node with the smallest known distance cannot be improved later, because any other route to it starts with a node that is at least as far. Popping it settles it.

The checker uses Bellman-Ford on every 3-node graph with weights 1 to 3 (4096 graphs, every source).

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Stale | no `cur.dist != dist[node]` check | none | safe | safe |
| 2 | Final | mark a node final when it is pushed | `1→2 (1)`, `1→3 (3)`, `2→3 (1)`, `k = 1` | `2` | `3` |
| 3 | Final | mark a node final when it is popped | none | safe | safe |
| 4 | Order | FIFO queue, no heap | same as fork 2 | `2` | `3` |
| 5 | Order | max-heap | none | safe | safe |
| 6 | Answer | `dist[n]` instead of the maximum | `1→3 (1)`, `1→2 (2)`, `k = 1`, `n = 3` | `2` | `1` |
| 7 | Answer | skip unreachable nodes | `n = 3`, no edges, `k = 1` | `-1` | `0` |
| 8 | Index | `dist` of length `n` for 1-indexed nodes | `n = 3`, no edges, `k = 3` | `-1` | panic |
| 9 | Weights | negative weights, mark final when popped | `4→1 (-2)`, `2→1 (2)`, `2→4 (2)`, `1→3 (2)`, `k = 2`, `n = 4` | `2` | `4` |
| 10 | Weights | negative weights, stale check, no final mark | none (no negative cycle) | safe | safe |

**Fork 1.** An outdated entry has a distance larger than the stored one. Every relaxation it tries fails the `nextDist < dist` test. Skipping it saves the edge scan, and the answer is the same.

**Fork 2.** The first time a node is pushed is not its best distance. In the table's input, node 3 is pushed at `3` from the source. Node 2 is popped at `1` and could give node 3 a distance of `2`, but node 3 is already marked, so the better route is dropped. Distances are final only when the node is the smallest in the heap.

**Fork 3.** Marking at pop is the textbook form. The `dist` comparison in the stale check is the same statement as `visited[node]`, since an entry is current exactly when it matches `dist`.

**Fork 4.** A queue explores by number of edges, not by total weight. A shortest path in edges is not a shortest path in weights, and the first visit fixes a distance (the same failure as fork 2).

**Fork 5.** A max-heap returns the right answer here, because the code re-relaxes: a node popped with a longer path is later improved and pushed again. It does the wrong work. In the fork 2 graph, node 3 is popped at `3`, then node 2 improves it to `2`, and node 3 is expanded twice. With a min-heap each node is expanded once. A max-heap leaves correctness to the relaxation check and loses the settling argument that makes the algorithm fast.

**Fork 6 and 7.** The answer is the time the last node receives the signal, which is a maximum. `dist[n]` is one node's time. The unreachable test must cover all nodes and return `-1`; skipping the `inf` entries returns the maximum over reachable nodes only.

**Fork 8.** Nodes are numbered from 1, so `dist` and `graph` need `n+1` slots. With `k = n` the first write is out of range.

**Fork 9 and 10.** The settling argument needs non-negative weights, which LeetCode guarantees. With a negative edge, a node popped early can be improved later through a negative edge from a node that pops after it. In the table's input, node 1 is popped at `2` and relaxes node 3 to `4`. Node 4, also at `2`, then reaches node 1 at `0`, but node 1 is final and is never expanded again. The stale-check version has no final mark. It re-pushes node 1 at `0` and re-expands it, so it is correct for any graph without a negative cycle. It can expand a node many times, and a negative cycle reachable from `k` never ends.

---

## 7. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| To keep the `k` largest values, evict the smallest. The heap direction is opposite to the values you keep. | LC 215 f1, f4, f10 |
| A cap of `k` keeps `k` values only if you evict at `Len() > k`. | LC 215 f2 |
| A fill value that avoids the empty-heap branch must be outside the input domain, and negatives are inside it. | LC 215 f6 to f7 |
| Equal values are interchangeable in a heap of values. Tie-break rules matter only when entries carry other data. | LC 215 f8 to f9, LC 23 f4 to f5 |
| Every code path that fills the heap must keep the size invariant, including the constructor. | LC 703 f1 |
| Two heaps need an order rule and a size rule. Each rule is separate and each can break alone. | LC 295 f1 to f4 |
| The median of an even count is a half. Divide as a float, and add as a wider type outside Go. | LC 295 f6 to f7 |
| A cursor heap needs a nil guard at both pushes, and needs the successor push to keep one cursor per list. | LC 23 f1 to f3 |
| For a greedy eligible-set loop, run until the heap and the waiting queue are both empty. | LC 621 f3 |
| Heap direction is a greedy choice. Test it on a case where the other direction produces idle time. | LC 621 f1, f5 |
| A cooldown of `n` slots frees the task at `t+n+1`. | LC 621 f2 |
| A node is final when it is popped, not when it is pushed. | LC 743 f2 to f3 |
| Lazy deletion skips entries whose stored key no longer matches the current key. Skipping is an optimization. Correctness comes from the relaxation test. | LC 743 f1, f10 |
| The settling argument needs non-negative weights. Re-relaxing with no final mark works with negative edges and fails on a negative cycle. | LC 743 f9 to f10 |

> [!TIP]
> After writing any heap solution, run three inputs: one element, all elements equal, and all elements negative. They hit the fill value, the tie rule and the eviction bound.

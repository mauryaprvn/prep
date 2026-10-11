# Decision Archaeology: Backtracking

Companion to `markdown/dsa/recursive-patterns.md`, Seed B (choose, explore, unchoose) and variations B1 to B4. That note builds Subsets, Combinations, Combination Sum, Subsets II, Permutations and the loop-over-the-cut form one tweak at a time. This note plays the candidate deriving each one cold: the first version that looks like a fair reading of the template, the verified input that breaks it, and what remains. Same method as `decision-archaeology-linked-list.md`, `decision-archaeology-trie.md` and `decision-archaeology.md`; same shared catalog in `pitfall-patterns.md`.

Every wrong variant was written in Go and compared with a brute-force enumerator (bit masks for subsets, all index orders for permutations, all cut masks for partitions) on every input of length 0 to 4 over small values. The inputs shown are the smallest that fail.

Backtracking bugs rarely crash. The wrong code returns a list that looks plausible: one subset too few, one pair twice, a permutation set that is the right size with the wrong members. Only a count or a diff against brute force exposes it. Each bug sits in one of four places: what is stored when a result is emitted, what is passed to the recursive call, which siblings a loop skips, and which state is restored after the call.

## 0. How Each Dissection Works

For every problem:

1. State it with its link and sample, and name the variation of `recursive-patterns.md` it uses.
2. Write the version that reads as the natural tweak, and say why it tempts.
3. Break it with the smallest failing input, the wrong output and the true output.
4. Repeat until the accepted code is the only version left.
5. Record the forks that were tested and are free (both choices correct).
6. Tag the reusable pattern against `pitfall-patterns.md`.

Notation: results are written `[1 2]`; `[]` is the empty list.

---

## Beat 1: Emit, Recurse, Restore

**Problem ([LC 78 Subsets](https://leetcode.com/problems/subsets/)):** return every subset of a list of distinct integers.

```text
Input:  nums = [1,2,3]
Output: [[],[1],[1,2],[1,2,3],[1,3],[2],[2,3],[3]]
```

Accepted code (B1 loop form, emit on entry to every frame):

```go
func subsets(nums []int) [][]int {
	var out [][]int
	var cur []int
	var dfs func(start int)
	dfs = func(start int) {
		out = append(out, append([]int(nil), cur...)) // snapshot
		for i := start; i < len(nums); i++ {
			cur = append(cur, nums[i])
			dfs(i + 1)
			cur = cur[:len(cur)-1]
		}
	}
	dfs(0)
	return out
}
```

Four lines carry the correctness. Each has an obvious replacement.

### Attempt 1: `out = append(out, cur)`

It reads as "record the current subset". It compiles, and it passes any test that has one or two elements.

| Input | Output of the variant | True output |
|---|---|---|
| `[1,2]` | `[] [1] [2 2] [2]` | `[] [1] [1 2] [2]` |
| `[1,2,3]` | `[] [1] [1 2] [3 3 3] [3 3] [3] [3 3] [3]` | the 8 subsets above |

`out` holds slice headers, and each header points at the array `cur` is still writing into. Go's `append` reallocates when capacity runs out (1, 2, then 4), so the first entries own separate arrays and look right. Entries 4 to 8 are windows onto one array that the walker keeps overwriting, so they show its final contents.

> [!WARNING]
> The bug depends on slice capacity. A small hand test can pass while the real input fails. Copy at the emit site, always: `append([]int(nil), cur...)`.

### Attempt 2: drop the undo (`cur = cur[:len(cur)-1]`)

The recursive call "already returned", so the line feels like cleanup.

`[1,2]` gives `[] [1] [1 2] [1 2 2]` (4 entries, but `[2]` is missing and `[1 2 2]` is not a subset). After `dfs(1)` returns, `cur` is still `[1 2]`. The next iteration appends `2` to that. On `[1,2,3]` the variant returns 8 entries up to length 7: `[1 2 3 3 2 3 3]` is one of them. The count is right and the content is wrong, so a length check alone would pass it.

The invariant from `recursive-patterns.md` is `cur == path from the root to the walker`. Without the pop, the walker moves up and `cur` stays down.

### Attempt 3: pass `dfs(start + 1)` instead of `dfs(i + 1)`

`start` is the name in scope that feels like "the next position".

`[1,2]` gives `[] [1] [1 2] [2] [2 2]`: five entries where four exist. After picking `nums[1]` in the root frame, the child frame has `start = 1`, so it can pick `nums[1]` again. On `[1,2,3]` it returns 16 entries, with `[3 3 3]` among them.

The argument is the rule for what the next frame may pick. `i + 1` means "strictly after what I just took". `start + 1` means "after where this loop began", which allows reuse of anything the loop has already passed.

### Attempt 4: emit only at the end (`if start == len(nums)`)

Carried over from Permutations, where a result exists only when it is full. In Subsets every prefix is a result.

`[1,2]` gives `[1 2] [2]`. A frame reaches `start == len(nums)` only along a path whose last pick is the last index, so only subsets containing the last element are emitted. Subsets of `[1]` give `[[1]]` and lose `[]`.

### Free forks

- Binary form (include or exclude `nums[i]` at depth `i`) and loop form return the same set, in a different order. Verified on all 16 inputs.

**Patterns surfaced:** a new one, **P62**: a shared mutable buffer needs a snapshot at the emit site and a restore after the call. Both are invisible on the first small test.

---

## Beat 2: How Far The Loop May Run

**Problem ([LC 77 Combinations](https://leetcode.com/problems/combinations/)):** all `k`-element combinations of `1..n`.

```text
Input:  n = 4, k = 2
Output: [[1,2],[1,3],[1,4],[2,3],[2,4],[3,4]]
```

Accepted bound, from B2: after `len(cur)` picks, `k - len(cur)` slots remain, and the last of them must hold a value `<= n`, so the loop starts at most at `n - (k - len(cur)) + 1`.

```go
for i := start; i <= n-(k-len(cur))+1; i++ {
```

### Attempt 1: bound one too small, `n - (k - len(cur))`

Derived by thinking "leave room for the remaining slots" and forgetting that the current pick uses one of them.

`n=1, k=1` gives `[]`; the true answer is `[[1]]`. On `n=4, k=2` it returns `[1 2] [1 3] [2 3]` and loses every pair that ends in `4`. The last element can never be chosen.

### Attempt 2: bound one too large, `n - (k - len(cur)) + 2`

`n=1, k=1` gives `[[1] [2]]`. The loop is allowed to start at `n + 1`, and a value outside `1..n` goes into a result. The leaf check `len(cur) == k` does not look at values, so nothing rejects it.

### Attempt 3: no bound, `i <= n`

Correct. The branches that cannot be filled just end without emitting. The cost is the size of the tree:

| `n, k` | frames with bound | frames with `i <= n` |
|---|---|---|
| `6, 3` | 35 | 42 |
| `20, 18` | 1,330 | 1,048,555 |

The bound is an optimisation, so a wrong bound is a correctness bug introduced for performance. When a pruning line is in doubt, delete it and the answer must still be right.

### Attempt 4: loop from `1` each time

Treating "who fills the next slot" as an independent choice for every slot. `n=3, k=2` gives all 9 ordered pairs including `[1 1]`, `[2 1]`, `[3 3]`. The `start` parameter is what makes the picks strictly increasing and turns tuples into sets.

### Edge cases

`k = 0` returns `[[]]` (one empty combination), not `[]`. With `len(cur) == k` checked on entry this needs no special case; verified for `n` up to 6.

**Patterns surfaced:** **P63**, a pruning bound is derived, not guessed. Check it at `n = k` and `k = 1`, where a bound off by one in either direction changes the output.

---

## Beat 3: What The Next Call May Reuse

**Problem ([LC 39 Combination Sum](https://leetcode.com/problems/combination-sum/)):** distinct positive candidates, each usable any number of times; return all combinations summing to `target`.

```text
Input:  candidates = [2,3,6,7], target = 7
Output: [[2,2,3],[7]]
```

What we change from Beat 2: the recursive call passes `i` instead of `i + 1`, and `target - c[i]` replaces the length check.

```go
sort.Ints(c)
var dfs func(start, rem int)
dfs = func(start, rem int) {
	if rem == 0 {
		out = append(out, append([]int(nil), cur...))
		return
	}
	for i := start; i < len(c); i++ {
		if c[i] > rem {
			break
		}
		cur = append(cur, c[i])
		dfs(i, rem-c[i])
		cur = cur[:len(cur)-1]
	}
}
```

The argument to the child call is the whole family rule:

| Argument | Rule it encodes | Problem |
|---|---|---|
| `i + 1` | each element once, increasing | Combinations, Subsets |
| `i` | an element may repeat, still non-decreasing | Combination Sum |
| `0` (or no `start`) | any element in any slot | ordered sequences (Combination Sum IV) |

### Attempt 1: keep `i + 1` from Beat 2

`[2]`, target `4` gives `[]`; true answer `[[2 2]]`. The sample `[2,3,6,7]`, `7` gives `[[7]]` and loses `[2 2 3]`.

### Attempt 2: restart at `0`

"Any candidate can go in any slot, so loop over all of them." `[2,3]`, target `5` gives `[[2 3] [3 2]]`. The same multiset appears once per ordering. `start` is what imposes a canonical order (non-decreasing indexes), so each multiset has exactly one path.

### Attempt 3: `break` without sorting

`break` is justified by "every later candidate is larger, so none fit". That needs sorted input. `[3,2]`, target `2` gives `[]`; the true answer is `[[2]]`. At `i = 0`, `3 > 2` and the loop stops before it reaches `2`.

Replacing `break` with `continue` removes the need to sort. Verified correct on all inputs, so the sort exists only to allow `break`.

### Attempt 4: allow zero or negative candidates

The constraints say `2 <= c[i] <= 40`. Nothing in the code checks them. A candidate `0` makes `dfs(i, rem - 0)` call itself with the same arguments forever. A negative candidate lets `rem` grow, and the loop can always pick it again. In both cases the tree is infinite and the program ends in a stack overflow. Termination depends on every pick shrinking `rem`, which holds only for positive values. This is the same fact that makes `c[i] > rem` a valid stop.

### Free forks

- `continue` or `break` on `c[i] > rem` (with sorting for `break`).
- Pruning `c[i] > rem` at all: without it the code needs a `rem < 0` base case, and the answer is the same with a larger tree.

**Patterns surfaced:** a reuse of **P6** (domain assumption creep): the recursion terminates only because of a constraint stated in the problem, not in the code.

---

## Beat 4: Duplicates In The Input

**Problem ([LC 90 Subsets II](https://leetcode.com/problems/subsets-ii/)):** the input may repeat values; return unique subsets.

```text
Input:  nums = [1,2,2]
Output: [[],[1],[1,2],[1,2,2],[2],[2,2]]
```

**Problem ([LC 40 Combination Sum II](https://leetcode.com/problems/combination-sum-ii/)):** each candidate once, candidates may repeat.

```text
Input:  candidates = [10,1,2,7,6,1,5], target = 8
Output: [[1,1,6],[1,2,5],[1,7],[2,6]]
```

What we change from Beat 1: sort first, and add a skip at the top of the loop body.

```diff
+ sort.Ints(nums)
  for i := start; i < len(nums); i++ {
+     if i > start && nums[i] == nums[i-1] {
+         continue
+     }
      cur = append(cur, nums[i])
```

All variants below were checked with Subsets II on every array of length up to 4 over `{1,2,3}`.

| Variant | Smallest failing input | Output | True output |
|---|---|---|---|
| no skip | `[1,1]` | `[] [1] [1 1] [1]` | `[] [1] [1 1]` |
| `i > 0` instead of `i > start` | `[1,1]` | `[] [1]` | `[] [1] [1 1]` |
| skip, but no sort | `[1,2,1]` | 8 entries with `[1]` and `[1 2]` twice | 6 |
| sorted, `i > start` | none | matches | |

### Why `i > 0` is wrong

`i > 0 && nums[i] == nums[i-1]` skips every element equal to its left neighbour, in every frame. In `[1,1]` the second `1` is the first (and only) choice of the frame for `start = 1`, so it must be allowed. `i > start` means "an earlier sibling in this same loop already had this value". Only then is the subtree a repeat.

Combination Sum II shows it with numbers. On `[10,1,2,7,6,1,5]`, target `8`, the `i > start` rule returns four combinations. The `i > 0` rule returns `[1 2 5] [1 7] [2 6]` and loses `[1 1 6]`. With no skip at all it returns `[1 2 5]` and `[1 7]` twice each.

### Why sorting is needed

The skip compares to the left neighbour, so equal values must be adjacent. On unsorted `[4,4,4,1,4]` the skip with `i > start` returns 16 subsets; the true count is 10 distinct ones.

### Reusing Beat 3's `i` in Combination Sum II

Each candidate is single-use here, so the call is `dfs(i + 1, ...)`. With `i`, `[5]`, target `10` returns `[[5 5]]`; the true answer is `[]`.

### Free forks

- `break` or `continue` on `c[i] > rem` (sorted input).
- Dedupe at the end with a set of stringified results: correct, and it builds duplicates just to throw them away.

**Patterns surfaced:** **P64**, a dedupe rule must compare siblings (same loop, same depth), not any adjacent equal pair, and it needs the order that makes equal values adjacent.

---

## Beat 5: Order Matters

**Problem ([LC 46 Permutations](https://leetcode.com/problems/permutations/)):** all orderings of distinct integers.

```text
Input:  nums = [1,2,3]
Output: [[1,2,3],[1,3,2],[2,1,3],[2,3,1],[3,1,2],[3,2,1]]
```

What we change from Beat 2: each slot may take any element not yet used, so `start` is replaced by a `used` array.

```go
for i := range nums {
	if used[i] {
		continue
	}
	used[i] = true
	cur = append(cur, nums[i])
	dfs()
	cur = cur[:len(cur)-1]
	used[i] = false
}
```

### Attempt 1: set `used[i] = true` and never reset it

The slice is popped, so the flag feels redundant. `[1,2,3]` returns `[[1 2 3]]`. After the first leaf every index stays marked, and no other branch can pick anything.

`cur` and `used` are two pieces of shared state. Each needs its own undo.

### Attempt 2: keep `start` and drop `used`

Carried over from Combinations. `[1,2,3]` returns `[[1 2 3]]`. A later slot can only pick indexes after the previous pick, so only the sorted order exists. `start` is what turns tuples into sets, and Permutations wants tuples.

### Attempt 3: swap-based, without swapping back

The in-place variant swaps `a[k]` and `a[i]`, recurses on `k + 1`, then swaps back.

| Variant | `[1,2,3]` |
|---|---|
| swap, recurse, swap back | the 6 permutations |
| swap, recurse, no swap back | `[1 2 3] [1 3 2] [3 1 2] [3 2 1] [1 2 3] [1 3 2]` |

The second result has the right length and repeats `[1 2 3]` and `[1 3 2]`. The array after the first branch is not the array the next sibling expects. The swap-back is the undo.

### Free forks

- `used[]` and in-place swap return the same set (compared on all 16 distinct-value inputs of length up to 4).

**Patterns surfaced:** **P62** again (every shared structure needs its own undo), with `used[]` or the array order as the second structure.

---

## Beat 6: Permutations With Duplicates

**Problem ([LC 47 Permutations II](https://leetcode.com/problems/permutations-ii/)):** the input may repeat values; return unique permutations.

```text
Input:  nums = [1,1,2]
Output: [[1,1,2],[1,2,1],[2,1,1]]
```

What we change from Beat 5: sort, and skip a value equal to its left neighbour when that neighbour is not currently in use.

```diff
  for i := range nums {
      if used[i] {
          continue
      }
+     if i > 0 && nums[i] == nums[i-1] && !used[i-1] {
+         continue
+     }
```

All checked on every array of length up to 4 over `{1,2,3}` against the set of distinct permutations.

| Variant | Smallest failing input | Output | True output |
|---|---|---|---|
| no dedupe | `[1,1]` | `[1 1]` twice | `[1 1]` |
| `nums[i] == nums[i-1]`, no `used` check | `[1,1]` | nothing (`[1,1,2]` also gives `[]`) | `[1 1]` |
| unsorted, with `!used[i-1]` | `[1,2,1]` | 6 entries, each distinct permutation twice | 3 |
| sorted, `!used[i-1]` | none | | |
| sorted, `used[i-1]` | none | | |

### Reading `!used[i-1]`

Equal values are adjacent after sorting. If `nums[i-1]` equals `nums[i]` and `used[i-1]` is false, then `nums[i-1]` is not an ancestor on the current path, so it was an earlier sibling in this loop and already owns this subtree. Skip `i`. If `used[i-1]` is true, `nums[i-1]` is an ancestor, and using `nums[i]` now is the second copy of the pair. That path is needed.

Dropping the `used` check skips the second copy always, so the pair `[1 1]` can never be built, and `[1,1,2]` returns no permutations at all.

### The opposite condition is also correct

`used[i-1]` instead of `!used[i-1]` returned the right set on all 121 inputs. It forces equal values to be used in reverse index order. The difference is cost, counted as recursive calls on `[1,1,1,1,1,2]`:

| Condition | Calls |
|---|---|
| `!used[i-1]` | 27 |
| `used[i-1]` | 319 |

The second form builds branches that it only discovers to be repeats at the leaves. Both are correct; the first prunes at the sibling level.

**Patterns surfaced:** **P64** with a second form: the sibling test is `!used[i-1]` in a `used[]` loop and `i > start` in a `start` loop. Both mean "an earlier sibling in this loop had this value".

---

## Beat 7: Loop Over The Cut

**Problem ([LC 131 Palindrome Partitioning](https://leetcode.com/problems/palindrome-partitioning/)):** split a string into palindromic pieces.

```text
Input:  s = "aab"
Output: [["a","a","b"],["aa","b"]]
```

The loop variable is the end of the next piece, so each iteration picks `s[start:end]` and recurses on `end`.

```go
for end := start + 1; end <= len(s); end++ {
	if !isPal(s[start:end]) {
		continue
	}
	cur = append(cur, s[start:end])
	dfs(end)
	cur = cur[:len(cur)-1]
}
```

### Attempt 1: test palindromes only at the leaf

Checked on `"ab"`: the variant with no per-piece test returns `[[a b] [ab]]`. `"ab"` is not a palindrome. Checking all pieces at the leaf is correct but builds every partition (2^(n-1)) first. Checking each piece before recursing prunes the tree.

### Attempt 2: `dfs(start + 1)` instead of `dfs(end)`

Written from habit (Beat 1's mistake). `"aab"` returns `[[a a b] [aa a b]]`; the true answer is `[[a a b] [aa b]]`. After the piece `"aa"`, the next frame starts at index 1 and reads `a` again. The argument must be the first index not yet covered, which is `end`.

**Patterns surfaced:** a variant of **P62**, the argument passed down encodes "what is already consumed".

---

## Recall Sheet

```text
Emit            copy the buffer at the emit site: append([]T(nil), cur...)
Restore         one undo per shared structure: cur, used[], swapped array
Next argument   i+1 each element once | i reuse allowed | end after the piece | none for orderings
Loop bound      derive it from slots remaining; check n = k and k = 1
Dedupe          sort first; skip a sibling equal to its left neighbour
                  start loop:  i > start && v[i] == v[i-1]
                  used loop:   i > 0 && v[i] == v[i-1] && !used[i-1]
Pruning         delete it mentally: the answer must stay right, only the tree grows
Termination     check which constraint makes rem shrink (positive candidates)
```

Free forks to remember when challenged:

| Problem | Free choice (verified both ways) | Load-bearing choice |
|---|---|---|
| LC 78 | binary include/exclude or loop form | snapshot at emit, pop after the call, `dfs(i + 1)` |
| LC 77 | tight loop bound or `i <= n` (cost only) | any bound that is not exactly `n-(k-len)+1` |
| LC 39 | `break` (sorted) or `continue` | `dfs(i)`, not `i + 1` and not `0`; positive candidates |
| LC 90 / 40 | `continue` or `break` on overflow | `i > start`, and sorting first |
| LC 46 | `used[]` or swap | reset `used[i]`, swap back |
| LC 47 | `!used[i-1]` or `used[i-1]` (27 vs 319 calls) | sort, and a `used` test in the skip |
| LC 131 | check at each piece (prunes) or at the leaf | `dfs(end)` |

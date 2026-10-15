# Decision Archaeology: Backtracking

Companion to `markdown/dsa/recursive-patterns.md` (Seed B and variations B1 to B4, B7). That note builds choose, explore, unchoose and then adds one knob at a time: loop start, duplicate skip, `used[]`, cut positions. This note plays the candidate who has to pick each knob cold. Each wrong choice has the smallest verified input that breaks it and the wrong output it produces.

| # | Problem | Choices that were tested |
|---|---|---|
| 1 | Subsets (LC 78) | loop start, recursion argument, copy on record, undo, where to record |
| 2 | Subsets II (LC 90) | sort, skip condition, `continue` vs `return`, value signs |
| 3 | Combination Sum (LC 39) | reuse, loop start, prune on unsorted input, candidate signs and duplicates |
| 4 | Combination Sum II (LC 40) | skip condition, prune, negative target, stop at zero remainder |
| 5 | Permutations II (LC 47) | `used` by index or value, skip flag direction, swap-based variant |
| 6 | Palindrome Partitioning (LC 131) | greedy cut |
| 7 | N-Queens (LC 51) | attack keys, index range |

Every counterexample was run in Go against a brute-force checker over all arrays up to length 4 or 5 on a small alphabet. Outputs are the real ones. `NONTERMINATING` means the recursion passed 3000 calls. Results are compared as sets of sorted combinations unless the order matters (permutations).

---

## Beat 1 — Subsets: What The Loop Start And The Recorded Slice Mean

### Subsets ([LC 78](https://leetcode.com/problems/subsets/))

Return every subset of distinct integers.

```text
Input:  nums = [1,2,3]
Output: [[],[1],[2],[1,2],[3],[1,3],[2,3],[1,2,3]]
```

Accepted solution, used as the baseline for the next three beats:

```go
func subsets(nums []int) [][]int {
	res := [][]int{}
	cur := []int{}
	var dfs func(start int)
	dfs = func(start int) {
		res = append(res, append([]int{}, cur...)) // every node is an answer
		for i := start; i < len(nums); i++ {
			cur = append(cur, nums[i])
			dfs(i + 1)
			cur = cur[:len(cur)-1]
		}
	}
	dfs(0)
	return res
}
```

**Attempt 1: loop from 0 and skip what is already in `cur`.** Permutations use this loop, so it is the first template a candidate has. It stops repeats within one path, so it terminates. Verified on `[1,2]`: `[[] [1] [1 2] [2] [2 1]]`. `[1,2]` and `[2,1]` are the same set. The loop start `start` is what makes order irrelevant: an element is only offered to positions after the last one chosen, so each set is built in one order.

**Attempt 2: recurse with `i` instead of `i+1`.** It looks like a harmless off-by-one. Verified: `[1]` is `NONTERMINATING`. `dfs(i)` offers the same element again at the next level, and nothing shrinks. This is the correct move for Combination Sum (Beat 3) and the wrong one here. The argument to the recursive call states whether an element may be reused.

**Attempt 3: record `cur` without copying.** `res = append(res, cur)` stores a slice header that points at the shared backing array. Verified on `[1,2,3]`: `[[] [1] [1 2] [3 3 3] [3 3] [3] [3 3] [3]]`. Later pushes and pops rewrite earlier "answers".

**Attempt 4: pass the path down with `append(cur, x)`, no shared `cur`, no copy on record.** It looks safe because nothing is mutated. Verified: `[1,2,3,4]` is correct. `[1,2,3,4,5]` stores `[1 2 3 5]` twice and loses `[1 2 3 4]`. A slice grows capacity 1, 2, 4. At length 3 with capacity 4, `append` writes in place, so the siblings `4` and `5` write the same slot. A test that stops at 4 elements never sees it.

**Attempt 5: forget the undo.** Verified on `[1,2]`: `[[] [1] [1 2] [1 2 2]]`. After `1` finishes, `cur` still holds `1 2`, and the next iteration appends `2` onto it.

**Attempt 6: record only when the loop has nothing left (`start == len(nums)`).** This is the leaf-only habit from permutations. Verified on `[1,2]`: `[[1 2] [2]]`. In the loop form a subset ends at any node, not at the last index. The sample answer has `2^n` entries and the nodes of the loop tree are exactly those subsets, so record on entry.

**Free choices:**

- Include or exclude binary recursion gives the same set of answers by argument (not run here). Only the order differs.
- Signs do not matter. Over `{-2,-1,0,3}` up to length 4, no failure. The code never compares values.

Patterns: P62 (copy at capture and undo at exit), P24 (undo on every exit), P21 (the argument `i+1` or `i` is the constraint).

---

## Beat 2 — Subsets II: Duplicates Need Order And A Same-Depth Test

### Subsets II ([LC 90](https://leetcode.com/problems/subsets-ii/))

Subsets of an array that may contain duplicates, without repeating a subset.

```text
Input:  nums = [1,2,2]
Output: [[],[1],[1,2],[1,2,2],[2],[2,2]]
```

**What we tweak:** Beat 1 treated array positions as distinct. The sample judges by values, so positions that hold equal values must not both start the same sibling subtree.

```diff
 for i := start; i < len(nums); i++ {
+	if i > start && nums[i] == nums[i-1] { continue }
 	cur = append(cur, nums[i])
```

preceded by `sort.Ints(nums)`.

**Attempt 1: no skip.** Verified on `[1,1]`: `[[1 1] [1] [1] []]`. Position 0 and position 1 each produce `[1]`.

**Attempt 2: skip on `i > 0` instead of `i > start`.** Both read as "the previous element is equal". Verified on `[1,1]`: `[[1] []]`; the subset `[1,1]` is lost. After choosing the first `1`, the next level starts at `i = 1`. `i > 0` is true and `nums[1] == nums[0]`, so the second `1` is skipped even though it is the first choice at this depth. `i > start` asks whether an equal value was already tried as a sibling. `i > 0` asks whether an equal value exists anywhere before.

**Attempt 3: keep `i > start` but do not sort.** Equal values are not adjacent, so `nums[i-1]` is the wrong neighbour. Verified on `[1,2,1]`: `[[1 1 2] [1 1] [1 2] [1 2] [1] [1] [2] []]`. Sorting makes equal values adjacent, which is what lets a comparison with one neighbour stand for all earlier siblings.

**Attempt 4: stop the loop on a duplicate (`return` or `break`) instead of `continue`.** The duplicate has the same value as the sibling before it, but the elements after it differ. Verified on `[1,1,2]`: `[[1 1 2] [1 1] [1 2] [1] []]`; `[2]` is lost. One more Go detail: `break` inside a `switch` leaves only the switch, so a duplicate check written as `switch { case ...: break }` does nothing and the result is Attempt 1.

**Free choices:** negatives and zeros behave like any other value because only equality is used. Over `{-2,-1,0,3}`, no failure.

Patterns: P22 (dedupe by value, at the level that walks the run), P63 (a skip rule depends on the order that was set up before it).

---

## Beat 3 — Combination Sum: Reuse Changes The Recursion, Prune Changes The Domain

### Combination Sum ([LC 39](https://leetcode.com/problems/combination-sum/))

Distinct positive candidates; each may be used any number of times; return the unique combinations that sum to `target`.

```text
Input:  candidates = [2,3,6,7], target = 7
Output: [[2,2,3],[7]]
```

Accepted solution:

```go
func combinationSum(c []int, target int) [][]int {
	sort.Ints(c)
	res := [][]int{}
	cur := []int{}
	var dfs func(start, rem int)
	dfs = func(start, rem int) {
		if rem == 0 {
			res = append(res, append([]int{}, cur...))
			return
		}
		for i := start; i < len(c) && c[i] <= rem; i++ { // sorted: later ones are larger
			cur = append(cur, c[i])
			dfs(i, rem-c[i]) // i, not i+1: c[i] may be used again
			cur = cur[:len(cur)-1]
		}
	}
	dfs(0, target)
	return res
}
```

**What we tweak:** Beat 1 passed `i + 1`. Here the element stays available, so the argument becomes `i`. The loop start still stops the same combination from appearing in two orders.

**Attempt 1: keep `i + 1` from Beat 1.** Verified on candidates `[2]`, target 4: `[]`; the answer is `[[2 2]]`. Over every candidate set from `{2,3,5,7}` up to length 3 and targets 1 to 7, this variant fails on `[2]` with targets 4 and 6, and on `[2,3]` with target 7.

**Attempt 2: recurse with 0 (any element at any depth).** It permits reuse without thinking about `i`. Verified on `[2,3]`, target 5: `[[2 3] [2 3]]`; target 7 gives `[2 2 3]` three times, once for each position of the `3`. The loop start is the only thing that fixes an order.

**Attempt 3: prune with `break` but do not sort.** The `break` says "everything after this is too large", which only holds on sorted input. Verified on `[3,2]`, target 2: `[]`; the answer is `[[2]]`. Also on `[7,2]` target 6 and `[5,2]` target 7. Free neighbour: with no prune at all, only `rem < 0 return`, the unsorted input is correct and only slower.

**Attempt 4: non-positive candidates.** The constraints say positive, and the recursion uses it three times: the depth is bounded by `target / min`, `rem` only falls, and the sorted `break` is valid. Verified: `[-1,2]` and `[0,2]` with any target 1 to 3 are `NONTERMINATING`. With reuse and a candidate `<= 0`, `rem` never has to fall, so no depth is bounded.

**Attempt 5: duplicate candidates.** The statement says distinct. Verified: `[2,2]`, target 2: `[[2] [2]]`. Two positions with equal values are two different branches, the same situation as Beat 2. Sort and apply `i > start` skip, or reject duplicates in the input.

Patterns: P21 (reuse is an index-offset choice), P6 (positive domain used by termination and prune), P1 (the prune relies on the sort key).

---

## Beat 4 — Combination Sum II: Use Once, Duplicates Present

### Combination Sum II ([LC 40](https://leetcode.com/problems/combination-sum-ii/))

Candidates may repeat; each position is used at most once; return unique combinations.

```text
Input:  candidates = [10,1,2,7,6,1,5], target = 8
Output: [[1,1,6],[1,2,5],[1,7],[2,6]]
```

**What we tweak:** Beat 3 recursed with `i` (reuse). Here it is `i + 1` as in Beat 1, plus the Beat 2 skip because values repeat.

```diff
-	dfs(i, rem-c[i])
+	dfs(i+1, rem-c[i])
 ...
+	if i > start && c[i] == c[i-1] { continue }
```

**Attempt 1: no dedupe.** Verified on `[1,1]`, target 1: `[[1] [1]]`.

**Attempt 2: skip on `i > 0`.** Verified on `[1,1]`, target 2: `[]`; answer `[[1 1]]`. Same mechanism as Beat 2. `[1,1,3]` target 5 gives `[]` instead of `[[1 1 3]]`.

**Attempt 3: no sort.** Same as `no dedupe`: `[1,1]` target 1 gives `[[1] [1]]`. Equal neighbours in the sorted order are the whole test.

**Attempt 4: `return` on a duplicate.** Verified on `[1,1,2]`, target 2: `[[1 1]]`; answer `[[1 1] [2]]`. On `[1,1,3]` target 3: `[]` instead of `[[3]]`.

**Attempt 5: negative candidates.** The sorted prune `c[i] > rem: break` is valid only because every later candidate is at least `c[i]`, so it can only increase the sum past a non-negative `rem`. Verified over `{-3,-2,-1,1,2,5}` up to length 4:

- Targets 1 to 4: the sorted version with `break` is correct, and so is the version with `rem < 0: return`.
- Negative targets fail: `[-3,-1]`, target `-4`: `[]`; answer `[[-3 -1]]`. After choosing `-3`, `rem = -1`. The next candidate `-1` is greater than `rem`, so the prune breaks, but `-1` is exactly what is needed.
- Unsorted input with `rem < 0: return` fails: `[5,-2]`, target 3: `[]`. Choosing `5` makes `rem = -2` and the branch is cut before `-2` can fix it. `[-2,5]` sorted gives `[[-2 5]]`.

So the prune rests on two facts: sorted order and a non-negative remainder. Remove either and it silently drops answers.

**Attempt 6: stop when `rem == 0`.** With positive candidates, nothing can follow a zero remainder. With zeros present it can. Verified with target 0 over `{-1,0,1}`: returning at zero loses `[0 0]` (it reports `[[0]]`). The fix is to record and keep looping. LC 40 has `target >= 1` and candidates `>= 1`, so this only matters in a variant.

Patterns: P22, P6 (the sign assumption sits inside the prune), P63.

---

## Beat 5 — Permutations II: Identity Is The Index

### Permutations II ([LC 47](https://leetcode.com/problems/permutations-ii/))

Unique permutations of an array with duplicates.

```text
Input:  nums = [1,1,2]
Output: [[1,1,2],[1,2,1],[2,1,1]]
```

Accepted solution:

```go
sort.Ints(nums)
used := make([]bool, len(nums))
var dfs func()
dfs = func() {
	if len(cur) == len(nums) {
		res = append(res, append([]int{}, cur...))
		return
	}
	for i := range nums {
		if used[i] || (i > 0 && nums[i] == nums[i-1] && !used[i-1]) {
			continue
		}
		used[i] = true
		cur = append(cur, nums[i])
		dfs()
		cur = cur[:len(cur)-1]
		used[i] = false
	}
}
dfs()
```

**What we tweak:** Beat 2 skipped a duplicate sibling by comparing `i` with `start`. The permutation loop has no `start`; every unused index is offered at every depth. "Equal value was already tried at this depth" becomes "the equal value before me is not currently in use".

**Attempt 1: skip on `nums[i] == nums[i-1]` alone.** Verified on `[1,1]`: `[]`; answer `[[1 1]]`. Index 1 can never follow index 0 in a path, so no permutation containing both is built.

**Attempt 2: key `used` by value (a `map[int]bool`).** It reads naturally. Verified on `[1,1]`: `[]`, and on `[1,1,2]`: `[]`. After one `1` is placed the map says all `1`s are taken. The index is the identity of an element.

**Attempt 3: `!used[i-1]` with no sort.** Verified on `[1,2,1]`: every permutation appears twice: `[[1 2 1] [1 1 2] [2 1 1] [2 1 1] [1 1 2] [1 2 1]]`.

**Attempt 4: swap-based generation with an adjacent-equal skip.** The swap version permutes the array in place, so the array is no longer sorted at deeper levels. Verified: `[1,1,2,3]` gives `[3 1 1 2]` and `[3 1 2 1]` twice each. Correct form: a `seen` set per level, which handles the order directly. Over `{1,2,3}` up to length 5 the set version has no failure.

**Free choice, verified: `!used[i-1]` and `used[i-1]` both produce the right answer.** They differ in cost. On `[1,1,1,1,2]` the recursion visits 20 nodes with `!used[i-1]`, 96 with `used[i-1]`, and 326 with no skip. `!used[i-1]` cuts a duplicate at the first position where it diverges. `used[i-1]` cuts it only after the equal prefix element was placed, so it cuts later.

Patterns: P22, P61 (identity is the element, not its value), P63.

---

## Beat 6 — Palindrome Partitioning: Cuts Are A Choice, Not A Rule

### Palindrome Partitioning ([LC 131](https://leetcode.com/problems/palindrome-partitioning/))

Partition a string so every part is a palindrome; return all partitions.

```text
Input:  s = "aab"
Output: [["a","a","b"],["aa","b"]]
```

**Attempt 1: take the longest palindromic prefix.** Verified on `"aab"`: `[[aa b]]`. On `"aaa"`: `[[aaa]]` (the answer has 4 partitions). A single determined cut cannot be an enumeration.

**Attempt 2: take the shortest prefix.** Verified on `"aab"`: `[[a a b]]`. It always produces the all-singles partition and nothing else.

**Attempt 3: test only the whole remaining suffix.** Verified on `"aab"`: `[]` and on `"abab"`: `[]`.

**What survives:** at each `start`, try every end `e` where `s[start..e]` is a palindrome, recurse on `e+1`, and record when `start == len(s)`. Verified on `aab`, `aaa`, `abab`, `a` against a brute force over all `2^(n-1)` cut sets.

Patterns: P11 (carry every branch, do not commit to one).

---

## Beat 7 — N-Queens: Name Every Attack Line

### N-Queens ([LC 51](https://leetcode.com/problems/n-queens/))

Place `n` queens on an `n x n` board so no two attack each other. The checks below count solutions; the board output has the same search.

```text
Input:  n = 4
Output: [[".Q..","...Q","Q...","..Q."],["..Q.","Q...","...Q",".Q.."]]
```

Row by row, one queen per row. Attack lines for a cell `(r, c)`: the column `c`, the diagonal `r + c`, and the anti-diagonal `r - c`.

**Attempt 1: check columns only.** Verified: `n = 4` gives 24, not 2; `n = 8` gives 40320, which is `8!`. Rows are free by construction and columns are checked, so this counts permutations.

**Attempt 2: columns and one diagonal.** Verified: 7 for `n = 4` (answer 2) and 2113 for `n = 8` (answer 92).

**Attempt 3: the same key for both diagonals (`r + c` twice).** The same wrong count: 7 and 2113. This is the common typo.

**Attempt 4: `r - c` as an array index.** Verified: `n = 4` panics with `index out of range [-1]`. The key ranges from `-(n-1)` to `n-1`, so use `r - c + n - 1`, which ranges over `0..2n-2`.

With all three keys the counts are 2, 10, 4, 40, 92 for `n = 4` to `8`.

Patterns: P5 (a copied key), P24 (every set bit is cleared on exit).

---

## Fork Checklist

```text
1. What does the argument to the recursive call say?   i+1: used once. i: reuse. 0: order matters.
2. Is the answer judged by values or by positions?     Values: sort, then i > start (loop with a start)
                                                       or !used[i-1] (loop without one).
3. Is the stored answer a copy?                         Copy at capture. Test with 5+ elements so slice
                                                       capacity growth shows.
4. Does every exit path undo what entry did?            cur, used[], and each attack-line flag.
5. Is the record condition a node or only a leaf?       Subsets: every node. Permutations: len(cur) == n.
6. What does each prune assume?                         break needs sorted input. Positive domain bounds
                                                       the depth. A non-negative remainder keeps the prune sound.
7. Does a zero or a negative value change termination?  With reuse, yes: rem has to fall.
8. Identity of an element: index or value?              Index. A value-keyed set merges equal elements.
9. Go: break inside switch only leaves the switch.      Use continue or return and name the loop.
```

## Patterns

New entries in `markdown/dsa/pitfall-patterns.md`: P62 and P63. Existing tags used: P1, P5, P6, P11, P21, P22, P24, P61.

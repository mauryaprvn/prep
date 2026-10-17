# Decision Audit: Backtracking

Companion to: `recursive-patterns.md` (Seed B and B1 to B7), `pitfall-patterns.md`

Every counterexample below is the smallest input found by exhaustive search over small inputs, compared with a brute-force enumerator. The Python rows mirror the Go code line for line. The two rows marked `Go` were run in Go, because the failure depends on Go slice behaviour.

| Problem | Link |
|---|---|
| Subsets | [LC 78](https://leetcode.com/problems/subsets/) |
| Combinations | [LC 77](https://leetcode.com/problems/combinations/) |
| Subsets II | [LC 90](https://leetcode.com/problems/subsets-ii/) |
| Combination Sum | [LC 39](https://leetcode.com/problems/combination-sum/) |
| Combination Sum II | [LC 40](https://leetcode.com/problems/combination-sum-ii/) |
| Permutations / II | [LC 46](https://leetcode.com/problems/permutations/), [LC 47](https://leetcode.com/problems/permutations-ii/) |
| N-Queens | [LC 51](https://leetcode.com/problems/n-queens/) |
| Palindrome Partitioning | [LC 131](https://leetcode.com/problems/palindrome-partitioning/) |

---

## 0. The Accepted Template

```go
func dfs(start int) {
	emit(cur)                       // or: if complete { emit; return }
	for i := start; i < n; i++ {
		if !feasible(i) { continue }  // prune before apply
		apply(i)                      // cur = append(cur, x), used[i] = true
		dfs(i + 1)                    // 'start' for the next slot
		undo(i)                       // exact inverse of apply
	}
}
```

Four decisions are fixed by the template, and each one has a plausible wrong version:

1. What leaves the frame: a copy of `cur`, emitted at the right frames.
2. What the next frame may choose from: `i + 1`, `i`, or everything.
3. Which siblings are skipped: by position, by value, by sort order.
4. What the prune is allowed to assume about the input.

| # | Problem | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|---|
| 1 | Subsets | emit | `append(out, cur)` without copy (`Go`) | `[1,2,3]` | 8 distinct subsets | `[] [2] [2] [1 2] [1] [1 2] [1 2] [1 2 3]` |
| 2 | Subsets | undo | no `cur` pop after include | `[1,2]` | `[] [2] [1] [1 2]` | `[] [2] [2 1] [2 1 2]` |
| 3 | Subsets | emit frame | loop form, emit only when `start == n` | `[1,2,3]` | 8 subsets | 4 subsets, all containing 3 |
| 4 | Combinations | next start | `dfs(start+1)` | `n=3, k=2` | 3 pairs | extra `[2,2]` |
| 5 | Combinations | loop bound | `n - need` (one too low) | `n=1, k=1` | `[[1]]` | `[]` |
| 6 | Combinations | loop bound | `n - need + 2` (one too high) | `n=1, k=1` | `[[1]]` | `[[1],[2]]` |
| 7 | Subsets II | sort | no sort before the skip | `[1,2,1]` | 6 subsets | `[1,2]` and `[2,1]` both present, `[1]` twice |
| 8 | Subsets II | skip test | `i > 0` instead of `i > start` | `[1,1]` | `[] [1] [1,1]` | `[] [1]` |
| 9 | Subsets II | sort direction | descending sort | all arrays up to length 4 over `{1,2,3}` | safe | safe |
| 10 | Combination Sum | start of loop | `for i := 0` every frame | `[2,3]`, 5 | `[2,3]` | `[2,3]` and `[3,2]` |
| 11 | Combination Sum | next start | `dfs(i+1)` | `[2]`, 4 | `[2,2]` | none |
| 12 | Combination Sum | prune | `break` on unsorted input | `[3,2]`, 2 | `[2]` | none |
| 13 | Combination Sum | prune | `continue` instead of `break` | all tested inputs | safe, slower | safe |
| 14 | Combination Sum | constraints | candidate `0` or negative | `[0,2]`, 4 | n/a | stack overflow |
| 15 | Combination Sum II | duplicates | no skip | `[1,1]`, 1 | `[1]` | `[1]` twice |
| 16 | Combination Sum II | skip test | `i > 0` instead of `i > start` | `[1,1]`, 2 | `[1,1]` | none |
| 17 | Permutations | undo | no `used[i] = false` | `[1,2,3]` | 6 | 1 |
| 18 | Permutations | undo | swap form, no swap back | `[1,2,3]` | 6 distinct | `[1,2,3]` twice, `[2,1,3]` and `[2,3,1]` missing |
| 19 | Permutations II | skip test | `nums[i] in cur`, or skip any equal to previous | `[1,1]` | `[1,1]` | none |
| 20 | Permutations II | sort | skip rule without sort | `[1,2,1]` | 3 | 6 (each twice) |
| 21 | Permutations II | skip test | `used[i-1]` instead of `!used[i-1]` | `[1,1,1,2,2,2,3]` | same output | same output, 1934 calls vs 448 |
| 22 | N-Queens | diagonal id | one id for both diagonals | `n=2` | none | 1 placement |
| 23 | N-Queens | conflict check | adjacent row only | `n=5` | 10 | 14 |
| 24 | N-Queens | diagonal index (`Go`) | `d1[r-c]` without `+n` | `n=4`, `r=0, c=1` | n/a | panic, index -1 |
| 25 | Palindrome Partitioning | non-palindrome piece | `break` instead of `continue` | `"aba"` | `[a b a]`, `[aba]` | `[a b a]` |
| 26 | Palindrome Partitioning | piece choice | take the longest palindrome only | `"aa"` | `[a a]`, `[aa]` | `[aa]` |

---

## 1. What Leaves The Frame

### Fork 1: Emit Without Copying

`cur` is one slice for the whole run. `append(out, cur)` stores the slice header, which points at the shared backing array. Later appends and pops overwrite the stored entries.

```text
Go, nums = [1,2,3], out = append(out, cur):
[] [2] [2] [1 2] [1] [1 2] [1 2] [1 2 3]
```

Eight entries exist, but the contents are whatever the buffer held at the end of each overwrite. `[3]` and `[2 3]` never appear, and `[2]` and `[1 2]` appear several times. The right line is `append([]int(nil), cur...)`.

> [!WARNING]
> Small tests can pass. If `cur` is never appended past its capacity, the aliasing hides. Test with input long enough that the buffer is reused after a pop.

Python hides this completely, because `out.append(list(cur))` is the habit there. The trap is specific to Go.

### Fork 2: Skip The Pop

Include appends, and nothing removes it. The next sibling starts with `cur` holding an element the walker is no longer under.

`[1,2]`: after the include branch for `2` finishes, `cur` still holds `2`, so the include branch of `1` sees `[2,1]` and `[2,1,2]`. Output `[] [2] [2 1] [2 1 2]`; correct `[] [2] [1] [1 2]`.

Every `apply` needs its `undo` on every path out of the frame, including the path after a prune and the path after the emit. This is the same rule as the swap form in fork 18 and the `used` flag in fork 17.

### Fork 3: Emit Only At Leaves In Loop Form

The binary include/exclude form (section 0 of `recursive-patterns.md`, `i == len(nums)`) has every subset at a leaf. The loop form does not: every call is a subset, because every prefix of choices is a subset. Copying the leaf test into the loop form gives:

```text
dfs(start): if start == n { emit; return }   // loop form, wrong frame
[1,2,3] -> [1 2 3] [1 3] [2 3] [3]
```

`start == n` is reached only after the last element was picked, so only subsets that contain `3` are emitted. Emit on entry, before the loop, for Subsets and Subsets II. Emit at `len(cur) == k` for Combinations, where only full-size answers count.

---

## 2. What The Next Frame May Choose From

The argument to the recursive call decides which pool the next slot draws from.

| Call | Next slot draws from | Gives |
|---|---|---|
| `dfs(i+1)` | elements after this one | each element used at most once, unordered |
| `dfs(i)` | this element and after | reuse allowed, unordered |
| `dfs(0)` or full scan | everything | ordered, so permutations |
| `dfs(start+1)` | elements after the frame's start | bug, see fork 4 |

### Fork 4: `start+1` In Place Of `i+1`

`start` is fixed for the whole loop. At `i = 2`, `dfs(start+1)` lets the next slot choose from `start+1` onward, which includes `i` itself and values below it.

`n=3, k=2`, `start=1`: pick `2`, call `dfs(2)`, which offers `2` again and emits `[2,2]`. Combinations must be strictly increasing, which `i+1` enforces.

### Forks 5 and 6: The Loop Bound Off By One

The bound is `last = n - need + 1`, from "the pool `i..n` must hold at least `need` values".

- One too low (`n - need`): drops the last valid start. `n=1, k=1` gives `need=1`, `last=0`, so the loop never runs and the answer is `[]`.
- One too high (`n - need + 2`): starts a branch with too few values left. If the loop is not also clamped by `i <= n`, it emits a value outside `1..n` (`[2]` for `n=1`). If it is clamped, the output is correct and only slower: `n=20, k=10` makes 478,686 calls instead of 352,716. No prune at all makes 616,666.

A prune is safe when it never removes a branch that could finish. A prune that is one too weak is only slow. One too strong loses answers, and no test notices unless a small `n` is tried.

### Fork 10: Restarting The Loop At 0

`for i := 0` in every frame treats the choices as an ordered list, so the same multiset is built in every order.

`candidates = [2,3]`, `target = 5`: `[2,3]` and `[3,2]` are both emitted. The `start` parameter forbids going back to an earlier candidate, which is what makes each multiset appear in one order only.

If the problem asks for ordered sequences, the loop from 0 is the answer (LC 377). Check whether the statement says combinations or sequences before choosing.

### Fork 11: `i+1` In Combination Sum

The statement allows reuse, so the next frame must be allowed to choose the same candidate again: `dfs(i)`. With `dfs(i+1)`, `[2]` and target 4 gives no answer, while `[2,2]` is correct. Combination Sum II reverses this: each candidate once, so `dfs(i+1)`.

---

## 3. Which Siblings Are Skipped

Duplicates are judged by value, but the loop walks positions. The skip rule removes a sibling that would open a subtree identical to its predecessor's.

### Fork 7: Skip Rule Without Sorting

`nums[i] == nums[i-1]` compares neighbours in the array. If equal values are not adjacent, the rule never fires.

`[1,2,1]`: the two `1`s are positions 0 and 2. Siblings at the root are `1, 2, 1`, so `nums[2] == nums[1]` is false and the second `1` is not skipped. Output contains `[1]` twice and also `[1,2]` and `[2,1]`.

Sorting groups equal values so that "same as my predecessor" means "same value as a sibling already tried". The direction does not matter, only the grouping:

```text
Fork 9: descending sort + the same skip rule, tested on every array of
length 1 to 4 over {1,2,3}: matches brute force.
```

### Fork 8: `i > 0` In Place Of `i > start`

`i > 0` skips an element equal to the previous one even when the previous one is already in `cur`.

`[1,1]`: root loop picks first `1`, calls `dfs(1)`. In that frame `i = 1`, `nums[1] == nums[0]`, and `i > 0` is true, so the second `1` is skipped. `[1,1]` is never emitted.

`i > start` says "this is not the first sibling of this loop". The second `1` in the child frame is the first sibling there, so it is tried.

The same bug in Combination Sum II (fork 16): `[1,1]` with target 2 gives no answer instead of `[1,1]`.

### Fork 15: No Dedup In Combination Sum II

`[1,1]`, target 1: the first and second `1` each form `[1]`. The skip rule from fork 8 applies unchanged.

### Fork 19: Permutations II, Skip By Value Alone

Two ways to remove duplicates by value look right and fail on `[1,1]`:

- `nums[i] in cur` skips any value already placed, so a value that appears twice can never fill two slots. `[1,1]` gives no output, correct `[1,1]`.
- `i > 0 && nums[i] == nums[i-1]` without a `used` test skips the second `1` at every depth, including depth 1 where the first `1` is already seated.

The skip has to be conditioned on whether the earlier equal element is on the path.

### Forks 20 and 21: Sorted Input And The `used[i-1]` Test

The accepted rule is `i > 0 && nums[i] == nums[i-1] && !used[i-1]`: skip a duplicate whose earlier twin is not seated, so equal values are placed left to right.

- Without sorting (fork 20), `[1,2,1]` gives 6 results, each permutation twice, because the equal values are not adjacent.
- Writing `used[i-1]` in place of `!used[i-1]` (fork 21) gives the same output on every tested input, including `[1,1,1,2,2,2,3]`. It is slower: 1934 calls against 448 on that input.

Both are correct on every tested input. Write `!used[i-1]`: it cuts the duplicate branch at the sibling, and the cost difference grows with the number of repeated values.

---

## 4. What The Prune Assumes About The Input

### Fork 12: `break` On Unsorted Input

In Combination Sum, `if c[i] > rem { break }` stops the loop. `break` says every later candidate is also too large. That holds only when candidates ascend.

`candidates = [3,2]`, `target = 2`:

```text
unsorted, break:   i=0, c=3 > 2 -> break -> []
correct:           [2]
```

A descending sort fails the same way: larger candidates come first, and `break` fires before the smaller ones that still fit. Failures over every ordered selection of 1 to 3 distinct values from `{2,3,4}` with targets 1 to 7 (105 inputs):

```text
ascending  + break      0 failures
descending + break     42 failures    e.g. [2,3] sorts to [3,2], target 2 gives []
unsorted   + break     23 failures    e.g. [3,2], target 2 gives []
```

Ascending sort and `break` pair up: sorted ascending means "the first too-large candidate rules out all later ones". Descending sort would need `continue`.

### Fork 13: `continue` In Place Of `break`

`continue` works on any order. It tests the remaining candidates one by one instead of stopping. The result is identical on every tested input; the cost is a longer loop on large inputs. `break` after an ascending sort is an optimisation, and `continue` is the safe default when the order is unknown.

### Fork 14: Zero Or Negative Candidates

The termination argument is that `rem` falls on every call, so the depth is at most `target / min(c)`. That needs every candidate to be positive.

- `0`: `rem` never changes. `[0,2]`, target 4 recurses until the stack overflows.
- Negative: `rem` can grow. `[-1,2]`, target 3 is the same.

LC 39 guarantees positive distinct candidates. If a variant drops that guarantee, the template needs a depth cap or a different problem statement. Check the constraints before reusing the code.

---

## 5. What Undo Means For Each State Shape

| State | Undo | Missing undo (fork) |
|---|---|---|
| `cur` slice | pop | 2 |
| `used[i]` | set false | 17 |
| swapped array | swap back | 18 |
| `cols`, `d1`, `d2` | set false | same shape as 17 |
| argument (`start`, `rem`) | none, per-frame copy | not needed |

### Fork 17: `used` Never Cleared

`[1,2,3]`: the first leaf `[1,2,3]` marks all three used and `cur` is popped, but `used` stays true. The next iteration finds every element used and emits nothing. 1 permutation instead of 6.

### Fork 18: Swap Form Without Swap Back

The in-place permutation swaps `nums[k]` and `nums[i]`, then recurses. Without the second swap, the array is left in a permuted state for the next `i`.

`[1,2,3]`: output `[1,2,3] [1,2,3] [1,3,2] [1,3,2] [3,1,2] [3,2,1]`. `[1,2,3]` and `[1,3,2]` appear twice; `[2,1,3]` and `[2,3,1]` are missing.

---

## 6. N-Queens

The accepted code keeps `cols[c]`, `d1[r-c+n]`, `d2[r+c]` and places one queen per row.

### Fork 22: One Id For Both Diagonals

`r - c` is constant along a `\` diagonal. `r + c` is constant along `/`. Using `r - c` for both leaves the `/` direction unchecked.

`n=2`: queens at `(0,1)` and `(1,0)` share a `/` diagonal (`r+c = 1`). The wrong code accepts them and reports 1 placement; the correct count is 0.

### Fork 23: Check Only The Previous Row

Row-by-row placement removes row conflicts, and checking `|c - prev| == 1` covers the previous queen's diagonals. Diagonals reach back more than one row.

`n=5`: the wrong code reports 14 placements. The correct count is 10. The extra placements contain two queens on one diagonal more than one row apart, for example `(0,1)` and `(3,4)` in `[1,3,0,4,2]`.

### Fork 24: Negative Diagonal Index

`r - c` ranges from `-(n-1)` to `n-1`. Go panics on a negative index:

```text
Go: d1 := make([]bool, 2*n); _ = d1[0-1]
runtime error: index out of range [-1]
```

Add `n` (or `n - 1`) to shift the range to non-negative. Python does not panic: negative indexes wrap to the end of the list, and with array size `2n` the wrapped slots do not collide for `n` from 1 to 8 (counts `1 0 0 2 10 4 40 92` match). The wrong code passes in Python and fails in Go.

---

## 7. Palindrome Partitioning

### Fork 25: `break` On A Non-Palindrome Piece

A piece `s[i..k]` that is not a palindrome does not make longer pieces non-palindromes.

`"aba"`, `i=0`:

```text
k=0  "a"    palindrome -> recurse
k=1  "ab"   not        -> break  (wrong)
k=2  "aba"  palindrome, never tried
```

Output `[a b a]`; correct also has `[aba]`. Use `continue`. A `break` is valid only when failing at length `L` guarantees failing at every length above `L`. Palindromes have no such order.

### Fork 26: Take The Longest Palindrome

Taking one choice per frame turns the enumeration into a single greedy path.

`"aa"`: longest first gives `[aa]` and stops. `[a a]` is lost. The task is to list every partition, so every feasible cut is explored.

---

## 8. Checklist

```text
1. Does emit copy the buffer, and does it run at every frame that is a valid answer?
2. Does every apply have an undo on every path out of the frame?
3. Is the next start i+1 (once), i (reuse), or full scan (ordered)?
4. Is the loop bound derived from "pool has enough left", and is it one off in neither direction?
5. For duplicates: is the input sorted, and does the skip test use i > start (not i > 0)?
6. For Permutations II: is the test !used[i-1], and does the output survive [1,1]?
7. Does break rely on an order the input actually has? If unsure, use continue.
8. Do the constraints keep candidates positive? Without that, the recursion may never end.
9. Is a diagonal or offset index non-negative in this language?
10. Is break correct here, or does failing one piece say nothing about the next?
```

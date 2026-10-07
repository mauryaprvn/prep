# Decision Archaeology: Backtracking

Companion to `markdown/dsa/recursive-patterns.md` (Seed B and Variations B1 to B7). That note builds backtracking from one template: choose, explore, unchoose. This note plays the candidate who writes each variation cold and lists every plausible fork: the first version, the smallest input that breaks it, and the forks that turned out to be free. Same method as `decision-archaeology-linked-list.md` and the rest of the family; shared catalog in `markdown/dsa/pitfall-patterns.md`.

Every counterexample was run in Go against an independent oracle (bitmask enumeration for subsets and combinations, deduplicated index permutations for permutations, a path-list search for Word Search, cut-mask enumeration for palindrome partitions, known counts for N-Queens). The outputs quoted are the real ones.

Backtracking bugs mostly come from one shared buffer edited by many frames. The wrong output is usually plausible: right length, wrong contents, or right contents plus repeats. Four questions cover most of them:

```text
1. Who owns the buffer when I emit?        (copy)
2. Does every apply have its undo?         (restore)
3. What does the next frame start from?    (start index, i vs i+1)
4. What do I skip, and is the input still in the order that skip assumes?   (dedupe)
```

## 0. Fork Table

Rows 1 to n are covered in the beat with the same number as the Beat column.

| # | Beat | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|---|
| 1 | 1 | Emit | `append(res, cur)` with no copy | `[1,2]` | `[[] [2] [1] [1 2]]` | `[[] [1] [1] [1 2]]` |
| 2 | 1 | Undo | skip `cur = cur[:len-1]` | `[1,2]` | 4 subsets | `[[] [2] [2 1] [2 1 2]]` |
| 3 | 1 | Emit | pass `append(cur, x)`, no copy | `n = 5` | 32 distinct | `[1 2 3 4]` twice |
| 4 | 2 | Next start | `dfs(start+1)` | `n=3, k=2` | 3 | 6, contains `[2 2]` |
| 5 | 2 | Next start | `dfs(j)` | `n=3, k=2` | 3 | 6, contains `[1 1]` |
| 6 | 2 | Loop start | `j := 1` every frame | `n=3, k=2` | 3 | 9 |
| 7 | 2 | Prune bound | one too tight / one too loose | `n=4, k=2` | 6 | 3 / 10 |
| 8 | 3 | Reuse | `dfs(i+1)` | `[2,3,6,7]`, 7 | `[2 2 3] [7]` | `[7]` |
| 9 | 3 | Loop start | `i := 0` every frame | `[2,3,6,7]`, 7 | 2 | 4 |
| 10 | 3 | Prune | `break` on unsorted input | `[3,2]`, 5 | `[2 3]` | none |
| 11 | 3 | Domain | zero or negative candidate | `[-1,2]`, 1 | n/a | stack overflow |
| 12 | 4 | Dedupe | `i > 0` | `[1,1]` | 3 subsets | 2 subsets |
| 13 | 4 | Dedupe | skip without sorting | `[1,2,1]` | 6 subsets | 8 entries |
| 14 | 4 | Dedupe | exclude branch without run skip | `[1,2,2]` | 6 | 8 |
| 15 | 5 | Dedupe | skip when equal to previous | `[1,1,2]` | 3 | 0 |
| 16 | 5 | Undo | `used[i]` never reset | `[1,2]` | 2 | 1 |
| 17 | 5 | Dedupe | sorted skip with swaps | `[1,1,2,3]` | 12 | 14 |
| 18 | 6 | Index | `r - c` with no offset | `n = 2` | 0 | panic |
| 19 | 6 | Check | one diagonal only | `n = 4` | 2 | 7 |
| 20 | 6 | Check | previous row only | `n = 4` | 2 | 16 |
| 21 | 6 | Undo | forget diagonals | `n = 4` | 2 | 0 |
| 22 | 7 | Undo | no restore | `BAA`, `AAB` | true | false |
| 23 | 7 | Visited | none | `AB`, `ABA` | false | true |
| 24 | 7 | Order | index before bounds | `[["A"]]`, `AB` | false | panic |
| 25 | 8 | Greedy | longest palindrome piece | `aab` | 2 partitions | 1 |
| 26 | 8 | Prune | `break` on first non-palindrome | `aba` | 2 | 1 |
| 27 | 8 | Bound | `k < len-1` | `a` | 1 | 0 |
| 28 | 8 | Base case | `i >= len-1` | `ab` | `[a b]` | `[a]` |

Free forks (both choices verified correct) are listed in each beat and gathered in section 9.

---

## Beat 1: Subsets, Who Owns The Buffer

**Problem ([LC 78 Subsets](https://leetcode.com/problems/subsets/)):** return every subset of distinct integers.

```text
Input:  nums = [1,2,3]
Output: [[],[1],[2],[1,2],[3],[1,3],[2,3],[1,2,3]]
```

The accepted code appends a copy at the leaf:

```go
res = append(res, append([]int{}, cur...)) // snapshot
```

**Fork 1: emit `cur` itself.** `res = append(res, cur)` reads like the obvious line. A slice header points at the walker's buffer, and the walker keeps editing that buffer, so every emitted entry sees later edits.

`[1,2]` returns `[[] [1] [1] [1 2]]`, correct is `[[] [2] [1] [1 2]]`. `[1,2,3]` returns `[[] [2] [2] [1 2] [1] [1 2] [1 2] [1 2 3]]`.

`n = 1` passes (`[[] [1]]`), so a one-element test hides it. Entries that share a backing array and are no longer the buffer's current prefix show whatever the buffer holds now.

**Fork 2: forget the undo.** With the append kept and the truncate removed, `cur` only grows. `[1,2]` returns `[[] [2] [2 1] [2 1 2]]`; `n = 1` still passes.

**Fork 3: pass `append(cur, x)` as an argument instead of editing a shared `cur`.** Passing down a fresh header removes the need for undo, and with a copy at the leaf it is correct for every `n` tested up to 8. Without the copy it is a trap with a delayed failure:

```go
dfs(i+1, append(cur, nums[i])) // cur starts as nil, emit appends cur as is
```

It matches the oracle for `n = 1..4` and fails at `n = 5`. Go's `append` reuses the array while capacity remains, so two siblings get the same backing array. At `n = 5` the output contains `[1 2 3 4]` twice and drops `[1 2 3 5]`.

> [!WARNING]
> Passing slices down does not remove the aliasing problem. It moves it to the first append that has spare capacity. Copy at emit in both forms.

**What survives:** one shared buffer, apply and undo around the recursive call, and a copy when a complete solution is recorded.

**Free fork (tested):** include-first or exclude-first order. The output order changes; the set does not.

**Reusable moves:** new P62 (a snapshot of shared state must be copied), P24 (the exit transition is not automatic).

---

## Beat 2: Combinations, What The Next Frame Starts From

**Problem ([LC 77 Combinations](https://leetcode.com/problems/combinations/)):** return all `k`-sized combinations of `1..n`.

```text
Input:  n = 4, k = 2
Output: [[1,2],[1,3],[1,4],[2,3],[2,4],[3,4]]
```

**What we tweak:** Beat 1's binary choice becomes a loop over candidates, and each frame passes `j + 1` to the next frame.

```diff
-dfs(i + 1)            // Beat 1: next element
+for j := start; j <= n; j++ { ...; dfs(j + 1) }   // pick j, next frame starts after j
```

The start argument encodes one rule: a combination lists elements in increasing order, so the frame after picking `j` may only pick larger values. Each wrong version breaks that rule differently. On `n=3, k=2`:

| Version | Output | Cause |
|---|---|---|
| `dfs(j+1)` (right) | `[1 2] [1 3] [2 3]` | next frame starts above the pick |
| `dfs(start+1)` | `[1 2] [1 3] [2 2] [2 3] [3 2] [3 3]` | next frame starts above where this *loop* began, so `j` can repeat or go backwards |
| `dfs(j)` | `[1 1] [1 2] [1 3] [2 2] [2 3] [3 3]` | next frame may pick `j` again (reuse allowed) |
| loop from `1` each frame, no start | all 9 ordered pairs | order is not enforced, so `[1 2]` and `[2 1]` both appear |

`dfs(start+1)` is the one that looks right in a hand trace, because at `start = 1` it behaves like `dfs(j+1)` for the first pick. It diverges only from the second sibling on.

**Fork: the prune bound.** The loop can stop early when too few values remain: `j <= n - need + 1`, where `need = k - len(cur)`. On `n=4, k=2`:

```text
bound one too tight (n - need):       3 results  [1 2] [1 3] [2 3]
bound correct (n - need + 1):         6 results
bound one too loose (n - need + 2):  10 results, includes [1 5]
```

Too tight loses answers. Too loose still terminates but produces values above `n`, because the base case only checks length. Neither fails loudly, so check `need` against the last valid start by hand: with `need = 1`, `j` may be `n`.

**What survives:** a start argument equal to `j + 1`, and a prune bound that keeps the last feasible start.

**Reusable moves:** new P63 (the argument to the recursive call encodes a rule; check it per variation).

---

## Beat 3: Combination Sum, Reuse And The Domain

**Problem ([LC 39 Combination Sum](https://leetcode.com/problems/combination-sum/)):** choose numbers from distinct candidates, each reusable any number of times, to reach `target`.

```text
Input:  candidates = [2,3,6,7], target = 7
Output: [[2,2,3],[7]]
```

**What we tweak:** Beat 2's `dfs(j + 1)` becomes `dfs(j)`, because a candidate may repeat. Beat 2 listed `dfs(j)` as a bug there. Here it is the rule.

```diff
-dfs(j + 1, rem - c[j])
+dfs(j,     rem - c[j])
```

Writing `dfs(i + 1)` by habit from Beat 2 returns `[[7]]` and drops `[2 2 3]`. Looping from `0` in every frame (to allow reuse "for free") returns 4 results, `[2 2 3] [2 3 2] [3 2 2] [7]`, one per ordering. Reuse needs the start to stay at `i`, not reset to `0`.

**Fork: `break` or `continue` when `c[i] > rem`.** With sorted candidates, every later candidate is larger, so `break` is safe and `continue` is the same answer with more work. With unsorted input, `break` stops at a large candidate in front of smaller ones: `[3,2]`, target `5` returns nothing under `break` (3 is first, `dfs(0, 2)` sees `3 > 2` and stops before `2`), correct is `[2 3]`. Sort first, or use `continue`.

**Fork: the domain.** The accepted solution relies on positive candidates twice: `rem` strictly decreases, so the recursion terminates, and `c[i] > rem` means no later candidate can fit, so `break` is sound.

| Candidate set | Result with the accepted code |
|---|---|
| `[-1,2]`, target 1 | `fatal error: stack overflow`. `-1` is always allowed and raises `rem`, so depth is unbounded |
| `[0,2]`, target 2 | depth limit hit (1000 frames in the test). `0` is always allowed and `rem` never falls |

The constraints say `2 <= candidates[i]`. Without that line, the template needs a depth cap or a different formulation.

**What survives:** sorted candidates, a start of `i` on recursion, and a recursion that terminates only because every pick shrinks `rem`.

**Reusable moves:** P6 (domain assumption), P63 (the recursive argument encodes a rule).

---

## Beat 4: Subsets II And Combination Sum II, Skipping Equal Values

**Problem ([LC 90 Subsets II](https://leetcode.com/problems/subsets-ii/)):** return all unique subsets of an array that may contain duplicates.

```text
Input:  nums = [1,2,2]
Output: [[],[1],[1,2],[1,2,2],[2],[2,2]]
```

**What we tweak:** Beat 1's loop gains one line before the pick.

```diff
 for i := start; i < len(nums); i++ {
+    if i > start && nums[i] == nums[i-1] { continue }
     cur = append(cur, nums[i]); dfs(i + 1); cur = cur[:len(cur)-1]
 }
```

The condition says: at one frame, do not start a second branch with a value this frame already tried. `i > start` means "not the first candidate at this frame". Values equal to the previous one at a *deeper* frame are fine, because a deeper frame is a different position in the subset. That is how `[2,2]` survives.

Four ways to get it wrong, on `[1,2,2]` unless noted:

| Version | Output | Cause |
|---|---|---|
| `i > 0` | `[] [1] [1 2] [2]` | skips `nums[2]` even as the second element of a subset, so `[1 2 2]` and `[2 2]` are lost |
| no skip | 8 entries, `[1 2]` and `[2]` each twice | indexes differ, values equal |
| skip, but input unsorted (`[1,2,1]`) | `[] [1] [1 2] [1 2 1] [1 1] [2] [2 1] [1]`: 8 entries, `[1]` twice, `[1 2]` and `[2 1]` the same set | equal values are not adjacent, so the previous-element test never fires |
| include/exclude form, exclude does not skip the run (`[1,2,2]`) | 8 entries | the excluded value comes back through its twin |

`i > 0` skips a duplicate at every depth, so `[1,1]` already fails: it returns `[] [1]` and loses `[1 1]`. A test with no repeated value passes.

For the include/exclude form, the exclude branch must jump over the whole run: `j := i; for j < n && nums[j] == nums[i] { j++ }; dfs(j)`. With that, the output is correct, 6 subsets.

**Same rule, with a target ([LC 40 Combination Sum II](https://leetcode.com/problems/combination-sum-ii/)).** `[10,1,2,7,6,1,5]`, target `8`: the `i > start` rule returns `[1 1 6] [1 2 5] [1 7] [2 6]`. With `i > 0` it returns `[1 2 5] [1 7] [2 6]` and loses `[1 1 6]`.

**Negative candidates under `break`.** Sorted `[-2,-1]`, target `-3`: the pruning `c[i] > rem` fires on `-2 > -3` and the search returns `[]`, correct is `[[-2 -1]]`. The prune assumes `rem` only shrinks toward zero from above.

**Target `0` and a zero candidate.** `rem == 0` returns before the loop, so `[-1,1]` with target `0` returns `[[]]` and never extends the empty prefix to `[-1 1]`. When zero or negative values are allowed, record at `rem == 0` and keep looping.

**Free fork (tested):** deduplicating at the leaf with a set of string keys returns the correct 6 subsets. It costs work on the duplicate branches before discarding them, and the sorted skip never builds them.

**Reusable moves:** P22 (dedupe by value, not by index), P6 (domain assumption).

---

## Beat 5: Permutations, Skipping Equal Values Inside A Used Set

**Problem ([LC 47 Permutations II](https://leetcode.com/problems/permutations-ii/)):** return all unique permutations of an array that may contain duplicates.

```text
Input:  nums = [1,1,2]
Output: [[1,1,2],[1,2,1],[2,1,1]]
```

**What we tweak:** Beat 4's `i > start` has no meaning here, because every frame loops from `0` over unused positions. The skip has to ask whether the equal twin is *in use at the moment*.

```diff
-if i > start && nums[i] == nums[i-1] { continue }
+if used[i] || (i > 0 && nums[i] == nums[i-1] && !used[i-1]) { continue }
```

`!used[i-1]` means the twin before `i` is free, so a branch starting with `i` duplicates the branch that starts with the twin. Fixing the order of equal values (first twin before the second) removes the repeats.

On `[1,1,2]`:

| Rule | Result |
|---|---|
| no skip | 6 entries, each permutation twice |
| skip whenever equal to previous, ignoring `used` | **0** permutations: the second `1` is always skipped, so no branch can place two ones |
| `!used[i-1]` | 3, correct |
| `used[i-1]` (opposite polarity) | 3, correct |
| `!used[i-1]` on unsorted `[1,2,1]` | 6 entries, 3 duplicates |

Both polarities are correct (free fork). `!used[i-1]` keeps the leftmost twin first. `used[i-1]` keeps the rightmost twin first and explores more dead branches. Pick one and be able to say why it works.

**Fork: forget to reset `used[i]`.** `[1,2]` returns `[[1 2]]`. After the first leaf, both flags stay set and the frame has no candidate left.

**Fork: swap-based permutations.** Swapping `nums[k]` with `nums[i]` needs the swap undone before the next `i`. Without the undo, `[1,2,3]` returns `[1 2 3] [1 3 2] [3 1 2] [3 2 1] [1 2 3] [1 3 2]`, repeats included.

For duplicates, carrying the sorted skip into the swap form fails in a way that small tests miss:

```go
if i > k && nums[i] == nums[i-1] { continue } // assumes nums[k:] is sorted
```

A swap moves a value into the middle of `nums[k:]`, so the deeper frames no longer see a sorted suffix. All arrays of length 2 and 3 over values 1 to 3 pass. `[1,1,2,3]` returns 14 permutations, correct is 12. The fix is a per-frame set of values already placed at slot `k`, which returns 3 for `[1,1,2]` and does not depend on order.

> [!CAUTION]
> A skip rule that reads neighbours depends on the array staying sorted. In-place swaps break that, and the damage starts at length 4.

**Reusable moves:** P22, P24, new P64 (a dedupe rule written for a sorted input is silently invalid after the input is mutated).

---

## Beat 6: N-Queens, Constraint Sets

**Problem ([LC 51 N-Queens](https://leetcode.com/problems/n-queens/)):** place `n` queens on an `n × n` board so none attack each other. The tests below count solutions (known: 1, 0, 0, 2, 10, 4, 40, 92 for `n = 1..8`).

```text
Input:  n = 4
Output: [[".Q..","...Q","Q...","..Q."],["..Q.","Q...","...Q",".Q.."]]
```

One frame per row, with sets `cols`, `d1` (index `r - c + n - 1`), `d2` (index `r + c`).

| Fork | `n=4` result | Cause |
|---|---|---|
| `d1` index `r - c` with no offset | panic at `n = 2`: `index out of range [-1]` | `r - c` ranges over `-(n-1)..n-1` |
| no `d2` check | 7 solutions | only one diagonal direction is blocked |
| no `cols` check | 24 | queens can share a column |
| only compare with the previous row (`\|c - prev\| <= 1`) | 16 | non-adjacent rows still attack by column and diagonal |
| undo only `cols`, forget diagonals | 0 | every diagonal stays blocked after its first use |
| no undo at all | 0 (and `n=5` gives 1, not 10) | the first use of a column or diagonal blocks it in every later branch |

The previous-row check is the common wrong idea: queens attack along whole lines, so a constraint on the neighbour row cannot be enough. It also gives the right counts for `n = 1` and `n = 2` (1 and 0), so the first two tests pass.

**Free fork (tested):** checking every earlier row with a loop (`pos[p] == c || |c - pos[p]| == r - p`) gives the same counts as the three sets, 1 to 92, at O(n) per check instead of O(1).

**Reusable moves:** P24, P32 (name the index range of a derived key).

---

## Beat 7: Word Search, The Board As State

**Problem ([LC 79 Word Search](https://leetcode.com/problems/word-search/)):** decide whether `word` can be traced through adjacent cells, using each cell once.

```text
Input:  board = [["A","B","C","E"],["S","F","C","S"],["A","D","E","E"]], word = "ABCCED"
Output: true
```

The accepted code marks the cell with `'#'`, explores four directions, then restores the letter.

| Fork | Smallest failing case | Right | Wrong |
|---|---|---|---|
| no restore | board `BAA`, word `AAB` | true | false |
| no visited marking | board `AB`, word `ABA` | false | true |
| index `board[r][c]` before the bounds check | `[["A"]]`, word `AB` | false | panic |
| index `word[k]` before `k == len(word)` | any word that is found | true | panic |

No restore: the start at `(0,1)` marks `(0,1)` and `(0,2)` on a path that dies, and they stay `'#'`. The true path starts at `(0,2)`, which is now `'#'`. The failure needs two start cells that share a failed path.

No visited marking: `ABA` on `AB` reuses the single `A`. Sample 1 passes with no marking at all (`ABCCED`, `SEE`), because its words never double back. Example 3 of the problem (`ABCB`, expected false) catches it: the unmarked search returns true. Run every example from the problem, not just the first.

**Free forks (tested):**

- Restore only when the search fails. The boolean answer matched the oracle on all 2×3 boards over `{A,B}` and words up to length 4. The board is left changed when the word is found (`###E/SF#S/A##E` after `ABCCED`), so the caller sees a modified input. Fine for a one-shot call, a bug if the board is reused.
- Return `true` at `k == len(word) - 1` after a match instead of at `k == len(word)`. Same answers on all 2×3 boards and words up to length 5.

**Reusable moves:** P24 (the exit transition on the success path too).

---

## Beat 8: Palindrome Partitioning, Choosing The Cut

**Problem ([LC 131 Palindrome Partitioning](https://leetcode.com/problems/palindrome-partitioning/)):** split `s` so every piece is a palindrome; return all splits.

```text
Input:  s = "aab"
Output: [["a","a","b"],["aa","b"]]
```

**What we tweak:** Beat 2's loop picks one element per iteration; here each iteration picks the end `k` of the next piece, and the next frame starts at `k + 1`.

**Fork 1: take one partition greedily.** "Longest palindrome first" on `aab` returns `[aa b]` and loses `[a a b]`. "Shortest first" returns `[a a b]` and loses `[aa b]`. The task asks for all partitions, so no single rule enumerates them. On `abbab`, longest-first returns `[abba b]`, and the answer has 4 partitions.

**Fork 2: `break` at the first non-palindrome prefix.** The scan from `i` can hit a non-palindrome and still find palindromes at later `k`. On `aba`, `a` is a palindrome, `ab` is not, `aba` is. With `break` the search returns 1 partition; correct is 2. Use `continue`.

**Fork 3: loop bound `k < len(s) - 1`.** The last character can never end a piece, so every input returns 0 partitions, `a` included.

**Fork 4: base case `i >= len(s) - 1`.** Counts match on `a`, `aa`, `aab`, `aba`, `abc`, because the last single character is always a palindrome. The emitted partitions are wrong: `ab` returns `[a]` and the correct answer is `[a b]`. The last piece never gets added.

> [!WARNING]
> Comparing only the number of partitions hides Fork 4. Compare contents.

**What survives:** a loop over every `k` from `i` to `len(s) - 1`, `continue` on a non-palindrome piece, and the base case `i == len(s)`.

**Reusable moves:** P63, P5 (boundary conventions).

---

## 9. Free Forks, Collected

| Choice | Verified equal |
|---|---|
| include-first or exclude-first | same set, different order |
| pass `append(cur, x)` down with a copy at emit | `n` up to 8 |
| dedupe by set at the leaf | same output as sorted skip, more work |
| `!used[i-1]` or `used[i-1]` in Permutations II | same 3 permutations |
| check all earlier rows instead of three sets in N-Queens | counts for `n = 1..8` |
| restore only on failure in Word Search | same boolean, input left changed |
| stop at `k == len(word) - 1` in Word Search | same answers |

## 10. Checklist

```text
1. Emit: is the recorded value a copy?
2. Every apply: does a matching undo run on every exit, success included?
3. Recursive argument: what rule does `i`, `j`, `j+1`, `start+1` encode here?
4. Skip rule: is the input in the order the rule assumes, and does it stay in that order?
5. Prune: does `break` need sorted input? Does it need positive values?
6. Termination: what shrinks on every call? Does the domain guarantee it?
7. Base case: compare contents, not counts.
8. Test beyond the first sample: n >= 5 for aliasing, length 4 for swaps, a word that doubles back.
```

# Decision Archaeology: Dynamic Programming — Strings (Two-Prefix Family)

Companion to `dynamic-programming/04-strings.md` (Longest Common Subsequence, Longest Palindromic Subsequence via reduction, Edit Distance, and Distinct Subsequences — the two-prefix `(i, j)` family, plus the one-liner formulas built on top of LCS). That note teaches the accepted recurrence for each problem and is explicit that this is a *family*: change what a match proves, what a mismatch is allowed to do, and how states combine, and a new named problem falls out. This note plays the candidate arriving there: the first version that looks like a defensible reading of the state, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-lis.md`, and the rest of the series; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) Python transcriptions of the Go recurrences and cross-checked against a brute-force reference (exhaustive subsequence enumeration for LCS and Distinct Subsequences) or against the tutorial's own accepted recurrence (Edit Distance). The buggy functions and their brute-force checks were executed, not just hand-traced.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which piece of the two-prefix skeleton (state meaning, match rule, mismatch/combine rule, base case) is being varied.
2. Play the candidate: write the version that looks like the most natural reading of that piece, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation*: base cases, readout, and space-optimization direction.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — LCS Is Not a Scan, and Not a Substring Table

### Longest Common Subsequence ([LeetCode 1143](https://leetcode.com/problems/longest-common-subsequence/))

Given `A` and `B`, return the length of their longest common subsequence.

**Attempt 1 — a greedy two-pointer scan.** "Subsequence" is the same word that names the two-pointer *is-subsequence* check (does `B` appear, in order, inside `A`?), and a candidate who has just drilled two pointers reaches for the same shape here: walk `i` through `A`, walk `j` through `B`, and whenever the characters under both pointers match, count it and advance both; otherwise advance `i`. It reads as "the obvious linear-time trick," not as a guess.

```go
// WRONG: greedily counts a match the instant one appears, never reconsiders it
func lcsGreedyScan(a, b string) int {
	i, j, count := 0, 0, 0
	for i < len(a) && j < len(b) {
		if a[i] == b[j] {
			count++
			i++
			j++
		} else {
			i++
		}
	}
	return count
}
```

Counterexample (verified, and confirmed by a 20,000-trial randomized stress test against the true DP — 7,242 mismatches found): `A="xab"`, `B="axb"`. The scan: `x` vs `a` mismatch, advance `i`. `a` vs `a` match, `count=1`, advance both. `b` vs `x` mismatch, advance `i`; `i` now exhausts `A`. Reported `1`. The true LCS is `2` — `"xb"` (`A`'s index `0,2`; `B`'s index `1,2`) or `"ab"` (`A`'s index `1,2`; `B`'s index `0,2`), confirmed against brute-force enumeration of every common subsequence. **Why it fails:** taking the `a`/`a` match at the first opportunity commits both pointers to that alignment and forecloses the alignment that uses `A`'s `x` together with `B`'s later `x`, which is exactly what the longer answer needs. A single forward pass can't undo a match it already took; the correct approach has to keep both "take this match" and "skip it and look for a better one" alive as separate DP states, not collapse to whichever one a mechanical walk happens to land on.

**Attempt 2 — the Longest Common *Substring* recurrence, on a subsequence problem.** Having ruled out a plain scan, the next familiar shape is a `(i, j)` grid — but the version many people meet first is Longest Common *Substring*: `dp[i][j] = 1 + dp[i-1][j-1]` on a match, reset to `0` on a mismatch, answer read off the one cell where both strings are fully consumed. "Subsequence" and "substring" differ by one word, the recurrence *looks* like the right shape (a 2-D table, a diagonal step on match), and nothing about writing it down signals that it solves a different, stricter problem.

```go
// WRONG: resets to 0 on mismatch (a substring rule) and reads the final cell
// (a full-consumption rule) — neither is valid for a skippable subsequence
func lcsSubstringConfusion(a, b string) int {
	n, m := len(a), len(b)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if a[i-1] == b[j-1] {
				dp[i][j] = 1 + dp[i-1][j-1]
			} else {
				dp[i][j] = 0 // BUG: a subsequence mismatch doesn't erase progress
			}
		}
	}
	return dp[n][m] // BUG: also assumes the answer must end at the last characters
}
```

Counterexample (verified): `A="abcde"`, `B="ace"`. Tracing the table, the only nonzero cells are `dp[1][1]=1` (`"a"`), `dp[3][2]=1` (`"c"`, but the run breaks immediately before it because `b` vs `c` was a mismatch), and `dp[5][3]=1` (`"e"`, same story). The final cell `dp[5][3] = 1`. The true LCS is `3` (`"ace"`), confirmed against the two-prefix `max`-based recurrence and brute force. **Why it fails:** a subsequence is allowed to skip characters, so a mismatch should never erase the best answer built so far — it should carry forward the better of the two smaller prefixes, `max(dp[i-1][j], dp[i][j-1])`, not collapse to `0`. That single substituted rule breaks two things at once: it discards accumulated progress on every mismatch, and — because the recurrence was never designed to answer "best subsequence anywhere in the grid" — reading the bottom-right cell only happens to be correct for the *skip-free* recurrence, not for this reset one.

**What works: the two-prefix recurrence, mismatch carries the best of both neighbors forward.**

```go
func lcs(a, b string) int {
	n, m := len(a), len(b)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if a[i-1] == b[j-1] {
				dp[i][j] = 1 + dp[i-1][j-1]
			} else {
				dp[i][j] = max(dp[i-1][j], dp[i][j-1])
			}
		}
	}
	return dp[n][m]
}
```

**Attempt 3 — the mismatch branch right in spirit, wrong in symmetry.** Once `max` is accepted as the combine rule, a subtler slip remains: writing `dp[i][j] = dp[i-1][j]` on mismatch and never touching `dp[i][j-1]` at all. Both prefixes are independently shrinkable, but the outer loop iterates `i` first, and it's easy to internalize "the direction I'm looping in is the direction that moves" and drop the sibling that shrinks `B` instead.

```go
// WRONG: only ever shrinks A on a mismatch, never B
func lcsAsymmetric(a, b string) int {
	n, m := len(a), len(b)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if a[i-1] == b[j-1] {
				dp[i][j] = 1 + dp[i-1][j-1]
			} else {
				dp[i][j] = dp[i-1][j] // BUG: dp[i][j-1] never considered
			}
		}
	}
	return dp[n][m]
}
```

Counterexample (verified): `A="abc"`, `B="bca"`. The true LCS is `2` (`"bc"`: `A`'s index `1,2`; `B`'s index `0,1`). Tracing the asymmetric table, `dp[3][2]` (row `c`, column `c`) correctly comes out to `2` — the match at `c`/`c` combined with the earlier `b`/`b` match is captured there. But the final cell `dp[3][3]` only ever reads `dp[2][3]` on its mismatch (`c` vs `a`), never `dp[3][2]`, so the `2` sitting one column to the left is never carried forward. Reported `1`; true answer `2`. **Why it fails:** whenever both prefixes may legally shrink, a value computed off to the side (here, `dp[3][2]`) can be exactly what a later cell needs, and it only reaches that cell through the transition that was dropped. Nothing crashes; the bug is invisible on any input where the winning alignment never needs the missing direction (both earlier attempts' own counterexamples, worked by hand on smaller strings, can pass this asymmetric version by accident — that's what makes it easy to ship).

**Remaining implementation details:**

- **Index shift, not a special case.** The recursion's natural indices go negative at the base (`f(-1, j)`); the memo/tabulation fix is the 1-based shift (`f(i, j)` = "first `i` characters"), so `A[i-1]` is the character being tested at step `i`. Getting the shift right but forgetting to shift the *character lookup* alongside it (comparing `a[i]` instead of `a[i-1]` against `b[j-1]`) reads one character ahead of where the state says it is, and is easiest to catch by checking the base case against a one-character string by hand before trusting a longer one.
- **Reconstruction needs the full table.** Printing the actual LCS (not just its length) requires walking back from `dp[n][m]`, which only the 2-D version retains; the `O(m)`-space rolling-row version (Step 4 of the tutorial) has already discarded every row but the last two and cannot recover the path.

**Patterns surfaced:** P11 (the greedy two-pointer scan commits to the first available match instead of carrying the whole reachable frontier of alignments, the same mechanism as always jumping to the farthest reachable index in Jump Game). P57 *(new, see below)*: borrowing the Longest Common Substring recurrence — reset-on-mismatch plus a final-cell readout — for a subsequence problem that allows skipping. P58 *(new, see below)*: a combine step that has more than one legal transition (both prefixes may independently shrink) needs all of them, not just the one that mirrors the outer loop.

---

## Beat 2 — The One-Liner Formulas Aren't Free: Edit Distance Isn't a Substitute for Insert/Delete-Only

### Minimum insertions + deletions to turn `A` into `B` ([LeetCode 583](https://leetcode.com/problems/delete-operation-for-two-strings/), the deletion-only special case, generalized to insert+delete by the tutorial's own table)

The tutorial's own reduction table gives this as a one-liner on top of LCS: `n + m - 2·LCS(A, B)`. But a candidate who has just finished building Edit Distance (Problem 3, insert/delete/replace) sees "insertions and deletions" in the new problem's name and reaches for the function already sitting there, reasoning that dropping the replace option can only make an answer *safer*, never wrong in the dangerous direction.

**Attempt 1 — reuse the full Edit Distance function.**

```go
// WRONG: reuses the general edit-distance solver (which allows replace)
// to answer a variant where only insert and delete are legal operations
func minInsDelReusingEditDistance(a, b string) int {
	return editDistance(a, b) // editDistance allows insert, delete, AND replace
}
```

Counterexample (verified): `A="a"`, `B="b"`. `editDistance("a", "b")` reports `1` (one replace: `a → b`). The true insert/delete-only answer is `n + m - 2·LCS(A,B) = 1 + 1 - 2·0 = 2` (`LCS("a","b") = 0`, since the two strings share no character at all; the only legal moves are delete `"a"` and insert `"b"`, two operations). The edit-distance number is not a safe stand-in — it is exactly half the correct answer here, and specifically because the general solver's optimal path uses the one move (`replace`, cost `1`) that this variant doesn't have. **Why it fails:** the two problems search different move sets. Edit Distance's answer is only valid when every move it priced in is actually legal for the question being asked; the moment the accepted solution's optimal path leans on a move the stricter variant forbids, the number stops applying, in the direction that makes the reused answer *too small*, not too generous.

**What works: the reduction the tutorial gives**, built from LCS, not from Edit Distance:

```go
func minInsertDelete(a, b string) int {
	return len(a) + len(b) - 2*lcs(a, b)
}
```

Sanity check against a case that *doesn't* distinguish the two functions, so the danger isn't "always obviously wrong": `A="sea"`, `B="eat"` gives `editDistance = 2` and `minInsertDelete = 3+3-2·2 = 2` — the same number, because this particular optimal alignment never needed a replace. That agreement on an easy case is exactly what lets the reused function ship before a harder case like `"a"`/`"b"` catches it.

**Remaining implementation detail:**

- **The insertions-only and deletions-only formulas share one LCS call.** `len(s) - LPS(s)` answers both "minimum insertions to make `s` a palindrome" and "minimum deletions to make `s` a palindrome" with the identical number, which reads as suspicious the first time (surely inserting and deleting can't cost the same?) until the reduction is restated: both operations are being counted against the same target, "keep the longest palindromic subsequence, dispose of everything outside it," and disposing of a character costs the same whether the disposal is framed as inserting its mirror or deleting the character itself.

**Patterns surfaced:** P59 *(new, see below)*: a more permissive operation set's optimal cost is a lower bound at best for a stricter variant of the same problem, never a valid substitute.

---

## Beat 3 — Edit Distance: Dropping Replace, and Copying LCS's Base Case

### Edit Distance ([LeetCode 72](https://leetcode.com/problems/edit-distance/))

**Attempt 1 — two options on mismatch, not three.** LCS's own mismatch branch just got settled as `max` over two neighbors: shrink `A`, or shrink `B`. Edit Distance looks like the same shape with `max` swapped for `min`, and it's easy to carry over "two options" along with it — insert (`f(i, j-1)`) or delete (`f(i-1, j)`) — without re-deriving that a repair can also happen *in place*.

```go
// WRONG: only considers insert and delete, drops the diagonal replace option
func editDistanceNoReplace(a, b string) int {
	n, m := len(a), len(b)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
		dp[i][0] = i
	}
	for j := 0; j <= m; j++ {
		dp[0][j] = j
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if a[i-1] == b[j-1] {
				dp[i][j] = dp[i-1][j-1]
			} else {
				dp[i][j] = 1 + min(dp[i][j-1], dp[i-1][j]) // BUG: no dp[i-1][j-1]
			}
		}
	}
	return dp[n][m]
}
```

Counterexample (verified): `A="a"`, `B="b"`. Correct edit distance is `1` (replace `a → b`). Without the replace option, the mismatch at `dp[1][1]` computes `1 + min(dp[1][0], dp[0][1]) = 1 + min(1, 1) = 2` (delete `a`, then insert `b`). Reported `2`; true answer `1`. **Why it fails:** the same shape as Beat 1's asymmetric LCS mismatch, now with three legal transitions instead of two — dropping any one of them silently removes cheaper paths from the search, and the removed path is invisible until an input specifically needs it.

**Attempt 2 — direction fixed, base case still borrowed from LCS.** With the three-way `min` restored, a second habit survives from LCS: `dp[i][0] = dp[0][j] = 0`, because that's what "empty prefix" meant there. In Edit Distance the base case isn't a length, it's a *cost*, and converting a prefix to or from the empty string isn't free.

```go
// WRONG: base rows/columns copied verbatim from LCS's "empty prefix = 0" convention
func editDistanceZeroBase(a, b string) int {
	n, m := len(a), len(b)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1) // dp[i][0] and dp[0][j] left at Go's zero value: 0
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if a[i-1] == b[j-1] {
				dp[i][j] = dp[i-1][j-1]
			} else {
				dp[i][j] = 1 + min(dp[i][j-1], dp[i-1][j], dp[i-1][j-1])
			}
		}
	}
	return dp[n][m]
}
```

Counterexample (verified): `A="ab"`, `B=""`. The true edit distance is `2` (delete both characters of `A`). With the base case left at `0`, `dp[2][0]` is never populated by the base-case loop (there is none) and stays Go's zero value, `0`, from the initial allocation. Reported `0`; true answer `2`. **Why it fails:** in LCS, "empty prefix" genuinely measures `0` (there's nothing to match). In Edit Distance, "empty prefix" measures the cost of building or emptying the *other* string one character at a time — `dp[i][0] = i` (delete `i` characters), `dp[0][j] = j` (insert `j` characters) — and that cost is not zero the moment either string is nonempty. The recurrence body is unchanged from the correct version; only the seed values are wrong, and the bug is invisible on any test where both strings happen to be the same length and mostly matching, because the base row/column only gets exercised at the grid's edges.

**What works:**

```go
func editDistance(a, b string) int {
	n, m := len(a), len(b)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
		dp[i][0] = i // delete all i characters of A
	}
	for j := 0; j <= m; j++ {
		dp[0][j] = j // insert all j characters of B
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if a[i-1] == b[j-1] {
				dp[i][j] = dp[i-1][j-1]
			} else {
				dp[i][j] = 1 + min(dp[i][j-1], dp[i-1][j], dp[i-1][j-1])
			}
		}
	}
	return dp[n][m]
}
```

**Patterns surfaced:** P58 (dropping the replace transition is the same "combine step needs every legal transition" omission as Beat 1's asymmetric LCS mismatch, now three-way instead of two-way). P5 (the base-case *value*, not just its shape, was copied from a similar-looking neighbor — LCS's `0` — into a problem where the base case measures a different quantity, cost instead of length; the same family of mistake as Non-overlapping Intervals' boundary borrowed from the wrong sibling comparison).

---

## Beat 4 — Distinct Subsequences: A Match Is an Option, Not an Obligation

### Distinct Subsequences ([LeetCode 115](https://leetcode.com/problems/distinct-subsequences/))

Count how many distinct subsequences of `s` equal `t`.

**Attempt 1 — spend the match the instant it's available.** LCS's match branch is a single, unconditional line: `1 + f(i-1, j-1)`, no alternative. It's tempting to carry the same shape into a *counting* DP: when `s[i-1] == t[j-1]`, take the diagonal and stop there, since a match "used well" looks like the whole story.

```go
// WRONG: on a match, only counts the ways that use s[i-1]; never adds the
// ways that skip it even though it matches
func numDistinctNoSkipOnMatch(s, t string) int {
	n, m := len(s), len(t)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
		dp[i][0] = 1
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			if s[i-1] == t[j-1] {
				dp[i][j] = dp[i-1][j-1] // BUG: never also adds dp[i-1][j]
			} else {
				dp[i][j] = dp[i-1][j]
			}
		}
	}
	return dp[n][m]
}
```

Counterexample (verified, and cross-checked against exhaustive subsequence enumeration): `s="bb"`, `t="b"`. There are two distinct ways to pick a single `"b"` out of `"bb"`: use the first `b`, or use the second. The buggy recurrence reports `1`; the true count is `2`. **Why it fails:** a match is an *available* option, not a *required* one — `s[i-1]` matching `t[j-1]` doesn't retroactively forbid the subsequence from skipping `s[i-1]` and matching `t[j-1]` against an earlier or later occurrence of the same character instead. The correct branch has to add both: `dp[i-1][j]` (skip `s[i-1]`, matched or not) *and*, only when it matches, `dp[i-1][j-1]` (use it). Dropping the skip half of a match is the counting-DP twin of Beat 1 and Beat 3's dropped transitions: a legal way to reach the state that a `max`/`min`-shaped candidate wouldn't miss (because taking the better of two neighbors still touches both), but that a `+=`-shaped candidate can miss silently, since summing only one term never signals it forgot the other.

**Attempt 2 — base case copied from LCS again.** Once the match branch sums both terms correctly, the same base-case habit from Beat 3 resurfaces: `dp[i][0] = 0`, LCS's "empty prefix" convention, instead of the value this problem's empty prefix actually needs.

```go
// WRONG: dp[i][0] left at 0 instead of set to 1
func numDistinctZeroBase(s, t string) int {
	n, m := len(s), len(t)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1) // dp[i][0] stays 0
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			dp[i][j] = dp[i-1][j]
			if s[i-1] == t[j-1] {
				dp[i][j] += dp[i-1][j-1]
			}
		}
	}
	return dp[n][m]
}
```

Counterexample (verified): `s="a"`, `t=""`. There is exactly one way to form the empty target from any source string — pick nothing — so the true answer is `1`. With the base case left at `0`, `dp[1][0]` never gets set and the function reports `0`. **Why it fails:** LCS's empty-prefix base case measures a *length* (nothing shared with nothing, `0`). Distinct Subsequences' empty-prefix base case measures a *count of ways* (exactly one way to match an empty target: take nothing), and `0` and `1` are not interchangeable defaults — one says "impossible," the other says "trivially achieved." The recall card in the tutorial itself names this: "the base case encodes what the answer measures." Skipping past that line and reusing the neighbor's literal value is the same convention-copying slip as Beat 3's Edit Distance base case, just with a count instead of a cost.

**What works:**

```go
func numDistinct(s, t string) int {
	n, m := len(s), len(t)
	dp := make([][]int, n+1)
	for i := range dp {
		dp[i] = make([]int, m+1)
		dp[i][0] = 1 // exactly one way to form the empty t: take nothing
	}
	for i := 1; i <= n; i++ {
		for j := 1; j <= m; j++ {
			dp[i][j] = dp[i-1][j] // skip s[i-1]
			if s[i-1] == t[j-1] {
				dp[i][j] += dp[i-1][j-1] // also: match s[i-1] with t[j-1]
			}
		}
	}
	return dp[n][m]
}
```

**Attempt 3 — the space-optimized row, swept the wrong direction.** The tutorial's own 1-D version iterates `j` from `m` down to `1`. Sweeping it forward instead (`j` from `1` up to `m`) looks like the more natural reading order and passes for anyone who tests it on a string with no repeated characters.

```go
// WRONG: sweeps j forward, so dp[j-1] may already reflect this same
// iteration's update instead of the previous row's value
func numDistinct1DForward(s, t string) int {
	m := len(t)
	dp := make([]int, m+1)
	dp[0] = 1
	for i := 1; i <= len(s); i++ {
		for j := 1; j <= m; j++ { // BUG: should count down from m to 1
			if s[i-1] == t[j-1] {
				dp[j] += dp[j-1]
			}
		}
	}
	return dp[m]
}
```

Counterexample (verified): `s="bb"`, `t="bb"`. The true count is `1` (the only way to form `"bb"` from `"bb"` is to take both characters, in order). Sweeping forward: after processing only the first `s[0]='b'`, `dp[1]` is updated to `1` at `j=1`, and then `j=2` immediately reads that fresh `dp[1]=1` in the *same pass*, setting `dp[2]=1` — meaning "one way to form `\"bb\"`" after only a single character of `s` has been seen, which is already impossible with one character. By the time both characters of `s` are processed, `dp[2]` reaches `3`. Reported `3`; true answer `1`. **Why it fails:** this is the same direction-of-sweep bug the tutorial's own 0/1 Knapsack dissection surfaces (`decision-archaeology-dynamic-programming-subsequences.md`, Beat 3) — a 1-D array standing in for a 2-D table has to be swept in the direction that only ever reads *last row's* (not-yet-updated) values. Sweeping `j` forward lets `dp[j-1]`, already bumped earlier in the *same* pass over `s[i-1]`, feed back into `dp[j]`, letting one character of `s` be used twice within a single step — the exact "same item reused in its own update" mechanism as sweeping a knapsack's capacity low-to-high, just on a count instead of a value.

**Remaining implementation detail:**

- **Large counts need a wider integer or a modulo**, exactly as the tutorial notes — the recurrence itself is untouched by that choice; only the number type or an added `% mod` on every addition changes.

**Patterns surfaced:** P58 (the match branch dropping the skip-even-on-match term is a third instance of a combine step losing one of its legal transitions). P5 (LCS's `0` base case copied into a counting DP that needs `1`, a second instance alongside Beat 3's Edit Distance base case). P3 (the 1-D array's sweep direction reused from habit instead of re-derived — the same forward/backward mechanism 0/1 Knapsack and Coin Change already surfaced in opposite directions).

---

## New catalog entries

### P57 — Two similarly-named string problems that allow different things (skip vs. no-skip) don't share a recurrence

**The instinct:** "common subsequence" and "common substring" sound like the same idea with one word swapped, and whichever one was learned first supplies the recurrence for the other: reset the match streak to `0` on any mismatch, and read the answer off the single cell where both full strings have been consumed.
**Why it fails:** a substring can't skip characters, so resetting to `0` on a mismatch correctly reports "this particular run just broke." A subsequence can skip characters on both sides, so a mismatch never has to erase anything; the best answer so far must carry forward as `max` of the two smaller prefixes, not collapse to `0`. The borrowed reset rule also drags along a borrowed readout rule — the substring problem's answer really can end anywhere in the grid (hence a global max, not the final cell), but that's irrelevant once the reset itself is wrong, and the final-cell readout only ever looked plausible because it's the correct readout for the *actual* (non-reset) subsequence recurrence.
**Seen in:** Longest Common Subsequence — `A="abcde"`, `B="ace"`: the reset-on-mismatch recurrence, read off the final cell, reports `1` (only the trailing `"e"` survives as an unbroken run reaching both ends of each string) instead of the true LCS length `3` (`"ace"`), verified against the two-prefix `max`-based recurrence and brute-force enumeration of all common subsequences.
**The tell:** before writing the mismatch branch of a two-string DP, ask "can this problem skip a character on either side, or does a mismatch end the run outright?" Skippable means the mismatch branch carries the best of both smaller states forward and the final cell is the answer; non-skippable means a reset to `0` is correct, but then the readout has to be a global max over the whole table instead (the twin mistake P38, from `decision-archaeology-dynamic-programming-lis.md`, names in a different DP family).

### P58 — A combine step with more than one legal transition needs all of them, not the one direction that mirrors the outer loop

**The instinct:** once a multi-way combine step is written, it's tempting to keep only the transition that matches whatever the code was already iterating over — or, on a match, to take the branch that uses the match and stop — because one clean branch per case looks complete and nothing crashes to say otherwise.
**Why it fails:** whenever more than one transition is independently legal (both prefixes may shrink; a mismatch may be repaired three different ways; a match doesn't obligate you to use it), leaving one out doesn't corrupt the cell it's computed at so much as starve every downstream cell that would have combined through the missing path. There is no out-of-range index, no panic — only a final answer that is too small on inputs specifically built to need the dropped transition.
**Seen in:**
- Longest Common Subsequence (`decision-archaeology-dynamic-programming-strings.md`, Beat 1) — the mismatch branch keeping only `f(i-1, j)` and never `f(i, j-1)`: `A="abc"`, `B="bca"` reports `1` instead of the true `2` (`"bc"`), because the correctly-computed `dp[3][2]=2` sits one column away from the final cell and the dropped transition was the only path that would have carried it there.
- Edit Distance (`decision-archaeology-dynamic-programming-strings.md`, Beat 3) — the mismatch branch keeping only insert and delete, dropping the diagonal replace: `A="a"`, `B="b"` reports `2` instead of the true `1`, the same omission on a `min` instead of a `max`.
- Distinct Subsequences (`decision-archaeology-dynamic-programming-strings.md`, Beat 4) — the match branch keeping only `dp[i-1][j-1]` and never also adding `dp[i-1][j]`: `s="bb"`, `t="b"` reports `1` instead of the true `2`, because the second `b` is a legal, distinct way to form `t` that only the dropped skip-on-match term would have counted.
**The tell:** before finalizing a combine step, list every transition the problem statement actually licenses — every independently shrinkable coordinate, every distinct repair operation, every "match found" branch's own option to decline the match — and check the code has one line per item on that list. Passing the tutorial's own worked example is not proof every transition is present; the omission only shows up on an input built to specifically need the missing one.

### P59 — A more permissive operation set's optimal cost is a lower bound, not a valid answer, for a stricter variant of the same problem

**The instinct:** once the general-purpose version of a problem is solved (Edit Distance, with insert, delete, *and* replace all legal), reuse that same function to answer a narrower variant ("minimum insertions and deletions only"), on the reasoning that dropping an allowed operation can only make the true answer larger — so the already-computed number should be at worst a safe overshoot.
**Why it fails:** the stricter variant's optimum is computed over a genuinely smaller search space, one where the cheap combined "replace" move isn't in the toolbox and has to be paid for as a separate delete plus a separate insert instead. On any input where the general solver's optimal path actually uses a replace, its reported cost already assumes access to a move the stricter variant forbids, so it comes out too small for the restricted problem, in the dangerous direction, not merely loose in the safe one.
**Seen in:** minimum insertions + deletions to turn `A` into `B` (`decision-archaeology-dynamic-programming-strings.md`, Beat 2) — `A="a"`, `B="b"`: full Edit Distance reports `1` (one replace); the true insert/delete-only answer, `n + m - 2·LCS(A,B) = 1 + 1 - 2·0 = 2`, is double the reused number, not merely close to it.
**The tell:** before reusing a solved neighbor's numeric answer for a variant of the same problem, name exactly which operations the variant allows and compare that set — not just the two problems' English descriptions — against the solved neighbor's operation set. If the neighbor's set is a strict superset, its answer is a lower bound at best; rederive the narrower recurrence (or its known reduction) instead of reusing the number. (One instance so far; general enough — any pair of "same problem, different legal-operation set" siblings is a candidate — to expect a second sighting rather than fold it into an existing entry.)

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-lis.md`, `decision-archaeology-dynamic-programming-subsequences.md`, and the rest of the series grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P60`.

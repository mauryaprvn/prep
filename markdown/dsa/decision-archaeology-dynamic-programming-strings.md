# Decision Archaeology: Two-Prefix String DP

Companion to `dynamic-programming-strings.md`. That note builds the two-prefix `(i, j)` string family up one variation at a time — LCS's `max`, Edit Distance's `min`, Distinct Subsequences' sum — and states, as a checklist, that what changes between siblings is *what a match proves* and *what a mismatch allows*. This note plays the candidate who has just been handed that checklist and is filling it in for the first time: the reading of "match/mismatch" that feels obvious, the verified input that shows it answers a different question than the one asked, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-priority-queue.md`, and `decision-archaeology-dynamic-programming-partition.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which two-prefix DP family member it is (LCS, Edit Distance, Distinct Subsequences, or Longest Common Substring).
2. Play the candidate — write the reading of the recurrence that looks like the most natural translation of "match" or "mismatch," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

All counterexamples below were computed with a small Python harness, not derived by hand, before being written up.

---

## Beat 1 — A Mismatch Isn't A Coin Flip Between Two Single-Directional Walks

### Longest Common Subsequence ([LC 1143](https://leetcode.com/problems/longest-common-subsequence/))

`f(i, j)` = LCS length of `A[0..i-1]` and `B[0..j-1]`; on a mismatch the tutorial's recurrence takes `max(f(i-1, j), f(i, j-1))` — try dropping from *either* side and keep the better result.

**Attempt — collapse the two-way `max` into a single deterministic walk, the same single merge-style pass that solves "merge two sorted arrays" elsewhere in this series.** Two strings, two pointers, advance one when they disagree — that shape is trained hard by the two-pointer tutorials, and a mismatch here looks exactly like the moment a merge walk decides which side to advance. Picking a fixed rule ("on a mismatch, always advance `A`'s pointer") avoids ever branching, which reads as a simplification, not a shortcut around the actual recurrence.

```go
// WRONG: never tries skipping B — always advances A on a mismatch
func lcsAlwaysSkipA(a, b string) int {
    i, j, count := 0, 0, 0
    for i < len(a) && j < len(b) {
        if a[i] == b[j] {
            count++
            i++
            j++
        } else {
            i++ // mechanically retire A's pointer, never B's
        }
    }
    return count
}
```

Counterexample (verified): `A = "abc"`, `B = "cab"`. The true LCS is `2` (`"ab"`: `A`'s `a` at index 0, `b` at index 1; `B`'s `a` at index 1, `b` at index 2 — both increasing). Always-skip-`A`'s trace: `i=0,j=0`: `'a'` vs `'c'`, mismatch, advance `i`. `i=1,j=0`: `'b'` vs `'c'`, mismatch, advance `i`. `i=2,j=0`: `'c'` vs `'c'`, match, `count=1`, both advance; `i=3` exits the loop. Reported: `1`. The walk permanently gave up on `A`'s `'a'` the instant it saw `'c'` in `B`, never considering that skipping `B`'s `'c'` instead (not `A`'s `'a'`) was the move that actually led to the real answer.

The mirror mistake is not a restatement of the same bug on the same input — it fails independently, for its own reason: **always advance `B`'s pointer instead.** On `A = "cab"`, `B = "abc"` (the same two strings, roles swapped), always-skip-`B` traces `i=0,j=0`: `'c'` vs `'a'`, mismatch, advance `j`. `i=0,j=1`: `'c'` vs `'b'`, mismatch, advance `j`. `i=0,j=2`: `'c'` vs `'c'`, match, `count=1`; `j=3` exits. Reported: `1`. True answer is again `2` (`"ab"`: `A`'s `a` at 1, `b` at 2; `B`'s `a` at 0, `b` at 1).

**Why both fail the same way:** a merge-of-two-sorted-sequences walk is only safe because the two sequences are sorted — the pointer you'd retire on a mismatch is provably never going to produce a smaller merged value later. Two arbitrary strings carry no such guarantee: the character a fixed rule commits to skipping might be exactly the one a *different* alignment needed to keep. There is no side that is "provably" safe to always retire, which is why the recurrence has to try both and take the best, not pick one by convention.

**What survives: the tutorial's own `max` over both drops**, reproduced from `dynamic-programming-strings.md` unchanged — this dissection doesn't diverge from it:

```go
if a[i-1] == b[j-1] {
    dp[i][j] = 1 + dp[i-1][j-1]
} else {
    dp[i][j] = max(dp[i-1][j], dp[i][j-1]) // try dropping either side
}
```

**Patterns surfaced:** P8 (borrowing the converging single-pass merge template — correct for sorted sequences — onto two strings with no sortedness guarantee, without re-deriving that a mismatch here needs both branches explored, not one committed to).

---

## Beat 2 — The Mismatch Rule, Not The Match Rule, Decides What's Being Measured

### Longest Common Substring vs. Longest Common Subsequence

Same `(i, j)` state, same character comparison, same match action (`1 + dp[i-1][j-1]`) — the tutorial's own "boundary" section names the one thing that's supposed to change: subsequences may skip characters, substrings may not, so a mismatch has to mean something different in each.

**Attempt 1 — solve the substring problem (contiguous run) with LCS's mismatch rule, since the two recurrences look almost identical anyway.** Having just internalized "on a mismatch, carry forward the best of the two neighbors," reapplying that exact line to a problem whose name also starts with "Longest Common" reads as reuse, not as a mistake — the state, the loop bounds, and the match branch are all letter-for-letter the same code.

Counterexample (verified): `A = "abcde"`, `B = "aecdb"`. The true longest common **substring** is `2` (`"cd"`: contiguous in both — `A[2:4]`, `B[2:4]`). Filling the table with LCS's carry-forward mismatch rule and reading the corner `dp[5][5]` (as the tutorial's LCS code does) gives `3` — it has quietly solved the *subsequence* question instead (`"acd"`: `A`'s `a,c,d` at indices `0,2,3`; `B`'s at `0,2,3` — a valid subsequence in both, but not contiguous in either). The code runs, returns a plausible integer, and nothing distinguishes it from a correct answer to the problem actually asked.

**Attempt 2 — fix the recurrence (reset to `0` on a mismatch, correctly), but keep reading the answer out of the DP's last-filled corner cell, exactly like every other problem in this family does.** Every sibling in Beat 1–3 of the tutorial (LCS, Edit Distance, Distinct Subsequences) reads its final answer from `dp[n][m]` — it is the cell the nested loops finish on, and habit says "the last thing computed is the answer."

Counterexample (verified), same strings: with the reset-on-mismatch rule correctly in place, `dp[5][5] = 0` (`A`'s last char `'e'` and `B`'s last char `'b'` don't match, and neither one is the tail of the winning run). The true answer, `2`, sits at `dp[4][4]` (`A`'s `'d'` against `B`'s `'d'`, the end of the `"cd"` run) — nowhere near the corner. Reading only the corner reports `0`, not merely a wrong number but the *most* wrong number possible for this input: it misses the best run entirely.

**Why both fail, and why they're two separate mistakes:** a substring can't have gaps, so a mismatch has to break the run — reset to `0`, not carry a value forward past the break (Attempt 1's bug). But once runs can break, the winning run can *end* at any cell in the table, not just the bottom-right corner reached after both strings are fully consumed — so the readout has to be a running max over every cell, not the last one filled (Attempt 2's bug, independent of the first).

**What survives: reset on mismatch, and take the answer from a running max, not the corner** — the tutorial's own `longestCommonSubstring`, reproduced unchanged:

```go
for i := 1; i <= n; i++ {
    for j := 1; j <= m; j++ {
        if a[i-1] == b[j-1] {
            dp[i][j] = 1 + dp[i-1][j-1]
            best = max(best, dp[i][j]) // the run can end here — record it now
        }
        // mismatch: dp[i][j] stays 0 (Go's zero value) — the run is broken, not carried
    }
}
return best
```

**The mirror direction, for completeness:** using the substring's reset-to-`0` rule to answer the *subsequence* question on the same pair caps the table's global max at `2` — the true subsequence answer is `3`. Neither rule is "more correct" in isolation; each is exactly right for the question its own problem statement asks and wrong for the other.

**Patterns surfaced:** P47 (new — the mismatch rule, not the match rule, is what decides contiguity vs. skippability, and the two recurrences are otherwise identical enough to trigger memorized reuse; see `pitfall-patterns.md`), P38 (confirmed in a second, unrelated family — the tutorial's own LIS note already carries the first instance — that a state anchored to "ending exactly here" needs a global-max readout the instant the objective is allowed to end anywhere, not the last cell a habitual fill order happens to finish on).

---

## Beat 3 — A Compound Operation Still Has Its Own Price Tag

### Edit Distance ([LC 72](https://leetcode.com/problems/edit-distance/))

`f(i, j) = f(i-1, j-1)` on a match; on a mismatch, `1 + min(f(i, j-1), f(i-1, j), f(i-1, j-1))` — insert, delete, or replace, each one unit of cost.

**Attempt — drop replace from the `min`, on the reasoning that it's redundant: replacing a character has the same *effect* as deleting it and then inserting the correct one, and both of those are already in the `min`.** This is not a careless slip; it's an argument that sounds like it's simplifying the model without changing what it can express — "replace" doesn't let you reach any string a combination of insert and delete couldn't already reach, so leaving it out of the `min` looks like removing a redundant branch, not a real option.

```go
// WRONG: "replace is just delete+insert, so it's already covered"
if a[i-1] == b[j-1] {
    dp[i][j] = dp[i-1][j-1]
} else {
    dp[i][j] = 1 + min(dp[i][j-1], dp[i-1][j]) // insert, delete — no replace
}
```

Counterexample (verified), the smallest possible case: `A = "a"`, `B = "b"`. The true edit distance is `1` — one replace. Without the replace term: `dp[1][1] = 1 + min(dp[1][0], dp[0][1]) = 1 + min(1, 1) = 2` — reported `2`, exactly double the true cost. The tutorial's own worked example confirms the same shape at larger scale: `A = "horse"`, `B = "ros"` reports `4` without replace, against the true `3`.

**Why it fails:** "redundant" was true about *reachability* — nothing replace can do is otherwise impossible — and false about *cost*. Delete-then-insert is two unit-cost operations; replace is one. The `min` is choosing the cheapest repair for a single mismatched position, and the cheapest repair was always the one-operation option; removing it doesn't shrink the search space to an equivalent one; it forces every single mismatch to be paid for at double price, silently, with no operation left in the model that costs less.

**What survives: keep all three terms** — the tutorial's own recurrence, unchanged:

```go
if a[i-1] == b[j-1] {
    dp[i][j] = dp[i-1][j-1]
} else {
    dp[i][j] = 1 + min(dp[i][j-1], dp[i-1][j], dp[i-1][j-1]) // insert, delete, replace
}
```

**Patterns surfaced:** P48 (new — a compound operation's *effect* being reachable through simpler already-modeled operations says nothing about whether it's *cheaper* than that combination once each move has its own unit cost; see `pitfall-patterns.md`).

---

## Beat 4 — Counting Ways Is Addition, Not A Contest

### Distinct Subsequences ([LC 115](https://leetcode.com/problems/distinct-subsequences/))

`f(i, j)` = number of ways to form `t[0..j-1]` from `s[0..i-1]`. On a match, `s[i-1]` can be used (`f(i-1, j-1)`) or skipped (`f(i-1, j)`) — both are genuinely separate ways to form the same target, so they're combined by **sum**.

**Attempt — combine the two match-branch options with `max`, carried straight over from LCS and Edit Distance, the two immediately preceding problems in this exact family.** Every other line transfers cleanly: same `(i, j)` state, same `s[i-1] == t[j-1]` comparison, same "use it or skip it" framing of a match. LCS took the better of two options with `max`; Edit Distance took the cheaper of three with `min`. Nothing about the state or the comparison visibly signals that this sibling needs a different combine operator altogether — the recurrence *looks* like one more optimization problem in the same shape.

```go
// WRONG: max instead of sum — "best of the two options," not "every way summed"
dp[i][j] = dp[i-1][j] // skip s[i-1]
if s[i-1] == t[j-1] {
    dp[i][j] = max(dp[i][j], dp[i-1][j-1]) // match, but only if it's "better"
}
```

Counterexample (verified), the smallest possible case: `s = "aa"`, `t = "a"`. The true count is `2` — either the first `'a'` or the second `'a'` in `s` forms `t`, and both are genuinely distinct subsequences (they use different characters, even though the characters are equal). With `max` instead of sum: `dp[1][1] = max(dp[0][1]=0, dp[0][0]=1) = 1`. `dp[2][1] = max(dp[1][1]=1, dp[1][0]=1) = 1`. Reported: `1` — one of the two valid ways has silently vanished. The tutorial's own worked example shows the gap widening with scale: `s = "rabbbit"`, `t = "rabbit"` reports `1` under `max` against the true `3` (one per choice of which of the three `b`s is skipped).

**Why it fails:** `max`/`min` are for collapsing several ways of reaching a state down to the single *best* one, discarding the rest as no longer needed — appropriate when the question is "what is the best value achievable," wrong when the question is "how many distinct ways are there," because every one of those ways is itself a valid, separately countable answer. Using `max` here doesn't just under-count; it structurally throws away every match-branch count whenever the skip-branch count happens to be numerically at least as large, which — for a plain occurrence count seeded at `dp[i][0] = 1` — is most of the table.

**What survives: sum the two branches** — the tutorial's own recurrence, unchanged:

```go
dp[i][j] = dp[i-1][j] // skip s[i-1]
if s[i-1] == t[j-1] {
    dp[i][j] += dp[i-1][j-1] // also: match s[i-1] with t[j-1] — a separate way, not a better one
}
```

**Patterns surfaced:** P49 (new — a counting DP's combine step is addition because every branch is a separately valid answer, not competition between branches for a single best one; the state shape and match/mismatch split can be identical to a neighboring optimization DP's right up until this one line, which is exactly what makes the wrong operator easy to carry over unexamined; see `pitfall-patterns.md`).

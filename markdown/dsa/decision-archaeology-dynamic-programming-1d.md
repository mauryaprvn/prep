# Decision Archaeology: Dynamic Programming — 1-D

Companion to `dynamic-programming.md` (the four-step pipeline: recursion → memoization → tabulation → space optimization) and `dynamic-programming-1d.md` (Frog Jump, Frog Jump with K, House Robber, House Robber II). Those notes teach the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, and `decision-archaeology-sliding-window.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code and cross-checked against a brute-force / independently-correct reference — not eyeballed. Go is the tutorial's language; some traces below use Python only to search for and verify counterexamples quickly, with the resulting numbers then re-traced by hand against the Go recurrence.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which "tweak" from `dynamic-programming-1d.md`'s table it turns on.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — boundaries, base cases, and domain assumptions the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Counting Becomes Optimizing: Frog Jump

Stair `i` costs `|heights[i] - heights[j]|` to jump to from `j ∈ {i-1, i-2}`. Minimize total energy from stair `0` to stair `n-1`.

**Attempt 1 — walk forward, and at each position take whichever single next jump (one step or two) has the cheaper *immediate* edge.** This reads like a direct implementation of "minimize energy": at every position you have exactly two options in front of you, so compare their costs right now and take the smaller one. It doesn't feel like a guess — it feels like greedily applying the same `min` the recurrence itself uses, just walked forward instead of filled into a table.

```go
// WRONG: a local walker, not the DP — compares only the next edge, never the accumulated path
func frogJumpGreedyWalk(h []int) int {
	pos, total := 0, 0
	for pos < len(h)-1 {
		opt1 := abs(h[pos+1] - h[pos])
		if pos+2 >= len(h) {
			total += opt1
			pos++
			continue
		}
		opt2 := abs(h[pos+2] - h[pos])
		if opt2 <= opt1 {
			total += opt2
			pos += 2
		} else {
			total += opt1
			pos++
		}
	}
	return total
}
```

Counterexample (verified): `h = [41, 24, 50, 13]`. From stair 0: the two-step jump to stair 2 costs `|50-41|=9`, cheaper than the one-step jump to stair 1 (`|24-41|=17`), so the walker takes it. From stair 2, only a one-step jump exists (stair 4 doesn't exist), costing `|13-50|=37`. Total: `9 + 37 = 46`. The true minimum, confirmed by filling the actual DP table, is `28`, via `0 → 1 → 3`: `|24-41| + |13-24| = 17 + 11 = 28`. **Why the instinct is wrong:** comparing only the next edge treats stair 1 as "not worth visiting" because `17 > 9` — but it never asks what stair 1 *enables*. The one-step jump that looks locally expensive lands somewhere that happens to be extremely close to the final stair (`|13-24|=11`), while the locally cheap two-step jump strands you at a stair (50) that's far from everything left. A single edge cost carries no information about what the *next* edge from that landing spot will cost — which is exactly why the DP doesn't decide stair-by-stair from the front; it accumulates `f(i-1)` and `f(i-2)` and looks at the *sum*, never just the newest edge.

**What survives: accumulate, don't walk — `f(i) = min(f(i-1) + edge, f(i-2) + edge)`**, the recurrence the tutorial derives. It never asks "is this edge cheap," only "is this total cheap," which is the only question that actually answers the problem.

**Attempt 2 — right recurrence, wrong wiring: take the min of the predecessor *values* first, then add one shared edge cost.** Once take/min is accepted, a plausible slip when translating the recurrence into code is to compute `min(f(i-1), f(i-2))` first — "which predecessor is cheaper to have already reached" — and then add a single edge cost to whichever one wins, instead of adding *each* predecessor's own edge cost before comparing.

```go
// WRONG: min of predecessor states computed before pairing each with its own edge
func frogJumpSharedEdge(h []int) int {
	n := len(h)
	f := make([]int, n)
	for i := 1; i < n; i++ {
		best := f[i-1]
		if i > 1 && f[i-2] < best {
			best = f[i-2]
		}
		f[i] = best + abs(h[i]-h[i-1]) // BUG: always uses the i-1 edge, even if i-2 won
	}
	return f[n-1]
}
```

Counterexample (verified): `h = [10, 100, 11]`. `f[1] = f[0] + |100-10| = 90` (only option). At `i=2`: the buggy code picks `min(f[0]=0, f[1]=90) = 0` (predecessor `0`), then adds the edge for predecessor `1` anyway — `|11-100|=89` — giving `f[2] = 0 + 89 = 89`. The correct recurrence pairs each predecessor with *its own* edge: `min(f[1] + |11-100|, f[0] + |11-10|) = min(90+89, 0+1) = 1`. Buggy: `89`. Correct: `1`. **Why it fails:** `f(i-2)` and `f(i-1)` are reached by physically different jumps, so they carry different edge costs into stair `i` — a two-stair jump from `i-2` and a one-stair jump from `i-1` almost never cost the same amount. Deciding "which predecessor's *state* is cheaper" and only afterward picking *an* edge cost silently assumes the edge is the same regardless of which branch won — true only by coincidence, never by the problem's structure.

**Remaining implementation details:**

- **The `if i > 1` guard is a domain check, not a style choice.** Without it, `i=1` would read `h[i-2] = h[-1]`, which Go rejects at runtime (an index-out-of-range panic on a negative index), not a subtly wrong number — this is one of the loud-failure boundaries, not a silent one. Restating the guard from the problem's own shape ("stair 1 has only one possible predecessor") is what makes the omission visible before it ever runs.
- **Sign and magnitude never matter.** The recurrence only ever computes `min` over sums of absolute differences; nothing about it assumes the heights are non-negative or distinct. A variant with negative or floating-point heights would need no change to the math, only to whatever numeric type carries the values.

**Patterns surfaced:** P9 (the greedy walker has no exchange argument at all — a locally cheaper edge does not compose into a globally cheaper path, which is exactly why this problem needs the accumulate-every-path DP rather than a smarter greedy rule; the same failure family as Coin Change's `{1,3,4}` counterexample, now on a cost-minimization shape instead of a count-minimization one). P20 *(new, see below)* — combining across DP branches by ranking the bare predecessor states before pairing each with its own transition cost, instead of ranking the *combined* (state + its own cost) values.

---

## Beat 2 — Widening the Window: Frog Jump with K

Same problem, but the frog may jump `1..k` stairs ahead instead of exactly `1` or `2`.

**Attempt 1 — reuse Frog Jump's two-variable space optimization, on the theory that a DP still "only needs the last couple of values."** House Robber and Frog Jump both collapse cleanly to two rolling variables, so it's a natural assumption that any 1-D DP whose recurrence looks similar collapses the same way — the window "widening" from 2 to `k` doesn't visibly change what you'd write if you're pattern-matching the *shape* of the code rather than re-deriving how far back it reads.

```go
// WRONG: only remembers the last 2 dp values, regardless of k
func frogJumpKTwoVar(h []int, k int) int {
	n := len(h)
	prev2, prev1 := -1, 0 // -1 marks "doesn't exist yet"
	for i := 1; i < n; i++ {
		best := prev1 + abs(h[i]-h[i-1])
		if prev2 != -1 {
			if cand := prev2 + abs(h[i]-h[i-2]); cand < best {
				best = cand
			}
		}
		prev2, prev1 = prev1, best
	}
	return prev1
}
```

Counterexample (verified): `h = [10, 50, 50, 5]`, `k = 3`. Filling the real `O(n·k)` table: `f[0]=0`, `f[1]=40`, `f[2]=min(f[1]+0, f[0]+40)=40`, `f[3]=min(f[2]+45, f[1]+45, f[0]+5)=5` — the winning path is the direct 3-stair jump `0 → 3`, costing `|5-10|=5`. The two-variable version only ever remembers `f[1]` and `f[2]` by the time it reaches `i=3`; `f[0]` has already aged out of a 2-slot window, so it never considers the jump that actually wins. It reports `min(40+45, 40+45) = 85`. **Why it fails:** with a 2-step frog, two variables are exactly enough because the recurrence never reads anything older than `i-2`. With a `k`-step frog, `f(i)` may read all the way back to `f(i-k)` — a value that's `k-1` steps old can still be the cheapest predecessor, because "old" and "cheap to reach" are unrelated to "close in height to `h[i]`." Collapsing to two variables isn't a smaller version of the same trick; it silently discards exactly the states the wider window was introduced to keep.

**What survives:** either the full `O(n)`-space table, or — since only the *last k* values are ever read — a ring buffer of size `k` (`dp[i % k]`), exactly as the tutorial derives. The space bound is `O(k)`, not `O(1)`, and `k` has to appear in that bound out loud.

**Attempt 2 — since window-min DP uses a monotonic deque, use one here too, keyed on the smallest `dp[p]` in the window.** The tutorial's related "window-min DP" family (`dp[i] = cost[i] + min dp[p]`) gets an `O(n)` deque. Frog Jump K *looks* like the same shape — a window of at most `k` predecessors, want the cheapest one — so reaching for the same deque, and just swapping in `|h[i]-h[p]|` for the fixed cost, reads as a natural upgrade from `O(n·k)` to `O(n)`.

```go
// WRONG: deque keyed only on dp[p], as if the score didn't also depend on h[i]
func frogJumpKDeque(h []int, k int) []int {
	n := len(h)
	f := make([]int, n)
	dq := []int{0} // indices, increasing dp value
	for i := 1; i < n; i++ {
		for len(dq) > 0 && dq[0] < i-k {
			dq = dq[1:]
		}
		p := dq[0] // "cheapest" predecessor by dp value alone
		f[i] = f[p] + abs(h[i]-h[p])
		for len(dq) > 0 && f[dq[len(dq)-1]] >= f[i] {
			dq = dq[:len(dq)-1]
		}
		dq = append(dq, i)
	}
	return f
}
```

Counterexample (verified): `h = [5, 43, 48, 8, 9]`, `k = 2`. The real DP table is `f = [0, 38, 43, 73, 74]` — the winning path to stair 4 goes `0 → 1 → 3 → 4` (`38 + 35 + 1 = 74`). Tracing the deque version: by `i=4` the window is `{2, 3}`, and `f[2]=43 < f[3]=73`, so the deque's front is `p=2` (the cheaper *state*) — but `f[4] = f[2] + |9-48| = 43 + 39 = 82`, worse than the true `74`, which comes through `p=3` (a more expensive state, `73`, paired with a nearly-free edge, `|9-8|=1`). The deque never reconsiders `3`; it only ever exposes the single index with the smallest `dp` value in the window. **Why it fails, precisely:** a monotonic deque's front is trustworthy only when the quantity you're comparing (`dp[p]`) fully determines who wins, independent of `i` — true for `dp[p] + cost[i]`, since `cost[i]` is added identically to every candidate and can't change the ranking. It's false the moment the *predecessor's own height* enters the comparison, because `|h[i]-h[p]|` changes which `p` is best as `i` moves — a `p` that was a poor choice for one `i` can be the best choice for the next. This is precisely the tutorial's own stated reason a deque doesn't work here ("the best `p` changes with `h[i]`, not just `dp[p]`"), now with a number attached.

**Remaining implementation details:**

- **`k` bounds both time and space honestly.** `O(n·k)` time and `O(k)` space are the correct, statable bounds for the straightforward version — there is no free `O(n)` upgrade for this exact recurrence (an `O(n log n)` one exists via range-min structures over height, a genuinely different technique, not a bigger deque).
- **`k=1` degenerates to a forced walk, `k≥n` degenerates to "any predecessor is reachable."** Neither needs special-casing in the ring-buffer or table version; both fall out of the same `j <= k && i-j >= 0` guard.

**Patterns surfaced:** P2 (the two-variable collapse erases exactly the state the wider window exists to keep — same shape as sorting throwing away index/width, now a DP state losing lookback depth instead of a sort losing position). P8 (recognizing "monotonic deque" as a memorized shape and applying it without re-deriving its precondition — score independent of the current index — is the same mechanical-template failure as borrowing a two-pointer template without its sortedness precondition).

---

## Beat 3 — Take Or Skip: House Robber

Choose a subset of `nums` with no two adjacent indices, maximizing the sum.

**Attempt 1 — rob every other house, starting from whichever offset (0 or 1) sums higher.** "No two adjacent" reads, on a first pass, like "alternate" — skip one, take one, skip one — so comparing the two possible alternating patterns and taking the better one feels like it directly satisfies the constraint without needing a state machine at all.

Counterexample (verified): `nums = [2, 1, 1, 9]`. Alternating from index 0 (`{0,2}`): `2+1=3`. Alternating from index 1 (`{1,3}`): `1+9=10`. The true optimum, from the take/skip DP, is `11`, from `{0,3}`: `2+9=11` — a "skip two, then take" gap that neither alternating pattern ever considers. **Why the instinct is wrong:** the non-adjacency constraint bounds the *minimum* gap between chosen houses (at least one skipped between any two picks); it says nothing about the gap being *exactly* one. A fixed periodic pattern is one specific way to satisfy "no two adjacent" among infinitely many; the values in the array are what should decide *which* valid pattern is best, and that decision is exactly what the take/skip recurrence computes and a fixed alternation never asks.

**What survives: at each house, decide take (collect it, forbid the immediate neighbor) or skip (carry the best so far) — `f(i) = max(nums[i] + f(i-2), f(i-1))`**, the tutorial's recurrence.

**Attempt 2 — right shape, wrong predecessor: `take = nums[i] + f(i-1)` instead of `f(i-2)`.** Once "take or skip" is the accepted framing, a very easy slip when writing the recurrence from memory is to add the new house's value to *whatever the best-so-far already was* — `f(i-1)` reads as "the running best," which is an intuitive (and wrong) thing to add a new pick to.

```go
// WRONG: taking house i is added to f(i-1), which may itself include house i-1
func robWrongOffset(nums []int) int {
	n := len(nums)
	dp := make([]int, n)
	dp[0] = nums[0]
	for i := 1; i < n; i++ {
		take := nums[i] + dp[i-1] // BUG: should be dp[i-2]
		skip := dp[i-1]
		dp[i] = max(take, skip)
	}
	return dp[n-1]
}
```

Counterexample (verified): `nums = [2, 7, 9, 3, 1]`. The correct DP gives `12` (rob `2, 9, 1`). The buggy recurrence gives `22`: `dp[0]=2`, `dp[1]=max(7+2, 2)=9` (already illegally counting houses `0` and `1` together), `dp[2]=max(9+9,9)=18`, `dp[3]=max(3+18,18)=21`, `dp[4]=max(1+21,21)=22` — a running sum that never actually enforces "no two adjacent," because `dp[i-1]` can itself already include house `i-1`. **Why it fails:** the entire reason the recurrence branches on `i-2` in the take case is that taking house `i` forbids house `i-1` specifically — `f(i-2)` is "the best answer from a state that has never touched house `i-1`." Substituting `f(i-1)` doesn't just shift an index by one; it deletes the only place in the recurrence where the adjacency constraint was actually being enforced, and the bug is invisible on any input where skip happens to win anyway.

**Remaining implementation details:**

- **Domain — the problem's own `0 <= nums[i]` constraint is load-bearing for the base case, and the tutorial's two versions quietly disagree once it's dropped.** The recursive/tabulated form's base case is `f(0) = nums[0]` — a literal value, not `max(0, nums[0])` — which silently assumes robbing house 0 is never worse than robbing nobody. Verified: `nums = [-5]` under that base case returns `-5`. But the tutorial's own final space-optimized version (`prev2, prev1 := 0, 0`) starts from an implicit "rob nobody costs 0" state, and correctly returns `0` on the same input. Two versions of the *same* accepted solution, both directly from the tutorial, give different answers the instant the stated domain (non-negative values) is violated — worth restating explicitly rather than assuming the space-optimized rewrite is always answer-preserving.
- **`n=0` and `n=1` need no special-casing in the rolling version.** `prev2, prev1 := 0, 0` with a loop over `nums` returns `0` on an empty slice and `nums[0]` after one iteration on a single-house slice — both correct without an `if len(nums)==0` guard. The recursive version, by contrast, indexes `nums[0]` in its base case and panics on an empty slice; the guard that the rolling version gets "for free" has to be added explicitly anywhere else.

**Patterns surfaced:** P11 (alternating is a single mechanical pattern applied instead of the DP's full reachable-selection frontier — the same shape as always jumping farthest in Jump Game, now applied to a fixed periodicity instead of a fixed jump length). P21 *(new, see below)* — the recurrence's predecessor offset is not a detail, it *is* the constraint; referencing the wrong offset doesn't shift the answer slightly; it silently deletes the constraint the recurrence exists to enforce. P6 (domain-assumption creep — non-negative values are relied on by the base case and never checked, and the two "equivalent" pipeline stages fail differently once that assumption breaks).

---

## Beat 4 — Reducing A Circle To Two Lines: House Robber II

Same problem, but `nums[0]` and `nums[n-1]` are now adjacent (a circle).

**Attempt 1 — run the plain linear DP on the whole array; a circle is barely different from a line.** Nothing about the recurrence itself changes shape for a circular array — every index still has left and right neighbors — so it's tempting to assume the existing solution just works, especially since only one pair of indices (the very first and very last) is affected at all.

Counterexample (verified): `nums = [2, 3, 2]`. The plain linear DP gives `dp[2] = max(dp[1], dp[0]+2) = max(3, 4) = 4`, i.e., it robs houses `0` and `2` together for `2+2=4`. But in a circle of 3 houses, `0` and `2` *are* adjacent — that plan is illegal. The true answer, confirmed by checking every valid subset by hand, is `3` (rob house `1` alone). **Why it fails:** the linear recurrence's only notion of "adjacent" is "consecutive index," which is exactly the fact a circle breaks for one specific pair. Running it unmodified doesn't approximately handle the wraparound — it simply never checks it, so any input where the endpoints are individually attractive enough to both look worth taking will silently violate the one constraint the whole problem is about.

**Attempt 2 — having spotted the wraparound risk, "fix" it by excluding *both* endpoints from consideration entirely.** If houses `0` and `n-1` are the dangerous pair, banning both from ever being taken feels like the conservative, obviously-safe patch — no run of the DP can ever accidentally take the illegal pair if neither endpoint is in play at all.

Counterexample (verified): `nums = [1, 2, 3, 1]`. Excluding both ends and running the DP only on `[2, 3]` gives `3`. But the true optimum, confirmed by checking every valid non-adjacent-in-a-circle subset, is `4`: rob houses `0` and `2` (`1+3=4`) — a plan that uses house `0` but not house `n-1`, which is perfectly legal, since the two houses actually forbidden together are `0` *and* `n-1`, not "any use of either." **Why it fails:** the constraint is "not both endpoints," not "not either endpoint." Banning both is *sufficient* to avoid the illegal pair but is not *necessary* — it throws away every valid plan that uses exactly one of the two endpoints, which is most of the state space the problem still allows.

**What survives: run the ordinary linear DP twice, each time banning exactly one endpoint — `max(robLinear(nums[:n-1]), robLinear(nums[1:]))`.** Any valid circular plan skips house `0`, or skips house `n-1`, or both — so the better of "assume house `0` is skipped" and "assume house `n-1` is skipped" always contains the true optimum, without ever needing to ban both at once.

**Remaining implementation details:**

- **`n=1` needs an explicit special case, and it's not a style nicety.** A single house has no real neighbor to wrap around to. Verified: `nums = [5]` fed to the two-slice reduction gives `robLinear(nums[:0])` and `robLinear(nums[1:])` — both empty slices, both returning `0`, so the reduction alone reports `0` when the true answer is `5`. The tutorial's `if n == 1 { return nums[0] }` guard exists because the two-linear-runs argument itself assumes there are two *distinct* endpoints to separately exclude; with one house, "exclude the first" and "exclude the last" are both "exclude the only house."
- **`n=2` is the boundary right next to it, and needs no special case at all — verified.** `nums = [5, 10]`: `robLinear(nums[:1]) = 5`, `robLinear(nums[1:]) = 10`, `max = 10`. In a circle of exactly two houses, the two are each other's neighbor from both directions, so only one can ever be taken — which is exactly what the reduction produces without any extra guard, because each slice by construction contains only one house. Worth verifying this explicitly rather than assuming the `n=1` guard needs a sibling for `n=2`.

**Patterns surfaced:** the naive-linear attempt is the DP analogue of P12's shape (an objective computed without modeling the constraint that gates it — there, an unaffordable project; here, an unmodeled adjacency) — same "the ranking isn't wrong, the missing gate is" shape, now on a full recurrence instead of a heap-ranked greedy pick. P5 (the `n=1` boundary — a special case whose necessity comes directly from the two-linear-runs argument's own assumption of two distinct endpoints, and whose neighbor case, `n=2`, is verified *not* to need the same treatment rather than assumed).

---

## New catalog entries

### P20 — Combine the branch, not the bare predecessor state

**The instinct:** when a recurrence takes a `min`/`max` over several predecessor branches, each with its own transition cost, rank the predecessors' *states* first — "which one was cheaper to already be at" — and only afterward attach a cost to whichever one won.
**Why it fails:** each branch's transition cost is bound to that specific branch; it is not a shared quantity you can attach after the fact to whichever predecessor state happened to look best in isolation. A predecessor with a worse state can still win once its own (smaller) transition cost is added, and a predecessor with a better state can lose once its own (larger) transition cost is added. Comparing states before applying costs discards exactly the information the `min`/`max` needs.
**Seen in:** Frog Jump — computing `min(f(i-1), f(i-2))` and then adding only the `i-1` edge regardless of which predecessor won: `h=[10,100,11]` gives `89` instead of the correct `1`, because the winning predecessor by bare state (`f(i-2)=0`) got paired with the wrong edge (`|11-100|=89`) instead of its own (`|11-10|=1`).
**The tell:** ask "am I comparing `f(predecessor) + cost(predecessor → i)` for every branch, or am I comparing `f(predecessor)` alone and bolting on a cost afterward?" If it's the latter, the comparison and the cost have been decoupled from the branch they both belong to.

### P21 — The recurrence's index offset is the constraint, not an implementation detail

**The instinct:** when translating a take/skip (or similar constrained) recurrence into code, treat the specific predecessor index it reads from (`i-2` rather than `i-1`, say) as an arbitrary-looking detail that's easy to mistype or "simplify" toward the more familiar `i-1`.
**Why it fails:** in a constrained DP, the offset in the recurrence usually *is* the mechanism that enforces the constraint — it's not merely "how far back to look," it's "which states are still eligible given what was just chosen." Substituting a different offset doesn't produce a slightly-off answer; it silently deletes the constraint, because the state it now reads from may itself already violate the very rule the recurrence was built to uphold.
**Seen in:** House Robber — `take = nums[i] + dp[i-1]` instead of `dp[i-2]`: taking house `i` is supposed to require that house `i-1` was *not* taken, which is exactly what `dp[i-2]` (a state that has no opinion about house `i-1` one way or the other, because it never got that far) guarantees and `dp[i-1]` (a state that may already include house `i-1`) does not. `nums=[2,7,9,3,1]` reports `22` instead of `12`, quietly summing adjacent houses the whole way through.
**The tell:** for any offset in a constrained recurrence, ask "what does reading from this exact predecessor guarantee about the choice I'm about to make?" If you can't state the guarantee in one sentence, the offset hasn't been derived — it's been guessed at from a similar-looking recurrence.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, and `decision-archaeology-dynamic-programming-1d.md` grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P22`.

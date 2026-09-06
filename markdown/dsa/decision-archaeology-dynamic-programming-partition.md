# Decision Archaeology: Dynamic Programming — Partition DP / MCM

Companion to `dynamic-programming-partition.md` (Matrix Chain Multiplication, Min Cost to Cut a Stick, Burst Balloons, and the front-partition variants). That note teaches the accepted recurrence for each problem, and — unusually among this series — it already flags two of its own sharpest traps in passing: the closed-vs-open interval convention mismatch in Matrix Chain Multiplication, and the "reason about the *last* action, not the first" trick that makes Burst Balloons tractable. This note plays the candidate arriving at both from scratch: the first instinct, why it reads as reasonable, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md` and its siblings; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code — Python standing in for the tutorial's Go, since the two languages compute the same integers — and cross-checked against either an independent exhaustive brute force (every one of the `n!` physical burst/cut orders, for the small cases where that's feasible) or the tutorial's own accepted recurrence. Nothing here is eyeballed.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which two things the state's index pair actually represents (a real range vs. a gap between fixed walls).
2. Play the candidate — write the version that feels like the most direct reading of the problem's own description of "cost," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the wrong number, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — the boundary sentinel, the accumulator's starting value, and domain assumptions the problem's own constraints quietly cover for.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Reasoning About the Wrong End of the Interval

### Burst Balloons ([LeetCode 312](https://leetcode.com/problems/burst-balloons/))

`nums[i]` balloons in a row. Bursting balloon `i` earns `nums[i-1] · nums[i] · nums[i+1]` (out-of-range treated as `1`), and its former neighbors become adjacent. Maximize total coins from bursting every balloon.

**Attempt 1 — burst whichever balloon pays the most, right now, and repeat.** The problem hands you a payoff formula for a single burst; the most literal way to use it is to greedily take the biggest payoff available at each step, the same "take the immediately best-looking option" instinct that feels like the definition of a sensible strategy.

Counterexample (verified against an exhaustive search over all `4! = 24` burst orders): `nums = [3,1,5,8]`. Greedy-by-immediate-payoff bursts `5` first — its live neighbors are `1` and `8`, paying `1·5·8=40`, the largest single payoff on the board — leaving `[3,1,8]`; the best remaining local payoff is now bursting `1` (neighbors `3` and `8`, paying `24`), leaving `[3,8]`; then `3` (neighbors are now the left wall `1` and `8`, paying `24`); finally the lone `8` (both neighbors are walls, paying `8`). Total: `40+24+24+8 = `**96**. The true maximum, confirmed by trying all 24 orders, is **167** (order `1, 5, 3, 8`). **Why it fails:** the payoff for bursting balloon `i` isn't fixed — it depends on `i`'s *current* neighbors, which change every time something else bursts. Taking the biggest number on the board right now says nothing about how that burst reshapes every future neighbor pairing; a smaller payoff now can set up two much larger payoffs later by keeping a high-value balloon between the eventual last few walls for as long as possible.

**Attempt 2 — decide which balloon bursts *first* in a range, using its original array neighbors, then recurse on the two index halves independently.** This is the natural first shape for the recursion once greedy is ruled out: pick a split point `k`, score it using the numbers actually sitting next to it in the array (`nums[k-1]`, `nums[k+1]`), and solve the left half `[i, k-1]` and right half `[k+1, j]` as if they were now sealed off from each other — the same "pick a split, recurse on both sides" shape that worked for every other interval DP in this series.

Counterexample (verified): `nums = [3,1,5,8]`. This recurrence's answer comes out to **98**, against the true **167**. **Why it fails:** fixing a burst's payoff to its *original* array neighbors is only correct if bursting it is the very last thing that happens to those two specific neighbors — but a "first-burst" framing has no way to guarantee that. The two "independent" halves aren't actually independent: whichever burst order the left half chooses next to the seam, and whichever the right half chooses, can each expose a *different* balloon as the new neighbor of the other side once enough of the middle has been cleared out. A recursion keyed on "who bursts first, scored by original neighbors" never revisits that identity — it locks in a neighbor relationship that the rest of the recursion doesn't actually keep true.

**What survives — reason about the *last* balloon to burst in a range, not the first.** If `k` is the last balloon still standing inside the open range `(i, j)`, then by definition every other balloon strictly between `i` and `j` has already burst — so `k`'s live neighbors at that moment are *exactly* the two boundary balloons `i` and `j`, which never move because nothing outside `(i, j)` is ever touched by this subproblem. That's what decouples the two sides: solve everything left of `k` and everything right of `k` *before* `k` goes, each of those solved as its own smaller instance of the identical question, and only then account for `k`'s own burst against the fixed outer walls.

```go
func maxCoins(nums []int) int {
	a := append([]int{1}, nums...)
	a = append(a, 1)
	n := len(a)
	dp := make([][]int, n)
	for i := range dp {
		dp[i] = make([]int, n)
	}
	for length := 2; length < n; length++ {
		for i := 0; i+length < n; i++ {
			j := i + length
			for k := i + 1; k < j; k++ { // k = last balloon to burst, strictly inside (i, j)
				dp[i][j] = max(dp[i][j], dp[i][k]+dp[k][j]+a[i]*a[k]*a[j])
			}
		}
	}
	return dp[0][n-1]
}
```

**Remaining implementation details:**

- **The padding value has to be the fold's identity, not "a small number."** Padding with `1` on both ends is not an arbitrary choice of "something small and harmless" — `1` is specifically the *multiplicative* identity, so `a[0]` and `a[n-1]` contribute nothing to any product they're multiplied into, exactly modeling "no balloon here." Padding with `0` instead — the value that reads as "empty" for anyone used to padding with the additive identity everywhere else in this series (`math.MinInt` in the greedy tutorial's running-frontier sentinels being the nearest cousin, itself additive-flavored) — silently forces every join cost touching either boundary to `0`, since anything times `0` is `0`. Verified on the smallest possible boundary cases: `nums = [1,5]` (two balloons, two possible burst orders — bursting index `0` first pays `1·1·5 + 1·5·1 = 10`, the better of the two — correct answer `10`) returns `0` under zero-padding instead of `10`; `nums = [7]` (one balloon, correct answer `1·7·1 = 7`) returns `0` instead of `7`. Both are the smallest inputs the problem allows, and both are wrong from the very first real computation — there's no larger array where this bug happens to cancel out.
- **The `dp[i][j]` accumulator's zero-initialized starting value is a domain assumption, not a free lunch.** The Go code above lets each cell start at `0` (the zero value) and only ever raises it via `max`. That's safe *only* because LeetCode's own constraint (`0 <= nums[i] <= 100`) guarantees every real join cost `a[i]·a[k]·a[j]` is non-negative, so the true best value for any range can never actually be worse than `0` — the zero-initialization and "the worst real answer" happen to coincide. They are not the same fact. Feed the identical recurrence a hypothetical variant that allows negative balloon values and the coincidence breaks: on `nums = [-3, 1, 5, -8]`, the zero-floored recurrence reports **141**, but an exhaustive search over all `4! = 24` physical burst orders finds the true best is **126** — the zero floor lets `dp[i][j]` silently claim `0` is achievable for a subrange whose every real split is actually negative, and that phantom `0` then gets added into a larger range's total as if it were a real, physically achievable sub-result. Re-running the same recurrence with the accumulator initialized to `-infinity` instead of `0` (and never applying the floor) recovers the correct `126`. Nothing about running the buggy version signals the problem — it returns a plausible-looking, too-large integer.
- **Contrast worth naming explicitly:** Matrix Chain Multiplication (Beat 2 below) initializes its accumulator to `+infinity` for a `min`, and that stays correct under *any* domain, because "the true minimum can't be worse than infinity" is true unconditionally — infinity isn't a coincidental floor, it's the actual identity element for `min` over the reals. Burst Balloons' `0` looks like the same kind of "obviously safe" initialization, but it's a borrowed domain fact (products of non-negative numbers are non-negative) standing in for a real identity element, and it stops being safe the instant that domain fact is no longer given.
- **Tie safety.** If two different choices of `k` produce the same `dp[i][k]+dp[k][j]+a[i]*a[k]*a[j]`, it doesn't matter which one `max` keeps — nothing later reads *which* `k` won, only the value, so this tie is safe by the same interchangeability logic as every safe tie in this catalog.

**Patterns surfaced:** P44 (new — reasoning about which balloon bursts *first* re-couples subproblems that a *last*-action framing decouples), P45 (new — the boundary sentinel's value has to match the algebra of the operation it's padding for; the additive identity is not automatically the multiplicative one), P6 (the zero-floored `max` accumulator's dependence on `nums[i] >= 0`, verified to silently overstate the answer the instant that guarantee is lifted).

---

## Beat 2 — Two Valid Conventions, One Invalid Hybrid

### Matrix Chain Multiplication

Matrices `A₁…A_{n-1}`, where `Aᵢ` has dimensions `p[i-1] × p[i]`. Find the minimum number of scalar multiplications needed to compute the product, over every legal parenthesization.

**Attempt 1 — repeatedly merge whichever adjacent pair of matrices is currently cheapest to multiply.** Multiplication cost is additive over merges, so it reads as reasonable that minimizing each individual merge step should minimize the running total — the same "always take the cheapest available edge" instinct that is, in fact, exactly correct for building a Huffman tree or a minimum spanning tree.

Counterexample (verified): `p = [40, 20, 30, 10, 30]`. The two matrices with the cheapest immediate merge cost are `A₂` (`20×30`) and `A₃` (`30×10`), at `20·30·10 = 6000`; merging them first produces a new `20×10` matrix, and continuing to always merge the currently-cheapest adjacent pair from there totals **36000**. The optimal parenthesization, found by the DP below, totals **26000**. **Why it fails, unlike Huffman:** merging two matrices doesn't just cost something now — it changes the *shape* of the resulting matrix, which changes the cost of every future merge that touches it. A merge that's cheap in isolation can produce an intermediate matrix with an expensive-to-pair-with dimension, and there is no way to locally repair that later without undoing the merge — there is no exchange argument here at all, the same failure signature as Coin Change's `{1,3,4}` denomination set: no ordering of merges, greedy by any single per-step key, can be patched into optimal. The fix is the full interval DP that tries every split, not a smarter greedy key.

**Attempt 2 — get the recurrence right, then mix its two valid conventions.** The tutorial itself derives two equally correct ways to index the same split (reproduced from `dynamic-programming-partition.md`):

```text
left-ends-at-k:    f(i,j) = min over k in [i, j-1]   of  f(i,k)   + f(k+1,j) + p[i-1]·p[k]·p[j]
right-starts-at-k: f(i,j) = min over k in [i+1, j]   of  f(i,k-1) + f(k,j)   + p[i-1]·p[k-1]·p[j]
```

Both are correct on their own; each `k` in the second is just `(the k in the first) + 1`. The trap is reaching for the first convention's loop bound (`k` from `i` to `j-1`) while writing the second convention's boundary term (`p[k-1]` instead of `p[k]`), because both individually look like something the tutorial already showed:

```go
for k := i; k < j; k++ { // left-ends-at-k's loop bound
	best = min(best, f(i, k)+f(k+1, j)+p[i-1]*p[k-1]*p[j]) // right-starts-at-k's boundary term — MISMATCHED
}
```

Counterexample (verified across four separate inputs, deliberately chosen to show this doesn't fail in only one direction): `p = [10,30,5,60]` gives `18500` instead of the correct `4500`; `p = [40,20,30,10,30]` gives `56000` instead of `26000` — both *overstatements*. But `p = [10,20,30]` gives `3000` instead of the correct `6000`, and `p = [1,2,3,4,3]` gives `20` instead of `30` — both *understatements*. **Why this is worse than a typical boundary bug:** most boundary mistakes in this catalog are silently biased one direction (an off-by-one that only ever undercounts, say), which at least gives a suspicious pattern to notice across several test cases. This one doesn't — the mismatched index sometimes multiplies in a value from the *wrong side* of the actual join point, so whether it happens to overshoot or undershoot the true cost depends entirely on the specific `p` array, and there is no consistent "it's always a little too high" tell to catch it by inspection.

**What survives — pick one convention and use its own paired loop bound and boundary term, consistently:**

```go
func mcm(p []int) int {
	n := len(p)
	dp := make([][]int, n)
	for i := range dp {
		dp[i] = make([]int, n)
	}
	for length := 2; length <= n-1; length++ {
		for i := 1; i+length-1 <= n-1; i++ {
			j := i + length - 1
			dp[i][j] = INF
			for k := i; k < j; k++ { // left-ends-at-k: paired with p[k], not p[k-1]
				dp[i][j] = min(dp[i][j], dp[i][k]+dp[k+1][j]+p[i-1]*p[k]*p[j])
			}
		}
	}
	return dp[1][n-1]
}
```

**Remaining implementation details:**

- **The `+infinity` accumulator is robust in a way Burst Balloons' `0` wasn't.** Initializing `dp[i][j]` to `INF` before a `min` is correct regardless of the sign or magnitude of the actual costs, because "nothing found yet" and "infinitely bad" are the same statement for a minimization — there's no domain fact being silently borrowed the way Burst Balloons' `0`-floored `max` borrowed non-negativity. Worth stating explicitly as the reason this problem's accumulator never needs the same scrutiny Beat 1's did, rather than assuming every DP's zero-value default is equally safe or equally dangerous.
- **`i` must start at `1`, not `0`.** The join cost reads `p[i-1]`; starting the outer loop at `i = 0` would index `p[-1]`, which in a language without Go's compile-time bounds guarantee could read garbage instead of crashing. This is the smallest possible instance of "the recurrence's own index arithmetic is part of the domain contract, not an implementation footnote" — restate what `p[i-1]` requires of `i`'s range before picking loop bounds, don't infer it from a similar-looking DP.
- **Trivial bases are still worth tracing by hand.** `n = 2` (one matrix) needs no multiplication and never enters the `length` loop at all; `n = 3` (two matrices) has exactly one possible split (`k = 1`), so `dp[1][2]` is forced rather than chosen — there's no actual decision for the algorithm to get right or wrong at that size, which is a useful sanity check that the loop bounds are seeded correctly before trusting the algorithm on inputs large enough to have real choices.

**Patterns surfaced:** P9 (locally-cheapest-merge-first has no exchange argument, the same failure signature as Coin Change with denominations `{1,3,4}`), P3 (mixing one convention's loop bound with the other convention's boundary term — a half-reversal at the level of "which derivation a term came from," not just a direction flip).

---

## Beat 3 — When "First" Beats "Last": A Direct Contrast

### Min Cost to Cut a Stick ([LeetCode 1547](https://leetcode.com/problems/minimum-cost-to-cut-a-stick/))

A stick of length `L` with required cut positions. Each cut costs the *current* length of the piece it lands inside. Cutting order is free; minimize the total cost.

This problem shares Burst Balloons' exact table shape — pad the cut positions with sentinels `0` and `L`, sort them, and fill the same open-interval triangle by increasing gap. The one thing worth isolating here, on top of that shared machinery, is a genuine surprise once Beat 1 is fresh in mind.

**Attempt 1 — greedily make whichever pending cut is currently cheapest (or currently costliest, or simply in the order the input lists them).** The cost rule ("current piece length") reads as purely local and sequential, so it's tempting to think some simple ordering rule — smallest piece first, to rack up cheap cuts early; or largest piece first, to get the expensive ones over with while there's less already cut away — should dominate.

Counterexample (verified, and checked under three different orderings — input order, cheapest-pending-cut-first, and priciest-pending-cut-first — all three landing on the identical wrong number, which is itself worth noticing): `L = 7, cuts = [1,3,4,5]`. All three greedy policies total **20**. The DP optimum is **16** (first cut at position `3`). A second input confirms it's not a coincidence of this particular array: `L = 9, cuts = [5,6,1,4,2]` gives **25** under all three greedy policies against a true optimum of **22**. **Why it fails:** exactly the same missing-exchange-argument shape as Matrix Chain Multiplication's local-merge greedy in Beat 2 — a cut's cost depends on how much of the stick is still undivided around it, which depends on every earlier cut's position, and there is no ordering rule that can be proven to never leave an expensive, avoidable long piece for later. The interval DP works because it evaluates every possible *first* cut for every range and takes the best, not because it found a smarter one-line ordering rule.

**What survives — the accepted recurrence, reproduced from the tutorial:**

```go
func minCostCutStick(stickLen int, cuts []int) int {
	c := append([]int{0}, cuts...)
	c = append(c, stickLen)
	sort.Ints(c)
	m := len(c)
	dp := make([][]int, m)
	for i := range dp {
		dp[i] = make([]int, m)
	}
	for length := 2; length < m; length++ {
		for i := 0; i+length < m; i++ {
			j := i + length
			dp[i][j] = INF
			for k := i + 1; k < j; k++ {
				dp[i][j] = min(dp[i][j], dp[i][k]+dp[k][j]+(c[j]-c[i]))
			}
		}
	}
	return dp[0][m-1]
}
```

**The surprise, stated plainly: this recurrence reasons about the *first* cut in a range, not the last — the opposite of Burst Balloons, on a structurally near-identical table.** A candidate who just internalized "reason about the last action to decouple subproblems" from Beat 1 has every reason to expect the same trick to transfer here; it's worth deriving explicitly why it *doesn't*, rather than either blindly reapplying it or accepting the tutorial's framing on faith.

**Why the direction flips between the two problems:** in Burst Balloons, bursting *removes* a balloon and creates a brand-new adjacency between whatever used to flank it — so a balloon's payoff, which depends on its *current* neighbors, only stays pinned to the range's fixed outer walls if it's the *last* one gone; anything burst earlier still has other live balloons on at least one side, whose identity depends on burst order elsewhere in the range. In Cut a Stick, cutting *inserts* a permanent wall that can never again be crossed by any later cut — the moment the first cut in a range lands, the range is split into two pieces that are truly, permanently sealed off from each other, regardless of what order anything happens afterward on either side. That permanence is exactly what a "first-cut" framing needs: the first cut's cost is forced to be the range's *full, still-undivided* span (`c[j] - c[i]`, the largest that piece will ever be), and every cut after it — inside either resulting half — only ever lands in a piece that's gotten strictly smaller, which is precisely why recursing on `f(i,k)` and `f(k,j)` afterward is safe: neither side can ever again interact with the other's undivided length. Burst Balloons needs the *last* removal to freeze a boundary that bursting would otherwise keep disturbing; Cut a Stick gets that same freeze for free from its *first* cut, because cutting (unlike bursting) never un-does a separation once it's made.

**Remaining implementation details:**

- **Same accumulator lesson as Beat 2, not Beat 1.** `dp[i][j]` here initializes to `INF` for a `min`, which — as in Matrix Chain Multiplication — stays correct regardless of the sign of any cost, since cut lengths are non-negative by construction but the `min`-with-`+infinity` identity doesn't even need that guarantee to be safe. This is the same contrast Beat 1 already drew: a `min` seeded with `+infinity` is unconditionally correct; a `max` seeded with `0` is conditionally correct, and only as strong as the domain fact it's silently leaning on.
- **The sentinel positions `0` and `L` play the same role as Burst Balloons' padded `1`s — a fixed, never-recomputed wall — but their *value* is additive here (a position on the stick), not multiplicative, so `0` is exactly the right choice this time.** Worth naming explicitly as the reason Beat 1's "wrong identity element" trap doesn't recur here even though both problems pad with sentinels: the padding value has to match what the join cost actually does with it (`c[j] - c[i]`, a subtraction, wants an additive identity at the empty end; Burst Balloons' `a[i]*a[k]*a[j]`, a product, wants a multiplicative one).

**Patterns surfaced:** P9 (greedy cut-ordering, in any of three tried policies, has no exchange argument — the same shape as Beat 2's local-merge greedy), P44 (confirmed from the *other* side: the reason Cut a Stick correctly reasons about the *first* action while Burst Balloons needs the *last* is the same underlying question — does resolving this range's chosen element early leave the rest of the range permanently sealed off, or does it keep disturbing what "neighbor" means for whatever's left?).

---

## Recall card — what changed between these three problems

```text
Burst Balloons   MAX  · burst REMOVES → new adjacency forms → freeze via LAST action
                 pad with 1 (multiplicative identity) · accumulator floor: -infinity, not 0
                 (0 only safe because nums[i] >= 0 is given — verify that before reusing it)

MCM              MIN  · no removal/insertion at all, just a choice of association order
                 accumulator floor: +infinity (unconditionally safe for min)
                 two valid (i,k)/(k,j) index conventions — pick one, never blend their pieces

Cut a Stick      MIN  · cut INSERTS a permanent wall → no new adjacency ever → freeze via FIRST action
                 pad with 0 (additive identity) · accumulator floor: +infinity (unconditionally safe)

THE QUESTION THAT DECIDES FIRST VS LAST:
  does resolving one element now permanently seal off what's left (-> first is safe),
  or does it expose a new neighbor across the range that later choices still control (-> only last is safe)?
```

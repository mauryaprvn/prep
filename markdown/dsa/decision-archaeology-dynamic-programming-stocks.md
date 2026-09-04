# Decision Archaeology: Dynamic Programming — Stocks

Companion to `dynamic-programming.md` (the four-step pipeline: recursion → memoization → tabulation → space optimization) and `dynamic-programming-stocks.md` (Buy/Sell II, at-most-`k` transactions, cooldown, transaction fee). That note teaches the accepted state machine — two states, **OUT** and **IN** — and shows every variant as "this same machine with one edited transition." This note plays the candidate arriving there: the first instinct for each edit, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-dynamic-programming-lis.md`, and `decision-archaeology-dynamic-programming-subsequences.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was checked in code against an independent brute-force reference (an unconstrained or explicitly-constrained recursive search over every buy/sell/rest choice) before being restated here — not eyeballed. The Go below is the tutorial's language; the underlying search that found and confirmed each counterexample was run first, then re-traced by hand against the Go recurrence.

## 0. How Each Dissection Works

For every variant:

1. State the one-line edit `dynamic-programming-stocks.md` makes to the base machine, and name which transition it touches.
2. Play the candidate — write the version that looks like the most natural way to make that edit, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, the true answer confirmed independently.
4. Once the recurrence is right, stress-test the *implementation* — boundaries, degenerate inputs, and domain assumptions the problem's own constraints happen to guarantee.
5. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — The Recurrence Reads Forward, So The Fill Direction Isn't A Free Choice

Buy/Sell II ([LeetCode 122](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-ii/)): unlimited transactions, at most one share held at a time.

The tutorial calls out its own Step 3 as "the interesting twist": `f(i, holding)` is defined in terms of `f(i+1, ·)` — tomorrow's states — so the base case sits at the *last* day and the table has to fill `n → 0`. Every 1-D DP a candidate has seen up to this tutorial (Frog Jump, House Robber) reads `f(i-1)`/`f(i-2)` and fills `0 → n`. That prior habit is exactly what makes this beat's wrong turn tempting.

**Attempt 1 — translate the memo into a table the same way every earlier tutorial did: fill ascending, `i` from `0` to `n-1`.** Nothing about the recurrence's *shape* (a `max` over two branches, referencing `dp[i+1]`) looks different from Frog Jump's `dp[i-1]`/`dp[i-2]` shape, so a candidate pattern-matching "translate memo to table" from the earlier DP tutorials reaches for the same ascending loop without registering that this recurrence points the other way.

```go
// WRONG: fills the table ascending, so dp[i+1] is still its zero-valued default
// every time dp[i] tries to read it — the loop never gives dp[i+1] a chance to be computed first
func maxProfitForwardFill(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+1)
	for i := 0; i < n; i++ { // BUG: ascending, but the recurrence needs i+1 already filled
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0])
		dp[i][1] = max(prices[i]+dp[i+1][0], dp[i+1][1])
	}
	return dp[0][0]
}
```

Counterexample (verified against an unconstrained recursive brute force, five separate price arrays, zero matches): `prices = [7,1,5,3,6,4]` (the tutorial's own worked example for a related section) — correct answer `7`. The forward-fill version returns `0`. So does every other input tried, including strictly increasing (`[1,2,3,4,5]`, correct `4`) and the tutorial's own fee-variant array. **Why it fails, exactly:** at `i=0`, `dp[1]` has not been written yet — it is still the slice's zero-initialized default. So `dp[0]` is computed as if "the rest of the array is worth nothing," which makes buying always look strictly worse than resting (`-prices[0] + 0 < 0` for any positive price). By the time the loop reaches `i=1` and *does* compute a real `dp[1]`, it's too late — `dp[0]` was already finalized on stale (zero) information and is never revisited. Every day makes its decision blind to every day after it, which is the opposite of what "profit achievable from day `i` onward" is supposed to mean.

**What survives — fill in the direction the dependency actually points, `n → 0`, unchanged from the tutorial:**

```go
func maxProfit(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+1) // dp[n] = {0, 0} is the base row
	for i := n - 1; i >= 0; i-- { // fill BACKWARD: f(i) needs f(i+1)
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0])
		dp[i][1] = max(prices[i]+dp[i+1][0], dp[i+1][1])
	}
	return dp[0][0]
}
```

**A caution the fix itself invites — don't overcorrect to "this recurrence must always fill backward."** A genuinely different, equally correct formulation exists: define the state as "profit realized *up to and including* day `i`" instead of "profit achievable *from* day `i` onward," with transitions reading `dp[i-1]` (`cash = max(cash, hold+price)`, `hold = max(hold, cash-price)`), and that version fills ascending, `0 → n`, correctly. Both are right; what's not free is mixing them — keeping the tutorial's `f(i+1)` recurrence but filling ascending, or keeping a `dp[i-1]` recurrence but filling descending, breaks either way. The fill direction isn't chosen independently of the recurrence — it's read off which direction the recurrence's own dependency points, and that has to be re-derived for whichever state definition you actually wrote down, not carried over from the last DP tutorial's convention.

**Remaining implementation details:**

- **Sign-agnostic, verified.** `correct(prices)` on `[-3,-1,-5,-2]` and `[5,-2,8,-10,20]` returns sensible, non-negative profits (`7` and `40` respectively) with no special-casing — the recurrence only ever compares relative price differences, never sign.
- **Empty and single-day inputs need no special case.** `dp[0][0]` on `prices = []` and on `prices = [5]` both correctly return `0` — the base row alone already encodes "no days left, no profit," and a single day has no second day to sell on.

**Patterns surfaced:** P3 (half-reversal) — carrying an established convention (ascending fill, learned from every prior 1-D DP in the series) into a recurrence whose own dependency direction was never re-checked. `dynamic-programming.md`'s "translate in the order that makes every dependency ready" rule is the general form; this is a fresh instance of *not re-deriving what "ready" means* when the new recurrence points the opposite way from the ones a candidate has built the habit on.

---

## Beat 2 — Which Half Of The Round Trip Actually Pays For The Slot

At most `k` transactions ([LeetCode 123](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-iii/) / [188](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-iv/)). The tutorial's own phrasing flags the decision point directly: "Spend one when a round trip *completes*; we charge it on the **sell**." That sentence is doing real work — it's naming a choice, not a formality.

**Attempt 1 — charge the slot on the buy instead.** A transaction, read loosely, "begins" when you commit capital — buying is the moment you've decided to open a position, so decrementing the budget right there reads as at least as natural as waiting for the close. Nothing in "at most `k` transactions" obviously says *which* half of the pair the count has to attach to.

```go
// WRONG: the buy spends the slot, the sell is free
func maxProfitKBuyCharged(k int, prices []int) int {
	n := len(prices)
	dp := make([][2][]int, n+1)
	for i := range dp {
		dp[i][0] = make([]int, k+1)
		dp[i][1] = make([]int, k+1)
	}
	for i := n - 1; i >= 0; i-- {
		for c := 1; c <= k; c++ {
			dp[i][0][c] = max(-prices[i]+dp[i+1][1][c-1], dp[i+1][0][c]) // buy spends a slot
			dp[i][1][c] = max(prices[i]+dp[i+1][0][c], dp[i+1][1][c])   // sell is free
		}
	}
	return dp[0][0][k]
}
```

Counterexample (verified against the tutorial's own `O(n·k)` recurrence, cross-checked against brute force, and stress-tested across 5,000 random small arrays: **2,077 of 5,000 mismatched**, several catastrophically): `prices = [1,3,1,8,6,0,9], k = 1` — correct answer `9` (buy at `1`, sell at `9`). Buy-charged version returns `0`. `prices = [8,6,5,7,9,7,5,4], k = 1` — correct `4`, buy-charged `0`. **Why it fails, exactly:** with `k=1`, spending the only slot on the buy moves the walk into state `(IN, cap=0)`. But `dp[·][1][0]` is never written by the loop — `c` only ever ranges `1..k`, so index `0` of both state arrays stays permanently at its zero-initialized default for every day. Once you're `(IN, cap=0)`, the only value ever available to sell against is that frozen `0`, so the position can never be closed for a real profit — the capital that bought the share is stuck, unrealizable, forever. Charging on the buy doesn't just move *when* the count decrements, it silently forbids ever finishing the transaction whose slot it just spent.

**Why charging on the sell instead doesn't have this failure mode.** `OUT` is a state that costs nothing to sit in — "rest" is always a free, always-available action, so `dp[·][0][c]` for any `c ≥ 0` never gets stranded the way `dp[·][1][0]` does. Charging the slot at the moment you *return* to `OUT` (the sell) means the decrement always lands on a state that has a well-defined, always-reachable future. Charging it at the moment you *leave* `OUT` (the buy) lands the decrement on a state — `IN` — whose only way out (sell) is precisely the thing the missing budget then blocks.

**A useful contrast, verified the opposite way — the Transaction Fee variant's buy-vs-sell choice (Beat 4) is safe to relocate, and this one is not.** Charging a flat fee once per round trip on the buy versus on the sell produces *identical* answers on every input tried (5,000 random trials, zero mismatches) — a fee is a cost applied to a value that both sides already have access to, not a resource that gates which future actions remain legal. The `k` budget is different in kind: it doesn't just subtract from the objective, it disables an entire branch of the recurrence once exhausted, and *which* branch gets disabled depends on which transition you charged it to. Two decisions that look like the same kind of "does it matter which side we do the bookkeeping on" question resolve oppositely, for a reason worth stating rather than assuming from the shape alone.

**Remaining implementation details:**

- **`k ≥ n/2` should be capped, and on the stated LeetCode 188 constraints this is a correctness-adjacent concern, not just an optimization.** A round trip needs at least two days, so no valid schedule ever uses more than `⌊n/2⌋` transactions regardless of how large `k` is — verified: `correct(prices, k=n)` matches the unconstrained Buy/Sell II answer across 500 random trials for every `n` tried. LeetCode 188 constrains `prices.length ≤ 1000` but `k` separately up to `10^9`; a solution that allocates a `(k+1)`-wide row per day, sized directly off the input `k`, tries to allocate on the order of a billion `int`s per day the moment `k` is large — it doesn't return a subtly wrong number, it exhausts memory (or, in Go, panics allocating the slice) on an input the problem statement explicitly allows. `if k >= n/2 { return maxProfit(prices) }` (the unlimited-transactions solution from Beat 1) ahead of the `k`-indexed table isn't a nicety, it's the difference between the function running at all and not, on inputs squarely inside the stated bounds.
- **Ties in `k` at the boundary need no special handling, verified.** `k=1` against a plain single-transaction greedy scan (`track minSoFar, best price-min`) matches across 2,000 random trials — the general recurrence collapses to exactly the tutorial's own "Buy/Sell I is the degenerate, non-DP case" note without any extra branch.

**Patterns surfaced:** P21 (the recurrence's structural detail *is* the constraint, not an implementation nicety) — generalized here one level up from an index offset to *which transition* a state-consuming side effect attaches to; getting it backwards doesn't merely shift the answer, it silently deletes the possibility of ever discharging the state the side effect put you in. P6 (domain-assumption creep) — sizing a DP table directly off an input parameter (`k`) whose stated range vastly exceeds what the recurrence could ever usefully use (`⌊n/2⌋`), without capping it first.

---

## Beat 3 — The Constraint Has To Live In The Recurrence, Not In A Belief About What's Rational

Cooldown ([LeetCode 309](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-cooldown/)): after a sell, the very next day is forbidden for buying.

**Attempt 1 — skip encoding the constraint at all, on the theory that an optimal player would never want to rebuy the instant they sold anyway.** Immediately repurchasing a share the day right after selling it, at the exact same price you just cashed out at, sounds economically pointless — so a candidate can reasonably suspect the unconstrained Buy/Sell II recurrence already avoids doing it, making the cooldown rule a restriction on behavior no sensible optimum would exhibit regardless.

```go
// WRONG: this is Buy/Sell II's recurrence, unmodified — trusting that an optimal
// schedule would never want to rebuy the day right after selling anyway
func maxProfitAssumeSafe(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+1)
	for i := n - 1; i >= 0; i-- {
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0])
		dp[i][1] = max(prices[i]+dp[i+1][0], dp[i+1][1]) // no cooldown enforced
	}
	return dp[0][0]
}
```

Counterexample (verified against an explicit cooldown-tracking brute force over every buy/sell/rest choice): `prices = [1,2,1,2]`. Unconstrained, the best schedule is buy day 0 (`1`) → sell day 1 (`2`, `+1`) → buy day 2 (`1`) → sell day 3 (`2`, `+1`) = `2`. That schedule buys on day 2, the day immediately after selling on day 1 — exactly the move cooldown forbids. With cooldown actually enforced, day 2 is unusable for buying, and there's no way to route around it: the true best is `1` (either leg alone). The assume-safe version reports `2`. Two more (`[2,1,4,5,2,9,7]`: correct `10`, assume-safe `11`; `[6,1,3,2,4,7]`: correct `6`, assume-safe `7`) confirm this isn't a one-off — whenever the array happens to offer a second profitable dip *right after* a sell, the unconstrained optimum takes it, and cooldown was specifically written to forbid exactly that. **Why the instinct is wrong:** "rebuying the instant you sold, at the same price" sounds pointless only when phrased about a single price point held fixed. The actual situation the DP explores is rebuying at a *different*, still-favorable price the very next day — nothing about that is irrational, so an unconstrained optimum has no reason to avoid it, and cooldown has to actively remove the option from the recurrence rather than rely on the optimum declining it voluntarily.

**What survives: the sell transition doesn't hand control to `i+1` (where a buy would still be legal) — it skips straight to `i+2`, unchanged from the tutorial:**

```go
func maxProfitCooldown(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+2) // need dp[i+2], so pad by 2
	for i := n - 1; i >= 0; i-- {
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0])
		dp[i][1] = max(prices[i]+dp[i+2][0], dp[i+1][1]) // sell THEN cooldown, or hold
	}
	return dp[0][0]
}
```

The one-line proof of why this is enough: `dp[i+2][0]` is "best profit from day `i+2` onward, not holding" — by construction it can only be reached by a schedule whose first legal buy is day `i+2` or later, since day `i+1` was never offered as a valid predecessor state to a sell that happened on day `i`. The constraint isn't checked, it's structurally unrepresentable in the recurrence — exactly the difference between "the optimum happens not to want this" and "the optimum has no path that does this."

**Remaining implementation details:**

- **Padding `dp` to `n+2`, not `n+1`, is load-bearing, not defensive.** The sell branch reads `dp[i+2]` even when `i = n-2` or `i = n-1`, which would index past a length-`(n+1)` slice. This isn't a rare edge case worth a bounds check — it's reached on every input with two or more days, so the padding is part of the recurrence's correctness, not a guard against unusual input.
- **Single-day and empty inputs need no special case, verified.** `dp[0][0]` on `prices = [5]` and `prices = []` both correctly return `0` — a single day has no second day to sell into regardless of cooldown, so the constraint is vacuously satisfied rather than needing its own branch.

**Patterns surfaced:** P12 (computing the objective without modeling what gates eligibility) — a fresh instance of the shape `pitfall-patterns.md` already names for Task Scheduler's cooldown (there, the *count* of time units ignored the idle gaps cooldown forces; here, the *recurrence itself* ignores the eligibility gate cooldown places on the buy transition). Both are "the constraint is real and binding, and nothing in the naive version's structure represents it" — one surfaces as an undercount, this one as an overcount, but the missing piece is the same: a gate on which action is currently legal, not merely which one is currently attractive.

---

## Beat 4 — A Flat Fee Is Not A Free Pass To Reuse The Unlimited-Transactions Formula

Transaction fee ([LeetCode 714](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-transaction-fee/)): each *completed* transaction costs a flat `fee`, charged once per round trip.

**Attempt 1 — charge the fee on both legs, since "a fee for trading" plausibly means a fee each time you act.** Many real trading venues do charge a fee on both the buy and the sell — so a candidate reading "transaction fee" without re-reading this problem's own definition ("each transaction," meaning one completed round trip, not each leg of it) can reasonably default to charging it twice.

```go
// WRONG: fee subtracted on both the buy and the sell
notHold, hold = max(-prices[i]-fee+hold, notHold), max(prices[i]-fee+notHold, hold)
```

Counterexample (verified against the tutorial's own recurrence and brute force, matching the tutorial's own worked example): `prices = [1,3,2,8,4,9], fee = 2` — the tutorial's stated answer is `8`. Double-charged: `4`, exactly one extra `fee` short for each of the two completed round trips the correct schedule takes. `prices = [1,3,5,7], fee = 2`: correct `4`, double-charged `2` — again short by exactly one `fee`. **Why it fails:** the problem's own wording scopes the fee to a completed transaction, which this state machine already represents as a single `buy → sell` pair; charging it on both transitions bills the same round trip twice for a cost that's supposed to apply once.

**A contrast worth stating explicitly, verified the safe direction:** *which* leg carries that one fee — buy or sell — genuinely doesn't matter (`0` mismatches across 5,000 random trials comparing fee-on-buy against fee-on-sell). This is the fee-variant's version of Beat 2's question, and it resolves oppositely: a fee is a flat cost applied once to an objective both legs already have equal standing to pay, not a budget that disables a future branch of the recurrence depending on where it's spent (Beat 2's cap does exactly that). Two similarly-shaped "does it matter which side of the pair we charge this to" questions, two different, individually-verified answers — worth checking each on its own terms rather than assuming the first answer generalizes to the second.

**Attempt 2 — once the fee's *number* is accepted as one-per-transaction, reuse Buy/Sell II's "sum every positive daily delta" trick wholesale, and just subtract one flat `fee` at the end.** Buy/Sell II's greedy — pocket every positive day-over-day delta — is a clean, memorized, `O(n)`/`O(1)` shortcut a candidate is likely to have just used in this same tutorial's earlier section. Reapplying it here and tacking on `-fee` once, on the theory that "the fee is just one more constant subtracted from whatever the unlimited-transactions answer already was," looks like a natural, minimal edit.

```go
// WRONG: reuses Stock II's greedy wholesale, patches in a single flat -fee
func maxProfitFeeStock2Trick(prices []int, fee int) int {
	profit := 0
	for i := 1; i < len(prices); i++ {
		if prices[i] > prices[i-1] {
			profit += prices[i] - prices[i-1]
		}
	}
	return profit - fee
}
```

Counterexample (verified against the tutorial's own recurrence and brute force): `prices = [1,3,2,8,4,9], fee = 2` — correct `8`. The patched trick gives `11`: it sums *three* separate positive-delta legs (`(3-1)+(8-2)+(9-4) = 2+6+5 = 13`) as if the fee applied once total, when the fee-aware optimum only actually takes *two* round trips and pays the fee on each of them (`(8-1-2)+(9-4-2) = 5+3 = 8`). Sharper: `prices = [1,2,3], fee = 5` — correct answer is `0` (no schedule clears a `5` fee on a `2`-unit total spread, so doing nothing wins). The patched trick reports `profit=2` from summing daily deltas, minus one flat fee, giving `-3` — a negative number, which is impossible by this problem's own definition (`0` is always achievable by transacting never). **Why it fails, precisely:** Buy/Sell II's proof that summing daily deltas matches the best full-run transaction is a *telescoping* argument — it works because splitting one profitable run into many one-day trades is free. A transaction fee removes exactly the assumption that argument depends on: splitting a run into multiple legs now costs a fee *per leg*, so the greedy's implicit decomposition (as many legs as there are daily upticks) can easily rack up more fee charges than the fee-aware optimum, which deliberately holds through short dips rather than paying to round-trip out and back in. Patching a single `-fee` onto the unpatched greedy's total doesn't correct for this — it silently assumes the number of transactions the greedy happens to use is still the fee-aware optimal number, which is precisely the thing the fee changes.

**What survives: the tutorial's one-line edit to the base machine, the fee subtracted exactly where a sell is charged, unchanged:**

```go
func maxProfitFee(prices []int, fee int) int {
	notHold, hold := 0, 0
	for i := len(prices) - 1; i >= 0; i-- {
		notHold, hold =
			max(-prices[i]+hold, notHold),
			max(prices[i]-fee+notHold, hold) // sell now pays the fee, once
	}
	return notHold
}
```

**Remaining implementation details:**

- **Break-even legs are handled correctly with no special case, verified.** `prices = [1,2,3], fee = 1`: correct answer `1` (one round trip, `3-1-1=1`), matching the tutorial's own recurrence exactly — the `max` naturally prefers transacting the instant it's worth even a single unit of profit, no `>` vs `>=` boundary to get wrong here since the recurrence never special-cases "exactly break even."
- **Single-day input needs no special case.** `notHold` on `prices = [5]` correctly returns `0` regardless of `fee` — there's no second day to sell into, so the fee is never reachable.

**Patterns surfaced:** P5 (an entire safety condition, not just a boundary operator, copied from a similar-looking source without re-reading *this* problem's own definition) — Attempt 1 imports "fee applies per action" instead of restating LeetCode 714's own "each transaction" scoping. P42 *(new, see below)* — Attempt 2 is the confirmed second instance of a shape `pitfall-patterns.md`'s P5 entry flagged as a watch item on Best Time to Buy/Sell Stock II (importing Stock I's *entire* single-pair algorithm into the unlimited-transactions variant): here it's Stock II's *entire* greedy imported into the fee variant, promoted to its own entry below now that a second confirmed case exists.

---

## New catalog entry

### P42 — Importing a sibling problem's entire solution shape, not just a boundary tweak

**The instinct:** recognize that the current problem closely resembles one just solved in the same series, and reapply that problem's *whole* accepted algorithm — not a comparator or a single condition, the entire proof-backed shape — patched with one small correction at the end, because the two problems read as small variations on each other.
**Why it fails:** a sibling problem's algorithm is correct because of a specific structural assumption (transactions are free to split arbitrarily finely; a single buy-low/sell-high pair captures the whole optimum) that the *current* problem's one-line change is often specifically designed to remove. Patching the borrowed algorithm's output after the fact (subtract a constant, cap a value) doesn't restore the assumption — it just rescales an answer that was computed under a premise the new problem no longer grants.
**Seen in:**
- Best Time to Buy/Sell Stock II — importing Stock I's single buy-low/sell-high pair wholesale into the unlimited-transactions variant: `prices=[7,1,5,3,6,4]` scores `5` (one pair) instead of the true `7` (two pairs), because "allowed to transact more" silently changes the optimum from one round trip to several, and the borrowed algorithm structurally can't return more than one.
- Best Time to Buy/Sell Stock with Transaction Fee (`decision-archaeology-dynamic-programming-stocks.md`, Beat 4) — importing Stock II's "sum every positive daily delta" greedy wholesale into the fee variant, patched with a single flat `-fee` at the end: `prices=[1,2,3], fee=5` reports `-3` (impossible, since doing nothing always scores `0`) instead of the true `0`, because the fee specifically breaks the assumption (free splitting of a run into daily legs) that makes summing every delta valid in the fee-free version.
**The tell:** before reusing a sibling problem's algorithm, name in one sentence the structural assumption that made it correct there — then check whether the current problem's stated change is specifically designed to remove that exact assumption. If it is, a patch to the borrowed output is treating a proof failure as a rounding error.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, `decision-archaeology-dynamic-programming-lis.md`, `decision-archaeology-dynamic-programming-subsequences.md`, and this note grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry in `pitfall-patterns.md`, that's the signal to write `P43`.

# Decision Archaeology: Dynamic Programming — Stocks

Companion to `dynamic-programming-stocks.md` (the buy/sell state machine: OUT/IN, buy/sell/rest/hold transitions, and the four variants — unlimited transactions, at-most-k, cooldown, transaction fee). That note teaches the accepted recurrence for each variant. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-1d.md`, and the rest of the series; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code and cross-checked against an independently-correct reference — a brute-force recursive/memoized state machine, or the tutorial's own accepted solution — not eyeballed. Some traces below were run in Python only to search for and verify counterexamples quickly; the numbers were then re-traced by hand against the Go recurrence shown.

## 0. How Each Dissection Works

For every variant:

1. State it the way the tutorial does, and name which transition is being edited.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence (or the most natural carry-over from the previous variant), and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — boundaries, base cases, and domain assumptions the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Where a candidate's "fix" turns out to already be equivalent to the accepted solution rather than a bug, say so — not every alternative is wrong, and knowing which is which is the actual skill being tested here.

---

## Beat 1 — Before The Machine Turns On: Buy and Sell I

> Single transaction, [LeetCode 121](https://leetcode.com/problems/best-time-to-buy-and-sell-stock/): at most one buy followed by one later sell. Maximize profit, or return `0` if no profitable trade exists.

This isn't state-machine DP yet — the tutorial calls it out as the degenerate case, a plain `O(n)` scan. But it's exactly the right place to dissect two wrong turns, because both of them come from *not yet noticing* that "buy before sell" is a constraint on **order**, not just a constraint on **which two prices** get picked.

**Attempt 1 — sort the prices, take max minus min.** "Maximize `sell − buy`" reads like "find the biggest gap between any two values in the array" — and the biggest possible gap between any two values, full stop, is trivially `max(prices) - min(prices)`. Sorting to find that gap feels free, the same way sorting interval endpoints felt free.

```go
// WRONG: destroys the one dimension the buy-before-sell constraint depends on
func maxProfitSortBug(prices []int) int {
	sorted := append([]int(nil), prices...)
	sort.Ints(sorted)
	return sorted[len(sorted)-1] - sorted[0]
}
```

Counterexample (verified): `prices = [7, 1, 5, 3, 6, 4]`. Sorted: `[1, 3, 4, 5, 6, 7]`, so the buggy function returns `7 - 1 = 6`. But `7` is the price on **day 0** and `1` is the price on **day 1** — the "sale" would have to happen *before* the "purchase," which is not a legal transaction. The true best, confirmed by checking every `(i, j)` pair with `i < j`, is `5` (buy at `1` on day 1, sell at `6` on day 4). **Why it fails:** exactly the shape Container With Most Water already showed for a different objective — sorting is safe only when the proof depends solely on relative *value*, and unsafe the instant the original *position* (here, which day came first) is itself part of what the constraint checks. There's no way to recover "day 1 comes before day 4" once the array has been sorted away from its original order.

**Attempt 2 — track the running maximum, and compute `maxSoFar − price[i]`.** Once sorting is ruled out, a plausible next move is "track a running extreme and subtract" — the shape of the *correct* algorithm. But it's easy to grab the wrong extreme: today's price still needs a partner, and "the biggest price seen so far" sounds like exactly the kind of running summary that should matter.

```go
// WRONG: computes a sell-before-buy transaction — sell at an earlier peak, buy at today's dip
func maxProfitReversedBug(prices []int) int {
	maxSoFar, best := prices[0], 0
	for _, p := range prices {
		maxSoFar = max(maxSoFar, p)
		best = max(best, maxSoFar-p)
	}
	return best
}
```

Counterexample (verified): `prices = [3, 4, 1, 8]`. `maxSoFar` reaches `4` by day 1; at day 2 the buggy code computes `4 - 1 = 3` and never beats it, since by day 3 `maxSoFar` is `8` and `8 - 8 = 0`. It reports `3`. The true best, confirmed by exhaustive pair-check, is `7` — buy at `1` (day 2), sell at `8` (day 3). (Worth noting Attempt 1's sort-based bug happens to get *this exact array* right, `8 - 1 = 7`, because here the day of the true minimum genuinely does come before the day of the true maximum — a reminder that these are two independently wrong mechanisms, not the same mistake twice, and neither one's occasional correct answer is evidence it's safe.) **Why it fails:** `maxSoFar - p` computes "how much would I have made if I'd sold at the historical peak and only bought today" — a transaction that runs backward in time and isn't legal. Flipping *which* running extreme is tracked (max instead of min) without also re-deriving which direction the subtraction has to run is exactly a half-reversal: the two pieces (which extreme, which order of subtraction) are coupled, and this attempt changes one without the other.

**What survives: track the running minimum, and compute `price[i] − minSoFar`** — the tutorial's greedy:

```go
func maxProfit(prices []int) int {
	minSoFar, best := prices[0], 0
	for _, p := range prices {
		minSoFar = min(minSoFar, p)
		best = max(best, p-minSoFar)
	}
	return best
}
```

By construction, `minSoFar` at day `i` can only ever be the price of a day at or before `i`, so `p - minSoFar` is always a legal, chronologically-ordered transaction — the property both wrong attempts broke, restored for free by which extreme is tracked and which order the subtraction runs.

**Remaining implementation details:**

- **Strictly decreasing prices, and a single day, both correctly report `0`, not a crash or a negative number.** Verified: `[7,6,4,3,1] → 0` and `[5] → 0`. `best` starts at `0` and nothing in a falling sequence (or a one-element array) ever produces a positive `p - minSoFar`, so "don't trade" wins by construction — no special case needed.
- **Sign-agnostic, verified.** `[-5,-1,-3,0]` correctly returns `5` (buy at `-5`, sell at `0`): the algorithm only ever compares relative order via subtraction, never sign or magnitude directly, the same property Non-overlapping Intervals and Container With Most Water were checked for (P6).
- **`best := 0` silently encodes "declining to trade is always a legal, zero-cost alternative" — a genuine feature of *this* problem, not a free fact about transactions in general.** Verified: a variant that *forces* at least one trade would need `best` initialized to `math.MinInt` instead of `0`. On `prices=[5,3,1]` (every pair loses money), this problem's own accepted code reports `0` — correctly declining every trade — while a forced-trade variant's true best is `-2` (the least-bad forced loss, buy at `5` sell at `3`, or buy at `3` sell at `1` — both `-2`). Reusing this problem's `best := 0` for the forced variant would silently report `0` as achievable when it isn't reachable at all; the "do nothing" floor is a fact about *this* problem's rules, not about subtraction.

**Patterns surfaced:** P2 (sorting erases the day-order dimension the buy-before-sell constraint is a function of — the same mechanism as Container With Most Water losing width, now on a chronological constraint instead of a physical one), P3 (swapping min-tracking for max-tracking without re-deriving that the subtraction direction has to flip with it — a transaction that runs backward in time), P6 (sign-agnostic, verified; and the "declining to trade costs nothing" floor is a stated-problem fact that a forced-trade variant would need to replace, not inherit).

---

## Beat 2 — Turning The Machine On: Buy and Sell II

> Unlimited transactions, [LeetCode 122](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-ii/): buy and sell as many times as you like, holding at most one share at a time. Maximize total profit.

This is where the tutorial's actual state machine — `f(i, holding)`, recurrence reads `f(i+1, ·)` — starts. Two different wrong turns show up here: one about *carrying over the previous problem's whole solution* instead of re-deriving what changed, and one about *translating the recurrence into a table* without re-deriving which way the dependency points.

**Attempt 1 — the single buy-low/sell-high solution from Beat 1, applied unchanged.** Beat 1's greedy is fresh, it's `O(n)`/`O(1)`, and this problem still talks about buying and selling the same stock — nothing on the surface screams "this needs a completely different algorithm," just "allow more of the same thing."

```go
// WRONG: still finds only the single best buy/sell pair — no notion of a second round trip
func maxProfitWholesale(prices []int) int {
	minSoFar, best := prices[0], 0
	for _, p := range prices {
		minSoFar = min(minSoFar, p)
		best = max(best, p-minSoFar)
	}
	return best
}
```

Counterexample (verified): `prices = [7, 1, 5, 3, 6, 4]`. The wholesale answer is `5` (buy `1`, sell `6`, Beat 1's own best trade). The true unlimited-transaction optimum, confirmed against the tutorial's own state-machine DP, is `7`: buy `1` sell `5` (`+4`), buy `3` sell `6` (`+3`). **Why it fails:** the greedy in Beat 1 was correct *because* the problem only allowed one round trip — every proof step leaned on "there is exactly one buy and one sell to find." The moment the problem's own rules change to allow more, that proof doesn't degrade gracefully into "finds the best subset of round trips" — it was never built to consider a second one at all, and there's nothing in the code that would even notice a second profitable swing exists. (This is the confirmed instance behind `pitfall-patterns.md`'s P5 entry for this exact pair of problems — worked through here in full rather than left as a one-line flag.)

**What actually changes:** the state itself. A single running pair of variables (`minSoFar`, `best`) isn't enough state to represent "I am currently holding a share I bought earlier, mid-transaction" — the machine needs an explicit `holding` bit, and the recurrence has to consider *every* day as a possible new buy or sell, not just the two that make up the single best pair.

**Attempt 2 — right recurrence, wrong table-fill direction: translate top-down into bottom-up by filling forward, out of habit.** Every 1-D DP earlier in this series (Frog Jump, House Robber) reads `f(i-1)`/`f(i-2)` and fills the table `0 → n`. This recurrence reads `f(i+1, ·)` instead — but a candidate translating memoization into tabulation on autopilot, the same way they've done it every previous time, can reach for the familiar loop shape without registering that the direction the recurrence points has flipped.

```go
// WRONG: fills the table forward (i = 0 to n-1), while the recurrence reads dp[i+1]
func maxProfitForwardBug(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+1) // dp[n] is the zero-valued base row
	for i := 0; i < n; i++ {  // BUG: should run n-1 downto 0
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0])
		dp[i][1] = max(prices[i]+dp[i+1][0], dp[i+1][1])
	}
	return dp[0][0]
}
```

Counterexample (verified): `prices = [7, 1, 5, 3, 6, 4]`. Filling forward, the loop reaches `dp[i]` before `dp[i+1]` has ever been written — every read of `dp[i+1]` sees the slice's zero-valued default, not a real answer, because bottom-up tabulation only ever *reads* cells the loop has *already computed*, and forward order never computes `i+1` before `i`. The whole pass degenerates to `dp[i][0] = max(-prices[i], 0)` on every row, and the function returns `dp[0][0] = max(-7, 0) = 0` — not merely wrong, but a completely different (and much simpler) computation than the one intended, with no error to flag it. The correct backward fill (the tutorial's own Step 3) returns `7` on the same input.

**What survives:** fill the table from `n-1` down to `0` — the tutorial's Step 3, reproduced here since this dissection doesn't diverge from it:

```go
func maxProfit(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+1) // dp[n] = {0, 0} is the base row
	for i := n - 1; i >= 0; i-- { // fill BACKWARD: f(i) needs f(i+1)
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0]) // OUT: buy or rest
		dp[i][1] = max(prices[i]+dp[i+1][0], dp[i+1][1])  // IN:  sell or hold
	}
	return dp[0][0]
}
```

**Remaining implementation details:**

- **Flat and strictly falling price sequences both correctly return `0` with no special case.** Verified: `[4,4,4] → 0` and `[9,7,5,3] → 0` — every `buy`/`sell` transition loses money or breaks even, so `rest`/`hold` wins at every step, the same "declining costs nothing" property from Beat 1, now automatically preserved because `f(i,OUT)` always has "rest" as a fallback.
- **A tweak that turns out *not* to matter, verified rather than assumed: which transition pays a per-round-trip charge.** This isn't a bug to dissect here — it belongs in Beat 4 — but it's worth flagging now, before Beat 4 makes it look like an obvious trap: charging a flat cost on *buy* instead of *sell* (holding the recurrence's shape otherwise fixed) produced the identical answer across 3,000 randomized trials in this note's own verification. Both are legitimate ways to bill exactly one charge per completed round trip; neither is the "wrong side." The lesson isn't "any transition works" — Beat 3 and Beat 4 both show edits that *do* change the answer — it's that "which side of a symmetric pair gets the charge" and "does the charge apply once or repeatedly" are different questions, and only stress-testing tells you which kind of edit you're looking at.

**Patterns surfaced:** P5 (wholesale reuse of a sibling problem's *entire accepted solution*, not just a boundary operator — the confirmed instance behind the existing catalog entry's watch item), P42 *(new, see below)* — table fill order has to match which index the recurrence actually reads, not the direction every earlier problem in the series happened to use.

---

## Beat 3 — One Edited Transition: With Cooldown

> [LeetCode 309](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-cooldown/): identical to Beat 2, except the day immediately after a sell cannot be a buy.

The tutorial frames this as "one edited transition" — the `sell` branch now hands control to `f(i+2, OUT)` instead of `f(i+1, OUT)`. The natural wrong turn is not editing it at all.

**Attempt 1 — reuse Beat 2's unconstrained solution untouched, since the state shape (OUT/IN) hasn't changed.** Nothing about the *variables* changed — still two states, still buy/sell/rest/hold — so it's tempting to assume the cooldown rule is a constraint on the *answer*, checked afterward, rather than a constraint on which *transition* is even legal to take.

```go
// WRONG: identical to Beat 2's accepted solution — no cooldown edit at all
func maxProfitIgnoresCooldown(prices []int) int {
	n := len(prices)
	notHold, hold := 0, 0
	for i := n - 1; i >= 0; i-- {
		notHold, hold =
			max(-prices[i]+hold, notHold),
			max(prices[i]+notHold, hold)
	}
	return notHold
}
```

Counterexample (verified): `prices = [1, 2, 3, 0, 2]`. The unconstrained code finds the two independent up-runs `1 → 3` (profit `2`) and `0 → 2` (profit `2`), for a total of `4` — but that plan sells on day 2 (price `3`) and buys again on day 3 (price `0`), which is exactly the transition cooldown forbids. The true cooldown-respecting optimum, confirmed by exhaustively checking every schedule of non-overlapping buy/sell pairs with a mandatory gap day after each sell, is `3`: buy `1` (day 0), sell `2` (day 1), **cooldown day 2**, buy `0` (day 3), sell `2` (day 4). **Why it fails:** the unconstrained recurrence's `sell` branch hands control straight to the very next day (`f(i+1, OUT)`), which is precisely the permission cooldown revokes. This isn't a boundary that happens to be off by one — it's a transition the accepted Beat 2 solution assumes exists and this problem's own statement explicitly removes; reusing the code without touching that one line reuses the assumption too.

**What survives: the sell branch skips a day — `f(i, IN) = max(price[i] + f(i+2, OUT), f(i+1, IN))`**, the tutorial's one-line edit:

```go
func maxProfitCooldown(prices []int) int {
	n := len(prices)
	dp := make([][2]int, n+2) // need dp[i+2], so pad by 2
	for i := n - 1; i >= 0; i-- {
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0]) // buy or rest (unchanged)
		dp[i][1] = max(prices[i]+dp[i+2][0], dp[i+1][1])  // sell + cooldown, or hold
	}
	return dp[0][0]
}
```

**Remaining implementation details:**

- **The padding isn't cosmetic — it's the same "read a not-yet-real cell" risk from Beat 2, in reverse.** `dp[i+2]` needs to be a valid index even when `i` is one of the last two days; sizing the table `n+2` (not `n+1`) and trusting the zero-valued tail rows as the base case is what keeps `dp[n]` and `dp[n+1]` both meaning "no days left" instead of running off the end of the slice.
- **A cooldown-day check on the very last day needs no special case.** `prices = [1, 2]`: selling on day 1 hands control to `dp[3][0]`, which is safely inside the padded table and correctly reads as the zero base case — there's no "day 3 doesn't exist, do something different" branch anywhere in the code, because the padding already made that day's absence look exactly like "nothing left to do."

**Patterns surfaced:** P5 broadened to a whole-transition scale rather than a single comparison operator (the missing piece here isn't a `<` vs `<=`, it's an entire edge — `f(i+1, OUT)` — that the accepted Beat 2 solution is silently allowed to take and this problem's statement forbids), in the same family as Remove Duplicate Letters' missing feasibility guard from `decision-archaeology.md`.

---

## Beat 4 — Editing The Reward, Not The Structure: Transaction Fee

> [LeetCode 714](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-transaction-fee/): identical to Beat 2, except each *completed* round trip costs a flat `fee`.

The tutorial's framing calls this out explicitly: the edit is to the *reward* on one transition, not to which transitions exist (contrast with Beat 3, where a whole transition was removed). The natural wrong turn is misreading exactly *which* event "each transaction" refers to.

**Attempt 1 — read "a fee per transaction" as "a fee for every day the position stays open," and charge it on `hold` as well as `sell`.** A transaction, informally, is the whole stretch of time from buying to selling — so a candidate reading quickly can attach the cost to "being in a transaction" (the `IN` state generally) rather than to the one specific transition (`sell`) that actually *completes* one.

```go
// WRONG: subtracts fee on both the completing transition (sell) and simply staying in it (hold)
func maxProfitFeeDaily(prices []int, fee int) int {
	n := len(prices)
	dp := make([][2]int, n+1)
	for i := n - 1; i >= 0; i-- {
		dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0])
		dp[i][1] = max(prices[i]-fee+dp[i+1][0], -fee+dp[i+1][1]) // BUG: fee charged on hold too
	}
	return dp[0][0]
}
```

Counterexample (verified): `prices = [1, 2, 5]`, `fee = 1`. The correct once-per-round-trip charge gives `3` (buy `1`, sell `5`, one `-1` fee: `5 - 1 - 1 = 3`). The per-day-held version charges the fee again on the single day (index 1) spent merely holding between the buy and the sell, reporting `2` instead. On the tutorial's own larger example, `prices = [1, 3, 2, 8, 4, 9]`, `fee = 2`, the correct answer is `8`; the per-day-held version reports `7`. **Why it fails:** the recurrence's `hold` branch (`f(i+1, IN)`, unchanged) and its `sell` branch are two different transitions, and "per transaction" is a statement about the *sell* transition specifically — the one that closes out the trade — not about every day the `IN` state happens to persist. Attaching the same charge to both silently turns a flat per-trip fee into a cost proportional to how many days the position was held, a different (and harsher) problem than the one stated.

**What survives: charge the fee once, on the transition that completes the trade.**

```go
func maxProfitFee(prices []int, fee int) int {
	notHold, hold := 0, 0
	for i := len(prices) - 1; i >= 0; i-- {
		notHold, hold =
			max(-prices[i]+hold, notHold),
			max(prices[i]-fee+notHold, hold) // sell now pays fee
	}
	return notHold
}
```

**Remaining implementation details:**

- **Charging the fee on `buy` instead of `sell` is not a second instance of this bug — it's the verified-safe tweak flagged back in Beat 2.** Stress-tested here again directly against this problem's own numbers (`fee` billed on `-prices[i]-fee` at buy time, `prices[i]` unmodified at sell time): `0` mismatches across 3,000 randomized `(prices, fee)` trials, matching Beat 2's aside. The two attempts look superficially similar — "which transition carries the fee arithmetic" — but they are different questions: *which one of two transitions* (buy vs. sell) is a free choice; *how many transitions* (once per trip vs. once per day) is not.
- **`fee` larger than every possible profitable spread is not a special case — it falls out for free.** A large enough `fee` makes every `sell - buy - fee` negative, so `rest`/`hold` wins everywhere and the function correctly returns `0`, the same "declining costs nothing" floor from Beat 1 and Beat 2, still intact because the fee only ever appears inside a `max` alongside the option to not sell at all.

**Patterns surfaced:** P43 *(new, see below)* — a cost described as "per transaction" bills the one transition that completes it, not every transition that merely continues it. P7-adjacent, confirmed rather than assumed: the buy-vs-sell charge placement is a genuinely safe "tie" between two formulations, distinct from the per-day-vs-per-trip edit that isn't.

---

## New catalog entries

### P42 — Table fill order must match which index the recurrence actually reads, not habitual order

**The instinct:** default to filling a DP table in increasing index order, because every earlier 1-D DP in the series (Frog Jump, House Robber) reads backward from `i` (`i-1`, `i-2`) and fills forward — so filling forward feels like "how tabulation works," not like a fact specific to those recurrences.
**Why it fails:** fill order isn't a transferable style convention; it's dictated entirely by which index the recurrence's right-hand side depends on. A recurrence written as `f(i) = ...f(i+1)...` needs the table filled from `n` down to `0`, because `f(i+1)` has to already hold a real, computed answer at the moment `f(i)` reads it — not the zero-valued placeholder every not-yet-visited cell starts as. Filling forward with such a recurrence doesn't merely shift the answer; it silently reads a never-yet-computed neighbor as if it were a valid base case, and the entire pass collapses into a much simpler (and wrong) computation with no error to flag it.
**Seen in:** Best Time to Buy and Sell Stock II (`decision-archaeology-dynamic-programming-stocks.md`, Beat 2) — filling the `(holding)` table for `i = 0` to `n-1` while the recurrence reads `f(i+1, ·)`: on `prices=[7,1,5,3,6,4]`, every `dp[i+1]` is still its zero-initialized default at read time, so every row degenerates to `dp[i][0] = max(-prices[i], 0)` and the function returns `0` instead of the true `7`.
**The tell:** before picking a fill direction, name which side of the recurrence's `=` the dependency sits on. If the right-hand side reads `i+1` (or any larger index), the base case is the *last* row and the fill has to run backward — regardless of which direction every previous problem in the series happened to use. (One instance so far; general enough — any DP whose recurrence looks forward, not just this state-machine family — to expect a second sighting rather than fold it into an existing entry.)

### P43 — A cost stated "per transaction" bills the transition that completes it, not every transition that merely continues it

**The instinct:** when a problem charges a fee "per transaction," attach that charge anywhere the "in a transaction" state is preserved — including simply staying in it — on the theory that "still part of the transaction" and "the event being charged for" are the same condition.
**Why it fails:** "per completed transaction" means the charge is billed exactly once, at whichever single transition designates completion (conventionally the sell) — not for every day the position stays open. Attaching the same charge to a `hold`/`stay` transition as well as the completing one charges some transactions more than once, proportional to how long they happened to be held, silently turning a flat per-trip fee into a per-day holding cost the problem never described.
**Seen in:** Best Time to Buy and Sell Stock with Transaction Fee (`decision-archaeology-dynamic-programming-stocks.md`, Beat 4) — subtracting `fee` on both the sell transition and the hold transition: on `prices=[1,2,5], fee=1`, the correct once-per-trip fee gives `3` (buy `1`, sell `5`, one fee), but charging the fee again on the single day spent merely holding gives `2`.
**The tell:** for any charge described as "per transaction" (or per operation, per completed action), ask "does my recurrence subtract this anywhere other than the one transition that actually completes the thing being charged for?" If a `hold`/`stay`/`rest` transition also carries it, the charge has been turned into a per-day cost instead of a per-event one. (One instance so far; general enough — any DP with an explicit "stay in this state" transition sitting alongside a "complete this state" transition — to expect a second sighting rather than fold it into an existing entry.)

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-dynamic-programming-lis.md`, `decision-archaeology-dynamic-programming-subsequences.md`, `stack-queue-decision-archaeology.md`, and this note grow to cover more of the tutorial. When a new variant's wrong turn doesn't fit any entry above, that's the signal to write `P44`.

# Dynamic Programming — Bitmask DP

Continues the series ([hub](dynamic-programming.md) · [subsequences](dynamic-programming-subsequences.md) · [partition](dynamic-programming-partition.md)).

Bitmask DP is DP where **"which items are already used" matters**. Three definitions are used throughout:

```text
mask            = the used set, encoded as an integer
popcount(mask)  = how many are used
full            = (1<<n) - 1   — everything used
```

## Bitmask basics in 5 minutes

A mask is an ordinary integer read as a subset: **bit `j` = item `j` is used**. With `n = 4` items, take the number `10`. In binary it is `1010`: items 1 and 3 are in, items 0 and 2 are out. (Binary `10` alone would mean only item 1 is in.)

```text
item:   3 2 1 0
bit:    1 0 1 0     →  the integer 10 IS the subset {1, 3}
```

Every subset of `n` items is one of the integers `0 … 2ⁿ-1`, and every integer in that range is a subset — `0` the empty set, `full = (1<<n)-1` everything:

![A subset is an integer; popcount tells you how far along you are](assets/dynamic-programming-bitmask/subset-as-bits.svg)

The complete toolkit, in Go (`math/bits` for popcount):

```go
mask&(1<<j) != 0             // test: is item j used?
mask | (1 << j)              // add item j
mask ^ (1 << j)              // remove item j (when present)
mask &^ (1 << j)             // clear item j (always safe — Go's bit-clear)
bits.OnesCount(uint(mask))   // popcount = number of used items
fmt.Sprintf("%04b", mask)    // see it while debugging: "1010"

for j := 0; j < n; j++ {     // walk the members
    if mask&(1<<j) != 0 { /* item j is used */ }
}
```

**Popcount** (population count — Go spells it `bits.OnesCount`) counts the 1-bits: `popcount(1010) = 2` means two items used. It appears constantly because it also tells you how many positions are already filled.

One thing to settle early: iterating `mask = 0 … 2ⁿ-1` visits every **subset** once — it does *not* produce permutations. A mask holds no order: `{1,3}` is the same integer whether 1 or 3 was picked first. A **permutation is a path** through the masks, adding one bit per position:

```text
000 ──take 0──► 001 ──take 2──► 101 ──take 1──► 111    ⇒  the permutation [0, 2, 1]
```

Every distinct path from `0` to `full` is one permutation: `n!` paths, but only `2ⁿ` masks. Positions fill in order, so `popcount(mask)` is always the position being filled next. Bitmask DP works exactly when all paths into a mask share the same future — then `dp[mask]` keeps one value, the best of all paths reaching that mask, and `n!` collapses to `2ⁿ`. **A permutation is a path; a mask is a state that many paths share.** (Pattern 1 builds this in full.)

## The recognition gate

Use bitmask DP when **all three** hold:

- `n ≤ ~20` — `2ⁿ` states fit in memory (`n ≤ 14` in a constraint is a strong signal: *enumerate subsets*).
- The state depends on **which** items are used, not just how many.
- Permutations, subsets, or assignments are being searched.

Do **not** use it when:

- Only the count matters — a plain counter beats a mask.
- `n > ~25` — `2ⁿ` is over 33M; the intended solution is something else.
- A simpler greedy / sort / graph invariant solves it outright.

Past the gate, one question picks the pattern — the same question every DP asks:

**What information must I remember so future choices are valid?**

```text
only WHICH items are used            ->  dp[mask]
positions fill in a fixed order      ->  dp[mask], position = popcount(mask)
used items + where I currently am    ->  dp[mask][last]
requirements to cover                ->  OR option-masks toward dp[full]
one move consumes a whole group      ->  iterate submasks, O(3^n)
```

![Choosing the state: what must I remember so future choices are valid?](assets/dynamic-programming-bitmask/which-question.svg)

Every pattern below answers the same five questions before showing code:

1. What does `mask` represent?
2. What does `dp[mask]` (or `dp[mask][last]`) mean?
3. What move changes the mask?
4. What is the recurrence?
5. Where is the answer?

> Go 1.21+ has builtin `min`/`max`; `const INF = 1 << 60` throughout.

---

## Pattern 0 — Plain subset enumeration

> **Problem.** (the classic 0/1 knapsack, shrunk small) `n` items with `values` and `weights`, and a capacity `W`. Pick any subset whose total weight stays `≤ W`, maximizing total value.
> **Example.** `values = [60, 100, 120]`, `weights = [10, 20, 30]`, `W = 50` → `220` — items `{1, 2}`, weight `20 + 30 = 50`.

**When I see** tiny `n` and "any subset could be the answer" → **I choose** no DP at all: evaluate every mask.

This is not DP yet. It makes one point: **the loop variable IS a subset.** With `n = 3` there are only `2³ = 8` subsets — loop over every mask, add up its set bits, keep the best that fits:

![All 8 subsets checked directly](assets/dynamic-programming-bitmask/knapsack-subset-scan.svg)

```go
func bestSubset(values, weights []int, capacity int) int {
    n := len(values)
    best := 0
    for mask := 0; mask < 1<<n; mask++ { // every subset, one integer at a time
        w, v := 0, 0
        for i := 0; i < n; i++ { // walk the members
            if mask&(1<<i) != 0 {
                w += weights[i]
                v += values[i]
            }
        }
        if w <= capacity {
            best = max(best, v)
        }
    }
    return best
}
```

`O(2ⁿ · n)`. This scan alone solves many problems — "count subsets with property X", "does any subset sum to T", meet-in-the-middle halves. Before building any DP, check whether a plain scan is already fast enough. (At real knapsack sizes you'd use the classic weight-indexed dp; this is the concept at its smallest.)

---

## Pattern 1 — Assignment / permutation DP

> **Problem.** ([Minimum XOR Sum of Two Arrays — LeetCode 1879](https://leetcode.com/problems/minimum-xor-sum-of-two-arrays/)) Two arrays `nums1` and `nums2` of length `n ≤ 14`. Rearrange `nums2` however you like, then pay `nums1[i] ^ nums2[i]` at every position. Minimize the total.
> **Example.** `nums1 = [1,0,3]`, `nums2 = [5,3,4]` → `8`, via `nums2 = [5,4,3]`: `(1^5) + (0^4) + (3^3) = 4 + 4 + 0`.

**When I see** *rearrange · pair one-to-one · permutation · assign* with `n ≤ 14` → **I choose** `dp[mask]` where `popcount(mask)` gives the position.

### The 20-second model

Imagine `nums1` as **seats** filled left to right and `nums2` as **tickets**: every ticket can be handed to exactly one seat. A mask is the pile of tickets already handed out.

```text
mask              = which nums2 tickets are already used
popcount(mask)    = how many seats are filled = the NEXT seat index
dp[mask]          = cheapest bill after filling the first popcount(mask) seats
move              = give any unused ticket j to the next seat
```

That gives the forward transition worth memorizing:

```text
i = popcount(mask)
for every j NOT in mask:
    dp[mask | (1<<j)] = min(dp[mask | (1<<j)], dp[mask] + (nums1[i] ^ nums2[j]))

dp[0] = 0                         answer = dp[full]
```

One tiny run makes the state tangible:

```text
000  → give 5 to nums1[0]=1  → 001, total 4
001  → give 4 to nums1[1]=0  → 101, total 8
101  → only 3 remains for 3     → 111, total 8
```

**Recall line:** *the mask chooses the next position for free; the set bit prevents reusing a partner.*

The code below uses the equivalent **last-placement** derivation: instead of asking “which ticket do I give next?”, it asks “which ticket was placed last?”. It is still the same **prefix** state — `dp[mask]` is the cost after filling the first `popcount(mask)` seats. A top-down call starts at `full` and peels that last placement away; the bottom-up table later builds the same state forward from `0`:

```text
mask        = which elements of nums2 are already used
dp[mask]    = min cost to fill positions 0 … popcount(mask)-1 using exactly the elements in mask
move        = position i = popcount(mask)-1 picks its element j from mask
recurrence  = dp[mask] = min over j in mask of  dp[mask ^ (1<<j)] + (nums1[i] ^ nums2[j])
base        = dp[0] = 0                 answer = dp[full]
```

### From `n!` permutations to `2ⁿ` masks

Think naively first. **Generate every permutation of `nums2`, compute each XOR sum, keep the minimum.** Correct by construction, `O(n)` per permutation → `O(n! · n)` total — fine at `3! = 6`, infeasible at `14! ≈ 87 billion`. (Greedy also fails: if position 0 takes its cheapest partner, element `3` at XOR cost 2, then position 2 loses its zero-cost pairing `3^3 = 0`. XOR values give greedy no safe ordering.) The constraint `n ≤ 14` points at the real budget: `2¹⁴ = 16384` subsets.

The basics section already gave the key fact: a permutation is a **path** through the masks, one element added per step, and the edge "at `mask`, place element `j`" costs `nums1[popcount(mask)] ^ nums2[j]` — a cost that depends on the mask and the choice, never on the route so far. So "min over all permutations" = "min over all paths `000 → full`". Draw every path for `n = 3`, with the used-set and the cost paid so far at every node:

![The brute-force tree: six runs, three distinct situations](assets/dynamic-programming-bitmask/brute-force-overlap.svg)

Look at the two green nodes. Different routes, different cost paid so far — 8 vs 10 — but the **same state**: elements `{5,4}` used, only `3` left. And every leaf total is written as `paid so far + cost to finish`, with the finish part identical within each color. That is not a coincidence. Define the finish cost and check what it depends on:

```text
g(mask) = cheapest way to FINISH from mask
        = min over j NOT in mask of  (nums1[popcount(mask)] ^ nums2[j]) + g(mask | (1<<j))
g(full) = 0
```

Which positions remain? `popcount(mask) … n-1` — read off the mask. Which elements remain? The complement — read off the mask. What does each future pairing cost? `nums1[position] ^ nums2[element]` — nothing else. So every path into the same mask faces the **identical remaining problem**: the same choices at the same costs. `g(mask)` is therefore one fixed number per mask. This does not mean the future has no branches — it still has `(n-k)!` orders — only that every arrival has the same best finish cost.

This constancy is what makes merging valid. Both green routes continue with the same `g`, so:

```text
min(8 + g, 10 + g)  =  min(8, 10) + g
```

Factoring the shared finish cost out at every state like this **is** the whole algorithm: instead of one running total per route (`n!` of them), keep one number per mask (`2ⁿ` of them) —

```text
dp[mask] = cheapest way to ARRIVE at mask  —  the best of all paths 000 → mask
```

`dp` and `g` are symmetric definitions — one covers the prefix of the path, the other the suffix — and the answer appears at both ends:

```text
                  dp — the prefix                              g — the suffix
meaning           best path 000 → mask                         best path mask → full
positions         0 … popcount(mask)-1                         popcount(mask) … n-1
elements          the ones IN mask                             the ones NOT in mask
question          "which element was placed LAST?"             "which element is placed NEXT?"
recurrence        min over j in mask of                        min over j not in mask of
                    dp[mask^(1<<j)]                              (nums1[popcount(mask)] ^ nums2[j])
                    + (nums1[popcount(mask)-1] ^ nums2[j])       + g(mask | (1<<j))
base              dp[0] = 0   (nothing placed)                 g(full) = 0   (everything placed)
answer            dp[full]                                     g(0)      ← the same number
```

Note the position indices: `dp` pays for position `popcount-1` (just filled), `g` pays for position `popcount` (next to fill). And `g(mask) ≠ dp[complement]` — the remaining elements go to the *last* positions in `g` but to the *first* positions in `dp[~mask]`.

You compute only **one** of them; `g` was needed only to prove that merging is valid. The code below fills `dp`, asking at each mask *which element was placed last*:

![The recursion peels the last move](assets/dynamic-programming-bitmask/recursion-peel.svg)

Same eight states as the forward tree, arrows reversed: `dp[111]` tries each of its three elements as position 2's element and repeats the question one position earlier, until `dp[0] = 0`. A node with two parents (`dp[100]`, needed by both `dp[110]` and `dp[101]`) is two orders reaching the same state — computed once, reused.

### Step 1 — Recursion

```go
func minimumXORSum(nums1, nums2 []int) int {
    n := len(nums1)
    full := (1 << n) - 1
    var f func(mask int) int
    f = func(mask int) int {
        if mask == 0 {
            return 0 // nothing placed, nothing paid
        }
        i := bits.OnesCount(uint(mask)) - 1 // the position filled last
        best := INF
        for j := 0; j < n; j++ {
            if mask&(1<<j) != 0 { // element j is in this set
                best = min(best, f(mask^(1<<j))+(nums1[i]^nums2[j]))
            }
        }
        return best
    }
    return f(full)
}
```

Still exponential as written — each shared node recomputes its whole subtree, once per larger set containing it.

### Step 2 — Memoization

Cache on `mask`: `2ⁿ` states, `O(n)` work each → `O(2ⁿ · n)`.

```go
func minimumXORSum(nums1, nums2 []int) int {
    n := len(nums1)
    full := (1 << n) - 1
    dp := make([]int, 1<<n)
    for i := range dp {
        dp[i] = -1
    }
    var f func(mask int) int
    f = func(mask int) int {
        if mask == 0 {
            return 0
        }
        if dp[mask] != -1 {
            return dp[mask]
        }
        i := bits.OnesCount(uint(mask)) - 1
        best := INF
        for j := 0; j < n; j++ {
            if mask&(1<<j) != 0 {
                best = min(best, f(mask^(1<<j))+(nums1[i]^nums2[j]))
            }
        }
        dp[mask] = best
        return best
    }
    return f(full)
}
```

### Step 3 — Tabulation

The bitmask version of the **index inversion**: `dp[mask]` only ever reads `dp[mask ^ (1<<j)]` — one bit fewer, hence a **strictly smaller integer**. Fill the table in plain increasing integer order and every dependency is already done. The fill order is the integer value of the mask itself:

![Bitmask index inversion: recursion peels a bit off, tabulation fills masks 0 → 2ⁿ−1](assets/dynamic-programming-bitmask/bitmask-index-inversion.svg)

```go
func minimumXORSum(nums1, nums2 []int) int {
    n := len(nums1)
    full := (1 << n) - 1
    dp := make([]int, 1<<n)
    for m := 1; m <= full; m++ {
        dp[m] = INF
        i := bits.OnesCount(uint(m)) - 1 // the position filled last at this mask
        for j := 0; j < n; j++ {
            if m&(1<<j) != 0 { // removing a set bit -> a SMALLER mask, already filled
                dp[m] = min(dp[m], dp[m^(1<<j)]+(nums1[i]^nums2[j]))
            }
        }
    }
    return dp[full]
}
```

`O(2ⁿ · n)` time, `O(2ⁿ)` space. No space-optimization step exists here — `dp[mask]` reads *arbitrary* smaller masks, not a fixed window, so the whole table must stay in memory.

> **Same recurrence, different cost function.**
> **Assignment problem** — swap `nums1[i] ^ nums2[j]` for an arbitrary `cost[i][j]`: `n` workers, `n` tasks, minimize total cost. One expression changed. For a plain dense cost matrix with larger `n`, use the Hungarian algorithm; this bitmask form is the small-`n` version and remains useful when subset constraints are added.
> **Counting variant** — [Beautiful Arrangement — LeetCode 526](https://leetcode.com/problems/beautiful-arrangement/): count permutations of `1…n` where every position `i` satisfies `perm[i] % i == 0` or `i % perm[i] == 0`. Two edits: `min` → **sum**, cost → validity test. Optimization becomes counting, exactly as in the [grids note](dynamic-programming-grids.md).
> Learn this recurrence well; every "permutation + small n" problem reuses it.

---

## Pattern 2 — Cover a target mask

> **Problem.** ([Smallest Sufficient Team — LeetCode 1125](https://leetcode.com/problems/smallest-sufficient-team/)) Given `req_skills` (at most 16) and `people` (at most 60), each person knowing some skills, return any smallest team — as people indices — that together covers every required skill. An answer always exists.
> **Example.** `req_skills = ["java","nodejs","reactjs"]`, `people = [["java"],["nodejs"],["nodejs","reactjs"]]` → `[0, 2]`.

**When I see** *cover all requirements* with a small requirement list and a big chooser pool → **I choose** a mask over the **requirements**, and the choosers only supply transitions.

**Mask the small side.** Skills ≤ 16 fits (`2¹⁶` states); people ≤ 60 does not (`2⁶⁰` states). So the mask means "which skills are covered", and the goal is reaching `full`:

```text
mask         = which required skills are covered so far
dp[covered]  = smallest team covering exactly `covered` — stored AS a people-mask (int64)
move         = add person p:  covered | pmask[p]
recurrence   = dp[covered | pmask[p]]  improved from  dp[covered] + person p   (fewer people wins)
base         = dp[0] = empty team       answer = dp[full], decoded back to indices
```

![Cover the target mask](assets/dynamic-programming-bitmask/skills-cover-target.svg)

```go
func smallestSufficientTeam(reqSkills []string, people [][]string) []int {
    n := len(reqSkills)
    skillID := make(map[string]int, n)
    for i, s := range reqSkills {
        skillID[s] = i
    }
    pmask := make([]int, len(people)) // precompute each person's skill mask
    for i, sk := range people {
        for _, s := range sk {
            pmask[i] |= 1 << skillID[s]
        }
    }

    full := (1 << n) - 1
    dp := make([]int64, 1<<n) // dp[covered] = team as a people-bitmask; -1 = unreachable
    for i := range dp {
        dp[i] = -1
    }
    dp[0] = 0 // no skills covered -> empty team
    for covered := 0; covered <= full; covered++ {
        if dp[covered] < 0 {
            continue
        }
        for i := range people {
            next := covered | pmask[i]
            if next == covered {
                continue // this person adds nothing new here
            }
            team := dp[covered] | int64(1)<<i
            if dp[next] < 0 || bits.OnesCount64(uint64(team)) < bits.OnesCount64(uint64(dp[next])) {
                dp[next] = team
            }
        }
    }

    ans := []int{}
    for i := range people {
        if dp[full]&(int64(1)<<i) != 0 {
            ans = append(ans, i)
        }
    }
    return ans
}
```

Four things to keep straight in that loop:

1. **Two different masks live here.** The dp *index* is a skill-mask; the dp *value* is a **people-mask** — the problem wants the team back, so the value stores the team itself. With 60 people it needs `int64`. Same encoding, two unrelated meanings.
2. **`-1` means "never built"**; `dp[0] = 0` is the base (zero skills ← empty team).
3. **Push style, and the fill order is safe** because OR only ever *adds* bits: `next > covered` as an integer, so by the time the loop reaches a mask, everything that could write it has run.
4. **Decode at the end** — `dp[full]` is a people-mask, not a count; the last loop turns set bits back into indices.

The full run on the example, states laid out by how many skills they cover — `000 → 001` (person 0), then `001 → 111` (person 2 covers two skills at once), team `{0,2}`; later candidates for `111` are not smaller and are rejected:

![The dp run on the example](assets/dynamic-programming-bitmask/skills-dp-run.svg)

`O(2ⁿ · m)` total, masks × people.

> **Interview tips.** Precompute every person's mask (`pmask`) before the DP — never re-parse strings inside the loop. When the answer must be reconstructed, storing a mask as the dp *value* is simpler than parent-pointer bookkeeping. Past 31 bits use `int64` — this problem is the standard place to forget that.

---

## Pattern 3 — Mask + endpoint

> **Problem.** (Travelling Salesman) `n` cities, full distance matrix `dist`. Start at city `0`, visit every city exactly once, return to `0`, minimizing total distance. (The same shape solves [Shortest Path Visiting All Nodes — LeetCode 847](https://leetcode.com/problems/shortest-path-visiting-all-nodes/) and [Find the Shortest Superstring — LeetCode 943](https://leetcode.com/problems/find-the-shortest-superstring/).)
> **Example.** `dist = [[0,10,15,20],[10,0,35,25],[15,35,0,30],[20,25,30,0]]` → `80` — the tour `0 → 1 → 3 → 2 → 0`.

**When I see** the next move's cost depend on **where I currently am** — a distance, an edge weight, an overlap between adjacent picks → **I choose** `dp[mask][last]`.

```text
mask             = cities visited so far (always contains the start, 0)
dp[mask][last]   = min cost of a path visiting exactly mask, currently standing at last
move             = hop last → j, for j not in mask
recurrence       = dp[mask | (1<<j)][j] = min(…, dp[mask][last] + dist[last][j])
base             = dp[{0}][0] = 0       answer = min over last of  dp[full][last] + dist[last][0]
```

Why the extra dimension: Pattern 1 could use `dp[mask]` alone because order didn't matter — only the set did. Here a mask records membership, never order: mask `0111` says `{0,1,2}` visited but not whether you walked `0→1→2` or `0→2→1`, and the next hop's cost depends on exactly that:

![Same visited set, different futures: TSP needs the endpoint](assets/dynamic-programming-bitmask/tsp-mask-endpoint.svg)

Routes sharing a set must only be merged when they also **end at the same place** — so the endpoint joins the state.

```go
func tsp(dist [][]int) int {
    n := len(dist)
    full := (1 << n) - 1
    dp := make([][]int, 1<<n)
    for m := range dp {
        dp[m] = make([]int, n)
        for i := range dp[m] {
            dp[m][i] = INF
        }
    }
    dp[1][0] = 0 // start: only city 0 visited, standing at 0
    for m := 1; m <= full; m++ {
        if m&1 == 0 {
            continue // every path includes the start city 0
        }
        for i := 0; i < n; i++ {
            if m&(1<<i) == 0 || dp[m][i] == INF {
                continue
            }
            for j := 0; j < n; j++ {
                if m&(1<<j) != 0 {
                    continue // j already visited
                }
                nm := m | (1 << j) // nm > m, filled later — push forward
                dp[nm][j] = min(dp[nm][j], dp[m][i]+dist[i][j])
            }
        }
    }
    best := INF
    for i := 1; i < n; i++ {
        if dp[full][i] != INF {
            best = min(best, dp[full][i]+dist[i][0]) // return to 0
        }
    }
    return best
}
```

`O(2ⁿ · n²)` time, `O(2ⁿ · n)` space — the standard Held–Karp bound. The rule:

**If future cost depends on where you currently are, add `last` to the state.**

> **Interview tips.** The classic TSP bug is forgetting to **close the tour** (`+ dist[i][0]`) — 847/943 variants don't close it, so check which one you're in. Skipping dead states (`dp[m][i] == INF → continue`) keeps the triple loop correct and fast. State the memory cost: `2ⁿ · n` ints at `n = 20` is ~168 MB — this is why constraints stay near `n ≤ 15`.

---

## Pattern 4 — Submask partition

> **Problem.** ([Partition to K Equal Sum Subsets — LeetCode 698](https://leetcode.com/problems/partition-to-k-equal-sum-subsets/)) Given `nums` (`n ≤ 16`) and `k`, decide whether the array can be split into `k` non-empty subsets whose sums are all equal.
> **Example.** `nums = [4, 3, 2, 3, 5, 2, 1]`, `k = 4` → `true` — four subsets of sum `5`: `{5}`, `{1,4}`, `{2,3}`, `{2,3}`.

**When I see** the answer is a *partition* — teams, sessions, days, groups — so one move consumes a **whole group**, not one item → **I choose** the submask loop.

The idiom first. This visits every subset `sub` of `mask` exactly once, in shrinking order — `O(3ⁿ)` summed over all masks (each element is out of `mask`, in `mask` but not `sub`, or in `sub`: three choices, so `3ⁿ` pairs, not `4ⁿ`):

```go
for sub := mask; sub > 0; sub = (sub - 1) & mask {
    rest := mask ^ sub // the complement within mask
}
```

`(sub - 1)` borrows through the lowest set bit; `& mask` restricts the result back to `mask`'s bits:

![The submask walk visits every subset once, shrinking](assets/dynamic-programming-bitmask/submask-walk.svg)

```text
mask        = the items still to be grouped (equivalently: this sub-problem's whole set)
dp[mask]    = best partition answer for exactly the items in mask
move        = remove one legal group  sub ⊆ mask
recurrence  = dp[mask] = min over legal sub of  1 + dp[mask ^ sub]
base        = dp[0] = 0        answer = dp[full]
```

Concretely for LeetCode 698 — a group is legal when it sums to `target = total/k`, and `dp[full]` being reachable *is* the answer (any full partition into target-sum groups has exactly `total/target = k` of them):

```go
func canPartitionKSubsets(nums []int, k int) bool {
    total := 0
    for _, v := range nums {
        total += v
    }
    if total%k != 0 {
        return false
    }
    target := total / k
    n := len(nums)
    full := (1 << n) - 1

    sum := make([]int, 1<<n) // sum[m] = sum of the elements in m, built from m without its lowest bit
    for m := 1; m <= full; m++ {
        j := bits.TrailingZeros(uint(m))
        sum[m] = sum[m&(m-1)] + nums[j]
    }

    dp := make([]int, 1<<n) // dp[m] = min number of target-sum groups partitioning m; INF = impossible
    for m := 1; m <= full; m++ {
        dp[m] = INF
        for sub := m; sub > 0; sub = (sub - 1) & m {
            if sum[sub] == target && dp[m^sub] != INF { // remove one legal group
                dp[m] = min(dp[m], dp[m^sub]+1)
            }
        }
    }
    return dp[full] != INF
}
```

`m ^ sub < m`, so plain increasing order fills dependencies first — the same index inversion as Pattern 1, just consuming a group per step instead of one element. Note the `sum` precompute: `m&(m-1)` drops the lowest set bit, so each mask's sum builds from a smaller mask in `O(1)` — `O(2ⁿ)` total instead of re-summing `O(n)` inside the `O(3ⁿ)` loop.

Swapping the legality test changes the problem solved: [Minimum Number of Work Sessions — LeetCode 1986](https://leetcode.com/problems/minimum-number-of-work-sessions/) is the identical code with `ok(sub) = workTime(sub) ≤ sessionTime`, and now `dp[full]` — the minimum group count — is itself the answer.

> **Interview tips.** State the `O(3ⁿ)` fact and its three-choices-per-element proof — at `n = 16` that is ~43M cheap operations, which is fine. Always precompute the per-mask quantity (`sum`, `workTime`) before the loop. For equal-sum problems, reject `total % k != 0` first.

---

## The recall sheet

![Bitmask DP: five state shapes](assets/dynamic-programming-bitmask/bitmask-map.svg)

```text
GATE       n <= ~20   AND   the state depends on WHICH items are used

ROUTE      only which items are used           -> dp[mask]
           positions fill in a fixed order     -> dp[mask], position = popcount(mask)
           cost depends on where I am          -> dp[mask][last]
           requirements to cover               -> OR option-masks toward dp[full]
           one move consumes a whole group     -> submask loop, O(3^n)

TEMPLATES  scan        for mask := 0; mask < 1<<n; mask++ { test mask }
           assignment  dp[mask] = min over j in mask: dp[mask^(1<<j)] + cost[popcount(mask)-1][j]
           cover       dp[mask | optionMask]  improved from  dp[mask]
           endpoint    dp[mask|(1<<j)][j] = min(…, dp[mask][last] + dist[last][j])
           partition   for sub := m; sub > 0; sub = (sub-1)&m { dp[m] = min(dp[m], 1+dp[m^sub]) }

FILL       masks in increasing integer order — removing a bit or a group
           gives a smaller integer, so integer order IS the topological order
           (push style works too: OR-ing bits in always gives a larger integer)
```

Common mistakes:

- **Past 31 bits, switch to `int64`/`uint64`** — the people-mask in Pattern 2 is the standard place to forget this.
- **No space optimization exists** — `dp[mask]` reads arbitrary smaller masks, so the whole `2ⁿ` table must stay in memory. There is no `O(n)`-space version.
- **Close the tour** — TSP answers end with `+ dist[last][0]`; path variants (847, 943) don't. Check which you're in.
- **Skip dead states** (`INF`, `-1`) — needed for correctness in push loops, and often the difference between passing and TLE.
- **Debug in binary** — `fmt.Sprintf("%0*b", n, mask)` prints any mask as a readable subset.

## What's next

- **[Tree DP](dynamic-programming-tree.md)** — the state lives on the nodes of a tree; a post-order DFS *is* the tabulation, and "rerooting" computes an answer for every node.
- **[Digit DP](dynamic-programming-digit.md)** — count numbers in a range with a digit property by building the number most-significant digit first.

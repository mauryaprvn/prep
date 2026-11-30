# HyperLogLog

A news site shows "unique visitors today" on its dashboard. Counting page views is easy: keep one integer and add 1 for every view. Counting unique visitors is harder, because adding 1 is only correct when the visitor is new, and to know that you have to remember everyone you have already seen.

At 50 million visitors a day, remembering everyone means a set of 50 million IDs. **HyperLogLog** gives the same count in 12 KB, within about 1%, whether the site had fifty visitors or fifty million, and it never stores an ID. It hashes every visitor and keeps a few thousand small numbers that record how rare the rarest hash pattern was. Those small numbers can be merged across servers and days without ever counting a visitor twice.

## 1. Counting distinct exactly, and what it costs

The exact answer is a set:

```go
seen := map[string]struct{}{}

func visit(userID string) { seen[userID] = struct{}{} }
func uniques() int        { return len(seen) }
```

The number of distinct values is called the **cardinality** of the stream, and this code computes it exactly. The set grows with every new visitor. Fifty million 16-byte visitor IDs are 800 MB of raw bytes before the map adds its own overhead. That is 800 MB for one number. A real dashboard wants the count per article, per country, and per hour, and every slice is another set.

The second problem is worse. Distinct counts don't add up:

```text
Monday visitors:   user:1  user:2  user:3     → 3
Tuesday visitors:  user:2  user:3  user:4     → 3
Monday + Tuesday:                             → 4, not 6
```

To get the two-day count you must keep both days' sets and take their union. The same holds for twenty web servers: their twenty counts can't be summed, because one reader may hit several servers, so every ID has to travel to one place.

Sampling doesn't solve this either. Suppose you keep 1% of page views, count the distinct visitors in the sample, and multiply by 100. A reader who opens 200 pages a day almost certainly appears in the sample. A reader who opens one page appears with a 1% chance. The right multiplier depends on how visits are spread across readers, which is exactly what you don't know.

So you need three properties at once: repeats must cost nothing, the size must stay fixed as visitors grow, and two summaries must combine into the summary of the union. A hash function gives the first property for free, and the next section shows how to read a count out of hash values.

## 2. Rare patterns in random bits

A good hash function turns any ID into a 64-bit number whose bits look random: each bit is 0 or 1 with chance one half, independently of the others. Two of its properties matter here.

1. The same ID always gives the same hash. A reader who comes back 200 times produces the same 64 bits 200 times.
2. Different IDs give unrelated hashes.

Now look only at how each hash starts.

![Five bit patterns with bars that halve in length: a hash starts with 1 for 1 in 2 hashes, with 01 for 1 in 4, 001 for 1 in 8, 0001 for 1 in 16, and 00001 for 1 in 32.](assets/hyperloglog/01-halving-ladder.svg)

Half of all hashes start with `1`. A quarter start with `01`. One in eight starts with `001`. Each extra leading zero halves the odds, so a hash starts with at least `k` zeros with chance `1/2^k`.

Turn that around. If you have hashed `n` distinct IDs, you expect `n / 2^k` of them to start with at least `k` zeros. That number reaches about 1 when `n = 2^k`. So if you have hashed only three distinct IDs, a hash that starts with ten zeros would be a surprise. If you have hashed a million, you expect about a thousand such hashes. The longest run of leading zeros you have seen is a rough measure of how many distinct hashes you have looked at:

```text
longest run of leading zeros = k   →   about 2^k distinct values
```

This gives a counter that needs one small number. Hash each visitor, count the zeros before the first `1`, and keep the largest count seen so far.

![Eight visitors with the first 8 bits of their hashes. user:5's hash starts with four zeros, the longest run, so the estimate is 2 to the 4th, 16 visitors, against a true 8. user:5 visiting again produces the same hash and changes nothing.](assets/hyperloglog/02-longest-run.svg)

Eight visitors arrive. Most hashes start with zero or one zeros, and `user:5`'s hash starts with four. The counter holds 4, so the estimate is `2^4 = 16` visitors, against a true 8.

Then `user:5` comes back. The same ID gives the same hash, the same four zeros, and the counter doesn't move. So repeat visits cost nothing, and the counter measures distinct visitors: a repeat can't produce a new hash, so it can't produce a longer run.

> [!TIP]
> Repeats hash to the same value, so they can never make the pattern rarer. Hash, count the leading zeros, keep the max.

The counter is also tiny. A 64-bit hash has at most 64 leading zeros, so the largest value it can hold fits in 7 bits, and it stays that size at fifty visitors or fifty billion. The estimate of 16 for 8 visitors shows the problem the next section fixes: one counter is far too noisy to trust.

## 3. Many small counters instead of one

### One counter is noisy

The single counter has two weaknesses. Its estimate is always a power of two, so it can say 8 or 16 or 32 and nothing between. And one lucky visitor throws it off: a hash that starts with 20 zeros happens to about one visitor in a million, and when it happens on a site with ten visitors, the estimate is a million.

To see how noisy, hash 1,000 distinct IDs and record the longest run, then repeat that 4,000 times with fresh IDs. In that experiment the longest run landed anywhere from 6 to 22. About half the runs gave 9 or 10, an estimate of 512 or 1,024. One run in five gave 12 or more, an estimate of at least 4,096.

### Averaging needs independent tries

Averaging many independent estimates shrinks the noise. The direct way is to run `m` counters, each with its own hash function. That multiplies the cost: with 64 counters, every page view computes 64 hashes.

### Splitting one hash

The cheaper way uses one hash and splits it. Take the first `p` bits of the hash as an address that picks one of `m = 2^p` counters, and look for the run of zeros in the bits that remain. Each visitor updates exactly one counter. Because the address bits are random, each counter receives a random `1/m` share of the distinct visitors and runs the longest-run experiment on its share alone. These counters are called **registers**.

![user:7's hash split after 4 bits. The first four bits, 1110, are the index 14. The rest starts with three zeros and then a 1, giving rank 4. Register 14 changes from 2 to 4; the other fifteen registers are unchanged.](assets/hyperloglog/03-split-hash.svg)

With `p = 4` there are 16 registers. `user:7`'s hash starts `1110`, so it goes to register 14. The remaining bits start with three zeros and then a `1`. Register 14 already held 2 from earlier visitors, so it now holds the larger value, 4.

The register stores the position of the first `1`, which is the number of leading zeros plus one. That value is called the **rank**. The plus one exists so that `0` can mean "this register has seen nobody". Without it, an empty register would look the same as a register whose visitors all had hashes starting with `1`.

```text
x      = hash(id)                      64 bits
j      = first p bits of x             which register
rank   = leading zeros in the rest + 1
M[j]   = max(M[j], rank)
```

An update costs one hash, one shift, one count-leading-zeros instruction, and one comparison. Repeats are still free, because a returning visitor goes to the same register with the same rank.

> [!TIP]
> The first `p` bits choose the register. The rest of the bits run the experiment.

You now have `m` registers, and each one gives a rough estimate of `n/m`, the size of its share. The next step is to combine them into one number, and the obvious way to average them gives a badly wrong answer.

## 4. Combining the registers with a harmonic mean

A register holding `M` says "my share had about `2^M` visitors". Average those suggestions over all registers, multiply by `m`, and you have an estimate of `n`. The averaging method matters, as this real sketch shows.

![Sixteen registers after 40 distinct visitors. One register holds 11, an outlier. In the 2^M row, that register's bar is 2048 of a total 2178. In the 1/2^M row, its bar is almost invisible, 0.0005 of 4.0005. The arithmetic-mean estimate is 1,466 and the harmonic-mean estimate is 43, against a true 40.](assets/hyperloglog/04-harmonic-mean.svg)

Forty distinct visitors went into 16 registers. Fifteen registers hold values from 1 to 5. One visitor's hash had ten zeros after the address bits, so register 13 holds 11.

The arithmetic mean of `2^M` adds the values up and divides by 16. Register 13 alone contributes 2,048 of the total 2,178, and the estimate comes out at 1,466 for 40 visitors. A single lucky hash decides the answer, which is the single counter's problem again.

The **harmonic mean** adds the reciprocals `1/2^M` instead, then inverts the result:

```text
H = m / Σ 2^(-M[j])
```

A large `M` makes `2^(-M)` almost zero, so a lucky register adds almost nothing to the sum and can't drag the answer up. Register 13 adds 0.0005 to a total of 4.0005. The sum is dominated by the small registers, and a small register can't be lucky upward.

The full estimate multiplies by `m` and by a correction constant `α_m`:

```text
E = α_m · m · H  =  α_m · m² / Σ 2^(-M[j])

    = 0.673 · 16² / 4.0005  =  43.1          (true count: 40)
```

The constant exists because the harmonic mean of the `2^M` values overshoots `n/m` by a fixed factor, about 1.39 for large `m`. The HyperLogLog paper computes the correction once: `α_16 = 0.673`, `α_32 = 0.697`, `α_64 = 0.709`, and `α_m = 0.7213 / (1 + 1.079/m)` for 128 registers or more. You look it up; you don't derive it.

HyperLogLog differs from its predecessor in this averaging step. The predecessor, Durand and Flajolet's LogLog (2003), averaged the register values themselves, which is a geometric mean of the `2^M` values, and reached a standard error of `1.30/√m`. HyperLogLog (Flajolet, Fusy, Gandouet and Meunier, 2007) switched to the harmonic mean and reached `1.04/√m`. LogLog needs about 56% more registers for the same accuracy, because `(1.30 / 1.04)² = 1.56`.

> [!TIP]
> The harmonic mean listens to the small registers. A lucky register has a large `M`, and `2^(-M)` of a large `M` is almost zero.

The formula gives an estimate. A design also needs to know how far off that estimate is likely to be, and how much memory a given accuracy costs.

## 5. Accuracy and memory

The standard error of HyperLogLog is `1.04/√m`. In plain terms, a typical run is off by about that fraction, and about 95% of runs land within twice that. The error depends only on `m`. It doesn't depend on `n`, so a sketch that is 0.81% off at ten thousand visitors is still about 0.81% off at ten billion.

```text
p    registers m    memory (6-bit)    standard error    95% of runs within
10        1,024          768 B            3.25%              ±6.5%
12        4,096            3 KB           1.63%              ±3.3%
14       16,384           12 KB           0.81%              ±1.6%
16       65,536           48 KB           0.41%              ±0.8%
```

Each step down the table quadruples the registers and halves the error, because the error falls with the square root of `m`.

The memory column assumes 6 bits per register, and that is enough. With a 64-bit hash and `p = 14`, 50 bits remain after the address, so the rank is at most 51, and 6 bits hold values up to 63. More generally, counting to `n` exactly needs about `log₂ n` bits, but a register stores a run length of about `log₂ n`, and writing that number down needs only about `log₂ log₂ n` bits. That is where the name LogLog comes from.

For the news site, 16,384 registers in 12 KB put the 50-million count within about ±405,000 on a typical day and within ±810,000 on 95% of days. The exact set needed 800 MB.

> [!TIP]
> Remember one row: `p = 14`, 16,384 registers, 12 KB, 0.81%. Four times the memory halves the error.

The Go version of this sketch in section 8, measured at `p = 14` with 20 runs per point, had a root-mean-square error under 1% at every count tested from 100 to 10 million, except one: at 40,000 visitors it was 2.05%. That bump comes from the part of the formula that the next section fixes.

<details><summary>Check yourself: BigQuery's default precision is 15. What standard error does that give, and how much memory at 6 bits per register?</summary><p>2<sup>15</sup> = 32,768 registers. 1.04 / √32,768 = 1.04 / 181 = 0.57%. Memory is 32,768 × 6 / 8 = 24 KB.</p></details>
<details><summary>Check yourself: a reader opens 500 pages today. How many register updates change the sketch?</summary><p>At most one. Every visit hashes to the same register with the same rank, so only the first visit can raise the register, and only if its rank is larger than what the register already holds.</p></details>
<details><summary>Check yourself: why not estimate from the largest register alone?</summary><p>The largest register is the single counter from section 3 again: one lucky hash decides it. The harmonic mean uses every register and gives the lucky ones almost no weight.</p></details>

## 6. Small counts and linear counting

Feed nothing into a sketch and ask for its estimate. Every register is 0, every term `2^(-0)` is 1, the sum is `m`, and the formula returns `α_m · m`. For `p = 14` that is 11,817 visitors for an empty sketch.

The raw formula assumes every register has seen enough visitors for its run to mean something. An empty register reads as "my share had about `2^0 = 1` visitor", which is wrong when its share had none. When `n` is small compared with `m`, most registers are still 0 and the estimate stays high.

![Average estimate against the true count for 1,024 registers. The raw formula starts at 738 for an empty sketch and stays above the diagonal until about 2,500. Linear counting follows the diagonal from 0. A dashed line marks the switch point, 2.5 m = 2,560.](assets/hyperloglog/05-small-range.svg)

The fix uses a different estimate while registers are still empty, called **linear counting**. Each distinct visitor lands in a random register. One register stays empty after `n` visitors with chance `(1 - 1/m)^n`, which is close to `e^(-n/m)`. So the expected number of empty registers is `V ≈ m · e^(-n/m)`, and solving for `n` gives:

```text
n ≈ m · ln(m / V)          V = number of registers still at 0
```

At `p = 14` with 1,000 visitors, about 15,414 registers are still empty, and `16,384 · ln(16,384 / 15,414) = 1,000`. Linear counting uses only whether each register is zero, so it ignores run lengths completely, and it is very accurate while plenty of registers are empty. It is the same inversion the [Bloom filter note](01-bloom-filters.md) uses in section 7 to count keys from the fraction of set bits.

The paper's rule picks between the two: if the raw estimate is at most `2.5 m` and some register is still 0, use linear counting. The figure shows why the switch sits there: by `2.5 m` the raw curve has come within a few percent of the diagonal.

The switch is not seamless. Near `2.5 m`, linear counting is running out of empty registers and the raw formula still carries some bias, so neither estimate is at its best. That is the 2.05% bump at 40,000 visitors in section 5, since `2.5 · 16,384 = 40,960`. Two later designs remove it. HyperLogLog++ (Heule, Nunkesser and Hall at Google, 2013) measured the raw formula's bias empirically and subtracts it using a lookup table for raw estimates up to `5 m`. Otmar Ertl's estimator (2017) replaces the switch with one formula computed from how many registers hold each value, and Redis has used it since version 5.0.

The original paper also had a correction for very large counts, because it used a 32-bit hash, and near `2^32` distinct values different IDs start to share a hash. With a 64-bit hash the fraction of values lost to collisions is about `n / 2^65`, which stays negligible for any count you will meet, so HyperLogLog++ drops that correction.

> [!WARNING]
> A sketch without the small-range correction reports about `0.72 · m` for an empty input: 11,817 at `p = 14`. A hand-written estimator that skips linear counting returns that for every new article.

You now have an estimate that works from zero upward. One property from section 1 is still missing: combining summaries without double counting.

## 7. Merging sketches

Go back to Monday and Tuesday. Each day has its own sketch, built with the same `p` and the same hash function.

![Monday's 8 registers are 2 0 3 1 4 1 0 2 and Tuesday's are 1 2 3 0 2 5 1 1. The merged registers take the larger value in each position: 2 2 3 1 4 5 1 2.](assets/hyperloglog/06-merge-max.svg)

Register `j` in a sketch holds the largest rank among the visitors routed to `j`. A sketch of both days would hold the largest rank among Monday's and Tuesday's visitors routed to `j`, and that is the larger of Monday's register and Tuesday's register. So the merge is a register-by-register maximum.

A visitor seen on both days hashes to the same register with the same rank on both days, and taking the maximum counts them once. The merge is exact: it produces the same registers as one sketch fed every visitor from both days. Here is a check with 3 million visitors on each of two days, 1 million of them on both. Summing the two counts gave 6,011,619. The merged sketch reported 4,999,426, and its registers were identical to a sketch built from all 5 million visitors.

The maximum has three properties a distributed system can rely on. Order doesn't matter, so twenty servers can merge in any order or in a tree. Merging the same sketch twice changes nothing, so a retried or duplicated message can't inflate the count. And a merged sketch is an ordinary sketch, so you can merge it again later.

Each web server keeps its own sketch and ships 12 KB to an aggregator instead of every visitor ID. Each day's sketch is stored, and the count for any range of days is the merge of those days. A rolling 24-hour count keeps one sketch per hour and merges the last 24.

> [!IMPORTANT]
> Merge by taking the max, never by adding counts. Both sketches must use the same `p`, the same hash function, and the same seed.

Sketches with different `p` can still be merged after reducing the larger one. Dropping the last address bit pairs registers up, and each pair's ranks can be recomputed for the shorter address, so a `p = 15` sketch can become a `p = 14` sketch. The reverse is impossible, because the dropped bit is gone. BigQuery does this automatically: merging sketches of precision 14 and 15 returns a precision-14 sketch.

Merging adds, and nothing subtracts. To remove a visitor you would have to know whether some other visitor also reached that register's maximum, and the register doesn't record that. "This week minus Monday" can't be computed from sketches. Keep one sketch per smallest window you will need and merge upward.

### Intersections

The number of readers who visited on both days looks easy to get from the merge: `|A ∩ B| = |A| + |B| - |A ∪ B|`. The arithmetic is right, but the error is not. Each of the three estimates is off by about 0.81% of its own size, and the intersection is a small difference of large numbers.

```text
A = 10,000,000 readers   B = 10,000,000   both: 100,000   union: 19,900,000
estimates:  A 9,931,197   B 9,972,434   union 19,670,846
A + B - union = 232,785     (true: 100,000)
```

The union's typical error alone, 0.81% of 19.9 million, is about 161,000 readers, which is larger than the intersection. The answer is noise. Inclusion and exclusion works only when the intersection is a large fraction of the union. Estimating overlap reliably needs a sketch built for set similarity, listed in the [overview](00-overview.md).

## 8. A Go implementation

This version uses one byte per register for simple code; packing 6-bit registers saves 25% and is what Redis does.

```go
package hll

import (
    "errors"
    "math"
    "math/bits"
)

// HLL is a HyperLogLog sketch with 2^p one-byte registers.
type HLL struct {
    p   uint8
    reg []uint8
}

func New(p uint8) *HLL {
    if p < 4 || p > 18 {
        panic("hll: precision must be 4..18")
    }
    return &HLL{p: p, reg: make([]uint8, 1<<p)}
}

// hash64 is FNV-1a followed by MurmurHash3's 64-bit finalizer, which
// spreads every input bit over every output bit. It is deterministic,
// so sketches built in different processes can be merged.
func hash64(s string) uint64 {
    h := uint64(14695981039346656037)
    for i := 0; i < len(s); i++ {
        h ^= uint64(s[i])
        h *= 1099511628211
    }
    h ^= h >> 33
    h *= 0xff51afd7ed558ccd
    h ^= h >> 33
    h *= 0xc4ceb9fe1a85ec53
    h ^= h >> 33
    return h
}

func (h *HLL) Add(s string) {
    x := hash64(s)
    j := x >> (64 - h.p)     // the first p bits pick the register
    w := x<<h.p | 1<<(h.p-1) // the remaining bits, plus a guard bit
    rank := uint8(bits.LeadingZeros64(w)) + 1
    if rank > h.reg[j] {
        h.reg[j] = rank
    }
}

func alpha(m float64) float64 {
    switch m {
    case 16:
        return 0.673
    case 32:
        return 0.697
    case 64:
        return 0.709
    }
    return 0.7213 / (1 + 1.079/m)
}

func (h *HLL) Count() uint64 {
    m := float64(len(h.reg))
    sum, zeros := 0.0, 0
    for _, r := range h.reg {
        sum += math.Ldexp(1, -int(r)) // 2^(-r)
        if r == 0 {
            zeros++
        }
    }
    est := alpha(m) * m * m / sum
    if est <= 2.5*m && zeros > 0 {
        est = m * math.Log(m/float64(zeros)) // linear counting, section 6
    }
    return uint64(est + 0.5)
}

var ErrPrecision = errors.New("hll: sketches have different precision")

// Merge folds o into h by taking the larger value in each register.
func (h *HLL) Merge(o *HLL) error {
    if h.p != o.p {
        return ErrPrecision
    }
    for i, r := range o.reg {
        if r > h.reg[i] {
            h.reg[i] = r
        }
    }
    return nil
}
```

### The guard bit

`x << h.p` shifts the address bits out and leaves `64 - p` bits of experiment followed by `p` zeros. If the experiment bits happen to be all zero, `LeadingZeros64` would count into the padding and return up to 64. OR-ing in `1 << (p-1)` puts a `1` right after the experiment bits, so the rank can't exceed `64 - p + 1`, which is 51 at `p = 14`. Redis caps its rank the same way with a sentinel bit.

### The hash is part of the format

Two sketches can be merged only if the same ID produced the same hash in both. Go's `hash/maphash` picks a random seed per process, so two servers, or one server before and after a restart, produce sketches that can't be merged. Pin the hash function and its seed, and treat them as part of the stored format.

The hash also has to mix well, and that is easy to get wrong. With plain FNV-1a and IDs `user:0` to `user:99999`, the sketch reported 9,070 instead of 100,000, because FNV's top bits barely change between IDs that differ only in their last characters, and the top bits are the address. Using the integer ID as its own hash reported 1: small integers have all-zero top bits, so every visitor landed in register 0. Adding the finalizer fixed both. In production, use xxHash or 64-bit MurmurHash3; Redis uses MurmurHash64A.

### Checking it

With `p = 14`, adding `user:0` to `user:99999` gives 100,075. Adding the same 100,000 IDs ten more times leaves it at 100,075. An empty sketch reports 0, through linear counting, where the raw formula alone would report 11,817. Merging behaves as section 7 describes, with identical registers.

## 9. Running it in production

### Redis

Redis exposes the sketch as a string value with three commands. `PFADD key element...` adds elements. `PFCOUNT key` returns the estimate, and `PFCOUNT key1 key2...` returns the count of the union by merging on the fly without storing the result. `PFMERGE dest src...` stores the merge.

The dense format is the one from this note with a 64-bit MurmurHash64A: `p = 14`, 16,384 registers of 6 bits, 12,288 bytes of registers plus a 16-byte header, 12,304 bytes in all. Redis takes the address from the low 14 bits and counts trailing zeros in the upper 50, which is this note's layout read from the other end. Every bit of a good hash is equally random, so the two conventions are equivalent. The header also caches the last computed count, and any register change invalidates it.

A key with few elements doesn't use 12 KB. Redis starts every key in a **sparse** encoding that run-length encodes the registers: one or two bytes cover a run of up to 16,384 zero registers, and one byte covers up to four equal non-zero registers. A key with a few hundred elements stays far below the 12 KB dense size. Redis converts to the dense format when the sparse form passes `hll-sparse-max-bytes`, 3,000 bytes by default, or when a register needs a value above 32. The [Redis memory layout note](../13-redis/03-how-a-key-is-stored-in-memory.md) covers how Redis picks compact encodings in general.

### BigQuery

BigQuery's `APPROX_COUNT_DISTINCT` uses HyperLogLog++ internally. To keep sketches, `HLL_COUNT.INIT(column, precision)` returns a sketch as `BYTES` you can store in a table, with precision from 10 to 24 and 15 by default. `HLL_COUNT.MERGE` merges stored sketches and returns a count, and `HLL_COUNT.EXTRACT` reads the count from one sketch. Storing a daily sketch per article and merging at query time answers any date range without rescanning raw events.

### Sizing many sketches

A sketch per article per day for 100,000 articles would be 1.2 GB per day if every sketch were dense. Most articles have few readers, so most sketches stay sparse, and the real cost is closer to the number of non-empty registers. For a long tail of small keys, a lower `p` is also reasonable: at `p = 12` a dense sketch is 3 KB with 1.63% error, which is enough for ranking articles.

## 10. Incidents

### The weekly count is close to the sum of the daily counts

Signal: weekly unique visitors are nearly seven times the daily figure, though most readers come back every day.

<details><summary>Cause and fix</summary><p>The daily sketches were built with different hash functions or seeds, for example Go's <code>hash/maphash</code>, which seeds per process, or a library upgrade that changed the hash. A reader's registers in one sketch are unrelated to their registers in another, so the merge treats each day's readers as new people. Pin the hash and seed, store them with the sketch, and refuse to merge on a mismatch. Section 8 explains why the hash is part of the format.</p></details>

### The count is a small fraction of the real number

Signal: the sketch reports 9,070 unique users for a table that has 100,000, or reports 1 no matter how many users arrive.

<details><summary>Cause and fix</summary><p>The hash doesn't mix its top bits: plain FNV-1a on similar IDs, or an integer ID used as its own hash. The address bits barely vary, so visitors pile into a few registers. Add a finalizer or switch to xxHash or MurmurHash3, as section 8 measures.</p></details>

### A brand-new article shows thousands of readers

Signal: an article published a minute ago shows 11,817 unique readers, and small segments never report fewer than about 0.72 · m.

<details><summary>Cause and fix</summary><p>The estimator uses the raw formula with no small-range correction, so an empty sketch returns <code>α_m · m</code>. Add linear counting from section 6.</p></details>

### Accuracy tests fail only in one range

Signal: estimates are within 1% at a thousand and at a million distinct values, but around 40,000 the error is two to three times larger at <code>p = 14</code>.

<details><summary>Cause and fix</summary><p>That range is the switch between linear counting and the raw formula at <code>2.5 m</code>. Use HyperLogLog++ bias correction or Ertl's estimator, as section 6 describes. Test accuracy at counts across the whole range, including the switch point.</p></details>

### Merges fail after a configuration change

Signal: merges return a precision mismatch, or merged sketches from old and new data report strange counts.

<details><summary>Cause and fix</summary><p>A deploy changed <code>p</code>. Sketches of different precision can only be merged after reducing the larger one, as section 7 explains. Pin <code>p</code> with the hash and seed, and version the stored format.</p></details>

### An overlap report shows negative users

Signal: "readers who visited on both days" is negative, or larger than either day.

<details><summary>Cause and fix</summary><p>The report computes the intersection by inclusion and exclusion, and the union's error is larger than the intersection. Section 7 works an example where a true overlap of 100,000 is reported as 232,785. Report overlaps only when they are a large share of the union, or use a sketch built for similarity.</p></details>

## 11. What this does not solve

**It can't tell you whether a given visitor was seen.** The registers don't record IDs, so membership needs a Bloom filter or the real set.

**It can't count per item.** It answers how many distinct visitors there were, not how often each one came. Per-item frequency needs a [Count-Min sketch](06-count-min-sketch.md).

**It can't delete or subtract.** A merge only raises registers, so a removed visitor, a GDPR erasure, or a "this week minus Monday" query can't be applied to a sketch. Rebuild from the source, or keep sketches small enough in time to expire.

**It can't be exact.** A count that is billed, audited, or shown as a legal figure needs the exact set or an exact log.

Unlike a Bloom filter's error, HyperLogLog's error goes both ways: a run is as likely to be 0.8% high as 0.8% low, so there is no safe side to place it on. Its failures are also quiet. A bad hash, a missing correction, or a mismatched merge returns a plausible-looking number with no error raised, which is why every incident above starts with a count that looked wrong to a person, not with an alert.

> [!TIP]
> Before trusting a sketch in production, feed it a known number of distinct IDs from your real ID format and compare. A bad hash shows up in seconds.

## 12. Interview Use

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| Why not a set? | Memory grows with distinct values: 800 MB for 50M IDs, per slice. HyperLogLog is 12 KB at 0.81%. | Sets can't be summed across days or servers; the real cost is shipping every ID to one place for the union. |
| Why does it count distinct and not total? | The same ID always gives the same hash, so a repeat can't raise any register. | Duplicated or retried events are harmless for the same reason, and so is merging a sketch twice. |
| How accurate is it, and what does memory buy? | Standard error `1.04/√m`; `p = 14` gives 0.81%. | Error doesn't depend on `n`; 4× memory halves it. 95% of runs fall within twice the standard error. |
| Why a harmonic mean? | One lucky register would dominate an arithmetic mean; the harmonic mean gives it almost no weight. | LogLog's geometric mean gives `1.30/√m`; the harmonic mean gives `1.04/√m`. LogLog needs 56% more registers for the same accuracy. |
| What happens at small counts? | Raw formula overestimates; switch to linear counting `m · ln(m/V)` below `2.5 m`. | An empty sketch reads `0.72 · m` without it. HyperLogLog++ and Ertl's estimator fix the bump at the switch. |
| How do you get unique visitors across 200 services, or for any date range? | Each keeps a sketch; merge by register-wise max. | Merge is exact, order-free and idempotent; requires the same `p`, hash and seed; keep per-hour or per-day sketches since nothing subtracts. |
| Can you get the overlap of two audiences? | Inclusion and exclusion from the union. | The error is relative to the union; a 100,000 overlap of two 10M sets came out as 232,785. |

## 13. Quick Reference

```text
1  exact        set of IDs: memory grows with distinct count; counts don't add
                (Mon 3 + Tue 3 → 4); sampling events can't estimate distinct
2  idea         hash starts with ≥ k zeros with chance 1/2^k
                longest run k → about 2^k distinct; repeats hash the same → free
3  registers    first p bits → register j (m = 2^p); rank = leading zeros of rest + 1
                M[j] = max(M[j], rank); 0 means empty
4  estimate     E = α_m · m² / Σ 2^(-M[j])       α_m ≈ 0.7213 / (1 + 1.079/m)
                harmonic mean ignores lucky registers (16 regs, 40 visitors → 43)
5  accuracy     std error 1.04/√m, independent of n; 4× memory → ½ error
                p=10 768 B 3.25% | p=12 3 KB 1.63% | p=14 12 KB 0.81% | p=16 48 KB 0.41%
                6-bit registers: rank ≤ 64 - p + 1
6  small range  empty sketch → α_m · m (11,817 at p=14)
                if E ≤ 2.5m and V > 0: E = m · ln(m/V)
                bump near 2.5m → HLL++ bias table or Ertl's estimator (Redis 5.0+)
7  merge        register-wise max = sketch of the union, exact, idempotent
                same p, hash, seed; reduce p to merge different precisions
                no delete, no subtract; intersections by inclusion-exclusion are noise
8  code         guard bit caps rank; deterministic, well-mixed 64-bit hash
                raw FNV on user:N → 9,070 for 100,000
9  production   Redis PFADD / PFCOUNT / PFMERGE: p=14, 12,304 bytes dense,
                sparse until 3,000 bytes; BigQuery HLL_COUNT precision 10 to 24, default 15
11 limits       no membership, no per-item counts, no deletes; error goes both ways
```

## 14. Related Notes

- [Data Structures for Scale](00-overview.md): which sketch answers which question.
- [Bloom Filters](01-bloom-filters.md): the membership sketch, and the same empty-slot inversion as linear counting in section 6.
- [Redis Memory Layout](../13-redis/03-how-a-key-is-stored-in-memory.md): compact encodings like the sparse format in section 9.
- [Stream Processing](../08-async/02-stream-processing.md): windowed aggregation, where per-window sketches from section 7 are merged.

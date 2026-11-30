# Bloom Filters

A web crawler must never fetch the same page twice. So before every fetch it asks one question: have I seen this URL before?

The obvious answer is to keep every fetched URL in a set. That works until the set gets big. A billion URLs at about 80 bytes each is 80 GB of text, and the check runs before every single fetch, so it has to be fast.

A **Bloom filter** answers the same question in 1.2 GB, and it stores no URLs at all. The price is that one of its two answers can be wrong. "Never seen" is always right. "Seen" is wrong about 1% of the time at that size. Most of designing with a Bloom filter is deciding what that wrong "seen" is allowed to cost.

## 1. The exact set, and what it costs

Start with the exact answer. One map, one lookup:

```go
seen := map[string]bool{}

if seen[url] {
    return // already crawled
}
seen[url] = true
fetch(url)
```

At a thousand URLs the map is 80 KB and there is nothing to improve. At a billion URLs it holds 80 GB of keys, plus Go's map overhead on top, which is more memory than one machine should spend on one lookup, and every crawler worker would need its own copy. Moving the set to a shared store such as Redis solves the memory problem and creates a new one: every check becomes a network round trip, thousands of times slower than a memory lookup, on the step the crawler runs most often.

So ask what the lookup is for, and what each kind of wrong answer would cost.

- A **false negative** says "never seen" for a URL already fetched. The crawler fetches the page again. That wastes a request, and a later deduplication step removes the duplicate.
- A **false positive** says "seen" for a URL never fetched. The crawler skips the page, and nothing later notices, because no record of the page was ever produced.

The two errors cost different amounts. A structure that could make only one kind of error would already be useful, as long as you know which kind and where it lands. A Bloom filter makes only false positives. Section 8 works out what that means for the crawler. First, the structure, built from its simplest form.

## 2. One hash function, one bit per key

Take an array of `m` bits, all `0`, and one hash function that maps a key to a position from `0` to `m - 1`. To insert a key, hash it and set that bit to `1`. Then throw the key away.

To check a key, hash it and read that one bit.

![An array of 16 bits. a.com, b.com and c.com set bits 3, 9 and 12. Querying d.com lands on bit 7, which reads 0: never inserted. Querying e.com lands on bit 9, which b.com set: a wrong yes.](assets/bloom-filters/01-one-hash.svg)

Three keys set bits 3, 9, and 12. Now check two keys that were never inserted:

- `d.com` hashes to 7. Bit 7 is `0`. If `d.com` had been inserted, bit 7 would be `1`, so `d.com` was definitely never inserted.
- `e.com` hashes to 9. Bit 9 is `1`, because `b.com` set it. The array has no way to know which key set a bit, so it has to answer "maybe".

This tiny version already has the two properties that define a Bloom filter. A `0` proves absence, and a `1` proves nothing about any particular key.

> [!TIP]
> A `0` is proof. A `1` is only evidence that some key landed there.

One hash is too weak, though. With 10 bits per key, about 10% of the array ends up as `1`, so about 10% of absent keys land on a `1` and get a wrong "yes" (`1 - e^(-0.1) = 9.5%`). The fix is to give every key several bits.

## 3. Several hash functions

A Bloom filter is the same array with `k` hash functions instead of one. To insert a key, compute all `k` positions and set every one of them to `1`.

![m = 16 and k = 3. a.com sets bits 1, 6 and 13. b.com sets bits 6, 11 and 14. Bit 6 is shared by both keys.](assets/bloom-filters/02-insert-k3.svg)

`a.com` sets bits 1, 6, and 13. `b.com` sets bits 6, 11, and 14. Bit 6 now serves both keys. That sharing is how the array stays small, since keys reuse bits instead of each getting their own space, and it is also where wrong answers come from.

Nothing in the array records the string `a.com`. You can't list the filter's contents or recover a key from it. This is why the size doesn't depend on the keys: an 80-byte URL and a 4-byte integer both become `k` positions in the same array.

> [!IMPORTANT]
> If a key was inserted, all `k` of its bits are `1`. Every other property of the filter follows from this rule.

An insert costs `k` hash computations and `k` bit writes. It doesn't resize, rehash, or allocate, so it costs the same for the first key and the billionth.

## 4. Checking a key

To check a key, compute the same `k` positions and read those bits.

![Testing c.com at bits 3, 8 and 11: bit 3 is 0, so the check stops and the answer is definitely absent. Testing z.com at bits 6, 11 and 13: all three were set by a.com and b.com, so the filter wrongly answers probably present.](assets/bloom-filters/03-query.svg)

`c.com` hashes to 3, 8, and 11. Bit 3 is `0`. By the rule from section 3, an inserted key would have all its bits set, so `c.com` was never inserted. The check stops at that first `0` and never reads bits 8 and 11.

`z.com` hashes to 6, 11, and 13. All three are `1`: `a.com` set 6 and 13, and `b.com` set 11. `z.com` was never inserted, but each of its bits was set by some other key, so the filter answers "probably present", and it is wrong.

```text
any probed bit is 0    ->  definitely not present   (always right)
all probed bits are 1  ->  probably present         (sometimes wrong)
```

The check stops at the first `0`, so for a crawler, where most candidate URLs are new, the usual check ends after one or two reads. The answer that saves the expensive work is also the fastest one to compute.

The second line of that table is a probability, which section 6 calculates. The first line is a guarantee, and it holds only under one condition.

## 5. Why a "no" is always right

Inserts only ever change a bit from `0` to `1`, and nothing changes a bit back. So once a key is inserted, its `k` bits stay `1` for the life of the array, and a later check always finds them set. There is no sequence of inserts that makes an inserted key look absent.

The guarantee depends on that condition: bits only go up, in one array, for the filter's whole lifetime. Three ordinary operations break it.

Clearing bits to delete a key is the first.

![Deleting a.com by clearing bits 1, 6 and 13 also clears bit 6, which b.com needs. b.com then reads as definitely absent.](assets/bloom-filters/04-delete-breaks.svg)

Clearing `a.com`'s bits also clears bit 6, which `b.com` needs, and now `b.com` reads as "definitely absent". A bit records that some key landed there, never which key, so there is no safe way to clear one. Deletes need the counting or cuckoo filters in section 11.

Swapping in a new array while traffic flows is the second. When a filter is rebuilt from the source of truth, the new array starts empty, and every key reads as absent until it is refilled. Fill the new array completely before any reader sees it, then swap the pointer in one step.

Starting from an empty array after a restart is the third. An empty filter answers "definitely not present" to every key, which is a false negative for everything ever inserted. The array is a flat block of bytes, so snapshot it and load it before taking traffic.

With those three avoided, a Bloom filter makes exactly one kind of error, the false positive, and you choose its rate.

## 6. How many bits, and how many hash functions

### The two choices

You choose two numbers: `m`, the number of bits, and `k`, the number of hash functions. You know two things: `n`, the number of keys you expect, and `p`, the false-positive rate you can accept. The second pair decides the first.

To see how, work out the chance of a false positive step by step on a small filter: `m = 1,000` bits, `n = 100` keys, and `k = 7` hash functions.

1. One bit-set lands on a particular bit with chance `1/m`, so it misses that bit with chance `1 - 1/m = 0.999`.
2. Inserting 100 keys does `kn = 700` bit-sets. A bit stays `0` only if all 700 miss it: `0.999^700 ≈ 0.496`. About half the bits are still `0`.
3. An absent key is a false positive when all 7 of its bits are `1`. Each one is `1` with chance `1 - 0.496 = 0.504`, so all 7 are with chance `0.504^7 ≈ 0.0082`, which is 0.82%.

Step 2 has a shortcut. For a large `m`, `(1 - 1/m)^x` is very close to `e^(-x/m)`: here `e^(-0.7) = 0.4966` against `0.4964`. Put the three steps together with that shortcut and you get the formula every Bloom filter is sized with:

```text
p  ≈  (1 - e^(-kn/m))^k
```

### Too few or too many hash functions

Fix the array at 10 bits per key and vary `k`:

![False-positive rate against k at 10 bits per key: 9.5% at k = 1, 3.3% at k = 2, a minimum of 0.82% at k = 7, and back up to 5.5% at k = 20.](assets/bloom-filters/05-k-valley.svg)

With few hash functions, an absent key checks only a few bits and has few chances to hit a `0`. With many, every insert sets so many bits that the array fills with `1`s, and an absent key finds all ones by accident. The best value sits between: at 10 bits per key the error bottoms out at 0.82% near `k = 7`, and at `k = 20` it is back up to 5.5%.

The best `k` has a simple formula, and so does the array size that reaches a target `p`:

```text
k = (m / n) · ln 2        ≈ 0.7 × bits per key
m = -n · ln p / (ln 2)²   bits to allocate
```

At the best `k`, half the bits end up as `1`. The worked example above shows it: `k = 7` at 10 bits per key left 49.6% of the bits at `0`. In general, the best `k` makes `kn/m` equal to `ln 2 ≈ 0.69`, and `e^(-0.69) = 0.5`. Fewer ones means bits are wasted; more ones means the filter holds more keys than it was sized for.

> [!TIP]
> Three numbers to remember: `k ≈ 0.7 × bits per key`, a well-sized filter is half ones, and each probe is a separate memory read, so more `k` also costs latency.

### Bits per key

Divide the formula for `m` by `n`, and `n` disappears:

```text
bits per key = -ln p / (ln 2)²
```

The bits you spend per key depend only on the error rate you want. Key length doesn't matter, and the number of keys doesn't change the per-key cost: twice the keys need twice the array and keep the same error.

![False-positive rate on a log scale against bits per key: 10% at 4.8 bits, 1% at 9.6 bits, 0.1% at 14.4 bits, 0.01% at 19.2 bits. The line is straight.](assets/bloom-filters/06-bits-per-key.svg)

On a log scale the line is straight: every 4.8 more bits per key divides the error by ten.

> [!TIP]
> 1% costs about 10 bits per key, and each extra factor of ten costs about 5 more bits. So 0.1% is about 15 bits and 0.01% about 20. That is enough to size most filters without a calculator.

### The crawler's filter

A billion URLs at 1%:

```text
m = -10⁹ · ln(0.01) / (ln 2)²
  = -10⁹ · (-4.605) / 0.4805
  ≈ 9.59 × 10⁹ bits  ≈  1.2 GB

k = 9.59 × 0.693 ≈ 6.6   ->   7
```

So 1.2 GB and seven probes per check replace 80 GB of URLs. At 0.01% it would be 2.4 GB and 13 probes; at 0.0001%, 3.6 GB and 20 probes.

Each probe lands at a random place in a gigabyte-sized array, so each one is a separate cache miss. Choose `p` from what a wasted lookup actually costs you, and no smaller.

## 7. When more keys arrive than you sized for

The formulas assume you know `n`. If the crawler inserts more URLs than planned, nothing fails. The filter keeps accepting keys and keeps answering, and more of its "yes" answers are wrong.

![A filter sized for 1%: at 1× its planned keys the error is 1%; at 2× it is 15.8%; at 3× it is 43.7%; at 5× it is 83.3%.](assets/bloom-filters/07-saturation.svg)

The error climbs fast. A filter sized for 1% is at 15.8% with twice the planned keys and 43.7% with three times. The structure has nowhere to report this, because it doesn't know how many keys it holds.

It can estimate it, though, from one number it can always count: the fraction of bits set to `1`. Call that fraction `f`.

The current error follows directly. Each of an absent key's `k` probes lands on a `1` with chance `f`, so all `k` do with chance `f^k`. A filter with `k = 7` and 60% of its bits set has an error of `0.6^7 ≈ 2.8%`, almost three times the 1% it was built for.

The number of keys follows from section 6 read backwards. There, `n` keys left a fraction `e^(-kn/m)` of the bits at `0`. Count the zeros, which are `1 - f`, and solve for `n`:

```text
current false-positive rate  ≈  f^k
distinct keys inserted       ≈  -(m / k) · ln(1 - f)
```

The filter tested in section 12 has `m = 958,506` and `k = 7`. After 100,000 keys, 51.8% of its bits are set, and the formula gives `-(958,506 / 7) · ln(0.482) ≈ 100,000`. It counts distinct keys, because inserting the same key twice sets no new bits. This is the estimator from [Swamidass and Baldi](https://pubs.acs.org/doi/10.1021/ci600358f).

> [!WARNING]
> An overfilled filter raises no error. Watch the fraction of set bits: above 0.5 the filter holds more keys than it was sized for. Alert on the estimated false-positive rate computed from that fraction, and rebuild with a larger array before it matters.

## 8. Where a wrong "yes" is allowed to land

A Bloom filter decides whether to do some work. The 1% is harmless when that work is something you can afford to do for nothing, and it is a correctness bug when skipping the work loses something for good. The same filter at the same `p` can be right in one place and wrong in another.

### In front of a file that might hold the key

An LSM-tree storage engine keeps data in many immutable files, and a read has to find which file holds a key. Each file carries a Bloom filter over its keys. A "definitely not present" skips the file with no disk read. A false positive costs one wasted block read, and the engine moves on to the next file and still returns the correct answer. The error turns directly into wasted reads, so 10 bits per key is a comfortable default. [LSM Trees](../04-storage/04-lsm-trees.md) covers that read path.

### In the crawler

Here a false positive means a URL that was never fetched is treated as seen and skipped forever. No later step can repair it, because the only evidence the page existed was the fetch that didn't happen. At 1% over a billion URLs, that is ten million missing pages with no log line anywhere.

There are two fixes.

The first is to make `p` small enough that the loss doesn't matter. The cost grows slowly: 1% to 0.0001% takes the array from 1.2 GB to 3.6 GB and the missing pages from ten million to a thousand, with 20 probes per check instead of 7.

The second is to check before you skip. Keep the exact set in the slower store, and query it only when the filter says "probably seen". The filter's "no" needs no lookup.

![Of 100 candidate URLs, the filter answers definitely new for 89.1, which are fetched with no lookup, and probably seen for 10.9, which are checked in the exact store: 10.0 are skipped and 0.9 are fetched.](assets/bloom-filters/08-verify-flow.svg)

If one candidate in ten has really been seen, the store gets the seen ones plus the false positives among the rest:

```text
lookups per candidate  =  0.10  +  0.90 × 0.01  =  0.109
```

The store sees 11% of the traffic it would see without the filter, and every answer the crawler acts on is exact. This is the usual production design: a fast exact "no" removes most of the load from a slow exact "yes".

> [!IMPORTANT]
> Use a Bloom filter to skip work that is expensive but checkable. If the design has to treat "probably present" as a fact, the filter is in the wrong place, and no value of `p` fixes that, because `p` never reaches zero.

> [!TIP]
> Before choosing `p`, ask what the filter's "yes" makes the system do. If the answer is "one wasted read", size for cost. If it is "lose data", add a check.

## 9. A filter in Go

The whole structure fits in a few lines. Pack the bits into 64-bit words, because a `[]bool` spends a byte per bit, eight times the memory. Bit `pos` lives in word `pos / 64`, at position `pos % 64` inside that word.

```go
type Filter struct {
    bits []uint64 // m bits, 64 per word
    m, k uint64
}

func (f *Filter) Add(key []byte) {
    h1, h2 := baseHashes(key)
    for i := uint64(0); i < f.k; i++ {
        pos := (h1 + i*h2) % f.m
        f.bits[pos/64] |= 1 << (pos % 64)
    }
}

func (f *Filter) Test(key []byte) bool {
    h1, h2 := baseHashes(key)
    for i := uint64(0); i < f.k; i++ {
        pos := (h1 + i*h2) % f.m
        if f.bits[pos/64]&(1<<(pos%64)) == 0 {
            return false // a 0: definitely absent
        }
    }
    return true // all 1s: probably present
}
```

`Add` and `Test` walk the same `k` positions. `Add` sets them, and `Test` stops at the first `0`, as in sections 3 and 4.

The `k` positions come from a single hash call. Seven separate hash functions over an 80-byte URL would read the key seven times per call. Kirsch and Mitzenmacher showed in [Less Hashing, Same Performance](https://www.eecs.harvard.edu/~michaelm/postscripts/rsa2008.pdf) that two are enough: hash the key once into two 64-bit values, `h1` and `h2`, and take position `i` as `h1 + i·h2`. The error rate matches seven independent hash functions.

> [!TIP]
> One hash call per key, split into two halves, gives all `k` positions: `h1`, `h1 + h2`, `h1 + 2·h2`, and so on.

Section 12 shows the production version: where `h1` and `h2` come from, one fix to the stride, and how the filter tracks its own fill.

## 10. Merging filters from several machines

The crawler now runs on many workers, each building its own filter over the URLs it has seen. To ask "has any worker seen this URL?" you don't need to ship URLs between workers.

![Shard 1 holds a.com and b.com; shard 2 holds p.com and q.com. Their OR has the same bits as inserting all four keys into one filter. Their AND keeps bits 6 and 11, although no key is in both shards.](assets/bloom-filters/09-union.svg)

A bitwise OR of two filters is exactly the filter of the union of their keys. A bit is `1` in the OR when either input has it, and a bit is `1` in a filter when some inserted key hashed there, so the OR has a `1` in exactly the positions that inserting both key sets into one empty array would set. Each worker builds its filter with no coordination, and the merge is one pass over two byte arrays.

The requirement is that every filter uses the same `m`, `k`, and hash functions. Fix those in cluster-wide configuration before the first filter is built. A deploy that changes any of them produces filters that can't be merged, so the merge code must check that both arrays match and refuse otherwise.

AND does not give the intersection. In the figure, bits 6 and 11 survive the AND because `a.com` set bit 6 on one side and `p.com` on the other, yet no key is in both shards. The AND still has no false negatives for keys that really are in both, but it carries extra `1`s, so its error rate is higher than it looks.

Two numbers don't survive a merge either. Summing the two insert counters double-counts keys both workers saw: two filters of 40,000 keys sharing 20,000 sum to 80,000, while the true count is 60,000. The set-bit estimator from section 7 reports 60,034.

> [!TIP]
> OR to merge, never AND. And after a merge, count keys from the set bits, not from the insert counters.

## 11. Variants: deletes, unknown size, and cache misses

A classic filter has three limits: it can't delete, it needs `n` before you allocate it, and each of its `k` probes is a separate cache miss. Each variant below removes one limit and adds a cost.

### Counting Bloom filter: deletes

Replace each bit with a small counter, normally 4 bits. An insert adds 1 to its `k` counters and a delete subtracts 1.

![With counters, a.com and b.com make position 6 hold 2. Deleting a.com subtracts 1 at positions 1, 6 and 13, leaving 1 at position 6, so b.com still reads present.](assets/bloom-filters/10-counting.svg)

Position 6 holds 2 after both inserts, so deleting `a.com` leaves it at 1 and `b.com` still reads present. The array is four times larger. A 4-bit counter also stops at 15; once a counter reaches 15 it can no longer be decremented correctly, so it must stay at 15, and keys that hash there can never be fully removed.

### Cuckoo filter: deletes in less space

A cuckoo filter ([Fan et al., 2014](https://www.cs.cmu.edu/~dga/papers/cuckoo-conext2014.pdf)) stores a short **fingerprint** of each key, a few bits taken from its hash, in a table of buckets. Each key has two candidate buckets.

![Key x has fingerprint 3a and candidate buckets i1 = 2 and i2 = i1 xor hash(3a) = 5. Bucket 5 is full, so 3a goes in bucket 2.](assets/bloom-filters/11-cuckoo.svg)

Follow the insert of key `x` in the figure:

1. Hash `x`. A few bits of the hash become its fingerprint, `3a`, and the hash modulo 8 gives its first bucket, 2.
2. Compute the second bucket from the first one and the fingerprint: `2 xor hash(3a)`, which here is 5.
3. Store `3a` in whichever bucket has a free slot. Bucket 5 is full and bucket 2 has room, so `3a` goes into bucket 2.

If both buckets had been full, the filter would take out one stored fingerprint, say `77` from bucket 5, and put `3a` in its place. Then `77` needs a new home. The filter doesn't know which key `77` came from, and doesn't need to: its other bucket is `5 xor hash(77)`. XOR undoes itself, so applying it to either of a fingerprint's buckets gives the other one. If that bucket is also full, the move repeats with the fingerprint found there. The reference implementation gives up after 500 moves, and the insert fails.

A lookup reads two buckets instead of `k` scattered bits, and a delete removes one matching fingerprint. Below about 3% error, a cuckoo filter uses less space than a Bloom filter. Real implementations usually use four slots per bucket. The cost is that an insert can fail once the table is nearly full, so the caller needs a plan for that.

### Scalable Bloom filter: unknown size

Keep a chain of filters. When the newest one reaches its planned fill, add a larger one with a tighter error target, chosen so that the total error across the chain stays under your budget. Inserts go to the newest filter; a check has to test every filter in the chain, so checks slow down as the chain grows. Use it only when `n` truly can't be estimated.

### Blocked Bloom filter: one cache miss

![Classic: the seven probes of one key land in seven different cache lines. Blocked: all seven land in one cache line.](assets/bloom-filters/12-blocked.svg)

Use the key's hash to pick one 64-byte cache line, then place all `k` bits inside that line. A check reads one line instead of `k`. The error is slightly worse at the same bits per key, because some lines fill up more than others. RocksDB's Bloom filter has worked this way since `format_version=5`.

| Variant | Removes | Costs |
| --- | --- | --- |
| Counting Bloom | no delete | 4× memory; counters stuck at 15 |
| Cuckoo filter | no delete; also fewer memory reads | inserts can fail when the table is nearly full |
| Scalable Bloom | needing `n` up front | every check tests every filter in the chain |
| Blocked Bloom | `k` cache misses per check | slightly higher error at the same size |

## 12. Building it for production

Section 9's filter works. Three details decide whether it matches section 6's numbers in production: where the two base hashes come from, how the positions are spaced, and how the filter tracks its own fill. The full version follows. The constructor takes `n` and `p` and derives `m` and `k` with the formulas from section 6.

```go
package bloom

import (
    "encoding/binary"
    "errors"
    "fmt"
    "hash/fnv"
    "math"
    "math/bits"
)

// Filter is a classic Bloom filter: a bit array probed by k hash functions.
// It stores no keys. Test reports "definitely not present" or "probably
// present". It has no false negatives, no Delete, and cannot be enumerated.
type Filter struct {
    bits     []uint64 // the bit array, packed 64 bits per word
    m        uint64   // number of bits
    k        uint64   // number of hash functions
    n        uint64   // calls to Add, for reference only
    set      uint64   // bits currently 1, kept current by Add
    capacity uint64   // the n this filter was sized for
    targetP  float64  // the p this filter was sized for
}

// New sizes a filter for n expected keys at a target false-positive rate p.
func New(n uint64, p float64) *Filter {
    m := optimalM(n, p)
    k := optimalK(m, n)
    return &Filter{
        bits: make([]uint64, (m+63)/64), m: m, k: k,
        capacity: n, targetP: p,
    }
}

// optimalM is ceil(-n ln p / (ln 2)^2) from section 6.
func optimalM(n uint64, p float64) uint64 {
    if n == 0 {
        n = 1
    }
    return uint64(math.Ceil(-float64(n) * math.Log(p) / (math.Ln2 * math.Ln2)))
}

// optimalK is round((m/n) ln 2), the hash count with the lowest error.
func optimalK(m, n uint64) uint64 {
    if n == 0 {
        return 1
    }
    k := uint64(math.Round(float64(m) / float64(n) * math.Ln2))
    if k < 1 {
        k = 1
    }
    return k
}
```

### Two independent base hashes

The stride `h1 + i·h2` spreads a key's positions well only if `h1` and `h2` are unrelated to each other. FNV-1a mixes its input weakly, so the two halves of its 128-bit output are correlated. Measured with the keys described below, using the raw halves gives a false-positive rate of 2.9% against the 1.0% the formula predicts. Passing each half through a strong mixing step first brings it to 1.01%. In production, use a hash whose output needs no repair, such as the 128-bit forms of xxHash3 or MurmurHash3, and split that.

```go
// finalize is the splitmix64/murmur3 mixing step. It spreads every input bit
// into every output bit, which FNV on its own does not do.
func finalize(x uint64) uint64 {
    x ^= x >> 33
    x *= 0xff51afd7ed558ccd
    x ^= x >> 33
    x *= 0xc4ceb9fe1a85ec53
    x ^= x >> 33
    return x
}

// baseHashes returns the two values the k positions are computed from.
func baseHashes(data []byte) (uint64, uint64) {
    h := fnv.New128a()
    _, _ = h.Write(data)
    var sum [16]byte
    h.Sum(sum[:0])
    return finalize(binary.BigEndian.Uint64(sum[0:8])),
        finalize(binary.BigEndian.Uint64(sum[8:16]))
}

// index is position i of k: h1 + i*h2 + i*i, modulo m.
func (f *Filter) index(h1, h2, i uint64) uint64 {
    return (h1 + i*h2 + i*i) % f.m
}

// Add inserts a key by setting its k bits.
func (f *Filter) Add(data []byte) {
    h1, h2 := baseHashes(data)
    for i := uint64(0); i < f.k; i++ {
        idx := f.index(h1, h2, i)
        w, mask := idx>>6, uint64(1)<<(idx&63)
        if f.bits[w]&mask == 0 {
            f.bits[w] |= mask
            f.set++
        }
    }
    f.n++
}

// Test reports "probably present" (true) or "definitely not present"
// (false), stopping at the first zero bit.
func (f *Filter) Test(data []byte) bool {
    h1, h2 := baseHashes(data)
    for i := uint64(0); i < f.k; i++ {
        idx := f.index(h1, h2, i)
        if f.bits[idx>>6]&(1<<(idx&63)) == 0 {
            return false
        }
    }
    return true
}
```

### Spacing the positions

The code above computes position `i` as `h1 + i·h2 + i²`, with one more term than section 9. The plain stride has one weak case: when `h2` shares a factor with `m`, the positions repeat.

![Inserting one key with k = 7 into a 20-bit array with h1 = 3 and h2 = 10. The plain stride sets only bits 3 and 13. Adding i squared sets six different bits.](assets/bloom-filters/13-stride.svg)

With `m = 20` and `h2 = 10`, the plain stride returns to the same bit every two probes, so seven probes set only two bits, and this key gets the protection of `k = 2` instead of `k = 7`. The extra `i²` term, from Dillinger and Manolios, breaks the cycle, and the same key sets six bits. In an array of millions of bits this case almost never happens, because `h2` would have to be a multiple of a large factor of `m`. It does happen in small arrays, such as the 512-bit blocks of a blocked filter (section 11), and the term costs one multiply.

### Knowing how full it is

`Add` reads every word it touches, so it can see when it turns a `0` into a `1` and keep a running count for one comparison per probe. That makes the two estimates from section 7 constant-time, cheap enough to check on every insert. The insert counter `n` is the wrong input: it counts repeated keys twice, and after a merge (section 10) it counts shared keys twice.

```go
// recount rebuilds the set-bit count with POPCNT. Call it after loading a
// snapshot or merging, where Add did not see the writes.
func (f *Filter) recount() {
    var c uint64
    for _, w := range f.bits {
        c += uint64(bits.OnesCount64(w))
    }
    f.set = c
}

// Count estimates distinct keys by inverting set/m = 1 - e^(-kn/m).
func (f *Filter) Count() float64 {
    switch {
    case f.set == 0:
        return 0
    case f.set >= f.m:
        return math.Inf(1)
    }
    return -(float64(f.m) / float64(f.k)) * math.Log(1-float64(f.set)/float64(f.m))
}

// EstimatedFPP is the current false-positive rate, read from how full the
// array is. Alert on this.
func (f *Filter) EstimatedFPP() float64 {
    return math.Pow(float64(f.set)/float64(f.m), float64(f.k))
}

// ErrSaturated reports that the filter holds more than it was sized for.
var ErrSaturated = errors.New("bloom: filter is past its sized capacity")

// AddChecked inserts the key and reports ErrSaturated once the error rate
// has drifted past the target. It always inserts: refusing the key would
// make a key the caller believes is stored read as absent.
func (f *Filter) AddChecked(data []byte) error {
    f.Add(data)
    if f.EstimatedFPP() > f.targetP {
        return ErrSaturated
    }
    return nil
}

// Union folds other into f. Both must share m, k and the hash functions.
func (f *Filter) Union(other *Filter) error {
    if f.m != other.m || f.k != other.k {
        return fmt.Errorf("bloom: union needs identical m,k (got m=%d/%d, k=%d/%d)",
            f.m, other.m, f.k, other.k)
    }
    for i := range f.bits {
        f.bits[i] |= other.bits[i]
    }
    f.n += other.n
    f.recount()
    return nil
}
```

`AddChecked` reports instead of refusing, because a refused key would read as absent, which is the false negative section 5 rules out. It is a monitoring signal, not admission control.

### Checking it against the formula

Insert the keys `https://example.com/page/0` to `https://example.com/page/99999` into `New(100_000, 0.01)`. The filter gets `m = 958,506` bits (117 KiB) and `k = 7`. All 100,000 keys test present. Checking two million keys that were never inserted, `https://other.org/x/0` onward, gives 20,214 positives: a measured rate of 1.01% against the 1.00% target, with `EstimatedFPP` reporting 1.00% and `Count` reporting 99,973. `AddChecked` first returns `ErrSaturated` at key 99,944, right where the sizing predicts.

Run this kind of check on real keys before you trust a filter. It catches correlated hashes and wrong formulas in seconds.

## 13. Where Bloom filters run

**LSM-tree storage engines.** RocksDB, LevelDB, Cassandra, HBase, and ScyllaDB keep a filter per immutable file, so a read can skip files that can't hold the key. Ten bits per key, about 1%, is the usual setting. RocksDB also offers a Ribbon filter that reaches the same error in about 30% less memory and costs more CPU to build. Cassandra sets the rate per table with `bloom_filter_fp_chance`: 1% by default with size-tiered compaction, and 10% with leveled compaction, where a key can be in at most one file per level, so there are fewer files to skip.

**Caches.** A one-hit-wonder filter records keys requested once and admits an object to the cache only on its second request, so objects requested once never evict useful ones. A negative cache records keys known to be absent, so lookups for missing keys don't reach the origin. [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) covers both.

**Distributed joins.** Build a filter over the join keys of the small table, send it to every task scanning the large table, and drop rows that can't match before they cross the network. A false positive lets a non-matching row through and the join discards it, so the error costs only network bytes.

**Chrome Safe Browsing, until 2012.** Chrome kept a local filter of known malicious URL hashes, answered "safe" locally, and asked the server only about "probably bad" URLs. Chromium later [replaced the filter with a sorted, compressed list of 4-byte hash prefixes](https://issues.chromium.org/issues/41316945), which was both smaller and exact. A Bloom filter saves space by not storing keys, and these keys were already only four bytes long, so there was little to save. When your keys are short, price an exact structure first.

## 14. Incidents

### The false-positive rate climbs with no code change

Signal: wasted lookups rise over weeks, `EstimatedFPP` is well above the target, and more than half the bits are set.

<details><summary>Cause and fix</summary><p>The filter holds more keys than it was sized for, and section 7 shows how fast that costs: 15.8% at twice the planned keys. Nothing errors. Alert on the estimate computed from the set-bit fraction, not on the insert counter, and rebuild or shard before the alert fires.</p></details>

### The measured rate is far above the formula from day one

Signal: a filter at its planned size and with half its bits set still returns several times the predicted positives.

<details><summary>Cause and fix</summary><p>The <code>k</code> positions are correlated, so section 6's derivation doesn't hold. The usual cause is a weakly mixing hash, or two base hashes derived from each other, as section 12 measures at 2.9% against 1.0%. Run the section 12 check against real keys and switch to a hash such as xxHash3 or MurmurHash3.</p></details>

### The database is overwhelmed right after a restart

Signal: traffic to the backing store jumps to the full candidate rate when a process starts, then falls over minutes.

<details><summary>Cause and fix</summary><p>The process started with an empty array, which answers "definitely not present" to everything, so every check goes to the store the filter protects. Snapshot the array and load it before accepting traffic, or finish the rebuild before serving, as in section 5.</p></details>

### A key that was inserted reads as absent

Signal: a false negative, which section 5 says can't happen.

<details><summary>Cause and fix</summary><p>One of the three conditions in section 5 was broken: a delete cleared shared bits, or a half-built replacement array was made visible to readers. A burst of false negatives that stops on its own points to the swap.</p></details>

### Merges fail after a deploy

Signal: <code>Union</code> returns a size mismatch, or a merged filter's error rate is far off.

<details><summary>Cause and fix</summary><p>The deploy changed <code>m</code>, <code>k</code>, or the hash function, so old and new filters describe different arrays. Pin all three in cluster configuration and version the snapshot format. If lengths match and the rate is still wrong, look for code that ANDs filters, which section 10 explains doesn't give an intersection.</p></details>

### Memory doubles during the scheduled rebuild

Signal: resident memory steps to twice the normal level on a schedule.

<details><summary>Cause and fix</summary><p>Building the new array while the old one serves is what keeps section 5's guarantee, so both exist at once. Budget for twice the array, or rebuild one shard at a time.</p></details>

## 15. What this does not solve

**It can't tell you what it holds.** There is no iteration and no way to recover a key. Anything that lists or scans members needs the real set.

**It can't count per key.** Section 7's estimator counts distinct keys from the whole array. Per-key frequency needs a [Count-Min sketch](06-count-min-sketch.md), and distinct counts alone are cheaper with HyperLogLog.

**It can't delete without paying.** Section 11's counting and cuckoo filters add deletes, with more memory or with inserts that can fail.

**It can't be exact.** More bits push `p` toward zero without reaching it. A design that needs certainty on the "present" side needs a check against the real data.

The two directions of failure are worth stating. The false positive fails toward extra work, which is safe in front of a disk read or an origin fetch. An empty filter fails the other way: it says "definitely not" to everything. For a crawler that means refetching pages. For a blocklist it means reporting every URL as safe. Before deploying a filter, ask what an empty array means in your design, because a restart, a failed load, or a bad deploy will give you one.

> [!TIP]
> Ask what an empty filter says in your system. That is the answer you get after every cold start.

## 16. Interview Use

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| Why not a hash set? | A set stores keys, so memory grows with key length; a filter is a fixed bit array. 80 GB against 1.2 GB for a billion URLs. | Bits per key depend only on `p`; the alternative to one machine is a network hop on the hottest path. |
| How do you pick `k`? | `k = (m/n) ln 2`, about 0.7 × bits per key. | More isn't better: at 10 bits per key, 0.82% at `k = 7` but 5.5% at `k = 20`; each probe is also a cache miss. |
| What is the false-negative rate? | Zero, because bits only go from 0 to 1. | Three ways to lose that: deleting by clearing bits, serving a half-built rebuild, restarting with no snapshot. |
| The crawler skips pages it never fetched. Why? | False positives. | Either shrink `p` until the loss is negligible, or check the exact store on "probably seen", which costs lookups on about 11% of candidates. |
| Can you merge filters from shards? | Yes, OR them, if `m`, `k` and hashes match. | AND isn't intersection, and summed counters double-count; estimate keys from the set bits. |
| What if you need deletes? | Counting Bloom at 4× space, or a cuckoo filter. | Counters stick at 15; cuckoo inserts can fail when full. Pick the failure the system can absorb. |
| How does it fail in production? | It overfills and the error rises silently. | Twice the keys turns 1% into 15.8%; alert on the set-bit fraction, not on the insert counter. |

## 17. Quick Reference

```text
1  exact set     a map stores the keys: 80 GB for 1B URLs of 80 bytes
2  one hash      one bit per key: a 0 proves absence, a 1 proves nothing
3  k hashes      insert sets k bits; inserted key → all k bits are 1
4  check         any 0 → definitely absent (exact); all 1 → probably present
                 stops at the first 0, so "no" is the fast answer
5  no false neg  bits only go up; broken by clearing bits, a half-built swap,
                 or an empty array after restart
6  sizing        p ≈ (1 - e^(-kn/m))^k
                 m = -n ln p / (ln 2)²      k = (m/n) ln 2 ≈ 0.7 × bits per key
                 1% ≈ 9.6 bits per key, +4.8 bits per extra factor of 10
                 best k → half the bits are 1
                 1B URLs: 1% → 1.2 GB, k=7 | 0.01% → 2.4 GB, k=13
7  overfill      sized for 1%: 2× keys → 15.8%, 3× → 43.7%; no error raised
                 f = fraction of bits set:  p ≈ f^k,  n ≈ -(m/k) ln(1 - f)
8  placement     skip checkable work only; crawler: verify "probably seen"
                 lookups = 0.10 + 0.90 × 0.01 = 0.109 per candidate
9  code          pack bits in uint64; one hash split in two: position i = h1 + i·h2
10 merge         OR = filter of the union (same m, k, hashes); AND ≠ intersection
11 variants      counting: delete, 4×, stuck at 15 | cuckoo: delete, inserts can fail
                 scalable: unknown n, slower checks | blocked: 1 cache miss
12 production    independent halves (raw FNV halves measured 2.9% vs 1.0%);
                 + i² so positions don't repeat; count set bits for f
15 failure       wrong "yes" → extra work; empty filter → "no" to everything
```

## 18. Related Notes

- [Data Structures for Scale](00-overview.md): which sketch answers which question.
- [LSM Trees](../04-storage/04-lsm-trees.md): the per-file filter from section 8 inside the read path.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): one-hit-wonder and negative caches from section 13.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): how a key reaches the shard whose filter section 10 merges.

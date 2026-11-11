# Bloom Filters

A crawler must not fetch the same URL twice, so it keeps the set of URLs it has already seen and checks every candidate against that set. At a billion URLs averaging 80 bytes, the keys alone are 80 GB, and a Go map holding them costs about half again in buckets and string headers. The check sits on the hottest path in the system, so moving the set to another machine turns a 100-nanosecond lookup into a network round trip.

A **Bloom filter** answers the same question in 1.2 GB while storing no URLs at all. It keeps a fixed bit array and the evidence that keys were inserted, which costs 9.6 bits per key whether the key is an 80-byte URL or a 4-byte integer. The answer changes shape in return. "Definitely not present" is exact. "Probably present" is wrong about 1% of the time at that size, and where you let that 1% land decides whether the filter is a cheap optimisation or a correctness bug.

## 1. The exact set, and what exactness costs

Start with the exact version. One map, one lookup, no approximation:

```go
seen := map[string]bool{}

if seen[url] {
	return // already crawled
}
seen[url] = true
fetch(url)
```

At a thousand URLs this is 80 KB and nothing about it is worth changing. At ten million it is 800 MB of keys, roughly 1.2 GB live once Go's map overhead is counted, and three costs appear that were invisible before. Replaying the crawl log to rebuild the set at startup takes seconds instead of milliseconds. Ten million string headers give the garbage collector ten million pointers to trace on every cycle. And each crawler worker needs its own copy, so the memory bill multiplies by the fleet rather than being shared.

At a billion URLs the set no longer fits on a machine you want to pay for, and the obvious fix makes the latency worse. Putting the set in Redis replaces a map probe with a network round trip, on a check that runs once per candidate URL, which is the highest-rate operation the crawler performs.

So ask what the lookup is for, and what it costs to get it wrong. Two different mistakes are possible, and they are not equally bad.

The crawler can answer "new" for a URL it has already fetched. The page gets fetched a second time, which wastes a request and some bandwidth, and downstream deduplication removes the duplicate record. This is a **false negative**: the structure says a key is absent when it is present.

Or the crawler can answer "seen" for a URL it has never fetched. That page is skipped, and nothing downstream notices, because no record of it was ever produced. This is a **false positive**: the structure says a key is present when it is absent.

One of those costs a repeated request. The other silently drops a page. A structure that could be wrong in the first direction only would already be useful, and a structure wrong in the second direction only is usable if you can either tolerate the loss or verify the answer before acting on it. Section 6 does that arithmetic. First, the structure.

## 2. A bit array and k hash functions

A Bloom filter is two things:

- `m` bits, all initially `0`.
- `k` hash functions, each mapping a key to a position in `[0, m)`.

To insert a key, hash it `k` ways and set those `k` bits to `1`. The key itself is then discarded.

![Inserting a key hashes it three ways and sets those three bits to 1](assets/bloom-filters/01-insert.svg)

Here is the same insert on a filter with `m = 16` and `k = 3`, twice:

```text
initial            0  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0
                   0  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15

add "a.com"        0  1  0  0  0  0  1  0  0  0  0  0  0  1  0  0     positions 1, 6, 13
add "b.com"        0  1  0  0  0  0  1  0  0  0  0  1  0  1  1  0     positions 6, 11, 14
                                     ^                       shared with a.com
```

Nothing anywhere in that array records the string `a.com`. Its three positions were computed, three bits were turned on, and the string was dropped. You cannot list the filter's contents, iterate it, or recover a key from it. The only question it answers is whether a key could be present.

This is why the memory cost does not depend on the keys. An 80-byte URL and a 4-byte integer each turn into `k` positions in the same array, so the array size is set by how many keys you expect and how often you can afford to be wrong, never by how long they are.

Position 6 now belongs to both keys, and that sharing is the mechanism behind both of the filter's properties. It is why the array can stay small, because bits are reused instead of allocated per key, and it is why the filter will eventually claim a key is present when it is not.

The invariant to hold on to: **if a key was inserted, all `k` of its positions hold `1`.** Insert, query, and the error rate all follow from that one line.

Insert costs `k` hash evaluations and `k` bit writes, with no resizing, no rehashing, and no pointer chasing. That cost does not change as the filter fills, so the hot path stays flat from the first key to the billionth.

Only one of the two questions from section 1 is interesting now, because the invariant already decides the other.

## 3. Query: one exact answer and one guess

To test a key, hash it the same `k` ways and read those `k` bits.

If any of them is `0`, the key was never inserted. The invariant says an inserted key has all `k` bits set, so a single `0` is proof the key is absent. This answer cannot be wrong.

If all of them are `1`, the key may have been inserted, or those bits may have been set by other keys that happened to hash there. The filter cannot tell the two cases apart, because it kept no keys to compare against.

![Querying two absent keys: one finds a zero bit and is rejected exactly, the other finds three bits set by other keys and is wrongly reported present](assets/bloom-filters/02-query.svg)

Continuing the same filter:

```text
state              0  1  0  0  0  0  1  0  0  0  0  1  0  1  1  0     a.com and b.com inserted
                   0  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15

test "c.com"       positions 3, 8, 11
                   position 3 holds 0, stop here          ->  definitely not present

test "z.com"       positions 6, 11, 13
                   position 6  holds 1  (set by a.com)
                   position 11 holds 1  (set by b.com)
                   position 13 holds 1  (set by a.com)
                   all three hold 1                       ->  probably present, and wrong
```

`z.com` was never inserted. Its three positions were each set by a different earlier key, and the filter sees three ones. It has no basis on which to say anything other than "probably present".

A query stops at the first `0` it reads, so the common case in a crawler, a URL that is genuinely new, usually ends after one or two probes. That short circuit is why these filters are cheap in front of slow storage: the answer that lets you skip the expensive work is also the answer that takes the least time to produce.

The asymmetry, in the form to keep:

```text
any probed bit is 0   ->  definitely not present     (cannot be wrong)
all probed bits are 1 ->  probably present           (may be a false positive)
```

The second line is a probability, and section 5 computes it. The first line is a guarantee, and it rests on a condition that three things in ordinary operation can remove.

## 4. Why a false negative cannot happen, and what would break that

Insert only ever changes a bit from `0` to `1`, and a standard Bloom filter has no delete, so no bit ever returns to `0`. A key's `k` positions are set when it is inserted and stay set for the life of the array. A later query reads those same `k` positions, finds `1` in all of them, and answers "probably present". There is no sequence of inserts that makes an inserted key read as absent.

That argument rests on exactly one condition, which is that bits only go up, in one array, for the lifetime of the filter. Each way of violating it reintroduces false negatives, and all three are things people actually do.

**Clearing bits to support delete.** The obvious way to remove a key is to zero its `k` bits. Position 6 in section 2 belongs to both `a.com` and `b.com`, so deleting `a.com` that way clears a bit `b.com` depends on, and `b.com` now reads as absent. A bit records that some key hashed there, not which one, so there is nothing to consult before clearing it. Deletes need the counting or cuckoo variants in section 9.

**Swapping in a new array while traffic flows.** A filter that has reached its sized `n` is replaced by rebuilding it from the source of truth. The replacement starts empty, so every key reads as absent until it has been refilled. Fill the new array completely before any reader sees it, and swap the pointer in one step.

**Losing the array and starting from zero.** A restart with no snapshot gives you an empty filter, which answers "definitely not present" to everything. That is a false negative for every key ever inserted. The array is a flat run of bytes, so snapshot it and reload before taking traffic, as in section 11.

With those named, the guarantee is usable: the only error a correctly operated Bloom filter makes is a false positive, and that error has a rate you can set.

## 5. Sizing: from the keys you expect to the array you allocate

The filter has two dials, `m` bits and `k` hash functions. Give it the number of keys you expect, `n`, and the false-positive rate you can tolerate, `p`, and both dials are determined.

After `n` inserts of `k` bits each into `m` positions, the chance that a particular bit is still `0` is `(1 - 1/m)^(kn)`, which for large `m` is close to `e^(-kn/m)`. A false positive needs all `k` probed bits to be `1`, so:

```text
p  ≈  (1 - e^(-kn/m))^k
```

Minimising that over `k` gives both dials in closed form:

```text
m = -n · ln p / (ln 2)²        bits to allocate
k = (m / n) · ln 2             hash functions to use
```

Two consequences of those formulas do most of the work on a whiteboard.

**Bits per element depends only on the target error.** Divide the first formula by `n` and `n` disappears: `m/n = -ln p / (ln 2)²`. One percent costs 9.6 bits per key, and each further factor of ten in accuracy costs about 4.8 more bits per key. You provision per key, so doubling the key count doubles the array and leaves the error rate alone.

**The optimal `k` is `0.693 × m/n`, and at that `k` the array ends up half ones.** Substituting the optimum into `e^(-kn/m)` gives `e^(-ln 2) = 0.5`. A filter whose bits are much more than half set is holding more keys than it was sized for, and section 11 turns that into an alert.

Now the number from the opening. A billion URLs at 1%:

```text
m = -10⁹ · ln(0.01) / (ln 2)²
  = -10⁹ · (-4.605) / 0.4805
  ≈ 9.59 × 10⁹ bits
  ≈ 1.2 GB

k = (m/n) · ln 2 = 9.59 × 0.693 ≈ 6.6   ->   7
```

So 1.2 GB of RAM and seven probes per lookup replace 80 GB of keys, and the 1.2 GB does not grow with the length of the URLs.

![Error rate against bits per element on a log scale, and the shape of the error as k varies at a fixed ten bits per element](assets/bloom-filters/03-sizing.svg)

The right panel of that figure shows the dial people misjudge. More hash functions are not better without limit. Too few and an absent key has too few chances to find a `0`. Too many and each insert sets so many bits that the array fills early, and "all ones" becomes easy to hit by accident. At ten bits per element the error bottoms out at 0.82% around `k = 7`, and by `k = 20` it is back up to 5.5%, worse than `k = 2`.

Each probe is also an independent random position in a multi-gigabyte array, so it is its own cache miss. Raising `k` costs latency on every lookup, including the ones that were going to answer "definitely not present" anyway. Size `p` to what one wasted lookup actually costs you and no finer.

So much for the cost of the error. Section 6 is the cost of the error landing in the wrong place.

## 6. Where the false positive is allowed to land

A Bloom filter gates work. The `1%` is harmless when the gated work is something you were willing to do anyway, and it is a correctness bug when the gated work is the only thing that would have produced a correct result. The same structure, at the same `p`, is right in one position and wrong in the other.

**The comfortable position: in front of a file that might hold the key.** An LSM-tree read has to decide which of many immutable files could contain a key. Each file carries a filter over its own keys, and a filter answering "definitely not present" removes that file from the search with no I/O. A false positive costs one block read that returns nothing, and the engine goes on to the next file and still returns the correct answer. The error rate here converts directly into wasted disk reads, so 10 bits per key is a comfortable default, and Cassandra relaxes `bloom_filter_fp_chance` from 0.01 to 0.1 under levelled compaction, where a key can be in at most one file per level and the fan-out being filtered is small to begin with. [LSM Trees](../04-storage/03-lsm-trees.md) covers that read path.

**The uncomfortable position: the crawler.** A false positive means a URL that was never fetched is recorded as seen and never fetched again. No later stage can repair it, because the only evidence that the page existed was the fetch that did not happen. At 1% over a billion URLs that is ten million pages missing from the index, with no log line anywhere saying so.

There are two honest ways out, and they cost different things.

Tighten `p` until the loss is acceptable. The error is exponential in bits per key, so this is cheaper than it sounds. Going from 1% to 0.0001% takes the array from 1.2 GB to 3.6 GB and takes the pages lost from ten million to a thousand, at the cost of 20 probes per lookup instead of 7. For a crawl whose coverage is already incomplete for a dozen other reasons, a thousand pages may genuinely be below the noise.

Or verify before you skip. Keep the authoritative set in the store that was too slow to query on every candidate, and consult it only when the filter says "probably present". The filter's exact answer handles the rest with no lookup at all. If one candidate in ten has genuinely been seen, the lookup rate is the seen ones plus the false positives among the rest:

```text
lookups per candidate  =  0.10  +  0.90 × 0.01  =  0.109
```

So the store sees 11% of the traffic it would have seen without the filter, and the crawler's answers are exact. This is the normal production shape, and it describes what the filter does: a cheap exact "no" that removes most of the load from an expensive exact "yes".

The rule that falls out of the comparison: a Bloom filter may gate work that is expensive but verifiable. If a design has to treat "probably present" as a fact, the filter is in the wrong position, and no value of `p` fixes that, because `p` is never zero.

## 7. A filter in Go

The implementation is short, and three decisions in it are worth more than the rest of the code: packing the bits, deriving the `k` positions from two hashes instead of `k`, and reporting how full the filter is.

A `[]bool` would spend a byte on each bit and eight times the memory, which removes the reason to use the structure. Pack the array into 64-bit words and address it with a shift and a mask. The constructor takes `(n, p)` and derives `m` and `k`, so a caller states what it needs rather than guessing internals.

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
	n        uint64   // keys added through Add, for reference only
	set      uint64   // bits currently 1, maintained by Add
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

// optimalM is ceil(-n ln p / (ln 2)^2) from section 5.
func optimalM(n uint64, p float64) uint64 {
	if n == 0 {
		n = 1
	}
	return uint64(math.Ceil(-float64(n) * math.Log(p) / (math.Ln2 * math.Ln2)))
}

// optimalK is round((m/n) ln 2), the hash count that minimises the error.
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

Seven hash functions over an 80-byte URL would be seven passes over the key on every insert and every lookup. Kirsch and Mitzenmacher showed in [Less Hashing, Same Performance](https://www.eecs.harvard.edu/~michaelm/postscripts/rsa2008.pdf) that two hash values are enough: synthesise position `i` as `h1 + i·h2`, and the error rate matches `k` genuinely independent hashes. The variant below adds an `i²` term, from Dillinger and Manolios, which costs one multiply and removes a degenerate case. When `h2` shares a factor with `m`, the plain stride `h1 + i·h2` revisits the same positions instead of spreading over the array, and the quadratic term breaks that cycle. The formula from section 5 rarely produces an `m` where this bites, but replacing `% m` with a mask over a power-of-two `m` is a common optimisation that makes it likely.

The hash itself needs care, and most implementations get it wrong here. FNV-1a is a multiplicative chain with weak avalanche, so the two halves of its 128-bit output are visibly correlated. Measured on 100,000 keys at ten bits per element, using those halves directly gives a false-positive rate of 2.7%, against the 1.0% the formula predicts. Running each half through a strong finalizer first brings the measured rate to 1.01%. Production code should use a hash whose output needs no repair, such as xxHash3 or MurmurHash3 in their 128-bit forms, and split that.

```go
// finalize is the splitmix64/murmur3 avalanche step. It mixes every input bit
// into every output bit, which FNV on its own does not do.
func finalize(x uint64) uint64 {
	x ^= x >> 33
	x *= 0xff51afd7ed558ccd
	x ^= x >> 33
	x *= 0xc4ceb9fe1a85ec53
	x ^= x >> 33
	return x
}

// baseHashes returns the two values the k positions are synthesised from.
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

// Add inserts a key by setting its k bits. The cost does not depend on how
// many keys the filter already holds.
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

// Test reports "probably present" (true) or "definitely not present" (false),
// stopping at the first zero bit.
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

The field `n` counts calls to `Add`, which is not the same as the number of distinct keys in the filter, and after the merge in section 8 it is not even close. The array itself holds the better answer. Section 5 established that the set fraction is `1 - e^(-kn/m)`, so counting the set bits and inverting that gives the distinct key count, which is the estimator from [Swamidass and Baldi](https://pubs.acs.org/doi/10.1021/ci600358f). Over 100,000 keys it reports 99,969.

```go
// setBits is the number of ones in the array. Add keeps it current, so this
// is a field read rather than a walk.
func (f *Filter) setBits() uint64 { return f.set }

// recount rebuilds the cached count with the POPCNT instruction. Call it
// after loading a snapshot or merging, where Add did not see the writes.
func (f *Filter) recount() {
	var c uint64
	for _, w := range f.bits {
		c += uint64(bits.OnesCount64(w))
	}
	f.set = c
}

// Count estimates how many distinct keys the filter holds, by inverting
// set/m = 1 - e^(-kn/m). This is correct across a Union; f.n is not.
func (f *Filter) Count() float64 {
	x := f.setBits()
	switch {
	case x == 0:
		return 0
	case x >= f.m:
		return math.Inf(1)
	}
	return -(float64(f.m) / float64(f.k)) * math.Log(1-float64(x)/float64(f.m))
}

// EstimatedFPP is the current false-positive rate, read from how full the
// array is rather than from the n it was sized for. Alert on this.
func (f *Filter) EstimatedFPP() float64 {
	return math.Pow(float64(f.setBits())/float64(f.m), float64(f.k))
}

// ErrSaturated reports that the filter now holds more than it was sized for,
// so its false-positive rate has drifted above the p passed to New.
var ErrSaturated = errors.New("bloom: filter is past its sized capacity")

// AddChecked inserts a key and reports ErrSaturated once the filter has
// drifted past the error budget it was built with. The key is always
// inserted, whatever the check says: refusing it would make a key that the
// caller believes is present read as absent, which is the false negative
// section 4 rules out.
func (f *Filter) AddChecked(data []byte) error {
	f.Add(data)
	if f.EstimatedFPP() > f.targetP {
		return ErrSaturated
	}
	return nil
}

// Union folds other into f. Both must have been built with the same m, k and
// hash functions. The result is the filter of the union of the two key sets.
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

Reading `EstimatedFPP` from the set-bit count rather than from `f.n` matters for the same reason `Count` does. It stays correct for a filter that was merged, loaded from a snapshot, or handed keys that were already present.

`AddChecked` exists because nothing else in this type notices saturation. A filter past its sized `n` keeps accepting keys and keeps answering, and the only evidence is a rate that no caller is obliged to read. The check cannot refuse the insert, though, because a key the caller believes it stored must never read as absent, so the guard reports and the write still happens. That makes it a monitoring decision rather than an admission-control one: what the filter owes the caller is a warning early enough to act on, not a refusal.

Both of the obvious quantities to check are unsatisfactory on the insert path. The insert counter is free to read and wrong after section 8's merge, which is the case where saturation is most likely in the first place. The set-bit count is right in every case and walks a multi-gigabyte array, which is not something to do once per crawled URL.

The way out is that `Add` already knows the answer. It reads every one of the `k` words it touches, so it can see whether it turned a `0` into a `1` and keep a running count for the price of one comparison per probe. That makes `setBits` a field read, which in turn makes `Count` and `EstimatedFPP` constant time, so the guard can afford to check the rate itself rather than a proxy for it. The two paths that write bits without going through `Add`, loading a snapshot and merging, call `recount` to resynchronise.

Checking `EstimatedFPP` against the `p` the filter was built with fires at the point the sizing formula predicts. A filter built by `New(100_000, 0.01)` returns `ErrSaturated` for the first time on key 99,948.

Run it against its own prediction before trusting any of it. Inserting 100,000 keys into `New(100_000, 0.01)` gives `m = 958,506` bits, `k = 7`, and 117 KiB of array. All 100,000 keys test present. Probing two million keys that were never inserted gives 20,285 positives, a measured rate of 0.0101 against the target of 0.0100, with `EstimatedFPP` reporting 0.0100.

That is one filter on one machine. The crawler outgrew one machine two sections ago, and the `Union` method above is the reason the structure survives being split.

## 8. Merging filters across shards

The crawler now runs as a fleet, each worker owning a slice of the URL space and building its own filter over the keys it has seen. Asking "has anyone seen this URL?" should not require shipping keys between workers.

It does not, because a bitwise OR of two filters is exactly the filter of the union of their key sets. A bit is `1` in the OR when it is `1` in either input, and a bit is `1` in a filter when some inserted key hashed to that position, so the OR has a `1` in exactly the positions that one array or the other would have set. Insert both key sets into one empty array and you get the same bits.

![Two shard filters combined with OR give the filter of the union; the AND of the same two filters keeps a bit neither intersection key set](assets/bloom-filters/04-union.svg)

Each shard builds its filter independently, with no locks and no coordination, and the merge is a linear pass over two byte arrays. The requirement is that every filter in the fleet agrees on `m`, `k` and the hash functions, which means fixing those at the cluster level before the first filter is built. A rolling deploy that changes any of the three produces filters that cannot be merged, which is why `Union` returns an error rather than ORing arrays of different lengths.

Two things do not survive the merge. The first is the key count: summing the `n` of both filters double-counts anything both shards saw. In the figure's 40,000-and-40,000 case with 20,000 keys in common, the summed `n` is 80,000 and the true count is 60,000; `Count` from section 7 reports 60,004.

The second is intersection. ANDing two filters does not give the filter of the intersection of their key sets. A position survives the AND if each input had a `1` there, and those two ones can come from two unrelated keys, one on each side, with no key in the intersection hashing there at all. The result still has no false negatives for the intersection, because every intersection key set its bits in both inputs, but it carries bits the intersection's own filter would not have, so its error rate is higher than its length implies and `Count` over-reports. Union through OR is exact at the bit level. Intersection is not available.

## 9. Deletes, an unknown key count, and cache misses

Three limitations survive everything above. A classic filter cannot delete, it needs `n` before it can be allocated, and each of its `k` probes is a separate cache miss. Each variant buys back one of them and charges for it.

**Counting Bloom filter: deletes.** Replace each bit with a small counter, normally four bits. An insert increments its `k` counters and a delete decrements them, so position 6 from section 2 can be released by `a.com` while still recording that `b.com` is there. That costs four times the memory, and brings a failure mode of its own: a four-bit counter stops at 15, and once it has saturated it can no longer be decremented correctly, so it has to stay pinned at its maximum and the key that pushed it there can never be fully removed.

**Cuckoo filter: deletes in less space.** Store a short fingerprint of each key in one of two candidate buckets instead of setting bits. A delete removes one matching fingerprint, which is a real delete rather than a decrement, and a lookup touches two buckets instead of `k` scattered positions. It uses less space than a counting filter, and less than a classic Bloom filter below roughly 3% error. The cost is that an insert can fail: when both candidate buckets are full, the filter relocates existing fingerprints to make room, and a long enough relocation chain gives up. See [Fan et al., Cuckoo Filter: Practically Better Than Bloom](https://www.cs.cmu.edu/~dga/papers/cuckoo-conext2014.pdf).

**Scalable Bloom filter: an unknown key count.** Keep a chain of filters. When the active one reaches its target fill, allocate a larger one with a tighter error budget, chosen so the sum of the chain's error rates converges to the budget you set. Inserts go to the newest filter and a query has to test all of them, so lookup cost grows with the chain length. Use this when `n` genuinely cannot be estimated. When it can, one correctly sized filter is cheaper.

**Blocked Bloom filter: one cache miss.** Confine all `k` positions of a key to a single cache-line-sized block, so a lookup pulls one line instead of `k`. The error rate is slightly worse at the same bits per key, because blocks fill unevenly and an unlucky key lands in a crowded one. On a read path where cache misses dominate the latency, that trade is usually worth taking.

| Variant | Buys | Costs |
| --- | --- | --- |
| Counting Bloom | delete | 4× memory, counters that saturate at 15 and pin |
| Cuckoo filter | delete, better locality, less space below ~3% error | inserts can fail when relocation chains exhaust |
| Scalable Bloom | growth without knowing `n` | lookup tests every filter in the chain |
| Blocked Bloom | one cache miss per lookup instead of `k` | slightly worse error at the same bits per key |

Recognising which limitation a requirement hits, and naming the variant that addresses it, is most of what an interviewer is checking in this part of the conversation.

Which of them you actually meet depends on where filters are deployed, and the deployments are narrower than the variant list suggests.

## 10. Where this already runs

**LSM-tree storage engines.** RocksDB, LevelDB, Cassandra, HBase and ScyllaDB attach a filter to each immutable file so a read can skip files that cannot hold the key. Neither RocksDB nor LevelDB builds one unless you ask, for example `NewBloomFilterPolicy(10)`; ten bits per key is the conventional setting and gives about 0.8% at `k = 7`. RocksDB's Ribbon filter, `NewRibbonFilterPolicy(10)`, reaches the same rate in about seven bits per key and costs more CPU to build, so it is usually configured for the deeper levels and plain Bloom for the newest ones. Cassandra's per-table `bloom_filter_fp_chance` defaults to 0.01 under size-tiered compaction and 0.1 under levelled compaction, and changing it only takes effect as files are rewritten, so `nodetool upgradesstables -a` is part of the change.

**Caches.** A one-hit-wonder filter records the keys that have been requested once and admits an object to the cache only on its second request, which keeps objects that are never requested again from evicting useful ones. A negative cache does the reverse and remembers which keys are known to be absent, so a lookup for a key that does not exist never reaches the origin. [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) covers both.

**Distributed joins.** Build a filter over the join keys on the small side, ship it to each task scanning the big side, and drop the rows that cannot match before they are shuffled across the network. The false positive lets a non-matching row through, and the join itself discards it, so the error costs shuffle bytes and nothing else.

**Chrome's Safe Browsing, until 2012.** Chrome held a local filter over the hashes of known malicious URLs, answered "definitely safe" from memory, and asked the server only about the "probably bad" ones. Chromium then [replaced it with a sorted set of 32-bit hash prefixes](https://issues.chromium.org/issues/41316945), delta-encoded: once sorted, consecutive prefixes differ by about 8,000 on average, which fits in 16 bits. The escalation pattern survived and the filter did not, and the reason generalises. A Bloom filter's advantage comes from refusing to store long keys. Safe Browsing had already truncated its keys to four bytes, so there was little length left to discard, and an exact compressed structure beat the approximate one on both size and accuracy. When your keys are already short and you can sort them, price the exact structure before reaching for a filter.

## 11. Incidents

### The false-positive rate climbs with no change to the code

Signal: wasted lookups per second rise over weeks, `EstimatedFPP` has drifted well above the configured target, and the set-bit fraction is above 0.5.

<details><summary>Cause and fix</summary><p>The filter is holding more keys than the `n` it was sized for, which section 5 shows costs more than people expect: a filter sized for 1% at 9.6 bits per key measures 15.8% at twice that many keys, 43.7% at three times and 83.3% at five times. Nothing errors, because there is nothing in the structure that could notice. Alert on <code>EstimatedFPP</code> read from the set-bit count rather than on the <code>n</code> the code believes it has inserted, and rebuild or shard before the alert fires. Set the threshold from the cost of a wasted lookup, not from the original target.</p></details>

### The measured rate is far above the formula from the start

Signal: a filter at its sized `n` and the correct set-bit fraction still returns several times the predicted positives.

<details><summary>Cause and fix</summary><p>The `k` positions are correlated rather than independent, so section 5's derivation does not apply. The usual causes are a hash with weak avalanche, two base hashes derived from each other, or taking two halves of a 128-bit hash whose halves are not independent, which section 7 measures at 2.7% against a predicted 1.0%. Run the measurement in section 7 against real keys, not sequential integers, and compare against both the formula and the set-bit fraction: a rate that matches the formula but not the fill means the hash is clustering.</p></details>

### The backing store is overwhelmed immediately after a restart

Signal: origin or disk traffic spikes to the full candidate rate the moment a process comes up, then decays over minutes.

<details><summary>Cause and fix</summary><p>The process started with an empty array, which answers "definitely not present" to every key, so every query goes to the store the filter exists to protect. The array is a flat run of bytes with no pointers, so snapshot it and load it before the process accepts traffic. Where the filter is rebuilt from a source of truth instead, finish the rebuild before serving, as in section 4.</p></details>

### A key that was definitely inserted reads as absent

Signal: a false negative, which section 4 says cannot happen.

<details><summary>Cause and fix</summary><p>One of the three conditions in section 4 was broken. Either a delete was implemented by clearing bits, and it cleared a bit shared with the key now reading absent, or a rebuild made a partially filled array visible to readers before it was complete. Check the swap first: it is the more common of the two and it reports itself as a burst of false negatives that stops on its own.</p></details>

### Merges start failing, or a merged filter's error rate is wrong

Signal: `Union` returns a mismatch error after a deploy, or a merged filter's `Count` is far above the keys the fleet holds.

<details><summary>Cause and fix</summary><p>A rolling deploy changed `m`, `k` or the hash function, so filters built before and after it describe different arrays. Pin all three in cluster-level configuration and version the snapshot format so a mismatch is rejected at load rather than discovered at merge. If the error rate is wrong but the lengths match, check that nothing is ANDing filters to approximate an intersection, which section 8 explains does not work.</p></details>

### Memory doubles during the periodic rebuild

Signal: resident memory steps to twice the steady state on a schedule, and sometimes meets the limit.

<details><summary>Cause and fix</summary><p>Building the replacement array while the current one still serves traffic is what keeps section 4's guarantee, and it means both arrays exist at once. Budget for twice the array, or rebuild one shard at a time so the overlap is a fraction of the total rather than all of it.</p></details>

## 12. What this does not solve

**It cannot tell you what it holds.** There is no iteration, no enumeration, and no way to recover a key. Anything that has to list, scan, or report the members needs the real set somewhere.

**It cannot count or answer "how many".** The estimator in section 7 recovers the number of distinct keys from the bit fill, which is a property of the whole array. Per-key frequency is a different structure, a Count-Min sketch, and distinct cardinality alone is cheaper still with HyperLogLog.

**It cannot delete, and adding deletes costs the space.** Section 9's counting and cuckoo variants exist for this, and both give up something to get it.

**It cannot be made exact.** Raising bits per key drives `p` towards zero and never reaches it, so a design that needs certainty on the "present" side needs a verification step, not a bigger array.

Be explicit about the direction of failure, because it reverses depending on which answer your system treats as safe.

The error itself fails towards extra work. "Probably present" sends you to do the expensive thing you might not have needed, and that direction is safe in front of a file read or an origin fetch.

An absent or empty filter fails the other way, and that direction depends entirely on the question you asked. A crawler with an empty filter re-fetches pages, which costs requests. A safety check with an empty filter reports every URL as not on the blocklist, which is the unsafe answer given confidently. Before you deploy one, ask what an empty array says in your design, because an empty array is what a restart, a failed load, or a bad deploy hands you.

## 13. In an interview

Reach for a Bloom filter when a membership set will not fit in memory and one direction of error is tolerable, and name both halves. Candidates routinely give the first and skip the second.

Lead with where the error lands, because that is the design decision. For the crawler: a false positive drops a page permanently, so either tighten `p` until the loss is below the crawl's other sources of incompleteness, or verify "probably present" against the authoritative store and accept a lookup on about 11% of candidates. For a filter in front of an SSTable or an origin fetch, a false positive costs one wasted read and the answer stays correct, so 10 bits per key is fine and the conversation can move on.

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| Why not a hash set? | A set stores keys, so memory scales with key length and count; the filter stores a fixed array. 80 GB against 1.2 GB for a billion URLs. | Bits per key depend only on `p`, so key length stops mattering; and the alternative to one machine is a network hop on the hottest path. |
| How do you pick `k`? | `k = (m/n) ln 2` minimises the error. | More is not better: at 10 bits per key the error bottoms at 0.82% near `k = 7` and is 5.5% at `k = 20`. Each probe is also a cache miss, so `k` is a latency cost. |
| What is the false-negative rate? | Zero, because bits only go up and there is no delete. | Name the three ways to lose it: clearing bits for a delete, serving a half-built rebuild, and restarting with no snapshot. |
| Can you merge filters from shards? | Yes, bitwise OR, if `m`, `k` and the hashes match. | AND is not intersection, and summed `n` is wrong after a merge; estimate the count from the bit fill instead. |
| What if you need deletes? | Counting Bloom at 4× space, or a cuckoo filter. | Counting counters saturate at 15 and pin; cuckoo inserts can fail outright. Name which failure the system can absorb. |
| How does it break in production? | Saturation past the sized `n` raises the error silently. | Twice the keys takes 1% to 15.8%. Alert on the set-bit fraction, not on the insert counter, because the counter is wrong after a merge or a reload. |

The mistake that costs the most points is letting "probably present" drive an action that cannot be checked or undone. The filter gates expensive verifiable work. If the design has to believe it, the filter is in the wrong place.

## 14. Quick Reference

```text
structure        m bits + k hash functions; stores no keys, cannot be enumerated or deleted from
invariant        an inserted key has all k of its positions set to 1
insert           set k bits; O(k), unchanged as the filter fills
query            any 0 -> definitely not present (exact); all 1 -> probably present (may be wrong)
short circuit    stops at the first 0, so the cheap answer is also the fast one
no false neg     bits only go up, one array, whole lifetime; broken by bit-clearing deletes,
                 a half-built rebuild made visible, or a restart with no snapshot
sizing           m = -n ln p / (ln 2)^2        k = (m/n) ln 2
bits per key     depends only on p, never on n or key length
                 1% = 9.6 bits, each further 10x costs ~4.8 more bits per key
optimum          at optimal k the array is half ones; much fuller means over-inserted
k is a valley    at m/n = 10: k=2 -> 3.3%, k=7 -> 0.82%, k=20 -> 5.5%; each probe is a cache miss
table            10% 4.8 bits k=3 | 1% 9.6 k=7 | 0.1% 14.4 k=10 | 0.01% 19.2 k=13 | 0.001% 24 k=17
1B URLs          1% -> 1.2 GB, 7 probes | 0.01% -> 2.4 GB, 13 | 0.0001% -> 3.6 GB, 20
hashing          two base hashes, position i = h1 + i*h2 + i*i mod m (Kirsch-Mitzenmacher)
                 halves of a weakly-avalanched hash measured 2.7% against a predicted 1.0%
placement        gates expensive verifiable work; never an unverifiable or irreversible action
crawler cost     verify "probably present" only: lookups = P(seen) + P(new)*p = 0.10 + 0.009
saturation       sized for 1%: 2x keys -> 15.8%, 3x -> 43.7%, 5x -> 83.3%, no error raised
monitor          EstimatedFPP and Count from the set-bit fraction, not from the insert counter
merge            OR is exactly the union's filter, if m, k and hashes match
                 AND is not the intersection's filter; summed n double-counts
variants         counting (delete, 4x, counters pin at 15) | cuckoo (delete, inserts can fail)
                 scalable (unknown n, chain of lookups) | blocked (1 cache miss, slightly worse p)
fail direction   the error fails towards extra work; an empty filter answers "definitely not"
                 to everything, which is safe for a crawler and unsafe for a blocklist
```

## 15. Related Notes

- [Data Structures for Scale](00-overview.md): which sketch answers which question, and where the membership filters sit among them.
- [LSM Trees](../04-storage/03-lsm-trees.md): the per-file filter in section 6, inside the read path it exists to shorten.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the one-hit-wonder and negative-cache placements from section 10.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): how a key reaches the shard whose filter in section 8 covers it.

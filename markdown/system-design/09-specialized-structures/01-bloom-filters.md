# Bloom Filters

> Part of [Data Structures for Scale](00-overview.md). A staff-level walkthrough of the Bloom filter: the structure you reach for when a *set* no longer fits in memory and you accept errors in exactly one safe direction.

---

## 0. The running example: a URL crawler

We build one system across the entire note: a web crawler that must never re-fetch a URL it has already seen. We start it small and grow it through four labelled phases. Each phase's problem forces the next design choice. By the end you will have built the kind of Bloom filter tier that Cassandra and Chrome use, and you will know why each parameter has the value it does.

```mermaid
flowchart LR
    A["Phase 1<br/>1K URLs<br/>in-memory hash set"] --> B["Phase 2<br/>10M URLs<br/>hash set groans"]
    B --> C["Phase 3<br/>1B URLs<br/>Bloom filter"]
    C --> D["Phase 4<br/>100B URLs<br/>sharded + merged filters"]
    style A fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    style B fill:#fff8e1,stroke:#f57c00,color:#e65100
    style C fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    style D fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
```

Each section below introduces or refines the crawler. The math, the code, and the operational notes attach to a phase you can point at.

---

## 1. Phase 1: 1,000 URLs in a hash set

You're crawling a single small forum. Before fetching a URL, the crawler asks one question. At scale it asks this billions of times a day, and today it asks it a thousand times a day:

> *"Have I already seen this URL?"*

The exact answer is a set:

```go
seen := map[string]bool{}
if seen[url] { return }
seen[url] = true
fetch(url)
```

For 1,000 URLs averaging 80 bytes, the keys take about 80 KB of memory. Membership is `O(1)`.

```mermaid
flowchart LR
    U["URL"] --> S{{"seen[url]?"}}
    S -- "true" --> Skip["skip"]
    S -- "false" --> F["fetch()"] --> Add["seen[url] = true"]
```

A hash set is exact. It has no false positives and no false negatives, and 80 KB is negligible. Reach for the trade-offs only when reality forces you to.

> The crawler works. Product now wants to crawl the wider public web, so `n` starts to climb.

---

## 2. Phase 2: 10 million URLs and the limits of a hash set

At 10 M URLs × 80 bytes, the keys alone take about 800 MB. Go's map adds roughly 40–60% for buckets, hash bytes, and tombstones, so the live set is about 1.2 GB. That still fits on one box, but three things now hurt:

| Pain point | 1 K URLs | 10 M URLs |
| --- | --- | --- |
| Memory for the set | 80 KB | ~1.2 GB |
| Cold-start replay (log → set) | milliseconds | ~10 seconds |
| GC pressure from ~10 M string headers | negligible | measurable |
| Fitting on multiple crawler workers | trivial | duplicate 1.2 GB per worker |

You could move the set into Redis and pay a network hop per lookup. Before you do, ask what the lookup is for and what a wrong answer costs.

- If we wrongly say "new" when we had already seen the URL (a *false negative*), we re-crawl a page. That is wasteful, but the crawler also deduplicates downstream, so the cost is survivable.
- If we wrongly say "seen it" when the URL is actually new (a *false positive*), we skip a page forever. That is data loss.

If one of those two directions of error is survivable, you can trade exactness for a large memory saving. A Bloom filter makes that trade.

> Next, "seen" becomes a probabilistic answer. That works only if the wrong answers land in the direction that wastes work, not the direction that loses data.

---

## 3. Phase 3: 1 billion URLs in a Bloom filter

Now the crawler covers the open web. `n ≈ 10⁹`, and the average URL is about 80 bytes. The exact set needs about 80 GB for the raw keys, and about 110 to 130 GB with map overhead. That does not fit on a box you would want to pay for. Sharding the set turns a 100-nanosecond map lookup into a network round trip on the most frequently executed path in the system.

A Bloom filter keeps the whole "have I seen it?" set in a fixed, small amount of memory. For a billion URLs at 1% error, that is about 1.2 GB instead of more than 100 GB. The price is that each answer is either "definitely not" or "probably yes." The error is one-sided, and you choose which side it falls on. That choice is the central design decision.

```mermaid
flowchart LR
    subgraph P1["Phase 1: hash set"]
      HS[("map[string]bool<br/>80 KB")]
    end
    subgraph P2["Phase 2: hash set groans"]
      HS2[("map[string]bool<br/>~1.2 GB, slow warmup")]
    end
    subgraph P3["Phase 3: Bloom filter"]
      BF[("bit array<br/>1.2 GB @ 1B keys, 1% FPP")]
    end
    HS --> HS2 --> BF
```

The rest of the note earns that number, and then Phase 4 distributes it.

---

## 4. Journey map (roadmap through the rest of the note)

| Topic | Question it closes | Phase where it earns its keep |
| --- | --- | --- |
| The invariant | What does a Bloom filter actually store, and what does it never store? | Phase 3 |
| Insert | What happens to the bit array when you add an element? | Phase 3 |
| Query & the false positive | Why is "probably yes" the best it can do, and why is "definitely not" exact? | Phase 3 |
| The one-sided error | Why are there *no false negatives*, ever? | Phase 3 |
| Sizing math | Given `n` items and a target error `p`, how big and how many hashes? | Phase 3 |
| Go implementation | A complete, idiomatic, serializable filter with double hashing. | Phase 3 |
| Tuning table | Bits-per-element and `k` for each error budget. | Phase 3 |
| Distributed: union | Why you can merge filters across shards with a bitwise OR. | Phase 4 |
| Variants | Counting, scalable, blocked, partitioned: when each earns its keep. | Phase 4 |
| Production | Where this actually runs: LSM trees, Cassandra, CDNs, Chrome. | Phase 4 |
| Failure modes | Saturation, mis-sizing, bad hashes: how it goes wrong in prod. | Phase 4 |
| Interview framing | The four-line close and the questions interviewers ask. | All phases |

---

## 5. The bit array and the invariant

The whole idea fits in one sentence: a Bloom filter is a bit array plus `k` hash functions, and it stores no elements, only the evidence that elements were inserted.

```text
A Bloom filter never stores keys. You cannot list its contents,
you cannot iterate it, you cannot get a key back out. It only
answers one question: "could this key be present?" — and only
the answer "no" is certain.
```

A `map` stores keys, so it can be exact, but it pays for every key. A Bloom filter discards each key once its bits are set. Memory then depends on the array size, which you fix up front, and not on key size or key count.

The structure is just two things:

- `m` bits, all initially `0`: the bit array.
- `k` independent hash functions, each mapping a key to a position in `[0, m)`.

```mermaid
flowchart LR
    K["key<br/>(e.g. URL)"] --> H1["h1(key)"] --> P1(("bit at h1 mod m"))
    K --> H2["h2(key)"] --> P2(("bit at h2 mod m"))
    K --> Hk["h_k(key)"] --> Pk(("bit at h_k mod m"))
    P1 & P2 & Pk --> BA["m-bit array"]
```

The structure maintains one invariant: if a key was inserted, all `k` of its bit positions are `1`. Insert, query, the false positive, and the sizing math all follow from that one line.

---

## 6. Insert: set `k` bits and discard the key

To add a key, hash it with all `k` functions, and set those `k` bits to `1`.

![Inserting a key hashes it k times and sets k bits in the array to 1](assets/bloom-filters/01-insert.svg)

Here is the same idea as a step-by-step trace on a tiny `m=16, k=3` filter for two URLs:

```text
initial:           0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0    (all zeros)

add "a.com":       0 1 0 0 0 0 1 0 0 0 0 0 0 1 0 0    (bits 1, 6, 13)

add "b.com":       0 1 0 0 0 0 1 0 0 0 0 1 0 1 1 0    (bits 6, 11, 14)
                                       ^ shared with a.com
```

The URL string `"https://a.com"` is not stored anywhere. We computed its three positions (1, 6, and 13, since `k=3`), set those bits to `1`, and discarded the string. Inserting `"https://b.com"` sets positions 6, 11, and 14. Position 6 is now shared by both keys. Bits get reused, and that sharing keeps the array small. It also causes false positives later.

Insert is `O(k)`: a fixed number of hash evaluations and bit writes, independent of how many keys the filter already holds. Insert never resizes the array and never rehashes existing keys. It follows no pointers, which is why it is fast on the hot path.

---

## 7. Query: definitely not, or probably yes

To test a key, hash it the same `k` ways and look at those `k` bits.

- If any of them is `0`, the key was definitely never inserted. If it had been, the invariant says all `k` bits would be `1`. This answer is exact.
- If all of them are `1`, the key is probably present. But those bits may each have been set by other keys, and this key may never have been inserted. That is a false positive.

![Querying a key that was never inserted, whose three bits were all set by other keys: a false positive](assets/bloom-filters/02-false-positive.svg)

Continuing the trace from section 6:

```text
state:             0 1 0 0 0 0 1 0 0 0 0 1 0 1 1 0    (a.com and b.com inserted)

query "c.com":     hashes → 3, 8, 11
                            bit 3 = 0  → SHORT-CIRCUIT → "definitely not"   ✅

query "z.com":     hashes → 6, 11, 13
                            bit 6 = 1  (set by a.com)
                            bit 11 = 1 (set by b.com)
                            bit 13 = 1 (set by a.com)
                            all 1s     → "probably yes"                     ⚠️ false positive
```

In the trace above, `"https://z.com"` was never added. Its three positions (6, 11, and 13) happen to have been switched on by `a.com` and `b.com`. The filter cannot tell which key set a bit, so it sees three `1`s and must answer "probably yes." Discarding the keys causes this error.

The defining property, which you can state in an interview:

```text
  bit is 0  somewhere  →  "definitely not present"   (cannot be wrong)
  all bits are 1        →  "probably present"         (might be a false positive)
```

Query is also `O(k)`. It short-circuits on the first `0`, so most "not present" lookups finish after one or two probes. That is why a Bloom filter works well as a negative cache in front of slow storage.

```mermaid
sequenceDiagram
    autonumber
    participant App as Crawler worker
    participant BF as Bloom filter
    participant DB as Backing store (slow)
    App->>BF: Test("https://foo.com")
    alt any bit is 0
      BF-->>App: false → "definitely not seen"
      Note over App,DB: fetch immediately<br/>(no expensive check)
    else all bits 1
      BF-->>App: true → "probably seen"
      App->>DB: verify against source of truth
      alt actually present
        DB-->>App: yes, skip
      else false positive
        DB-->>App: no, fetch (cost = 1 wasted lookup)
      end
    end
```

---

## 8. The one-sided error: no false negatives

This is the property that makes Bloom filters safe to deploy, and you should be able to prove it in one breath:

> Once a key is inserted, its `k` bits are `1` and **nothing ever sets a bit back to `0`** (a standard Bloom filter has no delete). So a query for an inserted key checks `k` bits that are all guaranteed `1`, and returns "probably yes." It can never return "no" for a key that's present.

The error is strictly one-sided: false positives are possible, and false negatives are not. The design task is to place the filter so that a false positive lands somewhere harmless:

| Use site | What a false positive costs | Consequence |
| --- | --- | --- |
| Crawler "seen?" (our example) | Skip a page that was actually new | ❌ Data loss. This is the wrong slot for a Bloom filter. Invert the question. |
| LSM-tree / RocksDB read path | One extra SSTable read | ✅ Wasted disk I/O, correct answer |
| CDN / cache negative-lookup | One extra origin fetch | ✅ Wasted RPC, correct answer |
| "One-hit-wonder" cache | Cache one extra cold object | ✅ Trivial |
| Safe Browsing (Chrome) | One extra server round-trip | ✅ Wasted RPC, correct answer |

A false-positive skip is data loss, so the crawler as described asks the question the wrong way round. Ask the filter instead whether a URL is definitely new. The exact answer "definitely not in the set" drives cheap inline dedup. The "probably seen" answer goes to a smaller authoritative store before the crawler skips the URL. Put the false positive on the side that pays extra work, never on the side that produces a wrong answer.

If a false positive causes a wrong result rather than wasted work, the filter is in the wrong place, or you need a different structure.

---

## 9. The sizing math: from `(n, p)` to `(m, k)`

A Bloom filter has two parameters: `m`, the number of bits, and `k`, the number of hash functions. Given the expected element count `n` and the tolerable false-positive rate `p`, both are determined, so nothing is left to guess.

After inserting `n` keys into `m` bits with `k` hashes, the probability that a given bit is still `0` is `(1 - 1/m)^{kn} ≈ e^{-kn/m}`. A false positive needs all `k` probed bits to be `1`, so:

```text
  p ≈ (1 - e^{-kn/m})^k
```

Minimising that expression over `k` gives both optimal parameters:

```text
  m = - n · ln p / (ln 2)²          ← bits needed
  k = (m / n) · ln 2                 ← optimal number of hashes
```

Two facts are worth memorising because they let you estimate quickly on a whiteboard:

1. Bits per element depends only on the target error, not on `n`: `m/n = -log₂(p) / ln 2 ≈ -1.44 · log₂ p`. About 9.6 bits per element gives you 1%, and each additional 4.8 bits per element divides the error by 10.
2. The optimal `k` is `0.693` times the bits per element. At the optimum, the array is about half ones and half zeros. A filter that is much more than about 50% full has an error rate that is rising fast.

Now compute the Phase 3 figure for a billion URLs at 1%:

```text
  m = -10^9 · ln(0.01) / (ln 2)²
    = -10^9 · (-4.605) / 0.480
    ≈ 9.6 × 10^9 bits
    ≈ 1.2 GB
  k = (m/n) · ln 2 = 9.6 · 0.693 ≈ 6.65   →  7
```

The 80 GB of raw keys became a 1.2 GB bit array that fits in RAM on one box, with about 7 hash probes per lookup. That is the headline number.

![False-positive rate falls exponentially as you spend more bits per element, with optimal k labeled](assets/bloom-filters/03-sizing.svg)

Why more hashes does not always help:

```mermaid
xychart-beta
    title "False-positive rate p vs k (fixed m/n = 10)"
    x-axis "k (hashes)" [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20]
    y-axis "p (log-ish, %)" 0 --> 30
    line [9.5, 3.3, 1.7, 1.2, 0.94, 0.85, 0.82, 0.83, 0.86, 0.92, 1.2, 1.9, 4.4]
```

The curve has a minimum. With too few hashes, you do not set enough bits to tell keys apart. With too many, you set so many bits that "all ones" happens by accident. The minimum sits at `k ≈ 0.693 · m/n`.

---

## 10. A complete Go implementation

The filter below uses only the standard library, and it is deterministic and serializable. Two decisions matter most: bit packing and double hashing.

First the type and constructor. We pack the bit array into `uint64` words, because a `[]bool` uses one byte per bit, eight times the memory, which defeats the point of the filter. We also derive `m` and `k` from `(n, p)`, so the caller specifies intent, not internals:

```go
package bloom

import (
	"fmt"
	"hash/fnv"
	"math"
)

// Filter is a classic Bloom filter: a bit array probed by k hash functions.
// It stores no keys. Test returns either "definitely not present" (false) or
// "probably present" (true). It has no false negatives and no Delete.
type Filter struct {
	bits []uint64 // bit array packed 64 bits per word
	m    uint64   // number of bits
	k    uint64   // number of hash functions
	n    uint64   // elements added so far (for live FPP tracking)
}

// New sizes a filter for n expected elements at target false-positive rate p,
// e.g. New(1_000_000, 0.01). Both m and k are derived, not guessed.
func New(n uint64, p float64) *Filter {
	m := optimalM(n, p)
	k := optimalK(m, n)
	return &Filter{bits: make([]uint64, (m+63)/64), m: m, k: k}
}

// optimalM = ceil(-n ln p / (ln2)^2): bits needed for n items at rate p.
func optimalM(n uint64, p float64) uint64 {
	if n == 0 {
		n = 1
	}
	m := math.Ceil(-float64(n) * math.Log(p) / (math.Ln2 * math.Ln2))
	return uint64(m)
}

// optimalK = round((m/n) ln2): hash count that minimizes the error.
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

The hashing is the one subtle part. We need `k` independent hash functions, but evaluating `k` real hashes per key is wasteful. The Kirsch–Mitzenmacher result says you can synthesise all `k` from two base hashes with no measurable loss in error rate:

```text
  g_i(x) = h1(x) + i · h2(x)   (mod m),   for i = 0 .. k-1
```

Why this is safe (the intuition): pairwise independence of `h1` and `h2` is enough to make the `k` synthesized positions look independent *for Bloom-filter purposes*. Kirsch and Mitzenmacher proved the error bound is asymptotically identical to `k` truly independent hashes. In exchange, we do one hash pass per key instead of `k`. On a hot read path, that is the difference between "one cache-friendly loop" and "seven memory stalls."

We get `h1` from one FNV-1a pass, then derive an independent-enough `h2` by running a strong avalanche finalizer (the murmur3/splitmix mixer) over `h1`:

```go
// baseHashes returns two independent 64-bit hashes from a single FNV pass,
// then synthesizes k indices via g_i = h1 + i*h2 (Kirsch–Mitzenmacher).
func baseHashes(data []byte) (uint64, uint64) {
	h := fnv.New64a()
	_, _ = h.Write(data)
	h1 := h.Sum64()

	// Derive a second, independent-enough hash with a splitmix64 finalizer.
	h2 := h1
	h2 ^= h2 >> 33
	h2 *= 0xff51afd7ed558ccd
	h2 ^= h2 >> 33
	h2 *= 0xc4ceb9fe1a85ec53
	h2 ^= h2 >> 33
	return h1, h2
}

// Add inserts a key: set its k bits to 1. O(k), independent of current size.
func (f *Filter) Add(data []byte) {
	h1, h2 := baseHashes(data)
	for i := uint64(0); i < f.k; i++ {
		idx := (h1 + i*h2) % f.m
		f.bits[idx>>6] |= 1 << (idx & 63)
	}
	f.n++
}

// Test reports whether the key is "probably present" (true) or
// "definitely not present" (false). Short-circuits on the first 0 bit.
func (f *Filter) Test(data []byte) bool {
	h1, h2 := baseHashes(data)
	for i := uint64(0); i < f.k; i++ {
		idx := (h1 + i*h2) % f.m
		if f.bits[idx>>6]&(1<<(idx&63)) == 0 {
			return false // a 0 bit ⇒ definitely never inserted
		}
	}
	return true // all bits 1 ⇒ probably present (maybe a false positive)
}
```

Two helpers make this usable in production: a live error estimate, and a merge for sharded deployments, which Phase 4 needs:

```go
// EstimatedFPP is the expected false-positive rate given how full the filter
// is right now: (1 - e^{-kn/m})^k. Alert when it crosses your SLO.
func (f *Filter) EstimatedFPP() float64 {
	exp := -float64(f.k) * float64(f.n) / float64(f.m)
	return math.Pow(1-math.Exp(exp), float64(f.k))
}

// Union folds other into f with a bitwise OR. Both MUST share m and k.
// The result is exactly the filter of the union of the two key sets — this is
// what lets each shard build its own filter and combine them with no rescan.
func (f *Filter) Union(other *Filter) error {
	if f.m != other.m || f.k != other.k {
		return fmt.Errorf("bloom: union needs identical m,k (got m=%d/%d k=%d/%d)",
			f.m, other.m, f.k, other.k)
	}
	for i := range f.bits {
		f.bits[i] |= other.bits[i]
	}
	f.n += other.n // upper bound; true union cardinality is unknowable here
	return nil
}
```

The example below measures the false-positive rate on 100,000 keys that were never added. The measured rate lands where the math predicted:

```go
func ExampleFilter() {
	f := New(10_000, 0.01) // 10k items, 1% target
	for i := 0; i < 10_000; i++ {
		f.Add([]byte(fmt.Sprintf("key-%d", i)))
	}
	// No false negatives — every inserted key tests present:
	allPresent := true
	for i := 0; i < 10_000; i++ {
		if !f.Test([]byte(fmt.Sprintf("key-%d", i))) {
			allPresent = false
		}
	}

	// Measure false positives on 100k keys that were never added:
	fp := 0
	for i := 0; i < 100_000; i++ {
		if f.Test([]byte(fmt.Sprintf("absent-%d", i))) {
			fp++
		}
	}
	fmt.Printf("no false negatives: %v\n", allPresent)
	fmt.Printf("measured FPP ~ %.3f (target 0.010)\n", float64(fp)/100_000)
	// Output is approximately:
	// no false negatives: true
	// measured FPP ~ 0.010 (target 0.010)
}
```

The implementation is about 70 lines, and each part maps to a section above. Bit packing implements the bit array from section 5. `New` implements the sizing from section 9. `baseHashes` is the double hashing from this section. `Add` and `Test` implement sections 6 and 7. `Union` is the merge from section 12.

---

## 11. The tuning table

Memorise this table. You provision bits per element (`m/n`), and `k` is the value that minimises error at that density.

| Target error `p` | Bits per element `m/n` | Optimal `k` | Memory for 1B items | Wasted lookups / sec at 1M QPS |
| --- | --- | --- | --- | --- |
| 10% | 4.8 | 3 | ~0.6 GB | 100,000 |
| 1% | 9.6 | 7 | ~1.2 GB | 10,000 |
| 0.1% | 14.4 | 10 | ~1.8 GB | 1,000 |
| 0.01% | 19.2 | 13 | ~2.4 GB | 100 |
| 0.001% | 24.0 | 17 | ~3.0 GB | 10 |

Read the table as a trade-off. Each 10× drop in error costs about 4.8 more bits per element, and three or four more hash probes per lookup. The probes matter because each one can touch another cache line. On read-heavy paths, that is a latency reason not to push `p` lower than the cost of one wasted lookup justifies. Choose `p` by that cost, and do not go sharper than it.

> A 1-billion-URL filter fits on one box at 1.2 GB. The crawler now must cover about 100 billion known URLs. At 9.6 bits per element, that filter is about 120 GB, which no single machine holds comfortably. The URLs are split across dozens of shard groups, and each group builds its own filter in parallel. How do we ask "has anyone in the fleet seen this URL?" without moving 1.2 GB per shard around?

---

## 12. Phase 4: 100 billion URLs and the bitwise OR

The most interview-relevant property after the one-sided error is this: two Bloom filters with the same `m` and `k` can be merged into the filter of the union of their key sets with a bitwise OR. This is the `Union` method above, and it is why Bloom filters fit well in distributed systems.

![Two per-shard filters OR'd together produce the filter of the combined key set](assets/bloom-filters/04-union.svg)

Each shard, node, and map task builds its own filter over the keys it saw, independently and without locks. To ask whether anyone has seen a key, either OR the filters together and test the result, or test each filter and report "present" if any one says so. The two give different false-positive rates, so measure the one you choose. Nothing is rescanned, coordinated, or shuffled.

```mermaid
flowchart TB
    subgraph Fleet["Crawler fleet (Phase 4)"]
      direction LR
      S1["Shard 1<br/>~5B URLs<br/>filter₁ (1.2 GB)"]
      S2["Shard 2<br/>~5B URLs<br/>filter₂ (1.2 GB)"]
      S3["Shard 3<br/>~5B URLs<br/>filter₃ (1.2 GB)"]
      SN["... Shard N"]
    end
    S1 --> G["Gossip / periodic OR"]
    S2 --> G
    S3 --> G
    SN --> G
    G --> U["Union filter<br/>(any-shard view)"]
    U --> Q["Test(url):<br/>'seen anywhere?'"]
```

Cassandra keeps a filter per SSTable. A distributed crawler can keep a filter per shard and periodically gossip the OR. The constraint to state before an interviewer asks is that the filters must agree on `m` and `k`. Fix those at the cluster level up front, because filters sized differently cannot be merged.

Intersection does not work the same way. ANDing two filters gives a superset of the intersection's filter, because a bit set by unrelated keys in both filters survives the AND. Union via OR is exact at the bit level, and intersection is not.

Cross-links:

- [See: Consistent Hashing](../05-scaling-data/02-partitioning-and-sharding.md): how you decide which shard a URL lands on before you build the filter.
- [See: LSM Trees](../04-storage/03-lsm-trees.md): where the per-SSTable Bloom filter shows up in Cassandra and RocksDB.

---

## 13. Variants and their costs

The classic filter has two limitations: it cannot delete, and it needs `n` up front. Each variant removes one limitation and adds a cost. In the running crawler, these needs look like this:

| Variant | Gain | Cost | Crawler scenario that forces it |
| --- | --- | --- | --- |
| **Counting Bloom filter** | Delete support (each bit → small counter, typically 4 bits) | ~4× memory + counter-overflow failure mode | Pages are re-added when refreshed; we need to expire from the "seen" set. |
| **Cuckoo filter** ([note](cuckoo-filter.md)) | Deletes + better cache locality than counting Bloom | Inserts can *fail* (kickout chains) | Same delete need, but memory-tight; better throughput. |
| **Scalable Bloom filter** | Unbounded growth (chain of filters with tightening error budgets) | Query cost grows slowly with the chain length | We can't estimate `n`: a viral event dumps 10× more URLs than expected. |
| **Blocked Bloom filter** | 1 cache miss / query instead of `k` | Slightly worse FPP for the same `m/n` | Hot read path (LSM point-lookup, ad-serving) where cache misses dominate latency. |
| **Partitioned Bloom filter** | Cleaner math; each hash gets its own `m/k` slice | Marginally worse constants | Rarely load-bearing; mostly a teaching structure. |

Naming the right variant for a constraint ("they need deletes → counting Bloom or, better, a Cuckoo filter"; "they don't know `n` → scalable") is a strong staff signal.

```mermaid
flowchart LR
    C["Classic Bloom<br/>no deletes, fixed n"]
    C -->|"add deletes"| CB["Counting Bloom<br/>4× space"]
    C -->|"better locality"| BB["Blocked Bloom<br/>1 cache miss"]
    C -->|"unknown n"| SB["Scalable Bloom<br/>chained filters"]
    CB -->|"tighter space,<br/>real deletes"| CF["Cuckoo Filter"]
    style C fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
```

---

## 14. Where this actually runs

Bloom filters run inside systems you use every day:

- **LSM-tree storage (RocksDB, LevelDB, Cassandra, HBase, ScyllaDB):** every SSTable carries a Bloom filter, so a read can skip files that definitely do not hold the key. A read that would fan out across many files becomes one or two real lookups. This is the canonical use. See the sibling [LSM Trees](../04-storage/03-lsm-trees.md) note.
- **CDNs and caches:** "one-hit-wonder" filters avoid caching objects requested only once, and negative caches avoid hammering the origin for keys known to be absent. See also [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md).
- **Google Chrome (historically) and Safe Browsing:** a local Bloom filter of malicious URLs answers "definitely safe" instantly, and escalates only the "probably bad" cases to a server.
- **Bitcoin (BIP-37), Medium ("have you read this post"), Akamai, big-data joins** (build a filter on the small side, probe the big side to skip non-joining rows before a shuffle).

Every use follows the same shape:

```mermaid
flowchart LR
    Q["Query"] --> B{"Bloom filter<br/>Test()"}
    B -- "definitely not" --> Skip["✅ skip expensive op<br/>(cheap, exact)"]
    B -- "probably yes" --> Exp["expensive op<br/>(rare false positive =<br/>wasted work only)"]
    style Skip fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    style Exp fill:#fff3e0,stroke:#f57c00,color:#e65100
```

A Bloom filter sits in front of an expensive operation. The cheap "definitely not" answer skips the expense, and a rare false positive only makes the expense run when it was not needed.

---

## 15. Failure modes in production

A staff-level answer also covers how the filter fails:

| Failure | Symptom | Root cause | Mitigation |
| --- | --- | --- | --- |
| **Saturation** | FPP silently drifts toward 100% ("always yes") | Inserted far more than the `n` you sized for | Track `EstimatedFPP()` against live `n`; alert before crossing SLO; rebuild or scale out. |
| **Can't shrink / delete** | Filter accumulates stale keys forever | No `Delete` in classic Bloom | Periodic rebuild (double-buffer, atomic swap) or move to counting/Cuckoo. |
| **Bad or correlated hashes** | Measured FPP >> predicted | Weak hash, or correlated inputs cluster bits | Use xxHash/Murmur in prod; run the §10 canary test on real workload. |
| **Mismatched parameters on merge** | Union silently corrupts or errors | Rolling deploy changed `m` or `k` | Pin `m`, `k` cluster-wide via config; refuse merges on mismatch (as the Go code does). |
| **Cold-start stampede** | Every query returns "definitely not" after restart → hammers backing store | Empty bit array on boot | Snapshot the bit array (it's just bytes); reload before taking traffic. |

Saturation needs more detail, because interviewers ask about it most often. Insert far more keys than the `n` you sized for, and the array fills with `1`s. The error rate climbs toward 100%, and "probably yes" becomes "always yes." Nothing raises an exception or reports an error, so accuracy degrades silently. This is why the live `EstimatedFPP()` in §10 matters: it is the alarm for this failure.

---

## 16. Interview framing

### The four-line close

Rehearse these four lines until you can say them without pausing:

1. *What it gives up:* exactness in one direction. False positives are possible, but false negatives are impossible. It cannot enumerate or delete.
2. *How to tune it:* `m = -n ln p/(ln2)²`, `k = (m/n)·ln2`; about 9.6 bits/element for 1%, plus 4.8 bits for each 10× error reduction.
3. *Where the error lands:* place it so a false positive costs **wasted work** (an extra lookup), never a **wrong answer**.
4. *How it fails:* saturation past `n` silently raises the error; no deletes without a counting variant; needs good hashes and warmup.

### Questions interviewers ask

- *"Why not just a hash set?"* Memory: a set stores keys (scales with key size × count); a Bloom filter stores a fixed bit array. For a billion 80-byte URLs, that is more than 100 GB versus about 1.2 GB. (§3)
- *"What if you need to delete?"* Counting Bloom (4× space, overflow risk) or a [Cuckoo filter](cuckoo-filter.md) (deletes at better space, but inserts can fail). (§13)
- *"How do you pick `k`?"* It is not a free choice. `k = (m/n) ln 2` minimises error. More hashes do not always help: past the optimum, the filter sets so many bits that the error rises again, and each probe is a cache line. (§9)
- *"Can you merge filters from different shards?"* Yes. Bitwise OR gives the union, if `m` and `k` match. AND does not give the intersection. (§12)
- *"What's the false-negative rate?"* Zero. Be able to prove it in one sentence (§8).

### The trap to avoid

Do not let a "probably yes" answer drive an irreversible or wrong action. The filter should gate work that you can verify. If "probably present" has to be trusted as fact, the filter is in the wrong place.

---

## 17. Recap of the four phases

```mermaid
flowchart LR
    subgraph P1["Phase 1: 1K URLs"]
      A1["hash set<br/>80 KB, exact"]
    end
    subgraph P2["Phase 2: 10M URLs"]
      A2["hash set<br/>~1.2 GB, slow warmup"]
    end
    subgraph P3["Phase 3: 1B URLs"]
      A3["Bloom filter<br/>1.2 GB, 1% FPP, k=7"]
    end
    subgraph P4["Phase 4: 100B URLs"]
      A4["sharded Bloom + OR<br/>1.2 GB/shard, mergeable"]
    end
    A1 --> A2 --> A3 --> A4
    style A1 fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    style A2 fill:#fff8e1,stroke:#f57c00,color:#e65100
    style A3 fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    style A4 fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
```

Each phase forced the next: memory pressure forced probabilistic membership, probabilistic membership forced the one-sided-error discipline, and scale forced OR-composable filters. An interviewer who asks about Bloom filters is usually checking whether you can follow this chain of decisions, more than whether you can recite a formula.

---

> Next: [Cuckoo Filter](cuckoo-filter.md). It gives membership with deletes and better cache locality, at the cost of inserts that can occasionally fail. It is the natural answer to the first follow-up that most Bloom filter questions get.

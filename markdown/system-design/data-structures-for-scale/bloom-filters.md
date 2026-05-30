# Bloom Filters: "Definitely Not, or Probably Yes"

> Part of [Data Structures for Scale](index.md). A staff-level walkthrough of the Bloom filter: the structure you reach for when a *set* no longer fits in memory and you're willing to be wrong in exactly one safe direction.

## 1. The problem that forces the trade

You're building a web crawler. Before fetching a URL you must answer one question billions of times a day:

> *"Have I already seen this URL?"*

The honest answer is a set: `seen := map[string]bool{}`, check membership, done. It works beautifully right up until the set is **every URL the crawler has ever touched** — tens of billions of strings averaging ~80 bytes. That's terabytes. It doesn't fit in RAM on any single box you'd want to pay for, and sharding it turns a 100-nanosecond map lookup into a network round-trip on the hottest path in the system.

Step back and ask what the lookup is actually *for*. A "yes, seen it" lets you skip the fetch. A "no, new" triggers a crawl. Now the key realization: **what does it cost to be wrong?**

- If we wrongly say "new" when we'd actually seen it (a *false negative*), we re-crawl a page. Wasteful, but the crawler also dedups downstream — survivable, but annoying.
- If we wrongly say "seen it" when it's actually new (a *false positive*), we skip a page forever. That's data loss.

A Bloom filter is the structure that lets you keep the entire "have I seen it?" set in a *fixed, tiny* amount of memory — about **1.2 GB for a billion URLs at 1% error** instead of terabytes — by accepting that the answer is either **"definitely not"** or **"probably yes."** The error is *one-sided*, and you get to choose which side. That choice is the whole interview.

---

## 2. Journey map

| Beat | Question it closes |
| --- | --- |
| The invariant | What does a Bloom filter actually store, and what does it never store? |
| Insert | What happens to the bit array when you add an element? |
| Query & the false positive | Why is "probably yes" the best it can do — and why is "definitely not" exact? |
| The one-sided error | Why are there *no false negatives*, ever? |
| Sizing math | Given `n` items and a target error `p`, how big and how many hashes? |
| Go implementation | A complete, idiomatic, serializable filter with double hashing. |
| Tuning table | Bits-per-element and `k` for each error budget. |
| Distributed: union | Why you can merge filters across shards with a bitwise OR. |
| Variants | Counting, scalable, blocked, partitioned — and when each earns its keep. |
| Production | Where this actually runs: LSM trees, Cassandra, CDNs, Chrome. |
| Failure modes | Saturation, mis-sizing, bad hashes — how it goes wrong in prod. |
| Interview framing | The four-line close and the questions you'll get. |

---

## 3. The invariant: bits, not elements

Here is the entire idea in one sentence: **a Bloom filter is a bit array plus `k` hash functions, and it stores no elements — only the evidence that elements were inserted.**

```text
A Bloom filter never stores keys. You cannot list its contents,
you cannot iterate it, you cannot get a key back out. It only
answers one question: "could this key be present?" — and only
the answer "no" is certain.
```

That's the trade made concrete. A `map` stores keys, so it can be exact, but it pays for every key. A Bloom filter throws the keys away the instant it has recorded *that they were here* in a few bits. Memory stops scaling with key size and stops scaling with key count beyond the fixed array you allocated up front.

The structure is just two things:

- `m` bits, all initially `0` — the bit array.
- `k` independent hash functions, each mapping a key to a position in `[0, m)`.

The invariant the structure maintains: *if a key was inserted, then all `k` of its bit positions are `1`.* Everything — insert, query, the false positive, the math — falls out of that one line.

---

## 4. Insert: set `k` bits and forget the key

To add a key, hash it with all `k` functions, and set those `k` bits to `1`.

![Inserting a key hashes it k times and sets k bits in the array to 1](assets/bloom-filters/01-insert.svg)

That's it. We don't store `"https://a.com"` anywhere. We computed its three (here `k=3`) positions — say 1, 6, 13 — flipped those bits on, and discarded the string. Insert `"https://b.com"` and it lights up positions 6, 11, 14. Notice position 6 is now shared by both keys; bits get reused, and that sharing is exactly what keeps the array small and exactly what will eventually cause a false positive.

Insert is `O(k)` — a fixed handful of hash evaluations and bit writes, *independent of how many keys are already in the filter.* There is no resizing, no rehashing on insert, no pointer chasing. This is why it's so fast on the hot path.

---

## 5. Query: "definitely not" is exact, "probably yes" is a guess

To test a key, hash it the same `k` ways and look at those `k` bits:

- If **any** of them is `0` → the key was **definitely never inserted**. (If it had been, the invariant says all `k` bits would be `1`.) This answer is *exact*.
- If **all** of them are `1` → the key is **probably present** — but maybe those bits were each set by *other* keys, and this one was never actually inserted. That's a **false positive**.

![Querying a key that was never inserted but whose three bits were all set by other keys — a false positive](assets/bloom-filters/02-false-positive.svg)

In the picture, `"https://z.com"` was never added. But its three positions (6, 11, 13) happen to have all been switched on by `a.com` and `b.com`. The filter has no way to know those bits came from other keys — it only sees three `1`s and must answer "probably yes." That's the price of throwing the keys away.

The defining property, the thing you say out loud in an interview:

```text
  bit is 0  somewhere  →  "definitely not present"   (cannot be wrong)
  all bits are 1        →  "probably present"         (might be a false positive)
```

Query is also `O(k)`, and it *short-circuits* on the first `0` — most "not present" lookups return after one or two probes, which is why Bloom filters are so cheap as a negative cache in front of slow storage.

---

## 6. Why there are no false negatives — ever

This is the property that makes Bloom filters *safe* to deploy, and it's worth being able to prove in one breath:

> Once a key is inserted, its `k` bits are `1` and **nothing ever sets a bit back to `0`** (a standard Bloom filter has no delete). So a query for an inserted key checks `k` bits that are all guaranteed `1`, and returns "probably yes." It can never return "no" for a key that's present.

The error is strictly **one-sided**: false positives are possible, false negatives are impossible. Engineering with a Bloom filter is the art of *placing it so the false positive lands somewhere harmless*:

- **LSM-tree / RocksDB read path:** a false positive means you read an SSTable that doesn't contain the key — a wasted disk read, then you fall through correctly. Never a wrong value.
- **CDN / cache:** a false positive means you treat a cold object as "maybe cached," do the lookup, miss, and fetch from origin. A tiny bit of wasted work, never a wrong response.
- **"One-hit-wonder" filters:** only cache an object the *second* time it's requested; a false positive caches one extra cold object. Harmless.

If you ever find a design where a Bloom false positive causes a *wrong* result rather than *wasted work*, that's the signal you've placed it wrong — or that you need a different structure.

---

## 7. The sizing math: from `(n, p)` to `(m, k)`

A Bloom filter has two dials: `m` (number of bits) and `k` (number of hash functions). Given the number of elements you expect, `n`, and the false-positive rate you can tolerate, `p`, both dials are *determined* — there's nothing to guess.

After inserting `n` keys into `m` bits with `k` hashes, the probability a given bit is still `0` is `(1 - 1/m)^{kn} ≈ e^{-kn/m}`. A false positive needs all `k` probed bits to be `1`, so:

```text
  p ≈ (1 - e^{-kn/m})^k
```

Minimize that over `k`, and the math hands you both optimal dials:

```text
  m = - n · ln p / (ln 2)²          ← bits needed
  k = (m / n) · ln 2                 ← optimal number of hashes
```

Two facts worth memorizing because they make you fast on a whiteboard:

1. **Bits per element depends *only* on the target error, not on `n`.** `m/n = -log₂(p) / ln 2 ≈ -1.44 · log₂ p`. Roughly **9.6 bits per element buys you 1%**, and every additional **~4.8 bits per element divides the error by 10**.
2. **Optimal `k` is just `0.693 × bits-per-element`**, and at the optimum the array is **half ones, half zeros** — a filter that's much more than ~50% full is over-saturated and its error is blowing up.

So a billion URLs at 1%: `m ≈ 9.6 × 10⁹` bits ≈ **1.2 GB**, `k = 7`. The terabytes became a gigabyte you can hold in RAM on one box. That's the headline number.

![False-positive rate falls exponentially as you spend more bits per element, with optimal k labeled](assets/bloom-filters/03-sizing.svg)

---

## 8. A complete Go implementation

Here is a filter you can type from memory: standard library only, deterministic, serializable, with the two design decisions that matter called out — **bit packing** and **double hashing**.

First the type and constructor. We pack the bit array into `uint64` words (a `[]bool` would waste 8× the memory — defeating the entire point), and we *derive* `m` and `k` from `(n, p)` so the caller specifies intent, not internals:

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

The hashing is the one subtle part. We need `k` *independent* hash functions, but evaluating `k` real hashes per key is wasteful. The **Kirsch–Mitzenmacher** result says you can synthesize all `k` from just two base hashes with no measurable loss in error rate:

```text
  g_i(x) = h1(x) + i · h2(x)   (mod m),   for i = 0 .. k-1
```

We get `h1` from one FNV-1a pass, then derive an independent-enough `h2` by running a strong avalanche finalizer (the murmur3/splitmix mixer) over `h1` — so the whole thing is still **one hash pass per key**:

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

Two operational helpers that turn this from a toy into something you'd run in production — a *live* error estimate, and a merge for sharded deployments:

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

A quick exercise of it — note the measured false-positive rate lands right where the math predicted:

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

The implementation is ~70 lines and every line maps to a beat above: bit packing (the trade), `New` from `(n,p)` (the math), `baseHashes` (double hashing), `Add`/`Test` (the invariant and the one-sided error), `Union` (distribution).

---

## 9. The tuning table

This is the table to have in your head. Bits-per-element (`m/n`) is what you actually provision; `k` is what minimizes error at that density.

| Target error `p` | Bits per element `m/n` | Optimal `k` | Memory for 1B items |
| --- | --- | --- | --- |
| 10% | 4.8 | 3 | ~0.6 GB |
| 1% | 9.6 | 7 | ~1.2 GB |
| 0.1% | 14.4 | 10 | ~1.8 GB |
| 0.01% | 19.2 | 13 | ~2.4 GB |
| 0.001% | 24.0 | 17 | ~3.0 GB |

Read it as a slider: **each 10× drop in error costs ~4.8 more bits per element** and **two or three more hash probes per lookup**. That second cost matters — more `k` means more cache lines touched per query, so on read-heavy paths there's a real latency reason not to over-provision accuracy you don't need.

---

## 10. Distributed: filters compose with OR

The single most interview-relevant property after the one-sided error: **two Bloom filters with the same `m` and `k` can be merged into the filter of the union of their key sets with a bitwise OR.** That's the `Union` method above, and it's why Bloom filters thrive in distributed systems.

![Two per-shard filters OR'd together produce the filter of the combined key set](assets/bloom-filters/04-union.svg)

Each shard, each node, each map task builds its own filter over the keys it saw, completely independently and lock-free. To ask "has *anyone* seen this key?", OR the filters together (or test against each — same answer). No re-scan, no coordination, no shuffling keys around. Cassandra ships per-SSTable filters; a distributed crawler keeps a filter per shard and periodically gossips the OR. The catch — the thing to say before they ask — is that **the filters must agree on `m` and `k`**, so you fix those at the cluster level up front; you can't merge filters that were sized differently.

(Intersection, by contrast, is *not* AND — ANDing two Bloom filters does **not** give the filter of the intersection, and reasoning about why is a sharp follow-up question. Union via OR is exact at the bit level; intersection is not.)

---

## 11. Variants — and when each earns its keep

The classic filter has two real limitations: **no deletes**, and **you must know `n` up front**. Each variant buys back one limitation at a cost.

- **Counting Bloom filter** — replace each bit with a small counter (typically 4 bits). `Add` increments the `k` counters, `Delete` decrements them, "present" means all `k` are non-zero. You get deletes, at **~4× the memory** and a new failure mode (counter overflow if a counter is incremented past its max). This is the bridge to the next note — the [Cuckoo filter](cuckoo-filter.md) gives you deletes at *better* space than a counting Bloom.
- **Scalable Bloom filter** — when you *don't* know `n`, chain a series of filters with geometrically tightening error budgets, adding a new one when the current fills. Membership tests all of them. Buys unbounded growth at the cost of a slowly rising query cost.
- **Blocked Bloom filter** — confine all `k` bits of a key to a single cache-line-sized block. You trade a slightly worse error rate for **one cache miss per query instead of `k`** — a big deal on hot read paths, and what high-performance implementations (e.g. in databases) actually use.
- **Partitioned Bloom filter** — give each of the `k` hashes its own `m/k` slice of the array so they can't collide with each other. Slightly cleaner math; marginally worse constant factors.

Naming the right variant for a constraint ("they need deletes → counting Bloom or, better, a Cuckoo filter"; "they don't know `n` → scalable") is a strong staff signal.

---

## 12. Where this actually runs

Bloom filters are not academic; they're load-bearing in systems you use every day:

- **LSM-tree storage (RocksDB, LevelDB, Cassandra, HBase, ScyllaDB):** every SSTable carries a Bloom filter so a read can skip files that *definitely* don't hold the key, turning a multi-file fan-out into one or two real lookups. This is the canonical use — see the sibling [LSM Trees](../lsm-trees.md) note.
- **CDNs and caches:** "one-hit-wonder" filters avoid caching objects requested only once; negative caches avoid hammering origin for keys known to be absent.
- **Google Chrome (historically) & Safe Browsing:** a local Bloom filter of malicious URLs answers "definitely safe" instantly and only escalates the "probably bad" cases to a server.
- **Bitcoin (BIP-37), Medium ("have you read this post"), Akamai, big-data joins** (build a filter on the small side, probe the big side to skip non-joining rows before a shuffle).

The pattern is identical every time: **a Bloom filter in front of an expensive operation, where the cheap "definitely not" answer skips the expense and the rare false positive only causes the expense to run needlessly.**

---

## 13. Failure modes in production

Staff-level means you talk about how it breaks, not just how it works:

- **Saturation.** Insert far more than the `n` you sized for and the array fills with `1`s; the error rate climbs toward 100% and "probably yes" becomes "always yes." There's no exception, no error — just silently degrading accuracy. **Mitigation:** track `EstimatedFPP()` against live `n` and alert before it crosses your SLO; rebuild or scale out.
- **You can't shrink or delete.** Removing one key is impossible without rebuilding (or paying for a counting filter). A long-lived filter over a *changing* set needs periodic rebuilds, often double-buffered (build the new one in the background, swap atomically).
- **Bad or correlated hashes.** The math assumes uniform, independent hashing. A weak hash, or accidentally feeding correlated inputs, clusters bits and wrecks the real error rate. Use a good hash (xxHash/Murmur in prod; FNV is fine for teaching) and verify the *measured* FPP matches the predicted one — that example test in §8 is also a production canary.
- **Mismatched parameters on merge.** Union/intersect only work across filters with identical `m` and `k`. Pin them cluster-wide; a rolling deploy that changes the size silently breaks merges.
- **Persistence and warmup.** A filter is rebuilt empty on restart; until it's repopulated it answers "definitely not" for everything, which can stampede the backing store. Snapshot the bit array (it's just bytes) and reload it, or warm it before taking traffic.

---

## 14. Interview framing

**The four-line close** — rehearse this until it's automatic:

1. *What it gives up:* exactness in one direction — false positives are possible, but **never false negatives**. It can't enumerate or delete.
2. *How to tune it:* `m = -n ln p/(ln2)²`, `k = (m/n)·ln2`; ~9.6 bits/element per 1%, +4.8 bits per 10× error reduction.
3. *Where the error lands:* place it so a false positive costs **wasted work** (an extra lookup), never a **wrong answer**.
4. *How it fails:* saturation past `n` silently raises the error; no deletes without a counting variant; needs good hashes and warmup.

**Questions you'll get:**

- *"Why not just a hash set?"* — Memory: a set stores keys (scales with key size × count); a Bloom filter stores a fixed bit array. For a billion 80-byte URLs that's terabytes vs. ~1.2 GB.
- *"What if you need to delete?"* — Counting Bloom (4× space, overflow risk) or a [Cuckoo filter](cuckoo-filter.md) (deletes at better space, but inserts can fail).
- *"How do you pick `k`?"* — It's not free choice; `k = (m/n) ln 2` minimizes error. More hashes isn't always better — past the optimum you set too many bits and the rate climbs again (and each probe is a cache line).
- *"Can you merge filters from different shards?"* — Yes, bitwise OR gives the union, *if* `m` and `k` match. (And no, AND is not intersection.)
- *"What's the false-negative rate?"* — Zero. Be able to prove it in one sentence (§6).

**The trap to avoid:** never let a Bloom filter's "probably yes" drive an *irreversible* or *wrong* action. It gates expensive-but-verifiable work. If "probably present" must be trusted as fact, you've designed it into the wrong slot.

---

> **Next:** [Cuckoo Filter](cuckoo-filter.md) — membership *with deletes* and better cache locality, at the cost of inserts that can occasionally fail. It's the natural answer to the first follow-up every Bloom-filter question gets.

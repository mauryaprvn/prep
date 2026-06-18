# Inverted Index Staff Interview Prep

Audience: staff-level system design interviews
Curriculum node: F12, Inverted index and trie
Goal: understand inverted indexes as production search infrastructure — posting-list physical layout, the term dictionary, compression, the indexing lifecycle, ranking math, dynamic-pruning query execution, phrase/filter mechanics, vector & hybrid retrieval, distributed scoring, freshness, and recovery — not just "a hashmap from word to doc IDs."

The staff bar for this node (from `../rubric.md`): make the **invariant**, **source of truth**, **derived data**, **bottleneck**, and **failure behavior** explicit. The data structure alone is a senior answer. The data structure *plus the contracts and numbers that keep it honest under writes, failures, growth, and ranking* is the staff answer.

## Journey Map

```text
read shape (what the index is, how it is stored)
  1. Search Is A Derived View         - source of truth vs derived data
  2. The Posting List                 - the unit of retrieval
  3. The Term Dictionary              - how you find a list among 10^8 terms
  4. Posting Layout: Compression+Skips- why postings are tiny and skippable

write shape (how the index is built and kept fresh)
  5. From Document To Tokens          - the analysis pipeline
  6. Segments And Merges              - immutability + compaction (≈ LSM)
  7. The Indexing Lifecycle           - buffer -> refresh -> commit -> merge

query shape (how a query becomes ranked results)
  8. Scoring: TF-IDF -> BM25          - the relevance math
  9. Query Execution                  - skip intersection + WAND/Block-Max WAND
 10. Phrase And Proximity Queries     - positions, slop, shingles
 11. Filters, Facets, And Caching     - membership vs scoring, doc-values
 12. Vector And Hybrid Retrieval      - the lexical half of modern search

contracts (what keeps it correct at scale)
 13. The Freshness Contract           - per-operation lag budgets
 14. Shards, Replicas, Global Scoring - scatter-gather + the global-IDF trap
 15. Deletes, Rebuilds, Backfills     - recovery depends on Beat 1

adjacent structure
 16. Trie And Autocomplete            - the same FST, a different access pattern
 17. Interview Answer Skeleton        - the talk track + exit-criteria self-check
```

Each beat assumes only what came before it. Beats 3, 4, 7, 8, the dynamic-pruning half of 9, beats 10–12, and the global-scoring half of 14 are the parts that move an answer from "I read a blog about search" to "I have operated search."

---

## Beat 1: Search Is A Derived View

In a search system, the source of truth is usually not the search index. The source of truth is the document store: product records, posts, logs, tickets, messages, pages, or whatever objects the product actually owns.

The inverted index is a derived view built for one access pattern:

```text
Given a term, quickly find the documents that contain it.
```

That is the inversion.

```text
forward view:
doc-17 -> ["redis", "cluster", "slot", "failover"]
doc-42 -> ["redis", "cache", "eviction"]

inverted view:
redis    -> [doc-17, doc-42]
cluster  -> [doc-17]
slot     -> [doc-17]
failover -> [doc-17]
cache    -> [doc-42]
eviction -> [doc-42]
```

![Forward index versus inverted index](assets/inverted-index-staff-interview-prep/forward-vs-inverted-index.svg)

The normal product model starts from a document and asks, "what fields and words does this object have?" The search model starts from a word and asks, "which documents should I consider?" That reversal is why scanning every document becomes unnecessary at query time.

This distinction sounds simple, but it changes the whole system design answer. If the index is derived, then it can be stale. It can be rebuilt. It can lag behind writes. It can have missing entries while a backfill runs. It needs a path for deletes. It needs a way to recover if the indexing pipeline falls behind. It is optimized for retrieval, not ownership.

Put a number on "derived." A full-text positional index typically lands at roughly **20–50% of the size of the raw text it indexes** (docs-only indexes are smaller; phrase-enabled positional indexes are larger — positions are often the single biggest component). So for a 100 GB text corpus you are carrying tens of GB of index that you could, in principle, **throw away and rebuild from the document store**. That single fact — rebuildable derived data — is what makes analyzer changes, schema changes, and corruption recovery survivable. We will spend Beat 15 cashing in this property.

The unspoken truth: many interview answers fail because they describe the inverted index as if it were the database. A staff-level answer says, "Documents are the source of truth. The index is a query-optimized projection that costs ~20–50% of corpus size and can be rebuilt. Now let's design the write path, freshness contract, query path, and rebuild story around that fact."

That one sentence prevents a lot of vague search-system designs.

---

## Beat 2: The Posting List

The smallest useful inverted index has two layers:

```text
term dictionary: term -> pointer to posting list
posting list:    sorted documents that contain that term
```

For the documents from the first beat, the index could look like this:

```text
redis    -> [17, 42]
cluster  -> [17]
slot     -> [17]
failover -> [17]
cache    -> [42]
eviction -> [42]
```

Each number is a document ID. The list for `redis` says, "only documents 17 and 42 are candidates for queries involving redis." That word *candidates* is important. The posting list narrows the search space; it does not by itself prove the final ranking, permissions, freshness, or business correctness.

Posting lists are kept **sorted by document ID**, and that one decision buys three different things at once. Most explanations only mention the first:

| Sorted order enables | How | Covered in |
| --- | --- | --- |
| cheap multi-term intersection | linear merge / skip-walk of two sorted lists | Beat 9 |
| heavy compression | adjacent IDs differ by small *gaps* you can delta-encode | Beat 4 |
| fast skipping during ranking | `next-GEQ(d)` "advance to first doc ≥ d" is a binary-search-like jump | Beats 4, 9 |

So when an interviewer asks "why are posting lists sorted?", the senior answer is "to intersect them." The staff answer is "to intersect them, **to compress them via gap encoding, and to support `next-GEQ` skipping for top-k pruning** — those three are why a real posting list is not a `HashSet<Integer>`."

Real posting lists also store more than document IDs:

| Payload | Why it exists | Cost |
| --- | --- | --- |
| `docID` | candidate document identity | compresses to ~1–2 bytes/posting (Beat 4) |
| term frequency | ranking signal: how often the term appears | <1 byte/posting after compression |
| positions | phrase queries like `"redis failover"` | often the **largest** component; can rival or exceed the docID stream (Beat 10) |
| field marker | boost title matches above body matches | small |
| offsets | highlight matching text snippets | optional; stored separately |

That payload is where the index stops being a toy map. A search engine is not merely answering "does this document contain this word?" It is preparing enough evidence for phrase matching, scoring, filtering, highlighting, and pagination without rereading the full document for every query.

In Lucene — the engine inside Elasticsearch, OpenSearch, and Solr — these streams are physically separated into different files precisely because they are read at different times: `.doc` (doc IDs + frequencies), `.pos` (positions), `.pay` (payloads/offsets), and the term dictionary in `.tim`/`.tip`. A `term=redis AND term=failover` filter never has to touch `.pos` unless it is a *phrase* query (Beat 10). Separating the streams keeps the common path off the expensive bytes.

The staff-level phrasing:

```text
The inverted index gives me candidate generation. Ranking and filtering consume the
posting payload, but the first win is reducing the query from a document scan to a
small number of sorted-list operations over compressed, skippable posting lists.
```

Two questions follow from here, and the next two beats answer them: (3) how do you find the right posting list when there are 10^7–10^8 distinct terms, and (4) how is the list itself stored so that it is both tiny and fast to skip?

---

## Beat 3: The Term Dictionary

Beat 2 wrote "term dictionary: term -> pointer to posting list" as if it were one hashmap lookup. At interview scale that line hides the harder problem: a large corpus has **tens of millions to hundreds of millions of distinct terms** (every typo, ID, SKU, hex string, and join of `word+punctuation` is a term). The dictionary itself is a data-structure problem.

A naive `HashMap<String, long>` fails on two axes:

- **RAM.** Storing 10^8 terms as Java/most-language strings plus pointers is many GB of heap, per shard, just for keys. You cannot keep that resident, and going to disk per term lookup is slow.
- **No prefix / range access.** A hashmap cannot answer "all terms starting with `red`" (autocomplete, wildcard, range) — it has thrown away order.

Production engines instead keep the dictionary **sorted** and split it into two pieces:

```text
term index   (in RAM): a compact map from term -> region of the term dictionary
term dict   (on disk): sorted terms, each with offsets into .doc/.pos/.pay
```

Lucene builds the in-RAM term index as a **Finite State Transducer (FST)** — a minimized automaton that maps a term (a byte sequence) to an output (the term's ordinal / offset). The FST shares common prefixes *and* suffixes, so a vocabulary with enormous redundancy (`run`, `runs`, `running`, `runner`...) collapses to a fraction of its naive size. McCandless reports FSTs cutting the term-index RAM to a small fraction of a `SortedMap`, which is what lets a single machine address billions of terms across its segments. (See [McCandless, "Using Finite State Transducers in Lucene"](https://blog.mikemccandless.com/2010/12/using-finite-state-transducers-in.html) and [Gallant, "Index 1,600,000,000 Keys with Automata and Rust"](https://burntsushi.net/transducers/).)

```text
lookup("failover"):
  1. walk the FST in RAM, byte by byte: f -> a -> i -> l -> o -> v -> e -> r
     output accumulates -> ordinal / on-disk block address
  2. seek that block in the on-disk term dictionary (.tim)
  3. read the posting-list offsets (into .doc/.pos/.pay)
  4. open the posting list
```

Two payoffs to call out, because they each reappear later:

- The FST is **ordered**, so prefix walks are free. The exact structure that powers term lookup also powers **autocomplete** (Beat 16) and wildcard/range terms. In production, the autocomplete trie and the term index are frequently *the same FST*, not two separate structures — a point most candidates miss.
- Term lookup is **in-RAM and roughly O(term length)**, so the per-term cost of a query is microseconds, not a disk seek. The disk I/O is for the *posting list*, not for *finding* it.

The unspoken truth: "term dictionary" is not a hashmap. If a candidate cannot say how you find a posting list among 10^8 terms without burning RAM or a disk seek per term, they have not thought about the read path at scale. The answer is "a sorted dictionary with a compact (usually FST) in-memory index."

Staff-level phrasing:

```text
I would store the term dictionary sorted, with a compact in-RAM term index — an FST
in Lucene — mapping term -> on-disk offset. That keeps term lookup in memory and
O(term length), reserves disk I/O for posting lists, and gives prefix/range access
for free, which the autocomplete path can reuse.
```

---

## Beat 4: Posting Layout — Compression And Skips

This is the beat that separates a toy index from a production one, and it is the beat most interview answers skip entirely.

A posting list for a common term can hold **tens of millions of doc IDs**. Stored as raw 32-bit integers, the term `error` in a log index might be 40 MB on its own. Multiply across a vocabulary and the index would dwarf the corpus. Two techniques fix this, and they are *interleaved in the same physical layout*: **gap compression** (make the list small) and **skip lists** (make the list fast to jump through). Both depend on the list being sorted (Beat 2).

### Gap (delta) encoding — the foundation

Because doc IDs are sorted and ascending, store the **differences**, not the values:

```text
docIDs: [1, 9, 420, 421, 900]
gaps:   [1, 8, 411,   1, 479]   (each is docID[i] - docID[i-1])
```

Gaps are small, and small integers are cheap to encode. Everything below is a way to pack small integers tightly. The denser a term (the more docs it appears in), the smaller its average gap, and the better it compresses — which is exactly the opposite of the naive intuition that common terms are expensive to store.

### The codec ladder

| Codec | Idea | Cost / when |
| --- | --- | --- |
| Variable-byte (varint) | 7 payload bits + 1 continuation bit per byte; gap < 128 -> 1 byte | simple, byte-aligned, decent ratio; classic default |
| Frame-of-Reference (FOR) | per block of 128 postings, bit-pack all gaps at the block's max bit-width | great when gaps are uniform; SIMD-friendly |
| PForDelta | choose a bit-width that covers ~90% of a block; store the rare large values as *exceptions* | best of FOR without one outlier blowing up the block |
| Elias-Fano | succinct encoding of a monotone sequence in ~`2 + log2(u/n)` bits/element; supports `next-GEQ` natively | strong ratio + fast skip; partitioned EF adapts to clustering |
| Roaring bitmaps | split the universe into 64K chunks; per chunk pick array / bitmap / run container | wins for dense sets and **cached filters**; fast AND/OR (Beat 11) |
| SIMD-BP128 | vectorized bit-packing decoded with SIMD | fastest decode — *billions of integers/second* |

The reason there are many codecs is a single tradeoff:

```text
compression ratio   <------------------------>   decode speed
(Elias-Fano, PEF,                                (FOR / PForDelta /
 binary interpolative)                            SIMD-BP128, varint)
```

Ranked retrieval needs **fast `next-GEQ` skipping** far more than it needs the absolute best ratio, which is why Lucene's default postings codec is block-based (128-doc blocks, FOR/PForDelta-style packing) rather than pure Elias-Fano. Surveys put the practical leaders as Partitioned Elias-Fano and SIMD-BP128, each winning under different distributions (see [Pibiri & Venturini, "Techniques for Inverted Index Compression"](https://arxiv.org/pdf/1908.10598) and the [SIGMOD'17 bitmap-vs-list study](https://www.cs.purdue.edu/homes/csjgwang/pubs/SIGMOD17-Bitmap.pdf)).

Put a number on it: a docID that costs **4 bytes raw** typically lands near **1–2 bytes/posting** after gap + block compression (frequencies, being mostly 1, cost well under a byte). That is the difference between an index that fits in the page cache and one that does not — which is the whole ball game, because the dominant cost of a query is **decoding posting bytes**, and decoding from RAM/page-cache is ~100 ns while a cold SSD block is ~100 µs (~1000×; see `database-storage-engines.md`).

### Skip lists — jumping without decoding everything

Compression makes the list small; skip data makes it *navigable*. Without skips, "advance term `redis` to the first doc ≥ 10,000,000" means decoding every gap from the start. Posting lists therefore store a **multi-level skip list**: every block records its last docID (and the byte offset to the next block), and higher levels skip over many blocks at once.

```text
posting list for "redis" (blocks of 128 docs):

L1 skip:  [maxDoc=128 @off]----------->[maxDoc=4096 @off]----------->[maxDoc=...]
L0 skip:  [128]->[256]->[384]-> ... (one entry per block)
data:     <128 packed gaps><128 packed gaps>...

next-GEQ(10_000_000):
  use skip levels to jump to the block whose range covers 10_000_000,
  decode only that one 128-doc block.
```

![Posting list layout: sorted doc IDs become gaps, bit-packed into blocks, with a skip list for next-GEQ jumps](assets/inverted-index-staff-interview-prep/compression-layout.svg)

The classic textbook version (Manning et al.) uses `~sqrt(P)` evenly spaced skip pointers for a list of length `P`, and notes skips help conjunctive (`AND`) queries, not `OR`. Lucene generalizes this to the per-block, multi-level scheme above, and Block-Max WAND (Beat 9) piggybacks a per-block **max score** onto the same skip structure so the ranker can skip blocks that cannot beat the current top-k.

The unspoken truth: when someone describes a posting list as "a list of doc IDs," ask what it costs and how you skip it. If the answer has no gap encoding and no skip structure, they are describing a structure that is both 4–8× too large and linear to traverse — i.e., not shippable.

Staff-level phrasing:

```text
Postings are gap-encoded and block-packed — roughly 1-2 bytes per docID — so the
index fits in page cache, and the dominant query cost is decoding posting blocks,
not disk seeks. Each list carries a multi-level skip index for next-GEQ jumps, and
the same blocks store per-block max scores so the ranker can skip non-competitive
regions.
```

---

## Beat 5: From Document To Tokens

An inverted index is built by turning documents into postings. The write-side pipeline is a small compiler:

```text
document -> fields -> tokens -> normalized terms -> postings
```

![Indexing pipeline from document to searchable segment](assets/inverted-index-staff-interview-prep/indexing-pipeline.svg)

Take a product document:

```text
docID: 42
title: "Redis Cache Eviction"
body:  "Redis stores hot data, but eviction removes old keys."
```

The indexer first chooses which fields are searchable. `title`, `body`, `tags`, `author`, and `tenantID` are not the same kind of text. A title match may be more important than a body match. A tenant filter may be mandatory for security. A tag may be exact-match only.

Then the analyzer turns text into terms:

```text
title tokens:
"Redis Cache Eviction"
-> ["redis", "cache", "eviction"]

body tokens:
"Redis stores hot data, but eviction removes old keys."
-> ["redis", "stores", "hot", "data", "eviction", "removes", "old", "keys"]
```

Normalization decides which user queries can find the document:

| Step | Example | Design consequence |
| --- | --- | --- |
| lowercase | `Redis` -> `redis` | case-insensitive search |
| punctuation handling | `user-id` -> `user`, `id` or `user-id` | affects code, logs, SKUs, and IDs |
| stop-word removal | remove `the`, `a`, `but` | smaller index, possible meaning loss |
| stemming | `running` -> `run` | broader recall, weaker precision |
| synonym expansion | `car` -> `automobile` | better recall, larger postings |
| field tagging | `title:redis`, `body:redis` | ranking and filtering can treat fields differently |

After analysis, the indexer emits postings:

```text
redis    -> (docID=42, field=title, position=0)
cache    -> (docID=42, field=title, position=1)
eviction -> (docID=42, field=title, position=2)

redis    -> (docID=42, field=body, position=0)
stores   -> (docID=42, field=body, position=1)
hot      -> (docID=42, field=body, position=2)
data     -> (docID=42, field=body, position=3)
eviction -> (docID=42, field=body, position=4)
```

Those emitted records are later grouped by term to form posting lists. The term dictionary (Beat 3) points to each list; the list is compressed and skip-indexed (Beat 4).

The unspoken truth: tokenization is not a neutral preprocessing step. It encodes product semantics. If you tokenize `C++` into `c`, or split `us-east-1` into `us`, `east`, and `1`, your search system may look correct in architecture diagrams and still fail users in the exact domain they care about. Note one asymmetry that bites later: **stemming and synonyms boost recall but cost precision and enlarge postings, and changing them invalidates every posting already written** — which is why analyzer changes force a full reindex (Beat 15).

Staff-level phrasing:

```text
The analyzer is part of the product contract. I would define analyzers per field,
because titles, free text, identifiers, tags, and tenant filters need different
normalization rules, and I would version the analyzer because changing it means
reindexing.
```

Once documents become postings, the system question changes again: how do these postings move from write traffic into queryable index segments without making writes slow or search stale forever?

---

## Beat 6: Segments And Merges

A production search engine usually does not update one giant posting list for every document write. That would make common terms painful — imagine synchronously inserting into the middle of the compressed, skip-indexed posting list for `the` or `error` while queries read the same bytes.

Instead, the index is organized as immutable segments:

```text
incoming documents
   -> analyze into postings
   -> buffer postings in memory
   -> flush a small searchable segment
   -> query across many segments
   -> merge segments in the background
```

A segment is a self-contained mini-index: its own term dictionary, posting lists, stored metadata, and *local* document IDs. Once written, it is never changed in place.

```text
segment A:
redis -> [1, 7, 9]
cache -> [7]

segment B:
redis -> [2, 4]
slot  -> [4]

query "redis":
read segment A -> [1, 7, 9]
read segment B -> [2, 4]
merge results  -> candidates from both segments
```

If this sounds familiar, it should: **a segment is to a search index what an SSTable is to an LSM tree, and segment merging is compaction.** The entire read/write/space-amplification analysis from `database-storage-engines.md` (LSM section) transfers directly — immutable sorted files, background compaction, the same tiered-vs-leveled merge-policy choice, the same write-amplification cost. If you have internalized LSM compaction, you already understand segment merges; say so in the interview to compress the explanation.

Immutability buys several things at once. Readers search a stable snapshot. Posting lists can be sorted, compressed, and memory-mapped. Writers avoid locking hot posting lists. Recovery is easier because new segments publish atomically: a segment is either visible to queries or it is not.

The cost is segment sprawl. If every small batch becomes a segment, queries fan out across too many mini-indexes — more file handles, more memory, more cache misses, more per-query coordination. Background merges compact many small segments into fewer large ones.

```text
small segments:  S1 + S2 + S3 + S4
background merge: S_big
```

### The merge policy is a dial, not an afterthought

Merging re-reads and re-writes the data it compacts, so it is a standing **write-amplification tax** — the same tax LSMs pay. The merge policy decides how aggressively to pay it, and it is the same fork as LSM compaction:

| Policy | Optimizes | Cost | Used by |
| --- | --- | --- | --- |
| **tiered** (merge similarly-sized segments, bounded count per tier) | low write amplification | higher read amplification (more segments to search) | Lucene `TieredMergePolicy` (default), Cassandra STCS |
| **leveled** (non-overlapping levels, merge into the next level) | low read amplification | higher write amplification | RocksDB, Cassandra LCS |

Lucene's `TieredMergePolicy` can merge **non-adjacent** segments: it computes a budget of allowed segments, and if over budget, sorts by size and picks the least-cost merge. Measured write amplification for tiered designs runs from single digits into the low teens (one study put Lucene's tiered policy at ~13.6× vs ~14.5× for the older size-based policy) — lower than leveled, which trades write amplification for fewer segments to read. Too lazy a policy -> query fanout balloons; too eager -> CPU and I/O burn on rewrites and steal latency from queries. Two operational levers matter:

- **force-merge / optimize:** collapse a *read-only* (e.g., time-rolled, cold) index down to one or a few large segments to minimize query fanout. Powerful but dangerous on a live index — it creates segments so large they will never naturally merge again, so deleted docs inside them are never reclaimed.
- **merge throttling:** rate-limit merge I/O so background compaction does not starve foreground query latency.

(See McCandless, ["Visualizing Lucene's segment merges"](https://blog.mikemccandless.com/2011/02/visualizing-lucenes-segment-merges.html), for an intuition of how segments grow and collapse over time.)

### Deletes ride the same immutability

An update is "delete old version, add new version." The old document remains physically present inside its immutable segment, but a delete marker / **live-docs bitmap** (often a Roaring bitmap, Beat 4) hides it from results. A later merge drops the dead version for real.

```text
add is fast:     write a new segment
delete is lazy:  mark old docs invisible
cleanup is slow: merge later
```

The unspoken truth: when someone says "we update the inverted index," ask what they mutate. If the answer implies rewriting large posting lists synchronously on every write, the design is hand-wavy. A stronger answer separates near-real-time segment publication (Beat 7) from slower compaction — and names the merge policy as the dial between query fanout and write amplification.

One boundary matters and is a frequent mid-level mistake: **a segment is not a shard.** A shard is a partition of the index assigned to a machine or replica set (Beat 14). Each shard contains many segments internally. The segment is the *local storage and compaction* boundary; the shard is the *distributed ownership* boundary.

---

## Beat 7: The Indexing Lifecycle — Buffer, Refresh, Commit, Merge

Beat 6 showed segments as static immutable files. This beat shows them being *born*, becoming *searchable*, becoming *durable*, and being *merged* — three distinct events that careless answers conflate into one word, "indexed." Getting them straight is what lets you say "near real time" and mean something.

```text
index request
  -> analyze, add postings to an in-memory buffer
  -> append the operation to the translog (write-ahead log)   << DURABLE if fsynced
  -> [REFRESH ~1s]  flush buffer to a new segment in the OS page cache  << SEARCHABLE
  -> [FLUSH/COMMIT] fsync segments, start a new translog generation     << ON DISK
  -> [MERGE] background compaction folds small segments together (Beat 6)
```

![Indexing lifecycle: a write is durable in the translog before a refresh makes it searchable; commit fsyncs later](assets/inverted-index-staff-interview-prep/indexing-lifecycle.svg)

Three independent moments, three different costs (Elasticsearch terms; the shape generalizes to any Lucene-based engine):

| Event | What it does | Cost | Default cadence |
| --- | --- | --- | --- |
| **refresh** | opens a new in-memory segment so new docs become *searchable* — does **not** fsync | cheap-ish (reopen a reader) | every 1s (`index.refresh_interval`) |
| **flush / commit** | Lucene commit: fsync segments to disk *durably*, truncate the translog | expensive (fsync) | size/time triggered |
| **merge** | compact segments (Beat 6) | I/O + CPU, throttled | background |

The two insights that matter:

- **Searchable ≠ durable.** A refresh makes a document findable by publishing a segment into the page cache, but that segment is not yet fsynced. Durability is provided separately by the **translog**: every operation is appended to a write-ahead log, and with the default `durability=request` the write is not acknowledged until the translog is fsynced on the primary and replicas. On crash, operations acked-but-not-yet-committed are **replayed from the translog**. This is the same WAL-then-checkpoint pattern as a database (see `database-storage-engines.md`); refresh is the cheap visibility event, commit is the expensive durability event, and the translog bridges them.
- **The "near" in near-real-time is the refresh interval.** A doc indexed at `T` is searchable at about `T + refresh_interval` (default ~1s), *not* at commit time. That is the knob.

The knobs and their failure modes:

| Knob | Trade |
| --- | --- |
| `refresh_interval` ↑ | fresher search vs fewer, larger segments and less merge/CPU pressure — bulk loads often **disable refresh** entirely and refresh once at the end |
| `translog.durability = async` | higher write throughput vs **losing the last `sync_interval` of acked writes on crash** |
| refresh too frequent | segment explosion -> merge storms -> CPU and query-latency damage |

For genuine sub-second, append-now-search-now workloads, the canonical design is Twitter's **Earlybird**: a single **active, uncompressed, in-memory segment** optimized for immediate append and concurrent read under a **single-writer / multiple-reader** model with memory barriers for visibility; older segments are compressed and read-only ([Busch et al., "Earlybird: Real-Time Search at Twitter"](https://notes.stephenholiday.com/Earlybird.pdf)). Note the deliberate inversion of Beat 4: the *active* segment is uncompressed because write/visibility latency matters more there than size; compression is paid later when the segment freezes.

The unspoken truth: "we index in near real time" is three claims, and a staff candidate separates them — when does it become *searchable* (refresh), when does it become *durable* (commit + translog), and when does it get *cheap to query* (merge). Conflating searchable with durable is how teams lose acknowledged writes or wonder why search lags by a second.

Staff-level phrasing:

```text
I separate visibility from durability. Writes hit an in-memory buffer and a fsynced
translog, so they survive a crash before they are searchable. A periodic refresh
(~1s) publishes a new in-memory segment to make docs searchable; a less frequent
flush fsyncs segments and truncates the translog. Refresh interval trades freshness
for indexing throughput; translog durability trades safety for write latency.
```

---

## Beat 8: Scoring — From TF-IDF To BM25

Beat 2 promised the index produces *candidates*. This beat is the math that turns candidates into a *ranking*. Skipping it is the single biggest "this isn't staff-level" tell, because the next beat's query execution is built on top of this scoring function.

### The intuition, in two knobs

A good text score rewards two things and penalizes one:

- **Term frequency (TF):** a doc that says `redis` five times is probably more about redis than one that says it once — *but with diminishing returns*. The 20th occurrence should not count 20× the first.
- **Inverse document frequency (IDF):** matching a rare term (`failover`) is far more informative than matching a common one (`the`). Rare terms should dominate the score.
- **Document length:** a 10,000-word page will contain `redis` by accident more often than a one-line title. Longer documents must be normalized down.

### TF-IDF, and why it is not enough

Classic TF-IDF scores a term as `tf × idf`, often with cosine length normalization. Two weaknesses make it a poor production default:

- TF is **linear** — no saturation, so keyword stuffing wins.
- Length normalization is **crude** and corpus-blind.

### BM25 — the production default

BM25 (Okapi BM25) fixes both with two tunable knobs, `k1` (saturation) and `b` (length normalization):

```text
score(D, Q) = Σ over query terms qi:

                                  f(qi, D) · (k1 + 1)
        IDF(qi) · ---------------------------------------------------
                  f(qi, D) + k1 · (1 − b + b · |D| / avgdl)

IDF(qi) = ln( 1 + (N − n(qi) + 0.5) / (n(qi) + 0.5) )

  f(qi, D) = term frequency of qi in document D
  |D|      = length of D in terms
  avgdl    = average document length in the corpus
  N        = number of documents
  n(qi)    = number of documents containing qi
  k1 ∈ [1.2, 2.0] (Lucene default 1.2),  b = 0.75 (default)
```

**Saturation (the `k1` knob).** As `f -> ∞`, the TF factor approaches the asymptote `k1 + 1`. With `k1 = 1.2` and an average-length doc (so the length factor = 1):

| term frequency `f` | TF contribution `f·(k1+1)/(f+k1)` |
| --- | --- |
| 1 | 1.00 |
| 2 | 1.38 |
| 5 | 1.77 |
| 20 | 2.08 |
| ∞ | 2.20 (the ceiling) |

The first occurrence is worth far more than the twentieth. Keyword stuffing stops paying off.

**Length normalization (the `b` knob).** The denominator scales by `|D| / avgdl`. For the same `f`, a document half the average length scores higher (factor 0.625) than one twice the average length (factor 1.75). `b = 0` disables normalization; `b = 1` applies it fully; `0.75` is the corpus-agnostic default.

**IDF dominates across terms.** With `N = 100M`: a rare term in `n = 200k` docs has `IDF ≈ ln(500) ≈ 6.2`; the stop-word-ish `the` in `n = 90M` docs has `IDF ≈ ln(1.11) ≈ 0.1`. Matching the rare term is worth ~60× matching the common one. **This is also exactly the quantity that breaks under sharding (Beat 14), because `N` and `n(qi)` are computed per shard.**

Real rankers add field boosts (a title hit > a body hit), phrase proximity (Beat 10), freshness, popularity, and business signals on top of BM25 — and increasingly fuse BM25 with a dense/vector score (Beat 12). But BM25 is the lexical backbone, and the per-term **upper bound** on its contribution is what makes the next beat's dynamic pruning possible.

The unspoken truth: "we score by tf-idf" is a 2005 answer. The staff answer names BM25, explains saturation and length normalization as two knobs, and — critically — notes that the per-term score has a computable maximum, which the query engine exploits to *avoid scoring most candidates*.

Staff-level phrasing:

```text
I would rank with BM25: IDF for term rarity, a saturating TF so repetition has
diminishing returns (k1), and length normalization so long documents don't win by
accident (b). Field boosts and proximity ride on top. Because each term's
contribution is bounded, the query engine can prune candidates that can't reach the
top-k instead of scoring everything.
```

(References: [Okapi BM25](https://en.wikipedia.org/wiki/Okapi_BM25); Robertson & Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond*; Elastic's *Practical BM25* series.)

---

## Beat 9: Query Execution — Intersection, Skips, And Dynamic Pruning

Now follow one query through the index:

```text
redis failover
```

The query is first run through a search analyzer that should match the document analyzer closely enough that queries and documents speak the same term language.

```text
raw query: "redis failover"   ->   analyzed: ["redis", "failover"]
```

Then the engine looks up each term in the term dictionary (Beat 3) for every visible segment and opens the posting lists (Beats 2, 4). What happens next depends on whether the query is a **Boolean filter** ("which docs match?", Beat 11) or a **ranked retrieval** ("which `k` docs match *best*?"). Real product search is almost always the second, and the difference is where most interview answers go wrong.

### Conjunctive candidate generation with skip pointers

For a pure `AND`, intersect the sorted lists. The naive merge walks both from the left:

```text
redis    -> [17, 42, 88, 91, 500, ...]
failover -> [17, 88, 500]

walk: match 17, advance; 42<88 advance redis; match 88; ... -> [17, 88, 500]
```

But you never walk the long list linearly. You drive the intersection off the **rarest term** (smallest list) and use `next-GEQ` skips (Beat 4) on the others:

```text
for each docID d in failover (the short list):     # 3 entries
    redis.advance(d)                                # skip, don't scan
    if redis.current == d: emit d
```

![Skip-pointer intersection: for each doc in the short list, advance the long list with next-GEQ jumps](assets/inverted-index-staff-interview-prep/skip-intersection.svg)

`failover` has 3 postings; `redis` may have millions. Skipping turns the cost from "length of the long list" into "short list × log(long list)." This is why posting lists carry skip data, and why the IR-textbook note that *skips help AND, not OR* matters.

### The trap: "intersect everything, then score everything"

A common (senior, not staff) mental model is:

```text
1. get ALL candidates that match
2. score EVERY candidate with BM25
3. sort, take top-k
```

For a query like `redis OR failover OR cache` over a large corpus, step 1 can be **millions of candidates** and step 2 scores all of them. Production engines do **not** do this for top-k ranked retrieval. They use **dynamic pruning** to skip candidates and whole blocks that *provably cannot* enter the top-k.

### WAND and Block-Max WAND

The key enabler from Beat 8: each term's BM25 contribution has a **maximum** (the `UB_t` upper bound), and Beat 4's blocks can each store a **per-block max score**. Maintain a min-heap of the current best `k` results; let `θ` = the score of the current k-th best (the threshold, starts at 0).

```text
WAND (Weak-AND / Weighted-AND):
  - sort the term cursors by their current docID
  - walk down, summing term upper bounds (UB_t) until the running sum >= θ
    -> that term is the "pivot"; the pivot's docID is the earliest doc that could
       possibly reach θ
  - skip all cursors forward to the pivot docID (next-GEQ) — every doc before it is
    provably non-competitive, so it is never scored
  - only fully score the pivot candidate; if it beats θ, push to heap and raise θ
```

As the heap fills, `θ` rises, the upper-bound sum needed to qualify gets harder to reach, and **more of the index gets skipped** — the query gets *faster* the deeper it runs. **Block-Max WAND** tightens this by using each block's stored max score instead of the global per-term `UB_t`, so it can skip entire 128-doc blocks; **MaxScore** is a related strategy that splits terms into "essential" and "non-essential" sets. All of them return the **exact** top-k — pruning skips only provably non-competitive documents.

![Block-Max WAND skips any block whose stored max score is below the current top-k threshold](assets/inverted-index-staff-interview-prep/blockmax-wand.svg)

This is not academic trivia: Lucene's move from MAXSCORE to Block-Max WAND was a landmark, order-of-magnitude query-evaluation speedup ([overview](https://www.researchgate.net/publication/340573292_From_MAXSCORE_to_Block-Max_Wand_The_Story_of_How_Lucene_Significantly_Improved_Query_Evaluation_Performance); [Mallia et al., faster BMW](https://www.antoniomallia.it/uploads/ECIR19a.pdf)). Knowing it is the clearest signal that you understand how search actually runs.

Two honest caveats to mention: dynamic pruning optimizes **top-k scoring**, so it interacts with features that need to touch every match — exact **total hit counts** (Lucene caps the counted total for this reason) and some aggregations bypass or limit pruning. And it applies to scored queries; pure Boolean `filter` clauses (Beat 11) are answered by intersection over **cached bitsets**, which are not scored at all.

### Filter, then rank, then fetch

Putting it together for one shard:

```text
analyze query
  -> term lookups in the term index (FST, in RAM)        ~µs each
  -> open posting lists from visible segments             (page cache)
  -> apply FILTER clauses via cached bitsets              tenant=acme, time>30d, ACLs (Beat 11)
  -> ranked retrieval with Block-Max WAND over BM25       skips most candidates
  -> local top-k with evidence (tf, positions, fields)
  -> fetch display fields for the k survivors             stored fields or doc store
```

```text
candidate -> evidence -> BM25 (+boosts) -> score
17        -> title match + phrase proximity + recent -> 12.8
88        -> body match  + term frequency            ->  7.4
9         -> body match  + older document            ->  4.1
```

An illustrative single-shard latency budget for a warm (page-cache-resident) index: query analysis ~50–200 µs; term lookups a few µs; posting decode + WAND traversal ~hundreds of µs to low ms depending on term density and `k`; fetch of `k` stored docs ~hundreds of µs. So p50 in the low-millisecond range; p99 is dominated by cold blocks, large `OR` queries, and GC — which is why the tail, not the median, drives the sharding design in Beat 14.

The unspoken truth: a search box is not "term lookup then score everything." Once permissions, freshness, ranking, and pagination are involved there are multiple correctness contracts, and the engine works hard (skip pointers, WAND/BMW) to *avoid* scoring the candidates it generates. The inverted index makes retrieval fast; dynamic pruning makes ranked retrieval fast.

Staff-level phrasing:

```text
I separate Boolean filtering from ranked retrieval. Filters intersect cached bitsets
for correctness. Ranked retrieval drives the intersection off the rarest term with
next-GEQ skips, and uses Block-Max WAND over BM25 upper bounds to skip any document
or block that can't reach the current top-k threshold. That returns exact top-k
without scoring most candidates.
```

---

## Beat 10: Phrase And Proximity Queries

Beat 9 found documents that *contain* the terms. A phrase query asks for something stricter: the terms must be **adjacent and in order**. `"redis failover"` as a phrase should not match a document that says "redis" in the title and "failover" three paragraphs later. That extra constraint is exactly what the **positions** stream (Beat 2's `.pos`) exists to answer.

### Positional intersection

First do the normal doc-level `AND` (Beat 9). Then, for each surviving candidate, intersect the **position lists**: the phrase matches iff there is a position `p` where `redis` occurs at `p` and `failover` occurs at `p + 1`.

```text
doc 42:
  redis    @ positions [0, 5, 12]
  failover @ positions [6, 13]

  check adjacency: 5 + 1 = 6  ✓  -> phrase "redis failover" matches at 5..6
```

For an `n`-term phrase you walk all `n` position lists in lockstep, the same merge-of-sorted-lists move as doc intersection, one level down.

### Slop and proximity

A proximity query relaxes adjacency: `"redis failover"~3` matches if the terms are within 3 positions, possibly reordered, and scoring rewards *closer* matches (proximity is a ranking signal layered on BM25, Beat 8). Slop is, in effect, an edit distance over positions.

### The cost, and the alternative

Positions are expensive. The `.pos` stream is frequently the **largest part of the index** — for a phrase-enabled positional index, positions can rival or exceed the docID postings, pushing the index toward the high end of Beat 1's 20–50% range. And phrase queries **must** read `.pos`, so they touch more bytes than term queries and are harder for WAND to prune.

When phrases are common and known ahead of time, trade index size for query speed with **shingles** (word n-grams): index the bigram `"redis failover"` as a *single term* at analysis time, so the phrase becomes one term lookup with no positional work.

| Approach | Phrase query cost | Index cost | When |
| --- | --- | --- | --- |
| positional index | read + intersect `.pos` | large `.pos` stream | flexible, arbitrary phrases + slop |
| shingles (word n-grams) | single term lookup | larger dictionary, fixed `n` | hot, known phrases; latency-critical |
| character / edge n-grams | term lookup | large | substring, wildcard, autocomplete |

The unspoken truth: a candidate who promises fast phrase search without storing positions has not thought about it — and one who stores positions on every field (including IDs and tags that are never phrase-queried) is wasting the most expensive part of the index. Positions are a per-field decision.

Staff-level phrasing:

```text
Phrase queries do a doc-level intersection, then a positional intersection over the
positions stream, requiring pos(t2) = pos(t1)+1; slop relaxes that into a proximity
score. Positions are often the biggest part of the index, so I'd enable them only on
fields that need phrases, and reach for shingles when hot phrases need single-term
latency.
```

---

## Beat 11: Filters, Facets, And Caching

Beat 9 mentioned filters in passing. They deserve their own beat because the distinction between a **filter** and a **scored query** is one of the highest-leverage ideas in search performance, and it sets up why vector search (Beat 12) struggles where the inverted index shines.

### Membership, not relevance

A filter is a yes/no question: `tenant = acme`, `status = open`, `created_at > 30d ago`, `acl contains group-7`. It does not need BM25 — there is no "how relevant," only "in or out." That single fact unlocks three optimizations:

- **No scoring.** Skip the entire ranking machinery (Beat 8); just compute set membership.
- **Cacheable.** The set of docs with `tenant = acme` is the same across every query this hour. Compute it once as a **bitset** and reuse it. Because segments are immutable (Beat 6), a per-segment cached bitset stays valid for the life of the segment.
- **Composable.** Combine filters with fast bitset `AND`/`OR` — Roaring bitmaps (Beat 4) make `tenant=acme AND status=open` a couple of cheap intersections over compressed bitmaps.

```text
ranked query "redis"  -> posting list -> WAND -> scored candidates
                                                      |  AND
filter tenant=acme     -> cached Roaring bitset ------+--> visible, scored results
filter status=open     -> cached Roaring bitset ------/
```

### Doc-values: the forward column you also need

The inverted index maps **term -> docs**. But sorting by price, aggregating counts per category, or filtering on a numeric range needs the opposite: **doc -> value**. That is **doc-values** — a columnar, per-document forward store, written alongside the inverted index, page-cached and read column-wise. Sorting, faceting/aggregations, and range filters read doc-values; full-text matching reads the inverted index. They are complementary halves, and a staff answer names both.

```text
inverted index (term -> docs):  "redis" -> [17, 42, 88]    # matching
doc-values    (doc -> value):   price[17]=9.99, price[42]=14.50, ...   # sort/agg/filter
```

### What to cache, and what not to

Cache filters that are **frequent and reusable** (tenant, status, language). Do **not** cache **unique or per-user** filters (a one-off `user_id = 12345` ACL, a unique time range) — they churn the cache for no reuse and evict the hot entries. Filter caches are typically segment-scoped with LRU eviction.

The unspoken truth: filtering is where lexical search quietly beats vector search. In an inverted index a filter is a cheap, cacheable bitset `AND`. In vector search the same `WHERE` clause is the "Achilles heel" (Beat 12) — pre/post-filtering both degrade. If a workload is heavily filtered and multi-tenant, that is an argument *for* the inverted index, not an afterthought.

Staff-level phrasing:

```text
I separate filters from scored clauses. Filters are membership, so I compute them as
cached, segment-scoped Roaring bitsets and AND them in — no scoring, fully reusable.
Sorting and aggregations read doc-values, the forward column, not the inverted index.
I cache reusable filters like tenant and status, never per-user or unique ones.
```

---

## Beat 12: Vector And Hybrid Retrieval

Everything so far matches **terms**. That is also the wall. BM25 cannot connect `"heart attack"` to a document that only says `"myocardial infarction"`, or `"how do I cancel"` to `"subscription termination process."` This is the **vocabulary-mismatch problem**, and in 2026 a staff search design has to say how it handles it. The inverted index does not disappear — it becomes the **lexical/sparse half** of a larger retrieval system.

### Dense retrieval and ANN

Embed query and documents into vectors with a learned model; rank by nearest neighbor (cosine/dot product). This captures meaning, synonyms, and paraphrase. The costs are real: you need an embedding model (and GPU/inference budget), the vectors are **opaque** (no "why did this match"), and dense models are **weak on exact matches** — IDs, SKUs, rare names, code symbols, typos — and only as good as the embedding model is *on your domain*.

Exact nearest-neighbor over millions of vectors is O(N), so production uses **approximate nearest neighbor (ANN)**, most commonly **HNSW** (Hierarchical Navigable Small World) — a layered proximity graph giving roughly logarithmic search. Three parameters define the tradeoff:

| HNSW param | Meaning | Effect |
| --- | --- | --- |
| `M` | max graph connections per node | higher M -> better recall, **more memory** (M=32 vs 16 ~doubles graph size) |
| `efConstruction` | candidate breadth at build time | higher -> better graph, slower build |
| `efSearch` | candidate breadth at query time | the recall/latency dial |

Concretely, on ~10M vectors: `efSearch = 500` might hit ~98% recall at ~5 ms, while `efSearch = 100` drops to ~85% recall at ~1 ms ([Milvus/Zilliz HNSW reference](https://zilliz.com/ai-faq/what-are-the-key-configuration-parameters-for-an-hnsw-index-such-as-m-and-efconstructionefsearch-and-how-does-each-influence-the-tradeoff-between-index-size-build-time-query-speed-and-recall); [Pinecone HNSW](https://www.pinecone.io/learn/series/faiss/hnsw/)). The catch: the graph **and** the raw vectors live in RAM, so memory is the dominant cost; **quantization** (product/scalar quantization) and disk-based indexes (DiskANN) trade recall for memory/disk. A nice irony for this note: the classic alternative ANN index, **IVF**, is literally an *inverted file* over vector clusters — the same inversion, applied to centroids.

### Filtered ANN — the Achilles heel

Recall Beat 11: in a lexical index a `WHERE` filter is a cheap bitset `AND`. In vector search it is genuinely hard:

- **pre-filter** (filter, then search the subset): correct, and fast *if* the filter is selective — but a small surviving subset can disconnect the HNSW graph, so greedy descent loses the edges it needs and recall collapses.
- **post-filter** (search top-k, then drop non-matches): may return **fewer than k**, and misses matches that ranked just outside the unfiltered top-k.
- **native/single-stage filtering** (filter integrated into graph traversal): what modern vector DBs invest in to get pre-filter correctness at post-filter speed.

This is "[the Achilles heel of vector search](https://yudhiesh.github.io/2025/05/09/the-achilles-heel-of-vector-search-filters/)," and it is a concrete reason heavily-filtered, multi-tenant workloads still lean on the inverted index.

### Three points on the sparse–dense spectrum

| Retriever | Strength | Weakness | Lives in |
| --- | --- | --- | --- |
| **lexical sparse** (BM25) | exact terms, cheap, interpretable, zero-shot, great on IDs/code/SKUs | vocabulary mismatch | the inverted index in this doc |
| **learned sparse** (SPLADE) | a transformer predicts term weights over the vocab and expands `car -> vehicle/automobile` — semantics that **still drop into an inverted index** | model + heavier postings | the same inverted index (reuses Beats 2–4, 9) |
| **dense** (bi-encoder) | meaning, paraphrase, cross-lingual | opaque, model-dependent, weak on exact/rare terms | an ANN index (HNSW) |

The learned-sparse row is the one to highlight: SPLADE buys semantic expansion while **reusing all the machinery in this note** — postings, skip lists, WAND. On Amazon ESCI, nDCG@10 runs roughly BM25 `0.301` < off-the-shelf SPLADE `0.324` < fine-tuned SPLADE `0.388` ([Zilliz: SPLADE vs BM25](https://zilliz.com/learn/comparing-splade-sparse-vectors-with-bm25)).

### Hybrid retrieval and reranking

Production rarely picks one. **Hybrid retrieval** runs lexical and dense in parallel and fuses the results:

- **Reciprocal Rank Fusion (RRF):** `score(d) = Σ_lists 1/(k + rank_d)`, `k ≈ 60`. It uses only ranks, sidestepping the fact that BM25 scores and cosine similarities are on incompatible scales. Three lines of code, and in 2025–26 benchmarks BM25+dense via RRF beats either alone — while BM25 still wins on a meaningful slice of exact/rare-term queries ([Weaviate: hybrid search](https://weaviate.io/blog/hybrid-search-explained)).
- **Weighted score fusion:** normalize each score (min-max / z-score) then take a convex combination — more tunable, but needs calibration per corpus.

Then a **two-stage retrieve-then-rerank** pipeline adds precision: stage 1 (lexical / dense / hybrid) is tuned for **recall** and returns ~50–100 cheap candidates; stage 2 runs a **cross-encoder** that scores each *(query, document) pair jointly* for **precision**, reordering the shortlist. Cross-encoders add roughly +10–25% accuracy (more in RAG settings) but are expensive — they cannot precompute document vectors — so they only ever see the top-N ([Pinecone: rerankers & two-stage retrieval](https://www.pinecone.io/learn/series/rag/rerankers/)). Notice this is the *same two-stage shape* as the inverted index itself — cheap candidate generation, then precise ranking — just with a heavier model at the top.

```text
query
  ├─ lexical (BM25 / SPLADE over the inverted index) ─┐
  │                                                   ├─ RRF fuse ─> top ~100 ─> cross-encoder rerank ─> top 10
  └─ dense (HNSW ANN) ────────────────────────────────┘
```

![Hybrid retrieval: lexical and dense candidates fused by Reciprocal Rank Fusion, then reranked by a cross-encoder](assets/inverted-index-staff-interview-prep/hybrid-retrieval.svg)

The unspoken truth: vectors are not a replacement for the inverted index; they are a complementary recall path with their own failure modes (filtered-ANN recall cliff, opacity, domain-dependence, and a vector analog of the reindex problem — **upgrading the embedding model means re-embedding the entire corpus**, exactly the Beat 15 rebuild story in a new costume). Know when *not* to add vectors: small corpora, exact-match domains, hard latency/cost budgets, or no evaluation harness to prove the embedding model helps on *your* data.

Staff-level phrasing:

```text
I treat the inverted index as the lexical half of retrieval: BM25 or learned sparse
(SPLADE) for exact and zero-shot, dense ANN (HNSW) for semantics, fused with RRF
because their score scales don't compare, then a cross-encoder reranker on the top
~100 for precision. I'd flag filtered-ANN recall and embedding-drift reindex cost,
and I would not add vectors without an eval harness showing they beat BM25 on our
queries.
```

---

## Beat 13: The Freshness Contract

Because the inverted index is derived from the document store, every write creates a timing question:

```text
When should this document become searchable?
```

There is no universal answer; the right contract depends on the product.

| Product shape | Likely freshness expectation |
| --- | --- |
| user edits a profile | read-your-writes may matter |
| public web search | minutes of lag may be acceptable |
| log search during an incident | seconds matter |
| marketplace inventory | stale deletes can sell unavailable items |
| permissioned documents | stale grants and stale revokes have different risk |

That last row is the sharp one. A stale permission *grant* may hide a newly allowed document — annoying. A stale permission *revoke* may expose a document after access was removed — a security incident. Freshness is not only a UX property.

A common write path is async:

```text
write document store
   -> emit change event (CDC / outbox)
   -> indexing workers analyze document
   -> flush or refresh queryable segment
   -> search starts seeing the change
```

This keeps the user-facing write path fast and resilient: if the indexer is slow, the document store still accepts writes. The cost is lag.

```text
document committed at T0
change event consumed at T1
segment visible at T2
query can find document at T3

indexing lag = T3 - T0
```

The *mechanics* behind "segment visible" — refresh vs commit, the translog, Earlybird's active segment — are Beat 7. This beat puts **SLAs** on them. "Near real time" means a specific refresh interval and a specific durability mode, not a vibe.

If the product needs read-your-writes, you have choices, each with a cost: synchronously index on the write path (raises write latency, couples document availability to search availability); route the author's next search through a real-time buffer plus the normal index; or show the just-written document from the source of truth in the UI while search catches up.

Deletes deserve a separate contract from adds:

```text
add lag:    how long before a new document appears?
update lag: how long before edits affect search and ranking?
delete lag: how long before removed content disappears?
revoke lag: how long before permission changes are enforced?
```

For many systems, delete and revoke lag should be *tighter* than add lag. It is usually better for search to briefly miss a new document than to show one that should no longer be visible.

The unspoken truth: "near real time" is not a design — it is a marketing phrase until you attach a number, an SLO, a metric, and a failure behavior. And "eventually consistent" is not one budget but four (create / update / delete / revoke).

Staff-level phrasing:

```text
I would not say "eventually consistent." I would set separate lag budgets for
creates, updates, deletes, and permission revokes; make search freshness a function
of refresh interval, not commit; and design fallbacks (real-time buffer or read from
source of truth) for the read-your-writes cases that need them.
```

---

## Beat 14: Shards, Replicas, And Global Scoring

Once the index no longer fits comfortably on one machine, partition it into shards. A shard owns a subset of documents and the inverted-index entries derived from them.

```text
shard 0: docs 0..9M
shard 1: docs 10M..19M
shard 2: docs 20M..29M
```

Inside each shard the storage engine still has many immutable segments (Beat 6). The shard is the distributed ownership boundary; the segment is the local storage/compaction boundary.

![Segment versus shard](assets/inverted-index-staff-interview-prep/segment-vs-shard.svg)

**Sizing intuition.** Shard count is driven by a target shard size (commonly tens of GB — small enough to merge, recover, and relocate in reasonable time). For a 100M-doc corpus whose index is, say, ~150 GB, ~10–20 GB shards imply roughly **8–15 primary shards**, each replicated for availability and read scale. That arithmetic — corpus -> index size -> shard size target -> shard count -> replicas -> machines — is exactly the back-of-envelope an interviewer wants to hear.

Most search systems shard **by document, not by term**. If doc `42` is on shard 1, all postings derived from doc `42` live on shard 1.

```text
doc 42 (terms: redis, cache, eviction)
shard 1 stores: redis -> [..,42,..], cache -> [..,42,..], eviction -> [..,42,..]
```

| Partitioning | Write cost | Query cost | Verdict |
| --- | --- | --- | --- |
| by document | one doc update touches one shard | every query fans out to all shards (scatter-gather) | the standard |
| by term | a doc update touches many shards | a single-term query hits one shard | hot terms + multi-term joins + write fanout make it rare |

Document sharding keeps indexing simple; the tradeoff is query-time fanout:

```text
client query: "redis failover"
        |
        v
query coordinator
   |          |          |
   v          v          v
shard 0    shard 1    shard 2
top k      top k      top k
   \          |          /
        merge global top k
```

![Scatter-gather query execution](assets/inverted-index-staff-interview-prep/query-scatter-gather.svg)

This is scatter-gather: the coordinator scatters the query, each shard runs the full Beat 9 pipeline on its local index and returns local top-k, and the coordinator merges a global top-k.

Replicas add availability and read scale; the coordinator sends each shard's request to one healthy replica, may hedge to another if one is slow, and must decide between failing the query, returning partial results, or degrading with a warning if a shard is down.

### The global-scoring trap (the staff-level gotcha)

Here is the subtlety almost everyone misses, and it comes straight from Beat 8. BM25's `IDF` depends on `N` (total docs) and `n(qi)` (docs containing the term). **When you shard by document, each shard knows only its *local* `N` and *local* `n(qi)`.** Consequences:

- Two equally relevant documents on different shards can receive **different scores**, because each shard computed IDF from different statistics.
- The same query sent twice can **reorder**, because round-robin replica selection may hit copies with different deleted-doc counts (deleted-but-unmerged docs still skew local stats — Beat 15).

The fix is a pre-round that gathers **global term statistics** before scoring — Elasticsearch exposes this as `dfs_query_then_fetch` (DFS = Distributed Frequency Search): one extra round trip to collect global `(N, n(qi))`, then score with consistent stats ([Elastic: query-then-fetch vs DFS query-then-fetch](https://www.elastic.co/blog/understanding-query-then-fetch-vs-dfs-query-then-fetch)). The default `query_then_fetch` skips that round trip for latency and relies on the law of large numbers: with enough documents per shard, local stats approximate global ones. Small indexes (where the approximation is worst) are often pinned to a **single shard** to sidestep the problem entirely.

The distributed risks, named:

| Risk | Why it matters | Lever |
| --- | --- | --- |
| hot shard | one tenant/term-family/time-range overloads a partition | better partition key, salting (see `partitioning-and-sharding.md`) |
| slow shard | global latency = slowest shard's latency (tail amplification) | hedged requests, timeouts, partial results |
| replica skew | replicas at different refresh points / delete counts | consistency level, route consistently |
| fanout cost | every query burns CPU across all shards | fewer/larger shards, routing by filter |
| global scoring | per-shard IDF makes scores incomparable | `dfs_query_then_fetch`; enough docs/shard; single shard for small data |
| global top-k | local top-k may miss a globally relevant doc if k is too small | request `k + margin` per shard |

The unspoken truth: sharding does not make search free. It makes the **median** query parallel and the **tail** query more fragile, and — uniquely for search — it makes **relevance scores shard-local unless you pay for global statistics.** A staff answer names the coordinator, the fanout/timeout/partial-result policy, replica selection, *and* the global-IDF tradeoff.

Staff-level phrasing:

```text
I would shard by document so writes route to one shard, then scatter-gather queries
to one replica per shard under a timeout budget, requesting k+margin per shard for a
correct global top-k. I would call out that BM25 IDF is per-shard, so scores aren't
comparable across shards; if relevance consistency matters I'd pay the extra DFS
round trip for global term stats, otherwise rely on enough docs per shard.
```

---

## Beat 15: Deletes, Rebuilds, And Backfills

Beat 1 mattered because recovery depends on it. If the document store is the source of truth, the index can be rebuilt. If the index is treated as the only truth, every indexing bug becomes a data-loss incident.

Deletes are the simplest example. In an immutable-segment design, deleting means recording that a document is no longer live:

```text
delete doc 42
   -> flip its bit in the live-docs bitmap
   -> queries filter doc 42 out
   -> later merge drops doc 42 physically
```

Fast deletes create operational debt. Too many dead docs waste disk and CPU (queries step around them) **and skew BM25 statistics** until compaction catches up (Beat 14's replica-skew row). A merge is not just space reclamation; it keeps both query cost and scoring honest.

Rebuilds are the escape hatch for bigger changes:

```text
source-of-truth documents
   -> new analyzer or schema
   -> build new index version in the background
   -> validate counts and sample queries
   -> switch reads to the new index (alias flip)
   -> retire the old index
```

You need this when tokenization changes, field boosts change, a new language analyzer arrives, stored fields are added, or an index is suspected corrupt. Some changes apply incrementally to new writes; **analyzer changes usually need a full reindex** because old postings were produced under old rules (Beat 5). The same is true of **embedding-model upgrades** for the vector half (Beat 12): a new model means re-embedding the entire corpus. Reindex is the universal escape hatch for derived data.

Backfills handle missing or delayed work. If the indexing pipeline was down for an hour, the repair path must not be "hope the queue still has everything":

```text
repair options:
replay change log from offset X        (durable log / CDC)
scan documents updated after T         (by timestamp)
rebuild shard from source of truth     (by primary-key range)
compare index version vs document version (reconcile)
```

The common trap is dual writes:

```text
write document store
write search index      <- if this fails, the systems diverge
```

If the document write succeeds and the index write fails, search misses real documents. If the index write succeeds and the document write fails, search exposes documents that do not exist. Retries alone do not define correctness. A durable change event — **outbox pattern** or log-based CDC — gives you a recoverable handoff and an offset you can replay from.

Staff-level phrasing:

```text
I would not treat index writes as an untracked side effect. The source-of-truth
write emits a durable change record (outbox/CDC). Indexers consume it, publish
segments, and expose version + lag metrics. That makes backfill (replay from offset),
analyzer changes (background reindex + alias flip), and corruption recovery routine
instead of heroic.
```

The unspoken truth: every search system eventually needs to rebuild. If the design has no safe reindex path, it has no safe path for analyzer fixes, schema changes, corruption recovery, or ranking experiments — and "ranking experiments" alone guarantee you will reindex often.

---

## Beat 16: Trie And Autocomplete

F12 pairs inverted indexes with tries because both answer lookup questions over text — but they serve different access patterns, and (the part Beat 3 set up) in production they often share the *same* structure.

```text
inverted index:  term   -> documents containing that term
trie / FST:       prefix -> terms that start with that prefix
```

![Trie versus inverted index](assets/inverted-index-staff-interview-prep/trie-vs-inverted-index.svg)

The invariant of a trie: each path from the root spells a prefix. Typing `red` walks three edges:

```text
root
  r
   e
    d   <- this node represents all terms under prefix "red":
          redis, redshift, reduce, redundancy
```

That is why tries fit autocomplete: the user has given a prefix, not a full term, and the product wants likely completions.

A common search stack uses both structures — and reuses the term dictionary's FST:

```text
user types "red"
   -> FST (the same ordered structure as the term index, Beat 3)
      suggests ["redis", "redshift", "redis cluster"]
   -> user submits "redis"
   -> inverted index finds documents for term "redis" (Beats 4, 9)
```

This is the connection most candidates miss: a raw pointer-per-node interview trie is *not* what ships. Production uses a **compressed trie / Finite State Transducer** — the same FST family that backs the term dictionary in Beat 3 — because it encodes a sorted vocabulary compactly enough to keep prefix lookup in RAM over millions of terms.

Autocomplete has a different payload than full-text search:

| Structure | Key question | Typical payload |
| --- | --- | --- |
| trie / FST | what terms start with this prefix? | top completions, popularity, type, language, entity ID |
| inverted index | what documents contain this term? | doc IDs, positions, frequency, field markers |

Suggestion ranking is often driven by **behavior, not text**: if many users search `redis cluster`, suggest it before `redis cache` even though both share the prefix. The design choice is *where* the top-K suggestions live:

```text
option A: walk to prefix node, DFS the subtree, rank completions at query time
option B: store precomputed top-K completions at each prefix node, return directly
```

Option A is simple but too slow for popular prefixes like `a`, `re`, `new`. Option B is fast at read time but costs memory and update complexity. Most high-QPS autocomplete systems pay the build cost (Option B) to make reads predictable — the same "precompute to make the tail predictable" instinct as Block-Max WAND's per-block scores.

The unspoken truth: autocomplete is not "just use a trie." A raw trie gives prefix matching. It does not solve ranking, typo tolerance, personalization, abuse filtering, language segmentation, or freshness of trending queries — and the trie you actually ship is an FST you may already have built for the term dictionary.

Staff-level phrasing:

```text
I would use an FST for prefix-to-suggestion lookup and the inverted index for
term-to-document lookup — often the same FST family, since the term index is already
an ordered automaton. Autocomplete returns likely queries/entities ranked by
behavior; search returns ranked documents. Shared analyzers and vocabulary, two
access patterns.
```

---

## Beat 17: Interview Answer Skeleton

When an interviewer asks you to design search, do not start with "use Elasticsearch." Start with the contract.

```text
The document store is the source of truth. The inverted index is a derived,
query-optimized view: a sorted term dictionary (FST term index) pointing to
gap-compressed, skip-indexed posting lists of matching documents.
```

Then walk the design in this order:

| Step | What to say | Why it matters |
| --- | --- | --- |
| clarify | query types, corpus size, write rate, freshness, permissions, ranking needs, semantic vs exact | changes the design more than the storage-engine choice |
| source of truth | documents live in the product store; index (~20–50% of corpus) can be rebuilt | prevents treating search as the database |
| write path | document write emits a durable change event; indexers analyze fields and publish segments | avoids unsafe dual writes |
| index shape | term dictionary (FST) -> posting lists with doc IDs, positions, fields, frequencies, gap-compressed + skip-indexed | explains why queries avoid scans *and* fit in page cache |
| lifecycle | buffer + translog (durable) -> refresh (searchable, ~1s) -> commit -> merge | separates visibility from durability; defines "near real time" |
| ranking | BM25: IDF, saturating TF (k1), length norm (b), plus boosts | replaces "tf-idf" hand-waving; enables pruning |
| read path | analyze, filter via cached bitsets, rank with skip-intersection + Block-Max WAND, return top-k | separates candidate generation from scoring, and avoids scoring everything |
| phrases & filters | positional intersection for phrases; filters are cached bitsets + doc-values, not scored | shows the cheap path vs the expensive path |
| semantics | BM25/SPLADE (lexical) + dense ANN (HNSW), fused with RRF, cross-encoder rerank on top-N | modern hybrid retrieval; know when *not* to add vectors |
| scaling | shard by document, scatter-gather via coordinator, replicas; pay DFS for global IDF if relevance must be consistent | names scatter-gather, tail latency, *and* the global-scoring trap |
| freshness | separate budgets for create/update/delete/revoke; refresh != commit | replaces vague "eventual consistency" with a user-visible contract |
| operations | live-docs bitmaps, merges (≈ LSM compaction), backfills, replay, full rebuilds, index versioning | proves the system can evolve and recover |

A compact interview narrative:

```text
Documents live in the product source of truth; search is a derived index. Writes
emit durable change events (outbox/CDC). Index workers analyze fields with
field-specific analyzers, emit postings, and publish immutable segments — segments
are SSTables and merges are compaction. The term dictionary is a sorted FST; posting
lists are gap-compressed and skip-indexed, so the index lives in page cache and the
dominant cost is decoding posting blocks. Writes are durable in a translog before a
~1s refresh makes them searchable; commit fsyncs later.

A query is analyzed the same way, filtered via cached bitsets for tenant and ACLs,
then ranked with BM25 using skip-pointer intersection and Block-Max WAND, so we
return exact top-k without scoring most candidates. Phrases add a positional
intersection; sorting and facets read doc-values. For semantics I'd add dense ANN
and fuse with BM25 via RRF, then cross-encoder rerank the top ~100. Queries scatter
to one replica per shard and the coordinator merges a global top-k under a timeout;
I'd flag that BM25 IDF is per-shard and pay the DFS round trip if relevance
consistency matters.

The contracts are freshness, permission safety, ranking quality, and recovery. I'd
set separate lag budgets for creates, updates, deletes, and revokes; mask deletes
fast and reclaim them in merges; and replay from the durable log or rebuild into a
new index version (alias flip after validation) when an analyzer or embedding model
changes or an index is corrupt.
```

Use this tradeoff sentence when you need to sound senior:

```text
The inverted index makes candidate retrieval fast, but it introduces derived-data
problems: freshness lag, rebuild cost, shard fanout, per-shard scoring, and
permission correctness. Those — plus the compression, skip, and pruning machinery
that keep latency flat — are the real system-design tradeoffs.
```

### Exit-criteria self-check (`../rubric.md`)

- **Explain in 90 seconds with a drawing:** forward vs inverted (Beat 1), then "term dictionary -> compressed posting lists -> filter -> BM25 + WAND -> scatter-gather top-k -> optional hybrid + rerank."
- **Justify with an access pattern:** "given a term, find the best documents" — every choice (sorting, gap encoding, skips, FST, BM25 upper bounds, doc-sharding) serves it; vectors serve the *adjacent* pattern "find documents that *mean* this."
- **Two failure modes:** (1) indexing pipeline falls behind -> stale/missing results; repair by replay/backfill (Beat 15). (2) hot/slow shard -> tail-latency amplification and per-shard scoring skew (Beat 14).
- **One mid-level mistake:** conflating segment (local storage/compaction unit) with shard (distributed ownership unit); or "intersect everything then score everything" instead of dynamic pruning; or conflating *searchable* (refresh) with *durable* (commit).

The unspoken truth: the data structure alone is never the staff-level answer. The staff-level answer is the data structure — *its physical layout, compression, lifecycle, ranking math, and pruning* — **plus** the contracts (freshness, scoring, recovery) that keep it honest under writes, failures, growth, and product-specific semantics.

---

## Interview Drills — Questions, And The Shape Of A Good Answer

A staff interviewer probes three things: that you know the *physical* index (layout, compression, term dictionary), that you separate candidate generation from ranking (skips, BM25, dynamic pruning), and that you can name the contract that keeps it correct (freshness, global scoring, recovery).

| Question | What's being tested | Shape of a strong answer |
|---|---|---|
| Why are posting lists sorted by docID? | the read path's foundation | Three payoffs, not one: skip-walk intersection, gap (delta) encoding for compression, and next-GEQ skipping for top-k pruning. A hash set gives none of these. |
| The posting list for `error` is 40 MB of raw 32-bit ints. Shrink it. | compression | Gap-encode, then bit-pack in 128-doc blocks (FOR / PForDelta) → ~1–2 bytes/posting. Denser terms have smaller gaps, so common terms compress best. Goal: keep the index in page cache. |
| Find a posting list among 100M terms without a disk seek per term. | term dictionary | Sorted term dictionary + a compact in-RAM term index (an FST in Lucene) mapping term → on-disk offset; lookup is O(term length) in memory. Disk I/O is for the list, not for finding it. |
| `redis OR error OR timeout` over a billion docs — don't score a billion candidates. | dynamic pruning | Keep a top-k heap with threshold θ; use per-term and per-block max scores (WAND / Block-Max WAND) to skip any doc or block that cannot reach θ. θ rises as the heap fills, so skipping grows. Exact top-k. |
| Walk the phrase query `"redis failover"` end to end. | query + positions | Analyze; look up both terms; doc-level intersection driven off the rarer term with next-GEQ skips; positional intersection requiring pos(failover)=pos(redis)+1; score with BM25 + proximity; return top-k. |
| tf-idf vs BM25 — why BM25? | ranking math | BM25 adds TF saturation (k1) so repetition has diminishing returns, and length normalization (b) so long docs don't win by accident; IDF still rewards rare terms. tf-idf is linear and length-naive. |
| You shard by document and relevance flips between runs. Why, and fix it. | distributed scoring | IDF uses N and document-frequency computed per shard, so scores aren't comparable; round-robin replicas with different delete counts reorder results. Fix with `dfs_query_then_fetch` (global stats, +1 round trip) or a single shard for small data. |
| "We index in near real time." Define it precisely. | indexing lifecycle | A write is durable in the fsynced translog before it is searchable. Refresh (~1s) publishes an in-memory segment so it becomes searchable in page cache; flush/commit fsyncs segments later. "Near" = refresh_interval. |
| How does delete work in immutable segments, and what does it cost? | segments + recovery | A live-docs bitmap masks the doc immediately; a later merge drops it physically. Until merged, dead docs waste CPU and skew BM25 statistics — so merges keep both cost and scoring honest. |
| The indexer was down for an hour. Recover without data loss. | recovery | Replay from a durable change log / CDC offset, or scan the source of truth by timestamp or primary-key range. Never rely on dual writes; use an outbox so the handoff is replayable. |
| When do you add vector search — and when not? | modern retrieval | Add dense ANN (HNSW) + hybrid fusion (RRF) + a cross-encoder reranker when vocabulary mismatch hurts. Skip it for exact-match domains, small corpora, tight latency/cost, or with no eval harness; mind the filtered-ANN recall cliff and re-embed-on-model-change cost. |
| A filter `tenant=acme AND status=open` runs on every query. Make it cheap. | filters | Filters are membership, not relevance: compute cached, segment-scoped Roaring bitsets and AND them in — no scoring. Sorting and facets read doc-values. Don't cache per-user or unique filters. |
| Segment vs shard? | vocabulary | Segment = a local, immutable storage/compaction unit (≈ an SSTable); shard = a distributed ownership/partition unit. One shard holds many segments. Conflating them is the classic tell. |
| Force-merge a live index to one segment for query speed — what breaks? | merge policy | It creates a segment so large it never merges again, so deleted docs inside are never reclaimed and it can't be rebalanced. Force-merge only read-only / cold indices. |

For the open-ended "design search" prompt, the Beat 17 skeleton is the talk track. Per `../rubric.md`, a full drill is timed to 45 minutes, narrated aloud, and written up afterward.

---

## Glossary

| Term | Definition |
|---|---|
| **Analyzer** | The per-field pipeline turning text into normalized terms (tokenize, lowercase, stem, synonyms). Changing it forces a reindex. |
| **Posting** | One entry in a posting list: a docID plus payload (frequency, positions, field, offsets). |
| **Posting list** | The sorted list of postings for a term — the unit of retrieval. |
| **Term dictionary** | The sorted map from term to its posting-list location. |
| **Term index** | The compact in-RAM structure (often an FST) that locates a term within the on-disk term dictionary. |
| **FST** | Finite State Transducer; a minimized automaton mapping term → output, sharing prefixes and suffixes. Backs the term index and autocomplete. |
| **Segment** | A self-contained, immutable mini-index; the local storage and compaction unit (≈ an SSTable). |
| **Shard** | A partition of the index owned by a machine/replica set; the distributed ownership unit. Holds many segments. |
| **Merge / Compaction** | Background folding of small segments into larger ones to bound query fanout; pays write amplification. |
| **Live-docs bitmap** | A per-segment bitset of which docs are still live; how deletes are masked until a merge reclaims them. |
| **Gap (delta) encoding** | Storing differences between sorted docIDs instead of the values, so numbers are small and compressible. |
| **FOR / PForDelta** | Block codecs that bit-pack the small gaps at a fixed width (with exceptions for outliers). |
| **Elias-Fano** | A succinct codec for monotone sequences with native next-GEQ support. |
| **Roaring bitmap** | A compressed bitmap (array/bitmap/run containers) with fast AND/OR; used for cached filters and live-docs. |
| **Skip list / skip pointer** | Multi-level shortcuts stored with a posting list so a reader can jump rather than scan. |
| **next-GEQ** | "Advance to the first doc ≥ d" — the skip primitive behind intersection and pruning. |
| **BM25** | The default lexical ranking function: IDF × saturating TF (k1) with length normalization (b). |
| **IDF** | Inverse document frequency; rewards rare terms. Depends on corpus-wide N and document-frequency — the quantity that breaks under sharding. |
| **Doc-values** | A columnar forward store (doc → value) for sorting, aggregations/facets, and range filters; complements the inverted index. |
| **WAND / Block-Max WAND / MaxScore** | Dynamic-pruning algorithms that skip candidates/blocks that cannot reach the top-k threshold, using score upper bounds. Exact top-k. |
| **Translog** | A write-ahead log of operations not yet committed to a segment; makes a write durable (replayable) before it is searchable. |
| **Refresh** | Publishing a new in-memory segment so recent docs become searchable; does not fsync. |
| **Flush / commit** | A Lucene commit: fsync segments to disk and truncate the translog. |
| **dfs_query_then_fetch** | A search mode that pre-gathers global term statistics so scores compare across shards, at the cost of one extra round trip. |
| **Scatter-gather** | Coordinator fans a query to one replica per shard, gathers local top-k, merges a global top-k. |
| **Shingle / n-gram** | Indexing word or character n-grams (e.g., the bigram "redis failover") so phrases or substrings become single-term lookups. |
| **Positions** | Per-occurrence token offsets in the posting list; required for phrase/proximity queries; often the largest part of the index. |
| **HNSW / ANN** | Approximate nearest-neighbor search over embedding vectors via a navigable small-world graph (params M, efConstruction, efSearch). |
| **SPLADE (learned sparse)** | A model that predicts term weights and expansions which still drop into an inverted index. |
| **RRF** | Reciprocal Rank Fusion; merges ranked lists by Σ 1/(k+rank), sidestepping incompatible score scales. |
| **Cross-encoder reranker** | A model that jointly scores (query, document) pairs for precision; run only on the retrieved shortlist. |

---

## References

Core text and concepts:

- Manning, Raghavan, Schütze — [*Introduction to Information Retrieval*](https://nlp.stanford.edu/IR-book/) (postings, [skip pointers](https://nlp.stanford.edu/IR-book/html/htmledition/faster-postings-list-intersection-via-skip-pointers-1.html), compression, scoring).
- [Okapi BM25](https://en.wikipedia.org/wiki/Okapi_BM25); Robertson & Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond*.

Posting-list layout, compression, term dictionary, and merges:

- Pibiri & Venturini — [*Techniques for Inverted Index Compression*](https://arxiv.org/pdf/1908.10598) (survey: varint, FOR, PForDelta, Elias-Fano, SIMD).
- [Bitmap vs inverted-list compression (SIGMOD'17)](https://www.cs.purdue.edu/homes/csjgwang/pubs/SIGMOD17-Bitmap.pdf); [Roaring Bitmaps](https://roaringbitmap.org).
- McCandless — [*Using Finite State Transducers in Lucene*](https://blog.mikemccandless.com/2010/12/using-finite-state-transducers-in.html), [*Visualizing Lucene's segment merges*](https://blog.mikemccandless.com/2011/02/visualizing-lucenes-segment-merges.html); Gallant — [*Index 1.6B Keys with Automata and Rust*](https://burntsushi.net/transducers/).

Query execution and dynamic pruning:

- [*From MAXSCORE to Block-Max WAND* (how Lucene sped up query evaluation)](https://www.researchgate.net/publication/340573292_From_MAXSCORE_to_Block-Max_Wand_The_Story_of_How_Lucene_Significantly_Improved_Query_Evaluation_Performance); Mallia et al. — [*Faster Block-Max WAND*](https://www.antoniomallia.it/uploads/ECIR19a.pdf). Originals: Broder et al. 2003 (WAND); Ding & Suel 2011 (Block-Max WAND).

Indexing lifecycle, distributed scoring, real-time:

- Elastic — [*Translog settings*](https://www.elastic.co/docs/reference/elasticsearch/index-settings/translog); [*Query-Then-Fetch vs DFS-Query-Then-Fetch*](https://www.elastic.co/blog/understanding-query-then-fetch-vs-dfs-query-then-fetch); [*Getting consistent scoring*](https://www.elastic.co/docs/solutions/search/full-text/search-relevance/consistent-scoring).
- Busch et al. — [*Earlybird: Real-Time Search at Twitter*](https://notes.stephenholiday.com/Earlybird.pdf).

Vector & hybrid retrieval:

- [HNSW parameters (Milvus/Zilliz)](https://zilliz.com/ai-faq/what-are-the-key-configuration-parameters-for-an-hnsw-index-such-as-m-and-efconstructionefsearch-and-how-does-each-influence-the-tradeoff-between-index-size-build-time-query-speed-and-recall); [Pinecone — HNSW](https://www.pinecone.io/learn/series/faiss/hnsw/); [*The Achilles Heel of Vector Search: Filters*](https://yudhiesh.github.io/2025/05/09/the-achilles-heel-of-vector-search-filters/).
- [SPLADE vs BM25 (Zilliz)](https://zilliz.com/learn/comparing-splade-sparse-vectors-with-bm25); [Weaviate — Hybrid Search Explained](https://weaviate.io/blog/hybrid-search-explained) (RRF); [Pinecone — Rerankers & Two-Stage Retrieval](https://www.pinecone.io/learn/series/rag/rerankers/).

Related notes in this repo: `database-storage-engines.md` (LSM/SSTables ≈ segments/merges, WAL ≈ translog), `partitioning-and-sharding.md` (scatter-gather, hot shards, salting), `index-design.md` (B-tree vs specialized indexes).

> This note now spans Tiers 1–3: production-depth mechanics, modern hybrid retrieval, interview drills, a glossary, and five custom diagrams (compression layout, skip-pointer intersection, Block-Max WAND, indexing lifecycle, hybrid retrieval). Natural next extensions: timed 45-minute drill write-ups per the `../rubric.md` drill standard, and per-language analyzer deep dives.

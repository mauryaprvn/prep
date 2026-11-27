# Inverted Index

A product search box asks one question: given these words, which documents should I show, best first. Answering it by reading documents is hopeless, because the number of documents grows and the answer has to arrive in milliseconds. So you build a structure that goes the other way, from a word to the documents holding it, and you accept that this structure is a copy.

That one decision, a derived copy rather than the record itself, sets the rest of the design. The copy can lag, so freshness becomes a contract with a number on it. The copy can be rebuilt, so an analyzer change or a corruption is survivable. And the copy is tuned for retrieval alone, so nearly everything interesting about a search engine is a compression, skipping, or pruning trick for getting candidates cheaply and then refusing to score most of them.

## 1. The index is a derived view

The source of truth in a search system is almost never the search index. It is the document store that the product owns: the product records, the posts, the tickets, the log lines.

The inverted index is a second copy of that data, arranged for one access pattern. Given a term, find the documents that contain it.

```text
forward view, what the product stores
doc-17 -> ["redis", "cluster", "slot", "failover"]
doc-42 -> ["redis", "cache", "eviction"]

inverted view, what search reads
redis    -> [17, 42]
cluster  -> [17]
slot     -> [17]
failover -> [17]
cache    -> [42]
eviction -> [42]
```

![A forward index maps each document to its terms; the inverted index maps each term to its documents](assets/inverted-index/01-forward-vs-inverted.svg)

The product model starts at a document and asks which words it has. Search starts at a word and asks which documents to consider. Reversing the direction is what removes the document scan from the query path.

Being derived has consequences you will spend the rest of this note paying for or exploiting. The index can be stale. It can be missing entries while a backfill runs. It needs a path for deletes, because nothing removes a posting on its own. And it can be thrown away and rebuilt.

That last one is worth a number, because it is the property the recovery story rests on. A full-text index typically lands at 20% to 50% of the size of the text it indexes, with a docs-only index at the low end and a positional index that supports phrase queries at the high end. For a 100 GB corpus you are carrying tens of GB that the document store could regenerate. Section 14 cashes that in for analyzer changes, schema changes, and corruption recovery.

The failure this prevents is treating the index as the database. Once an indexing bug is a data-loss incident rather than a rebuild, every subsequent decision gets more expensive than it needs to be.

The structure that does the work is two layers deep. The next section builds the inner one.

## 2. The posting list

The smallest useful inverted index is a dictionary pointing at lists:

```text
term dictionary: term -> where its posting list lives
posting list:    the documents containing that term, sorted
```

For the two documents above:

```text
redis    -> [17, 42]
failover -> [17]
cache    -> [42]
```

Each entry is a **posting**. The list for `redis` says that documents 17 and 42 are the only candidates for a query involving redis. Candidates, not answers: the list narrows the search space and says nothing yet about ranking, permissions, or whether the document still exists.

Posting lists are kept sorted by document ID, and that single decision is load-bearing in three separate places later in this note. Two sorted lists can be intersected by walking them together, which is section 9. Adjacent IDs in a sorted list differ by small amounts, which is what makes them compressible in section 4. And a sorted list supports "advance to the first document at or after `d`" as a jump rather than a scan, which is the primitive both intersection and top-k pruning are built on.

A `HashSet<Integer>` supports none of the three. That is the reason the structure is a sorted list and not a set, and all three are worth saying rather than only the first.

A posting also carries more than an ID. Each payload exists to answer a question the ID alone cannot:

```text
docID            which document is a candidate
term frequency   how often the term occurs, a ranking input (section 8)
positions        where in the document, for phrase queries (section 10)
field marker     which field matched, so a title hit can outrank a body hit
offsets          character ranges, for highlighting snippets
```

Those payloads are read at different times, so engines store them in different files. In Lucene, the engine inside Elasticsearch, OpenSearch and Solr, document IDs and frequencies go in `.doc`, positions in `.pos`, offsets and payloads in `.pay`, and the term dictionary in `.tim` and `.tip`. A query for `redis AND failover` never opens `.pos` unless it is a phrase query. Splitting the streams keeps the common path away from the expensive bytes, and positions are the expensive bytes: on a positional index they often exceed the document-ID stream.

Two questions follow immediately. How do you find the right posting list when the corpus has a hundred million distinct terms, and how is the list stored so that it is both small and fast to jump through.

## 3. The term dictionary, and the autocomplete it already supports

Section 2 wrote "term dictionary" as though it were one hashmap lookup. At scale it is its own data-structure problem, because a large corpus has tens to hundreds of millions of distinct terms. Every typo, SKU, hex string and identifier is a term.

A `HashMap<String, long>` fails twice over. Holding a hundred million strings plus pointers is many gigabytes of heap per shard for the keys alone, which you cannot keep resident, and going to disk for each term lookup puts a seek on the fastest part of the query. It also throws away order, so it cannot answer "every term starting with `red`", which autocomplete, wildcards and range queries all need.

Production engines keep the dictionary sorted and split it in two:

```text
term index, in RAM:   a compact map from term -> a region of the term dictionary
term dictionary, disk: sorted terms, each with offsets into .doc / .pos / .pay
```

Lucene builds the in-RAM half as a **finite state transducer**, an automaton minimised so that terms sharing a prefix share the states that spell it, and terms sharing a suffix share those states too. A vocabulary full of `run`, `runs`, `running`, `runner` collapses accordingly. Walking it consumes the query term one byte at a time and accumulates an output, which is the term's ordinal or the address of its block on disk. McCandless reports the FST cutting term-index memory to a fraction of what a sorted map costs, which is what lets one machine address billions of terms across its segments. See [Using Finite State Transducers in Lucene](https://blog.mikemccandless.com/2010/12/using-finite-state-transducers-in.html) and [Index 1,600,000,000 Keys with Automata and Rust](https://burntsushi.net/transducers/).

```text
lookup("failover")
  1. walk the FST in RAM: f -> a -> i -> l -> o -> v -> e -> r
     the accumulated output is the on-disk block address
  2. seek that block in the term dictionary
  3. read the posting-list offsets
  4. open the posting list
```

The cost of finding a list is therefore proportional to the length of the term and paid in memory. Disk I/O is for the posting list, never for locating it.

Because the FST is ordered, walking to a prefix node and enumerating below it is free. That is exactly the autocomplete query, and in production the autocomplete structure and the term index are frequently the same FST rather than two structures that happen to hold the same vocabulary.

![The term index walks a shared-prefix automaton in RAM to reach an on-disk block; the same walk stopped early enumerates completions](assets/inverted-index/02-term-dictionary-fst.svg)

The two access patterns differ in what they return, not in how they are stored:

```text
prefix -> terms starting with it      autocomplete: completions ranked by behaviour
term   -> documents containing it     search: documents ranked by relevance
```

The pointer-per-node trie from an algorithms course is not what ships. It is the same idea without the minimisation, and the minimisation is the entire reason the structure fits in memory.

Autocomplete ranking is usually driven by behaviour rather than text. If many people search `redis cluster`, suggest it ahead of `redis cache` although both match the prefix. That leaves one design choice, which is where the top completions live:

Walking to the prefix node and ranking its subtree at query time is simple and too slow for a prefix like `a` or `re`, where the subtree is most of the vocabulary. Storing precomputed top completions at each prefix node answers in one walk, at the cost of memory and of rebuilding those lists as behaviour shifts. High-QPS autocomplete pays the build cost, for the same reason section 9's block max scores are precomputed: it moves work off the path where latency is measured.

The dictionary now gets you to a list. The list itself is still a naive array of integers.

## 4. Making posting lists small and skippable

A posting list for a common term holds tens of millions of document IDs. The term `error` in a log index might cover ten million documents, which as raw 32-bit integers is 40 MB for one term. Across the vocabulary the index would dwarf the corpus it indexes.

Two techniques fix this and they share one physical layout. Gap encoding makes the list small. Skip data makes it navigable. Both depend on the sort order from section 2.

### Gaps

Because the IDs ascend, store the differences:

```text
docIDs  [1, 9, 420, 421, 900]
gaps    [1, 8, 411,   1, 479]
```

Gaps are small, and small integers pack tightly. Everything below is a way of packing them tighter. Note which way this cuts: the more documents a term appears in, the smaller its average gap, so the terms with the longest lists compress best. The common terms are not the expensive ones.

### Codecs

```text
variable-byte    7 payload bits plus a continuation bit per byte; a gap under 128 costs one byte
Frame of Reference  per block of 128, bit-pack every gap at the block's maximum width
PForDelta        pick a width covering about 90% of the block, store the rest as exceptions
Elias-Fano       encodes a monotone sequence in about 2 + log2(u/n) bits each, with native next-GEQ
Roaring bitmap   split the ID space into 64K chunks, per chunk pick array, bitmap or run container
SIMD-BP128       vectorised bit-packing, decoded billions of integers per second
```

They exist because one trade runs through all of them. Elias-Fano and binary interpolative coding win on ratio; Frame of Reference, PForDelta and SIMD-BP128 win on decode speed. Ranked retrieval needs fast jumping far more than it needs the last few percent of ratio, so Lucene's default postings format is block-based rather than pure Elias-Fano. Surveys put partitioned Elias-Fano and SIMD-BP128 as the practical leaders under different distributions, in [Pibiri and Venturini](https://arxiv.org/pdf/1908.10598) and the [SIGMOD'17 bitmap study](https://www.cs.purdue.edu/homes/csjgwang/pubs/SIGMOD17-Bitmap.pdf).

The number that matters: a document ID costing 4 bytes raw lands at 1 to 2 bytes after gap encoding and block packing, and frequencies, being mostly 1, cost well under a byte. A billion postings at 1.5 bytes is 1.5 GB rather than 4 GB. That is the difference between an index the page cache holds and one it does not, and it decides what the dominant query cost is. Decoding posting bytes out of page cache is on the order of 100 ns; fetching a cold block from SSD is on the order of 100 µs. See [Database Storage Engines](../04-storage/03-database-storage-engines.md).

### Skips

Compression makes the list small. It does not make it navigable, and the operation the next sections depend on is "advance this list to the first document at or after 10,000,000", written `next-GEQ(d)`. Decoding every gap from the start to get there would undo the point.

So the list carries a multi-level skip index. Every block records the last document ID it contains and the byte offset of the next block, and higher levels skip many blocks at once.

```text
posting list for "redis", blocks of 128 documents

L1 skip   [last=128 @off] -----------> [last=4096 @off] -----------> ...
L0 skip   [128] -> [256] -> [384] -> ...        one entry per block
data      <128 packed gaps><128 packed gaps>...

next-GEQ(10_000_000)
  descend the skip levels to the block whose range covers it
  decode that one block of 128
```

![Sorted IDs become gaps, bit-packed into blocks, with a multi-level skip index so next-GEQ decodes one block](assets/inverted-index/03-posting-layout.svg)

The textbook version in [Manning et al.](https://nlp.stanford.edu/IR-book/html/htmledition/faster-postings-list-intersection-via-skip-pointers-1.html) uses roughly `sqrt(P)` evenly spaced skip pointers over a list of length `P`, and notes that skips help conjunctive queries and not disjunctive ones. Lucene generalises this to the per-block multi-level scheme above. Section 9 adds a per-block maximum score to the same structure, which is what lets the ranker skip blocks rather than documents.

A posting list described as "a list of doc IDs" with neither of these is four to eight times too large and linear to traverse. Both properties are the reason the rest of the query path is affordable.

That is the read-side shape. The write side has to produce it.

## 5. From documents to terms

Indexing is a small compiler: a document becomes fields, fields become tokens, tokens become normalised terms, terms become postings.

![A document is split into fields, analysed per field into normalised terms, and emitted as postings](assets/inverted-index/04-indexing-pipeline.svg)

Take a product document:

```text
docID 42
title "Redis Cache Eviction"
body  "Redis stores hot data, but eviction removes old keys."
```

The indexer first decides which fields are searchable and how each is treated. A title match should weigh more than a body match. A tenant identifier is a mandatory security filter, not text. A tag is exact-match only. These are different kinds of string and they need different rules.

Then the analyzer turns text into terms:

```text
title -> ["redis", "cache", "eviction"]
body  -> ["redis", "stores", "hot", "data", "eviction", "removes", "old", "keys"]
```

Each normalisation step decides which queries can reach the document:

```text
lowercase            Redis -> redis            case-insensitive matching
punctuation          user-id -> user, id  or  user-id    decides code, logs, SKUs
stop words           drop the, a, but         smaller index, some meaning lost
stemming             running -> run           wider recall, weaker precision
synonyms             car -> automobile        wider recall, larger postings
field tagging        title:redis              lets ranking and filtering differ by field
```

The indexer then emits one posting per occurrence, which are grouped by term to form the lists:

```text
redis    -> (doc 42, field title, position 0)
cache    -> (doc 42, field title, position 1)
eviction -> (doc 42, field title, position 2)
redis    -> (doc 42, field body,  position 0)
eviction -> (doc 42, field body,  position 4)
```

Tokenisation is not neutral preprocessing. It encodes what the product means by a word. Split `C++` into `c`, or `us-east-1` into `us`, `east` and `1`, and the architecture diagram stays correct while the product fails the users who care most.

One asymmetry here bites in section 14. A query can only match terms that were written under the analyzer in force at the time. Change the analyzer and every posting already on disk was produced under the old rules, so the change applies to new documents and silently does not apply to old ones. Analyzer changes mean a full reindex.

Postings now exist. Getting them into a queryable index without blocking writes is the next problem.

## 6. Segments and merges

A production engine does not splice new entries into a live posting list. Consider what that would require for a common term: inserting into the middle of a compressed, skip-indexed byte array, under a lock, while queries read the same bytes.

Instead the index is a set of immutable segments:

```text
analyse documents into postings
  -> buffer postings in memory
  -> flush a small, complete, searchable segment
  -> query across all visible segments
  -> merge segments in the background
```

A segment is a self-contained mini-index with its own term dictionary, posting lists and local document IDs. Once written it never changes.

```text
segment A    redis -> [1, 7, 9]      cache -> [7]
segment B    redis -> [2, 4]         slot  -> [4]

query "redis"   read A -> [1, 7, 9]
                read B -> [2, 4]
                merge  -> candidates from both
```

This is the LSM tree with different names. A segment is an SSTable, and segment merging is compaction. The whole read, write and space amplification analysis in [LSM Trees](../04-storage/04-lsm-trees.md) transfers without modification, including the tiered-against-levelled choice below. In an interview, naming the equivalence compresses several minutes of explanation into one sentence.

Immutability pays for several things at once. Readers see a stable snapshot. Lists can be sorted, compressed and memory-mapped because nothing will rewrite them. Writers never lock a hot posting list. And publication is atomic: a segment is visible to queries or it is not.

The cost is segment sprawl. Every small batch that becomes a segment is another mini-index for every query to open, and the per-query coordination, file handles and cache misses grow with the count. Background merges fold small segments into larger ones.

### Choosing how hard to merge

A merge re-reads and re-writes data that was already written, so it is a standing write-amplification tax. The policy decides how much of that tax to pay, and it is the same fork as LSM compaction:

```text
tiered    merge similarly sized segments, bounded count per tier
          low write amplification, more segments to search
          Lucene TieredMergePolicy (default), Cassandra STCS

levelled  non-overlapping levels, merge into the next level down
          few segments to search, higher write amplification
          RocksDB, Cassandra LCS
```

Lucene's `TieredMergePolicy` can merge non-adjacent segments. It computes a budget of allowed segments and, when over budget, sorts by size and picks the cheapest merge that gets back under. Measured write amplification for tiered designs runs from single digits into the low teens, which is below levelled, and levelled buys fewer segments to read with that difference.

Too lazy a policy and query fanout balloons. Too eager and merge I/O steals latency from queries. Two operational levers follow from that:

A force-merge collapses an index to one or a few large segments to minimise fanout. On a read-only index, such as a time-rolled one that will never take another write, it is the right move. On a live index it creates segments so large that no future merge will ever pick them up, which means deleted documents inside them are never reclaimed. Merge throttling rate-limits background I/O so compaction cannot starve foreground queries. See McCandless on [visualising segment merges](https://blog.mikemccandless.com/2011/02/visualizing-lucenes-segment-merges.html).

### Deletes

An update is a delete plus an add. The old version stays physically present inside its immutable segment, and a per-segment **live-docs bitmap**, usually a Roaring bitmap, marks it invisible. A later merge drops it for real.

```text
add        write a new segment              fast
delete     flip a bit in the live-docs map  fast
reclaim    a merge rewrites without it      later
```

One boundary is worth fixing now because section 13 depends on it. A segment is not a shard. A shard is a partition of the index owned by a machine, and each shard holds many segments. The segment is the local storage and compaction unit; the shard is the distributed ownership unit.

Segments explain the static picture. What a write actually does, and when it becomes visible, is three separate events.

## 7. Buffer, refresh, commit

"Indexed" hides three moments that happen at different times and cost different amounts. Separating them is what lets "near real time" mean something.

```text
index request
  -> analyse, add postings to an in-memory buffer
  -> append the operation to the translog          DURABLE once fsynced
  -> refresh, about every 1s: publish the buffer as a new segment in page cache
                                                   SEARCHABLE
  -> flush/commit: fsync segments, start a new translog generation
                                                   ON DISK
  -> merge: background compaction folds segments together (section 6)
```

![A write is durable in the translog before a refresh makes it searchable; commit fsyncs the segment later](assets/inverted-index/05-indexing-lifecycle.svg)

In Elasticsearch terms, though the shape generalises to any Lucene engine:

```text
refresh   opens a new in-memory segment so documents become searchable; no fsync
          cheap; default every 1s via index.refresh_interval
commit    fsyncs segments to disk and truncates the translog
          expensive; triggered by size or time
merge     compacts segments (section 6)
          I/O and CPU, throttled, background
```

**Searchable and durable are different events.** A refresh publishes a segment into the page cache, where it is findable and not yet on disk. Durability comes from the **translog** instead: every operation is appended to a write-ahead log, and under the default `durability=request` the write is not acknowledged until that log is fsynced on the primary and the replicas. A crash replays the operations that were acknowledged but not yet committed. This is the same write-ahead-log-then-checkpoint pattern a database uses, with refresh as the cheap visibility event and commit as the expensive durability one.

**The "near" in near real time is the refresh interval.** A document indexed at time `T` is searchable at about `T` plus the refresh interval, not at commit. Everything else about the lifecycle is downstream of that one number.

The knobs trade in directions worth getting the right way round:

```text
longer refresh_interval   staler search, fewer and larger segments, less merge pressure
                          bulk loads often disable refresh entirely and refresh once at the end
shorter refresh_interval  fresher search, more small segments, more merging, more CPU
                          taken too far: segment explosion, merge storms, query latency damage
translog.durability=async higher write throughput, and a crash loses the last sync_interval
                          of writes that were already acknowledged
```

For workloads that need genuine sub-second append-then-search, the canonical design is Twitter's Earlybird: a single active, **uncompressed**, in-memory segment optimised for immediate append and concurrent read under one writer and many readers, with memory barriers for visibility, while older segments are compressed and read-only ([Busch et al.](https://notes.stephenholiday.com/Earlybird.pdf)). The inversion of section 4 is deliberate. In the active segment, write and visibility latency matter more than size, so compression is deferred until the segment freezes.

Documents are now searchable. Which of them to return, and in what order, is a different question entirely.

## 8. Ranking with BM25

Section 2 promised candidates. Ranking turns candidates into an order, and section 9's query execution is built directly on the arithmetic here, so this is not a part to skip.

A text score rewards two things and penalises one. A document mentioning `redis` five times is more likely about redis than one mentioning it once, though with diminishing returns, because the twentieth occurrence should not count twenty times the first. Matching a rare term like `failover` says far more than matching `the`, so rare terms should dominate. And a ten-thousand-word page will contain `redis` by accident more readily than a one-line title, so length has to be normalised away.

Classic TF-IDF scores a term as `tf × idf` and fails both of the first two corrections. Its term frequency is linear, so keyword stuffing keeps paying, and its length normalisation is crude and blind to the corpus.

BM25 fixes both with two knobs:

```text
score(D, Q) = sum over query terms qi of

                           f(qi, D) · (k1 + 1)
         IDF(qi) · ------------------------------------------
                   f(qi, D) + k1 · (1 - b + b · |D| / avgdl)

  IDF(qi) = ln( 1 + (N - n(qi) + 0.5) / (n(qi) + 0.5) )

  f(qi, D)  occurrences of qi in D        |D|    length of D in terms
  avgdl     mean document length          N      documents in the corpus
  n(qi)     documents containing qi
  k1 = 1.2 in Lucene,  b = 0.75
```

**`k1` controls saturation.** As `f` grows the term-frequency factor approaches `k1 + 1`. At `k1 = 1.2` and average document length:

```text
f = 1    contribution 1.00
f = 2                 1.38
f = 5                 1.77
f = 20                2.08
f -> inf              2.20   the ceiling
```

The first occurrence is worth most of what the twentieth is worth in total. Stuffing stops paying.

**`b` controls length normalisation.** The denominator scales by `|D| / avgdl`, so at `b = 0.75` a document half the average length carries a factor of 0.625 and one twice the average carries 1.75. Setting `b = 0` disables normalisation and `b = 1` applies it fully.

**IDF dominates across terms.** With a hundred million documents, a term in 200,000 of them scores `ln(1 + 99.8M/200k) ≈ 6.21`, while `the` in ninety million of them scores `ln(1 + 10M/90M) ≈ 0.11`. Matching the rare term is worth about 59 times matching the common one. Hold on to that formula: `N` and `n(qi)` are corpus-wide quantities, and section 13 is about what happens when no single machine knows them.

Real rankers add field boosts, phrase proximity from section 10, freshness, popularity and business signals on top, and increasingly fuse this with a dense score from section 12. BM25 stays the lexical backbone.

The property that section 9 needs is narrower than the formula. Every term's contribution to the sum has a computable maximum, because the TF factor is bounded by `k1 + 1` and IDF is fixed per term. Knowing the most a term can contribute, before scoring anything, is what makes it possible to rule documents out without scoring them.

## 9. Query execution and dynamic pruning

Follow `redis failover` through one shard.

The query goes through a search analyzer that must agree with the document analyzer closely enough that both sides speak the same terms. Then each term is looked up in the term index of every visible segment and its posting list opened.

What happens next depends on which of two questions is being asked. A Boolean filter asks which documents match, and section 11 answers it with bitsets. Ranked retrieval asks which `k` documents match best. Product search is almost always the second, and that is where most designs go wrong.

### Driving the intersection off the rarest term

For a conjunction, intersect the sorted lists. The naive merge walks both from the left:

```text
redis    [17, 42, 88, 91, 500, ...]
failover [17, 88, 500]

match 17; 42 < 88 so advance redis; match 88; ... -> [17, 88, 500]
```

You never walk the long list. Drive the loop from the shortest list and use `next-GEQ` on the others:

```text
for each docID d in failover:        3 entries
    redis.advance(d)                 a skip, not a scan
    if redis.current == d: emit d
```

![For each document in the short list, the long list is advanced by a next-GEQ jump rather than scanned](assets/inverted-index/06-skip-intersection.svg)

`failover` has three postings and `redis` may have millions. Skipping turns the cost from the length of the long list into the length of the short list times the cost of a jump. This is what the skip structure in section 4 is for, and it is also why the textbooks note that skips help conjunctions and not disjunctions: an `OR` has to visit everything either list holds.

### Why scoring every candidate is the wrong shape

A common model of ranked retrieval is to collect every matching document, score them all, sort, and take the top `k`. For `redis OR failover OR cache` over a large corpus, the first step can produce millions of candidates and the second scores all of them.

Production engines do not do this. They use **dynamic pruning** to skip documents, and whole blocks of documents, that provably cannot reach the top `k`.

The enabler is the bound from section 8. Each term has a maximum contribution `UB_t`, and each block from section 4 can store the maximum score of any document inside it. Keep a heap of the best `k` results so far and let `θ` be the score of the current `k`-th, starting at zero.

```text
WAND
  sort the term cursors by their current docID
  walk down them accumulating UB_t until the running sum reaches θ
    that cursor is the pivot, and its docID is the earliest document
    that could possibly score θ or better
  advance every cursor to the pivot docID with next-GEQ
    every document before it is provably non-competitive and is never scored
  fully score the pivot; if it beats θ, push it and raise θ
```

As the heap fills, `θ` rises, the bar for qualifying gets harder, and more of the index gets skipped. The query speeds up the longer it runs. **Block-Max WAND** tightens this by using each block's stored maximum instead of the term-wide bound, so it can skip a whole 128-document block at a time. **MaxScore** is a related strategy that splits terms into essential and non-essential sets.

![A block whose stored maximum score falls below the current top-k threshold is skipped without decoding](assets/inverted-index/07-blockmax-wand.svg)

All of these return the exact top `k`. Pruning only ever skips documents that could not have made the list. Lucene's move from MaxScore to Block-Max WAND was an order-of-magnitude improvement in query evaluation ([the story](https://www.researchgate.net/publication/340573292_From_MAXSCORE_to_Block-Max_Wand_The_Story_of_How_Lucene_Significantly_Improved_Query_Evaluation_Performance), and [Mallia et al. on making it faster](https://www.antoniomallia.it/uploads/ECIR19a.pdf)).

Two limits are worth volunteering before anyone asks. Pruning optimises top-`k` scoring, so anything needing every match works against it: exact total hit counts are the clearest case, and Lucene caps the counted total rather than give up pruning. And it applies to scored clauses only. A pure Boolean filter is answered by bitset intersection and never scored at all.

### One shard's query, end to end

```text
analyse the query
  -> term lookups in the in-RAM term index              microseconds each
  -> open posting lists from every visible segment      page cache
  -> apply filters as cached bitsets                    tenant, time range, ACLs (section 11)
  -> ranked retrieval with Block-Max WAND over BM25     most candidates never scored
  -> local top-k, with the evidence behind each score
  -> fetch display fields for the k survivors           stored fields
```

On a warm index whose blocks are in page cache, query analysis runs in the low hundreds of microseconds, term lookups a few microseconds, posting decode and WAND traversal from hundreds of microseconds into the low milliseconds depending on term density and `k`, and fetching `k` stored documents a few hundred microseconds. The median lands in the low milliseconds. The tail is dominated by cold blocks, large disjunctions and garbage collection, and it is the tail that drives the sharding decisions in section 13.

Phrase queries are the one case this pipeline cannot answer, because adjacency is not in the document-ID stream.

## 10. Phrases and positions

Section 9 found documents containing the terms. A phrase query is stricter: the terms must be adjacent and in order. `"redis failover"` should not match a document with `redis` in the title and `failover` three paragraphs down. The positions stream from section 2 exists for exactly this.

Do the document-level intersection first. Then, for each surviving candidate, intersect the position lists: the phrase matches if there is a position `p` where the first term occurs at `p` and the second at `p + 1`.

```text
doc 42
  redis    at [0, 5, 12]
  failover at [6, 13]

  5 + 1 = 6, so the phrase occurs at positions 5 to 6
```

For an `n`-term phrase, walk all `n` position lists in lockstep. It is the same merge of sorted lists as the document intersection, one level further down.

A proximity query relaxes adjacency. `"redis failover"~3` matches terms within three positions and possibly reordered, and closer matches score higher, as a signal layered on BM25.

Positions are expensive in two ways that compound. The stream is frequently the largest single part of the index, which is what pushes a positional index toward the top of section 1's 20-to-50% range. And a phrase query must read it, so it touches more bytes than a term query and gives the pruning in section 9 less to work with.

When the phrases that matter are known in advance, you can trade index size for query speed with **shingles**, which are word n-grams indexed as single terms. Indexing the bigram `redis failover` as one term turns the phrase into one dictionary lookup with no positional work at all.

```text
positional index   intersect .pos        large .pos stream    arbitrary phrases, slop
shingles           one term lookup       larger dictionary    hot, known phrases
character n-grams  one term lookup       much larger          substring, wildcard, autocomplete
```

Because positions cost this much, they are a per-field decision. Enabling them on identifier and tag fields that will never carry a phrase query inflates the most expensive part of the index for queries nobody will run.

Phrases still rank. The other half of a real query does not.

## 11. Filters, doc-values, and caching

A filter asks a yes-or-no question. `tenant = acme`, `status = open`, `created_at > 30d ago`, `acl contains group-7`. There is no "how relevant", only in or out, and dropping relevance unlocks three things at once.

Nothing is scored, so the entire ranking machinery is skipped. The result is reusable, because the set of documents with `tenant = acme` is the same for every query this hour, so it can be computed once as a bitset. And because segments are immutable, a bitset cached per segment stays valid for as long as that segment exists, which is until a merge replaces it. Roaring bitmaps then make `tenant=acme AND status=open` a couple of cheap intersections.

```text
ranked clause "redis"  -> posting lists -> Block-Max WAND -> scored candidates
                                                                  |  AND
filter tenant=acme     -> cached bitset --------------------------+--> results
filter status=open     -> cached bitset --------------------------/
```

### The forward column you also need

The inverted index maps a term to documents. Sorting by price, counting documents per category, or filtering a numeric range all need the opposite direction, from a document to its value. That is **doc-values**: a columnar per-document store written alongside the inverted index, page-cached and read a column at a time.

```text
inverted index   "redis" -> [17, 42, 88]              matching
doc-values       price[17]=9.99, price[42]=14.50      sorting, aggregation, range filters
```

Sorting, faceting and range filters read doc-values. Full-text matching reads the inverted index. A search design that names only one of the two is missing half the storage.

### What not to cache

Cache the filters that are frequent and shared: tenant, status, language. Do not cache unique or per-user ones. A one-off `user_id = 12345` ACL or a unique time range will never be reused, and caching it evicts entries that would have been.

Filtering is also where lexical search outperforms its replacement. A `WHERE` clause here is a cached bitset intersection. The next section shows what the same clause costs in vector search.

## 12. Vector and hybrid retrieval

Everything so far matches terms, and that is also the wall. BM25 cannot connect `heart attack` to a document that only says `myocardial infarction`, or `how do I cancel` to `subscription termination process`. This is **vocabulary mismatch**, and a current search design has to say how it handles it. The inverted index does not go away; it becomes the lexical half of a larger system.

### Dense retrieval and approximate nearest neighbours

Embed queries and documents as vectors with a learned model and rank by nearest neighbour. This captures meaning, paraphrase and synonymy. The costs are real: you need an embedding model and the inference budget to run it, the vectors are opaque so there is no explaining why a document matched, and dense models are weak exactly where lexical ones are strong, on identifiers, SKUs, rare names, code symbols and typos. They are also only as good as the model is on your domain, which is not the domain it was trained on.

Exact nearest neighbour over millions of vectors is linear, so production uses approximate search, most often **HNSW**, a layered proximity graph with roughly logarithmic search. Three parameters set the trade:

```text
M               graph connections per node     higher: better recall, more memory
                                               M=32 against M=16 roughly doubles the graph
efConstruction  candidate breadth when building higher: better graph, slower build
efSearch        candidate breadth when querying the recall against latency dial
```

On roughly ten million vectors, `efSearch = 500` might reach 98% recall at about 5 ms where `efSearch = 100` gives 85% at about 1 ms ([HNSW parameters](https://zilliz.com/ai-faq/what-are-the-key-configuration-parameters-for-an-hnsw-index-such-as-m-and-efconstructionefsearch-and-how-does-each-influence-the-tradeoff-between-index-size-build-time-query-speed-and-recall), [Pinecone on HNSW](https://www.pinecone.io/learn/series/faiss/hnsw/)). The graph and the raw vectors both live in RAM, so memory dominates the cost; quantisation and disk-based indexes such as DiskANN trade recall for it. One nice symmetry: the other classic ANN index, IVF, is an inverted file over vector clusters. The same inversion, applied to centroids.

### Filters against approximate search

Section 11's `WHERE` clause is a cached bitset intersection in a lexical index. In vector search the same clause is hard, and all three available answers are compromised.

Filtering first and then searching the surviving subset is correct, and fast when the filter is selective. But HNSW navigates by following graph edges, and a small surviving subset can leave the graph disconnected, so the greedy descent loses the edges it needs and recall collapses exactly when the filter is most selective. Searching first and dropping non-matches afterwards can return fewer than `k`, and misses documents that would have matched but ranked just outside the unfiltered top `k`. Integrating the filter into graph traversal is what modern vector databases invest in, to get the correctness of the first with the speed of the second.

This is a concrete reason heavily filtered, multi-tenant workloads stay on the inverted index. See [filters in vector search](https://yudhiesh.github.io/2025/05/09/the-achilles-heel-of-vector-search-filters/).

### Three points on the sparse-to-dense range

```text
lexical sparse (BM25)     exact terms, cheap, interpretable, works with no training
                          fails on vocabulary mismatch
                          lives in the index this note describes

learned sparse (SPLADE)   a transformer predicts term weights and expansions,
                          car -> vehicle, automobile, and the output is still terms
                          needs a model, produces heavier postings
                          lives in the same inverted index, reusing sections 2 to 9

dense (bi-encoder)        meaning, paraphrase, cross-lingual
                          opaque, model-dependent, weak on exact and rare terms
                          lives in an ANN index
```

The middle row is the one to notice. SPLADE buys semantic expansion while reusing every mechanism in this note: the postings, the skip lists, the pruning. On Amazon ESCI, nDCG@10 runs about 0.301 for BM25, 0.324 for off-the-shelf SPLADE and 0.388 fine-tuned ([comparison](https://zilliz.com/learn/comparing-splade-sparse-vectors-with-bm25)).

### Fusing and reranking

Production rarely picks one retriever. Hybrid retrieval runs lexical and dense in parallel and fuses the results.

**Reciprocal rank fusion** scores a document as the sum over result lists of `1 / (k + rank)`, with `k` around 60. It reads only ranks, which sidesteps the fact that BM25 scores and cosine similarities are on scales that cannot be compared. It is a few lines of code, and current benchmarks put BM25 fused with dense ahead of either alone, while BM25 still wins outright on a meaningful slice of exact and rare-term queries ([hybrid search](https://weaviate.io/blog/hybrid-search-explained)). Weighted score fusion normalises each score first and takes a combination, which tunes better and needs calibrating per corpus.

A second stage then buys precision. Retrieval is tuned for recall and returns 50 to 100 cheap candidates; a **cross-encoder** scores each query-document pair jointly and reorders the shortlist. Cross-encoders add roughly 10 to 25% accuracy, more in retrieval-augmented generation, and they cannot precompute document vectors, so they only ever see the shortlist ([rerankers](https://www.pinecone.io/learn/series/rag/rerankers/)).

```text
query
  |- lexical, BM25 or SPLADE over the inverted index -|
  |                                                   |- RRF -> top ~100 -> cross-encoder -> top 10
  |- dense, HNSW over embeddings --------------------|
```

![Lexical and dense candidates are fused by reciprocal rank fusion, then reordered by a cross-encoder](assets/inverted-index/08-hybrid-retrieval.svg)

Notice the shape repeating. Cheap candidate generation followed by precise ranking is what the inverted index already does internally; the hybrid pipeline is the same move with heavier models at each stage.

Vectors bring their own version of this note's recurring problem, too. Upgrading the embedding model means re-embedding the whole corpus, which is section 14's reindex in different clothes. And there are workloads where they are the wrong answer: small corpora, exact-match domains, tight latency or cost budgets, and above all no evaluation harness to show the model helps on your queries rather than on a benchmark.

Everything so far assumed one machine holds the index.

## 13. Shards, replicas, and shard-local scoring

When the index outgrows one machine, partition it. A shard owns a subset of the documents and every posting derived from them, and internally still holds many segments.

![A shard is a distributed partition holding many local segments; segments merge within a shard and never across](assets/inverted-index/09-segment-vs-shard.svg)

Shard count follows from a target shard size, commonly tens of GB, chosen so a shard can be merged, recovered and relocated in reasonable time. A hundred million documents whose index is about 150 GB, at 10 to 20 GB per shard, needs roughly 8 to 15 primary shards, each replicated. Corpus size to index size to shard size to shard count to replicas to machines is the arithmetic to be able to do on a whiteboard.

Search systems almost always shard by document rather than by term. If document 42 lives on shard 1, every posting mentioning document 42 lives on shard 1.

```text
by document   a write touches one shard; every query fans out to all shards
              the standard choice

by term       a single-term query hits one shard; a write touches many
              hot terms, multi-term joins and write fanout make it rare
```

Document sharding keeps indexing simple and pays for it at query time with fanout:

![A coordinator scatters the query to one replica per shard, each returns a local top-k, and the coordinator merges a global top-k](assets/inverted-index/10-scatter-gather.svg)

Each shard runs the entire section 9 pipeline on its own index and returns a local top `k`; the coordinator merges them. Replicas add availability and read capacity, and the coordinator picks one healthy replica per shard, may send a hedged copy to another when one is slow, and has to decide between failing the query, returning partial results, or degrading with a warning when a shard is unreachable.

### Why scores stop being comparable

Section 8 built IDF out of `N`, the number of documents, and `n(qi)`, the number containing the term. Both are corpus-wide quantities, and under document sharding no shard has either. Each one computes IDF from its own local counts.

Two consequences follow, and the second is the one that generates bug reports. Equally relevant documents on different shards receive different scores, because the shards disagree about how rare the term is. And the same query run twice can come back in a different order, because replica selection may land on copies holding different numbers of deleted-but-unmerged documents, which skews the local statistics differently.

The fix is a round of collection before scoring. Elasticsearch exposes it as `dfs_query_then_fetch`: one extra round trip to gather global `N` and `n(qi)`, then score everywhere with consistent statistics ([query-then-fetch against DFS query-then-fetch](https://www.elastic.co/blog/understanding-query-then-fetch-vs-dfs-query-then-fetch)). The default skips that trip and relies on each shard holding enough documents for the local statistics to approximate the global ones. Small indexes, where that approximation is worst, are often pinned to a single shard to avoid the question entirely.

The distributed risks, named:

```text
hot shard        one tenant or time range overloads a partition
                 fix: better partition key, salting (see Partitioning and Sharding)
slow shard       total latency is the slowest shard's latency
                 fix: hedged requests, timeouts, partial results
replica skew     replicas at different refresh points or delete counts
                 fix: consistent routing
fanout cost      every query burns CPU on every shard
                 fix: fewer and larger shards, route by filter where possible
shard-local IDF  scores are not comparable across shards
                 fix: dfs_query_then_fetch, or enough documents per shard
global top-k     a shard's local top-k can miss a globally relevant document
                 fix: request k plus a margin from each shard
```

Sharding makes the median query parallel and the tail more fragile, and uniquely for search, it makes relevance itself shard-local unless you pay for the extra round trip.

That covers steady state. What remains is what happens when the derived copy is wrong.

## 14. Freshness, deletes, and rebuilds

Because the index is derived, every write raises the question of when it should become searchable, and there is no universal answer.

```text
user edits their profile      read-your-writes may matter
public web search             minutes of lag are fine
log search during an incident seconds matter
marketplace inventory         a stale delete sells something unavailable
permission change             a stale grant and a stale revoke are not the same risk
```

That last row is the sharp one. A stale permission grant hides a document someone is now allowed to see, which is annoying. A stale revoke exposes a document after access was removed, which is a security incident. Freshness is not only a question of user experience.

A typical write path is asynchronous:

```text
write to the document store
  -> emit a durable change event (outbox or CDC)
  -> indexing workers analyse the document
  -> refresh publishes a segment
  -> search can find it

indexing lag = the time from the committed write to the first query that finds it
```

This keeps the user-facing write fast and keeps search availability from gating document availability. The cost is the lag, and "eventually consistent" is not a budget for it. There are four budgets, and they should not be equal:

```text
add lag      how long before a new document appears
update lag   how long before edits change ranking
delete lag   how long before removed content stops appearing
revoke lag   how long before a permission change is enforced
```

Delete and revoke lag should usually be tighter than add lag. Briefly missing a new document is better than briefly showing one that should be gone.

Where read-your-writes actually matters, the options each cost something. Indexing synchronously on the write path raises write latency and couples the two systems' availability. Routing the author's next search through a real-time buffer alongside the normal index adds a component. Showing the just-written document from the source of truth in the UI, while search catches up, avoids both and only works where the UI knows what was written.

### Deletes accumulate

Section 6 made deletes a bit flip. The debt is that dead documents stay physically present until a merge, and until then they waste disk, cost CPU as queries step around them, and skew the BM25 statistics in section 13. A merge is not only space reclamation; it is what keeps scoring honest.

### Rebuilds are the escape hatch

```text
documents in the source of truth
  -> build a new index version in the background under the new analyzer or schema
  -> validate document counts and sample queries against the old index
  -> flip the alias so reads go to the new index
  -> retire the old one
```

You need this for analyzer changes, new language support, added stored fields, field-boost changes that affect what was written, and suspected corruption. Some changes apply incrementally to new writes; analyzer changes, as section 5 showed, do not. Embedding-model upgrades for the vector half are the same operation under a different name.

### Backfills, and the handoff that loses writes

If the indexing pipeline was down for an hour, the repair cannot be hoping the queue retained everything:

```text
replay the change log from a stored offset         durable log or CDC
scan documents updated after a timestamp
rebuild a shard from the source of truth by key range
compare index version against document version     reconcile
```

Underneath all of these is the handoff that loses writes in the first place, dual writes:

```text
write the document store
write the search index      and if this fails, the two have diverged
```

A failed index write leaves search missing real documents. A failed document write after a successful index write leaves search returning documents that do not exist. Retries narrow the window and do not define correctness, because the process can die between the two. A durable change event, through an outbox table or log-based CDC, replaces the second write with something replayable and gives you an offset to recover from.

## 15. Incidents

### Relevance changes between two runs of the same query

Signal: the same query, unchanged index, returns the same documents in a different order, and the difference follows which replica served it.

<details><summary>Cause and fix</summary><p>IDF is computed from each shard's local document counts, as section 13 explains, and replicas of the same shard hold different numbers of deleted-but-unmerged documents, so their local counts differ. Confirm by pinning the query to one replica and re-running. Either accept it and make sure each shard holds enough documents for local statistics to approximate global ones, or pay the extra round trip with <code>dfs_query_then_fetch</code>. A small index is better pinned to one shard than tuned.</p></details>

### A document was indexed successfully and cannot be found

Signal: the write was acknowledged, the document exists in the source of truth, and search returns nothing for about a second afterwards.

<details><summary>Cause and fix</summary><p>Acknowledgement means the translog was fsynced, which is durability, and searchability waits for the next refresh, as section 7 separates them. At the default interval that is up to a second. If the gap is much longer than the configured interval, refresh is being delayed by merge pressure or the segment count is high enough that reopening a reader is slow. If the product needs read-your-writes, section 14 lists the three options and all of them cost something.</p></details>

### Query latency degrades steadily over days with no change in traffic

Signal: p99 climbs, the segment count per shard climbs with it, and merge threads are busy or throttled.

<details><summary>Cause and fix</summary><p>Segment sprawl from section 6. Every query opens every visible segment, so the per-query coordination grows with the count. Usually the refresh interval is too short for the write rate, or merge throttling is set low enough that compaction cannot keep up with segment creation. Raise the refresh interval, which costs freshness, or give merges more I/O budget, which costs foreground latency. Bulk loads should disable refresh entirely and refresh once at the end.</p></details>

### Disk usage keeps growing although the document count is flat

Signal: an index that replaces documents at a steady rate grows without bound, and the live document count stays level.

<details><summary>Cause and fix</summary><p>Updates write a new version and mask the old one, and only a merge reclaims the masked version. If a force-merge was run on this index earlier, it created segments too large for the merge policy to ever select again, so the deleted documents inside them are permanently stranded. Check the deleted-document ratio per segment. Force-merge belongs only on indexes that will take no further writes; recovering from it on a live index means reindexing.</p></details>

### Search misses documents that exist, and the gap does not close

Signal: specific documents are absent from search indefinitely rather than briefly, and reindexing those documents fixes them.

<details><summary>Cause and fix</summary><p>The handoff from the document store to the indexer lost them, which section 14 identifies as the dual-write failure. Retries do not close it, because the process can fail between the two writes. Establish the actual gap by comparing counts or versions between the two systems rather than sampling, repair by replaying from the change log or scanning by key range, and replace the second write with an outbox or CDC so the handoff is replayable.</p></details>

### A query that matches nothing is slower than one that matches everything

Signal: a rare multi-term conjunction is slow, while common terms are fast.

<details><summary>Cause and fix</summary><p>The intersection is being driven from the wrong list, scanning a long posting list instead of jumping through it, or the field has no skip data to jump with. Section 9 drives the loop from the shortest list and advances the others with <code>next-GEQ</code>. The other common cause is a query that looks conjunctive and is not: a disjunction cannot skip, as section 4 notes, so an <code>OR</code> over common terms genuinely has to visit everything and needs dynamic pruning rather than skipping to be affordable.</p></details>

### Adding a filter made the vector half of a hybrid query miss results

Signal: an unfiltered semantic query returns good results, and adding a selective filter returns very few or obviously wrong ones.

<details><summary>Cause and fix</summary><p>Section 12's filtered-ANN problem. Post-filtering drops matches that fell outside the unfiltered top <code>k</code> and can return fewer than <code>k</code>; pre-filtering down to a small subset disconnects the HNSW graph so the traversal cannot reach the nodes it needs. Measure recall against an exact nearest-neighbour baseline on the filtered set before tuning anything. Where the workload is mostly filtered and multi-tenant, the lexical half should carry it.</p></details>

## 16. What this does not solve

**It is not a database.** The index holds what was indexed, under the analyzer in force at the time, with no transactions and no guarantee it reflects the current document. Anything needing the authoritative value reads the document store.

**It does not understand language.** Terms match terms. Stemming and synonyms approximate meaning by rewriting at index time, and they cost precision to buy recall. Section 12 is the real answer, and it brings its own failure modes rather than removing this one.

**It does not make relevance good.** BM25 ranks by term statistics, which is a reasonable prior and knows nothing about your product, your users, or what they clicked. Relevance work is an evaluation harness and a feedback loop, and the index is the substrate under it.

**It does not enforce permissions by itself.** A filter clause is as correct as the data it filters on, which is a copy with its own lag. Section 14's revoke budget is a real exposure window, and a design that needs a hard guarantee has to check authorisation against the source of truth after retrieval.

The directions of failure are worth stating, because they are opposite.

The index fails open on freshness. A lagging or partially built index returns fewer results than it should, which looks like a product that is missing content rather than a broken one. Nothing errors, which is why freshness needs a metric and an alert rather than a reassurance.

The index fails closed on availability, as long as it is correctly treated as derived. Losing it entirely costs search until a rebuild finishes and costs no data at all. That is only true if the rebuild path is exercised; an untested reindex is a claim, not a capability, and the first time anyone runs it should not be during the incident that requires it.

## 17. In an interview

Open on the contract rather than the product name. The document store is the source of truth; the index is a derived, query-optimised view, costing 20 to 50% of the corpus and rebuildable from it. That sentence prevents most of the vague answers that follow from treating search as the database.

Then walk the design in an order that earns each piece: what the queries and corpus look like, the write path and its durable handoff, the index shape, the lifecycle that separates searchable from durable, the ranking function, the read path that avoids using it on most candidates, and the contracts for freshness and recovery.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why are posting lists sorted? | So two lists can be intersected by walking them together. | Two more reasons: adjacent IDs gap-encode to 1 to 2 bytes, and sorted order makes `next-GEQ` a jump, which is what pruning needs. A hash set gives none of the three. |
| How do you find one list among 100M terms? | A sorted term dictionary with an in-memory index over it. | The in-RAM half is an FST, so lookup is in memory and proportional to term length, disk I/O is for the list only, and the same automaton serves autocomplete. |
| Rank a billion candidates for `a OR b OR c`. | BM25 over the candidates, keep the top k. | Do not score them. Each term's contribution is bounded, so WAND and Block-Max WAND skip any document or block that cannot reach the current threshold. Exact top-k, and it speeds up as the heap fills. |
| Why BM25 over TF-IDF? | It is the modern default. | TF is linear in TF-IDF, so stuffing pays; BM25 saturates at `k1 + 1` and normalises by length with `b`. Both are knobs with corpus-dependent values. |
| Define "near real time". | Documents are searchable about a second after indexing. | Three events, not one: the translog fsync makes it durable, the refresh makes it searchable, the commit puts it on disk. The second is the one users feel. |
| Relevance flips between runs. Why? | Probably caching or scoring differences. | IDF is computed per shard, and replicas differ in deleted-document counts. Fix with `dfs_query_then_fetch` and its round trip, or enough documents per shard, or one shard for a small index. |
| Segment or shard? | Both are parts of the index. | A segment is a local immutable storage and compaction unit, essentially an SSTable; a shard is the distributed ownership unit and holds many segments. Conflating them is the usual tell. |
| When do you add vectors? | When keyword search misses synonyms. | And when you have an eval harness proving it on your queries. Name the costs: filtered-ANN recall, opacity, and re-embedding the corpus when the model changes. |

The mistake that costs the most is describing retrieval as "find the matches, then score them". Nearly all the engineering in a search engine exists to avoid the second half of that sentence.

## 18. Quick Reference

```text
derived view      documents are the source of truth; the index is 20-50% of corpus, rebuildable
posting list      sorted docIDs + payload; sorted for intersection, gap encoding, and next-GEQ
payloads          docID · frequency · positions (largest, phrase-only) · field · offsets
lucene files      .doc ids+freqs · .pos positions · .pay offsets · .tim/.tip term dictionary
term dictionary   sorted on disk, compact FST in RAM; lookup O(term length), no seek to find
autocomplete      the same ordered FST, walked to a prefix; precompute top completions per node
gap encoding      store differences; denser terms have smaller gaps, so they compress best
codecs            varint · FOR · PForDelta · Elias-Fano · Roaring · SIMD-BP128
                  ratio against decode speed; block codecs win because skipping matters more
size              4 bytes raw -> 1-2 bytes per posting; the point is fitting in page cache
                  page cache ~100ns against cold SSD ~100µs
skips             multi-level, per block; next-GEQ(d) decodes one 128-doc block
                  skips help AND, not OR
analyzer          per field; lowercase, punctuation, stop words, stemming, synonyms
                  changing it invalidates every existing posting, so it forces a reindex
segments          immutable mini-indexes; a segment is an SSTable, a merge is compaction
                  tiered = low write amp, more segments · levelled = the reverse
force-merge       read-only indexes only; makes segments too big to ever merge again,
                  so their deleted docs are never reclaimed
deletes           live-docs bitmap masks immediately; a merge reclaims and un-skews stats
lifecycle         translog fsync = DURABLE · refresh ~1s = SEARCHABLE · commit = ON DISK
                  "near real time" is the refresh interval, not the commit
BM25              IDF · saturating TF (k1=1.2) · length norm (b=0.75)
                  TF at f=1,2,5,20,inf -> 1.00, 1.38, 1.77, 2.08, 2.20
                  length factor 0.625 at half avg, 1.75 at twice avg
                  IDF: n=200k of 100M -> 6.21 · the at n=90M -> 0.11 · ~59x
query path        analyse -> term lookup -> filters as bitsets -> BMW over BM25 -> top-k -> fetch
intersection      drive off the shortest list, advance the rest with next-GEQ
pruning           per-term and per-block score bounds; skip anything below threshold θ
                  θ rises as the heap fills, so the query speeds up; exact top-k
                  conflicts with exact total hit counts
phrases           doc intersection, then positional: pos(t2) = pos(t1) + 1; slop relaxes it
                  positions are per-field; shingles turn hot phrases into one term
filters           membership, not relevance: cached per-segment Roaring bitsets, never scored
                  cache tenant/status/language; never per-user or unique
doc-values        the forward column (doc -> value) for sort, facets, range filters
hybrid            BM25 or SPLADE (sparse, reuses this index) + HNSW (dense)
                  fuse with RRF, 1/(60+rank), because the scales do not compare
                  cross-encoder reranks the top ~100; +10-25% accuracy, shortlist only
HNSW              M = memory/recall · efConstruction = build · efSearch = query recall dial
filtered ANN      pre-filter disconnects the graph · post-filter returns < k · native is the fix
sharding          by document (standard, query fans out) not by term (write fanout, hot terms)
                  target tens of GB per shard; request k + margin per shard
shard-local IDF   N and n(qi) are per shard, so scores do not compare and replicas reorder
                  dfs_query_then_fetch buys global stats for one round trip
freshness         four budgets, not one: add · update · delete · revoke
                  revoke and delete should be tighter than add
rebuild           background build -> validate -> alias flip -> retire; the escape hatch for
                  analyzer changes, schema changes, corruption, embedding-model upgrades
dual writes       the handoff that loses documents; replace with outbox or CDC and an offset
```

## 19. Related Notes

- [Data Structures for Scale](00-overview.md): where the inverted index sits among the other specialised structures.
- [LSM Trees](../04-storage/04-lsm-trees.md): segments are SSTables and merges are compaction, including the tiered-against-levelled choice in section 6.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) for the durability mechanism behind the translog.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md) for page reads and caching.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): the scatter-gather, hot-shard and salting mechanics section 13 applies to search.
- [Bloom Filters](01-bloom-filters.md): the same move of trading exactness for a structure that fits in memory, and the Roaring bitmaps section 11 caches filters with.

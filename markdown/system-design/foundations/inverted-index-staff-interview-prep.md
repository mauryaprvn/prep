# Inverted Index Staff Interview Prep

Audience: staff-level system design interviews
Curriculum node: F12, Inverted index and trie
Goal: understand inverted indexes as production search infrastructure, not just a hashmap trick.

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

The unspoken truth: many interview answers fail because they describe the inverted index as if it were the database. A staff-level answer says, "Documents are the source of truth. The index is a query-optimized projection. Now let's design the write path, freshness contract, query path, and rebuild story around that fact."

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

Each number is a document ID. The list for `redis` says, "only documents 17 and 42 are candidates for queries involving redis." That word candidates is important. The posting list narrows the search space; it does not by itself prove the final ranking, permissions, freshness, or business correctness.

The reason posting lists are usually sorted is that multi-term queries become list operations. If a user searches for:

```text
redis failover
```

the query engine can fetch two lists:

```text
redis    -> [17, 42]
failover -> [17]
```

Then it intersects them:

```text
[17, 42] ∩ [17] = [17]
```

With sorted doc IDs, intersection can be done by walking both lists from left to right. If one pointer is behind, advance it. If both point to the same doc ID, emit a match. That is much cheaper than opening every document and checking whether the words appear.

Real posting lists store more than document IDs:

| Payload | Why it exists |
| --- | --- |
| `docID` | candidate document identity |
| term frequency | ranking signal: how often the term appears |
| positions | phrase queries like `"redis failover"` |
| field marker | boost title matches above body matches |
| offsets | highlight matching text snippets |

That payload is where the index stops being a toy map. A search engine is not merely answering "does this document contain this word?" It is preparing enough evidence for phrase matching, scoring, filtering, highlighting, and pagination without rereading the full document for every query.

The staff-level phrasing:

```text
The inverted index gives me candidate generation. Ranking and filtering consume
the posting metadata, but the first win is reducing the query from a document scan
to a small number of sorted-list operations.
```

The next design question is how those posting lists are created. That takes us from the read shape to the indexing pipeline.

---

## Beat 3: From Document To Tokens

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

Those emitted records are later grouped by term to form posting lists. The term dictionary points to each list, and the list contains the evidence needed to answer queries.

The unspoken truth: tokenization is not a neutral preprocessing step. It encodes product semantics. If you tokenize `C++` into `c`, or split `us-east-1` into `us`, `east`, and `1`, your search system may look correct in architecture diagrams and still fail users in the exact domain they care about.

Staff-level phrasing:

```text
The analyzer is part of the product contract. I would define analyzers per field,
because titles, free text, identifiers, tags, and tenant filters need different
normalization rules.
```

Once documents become postings, the system question changes again: how do these postings move from write traffic into queryable index segments without making writes slow or search stale forever?

---

## Beat 4: Segments And Merges

A production search engine usually does not update one giant posting list for every document write. That would make common terms painful. Imagine appending to the posting list for `the`, `error`, `redis`, or `iphone` while queries are reading the same list.

Instead, the index is commonly organized as immutable segments:

```text
incoming documents
   -> analyze into postings
   -> buffer postings in memory
   -> flush a small searchable segment
   -> query across many segments
   -> merge segments in the background
```

A segment is a self-contained mini-index. It has its own term dictionary, posting lists, stored metadata, and local document IDs. Once written, it is not changed in place.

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

Immutability buys several things at once. Readers can search a stable snapshot. Posting lists can be sorted, compressed, and memory-mapped efficiently. Writers avoid locking hot posting lists. Recovery becomes easier because new segments can be published atomically: either a segment is visible to queries or it is not.

The cost is segment sprawl. If every small batch becomes a segment, queries must fan out across too many mini-indexes. That increases file handles, memory overhead, cache misses, and per-query coordination. Background merges solve this by compacting many small segments into fewer larger segments.

```text
small segments:
S1 + S2 + S3 + S4

background merge:
S_big
```

Deletes and updates fit the same model. An update is usually treated as "delete old version, add new version." The old document may remain physically present inside an immutable segment, but a delete marker or live-docs bitmap hides it from search results. A later merge drops the deleted version for real.

That gives you the core write shape:

```text
add is fast:     write a new segment
delete is lazy:  mark old docs invisible
cleanup is slow: merge later
```

The unspoken truth: when someone says "we update the inverted index," ask what they mutate. If their answer implies rewriting large posting lists synchronously on every write, the design is probably hand-wavy. A stronger answer separates near-real-time segment publication from slower compaction.

Staff-level phrasing:

```text
I would treat the index as a collection of immutable segments. Writes create new
segments, queries search across visible segments, deletes are masked first, and
background merges reclaim space and reduce query fanout.
```

One more boundary matters: a segment is not a shard. A shard is a partition of the index assigned to a machine or replica set. Each shard may contain many segments internally. Mixing those two terms is a small mistake that often reveals a large gap.

---

## Beat 5: Query Execution Walkthrough

Now follow one query through the index:

```text
redis failover
```

The query path starts by running the query text through a search analyzer. This should usually match the document analyzer closely enough that users and documents speak the same term language.

```text
raw query:
"redis failover"

analyzed query:
["redis", "failover"]
```

Then the query engine looks up each term in the term dictionary for every visible segment:

```text
segment A:
redis    -> [17, 42, 88]
failover -> [17, 88]

segment B:
redis    -> [5, 9]
failover -> [9]
```

For an `AND` query, each segment can intersect its local posting lists:

```text
segment A:
[17, 42, 88] ∩ [17, 88] = [17, 88]

segment B:
[5, 9] ∩ [9] = [9]
```

At this point, the engine has candidates, not final results:

```text
candidates: [17, 88, 9]
```

The next steps refine those candidates. Filters remove documents the user should not see or did not ask for. A tenant filter might require `tenantID = acme`. A time filter might require `created_at >= last_30_days`. A permissions filter might remove private documents. These filters are not decoration; in multi-tenant search they are part of correctness.

Then scoring orders the survivors. A simple scoring function may consider term frequency, inverse document frequency, field boosts, phrase proximity, freshness, popularity, or domain-specific business signals. A title match for `redis failover` may outrank a body-only match. A recent incident document may outrank an old tutorial if the product is log search.

```text
candidate -> evidence -> score
17        -> title match + phrase proximity + recent -> 12.8
88        -> body match  + term frequency            ->  7.4
9         -> body match  + older document            ->  4.1
```

Finally, the query engine returns top-K results, often with snippets or highlighted offsets:

```text
top 10 docs -> fetch display fields -> render results
```

The display fetch may go back to a document store or a stored-fields area of the index. The index should carry enough metadata to rank and highlight efficiently, but the product source of truth still owns the full document state.

Staff-level phrasing:

```text
The inverted index is the candidate generator. The query engine analyzes the query,
loads posting lists from visible segments, combines them, applies correctness filters,
scores the remaining candidates, and returns top-K with display data.
```

The unspoken truth: a search box is not just "term lookup." Once permissions, freshness, ranking, and pagination are involved, the design has multiple correctness contracts. The inverted index makes retrieval fast, but it does not automatically make the product answer right.

---

## Beat 6: The Freshness Contract

Because the inverted index is derived from the document store, every write creates a timing question:

```text
When should this document become searchable?
```

There is no universal answer. The right contract depends on the product.

| Product shape | Likely freshness expectation |
| --- | --- |
| user edits a profile | read-your-writes may matter |
| public web search | minutes of lag may be acceptable |
| log search during an incident | seconds matter |
| marketplace inventory | stale deletes can sell unavailable items |
| permissioned documents | stale grants and stale revokes have different risk |

That last row is the sharp one. A stale permission grant may hide a newly allowed document, which is annoying. A stale permission revoke may expose a document after access was removed, which can be a security issue. Freshness is not only a UX property.

A common write path is async:

```text
write document store
   -> emit change event
   -> indexing workers analyze document
   -> flush or refresh queryable segment
   -> search starts seeing the change
```

This keeps the user-facing write path fast and resilient. If the indexer is slow, the document store can still accept writes. The cost is lag.

```text
document committed at T0
change event consumed at T1
segment visible at T2
query can find document at T3

indexing lag = T3 - T0
```

If the product needs read-your-writes, you have choices. You can synchronously index on the write path, but that increases write latency and couples document availability to search availability. You can route the author's next search through a real-time buffer plus the normal index. You can show the newly created document from the source of truth in the UI while search catches up. Each choice has a cost.

Deletes deserve a separate contract:

```text
add lag:    how long before a new document appears?
update lag: how long before edits affect search and ranking?
delete lag: how long before removed content disappears?
revoke lag: how long before permission changes are enforced?
```

For many systems, delete and revoke lag should be tighter than add lag. It is usually better for search to briefly miss a new document than to show a document that should no longer be visible.

Staff-level phrasing:

```text
I would not just say "eventually consistent." I would define separate freshness
budgets for creates, updates, deletes, and permission changes, then design the
indexing path and fallback behavior around those budgets.
```

The unspoken truth: "near real time" is not a design. It is a marketing phrase until you attach a number, an SLO, a metric, and a failure behavior.

---

## Beat 7: Shards And Replicas

Once the index no longer fits comfortably on one machine, you partition it into shards. A shard owns a subset of the documents and the inverted index entries derived from those documents.

```text
shard 0: docs 0..9M
shard 1: docs 10M..19M
shard 2: docs 20M..29M
```

Inside each shard, the storage engine may still have many immutable segments. The shard is the distributed ownership boundary. The segment is the local storage and compaction boundary.

![Segment versus shard](assets/inverted-index-staff-interview-prep/segment-vs-shard.svg)

Most search systems shard by document, not by term. If doc `42` belongs to shard 1, then all postings generated from doc `42` live on shard 1.

```text
doc 42:
terms = ["redis", "cache", "eviction"]

shard 1 stores:
redis    -> [..., 42, ...]
cache    -> [..., 42, ...]
eviction -> [..., 42, ...]
```

Document sharding keeps indexing simple because one document update touches one shard. The tradeoff appears at query time: a query may need to ask every shard for its local top results.

```text
client query: "redis failover"
        |
        v
query coordinator
   |          |          |
   v          v          v
shard 0    shard 1    shard 2
top 10     top 10     top 10
   \          |          /
        merge global top 10
```

![Scatter-gather query execution](assets/inverted-index-staff-interview-prep/query-scatter-gather.svg)

This is scatter-gather. The coordinator scatters the query to shards, each shard searches its local index, and the coordinator gathers partial results into one global top-K.

Replicas add availability and read scale:

```text
shard 0 primary -> shard 0 replica A
                -> shard 0 replica B
```

For each query, the coordinator usually sends the shard request to one healthy replica per shard. If a replica is slow, the coordinator may hedge by asking another replica. If a shard is unavailable, the system must decide whether to fail the query, return partial results, or degrade with a warning. That choice is product-specific.

The main distributed risks are easy to name and hard to solve:

| Risk | Why it matters |
| --- | --- |
| hot shard | one tenant, term family, or time range overloads a partition |
| slow shard | global latency becomes the slowest shard's latency |
| replica skew | replicas have different refresh points or segment states |
| fanout cost | every query consumes CPU across many shards |
| global ranking | local top-K from each shard may miss globally relevant documents if K is too small |

The unspoken truth: sharding does not make search free. It often makes the median query parallel and the tail query more fragile. A staff-level answer names the coordinator, fanout, timeout policy, partial-result behavior, and replica selection strategy.

Staff-level phrasing:

```text
I would shard by document so writes route to one shard. Queries scatter to one
replica per shard, each shard returns local top-K, and the coordinator merges a
global top-K under a timeout budget. I would separately handle hot shards, replica
lag, and partial results because those determine the user-visible behavior.
```

---

## Beat 8: Deletes, Rebuilds, And Backfills

The reason Beat 1 mattered is that recovery depends on it. If the document store is the source of truth, the index can be rebuilt. If the index is treated as the only truth, every indexing bug becomes a data-loss incident.

Deletes are the simplest example. In an immutable-segment design, deleting a document usually means recording that the document is no longer live:

```text
delete doc 42
   -> write delete marker or live-docs bitmap update
   -> queries filter doc 42 out
   -> later merge drops doc 42 physically
```

That makes deletes fast, but it creates operational debt. Too many deleted documents waste disk and CPU because queries still step around dead entries until compaction catches up. A merge is not just a space optimization; it is part of keeping query cost healthy.

Rebuilds are the escape hatch for bigger changes:

```text
source-of-truth documents
   -> new analyzer or schema
   -> build new index version in the background
   -> validate counts and sample queries
   -> switch reads to the new index
   -> retire the old index
```

You need this when tokenization changes, field boosts change, a new language analyzer is introduced, stored fields are added, or the old index is suspected to be corrupt. Some changes can be applied incrementally to new writes. Analyzer changes usually need a full reindex because old postings were produced under old rules.

Backfills handle missing or delayed work. Suppose the indexing pipeline was down for an hour. The repair path should not be "hope the queue still has everything." A stronger design can replay change events from a durable log or scan the source-of-truth store by version, timestamp, or primary key range.

```text
repair options:
replay change log from offset X
scan documents updated after T
rebuild shard from source of truth
compare index version against document version
```

The common trap is dual writes:

```text
write document store
write search index
```

If the document write succeeds and the index write fails, the systems diverge. If the index write succeeds and the document write fails, search can expose a document that does not exist. You can add retries, but retries alone do not define correctness. A durable change event, outbox pattern, or log-based pipeline gives you a recoverable handoff.

Staff-level phrasing:

```text
I would avoid treating index writes as an untracked side effect. The source-of-truth
write should produce a durable change record. Indexers consume that record, publish
new segments, and expose version or lag metrics so we can backfill, replay, or rebuild.
```

The unspoken truth: every search system eventually needs to rebuild. If the design has no safe reindex path, it has no safe path for analyzer fixes, schema changes, corruption recovery, or ranking experiments.

---

## Beat 9: Trie And Autocomplete

F12 pairs inverted indexes with tries because both answer lookup questions over text, but they are not the same tool.

```text
inverted index:
term -> documents containing that term

trie:
prefix -> terms that start with that prefix
```

![Trie versus inverted index](assets/inverted-index-staff-interview-prep/trie-vs-inverted-index.svg)

The invariant of a trie is simple: each path from the root spells a prefix. If a user types `red`, the system walks three edges:

```text
root
  r
   e
    d
```

The node for `red` represents all terms under that prefix:

```text
red
  redis
  redshift
  reduce
  redundancy
```

That is why tries fit autocomplete. The user has not searched for a full term yet. They have given a prefix, and the product wants likely completions.

A common search stack uses both structures:

```text
user types "red"
   -> trie / FST suggests ["redis", "redshift", "redis cluster"]
   -> user chooses or submits "redis"
   -> inverted index finds documents for term "redis"
```

The trie often lives in or near the term dictionary. In production systems, it may be stored as a compressed trie or finite-state transducer rather than a pointer-heavy interview trie. The goal is the same: compactly encode a sorted vocabulary so prefix lookup is fast and memory-efficient.

Autocomplete has a different payload than full-text search:

| Structure | Key question | Typical payload |
| --- | --- | --- |
| trie / FST | what terms start with this prefix? | top completions, popularity, type, language, entity ID |
| inverted index | what documents contain this term? | doc IDs, positions, term frequency, field markers |

This difference matters because suggestion ranking is often driven by behavior, not just text. If many users search for `redis cluster`, that phrase may be suggested before `redis cache`, even if both share the same prefix. For product search, autocomplete may suggest categories, brands, entities, or corrected queries, not just raw tokens from documents.

The design choice is where to store top-K suggestions:

```text
option A:
walk to prefix node
DFS subtree
rank completions at query time

option B:
store precomputed top-K completions at each prefix node
return suggestions directly
```

Option A is simple but can be too slow for popular prefixes like `a`, `re`, or `new`. Option B is fast at read time but increases memory and update complexity. Most high-QPS autocomplete systems pay the write/build cost to make reads predictable.

The unspoken truth: autocomplete is not "just use a trie." A raw trie gives you prefix matching. It does not automatically solve ranking, typo tolerance, personalization, abuse filtering, language segmentation, or freshness of trending queries.

Staff-level phrasing:

```text
I would use the trie or FST for prefix-to-suggestion lookup, and the inverted index
for term-to-document lookup. Autocomplete returns likely queries or entities; search
execution returns ranked documents. They can share analyzers and vocabulary, but they
serve different access patterns.
```

---

## Beat 10: Interview Answer Skeleton

When an interviewer asks you to design search, do not start with "use Elasticsearch." Start with the contract.

```text
The document store is the source of truth. The inverted index is a derived,
query-optimized view that maps analyzed terms to posting lists of matching documents.
```

Then walk the design in this order:

| Step | What to say | Why it matters |
| --- | --- | --- |
| clarify | query types, data size, write rate, freshness, permissions, ranking needs | changes the design more than the storage engine choice |
| source of truth | documents live in the product store; index can be rebuilt | prevents treating search as the database |
| write path | document write emits durable change event; indexers analyze fields and publish segments | avoids unsafe dual writes |
| index shape | term dictionary points to posting lists with doc IDs, positions, fields, and frequencies | explains why queries avoid scans |
| read path | analyze query, fetch postings, intersect/union, filter, score, return top-K | separates candidate generation from final ranking |
| scaling | shard by document, query through coordinator, use replicas for read scale and availability | names scatter-gather and tail latency |
| freshness | define budgets for create, update, delete, and permission changes | replaces vague "eventual consistency" with a user-visible contract |
| operations | tombstones, merges, backfills, replay, full rebuilds, index versioning | proves the system can evolve and recover |

A compact interview narrative:

```text
I would store documents in the product source of truth and build search as a derived
index. Writes produce durable change events. Index workers analyze fields using
field-specific analyzers, emit postings, and publish immutable segments. A query is
analyzed the same way, then routed through a coordinator to one replica per shard.
Each shard reads visible segments, combines posting lists, applies filters such as
tenant and permissions, scores candidates, and returns local top-K. The coordinator
merges global top-K under a timeout budget.

The main contracts are freshness, permission safety, ranking quality, and recovery.
I would define separate lag budgets for creates, updates, deletes, and permission
revokes. Deletes are masked quickly and physically removed during merges. If the
index falls behind or an analyzer changes, we can replay from the durable log or
rebuild from the document store into a new index version and switch reads after
validation.
```

Use this tradeoff sentence when you need to sound senior:

```text
The inverted index makes candidate retrieval fast, but it introduces derived-data
problems: freshness lag, rebuild cost, shard fanout, ranking drift, and permission
correctness. Those are the real system design tradeoffs.
```

The unspoken truth: the data structure alone is never the staff-level answer. The staff-level answer is the data structure plus the contracts that keep it honest under writes, failures, growth, and product-specific semantics.

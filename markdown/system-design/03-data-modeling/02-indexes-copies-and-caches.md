# Indexes, Copies, and Caches

Your `messages` table is keyed `(channel_id, ts, message_id)`, so the channel view is one partition read and a walk of 50 adjacent rows. Then support asks for a screen that lists everything one user has posted, across every channel they belong to.

That query supplies `user_id` and nothing else. The key you chose cannot serve it, so the store does the only thing left and asks every partition. You can fix it by storing the same messages a second time, ordered by `user_id` instead. That second copy is a secondary index, and it is also a materialized view, a denormalized column and a cache entry, which are four names for one decision: keep another copy of a fact somewhere it is cheaper to read.

Every copy answers a read faster and charges for it on every write, and every copy can disagree with the original. This note is about the three kinds of copy, what each one costs per write, how far behind each one can fall, and what has to exist before you create one.

## 1. A secondary index is a projection of the table

Start with the name people already use. A **secondary index** is a copy of the table's data ordered for a different access pattern. It is derived, which has two consequences worth stating before any mechanism: it can be rebuilt from the base table, and it is never the authority on anything.

Where that copy lives is the first real decision, and it has two answers.

A **local secondary index** stays in the same partition as the rows it indexes. Adding one to the `messages` table gives every partition its own small index over its own rows. A query that supplies `channel_id` uses it and reads one partition. A query that supplies only `user_id` still has to visit every partition, because each partition can only answer for the rows it holds. *Designing Data-Intensive Applications* calls this partitioning a secondary index **by document**.

A **global secondary index** is partitioned by its own key, independently of the base table. An index on `user_id` puts all of one user's entries in one place, so the cross-channel query becomes a single-partition read. The cost moves to the write side: one base-table write can now touch an index entry on a different partition, which is a second write to a different node. DDIA calls this partitioning **by term**.

| Index kind | Where it lives | Query scope | What it costs |
|---|---|---|---|
| Local (DynamoDB LSI, document-partitioned) | same partition as the base rows | one partition | updated with the base row; DynamoDB LSIs can be read strongly consistent |
| Global (DynamoDB GSI, term-partitioned) | partitioned by its own key | across partitions | extra storage and write capacity; in DynamoDB, updated asynchronously |
| Covering | another index plus extra columns | avoids reading the base row | faster reads, more storage |
| Inverted | term to list of documents | full-text search | usually built asynchronously, in a separate engine |
| Partial / filtered | only rows matching a predicate | selective queries | small when the predicate is selective |

The word "index" covers two quite different objects, and confusing them produces real bugs. A Postgres index is a B-tree on the same node, updated inside the same transaction as the row, so a committed row is always visible through its indexes. A DynamoDB GSI is a separate copy with its own partitions, updated after the fact, so a committed item is visible through the base table before it is visible through the index.

> [!IMPORTANT]
> DynamoDB updates GSIs asynchronously. AWS documents that changes normally propagate within a fraction of a second and may take longer, and GSIs support only eventually consistent reads. If an access pattern has to read its own write, read the base table.

Postgres, MySQL, Spanner and CockroachDB update secondary indexes in the same transaction as the row, so that particular surprise does not exist there. Knowing which kind you have decides whether "read your own write" is free or impossible.

## 2. What an index costs on every write

The read-side benefit of an index is easy to see in a query plan. The write-side cost is invisible until you count it, so count it.

An insert writes the row plus one entry per index. Five secondary indexes make an insert six writes. An update is worse, because changing an indexed column means removing the old entry and adding a new one, so in the worst case an update touches `1 + 2 × 5 = 11` entries:

```text
insert, 5 secondary indexes          1 row + 5 index entries        =  6 writes
update changing all 5 indexed cols   1 row + 5 deletes + 5 inserts  = 11 entry changes
DynamoDB GSI key attribute change    2 index writes (delete + put)
```

Postgres softens the common case with heap-only tuples: an update that changes no indexed column and fits on the same page writes a new row version and no index entries at all. Change one indexed column and that optimization is gone, so every index on the table pays, which is a good reason not to index a column that your write path updates constantly.

Three more costs belong in the same count.

**Building the index is an operation, not a statement.** In Postgres, `CREATE INDEX CONCURRENTLY` builds without blocking writes, at the price of two table scans and a wait for older transactions to finish. If it fails it leaves an `INVALID` index that queries ignore and writes still maintain, so you drop it and retry rather than leaving it there. A DynamoDB GSI added to an existing table is backfilled by the service. A projection in a different store, such as a search index, needs the full dual-write and backfill sequence from [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md).

**An under-provisioned index can throttle the table it indexes.** AWS documents that a DynamoDB table write succeeds only when the table and all of its GSIs have enough write capacity, so a GSI starved of capacity rejects writes to the base table. Provision each GSI's write capacity at least equal to the table's.

**Some index choices cap how much data a key can hold.** A DynamoDB table with a local secondary index limits each partition key value to 10 GB across the table and its LSIs, and writes past that fail with `ItemCollectionSizeLimitExceededException`. LSIs also have to be declared when the table is created. If an item collection can grow without a bound you can state, use a GSI.

> [!IMPORTANT]
> Every index serves a listed access pattern or it gets dropped. An index added to be safe is charged to every write, forever, and the next person to read the schema cannot tell what it was for.

## 3. When the ordered copy is the wrong shape

Both index kinds so far keep values in sorted order, which is what makes range reads and prefix scans cheap. That shape answers "which rows have this value" and cannot answer "which documents contain this word", because a message body is not a value you can sort by.

An **inverted index** maps each token in a body of text to the documents containing it, and answers a multi-word query by intersecting lists:

```text
"laptop"  -> [doc_42, doc_88, doc_103]
"red"     -> [doc_42, doc_91]
query "red laptop" -> intersect -> [doc_42]
```

Postgres has one built in: a GIN index on a `tsvector` column supports full-text search, and inside the primary database it is enough for moderate search. Move to a dedicated engine when you need relevance tuning, language analyzers, facets over large result sets, or simply to keep search load off the primary database. When you do, the search index is a projection of the source of truth, kept current by change events, and never the only copy, for the reason [Access Patterns and Keys](01-access-patterns-and-keys.md) gives: a mapping change that requires a reindex needs something to reindex from. See [Inverted Index](../09-specialized-structures/03-inverted-index.md).

Index types, column order and how the planner chooses between them are a topic of their own; see [Index Fundamentals](07-index-fundamentals.md).

## 4. Copying a fact next to the read

An index is a copy the database maintains for you. The next kind is a copy you maintain yourself, and the difference in who maintains it is the whole of the difficulty.

**Denormalization** stores a copy of a fact next to a read that needs it, so the read skips a join or a second lookup. It takes a few recognizable forms. An embedded display field, where a `comment` row carries `author_name` and `author_avatar_url` so a comment list renders without touching `users`. A materialized view such as `user_stats(user_id, post_count, follower_count)`, maintained by a stream consumer, which turns an aggregate into one row. A precomputed timeline such as `home_feed(viewer_id, post_id, score)`. A read model, where an order-summary table shaped for the list page sits beside the order entity the write path uses. And a reverse-direction copy, where `following` and `followers` store one edge twice so each direction is one partition read.

Each copy has three costs, and a design that does not state all three is not finished.

**Staleness, as a number.** When an author renames themselves, every copied `comment.author_name` is wrong until something fixes it. Say how long that window is and decide whether the UI may show the old value during it. "Eventually consistent" is not an answer to this question.

**A repair path.** Every copy needs a route back to the source value: an event-driven update where the source write emits an event and a consumer updates the copies, a scheduled reconciliation job that recomputes the copy and reports mismatches, or both. A copy with no repair path is a bug that has not been reported yet, because nothing in the system will ever notice that it drifted.

**Exactly one writer.** If request code writes both `users.name` and `comments.author_name`, a crash between the two leaves them different and nothing can say which is right. Only the source of truth is written by request code. Copies are written only by the consumer of the source's change events, which is also what makes the repair path possible: one writer can be replayed, two writers cannot.

Normalize when updates are frequent, reads are rare, the copies must always agree, or storage dominates the cost. Denormalize when reads dominate, bounded staleness is acceptable, and the join sits on the hot path. Then write the conclusion as one sentence: "`users` is the source of truth for the name; `comments.author_name` is updated by a consumer of `user_updated` events, and a daily job reconciles mismatches."

Getting the write and its change event out together, without losing either, is the transactional outbox or change data capture; see [Messaging and Streams](../08-async/01-messaging-and-streams.md). For what goes wrong with derived copies and how to repair them, see [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md). For the normal forms these copies deliberately break, see [Denormalization](06-denormalization.md).

## 5. Moving the work to write time, and the point where that stops working

The most aggressive form of copying is computing the whole answer before anyone asks for it. A home timeline is the standard case, and it is worth working through because the arithmetic decides the architecture.

Under **fan-out on write**, each new post is written into each follower's timeline at post time. A read is then one key lookup of an already-ordered list, which is as cheap as a read gets. Under **fan-out on read**, a post is written once to the author's own timeline, and a reader's timeline is assembled at read time by merging the recent posts of everyone they follow.

![Fan-out on write and fan-out on read for a home timeline](assets/indexes-copies-and-caches/06-fanout-write-vs-read.svg)

The choice is decided by the follower count, and by nothing else:

```text
author with 500 followers:            500 timeline writes per post
author with 100,000,000 followers:    100,000,000 timeline writes per post
```

For the first author, fan-out on write is obviously right: 500 small writes once, in exchange for a single-lookup read for 500 people. For the second, the same code writes 100 million rows for one post, and a celebrity posting four times an hour becomes the dominant write load of the entire system.

So real systems run both and switch between them on a threshold. Authors below it are fanned out on write. Authors above it keep their posts in their own timeline only, and the timeline builder merges those few high-follower accounts in at read time. The threshold, often somewhere around ten thousand followers, is a setting tuned from your write budget and your read latency budget, not a published constant.

Count the full write budget for one post before committing to the design, because the timeline writes are not the only ones:

```text
1 post row + ~500 follower timelines + 1 search document + 1 log entry  ≈  503 writes
```

That number, not the elegance of the model, is what tells you whether the design survives its own traffic. For the whole design, see [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md).

## 6. The copy that is allowed to disappear

Indexes and denormalized columns are durable copies. A cache is the third kind: a fast copy of source-of-truth data, addressed by key, that may lose any entry at any time. Entries can be stale, evicted or wiped, and the design has to be correct when all three happen at once.

Start with the key, because the key convention determines whether you can ever clean up:

```text
object:<entity>:v<version>:<id>        user:v3:123
list:<scope>:<query-signature>         feed:user:123:p1
neg:<entity>:<id>                      neg:user:99999          (negative cache: "not found")
tenant:<tenant_id>:<rest>              tenant:acme:user:v3:123
```

Three parts earn their place. The entity type lets you find and clear a whole class of entries. The schema version means a deploy that changes the cached value's shape simply stops reading the old entries, which then expire on their own, with no flush and no risk of deserializing last week's shape. The scope, usually the tenant, prevents the worst bug in this note: a key without a tenant can serve one customer's data to another.

Before adding a cache, answer six questions, in writing. What is cached: a row, a list, or a computed aggregate? Who writes it: a miss handler, the write path, or a background builder? Who invalidates it: a TTL, an explicit delete on a write event, or a version bump? How stale can it be, as a number of seconds? What happens on a miss, at what latency, and what happens when many requests miss at once? And what happens when the cache is down: does the database have the capacity for the full read load, or does the service shed load deliberately?

The last question is the one teams skip, and it is the one that turns a cache outage into an outage.

| Strategy | How it works | What it costs |
|---|---|---|
| Cache-aside | the application reads the cache, and on a miss reads the database and sets the cache | the default. A delete-then-stale-set race can put an old value back; use short TTLs or versioned values |
| Read-through | the cache library or proxy loads from the database on a miss | same behaviour as cache-aside, with the loading moved out of application code |
| Write-through | each write updates the database and the cache | keeps written keys warm. The two writes are not atomic, so a failed cache write leaves a stale entry until the TTL |
| Write-behind | the write goes to the cache and the database is updated asynchronously | fast writes, and acknowledged writes are lost if the cache node fails before the flush |
| Stale-while-revalidate | serve the stale value and refresh in the background | good for hot data with loose freshness needs |

Cache-aside is the right default for most services. Reach past it only when you can name which of its properties you need to change.

### The stampede, and the two caches that prevent it

A hot key expires. Ten thousand concurrent requests miss at the same instant, every one of them queries the database, and every one of them rebuilds the same value.

![A stampede on one hot key, and the three mitigations](assets/indexes-copies-and-caches/07-cache-stampede.svg)

The three mitigations in the figure attack different parts of that sentence, which is why they are not alternatives. **Singleflight**, also called request coalescing, allows one rebuild per key at a time and makes the other requests wait for its result, which bounds the database load from a single hot key. **A soft TTL with background refresh** refreshes a popular entry before it expires while the old value is still being served, so no reader waits for the rebuild at all. **TTL jitter** adds a random offset to each entry's TTL, which spreads a synchronized expiry: 10,000 keys set together with a fixed TTL expire together, while the same keys with jitter over a 5-minute window expire at about 33 per second. Jitter does nothing for one hot key, and singleflight does nothing for ten thousand keys expiring at once, so systems with both problems need both.

**Negative caching** is the other half. Where requests for missing IDs are common, from scrapers or broken clients, cache the "not found" result under a short TTL, or every one of those requests reaches the database. The trap is the other direction: delete the negative entry when the row is finally created, or the new row stays invisible until the TTL expires.

For placement, invalidation and CDNs in depth, see [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md).

<details><summary>Check yourself: you add a GSI on <code>user_id</code> to the messages table so the cross-channel list is one read. The team reports that a message a user just sent is sometimes missing from that list. What is happening, and what are the options?</summary>
The GSI is updated asynchronously (section 1), so the base table has the item before the index does. The list is a read of the index, and a read-your-writes requirement cannot be met there. Options, in order of preference: read the base table for the sender's own view right after a write; show the just-written message from the client's own state and let the index catch up; or accept the gap and state the staleness bound in the API contract. Adding capacity does not fix it, because the delay is in propagation and not in throughput.</details>

<details><summary>Check yourself: a comment list shows a stale author name for an hour after a rename. Three people propose a fix: a shorter TTL, writing <code>comments.author_name</code> from the rename endpoint, and a nightly reconciliation job. Which do you take?</summary>
The second one is the trap: it makes request code a second writer of a copy (section 4), so a crash between the two writes leaves a permanent disagreement with nothing to repair it. Take the event-driven update as the primary mechanism, with the reconciliation job as the backstop that measures drift. A shorter TTL only applies if the copy is a cache entry; for a denormalized column there is no TTL to shorten.</details>

## Incidents

### Writes to a table are throttled while most of its capacity is idle

Signal: throttled writes on the base table, total consumed write capacity well below what is provisioned, one index hot.

<details><summary>Cause and fix</summary>A DynamoDB GSI with too little write capacity rejects the base-table write, because a write succeeds only when the table and all of its GSIs can absorb it (section 2). Raise the GSI's write capacity to at least the table's, and check whether the GSI's own partition key is skewed, since a hot index partition produces the same symptom.</details>

### A read-your-writes test fails only against one query path

Signal: the item is present when read by primary key and missing when read through a secondary access path, for well under a second.

<details><summary>Cause and fix</summary>That path reads an asynchronously maintained index (section 1). Route reads that must see their own write to the base table, and state the index's staleness bound wherever the API promises freshness.</details>

### Denormalized fields drift and nobody notices for weeks

Signal: a reconciliation job, once written, reports a mismatch count that is large and has no obvious start date.

<details><summary>Cause and fix</summary>Either the copy was written by request code as well as by the consumer, so crashes left permanent disagreements, or the consumer has been failing silently. Section 4 is the rule being broken: one writer, plus a repair path. Add consumer lag and reconciliation mismatch count as alerting metrics, not as dashboards nobody opens.</details>

### The database collapses seconds after a cache deploy

Signal: a deploy or restart, then database QPS jumping by an order of magnitude and cache hit rate at zero.

<details><summary>Cause and fix</summary>A cold cache taking the full read load (section 6, question six). Either the database is provisioned for it or it is not, and this is the moment you find out. Warm the cache before shifting traffic, roll the cache fleet gradually, and make the version in the key the mechanism for shape changes so a deploy never requires a flush.</details>

### One popular item periodically spikes database load

Signal: database QPS spiking at a regular interval that matches a TTL, concentrated on one query.

<details><summary>Cause and fix</summary>A stampede on a single hot key (section 6). Jitter will not help, because the problem is one key rather than many expiring together. Add singleflight so only one rebuild runs, and a soft TTL with background refresh so readers never wait for it.</details>

## What this does not solve

**The queries an index serves.** An index is built for the predicates you listed, and it makes exactly those cheap. Every write maintains it either way, so a query nobody listed pays the write cost from section 2 and collects none of the benefit.

**The source of truth.** A copy is a second place a fact lives, and two places can disagree. The repair path from section 4 bounds how long they disagree for, so a copy without one is wrong at a rate nobody is measuring.

**The read load behind a cache.** A cache absorbs reads only for the keys it is currently holding. Cold or down, all of those reads arrive at the database, so the database is sized for the full read load or the service sheds load by design.

**Asynchronous index lag.** An asynchronously maintained index is written after the base table has already committed, so there is a window in which the two differ. The window is propagation delay rather than throughput. Capacity shortens it and never closes it, so a pattern that must read its own write reads the base table.

**Fail open or fail closed.** A cache miss should fail open to the database where capacity allows, and a search index should fail open to a plain listing. A uniqueness check backed by a unique constraint fails closed, and should: if you cannot confirm the invariant, reject the write.

## Interview Use

Bring this up as soon as you have proposed a second access pattern on an entity, because that is the moment a copy becomes necessary, and the cost of it is what the interviewer is waiting to hear.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What does that index cost? | One extra write per index per insert. | Counts the update case at up to two entries per index, names HOT updates as the exception in Postgres, and mentions that an under-provisioned GSI throttles the base table. |
| Is the index consistent with the table? | Says whether the store updates it synchronously. | Separates same-transaction indexes from asynchronous copies, and routes read-your-writes patterns to the base table instead of promising freshness it cannot deliver. |
| How do you keep the denormalized field correct? | A consumer of change events updates it. | Names all three costs: the staleness bound in seconds, the repair path, and the rule that only one writer touches the copy, then adds reconciliation mismatch count as the metric that proves it. |
| Fan-out on write or on read? | Picks one and explains the read cost. | Computes both write budgets, sets an explicit follower threshold, runs a hybrid, and names the celebrity author as the case that decides it. |
| What happens when the cache is down? | The database serves the reads. | States whether the database is provisioned for the full load, and if it is not, says which requests get shed and by what rule. |

Mistakes that cost points: adding an index without counting its write cost; promising read-your-writes through an asynchronous index; a denormalized field with two writers; fan-out on write with no threshold; and a cache with no answer for the cold-start question.

## Quick Reference

```text
three kinds of copy
  secondary index   maintained by the store, sorted for a different pattern
  denormalized copy maintained by you, next to a read
  cache entry       maintained by you, allowed to vanish at any moment

index placement
  local / by document   same partition; cross-partition query still fans out
  global / by term      own partitions; one base write may touch another node
  Postgres/MySQL/Spanner/CRDB: same transaction as the row
  DynamoDB GSI:                asynchronous, eventually consistent reads only

index write cost
  insert, 5 indexes                 6 writes
  update changing 5 indexed cols    up to 11 entry changes
  GSI key attribute change          2 index writes (delete + put)
  Postgres HOT: no index writes when no indexed column changes
  CREATE INDEX CONCURRENTLY: 2 scans, waits for old transactions, INVALID on failure
  LSI: 10 GB per partition key value, declared at table creation
  a GSI without write capacity throttles the BASE TABLE

every copy states three things
  staleness bound, in seconds
  repair path: events, reconciliation, or both
  exactly one writer, and it is never request code

fan-out
  on write   N timeline writes per post, read is one lookup
  on read    1 write, read merges followed authors
  hybrid with a follower threshold; tuned, not a published constant
  budget one post end to end: row + timelines + search doc + log entry

cache
  key: entity : schema version : scope : id
  cache-aside by default
  stampede: singleflight (one key) + soft TTL refresh + jitter (many keys)
  negative cache missing ids, and delete the entry when the row is created
  answer before you ship: what happens when the cache is empty?
```

## Related Notes

- [Access Patterns and Keys](01-access-patterns-and-keys.md): the keys these copies exist to work around.
- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md): the dual-write and backfill sequence that creates a copy safely, and deleting data from all of them.
- [Denormalization](06-denormalization.md): the normal forms these copies break, and the techniques ranked by maintenance cost.
- [Index Fundamentals](07-index-fundamentals.md): selectivity, the planner, and how an index is actually chosen.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): placement, invalidation and CDNs.
- [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md): what goes wrong with copies at scale.

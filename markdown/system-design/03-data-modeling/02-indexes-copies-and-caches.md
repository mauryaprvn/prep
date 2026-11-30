# Indexes, Copies, and Caches

The chat model serves channel history in order by `(channel_id, sent_at, message_id)`. Suppose messages now live on shards routed by channel. Support needs another operation: given a user ID, list the newest 50 posts that the caller is allowed to see, across channels. The request supplies no channel ID, so the channel layout gives it no direct route.

A secondary index gives the service a route to matching rows. A stored read model can also assemble the fields or compute the result ahead of time. A cache can serve a repeat request without reading either store. Compare the work each option saves with the updates, freshness, and recovery it requires.

## 1. A secondary index is a projection of the table

A **secondary index** is a lookup structure built from the base table. Its entries map indexed values to the rows that contain them and may hold additional fields. For the user-posts list, match the request’s user ID to `messages.sender_id` and use an index on `(sender_id, sent_at, message_id)`. The last two fields supply a stable order within one sender. If the entries omit the message body, use their base keys to load it.

On a single PostgreSQL database, one index can cover all messages. A B-tree fits the ordered list. With channel shards, a **shard-local index** holds entries only for rows on its own shard. The caller's user ID supplies no shard route, so the service asks each relevant shard for its newest matches and merges the results. Each local lookup can be fast while the combined request is slow.

A **globally routed secondary index** is organized by its own routing key. A user-routed index groups posts by the same user even when their base rows are on different channel shards. One user-scoped query can retrieve the index entries. The service may still need multiple storage requests to gather a page or fetch base fields. In DynamoDB, a local secondary index (LSI) shares the base partition key. A global secondary index (GSI) can use its own. [DynamoDB local secondary indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/LSI.html) · [DynamoDB global secondary indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html)

### Checking when the new index sees a commit

PostgreSQL maintains its indexes as part of the base write. A query reading a snapshot that includes the commit can find the row via the index. A snapshot taken before the commit or a read replica that has yet to apply it can still miss the row. DynamoDB updates GSIs asynchronously and serves only eventually consistent index reads. Even after a successful commit, a base read and a GSI query can return different results. [PostgreSQL transaction isolation](https://www.postgresql.org/docs/18/transaction-iso.html) · [DynamoDB GSI synchronization](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html#GSI.DataSync)

Suppose user 7 posts `m107` to channel 42. The service acknowledges the write and returns its base key, including channel and sort values. The existing channel-history requirement can use a read path that sees the commit. For the new cross-channel list, a base read by sender ID alone still lacks a channel route.

If the product only needs the sender's first page to include their recent acknowledged posts, query the user index and also fetch the known recent base keys using strongly consistent reads. Recheck current access, filter to the same query, merge by `(sent_at, message_id)`, and deduplicate by message ID before taking the first 50. Read more index candidates when access checks or filters leave too few results. The overlay needs the relevant acknowledged keys, supplied by the session or another record scoped to the sender. A client that refreshes from a new session needs a server-side record if the guarantee applies across sessions. Carry any promise that extends to later pages into the continuation design. For a complete fresh user-wide view, use a user-routed representation maintained in the same atomic write and read it through a path that observes the commit. Budget for any cross-partition coordination that atomic write requires.

## 2. What an index costs on every write

Count entries that actually change. For five secondary indexes where every index includes the row and stores one entry per row, an insert adds one base row and five index entries. In a simplified model that replaces the old entries immediately, changing all five indexed keys adds or removes ten index entries as well as modifying the base row. These are logical changes. Page writes, replication, and cleanup depend on the engine.

```text
insert matching five indexes     1 base addition + 5 index additions  =  6 changes
change keys in all five indexes  1 base update   + 10 index changes  = 11 changes
```

PostgreSQL writes a new row version on update and can defer removal of old index entries. A **heap-only tuple** (HOT) update reuses the existing ordinary index entries when the new version fits on the same table page and the update affects no columns referenced by those indexes. Summarizing indexes such as BRIN have different handling and can still need maintenance. [PostgreSQL 18 HOT](https://www.postgresql.org/docs/18/storage-hot.html)

DynamoDB charges an affected GSI for changes to its entries. A GSI key change for an indexed item can delete the old entry and add the new one. Items without the index key attributes stay outside a **sparse index**. For example, at 1,000 ordinary base inserts/s, if 10% populate a sparse GSI with entries of at most 1 KiB, budget roughly 100 index write units/s for those inserts before peak headroom. Add other changes that affect the index and check how they distribute across its keys. One busy index key range can throttle base writes even when the index and base table have spare total capacity. [DynamoDB GSI write capacity](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html#GSI.ThroughputConsiderations) · [DynamoDB GSI backpressure](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/gsi-throttling.html)

### Adding the index to existing data

Building an index introduces extra work before any read benefits. PostgreSQL's `CREATE INDEX CONCURRENTLY` lets ordinary writes continue while it scans twice and waits for relevant transactions. If it fails, inspect the invalid index. It may still add write overhead, so drop or rebuild it before retrying the rollout. DynamoDB backfills a new GSI in the service. Watch progress and base write throttling during the build, and route new queries to it once it is active. A DynamoDB LSI must be defined at table creation and imposes a 10 GB limit on each collection of items sharing one partition key, including the corresponding LSI entries. [PostgreSQL concurrent index builds](https://www.postgresql.org/docs/18/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY) · [DynamoDB online GSI operations](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.OnlineOps.html) · [DynamoDB LSI item collections](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/LSI.html)

Measure read savings and write overhead against a stated lookup or constraint. An index that enforces uniqueness can be necessary even if few queries read it.

## 3. When the ordered copy is the wrong shape

“List user 7's recent posts” compares stored IDs and times. “Find messages that contain both `deploy` and `failed`” needs to match words inside a body. Ordering entire message bodies does not group all documents containing a word. An **inverted index** normalizes the text into searchable terms and groups message IDs by term.

```text
deploy  → [m101, m103, m107]
failed  → [m103, m106]
both    → [m103]
```

The service can look up the short intersection, then load allowed matches. A PostgreSQL GIN index on a `tsvector` value, which stores normalized terms, is an in-database option. A separate search service can isolate search load or provide relevance and language features the application needs. With that design, committed changes must reach the search index and the service must be able to rebuild from authoritative messages. Keep access checks valid while deletions and membership changes propagate. [PostgreSQL text search indexes](https://www.postgresql.org/docs/18/textsearch-indexes.html) · [Inverted Index](../09-specialized-structures/03-inverted-index.md)

## 4. Copying a fact next to the read

If the posts list needs a display name and avatar, it can fetch both from the user's profile. Measure the join or the batched profile lookup first. **Denormalization** stores redundant derived fields, for example a copy of the current name next to a message, so the list can avoid the additional lookup. If the requirement instead says “show the name at send time,” that value is a historical fact and a later profile rename should leave it alone.

Assign the current name to one authoritative row. If the source and a small number of copies fit one transaction, the request can update them together. For a large number of copies or a separate store, commit the change to the source first and deliver it to a worker. Use an explicit update and repair procedure in either case.

For a list that can tolerate a brief delay after a rename, trace one update.

| Step | Authoritative profile | Copied name on `m107` |
|---|---|---|
| Before the rename | `Jo`, version 7 | `Jo`, version 7 |
| Rename commits with an outbox event | `Jordan`, version 8 | `Jo`, version 7 |
| Worker applies version 8 | `Jordan`, version 8 | `Jordan`, version 8 |
| Version 8 repeats or version 7 arrives late | `Jordan`, version 8 | `Jordan`, version 8 |

An **outbox** records the event in the same transaction as the update. If the service stops after commit, a relay can still deliver the saved event. The worker makes an atomic conditional update: replace the name only if the event's version is newer than the copy's stored version. If two workers deliver versions 8 and 9 out of order, the version 8 write is rejected once the copy holds 9. Compare sampled copies with the source and repair mismatches. If the product targets delivery within 30 seconds, measure the age of outstanding updates and define what happens when the target is exceeded. If the read has a strict freshness requirement, use a source check or an atomic representation that can satisfy it. [AWS transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) · [Denormalization](06-denormalization.md)

## 5. Moving work to write time for a home timeline

A home timeline combines posts by people the viewer follows. Suppose every eligible viewer should see a new post within five seconds and each page returns up to 50 posts. There are two points at which the service can do the work.

![Home timeline maintenance on write and merge on read](assets/indexes-copies-and-caches/06-fanout-write-vs-read.svg)

**Fan-out on write** saves the post in the author's history and creates a timeline entry, usually a reference, for each eligible follower. Follower A reads the prepared list under their own ID. The service still checks post access and may fetch the message bodies. **Fan-out on read** saves the same post to the author's history. Follower A's read gets recent candidates from followed authors and merges them in one order. A hybrid often merges a prepared list with a few author histories. Count timeline entries separately from saving the source post or updating search because they can have different storage and throughput costs.

Use these illustrative budgets. Assume 20,000 follower-entry writes/s are available for the fan-out workers in total. A single post to 500 followers needs about 100 writes/s to finish in five seconds. A post to 100 million followers would require 20 million/s to meet the same deadline. Four such posts per hour also average about 111,000 writes/s, before concurrent authors, retries or extra maintenance. That workload cannot fit the assumed push budget. If few followers of a 500-follower author open their feed and the author posts often, even that smaller push can do more work than on-demand reads. Conversely, a read path that merges hundreds of sources might miss its latency budget.

Decide which posts to push using peak post rates, eligible followers, who actually reads, queue age, and the measured cost of a merge. If using both paths, merge and deduplicate by post ID, and decide how a reader catches up after delayed deliveries. [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md)

## 6. The copy that is allowed to disappear

A **cache** holds a result the service can reconstruct on a miss. In **cache-aside**, the application reads the cache, queries its source on a miss, then stores the value with a time to live (TTL). Eviction or expiry can remove any entry. Estimate how much traffic reaches the source when entries disappear. If the source cannot handle that load, set a limit on concurrent fills and decide which requests the service will delay, answer from an allowed stale value, or shed.

Key the cache by every dimension that can change the result. For a protected list that can vary by tenant, caller, and query, a key can include the tenant ID, viewer ID, resource, filter/sort signature, page position and schema version. That version prevents new code from reading an incompatible shape. Switching the fleet to a new version can make it cold until those entries fill. Key isolation still leaves the service responsible for checking current access. For example, a viewer ID alone cannot account for a membership revocation.

### Tracing a stale fill

![A version floor rejects a delayed cache fill after a newer source write](assets/indexes-copies-and-caches/08-stale-fill-version-floor.svg)

The miss handler reads version 7 before the source commits version 8. If invalidation only removes the cached value, the delayed handler can store version 7 after the removal.

A short TTL limits how long that fill is served after insertion. To prevent a stale fill after invalidation, atomically raise the minimum acceptable version to the greater of the stored minimum and the committed version, then remove any cached value below that minimum in the same operation. Retain the minimum even after removing the value. A delayed version 8 notification cannot lower an existing minimum of 9. The miss handler compares and publishes in one atomic operation, accepting a fill only if it is at least as new as both the minimum and any cached value. A version 7 fill then fails once the minimum is 8. If invalidation can lag behind the source commit, use an authoritative read for requests that must see that commit. In a **read-through** variant, a cache layer handles the miss load. Some systems update the cache on writes to keep entries warm. If the store and cache commit separately, plan for a failed second update. A **write-behind** layer accepts a write before flushing it to the source, so acknowledgement durability depends on whether pending writes survive failure.

### Limiting load when entries expire

![One hot key causes simultaneous misses; coalescing, refresh, and jitter address different load patterns](assets/indexes-copies-and-caches/07-cache-stampede.svg)

- **Singleflight**, or request coalescing, lets one request rebuild a key while peers wait for the same result. A process-local group can still allow one fetch per process. Measure and bound the total miss traffic. [Go singleflight](https://pkg.go.dev/golang.org/x/sync/singleflight)
- A **soft TTL** marks the age at which a reader triggers one background refresh and can still use the old result. After the **hard TTL**, the stale result is out of contract and the miss path applies. This depends on the product accepting the stale window and the refresh finishing in time.
- **TTL jitter** spreads expiry times across keys loaded together. For 10,000 keys and uniform jitter over 300 seconds, expect about 33 expiries/s on average, with variation. It leaves the concurrent misses for a single key to coalescing or refresh.

**Negative caching** stores an authoritative “not found” result briefly for a repeatedly requested missing ID. Include its access scope. Invalidate it on creation, with the same stale-fill precautions. Random one-off misses still reach the source, so enforce a load limit independently. [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md)

<details><summary>Check yourself: the base table has a newly posted message, but the user-index list omits it. What can supply the missing row?</summary>The GSI may still be catching up. If the service knows the acknowledged base key, it can strongly read that row, check access, and merge it into the same first-page order. A base read starting from user ID alone supplies no channel route. A complete fresh view needs a path with a stronger update and read contract.</details>

<details><summary>Check yourself: a profile rename stays stale on old messages. How do you distinguish a historical name from a broken copy?</summary>Check the field's contract. A name at send time stays unchanged. A copy of the current name should carry a source version and a defined update target. Inspect the committed event and outstanding age, then compare the copies with the authoritative profile and repair mismatches.</details>

## Incidents

### A base write is throttled while total capacity is available

DynamoDB identifies the GSI as the throttling resource.

<details><summary>Cause and fix</summary>Inspect the throttling reason. A total-index limit calls for examining participating writes, entry sizes and configured throughput. A key-range limit calls for examining hot index keys. Adding total capacity alone may leave those keys hot.</details>

### The database overloads after a cache restart

The cache hit rate falls to zero and source requests spike. A hot-key stampede can show a narrower spike in one query when its TTL expires.

<details><summary>Cause and fix</summary>For a cold cache, limit fills and phase traffic in while the cache warms. For a hot key, measure fills per process or shared coordination group, then coalesce them. Serve through a soft expiry only within the read's freshness contract.</details>

## Interview Use

| Question | Design evidence |
|---|---|
| Which index will serve this query? | Show supplied inputs, shard destinations, row fetches, and the trade-off between read savings and measured update cost. |
| Can it see a just-committed write? | Name the write transaction, read snapshot or replica, and the update protocol of the chosen path. |
| Can a copied field recover? | Identify its source and version, measure propagation age, and show how to catch up or repair. |
| Which timeline should be prepared? | Estimate follower entries/s against the deadline and compare with actual merge cost and read traffic. |
| Can the service survive a cold cache? | Calculate the source's headroom, then specify fill limits and the overload behavior. |

## Quick Reference

| Representation | Work saved | Obligation |
|---|---|---|
| Secondary index | Finding or ordering matching rows | Measure entry maintenance and verify visibility. |
| Derived read model | Joining or calculating results during a read | Keep an authority, an update protocol, and a rebuild path. |
| Cache | Repeating a source read or computation | Define staleness, misses and failure behavior. |

## Related Notes

Every added representation gives a write more places where its effect might appear. The next chapter follows that effect through transaction boundaries, retention, deletion, and migration. [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md)

- [Access Patterns and Keys](01-access-patterns-and-keys.md) explains the operations and key choices behind the chat model.
- [Index Fundamentals](07-index-fundamentals.md) explains how planners choose index paths.
- [Index Types](09-index-types.md) covers partial and predicate-specific indexes.
- [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) develops production repair procedures.

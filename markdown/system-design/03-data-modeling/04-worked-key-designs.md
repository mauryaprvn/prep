# Worked Key Designs

A redirect supplies a short code. A home feed supplies a viewer ID. A payment retry supplies an operation token. Each input gives the service a different route to the records it needs.

For each case, trace the supplied values to the authoritative row or derived path. Then identify a load spike or failure and check whether the route still meets the read or write contract. The cases apply the access-pattern, copy, and lifecycle decisions from chapters 01–03.

## 1. URL shortener: routing a hot point read

| Operation | Route | Contract |
|---|---|---|
| Create link | Conditionally insert a new `short_code` | Return only after the mapping is stored. The first redirect must see it. |
| Resolve `short_code` | Read `links[short_code]` or a fresh cached redirect | Honor the link's expiry and disable policy. |
| List a user's links | Query a user-routed index by `owner_id`, ordered by `(created_at, short_code)` | The dashboard accepts index lag and uses a stable page boundary. |

The authoritative row holds the destination, owner, creation and expiry times, and status. A random seven-character base62 code has about 3.5 trillion possible values. Claim it with a conditional insert and retry on collision. Base62 encoding an already unique generated ID is another option, but its visible structure may reveal a timestamp or allow enumeration. A code locates a link. If links are private, add an appropriate access check.

Hashing many distinct codes distributes their rows. A viral link can still send 100,000 requests/s to one route. The overall reads-to-writes ratio does not predict cache hit rate. Measure reuse per code and the rate of misses at each layer. A CDN can serve public cached redirects while an origin cache absorbs repeated misses from an edge. Gate origin fills so a cold cache or edge rollout does not consume all database capacity.

Set the HTTP status for the move's semantics and set explicit cache policy for the product's visibility requirements. For public mutable links, an example is a temporary redirect with a shared freshness lifetime no greater than 30 seconds or the remaining time to expiry, whichever is shorter. Prevent stale serving when the freshness contract expires. That leaves a bounded window in which an ordinary disable can take effect. If disables must apply immediately, use a checked redirect path from the outset. For links that must resolve immediately after creation, avoid negative caching of unassigned codes and send a cache miss to a source that can see the creation commit. Carry the original validity deadline through each cache layer so a later fill cannot extend it. Count requests in CDN logs as well as at the origin. Requests satisfied by a browser cache never reach either. [HTTP redirect semantics](https://www.rfc-editor.org/rfc/rfc9110.html#name-redirection-3xx) · [HTTP cache freshness](https://www.rfc-editor.org/rfc/rfc9111.html#name-freshness)

## 2. Follow graph and home timeline: routing both directions

| Operation | Available values | Route |
|---|---|---|
| List posts by author | `author_id`, page cursor | Read the author's posts ordered by `(posted_at, post_id)`. |
| Open a post | `post_id` | Resolve a stable `post_id → (author_id, posted_at)` directory entry, then read the post. |
| List followed accounts | `viewer_id` | Read authoritative edges by `(follower_id, followee_id)`. |
| Find recipients for a new post | `author_id` | Read a reverse edges projection by `(followee_id, follower_id)`. |
| Read a home timeline | `viewer_id`, cursor | Merge prepared entries with recent posts from authors fetched at read time. |

Maintain the directory as part of publishing the post. If its entry cannot be made visible on the same commit path, an ID-only lookup needs an explicit pending or retry contract. An endpoint that carries the full post route can skip the directory. Keep the authoritative edge and its reverse projection updated with committed changes as in chapter 02.

Prepared timeline rows can hold `(viewer_id, score, post_id)` and a base route. For a stable ranked traversal, pin the score ordering to a ranking version for the cursor, and break ties with `post_id`. Apply a current visibility check before returning content. The author's privacy change and the viewer's unfollow can otherwise leave old posts in a prepared list. The viewer can get immediate confirmation from the authoritative follow edge while the reverse list catches up.

Choose which authors to prepare using the measurements from chapter 02. Suppose fan-out workers can write 20,000 entries/s and a single author with 500 followers posts twice a second during a burst. Preparing everyone's entries adds 1,000/s, before retries. It may fit if enough of those followers open their feeds. A single post to one million followers needs 200,000 entries/s for a five-second deadline, so this worker pool cannot prepare it in time. A read-time merge is a candidate if its measured fetch and merge cost fits the read budget. Track how long eligible posts wait to become visible and the read latency of mixed pages. [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md)

## 3. Channel messages: paging history and resuming after a disconnect

Channel history and reconnect look similar. History asks what was sent before a position in display order. Reconnect asks what changes were committed after the client's last consumed change. A late arrival can belong earlier in display order and still be a new change.

| Operation | Route and order |
|---|---|
| Page history | Route by `(workspace_id, channel_id)`. Read by `(sent_at DESC, message_id DESC)` and resume below the last tuple. |
| Edit or delete | Supply the exact workspace, channel, and message key, or resolve the message ID through a lookup before applying the write. |
| Resume after disconnect | Read the channel change stream after its last acknowledged replay position. |
| List my channels | Query a reverse membership index by `(workspace_id, user_id)`. |
| Search messages | Query a text projection scoped to the workspace and current channel access. |

![History includes m103 below the tied timestamp cursor. Reconnect applies the later commit at position 541, even though m108 has an earlier send time, before saving checkpoint 541.](assets/worked-key-designs/01-history-and-reconnect.svg)

Apply stream changes in commit order, including edits and deletes, and save the highest contiguous applied position. If the stream has expired that position, reload a current history snapshot and resume from the corresponding stream position. Avoid discarding any changes committed between the reload and the new subscription.

A hot channel can serve recent history from a cache keyed by workspace and channel. Authorize each caller, and include any additional visibility scope if the cached result differs between members. An acknowledged send guarantees a committed message. To give the sender read-your-writes, route their refresh to a current read path or merge the known committed message as in chapter 02. Time buckets bound history per group but still send current writes to the active bucket. Use measured read/write load to decide whether a hot channel also needs coalescing, admission limits or a different write layout.

Search has its own update contract. If delete version 8 reaches it before edit version 7, keep a delete marker or equivalent version floor and reject the late edit. Search can suppress the result immediately only if the query path checks current source state or another path with the required visibility guarantee. [Realtime Messaging](../10-problems/03-realtime-messaging.md)

## 4. Video metadata and blobs: publishing a verified rendition

The metadata store owns ownership, visibility and publish state. The object store holds video bytes. A stable `video_id` identifies the metadata. One upload generation has object paths such as `videos/{video_id}/{generation}/master` and `videos/{video_id}/{generation}/720p`. Each active rendition row records the exact object key. The key in common makes both sides traceable while uploads and publish decisions have separate commit points.

| Metadata state | What has happened | If a worker stops here |
|---|---|---|
| `pending_upload` | Allocate the ID and generation before returning an upload target. | The client can retry the same upload, or an expiry job can close the uncompleted generation. |
| `processing` | Verify the intended master object and enqueue transcoding durably. | A retry can find the verified master and continue. |
| `ready` | Confirm uploaded renditions and conditionally publish their manifest if the generation is still active. | Readers can stream the committed generation. A retry uses the same manifest or has no effect. |

A stale transcoder can finish after the owner deletes the video or replaces its master. Its generation check prevents publishing obsolete output. A cleanup job reclaims abandoned objects only after it verifies that their generation cannot become active. Set master retention from the re-encoding requirement and deletion policy. A public or signed delivery URL can outlive a metadata visibility change until its bounded lifetime ends. For stronger immediate checks, make each serving path enforce current visibility.

List uploads by an index on `(channel_id, published_at, video_id)`. Fetch metadata by `video_id` and authorize before issuing a playback locator. Search is an independent projection.

A viral video can receive one million view events/s. Even 64 evenly fed counter shards average 15,625 increments/s each. Route events to those 64 shards and aggregate each shard once per second. Under that arrangement, flushing one batch per shard reduces the counter updates to about 64/s while the stream still receives the full event rate. For an example display contract, count events through a published processing checkpoint, deduplicate retried batches, and render a rounded total. Monitor the age of the checkpoint separately from rounding and any event loss. A pipeline that buffers only in memory must explicitly account for the events it can lose on restart. [Video Streaming](../10-problems/05-video-streaming.md) · [Object Storage](../10-problems/08-object-storage.md)

## 5. Payments: recovering a charge and posting it once

The payment attempt records the operation's outcome. The ledger records its accounting effect. The provider performing the external charge has its own operation record. The system needs to recover when the provider succeeds before the local final transaction commits.

```text
payments
  PK (payment_id)
  UNIQUE (customer_id, operation, idempotency_key)
  request_fingerprint, status, saved_response, provider_request_key

ledger_entries
  PK (account_id, sequence)
  UNIQUE (payment_id, posting_role)
  amount_minor_units, currency

balances
  PK (account_id)
  balance_minor_units, through_sequence
```

Compare a retry's amount, currency, target, and other effective parameters with its saved request fingerprint. An owned operation token cannot be reused for a different request. The service can list attempts by a customer-scoped index ordered by `(created_at, payment_id)` while editing and recovering a single attempt by its primary key.

| Step | Payment row | Provider and ledger |
|---|---|---|
| Claim | Commit `pending` with stable provider request key derived from `payment_id`. | Queue or recover pending work from durable state. |
| External call times out | Keep `pending`. | The card may already be charged. Look up the original outcome, or retry with the same provider key while its deduplication contract permits it. |
| Recover success | In one transaction record `succeeded` and the terminal response, and post the required unique ledger entries. | A second completion attempt sees the terminal row or loses the guarded update. An accepted response follows the commit. |

For a simple USD charge, the posting roles might be a debit to processor receivables and an equal credit to merchant payable. Validate one posting per role and equal amounts in the same currency before committing. Refunds are separate operations with their own postings.

Provide an in-progress response when the effect is still unknown. If the provider's retry window expires, stop automatic attempts to charge and reconcile against its operation records. The local token alone cannot prevent an external duplicate. Stripe API v1, for example, can prune keys after they are at least 24 hours old. Pick and document the application's own retry and recovery periods. [Stripe idempotent request contract](https://docs.stripe.com/api/idempotent_requests)

A balance used to authorize a stored-value debit needs an atomic floor check. Starting with 100 credits, accepting 70 leaves 30, and the next 70-credit debit must fail. One implementation guards the account balance row, assigns its next sequence under that same guard, and commits the balance and ledger entries together. The ledger is the durable history, with the balance a transactionally maintained summary. A display may show a cached balance with its through-sequence. The next debit reads a current authoritative path. IDs generated before commit do not establish ledger order. Calendar buckets can bound historical reads for a large account; they leave its current admission load on the same guarded state. [Payments and Ledgers](../10-problems/14-payments-and-ledgers.md)

## 6. Seat reservations: guarding the active hold

Route a seat update by `(event_id, seat_id)`. Keep the active `hold_id`, holder, and expiry on the authoritative seat row. A user-routed list of holds may help the UI, but the seat row decides ownership. A seat map can show advisory availability if the product accepts the cost of contention at checkout. Every acceptance checks the current row.

| Attempt | Atomic condition | Result |
|---|---|---|
| Acquire H1 | Seat is available or its previous hold has expired. | Set `held`, with H1, the holder and the deadline. |
| Acquire H2 after H1 expires | H1 is past its deadline. | Replace H1 with H2 in one write. |
| Late checkout or cleanup for H1 | Current hold ID must equal H1. Checkout also needs a matching user and an unexpired hold. | Reject against H2. |

Check expiry at the guarded transition using the policy’s trusted time. A voluntary release checks the current holder and hold ID. Cleanup can remove expired holds later, using a condition on the same hold ID and deadline. If checkout calls a payment provider, one model moves the unexpired hold into a durable `purchase_pending` state before the external call. That state prevents reassignment while the outcome is unknown. Finalize a matching successful attempt as sold, or release the matching attempt after a confirmed failure. Use the retry protocol from §5, and reconcile outcomes that remain unknown.

During an on-sale burst, many requests can compete for one seat. Section-based placement can spread writes to different seats when the route includes the section. It cannot split one seat's decision. A waiting room limits admission before either the store or the downstream processor overloads. [Scarce-Resource Reservation](../10-problems/07-scarce-resource-reservation.md)

## 7. Product search: building a replacement while updates arrive

The product table owns each `product_id`, its fields, and the version of updates or deletion. A search document keyed by the same ID stores searchable text, filter attributes, and display fields. A product detail or checkout request reads price and availability against the authority because search can lag. The seller dashboard can use a seller-scoped base index.

Suppose the service needs a new index with different text processing. Copying a live table then flipping the route can drop changes that arrived during the copy.

| Step | What closes the gap |
|---|---|
| Capture | Take a source snapshot paired with a durable change-stream position. Retain changes after that point. |
| Build | Copy the snapshot into the new index. Apply updates and deletions from the stream using source versions and retained delete markers. |
| Validate | Confirm coverage, complete applied progress through a stated checkpoint for each relevant stream partition, and parity at corresponding versions. Compare expected behavior for ranking and filters separately. |
| Switch | Move the read alias in one operation after the remaining lag fits the read contract. Require a successful removal of the old target and verify the final pointer. Keep ingestion active, and keep the previous index current while it is a rollback target. |

For example, the snapshot contains product 42 at version 6, and stream position 417 records its deletion at version 7. Apply position 417 before marking that checkpoint complete. The new index then omits product 42 even if a slow backfill still holds version 6. Keep consuming changes throughout validation. An older backfill row or replayed event must not overwrite a later update or recreate a deleted document. The index alias determines read routing; the source checkpoint and replay determine freshness. [Elasticsearch aliases](https://www.elastic.co/docs/manage-data/data-store/aliases) · [PostgreSQL logical decoding and exported snapshots](https://www.postgresql.org/docs/18/logicaldecoding-explanation.html)

If you cache a search result, include normalized query, filters, sort, page or cursor, region, and any scope that changes visibility. Distinguish the index version when changing query semantics. A short TTL limits reuse but does not replace access checks or product validation. Monitor oldest unapplied change and failed events, and designate a bounded degraded response. For example, a category browse endpoint can remain available as a separately labeled operation while keyword search is unavailable. [Inverted Index](../09-specialized-structures/03-inverted-index.md)

## 8. Rate limiter counters: one admission decision per scope

Consider an export endpoint with a policy of at most 100 admissions per account per aligned server minute. Store `(window_number, admitted_count)` under `(policy_id, account_id)`. A Redis instance serving the key can be the authority for this short-lived state if the outage contract accepts possible counter loss or rejects decisions until safe operation resumes.

Use a server clock and one atomic operation. Read the current window and count. Start at zero only on a newer window number from the authoritative server clock. Reject a backward or uncertain window observation, including after clock correction or failover. If the count is below 100, increment and allow. Otherwise deny. Set the key's expiry in the same operation so the active window's state survives through its end. A Redis script can implement the whole decision. Separate `INCR` and `EXPIRE` calls can leave a counter without expiry if the process stops between them. Prevent eviction from clearing live counter state when the limit requires healthy-store exactness. [Redis INCR and rate-limiter patterns](https://redis.io/docs/latest/commands/incr/) · [Redis scripting semantics](https://redis.io/docs/latest/develop/programmability/eval-intro/)

The policy allows 100 at 00:59.9 and another 100 at 01:00.1. This is an exact count within each aligned window. A limit for any trailing minute needs a different algorithm. Loss of accepted increments during failover or delayed aggregation from local counters introduces a separate kind of over-admission.

Hashing spreads independent accounts, but an abusive account can still overload a single authority. An edge can skip calls for accounts already known to be over the limit until that window ends. To split a hard global limit, assign disjoint budgets whose sum is at most 100 for each window, or coordinate the decision centrally. Summing independently updated counters leaves a race between reading the sum and admitting. If the authority is unavailable, loses its state, or times out without confirming the outcome, a hard-limit path denies an unconfirmed permit. An ambiguous check may already have spent a permit. Resume from an intact count or after a safely new window begins. A best-effort path may admit using an explicitly capped fallback budget, with clear accounting of what it could admit in addition to the original allowance. [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md)

## 9. Applying the designs to new access patterns

<details><summary>Hotel booking must hold the same room type across three nights. What prevents partial success?</summary>Store inventory by hotel, room type, and night. Check and decrement all three available counts in one transaction, then commit a reservation with a unique scoped request token. A per-night guard on its own can leave the first two nights booked when the third fails. If the store cannot coordinate those keys, the workflow needs explicit hold, expiry and rollback semantics.</details>

<details><summary>A direct-message inbox orders conversations by most recent activity. What do a message key and an inbox cursor each include?</summary>Store messages by conversation and a stable message order. Project an inbox per participant keyed by user and ordered by (last_activity, conversation_id). The second field breaks ties. If newer activity can move a conversation between pages, state that the inbox is live or provide a stable traversal. Enforce current membership when serving the projection.</details>

<details><summary>A sensor sends late batches and a monitoring screen must report both device activity and ingestion health. Which clocks govern the two reads?</summary>Use event time for the device-activity view and receipt time for ingestion health. Encode a tie-breaker for event-time scans and test the retention policy against later arrivals. Check current write throughput separately from per-bucket size.</details>

<details><summary>A job worker still thinks it owns a lease after another worker receives a new lease. Where must the stale write be rejected?</summary>Store the current lease holder and token at the authority. Every grant gets a newer fencing token. The new worker establishes its token at the protected resource. The resource atomically rejects a token below the highest it has accepted. A stale worker’s local record cannot override that fence.</details>

## Interview Use

| When the prompt adds… | Demonstrate… |
|---|---|
| A second lookup | What values it has, where the route resolves, and the update and freshness cost of the additional path. |
| A hot value | Whether one item, one logical group, or a shared pool is overloaded. Tie the mitigation to the measured source. |
| A lost response or stale worker | Which operation can repeat, which record remembers the result, and which conditional write rejects the old attempt. |
| A new derived representation | The place capture begins, which version guards the writes, and which checks pass before the read switch. |

## Related Notes

In these designs, each row has a defined grain and each current fact has an owner. The next chapter tests whether a relational schema expresses those rules without unwanted dependencies or duplicate facts. [Normalization](05-normalization.md)

- [Access Patterns and Keys](01-access-patterns-and-keys.md) derives an identity, route and sort order from requirements.
- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) covers the costs of additional paths.
- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) explains how to protect a write and maintain it through deletion and migration.

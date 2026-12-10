# Distributed Rate Limiter

## Understanding the problem

A distributed rate limiter controls how fast callers can hit protected APIs when requests arrive across many stateless entry points that must enforce one shared allowance. Consider Meera, who runs Aravali Home, a Jaipur homeware business selling on an Indian marketplace. In Mumbai, she can submit 10 listing updates at once and earns one more update every two seconds. If five gateways each give her an independent allowance of 10, she can submit 50 updates in the same instant. Across those five gateways, the first 10 updates must reach the catalogue service and the other 40 must receive `429 Too Many Requests`.

![Fifty simultaneous listing updates arrive through five gateways. The marketplace forwards 10 and returns 429 for 40.](assets/01-distributed-rate-limiter/01-listing-updates.svg)

> [!NOTE]
> Enforce one shared allowance across multiple entry points without breaking request latency or double-admitting concurrent arrivals, and keep best-effort regional traffic protection separate from strict cross-region quotas.

---

## 1. Requirements and scope

### Functional requirements

| Operation | Who shares the allowance | What counts |
| --- | --- | --- |
| `POST /listings/{id}/updates` | A seller account in one serving region | Spend one unit when approving the update, before forwarding. Allow a burst of 10 and replenish one unit every 2 seconds. |
| `GET /catalogue/search` | Three groups in the serving region: the region itself, the merchant organisation, and the seller account | Forward only if all three have enough allowance. Region and merchant pay for estimated work, and the seller pays one unit. A budget that passes can charge the attempt even if another budget denies it. |
| Settlement report export | A merchant organisation across Mumbai and Hyderabad | At most 10,000 committed job approvals per hour on the Indian Standard Time (IST) clock. A retry with the same request key and parameters returns the same job for at least 24 hours. |

Meera's seller account is `seller42` and her merchant organisation is `aravali`. The marketplace derives both from the authenticated session rather than trusting caller-supplied fields. When an allowance is exhausted, the caller receives `429 Too Many Requests` with a wait hint (`Retry-After`); when the admission decision is unavailable and no degraded capacity applies, the caller receives `503 Service Unavailable`. Operators can change an allowance during a sale and inspect which regions or subsets of accounts have activated the new rule.

### Non-functional requirements

| Requirement | Target or guarantee (assumptions marked) |
| --- | --- |
| Regional admission latency | For listing updates and search, at most `10 ms` p99 from the start of the admission check to its decision, measured at the API entry point at design peak (assumed). |
| Export approval latency | Under `150 ms` p99 when served by the local region, and up to a few hundred milliseconds when routed across regions (assumed). Measure approval separately from report generation. |
| Regional accuracy | Requests sharing an allowance are accounted for across all entry points in one region during normal operation. A node failure may briefly undercount recent regional usage (assumed). |
| Degraded service | Fail closed (`503`) for listing updates when admission cannot be verified. Continue search only up to an explicit degraded capacity the catalogue backend has reserved. |
| Export correctness | Enforce the 10,000-approval cap per merchant per IST hour across Mumbai and Hyderabad combined, including during network partitions and node failures. Fail closed (`503`) whenever remaining allowance cannot be established. |
| Policy propagation and availability | Operator rule changes take effect within seconds during a sale (assumed). If policy publication is briefly unreachable, entry points continue serving the last confirmed rules for up to `15 minutes` (assumed), and operators can see which regions still run an older rule. |

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| Unauthenticated volumetric DDoS and bot filtering | Volumetric floods saturate network links and authentication layers before per-account checks run; handle IP, ASN, and bot filtering at the CDN or edge firewall ahead of the API gateway. |
| In-flight work limits and waiting queues | The catalogue service observes when work starts and finishes, so it controls concurrency and queueing. Admission checks only decide whether an arriving request may start. |
| Report execution and delivery | The report service owns query execution, worker retries, and file delivery once an export job is approved. |
| Billing and historical reconciliation | Use durable business records for billing. An admission check can charge an attempt that produces no billable work or fails downstream. |

### Clarifying questions

Ask four or five product questions before sketching a design, because each answer changes the storage and coordination boundary:

| Question | Assumed here | How the answer changes the design |
| --- | --- | --- |
| When traffic shifts to another region, does the remaining allowance move with it? | No for listing and search (per-region); yes for settlement exports (shared across Mumbai and Hyderabad). | Separates fast regional admission from strict cross-region coordination so interactive traffic avoids wide-area round trips. |
| Do requests on either side of a clock boundary share a limit? | Listing updates use a continuous burst-and-refill rule; settlement exports use fixed IST clock hours. | Chooses continuous refilling allowances for interactive APIs and clock-aligned hourly quotas for exports. |
| Should a request that passes one search rule and fails another still consume allowance? | Yes (attempt contract). | Lets independent budgets update in parallel without all-or-nothing coordination across separate allowances on the hot path. |
| Are all requests weighted equally, or do heavier calls cost more? | Listing updates and seller search cost `1` unit; regional and merchant search budgets charge estimated work points. | Requires variable-cost debits rather than assuming every admitted call costs `1`. |
| Which operations may continue when admission checks are unreachable, and at what rate? | Fail closed (`503`) for listings and exports; fail degraded within an explicit backend reserve for search. | Decides where bounded local fallback allowances are permitted and prevents blind fail-open overload. |

---

## 2. Back-of-the-envelope sizing

Derive request rates, peak load, and retry retention directly from the product requirements before choosing storage engines or cluster layouts.

### Listing and search attempts

Build the sale-day forecast from two quantities you can swap for measured traffic: assume `1 million` active merchants and `10,000` listing or search attempts per merchant over the day across their seller accounts and integrations, counting attempts that are ultimately refused. Assume a `3×` peak-to-average ratio, a `10/90` listing-to-search mix, and an even `50/50` traffic split between Mumbai and Hyderabad.

Use `100,000 seconds/day` for the first-pass mental check (about `100,000` events/day is `1/s`, giving a `300k/s` mental peak) and `86,400 seconds/day` for capacity provisioning, where the 14% gap changes shard count ([Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)):

```text
Sale-day volume   1M merchants × 10k attempts/merchant = 10B attempts
Mental estimate   10B / 100k s                         = 100k attempts/s  → 3× peak = 300k/s
Sizing average    10B / 86,400 s                       ≈ 115.7k attempts/s
Sizing peak       3 × 115.7k                           ≈ 347k/s (round to 350k attempts/s)
Listing peak      350k/s × 10%                         = 35k attempts/s   (17.5k/s per region)
Search peak       350k/s × 90%                         = 315k attempts/s  (157.5k/s per region)
Peak per region   350k/s / 2                           = 175k attempts/s
```

### Export approvals and retries

Even a merchant within its hourly ceiling can submit a burst at the top of the hour. Use the busiest minute to size approval throughput and the full day to size retry retention. Assume `1,000` exporting merchants in the busiest hour averaging `1,000` approvals each, with `10%` of the hour's approvals landing in the busiest minute. For 24-hour retention, assume an average hour carries one-quarter of the busiest hour's volume (six busy-hour equivalents per day):

```text
Busy hour          1k merchants × 1k approvals/merchant = 1M approvals
Busy-hour average  1M approvals / 3,600 s               ≈ 278 approvals/s
Busy minute        1M approvals × 10% / 60 s            ≈ 1,670 approvals/s
24-hour retry set  1M approvals/hour × ¼ × 24 hours     = 6M results
```

Failed and retried requests add load on top of those approval rates. These numbers shape the system before any technology is picked. At `175k` attempts/s per region (90% of which evaluate three rules) under a `10 ms` p99 budget, regional admission needs a partitioned in-memory path; a single disk-backed transactional store cannot serve that throughput within latency limits. Total fleet capacity alone is also insufficient, because all `157.5k` Mumbai search attempts/s share one regional budget and a single busy merchant can generate tens of thousands of checks/s on its own. Settlement exports sit two orders of magnitude lower (`~1,670` peak approvals/s and `6M` retry records over 24 hours), fitting comfortably on a durable transactional store where cross-region latency and network partitions govern the design.

---

## 3. Minimal baseline and regional admission flow

Complete the regional interactive tier end to end (Sections 3 through 8) before introducing the strict cross-region settlement export tier in Section 9. Start with the smallest working design for Meera's listing updates in Mumbai: four components with one shared regional balance store.

A Mumbai gateway receives `POST /listings/L-301/updates`, authenticates Meera's session to obtain `seller42`, looks up the listing policy, and asks the shared balance service to check and deduct one unit for `(Mumbai, listing-update, seller42)`. That balance owner reads the current balance, adds any refill earned since the last update, and deducts one unit if enough remains, all as one indivisible step. Because every Mumbai gateway addresses the same balance key for `seller42`, Meera's 50 simultaneous updates across five gateways draw from one pool of 10.

![One update travels from Meera through the Mumbai gateway to a shared balance check. Only the allowed path continues to the catalogue service.](assets/01-distributed-rate-limiter/02-regional-baseline.svg)

(1) The gateway supplies the authenticated account (`seller42`) and the policy's cost (`1`). A request landing on another Mumbai gateway addresses the same balance.

(2) An `ALLOW` reply lets the gateway forward the update to the catalogue service. A confirmed `DENY` becomes `429 Too Many Requests` with `Retry-After` as an estimated wait (another request may still claim newly refilled capacity first). A failed or timed-out check with an unknown outcome becomes `503 Service Unavailable` for listings. [HTTP 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4) · [Retry-After and HTTP 503](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

### Public HTTP behavior and baseline decision interface

| Layer | Interface | Contract |
| --- | --- | --- |
| Public HTTP (protected endpoints) | `POST /listings/{id}/updates`, `GET /catalogue/search` | Forward on allow (optionally attaching informational `RateLimit` headers). Return `429 Too Many Requests` with integer-second `Retry-After` on confirmed denial. Return `503 Service Unavailable` when admission cannot be verified and no degraded reserve applies. |
| Baseline internal check | `CheckAndConsume(region, rule_id, subject_id, cost, deadline)` | Evaluates one balance atomically and returns `ALLOW(remaining)`, `DENY(retry_after_ms)`, or `UNAVAILABLE`. |

When Meera updates a different listing (`L-302`), the gateway still charges the same `seller42` balance: the listing ID in the URL identifies the catalogue item to mutate, while the verified seller ID from the session identifies the allowance to debit. Deriving the subject from the authenticated session prevents callers from spoofing a client header and avoids penalizing unrelated merchants sharing a corporate NAT IP.

On a single host, one process can guard a balance behind a mutex; the shared balance service removes the requirement that successive requests reach the same gateway process. A single small gateway fleet can embed the routing, timeout, and error-mapping logic in-process and call the balance store directly. Extracting a dedicated regional limiter service (for example, `20` stateless limiter processes sitting behind `60` gateways) pays off once traffic or fleet count grows: it keeps check logic identical across multiple gateway stacks, collapses persistent connection fan-in to the balance store, isolates cluster topology refreshes during failovers, and lets each limiter pipeline concurrent checks over shared connections.

This four-component baseline works for one low-volume endpoint with static rules. Meeting the sale-day targets requires exact refill and expiry rules, atomic concurrency control, multi-budget search checks, hot-key handling, degraded outage capacity, and coordinated policy updates.

---

## 4. Deep dive: refill, expiry, and window algorithms

### Refill and debit

The obvious way to implement a refilling allowance is a background timer that adds tokens to every seller bucket every two seconds. With millions of active sellers, a two-second background tick generates millions of storage writes per second even when callers are idle. Instead, store only the remaining balance and the timestamp when it was last computed, and compute earned refill lazily when the next request arrives:

```text
earned    = rate × (effective_now - last_refill)
available = min(capacity, balance + earned)

if cost > available:
    wait = ceil((cost - available) / rate)   # round up in the time unit used
    return DENY(wait)

save available - cost, effective_now
return ALLOW
```

Assume a positive refill rate and `0 < cost ≤ capacity`, because waiting can never make a request costing more than the bucket's capacity fit. To avoid floating-point drift across fractional refills, represent each listing token as `6,000` integer subunits. One token every two seconds is `3` subunits per millisecond; if an operator later tightens the rate to one token every six seconds, that is `1` subunit per millisecond. Choose a subunit scale that divides all supported rates cleanly, or carry the fractional remainder between updates.

Trace Meera's bucket after she drains all 10 tokens at `12:00:59`. At `12:01:00` (`1,000 ms` later), the bucket has earned `3,000` subunits and needs another `3,000` to reach one full token (`6,000`). The internal check returns `DENY(1000 ms)`, and the gateway maps millisecond waits to integer-second HTTP headers using `ceil(wait_ms / 1000)` (`Retry-After: 1`, never `0` on a denial). Because returning identical integer `Retry-After` values to thousands of throttled callers can synchronize a retry spike one second later, clients should add randomized jitter and exponential backoff on top of the hint. On allowed responses, gateways can also attach standard `RateLimit` and `RateLimit-Policy` headers (remaining units, reset window, and policy quota) so well-behaved SDKs pace themselves before hitting `429`.

Leave the saved balance and timestamp untouched on a denied check so the next check computes refill from the same point without writing to storage on every rejected request. Always read time from the balance owner's clock rather than trusting gateway clocks, because two gateways whose clocks disagree could advance a balance early.

Because wall clocks can step backward during NTP adjustments, compute with `effective_now = max(last_refill, store_now)` so refill is never negative and the saved timestamp never moves backward. When reporting a wait during a backward clock step, add the clock gap `(last_refill - store_now)` before rounding, because `store_now` must catch up to `last_refill` before refill resumes. A large forward clock jump can still grant capacity early, so monitor clock steps on balance owners and alert on them as a regional accuracy fault.

To keep memory bounded, treat a missing key as a full bucket and attach a TTL on every debit. An empty listing bucket (`0` tokens) takes `20 seconds` to refill to `10` at `0.5` tokens/s.

![An empty listing bucket refills from zero to ten over twenty seconds. If its key goes missing after five seconds, the limiter reads ten units even though only two and a half have accrued.](assets/01-distributed-rate-limiter/04-refill-and-expiry.svg)

(1) After five idle seconds, Meera has earned `2.5` units. If the key expires at five seconds, the next lookup treats the missing key as full (`10`), gifting `7.5` unearned units.

(2) At `20 seconds`, a stored full bucket and a missing key produce the same available balance (`10`), so discarding the key loses no state.

On a successful debit that leaves `new_balance`, the exact minimum safe expiry is `effective_now + ceil((capacity - new_balance) / refill_rate)`, plus a small clock-skew margin. For a drained bucket (`new_balance = 0`), that equals the worst-case floor `ceil(capacity / refill_rate)` (`20 s` for Meera's listing bucket). Using the exact time-to-full expires sporadic callers sooner (a seller who spends 1 of 10 tokens refills in `2 s`), while `ceil(capacity / refill_rate)` is a simpler conservative upper bound that always stays safe. Under either rule, premature eviction has the exact same effect as premature expiry: the next lookup reads a full bucket.

### Two bursts across a minute boundary

A token bucket is not the only way to bound request rates, and choosing the wrong window algorithm changes what burst traffic passes. Compare three policies when 10 attempts arrive at `12:00:59` and 10 more arrive one second later at `12:01:00`, starting from full allowance. Give both window policies a limit of `10` requests per `60 seconds`, and give the token bucket Meera's listing contract (`capacity = 10`, refill `0.5` units/s).

![Aligned timeline for two bursts one second apart. The fixed window admits both groups of 10. The trailing window and token bucket admit only the first group.](assets/01-distributed-rate-limiter/03-bursts-across-boundary.svg)

(1) The fixed-window counter keys on the clock minute (`12:00`, then `12:01`). The second burst hits a fresh counter, so `20` updates pass inside one second.

(2) The exact sliding window counts approvals inside `(now - 60 s, now]`. At `12:01:00`, all `10` timestamps from `12:00:59` remain inside the window, so `0` pass; the next slot opens at `12:01:59` as those entries expire.

(3) The token bucket has refilled `0.5` units by `12:01:00`, so `0` pass at that instant and the first full unit opens at `12:01:01`.

A fixed-window counter keeps one integer per active window. In one atomic operation, derive the window from the owner's clock, read the count, and increment only if space remains, setting expiry at or past window close. It is minimal and cheap, and matches clock-aligned billing or hourly reporting caps, though boundary bursts can double the short-term rate. (A window anchored to a caller's first request shifts the boundary per caller rather than aligning to the clock, but still permits a `2×` burst across that boundary.)

An exact sliding-window log stores one timestamped entry per admitted attempt, using distinct entry IDs so multiple admissions in the same millisecond stay separate. At one owner, atomically prune entries at or before `now − 60 s`, count the survivors, and insert only if the count fits. That gives exact rolling guarantees, but memory and sorted-set work grow as `O(limit)` per active key: trivial at `10/min`, expensive at `10,000/hour` or high-QPS merchant budgets.

A sliding-window counter avoids per-attempt logs by weighting the previous fixed window against the current one. At `12:01:30` (`50%` into the new minute), it estimates `50% × 10 = 5` approvals carried over from `12:00`. Because all `10` arrived at `12:00:59`, all `10` are actually still inside the trailing `60 seconds`, so the estimate undercounts by half; conversely, a burst at `12:00:01` that has already expired causes the weighted counter to overcount.

Notice also that a token bucket imposes a different contract from a rolling per-minute cap. Because a bucket can spend its initial burst plus all refill earned over an interval, Meera can send `10` updates at `t = 0` and `30` more across `(0, 60]` seconds at `0.5/s`, for `40` requests across `[0, 60]`. Use an exact sliding window only when the contract requires every trailing interval to stay strictly under a fixed ceiling.

### Queueing and concurrency

If a downstream service needs smooth arrivals and callers can wait, a **leaky-bucket shaper** buffers requests in a bounded queue and drains them at a fixed rate. At `10 jobs/s`, a queue of `40` waiting requests adds roughly `4 seconds` of delay, which breaks a `2-second` API deadline. Concurrency limits solve a separate problem: a stalled search query continues occupying backend threads long after the arrival rate drops, so the catalogue service tracks active in-flight work itself.

### One timestamp per bucket

When every request costs one unit and the policy rarely changes, the bucket's remaining allowance can be encoded as a single timestamp. The **Generic Cell Rate Algorithm (GCRA)** stores the `scheduled_time` (often called the Theoretical Arrival Time, or TAT) when the next request would be due at the steady rate. With `2-second` spacing and burst capacity `10`, allow a request to arrive up to `(10 − 1) × 2 s = 18 s` ahead of `scheduled_time`. With no stored record, start at `now`. On admission, advance `scheduled_time = max(now, scheduled_time) + 2 s`.

After Meera's 10 simultaneous updates at `t = 0`, `scheduled_time` sits at `t + 20 s`. An eleventh update at `t = 0` arrives `20 s` early (`> 18 s` tolerance) and is denied; two seconds later at `t = 2 s`, it is `18 s` early and passes. The marketplace keeps an explicit balance instead of GCRA because search budgets charge variable work points and live policy changes carry earned units into a new rate without reinterpreting a timestamp derived from the old spacing. [GCRA reference implementation](https://github.com/brandur/redis-cell)

> [!TIP]
> Prefer GCRA when every request costs `1` and policies are stable, because one timestamp cuts payload bytes and avoids subunit scaling. Prefer an explicit balance when requests carry variable costs or operators tighten rates mid-flight and want remaining units carried forward cleanly.

### Algorithm comparison

| Algorithm | State per key | Boundary burst behavior | Variable cost | Best fit |
| --- | --- | --- | --- | --- |
| Token bucket (explicit balance) | 2 fields (`balance`, `last_refill`) | Admits up to `burst + rate × interval`; no clock-edge doubling | Yes | Interactive APIs with bursts, weighted costs, and live policy edits |
| GCRA (virtual scheduling) | 1 timestamp (`TAT`) | Identical to uniform-cost token bucket | Limited (awkward across rate changes) | Uniform-cost APIs prioritizing minimal per-key state |
| Fixed window | 1 integer counter | Up to `2×` limit across a window edge | Yes | Clock-aligned quotas (such as hourly export caps) |
| Sliding-window counter | 2 integer counters | Approximate; errs when prior-window traffic is clustered | Yes | Cheap approximate rolling limits when small error is acceptable |
| Exact sliding-window log | `O(limit)` timestamps | Zero boundary burst; exact trailing window | Awkward | Strict rolling-window contracts with small per-key limits |
| Leaky-bucket shaper | Bounded FIFO queue | Smooths output to a steady rate; adds queueing latency | Yes | Async workers or traffic smoothing where callers can wait |

---

## 5. Deep dive: one balance owner and Redis failover

### A race for the last unit

At `12:01:01`, exactly one listing unit has refilled in Meera's bucket, and two updates (`A` and `B`) arrive through different Mumbai gateways at the same instant. If each gateway reads the balance (`GET`), computes `1 → 0` locally, and writes the updated value back (`SET`), both gateways read `1`, both write `0`, and both forward their updates to the catalogue service. The stored balance ends at `0` either way; the bug is that two requests were admitted on one unit.

![The same two requests read and spend one unit. Split reads approve twice. Serialized check-and-debit approves once.](assets/01-distributed-rate-limiter/05-last-unit-race.svg)

(1) Both split reads observe `1`. Both gateways write `0` and forward their updates, doubling the allowed rate.

(2) With an atomic check-and-debit, `A` refills and spends the unit first. `B` reads the `0` saved by `A` at the same instant and receives `DENY`.

### Regional database and bucket key design

To serialize `A` and `B` across gateways, every gateway in Mumbai must send Meera's check to one shared owner that executes the read, refill, and conditional write as a single indivisible step. A local gateway map gives each process its own balance; a durable transactional SQL row could serialize the updates, but every allowed listing update would pay disk sync and lock overhead that the regional contract does not require. Redis fits this tier because each decision operates on one tiny in-memory record, completes in sub-millisecond time, and matches the regional tolerance for brief undercounting after failover.

Redis Cluster maps each key to a **hash slot** (one of 16,384 routing partitions), and one primary owns each slot. Below is the bucket key and payload layout for Meera's listing updates.

![Redis key segments for the Mumbai listing rule and seller42, with separate payload and expiry fields. The before and after rows show that the debit moves the refill timestamp and expiry forward.](assets/01-distributed-rate-limiter/13-redis-bucket-key.svg)

`rl` namespaces rate-limiter keys, `mum` scopes the allowance to Mumbai, `listing-update` separates listing usage from search usage, and `seller42` binds every listing update by Meera to one balance (putting the listing ID `L-301` in the key would give her a fresh burst of 10 on every listing). Notice that `balance_units` is `0` both before and after `A` spends its unit: moving `last_refill_ms` from `12:00:59` to `12:01:01` records that `A` consumed the two seconds of earned refill, so `B` arriving at `12:01:01` earns zero.

Pack `balance_units` and `last_refill_ms` into a single compact Redis string rather than a Redis Hash so one `SET key value PXAT expiry_ms` command updates both the payload and its absolute expiry atomically with lower per-key memory overhead. Run the read, refill calculation, and conditional `SET ... PXAT` inside a Lua script invoked by SHA-1 digest (`EVALSHA` so the limiter never resends the script body on every call). Redis executes Lua scripts atomically on its single command thread without interleaving commands from other clients, avoiding the retry loops that optimistic `WATCH`/`MULTI`/`EXEC` suffers when multiple gateways contend on a busy key. Validate all inputs and compute the new state before issuing the single write at the end, because an error raised after a write leaves that write committed. Redis 7+ uses effects replication exclusively (and Redis 5+ uses it by default), so the script can read `redis.call('TIME')` on the primary and replicate the resulting deterministic `SET ... PXAT` write to replicas. [Redis scripting](https://redis.io/docs/latest/interact/programmability/eval-intro/) · [SET expiry options](https://redis.io/docs/latest/commands/set/) · [Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)

### Memory pressure and eviction

Meera's bucket can sit idle for five seconds and hold only `2.5` units. If Redis runs out of memory and an eviction policy (`allkeys-lru` or even `volatile-lru`, since bucket keys carry a TTL) evicts that key to make room for new writes, the next lookup sees a missing key and grants a fresh `10`. Ordinary TTL expiry waits until the configured deadline passes, after which Redis treats the key as missing and reclaims its memory on access or during active expiry sweeps. [Redis expiry](https://redis.io/docs/latest/commands/expire/) · [Redis eviction policies](https://redis.io/docs/latest/develop/reference/eviction/)

Isolate rate-limiter buckets in a dedicated Redis deployment configured with `noeviction` so expendable application caches never evict live balances. When a primary reaches `maxmemory`, writes fail with an OOM error while reads can still succeed; issue `ALLOW` only after the debit write succeeds, and treat write errors as `UNAVAILABLE` (`503` for listings, degraded search capacity where eligible). Size shard memory from live bucket counts and measured bytes per key, alert on shard memory headroom and write errors, and track `expired_keys` alongside `evicted_keys`: rising expirations after a sale burst are normal, whereas any non-zero `evicted_keys` on a balance shard indicates misconfiguration or shared cache tenancy. [Redis INFO metrics](https://redis.io/docs/latest/commands/info/)

### A debit missing after promotion

Even with atomic Lua execution, Redis Cluster replicates writes asynchronously. After the primary spends Meera's last unit for `A` and replies `ALLOW`, the primary can crash before that write reaches its replica. Promoting that replica changes which state Gateway `B` observes next.

![The primary acknowledges A and dies before replicating the debit. The promoted replica computes one available token from the old timestamp and allows B.](assets/01-distributed-rate-limiter/06-failover.svg)

(1) The primary runs the script for `A`, advances the refill timestamp, and replies `ALLOW` before the replicated `SET` reaches its replica.

(2) The promoted replica holds the older timestamp from before `A`. When `B` arrives, the new primary computes one refilled token from that old timestamp and allows `B`, so both `A` and `B` reach the catalogue service.

Adding Redis `WAIT` to make every regional debit wait for replica acknowledgment would add synchronous replication round-trip latency, stall on a slow or partitioned replica, and still lack quorum fencing during split-brain elections. Because the regional contract tolerates brief undercounting during failover, keep asynchronous replication on the regional path, log failover events with their replication offset gap, and verify that extra admissions stay within the regional tolerance. Strict caps that cannot lose acknowledged debits use the quorum-replicated SQL design in Section 9. [Redis replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)

A client timeout after sending `EVALSHA` creates a second ambiguity: the primary may have committed the debit just before the reply dropped on the network. Never automatically retry an ambiguous debit on a timeout, because a second execution can spend a second unit for the same request. Return `503` for listings, and let search use its degraded capacity path (Section 8). Passing a request ID changes nothing unless the store atomically checks and records that ID alongside the debit, which the regional Redis tier avoids to keep per-key state small.

> [!NOTE]
> Atomic Lua execution settles concurrent races on the active primary. Replication semantics determine which debits survive failover.

---

## 6. Deep dive: charging several search budgets

A single `GET /catalogue/search` request from Meera must pass three independent Mumbai budgets: `10` work points against the Mumbai region (`rl:mum:search:region`), `10` work points against Aravali Home (`rl:mum:search-merchant:aravali`), and `1` unit against her seller account (`rl:mum:search-seller:seller42`). The search team calibrates work points from query features (such as filter count and sort complexity) against observed backend CPU cost.

Two obvious approaches fail as soon as search checks three budgets. Checking region, merchant, and seller sequentially from the gateway triples network round trips and pushes p99 past the `10 ms` budget. Putting all three keys into one Redis Cluster Lua script requires every key to hash to the same slot, which would force the region key, every merchant key, and every seller key in Mumbai onto a single shard.

Keep each budget on its natural shard and avoid cross-slot transactions by enforcing the attempt contract from Section 1. The gateway sends one batched `CheckAndConsume` RPC containing the region, request deadline, and the three `(rule_id, subject_id, cost)` items. The regional limiter validates the batch, maps each key to its Redis primary via a cached Cluster slot map (rebuilt automatically on `MOVED` redirects or topology updates), and fans out the three Lua scripts in parallel. Each shard returns `ALLOW`, `DENY(retry_after_ms)`, or `UNAVAILABLE`.

![Three independent balance updates for one catalogue search. Mumbai spends 10 from 100, Aravali spends 10 from 20, and the seller has zero. The gateway returns 429.](assets/01-distributed-rate-limiter/07-search-charges.svg)

(1) The region and merchant primaries both debit `10` work points (`100 → 90` and `20 → 10`) and return `ALLOW`.

(2) `rl:mum:search-seller:seller42` is at `0` and returns `DENY`. The gateway returns `429 Too Many Requests`, and the two earlier debits stand under the attempt contract.

When several budgets deny the same search, return the largest `retry_after_ms` as the earliest time all reported deficits could clear (assuming no competing traffic). A confirmed `DENY` always takes precedence over an `UNAVAILABLE` result on another rule, so the gateway uses its degraded search capacity only when no rule has explicitly denied the request.

Parallel fan-out minimizes tail latency (one shard round trip instead of three). If a single abusive seller repeatedly exhausts their account and drains shared merchant or regional work points on denied attempts, checking the narrowest key first would save broader debits only at the cost of extra sequential round trips; Section 7 shows how to shed repeated denials locally before they reach Redis. If a workload truly requires all-or-nothing charging across unrelated keys, it cannot rely on independent Redis slots and needs either one transactional owner or a two-phase reservation protocol. [Redis Cluster multi-key operations](https://redis.io/docs/latest/management/scaling/)

### Request amplification and latency

Because 90% of interactive traffic is search and every search triggers three balance checks, peak check volume is nearly triple the incoming request rate:

```text
Listing checks    35k/s × 1 check  =  35k checks/s
Search checks    315k/s × 3 checks = 945k checks/s
Global peak                        = 980k checks/s  (490k checks/s per region)
```

Batching all three search rules into one gateway-to-limiter RPC saves gateway hops, while the limiter still waits for three independent shard responses. Parallel fan-out amplifies tail latency: if each of three independent shard calls finishes within `5 ms` `99%` of the time, all three finish within `5 ms` together only `0.99³ ≈ 97.0%` of the time. Reaching `99%` combined within `5 ms` requires each individual shard to hit roughly `0.99^(1/3) ≈ 99.67%` within `5 ms` (and real latency is often worse when shards share network or CPU pressure).

To hold total added latency under `10 ms` p99 at the gateway, start with a `2 ms` gateway budget and an `8 ms` RPC deadline, capping the Redis store phase at `5 ms` (bounded by remaining RPC time). Instrument gateway queuing, limiter routing, and per-shard execution separately, and verify the combined gateway p99 under peak load and shard failover.

---

## 7. Deep dive: shard load and hot keys

### Redis throughput and memory sizing

At `490k` checks/s per region, a single Redis primary saturates well before peak. Suppose a benchmark of the actual Lua debit script, key mix, and denial ratio holds `50,000` checks/s per primary within the `5 ms` p99.67 store budget. Plan for `60%` target utilization (`30,000` checks/s per primary) so every primary keeps headroom for failover catch-up, slot resharding, and unexpected bursts. Each primary pairs with one standby replica that handles single-node failover without shifting slots onto the remaining primaries.

Estimate live keys per region from successful writes within each key's retention lifetime. In Mumbai at peak, `17.5k` listing attempts/s over `20 s` is `350k` attempts (assume `300k` distinct live listing keys), and `157.5k` search attempts/s over `60 s` is `9.45M` attempts (assume `1.65M` distinct live seller-search keys plus `~50k` merchant and shared search keys):

```text
Checks per region         980k checks/s × 50%                    = 490k checks/s
Planned primary capacity  50k checks/s × 60%                     = 30k checks/s
Primaries per region      ceil(490k / 30k)                       = 17 minimum
Primaries total           2 regions × 17                         = 34 minimum (68 nodes with 1 replica each)

Live keys per region      300k + 1.65M + 50k                     = 2.0M keys  (4.0M across both regions)
Primary dataset / region  2.0M keys × 200 B/key                  = 400 MB     (~24 MB per primary)
Global dataset            800 MB primaries (1.6 GB with replicas)
Intra-region bandwidth    490k checks/s × 200 B round-trip       ≈ 98 MB/s    (~0.8 Gbps; ~46 Mbps/primary)
```

At roughly `24 MB` of bucket data and `46 Mbps` of network traffic per primary, command throughput (CPU) sets the size of the regional Redis cluster well before memory or network bandwidth does. Sustaining `30k` to `50k` Lua checks/s per primary within the `5 ms` store budget also relies on the `20` regional limiters pooling and pipelining commands over persistent connections instead of letting every gateway pod open separate sockets to every shard. The `200 B/key` figure is an illustrative payload-plus-overhead estimate; measure actual memory on your Redis version and provision separately for process overhead, allocator fragmentation, replication buffers, and sale growth. (Cross-checking against Section 2's mental estimate of `300k` attempts/s gives `30k + 810k = 840k` checks/s globally, or `14` primaries per region.) The `34`-primary floor also assumes traffic spreads evenly across slots, which breaks as soon as one key gets hot.

### Load on one shared key

Because Redis Cluster routes every operation for a key to the single primary owning its slot, adding empty shards gives zero relief to one hot key. In Mumbai, the regional search key (`rl:mum:search:region`) alone receives `157.5k` checks/s at peak, which would saturate at least `ceil(157.5k / 30k) = 6` dedicated primaries on its own even with no other keys sharing them. A single large merchant can overload a shard too: suppose Aravali Home sends `60,000` search checks/s in a skewed sale burst.

![Aravali sends 60k checks per second. A single owner crosses its 30k planning line. Three shares fit at 20k each under a balanced split, but a 40k/10k/10k split still overloads one.](assets/01-distributed-rate-limiter/08-hot-key.svg)

(1) One owner for `rl:mum:search-merchant:aravali` absorbs all `60k` checks/s, exceeding its `30k` planning ceiling by `30k` checks/s regardless of how many idle primaries exist in the cluster.

(2) Splitting the budget across three disjoint keys (assigned to three ingress zones or limiter groups) brings each primary down to `20k` checks/s under balanced routing, leaving `10k` checks/s of headroom.

(3) If traffic skews `40k / 10k / 10k` across those ingress groups, primary `P1` still crosses its `30k` ceiling while `P2` and `P3` sit underutilized, and callers routed to `P1` can receive `429` while `P2` still has unspent allowance.

Three mechanisms address hot keys, each with a distinct trade-off. When a key is mostly rejecting abusive retries (such as an exhausted seller hammering search), a local denial prefilter caches the confirmed `DENY` on the limiter for a short TTL (for example, `200–500 ms` or until `retry_after_ms`) to shed repeat checks before they hit Redis. Only cache denials if rejecting an occasional request that would have passed after a quick refill or rule change is acceptable, and invalidate cached entries whenever a rule changes (Section 8). Dropping half of Aravali's `60k` attempts only brings its primary down to `30k`, leaving zero room for co-located keys, and prefiltering does nothing when traffic is mostly legitimate and admitted.

When traffic is mostly admitted and the contract forbids short-term burst shifting or unused local inventory, split the allowance into disjoint static shares by partitioning both burst capacity and refill rate across `K` independent keys whose sums equal the original limit. For instance, split a `24,000`-point burst and `12,000` points/s refill into three shares of `8,000` burst and `4,000` points/s each. Total admitted traffic stays within the original allowance with zero cross-shard coordination, at the cost of stranded capacity and uneven shard load whenever ingress traffic skews.

For ultra-hot shared keys like `rl:mum:search:region` (`157.5k` checks/s), let each of the `20` regional limiters acquire pre-paid local token leases in small batches from Redis (for example, `500` work points, or `50` ten-point queries, per lease) and spend them in memory before requesting the next batch. Leasing `50` queries at a time collapses `157.5k` Redis checks/s into `~3,150` Redis ops/s (`157.5k / 50`) and lets busy limiters draw dynamically from one shared pool without stranding quota across static zones. Because Redis debits each `500`-point batch before issuing it, total admitted points across all limiters stay within the Redis bucket's cap; the bound `20 × 500 = 10,000` work points (`1,000` queries, or `~6 ms` of peak regional search traffic) instead caps unspent points stranded if a limiter crashes or goes idle, plus short-window burst shifting if one limiter spends an earlier lease alongside another limiter's fresh batch. Keep lease TTLs short (`100–200 ms`) so idle limiters do not hold unused points. (A post-paid alternative admits locally against a cached count and flushes `INCRBY` deltas to Redis every `100 ms`; that avoids stranded idle leases, but permits true cap overshoot bounded by `sync_interval × arrival_rate` during a sudden spike.)

> [!TIP]
> Use static sharded shares when zero burst shifting and simple per-zone accounting matter more than skew-induced denials. Use pre-paid local token leases for ultra-hot shared caps where you want dynamic pooling and strict total-cap enforcement with only milliseconds of stranded or shifted burst (Section 9 adapts pre-paid leases with durable accounting for cross-region exports), and reserve post-paid async sync for best-effort limits that tolerate temporary cap overshoot.

---

## 8. Deep dive: regional fallback and policy updates

### Search during an outage

If a regional Redis cluster becomes unreachable, returning `503` for every catalogue search knocks out browsing during a sale, while blindly failing open (forwarding every search unchecked) can push the catalogue backend into cascading overload. Instead, keep listing updates fail-closed (`503`) and switch catalogue search to a bounded fail-degraded local allowance while Redis outcomes are `UNAVAILABLE`.

Suppose the catalogue search team reserves `6,000` additional work points/s specifically for degraded traffic. Budget for the maximum concurrent live gateway count, including deployment rollout overlap (say, `60` live gateway processes). Assign each gateway `100` work points/s (`10` ten-point queries/s in steady state) and keep the sum of all `60` gateways' startup bursts within a separate backend burst reserve.

Treat this degraded ceiling as *additional* traffic on top of normal load, because during a partial Redis outage some gateways still reach healthy shards while others switch to fallback, and timed-out scripts may already have debited a shared balance. Start replacement gateways with empty fallback buckets (or pace startup refill) so crash-restart loops cannot mint fresh fallback bursts. Once a gateway exhausts its local degraded allowance, return `503 Service Unavailable`. This design protects the catalogue service at reduced throughput while temporarily relaxing per-seller and per-merchant fairness until Redis recovers.

### Publishing and activating a change

During a sale, an operator tightens Meera's listing update rule from burst `10` / refill `1` every `2 s` (`revision 42`) to burst `4` / refill `1` every `6 s` (`revision 43`). Pushing the new parameters directly to gateways without coordination lets updated gateways enforce `43` while lagging gateways continue debiting the same seller bucket under `42`.

#### Policy database and revision keys

Two operators can edit the same rule concurrently, and published rules must survive restarts, so store policy definitions in a durable relational database. To make a sale tightening take effect cleanly without changing an entire region in one step, activate revisions by cohorts of seller keys (for example, `1,024` deterministic cohorts `p0` to `p1023` computed from `hash(seller_id) % 1024`, placing roughly `60` cohorts on each of the `17` primaries so no single cohort creates a hot slot).

![Three policy SQL tables show the published revision, immutable revisions, and desired revision by cohort. A separate Redis layout shows the rule and seller bucket in the same slot.](assets/01-distributed-rate-limiter/14-policy-record-keys.svg)

Publish a new policy in one SQL transaction: insert the immutable row into `rule_revision` and advance `rule_head.published_revision` with a compare-and-swap condition matching the operator's expected revision (`WHERE rule_id = 'listing-update' AND published_revision = 42`). If a concurrent operator already published `43`, the update affects zero rows, the transaction aborts, and the second operator reloads before re-editing.

`rule_activation` records the intended cutover (`effective_at_utc = 06:40Z`, which is `12:10 IST` on the sale date) for Mumbai cohort `p17`. Enforcing that cutover atomically on Redis extends Section 5's bucket layout and check RPC in three places. First, include `{mum-p17}` in bucket keys from launch (`rl:{mum-p17}:listing-update:seller42`) so live buckets never need key migration; `{mum-p17}` is the **hash tag** Redis Cluster hashes to choose a slot, placing the cohort's revision key (`rl:{mum-p17}:revision:listing-update`) and its seller buckets on the same slot so one Lua script checks the active revision before reading or creating a bucket ([Redis hash tags and same-slot operations](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)). Single-subject shared keys and static shares follow the same pattern using their own tag (`rl:{mum-search-region}:search:region` paired with `rl:{mum-search-region}:revision:search`, or per-share tags such as `{mum-aravali-s1}`), so every bucket still co-locates with its revision key. Second, store `rev` alongside `balance_units` and `last_refill_ms` inside each bucket value (in the figure above, `balance_units = 18,000` is `3` tokens × `6,000` subunits/token under `rev = 43`). Third, attach the gateway's cached `rule_revision` to each `CheckAndConsume` item and return `POLICY_MISMATCH(active_revision)` whenever a check carries a stale revision.

Gateways, regional limiters, and balance owners fetch and stage `revision 43` (plus its `12:10:00` cutover) on push notification, with periodic polling reconciliation catching missed notifications and process restarts. Before enforcing a risky tightening during a live sale, operators can stage `43` in per-rule shadow mode (evaluating and logging hypothetical `429` rates alongside active `42` without blocking sellers) before flipping enforcement on. Delay the cutover if staging cannot be confirmed on the balance owner. Once the owner activates `43` in Redis, it rejects any earlier revision even if its clock later steps backward, while retaining both `43` and `42` parameters long enough to migrate existing balances. As soon as a regional limiter learns that `43` is active (via notification or a `POLICY_MISMATCH`), it also drops cached denials and invalidates or clamps any in-memory local token leases for that rule so no limiter keeps spending pre-leased work points under old limits.

![Revision 43 is published and staged. The balance owner activates it at 12:10:00, clamps Meera's available balance from six to four, and denies an old-revision check before it can debit.](assets/01-distributed-rate-limiter/12-policy-activation.svg)

(1) Publish `revision 43` to Policy SQL while the balance owner still enforces `42`. Gateways fetch `43` and the owner stages `43` alongside its `12:10:00` cutover time.

(2) At `12:10:00`, the owner activates `43`. On the first current check, Meera's saved balance of `5` at `12:09:58` earns `1` unit over those two seconds under `42`, clamps from `6` to the new capacity `4`, spends `1`, and saves `3` (`18,000` subunits) under `rev = 43`.

(3) At `12:10:01`, a lagging gateway still sending `42` receives `POLICY_MISMATCH` before the script touches the bucket. At `12:10:06`, a check carrying `43` adds `1` refilled unit (`6 s` at `1/6s`), spends `1`, and saves `3`.

### Outstanding balances and old expiry

When a seller returns after the cutover with a record saved under `42`, applying the new slower rate across the entire elapsed gap would rewrite credit earned before the sale began. Instead, compute refill in two segments: accrue from `last_refill` to `cutover` at the old rate (`42`), clamp to the new capacity (`4`), and then accrue from `cutover` to `effective_now` at the new rate (`43`). Persist the migrated balance with `rev = 43` and the new expiry on a successful debit.

Tightening a rule also lengthens its empty-bucket fill time (`20 s` under `42` becomes `24 s` under `43`), which creates an expiry edge case. Suppose a seller drained their bucket at `12:09:59` under `42`; its original `20 s` TTL expires at `12:10:19`, when the bucket has accrued only `0.5` units before cutover plus `19 / 6 ≈ 3.17` units after cutover (`3.67 < 4`). If the seller returns at `12:10:20`, the key is missing, yet treating it as a full `4` leaks unearned tokens (and an even slower target rate would leak more). During a tightening window (`cutover` to `cutover + new_fill_time`), treat any missing key (or any key whose stored revision predates the retained predecessor) as starting from `0` at the cutover and accruing at the new rate: at `12:10:06` it has `1` unit, and by `12:10:24` it starts full (`4`). Some idle sellers temporarily receive a smaller initial burst for `24 seconds`, while active sellers whose records stayed alive carry forward their earned credit. Apply this zero-at-cutover guard only when the fill time lengthens or capacity tightens; during a loosening change (such as a rollback from `4` / `1/6s` back to `10` / `1/2s`, where fill time shrinks from `24 s` to `20 s`), an expired old record already completed its longer refill, so a missing key should start at the old full capacity (`4`) at cutover and accrue at the faster new rate (or start directly at full `10` if the product permits an immediate burst).

On `POLICY_MISMATCH`, refresh the local policy snapshot and retry only the item that returned the mismatch (within its request deadline), because the owner rejected it before debiting; a timeout remains ambiguous and must not be retried automatically. If a primary fails over during activation, reconcile its `rl:{mum-p17}:revision:*` key against Policy SQL using the original `effective_at_utc` before routing checks to it, returning `UNAVAILABLE` until activation state is confirmed (using the promotion timestamp as a fresh cutover would accrue extra time at the old rate).

To roll back `43`, publish `revision 44` carrying `42`'s parameters rather than reverting the head pointer to `42`, because reusing `42` would allow requests still carrying stale `42` snapshots to look current. If Policy SQL or its distribution channel becomes unreachable, keep serving the last confirmed active revision up to Section 1's `15-minute` staleness window while monitoring stale-region drift, mismatch spikes, and per-cohort `429`, `503`, and p99 latency.

---

## 9. Deep dive: strict hourly settlement export quota

The regional Redis design in Sections 3 through 8 deliberately accepts brief undercounting on failover and keeps Mumbai and Hyderabad completely separate. Settlement report exports have the opposite contract: Aravali Home may approve at most `10,000` jobs per IST hour across Mumbai and Hyderabad combined, even during node crashes and cross-region network partitions, and a retried request with the same key must return the original job for at least `24 hours`.

### Public API and single durable approval owner

Expose `POST /settlement-exports` with a required `Idempotency-Key` header. An approved new request (or a matching retry) returns `202 Accepted` with the committed `job_id`; reusing the same key with different parameters returns `409 Conflict`; hitting a confirmed hourly cap returns `429 Too Many Requests` with `Retry-After` pointing to the next IST hour; and an unverifiable allowance returns `503 Service Unavailable`.

Aravali's hourly cap applies to `[14:00, 15:00) IST`, stored under its unambiguous UTC start instant (`08:30Z` on the sale date) so DST or regional timezone formatting never collides keys. The quota counts committed approvals assigned to the hour of the admission decision, independent of when report execution finishes or what timestamp the client sent.

Start with the simplest correct architecture: one durable approval owner per merchant. Both Mumbai and Hyderabad gateways forward Aravali's `POST /settlement-exports` calls to that single owner, which checks the remaining hourly budget, records the idempotency key, and creates the export job inside one ACID transaction. Stop here whenever cross-region approval latency and unavailability during an inter-region partition are acceptable. Add regional grants (below) only if both Mumbai and Hyderabad must keep approving some exports locally while disconnected from each other.

#### Export database and hourly budget key

Redis with asynchronous replication can lose a recent debit on failover and allow Aravali to exceed `10,000`. Use a quorum-replicated transactional SQL database (such as PostgreSQL with synchronous quorum replication, CockroachDB, or Spanner) so a commit is acknowledged only after surviving on a majority of voting replicas, and a new leader preserves all committed writes while fencing out any stale leader. Route both fresh approvals and retries whose previous outcome is unknown to the current leader.

Suppose Aravali has `1` right remaining in the `14:00 IST` hour (`9,999` spent) and two exports reach different gateways at the same instant.

![The SQL hourly budget table shows two rows for Aravali in adjacent hours. Merchant and UTC hour start form the primary key. Only the 08:30 UTC row changes from 9,999 to 10,000 spent.](assets/01-distributed-rate-limiter/15-hourly-budget-row.svg)

The composite primary key `(merchant_id, hour_start_utc)` (including the calendar date) gives Mumbai and Hyderabad one authoritative row per merchant per hour while keeping adjacent hours independent. Lock the row (`SELECT ... FOR UPDATE`) and check `spent < cap`, or execute a conditional `UPDATE merchant_hour_budget SET spent = spent + 1 WHERE merchant_id = $1 AND hour_start_utc = $2 AND spent < cap` and verify that one row was updated. The losing concurrent transaction observes `spent = 10,000`, creates no job, and returns `429`. [Transaction isolation and concurrent updates](https://www.postgresql.org/docs/current/transaction-iso.html)

### Reserving regional grants

With a single owner in Mumbai, an inter-region link failure stops Hyderabad from approving any Aravali exports because Hyderabad cannot prove how many rights remain. To let both regions continue approving locally during a partition without violating the global `10,000` cap, split quota into disjoint regional grants reserved in advance from a durable global grant allocator.

Decide explicitly where the allocator's voting replicas live, because two regions alone cannot form a region-fault-tolerant quorum. To let Hyderabad keep drawing from the unallocated `2,000`-right free pool even if Mumbai fails completely, deploy the allocator across three regions using a lightweight third witness/arbiter region (for example, Mumbai, Hyderabad, and Bengaluru, where any 2-of-3 quorum commits). If keeping allocator commits inside one region is preferred for simplicity, run a 3-AZ quorum in Mumbai and accept that a full Mumbai outage pauses *new* grant reservations while Hyderabad drains its pre-reserved `4,000` local rights until the allocator recovers or fails over manually.

#### Allocator and regional grant keys

When Mumbai requests `4,000` rights for `14:00 IST`, the allocator must reserve them durably before any competing Hyderabad request can claim them, and grant delivery must tolerate retries after either side commits.

![Columns and sample rows for the allocator's hourly budget and quota grant, and Mumbai's local grant. The grant ID links the two copies, and the local index is ordered by merchant, hour, and status.](assets/01-distributed-rate-limiter/16-grant-record-keys.svg)

In one allocator SQL transaction, insert `quota_grant` (`G-MUM-1`, uniquely keyed by `allocation_request_id = alloc-M1`) and increment `merchant_hour_budget.reserved_or_spent` only if `reserved_or_spent + size ≤ cap`. If Mumbai retries `alloc-M1` after a lost reply, the unique constraint detects the duplicate, verifies that merchant, hour, destination region, and size match, and returns the existing `G-MUM-1` without incrementing again (any parameter mismatch aborts).

Mumbai installs `G-MUM-1` into its own quorum-replicated `local_grant` table with `grant_id` as primary key (`INSERT ... ON CONFLICT DO NOTHING`), so redelivering `G-MUM-1` never resets `remaining`. A composite secondary index on `(merchant_id, hour_start_utc, status)` finds `OPEN` local grants for a merchant and hour, and spending or closing locks the selected row by `grant_id`.

Now trace what happens when both regions hold `4,000`-right grants and Mumbai loses contact with the allocator after reporting `3,000` spends.

![Aravali's 10,000 rights shown as aligned bars. Mumbai gets 4,000, Hyderabad gets 4,000, and 2,000 remain free. After Mumbai reports 3,000 and disconnects, the other 1,000 stay reserved until durable close.](assets/01-distributed-rate-limiter/09-grants.svg)

(1) At issuance, Mumbai holds `4,000` rights (`G-MUM-1`), Hyderabad holds `4,000`, and `2,000` stay free at the allocator.

(2) Mumbai reports `3,000` spends, then the cross-region link fails. Because Mumbai may still be spending locally against its healthy local SQL quorum, the allocator must continue reserving all `4,000` rights. Hyderabad can spend its own `4,000` and request from the `2,000` free pool if it can reach the allocator, but can acquire zero rights from Mumbai's `1,000` unspent remainder.

(3) Grants close when exhausted, when the allocator requests rebalancing from an idle region, or when the hour ends. To return unused rights, Mumbai first durably transitions `local_grant` to `CLOSED` with `final_spent = 3,000` in its local SQL store, then reports that closure to the allocator. In one transaction, the allocator flips `quota_grant` from `OPEN → CLOSED` and subtracts the `1,000` unused rights from `reserved_or_spent` (now leaving `3,000` free). Replaying the close report sees `CLOSED` and leaves the budget unchanged.

> [!IMPORTANT]
> For every merchant and hour, `sum(OPEN grant sizes) + sum(CLOSED final_spent) + direct allocator approvals ≤ cap`. Progress heartbeats guide replenishment sizing, but only a durable local close makes unused rights safe to allocate elsewhere.

A delayed grant delivery can never reopen a `CLOSED` local grant. If a local spend races with a local close, the row lock on `local_grant` serializes them: either the spend commits first and is included in `final_spent`, or it observes `CLOSED` and fails over to another open grant. During a partition, unspent rights in a disconnected region stay stranded until connectivity returns or the hour ends; reclaiming unconfirmed rights early would allow both regions to spend the same rights. Grants for the `15:00` hour carry a new `hour_start_utc` key and never inherit unused rights from `14:00`.

### Committing a job and retrying across the hour

If Mumbai approves an export at `14:59 IST` and the HTTP `202` reply drops on the network, a naive retry at `15:05 IST` (possibly routed through Hyderabad after failover) would look like a fresh request and consume a second right from the `15:00` hour. To prevent double-spending, the client SDK generates an `Idempotency-Key` prefixed with the origin region chosen for the first attempt (such as `mum:E42`) and reuses that exact string on every retry. Even if failover sends the retry to a Hyderabad gateway, the `mum:` prefix routes the lookup deterministically back to Mumbai's admission store instead of spending a Hyderabad grant. If Mumbai is unreachable during the retry, Hyderabad returns `503` for `mum:E42` rather than risking a duplicate job, while new exports initiated with a `hyd:` prefix can still spend Hyderabad's local grants.

External REST callers that send plain opaque UUIDs instead of SDK-prefixed keys hit a fundamental CAP trade-off. Without an origin prefix, gateways can hash `(merchant_id, idempotency_key)` deterministically to one owning region (which deduplicates arbitrary UUIDs cleanly during normal operation, but causes roughly half of *new* exports to fail closed with `503` when one region is unreachable), or require callers to target region-specific endpoints with origin-prefixed keys so new exports always commit locally in a healthy region while only in-flight retries to a down region fail closed.

#### Approval and job keys

Consuming a grant right in one transaction and writing the idempotency record in a second transaction would leave a crash window where a retry spends twice. Trace a single approval transaction starting with `G-MUM-1` open at `1,001` remaining rights (`2,999` spent).

![SQL rows link grant G-MUM-1, approval (aravali, mum:E42), and pending job J-901. The unique retry key and the charged hour occupy separate columns.](assets/01-distributed-rate-limiter/17-approval-record-keys.svg)

`export_approval` uses `(merchant_id, idempotency_key)` as its primary key without an hour segment, so a retry arriving after the hour flips still finds the original row. `hour_start_utc` is stored as a value recording which hourly budget paid, `request_hash` binds the key to the original export parameters, and `retain_until` marks the 24-hour retention floor (`14:59 IST` = `09:29Z`, so `D+1 09:29Z` is 24 hours later).

In one ACID transaction on Mumbai's admission SQL database: check `(merchant_id, idempotency_key)` first; if absent, decrement `local_grant.remaining` (`1,001 → 1,000`), insert `export_approval`, and insert `export_job` (`J-901`, `PENDING`). A concurrent duplicate insert hits the primary key conflict and rolls back its grant decrement cleanly; in the single-owner design without regional grants, the same transaction updates `merchant_hour_budget` directly and leaves `grant_id` null. Report workers poll or stream `export_job` only after commit, and deduplicate external report publication or notifications by `job_id` across worker retries.

![The Mumbai store commits job J-901 at 14:59 IST. Its response is lost. A Hyderabad gateway routes the same key to Mumbai at 15:05 and gets J-901.](assets/01-distributed-rate-limiter/10-export-retry.svg)

(1) At `14:59 IST`, Mumbai commits `J-901` (charging `1` right from the `14:00` hour) and sends `202 Accepted`, which is lost in transit.

(2) At `15:05 IST`, the client retries `mum:E42` via Hyderabad. Hyderabad forwards the lookup to Mumbai, which checks `export_approval` *before* checking any `15:00` allowance, verifies `request_hash`, and returns `202 Accepted` with `J-901` while spending zero `15:00` rights.

Assign the charged hour at the admission decision (conditional on commit) by sampling the server clock *after* acquiring the row lock on `local_grant` or `merchant_hour_budget`; a timestamp sampled before waiting for the lock could still reflect the previous hour. If the locked row belongs to an expired hour, restart the check against the current hour. Assume admission servers maintain a bounded clock error (for example, `±20 ms`), and pause fresh approvals while the uncertainty interval straddles the hour boundary (`[14:59:59.980, 15:00:00.020)`). An approval decided at `14:59:59.950 IST` then unambiguously belongs to `14:00` even if its quorum commit completes milliseconds after `15:00:00` (a strict commit-time contract would require commit-timestamp guarantees from the database).

When a region exhausts its local grants, return `503` if the allocator is unreachable or if remaining rights are held open by the other region with unknown spend status. Return `429` with `Retry-After` pointing to the next IST hour only when the allocator confirms that all `10,000` rights are spent.

### Export transaction and storage sizing

Allocating one right at a time would add a cross-region allocator commit to every approval. Regional grants keep every approval commit local while amortizing allocator reservations across each grant batch. Using Section 2's busiest-minute rate and assuming `256 B` per retry record (including primary key and index share):

```text
Regional approval commits     ≈ 1,670/s across both regions, before retries
Grant reservations (1k/grant) ≈ 1,670 / 1,000 = 1.67/s at 100% grant use (3.34/s at 50%)
24-hour retry lookup data     6M results × 256 B/result ≈ 1.54 GB
```

Simultaneous refills at the top of an hour can spike allocator traffic well above the amortized `1.67/s` average, so stagger replenishment thresholds (for example, request a refill when remaining drops below `25%`) and benchmark top-of-hour bursts separately. If a single large merchant submits a burst that creates row-lock contention on one `local_grant` row in Mumbai, hold `2` to `4` concurrent `OPEN` local grant rows for that merchant in the region and pick one by hash of the request key. Size the `export_job` table, WAL/transaction logs, and quorum replicas separately. Larger grants cut allocator traffic and extend partition survival, at the cost of stranding more rights if one region disconnects.

At `6M` retry records per day (`~70` rows/s average expiry rate and `~1.54 GB` active), clean up expired `export_approval` rows deliberately. Running an unindexed purge or massive bulk `DELETE` stalls autovacuum and bloats indexes; either delete in small indexed batches on `retain_until` (tuned autovacuum handles `~70` deletes/s easily on a `1.54 GB` table) or embed the UTC creation day in the key (`mum:20261210:E42`) so daily partitioned tables preserve single-partition primary-key uniqueness without a midnight cross-partition duplicate race and drop expired days instantaneously with `DROP TABLE`.

---

## 10. Full evolved architecture and growth stages

Putting the regional interactive path (Sections 3 through 8) and the strict cross-region export path (Section 9) together produces two distinct data planes served by one off-path policy control plane.

![Mumbai and Hyderabad gateways use regional limiters and Redis for catalogue traffic. Both regions handle local settlement exports, while an export owned by Mumbai routes there from Hyderabad. Policy updates and three-region quorum grants travel outside the local approval path.](assets/01-distributed-rate-limiter/11-architecture.svg)

(1) Meera's search reaches a Mumbai gateway, which authenticates her, reads its cached policy snapshot, and sends one batched `CheckAndConsume` call to the Mumbai regional limiter. The limiter checks the three balances in parallel on Mumbai's Redis primaries. On `ALLOW` from all three, the gateway forwards to the catalogue service; a confirmed `DENY` returns `429` directly, and an `UNAVAILABLE` result (with no known denial) switches search to the gateway's bounded degraded reserve.

(2) Fresh Mumbai exports commit locally against Mumbai's Export admission DB using local grants (`Local exports`), and Hyderabad handles `hyd:` exports locally too. When a retry carrying `mum:E42` arrives in Hyderabad after failover, the `mum:` prefix routes it to Mumbai's Export admission DB, which looks up `export_approval`, finds `J-901`, and replies `202 Accepted` without spending a `15:00` right. Grant exchanges with the three-region quorum Global grant allocator stay off the per-request approval path.

(3) Policy snapshots flow asynchronously from Policy SQL to gateways and regional limiters (and stage revisions plus cutovers on balance owners). Local caches are derived state; authoritative balances, active revisions, grants, and approvals live in their dedicated stores.

### Authoritative stores vs. derived state

| State | Authoritative store | Derived or cached copies | Failure / loss semantics |
| --- | --- | --- | --- |
| Regional interactive balances | Active Redis Cluster primary for `{region-cohort}` slot | Async Redis replica; short-lived local denial cache or pre-paid token leases | Failover can undercount recent debits; eviction forbidden (`noeviction`) |
| Policy rules & cutovers | Policy SQL (`rule_head`, `rule_revision`, `rule_activation`) | Gateway/limiter snapshots; staged Redis revision keys | Serve last confirmed revision up to `15 min`; invalidate local caches/leases on activation; reconcile promoted primaries against original `effective_at_utc` |
| Global export reservations | 3-region quorum Allocator SQL (`merchant_hour_budget`, `quota_grant`) | Regional progress reports (advisory only) | Witness quorum survives single-region outage; unclosed grants stay reserved during partitions; zero over-admission |
| Local export approvals & jobs | Regional admission quorum SQL (`local_grant`, `export_approval`, `export_job`) | Client SDK retry cache | Durable across node crashes; `Idempotency-Key` guarantees single spend across retries |

### Evolution stages

Start minimal and add each component only when measured pain triggers it:

| Stage | Measured trigger | Architectural change |
| --- | --- | --- |
| 1. Single-fleet launch | One gateway stack, modest regional QPS (`< 30k` checks/s), single-owner exports acceptable | Gateways call one Redis primary (+ replica) directly in-process via `EVALSHA`; single durable SQL owner handles exports. |
| 2. Multi-fleet & partitioned regional scale | Multiple gateway stacks or regional checks exceed one primary (`> 30k` checks/s) | Extract dedicated regional limiter service; shard Redis Cluster across `17+` primaries per region with `{region-cohort}` hash tags from launch. |
| 3. Hot-key & outage hardening | One shared region/merchant key nears `30k` checks/s, or Redis brownouts threaten search uptime | Add short-lived local token leases (or static shares where zero overshoot is mandatory), local denial prefilters, and bounded fail-degraded search budgets. |
| 4. Partition-tolerant multi-region exports | Cross-region approval latency or inter-region link outages violate export availability | Introduce global grant allocator, per-region quorum admission SQL stores, and origin-prefixed idempotency keys (`mum:E42`). |

---

## 11. Operations, rollout, cost, and ownership

### Failure modes and diagnosis

| Symptom | First checks | Action |
| --- | --- | --- |
| Search p99 rises only in Mumbai | Per-primary command latency, check rate, batch p99, and hot-key metrics | Isolate unrelated traffic from the hot slot. If one key saturates a primary, enable local denial prefiltering, local token leases, or disjoint shares where the contract permits. |
| A new primary admits a burst after failover | Promotion timestamp, replication offset gap, `expired_keys` vs. `evicted_keys`, active revision key | Distinguish an unreplicated debit from premature eviction or a missed revision reconciliation; confirm `noeviction` is set and extra admissions fit regional incident tolerance. |
| Gateway `429` rises while backend demand falls | Decision reason and active revision, per-share exhaustion, partial search charges, policy skew | Identify whether a real quota ran out, a static share stranded quota, or a bad policy activated before raising limits. |
| Search stays up while limiter errors spike | Fallback work points/s and startup bursts, live gateway count, catalogue in-flight concurrency | Verify that normal traffic reaching healthy shards plus fallback traffic stay within the catalogue's reserved capacity. |
| Policy edits stall or `POLICY_MISMATCH` spikes | Policy SQL reachability, region active-revision lag, staleness-window timer | Keep serving last confirmed rules within the `15-minute` staleness window; halt new cutovers until staging succeeds across all cohorts. |
| Exports return `503` in one region | Local SQL quorum health, remaining local grant rights, allocator reachability, server clock error bound | Keep spending valid local grants where healthy; never release unclosed grants from another region while partitioned. |
| Retries of an acknowledged export spend new rights | Owning region prefix, `(merchant_id, idempotency_key)`, `request_hash`, approval transaction atomicity | Inspect cross-region routing on the key prefix and verify `export_approval` lookup runs before any current-hour grant check. |

### Phased rollout and migration

Roll out regional limiter changes by cohorts of seller keys, using the exact same cohort hash function at every gateway. First run the candidate path in shadow mode by mirroring admission decisions and measuring per-key, per-rule disagreements. Remember that if several gateways previously kept independent local counters, those local histories cannot reconstruct one exact shared balance; either start the newly shared cohort conservatively or replay from a complete admission log and checkpoint.

Before cutting a cohort over to a new owner, stage policies and connections on the target path while other cohorts keep serving normally. For the moving cohort, stop sending new checks to the old owner and drain in-flight checks before the new owner starts accepting debits, holding arriving requests only within their existing deadlines. If the drain cannot complete inside that deadline budget, keep the old owner authoritative and postpone the cutover. Rollback executes the same handoff in reverse. Compare `429`, `503`, and added p99 against a control cohort still on the old path before widening rollout.

Launch settlement exports with the single durable owner. If regional grants become necessary later, migrate one merchant at a clean IST hour boundary so you do not have to carry forward mid-hour approvals or fence out in-flight single-owner writers before issuing grants. Keep pre-migration idempotency keys routed to their original owner throughout the 24-hour retention window, and assign post-migration keys a distinct region-prefixed routing namespace.

### Cost model

Under the balanced regional estimate (`490k` checks/s per region at `30k` checks/s planned per primary), `34` primaries plus `34` replicas require `68` Redis instances across both regions:

```text
Regional Redis fleet   68 instances × instance-hour price
Average regional rate  980k peak / 3 ≈ 327k checks/s ≈ 1.18B checks/hour
Illustrative run rate  68 × $0.20/instance-hr = $13.60/hr (~$9,800/month)
Illustrative unit cost $13.60 / 1.18B         ≈ $11.50 per billion checks (~$0.012 per million)
```

Plug in your actual memory/CPU instance pricing (remembering each primary holds only `~24 MB` of live bucket data, so small high-clock CPU nodes fit well), and budget separately for gateway/limiter compute, cross-AZ network transfer, and hot-key isolation headroom once benchmarks expose real skew. For exports and policies, the durable footprint is small by comparison: one HA Policy SQL cluster, one HA Allocator SQL cluster, and two regional HA admission SQL clusters holding `~1.54 GB` of active 24-hour retry rows plus job logs. Measure regional approval transactions and global allocator reservations separately because larger grant batches amortize only the allocator side.

### Team boundaries and real-world comparisons

| Owner | Contract |
| --- | --- |
| Gateway and identity team | Derive verified seller and merchant subjects from authenticated sessions, propagate request deadlines, enforce region-prefix routing on export retries, and map admission outcomes to HTTP responses (`429`, `503`, `Retry-After`). |
| Rate-limiting platform team | Own regional balance semantics, Lua scripts, Redis shard routing, hot-key mitigation, policy publication and cohort activation, degraded fallback accounting, and the `10 ms` p99 admission SLA. |
| Catalogue and search teams | Calibrate search work-point costs and burst sizes from backend measurements, enforce in-flight concurrency limits, and reserve backend capacity for degraded search fallback. |
| Settlement report team | Own the hourly export contract, durable admission, idempotency retention, and report execution; the team operating the allocator owns grant conservation and partition recovery. |

Production rate limiters choose different points along the same latency, state, and accuracy trade-offs:

| System | Production design |
| --- | --- |
| Stripe | Sharded Redis Cluster running atomic Lua scripts (token buckets / GCRA) per API user, paired with separate in-flight concurrency limiters and load shedders ([Stripe: Scaling your API with rate limiters](https://stripe.com/blog/rate-limiters) · [Brandur: Scaling with Redis Cluster](https://brandur.org/redis-cluster)). |
| GitHub | Sharded, replicated Redis cluster separating rate-limit buckets from application caches, with fail-safe fallbacks so limiter store issues do not halt healthy API traffic ([GitHub: sharded, replicated rate limiter](https://github.blog/engineering/infrastructure/how-we-scaled-github-api-sharded-replicated-rate-limiter-redis/)). |
| Envoy global rate limit | Stateless gRPC limiter fleet behind edge/service proxies that pools Redis connections, pipelines batched descriptor checks, and isolates proxy fleets from Redis Cluster topology churn. |
| Cloudflare | Per-PoP edge sliding-window counters for sub-millisecond admission, trading small window-weighting error and async cross-PoP convergence for edge-scale throughput ([Cloudflare: scaling rate limiting](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/)). |

---

## 12. Canonical design prompts

| Prompt | Core design decision |
| --- | --- |
| Limit listing updates per seller across five gateways. | Share one regional bucket per authenticated seller and make refill, check, and debit atomic at one owner. |
| Limit an API to 10 requests in every trailing minute. | Use an exact sliding-window log (if `limit` is small) when every trailing interval must stay strictly under the cap; fixed windows and token buckets permit different boundary bursts. |
| Keep one enterprise tenant from exhausting regional search capacity. | Enforce hierarchical weighted budgets (`region`, `merchant`, `seller`), adopt the attempt contract to avoid cross-shard transactions, and size the hottest single key independently from fleet QPS. |
| Enforce cost-weighted token quotas on an AI or compute API. | Use an explicit-balance token bucket with estimated work-point or token costs at admission, and reconcile actual usage asynchronously if post-call adjustments are needed. |
| Enforce a global best-effort API rate limit across US, EU, and APAC at `< 10 ms`. | Serve every check against the local regional Redis cluster and asynchronously broadcast count deltas every `100–500 ms` across regions (G-Counter style), trading bounded overshoot (`sync_interval × global_rate`) for local latency and partition uptime. |
| Enforce one hourly export cap across two regions that can partition. | Start with one durable quorum SQL owner; add disjoint regional grants (backed by a 3-region witness quorum allocator) reclaimed only after durable local close when both regions must keep approving during a partition. |

### Global best-effort rate limiting (async delta sync)

When a prompt requires one global API limit across distant regions at interactive latency (`< 10 ms`) and tolerates a few percent of temporary overshoot, neither purely isolated regional Redis nor quorum SQL grants fits directly. Instead, let each region enforce checks against its local Redis cluster and run a lightweight background sync every `100–500 ms` that exchanges per-key count deltas across regions (via peer gossip or a regional aggregator). Each region adds incoming peer deltas to its local window count (the same monotonic sum model as a G-Counter CRDT) so every region converges toward the global total without putting WAN round trips on the request path. During a sudden synchronized global burst, temporary overshoot is bounded by `sync_interval × global_arrival_rate`; if a product cannot tolerate that overshoot (like Aravali's `10,000`-export cap), use pre-paid disjoint grants from Section 9 instead.

---

## 13. Interview drill

Design the marketplace rate limiter in 45 minutes. Start with Meera's listing updates. Halfway through, add Aravali's `10,000`-export hourly cap and disconnect Mumbai after it reports `3,000` spends against `4,000` reserved rights. Narrate the design, write up the result, and score it against the [curriculum rubric](../12-curriculum/02-rubric.md).

- Draw the regional path in 90 seconds, marking the bucket key, its authoritative Redis primary, and the atomic check-and-debit step.
- Justify Redis vs. quorum SQL from the access pattern, trace two gateways racing for the last unit, and show two failures (async failover loss vs. client timeout) that leave different state at the owner or caller.
- Trace Mumbai's `4,000`-right grant during the partition and one lost `202` reply across the `15:00 IST` boundary. State when Hyderabad can acquire more rights and whether the retry spends a `15:00` right.
- Name the first capacity limit you would benchmark (single hot key vs. fleet QPS), one cohort rollout gate, team ownership boundaries, and one adjacent concern you leave out of the limiter.

### 90-second recap and key numbers

Spoken summary: Separate fast regional traffic protection from strict cross-region quotas. For listing updates and search, gateways authenticate the caller, send one batched `CheckAndConsume` RPC to a compact fleet of `20` stateless regional limiters, and execute atomic Lua scripts via `EVALSHA` on a dedicated `noeviction` Redis Cluster partitioned by `{region-cohort}` hash tags. Each bucket packs integer subunits and `last_refill_ms` into one string updated with `SET ... PXAT` using the store's clock and a TTL floor of at least time-to-full so missing keys never mint unearned burst. Search evaluates region, merchant, and seller budgets in parallel under an attempt contract; ultra-hot keys like `rl:mum:search:region` (`157.5k/s`) use pre-paid `500`-point local token leases (collapsing Redis load to `~3,150` ops/s without exceeding the cap) or static shares, while Redis outages fail listings closed (`503`) and switch search to a `6,000`-point/s bounded degraded reserve across `60` gateways. Policy edits publish atomically to SQL, activate by cohort via same-slot revision keys, invalidate limiter leases, and return `POLICY_MISMATCH` before debiting stale checks. For Aravali's strict `10,000`/hour cross-region settlement exports, move to quorum-replicated SQL: a 3-region witness-quorum allocator issues disjoint regional grants (`4,000` each, `2,000` free) reclaimed only after a durable local `CLOSED` commit, and each approval atomically decrements `local_grant`, inserts `(merchant_id, idempotency_key)` (`mum:E42`), and inserts the pending job so cross-hour retries after failover return `J-901` without spending `15:00` rights.

| Key quantity | Working figure |
| --- | --- |
| Sale-day interactive traffic | `1M` merchants × `10k`/day = `10B`/day; `115.7k`/s avg, `350k`/s peak (`175k`/s per region) |
| Endpoint mix & check amplification | `10%` listing (`35k/s × 1`) + `90%` search (`315k/s × 3`) = `980k` checks/s (`490k/s` per region) |
| Regional latency & shard floor | `10 ms` gateway p99 (`2 ms` gw + `8 ms` RPC / `5 ms` store); `30k`/s per primary -> `17` primaries/region (`68` nodes total) |
| Primary RAM & network | `2.0M` live keys/region -> `400 MB` (`~24 MB`/primary), `~98 MB/s` (`~46 Mbps`/primary); CPU sizes the cluster |
| Hot-key reduction | `rl:mum:search:region` `157.5k/s` -> `~3,150` ops/s with `500`-pt leases across `20` limiters (`10k` pts / `~6 ms` max stranded/shifted) |
| Search outage fallback | `6,000` work points/s across `≤ 60` gateways = `100` pts/s (`10` queries/s) per gateway |
| Settlement exports | `1M`/busy hour (`278/s` avg, `1,670/s` busy minute); `1.67/s` allocator refills at `1k`/grant; `6M` 24h retries = `1.54 GB` |
| Illustrative regional store cost | `68` Redis nodes × `$0.20/hr` = `$13.60/hr` (`~$9,800/mo`), `~$11.50` per billion checks (`~$0.012`/million) |

45-minute interview sequence: (1) clarify regional vs. global scope, window semantics, weighted costs, attempt contract, and fail-closed vs. degraded behavior; (2) derive `350k/s` attempts, `980k/s` checks, and `1,670/s` exports; (3) draw the 4-component regional baseline, lazy token-bucket refill + TTL floor, and atomic Lua `SET ... PXAT` on `noeviction` Redis; (4) scale to 3-budget search fan-out, `17` primaries/region, hot-key pre-paid leases/shares, bounded search fallback, and same-slot cohort policy activation; (5) add strict cross-region SQL grants (`4k / 4k / 2k`, 3-region witness quorum, durable close) and cross-hour `mum:E42` idempotency; (6) close with failure table, cohort rollout/drain, cost per billion checks, and team boundaries.

### Common mid-level mistakes

| Mistake | Why it breaks |
| --- | --- |
| Splitting `GET` and `SET`, or retrying on timeout | Split reads double-admit on the last unit; automatically retrying an ambiguous timeout can double-charge a request whose first script already committed. |
| Setting a short TTL or sharing an LRU cache cluster | Expiring or evicting a drained bucket before `ceil((capacity - balance) / rate)` makes the next lookup treat the missing key as full and mint unearned burst tokens. |
| Sizing shards only from fleet QPS or blindly failing open | A cluster sized for `490k` checks/s still saturates when `157.5k` checks/s hit one regional key, and failing open unchecked during a Redis brownout can overload the protected backend. |
| Reclaiming regional quota from progress reports | Heartbeats lag behind live local spends during a partition; releasing Mumbai's unconfirmed `1,000` rights without a durable local `CLOSED` write lets both regions spend the same rights. |

### Review questions

1. At `50%` through the current minute, a sliding-window counter estimates only `5` approvals from the previous minute. Where could `10` actual approvals still lie?
<details><summary>Answer</summary>All 10 could lie in the second half of the previous minute, which still overlaps the trailing 60 seconds. The weighted estimate assumes traffic was distributed uniformly across the previous minute.</details>

2. The listing limiter times out on a single-key check. Why can sending the same check again spend twice?
<details><summary>Answer</summary>The first script may have committed on Redis and lost its reply on the network. A second execution sees a fresh check and debits another unit if one is available. A timeout only proves that the caller never received the outcome.</details>

3. A regional search budget is split into three static shares. Can the busy share refill faster during a sale without changing ownership?
<details><summary>Answer</summary>Only if the other shares give up at least that much refill rate or unassigned refill capacity exists. Otherwise the sum of the share refill rates exceeds the original regional budget. Giving the busy share a fresh burst balance would also raise total burst capacity.</details>

4. Mumbai's last progress report says `3,000` approvals against its `4,000`-right grant before disconnecting. How many rights can Hyderabad acquire from Mumbai during the partition?
<details><summary>Answer</summary>Zero. The progress report may be stale because Mumbai can keep spending locally against its healthy SQL quorum until the grant runs out. Hyderabad can only request from separately unallocated free rights (the remaining 2,000) if it can reach the allocator.</details>

5. An export decision took place at `14:59:59.950 IST` under a `±20 ms` clock error bound and committed after `15:00:00 IST`. Which hour pays?
<details><summary>Answer</summary>The 14:00 hour pays, because at 14:59:59.950 IST ± 20 ms the decision time was unambiguously inside the 14:00 hour and eligibility was checked under the grant lock. That follows from the decision-time contract; a strict commit-time contract requires database-level commit timestamp guarantees.</details>

6. Revision `43` activated at `12:10:00`. At `12:10:06`, an account's old bucket has expired. What happens if a gateway sends revision `42`? What if it sends `43`?
<details><summary>Answer</summary>Revision 42 fails the owner's active-revision check and receives POLICY_MISMATCH before touching or creating any bucket. Revision 43 treats a missing bucket during the tightening window as starting from zero at 12:10:00 and accruing one unit by 12:10:06 (at 1 unit per 6 seconds), so a one-unit listing update passes and saves a balance of zero.</details>

7. If half as many merchants are active on the next sale day and each sends the same number of attempts, rebuild the mental peak estimate. Does that also halve the load on Aravali Home's merchant key?
<details><summary>Answer</summary>500k merchants × 10k attempts gives 5B attempts/day. Divide by 100k seconds for 50k/s average, then multiply by 3 for a 150k/s mental peak. If Aravali Home sends the same volume with the same timing, its dedicated merchant key receives the exact same load regardless of how many other merchants are active.</details>

---

## 14. Related notes

- [Rate Limiter LLD](../../lld/rate-limiter-lld.md)
- [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md)
- [Redis Command Execution](../13-redis/02-command-execution.md)
- [Redis Expiry and Eviction](../13-redis/04-expiry-and-eviction.md)
- [Redis Replication and Failover](../13-redis/07-replication-and-failover.md)
- [Redis Cluster](../13-redis/08-redis-cluster.md)
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)

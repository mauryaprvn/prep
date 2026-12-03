# Distributed Rate Limiter

Pixie is a photo platform serving Maya (`u42`), a photographer at agency Acme. Maya's upload contract allows a burst of 10 photos and refills at 1 token every 2 seconds (30 per minute). Five Pixie gateways sit behind a load balancer. If each gateway tracks Maya's bucket in its own memory, she can send 10 uploads to every gateway and push 50 photos in one burst.

![Local gateway buckets multiply Maya's burst by 5; one shared balance owner enforces the 10-token cap.](assets/distributed-rate-limiter-hld/01-problem-split-balance.svg)

(1) With local counters, five gateways each start at 10 tokens and independently admit 10 uploads, producing a 50-photo burst. (2) Routing every gateway to one shared balance owner removes the split brain. (3) The owner checks and debits the balance in one atomic step, admitting 10 uploads and rejecting the remaining 40 with `429`.

---

## 1. The trap, the invariant, and the recognition signal

### The trap

Two common bugs break a distributed limiter before traffic ever gets high. The first is keeping per-gateway balances, which multiplies any burst by the number of gateways. The second is reading and writing a shared key in separate network calls: if Maya has 1 token left and two uploads arrive together, both gateways read `1` and admit both requests.

### The invariant

> [!IMPORTANT]
> Requests that share a budget must spend from the same balance, or from disjoint shares reserved against that balance. The component that owns a balance checks and debits it in one atomic operation.

When a contract is a hard paid ceiling across regions, a second rule joins the first: every debit and grant reservation must commit to a quorum-backed store before the caller gets a success response, so failover cannot restore spent rights.

### The recognition signal

Rate limiting controls arrival rate or cumulative quota before work starts, keyed by a verified identity (user, tenant, partner, or IP). Use a concurrency limit instead when the risk is active backend work exhausting database connections or GPU memory, and use a queue when callers can wait asynchronously instead of receiving `429`.

---

## 2. Requirements and clarifying questions

Pixie enforces three limits that escalate in strictness. Every mechanism later in this note exists because one of these three contracts demands it.

| Pixie endpoint | Who shares the limit | Contract (easy mental math) | Charge event and outage policy |
| --- | --- | --- | --- |
| `POST /photos` | Maya (`u42`) in one region (`eu`) | Burst of 10, refill 1 token every 2 s (`0.5/s`, `30/min`). | Spend 1 token before upload starts. Return `503` if bucket store is unavailable. |
| `GET /search` | Region (`eu`), tenant (`acme`), and user (`u42`) | Region and Acme spend estimated work points (10 pts); Maya spends 1 token. | Check all three budgets per request. Fall back to a bounded per-gateway emergency budget on Redis outage. |
| `POST /exports` | Partner (`acme`) across all regions (`eu` + `us`) | Hard cap of 10,000 approvals per aligned UTC hour. | Spend 1 right atomically with job creation. Return `503` if the regional spender cannot confirm a right. |

The gateway authenticates the caller before applying any user, tenant, or partner rule. Confirmed denials return `429 Too Many Requests` with `Retry-After`. Regional checks target at most 10 ms of added p99 latency. Export admission commits to a durable store and is measured separately.

### Clarifying questions (S5)

| Ask | Example answer | Design decision |
| --- | --- | --- |
| Who shares a budget, and where is identity verified? | Authenticated `user_id` or `tenant_id` at the gateway; source IP only via trusted proxy. | Sets the key scope and prevents spoofed headers from bypassing limits. |
| Is the contract a refill rate, aligned window, or trailing window? | Refill rate for uploads; aligned UTC hour for paid partner exports. | Chooses token bucket vs fixed window vs sliding window and defines burst behavior. |
| Does the limit count checks, admissions, completions, or work in flight? | Checks for search capacity; durable admissions for exports. | Decides whether partial charges are legal, whether retries need idempotency, and whether concurrency slots are needed. |
| Must the cap survive failover and span regions? | Uploads tolerate a rare failover reset; exports must never exceed 10,000 globally. | Splits disposable regional Redis buckets from quorum-backed SQL quota grants. |

### What not to build (S4)

This design covers synchronous API admission and versioned policy rollout. Do not build historical usage reporting, billing reconciliation, or async job scheduling inside the limiter. Emit sampled decision events to an analytics stream, and let application workers own queues and concurrency reservations.

---

## 3. Sizing and latency budget (S2)

![1M requests/s times 3 rules gives 3M checks/s, 100 Redis primaries, 3 GB memory, and a 10 ms nested latency budget.](assets/distributed-rate-limiter-hld/02-sizing-budget.svg)

(1) Start with 1,000,000 peak requests/s across three regions and an average of 3 Redis-backed rules per request. Gateways batch all checks for one request into a single RPC (`1M RPCs/s`), while the limiter executes `1M × 3 = 3,000,000` Redis checks/s.

(2) Suppose load testing with the real Lua script supports 50,000 checks/s per Redis primary at target latency. Running at 60% target utilization gives 30,000 checks/s per primary, so the fleet needs `3,000,000 ÷ 30,000 = 100` Redis primaries before regional skew.

(3) Memory is rarely the bottleneck. With 10 million active subjects and 3 keys each (`30M` live keys) at roughly 100 bytes per key, primary RAM is `30M × 100 B = 3 GB` before replicas and allocator overhead.

(4) Fleet averages hide single-key saturation. One hot tenant key hashes to one primary and hits the 30,000 checks/s wall even if 99 other primaries sit idle.

(5) Give the gateway a 10 ms p99 budget for rate limiting: cap the limiter RPC at 8 ms and the Redis call at 5 ms, leaving 3 ms for limiter routing and 2 ms for gateway work. Fan out independent Redis checks in parallel so the slowest required shard sets the wait.

---

## 4. APIs and access patterns

### Public HTTP contract

Clients call normal Pixie endpoints. The gateway evaluates rules before forwarding `POST /photos` and `GET /search`. For `POST /exports`, the gateway routes to the export admission handler, which checks idempotency before spending quota.

| Endpoint | Contract |
| --- | --- |
| `POST /photos` | Verify Maya (`u42`) in `eu`. Forward to the photo service on `ALLOW`, or return `429` with `Retry-After`. |
| `GET /search` | Verify `u42` and `acme`, estimate query work (10 pts), and check regional, tenant, and user budgets. |
| `POST /exports` | Require `Idempotency-Key` with a region prefix such as `eu:E42`. Return `202` with `job_id` once approval commits. Retries within 24 hours return the same `job_id`; reusing `eu:E42` with different parameters returns `409`. |

Suppose Maya spends her 10th upload token at `12:00:00` and retries 1 second later at `12:00:01`. At `0.5 tokens/s`, she has `0.5` tokens and needs `0.5` more (1 second). The gateway returns `429` with `Retry-After` rounded up to whole seconds. [HTTP 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4) · [Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 1
Content-Type: application/json

{"code":"upload_rate_limited"}
```

### Internal decision and policy APIs

The gateway sends one authenticated `CheckAndConsume` RPC per request with a deadline, loaded policy revision, and ordered check list. Because allowed checks debit balances immediately, the call has side effects.

```text
CheckAndConsume {
  region: "eu",
  policy_revision: 42,
  checks: [{rule_id: "r_upload", subject: "u42", cost: 1}]
}

Result {
  checks: [{outcome: DENY, reason: "upload_rate_limited", retry_after_ms: 1000}]
}
```

Each check returns `ALLOW`, `DENY`, or `UNAVAILABLE`. The limiter validates every check before dispatching (positive cost, cost at most capacity, supported policy revision). On a post-dispatch timeout, a debit may already have committed, so the gateway applies that rule's outage policy instead of blindly retrying.

Operators publish rule changes via `PublishPolicy(expected_revision, rules)` using a compare-and-swap on `expected_revision` so stale edits fail safely. Gateways and limiters serve from local snapshots cached asynchronously.

### Access patterns

Three distinct workloads hit storage: millions of tiny single-key read-modify-writes per second for regional buckets, rare transactional policy updates broadcast to the fleet, and moderate-rate ACID commits for global export approvals and grant refills.

---

## 5. Source of truth: storage types and layouts

No single database fits both a 3M/s disposable upload throttle and a strict global partner contract. Pixie separates storage by durability requirement.

### Policy rules and regional buckets

![Policy definitions live in relational SQL; regional rate buckets live as Redis in-memory hashes with TTL.](assets/distributed-rate-limiter-hld/03-source-of-truth-redis-policy.svg)

(1) **Policy store (Relational SQL, durable):** Stores `policy_snapshots` and `rate_rules` keyed by `rule_id` and `revision`. Conditional writes on `expected_revision` serialize operator updates. Because gateways and limiters read from local memory copies, the policy database can go offline without stalling live traffic.

(2) **Regional bucket store (Redis Primary, in-memory hash):** Owns every regional upload and search balance in RAM. Each key maps to a compact two-field hash (`tokens`, `last_refill_ms`) plus a Redis key `EXPIRE`. Single-threaded Lua execution on the primary serializes refill and debit with sub-millisecond latency.

(3) **Key-to-hash layout and TTL:** The key `rl:v1:eu:r_upload:hmac(u42)` routes to one Redis Cluster hash slot. A missing key represents a full bucket (10 tokens). Setting `EXPIRE` to `60 s` (3× the 20-second full refill time) cleans up idle users without ever erasing an active deficit.

### Strict global export ledger

![Strict global exports use quorum-backed relational SQL for both the global allocator ledger and each regional spender.](assets/distributed-rate-limiter-hld/04-source-of-truth-export-ledger.svg)

(1) **Global allocator ledger (Quorum SQL, Raft or synchronous replication):** Owns `partner_hour_budget` keyed by `(partner_id, hour_utc)` and `quota_grants` keyed by `grant_id`. Before sending 4,000 rights to `eu`, the allocator commits grant `G-eu-1` (`status = OPEN`) so the sum of open grant sizes plus closed final spends never exceeds 10,000.

(2) **Regional spender store (Quorum SQL in each region):** Owns `local_grants` and `export_approvals` with a `UNIQUE (partner_id, idempotency_key)` constraint. Keeping both tables in the same regional transactional database removes distributed two-phase commits on the export request path.

(3) **Single ACID admission transaction:** For fresh key `eu:E42`, one regional SQL transaction verifies the key does not exist, decrements `local_grants.remaining` (`4,000 -> 3,999`) guarded by `WHERE remaining > 0 AND status = 'OPEN'`, and inserts the approval and job record `J-901`. Approvals stay stored for at least 24 hours so cross-hour retries resolve without spending a second right.

---

## 6. Derived views and caches

| Derived structure | Rebuilt or refreshed from | Why it exists |
| --- | --- | --- |
| Gateway policy snapshot cache | Async push or poll from SQL Policy Store | Matches routes and subjects locally in microseconds; insulates traffic from policy DB outages. |
| Gateway coarse prefilter and emergency buckets | Local memory, sized from active gateway count | Sheds obvious floods before hitting Redis and bounds search fallback during a Redis outage. |
| Redis Cluster slot map | Cluster topology metadata on limiters | Routes each bucket key straight to its owning primary in one hop. |
| Decision event stream and metrics | Async sampled events from limiters and gateways | Powers debugging, hot-key detection, and usage analytics without touching the request path. |

---

## 7. Key design and expiry rules

Every gateway must derive the exact same storage key for a shared budget:

```text
rl:v1:eu:r_upload:hmac(u42)
```

- **Format version (`v1`):** Separate from `policy_revision` (`42`). Changing an unrelated rule or tweaking a threshold should not orphan Maya's live balance under a new key.
- **Region (`eu`):** Isolates regional budgets. Maya gets 10 burst tokens in `eu` and an independent bucket if she calls `us` (which matches the regional upload contract).
- **Rule ID (`r_upload`):** Separates Maya's photo upload balance from her search balance so one endpoint cannot starve the other.
- **Keyed digest (`hmac(u42)`):** Keeps raw emails, API keys, or user IDs out of Redis keyspace scans and metrics while remaining deterministic across gateways.
- **Co-location with hash tags (`{u42}`):** Redis Cluster hashes only the substring inside `{...}` when present. Keying two per-user rules as `rl:v1:eu:{u42}:r_upload` and `rl:v1:eu:{u42}:r_search` places both on the same primary so one Lua script can update them atomically. [Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)

### Idle expiry rule

Because a missing key starts full (10 tokens), idle expiry must never fire before an empty bucket would naturally refill to capacity.

- Maya's empty upload bucket needs `10 tokens ÷ 0.5 tokens/s = 20 s` to reach full capacity.
- **Safe TTL (`60 s`):** Three times full refill. When Redis deletes the idle key, Maya would already have 10 tokens anyway.
- **Broken TTL (`10 s`):** After 10 seconds, only `10 × 0.5 = 5` tokens have refilled. Deleting the key resets Maya to 10 tokens, gifting 5 free uploads every 10 seconds.

> [!WARNING]
> Always set `EXPIRE >= full_refill_seconds` (with margin) and monitor Redis memory evictions (`evicted_keys`). Premature eviction has the exact same effect as a broken TTL: it silently refills empty buckets.

---

## 8. Baseline regional architecture

![Control plane publishes policy snapshots; data plane checks Redis via the regional limiter before forwarding.](assets/distributed-rate-limiter-hld/05-architecture-request-path.svg)

(1) **Control plane:** Operators update rules through the Policy API using compare-and-swap revisions (`41 -> 42`). The Snapshot Distributor pushes or serves validated snapshots asynchronously to gateways and limiters.

(2) **API Gateway:** Authenticates `POST /photos` as Maya (`u42`), matches rule `r_upload` from its local snapshot, and runs any coarse local prefilter. On `ALLOW`, it forwards the upload to the Photo service; on `DENY`, it returns `429`; on `UNAVAILABLE`, it applies the rule's outage policy (`503` for uploads, emergency budget for search).

(3) **Regional Limiter:** Accepts one batched `CheckAndConsume` call (8 ms deadline), validates the revision and parameters, maps each key to its Redis Cluster slot, and emits sampled decision events asynchronously off the request path.

(4) **Redis Primary:** Executes a single Lua script (5 ms deadline) to compute refill, compare cost, update `tokens` and `last_refill_ms`, and refresh `EXPIRE`.

A single-process service can start with a mutex-protected map in memory. Introduce the shared Redis owner the moment a second gateway instance serves the same subject, and add the dedicated Regional Limiter tier when multiple gateway stacks need consistent routing, batching, and telemetry.

---

## 9. Token bucket refill and the last-token race

A token bucket starts full and computes refill lazily when a request arrives, so idle keys need zero background timers.

![Maya's 10-token bucket refills 1 token every 2 seconds; at 12:00:02 an atomic Lua script stops a double spend.](assets/distributed-rate-limiter-hld/06-token-bucket-and-race.svg)

(1) At `12:00:00`, Maya sends 10 uploads together. All 10 are allowed, leaving `tokens = 0.0` at `last_refill_ms = 12:00:00`.

(2) At `12:00:01` (+1 s), Maya sends 1 upload. Elapsed time adds `1 × 0.5 = 0.5` tokens. Because `0.5 < 1`, the check denies and returns `Retry-After: 1` (needs `0.5` more tokens = 1 s) without mutating the saved state.

(3) At `12:00:02` (+2 s), `2 × 0.5 = 1.0` token is available, and two uploads (A and B) arrive at the exact same tick.

(4) **Separate `GET` + `SET` (broken):** Both A and B read `1.0`, decide the request fits, and write `0.0`. One token is spent twice.

(5) **Single Redis Lua script (atomic):** Redis executes one Lua script to completion before running the next command on that primary. Script A sees `1.0`, debits to `0.0`, refreshes TTL, and returns `ALLOW`. Script B runs next, sees `0.0`, writes nothing, and returns `DENY` with `Retry-After: 2`. [Redis scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/)

```text
in one Lua script on the Redis primary (using Redis TIME)
  refill_ms = max(now_ms, last_refill_ms)
  elapsed_s = (refill_ms - last_refill_ms) / 1000
  balance   = min(capacity, saved_tokens + elapsed_s * refill_per_sec)

  if balance < cost:
      wait_ms = ceil(1000 * (cost - balance) / refill_per_sec)
      return DENY, wait_ms      # leave saved state and TTL untouched

  save tokens = balance - cost, last_refill_ms = refill_ms
  refresh EXPIRE = max(60s, ceil(3 * capacity / refill_per_sec))
  return ALLOW
```

Use the Redis primary's own clock (`redis.call('TIME')`) so gateways never disagree on elapsed time. Clamping `max(now_ms, last_refill_ms)` prevents a backward NTP step from subtracting tokens. Leaving state untouched on denial avoids useless writes during an attack flood and still computes exact future refill from the last accepted debit.

---

## 10. Algorithms and multi-budget composition

### Match the algorithm to the product promise

![Visual comparison of token bucket, fixed window double burst, sliding window counter error, and leaky bucket queue.](assets/distributed-rate-limiter-hld/07-algorithm-bursts.svg)

(1) **Token bucket (`cap 10, refill 10/min`):** Allows an immediate burst of 10 after idle time, then steady refill. Uses `O(1)` memory (2 numbers). Note that over a closed 60-second span, a full bucket admits up to 20 requests (10 at `t=0` plus 10 refilled by `t=60`).

(2) **Fixed window counter (`10 per UTC min`):** Increments one counter keyed by `(subject, minute)`. Simple and `O(1)`, but allows a boundary double burst: 10 requests at `12:00:59` and 10 at `12:01:00` pass 20 requests in 2 seconds. Appropriate when the contract itself is calendar-aligned (like Acme's UTC-hour export quota).

(3) **Sliding window log vs weighted counter:** A log stores every admitted timestamp in a sorted set and guarantees strictly at most 10 in any trailing 60 seconds, at `O(limit)` memory per key. A weighted counter approximates it with two counters (`prev` and `curr`). At `12:01:30` (50% overlap), `prev = 10` and `curr = 4` estimate `10 × 0.5 + 4 = 9 < 10`, admitting a 5th request even if all 10 prior requests arrived at `12:00:55` (pushing the true trailing 60-second count to 15).

(4) **Leaky bucket and concurrency slots:** A bounded queue drains at a smooth rate (40 queued jobs at `10/s` = 4 s wait; refuse early if the client's deadline is 2 s). Concurrency slots cap active backend work (at most 20 searches in flight) and must be released on completion or fenced on timeout so stuck queries do not leak slots.

### Multi-budget search and partial charges

![One batched RPC fans out to three Redis primaries in parallel; personal denial returns 429 after region and tenant debited.](assets/distributed-rate-limiter-hld/08-multi-budget-fanout.svg)

(1) Maya (`u42`) at Acme sends a heavy `GET /search` estimated at 10 work points. The gateway sends one batched `CheckAndConsume` RPC carrying all three rules.

(2) The Regional Limiter fans out the three checks in parallel across Shard 1 (`eu`), Shard 7 (`acme`), and Shard 42 (`u42`). Parallel dispatch avoids serial latency; the slowest shard sets the wait.

(3) Shard 1 debits `100 -> 90` (`ALLOW`) and Shard 7 debits `20 -> 10` (`ALLOW`), while Shard 42 sees `0 < 1` (`DENY`).

(4) The gateway returns `429` to Maya, even though the regional and tenant balances already deducted 10 points each.

This partial charge matches an attempt-budget policy (counting checks that passed capacity). If the product requires all-or-nothing deduction across rules, co-locate same-owner keys on one primary with a Redis `{hash_tag}` so one Lua script checks all balances before debiting any. A shared regional key cannot co-locate with every tenant's slot, so cross-owner all-or-nothing budgets require a two-phase admission protocol or charging only after the cheaper local check passes.

---

## 11. Scaling bottlenecks and hot keys

![Acme's 60,000 checks/s saturate one 30,000/s primary; compare prefiltering, static shares, and on-demand batches.](assets/distributed-rate-limiter-hld/09-hot-key-mitigations.svg)

(1) **The hot-key wall:** Redis Cluster spreads millions of user keys cleanly across 100 primaries, but every check for Acme's shared tenant budget still hashes to one slot on Shard 7. If Acme generates 60,000 checks/s while Shard 7 is sized for 30,000 checks/s, adding Shard 8 and Shard 9 leaves Acme at 2× overload on Shard 7. Isolating Acme onto a dedicated primary removes noisy neighbors, but still caps throughput at one primary's ceiling.

(2) **Gateway coarse prefilter:** Each gateway drops obvious excess locally before calling the limiter. Dropping 50% of excess cuts Shard 7's load from 60,000/s to 30,000/s, restoring latency. The trade-off is occasional false denials when one gateway's local cap fills while global headroom remains.

(3) **Static sharded shares:** Split a 1,000-right cap across 10 independent shard keys of 100 rights each. Every shard decides locally, and the global sum stays at most 1,000 (assuming counters survive failover). The trade-off is skew: one busy shard can exhaust its 100 rights and deny traffic while other shards sit unused.

(4) **On-demand right batches:** Local spenders pull batches of 1,000 rights from a central allocator and record spends locally. At 60,000 spends/s, the central allocator receives only `60,000 ÷ 1,000 = 60` refill calls/s. Smaller batches reduce stranded rights if a node fails; larger batches reduce allocator traffic and extend survival during an allocator outage.

---

## 12. Global export quota across regions

Regional upload buckets intentionally give Maya an independent burst in each region so checks stay local. Acme's paid export contract requires one strict global ceiling of 10,000 approvals per UTC hour across `eu` and `us`. Waiting on a cross-region transaction for every export adds 100+ ms and stalls if the WAN link drops. Instead, Pixie reserves disjoint regional grants ahead of spending.

### Reserve before spend, close before reclaim

![Acme's 10,000 hourly export cap splits into 4,000 EU, 4,000 US, and 2,000 pool; EU's 1,000 unused rights unlock only after durable close.](assets/distributed-rate-limiter-hld/10-global-quota-grants.svg)

(1) **Reserve disjoint grants:** For Acme's 12:00 UTC hour, the Global Allocator commits `G-eu-1 = 4,000` to `eu` and `G-us-1 = 4,000` to `us`, holding `2,000` unallocated in the free pool. Grant delivery carries `grant_id`, so retries register once on the regional spender.

(2) **Partition locks unaccounted rights:** Suppose `eu` disconnects after reporting `3,000` spends. The remaining `1,000` rights in `G-eu-1` are locked because `eu` may still be approving local exports during the partition.

(3) **Healthy regions stay online:** `us` continues approving exports from its local `4,000` grant and can draw the `2,000` free pool from the allocator. Total committed ceiling stays exact: `4,000 (EU) + 4,000 (US) + 2,000 (pool) = 10,000`.

(4) **Durable close to reclaim:** The allocator can only reclaim `eu`'s unused `1,000` rights after `eu` reconnects, durably marks `G-eu-1.status = CLOSED` in the same SQL store that serializes local spends (so no future spend can touch `G-eu-1`), and reports `final_spent = 3,000`. Once the allocator records the close, those `1,000` rights safely return to the pool.

Each grant is valid only for its recorded UTC hour, using the regional SQL store's trusted clock at transaction commit. If clock uncertainty overlaps the hour rollover, pause fresh approvals briefly until the hour is unambiguous. Unused rights expire when the hour ends.

### Idempotent commit and cross-hour retries

![An approved export at 12:59 whose reply is lost returns the same job ID on retry at 13:05 without spending a 13:00 right.](assets/distributed-rate-limiter-hld/11-export-idempotent-retry.svg)

(1) **Route by key prefix:** At `12:59`, Acme submits `POST /exports` with `Idempotency-Key: eu:E42`. The `eu:` prefix pins ownership to the `eu` spender regardless of which edge region receives the HTTP request.

(2) **Commit approval and job together:** Inside one regional ACID transaction, `eu` confirms `eu:E42` is new, decrements `G-eu-1` (`12:00` hour), inserts `(acme, eu:E42, req_hash, G-eu-1, 12:00, J-901)`, and queues job `J-901`. Suppose the `202` reply drops on the network before reaching Acme.

(3) **Retry across the hour rollover:** At `13:05`, Acme retries `eu:E42` and lands on a `us` gateway. The `eu:` prefix routes the retry back to the `eu` spender.

(4) **Lookup before guards or grants:** `eu` looks up `UNIQUE (acme, eu:E42)` before evaluating current guards or 13:00 grants. It verifies `req_hash` matches (returning `409` on mismatch) and returns `202 {job_id: J-901}` with zero 13:00 rights spent. Export workers deduplicate downstream side effects by `job_id`.

If a regional spender loses quorum or cannot confirm grant state, it returns `503` for keys owned by that region rather than guessing. Healthy regions keep serving from their own disjoint grants.

---

## 13. Failure modes and recovery

![Redis primary acknowledges A and crashes before async replication; promoted replica still holds 1 token and admits B.](assets/distributed-rate-limiter-hld/12-redis-failover-debit-loss.svg)

(1) Request A spends Maya's last upload token (`1 -> 0`) in Redis Primary RAM and receives `ALLOW`.

(2) Redis replication is asynchronous by default. If the primary crashes before the debit reaches its replica, the update is lost. [Redis replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)

(3) The promoted replica starts with `tokens = 1` and admits Request B. For regional uploads, Pixie accepts this bounded single-bucket overshoot in exchange for sub-millisecond latency. Paid global exports cannot accept restored debits, which is why Section 5 places them on quorum-backed SQL.

### Operational failure matrix

| Failure or symptom | System response | What to inspect |
| --- | --- | --- |
| Confirmed budget exhaustion | Return `429` with `Retry-After` (estimated refill wait, or next UTC hour if global export quota is confirmed empty). | Per-rule denial rate vs gateway total denials. |
| Regional Redis unavailable (`POST /photos`) | Fail closed with `503`. Do not blindly replay timed-out writes because a debit may have committed. | Redis primary health, limiter RPC timeouts, failover events. |
| Regional Redis unavailable (`GET /search`) | Serve through a smaller per-gateway emergency budget divided across max concurrent gateways (including rollout headroom). | Emergency fallback QPS, backend saturation, restart resets. |
| Export spender down or local rights exhausted while allocator unreachable | Return `503`. Client retries later with the same `Idempotency-Key` so the owner resolves any committed debit. | Spender SQL quorum, remaining local grant rights, allocator connectivity. |
| Policy store unavailable | Continue serving the last validated local snapshot on gateways and limiters. | Snapshot age alert, revision mismatch count. |
| One user bursts repeatedly every 10 s | Check if TTL is shorter than full refill time (20 s) or if Redis is evicting keys under memory pressure. | `EXPIRE` config vs `capacity / refill`, Redis `evicted_keys`. |
| Latency spikes on one shard only | Confirm hot-key overload (e.g., Acme at 60k/s on Shard 7). Enable prefilter, isolate key, or move to batched shares. | Per-primary CPU, command latency, top keys by QPS. |

Track gateway client outcomes (`200`, `429`, `503`) separately from per-rule decisions. A search that passed regional and tenant rules but failed Maya's personal rule is one client `429`, not three. Put `request_id` in sampled decision logs so engineers can explain any single denial.

---

## 14. Migration playbook (S1)

![Four rollout stages: local locked map, shadow mode, cohort cutover with warm state, and global grants.](assets/distributed-rate-limiter-hld/13-migration-stages.svg)

(1) **Local locked map:** Start single-process services with an in-memory mutex-guarded bucket. Move to a shared owner as soon as a second gateway process can receive traffic for the same subject.

(2) **Shadow mode:** Deploy the regional Redis limiter using separate shadow keys. Feed it identical verified subjects and costs while the existing limiter still decides. Compare denial rates, p99 latency, and timeout rates across real traffic before enforcing.

(3) **Cohort cutover with warm state:** Stage the new policy revision on every gateway before activating it, then flip one stable cohort (by tenant or user hash) at a single cutover point so two gateways never enforce different balances for the same user. Carry the warmed shadow balance into enforcement (or cut over at a documented reset boundary) so switching does not grant a free second burst. When rolling back a broken rule, revert policy parameters against the live balance rather than restoring a stale balance snapshot.

(4) **Global grants:** Introduce the quorum SQL allocator and regional spenders only when a product contract requires a hard cross-region ceiling. Keep regional abuse limits on Redis.

---

## 15. Staff-level tradeoffs

### Cost model (S2)

Provisioned peak capacity drives the bill, not average monthly volume. Sizing for 3M peak checks/s needs 100 Redis primaries (plus 100 replicas for failover). If average traffic is half of peak while fleet size stays fixed, effective cost per billion checks doubles.

Separating storage engines controls cost cleanly: running 3M/s upload checks on quorum SQL would require an order of magnitude more write IOPS and hardware than in-memory Redis. Conversely, reserving batches of 1,000 export rights shrinks global allocator SQL writes by `1,000×` (`60,000/s -> 60/s`) while keeping every single export approval ACID-durable locally.

### Team boundaries (S3)

| Team | Owns | Interface contract |
| --- | --- | --- |
| Gateway and identity | Caller authentication, trusted proxy IP extraction, subject derivation, HTTP `429`/`503` mapping | Calls `CheckAndConsume` with verified subject IDs and honors outage policies. |
| Rate-limiting platform | Policy validation and snapshots, Regional Limiter tier, Redis Cluster routing, Lua scripts, deadlines, telemetry | Exposes `CheckAndConsume` and `PublishPolicy`; meets the 8 ms RPC p99 budget. |
| Application and export teams | Cost formulas (e.g., 10-pt search), concurrency limits, export SQL spender and job table | Defines charge events and safe outage fallbacks; owns durable export approvals and worker deduplication. |

---

## 16. Canonical prompts

| Prompt | First decision to settle |
| --- | --- |
| Design a rate limiter for a public API | Which callers share a budget, how large is the burst, and what happens if Redis is unreachable? |
| Protect a shared search or LLM inference pool | Which rule limits arrival cost (weighted tokens), and which caps active work in flight (concurrency slots)? |
| Enforce a global paid partner quota | Which event spends a right, how are cross-region grants reclaimed on partition, and how do retries avoid double-charging? |

---

## 17. Interview drill

1. **Two gateways read Maya's last token at `12:00:02`. How do you guarantee only one upload passes?**
<details><summary>Answer</summary>Route both checks to the same Redis primary and run refill, comparison, debit, and TTL refresh inside one Lua script. Redis executes the script atomically before the next command, so request B sees `tokens = 0` and receives `429` with `Retry-After: 2`.</details>

2. **Maya's upload bucket holds 10 tokens and refills at 1 token every 2 seconds. Why does a 10-second Redis TTL break the limit?**
<details><summary>Answer</summary>Full refill from empty takes `10 ÷ 0.5 = 20 s`. A 10-second TTL deletes the key when only 5 tokens have refilled. Because a missing key starts full at 10 tokens, Maya receives 5 free tokens every 10 seconds. Set `EXPIRE >= full_refill_time` (for example, 60 s).</details>

3. **Why can a single Redis failover allow an extra upload, and why does Pixie not use Redis for partner exports?**
<details><summary>Answer</summary>Redis replicates asynchronously by default. If the primary acknowledges request A (`1 -> 0`) and crashes before syncing, the promoted replica still holds `1` and admits B. Uploads tolerate a bounded single-bucket reset; paid exports require quorum-backed SQL so committed debits survive failover.</details>

4. **Acme's hourly export cap is 10,000: 4,000 granted to EU, 4,000 to US, 2,000 unallocated. EU disconnects after reporting 3,000 spent. How many rights can the allocator issue to US right now?**
<details><summary>Answer</summary>Only the 2,000 unallocated rights. EU's remaining 1,000 may already be spent locally during the partition. The allocator can issue those 1,000 rights only after EU reconnects, durably marks `G-eu-1` as `CLOSED` with `final_spent = 3,000`, and reports the closed grant.</details>

5. **Acme retries approved export `eu:E42` at `13:05` (after the 13:00 UTC rollover) through a US gateway. What happens?**
<details><summary>Answer</summary>The `eu:` prefix routes the retry to the EU spender, which checks `UNIQUE (acme, eu:E42)` before evaluating current guards or 13:00 grants. It confirms the request hash matches and returns the original `202` with `job_id: J-901`, spending zero 13:00 rights.</details>

6. **Acme sends 60,000 search checks/s to a Redis primary sized for 30,000/s. Why does adding more Redis shards fail to fix it, and what works instead?**
<details><summary>Answer</summary>Acme's single tenant key hashes to one slot on one primary, so new shards receive zero of Acme's load. Fixes: drop 50% of obvious excess with a gateway prefilter (`60k -> 30k/s`), split into static sharded shares (`10 × 100`), or pull on-demand batches of 1,000 rights (`60 allocator calls/s`).</details>

---

## 18. Related notes

- [Rate Limiter LLD](../../lld/rate-limiter-lld.md) covers single-node and distributed implementation interfaces.
- [Redis Replication and Failover](../13-redis/07-replication-and-failover.md) and [Redis Cluster](../13-redis/08-redis-cluster.md) detail async failover and hash-slot ownership.
- [Scarce Resource Reservation](07-scarce-resource-reservation.md) applies the same atomic claim invariant to longer booking lifecycles.
- [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md) covers fleet sizing and latency budgets.

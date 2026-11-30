# Distributed Rate Limiter

## 0. Replicas and the admission invariant

Pixie, a photo-sharing API, starts with one server and an in-memory bucket of ten upload tokens per user. User 42 has one token left when they send `POST /photos`.

![One Pixie API process authenticates user 42, spends the last local token, and allows the upload handler to write to photo storage](assets/distributed-rate-limiter-hld/02-single-server-architecture.svg)

The API verifies the user and spends the last token inside the process. The upload handler then writes the photo. If another upload arrives before a token refills, the check returns `429` without invoking the handler.

After Pixie scales to five servers, any server can receive the same user's uploads. If each server starts with its own full balance and receives ten simultaneous uploads for that user, the user can get up to 50 admissions, or permissions to start work. The budget needs an owner all five servers can reach.

The **admission invariant** is the rule that must hold after every decision. If an upload costs one token, each allowed upload must consume one token from the budget it belongs to. If two requests reach different gateways, the servers that handle incoming API traffic before the application, both still draw from the same budget. When they race for the last token and no new token refills between checks, one gets it and the other is denied. For a strict quota, the budget must still hold when a gateway retries a timed-out check or a state store fails over.

A rate limit controls arrivals over time. If 100 allowed searches each hold a database connection for 30 seconds, a pool with 20 connections can still fill immediately. A concurrency limit controls how many searches may hold a connection at once. A single request can also belong to several budgets. A search might use both a personal allowance and a share of the backend's capacity.

In an interview, start with the subject, the budget and its time semantics, and the guarantee during a failure. Those choices tell you which state needs a shared owner.

### Four cases that change the design

| Case | Design question |
| --- | --- |
| Five servers accept the same user's uploads | Where do all five find the same balance? |
| Two servers see one remaining token | Which operation decides who gets it? |
| A search uses a tenant budget and a backend budget | What gets charged if one check allows and the other refuses? |
| Slow searches occupy every connection | Which reservation bounds work that has already started? |

## 1. Requirements

| Pixie rule | Budget | Decision during a dependency outage |
| --- | --- | --- |
| Upload allowance for each signed-in user | Start with up to 10 uploads and refill at 10/minute in each region | Reject uploads until the budget is available |
| Search capacity in one region | Capacity based on load tests of that region's backend | Allow through a smaller per-gateway emergency budget if the backend can absorb it |
| Partner's export quota across all regions | At most 9,000 admitted exports in an aligned UTC hour | During an allocator outage, a healthy regional spender can keep using reserved rights. Refuse new admissions if it cannot commit a debit or has no valid rights. |

Pixie charges the export quota when it grants permission to start an export. If the export later fails in the application, it still consumed an admission. Charging only completed exports requires a different contract and durable completion accounting.

The limiter evaluates each request and returns an allow, a confirmed limit denial, or a check error. A rule can run in **shadow mode**, which records what the rule would have decided while leaving the live decision alone. Pixie targets 10 ms of added p99 latency, meaning 99% of the requests should spend at most 10 ms on the check. The platform can update rules without deploying application code and sets expiry on disposable state so idle subjects stop occupying memory.

### Rules and decisions

A rule needs a route match, a subject, a budget, and an action. Pixie can express a signup rule with a subject of trusted source IP and a login rule with a subject of verified account ID. A tenant search budget can spend points proportional to estimated query work. A connection-pool rule tracks active reservations and releases one when work ends.

A normal check returns enough information to choose and explain the next action. An enforced denial can return `429 Too Many Requests` with a useful retry estimate. An authentication route can ask for an extra verification step instead. An internal work queue can delay jobs up to its own deadline and capacity. Each of these actions happens at a specified point in the request path.

Bound how many new subjects a rule can create, and measure limiter availability separately for different rule classes. A degraded search route may remain available through a small emergency budget. For exports, the allocator reserves budget for each region in advance. A regional spender records each debit against its own reserved rights.

### Scope (S4)

Keep historical usage in an analytics pipeline. Enforce at a server-controlled entry point, where even clients without Pixie's SDK must pass the check. Use a small schema for rules so their matching cost is predictable. Synchronously reject excess public API traffic. An internal pipeline can choose bounded queueing when its callers can tolerate the delay.

## 2. Clarifying questions (S5)

| Ask | Design decision |
| --- | --- |
| Who should share a budget, and can you verify that identity at the check? | After authentication use the verified user, API key ID, or tenant. Before authentication use information the gateway can verify, such as the route and trusted source IP. |
| Is the budget a burst plus a sustained rate, an aligned window, or any trailing interval? | Ten uploads immediately plus refill, ten per UTC minute, and ten in every trailing 60 seconds admit different traffic. |
| Do we count attempts, admissions, completed work, or weighted cost? | The choice determines when to charge, how to handle retries and what an idempotency key identifies. An idempotency key lets the system recognize another attempt at the same operation. |
| Which requests can continue when the shared state is unreachable? | Establish which routes can use a reduced local budget and which need a trustworthy decision. |
| Which limits apply globally, and how much error is acceptable? | Record excess admissions and unused capacity separately. A strict cap can survive by refusing traffic even while some budget sits idle elsewhere. |
| What are peak traffic and the busiest subjects? | Size both the fleet and its busiest shard, the server group that owns a subset of keys. An even average can hide a saturated owner. |

Pixie can apply a verified user rule after authenticating an upload. For signup, the gateway can combine a route-wide cap with a source-IP rule. An office may share one public IP through network address translation (NAT), so an IP rule groups those users together. It also misses activity distributed over many IPs.

For an authenticated search request, the gateway can form subjects such as `user:42`, `tenant:acme`, and `api_key_id:k123` from the same verified identity context. For anonymous signup it can form `route:/signup` and `ip:203.0.113.7+route:/signup`. If identifying the tenant depends on a database lookup in the application, that tenant check runs there. Keep a coarse edge or gateway check in front of it to protect the lookup itself.

## 3. Sizing the request path

Assume 1 million peak requests per second (RPS) across three regions, three applicable rules per request on average, and 10 million distinct active subjects with three live keys each. Size the busiest region, using the global figures here to estimate the amount of work.

```text
1,000,000 requests/s × 3 checks/request = 3,000,000 rule checks/s
1 request to the limiter service per incoming request = up to 1,000,000 RPCs/s
10,000,000 subjects × 3 keys/subject × 100 B/key = 3 GB on primaries
```

A **primary** is the server in a shard that accepts updates. A **rule check** reads the current budget, evaluates the request, and updates the state if the algorithm charges it. A denial can still require a read and an evaluation. An **RPC** is a network call to the limiter service. That service can receive three Redis-backed checks in one RPC. Redis still evaluates all three. If the keys belong to three different shards, the limiter sends a command to each. If co-located keys can share a script, measure how much work that larger script saves.

The 100 bytes per key is an illustrative average, including the key, value and their per-key overhead. Measure the actual average under the deployed Redis encoding, then add replication, process overhead under load, and headroom. For throughput, suppose a load test at the latency target supports 50,000 *representative rule checks* per primary per second. At 60% target utilization, 3 million checks/s requires about 100 primaries in aggregate before accounting for regional placement and skew. Recalculate with measured capacity, including the actual mixture of same-slot scripts, denials, and hot keys.

The 10 ms target covers gateway-to-limiter networking, storage commands, and queueing in both services. If the limiter dispatches independent shard commands in parallel, the slowest required result controls the decision. Measure the combined p99 under peak load together with confirmed decisions, check timeouts, and fallback outcomes by rule class. The p99 of successful checks can look healthy while 5% of attempts time out. Set storage and service deadlines inside the latency budget to leave time for the gateway to apply its failure policy.

### Worked latency and memory estimates

Pixie also sets a 10 ms deadline for an individual limiter step. Reserve 2 ms at the gateway for processing a response or applying fallback. Give the limiter-service call an 8 ms deadline. Within that call, the service can allow at most 5 ms for shard responses and preserve time for its own routing and reply. These nested deadlines bound how long the caller waits for a decision. A slow shard can time out without waiting for its own default network timeout. The service must also bound its internal queue and cancel abandoned work where cancellation is safe. A debit already committed remains committed.

For example, assume 0.7 ms for the gateway/service round trip, 0.8 ms for the service/store round trip, and 1.0 ms for service, queueing, and store execution on one sample. That request spends about 2.5 ms. If it calls three shards in sequence at 0.8 ms per round trip, the network portion rises from 1.5 ms to 3.1 ms. Parallel dispatch can avoid two sequential waits, but the response time then depends on the slowest required shard. Measure p99 for that combined request path under the actual workload.

For memory, size for live keys rather than daily active users. If traffic creates 20,000 *distinct* new bucket keys per second for ten minutes and none has expired yet, those arrivals alone can add 12 million live keys. At the illustrative 100 bytes per key that is about 1.2 GB on primaries, plus replication and overhead. Bursts of new keys can change the sizing constraint even with a flat overall request rate. Ordinary request traffic mainly stresses throughput. High-cardinality keys and sliding logs can make memory the tighter constraint.

## 3.5. From one process to 1 million requests per second

![Pixie grows from one 50-RPS process to one million requests per second across three regions](assets/distributed-rate-limiter-hld/00-pixie-growth.svg)

Pixie starts at about 50 RPS on one server. By 10,000 RPS it has five replicas in one region. At 200,000 RPS Pixie launches in three regions, so distant uploads can depend on an inter-region link just to check a budget. At 1 million RPS, a large tenant can saturate one shard, and a policy rollout can affect enough legitimate clients to require a controlled migration. Each stage keeps the same upload semantics from the previous stage or explicitly changes the rule's scope.

### Phase 1. Refill one upload bucket

A **token bucket** stores a balance and the time at which that balance was saved. It starts full. On each upload, the limiter adds elapsed time times the refill rate, caps the result at the bucket's capacity, then subtracts the cost if enough tokens exist. The system calculates refill when traffic arrives. No timer needs to visit idle users.

| Time | State after refill | Request | State after the decision |
| --- | --- | --- | --- |
| 12:00:00 | 10 tokens | Ten uploads | Allow all ten. Save 0. |
| 12:00:03 | 0.5 tokens | One upload | Deny. The saved balance can stay at 0 as of 12:00:00. |
| 12:00:06 | 1 token | One upload | Allow. Save 0 as of 12:00:06. |

Capacity controls the immediate burst and refill controls the sustained rate. Starting full, a bucket with capacity `B` and refill `r` can admit at most `B + r × Δt` units in an interval of length `Δt`. Pixie's 10-token bucket refilling at 10/minute can admit up to 20 units over 60 seconds if the interval includes both endpoints. If product promises a ceiling over every trailing minute, use the window semantics in section 9.

When workers share a map, hold a lock around the complete update to the user's entry. The update stores the balance and its time together.

```text
lock user bucket
balance = min(capacity, saved_balance + rate × elapsed_since_save)
if balance < cost: release lock and return DENY
save (balance − cost, now)
release lock and return ALLOW
```

An idle map needs cleanup under the same expiry rule as a shared store. Otherwise a launch with a few thousand users can grow into a map of everyone who ever uploaded. Once the load balancer can route the next upload to a different process, its worker lock has no effect on the first process's bucket.

### Phase 2. Share the bucket and consume the last token

Pixie's load balancer spreads requests across five API replicas. Give those replicas one shared bucket per user in the region.

![The load balancer sends two uploads to different API replicas, and both replicas check one bucket on the eu Redis primary](assets/distributed-rate-limiter-hld/03-shared-regional-bucket.svg)

The figure follows calls A and B to the same primary in `eu`. A's check executes first and consumes the remaining token. Replica A runs its upload handler. Replica B returns `429` after the primary refuses B's check. A **Redis replica** copies the primary's state asynchronously and can be promoted if the primary fails. Section 12 shows the specific state the new primary can recover.

The topology gives the requests one balance. The order of the operations inside Redis decides whether both requests can spend it.

![Two API replicas check one remaining token with separate commands and then with an atomic script](assets/distributed-rate-limiter-hld/01-last-token-race.svg)

When A and B both read 1 before either updates the balance, they can both admit an upload. Moving the decision into Redis makes refill, check, and consume **atomic**. The primary finishes one script before processing the next command, so B sees the balance A left. Which request wins depends on execution order. The figure assumes both arrivals fall within the same clock tick, so refill adds zero between them.

Redis fits the regional rule because each check changes a small keyed record, the key can be routed to one owner, and Pixie tolerates a bounded burst from a single reset. A transactional database can also enforce the rule using a conditional update at one row. It still has to serialize work on that row. Compare measured update capacity, replication cost, latency, and durability needs before choosing the store. Pixie spends the stronger durability budget on partner exports.

Putting the debit inside `MULTI`/`EXEC` after a client-side read leaves the earlier read outside the transaction. Watching the key with Redis `WATCH` before the read makes the transaction conditional on the key remaining unchanged, but contending requests can then abort and retry. In the script, execution order settles the race during the first call. [Redis transactions](https://redis.io/docs/latest/develop/using-commands/transactions/)

The script below assumes Redis 7 or later and a fixed bucket configuration for the key. Validate positive finite inputs before calling it, and pass the TTL as a positive integer. The service sends the key, capacity, tokens per second, request cost in tokens, and an idle time to live (TTL) in milliseconds. The TTL must cover a full refill from empty. Reject a permanently oversized request before calling the script. Each result has the decision, the whole tokens remaining, and a retry delay in milliseconds.

```lua
-- KEYS[1] = bucket key
-- ARGV = capacity, tokens_per_second, cost, idle_ttl_ms
local capacity = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local ttl_ms = tonumber(ARGV[4])

local clock = redis.call('TIME')
local now_ms = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
local state = redis.call('HMGET', KEYS[1], 'tokens', 'last_ms')
local last_ms = tonumber(state[2]) or now_ms
local saved_tokens = tonumber(state[1]) or capacity
local effective_ms = math.max(now_ms, last_ms)
local tokens = math.min(capacity, saved_tokens + (effective_ms - last_ms) * rate / 1000)

if tokens < cost then
  local wait_ms = (effective_ms - now_ms) + (cost - tokens) * 1000 / rate
  return {0, math.floor(tokens), math.ceil(wait_ms)}
end

local remaining = tokens - cost
redis.call('HSET', KEYS[1], 'tokens', string.format('%.17g', remaining),
           'last_ms', effective_ms)
redis.call('PEXPIRE', KEYS[1], ttl_ms)
return {1, math.floor(remaining), 0}
```

The deny path changes neither balance nor expiry. A later check can compute the same refill from the last saved balance. By the time the key expires, ordinary elapsed time would have made the bucket full anyway. This relies on the TTL and time assumptions in section 7. Floating-point arithmetic and millisecond resolution are suitable for this approximate abuse rule.

The primary's clock avoids disagreement between gateways. The clamp also prevents a backwards step from crediting the same elapsed interval twice on that primary. A forward clock jump or promotion to a server with a different clock can still refill or expire a bucket early. The script's atomicity covers concurrent execution on one healthy primary. Section 12 covers what survives a failover. [Redis Lua API](https://redis.io/docs/latest/develop/programmability/lua-api/)

The limiter service can cache the script on each primary and call it with `EVALSHA`. If the primary returns `NOSCRIPT`, it did not execute that check. Load the script and retry within the existing deadline. If the service sees a timeout or loses the connection, it cannot infer whether the previous check ran. Section 12 handles that case. [Redis script cache](https://redis.io/docs/latest/develop/programmability/eval-intro/#cache-volatility)

### Phase 3. Put admission decisions in each region

A shared store in North America forces European uploads to wait for a transatlantic round trip. If that trip takes 80 ms, it alone exceeds the 10 ms budget. Move the upload bucket into each region. With three independently initialized buckets of 10, a user reaching all three can burst 30 uploads at once and sustain up to 30 uploads/minute after the burst. Pixie accepts this for the regional upload rule.

A user who usually reaches the same region sees one budget. During routing failover, the same user may reach a region whose bucket starts full. Pixie makes that behavior part of the upload contract. A home region per user is another design when normal traffic stays near its home and the product prefers one owner. A request arriving elsewhere then pays the remote hop or waits for a safe ownership change.

For exports, enforcing 9,000 independently in all three regions permits 27,000 in an hour. Pixie instead gives each region a **quota grant**, a reserved share of the 9,000 rights for that hour. One right permits one export admission.

![Three regional gateways check uploads in local Redis and exports in local spend ledgers, while a global allocator distributes committed grants off the request path](assets/distributed-rate-limiter-hld/06-multi-region-architecture.svg)

An upload in Europe checks Europe's Redis cluster, which owns the user's regional bucket. An export that passes its ordinary checks spends a right from the European grant at the local quota spender. The spender commits the debit in its durable ledger before the gateway forwards the request to the application.

The global allocator records each grant before issuing it. After committing three grants of 1,500, it can allocate at most 4,500 more this hour until it verifies an unused return. An existing grant lets Europe handle new admissions without contacting the allocator. Section 12 walks through how the allocator and spender recover when a region disappears during that hour.

### Phase 4. Protect the limiter itself

Pixie's large tenant Acme sends thousands of search requests per second. The tenant's requests all check one key, even if individual user keys spread evenly. Give unusually busy keys room away from ordinary user traffic, and reject obvious floods with a cheap prefilter at each gateway. A **prefilter** applies a separate local rule before a shared check. Its budget determines which bursts it drops early. Section 11 compares it with allocating spend rights.

New rules start in shadow mode and roll out by cohort, a group assigned by a stable subject or region. When the shared check fails, the gateway consults the route's policy from section 1. The limiter now needs a stable way to map a request to the correct state and to report the decision that came back.

By this stage, the request path and its operating controls cover these decisions.

| Change | What it protects |
| --- | --- |
| Gateway prefilter | Keeps obvious excess traffic away from the limiter service and Redis |
| Isolation for Acme's search key | Preserves capacity for unrelated keys on other shards |
| Shadow mode and stable cohorts | Gives operators a chance to see legitimate traffic that a new rule would refuse |
| Per-rule fallback | Lets searches continue within a small emergency budget while strict exports require a provable debit |
| Weighted search checks and separate outcome counters | Lets a rule protect server work or count failed attempts, even when each request has a different cost or outcome |

## 4. Core entities

Trace one request from user 42 to `POST /photos`.

| Entity | Value in the upload check |
| --- | --- |
| Request context | Method `POST`, route template `/photos`, authenticated user 42, region `eu` |
| Rule | Stable ID `r_upload`, with an upload match, user scope, token bucket, capacity 10 and refill of 10 tokens/minute |
| Descriptor | The concrete subject under that rule, `user:42` |
| Limit state | The saved token balance and its timestamp for this rule and subject in `eu` |
| Decision | Allow, limit denial, or check error, with budget and retry information where available |

The rule defines whose traffic belongs together. The descriptor identifies the particular subject. User 42's search and upload budgets have different rule IDs, even if both use the same descriptor.

## 5. Access patterns

| Operation | Frequency | How Pixie serves it |
| --- | --- | --- |
| Match applicable rules and extract subjects | Every request | Look up candidate rules by route and evaluate request-specific predicates in gateway memory |
| Check and charge an applicable budget | Per checked rule | Read and conditionally update one key, or spend one reserved right for the partner quota |
| Publish policy changes | Infrequent | Update durable config and distribute a versioned snapshot |
| Record a decision | Continuously, with sampling where appropriate | Enqueue on the request path. Deliver asynchronously. |
| Inspect remaining budget for support | Infrequent | Make an authorized read from its owner with scope and timestamp. A lease-based quota can report reserved and spent rights separately. |

Pixie's gateway sends one request to the limiter service containing a policy version and a list of rule IDs, descriptors, and costs. The service validates the version before dispatching work by state owner. It answers with one status per check and any applicable retry and budget data. An unsupported policy version returns a check error before any debit. The gateway can rebuild the checks from a supported policy snapshot within the remaining deadline or apply the rule's outage policy. If work may already have run, retry only through a path that can return a prior committed result without charging it again.

One Pixie request can carry a different cost per rule.

```text
Check(policy_version=42, region=eu, checks=[
  {rule: r_search_capacity, subject: route:/search, cost: 12},
  {rule: r_tenant_search,    subject: tenant:acme,   cost: 12},
  {rule: r_user_search,      subject: user:42,       cost: 1}
]) -> {
  decisions: [ALLOW, ALLOW, DENY],
  denial_reason: user_search_rate,
  retry_after_ms: 540
}
```

Once identity has been verified, the service receives normalized subjects and costs. This keeps arbitrary request parsing and business logic out of the shared check. The service still validates the rule IDs, supported config version, and bounds on each cost. A production system such as Envoy also sends descriptors to a separate service. Pixie's per-check cost and version fields are part of its own contract. [Envoy global rate limiting](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/other_features/global_rate_limiting.html)

## 6. Authoritative and disposable state

The versioned policy store owns the rule definitions. Each gateway uses its last validated snapshot during a config outage so requests can still be evaluated. Observe the active version because different gateways can temporarily enforce different policies.

For an approximate upload rule, the token balance records recent admissions and can be reinitialized after a failure. A single reset during ordinary operation can restore at most one bucket's capacity of extra tokens per affected key. Repeated resets can repeatedly restore that capacity. Pixie accepts the risk for this rule and monitors resets and evictions.

The partner quota needs authoritative state for the hour. The allocator must preserve issued grants. A region must preserve spends and any admission IDs that identify retries, or stop using that grant and conservatively count the entire grant against the hour. Request logs and cached balances can help debug the outcome. A lost grant or spend record cannot be reconstructed safely from sampled logs.

Runbook decisions follow the kind of state that failed.

- If the configuration publisher is unavailable, use the last validated version. Track how long instances keep it and provide a way to withdraw a bad version. Version history and approval records are themselves durable.
- If an ordinary bucket store is unavailable, apply the rule's fallback. Persistence can reduce cold-start resets. Choose how often to flush and what to replicate based on the amount of restored allowance the route can tolerate.
- If a regional spender loses its debit history, stop using the affected grant unless that history can be recovered. The allocator keeps the entire retired grant reserved against the hour. A healthy spender with a different valid grant can continue.
- If the allocator loses its reservation history, stop issuing new grants for that hour until the history is recovered. Existing rights can still be spent by healthy regional spenders. Issuance can resume for a later hour once its ledger is known to be empty and prior allocator instances can no longer issue grants for it.

## 7. Key design

A bucket key has a schema version, rule ID, scope, and encoded descriptor.

```text
example key       rl:v1:eu:r_upload:<subject-digest>
descriptor        user:42
state fields      tokens = 0, last_ms = 1796040006000
                  (12:00:06 UTC on 30 November 2026)
```

Canonicalize the descriptor before encoding it so all gateways produce the same key. When the identifier needs protection, use a keyed digest such as HMAC and keep the digest key out of logs. A plain hash of predictable IDs can be guessed. The rule ID keeps uploads and searches separate.

The policy version in section 5, such as `42`, identifies which rules and settings the gateway and service agreed to apply. The key schema version `v1` identifies how the bucket address and state are encoded. A config rollout can leave the bucket address unchanged. A key schema change can make the new rule see a separate balance, so plan how to carry state across it.

The same descriptor can name subjects under different rules. For example, `rl:v1:eu:r_upload:<u42>` and `rl:v1:eu:r_user_search:<u42>` use a digest of the same verified user ID. Their rule IDs prevent a search from draining the upload bucket. If a rule's subject is “user plus route,” encode both values in a stable order. If an operator needs to explain a specific decision, correlate its request ID with structured decision records instead of looking for a raw identity in Redis keys.

| Algorithm | Stored state |
| --- | --- |
| Token bucket | Saved token balance and its timestamp |
| Fixed window | Count and window ID, or a count keyed by window ID |
| Sliding counter | Two aligned counts and the current window start |
| Sliding log | Timestamp and unique ID for each retained event |
| Concurrency limit | Active reservation IDs and any expiry or ownership information needed to recover them safely |

### Idle expiry

The TTL is the time Redis keeps a key after the last successful charge in the sample script. An empty 10-token bucket with refill of 10/minute needs 60 seconds to reach capacity. Pixie uses 600 seconds, so under normal elapsed time an expired bucket and an exactly refilled bucket both start the next check full. Denied requests can leave the TTL alone with this policy. An expiry of 20 seconds could give a full burst after only 20 seconds. Forward clock jumps, administrative deletes, and eviction under memory pressure can also remove state early. Monitor those separately from expected idle expiry.

Other algorithms have their own retention rules. A fixed-window counter must live through the last instant in which that window can accept a charge. If older windows can still receive retried operations, retain enough state to resolve those retries.

### Redis Cluster slots

A **hash slot** is a numbered partition of the Redis keyspace. Redis Cluster assigns its 16,384 slots to primaries, and the client routes each key's commands to the primary that owns its slot. A script accessing several keys needs them in one slot. A **hash tag** places a chosen mapping value in braces so Redis hashes that portion of the key.

```text
rl:v1:eu:{u42-digest}:r_upload
rl:v1:eu:{u42-digest}:r_user_search
```

Keys with the same tag can participate in one script. Use that option for budgets that share a real ownership boundary. A per-user key and a global route key cannot both be co-located for every user while the users' traffic is spread across many shards. Independent keys can be dispatched in parallel to their respective owners. [Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)

## 8. Baseline architecture

User 42 from Acme sends the search request from section 5. In this example, the three enforced budgets live on separate Redis primaries in `eu`.

![Numbered search admission path through the edge, gateway, regional limiter, and three Redis primaries, with policy publication and decision logs off the request path](assets/distributed-rate-limiter-hld/05-distributed-architecture.svg)

1. The edge proxy receives `GET /search` and routes it to a gateway in `eu`. It can drop obvious floods before they reach the gateway.
2. The gateway verifies user 42 and their tenant Acme. The local prefilter permits this request. The gateway's cached policy version 42 matches three shared checks.
3. The gateway calls the regional rate limit service once with all three checks. The service verifies the policy version before using the descriptors and costs.
4. The service issues the checks in parallel to the primary that owns each key. The route and tenant budgets have 88 and 20 points after refill, so each spends 12. The personal bucket has only 0.1 token and needs one. Its primary refuses that check and leaves the saved bucket unchanged.
5. The service returns two allows and one denial. At 100 tokens/minute, refilling another 0.9 token takes 540 ms. The result carries that estimate. The other primaries have already deducted 12 points each. Section 10 explains when those partial charges are acceptable.
6. The gateway returns `429` with `Retry-After: 1` and the personal limit reason. The search service receives the request only if the enforced checks allow it. The gateway queues a decision event without waiting for its delivery.

The policy store publishes snapshots to the gateway and limiter service. Both use local copies while checking this request. For a partner export, Pixie also uses the regional quota spender shown in phase 3. The allocator reserves those grants in batches ahead of demand.

If the prefilter denies the request, the gateway can stop before making the RPC. If a shared check returns an error, the gateway follows the affected rule's outage policy. A **fail-closed** rule refuses traffic when the decision is unavailable. A **fail-open** rule lets traffic continue, potentially subject to a separate emergency cap. A confirmed limit breach still produces a denial.

If only the application can determine a rule's subject or cost, it can perform that check after routing and before expensive work. The gateway still protects the application from traffic it can identify earlier.

### Placement by available context

| Where a check runs | What it can enforce | Cost to account for |
| --- | --- | --- |
| Edge proxy or web application firewall | Broad limits by route, source IP, or other verified edge signals | A coarse identity can group unrelated users |
| Gateway process | Verified user or API key after authentication, plus a local prefilter | Its local balances cover only this process |
| Regional limiter service | Shared user, tenant, or backend capacity budgets | An RPC and each distinct state owner on the critical path |
| Application or worker | Checks that require a business lookup, actual query cost, or a resource reservation | The request already uses some application capacity |

An admitted search can still acquire a concurrency slot before it occupies a database connection. A login path with anonymous traffic can use a separate attempt policy and a challenge. A fresh export's final check spends a durable right from its regional grant.

During a Redis outage, the gateway still knows which rule and route failed. The search policy can switch to a smaller in-process budget that is separate from the normal prefilter's allowance. The upload rule refuses while its bucket owner is unreachable. A fresh partner export can still proceed if its ordinary guards allow it under their outage policies and its regional spender can commit the debit. Section 10 shows how to retrieve an approval that already exists. [Envoy Gateway local and global limits](https://gateway.envoyproxy.io/docs/concepts/rate-limiting/)

## 9. Algorithm choice per rule

Choose the traffic contract first. The upload bucket in phase 1 admits an immediate burst and refills continuously. The export quota has an aligned window with one shared ceiling. A password reset policy might instead allow at most five admissions in *any* trailing hour.

### Aligned and trailing windows

A **fixed-window counter** maps a request to a named interval such as 12:00–12:01 UTC and increments that interval's admitted count up to its cap. A limit of ten per minute can allow ten just before 12:01 and ten immediately after. Both windows satisfy the cap. The backend still sees 20 nearly simultaneous arrivals.

For an exact trailing-window limit, a **sliding log** checks the timestamps of prior admissions. At time `t`, remove entries at or before `t − W`, count the rest, and append the new event only if there is room. Store one entry per admission in the active interval. Use unique event IDs when several admissions can share a timestamp.

![At 12:01:15 a trailing minute retains the last 45 seconds of the previous aligned minute](assets/distributed-rate-limiter-hld/07-sliding-window.svg)

A **sliding counter** stores two adjacent aligned counts and the current window's start. At 12:01:15, 45 of the previous minute's 60 seconds still overlap the trailing interval. With 8 admissions in the previous minute and 2 so far in the current minute, it estimates `8 × 45/60 + 2 = 8`. If all eight old admissions were in the expired first 15 seconds, the true count is 2. If all eight were in the retained 45 seconds, the true count is 10. Use the log when either direction of error breaks the policy.

For example, with a cap of 9, the sliding counter permits the next one-unit request because the estimated count reaches 9. If all eight previous admissions were in the retained interval, the actual count would reach 11. The sliding log sees 10 before that request and refuses it.

### Output rate and work in flight

A **leaky-bucket queue** first admits a bounded number of waiting items and then releases them downstream at a paced rate. An internal export worker can release ten jobs per second and reject further arrivals when its queue is full. Queue depth determines how long the last admitted job must wait.

A **concurrency limiter** reserves a slot before work starts and releases it on completion. For a 20-connection pool, hold at most 20 active reservations for that pool. Give each reservation a unique ID so a repeated or delayed release cannot remove another request's slot. Recover orphaned reservations only when the underlying work has stopped. A TTL is safe for this purpose when the work is guaranteed to stop before expiry, or when a replacement owner can prevent the old worker from continuing. Otherwise expiry can admit a 21st active operation.

### Timestamp representation of a token bucket

The generic cell rate algorithm (GCRA) stores a **theoretical arrival time** `TAT`. Each unit of work advances that timestamp by one emission interval `T = 1/rate`. The time ahead of `now` represents what the bucket has already spent and is still refilling. With capacity `B`, the available balance is `B − max(TAT − now, 0) / T`.

```text
candidate = max(now, TAT) + cost × T
allow when candidate ≤ now + B × T, then save candidate
otherwise wait until TAT + cost × T − B × T if cost ≤ B
```

For `B = 3` and `T = 1 s`, a cost-2 request when idle advances `TAT` to two seconds ahead and leaves one available unit. A second cost-2 request at the same instant would advance it to four seconds ahead, so it must wait one second. A request whose cost exceeds `B` still exceeds the balance when the bucket is full, so waiting cannot help. An implementation can use integer time units if it defines how to round its configured rate.

### Algorithm and state cost

| Requirement | Mechanism | Cost to check |
| --- | --- | --- |
| Refill continuously with a configurable burst | Token bucket or equivalent timestamp representation | Constant state and arithmetic per subject |
| Cap admissions in an aligned interval | Fixed-window counter | Small count per active window. Arrivals can bunch across an interval boundary. |
| Cap every trailing interval exactly | Sliding log | One entry per retained admission plus expiration work |
| Estimate a trailing count | Sliding counter | Two counts and a timestamp, with error under uneven arrivals |
| Pace release of queued work | Leaky bucket with a bounded queue | A place to store waiting work and a defined maximum wait |
| Bound simultaneous work | Concurrency reservations | A record per active reservation, plus a safe release path |

A queue needs a deadline as well as a size limit. At ten jobs/s, a job behind 40 others waits roughly four seconds before release. An HTTP call with only two seconds left should receive a refusal or a separate asynchronous job contract. A concurrency check needs to follow the resource lifetime. For example, when an HTTP request times out but its database query keeps running, release the slot after the query has actually stopped. [NGINX rate-limiting and queueing example](https://docs.nginx.com/nginx/admin-guide/security-controls/controlling-access-proxied-http/)

## 10. Policy composition

A search from Acme's user 42 can match a regional backend-capacity rule, Acme's tenant rule, and a personal fairness rule. Each rule has its own key. All enforced rules must allow the request before the gateway starts a search. A shadow denial is recorded and has no effect on admission.

Precompute the list of candidate rules for each route template when a policy version loads. A request then evaluates only the relevant predicates, such as whether the user belongs to Acme. Use weights when a budget controls work. A query estimated at 12 points spends 12 units of the tenant's work budget, while it may still spend one unit of a separate request budget.

An Acme search can also match an API key quota. The point values and limits here are examples.

```text
regional:/search    50,000 points/second    charges 12 points
tenant:acme          2,000 points/second    charges 12 points
api_key_id:k123        500 requests/minute charges 1 request
user:42               100 requests/minute charges 1 request
```

The routes share an estimated cost model for requests that use the same backend. The API key and user rules still count requests. Compute a cost above zero and under the per-request ceiling before charging, and compare estimates with actual backend usage over time.

For authentication, the event that increments state and the request that consults it can differ. A response-side counter can count failed logins under an account. The following request can check that balance on several authentication routes. When several attempts are still in flight, the counter has yet to see their outcomes. If that delay matters, combine the failed-attempt rule with a pre-request attempt or concurrency limit. [Cloudflare on separate counting and matching expressions](https://blog.cloudflare.com/advanced-rate-limiting/)

### Partial charges and retries

Suppose the tenant rule spends one token and the personal rule refuses the request. If the tenant tracks attempts, the charge can be intentional. If both rules promise to count only admissions, the tenant balance is now lower than that promise permits. Repeating rejected attempts can accumulate charges, and a weight of 12 means one partial charge already costs 12 units.

For rules in one slot, a script can check every balance first and write the deductions only after all checks pass. Validate inputs and state before writing because a Redis script error can leave earlier writes in place. For a fresh export on independent shards, run the ordinary guards first and place the authoritative export charge last. That protects it from a later guard denial. A timeout on the final call still leaves the debit's outcome unknown.

![A fresh export consumes one right and records E42. Its retry retrieves the stored approval and leaves the balance unchanged.](assets/distributed-rate-limiter-hld/10-export-admission-retry.svg)

On replay, verify the subject and operation, then look up the admission ID at its spender before rerunning budget guards. If the spender already approved that ID, replay the approval. A guard balance may have changed since the original debit. If the spender confirms there is no approval, run the guards and attempt a fresh debit with the same ID. If the original outcome is still ambiguous, wait for recovery before trying another debit.

The final spend checks the ID again inside the same transaction that deducts the right and records the approval. Simultaneous retries can both see an empty lookup before reaching this transaction. Only one can commit a debit for that ID. Keep the record through the retry horizon, including across window changes. A confirmed temporary denial before a debit leaves the ID eligible for a later attempt. Before starting work, the application atomically creates a unique job reservation keyed by the same ID or returns the existing job. Only the holder of that reservation starts the export.

## 11. Scaling bottleneck

Redis Cluster distributes different keys across slots. Every regional request that touches Acme's search key still hits the one primary responsible for that key. If that primary's CPU saturates while its peers are idle, adding ordinary shards can spread other keys while leaving the bottleneck intact.

| Approach | Effect |
| --- | --- |
| Isolate the key | Put it on a dedicated shard or store so it competes with less unrelated traffic. It still has one primary's throughput. |
| Prefilter at gateways | Cheap local denials reduce shared checks during floods. Traffic can be refused locally while the shared budget has room. |
| Split a budget into static shares | Distinct keys handle separate shares. Skew can exhaust one share while others sit idle. |
| Grant dynamic shares | Reserve rights centrally and spend them near callers. Larger grants save allocator calls and can leave more budget sitting unused. |

For a fixed regional window of 1,600 search admissions, give 16 partitions 100 rights each and route users by a stable hash. The fixed sum caps total admissions at 1,600 if all decrements survive failover. A partition receiving 150 eligible requests refuses 50 once its 100 run out, even with empty neighboring partitions. Check that the keys actually land on different primaries. Sixteen slots can still share a single primary.

A local prefilter's effect depends on traffic split as well. Ten gateways each sized for a tenth of a budget can over-refuse when one sees half the traffic. In normal operation it can be set looser and the shared check still enforces the regional cap. During fail-open mode, only the emergency limits remain. Bound their aggregate using the maximum number of active gateways, burst settings, and any balances minted by restarts. If that aggregate would overload the backend, use a smaller fallback or reject.

Measure checks and writes separately. The Lua denial path still occupies the shard. Batch gateway RPCs to cut network overhead and use grants or early rejections to reduce actual central work.

### Estimate the effect of each scaling change

![One search key sends 50,000 checks per second to one Redis primary. With disjoint grants, local spenders check each request and the allocator reserves rights in batches of 500.](assets/distributed-rate-limiter-hld/11-hot-key-architecture.svg)

Suppose a regional check receives 50,000 attempts/s for one search key and the measured operating target is 30,000 checks/s per primary from section 3. Giving the key a dedicated primary can clear traffic from other keys, but this key already exceeds the target on its own. Distributing unrelated keys with additional primaries does not split this key's contention. Putting ten independent rules into one service RPC also does not reduce that key's own check rate.

If the gateway prefilter can drop 40% of those attempts under the policy, about 30,000 reach the owner. If the backend policy can use an aligned budget partitioned over several spenders, each spender can use a private share. Validate the maximum share and expected skew. Choose dynamic grants when spare budget needs to move between spenders. In the lower path, three spenders in the same region each check and debit their own share. For an aligned budget with one right per admission, 50,000 successful spends/s and 500 rights per grant require about 100 allocations/s if every grant is fully used. Local spenders still handle all 50,000 successful decisions as well as any refusals. Lower average grant use increases allocator calls per admission.

Distinguish CPU saturation from network round trips, memory pressure and write amplification. Cache route matches locally, combine independent calls per owner where useful, and keep denial cheap when the expiry policy supports it. Isolate predictable heavy rules so that a saturation event need not slow unrelated traffic.

## 12. Consistency through failover and partitions

### One primary serializes updates

Atomic execution answers which caller spends the last token on that primary. It also defines a clear point at which an admission takes effect during normal operation. A **linearizable** admission history behaves like a single sequential execution. A decision that finishes before another check starts must precede that check in the sequence, including across failures. If A receives a successful debit before B starts, B's decision must reflect A's debit and any subsequent refill if both refer to the same active budget.

![An acknowledged debit reaches the caller before the replica receives it, and promotion restores the previously spent token](assets/distributed-rate-limiter-hld/09-acknowledged-debit-loss.svg)

The primary starts with one token and reports that A consumed it. A replica still has one because Redis replication is asynchronous. The primary fails and the replica takes over before receiving the debit. With no refill, B can then spend the same token. The state loses the record of one debit, so the system admits one extra request. Actual loss depends on the writes missing from the promoted copy and on subsequent resets and clock effects. A hard bound requires a bound on the missing committed work and any other source of restored budget. Typical replication lag alone cannot supply it. Redis `WAIT` can reduce the chance of loss by waiting for acknowledgments from replicas, but Redis failover can still lose acknowledged writes. [Redis Cluster write safety](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/#write-safety), [Redis WAIT](https://redis.io/docs/latest/commands/wait/)

A timeout is ambiguous even if the primary stays healthy. The server may have committed a debit before its reply got lost. A best-effort abuse policy can accept conservative double charging or avoid retrying the debit. A strict policy replays the existing result by admission ID or checks the ID again atomically when committing the first debit, as in section 10.

### Ownership across regions

| Design | Guarantee and cost |
| --- | --- |
| Independent regional limits | Each region owns its own budget. Three full fixed-window budgets of 9,000 allow up to 27,000 total if each region enforces its own cap. |
| Home region per subject | One owner per subject. A remote request must reach that owner. Failover must carry committed state and exclude the old owner before the new one spends. |
| One global authority | The authority serializes admissions across regions. Distant requests pay a network round trip. Requests that cannot reach an authority capable of committing stop. |
| Preallocated quota grants | Regions spend previously reserved rights locally. A strict allocation preserves the global cap. Regions can refuse while another region still has rights. |

Imagine Region A and Region B both receive a request during a partition. There is one global right left. If each region treats it as locally available, they can admit two. A can admit safely if it already owns the right and B refuses. Prior allocation makes that decision possible without a cross-region message for either request.

### Preserve the export cap with grants

The allocator durably records a reservation against the current hour before telling a region to use it. It stores the window, the region, the amount, and a unique grant ID. The region reuses its grant request ID on retry so the allocator can return the existing grant. The regional spender commits each debit and admission ID as one operation before approving the export. Route retries for that ID to the same logical spend authority, or use a shared deduplication record that commits with the debit. With independent regional ID records, retrying in a second region can spend another right for the same export. One way to implement both authorities is a replicated log that commits through a majority and only promotes an owner whose state includes prior commits. If the required copies cannot agree, that authority stops issuing or spending.

The committed debit is Pixie's admission event. To cap admissions in real UTC, the spender needs to establish that its durable commit point falls inside the grant's hour. A check that starts before noon can finish after noon. Account for clock uncertainty and commit latency in the spend protocol, and stop accepting new debits near the boundary if the spender cannot prove which hour a commit would land in. An approval committed at 11:59:59 can still be returned at 12:00:01 because the reply does not spend a right. Keep the prior approval available past the cutoff for retries.

![The allocator keeps 4,500 rights reserved while Region A is unreachable. A verified close returns 600 and makes 5,100 rights available for new grants.](assets/distributed-rate-limiter-hld/08-quota-grants.svg)

Start with grants A, B, and C of 1,500 each. The allocator can grant another 4,500 before recovering any unused rights. Suppose A then admits 900 exports and becomes unreachable. The allocator keeps all 1,500 counted against this hour because A may still admit the other 600 or may have admitted them already. If A returns during the same hour and verifies its final count of 900, it can close the grant and return 600 rights. With no intervening grants, 3,900 rights still count against the cap and 5,100 are available for new grants. A lease's expiry can stop future use if every spender enforces the cutoff, but elapsed time alone cannot tell the allocator which rights were spent.

After a regional restart, recover the committed balance before continuing to spend. If the balance cannot be recovered, retire the grant without returning any rights. A separately reserved new grant can serve fresh admissions. It cannot resolve an admission ID whose prior outcome is still unknown.

To return rights, the spender commits an irrevocable close in the same authority that commits debits and reports the final spend count from that closed state. If ownership changes, the commit path can enforce a **fence**. Each owner carries a generation number. The authority accepts debits only from the current generation and rejects requests from an old owner that resumes after a pause or partition. The close applies to the grant under every generation. The allocator credits a return at most once, after verifying the final spend count and that no owner can spend from the grant again.

Request another grant before running out. If the region spends 100 rights/s and grant acquisition can take 500 ms, start renewal with more than 50 rights left to cover bursts and variation. During an allocator outage, a healthy region can use its remaining valid rights. With 300 left at 100 admissions/s, it has about three seconds of budget, possibly less if the hour ends first. It then rejects exports. The allocator enforces `sum of grant sizes − verified unused returns ≤ 9,000` for each hour. The sum still covers rights that were spent, rights still available to regions, and rights with unknown outcomes. If an approximate design knowingly duplicates up to three grants of 1,500 once, that policy allows up to 4,500 extra admits. If repeats are possible, include them in the bound.

## 13. Migration playbook (S1)

1. Add the rule in shadow mode using its own state namespace. Apply the same subject and charge semantics you plan to enforce. Observe per-rule denials, latency, and the distribution of affected subjects over a peak traffic cycle.
2. Inspect whether predicted denials match the product policy. A low aggregate denial rate can hide a large impact on one tenant. Compare the affected cohort against its legitimate usage and retry behavior.
3. Enforce for internal tenants, then increase a stable cohort by subject and region. All gateways that can serve a subject need the same cohort assignment. For a rule with one shared global budget, keep one authoritative counter and coordinate the cutover for the whole scope.
4. Keep the last validated rollback version available. If an enforced budget must survive rollback, preserve its state or define how to reconcile it before switching. Watch denial reasons, check p99, dependency errors, and client impact throughout.

A change to a descriptor or algorithm can invalidate the old balance. For an approximate change, run the new key in shadow from the same live traffic before switching. Observe over the algorithm's relevant history, then promote the warmed key instead of creating a third balance. Allowance differences during warmup can persist, so decide how much transition error is acceptable or explicitly migrate the balance. Merging or splitting subjects changes the contract, so verify the new policy against that new grouping. For the strict export quota, keep the same authority through a compatible rollout or cut over at a known hour boundary. Fence the old authority at cutover so it can no longer issue admissions and keep old outcomes available for retries.

### Ramp a new tenant search limit

Suppose Pixie plans to cap tenant searches at 1,000 requests/minute and runs the new rule in shadow for a peak traffic cycle. Suppose the shadow rule would refuse 100 of 100,000 requests overall, or 0.1%. If 80 of those refusals are in Acme's 200 requests, Acme would lose 40% of its traffic. Inspect Acme's route mix and cost, whether the descriptor merges unrelated applications, and whether its burst is expected. Choose the budget after examining that distribution. An authentication or safety rule can deliberately catch concentrated traffic, so compare the affected cohort with the objective of the rule.

After internal tenants, expand through stable 1%, 10%, 50%, and 100% cohorts. Define the cohort unit explicitly. If the unit is tenant, 1% of tenants can account for far more than 1% of traffic. Hold each step through a representative peak. Shadow predicts decisions for observed requests. Clients may change the traffic mix once they receive real denials, so track enforcement denials, the limiter's added p99, retry traffic, and client reports. Shadow checks impose work too. Include them in the latency and capacity measurements.

For a change from 100 to 40 requests/minute, the first step can reuse the old policy for enforcement and evaluate the lower policy separately. At the cutover, choose whether to carry existing debt into the new state or enforce using the warmed policy. Document the first-window behavior for affected clients. For a strict quota, a version rollback can change policy code while leaving the ledger in place. Switching to an older balance from before recent spends would restore budget.

## 14. Failure modes

### A user's burst grows after a scale-out

Five replicas start accepting close to five times the user's usual upload burst, with no corresponding rise in storage errors. Compare the owner and key recorded by each gateway for the same verified user and rule. Five local full buckets explain the result. Move admission to one shared owner or give the replicas disjoint rights explicitly. If the gateway retains a local prefilter, keep shared enforcement for traffic that passes it.

### A denied client periodically gets a full burst

A 10-token bucket refilling at 10/minute unexpectedly serves ten more uploads about 20 seconds after it was drained. Check the TTL, eviction and reset counters, and recent clock steps. A correctly retained empty bucket should have only about 3.3 tokens at 20 seconds. If expiry is the cause, set the TTL to at least the full-refill time plus margin and update it on successful charges. The sample keeps expiry independent of denials. Even if denials renew expiry, a depleted bucket can sit idle for 20 seconds and start full on the next request.

### One primary runs at 95% CPU

Compare per-primary command rate and latency with the cluster totals. Attribute checks by rule and inspect a sample of busy keys. If Acme's tenant key dominates, adding more primaries for other slots can improve cluster averages while the busy owner remains saturated. Measure whether the key fits a dedicated primary. If it does not, reduce checks before they arrive or change how the owner's budget is divided.

### Many routes become slower together

The gateway's limiter time increases across unrelated routes, but handler time after admission stays flat. Compare time waiting for the rate limit service with Redis execution and queue time. A saturated shard can tie up limiter workers and spread latency to requests for otherwise healthy shards. Keep queue sizes and deadlines bounded. A circuit breaker temporarily skips calls to an unhealthy dependency and applies each rule's failure policy. When it tests recovery, limit probes and confirm timeouts fall before restoring full traffic.

### A config push refuses legitimate traffic

The total denial rate moves slightly, but one stable tenant cohort sees a sharp increase in refusals. Check which config version each gateway actually loaded, including whether the service and gateway agree. Compare rollout traffic with the shadow population and see whether the denial comes from the intended subject. Roll back the policy or enforcement cohort using the last validated version. Preserve authoritative quota spends across that change.

### Memory rises with a flat active-user count

Separate the increase in live key count from growth in value size. A bucket with no expiry leaves a stale key per former subject. A rule using a raw URL or arbitrary header can also create many keys for one active subject. Verify TTL coverage on actual created keys. Bound descriptor dimensions, use route templates, and track distinct keys per rule. A log-based rule also needs a check on retained entries per key.

### Request volume rises after the gateway starts replying with 429

Compare logical client operations to total attempts if clients send stable request IDs. Look for requests retried immediately or clustered around a common retry time. Return a meaningful wait based on the denying budget. Have cooperating clients honor the minimum delay and add jitter before retrying. Watch total attempts and backend traffic together. Early denials should cost less than a full store check when repeated excess traffic is obvious.

### An office is throttled or the wrong user loses allowance

If many affected authenticated users share a public IP, the limiter may be enforcing the office's shared budget as though it represented one person. Compare the matched rule and subject type. Move authenticated fairness to a verified user or tenant rule. If observed requests and charged identities disagree, trace a gateway request through its trusted proxy chain or verified credential. Repair the identity mapping before trusting the counters.

### The request rate is below its cap and the pool is full

Check admitted rate, service time, concurrent connections, and queries that continued after client disconnects. Even a steady five starts/s can occupy about 50 connections if each holds one for ten seconds on average. At peak, the distribution and burst can make occupancy higher. Acquire a reservation before occupying the shared resource and release it when the work actually ends. A timer can reclaim orphaned reservations only when it also prevents overlap with the old work.

### Exports stop in one region or a retry spends twice

For a one-region outage, inspect available grant rights, local commit health, and allocator connectivity. A healthy local spender may legitimately exhaust its reserved share while the allocator is unreachable. Requests continue after a new safe grant arrives. If a retry spends twice, compare both admission IDs and the authorities that processed them. Stable IDs work only when the accepting authority can see the existing outcome. Recover the prior answer before attempting another debit.

## 15. Scope limits and per-rule outages

A global backend cap can protect capacity when many subjects stay within individual limits, but it admits whoever arrives first. A quiet tenant can still be refused while a busy tenant uses most of the capacity. Per-tenant reservations or fair scheduling change who receives capacity. Rate limiting by identity also leaves the problem of deciding whether many identities belong to coordinated traffic.

A weighted budget limits estimated work. One request can still exceed its estimate or occupy a connection for too long, so Pixie gives expensive searches a per-request cost ceiling, a deadline, and a separate concurrency rule.

Pixie chooses outage behavior for each rule. Typical searches can use a reduced emergency budget if load tests show the backend can absorb it. A failed credential-attempt check can refuse or require a challenge when the alternative is unbounded attempts. For the export quota, a region can admit if it can commit a debit from a valid grant. When neither valid rights nor a safe renewal is available, stop admitting until one becomes available.

A region can run out of emergency headroom even when its overall traffic looks normal. For example, if 24 gateways may each admit 80 search requests/s during a store outage, the steady-state upper bound is 1,920 requests/s before considering bursts or restart resets. If the backend can safely handle only 1,500 requests/s in that condition, a cap of 62 per gateway gives 1,488 requests/s before bursts. Choose the division using the active fleet limit and the extra load from bursts and restarts. Apply a separate policy to login or payment based on the consequences of uninhibited attempts.

The limiter's own endpoints need load bounds. Bound config delivery and grant renewal traffic as well as Redis checks. For example, stagger renewal retries after an allocator outage so clients can recover without overwhelming the new authority with repeated requests.

## 16. Staff-level trade-offs

| Compare | Quantify before deciding |
| --- | --- |
| Shared check vs allocated rights | Added p99, allocator traffic, rights stranded during skew, and behavior when an owner cannot commit |
| Disposable vs durable state | Which operation may be replayed or lost, how much extra traffic a reset allows, and which promises depend on durable records |
| Regional vs globally scoped rules | How many regions a subject can reach and total risk if each region admits its full budget |
| Availability vs enforced capacity | How much traffic can safely pass a degraded check and what existing traffic will see on rejection |

### Interview follow-ups

| Prompt | Work through the consequence |
| --- | --- |
| Where does the limiter run? | Put the earliest cheap check at the edge and use stronger rules wherever verified context is available. Walk an allowed request through all applicable owners. |
| How many calls does one request need? | Count one gateway RPC and the commands it sends to storage. A primary can own several slots and receive several scripts. Pipelining can combine their network exchanges, while a strict final debit may require a later exchange. |
| What changes after losing a primary? | Explain which acknowledged updates survive in that store. Then show what the same failure means for an approximate budget and a paid quota. |
| How do you keep an exact cap across regions? | Compare one remote authority with disjoint durable grants. Quantify stranded capacity and write volume. |
| What breaks first? | Name the busiest key or dependency. Compare its measured capacity to its own arrival rate. |
| How do you launch a new policy? | Show shadow impact per subject, the cohort plan, and what state survives rollback. |

### Cost model (S2)

Use illustrative unit prices and the throughput assumption from section 3. Suppose 100 primaries each need one replica, at a hypothetical \$0.20 per node-hour. With 730 hours/month, that is \$29,200/month. If a limiter-service instance handles 25,000 RPCs/s at the latency target, then 1 million RPCs/s needs 40 instances at full target load. At 60% utilization, round up to 67. At a hypothetical \$0.10 per instance-hour, that is \$4,891/month. Combined, the example costs about \$34,100/month before networking, telemetry, and the durable quota store.

An average of 200,000 requests/s over that month is about 526 billion requests, or about \$65 per billion. Peak throughput sets provisioned capacity. Average traffic supplies the cost denominator. Recalculate both after measuring traffic and accounting for regional headroom and failover.

Suppose prefiltering cuts checks by 20% across the measured peak, evenly across regions and slots. The illustrative 3 million checks/s drops to 2.4 million. At the 30,000 checks/s operating target, the aggregate estimate drops from 100 primaries to 80. At the stated node price and one replica per primary, that's about \$5,840/month of potential store savings before rounding by region. If a single busy key still needs its own primary, or capacity must survive a regional failover, that saving may be smaller. To justify the design, compare this spend and the request latency it adds to the capacity and incidents it protects.

### Team ownership (S3)

The gateway team owns identity extraction, the rule schema, deadlines, enforcement rollout, and the limiter latency budget. Product teams own policy values and the client experience for their routes. The partner quota owner defines what an admission means and approves its behavior during partitions. Keep those semantics in the rule contract so the platform can change a storage mechanism without silently changing the product promise.

Keep two versioned schemas between the teams. The request-context schema specifies which attributes the platform has verified and at which layer. The rule schema specifies matching fields, units, scope, expiry, cost and fallback. Product teams can propose a rate change without shipping application code. The platform can review whether the subject will create too many keys and require a shadow run for a change with wide impact. This gives teams a way to tune their own policy without adding independent counters inside each service.

## 17. Client contract

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 3
Content-Type: application/json

{"code":"upload_rate_limit"}
```

A confirmed limit breach yields `429`. If an outage prevents the limiter from making a trustworthy decision, Pixie can use `503 Service Unavailable` for a request it fails closed. `Retry-After` can be an HTTP date or a whole number of seconds. When Pixie has a state-based estimate, it sends seconds rounded up. [RFC 6585 §4](https://www.rfc-editor.org/rfc/rfc6585.html#section-4), [RFC 9110 §10.2.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

If a region exhausts its local grant while the allocator is unreachable, it cannot determine whether more global rights are available. Pixie returns `503` in that case and omits `Retry-After` if it cannot estimate recovery. If the allocator confirms the partner has exhausted its hourly quota, Pixie can return `429` with the estimated wait to the next hour.

For a token bucket, with half a token left, a cost of one and a refill of 10/minute, the wait is roughly three seconds under normal clock behavior. For a fixed-window denial, it is the time until the next window. If several enforced rules deny, use the longest known wait when all must clear. Other callers can spend the budget before this client retries, so clients still need backoff with jitter and a bounded retry policy.

For a verified client's own quota, Pixie can show a remaining budget and its scope on successful responses as well. Keep internal and shared thresholds private where disclosure would harm enforcement. If adopting the IETF proposal for quota fields, pin the draft version in the API contract. Draft 12 uses `RateLimit` for current information and `RateLimit-Policy` for the policy. Document the units of any legacy fields an existing client uses. [IETF RateLimit draft 12](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/12/)

### Fields clients can act on

Use a public reason such as `upload_rate_limit` or `tenant_export_quota` so a client can pick the correct retry or reduce work of the affected kind. Keep internal rule names in the operator logs. For a customer's own verified quota, success responses can give them a recent remaining budget with its time window and scope. If the result comes from one region's reserved rights, report that scope explicitly. A snapshot is advisory once other requests can spend the same balance.

For compatibility with existing clients, preserve the units they already use. GitHub documents its `x-ratelimit-reset` as a UTC Unix timestamp, while the numeric form of `Retry-After` is a delay. For example, an epoch reset 12 seconds ahead maps to a delay of 12 seconds at the time the response is generated. A client that treats the Unix value as a delay may wait far too long. [GitHub REST response headers](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)

A cooperative client can wait at least the advertised delay, add jitter, and stop once its own retry budget is exhausted. For mutations, reuse the operation's idempotency key. A published wait on an anonymous abuse route can be coarse if exposing precise state would reveal internal thresholds.

## 18. Identity and observability

Use a verified user or tenant ID, the ID of an authenticated API key, or a verified service identity. Take a source IP from the network peer if no trusted proxy forwarded the request. Behind proxies, configure the known topology and use the value derived from the trusted portion of the forwarded chain. In an ingress that receives traffic directly from the internet, strip or overwrite untrusted forwarding headers before propagating them. Store the API key's ID rather than its secret.

Measure latency and outcomes by stable rule and route IDs. Track dependency errors, emergency decisions, evictions, distinct keys per rule, config version, and grant use versus reserved rights. An increase in denials after a rollout needs a different response from an increase in check errors or emergency admissions after a store outage. Use sampled decision records with a request ID, outcome, rule ID, scope and config version for individual investigations. Keep raw credentials and user IDs out of logs and metric labels.

### Example metrics

```text
rate_limit_requests_total{route,outcome}              one gateway outcome
rate_limit_checks_total{rule,route,outcome}           one result per rule
rate_limit_shadow_checks_total{rule,route,outcome}    observe rollout impact
rate_limit_dependency_errors_total{dependency,cause}
rate_limit_check_duration_seconds{stage,outcome}      histogram
rate_limit_local_rejections_total{route,policy}
rate_limit_distinct_keys{rule,region}                 estimated gauge
rate_limit_unspent_grant_rights{region,quota_class}
rate_limit_active_config{region,version}              bounded version info
```

Use request counts to assess client impact and rule-check counts to assess store work. One denied request can contribute to several rule denials. For rollout analysis, inspect sampled events or a controlled tenant report instead of adding an unbounded tenant label to every metric. Store the client-visible reason and the internal rule ID alongside a request ID so a support question can be answered without repeating the debit.

Bound the gateway outcome labels to ordinary allow, confirmed denial, dependency failure, and emergency allow. A dependency error can still end in an emergency allow at the gateway. Compare each outcome's request rate with its limiter latency distribution so fast ordinary approvals cannot hide a rise in timeouts or fallback traffic.

Run replay and shadow evaluation with the real charge semantics and an isolated state namespace. A candidate policy that counts only responses needs the original response outcome in the replay input. Use policy-version annotations to align changes in denials, errors, and latency with deployment times.

## 19. Design recap

An upload has a regional per-user token bucket. One primary handles all checks for that key and serializes each refill and debit. Losing that primary can restore spent tokens. Pixie budgets for that error on this rule.

An export consumes a right durably reserved against its partner's UTC-hour cap. The allocator can commit the grant before the regional work arrives, so admissions need no cross-region lookup on the common path. When a region cannot safely spend or get more rights, availability drops and the cap still holds.

Backend search has a capacity rule and a concurrency rule. The first limits arrivals, while the second limits work occupying pooled resources. The gateway's prefilter reduces work at the shared limiter during floods.

## 20. Canonical prompts

| Prompt | First distinction to settle |
| --- | --- |
| Design public API rate limiting | Decide the subject and time semantics after authentication |
| Protect password resets | Clarify the trailing-window rule, completion signal, and outage behavior |
| Enforce a partner export quota | Define the admission event, retry identity, and global guarantee |
| Protect a shared inference pool | Bound work in flight alongside arrival cost and burst |
| Build an API gateway with rate limiting | Establish which identity and route information each enforcement layer can verify |
| Protect signup or outbound messaging | Decide which attempt counters and outcomes can be tied to a persistent subject |
| Allocate shared downstream capacity across services | Decide whether fairness needs reserved shares, a scheduler, or an aggregate cap |
| Limit GraphQL workload | Estimate per-query work before execution and set a ceiling for a single query |

## 21. Drill questions

<details><summary>Four upload gateways each start with six tokens for one customer. Requests can reach all four. How many simultaneous uploads can pass, and what changes with one shared atomic bucket?</summary>Up to 24 with four full balances. A single shared six-token bucket admits six and refuses the rest at that instant. All decisions for the key go through the same primary and each sees earlier deductions.</details>

<details><summary>A Redis primary acknowledges the last token, then fails before the replica receives the debit. The next request starts after the acknowledgment. What can happen?</summary>The promoted replica can admit the second request from the restored token. Both scripts were atomic on their respective primary. The combined history breaks the real-time guarantee because the acknowledged debit disappeared.</details>

<details><summary>The last successful charge empties a 12-token bucket that refills at six per minute. Can it expire 30 seconds later?</summary>An empty bucket needs two minutes to refill. After 30 seconds it would have only three tokens. Expiring then can restore nine extra tokens. Keep the key for at least two minutes under ordinary elapsed time, with a margin for the implementation.</details>

<details><summary>A strict quota is 1,200 per hour. Each of two regions has 500 rights. One region last reported 300 spent before disappearing. How many more rights can be issued, and when can that change?</summary>Only 200 unallocated rights can be issued. The missing region may have used its last 200. If its authority can confirm exactly 300 spent and permanently close the grant, it can safely return 200 more.</details>

<details><summary>A global check allows a search, but a later user rule denies it. What makes the first charge acceptable?</summary>It is acceptable if the first rule measures attempts. If the first rule counts admissions, it needs a shared atomic decision with the other checks or an admission protocol that preserves the intended charge event. Checking it last avoids later guard denials, and retries still need a stable ID.</details>

<details><summary>At peak, 200,000 requests/s each match three rules stored on different primaries. How much work remains after batching?</summary>Up to 200,000 gateway RPCs/s, 600,000 rule checks/s, and up to 600,000 shard commands/s before a local filter. One RPC per request does not make the three owners share script execution.</details>

<details><summary>A worker lease expires while the worker still owns a database connection. Does the concurrency cap hold?</summary>A new worker may acquire the freed slot and exceed the cap. The expired worker must have ended, or the system must revoke its ability to continue before replacing it.</details>

<details><summary>The spender approved an export before noon. The reply was lost. The retry arrives after noon when an ordinary budget would deny a fresh request. What should happen?</summary>Verify the caller and operation, then fetch the original approval by ID at the same logical spender before checking mutable budgets. The prior debit belongs to the earlier hour. Replay it without spending a noon right. Use the same unique application job reservation so the replay cannot start a second export.</details>

<details><summary>Two workers each read one token before beginning a MULTI/EXEC debit. Can both admit, and how does WATCH change it?</summary>Both can act on the earlier reads even if the two transactions execute one after the other. WATCH guards the balance read by causing EXEC to abort if the key changed. One worker must retry or give up. In a script the read and decision are inside the same atomic operation as the debit.</details>

<details><summary>One budget receives 50,000 checks/s and a primary is sized to 30,000. What would adding shards, prefiltering two in five requests, and using grants change?</summary>Adding unrelated shards leaves 50,000 checks/s on that key. Dropping two in five at the gateway leaves 30,000, with no further headroom at the target. With local grants of 500 and full use, 50,000 spends/s needs roughly 100 grant allocations/s. Check the cost of local spending and the effect of unused shares.</details>

<details><summary>Why can a 1% rollout by tenant generate far more than 1% of denials? What do you look at before expanding it?</summary>Tenants have unequal traffic and needs. Check shadow and live denial distributions for the enrolled cohort, especially high-volume clients. Compare their routes and costs to the rule's objective and confirm all gateways agree on cohort membership.</details>

<details><summary>Traffic is flat and Redis memory is rising. Which measurements distinguish retention from a bad descriptor?</summary>Check key count and entries per key by rule, sample TTLs on newly created keys, and compare distinct subjects to expected identities. A fixed key per subject without TTL retains old keys. A raw URL dimension can create many keys for the same subject.</details>

<details><summary>Redis responds in 200 ms during an incident. The complete limiter callback has 10 ms to finish. What sets the gateway's wait?</summary>The gateway caps its own limiter call and reserves time to act on the result. The service caps shard time and bounds queueing within that deadline. A breaker can skip calls to the sick dependency. The route's total p99 also depends on the other work it does and how often the limiter hits its deadline.</details>

### Mistakes to catch in an interview

- A diagram leaves the owner of each budget unspecified.
- A debit uses a stale client-side read.
- Request batching is counted as a reduction in all store work.
- A region reissues uncertain spend rights on expiry alone.
- A rollback restores an older balance and credits recent spends again.
- An endpoint uses its arrival cap as the sole control on pooled work.
- Every route inherits the same outage response.

## 22. Quick reference

| Design check | State the answer |
| --- | --- |
| Ownership | Rule, subject, time scope, and owner of each balance |
| Atomicity | Where the read, decision, and debit occur together |
| Failover | Which acknowledged mutations survive and what policy uses restored or missing state |
| Cross-region budget | Independent regional allowances, a remote owner, or reserved regional rights |
| Retries | Whether the outcome can be replayed and how long the ID survives |
| Operation | Capacity at peak, local fallback under failure, and rollout cohorts |

## 23. Related notes

- [Redis Persistence: RDB and AOF](../13-redis/05-persistence-rdb-and-aof.md), [Redis Replication and Failover](../13-redis/07-replication-and-failover.md), and [Redis Cluster](../13-redis/08-redis-cluster.md) cover the state store in more depth.
- [Rate limiter LLD](../../lld/rate-limiter-lld.md) covers class design, interfaces, and algorithm implementations.

## 24. References

- [Redis scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/), [Redis Lua API](https://redis.io/docs/latest/develop/programmability/lua-api/), and [Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/) document atomic execution and the store's consistency boundary.
- [Envoy global rate limiting](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/other_features/global_rate_limiting.html) shows a production descriptor-based interface.
- [Stripe rate limits](https://docs.stripe.com/rate-limits) gives examples of endpoint, global, resource and concurrency limits.
- [HTTP 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4), [Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3), and [RateLimit header fields draft 12](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/12/) specify the client-facing fields.

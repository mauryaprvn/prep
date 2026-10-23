# Rate Limiter LLD

## 1. Interview Positioning

- Shape: what two numbers does "100 per minute" leave out?
- Refill: how do the tokens of a million keys come back with no timer?
- Races: 200 requests for one key arrive at once. How many pass?
- Rules: a request passes the key rule and fails the tenant rule. What does it cost the key?
- Memory: a client sends from a million IP addresses. What bounds the table?
- Failure: the store of a rule times out. Does the request pass?
- Identity: a client writes its own `X-Forwarded-For`. Which address does the limiter count?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a rate limiter for an HTTP API. Each rule limits a client by API key, tenant or IP address. Some requests cost more than others. A request over the limit of a rule gets HTTP 429 and the time to retry. Support token bucket, fixed window, sliding log and sliding window.

The rate limiter is a library inside one API process. A middleware calls `Limiter.Allow` once for each request, before the handler. Limits that several instances share need a remote store, which sits behind the same `Algorithm` interface; [the HLD note](../system-design/10-problems/01-distributed-rate-limiter.md) covers it.

![The components of the rate limiter](assets/rate-limiter-lld/00-components.svg)

The middleware calls the limiter once for each request. Layers 1 to 8 derive each box. The running example: Acme's API with four rules, and a search from API key `k1`. A search on `/v1/search` costs 5 tokens; other routes cost 1.

![Allow for a search from key k1](assets/rate-limiter-lld/01-request-path.svg)

| Rule | Applies to | Counts by | Algorithm | Limit |
|---|---|---|---|---|
| `login-ip` | `/login` | client IP | `SlidingLog` | 5 in any minute |
| `per-key` | every route | API key | `TokenBucket` | bursts of 10, then 5 per second |
| `per-tenant` | every route | tenant | `TokenBucket` | bursts of 20, then 10 per second |
| `daily-quota` | every route | API key | `FixedWindow` | 10,000 for each UTC day |

| Action | What it does | Writes? |
|---|---|---|
| `Limiter.Allow` | Find the rules for a request, charge each one, return one decision. | Yes |
| `Middleware.Wrap` | Build a `Request` from HTTP, call `Allow`, write the headers, send 429 on a denial. | No |
| `Limiter.Reload` | Replace all rules in one step. | Yes |
| `Limiter.Sweep` | Remove the state of keys that equals a new entry. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Rule | One limit: which requests it applies to, what it counts by, and its algorithm. |
| Key | The string that a rule counts by, such as an API key or an IP address. Each key has its own state. |
| Cost | The number of tokens that one request uses. A search costs 5. |
| Token | One unit of allowance. A request passes when its key has as many tokens as its cost. |
| Capacity | The most tokens that a token bucket holds. It is also the largest burst. |
| Interval | The time to earn one token. 200 ms gives 5 tokens per second. |
| Window | A time range that counts tokens. A fixed window starts at fixed times; a sliding window ends now. |
| Charge | Take tokens from a key for one request. |
| Refund | Give a charge back after a later rule denies the same request. |
| Decision | The result for one request: allowed or denied, the limit, the tokens left, and the wait. |
| Retry-After | The wait before the same request can pass. The HTTP header has the same name. |
| Dry run | A rule that reports a denial but never denies. |
| Fail open | When the store of a rule fails, the rule allows the request. Fail closed denies it. |
| Shard | One of the 64 parts of a `Table`. Each shard has its own mutex. |
| Idle time | How long an entry can go unseen before its state equals the state of a new entry. |
| Overflow entry | The entry that new keys share when their shard is full. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Are bursts allowed? | Yes. `TokenBucket` has a capacity for the burst and an interval for the rate. Layer 1. |
| Must the limit be exact? | `TokenBucket` and `SlidingLog` are exact. `SlidingWindow` estimates with two counters for each key. Layers 2 and 8. |
| Can one request match several rules? | Yes. Every rule must allow it, and a denied request gets a refund from the rules that charged it. Layer 4. |
| How many keys? | Clients choose them, for example with many IP addresses. `Table` caps the keys and sweeps idle ones. Layer 5. |
| What if the store for a rule fails? | `Rule.FailOpen` decides for each rule. Layer 6. |
| Which client IP counts? | The address that our load balancer saw, never a header that the client wrote. Layer 7. |
| Over the limit: reject, or wait in a queue? | Reject with 429 and Retry-After. A queue holds a goroutine and a connection for each request in it. |
| One process, or many instances that share a limit? | One process here. A shared limit is an `Algorithm` backed by Redis; `Limiter` does not change. |
| Can rules change while the process runs? | Yes. `Reload` replaces the whole list. A rule that keeps its `Algo` keeps its state. |

**Assumptions:** one process; the router gives route templates; authentication runs before the limiter and sets the API key and tenant; our load balancer appends the client address to `X-Forwarded-For`; the clock is `time.Now`, with its monotonic reading.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| A burst, then a steady rate | Key `k1` sends 12 requests at 09:00:00. | 10 pass. The 11th gets 429 with Retry-After 1. |
| An exact wait | `k1` is empty at 09:00:00.000 and sends a search at .730. | 429. The limiter computes a wait of 270 ms; the header says 1 s. |
| Concurrent requests | 200 goroutines send for `k1` at the same instant. | Exactly 10 pass. |
| Several rules | Keys `k1` and `k2` used the tenant's 20 tokens. Then `k3` sends a search. | 429 from `per-tenant`. `k3` still has all 10 of its tokens. |
| Memory bound | A client sends from a million IP addresses. | The table holds at most its key cap. |
| Store failure | The store behind a shared rule times out. | A fail-open rule lets the request pass. A fail-closed rule gives 503 and refunds earlier charges. |
| Dry run | A stricter rule ships with `DryRun`. | Requests pass. Each denial that it would make is a `WouldDeny` event. |
| A fake client IP | A client sets `X-Forwarded-For: 1.2.3.4`. | The limiter counts the address that the load balancer saw. |
| Login attempts | One IP sends 6 logins in 5 seconds. | Logins 1 to 5 pass. The 6th waits 55 s. |
| Daily quota | `k1` makes its 10,001st call of the UTC day. | 429 until 00:00 UTC. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: A Burst, Then a Steady Rate

**Requirement:** key `k1` sends 12 requests at 09:00:00. 10 pass, and the 11th gets 429. Over a long time, `k1` gets 5 per second.

**First attempt: a counter for each fixed clock window.**

```text
limit: 5 per minute, one counter per clock minute
09:00:59.0   5 requests -> window 09:00, count 5    all pass
09:01:00.0   5 requests -> window 09:01, count 5    all pass
             10 requests passed in one second
```

**Fails because:** the counter resets at a fixed time, so a client gets up to 2 × limit across a boundary, and the limit does not say how large a burst may be. That breaks A burst, then a steady rate. It is still the right algorithm for a calendar quota (Layer 8).

**Invariant (safety):** in any time T, a key gets at most capacity + T / interval tokens.

**Smallest change:** the `TokenBucket` with two numbers: a capacity for the burst and an interval for the rate. Each key has a `bucket` with its tokens and the time `last` at which they were exact. `take` refills, checks and charges:

![Tokens of key k1 over three seconds](assets/rate-limiter-lld/02-rate-and-burst.svg)

```go
// take runs with the shard lock held (Layer 3).
func (b *TokenBucket) take(s *bucket, cost int64, now time.Time) Result {
	b.refill(s, now) // Layer 2
	if s.tokens >= cost {
		s.tokens -= cost
		return Result{Allowed: true, Remaining: s.tokens}
	}
	// the next token arrives at last+every, then one more each interval
	wait := time.Duration(cost-s.tokens)*b.every - now.Sub(s.last)
	return Result{Remaining: s.tokens, RetryAfter: wait}
}
```

For `per-key`, capacity 10 and interval 200 ms give at most 10 + 10 s / 200 ms = 60 tokens in 10 seconds. A new key starts full, so it needs no setup call. A denial charges nothing.

> [!IMPORTANT]
> **P1. State a limit as a burst and a rate, not as one count.** Holds when clients send in bursts, and the server can absorb a known burst.

## 7. Layer 2: Refill With No Timer

**Requirement:** `k1` is empty at 09:00:00.000 and sends a search (cost 5) at .730. It gets 429 with an exact wait of 270 ms. No goroutine visits a million keys.

**First attempt: refill from the last request, and set `last` to `now`.**

```text
interval 200 ms; a client sends every 150 ms
t=150   earned 150/200 = 0 tokens; last = 150
t=300   earned 150/200 = 0 tokens; last = 300
t=450   earned 0; the client never earns a token
```

**Fails because:** each request throws away the part of an interval since the last token, which breaks the rate of Layer 1. A ticker that refills every bucket fails another way: a million keys at 5 refills a second is 5 million updates a second, also for keys with no traffic.

**Invariant (safety):** the tokens and `last` are integers, `last` moves only by whole intervals, and a refill never adds tokens for time it already counted.

**Smallest change:** a lazy refill when a request arrives. It adds whole intervals since `last` and moves `last` by those intervals, not to `now`:

![Refill and wait for a search at 09:00:00.730](assets/rate-limiter-lld/03-lazy-refill.svg)

```go
func (b *TokenBucket) refill(s *bucket, now time.Time) {
	if !now.After(s.last) {
		return // this request read the clock before the request that set last
	}
	n := int64(now.Sub(s.last) / b.every) // whole tokens earned since last
	if n >= b.capacity-s.tokens { // enough to fill; time while full earns nothing
		s.tokens, s.last = b.capacity, now
		return
	}
	s.tokens += n
	s.last = s.last.Add(time.Duration(n) * b.every) // keep the part of an interval not yet earned
}
```

The test `n >= b.capacity-s.tokens` does not compute `s.tokens + n`: after a long idle time `n` can be close to the `int64` maximum, and the sum would wrap. The guard `!now.After(s.last)` handles a request that read the clock first but got the lock second.

### Your turn

`k1` has 0 tokens and `last` = .000. A search (cost 5) arrives at .730. What are the tokens, `last` and the wait?

<details><summary>Answer</summary>n = ⌊730 / 200⌋ = 3, so tokens = 3 and last = .600, not .730. 3 < 5, so the request is denied: wait = 2 × 200 − (730 − 600) = 270 ms. The header says Retry-After: 1, rounded up.</details>

> [!IMPORTANT]
> **P2. Refill lazily from a timestamp, and move the timestamp by whole units only.** Holds when the state is read only on a request, and the unit is an integer of nanoseconds.

## 8. Layer 3: Concurrent Requests

**Requirement:** 200 goroutines send for `k1` at the same instant, with 10 tokens in its bucket. Exactly 10 pass.

**First attempt: read, check and write the bucket in three steps.**

```text
k1 holds 1 token
g1   read tokens = 1        g2   read tokens = 1
g1   1 >= 1: allow          g2   1 >= 1: allow
g1   write tokens = 0       g2   write tokens = 0
```

**Fails because:** two requests spend one token, which breaks Concurrent requests. One mutex for all keys fixes it but makes every request wait on every other: 139 ns per `Take` at 8 goroutines on one key, against 8.4 ns with shards.

**Invariant (safety):** refill, check and charge for one key run under one shard lock, and a key never holds more than its capacity.

**Smallest change:** a `Table` for each algorithm, with 64 shards. A key hashes to one shard with a seed that is random for each process, so a client cannot aim keys at one shard. `Table.do` is the only place that touches the state of a key:

![Keys hashed to 64 shards](assets/rate-limiter-lld/06-sharded-table.svg)

```go
// do runs fn on the state of key, with the shard lock held. fn must not block.
func (t *Table[S]) do(key string, now time.Time, fn func(s *S) Result) Result {
	sh := &t.shards[maphash.String(t.seed, key)%shardCount]
	sh.mu.Lock()
	defer sh.mu.Unlock()
	e := sh.keys[key]
	if e == nil {
		if len(sh.keys) < t.maxKeys {
			e = &entry[S]{state: t.newState(now)}
			sh.keys[key] = e
		} else {
			if sh.overflow == nil {
				sh.overflow = &entry[S]{state: t.newState(now)}
			}
			e = sh.overflow // Layer 5: the shard is full, new keys share one entry
		}
	}
	if now.After(e.seen) {
		e.seen = now
	}
	return fn(&e.state)
}
```

A Redis algorithm runs the same three steps in one Lua script, for the same reason.

> [!IMPORTANT]
> **P3. Do the read, the check and the write of one key in one atomic step, and stripe the locks by key.** Holds when the state of one key changes in one place, and different keys never need each other.

## 9. Layer 4: Several Rules

**Requirement:** keys `k1` and `k2` used the tenant's 20 tokens. Then `k3` sends a search. It gets 429 from `per-tenant`, and `k3` still has all 10 of its tokens.

**First attempt: charge each rule in order, and keep the charges on a denial.**

```text
per-tenant earns 1 token each 100 ms; the tenant has 0
.0   k3 search: per-key 10 -> 5; per-tenant denies
.1   k3 search: per-key  5 -> 0; per-tenant denies
.5   tenant has 5 again; k3 search: per-key denies
```

**Fails because:** a denial by a later rule still spends tokens on the earlier rules, so `k3` has 0 tokens and never got one response. That breaks Several rules.

**Invariant (safety):** a request is charged on every rule that applies, or on none.

**Smallest change:** `Allow` runs two passes. The check pass finds the rules that apply and rejects a cost that no wait can satisfy; nothing changes in it. The charge pass calls `Take` on each rule in order, and on the first denial refunds the rules it charged, in reverse order:

![Allow for k3: the tenant rule denies](assets/rate-limiter-lld/07-charge-and-refund.svg)

```go
	now := l.now() // one time for every rule, so a Refund matches its Take
	d := Decision{Allowed: true}
	charged := make([]step, 0, len(steps))
	for _, s := range steps {
		res, err := s.rule.Algo.Take(s.key, req.Cost, now)
		if err != nil {
			// Layer 6: the fail mode of the rule decides
		}
		if !res.Allowed {
			if s.rule.DryRun {
				l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: WouldDeny})
				continue
			}
			l.refund(charged, req.Cost, now) // in reverse order
			l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: Denied})
			return Decision{RuleID: s.rule.ID, Limit: s.rule.Algo.Limit(),
				Remaining: res.Remaining, RetryAfter: res.RetryAfter}, nil
		}
		charged = append(charged, s)
		if !s.rule.DryRun && (d.RuleID == "" || res.Remaining < d.Remaining) {
			d.RuleID, d.Limit, d.Remaining = s.rule.ID, s.rule.Algo.Limit(), res.Remaining
		}
	}
	return d, nil
```

A `TokenBucket` refund adds the tokens back with `min(capacity, tokens + cost)`. A refund is not a lock: between `Take` and `Refund`, another request for `k3` sees 5 tokens instead of 10. The error goes one way only: a refund can cause an extra denial, never an extra pass. Put the rule that denies most often first, so there is less to refund.

### Your turn

In the trace above, `k3` sends two searches at .0 and .1 with the refund in place. How many tokens does `k3` hold after each?

<details><summary>Answer</summary>10 after each. per-key charges 5, per-tenant denies, and Allow refunds per-key with min(10, 5 + 5) = 10. The denied requests cost k3 nothing.</details>

> [!IMPORTANT]
> **P4. Charge the rules in order, and refund them in reverse on the first denial.** Holds when a refund can only cause an extra denial, never an extra pass.

## 10. Layer 5: Memory Bound

**Requirement:** a client sends from a million IP addresses. The table holds at most its key cap, and removal of idle keys changes no decision.

**First attempt: a map that keeps every key, and evicts the least recently used key when full.**

```text
attacker   sends from new addresses: the map grows by 1M entries
LRU cap    the attacker's own empty bucket is evicted
next       the attacker gets a new, full bucket
```

**Fails because:** with no cap, memory grows with the keys that clients choose; with LRU, an attacker evicts its own empty bucket and gets a full one back. Both break Memory bound.

**Invariant (safety):** a table never holds more keys than its cap, and a sweep removes only state that equals the state of a new entry, so it never changes a decision.

**Smallest change:** a key cap for each shard, with one shared overflow entry when the shard is full (Layer 3 code), and a `Sweeper` that removes entries unseen for the idle time of their algorithm:

| Algorithm | Idle time | Why the old state equals a new one |
|---|---|---|
| `TokenBucket` | capacity × interval | Any bucket refilled to capacity, and a new bucket starts full. |
| `FixedWindow` | window | The window that held the count ended. |
| `SlidingLog` | window | Every timestamp left the window. |
| `SlidingWindow` | 2 × window | Both counts belong to windows that ended. |

For `per-key` the idle time is 10 × 200 ms = 2 s. A full shard shares its overflow entry so it does not deny every new key, so one attacker with many addresses cannot block every new user. `ByIP` keys an IPv6 address by its /64, because one host often holds a whole /64.

> [!IMPORTANT]
> **P5. Remove only state that equals a new entry, and cap new keys into a shared overflow.** Holds when a new entry has a known default state, and the cap is per shard.

## 11. Layer 6: Store Failure and Dry Run

**Requirement:** the store behind a shared rule times out. A fail-open rule lets the request pass; a fail-closed rule gives 503 and refunds earlier charges. A stricter rule in dry run reports what it would deny.

**First attempt: one fail mode for the whole limiter.**

```text
fail open for all    Redis down: login-ip allows every attempt
                     brute force on /login runs with no limit
fail closed for all  Redis down: every public read gets 503
```

**Fails because:** one flag either turns off login protection or blocks every public read, which breaks Store failure. A fail-open rule with no signal is a limit that is off with nobody aware of it.

**Invariant (safety):** every store error and every dry-run denial reaches the `Observer`, and a fail-closed error refunds the rules already charged.

**Smallest change:** `Rule.FailOpen` and `Rule.DryRun`, and an `Observer` port that receives `Denied`, `WouldDeny` and `StoreError` events:

![The global rule fails to reach Redis](assets/rate-limiter-lld/08-store-error.svg)

```go
		if err != nil {
			l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: StoreError, Err: err})
			if s.rule.FailOpen || s.rule.DryRun {
				continue
			}
			l.refund(charged, req.Cost, now)
			return Decision{RuleID: s.rule.ID, Limit: s.rule.Algo.Limit()},
				fmt.Errorf("%w: rule %s: %w", ErrUnavailable, s.rule.ID, err)
		}
```

`Observe` runs on the request path, after every lock is released, so it must not block: a metrics implementation adds to a counter. A dry-run rule is charged and refunded like any other rule, so its counts match what it would see if it were enforced. Alert when the rate of `StoreError` events is above zero for a fail-open rule.

> [!IMPORTANT]
> **P6. Choose the failure mode for each rule, and make every fallback visible.** Holds when rules protect things of different value, and someone watches the events.

## 12. Layer 7: The Client IP

**Requirement:** a client sets `X-Forwarded-For: 1.2.3.4`. The limiter counts the address that our load balancer saw.

**First attempt: take the leftmost address of `X-Forwarded-For`.**

```text
client 203.0.113.7 sends    X-Forwarded-For: 1.2.3.4
load balancer appends       X-Forwarded-For: 1.2.3.4, 203.0.113.7
leftmost                    1.2.3.4: whatever the client wrote
```

**Fails because:** the client writes a new address on each request, so `login-ip` counts a new key each time, which breaks A fake client IP.

**Invariant (safety):** the IP key is the address that the first proxy we trust saw, never a value that the client wrote.

**Smallest change:** `ClientIP` reads `X-Forwarded-For` only when the peer is a trusted proxy, and from the right; each proxy appends the address it got the request from:

```go
func ClientIP(r *http.Request, trusted []netip.Prefix) string {
	peer, err := netip.ParseAddrPort(r.RemoteAddr)
	if err != nil {
		return ""
	}
	addr := peer.Addr().Unmap()
	if !isTrusted(addr, trusted) {
		return addr.String() // a direct client: its header means nothing
	}
	hops := strings.Split(strings.Join(r.Header.Values("X-Forwarded-For"), ","), ",")
	for i := len(hops) - 1; i >= 0; i-- {
		a, err := netip.ParseAddr(strings.TrimSpace(hops[i]))
		if err != nil {
			break // entries left of a bad entry cannot be trusted
		}
		addr = a.Unmap()
		if !isTrusted(addr, trusted) {
			return addr.String()
		}
	}
	return addr.String()
}
```

> [!IMPORTANT]
> **P7. Trust only what your own proxies added: read a forwarded chain from the right.** Holds when each proxy appends the address of its peer, and you know which proxies are yours.

## 13. Layer 8: Window Algorithms (optional)

**Requirement:** one IP sends 6 logins in 5 seconds: logins 1 to 5 pass, and the 6th waits 55 s. `k1` makes its 10,001st call of the UTC day and gets 429 until 00:00 UTC.

**First attempt: a sliding log, exact, for every rule.**

```text
sliding log    1M keys x 100 per minute x 8 bytes = 800 MB
token bucket   1M keys x 32 bytes                 =  32 MB
```

**Fails because:** memory grows with the limit, not with the number of keys, which breaks Memory bound at scale. One algorithm cannot fit every rule: a calendar quota wants the reset that Layer 1 rejected, and a login limit wants an exact count.

**Invariant (safety):** after `RetryAfter`, the same cost passes if no other request takes the tokens first, for every algorithm.

**Smallest change:** an `Algorithm` for each rule. `SlidingLog` keeps a sorted timestamp for each token, for small exact limits; `FixedWindow` keeps a count for each calendar window, for quotas; `SlidingWindow` estimates from two counts, for per-minute limits with many keys:

![The boundary burst under three window algorithms](assets/rate-limiter-lld/04-window-boundary.svg)

```go
// SlidingLog.Take, with the shard lock held: drop old entries, then count.
s := trim(*log, t-int64(l.window))
n := int64(len(s))
if n+cost <= l.limit {
	// insert cost copies of t in sorted order; usually at the end
	return Result{Allowed: true, Remaining: l.limit - n - cost}
}
// cost fits when the oldest n+cost-limit entries have left. Entry e leaves at e+window.
e := s[n+cost-l.limit-1]
return Result{Remaining: l.limit - n, RetryAfter: time.Duration(e + int64(l.window) - t)}
```

For `login-ip`, attempts at :00 to :04 fill the log, and a sixth at :05 needs the :00 entry to leave at 09:01:00, so it waits 55 s. `FixedWindow` uses `Truncate`, so a 24-hour window starts at 00:00 UTC, and its `Refund` lowers the count only when `now` falls in the stored window.

![Estimate for a sliding window at 09:01:15](assets/rate-limiter-lld/05-sliding-estimate.svg)

`SlidingWindow` assumes that the requests of the previous window were spread evenly: `estimate = current + previous × (1 − elapsed / window)`. Cloudflare measured this estimate on 400 million requests: 0.003% got the wrong decision. It uses `float64` because it is approximate anyway; the token bucket stays in integers because it is exact.

### Your turn

A `SlidingWindow` has a limit of 10 per minute. The previous minute had 8 requests, the current one has 3, and 15 s of it have passed. Does a request of cost 1 pass?

<details><summary>Answer</summary>Yes. estimate = 3 + 8 × (1 − 15/60) = 3 + 6 = 9, and 9 + 1 ≤ 10. The next request sees 4 + 6 = 10 and is denied.</details>

> [!IMPORTANT]
> **P8. Pick the limit shape for each rule: an exact log for small limits, a calendar window for quotas, an estimate at scale.** Holds when the rules differ in size, in reset semantics and in how exact they must be.

## 14. How We Derive the Entities

**Nouns:** limiter, api, rule, client, request, api key, tenant, ip address, cost, retry time, algorithm, token bucket, fixed window, sliding log, sliding window; from the requirements: middleware, decision, result, table, bucket, sweeper, observer, event, clock.

| Noun | Becomes | Reason |
|---|---|---|
| Limiter | Entity → `Limiter` | Layer 4: one for each process. It holds the rules from one `Reload` to the next and charges all or none. |
| Rule | Entity → `Rule` | Layers 4 and 6: an ID, what it applies to, one key, one algorithm, and its fail mode. |
| Request | Value Object → `Request` | The fields that rules match on and count by. The middleware builds it once. |
| Decision | Value Object → `Decision` | Allowed or denied, the tightest limit, the tokens left and the wait. |
| Result | Value Object → `Result` | What one algorithm decides for one key. |
| Algorithm | Interface → `Algorithm` | Layers 1 and 8: a strategy for each limit shape. A Redis store is one more type, so it is also the port. |
| Token bucket | Implementation → `TokenBucket` | Implements `Algorithm` and `Sweeper` (Layers 1 and 2). |
| Fixed window | Implementation → `FixedWindow` | Implements `Algorithm` and `Sweeper`: a count for each key and calendar window (Layer 8). |
| Sliding log | Implementation → `SlidingLog` | Implements `Algorithm` and `Sweeper`: a timestamp for each token (Layer 8). |
| Sliding window | Implementation → `SlidingWindow` | Implements `Algorithm` and `Sweeper`: two window counts for each key (Layer 8). |
| Table | Entity → `Table` | Layers 3 and 5: the state of every key, in locked shards, with a key cap. |
| Bucket | Entity → `bucket` | Layer 2: the tokens of one key and the time they were exact. |
| Sweeper | Interface → `Sweeper` | Layer 5: a port that removes idle key state, which equals a new entry. |
| Middleware | Entity → `Middleware` | Layer 7: the HTTP adapter. It builds a `Request` and turns a `Decision` into the status code and headers. |
| Retry time | Derived → `Result.RetryAfter` | Layer 2: computed from the state of the key at the time of the denial. |
| Observer | Interface → `Observer` | Layer 6: a port; metrics code receives denials and store errors. |
| Event | Event → `Event` | Layer 6: a denial, a dry-run denial or a store error that happened at one time. |
| Client | Attribute → `Rule.Key` | The limiter sees a key for a client: an API key, a tenant or an IP. |
| API key | Attribute → `Request.APIKey` | One field. `ByAPIKey` returns it as the key. |
| IP address | Attribute → `Request.IP` | Layer 7: `ClientIP` sets it, and `ByIP` turns it into a key. |
| Tenant | Attribute → `Request.Tenant` | Authentication sets it from the API key. |
| Cost | Attribute → `Request.Cost` | A number on the request. Each algorithm charges it in one step. |
| API | Attribute → `Request.Route` | The API matters only as route templates that rules match. |
| Clock | Attribute → `Limiter.now` | A function field. Tests pass a fake clock. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Limiter        finds the rules for a request, charges all of them or none, returns one Decision
Rule           one limit: which requests, which key, which algorithm, dry run, fail mode
Request        the fields that rules match on and count by
Decision       allowed or denied, the tightest limit, the tokens left, the wait
Result         what one algorithm decides for one key
Event          a denial, a dry-run denial or a store error, for the Observer
Algorithm      checks and charges one key in one atomic step
Sweeper        removes idle state that equals a new entry
Observer       receives the events that operators must see
TokenBucket    bursts up to the capacity, then one token for each interval
FixedWindow    a count for each key and each calendar window
SlidingLog     a timestamp for each token in the last window; exact
SlidingWindow  an estimate from the current and the previous window counts
Table          the state of every key in 64 locked shards, with a key cap and sweeps
bucket         the tokens of one key and the time they were exact
Middleware     HTTP request to Request; Decision to headers and status code
```

## 15. Core Types

The full code, with a test for each example in this note, is in [labs/lld/rate-limiter](../../labs/lld/rate-limiter/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Outcome names an event that the Observer receives.
type Outcome int

const (
	Denied     Outcome = iota // an enforced rule denied the request
	WouldDeny                 // a dry-run rule would have denied it
	StoreError                // Take failed; the FailOpen of the rule decided
)

const shardCount = 64 // shards in each Table
```

### Value Types

```go
// Request holds the fields that rules match on and count by. Immutable.
type Request struct {
	Route  string // route template, such as "/v1/search"; never the raw path
	Method string
	APIKey string // set after authentication; empty for an anonymous caller
	Tenant string
	IP     string // from ClientIP; never read straight from X-Forwarded-For
	Cost   int64  // tokens this request uses; 0 means 1
}

// Result is what one Algorithm decides for one key. Immutable.
type Result struct {
	Allowed    bool
	Remaining  int64         // what the key can still take now
	RetryAfter time.Duration // set when denied: the wait before the same cost can pass
}

// Decision is what Limiter.Allow returns for one request. Immutable.
type Decision struct {
	Allowed    bool
	RuleID     string // the rule that denied; when allowed, the rule with the least remaining
	Limit      int64  // Limit() of that rule; 0 when no enforced rule applied
	Remaining  int64
	RetryAfter time.Duration // set when denied
}

// Event is one outcome for one rule that operators must see. Immutable.
type Event struct {
	RuleID  string
	Key     string
	Outcome Outcome
	Err     error // set for StoreError
}
```

### Interfaces

```go
// Algorithm is called by Limiter; implemented by TokenBucket, FixedWindow, SlidingLog and SlidingWindow.
// Take checks and charges in one atomic step. The caller keeps cost at or below Limit().
type Algorithm interface {
	Take(key string, cost int64, now time.Time) (Result, error)
	// Refund gives back a charge that Take made with the same now. It is best effort.
	Refund(key string, cost int64, now time.Time)
	// Limit is the largest cost that one Take can ever allow.
	Limit() int64
}

// Sweeper is called by Limiter.Sweep; implemented by every in-memory Algorithm.
// Sweep removes only state that equals a new entry, so no decision changes.
type Sweeper interface {
	Sweep(now time.Time) int
}

// Observer is called by Limiter after a decision, with no lock held; implemented by metrics or logging code.
// Observe must not block, because it runs on the request path.
type Observer interface {
	Observe(e Event)
}
```

### Entities

```go
// Rule is one limit. Rules do not change after NewLimiter or Reload.
type Rule struct {
	ID       string
	Match    func(Request) bool   // nil matches every request
	Key      func(Request) string // which caller to count; "" means the rule does not apply
	Algo     Algorithm            // a pointer that no other rule holds
	DryRun   bool                 // report WouldDeny, but allow
	FailOpen bool                 // when Take fails: true allows, false denies
}

// Limiter holds no lock: the rules are an immutable snapshot, and each
// Algorithm guards its own state.
type Limiter struct {
	rules    atomic.Pointer[[]Rule]
	now      func() time.Time
	observer Observer
}

// TokenBucket allows bursts up to capacity and adds one token each interval.
type TokenBucket struct {
	capacity int64
	every    time.Duration
	table    *Table[bucket]
}

// bucket is the state of one key.
type bucket struct {
	tokens int64
	last   time.Time // tokens is exact at last; time after last is not added yet
}

// FixedWindow, SlidingLog and SlidingWindow: a limit, a window, and a Table of their own state type.
type FixedWindow struct {
	limit  int64
	window time.Duration
	table  *Table[counter]
}

type SlidingLog struct {
	limit  int64
	window time.Duration
	table  *Table[[]int64] // Unix nanoseconds, sorted
}

type SlidingWindow struct {
	limit  int64
	window time.Duration
	table  *Table[pair]
}

// Table holds the state of every key for one Algorithm, in 64 shards.
type Table[S any] struct {
	seed     maphash.Seed // random for each process, so a client cannot aim keys at one shard
	shards   [shardCount]shard[S]
	maxKeys  int           // for each shard; after that, new keys share the overflow entry
	idle     time.Duration // an entry not seen for this long equals a new entry
	newState func(now time.Time) S
}

// Middleware runs the Limiter before the next handler.
type Middleware struct {
	Limiter *Limiter
	Build   func(*http.Request) Request // reads route, API key, tenant, client IP and cost
}
```

## 16. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Algorithm {
        <<interface>>
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
    }
    class Sweeper {
        <<interface>>
        +Sweep(now time.Time) int
    }
    class Observer {
        <<interface>>
        +Observe(e Event) void
    }
    %% ── Concrete classes ──
    class Limiter {
        -rules atomic.Pointer
        -now func
        -observer Observer
        +Allow(req Request) (Decision, error)
        +Reload(rules []Rule) error
        +Sweep() int
        +RunSweeper(ctx context.Context, every time.Duration) void
    }
    class Rule {
        +ID string
        +Match func
        +Key func
        +Algo Algorithm
        +DryRun bool
        +FailOpen bool
    }
    class TokenBucket {
        -capacity int64
        -every time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class FixedWindow {
        -limit int64
        -window time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class SlidingLog {
        -limit int64
        -window time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class SlidingWindow {
        -limit int64
        -window time.Duration
        -table Table
        +Take(key string, cost int64, now time.Time) (Result, error)
        +Refund(key string, cost int64, now time.Time) void
        +Limit() int64
        +Sweep(now time.Time) int
    }
    class Table~S~ {
        -seed maphash.Seed
        -shards array of 64 shards
        -maxKeys int
        -idle time.Duration
        -newState func
        -do(key string, now time.Time, fn func) Result
        +Sweep(now time.Time) int
        +Len() int
    }
    class Middleware {
        +Limiter *Limiter
        +Build func
        +Wrap(next http.Handler) http.Handler
    }
    %% ── Value types ──
    class bucket {
        +tokens int64
        +last time.Time
    }
    class Request {
        +Route string
        +Method string
        +APIKey string
        +Tenant string
        +IP string
        +Cost int64
    }
    class Result {
        +Allowed bool
        +Remaining int64
        +RetryAfter time.Duration
    }
    class Decision {
        +Allowed bool
        +RuleID string
        +Limit int64
        +Remaining int64
        +RetryAfter time.Duration
    }
    class Event {
        +RuleID string
        +Key string
        +Outcome Outcome
        +Err error
    }
    %% ── Realizations ──
    TokenBucket ..|> Algorithm
    FixedWindow ..|> Algorithm
    SlidingLog ..|> Algorithm
    SlidingWindow ..|> Algorithm
    TokenBucket ..|> Sweeper
    FixedWindow ..|> Sweeper
    SlidingLog ..|> Sweeper
    SlidingWindow ..|> Sweeper
    %% ── Aggregations and compositions ──
    Limiter "1" *-- "*" Rule : snapshot
    Limiter o-- "1" Observer
    Rule o-- "1" Algorithm
    Middleware o-- "1" Limiter
    TokenBucket "1" *-- "1" Table : Table of bucket
    FixedWindow "1" *-- "1" Table : Table of counter
    SlidingLog "1" *-- "1" Table : Table of timestamps
    SlidingWindow "1" *-- "1" Table : Table of pair
    Table "1" *-- "*" bucket : one for each key
    %% ── Dependencies ──
    Limiter ..> Request : reads
    Limiter ..> Decision : returns
    Algorithm ..> Result : returns
    Observer ..> Event : receives
```

## 17. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Algorithm`: `TokenBucket`, `FixedWindow`, `SlidingLog`, `SlidingWindow` | Each limit shape has different state and a different wait formula. `Limiter.Allow` calls `Take` and does not know which one runs (Layer 8). |
| Adapter | `Middleware` | HTTP headers, status codes and proxy rules stay out of `Limiter` (Layer 7). |

### SOLID in This Design

**Single Responsibility:** `Limiter` changes when the rules for several limits change (order, refund, fail mode). Each `Algorithm` changes with its own arithmetic. `Table` changes with the memory policy. `Middleware` changes with HTTP conventions.

**Open/Closed:** a Redis token bucket or a GCRA limiter is a new type behind `Algorithm`. A limit for each country is a new `Rule.Key` function. `Limiter`, `Table` and `Middleware` do not change.

**Liskov Substitution:** every `Algorithm` must check and charge in one atomic step. A denial must carry a `RetryAfter` that is enough. A `Refund` with the same `now` must undo its `Take`. `TestRetryAfterIsEnough` and `TestRefundLeavesNoTrace` run against all four types.

**Interface Segregation:** `Sweeper` is separate from `Algorithm`, because a Redis algorithm keeps no local state; Redis TTLs remove it. A concurrency limit needs `Release` with a lease ID after the handler, which belongs on its own interface.

**Dependency Inversion:** `Limiter` holds `Algorithm` and `Observer` interfaces and a `now` function, all passed to `NewLimiter`. `Allow` creates no dependency.

## 18. External Inputs

| HTTP input | Field | Rule |
|---|---|---|
| Route template from the router, such as `/v1/users/{id}` | `Request.Route` | Never the raw path: `/v1/users/42` and `/v1/users/43` are one route. |
| API key, after authentication | `Request.APIKey` | Empty for an anonymous caller, so key rules skip it. |
| Tenant of the API key | `Request.Tenant` | Set by authentication, never by a header the client writes. |
| `RemoteAddr` and `X-Forwarded-For` | `Request.IP` | `ClientIP` reads the header only from trusted proxies, from the right (Layer 7). |
| Cost table for each route | `Request.Cost` | A search costs 5; other routes cost 1. |

| Result of `Allow` | Response |
|---|---|
| Allowed | The next handler runs. `X-RateLimit-Limit` and `X-RateLimit-Remaining` show the tightest rule. |
| Denied | 429 with `Retry-After` in whole seconds, rounded up, so a client that retries early gets another 429. |
| `ErrCostTooHigh` | 400. No wait lets a cost of 11 pass a bucket of 10. |
| `ErrUnavailable` | 503. A fail-closed rule lost its store. |

## 19. Concurrency Model

```text
 HTTP goroutines (any number)                     sweeper goroutine (one)
 ┌────────────────────────────────────────────┐   ┌────────────────────────────────┐
 │ Allow                                      │   │ each minute: Limiter.Sweep     │
 │   rules.Load()             atomic, no lock │   │   for each Table of a rule:    │
 │   for each rule: Algo.Take                 │   │     lock shard 0, scan, unlock │
 │     Table.do: lock the shard of the key    │   │     lock shard 1, scan, unlock │
 │       refill, check, charge                │   │     ...                        │
 │     unlock                                 │   └────────────────────────────────┘
 │   on a denial: Algo.Refund, same lock      │     the sweeper and Allow use the same
 │   Observer.Observe         no lock         │     64 locks, one shard at a time
 └────────────────────────────────────────────┘
 admin goroutine: Reload → rules.Store(new snapshot), no lock
```

No goroutine holds two shard locks at the same time, so there is no lock order to break. The sweeper holds one shard for one scan; requests for the other 63 shards continue. `BenchmarkTake` gives 24 ns for one goroutine, 139 ns for 8 goroutines on one key, and 8.4 ns for 8 goroutines on their own keys.

**Ownership invariant:** the state of a key is read and written only by the goroutine that holds the mutex of its shard; `Limiter` owns no mutable state.

**Concurrency patterns:**

- Copy-on-write, in `Limiter`, `Limiter.Reload`: `Reload` stores a new slice with one atomic write. Requests read it with no lock, and no request sees half of a rule change.
- Lock striping, in `Table`: 64 shards let different keys run at the same time.

## 20. Key Design Decisions and Rejected Alternatives

### Token bucket as the default algorithm

**Chosen:** `TokenBucket` for keys and tenants; a window algorithm only where its shape fits the rule.

**Rejected: fixed window everywhere.** A client gets up to twice the limit across a window boundary. Layer 1.

**Rejected: sliding log everywhere.** Memory grows with the limit: 800 MB for a million keys at 100 a minute. Layer 8.

### Lazy refill in whole intervals

**Chosen:** compute the tokens earned since `last` when a request arrives, and move `last` by whole intervals.

**Rejected: a ticker that refills every bucket.** Its cost grows with the number of keys. Layer 2.

**Rejected: `float64` tokens.** Rounding errors add up over millions of refills, and an exact `RetryAfter` needs an integer.

### Refund on a denial

**Chosen:** charge rules in order; on a denial, refund the charged rules in reverse order.

**Rejected: keep the charges.** A denied request still uses tokens on the earlier rules. Layer 4.

**Rejected: lock every key of the request, then check and charge.** Keys of one request sit in different tables and maybe in Redis, so it needs a global lock order across stores.

### State for each key in 64 shards

**Chosen:** `Table` with a mutex and a map for each shard, picked by a seeded hash.

**Rejected: one mutex for all keys.** Every request waits on every other. Layer 3.

**Rejected: `sync.Map` with an atomic state.** A bucket has two fields, so a change needs a compare-and-swap loop on a pointer, with an allocation on each `Take`.

### Overflow at the cap, not eviction

**Chosen:** at the cap, new keys in a full shard share its overflow entry.

**Rejected: evict the least recently used key.** An attacker evicts its own empty bucket. Layer 5.

### Reject with Retry-After

**Chosen:** 429 at once, with a `Retry-After` that is enough.

**Rejected: queue the request until a token arrives.** At 5/s, request 1,000 of a burst waits 200 s, each in-queue request holds a goroutine and a connection, and clients time out at 30 s.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| NTP moves the wall clock back by an hour | `time.Now` carries a monotonic reading, and `Sub` and `After` use it. A refill does not see the step. |
| The wall clock moves back across a window start | `FixedWindow` keeps the newer window, because it resets only when a start is after the stored one. |
| A request costs 11 on a bucket of 10 | The check pass returns `ErrCostTooHigh` before any charge. The client gets 400, not a wait that never ends. |
| Cost 0, or a negative cost | 0 counts as 1. A negative cost returns `ErrInvalidCost`. |
| An anonymous request | `ByAPIKey` returns "", so key rules skip it. Add an IP rule for anonymous routes. |
| A refund arrives after the window rolled | `FixedWindow.Refund` changes nothing. The charge left with the old window. |
| A client retries at once after a 429 | Each retry gets 429. A denial charges nothing, so the retries do not push the wait further out. |
| Rules change while requests run | `Reload` stores a new snapshot. A request that started finishes on the old rules. |
| A tenant moves to a larger plan | `Reload` with a new `Algo` for `per-tenant` and the old `Algo` for the other rules. |
| Two rules share one `Algo` | `Reload` returns `ErrInvalidRule`. Both rules would count into the same key state. |
| The process restarts | All state is gone, and every key starts full. A limit that must survive a restart needs a store-backed `Algorithm`. |

## 22. Extension Points

| Extension | What changes |
|---|---|
| Limits shared by many instances | A `RedisTokenBucket` that implements `Algorithm` with one Lua script for each `Take`. `Limiter` does not change. |
| A limit on requests in progress | A new `ConcurrencyLimiter` interface with `Acquire` and `Release(lease)`. |
| One timestamp for each key | A `GCRA` type that implements `Algorithm`. Its state is one `int64`, so a compare-and-swap can replace the shard lock. |
| A cost known only after the handler | Charge an estimate with `Take`; after the handler, call `Refund` or `Take` for the difference. |
| A calendar day in the time zone of the tenant | `FixedWindow` gets a start function in place of `Truncate`. |
| A limit for each plan | One `Rule` for each plan, with `Match` on the plan of the tenant. |
| Block lists | A `Rule` whose `Algorithm` denies keys on a list. Put it first, so it stops the charge pass early. |

## 23. Staff-Level Summary

```text
HTTP      Middleware ──► Limiter.Allow                 Adapter: ClientIP from the right, 429 + Retry-After
                            │
RULES                       ├─► rules.Load()           copy-on-write snapshot; Reload swaps it
                            ├─► check pass             Match, Key, cost ≤ Limit; nothing changes
                            └─► charge pass            Refund in reverse on a denial
                                    │
ALGORITHM                   Algorithm.Take             Strategy: TokenBucket, FixedWindow,
                                    │                            SlidingLog, SlidingWindow
STATE                       Table.do                   Lock striping: 64 shards, seeded hash
                                    │                  refill, check, charge under one lock
                            Sweep, key cap             lossless sweep; overflow entry at the cap

EVENTS    Limiter ──► Observer                         Denied, WouldDeny, StoreError; no lock held
```

### Invariants

1. **All or nothing.** A request is charged on every rule that applies, or on none. Safety.
2. **One step for each key.** Refill, check and charge for one key run under one shard lock, or in one Lua script. Safety.
3. **Bounded tokens.** A key never holds more than its capacity, and in any time T it gets at most capacity + T / interval. Safety.
4. **Enough wait.** After `RetryAfter`, the same cost passes if no other request takes the tokens first. Liveness, while no other request for the key arrives.
5. **Lossless sweep.** Removal of idle state never changes a decision. Safety.
6. **Bounded memory.** A table never holds more keys than its cap. Safety.
7. **One rule set for each request.** A request uses one rule snapshot from start to end. Safety.

### Sources

- [Cloudflare: How we built rate limiting capable of scaling to millions of domains](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/): the sliding window estimate and its measured error.
- [Stripe: Scaling your API with rate limiters](https://stripe.com/blog/rate-limiters): token buckets for each user, concurrency limits, and when to fail open.
- [`golang.org/x/time/rate`](https://pkg.go.dev/golang.org/x/time/rate): a Go token bucket for one key, and `Reservation.Cancel` as a refund.
- [RFC 6585, section 4](https://www.rfc-editor.org/rfc/rfc6585#section-4): status 429.
- [MDN: X-Forwarded-For, Selecting an IP address](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Forwarded-For#selecting_an_ip_address): a trusted proxy list, read from the right.

## 24. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Ten API instances must share one limit for each key.
2. A limit on requests in progress, not on requests per second.
3. The cost of a request is known only after the handler runs.
4. The daily quota resets at midnight in the time zone of each tenant.

<details><summary>Answers</summary>1. The first decision is where the atomic step runs: a RedisTokenBucket implements Algorithm with one Lua script per Take; Limiter does not change, and One step for each key still holds in the script. 2. A ConcurrencyLimiter with Acquire and Release(lease), outside Algorithm, because Release runs after the handler; All or nothing still holds for the rate rules. 3. Charge an estimate with Take, then Refund or Take the difference after the handler; Bounded tokens still holds. 4. FixedWindow gets a start function per tenant in place of Truncate; Enough wait still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the send limits of an email API. Each account may send 100 emails in a burst and then 10 per second; each account also has a monthly quota that resets on the first of the month; and each recipient domain may get at most 1,000 emails per minute from all accounts together. A batch request can send 50 emails at once. Many threads serve requests at the same time. The quota counter lives in a database that is sometimes slow.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. The account limit is a token bucket with a capacity of 100 and one token each 100 ms, refilled lazily in whole intervals. 2. A batch of 50 costs 50, charged in one atomic step per key. 3. The account rule, the quota and the domain rule must all allow a send, with a refund of the earlier charges when a later rule denies. 4. The monthly quota is a calendar window that resets on the first. 5. The database-backed quota has a fail mode that someone chose, and its errors reach a metric. 6. The domain keys are capped, so a sender with many domains cannot grow memory. Where a rule of this note does not apply as it is: an email that is denied can wait in a queue, because the sender does not hold a connection for it, so the rule "reject, never queue" does not hold. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the limiter again: the types, `TokenBucket.take` and `refill`, `Table.do`, `Limiter.Allow` with the refund, and `ClientIP`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. What does "100 per minute" leave out?</summary>The burst: a limit needs a capacity and an interval. Counterexample: a fixed window lets 10 requests pass in one second under "5 per minute".</details>

<details><summary>P2. How do tokens come back with no timer?</summary>A request adds the whole intervals since last and moves last by them. Counterexample: last = now on each request starves a client that sends every 150 ms at a 200 ms interval.</details>

<details><summary>P3. 200 requests for one key with 10 tokens. How many pass?</summary>Exactly 10: refill, check and charge run under one shard lock. Counterexample: read then write lets two requests spend one token.</details>

<details><summary>P4. The tenant rule denies after the key rule charged. What does the key lose?</summary>Nothing: Allow refunds the charged rules in reverse. Counterexample: kept charges leave k3 at 0 tokens with no response.</details>

<details><summary>P5. A client sends from a million IPs. What bounds memory?</summary>A key cap per shard with a shared overflow entry, and a sweep of state that equals a new entry. Counterexample: LRU eviction lets an attacker evict its own empty bucket.</details>

<details><summary>P6. The store of a rule times out. Does the request pass?</summary>The FailOpen of that rule decides, and a StoreError event goes out either way. Counterexample: fail open for all turns off login protection.</details>

<details><summary>P7. Which address in X-Forwarded-For counts?</summary>The first address from the right that is not a trusted proxy. Counterexample: the leftmost address is whatever the client wrote.</details>

<details><summary>P8. Which algorithm for a login limit and for a daily quota?</summary>A sliding log for 5 logins in any minute; a fixed window for a quota that resets at 00:00 UTC. Counterexample: a sliding log everywhere needs 800 MB for a million keys at 100 a minute.</details>

<details><summary>Invariant: All or nothing</summary>Charged on every rule or none. Counterexample: a denial that keeps earlier charges.</details>

<details><summary>Invariant: One step for each key</summary>Refill, check and charge under one lock. Counterexample: two steps let two requests spend one token.</details>

<details><summary>Invariant: Bounded tokens</summary>At most capacity + T / interval in any T. Counterexample: a refund without min(capacity, ...) raises the bucket above capacity.</details>

<details><summary>Invariant: Enough wait</summary>After RetryAfter, the same cost passes. Counterexample: Retry-After rounded down to 0 brings the client back before the token exists.</details>

<details><summary>Invariant: Lossless sweep</summary>A sweep never changes a decision. Counterexample: a sweep that removes a half-empty bucket gives its key a full one.</details>

<details><summary>Invariant: Bounded memory</summary>Never more keys than the cap. Counterexample: a plain map grows with each address a client chooses.</details>

<details><summary>Invariant: One rule set for each request</summary>One snapshot from start to end. Counterexample: a rule list changed in place mid-request charges a rule that the old list did not have.</details>

## 25. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. State a limit as a burst and a rate, not as one count | Clients send in bursts, and the server can absorb a known burst. | None yet |
| P2. Refill lazily from a timestamp, and move the timestamp by whole units only | The state is read only on a request, and the unit is an integer of nanoseconds. | [Movie ticket booking](movie-ticket-booking-lld.md): a hold deadline as data. |
| P3. Do the read, the check and the write of one key in one atomic step, and stripe the locks by key | The state of one key changes in one place, and different keys never need each other. | [Splitwise](splitwise-expense-sharing-lld.md), [Parking lot](parking-lot-lld-new.md) |
| P4. Charge the rules in order, and refund them in reverse on the first denial | A refund can only cause an extra denial, never an extra pass. | None yet |
| P5. Remove only state that equals a new entry, and cap new keys into a shared overflow | A new entry has a known default state, and the cap is per shard. | None yet |
| P6. Choose the failure mode for each rule, and make every fallback visible | Rules protect things of different value, and someone watches the events. | [Logging framework](logging-framework-lld.md): a fallback to stderr. |
| P7. Trust only what your own proxies added: read a forwarded chain from the right | Each proxy appends the address of its peer, and you know which proxies are yours. | None yet |
| P8. Pick the limit shape for each rule | The rules differ in size, in reset semantics and in how exact they must be. | None yet |

## 26. Evidence

The lab is [labs/lld/rate-limiter](../../labs/lld/rate-limiter/). `go test -race ./...` passes all 36 tests.

| Claim | Test | Status |
|---|---|---|
| A burst of capacity, then one token each interval (Layer 1). | `TestTokenBucketBurstThenRate` | Passes |
| Over 10 s, a key gets exactly capacity + T / interval (Layer 1). | `TestTokenBucketLongRunRate` | Passes |
| A fixed window lets 10 pass in one second under 5 per minute (Layer 1). | `TestFixedWindowBoundaryBurst` | Passes |
| The refill keeps the partial interval, and the wait is 270 ms (Layer 2). | `TestTokenBucketKeepsThePartialInterval` | Passes |
| Idle time caps at capacity, a late clock adds nothing, and `RetryAfter` is exact (Layer 2). | `TestTokenBucketIdleCapsAtCapacity`, `TestTokenBucketLateClockAddsNothing`, `TestTokenBucketRetryAfterIsExact` | Passes |
| 100 goroutines on one key spend no token twice; 200 through `Allow` give exactly 10 (Layer 3). | `TestTokenBucketNoDoubleSpend`, `TestConcurrentAllow` | Passes |
| A denied request leaves no charge, and the tightest rule is reported (Layer 4). | `TestDeniedRequestLeavesNoCharge`, `TestAllowReportsTheTightestRule` | Passes |
| A refund caps at capacity and leaves no trace (Layer 4). | `TestTokenBucketRefundCapsAtCapacity`, `TestRefundLeavesNoTrace` | Passes |
| A sweep changes no decision and removes idle keys (Layer 5). | `TestSweepChangesNoDecision`, `TestSweepRemovesIdleKeys` | Passes |
| A full shard shares its overflow, and a million keys stay at the cap (Layer 5). | `TestFullShardSharesOverflow`, `TestKeyCap` | Passes |
| Store failure follows the fail mode of each rule (Layer 6). | `TestStoreFailure` | Passes |
| A dry-run rule reports but allows (Layer 6). | `TestDryRunReportsButAllows` | Passes |
| `ClientIP` reads from the right, and IPv6 groups by /64 (Layer 7). | `TestClientIP`, `TestByIPGroupsIPv6By64` | Passes |
| The sliding log and the sliding window estimate (Layer 8). | `TestSlidingLogBoundary`, `TestSlidingLogRetryAfterWithCost`, `TestSlidingLogLateClockKeepsOrder`, `TestSlidingWindowEstimate`, `TestSlidingWindowSmoothsTheBoundary` | Passes |
| After a denial, the same cost passes once `RetryAfter` passed, for all four algorithms (Layer 8). | `TestRetryAfterIsEnough` | Passes |
| The middleware, the login rule, cost and reload rules. | `TestMiddleware`, `TestLoginRuleCountsByIP`, `TestNoRuleApplies`, `TestCostAboveLimitChangesNothing`, `TestReloadValidates`, `TestReloadKeepsStateOfReusedAlgo`, `TestReloadDuringTraffic`, `TestFixedWindowRefundOnlyInItsWindow`, `TestTokenBucketConfig` | Passes |
| `Take` costs 24 ns alone, 139 ns at 8 goroutines on one key, 8.4 ns on separate keys. | `BenchmarkTake` is a benchmark, not a test. | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

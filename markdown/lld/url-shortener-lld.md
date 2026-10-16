# URL Shortener LLD

## 1. Interview Positioning

- Uniqueness: two requests ask for the alias `launch` at once. Where is the one place that decides?
- Codes: how do you make a 7-character code that no other link has?
- Instances: ten servers create links at once. How do they avoid one hot row?
- Guess: can a reader change one character of a code and open someone else's link?
- Collisions: a generated code is taken, and an alias is taken. Do both get the same answer?
- Lifecycle: can a deleted or expired code come back?
- Redirect: what does a redirect write, and why 302 and not 301?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design the core of a URL shortener. A user submits a long URL and gets a short URL, or chooses a custom alias. A visit to the short URL redirects to the long URL and counts a click. Links can expire, and owners can delete them.

The design is the core library of a shortener service. It runs in one process, and several instances can share one store. The HTTP layer is a thin adapter. The storage engine, shards, the cache tier and capacity are HLD topics; here the store is a port with three methods.

![The components of the URL shortener](assets/url-shortener-lld/00-components.svg)

Create and Resolve both go through the `Shortener`, which keeps no state. Layers 1 to 7 derive each box. The running example: Alice shortens a blog post, Bob takes the alias `go-tips`, and Carol asks for the same alias.

![Create and Resolve for the running example](assets/url-shortener-lld/01-create-and-resolve.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Create` | Validate the long URL, pick a code (generated or alias), insert the link. | Yes |
| `Resolve` | Return the long URL of an active link. Count one click in memory. | No |
| `Delete` | The owner marks the link Deleted. The code stays taken. | Yes |
| `Disable` / `Restore` | An admin blocks a link after an abuse report, or unblocks it. | Yes |
| `ClickCounter.Flush` | Write the click counts from memory to the click store. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Long URL | The address that a short URL redirects to. |
| Code | The path part of a short URL, such as `ZiKOg2Q` in `https://s.example/ZiKOg2Q`. |
| Alias | A code that the user chooses, such as `go-tips`. |
| Generated code | A code that a `Generator` makes. It is always 7 base62 characters. |
| Link | The saved record: code, long URL, owner, creation time, expiry and status. |
| Base62 | The 62 characters `0-9`, `a-z` and `A-Z`. A URL path can hold them without escapes. |
| Code space | All generated codes: 62^7, about 3.52 trillion. |
| Id | A number from the shared sequence. A `CounterGenerator` turns one id into one code. |
| Block | A range of ids that one instance reserves with one store call, for example 1000 ids. |
| Tombstone | A deleted link that keeps its row, so its code stays taken. |
| Expired | The status a reader sees at or after the expiry time. The store never holds it. |
| Click | One redirect that returned HTTP 302. |
| Flush | Write the click counts in memory to the click store. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can users choose their own code? | Aliases share the code space with generated codes. `LinkStore.Insert` decides for both. Layers 1 and 5. |
| Does the same long URL always get the same code? | No. Each create makes a new link with its own owner, expiry and clicks. Layer 2. |
| Do several instances create codes at the same time? | Yes. Each instance reserves blocks of ids. Layer 3. |
| Must codes be hard to guess? | `scramble` hides the order from a reader; `RandomGenerator` makes codes that cannot be guessed. Layer 4. |
| Can a deleted or expired code come back? | No. The row stays as a tombstone. Layer 6. |
| Do links expire? | `Link.ExpiresAt`, checked on every resolve. There is no timer for each link. Layer 6. |
| Must click counts be exact? | No. Counts wait in memory until the next flush; a crash loses at most one interval. Layer 7. |
| 301 or 302? | 302. A browser caches a 301, so later clicks are not counted and a delete never reaches it. Layer 7. |
| Which long URLs are allowed? | `http` and `https` only, up to 2048 bytes, no user info, and no links to the short domain itself. |

**Assumptions:** one region; the store gives an atomic insert-if-absent and an atomic read-modify-write for one code; codes are case-sensitive; authentication runs before the `Shortener` and supplies the user ID.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Shorten a URL | Alice shortens `https://blog.example/posts/go-generics?utm_source=newsletter`. | She gets `https://s.example/ZiKOg2Q`. |
| Custom alias | Bob asks for `go-tips` for a printed flyer. | He gets `https://s.example/go-tips`. |
| Alias taken | Carol asks for `go-tips`. | HTTP 409. Bob's link does not change. |
| Concurrent alias | 100 requests ask for `launch` at the same moment. | Exactly one gets it. The other 99 get 409. |
| Many instances | Two instances create 8000 links at the same time. | 8000 different codes. Each instance calls the sequence once per block. |
| Codes not guessable | A reader knows the code `0004c92`. | The next link has no code that the reader can guess. |
| Redirect | A reader opens `s.example/ZiKOg2Q`. | HTTP 302 to Alice's long URL. The click count rises after the next flush. |
| Expiry | Carol's generated link has a 7-day TTL. A reader opens it on day 8. | HTTP 410 Gone. Nothing was deleted. |
| Delete | Bob deletes `go-tips`. Later, Carol asks for `go-tips` again. | Readers get 410. Carol still gets 409. |
| Reject a bad URL | Someone submits `javascript:alert(1)`. | HTTP 400. The store does not change. |
| Store failure for clicks | The click store is down for a minute. | Redirects do not change. The counts stay in memory and reach the store after it recovers. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: One Code, One Link

**Requirement:** 100 requests ask for the alias `launch` at the same moment. Exactly one gets it, and the other 99 get 409.

**First attempt: check that the code is free, then insert.**

```text
t1   Bob     Get("launch")   not found
t2   Carol   Get("launch")   not found
t3   Bob     Put("launch" -> meetup.example/go)    201
t4   Carol   Put("launch" -> shop.example/launch)  201
```

**Fails because:** Carol's write replaces Bob's row, and Bob's printed flyer opens Carol's page, though both saw success. That breaks Concurrent alias. A lock in `Shortener` fixes one process, but a second instance has its own lock.

**Invariant (safety):** a code gets its link from exactly one successful `LinkStore.Insert`, and only `Insert` decides whether a code is free. This assumes the store gives an atomic insert-if-absent.

**Smallest change:** `LinkStore.Insert`, which checks and writes in one atomic step, and the sentinel `ErrCodeTaken`:

![Two creates race for alias launch](assets/url-shortener-lld/03-insert-race.svg)

```go
func (s *MemoryStore) Insert(l Link) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, taken := s.links[l.Code]; taken { // a tombstone also counts (Layer 6)
		return ErrCodeTaken
	}
	s.links[l.Code] = l
	return nil
}
```

In SQL the same step is a primary key on `code`: `INSERT ... ON CONFLICT (code) DO NOTHING`, where 0 rows affected means `ErrCodeTaken`. A generator only proposes a code; `Insert` decides, for generated codes and aliases alike.

> [!IMPORTANT]
> **P1. Decide uniqueness in the one atomic step that writes.** Holds when every writer goes through the same store, and the store has an atomic insert-if-absent.

## 7. Layer 2: Generated Codes

**Requirement:** Alice shortens a URL and gets a 7-character code. Dave shortens the same URL and gets his own link, with its own expiry and clicks.

**First attempt: hash the long URL and keep 7 base62 characters.**

```text
Alice   https://shop.example/launch   md5 -> base62 -> 738RqOS
Dave    https://shop.example/launch   same URL, same code: 738RqOS
Dave    sets a 1-day TTL; Alice's link dies too
```

**Fails because:** one URL from two users gets one code, so owner, expiry and clicks cannot be separate. That breaks Shorten a URL for Dave. Different URLs also collide: in 62^7 codes, two URLs share a code with about 50% chance after 2.2 million links, so the design needs `Insert` and a retry anyway.

**Invariant (safety):** two different ids give two different codes, and every generated code has 7 base62 characters.

**Smallest change:** a counter gives each create its own id, and `encode` writes the id in base 62:

![Id 1,000,000 as a base62 code](assets/url-shortener-lld/02-base62-encoding.svg)

```go
// encode writes n in base62, left-padded with '0' to CodeLen characters. n < Space.
func encode(n uint64) Code {
	var b [CodeLen]byte
	for i := CodeLen - 1; i >= 0; i-- {
		b[i] = alphabet[n%62]
		n /= 62
	}
	return Code(b[:])
}
```

At 100 million new links a year, 7 characters (3.52 trillion codes) last 35,000 years. Base64 adds `+` and `/`, which a URL path or a form decoder reads as other characters.

### Your turn

How long do 6-character codes last at 100 million new links a year?

<details><summary>Answer</summary>About 568 years. 62^6 is about 56.8 billion codes, and 56.8 billion / 100 million is 568.</details>

> [!IMPORTANT]
> **P2. Derive a unique key from a counter, not from the content.** Holds when two equal contents must still be two records.

## 8. Layer 3: Many Instances

**Requirement:** two instances create 8000 links at the same time. All 8000 codes differ, and each instance calls the sequence once per block.

**First attempt: one sequence call for each create.**

```text
load        5,000 creates/s across 10 instances
each        UPDATE sequences SET next = next + 1 ... RETURNING next
row lock    1 ms per commit: about 1,000 increments/s
result      5,000 creates/s queue on one row
```

**Fails because:** every create in every instance writes one row in series, so create latency grows with the queue. That breaks Many instances.

**Invariant (safety):** each id comes from exactly one reserved block, so no two instances make the same generated code. A crash loses the rest of a block, which leaves a harmless gap.

**Smallest change:** the port `BlockSource`, whose `Reserve` hands out a range of 1000 ids in one atomic call, and a `CounterGenerator` that hands them out from memory. This is the Hi/Lo algorithm of ORMs such as Hibernate:

![Two instances reserve blocks of 1000 ids](assets/url-shortener-lld/04-counter-blocks.svg)

```go
func (g *CounterGenerator) Next() (Code, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.next == g.end { // the block is used up: exactly one caller reserves
		first, err := g.blocks.Reserve(g.blockSize)
		if err != nil {
			return "", err
		}
		g.next, g.end = first, first+g.blockSize
	}
	id := g.next
	if id >= Space { // the counter must never wrap: a wrapped id repeats a code
		return "", ErrExhausted
	}
	g.next++
	return encode(scramble(id)), nil // Layer 4
}
```

The lock in `Next` stays held during `Reserve`. That is I/O under a lock, and it is deliberate: with the lock released, every waiter would see an empty block and call `Reserve`, and all but one block would go to waste. With blocks of 1000, 5,000 creates/s make 5 sequence calls/s.

> [!IMPORTANT]
> **P3. Reserve ids in blocks with one atomic call, and hand them out from memory.** Holds when a gap in the ids is harmless, and a repeated id is not.

## 9. Layer 4: Codes That Are Hard to Guess

**Requirement:** a reader knows the code `0004c92`. The next link has no code that the reader can guess.

**First attempt: plain base62 of the counter.**

```text
id 1,000,000   0004c92
id 1,000,001   0004c93
id 1,000,002   0004c94
```

**Fails because:** a reader changes the last character and opens other people's links, and the newest code tells a competitor how many links exist. That breaks Codes not guessable.

**Invariant (safety):** `scramble` is one-to-one on the code space, so codes stay unique.

**Smallest change:** `scramble` multiplies the id by a constant before `encode`, `code = encode(id × mul mod 62^7)`:

```go
func permute(id, m, mod uint64) uint64 {
	hi, lo := bits.Mul64(id, m) // id × m can pass 2^64, so the product is 128 bits
	return bits.Rem64(hi, lo, mod)
}

func scramble(id uint64) uint64 { return permute(id, mul, Space) } // mul = 2,176,477,521,915
```

The map is one-to-one. If two ids `a` and `b` give the same value, then 62^7 divides `(a − b) × mul`. 62^7 is 2^7 × 31^7, and `mul` is odd and not a multiple of 31, so 62^7 divides `a − b`, and both ids are below 62^7, so `a = b`.

> [!WARNING]
> Scramble hides the order from a person who reads codes. It is not a secret: an attacker who creates two links in a row gets neighbour ids, and `(c2 − c1) mod 62^7` is `mul`. Use `RandomGenerator`, which draws a uniform code from `crypto/rand`, when a link must stay private.

> [!IMPORTANT]
> **P4. Hide an order with a one-to-one map, and use randomness only when the key must be secret.** Holds when the map is a bijection on the key space.

## 10. Layer 5: A Taken Code

**Requirement:** Carol asks for the alias `go-tips`, which Bob holds, and gets 409. A generated code that equals an earlier alias is skipped, and the user never sees it.

**First attempt: one answer for every `ErrCodeTaken`.**

```text
409 for all     Alice's generated code BCtC8qL equals Dave's alias
                Alice gets 409 for a code she never chose
retry for all   Carol asks for go-tips; she silently gets dWcq0OG
```

**Fails because:** the first rule rejects a user for a code that the system chose, and the second gives a user a code that she did not choose. Both break Alias taken.

**Invariant (safety):** an alias that is taken returns `ErrAliasTaken` and never another code; a generated code that is taken gets the next code, up to `MaxRetries`.

**Smallest change:** `Create` splits the two paths after validation:

```go
	if req.Alias != "" {
		if err := checkAlias(req.Alias); err != nil { // 4 to 32 of [0-9a-zA-Z_-], not a route
			return Link{}, err
		}
		l.Code = req.Alias
		err := s.links.Insert(l)
		if errors.Is(err, ErrCodeTaken) {
			return Link{}, ErrAliasTaken // the user chose this code: never pick another
		}
		return l, err
	}
	for range s.cfg.MaxRetries {
		code, err := s.gen.Next()
		if err != nil {
			return Link{}, err
		}
		l.Code = code
		err = s.links.Insert(l)
		if !errors.Is(err, ErrCodeTaken) {
			return l, err // nil on success
		}
		// an alias or an earlier random code holds it: try the next code
	}
	return Link{}, ErrExhausted
```

Before this, `Create` calls `normalizeURL`, which accepts only `http` and `https`, rejects user info such as `https://bank.example@evil.example` and links to the short domain, and caps the length at 2048. With `RandomGenerator` and one billion links saved, one try collides with probability about 0.03%, so `ErrExhausted` means that the code space is close to full.

### Your turn

Dave took the alias `BCtC8qL` earlier. Carol's create gets id 1,000,001, which encodes to `BCtC8qL`. What happens?

<details><summary>Answer</summary>Insert returns ErrCodeTaken. The code was generated, so Create takes the next id, 1,000,002, which encodes to dWcq0OG, and Insert succeeds. Dave's alias does not change.</details>

> [!IMPORTANT]
> **P5. Retry a collision only for a value that the system chose.** Holds when the user must get exactly the value that they asked for, or an error.

## 11. Layer 6: Delete and Expiry

**Requirement:** Bob deletes `go-tips`, and readers get 410. Later Carol asks for `go-tips` and still gets 409. A link past its TTL returns 410, and nothing writes to it.

**First attempt: free the code on delete or expiry.**

```text
day 1    Bob prints flyers with s.example/go-tips
day 30   Bob deletes go-tips; the row is removed
day 31   Carol takes go-tips for her shop
day 40   a flyer reader opens Carol's shop
```

**Fails because:** old emails, QR codes and flyers open content that a different person chose, which breaks Delete. A status change with `Get`, change, then `Put` fails too: an admin reads Active, the owner deletes, and the admin writes Disabled over Deleted, so a later `Restore` brings a deleted link back.

**Invariant (safety):** a code is never reused, Deleted is final, and an expired, disabled or deleted link never gets a 302.

**Smallest change:** `Delete` keeps the row as a tombstone that `Insert` treats as taken. `Link.StatusAt` computes Expired on read, so expiry needs no timer and no write. Every status change runs inside `LinkStore.Update`, against the current row; section 18 has the full state table:

```go
func (l Link) StatusAt(now time.Time) Status {
	if l.Status == Active && !l.ExpiresAt.IsZero() && !now.Before(l.ExpiresAt) {
		return Expired
	}
	return l.Status
}

func (s *Shortener) Disable(c Code) error {
	return s.links.Update(c, func(l *Link) error {
		if l.Status == Deleted {
			return ErrGone // Deleted is final
		}
		l.Status = Disabled
		return nil
	})
}
```

`Delete` and `Restore` have the same shape. `Delete` needs a non-empty caller equal to `Owner`, and `Restore` returns `ErrGone` for a Deleted link.

> [!IMPORTANT]
> **P6. Never reuse an identifier that has left the system.** Holds when copies of the identifier live outside the system, where you cannot update them.

## 12. Layer 7: Redirect and Clicks

**Requirement:** a reader opens `s.example/ZiKOg2Q` and gets a 302. The click count rises after the next flush. While the click store is down, redirects do not change.

**First attempt: one store write for each click.**

```text
load        100,000 redirects/s
each        Get(code), then AddClicks(code, 1)
result      100,000 writes/s; each redirect waits for the store
store down  every redirect fails or loses its click
```

**Fails because:** the redirect waits for the analytics store, which breaks Redirect and Store failure for clicks. A channel to a consumer goroutine fails too: during a 50 ms store write, 5,000 clicks arrive, and a smaller channel fills and drops them.

**Invariant (safety):** `Resolve` does one store read and one map update, a failed flush keeps its counts, and a click dropped at `maxPending` is counted.

**Smallest change:** `ClickCounter` keeps a count per code in a map under one lock. `Record` adds 1; `Flush` swaps the map, writes the batch with no lock held, and merges the batch back if the store fails:

![A redirect, then a click flush](assets/url-shortener-lld/07-redirect-and-flush.svg)

```go
func (c *ClickCounter) Record(code Code) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, ok := c.pending[code]; !ok && len(c.pending) >= c.maxPending {
		c.dropped.Add(1) // a new code when the map is full: count the loss, never wait
		return
	}
	c.pending[code]++
}

func (c *ClickCounter) Flush() error {
	c.mu.Lock()
	batch := c.pending
	c.pending = make(map[Code]int64, len(batch))
	c.mu.Unlock()
	if len(batch) == 0 {
		return nil
	}
	err := c.store.AddClicks(batch) // no lock held: Record keeps going
	if err != nil {
		c.mu.Lock()
		for code, n := range batch {
			if _, ok := c.pending[code]; ok || len(c.pending) < c.maxPending {
				c.pending[code] += n
			} else {
				c.dropped.Add(n)
			}
		}
		c.mu.Unlock()
	}
	return err
}
```

The map grows with the number of distinct codes clicked in one interval, not with the number of clicks. `AddClicks` must add a batch in full or not at all, or the merge back counts half a batch two times. The redirect sends 302 with `Cache-Control: private, max-age=0`: a browser caches a 301, so later clicks are not counted and a `Delete` never reaches that browser.

> [!IMPORTANT]
> **P7. Count in memory, write in batches, and merge a failed batch back.** Holds when the count may lag by one interval, and the store can add a batch in full or not at all.

## 13. How We Derive the Entities

**Nouns:** shortener, user, long url, short url, code, custom alias, link, domain, generator, block source, id, code taken error, expiry, click, click store, link store; from the requirements: api, counter generator, random generator, memory blocks, memory store, click recorder, click counter, memory clicks, create request, config.

| Noun | Becomes | Reason |
|---|---|---|
| Shortener | Entity → `Shortener` | The one component that every create, redirect and delete goes through. It keeps no state between calls. |
| Link | Entity → `Link` | Layer 6: an identity (its code) and a lifecycle: Active, Disabled, Expired, Deleted. |
| Code | Value Object → `Code` | The path part of a short URL. Two equal codes are the same code. |
| Create request | Value Object → `CreateRequest` | The long URL, the owner, an optional alias and a time to live. |
| Config | Value Object → `Config` | The base URL and the retry limit, one value for each deployment. |
| Generator | Interface → `Generator` | Layer 2: a strategy that proposes a code. |
| Counter generator | Implementation → `CounterGenerator` | Implements `Generator`: ids from reserved blocks, scrambled and encoded (Layers 3 and 4). |
| Random generator | Implementation → `RandomGenerator` | Implements `Generator`: a uniform random code from a CSPRNG (Layer 4). |
| Block source | Interface → `BlockSource` | Layer 3: a port to a durable counter that hands out ranges of ids. |
| Memory blocks | Implementation → `MemoryBlocks` | Implements `BlockSource` in memory, for tests. |
| Link store | Interface → `LinkStore` | Layers 1 and 6: a port with insert-if-absent and atomic update for one code. |
| Memory store | Implementation → `MemoryStore` | Implements `LinkStore`: links in a map under one lock. |
| API | Entity → `API` | The HTTP adapter. It maps each request to a `Shortener` call, and each error to a status code. |
| Click recorder | Interface → `ClickRecorder` | Layer 7: a port that counts one click with no I/O. |
| Click counter | Implementation → `ClickCounter` | Implements `ClickRecorder`: counts in memory, flushed in batches. |
| Click | Attribute → `ClickCounter.pending` | A count for each code until the next flush. One click is not stored. |
| Click store | Interface → `ClickStore` | Layer 7: a port to analytics, the place where counts go after a flush. |
| Memory clicks | Implementation → `MemoryClicks` | Implements `ClickStore` in memory, for tests. |
| Long URL | Attribute → `Link.LongURL` | A validated string inside a link. |
| Short URL | Derived → `Shortener.ShortURL` | The base URL plus the code, built on demand and never stored. |
| Custom alias | Attribute → `CreateRequest.Alias` | Layer 5: after `checkAlias` it is a `Code` like any other. |
| Expiry | Attribute → `Link.ExpiresAt` | Layer 6: `Link.StatusAt` computes the Expired status from it on read. |
| Code taken error | Value Object → `ErrCodeTaken` | Layers 1 and 5: the sentinel that an insert on a taken code returns. |
| Id | Attribute → `CounterGenerator.next` | A number inside the generator. Only its code leaves the generator. |
| User | Attribute → `Link.Owner` | Identity only; the link keeps the owner ID for delete rights. |
| Domain | Attribute → `Config.BaseURL` | One value for each deployment. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Shortener         validates input, picks a code, applies status rules; holds no mutable state
Link              one code, one long URL, the owner, the expiry and the status
Code              the path part of a short URL
Generator         proposes a code; LinkStore.Insert decides whether it is free
CounterGenerator  turns ids from reserved blocks into scrambled base62 codes
RandomGenerator   draws a uniform random code from a CSPRNG
BlockSource       hands out ranges of ids that no other instance gets
MemoryBlocks      hands out id ranges from memory, for tests
LinkStore         saves links; insert-if-absent, and atomic update for one code
MemoryStore       keeps links in a map under one lock
ClickRecorder     counts one click without I/O
ClickCounter      keeps click counts in memory and flushes them in batches
ClickStore        receives click counts in batches
MemoryClicks      keeps click counts in memory, for tests
CreateRequest     carries one create: long URL, owner, alias and time to live
Config            holds the base URL and the retry limit
API               maps HTTP requests to Shortener calls, and errors to status codes
ErrCodeTaken      tells Create that a code is already in use
```

## 14. Core Types

The full code, with a test for each example in this note, is in [labs/lld/url-shortener](../../labs/lld/url-shortener/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Code is the path part of a short URL, such as "ZiKOg2Q". Codes are case-sensitive.
type Code string

// UserID identifies the owner of a link. Authentication runs before the Shortener.
type UserID string

// Status is the status of a link. Active, Disabled and Deleted are stored.
// Expired is never stored: Link.StatusAt computes it from ExpiresAt.
type Status int
const (
	Active   Status = iota
	Disabled        // an admin blocked the link, for example after an abuse report
	Deleted         // the owner deleted the link; the code stays taken forever
	Expired         // computed on read; never stored
)

const (
	CodeLen        = 7                                // length of every generated code
	Space   uint64 = 62 * 62 * 62 * 62 * 62 * 62 * 62 // 62^7 = 3,521,614,606,208
)
```

### Value Types

```go
// CreateRequest is the input of Shortener.Create. Immutable after the call.
type CreateRequest struct {
	LongURL string
	Owner   UserID
	Alias   Code          // empty: generate a code
	TTL     time.Duration // zero: the link never expires
}

// Config is fixed when the Shortener starts.
type Config struct {
	BaseURL    string // "https://s.example/"
	MaxRetries int    // tries for a generated code before ErrExhausted
}
```

### Interfaces

```go
// Generator is called by Shortener.Create; implemented by CounterGenerator and RandomGenerator.
// Next proposes a code. LinkStore.Insert decides whether the code is free.
type Generator interface {
	Next() (Code, error)
}

// BlockSource is called by CounterGenerator when its block is used up; implemented by MemoryBlocks.
// Reserve returns the first id of a range of n ids that no other caller gets.
type BlockSource interface {
	Reserve(n uint64) (first uint64, err error)
}

// LinkStore is called by Shortener; implemented by MemoryStore.
type LinkStore interface {
	// Insert saves l if no link has l.Code, in any status. Otherwise it
	// returns ErrCodeTaken. The check and the write are one atomic step.
	Insert(l Link) error
	// Get returns the link for c, or ErrNotFound.
	Get(c Code) (Link, error)
	// Update runs fn on the current link and saves the result if fn returns
	// nil. No other write to c runs between the read and the save.
	Update(c Code, fn func(*Link) error) error
}

// ClickRecorder is called by Shortener.Resolve; implemented by ClickCounter.
// Record must not wait for I/O: it runs on every redirect.
type ClickRecorder interface {
	Record(c Code)
}

// ClickStore is called by ClickCounter.Flush, outside its lock; implemented by MemoryClicks.
// AddClicks adds every count in the batch, or none of them.
type ClickStore interface {
	AddClicks(batch map[Code]int64) error
}
```

### Entities

```go
// Link maps one code to one long URL. Only Status changes after LinkStore.Insert.
type Link struct {
	Code      Code
	LongURL   string
	Owner     UserID
	CreatedAt time.Time
	ExpiresAt time.Time // zero: the link never expires
	Status    Status
}

// Shortener holds no mutable state of its own, so any number of goroutines can call it.
type Shortener struct {
	cfg    Config
	host   string // "s.example": a long URL to this host is rejected
	links  LinkStore
	gen    Generator
	clicks ClickRecorder
	now    func() time.Time
}

type CounterGenerator struct {
	mu        sync.Mutex
	blocks    BlockSource
	blockSize uint64
	next, end uint64 // ids in [next, end) are reserved and unused
}

type RandomGenerator struct {
	Rand io.Reader // crypto/rand.Reader in production
}

type MemoryStore struct {
	mu    sync.RWMutex
	links map[Code]Link
}

type ClickCounter struct {
	mu         sync.Mutex
	pending    map[Code]int64
	maxPending int // distinct codes kept between flushes; bounds the memory
	store      ClickStore
	dropped    atomic.Int64
	stop, done chan struct{} // stop and wait for the flusher goroutine
}

// API adapts HTTP requests to Shortener calls.
type API struct{ S *Shortener }

// MemoryBlocks is an in-memory BlockSource for tests and a single process.
type MemoryBlocks struct {
	mu    sync.Mutex
	next  uint64
	calls int
}

// MemoryClicks is an in-memory ClickStore for tests.
type MemoryClicks struct {
	mu     sync.Mutex
	counts map[Code]int64
	fail   int // the next fail calls to AddClicks return errStoreDown
}
```

## 15. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Generator {
        <<interface>>
        +Next() (Code, error)
    }
    class BlockSource {
        <<interface>>
        +Reserve(n uint64) (uint64, error)
    }
    class LinkStore {
        <<interface>>
        +Insert(l Link) error
        +Get(c Code) (Link, error)
        +Update(c Code, fn func) error
    }
    class ClickRecorder {
        <<interface>>
        +Record(c Code) void
    }
    class ClickStore {
        <<interface>>
        +AddClicks(batch map) error
    }
    %% ── Concrete classes ──
    class Shortener {
        -cfg Config
        -host string
        -links LinkStore
        -gen Generator
        -clicks ClickRecorder
        -now func
        +Create(req CreateRequest) (Link, error)
        +Resolve(c Code) (string, error)
        +Delete(c Code, caller UserID) error
        +Disable(c Code) error
        +Restore(c Code) error
        +ShortURL(c Code) string
    }
    class API {
        +S *Shortener
        +Routes() http.Handler
    }
    class Link {
        +Code Code
        +LongURL string
        +Owner UserID
        +CreatedAt time.Time
        +ExpiresAt time.Time
        +Status Status
        +StatusAt(now time.Time) Status
    }
    class CounterGenerator {
        -mu sync.Mutex
        -blocks BlockSource
        -blockSize uint64
        -next uint64
        -end uint64
        +Next() (Code, error)
    }
    class RandomGenerator {
        +Rand io.Reader
        +Next() (Code, error)
    }
    class MemoryBlocks {
        -mu sync.Mutex
        -next uint64
        +Reserve(n uint64) (uint64, error)
    }
    class MemoryStore {
        -mu sync.RWMutex
        -links map of Code to Link
        +Insert(l Link) error
        +Get(c Code) (Link, error)
        +Update(c Code, fn func) error
    }
    class ClickCounter {
        -mu sync.Mutex
        -pending map of Code to int64
        -maxPending int
        -store ClickStore
        -dropped atomic.Int64
        +Record(c Code) void
        +Flush() error
        +Close() error
        +Dropped() int64
    }
    class MemoryClicks {
        -counts map of Code to int64
        +AddClicks(batch map) error
    }
    %% ── Value types ──
    class CreateRequest {
        +LongURL string
        +Owner UserID
        +Alias Code
        +TTL time.Duration
    }
    class Config {
        +BaseURL string
        +MaxRetries int
    }
    %% ── Realizations ──
    CounterGenerator ..|> Generator
    RandomGenerator ..|> Generator
    MemoryBlocks ..|> BlockSource
    MemoryStore ..|> LinkStore
    ClickCounter ..|> ClickRecorder
    MemoryClicks ..|> ClickStore
    %% ── Aggregations and compositions ──
    API o-- "1" Shortener
    Shortener o-- "1" LinkStore
    Shortener o-- "1" Generator
    Shortener o-- "1" ClickRecorder
    Shortener "1" *-- "1" Config
    CounterGenerator o-- "1" BlockSource
    ClickCounter o-- "1" ClickStore
    MemoryStore "1" *-- "*" Link
    %% ── Dependencies ──
    Shortener ..> CreateRequest : reads
    Shortener ..> Link : builds
```

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Generator`: `CounterGenerator`, `RandomGenerator` | Short ordered codes and codes that cannot be guessed are two rules behind one method. `Create` and its retry loop do not change. |
| Repository | `LinkStore`: `MemoryStore` | `Shortener` asks for insert, get and update by code, and does not know about the map or the SQL table. |
| Adapter | `API` | HTTP status codes and JSON stay out of the domain. The same `Shortener` can sit behind gRPC or a CLI. |

### SOLID in This Design

**Single Responsibility:** `Shortener` changes when the rules for a link change; a `Generator` changes with the code format; `LinkStore` changes with the storage engine; `ClickCounter` changes with the flush policy; `API` changes with the wire format.

**Open/Closed:** for codes that cannot be guessed, `New` gets a `RandomGenerator`. A Redis or SQL store is a new `LinkStore`. Events for each click are a new `ClickRecorder`. `Shortener.Create` and `Resolve` do not change.

**Liskov Substitution:** every `Generator` returns a code with `CodeLen` base62 characters, or an error; it never promises that the code is free. Every `LinkStore` must make the check and the write of `Insert` one atomic step, and must treat a Deleted row as taken. Every `ClickRecorder` must return without I/O.

**Interface Segregation:** `Shortener` needs only `Record` from the click side, and the flusher needs only `AddClicks`, so the redirect path cannot call the store by accident. `LinkStore` is at risk: an owner dashboard wants "list my links", which a key-value store cannot serve. Put that query on a separate `LinkIndex` interface.

**Dependency Inversion:** `Shortener` holds `LinkStore`, `Generator` and `ClickRecorder` interfaces, all wired in `New`. `CounterGenerator` holds a `BlockSource`. No business method opens a connection or builds its own dependency.

## 17. External Inputs

| HTTP request | Call | Result |
|---|---|---|
| `POST /links` with `{"url", "alias", "ttl_seconds"}` | `Shortener.Create` | 201 with the code and the short URL; 400, 409 or 503 |
| `GET /{code}` | `Shortener.Resolve` | 302 with `Location`; 404 or 410 |
| `DELETE /links/{code}` | `Shortener.Delete` | 204; 403 or 404 |
| Admin abuse tool | `Shortener.Disable`, `Shortener.Restore` | Later reads get 410, or 302 again |
| Process shutdown | `ClickCounter.Close` | The last flush of click counts |

`API` maps each error to one status: invalid input to 400, `ErrForbidden` to 403, `ErrNotFound` to 404, `ErrAliasTaken` to 409, `ErrGone` to 410, and `ErrExhausted` to 503. Tests call it through `httptest`.

## 18. State Machine: Link

![State machine: Link](assets/url-shortener-lld/05-link-states.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | Create | code free | Active | insert the row |
| Active | Resolve | | Active | 302; record one click |
| Active | Time passes | now ≥ ExpiresAt | Expired | none; `StatusAt` computes it on read |
| Expired | Resolve | | Expired | 410 |
| Active | Disable | | Disabled | store Disabled |
| Disabled | Resolve | | Disabled | 410 |
| Disabled | Restore | now < ExpiresAt, or no expiry | Active | store Active |
| Disabled | Restore | now ≥ ExpiresAt | Expired | store Active; readers see Expired |
| Expired | Disable | | Disabled | store Disabled |
| Active | Delete | caller is the owner | Deleted | store Deleted; the row stays |
| Expired | Delete | caller is the owner | Deleted | store Deleted; the row stays |
| Disabled | Delete | caller is the owner | Deleted | store Deleted; the row stays |
| Active | Delete | caller is not the owner | Active | ErrForbidden |
| Deleted | Resolve | | Deleted | 410 |
| Deleted | Delete | caller is the owner | Deleted | no change |
| Deleted | Disable | | Deleted | ErrGone |
| Deleted | Restore | | Deleted | ErrGone |
| Deleted | Create | same code | Deleted | ErrCodeTaken; the code stays taken |

Expired is a status of the read, not of the row (Layer 6).

## 19. Concurrency Model

```text
 HTTP goroutines (any number)                         one flusher goroutine per instance
 ┌──────────────────────────────────────────┐         ┌───────────────────────────────────┐
 │ Create                                   │         │ on each tick: Flush               │
 │   CounterGenerator.Next   gen.mu         │         │   click.mu: swap pending, unlock  │
 │     empty block: Reserve under gen.mu    │         │   ClickStore.AddClicks, no lock   │
 │   LinkStore.Insert        store, write   │         │   on error: click.mu, merge back  │
 │ Resolve                                  │         └───────────────────────────────────┘
 │   LinkStore.Get           store, read    │                          ▲
 │   ClickCounter.Record     click.mu ──────┼──── same map, same lock ─┘
 │ Delete, Disable, Restore                 │
 │   LinkStore.Update        store, write   │
 └──────────────────────────────────────────┘
```

| State | Writers | Readers | Guard |
|---|---|---|---|
| A link row | `Insert` once; `Update` for status | `Get` | `MemoryStore.mu`; a primary key and a row lock in SQL |
| `CounterGenerator.next`, `end` | `Next` | `Next` | `CounterGenerator.mu`, held during `Reserve` |
| The sequence | `Reserve` from every instance | none | the store: one atomic update on one row |
| `ClickCounter.pending` | `Record`; `Flush` swaps and merges back | `Flush` | `ClickCounter.mu` |
| `Shortener` fields | `New`, once | every call | immutable after `New` |

![Lock scope in ClickCounter](assets/url-shortener-lld/06-click-flush.svg)

In the figure, `Flush` holds `click.mu` only to swap the map and, after the failed write, to merge it back. `Record` calls go on into the new map during the 46 ms write.

No method holds two of these locks at the same time, so there is no lock order to break. `BenchmarkRecord` gives about 21 ns per `Record` on one goroutine.

**Ownership invariant:** a code is written by exactly one successful `LinkStore.Insert`; after that, only `LinkStore.Update` writes the row, and it changes only `Status`.

## 20. Key Design Decisions and Rejected Alternatives

### Uniqueness lives in the insert of the store

**Chosen:** `LinkStore.Insert` checks and writes in one atomic step; generators only propose codes.

**Rejected: check, then insert.** Two requests both see the code free, and the second write replaces the first link. Layer 1.

**Rejected: a mutex in `Shortener`.** A second instance has its own mutex, and the race comes back. Layer 1.

### Counter blocks by default, random codes on request

**Chosen:** `CounterGenerator` with blocks of 1000 and `scramble`; `RandomGenerator` where codes must not be guessed.

**Rejected: a hash of the long URL.** One URL from two users gets one code. Layer 2.

**Rejected: one sequence call for each create.** Every create waits on one row. Layer 3.

### A code is never reused

**Chosen:** `Delete` sets `Deleted` and keeps the row; `Insert` treats it as taken.

**Rejected: free the code on delete or expiry.** Old flyers open content that another person chose. Layer 6.

### Expiry is computed on read

**Chosen:** `Link.StatusAt(now)` returns Expired when `now ≥ ExpiresAt`.

**Rejected: a timer for each link, or a sweeper as the only check.** Timers are lost on a restart, and a sweeper leaves a link live until its next run.

### Clicks are counted in memory and flushed in batches

**Chosen:** `ClickCounter`: one map update under a lock for each click, and a flush each tick outside the lock.

**Rejected: a store write for each click.** Every redirect waits for the store. Layer 7.

**Rejected: 301 for the redirect.** The browser caches it, so later clicks are not counted. Layer 7.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| An instance crashes in the middle of a block | The unused ids are lost. A gap is harmless; `Reserve` never hands out a range two times. |
| The sequence store is down | `Next` fails only when its block is used up. Creates then get 500; redirects do not change. |
| The counter reaches 62^7 | `Next` returns `ErrExhausted` (503) and never wraps. |
| The alias is `admin` or `links` | `checkAlias` rejects paths that the server uses. |
| The aliases `Go-Tips` and `go-tips` | Codes are case-sensitive, so these are two links. |
| A disabled link is restored after its expiry | The stored status is Active; readers see Expired and get 410. |
| An anonymous caller deletes an anonymous link | `Delete` needs a non-empty caller equal to `Owner`, so it returns 403. An admin can still `Disable` it. |
| A burst of clicks on many new codes | `maxPending` caps the map. Extra codes drop, and `Dropped` counts them. |
| The process exits | `ClickCounter.Close` runs the last flush. A crash loses at most one flush interval of clicks. |
| A chat app fetches the link to show a preview | That fetch is a click. Analytics filters known preview user agents. |

## 22. Extension Points

| Extension | What changes |
|---|---|
| A cache in front of the store | A `CachedStore` that wraps a `LinkStore`. Its TTL limits how long another instance redirects a deleted link. |
| One code for each (owner, long URL) | A `LinkIndex` lookup in `Create` before `Generator.Next`, with a unique key on (owner, long URL). |
| Custom domains | `Link` gets a `Domain` field, and the `LinkStore` key becomes (domain, code). |
| Malware and phishing scan | A `URLChecker` interface that `Create` calls before `Insert`, and a background job that calls `Shortener.Disable`. |
| Rich analytics (time, referrer, country) | `ClickRecorder.Record` takes a `Click` value, and `ClickStore` receives events. |
| More click throughput on many cores | A `StripedClickCounter` with 16 `ClickCounter` stripes, picked by a hash of the code. |
| Longer codes when the space fills | Raise `CodeLen` for new codes. Old codes still resolve, because `LinkStore` keys on the whole string. |

## 23. Staff-Level Summary

```text
HTTP      API ──► Shortener                              Adapter: status codes stay out of the domain
                     │
CREATE               ├─► normalizeURL, checkAlias        reject before any write
                     ├─► Generator.Next                  Strategy: CounterGenerator or RandomGenerator
                     │       └─► BlockSource.Reserve     Hi/Lo: one store call for each 1000 ids
                     └─► LinkStore.Insert                Repository: insert-if-absent decides uniqueness

RESOLVE   Shortener ──► LinkStore.Get ──► StatusAt(now)  Expired is computed on read, never stored
                     └─► ClickCounter.Record             one map update, no I/O
                              └─► Flush ──► ClickStore   one batch for each tick; merge back on failure

STATUS    Delete, Disable, Restore ──► LinkStore.Update  atomic for one code; Deleted is a tombstone
```

### Invariants

1. **One code, one long URL, for life.** A code gets its long URL from one successful `Insert`; the long URL never changes, and the code is never reused. Safety.
2. **Uniqueness in one place.** Only `LinkStore.Insert` decides whether a code is free; generators only propose codes. Safety.
3. **No repeated ids.** Each id comes from exactly one reserved block, and the counter stops at 62^7 instead of a wrap. Safety.
4. **No redirect for a dead link.** `Resolve` checks `StatusAt(now)` on every call, so an expired, disabled or deleted link never gets a 302. Safety.
5. **Deleted is final.** No status change leaves Deleted, because every change runs inside `LinkStore.Update` against the current row. Safety.
6. **No store write on a redirect.** `Resolve` does one store read and one map update; click I/O runs on the flusher goroutine. Safety.
7. **No silent click loss.** A failed flush keeps its counts, and a click dropped at `maxPending` is counted. Liveness, while the click store recovers.

### Sources

- [RFC 9110, sections 15.4.2, 15.4.3 and 15.5.11](https://www.rfc-editor.org/rfc/rfc9110#section-15.4.2): 301 is heuristically cacheable, 302 is not, and 410 means the resource is gone for good.
- [Vlad Mihalcea: The hi/lo algorithm](https://vladmihalcea.com/the-hilo-algorithm/): one sequence call reserves a range of ids.
- [Birthday problem](https://en.wikipedia.org/wiki/Birthday_problem): the collision estimate for hashed or random codes.
- [PostgreSQL `INSERT ... ON CONFLICT`](https://www.postgresql.org/docs/current/sql-insert.html): the atomic insert-if-absent behind `LinkStore.Insert`.

## 24. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Links must be private: nobody may guess another code.
2. Each user gets one link for each long URL.
3. Owners can change the long URL of a link.
4. Each user has a custom domain.

<details><summary>Answers</summary>1. The first decision is the Generator: wire RandomGenerator, and Create's retry loop handles its rare collisions; Uniqueness in one place still holds. 2. A LinkIndex lookup in Create before Generator.Next, with a unique key on (owner, long URL), so a race still has one winner. 3. This changes One code, one long URL, for life: a Retarget method calls LinkStore.Update and keeps the old value in a history table; allow it only on request, because old flyers then open new content. 4. Link gets a Domain field and the LinkStore key becomes (domain, code); Uniqueness in one place still holds per domain.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the coupon codes of an online shop. Marketing creates campaigns of up to a million single-use codes of 8 characters, and partners may ask for a vanity code such as `DIWALI50`. Several servers create campaigns at the same time. Codes are printed on paper. A customer redeems a code at checkout, and the shop records each redemption for a report. An expired or cancelled code must not work, and a code must never be given to a second campaign.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. Uniqueness is decided by one atomic insert-if-absent on the code, not by a check first. 2. Codes come from a counter in reserved blocks, so servers do not share a hot row. 3. Codes must be hard to guess, so they come from a CSPRNG or a one-to-one map with a secret, and a generated collision retries. 4. A vanity code that is taken gets an error, never a substitute. 5. An expired or cancelled code keeps its row and is never reused, and expiry is checked on read. Where a rule of this note does not apply as it is: a redemption must be exact and single-use, so it is an atomic update of the coupon row, not a click counted in memory and flushed later. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the core again: the types, `MemoryStore.Insert`, `CounterGenerator.Next`, `scramble`, `Shortener.Create`, `Link.StatusAt` and `ClickCounter.Flush`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Two requests ask for the alias launch at once. What decides?</summary>One atomic insert-if-absent in the store. Counterexample: check then insert lets Carol's write replace Bob's link.</details>

<details><summary>P2. Why not hash the long URL into the code?</summary>Two users who shorten one URL would share one link. Counterexample: Dave's 1-day TTL kills Alice's link.</details>

<details><summary>P3. How do ten instances get unique ids fast?</summary>Each reserves a block of 1000 ids with one atomic call. Counterexample: one call per create queues 5,000 creates/s on one row.</details>

<details><summary>P4. How are counter codes made hard to guess?</summary>scramble multiplies the id by an odd constant not divisible by 31, mod 62^7, a one-to-one map. Counterexample: plain base62 gives 0004c92, 0004c93, 0004c94.</details>

<details><summary>P5. A generated code and an alias are both taken. What does each get?</summary>The generated code retries with the next id; the alias gets 409. Counterexample: a retry for an alias hands the user a code she did not choose.</details>

<details><summary>P6. Can a deleted code come back?</summary>No: the row stays as a tombstone. Counterexample: a freed code sends old flyers to a stranger's page.</details>

<details><summary>P7. What does a redirect write?</summary>Nothing in the store: one map update; a flush writes a batch later and merges it back on failure. Counterexample: a store write per click makes each redirect wait.</details>

<details><summary>Invariant: One code, one long URL, for life</summary>A code gets its long URL once and is never reused. Counterexample: a removed row lets a new user take the code.</details>

<details><summary>Invariant: Uniqueness in one place</summary>Only Insert decides. Counterexample: a mutex in Shortener fails with a second instance.</details>

<details><summary>Invariant: No repeated ids</summary>Each id comes from one block, and the counter never wraps. Counterexample: a wrapped counter repeats the first code.</details>

<details><summary>Invariant: No redirect for a dead link</summary>Resolve checks StatusAt(now) on every call. Counterexample: a sweeper as the only check leaves a link live until its next run.</details>

<details><summary>Invariant: Deleted is final</summary>Every change runs inside Update against the current row. Counterexample: Get, change, Put lets Disabled overwrite Deleted, and Restore revives the link.</details>

<details><summary>Invariant: No store write on a redirect</summary>One read and one map update. Counterexample: a 301 hides later clicks, and a write per click slows every redirect.</details>

<details><summary>Invariant: No silent click loss</summary>A failed flush merges back, and drops are counted. Counterexample: a channel to the flusher fills during a slow write and drops clicks.</details>

## 25. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Decide uniqueness in the one atomic step that writes | Every writer goes through the same store, and the store has an atomic insert-if-absent. | None yet |
| P2. Derive a unique key from a counter, not from the content | Two equal contents must still be two records. | [Chat application](chat-application-lld.md): the Seq of a chat. |
| P3. Reserve ids in blocks with one atomic call, and hand them out from memory | A gap in the ids is harmless, and a repeated id is not. | None yet |
| P4. Hide an order with a one-to-one map, and use randomness only when the key must be secret | The map is a bijection on the key space. | None yet |
| P5. Retry a collision only for a value that the system chose | The user must get exactly the value that they asked for, or an error. | None yet |
| P6. Never reuse an identifier that has left the system | Copies of the identifier live outside the system, where you cannot update them. | None yet |
| P7. Count in memory, write in batches, and merge a failed batch back | The count may lag by one interval, and the store can add a batch in full or not at all. | [Logging framework](logging-framework-lld.md): a bounded queue with a counted drop. |

## 26. Evidence

The lab is [labs/lld/url-shortener](../../labs/lld/url-shortener/). `go test -race ./...` passes all 20 tests.

| Claim | Test | Status |
|---|---|---|
| 100 concurrent requests for one alias give exactly one winner (Layer 1). | `TestConcurrentAliasOneWinner` | Passes |
| The running example, one step at a time (Layers 1, 5 and 6). | `TestStory` | Passes |
| `encode` writes base62 codes of 7 characters (Layer 2). | `TestEncode` | Passes |
| A counter reserves a block only when its block is empty (Layer 3). | `TestCounterReservesOnlyWhenEmpty` | Passes |
| 50 goroutines on small blocks reserve no block two times (Layer 3). | `TestCounterConcurrentRefill` | Passes |
| Two instances that share the sequence never make the same code (Layer 3). | `TestTwoInstancesNeverShareACode` | Passes |
| The counter stops at the end of the code space (Layer 3). | `TestCounterStopsAtSpace` | Passes |
| `scramble` maps the example id to its code, and `permute` is one-to-one on 62^3 (Layer 4). | `TestScrambleExample`, `TestPermuteIsABijection` | Passes |
| `RandomGenerator` makes valid codes (Layer 4). | `TestRandomGenerator` | Passes |
| A generated code skips an alias that holds it (Layer 5). | `TestGeneratedCodeSkipsAnAlias` | Passes |
| `Create` retries, then returns `ErrExhausted` (Layer 5). | `TestRetriesThenExhausted` | Passes |
| Bad URLs and bad aliases are rejected (Layer 5). | `TestRejectsBadURLs`, `TestRejectsBadAliases` | Passes |
| The status rules of the state table (Layer 6). | `TestStatusRules` | Passes |
| Delete and Disable at once leave Deleted final (Layer 6). | `TestDeleteAndDisableRace` | Passes |
| Clicks add up, and a failed flush keeps its counts (Layer 7). | `TestClicksAddUp`, `TestFailedFlushKeepsCounts` | Passes |
| A full map drops new codes and counts them (Layer 7). | `TestFullMapDropsNewCodes` | Passes |
| No click is lost while 8 goroutines record and the store fails now and then (Layer 7). | `TestConcurrentRecordAndFlush` | Passes |
| The HTTP adapter maps calls and errors to status codes, with 302 for a redirect. | `TestHTTP` | Passes |
| `Record` takes about 21 ns. | `BenchmarkRecord` is a benchmark, not a test. | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

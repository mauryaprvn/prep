# URL Shortener LLD

> Design the core of a URL shortener. A user submits a long URL and gets a short URL, or chooses a custom alias. A visit to the short URL redirects to the long URL and counts a click. Links can expire, and owners can delete them.

## 1. Interview Positioning

What the interviewer grades:

- Uniqueness in one place: an atomic insert-if-absent in the store. Generators only propose codes, and a check-then-insert loses links.
- A code generator with a stated guarantee. Counter blocks give unique ids without a store call per create; random codes cannot be guessed but need a retry.
- One code space for generated codes and custom aliases. A taken generated code gets a retry; a taken alias gets HTTP 409.
- A code that is never reused. Delete and expiry keep the row, so an old email or flyer never opens new content.
- A redirect with one store read and no store write. Expiry is computed on read, and clicks are counted in memory and written in batches.
- HTTP 302, not 301. A browser caches a 301, so it hides clicks and ignores a later delete.

**Staff signal:** A strong answer proves that each code maps to one long URL for life, and that a redirect never waits on a write.

## 2. What Are We Designing?

This note designs the core library of a shortener service. It runs in one process, and several instances can share one store. The HTTP layer is a thin adapter. Storage engine, shards, cache tier and capacity are HLD topics for `markdown/system-design/`. Here the store is a port with three methods. Figure 1 shows the running example: Alice shortens a blog post, Bob takes the alias `go-tips`, and Carol asks for the same alias.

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
| Scramble | A one-to-one map on the code space. Neighbour ids get codes that do not look related. |
| Tombstone | A deleted link that keeps its row, so its code stays taken. |
| Expired | The status a reader sees at or after the expiry time. The store never holds it. |
| Click | One redirect that returned HTTP 302. |
| Flush | Write the click counts in memory to the click store. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can users choose their own code? | Aliases share the code space with generated codes. `LinkStore.Insert` decides who gets a code, for both kinds. |
| Does the same long URL always get the same code? | No. Each create makes a new link with its own owner, expiry and clicks. Dedupe per owner is an extension. |
| Must codes be hard to guess? | Counter codes come in order. `scramble` hides the order from a reader; `RandomGenerator` makes codes that cannot be guessed. |
| How short must codes be? | 7 base62 characters give 3.52 trillion codes. The length sets the code space and the collision rate of random codes. |
| Do links expire? | `Link.ExpiresAt`, checked on every resolve. There is no timer for each link. |
| Can a deleted or expired code come back? | No. The row stays as a tombstone. A reused code sends old emails and flyers to new content. |
| 301 or 302? | 302. A browser caches a 301, so later clicks are not counted and a delete never reaches that browser. |
| Must click counts be exact? | No. Counts wait in memory until the next flush. A crash loses at most one flush interval; the redirect never waits. |
| Do several instances create codes at the same time? | Yes. Each instance reserves blocks of ids, so two instances never make the same generated code. |
| Which long URLs are allowed? | `http` and `https` only, up to 2048 bytes, no user info, and no links to the short domain itself. |

**Assumptions:** one region; the store gives an atomic insert-if-absent and an atomic read-modify-write for one code; codes are case-sensitive; authentication runs before the `Shortener` and supplies the user ID.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Shorten a URL | Alice shortens `https://blog.example/posts/go-generics?utm_source=newsletter`. | She gets `https://s.example/ZiKOg2Q`. |
| Custom alias | Bob asks for `go-tips` for a printed flyer. | He gets `https://s.example/go-tips`. |
| Alias taken | Carol asks for `go-tips`. | HTTP 409. Bob's link does not change. |
| Redirect | A reader opens `s.example/ZiKOg2Q`. | HTTP 302 to Alice's long URL. The click count goes up by one after the next flush. |
| Expiry | Carol's generated link has a 7-day TTL. A reader opens it on day 8. | HTTP 410 Gone. Nothing was deleted. |
| Delete | Bob deletes `go-tips`. Later, Carol asks for `go-tips` again. | Readers get 410. Carol still gets 409. |
| Reject a bad URL | Someone submits `javascript:alert(1)`. | HTTP 400. The store does not change. |
| Concurrent alias | 100 requests ask for `launch` at the same moment. | Exactly one gets it. The other 99 get 409. |
| Many instances | Two instances create 8000 links at the same time. | 8000 different codes. Each instance calls the sequence once per block. |
| Store failure for clicks | The click store is down for a minute. | Redirects do not change. The counts stay in memory, up to `maxPending` codes, and reach the store after it recovers. |

## 6. How We Derive the Entities

**Nouns:** user, long url, short url, short code, custom alias, link, domain, generator, counter, id, hash, collision, expiry, click, analytics, database.

| Noun | Becomes | Reason |
|---|---|---|
| User | Attribute → `Link.Owner` | Identity only. Authentication happens before the `Shortener`; the link keeps the owner ID for delete rights. |
| Long URL | Attribute → `Link.LongURL` | A validated string inside a link. It has no identity and no lifecycle of its own. |
| Short URL | Derived → `Shortener.ShortURL` | The base URL plus the code. It is built on demand and never stored. |
| Short code | Value Object → `Code` | A string with rules. Two equal codes are the same code. |
| Custom alias | Attribute → `CreateRequest.Alias` | A code that the user chose. After `checkAlias` it is a `Code` like any other. |
| Link | Entity → `Link` | It has an identity (its code) and a lifecycle: Active, Disabled, Expired, Deleted. |
| Domain | Attribute → `Config.BaseURL` | One value for each deployment. A custom domain for each user is an extension. |
| Generator | Interface → `Generator` | A strategy that proposes a code. A counter and a random source are two rules behind one method. |
| Counter | Interface → `BlockSource` | A port to a durable sequence. It hands out ranges of ids, so two instances never get the same id. |
| Id | Attribute → `CounterGenerator.next` | A number inside the generator. Only its code leaves the generator. |
| Hash | Interface → `Generator` | One possible strategy, rejected in this design. Different URLs can share a hash prefix, and one URL from two users gets one code. |
| Collision | Event → `ErrCodeTaken` | The result of an insert on a taken code. `Create` retries a generated code and rejects an alias. |
| Expiry | Attribute → `Link.ExpiresAt` | A time on the link. `Link.StatusAt` computes the Expired status from it on read. |
| Click | Attribute → `ClickCounter.pending` | A count for each code, kept in memory until the next flush. One click has no identity and is not stored. |
| Analytics | Interface → `ClickStore` | A port: the place where counts go after a flush. |
| Database | Interface → `LinkStore` | A port. The design needs two promises from it: insert-if-absent, and atomic read-modify-write for one code. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Shortener         validates input, picks a code, applies status rules; holds no mutable state
Link              one code, one long URL, the owner, the expiry and the status
Code              the path part of a short URL
Generator         proposes a code; LinkStore.Insert decides whether it is free
CounterGenerator  turns ids from reserved blocks into scrambled base62 codes
RandomGenerator   draws a uniform random code from a CSPRNG
BlockSource       hands out ranges of ids that no other instance gets
LinkStore         saves links; insert-if-absent, and atomic update for one code
ClickRecorder     counts one click without I/O
ClickCounter      keeps click counts in memory and flushes them in batches
ClickStore        receives click counts in batches
API               maps HTTP requests to Shortener calls, and errors to status codes
```

## 7. Core Types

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
// In a database, Code is the primary key, and a deleted link keeps its row.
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
// Link maps one code to one long URL. Code, LongURL, Owner, CreatedAt and
// ExpiresAt never change after LinkStore.Insert. Only Status changes.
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
```

## 8. Entity and Communication Diagram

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

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Generator`: `CounterGenerator`, `RandomGenerator` | Short ordered codes and codes that cannot be guessed are two rules behind one method. `Create` and its retry loop do not change. |
| Repository | `LinkStore`: `MemoryStore` | `Shortener` asks for insert, get and update by code. It does not know about the map or the SQL table behind them. |
| Adapter | `API` | HTTP status codes and JSON stay out of the domain. The same `Shortener` can sit behind gRPC or a CLI. |

### SOLID in This Design

**Single Responsibility:** `Shortener` changes when the rules for a link change; a `Generator` changes with the code format; `LinkStore` changes with the storage engine; `ClickCounter` changes with the flush policy; `API` changes with the wire format.

**Open/Closed:** for codes that cannot be guessed, `New` gets a `RandomGenerator`. A Redis or SQL store is a new `LinkStore`. Events for each click are a new `ClickRecorder`. `Shortener.Create` and `Resolve` stay as they are.

**Liskov Substitution:** every `Generator` returns a code with `CodeLen` base62 characters, or an error; it never promises that the code is free. Every `LinkStore` must make the check and the write of `Insert` one atomic step, and must treat a Deleted row as taken. Every `ClickRecorder` must return without I/O.

**Interface Segregation:** `Shortener` needs only `Record` from the click side, and the flusher needs only `AddClicks`. They are two interfaces, so the redirect path cannot call the store by accident. `LinkStore` is at risk: an owner dashboard wants "list my links", which a key-value store cannot serve. Put that query on a separate `LinkIndex` interface.

**Dependency Inversion:** `Shortener` holds `LinkStore`, `Generator` and `ClickRecorder` interfaces, all wired in `New`. `CounterGenerator` holds a `BlockSource`. No business method opens a connection or builds its own dependency.

## 10. Conceptual Foundations

### Base62 codes and the code space

A generated code is an id written in base 62, with `0-9`, `a-z`, `A-Z` as the digits. Each character holds 62 values, so 7 characters hold 62^7 codes:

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

| Length | Codes | Lasts at 100 million new links a year |
|---:|---:|---:|
| 6 | 56.8 billion | 568 years |
| 7 | 3.52 trillion | 35,000 years |
| 8 | 218 trillion | 2.2 million years |

Standard base64 adds `+` and `/`. A URL path treats `/` as a separator, and form decoders read `+` as a space. Base62 keeps codes to letters and digits, which are easy to read out and type.

### Insert if absent

A code is unique only if one atomic step checks it and writes it. If two steps do it, two requests can both see the code free and both write. Figure 3 shows the race and the fix:

![Two creates race for alias launch](assets/url-shortener-lld/03-insert-race.svg)

```go
func (s *MemoryStore) Insert(l Link) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, taken := s.links[l.Code]; taken { // a tombstone also counts
		return ErrCodeTaken
	}
	s.links[l.Code] = l
	return nil
}
```

In SQL the same step is a primary key on `code`:

```sql
INSERT INTO links (code, long_url, owner, created_at, expires_at, status)
VALUES ($1, $2, $3, $4, $5, 'active')
ON CONFLICT (code) DO NOTHING;   -- 0 rows affected: ErrCodeTaken
```

So a generator only proposes a code. `Insert` is the only place that decides, for generated codes and aliases alike.

> [!IMPORTANT]
> No generator can make `Insert` optional. A counter code can equal an alias that a user took earlier, and a random code can repeat. The unique key is the guarantee; the generator only makes a collision rare.

### Ids in blocks

A counter gives unique ids, but one store call for each id puts every create on one hot row. Each instance reserves a block of 1000 ids with one call, then hands them out from memory:

![Two instances reserve blocks of 1000 ids](assets/url-shortener-lld/04-counter-blocks.svg)

```sql
UPDATE sequences SET next = next + 1000 WHERE name = 'links' RETURNING next - 1000;
```

The store hands out each range once, so two instances never get the same id. A crash loses the rest of a block. That makes a gap in the ids, which is harmless; a repeated id would give two links one code. This is the Hi/Lo algorithm from ORMs such as Hibernate.

### Scramble: a one-to-one map on the code space

Neighbour ids give neighbour codes: 1,000,000 is `0004c92` and 1,000,001 is `0004c93`. A reader can change the last character and open other people's links. `scramble` multiplies the id by a constant before `encode`:

```text
code = encode( id × mul mod 62^7 )        mul = 2,176,477,521,915
```

```go
func permute(id, m, mod uint64) uint64 {
	hi, lo := bits.Mul64(id, m) // id × m can pass 2^64, so the product is 128 bits
	return bits.Rem64(hi, lo, mod)
}

func scramble(id uint64) uint64 { return permute(id, mul, Space) }
```

The map is one-to-one, so codes stay unique. Suppose two ids `a` and `b` give the same value. Then 62^7 divides `(a − b) × mul`. 62^7 is 2^7 × 31^7, and `mul` is odd and not a multiple of 31, so 62^7 divides `a − b`. Both ids are below 62^7, so `a = b`. `TestPermuteIsABijection` checks all 238,328 values for 62^3.

> [!WARNING]
> Scramble hides the order from a person who reads codes. It is not a secret. An attacker who creates two links in a row gets neighbour ids, and `(c2 − c1) mod 62^7` is `mul`. Use `RandomGenerator` when a link must stay private.

## 11. External Inputs

The system meets the outside world at HTTP. Each request becomes one typed call, and each error becomes one status code:

| HTTP request | Call | Result |
|---|---|---|
| `POST /links` with `{"url", "alias", "ttl_seconds"}` | `Shortener.Create` | 201 with the code and the short URL; 400, 409 or 503 |
| `GET /{code}` | `Shortener.Resolve` | 302 with `Location`; 404 or 410 |
| `DELETE /links/{code}` | `Shortener.Delete` | 204; 403 or 404 |
| Admin abuse tool | `Shortener.Disable`, `Shortener.Restore` | Later reads get 410, or 302 again |
| Process shutdown | `ClickCounter.Close` | The last flush of click counts |

`API` is the adapter. Production wires it into `http.Server`; tests call it through `httptest`:

```go
func (a API) redirect(w http.ResponseWriter, r *http.Request) {
	long, err := a.S.Resolve(Code(r.PathValue("code")))
	if err != nil {
		http.Error(w, err.Error(), statusFor(err))
		return
	}
	// 302, not 301: a browser caches a 301 and stops asking, so later clicks
	// are not counted and a Delete or Disable never reaches that browser.
	w.Header().Set("Cache-Control", "private, max-age=0")
	http.Redirect(w, r, long, http.StatusFound)
}

func statusFor(err error) int {
	switch {
	case errors.Is(err, ErrInvalidURL), errors.Is(err, ErrInvalidAlias), errors.Is(err, ErrInvalidTTL):
		return http.StatusBadRequest // 400
	case errors.Is(err, ErrForbidden):
		return http.StatusForbidden // 403
	case errors.Is(err, ErrNotFound):
		return http.StatusNotFound // 404
	case errors.Is(err, ErrAliasTaken):
		return http.StatusConflict // 409
	case errors.Is(err, ErrGone):
		return http.StatusGone // 410
	case errors.Is(err, ErrExhausted):
		return http.StatusServiceUnavailable // 503
	default:
		return http.StatusInternalServerError
	}
}
```

RFC 9110 makes a 301 "heuristically cacheable" and a 302 not. A 301 saves one round trip for a repeat visitor. It costs every later click and every later delete, so a shortener with analytics sends 302.

Input from users is the other external input. `normalizeURL` runs before any write:

```go
func normalizeURL(raw, ownHost string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" || len(raw) > MaxURLLen { // 2048
		return "", ErrInvalidURL
	}
	u, err := url.Parse(raw)
	if err != nil {
		return "", ErrInvalidURL
	}
	u.Scheme = strings.ToLower(u.Scheme)
	if u.Scheme != "http" && u.Scheme != "https" { // javascript:, data:, file:
		return "", ErrInvalidURL
	}
	if u.Host == "" || u.User != nil { // https://bank.example@evil.example hides the real host
		return "", ErrInvalidURL
	}
	u.Host = strings.ToLower(u.Host)
	if u.Hostname() == ownHost { // a short link to a short link can loop
		return "", ErrInvalidURL
	}
	return u.String(), nil
}
```

`checkAlias` accepts 4 to 32 characters from `[0-9a-zA-Z_-]`, and rejects paths that the server uses, such as `admin` and `links`.

## 12. State Machine: Link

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

Expired is a status of the read, not of the row. A stored status plus the clock gives it, so expiry needs no timer and no write. All three changes run inside `LinkStore.Update`, so each one reads the current status:

```go
func (s *Shortener) Delete(c Code, caller UserID) error {
	return s.links.Update(c, func(l *Link) error {
		if caller == "" || l.Owner != caller { // an anonymous link has no owner who can delete it
			return ErrForbidden
		}
		l.Status = Deleted // a second Delete changes nothing
		return nil
	})
}

func (s *Shortener) Restore(c Code) error {
	return s.links.Update(c, func(l *Link) error {
		if l.Status == Deleted {
			return ErrGone // a deleted link never comes back
		}
		l.Status = Active
		return nil
	})
}
```

## 13. Why Not the Naive Approach?

### Naive 1: Hash the long URL and keep 7 characters

```text
code = first 7 characters of base62(md5(long URL))

Alice: https://shop.example/launch → md5 → base62 → 738RqOS
Dave:  https://shop.example/launch → same URL, same code → 738RqOS
       Dave sets a 1-day TTL, or deletes his link → Alice's link dies too

Different URLs, 62^7 ≈ 3.52 × 10^12 codes:
       after about 2.2 million links, P(two URLs share a code) ≈ 50%
       a shared code needs a salt and a second try
```

**Fails because:** one URL from two users gets one code, so owner, expiry and clicks cannot be separate. Different URLs still collide (the birthday bound), so the design needs `Insert` and a retry anyway. That is a random generator with an extra hash step.

### Naive 2: Check, then insert

```text
alias "launch", two requests at the same moment
t1  Bob:   Get("launch")  → not found
t2  Carol: Get("launch")  → not found
t3  Bob:   Put("launch" → meetup.example/go/2026-10)  → 201
t4  Carol: Put("launch" → shop.example/launch)        → 201, overwrites Bob's row
    Bob's printed flyer now opens Carol's page. Both users saw success.
```

**Fails because:** the check and the write are two steps, and another request runs between them. A lock in `Shortener` fixes one process but not two instances. Only an atomic insert in the store fixes it everywhere.

### Naive 3: One sequence call for each create

```text
5,000 creates/s across 10 instances
each create: UPDATE sequences SET next = next + 1 ... RETURNING next
the row lock lasts until commit; if a commit takes 1 ms, one row allows about 1,000 increments/s
5,000 creates/s queue on one row; create latency grows with the queue
blocks of 1000: 5,000 / 1,000 = 5 sequence calls/s
```

**Fails because:** every create in every instance writes one row in series. Blocks keep the same guarantee (each id once) with one call for each 1000 creates.

### Naive 4: Plain base62 of the counter

```text
id 1,000,000 → 0004c92
id 1,000,001 → 0004c93
id 1,000,002 → 0004c94
a reader changes the last character and opens other people's links
the newest code also tells a competitor how many links exist
```

**Fails because:** codes in order make every link easy to find. `scramble` fixes it for casual readers at no cost; `RandomGenerator` fixes it against attackers.

## 14. Chosen Algorithm: Visualised

`Create` picks a code in one of five ways. Instance A holds the block `[1,000,000, 1,001,000)`.

### Case 1: A generated code, and the block has ids

```text
block  next = 1,000,000   end = 1,001,000
Alice: Create(post)
       Next: lock, id = 1,000,000, next = 1,000,001, unlock
             1,000,000 × mul mod 62^7 → encode → ZiKOg2Q
       Insert(ZiKOg2Q) → ok
```

**Result:** one short lock on the generator, no store call for the id, and one store write for the link. This is the normal path.

### Case 2: A generated code, and the block is used up

```text
block  next = end = 1,001,000                  (instance B holds [1,001,000, 1,002,000))
G1: Next → lock → Reserve(1000) → first = 1,002,000
G2, G3: Next → wait on the lock
G1: block [1,002,000, 1,003,000), takes 1,002,000 → unlock
G2: takes 1,002,001     G3: takes 1,002,002     (no second Reserve)
```

**Result:** one store call for each 1000 creates. G2 and G3 wait, but no id is free until the block arrives, so they would wait in any design.

### Case 3: A generated code is taken

```text
Dave took the alias "BCtC8qL" earlier          (7 base62 characters: a legal alias)
Carol: Create(launch)
       try 1: Next → id 1,000,001 → BCtC8qL → Insert → ErrCodeTaken
       try 2: Next → id 1,000,002 → dWcq0OG → Insert → ok
```

**Result:** id 1,000,001 is skipped, and Dave's alias does not change. `MaxRetries` (5) limits the loop. The same loop handles a collision of `RandomGenerator`.

### Case 4: A custom alias is free

```text
Bob: Create(flyer, alias "go-tips")
     checkAlias: 7 characters from [0-9a-zA-Z_-], not reserved → ok
     Insert(go-tips) → ok
```

**Result:** no generator call. After `checkAlias`, the alias is a `Code` like any other.

### Case 5: A custom alias is taken

```text
Carol: Create(launch, alias "go-tips")
       checkAlias → ok
       Insert(go-tips) → ErrCodeTaken            (Bob's row, Active or Deleted)
       return ErrAliasTaken → HTTP 409
```

**Result:** no retry and no other code. The user chose this code, so a silent substitute would be wrong.

## 15. Chosen Algorithm: Code

```go
func (g *CounterGenerator) Next() (Code, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	// Case 2: the block is used up. The lock stays held during Reserve, so
	// exactly one caller reserves; the others wait for its block.
	if g.next == g.end {
		first, err := g.blocks.Reserve(g.blockSize)
		if err != nil {
			return "", err
		}
		g.next, g.end = first, first+g.blockSize
	}
	// Case 1: take the next id from memory.
	id := g.next
	if id >= Space { // the counter must never wrap: a wrapped id repeats a code
		return "", ErrExhausted
	}
	g.next++
	return encode(scramble(id)), nil
}

func (s *Shortener) Create(req CreateRequest) (Link, error) {
	long, err := normalizeURL(req.LongURL, s.host)
	if err != nil {
		return Link{}, err
	}
	if req.TTL < 0 {
		return Link{}, ErrInvalidTTL
	}
	l := Link{LongURL: long, Owner: req.Owner, CreatedAt: s.now(), Status: Active}
	if req.TTL > 0 {
		l.ExpiresAt = l.CreatedAt.Add(req.TTL)
	}

	if req.Alias != "" {
		if err := checkAlias(req.Alias); err != nil {
			return Link{}, err
		}
		l.Code = req.Alias
		err := s.links.Insert(l)
		// Case 5: the user chose this code. Never pick another one.
		if errors.Is(err, ErrCodeTaken) {
			return Link{}, ErrAliasTaken
		}
		// Case 4
		return l, err
	}

	for range s.cfg.MaxRetries {
		code, err := s.gen.Next() // Case 1 and Case 2 run inside Next
		if err != nil {
			return Link{}, err
		}
		l.Code = code
		err = s.links.Insert(l)
		if !errors.Is(err, ErrCodeTaken) {
			return l, err // nil on success
		}
		// Case 3: an alias or an earlier random code holds it. Try the next code.
	}
	return Link{}, ErrExhausted
}
```

The lock in `Next` stays held during `Reserve`. That is I/O under a lock, and it is deliberate: with the lock released, every waiter would see an empty block and call `Reserve`, and all but one block would go to waste. `TestCounterConcurrentRefill` runs 50 goroutines on blocks of 7 ids and checks that 5000 ids cost exactly 715 calls.

`RandomGenerator` needs no block and no lock:

```go
func (g RandomGenerator) Next() (Code, error) {
	r := g.Rand
	if r == nil {
		r = rand.Reader
	}
	n, err := rand.Int(r, new(big.Int).SetUint64(Space)) // uniform: no modulo bias
	if err != nil {
		return "", err
	}
	return encode(n.Uint64()), nil
}
```

With `n` links saved, one try collides with probability n / 62^7. At one billion links that is about 0.03%, and five failed tries in a row is about 2 × 10^-18. `ErrExhausted` then means that the code space is close to full, not bad luck.

## 16. Notification Flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant S as Shortener
    participant L as LinkStore
    participant C as ClickCounter
    participant F as Flusher goroutine
    participant K as ClickStore
    B->>A: GET /ZiKOg2Q
    A->>S: Resolve("ZiKOg2Q")
    S->>L: Get("ZiKOg2Q")
    L-->>S: Link (Active, no expiry)
    S->>C: Record("ZiKOg2Q")
    Note over C: lock, pending[code]++, unlock
    S-->>A: long URL
    A-->>B: 302 Location: long URL
    F->>C: Flush() on each tick
    Note over C: lock, swap pending for an empty map, unlock
    C->>K: AddClicks(batch)
    alt the store fails
        K-->>C: error
        Note over C: lock, add the batch back, unlock
    else the store accepts
        K-->>C: ok
    end
```

Each redirect tells analytics about one click. The redirect must not wait for analytics, and a failure in analytics must not lose counts in silence. `ClickCounter` does both with one map and one lock:

![Lock scope in ClickCounter](assets/url-shortener-lld/06-click-flush.svg)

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

// Flush writes the pending counts. If the store fails, the counts go back
// into the map, so the next Flush writes them.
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

The map grows with the number of distinct codes clicked in one interval, not with the number of clicks. A link that gets 50,000 clicks in one second is one map entry with the value 50,000. `maxPending` caps the entries, and `Dropped` reports what the cap cost.

`AddClicks` must add a batch completely or not at all. If it can add half a batch and then fail, the merge back counts that half two times. In SQL, one transaction for the batch keeps that promise.

**Why not a channel to the flusher?** A channel send costs about as much as the lock. Also, the consumer cannot take from the channel while it writes a batch. At 100,000 clicks/s, a 50 ms store write lets 5,000 clicks arrive. A channel with fewer than 5,000 slots fills, and clicks drop. The map takes them in place, because they add to entries that already exist.

**Why not one store write for each click?** It adds a write to every redirect. The redirect then waits for the store, and the store takes as many writes as there are clicks. A flush each second turns 100,000 writes into one batch with at most one row for each code.

`BenchmarkRecord` on an Apple M1 Pro: about 21 ns for each `Record` on one goroutine. With 8 goroutines that do nothing but `Record` on one lock, about 140 ns, which is still 7 million clicks/s.

## 17. Concurrency Model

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

Shared state and its guard:

| State | Writers | Readers | Guard |
|---|---|---|---|
| A link row | `Insert` once; `Update` for status | `Get` | `MemoryStore.mu`; a primary key and a row lock in SQL |
| `CounterGenerator.next`, `end` | `Next` | `Next` | `CounterGenerator.mu`, held during `Reserve` |
| The sequence | `Reserve` from every instance | none | the store: one atomic update on one row |
| `ClickCounter.pending` | `Record`; `Flush` swaps and merges back | `Flush` | `ClickCounter.mu` |
| `ClickCounter.dropped` | `Record`, `Flush` | `Dropped` | `atomic.Int64` |
| `Shortener` fields | `New`, once | every call | immutable after `New` |

`Shortener` itself needs no lock, because each shared value lives in a component with its own guard. No method holds two of these locks at the same time, so there is no lock order to break.

**Ownership invariant:** a code is written by exactly one successful `LinkStore.Insert`; after that, only `LinkStore.Update` writes the row, and it changes only `Status`.

## 18. Key Design Decisions and Rejected Alternatives

### Uniqueness lives in the store's insert

**Chosen:** `LinkStore.Insert` checks and writes in one atomic step; generators only propose codes.

**Rejected: check, then insert.** Two requests both see the code free, and the second write replaces the first link.

**Rejected: a mutex in `Shortener`.** It works for one process. A second instance has its own mutex, and the race comes back.

### Counter blocks by default, random codes on request

**Chosen:** `CounterGenerator` with blocks of 1000 and `scramble`; `RandomGenerator` where codes must not be guessed.

**Rejected: a hash of the long URL.** One URL from two users gets one code, and different URLs collide after about 2.2 million links.

**Rejected: one sequence call for each create.** Every create in every instance waits on one row.

### A code is never reused

**Chosen:** `Delete` sets `Deleted` and keeps the row; `Insert` treats it as taken.

**Rejected: free the code on delete or expiry.** Old emails, QR codes and flyers then open content that a different person chose.

### Expiry is computed on read

**Chosen:** `Link.StatusAt(now)` returns Expired when `now ≥ ExpiresAt`; `Resolve` calls it every time.

**Rejected: a timer for each link.** Millions of timers live in memory, and a restart loses them.

**Rejected: a sweeper job as the only check.** A link stays live from its expiry until the next sweep. A sweeper can still archive old rows, but the row must stay as a tombstone.

### HTTP 302 for the redirect

**Chosen:** 302 with `Cache-Control: private, max-age=0`.

**Rejected: 301.** The browser caches it, so later clicks are not counted, and a `Delete` or `Disable` never reaches that browser.

### Status changes run inside `LinkStore.Update`

**Chosen:** `Update(code, fn)` runs the status rule against the current row, as one atomic read-modify-write.

**Rejected: `Get`, change, then `Put`.** An admin reads Active, the owner deletes, and the admin writes Disabled over Deleted. A later `Restore` brings a deleted link back.

### Clicks are counted in memory and flushed in batches

**Chosen:** `ClickCounter`: one map update under a lock for each click, and a flush each tick outside the lock.

**Rejected: a store write for each click.** Every redirect waits for the store, and the store takes one write for each click.

**Rejected: a channel to a consumer goroutine.** The consumer takes nothing from the channel during a slow flush, so the channel fills and clicks drop.

## 19. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| 100 requests ask for the same alias at the same moment | `Insert` checks and writes under one lock. One wins and 99 get 409. `TestConcurrentAliasOneWinner` checks it. |
| An alias equals a future generated code | `Insert` returns `ErrCodeTaken`, and `Create` takes the next id (Case 3). `TestGeneratedCodeSkipsAnAlias` checks it. |
| Two instances create links at the same moment | Each instance owns its blocks. `TestTwoInstancesNeverShareACode` makes 8000 codes with no repeat. |
| An instance crashes in the middle of a block | The unused ids are lost. A gap is harmless; `Reserve` never hands out a range two times. |
| The sequence store is down | `Next` fails only when its block is used up. Creates then get 500; redirects do not change. |
| The counter reaches 62^7 | `Next` returns `ErrExhausted` (503) and never wraps. At 100 million links a year this takes 35,000 years. |
| `RandomGenerator` repeats a code | `Insert` rejects it, and `Create` tries again, up to `MaxRetries`. |
| The long URL is `javascript:alert(1)` | `normalizeURL` accepts only `http` and `https`. The request gets 400. |
| The long URL is `https://bank.example@evil.example` | `normalizeURL` rejects any user info, because it hides the real host. |
| The long URL is another short URL on `s.example` | Rejected. A chain of short links can loop. |
| The alias is `admin` or `links` | `checkAlias` rejects paths that the server uses, so a link cannot cover a route. |
| The aliases `Go-Tips` and `go-tips` | Codes are case-sensitive, so these are two links. Lower-case aliases are an extension. |
| A link reaches its `ExpiresAt` | `StatusAt` returns Expired and `Resolve` returns 410. Nothing writes to the row. |
| A disabled link is restored after its expiry | The stored status is Active; readers see Expired and get 410. |
| The owner deletes while an admin disables | `Update` runs each change against the current row, so Deleted stays final. `TestDeleteAndDisableRace` runs it 200 times. |
| An anonymous caller deletes an anonymous link | `Delete` needs a non-empty caller equal to `Owner`, so it returns 403. An admin can still `Disable` the link. |
| A user deletes an alias, then asks for it again | `Insert` sees the tombstone and `Create` returns 409. |
| The click store is down | `Flush` puts the batch back into the map, and the next tick tries again. Redirects do not notice. |
| A burst of clicks on many new codes | `maxPending` caps the map. Extra codes drop, and `Dropped` counts them. |
| The process exits | `ClickCounter.Close` runs the last flush. A crash loses at most one flush interval of clicks. |
| A chat app fetches the link to show a preview | That fetch is a click. Analytics filters known preview user agents; the redirect path stays the same. |
| A browser cached an old redirect | It cannot: `API.redirect` sends 302 with `Cache-Control: private, max-age=0`. |

## 20. Extension Points

| Extension | What changes |
|---|---|
| A cache in front of the store | A `CachedStore` that wraps a `LinkStore`. Its TTL limits how long another instance redirects a deleted link. `Shortener` does not change. |
| One code for each (owner, long URL) | A new `LinkIndex` lookup in `Create` before `Generator.Next`, with a unique key on (owner, long URL). |
| Custom domains | `Link` gets a `Domain` field, and the `LinkStore` key becomes (domain, code). `Config.BaseURL` becomes a lookup. |
| Change the long URL of a link | A new `Shortener.Retarget` that calls `LinkStore.Update` and keeps the old value in a history table. It changes invariant 1, so allow it only on request. |
| Malware and phishing scan | A `URLChecker` interface that `Create` calls before `Insert`, and a background job that calls `Shortener.Disable`. |
| Rich analytics (time, referrer, country) | `ClickRecorder.Record` takes a `Click` value, and `ClickStore` receives events. `Resolve` changes one line. |
| Rate limits on creates for each owner | A limiter in front of `Shortener.Create`; see the rate limiter LLD. |
| More click throughput on many cores | A `StripedClickCounter` with 16 `ClickCounter` stripes, picked by a hash of the code. It implements `ClickRecorder`. |
| Codes that cannot be guessed | Wire `RandomGenerator` as the `Generator`. `Create` and `LinkStore` do not change. |
| Longer codes when the space fills | Raise `CodeLen` for new codes. Old codes keep their length and still resolve, because `LinkStore` keys on the whole string. |

## 21. Staff-Level Summary

```text
HTTP      API ──► Shortener                              Adapter: status codes stay out of the domain
                     │
CREATE               ├─► normalizeURL, checkAlias        reject before any write
                     ├─► Generator.Next                  Strategy: CounterGenerator or RandomGenerator
                     │       └─► BlockSource.Reserve     Hi/Lo: one store call for each 1000 ids
                     └─► LinkStore.Insert                Repository: insert-if-absent decides uniqueness

RESOLVE   Shortener ──► LinkStore.Get ──► StatusAt(now)  Expired is computed on read, never stored
                     └─► ClickCounter.Record             Write-behind: one map update, no I/O
                              └─► Flush ──► ClickStore   one batch for each tick; merge back on failure

STATUS    Delete, Disable, Restore ──► LinkStore.Update  atomic for one code; Deleted is a tombstone
```

### Invariants

1. **One code, one long URL, for life.** A code gets its long URL from one successful `Insert`; the long URL never changes, and the code is never reused.
2. **Uniqueness in one place.** Only `LinkStore.Insert` decides whether a code is free; generators only propose codes.
3. **No repeated ids.** Each id comes from exactly one reserved block, and the counter stops at 62^7 instead of a wrap.
4. **No redirect for a dead link.** `Resolve` checks `StatusAt(now)` on every call, so an expired, disabled or deleted link never gets a 302.
5. **Deleted is final.** No status change leaves Deleted, because every change runs inside `LinkStore.Update` against the current row.
6. **No store write on a redirect.** `Resolve` does one store read and one map update; click I/O runs on the flusher goroutine.
7. **No silent click loss.** A failed flush keeps its counts, and a click dropped at `maxPending` is counted.

### Sources

- [RFC 9110, sections 15.4.2, 15.4.3 and 15.5.11](https://www.rfc-editor.org/rfc/rfc9110#section-15.4.2): 301 is heuristically cacheable, 302 is not, and 410 means the resource is gone for good.
- [Vlad Mihalcea: The hi/lo algorithm](https://vladmihalcea.com/the-hilo-algorithm/): one sequence call reserves a range of ids.
- [Birthday problem](https://en.wikipedia.org/wiki/Birthday_problem): the collision estimate for hashed or random codes.
- [PostgreSQL `INSERT ... ON CONFLICT`](https://www.postgresql.org/docs/current/sql-insert.html): the atomic insert-if-absent behind `LinkStore.Insert`.
- [Go `crypto/rand.Int`](https://pkg.go.dev/crypto/rand#Int) and [`math/bits`](https://pkg.go.dev/math/bits): the uniform random code and the 128-bit product in `scramble`.

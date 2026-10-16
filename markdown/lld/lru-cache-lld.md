# LRU Cache LLD

## 1. Interview Positioning

- Speed: how do `Get`, `Put` and the eviction each run in O(1)?
- Change: the interviewer asks for LFU. What in your code changes?
- Input: a static script and the console send commands. How many parsers does the program have?
- Typos: a person types a bad command. Does the session end?
- Locks: `Get` only reads. Can it take a read lock?
- Follow-up: in LFU, a full cache gets a new key. Which key leaves?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design an in-memory cache with a fixed capacity. `get(key)` returns the value and `put(key, value)` stores it, both in O(1). When the cache is full, `put` evicts the least recently used key. A runner reads commands from a static script and from the console, and prints a result for each. Follow-up: change the eviction policy to least frequently used (LFU) with the fewest changes.

The design is an in-process cache library and a small command-line program. The library holds the cache and two eviction policies; `Runner` reads commands, runs them on the cache, and prints one result line for each. A distributed cache, persistence and TTL are out of scope.

![Cache and LRU after PUT a 1, PUT b 2, PUT c 3, GET a](assets/lru-cache-lld/01-cache-and-lru.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Get` | Return the value of a key. A hit is an access, so it changes the recency order. | Yes |
| `Put` | Store a value. If the key is new and the cache is full, evict the victim first. | Yes |
| `Delete` | Remove a key from the cache and from the policy. | Yes |
| `Len` | Return the number of keys. | No |
| `Runner.Run` | Read commands from the static script or the console until EOF or `EXIT`, and print a result line for each. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Capacity | The most keys the cache holds. `New` fixes it, and it is at least 1. |
| Access | A `Get` that finds its key, or a `Put` on a key that is already in the cache. |
| Recency order | The keys sorted by their last access, newest first. |
| Eviction policy | The `EvictionPolicy` value that tracks keys and chooses the victim. |
| Victim | The key that the policy chooses to leave a full cache. |
| Sentinel | A list node with no key: `head` at the front, `tail` at the back. |
| Frequency | The number of accesses to a key since it entered the cache. `Add` counts as 1. |
| Bucket | The keys with one frequency, held in one `LRU`. |
| `minFreq` | The lowest frequency that has a bucket. 0 means unknown. |
| Static script | Commands fixed before the run: `DemoScript`, a constant in the binary. |
| Console | Commands that arrive on standard input while the program runs: a person who types, a pipe, or a file. |
| Command | One parsed input line: an `Op`, a key and a value. |
| Result line | The one line of output that `Runner` prints for each command. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Is capacity a count of keys or of bytes? | Keys: `Put` evicts one key when `len(items) == capacity`. Layer 1. |
| Must the rule be easy to change? | Yes, the follow-up asks for LFU. The rule lives behind `EvictionPolicy`. Layer 2. |
| Is `Put` on a key in the cache an access? | Yes, and the size does not change, so nothing is evicted. Layer 2. |
| Where does the static script come from? | `DemoScript`, a constant in the binary. Both inputs go through one parser. Layer 3. |
| What happens on a bad line? | `Runner` prints `ERROR: <reason>` and reads the next line. Layer 4. |
| Do several goroutines use one cache? | Yes. One mutex in `Cache` covers the map and the policy together. Layer 5. |
| LFU: which key leaves on a tie? | The least recently used key among those with the lowest frequency, as in LeetCode 460. Layer 6. |
| What does `Get` return for a key that is not in the cache? | `(zero value, false)`; `Runner` prints `NOT FOUND`. LeetCode's -1 fails when -1 is a real value. |
| What is the command format? | One command on each line: `PUT key value`, `GET key`, `DELETE key`, `SIZE`, `EXIT`. A `#` starts a comment. |

**Assumptions:** capacity counts keys; one process; keys are `comparable` and values are any type; `Runner` uses string keys and values, each one word; the defaults are `-policy lru` and `-capacity 2`.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| O(1) get and put | A cache with one million keys gets a `Get` hit. | Two map lookups and six pointer writes. No step scans the keys. |
| Evict the least recent key | Capacity 2: `PUT a 1`, `PUT b 2`, `GET a`, `PUT c 3`. | `OK, evicted b`. The `GET` made `a` recent, so `a` stays. |
| A policy apart from the cache | The interviewer asks for LFU. | Only `lfu.go` and one line of `policy.go` are new. |
| Replace without eviction | Capacity 2 and full. `PUT a 9` on a key in the cache. | `OK`. The size stays 2, and `GET a` prints `9`. |
| One input path | `lrucache -demo`, and a person who types the same lines. | The same result lines. |
| Bad input line | A person types `FETCH x`, then `PUT y`. | `ERROR: unknown command "FETCH"`, then `ERROR: PUT takes 2 argument(s), got 1`. The session goes on. |
| Concurrent use | 8 goroutines run 5,000 random `Put`, `Get` and `Delete` calls each. | No data race under `-race`. The map and the policy hold the same keys at the end. |
| LFU follow-up | `lrucache -demo -policy lfu` | `PUT c 3` prints `OK, evicted b`, not `evicted a`. |
| LFU tie | Capacity 2: `PUT a 1`, `PUT b 2`, `GET b`, `GET a`, `PUT c 3`. | Both keys are at frequency 2. `b` reached 2 first, so `b` is evicted. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: O(1) Get, Put and Evict

**Requirement:** a cache with one million keys is full and gets a new key. The least recently used key leaves, and `Get` and `Put` stay O(1).

**First attempt: a map with a last-access time on each key.**

```text
items: a{t=1} b{t=5} c{t=3} ... one million keys
Put(new key) when full: read every t to find the smallest
cost: one million reads for one Put
```

**Fails because:** each eviction is O(n), and a full cache evicts on every new key. That breaks O(1) get and put. A slice in recency order fails too: a `Get` hit moves its key to the front, which copies O(n) elements. A singly linked list fails because an unlink needs the node before, and only a scan finds it.

**Invariant (safety):** the list holds exactly the keys of `nodes`, in recency order, and `tail.prev` is the least recent key.

**Smallest change:** `LRU`, a map from key to `node` and a doubly linked list between two sentinels. The map finds a node; `prev` lets a node unlink itself; `tail.prev` is the victim. `pushFront` and `unlink` are the only code that writes list pointers:

:: tab Generic
```go
// Access moves a key to the front.
func (l *LRU[K]) Access(key K) {
	n := l.nodes[key]
	l.unlink(n)
	l.pushFront(n)
}

// Evict removes and returns the least recent key.
func (l *LRU[K]) Evict() (K, bool) {
	key, ok := l.Oldest() // tail.prev.key
	if ok {
		l.Remove(key)
	}
	return key, ok
}

func (l *LRU[K]) pushFront(n *node[K]) {
	n.prev = &l.head
	n.next = l.head.next
	l.head.next.prev = n
	l.head.next = n
}

func (l *LRU[K]) unlink(n *node[K]) {
	n.prev.next = n.next
	n.next.prev = n.prev
}
```

:: tab Non-generic
```go
// Access moves a key to the front.
func (l *LRU) Access(key string) {
	n := l.nodes[key]
	l.unlink(n)
	l.pushFront(n)
}

// Evict removes and returns the least recent key.
func (l *LRU) Evict() (string, bool) {
	key, ok := l.Oldest() // tail.prev.key
	if ok {
		l.Remove(key)
	}
	return key, ok
}

func (l *LRU) pushFront(n *node) {
	n.prev = &l.head
	n.next = l.head.next
	l.head.next.prev = n
	l.head.next = n
}

func (l *LRU) unlink(n *node) {
	n.prev.next = n.next
	n.next.prev = n.prev
}
```

The sentinels give every real node a node on each side, so `pushFront` and `unlink` have no nil branch, and a list of one key needs no special code. `Add` makes a node, stores it in `nodes`, and calls `pushFront`; `Remove` calls `unlink` and deletes the map entry.

![LRU.Access(b): unlink b, then push it after head](assets/lru-cache-lld/03-access-pointer-walk.svg)

In the figure, `Access(b)` unlinks b with two writes and pushes it after `head` with four. No step searches the list.

### Your turn

The list is `head ⇄ b ⇄ a ⇄ tail`. `GET a` hits. Which pointers change?

<details><summary>Answer</summary>unlink(a): b.next = tail, tail.prev = b. pushFront(a): a.prev = head, a.next = b, b.prev = a, head.next = a. Six writes, no search; the list becomes head ⇄ a ⇄ b ⇄ tail.</details>

> [!IMPORTANT]
> **P1. Pair a map with a doubly linked list: the map finds an item, and the list keeps the order.** Holds when each access moves one known item, and the victim is always at one end.

## 7. Layer 2: The Policy Apart From the Cache

**Requirement:** the interviewer asks for LFU. Only `lfu.go` and one line of `policy.go` are new; `Cache`, `Get`, `Put` and `Delete` do not change.

**First attempt: the LRU order inside `Cache`, as in LeetCode 146.**

```text
type Cache struct { items map[K]*node; head, tail node }
Get   find the node, move it to the front
Put   replace, or evict tail.prev and push a new node
"now LFU"   Get, Put and Delete all change; the list code is copied
```

**Fails because:** the order rule and the storage are one type, so each new rule edits `Get`, `Put` and `Delete`, which breaks A policy apart from the cache.

**Invariant (safety):** after every public call, `Cache.items` and the policy hold exactly the same keys, and `Cache` never reads the order.

**Smallest change:** the strategy `EvictionPolicy`, which sees keys only, and a `Cache` that stores the values and calls the four policy methods. `Put` checks for the key first, so a replace never evicts, and evicts before it adds (Layer 6 needs this order):

:: tab Generic
```go
// Put stores value under key. When the cache was full, it returns the evicted key and true.
func (c *Cache[K, V]) Put(key K, value V) (evicted K, ok bool) {
	c.mu.Lock() // Layer 5
	defer c.mu.Unlock()
	if _, found := c.items[key]; found { // replace: the size does not change
		c.items[key] = value
		c.policy.Access(key)
		return evicted, false
	}
	if len(c.items) == c.capacity { // evict first, then add
		if evicted, ok = c.policy.Evict(); ok {
			delete(c.items, evicted)
		}
	}
	c.items[key] = value
	c.policy.Add(key)
	return evicted, ok
}
```

:: tab Non-generic
```go
// Put stores value under key. When the cache was full, it returns the evicted key and true.
func (c *Cache) Put(key, value string) (evicted string, ok bool) {
	c.mu.Lock() // Layer 5
	defer c.mu.Unlock()
	if _, found := c.items[key]; found { // replace: the size does not change
		c.items[key] = value
		c.policy.Access(key)
		return "", false
	}
	if len(c.items) == c.capacity { // evict first, then add
		if evicted, ok = c.policy.Evict(); ok {
			delete(c.items, evicted)
		}
	}
	c.items[key] = value
	c.policy.Add(key)
	return evicted, ok
}
```

`Get` calls `Access` only on a hit, so a miss changes nothing. The cost of the split is a second map: a `Get` hit does two hash lookups instead of one. `NewPolicy` turns the name from `-policy` into an `EvictionPolicy`, so a new rule adds one case.

### Your turn

Capacity 2, full with `a` and `b`. `PUT a 9`. What happens if `Put` checks `len == capacity` before it checks for the key?

<details><summary>Answer</summary>It evicts a key for no reason: the cache is full, so it evicts b (or a itself), although a replace does not change the size. With the presence check first, Put replaces the value, calls Access, and evicts nothing.</details>

> [!IMPORTANT]
> **P2. Keep the rule that chooses apart from the storage that it chooses from.** Holds when the rule is likely to change, and it needs only the keys, not the values.

## 8. Layer 3: One Input Path

**Requirement:** `lrucache -demo` runs the static script, and a person who types the same lines at the console gets the same result lines.

**First attempt: the demo calls `cache.Put` and `cache.Get` directly in `main`.**

```text
demo      main: cache.Put("a","1"); print "OK"
console   Runner: Parse("PUT a 1"); exec; print the result
change    exec now prints "OK, evicted a"; the demo still prints "OK"
```

**Fails because:** the demo tests neither the parser nor the result format, and the two inputs can print different results for one command. That breaks One input path.

**Invariant (safety):** the static script and the console go through the same `Parse` and `Run`.

**Smallest change:** both inputs are an `io.Reader`: `StaticScript` is `strings.NewReader(DemoScript)`, and `Console` is `os.Stdin`. `Runner.Run` reads lines from any `Reader`, and `Parse` turns each line into a `Command`:

![The static script and the console through one Runner](assets/lru-cache-lld/02-input-flow.svg)

```go
func (r *Runner) Run(in io.Reader) error {
	sc := bufio.NewScanner(in)
	for sc.Scan() {
		line := sc.Text()
		if i := strings.IndexByte(line, '#'); i >= 0 {
			line = line[:i] // a comment runs to the end of the line
		}
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		if r.Echo {
			fmt.Fprintf(r.out, "> %s\n", line)
		}
		cmd, err := Parse(line)
		if err != nil {
			fmt.Fprintf(r.out, "ERROR: %v\n", err) // Layer 4
			continue
		}
		if cmd.Op == OpExit {
			return nil
		}
		fmt.Fprintln(r.out, r.exec(cmd))
	}
	return sc.Err()
}
```

`Parse` checks each command word against a `grammar` table of words and argument counts, so a new command adds one `Op`, one row and one case in `exec`. `main` chooses the `Reader`: `Console` by default, `StaticScript` with `-demo`; `Echo` is on unless a person types at a terminal.

> [!IMPORTANT]
> **P3. Feed every input source through one parser.** Holds when the sources carry the same commands, and the parser is part of what you must test.

## 9. Layer 4: A Bad Line

**Requirement:** a person types `FETCH x`, then `PUT y`. Each line prints an error, and the session goes on.

**First attempt: stop the run at the first bad line.**

```text
PUT a 1     OK
FETCH x     error: unknown command; Run returns
            the session ends; the cache contents are lost
```

**Fails because:** one typo ends an interactive session, which breaks Bad input line. A run that skips a bad line with no output fails too: the person cannot tell a typo from a slow program.

**Invariant (safety):** a bad line prints exactly one `ERROR` result line and never ends the run; only a read error ends `Run`.

**Smallest change:** `Run` writes `ERROR: <reason>` and reads the next line (the `continue` in the Layer 3 code). `Run` returns an error only when the read fails, for example on a line longer than 64 KB (`bufio.ErrTooLong`).

| Input line | Result line |
|---|---|
| `PUT a 1` | `OK`, or `OK, evicted <key>` when the cache was full |
| `GET a` | the value, or `NOT FOUND` |
| `DELETE a` | `DELETED`, or `NOT FOUND` |
| `SIZE` | the number of keys |
| `FETCH a` | `ERROR: unknown command "FETCH"` |
| `PUT a` | `ERROR: PUT takes 2 argument(s), got 1` |
| a blank line, or `# a note` | none |

> [!IMPORTANT]
> **P4. At an interactive edge, report a bad input and go on.** Holds when the input comes from a person, and the state of the session is worth more than one line.

## 10. Layer 5: Concurrent Use

**Requirement:** 8 goroutines run 5,000 random `Put`, `Get` and `Delete` calls each. No data race, and the map and the policy hold the same keys at the end.

**First attempt: a `sync.RWMutex`, with `RLock` in `Get` because `Get` only reads.**

```text
G1   Get(a): RLock; hit; LRU.Access(a): head.next = a
G2   Get(b): RLock; hit; LRU.Access(b): head.next = b
     both write head.next under a read lock
```

**Fails because:** a `Get` hit writes the recency order, so two readers race on the list. The race detector reports it; without `-race`, the list can lose a node. That breaks Concurrent use.

**Invariant (safety):** only the goroutine that holds `Cache.mu` writes `Cache.items` or the policy, and each method changes both or neither before it unlocks.

**Smallest change:** one `sync.Mutex` in `Cache` that every method takes, shown in `Put` above. `LRU` and `LFU` have no lock of their own: only `Cache` calls them, and always under `Cache.mu`. A lock inside each policy would let the map and the order change under two locks, and a reader could see a key in one and not in the other.

> [!IMPORTANT]
> **P5. A read that changes order is a write: guard it with the same lock as the writes.** Holds when an access updates shared state, such as a recency list.

## 11. Layer 6: LFU (optional)

**Requirement:** `lrucache -demo -policy lfu`: at `PUT c 3`, LFU evicts `b`, the key with the lowest frequency. On a tie, the least recent key at that frequency leaves.

**First attempt: `Put` adds the new key, then evicts.**

```text
capacity 2, full: a:2, b:2               PUT c 3
add c        c:1, minFreq = 1
evict        the only key at frequency 1 is c
print        "OK, evicted c": the new key leaves at once
```

**Fails because:** the new key always has the lowest frequency, so LFU evicts it, which breaks LFU follow-up. LRU hides the bug, because the new key is at the front and the victim is still `tail.prev`.

**Invariant (safety):** `Put` evicts before it adds, so the victim always comes from the keys that were there, and `len(items)` never passes `capacity`.

**Smallest change:** the new type `LFU`, with `freq` for each key, one `LRU` bucket for each frequency, and `minFreq`, plus one case in `NewPolicy`. A bucket is an `LRU`, so its oldest key breaks a tie, and LFU writes no list pointers:

![LFU buckets: PUT a b c d, GET a a b, then GET c and GET d](assets/lru-cache-lld/04-lfu-buckets.svg)

:: tab Generic
```go
func (f *LFU[K]) Access(key K) {
	n := f.freq[key]
	f.take(key, n) // remove from bucket n; drop the bucket when empty
	if f.minFreq == n && f.buckets[n] == nil {
		f.minFreq = n + 1 // no key is below n, and this key is now at n+1
	}
	f.freq[key] = n + 1
	f.bucket(n + 1).Add(key)
}

func (f *LFU[K]) Remove(key K) {
	n := f.freq[key]
	delete(f.freq, key)
	f.take(key, n)
	if f.minFreq == n && f.buckets[n] == nil {
		f.minFreq = 0 // unknown: the next lowest frequency can be anything above n
	}
}

func (f *LFU[K]) Evict() (K, bool) {
	if f.minFreq == 0 {
		f.minFreq = f.lowest() // a scan; Cache.Put never reaches it
	}
	b, ok := f.buckets[f.minFreq]
	if !ok {
		var zero K
		return zero, false
	}
	key, _ := b.Oldest() // the least recent key among the least frequent
	f.Remove(key)
	return key, true
}
```

:: tab Non-generic
```go
func (f *LFU) Access(key string) {
	n := f.freq[key]
	f.take(key, n) // remove from bucket n; drop the bucket when empty
	if f.minFreq == n && f.buckets[n] == nil {
		f.minFreq = n + 1 // no key is below n, and this key is now at n+1
	}
	f.freq[key] = n + 1
	f.bucket(n + 1).Add(key)
}

func (f *LFU) Remove(key string) {
	n := f.freq[key]
	delete(f.freq, key)
	f.take(key, n)
	if f.minFreq == n && f.buckets[n] == nil {
		f.minFreq = 0 // unknown: the next lowest frequency can be anything above n
	}
}

func (f *LFU) Evict() (string, bool) {
	if f.minFreq == 0 {
		f.minFreq = f.lowest() // a scan; Cache.Put never reaches it
	}
	b, ok := f.buckets[f.minFreq]
	if !ok {
		return "", false
	}
	key, _ := b.Oldest() // the least recent key among the least frequent
	f.Remove(key)
	return key, true
}
```

`Add` sets `freq[k] = 1`, adds the key to bucket 1, and sets `minFreq = 1`. A `Delete` can empty the `minFreq` bucket, and the next minimum can be any number above it, so `Remove` sets `minFreq = 0`. `Cache` never calls `Evict` while it is 0: after a `Remove` or an `Evict` the cache holds fewer than `capacity` keys, so an `Add` runs before the next `Evict` and sets `minFreq = 1`. `lowest()` covers any other caller, such as a shrink.

### Your turn

Capacity 2: `PUT a 1`, `PUT b 2`, `GET b`, `GET a`, `PUT c 3`. Which key does LFU evict?

<details><summary>Answer</summary>b. Both keys are at frequency 2, so the bucket for 2 decides by recency: b reached 2 first (GET b came before GET a), so b is its oldest key and leaves.</details>

> [!CAUTION]
> Plain LFU keeps an old hot key for ever, and each new key starts at frequency 1, so it is the first victim. Production caches decay the counts with age, or use a frequency sketch such as W-TinyLFU in Caffeine.

> [!IMPORTANT]
> **P6. Evict before you add, so that the victim comes from the items that were there.** Holds when a new item can rank lowest under the rule, as a new key does in LFU.

## 12. How We Derive the Entities

**Nouns:** cache, capacity, key, value, eviction policy, LRU, runner, command, static script, console, result, LFU; from the requirements: node, reader.

| Noun | Becomes | Reason |
|---|---|---|
| Cache | Entity → `Cache` | Layers 2 and 5: holds the values and the capacity, and owns the lock. |
| Eviction policy | Interface → `EvictionPolicy` | Layer 2: a strategy that chooses the victim. Without it, LFU edits `Get`, `Put` and `Delete`. |
| LRU | Implementation → `LRU` | Layer 1: implements `EvictionPolicy` with a map and a doubly linked list. |
| LFU | Implementation → `LFU` | Layer 6: implements `EvictionPolicy` with one `LRU` bucket for each frequency. |
| Node | Entity → `node` | Layer 1: one key in the list. Each access changes its pointers. |
| Runner | Entity → `Runner` | Layers 3 and 4: reads lines, runs each command, writes the result line. |
| Command | Value Object → `Command` | Layer 3: one parsed line. Nothing changes it after `Parse`. |
| Reader | Interface → `Reader` | Layer 3: the port that `Runner.Run` reads lines from. In Go it is `io.Reader`. |
| Static script | Implementation → `StaticScript` | Implements `Reader`: `strings.NewReader(DemoScript)`. |
| Console | Implementation → `Console` | Implements `Reader`: `os.Stdin`. |
| Key | Attribute → `Cache.items` | The map key, with the type parameter `K comparable`. |
| Value | Attribute → `Cache.items` | The map value, with the type parameter `V`. Only `Cache` stores values. |
| Capacity | Attribute → `Cache.capacity` | A number that `New` fixes. |
| Result | Attribute → `Runner.out` | One line for each command, written to an `io.Writer`. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Cache           holds values up to the capacity; asks the policy for a victim when full; one lock
EvictionPolicy  tracks keys and chooses the victim; never sees a value
LRU             keeps keys in recency order; evicts the least recent key
LFU             one LRU bucket for each frequency, and minFreq; evicts the oldest key of the lowest bucket
node            one key in the LRU list, with prev and next pointers
Runner          reads lines from a Reader, runs each command, writes one result line
Command         one parsed input line: an Op, a key and a value
Reader          io.Reader: the port that Runner.Run reads lines from
StaticScript    strings.NewReader(DemoScript): the commands fixed in the binary
Console         os.Stdin: a person who types, a pipe, or a file
```

## 13. Core Types

The full code, with a test for each example in this note, is in [labs/lld/lru-cache](../../labs/lld/lru-cache/). Run the tests with `go test -race ./...` and the program with `go run ./cmd/lrucache -demo`. Each code block with type parameters has two tabs: Generic is the code that the program runs, and Non-generic is the same code with `string` keys and values, in `nongeneric/`.

### Primitives and Enums

```go
// Op is the operation of one input line.
type Op int

const (
	OpPut Op = iota + 1
	OpGet
	OpDelete
	OpSize
	OpExit
)

var (
	ErrCapacity      = errors.New("capacity must be at least 1")
	ErrNoPolicy      = errors.New("policy must not be nil")
	ErrUnknownPolicy = errors.New("unknown policy")
)
```

### Value Types

```go
// Command is one parsed input line. It is a value: nothing changes it after Parse.
type Command struct {
	Op    Op
	Key   string
	Value string
}
```

### Interfaces

:: tab Generic
```go
// EvictionPolicy is called by Cache; implemented by LRU and LFU.
// It tracks keys only, never values, and chooses the key that leaves a full cache.
// Cache calls Add only for a new key, and Access and Remove only for a key it holds.
type EvictionPolicy[K comparable] interface {
	Add(key K)        // a new key entered the cache
	Access(key K)     // Get found the key, or Put replaced its value
	Remove(key K)     // Delete took the key out
	Evict() (K, bool) // choose a victim, forget it, return it; false when empty
}
```

:: tab Non-generic
```go
// EvictionPolicy is called by Cache; implemented by LRU and LFU.
// It tracks keys only, never values, and chooses the key that leaves a full cache.
// Cache calls Add only for a new key, and Access and Remove only for a key it holds.
type EvictionPolicy interface {
	Add(key string)        // a new key entered the cache
	Access(key string)     // Get found the key, or Put replaced its value
	Remove(key string)     // Delete took the key out
	Evict() (string, bool) // choose a victim, forget it, return it; false when empty
}
```

```go
// Reader is called by Runner; implemented by StaticScript and Console.
// It is io.Reader from the standard library.
type Reader interface {
	Read(p []byte) (n int, err error)
}

var StaticScript Reader = strings.NewReader(DemoScript) // flag -demo
var Console Reader = os.Stdin                           // no flag
```

### Entities

:: tab Generic
```go
// Cache holds up to capacity key-value pairs. Cache is safe for concurrent use.
type Cache[K comparable, V any] struct {
	mu       sync.Mutex
	capacity int
	items    map[K]V
	policy   EvictionPolicy[K]
}

// LRU orders keys by their last access and evicts the key with the oldest one.
type LRU[K comparable] struct {
	nodes map[K]*node[K]
	head  node[K] // sentinel: head.next is the most recent key
	tail  node[K] // sentinel: tail.prev is the least recent key
}

// node is one key in the recency list.
type node[K comparable] struct {
	key        K
	prev, next *node[K]
}

// LFU is the follow-up (Layer 6) and the only new type it adds.
type LFU[K comparable] struct {
	freq    map[K]int       // accesses of each key since it entered; Add counts as 1
	buckets map[int]*LRU[K] // frequency -> the keys with that frequency
	minFreq int             // lowest frequency in buckets; 0 means unknown
}
```

:: tab Non-generic
```go
// Cache holds up to capacity key-value pairs. Cache is safe for concurrent use.
type Cache struct {
	mu       sync.Mutex
	capacity int
	items    map[string]string
	policy   EvictionPolicy
}

// LRU orders keys by their last access and evicts the key with the oldest one.
type LRU struct {
	nodes map[string]*node
	head  node // sentinel: head.next is the most recent key
	tail  node // sentinel: tail.prev is the least recent key
}

// node is one key in the recency list.
type node struct {
	key        string
	prev, next *node
}

// LFU is the follow-up (Layer 6) and the only new type it adds.
type LFU struct {
	freq    map[string]int // accesses of each key since it entered; Add counts as 1
	buckets map[int]*LRU   // frequency -> the keys with that frequency
	minFreq int            // lowest frequency in buckets; 0 means unknown
}
```

```go
// Runner reads commands from any io.Reader, runs each one on the cache, and
// writes one result line for each.
type Runner struct {
	cache *Cache[string, string]
	out   io.Writer
	Echo  bool // write "> line" before each result, for a script or a pipe
}
```

## 14. Entity and Communication Diagram

```mermaid
classDiagram
    direction TB
    %% ── Interfaces ──
    class EvictionPolicy~K~ {
        <<interface>>
        +Add(key K) void
        +Access(key K) void
        +Remove(key K) void
        +Evict() (K, bool)
    }
    class Reader {
        <<interface>>
        +Read(p []byte) (int, error)
    }
    %% ── Concrete classes ──
    class Cache~K,V~ {
        -mu sync.Mutex
        -capacity int
        -items map of K to V
        -policy EvictionPolicy
        +Get(key K) (V, bool)
        +Put(key K, value V) (K, bool)
        +Delete(key K) bool
        +Len() int
    }
    class LRU~K~ {
        -nodes map of K to node
        -head node
        -tail node
        +Add(key K) void
        +Access(key K) void
        +Remove(key K) void
        +Evict() (K, bool)
        +Oldest() (K, bool)
        +Len() int
    }
    class node~K~ {
        -key K
        -prev node
        -next node
    }
    class LFU~K~ {
        -freq map of K to int
        -buckets map of int to LRU
        -minFreq int
        +Add(key K) void
        +Access(key K) void
        +Remove(key K) void
        +Evict() (K, bool)
    }
    class Runner {
        -cache Cache
        -out io.Writer
        +Echo bool
        +Run(in Reader) error
    }
    class StaticScript {
        <<strings.Reader>>
        +Read(p []byte) (int, error)
    }
    class Console {
        <<os.Stdin>>
        +Read(p []byte) (int, error)
    }
    %% ── Value types ──
    class Command {
        +Op Op
        +Key string
        +Value string
    }
    %% ── Realizations ──
    EvictionPolicy <|.. LRU
    EvictionPolicy <|.. LFU
    Reader <|.. StaticScript
    Reader <|.. Console
    %% ── Aggregations and compositions ──
    Runner o-- "1" Cache : injected by NewRunner
    Cache o-- "1" EvictionPolicy : injected by New
    LFU "1" *-- "*" LRU : one bucket for each frequency
    LRU "1" *-- "*" node : list between sentinels
    %% ── Dependencies ──
    Runner ..> Reader : Run reads lines
    Runner ..> Command : Parse makes one for each line
```

## 15. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `EvictionPolicy`, `LRU`, `LFU` | `Cache` asks one question, "which key leaves?", and never knows the rule (Layer 2). |
| Factory | `NewPolicy`, `EvictionPolicy` | The input names a policy as text. One switch turns the name into a policy, so the follow-up adds one case. |
| Value Object | `Command` | Each line becomes a typed value before it runs, so a parse error stops at the input edge (Layer 3). |
| Adapter | `StaticScript`, `Reader` | `strings.NewReader` turns `DemoScript` into a `Reader`, and `os.Stdin` already is one (Layer 3). |

### SOLID in This Design

**Single Responsibility:** `Cache` changes when the storage or lock rules change. `LRU` and `LFU` change when an order rule changes. `Parse` changes with the command format, and `Runner` with the result format.

**Open/Closed:** the LFU follow-up adds `lfu.go` and one `case` in `NewPolicy`. `Cache`, `LRU`, `Parse`, `Runner` and `main` do not change. A FIFO policy is the same: one new type and one case.

**Liskov Substitution:** every `EvictionPolicy` holds exactly the keys that `Cache` gave it through `Add`, minus those that left through `Remove` and `Evict`. `Evict` returns one of those keys, and false only when it holds none.

**Interface Segregation:** `EvictionPolicy` has four methods, and `Cache` calls all four. A `PRINT` command needs the order as a list; put `Keys()` on a separate interface, so a random-eviction policy does not have to fake an order.

**Dependency Inversion:** `Cache` gets its `EvictionPolicy` from `New`. `Runner` gets its cache and writer from `NewRunner`, and its input from `Run`. Only `main` chooses the concrete policy and the `Reader`.

## 16. External Inputs

`DemoScript` is the static script, compiled into the binary, so a run with `-demo` needs no console:

```go
const DemoScript = `
# run with capacity 2
PUT a 1
PUT b 2
GET a
GET a
GET b
PUT c 3    # full: LRU evicts a (least recent), LFU evicts b (lowest frequency)
GET a
GET b
GET c
DELETE c
SIZE
`
```

![DemoScript with capacity 2 under LRU and under LFU](assets/lru-cache-lld/05-same-script-two-policies.svg)

Under LRU, `PUT c 3` prints `OK, evicted a`, `GET a` prints `NOT FOUND`, and `SIZE` prints `1`. Under LFU only the result of `PUT c 3` and of the two `GET` commands after it differ. A file or a pipe also arrives on the console: `go run ./cmd/lrucache -policy lfu < commands.txt`. Standard input is not a terminal then, so `Echo` is on and the output reads like the transcript of the static script.

## 17. Concurrency Model

```text
 caller goroutines (any number)             Runner (one goroutine)
   Get / Put / Delete / Len                   reads a line, calls the cache
              │                                         │
              └───────────────────┬─────────────────────┘
                                  ▼
             Cache.mu.Lock()  ── one sync.Mutex for every method
             ┌──────────────────────────────────────────────┐
             │ items map[K]V          values                │
             │ policy (LRU or LFU)    keys and their order  │
             └──────────────────────────────────────────────┘
             Cache.mu.Unlock() by defer; return the value or the evicted key
```

When one mutex limits throughput, split the keys into N shards by a hash, each shard a `Cache` with capacity / N. Each shard evicts on its own, so the whole cache is close to LRU but not exact.

**Ownership invariant:** only the goroutine that holds `Cache.mu` writes `Cache.items` or the policy, and each method changes both or neither before it unlocks.

## 18. Key Design Decisions and Rejected Alternatives

### The policy tracks keys, and the cache stores values

**Chosen:** `EvictionPolicy[K]` keeps its own map from key to node and never sees a value.

**Rejected: one map to a shared node that holds the value and the list pointers.** It saves one lookup, but the order rule and the storage are one type. Layer 2.

**Rejected: the policy stores the values too.** Each policy then repeats the storage code and the capacity check.

### A map and a doubly linked list

**Chosen:** `LRU` with sentinels.

**Rejected: a last-access time, a slice in order, or a singly linked list.** An eviction scan, a move that copies O(n), or an unlink that needs a scan. Layer 1.

### Evict before add

**Chosen:** `Put` calls `Evict`, then `Add`.

**Rejected: add, then evict.** LFU evicts the new key. Layer 6.

### Each LFU bucket is an LRU

**Chosen:** `buckets map[int]*LRU[K]`. The LFU code writes no list pointers.

**Rejected: a node type with a `freq` field and hand-written bucket lists.** The usual LeetCode 460 answer repeats the list code, a second place for a pointer bug.

**Rejected: a min-heap ordered by frequency, then last access.** Each access costs O(log n).

### One exclusive mutex

**Chosen:** one `sync.Mutex` in `Cache` for every method.

**Rejected: `sync.RWMutex` with `RLock` in `Get`.** `Get` writes the recency order, so two readers race on the list. Layer 5.

## 19. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Capacity 0 or negative | `New` returns `ErrCapacity`. |
| Nil policy | `New` returns `ErrNoPolicy`, so `Put` never calls a nil interface. |
| Unknown policy name | `NewPolicy` returns `ErrUnknownPolicy`; `main` prints it and exits with status 1. |
| Capacity 1 | Each new key evicts the only key. With the sentinels, a list of one key needs no special code. |
| LFU: a key comes back after it left | It starts at frequency 1, because `Remove` deletes it from `freq`. |
| Lower-case command | `Parse` upper-cases only the command word. `put a 1` works, and the key stays `a`. |
| A value with a space or a `#` | Not supported: `PUT k hello world` is an error, and `#` starts a comment. |
| `EXIT` in the middle of a script | `Run` returns at once, and the later lines do not run. |
| Ctrl-D, or the end of a pipe | The scanner reaches EOF, and `Run` returns nil. |

## 20. Extension Points

| Extension | What changes |
|---|---|
| FIFO or random eviction | A new `EvictionPolicy` type and one case in `NewPolicy`. FIFO's `Access` does nothing. |
| LFU with counts that decay, or W-TinyLFU | A new `EvictionPolicy`. A decay step halves every frequency after N accesses. |
| TTL for each key | `Cache` keeps an expiry time next to each value and treats an expired key as a miss. |
| Capacity in bytes | `Cache` takes a size function and calls `Evict` in a loop until the new value fits. LFU then uses `lowest()`. |
| Eviction callback | `Cache` keeps an `OnEvict` function and calls it after `mu.Unlock`. |
| Sharded cache | A wrapper around N `Cache` values; a hash of the key picks one. |

## 21. Staff-Level Summary

```text
INPUT    StaticScript: strings.NewReader(DemoScript) ──┐
         Console: os.Stdin, person, pipe or file ──────┴──► Reader      Adapter: Runner cannot tell them apart
                                                              │
RUNNER   Runner.Run ──► Parse ──► Command ──► exec                      a bad line → ERROR, next line
                                               │
CACHE    Cache: one sync.Mutex, items map[K]V                           values; evict first, then add
                       │
POLICY   EvictionPolicy[K]: keys only                                   Strategy, chosen by NewPolicy (Factory)
           ├── LRU: map + list between sentinels                        pushFront, unlink, tail.prev: all O(1)
           └── LFU: freq + an LRU for each frequency + minFreq          follow-up: one new file, one factory case
```

### Invariants

1. **Same keys.** After every public call, `Cache.items` and the policy hold exactly the same keys. Safety.
2. **Bounded size.** `len(items)` is never above `capacity`, not even inside `Put`, because `Put` evicts before it adds. Safety.
3. **A hit is an access.** A `Get` hit and a `Put` on a key in the cache call `Access`; a miss calls nothing. Safety.
4. **O(1) calls.** Under both policies, `Get`, `Put` and `Delete` do a fixed number of map and pointer operations. Safety.
5. **One lock.** Only the goroutine that holds `Cache.mu` writes the map or the policy. Safety.
6. **One input path.** The static script and the console go through the same `Parse` and `Run`, and a bad line never ends the run. Safety.

### Sources

- [LeetCode 146, LRU Cache](https://leetcode.com/problems/lru-cache/): the base problem and the example in `TestLRUCacheLeetCode146`.
- [LeetCode 460, LFU Cache](https://leetcode.com/problems/lfu-cache/): the tie rule and the example in `TestLFUCacheLeetCode460`.
- [Shah, Mitra and Matani, "An O(1) algorithm for implementing the LFU cache eviction scheme"](https://arxiv.org/abs/2110.11602): buckets in a list sorted by frequency.
- [Caffeine: Efficiency](https://github.com/ben-manes/caffeine/wiki/Efficiency): W-TinyLFU, an LFU whose counts decay.

## 22. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Capacity counts bytes, not keys.
2. Each key expires 10 minutes after its last `Put`.
3. A `RESIZE n` command shrinks the cache at run time.
4. The cache must call a function each time it evicts a key.

<details><summary>Answers</summary>1. The first decision is the loop: Cache takes a size function and calls Evict until the new value fits; LFU then can reach lowest(), because two Evicts run with no Add between. Bounded size still holds. 2. Cache keeps an expiry time next to each value and treats an expired key as a miss; the policies do not change, and Same keys holds if an expired key is also removed from the policy. 3. One Op, one grammar row, one exec case, and Cache.Resize, which evicts in a loop; lowest() covers LFU. 4. Cache keeps an OnEvict function and calls it after mu.Unlock, so a slow callback cannot block other callers; One lock still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the "recently viewed" list of an online store app. Each user sees their last 20 products, newest first; a second view of a product moves it to the top. Product managers want to try a "most viewed" list next quarter. The same list is read by the app screen, a nightly export job, and an admin console where support staff type commands such as `SHOW user42`. Many requests for one user can arrive at once from two devices.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. A map and a doubly linked list per user give O(1) view and O(1) eviction of the 21st product. 2. The order rule sits behind an interface that sees product IDs only, so "most viewed" is a new type. 3. A second view moves an existing entry and evicts nothing. 4. The admin console and any script go through one parser. 5. A typo in the console prints an error and keeps the session. 6. A view writes the order, so every call takes the same exclusive lock per user. Where a rule of this note does not apply as it is: "most viewed" counts views over time, not since the product entered the list, so a new product at count 1 is not always the right victim; evict-before-add still holds, but the count must outlive eviction. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the cache again: the types, `LRU.pushFront`, `unlink`, `Access`, `Evict`, `Cache.Put`, `Runner.Run`, and `LFU.Access` and `Evict`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. How does LRU evict in O(1)?</summary>A map finds a key's node, and a doubly linked list keeps recency; tail.prev is the victim. Counterexample: a last-access time needs a scan of a million keys.</details>

<details><summary>P2. The interviewer asks for LFU. What changes?</summary>One new EvictionPolicy type and one NewPolicy case; Cache does not change. Counterexample: the order inside Cache makes LFU edit Get, Put and Delete.</details>

<details><summary>P3. How do the demo and the console stay consistent?</summary>Both are an io.Reader read by one Runner and one Parse. Counterexample: a demo that calls cache.Put directly prints a stale result format.</details>

<details><summary>P4. A person types FETCH x. What happens?</summary>Run prints ERROR: unknown command "FETCH" and reads the next line. Counterexample: a run that stops at the first bad line ends the session.</details>

<details><summary>P5. Can Get take a read lock?</summary>No: a hit writes the recency list, so it needs the exclusive lock. Counterexample: two RLock Gets both write head.next.</details>

<details><summary>P6. LFU, full cache, new key. Which key leaves?</summary>The oldest key at minFreq, chosen before the new key is added. Counterexample: add-then-evict evicts the new key, the only one at frequency 1.</details>

<details><summary>Invariant: Same keys</summary>The map and the policy hold the same keys after every call. Counterexample: a lock per policy lets a reader see a key in one only.</details>

<details><summary>Invariant: Bounded size</summary>len(items) never passes capacity. Counterexample: add-then-evict holds capacity + 1 keys inside Put.</details>

<details><summary>Invariant: A hit is an access</summary>Only a hit or a replace calls Access. Counterexample: a miss that calls Access panics on a missing node.</details>

<details><summary>Invariant: O(1) calls</summary>A fixed number of map and pointer operations. Counterexample: a slice in recency order copies O(n) on each hit.</details>

<details><summary>Invariant: One lock</summary>Only the holder of Cache.mu writes the map or the policy. Counterexample: RWMutex readers race on the list.</details>

<details><summary>Invariant: One input path</summary>Both inputs go through Parse and Run. Counterexample: a separate demo path leaves the parser untested.</details>

## 23. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Pair a map with a doubly linked list: the map finds an item, and the list keeps the order | Each access moves one known item, and the victim is always at one end. | None yet |
| P2. Keep the rule that chooses apart from the storage that it chooses from | The rule is likely to change, and it needs only the keys, not the values. | [Rate limiter](rate-limiter-lld.md): `Algorithm` behind one interface. |
| P3. Feed every input source through one parser | The sources carry the same commands, and the parser is part of what you must test. | None yet |
| P4. At an interactive edge, report a bad input and go on | The input comes from a person, and the state of the session is worth more than one line. | None yet |
| P5. A read that changes order is a write: guard it with the same lock as the writes | An access updates shared state, such as a recency list. | None yet |
| P6. Evict before you add, so that the victim comes from the items that were there | A new item can rank lowest under the rule, as a new key does in LFU. | None yet |

## 24. Evidence

The lab is [labs/lld/lru-cache](../../labs/lld/lru-cache/). `go test -race ./...` passes all 23 tests.

| Claim | Test | Status |
|---|---|---|
| LRU evicts the least recent key, and a remove from the middle keeps the list (Layer 1). | `TestLRUEvictsLeastRecent`, `TestLRURemoveFromMiddle` | Passes |
| The LeetCode 146 example (Layer 1). | `TestLRUCacheLeetCode146` | Passes |
| `New` rejects a bad capacity and a nil policy, and `NewPolicy` maps names (Layer 2). | `TestNewRejectsBadInput`, `TestNewPolicy` | Passes |
| A `Put` on a key in a full cache never evicts (Layer 2). | `TestPutPresentKeyNeverEvicts` | Passes |
| The static script gives a different eviction under each policy (Layer 3). | `TestDemoScript` | Passes |
| Typed input gives the same transcript as the static script (Layer 3). | `TestTypedInputMatchesScript` | Passes |
| `Parse` follows the grammar (Layer 3). | `TestParse` | Passes |
| A bad line does not stop the run, and `EXIT` stops it (Layer 4). | `TestBadLinesDoNotStopTheRun`, `TestExitStopsTheRun` | Passes |
| Concurrent use keeps the map and the policy in step, with no race (Layer 5). | `TestConcurrentUseKeepsMapAndPolicyInStep` | Passes |
| `Put` evicts before it adds (Layer 6). | `TestPutEvictsBeforeItAdds` | Passes |
| LFU evicts the lowest frequency, a tie goes to the least recent, and a new key is the first victim (Layer 6). | `TestLFUEvictsLowestFrequency`, `TestLFUTieGoesToLeastRecent`, `TestLFUNewKeyIsTheFirstVictim` | Passes |
| A remove of the last key at `minFreq`, a delete then a refill, and a re-add at 1 (Layer 6). | `TestLFURemoveLastKeyAtMinFreq`, `TestDeleteThenRefill`, `TestLFUReAddStartsAtOne` | Passes |
| The LeetCode 460 example (Layer 6). | `TestLFUCacheLeetCode460` | Passes |
| The non-generic code gives the same results as the generic code. | `TestSameResultsAsGeneric`, `TestLRULeetCode146`, `TestLFULeetCode460` | Passes |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

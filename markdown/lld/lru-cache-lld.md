# LRU Cache LLD

> Design an in-memory cache with a fixed capacity. `get(key)` returns the value and `put(key, value)` stores it, both in O(1). When the cache is full, `put` evicts the least recently used key. A driver reads commands from a static script and from the console (dynamic input), and prints a result for each. Follow-up: change the eviction to least frequently used (LFU) with the fewest changes.

## 1. Interview Positioning

What the interviewer grades:

- O(1) `Get` and `Put`: a hash map finds a key, and a doubly linked list with sentinels keeps the recency order.
- The eviction rule behind one interface, `EvictionPolicy`, that sees keys only. `Cache` stores the values and never knows the rule.
- One input path. Static and dynamic input are both an `io.Reader`, so one parser and one runner serve both, and a test of one tests the other.
- A bad input line prints an error, and the run goes on. A typo must not end an interactive session.
- LFU as one new type and one factory case. Each LFU frequency bucket is an `LRU`, so LFU has no list code of its own.
- The order inside `Put`: evict, then add. LRU works with either order; with add-then-evict, LFU evicts the key it just added.

**Staff signal:** A strong answer adds LFU as one new file with no edit to `Cache`, and one script shows a different victim under each policy.

## 2. What Are We Designing?

An in-process cache library and a small command-line driver. The library holds the cache and two eviction policies. The driver reads commands, runs them on the cache, and prints one result line for each command. A distributed cache, persistence and TTL are out of scope; see Extension Points.

| Action | What it does | Writes? |
|---|---|---|
| `Get` | Return the value of a key. A hit is an access, so it changes the recency order. | Yes |
| `Put` | Store a value. If the key is new and the cache is full, evict the victim first. | Yes |
| `Delete` | Remove a key from the cache and from the policy. | Yes |
| `Len` | Return the number of keys. | No |
| `Runner.Run` | Read commands from static or dynamic input until EOF or `EXIT`, and print a result line for each. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Capacity | The most keys the cache holds. `New` fixes it, and it is at least 1. |
| Access | A `Get` that finds its key, or a `Put` on a key that is already in the cache. |
| Recency order | The keys sorted by their last access, newest first. |
| Policy | The `EvictionPolicy` value that tracks keys and chooses the victim. |
| Victim | The key that the policy chooses to leave a full cache. |
| Evict | Remove the victim, so that a new key fits. |
| Sentinel | A list node with no key: `head` at the front, `tail` at the back. |
| Frequency | The number of accesses to a key since it entered the cache. `Add` counts as 1. |
| Bucket | The keys with one frequency, held in one `LRU`. |
| `minFreq` | The lowest frequency that has a bucket. 0 means unknown. |
| Static input | Commands fixed before the run: `DemoScript`, a constant in the binary. |
| Dynamic input | Commands that arrive while the program runs, on standard input: a person who types, a pipe, or a file. |
| Command | One parsed input line: an `Op`, a key and a value. |
| Result line | The one line of output that the driver prints for each command. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Is capacity a count of keys or of bytes? | Keys: `Put` evicts one key when `len(items) == capacity`. Bytes need a size function and a loop that evicts until the new value fits. |
| What does `Get` return for a key that is not in the cache? | `(zero value, false)`; the driver prints `NOT FOUND`. LeetCode's -1 fails when -1 is a real value. |
| Is `Put` on a key in the cache an access? | Yes: LRU moves the key to the front, and LFU adds 1 to its frequency. The size does not change, so nothing is evicted. |
| Is `Delete` needed? | Yes. The policy then needs `Remove`, and in LFU a delete can leave `minFreq` at an empty bucket (section 15). |
| Do several goroutines use one cache? | Yes. One mutex in `Cache` covers the map and the policy together. |
| Where does static input come from? | `DemoScript`, a constant in the binary. The flag `-demo` runs it. |
| What is dynamic input? | Lines on standard input: typed at the terminal, or sent through a pipe or a file. The run ends at `EXIT` or EOF. |
| What is the command format? | One command on each line: `PUT key value`, `GET key`, `DELETE key`, `SIZE`, `EXIT`. A `#` starts a comment. |
| What happens on a bad line? | The driver prints `ERROR: <reason>` and reads the next line. |
| How does the user choose the policy? | The flag `-policy lru` or `-policy lfu`. `NewPolicy` turns the name into a policy. |
| LFU: which key leaves on a tie? | The least recently used key among those with the lowest frequency, as in LeetCode 460. |
| LFU: does a key keep its frequency after it leaves? | No. A key that comes back starts at 1, and frequencies never decay. |

**Assumptions:** capacity counts keys; one process; keys are `comparable` and values are any type; the driver uses string keys and values, each one word; the defaults are `-policy lru` and `-capacity 2`.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| O(1) get and put | A cache with one million keys gets a `Get` hit. | Two map lookups and six pointer writes. No step scans the keys. |
| Evict the least recent key | Capacity 2: `PUT a 1`, `PUT b 2`, `GET a`, `PUT c 3`. | `OK, evicted b`. The `GET` made `a` recent, so `a` stays. |
| Replace without eviction | Capacity 2 and full. `PUT a 9` on a key in the cache. | `OK`. The size stays 2, and `GET a` prints `9`. |
| Delete | `DELETE a`, then `DELETE a` again. | `DELETED`, then `NOT FOUND`. |
| Static input | `lrucache -demo` | The 11 commands of `DemoScript` run. Each line is echoed above its result. |
| Dynamic input | A person types `PUT x 1`, then `GET x`. | `OK`, then `1`. The program waits for the next line until `EXIT` or Ctrl-D. |
| Bad input line | A person types `FETCH x`, then `PUT y`. | `ERROR: unknown command "FETCH"`, then `ERROR: PUT takes 2 argument(s), got 1`. The session goes on. |
| LFU follow-up | `lrucache -demo -policy lfu` | `PUT c 3` prints `OK, evicted b`, not `evicted a`. Only `lfu.go` and one line of `policy.go` are new. |
| LFU tie | Capacity 2: `PUT a 1`, `PUT b 2`, `GET b`, `GET a`, `PUT c 3`. | Both keys are at frequency 2. `b` reached 2 first, so `b` is evicted. |
| Concurrent use | 8 goroutines run 5,000 random `Put`, `Get` and `Delete` calls each. | No data race under `-race`. The map and the policy hold the same keys at the end. |

## 6. How We Derive the Entities

**Nouns:** cache, capacity, key, value, least recently used key, eviction, driver, static script, console, command, result, least frequently used key.

| Noun | Becomes | Reason |
|---|---|---|
| Cache | Entity → `Cache` | Holds the values and the capacity, and owns the lock. Callers see only this type. |
| Capacity | Attribute → `Cache.capacity` | A number that `New` fixes. |
| Key | Attribute → `Cache.items` | The map key, with the type parameter `K comparable`. The policy stores keys too. |
| Value | Attribute → `Cache.items` | The map value, with the type parameter `V`. Only `Cache` stores values. |
| Eviction | Interface → `EvictionPolicy` | A strategy: it chooses the victim. LRU and LFU are two rules behind one interface. |
| Least recently used key | Entity → `LRU` | The recency order: a map from key to node, and a doubly linked list. Every access changes it. |
| Least frequently used key | Entity → `LFU` | The follow-up: one `LRU` bucket for each frequency, and `minFreq`. |
| Driver | Entity → `Runner` | Reads lines, turns each into a `Command`, runs it on the cache, and writes the result line. |
| Static script | Interface → `Reader` | A port. `strings.NewReader(DemoScript)` is one `io.Reader`. |
| Console | Interface → `Reader` | A port. `os.Stdin` is the other `io.Reader`; a pipe or a file arrives the same way. |
| Command | Value Object → `Command` | One parsed line. Two commands with equal fields are the same command, and nothing changes one after `Parse`. |
| Result | Attribute → `Runner.out` | One line for each command, written to an `io.Writer`. Tests pass a buffer. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Cache           holds values up to the capacity; asks the policy for a victim when full; one lock
EvictionPolicy  tracks keys and chooses the victim; never sees a value
LRU             keeps keys in recency order; evicts the least recent key
node            one key in the LRU list, with prev and next pointers
LFU             one LRU bucket for each frequency, and minFreq; evicts the oldest key of the lowest bucket
Command         one parsed input line: an Op, a key and a value
Runner          reads lines from an io.Reader, runs each command, writes one result line
Reader          io.Reader: the static script and the console look the same to the Runner
```

## 7. Core Types

The full code, with a test for each example in this note, is in [labs/lld/lru-cache](../../labs/lld/lru-cache/). Run the tests with `go test -race ./...` and the driver with `go run ./cmd/lrucache -demo`.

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

### Entities

```go
// Cache holds up to capacity key-value pairs. When it is full, the policy
// chooses the key that leaves. Cache is safe for concurrent use.
type Cache[K comparable, V any] struct {
	mu       sync.Mutex
	capacity int
	items    map[K]V
	policy   EvictionPolicy[K]
}

// LRU orders keys by their last access and evicts the key with the oldest one.
// The map finds a key's node in O(1); the doubly linked list keeps the order.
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

// LFU is the follow-up (section 15) and the only new type it adds.
type LFU[K comparable] struct {
	freq    map[K]int       // accesses of each key since it entered; Add counts as 1
	buckets map[int]*LRU[K] // frequency -> the keys with that frequency
	minFreq int             // lowest frequency in buckets; 0 means unknown
}

// Runner reads commands from any io.Reader, runs each one on the cache, and
// writes one result line for each. Static and dynamic input use the same Runner.
type Runner struct {
	cache *Cache[string, string]
	out   io.Writer
	Echo  bool // write "> line" before each result, for a script or a pipe
}
```

## 8. Entity and Communication Diagram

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
    class Reader["io.Reader"] {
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
        +Run(in io.Reader) error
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
    %% ── Aggregations and compositions ──
    Runner o-- "1" Cache : injected by NewRunner
    Cache o-- "1" EvictionPolicy : injected by New
    LFU "1" *-- "*" LRU : one bucket for each frequency
    LRU "1" *-- "*" node : list between sentinels
    %% ── Dependencies ──
    Runner ..> Reader : Run reads lines
    Runner ..> Command : Parse makes one for each line
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `EvictionPolicy`, `LRU`, `LFU` | `Cache` asks one question, "which key leaves?", and never knows the rule. LFU is a new strategy, and `Cache` does not change. |
| Factory | `NewPolicy`, `EvictionPolicy` | The input names a policy as text. One switch turns the name into a policy, so the follow-up adds one case. |
| Value Object | `Command` | Each line becomes a typed value before it runs. A parse error stops at the input edge, so `Cache` never sees text. |
| Adapter | `Reader`, `Runner` | `strings.NewReader` turns the script into an `io.Reader`, and `os.Stdin` already is one. The runner cannot tell the two sources apart. |

### SOLID in This Design

**Single Responsibility:** `Cache` changes when the storage or lock rules change. `LRU` and `LFU` change when an order rule changes. `Parse` changes with the command format, and `Runner` with the result format.

**Open/Closed:** the LFU follow-up adds `lfu.go` and one `case` in `NewPolicy`. `Cache`, `LRU`, `Parse`, `Runner` and `main` stay as they are. A FIFO policy is the same: one new type and one case.

**Liskov Substitution:** every `EvictionPolicy` holds exactly the keys that `Cache` gave it through `Add`, minus those that left through `Remove` and `Evict`. `Evict` returns one of those keys, and false only when it holds none. A policy changes which key leaves, never whether `Get` and `Put` give correct results.

**Interface Segregation:** `EvictionPolicy` has four methods, and `Cache` calls all four. A `PRINT` command needs the order as a list. Put `Keys()` on a separate interface, so that a random-eviction policy, which has no order, does not have to fake one.

**Dependency Inversion:** `Cache` gets its `EvictionPolicy` from `New`. `Runner` gets its cache and writer from `NewRunner`, and its input from `Run`. Only `main` chooses the concrete policy and the input source.

## 10. Conceptual Foundations

### A map and a doubly linked list

![Cache and LRU after PUT a 1, PUT b 2, PUT c 3, GET a](assets/lru-cache-lld/01-cache-and-lru.svg)

LRU needs two steps in O(1): find a key, and find the least recent key. A map does the first. A doubly linked list in recency order does the second: the front holds the most recent key, and the back holds the least recent key. Three properties keep every step O(1):

1. `LRU.nodes` maps each key to its node, so no step searches the list.
2. Each node has a `prev` pointer, so a node can unlink itself. In a singly linked list, only a scan finds the node before it.
3. `tail.prev` is the victim, so `Evict` reads one pointer.

### Sentinels

`head` and `tail` are nodes with no key. Every real node has a node on each side, so `pushFront` and `unlink` have no `if n.prev == nil` branch. An empty list is `head.next == &tail`, and a list with one key needs no special code.

### Values in the cache, keys in the policy

`Cache.items` stores the values, and the policy stores keys only. The cost is a second map, so a `Get` hit does two hash lookups instead of one. The gain is that a policy has no value type and no storage code, which is why LFU needs no change to `Cache` (section 15).

> [!NOTE]
> LeetCode 146 puts the value in the list node and keeps one map. That saves one lookup and one map entry for each key. The order rule and the storage are then one type, and the LFU follow-up becomes a rewrite.

## 11. External Inputs

Commands reach the cache as text lines from two sources. Static input is fixed before the run. Dynamic input arrives while the program runs.

![Static and dynamic input through one Runner](assets/lru-cache-lld/02-input-flow.svg)

| Input line | Command | Result line |
|---|---|---|
| `PUT a 1` | `Command{OpPut, "a", "1"}` | `OK`, or `OK, evicted <key>` when the cache was full |
| `GET a` | `Command{OpGet, "a", ""}` | the value, or `NOT FOUND` |
| `DELETE a` | `Command{OpDelete, "a", ""}` | `DELETED`, or `NOT FOUND` |
| `SIZE` | `Command{Op: OpSize}` | the number of keys |
| `EXIT` | `Command{Op: OpExit}` | none; `Run` returns |
| `FETCH a` | none | `ERROR: unknown command "FETCH"` |
| `PUT a` | none | `ERROR: PUT takes 2 argument(s), got 1` |
| a blank line, or `# a note` | none | none |

### Parse: one line to one Command

```go
// grammar holds each command word and its number of arguments.
var grammar = map[string]struct {
	op   Op
	args int
}{
	"PUT":    {OpPut, 2},
	"GET":    {OpGet, 1},
	"DELETE": {OpDelete, 1},
	"SIZE":   {OpSize, 0},
	"EXIT":   {OpExit, 0},
}

// Parse turns one line into a Command. The command word is case-insensitive;
// keys and values are single tokens and keep their case.
func Parse(line string) (Command, error) {
	f := strings.Fields(line)
	if len(f) == 0 {
		return Command{}, fmt.Errorf("empty line")
	}
	word := strings.ToUpper(f[0])
	g, ok := grammar[word]
	if !ok {
		return Command{}, fmt.Errorf("unknown command %q", f[0])
	}
	if got := len(f) - 1; got != g.args {
		return Command{}, fmt.Errorf("%s takes %d argument(s), got %d", word, g.args, got)
	}
	c := Command{Op: g.op}
	if g.args >= 1 {
		c.Key = f[1]
	}
	if g.args == 2 {
		c.Value = f[2]
	}
	return c, nil
}
```

`grammar` holds the number of arguments of each command, so `Parse` checks every command in the same way. A new command adds one `Op`, one row here, and one case in `exec`.

### Runner.Run: one loop for both inputs

```go
// Run reads lines until EOF or EXIT. A bad line writes an ERROR result and
// the run goes on. Run returns only a read error.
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
			fmt.Fprintf(r.out, "ERROR: %v\n", err)
			continue
		}
		if cmd.Op == OpExit {
			return nil
		}
		fmt.Fprintln(r.out, r.exec(cmd))
	}
	return sc.Err()
}

func (r *Runner) exec(c Command) string {
	switch c.Op {
	case OpPut:
		if k, evicted := r.cache.Put(c.Key, c.Value); evicted {
			return "OK, evicted " + k
		}
		return "OK"
	case OpGet:
		if v, ok := r.cache.Get(c.Key); ok {
			return v
		}
		return "NOT FOUND"
	case OpDelete:
		if r.cache.Delete(c.Key) {
			return "DELETED"
		}
		return "NOT FOUND"
	case OpSize:
		return strconv.Itoa(r.cache.Len())
	}
	return fmt.Sprintf("ERROR: no handler for op %d", c.Op) // Parse returns only the ops above
}
```

A bad line writes an error and the loop continues, because a person at a terminal makes typos. `Run` returns an error only when the read fails, for example on a line longer than 64 KB (`bufio.ErrTooLong`).

### Static input: DemoScript

```go
// DemoScript is the static input. It is compiled into the binary, so a run
// with -demo needs no console. With capacity 2, LRU and LFU evict different
// keys at PUT c.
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

`go run ./cmd/lrucache -demo` prints each command after `>` and its result line below it:

```text
> PUT a 1
OK
> PUT b 2
OK
> GET a
1
> GET a
1
> GET b
2
> PUT c 3
OK, evicted a
> GET a
NOT FOUND
> GET b
2
> GET c
3
> DELETE c
DELETED
> SIZE
1
```

### Dynamic input: standard input

`main` chooses the reader. The rest of the program is the same for both inputs:

```go
func main() {
	capacity := flag.Int("capacity", 2, "the most keys the cache holds")
	policyName := flag.String("policy", "lru", "eviction policy: lru or lfu")
	demo := flag.Bool("demo", false, "run the built-in script instead of standard input")
	flag.Parse()

	policy, err := lrucache.NewPolicy[string](*policyName)
	if err != nil {
		fail(err)
	}
	cache, err := lrucache.New[string, string](*capacity, policy)
	if err != nil {
		fail(err)
	}

	var in io.Reader = os.Stdin
	if *demo {
		in = strings.NewReader(lrucache.DemoScript)
	}
	interactive := !*demo && isTerminal(os.Stdin)
	if interactive {
		fmt.Fprintln(os.Stderr, "commands: PUT key value | GET key | DELETE key | SIZE | EXIT")
	}

	runner := lrucache.NewRunner(cache, os.Stdout)
	runner.Echo = !interactive // a person at a terminal already sees each line
	if err := runner.Run(in); err != nil {
		fail(err)
	}
}
```

A session at the terminal. The person types the command lines, and the program prints the other lines:

```text
$ go run ./cmd/lrucache -capacity 2
commands: PUT key value | GET key | DELETE key | SIZE | EXIT
PUT x 1
OK
FETCH x
ERROR: unknown command "FETCH"
GET x
1
EXIT
```

A file or a pipe is also dynamic input: `go run ./cmd/lrucache -policy lfu < commands.txt`. Standard input is not a terminal then, so `Echo` is on and the output reads like the static transcript.

`TestTypedInputMatchesScript` writes `DemoScript` into an `io.Pipe` one line at a time, like a person who types. The transcript must equal the static run.

> [!IMPORTANT]
> Static input goes through `Parse` too. If `main` called `cache.Put` directly for the demo, the parser and the result format would get no test. The two modes could then print different results for one command.

## 12. Why Not the Naive Approach?

### Naive 1: A map with a last-access time

```text
items: a{t=1} b{t=5} c{t=3} ... one million keys
Put(new key) when full: read every t to find the smallest → one million reads
```

**Fails because:** each eviction is O(n). A full cache evicts on every new key, so `Put` becomes O(n).

### Naive 2: A map and a slice in recency order

```text
order: [c, b, a, ... 999,997 more keys]
Get(a) at index 2:        move c and b right one place, write a at index 0
Get(z) at index 999,999:  move 999,999 keys
```

**Fails because:** a move to the front copies O(n) elements, and every `Get` hit moves a key.

### Naive 3: A map and a singly linked list

```text
head → c → b → a → nil      Get(a): the map gives node a
unlink a: b.next must change, but a has no pointer back to b
walk from head until node.next == a → O(n)
```

**Fails because:** an unlink needs the node before, and only a scan finds it.

### Naive 4: The LRU order inside Cache

```text
type Cache struct { items map[K]*node; head, tail node }   // the LeetCode 146 shape
Get:  find the node, move it to the front
Put:  replace, or evict tail.prev and push a new node
follow-up "now LFU": Get, Put and Delete all change, and the list code is copied or rewritten
```

**Fails because:** the order rule and the storage are one type. Each new rule edits `Get`, `Put` and `Delete`, and the LRU tests no longer cover the code that changed.

## 13. Chosen Algorithm: Visualised

The cases use capacity 2 and the keys from `DemoScript`. A list shows `head ⇄ newest ... oldest ⇄ tail`.

### Case 1: Put a new key, with room

```text
PUT a 1     items {a:1}         list  head ⇄ a ⇄ tail          LRU.Add(a): pushFront
PUT b 2     items {a:1, b:2}    list  head ⇄ b ⇄ a ⇄ tail      LRU.Add(b): pushFront
            prints OK, then OK
```

**Result:** one write to each map and four pointer writes. Nothing is evicted.

### Case 2: Get a key in the cache

![LRU.Access(b): unlink b, then push it after head](assets/lru-cache-lld/03-access-pointer-walk.svg)

```text
GET a       list before   head ⇄ b ⇄ a ⇄ tail
            unlink(a)     b.next = tail       tail.prev = b
            pushFront(a)  a.prev = head       a.next = b     b.prev = a     head.next = a
            list after    head ⇄ a ⇄ b ⇄ tail
            prints 1
```

**Result:** six pointer writes and no search. The figure shows the same walk on three keys.

### Case 3: Get a key that is not in the cache

```text
GET z       items has no z → prints NOT FOUND
            Cache does not call the policy; the list does not change
```

**Result:** a miss is not an access. Only a hit changes the recency order.

### Case 4: Put a key that is in the cache

```text
full:       items {a:1, b:2}    list  head ⇄ a ⇄ b ⇄ tail
PUT b 9     items {a:1, b:9}    Cache replaces the value
                                list  head ⇄ b ⇄ a ⇄ tail      LRU.Access(b)
            prints OK
```

**Result:** the size does not change, so `Put` evicts nothing. A `len == capacity` check before the presence check would evict `a` for no reason.

### Case 5: Put a new key when full

```text
full:       list  head ⇄ b ⇄ a ⇄ tail      (DemoScript after GET b)
PUT c 3     1. LRU.Evict: victim = tail.prev = a; unlink(a); delete nodes[a]
            2. Cache: delete items[a]
            3. Cache: items[c] = 3; LRU.Add(c): pushFront(c)
            list  head ⇄ c ⇄ b ⇄ tail
            prints OK, evicted a
```

**Result:** evict first, then add. The map never holds more than `capacity` keys. Section 15 shows why LFU needs this order.

### Case 6: Delete a key

```text
            list  head ⇄ c ⇄ b ⇄ tail
DELETE c    Cache: delete items[c];  LRU.Remove(c): unlink(c), delete nodes[c]
            list  head ⇄ b ⇄ tail
            prints DELETED;  a second DELETE c prints NOT FOUND
```

**Result:** both maps lose the key in one call, under one lock.

## 14. Chosen Algorithm: Code

`LRU`. `pushFront` and `unlink` are the only code that writes list pointers:

```go
func NewLRU[K comparable]() *LRU[K] {
	l := &LRU[K]{nodes: make(map[K]*node[K])}
	l.head.next = &l.tail
	l.tail.prev = &l.head
	return l
}

// Add puts a new key at the front. Case 1.
func (l *LRU[K]) Add(key K) {
	n := &node[K]{key: key}
	l.nodes[key] = n
	l.pushFront(n)
}

// Access moves a key to the front. Cases 2 and 4.
func (l *LRU[K]) Access(key K) {
	n := l.nodes[key]
	l.unlink(n)
	l.pushFront(n)
}

// Remove takes a key out of the list and the map. Case 6.
func (l *LRU[K]) Remove(key K) {
	l.unlink(l.nodes[key])
	delete(l.nodes, key)
}

// Evict removes and returns the least recent key. Case 5.
func (l *LRU[K]) Evict() (K, bool) {
	key, ok := l.Oldest()
	if ok {
		l.Remove(key)
	}
	return key, ok
}

// Oldest returns the least recent key and changes nothing.
func (l *LRU[K]) Oldest() (K, bool) {
	if len(l.nodes) == 0 {
		var zero K
		return zero, false
	}
	return l.tail.prev.key, true
}

func (l *LRU[K]) Len() int { return len(l.nodes) }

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

`Cache`. It calls the four `EvictionPolicy` methods and never reads the order:

```go
func New[K comparable, V any](capacity int, policy EvictionPolicy[K]) (*Cache[K, V], error) {
	if capacity < 1 {
		return nil, ErrCapacity
	}
	if policy == nil {
		return nil, ErrNoPolicy
	}
	return &Cache[K, V]{capacity: capacity, items: make(map[K]V, capacity), policy: policy}, nil
}

// Get returns the value of key and records an access.
func (c *Cache[K, V]) Get(key K) (V, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	v, ok := c.items[key]
	if ok { // Case 2: a hit is an access. Case 3: a miss changes nothing.
		c.policy.Access(key)
	}
	return v, ok
}

// Put stores value under key. When the cache was full, it returns the evicted key and true.
func (c *Cache[K, V]) Put(key K, value V) (evicted K, ok bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, found := c.items[key]; found { // Case 4: replace; the size does not change
		c.items[key] = value
		c.policy.Access(key)
		return evicted, false
	}
	if len(c.items) == c.capacity { // Case 5: evict first, then add (LFU needs this order)
		if evicted, ok = c.policy.Evict(); ok {
			delete(c.items, evicted)
		}
	}
	c.items[key] = value // Case 1
	c.policy.Add(key)
	return evicted, ok
}

// Delete removes key and reports whether it was there. Case 6.
func (c *Cache[K, V]) Delete(key K) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, found := c.items[key]; !found {
		return false
	}
	delete(c.items, key)
	c.policy.Remove(key)
	return true
}
```

## 15. Follow-up: LFU with the Fewest Changes

LFU evicts the key with the lowest frequency. On a tie, it evicts the least recently used key among them. The change touches two files:

```text
labs/lld/lru-cache
  lfu.go        new          LFU: buckets of LRU and minFreq, no list pointers
  policy.go     2 lines      case "lfu" in NewPolicy
  cache.go      no change
  lru.go        no change
  command.go    no change
  runner.go     no change
  main.go       no change    -policy lfu already reaches NewPolicy
```

```diff
 	case "lru":
 		return NewLRU[K](), nil
+	case "lfu":
+		return NewLFU[K](), nil
 	}
```

### What the LRU design already gives LFU

1. `EvictionPolicy` takes keys only, so LFU needs no value type and no storage code.
2. `Put` on a key in the cache calls `Access`, so LFU counts a replace as a use with no change to `Cache`.
3. `Put` evicts before it adds.

> [!WARNING]
> With add-then-evict, LFU evicts the key it just added. LRU hides the bug, because the new key is at the front and the victim is still `tail.prev`.

```text
capacity 2, full: a:2, b:2                  PUT c 3
add, then evict:  add c:1, minFreq = 1      Evict → c, the only key at frequency 1
                  c leaves at once; the program prints "OK, evicted c"
evict, then add:  Evict → a, the oldest at frequency 2;  then add c:1
```

`TestPutEvictsBeforeItAdds` catches the wrong order. With add-then-evict, the LFU checks fail in three tests, and every LRU check passes.

### LFU structure: a bucket for each frequency

![LFU buckets: PUT a b c d, GET a a b, then GET c and GET d](assets/lru-cache-lld/04-lfu-buckets.svg)

`freq` maps a key to its frequency. `buckets` maps a frequency to an `LRU` of the keys with that frequency. That `LRU` breaks a tie: its oldest key is the least recent among keys with one frequency. `minFreq` is the lowest frequency with a bucket, so `Evict` goes straight to the right bucket.

| Operation | Steps | Cost |
|---|---|---|
| `Add(k)` | `freq[k] = 1`; add `k` to bucket 1; `minFreq = 1`. | O(1) |
| `Access(k)` | Take `k` from bucket `f` and add it to bucket `f+1`. If bucket `f` was `minFreq` and is now empty, `minFreq = f+1`. | O(1) |
| `Remove(k)` | Take `k` from bucket `f`. If bucket `f` was `minFreq` and is now empty, `minFreq = 0` (unknown). | O(1) |
| `Evict()` | In bucket `minFreq`, take `Oldest()` and `Remove` it. | O(1) when `Cache` calls it |

`minFreq = f+1` in `Access` is exact. No key is below `f`, because `f` was the minimum, and the key that moved now has `f+1`.

### LFU code

```go
func NewLFU[K comparable]() *LFU[K] {
	return &LFU[K]{freq: make(map[K]int), buckets: make(map[int]*LRU[K])}
}

func (f *LFU[K]) Add(key K) {
	f.freq[key] = 1
	f.bucket(1).Add(key)
	f.minFreq = 1 // a new key always has the lowest frequency
}

func (f *LFU[K]) Access(key K) {
	n := f.freq[key]
	f.take(key, n)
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
		f.minFreq = 0 // the next lowest frequency can be anything above n
	}
}

func (f *LFU[K]) Evict() (K, bool) {
	if f.minFreq == 0 {
		f.minFreq = f.lowest()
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

// take removes key from the bucket for frequency n and drops the bucket when it is empty.
func (f *LFU[K]) take(key K, n int) {
	b := f.buckets[n]
	b.Remove(key)
	if b.Len() == 0 {
		delete(f.buckets, n)
	}
}

func (f *LFU[K]) bucket(n int) *LRU[K] {
	b, ok := f.buckets[n]
	if !ok {
		b = NewLRU[K]()
		f.buckets[n] = b
	}
	return b
}

// lowest scans the buckets in O(number of buckets). Cache.Put never reaches
// it: Put calls Evict only when the cache is full, and an Add, which sets
// minFreq to 1, always runs between a Remove or an Evict and the next Evict.
// A caller that evicts twice in a row, such as a shrink, pays for the scan.
func (f *LFU[K]) lowest() int {
	low := 0
	for n := range f.buckets {
		if low == 0 || n < low {
			low = n
		}
	}
	return low
}
```

### Delete and an unknown minFreq

LeetCode 460 has no delete. With `Delete`, `Remove` can empty the `minFreq` bucket, and the next lowest frequency can be any number above it. Take one key at frequency 1 and one at 1,000,000: delete the first, and the minimum is 1,000,000. A walk up from 2 takes a million steps.

`Remove` sets `minFreq = 0` instead, which means unknown. `Cache` never calls `Evict` while it is 0:

```text
Remove, or Evict inside Put   → the cache now holds capacity - 1 keys or fewer
the next Evict                → needs a full cache, so an Add runs first
Add                           → minFreq = 1, which is exact: the new key has frequency 1
```

`lowest()` covers any other caller, for example a shrink that evicts several keys with no `Add` between. `TestLFURemoveLastKeyAtMinFreq` calls `Evict` right after `Remove` to test it.

> [!NOTE]
> The O(1) LFU paper by Shah, Mitra and Matani keeps the buckets in a doubly linked list sorted by frequency. The next minimum is then always one pointer away. That is O(1) for any call order, at the cost of a second list type with its own pointer code.

### Same script, two policies

![DemoScript with capacity 2 under LRU and under LFU](assets/lru-cache-lld/05-same-script-two-policies.svg)

```bash
go run ./cmd/lrucache -demo -policy lfu
```

Only the result of `PUT c 3` and of the two `GET` commands after it differ from the LRU transcript in section 11. `TestDemoScript` checks both transcripts.

> [!CAUTION]
> Plain LFU keeps an old hot key for ever, and each new key starts at frequency 1, so it is the first victim. Right after `PUT c 3`, `c` is the next victim, although it is the newest key. Production caches decay the counts with age, or use a frequency sketch such as W-TinyLFU in Caffeine.

## 16. Concurrency Model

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

`Get` changes the recency order, so every method takes the same exclusive lock. The lock covers the map and the policy together, so no caller sees a key in one and not in the other. `LRU` and `LFU` have no lock of their own: only `Cache` calls them, and always under `Cache.mu`. `TestConcurrentUseKeepsMapAndPolicyInStep` runs 8 goroutines under `-race` and then checks that both hold the same keys.

> [!WARNING]
> `sync.RWMutex` with `RLock` in `Get` is a data race. Two `Get` hits run `Access` at the same time, and both write `head.next`. The race detector reports it; without `-race`, the list can lose a node.

When one mutex limits throughput, split the keys into N shards by a hash, each shard a `Cache` with capacity / N. Each shard evicts on its own, so the whole cache is close to LRU but not exact.

**Ownership invariant:** only the goroutine that holds `Cache.mu` writes `Cache.items` or the policy, and each method changes both or neither before it unlocks.

## 17. Key Design Decisions and Rejected Alternatives

### The policy tracks keys, and the cache stores values

**Chosen:** `EvictionPolicy[K]` keeps its own map from key to node and never sees a value.

**Rejected: one map to a shared node that holds the value and the list pointers.** It needs one lookup instead of two. But every policy must use that node type, so LFU adds a `freq` field to a type that LRU owns.

**Rejected: the policy stores the values too.** Each policy then repeats the storage code and the capacity check.

### Evict before add

**Chosen:** `Put` calls `Evict`, then `Add`.

**Rejected: add, then evict.** LRU still works, because the new key is at the front. LFU evicts the new key, because it is the only key at frequency 1.

### Each LFU bucket is an LRU

**Chosen:** `buckets map[int]*LRU[K]`. The LFU code writes no list pointers.

**Rejected: a node type with a `freq` field and hand-written bucket lists.** This is the usual LeetCode 460 answer. It saves one map entry for each key, but it repeats the list code, a second place for a pointer bug.

**Rejected: a min-heap ordered by frequency, then last access.** Each access costs O(log n).

### One parser for static and dynamic input

**Chosen:** both inputs are an `io.Reader`, and `Runner.Run` reads it.

**Rejected: static input as direct method calls in `main`.** The demo then tests neither the parser nor the result format. The two modes can also print different results for one command.

**Rejected: an input-reader interface with a static and a console implementation.** `io.Reader` already is that interface, and `strings.Reader` and `os.Stdin` already implement it.

### A bad line prints an error, and the run goes on

**Chosen:** `Run` writes `ERROR: <reason>` and reads the next line.

**Rejected: stop at the first bad line.** One typo ends an interactive session and loses the cache contents.

**Rejected: skip a bad line with no output.** The person gets no answer and cannot tell a typo from a slow program.

### One exclusive mutex

**Chosen:** one `sync.Mutex` in `Cache` for every method.

**Rejected: `sync.RWMutex` with `RLock` in `Get`.** `Get` writes the recency order, so two readers race on the list.

**Rejected: a lock inside each policy.** The map and the order would change under two locks. A reader could then see a key in one and not in the other.

## 18. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Capacity 0 or negative | `New` returns `ErrCapacity`. A cache that holds nothing is a configuration bug. |
| Nil policy | `New` returns `ErrNoPolicy`, so `Put` never calls a nil interface. |
| Unknown policy name | `NewPolicy` returns `ErrUnknownPolicy`; `main` prints it and exits with status 1. |
| `Put` on a key in a full cache | `Put` finds the key first, replaces the value, and calls `Access`. Nothing is evicted. |
| `Get` on a key that is not in the cache | `Get` returns `(zero, false)` and does not call the policy. The driver prints `NOT FOUND`. |
| Capacity 1 | Each new key evicts the only key. With the sentinels, a list of one key needs no special code. |
| LFU: the new key is the only key at frequency 1 | `Put` evicts before it adds, so the victim always comes from the keys that were there. |
| LFU: two keys share the lowest frequency | The bucket is an `LRU`, so `Oldest` returns the key that reached that frequency first. |
| LFU: `Delete` empties the `minFreq` bucket | `Remove` sets `minFreq = 0`. The next `Add` sets it to 1 before any `Evict`, and `lowest()` covers other callers. |
| LFU: a key comes back after it left | It starts at frequency 1, because `Remove` deletes it from `freq`. |
| Unknown command, or a wrong number of arguments | `Parse` returns an error. `Run` prints `ERROR: ...` and reads the next line. |
| Lower-case command | `Parse` upper-cases only the command word. `put a 1` works, and the key stays `a`. |
| Blank line or `#` comment | `Run` skips it and prints nothing. |
| A value with a space or a `#` | Not supported: `PUT k hello world` is an error, and `#` starts a comment. Quotes are an extension. |
| `EXIT` in the middle of a script | `Run` returns at once, and the later lines do not run. |
| Ctrl-D, or the end of a pipe | The scanner reaches EOF, and `Run` returns nil. |
| A line longer than 64 KB | The scanner stops with `bufio.ErrTooLong`, and `Run` returns it. `sc.Buffer` raises the limit. |
| Two goroutines `Get` the same key | `Cache.mu` runs them one after the other. Both get the value. |

## 19. Extension Points

| Extension | What changes |
|---|---|
| FIFO or random eviction | A new `EvictionPolicy` type and one case in `NewPolicy`. FIFO's `Access` does nothing. |
| LFU with aging, or W-TinyLFU | A new `EvictionPolicy`. Aging halves every frequency after N accesses, so an old hot key can leave. |
| TTL for each key | `Cache` keeps an expiry time next to each value and treats an expired key as a miss. The policies do not change. |
| Capacity in bytes | `Cache` takes a size function and calls `Evict` in a loop until the new value fits. LFU then uses `lowest()`, because two `Evict` calls run with no `Add` between. |
| `RESIZE n` command | One `Op`, one `grammar` row, one `exec` case, and `Cache.Resize`, which evicts in a loop. The `lowest()` note above applies. |
| `PRINT` command for the order | A separate interface with `Keys()`, which `LRU` and `LFU` implement. `EvictionPolicy` does not change. |
| Eviction callback | `Cache` keeps an `OnEvict` function and calls it after `mu.Unlock`, so a slow callback cannot block other callers. |
| Sharded cache | A wrapper around N `Cache` values; a hash of the key picks one. Each shard evicts on its own. |
| Commands from a file by name | `main` opens the file and passes it to `Run` as an `io.Reader`. `Runner` does not change. |

## 20. Staff-Level Summary

```text
INPUT    DemoScript ── strings.NewReader ──┐
         os.Stdin: person, pipe or file ───┴──► io.Reader       Adapter: the Runner cannot tell them apart
                                                   │
DRIVER   Runner.Run ──► Parse ──► Command ──► exec              Command; a bad line → ERROR, next line
                                                   │
CACHE    Cache: one sync.Mutex, items map[K]V                   values; evict first, then add
                       │
POLICY   EvictionPolicy[K]: keys only                           Strategy, chosen by NewPolicy (Factory)
           ├── LRU: map + list between sentinels                pushFront, unlink, tail.prev: all O(1)
           └── LFU: freq + an LRU for each frequency + minFreq  follow-up: one new file, one factory case
```

### Invariants

1. **Same keys.** After every public call, `Cache.items` and the policy hold exactly the same keys.
2. **Bounded size.** `len(items)` is never above `capacity`, not even inside `Put`, because `Put` evicts before it adds.
3. **A hit is an access.** A `Get` hit and a `Put` on a key in the cache call `Access`; a miss calls nothing.
4. **O(1) calls.** Under both policies, `Get`, `Put` and `Delete` do a fixed number of map and pointer operations and never scan the keys.
5. **One lock.** Only the goroutine that holds `Cache.mu` writes the map or the policy.
6. **A cache that does not know the rule.** `Cache` never reads the order; it only calls the four `EvictionPolicy` methods.
7. **One input path.** Static and dynamic input go through the same `Parse` and `Run`, and a bad line never ends the run.

### Sources

- [LeetCode 146, LRU Cache](https://leetcode.com/problems/lru-cache/): the base problem and the example in `TestLRUCacheLeetCode146`.
- [LeetCode 460, LFU Cache](https://leetcode.com/problems/lfu-cache/): the tie rule and the example in `TestLFUCacheLeetCode460`.
- [Shah, Mitra and Matani, "An O(1) algorithm for implementing the LFU cache eviction scheme"](https://arxiv.org/abs/2110.11602): buckets in a list sorted by frequency.
- [Go `bufio.Scanner`](https://pkg.go.dev/bufio#Scanner): the 64 KB line limit and `Buffer`.
- [Caffeine: Efficiency](https://github.com/ben-manes/caffeine/wiki/Efficiency): W-TinyLFU, an LFU that ages its counts.

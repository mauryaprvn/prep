# Networking problems as DSA

Underneath the networking vocabulary, every one of these interview questions is one of four shapes: an address is a bag of bits, a routing table is a trie, the topology is a graph, and traffic control is a window or a queue. Name the shape and the algorithm is already chosen. The rest of this note walks each shape, starting from the one that hides the most structure behind familiar syntax.

## An IPv4 address is 32 bits wearing dots

`192.168.10.37` looks like four numbers. It is one 32-bit unsigned integer, chopped into four 8-bit octets for humans to read. Once you hold that in your head, every IP question turns into bit work.

![An IPv4 address is 32 bits split into a network prefix and a host part](assets/networking/ip-32-bits.svg)

The `/24` suffix is the whole game. It says the top 24 bits name the *network* and the bottom 8 name the *host* inside it. A subnet mask is just that split written as a number: `/24` is 24 ones followed by 8 zeros, which is `255.255.255.0`. To ask "does this address live in that network?" you AND the address with the mask and compare against the network address. The AND zeroes the host bits, so two addresses in the same `/24` collapse to the same value.

```go
// Pack dotted-decimal into one uint32. The high octet is the most significant.
func ipToUint(ip string) (uint32, bool) {
    parts := strings.Split(ip, ".")
    if len(parts) != 4 {
        return 0, false
    }
    var v uint32
    for _, p := range parts {
        // Reject "", "01", "256", "+7": length and range both matter.
        if len(p) == 0 || len(p) > 3 || (len(p) > 1 && p[0] == '0') {
            return 0, false
        }
        n, err := strconv.Atoi(p)
        if err != nil || n < 0 || n > 255 {
            return 0, false
        }
        v = v<<8 | uint32(n)
    }
    return v, true
}

// prefixLen ones, then zeros. /24 -> 0xFFFFFF00.
func mask(prefixLen int) uint32 {
    if prefixLen == 0 {
        return 0
    }
    return ^uint32(0) << (32 - prefixLen)
}

func sameSubnet(a, b uint32, prefixLen int) bool {
    m := mask(prefixLen)
    return a&m == b&m
}
```

The three details that catch people: leading-zero octets like `01` are invalid IPv4, an all-ones mask is a `>> 0` shift you must special-case at `/0` (shifting a 32-bit value by 32 is undefined in most languages), and the number of usable hosts in a `/n` is `2^(32-n) - 2` because the all-zeros and all-ones host values are reserved. The same validity rules drive LeetCode 93, Restore IP Addresses, which is [backtracking](recursive-patterns.md): try placing each of the three dots after 1, 2, or 3 digits and keep the placements where all four octets are legal. Validating IPv6 (LeetCode 468) is the same parsing job with eight hex groups instead of four decimal octets.

### Turning a range into CIDR blocks (LC 751)

Given a start IP and a count of addresses to cover, emit the fewest CIDR blocks. This is the same lowbit trick as a Fenwick tree. At each step the largest block you may place is limited by two things: how many addresses are left, and the alignment of the current address. An address ending in `...01000` can start a block of at most 8 (its lowest set bit), because a bigger block would have to start on a coarser boundary.

```go
func ipToCIDR(ip string, n int) []string {
    start, _ := ipToUint(ip)
    var out []string
    for n > 0 {
        // Largest aligned block the start allows: its lowest set bit.
        // start == 0 has no set bit, so allow the full 2^32.
        var lowbit uint32 = 1 << 31
        if start != 0 {
            lowbit = start & (^start + 1)
        }
        size := int(lowbit)
        for size > n { // shrink until the block fits inside what's left
            size >>= 1
        }
        prefix := 32 - bits.TrailingZeros32(uint32(size))
        out = append(out, fmt.Sprintf("%s/%d", uintToIP(start), prefix))
        start += uint32(size)
        n -= size
    }
    return out
}
```

Merging or summarizing a set of ranges is the same interval work you already know from line sweep, done on the integer form of the addresses. The only networking-specific twist is printing the result back as `a.b.c.d/n`.

## A routing table is a binary trie

A router holds thousands of prefixes (`10.0.0.0/8`, `10.1.0.0/16`, `10.1.2.0/24`) and for each packet must find the *most specific* one that matches the destination. That is longest-prefix match, and the data structure is a binary trie keyed one address bit at a time: left child for a 0 bit, right child for a 1 bit.

![A routing table is a binary trie; the answer is the deepest prefix on the walk](assets/networking/routing-trie.svg)

Walk the destination's bits from the top. Every node you pass that carries a next hop is a candidate. Keep the deepest one you see. When you run out of bits or hit a dead end, that remembered candidate is the answer. The default route `0.0.0.0/0` sits at the root, so a packet that matches nothing specific still has somewhere to go.

```go
type trieNode struct {
    child   [2]*trieNode
    nextHop string // "" means no prefix ends here
}

type router struct{ root *trieNode }

// Insert prefix given as its high bits (bit 31 first) and a length.
func (r *router) insert(prefix uint32, prefixLen int, hop string) {
    if r.root == nil {
        r.root = &trieNode{}
    }
    node := r.root
    for i := 0; i < prefixLen; i++ {
        b := (prefix >> (31 - i)) & 1
        if node.child[b] == nil {
            node.child[b] = &trieNode{}
        }
        node = node.child[b]
    }
    node.nextHop = hop
}

// Longest-prefix match: deepest node with a next hop on the walk.
func (r *router) lookup(addr uint32) string {
    node, best := r.root, ""
    for i := 0; node != nil; i++ {
        if node.nextHop != "" {
            best = node.nextHop // a match at least this specific
        }
        if i == 32 {
            break
        }
        node = node.child[(addr>>(31-i))&1]
    }
    return best
}
```

This is the [binary-trie section of the trie note](trie-staff-interview-prep-go.md) applied to routing: same walk-by-bit skeleton used for Maximum XOR, except you branch to match rather than to maximize, and you record the deepest terminal instead of a running best. Real routers compress long single-child chains into one edge (a Patricia or radix trie) so lookup cost tracks the number of distinct prefixes, not the full 32 levels. The interview version above is enough to explain the idea and code it under pressure.

## Rate limiting is a window over time

"Allow at most N requests per user per minute." Four standard designs answer this, and they differ only in how honestly they count time.

![Rate limiting: a sliding window counts recent requests; a token bucket meters them](assets/networking/rate-limit-window.svg)

A **fixed-window counter** buckets requests by wall-clock minute and increments a counter. Cheap, but it allows a double burst across the boundary: N at 0:59 and N more at 1:00. A **sliding-window log** fixes that by storing each request's timestamp and dropping any older than `now - W`; the count is then exact but the memory is one entry per request. A **sliding-window counter** interpolates between the current and previous fixed buckets to approximate the log with O(1) memory. A **token bucket** takes a different angle: tokens drip in at a steady rate up to a cap, each request spends one, and an empty bucket means reject. It permits a controlled burst (up to the cap) while holding the long-run average to the drip rate. A **leaky bucket** is the mirror image, draining at a fixed rate to smooth bursts out entirely.

The sliding-window log is the one you code, and it is exactly LeetCode 933, RecentCounter:

```go
// Requests in the last W milliseconds. ping returns the current count.
type RecentCounter struct {
    q []int64
    W int64
}

func (c *RecentCounter) ping(now int64) int {
    c.q = append(c.q, now)
    // Evict everything that slid out the left of the window.
    for c.q[0] < now-c.W {
        c.q = c.q[1:]
    }
    return len(c.q)
}
```

The token bucket is the one you describe for a real service, because it is O(1) memory and needs no per-request log. The trick is that you do not run a background timer to add tokens. You compute how many *would* have dripped in since the last request and add them lazily:

```go
type tokenBucket struct {
    tokens   float64
    cap      float64
    rate     float64 // tokens per second
    lastSeen float64 // seconds
}

func (b *tokenBucket) allow(now float64) bool {
    b.tokens = math.Min(b.cap, b.tokens+(now-b.lastSeen)*b.rate)
    b.lastSeen = now
    if b.tokens >= 1 {
        b.tokens--
        return true
    }
    return false
}
```

LeetCode 362 (Design Hit Counter) is the sliding-window log with a 300-second window, and LeetCode 359 (Logger Rate Limiter) is a fixed-window map from message to next-allowed timestamp. The deeper mechanics of both window styles live in the [sliding window note](sliding-window.md); rate limiting is that pattern pointed at a time axis instead of an array index.

## Buffering and reordering: a ring buffer and a gap

Packets arrive faster than they are processed, so they wait in a fixed-size buffer. Fixed size plus FIFO is a ring buffer: a head index, a tail index, and arithmetic mod capacity. This is LeetCode 622 (Design Circular Queue), covered in depth as [ring buffer in the stack-and-queue note](stack-queue-staff-interview-prep-go.md). The networking reason it is fixed-size is backpressure: a bounded buffer is what forces a fast sender to slow down when the receiver falls behind.

The harder half is ordering. Packets can arrive out of sequence, and TCP must hand bytes to the application in order. The receiver delivers a contiguous run starting at the sequence number it expects next, and parks anything past a gap until the gap fills.

![Packet reassembly: deliver in order, buffer the future, wait on the gap](assets/networking/reassembly-buffer.svg)

Hold out-of-order segments in a map keyed by sequence number. Each time the expected segment arrives, deliver it, then walk forward through the map delivering any segments that are now contiguous, bumping the expected pointer as you go.

```go
type reassembler struct {
    expected int
    buf      map[int]string // seq -> payload waiting for its turn
    out      []string
}

func (r *reassembler) receive(seq int, payload string) {
    if seq < r.expected {
        return // duplicate or already delivered
    }
    r.buf[seq] = payload
    // Drain the contiguous run that now starts at expected.
    for {
        p, ok := r.buf[r.expected]
        if !ok {
            break // hit the gap; wait for it
        }
        r.out = append(r.out, p)
        delete(r.buf, r.expected)
        r.expected++
    }
}
```

If segments carry arbitrary sequence numbers rather than consecutive integers, swap the map for a min-heap ordered by sequence, and pop while the top equals the expected value. That is the same "deliver the ready prefix, wait on the gap" invariant with a [priority queue](priority-queue.md) doing the ordering.

## Caches are recency or frequency order, plus a clock

DNS resolvers, CDN edges, and proxies all cache. The interview cache is LRU: fixed capacity, evict the least recently used entry on overflow. The problem is holding two orders at once, fast lookup by key and fast reordering by recency, so you combine two structures: a hash map for O(1) find and a doubly linked list for O(1) reordering.

![An LRU cache is a hash map into a doubly linked list ordered by recency](assets/networking/lru-list.svg)

The list runs most-recently-used at the front to least-recently-used at the tail. A `get` finds the node through the map, unlinks it, and splices it to the front. A `put` past capacity drops the tail. Dummy head and tail sentinels are the detail that keeps the pointer surgery from ever touching nil.

```go
type node struct {
    key, val   int
    prev, next *node
}

type LRUCache struct {
    cap        int
    m          map[int]*node
    head, tail *node // sentinels: head.next is MRU, tail.prev is LRU
}

func Constructor(capacity int) LRUCache {
    h, t := &node{}, &node{}
    h.next, t.prev = t, h
    return LRUCache{cap: capacity, m: map[int]*node{}, head: h, tail: t}
}

func (c *LRUCache) remove(n *node) {
    n.prev.next, n.next.prev = n.next, n.prev
}

func (c *LRUCache) pushFront(n *node) {
    n.prev, n.next = c.head, c.head.next
    c.head.next.prev, c.head.next = n, n
}

func (c *LRUCache) Get(key int) int {
    n, ok := c.m[key]
    if !ok {
        return -1
    }
    c.remove(n)
    c.pushFront(n) // touching it makes it most recent
    return n.val
}

func (c *LRUCache) Put(key, val int) {
    if n, ok := c.m[key]; ok {
        n.val = val
        c.remove(n)
        c.pushFront(n)
        return
    }
    if len(c.m) == c.cap {
        lru := c.tail.prev
        c.remove(lru)
        delete(c.m, lru.key) // evict the tail
    }
    n := &node{key: key, val: val}
    c.pushFront(n)
    c.m[key] = n
}
```

LFU (LeetCode 460) swaps the recency order for a frequency order: keep a map from frequency to a list of keys at that frequency, and track the minimum frequency so eviction is still O(1). A TTL cache adds a clock: store an expiry time with each entry and treat an expired entry as absent on read (lazy expiry), optionally sweeping with a min-heap of expiry times so memory does not grow with dead keys. That expiry-time-as-key idea is the same one behind LeetCode 981, Time-Based Key-Value Store.

## Load balancing: consistent hashing and weighted choice

Two different questions hide under "which server handles this?"

**Where does this key live, across a changing set of servers?** Naive `hash(key) % N` remaps almost every key when N changes, which for a cache means a stampede of misses. Consistent hashing hashes both keys and servers onto one ring and assigns each key to the first server clockwise from it.

![Consistent hashing: keys walk clockwise to the next node; removing a node moves only its arc](assets/networking/consistent-hash-ring.svg)

Add or remove a server and only the arc between it and its neighbor is reassigned, about `1/N` of the keys, instead of all of them. Implementation is a sorted slice of hash positions plus a binary search for the first position at or after the key's hash, wrapping to the start of the ring when the key sits past the last server.

```go
type hashRing struct {
    points []uint32          // sorted hash positions on the ring
    owner  map[uint32]string // position -> server
    vnodes int
}

func (r *hashRing) add(server string) {
    for i := 0; i < r.vnodes; i++ { // virtual nodes even out the load
        h := hash(fmt.Sprintf("%s#%d", server, i))
        r.points = append(r.points, h)
        r.owner[h] = server
    }
    sort.Slice(r.points, func(i, j int) bool { return r.points[i] < r.points[j] })
}

func (r *hashRing) get(key string) string {
    h := hash(key)
    i := sort.Search(len(r.points), func(i int) bool { return r.points[i] >= h })
    if i == len(r.points) {
        i = 0 // wrapped past the last point, back to the first
    }
    return r.owner[r.points[i]]
}
```

A single hash position per server clumps the load unevenly, so each server is placed at many virtual positions to smooth the distribution. That is the one line people forget.

**Given weights, which server gets this request?** Weighted random selection is a prefix-sum plus a binary search, exactly LeetCode 528. Build the running totals of the weights once, draw a random number in `[0, total)`, and binary-search for the bucket it lands in. Plain round-robin is a counter mod N; weighted round-robin walks the same prefix sums deterministically. Power-of-two-choices samples two servers at random and picks the less loaded one, which flattens tail latency for almost the cost of random.

## Domains and URLs are string parsing

A URL or a domain is a delimited string, and the questions are counting and grouping problems on its parts.

LeetCode 811 (Subdomain Visit Count) is the representative one: `900 discuss.leetcode.com` also counts as 900 visits to `leetcode.com` and to `com`. Split on dots and credit every suffix.

```go
func subdomainVisits(cpdomains []string) []string {
    count := map[string]int{}
    for _, cp := range cpdomains {
        sp := strings.Fields(cp)
        n, _ := strconv.Atoi(sp[0])
        domain := sp[1]
        // Credit the full domain and every parent suffix.
        for i := 0; i < len(domain); i++ {
            if i == 0 || domain[i-1] == '.' {
                count[domain[i:]] += n
            }
        }
    }
    out := make([]string, 0, len(count))
    for d, c := range count {
        out = append(out, fmt.Sprintf("%d %s", c, d))
    }
    return out
}
```

Encoding a short URL (LeetCode 535) is a map from a generated key to the long URL, usually a base-62 encoding of an incrementing id or a hash. Parsing a URL into scheme, host, path, and query is straightforward `Split` work; the trap is that the query string is a multimap, since `?a=1&a=2` is legal.

## Concurrency: the locks inside one server

A server that never blocks a fast producer on a slow consumer needs a bounded blocking queue (LeetCode 1188): a ring buffer guarded by a mutex and two condition variables, one for "not full" and one for "not empty." Producers wait on not-full, consumers wait on not-empty, and each signals the other after it acts. This is the same backpressure the packet buffer gave us, now enforced with locks instead of dropped packets.

The multithreaded web crawler (LeetCode 1242) is a BFS whose frontier is shared across worker goroutines: a concurrent visited set to avoid crawling a page twice, a hostname filter so the crawl stays on one domain, and a wait group to know when the frontier is drained. The graph shape is ordinary BFS; the difficulty is entirely in the synchronization. The smaller ordering puzzles (Print in Order, Building H2O, Dining Philosophers) are drills on the same primitives: mutexes, condition variables, and semaphores.

## Protocols are state machines

A connection is a finite-state machine, and "simulate the protocol" means "walk the machine and reject any message the current state does not allow." The TCP three-way handshake is the canonical small one.

![The TCP three-way handshake is a small state machine on each side](assets/networking/tcp-handshake.svg)

Each side holds a state and a transition table. The client goes CLOSED, SYN_SENT, ESTABLISHED; the server goes LISTEN, SYN_RCVD, ESTABLISHED. A message that does not match a legal edge out of the current state is a protocol error, which is precisely how you validate a trace of packets. Two related simulations reuse graph tools you already have: detecting a routing loop is [cycle detection](graphs/02-ordering-and-cycles.md) on the directed forwarding graph, and a traceroute or a hop-count-limited reach is BFS counting layers.

## The network is a graph

The topology itself (routers and links, or hosts and connections) is a weighted graph, and the classic "network" problems are graph algorithms with networking names. Rather than re-teach them here, here is the map into the graph notes, where each is built up from its invariant.

| You are asked | The shape | Where it is taught |
| --- | --- | --- |
| Time for a signal to reach every node (LC 743, Network Delay Time) | Single-source shortest path, Dijkstra | [graph-3, Dijkstra](graphs/03-shortest-paths.md) |
| Cheapest route within K hops (LC 787, Cheapest Flights) | Shortest path with a hop budget, a TTL | [graph-3, state augmentation](graphs/03-shortest-paths.md) |
| Links whose failure splits the network (LC 1192, Critical Connections) | Bridges, Tarjan's low-link | [graph-4, Tarjan](graphs/04-connectivity-mst.md) |
| Which hosts are mutually reachable (LC 547, Provinces) | Connected components, union-find | [graph-4, union-find](graphs/04-connectivity-mst.md) |
| Fewest cables to connect everyone (LC 1319, Make Network Connected) | Components minus one, union-find | [graph-4, union-find](graphs/04-connectivity-mst.md) |
| Cheapest backbone linking all nodes (LC 1584) | Minimum spanning tree, Prim or Kruskal | [graph-4, MST](graphs/04-connectivity-mst.md) |
| A routing loop exists | Cycle detection | [graph-2, cycles](graphs/02-ordering-and-cycles.md) |

The one graph question with no home in those notes is **maximum flow**, because it answers a throughput question the shortest-path and MST algorithms cannot: how much traffic can the network carry from source to sink at once, given per-link capacities? The min-cut, the cheapest set of links to cut to sever source from sink, equals the max flow, which is why the same algorithm answers both "how much can we push?" and "where is the bottleneck?"

Edmonds-Karp is the version to know: repeatedly find an augmenting path with BFS and push the bottleneck capacity along it, subtracting from forward edges and adding to reverse edges so later paths can undo an earlier greedy choice. It runs until no augmenting path remains.

```go
// Max flow from s to t. cap[u][v] is remaining capacity on edge u->v.
func maxFlow(cap [][]int, s, t int) int {
    n := len(cap)
    flow := 0
    for {
        // BFS for any s->t path with spare capacity; record parents.
        parent := make([]int, n)
        for i := range parent {
            parent[i] = -1
        }
        parent[s] = s
        q := []int{s}
        for len(q) > 0 && parent[t] == -1 {
            u := q[0]
            q = q[1:]
            for v := 0; v < n; v++ {
                if parent[v] == -1 && cap[u][v] > 0 {
                    parent[v] = u
                    q = append(q, v)
                }
            }
        }
        if parent[t] == -1 {
            return flow // no augmenting path: done
        }
        // Bottleneck along the found path.
        bottleneck := math.MaxInt
        for v := t; v != s; v = parent[v] {
            bottleneck = min(bottleneck, cap[parent[v]][v])
        }
        // Push it: forward edges lose it, reverse edges gain it.
        for v := t; v != s; v = parent[v] {
            cap[parent[v]][v] -= bottleneck
            cap[v][parent[v]] += bottleneck
        }
        flow += bottleneck
    }
}
```

Bipartite matching (assigning requests to servers, or ports to sessions) is this same algorithm on a graph with unit capacities, which is worth remembering because it turns a "maximum assignment" question into a flow you already know how to run.

## Decision summary

| You hear | Reach for |
| --- | --- |
| validate / parse / subnet / CIDR | pack the IP into a uint32, then bit masks and AND |
| longest-prefix match, routing table | binary trie, keep the deepest terminal on the walk |
| rate limit, throttle, N per minute | sliding-window log for exact, token bucket for O(1) |
| packet buffer, fixed capacity, backpressure | ring buffer with head/tail mod capacity |
| in-order delivery, reorder by sequence | expected pointer plus a map or min-heap for the gap |
| cache, evict least recently used, TTL | hash map plus doubly linked list; expiry time for TTL |
| which server owns this key, minimal remap | consistent hashing ring plus binary search |
| weighted server choice | prefix sums of weights plus binary search |
| shortest route, delay, cheapest path | Dijkstra, or Bellman-Ford with a hop budget |
| single point of failure, split the network | bridges and articulation points, Tarjan |
| connect everyone, cheapest backbone | union-find, then MST |
| max traffic, bottleneck cut | max flow equals min cut, Edmonds-Karp |
| validate a packet trace, handshake | finite-state machine, reject illegal transitions |

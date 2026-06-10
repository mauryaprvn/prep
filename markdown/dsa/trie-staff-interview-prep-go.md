# Trie: Staff Interview Prep (Go)

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn the **prefix-path invariant** first, then watch named LeetCode problems fall out as small tweaks to one mechanism.

This note is not a list of problems. The flow is:

```text
invariant -> variation -> why this variation creates the problem -> implementation
```

If the invariant is fuzzy, the code will accidentally work on small inputs and break on the third edge case the interviewer adds. Trie is one of those data structures where the implementation feels trivial *after* the invariant is internalised, and impossible before.

---

## 1. The Trie Invariant

A trie is a tree where **each edge is labeled with one symbol** from the alphabet, and the string at any node is the concatenation of edge labels from the root to that node. One bit per node tells you "yes, the prefix I represent is a stored word."

```text
prefix(N) := concatenation of edge labels from root to N
N.end     := the prefix is a stored word
```

That is the whole data structure. Every operation you will ever write on a trie can be re-derived from those two lines.

![Trie invariant: path = prefix, terminal mark = stored word](assets/trie-staff-interview-prep-go/01-trie-invariant.svg)

Why this is interesting:

- **Two queries collapse into one walk.** "Is `w` stored?" and "is `p` a prefix of any stored word?" follow the same path from root. They only differ in whether the final node must carry the terminal bit.
- **Shared prefixes share memory.** Adding `card` after `car` costs one extra node, not one extra path.
- **Every operation is `O(|w|)` time.** No hashing, no comparisons against unrelated keys, no probability of collision. Compare this to a hash set, where a `startsWith` query is not even expressible.

The cost: memory proportional to the **sum of unique prefixes**, plus a per-node overhead that depends on how you store children (Section 11).

A useful test: if you cannot say in one sentence "this node represents the string `X`, and `end` means `X` is in the set," the code you write will silently use `end` as a "reached the deepest node" bit instead, and `startsWith` will start returning the wrong answer.

---

## 2. The Node and the Walk

In Go, the smallest interview-shaped node is:

```go
type Node struct {
    kids [26]*Node // alphabet = 'a'..'z'
    end  bool
}

type Trie struct {
    root *Node
}

func New() *Trie { return &Trie{root: &Node{}} }
```

Three reusable walks operate on this shape:

| Walk          | Promise                                                      | Used by                                           |
| ------------- | ------------------------------------------------------------ | ------------------------------------------------- |
| `walk(w)`     | return the node at `prefix(w)`, or nil if any edge missing   | search, startsWith, longest prefix                |
| `insert(w)`   | walk and create missing edges, set `end = true` at the last  | Trie.Insert, autocomplete builder, suffix tries   |
| `collect(n)`  | DFS subtree of `n`, emit every string with `end = true`      | Autocomplete, "Suggest products", word listing    |

Almost every trie problem is "do `walk`, then do one extra thing." Internalise the walk first.

```go
// walk returns the node at prefix(w), or nil.
func (t *Trie) walk(w string) *Node {
    cur := t.root
    for i := 0; i < len(w); i++ {
        c := w[i] - 'a'
        if cur.kids[c] == nil {
            return nil
        }
        cur = cur.kids[c]
    }
    return cur
}
```

The contract of `walk` is exact: nil means the prefix does not exist. A non-nil result means every character was found; whether it is a stored word is a separate question.

---

## 3. Variation 1 - Insert: Reuse Shared Prefixes

Insert is `walk` plus "create the child if it is missing." That subtle change is what gives the trie its memory advantage over a hash set.

![Insert walks the existing path and creates only missing children](assets/trie-staff-interview-prep-go/02-insert-walk.svg)

```go
// LeetCode 208: Implement Trie (Prefix Tree)
func (t *Trie) Insert(w string) {
    cur := t.root
    for i := 0; i < len(w); i++ {
        c := w[i] - 'a'
        if cur.kids[c] == nil {
            cur.kids[c] = &Node{}
        }
        cur = cur.kids[c]
    }
    cur.end = true
}
```

The diagram is the proof of correctness: inserting `card` after `{cat, car}` reuses the c-a-r path and only allocates the `d` leaf. The new `end` bit is set on the new leaf, leaving the existing `car*` terminal intact.

Why this matters at staff level:

- A dictionary of N words of length L over alphabet R uses at most `N * L` nodes, but typically far fewer because of shared prefixes.
- The right interview question is "what does the *average* number of nodes look like for your input?" The answer is "sum of distinct prefixes," which is the right framing for memory-bounded systems like type-ahead.

---

## 4. Variation 2 - Search vs StartsWith: Read One Bit Differently

The cleanest demonstration of why the invariant matters. Both operations walk the same trie with the same code; the only difference is whether the terminal bit is consulted at the end.

![Search vs startsWith differs by one bit at the end](assets/trie-staff-interview-prep-go/03-search-vs-startswith.svg)

```go
func (t *Trie) Search(w string) bool {
    n := t.walk(w)
    return n != nil && n.end
}

func (t *Trie) StartsWith(p string) bool {
    return t.walk(p) != nil
}
```

The interview move: when an interviewer asks "now also support `startsWith`," the candidate who internalised the invariant says "that is the same walk without the terminal check," writes one line, and moves on. The candidate who memorised "insert/search" tries to add a second walk and gets tangled.

Subtle point worth saying out loud: `end` is **not** "this node has no children." A node can simultaneously be a terminal *and* an internal node, for example `car*` when `card` is also in the dictionary. The terminal bit and the children are orthogonal.

---

## 5. Variation 3 - Keep Walking After the Prefix: Autocomplete

If `search` stops at the prefix node and reads one bit, **autocomplete keeps going**: it visits the entire subtree under the prefix node and emits every terminal it finds. This is the same `walk` followed by a DFS using the prefix as state.

![Autocomplete: descend to the prefix, then DFS its subtree](assets/trie-staff-interview-prep-go/04-autocomplete-subtree.svg)

```go
// Returns all stored words that start with prefix p, in lexicographic order
// because kids is indexed 0..25.
func (t *Trie) AutoComplete(p string) []string {
    cur := t.walk(p)
    if cur == nil {
        return nil
    }
    var out []string
    var dfs func(n *Node, path []byte)
    dfs = func(n *Node, path []byte) {
        if n.end {
            out = append(out, string(path))
        }
        for c := 0; c < 26; c++ {
            if n.kids[c] != nil {
                dfs(n.kids[c], append(path, byte('a'+c)))
            }
        }
    }
    dfs(cur, []byte(p))
    return out
}
```

Two staff-flavored variants fall out immediately:

- **LeetCode 1268 - Suggest Products.** Walk character by character as the user types. At each step, do a bounded DFS to collect up to 3 lexicographically smallest completions. Same shape, just a cap on `out` and an early return.
- **Top-K most popular completions.** Store a max-heap (or pre-sorted top-K list) at every node. When the user types, walk to the node and read its top-K directly. Update on insert.

The reusable move is *prefix node = entry point*. Anything that asks "for words starting with X, do Y" begins with `walk(X)` and then varies `Y`.

---

## 6. Variation 4 - Match a Wildcard: Branch on '.'

Up to now, every step of the walk has been deterministic: at depth `i` you look at exactly one child. The next variation introduces the first branching walk.

![Wildcard '.' branches into all children](assets/trie-staff-interview-prep-go/05-wildcard-dfs.svg)

The query language adds one symbol, `.`, which matches any single character. The mechanical change is: when the current query character is a wildcard, recurse into **every existing child** and OR the results.

```go
// LeetCode 211: Design Add and Search Words Data Structure
type WordDictionary struct{ root *Node }

func (w *WordDictionary) AddWord(s string) { /* same as Trie.Insert */ }

func (w *WordDictionary) Search(s string) bool {
    var dfs func(n *Node, i int) bool
    dfs = func(n *Node, i int) bool {
        if i == len(s) {
            return n.end
        }
        c := s[i]
        if c == '.' {
            for _, ch := range n.kids {
                if ch != nil && dfs(ch, i+1) {
                    return true
                }
            }
            return false
        }
        nx := n.kids[c-'a']
        return nx != nil && dfs(nx, i+1)
    }
    return dfs(w.root, 0)
}
```

Worst case cost is `O(R^k * |w|)` where `R` is the alphabet size and `k` is the number of wildcards. In practice it is much smaller because most children are nil, so each `.` typically branches a handful of times.

Subtle interview points:

- **The terminal check still runs at depth `len(s)`.** A query like `..` should only match stored 2-letter words, not 3-letter ones. The base case must check `n.end`, not "reached a leaf."
- **A `.` at the end** still consults `n.end` of the chosen child. Do not short-circuit early.

---

## 7. Variation 5 - Stop At The First Terminal: Shortest Matching Prefix

Walk-and-act lets us *change when to stop*. So far we walked the full query and checked at the end. The next problem inverts this: walk the query while watching for the first terminal you cross.

![Replace Words: stop at the first terminal along the walk](assets/trie-staff-interview-prep-go/06-replace-words-stop-first.svg)

**Problem ([LC 648](https://leetcode.com/problems/replace-words/), Replace Words).** Given a dictionary of "roots" and a sentence, replace each word with the shortest root that is a prefix of it. If none, keep the word.

The shape:

- Insert every root into a trie.
- For each word `w` in the sentence, walk `w` character by character. The first node with `end == true` is the shortest matching root. Stop and emit that prefix.
- If you fall off the trie before hitting an `end`, emit `w` unchanged.

```go
// Returns the shortest root in the trie that is a prefix of w, or w itself.
func (t *Trie) ShortestRoot(w string) string {
    cur := t.root
    for i := 0; i < len(w); i++ {
        c := w[i] - 'a'
        if cur.kids[c] == nil {
            return w
        }
        cur = cur.kids[c]
        if cur.end {
            return w[:i+1]
        }
    }
    return w
}
```

The opposite tweak gives *longest* matching prefix: keep walking but remember the deepest terminal seen. This is the building block behind **dictionary tokenisation** and the **Word Break** trie-flavored solution.

```go
// Longest stored prefix of w (used by Word Break / tokenisers).
func (t *Trie) LongestPrefix(w string) string {
    cur := t.root
    best := 0
    for i := 0; i < len(w); i++ {
        c := w[i] - 'a'
        if cur.kids[c] == nil {
            break
        }
        cur = cur.kids[c]
        if cur.end {
            best = i + 1
        }
    }
    return w[:best]
}
```

The interview move is to name the variant explicitly: "this is shortest-prefix" or "this is longest-prefix" before writing code. The base structure is identical; the named variant is a one-line tweak.

---

## 8. Variation 6 - Drive Another Search With Trie State: Word Search II

Up to now the trie has been the only data structure in motion. The next class of problems uses the trie as a **rule book**: another search (grid DFS, recursion over an array) carries a trie pointer in its state, and the trie says "this neighbour is worth exploring."

![Word Search II: grid DFS pruned by trie](assets/trie-staff-interview-prep-go/07-word-search-ii.svg)

**Problem ([LC 212](https://leetcode.com/problems/word-search-ii/), Word Search II).** Given a `m x n` board and a list of words, return all words that can be formed by adjacent (4-directional) paths on the board with no cell reused per word.

Naive: for each word, run grid DFS. Cost `O(words * cells * 4^L)`.

Trie-driven: insert every word into a trie. Run one DFS over the grid that carries a trie node. From cell `(r, c)` you only consider neighbours whose letter is a child of the current trie node. The grid DFS dies as soon as the trie path dies, which is the source of the speedup.

```go
type tnode struct {
    kids [26]*tnode
    word string // non-empty at terminals; carries the actual word for output
}

func insert(root *tnode, w string) {
    cur := root
    for i := 0; i < len(w); i++ {
        c := w[i] - 'a'
        if cur.kids[c] == nil {
            cur.kids[c] = &tnode{}
        }
        cur = cur.kids[c]
    }
    cur.word = w
}

func FindWords(board [][]byte, words []string) []string {
    root := &tnode{}
    for _, w := range words {
        insert(root, w)
    }
    rows, cols := len(board), len(board[0])
    var out []string

    var dfs func(r, c int, n *tnode)
    dfs = func(r, c int, n *tnode) {
        if r < 0 || r >= rows || c < 0 || c >= cols {
            return
        }
        ch := board[r][c]
        if ch == '#' {
            return
        }
        nx := n.kids[ch-'a']
        if nx == nil {
            return
        }
        if nx.word != "" {
            out = append(out, nx.word)
            nx.word = "" // de-dup so the same word is not collected twice
        }
        board[r][c] = '#'
        dfs(r-1, c, nx)
        dfs(r+1, c, nx)
        dfs(r, c-1, nx)
        dfs(r, c+1, nx)
        board[r][c] = ch
    }

    for r := 0; r < rows; r++ {
        for c := 0; c < cols; c++ {
            dfs(r, c, root)
        }
    }
    return out
}
```

Three details worth defending out loud:

- **Why store the word at the terminal instead of an `end` bit?** It removes the need to reconstruct the path string from the DFS stack. The terminal node knows its own string. This is also why we mark `nx.word = ""` after collection: it both deduplicates and lets us *prune* if the subtree becomes empty.
- **Why `'#'` rewriting instead of a `visited` set?** O(1) per cell, no hashing, and the rewrite is automatically undone when DFS returns. The bookkeeping piggybacks on recursion.
- **Optional: pruning empty subtrees.** After collecting a terminal, if the trie node now has no children, the parent edge is dead. Removing it shortens future searches. This is a real interview ask for very large word lists.

The reusable move: **carry the trie pointer as part of the outer search's state**, and let the trie's child existence prune the outer search. Same shape applies to suffix tries over a string for problems like "longest substring that is a dictionary word."

---

## 9. Variation 7 - Change The Alphabet: Binary Trie For Maximum XOR

Until now the alphabet has been a-z. The trie machinery does not care. Change the alphabet to `{0, 1}` and you have a **binary trie**, which is the standard tool for XOR problems.

![Binary trie: greedy walk maximises XOR bit by bit](assets/trie-staff-interview-prep-go/08-binary-trie-xor.svg)

**Problem ([LC 421](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/), Maximum XOR of Two Numbers).** Given an array of integers, find the maximum value of `a XOR b` for any pair.

The trick: insert each number bit-by-bit into a binary trie, MSB first. For a query `x`, greedily pick the **opposite-bit** child at each level when it exists. Each opposite step contributes `1 << i` to the XOR; falling back contributes `0`.

```go
type bnode struct{ kids [2]*bnode }

const B = 31

func insertBits(root *bnode, x int) {
    cur := root
    for i := B; i >= 0; i-- {
        b := (x >> i) & 1
        if cur.kids[b] == nil {
            cur.kids[b] = &bnode{}
        }
        cur = cur.kids[b]
    }
}

func maxXORWith(root *bnode, x int) int {
    cur := root
    best := 0
    for i := B; i >= 0; i-- {
        b := (x >> i) & 1
        want := 1 - b
        if cur.kids[want] != nil {
            best |= 1 << i
            cur = cur.kids[want]
        } else {
            cur = cur.kids[b]
        }
    }
    return best
}

func FindMaximumXOR(nums []int) int {
    root := &bnode{}
    best := 0
    for _, x := range nums {
        insertBits(root, x)
    }
    for _, x := range nums {
        if v := maxXORWith(root, x); v > best {
            best = v
        }
    }
    return best
}
```

Cost: `O(N * B)` per pass, where `B = 31` for 32-bit integers. Much better than the obvious `O(N^2)`.

Staff-level extensions, all from the same shape:

- **Add subtree counts at each node** to answer "how many `y` in the array satisfy `x XOR y >= k`?" by walking the threshold bit-by-bit.
- **Persistent / versioned binary trie** for range XOR queries: each insert creates a copy of the path. The k-th array prefix has its own root. Queries against a range `[l, r]` use root `r` minus root `l - 1` for subtree counts. Common in competitive programming and adversarial interviews.

---

## 10. Variation 8 - Reverse The Direction: Stream of Characters

So far we have inserted forward and walked forward. **What if the *query* arrives in reverse?** A streaming character feed only gives us characters one at a time; we need to know whether some dictionary word equals the *most recent k characters*.

![Stream of characters: reverse-insert + walk backwards](assets/trie-staff-interview-prep-go/09-stream-reverse-insert.svg)

**Problem ([LC 1032](https://leetcode.com/problems/stream-of-characters/), Stream of Characters).** Build a structure that supports `query(c)`: returns true if any dictionary word equals some suffix of the characters seen so far.

The mental flip: rather than maintain a moving set of partial matches forward (Aho-Corasick territory), **insert every dictionary word reversed** into a trie. Now on each `query(c)`, append `c` to a buffer and walk the trie starting from root, consuming the buffer backwards (newest character first). The first terminal you hit confirms a match.

```go
type StreamChecker struct {
    root *Node
    buf  []byte
    max  int // longest reversed word; bound the walk
}

func NewStreamChecker(words []string) *StreamChecker {
    sc := &StreamChecker{root: &Node{}}
    for _, w := range words {
        rev := []byte(w)
        for i, j := 0, len(rev)-1; i < j; i, j = i+1, j-1 {
            rev[i], rev[j] = rev[j], rev[i]
        }
        if len(rev) > sc.max {
            sc.max = len(rev)
        }
        cur := sc.root
        for _, b := range rev {
            c := b - 'a'
            if cur.kids[c] == nil {
                cur.kids[c] = &Node{}
            }
            cur = cur.kids[c]
        }
        cur.end = true
    }
    return sc
}

func (sc *StreamChecker) Query(c byte) bool {
    sc.buf = append(sc.buf, c)
    cur := sc.root
    // walk recent characters backwards, bounded by max word length
    for i := len(sc.buf) - 1; i >= 0 && len(sc.buf)-1-i < sc.max; i-- {
        nx := cur.kids[sc.buf[i]-'a']
        if nx == nil {
            return false
        }
        if nx.end {
            return true
        }
        cur = nx
    }
    return false
}
```

The two staff-level tweaks worth naming:

- **Bounded walk.** The longest dictionary word is the only relevant horizon. The trie itself enforces this because the walk dies once we run past the deepest reversed-word path.
- **Ring buffer.** The buffer can be a circular slice of size `max` to cap memory at `O(max)`. The walk uses modular indexing.

The reusable move: **when the query order is reversed relative to the data, reverse the data on insert** so the walk direction matches the query direction. Same idea behind "Longest Word in Dictionary Through Deleting" and several string DP problems where reversing the string changes the natural direction of the DP.

---

## 11. Representation Tradeoffs: Array vs Map vs Compressed

For staff-level discussion, you should be able to defend the children container as a deliberate choice, not a default.

![Trie representations and tradeoffs](assets/trie-staff-interview-prep-go/10-representation-tradeoff.svg)

| Representation | Memory per node     | Lookup    | Lex order | Best for                                  |
| -------------- | ------------------- | --------- | --------- | ----------------------------------------- |
| `[R]*Node`     | O(R)                | O(1)      | Free      | Small alphabets (a-z, 0-9, bits), dense  |
| `map[T]*Node`  | O(d) (d = degree)   | Avg O(1)  | None      | Unicode, sparse children                  |
| Compressed     | O(d) + label string | O(L)      | Free      | Long shared substrings, IP routing, DBs   |

A few defensible interview answers:

- **"Why `[26]*Node` instead of a map?"** Smaller alphabet means the array is denser; the constant factor on `kids[c]` is 1 pointer load; iteration is naturally sorted. The map's `O(d)` benefit only kicks in for very wide alphabets.
- **"What changes for unicode?"** Switch to `map[rune]*Node`, accept hashing overhead, and lose free lexicographic order.
- **"When would you compress?"** Long shared substrings where most internal nodes have a single child. A radix tree with edge labels `"prefix"` collapses chains. Standard in IP prefix matching, certain in-memory databases, file system path indexes.

The deeper point: the **node shape is independent of the algorithm**. The walks in earlier sections all work over any container that supports "give me child for symbol `c`." Designing your Trie around an interface (or a method set in Go) makes the swap painless.

---

## 12. Delete: Optional But Asked

Most interview tries are insert-only. When delete *is* asked, the bug is almost always over-pruning: deleting a word also wipes another word's path.

![Delete: clear end bit, prune empty leaves on the way up](assets/trie-staff-interview-prep-go/11-delete-cleanup.svg)

The correct shape is post-order: walk down to the terminal, clear `end`, then on the way back up free any node that is neither a terminal nor has children. Stop pruning the moment you hit a node that is still useful.

```go
// Delete removes w from the trie if present. Returns true if w was actually removed.
func (t *Trie) Delete(w string) bool {
    var rec func(n *Node, i int) (bool, bool) // (removed, freeMe)
    rec = func(n *Node, i int) (bool, bool) {
        if i == len(w) {
            if !n.end {
                return false, false // w not present
            }
            n.end = false
            return true, isEmpty(n)
        }
        c := w[i] - 'a'
        ch := n.kids[c]
        if ch == nil {
            return false, false
        }
        removed, freeChild := rec(ch, i+1)
        if !removed {
            return false, false
        }
        if freeChild {
            n.kids[c] = nil
        }
        return true, !n.end && isEmpty(n)
    }
    removed, _ := rec(t.root, 0)
    return removed
}

func isEmpty(n *Node) bool {
    for _, ch := range n.kids {
        if ch != nil {
            return false
        }
    }
    return true
}
```

Two questions an interviewer often asks:

- **"What if the word does not exist?"** `rec` returns `false` early, no mutation. The `removed` channel is what guards the cleanup.
- **"What if `w` is a prefix of another word, like `delete("car")` when `card` exists?"** The base case clears `end` but `isEmpty(n)` is false (the `d` child still hangs), so we do not free the node. Walking up, the `freeChild` stays false at every level. Correct behavior.

---

## 13. Cross-Cutting Problem Family Map

The named problems below are grouped by which dimension of the invariant they vary.

| Variation dimension                                | Named problems                                                                                                       |
| -------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Walk-and-terminal-check                            | [LC 208](https://leetcode.com/problems/implement-trie-prefix-tree/) Implement Trie, [LC 14](https://leetcode.com/problems/longest-common-prefix/) Longest Common Prefix (multi-trie)                                                       |
| Walk-then-DFS subtree                              | LC 1268 Suggest Products, design autocomplete, top-K completions                                                      |
| Branching on wildcard                              | [LC 211](https://leetcode.com/problems/design-add-and-search-words-data-structure/) Add and Search Word, [LC 720](https://leetcode.com/problems/longest-word-in-dictionary/) Longest Word in Dictionary                                                          |
| Stop at first terminal / track best terminal       | [LC 648](https://leetcode.com/problems/replace-words/) Replace Words, [LC 139](https://leetcode.com/problems/word-break/) Word Break (trie variant), [LC 140](https://leetcode.com/problems/word-break-ii/) Word Break II                                          |
| Trie as rule book for outer DFS                    | [LC 212](https://leetcode.com/problems/word-search-ii/) Word Search II, [LC 425](https://leetcode.com/problems/word-squares/) Word Squares                                                                            |
| Alphabet = bits                                    | [LC 421](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/) Maximum XOR, persistent binary trie for range XOR, [LC 1707](https://leetcode.com/problems/maximum-xor-with-an-element-from-array/) Maximum XOR with element from array                  |
| Reversed insert, suffix matching                   | [LC 1032](https://leetcode.com/problems/stream-of-characters/) Stream of Characters, suffix-aware tokenisers                                                                   |
| Payload propagated up/down                         | [LC 677](https://leetcode.com/problems/map-sum-pairs/) Map Sum Pairs, weighted autocompletes, type-ahead with frequency                                                |
| Compression / radix                                | IP prefix routing, file-system path indexes, certain CDN routing                                                       |
| Delete + ref counting                              | LRU-style auto-completion eviction, [LC 472](https://leetcode.com/problems/concatenated-words/) Concatenated Words (trie + DP)                                              |

Practice strategy: instead of grinding the list, pick **one problem per variation dimension**. The trie part of each is small; the interesting part is recognising which dimension you are being asked about.

---

## 14. Map Sum: Payload On The Path

A short capstone variation that combines two ideas: walk-the-prefix from Section 5, and store payload at every node visited.

**Problem ([LC 677](https://leetcode.com/problems/map-sum-pairs/), Map Sum Pairs).** Support `insert(key, val)` and `sum(prefix)` returning the sum of all values for keys starting with `prefix`. Re-inserting a key overrides the previous value.

The trick: store the **delta** of each insert along the path. Then `sum(prefix)` is `walk(prefix).total`. Each insert is `O(|key|)`, each sum is `O(|prefix|)`.

```go
type msNode struct {
    kids  [26]*msNode
    total int
}

type MapSum struct {
    root *msNode
    have map[string]int // last value seen for each key, to compute delta on re-insert
}

func NewMapSum() *MapSum { return &MapSum{root: &msNode{}, have: map[string]int{}} }

func (m *MapSum) Insert(key string, val int) {
    delta := val - m.have[key]
    m.have[key] = val
    cur := m.root
    for i := 0; i < len(key); i++ {
        c := key[i] - 'a'
        if cur.kids[c] == nil {
            cur.kids[c] = &msNode{}
        }
        cur = cur.kids[c]
        cur.total += delta
    }
}

func (m *MapSum) Sum(prefix string) int {
    cur := m.root
    for i := 0; i < len(prefix); i++ {
        c := prefix[i] - 'a'
        if cur.kids[c] == nil {
            return 0
        }
        cur = cur.kids[c]
    }
    return cur.total
}
```

Two interview-flavored observations:

- **Why store `total` at every node?** Because `sum(prefix)` should not need a subtree DFS. We push the work into insert, which is bounded by `O(|key|)`.
- **Why delta and a side map?** Re-insertion must not double-count. Storing the previous value lets each insert reduce to "what changed?", which is local information.

The same pattern lights up "frequency-aware autocomplete" (store a heap or top-K list at every node), "longest matching prefix with weights," and "trie-backed analytics."

---

## 15. Staff-Level Talking Points

When the trie is on the table, prefer these framings:

- **"Trie trades alphabet width for hash quality."** A hash table over strings depends on the hash function and collision behaviour. A trie hard-codes the structure into the data. For prefix-aware operations there is no contest.
- **"The interesting bit is what you store on the node."** `end` is one bit. Replace it with a count for multiset semantics, a top-K heap for autocomplete, a max-XOR subtree pointer for range queries, the original string for output. The invariant is the same; the payload tells you what problem you are solving.
- **"Trie + outer search" is the staff-level move.** Word Search II, Word Squares, Maximum XOR over a range, all share the pattern of "outer search consults trie for next-move feasibility."
- **Memory matters.** A naive trie over a million English words with `[26]*Node` is roughly `1M * 26 * 8 bytes = ~200MB` upper bound. Switching to a map or compressed trie can shrink that by 5-10x. Mention it before being asked.
- **Concurrency.** Per-node locks defeat the cache wins. For read-heavy workloads, use copy-on-write: rebuild on insert in a separate goroutine, swap the root atomically. For write-heavy, partition the trie by first character into shards.
- **Persistence and snapshots.** Each insert creates `O(|w|)` new nodes if you make the path copy-on-write. The old root remains a valid trie snapshot of the previous state. This is how immutable structures in functional languages, and certain in-memory databases, expose `as-of` queries.

The single insight to leave the interviewer with: a trie is a **prefix index**. Every operation is some way of saying "given a prefix, do X." Everything else is decoration on the same walk.

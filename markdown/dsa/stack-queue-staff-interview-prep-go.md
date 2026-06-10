# Stack And Queue (Non-Monotonic)

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn the two invariants first, then watch every named problem fall out as a one-dimension variation.

This note deliberately excludes:

- monotonic stack and monotonic deque (covered in `monotonic-stack-queue-recreated.md`)
- priority queue / heap (covered in `priority-queue.md`)
- sliding window arithmetic (covered in `sliding-window.md`)

What remains is the larger and often under-taught half: stack and queue as **state machines for suspended work and ordered work**. Every problem in this note is built by tweaking *one* of:

```text
what a frame holds   |  when a frame is created   |  when a frame is committed
what FIFO order means|  what counts as a "step"   |  what the frontier represents
```

The flow is the same one used across the DSA folder:

```text
invariant -> variation -> why this variation creates the problem -> implementation
```

---

## Part I: Stack

### S0. Stack: Definition And Invariant

A stack is not "a list with `Push` and `Pop`". For interview reasoning, treat it as:

> A stack is a **stand of suspended work**. Each entry is a piece of work that cannot be finished yet because its closing event has not arrived.

A `Push` says: "open a new piece of work, deeper than the last."
A `Pop` says: "the closing event for the top frame just arrived; commit it and merge its result into the parent."

That single sentence drives every stack problem in this note. The interesting variations come from changing **what a frame holds** and **what event closes it**.

![Stack as suspended work](assets/stack-queue-staff-interview-prep-go/stack-as-suspended-work.svg)

Three habits to lock in early:

- **Store indexes, not values**, when the input is an array. Indexes give you positions, distances, widths, and the ability to write back into a result array without searching.
- **Decide the frame schema before you write a loop.** A frame can be a char, an int, a struct `{ count, partial, op }`, or a triple `{row, col, dir}`. The schema is the algorithm.
- **A pop is a proof, not a deletion.** Name what the pop proves before you write it: "this `(` just closed", "this number just got its operator applied", "this asteroid was destroyed".

```go
// The canonical Go stack. No package needed. Slice + append + reslice.
st := []int{}            // stack of ints
st = append(st, x)       // push
top := st[len(st)-1]     // peek
st = st[:len(st)-1]      // pop
empty := len(st) == 0
```

For frames that are structs, define a small named type at the top of the function. It is far easier to read than `[]struct{...}` literals:

```go
type frame struct {
    prevString []byte
    prevK      int
}
var st []frame
```

---

### S1. Pairing — One Symbol Closes Another

**What we tweak:** the frame schema is the *opener*; the closing event is "I see your matching closer".

This is the simplest possible stack problem family. The frame holds nothing except identity, and the pop happens the moment the matching closer arrives.

![Bracket pairing pop](assets/stack-queue-staff-interview-prep-go/bracket-pairing.svg)

**Problem set created**

- [LC 20](https://leetcode.com/problems/valid-parentheses/) Valid Parentheses
- [LC 921](https://leetcode.com/problems/minimum-add-to-make-parentheses-valid/) Minimum Add to Make Parentheses Valid (counting variant)
- [LC 1249](https://leetcode.com/problems/minimum-remove-to-make-valid-parentheses/) Minimum Remove to Make Valid Parentheses (index variant)
- [LC 1614](https://leetcode.com/problems/maximum-nesting-depth-of-the-parentheses/) Maximum Nesting Depth of the Parentheses (depth-only variant)

The single decision in this family is *what the stack stores*. The choice falls out of what you must report:

| You must report             | Stack stores  | Why                                            |
| --------------------------- | ------------- | ---------------------------------------------- |
| valid / invalid             | open chars    | enough to verify last opener matches           |
| count of insertions/deletes | open chars    | balance == `len(st)` after scan                |
| which positions to drop     | **indexes**   | you must mutate the original string by index   |
| max depth                   | nothing — int | depth = peak of a counter, no real stack used  |

LC 20 is the textbook case:

```go
func isValid(s string) bool {
    pair := map[byte]byte{')': '(', ']': '[', '}': '{'}
    var st []byte
    for i := 0; i < len(s); i++ {
        c := s[i]
        if c == '(' || c == '[' || c == '{' {
            st = append(st, c)
            continue
        }
        if len(st) == 0 || st[len(st)-1] != pair[c] {
            return false
        }
        st = st[:len(st)-1]
    }
    return len(st) == 0
}
```

LC 1249 mutates from the **same algorithm**, only by switching the frame from `byte` to `int`:

```diff
- var st []byte
- st = append(st, c)
- if len(st) == 0 || st[len(st)-1] != pair[c] { return false }
- st = st[:len(st)-1]
+ var st []int       // indexes of unmatched '('
+ remove := make(map[int]bool)
+ for i := 0; i < len(s); i++ {
+     switch s[i] {
+     case '(':
+         st = append(st, i)
+     case ')':
+         if len(st) == 0 {
+             remove[i] = true       // unmatched ')'
+         } else {
+             st = st[:len(st)-1]
+         }
+     }
+ }
+ for _, i := range st { remove[i] = true } // unmatched '(' left over
```

The recurring staff-level point: **identity vs position**. If you only need a yes/no, you store identity. If you need to mutate by position, you store an index. Almost every stack interview question hinges on this choice.

---

### S2. Pairing + Per-Frame State — The Frame Carries A Number

**What we tweak:** each frame now carries a *partial answer*; the pop merges the closed frame's answer into the parent frame.

S1 frames were inert. We extend them with one number — usually a count or a score — and define the merge rule.

![Frame carries a partial result](assets/stack-queue-staff-interview-prep-go/frame-carries-partial.svg)

**Problem set created**

- [LC 856](https://leetcode.com/problems/score-of-parentheses/) Score of Parentheses
- [LC 1021](https://leetcode.com/problems/remove-outermost-parentheses/) Remove Outermost Parentheses
- [LC 1190](https://leetcode.com/problems/reverse-substrings-between-each-pair-of-parentheses/) Reverse Substrings Between Each Pair of Parentheses (frame is a `[]byte` partial)

For LC 856, the merge rule is:

```text
"()"   -> 1
"(A)"  -> 2 * A
"AB"   -> A + B
```

Translating this to a stack means: each frame is the running score *inside* the current `(`. A `(` opens a fresh `0`. A `)` closes by computing `max(2*top, 1)` and adding it to the new top.

```go
func scoreOfParentheses(s string) int {
    st := []int{0} // outer "frame" = result so far
    for i := 0; i < len(s); i++ {
        if s[i] == '(' {
            st = append(st, 0)
            continue
        }
        // s[i] == ')'
        inner := st[len(st)-1]
        st = st[:len(st)-1]
        contribution := 1
        if inner > 0 {
            contribution = 2 * inner
        }
        st[len(st)-1] += contribution
    }
    return st[0]
}
```

The reusable move here is the **sentinel base frame**. We push a starting `0` so we never special-case "empty stack" inside the loop. This is one of the most common staff-level tricks: collapse the `if empty { ... }` branch by pushing a sentinel before the loop.

For LC 1190 the frame is a partial `[]byte` instead of a partial `int`, and the merge is "reverse the closed frame and append to the parent":

```diff
- st := []int{0}
- contribution := 1; if inner > 0 { contribution = 2*inner }
- st[len(st)-1] += contribution
+ st := [][]byte{ {} }
+ // on '(' : push fresh []byte{}
+ // on ')' : reverse top, append into parent
+ // on letter c : append c to top
```

Same skeleton. Only the frame *type* and the *merge function* changed. That is the staff-level recognition: this isn't three problems; it's one mechanism with three frames.

---

### S3. Nested Contexts — Frame Carries Multiple Fields

**What we tweak:** the frame becomes a *struct* of `{partial result, pending operator/multiplier, ...}`. Push happens on `(`-like tokens, pop on `)`-like tokens, and the merge is the most expressive part of the algorithm.

This is where stack problems jump in difficulty. The interview signal is whether you can name the frame schema before you write a single line.

![Nested decode frames](assets/stack-queue-staff-interview-prep-go/nested-decode-frames.svg)

**Problem set created**

- [LC 394](https://leetcode.com/problems/decode-string/) Decode String
- [LC 224](https://leetcode.com/problems/basic-calculator/) Basic Calculator (only `+`, `-`, parens)
- [LC 227](https://leetcode.com/problems/basic-calculator-ii/) Basic Calculator II (`+ - * /`, no parens)
- [LC 772](https://leetcode.com/problems/basic-calculator-iii/) Basic Calculator III (`+ - * /` and parens)
- [LC 736](https://leetcode.com/problems/parse-lisp-expression/) Parse Lisp Expression (frame is a scope environment)

For LC 394 the merge rule is "repeat the closed frame's text `k` times and append to the parent":

```text
input: 3[a2[c]]
frames stack grows as we descend; each frame remembers what was already built and what k applies to the next inner block.
```

```go
type frame struct {
    prev []byte // text accumulated before the '['
    k    int   // multiplier that will apply to whatever closes us
}

func decodeString(s string) string {
    var st []frame
    cur := []byte{}
    k := 0
    for i := 0; i < len(s); i++ {
        c := s[i]
        switch {
        case c >= '0' && c <= '9':
            k = k*10 + int(c-'0')
        case c == '[':
            st = append(st, frame{prev: cur, k: k})
            cur = []byte{}
            k = 0
        case c == ']':
            top := st[len(st)-1]
            st = st[:len(st)-1]
            repeated := bytes.Repeat(cur, top.k)
            cur = append(top.prev, repeated...)
        default:
            cur = append(cur, c)
        }
    }
    return string(cur)
}
```

Subtle choice worth saying out loud in an interview:

> "I store `prev` and `k` *at push time*, because at pop time `cur` is the inner result and `k` is the multiplier from the *outer* level. If I stored them at pop time I'd have already lost them."

LC 224 / 227 / 772 use the **same skeleton** with a different frame type:

```text
LC 394 frame:  { prev []byte, k int }                  // textual repeat
LC 224 frame:  { prevSum int, sign int }               // pending '+' or '-' on outer
LC 772 frame:  { prevSum int, sign int }               // same; '*' '/' fold into running term
```

A common, elegant Basic Calculator (handles `+ - * /` and nested parens):

```go
func calculate(s string) int {
    var st []int
    sign := byte('+') // sign that applies to the *next* number
    num := 0
    apply := func(op byte, n int) {
        switch op {
        case '+':
            st = append(st, n)
        case '-':
            st = append(st, -n)
        case '*':
            st[len(st)-1] *= n
        case '/':
            st[len(st)-1] /= n // truncate toward zero per spec
        }
    }
    // sentinel to handle the last number cleanly
    s = s + "+"
    i := 0
    for i < len(s) {
        c := s[i]
        switch {
        case c == ' ':
        case c >= '0' && c <= '9':
            num = num*10 + int(c-'0')
        case c == '(':
            // recurse using a sub-call on the remaining string,
            // OR push (sign, st-length) onto a frame stack and reset.
            j := matchingParen(s, i)
            num = calculate(s[i+1 : j])
            i = j
        default: // operator or sentinel
            apply(sign, num)
            sign = c
            num = 0
        }
        i++
    }
    sum := 0
    for _, v := range st {
        sum += v
    }
    return sum
}
```

The reason `+ - * /` work without precedence parsing is the **stack acts as a partial sum of additive terms**; multiplicative ops fold into the *current top* in O(1). That observation is the staff-level "aha" for this family.

---

### S4. Carry-State Collisions — Pop While The New Element Survives

**What we tweak:** the new element is not just a token to push; it is an active agent that may *destroy* one or more top frames before it lands (or is destroyed itself).

This creates a small loop *inside* the per-element step. Watch out: this is not monotonic — the comparison is asymmetric and stateful, not "smaller-than-x".

![Asteroid collision wave](assets/stack-queue-staff-interview-prep-go/asteroid-collision.svg)

**Problem set created**

- [LC 735](https://leetcode.com/problems/asteroid-collision/) Asteroid Collision
- [LC 2390](https://leetcode.com/problems/removing-stars-from-a-string/) Removing Stars from a String (degenerate case: every star pops one)
- [LC 1209](https://leetcode.com/problems/remove-all-adjacent-duplicates-in-string-ii/) Remove All Adjacent Duplicates in String II (counter on the top frame)
- [LC 1047](https://leetcode.com/problems/remove-all-adjacent-duplicates-in-string/) Remove All Adjacent Duplicates In String (degenerate of LC 1209 with k=2)

For LC 735, the rule is: a positive asteroid moves right, a negative one moves left. They only collide when a negative meets a positive *at the top of the stack*. The smaller one explodes; equal magnitudes explode both.

```go
func asteroidCollision(a []int) []int {
    var st []int
    for _, x := range a {
        alive := true
        for alive && x < 0 && len(st) > 0 && st[len(st)-1] > 0 {
            top := st[len(st)-1]
            switch {
            case top < -x:
                st = st[:len(st)-1] // top dies, x continues
            case top == -x:
                st = st[:len(st)-1] // both die
                alive = false
            default:
                alive = false       // x dies
            }
        }
        if alive {
            st = append(st, x)
        }
    }
    return st
}
```

Subtle point: the **inner while** is what makes this not "amortized once per element". Each element may pop many frames, but every popped frame is paid for by its own push, so the whole pass is still O(n).

LC 1209 is the same skeleton with a different "collision" rule: identical chars *accumulate a counter*, and when the counter hits `k` the top frame is removed:

```diff
- if alive { st = append(st, x) }
+ if len(st) > 0 && st[len(st)-1].ch == c {
+     st[len(st)-1].count++
+     if st[len(st)-1].count == k {
+         st = st[:len(st)-1]
+     }
+ } else {
+     st = append(st, frame{ch: c, count: 1})
+ }
```

The change is structural: the frame becomes `{ ch, count }` instead of `byte`, because we need O(1) access to the running count of identical chars at the top.

---

### S5. Path Normalization — A Pop Means "Step Back"

**What we tweak:** the closing event is a *symbolic* one (`..`, backspace, etc.) instead of a paired character.

Same engine, but now the pop trigger is in-band. The interview check: did you remember the edge cases the spec demands (root, multiple slashes, single dot)?

![Simplify path stack](assets/stack-queue-staff-interview-prep-go/simplify-path.svg)

**Problem set created**

- [LC 71](https://leetcode.com/problems/simplify-path/) Simplify Path
- [LC 844](https://leetcode.com/problems/backspace-string-compare/) Backspace String Compare (two-pointer is faster, but stack is the canonical first answer)
- [LC 1003](https://leetcode.com/problems/check-if-word-is-valid-after-substitutions/) Check If Word Is Valid After Substitutions (`abc` is the closing event)

LC 71:

```go
func simplifyPath(p string) string {
    var st []string
    for _, part := range strings.Split(p, "/") {
        switch part {
        case "", ".":
            // skip
        case "..":
            if len(st) > 0 {
                st = st[:len(st)-1]
            }
        default:
            st = append(st, part)
        }
    }
    return "/" + strings.Join(st, "/")
}
```

The reusable framing is **the stack stores the result, not the input**. Many "string normalization" problems collapse to this when you realize the output is exactly what is left on the stack at the end. That insight applies to S6 too.

---

### S6. Auxiliary Stack — Carry O(1) Side Information

**What we tweak:** we keep the main stack, and add a **parallel stack** that mirrors a derived statistic at every depth. A pop pops both stacks in lock-step.

This pattern is the answer to "design a stack with `getMin` in O(1)" and its cousins.

![Min stack mirror](assets/stack-queue-staff-interview-prep-go/min-stack-mirror.svg)

**Problem set created**

- [LC 155](https://leetcode.com/problems/min-stack/) Min Stack (and the "Max Stack" mirror, [LC 716](https://leetcode.com/problems/max-stack/))
- [LC 1381](https://leetcode.com/problems/design-a-stack-with-increment-operation/) Design a Stack With Increment Operation (lazy increment trick)
- [LC 895](https://leetcode.com/problems/maximum-frequency-stack/) Maximum Frequency Stack (parallel stack *per frequency*)

The Min Stack invariant:

> At every depth, `mins[d]` is the minimum of all elements at depths `<= d`.

That single sentence proves correctness of every operation. Push respects it (`mins.append(min(top, x))`); pop respects it (popping both keeps the invariant for lower depths intact).

```go
type MinStack struct {
    data []int
    mins []int // mins[i] = min of data[0..i]
}

func (s *MinStack) Push(x int) {
    s.data = append(s.data, x)
    if len(s.mins) == 0 || x < s.mins[len(s.mins)-1] {
        s.mins = append(s.mins, x)
    } else {
        s.mins = append(s.mins, s.mins[len(s.mins)-1])
    }
}
func (s *MinStack) Pop()     { s.data = s.data[:len(s.data)-1]; s.mins = s.mins[:len(s.mins)-1] }
func (s *MinStack) Top() int { return s.data[len(s.data)-1] }
func (s *MinStack) GetMin() int { return s.mins[len(s.mins)-1] }
```

Variant that uses O(1) extra **only at duplicate-min depths** (the "lazy" min stack):

```go
// mins only stores values when a new minimum appears; pops only remove if data popped == mins top.
```

LC 895 (Max Frequency Stack) is the same idea generalized: instead of one auxiliary stack you maintain a *family of stacks indexed by frequency*. Pushing increments the element's frequency `f` and appends it to `groups[f]`. Popping always reads the top of `groups[maxFreq]`, then decrements.

```go
type FreqStack struct {
    freq    map[int]int   // value -> current frequency
    groups  map[int][]int // frequency -> stack of values that have reached this freq
    maxFreq int
}

func (f *FreqStack) Push(x int) {
    f.freq[x]++
    g := f.freq[x]
    if g > f.maxFreq { f.maxFreq = g }
    f.groups[g] = append(f.groups[g], x)
}
func (f *FreqStack) Pop() int {
    g := f.groups[f.maxFreq]
    x := g[len(g)-1]
    f.groups[f.maxFreq] = g[:len(g)-1]
    if len(f.groups[f.maxFreq]) == 0 { f.maxFreq-- }
    f.freq[x]--
    return x
}
```

Why does this work? Because each occurrence of an element is pushed onto a *different* group `g = freq[x]` in increasing order. Pops on `groups[maxFreq]` always see the most recent occurrence of the most-frequent element — which is precisely the spec.

---

### S7. Two-Stack Composition — Stack As A Mini-Database

**What we tweak:** we use *two* stacks to simulate something a single stack cannot do alone (FIFO order, two-direction history).

![Queue from two stacks](assets/stack-queue-staff-interview-prep-go/queue-from-two-stacks.svg)

**Problem set created**

- [LC 232](https://leetcode.com/problems/implement-queue-using-stacks/) Implement Queue using Stacks
- [LC 1472](https://leetcode.com/problems/design-browser-history/) Design Browser History (two stacks: back history and forward history)
- [LC 173](https://leetcode.com/problems/binary-search-tree-iterator/) BST Iterator (one stack — covered in S8 — but the "amortized O(1)" pitch is the same idea)

LC 232: `in` accepts pushes; `out` serves pops. When `out` is empty, **drain** `in` into `out` once. Because each element moves at most twice (in→out), every operation is amortized O(1).

```go
type MyQueue struct {
    in, out []int
}
func (q *MyQueue) Push(x int) { q.in = append(q.in, x) }
func (q *MyQueue) move() {
    for len(q.in) > 0 {
        n := len(q.in) - 1
        q.out = append(q.out, q.in[n])
        q.in = q.in[:n]
    }
}
func (q *MyQueue) Pop() int {
    if len(q.out) == 0 { q.move() }
    x := q.out[len(q.out)-1]
    q.out = q.out[:len(q.out)-1]
    return x
}
func (q *MyQueue) Peek() int {
    if len(q.out) == 0 { q.move() }
    return q.out[len(q.out)-1]
}
func (q *MyQueue) Empty() bool { return len(q.in) == 0 && len(q.out) == 0 }
```

The interview reasoning to deliver out loud:

> "Pop is worst-case O(n) when `out` is empty, but amortized O(1) because each element pays for one move from `in` to `out` exactly once. The two-stack trick is the canonical example of amortized analysis."

LC 1472 reuses the same idea: `back` holds the history behind the current page, `fwd` holds the forward history. `Visit(url)` clears `fwd` (you broke the timeline). Going back/forward shuffles between the two stacks.

```go
type BrowserHistory struct {
    back, fwd []string
    cur       string
}
func (b *BrowserHistory) Visit(url string) {
    b.back = append(b.back, b.cur)
    b.cur = url
    b.fwd = b.fwd[:0]
}
func (b *BrowserHistory) Back(steps int) string {
    for steps > 0 && len(b.back) > 0 {
        b.fwd = append(b.fwd, b.cur)
        b.cur = b.back[len(b.back)-1]
        b.back = b.back[:len(b.back)-1]
        steps--
    }
    return b.cur
}
func (b *BrowserHistory) Forward(steps int) string {
    for steps > 0 && len(b.fwd) > 0 {
        b.back = append(b.back, b.cur)
        b.cur = b.fwd[len(b.fwd)-1]
        b.fwd = b.fwd[:len(b.fwd)-1]
        steps--
    }
    return b.cur
}
```

Notice the symmetry: every move pushes the current page onto the *other* stack. That is the invariant that makes both directions correct.

---

### S8. Stack As Explicit Recursion — Iterative Tree And List Walks

**What we tweak:** we simulate the *call stack* of a recursive walk so we can emit values one at a time and pause cleanly between calls.

This family is the bridge from "stack as data structure" to "stack as control flow". Every iterative DFS, every iterator over a tree, every "next-in-order" API is this pattern.

![Iterative inorder pause-resume](assets/stack-queue-staff-interview-prep-go/iterative-inorder.svg)

**Problem set created**

- [LC 94](https://leetcode.com/problems/binary-tree-inorder-traversal/) Binary Tree Inorder Traversal (iterative)
- [LC 144](https://leetcode.com/problems/binary-tree-preorder-traversal/) / [145](https://leetcode.com/problems/binary-tree-postorder-traversal/) Preorder / Postorder Iterative
- [LC 173](https://leetcode.com/problems/binary-search-tree-iterator/) Binary Search Tree Iterator (the streaming version of inorder)
- [LC 341](https://leetcode.com/problems/flatten-nested-list-iterator/) Flatten Nested List Iterator
- [LC 590](https://leetcode.com/problems/n-ary-tree-postorder-traversal/) / [589](https://leetcode.com/problems/n-ary-tree-preorder-traversal/) N-ary Tree Iterative Traversals

For LC 173, the "frame" is a *partially explored ancestor*. A frame on the stack means: "I have already emitted everything in your left subtree, but not you yet."

```go
type BSTIterator struct{ st []*TreeNode }

func Constructor(root *TreeNode) BSTIterator {
    it := BSTIterator{}
    it.pushLeftSpine(root)
    return it
}
func (it *BSTIterator) pushLeftSpine(n *TreeNode) {
    for n != nil {
        it.st = append(it.st, n)
        n = n.Left
    }
}
func (it *BSTIterator) Next() int {
    n := it.st[len(it.st)-1]
    it.st = it.st[:len(it.st)-1]
    it.pushLeftSpine(n.Right)
    return n.Val
}
func (it *BSTIterator) HasNext() bool { return len(it.st) > 0 }
```

Why is this O(1) amortized despite the inner loop? Because every node is pushed exactly once and popped exactly once across the lifetime of the iterator. The stack height is `O(h)`, which is why this is the canonical answer when the interviewer constrains memory to `O(h)` instead of `O(n)`.

LC 341 generalizes the frame from "tree node" to "iterator over a list of nested elements". The pop happens when the top iterator is exhausted; the push happens when the top iterator yields a nested list.

```go
type NestedIterator struct {
    st [][]*NestedInteger // each entry is the *remaining tail* at that depth
}

func ConstructorN(list []*NestedInteger) *NestedIterator {
    return &NestedIterator{ st: [][]*NestedInteger{list} }
}
func (it *NestedIterator) HasNext() bool {
    for len(it.st) > 0 {
        top := it.st[len(it.st)-1]
        if len(top) == 0 {
            it.st = it.st[:len(it.st)-1]
            continue
        }
        head := top[0]
        if head.IsInteger() {
            return true
        }
        // descend into nested list; advance the parent's tail before pushing
        it.st[len(it.st)-1] = top[1:]
        it.st = append(it.st, head.GetList())
    }
    return false
}
func (it *NestedIterator) Next() int {
    it.HasNext() // ensure top is an integer
    top := it.st[len(it.st)-1]
    head := top[0]
    it.st[len(it.st)-1] = top[1:]
    return head.GetInteger()
}
```

The staff-level point worth saying: **the stack here is a stand-in for a generator**. In languages with native coroutines you would `yield`; in Go you maintain the yield-state by hand on a stack. Once you see this, every "design an iterator" question collapses to the same shape.

---

### S9. Stack For Rollback Search — Frame Per Open Event

**What we tweak:** the input is a *log of open/close events*; each open creates a frame that accumulates work, and each close commits that frame's contribution to a global tally.

This is the same engine as S3, but applied to *time-stamped events* instead of characters. The Educative Grokking Patterns book groups these under "stack for state machine"; LeetCode tags them `stack` + `simulation`.

![Exclusive time of functions frames](assets/stack-queue-staff-interview-prep-go/exclusive-time-frames.svg)

**Problem set created**

- LC 636 Exclusive Time of Functions
- LC 591 Tag Validator (frames are open HTML-like tags)
- LC 1106 Parsing A Boolean Expression (frames carry an operator and a list of children)

LC 636: each frame is `{ funcID, startTime }`. When a `start` event arrives, the *currently running* function's running tally must be paused: we add `t - lastEventT` to the top frame and push the new frame. When an `end` event arrives, we add `t - top.start + 1` to the top frame's id and pop.

```go
type frame struct{ id, start int }

func exclusiveTime(n int, logs []string) []int {
    res := make([]int, n)
    var st []frame
    prev := 0
    for _, log := range logs {
        parts := strings.Split(log, ":")
        id, _ := strconv.Atoi(parts[0])
        t, _ := strconv.Atoi(parts[2])
        if parts[1] == "start" {
            if len(st) > 0 {
                res[st[len(st)-1].id] += t - prev
            }
            st = append(st, frame{id, t})
            prev = t
        } else { // end
            top := st[len(st)-1]
            st = st[:len(st)-1]
            res[top.id] += t - prev + 1
            prev = t + 1
        }
    }
    return res
}
```

The subtle bookkeeping is `prev`. It is *not* the start time of the top frame; it is the timestamp where the top frame *resumed* running. That difference is the kind of off-by-one staff candidates are expected to catch unprompted.

---

## Part II: Queue

The queue half of this note begins where the stack half ended: with the same idea of "frames", but with a *different rule for when a frame is committed*. A queue commits frames in the **order they were created**, not the reverse.

### Q0. Queue: Definition And Invariant

> A queue is a **commitment to honor work in arrival order**. Every `Enqueue` schedules a future commitment. Every `Dequeue` proves: "the oldest outstanding commitment has now been honored, and nothing newer has jumped ahead."

The whole BFS family is a corollary of that one sentence: BFS visits nodes in non-decreasing order of distance from the source *because* a queue refuses to let a deeper node finish before a shallower one.

![Queue as time-ordered commitments](assets/stack-queue-staff-interview-prep-go/queue-as-commitments.svg)

In Go, the canonical queue is a slice used as a head-pointered ring or the `container/list` doubly-linked list. For interviews, **a slice with an integer head index** is the right call when the workload is known and bounded; for streaming workloads use a circular buffer or the deque tricks in Q12 / Q17.

```go
// Slice as queue, drop-and-reslice style. Cheap in Go because of slice headers.
q := []int{}
q = append(q, x)         // enqueue
front := q[0]            // peek
q = q[1:]                // dequeue (does NOT free the backing array)
empty := len(q) == 0
```

The reslice form is fine for problems where total enqueues are bounded by `n`. For long-running queues (Q11, Q13) prefer a real ring buffer because reslicing leaks memory.

---

### Q1. Ring Buffer — A Fixed-Capacity Queue

**What we tweak:** the queue has a *fixed capacity* and reuses the underlying array.

This is the foundational design problem; once you've internalized the head/tail/size invariants, every fancier circular structure is a small variation.

![Ring buffer head and tail](assets/stack-queue-staff-interview-prep-go/ring-buffer.svg)

**Problem set created**

- LC 622 Design Circular Queue
- LC 641 Design Circular Deque
- LC 346 Moving Average from Data Stream (degenerate ring; only `size` and `sum` matter)

The ring invariant:

```text
head : index of the oldest element
tail : index where the next enqueue will write
size : number of valid elements
buf  : backing array of length cap

After enqueue: buf[tail] = x; tail = (tail+1) % cap; size++
After dequeue: head = (head+1) % cap; size--
```

```go
type MyCircularQueue struct {
    buf []int
    head, tail, size, cap int
}
func ConstructorCQ(k int) MyCircularQueue {
    return MyCircularQueue{buf: make([]int, k), cap: k}
}
func (q *MyCircularQueue) EnQueue(v int) bool {
    if q.size == q.cap { return false }
    q.buf[q.tail] = v
    q.tail = (q.tail + 1) % q.cap
    q.size++
    return true
}
func (q *MyCircularQueue) DeQueue() bool {
    if q.size == 0 { return false }
    q.head = (q.head + 1) % q.cap
    q.size--
    return true
}
func (q *MyCircularQueue) Front() int {
    if q.size == 0 { return -1 }
    return q.buf[q.head]
}
func (q *MyCircularQueue) Rear() int {
    if q.size == 0 { return -1 }
    return q.buf[(q.tail-1+q.cap)%q.cap]
}
func (q *MyCircularQueue) IsEmpty() bool { return q.size == 0 }
func (q *MyCircularQueue) IsFull() bool  { return q.size == q.cap }
```

Two design choices that interviewers love to probe:

- **Why store `size` instead of deriving it from `head` and `tail`?** Because `head == tail` is ambiguous between empty and full unless you either store `size` *or* sacrifice one slot of capacity. Storing `size` is clearer and uses all `cap` slots.
- **Why is `Rear()` `(tail-1+cap)%cap`?** Because `tail` is the *write* slot, not the last written one. The `+cap` prevents Go's `%` from returning a negative value when `tail == 0`. (Go's `%` follows the sign of the dividend.)

LC 346 is the same engine, with the queue's *job* simplified:

```diff
- maintain head/tail/size and respond to Front/Rear queries
+ maintain a window sum; on overflow, subtract the evicted element from sum
```

```go
type MovingAverage struct {
    buf  []float64
    head, size, cap int
    sum  float64
}
func (m *MovingAverage) Next(v int) float64 {
    fv := float64(v)
    if m.size < m.cap {
        m.buf[(m.head+m.size)%m.cap] = fv
        m.size++
    } else {
        m.sum -= m.buf[m.head]
        m.buf[m.head] = fv
        m.head = (m.head + 1) % m.cap
    }
    m.sum += fv
    return m.sum / float64(m.size)
}
```

The **same** ring invariant is doing all the work; the only new thing is `sum`.

---

### Q2. Time-Window Queue — Evict By Wall Clock, Not By Count

**What we tweak:** the eviction rule is no longer "queue is full" or "window is `k` items wide"; it is "the front is older than `now - W`".

The queue still preserves arrival order, which is what makes the front always be the *oldest* candidate to evict.

![Time-window eviction at front](assets/stack-queue-staff-interview-prep-go/time-window-eviction.svg)

**Problem set created**

- LC 933 Number of Recent Calls
- LC 359 Logger Rate Limiter (queue + map; queue gives O(1) amortized cleanup)
- LC 362 Design Hit Counter
- LC 1610 Maximum Number of Visible Points (sort by angle then sliding window — same shape)

LC 933:

```go
type RecentCounter struct{ q []int }

func (r *RecentCounter) Ping(t int) int {
    r.q = append(r.q, t)
    cutoff := t - 3000
    for len(r.q) > 0 && r.q[0] < cutoff {
        r.q = r.q[1:]
    }
    return len(r.q)
}
```

The reason this is amortized O(1) per `Ping`: every timestamp is enqueued once and dequeued once across the lifetime of the structure. So the inner `for` loop's total work is bounded by total `Ping` calls. This is the same amortized argument as the two-stack queue (S7).

LC 362 introduces a new wrinkle: the spec asks for "hits in the last 5 minutes" with high call volume. Two reasonable designs:

1. **Queue of timestamps** — same as LC 933 but with a 300-second window. Linear in number of hits.
2. **Bucketed circular array of size 300** — each second is one bucket; on `hit(t)`, if `bucket[t%300].time != t`, reset it to `(t, 0)`. On `getHits(t)`, sum buckets whose `time >= t-299`.

The bucketed answer is the staff-level upgrade because it bounds memory regardless of QPS. Interviewers often ask "what if there are 10^6 hits per second" specifically to elicit option 2.

---

### Q3. BFS Frontier — Queue Gives Layered Distance For Free

**What we tweak:** the queue holds *graph nodes to visit*, and the front-to-back order *is* the BFS distance order.

This is the structural reason BFS finds shortest paths in unweighted graphs: a node is dequeued only after every node strictly closer to the source has been dequeued.

![BFS frontier wave](assets/stack-queue-staff-interview-prep-go/bfs-frontier.svg)

**Problem set created**

- LC 102 Binary Tree Level Order Traversal
- LC 199 Binary Tree Right Side View
- LC 1091 Shortest Path in Binary Matrix
- LC 752 Open the Lock (covered more thoroughly in Q5)

Two layout patterns, both worth knowing:

**Pattern A — process one level per outer iteration** (good when you need the level number or the layer's width):

```go
for len(q) > 0 {
    width := len(q)
    for i := 0; i < width; i++ {
        n := q[0]; q = q[1:]
        // ... process n, enqueue children
    }
    level++
}
```

**Pattern B — store distance in the frame** (good when nodes can be enqueued at different levels):

```go
type frame struct{ node *TreeNode; d int }
q := []frame{{root, 0}}
for len(q) > 0 {
    f := q[0]; q = q[1:]
    // ...
}
```

Pattern A produces tight code for "level k" problems; Pattern B is more flexible for grids and state graphs. Use the one that matches the question being asked.

LC 1091 (Shortest Path in Binary Matrix) is the canonical grid BFS:

```go
func shortestPathBinaryMatrix(g [][]int) int {
    n := len(g)
    if g[0][0] == 1 || g[n-1][n-1] == 1 { return -1 }
    type cell struct{ r, c, d int }
    q := []cell{{0, 0, 1}}
    g[0][0] = 1 // mark visited in-place
    dirs := [8][2]int{{-1,-1},{-1,0},{-1,1},{0,-1},{0,1},{1,-1},{1,0},{1,1}}
    for len(q) > 0 {
        f := q[0]; q = q[1:]
        if f.r == n-1 && f.c == n-1 { return f.d }
        for _, d := range dirs {
            nr, nc := f.r+d[0], f.c+d[1]
            if nr >= 0 && nr < n && nc >= 0 && nc < n && g[nr][nc] == 0 {
                g[nr][nc] = 1
                q = append(q, cell{nr, nc, f.d + 1})
            }
        }
    }
    return -1
}
```

Two staff-level points to surface during the explanation:

- **Mark visited at enqueue time, not at dequeue time.** Otherwise the same cell can be enqueued through multiple neighbors before any of them is processed, blowing up the queue and breaking the distance invariant.
- **Mutating the input grid is acceptable** when the spec doesn't forbid it; it saves an `O(n^2)` `visited` allocation. Mention this aloud — it shows awareness of allocation cost in interview-quality Go.

---

### Q4. Multi-Source BFS — Seed The Queue With All Sources At Once

**What we tweak:** the queue is initialized with *more than one* source, all at distance 0.

This is the moment many candidates miss: it's not multiple BFSes from each source; it's *one* BFS whose initial frontier already contains all sources. The shortest distance to any source falls out for free.

![Multi-source BFS contagion](assets/stack-queue-staff-interview-prep-go/multi-source-bfs.svg)

**Problem set created**

- LC 994 Rotting Oranges
- LC 542 01 Matrix
- LC 286 Walls and Gates
- LC 1162 As Far From Land as Possible

LC 994 — rotting oranges:

```go
func orangesRotting(g [][]int) int {
    rows, cols := len(g), len(g[0])
    type cell struct{ r, c int }
    var q []cell
    fresh := 0
    for r := 0; r < rows; r++ {
        for c := 0; c < cols; c++ {
            switch g[r][c] {
            case 2:
                q = append(q, cell{r, c}) // every rotten cell starts at minute 0
            case 1:
                fresh++
            }
        }
    }
    minutes := 0
    dirs := [4][2]int{{-1,0},{1,0},{0,-1},{0,1}}
    for len(q) > 0 && fresh > 0 {
        width := len(q)
        for i := 0; i < width; i++ {
            f := q[0]; q = q[1:]
            for _, d := range dirs {
                nr, nc := f.r+d[0], f.c+d[1]
                if nr >= 0 && nr < rows && nc >= 0 && nc < cols && g[nr][nc] == 1 {
                    g[nr][nc] = 2
                    fresh--
                    q = append(q, cell{nr, nc})
                }
            }
        }
        minutes++
    }
    if fresh > 0 { return -1 }
    return minutes
}
```

The reason this is *one* BFS, not many: every rotten cell is at distance 0 from the *set* of rotten sources. BFS from a set produces the **minimum** distance to the set, and that minimum is exactly the time the cell becomes rotten.

LC 542 (01 Matrix) is the same skeleton with sources = all the `0`s, and the answer is the distance grid produced by BFS:

```diff
- per-cell answer is "did everything become rotten and when"
+ per-cell answer is "distance from the nearest 0", produced by BFS layer count
```

LC 286 (Walls and Gates) flips the direction: sources = gates (`0`), targets = empty rooms (`INF`). Same multi-source seeding, distance written into the grid as BFS proceeds.

The reusable move: **when a problem asks "for each X, find the nearest Y", flip it to "BFS from all Ys at once, and the distance you record at X is the answer"**. This is the single most underused trick in grid problems.

---

### Q5. State-Graph BFS — Nodes Are Configurations, Not Cells

**What we tweak:** the graph isn't given to us. The "node" is a *string state* or a tuple, and edges are produced by a state-transition function.

The queue's role is unchanged. The only thing that changed is *what counts as a node*.

![State graph BFS](assets/stack-queue-staff-interview-prep-go/state-graph-bfs.svg)

**Problem set created**

- LC 752 Open the Lock
- LC 127 Word Ladder
- LC 773 Sliding Puzzle (state = stringified board)
- LC 909 Snakes and Ladders (state = square index 1..n*n with a teleport)

LC 752: the node is a 4-digit string; the neighbors are 8 strings produced by `±1` on each digit (with wrap-around). Dead ends are an in-set of forbidden states.

```go
func openLock(deadends []string, target string) int {
    dead := map[string]bool{}
    for _, d := range deadends { dead[d] = true }
    if dead["0000"] { return -1 }
    if target == "0000" { return 0 }
    seen := map[string]bool{"0000": true}
    q := []string{"0000"}
    steps := 0
    for len(q) > 0 {
        steps++
        width := len(q)
        for i := 0; i < width; i++ {
            cur := q[0]; q = q[1:]
            for _, nxt := range neighbors(cur) {
                if dead[nxt] || seen[nxt] { continue }
                if nxt == target { return steps }
                seen[nxt] = true
                q = append(q, nxt)
            }
        }
    }
    return -1
}
func neighbors(s string) []string {
    out := make([]string, 0, 8)
    b := []byte(s)
    for i := 0; i < 4; i++ {
        original := b[i]
        for _, delta := range [2]byte{1, 9} { // +1 mod 10, -1 mod 10
            b[i] = (original-'0'+delta)%10 + '0'
            out = append(out, string(b))
        }
        b[i] = original
    }
    return out
}
```

Subtle staff-level remarks:

- **Strings as keys** are the easiest hashable representation in Go for board states. Avoid pointers; the canonical string IS the identity.
- **Bidirectional BFS** doubles the speed when the graph branching factor is high. Word Ladder (LC 127) is the textbook bidirectional case: alternate expanding the smaller frontier from each end and stop when the frontiers meet.

```text
Bidirectional BFS sketch (LC 127):
  begin = {start}
  end   = {target}
  steps = 1
  while begin and end:
    if |begin| > |end|: swap begin, end
    next = {}
    for word in begin:
      for nbr in neighbors(word):
        if nbr in end: return steps + 1
        if nbr in dict and nbr not seen:
          mark seen; add to next
    begin = next
    steps++
```

The win is from the branching factor `b`: unidirectional is `b^d`, bidirectional is `2 * b^(d/2)`.

---

### Q6. Deque And 0-1 BFS — When Two Edge Costs Live On The Same Graph

**What we tweak:** edges are no longer all the same cost. Specifically there are exactly two costs (0 and 1). A plain queue would not preserve the distance invariant; a *deque* does.

A double-ended queue lets us push a 0-cost neighbor at the **front** (it has the same distance as the current node) and a 1-cost neighbor at the **back** (it is one deeper). The result is Dijkstra-quality shortest paths in BFS-quality time.

![0-1 BFS deque](assets/stack-queue-staff-interview-prep-go/zero-one-bfs.svg)

**Problem set created**

- LC 1368 Minimum Cost to Make at Least One Valid Path in a Grid
- LC 2290 Minimum Obstacle Removal to Reach Corner
- LC 1129 Shortest Path with Alternating Colors (queue + per-color visited; not strictly 0-1, but in the same family)

LC 1368: the grid arrows already point one direction; following the arrow costs 0, choosing any other direction costs 1. We want the minimum total cost to reach the bottom-right.

```go
func minCost(grid [][]int) int {
    rows, cols := len(grid), len(grid[0])
    INF := math.MaxInt32
    dist := make([][]int, rows)
    for r := range dist {
        dist[r] = make([]int, cols)
        for c := range dist[r] { dist[r][c] = INF }
    }
    dist[0][0] = 0
    type cell struct{ r, c int }
    dq := []cell{{0, 0}} // use a real deque in production code

    arrowDir := [5][2]int{{}, {0,1}, {0,-1}, {1,0}, {-1,0}} // 1..4
    dirs := [4][2]int{{0,1},{0,-1},{1,0},{-1,0}}
    for len(dq) > 0 {
        f := dq[0]; dq = dq[1:]
        for _, d := range dirs {
            nr, nc := f.r+d[0], f.c+d[1]
            if nr < 0 || nr >= rows || nc < 0 || nc >= cols { continue }
            cost := 1
            if d == arrowDir[grid[f.r][f.c]] { cost = 0 }
            nd := dist[f.r][f.c] + cost
            if nd < dist[nr][nc] {
                dist[nr][nc] = nd
                if cost == 0 {
                    dq = append([]cell{{nr, nc}}, dq...) // push-front
                } else {
                    dq = append(dq, cell{nr, nc})        // push-back
                }
            }
        }
    }
    return dist[rows-1][cols-1]
}
```

The push-front/push-back reslice above is `O(n)` and only acceptable for explanation. For real interview code, use a doubly-linked list or a manually maintained head-pointer ring buffer (Q1).

The invariant that *makes* 0-1 BFS correct is exactly the queue invariant from Q0, generalized: distances in the deque are non-decreasing from front to back, with at most a one-unit gap between front and back. Pushing a 0-cost neighbor at the front keeps it so; pushing a 1-cost neighbor at the back keeps it so.

If the cost set has more than two distinct values, this trick stops working — you'd need a real priority queue (Dijkstra). That's the cleanest mental boundary between this section and the heap note.

---

### Q7. Two-Queue Or Queue+Stack Composition

**What we tweak:** we use *two queues* (or queue + stack) to simulate something a single queue cannot do — usually LIFO order or two-way ordering.

This is the symmetric counterpart of S7.

**Problem set created**

- LC 225 Implement Stack using Queues
- LC 1700 Number of Students Unable to Eat Lunch (FIFO simulation)
- LC 649 Dota2 Senate (two queues: one per party, simulate ban rounds)

LC 225 has two reasonable designs:

**Design A — costly push, cheap pop.** On every `Push(x)`, append `x` then rotate the queue so that `x` is at the front:

```go
type MyStack struct{ q []int }
func (s *MyStack) Push(x int) {
    s.q = append(s.q, x)
    for i := 0; i < len(s.q)-1; i++ {
        s.q = append(s.q, s.q[0])
        s.q = s.q[1:]
    }
}
func (s *MyStack) Pop() int     { v := s.q[0]; s.q = s.q[1:]; return v }
func (s *MyStack) Top() int     { return s.q[0] }
func (s *MyStack) Empty() bool  { return len(s.q) == 0 }
```

**Design B — two queues, dance on push.** Push to the empty queue, then drain the other into it.

Both are O(n) per push, O(1) per pop. Worth knowing both because interviewers sometimes flip the cost direction ("what if pops are more frequent?") and the answer is to flip which side rotates.

LC 649 is the most queue-flavored simulation problem on LeetCode. Maintain `radiant` and `dire` as queues of indexes. The senator at the smaller front index votes first and bans one from the *other* party (whichever's front is closest). The banned senator leaves; the actor re-queues at index `+ n` (so they vote again next round, after newer indices).

```go
func predictPartyVictory(senate string) string {
    var r, d []int
    n := len(senate)
    for i := 0; i < n; i++ {
        if senate[i] == 'R' { r = append(r, i) } else { d = append(d, i) }
    }
    for len(r) > 0 && len(d) > 0 {
        rf, df := r[0], d[0]
        r, d = r[1:], d[1:]
        if rf < df {
            r = append(r, rf+n)
        } else {
            d = append(d, df+n)
        }
    }
    if len(r) > 0 { return "Radiant" }
    return "Dire"
}
```

The whole reason this is a queue problem: we need the senators to **act in arrival order**, then re-enter the back of the line. That is the exact queue invariant.

---

### Q8. Queue As Simulation Of A Conveyor

**What we tweak:** the queue is not a search frontier or a sliding window; it is a *literal physical line*.

These problems look easy until you trip over the "what if every step changes someone's preference" subtlety. The queue invariant — "front is honored first" — keeps you honest.

![Reveal cards in increasing order](assets/stack-queue-staff-interview-prep-go/reveal-cards-conveyor.svg)

**Problem set created**

- LC 950 Reveal Cards in Increasing Order
- LC 1700 Number of Students Unable to Eat Lunch (also fits Q7; the conveyor framing is cleaner)
- LC 933 Number of Recent Calls (covered in Q2 — same engine)

LC 950: given a deck of cards, output an ordering such that the procedure "take top, reveal it; take new top and put it at the bottom; repeat" yields cards in increasing order.

The clean derivation: simulate the **inverse procedure** on a queue of indices. Start with `[0, 1, ..., n-1]` in a queue. For each card in sorted order, dequeue an index, place the card at that index, then dequeue another index and re-enqueue it. The position chosen is exactly the position the procedure would reveal next.

```go
func deckRevealedIncreasing(deck []int) []int {
    sort.Ints(deck)
    n := len(deck)
    q := make([]int, n)
    for i := range q { q[i] = i }
    res := make([]int, n)
    for _, card := range deck {
        idx := q[0]; q = q[1:]
        res[idx] = card
        if len(q) > 0 {
            q = append(q, q[0])
            q = q[1:]
        }
    }
    return res
}
```

The "aha" is that the queue rotation **mirrors** the reveal-and-bottom rotation of the actual procedure. Without naming the inverse, this problem looks impossible; with the queue invariant in mind, it falls out in five lines.

---

## Recap — Pattern Map

Use this as the recall sheet. Every cell is a single-dimension variation away from a neighbor:

| Section | What changed | Frame schema | What a removal proves |
| --- | --- | --- | --- |
| S1 Pairing | nothing | char or index | this `(` just closed |
| S2 Per-frame state | partial result | `{ score }` | inner block scored; merge into parent |
| S3 Nested context | multi-field frame | `{ prev, k }` etc. | inner finished; replay `k` times into parent |
| S4 Carry-state collisions | new element is active | value or `{ ch, count }` | top frame was destroyed (or merged) by current |
| S5 Path normalization | symbolic close events | string segment | step-back consumed one segment |
| S6 Auxiliary stack | parallel stat | mirror stack | derived stat at this depth no longer needed |
| S7 Two-stack composition | two engines | element | element moved to its serving stack |
| S8 Stack as recursion | call frame | tree node / iterator | "I have emitted my left-spine; now me" |
| S9 Rollback search | event log frame | `{ id, start }` | a function ended; commit its time |
| Q1 Ring buffer | fixed capacity | element + indices | oldest commitment honored |
| Q2 Time window | clock-based eviction | `{ ts }` | stale commitment expired |
| Q3 BFS frontier | graph nodes | node or `{ node, d }` | layer at distance d completed |
| Q4 Multi-source BFS | many sources | cell | nearest source found for this cell |
| Q5 State graph | string states | hashable state | shortest transformation found |
| Q6 0-1 BFS deque | two edge costs | cell | distance label finalized |
| Q7 Compositions | two queues / queue+stack | element | LIFO order simulated by FIFO |
| Q8 Conveyor | literal line | element / index | this person/card was honored in line order |

Two memorized lines that recover most of the above on the spot:

- **Stack: a stand of suspended work; a pop is a proof.** Decide what the pop proves, then write the loop.
- **Queue: a commitment to honor work in arrival order; a dequeue is a guarantee.** Decide what the dequeue guarantees, then write the loop.

---

## Interview Framing Cheats

- **"Iterative DFS" or "recursive without recursion"** → S8. Frame schema is the recursion's local state.
- **"Validate / parse / score brackets, parens, calculator, string with `[k][...]`"** → S2 / S3.
- **"Each new element may destroy / merge with old ones"** → S4 (not monotonic — the test is asymmetric and stateful).
- **"Design a stack with O(1) extra metric"** → S6. Auxiliary stack mirrored at each depth.
- **"Implement X using Y"** → S7 / Q7. The trick is amortized analysis, not cleverness.
- **"Shortest in unweighted graph / grid"** → Q3.
- **"For each cell, distance to the nearest X"** → Q4. Multi-source.
- **"Shortest sequence of transformations between two configurations"** → Q5. State graph.
- **"Two edge weights only (0 and 1)"** → Q6. Deque.
- **"Last N events / last W seconds of events"** → Q2.
- **"Simulate a literal line / conveyor / round of voting"** → Q8. Resist the urge to use a heap.

## Practice Prompts

These are deliberately ordered to mirror the section dependencies. Solve them in order; the (n+1)-th problem should feel like a one-line variation of the n-th.

1. LC 20 Valid Parentheses → LC 1249 Minimum Remove to Make Valid → LC 921 Min Add to Make Valid
2. LC 856 Score of Parentheses → LC 1190 Reverse Substrings Between Each Pair of Parens → LC 1021 Remove Outermost
3. LC 394 Decode String → LC 224 Basic Calculator → LC 227 Basic Calculator II → LC 772 Basic Calculator III
4. LC 735 Asteroid Collision → LC 1209 Remove All Adjacent Duplicates II → LC 2390 Removing Stars from a String
5. LC 71 Simplify Path → LC 844 Backspace String Compare (do it once with stack, once with two-pointer)
6. LC 155 Min Stack → LC 716 Max Stack → LC 1381 Stack with Increment → LC 895 Max Frequency Stack
7. LC 232 Queue using Stacks → LC 1472 Browser History
8. LC 94 Inorder iterative → LC 173 BST Iterator → LC 341 Flatten Nested List Iterator
9. LC 636 Exclusive Time of Functions → LC 591 Tag Validator → LC 1106 Parsing A Boolean Expression
10. LC 622 Circular Queue → LC 641 Circular Deque → LC 346 Moving Average
11. LC 933 Recent Counter → LC 362 Hit Counter → LC 359 Logger Rate Limiter
12. LC 102 Level Order → LC 199 Right Side View → LC 1091 Shortest Path in Binary Matrix
13. LC 994 Rotting Oranges → LC 542 01 Matrix → LC 286 Walls and Gates → LC 1162 As Far From Land
14. LC 752 Open the Lock → LC 127 Word Ladder (also bidirectional) → LC 773 Sliding Puzzle
15. LC 1368 Minimum Cost to Make a Valid Path → LC 2290 Minimum Obstacle Removal
16. LC 225 Stack using Queues → LC 649 Dota2 Senate
17. LC 950 Reveal Cards in Increasing Order → LC 1700 Number of Students Unable to Eat Lunch

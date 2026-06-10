# Recursive Patterns

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn the recursion **contract** first, then see named problems as variations of the same mechanism.

This note is not organized as a list of LeetCode problems. The flow is:

```text
contract -> control flow shape -> variation -> problem family -> code
```

Every pattern below answers four questions in order:

1. What does `f(input)` **promise** to return?
2. **When** (pre / post / in / dfs-with-state) does the work happen?
3. **What changes** if we tweak one dimension (state, direction, branching, pruning)?
4. **How** does the code fall out?

If the contract is fuzzy, no amount of code will save the recursion. Most recursion bugs are contract bugs disguised as code bugs.

---

## 1. The Recursion Contract

A recursive function is a **contract you trust before it is implemented**.

```text
f(input) := the answer you want for `input`,
            assuming f works correctly on every strictly smaller input.
```

Three obligations:

| Obligation       | What it means                                                                  |
| ---------------- | ------------------------------------------------------------------------------ |
| Base case        | The smallest inputs where the answer is direct, no further calls.              |
| Recursive case   | Combine answers from one or more strictly smaller subproblems.                 |
| Progress         | Every recursive call must move strictly toward a base case (otherwise: stack). |

The mental move is: **assume the recursion already works on the smaller piece, and only design the combine step.** This is sometimes called the *leap of faith* or *inductive hypothesis*.

![Recursion contract: trust the smaller call](assets/recursive-patterns/contract.svg)

A useful test: if you cannot write the contract as a one-line English sentence, the recursion is not yet designed. Code first leads to off-by-one bugs that look algorithmic but are actually undefined contracts.

```text
maxDepth(root)    := length of longest root-to-leaf path in `root`
lca(root, p, q)   := lowest node in `root` whose subtree contains both p and q
subsets(nums, i)  := all subsets formed from nums[i..]
editDist(i, j)    := min edits to turn s[..i] into t[..j]
```

---

## 2. The Call Stack: What Actually Happens

Recursion is not magic. Every call pushes a **frame** holding local variables and the return address. The base case stops the push. As frames return, they unwind in LIFO order.

![Call stack growing and unwinding](assets/recursive-patterns/call-stack.svg)

Two consequences staff candidates should name out loud:

- **Memory is O(depth), not O(nodes).** A balanced tree has depth `log n`; a skewed tree has depth `n`. Depth, not work, is what overflows the stack.
- **Each frame can do work on the way down (pre) and on the way up (post).** The "shape" of a recursion is decided by *where* you place the work, not by what the function returns.

This is the key intuition that unifies traversals, divide-and-conquer, and backtracking.

---

## 3. Where The Work Happens: Pre, Post, In, And DFS-with-state

Four positions exist inside a recursive function:

```go
func f(node) X {
    // (A) pre-order:  use node before recursing
    L := f(node.left)
    // (B) in-order:   use node between left and right
    R := f(node.right)
    // (C) post-order: combine L and R with node
    return /* (C) */
}
```

A fourth shape adds **state passed down**:

```go
func dfs(node, state) {
    // (D) dfs-with-state: state pushed down, no return value
}
```

![Pre vs in vs post vs dfs-with-state](assets/recursive-patterns/pre-vs-post.svg)

| Shape           | Information flows | Typical problem                 |
| --------------- | ----------------- | ------------------------------- |
| Pre-order       | Parent → child    | Build paths, print tree         |
| In-order        | Left → root → right | BST sorted traversal          |
| Post-order      | Child → parent    | Max depth, diameter, LCA, DP    |
| DFS-with-state  | Parent → child, accumulator threaded | Path sum, backtracking |

**Choose the shape from the contract**, not the other way around:

- If `f(node)` *returns* a number summarizing the subtree → post-order.
- If `f(node)` *appends* to a path while descending → dfs-with-state with backtrack.
- If `f(node)` *visits* nodes in BST sorted order → in-order.

Most "weird recursion" interviews are post-order combine, where each call returns a small struct of metrics for the subtree.

---

## 4. Two Information Flows: Pass-Down vs Return-Up

Independently of pre/post, every recursion either:

- **Passes information down** as arguments (accumulator, path so far, depth, parent value), or
- **Returns information up** as a return value (max depth, count, best path).

![Pass-down vs return-up](assets/recursive-patterns/pass-down-return-up.svg)

Both can coexist. Staff-level fluency is choosing the minimal envelope.

| Problem                       | Pass down                | Return up                       |
| ----------------------------- | ------------------------ | ------------------------------- |
| Path sum exists               | Remaining target         | bool                            |
| All root-to-leaf paths        | Current path slice       | Nothing (write into result)     |
| Max depth                     | Nothing                  | int depth                       |
| Diameter                      | Nothing                  | (height, bestSoFar)             |
| BST validate                  | (lo, hi) bounds          | bool                            |
| Good nodes in tree            | Max-so-far on the path   | int count                       |

Rule of thumb: **if the answer is about a single root-to-leaf walk, pass it down; if it is about combining children, return it up.**

---

## 5. Pattern A: Linear Recursion

**Contract shape:** `f(n)` calls `f(n-1)` once. One recursive call per frame, depth = n.

This is the warm-up shape. The recursion tree is a stick.

![Linear recursion as a stick](assets/recursive-patterns/linear-stick.svg)

**Problem statement: factorial.**

```go
// fact(n) := n!, assuming fact(n-1) is correct.
func fact(n int) int {
    if n <= 1 { return 1 }
    return n * fact(n-1)
}
```

The single recursive call computes the smaller factorial; the combine is one multiplication. Depth is `n`, work is `n`.

**Problem statement: reverse a linked list.**

The contract changes from "compute a number" to "return the new head of the reversed list".

```go
// reverse(head) := head of the reversed sublist starting at `head`.
func reverse(head *Node) *Node {
    if head == nil || head.Next == nil { return head }
    newHead := reverse(head.Next)
    head.Next.Next = head   // make the next node point back to me
    head.Next = nil         // I become the tail
    return newHead
}
```

The leap of faith: assume `reverse(head.Next)` already reversed everything after me. My job is to splice myself onto the end. The post-order line `head.Next.Next = head` is the entire algorithm; everything else is plumbing.

**Problem statement: integer power `x^n`.**

A more interesting linear shape: instead of recursing on `n-1`, recurse on `n/2`. Depth becomes `log n`.

```go
// power(x, n) := x^n, assuming power(x, n/2) is correct.
func power(x float64, n int) float64 {
    if n == 0 { return 1 }
    if n < 0  { return 1 / power(x, -n) }
    half := power(x, n/2)
    if n%2 == 0 { return half * half }
    return half * half * x
}
```

**Why `half * half`?** The exponent rule `x^(a+b) = x^a · x^b` is the entire trick. For even `n`, split the exponent in two equal halves:

```text
x^n  =  x^(n/2 + n/2)  =  x^(n/2) · x^(n/2)  =  half · half
```

For odd `n`, integer division gives `n/2 = (n-1)/2`, so `half · half = x^(n-1)`. One missing `x` makes up the gap:

```text
x^n  =  x^(n-1) · x  =  half · half · x        (when n is odd)
```

The reason this beats `x · x · x · …` (n-1 multiplications) is that **the same `half` is reused for both factors**. We pay for `power(x, n/2)` once and multiply twice, so each recursive level halves the exponent: `n → n/2 → n/4 → … → 1`. Depth is `log₂ n`, and total multiplications are `O(log n)`.

If we instead wrote `power(x, n/2) * power(x, n/2)`, we would make **two** recursive calls per level, recursion tree branches twice, and the work collapses back to `O(n)` — defeating the point. Binding `half` to a local first is the optimization.

The variation that matters here is the **subproblem size**, not the recursion shape. `n/2` → log-depth. Same trick reappears in binary search, merge sort, and segment trees.

---

## 6. Pattern B: Binary Recursion And Tree Post-Order Combine

**Contract shape:** `f(node)` makes two calls (`f(left)`, `f(right)`) and combines.

The recursion tree branches. Depth equals tree height; total work equals number of nodes.

![Binary recursion tree](assets/recursive-patterns/binary-tree.svg)

The canonical post-order template:

```go
func solve(node *T) Result {
    if node == nil { return zero }
    L := solve(node.Left)
    R := solve(node.Right)
    // combine L, R, node into Result
    return combine(L, R, node)
}
```

The art is choosing `Result`. **Return the minimum envelope that lets the parent combine.** A staff-level tell is when a candidate adds a second field to the return value to avoid recomputation.

### B.1 Max depth — one int suffices

```go
// maxDepth(node) := number of nodes on the longest root-to-leaf path in `node`.
func maxDepth(node *T) int {
    if node == nil { return 0 }
    return 1 + max(maxDepth(node.Left), maxDepth(node.Right))
}
```

### B.2 Diameter — return depth, track best as a side effect

The naive contract "return diameter of subtree" does not compose, because the parent's diameter may pass *through* the parent and use both children's depths. So the parent needs **depth**, not diameter, from each child.

```go
// height returns subtree height; best is updated when a candidate diameter
// passes through `node`.
func diameter(root *T) int {
    best := 0
    var height func(n *T) int
    height = func(n *T) int {
        if n == nil { return 0 }
        L := height(n.Left)
        R := height(n.Right)
        if L+R > best { best = L + R }  // path through `n` has L+R edges
        return 1 + max(L, R)
    }
    height(root)
    return best
}
```

The variation: **what the parent needs from the child is not always the final answer.** Return the *composable* quantity (height); track the answer (diameter) as a side effect.

This is the single most important move in tree recursion. [House Robber III](https://leetcode.com/problems/house-robber-iii/), [Binary Tree Maximum Path Sum](https://leetcode.com/problems/binary-tree-maximum-path-sum/), and [Longest Univalue Path](https://leetcode.com/problems/longest-univalue-path/) all use it.

### B.3 Lowest Common Ancestor — the "found-marker" return

```go
// lca(root, p, q) := if both p and q are in the subtree, return their LCA;
//                   else return whichever of p, q is present, or nil.
func lca(root, p, q *T) *T {
    if root == nil || root == p || root == q { return root }
    L := lca(root.Left, p, q)
    R := lca(root.Right, p, q)
    if L != nil && R != nil { return root }   // split → root is LCA
    if L != nil             { return L }
    return R
}
```

The clever bit: the same return value means three different things depending on context (the marker p, the marker q, or the LCA). The invariant — *return whatever is found, or the LCA if both are found* — is exactly what the parent needs to combine.

### B.4 Binary Tree Maximum Path Sum

A path can dip into both children at any single node, but a path that **continues up to the parent** can use only one child.

```go
// gain(n) := max sum of a path that starts at n and goes downward into at
//            most one child. ans is updated when a "dip" path passes through n.
func maxPathSum(root *T) int {
    ans := math.MinInt32
    var gain func(n *T) int
    gain = func(n *T) int {
        if n == nil { return 0 }
        L := max(0, gain(n.Left))   // negative gains are skipped
        R := max(0, gain(n.Right))
        if n.Val + L + R > ans { ans = n.Val + L + R }
        return n.Val + max(L, R)    // only one child can extend upward
    }
    gain(root)
    return ans
}
```

Two recurring tricks: clamp negatives to zero (negative subtree is worse than skipping it), and return the **extendable** value, not the answer.

---

## 7. Pattern C: Divide And Conquer

**Contract shape:** split input into two roughly equal halves, solve each, merge.

The recursion tree is balanced with `log n` depth. Total work is `O(n log n)` when the merge is linear.

![Divide and conquer with linear merge](assets/recursive-patterns/divide-conquer.svg)

### C.1 Merge sort

```go
// sort(a) := returns a sorted permutation of a (or sorts in place).
func mergeSort(a []int) []int {
    if len(a) <= 1 { return a }
    mid := len(a) / 2
    L := mergeSort(a[:mid])
    R := mergeSort(a[mid:])
    return merge(L, R)
}
```

The leap of faith: `L` and `R` are sorted; merging them is a linear two-pointer scan. This is the cleanest example of *the combine step doing all the algorithmic work*; the recursion just gives you sorted halves.

### C.2 Count inversions — combine step earns the answer

```go
// sort(a) returns sorted a and the number of inversions in a.
func count(a []int) ([]int, int) {
    if len(a) <= 1 { return a, 0 }
    mid := len(a) / 2
    L, cL := count(a[:mid])
    R, cR := count(a[mid:])
    merged, cM := mergeCount(L, R)  // counts cross-half inversions
    return merged, cL + cR + cM
}
```

**Why divide-and-conquer is right for inversions:** sorting partitions the inversions into (left-only, right-only, cross-half). The first two are handled by recursion; the cross-half count is exactly what the merge step can collect in linear time. Same pattern: [Count of Smaller Numbers After Self](https://leetcode.com/problems/count-of-smaller-numbers-after-self/), [Reverse Pairs](https://leetcode.com/problems/reverse-pairs/).

### C.3 Quickselect — discard half on every step

For "kth smallest", a sort is `O(n log n)`, but quickselect is `O(n)` average:

```go
// kth(a, k) := the k-th smallest element of a (0-indexed).
func kth(a []int, k int) int {
    p := partition(a)         // returns pivot index after partition
    switch {
    case k == p: return a[p]
    case k < p:  return kth(a[:p], k)
    default:     return kth(a[p+1:], k-p-1)
    }
}
```

Variation against merge sort: **we only recurse into one side**. Recurrence `T(n) = T(n/2) + O(n)` ⇒ `O(n)` average. The trick that staff interviewers look for: *what makes this faster than merge sort is that one of the recursive branches is dropped.*

---

## 8. Pattern D: Backtracking — Choose, Explore, Unchoose

**Contract shape:** `dfs(state)` extends a partial solution by trying each candidate, recurses, then undoes the change.

The recursion tree is a **decision tree**. Each node is a partial solution; each edge is one choice. The leaves are full solutions.

![Backtracking decision tree](assets/recursive-patterns/backtracking-tree.svg)

The template never changes:

```go
func backtrack(state) {
    if isComplete(state) {
        emit(state)
        return
    }
    for _, choice := range candidates(state) {
        if !feasible(state, choice) { continue }   // pruning
        apply(state, choice)
        backtrack(state)
        undo(state, choice)                        // critical
    }
}
```

The `undo` is what distinguishes backtracking from a plain DFS that writes once. Without it, the state at sibling branches is contaminated by the previous branch.

### D.1 Subsets — include / exclude tree

**Problem statement.** Given `nums` (distinct), return all [Subsets](https://leetcode.com/problems/subsets/).

This is the simplest backtracking shape: at index `i`, **include `nums[i]` or skip it**. The tree is binary; leaves are subsets.

![Subset include / exclude tree](assets/recursive-patterns/subset-include-exclude.svg)

```go
// subsetsFrom(i) emits every subset using a subset of nums[i..].
func subsets(nums []int) [][]int {
    var out [][]int
    var cur []int
    var dfs func(i int)
    dfs = func(i int) {
        if i == len(nums) {
            cp := append([]int(nil), cur...)
            out = append(out, cp)
            return
        }
        // exclude
        dfs(i + 1)
        // include
        cur = append(cur, nums[i])
        dfs(i + 1)
        cur = cur[:len(cur)-1]   // undo
    }
    dfs(0)
    return out
}
```

**Why copy `cur` before emitting:** `cur` is a shared slice mutated as we recurse. Emitting `cur` directly would store a pointer that later mutations overwrite. The copy is the silent staff-level detail.

A loop-based variant generalizes to **[Combinations](https://leetcode.com/problems/combinations/)** by picking the next index strictly greater than the previous:

```go
// combinationsFrom(start, k) emits all k-sized combinations from nums[start..].
func combine(n, k int) [][]int {
    var out [][]int
    var cur []int
    var dfs func(start int)
    dfs = func(start int) {
        if len(cur) == k {
            out = append(out, append([]int(nil), cur...))
            return
        }
        // prune: not enough elements left to reach size k
        for i := start; i <= n - (k - len(cur)) + 1; i++ {
            cur = append(cur, i)
            dfs(i + 1)
            cur = cur[:len(cur)-1]
        }
    }
    dfs(1)
    return out
}
```

![Combinations loop: picks, not-picks, and pruning](assets/recursive-patterns/combinations-loop.svg)

**Where is "pick" and "not-pick" hiding in this loop form?** The subsets version had two explicit branches: one recursive call for *exclude*, one for *include*. The loop version folds those two branches together, but they are still there — just rewritten:

```text
subsets (binary form)            combinations (loop form)
-----------------------------    --------------------------------------
exclude nums[i]: dfs(i+1)        skip i: the loop increments i to i+1
include nums[i]: take + dfs(i+1) take i: append nums[i], dfs(i+1), pop
```

In the loop, **each iteration is one "pick" decision**. The choice we are making at depth `d` is *which* index to commit to as the next chosen element, not *whether* to include `nums[start]`. Every index between `start` and the loop's upper bound that we walk past **without entering its body** corresponds to a "not-pick". When we eventually enter the body at some index `i`, that is the "pick", and recursion advances to `i+1` (skipping `start..i`).

So a single call to `dfs(start)` enumerates *all* ways to pick the next chosen element from `nums[start..]`. The pop after the recursive call is the unchoose, exactly as in the binary form.

This reframing matters because combinations require **strictly increasing indexes** (a combination is an unordered subset, so we canonicalize order by indexing forward). Passing `i+1` (not `start+1`) into the next call is how we guarantee no index is ever revisited.

**Why the pruning bound `i <= n - (k - len(cur)) + 1`?** We need `k - len(cur)` more elements before we can emit a result. If we start the next pick at index `i`, the remaining pool is `nums[i..n]`, of size `n - i + 1`. Feasibility requires:

```text
n - i + 1  ≥  k - len(cur)
⇔   i      ≤  n - (k - len(cur)) + 1
```

Any `i` past that bound leaves too few elements to ever fill `cur` to size `k`, so every branch from there is guaranteed to dead-end at the base case without emitting. Walking those branches is pure waste — exponential leaves with zero output. The bound cuts them off **at the loop level**, not inside the recursive call, which is why the savings compound.

Concretely, for `n=6, k=4` with `cur=[]`:

```text
without pruning: i ranges 1..6  (6 starting choices)
with    pruning: i ranges 1..3  (since i ≤ 6 - 4 + 1 = 3)
```

i = 4, 5, 6 can never lead to a 4-element combination; we never visit them. The pruning `i <= n - (k - len(cur)) + 1` is the difference between an `O(2^n)` brute force and an `O(C(n,k) · k)` enumeration. Staff-level interviewers expect candidates to prune the for-loop bounds, not only inside `feasible()`.

### D.2 [Subsets II](https://leetcode.com/problems/subsets-ii/) — duplicates and the "skip-equal-at-same-depth" trick

**Problem statement.** `nums` may contain duplicates; return all unique subsets.

If we treat positions as choices, `[1,1,2]` would generate `[1₁]` and `[1₂]` as two subsets. The fix: sort, then **at any given recursion depth, the first occurrence of a value may be chosen; later equal duplicates at the *same depth* must be skipped.**

```go
sort.Ints(nums)
var dfs func(start int)
dfs = func(start int) {
    out = append(out, append([]int(nil), cur...))
    for i := start; i < len(nums); i++ {
        if i > start && nums[i] == nums[i-1] { continue }  // skip dup at same depth
        cur = append(cur, nums[i])
        dfs(i + 1)
        cur = cur[:len(cur)-1]
    }
}
```

**Why `i > start`, not `i > 0`:** duplicates *within the same branch* are fine (they form `[1,1]`). Duplicates *as the next sibling at the same depth* are what create identical subsets. `i > start` distinguishes "I am the first choice at this depth" from "I am a later sibling".

### D.3 [Permutations](https://leetcode.com/problems/permutations/) — visited set or in-place swap

Two contracts give two implementations:

**(a) Visited array.** `dfs(cur)` extends `cur` by any unused element.

```go
used := make([]bool, len(nums))
var dfs func()
dfs = func() {
    if len(cur) == len(nums) {
        out = append(out, append([]int(nil), cur...))
        return
    }
    for i := 0; i < len(nums); i++ {
        if used[i] { continue }
        used[i] = true
        cur = append(cur, nums[i])
        dfs()
        cur = cur[:len(cur)-1]
        used[i] = false
    }
}
```

**(b) In-place swap.** `dfs(i)` swaps `nums[i]` with every later position, recurses, swaps back. Saves the visited array.

```go
var dfs func(i int)
dfs = func(i int) {
    if i == len(nums) {
        out = append(out, append([]int(nil), nums...))
        return
    }
    for j := i; j < len(nums); j++ {
        nums[i], nums[j] = nums[j], nums[i]
        dfs(i + 1)
        nums[i], nums[j] = nums[j], nums[i]   // undo
    }
}
```

![Permutation swap recursion](assets/recursive-patterns/permutation-swap.svg)

The two contracts trade space for clarity: (a) is easier to extend to duplicates ([Permutations II](https://leetcode.com/problems/permutations-ii/)), (b) is `O(1)` extra space beyond the call stack and output.

For Permutations II (duplicates) with the visited-array shape, the same-depth skip trick reappears:

```go
sort.Ints(nums)
// inside the loop:
if used[i] { continue }
if i > 0 && nums[i] == nums[i-1] && !used[i-1] { continue }
```

**Why `!used[i-1]`:** we want to "use duplicates in order". If the previous equal value is unused at this depth, picking the current one would produce a permutation already generated by an earlier branch.

### D.4 [N-Queens](https://leetcode.com/problems/n-queens/) — pruning is the algorithm

**Problem statement.** Place `n` non-attacking queens on an `n × n` board.

The decision per row: "which column for this row's queen?". The feasibility check kills most branches early.

![N-Queens pruning](assets/recursive-patterns/nqueens-pruning.svg)

```go
// Track which columns / diagonals / anti-diagonals are already attacked.
cols := make([]bool, n)
d1   := make([]bool, 2*n)   // r - c + n
d2   := make([]bool, 2*n)   // r + c

var dfs func(r int)
dfs = func(r int) {
    if r == n {
        emit(/* current placement */)
        return
    }
    for c := 0; c < n; c++ {
        if cols[c] || d1[r-c+n] || d2[r+c] { continue }
        cols[c], d1[r-c+n], d2[r+c] = true, true, true
        dfs(r + 1)
        cols[c], d1[r-c+n], d2[r+c] = false, false, false
    }
}
```

**The teaching point:** the diagonals are *named* by `r-c` and `r+c` because those are the invariants that stay constant along a diagonal. Naming the invariant turns an `O(n)` attack-check into `O(1)`. The same trick appears in [Sudoku Solver](https://leetcode.com/problems/sudoku-solver/) (track row/col/box bitmasks).

### D.5 [Word Search](https://leetcode.com/problems/word-search/) — backtracking on a grid

**Problem statement.** Given a board and a word, decide if the word can be assembled by walking 4-connected with no revisits.

```go
var dfs func(r, c, k int) bool
dfs = func(r, c, k int) bool {
    if k == len(word) { return true }
    if r<0||c<0||r>=R||c>=C { return false }
    if board[r][c] != word[k] { return false }
    save := board[r][c]
    board[r][c] = '#'                       // mark visited
    found := dfs(r+1,c,k+1) || dfs(r-1,c,k+1) ||
             dfs(r,c+1,k+1) || dfs(r,c-1,k+1)
    board[r][c] = save                      // unchoose
    return found
}
```

The board itself is the state; marking a cell `#` is the choose, restoring it is the unchoose. This avoids allocating a separate visited matrix.

---

## 9. Pattern E: Subsequence Recursion — Pick / Not-Pick On An Index

**Contract shape:** `f(i, state)` decides at index `i` whether to **include** `nums[i]` or skip it. Many subset / DP problems live here.

This is structurally the same tree as D.1 but the contract changes from *emit all* to *compute one number*. That single change is the bridge from backtracking to dynamic programming.

![Pick / not-pick recursion](assets/recursive-patterns/pick-not-pick.svg)

### E.1 Subset sum exists

```go
// can(i, target) := can a subset of nums[i..] sum to target?
var can func(i, target int) bool
can = func(i, target int) bool {
    if target == 0 { return true }
    if i == len(nums) || target < 0 { return false }
    return can(i+1, target-nums[i]) || can(i+1, target)
}
```

Two recursive calls per state, two states per call → exponential. But the state is `(i, target)` — finite — so memoization collapses it to pseudo-polynomial.

### E.2 Count subset sums

Replace `||` with `+`:

```go
// count(i, target) := number of subsets of nums[i..] summing to target.
var count func(i, target int) int
count = func(i, target int) int {
    if target == 0 && i == len(nums) { return 1 }   // base case discipline
    if i == len(nums) || target < 0  { return 0 }
    return count(i+1, target-nums[i]) + count(i+1, target)
}
```

The base case `target == 0 && i == len(nums)` requires the subset to use exactly `nums[..]` up to the end. Some problems instead use `target == 0` alone (any prefix works). **The exact base case is part of the contract**, not a coincidence.

### E.3 0/1 Knapsack

```go
// best(i, cap) := max value using items[i..] with capacity cap.
var best func(i, cap int) int
best = func(i, cap int) int {
    if i == n { return 0 }
    skip := best(i+1, cap)
    if w[i] > cap { return skip }
    take := v[i] + best(i+1, cap-w[i])
    return max(skip, take)
}
```

State is `(i, cap)`, range `n × W`. Top-down recursion + memo on this state is the textbook bridge to bottom-up DP — see §11.

---

## 10. Pattern F: Partition Recursion On Strings — "Cut At Index k"

**Contract shape:** `f(i)` chooses the **next cut** position `k > i`, recurses on the remainder.

This generalizes the pick / not-pick tree from a binary choice to a "choose where to split" choice. The decision branching factor at index `i` is *how many valid right-ends* exist.

![Partition cuts](assets/recursive-patterns/partition-cuts.svg)

### F.1 Palindrome Partitioning — emit all

```go
// dfs(i) := emit all palindrome partitions of s[i..].
var dfs func(i int)
dfs = func(i int) {
    if i == len(s) {
        out = append(out, append([]string(nil), cur...))
        return
    }
    for k := i; k < len(s); k++ {
        if !isPalin(s, i, k) { continue }
        cur = append(cur, s[i:k+1])
        dfs(k + 1)
        cur = cur[:len(cur)-1]
    }
}
```

Variation against subsets: the loop is over **right-endpoints of the current piece**, not over "include this element or not". The `isPalin` check is the feasibility prune; without it the tree blows up.

### F.2 Word Break — does there exist any partition?

Same shape, but the contract returns a bool. This is the natural home for memoization, since many `dfs(i)` calls repeat.

```go
memo := map[int]bool{}
var dfs func(i int) bool
dfs = func(i int) bool {
    if i == len(s) { return true }
    if v, ok := memo[i]; ok { return v }
    for k := i; k < len(s); k++ {
        if dict[s[i:k+1]] && dfs(k+1) {
            memo[i] = true
            return true
        }
    }
    memo[i] = false
    return false
}
```

The state is one variable (`i`), so the memo is one-dimensional. **Recognizing the state dimension is the first DP move**; it falls out of recognizing what `f` actually depends on.

### F.3 Matrix Chain / Burst Balloons — interval recursion

The contract changes shape: `f(l, r)` returns the best score for the **interval** `s[l..r]`, choosing some split point `k`. State is 2-D over intervals.

```go
// best(l, r) := optimal score over interval [l, r], choosing a split.
var best func(l, r int) int
best = func(l, r int) int {
    if l > r { return 0 }
    if v, ok := memo[[2]int{l,r}]; ok { return v }
    res := math.MinInt32
    for k := l; k <= r; k++ {
        v := best(l, k-1) + score(l, r, k) + best(k+1, r)
        if v > res { res = v }
    }
    memo[[2]int{l,r}] = res
    return res
}
```

This is the same "choose a split" template as palindrome partitioning, but the answer combines via `+` and `max` instead of emitting subsequences. Burst Balloons, Matrix Chain Multiplication, and Optimal BST all live here.

---

## 11. Pattern G: Recursion → Memoization → Bottom-Up DP

Recursion + memoization is **the same DP as the iterative table**, with the recursion tree pruned by a cache.

![Overlapping subproblems → memo](assets/recursive-patterns/memoization.svg)

The bridge has three steps that staff candidates should narrate:

1. **Write the recursion** with a clean contract `f(state)`. State = the minimum set of arguments that uniquely determines the answer.
2. **Memoize** by indexing a cache on the state. Now each state is computed once.
3. **Convert to bottom-up** by filling states in dependency order; the loop direction is determined by which states the recurrence reads.

### G.1 Fibonacci is the template

```go
// Step 1: recursion.
func fib(n int) int {
    if n < 2 { return n }
    return fib(n-1) + fib(n-2)
}

// Step 2: memoize. State = n.
memo := make([]int, n+1)
var f func(int) int
f = func(n int) int {
    if n < 2 { return n }
    if memo[n] != 0 { return memo[n] }
    memo[n] = f(n-1) + f(n-2)
    return memo[n]
}

// Step 3: bottom-up. Fill in increasing order of n.
dp := make([]int, n+1)
dp[1] = 1
for i := 2; i <= n; i++ {
    dp[i] = dp[i-1] + dp[i-2]
}
```

The recursion tree for `fib(6)` has `O(2^n)` nodes; the memo prunes to `O(n)` distinct states. **The exponent collapse is the point.**

### G.2 Longest Common Subsequence — 2D state from two inputs

When recursion takes two inputs, state is often 2-D: `(i, j)`.

```go
// lcs(i, j) := LCS length of s[..i] and t[..j].
var lcs func(i, j int) int
lcs = func(i, j int) int {
    if i == 0 || j == 0 { return 0 }
    if memo[i][j] != -1 { return memo[i][j] }
    var r int
    if s[i-1] == t[j-1] {
        r = 1 + lcs(i-1, j-1)
    } else {
        r = max(lcs(i-1, j), lcs(i, j-1))
    }
    memo[i][j] = r
    return r
}
```

![Two-input recursion grid](assets/recursive-patterns/two-input-grid.svg)

The 2-D state grid makes the conversion to iteration mechanical:

```go
for i := 1; i <= n; i++ {
    for j := 1; j <= m; j++ {
        if s[i-1] == t[j-1] {
            dp[i][j] = 1 + dp[i-1][j-1]
        } else {
            dp[i][j] = max(dp[i-1][j], dp[i][j-1])
        }
    }
}
```

Same recurrence, same answer, no recursion overhead, and the table makes the *direction of dependency* explicit: each cell needs the cell above, left, and upper-left.

### G.3 When memoization fails

Memoization helps only when the recursive function is a **pure function of its arguments**. If the state is implicit (e.g., a mutated slice, a path being built), the cache key is wrong. Two common traps:

- Backtracking that mutates a shared buffer. The recursion *depends on the buffer*, so `(i, target)` alone is insufficient. Either include the buffer in the key (too expensive) or rewrite without mutation.
- "Top-down DP" on graph DFS with cycles. If the graph has cycles, the recursion does not terminate without a `visiting` marker; you are now doing topological DP, not naive recursion + memo.

The test is: **two calls with equal arguments must produce equal answers, regardless of when they are called.** If not, memoization is unsafe.

---

## 12. Pattern H: Tail Recursion And Converting To Iteration

**Tail recursion** is a recursive call that is the *last* action of the function. There is no pending work after the call returns, so the frame can be reused.

```go
// Linear tail recursion: factorial with an accumulator.
func factTail(n, acc int) int {
    if n <= 1 { return acc }
    return factTail(n-1, n*acc)   // tail call
}
```

Go does **not** guarantee tail-call optimization, so this still consumes stack. But the *shape* of tail recursion is what you mimic when converting any recursion to an explicit loop:

```go
acc := 1
for n > 1 {
    acc *= n
    n--
}
return acc
```

For non-tail recursion, conversion uses an **explicit stack** (or queue, for BFS):

```go
// Iterative in-order traversal.
var st []*T
cur := root
for cur != nil || len(st) > 0 {
    for cur != nil { st = append(st, cur); cur = cur.Left }
    cur = st[len(st)-1]; st = st[:len(st)-1]
    visit(cur)
    cur = cur.Right
}
```

When to convert away from recursion:

- Tree / linked list depth can reach `10^5` and you must avoid stack overflow.
- You need to suspend / resume traversal (iterator pattern).
- You want fine-grained control over the order of work (e.g., Morris traversal for `O(1)` space).

Most interviewers accept recursion when the depth is bounded (balanced tree, sorted array). Be ready to **state why** recursion is safe (`O(log n)` depth) when you use it; staff candidates are expected to call out the worst-case depth.

---

## 13. Recursion Inside A Loop — Fan-Out, Short-Circuit, And Aggregation

This is the single biggest source of "I'm lost in the recursion" confusion in interviews. The fix is to keep two axes mentally separate:

- **Vertical** (recursion): each call descends into a new frame, runs its entire subtree, then returns one value.
- **Horizontal** (loop): siblings under the same parent frame are executed left to right.

The loop is iterating over the **branching factor** at this frame. Every iteration is one child in the recursion tree.

![Loop body fans out across siblings; recursion descends into each](assets/recursive-patterns/loop-as-fanout.svg)

A single frame, annotated with execution order:

```go
func dfs(state) X {
    if base(state) { return baseValue }
    for _, choice := range candidates(state) {
        apply(state, choice)
        r := dfs(next(state, choice))   // ↓ go down, do entire subtree, come back
        // ← control returns HERE, locals of this frame intact
        use(r, choice)                   // → aggregate / short-circuit / track best
        undo(state, choice)
    }
    return finalValue
}
```

**What is the value returned by the recursive call?** Whatever the contract promised. The crucial mental move is: *don't try to step through the recursion in your head — trust the contract.* `dfs(child)` returns the answer for `child`'s subtree; the loop's job is only to combine those returned values.

### 13.1 Four ways the loop can use what dfs returns

| Pattern        | Loop body                                | Return after loop | Typical problems                                  |
| -------------- | ---------------------------------------- | ----------------- | ------------------------------------------------- |
| A: Aggregate   | `ans += dfs(child)`                      | `return ans`      | Count subsets, count paths, total ways            |
| B: Short-circuit | `if dfs(child) { return true }`        | `return false`    | Path exists, word search, trie wildcard match     |
| C: Best so far | `best = max(best, dfs(child))`           | `return best`     | Max gain, longest path, min cost                  |
| D: Side effect | `dfs(child)` (no return value used)      | (none)            | Generate-all problems, write into shared output   |

Pick the pattern from the **contract**, not from the code:

- "Does there exist..." → B, short-circuit.
- "How many ways..." → A, aggregate.
- "What is the best/longest/min..." → C, max / min.
- "List all..." → D, side effect into output.

### 13.2 Pattern A: aggregate — values flow up and sum

The diagram is the same fan-out tree, but each upward arrow carries a number that the parent adds.

```go
// countWays(i) := number of ways to reach the end starting at i.
func countWays(i int) int {
    if i == n { return 1 }              // base contributes 1
    total := 0
    for _, step := range steps {
        if feasible(i, step) {
            total += countWays(i + step) // child's count adds in
        }
    }
    return total
}
```

The intuition: at each leaf, the contract emits 1. At each internal frame, the loop sums the children's contributions. The root's answer is the sum over all root-to-leaf paths. This is the recursive shape of Climbing Stairs, Decode Ways, Distinct Subsequences, Knight Probability, Unique Paths III.

### 13.3 Pattern B: short-circuit — return inside the loop

![Return inside the loop snaps the entire ancestor chain shut](assets/recursive-patterns/short-circuit-return.svg)

```go
func pathExists(node *T, target int) bool {
    if node == nil        { return false }
    if node.Val == target { return true }
    for _, c := range node.Children {
        if pathExists(c, target) {     // ← return-in-loop
            return true                 //    abandons the remaining siblings
        }
    }
    return false                        // ← all siblings failed
}
```

What the `return true` does, in order:

1. **Cuts the loop short.** Siblings to the right of the current iteration are never visited.
2. **Skips the trailing `return false`.** The function returns `true` instead.
3. **Cascades upward.** The caller's loop sees `true` from its own `dfs(...)` call and short-circuits *its* loop too. The unwinding stops only when some frame chooses not to propagate.

This cascade is the entire reason backtracking can find *one* answer in time much less than enumerating all answers — as soon as a leaf returns success, every ancestor's loop snaps shut.

### 13.4 The most common "recursion in a loop" bug

```go
for _, c := range node.Children {
    return search(c, target)   // BUG: always returns after the first child
}
```

The `return` fires on the **first iteration regardless of the result**. The remaining children are unreachable code. The fix is to gate the return on success:

```go
for _, c := range node.Children {
    if search(c, target) {   // only return when truly found
        return true
    }
}
return false
```

Rule of thumb: **if `return f(...)` is unconditional inside a loop with more than one possible iteration, it is almost certainly wrong** — unless the function semantically means "process every child and return whatever the last one returned" (rare and unusual).

### 13.5 Short-circuit + state mutation — when to undo on success

If the recursive call only needs to answer yes/no, mutation discipline is easy: undo after the call no matter what. But if the **caller** will later read the mutated state (e.g., a Sudoku board filled with the solution), undoing on the success branch destroys the answer.

```go
// Sudoku solver: leave the filled cell in place when a solution is found.
for d := byte('1'); d <= '9'; d++ {
    if !feasible(r, c, d) { continue }
    board[r][c] = d
    if solve(next(r, c)) { return true }   // success: do NOT undo
    board[r][c] = '.'                       // failure: undo, try next digit
}
return false
```

Compare with subsets, where the result was already snapshotted by `append([]int(nil), cur...)` at the leaf, so undoing on every iteration is correct:

```go
for i := start; i < n; i++ {
    cur = append(cur, nums[i])
    dfs(i + 1)
    cur = cur[:len(cur)-1]   // always undo; output already has a copy
}
```

Two correct disciplines, both common. Choose based on whether the caller will read the live state.

### 13.6 Pattern C: best-so-far — combine with max or min

```go
// longestPath(node) := length of longest path that starts at node and goes
//                     downward into one of its children.
func longestPath(node *T) int {
    if node == nil { return 0 }
    best := 0
    for _, c := range node.Children {
        if l := longestPath(c); l > best { best = l }
    }
    return 1 + best
}
```

The loop's job is to take the max over child contributions. Same shape applies to Longest Increasing Path in a Matrix, Longest Univalue Path, House Robber III (with two return values per call).

### 13.7 Pattern D: side effect only — generate-all problems

When the contract is "emit every solution into a shared `out`", `dfs` returns nothing useful. The loop just walks all candidates and recurses; the unchoose between iterations restores `cur` for the next sibling.

```go
// letterCombinations(i) appends every letter string for digits[i..] into out.
func dfs(i int) {
    if i == len(digits) {
        out = append(out, string(cur))
        return
    }
    for _, ch := range mapping[digits[i]] {
        cur = append(cur, ch)
        dfs(i + 1)
        cur = cur[:len(cur)-1]
    }
}
```

Branching factor `b`, depth `d` ⇒ `b^d` leaves. Side-effect output is the only sane choice when the answer is exponentially large to enumerate. All of Section 8's backtracking lives here.

### 13.8 Worked example: trie wildcard search

**Problem statement.** Implement `WordDictionary` with `AddWord(word)` and `Search(word)`. `Search` supports `.` matching any single character ([LeetCode 211](https://leetcode.com/problems/design-add-and-search-words-data-structure/)).

This is pattern B with a twist: the branching factor depends on the current input character.

- Regular letter `c` → branching factor 1: follow `node.children[c]` if it exists, else fail.
- Wildcard `.` → branching factor up to 26: **loop over every existing child**, return `true` if any subtree matches the rest of the word.

```go
func (n *Node) search(word string, i int) bool {
    if i == len(word) { return n.isEnd }
    ch := word[i]
    if ch != '.' {
        nxt := n.children[ch-'a']
        return nxt != nil && nxt.search(word, i+1)
    }
    for _, c := range n.children {            // fan out on '.'
        if c != nil && c.search(word, i+1) {  // pattern B short-circuit
            return true
        }
    }
    return false
}
```

Three things to notice:

1. The recursion tree is mostly a stick (one child per letter), with **occasional fan-outs at `.` positions**. Worst-case cost is `O(26^k · |w|)` where `k` is the number of wildcards.
2. The loop body is exactly the pattern B template.
3. There is no mutation, hence no undo. Read-only DFS does not need backtracking discipline.

The deeper treatment of trie wildcard search, including the SVG of the search tree fanning at `.`, lives in `trie-staff-interview-prep-go.md` §05. The point here is that the *recursion-in-loop shape is identical* to the path-existence example above; the only thing that changes is what the children are (trie node pointers instead of tree node pointers).

### 13.9 Worked example: regex matching — disjunction as a 2-iteration loop

**Problem statement.** Implement `isMatch(s, p)` where `.` matches one char and `*` means zero-or-more of the preceding char ([LeetCode 10](https://leetcode.com/problems/regular-expression-matching/)).

The `*` operator creates a choice: at the current `(i, j)`, either consume zero `x` (advance `j` by 2) or consume one `x` (advance `i` by 1, keep `j`).

```go
func isMatch(s, p string, i, j int) bool {
    if j == len(p) { return i == len(s) }
    firstMatch := i < len(s) && (p[j] == s[i] || p[j] == '.')
    if j+1 < len(p) && p[j+1] == '*' {
        return isMatch(s, p, i, j+2) ||                    // zero x
               (firstMatch && isMatch(s, p, i+1, j))        // one x
    }
    return firstMatch && isMatch(s, p, i+1, j+1)
}
```

Although there is no `for` keyword, the disjunction `A || B` is **logically a 2-iteration short-circuit loop**: try option 1, return true if it works; else try option 2. Go's `||` even short-circuits the second call. Same mental model: each `||` term is one sibling in the recursion tree.

This pattern generalizes: any time you see two or more `dfs(...)` calls combined with `||`, you can squint and read it as a tiny short-circuit loop.

### 13.10 Worked example: Generate IP addresses — loop over piece length

When the loop iterates over a **length** instead of an index or choice, the recursion is choosing where to put the next boundary.

```go
// Insert 3 dots into s to form a valid IPv4. ([LeetCode 93](https://leetcode.com/problems/restore-ip-addresses/))
var dfs func(i, parts int)
dfs = func(i, parts int) {
    if parts == 4 {
        if i == len(s) { out = append(out, strings.Join(cur, ".")) }
        return
    }
    for length := 1; length <= 3 && i+length <= len(s); length++ {
        piece := s[i : i+length]
        if !valid(piece) { continue }    // prune (no leading zero, ≤ 255)
        cur = append(cur, piece)
        dfs(i+length, parts+1)
        cur = cur[:len(cur)-1]
    }
}
```

Same shape as Section 10 (partition recursion) — the loop is over the **right-end of the next piece**, the recursion advances past that piece, and pruning kills branches early. Word Break, Restore IP, Decode Ways, Palindrome Partitioning, Matrix Chain Multiplication are all this pattern with different feasibility predicates.

### 13.11 Gotchas worth memorizing

| Gotcha                                                       | What goes wrong                                                                            |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| `return dfs(...)` unconditionally inside the loop            | Returns after the first iteration regardless of result.                                    |
| `break` instead of `return` on success                       | Exits the inner loop but falls through to the wrong default return.                        |
| Forgetting `undo` between iterations                         | Sibling iterations start contaminated by the previous branch's state.                      |
| Undoing on success when the caller reads live state          | Destroys the solution just built (Sudoku, place-on-board problems).                        |
| Storing a slice without `append([]T(nil), cur...)`           | All outputs alias the same backing array; later mutations overwrite them.                  |
| Aggregating with `+=` when contract is "exists"              | Wastes work; should short-circuit with `||` / `return true`.                               |
| Aggregating with `||` when contract is "count"               | Loses information; should sum with `+=`.                                                   |
| `dfs(i)` instead of `dfs(i+step)`                            | Infinite recursion; subproblem must shrink along the dimension being looped.               |
| Closure captures shared mutable loop variable                | In pre-Go-1.22 (and many other languages), `c` in `for _, c := range xs` is one variable reused across iterations; pass it as an argument or capture by value. |
| Reading `r` from a previous iteration after `undo`           | The recursive result is only valid before `undo`; once state is restored, `r` may refer to the undone configuration's answer. |

### 13.12 Quick mental walkthrough

When you read recursion-in-a-loop code, run this checklist:

1. **What does `dfs(...)` promise to return?** Write it in one English sentence.
2. **At this frame, what is the loop iterating over?** Children, choices, lengths, neighbors?
3. **What does the loop do with the return value?** Aggregate, short-circuit, best-so-far, or ignore?
4. **What state is mutated, and where is it undone?** Apply before the call, undo after — except on the success branch when the caller reads state.
5. **What does the function return after the loop exits normally?** Identity element of the aggregation (0 for sum, `false` for exists, `-Inf` for max, nothing for side-effect).

If all five answers are clear, the loop is no longer mysterious — it is just the horizontal axis of the recursion tree.

---

## 14. Common Pitfalls

The bugs below are the ones I have seen most often in staff-level mock interviews. They are all contract bugs.

| Symptom                                    | Root cause                                                                |
| ------------------------------------------ | ------------------------------------------------------------------------- |
| Infinite recursion / stack overflow        | Base case missing, or progress condition wrong (subproblem not strictly smaller). |
| Off-by-one at base case                    | Base case includes or excludes the last element inconsistently with the recursive case. |
| `out` contains duplicates of the same slice| Forgot to copy `cur` before appending (Go slice aliasing).                |
| Subsets II / Permutations II have dups     | Forgot the same-depth skip (`i > start && nums[i] == nums[i-1]`).         |
| Result is right but exponentially slow     | State is memoizable but no cache, or cache key omits a dimension.         |
| Memoized recursion gives wrong answer      | Function depends on external mutable state that is not part of the key.  |
| Returned the answer but parent cannot combine | Wrong contract: parent needs a different (composable) value than the answer. |
| Path-building DFS leaves stale path        | Forgot the unchoose step (`cur = cur[:len(cur)-1]`).                      |
| Wrong shape: pre-order where post is needed | Tried to use a value before its children were computed.                  |
| Loop returns after first iteration         | Wrote `return dfs(...)` unconditionally; needs `if dfs(...) { return ... }`. |
| `+=` used where `||` was the contract      | Mixed up "count" with "exists"; check what `f` is supposed to return.   |

The diagnostic move when stuck: **write the contract on paper, list every dependency the answer has, and confirm each dependency is either a base case or a strictly smaller call.** Most "I don't know why this is wrong" moments dissolve here.

---

## 15. Variation Cheat Map

A condensed lookup of dimension → problem family. Useful right before an interview.

| Dimension varied              | Variation                          | Problem family                                  |
| ----------------------------- | ---------------------------------- | ----------------------------------------------- |
| Recursive shape               | One call (linear)                  | Factorial, list reverse, power                  |
|                               | Two calls (binary)                 | Tree post-order, max depth, diameter, LCA       |
|                               | k calls per index                  | Letter combinations, decode ways                |
| Subproblem size               | n-1                                | Linear                                          |
|                               | n/2                                | Power, binary search, divide-and-conquer        |
| Combine direction             | Pre-order (parent → child)         | Path-building DFS                               |
|                               | Post-order (child → parent)        | Subtree metrics, DP on trees                    |
|                               | In-order                           | BST sorted traversal                            |
| Information flow              | Pass-down accumulator              | Path sum, BST validate, good nodes              |
|                               | Return-up summary                  | Depth, diameter, LCA, max path sum              |
|                               | Both                               | Distribute coins, count univalue subtrees       |
| Choice per step               | Include / exclude                  | Subsets, subset sum, knapsack                   |
|                               | Pick one of k                      | Permutations, combinations, letter combos       |
|                               | Choose split index                 | Palindrome partition, matrix chain, burst balloons |
|                               | Place on a grid                    | N-Queens, Sudoku, word search                   |
| Pruning policy                | Loop-bound pruning                 | Combinations (`i <= n - (k-len)+1`)             |
|                               | Feasibility check                  | N-Queens diagonals, Sudoku conflicts            |
|                               | Sort + same-depth-skip             | Subsets II, Permutations II, Combination Sum II |
| Loop-with-recursion: how the return value is used | A: aggregate (`+=`)          | Climbing Stairs, Decode Ways, Distinct Subsequences |
|                               | B: short-circuit (`return true`)   | Path exists, Word Search, Trie wildcard, Sudoku  |
|                               | C: best-so-far (`max` / `min`)     | Longest Increasing Path, Longest Univalue Path  |
|                               | D: side effect (no return used)    | Letter Combinations, Subsets, Permutations, IPs |
| State cacheability            | Pure of `(i)`                      | Word Break, Climbing Stairs                     |
|                               | Pure of `(i, j)`                   | LCS, edit distance, matrix paths                |
|                               | Pure of `(l, r)`                   | Interval DP, palindrome counting                |
|                               | Pure of `(i, capacity, taken)`     | Knapsack variants                               |
| Recursion vs iteration        | Tail-shape → loop                  | Factorial, GCD, reverse list                    |
|                               | Stack-simulated DFS                | Iterative in-order, post-order with two stacks  |
|                               | BFS instead                        | Level-order, shortest path on unweighted        |

---

## 16. Worked Mini-Examples Worth Memorizing

These are five problems that, taken together, exercise every pattern above. If you can write each in 5 minutes from a blank file, every other recursion problem is a variation.

1. **Maximum depth of a binary tree.** Post-order, return-up int.
2. **Lowest common ancestor.** Post-order, found-marker return.
3. **Subsets (with duplicates).** Backtracking, same-depth skip.
4. **Permutations (with duplicates).** Backtracking, visited + sort + `!used[i-1]`.
5. **Word Break.** Partition-cut recursion + 1-D memoization.

When you can explain each of these in terms of *contract, control flow shape, branching, and pruning*, you have internalized the pattern surface area that interviewers draw from.

---

## 17. Interview Framing — How To Talk About Recursion

A concise script that lands well in staff-level loops:

1. **Restate the contract.** "I'll define `f(state) =` the answer for `state`, assuming `f` works on every smaller `state`."
2. **Name the recursion shape.** "This is post-order on the tree; each node combines two child results."
3. **Pick the return envelope.** "The parent needs *height*, not the final diameter; I'll track the diameter as a side effect."
4. **State the base case.** "When `node == nil`, height is 0 and there is no candidate path."
5. **Argue progress and complexity.** "Each call recurses on strictly smaller subtrees; total work is `O(n)`, stack depth is `O(h)`."
6. **Mention edge cases.** Empty input, single node, skewed tree (stack depth), negative values, duplicates.
7. **Acknowledge the conversion.** "If depth is a concern, this is convertible to an iterative DFS with an explicit stack."

That order communicates: *I am thinking about the contract, not just the code.* Senior candidates write code; staff candidates write contracts.

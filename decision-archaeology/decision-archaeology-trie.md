# Decision Archaeology: Trie

Companion to `trie-staff-interview-prep-go.md`. That note builds the trie invariant up one variation at a time — walk, insert, search vs startsWith, subtree DFS, wildcard branching, trie-as-rule-book for an outer search, alphabet swapped to bits, reversed insert. This note plays the candidate arriving at each of those variations: the first version that looks like a defensible reading of the invariant, the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-priority-queue.md`, and `decision-archaeology-graphs.md`; same shared catalog in `pitfall-patterns.md`.

Trie bugs have a different flavor from the sort-key and boundary bugs the earlier notes dissect. A trie almost never returns a plausible-but-wrong *number* the way a greedy sort or a DP recurrence does — it returns a plausible-but-wrong *bool* or *string*, and the wrong answer usually traces back to one of exactly two places: what the terminal marker is defined to mean, and what happens to shared, mutated state (a board cell, a sibling branch) once a walk that touched it returns. Both are easy to get right on the one example you hand-trace and wrong on the third input that stresses sharing.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which variation from `trie-staff-interview-prep-go.md` it uses.
2. Play the candidate — write the version that looks like the most natural reading of "walk the trie for this," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against an assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

---

## Beat 1 — What The Terminal Bit Actually Means

### Implement Trie / Search vs StartsWith ([LC 208](https://leetcode.com/problems/implement-trie-prefix-tree/))

Support `insert(word)`, `search(word)` (exact match), and `startsWith(prefix)` (any stored word begins with this prefix).

**Attempt 1 — treat "no children" as "this is a stored word."** The invariant note is explicit that a node needs an explicit terminal bit, but a candidate reasoning from the walk alone can talk themselves out of adding one: "if I've walked every character of `word` and landed on a node, and that node is a dead end (no further children), then `word` must be a complete stored entry — otherwise there'd be more edges hanging off it." It's tempting because it avoids a field, and because it works on the first example anyone tries by hand: insert a single word, walk it, land on a leaf, done.

Counterexample (verified): insert `"car"`, then insert `"card"`. `search("car")` should return `true` — `"car"` was explicitly inserted and is a complete word regardless of what gets inserted afterward. Under the "no children means stored word" rule, the node at `c-a-r` now has a child (`d`, from `"card"`), so it is *not* a leaf, and the search wrongly reports `false`. Meanwhile `search("card")` correctly reports `true`, because that node genuinely is a leaf — so the bug doesn't even fail consistently, it fails exactly on the case a second insertion into an existing prefix creates. **Why it's wrong:** "has no children" is a fact about the tree's current shape; "is a stored word" is a fact about what was explicitly inserted. The two coincide by accident on any trie that happens to have no word be a prefix of another, and diverge the instant one is — which the invariant note calls out directly (Section 4): `end` and "has children" are orthogonal, and `car*` is exactly the node that proves it once `card` exists.

**What survives: an explicit boolean, set only by insert, read only by search — never inferred from the shape of the subtree.**

```go
type Node struct {
	kids [26]*Node
	end  bool
}

func (t *Trie) Insert(w string) {
	cur := t.root
	for i := 0; i < len(w); i++ {
		c := w[i] - 'a'
		if cur.kids[c] == nil {
			cur.kids[c] = &Node{}
		}
		cur = cur.kids[c]
	}
	cur.end = true // marks "this exact prefix was inserted," independent of what comes after
}

func (t *Trie) Search(w string) bool {
	n := t.walk(w)
	return n != nil && n.end
}

func (t *Trie) StartsWith(p string) bool {
	return t.walk(p) != nil // no end check at all: existence of the path is the whole answer
}
```

Verified: with `car` and `card` both inserted, `Search("car")` and `Search("card")` both correctly return `true`, and `StartsWith("ca")` returns `true` even though `"ca"` was never itself inserted — the three behaviors (search exact, search exact after a longer word arrives, prefix-only) are three different reads of the same two-line invariant (`prefix(N)`, `N.end`), not three separate mechanisms.

**Remaining implementation details:**

- **`Search` and `StartsWith` share the entire walk; they differ only in the last line.** A candidate who writes two separate walking loops instead of factoring out `walk` isn't wrong, exactly, but it hides the fact that these are the same question read two different ways — the interview-flavored answer name-checks that explicitly (Section 4 of the tutorial).
- **An empty string.** `Insert("")` sets `t.root.end = true` without ever entering the loop; `Search("")` then correctly returns `true` and `StartsWith("")` is trivially `true` for any non-empty trie. Worth a one-line check that the loop bound (`i < len(w)`) degrades to zero iterations cleanly rather than needing a special case.
- **Re-inserting the same word.** Setting `cur.end = true` a second time is idempotent — no dedupe logic needed, unlike a structure that counts occurrences.

**Patterns surfaced:** a new one. Call it **P49 — a structural coincidence is not the invariant.** **The instinct:** infer a semantic flag (is this a stored word, is this settled, is this valid) from an incidental structural property (no children, no more edges, nothing left to explore) that happens to correlate with the real condition on every input tried so far. **Why it fails:** the structural property and the semantic flag are computed from entirely different information — one from what the tree currently looks like, the other from what was explicitly recorded — and nothing forces them to stay in lockstep once the tree's shape changes for an unrelated reason (a longer word sharing the same prefix, in this case). **Seen in:** Implement Trie — "no children" standing in for `end`, verified wrong the instant a word becomes a strict prefix of a later-inserted one (`search("car")` false after `"card"` is also inserted, while the intended semantics require it to stay `true`). **The tell:** for any boolean you're about to compute by checking a shape (`len(children) == 0`, `depth == max`, `queue is empty`), ask "is this actually the condition I need, or just a value that happens to match it on the inputs I've tried so far?" If the flag has an explicit, separate reason to exist (the tutorial inserts one: `end bool`), compute it from that reason, not from a shape reading.

---

## Beat 2 — Branching On A Wildcard: Try Every Live Option, Not The First One

### Design Add and Search Words Data Structure ([LC 211](https://leetcode.com/problems/design-add-and-search-words-data-structure/))

`addWord(word)` inserts normally; `search(word)` may contain `.`, which matches any single character. Return whether some stored word matches.

**Attempt 1 — on a wildcard, descend into whichever child exists first, and commit to it.** The deterministic walk from Beat 1 never had more than one live child to consider at a time, so a candidate extending that walk to handle `.` can reach for the smallest possible change: "if the current character is `.`, just take the first non-nil child instead of indexing by letter, and keep walking exactly the same way." It reads as a one-line patch to a working walk, and it type-checks, compiles, and returns *some* boolean.

Counterexample (verified): dictionary `{"ax", "by"}`, query `.y`. The correct behavior tries every child at the wildcard position and reports a match if *any* of them lets the rest of the query succeed: from the root, `.` branches into both `a` and `b`; the `a` branch dies immediately (`a`'s only child is `x`, not `y`), but the `b` branch succeeds (`b`'s child is `y`, and that node is terminal) — so the correct answer is `true`. "Commit to the first non-nil child" walks into `a` (assuming child slots are visited in a fixed, e.g. alphabetical, order), finds no path to `y` from there, and returns `false` without ever trying `b` — verified: the single-branch version reports `false` on this exact input, the all-branches version reports `true`. **Why it's wrong:** a wildcard doesn't mean "some child, chosen arbitrarily" — it means "every child is a candidate, and the query matches if *any* of them leads to a full match." Reducing "any of these" to "the first of these" throws away every branch after the first, and there is no way to tell, from a single failed branch, whether a sibling would have succeeded.

**What survives: OR across every live child at a wildcard, exactly as the tutorial writes it.**

```go
func (w *WordDictionary) Search(s string) bool {
	var dfs func(n *Node, i int) bool
	dfs = func(n *Node, i int) bool {
		if i == len(s) {
			return n.end
		}
		if s[i] == '.' {
			for _, ch := range n.kids {
				if ch != nil && dfs(ch, i+1) { // try every branch; short-circuit on the first success
					return true
				}
			}
			return false
		}
		nx := n.kids[s[i]-'a']
		return nx != nil && dfs(nx, i+1)
	}
	return dfs(w.root, 0)
}
```

**Remaining implementation details:**

- **The terminal check still runs at `i == len(s)`, not the moment a branch "looks done."** A query like `..` must only match stored 2-letter words; checking `n.end` is what enforces that the walk consumed the query's exact length, not merely that some prefix of a longer word was reachable.
- **Worst case is real, not hypothetical.** A query of all dots against a dictionary with wide branching factor at every level is `O(R^k)` in the number of wildcards `k`; the short-circuit (`return true` the instant one branch succeeds) bounds the *good* case but not the adversarial one — worth naming rather than assuming the trie's usual sparsity saves you.

**Patterns surfaced:** **P11** (committing to one path instead of carrying the whole reachable frontier) — the earlier instances in `decision-archaeology.md` are a greedy walk collapsing a whole *range* of reachable indices down to the single one a mechanical jump lands on; this is the identical mechanism one level of abstraction over, in a recursive search rather than a linear scan: a wildcard opens a whole *set* of simultaneously live branches, and stopping at the first one discards every other live option exactly the way Jump Game's "always take the longest jump" discards every reachable index except the one it lands on. Confirms P11 generalizes past greedy array walks into backtracking search, as the entry's own framing ("am I choosing among everything reachable ... or only the one state my last move happened to land me on") already predicts.

---

## Beat 3 — Shared, Mutated State Needs An Explicit Way Back

### Word Search II ([LC 212](https://leetcode.com/problems/word-search-ii/))

Given a board and a list of words, return every word formable by a path of adjacent cells, no cell reused within one word's path.

**Attempt 1 — mark a visited cell, and let the recursion's own return "naturally" undo it.** The trie-driven DFS in the tutorial rewrites `board[r][c]` to a sentinel (`'#'`) before recursing into neighbors, so a repeated cell along the *same* path is blocked. A candidate copying that shape quickly, under the reasonable assumption that a function returning means "we're done with this branch," can drop the line that restores the original character afterward — it looks like dead weight, since the sentinel already did its job for the path that just finished.

Counterexample (verified): board `[["a","b"],["c","d"]]`, words `["abd", "cd"]`. `"abd"` is a real path (`a`→`b`→`d`, using the two top-row cells and the bottom-right cell) and `"cd"` is a separate, real path starting from the bottom-left cell (`c`→`d`). The outer loop tries every cell as a start, in row-major order, so it finds `"abd"` first (starting at `a`). With the restore line in place, the algorithm correctly reports both `["abd", "cd"]`. Without it, `d`'s cell is left as `'#'` after the first DFS returns, and when the outer loop reaches `c` and tries to step onto `d`, that cell now reads as blocked — verified: the no-restore version reports only `["abd"]`, silently dropping `"cd"` even though it is a perfectly valid, disjoint path that was never actually in conflict with the first one. **Why it's wrong:** the sentinel exists to keep one word's own path from reusing a cell *within that single path's traversal*; it is not supposed to outlive the traversal that set it. Skipping the restore turns a per-path exclusion rule into a permanent, global one, and every future search — including ones that have nothing to do with the word that first touched that cell — inherits the corruption.

**What survives: mark on the way down, restore on the way back up, on every return path — including the branch that just found a word.**

```go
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
		nx.word = ""
	}
	board[r][c] = '#'
	dfs(r-1, c, nx)
	dfs(r+1, c, nx)
	dfs(r, c-1, nx)
	dfs(r, c+1, nx)
	board[r][c] = ch // undo the marker before this call returns, whatever happened inside it
}
```

**Remaining implementation details:**

- **The restore has to run on every exit, not just the "found nothing" one.** It's tempting to think of the restore as cleanup for a failed branch specifically; the counterexample above is exactly a case where the branch that needs restoring is the one that *did* find a word (`"abd"`) — the corrupted cell (`d`) is the last one visited on a successful path, not a dead end.
- **`nx.word = ""` after collecting is a related but separate piece of bookkeeping** — it deduplicates a word found twice via different paths and lets an empty subtree be pruned; it does not substitute for restoring the board, since it operates on the trie, not the grid.
- **Complexity, not correctness.** The mark/restore pair keeps each DFS at `O(4^L)` in the word length `L` for its own path, same as the tutorial states; the bug above doesn't change that bound when it *is* wrong, it just changes which words get discovered along the way.

**Patterns surfaced:** **P24** (a state machine's exit transition is not automatic; skipping it contaminates sibling work later) — the earlier instance is a graph three-color DFS forgetting to revert a node from "in progress" back to "finished," so a later, unrelated subtree misreads an already-finished node as still on the current path. The mechanism here is the same shape one domain over: marking a cell `'#'` is entering an "in use" state, and the recursion returning is supposed to imply "we're done with this branch," exactly the assumption P24 already warns doesn't hold for free. Confirms the pattern outside graph traversal, in grid backtracking.

---

## Beat 4 — Ranking By Payoff Without Modeling The Eligibility Gate

### Longest Word in Dictionary ([LC 720](https://leetcode.com/problems/longest-word-in-dictionary/))

Given a list of words, return the longest word that can be built one character at a time by other words in the list — i.e., every prefix of the answer, at every length, must itself be a word in the list. Break ties lexicographically.

**Attempt 1 — sort by length descending, lexicographic ascending, and return the first entry.** "Longest word" is right there in the problem name, and the list already contains exactly the candidate pool — no trie looks necessary at first glance if all you need is the single longest string, with ties broken the usual way.

Counterexample (verified): `words = ["a", "banana", "app", "appl", "ap", "apply", "apple"]`. Sorted by length descending then lexicographically, `"banana"` (6 letters) comes first and gets returned. But `"banana"` cannot be built one letter at a time from this list — `"b"`, `"ba"`, `"ban"`, `"bana"`, `"banan"` are none of them present — so it fails the problem's own eligibility rule entirely, independent of how long it is. The true answer, confirmed by the trie-DFS below, is `"apple"`: every one of `"a"`, `"ap"`, `"app"`, `"appl"`, `"apple"` is present in the list. **Why it's wrong:** length is the objective's payoff, but the problem gates which strings are even *candidates* on a completely separate condition — buildability — that "how long is this string" says nothing about. Ranking by length first and checking eligibility never is the bug, not the ranking rule itself; a length-first sort is exactly right *among eligible candidates*, but nothing here ever filters down to eligible candidates in the first place.

**What survives: DFS the trie, but only ever step into a child whose own node is marked `end`** — that's what "reachable by successively adding letters, each one itself a stored word" means, mechanically:

```go
func longestWord(words []string) string {
	root := &Node{}
	for _, w := range words {
		insert(root, w)
	}
	best := ""
	var dfs func(n *Node, path []byte)
	dfs = func(n *Node, path []byte) {
		s := string(path)
		if len(s) > 0 && (len(s) > len(best) || (len(s) == len(best) && s < best)) {
			best = s
		}
		for c := 0; c < 26; c++ {
			if n.kids[c] != nil && n.kids[c].end { // only descend through nodes that are themselves complete words
				dfs(n.kids[c], append(path, byte('a'+c)))
			}
		}
	}
	dfs(root, nil)
	return best
}
```

Verified against the counterexample above: this returns `"apple"`, matching the accepted LeetCode answer for this exact input.

**Remaining implementation details:**

- **The gate is checked at every step of the walk, not once at the end.** A subtler wrong turn than Attempt 1 is checking `end` only on the final candidate node (i.e., "is this whole word in the list") while still walking through non-`end` intermediate nodes freely — that would let `"banana"` back in, since `"banana"` itself genuinely is a word in the list; the gate has to block descent through *any* intermediate node that isn't itself a complete word, which is exactly why the `if n.kids[c].end` check sits on the recursive call, not on a check made once at the leaf.
- **Tie-break is lexicographic ascending among equal-length eligible words**, verified by the `s < best` branch firing only when lengths already match — dropping that half of the condition and using `>` unconditionally would let a later, lexicographically larger word of the same length silently overwrite an earlier, correct answer.
- **The empty string is never a valid answer** (`len(s) > 0` guards `best`'s initial empty value from ever being reported as a real answer), matching the problem's implicit assumption that "longest buildable word" means a non-empty one.

**Patterns surfaced:** **P12** (computing the objective straight from an item's payoff, without modeling what gates eligibility) — the earlier instances are IPO ranking projects by profit with no capital gate, and Task Scheduler computing total time from task count with no model for forced idle gaps. This is the identical shape on a string problem instead of a scheduling one: length is a perfectly good ranking key, exactly like profit is in IPO, but the bug is skipping the separate test (buildability, there capital) that decides whether a high-ranked candidate is even usable at all.

---

## Beat 5 — A Cheap Proxy Metric Does Not Bound A Different Objective

### Maximum XOR of Two Numbers in an Array ([LC 421](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/))

Given an array of non-negative integers, return the maximum value of `a XOR b` over any pair.

**Attempt 1 — sort the array, and only check XOR between numerically adjacent pairs.** Sorting numbers to reduce an all-pairs question to a one-pass adjacent scan is exactly the shape that already works for problems like "minimum absolute difference between two elements" — numerically close values are the ones worth comparing there, so it reads as a safe, general instinct to reuse: "sort, then only the neighbors matter."

Counterexample (verified, and minimized by brute-force search over small ranges): `nums = [0, 1, 3]`. Sorted, the array is already `[0, 1, 3]`; the adjacent pairs are `(0,1)` and `(1,3)`, with XOR values `1` and `2` — best adjacent is `2`. But the true maximum over *all* pairs, confirmed by checking every pair directly, is `0 XOR 3 = 3`, from the pair `(0, 3)` — which are not adjacent in sorted order; `1` sits between them and was never involved in the winning pair at all. **Why it's wrong:** numeric closeness after sorting measures how similar two values are in magnitude, but XOR is maximized by values that differ in *high* bits, which has no reliable relationship to numeric distance. `0` (`000`) and `3` (`011`) are three apart in value and differ in two bit positions including the second-highest; `1` (`001`) sits numerically between them but shares no useful complementary bit pattern with either. The "sort, check neighbors" reduction is safe exactly when the objective is itself a monotonic function of numeric distance (absolute difference, closest-value lookups) — XOR is not that function, and nothing about sorting the array changes that.

**What survives: the binary trie greedy walk from the tutorial** — insert every number bit by bit, then for each number greedily prefer the opposite-bit child at every level, which is a question about *bit patterns*, not numeric order, and never sorts anything:

```go
func FindMaximumXOR(nums []int) int {
	root := &bnode{}
	for _, x := range nums {
		insertBits(root, x)
	}
	best := 0
	for _, x := range nums {
		if v := maxXORWith(root, x); v > best {
			best = v
		}
	}
	return best
}
```

Verified on the same counterexample: the binary-trie walk reports `3`, matching the brute-force all-pairs answer, where the adjacent-sorted heuristic reported `2`.

**Remaining implementation details:**

- **The greedy per-bit choice needs its own one-line justification, separate from "sorting doesn't work."** Preferring the opposite bit at the *highest* remaining level first is safe because a win at a higher bit position is worth more than any combination of wins at every lower position combined (`1 << i` for a high `i` exceeds the sum of all `1 << j` for `j < i`) — so the walk never has to reconsider a high-bit decision once made, which is what makes a single greedy pass per number sufficient instead of needing to explore multiple bit choices.
- **Domain.** LeetCode's own constraint keeps every value non-negative and within 31 meaningful bits (`B = 31` in the tutorial's code); a hypothetical signed variant would need the sign bit handled explicitly (typically by flipping it before insertion) rather than assuming the existing bit-by-bit walk extends for free — worth naming rather than assuming, per the domain-assumption habit the earlier tutorials establish.
- **Self-pairing is harmless, not a bug to guard against.** `maxXORWith(root, x)` is called against a trie that already contains `x` itself; the walk can "match against itself" along the way, but doing so only ever contributes `0` to that particular bit (since `x XOR x = 0` at every position), so it can never produce a spurious result larger than the true best over genuinely distinct pairs.

**Patterns surfaced:** a new one. Call it **P50 — a proxy metric that bounds one objective doesn't bound a different one evaluated over the same values.** **The instinct:** reduce an expensive all-pairs computation to a cheap adjacent-scan after sorting, because that reduction is a genuinely correct, well-known trick for a *different* objective (numeric closeness) that happens to share the same input shape (an array, a pairwise comparison). **Why it fails:** the sort-then-scan-neighbors reduction is only valid because numeric closeness is monotonic in sorted order by construction — the objective *is* the sort key. The moment the real objective (XOR distance, or any other pairwise function that isn't monotonic in numeric order) diverges from the sort key, the reduction silently drops every pair it didn't happen to sort adjacent to each other, with no signal that anything was skipped. **Seen in:** Maximum XOR of Two Numbers — `nums=[0,1,3]` scores `2` under adjacent-sorted-pairs versus the true `3`, verified against exhaustive all-pairs XOR and against the accepted binary-trie solution. **The tell:** before reducing an all-pairs problem to "sort, then only check neighbors," ask "is the objective itself a monotonic function of the same order I just sorted by?" If the answer is anything other than a clear yes — and especially if the objective operates bitwise, or on some structure other than magnitude — the reduction needs its own proof, not borrowed confidence from a problem where it happened to work. (One instance so far; general enough — any pairwise objective that isn't literally "closest in value" is a candidate — to expect a second sighting rather than fold it into an existing entry.)

---

## Summary Table

| Problem | Variation dimension exercised | First instinct | What broke it | Patterns |
| --- | --- | --- | --- | --- |
| Implement Trie (LC 208) | Walk-and-terminal-check | Infer `end` from "no children" | `search("car")` false after `"card"` inserted | P49 |
| Add and Search Words (LC 211) | Branching on wildcard | Commit to first non-nil child | `.y` against `{ax, by}` misses `by` | P11 |
| Word Search II (LC 212) | Trie as rule book for outer DFS | Skip restoring the board after DFS returns | `"cd"` silently dropped after `"abd"` is found first | P24 |
| Longest Word in Dictionary (LC 720) | Stop/track at terminal, subtree DFS | Rank by length, skip the buildability gate | `"banana"` returned instead of `"apple"` | P12 |
| Maximum XOR of Two Numbers (LC 421) | Alphabet = bits | Sort and scan numeric neighbors | `[0,1,3]` scores `2` instead of the true `3` | P50 |

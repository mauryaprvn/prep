# Decision Archaeology: Stack And Queue, Roads Not Taken

Companion to `stack-queue-staff-interview-prep-go.md`. That note teaches what a frame holds, what closes it, and how it folds into its parent — the accepted move for each section. This note simulates the candidate arriving there: the first instinct, why it's attractive, the counterexample that kills it, and what's left standing once the wrong turns are ruled out. It follows the same method as `decision-archaeology.md` (the greedy tutorial's companion) and feeds the same catalog, `pitfall-patterns.md` — this is the second tutorial that note's closing line said would eventually show up.

Stack and queue bugs have a different flavor from greedy's. Greedy dissections are mostly about *which key* to sort or choose by — the idea is wrong, and a clean counterexample kills it outright. Stack and queue dissections are more often about *whether the bookkeeping is complete*: does the frame own the right fields, does the merge rule cover the degenerate case, does the pop/dequeue timing match what a shared counter assumes about it. Several of the counterexamples below don't produce a crash or an obviously-wrong number — they produce a plausible-looking wrong number, or a program that's merely much slower than it looks, which is arguably more dangerous in an interview because nothing forces you to notice.

## 0. How Each Dissection Works

Same five moves as the greedy note:

1. State the problem the way an interviewer would.
2. Play the candidate — write the *first* approach that feels natural, and say why it feels natural.
3. Break the attempt with a concrete, verified counterexample.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* for boundaries, resets, and degenerate cases.
6. Name the reusable pattern(s), tagged `P#` against `pitfall-patterns.md`. Reuse a tag if the shape matches; propose a new one only if it doesn't.

Every counterexample below was run, not imagined — Go snippets executed against both the buggy and correct versions, output compared. Where a "bug" turns out to still produce the right answer (it happens twice below), that's reported too, because knowing *why* something merely wasteful isn't wrong is as useful as knowing why something is.

---

## Beat 1 — An Aggregate Count Is Not The Same Claim As A Matched Structure

### Valid Parentheses ([LeetCode 20](https://leetcode.com/problems/valid-parentheses/))

Given `s` containing only `()[]{}`, return `true` iff every opener has a matching closer and they nest correctly.

**Attempt 1 — count openers and closers per bracket type, ignore order.** "Valid" sounds like "balanced," and balance sounds like a counting question: as many `(` as `)`, as many `[` as `]`, as many `{` as `}`. Tally each type; if every tally nets to zero, call it valid.

Counterexample (verified): `"([)]"`. Per-type counts are perfectly balanced — one `(`, one `)`, one `[`, one `]` — so the tally reports valid. The string is not valid: `)` arrives while `[` is the open bracket waiting to close, and `)` doesn't close `[`. **Why it's tempting and wrong:** counting collapses *order* out of the problem entirely, but the problem is about order — "matching and nesting correctly" is a claim about which opener a given closer resolves against, not about how many of each symbol appeared somewhere in the string.

**Attempt 2 — a single running balance, ignoring which bracket type is open.** A step up from Attempt 1: track one integer, `+1` on any opener, `-1` on any closer, fail fast if it goes negative, require it end at zero. This at least respects order along one axis (nothing closes before it opens) and is exactly the right idea for a single bracket type.

Counterexample (verified): `"([)]"` again. The single counter never goes negative (`+1, +1, -1, -1`) and ends at `0`, so it reports valid — same wrong answer as Attempt 1, for a related reason. **Why it still fails:** a single counter can certify "openers and closers are interleaved with the right *count* prefix-wise," which is sufficient when there's only one kind of bracket, but it cannot certify "this specific closer matches this specific opener" once more than one type is in play — `)` decrementing the same counter a `[` incremented is treating the two types as fungible, which they aren't.

**What survives: a stack of open-bracket identities.** Push the opener; on a closer, the top of the stack must be its match, or the string is invalid:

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

**One-line proof:** the stack's top is, by construction, the *most recently opened, still-unclosed* bracket — exactly the one a well-formed string requires the next closer to match, so checking against it (rather than against a count) is checking the actual rule instead of a necessary-but-insufficient summary of it.

**Remaining implementation details:**

- **Boundary — a closer with nothing open must fail immediately, not be skipped.** `len(st) == 0` has to short-circuit before indexing `st[len(st)-1]`; skipping the check and only comparing counts at the end (`")"` alone) would misreport it as balanced-by-count instead of invalid. Verified: `")"` returns `false` with the guard, would need special-casing without it.
- **Final emptiness check is not optional.** `"((("` never fails the loop (nothing ever mismatches — there's nothing to compare against yet), so `len(st) == 0` at the end is what catches unclosed openers. Verified: without it, `"((("` would report `true`.

**Patterns surfaced:** new — see P13 in `pitfall-patterns.md` (aggregate count standing in for matched, typed structure). Confirmed a second time immediately below.

### Minimum Add to Make Parentheses Valid ([LeetCode 921](https://leetcode.com/problems/minimum-add-to-make-parentheses-valid/))

Given `s` of only `(` and `)`, return the minimum number of insertions to make it valid.

**Attempt 1 — the absolute difference between open-count and close-count.** Single bracket type this time, so the "just count them" instinct from Beat 1's Attempt 1 looks more defensible here — no type-crossing to worry about, just tally `(` and `)` and take `|opens - closes|` as the number of insertions needed to balance the tally.

Counterexample (verified): `")("`. One `(`, one `)` — `|1 - 1| = 0` insertions, reporting the string already valid. It isn't: `)(` needs a `(` prepended and a `)` appended, 2 insertions, confirmed both by direct construction and by the standard running-balance solution below. **Why it fails:** matching this problem's actual constraint — no prefix of the string may have more closers than openers — is a claim about every prefix, not about the final tally. `")("`'s tally is balanced overall while its very first character already violates the prefix rule, and a subtraction at the end can't see that.

**What survives: a running balance that separately tracks unmatched closers already forced (`need`) and unmatched openers still open (`opens`), summed at the end.**

```go
func minAddToMakeValid(s string) int {
    need, opens := 0, 0
    for i := 0; i < len(s); i++ {
        if s[i] == '(' {
            opens++
        } else if opens > 0 {
            opens--
        } else {
            need++ // a ')' with nothing open to match — an insertion is forced right here
        }
    }
    return need + opens
}
```

**One-line proof:** `need` counts closers that had nothing to close (each is a hole `s`'s own text can never fill, since nothing earlier is available) and `opens` counts openers still waiting at the end (same argument, mirrored) — the two counts never interact, so the total insertions is exactly their sum, not a difference.

**Remaining implementation details:**

- **This is the same failure Beat 1's single running balance was aiming to fix, one level short.** Tracking one net balance and reporting `abs(final)` gets the *end* right but throws away *when* it went wrong; splitting into `need` (locked in immediately, never recoverable by later characters) and `opens` (still recoverable) is what a plain balance variable can't distinguish.
- **Domain.** LeetCode guarantees only `(`/`)` characters; the running-balance proof never uses anything about the alphabet beyond "exactly two symbols, one opens, one closes."

**Patterns surfaced:** P13, confirmed a second time (see catalog) — a second, genuinely different aggregate (a signed difference instead of a same-type tally) making the identical mistake of discarding position/order information the objective actually depends on.

### Minimum Remove to Make Valid Parentheses ([LeetCode 1249](https://leetcode.com/problems/minimum-remove-to-make-valid-parentheses/))

Given `s` with `(`, `)`, and lowercase letters, remove the fewest parentheses to make `s` valid.

This one isn't a wrong-idea dissection — the stack-of-indices idea is the natural, correct upgrade from Valid Parentheses (store position instead of identity, because you now have to mutate the string by position, not just answer yes/no). The trap is in finishing the implementation, not in finding the idea.

**Attempt — handle only the closers that arrive with nothing open; forget the openers still open at the end.** Push `(` positions; on a `)` with an empty stack, mark that `)` for removal; on a `)` with something open, pop and move on. This correctly disposes of every "excess closer." It's easy to stop there, because the loop is now finished and every character has been visited.

Counterexample (verified): `"(a"`. The loop pushes index `0` for `(` and appends `'a'`; nothing ever pops it, and nothing ever marks it, because a leftover unmatched *opener* was never the loop's concern — only unmatched closers were. Result: `"(a"`, unchanged, still invalid. Correct answer is `"a"`. **Why the loop looks done when it isn't:** the closer-side check ("is the stack empty when I need to pop?") naturally reads as "I've handled every kind of imbalance," because it's the only imbalance that fires *during* the scan. The opener-side imbalance is silent during the scan — it only becomes visible by noticing what's still sitting on the stack after the scan ends.

**What survives: after the scan, whatever indices remain on the stack are also unmatched, and also need removal.**

```go
func minRemoveToMakeValid(s string) string {
    var st []int
    remove := map[int]bool{}
    for i := 0; i < len(s); i++ {
        switch s[i] {
        case '(':
            st = append(st, i)
        case ')':
            if len(st) == 0 {
                remove[i] = true
            } else {
                st = st[:len(st)-1]
            }
        }
    }
    for _, i := range st { // leftover opens are unmatched too
        remove[i] = true
    }
    var res []byte
    for i := 0; i < len(s); i++ {
        if !remove[i] {
            res = append(res, s[i])
        }
    }
    return string(res)
}
```

**One-line proof:** a `(` never gets removed from the stack except by a matching `)`, so anything still on it when the scan ends is, by construction, an opener with no closer anywhere later in the string — exactly the second category the problem's removal rule needs.

**Remaining implementation details:**

- **This is a one-sided fix to a two-sided problem, not a wrong algorithm.** The scan-time check (empty stack on `)`) and the post-scan check (leftover stack) are not redundant with each other — they catch symmetric but disjoint failure modes, and dropping either one silently under-removes.
- **Letters pass through untouched.** The `switch` only branches on `(`/`)`; the `default` (falling through to neither case) leaves letters alone, which is exactly right since the removal set never gets an entry for them.

**Patterns surfaced:** this is a first, single-instance cousin of P13's shape — not a full-aggregate collapse, but a *partial* one: the scan-time check is a complete answer for one direction of imbalance and is easy to mistake for a complete answer to the whole problem. Filed under P13's "Seen in" as a boundary-flavored variant, not a new pattern, since promoting a one-off variant would violate the catalog's own two-instances rule.

---

## Beat 2 — What A Frame Owns, And What Happens At The Edges Of Its Own Rule

### Score of Parentheses ([LeetCode 856](https://leetcode.com/problems/score-of-parentheses/))

Given a balanced string of `(` and `)`, compute its score by `"()" = 1`, `"AB" = A + B`, `"(A)" = 2·A`.

**Attempt 1 — apply the wrap rule unconditionally: pop the inner score, double it, add to parent.** The tutorial's own frame model says "a `)` pops the inside score and turns it into a whole-pair score." The wrap rule, `(A) = 2A`, is the headline rule for what a `)` does — it's the one most visibly stated in the problem, so it's the one a candidate reaches for first when turning "how does a `)` update the stack" into code: `contribution := 2 * inner`, no branch.

Counterexample (verified): `"()"`. On `)`, `inner` is `0` (nothing was opened inside this pair). `contribution := 2 * inner` computes `2 * 0 = 0`, and the parent gets `0 + 0 = 0`. The correct score of `"()"` is `1`. Run against `"(())"` the same bug still returns `0` where the correct answer is `2` — not a fluke of the smallest input, the same gap propagates upward through every level that ever bottoms out on an empty pair. **Why it's wrong:** the problem statement gives *two* base rules, `"()" = 1` and `"(A)" = 2A`, not one general formula that happens to cover both. `2A` and the empty-pair rule agree only if you're willing to say `2·0 = 1`, which is false — the empty pair isn't a degenerate case of the wrap rule, it's a separate rule that the wrap rule's formula was never written to absorb.

**What survives: branch on whether the frame's inside score is zero before applying the multiply.**

```go
func scoreOfParentheses(s string) int {
    st := []int{0}
    for i := 0; i < len(s); i++ {
        if s[i] == '(' {
            st = append(st, 0)
            continue
        }
        inner := st[len(st)-1]
        st = st[:len(st)-1]
        contribution := 1        // "()" base case
        if inner > 0 {
            contribution = 2 * inner // "(A)" wrap case
        }
        st[len(st)-1] += contribution
    }
    return st[0]
}
```

**One-line proof:** every close event is *either* an empty pair (`inner == 0`, contributes `1` by the problem's own first rule) *or* a wrapped pair (`inner > 0`, contributes `2·inner` by the second rule) — the two cases partition every possible close exactly, so checking which one applies before computing is not an extra safety net, it's implementing the rule the problem actually states.

**Remaining implementation details — a second, independent trap inside the same frame model:**

- **The bottom sentinel isn't decorative — removing it crashes, not just miscounts.** The stack starts as `[]int{0}`, a sentinel entry standing in for "the score outside every real pair." Verified: initialize `st` as `nil` instead (no sentinel) and run `"()"` — the close event pops the only frame that existed (`inner`), leaving `len(st) == 0`, and the next line, `st[len(st)-1] += contribution`, panics with `runtime error: index out of range [-1]`. This is a different failure mode from the missing-base-case bug above: that one silently returns a plausible-looking wrong number; this one crashes outright, because the merge step has no parent frame left to fold into. The reusable idea — an artificial frame at the bottom absorbs the outermost close so it never needs a special "am I the last one" branch — is the exact same move `math.MinInt` plays as the initial `end` in `decision-archaeology.md`'s Non-overlapping Intervals dissection, in a different tutorial, for the same reason: remove the sentinel and the first (or, here, outermost) case needs code of its own.
- **Side-by-side pairs need no special handling, and that's a feature of the frame model, not an oversight.** `"()()"`: after the first pair closes, its `1` is folded into the (shared) parent frame; the second pair opens and closes against the *same* parent frame, adding its own `1` on top. Two siblings landing in the same frame and simply accumulating is exactly what "`AB = A + B`" means — no extra bookkeeping earns its keep here.

**Patterns surfaced:** new — see P14 (a merge/contribution rule correct for the general case still needs its own explicit branch for the rule's stated degenerate case; the general formula does not automatically specialize correctly). New — see P16 (omitting a sentinel that absorbs the first/outermost operation turns a would-be special case into a crash, not silently wrong output — the loud/silent split P5 already tracks for boundary conventions, now for sentinels).

### Decode String ([LeetCode 394](https://leetcode.com/problems/decode-string/))

`k[encoded]` means the substring `encoded` repeated `k` times. Decode the whole string.

The frame idea here — `{ prev []byte, k int }`, snapshotted at push time — isn't in dispute; the tutorial derives it directly from "at pop time, `cur` is the inner result you just finished and `k` belongs to the outer level, so if you tried to grab them at pop time they'd already be gone." The trap is a different piece of state entirely: the *outer* accumulator that feeds `k` into the frame in the first place.

**Attempt — snapshot `k` into the frame correctly, but never reset the outer `k` variable afterward.** Digits accumulate into `k` with `k = k*10 + digit`; on `[`, push `frame{prev: cur, k: k}` and start a fresh `cur`. It's easy to write the push line, see that `k` has been captured into the frame, and move on without a line that explicitly zeroes the now-"used" outer `k` — nothing about the push statement itself signals that `k` is still live and about to be reused by the *next* number in the string.

Counterexample (verified): `"2[a]3[b]"`. Correct decode is `"aabbb"` (`2[a] = "aa"`, `3[b] = "bbb"`, concatenated). With the reset omitted: the first `[` correctly pushes `frame{prev: [], k: 2}` and `k` resets to... nothing — it's still `2` in memory. The digit `3` that follows doesn't overwrite `k`, it accumulates onto it: `k = k*10 + 3 = 2*10 + 3 = 23`. The second `[` pushes `frame{prev: cur, k: 23}`, and `b` gets repeated 23 times: the actual output is `"aa"` followed by 23 `b`s — verified length 25, not the correct 5-character `"aabbb"`. **Why it's easy to miss:** the frame itself is built correctly at every push — the bug is entirely in the *outer* scratch variable that feeds it, which looks like ordinary loop-local state and doesn't obviously belong to "the stack logic" a candidate is busy getting right.

**What survives: reset `k` (and, symmetrically, `cur`) the instant they're captured into a pushed frame.**

```go
case c == '[':
    st = append(st, frame{prev: cur, k: k})
    cur = []byte{}
    k = 0 // the captured value now belongs to the frame; the outer variable must not keep growing
```

**One-line proof:** `k` is scoped to "digits seen since the last `[` or the start of the string" by the problem's own grammar (`k[encoded]`, one multiplier per bracket) — once a `[` consumes those digits, the next digit sequence describes a *different* multiplier for a *different* pair, and nothing licenses treating it as a continuation of the last one.

**Remaining implementation details:**

- **`cur` needs the identical reset, for the identical reason, and it's asymmetric with `k` in one respect.** `cur = []byte{}` on `[` throws away nothing — the text built so far is already safely captured in `frame.prev`. Skipping *that* reset (but correctly resetting `k`) would splice the outer text in front of the inner text prematurely, a different-looking but same-shaped bug: forgetting that a scratch variable's old value is now spoken for by the frame that just captured it.
- **This is the same species of mistake as Beat 4's Circular Queue rear-pointer bug below, in miniature:** both are about a piece of mutable state whose *meaning* silently changes the instant it's captured or consumed, without the code marking that transition explicitly.

**Patterns surfaced:** new — see P15 (a shared mutable accumulator captured into a frame at push time must be reset immediately, or the next entity that reuses the variable silently inherits stale state).

---

## Beat 3 — A Collision Can Cascade; Checking Once Isn't Checking It Through

### Asteroid Collision ([LeetCode 735](https://leetcode.com/problems/asteroid-collision/))

Array of nonzero ints; positive moves right, negative moves left, magnitude is size. Equal-size collisions destroy both. Return survivors.

**Attempt 1 — check the current asteroid against the top of the stack once, react, move on.** A single incoming asteroid meeting a single stack top is the mental picture the problem statement paints directly ("two asteroids collide"), so the first draft treats it as one `if`: compare `x` to the top, resolve that one pairing, push whatever's left (if anything), advance to the next input asteroid.

Counterexample (verified): `[5, 10, -15]`. The correct result, `[-15]` (confirmed by the reference implementation below), requires `-15` to destroy *both* `10` and `5` in sequence — first the top (`10`, smaller magnitude, dies), then whatever is newly on top after that (`5`, also smaller, also dies) — before `-15` finally has nothing left to fight and lands. A single `if` resolves only the first of those: `10` dies, and the branch that should let `-15` keep fighting is never re-entered, so `-15` gets pushed immediately afterward *without* checking the newly-exposed `5`. Result: `[5, -15]` — verified, both asteroids reported as survivors, when `5` should also have been destroyed. **Why the single-check version looks finished:** it does correctly resolve *a* collision every time one is possible on the current top; what it misses is that destroying the top can expose a *new* top the current asteroid is still capable of colliding with, and "collide, then move to the next input" quietly assumes there's only ever one collision per incoming asteroid.

**What survives: a `while`/loop around the collision check, so a single incoming asteroid can chain through as many stack tops as it keeps beating.**

```go
func asteroidCollision(a []int) []int {
    var st []int
    for _, x := range a {
        alive := true
        for alive && x < 0 && len(st) > 0 && st[len(st)-1] > 0 {
            top := st[len(st)-1]
            switch {
            case top < -x:
                st = st[:len(st)-1] // top dies, x keeps fighting the next exposed top
            case top == -x:
                st = st[:len(st)-1] // both die
                alive = false
            default:
                alive = false // x dies
            }
        }
        if alive {
            st = append(st, x)
        }
    }
    return st
}
```

**One-line proof:** looping re-evaluates the *same* pairing question — "does the current asteroid beat the current top?" — against whatever is now exposed, so it's not a different check per iteration, it's the same one, correctly repeated until either the incoming asteroid dies or there's nothing left it can beat; a single `if` is exactly one iteration of that loop, silently assuming the loop would never need a second.

**Attempt 2 — handle the size comparison, but lump the equal-magnitude case in with "top wins."** Having fixed the cascade, a second natural shortcut: write the branch as two cases instead of three — `top < -x` (top dies) and everything else (`x` dies) — on the reasoning that "everything else" cleanly covers "top is bigger or equal."

Counterexample (verified): `[5, -5]`. The correct result is `[]` — equal magnitudes destroy each other, confirmed by the reference implementation. The two-case version's `else` branch fires when `top >= -x`, which includes the tie, and treats it identically to `top` strictly winning: `alive = false`, `top` stays on the stack untouched. Result: `[5]` — one survivor reported where there should be none. **Why it's wrong:** "equal" is not a special case of "bigger" here; the problem states a third, distinct outcome for it (both destroyed) that neither "top wins outright" nor "x wins outright" describes. This is the same shape `pitfall-patterns.md`'s P7 already tracks for sort ties — a tie assumed to fall safely into one of the two obvious buckets when the problem actually defines separate behavior for it — just arriving here as a comparison branch instead of a sort tie-break.

**Remaining implementation details:**

- **The inner loop is still O(n) total, not accidentally quadratic.** Every asteroid is pushed at most once and popped at most once across the entire outer scan, so the nested loop looks like it could be expensive per-element but amortizes to linear overall — worth stating explicitly rather than assuming a nested loop is automatically a complexity problem.
- **Only a negative asteroid meeting a positive top is ever a collision.** Two positives, two negatives, or a negative top under a positive incomer never trigger the inner loop's guard (`x < 0 && st[len(st)-1] > 0`) at all — they always just stack, which matches the physical picture (same-direction or already-diverging asteroids never meet).

**Patterns surfaced:** new — see P17 (a current element that can interact with more than one existing frame needs the interaction check to loop/cascade, not fire once). P7, confirmed in a new domain (equal-magnitude collision is an unsafe "tie" needing its own branch, not a case that falls safely into either neighboring outcome).

---

## Beat 4 — A Pointer's Role Has To Be Named, Or Arithmetic Reads The Wrong Slot

### Design Circular Queue ([LeetCode 622](https://leetcode.com/problems/design-circular-queue/))

Fixed capacity `k`. Support `EnQueue`, `DeQueue`, `Front`, `Rear`, `IsEmpty`, `IsFull`.

This section doesn't have a wrong *idea* to reject — a fixed-size ring buffer with `head`/`tail`/`size` is the only real design here. What breaks is skipping a piece of that state, or mis-stating what one of the surviving pointers actually names.

**Attempt 1 — track only `head` and `tail`; call the queue empty (and never full) whenever they're equal.** Without an explicit `size` counter, `head == tail` is the only signal available for "there's nothing here" — and it's tempting to stop there, since it's true the instant the queue starts empty.

Counterexample (verified): capacity `3`. Enqueue `1, 2, 3` fills the buffer; internally `tail` has wrapped back around to equal `head` (both `0`) purely as an artifact of the modular arithmetic, not because the queue is empty. A fourth `EnQueue(4)` with no `size` field to consult has nothing telling it to refuse: it writes `4` into `buf[0]`, silently overwriting the still-unread `1`. Verified: after the four enqueues, the buffer holds `[4, 2, 3]` — the value `1` is gone, with no error ever returned to the caller. **Why it's wrong:** `head == tail` is genuinely ambiguous between "zero elements" and "exactly `cap` elements" on a ring buffer — the two states are indistinguishable from the pointers alone, and picking one meaning for a condition that actually has two causes silently discards data instead of refusing the operation.

**What survives: an explicit `size` counter, checked before every `EnQueue`/`DeQueue`, that disambiguates what `head == tail` alone cannot.**

```go
func (q *MyCircularQueue) EnQueue(v int) bool {
    if q.size == q.cap { return false }
    q.buf[q.tail] = v
    q.tail = (q.tail + 1) % q.cap
    q.size++
    return true
}
```

**One-line proof:** `size` is incremented exactly once per successful enqueue and decremented exactly once per successful dequeue, so it always equals the true occupied-slot count regardless of where `head` and `tail` happen to land — it's the one piece of state whose value doesn't depend on modular wraparound, which is precisely the property `head`/`tail` alone lack.

**Attempt 2 — implement `Rear()` by reading `buf[tail]` directly.** `tail` is "the tail" and `Rear()` asks for the last element, so reading straight off `tail` reads like the obvious one-liner.

Counterexample (verified): same capacity-`3` queue after enqueuing `1, 2, 3` (`tail` has wrapped to `0`). `buf[tail]` reads `buf[0] = 1` — the *first* element ever enqueued, not the last. The correct read, `buf[(tail-1+cap)%cap]`, gives `buf[2] = 3`, the actual most recently written value. **Why it's wrong:** `tail` names the index the *next* write will land on, not the index the *last* write landed on — those are off by exactly one slot, and the two meanings get silently swapped the moment a candidate reads "tail" as "the back of the queue" instead of "where enqueue writes next." The `+cap` in the correct expression exists only to keep Go's `%` non-negative when `tail` is `0` (Go's `%` takes the sign of the dividend) — dropping it produces `-1 % 3 == -1` in Go, an out-of-range index, a second and independent way this exact line goes wrong.

**Remaining implementation details:**

- **Both bugs above are the same shape wearing different clothes.** Attempt 1 under-specifies what `head == tail` means; Attempt 2 over-trusts what `tail` names. Neither is a logic error in the traditional sense — both are cases where an index or a comparison *looks* self-explanatory and isn't, and nothing about the code will complain; it just silently reads or writes the wrong thing.
- **`Front()` doesn't have Attempt 2's problem, and it's worth saying why.** `head` genuinely does name "the oldest element's index" directly — no off-by-one adjustment needed — because dequeue always advances `head` *after* consuming the element there, matching "index of the next thing to read" to "index of the last unread thing" by construction. `tail`'s asymmetry (advanced *before* the next write can use it) is what creates the `Rear()` gap that `Front()` never has.

**Patterns surfaced:** new — see P18 (a pointer's role — next-free-slot vs. last-occupied-slot, or "empty" vs. "full" collapsing onto the same raw comparison — must be stated precisely, or the arithmetic silently reads or writes the wrong slot, with nothing to flag it).

---

## Beat 5 — Deferring "Visited" Past The Moment Of Discovery: Safe Or Not Depends On What It's Protecting

### Shortest Path in Binary Matrix ([LeetCode 1091](https://leetcode.com/problems/shortest-path-in-binary-matrix/))

In an `n×n` grid of 0/1, find the shortest 8-directional path from `(0,0)` to `(n-1,n-1)` through 0s; return its length, or `-1`.

**Attempt 1 — mark a cell visited when it's popped and processed, not when it's pushed.** "Visited" reads naturally as "I've looked at this," and looking at a cell happens when it's dequeued and its neighbors are examined — marking it at that moment, with a `if visited[r][c] { continue }` guard right after the pop, feels like the more literal place to put the check.

Verified (measured, not a wrong-answer counterexample this time — see below for why): building both versions and running them on empty `n×n` grids, the **distance answer comes out identical** at every size tested (`n = 3` through `160`, all correct). What differs is how much work gets done to get there: the mark-at-dequeue version pushes `1,483` cells at `n = 20` against `n² = 400`, and `101,443` cells at `n = 160` against `n² = 25,600` — a ratio that climbs from `3.71×` at `n=20` to `3.96×` at `n=160` and appears to be converging, not diverging. **Why the answer survives even though duplicates flood the queue:** BFS processes a strict FIFO, layer-by-layer order, so *the first time* any given cell is dequeued, it is guaranteed to be at the minimum distance reachable to it — any duplicate copy of that cell sitting later in the queue, enqueued by a different, later-processed neighbor, necessarily carries a distance `>=` the first copy's. The `if visited[r][c] { continue }` guard at pop time (lazy deletion) is what makes this safe: it doesn't need visited marked at push time to get the right answer, only to get it efficiently. This is worth stating plainly because it cuts against the intuition that "mark late" is simply a bug — here it's a real cost (measured, roughly a constant ~4× blow-up on an open grid, plausibly worse on denser or more re-convergent topologies) but not a correctness bug, and conflating "wasteful" with "wrong" would be its own mistake.

**What the accepted version does instead: mark visited at push (enqueue) time, so each cell enters the queue at most once, ever.**

```go
func shortestPathBinaryMatrix(g [][]int) int {
    n := len(g)
    if g[0][0] == 1 || g[n-1][n-1] == 1 { return -1 }
    q := []cell{{0, 0, 1}}
    g[0][0] = 1 // mark at enqueue: this cell can never be pushed again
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

**One-line proof:** marking at push means at most one copy of any cell is ever in the queue at a time, which is strictly stronger than "the first dequeue is correct" — it's "there is only ever one dequeue" — so the answer is identical to the lazy-deletion version but without paying to enqueue and later discard the duplicates.

**Remaining implementation details:**

- **Mutating the input grid as the visited set saves an explicit `O(n²)` allocation** — legitimate here because the problem doesn't forbid it, but worth naming as a deliberate trade rather than assuming every grid problem may destroy its input.
- **This result — same answer, different cost — is the calibration point for Beat 6 below, where the exact same "mark late" instinct, applied to a problem where the deferred mutation is itself the thing a counter depends on, does *not* survive.**

**Patterns surfaced:** new — see P19 (deferring when a discovery is committed past the moment it's found is safe exactly when what it's protecting is idempotently re-checked later; whether "wasteful" or "wrong" depends on that, not on the timing choice alone). First half of a two-part demonstration completed in Beat 6.

### Rotting Oranges ([LeetCode 994](https://leetcode.com/problems/rotting-oranges/))

Grid of 0 (empty), 1 (fresh), 2 (rotten). Every minute, each rotten orange rots its 4-neighbor fresh ones. Return minutes until none are fresh, or `-1` if some are unreachable.

**Attempt — decrement the `fresh` counter the moment a fresh neighbor is found, but forget to flip its grid cell to rotten right then too.** Multi-source BFS here (Q4 in the tutorial) discovers newly-rotten cells while scanning each rotten cell's neighbors; the two things that need to happen at that moment are "count one fewer fresh orange" and "mark this cell so it isn't treated as fresh again." Writing the counter update and reaching for the next neighbor, with the grid-mutation line meant to come right after, is an easy place for the second half to simply get dropped — especially since the loop still runs to completion and still returns *a* number, so nothing about the omission looks incomplete.

Counterexample (verified): grid `[2, 1, 2, 1, 1, 1, 1]` (one row) — a fresh orange at index `1` sits between two rotten oranges (indices `0` and `2`); indices `3, 4, 5, 6` form a chain hanging off index `2` that legitimately takes several more rounds to fully rot. Correct answer: `4` minutes (confirmed by the reference BFS below — index `1` rots in round 1, then the chain rots one cell per round through round 4). With the grid-flip omitted: **both** rotten neighbors of index `1` "discover" it as fresh in the very first round (nothing ever marks it rotten, so the second rotten neighbor's scan still sees a `1` there), each independently decrementing `fresh` — one physical orange gets counted as two. That extra, spurious decrement makes the `fresh` counter hit zero one full round early, and the loop's own termination guard, `for len(q) > 0 && fresh > 0`, stops the BFS before the last cell in the real chain (index `6`) is ever reached. Verified result: `3`, not `4` — a plausible-looking, silently wrong answer; index `6` is left permanently unrotted in the grid, and nothing in the returned value says so. **Why this is a different outcome from Beat 5's version of the same instinct:** there, the deferred check protected a boolean the algorithm re-examines and safely discards duplicates of (`visited[r][c]`, read again at dequeue). Here, the deferred check was supposed to protect a *count* that a termination condition depends on directly — and a count has no way to "notice" it was double-decremented for the same physical object. Idempotent re-checks tolerate duplicates; a non-idempotent side effect (decrementing a shared counter) does not.

**What survives: flip the grid cell to rotten in the same step that decrements `fresh` — the discovery and the commitment happen atomically, so no second discoverer can find the same cell still "fresh."**

```go
for i := 0; i < width; i++ {
    f := q[0]; q = q[1:]
    for _, d := range dirs {
        nr, nc := f.r+d[0], f.c+d[1]
        if nr >= 0 && nr < rows && nc >= 0 && nc < cols && g[nr][nc] == 1 {
            g[nr][nc] = 2 // committed here — a second rotten neighbor in this same round will see 2, not 1
            fresh--
            q = append(q, cell{nr, nc})
        }
    }
}
```

**One-line proof:** the `g[nr][nc] == 1` guard is the only thing preventing a cell from being "discovered" twice; that guard is only trustworthy at the instant the mutation that falsifies it (`g[nr][nc] = 2`) happens in the same breath as the check that relies on it, so any gap between "check" and "commit" is a window where a second, concurrent-within-the-round discovery reads stale state.

**Remaining implementation details:**

- **The bug needed a *shared* fresh cell to manifest — a grid where every fresh orange has exactly one rotten neighbor would have hidden it entirely.** Worth naming explicitly: a candidate could ship this bug, test it against a hand-picked small example with no shared neighbors, watch it return the right number, and conclude it's correct. The counterexample above was deliberately built to force two rotten sources onto one shared fresh cell — the class of input the bug depends on to surface at all.
- **This is Beat 5's P19 in its "wrong," not "merely slow," flavor** — same instinct (defer the commit past the moment of discovery), same mechanism (duplicates flood in before the commit lands), opposite verdict, because what's being protected differs.

**Patterns surfaced:** P19, confirmed in its second flavor (see catalog: the "silently wrong" counterpart to Shortest Path in Binary Matrix's "silently slower").

---

## Beat 6 — Two Edge Costs Need Two Ends Of A Deque, Not A Queue Carried Over From The Last Problem

### Minimum Cost to Make at Least One Valid Path in a Grid ([LeetCode 1368](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/))

Each cell holds an arrow (`1`=right, `2`=left, `3`=down, `4`=up). Following the arrow costs 0; changing direction costs 1 per cell changed. Return the minimum total cost to reach the bottom-right corner from `(0,0)`.

**Attempt 1 — reuse Beat 5's plain-queue BFS wholesale, tallying cost as it goes but never letting cost reorder the frontier.** This grid problem *looks* exactly like Q3/Q4's shortest-path-in-a-grid shape — same 4-directional neighbors, same "return a number when you reach the corner" structure — and a candidate who just finished several of those reaches for the identical plain FIFO queue, adding a `cost` field to the frame and returning it on arrival. The queue still processes in the order cells are *discovered*, which was exactly right when every edge cost the same.

Counterexample (verified): grid `[[1,1,3],[3,2,2],[1,1,4]]`. The correct minimum cost is `0` — the arrows already trace a free path all the way to the corner, confirmed by a reference Dijkstra solve. Plain-queue BFS (marking visited at first discovery, same as Q3's accepted pattern) returns `1`. **Why it fails:** a FIFO queue's processing order tracks *hop count* — how many cells away something was discovered — not *accumulated cost*. When a 0-cost edge and a 1-cost edge both lead to unvisited cells, the plain queue enqueues both as "one hop away" and processes them in arrival order, with no mechanism to let a 0-cost discovery jump ahead of an already-queued 1-cost one. The instinct that carried over correctly from Beat 5 — "discover once, mark visited immediately" — is still fine; what's missing is any signal that some discoveries deserve to cut the line.

**Attempt 2 — get the deque idea right, but reverse which end each cost goes to.** Once "some edges deserve to jump the queue" is the working theory, a deque is the obvious structure — but front and back are two symmetric-looking ends, and it's easy to push the cost you *just paid* to the front (it feels "urgent," it's what you just did) rather than the cost you *didn't* pay.

Measured (verified, and more interesting than a simple counterexample): pushing cost-1 discoveries to the front and cost-0 discoveries to the back does **not** produce a wrong final answer — 20,000 random small grids compared against a reference Dijkstra found zero mismatches. What it does instead is silently give up the algorithm's linear-time guarantee: instrumenting pop counts on random `n×n` grids shows the reversed version doing `3.4×` as many pops as the correct one at `n=5`, `8.7×` at `n=10`, `18.8×` at `n=15`, and `30.5×` at `n=20` — a ratio that keeps *growing*, not converging, unlike Beat 5's bounded ~4× blow-up. **Why it stays correct despite being backwards:** without an ordering invariant, the reversed version still relaxes `dist[nr][nc] = min(dist[nr][nc], dist[r][c] + cost)` correctly on every pop, and reprocesses a cell every time a cheaper path to it is found later — which is exactly Bellman-Ford-style repeated relaxation, correct by its own separate argument, just no longer bounded to one pop per cell. Getting the direction backwards doesn't break the math; it breaks the *reason* a deque was worth reaching for in the first place.

**What survives: cost-0 discoveries go to the front (same distance tier as the cell being expanded), cost-1 discoveries go to the back (one tier deeper) — preserving a non-decreasing front-to-back distance order at all times.**

```go
nd := dist[f.r][f.c] + cost
if nd < dist[nr][nc] {
    dist[nr][nc] = nd
    if cost == 0 {
        dq = append([]cell{{nr, nc}}, dq...) // front: same tier, process before anything deeper
    } else {
        dq = append(dq, cell{nr, nc})         // back: one tier deeper
    }
}
```

**One-line proof:** the deque's ordering invariant — every element's distance is within one unit of the element ahead of it — is exactly preserved by pushing 0-cost neighbors to the front (their distance ties the current front) and 1-cost neighbors to the back (their distance is exactly one more); reversing either assignment breaks the invariant the single-pass argument depends on, even though, as measured above, it doesn't break the arithmetic that eventually converges anyway.

**Remaining implementation details:**

- **Three or more distinct edge costs is where this technique's assumptions actually run out**, not two — the tutorial's own note on this. The deque's "at most a one-unit gap" invariant has no analog once costs aren't confined to `{0, 1}`; that's the line where the answer calls for Dijkstra instead.
- **The plain-queue failure (Attempt 1) is a correctness bug; the reversed-deque failure (Attempt 2) is a complexity bug — worth distinguishing out loud in an interview**, because "I tested it on the sample grid and it returned the right number" would have passed Attempt 2 on many inputs (it never produces a wrong answer) while still deserving a fix.

**Patterns surfaced:** P8, confirmed in a new domain (mechanical reuse of the immediately-preceding problem's plain-BFS template, without re-deriving that this problem's edges aren't uniformly weighted). P3, confirmed with a new nuance the catalog didn't have yet (a half-reversal that stays correct but silently gives up its complexity guarantee, rather than becoming outright wrong — see catalog for the addition).

---

*This note covers a representative slice of `stack-queue-staff-interview-prep-go.md` — the frame-identity family (S1), the frame-ownership and degenerate-base-case family (S2/S3), the cascading-interaction family (S4), fixed-capacity pointer semantics (Q1), and the visited-timing / multi-cost BFS families (Q3, Q4, Q6). It is not exhaustive the way the greedy note is over its own tutorial; the remaining sections (S5–S9, Q2, Q5, Q7, Q8) are open ground for a future pass. `pitfall-patterns.md` holds the reusable shapes this note contributed — several of them (P13, P19) recur within this note alone, satisfying the catalog's own bar for a new entry without waiting on a second tutorial to confirm them.*

# Stack And Queue (Non-Monotonic)

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn what a pop and a dequeue tell you, then solve each named problem as a small change.

This note deliberately excludes:

- monotonic stack and monotonic deque (covered in `monotonic-stack-queue-recreated.md`)
- priority queue / heap (covered in `priority-queue.md`)
- sliding window arithmetic (covered in `sliding-window.md`)

What remains is the rest. A stack holds work that cannot finish yet. A queue holds work that has to finish in the order it arrived. Each section below changes one thing about that definition.

## Part I: Stack

### S0. A stack holds paused work; each entry is called a frame

Think of a stack as **paused work**. You're scanning input, and every so often you start a new piece of work, but the event that closes it hasn't arrived yet (a matching `)`, a matching `]`, an `end` log entry). So the work waits on the stack.

One paused entry is called a **frame**. Same word as "stack frame" in a function call. What's *in* the frame is whatever you need to remember about that piece of work so you can resume it later.

![Stack: a stand of suspended work](assets/stack-queue-staff-interview-prep-go/stack-as-suspended-work.svg)

Concrete: scanning `(a+(b+c))` left to right, once the scanner is inside the inner `(`, two frames are alive.

- outer frame: "I was building `(a+…` and I'm waiting for my `)`"
- inner frame: "I'm building `(b+c…` right now"

You're always inside the top frame; every frame below is on hold.

What a frame *contains* depends on the problem. That is what varies across Part I:

| Problem                    | Frame holds                    | What event closes it     |
| -------------------------- | ------------------------------ | ------------------------ |
| LC 20 bracket check        | the opener char, e.g. `'('`    | the matching `')'`       |
| LC 856 paren score         | a running integer              | the matching `')'`       |
| LC 394 decode string       | `(prev text, multiplier k)`    | the matching `']'`       |
| LC 636 exclusive time      | `(function id, start time)`    | the matching `end` log   |

Two moves and one habit:

- **Push** opens a new frame at the top.
- **Pop** fires when the top frame's closing event arrives. Whatever the frame was building is committed and folded into the frame below.
- **The pop is a proof.** Before you write a loop, name what the next pop will prove: "this `(` just closed", "this number just got its operator applied", "this asteroid is dead".

Every section below changes exactly one thing: what a frame holds, what event closes it, or how a closed frame folds into its parent.

One habit to lock in early: when the input is an array, **store indexes, not values**. An index still lets you read the value, and it also gives you position, distance, width, and a way to write back into a result slot. A raw value can't do any of that.

The standard Go stack is just a slice:

```go
st := []int{}            // stack of ints
st = append(st, x)       // push
top := st[len(st)-1]     // peek
st = st[:len(st)-1]      // pop
empty := len(st) == 0
```

For structured frames, declare a small named type at the top of the function. Reads far better than an inline `[]struct{...}`:

```go
type frame struct {
    prev []byte
    k    int
}
var st []frame
```

---

### S1. When each frame just remembers which opener it is

The simplest use of the stack. Each frame holds just who it is — the opener character, or its index. A closer arrives, checks the top matches, and pops.

![Pairing: a closer pops its matching opener](assets/stack-queue-staff-interview-prep-go/bracket-pairing.svg)

**Problems**

- [LC 20](https://leetcode.com/problems/valid-parentheses/) Valid Parentheses
- [LC 921](https://leetcode.com/problems/minimum-add-to-make-parentheses-valid/) Minimum Add to Make Parentheses Valid
- [LC 1249](https://leetcode.com/problems/minimum-remove-to-make-valid-parentheses/) Minimum Remove to Make Valid Parentheses
- [LC 1614](https://leetcode.com/problems/maximum-nesting-depth-of-the-parentheses/) Maximum Nesting Depth

The one choice you make is what identity to store, and it falls out of what you have to report:

| You must report              | Stack stores  | Why                                            |
| ---------------------------- | ------------- | ---------------------------------------------- |
| valid / invalid              | open chars    | enough to check the last opener matches        |
| count of insertions / deletes| open chars    | `len(st)` at the end is the imbalance          |
| which positions to drop      | indexes       | you need to mutate the string by position      |
| max depth                    | nothing       | it's a counter's peak; the stack is unused     |

**Problem ([LC 20 Valid Parentheses](https://leetcode.com/problems/valid-parentheses/)):** Given `s` containing only `()[]{}`, return `true` iff every opener has a matching closer and they nest correctly.

```text
Input:  s = "([{}])"
Output: true

Input:  s = "(]"
Output: false
```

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

**Problem ([LC 1249 Minimum Remove to Make Valid Parentheses](https://leetcode.com/problems/minimum-remove-to-make-valid-parentheses/)):** Given `s` with `(`, `)`, and lowercase letters, remove the fewest parentheses to make `s` valid.

```text
Input:  s = "lee(t(c)o)de)"
Output: "lee(t(c)o)de"

Input:  s = "a)b(c)d"
Output: "ab(c)d"
```

Same loop, frame swapped from `byte` to `int`, because now you have to reach back and delete leftover positions:

```diff
- var st []byte
- st = append(st, c)
- if len(st) == 0 || st[len(st)-1] != pair[c] { return false }
- st = st[:len(st)-1]
+ var st []int
+ remove := make(map[int]bool)
+ for i := 0; i < len(s); i++ {
+     switch s[i] {
+     case '(':
+         st = append(st, i)
+     case ')':
+         if len(st) == 0 {
+             remove[i] = true          // ')' with nothing to close
+         } else {
+             st = st[:len(st)-1]
+         }
+     }
+ }
+ for _, i := range st { remove[i] = true }  // unmatched '(' left over
```

Store the character or the index: that is the only decision in this family, and it comes up again later.

---

### S2. When each frame carries a running number

The push/pop shape is exactly S1's; the one change is that a frame now carries a value that folds into the frame below when it closes. To see why that works for every problem in this family, **redraw the string as nested boxes.**

Every `(` opens a box. Only `(` opens a box, so a letter just drops into whatever box is currently open, and a `)` closes the top box. Boxes side by side are siblings; a box inside a box is nesting. Drawn this way, `(u(love)i)` shows `u`, the box `(love)`, and `i` side by side in the outer box; `love` is not inside `u`.

![Parentheses as nested boxes: every ( opens a box, side-by-side boxes are siblings, and each box is one stack frame](assets/stack-queue-staff-interview-prep-go/parens-as-boxes.svg)

The boxes are only the skeleton, the same for every problem. Each problem just decorates them: it writes something inside a box, and does something to the box when it closes.

- **Scoring (LC 856):** a box holds a **number**, and closing it **doubles** that number before folding it into the parent.
- **Word reversal (LC 1190):** a box holds **letters**, and closing it **reverses** them before folding them into the parent.

So the loop never changes. It uses the same three moves every time:

```text
(   push a fresh empty box onto the stack
    fill the top box as you scan
)   close: transform the top box, then fold it into the box below
```

**A check that works for every problem in the family.** At each step the number of open boxes on the stack must equal the number of `)` still owed — which is nothing but S1's balance count, `(# '(' so far) − (# ')' so far)`. You can never have three open boxes with only two closes left to come. Because the input here is guaranteed balanced this holds for free, so use it in reverse, as a check on *your* code: if the open-box count ever drifts from the closes still owed, your push/pop is wrong — a `(` that forgot to push, or a `)` that folded the wrong number of times — not the string. Letters never move the count; only `(` opens a box.

```text
scanning (u(love)i)     open = boxes on the stack, owed = ) still to arrive

   char    open    owed
   (       1       1
   u       1       1    ← a letter opens no box
   (       2       2
   love    2       2
   )       1       1
   i       1       1
   )       0       0
```

The two columns match every row, all the way down to `0`. Before you trust any answer — a score, a reversed string, later a decoded `k[...]` — run this in your head: each `(` pushed exactly one box, each `)` folded exactly one back down. That equality is the fastest way to know your framing is right on a problem you have never seen.

**Problems**

- [LC 856](https://leetcode.com/problems/score-of-parentheses/) Score of Parentheses
- [LC 1021](https://leetcode.com/problems/remove-outermost-parentheses/) Remove Outermost Parentheses
- [LC 1190](https://leetcode.com/problems/reverse-substrings-between-each-pair-of-parentheses/) Reverse Substrings Between Each Pair of Parentheses

**Problem ([LC 856 Score of Parentheses](https://leetcode.com/problems/score-of-parentheses/)):** Given a balanced string of `(` and `)`, compute its score by the rules `"()" = 1`, `"AB" = A + B`, `"(A)" = 2·A`.

```text
Input:  s = "(()(()))"
Output: 6                (inner () = 1, (()) = 2, 1 + 2 = 3, outer doubles it)

Input:  s = "(())"
Output: 2
```

**First, read "score," not "square."** We are assigning a value to a balanced group of parentheses. There is no squaring operation.

The scoring rules are those two box moves made concrete — add siblings, double on wrap:

- An empty box `()` is the smallest unit, worth `1`.
- Boxes side by side add: `()()` is `1 + 1 = 2`.
- A box wrapped around something doubles it: `(())` is `2 × 1 = 2`.

```text
()        = 1
()()      = 1 + 1 = 2                 side-by-side boxes add
(())      = 2 × 1 = 2                 wrapping doubles
(()())    = 2 × (1 + 1) = 4           add inside, then wrap
(()(()))  = 2 × (1 + (2 × 1)) = 6     evaluate inside-out
```

Each frame answers one question: **how much have the completed boxes inside this still-open `(` scored so far?**

- On `(`, push `0`: the new box has nothing completed inside it yet.
- On `)`, the top box is finished. Turn its inside score into the whole box's score — `0 → 1` for `()`, otherwise `x → 2x` — and add that into the box below, because the box that just closed is now one completed child of its parent.

The important distinction: **a frame stores the score *inside* an open box, not the box's final score.** Closing is what converts inside-score into whole-box-score.

Now watch the stack build character by character on `(()(()))` — the bottom row is the sentinel root outside all parentheses:

![Stack trace on (()(())): each ( pushes a fresh 0; each ) turns the top box into its score, 1 for an empty pair or double otherwise, and folds it into the box below, ending at 6](assets/stack-queue-staff-interview-prep-go/stack-trace-856.svg)

Terracotta is the box being filled; every `(` pushes a fresh `0` on top of it. Sage is a box that just received a child's score; every `)` turns the top value into `1` or `2x` and adds it down. The root ends holding `6`.

```go
func scoreOfParentheses(s string) int {
    st := []int{0}                 // total score outside all pairs
    for i := 0; i < len(s); i++ {
        if s[i] == '(' {
            st = append(st, 0)     // new pair: nothing completed inside it yet
            continue
        }
        inner := st[len(st)-1]
        st = st[:len(st)-1]        // this pair is now closed
        contribution := 1          // empty pair () → 1
        if inner > 0 {
            contribution = 2 * inner   // wrapped contents (A) → 2 × A
        }
        st[len(st)-1] += contribution  // completed pair now belongs to its parent
    }
    return st[0]
}
```

Keep the sentinel `0` at the bottom. Without it, closing the outermost box would find an empty stack and need an `if empty { ... }` branch. With it, every close has a parent to fold into.

**Problem ([LC 1190 Reverse Substrings Between Each Pair of Parentheses](https://leetcode.com/problems/reverse-substrings-between-each-pair-of-parentheses/)):** Reverse the substring between each matched pair, then drop all parens.

```text
Input:  s = "(u(love)i)"
Output: "iloveu"

Input:  s = "(ed(et(oc))el)"
Output: "leetcode"
```

Same loop with two changes: a box now fills with **letters** instead of a number, and closing **reverses** the box instead of doubling it. Watch the identical stack on `(u(love)i)`:

![Stack trace on (u(love)i): each ( pushes an empty buffer; letters append to the top buffer; each ) reverses the top buffer and appends it to the buffer below, ending at iloveu](assets/stack-queue-staff-interview-prep-go/stack-trace-1190.svg)

`u` drops into the outer box; `(love)` fills its own box; closing it reverses `love → evol` and appends, so the outer box now reads `uevol`; then `i` appends and the final close reverses `uevoli → iloveu`. The same fill-then-fold steps as LC 856 — only the cell contents and the close rule differ.

The whole change from the score code is the frame type and the transform on close:

```diff
- st := []int{0}
- contribution := 1; if inner > 0 { contribution = 2*inner }
- st[len(st)-1] += contribution
+ st := [][]byte{ {} }
+ // '(' : push a fresh []byte{}
+ // ')' : reverse the top []byte, then append into the parent
+ // letter c : append c to the top []byte
```

Nothing else moves. To remember the family: **each `(` opens a box; on close, transform the box and fold it into its parent — decide what fills a box and what closing does, and the problem falls out.**

---

### S3. When each frame is a struct with several fields

Same loop again. The frame is now a small struct — it carries multiple things you'll need at pop time (a partial buffer, a multiplier, a pending sign).

![Decode String: nested frames carry prev and k](assets/stack-queue-staff-interview-prep-go/nested-decode-frames.svg)

**Problems**

- [LC 394](https://leetcode.com/problems/decode-string/) Decode String
- [LC 224](https://leetcode.com/problems/basic-calculator/) Basic Calculator (`+`, `-`, parens)
- [LC 227](https://leetcode.com/problems/basic-calculator-ii/) Basic Calculator II (`+ - * /`, no parens)
- [LC 772](https://leetcode.com/problems/basic-calculator-iii/) Basic Calculator III (`+ - * /` and parens)
- [LC 736](https://leetcode.com/problems/parse-lisp-expression/) Parse Lisp Expression

**Problem ([LC 394 Decode String](https://leetcode.com/problems/decode-string/)):** `k[encoded]` means the substring `encoded` repeated `k` times. Decode the whole string.

```text
Input:  s = "3[a2[c]]"
Output: "accaccacc"       (2[c] = "cc", a + cc = "acc", repeated 3 times)

Input:  s = "3[a]2[bc]"
Output: "aaabcbc"
```

The merge rule is "repeat the closed frame's text `k` times and append into the parent". The frame stores what it needs so pop can run:

```go
type frame struct {
    prev []byte // what the outer level had built up to the '['
    k    int   // multiplier to apply to whatever closes us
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
            cur = append(top.prev, bytes.Repeat(cur, top.k)...)
        default:
            cur = append(cur, c)
        }
    }
    return string(cur)
}
```

Why `prev` and `k` are stored at push time and not pop time: at pop time, `cur` is the inner result you just finished and `k` belongs to the *outer* level. If you tried to grab them at pop time they'd already be gone.

The Basic Calculator family shares this skeleton with different fields:

```text
LC 394 frame:  { prev []byte, k int }
LC 224 frame:  { prevSum int, sign int }
LC 772 frame:  { prevSum int, sign int }   // '*' '/' fold into the running term in O(1)
```

**Problem ([LC 224](https://leetcode.com/problems/basic-calculator/) / [LC 227](https://leetcode.com/problems/basic-calculator-ii/) / [LC 772](https://leetcode.com/problems/basic-calculator-iii/) Basic Calculator I / II / III):** Evaluate an arithmetic expression string. I: `+ -` and parens. II: `+ - * /` (integer division), no parens. III: all four ops and parens.

```text
LC 224
Input:  s = "(1+(4+5+2)-3)+(6+8)"
Output: 23

LC 227
Input:  s = "3+2*2"
Output: 7

LC 772
Input:  s = "2*(5+5*2)/3+(6/2+8)"
Output: 21
```

A single Basic Calculator that handles `+ - * /` and nested parens:

```go
func calculate(s string) int {
    var st []int
    sign := byte('+')       // the sign that applies to the next number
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
            st[len(st)-1] /= n
        }
    }
    s = s + "+"             // sentinel to flush the last number
    i := 0
    for i < len(s) {
        c := s[i]
        switch {
        case c == ' ':
        case c >= '0' && c <= '9':
            num = num*10 + int(c-'0')
        case c == '(':
            j := matchingParen(s, i)
            num = calculate(s[i+1 : j])
            i = j
        default:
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

`+ -` push terms onto the stack; `* /` fold into the current top. So the stack ends up as a list of additive terms and the answer is just their sum. That handles precedence without a parser.

---

### S4. When the arriving element can destroy tops before it lands

So far, whatever arrived went straight onto the stack. Change that. The new element can act: it may pop one or more tops as it collides with them, and it may itself die in the process. There's a small collision loop *inside* the per-element step.

![Asteroid Collision: the current pops tops until it lands or dies](assets/stack-queue-staff-interview-prep-go/asteroid-collision.svg)

**Problems**

- [LC 735](https://leetcode.com/problems/asteroid-collision/) Asteroid Collision
- [LC 2390](https://leetcode.com/problems/removing-stars-from-a-string/) Removing Stars from a String
- [LC 1209](https://leetcode.com/problems/remove-all-adjacent-duplicates-in-string-ii/) Remove All Adjacent Duplicates II
- [LC 1047](https://leetcode.com/problems/remove-all-adjacent-duplicates-in-string/) Remove All Adjacent Duplicates

**Problem ([LC 735 Asteroid Collision](https://leetcode.com/problems/asteroid-collision/)):** Array of nonzero ints; positive moves right, negative moves left, magnitude is size. Equal-size collisions destroy both. Return survivors.

```text
Input:  asteroids = [10,2,3,-5]
Output: [10]             (-5 destroys 3, destroys 2, then hits 10 and is destroyed)

Input:  asteroids = [5,10,-5]
Output: [5,10]

Input:  asteroids = [8,-8]
Output: []
```

A positive asteroid flies right, a negative one flies left. They only meet when a negative arrives and finds a positive on top of the stack. Smaller magnitude explodes; equal magnitudes explode both.

```go
func asteroidCollision(a []int) []int {
    var st []int
    for _, x := range a {
        alive := true
        for alive && x < 0 && len(st) > 0 && st[len(st)-1] > 0 {
            top := st[len(st)-1]
            switch {
            case top < -x:
                st = st[:len(st)-1]   // top dies, x keeps going
            case top == -x:
                st = st[:len(st)-1]   // both die
                alive = false
            default:
                alive = false         // x dies
            }
        }
        if alive {
            st = append(st, x)
        }
    }
    return st
}
```

The inner while looks like it could blow up the runtime, but each frame is pushed once and popped once across the whole scan. Total work stays O(n).

**Problem ([LC 1209 Remove All Adjacent Duplicates in String II](https://leetcode.com/problems/remove-all-adjacent-duplicates-in-string-ii/)):** Repeatedly remove any `k` adjacent equal characters until no more can be removed.

```text
Input:  s = "deeedbbcccbdaa", k = 3
Output: "aa"

Input:  s = "pbbcggttciiippooaais", k = 2
Output: "ps"
```

Same skeleton with a different collision rule: the "collision" is character equality, and the frame holds a counter that resets to 1 or grows and pops when it hits `k`:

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

Frame becomes `{ ch, count }` because you need O(1) access to the running count of identical chars on top.

---

### S5. When the "closer" is a token like `..` or backspace

The pop trigger is no longer a paired character. A token like `..` or a `#` (backspace) *is* the closing event — it says "step back one".

![Simplify Path: pop trigger is a symbolic step-back](assets/stack-queue-staff-interview-prep-go/simplify-path.svg)

**Problems**

- [LC 71](https://leetcode.com/problems/simplify-path/) Simplify Path
- [LC 844](https://leetcode.com/problems/backspace-string-compare/) Backspace String Compare
- [LC 1003](https://leetcode.com/problems/check-if-word-is-valid-after-substitutions/) Check If Word Is Valid After Substitutions

**Problem ([LC 71 Simplify Path](https://leetcode.com/problems/simplify-path/)):** Given a Unix-style absolute path with `.`, `..`, and repeated `/`, return the canonical form.

```text
Input:  path = "/a/./b/../../c/"
Output: "/c"             (a, skip ., b, pop b, pop a, c)

Input:  path = "/home/"
Output: "/home"
```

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

Here **the stack stores the result, not the input**: whatever is left on it at the end is the answer. Many string-normalization problems work this way.

---

### S6. A parallel stack for an O(1) running stat

The main stack is unchanged. Alongside it, keep a **parallel stack** whose top always answers a derived question in O(1) — the current minimum, the current frequency, an accumulated increment.

![Min Stack: a parallel stack mirrors the running minimum](assets/stack-queue-staff-interview-prep-go/min-stack-mirror.svg)

**Problems**

- [LC 155](https://leetcode.com/problems/min-stack/) Min Stack (and [LC 716](https://leetcode.com/problems/max-stack/) Max Stack)
- [LC 1381](https://leetcode.com/problems/design-a-stack-with-increment-operation/) Design a Stack With Increment Operation
- [LC 895](https://leetcode.com/problems/maximum-frequency-stack/) Maximum Frequency Stack

**Problem ([LC 155 Min Stack](https://leetcode.com/problems/min-stack/)):** Support `push`, `pop`, `top`, and `getMin`, all in O(1).

```text
Push(-2)
Push(0)
Push(-3)
GetMin() → -3
Pop()
Top()    → 0
GetMin() → -2
```

Invariant, in one sentence:

> `mins[d]` is the minimum of every element at depth `<= d`.

Push respects it (`mins.append(min(top, x))`), pop respects it (both stacks pop together, so lower depths are untouched).

```go
type MinStack struct {
    data []int
    mins []int
}

func (s *MinStack) Push(x int) {
    s.data = append(s.data, x)
    if len(s.mins) == 0 || x < s.mins[len(s.mins)-1] {
        s.mins = append(s.mins, x)
    } else {
        s.mins = append(s.mins, s.mins[len(s.mins)-1])
    }
}
func (s *MinStack) Pop()        { s.data = s.data[:len(s.data)-1]; s.mins = s.mins[:len(s.mins)-1] }
func (s *MinStack) Top() int    { return s.data[len(s.data)-1] }
func (s *MinStack) GetMin() int { return s.mins[len(s.mins)-1] }
```

**Problem ([LC 895 Maximum Frequency Stack](https://leetcode.com/problems/maximum-frequency-stack/)):** Support `push(x)` and `pop()`, where `pop` returns the most frequent element (ties: the one most recently pushed).

```text
Push(5)  Push(7)  Push(5)  Push(7)  Push(4)  Push(5)
Pop() → 5
Pop() → 7
Pop() → 5
Pop() → 4
```

Same idea generalized: instead of one auxiliary stack you keep a *family of stacks indexed by frequency*. Push increments the element's frequency `f` and appends it to `groups[f]`. Pop always reads the top of `groups[maxFreq]` and decrements.

![Maximum Frequency Stack as one stack per frequency: pushing 5,7,5,7,4,5 puts each value's k-th copy into groups[k], so 5 climbs freq 1 to 2 to 3; pop peels the top of the highest non-empty group, returning 5,7,5,4 as maxFreq steps 3,2,2,1](assets/stack-queue-staff-interview-prep-go/freq-stack-groups.svg)

On `push 5, 7, 5, 7, 4, 5`, each value's k-th copy lands in `groups[k]`, so `5` climbs `freq 1 → 2 → 3`. Then `pop` peels the top of the highest non-empty group — `5` (group 3), `7`, `5` (group 2), `4` (group 1) — and `maxFreq` steps down as each group empties.

```go
type FreqStack struct {
    freq    map[int]int
    groups  map[int][]int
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

Each occurrence of `x` sits in a *different* group `g = freq[x]`, in the order it arrived. Reading from `groups[maxFreq]` therefore gives the most recent occurrence of the most-frequent element , which is what the problem asks for.

---

### S7. Two stacks used together

One stack is LIFO. Chain two, and you can simulate FIFO, or a back/forward history — anything with two directions.

![Queue from two stacks: pour in→out flips the order](assets/stack-queue-staff-interview-prep-go/queue-from-two-stacks.svg)

**Problems**

- [LC 232](https://leetcode.com/problems/implement-queue-using-stacks/) Implement Queue using Stacks
- [LC 1472](https://leetcode.com/problems/design-browser-history/) Design Browser History
- [LC 173](https://leetcode.com/problems/binary-search-tree-iterator/) BST Iterator (single stack, covered in S8 — same amortized argument)

**Problem ([LC 232 Implement Queue using Stacks](https://leetcode.com/problems/implement-queue-using-stacks/)):** Support `push(x)`, `pop`, `peek`, `empty` on a FIFO queue using only two stacks.

```text
Push(1)
Push(2)
Push(3)
Pop()   → 1              (out was empty, so 1, 2, 3 are poured from in)
Push(4)                  (waits in "in")
Pop()   → 2
Peek()  → 3
Empty() → false
```

`in` receives pushes; `out` serves pops. Whenever `out` runs dry, **pour** all of `in` into `out` — reversing order once. Every element moves at most twice, so each operation is amortized O(1).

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

**Problem ([LC 1472 Design Browser History](https://leetcode.com/problems/design-browser-history/)):** Support `visit(url)` (drops forward history), `back(steps)`, `forward(steps)`.

```text
BrowserHistory("leetcode.com")
Visit("google.com")
Visit("facebook.com")
Visit("youtube.com")
Back(1)    → "facebook.com"
Back(1)    → "google.com"
Forward(1) → "facebook.com"
Visit("linkedin.com")
Forward(2) → "linkedin.com"
```

Same shape: `back` holds pages behind the current one, `fwd` holds pages ahead. `Visit(url)` clears `fwd` (you broke the timeline). Every move pushes the current page onto the *other* stack — that symmetry is what keeps both directions correct.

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

---

### S8. The stack IS the call stack (iterative tree/list walks)

Every recursive walk over a tree or nested structure has a call stack. Make that stack explicit and you get an iterator: emit one value, pause, resume on the next call.

![Iterative inorder: the stack holds the left spine of unfinished ancestors](assets/stack-queue-staff-interview-prep-go/iterative-inorder.svg)

**Problems**

- [LC 94](https://leetcode.com/problems/binary-tree-inorder-traversal/) Binary Tree Inorder (iterative)
- [LC 144](https://leetcode.com/problems/binary-tree-preorder-traversal/) / [LC 145](https://leetcode.com/problems/binary-tree-postorder-traversal/) Pre / Post-order iterative
- [LC 173](https://leetcode.com/problems/binary-search-tree-iterator/) BST Iterator (streaming inorder)
- [LC 341](https://leetcode.com/problems/flatten-nested-list-iterator/) Flatten Nested List Iterator
- [LC 590](https://leetcode.com/problems/n-ary-tree-postorder-traversal/) / [LC 589](https://leetcode.com/problems/n-ary-tree-preorder-traversal/) N-ary iterative walks

**Problem ([LC 173 BST Iterator](https://leetcode.com/problems/binary-search-tree-iterator/)):** Iterator over inorder traversal of a BST. `next()` returns the next value; `hasNext()` says whether more remain. Both amortized O(1), memory O(h).

```text
Input:  root = [5,3,7,1,4,null,8]
Output: Next() → 1, 3, 4, 5, 7, 8; HasNext() → false

Input:  root = [7,3,15,null,null,9,20]
Output: Next() → 3, 7, 9, 15, 20; HasNext() → false
```

A frame on the stack means "I've already emitted everything in your left subtree, but not you yet." Popping the top emits its value; then descend into the popped node's right subtree and push its left spine.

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

Every node is pushed once and popped once over the iterator's lifetime, so `Next` is amortized O(1). Stack height is O(h), which is why this is the answer when memory has to be O(h) and not O(n).

**Problem ([LC 341 Flatten Nested List Iterator](https://leetcode.com/problems/flatten-nested-list-iterator/)):** Iterator over a possibly-nested list of integers.

```text
Input:  nestedList = [[1,1],2,[1,1]]
Output: [1,1,2,1,1]

Input:  nestedList = [1,[4,[6]]]
Output: [1,4,6]
```

The frame generalizes from "tree node" to "iterator over a list". The pop happens when the top iterator runs out; the push happens when it yields a nested list.

```go
type NestedIterator struct {
    st [][]*NestedInteger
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
        it.st[len(it.st)-1] = top[1:]        // advance parent's tail
        it.st = append(it.st, head.GetList()) // then descend
    }
    return false
}
func (it *NestedIterator) Next() int {
    it.HasNext()
    top := it.st[len(it.st)-1]
    head := top[0]
    it.st[len(it.st)-1] = top[1:]
    return head.GetInteger()
}
```

The stack here acts as a hand-written generator. In a language with coroutines you'd `yield`; in Go you keep the yield state on this stack.

---

### S9. When frames record time on a log of start/end events

Same engine as S3, but the input is a log of `start` / `end` events instead of characters. A `start` opens a frame; an `end` closes the top frame and commits its running time.

![Exclusive Time: each open event pushes; each end event commits](assets/stack-queue-staff-interview-prep-go/exclusive-time-frames.svg)

**Problems**

- LC 636 Exclusive Time of Functions
- LC 591 Tag Validator (frames are open HTML-like tags)
- LC 1106 Parsing A Boolean Expression (frame carries an operator + list of children)

**Problem ([LC 636 Exclusive Time of Functions](https://leetcode.com/problems/exclusive-time-of-functions/)):** `n` functions run on one CPU. Logs are `"id:start:t"` or `"id:end:t"`. Return the exclusive time each function spent running (paused while nested calls run).

```text
Input:  n = 2, logs = ["0:start:0","1:start:2","1:end:5","0:end:6"]
Output: [3,4]            (function 0 ran units 0, 1, 6; function 1 ran units 2 to 5)
```

Each frame is `{ funcID, startTime }`. On a `start` at time `t`, credit the currently running function with `t - prev` and push a fresh frame. On an `end`, credit the top frame with `t - prev + 1` and pop.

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
        } else {
            top := st[len(st)-1]
            st = st[:len(st)-1]
            res[top.id] += t - prev + 1
            prev = t + 1
        }
    }
    return res
}
```

`prev` is not the top frame's start time. It's the timestamp when the top frame most recently started running (which resets every time another function pauses it). This off-by-one is the most common mistake on this problem.

---

## Part II: Queue

The queue half changes one thing from the stack definition: the pop rule fires in **arrival order**, not reverse.

### Q0. A queue is a promise to serve work in the order it arrived

Every enqueue schedules a future commitment. Every dequeue proves the oldest outstanding one has been honored, and nothing newer jumped ahead.

![Queue: a commitment to honor work in arrival order](assets/stack-queue-staff-interview-prep-go/queue-as-commitments.svg)

BFS is the direct payoff: a node at distance `d` cannot leave the queue before every node at distance `< d`. That is why BFS finds shortest paths in unweighted graphs.

The same three things can change: what "arrival" means, when the front is allowed to leave, and what a node stands for.

Go's canonical queue is a slice with drop-and-reslice:

```go
q := []int{}
q = append(q, x)      // enqueue
front := q[0]         // peek
q = q[1:]             // dequeue (doesn't free the backing array)
empty := len(q) == 0
```

Reslicing is fine when total enqueues are bounded by `n`. For long-lived structures (Q1, Q2) prefer a ring buffer; the backing array otherwise leaks.

---

### Q1. Fixed capacity: ring buffer

Give the queue a hard cap and reuse the backing array in a circle. Track `head`, `tail`, `size` and everything else follows.

![Ring buffer: head, tail, size in a fixed-capacity circle](assets/stack-queue-staff-interview-prep-go/ring-buffer.svg)

**Problems**

- LC 622 Design Circular Queue
- LC 641 Design Circular Deque
- LC 346 Moving Average from Data Stream

**Problem ([LC 622 Design Circular Queue](https://leetcode.com/problems/design-circular-queue/)):** Fixed capacity `k`. Support `EnQueue`, `DeQueue`, `Front`, `Rear`, `IsEmpty`, `IsFull`.

```text
MyCircularQueue(6)
EnQueue(1) … EnQueue(5)  → true (five times)
DeQueue()  → true
DeQueue()  → true        (head = 2, tail = 5, holds 3, 4, 5)
EnQueue(6) → true        (buf[5] = 6, tail wraps to 0)
DeQueue()  → true        (head = 3)
Front()    → 4
Rear()     → 6
IsFull()   → false
```

Invariant:

```text
head : index of the oldest element
tail : index where the next enqueue will write
size : number of valid elements

EnQueue x: buf[tail]=x; tail=(tail+1)%cap; size++
DeQueue:   head=(head+1)%cap; size--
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

Two details to explain:

- **Why store `size`?** `head == tail` means empty *or* full otherwise. Storing `size` disambiguates and gives you the full capacity.
- **Why `(tail-1+cap)%cap` for `Rear`?** `tail` is the write slot, not the last written index. The `+cap` keeps `%` non-negative in Go (Go's `%` takes the sign of the dividend).

**Problem ([LC 346 Moving Average from Data Stream](https://leetcode.com/problems/moving-average-from-data-stream/)):** Fixed window size `k`. `next(val)` returns the average of the last `k` values seen (or fewer at the start).

```text
MovingAverage(3)
Next(1)  → 1.0
Next(10) → 5.5           ((1 + 10) / 2)
Next(3)  → 4.66667       ((1 + 10 + 3) / 3)
Next(5)  → 6.0           ((10 + 3 + 5) / 3, the 1 was evicted)
```

Same ring with the job downgraded — just carry a running sum, subtract the evicted element:

```diff
- respond to Front / Rear
+ maintain sum; on overflow, sum -= buf[head] before overwriting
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

---

### Q2. When the front leaves because it went stale in time

Same queue, one change: the eviction rule is no longer "size hit cap" — it's "the front's timestamp fell out of the window `[now − W, now]`".

![Time window: drop the front while its timestamp is older than now − W](assets/stack-queue-staff-interview-prep-go/time-window-eviction.svg)

**Problems**

- LC 933 Number of Recent Calls
- LC 359 Logger Rate Limiter
- LC 362 Design Hit Counter
- LC 1610 Maximum Number of Visible Points

**Problem ([LC 933 Number of Recent Calls](https://leetcode.com/problems/number-of-recent-calls/)):** `ping(t)` records a ping at time `t` (times are non-decreasing) and returns the number of pings in the range `[t-3000, t]`.

```text
RecentCounter()
Ping(1)    → 1
Ping(100)  → 2
Ping(3001) → 3
Ping(3002) → 3           (window [2, 3002], the ping at 1 is dropped)
```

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

Amortized O(1) per Ping, same argument as the two-stack queue in S7 — each timestamp is enqueued once and dequeued once over the structure's whole life.

**Problem ([LC 362 Design Hit Counter](https://leetcode.com/problems/design-hit-counter/)):** `hit(t)` records a hit at second `t`; `getHits(t)` returns the number of hits in the last 5 minutes (past 300 seconds).

```text
Hit(1)  Hit(2)  Hit(3)
GetHits(4)   → 3
Hit(300)
GetHits(300) → 4
GetHits(301) → 3
```

One wrinkle: the spec allows heavy call volume. The queue solution above is O(hits) per call. A **bucketed circular array of 300 seconds** trades exactness for a memory bound: `bucket[t%300]` is `(time, count)`; on `hit(t)`, if `bucket[t%300].time != t`, reset it; on `getHits(t)`, sum buckets whose `time >= t-299`. Constant memory regardless of QPS.

---

### Q3. Queue as a BFS frontier (shortest paths in unweighted graphs)

Same enqueue/dequeue. The elements are now graph nodes, and the front-to-back order *is* the distance order from the source.

![BFS frontier: a queue dequeues whole layers in distance order](assets/stack-queue-staff-interview-prep-go/bfs-frontier.svg)

**Problems**

- LC 102 Binary Tree Level Order
- LC 199 Binary Tree Right Side View
- LC 1091 Shortest Path in Binary Matrix
- LC 752 Open the Lock (covered thoroughly in Q5)

Two coding shapes, use whichever the question needs:

**A — level per outer iteration** (when you need the level number or the layer's width):

```go
for len(q) > 0 {
    width := len(q)
    for i := 0; i < width; i++ {
        n := q[0]; q = q[1:]
        // process n, enqueue children
    }
    level++
}
```

**B — distance carried in the frame** (when nodes enter the queue at different levels):

```go
type frame struct{ node *TreeNode; d int }
q := []frame{{root, 0}}
for len(q) > 0 {
    f := q[0]; q = q[1:]
    // ...
}
```

**Problem ([LC 1091 Shortest Path in Binary Matrix](https://leetcode.com/problems/shortest-path-in-binary-matrix/)):** In an `n×n` grid of 0/1, find the shortest 8-directional path from `(0,0)` to `(n-1,n-1)` through 0s; return its length, or `-1`.

```text
Input:  grid = [[0,1],[1,0]]
Output: 2

Input:  grid = [[0,0,0],[1,1,0],[1,1,0]]
Output: 4
```

Grid BFS:

```go
func shortestPathBinaryMatrix(g [][]int) int {
    n := len(g)
    if g[0][0] == 1 || g[n-1][n-1] == 1 { return -1 }
    type cell struct{ r, c, d int }
    q := []cell{{0, 0, 1}}
    g[0][0] = 1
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

Two easy-to-miss pieces:

- **Mark visited at enqueue time.** If you wait until dequeue, the same cell can enter the queue through several neighbors first, blowing up the queue and breaking the distance layering.
- Mutating the input grid saves an O(n²) `visited` allocation. Fine when the spec doesn't forbid it.

---

### Q4. Seed every source at once (multi-source BFS)

One BFS, not many. Push every source into the queue upfront. The distance BFS records at each cell is the distance to the *nearest* source.

![Multi-source BFS: seed every source at distance 0](assets/stack-queue-staff-interview-prep-go/multi-source-bfs.svg)

**Problems**

- LC 994 Rotting Oranges
- LC 542 01 Matrix
- LC 286 Walls and Gates
- LC 1162 As Far From Land as Possible

**Problem ([LC 994 Rotting Oranges](https://leetcode.com/problems/rotting-oranges/)):** Grid of 0 (empty), 1 (fresh), 2 (rotten). Every minute, each rotten orange rots its 4-neighbor fresh ones. Return minutes until none are fresh, or `-1` if some are unreachable.

```text
Input:  grid = [[2,1,1,1,2],[1,1,1,1,1],[1,1,1,1,1]]
Output: 4                (both 2s spread at once; the last fresh orange is at distance 4)

Input:  grid = [[2,1,1],[1,1,0],[0,1,1]]
Output: 4

Input:  grid = [[2,1,1],[0,1,1],[1,0,1]]
Output: -1
```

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
                q = append(q, cell{r, c})  // every rotten cell is a source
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

LC 542 (01 Matrix) is the same skeleton with sources = all the `0`s; write the distance grid as BFS proceeds. LC 286 flips it: sources = gates, targets = empty rooms.

Recognizing the pattern: whenever a problem asks "for each X, distance to the nearest Y", flip it. BFS from every Y at once, and the distance you land at X is the answer. Remember this for grid problems.

---

### Q5. When the "node" is a configuration string (state-graph BFS)

The graph isn't given. A neighbor function generates it on demand from the current state — a lock combination, a word, a board layout.

![State-graph BFS: nodes are configurations, edges are moves](assets/stack-queue-staff-interview-prep-go/state-graph-bfs.svg)

**Problems**

- LC 752 Open the Lock
- LC 127 Word Ladder
- LC 773 Sliding Puzzle
- LC 909 Snakes and Ladders

**Problem ([LC 752 Open the Lock](https://leetcode.com/problems/open-the-lock/)):** 4-wheel lock; each wheel is a digit 0..9 with wrap. Turning one wheel one slot counts as one move. Deadends can't be visited. Start at `"0000"`; return the minimum moves to reach `target`, or `-1`.

```text
Input:  deadends = ["0201","0101","0102","1212","2002"], target = "0202"
Output: 6                (0000 → 1000 → 1100 → 1200 → 1201 → 1202 → 0202)

Input:  deadends = ["8888"], target = "0009"
Output: 1
```

Each state is a 4-digit string; each digit can go `+1` or `-1` (mod 10), yielding 8 neighbors:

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
        orig := b[i]
        for _, delta := range [2]byte{1, 9} {
            b[i] = (orig-'0'+delta)%10 + '0'
            out = append(out, string(b))
        }
        b[i] = orig
    }
    return out
}
```

Strings are the easiest hashable identity in Go — the canonical string *is* the state.

**Bidirectional BFS** — when branching is high (Word Ladder), expand from both ends and stop when the frontiers meet. Always expand the smaller side. Unidirectional cost is `b^d`; bidirectional is `2 · b^(d/2)`.

```text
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

---

### Q6. When edges cost 0 or 1: use a deque (0-1 BFS)

Edges have exactly two costs, 0 and 1. A plain queue would lose the distance ordering. A **deque** doesn't: push 0-cost neighbors to the front (same distance as current), 1-cost neighbors to the back (one deeper).

![0-1 BFS: push cost-0 to the front, cost-1 to the back](assets/stack-queue-staff-interview-prep-go/zero-one-bfs.svg)

**Problems**

- LC 1368 Minimum Cost to Make at Least One Valid Path in a Grid
- LC 2290 Minimum Obstacle Removal to Reach Corner
- LC 1129 Shortest Path with Alternating Colors

**Problem ([LC 1368 Minimum Cost to Make at Least One Valid Path in a Grid](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/)):** Each cell holds an arrow (`1`=right, `2`=left, `3`=down, `4`=up). Following the arrow costs 0; changing one cell's arrow costs 1. Return the minimum total cost to reach `(rows-1, cols-1)` from `(0,0)`.

```text
Input:  grid = [[1,1,1,1],[2,2,2,2],[1,1,1,1],[2,2,2,2]]
Output: 3

Input:  grid = [[1,1,3],[3,2,2],[1,1,4]]
Output: 0
```

The grid's arrow points one way; following the arrow costs 0, any other direction costs 1.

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
    dq := []cell{{0, 0}}

    arrowDir := [5][2]int{{}, {0,1}, {0,-1}, {1,0}, {-1,0}}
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
                    dq = append([]cell{{nr, nc}}, dq...) // front
                } else {
                    dq = append(dq, cell{nr, nc})        // back
                }
            }
        }
    }
    return dist[rows-1][cols-1]
}
```

The push-front reslice above is O(n) — fine for explaining, wrong for prod. Use a doubly-linked list or a manually maintained ring in real code.

The invariant that keeps this correct: distances in the deque are non-decreasing front→back with at most a one-unit gap. Cost-0 to the front preserves it; cost-1 to the back preserves it. Three distinct costs would break it — that's when you need Dijkstra.

---

### Q7. Two queues used together

Symmetric to S7. Two queues can simulate a stack, or model two-sided turn-taking like Dota's Senate.

**Problems**

- LC 225 Implement Stack using Queues
- LC 1700 Number of Students Unable to Eat Lunch
- LC 649 Dota2 Senate

**Problem ([LC 225 Implement Stack using Queues](https://leetcode.com/problems/implement-stack-using-queues/)):** Support `push`, `pop`, `top`, `empty` on a LIFO stack using only queue operations.

```text
Push(1)
Push(2)
Top()   → 2
Pop()   → 2
Empty() → false
```

One queue, expensive push:

```go
type MyStack struct{ q []int }
func (s *MyStack) Push(x int) {
    s.q = append(s.q, x)
    for i := 0; i < len(s.q)-1; i++ {
        s.q = append(s.q, s.q[0])
        s.q = s.q[1:]
    }
}
func (s *MyStack) Pop() int    { v := s.q[0]; s.q = s.q[1:]; return v }
func (s *MyStack) Top() int    { return s.q[0] }
func (s *MyStack) Empty() bool { return len(s.q) == 0 }
```

The two-queue version does the work on push instead: push to the empty queue, then drain the other into it. Same O(n) per push, O(1) per pop. Worth knowing both — pop-heavy variants flip which side rotates.

**Problem ([LC 649 Dota2 Senate](https://leetcode.com/problems/dota2-senate/)):** String of `R` and `D` — senators voting in a round-robin. In each turn a senator may ban one senator from the other party. The last party with a senator standing wins.

```text
Input:  senate = "RD"
Output: "Radiant"

Input:  senate = "RDD"
Output: "Dire"
```

Two queues of senator indices, one per party. Whichever front is smaller votes first and bans the other party's front. The actor re-queues at index `+ n` so they get to vote again in the next round after everyone with a fresher index.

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

The queue is doing exactly one job: it makes senators act in arrival order and re-enter the back of the line.

---

### Q8. When the queue is a literal conveyor belt

Not a frontier, not a window — an actual line of people or cards. The FIFO discipline is the physics of the problem.

![Reveal Cards: simulate the inverse procedure on a queue of positions](assets/stack-queue-staff-interview-prep-go/reveal-cards-conveyor.svg)

**Problems**

- LC 950 Reveal Cards in Increasing Order
- LC 1700 Number of Students Unable to Eat Lunch (Q7 fits, but this framing is cleaner)
- LC 933 Number of Recent Calls (covered in Q2)

**Problem ([LC 950 Reveal Cards in Increasing Order](https://leetcode.com/problems/reveal-cards-in-increasing-order/)):** Given `deck`, return an ordering so that the procedure "take top and reveal; take new top and move it to the bottom; repeat" reveals cards in increasing order.

```text
Input:  deck = [17,13,11,2,3,5,7]
Output: [2,13,3,11,5,17,7]   (reveals 2, 3, 5, 7, 11, 13, 17)
```

Pick an ordering for the deck so that this procedure yields cards in increasing order.

The trick is to run the **inverse procedure** on a queue of positions. Enqueue positions `0..n-1`. For each card in sorted order: dequeue a position (that's where this card lands), then dequeue another position and send it to the back.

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

The queue's rotation mirrors the reveal-and-bottom rotation of the actual procedure. Once you see the inverse, it takes about five lines.

---

## Recap — pattern map

Every row is one tweak away from a neighbor.

| Section | What changed | Frame | What a removal proves |
| --- | --- | --- | --- |
| S1 Pairing | nothing | char / index | "this opener just closed" |
| S2 Partial | frame owns a number | `{ score }` | inner scored; fold into parent |
| S3 Multi-field | frame is a struct | `{ prev, k }` etc. | inner finished; replay `k` times, or apply sign |
| S4 Collisions | current is active | value or `{ ch, count }` | top was destroyed (or merged) by current |
| S5 Symbolic close | close event is a token | segment | step-back consumed one segment |
| S6 Aux stack | parallel stat | mirror stack | derived stat at this depth no longer needed |
| S7 Two stacks | two engines | element | element moved to its serving stack |
| S8 Iterative recursion | frame is a call frame | tree node / iterator | left spine already emitted; now me |
| S9 Timed frames | events, not chars | `{ id, start }` | a function ended; commit its time |
| Q1 Ring | fixed capacity | element + head/tail | oldest commitment honored |
| Q2 Time window | eviction by clock | `{ ts }` | stale commitment expired |
| Q3 BFS frontier | elements are nodes | node or `{ node, d }` | layer at distance d done |
| Q4 Multi-source | multiple sources seeded | cell | nearest source found |
| Q5 State graph | nodes are configs | hashable state | shortest transformation found |
| Q6 0-1 deque | two edge costs | cell | distance label finalized |
| Q7 Two queues | two engines | element | LIFO/duel simulated by FIFO |
| Q8 Conveyor | literal line | element / index | this person / card was served |

Two lines to remember:

- **Stack: suspended work; the pop is a proof.** Name what the next pop will prove; write the loop.
- **Queue: work in arrival order; the dequeue is a guarantee.** Name what the next dequeue will guarantee; write the loop.

---

## Cheats

- "Iterative DFS" / "recursive without recursion" → S8.
- "Validate / parse / score brackets, parens, calculator, `k[...]`" → S2 / S3.
- "Each new element may destroy or merge with old ones" → S4 (not monotonic — the check is asymmetric and stateful).
- "Design a stack with O(1) extra metric" → S6.
- "Implement X using Y" → S7 / Q7. The trick is amortized analysis.
- "Shortest in unweighted graph / grid" → Q3.
- "For each cell, distance to the nearest X" → Q4.
- "Shortest sequence of transformations" → Q5.
- "Two edge weights only, 0 and 1" → Q6.
- "Last N events / last W seconds of events" → Q2.
- "Simulate a literal line / conveyor / voting round" → Q8. Don't reach for a heap.

## Practice ladder

Each next problem is one tweak on the last. Solve in order.

1. LC 20 Valid Parentheses → LC 1249 → LC 921
2. LC 856 Score of Parentheses → LC 1190 → LC 1021
3. LC 394 Decode String → LC 224 → LC 227 → LC 772
4. LC 735 Asteroid Collision → LC 1209 → LC 2390
5. LC 71 Simplify Path → LC 844 (stack, then two-pointer)
6. LC 155 Min Stack → LC 716 → LC 1381 → LC 895
7. LC 232 Queue using Stacks → LC 1472
8. LC 94 Inorder iterative → LC 173 → LC 341
9. LC 636 Exclusive Time → LC 591 → LC 1106
10. LC 622 Circular Queue → LC 641 → LC 346
11. LC 933 Recent Counter → LC 362 → LC 359
12. LC 102 Level Order → LC 199 → LC 1091
13. LC 994 Rotting Oranges → LC 542 → LC 286 → LC 1162
14. LC 752 Open the Lock → LC 127 (also bidirectional) → LC 773
15. LC 1368 Min Cost Valid Path → LC 2290
16. LC 225 Stack using Queues → LC 649 Dota2 Senate
17. LC 950 Reveal Cards → LC 1700

# Decision Archaeology: Bit Manipulation And Bitmasks

Companion to `markdown/dsa/bitmask.md`. That note builds the tools one at a time: single-bit masks, `n & (n-1)`, `x & -x`, XOR cancellation, column counts, prefix masks, submasks. This note plays the developer who reaches each problem, writes the version that looks like a fair reading of the tool, and breaks it with a verified input. Same method and shared catalog as `decision-archaeology.md` and `pitfall-patterns.md`.

Every wrong version below was run in Go against the correct version or a brute-force checker. Inputs are the smallest found that expose the bug.

Bit bugs differ from sort-key and boundary bugs. The sample input usually passes, because small positive numbers hide three things: operator precedence, integer width, and the difference between "no common bit" and "no common letter". Each beat ends with the check that would have caught it.

## 0. How Each Beat Works

1. The problem and the tool it uses from `bitmask.md`.
2. The tempting version, and why it looks right.
3. The verified input where it fails: wrong output, true output.
4. The version that survives and the assumption it still makes.
5. The reusable pattern, tagged against `pitfall-patterns.md`.

---

## Beat 1. Counting Bits

### Number of 1 Bits ([LC 191](https://leetcode.com/problems/number-of-1-bits/))

```text
Input:  n = 11     (1011)
Output: 3
```

**Attempt 1: add the masked bit.** The loop reads bit `i` with `n & (1<<i)` and adds it to the count. It looks like "AND with a mask gives the bit".

`n = 11` returns `11`, not `3`. The AND returns `2^i` when the bit is set, not `1`: `1 + 2 + 8 = 11`. Samples whose set bits are all at position 0 pass. Fix: compare with `0`, or use `(n >> i) & 1`.

**Attempt 2: `for n > 0` over a signed type.** On `int(-1)` it returns `0`; the true count for the 32-bit pattern is `32`. The loop exits at once because `-1 > 0` is false. Switching to `for n != 0` fixes the exit test but `-1 >> 1` is still `-1`, so the loop never ends. LC 191 passes `uint32`; the bug appears when the type is `int`.

**What survives:** `for n != 0 { n &= n - 1; count++ }` on an unsigned value, or `bits.OnesCount`.

**Tell:** for every loop that shifts or tests `> 0`, run `-1` and `MinInt`.

**Pattern:** P6 (domain-assumption creep). The tutorial assumed `n >= 0`.

---

## Beat 2. Power Of Two And Power Of Four

### Power of Two ([LC 231](https://leetcode.com/problems/power-of-two/))

```text
Input:  n = 16
Output: true
```

**Attempt: `n & (n-1) == 0`.** A power of two has one set bit, so clearing it leaves `0`. The test is right for every positive `n`.

It returns `true` for `0`, because `0 & -1 == 0`. It also returns `true` for `-2147483648` (the LC lower bound): `n - 1` wraps to the maximum positive value, which shares no bit with `n`. Checked with `int32`; `math.MinInt64` fails the same way on `int`.

`bits.OnesCount(uint(n)) == 1` has the same hole: the sign bit is the only set bit of `MinInt`, so the count is 1.

**What survives:** `n > 0 && n&(n-1) == 0`.

### Power of Four ([LC 342](https://leetcode.com/problems/power-of-four/))

**Attempt: `n > 0 && n & 0x55555555 != 0`.** The mask has 1s at even positions, and powers of four have their one bit at an even position.

`n = 5` (`101`) returns `true`; `5` is not a power of four. The mask test says "some set bit is at an even position". It does not say "exactly one bit is set". Both checks are needed: power of two and even position.

The mirrored mask `0xAAAAAAAA` selects odd positions and accepts `2`, which is a power of two but not of four.

**Tell:** a necessary condition on one property (position) cannot replace the property it was layered on (single bit).

**Patterns:** P6 for the sign edge, P17 (necessary condition mistaken for sufficient) for `0x5555...` alone.

---

## Beat 3. Bitwise AND Of A Range

### Bitwise AND of Numbers Range ([LC 201](https://leetcode.com/problems/bitwise-and-of-numbers-range/))

```text
Input:  left = 5, right = 7
Output: 4
```

**Attempt 1: `left & right`.** Only the two ends are ANDed. On the sample it returns `5`, not `4`: `6 = 110` is in the range and clears bit 0. `left = 1, right = 3` returns `1`, not `0`. Any middle number can clear a bit that both ends keep, whenever the range crosses a bit boundary.

**Attempt 2: AND every number.** Correct but `O(right - left)`, up to about 2 billion steps. The bug is time, not output, so a small test never shows it.

**Attempt 3: shift both ends until equal, return the shifted value.** Right idea (the answer is the common high prefix), but `5, 7` returns `1` because the prefix is not shifted back left by the number of shifts. The count `s` must be kept and the result returned as `l << s`.

**Attempt 4: clear the lowest bit of `right` while `right >= left`.** The condition is one character off from the tutorial's `>`. With `left = right = 5` it returns `4` instead of `5`: the loop clears a bit even though the range holds one number. The loop must stop when `right <= left`.

**What survives:** `for right > left { right &= right - 1 }`.

**Why `>` and not `>=`:** the step `right &= right-1` is justified only while `right - 1` is still in the range, which needs `right - 1 >= left`, that is `right > left`.

**Pattern:** P5 (boundary convention); the loop guard carries a proof, not a style.

---

## Beat 4. Adding Without Plus

### Sum of Two Integers ([LC 371](https://leetcode.com/problems/sum-of-two-integers/))

```text
Input:  a = 2, b = 3
Output: 5
```

**Attempt 1: `a ^ b`.** XOR is the sum digit in each column. It returns `1` for `2 + 3`. The carries are dropped.

**Attempt 2: loop `while a & b != 0` and return `a`.** The loop stops when no column carries. But then `a` is not yet the sum: `a ^ b` was never applied on the last pass. `a = 1, b = 2` returns `1`, true `3`. Loop on `b != 0`.

**Attempt 3: update `a` first, then compute the carry.**

```go
a ^= b
carry := (a & b) << 1 // reads the new a
```

`2 + 3` returns `-1`. The carry must be computed from the old `a`. After `a ^= b` the old `a & b` is gone.

**What survives:** `carry := (a & b) << 1` first, then `a ^= b`, then `b = carry`. In Go the loop ends for negative inputs too (`-2 + 3 = 1`, `-1 + 1 = 0`) because the carry shifts out past bit 63.

**Tell:** in a simultaneous update, every right-hand side reads the values from before any assignment.

**Pattern:** P60 (a name that moves): `a` denotes a different value after the XOR.

---

## Beat 5. XOR Cancellation

### Single Number and Missing Number ([LC 136](https://leetcode.com/problems/single-number/), [LC 268](https://leetcode.com/problems/missing-number/))

```text
Input:  nums = [3,0,1]
Output: 2
```

**Attempt (LC 268): XOR only the array.** `3 ^ 0 ^ 1 = 2`, which is the right answer, so the sample passes. The result is a coincidence: the XOR of the present numbers equals the missing one only when `0 ^ 1 ^ ... ^ n` is 0, which happens when `n % 4 == 3`. `[0,1]` returns `1`, true `2`. `[1]` returns `1`, true `0`.

**Attempt (LC 268): XOR index and value, starting from `0`.** The indexes cover `0..n-1`. The value `n` is never cancelled, so `[0,1]` returns `0`, true `2`. Start with `x = len(nums)`.

**Attempt (LC 137): reuse XOR when every number appears three times.** A triple adds 3 to a column, and `3 mod 2 = 1`. `[2,2,3,2]` returns `1`, true `3`. XOR keeps count mod 2. The new problem needs count mod 3.

**What survives:** LC 268 starts at `x = len(nums)`. LC 137 counts each column mod 3.

**Tell:** a sample that passes does not prove cancellation. Choose a sample whose full XOR `0 ^ ... ^ n` is not 0.

**Pattern:** P5 (technique copied from the neighbouring problem), P30 (the missing sentinel index `n`).

---

## Beat 6. Splitting By A Bit

### Single Number III ([LC 260](https://leetcode.com/problems/single-number-iii/))

```text
Input:  nums = [1,2,1,3,2,5]
Output: [3,5]
```

**Attempt: split by `v & x != 0`, where `x = a ^ b`.** The XOR of everything is `a ^ b`, and the split bit must be one where `a` and `b` differ. Using the whole of `x` as the mask looks like "all the differing bits".

On the sample `x = 3 ^ 5 = 110`. `3 & 110 != 0` and `5 & 110 != 0`, so both land in the same group. The function returns `[6, 0]`. A group is separated only if exactly one of `a`, `b` has the tested bit. Taking all of `x` tests "any differing bit", and `a` and `b` can each have a different one.

**What survives:** a single bit of `x`, usually the lowest: `low := x & -x`.

**Tell:** a mask with more than one bit answers "any", not "this one". Split on one bit.

**Pattern:** P17 (necessary condition mistaken for sufficient). Differing somewhere is necessary; differing at the tested bit is what separates.

---

## Beat 7. Column Counts In A Fixed Width

### Single Number II ([LC 137](https://leetcode.com/problems/single-number-ii/))

```text
Input:  nums = [0,1,0,1,0,1,99]
Output: 99
```

**Attempt 1: build the result in `int`.** The loop counts 32 columns and sets `result |= 1 << k`. For `[-2,-2,-2,-1]` it returns `4294967295`, true `-1`. Bit 31 of a negative `int32` is the sign bit, but in a 64-bit `int` it is an ordinary high bit, and bits 32 to 63 were never set. Build in `int32`.

**Attempt 2: the two-variable form with the updates in the wrong order.**

```go
nt := (twos ^ v) &^ ones   // uses the old ones
ones = (ones ^ v) &^ twos
twos = nt
```

`[2,2,3,2]` returns `0`, true `3`. The second update must read the new `ones`. `ones = ...` first, then `twos = (twos ^ v) &^ ones`.

The sample `[0,1,0,1,0,1,99]` returns `98` under the wrong order, so it catches this one. It passes under the `int` version, because every value is positive.

**Tell:** run one negative single value, and run the sample.

**Patterns:** P6 (width and sign), P60 (the update order decides what the name means).

---

## Beat 8. Greedy On The Top Bit

### Maximum XOR of Two Numbers ([LC 421](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/))

```text
Input:  nums = [3,10,5,25,2,8]
Output: 28
```

**Attempt 1: XOR the two largest numbers.** Large numbers have large high bits. Sample result: `25 ^ 10 = 19`, true `28` (`5 ^ 25`). XOR rewards bits that differ, not size. `5 = 00101` and `25 = 11001` differ at bits 4, 3, 2.

**Attempt 2: forget to accumulate the prefix mask.** With `prefixMask = 1 << k` at each step (not `|=`), only one bit is compared, not the whole prefix. The sample returns `16`.

**Attempt 3: build the answer from the lowest bit.** A bit is worth more than all the lower bits together, so the answer must be decided from the top. Looping `k` from 0 up grows `prefixMask` over the low bits, so `v & prefixMask` keeps the wrong part of each number. On the sample it returns `15`, true `28`.

The adjacent-sorted heuristic is covered in `decision-archaeology-trie.md` Beat 5.

**What survives:** from bit 30 down; at each bit try `want = best | 1<<k` over prefixes taken with the growing mask.

**Pattern:** P50 (a proxy for size, here the numeric magnitude, does not bound XOR).

---

## Beat 9. Enumerating Subsets

### Subsets ([LC 78](https://leetcode.com/problems/subsets/))

```text
Input:  nums = [1,2,3]
Output: [[],[1],[2],[1,2],[3],[1,3],[2,3],[1,2,3]]
```

**Attempt 1: test the bit as `mask&1<<j != 0`.** In Go, `&` and `<<` have the same precedence and associate left to right, so this is `(mask&1) << j`. It tests only bit 0 of `mask`. The sample returns `[[] [1 2 3] [] [1 2 3] [] [1 2 3] [] [1 2 3]]`. Write `mask&(1<<j)`.

**Attempt 2: run it on a duplicate input.** `[1,2,2]` produces `[2]` twice and `[1,2]` twice: eight subsets, true six. A mask is an index set. Two index sets can hold equal values. Subsets II needs sorting plus a duplicate rule, and bitmask enumeration alone does not give it.

**Tell:** whenever a shift and an AND meet in one expression, add parentheses. A one-element input such as `[5]` returns `[[],[5]]` under both versions, so it cannot catch the precedence slip. Use at least two elements.

**Patterns:** P22 (dedupe by value, not by index) and P62 (language semantics hidden by a small positive sample).

---

## Beat 10. Masks As Sets Of Letters

### Maximum Product of Word Lengths ([LC 318](https://leetcode.com/problems/maximum-product-of-word-lengths/))

```text
Input:  words = ["abcw","baz","foo","bar","xtfn","abcdef"]
Output: 16
```

**Attempt 1: `1 << c` with `c` a letter.** Without `- 'a'` the shift count is 97 or more, and in Go `1 << 97` on an `int` is `0`. Every mask is 0, every pair "shares nothing", and `["a","aa"]` returns `2`, true `0`. The sample also fails: 24, not 16.

**Attempt 2: test `mask[i]&mask[j] != 0`.** The sign of the test is inverted: it picks pairs that share a letter. On the sample it returns `24` (`abcw` × `abcdef`, which share `abc`).

**Attempt 3: deduplicate words by mask and keep the first length.** Words with the same letter set but different lengths: `["a","aa","bbb"]` keeps `"a"` for the mask `{a}`, and returns `3`, true `6` (`aa × bbb`). Keep the longest word per mask.

**Patterns:** P62 for the shift width, P22 for the dedupe: a key is safe only if it keeps what the objective needs, here the longest length.

---

## Beat 11. Prefix Masks

### Longest Substring With Even Vowel Counts ([LC 1371](https://leetcode.com/problems/find-the-longest-substring-containing-vowels-in-even-counts/))

```text
Input:  s = "eleetminicoworoep"
Output: 13
```

**Attempt 1: no entry for the empty prefix.** `"aa"` returns `0`, true `2`. `bcbcbc` returns `5`, true `6`. The sample passes (`13`), because its answer does not start at index 0. Set `first[0] = -1`.

**Attempt 2: store the latest index of a mask.** After the lookup, write `first[mask] = i` every time. The sample returns `3`, true `13`, `"aa"` returns `2`, and `bcbcbc` returns `1`, true `6`. The code now finds the shortest valid substring. A longest span between equal masks needs the earliest index.

**Tell:** after the first sample, run a string whose whole length is the answer.

**Patterns:** P30 (sentinel for the empty prefix), P53 (the first occurrence is kept; a refresh turns longest into shortest).

---

## Beat 12. Counting With One Odd Letter

### Number of Wonderful Substrings ([LC 1915](https://leetcode.com/problems/number-of-wonderful-substrings/))

```text
Input:  word = "aba"
Output: 4
```

**Attempt 1: reuse Beat 11's rule.** Look up only the same mask. `"aba"` returns `0`, true `4`. Equal masks mean every letter is even. "At most one odd" also accepts masks that differ in exactly one bit.

**Attempt 2: skip `count[0] = 1`.** `"aba"` returns `2`, `"aabb"` returns `5`, true `9`. Substrings that begin at index 0 have no earlier prefix to match.

**Attempt 3: write `count[mask]++` before the probes.** The prefix matches itself, which counts an empty substring at every position. `"aba"` returns `7`, true `4`; `"a"` returns `2`, true `1`. Probe first, then record.

**Pattern:** P5 (a lookup rule copied from the neighbour), P30, P52 (a probe after its own write matches itself).

---

## Beat 13. Submask Enumeration

### Submasks of a mask (used by bitmask DP)

```text
mask = 1011:  1011 -> 1010 -> 1001 -> 1000 -> 0011 -> 0010 -> 0001
```

**Attempt: step with `sub = sub - 1`.** Plain decrement visits `1011 → 1010 → ... → 0001`, which includes `0111`, `0110`, `0101`, `0100`. These are not submasks of `1011`. For `mask = 1011` the loop visits 11 values instead of 7. In a DP, those extra states read masks that do not exist. The step must be `(sub - 1) & mask`.

**Attempt: expect `sub = 0` to be visited.** The tutorial loop `for sub := mask; sub > 0; ...` stops before `0`. If the empty submask matters (for example, "pick nothing"), handle it outside the loop.

**Pattern:** none new. The tell is to enumerate `mask = 1011` by hand and compare the count with `2^popcount - 1`.

---

## Beat 14. Reversing And Counting Over Many Values

### Reverse Bits ([LC 190](https://leetcode.com/problems/reverse-bits/))

```text
Input:  n = 43261596
Output: 964176192
```

**Attempt: `for n > 0`, as in LC 191.** Leading zeros of the input become trailing zeros of the output and must be shifted in. `n = 1` returns `1`, true `2147483648`. The sample returns `15065253`, true `964176192`. The loop runs 32 times, always.

### Counting Bits ([LC 338](https://leetcode.com/problems/counting-bits/))

```text
Input:  n = 5
Output: [0,1,1,2,1,2]
```

**Attempt: `ans[i] = ans[i-1] + (i & 1)`.** The previous number is not `i` minus its last bit. `n = 5` returns `[0 1 1 2 2 3]`. The recurrence is `ans[i>>1] + (i&1)` or `ans[i&(i-1)] + 1`.

**Pattern:** P5. A loop shape copied from a nearby problem fits one input family. LC 191 counts to the highest set bit; LC 190 needs all 32 positions.

---

## Summary Table

| Problem | Tool | First instinct | Verified failure | Patterns |
| --- | --- | --- | --- | --- |
| Number of 1 Bits (191) | `n & 1`, shift | add `n & (1<<i)` | `n=11` gives `11`, true `3` | P6 |
| Power of Two (231) | `n & (n-1)` | skip the sign check | `0` and `-2147483648` give `true` | P6 |
| Power of Four (342) | mask `0x5555...` | mask alone | `5` gives `true` | P17 |
| Range AND (201) | clear lowest bit | `left & right` | `5,7` gives `5`, true `4` | P5 |
| Range AND (201) | loop guard | `right >= left` | `5,5` gives `4`, true `5` | P5 |
| Sum of Two Integers (371) | XOR + carry | carry from the updated `a` | `2,3` gives `-1`, true `5` | P60 |
| Missing Number (268) | XOR cancellation | XOR the array only | `[0,1]` gives `1`, true `2` | P30 |
| Single Number II (137) | column count | XOR again | `[2,2,3,2]` gives `1`, true `3` | P5 |
| Single Number III (260) | split by a bit | mask is all of `a^b` | sample gives `[6,0]` | P17 |
| Single Number II (137) | width | `int` result | `[-2,-2,-2,-1]` gives `4294967295` | P6 |
| Maximum XOR (421) | top-bit greedy | XOR the two largest | sample gives `19`, true `28` | P50 |
| Subsets (78) | bit test | `mask&1<<j` | sample repeats `[1 2 3]` | P62 |
| Subsets (78) | duplicates | masks as value sets | `[1,2,2]` gives 8 subsets, true 6 | P22 |
| Max Product of Word Lengths (318) | letter masks | `1 << c` | `["a","aa"]` gives `2`, true `0` | P62 |
| Even Vowels (1371) | prefix mask | refresh index | sample gives `3`, true `13` | P53 |
| Wonderful Substrings (1915) | prefix mask + 1 flip | same mask only | `"aba"` gives `0`, true `4` | P5 |
| Submask enumeration | `(sub-1)&mask` | `sub-1` | `1011` visits 11 values, true 7 | P25 |
| Reverse Bits (190) | 32-step loop | `for n > 0` | `n=1` gives `1`, true `2147483648` | P5 |
| Counting Bits (338) | `ans[i>>1]` | `ans[i-1]` | `n=5` gives `[0 1 1 2 2 3]` | P5 |

## Practice

1. Rewrite Beat 7's two-variable update for "every number appears five times except one". How many state variables does it need, and why?
2. LC 201 with `left = 0`: does the tutorial loop return `0` for every `right`? Check by hand for `right = 7`.
3. Which Beat 9 failure would still show on `nums = [5]`? Which would not?
4. For Beat 12, how many masks does a lookup visit if the alphabet is 26 letters? What does that do to the table size?

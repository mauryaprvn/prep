# Decision Audit: Bit Manipulation And Bitmasks

Companion to: `bitmask.md` (sections 3 to 19), `pitfall-patterns.md` (P46, P52, P53)

Every counterexample below was run in Go against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice, except where the LeetCode sample is shown for comparison. Rows marked "safe" had no failing input. Go `int` is 64 bits.

---

## 0. Choice Map

| Question | Operation | Chosen over | Problem |
|---|---|---|---|
| Visit only the 1-bits | `n &= n-1` | shift and test | LC 191, 231 |
| Keep the common high bits | clear low bits of `right` | AND every number | LC 201 |
| Cancel equal values | XOR | sum, count | LC 136, 268, 260 |
| Cancel values seen `k` times | column count mod `k` | XOR | LC 137 |
| Decide the answer bit by bit | top bit first, with the bits already won | low bit first | LC 421 |
| Treat an integer as a set | `1<<j` per member, `\|` to add | `+` to add | LC 78, 318 |
| Remember a parity state per prefix | XOR mask, map from mask to first index or count | one parity bit | LC 1371, 1915 |

Every fork below is a place where the other column plausibly fits.

---

## 1. Counting Bits And Powers (LC 191, 231, 342)

**Problem ([LC 191 Number of 1 Bits](https://leetcode.com/problems/number-of-1-bits/)):** count the 1-bits of `n`.

```text
Input:  n = 11         (1011)
Output: 3
```

**Problem ([LC 231 Power of Two](https://leetcode.com/problems/power-of-two/)):** is `n` a power of two?

```text
Input:  n = 16
Output: true
```

**Problem ([LC 342 Power of Four](https://leetcode.com/problems/power-of-four/)):** is `n` a power of four?

```text
Input:  n = 16
Output: true
```

```go
func hammingWeight(n int) int {
	count := 0
	for n != 0 {
		n &= n - 1
		count++
	}
	return count
}

func isPowerOfTwo(n int) bool  { return n > 0 && n&(n-1) == 0 }
func isPowerOfFour(n int) bool { return n > 0 && n&(n-1) == 0 && n&0x55555555 != 0 }
```

Argument: `n-1` turns the lowest 1 into 0 and the 0s below it into 1s, so `n & (n-1)` removes exactly one 1-bit. A power of two has one 1-bit. A power of four also has it at an even position, and `0x55555555` has 1s at all even positions.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Count loop on a signed value | shift loop with `for n > 0` | `int32(-1)` | 32 | 0 |
| 2 | Power of two, sign | no `n > 0` | `0` | false | true |
| 3 | Power of two, other form | `n & -n == n` with no `n > 0` | `0` | false | true |
| 4 | Power of four, mask | `0xAAAAAAAA` | `1` | true | false |
| 5 | Power of four, one test only | only `n & 0x55555555 != 0` | `3` | false | true |
| 6 | Power of four, one test only | only the power-of-two test | `2` | false | true |
| 7 | Mask width | 32-bit mask on a 64-bit `int` | `1 << 32` | true | false |
| 8 | Power of four, other form | `n % 3 == 1` with the power-of-two test | none up to `2^62` | safe | safe |

**Fork 1.** `n >>= 1` on a negative signed number keeps the sign bit, so `n` never reaches 0. `for n > 0` avoids the hang by exiting at once, and returns 0 for `-1`. The loop `for n != 0` would hang. With `n &= n-1` the same condition `n != 0` is safe, because each pass clears one 1-bit and a negative number has finitely many. Pair the condition with the step: `!= 0` goes with clearing, `> 0` with shifting, and `uint` makes shifting safe.

**Forks 2 and 3.** `0 & -1 == 0`, so `0` passes `n&(n-1) == 0`. `0 & -0 == 0`, so `n & -n == n` passes too. `math.MinInt64` also passes the first form. Only `n > 0` rejects them.

**Forks 4 to 6.** Bit positions count from 0, so `4^0 = 1` sits at bit 0 and `4^1 = 4` at bit 2. `0xAAAAAAAA` marks odd positions and rejects `1`. A number such as `3` has a 1 at an even position without being a power of two. `2` is a power of two at an odd position. Both tests are needed.

**Fork 7.** `0x55555555` covers bits 0 to 30. `4^16 = 2^32` has its bit at position 32, outside the mask. LeetCode bounds `n` to `int32`, so the mask is enough there. The `n % 3 == 1` form works at any width, since `4^k mod 3 = 1` and `2 * 4^k mod 3 = 2`.

---

## 2. Bitwise AND Of A Range (LC 201)

**Problem ([LC 201 Bitwise AND of Numbers Range](https://leetcode.com/problems/bitwise-and-of-numbers-range/)):** return `left & (left+1) & ... & right`.

```text
Input:  left = 5, right = 7
Output: 4
```

```go
func rangeBitwiseAnd(left, right int) int {
	for right > left {
		right &= right - 1
	}
	return right
}
```

Argument: a bit that differs anywhere in the range is 0 in some number, so it is 0 in the answer. While `right > left`, `right - 1` is also in the range, so the lowest 1 of `right` is such a bit. Clear it, and stop when `right <= left`. What remains is the common high prefix.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Use the endpoints only | `left & right` | `[1,3]` | 0 | 1 |
| 2 | Loop bound | `right >= left` | `[1,1]` | 1 | 0 |
| 3 | Which end shrinks | clear bits of `left` | `[0,1]` | 0 | never ends |
| 4 | Stop test | `right != left` | `[5,6]` | 4 | never ends |
| 5 | Shift both ends | no shift back | `[2,3]` | 2 | 1 |
| 6 | Alternative | shift both ends until equal, then `left << shifts` | none up to `20` | safe | safe |

**Fork 1.** A bit can be equal at both ends and still change in between. Sample: `5 = 101`, `6 = 110`, `7 = 111`. Bit 0 is 1 in `5` and `7`, so `5 & 7 = 101`, but `6` has bit 0 equal to 0. The answer is `100 = 4`; the endpoints give `5`. On `[1,3]` the endpoints give `1` and the answer is `0`.

**Fork 2.** With `>=`, the loop also runs when `right == left` and clears a bit of the one number that is the answer. `[1,1]` gives `0`.

**Fork 3.** The stop test compares `right` with `left`. Clearing bits of `left` only lowers `left`, so `left < right` stays true. At `left = 0`, `0 & -1 = 0` and the loop repeats forever. The end that moves must be the end the test measures against.

**Fork 4.** `right` falls by jumps, not by 1. `[5,6]`: `6 -> 4`, skipping `5`. Equality is never hit, `right` reaches 0, and `0 & -1 = 0` repeats forever. Use `>`.

**Fork 5.** Shifting both ends right until they are equal finds the common prefix, but its bits sit `shifts` places too low. `[2,3]`: one shift gives `1`, and the answer is `1 << 1 = 2`.

---

## 3. Reverse Bits And Sum Of Two Integers (LC 190, 371)

**Problem ([LC 190 Reverse Bits](https://leetcode.com/problems/reverse-bits/)):** reverse the 32 bits of `n`.

```text
Input:  n = 43261596     (00000010100101000001111010011100)
Output: 964176192        (00111001011110000010100101000000)
```

```go
func reverseBits(n uint32) uint32 {
	var result uint32
	for i := 0; i < 32; i++ {
		result = result<<1 | n&1
		n >>= 1
	}
	return result
}
```

Argument: each pass moves `result` one place left, then appends the lowest bit of `n`. The first bit read ends up highest. The loop must run 32 times so leading 0s of `n` become trailing 0s of `result`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Loop condition | `for n != 0` | `1` | `2147483648` | `1` |
| 2 | Order inside the loop | shift `n` before reading its low bit | `1` | `2147483648` | `0` |
| 3 | Order inside the loop | `result \|= n&1; result <<= 1` | `1` | `2147483648` | `0` |
| 4 | Count | 31 passes | `1` | `2147483648` | `1073741824` |
| 5 | Signed type | `int32` in place of `uint32` | none up to `4095` and the high cases | safe | safe |

**Fork 1.** The loop stops after the highest 1, so the leading 0s of `n` never become trailing 0s of `result`. The result comes out shifted right by the number of leading 0s. On the sample (6 leading 0s) it returns `15065253` instead of `964176192`. With `n = 1` it returns `1` instead of `1 << 31`.

**Fork 2.** The first pass should read bit 0. After shifting first it reads bit 1, so every bit lands one place off and bit 0 is lost. `n = 1` gives `0`.

**Fork 3.** The append happens before the shift, so after pass 32 the shift moves the first bit out of the top. This is an off-by-one in the shift count.

**Fork 5.** `>>` on a signed `int32` copies the sign bit, but the loop reads only the lowest bit of each shifted value and does exactly 32 passes, so the copied bits are never read. Counting loops with `for n > 0` are different, see section 1 fork 1.

**Problem ([LC 371 Sum of Two Integers](https://leetcode.com/problems/sum-of-two-integers/)):** add `a` and `b` without `+` or `-`.

```text
Input:  a = 2, b = 3
Output: 5
```

```go
func getSum(a, b int) int {
	for b != 0 {
		carry := (a & b) << 1
		a ^= b
		b = carry
	}
	return a
}
```

Argument: in each column, `a ^ b` is the sum bit without the carry, and `(a & b) << 1` is the carry moved one column left. Adding the carry to the partial sum is the same problem, so repeat until the carry is 0.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Carry | no loop, return `a ^ b` | `1, 1` | 2 | 0 |
| 2 | Carry column | `a & b` without `<< 1` | `1, 1` | 2 | 1 |
| 3 | Order | `a ^= b` before computing the carry | `1, 1` | 2 | 0 |
| 4 | Loop condition | `for a != 0` | `0, 1` | 1 | 0 |
| 5 | Negative inputs | same loop on Go `int` | none from `-10` to `10` | safe | safe |

**Fork 1.** `1 + 1` is `01 + 01`. The XOR is `00` and the carry `10` is dropped.

**Fork 2.** The carry from column `c` belongs in column `c+1`. Without the shift it is added to the same column again. `1, 1`: carry `1`, `a = 0`, then `a = 1`, carry `0`, answer `1`.

**Fork 3.** The carry is computed from `a & b`, so it must use the old `a`. `a ^= b` first makes `a & b` see the sum bits. `1, 1`: `a` becomes `0`, the carry is `0`, and the loop returns `0`.

**Fork 4.** The loop ends when the carry is empty, which is `b == 0`. `a` can be 0 while `b` still holds the whole answer: `0, 1` returns `0`.

**Fork 5.** In two's complement the same column rules hold for negative numbers. The carry shifts out past bit 63 and becomes 0, so the loop ends. Languages with unbounded integers need a mask here.

---

## 4. XOR Cancellation (LC 136, 268, 260, 137)

**Problem ([LC 136 Single Number](https://leetcode.com/problems/single-number/)):** every element appears twice except one.

```text
Input:  nums = [4,1,2,1,2]
Output: 4
```

```go
func singleNumber(nums []int) int {
	x := 0
	for _, v := range nums {
		x ^= v
	}
	return x
}
```

Argument: each result bit is the count of 1s in its column, mod 2. A pair adds 2 to a column, so only the single number is left.

**Fork 1.** The count is mod 2, so it cancels pairs only. With triples, `[2,2,3,2]` gives `2 ^ 2 ^ 3 ^ 2 = 1`, and the answer is `3`. A triple adds 3 to a column, which is odd. Use the column count mod 3 (LC 137, below).

**Problem ([LC 268 Missing Number](https://leetcode.com/problems/missing-number/)):** `nums` holds `n` distinct numbers from `0..n`. Find the missing one.

```text
Input:  nums = [3,0,1]
Output: 2
```

```go
func missingNumber(nums []int) int {
	x := len(nums)
	for i, v := range nums {
		x ^= i ^ v
	}
	return x
}
```

**Fork 2.** The indexes run `0..n-1`, but the range is `0..n`. Starting with `x = 0` leaves `n` out of the cancellation. `[0]`: the answer is `1`, and the code returns `0 ^ 0 ^ 0 = 0`. `[3,0,1]` returns `1`, not `2`. Seed with `n`.

**Problem ([LC 260 Single Number III](https://leetcode.com/problems/single-number-iii/)):** every element appears twice except two. Return both.

```text
Input:  nums = [1,2,1,3,2,5]
Output: [3,5]
```

```go
func singleNumber(nums []int) []int {
	x := 0
	for _, v := range nums {
		x ^= v
	}
	low := x & -x
	a := 0
	for _, v := range nums {
		if v&low != 0 {
			a ^= v
		}
	}
	return []int{a, x ^ a}
}
```

Argument: `x = a ^ b` is nonzero, so it has a 1-bit, and `a` and `b` differ there. A group split on that bit puts `a` and `b` in different groups. Equal numbers have equal bits, so each pair stays together and cancels.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 3 | Split mask | `x & (x-1)` | `[1,3]` | `[1,3]` | `[0,2]` |
| 4 | Group test | `v & low == 1` | sample | `[3,5]` | `[0,6]` |
| 5 | Split mask | the whole `x` | `[1,2]` | `[1,2]` | `[0,3]` |
| 6 | Which differing bit | the highest 1 of `x` | none up to values `0..7` | safe | safe |
| 7 | Group test | `v & low == low` | none up to values `0..7` | safe | safe |

**Fork 3.** `x & -x` keeps the lowest 1. `x & (x-1)` removes it. When `x` has one 1-bit, as in `[1,3]` with `x = 2`, the mask is 0 and no number passes. When `x` has several, the mask keeps all the higher bits and `v & mask != 0` means "has any of them", which need not separate the pair: `[2,5]` has `x = 7`, `mask = 6`, both numbers pass, and the code returns `[0,7]`.

**Fork 4.** `v & low` is `low` or 0, not 1 or 0. `== 1` holds only when `low` is bit 0. On the sample `x = 3 ^ 5 = 6`, `low = 2`, and `v & 2 == 1` never holds.

**Fork 5.** `v & x != 0` is true when `v` shares any bit with `x`. On `[1,2]`, `x = 3` and both numbers pass, so the groups do not separate.

**Forks 6 and 7.** Any single differing bit separates the pair. The lowest is the cheapest to compute. `v & low == low` is the same test as `!= 0` for a one-bit mask.

**Problem ([LC 137 Single Number II](https://leetcode.com/problems/single-number-ii/)):** every element appears three times except one.

```text
Input:  nums = [0,1,0,1,0,1,99]
Output: 99
```

```go
func singleNumber(nums []int) int {
	var result int32
	for k := 0; k < 32; k++ {
		count := 0
		for _, v := range nums {
			count += (v >> k) & 1
		}
		if count%3 != 0 {
			result |= 1 << k
		}
	}
	return int(result)
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 8 | Result type | `int` with 32 columns | `[-3,5,5,5]` | `-3` | `4294967293` |
| 9 | Modulus | `count % 2` | sample | `99` | `98` |
| 10 | Shorthand update order | `twos` updated before `ones` | sample | `99` | `0` |
| 11 | Result type | `int` with 64 columns | none | safe | safe |

**Fork 8.** A negative `int32` has bit 31 set. In a 64-bit `int` with 32 columns, bit 31 is a large positive place value, and the sign is lost. `int32` reads bit 31 as the sign. Running 64 columns in `int` is also correct (fork 11).

**Fork 9.** `count % 2` is the XOR rule. On the sample, column 0 holds three 1s from the copies of `1` and one from `99`. The count is 4, which is even, so bit 0 of the answer is dropped and the result is `98`.

**Fork 10.** The two-variable form is `ones = (ones ^ v) &^ twos` then `twos = (twos ^ v) &^ ones`. Take one element `x`. Correct order: `ones = x`, then `twos = (0 ^ x) &^ x = 0`. Swapped: `twos = x` first, then `ones = (0 ^ x) &^ x = 0`. The first element lands in `twos` instead of `ones`, and the run ends with `ones = 0`. `ones` must see the old `twos`, and `twos` must see the new `ones`.

---

## 5. Maximum XOR Of Two Numbers (LC 421)

**Problem ([LC 421 Maximum XOR of Two Numbers in an Array](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/)):** return the largest `nums[i] ^ nums[j]`.

```text
Input:  nums = [3,10,5,25,2,8]
Output: 28
```

```go
func findMaximumXOR(nums []int) int {
	best, prefixMask := 0, 0
	for k := 30; k >= 0; k-- {
		prefixMask |= 1 << k
		seen := map[int]bool{}
		for _, v := range nums {
			seen[v&prefixMask] = true
		}
		want := best | 1<<k
		for p := range seen {
			if seen[p^want] {
				best = want
				break
			}
		}
	}
	return best
}
```

Argument: `1 << k` is worth more than all lower bits together, so a higher bit is never traded for lower ones. Decide bits from the top. At bit `k`, ask whether two numbers have top-`k` prefixes that XOR to `best | 1<<k`. If yes, keep that bit.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Bit order | low bit to high bit | `[0,3,5]` | 6 | 3 |
| 2 | Prefix mask | `1 << k` only | `[0,3]` | 3 | 2 |
| 3 | Target | `want = 1 << k` | `[0,3]` | 3 | 2 |
| 4 | Shortcut | `max ^ min` | `[0,1,2]` | 3 | 2 |
| 5 | Shortcut | OR of every pairwise XOR | `[0,3,5]` | 6 | 7 |

On the sample the answers are 15, 16, 1, 27 and 31, and the correct answer is 28.

**Fork 1.** A bit decided first must not be undone by a later one, and only the top bit has that property: it outweighs all lower bits together. Going low to high commits cheap bits that the best pair may not have. `[0,3,5]`:

```text
bit 0  want 001  pair (0,3) gives it   best 001
bit 1  want 011  pair (0,3) gives it   best 011
bit 2  want 111  no pair               best 011   -> 3
```

The best pair is `(3,5)` with `110`, and its bit 0 is 0. Bit 0 was already fixed to 1, so every later target contains a wrong bit. Top-first fixes the high bit first, and lower bits are chosen only among pairs that keep it.

**Fork 2.** The prefix set must keep every bit decided so far, not only bit `k`. For `[0,3]`, at `k = 0` a mask of `1` gives prefixes `{0,1}` and the target `3 = best | 1` has no match. Accumulate: `prefixMask |= 1 << k`.

**Fork 3.** `want` must include the bits already won. With `want = 1 << k`, bit 0 on `[0,3]` asks for a pair that XORs to exactly `1`. The prefixes `0` and `3` XOR to `3`, and the bit-1 win is forgotten.

**Fork 4.** `max ^ min` need not contain the best pair. `[0,1,2]`: `max ^ min = 2 ^ 0 = 2`, and `1 ^ 2 = 3`.

**Fork 5.** The OR of all XORs sets a bit when any pair differs there, but a single pair has to supply all the bits. `[0,3,5]`: pairs give `3`, `5`, `6`, so the OR is `7`, but no pair XORs to `7`.

---

## 6. Masks As Sets (LC 78, Submasks, LC 318)

**Problem ([LC 78 Subsets](https://leetcode.com/problems/subsets/)):** return all subsets of `nums`.

```text
Input:  nums = [1,2,3]
Output: [[],[1],[2],[1,2],[3],[1,3],[2,3],[1,2,3]]
```

```go
func subsets(nums []int) [][]int {
	n := len(nums)
	var result [][]int
	for mask := 0; mask < 1<<n; mask++ {
		var subset []int
		for j := 0; j < n; j++ {
			if mask&(1<<j) != 0 {
				subset = append(subset, nums[j])
			}
		}
		result = append(result, subset)
	}
	return result
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Upper bound | `mask < 1<<n-1` | `[1]` | 2 subsets | 1 |
| 2 | Upper bound | `mask <= 1<<n` | `[1]` | 2 subsets | 3 |
| 3 | Membership test | `mask&(1<<j) == 1` | `[1,2]` | 4 distinct | 2 distinct |

**Fork 1.** In Go, `1<<n-1` is `(1<<n) - 1`, the largest mask, written for `<=`. With `<` it drops the full set. `[1]` has masks `0` and `1`, and the code visits only `0`.

**Fork 2.** `1<<n` is a mask with no bit among `0..n-1`, so it repeats the empty subset. `[1]` gives `[], [1], []`.

**Fork 3.** `mask & (1<<j)` is `1<<j` or 0. It equals 1 only for `j = 0`. `[1,2]` gives `[[],[1],[],[1]]`.

**Submask enumeration.** For one given `mask`, visit every subset of its bits.

```go
for sub := mask; ; sub = (sub - 1) & mask {
	// use sub
	if sub == 0 {
		break
	}
}
```

| # | Fork | Wrong choice | Check on `mask = 1011` | Right | Wrong |
|---|---|---|---|---|---|
| 4 | Empty submask | `for sub := mask; sub > 0; ...` | visits | 8 | 7 |
| 5 | Step | `sub - 1` without `& mask` | visits | 8 | 11 (adds `0111 0110 0101 0100`) |
| 6 | Loop test | `sub >= 0` | termination | ends | never ends |

**Fork 4.** `sub > 0` never visits 0, which is the empty submask. `bitmask.md` section 19 stops there on purpose for transitions that need a non-empty part. If the empty part is a legal choice, use the form above. Decide this from the problem before writing the condition.

**Fork 5.** `sub - 1` borrows from bits outside `mask`. `& mask` removes them. Without it the walk counts down through every integer.

**Fork 6.** `(0 - 1) & mask` is `mask`, so `sub` becomes `mask` again and the loop cycles through the same 8 values.

**Problem ([LC 318 Maximum Product of Word Lengths](https://leetcode.com/problems/maximum-product-of-word-lengths/)):** return the largest `len(a) * len(b)` over word pairs with no common letter.

```text
Input:  words = ["abcw","baz","foo","bar","xtfn","abcdef"]
Output: 16
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 7 | Pair test | `masks[i] != masks[j]` | `["ab","bc"]` | 0 | 4 |
| 8 | Building a mask | `masks[i] += 1 << (c - 'a')` | `["a","aa"]` | 0 | 2 |

**Fork 7.** The masks differ without being disjoint. `ab` and `bc` share `b`. The test is `masks[i] & masks[j] == 0`. On the sample the wrong test returns 24.

**Fork 8.** Adding a repeated letter carries into the next bit. `"aa"` becomes `1 + 1 = 2`, which is the bit for `b`, so `"a"` and `"aa"` look disjoint. Setting a bit twice must stay set: `|=`.

---

## 7. Parity Masks (LC 1371, 1915)

**Problem ([LC 1371 Find the Longest Substring Containing Vowels in Even Counts](https://leetcode.com/problems/find-the-longest-substring-containing-vowels-in-even-counts/)):** return the longest substring where each vowel appears an even number of times.

```text
Input:  s = "eleetminicoworoep"
Output: 13
```

```go
func findTheLongestSubstring(s string) int {
	bit := map[byte]int{'a': 0, 'e': 1, 'i': 2, 'o': 3, 'u': 4}
	first := make([]int, 32)
	for i := range first {
		first[i] = -2 // not seen
	}
	first[0] = -1
	mask, best := 0, 0
	for i := 0; i < len(s); i++ {
		if b, ok := bit[s[i]]; ok {
			mask ^= 1 << b
		}
		if first[mask] == -2 {
			first[mask] = i
		} else {
			best = max(best, i-first[mask])
		}
	}
	return best
}
```

Argument: equal masks at positions `i < j` mean each vowel changed count by an even amount in `s[i+1..j]`. The earliest `i` gives the longest substring.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Seed | no `first[0] = -1` | `"b"` | 1 | 0 |
| 2 | Seed value | `first[0] = 0` | `"b"` | 1 | 0 |
| 3 | Entry update | overwrite `first[mask]` on every hit | `"bb"` | 2 | 1 |
| 4 | State | one parity bit for all vowels | `"ae"` | 0 | 2 |

**Fork 1.** The empty prefix has mask 0 and sits at index `-1`. Without it, a substring that starts at index 0 has no earlier mask to match. `"b"` has no vowels, so the whole string is valid.

**Fork 2.** The length is `i - first[mask]`. A substring from index 0 to `i` has length `i + 1`, so the empty prefix must be at `-1`. With `0`, `"b"` scores `0 - 0 = 0`. This is P46: check the seed against the recurrence's own arithmetic.

**Fork 3.** Overwriting moves the stored index to the latest sighting, so the next match measures a shorter span. The objective is the longest span, so keep the first index. `"bb"`: masks are `0, 0, 0`. Keeping index `-1` gives `1 - (-1) = 2`. Overwriting gives `1 - 0 = 1`. This is P53.

**Fork 4.** One bit says only that the total vowel count is even. `"ae"` has total 2, but `a` and `e` are each odd. The mask needs one bit per vowel.

**Problem ([LC 1915 Number of Wonderful Substrings](https://leetcode.com/problems/number-of-wonderful-substrings/)):** letters are `a` to `j`. Count substrings where at most one letter has an odd count.

```text
Input:  word = "aba"
Output: 4
```

```go
func wonderfulSubstrings(word string) int64 {
	var count [1 << 10]int64
	count[0] = 1
	mask := 0
	var total int64
	for i := 0; i < len(word); i++ {
		mask ^= 1 << (word[i] - 'a')
		total += count[mask]
		for k := 0; k < 10; k++ {
			total += count[mask^(1<<k)]
		}
		count[mask]++
	}
	return total
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 5 | Seed | no `count[0] = 1` | `"a"` | 1 | 0 |
| 6 | Lookup | the same mask only (LC 1371 lookup) | `"a"` | 1 | 0 |
| 7 | Order | `count[mask]++` before the lookup | `"a"` | 1 | 2 |

**Fork 5.** The empty prefix is a real earlier mask. Without it `"a"` finds no partner.

**Fork 6.** The same mask means all counts even. The problem allows one odd letter, so the partner may differ in one bit. `"a"` has mask `1`, and its partner is the empty prefix `0`, which differs in one bit.

**Fork 7.** The increment lets the current prefix count itself. For `"a"`, mask `1` is counted once as itself and once for the empty prefix, giving 2. This is P52: probe the map with only what earlier positions wrote, then write.

---

## 8. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| A loop condition and the step go together. `!= 0` is safe with `n &= n-1` and unsafe with `n >>= 1` on signed values. | LC 191 f1, LC 201 f3, f4 |
| A zero and the most negative value pass `n&(n-1) == 0`. Add `n > 0` for a power test. | LC 231 f2, f3 |
| `x & mask` is the mask or 0, never 1. Compare with `!= 0`, or shift first. | LC 260 f4, LC 78 f3 |
| A seed for the empty prefix must satisfy the recurrence's own arithmetic. Plug in the smallest real case. | LC 1371 f1, f2, LC 1915 f5 |
| Probe a map before writing to it, and write the first index once when the objective is a longest span. | LC 1371 f3, LC 1915 f7 |
| A greedy over bits goes high to low and carries the bits already won into the next test. | LC 421 f1 to f3 |
| `+` builds a count, `\|` builds a set. A repeated element must not carry. | LC 318 f8 |
| The state must have one bit per tracked item. A single combined bit forgets which item is odd. | LC 1371 f4 |
| Operations that update two variables from each other need an explicit order. The second update uses the first one's new value. | LC 371 f3, LC 137 f10 |
| Signed-ness matters when a result can have bit 31 set or when `>>` is used as a loop step. | LC 137 f8, LC 191 f1 |

> [!TIP]
> Before submitting a bit problem, run these inputs: `0`, `1`, `-1`, a power of two, a number one less than a power of two, and a single-element array. These hit most boundary forks above.

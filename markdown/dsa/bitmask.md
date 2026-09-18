# Bit Manipulation And Bitmasks In Go

Audience: Senior and staff interviews
Language: Go 1.22

Sections 1 to 9 work on one integer. Sections 10 to 14 XOR many integers. Sections 15 to 19 use an integer as a set.

---

## 1. Binary representation

Each position in a binary number holds 0 or 1. Position `k`, counted from the right starting at 0, is worth `2^k`. A number's value is the sum of the positions that hold 1.

![13 in binary](assets/bitmask/place-values.svg)

`1 << k` is the number with only bit `k` set: `1<<0 = 1`, `1<<2 = 4`, `1<<3 = 8`.

```go
fmt.Printf("%b\n", 13)   // 1101
fmt.Printf("%08b\n", 13) // 00001101
```

> [!NOTE]
> Go's `int` is 64 bits. Sections 8 and 13 use `uint32` or `int32` because those problems are defined on 32 bits.

---

## 2. Bitwise operators

Each operator works on one column at a time.

![Bitwise operators on 12 and 10](assets/bitmask/column-operators.svg)

| Operator | Go | Result bit is 1 when |
| --- | --- | --- |
| AND | `a & b` | both bits are 1 |
| OR | `a \| b` | either bit is 1 |
| XOR | `a ^ b` | the bits differ |
| AND NOT | `a & ^b` | `a`'s bit is 1 and `b`'s is 0 |
| NOT | `^a` | `a`'s bit is 0 |
| left shift | `a << k` | bits move `k` places left, 0s fill the right |
| right shift | `a >> k` | bits move `k` places right, the lowest `k` drop off |

`x << 1` doubles `x`. `x >> 1` halves it, rounding down.

> [!IMPORTANT]
> Go has no `~`. NOT is unary `^x`, so `a & ~b` is written `a & ^b` in Go, or with the shorthand `a &^ b`.

---

## 3. Reading and changing one bit

To work on bit `k`, use `1 << k` as the second operand. AND with 0 gives 0, and AND with 1 keeps the bit. OR with 1 gives 1. XOR with 1 flips. Where the mask is 0, AND NOT, OR and XOR keep the bit. So a mask with only bit `k` set leaves every other bit alone.

![Bit operations on x = 10, k = 2](assets/bitmask/single-bit-mask.svg)

```go
func isSet(x, k int) bool { return x&(1<<k) != 0 }
func set(x, k int) int    { return x | (1 << k) }
func clear(x, k int) int  { return x &^ (1 << k) }
func toggle(x, k int) int { return x ^ (1 << k) }
```

`x & (1<<k)` returns `2^k` or `0`, not `1` or `0`. Compare it with `0`. To get 0 or 1, use `(x >> k) & 1`.

**Problem ([LC 191 Number of 1 Bits](https://leetcode.com/problems/number-of-1-bits/)):** count the 1-bits of `n`.

```text
Input:  n = 11         (1011)
Output: 3
```

Check the last bit with `n & 1`, then drop it with `n >>= 1`. Repeat until `n` is 0.

```go
func hammingWeight(n int) int {
	count := 0
	for n > 0 {
		count += n & 1
		n >>= 1
	}
	return count
}
```

Trace `n = 11`:

```text
n      n&1   count
1011   1     1
0101   1     2
0010   0     2
0001   1     3
0000   stop
```

The loop runs once per bit up to the highest 1.

> [!WARNING]
> For negative `n`, `for n > 0` returns 0, and `for n != 0` never ends because `-1 >> 1` is `-1`. Convert to `uint` first.

---

## 4. Removing the lowest set bit

**What we tweak:** section 3 counts 1-bits by shifting off one bit per pass, so `11 = 1011` takes 4 passes, including one for its 0. If each pass removes the lowest 1 instead, the loop runs once per 1-bit: 3 passes for `1011`.

```diff
- for n > 0 {
-     count += n & 1
-     n >>= 1
+ for n != 0 {
+     n &= n - 1
+     count++
  }
```

Subtracting 1 turns the lowest 1 into 0 and the 0s below it into 1s. Higher bits don't change: `1100 - 1 = 1011`. ANDing with `n` keeps the higher bits and zeroes the rest.

![n & (n-1) for n = 12](assets/bitmask/clear-lowest-bit.svg)

**Problem (LC 191):** count the 1-bits.

```go
func hammingWeight(n int) int {
	count := 0
	for n != 0 {
		n &= n - 1
		count++
	}
	return count
}
```

`n = 11`: `1011 → 1010 → 1000 → 0000`, three steps.

**Problem ([LC 231 Power of Two](https://leetcode.com/problems/power-of-two/)):** is `n` a power of two?

```text
Input:  n = 16
Output: true

Input:  n = 6
Output: false
```

A power of two has one 1-bit. Removing it leaves 0.

```go
func isPowerOfTwo(n int) bool {
	return n > 0 && n&(n-1) == 0
}
```

> [!WARNING]
> Without `n > 0`, 0 passes, since `0 & -1 == 0`.

**Problem ([LC 342 Power of Four](https://leetcode.com/problems/power-of-four/)):** the 1-bit must also be at an even position. `0x55555555` has 1s at all even positions.

```text
Input:  n = 16
Output: true

Input:  n = 8          (power of two, bit at odd position 3)
Output: false
```

```go
func isPowerOfFour(n int) bool {
	return n > 0 && n&(n-1) == 0 && n&0x55555555 != 0
}
```

---

## 5. Bitwise AND of a range

**Problem ([LC 201 Bitwise AND of Numbers Range](https://leetcode.com/problems/bitwise-and-of-numbers-range/)):** return `left & (left+1) & ... & right`.

```text
Input:  left = 5, right = 7
Output: 4          (101 & 110 & 111 = 100)
```

**What we tweak:** section 4's loop removes the lowest 1 of `n` until nothing is left. Here the same step runs on `right`, but stops once `right` is no longer above `left`. The bits left in `right` are the answer.

```diff
- for n != 0 {
-     n &= n - 1
+ for right > left {
+     right &= right - 1
  }
```

```text
12  1100
13  1101
14  1110
15  1111
AND 1100
```

A bit that changes anywhere in the range is 0 in some number, so it ANDs to 0. Only the high bits shared by `left` and `right` remain.

While `right > left`, `right - 1` is in the range, so bits missing from `right & (right-1)` are 0 in the answer. Remove them until `right <= left`.

```go
func rangeBitwiseAnd(left, right int) int {
	for right > left {
		right &= right - 1
	}
	return right
}
```

`left = 5, right = 7`: `111 → 110 → 100`. `4 <= 5`, so the answer is 4.

> [!CAUTION]
> ANDing every number is `O(right - left)`, up to 2 billion steps. This loop runs at most 31 times.

---

## 6. Isolating the lowest set bit

**What we tweak:** section 4's `n & (n-1)` removes the lowest 1. Replacing `n - 1` with `-n` does the reverse: it keeps the lowest 1 and clears every other bit. Section 12 uses this to pick one bit where two numbers differ.

```diff
- n & (n - 1)   // 12 = 1100 -> 1000
+ n & -n        // 12 = 1100 -> 0100
```

Negative numbers are stored as `-n = ^n + 1` (two's complement). For `n = 12`: `^n = 11110011`, plus 1 gives `11110100`. From the lowest 1 down, `-n` matches `n`. Above it, every bit is flipped. The AND leaves only the lowest 1.

![n & -n for n = 12](assets/bitmask/isolate-lowest-bit.svg)

```go
low := n & -n // 12 -> 4, 10 -> 2, 8 -> 8
```

> [!NOTE]
> Fenwick trees step with `i += i & -i` and `i -= i & -i`.

---

## 7. Counting bits from 0 to n

**Problem ([LC 338 Counting Bits](https://leetcode.com/problems/counting-bits/)):** return the 1-bit count of every `i` in `0..n`, in `O(n)`.

```text
Input:  n = 5
Output: [0,1,1,2,1,2]
```

`i >> 1` is `i` without its last bit. It is smaller than `i`, so its count is already known. Add the dropped bit, `i & 1`.

```text
i   binary  i>>1   ans[i]
1   1       0      0 + 1 = 1
2   10      1      1 + 0 = 1
3   11      1      1 + 1 = 2
4   100     10     1 + 0 = 1
5   101     10     1 + 1 = 2
```

```go
func countBits(n int) []int {
	ans := make([]int, n+1)
	for i := 1; i <= n; i++ {
		ans[i] = ans[i>>1] + (i & 1)
	}
	return ans
}
```

`ans[i] = ans[i&(i-1)] + 1` also works, using section 4.

---

## 8. Reversing bits

**Problem ([LC 190 Reverse Bits](https://leetcode.com/problems/reverse-bits/)):** reverse the 32 bits of `n`.

```text
Input:  n = 43261596     (00000010100101000001111010011100)
Output: 964176192    (00111001011110000010100101000000)
```

**What we tweak:** section 3's loop reads `n` one bit at a time from the right and only counts the bits. Here each bit read is appended to the right end of `result`. The loop runs exactly 32 times, so leading 0s are moved too.

```diff
- for n > 0 {
-     count += n & 1
+ for i := 0; i < 32; i++ {
+     result = result<<1 | n&1
      n >>= 1
  }
```

Each write shifts the earlier bits left, so the first bit read ends up highest. On 4 bits, `n = 1011`:

```text
n      n&1   result
1011   1     0001
0101   1     0011
0010   0     0110
0001   1     1101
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

> [!WARNING]
> Don't stop when `n == 0`. Leading 0s of `n` must become trailing 0s of `result`: `n = 1` returns `1 << 31`.

---

## 9. Adding without `+`

**Problem ([LC 371 Sum of Two Integers](https://leetcode.com/problems/sum-of-two-integers/)):** add `a` and `b` without `+` or `-`.

```text
Input:  a = 2, b = 3
Output: 5
```

In one column, `1 + 1 = 0` carry 1. The sum digit is XOR, the carry is AND, and the carry goes one column left. Adding the carry is the same problem again, so loop.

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

`5 + 3`:

```text
a     b     a^b   (a&b)<<1
0101  0011  0110  0010
0110  0010  0100  0100
0100  0100  0000  1000
0000  1000  1000  0000   -> 8
```

> [!NOTE]
> Negative inputs work in Go: the carry moves past bit 63 and becomes 0. Python integers have no fixed width, so there this loop needs a mask.

---

## 10. Hamming distance

**Problem ([LC 461 Hamming Distance](https://leetcode.com/problems/hamming-distance/)):** count positions where `x` and `y` differ.

```text
Input:  x = 1, y = 4    (0001 vs 0100)
Output: 2
```

**What we tweak:** section 4's `hammingWeight(n)` counts the 1-bits of one number. `x ^ y` has a 1 exactly where `x` and `y` differ, so passing it in counts the differences.

```go
func hammingDistance(x, y int) int {
	return hammingWeight(x ^ y) // 001 ^ 100 = 101 -> 2
}
```

---

## 11. Single Number and Missing Number

**Problem ([LC 136 Single Number](https://leetcode.com/problems/single-number/)):** every element appears twice except one. Find it in `O(n)` time, `O(1)` space.

```text
Input:  nums = [4,1,2,1,2]
Output: 4
```

Each result bit is its column's count of 1s mod 2. A pair adds 2 to a column, which doesn't change the count mod 2. So the result equals the single number.

![XOR of 4, 1, 2, 1, 2](assets/bitmask/xor-columns.svg)

In short: `a ^ a = 0`, `a ^ 0 = a`, and order doesn't matter.

```go
func singleNumber(nums []int) int {
	x := 0
	for _, v := range nums {
		x ^= v
	}
	return x
}
```

**Problem ([LC 268 Missing Number](https://leetcode.com/problems/missing-number/)):** `nums` has `n` distinct numbers from `0..n`. Find the missing one.

```text
Input:  nums = [3,0,1]
Output: 2
```

Also XOR in every index `0..n`. Each present number cancels with its equal index. The missing number is left.

```go
func missingNumber(nums []int) int {
	x := len(nums) // index n
	for i, v := range nums {
		x ^= i ^ v
	}
	return x
}
```

`[3, 0, 1]`: `3 ^ (0^3) ^ (1^0) ^ (2^1) = 2`.

---

## 12. Single Number III

**Problem ([LC 260 Single Number III](https://leetcode.com/problems/single-number-iii/)):** every element appears twice except two. Return both.

```text
Input:  nums = [1,2,1,3,2,5]
Output: [3,5]
```

**What we tweak:** section 11's loop XORs everything and leaves the one unpaired number. With two unpaired numbers `a` and `b`, the same loop leaves `a ^ b`, which is neither. A second pass fixes this: it XORs only the numbers that have one chosen bit set, and that leaves `a` alone.

```diff
  for _, v := range nums {
      x ^= v
  }
+ low := x & -x
+ a := 0
+ for _, v := range nums {
+     if v&low != 0 {
+         a ^= v
+     }
+ }
```

The chosen bit is the lowest 1 of `a ^ b` (section 6). `a` and `b` differ there, so they fall in different groups. Both copies of a pair have the same bits, so they fall in the same group and cancel.

![Single Number III on 1, 2, 1, 3, 2, 5](assets/bitmask/split-by-bit.svg)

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

---

## 13. Single Number II

**Problem ([LC 137 Single Number II](https://leetcode.com/problems/single-number-ii/)):** every element appears three times except one.

```text
Input:  nums = [0,1,0,1,0,1,99]
Output: 99
```

**What we tweak:** section 11 works because XOR keeps each column's count of 1s mod 2, and a pair adds 2. A triple adds 3, which is odd, so XOR no longer cancels it. Count each column explicitly and keep the count mod 3.

```diff
- x ^= v                   // all columns at once, mod 2
+ count += (v >> k) & 1    // column k only, then:
+ if count%3 != 0 { result |= 1 << k }
```

The single number adds 1 to its columns, so a column's count mod 3 is that bit of the answer.

![Column counts for 2, 2, 3, 2](assets/bitmask/column-count-mod3.svg)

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

`O(32n)` time, `O(1)` space.

> [!WARNING]
> Use `int32` for `result`. A negative answer has bit 31 set, which is the sign bit in `int32` but a large positive value in 64-bit `int`.

> [!TIP]
> For "`k` times except one", use `count % k`. For 3, a shorter version keeps each count mod 3 in two variables: `ones = (ones ^ v) &^ twos`, then `twos = (twos ^ v) &^ ones`. The answer is `ones`.

---

## 14. Maximum XOR of two numbers

**Problem ([LC 421 Maximum XOR of Two Numbers in an Array](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/)):** return the largest `nums[i] ^ nums[j]`.

```text
Input:  nums = [3,10,5,25,2,8]
Output: 28         (5 ^ 25)
```

A bit is worth more than all lower bits together (`10000 > 01111`). So set each bit of the answer, from the top, if some pair allows it.

At bit `k`, put every number's top bits (down to `k`) in a set. We want `best | 1<<k`. Two prefixes give it if `p ^ q = want`, that is, `q = p ^ want`. Check the set for `p ^ want`, as in Two Sum.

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

`[3, 10, 5, 25, 2, 8]`, bits 4 to 0:

```text
bit 4  want 10000  yes  best 10000
bit 3  want 11000  yes  best 11000
bit 2  want 11100  yes  best 11100   (5 ^ 25)
bit 1  want 11110  no   best 11100
bit 0  want 11101  no   best 11100   -> 28
```

> [!NOTE]
> A binary trie also solves this in `O(31n)`.

---

## 15. Generating all subsets

**Problem ([LC 78 Subsets](https://leetcode.com/problems/subsets/)):** return all subsets of `nums`.

```text
Input:  nums = [1,2,3]
Output: [[],[1],[2],[1,2],[3],[1,3],[2,3],[1,2,3]]
```

`n` items have `2^n` subsets, one for each integer `0..2^n-1`. Bit `j` set means `nums[j]` is in the subset.

![Subsets of 1, 2, 3](assets/bitmask/subsets-as-masks.svg)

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

`O(n · 2^n)` time.

> [!IMPORTANT]
> `2^20` is about a million. `n <= 20` in the constraints usually means masks.

---

## 16. Maximum Product of Word Lengths

**Problem ([LC 318 Maximum Product of Word Lengths](https://leetcode.com/problems/maximum-product-of-word-lengths/)):** return the largest `len(a) * len(b)` over pairs of words with no common letter.

```text
Input:  words = ["abcw","baz","foo","bar","xtfn","abcdef"]
Output: 16         ("abcw" × "xtfn")
```

Turn each word into a mask with bit `c - 'a'` set for each letter `c`. Two words share no letter when their masks AND to 0. `"abcw"` sets bits 0, 1, 2, 22. `"xtfn"` sets bits 5, 13, 19, 23. The AND is 0, so the pair counts.

```go
func maxProduct(words []string) int {
	masks := make([]int, len(words))
	for i, w := range words {
		for _, c := range w {
			masks[i] |= 1 << (c - 'a')
		}
	}
	best := 0
	for i := range words {
		for j := i + 1; j < len(words); j++ {
			if masks[i]&masks[j] == 0 {
				best = max(best, len(words[i])*len(words[j]))
			}
		}
	}
	return best
}
```

---

## 17. Longest substring with even vowel counts

**Problem ([LC 1371 Find the Longest Substring Containing Vowels in Even Counts](https://leetcode.com/problems/find-the-longest-substring-containing-vowels-in-even-counts/)):** return the longest substring where each vowel appears an even number of times.

```text
Input:  s = "eleetminicoworoep"
Output: 13         ("leetminicowor")
```

Scan the string and keep a mask. Each vowel toggles its bit, `mask ^= 1 << b`, so bit `b` is 1 when vowel `b` has appeared an odd number of times so far.

If the mask is the same at positions `i < j`, each vowel count changed by an even amount between them, so `s[i+1..j]` is valid. For the longest one ending at `j`, use the first `i` with that mask. Five vowels give 32 masks. The mask before the string is `0`, at index `-1`.

![Vowel parity masks for "aebea"](assets/bitmask/parity-prefix.svg)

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

> [!NOTE]
> Same idea as [LC 560 Subarray Sum Equals K](https://leetcode.com/problems/subarray-sum-equals-k/), with XOR in place of subtraction.

> [!WARNING]
> Without `first[0] = -1`, substrings starting at index 0 are missed.

---

## 18. Number of wonderful substrings

**Problem ([LC 1915 Number of Wonderful Substrings](https://leetcode.com/problems/number-of-wonderful-substrings/)):** letters are `a` to `j`. Count substrings where at most one letter has an odd count.

```text
Input:  word = "aba"
Output: 4          ("a", "b", "a", "aba")
```

**What we tweak:** section 17 wants every count even, so it looks up only the same mask. Here one letter may be odd, so we also look up the 10 masks that differ in one bit: a difference only at bit `k` means only letter `k` is odd. And since we count substrings instead of finding the longest, the array stores how often each mask appeared, not where it first appeared.

```diff
- if first[mask] == -2 {
-     first[mask] = i
- } else {
-     best = max(best, i-first[mask])
- }
+ total += count[mask]
+ for k := 0; k < 10; k++ {
+     total += count[mask^(1<<k)]
+ }
+ count[mask]++
```

```go
func wonderfulSubstrings(word string) int64 {
	var count [1 << 10]int64
	count[0] = 1 // empty prefix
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

`"aba"` gives 4: `"a"`, `"b"`, `"a"`, `"aba"`.

---

## 19. Submask enumeration

**What we tweak:** section 15 visits every subset of all `n` items by counting up. Bitmask DP often needs only the subsets of one given set `mask`. Changing the step makes the loop jump straight to the next smaller subset of `mask`.

```diff
- for mask := 0; mask < 1<<n; mask++ {
+ for sub := mask; sub > 0; sub = (sub - 1) & mask {
```

`sub - 1` clears the lowest 1 of `sub` and sets the bits below it. `& mask` removes bits not in `mask`. The result is the next smaller submask.

```text
mask = 1011:  1011 -> 1010 -> 1001 -> 1000 -> 0011 -> 0010 -> 0001
```

```go
for sub := mask; sub > 0; sub = (sub - 1) & mask {
	// use sub
}
// sub = 0 is not visited
```

Over all masks of `n` bits this takes `3^n` steps: each item is outside `mask`, in `mask` only, or in both `mask` and `sub`.

When a mask's answer is built from smaller masks, it is bitmask DP. See [Bitmask DP](dynamic-programming/10-bitmask.md).

---

## 20. Go pitfalls

> [!WARNING]
> Precedence differs from C and Java. In Go, `&`, `&^`, `<<`, `>>` bind like `*`, and `|`, `^` bind like `+`. So `x&1 == 0` is `(x&1) == 0` and `1<<k - 1` is `(1<<k) - 1`. In C, both parse differently. Use parentheses.

> [!WARNING]
> `>>` on a negative signed number keeps it negative: `-1 >> 1 == -1`. Use `uint` when you only want the bits.

> [!CAUTION]
> `1 << 31` overflows `int32`. Over 64 items, one integer is not enough; use `[]uint64`.

> [!NOTE]
> `x << 64` is `0` in Go. A negative shift count panics.

> [!TIP]
> `math/bits`: `bits.OnesCount(uint(x))`, `bits.TrailingZeros(uint(x))`, `bits.Len(uint(x))`, `bits.Reverse32(x)`.

---

## 21. Cheat sheet

```go
1 << k                     // only bit k
x&(1<<k) != 0              // bit k set?
(x >> k) & 1               // bit k as 0 or 1
x | (1 << k)               // set bit k
x &^ (1 << k)              // clear bit k
x ^ (1 << k)               // toggle bit k
x & (x - 1)                // remove lowest 1
x & -x                     // keep only lowest 1
x > 0 && x&(x-1) == 0      // power of two
(1 << n) - 1               // n ones
a ^ a == 0, a ^ 0 == a
ans[i] = ans[i>>1] + (i&1) // bit counts 0..n
a ^ b, (a & b) << 1        // sum without carry, carry
for mask := 0; mask < 1<<n; mask++ {}                // all subsets
for sub := mask; sub > 0; sub = (sub - 1) & mask {} // submasks
mask ^= 1 << b             // parity; equal masks = even counts between
```

| Signal | Technique |
| --- | --- |
| all twice except one | XOR (11) |
| all `k` times except one | column count mod `k` (13) |
| all twice except two | XOR, split by `x & -x` (12) |
| count 1-bits, power of two | `x & (x-1)` (4) |
| max XOR of a pair | top-down bits, prefix set (14) |
| `n <= 20`, any subset | loop over masks (15) |
| no common letters | letter masks, AND is 0 (16) |
| even/odd counts of a few characters in a substring | parity mask + map (17, 18) |

---

## 22. Problem index

| # | Problem | Section | Idea |
| --- | --- | --- | --- |
| 191 | Number of 1 Bits | 3, 4 | `n & 1` and shift, or `n &= n-1` |
| 231 | Power of Two | 4 | `n > 0 && n&(n-1) == 0` |
| 342 | Power of Four | 4 | also `n & 0x55555555 != 0` |
| 201 | Bitwise AND of Numbers Range | 5 | clear low 1s of `right` until `right <= left` |
| 338 | Counting Bits | 7 | `ans[i>>1] + (i&1)` |
| 190 | Reverse Bits | 8 | `result<<1 \| n&1`, 32 times |
| 371 | Sum of Two Integers | 9 | XOR sum, AND carry |
| 461 | Hamming Distance | 10 | popcount of `x ^ y` |
| 136 | Single Number | 11 | XOR all |
| 268 | Missing Number | 11 | XOR values and indexes |
| 260 | Single Number III | 12 | split by `x & -x` |
| 137 | Single Number II | 13 | column count mod 3 |
| 421 | Maximum XOR of Two Numbers | 14 | top-down bits, prefix set |
| 78 | Subsets | 15 | masks `0..2^n-1` |
| 318 | Maximum Product of Word Lengths | 16 | letter masks |
| 1371 | Longest Substring With Even Vowels | 17 | parity mask, first index |
| 1915 | Number of Wonderful Substrings | 18 | same mask or one bit off, counts |

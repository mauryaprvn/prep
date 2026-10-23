# Decision Audit: Hashing

Companion to: `hashing.md` (sections 2 to 9, 11), `pitfall-patterns.md` (P2, P6, P17, P52, P53), `decision-archaeology/decision-archaeology-hashing.md`

Every counterexample below was run against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice (shortest array, then smallest values). Rows marked "safe" had no failing input, so they are alternatives that also work.

---

## 0. Choice Map

| Family | What the map stores | Decision that is easy to get wrong | Problem |
|---|---|---|---|
| Seen before | value to index | probe before or after the write, how a missing key is detected | LC 1 |
| Frequency | character to count | which checks the counting needs | LC 242 |
| Canonical key | key to group | the key must be exactly as fine as the equivalence | LC 49 |
| Set of candidates | value present or absent | where a run starts, what is walked | LC 128 |
| Prefix, count | prefix to number of times seen | seed, order of probe and write, partner direction | LC 560, LC 974 |
| Prefix, locate | prefix to first index | seed, first or latest index | LC 525 |
| Map plus array | value to slot | order of the swap-delete steps | LC 380 |

Every fork below is a place where the other column plausibly fits.

---

## 1. Two Sum (LC 1)

**Problem ([LC 1 Two Sum](https://leetcode.com/problems/two-sum/)):** return the indices of the two numbers that add up to `target`. Exactly one solution exists.

```text
Input:  nums = [2,7,11,15], target = 9
Output: [0,1]
```

```go
func twoSum(nums []int, target int) []int {
	index := map[int]int{}
	for i, x := range nums {
		if j, ok := index[target-x]; ok {
			return []int{j, i}
		}
		index[x] = i
	}
	return nil
}
```

Argument: when `x` is read, the map holds exactly the elements before it. If the partner exists at an earlier index, the probe finds it. If the partner comes later, that later iteration finds `x`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Order | write, then probe | `[0,0]`, `target = 0` | `[0,1]` | `[0,0]` |
| 2 | Order | write, then probe, skip `j == i` | `[0,0]`, `target = 0` | `[0,1]` | none |
| 3 | Order | fill the whole map first, probe with `j != i` | none up to `n = 4` | safe | safe |
| 4 | Missing key | `j := index[t-x]; j != 0` | `[0,0]`, `target = 0` | `[0,1]` | none |
| 5 | Missing key | store `i+1` so that `0` means absent | none up to `n = 4` | safe | safe |
| 6 | Duplicates | keep the first index only | none up to `n = 4` | safe | safe |
| 7 | Result | sort a copy, return positions in the sorted copy | `[0,1,0]`, `target = 0` | `[0,2]` | `[0,1]` |
| 8 | Pruning | skip `x > target` | `[-1,0]`, `target = -1` | `[0,1]` | none |

**Fork 1.** The probe asks for `target - x`. When `target - x == x`, the fresh write is the match, and the element pairs with itself. `[3,2,4]`, target `6`, returns `[0,0]`.

**Fork 2.** The guard `j != i` looks like it repairs fork 1, but the write has overwritten the older copy: in `[0,0]` the second `0` replaces index 0 with index 1, so the probe at `i = 1` finds only itself. The guard turns a wrong pair into no pair.

**Fork 3.** After the first loop, `index[v]` is the last index of `v`. A pair of equal values means the value occurs at least twice, so its last index differs from its first, and the first copy finds the last. Any other pair has two different values, and `j != i` holds. The pair can come back as `[i, j]` with `i > j`, which the problem accepts.

**Fork 4.** A missing key returns `0`, and `0` is also the first valid index. `[2,7,11,15]`, target `9`: at `i = 1`, `index[2]` is `0`, the test `j != 0` fails, and the answer is lost. Test presence with the second return value, or store `i+1`.

**Fork 6.** Overwriting or keeping the first index both work, because the probe only needs some earlier index with that value. This differs from LC 525, where the choice decides the answer (section 6, fork 1).

**Fork 7.** Sorting moves values, so positions in the sorted copy are not positions in `nums`. In `[0,1,0]` the sorted copy is `[0,0,1]` and the pointers find positions `0` and `1`, which hold `0` and `0` in the sorted copy but `0` and `1` in the input. The fix is to sort `(value, index)` pairs, which costs `O(n log n)` instead of `O(n)`.

**Fork 8.** Skipping `x > target` assumes non-negative values. `[-1,0]`, target `-1`: `0 > -1` is skipped, so the partner `0` is never stored.

---

## 2. Valid Anagram (LC 242)

**Problem ([LC 242 Valid Anagram](https://leetcode.com/problems/valid-anagram/)):** is `t` a rearrangement of `s`?

```text
Input:  s = "anagram", t = "nagaram"
Output: true
```

```go
func isAnagram(s, t string) bool {
	if len(s) != len(t) {
		return false
	}
	count := map[rune]int{}
	for _, c := range s {
		count[c]++
	}
	for _, c := range t {
		count[c]--
		if count[c] < 0 {
			return false
		}
	}
	return true
}
```

Argument: equal lengths mean the counts of `s` and `t` have the same total. If no count goes below zero while `t` is subtracted, then no count can stay above zero either, since a surplus somewhere would force a deficit elsewhere.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Length | no length check | `s = "a"`, `t = ""` | false | true |
| 2 | Negative check | subtract, never test `< 0` | `s = "a"`, `t = "b"` | false | true |
| 3 | Negative check | no negative test, scan all counts for non-zero at the end | none up to length 3 | safe | safe |
| 4 | Comparison | same set of characters | `s = "a"`, `t = "aa"` | false | true |
| 5 | Comparison | same sum of character codes | `s = "ac"`, `t = "bb"` | false | true |
| 6 | Alphabet | count bytes, not runes | `"Ã©"`, `"é\u0083"` | false | true |

**Fork 1.** Without the length check, a longer `s` leaves positive counts that nothing reads. The negative test only catches a `t` that has too much.

**Fork 2.** With equal lengths but no negative test, `"a"` against `"b"` ends with `a: 1, b: -1` and returns true. The final state is wrong, and nothing looked at it.

**Fork 3.** An end scan for any non-zero count replaces the in-loop test. It costs a second pass over the map and gives the same answers.

**Fork 4.** A set forgets multiplicity.

**Fork 5.** A sum forgets which letters made it (see LC 49 fork 1). `"ac"` is `97 + 99 = 196` and `"bb"` is `98 + 98 = 196`.

**Fork 6.** The Unicode follow-up asks for a map keyed by `rune`. A `[256]int` indexed by byte treats `"Ã©"` (bytes `c3 83 c2 a9`) and `"é\u0083"` (bytes `c3 a9 c2 83`) as anagrams, because the bytes are the same multiset. As runes they share no character. Go's `for _, c := range s` already iterates runes, so `map[rune]int` is right.

> [!NOTE]
> A `[26]int` array is faster for lowercase letters, but any other byte gives a wrong or out-of-range index (LC 49 fork 6).

---

## 3. Group Anagrams (LC 49)

**Problem ([LC 49 Group Anagrams](https://leetcode.com/problems/group-anagrams/)):** group the strings that are anagrams of each other.

```text
Input:  strs = ["eat","tea","tan","ate","nat","bat"]
Output: [["bat"],["nat","tan"],["ate","eat","tea"]]
```

```go
func groupAnagrams(strs []string) [][]string {
	groups := map[[26]int][]string{}
	for _, s := range strs {
		var key [26]int
		for i := 0; i < len(s); i++ {
			key[s[i]-'a']++
		}
		groups[key] = append(groups[key], s)
	}
	out := make([][]string, 0, len(groups))
	for _, g := range groups {
		out = append(out, g)
	}
	return out
}
```

Argument: two strings get equal keys exactly when every letter has the same count, which is the definition of an anagram. A key can fail in two directions. A key that is too coarse merges strings that are not anagrams. A key that is too fine splits anagrams.

The checker looked for the shortest string whose key equals an earlier string's key while the two are not anagrams (too coarse), and for anagram pairs with different keys (too fine).

| # | Key | Smallest failing input | Shared or split key | Failure |
|---|---|---|---|---|
| 1 | sum of character codes | `"ac"` and `"bb"` | both `196` | too coarse |
| 2 | sum of character codes, letters `a` and `b` only | none up to length 13 | | safe |
| 3 | length and number of distinct letters | `"a"` and `"b"` | both `1/1` | too coarse |
| 4 | XOR of character codes | `""` and `"aa"` | both `0` | too coarse |
| 5 | product of letter values (`a = 1`) | `""` and `"a"` | both `1` | too coarse |
| 6 | counts joined without a separator | `"aaaaaaaaaaa"` and `"abbbbbbbbbb"` | both `11` then 25 zeros | too coarse |
| 7 | the string itself | `"ab"` and `"ba"` | keys differ | too fine |
| 8 | sorted string | none | | safe |
| 9 | counts joined with a separator | none | | safe |

**Fork 1 and 2.** A sum keeps the total and forgets the split. Over `{a,b}` the sum is `97n + (number of b)`, which identifies the count of each letter, so tests with two letters pass. A third letter lets `a + c` equal `b + b`. Test with at least three letters.

**Fork 4.** XOR cancels equal pairs, so `"aa"` looks empty.

**Fork 5.** A product ignores any letter whose value is 1.

**Fork 6.** `a: 11, b: 0` and `a: 1, b: 10` both print as `11` then zeros. The first digit run is ambiguous without a delimiter. The failing pair has 11 letters, so short tests miss it. A fixed-width array such as `[26]int` avoids the problem because the array is the key, not its printout.

**Fork 7.** Using the input string as the key puts every string in its own group.

**Fork 8 and 9.** Sorting costs `O(L log L)` per string and counting costs `O(L)`. Both are exact.

| # | Fork | Wrong choice | Failing input | Right | Wrong |
|---|---|---|---|---|---|
| 10 | Alphabet | `key[s[i]-'a']` on an uppercase letter | `"A"` | key built | panic |

**Fork 10.** `s[i]` is a `byte`, and `'A' - 'a'` wraps to `224` in unsigned arithmetic, so the index is out of range (`index out of range [224] with length 26`). Constraints on LeetCode say lowercase. With any other input, key by a `map[rune]int` encoded to a string, or sort.

---

## 4. Longest Consecutive Sequence (LC 128)

**Problem ([LC 128 Longest Consecutive Sequence](https://leetcode.com/problems/longest-consecutive-sequence/)):** return the length of the longest run of consecutive integers, in `O(n)`.

```text
Input:  nums = [100,4,200,1,3,2]
Output: 4
```

```go
func longestConsecutive(nums []int) int {
	set := map[int]bool{}
	for _, x := range nums {
		set[x] = true
	}
	best := 0
	for x := range set {
		if set[x-1] {
			continue
		}
		n := 1
		for set[x+n] {
			n++
		}
		best = max(best, n)
	}
	return best
}
```

Argument: only the smallest number of a run enters the inner loop, and each run is walked once, so the total work is the number of distinct values plus the sum of the run lengths.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Start test | none, walk from every `x` | `0..999`: 499,500 steps instead of 999 | 1000 | 1000 |
| 2 | Iterate | loop over `nums`, not the set | 500 zeros then `1..500`: 250,000 steps instead of 500 | 501 | 501 |
| 3 | Start test | test `set[x+1]`, then walk up | `[0,1]` | 2 | 1 |
| 4 | Sort | sort, count a run, no duplicate skip | `[0,1,1,2]` | 3 | 2 |
| 5 | Sort | sort, skip equal neighbours | none up to `n = 5` | safe | safe |
| 6 | Shortcut | `max - min + 1` | `[0,2]` | 1 | 3 |
| 7 | Visit order | delete numbers while walking in both directions | none up to `n = 5` | safe | safe |
| 8 | Arithmetic | `x-1` on `math.MinInt64` | `[MinInt64, MaxInt64]` | 1 | 2 |

**Fork 1 and 2.** Forks 1 and 2 return the right answer at the wrong cost. Without the start test, `0..999` walks each of the 1000 suffixes, 499,500 steps in total. Iterating over `nums` with the start test still walks a run once per copy of its start value: 500 zeros times a run of 500.

**Fork 3.** The test and the walk must use opposite ends. Testing `x+1` selects the last element of a run, and a walk upward from there sees nothing. Starting from the last element works only if the walk goes downward.

**Fork 4.** After sorting, equal neighbours are neither "next" nor a break. Resetting the run on `b[i] == b[i-1]` splits `0 1 1 2` into `0 1` and `1 2`.

**Fork 6.** The range of the values says nothing about the gaps inside. `[0,2]` has range 3 and a longest run of 1.

**Fork 7.** Deleting each number as it is walked means a later visit to the same run finds nothing left, so no start test is needed. The cost is a write per number instead of a read.

**Fork 8.** In a language with fixed-width integers, `x-1` wraps at the minimum, and the lowest number then looks like it has a predecessor. Go's `int` is 64-bit, so `[MinInt64, MaxInt64]` returns `2`. LeetCode bounds the values at `±10^9`, so the fork does not apply there, but it applies to any problem that allows the full range.

---

## 5. Subarray Sum Equals K (LC 560)

**Problem ([LC 560 Subarray Sum Equals K](https://leetcode.com/problems/subarray-sum-equals-k/)):** count the contiguous subarrays that sum to `k`. Values can be negative.

```text
Input:  nums = [1,1,1], k = 2
Output: 2
```

```go
func subarraySum(nums []int, k int) int {
	count := map[int]int{0: 1}
	prefix, total := 0, 0
	for _, x := range nums {
		prefix += x
		total += count[prefix-k]
		count[prefix]++
	}
	return total
}
```

Argument: a subarray `(i, j]` sums to `k` when `P[j] - P[i] = k`. For each `j`, the number of valid `i < j` is the number of earlier prefixes equal to `P[j] - k`. The map holds exactly the earlier prefixes when the probe runs, and `{0: 1}` stands for `P[0]`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Technique | shrinking window, values `> 0`, `k >= 1` | none up to `n = 6` | safe | safe |
| 2 | Technique | shrinking window, values `>= 0`, `k >= 1` | `[0,1]`, `k = 1` | 2 | 1 |
| 3 | Technique | shrinking window, any sign, `k >= 1` | `[-1,1]`, `k = 1` | 1 | 0 |
| 4 | Seed | no `{0: 1}` | `[0]`, `k = 0` (also `[1]`, `k = 1`) | 1 | 0 |
| 5 | Order | write `count[prefix]++`, then probe | `[0]`, `k = 0` | 1 | 2 |
| 6 | Order | fill all prefixes first, then probe | `[0]`, `k = 0` | 1 | 2 |
| 7 | Value | a set of prefixes, count at most one | `[0,0]`, `k = 0` | 3 | 2 |
| 8 | Direction | probe `prefix + k` | `[1]`, `k = 1` | 1 | 0 |
| 9 | Scope | count only `prefix == k` | `[0,0]`, `k = 0` | 3 | 2 |
| 10 | Sign | negative values, any `k` | none up to `n = 4` | safe | safe |

**Fork 1 to 3.** The shrinking window is correct for positive values, because growing the window can only raise the sum and shrinking can only lower it (see `sliding-window-decision-audit.md`, LC 209). Zeros break "only raises": in `[0,1]` with `k = 1`, the subarrays `[0,1]` and `[1]` both end at index 1, and the window loop counts at most one subarray per `right`. A negative breaks it completely: in `[-1,1]`, the sum is `0` after the second element, which is not above `k = 1`, so `left` never moves, and the subarray `[1]` is never seen.

**Fork 4.** The empty prefix `P[0] = 0` is the left end of every subarray that starts at index 0. Without the seed, `[1]` with `k = 1` has no earlier prefix `0` to pair with `P[1] = 1`.

**Fork 5 and 6.** The probe asks about earlier prefixes only. A write before the probe lets the current prefix match itself when `prefix - k == prefix`, which is `k = 0`. For any other `k`, a prefix cannot equal itself plus `k`, so the bug stays hidden. Fork 6 spreads the same mistake over two loops: the map then holds later prefixes too, and each probe also counts subarrays that end before they start. It fails for `k != 0` as well: `[0,-1]` with `k = 1` returns `1`, and no subarray sums to `1`. Fork 5 alone passes every input with `k != 0`.

**Fork 7.** The same prefix can appear many times, and each earlier copy is a different start. `[0,0]`, `k = 0` has three subarrays: `[0]`, `[0]` and `[0,0]`.

**Fork 8.** The partner of the current prefix is `prefix - k`, because the earlier prefix is the smaller one in `P[j] - P[i] = k`. The other sign counts subarrays that sum to `-k`.

**Fork 10.** The argument uses only differences between prefixes, never the sign or the size of an element.

---

## 6. Contiguous Array (LC 525)

**Problem ([LC 525 Contiguous Array](https://leetcode.com/problems/contiguous-array/)):** in a binary array, find the length of the longest subarray with equally many 0s and 1s.

```text
Input:  nums = [0,1,0]
Output: 2
```

```go
func findMaxLength(nums []int) int {
	first := map[int]int{0: -1}
	prefix, best := 0, 0
	for i, x := range nums {
		if x == 1 {
			prefix++
		} else {
			prefix--
		}
		if j, ok := first[prefix]; ok {
			best = max(best, i-j)
		} else {
			first[prefix] = i
		}
	}
	return best
}
```

Argument: with 0 counted as `-1`, a balanced subarray `(j, i]` is two equal prefixes. The longest one for a given `i` starts at the earliest index with that prefix, so the map keeps the first index and never refreshes it.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Refresh | `first[prefix] = i` on every visit | `[0,1,0,1]` | 4 | 2 |
| 2 | Seed | `{0: 0}` | `[0,1]` | 2 | 1 |
| 3 | Seed | no seed | `[0,1]` | 2 | 0 |
| 4 | Encoding | count a 0 as `0` | `[0]` | 0 | 1 |
| 5 | Length | seed `-1`, length `i-j+1` | `[0,1]` | 2 | 3 |
| 6 | Scope | only prefixes that reach `0` from index 0 | `[0,0,1]` | 2 | 0 |
| 7 | Update | update `best` only when `i-j` is larger | none up to `n = 8` | safe | safe |

**Fork 1.** Refreshing is the reflex from LC 1 and LC 560, where a newer index is as good as an older one. Here the gap is the answer, so a newer index shortens it. `[0,1,0,1]` has prefixes `-1, 0, -1, 0`. The prefix `0` first appears at the seed index `-1`. At `i = 3` it should give length `3 - (-1) = 4`, but the refresh at `i = 1` replaced the seed index with `1`, and the answer is `3 - 1 = 2`.

**Fork 2 and 5.** The seed index and the length formula are a pair: a subarray from `j + 1` to `i` has length `i - j`, and the empty prefix sits one before index 0, which is `-1`. A seed of `0` makes every match against the seed one too short. Keeping the seed at `-1` and writing `i - j + 1` makes every match one too long.

**Fork 4.** Counting a 0 as `0` makes the prefix equal to the number of 1s, which only repeats when no 1 is added. `[0]` returns `1`.

**Fork 6.** Only checking whether the whole prefix balances ignores subarrays that start later. `[0,0,1]` has the balanced subarray `[0,1]` at the end.

---

## 7. Subarray Sums Divisible by K (LC 974)

**Problem ([LC 974 Subarray Sums Divisible by K](https://leetcode.com/problems/subarray-sums-divisible-by-k/)):** count the subarrays whose sum is divisible by `k`.

```text
Input:  nums = [4,5,0,-2,-3,1], k = 5
Output: 7
```

```go
func subarraysDivByK(nums []int, k int) int {
	count := map[int]int{0: 1}
	prefix, total := 0, 0
	for _, x := range nums {
		prefix = ((prefix+x)%k + k) % k
		total += count[prefix]
		count[prefix]++
	}
	return total
}
```

Argument: a subarray is divisible by `k` when its two prefixes leave the same remainder. The key is the remainder, and the partner is the same remainder.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Remainder | `%` without the fix | `[-1,2]`, `k = 2` | 1 | 0 |
| 2 | Seed | no `{0: 1}` | `[0]`, `k = 2` | 1 | 0 |
| 3 | Order | `count[prefix]++`, then probe | `[0]`, `k = 2` | 1 | 2 |
| 4 | Value | a set, count at most one | `[0,0]`, `k = 2` | 3 | 2 |
| 5 | Fix | keep the raw sum, apply `((p%k)+k)%k` to the key | none | safe | safe |
| 6 | Fix | `(p%k + x%k + k) % k` | none | safe | safe |
| 7 | Seed | no seed, add one when the remainder is `0` | none | safe | safe |

**Fork 1.** In Go, `%` keeps the sign of the left operand. For `[-1,2]` with `k = 2`, the first prefix is `-1`, with Go remainder `-1`, and the second prefix is `1`, with remainder `1`. Both prefixes are `1 mod 2` and the subarray `[2]` is divisible, but the keys `-1` and `1` differ. Adding `k` and taking `%` again maps every remainder into `0..k-1`. In Python the fix is not needed, because `%` there returns a non-negative result for a positive `k`.

**Fork 3.** In LC 560 the order only mattered at `k = 0`. Here the partner key is the current key for every input, so a write before the probe makes every element match itself. `[0]` with `k = 2` returns `2` instead of `1`.

**Fork 5 and 6.** The fix can run on the running sum, or on the sum of two reduced values. Both give a key in `0..k-1`.

**Fork 7.** The seed `{0: 1}` and the separate `if p == 0 { total++ }` count the same pairs: a prefix with remainder 0 pairs with the empty prefix.

---

## 8. Insert Delete GetRandom O(1) (LC 380)

**Problem ([LC 380 Insert Delete GetRandom O(1)](https://leetcode.com/problems/insert-delete-getrandom-o1/)):** a set with `Insert`, `Remove` and `GetRandom`, all in average `O(1)`.

```text
Insert(1)   → true
Remove(2)   → false
Insert(2)   → true
GetRandom() → 1 or 2
Remove(1)   → true
Insert(2)   → false
GetRandom() → 2
```

```go
func (r *RandomizedSet) Remove(val int) bool {
	i, ok := r.index[val]
	if !ok {
		return false
	}
	last := r.vals[len(r.vals)-1]
	r.vals[i] = last
	r.index[last] = i
	r.vals = r.vals[:len(r.vals)-1]
	delete(r.index, val)
	return true
}
```

Argument: the slot of `val` takes the last value, the map points that value to the slot, the slice shrinks, and `val` leaves the map. The map and the slice agree after every step. The checker ran every sequence of up to 6 `Insert` and `Remove` calls on the values `0, 1, 2` against a plain set.

| # | Fork | Wrong choice | Smallest failing sequence | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Order | `delete(index, val)` before `index[last] = i` | `Insert(0)`, `Remove(0)`, `Insert(0)` | true | false |
| 2 | Skipped step | no `index[last] = i` | `Insert(0)`, `Insert(1)`, `Remove(0)`, `Remove(1)` | true | panic |
| 3 | Skipped step | no `delete(index, val)` | `Insert(0)`, `Remove(0)`, `Insert(0)` | true | false |
| 4 | Skipped step | no `vals = vals[:len-1]` | `Insert(0)`, `Remove(0)` | `vals = []` | `vals = [0]` |
| 5 | Insert | no presence check | `Insert(0)`, `Insert(0)` | false | true |
| 6 | Random | take the first key of `range index` | any set of 3 keys | uniform | 75%, 12.5%, 12.5% |

**Fork 1 and 3.** When `val` is the last value, `last == val`. The update `index[last] = i` writes `val` back into the map, and a delete that ran earlier is undone. The map then still contains `val`, so `Insert(0)` returns false. Running the delete last also covers this case. Fork 3 leaves the same stale entry by never deleting.

**Fork 2.** After `Remove(0)` on `[0,1]`, the slice is `[1]` but the map says `1` is at slot 1. The next `Remove(1)` reads slot 1 and runs past the end.

**Fork 4.** Without the shrink, the removed value stays at the end of the slice, so `GetRandom` can return it.

**Fork 6.** `for k := range m { return k }` looks like a random pick, because Go randomizes map iteration. In 300,000 draws from a map with keys `10, 20, 30` on Go 1.24.7, key `10` came out about 225,000 times and `20` and `30` about 37,500 times each: 75%, 12.5% and 12.5%, which matches an iteration that starts at a random slot and takes the next occupied one. With 20 keys and 400,000 draws, the counts ran from about 12,300 to 62,600 against an expected 20,000 each. The slice gives a uniform pick with `vals[rand.Intn(len(vals))]`.

> [!NOTE]
> Removing from the middle of the slice and shifting the tail is correct but `O(n)`. The swap with the last element is what makes `Remove` `O(1)`.

---

## 9. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| Probe the map before the write when the partner can be the current element. A wrong order shows up only when it can: `target - x == x` in LC 1, `k == 0` in LC 560, every input in LC 974. | LC 1 f1 to f3, LC 560 f5 to f6, LC 974 f3 |
| Keep a count when the answer is a number of pairs. Keep the first index when the answer is a span. Keep either when any earlier match will do. | LC 560 f7, LC 525 f1, LC 1 f6 |
| A seed stands for the state before the first element. Its value and the formula that uses it are a pair. | LC 560 f4, LC 525 f2 and f5, LC 974 f2 |
| A key must be as fine as the equivalence. A necessary summary (sum, XOR, product, length) merges strings that are not equal. A raw string splits strings that are equal. | LC 49 f1 to f7, LC 242 f4 to f5 |
| A missing key and a stored zero are the same value in Go. Test with `, ok`, or store `i+1`. | LC 1 f4 |
| A window needs a sum that moves one way when the window grows. Zeros and negatives remove that property. A prefix map does not need it. | LC 560 f2 to f3, f10 |
| Walk a run from its start only, and iterate the set, not the input, so that each run is walked once. | LC 128 f1 to f3 |
| In Go, `%` keeps the sign of the dividend, a `byte` wraps on subtraction, `int` is 64 bits, and map iteration is not uniform. | LC 974 f1, LC 49 f10, LC 128 f8, LC 380 f6 |
| When a structure has two parts that point at each other, the update order matters when the two parts can name the same element. | LC 380 f1 to f4 |

> [!TIP]
> After writing any hashing loop, run four inputs: an empty or one-element input, `[0]` with `k = 0`, two equal elements, and an input with a negative value. These hit most forks above.

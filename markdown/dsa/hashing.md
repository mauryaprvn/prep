# Hash Maps And Hashing In Go

## 1. Sets and maps in Go

A hash map stores key-value pairs and finds a key in `O(1)` time on average, whatever its size. A set is a map where only the keys matter. Go has no set type, so a set is `map[T]bool` or `map[T]struct{}`.

| Question | Without a map | With a map |
| --- | --- | --- |
| have I seen `x` before? | scan everything seen: `O(n)` | `seen[x]`: `O(1)` |
| where did I see `x`? | scan: `O(n)` | `index[x]`: `O(1)` |
| how many times? | scan: `O(n)` | `count[x]`: `O(1)` |

```go
seen := map[int]bool{}   // set
seen[5] = true
if seen[5] { ... }       // a missing key reads as false

index := map[int]int{}
index[7] = 3
j, ok := index[9]        // ok is false: 9 is not a key, j is 0
delete(index, 7)
```

> [!IMPORTANT]
> A missing key returns the zero value (`0`, `false`, `""`) with no error. When the zero value could also be a real stored value, like index `0`, use the two-value form `v, ok := m[k]`.

**Problem ([LC 217 Contains Duplicate](https://leetcode.com/problems/contains-duplicate/)):** does any value appear twice?

```text
Input:  nums = [1,2,3,1]
Output: true
```

Comparing every pair is `O(n²)`. By hand you would read the numbers once and remember each one. The set is that memory: for each number, check it, then add it.

```go
func containsDuplicate(nums []int) bool {
	seen := map[int]bool{}
	for _, x := range nums {
		if seen[x] {
			return true
		}
		seen[x] = true
	}
	return false
}
```

This is `O(n)` time and `O(n)` space. Sorting first also works, in `O(n log n)` with no extra memory.

---

## 2. Two Sum

**Problem ([LC 1 Two Sum](https://leetcode.com/problems/two-sum/)):** return the indices of the two numbers that add up to `target`.

```text
Input:  nums = [2,7,11,15], target = 9
Output: [0,1]
```

**What we tweak:** section 1's set answered "have I seen `x`?". Here the question is "have I seen `target - x`?", and the answer must include where, so the set becomes a map from value to index.

```diff
- seen := map[int]bool{}
+ index := map[int]int{}
- for _, x := range nums {
-     if seen[x] {
-         return true
+ for i, x := range nums {
+     if j, ok := index[target-x]; ok {
+         return []int{j, i}
      }
-     seen[x] = true
+     index[x] = i
  }
```

![Two Sum on 2, 7, 11, 15, target 9](assets/hashing/two-sum-trace.svg)

Each number asks before it is stored. Storing first would let `x` find itself: with `target = 6`, a lone `3` would ask for `3` and get its own index back.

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

> [!WARNING]
> Look up before you store. Storing first lets `x` find itself: with `target = 6` and `x = 3`, it would return the same index twice. Looking up first still handles `[3, 3]` correctly, because the second 3 finds the first.

> [!NOTE]
> When the array is sorted, two pointers solve this in `O(1)` space ([two pointers, section 1](two-pointers.md)). The map version works on unsorted input.

---

## 3. Valid Anagram

**Problem ([LC 242 Valid Anagram](https://leetcode.com/problems/valid-anagram/)):** is `t` a rearrangement of `s`?

```text
Input:  s = "anagram", t = "nagaram"
Output: true
```

**What we tweak:** section 2's map stored an index per value. Here it stores a count per character. Count up over `s`, count down over `t`. If a count goes below zero, `t` has a character `s` doesn't have enough of.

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

Once the lengths are equal, no count can be left above zero without some other count going below zero, so the one check is enough.

> [!TIP]
> For lowercase letters only, `var count [26]int` indexed by `c - 'a'` replaces the map. It is faster, and section 5 needs it as a key.

---

## 4. Top K Frequent Elements

**Problem ([LC 347 Top K Frequent Elements](https://leetcode.com/problems/top-k-frequent-elements/)):** return the `k` most frequent values, faster than `O(n log n)`.

```text
Input:  nums = [1,1,1,2,2,3], k = 2
Output: [1,2]
```

**What we tweak:** section 3 counted and stopped. Here each value then goes into `buckets[c]`, the slot for its count `c`, and the answer is read by walking the slots from the top.

```diff
  count := map[int]int{}
  for _, x := range nums {
      count[x]++
  }
+ buckets := make([][]int, len(nums)+1)
+ for x, c := range count {
+     buckets[c] = append(buckets[c], x)
+ }
```

![Top 2 frequent in 1, 1, 1, 2, 2, 3](assets/hashing/top-k-buckets.svg)

A value cannot appear more often than the array is long, so `n + 1` slots cover every count; slot 0 is there only so that `buckets[c]` needs no `c - 1`. The loop appends a whole slot at a time, which is why it ends with `out[:k]`. LeetCode guarantees the answer is unique, so a tie never straddles the cut.

```go
func topKFrequent(nums []int, k int) []int {
	count := map[int]int{}
	for _, x := range nums {
		count[x]++
	}
	buckets := make([][]int, len(nums)+1)
	for x, c := range count {
		buckets[c] = append(buckets[c], x)
	}
	var out []int
	for c := len(nums); c > 0 && len(out) < k; c-- {
		out = append(out, buckets[c]...)
	}
	return out[:k]
}
```

Each value is placed once and the walk visits at most `n + 1` slots, so this is `O(n)`. A min-heap of size `k` over the counts is the other standard answer, at `O(n log k)` ([priority queue](priority-queue.md)).

---

## 5. Group Anagrams

**Problem ([LC 49 Group Anagrams](https://leetcode.com/problems/group-anagrams/)):** group the strings that are anagrams of each other.

```text
Input:  strs = ["eat","tea","tan","ate","nat","bat"]
Output: [["bat"],["nat","tan"],["ate","eat","tea"]]
```

**What we tweak:** section 3 compared two strings' letter counts. Here the letter counts become the map key. All anagrams produce the same counts, so they land under the same key, and the map's value is the group.

![Group Anagrams on eat, tea, tan, ate, nat, bat](assets/hashing/group-anagrams.svg)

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

Building each key is `O(L)` for a string of length `L`, so the total is `O(nL)`. Sorting each string to make the key (`"eat"` → `"aet"`) also works, at `O(nL log L)`.

> [!IMPORTANT]
> `map[[]int][]string` does not compile. An array is a value, so `groups[key]` stores a copy of `key` and compares the stored copies with `==`; a slice is a reference to shared memory, so Go gives it no `==`. Maps and functions can't be keys either.

---

## 6. Longest Consecutive Sequence

**Problem ([LC 128 Longest Consecutive Sequence](https://leetcode.com/problems/longest-consecutive-sequence/)):** return the length of the longest run of consecutive integers, in `O(n)`.

```text
Input:  nums = [100,4,200,1,3,2]
Output: 4          (the run 1 2 3 4)
```

Sorting takes `O(n log n)`. With a set, you can ask "is `x + 1` here?" in `O(1)`, so from any `x` you can count upward along its run. Counting from every `x` repeats work: from 1, 2, 3 and 4 you walk the same run four times. So count only from the start of a run, a number whose `x - 1` is missing.

![Longest Consecutive Sequence on 100, 4, 200, 1, 3, 2](assets/hashing/consecutive-runs.svg)

```go
func longestConsecutive(nums []int) int {
	set := map[int]bool{}
	for _, x := range nums {
		set[x] = true
	}
	best := 0
	for x := range set {
		if set[x-1] {
			continue // not the start of a run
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

The inner loop looks like it could make this `O(n²)`. It doesn't, because only run starts enter it and each run is walked once. Every number is visited at most twice, once by the outer loop and once in its run.

> [!WARNING]
> Loop over the set, not over `nums`. With many duplicates, like `[1, 1, 1, …]` with a long run, looping over `nums` walks the same run once per copy.

---

## 7. Subarray Sum Equals K

**Problem ([LC 560 Subarray Sum Equals K](https://leetcode.com/problems/subarray-sum-equals-k/)):** count the contiguous subarrays that sum to `k`. Values can be negative.

```text
Input:  nums = [1,1,1], k = 2
Output: 2

Input:  nums = [1,-1,1], k = 1
Output: 3          ([1], [1] and [1,-1,1])
```

Negative values rule out a sliding window, because growing the window can shrink the sum.

Keep a running total instead (the prefix sum, `prefix` in the code), and write it down at every gap between numbers, starting with `0` before the first number. On `[1, 1, 1]` the totals are `0, 1, 2, 3`. The sum of any stretch is the total at its end minus the total just before it starts: the last two numbers end at total `3` and start after total `1`, so they sum to `3 - 1 = 2`.

Now stand at a gap whose total is `p`. A stretch that ends here sums to `k` exactly when the total just before it started was `p - k`. So the stretches ending here that sum to `k` are the earlier gaps whose total was `p - k`, and only two pieces of state are needed: the running total, and how many times each total has been seen so far.

![Subarray Sum Equals K on 1, -1, 1](assets/hashing/prefix-pairs.svg)

The tally starts with total `0` seen once, for the gap before the first number; without it the stretch `[1]` at the start has no earlier gap to match. Each row then looks up `p - k` before recording `p`, as in Two Sum, so a stretch never ends where it starts. In the last row the total is `0` at two earlier gaps, so one lookup adds 2, which is why the tally counts how many times each total was seen instead of only marking it.

**What we tweak:** that look-back is section 2's Two Sum on the running totals: for each total `p`, look up the partner `p - k` among earlier totals. Two changes: the map counts how many times each total appeared, because every earlier match starts a different subarray, and it starts with `{0: 1}` for the total `0` before the first number.

```diff
- index := map[int]int{}
- for i, x := range nums {
-     if j, ok := index[target-x]; ok {
-         return []int{j, i}
-     }
-     index[x] = i
+ count := map[int]int{0: 1}
+ prefix, total := 0, 0
+ for _, x := range nums {
+     prefix += x
+     total += count[prefix-k]
+     count[prefix]++
  }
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

> [!WARNING]
> Without the `{0: 1}` seed, subarrays that start at index 0 are never counted. On `[1, 1, 1]` with `k = 2`, the subarray `[1, 1]` at the start needs the total `0` before the first number.

---

## 8. Contiguous Array

**Problem ([LC 525 Contiguous Array](https://leetcode.com/problems/contiguous-array/)):** in a binary array, find the longest subarray with equally many 0s and 1s.

```text
Input:  nums = [0,1,0]
Output: 2          ([0,1] or [1,0])
```

**What we tweak:** section 7 again, with three changes.
- Count a 0 as `-1`, so "equally many" becomes "sums to 0".
- A zero difference means two equal prefixes, so the partner of `p` is `p` itself.
- The answer is the longest subarray, not the number of them, so the map stores the first index where each prefix appeared, starting with `{0: -1}`.

```diff
- count := map[int]int{0: 1}
+ first := map[int]int{0: -1}
  ...
-     total += count[prefix-k]
-     count[prefix]++
+     if j, ok := first[prefix]; ok {
+         best = max(best, i-j)
+     } else {
+         first[prefix] = i
+     }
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

Keep the first index only, never overwrite it. The earliest match gives the longest subarray.

> [!NOTE]
> [Bitmask, section 17](bitmask.md) runs the same loop with a mask of vowel parities as the running value, and XOR in place of addition.

---

## 9. Subarray Sums Divisible by K

**Problem ([LC 974 Subarray Sums Divisible by K](https://leetcode.com/problems/subarray-sums-divisible-by-k/)):** count subarrays whose sum is divisible by `k`.

```text
Input:  nums = [4,5,0,-2,-3,1], k = 5
Output: 7
```

As in section 7, a subarray's sum is the running total at its end minus the running total before it starts. Here that difference only has to be a multiple of `k`, not exactly `k`.

Split each total into a multiple of `k` plus a remainder: `a = k·m + r` and `b = k·n + s`, with `r` and `s` in `0..k-1`. Then `b - a = k·(n - m) + (s - r)`. The first part is always a multiple of `k`, so the difference is a multiple of `k` exactly when `s - r` is. Both remainders lie in `0..k-1`, so `s - r` lies in `-(k-1)..k-1`, and the only multiple of `k` in that range is `0`. Two totals mark a divisible subarray exactly when they leave the same remainder.

![Subarray Sums Divisible by K on 4, 5, 0, -2, -3, 1](assets/hashing/divisible-remainders.svg)

In the figure, totals `9` and `4` both leave remainder `4`, and the subarray between them, `[-2, -3]`, sums to `-5`. Every pair of totals inside one remainder group is one such subarray, so the answer is the number of pairs per group.

**What we tweak:** section 7's tally counted each total and asked for `p - k`. Here it counts each remainder and asks for the same remainder, so the key becomes `prefix mod k` and the partner is the key itself.

```diff
- prefix += x
- total += count[prefix-k]
+ prefix = ((prefix+x)%k + k) % k
+ total += count[prefix]
  count[prefix]++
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

> [!WARNING]
> In Go, `-2 % 5` is `-2`, not `3`. Remainders `-2` and `3` would land under different keys even though they are the same class. `(x%k + k) % k` always gives a value in `0..k-1`.

---

## 10. Longest Substring Without Repeating Characters

**Problem ([LC 3 Longest Substring Without Repeating Characters](https://leetcode.com/problems/longest-substring-without-repeating-characters/)):** return the length of the longest substring with no repeated character.

```text
Input:  s = "abcabcbb"
Output: 3          ("abc")
```

Keep a window `[left, right]` with no repeats. When `s[right]` already appears inside the window, the window must restart just after that earlier copy. A map from character to its last index tells you where that copy is, so `left` jumps there in one step.

![Longest Substring Without Repeating Characters on abcabcbb](assets/hashing/longest-substring.svg)

```go
func lengthOfLongestSubstring(s string) int {
	last := map[byte]int{}
	best, left := 0, 0
	for right := 0; right < len(s); right++ {
		if j, ok := last[s[right]]; ok && j >= left {
			left = j + 1
		}
		last[s[right]] = right
		best = max(best, right-left+1)
	}
	return best
}
```

> [!WARNING]
> The `j >= left` check matters. The map keeps positions from before the window. On `"abba"`, the second `a` finds index 0, which is already left of the window, and jumping `left` back to 1 would be wrong.

More window problems that keep counts in a map are in [sliding window](sliding-window.md).

---

## 11. Insert Delete GetRandom O(1)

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

A map alone gives `O(1)` insert and remove, but no way to pick a random key without walking the map. A slice alone gives `O(1)` random pick (`vals[rand.Intn(n)]`), but removing from the middle shifts everything after it. Use both: the slice holds the values, and the map holds each value's index in the slice.

Removal is the tricky part. Deleting from the end of a slice is `O(1)`, so move the last value into the removed value's slot, update that value's index in the map, and shrink the slice by one.

![Removing 8 from 5, 8, 3, 9 in O(1)](assets/hashing/swap-delete.svg)

```go
type RandomizedSet struct {
	index map[int]int // value -> position in vals
	vals  []int
}

func Constructor() RandomizedSet {
	return RandomizedSet{index: map[int]int{}}
}

func (r *RandomizedSet) Insert(val int) bool {
	if _, ok := r.index[val]; ok {
		return false
	}
	r.index[val] = len(r.vals)
	r.vals = append(r.vals, val)
	return true
}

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

func (r *RandomizedSet) GetRandom() int {
	return r.vals[rand.Intn(len(r.vals))]
}
```

> [!WARNING]
> Update `r.index[last]` before `delete(r.index, val)`. When `val` is itself the last value, the update briefly writes its own index back, and the delete then removes it. In the other order, `val` would be put back into the map.

> [!TIP]
> This design is a map pointing into a second structure that keeps the order you need. [LRU Cache](linked-list.md) is the same design, with a doubly linked list in place of the slice.

---

## 12. How a hash map works

A hash map is an array of buckets. To store a key, a hash function turns it into a number, and `hash % buckets` picks the bucket. A lookup computes the same hash, goes straight to that bucket, and checks only the keys there.

![A hash table with 8 buckets and chaining](assets/hashing/buckets.svg)

Different keys can land in the same bucket. That is a collision, and there are two main ways to handle it:

- Chaining: each bucket holds a small list of entries, as drawn above.
- Open addressing: every entry lives in the array itself. On a collision, the lookup probes the next slots in a fixed order until it finds the key or an empty slot.

The cost of a lookup is the length of the chain or probe sequence it walks. That stays short while the load factor, `keys / buckets`, stays small. When the load factor passes a threshold, the map allocates about twice as many buckets and moves every key into its new bucket. One resize costs `O(n)`, but it doubles the room, so over many inserts each one costs `O(1)` on average (amortized).

| Case | Cost |
| --- | --- |
| average lookup, insert, delete | `O(1)` |
| worst case, every key in one bucket | `O(n)` |
| one resize | `O(n)`, amortized `O(1)` per insert |

> [!NOTE]
> Go's `map` has used Swiss tables since Go 1.24. That is open addressing with slots grouped in eights and a byte of hash bits per slot, so a lookup can rule out most of a group in one step. Earlier versions used buckets of 8 entries with overflow chains. Either way, each map gets a random hash seed, which makes it hard for an attacker to force collisions.

> [!IMPORTANT]
> Go randomises iteration order on purpose. `for k := range m` visits keys in a different order on different runs. When output order matters, collect the keys and sort them.

---

## 13. Design HashMap

**Problem ([LC 706 Design HashMap](https://leetcode.com/problems/design-hashmap/)):** implement `Put`, `Get` and `Remove` without a built-in hash table. Keys are non-negative integers.

```text
Put(1, 1)
Put(2, 2)
Get(1)    → 1
Get(3)    → -1
Put(2, 1)
Get(2)    → 1
Remove(2)
Get(2)    → -1
```

This is section 12 written out with chaining. Each bucket is a slice of entries, the hash is `key % len(buckets)`, and the table doubles once it averages more than two entries per bucket.

```go
type entry struct{ key, val int }

type MyHashMap struct {
	buckets [][]entry
	size    int
}

func Constructor() MyHashMap {
	return MyHashMap{buckets: make([][]entry, 8)}
}

func (m *MyHashMap) bucket(key int) int { return key % len(m.buckets) }

func (m *MyHashMap) Put(key, value int) {
	b := m.bucket(key)
	for i := range m.buckets[b] {
		if m.buckets[b][i].key == key {
			m.buckets[b][i].val = value
			return
		}
	}
	m.buckets[b] = append(m.buckets[b], entry{key, value})
	m.size++
	if m.size > 2*len(m.buckets) { // load factor above 2
		m.grow()
	}
}

func (m *MyHashMap) Get(key int) int {
	for _, e := range m.buckets[m.bucket(key)] {
		if e.key == key {
			return e.val
		}
	}
	return -1
}

func (m *MyHashMap) Remove(key int) {
	b := m.bucket(key)
	for i, e := range m.buckets[b] {
		if e.key == key {
			last := len(m.buckets[b]) - 1
			m.buckets[b][i] = m.buckets[b][last] // swap-delete, as in section 11
			m.buckets[b] = m.buckets[b][:last]
			m.size--
			return
		}
	}
}

func (m *MyHashMap) grow() {
	old := m.buckets
	m.buckets = make([][]entry, 2*len(old))
	for _, b := range old {
		for _, e := range b {
			nb := m.bucket(e.key)
			m.buckets[nb] = append(m.buckets[nb], e)
		}
	}
}
```

> [!WARNING]
> After growing, every key must be re-bucketed with the new length. `key % 8` and `key % 16` differ, so copying the old buckets over as they are would make keys unreachable.

> [!CAUTION]
> `key % len(buckets)` is fine for LeetCode's integer keys, but it is a weak hash: keys that are all multiples of 8 fill one bucket of 8. Real maps mix the bits first, with a seeded hash function.

---

## 14. Go pitfalls

> [!WARNING]
> Writing to a nil map panics. `var m map[int]int` declares a nil map. Reading it is fine and returns zero values, but `m[1] = 2` panics. Create maps with `map[int]int{}` or `make(map[int]int)`.

> [!WARNING]
> Maps are not safe for concurrent use. Two goroutines writing, or one writing while another reads, can crash the program with `fatal error: concurrent map writes`, which `recover` can't catch. Guard the map with a `sync.Mutex`, or use `sync.Map` for mostly-read workloads.

> [!CAUTION]
> `m[k].field = v` doesn't compile when the values are structs, because a map value can't be modified in place. Read the struct, change it, and write it back. Or store pointers: `map[string]*T`.

> [!NOTE]
> Deleting keys while ranging over the same map is allowed in Go. A key added during the loop may or may not be visited.

> [!TIP]
> `make(map[int]int, n)` preallocates room for about `n` keys. When the final size is known, this skips the intermediate resizes.

---

## 15. Cheat sheet

```go
seen := map[int]bool{}                 // set
v, ok := m[k]                          // tell "missing" from "zero"
index[x] = i; j, ok := index[t-x]      // value -> index, look up the partner first
count[x]++                             // counting
groups[key] = append(groups[key], s)   // grouping; key must be comparable
count := map[int]int{0: 1}             // prefix sums: count earlier prefixes
first := map[int]int{0: -1}            // prefix sums: longest, keep the first index
((p%k)+k)%k                            // non-negative remainder in Go
```

| Signal | Technique |
| --- | --- |
| have I seen this value? | set (1) |
| find a partner that completes a pair | map value -> index, look up before storing (2) |
| compare multisets, frequencies | counts in a map or `[26]int` (3) |
| top `k` by frequency | count, then buckets indexed by count (4) |
| group items that are "the same" | map keyed by a normalised form (5) |
| runs of consecutive values, `O(n)` | set, expand only from run starts (6) |
| count subarrays with sum `k`, negatives allowed | prefix sum + map of counts (7) |
| longest subarray with a balance condition | prefix sum + map of first index (8) |
| sums divisible by `k` | prefix remainder as key (9) |
| window with no repeats | map of last index + window (10) |
| `O(1)` delete and random pick | map value -> slice index, swap-delete (11) |

---

## 16. Problem index

| # | Problem | Section | Idea |
| --- | --- | --- | --- |
| 217 | Contains Duplicate | 1 | set |
| 1 | Two Sum | 2 | map value -> index, look up first |
| 242 | Valid Anagram | 3 | count up, count down |
| 347 | Top K Frequent Elements | 4 | count, bucket by count |
| 49 | Group Anagrams | 5 | `[26]int` as key |
| 128 | Longest Consecutive Sequence | 6 | set, start only at run starts |
| 560 | Subarray Sum Equals K | 7 | Two Sum on prefix sums, `{0: 1}` |
| 525 | Contiguous Array | 8 | 0 as -1, first index, `{0: -1}` |
| 974 | Subarray Sums Divisible by K | 9 | prefix remainder as key |
| 3 | Longest Substring Without Repeating Characters | 10 | last index + window |
| 380 | Insert Delete GetRandom O(1) | 11 | map + slice, swap-delete |
| 706 | Design HashMap | 13 | buckets, chaining, grow |
| 146 | LRU Cache | 11 | map + doubly linked list ([linked list](linked-list.md)) |

# Decision Archaeology: Hashing

Companion to `hashing.md`. That note teaches each map/set idea as a small tweak on the previous one: a set that answers "have I seen this?" becomes a map that answers "have I seen this, and where/how many times?", and a running sum becomes a prefix sum once the map is asked to remember partners instead of booleans. This note plays the candidate arriving there: the first version that looks like a defensible reading of the tweak, the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, and `decision-archaeology-two-pointers.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which map/set idea from `hashing.md` it uses.
2. Play the candidate: write the version that looks like the most natural reading of the tweak, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud: which occurrence gets kept, what a missing sentinel entry costs, what the input is allowed to contain.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Read Before You Write: A Map Update Ordered Wrong Finds Itself

### Two Sum ([LeetCode 1](https://leetcode.com/problems/two-sum/))

Given an array and a `target`, return the indices of the two numbers that add up to it.

**Attempt 1 — record the current value's index, then look up its partner.** `hashing.md` section 1 builds a set with `seen[x] = true` and checks it on the *next* iteration; carrying that shape forward, "record what you've seen" and "check what you need" read as two halves of the same step, and putting the record first feels like the natural order — you've just looked at `x`, so log it, then move on to deciding what it means.

```go
// WRONG: writes index[x] before probing for the partner
index[x] = i
if j, ok := index[target-x]; ok {
    return []int{j, i}
}
```

Counterexample (verified): `nums = [3,2,4]`, `target = 6`. At `i=0`, `x=3`: the wrong order writes `index[3]=0` *first*, then probes `index[target-x] = index[3]`, which now finds the entry it just wrote — returning `[0,0]`. The true answer is `[1,2]` (`2+4=6`), and no valid pair uses index `0` twice.

**What works: probe for the partner using only what earlier iterations wrote, then write the current value after:**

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

**Remaining implementation details:**

- **Duplicates away from the midpoint are already fine, verified.** `nums = [3,3], target = 6`: at `i=0`, `index` is empty, so the probe for `index[3]` misses and `index[3]=0` is written. At `i=1`, the probe for `index[6-3]=index[3]` now finds the *earlier* `3` at index `0` — a genuinely different element, not a self-match — and returns `[0,1]`, correctly. The bug in Attempt 1 was never about duplicate values in general; it was specifically about the current element answering its own query before any other element got the chance to.
- **Unchecked domain guarantee.** LC1 guarantees exactly one solution and that no element is used twice; the code never verifies either — it returns the first match the single pass reaches, the same shape as Two Sum II's unchecked uniqueness guarantee (`decision-archaeology-two-pointers.md`, Beat 1).

**Patterns surfaced:** P52 (new — writing the current entry into the map before probing for its partner lets it match itself; the fix is not "check for `i == j`" after the fact, it's ordering the probe strictly before the write, every pass).

---

## Beat 2 — A Hash Key That Only Proves Necessary, Not Sufficient

### Group Anagrams ([LeetCode 49](https://leetcode.com/problems/group-anagrams/))

Group the strings in `strs` that are anagrams of each other.

**Attempt 1 — key each string by the sum of its character codes.** `hashing.md` section 3 already established that anagram-ness is about a letter *count*, not letter *order*; a sum is the simplest order-independent number you can compute in one pass over a string, and "order-independent" is exactly the property that makes two anagrams collapse to the same key — so a sum reads like the cheapest possible fingerprint.

```go
// WRONG: order-independent, but not injective over multisets of letters
key := 0
for i := 0; i < len(s); i++ {
    key += int(s[i])
}
groups[key] = append(groups[key], s)
```

Counterexample (verified): `"ac"` sums to `'a'+'c' = 97+99 = 196`. `"bb"` sums to `'b'+'b' = 98+98 = 196`. Both land in the same group under this key, despite sharing no letters at all — `"ac"` and `"bb"` are not anagrams of each other by any definition. **Why it fails:** every anagram pair does share the same sum (moving letters around never changes their total), so the sum is a *necessary* consequence of being an anagram — but two strings can reach the same total by trading a unit of value between two different letters (`'a'→196` split as `97+99`, or as `98+98`), so equal sums are nowhere near *sufficient* to prove the multisets match.

**What works: key by the full multiset of letters, not a lossy summary of it — a per-letter count array (or a sorted copy of the string):**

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

Unlike the sum, this key can't be reached two different ways: two strings produce the same `[26]int` array if and only if every letter appears the same number of times in both, which is the actual definition of "anagram."

**Remaining implementation details:**

- **Go map keys must be comparable, verified as a language constraint rather than an algorithmic one.** A `[26]int` array is comparable and can be a map key directly; a `[]int` slice cannot (`hashing.md` section 5's own callout) — reaching for a slice because it's the "obvious" way to hold 26 counts fails to compile, not just to run wrong, which at least fails loudly rather than silently.
- **Sorting the string as the key is equally correct, at a different cost.** `"eat"` and `"tea"` both sort to `"aet"`; this trades the count array's `O(L)` key-build for `O(L log L)`, but carries the same injectivity guarantee the sum lacked — sorted order, unlike a sum, uniquely determines the multiset.

**Patterns surfaced:** P17 (new instance — the sum of character codes is a necessary condition for being an anagram, since permuting letters never changes their total, but it is not sufficient, since two different multisets can be redistributed to the same total; the existing catalog entries for this shape are about capacity/feasibility checks, this is the first hashing-key instance).

---

## Beat 3 — Prefix Sums Need A Map Because The Window Isn't Monotonic Anymore

### Subarray Sum Equals K ([LeetCode 560](https://leetcode.com/problems/subarray-sum-equals-k/))

Count the contiguous subarrays of `nums` that sum to `k`. Values can be negative.

**Attempt 1 — reuse the shrinking two-pointer window from Minimum Size Subarray Sum.** The problem shape (an array, a target, a subarray) looks identical to the sliding-window family `hashing.md` and `sliding-window.md` both cover elsewhere; growing `right`, shrinking `left` while the sum overshoots, is the template every "target sum over a subarray" problem up to this point has used.

```go
// WRONG: the window's sum is not monotonic once negatives are allowed
left, sum, count := 0, 0, 0
for right := range nums {
    sum += nums[right]
    for sum > k && left <= right {
        sum -= nums[left]
        left++
    }
    if sum == k {
        count++
    }
}
```

Counterexample (verified): `nums = [1,-1,1]`, `k = 1`. The true count, confirmed by brute-force enumeration of every subarray, is `3`: `[1]` at index `0`, `[1,-1,1]` spanning the whole array, and `[1]` at index `2`. The window trace: `right=0`: `sum=1`, no shrink needed, `sum==k` → `count=1`. `right=1`: `sum=0`, no shrink, `sum≠k`. `right=2`: `sum=1`, no shrink, `sum==k` → `count=2`. Final: `2`, missing the subarray `[2,2]` entirely. **Why it fails:** the shrink condition `sum > k` only fires when the *current* window overshoots; it never runs here, so `left` never moves, and the window never explores starting the subarray fresh at index `2`. A negative element can make a longer window's sum smaller than a shorter one's, so "the window's sum only changes in the direction you'd expect as it grows or shrinks" — the assumption every earlier sliding-window problem in this series relied on — is false the moment negatives are allowed, and LC560 explicitly allows them.

**Attempt 2 — switch to prefix sums (correctly), but increment the map before probing it.** Having just learned the window doesn't work, the natural next move is Beat 1's Two Sum-on-prefixes reduction: for each prefix `p`, look up how many earlier prefixes equal `p - k`. But `count[prefix]++` reads like "step one: record this prefix happened," a habit that feels ordered before "step two: use it," the same shape as Beat 1's bug, now on a running count instead of an index.

```go
// WRONG: increments count[prefix] before reading count[prefix-k]
prefix += x
count[prefix]++
total += count[prefix-k]
```

Counterexample (verified): `nums = [0]`, `k = 0`. The only subarray is `[0]` itself, which sums to `0` — the correct answer is `1`. Trace: `count = {0: 1}` (seeded). `x=0`: `prefix = 0`. Wrong order increments first: `count[0]++` → `count[0] = 2`. Then reads `total += count[prefix-k] = count[0] = 2`. Final `total = 2`. **Why it fails:** whenever `k = 0`, the partner a prefix needs is itself (`prefix - k == prefix`), so incrementing before reading lets the current element's own just-written copy answer its own query — the identical mechanism as Beat 1's Two Sum bug, now surfacing through a count instead of a boolean-shaped lookup.

**What works: probe for `prefix - k` using only prefixes recorded by strictly earlier iterations, then record the current prefix:**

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

**Remaining implementation details:**

- **The seeded `count[0] = 1` entry, verified as required.** Without it, any subarray starting at index `0` can never be counted, because its own prefix sum has nothing earlier to subtract against: `nums = [1,1], k = 2`, with `count` starting empty instead of `{0:1}`, reports `0` instead of the correct `1` (the whole array sums to `2`). The seed is a virtual "empty prefix," the same role `math.MinInt` plays as a frontier sentinel in Non-overlapping Intervals — it exists so the very first real element doesn't need a special case.
- **Sign-agnostic once the reduction is prefix sums, not values.** The counterexample above already used a negative value (`-1`) without issue; the prefix-sum-as-Two-Sum reduction never inspects sign or magnitude, only equality between two running totals, which is exactly why it survives where the window-based Attempt 1 didn't.

**Patterns surfaced:** P6 (new instance — importing the shrink-while-too-big window template into a problem whose values can be negative, where the window's sum stops being monotonic in its own length), P52 (second instance — incrementing a running-count map before probing it lets the current element match itself, this time surfacing at `k=0` instead of at the numeric midpoint of `target`), P30 (the seeded empty-prefix entry is a sentinel that removes the need for a first-element special case, the same shape as a frontier sentinel elsewhere in the catalog).

---

## Beat 4 — Counting And Locating Are Different Jobs For The Same Map

### Contiguous Array ([LeetCode 525](https://leetcode.com/problems/contiguous-array/))

In a binary array, find the length of the longest subarray with an equal number of `0`s and `1`s.

Encoding a `0` as `-1` turns "equally many `0`s and `1`s" into "prefix sum returns to a value it already held," the same prefix-equality idea Beat 3 used — but the objective changed from *counting* matching pairs to finding the *longest* one, and that changes which map to build.

**Attempt 1 — reuse Beat 3's counting map verbatim.** Beat 3 just established "two equal prefixes mean a qualifying subarray between them"; mechanically carrying `count[prefix]++` forward looks like it should still apply, since the underlying equal-prefix insight is identical.

Running Beat 3's map on this problem doesn't produce a wrong number so much as no *length* at all: a `count` map can tell you how many times a prefix value recurred, but a length needs the *position* of an earlier occurrence to subtract against, information a tally never stored in the first place. This is the same erased dimension P2 already names for Container With Most Water (sorting away the index that the width needs) — here, counting away the index that the length needs.

**Attempt 2 — store the position, but keep the map current by overwriting it on every occurrence.** Having corrected course to storing an index instead of a count, "keep the map up to date" is a reflex from every other map in this file (Two Sum's `index[x]=i` is unconditionally overwritten too, harmlessly, since Two Sum never revisits a value). Overwriting reads like the default, not a choice.

```go
// WRONG: refreshes the stored index on every repeat sighting, not just the first
if j, ok := first[prefix]; ok {
    best = max(best, i-j)
}
first[prefix] = i // <-- always runs, even after a hit
```

Counterexample (verified): `nums = [0,1,0,1,1,0,0]`. Encoding `0` as `-1`, the prefix sequence is `-1, 0, -1, 0, 1, 0, -1` at indices `0..6`. The correct keep-first-only version finds its best window from the seeded `first[0] = -1` all the way to index `5` (`prefix=0` recurring there for the fourth time counting the seed), a length of `6`. The always-overwrite version instead refreshes `first[0]` to `1`, then to `3`, then to `5` on each intervening hit, so by the time index `5` arrives, it only measures back to index `3` (length `2`) rather than back to the seed; its overall best across the whole trace comes out to `4`, not `6`. **Why it fails:** the objective wants the *largest* gap any occurrence of a prefix value can produce, and the largest gap to any later occurrence is always measured from the *earliest* recorded occurrence — refreshing the stored index on every hit permanently discards the one index that would have paired best with everything still to come.

**What works: write a prefix's first occurrence once, and never touch that entry again:**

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

**Remaining implementation details:**

- **The seed is `{0: -1}`, not `{0: 0}`, verified against the recurrence's own arithmetic.** The length formula is `i - j`; a prefix of `0` reached again at real index `i` should score a subarray of length `i - (-1) = i + 1`, covering every element from the start. Seeding with `0` instead would make an all-balanced prefix (say, reaching `prefix=0` again at `i=1`) score `1 - 0 = 1` instead of the true `2`, undercounting by exactly one — the same "does this sentinel actually satisfy the recurrence's arithmetic" question the catalog already raises for a different DP sentinel.
- **Zero-length input and an already-imbalanced full array both fall out of the same rule without a special case.** A single element (`nums=[0]`) never revisits any prefix, so `best` stays `0`, correctly (no non-empty balanced subarray exists). An all-`1`s array never returns to `0` or below, so the only recorded prefixes are strictly increasing and never repeat, again correctly reporting `0`.

**Patterns surfaced:** P2 (Attempt 1 collapses to a count, erasing the position the length objective needs, the same shape as Container With Most Water's sort-erases-index instance), P53 (new — a max-span-between-repeats objective needs the first occurrence of a key kept forever; overwriting it on a later sighting discards the very occurrence that maximizes the span to everything still ahead).

---

## 5. Interview Script: The Fork Checklist

State these out loud before writing code, for this problem or any hashing problem it resembles:

```text
1. Probe-then-write, always in that order: does the value or key I'm about to record
   also satisfy the query I'm about to run? If the partner a lookup needs could be the
   current element itself (target/2, a zero difference, a zero remainder), the probe
   has to run against only what earlier iterations wrote, before this iteration writes
   anything.
2. Fingerprint injectivity: does this hash key collapse two inputs that the problem
   would actually treat differently? A sum, a length, or any other lossy summary can be
   a necessary consequence of equality without being sufficient to prove it.
3. Monotonicity check before reaching for a sliding window: can the tracked aggregate
   move in the "wrong" direction as the window grows or shrinks (a negative value, a
   zero)? If so, a two-pointer window isn't just slower to get right, it silently skips
   valid subarrays a prefix-sum-plus-map reduction would still find.
4. Sentinel arithmetic: if a map needs a seeded entry for an empty/before-the-start
   state, plug the smallest real base case through the actual formula by hand and check
   the seeded value reproduces it exactly, don't pick the sentinel because it "reads
   like zero."
5. Count vs. locate: does the objective want how many times something happened, or
   where the earliest (or best) occurrence was? A tally and a stored index are not
   interchangeable, and if the objective can change between them (a count problem's
   twin asking for a length instead), the map's value type has to change with it.
6. First-vs-latest ownership: when a stored position could be overwritten by a later
   occurrence of the same key, ask whether the objective wants the gap since the most
   recent sighting or the largest gap any sighting could produce. Only the former
   licenses refreshing the map on every hit.
```

Every fork above maps to one line in this checklist, and each line names a *kind* of decision (write ordering, key injectivity, aggregate monotonicity, sentinel arithmetic, count-vs-locate, occurrence ownership), not a fact specific to any one problem.

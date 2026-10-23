# Decision Audit: Greedy

Companion to: `greedy-staff-interview-prep-go.md` (sections 1, 3, 4, 5, 8), `interval-scheduling-decision-audit.md` (sort by end), `container-with-most-water-decision-audit.md` (shorter wall)

Every counterexample below was run against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice. Rows marked "safe" had no failing input, so they are alternatives that also work.

---

## 0. Choice Map

| Family | Greedy rule | Decision that is easy to get wrong | Problem |
|---|---|---|---|
| Sort, then match | smallest resource that satisfies the neediest demand | which array to sort, which side moves on a failed match | LC 455 |
| Comparator | the order of a neighbor pair decides the order of the whole list | sort key, comparator direction, all-zero input | LC 179 |
| Two ends of a sorted list | the extreme is settled each step | which two people share a boat, loop bound, what moves on a miss | LC 881 |
| One running number | farthest reach so far | what the number is, when it updates, when it is checked | LC 55, LC 45 |
| Running number with a reset | a failure disqualifies every start before it | reset point, total check, tie in the test | LC 134 |
| Stack of provisional choices | pop what the next element proves wrong | pop condition, leftover budget, edge cleanup | LC 402, LC 316 |

Each greedy has one proof (a swap or staying ahead). Every wrong choice below breaks that proof at a specific input.

---

## 1. Assign Cookies (LC 455)

**Problem ([LC 455 Assign Cookies](https://leetcode.com/problems/assign-cookies/)):** child `i` is content with a cookie of size `s[j] >= g[i]`. Each child gets at most one cookie, and each cookie goes to at most one child. Maximize content children.

```text
Input:  g = [1,2,3], s = [1,1]
Output: 1
```

```go
func findContentChildren(g, s []int) int {
	sort.Ints(g)
	sort.Ints(s)
	child := 0
	for _, size := range s {
		if child < len(g) && g[child] <= size {
			child++
		}
	}
	return child
}
```

Argument: the smallest cookie either satisfies the least greedy unserved child or satisfies nobody. If it satisfies nobody, no other child can use it either. If it does, any plan that gave that child a bigger cookie can swap the two cookies and stay valid.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Sort | sort `s` only | `g = [2,1]`, `s = [1]` | 1 | 0 |
| 2 | Sort | sort `g` only | `g = [1,2]`, `s = [2,1]` | 2 | 1 |
| 3 | Miss | `child++` on every cookie | `g = [2]`, `s = [1]` | 0 | 1 |
| 4 | Pairing | smallest cookie to the greediest child | `g = [1,2]`, `s = [1]` | 1 | 0 |
| 5 | Pairing | biggest cookie first, to the least greedy child | `g = [1,2]`, `s = [1,2]` | 2 | 1 |
| 6 | Pairing | biggest cookie to the greediest child | none up to 4 children and 4 cookies | safe | safe |
| 7 | Loop | loop over children, advance the cookie pointer | none up to 4 children and 4 cookies | safe | safe |
| 8 | Domain | greed and size can be zero or negative | none up to 3 children and 3 cookies | safe | safe |

**Fork 1.** `child` points at `g[0] = 2`, which no cookie can serve, so the cookie of size 1 is rejected and the loop ends. The child with greed 1 sits behind it and never gets checked.

**Fork 2.** Cookies in input order `[2, 1]`: the size-2 cookie is spent on the greed-1 child. The size-1 cookie then cannot serve the greed-2 child. Sorted cookies try the size-1 cookie first, which serves greed 1, and the size-2 cookie serves greed 2.

**Fork 3.** A cookie that fails the current child fails every later child too, since later children are at least as greedy. The cookie is discarded and `child` stays. Advancing `child` marks a child as served when nothing was given.

**Fork 4 and 5.** Both mix a small side with a large side. Giving the smallest cookie to the greediest child wastes it on a child it cannot satisfy. Giving the biggest cookie to the least greedy child burns the cookie that the greediest child needed.

**Fork 6 and 7.** These are mirrors of the main loop. The swap argument holds when the roles of cookies and children are exchanged: the greediest child takes the biggest cookie or nobody does. Looping over children and advancing the cookie pointer past too-small cookies is the same match.

**Fork 8.** The argument only compares `g[i]` with `s[j]`, so the sign of either value does not matter. This differs from the sliding window case, where a negative removes monotonicity.

---

## 2. Largest Number (LC 179)

**Problem ([LC 179 Largest Number](https://leetcode.com/problems/largest-number/)):** arrange non-negative integers so their concatenation is the largest number. Return it as a string.

```text
Input:  nums = [3,30,34,5,9]
Output: "9534330"
```

```go
func largestNumber(nums []int) string {
	strs := make([]string, len(nums))
	for i, n := range nums {
		strs[i] = strconv.Itoa(n)
	}
	sort.Slice(strs, func(i, j int) bool {
		return strs[i]+strs[j] > strs[j]+strs[i]
	})
	if strs[0] == "0" {
		return "0"
	}
	return strings.Join(strs, "")
}
```

Argument: swapping two adjacent items changes only how that pair reads, so a best arrangement has no adjacent pair `ab` with `ab < ba`. A list with no such pair is sorted under the comparator.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Key | sort by integer value, descending | `[1,10]` | `110` | `101` |
| 2 | Key | sort as strings, descending | `[1,10]` | `110` | `101` |
| 3 | Key | first digit, then shorter first | `[1,12]` | `121` | `112` |
| 4 | Direction | comparator `a+b < b+a` | `[1,2]` | `21` | `12` |
| 5 | Zeros | no all-zero check | `[0,0]` | `0` | `00` |
| 6 | Zeros | test the last element for `"0"` | `[0,1]` | `10` | `0` |
| 7 | Compare | compare `int(a+b)` | none up to 3 numbers | safe | safe |

**Fork 1.** On the sample, value order gives `3430953` instead of `9534330`. A larger number can lose its place to a smaller one that starts with a bigger digit: `9` before `34`.

**Fork 2.** A string sorts before any longer string that starts with it, so descending order puts `"10"` before `"1"`. On the sample it gives `9534303`, which is smaller than `9534330` because `3` should precede `30`: `"3"+"30"` is `330` and `"30"+"3"` is `303`.

**Fork 3.** Ordering by first digit and then length is the string-order mistake with a different tie-break. `1` and `12`: `1`+`12` is `112` and `12`+`1` is `121`, so the longer string goes first here. For `1` and `10`, `110` beats `101`, so the shorter goes first. The answer depends on the digits after the shared prefix, so no per-string key captures the order. The comparator has to read both concatenations.

**Fork 4.** A flipped comparator builds the smallest number.

**Fork 5.** The sorted list for `[0,0]` is `["0","0"]`, which joins to `00`. A zero first element after sorting means every element is zero, because zeros sort last unless everything is zero.

**Fork 6.** Zeros sort last whenever a positive number exists. Testing the last element reports `0` for `[0,1]`, where the answer is `10`.

**Fork 7.** Comparing `int(a+b)` gives the same order. It is slower and overflows `int64` once two 10-digit numbers are concatenated, so compare the strings.

> [!NOTE]
> `sort.Slice` expects a strict "less" function. The comparator uses `>`, which returns false for equal concatenations. A `>=` would break that contract.

---

## 3. Boats to Save People (LC 881)

**Problem ([LC 881 Boats to Save People](https://leetcode.com/problems/boats-to-save-people/)):** each boat carries at most two people and total weight at most `limit`. Return the fewest boats.

```text
Input:  people = [3,2,2,1], limit = 3
Output: 3
```

```go
func numRescueBoats(people []int, limit int) int {
	sort.Ints(people)
	l, r, boats := 0, len(people)-1, 0
	for l <= r {
		if people[l]+people[r] <= limit {
			l++
		}
		r--
		boats++
	}
	return boats
}
```

Argument: the heaviest person needs a boat. If anyone can share it, the lightest person can. Giving the lightest person the seat leaves the others as light as possible for later boats.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Sort | no sort | `[2,1,1]`, `limit = 2` | 2 | 3 |
| 2 | Pairing | pair the two lightest | `[1,1,2,2]`, `limit = 3` | 2 | 3 |
| 3 | Pairing | pair the two heaviest | `[1,1,2,2]`, `limit = 3` | 2 | 3 |
| 4 | Loop | `l < r` | `[1]`, `limit = 2` | 1 | 0 |
| 5 | Miss | `r--` only when the pair fits | `[2]`, `limit = 2` | 1 | infinite loop |
| 6 | Pairing | heaviest takes the heaviest person who fits | none up to 5 people | safe | safe |
| 7 | Pairing | lightest takes the heaviest person who fits | none up to 5 people | safe | safe |
| 8 | Domain | negative weights | none up to 4 people | safe | safe |

**Fork 1.** Unsorted `[2,1,1]`, limit 2: `2+1 = 3` fails, so the first `2` rides alone. Then `l` points at that same `2`, which fails against the next `1` and rides alone again, and the pair `(1,1)` is never formed. The argument needs `people[l]` to be the minimum and `people[r]` the maximum of the people left.

**Fork 2.** Pairing neighbours in sorted order pairs `1,1` and `2,2`. The `2,2` boat is over the limit, so both `2` go alone. Optimal is two boats, `(1,2)` and `(1,2)`. Light people are a resource that should cover the heavy ones.

**Fork 3.** The two heaviest are the pair least likely to fit. On `[1,1,2,2]` with limit 3, `2+2 = 4` fails, so one `2` rides alone. The next pair `(2,1)` fits, and the last `1` rides alone: three boats.

**Fork 4.** When `l == r` one person remains and needs a boat. `l < r` exits without counting them.

**Fork 5.** If the pair does not fit, the heaviest rides alone and must leave the range. Moving `r` only on a fit leaves both pointers in place, and the loop never ends.

**Fork 6 and 7.** These are the search-based variants, quadratic with a delete per step. They give the same count because if any person fits with the heaviest, the lightest also fits, and the lightest is the cheapest to give up.

**Fork 8.** The argument compares sums, so signs do not matter, as long as each person alone fits under `limit`.

> [!WARNING]
> The "at most two" cap is what makes this greedy work. With three or more people per boat the problem is bin packing, and pairing the extremes is no longer enough.

---

## 4. Jump Game (LC 55) and Jump Game II (LC 45)

**Problem ([LC 55 Jump Game](https://leetcode.com/problems/jump-game/)):** `nums[i]` is the maximum jump length from index `i`. Can you reach the last index?

```text
Input:  nums = [2,3,1,1,4]
Output: true
```

```go
func canJump(nums []int) bool {
	reach := 0
	for i, v := range nums {
		if i > reach {
			return false
		}
		reach = max(reach, i+v)
	}
	return true
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Check | fail when `i >= reach` | `[1,0]` | true | false |
| 2 | Check | no `i > reach` check, take the max over all `i` | `[0,0]` | false | true |
| 3 | Update | `reach = i + v` without `max` | `[2,0,0]` | true | false |
| 4 | Model | any zero blocks the way | `[2,0,0]` | true | false |

**Fork 1.** `reach` is the farthest index that can be stood on, so `i == reach` is a valid position. In `[1,0]`, `reach` is 1 at `i = 1`, and index 1 is the last index.

**Fork 2.** An index beyond `reach` cannot be stood on, so it cannot launch a jump. `[0,0]`: index 1 is unreachable, but its own `1 + 0` raises `reach` to 1 and the function reports success.

**Fork 3.** An earlier index can reach farther than a later one. `[2,0,0]`: at `i = 1` the update gives `reach = 1`, which forgets that index 0 reaches 2.

**Fork 4.** A zero blocks only when `reach` stops at it. The 2 at index 0 jumps over the zeros.

**Problem ([LC 45 Jump Game II](https://leetcode.com/problems/jump-game-ii/)):** the same array, and the last index is always reachable. Return the fewest jumps.

```text
Input:  nums = [2,3,1,1,4]
Output: 2
```

```go
func jump(nums []int) int {
	jumps, curEnd, farthest := 0, 0, 0
	for i := 0; i < len(nums)-1; i++ {
		farthest = max(farthest, i+nums[i])
		if i == curEnd {
			jumps++
			curEnd = farthest
		}
	}
	return jumps
}
```

Argument: after `j` jumps, `curEnd` is the farthest index reachable. Every index up to `curEnd` is reachable in `j` jumps or fewer. Scanning those indices finds the farthest index reachable in `j+1`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Bound | loop to `len(nums)` | `[0]` | 0 | 1 |
| 2 | Order | test `i == curEnd` before updating `farthest` | `[1,1,0]` | 2 | 1 |
| 3 | Hop | hop to the index with the largest `nums[j]` | `[2,1,1,0]` | 2 | 3 |
| 4 | Hop | always take the longest jump | `[2,0]` | 1 | jumps past the end |
| 5 | Hop | hop to the index with the largest `j + nums[j]` | none up to length 6 | safe | safe |
| 6 | Domain | unreachable input | `[0,0]` | -1 | 1 |

**Fork 1.** The last index needs no jump out of it. At `i = n-1` with `i == curEnd`, the loop would count one extra jump. `[0]` starts on the last index and needs none.

**Fork 2.** At `i == curEnd`, `farthest` must already include `nums[i]`, because index `i` is the last index of the current level and may be the one that reaches farthest. In `[1,1,0]` the check at `i = 0` copies a `farthest` of 0 into `curEnd`, the level never extends, and the loop finishes with one jump counted.

**Fork 3.** The score of a landing index is `j + nums[j]`, the farthest it reaches, not `nums[j]` alone. In `[2,1,1,0]` from index 0 the candidates are index 1 (reaches 2) and index 2 (reaches 3). Both have `nums = 1`, so picking by value takes index 1 and needs a third jump.

**Fork 4.** The longest jump from index 0 in `[2,0]` lands at index 2, past the array. The best landing is bounded by the last index and judged by what it reaches next.

**Fork 5.** Hopping to the best landing index is the same algorithm in a different loop. The scan over a level is that selection, done without a second inner loop.

**Fork 6.** The code counts a jump even when the level cannot grow. LeetCode guarantees a path, so this does not occur there. For the unreachable case, test `farthest == i` after the update at `i == curEnd` and return `-1`.

---

## 5. Gas Station (LC 134)

**Problem ([LC 134 Gas Station](https://leetcode.com/problems/gas-station/)):** stations on a circle. Station `i` gives `gas[i]`, and the next leg costs `cost[i]`. Return the start index of the only tour that completes the circle, or `-1`.

```text
Input:  gas = [1,2,3,4,5], cost = [3,4,5,1,2]
Output: 3
```

```go
func canCompleteCircuit(gas, cost []int) int {
	total, tank, start := 0, 0, 0
	for i := range gas {
		d := gas[i] - cost[i]
		total += d
		tank += d
		if tank < 0 {
			start = i + 1
			tank = 0
		}
	}
	if total < 0 {
		return -1
	}
	return start
}
```

Argument: if a tour from `start` first fails at `i`, every start in `[start, i]` fails by `i` as well, since each arrives with at most the fuel the original tour had. A total of at least 0 guarantees that the remaining candidate `i + 1` completes the circle.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Total | no `total < 0` check | `gas = [0]`, `cost = [1]` | -1 | 1 |
| 2 | Total | test final `tank < 0` instead of `total` | `gas = [0]`, `cost = [1]` | -1 | 1 |
| 3 | Reset | `start = i` | `gas = [0,1]`, `cost = [1,0]` | 1 | 0 |
| 4 | Reset | forget `tank = 0` | `gas = [0,1,1]`, `cost = [2,0,0]` | 1 | 2 |
| 5 | Reset | reset when `tank <= 0` | `gas = [0]`, `cost = [0]` | 0 | 1 |
| 6 | Start | start at the largest `gas[i]` | `gas = [1,2]`, `cost = [0,3]` | 0 | -1 |
| 7 | Start | start at the largest `gas[i] - cost[i]` | `gas = [0,1,2]`, `cost = [3,0,0]` | 1 | -1 |
| 8 | Start | start after the lowest prefix sum | none up to 4 stations | safe | safe |

**Fork 1 and 2.** The loop only finds where the running tank last went negative. It does not show that the stations before `start` can be paid for. Only `total >= 0` says the whole circle has enough fuel. A final `tank` is reset at each failure, so it ends at 0 or above even when `total` is negative: `[0]`, `[1]` ends with `tank = 0` and `start = 1`.

**Fork 3.** Station `i` is the one that failed. The tank went negative on the leg out of `i`, so `i` also fails as a start. The first untried candidate is `i + 1`. In `[0,1]`, `[1,0]`, `start = i` keeps station 0 as the start after it failed.

**Fork 4.** A negative tank carried into the next candidate charges the new start for a failure it did not cause. In `[0,1,1]`, `[2,0,0]`, the tank is `-2` after station 0 and `start` becomes 1. The kept `-2` makes the tank `-1` after station 1, so `start` moves on to 2.

**Fork 5.** A tank of exactly 0 is not a failure: arriving at a station with an empty tank is legal, because the station then adds its gas. `[0]`, `[0]` is a valid tour from 0.

**Fork 6 and 7.** A rich station is not a good start. A start is valid when no prefix of the tour drops below 0. Fork 6: station 1 has the most gas, but its leg costs 3. Fork 7: the largest net gain is at index 2 in `[0,1,2]`, `[3,0,0]`, but the tour from 2 pays the 3 at index 0 before reaching the surplus at 1.

**Fork 8.** The start after the lowest prefix sum of `gas - cost` is the same answer: from there every prefix is at least 0. The single pass above finds it without a second scan.

---

## 6. Remove K Digits (LC 402)

**Problem ([LC 402 Remove K Digits](https://leetcode.com/problems/remove-k-digits/)):** delete exactly `k` digits from `num` so the remaining number is the smallest. The result has no leading zeros.

```text
Input:  num = "1432219", k = 3
Output: "1219"
```

```go
func removeKdigits(num string, k int) string {
	stack := make([]byte, 0, len(num))
	for i := 0; i < len(num); i++ {
		c := num[i]
		for k > 0 && len(stack) > 0 && stack[len(stack)-1] > c {
			stack = stack[:len(stack)-1]
			k--
		}
		stack = append(stack, c)
	}
	stack = stack[:len(stack)-k]
	res := strings.TrimLeft(string(stack), "0")
	if res == "" {
		return "0"
	}
	return res
}
```

Argument: two digit strings of equal length compare left to right. The first digit that is larger than its successor is the most expensive one to keep, so delete it. A stack finds it for every position in one pass.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Pop | pop while the top is smaller | `"12"`, `k = 1` | `1` | `2` |
| 2 | Pop | pop on `>=` | `"1123"`, `k = 1` | `112` | `123` |
| 3 | Budget | pop without testing `k > 0` | `"10"`, `k = 0` | `10` | `0` |
| 4 | Leftover | no tail trim | `"12"`, `k = 1` | `1` | `12` |
| 5 | Leftover | trim the leftover from the front | `"12"`, `k = 1` | `1` | `2` |
| 6 | Strip | no leading-zero strip | `"10200"`, `k = 1` | `200` | `0200` |
| 7 | Strip | no empty-to-`0` fallback | `"10"`, `k = 2` | `0` | empty string |
| 8 | Model | delete the largest digit `k` times | `"102"`, `k = 1` | `2` | `10` |
| 9 | Model | delete the first `k` digits | `"12"`, `k = 1` | `1` | `2` |
| 10 | Model | delete the first peak `k` times | none up to length 5 | safe | safe |

**Fork 1.** Popping a smaller top deletes the digit that should lead. `"12"`: removing `1` leaves `2`.

**Fork 2.** An equal digit is not a mistake. In `"1123"` the second `1` pops the first `1` under `>=`, which spends the budget on a deletion that changes nothing, and the `3` stays: `123` instead of `112`. Use `>` so a pop requires a strictly smaller next digit.

**Fork 3.** The `k > 0` test stops the pops when the budget is spent. Without it, `"10"` with `k = 0` still pops `1` against `0`, so a digit is deleted that the input did not allow.

**Fork 4.** When digits only ever rise, nothing pops and `k` is unspent. Exactly `k` digits must go, and the stack is ascending, so the largest digits are at the end.

**Fork 5.** Trimming the leftover from the front removes the smallest digits of the ascending stack. `"12"`, `k = 1` becomes `2`.

**Fork 6.** The stack may start with zeros once the leading digit is popped. `"10200"` pops `1` against `0`, and the stack is `0200`. The leading zeros leave the number unchanged but are not part of the answer.

**Fork 7.** Deleting every digit, or every digit but zeros, leaves an empty string after the strip. The answer is `"0"`.

**Fork 8.** The largest digit is not always the one that costs most. `"102"`: deleting `2` leaves `10`, but deleting `1` leaves `02`, which is `2`. Position outweighs value, because an earlier digit counts for more.

**Fork 9.** A prefix deletion works when the first digits are the largest. In `"12"` it deletes the smaller leading digit.

**Fork 10.** Deleting the first digit that is larger than its successor, `k` times, is the stack algorithm without the stack. It costs O(nk).

---

## 7. Remove Duplicate Letters (LC 316)

**Problem ([LC 316 Remove Duplicate Letters](https://leetcode.com/problems/remove-duplicate-letters/)):** remove duplicate letters so each distinct letter appears once, and the result is the smallest in lexicographic order.

```text
Input:  s = "cbacdcbc"
Output: "acdb"
```

```go
func removeDuplicateLetters(s string) string {
	var last [26]int
	for i := 0; i < len(s); i++ {
		last[s[i]-'a'] = i
	}
	var inStack [26]bool
	stack := make([]byte, 0, 26)
	for i := 0; i < len(s); i++ {
		c := s[i]
		if inStack[c-'a'] {
			continue
		}
		for len(stack) > 0 && stack[len(stack)-1] > c && last[stack[len(stack)-1]-'a'] > i {
			top := stack[len(stack)-1]
			stack = stack[:len(stack)-1]
			inStack[top-'a'] = false
		}
		stack = append(stack, c)
		inStack[c-'a'] = true
	}
	return string(stack)
}
```

Argument: a larger letter on the stack is replaced by a smaller one that arrives later, but only if the larger letter appears again after position `i`. A letter at its last occurrence is committed.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Skip | no `inStack` check | `"aa"` | `a` | `aa` |
| 2 | Pop | pop without the `last[top] > i` test | `"ba"` | `ba` | `a` |
| 3 | Order | pop before the `inStack` skip | `"abacb"` | `abc` | `acb` |
| 4 | Pop | pop on `>=` | none up to length 6 | safe | safe |
| 5 | Model | keep first occurrences | `"bab"` | `ab` | `ba` |
| 6 | Model | keep last occurrences | `"aba"` | `ab` | `ba` |
| 7 | Model | sorted distinct letters | `"ba"` | `ba` | `ab` |
| 8 | Count | decrement a count only for letters that are pushed | `"bba"` | `ba` | `a` |
| 9 | Count | counts in place of `last` | none up to length 6 | safe | safe |

**Fork 1.** A second copy of a letter already on the stack would be pushed again. The skip keeps one copy.

**Fork 2.** The pop is only valid when the popped letter returns later. In `"ba"`, `b` is at its last occurrence, and popping it drops it from the output for good.

**Fork 3.** The skip must come first. In `"abacb"`, the second `a` at index 2 is already on the stack and must change nothing. With the pop loop first, `b` is popped for an `a` that is then skipped, and `b` is re-added at the end, which gives `acb`.

**Fork 4.** Equal letters never reach the pop loop, because an equal letter on the stack is skipped first. Here the choice between `>` and `>=` has no effect, unlike Remove K Digits fork 2, where equal digits do reach the loop.

**Fork 5 and 6.** Which copy of a letter to keep is the choice the stack makes. The first copy is not always best, and neither is the last one. `"bab"`: the first copy of `b` blocks a smaller `a`. `"aba"`: the last copy of `a` places it after `b`.

**Fork 7.** Sorting loses the order constraint. In `"ba"` the only `a` comes after the only `b`.

**Fork 8.** A letter that appears again later is counted down at every occurrence, including occurrences that are skipped. If the decrement happens only when a letter is pushed, the count stays above zero after a skip, and `"bba"` pops `b`. The `last` array has no such state.

**Fork 9.** A counter decremented at every index is equivalent to `last[top] > i`.

---

## 8. Cross-Problem Rules

| Rule | Shown in |
|---|---|
| Sort so the extreme is the next element, then every step settles one end. Without the sort, the proof has nothing to stand on. | LC 455 f1 to f2, LC 881 f1 |
| A failed match discards the resource that failed. It does not mark the demand as served. | LC 455 f3, LC 881 f5 |
| When a key cannot be read off one item, compare a pair directly. A per-item key that approximates the pair order (value, string, length) fails at a prefix. | LC 179 f1 to f3 |
| The loop bound is whether the meeting element is a valid answer by itself. A single remaining person needs a boat. The last index needs no jump. | LC 881 f4, LC 45 f1 |
| A running number is the farthest state any strategy can hold. Update it with `max`, and only from states the number already covers. | LC 55 f2 to f3 |
| Score a candidate by what it leads to (`j + nums[j]`), not by its own size. | LC 45 f3 to f4, LC 134 f6 to f7 |
| A failure disqualifies the starts before it, so reset to the next index and clear the carried state. A zero balance is not a failure. | LC 134 f3 to f5 |
| A feasibility total is a separate check from the local one that finds the candidate. | LC 134 f1 to f2, LC 45 f6 |
| Earlier positions weigh more than larger values in lexicographic and numeric order. Delete by position, not by size. | LC 402 f1, f8, f9 |
| Equal elements: pop on `>` when equal elements can reach the loop and the budget is limited. When they are skipped before the loop, `>` and `>=` agree. | LC 402 f2, LC 316 f4 |
| The leftover budget comes from the end of an ascending stack. Normalize the output after the loop: leading zeros, empty string. | LC 402 f4 to f7 |
| A pop is valid only if the popped item can come back. Check that with `last` or a count. | LC 316 f2, f8 |
| The greedy proof compares values, so negative or zero inputs usually need no change. A pruning rule that assumes sign (`> target`) does. | LC 455 f8, LC 881 f8 |

> [!TIP]
> After writing any greedy, run three inputs: the smallest input (one element, or a budget of zero), an input where every element is equal, and the input that is already in the best order. These hit most boundary forks above.

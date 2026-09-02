# Greedy algorithms, staff interview prep, in Go

Audience: senior and staff interviews
Language: Go 1.22
Goal: know when a locally best choice is provably safe, say that proof in one sentence, and recognize the problems where no such proof exists.

## One choice, kept forever

A greedy algorithm builds the answer one committed choice at a time. Once it makes a choice, it never looks back. DP is the opposite habit: try every choice, keep the best.

Take "fewest coins for amount 6." The rule everyone reaches for is to grab the biggest coin that fits, then repeat.

```go
count := 0
for amount > 0 { // assumes a coin of 1 exists, so this terminates
	for _, c := range coins { // sorted descending
		if c <= amount {
			amount -= c
			count++
			break
		}
	}
}
```

With coins `{1, 2, 5}` this returns 2, which is right: `6 = 5 + 1`. With coins `{1, 3, 4}` it returns 3 by taking `4 + 1 + 1`. The real answer is `3 + 3`, two coins, and the loop never saw it. Taking the 4 was a commitment, and `3 + 3` lives on the branch that commitment threw away.

![Greedy commits to one branch; the winner was on another](assets/greedy-staff-interview-prep-go/greedy-01-commit-vs-explore.svg)

Same code, different coin set, wrong answer, and nothing in the loop failed. Greedy walks a single branch of the choice tree. DP walks all of them and keeps the best. Whether a single branch is enough is a property of the problem, not the code. So the thing you actually deliver in an interview is the argument that the skipped branches never win.

### Two ways to prove a greedy is safe

You only ever need one of two arguments, and every pattern below leans on one of them.

The swap. Take any best-possible answer. Find the first spot where it differs from what greedy did. Show you can edit that answer to match greedy at that spot without making it worse. Repeat, and the best answer turns into greedy's answer with nothing lost, so greedy is also best.

Staying ahead. Track one running quantity. Show that after every step, greedy's number is at least as good as any other strategy's. If you are never behind at any step, you cannot lose at the finish.

The patterns below are ordered so each is a small step up from the one before it. The last section is where neither argument holds and DP is the answer.

## 1. Sort, then take in order

The simplest greedy. Sort the input so the right choice is always the next thing in line, then walk once and take what fits. The proof that comes with it is the swap.

The family: you are handing out a limited resource to competing demands, and the safe move is to spend the smallest resource that satisfies the neediest demand still waiting.

**Assign Cookies** ([LeetCode 455](https://leetcode.com/problems/assign-cookies/)). Each child `i` has a greed factor `g[i]`, each cookie `j` has a size `s[j]`. A child is content if it gets a cookie with `s[j] >= g[i]`. Each child gets at most one cookie. Maximize the number of content children.

Example: `g = [1, 2, 3]`, `s = [1, 1]` gives `1`. The two size-1 cookies can only satisfy the child with greed 1.

Sort both ascending. Walk the cookies from small to large, and give each cookie to the least greedy child it can still satisfy.

```go
func findContentChildren(g, s []int) int {
	sort.Ints(g) // greed, ascending
	sort.Ints(s) // sizes, ascending
	child := 0
	for _, size := range s {
		if child < len(g) && g[child] <= size {
			child++ // smallest sufficient cookie goes to the neediest unserved child
		}
	}
	return child
}
```

Why it is safe, in one sentence: if some best answer spends a big cookie on a child that a smaller cookie would also satisfy, trade the two cookies inside that answer. The child stays content on the smaller cookie, and the big cookie can cover anything the small one covered. Nobody goes hungry, so the trade costs nothing, and repeating it turns the best answer into "every child gets the smallest cookie that works," which is exactly what the code builds.

![The swap on cookies](assets/greedy-staff-interview-prep-go/greedy-02-cookie-swap.svg)

**Maximum Ice Cream Bars** ([LeetCode 1833](https://leetcode.com/problems/maximum-ice-cream-bars/)). Prices `costs[i]`, a budget of `coins`. Buy as many bars as possible. Each bar costs its price and you cannot buy a fraction.

Example: `costs = [1, 3, 2, 4, 1]`, `coins = 7` gives `4`. Buy the two 1s, the 2, and the 3 for a total of 7.

Sort ascending and buy from the cheapest up until the money runs out.

```go
func maxIceCream(costs []int, coins int) int {
	sort.Ints(costs)
	bought := 0
	for _, c := range costs {
		if coins < c {
			break
		}
		coins -= c
		bought++
	}
	return bought
}
```

The swap here: any plan that skips a cheap bar to afford a dearer one can trade the dear bar for the cheap one, spend less, and buy at least as many. Counting bars, not value, is what makes "cheapest first" correct.

Also in this bucket: [Maximum Units on a Truck (1710)](https://leetcode.com/problems/maximum-units-on-a-truck/), [Lemonade Change (860)](https://leetcode.com/problems/lemonade-change/), [Maximum Bags With Full Capacity of Rocks (2279)](https://leetcode.com/problems/maximum-bags-with-full-capacity-of-rocks/) (sort by remaining gap, fill the smallest first), [Maximum Matching of Players With Trainers (2410)](https://leetcode.com/problems/maximum-matching-of-players-with-trainers/) (the same two-pointer match as cookies).

Cookies had one obvious sort key. Intervals have two candidates, start and end, and picking the wrong one quietly breaks the swap.

## 2. Sort intervals by the finish line

Same machine as before, but now the sort key is not obvious, and choosing it correctly is the whole problem.

The family: you are packing as many non-overlapping intervals as possible into one timeline (or removing as few as possible so the rest do not clash). Sort by end time, and keep every interval that starts at or after the last one you kept.

**Non-overlapping Intervals** ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/)). Given intervals, remove the fewest so that the rest do not overlap. Removing the fewest is the same as keeping the most, which is the classic activity-selection problem.

Example: `[[1,2], [2,3], [3,4], [1,3]]` gives `1`. Drop `[1,3]` and the other three fit end to end.

```go
func eraseOverlapIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][1] < intervals[j][1] // sort by END
	})
	kept, end := 0, math.MinInt
	for _, iv := range intervals {
		if iv[0] >= end { // fits after the last kept interval
			kept++
			end = iv[1]
		}
	}
	return len(intervals) - kept
}
```

Greedy's first pick finishes earliest of all intervals. Take any best answer and look at its earliest-finishing interval. Swap that one out and greedy's pick in. Every other interval the best answer kept starts after its old first interval ended, and greedy's pick finishes no later, so they all still fit. The set is still non-overlapping and still the same size. So some best answer agrees with greedy on the first pick. Now the leftover problem (keep the most among intervals that start after greedy's pick ends) is the same problem, one interval smaller. Each round lines up one more pick.

![The swap on intervals](assets/greedy-staff-interview-prep-go/greedy-03-interval-swap.svg)

Why sorting by start fails: an early start says nothing about when the room frees up.

```text
sorted by start:  [0,10] [1,2] [3,4]    greedy grabs [0,10], blocks both -> keeps 1
sorted by end:    [1,2]  [3,4] [0,10]   keeps [1,2] and [3,4]            -> keeps 2
```

That is how you pick a sort key in general. Ask which key keeps the swap legal. Finishing early is the property that leaves the most room for whatever comes next, so end time is the key.

Also in this bucket: [Minimum Arrows to Burst Balloons (452)](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/), [Maximum Events That Can Be Attended (1353)](https://leetcode.com/problems/maximum-number-of-events-that-can-be-attended/) (needs the heap from section 9, because events open and close over time).

The sweep-line bookkeeping for intervals (events, `+1/-1`, peak overlap) lives in `merge-intervals-line-sweep.md`. This note stays on the greedy reasoning: which key, which swap.

## 3. Design the comparator when two fields fight

Sometimes no single field is the right key. Two attributes pull in opposite directions, and the sort comparator you write is itself the proof, run on a pair of neighbors.

The family: the order of two items matters, and you can decide the better order by looking only at that pair.

**Largest Number** ([LeetCode 179](https://leetcode.com/problems/largest-number/)). Given non-negative integers, arrange them so their concatenation spells the largest possible number. Return it as a string.

Example: `[3, 30, 34, 5, 9]` gives `"9534330"`.

Sorting by value is wrong. For 3 and 34, write out both orders: `"3"+"34" = "334"` against `"34"+"3" = "343"`. Since 343 is bigger, 34 comes first, even though 34 > 3 as integers. The comparator that survives every such pair compares the two concatenations directly.

![The comparator compares the two concatenations](assets/greedy-staff-interview-prep-go/greedy-04-comparator-pair.svg)

```go
func largestNumber(nums []int) string {
	strs := make([]string, len(nums))
	for i, n := range nums {
		strs[i] = strconv.Itoa(n)
	}
	sort.Slice(strs, func(i, j int) bool {
		return strs[i]+strs[j] > strs[j]+strs[i] // a before b when "ab" > "ba"
	})
	if strs[0] == "0" { // all zeros collapse to a single "0"
		return "0"
	}
	return strings.Join(strs, "")
}
```

Why this is a proof: swapping two neighbors changes nothing except how that pair reads. If `ab < ba`, the swap strictly improves the result, so a best arrangement has no neighboring pair in the wrong order. "No pair out of order under this comparator" is exactly what sorted means. (If someone pushes: the comparator is transitive, so the sort is well defined.)

**Queue Reconstruction by Height** ([LeetCode 406](https://leetcode.com/problems/queue-reconstruction-by-height/)). Each person is `[h, k]`: height, and the number of people at least as tall who must stand in front of them. Rebuild a valid queue.

Example: `[[7,0],[4,4],[7,1],[5,0],[6,1],[5,2]]` gives `[[5,0],[7,0],[5,2],[6,1],[4,4],[7,1]]`.

Here the two fields cooperate. Sort tallest first, breaking ties by fewer-in-front first. Then insert each person at index `k`. By the time you place someone, everyone already placed is at least as tall, so "insert at index k" is literally correct, and the shorter people you add later slide in without disturbing anyone's count.

```go
func reconstructQueue(people [][]int) [][]int {
	sort.Slice(people, func(i, j int) bool {
		if people[i][0] != people[j][0] {
			return people[i][0] > people[j][0] // taller first
		}
		return people[i][1] < people[j][1] // equal height: fewer-in-front first
	})
	res := make([][]int, 0, len(people))
	for _, p := range people {
		k := p[1]
		res = append(res, nil)
		copy(res[k+1:], res[k:]) // open a slot at k
		res[k] = p
	}
	return res
}
```

The rule for the whole family: sort by the field whose neighbor-swap can never hurt, and break ties with the other.

## 4. Two fingers, one at each end

Keep the sorted order, drop the single forward walk. When the answer is pinned between the smallest and largest element still in play, put a finger at each end and retire whichever extreme is forced.

The family: the best pairing lives at the extremes of a sorted range, and each step settles one end for good.

**Boats to Save People** ([LeetCode 881](https://leetcode.com/problems/boats-to-save-people/)). Each person has a weight, each boat holds at most two people and at most `limit` total weight. Use the fewest boats.

Example: `people = [3, 2, 2, 1]`, `limit = 3` gives `3`. Pairs: `(1,2)`, then `2` alone, then `3` alone.

The heaviest person is getting on a boat no matter what. Give them the lightest person for company if the pair fits under the limit. Any heavier companion fits at most as often, so pairing the lightest with the heaviest never costs a boat.

```go
func numRescueBoats(people []int, limit int) int {
	sort.Ints(people)
	l, r, boats := 0, len(people)-1, 0
	for l <= r {
		if people[l]+people[r] <= limit {
			l++ // the lightest rides along
		}
		r-- // the heaviest leaves on this boat regardless
		boats++
	}
	return boats
}
```

**Container With Most Water** ([LeetCode 11](https://leetcode.com/problems/container-with-most-water/)). Heights `height[i]` are vertical walls. Pick two walls so the water they hold, `width * min(height)`, is largest.

Example: `height = [1,8,6,2,5,4,8,3,7]` gives `49` (walls at index 1 and 8).

No sort this time. The positions are fixed, and the extremes are just the ends of the range you have not ruled out. Start as wide as possible, and move the shorter wall inward.

```go
func maxArea(height []int) int {
	l, r, best := 0, len(height)-1, 0
	for l < r {
		best = max(best, (r-l)*min(height[l], height[r]))
		if height[l] < height[r] {
			l++
		} else {
			r--
		}
	}
	return best
}
```

The argument is a swap phrased as domination. The current pair's area is capped by the shorter wall. Any other pair that still uses that shorter wall is narrower and capped no higher, so all of them lose to the area you just recorded. Skipping them skips nothing, and moving the shorter wall is the only move that can raise the cap.

![Move the shorter wall](assets/greedy-staff-interview-prep-go/greedy-05-shorter-wall.svg)

Also in this bucket: two-sum-style pairing on a sorted array, where each step confirms one extreme and retires it.

## 5. Carry one running number forward

Drop the second finger. Squeeze everything you have committed so far into a single number that only moves forward: the farthest index you can reach, or the fuel in the tank. The proof is staying ahead: after every step, greedy's number is at least as good as any strategy's, so greedy is never behind.

The family: progress is one scalar, and each step pushes it as far as it can honestly go.

**Jump Game II** ([LeetCode 45](https://leetcode.com/problems/jump-game-ii/)). `nums[i]` is the maximum jump length from index `i`. Reach the last index in the fewest jumps.

Example: `nums = [2, 3, 1, 1, 4]` gives `2`. Jump from index 0 to index 1, then from index 1 to the end.

Think in levels. `curEnd` is the farthest index you can reach with the jumps spent so far. `farthest` is the best reach you have seen while scanning the current level. When you reach the end of the current level, you spend one jump and the level extends to `farthest`.

```go
func jump(nums []int) int {
	jumps, curEnd, farthest := 0, 0, 0
	for i := 0; i < len(nums)-1; i++ { // the last index needs no jump out
		farthest = max(farthest, i+nums[i])
		if i == curEnd { // current jump's range is used up: jump again
			jumps++
			curEnd = farthest
		}
	}
	return jumps
}
```

![Scan a level, jump to the farthest it saw](assets/greedy-staff-interview-prep-go/greedy-06-frontier-levels.svg)

Staying ahead, stated for this problem: greedy's level `j` contains every index any strategy can sit on after `j` jumps. True at level 0. If it holds at level `j`, then anything reachable in `j+1` jumps is one hop past some index of level `j`, and greedy saw all of those while computing `farthest`, so greedy's level `j+1` covers it too. No strategy is ever ahead, so none finishes in fewer jumps. (Jump Game I, [LeetCode 55](https://leetcode.com/problems/jump-game/), is the yes-or-no version: carry one `reach` and fail the moment `i > reach`.)

**Gas Station** ([LeetCode 134](https://leetcode.com/problems/gas-station/)) is the same idea with a reset, and the reset needs its own one-line proof.

Example: `gas = [1,2,3,4,5]`, `cost = [3,4,5,1,2]` gives `3`. Starting at station 3 is the only tour that makes it around.

```go
func canCompleteCircuit(gas, cost []int) int {
	total, tank, start := 0, 0, 0
	for i := range gas {
		d := gas[i] - cost[i]
		total += d
		tank += d
		if tank < 0 {
			start = i + 1 // no station in [start..i] can be the answer either
			tank = 0
		}
	}
	if total < 0 {
		return -1
	}
	return start
}
```

Why skipping every station up to `i` is safe: while driving from `start`, the tank stayed non-negative at every station before the failure. A tour that begins at any station in between arrives everywhere with less fuel than greedy had (it missed the surplus greedy built up), so if greedy went negative reaching `i+1`, that tour does too. They all fail together, and `i+1` is the next honest candidate.

Candy ([LeetCode 135](https://leetcode.com/problems/candy/)) is worth naming because it needs two passes. Every child gets at least one candy and more than any lower-rated neighbor. One scan sees only one neighbor, so run a forward pass that obeys the left neighbor, a backward pass that obeys the right, and take the pointwise `max`. Each pass is the smallest array obeying its own side, and at any rise or fall only one side actually binds, so the max satisfies both without breaking either.

Also in this bucket: [Partition Labels (763)](https://leetcode.com/problems/partition-labels/) (the running number is the farthest last-occurrence seen; cut a piece when `i` catches it), [Best Time to Buy and Sell Stock II (122)](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-ii/) (pocket every up-move), [Optimal Partition of String (2405)](https://leetcode.com/problems/optimal-partition-of-string/) (extend a piece until a letter repeats, then cut and reset).

The next pattern does not scan the input at all.

## 6. Try a few candidate answers, keep the best

Sometimes you do not walk toward the answer. You reason out that the answer is forced to be one of a small, listable set of possibilities, compute each one, and keep the best. No sweep, no proof of a swap, just "the winner has to look like one of these."

The family: the structure of the problem pins the optimum to a handful of explicit candidates, or ranks every choice by a clear benefit so you take the top few.

**Minimum Score by Changing Two Elements** ([LeetCode 2567](https://leetcode.com/problems/minimum-score-by-changing-two-elements/)). For an array, `high` is the largest gap between any two elements and `low` is the smallest gap. The score is `high + low`. You may change any two elements to any values you like. Return the smallest score you can reach.

Example: `nums = [1, 4, 3, 3]` gives `0`. Change the `1` and the `4` both to `3`, making `[3, 3, 3, 3]`. Every gap is now 0, so the score is 0.

Two changes buy you two things. Make two elements equal and `low` drops to 0 for free. That leaves `high`, which after sorting is `nums[last] - nums[first]`. You get to move two elements inside the range, so you are really deleting two endpoints. There are three ways to delete two: drop the two smallest, drop the two largest, or drop one of each. Sort, compute all three, take the smallest.

```go
func minimizeSum(nums []int) int {
	sort.Ints(nums)
	n := len(nums)
	dropTwoSmall := nums[n-1] - nums[2]
	dropTwoLarge := nums[n-3] - nums[0]
	dropOneEach := nums[n-2] - nums[1]
	return min(dropTwoSmall, min(dropTwoLarge, dropOneEach))
}
```

![After sorting, the new range is one of three windows](assets/greedy-staff-interview-prep-go/greedy-11-candidate-windows.svg)

There is nothing to walk toward. The answer is a `min` over three numbers you compute directly, once you see that the optimum can only take one of three shapes.

**Mice and Cheese** ([LeetCode 2611](https://leetcode.com/problems/mice-and-cheese/)). Two mice eat `n` cheeses. If mouse 1 eats cheese `i` you gain `reward1[i]`; if mouse 2 eats it you gain `reward2[i]`. Mouse 1 must eat exactly `k` of them. Maximize the total.

Example: `reward1 = [1,1,3,4]`, `reward2 = [4,4,1,1]`, `k = 2` gives `15`.

Start from the dumb baseline: let mouse 2 eat everything, worth `sum(reward2)`. Now for each cheese ask how much you gain by handing it to mouse 1 instead. That gain is `reward1[i] - reward2[i]`. You have exactly `k` handoffs, so make the `k` with the biggest gain.

```go
func miceAndCheese(reward1, reward2 []int, k int) int {
	total := 0
	gain := make([]int, len(reward1))
	for i := range reward1 {
		total += reward2[i] // baseline: mouse 2 eats all
		gain[i] = reward1[i] - reward2[i]
	}
	sort.Sort(sort.Reverse(sort.IntSlice(gain)))
	for i := 0; i < k; i++ {
		total += gain[i] // upgrade the k best-gaining cheeses to mouse 1
	}
	return total
}
```

The swap: if a best plan skips a bigger-gain cheese for a smaller-gain one, trade them. The count of mouse-1 cheeses stays `k` and the total goes up or stays put. So the top `k` gains are always safe.

Also in this bucket, each a slightly different way of listing candidates:

- [Minimum Seconds to Equalize a Circular Array (2808)](https://leetcode.com/problems/minimum-seconds-to-equalize-a-circular-array/): the final value has to be one already in the array; for each distinct value, the cost is the widest gap between two copies of it, halved. Try every value, keep the cheapest.
- [Minimize the Maximum of the Array (2439)](https://leetcode.com/problems/minimize-maximum-of-array/): value can only slide left, so the first `i` elements are stuck with their own average. The answer is the largest of those prefix averages.
- [Minimum Rounds to Complete All Tasks (2244)](https://leetcode.com/problems/minimum-rounds-to-complete-all-tasks/): count each difficulty; a group of size `c` needs `ceil(c/3)` rounds, or it is impossible when `c == 1`.
- [Minimum Operations to Make All Elements Equal to 1 (2654)](https://leetcode.com/problems/minimum-number-of-operations-to-make-all-array-elements-equal-to-1/): find the shortest window whose gcd is 1.
- [Minimum Swaps to Make Strings Equal (1247)](https://leetcode.com/problems/minimum-swaps-to-make-strings-equal/): count the two kinds of mismatch, pair them up.
- [Minimum Operations to Make Array Equal II (2541)](https://leetcode.com/problems/minimum-operations-to-make-array-equal-ii/): the moves are forced by divisibility and balance, so the count is arithmetic.

Listing candidates works when you can name them. The next pattern is for when you cannot name the answer but you can test any guess.

## 7. Guess the answer, then check it greedily

When the answer is a single number and "does value X work?" gets easier as X grows more generous, you do not compute the answer. You binary-search it, and a greedy pass answers each yes-or-no check. Most people file this under binary search, but the check inside is a greedy pass.

The family: minimize the largest something, or maximize the smallest something. Feasibility flips exactly once as you scan the candidate answers, so you can binary-search the boundary.

![Feasibility flips once, from no to yes; binary-search the boundary](assets/greedy-staff-interview-prep-go/greedy-12-answer-monotone.svg)

**Koko Eating Bananas** ([LeetCode 875](https://leetcode.com/problems/koko-eating-bananas/)). Piles `piles[i]`, a deadline of `h` hours. Each hour Koko picks one pile and eats up to `k` bananas from it; if the pile has fewer than `k`, she finishes it and waits out the hour. Find the smallest speed `k` that clears every pile within `h` hours.

Example: `piles = [3, 6, 7, 11]`, `h = 8` gives `4`.

A faster speed never needs more hours, so feasibility is monotone. Binary-search `k` between 1 and the largest pile. The check adds up `ceil(pile / k)` hours.

```go
func minEatingSpeed(piles []int, h int) int {
	hi := 0
	for _, p := range piles {
		hi = max(hi, p)
	}
	lo := 1
	for lo < hi {
		k := (lo + hi) / 2
		hours := 0
		for _, p := range piles {
			hours += (p + k - 1) / k // ceil(p / k)
		}
		if hours <= h {
			hi = k // k works, try slower
		} else {
			lo = k + 1 // too slow, speed up
		}
	}
	return lo
}
```

**Split Array Largest Sum** ([LeetCode 410](https://leetcode.com/problems/split-array-largest-sum/)). Split an array into `k` non-empty contiguous pieces so the largest piece-sum is as small as possible.

Example: `nums = [7, 2, 5, 10, 8]`, `k = 2` gives `18`. The split `[7,2,5]` and `[10,8]` has piece-sums 14 and 18.

Guess a cap on the piece-sum. The check greedily starts a new piece whenever adding the next element would break the cap, then counts pieces. If it needs `k` or fewer, the cap is feasible. Binary-search the cap between the largest single element and the full sum.

```go
func splitArray(nums []int, k int) int {
	lo, hi := 0, 0
	for _, v := range nums {
		lo = max(lo, v) // no piece can be smaller than the biggest element
		hi += v         // one piece holding everything
	}
	for lo < hi {
		cap := (lo + hi) / 2
		pieces, cur := 1, 0
		for _, v := range nums {
			if cur+v > cap {
				pieces++ // cut a new piece
				cur = 0
			}
			cur += v
		}
		if pieces <= k {
			hi = cap
		} else {
			lo = cap + 1
		}
	}
	return lo
}
```

Why plain greedy on the raw problem fails: without a target to test against, "make the largest piece small" has no local move that is obviously safe. Fixing the target turns it into a feasibility question, and feasibility has an easy greedy check. The binary search only works because feasibility is monotone, so always confirm that direction first.

Also in this bucket: [Capacity to Ship Packages Within D Days (1011)](https://leetcode.com/problems/capacity-to-ship-packages-within-d-days/), [Minimum Number of Days to Make m Bouquets (1482)](https://leetcode.com/problems/minimum-number-of-days-to-make-m-bouquets/), [Magnetic Force Between Two Balls (1552)](https://leetcode.com/problems/magnetic-force-between-two-balls/) (maximize the smallest gap), [Minimum Speed to Arrive on Time (1870)](https://leetcode.com/problems/minimum-speed-to-arrive-on-time/).

The last four patterns all reverse a commitment already made.

## 8. Build on a stack, pop when the input proves you wrong

Build the answer left to right on a stack. When a later element proves an earlier choice was a mistake, pop it. Instead of proving every commitment safe in advance, you keep commitments provisional and undo one the moment the evidence arrives.

The family: build the lexicographically smallest (or largest) sequence, where a smaller value in an earlier position beats any improvement further right.

**Remove K Digits** ([LeetCode 402](https://leetcode.com/problems/remove-k-digits/)). Given a number as a string, delete exactly `k` digits so the remaining number is as small as possible.

Example: `num = "1432219"`, `k = 3` gives `"1219"`.

Two numbers of equal length compare left to right, so lowering an earlier digit beats any later gain. When a smaller digit arrives, every larger digit sitting above it on the stack is a mistake, and you pop while the budget lasts.

```text
num = 1432219, k = 3
push 1                        stack: 1
push 4                        stack: 14
3 arrives: pop 4 (k=2)        stack: 13
2 arrives: pop 3 (k=1)        stack: 12
push 2                        stack: 122
1 arrives: pop 2 (k=0)        stack: 121
push 9                        stack: 1219   -> answer 1219
```

![A pop is a retracted commitment](assets/greedy-staff-interview-prep-go/greedy-07-pop-regret.svg)

```go
func removeKdigits(num string, k int) string {
	stack := make([]byte, 0, len(num))
	for i := 0; i < len(num); i++ {
		c := num[i]
		for k > 0 && len(stack) > 0 && stack[len(stack)-1] > c {
			stack = stack[:len(stack)-1] // a bigger digit earlier hurts more
			k--
		}
		stack = append(stack, c)
	}
	stack = stack[:len(stack)-k] // digits only rose: trim the ascending tail
	res := strings.TrimLeft(string(stack), "0")
	if res == "" {
		return "0"
	}
	return res
}
```

Two edges worth naming: if the digits only ever rise, nothing pops and the leftover budget trims the tail (the biggest digits, since the stack is ascending), and leading zeros get stripped once at the end.

**Remove Duplicate Letters** ([LeetCode 316](https://leetcode.com/problems/remove-duplicate-letters/)). Keep one of each distinct letter so the result is the smallest possible in alphabetical order.

Example: `s = "cbacdcbc"` gives `"acdb"`.

Same machine, different rule for popping. There is no budget. You may pop a letter only if it appears again later, because otherwise you would lose it from the answer entirely.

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
			continue // each letter appears once in the answer
		}
		for len(stack) > 0 && stack[len(stack)-1] > c && last[stack[len(stack)-1]-'a'] > i {
			top := stack[len(stack)-1]
			stack = stack[:len(stack)-1] // pop only what recurs later
			inStack[top-'a'] = false
		}
		stack = append(stack, c)
		inStack[c-'a'] = true
	}
	return string(stack)
}
```

Also in this bucket: [Lexicographically Smallest String After a Substring Operation (2734)](https://leetcode.com/problems/lexicographically-smallest-string-after-substring-operation/) (a lighter cousin: no stack, just decrement the first run of non-`a` letters), [Find the Most Competitive Subsequence (1673)](https://leetcode.com/problems/find-the-most-competitive-subsequence/).

The stack mechanics (who resolves whom, scan direction, tie handling) get their full treatment in `monotonic-stack-queue-recreated.md`. This section is only about why the pop is a safe greedy move.

A stack can only take back its most recent choice. The next patterns need to reach further back.

## 9. A pointer unlocks options, a heap picks the best

Sorting once up front has another weakness. When options unlock as you make progress, no single upfront sort can tell you the best currently available choice. Keep the live options in a heap and pop the best whenever you need one.

The family: the set of choices grows over time, and at each step you want the best choice among the ones available right now.

**IPO** ([LeetCode 502](https://leetcode.com/problems/ipo/)). You can do at most `k` projects. Project `i` needs `capital[i]` up front and pays `profits[i]`, which then adds to your capital. Starting with capital `w`, maximize your final capital.

Example: `k = 2`, `w = 0`, `profits = [1, 2, 3]`, `capital = [0, 1, 1]` gives `4`. Do project 0 for +1, then project 2 for +3.

Two structures share the work. A pointer sweeps the capital-sorted projects and decides what is unlocked. A max-heap over profits decides which unlocked project to take.

```go
import "container/heap"

type maxHeap []int

func (h maxHeap) Len() int           { return len(h) }
func (h maxHeap) Less(i, j int) bool { return h[i] > h[j] } // max on top
func (h maxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *maxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *maxHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}
```

```go
func findMaximizedCapital(k, w int, profits, capital []int) int {
	n := len(profits)
	order := make([]int, n)
	for i := range order {
		order[i] = i
	}
	sort.Slice(order, func(a, b int) bool { return capital[order[a]] < capital[order[b]] })

	affordable := &maxHeap{}
	j := 0
	for ; k > 0; k-- {
		for j < n && capital[order[j]] <= w {
			heap.Push(affordable, profits[order[j]]) // unlock what w can now fund
			j++
		}
		if affordable.Len() == 0 {
			break // nothing affordable; more rounds change nothing
		}
		w += heap.Pop(affordable).(int) // take the best; it may unlock more
	}
	return w
}
```

![A sweep unlocks options, a heap picks the best](assets/greedy-staff-interview-prep-go/greedy-08-sweep-feeds-heap.svg)

The proof is staying ahead, with capital as the number. Profits are non-negative, so taking the largest affordable profit leaves you with at least as much capital as any other choice would, and more capital unlocks a superset of future projects. Greedy's option set contains every alternative's option set at every round.

**Task Scheduler** ([LeetCode 621](https://leetcode.com/problems/task-scheduler/)). Same-type tasks must sit at least `n` apart in time; each task takes one unit. Find the least total time.

Example: `tasks = ["A","A","A","B","B","B"]`, `n = 2` gives `8`: `A B _ A B _ A B`.

The heap holds remaining counts. Each round, pop the most frequent tasks, run them, and hold them aside for `n` slots before they can return. Running the most frequent first is what keeps the idle gaps from piling up.

Also in this bucket: [Reorganize String (767)](https://leetcode.com/problems/reorganize-string/) (pop the two most frequent so no two neighbors match), [Single-Threaded CPU (1834)](https://leetcode.com/problems/single-threaded-cpu/) (a min-heap on duration among the tasks that have arrived).

## 10. Sort by value, then place at the latest free slot

When each job takes one time unit and must finish by a deadline, sort jobs by value and drop each one into the latest empty slot it can still make. Late placement keeps the early slots open for jobs with tighter deadlines.

The family: unit-time jobs, each with a deadline and a profit, one machine, and you want the most valuable feasible set.

**Job Sequencing Problem** ([GeeksforGeeks](https://www.geeksforgeeks.org/dsa/job-sequencing-problem/)). Each job has a deadline and a profit and takes one unit of time. Only one job runs per unit. Schedule a subset to maximize total profit; a job earns its profit only if it finishes on or before its deadline.

Example: jobs `(deadline, profit)` = `[(2,100), (1,19), (2,27), (1,25), (3,15)]` gives profit `142`, running the 100 and 27 (both deadline 2) and the 15 (deadline 3).

Sort by profit, richest first. For each job, walk backward from its deadline to the first free day and take it.

```go
type Job struct{ deadline, profit int }

func jobScheduling(jobs []Job) (count, profit int) {
	sort.Slice(jobs, func(i, j int) bool {
		return jobs[i].profit > jobs[j].profit // richest first
	})
	maxD := 0
	for _, j := range jobs {
		maxD = max(maxD, j.deadline)
	}
	day := make([]bool, maxD+1) // day[t] true once day t is taken
	for _, j := range jobs {
		for t := j.deadline; t >= 1; t-- { // latest free day at or before the deadline
			if !day[t] {
				day[t] = true
				count++
				profit += j.profit
				break
			}
		}
	}
	return
}
```

![Place each job on the latest free day it can still meet](assets/greedy-staff-interview-prep-go/greedy-14-latest-slot.svg)

Why latest-slot and not earliest: a rich job placed as late as it can go leaves every earlier day open for jobs that have nowhere else to run. The swap: if a best schedule runs a job earlier than needed and that blocks a job with a tight deadline, slide the loose job later and let the tight one in. On a scan of thousands of jobs, replace the backward walk with a union-find that jumps straight to the latest free day.

The weighted-interval cousin, where jobs have real durations and start times, is [Maximum Profit in Job Scheduling (1235)](https://leetcode.com/problems/maximum-profit-in-job-scheduling/), and it crosses over to DP. That crossing is the subject of the last section.

## 11. Take everything, then refund the worst

Fuse the last two ideas. Take greedily like section 8, but when a constraint finally breaks, take back the worst past choice instead of the most recent one. A max-heap of what you have taken makes the worst one reachable. This is the swap argument performed live: rather than prove the bad choice could be swapped out, you swap it out the instant it turns bad.

The family: keep as many items as you can under a running budget, where any past item can be refunded.

**Course Schedule III** ([LeetCode 630](https://leetcode.com/problems/course-schedule-iii/)). Each course is `[duration, lastDay]`. One timeline, one course at a time. Take as many courses as possible.

Example: `[[100,200],[200,1300],[1000,1250],[2000,3200]]` gives `3`.

Sort by deadline. Take every course optimistically. When the running time overshoots the current deadline, refund the longest course taken so far.

```go
func scheduleCourse(courses [][]int) int {
	sort.Slice(courses, func(i, j int) bool {
		return courses[i][1] < courses[j][1] // nearest deadline first
	})
	taken := &maxHeap{} // durations of courses currently taken
	time := 0
	for _, c := range courses {
		dur, deadline := c[0], c[1]
		time += dur
		heap.Push(taken, dur) // optimistic take
		if time > deadline {
			time -= heap.Pop(taken).(int) // refund the longest
		}
	}
	return taken.Len()
}
```

![Refund the longest past take when a deadline breaks](assets/greedy-staff-interview-prep-go/greedy-09-refund-heap.svg)

The invariant, after each course in deadline order: greedy holds the most courses possible from those seen so far, and among all ways to hold that many, the least total time. The refund keeps it true. If a course overflows its deadline, holding one more than greedy is impossible, since greedy's time was already minimal for its count. Something has to go, dropping any course costs one from the count, and dropping the longest frees the most time for what is left. The count never falls, because each step pushes one and pops at most one.

**Minimum Number of Refueling Stops** ([LeetCode 871](https://leetcode.com/problems/minimum-number-of-refueling-stops/)). Drive `target` miles starting with `startFuel`. Each station at position `p` gives `fuel` gallons. Fewest stops to arrive, or `-1`.

Example: `target = 100`, `startFuel = 10`, `stations = [[10,60],[20,30],[30,30],[60,40]]` gives `2`.

Same heap, pointed at deferred decisions. Drive past stations without stopping and bank each one's fuel in a max-heap. Only when the tank would run dry do you retroactively "stop" at the biggest banked station.

```go
func minRefuelStops(target, startFuel int, stations [][]int) int {
	passed := &maxHeap{} // fuel at stations already driven past
	fuel, stops, i := startFuel, 0, 0
	for fuel < target {
		for i < len(stations) && stations[i][0] <= fuel {
			heap.Push(passed, stations[i][1]) // bank it, decide later
			i++
		}
		if passed.Len() == 0 {
			return -1 // stuck with nothing banked
		}
		fuel += heap.Pop(passed).(int) // retro-stop at the biggest one
		stops++
	}
	return stops
}
```

Staying ahead, with fuel as the number: after `s` stops, greedy has the most fuel any `s`-stop plan could have, since each stop grabbed the largest bank and banking costs nothing. So if greedy needs another stop, everyone does.

Also in this bucket: [Furthest Building You Can Reach (1642)](https://leetcode.com/problems/furthest-building-you-can-reach/) (spend ladders on the biggest climbs, refund a ladder as bricks when you run out), [Maximum Performance of a Team (1383)](https://leetcode.com/problems/maximum-performance-of-a-team/).

## 12. Fuse the two smallest, over and over

A different job for the heap. Instead of picking the best available option, you repeatedly combine the two cheapest pieces into one and pay their combined size. This is Huffman's idea, and it shows up whenever the cost of a piece is paid again at every level above it.

The family: merge everything into one, each merge costs the combined size, and a small piece merged early gets charged into every later merge.

**Minimum Cost to Connect Sticks** ([LeetCode 1167](https://leetcode.com/problems/minimum-cost-to-connect-sticks/)). Combine two sticks of lengths `x` and `y` into one of length `x + y` at cost `x + y`. Repeat until a single stick remains. Minimize total cost.

Example: `sticks = [2, 4, 3]` gives `14`. Connect `2 + 3 = 5` (cost 5), then `5 + 4 = 9` (cost 9), total 14.

A min-heap gives you the two smallest each time. Pop two, pay their sum, push the sum back.

```go
type minHeap []int // same boilerplate as maxHeap, with Less flipped

func (h minHeap) Len() int           { return len(h) }
func (h minHeap) Less(i, j int) bool { return h[i] < h[j] } // min on top
func (h minHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *minHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *minHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}

func connectSticks(sticks []int) int {
	h := &minHeap{}
	*h = append(*h, sticks...)
	heap.Init(h)
	cost := 0
	for h.Len() > 1 {
		a := heap.Pop(h).(int)
		b := heap.Pop(h).(int)
		cost += a + b
		heap.Push(h, a+b)
	}
	return cost
}
```

![Always fuse the two smallest; the cost is every merge you make](assets/greedy-staff-interview-prep-go/greedy-13-merge-two-smallest.svg)

Why the two smallest: a stick's length is added again at every merge it sits inside, so the pieces you merge earliest get charged the most times. Keeping the smallest pieces for the early (deepest) merges gives them the largest multipliers, which is what you want. That is exactly how Huffman coding builds a prefix-free code: rarest symbols merge first and land deepest, so they get the longest codes.

Also in this bucket: [Last Stone Weight (1046)](https://leetcode.com/problems/last-stone-weight/) (a heap cousin that repeatedly smashes the two largest). Watch the boundary: [Minimum Cost to Merge Stones (1000)](https://leetcode.com/problems/minimum-cost-to-merge-stones/) looks identical but forces merges to be adjacent, which breaks the free choice of pairs and pushes it to DP.

## Where greedy lies: the DP boundary

Every pattern above worked because regret was either provably absent (a free swap existed) or cheap to service (one pop, one refund). The skill is spotting the shapes where neither holds before committing to a greedy.

Back to coins `{1, 3, 4}`, amount 6, and watch each escape hatch fail.

- The swap fails. The best answer `3 + 3` disagrees with greedy's first pick of 4, and no local edit of `3 + 3` toward "contains a 4" stays optimal. You would have to rebuild the whole answer.
- The refund fails. After taking the 4, no single pop puts you back on the `3 + 3` track. You would refund the 4 and re-plan the rest differently.
- Staying ahead fails. After one coin, greedy holds remainder 2 and a rival holds remainder 3, yet remainder 3 finishes in one more coin and remainder 2 needs two. "Smaller remainder" is not a number that decides the race.

When a locally worse choice is required for the globally best answer, you have to explore branches, and exploring branches with shared subproblems is DP.

```go
func coinChange(coins []int, amount int) int {
	const inf = 1 << 30
	dp := make([]int, amount+1) // dp[x] = fewest coins to make x
	for x := 1; x <= amount; x++ {
		dp[x] = inf
		for _, c := range coins {
			if c <= x && dp[x-c]+1 < dp[x] {
				dp[x] = dp[x-c] + 1 // try EVERY coin; commit to none
			}
		}
	}
	if dp[amount] >= inf {
		return -1
	}
	return dp[amount]
}
```

The failure smells, worth memorizing as a checklist:

| Smell | What it kills | Example |
|---|---|---|
| A locally worse choice is needed for the global best | no free swap exists | coins `{1,3,4}`, amount 6 |
| One pick changes the value of other picks | no number stays ahead | 0/1 knapsack |
| Restoring feasibility needs a rebuild, not one refund | regret is not one pop | partition equal subset sum |
| The ask is a count of ways, or all solutions | greedy yields one path, not a total | most counting problems |

The knapsack pair is the cleanest marker. Fractional knapsack is greedy: sort by value per unit weight, and when the last item does not fit, take a slice of it. The swap always balances, because any lower-density slice in a best answer can trade for an equal-weight slice of something denser. Delete the word "slice" and you have 0/1 knapsack: items go in whole or not at all, an equal-weight trade may not exist, and the problem crosses to DP.

![Slicing keeps the swap balanced; all-or-nothing breaks it](assets/greedy-staff-interview-prep-go/greedy-10-fractional-01.svg)

There is a name for the deep reason the swap ever works: a matroid. Loosely, if your problem has the property "whenever one valid selection is smaller than another, you can move some item from the larger into the smaller and stay valid," then the plain sort-and-take greedy is provably optimal, no case-by-case proof needed. Spanning trees have this property, which is why Kruskal's algorithm is greedy and correct. Add a second independent constraint and the property usually breaks, which is the same moment your swap stops balancing and you fall to DP. You will not derive matroid theory at a whiteboard, but naming it shows you know why the swap holds.

The practical habit: before you commit to a greedy in the room, spend thirty seconds attacking your own rule. Build a five-element input designed to make "best first" collide with a combination, the way `{1, 3, 4}` collides with 6. If the rule survives your best attack and you can state its swap, code it. If you find a counterexample, switch to DP.

Once a problem lands on the DP side, the machinery lives in `dynamic-programming.md` and `dynamic-programming-partition.md`.

## Decision summary

| The problem says | Reach for | The sentence you say |
|---|---|---|
| pick the best among fixed items | sort, then one pass | "any best answer that disagrees can swap toward my pick for free" |
| intervals must not clash | sort by end time | "earliest finish leaves the most room; the swap keeps the later picks legal" |
| two attributes pull opposite ways | design the comparator | "a neighbor pair in the other order never reads better" |
| the extremes bound the answer | two fingers at the ends | "the shorter side caps the value, so only moving it can help" |
| progress is one number (reach, fuel) | a running scalar | "after every step my number is at least any strategy's" |
| the answer is one of a few shapes | list the candidates | "the winner has to be one of these, so I compute them all" |
| minimize a max, or maximize a min | binary-search the answer | "feasibility flips once, and a greedy pass checks each guess" |
| build the smallest sequence | stack, pop when beaten | "a smaller value earlier beats anything later" |
| the best of a growing option set | sweep feeds a heap | "the best available take leaves a superset of options open" |
| unit jobs with deadlines and profit | sort by value, latest free slot | "late placement keeps early slots open for tighter jobs" |
| optimistic takes may overrun a budget | regret heap | "refund the worst take: it frees the most and costs one from the count" |
| merge all pieces into one | fuse the two smallest | "an early merge is charged again at every level above it" |
| a worse-now choice wins later | stop, use DP | "no free swap exists, so I have to explore branches" |

The thirty-second derivation, said out loud before any code:

1. Name the choice. "At each step I take ___."
2. Name the order. "Sorted by ___, or a heap on ___, because that makes the right choice the next one."
3. Name the proof. The swap sentence, or the number that stays ahead.
4. Attack it. Try a small adversarial input built to punish "best first." `{1, 3, 4}` against 6 is the template.

Every pattern here is bottlenecked by its ordering step: `O(n log n)` for a sort or a heap, `O(n)` when the order comes for free (a running scalar, a stack). That doubles as a recognition hint. When the constraints allow `n log n` but would blow up an `n * amount` or `n * W` table, the setter is pointing at a greedy exchange. Find the swap and the code follows.

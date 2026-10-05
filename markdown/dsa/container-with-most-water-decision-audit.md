# Decision Audit: Container With Most Water

Companion to: `two-pointers.md` (Container With Most Water), `pitfall-patterns.md` (P2, P8)

Every counterexample below was run against a brute-force `O(n²)` checker. Values are the smallest arrays that break each wrong choice.

**Problem ([LC 11 Container With Most Water](https://leetcode.com/problems/container-with-most-water/)):** pick two indexes `i < j` that maximise `min(h[i], h[j]) * (j - i)`.

```text
Input:  height = [1,8,6,2,5,4,8,3,7]
Output: 49
```

---

## 0. The Accepted Solution

```go
func maxArea(h []int) int {
	l, r, best := 0, len(h)-1, 0
	for l < r {
		best = max(best, min(h[l], h[r])*(r-l))
		if h[l] < h[r] {
			l++
		} else {
			r--
		}
	}
	return best
}
```

Argument: for the pair `(l, r)` with `h[l] <= h[r]`, every pair `(l, r')` with `r' < r` is narrower and capped by `h[l]` at best. So `l` has no better partner than `r`, and `l` can be dropped.

Each fork below is a place where a different line was plausible. Rows 1 and 2 are covered in section 1; row n from 3 on is covered in section n-1.

| # | Fork | Wrong choice | Smallest failing input | Right answer | Wrong answer |
|---|---|---|---|---|---|
| 1 | Which wall moves | the taller one | `[0,1,1]` | 1 | 0 |
| 2 | Which wall moves | always the left | `[1,1,0]` | 1 | 0 |
| 3 | Move both walls | `l++, r--` | `[0,1,1]` | 1 | 0 |
| 4 | Sort heights | pair the two tallest | `[1,1,1]` | 2 | 1 |
| 5 | Stop when area drops | early `break` | `[1,0,4,4]` | 4 | 3 |
| 6 | Area formula | `max(h[l],h[r])` | `[0,1]` | 0 | 1 |
| 7 | Loop bound | `l < r-1` | `[1,1]` | 1 | 0 |
| 8 | Start point | middle, expand outward | `[0,1,1]` | 1 | 0 |
| 9 | Tie on equal walls | move both, or always one side | none up to `n = 6` | safe | safe |
| 10 | Negative heights | same pointers | `[-2,-3,-2,-2]` | -2 | -3 |

---

## 1. Which Wall Moves

Starting width is the largest it will ever be. Each move shrinks the width by 1, so a later pair can win only by raising the shorter wall.

The shorter wall caps the area of every pair it belongs to. Moving the taller wall keeps that cap and loses width, so every pair it can reach is worse than the pair just measured. Moving the shorter wall is the only move that can raise the cap.

On the sample, the wrong rule "move the taller wall" measures:

```text
(0,8)=8  (0,7)=7  (0,6)=6  (0,5)=5  (0,4)=4  (0,3)=3  (0,2)=2  (0,1)=1
```

`h[0] = 1` is the shorter wall in every pair, so it caps every area while the width falls. The run ends with `8`; the answer is `49`.

> [!WARNING]
> The wrong rule passes inputs whose best pair is the two end walls, such as `[1,1]` and `[5,1,1,5]`. Test with the best pair in the interior.

Always moving the left pointer (fork 2) never moves `r`, so it only measures pairs that include the last wall. On `[10,1,2,1]` it returns 3; the best pair `(0,2)` gives `min(10,2)*2 = 4`.

---

## 2. Move Both Pointers

Moving both walls skips `(l+1, r)` and `(l, r-1)`. The argument only discards the shorter wall, so the other wall may still form the best pair with a closer partner.

`[0,1,1]`: the first pair `(0,2)` has area 0. The shorter wall is `h[0] = 0`. Moving both gives `l = 1, r = 1`, the loop ends, and pair `(1,2) = 1` is never measured. Answer 0, correct 1. The right rule moves only `l` and then measures `(1,2)`.

---

## 3. Sort By Height

Sorting is allowed when the objective depends on the order of one field. Here the width is the index distance, and sorting throws indexes away.

```text
h = [1,1,1]:  pair the two tallest after sorting -> (0,1) or (1,2), width 1, area 1
              true best is (0,2): min(1,1)*2 = 2
```

The two tallest walls can be adjacent while two shorter walls far apart hold more water: `[15, 1×18, 15, 100, 100]` has best area 330 (`15 × 22`, walls at index 0 and 22), and pairing the two tallest gives 100.

This is pitfall P2 in `pitfall-patterns.md`.

---

## 4. Stop When The Area Drops

Along the walk the area is not monotonic. On the sample:

```text
pair   (0,8) (1,8) (1,7) (1,6) (1,5) (1,4) (1,3) (1,2)
area      8    49    18    40    16    15     4     6
```

It rises to 49, falls to 18, rises to 40. A rule such as "break when the new area is smaller than the best" is unsafe because the width shrinks by 1 each step while the cap may jump up on a later step.

`[1,0,4,4]`: areas are `(0,3)=3`, `(1,3)=0`. The break fires at 0, the pair `(2,3)=4` is never measured, answer 3, correct 4.

The step variable (width) is monotonic. The answer is not. This is pitfall P4.

---

## 5. Area Uses `min`, Not `max`

Water spills over the shorter wall. Using `max(h[l], h[r])` over-reports every pair. On the sample it returns 56 instead of 49.

`[0,1]`: true area `min(0,1)*1 = 0`. With `max` the code returns 1.

---

## 6. Loop Bound `l < r-1`

Pairs need two distinct indexes, so `l < r` is the right bound. Writing `l < r-1` drops the final adjacent pair.

`[1,1]`: only pair is `(0,1)`, area 1. With `l < r-1` the loop body never runs and the function returns the initial `best = 0`.

---

## 7. Start In The Middle

Starting at the middle and expanding outward has no dominance argument. Width grows with each move, so a measured pair is not dominated by the pairs the walk skips, and the walk ends once one side runs out of walls.

`[0,1,1]`: it measures `(0,1) = 0`, moves `l` to -1, and stops. Pair `(1,2) = 1` is never measured. Answer 0, correct 1.

---

## 8. Ties: Equal Walls

When `h[l] == h[r]`, either wall can move. Reason: with equal heights, both `l` and `r` are capped by the same value, so every pair they could still form with a closer partner is dominated by the pair just measured, and dropping either one is safe. Dropping both is also safe, because a better pair must use a wall taller than the current cap on each side.

Verified against brute force: always moving `l` on ties, always moving `r` on ties, and moving both on ties all match for every array of length 2 to 6 with values 0 to 4.

Compare with 3Sum, where a tie (a repeated value) needs an explicit skip to avoid duplicate triples. A tie is free here because only the best area is returned, not the pairs.

---

## 9. Negative Heights

The constraints are `0 <= h[i]`. The dominance argument says a shorter wall caps the area and a smaller width loses area. With negative heights a larger width makes the area more negative, so the direction of the argument flips.

`[-2,-3,-2,-2]`: the best pair is `(2,3)` with area `-2`. The walk measures `(0,3) = -6`, `(0,2) = -4`, `(0,1) = -3` and never reaches `(2,3)`, so it returns `-3` (with `best` initialised to negative infinity; with `best := 0` it returns 0).

If a variant allows negative heights, the pointer argument no longer holds. Check the constraints before reusing the template.

The same applies to `best := 0`: it is a valid identity only when every area is at least 0.

---

## 10. Checklist

```text
1. Which wall moves: can I state why the other wall cannot be part of a better pair?
2. Does the move skip any pair whose wall was not covered by that argument?
3. Does sorting or reordering erase the index that defines the width?
4. Am I treating a monotonic step (width) as a monotonic answer (area)?
5. Is the area built from the lower wall?
6. Loop bound: does it still measure the last adjacent pair?
7. Tie: does either choice change which pairs remain? Here no.
8. Do the constraints keep heights non-negative?
```

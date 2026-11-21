# DSA Agent Instructions

These instructions apply to DSA notes and problem-set tutorials under `markdown/dsa/`.

## Bottom-Up Tutorial Style

- Write DSA problem sets from the algorithmic invariant upward, not as a top-down list of scraped problem statements and solutions.
- Start by explaining what the data structure or state is holding, what invariant it preserves, and what each mutation proves.
- Introduce named problems as natural consequences of changing one variation at a time.
- Keep each variant anchored by a concise problem statement, but do not let the problem statement drive the tutorial.
- For every variation, explicitly state the problem shape being created, what is being tweaked, and why the chosen invariant works instead of the opposite invariant.
- All variations should include small diagrams.
- Write intuition as continuous prose. Open with the insight, then walk a small input by hand. Introduce each state variable or operation when the walkthrough needs it; a recursion trace alone does not replace this explanation.
- The preferred teaching flow is:

```text
invariant -> variation -> why this variation creates the problem -> implementation
```

## Variation-First Framing

When covering a DSA pattern, explicitly vary one meaningful dimension at a time. Choose dimensions that belong to the pattern being taught, such as:

- data structure invariant
- state definition
- scan direction or traversal order
- boundary condition
- transition rule
- equality or tie-breaking policy
- offline vs online processing
- fixed range vs sliding range
- exact answer vs contribution counting
- recursion vs iteration
- top-down vs bottom-up dynamic programming
- graph traversal order
- shortest-path relaxation rule
- greedy choice and exchange argument
- partitioning, merging, or ordering rule

Show how each named problem falls out of those variations. The examples should demonstrate how the algorithm changes, not merely that the problem statement is different.

For monotonic stack and queue, the dimensions happen to be increasing vs decreasing, next vs previous boundary, strict vs non-strict equality, stack vs deque, fixed array vs stream, and value vs distance vs width vs contribution:

```text
decreasing stack -> waits for next greater -> Next Greater / Daily Temperatures
increasing stack -> waits for next smaller -> Histogram boundaries
reverse boundary idea -> waits for taller walls -> Trapping Rain Water
indexes expire -> stack becomes deque -> Sliding Window Maximum
```

For dynamic programming, the dimensions may instead be state shape, recurrence direction, base cases, compression, and reconstruction. For graphs, they may be traversal order, edge weights, relaxation rule, visited semantics, and cycle handling.

## DSA Implementation Details

- For problem-set code, put a concise problem statement immediately before each implementation.
- For in-section code segments, state the local problem or transition rule that the snippet implements before showing the code.
- Store indexes by default in array problems, and explain when values or compressed entries are sufficient.
- Call out subtle choices explicitly: comparator strictness, duplicate ownership, sentinels, width formulas, expiry checks, and amortized analysis.
- Keep all code in the note. Do not create a lab under `labs/` for a DSA note; labs follow the LLD workflow. When a note builds one implementation across several sections (a data structure such as a B+ tree), add a section with the complete code in one block, plus a test block if the note tests it, so the reader can copy both and run `go test`.

---

The sections below come from later reviews of finished notes. Where they are more
specific than the sections above, follow them.

## Series Shape: Concepts Before Problems

A note or series that covers one technique opens with its base ideas, as part
of the normal reading flow, not as a separate preface page:

1. The base skeleton(s) and what each one gives you (for graphs: the shared
   walk, the DFS skeleton with its current path and finish moment, the BFS
   skeleton and why its distances are shortest).
2. When to use which, and why one fails where the other works, with a
   counterexample figure (for graphs: why DFS does not find shortest paths).
3. A choosing table, then a map of every later algorithm placed under the
   skeleton it changes, with what goes wrong without the change. This map is the
   one allowed "table of contents" table, because each row states a real failure.

Problems come after that, as applications. Each later section opens with the
failure of the previous tool (brute-force cost, a counterexample), so the reader
sees why the new idea exists. The start page of a series stays a short reading
order.

## Note Openers

A note opens directly with its first section. Between the title and the first
`##` heading, keep only what later code needs (a helper, a constant, a type)
and, in a decision audit, the problem it audits. No opening paragraph. Leave out `Audience`, `Language` and `Goal` lines, section
guides ("Sections 1 to 6 cover..."), reading-order tables, `a -> b -> c` flow
blocks, source lists, and series breadcrumbs: the reader's library rail already
shows the order and the sections. Put recall tables (a decision audit's choice
map, a practice list) at the end of the note. A decision audit keeps its
`Companion to:` line, because the reader uses its first path to list the audit
under that note.

## Layered Sections

Build a tutorial in layers. Each section changes exactly one thing from the
section before it.

- Open the section with the problem statement, then a `**What we tweak:**` line.
  The line says what the earlier section's code did (name the section, one
  clause), what changes, and what that gets you for this problem. Then show the
  change as a small ```` ```diff ```` block of the earlier and new lines.
  Example: "Section 3's `hammingWeight` loop cleared one bit per pass; here the
  condition changes from `>= target` to `> target`, so the search stops one past
  the last copy."
- Use "What we tweak" only when the code really is a diff of earlier code (the
  same loop with a changed step, condition or operand, or an earlier function
  reused). A section that starts a new problem family or idea opens directly
  with prose instead; move any definition the line carried into that prose.
- Do not force a diff when the problem changes conceptually. Explain the new
  state, invariant, or boundary behavior first.
- Reserve a numbered "Variation" for something that opens a new family of
  problems. A pure symmetry (scan the other way, flip greater to smaller) is a
  short bridge, not a variation. Fold one-operator knobs into the definition and
  mention them once.
- Think like a strong DSA engineer: push back when a proposed structure is off,
  and explain why.

## The Shape of One Section

1. The problem, with link and sample (see Problem Statements below).
2. `**What we tweak:**` with its diff block, when the layering is real.
3. The intuition, as flowing prose anchored in the by-hand process (root
   `AGENTS.md`, Interview Tutorial Pattern).
4. The code.
5. A trace of the smallest case by hand (two or three elements), only when the
   section introduces a new mechanism: a loop shape, a rounding rule, a pointer
   convention. This is what makes an off-by-one visible.
6. What breaks if you get the new piece wrong, as a `[!WARNING]` or
   `[!CAUTION]` alert when the consequence is real.

Checklist before a section is done:

- [ ] New mechanisms get a small concrete trace; established ones do not repeat it.
- [ ] If several templates could apply, the note says so, and says where one cannot.

## Pattern Sections (DP and Similar)

In an interview the reader needs five things fast: the state shape, the
recurrence, the fill order, where the answer is, and the trigger that tells them
to use the pattern. Every pattern section follows this order:

1. The problem statement.
2. A router line: "When I see X, I choose Y state."
3. A fixed five-answer block: what the state (for example `mask`) represents,
   what `dp[...]` means, what move changes the state, the recurrence, and where
   the answer is.
4. The code.
5. A short "why it works".

Rules:

- Put the canonical pattern first (plain `dp[mask]` assignment before
  multi-mask problems).
- The headline problem must match the code shown. No generic skeleton under a
  specific problem title.
- Put a recognition gate (when to use it, when not to, with the constraints)
  early, and end the note with a one-page recall sheet of templates and traps.
- Build the story from the linked problem's own surface (its arrays, its
  operation), not from an imported framing. A classic framing (workers and tasks)
  may appear only as a closing note.
- For DP, follow a developer's path: the greedy attempt fails on the running
  example, then brute force with honest small-n math, then the redundancy, then
  the collapsed state. Name the constraint (for example `n <= 14`) as the
  setter's hint.
- For overlapping subproblems, draw the whole small-n brute-force tree with
  equal states in the same colour and the dp fix written on the figure. When
  repeated states seem to give different totals, answer with arithmetic in the
  figure (split each total into past plus future, and show the future is the
  same per colour), and justify why the future depends only on the state.

## Problem Statements

Every problem has a link and a sample:

```markdown
**Problem ([LC 1 Two Sum](https://leetcode.com/problems/two-sum/)):** ...
```

followed right away by a sample block:

```text
Input:  nums = [2,7,11,15], target = 9
Output: [0,1]
```

- Use LeetCode's own example, usually Example 1. Add a short aside in
  parentheses when it helps, for example `(342 + 465 = 807)`.
- For design problems (LRU Cache, Design HashMap), write the call sequence:
  `Get(1)    → 1`.
- Do not repeat the example inline in the problem sentence.
- A problem mentioned only in one line inside an alert gets an inline example:
  `` `[1,3,4,2,2]` gives `2` ``.
- Notes that use the blockquote form `> **Problem statement.** *[Title](url).*`
  keep it, with the sample block right after.
- Add a second example when the figure needs one (a tie case, a two-node tree).
  Extra figure values that are not LeetCode samples go in the same block.

## DSA Figures That Worked

Follow the root diagram rules. These choices worked for specific topics:

### Worked-Example Diagrams

- Draw the mechanism with one worked example using the problem's sample input and answer. The figure should let the reader re-derive the algorithm, not merely decorate the note.
- Prefer visible state changes: a trace table, timeline, or before/during/after frames.
- If a note gives a sample, the figure uses the same values. Redraw an old figure rather than changing the sample to match it.
- Use the reference set at `markdown/dsa/assets/union-find-disjoint-set/` for the established visual language.
- For a landscape teaching figure, use a 1200px-wide white or transparent canvas with no card fill. Numbered headings use `#44403c`, 17px, weight 600; subtitles use `#78716c`, 12px. Use `#d6d3d1` rules between columns and a `#a8a29e` 2px rounded stroke for a single panel.
- Use terracotta `#c96f4a` with `#9a4d30` stroke for the subject, pick, or answer; sage `#6f8c75` with `#506b56` stroke for kept or accepted state; taupe `#78716c` for evicted or stale state; white with a taupe stroke for neutral state; and dashed `#a8a29e` for waiting or absent state. Keep text ink or taupe, except `#9a4d30` bold for result lines.
- In traces, use small terracotta triangles for read, left, right, and mid pointers; use sage triangles for write, low, and trail pointers. Keep row pitch at about 78px or more when labels appear above and below a row. In trees, put per-node labels on the outer side of a node, not below it where edges run.

- Nested brackets (stack problems such as LC 856 and LC 1190): draw nested
  boxes with the rule "only `(` opens a box; a letter opens nothing". Do not use
  a node-and-link tree, because adjacency then looks like nesting. Pair it with
  a real-time stack trace: one column per scanned character, the stack drawn as
  cells that grow upward, a sentinel root on a dashed floor. Keep the traces of
  related problems visually parallel.
- Two pointers: picture the model, not the code. Two Sum II as a pair grid where
  each compare removes a row or a column; Trapping Rain Water as left-max and
  right-max level lines; Floyd's cycle as the graph plus the `L = nC − k` walk.
- Trees: badges show the value returned up, terracotta marks the answer path,
  dashed nodes were never visited. Put badges above-left for left children and
  above-right for right children so they miss the edges.
- Sliding window: a window bar over the sample array with state chips beside it;
  for counting problems, a start-by-end triangle grid coloured by which cells
  the algorithm counts.
- Run the note's own Go code on the sample before you draw it.

## Pitfall Catalog

`pitfall-patterns.md` collects the shapes of wrong turns that recur across
solved problems.

- Take an entry from a decision audit, after its counterexample has been run.
  Do not write a pattern in the abstract.
- Add a new `P#` only when the shape has shown up in at least two problems, or
  is clearly general enough that it will. A mistake specific to one problem
  stays in that problem's audit.
- Match on shape, not surface: "sorting by the wrong field" and "picking the
  wrong greedy key" are one entry even when one is about intervals and the
  other about coins. A match adds a line to that entry's "Seen in" list.
- Keep each entry short, in this form:

```text
### P# — Name
**The instinct:** what a reasonable candidate reaches for, and why it feels right.
**Why it fails:** the mechanism, not just "it's wrong."
**Seen in:** problem — one-line description of the concrete counterexample.
**The tell:** the question that catches this before you commit to code.
```

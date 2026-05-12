# DSA Agent Instructions

These instructions apply to DSA notes and problem-set tutorials under `markdown/dsa/`.

## Bottom-Up Tutorial Style

- Write DSA problem sets from the algorithmic invariant upward, not as a top-down list of scraped problem statements and solutions.
- Start by explaining what the data structure or state is holding, what invariant it preserves, and what each mutation proves.
- Introduce named problems as natural consequences of changing one variation at a time.
- Keep each variant anchored by a concise problem statement, but do not let the problem statement drive the tutorial.
- For every variation, explicitly state the problem shape being created, what is being tweaked, and why the chosen invariant works instead of the opposite invariant.
- All variations should include small diagrams.
- When a variation includes a diagram, place it near the intuition it explains and make sure the surrounding text names the intent of the SVG.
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

## Visual Standard

- Prefer clean minimal SVGs when they reduce cognitive load.
- SVGs should explain intent: invariants, pending candidates, previous/next boundaries, pop waves, window expiry, contribution regions, and state transitions.
- Avoid decorative diagrams that look polished but do not clarify the algorithm.

## Implementation Standard

- Use implementation details only after the mental model is clear.
- Prefer Go for code examples unless the user asks otherwise.
- For problem-set code, put a concise problem statement immediately before each implementation.
- For in-section code segments, state the local problem or transition rule that the snippet implements before showing the code.
- Store indexes by default in array problems, and explain when values or compressed entries are sufficient.
- Call out subtle choices explicitly: comparator strictness, duplicate ownership, sentinels, width formulas, expiry checks, and amortized analysis.

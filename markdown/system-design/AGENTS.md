# System Design Note Instructions

These instructions apply to HLD notes and the staff system design curriculum under
`markdown/system-design/`. They add to the root `AGENTS.md` and take precedence
where they are more specific.

## Staff-Level HLD Pattern

- Separate the system-specific HLD from dependency deep dives. For example, keep a rate limiter HLD focused on rate limiting and extract Redis internals into a separate Redis HLD.
- Explain not only what component is used, but how it satisfies non-functional requirements such as latency, availability, consistency, durability, scaling, memory, and operability.
- When introducing terms such as descriptor, slot, quorum, shard, key shape, lease, or partition, immediately give a definition, example, why it exists, and how it maps to implementation.
- Distinguish logical concepts from physical storage, such as rule vs descriptor vs Redis key, cluster membership vs failover quorum, slot ownership vs replication, and cache vs source of truth.
- Make tradeoffs explicit. Staff-level answers should name what is approximate, what is exact, what can fail open, and what must fail closed.
- Add "what this does not solve" sections for major mechanisms such as Redis Cluster, replication, local limiting, leases, or sharding.
- Treat production failure modes as first-class content, not an afterthought.
- Include organization or engineering-blog lessons only when they teach reusable design patterns, not as trivia.

## Staff System Design Curriculum

Use `12-curriculum/01-adr.md` as the source of truth for the learning DAG and curriculum decisions.

- Keep notes in the numbered group folders listed in the ADR file layout: `01-request-path/` to `09-specialized-structures/` for foundations, `10-problems/` for design problems (B-nodes), `11-drills/`, and `12-curriculum/`.
- Put a new foundation in the group for the part of a system it covers, not by F-node number. Give it the next two-digit prefix in that folder, or a lower one when other notes there depend on it.
- Keep note-scoped assets in the note's folder, for example `04-storage/assets/<note-name>/`.
- When you add, move, or rename a note, update the table in `index.md`.
- Do not create a `calibration/` folder.
- Link external engineering posts, papers, talks, and blogs inline from the relevant note instead of managing a separate calibration track.
- Learn foundations to interview-ready depth first, then study problems by dominant invariant.
- Create topic notes one node at a time; do not create empty notes for every DAG node upfront.
- Use `12-curriculum/02-rubric.md` for exit criteria, drill standards, and staff signals.
- Every design-problem note should include the 13 writing beats from the ADR and the S1-S5 staff signals from the rubric.
- Treat drills as gates. If a drill fails, update the prerequisite foundation or problem notes before moving forward.

## Foundation Note Shape

Every note in `01-` to `09-` uses these sections in this order. Omit a section only when it has nothing to say, and then say so in one line. `08-async/01-messaging-and-streams.md` is the reference note.

1. Interview Positioning: the questions this note answers, as a bare list.
2. The Problem: the limit a simpler design hits, with numbers (a rate, a latency, a failure).
3. Alternatives: each simpler approach and the specific reason it falls short.
4. The Mechanism: built in steps. Each step fixes a limit of the step before it. Figures go here.
5. Logical vs Physical: how the concept is stored or implemented (files, keys, messages, processes).
6. Variants and Settings: a trade-off table of the options and knobs that matter.
7. Failure Modes: each failure, its cause, and the metric or alert that catches it.
8. What This Does Not Solve: limits of the mechanism, and which choices fail open or fail closed.
9. Numbers: capacity math and the constants worth remembering.
10. Interview Use: when to introduce it, a short spoken frame, and common prompts that need it.
11. Quick Reference: tables and code blocks for review the night before.
12. Related Notes.

Rules for the shape:

- Headings are numbered `## 1.`, `## 2.`; no `1.5`, `Beat`, or unnumbered top-level sections. Sub-sections use `###` without numbers.
- The H1 is the plain name of the topic ("Replication", "Index Design"), with no subtitle.
- Keep a note under about 1,200 lines. Split a longer note by mechanism and link the parts.
- Put a worked progression (one node to many, one city to global) inside section 4, not as a separate walkthrough section.
- A "design X" walkthrough that applies many foundations belongs in `10-problems/`, not here.

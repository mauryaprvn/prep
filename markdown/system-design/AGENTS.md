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

Use `adr.md` as the source of truth for the learning DAG and curriculum decisions.

- Keep curriculum notes organized under `foundations/`, `buckets/`, and `drills/`.
- Keep note-scoped assets inside the matching area, for example `foundations/assets/<note-name>/` or `buckets/assets/<note-name>/`.
- Do not create a `calibration/` folder.
- Link external engineering posts, papers, talks, and blogs inline from the relevant foundation, bucket, or drill note instead of managing a separate calibration track.
- Learn foundations to interview-ready depth first, then study buckets by dominant invariant.
- Create topic notes one node at a time; do not create empty notes for every DAG node upfront.
- Use `rubric.md` for exit criteria, drill standards, and staff signals.
- Every bucket note should include the 13 writing beats from the ADR and the S1-S5 staff signals from the rubric.
- Treat drills as gates. If a drill fails, update the prerequisite foundation or bucket notes before moving forward.

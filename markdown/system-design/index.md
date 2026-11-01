# System Design

Read the groups in order. Each group depends only on the ones above it. Node IDs (F1, B3, D2) come from the [curriculum decision record](12-curriculum/01-adr.md).

| # | Group | Nodes | Notes |
|---|---|---|---|
| 1 | Request path | F4, F17 | [Connections, HTTP, and RPC](01-request-path/01-connections-http-and-rpc.md), [Single-Threaded Servers](01-request-path/02-single-threaded-servers.md), [WebSockets and SSE](01-request-path/03-websockets-and-sse.md). Load balancing and API gateways (F17): not written yet. |
| 2 | Identity and access | F4 | [Public-Key Cryptography](02-identity-and-access/01-public-key-cryptography.md), [Certificates and TLS](02-identity-and-access/02-certificates-and-tls.md), [API Keys and Request Signing](02-identity-and-access/03-api-keys-and-request-signing.md), [Sessions and JWTs](02-identity-and-access/04-sessions-and-jwts.md), [OAuth, OIDC, and SAML](02-identity-and-access/05-oauth-oidc-and-saml.md), [SSO in Production](02-identity-and-access/06-sso-in-production.md), [Pre-Signed URLs](02-identity-and-access/07-presigned-urls.md), [OCI Request Signing](02-identity-and-access/08-oci-go-sdk-request-signing.md) |
| 3 | Data modeling | F1, F2 | [Data Modeling and Key Design](03-data-modeling/01-data-modeling-and-key-design.md), [Normalization](03-data-modeling/02-normalization-and-denormalization.md), [Index Design](03-data-modeling/03-index-design.md), [SQL Queries](03-data-modeling/04-sql-queries.md), [REST API Design](03-data-modeling/05-rest-api-design.md) |
| 4 | Storage | F3, F5 | [Storage Families](04-storage/01-storage-families.md), [Database Storage Engines](04-storage/02-database-storage-engines.md), [LSM Trees](04-storage/03-lsm-trees.md), [Redis Internals](04-storage/04-redis-internals.md), [Redis as a Distributed System](04-storage/05-redis-as-a-distributed-system.md) |
| 5 | Scaling data | F6 | [Replication](05-scaling-data/01-replication.md), [Partitioning and Sharding](05-scaling-data/02-partitioning-and-sharding.md), [Multi-Region and DR](05-scaling-data/03-multi-region-and-disaster-recovery.md). Unique ID generation (F18): not written yet. |
| 6 | Consistency | F7, F16 | [Isolation and MVCC](06-consistency/01-transaction-isolation-and-mvcc.md), [Concurrency Control](06-consistency/02-concurrency-control.md), [Distributed Transactions](06-consistency/03-distributed-transactions.md), [Idempotency Tokens](06-consistency/04-idempotency-tokens.md), [Consensus, Leases, and Fencing](06-consistency/05-consensus-leases-and-fencing.md), [Idempotency Across External Effects](06-consistency/06-idempotency-for-external-effects.md) |
| 7 | Read path | F8 | [Caching and Read Scaling](07-read-path/01-caching-and-read-scaling.md) |
| 8 | Async messaging | F9, F19, F10 | [Messaging and Streams](08-async/01-messaging-and-streams.md), [Stream Processing](08-async/02-stream-processing.md), [Derived Data: Failure Modes and Repair](08-async/03-derived-data-failure-modes.md) |
| 9 | Specialized data structures | F11 to F15 | [Bloom Filters](09-specialized-structures/01-bloom-filters.md), [Geospatial Indexing](09-specialized-structures/02-geospatial-indexing.md), [Inverted Index](09-specialized-structures/03-inverted-index.md), [CRDTs and OT](09-specialized-structures/04-crdts-and-operational-transformation.md). HyperLogLog, Count-Min, Merkle trees: not written yet. |
| 10 | Design problems | B1 to B16 | [Overview](10-problems/00-overview.md): each "design X" problem, grouped by the invariant that dominates it |
| 11 | Drills | D0 to D18 | [Drills](11-drills/00-overview.md): timed practice that gates moving on |
| 12 | Curriculum | | [Decision record](12-curriculum/01-adr.md), [Rubric](12-curriculum/02-rubric.md), [Prompt Index](12-curriculum/03-prompt-index.md) |

To route a "design X" prompt to the problem that covers it, use the [Prompt Index](12-curriculum/03-prompt-index.md).

AI system primitives (prompt cache, evals, agent loops) live in [AI Foundations](../ai/ai-foundations/index.md).

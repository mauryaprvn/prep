# Foundations

Foundation notes are created one node at a time. Existing notes are linked beside the DAG nodes they best support.

## Core Foundations

- [F1] Data contracts - [Data Modeling and Key Design](data-modeling-and-key-design.md), [Normalization And Denormalization](normalization-and-denormalization.md), [Designing A New REST Service](api-service-design-tutorial.md)
- [F2] Key and index design - depends: F1 - [Index Design](index-design.md), [Data Modeling and Key Design](data-modeling-and-key-design.md), [Normalization And Denormalization](normalization-and-denormalization.md)
- [F3] Storage families - depends: F1 - [Storage Families](storage-families.md), [Database Storage Engines](database-storage-engines.md), [Redis As A Distributed System HLD](redis-distributed-systems-hld.md), [Object Storage HLD (S3 / OCI)](../object-storage-hld.md)
- [F4] Networking and connection patterns - [Single-Threaded Servers](single-threaded-servers-staff-interview.md), [Public-Key Cryptography, API Keys, Sessions, JWTs, And SSO](public-key-cryptography-api-keys-session-auth.md), [Pre-Signed URLs And Pre-Authenticated Requests](presigned-urls-and-pre-authenticated-requests.md)
- [F5] Storage internals - depends: F2, F3 - [Database Storage Engines](database-storage-engines.md), [Object Storage HLD (S3 / OCI)](../object-storage-hld.md)
- [F6] Replication and partitioning - depends: F2, F3 - [Replication From First Principles](replication-from-first-principles.md), [Partitioning and Sharding](partitioning-and-sharding.md), [Redis As A Distributed System HLD](redis-distributed-systems-hld.md), [Multi-Region Design and Disaster Recovery](multi-region-and-disaster-recovery.md)
- [F7] Consistency and transactions - depends: F6 - [Distributed Transactions](distributed-transactions.md), [Transaction Isolation and MVCC](../transaction-isolation-and-mvcc.md), [Multi-Region Design and Disaster Recovery](multi-region-and-disaster-recovery.md)
- [F8] Caching and CDNs - depends: F1, F3 - [Caching and Read Scaling](caching-and-read-scaling-hld.md)
- [F9] Messaging and streams - depends: F1
- [F10] Reliability patterns - depends: F7, F9 - [Multi-Region Design and Disaster Recovery](multi-region-and-disaster-recovery.md), [Failure Modes And Repair Playbook](failure-modes-and-repair-playbook.md)

## Specialized Foundations

- [F11] Bloom / HLL / Count-Min - depends: F1
- [F12] Inverted index and trie - depends: F1, F2
- [F13] Geohash / quadtree / S2 / H3 - depends: F2
- [F14] CRDT / OT - depends: F7, F9 - [CRDTs and Operational Transformation](crdts-and-operational-transformation.md)
- [F15] Merkle tree - depends: F6
- [F16] Consensus, leases, fencing - depends: F6, F7

## Note Policy

Do not create all foundation notes upfront. Create each note when it becomes the active study node.

# Foundations

Foundation notes are created one node at a time. This index is the current DAG placeholder list.

## Core Foundations

- [F1] Data contracts
- [F2] Key and index design - depends: F1
- [F3] Storage families - depends: F1
- [F4] Networking and connection patterns
- [F5] Storage internals - depends: F2, F3
- [F6] Replication and partitioning - depends: F2, F3
- [F7] Consistency and transactions - depends: F6
- [F8] Caching and CDNs - depends: F1, F3
- [F9] Messaging and streams - depends: F1
- [F10] Reliability patterns - depends: F7, F9

## Specialized Foundations

- [F11] Bloom / HLL / Count-Min - depends: F1
- [F12] Inverted index and trie - depends: F1, F2
- [F13] Geohash / quadtree / S2 / H3 - depends: F2
- [F14] CRDT / OT - depends: F7, F9
- [F15] Merkle tree - depends: F6
- [F16] Consensus, leases, fencing - depends: F6, F7

## Note Policy

Do not create all foundation notes upfront. Create each note when it becomes the active study node.

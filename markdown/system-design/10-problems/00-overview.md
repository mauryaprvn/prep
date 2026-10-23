# Overview

Buckets are organized by dominant invariant, not by product category or favorite technology.

Each bucket note must use the 13 writing beats from [../adr.md](../12-curriculum/01-adr.md) and include the staff signals from [../rubric.md](../12-curriculum/02-rubric.md).

> **Have a product prompt in hand?** See the [Prompt Index](../12-curriculum/03-prompt-index.md) - it routes "design Twitter / Uber / Dropbox" to the bucket that owns that invariant, aggregating every bucket's Canonical Prompts (Beat 12) into one reverse lookup.

## Bucket List

- [B1] Read-heavy feeds - depends: F1, F2, F6, F8, F9 - [Read-Heavy Feeds HLD](02-read-heavy-feeds.md)
- [B2] Realtime messaging / presence - depends: F4, F9, F10 - [Realtime Messaging & Presence HLD](03-realtime-messaging.md)
- [B3] Geo-spatial / proximity - depends: F2, F9, F13 - [Ride Matching HLD](04-ride-matching.md)
- [B4] Media storage / streaming - depends: F3, F4, F8, F9 - [Media Storage & Streaming HLD (YouTube)](05-video-streaming.md)
- [B5] Search / autocomplete - depends: F2, F8, F12 - [Search Autocomplete / Typeahead HLD](06-search-autocomplete.md)
- [B6] Scarce-resource reservation - depends: F2, F7, F10 - [Scarce-Resource Reservation HLD](07-scarce-resource-reservation.md)
- [B7] Money / ledger - depends: F1, F2, F7, F10
- [B8] Counters / analytics - depends: F9, F11
- [B9] File sync / cloud storage - depends: F2, F3, F10, F15
- [B10] Collaborative editing - depends: F4, F9, F10, F14 - [Collaborative Editing HLD](09-collaborative-editing.md)
- [B11] Distributed coordination - depends: F7, F16 - [Distributed Rate Limiter HLD](01-distributed-rate-limiter.md)
- [B12] Authorization / multi-tenancy - depends: F1, F2, F7, F8
- [B13] Web crawler / batch pipeline - depends: F8, F9, F11
- [B14] Notification / scheduler - depends: F9, F10 - *when:* [Workflow Engine As A Service HLD](11-workflow-engine-as-a-service.md) · [Argo Flavor (Kubernetes-Native)](12-workflow-engine-argo-flavor.md) — *how/where:* [Notification Delivery HLD](10-notification-system.md)
- [B15] Observability platforms - depends: F9, F11, B8
- [B16] Recommendations / ML serving - depends: F1, F8, F9, B5, B8

## Note Policy

Do not create all bucket notes upfront. Create each bucket note when it becomes the active study node.

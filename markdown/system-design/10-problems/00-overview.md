# Overview

Each bucket groups the design problems that share one dominant invariant, which is the property the design must keep true. Product category and the technology a company happens to use do not decide the grouping.

Each bucket note must use the 13 writing beats from [../adr.md](../12-curriculum/01-adr.md) and include the staff signals from [../rubric.md](../12-curriculum/02-rubric.md).

> [!NOTE]
> To start from a product prompt such as "design Twitter / Uber / Dropbox", use the [Prompt Index](../12-curriculum/03-prompt-index.md). It routes each prompt to the bucket that owns its invariant. It also collects every bucket's Canonical Prompts (Beat 12) into one reverse lookup.

## Bucket List

- [B1] Read-heavy feeds - depends: F1, F2, F6, F8, F9 - [Read-Heavy Feeds HLD](02-read-heavy-feeds.md)
- [B2] Realtime messaging / presence - depends: F4, F9, F10 - [Realtime Messaging & Presence HLD](03-realtime-messaging.md)
- [B3] Geo-spatial / proximity - depends: F2, F9, F13 - [Ride Matching HLD](04-ride-matching.md)
- [B4] Media storage / streaming - depends: F3, F4, F8, F9 - [Media Storage & Streaming HLD (YouTube)](05-video-streaming.md)
- [B5] Search / autocomplete - depends: F2, F8, F12 - [Search Autocomplete / Typeahead HLD](06-search-autocomplete.md)
- [B6] Scarce-resource reservation - depends: F2, F7, F10 - [Scarce-Resource Reservation HLD](07-scarce-resource-reservation.md)
- [B7] Money / ledger - depends: F1, F2, F7, F10 - [Payments and Ledgers](14-payments-and-ledgers.md)
- [B8] Counters / analytics - depends: F9, F11 - [Counters, Top-K & Leaderboards HLD](13-counters-and-analytics.md)
- [B9] File sync / cloud storage - depends: F2, F3, F10, F15
- [B10] Collaborative editing - depends: F4, F9, F10, F14 - [Collaborative Editing HLD](09-collaborative-editing.md)
- [B11] Distributed coordination - depends: F7, F16 - [Distributed Rate Limiter HLD](01-distributed-rate-limiter.md)
- [B12] Authorization / multi-tenancy - depends: F1, F2, F7, F8
- [B13] Web crawler / batch pipeline - depends: F8, F9, F11 - [Web Crawler HLD](18-web-crawler.md)
- [B14] Notification / scheduler - depends: F9, F10 - [Distributed Job Scheduler](19-distributed-job-scheduler.md) · [Workflow Engine as a Service](11-workflow-engine-as-a-service.md) · [Argo Flavor (Kubernetes-Native)](12-workflow-engine-argo-flavor.md) · [Notification Delivery HLD](10-notification-system.md)
- [B15] Observability platforms - depends: F9, F11, B8
- [B16] Recommendations / ML serving - depends: F1, F8, F9, B5, B8 - [Recommendation System](15-recommendation-system.md)

## Note Policy

Do not create all bucket notes upfront. Create each bucket note when it becomes the active study node.

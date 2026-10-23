# Pattern 3 — Realtime & Collaborative Systems: Coverage Audit + Build Plan

> **What this note is.** A staff-level audit of how the eight "Pattern 3"
> prompts (realtime + collaborative systems) are covered by this curriculum,
> plus an exact, turnkey plan to close the gaps. It doubles as a build tracker:
> update the status flags as each bucket note ships, the same way
> [prompt-index.md](../markdown/system-design/12-curriculum/03-prompt-index.md) tracks the whole track.

---

## TL;DR verdict (the one-glance answer)

| Layer | State | Detail |
| --- | --- | --- |
| **Foundations (F4, F9, F10, F12, F14)** | ✅ **Built, staff-depth** | The realtime, messaging, CRDT/OT, and trie/inverted-index notes already pre-stage ~70% of the raw material for these products. |
| **Bucket worked HLDs (B2, B5, B10)** | ✅ **All 4 shipped — 8 of 8 prompts** | [B2 Realtime Messaging](../markdown/system-design/10-problems/03-realtime-messaging.md) (WhatsApp/Discord/Twitch/Messenger), [B10 Collaborative Editing](../markdown/system-design/10-problems/09-collaborative-editing.md) (Google Docs/Miro), [B5 Search/Autocomplete](../markdown/system-design/10-problems/06-search-autocomplete.md) (typeahead ×2), and [B14 Notification Delivery](../markdown/system-design/10-problems/10-notification-system.md) are all written. |
| **Notification system (B14)** | ✅ **Resolved** | The mis-routing is fixed: [B14 now has a dedicated **delivery** HLD](../markdown/system-design/10-problems/10-notification-system.md) (push/email/SMS/in-app), kept distinct from the [scheduler/timing-wheel HLD](../markdown/system-design/10-problems/11-workflow-engine-as-a-service.md) (*when*). prompt-index and buckets index updated to show both. |

**Bottom line:** ✅ **COMPLETE.** All four worked bucket HLDs are written — 26
hand-authored SVGs across them — covering all eight Pattern-3 prompts, each with
the 13 writing beats + S1–S5 and production-gotcha tables. The sections below are
the original audit/plan, preserved as the build record.

---

## 1. The audit — eight prompts, mapped honestly

This track routes by **dominant invariant, not product** ([buckets/index.md](../markdown/system-design/10-problems/00-overview.md)).
The eight Pattern-3 prompts collapse onto **three invariants** (plus a notification-delivery flavor):

| # | Prompt (from the article) | Bucket / invariant | Prereq foundations (all ✅) | Worked HLD? |
| --- | --- | --- | --- | --- |
| 1 | **WhatsApp** | B2 Realtime messaging | F4, F9, F10 | ✅ [built](../markdown/system-design/10-problems/03-realtime-messaging.md) |
| 2 | **Discord** | B2 Realtime messaging | F4, F9, F10 | ✅ [built](../markdown/system-design/10-problems/03-realtime-messaging.md) |
| 3 | **Twitch chat** (live comment stream) | B2 Realtime messaging (massive lossy fan-out) | F4, F9 | ✅ [built](../markdown/system-design/10-problems/03-realtime-messaging.md) |
| 4 | **Notification system** (push/email/SMS/in-app) | B14 **delivery** flavor | F9, F10 | ✅ [built](../markdown/system-design/10-problems/10-notification-system.md) |
| 5 | **Google Docs** | B10 Collaborative editing | F4, F9, F10, F14 | ✅ [built](../markdown/system-design/10-problems/09-collaborative-editing.md) |
| 6 | **Collaborative whiteboard (Miro)** | B10 Collaborative editing (spatial) | F4, F9, F10, F14 | ✅ [built](../markdown/system-design/10-problems/09-collaborative-editing.md) |
| 7 | **Typeahead suggestion** (classic) | B5 Search / autocomplete | F2, F8, F12 | ✅ [built](../markdown/system-design/10-problems/06-search-autocomplete.md) |
| 8 | **Typeahead / autocomplete** (modern) | B5 Search / autocomplete | F2, F8, F12 | ✅ [built](../markdown/system-design/10-problems/06-search-autocomplete.md) |

Legend: ✅ written · 🟡 defined, not written · ⛔ gap · ⚠️ partially/incorrectly covered.

---

## 2. What is already built for you (the leverage)

These notes are deep enough that the bucket work is **assembly, not research**.
Reuse them aggressively; do not re-explain them.

| Foundation | What it already gives the Pattern-3 buckets | Feeds |
| --- | --- | --- |
| [foundations/connections-protocols-and-realtime.md](../markdown/system-design/01-request-path/01-connections-protocols-and-realtime.md) | WS/SSE/long-poll choice, the **five realtime primitives**, fan-out = indirection, **presence = TTL + bus**, resume tokens + gap recovery, and ready-made mini-sections: *"Chat is a channel log plus a bus"*, *"Collaboration is chat with a convergence algorithm"*, *"Notifications are an inbox with three delivery threads"*, *"Putting it all together: realtime chat at scale."* | B2, B10, B14 |
| [foundations/websockets-sse-internals-production.md](../markdown/system-design/01-request-path/04-websockets-and-sse.md) | Per-connection memory/CPU budget, hub indexes, queue policy (lossy vs durable), **fan-out tree**, drain timeline. The per-socket cost math behind "1M passive readers." | B2, B14 |
| [foundations/messaging-and-streams.md](../markdown/system-design/08-async/01-messaging-and-streams.md) | Delivery semantics, **idempotency loop**, outbox, consumer rebalance, SQS visibility timeout. The backbone of notification retry/DLQ and message durability. | B2, B14 |
| [foundations/crdts-and-operational-transformation.md](../markdown/system-design/09-specialized-structures/04-crdts-and-operational-transformation.md) | 17-beat OT vs CRDT treatment: lost update, TP1/TP2, **Jupiter (server-as-referee)**, sequence CRDTs, tombstones/GC, version vectors, case studies. Essentially the B10 engine, pre-written. | B10 |
| [foundations/inverted-index-staff-interview-prep.md](../markdown/system-design/09-specialized-structures/03-inverted-index.md) | Beat 16 **Trie & Autocomplete**: FST = the same structure as the term dictionary, **precomputed top-K per prefix node**, ranking by behavior not text, and an explicit list of what a raw trie does *not* solve (typos, personalization, freshness, abuse). | B5 |
| [../dsa/trie-staff-interview-prep-go.md](../markdown/dsa/trie-staff-interview-prep-go.md) | The trie mechanics (insert/search/walk-after-prefix/compressed representations) under B5's hood. | B5 |
| [foundations/failure-modes-and-repair-playbook.md](../markdown/system-design/08-async/03-derived-data-failure-modes.md), [idempotency-tokens.md](../markdown/system-design/06-consistency/04-idempotency-tokens.md) | F10 reliability: retries, dedup, repair. | B2, B14 |

> **Recall hook:** *Twitch chat, Discord, and WhatsApp groups are the same
> fan-out problem wearing different logos. Find the invariant, reuse the bucket.*
> — already the thesis of [prompt-index.md](../markdown/system-design/12-curriculum/03-prompt-index.md).

---

## 3. The gap, stated precisely

1. **B2, B5, B10 have no bucket note.** The eight prompts have no worked,
   product-specific HLD with the 13 beats + S1–S5.
2. **B14 conflates two invariants.** "Fire job at time T" (timing wheel —
   covered by [buckets/workflow-engine-as-a-service-hld.md](../markdown/system-design/10-problems/11-workflow-engine-as-a-service.md))
   is *not* "deliver to a user across channels with per-channel delivery
   semantics." The second is unwritten and is what the article asks for.
3. **Minor index drift spotted during the audit** (fix while here):
   - [foundations/index.md](../markdown/system-design/index.md) F9 row has **no link** despite
     `messaging-and-streams.md` existing.
   - F4 row does **not** link the two most relevant realtime notes
     (`connections-protocols-and-realtime.md`, `websockets-sse-internals-production.md`).

---

## 4. The plan — 4 bucket notes cover all 8 prompts

Grouping by invariant is this repo's explicit philosophy — the same way
[buckets/read-heavy-feeds-hld.md](../markdown/system-design/10-problems/02-read-heavy-feeds.md) covers
Twitter/FB/Instagram/LinkedIn in **one** note. So:

```text
8 prompts ──────────────► 4 worked HLDs
WhatsApp ┐
Discord  ├──────────────► buckets/realtime-messaging-hld.md          (B2)
Twitch   ┘
Notification system ────► buckets/notification-system-hld.md         (B14 delivery)
Google Docs ┐
Miro        ┴──────────► buckets/collaborative-editing-hld.md        (B10)
Typeahead classic ┐
Typeahead modern  ┴────► buckets/search-autocomplete-hld.md          (B5)
```

Every note ships with: the **13 writing beats** ([adr.md](../markdown/system-design/12-curriculum/01-adr.md)) + **S1–S5
staff signals** ([rubric.md](../markdown/system-design/12-curriculum/02-rubric.md)) + a set of hand-authored **SVGs** under
`buckets/assets/<note>/` + an "It's the same five primitives" callback to the
realtime foundation. Each "skin" (product) is shown as a *delta* on the shared
core, not a from-scratch design.

### Decision: one doc per *invariant*, not one per product

Group by invariant (4 docs), **not** one HLD per product (8 docs). Rationale:

| Force | One doc per invariant ✅ | One doc per product |
| --- | --- | --- |
| **Repo precedent** | Matches [read-heavy-feeds-hld.md](../markdown/system-design/10-problems/02-read-heavy-feeds.md) (Twitter/FB/IG/LinkedIn in one note) and `video-streaming` (YouTube+Netflix) | Fights the invariant-keyed DAG |
| **Recall** | Each product becomes a memorable *delta* ("Discord = base + lazy presence + voice plane") | Re-derives the shared core 3×; loses the unifying lesson |
| **Drift** | Shared core written once | 3 copies that drift |
| **Interview realism** | Trains "name the invariant, then the product-specific delta" | Encourages product memorization — the trap [prompt-index.md](../markdown/system-design/12-curriculum/03-prompt-index.md) warns against |

**Exception watch:** B10 holds Google Docs (text/OT) and Miro (spatial CRDT) —
genuinely different data models. Keep them in one note to preserve the
*convergence* throughline; split **only** if that single note grows past the
other buckets while writing. Everything else is unambiguously one doc.

---

## 5. Per-note build spec

### 5.1 `buckets/realtime-messaging-hld.md` — B2 (covers WhatsApp, Discord, Twitch, Messenger)

- **Dominant invariant:** ordered, low-latency delivery to *live connections*; presence; room fan-out.
- **Shared core (write once):** connection layer (WS + fallback), gateway/router, the bus, **per-conversation sequence numbers + resume token + gap recovery**, presence = TTL + bus, idempotent send (app-layer ACK ≠ TCP ACK), fan-out tree, backpressure, lossy vs durable tiers.
- **Skins as deltas (this is the staff signal):**

  | Skin | The delta that defines it | Production gotchas to land |
  | --- | --- | --- |
  | **WhatsApp** | E2EE store-and-forward; **multi-device key management** | Signal protocol at systems altitude (X3DH agreement + **double ratchet**); **sender keys** so a group msg is encrypted once per group, not once per recipient-device; server stores *ciphertext* blobs and deletes on delivery → **server-side spam/search is blind**; companion devices sync history via encrypted channel; flaky-3G → minimize RTTs, resumable sessions, **dedup on resend**, exponential backoff; receipts (sent/delivered/read) as a second message class. |
  | **Discord** | Persistent channels + **massive guilds (100k+)** + voice | Naive presence fan-out is the killer → **"lazy" member/presence loading** (only sync members the client can see); gateway sharded by `guild_id`; **voice is a separate plane** (WebRTC **SFU**, UDP, jitter buffers), not on the chat socket; per-user/per-channel read-state is a B1 feed problem; `@everyone` in a huge guild = fan-out storm → coalesce + rate-limit. |
  | **Twitch chat** | **1M passive readers, few-K writers, lossy by design** | **Hierarchical fan-out**: origin → regional edge chat replicas → clients (origin can't do 1M sends); **drop messages to slow readers** rather than buffer unboundedly; writer rate-limits (slow mode, follower-only, sub-only); "instant feel, but perfect consistency is neither possible nor desired." |

- **SVGs to author:** `01-five-primitives-recap.svg`, `02-send-path-ordering.svg`, `03-resume-and-gap-recovery.svg`, `04-presence-ttl-bus.svg`, `05-whatsapp-e2ee-multidevice.svg`, `06-discord-guild-fanout-lazy.svg`, `07-twitch-hierarchical-lossy-fanout.svg`, `08-fanout-decision-tree.svg`.
- **Prereqs:** F4, F9, F10. **Gates drill:** [D4 Chat](../markdown/system-design/11-drills/00-overview.md).

### 5.2 `buckets/collaborative-editing-hld.md` — B10 (covers Google Docs, Miro)

- **Dominant invariant:** concurrent mutations must **converge**; local echo must feel instant.
- **Shared core:** client intent → op → transform/merge → broadcast; **snapshot + op-log persistence** (never replay from genesis); cursors/selection as ephemeral presence (not persisted); undo must be **intention-preserving** under concurrency; reuse [F14 CRDT/OT](../markdown/system-design/09-specialized-structures/04-crdts-and-operational-transformation.md) wholesale.
- **Skins as deltas:**

  | Skin | The delta | Production gotchas |
  | --- | --- | --- |
  | **Google Docs** | **Text sequence**; OT with a central referee | **Jupiter / server-as-referee** (simpler than P2P CRDT): client sends op against a revision #, server transforms vs concurrent ops, rebroadcasts; offline → queue ops, reconcile on reconnect; version history from the op log; access control + share model. |
  | **Miro** | Data model is a **spatial set of objects**, not a char sequence | Text-sequence CRDTs don't apply → **CRDT map**: `object-id → LWW register` for position/props + add/remove set with tombstones; **viewport-scoped subscriptions** (you cannot fan-out the whole infinite board); concurrent move of one object = LWW (acceptable on a whiteboard, unlike text where you'd lose content); **drag emits a high-frequency op stream** → coalesce intermediate frames (lossy), commit final position (lossless); image/sticky assets via object store + presigned URLs. |

- **SVGs to author:** `01-converge-or-diverge.svg`, `02-jupiter-server-referee.svg`, `03-ot-vs-crdt-pick.svg`, `04-snapshot-plus-oplog.svg`, `05-miro-spatial-crdt-map.svg`, `06-viewport-scoped-subscription.svg`, `07-drag-coalescing-lossy-lossless.svg`.
- **Prereqs:** F4, F9, F10, F14. **Gates drill:** [D12 Google Docs](../markdown/system-design/11-drills/00-overview.md).

### 5.3 `buckets/search-autocomplete-hld.md` — B5 (covers typeahead classic + modern)

- **Dominant invariant:** prefix → ranked completions in **~100 ms**, with near-real-time freshness.
- **Shared core:** trie/**FST in RAM**; the build loop *query logs → aggregate counts → build FST with top-K → atomic publish/swap*; reuse [F12 Beat 16](../markdown/system-design/09-specialized-structures/03-inverted-index.md).
- **Progression as deltas:**

  | Stage | The delta | Production gotchas |
  | --- | --- | --- |
  | **Classic** | Precompute, then read | **Top-K per prefix node** (build cost buys read predictability — Option B); **100 ms budget decomposition**: client debounce (~50–150 ms) + network RTT + edge cache + lookup (few ms); trie is small enough (millions of terms ≈ GBs) to **replicate fully**, not shard. |
  | **Modern** | Personalization + typos + trending | Can't precompute top-K per user → **candidate generation + per-request re-rank** (same shape as recsys B16); **typo tolerance** via deletion-neighborhood (SymSpell) / FST edit-distance / n-gram fallback; **trending** via streaming counter (Count-Min) decayed into rank so a spike surfaces in minutes; **abuse suppression** list; CJK has no spaces → segmentation. |

- **SVGs to author:** `01-100ms-budget-waterfall.svg`, `02-trie-fst-topk-node.svg`, `03-build-and-swap-pipeline.svg`, `04-candidate-gen-rerank.svg`, `05-typo-tolerance-strategies.svg`, `06-trending-decay-merge.svg`.
- **Prereqs:** F2, F8, F12. **Gates drill:** [D7 Typeahead](../markdown/system-design/11-drills/00-overview.md).

### 5.4 `buckets/notification-system-hld.md` — B14 (delivery flavor)

- **Dominant invariant:** deliver one event to a user across channels with **per-channel delivery semantics**, dedup, rate-limit, and preferences; at-least-once + **idempotent render**.
- **The clarification that earns the staff signal:** split **"when" (scheduler / timing wheel — existing [workflow-engine HLD](../markdown/system-design/10-problems/11-workflow-engine-as-a-service.md))** from **"how/where" (this note)**. Say which half you're designing.
- **Pipeline:** event → preferences/eligibility (opt-ins, **quiet hours by timezone**, frequency caps) → **dedup** → template + localize → channel adapter → provider → delivery receipt → retry/backoff → **DLQ**.
- **Channels have different failure modes (the whole point):**

  | Channel | The gotcha that defines it |
  | --- | --- |
  | **Push (APNs/FCM)** | Tokens rotate/expire → you **must** process feedback to prune dead tokens (reputation + waste); payload caps; silent vs alert. |
  | **Email** | Hard/soft bounces, complaints → **suppression list**; sender reputation (SPF/DKIM/DMARC); per-domain rate. |
  | **SMS** | **Real per-message cost**, carrier throughput caps, **STOP/opt-out is legally mandated**, country routing. |
  | **In-app** | It's a **read-heavy inbox feed (B1)**, not a push at all. |

- **Cross-cutting:** **digest/batching** ("X and 49 others" instead of 50 sends); **priority lanes** (OTP/2FA bypasses batching, marketing waits); idempotency key so retries don't double-send; provider **failover**; observability (per-channel delivery rates).
- **SVGs to author:** `01-when-vs-howwhere-split.svg`, `02-delivery-pipeline.svg`, `03-channel-semantics-matrix.svg`, `04-dedup-batch-priority-lanes.svg`, `05-retry-dlq-idempotency.svg`.
- **Prereqs:** F9, F10. **Gates drill:** [D15 Notification system](../markdown/system-design/11-drills/00-overview.md).

---

## 6. The visual + high-recall standard (applies to all four)

So the output is "visual, intuitive, in-depth, high recall," not a wall of text:

- **Open with the trap + the invariant in one diagram** — the 90-second whiteboard explanation ([rubric.md](../markdown/system-design/12-curriculum/02-rubric.md) exit criterion).
- **Every product is a labeled delta on a shared base diagram**, never a fresh architecture. Recall = "Discord is the base + lazy presence + a voice plane."
- **One SVG per non-obvious mechanism** (sequence/timeline/state-machine/decision-tree), authored as SVG per [AGENTS.md](../AGENTS.md) (sharp in PDF, note-scoped under `buckets/assets/<note>/`).
- **A "production gotchas" table per skin** — the failure modes that separate staff from senior.
- **Canonical Prompts (Beat 12) + Drill Questions (Beat 13)** at the end, and copy Beat 12 into [prompt-index.md](../markdown/system-design/12-curriculum/03-prompt-index.md) so the two never drift.
- **A "what this does NOT solve" box** per major mechanism ([AGENTS.md](../AGENTS.md) Staff-Level HLD Pattern).

---

## 7. Maintenance updates (do these as each note ships)

- [ ] Flip `prompt-index.md` status: B2 / B5 / B10 `🟡 → ✅`; add a distinct **notification-delivery** row so B14 no longer conflates scheduler with delivery.
- [ ] Link the new notes from [buckets/index.md](../markdown/system-design/10-problems/00-overview.md) (B2, B5, B10, B14).
- [ ] Fix the foundations index drift (§3.3): add the F9 messaging link and the F4 realtime links.
- [ ] Seed the gated drills as they come up: D4 (chat), D7 (typeahead), D12 (Google Docs), D15 (notification).

---

## 8. Recommended sequence + done criteria

**Sequence** (highest leverage first — most prompts covered, richest gotchas, foundations most ready):

1. ✅ **B2 Realtime messaging** — **DONE** → [buckets/realtime-messaging-hld.md](../markdown/system-design/10-problems/03-realtime-messaging.md) (WhatsApp/Discord/Twitch/Messenger, 8 SVGs, 13 beats + S1–S5).
2. ✅ **B10 Collaborative editing** — **DONE** → [buckets/collaborative-editing-hld.md](../markdown/system-design/10-problems/09-collaborative-editing.md) (Google Docs/Miro, 7 SVGs, leans on F14, 13 beats + S1–S5).
3. ✅ **B5 Search/autocomplete** — **DONE** → [buckets/search-autocomplete-hld.md](../markdown/system-design/10-problems/06-search-autocomplete.md) (typeahead classic + modern, 6 SVGs, leans on F12).
4. ✅ **B14 Notification system** — **DONE** → [buckets/notification-system-hld.md](../markdown/system-design/10-problems/10-notification-system.md) (push/email/SMS/in-app, 5 SVGs; also corrects the prompt-index mis-routing).

**All four shipped. Pattern 3 coverage is complete (8/8 prompts).**

**Done = each note satisfies:**

- [ ] 13 writing beats present ([adr.md](../markdown/system-design/12-curriculum/01-adr.md)).
- [ ] S1–S5 present ([rubric.md](../markdown/system-design/12-curriculum/02-rubric.md)) — else it's senior-level, not staff.
- [ ] Each covered product shown as an explicit delta with a production-gotchas table.
- [ ] SVGs authored under `buckets/assets/<note>/` and embedded with relative paths.
- [ ] Beat 12 prompts mirrored into `prompt-index.md`; status flag flipped.
- [ ] Passes the 90-second-drawing exit criterion for the shared core.

---

## 9. References

- DAG + writing beats: [adr.md](../markdown/system-design/12-curriculum/01-adr.md) · staff signals: [rubric.md](../markdown/system-design/12-curriculum/02-rubric.md)
- Routing & coverage map: [prompt-index.md](../markdown/system-design/12-curriculum/03-prompt-index.md)
- Exemplar bucket to match for shape/depth: [buckets/read-heavy-feeds-hld.md](../markdown/system-design/10-problems/02-read-heavy-feeds.md)
- Repo writing + asset conventions: [AGENTS.md](../AGENTS.md)

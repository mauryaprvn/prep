# Collaborative Editing (Google Docs, Figma)

## Interview Positioning

The interviewer is not testing whether you can recite "OT vs CRDT." They are testing whether you can **turn a convergence algorithm into a system that ships**: place a single linearizer per document, persist it so it survives a crash, keep local edits instant, and split the durable document from the ephemeral cursors.

A staff-level answer threads three claims through the whole hour:

> 1. **The document is the shard, and it gets one coordinator.** Production collaborative editing is the **Jupiter model** (F14, section 5): a single per-document referee linearizes everyone's operations so each client only needs the easy convergence property (TP1), never the brutal TP2. The hard *systems* problem is placing exactly one coordinator per active doc and persisting it, a lease + fencing problem (F16), not just an algorithm problem.
> 2. **Convergence is the easy half; intention is the half that ships bugs** (F14, sections 1 and 11). Two replicas can agree on a state *neither user meant*: the interleaving anomaly, a "move" that duplicates an item, a format range that drifts. Name that distinction and you've shown you've been past the demo.
> 3. **Pick the engine from the topology, not the hype** (F14, section 14). Always-online + central server → server-mediated **OT** (text) or **LWW-per-property + fractional indexing** (objects, Figma's actual choice). Copies that must merge **without your server** → **CRDT**, and budget for its metadata. Offline editing alone doesn't decide this: if every change still goes through your server, compare OT with a CRDT for your longest offline sessions. A common mistake is to pay for a CRDT's metadata when the product needs neither direct merging nor its library and offline support.

This note assumes the engine internals from **[F14: CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md)** and builds the *system* around them. It is bucket B10 ([prompt index](../12-curriculum/03-prompt-index.md)); depends on F4 networking, F9 messaging, F10 reliability, F14 CRDT/OT, and leans on F16 consensus/leases for coordinator placement.

---

## 0. The Trap: Designing the Algorithm Instead of the System

Spend the first two minutes here, because the whole field's literature lives in F14. Your job in *this* interview is the system, and candidates who spend the hour re-deriving the transform function fail the HLD.

The naive HLD says: "clients send edits to a stateless web server, it writes to a database, conflicts resolve with last-write-wins." That fails on contact with collaboration:

- **Last-write-wins on the whole document loses edits.** Alice's `cart` and Bob's `cats` race; one silently vanishes (F14, opening). The trust contract, "what I typed stays typed", is broken.
- **A stateless server can't linearize.** OT's escape from TP2 *requires* a single linearizer per doc (F14, section 5). If two web servers both accept ops for the same doc and nothing enforces one order, each creates its own history and their clients diverge.
- **A round trip per keystroke is unusable.** At 100 ms RTT, locked or server-confirmed editing means your own letters lag. Local edits must be **optimistic and instant** (F14, opening).
- **Cursors in the document bloat it forever.** Run selection/cursor updates through the durable op log and a one-hour session writes thousands of useless ops you'll never replay.

The four realities that break the naive HLD:

| Reality | What breaks | The fix |
| --- | --- | --- |
| **Concurrent edits** | whole-doc LWW drops one | converge per-op via the engine; never LWW the document |
| **TP2 minefield** | multi-master OT diverges | one coordinator per doc linearizes (Jupiter) |
| **Keystroke latency** | server-confirm feels laggy | optimistic local apply + pending tail |
| **Ephemeral vs durable** | cursors bloat history | separate presence channel, lossy + unpersisted |

If the design is "stateless servers + a database with LWW," push back immediately: that's the senior-vs-staff line.

---

## 1. Requirements

### Functional

- Multiple users **edit the same document concurrently**; everyone sees a consistent, converged result.
- A user's **own edits appear instantly** (optimistic local echo), before the server confirms.
- **Offline editing**: a user edits disconnected and the changes **reconcile** on reconnect.
- **Presence**: live cursors, selections, and "who is here" for everyone in the doc.
- **Version history**: view and restore prior states.
- **Access control / sharing**: who can view/comment/edit.
- (Docs) Rich text: formatting, comments, suggestions.
- (Miro/Figma) A **spatial canvas** of objects (shapes, sticky notes, images) with position, size, z-order; pan/zoom over an effectively infinite board.

### Non-Functional

- **Local-edit latency:** keystroke/drag echo is **local, ~0 ms**; remote propagation P50 < 100 ms, P99 < 300 ms to other editors in the same doc.
- **Convergence:** all editors of a doc reach **identical state** after seeing the same ops (Strong Eventual Consistency, F14, section 7), and the converged state must preserve **intention**, not just agree.
- **Durability:** an acknowledged edit is **never lost**; the document survives coordinator crashes.
- **Concurrency per doc:** tens–hundreds of simultaneous editors on a hot doc; **millions of docs** total, the vast majority idle.
- **Availability:** a coordinator crash causes a brief reconnect, not data loss; editing resumes after failover.

### Explicit Non-Goals (S4: What Not To Build)

- **The transform-function / CRDT internals.** Those are F14. Here we *use* them.
- **A peer-to-peer, serverless editor** (unless explicitly asked). With an always-online server we deliberately take the Jupiter/OT or LWW path and skip CRDT's TP2-free P2P powers and metadata tax (F14, section 14).
- **Media bytes / transcoding.** Embedded images and Miro assets are *references*; bytes live in object storage + CDN (B4) via presigned upload ([presigned-urls](../02-identity-and-access/08-presigned-urls.md)).
- **Full-text search** across all docs: inverted index (B5).
- **Real-time chat / comments delivery** as a messaging system, which is B2; comments here are just another object type, persisted, not a delivery problem.
- **General ranking/feed.** No B1 here.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **Does every change go through your server, or must copies merge directly (P2P)?** | The single biggest fork (F14, section 14). Every change through your server → compare server-OT, rebasing, LWW-per-property, and a CRDT library. Direct merging → CRDT, and you must plan for metadata, history growth, and a separate replica id for each active writer. |
| **Text/sequence or a set of objects?** | Text → ordered sequence → OT (Jupiter) or a sequence CRDT (RGA/YATA). Objects on a canvas → map of property registers + fractional index (Figma/Miro), *no* sequence CRDT needed. |
| **How many concurrent editors per doc, and how big can a doc get?** | 2–10 editors and small docs are easy. Hundreds of editors / huge boards drive viewport-scoped sync, sharding the canvas, and coordinator CPU limits. |
| **Is offline divergence bounded (minutes) or long (hours/days)?** | For text, OT's merge work can grow with pending ops × missed revisions (F14, section 5). Test the longest session you support. The result may favor a CRDT, even if every change goes through your server. |
| **Version history depth + restore granularity?** | Drives snapshot cadence and op-log retention. "Restore any point" = keep the full op log + periodic snapshots. |
| **Rich text (formatting, comments, suggestions) or plain?** | Format-over-a-range is the intention-preservation hard case (F14, section 13): anchor marks to character identities, not offsets. |
| **What's the permission model?** | View/comment/edit, link sharing, org policies, checked at the edge before ops reach the coordinator. |

---

## 3. Sizing: Active Documents, Edits, Presence, and the Op Log

The anchor is **active documents, not users**: billions of docs exist, ~99.9% are idle at any moment. Assume ~5M docs have at least one editor right now, mostly 1–3 editors each (hot docs 10s–100s, viral boards 1000s).

**Edit traffic**, per doc, never a global firehose:

```text
A typing editor emits ~3 ops/s; roughly 1 in 3 editors is typing at any instant
Per active doc:  ~2 editors × ⅓ × 3 ops/s ≈ 2 ops/s              — trivial per doc
Globally:        5 M docs × 2 ops/s ≈ 10 M ops/s — but every op belongs to
                 exactly one doc ⇒ the doc IS the shard; nothing global exists
```

**Presence traffic**, the number that surprises:

```text
One dragging cursor emits 30–60 raw positions/s
10 people dragging on one board ≈ 600 msg/s — ~300× that board's edit rate
⇒ coalesce to ~10 Hz per client, ship on a separate lossy channel;
  cursor spam must never enter the ordered op path
```

**Coordinator fleet**, one stateful actor per active doc, sized by ops, not bytes:

```text
Doc state + pending queue ≈ tens of KB (text) to MBs (busy canvas)
5 M active docs × ~100 KB ≈ 500 GB total       — memory is not the constraint
Ops are: 10 M ops/s ÷ ~100 K ops/s per node ≈ ~100 coordinator nodes
⇒ place docs by hash(doc_id); rebalance hot docs, not bytes
```

**Op log**. Σ ops over a doc's lifetime is unbounded. Snapshot every ~1K ops and compact: recovery replays ≤1K ops, never the doc's whole history.

Two headline insights:

1. **The unit of work is the *active* document, not the user.** Most docs are idle; you spin a coordinator up on first edit and evict it when the doc goes quiet. Capacity = "how many active docs × their editor counts," not total docs.
2. **Cursor/drag traffic out-volumes edits** unless throttled. A drag emits 60 positions/sec; ten people dragging is 600 messages/sec of *ephemeral* data per board. Coalescing and a separate lossy presence channel is a capacity decision, not a polish item.

---

## 4. Core Entities

```text
Document   { doc_id, type: text|canvas, owner, acl, current_rev, snapshot_ref }
Operation  { doc_id, rev (assigned by coordinator), author, op_payload, ts, dep_rev }
Snapshot   { doc_id, rev, compacted_state_blob }                 // periodic
Object     { object_id, props: {x,y,w,h,color,...} as LWW registers, z: frac_index }  // canvas
Mark       { range anchored to char-identities, attr }            // rich-text formatting
Presence   { user_id, doc_id → {cursor, selection, viewport, color} }  // ephemeral, NOT persisted
Cursor/ACL { doc_id → permissions; user → role }
Lease      { doc_id → {owner_node, fencing_token, expiry} }       // coordinator placement
```

What is durable/authoritative vs derived/ephemeral, said out loud:

- **Source of truth (page someone if lost):** the **per-document op log** (ordered, durable) and **ACL**. Snapshots are derived from it.
- **Derived / rebuildable:** **snapshots** (recompute by replaying the log), the **in-memory coordinator state** (rebuild = snapshot + replay tail), and the **lease registry** (re-elect).
- **Ephemeral (don't persist):** **presence/cursors**, rebuilt within one heartbeat, lost on disconnect, nobody cares.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Apply local edit | every keystroke/drag | client-only, optimistic | ~0 ms; the latency requirement |
| Send op to coordinator | batched per ~50–100 ms | edge → doc coordinator → op log | assigned a rev; linearized |
| Receive remote op | per remote edit | coordinator → bus → editors | transform against pending tail |
| Cursor/presence update | 10–60/s/editor (throttle!) | separate lossy channel | never persisted |
| Open document (cold) | per session start | snapshot + replay tail | not from genesis |
| Coordinator failover | rare | new node: lease + snapshot + replay | fencing prevents zombie writes |
| Snapshot/compact | periodic | coordinator → snapshot store | trades replay length vs write cost |
| Version history view | occasional | nearest snapshot + replay to T | the op log *is* the history |
| Permission check | every connect | edge → ACL | before ops reach coordinator |

The two patterns that dominate are **send/receive ops** (the convergence hot path, latency-critical per doc) and **presence updates** (throughput-critical, must be throttled and kept off the durable path).

---

## 6. Source Of Truth vs Derived Views

This is the spine, the same derived-data discipline as read-heavy feeds and realtime messaging, applied to a converging document.

```text
SOURCE OF TRUTH (durable, authoritative)
  Op Log (per doc)  — ordered operations; rev assigned at append; the canonical history
  ACL               — who may view/comment/edit

DERIVED (recomputable; safe to drop and rebuild)
  Snapshot          — compacted state at a rev = replay(log, 0..rev)
  Coordinator state — live in-memory doc = snapshot + replay(tail)
  Version history   — a read over the op log

EPHEMERAL (not persisted; rebuilt on reconnect)
  Presence / cursors / viewport
  Lease registry (re-elected)
```

The live document is a fold over its op log. This buys:

1. **Crash recovery is "rebuild," not "restore."** A dead coordinator's in-memory state is reconstructed from snapshot + tail on another node. Nothing authoritative lived only in memory.
2. **Version history is free.** You already store every op; "the doc at time T" is a replay. No separate history system.
3. **You can change the engine's representation** (compaction format, snapshot cadence, even OT→CRDT for a doc class) without touching the authoritative log of intentions.

---

## 7. Pick the Engine: Topology Decides

![Engine decision: server-OT vs LWW-per-property vs CRDT](assets/collaborative-editing-hld/03-engine-decision.svg)

Do **not** open with "I'll use a CRDT." Open with the topology question (F14, section 14):

| If… | Engine | Why | Real system |
| --- | --- | --- | --- |
| Central server, online, **ordered text** | **Server-mediated OT (Jupiter)** | one linearizer ⇒ TP1 only; plain-text doc, tiny ops, no per-char metadata | Google Docs, Etherpad |
| Central server, online, **set of objects** | **LWW per property + fractional indexing** | object props resolve last-writer-wins; "two people drag one shape, one wins" is acceptable; lighter than a full CRDT | **Figma** (explicitly *not* a classic CRDT), Miro |
| Central server, **long offline text edits** | **Compare server-OT with a text CRDT** | OT's merge work can grow with pending ops × missed revisions; a CRDT has metadata and history to store | offline notes that sync through a server |
| **Copies must merge without your server** | **CRDT (Yjs/Automerge)** | copies can merge directly, so no server has to order their edits; pay for metadata and history growth | notes that sync directly between devices |

> **The staff line (F14):** "If every change goes through my server, I start with server-mediated OT for text or per-field LWW for objects. I compare a CRDT if long offline sessions or its library support make it a better fit. If copies must merge without my server, I use a CRDT and plan for metadata, replica ids, and old history up front."

Both Google Docs and Miro pick a **central server**. Their split is the **data model**, a sequence (OT) vs a spatial set of objects (LWW-per-property), which is §13 vs §14.

---

## 8. Baseline Architecture: A Coordinator Per Document

![Baseline architecture: clients, edge, per-document coordinator, op log + snapshots, object store](assets/collaborative-editing-hld/01-architecture.svg)

The skeleton, regardless of engine:

1. **Clients** apply edits **optimistically** and keep a **pending tail** of unconfirmed ops.
2. **Edge / session servers** hold the WebSockets, authenticate, **check ACL**, and route by `doc_id`.
3. The **per-document coordinator** (a single-writer, in-memory actor) **linearizes** ops, runs the engine (transform/merge), assigns a **revision**, appends to the **op log**, and **broadcasts** to the doc's editors.
4. **Op log + snapshots** are the durable spine (§11). **Object store** holds embedded media/assets by reference.
5. **Presence/cursors** ride a **separate ephemeral channel** (§12), *not* through the coordinator's durable path.

The document is the unit of ownership. All edits to doc X funnel through X's one coordinator. That is what makes OT's linearization possible and keeps the per-doc state small and cache-friendly. It also makes "design Google Docs" a placement problem (§9).

---

## 9. The Per-Document Coordinator: Placement, Lease, Fencing

![Per-document coordinator placement with lease and fencing](assets/collaborative-editing-hld/02-per-document-coordinator.svg)

This is the section that turns the F14 algorithm into an HLD, and where F16 (consensus/leases/fencing) earns its keep.

- **Placement: `doc_id → owner node`.** A placement layer (consistent hashing or a lease registry) maps each active doc to exactly one coordinator. All of X's editors are routed there. Idle docs have *no* coordinator; the first editor triggers a spin-up (load snapshot + replay tail); going quiet triggers eviction.
- **Exactly-one ownership via a lease.** The owner holds a **lease** with a **fencing token**. Why it matters: if two nodes both think they own doc X (a GC pause, a network partition), they'd both linearize ops and corrupt the log, the very split-brain F16 exists to prevent.
- **Failover = lease expiry + rebuild + fencing.** Owner dies → lease expires → another node takes the lease (token bumped 7→8) → it **rebuilds state from snapshot + op-log tail** → resumes. The **storage rejects writes carrying a stale token (7)**, so a zombie old owner that wakes up can't corrupt the log. Clients briefly reconnect and re-send their pending tail (idempotent by op id).
- **What the lease adds to "OT on the server":** that phrase leaves three questions open: which server, what stops a second one, and what happens when the first one comes back. The three bullets above answer all three, with the placement layer, the single-writer lease, and the fencing token.

---

## 10. The Edit Loop: Optimistic Local Apply and a Pending Tail

![Edit loop: optimistic local apply, send against a revision, reconcile against pending tail](assets/collaborative-editing-hld/04-edit-loop-pending-tail.svg)

The loop that delivers "instant local echo + eventual convergence" (the Jupiter client model, F14, section 5):

```text
1. Alice edits → APPLY LOCALLY immediately (optimistic), append to her PENDING tail @ rev 12
2. Send the op to the coordinator, tagged with the rev it was made against
3. Coordinator linearizes: assigns rev 13, transforms it against any ops that landed since
   rev 12 (e.g. Bob's concurrent op), appends to the log
4. Coordinator acks Alice (rev 13) and broadcasts the (transformed) op to others
5. Alice reconciles: drops the acked op from her pending tail; for an incoming remote op,
   transforms it against her remaining pending tail before applying
   ⇒ everyone converges to the same rev-13 state (TP1 only — server is the single linearizer)
```

Decisions that matter:

- **Optimistic apply is non-negotiable.** Your own edits never wait for the server. The pending tail is the bookkeeping that lets you reconcile later without losing your local responsiveness.
- **TP1 only, never TP2.** Because the coordinator is the single linearizer, every client transforms only against the server's stream, the entire reason production OT is tractable (F14, sections 4 and 5).
- **Offline = a growing pending tail.** Disconnected, you keep editing; the tail grows. On reconnect you **rebase the whole tail** against the server's newer revisions, then catch up. For text, the work can grow with pending ops × missed revisions (F14, section 5). Test your longest supported session before choosing between OT and a CRDT (F14, section 14).
- **Idempotency on reconnect.** Each op carries a client-minted id; re-sending the pending tail after a reconnect dedups at the coordinator (same trick as B2 messaging).

---

## 11. Persistence: Op Log and Periodic Snapshot

![Persistence: append-only op log plus periodic snapshot; load = snapshot + replay tail](assets/collaborative-editing-hld/05-snapshot-plus-oplog.svg)

Never replay a document from genesis. The pattern (same shape as B2's resume-from-cursor):

- **Op log** is append-only and authoritative: every op, in order, by rev. It *is* the version history.
- **Snapshots** are periodic compacted states at a rev. **Open a doc = load newest snapshot + replay the short tail since it.** A doc with 1,012 ops and a snapshot at 1,000 replays 12 ops, not 1,012.
- **Version history is free**: "the doc at time T" = nearest snapshot + replay up to T. Restore = branch a new head from that state.
- **Snapshot cadence is a tradeoff**: too rare → long replay on every cold load and every failover; too frequent → write amplification and storage cost. Tune to bound worst-case replay (e.g., snapshot every N ops or M minutes of a hot doc).
- **CRDT variant**: a snapshot saves the library's full state, including ids and tombstones that later updates may refer to. Don't use a causal-stability watermark to remove them from Yjs or Automerge. Yjs can't remove text tombstones while their order matters, and Automerge documents carry their history (F14, section 12). Let the library combine or compress its saved data. If the history is still too large, switch to a new document (§17.4).

---

## 12. Presence & Cursors: A Separate, Lossy, Ephemeral Channel

![Cursors and presence ride a separate ephemeral channel, not the document](assets/collaborative-editing-hld/06-presence-cursors-separate.svg)

F14, section 13 keeps cursors and online status out of the document's history. Split the channels on the same socket:

| | Document channel | Presence channel |
| --- | --- | --- |
| **Contract** | lossless, in-order, durable | lossy, last-write-wins, ephemeral |
| **Path** | coordinator → op log → snapshot → history | bus pub/sub, **not persisted** |
| **Semantics** | every op matters; converge correctly | only the latest matters; drop intermediates |
| **Lifecycle** | permanent | TTL expiry = user left |
| **Rate** | per edit | throttle to ~10–20 Hz |

Why: a cursor moves constantly. Persisting those into the op log/CRDT writes thousands of ops you'll never replay and (for CRDTs) spawns tombstones for nothing. A dropped cursor update is self-healing: the next one fixes it; no resume, no history. This is the **same lossless-vs-lossy split** as B2 realtime messaging, applied within one editor session.

---

## 13. Google Docs: Server-Mediated OT Over Text

The data model is an **ordered sequence** (text), so the engine is **server-mediated OT (Jupiter)** and the coordinator is a text linearizer.

- **Engine.** Clients hold a pending tail; the coordinator linearizes and clients transform incoming ops against the tail (TP1 only), exactly §10. Google described this design for Docs in 2010, Wave used it, and Etherpad uses a closely related one (F14, section 5).
- **Rich text is the hard part.** Bold/italic over a *range* must survive concurrent inserts inside the range. Anchor formatting as **marks tied to character identities**, not integer offsets (Peritext-style, F14, section 13); otherwise a concurrent insert drifts the bold onto the wrong text (a "convergent but wrong" bug).
- **Comments & suggestions** are objects anchored to text ranges (same anchoring problem); suggestions are a parallel proposed-op layer.
- **Version history** falls out of the op log (§11): named versions are snapshots; "see changes" diffs replays.
- **CRDT alternative** (state it to sound calibrated): Yjs/`Y.Text` over WebSocket would also work, and copies could merge directly. If every change goes through your server, choose it only if its editor integration or offline support is worth the metadata (F14, section 14).

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Format range drift** | concurrent insert moves an offset-based range | anchor marks to character ids (Peritext) |
| **Long offline rebase** | work can grow with pending ops × missed revisions | set and test an offline limit; compare a CRDT for longer sessions |
| **Hot doc (100s of editors)** | one coordinator's CPU linearizing all ops | batch/coalesce ops, cap editors, server-side op throttling |
| **Huge doc cold-open** | long replay tail | frequent snapshots; lazy-load sections |

Google Docs is the **central, online, ordered-text, server-OT** corner.

---

## 14. Miro and Figma: Spatial Objects, LWW Per Property

![Miro spatial model: viewport-scoped subscription and drag coalescing](assets/collaborative-editing-hld/07-miro-spatial-viewport-drag.svg)

The data model is a **set of objects on an infinite canvas** rather than a sequence, so the engine changes and new pressures appear.

- **Object model = map of LWW property registers.** Each object is `{x, y, w, h, color, text, z}` where each property is a **last-write-wins register** and z-order is a **fractional index** (a position string between neighbors, the dense-order idea from sequence CRDTs, *minus* tombstones). This is **Figma's 2019 design** (F14, section 14): central server, LWW per property, fractional indexing, deliberately **not** a full CRDT.
- **Why LWW is *fine* here but fatal for text.** Two people drag the same shape concurrently → LWW on `(x,y)` → one position wins. That's acceptable product behavior. In *text*, LWW would drop a whole edit; on a *canvas*, it picks one of two positions. The data model is what makes the cheaper engine correct.
- **No sequence CRDT needed.** There's no ordered character stream, so **no interleaving anomaly** (F14, section 11) to defend against. A map-of-objects is lighter than RGA/YATA text.
- **Viewport-scoped subscription is mandatory.** The board is effectively infinite; you **cannot** broadcast every object to every client. Each client subscribes only to objects **in or near its viewport**; pan/zoom changes the subscription. This is the spatial analog of Discord's "lazy guild" fan-out (B2).
- **Drag coalescing.** Dragging emits 30–60 positions/sec. Stream a **throttled sample** so others see smooth motion (those intermediate frames are **lossy/droppable**), then **commit the final position losslessly** (it's the real state). Latency pressure is higher than text, because a laggy drag feels broken.
- **Assets** (images, embeds) upload to object storage via **presigned URLs**; the object holds a reference, not bytes.

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Whole-board broadcast** | infinite canvas, thousands of objects | viewport-scoped subscription; spatial index/sharding of the board |
| **Drag op storm** | 60 Hz × N draggers floods the channel | coalesce intermediate frames (lossy); commit final (lossless) |
| **Concurrent move** | naive delete+reinsert duplicates/loses object | model move as a position register with LWW (F14, section 13), never delete+insert |
| **Z-order churn** | reordering many objects | fractional indexing; periodic rebalance of index strings |
| **Giant boards** | one coordinator can't hold it all | shard the canvas by region; multiple coordinators per board |

Miro/Figma is the **central, online, spatial-objects, LWW-per-property + fractional-index** corner.

---

## 15. Consistency Model per Subsystem

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Op Log** | Ordered ops (durable) | **Strong order per doc** (single coordinator) | **Fail-closed**: can't commit an edit if the append fails |
| **Coordinator** | Live in-memory doc + pending | Single-writer, linearized | Rebuild from snapshot + tail on failover (fenced) |
| **ACL** | Permissions | **Strong** (a revoked editor must lose access) | Fail-closed on the permission check |
| Snapshots | Compacted state | Derived; recomputable | Re-derive from the log |
| Lease registry | doc → owner | Strong-ish (one owner) via F16 | Re-elect; fencing blocks zombies |
| **Presence/cursors** | (ephemeral) | Best-effort, LWW, lossy | Drop; next update heals |
| Assets | media bytes | Object-store durability | Reference dangles → placeholder |

The op log and ACL are the two strong islands: the op log carries order and durability, ACL carries who may edit. Everything else is derived or ephemeral and heals from the log. Convergence of the *document* is strong; cursors are allowed to be wrong for 50 ms.

---

## 16. Migration Playbook (S1): Evolving Under Load Without Downtime

1. **v0 (single server, in-memory, one doc class).** All editors of a doc hit one process that runs server-OT and persists ops to a table. Correct; caps at one box per doc *and* one box total. Fine for launch.
2. **v1 (op log + snapshots).** Pull persistence into an append-only op log + periodic snapshots so a restart doesn't lose edits and cold-open is fast. (§11.)
3. **v2 (coordinator placement + leases).** Introduce `doc_id → owner` placement with leases + fencing (§9). Now coordinators scale horizontally across nodes; docs spin up/evict on demand. The big-scale unlock.
4. **v3 (separate presence channel).** Move cursors off the durable path onto a lossy bus with throttling (§12). Pure scaling + cost win.
5. **v4 (canvas / spatial doc type).** Add the object model (LWW-per-property + fractional index) and **viewport-scoped subscription** for Miro-style boards (§14). New doc type, same coordinator/placement/log machinery.
6. **v5 (direct merging or long offline sessions, if needed).** If copies must merge without the server, move that doc class to a **CRDT** (Yjs/Automerge). If every change still goes through the server, first test whether OT merges the longest offline sessions fast enough. A CRDT doc class needs delta sync, safe replica ids, and a plan for old history, but leave its tombstones to the library. Sequence late and per-doc-class because it changes the operational profile (F14, sections 12 and 14).
7. **v6 (shard giant boards).** Partition a single huge board by canvas region across multiple coordinators when one can't hold it.

Every step is safe because the live document is a fold over the op log. Any change to engine, placement, or representation can fall back to "rebuild from the log." Order and durability never depend on a coordinator staying up.

---

## 17. Failure Modes and Recovery

### 17.1 Coordinator crash (active doc loses its owner)

- **Detection:** lease expiry / health check.
- **Response:** another node takes the lease (token bumped), **rebuilds from snapshot + op-log tail**, resumes. Clients reconnect and re-send their pending tail (idempotent by op id). No acknowledged edit is lost.
- **Why it's safe:** the coordinator held no source of truth, only a fold of the log.

### 17.2 Split-brain / zombie coordinator

- **Cause:** a GC pause or partition makes the old owner think it still owns the doc.
- **Response:** **fencing**. Storage rejects writes with the stale token, so the zombie cannot corrupt the op log even if it keeps accepting client ops for a moment. Straight from F16.
- **Designed-out:** two linearizers can never both commit.

### 17.3 Interleaving anomaly / convergent-but-wrong

- **Cause (text):** a naive sequence scheme shreds two concurrently-typed words into character soup; or a format range drifts; or a "move" duplicates an object.
- **Response (text):** test text typed forward and in reverse, including runs from several copies. RGA can mix reverse typing, and Yjs can mix reverse runs from several copies. Fugue is proven not to mix in any of these cases (F14, section 11).
- **Response (formats and moves):** **anchor formats to char identities** and model **move as a position register with LWW**, never delete+insert (F14, section 13). Every replica agreeing on garbage is still a bug; intention is a separate test target.

### 17.4 Tombstone / metadata bloat (CRDT variant)

- **Cause:** edits + deletes accumulate tombstones and per-element metadata; a 5 KB doc backs onto MBs of state (F14, section 12).
- **Response:** check for code that replaces the whole text on every save, and send only the edits. Use the library's compact encoding and its own way to merge updates. Don't remove its tombstones yourself.
- **If the history is still too large:** switch to a new document. Stop writes to the old one and collect pending changes. Then copy the current content into a document with a new id and send every client there. Never merge the old document's updates into the new one. Compare late changes with the old content and make them again as new edits. This drops undo and version history, so archive the old document if users need them (F14, section 12).

### 17.5 Tombstone cleanup is blocked (custom CRDT only)

- **Scope:** this applies only if you built the CRDT and its cleanup rule. Don't add this cleanup to Yjs or Automerge.
- **Cause:** a replica stopped reporting, or its report covers updates this replica doesn't have. Either one holds back causal stability.
- **Response:** fetch any missing updates. Use a report only after you've applied every update it covers. If the replica really is inactive, **expire it**. If it returns, it must download a fresh copy, and any unsent changes must be made again as new edits.
- **Before removing a text tombstone:** check the algorithm's full rule, because a stable delete may not be enough. F14's RGA example also waits until the insert to the tombstone's right is stable (F14, section 12).

### 17.6 Presence/drag storm

- **Cause:** many editors dragging/moving cursors at 60 Hz.
- **Response:** **throttle + coalesce** on the lossy presence channel; never touches the durable log. Bounded per-socket; drop intermediate frames.

### 17.7 Hot doc / giant board overload

- **Response:** cap concurrent editors, batch/coalesce ops at the coordinator, and **shard a giant board by region** across coordinators. Viewport-scoping keeps each client's load bounded regardless of total board size.

---

## 18. Staff-Level Tradeoffs

### 18.1 Cost Model (S2)

| Axis | Driver | Where the money goes |
| --- | --- | --- |
| **Coordinator compute** | active docs × editors × op rate | one stateful actor per active doc; hot docs need a core's worth of linearizing |
| **Op-log + snapshot storage** | ops over doc lifetime, snapshot cadence | snapshot cadence trades replay length vs write/storage cost |
| **Presence bandwidth** | cursor/drag rate × editors | can dwarf edit traffic; controlled by throttling + lossy channel |
| **CRDT metadata (if used)** | tombstones + per-element metadata | the dominant CRDT cost; use the library's compact encoding, and switch to a new document if the history gets too large |
| **Asset storage/CDN** | embedded media | object store + presigned upload (B4) |

You pay per *active* document (a placed coordinator), then per op-log write, then per cursor byte if you are careless. The levers are coordinator density (docs/node), snapshot cadence (replay vs storage), and ruthlessly keeping presence off the durable path. Choosing OT/LWW over a CRDT for a centralized product is also a cost decision: you avoid the cost of CRDT metadata.

### 18.2 Team Boundary Design (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| **Edge / Session** | sockets, auth, ACL check, routing by doc_id | `connect(doc)`, `subscribe`, forwards ops |
| **Coordinator / Engine** | per-doc linearization, OT/LWW engine, broadcast | `applyOp(doc, op@rev) → rev`, emits broadcasts |
| **Op Log + Snapshot** | durable ops, compaction, version history | `append(doc, op)`, `loadSnapshot(doc)`, `historyAt(doc, t)` |
| **Placement / Lease** | doc → owner, leases, fencing (F16) | `ownerOf(doc)`, `acquireLease`, `fence` |
| **Presence** | ephemeral cursor/viewport bus | `pushPresence`, `subscribePresence` |
| **Assets** | media upload/serve | presigned URL issue, CDN |

Op Log + Engine own the source of truth and convergence; Placement owns single-writer ownership; Presence and Assets are deliberately separate, so the cursor team and the media team don't couple to the convergence core. The engine is swappable behind `applyOp` so a doc class can move OT→CRDT without the edge or storage teams changing.

### 18.3 What Not To Build (S4)

Repeating the cuts: no peer-to-peer/serverless editor when a server exists (skip TP2 + CRDT metadata tax), no re-derivation of the transform function (that's F14), no media transcoding (B4), no cross-doc search (B5), no chat-delivery system for comments (comments are persisted objects, not B2). The seams: a variant that must merge without the server goes to a CRDT, media bytes to B4, cross-doc search to B5.

---

## 19. Mental Models To Carry Out Of This Note

1. **The document is the shard; it gets one leased coordinator.** Single-writer linearization is what makes production OT tractable (TP1 only).
2. **The live document is a fold over its op log.** Crash recovery is rebuild (snapshot + tail), not restore; version history is free.
3. **Optimistic local apply + pending tail.** Your keystrokes never wait; reconcile against the server's stream afterward.
4. **Convergence ≠ intention.** Interleaving, drifting formats, and duplicating moves are "convergent but wrong." Intention is a separate, harder bar.
5. **Pick the engine from topology.** Every change through your server → start with OT (text) or LWW-per-property (objects), and compare a CRDT for long offline sessions or its library support. Copies that merge without your server → CRDT, with a plan for its metadata.
6. **Cursors are not the document.** Separate lossy ephemeral channel; never in the durable log.
7. **Miro is Docs with a different data model**: a spatial set of objects → LWW-per-property + fractional index, not a sequence CRDT.
8. **Viewport-scoped subscription** for canvases; **coalesce drags** (intermediate lossy, final lossless).
9. **Fencing defeats the zombie coordinator.** Stale-token writes are rejected; two linearizers can't both commit.
10. **Two strong islands (op log, ACL); everything else is derived or ephemeral and heals from the log.**

---

## 20. Canonical Prompts

- **Design Google Docs / a collaborative text editor**: server-mediated OT, per-doc coordinator, oplog+snapshot, rich-text marks anchored to char ids. (§13.)
- **Design a collaborative whiteboard (Miro) / a Figma clone**: spatial objects, LWW-per-property + fractional indexing, viewport-scoped sync, drag coalescing. (§14.)
- **Design Notion / a collaborative wiki**: block tree of objects; a hybrid of text blocks (OT/CRDT within a block) and an object/tree model between blocks.
- **Design a local-first / offline-first collaborative notes app**: first ask whether devices must merge without your server. If so, use a CRDT (Yjs/Automerge). If every change goes through your server, compare a CRDT with server-OT. If you use a CRDT, give each active writer its own replica id (Yjs uses a new one each session), and plan for delta sync and history growth (F14, sections 12 and 14).
- **Design collaborative code editing**: text sequence + a CRDT (Yjs powers several) or server-OT; cursors/selections as presence.

All are the same bucket. The differences are knobs: **data model** (sequence vs objects vs block tree), **topology** (every change through the server vs direct merging → engine choice), and **richness** (formats, comments, assets). The system spine is identical: per-doc coordinator + oplog/snapshot + separate presence channel.

---

## 21. Drill Questions

- Why does production OT need a central server? What property do you escape, and what would break with two servers accepting ops for one doc?
- Walk an edit from keystroke to all editors converged. Where is it applied first? Where is order assigned? Where does it become durable?
- The coordinator for a hot doc crashes mid-session. Trace recovery. How do you prevent the old owner, waking from a GC pause, from corrupting the log?
- Two users type different words at the same cursor position and get character soup. What happened, what's it called, and what do you change?
- Why are cursors not written to the op log? What would go wrong if they were (for OT? for a CRDT)?
- Design version history. What do you store, and how do you show "the doc as of 3pm Tuesday" without keeping a copy per second?
- Pick the snapshot cadence. What does too-frequent cost? Too-rare?
- For Miro: two people drag the same sticky note to different spots. What's the result and why is that acceptable here but not in a text doc?
- For Miro: a board has 50,000 objects. How does a client not drown? How does one coordinator not?
- When would you switch a doc class from server-OT to a CRDT? What new operational costs do you take on?
- A "move item in a list" op is duplicating items under concurrency. What's the bug and the fix?
- At 10× scale, what breaks first: coordinator density, op-log write rate, or presence bandwidth? Defend it.

---

## 22. References And Further Reading

- **F14 in this repo, the engine**: [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md) (Jupiter, TP1/TP2, text CRDTs, tombstones, formatting and moves, and choosing between OT and CRDTs). This note is the *system* around it.
- Nichols et al., "High-Latency, Low-Bandwidth Windowing in the Jupiter Collaboration System" (Xerox PARC, 1995): the server-referee model behind Google Docs.
- Google Docs / Wave engineering write-ups on operational transformation in production.
- Figma, "How Figma's multiplayer technology works": central server, **LWW per property + fractional indexing**, and the explicit choice *not* to use a full CRDT.
- Fractional indexing (Figma / Evan Wallace): position strings between neighbors for ordering.
- Yjs (YATA) and Automerge docs: local-first CRDT editors; columnar encoding and delta sync.
- Litt et al., "Peritext: A CRDT for Rich-Text Collaboration" (2022): marks anchored to character identities.
- Kleppmann et al., "Interleaving anomalies in collaborative text editors" (2019); "Moving elements in list CRDTs" (2020).
- Foundations in this repo: [F16 consensus/leases/fencing](../06-consistency/05-consensus-leases-and-fencing.md) (coordinator placement), [websockets-and-sse](../01-request-path/03-websockets-and-sse.md) (collaboration as the chat shape plus a convergence algorithm), [presigned-urls](../02-identity-and-access/08-presigned-urls.md) (asset upload).

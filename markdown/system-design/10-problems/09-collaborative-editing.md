# Collaborative Editing (Google Docs, Figma, Miro)

## Understanding the problem

A collaborative editing service lets multiple people change the same document or visual board at the same time while showing each person their own changes immediately. Here, Alice and Bob both have document `d42` open in Inkwell, a shared editor for text documents and whiteboards. The text reads `Ship Friday`. Alice types `on ` before `Friday`; at the same instant, before Alice's change reaches Bob's screen, Bob types ` 5pm` at the end. Both see their own typing at once, and a fraction of a second later both screens must show `Ship on Friday 5pm`.

![Whole-document saves versus ordered small edits on d42. Left: saving the full text lets Bob's "Ship Friday 5pm" overwrite Alice's "Ship on Friday", losing "on ". Right: sending small edits lets the service order Alice's insert at position 5 first, shift Bob's insert from position 11 to 14, and merge both into "Ship on Friday 5pm".](assets/collaborative-editing/00-overview.svg)

Saving the full text on every change loses work whenever two people type at once. Even rejecting Bob's save on a stale version forces Bob's app to merge two texts manually on almost every keystroke. Inkwell instead sends small edits, agrees on one order for each document, merges concurrent changes, stores them durably before confirming them, and delivers updates to every open client. The same service also supports visual whiteboards (**boards**) with shapes, notes, and frames, plus live cursors, offline work, version history, and documents with thousands of viewers.

> [!NOTE]
> The core invariant is durable, single-order convergence: every acknowledged edit survives a server or zone failure in one agreed order, never applies twice on retry, and any two clients holding the same committed edits with no unsaved local changes display identical content.

---

## 1. Requirements and scope

### Functional requirements

- Let multiple people edit the same text document or visual board concurrently, showing each author's own changes immediately on screen.
- Support rich text formatting, anchored comments, and suggested edits in text documents; support shapes, sticky notes, frames, layering, and images on boards.
- Display live presence: who has the document open, along with live text cursors, selections, and moving pointers.
- Allow offline editing on a device for up to 30 days and merge local edits when the device reconnects without silently discarding unsaved work.
- Provide version history: inspect earlier points in time, name saved versions, restore an older version, and let each user undo their own recent changes.
- Share documents and boards with individuals, groups, or links using three roles: viewer, commenter, and editor.

### Non-functional requirements

| Requirement | Target or guarantee |
| --- | --- |
| Local display latency | A user's own keystroke or drag appears on the next frame (about `16 ms`), measured inside the client application. |
| Collaborator latency (assumed) | In the same region, another collaborator sees a committed edit within `300 ms` at p99, measured from the sender's network send to the receiver's screen update. |
| Durability | An acknowledged edit survives the loss of an application server or an entire availability zone. Losing a whole region may lose up to a few seconds of recently acknowledged edits (assumed). |
| Convergence and intention | Clients that have applied the same committed edits and hold no unsaved local work display identical content, and concurrent merges preserve user intent (such as keeping formatting on a word inserted inside a bold phrase). |
| Failure recovery (assumed) | When an application server fails, its open documents resume saving edits within `15 seconds`; users can keep typing locally during the pause. |
| Access revocation (assumed) | Removing a user's edit or view access takes effect on already-open sessions within `5 seconds` normally, and `60 seconds` at most if a change notice is lost. |
| Scale per document | Up to `100` concurrent editors and `5,000` concurrent viewers in one document; up to `1 million` characters per text document and `100,000` objects per board. |

Real products set similar boundaries. Google documents support up to [100 simultaneous collaborators](https://support.google.com/a/users/answer/9305685) and [1.02 million characters](https://support.google.com/drive/answer/37603). Figma supports [500 people in a file, up to 200 editing](https://help.figma.com/hc/en-us/articles/1500006775761).

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| Serverless peer-to-peer sync and end-to-end encrypted document bodies | Merging without a central server reading content requires a different conflict model where clients reconcile directly; Section 9 covers this as an architectural extension. |
| Binary media and image storage | Storing raw images inside document payloads bloats every load and history snapshot. Clients upload media directly to [object storage](08-object-storage.md) via [presigned URLs](../02-identity-and-access/08-presigned-urls.md) and store only references in the document. |
| Full-text search across all documents | Search requires an [inverted index](../09-specialized-structures/03-inverted-index.md) updated asynchronously from committed change events rather than blocking live edits. |
| Chat, audio/video calls, and mention alerts | Separate delivery and presence semantics belong in [Chat and Presence](03-realtime-messaging.md) and [Notification System](10-notification-system.md). |
| Identity, folder/org inheritance, and billing | User authentication and hierarchical group rules live in an external permission service queried by Inkwell. |
| Spreadsheet formula recalculation | Dependency graphs and formula evaluation add distinct compute and consistency constraints (summarized as a variant in Section 12). |

### Clarifying questions

Ask three or four product questions that change correctness or capacity, then commit to the workload.

| Question | Why the answer changes the design |
| --- | --- |
| Must devices merge changes without passing through our servers, or must servers be unable to read content? | If either is required, the server cannot rewrite or validate edits directly, forcing a decentralized merge model (Section 9). |
| Is the content sequential text, independent canvas objects, or both? | Concurrent text edits must preserve both authors' words; for an object's coordinates or colour, the newer value can replace the older one. |
| How long may someone edit offline before reconnecting? | Sets how long individual edits must remain available for automatic catch-up before falling back to manual diff review. |
| How many concurrent editors and viewers must the busiest single document support? | Broadcasting updates to thousands of open screens saturates before ordering edits does. |
| How large can a single text document or board grow? | A 100,000-object board cannot load all at once on every open and needs partial loading by visible area. |
| How much version history must remain inspectable at arbitrary timestamps versus saved checkpoints? | Long-term version snapshots dominate total stored gigabytes far more than live documents or recent edits. |
| How quickly must revoked access take effect on an already-open document? | Enforcing revocation within seconds forbids checking access only when the document first opens. |
| Can losing an entire region lose a few seconds of recent edits, or must zero acknowledged edits be lost? | Zero regional data loss forces every edit to wait for a second region before acknowledgment. |

This design assumes every edit passes through Inkwell's servers, which can read and validate content. Inkwell supports both text documents and boards, 30-day offline editing, 30 days of fine-grained history plus long-term saved versions, and asynchronous regional disaster recovery that may lose a few seconds of edits if a full region disappears.

---

## 2. Back-of-the-envelope sizing

Derive daily volumes, peak rates, storage ceilings, and single-document fan-out directly from the workload assumptions before selecting storage engines or server counts.

Assume `50 million` daily active users, `10 million` peak concurrent connected clients, `2 billion` stored documents, and `8 million` concurrently open documents at peak. Assume each active user types `2,000` keystrokes per day (`100 billion` keystrokes/day), with a `3×` peak-to-average multiplier, and `200 million` document opens per day (half of which produce edits).

Most documents are open in only one client at a time, so nobody else is waiting to see individual keystrokes. When a user is alone in a document, the client batches typing every `2 seconds` (about `10` keystrokes per edit). The moment a second collaborator opens the document, the client flushes its pending typing and sends new edits immediately. Assume `80%` of typing happens while alone and `20%` while collaborating.

![Three problem-level sizing pipelines: 100B daily keystrokes compress via solo batching to 28B edits/day and 1M edits/s at peak; 2B documents with 20 saved versions total 2 PB of logical history; a busy document with 20 active typists and 5,100 open clients reaches 510,000 message deliveries/s without batching.](assets/collaborative-editing/01-problem-sizing.svg)

Use `100,000 seconds/day` for the first-pass mental check and `86,400 seconds/day` for exact capacity math ([Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)):

```text
Raw keystrokes      50M users × 2,000 keys/day        = 100B keystrokes/day
  Mental average    100B / 100,000 s                  = 1.0M/s  (3.0M/s at 3× peak)
  Exact average     100B / 86,400 s                   = 1.16M/s (3.5M/s at 3× peak)

Solo-batched edits  (80B / 10) + 20B                  = 28B edits/day  (3.6× reduction)
  Exact average     28B / 86,400 s                    ≈ 324K edits/s
  Peak (3×)         324K × 3                          ≈ 1M edits/s

Document opens      200M / 86,400 s                   ≈ 2,300 opens/s (7K/s at 3× peak)
```

Solo batching cuts write volume by `3.6×`. The trade-off is that up to `2 seconds` of solo typing lives only in the user's device storage; it survives a closed tab, yet would be lost if the device itself were destroyed during those 2 seconds.

Next, size logical content, version history, and single-document fan-out. Assume an average document holds `50 KB` of logical content and retains `20` saved historical versions:

```text
Current documents   2B docs × 50 KB                   = 100 TB logical
Saved versions      2B docs × 20 versions × 50 KB     = 2 PB logical

Board pointers      20 users × 60 moves/s × 19 peers  = 22,800 pointer updates/s (one board)
Busy document d7    20 typing × 5 edits/s             = 100 edits/s into d7
  Naive fan-out     100 edits/s × (100 + 5,000)       = 510,000 deliveries/s (one doc)
```

Three sizing takeaways shape the architecture:

**(1) Write ceiling (`1M edits/s` peak):** A single database cannot commit a million durable edits per second, so durable edit storage must partition by document (sized in Section 4).

**(2) Storage ceiling (`2 PB` versions vs `100 TB` live):** Historical versions consume `20×` more logical storage than active documents, pushing snapshots and versions onto low-cost immutable object storage rather than transactional databases (Section 6).

**(3) Single-document fan-out ceiling (`510,000 deliveries/s` and `22,800 pointer updates/s`):** Delivering edits and pointer movements on one popular document or board saturates outbound messaging long before ordering `100 edits/s` saturates CPU, requiring separate ephemeral presence paths and tiered fan-out (Section 8).

---

## 3. Minimal baseline and core editing flow

Start with the smallest working design in one region across three availability zones: five components that merge concurrent edits, persist them durably, enforce access, and load documents cleanly.

![Minimal five-component baseline architecture: Alice's and Bob's clients hold WebSockets to a Document Server running one Room for d42. The room checks roles with the Permission Service, commits ordered edits to the Revision Log before acknowledging or broadcasting them, and writes snapshots to Object Storage.](assets/collaborative-editing/02-baseline-architecture.svg)

**(1) Clients and WebSockets:** Each open tab or app window is a client with a random `client_id` (such as `A7` for Alice and `B3` for Bob). It applies the user's own edits locally within one frame (`~16 ms`), persists unsent edits in local browser storage, and sends them over a persistent WebSocket ([WebSockets and SSE](../01-request-path/03-websockets-and-sse.md)).

**(2) Document Server and Room:** A room is an in-memory actor for one open document (`d42`). It holds the current document content, recent revisions, and a single serialized message queue so two edits never mutate `d42` simultaneously. Before accepting an edit, it verifies the user's role with the Permission Service, transforms concurrent edits if needed, and commits the numbered revision to the Revision Log.

**(3) Snapshots and Object Storage:** Replaying a document from revision 0 on every open becomes slow as history grows. The room periodically writes a full-content snapshot to Object Storage so cold opens read the latest snapshot plus only the newer revisions after it.

### Choosing how edits merge

Because every edit passes through Inkwell's servers, one authoritative room can assign a single total order per document. Inkwell uses two merge rules that share the same rooms, revision numbers, and log:

| Content | Merge method | Conflict resolution | Main trade-off |
| --- | --- | --- | --- |
| Text documents | Server-ordered operational transformation (OT) | The room shifts or rewrites a late edit's indexes against every revision committed since the edit's base. | Requires one authoritative order per document and tested transform rules for every ordered pair of operation types. |
| Visual boards | Last write wins (LWW) per object property | The property value in the higher revision number wins. | Two simultaneous edits to the same property overwrite one value, though edits to different properties (position vs colour) both survive. |
| Structured docs with client rebase | Server-ordered rebasing | The server rejects any edit with a stale base; the client rebases and retries. | Slow clients starve on busy documents under continuous retries. |
| Serverless or E2EE text | Text CRDT | Permanent character IDs let replicas merge in any order without a central sequencer. | Carries ID and deletion-marker metadata; server validation requires running the CRDT engine (Section 9). |

In OT, supporting insert, delete, and format requires `3 × 3 = 9` transform rules (adding a fourth operation type raises that to `16`). Every pair must satisfy TP1, meaning two concurrent edits yield identical text regardless of which applies first. Decentralized OT also needs a harder property, TP2, for three-way merges in different orders; Inkwell's single server order avoids TP2 entirely ([CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md#3-what-t-must-guarantee-tp1-and-tp2)).

> [!NOTE]
> Offline editing does not automatically require a CRDT. If every edit still syncs through your servers, compare OT and CRDT catch-up cost on your longest offline window. Libraries such as Yjs or [Notion's RGA-based text CRDT](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts) can still win on engineering speed; Inkwell uses OT here because it aligns with [Google Docs' model](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html) and forces strict single-owner server guarantees.

### Public API and WebSocket protocol

HTTP handles control-plane operations (metadata, version listing, restores, and sharing), while one WebSocket per client carries live editing and presence:

```text
HTTP control plane
  GET  /docs/d42                           type, title, and caller's role
  GET  /docs/d42/versions?before=...       paginated saved versions
  POST /docs/d42/restore {rev: 1012}       restore by appending a new revision
  PUT  /docs/d42/access/bob {role}         grant or revoke a user's role

WebSocket: client to server
  open      {doc: d42, client: A7, have: 1012}
  edit      {client: A7, seq: 31, base: 1012, op: insert(5, "on ")}
  presence  {client: A7, rev: 1014, cursor: 8}

WebSocket: server to client
  opened    {role, rev, content}  (or only missing revisions if have is recent)
  ack       {client: A7, seq: 31, rev: 1013}
  revs      [{rev: 1014, client: B3, seq: 12, user: bob, op: insert(14, " 5pm")}]
  reject    {seq: 31, reason: stale_base | not_allowed | invalid | too_large | object_deleted}
  presence  latest ephemeral state of active collaborators
```

An edit's base is the highest committed revision the client had applied before sending the edit. The room uses `base` to find every revision the client had not yet seen. Each client counts its own edits monotonically with `seq`, forming a stable idempotency ID (`A7:31`) reused on every retry.

### Following two concurrent edits end to end

Both Alice (`A7`) and Bob (`B3`) hold revision `1012`, `Ship Friday`. Trace Alice's `insert(5, "on ")` and Bob's `insert(11, " 5pm")` through the baseline:

![Sequence trace of Alice's A7:31 and Bob's B3:12 on d42. Step 1 sends A7:31 with base 1012 to the room. Step 2 commits revision 1013 across two of three zones. Step 3 acknowledges Alice and broadcasts rev 1013 to Bob. Step 4 receives Bob's concurrent B3:12 with base 1012, transforms its index from 11 to 14, commits rev 1014 in step 5, and acknowledges Bob while broadcasting to Alice in step 6.](assets/collaborative-editing/03-edit-path.svg)

**(1) Local echo and send:** Alice's client applies `insert(5, "on ")` immediately (`Ship on Friday`), saves `A7:31` in browser storage, and sends it with `base: 1012`.

**(2) Validate and commit first:** The room dequeues `A7:31`, checks Alice's editor role, edit size, and structure, verifies `A7:31` was not already stored, and sees `base == head (1012)` so no transform is needed. It applies the edit in memory (verifying bounds) and commits revision `1013` to a majority (two of three availability zones) in the Revision Log.

**(3) Acknowledge and broadcast:** Only after revision `1013` commits does the room send `ack` to Alice (who deletes her saved pending copy of `A7:31`) and broadcast revision `1013` to Bob.

**(4) Concurrent edit arrives:** Bob's `B3:12` (`insert(11, " 5pm")`) arrives with `base: 1012`. Because the room's head is now `1013`, the room transforms `B3:12` past revision `1013`: three characters were inserted before index `11`, so Bob's index shifts to `14`.

**(5) Commit transformed revision:** The room commits `insert(14, " 5pm")` as revision `1014` across two of three zones.

**(6) Converge both screens:** The room acknowledges `B3:12` to Bob and sends revision `1014` to Alice. Alice has no unsaved edits and applies `1014` directly; Bob's client transforms incoming `1013` past its own unsaved `B3:12` (Section 4). Both screens show `Ship on Friday 5pm`.

#### Why Inkwell commits before broadcasting

Broadcasting an edit to collaborators before it commits to the Revision Log saves roughly `10 ms`, yet breaks OT recovery after a server crash:

| Dimension | Commit first, then broadcast (Inkwell) | Broadcast first, then commit |
| --- | --- | --- |
| Extra remote delay | `~10 ms` for cross-zone majority commit | `0 ms` commit wait |
| After a room crash | Every revision any client saw is durable in the log | Other clients may already display revisions missing from the log |
| Recovery complexity | Clients simply resend unacknowledged edits | Clients are ahead of the log and must roll back or supply lost edits |

With OT, losing a broadcast revision corrupts subsequent edits. If Bob renders revision `1013` (`"on "`) and types a follow-up edit whose indexes count those three characters, a recovered room missing `1013` cannot apply Bob's indexes without undoing or recovering the missing revision first. LWW board properties do not depend on character indexes, which is why [Figma](https://www.figma.com/blog/making-multiplayer-more-reliable/) writes changes to a DynamoDB journal asynchronously (reporting 95% saved within `600 ms`, aiming to lose under 1 second in a crash). Inkwell commits before broadcasting for both text and boards; authors never wait for the commit to see their own typing.

Same-region latency budget from Alice's send to Bob's screen:

| Step | Planning budget |
| --- | ---: |
| Alice's client to server | `25 ms` |
| Queueing, validation, and OT transform | `3 ms` |
| Waiting behind an in-flight commit batch (Section 4) | `0–10 ms` |
| Majority commit across two availability zones | `10 ms` |
| Server to Bob's client + next display frame | `25 ms + 16 ms` |
| **Typical total** | **`~89 ms`** |

That leaves ample headroom under the `300 ms` p99 target for slower networks, database tail latency, and busy-document framing (Section 8).

### Opening a document without missing a revision

When a client opens `d42` and no room is currently in memory, the Document Server loads the latest snapshot (`rev 1000`, `~50 ms`), reads revisions `1001..1015` from the Revision Log (`~10 ms`), and replays them in memory (`~5 ms` even for `500` revisions at `10 µs` each).

![Opening a cold document without gaps: step 1 loads snapshot 1000 from Object Storage and revisions 1001 to 1015 from the Revision Log; step 2 executes one atomic room queue turn that adds the client to the subscriber list and copies memory state at 1015; step 3 streams opened at 1015 followed by rev 1016 and onward on the same ordered WebSocket.](assets/collaborative-editing/04-open-and-join.svg)

**(1) Rebuild state:** After verifying access, the room loads snapshot `1000` and replays `1001..1015` before serving clients.

**(2) Atomic subscribe and copy:** Adding the client to the room's subscriber list and snapshotting the in-memory content at `1015` execute inside one indivisible turn of the room's single queue. If the room copied state first and subscribed second, revision `1016` could commit in between and the client would miss it.

**(3) Ordered stream and gap check:** The room sends `opened` at `1015`, then revision `1016` and every subsequent revision in order over the same WebSocket. Returning clients send `have: 1012` to receive only missing revisions; clients also verify sequential revision numbers and request catch-up if any gap appears.

To detect silent transform or codec bugs in production, clients and rooms share one `apply`/`transform` implementation (or run identical cross-language test suites). Every `100` revisions, each client with no unsaved edits sends a content hash alongside its revision number; the room compares it against its own hash at that revision. Any mismatch captures recent edits for debugging, reloads the client, and alerts engineers.

This five-component baseline handles modest traffic cleanly on one server. At `1M edits/s`, `8M` open rooms, `10M` connections, 30-day offline sessions, server pauses, rich formatting, 100,000-object boards, `5,000`-viewer fan-out, and regional outages, six concrete bottlenecks break it. Sections 4 through 9 resolve each bottleneck one at a time.

---

## 4. Durable revision log, batching, and client state machine

### Why naive serial appends and fire-and-forget clients fail

Two immediate failures hit the baseline under real editing load:

1. **One commit per edit caps a single document at `100 edits/s`:** A cross-zone majority commit takes `~10 ms`. If the room blocks its queue until each transaction commits before processing the next edit, one document cannot exceed `100 edits/s`, well below 100 editors typing `5` characters/s (`500 edits/s`).
2. **Unconstrained client retries duplicate text and create unanchored bases:** If Bob's client sends a second edit before the first is acknowledged, its base is an uncommitted local state the room does not have. Worse, if the network drops an `ack` after revision `1014` commits and Bob retries with a fresh edit ID, the room appends ` 5pm` a second time.

### Revision log database and key design

The Revision Log must handle `1M` conditional appends/s at peak, fast sequential range reads by `(doc_id, rev)`, strict per-document ordering, and cross-zone durability. Inkwell uses a sharded relational database (Postgres or MySQL) with synchronous majority replication across three availability zones, sharded by `doc_id` so every document's head row and revision rows live on the same shard.

![Storage layout of Shard 42 for document d42: doc_heads keyed by doc_id moves head_rev from 1012 to 1014 inside a single-shard conditional transaction (marker 1), while revisions keyed by (doc_id, rev) enforces a unique index on (doc_id, client_id, client_seq) to stop duplicate retries (marker 2).](assets/collaborative-editing/05-revision-log-schema.svg)

**(1) Conditional head lock:** Every append runs one single-shard transaction that locks and advances `doc_heads` only if `head_rev` matches what the room expects, then inserts the new revision rows.

```sql
BEGIN;
UPDATE doc_heads SET head_rev = 1013
 WHERE doc_id = 'd42' AND head_rev = 1012;
-- Must update exactly 1 row; otherwise roll back.
INSERT INTO revisions (doc_id, rev, client_id, client_seq, user_id,
                       committed_at, format, op)
VALUES ('d42', 1013, 'A7', 31, 'alice',
        '2026-11-30T15:04:05Z', 1, 'insert(5, "on ")');
COMMIT;
```

**(2) Idempotency guard:** The unique index on `(doc_id, client_id, client_seq)` guarantees at the database layer that a retried edit (`A7:31`) can never commit twice. `committed_at` is assigned monotonically by the room (never stepping backward if the server clock adjusts) for point-in-time history, and `format` versions the operation encoding for long-term readability.

> [!TIP]
> Do not use Kafka as the authoritative Revision Log. A standard Kafka append cannot conditionally require `head_rev = 1012` (or an owner epoch in Section 5), and multiplexing thousands of documents onto one partition forces scanning unrelated documents' records to read one document's tail. Reserve Kafka for downstream change events (Section 6). A partitioned key-value store with single-partition transactions (such as DynamoDB `TransactWriteItems`, capped at [100 actions and 4 MB](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html)) is a viable alternative if batch sizes stay within those bounds.

#### Revision log sizing

At `200 bytes` per revision row (including primary and unique index overhead) and 30 days of fine-grained retention across three zone copies:

```text
Daily logical log    28B edits/day × 200 B       = 5.6 TB/day per copy
30-day log (1 copy)  5.6 TB × 30                 = 168 TB per copy
30-day log (3 AZs)   168 TB × 3                  = 504 TB total
Shards needed        1M appends/s ÷ 5,000 tx/s   = 200 shards (~0.84 TB/copy per shard)
```

This assumes `5,000` small cross-zone transactions/s per shard. On busy documents, group-commit batching cuts transaction count further because one transaction commits multiple edits.

### Group-commit batching and ambiguous append timeouts

To lift a single room above `100 edits/s` without exposing uncommitted revisions, the room keeps at most one database transaction in flight at a time while continuing to process its queue in memory.

![Group-commit pipelining: while transaction 1 commits revision 1013 over 10 ms, the room transforms and numbers edits 1014 to 1016 in memory without broadcasting them (marker 1). Once transaction 1 commits, the room acknowledges and broadcasts 1013 (marker 2) and commits 1014 to 1016 together in transaction 2 before sharing them (marker 3).](assets/collaborative-editing/06-batched-appends.svg)

**(1) Speculative in-memory transform:** While transaction 1 commits revision `1013`, incoming edits transform past `1013` and each other, receive tentative numbers `1014..1016`, and update the room's working buffer. Neither acknowledgments nor broadcasts leave the room yet.

**(2) Commit gate for 1013:** Once transaction 1 commits across two zones, the room acknowledges `1013`, broadcasts it, and launches transaction 2 with up to `50` queued revisions (`head_rev` jumps from `1013` to `1016` in one head update).

**(3) 50× per-document throughput:** Batching up to `50` edits per `10 ms` transaction raises one room's ceiling from `100` to `5,000 edits/s`, easily absorbing 100 active typists (`500 edits/s`). If a transaction fails its head check, the room discards its in-memory state and closes; clients reconnect and resend unacknowledged edits under their original IDs.

#### Reconciling an append timeout

If an append times out, the room cannot tell whether the database committed it. Minting new revision numbers could store the batch twice. Instead, the room halts acknowledgments and reads `doc_heads` plus that batch's `(client_id, client_seq)` rows from the database primary (never a lagging replica):

| Primary read outcome | Room action |
| --- | --- |
| Batch edit IDs appear at expected revisions | Commit succeeded; acknowledge, broadcast, and continue. |
| `head_rev` (and owner epoch) unchanged | Retry the exact same transaction; because both require the same `head_rev`, at most one can commit. On a head-check failure, re-read before acting. |
| Head moved to a different revision or newer owner | Discard memory and close the room; a fresh room reloads cleanly from the log. |

### Client state machine: one in flight, buffer, retries, and offline catch-up

Bob's client enforces [Google Docs' rule](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html): at most one edit in flight at a time. Any keystrokes typed before that edit is acknowledged compose into a single local buffer. Both the in-flight edit and the buffer persist in browser storage (IndexedDB). If a tab closes with unsent work, another tab acquires a browser lock before recovering that `client_id` so two tabs never reuse the same sequence numbers concurrently.

![Bob's client state machine across three steps: starting with "Ship Friday 5pm!", B3:12 in flight, and "!" buffered; step 1 transforms incoming rev 1013 ("on ") past both local edits, shifting B3:12 to 14 and buffer to 18; step 2 handles rev 1014 ack for B3:12 by promoting the buffer to B3:13 with base 1014.](assets/collaborative-editing/07-client-states.svg)

**(1) Receiving remote revisions while unacknowledged:** When Alice's revision `1013` arrives, Bob's client transforms `1013` past `B3:12` and then past the buffer before applying it to the screen (`Ship on Friday 5pm!`). At each step it also transforms its own pending edits past `1013`, shifting `B3:12` to `14` and `"!"` to `18`.

**(2) Promotion on ack:** When revision `1014` acknowledges `B3:12`, the client promotes the buffer to in-flight `B3:13` with `base: 1014` and empties the buffer. The UI displays `"Saving"` whenever either slot is non-empty and `"Saved"` only when both are empty.

Because at most one edit is in flight per client, every sent edit anchors to a revision the server already committed, and the room only needs to store the last committed `client_seq` per `client_id` (rebuilt from the latest snapshot plus newer revisions and retained for at least 30 days):

| Arriving `client_seq` | Room behavior |
| --- | --- |
| `last + 1` | Process as a new edit. |
| `last` | Duplicate retry after lost ack; return `ack` for the existing revision without inserting. |
| `< last` | Ignore; the client already received that ack before advancing. |
| `> last + 1` | Reject and instruct the client to catch up. |

To drop delayed retransmissions from an older connection, every `open` handshake now assigns a monotonically increasing `session` number per `client_id`; every `edit` carries `session`, and the room rejects messages from older sessions.

#### Offline catch-up (`stale_base`) and undo

While offline, the client composes all new typing into its buffer. On reconnect, it reopens the document and resends its in-flight edit (same ID) or its buffer. Rooms keep only the latest `500` revisions in memory to protect hot rooms from expensive server-side transforms. If a returning client's `base` is more than `500` revisions behind, the room returns `reject {reason: stale_base}`, and the client initiates a combined catch-up (`catchup {after: 1012, pending: B3:12}`):

1. The room checks whether `pending` (`B3:12`) already committed (waiting if it is currently in an in-flight batch). Suppose it committed at revision `N`.
2. The server composes missed revisions before `N` into one combined edit, and revisions after `N` into a second combined edit (or one combined edit if `pending` never committed).
3. The client transforms its unsaved local edits past the combined edit(s), marking `pending` acknowledged at `N`, and then sends remaining unsaved work with the current head revision as its base.

Composing both sides turns `5,000` offline edits against `20,000` missed revisions from `100 million` pairwise transforms into two large composed transforms.

> [!CAUTION]
> Composing missed revisions before transforming does not always produce the exact same result as transforming past each revision individually. Starting from `ab`, client edit `insert(0, "X")` transformed sequentially past `insert(1, "Q")` then `delete(0)` produces `XQb`, whereas transforming past their composition produces `QXb`. Therefore, the client must rebase locally and send the rebased edit with the current head as base; the room must never transform an old-base edit against a composed diff behind the client's back, or client and server will diverge.

Three other rejection cases require preserving user work safely:

- **`not_allowed`:** Switch the view to read-only while keeping unsaved text locally so the user can copy it out.
- **Offline > 30 days (revisions pruned):** Save local unsaved content and last synced content, load the current server head, and present a diff UI so the user selectively applies changes as fresh edits.
- **`invalid` or `too_large`:** Reload server head and offer the local text as an exportable copy.

For undo, each client records inverse edits for its own recent changes and transforms those inverses past every arriving revision so they always target the author's own text without undoing other people's work ([CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md#undo)).

---

## 5. Single-owner routing, leases, and fenced takeover

### Why stateless servers and bare consistent hashing fail

Scaling from one Document Server to hundreds introduces three failure modes:

1. **Split-brain ordering:** Routing Alice's and Bob's edits to two stateless servers lets both assign revision `1013` in memory, forking the document's history.
2. **Zombie owners during pauses:** Bare consistent hashing lets two servers briefly disagree on cluster membership during a rollout or GC pause. Server `S4` pauses while holding Bob's `B3:14`; server `S9` claims `d42` and moves on; `S4` wakes up and writes a stale revision.
3. **WebSocket drops on room moves:** Terminating WebSockets directly on Document Servers forces thousands of clients to reconnect every time a room moves or a server deploys, and makes a room send duplicate copies to the same client network.

### Separating edges from document servers and slot placement

Inkwell splits connection handling from document ownership using three elements:

- **Edge Servers:** Hold persistent client WebSockets, authenticate sessions, manage send queues, and cache the routing table. When a room moves from `S4` to `S9`, client WebSockets stay open on their Edge Server.
- **Virtual slots (`65,536`):** Every document maps deterministically to a slot via `hash(doc_id) mod 65,536` (`d42` hashes to slot `812`). Managing `65,536` slots instead of `8 million` individual documents keeps placement metadata small and fast to watch.
- **Placement Service:** Assigns every slot to one Document Server and mints a globally monotonic `epoch` number on every assignment (`812 -> (S4, 307)`).

#### Placement store and epoch key design

The Placement Service runs on a strongly consistent coordination store (**etcd** across 3 or 5 availability zones; ZooKeeper or Durable Objects are alternatives, as in [tldraw's sync template](https://tldraw.dev/docs/sync)). It serves a few hundred lease renewals/s, `65,536` slot mappings, and live watch notifications to Edge and Document Servers.

![Edge routing, Placement Service storage layout in etcd, and the doc_heads epoch gate. Step 1: 72 Edge Servers cache slot_owner and route d42 (slot 812) to Document Server S4. Step 2: S4 renews one 10-second server_lease every 3 seconds covering all its slots. Step 3: S4 passes epoch 307 to the Revision Log's doc_heads gate on every append.](assets/collaborative-editing/08-placement-and-store.svg)

**(1) Edge slot routing:** An Edge hashes `d42` to slot `812`, looks up `S4` in its watched local copy of `slot_owner`, and forwards the message. If its cache is stale, `S4` rejects with `not_owner`, prompting an immediate table refresh.

**(2) One lease per server, not per room:** Each of the `400` Document Servers renews a single `10-second` `server_lease` every `3 seconds` (`~133` renewals/s total, versus `2.7M/s` if each of `8M` rooms held its own lease). All `~164` slots owned by `S4` depend on that one lease.

**(3) Database epoch fencing:** Extend `doc_heads` from Section 4 with an `epoch` column (minted from etcd's single global counter so even moving `d42` to a dedicated server strictly increases `epoch`). Every Revision Log append now enforces:

```sql
UPDATE doc_heads SET head_rev = 1013
 WHERE doc_id = 'd42' AND epoch = 307 AND head_rev = 1012;
```

### Safe takeover from a paused owner

Suppose `S4` owns slot `812` (`epoch 307`), has committed revision `1015`, holds Bob's `B3:14` (`insert(8, "next ")`) in memory, renews its lease at `t = 0 s`, and freezes in a 15-second GC pause:

![Fenced takeover timeline: step 1, S4 freezes at 0 s holding B3:14 until its lease expires at 10 s; step 2, S9 receives slot 812 with epoch 312 at 10.5 s, writes epoch 312 to doc_heads BEFORE reading revisions through 1015; step 3, Bob resends B3:14 and S9 commits rev 1016; step 4, S4 wakes at 15 s and its epoch 307 append matches 0 rows and rolls back.](assets/collaborative-editing/09-takeover.svg)

**(1) Lease expires:** At `10 s`, `S4`'s lease expires. At `10.5 s`, the Placement Service reassigns slot `812` to `S9` with `epoch = 312`.

**(2) Fence before reading:** Before reading any revisions for `d42`, `S9` atomically writes `epoch = 312` into `doc_heads`:

```sql
UPDATE doc_heads SET epoch = 312
 WHERE doc_id = 'd42' AND epoch < 312
 RETURNING head_rev;   -- returns 1015
```

Once that update commits, no stale append from `epoch 307` can ever commit. Only then does `S9` load the latest snapshot and revisions through `1015`. (If the update hits zero rows, `S9` reads `doc_heads`: if it already wrote `312` on an earlier retried attempt, it drains any in-flight local append and proceeds; if `epoch > 312`, a newer owner took over and `S9` aborts.)

**(3) Client retry commits once:** Edges notify clients to reopen `d42` on `S9`. Bob's client resends `B3:14`, and `S9` commits it as revision `1016`. (Had `S4` committed `1016` right before step 2, `S9` would have read `1016`, recognized `B3:14`'s ID, and acknowledged `1016` without duplicating it.)

**(4) Zombie fenced out:** At `15 s`, `S4` wakes up and tries to append `B3:14` with `epoch = 307`. `doc_heads` holds `312`, so the update matches `0` rows, rolls back, and `S4` closes its room.

> [!WARNING]
> `S9` must record `epoch = 312` in `doc_heads` before reading the Revision Log. If `S9` read `1015` first, `S4` could still commit `1016` right after `S9`'s read, leaving `S9` serving stale text on a quiet document until its next append failed. [Figma](https://www.figma.com/blog/making-multiplayer-more-reliable/) enforces the same order using a lock table and strongly consistent reads taken only after acquiring ownership.

| Mechanism | Stored in | Guarantee provided | Limit |
| --- | --- | --- | --- |
| Server lease (`10 s`) | Placement Service (etcd) | Detects a stopped server so its slots can move | Cannot stop a paused server whose append arrives late |
| Monotonic `epoch` | `doc_heads` in Revision Log | Blocks a replaced room from committing any edit | Cannot detect a crashed server, or stop an idle old room from serving stale reads |

To close the idle-room loophole (where an old room never appends, so `doc_heads` never rejects it), Document Servers watch `slot_owner` and close rooms in moved slots immediately. If a partitioned server misses the watch and its lease expires, it stops opening new rooms, checks `doc_heads` before admitting any new client, and polls `doc_heads` every `30 seconds` for quiet rooms, closing any room whose epoch advanced ([Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)).

#### Planned deploys and Placement Service outages

During a rolling deploy, slots drain a few servers at a time: old rooms stop accepting new edits, flush pending batches, notify edges, and hand off to the new owner with a higher epoch. WebSockets stay open on the Edge and clients pause for under `1 second`.

If the Placement Service itself goes down, Document Servers cannot renew leases. Closing all `8 million` rooms on lease expiry would cause a total outage. Instead, already-open rooms continue committing because `doc_heads` still enforces their epochs; idle rooms continue their 30-second head-row check (`8M / 30 s ≈ 270K reads/s`, or `1,350 reads/s` per shard), and Edges continue routing via their cached table. During the outage, slots cannot move and servers with expired leases refuse to open cold rooms for editing (cold documents still open read-only from storage).

### Edge and document server fleet sizing

Compute fleet size from connections, memory, CPU, and crash blast radius:

```text
Edge Servers
  10M peak clients ÷ 200K conns/edge           = 50 servers (72 servers at 70% target)

Document Servers (naive CPU & RAM floor)
  Room memory   8M open rooms × 300 KB         = 2.4 TB (38 servers @ 64 GB room RAM)
  Transform CPU 1M edits/s × 100 µs            = 100 cores

Document Servers (blast-radius cap: ≤20,000 rooms/server)
  Active fleet  8M rooms ÷ 20,000 rooms/server = 400 servers (+ spare headroom for deploys)
  Per server    20,000 rooms, ~6 GB RAM, ~2,500 edits/s peak, ~164 slots
  Single crash  20,000 rooms reopened over 2 s = 10,000 snapshot reads/s + 10,000 log reads/s
```

Packing `210,000` rooms onto 38 machines would pause `210,000` documents on a single crash and hammer storage with `10×` the recovery load. Capping each server at `20,000` rooms spreads crash reads to just `50 reads/s` per Revision Log shard across `200` shards. Adding the `10 s` worst-case lease expiry, `0.5 s` reassignment, and `2 s` staggered reopening (prioritizing rooms with unsaved client edits) brings total server-failure recovery to `12–14 seconds`, inside the `15-second` NFR.

---

## 6. Snapshots, version history, and derived views

### Why unbounded log replay and rolling back `head_rev` fail

Three storage problems emerge as documents accumulate months of history:

1. **Slow cold opens:** Replaying `50,000` revisions on open blows past the `1-second` open target and overloads log shards during server failover.
2. **Destructive rollback corrupts live clients:** Restoring revision `1012` from `1015` by setting `head_rev = 1012` causes future edits to reuse revision numbers `1013..1015`, which clients already holding `1015` silently skip.
3. **Unsafe log pruning destroys the source of truth:** Deleting revisions older than 30 days frees expensive database space, yet if the snapshot supposed to replace them was corrupted or never persisted, the document is permanently lost.

### Snapshot and version storage layout

Snapshots and named versions are stored as immutable blobs in versioned Object Storage, indexed by two lightweight relational metadata tables partitioned by `doc_id`:

![Revision timeline, point-in-time replay, forward-only restore, and authoritative storage layout for snapshots and versions. Viewing Tuesday 3 pm replays snapshot 500 through rev 842; opening a cold room replays snapshot 1000 through 1015; restoring rev 1012 appends a diff as rev 1016. Below: snapshots keyed by (doc_id, generation, rev, hash) and versions keyed by (doc_id, version_id).](assets/collaborative-editing/10-history-and-snapshots.svg)

- **Object key format:** `snapshots/d42/3/1000-9f2c` (encoding document, generation, revision, and hash prefix). Each snapshot blob embeds both the full document state at that revision and the map of each `client_id`'s last committed `client_seq`, so retry deduplication keeps working after older revisions are pruned.
- **When snapshots are written:** A room writes a snapshot every `500` committed revisions (never including speculative uncommitted edits) and whenever a modified room closes. Uploading the blob happens before inserting the `snapshots` row; orphaned blobs from crashes before the row insert are swept after 7 days. Because committed revisions within a generation are immutable, even an old owner writing a snapshot for `rev 1000` produces a valid snapshot.
- **Point-in-time history:** To view `d42` at Tuesday 3 pm, the history service finds the last revision with `committed_at <= 3 pm` (`rev 842`), loads snapshot `500`, and replays `501..842` (using `user_id` on each row to attribute edits).
- **Forward-only restore:** To restore `rev 1012` from `1015`, the room computes a single diff operation changing `Ship on Friday 5pm!` back to `Ship Friday` (`keep 5, delete 3, keep 6, delete 5`) and appends it as `rev 1016`. Concurrent edits at `base: 1015` transform past `1016` normally, and revisions `1013..1015` stay intact so the restore itself can be undone.

#### Snapshot write sizing

```text
Close snapshots     200M opens/day × 50% modified  = 100M/day
Periodic snapshots  28B edits/day ÷ 500 revs       =  56M/day
Total writes        156M snapshots/day ÷ 86,400 s  ≈ 1,800 writes/s average
```

At `500` revisions between snapshots, cold opens replay at most `500 × 200 B = 100 KB`. Alert whenever any document exceeds `2,000` revisions past its latest snapshot.

### Verification before pruning, retention tiers, and derived views

A snapshot is merely a cache while all prior revisions remain in the Revision Log. The moment those revisions are deleted, that snapshot becomes part of the source of truth. Before pruning any revision past 30 days, an independent verifier replays from an already-checked earlier snapshot through the candidate snapshot's revision, confirms identical content hashes, sets `checked_at`, and keeps the snapshot in versioned object storage until a newer snapshot passes the same check. Inkwell never deletes a revision newer than the latest checked snapshot, even past 30 days.

| Age | Retained data | User capability |
| --- | --- | --- |
| Up to 30 days | Every revision + automatic session versions (created after 10 min idle) | Inspect any revision or exact timestamp; automatic offline merge |
| 30 days to 1 year | Named versions + at most 1 automatic version/day | Open and restore retained versions |
| Over 1 year | Named versions + 1 automatic version/month | Open and restore retained versions |

#### Derived views via CDC and Kafka

Full-text search, thumbnails, activity feeds, and mention notifications must never add latency to the live edit path. Change data capture (CDC) tails committed rows from the Revision Log into Kafka, partitioned by `doc_id` for per-document ordering ([Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)):

| Derived view | Source | Acceptable lag | Rebuild path |
| --- | --- | --- | --- |
| Room in memory | Latest snapshot + tail log | `0` while active | Load checked snapshot + replay tail |
| Search index & thumbnails | Kafka CDC events (debounced: wait 30 s idle, max 5 min) | Seconds to minutes | Read current document snapshot |
| Recent files & mention alerts | Kafka CDC events (idempotent on `doc_id, rev`) | Seconds | Replay retained revisions skipping sent IDs |

Skipping CDC events already superseded by a higher processed revision keeps search indexing cheap during active typing bursts.

---

## 7. Rich text, structured content, and visual boards

Inkwell runs both rich text documents (Google Docs) and spatial whiteboards (Figma/Miro) on the same rooms, slots, and revision log, differing only in their in-memory content model and merge rules.

### Rich text formatting, comments, suggestions, and blocks

Inkwell models a text document as a linear sequence of characters carrying attribute maps (such as `{bold: true}`). An edit traverses the sequence keeping, inserting, deleting, or applying attributes to spans (`format(5, 14, bold)` bolds indexes `5` through `13`).

#### Convergence is not enough: the concurrent formatting trap

Starting at revision `1015` (`Ship on Friday 5pm!`), Alice bolds `on Friday` (`format(5, 14, bold)`) while Bob concurrently inserts `next ` before `Friday` (`insert(8, "next ")`, committed first as `rev 1016`). Three transform rules illustrate the gap between convergence and user intention:

![Comparing three OT rules for concurrent bold formatting and insertion on "Ship on Friday 5pm!". Rule 1 (no growth) converges on every screen but leaves "next " plain, losing Alice's intent. Rule 2 (server-only growth) bolds "on next Friday" on the server while leaving "next " plain on Alice's client, breaking TP1 convergence. Rule 3 (bidirectional growth) makes both server and client bold "on next Friday".](assets/collaborative-editing/11-formatting.svg)

1. **No range growth (used by [Quill Delta](https://github.com/slab/delta)):** Satisfies TP1 (every screen matches), yet leaves `next ` unbolded inside Alice's bold phrase.
2. **One-way range growth:** Growing Alice's `format(5, 14, bold)` to `format(5, 19, bold)` on the server makes `on next Friday` bold there, while Alice's client (which already applied bold and transforms Bob's `insert` past it) leaves `next ` plain. Copies diverge and TP1 breaks.
3. **Bidirectional rule (Inkwell):** Growing a format range around an interior insert AND attaching that format attribute to an insert transformed strictly inside a formatted range keeps both copies identical and bolds `on next Friday`. (Google's [2010 Docs post](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs_22.html) describes range expansion; both directions are required for TP1.)

Three companion rules complete rich text OT: inserts at the exact start or end boundary of a range keep the typing editor's own formatting; concurrent different attributes (bold + red) both apply; concurrent conflicting values for the same attribute (red vs blue) resolve to the higher revision. Randomized property tests must verify both TP1 convergence and formatting intent across overlapping ranges, deletes, and boundary inserts.

#### Anchored comments, suggested edits, and blocks

- **Comments:** Inkwell stores comment metadata (`comment_id`, `author`, `quoted_text`, `body`, `resolved_at`) and attaches a distinct attribute `comment:c7` to the selected characters so overlapping comments move with edits automatically. Pasting strips comment marks; deleting all marked text leaves the comment anchored to its `quoted_text`; a cleanup job removes orphaned comments whose mark edit never committed after `30 days` (allowing offline marks to arrive).
- **Suggested edits:** Suggesting mode tags inserted characters with `suggest_insert:s3` and keeps proposed deletions tagged with `suggest_delete:s3`. If one reviewer accepts `s3` while another rejects `s3` using raw client edits, the document can lose both the original and replacement text. Instead, clients send a `resolve_suggestion(s3, accept|reject, base)` command; the room serializes the resolution, generates the atomic edit once, rejects the second reviewer as already resolved, and rejects stale bases if `s3` changed.
- **Line breaks, blocks, and tables:** Storing paragraphs via line-break characters lets normal index transforms handle Enter presses seamlessly. Block-tree editors (such as [Notion](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts)) must carry text identity across block splits so concurrent typing in the second half still routes to the new block. Tables assign stable IDs to rows, columns, and cells so concurrent delete-row vs edit-cell follows one deterministic rule regardless of arrival order.

### Visual boards: per-property LWW, two-layer local state, and large canvases

On board `w9`, sticky note `N5` (`A7-204`, created offline using `client_id + counter`) sits at `(100, 80)` inside frame `F2` at revision `57`.

#### Per-property LWW and atomic compound fields

If Alice moves `N5` (`pos`) while Bob recolours it (`color`), both edits touch distinct properties and both survive. If both move `N5`, the higher revision's `pos` wins. Compound properties that must stay coherent are grouped into single atomic fields: `pos: {x, y}` prevents mixing Alice's `x` with Bob's `y`, and `place: {parent, order}` keeps parent frame and z-order consistent ([Figma](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/)). Moving 30 selected shapes commits as one atomic revision. When users need simultaneous typing inside a sticky note's text, that text field runs OT through the same board room.

#### Preventing flicker with a two-layer client model

Suppose Alice drops `N5` at `(400, 120)`. Before her edit commits as revision `59`, Bob's move to `(250, 300)` arrives as revision `58`. Applying `58` directly to Alice's canvas makes `N5` jump to Bob's spot and snap back 50 ms later.

![Two-layer client state for note N5 on board w9: step 1 puts (400, 120) in Alice's local layer over server (100, 80); step 2 updates server layer to Bob's rev 58 (250, 300) without flickering Alice's screen; step 3a clears local layer on rev 59 ack leaving (400, 120); step 3b clears local layer on rejection, revealing (250, 300).](assets/collaborative-editing/12-board-layers.svg)

Each client maintains a server layer (latest committed value) and a local layer (unacknowledged local edits). Rendering prefers the local layer whenever present; incoming revisions still update the server layer underneath so a rejected edit falls back cleanly to `(250, 300)`. If Alice moves `N5` a second time before `59` commits, `59`'s ack updates the server layer while leaving her newer local move undisturbed.

#### Deletes, parent cycles, and fractional ordering

- **Deletes and cascades:** Editing an already-deleted object returns `object_deleted` (for multi-object batches, the room drops only the deleted object's delta and reports it in the ack). Deleting frame `F2` deletes all its children in the same revision; the deleting client caches the removed subtree locally so undo recreates it under the same IDs.
- **Preventing parent cycles:** If Alice moves `F1` into `F2` while Bob moves `F2` into `F1`, the room detects the cycle and rejects the second move.
- **Fractional indexing:** Each child's `order` is a lexicographic string placed between neighbors (such as `"aV"` between `"a"` and `"b"`), so reordering one shape modifies one property. If two clients pick `"aV"` concurrently under the same parent, the room assigns the second a distinct string between `"aV"` and `"b"` and returns it in the ack ([Figma](https://www.figma.com/blog/realtime-editing-of-ordered-sequences/)). If repeated inserts lengthen strings past a threshold, the room rebalances that parent's children in one revision.

#### Ephemeral drag previews and viewport partial loading

Dragging a shape emits `60` positions/s, and a 100,000-object board weighs `~50 MB` (`500 B/object`). Two mechanisms keep boards fast:

![Left: dragging N5 sends lossy presence previews at up to 10/s (0 revision log writes) and commits a single set(N5, pos) revision only on drop. Right: on a 100,000-object board, the room tracks Alice's viewport via a spatial index and streams only visible objects (Frame F2, N5) plus off-screen dependency N8 required to draw an attached arrow, skipping unrelated N41.](assets/collaborative-editing/13-drag-and-viewport.svg)

1. **Drag previews stay out of the log:** During a drag, the client sends ephemeral `preview` coordinates via presence (capped at `10/s`, newest replaces oldest). Dropping `N5` commits one `set(N5, pos = (400, 120))` revision; disconnecting mid-drag expires the preview cleanly back to `(100, 80)`.
2. **Spatial viewport + dependency graph:** Large board snapshots are partitioned by page and spatial tiles. The room maintains a spatial index and each client's subscribed viewport, sending object state transitions when items cross the boundary (outside→inside sends the full object; inside→outside sends a remove message unless a visible object depends on it). Because a visible arrow on `N5` points to off-screen `N8`, the room includes `N8` in Alice's dependency set (similar to [Figma's dynamic page loading](https://www.figma.com/blog/speeding-up-file-load-times-one-page-at-a-time/), which cut slowest load times by `33%` and client memory nodes by `70%`). Messages carry revision ranges so skipped off-screen edits never look like revision gaps.

---

## 8. Presence, busy documents, and live access control

### Why saving pointers and naive per-edit broadcast saturate the cluster

From Section 2's sizing, two amplification traps hit active rooms:

1. **Pointer storms:** Twenty collaborators moving pointers at `60 Hz` generate `22,800 messages/s` (`594,000/s` with `100` collaborators). Writing pointers to the Revision Log would overwhelm shards with disposable state.
2. **Busy-document fan-out (`d7`):** With `100` editors (`20` typing at `5 edits/s` = `100 edits/s`) and `5,000` viewers, the room commits `100 edits/s` comfortably via Section 4's batching, yet naive fan-out requires `100 × 5,100 = 510,000 messages/s`.

### Ephemeral presence, revision-anchored cursors, and 100 ms frames

Presence (online roster, text cursors, selections, pointers, viewports, drag previews) lives exclusively in room memory and is never persisted to the Revision Log or snapshots.

In text documents, a cursor index has meaning only relative to a specific revision. Bob's cursor at index `8` in revision `1015` sits just before `Friday`:

![Bob sends cursor 8 anchored to revision 1015 ("Ship on |Friday 5pm!"). Alice has already applied revision 1016 inserting "next " at index 8, so Alice's client transforms Bob's cursor from 8 to 13, keeping it right before "Friday". If Alice were still at 1014, her client would hold the cursor until 1015 arrived.](assets/collaborative-editing/14-presence.svg)

- If an incoming cursor's revision is behind the receiver, the receiver transforms the cursor (and selection endpoints) past intervening committed revisions and its own unsaved local edits using one consistent tie-break side (attach left or right).
- If the cursor is ahead of the receiver, the client holds only the latest cursor per user until that revision arrives (or drops it if the gap is too wide).

To crush pointer amplification, the room coalesces presence updates (keeping only each user's newest position) and emits at most one presence frame every `100 ms` (`10 Hz`), sent once per Edge Server:

| Presence strategy | 20 active users | 100 active users |
| --- | ---: | ---: |
| Naive `60 Hz` pairwise messages | `22,800 msgs/s` | `594,000 msgs/s` |
| Unframed `10 Hz` pairwise messages | `3,800 msgs/s` | `99,000 msgs/s` |
| `100 ms` coalesced frames (`10 frames/s`) | `200 msgs/s` | `1,000 msgs/s` |

Even framed, `100` pointers × `20 B` × `10/s` × `100` clients consumes `~16 Mbit/s`, so each client renders at most the `50` nearest cursors (showing the rest as a roster count; viewers never broadcast pointers). Presence shares the WebSocket with edits on a separate lower-priority queue: full presence queues overwrite older positions silently, whereas edits never drop individual revisions. Clients refresh presence every `10 s` and rooms evict silent clients after `30 s` (matching [Yjs awareness](https://docs.yjs.dev/api/about-awareness)) to handle sudden edge crashes.

### Scaling busy documents (`d7`) and large documents

Three levers compress `d7`'s fan-out by `85×` without splitting document order:

![Busy document d7 fan-out compression: step 1 sends one copy per Edge Server (at most 72 copies instead of 5,100); step 2 delivers 100 ms revision frames containing individual revisions to 100 editors (1,000 msgs/s); step 3 delivers 1-second composed diffs to 5,000 viewers (5,000 msgs/s), dropping total outbound traffic from 510,000 to 6,000 msgs/s.](assets/collaborative-editing/15-busy-document.svg)

**(1) One copy per Edge:** The room sends each update once to each Edge hosting at least one client in `d7` (at most `72` copies across the edge fleet); Edges fan out locally to sockets.

**(2) `100 ms` frames for editors (`1,000 msgs/s`):** Editors hold unsaved local edits and must receive every individual revision in order to transform against them. Grouping each `100 ms` window into one WebSocket frame caps delivery at `100 × 10 = 1,000 msgs/s` (author `ack`s bypass framing so typing never stalls).

**(3) `1 s` composed diffs for viewers (`5,000 msgs/s`):** Viewers hold zero unsaved edits, so the room composes each second's revisions into a single diff, cutting viewer delivery to `5,000 × 1 = 5,000 msgs/s`. When a viewer is promoted to editor, the client catches up to the latest revision before joining the editor stream.

Additional guardrails protect noisy and huge documents:

- **Beyond 5,000 viewers:** Cap live editors at `100` (additional editors join read-only until a slot opens). Serve audiences larger than `5,000` via a CDN-cached read-only snapshot refreshed every few seconds (guarded by short-lived signed links for private docs; Google similarly recommends [Publish to the web](https://support.google.com/a/users/answer/9305685) past 100 viewers).
- **Slow clients and abusive bursts:** Each client gets a `1 MB` edit send queue on its Edge; filling it disconnects the slow client so it reconnects and catches up instead of blocking healthy peers. Rate-limit clients to `20 edits/s` and `1 MB/edit` (large Find-and-Replace stays atomic under `1 MB`). If `d7` crowds neighbors on `S4`, the Placement Service moves `d7` to a dedicated Document Server under a higher epoch.
- **Why one document stays in one room:** Splitting `d7` across two rooms creates two independent revision orders and forces cross-room distributed transactions for Find-and-Replace, restores, or cross-section moves without reducing client fan-out. Independent sub-documents (board pages or spreadsheet sheets) can own separate rooms; moving an object across pages uses a retryable four-step saga under one `move_id` (mark source locked → create hidden destination copy → delete source → reveal destination).
- **Large text indexing:** Linear array scans choke at `1 million` characters; rooms store document text in a balanced rope or piece tree (augmented with subtree character counts) for `O(log n)` index lookup and edits, while clients virtualize rendering to the visible viewport.

### Live access revocation, edit validation, and history purge

Checking permissions only at `open` violates the `5-second` revocation NFR. Inkwell combines push invalidation with fail-closed expiring leases:

| Role | Allowed actions |
| --- | --- |
| Viewer | Open and receive current document updates |
| Commenter | Viewer rights + suggested edits + own comment marks |
| Editor | Commenter rights + direct edits + version history and restore |

When Bob's role changes, the Permission Service commits the change and pushes a versioned invalidation event to `d42`'s room (normally `< 5 s`). The room immediately rejects Bob's edits (or, if view access was revoked, halts updates and instructs Bob's Edge to close the socket). Every cached role check in the room also carries a `60-second` TTL and a monotonic permission version (preventing stale responses from overwriting a newer revocation). If a push event drops or the Permission Service goes down, existing room checks fail closed as their 60-second TTLs expire and new opens are refused. If even a 5-second overlap for an in-flight commit is unacceptable for strict tenants, check the permission version inside the Revision Log append transaction.

Every edit stored in the log will be replayed by every future room and client, so the room validates syntax, index bounds, role permissions, object IDs, parent links, and size limits before committing; clients treat all text and URLs as untrusted to block XSS.

For compliance or secret purges (such as a pasted password that lingers in history): stop edits on the document, write a scrubbed snapshot and start a new generation (Section 9), delete or rewrite affected revisions, snapshots, versions, comment quotes, Kafka topics, object versions, and backups (or document expiry windows where immediate deletion is impossible), rebuild derived views, require manual review for offline old-generation edits so they never re-introduce the secret, and record an audit entry excluding the purged text.

---

## 9. Multi-region failover and the CRDT alternative

### Home regions, async replication, and preventing dual-region writes

Users connect to their nearest Edge Server globally, while each document belongs to one home region (which can migrate with a brief pause if most active editors relocate). Inkwell replicates `doc_heads`, `revisions`, and `snapshots` asynchronously to standby Region B:

| Cross-region replication | Edit latency impact | If Region A is lost |
| --- | --- | --- |
| Asynchronous (Inkwell default) | `0 ms` added to commits | Up to a few seconds of recently acknowledged edits may be missing in Region B |
| Synchronous 2-region commit | `+10–20 ms` inter-region RTT per batch | Zero acknowledged edits lost (`RPO = 0`) |

Region B opens a document only from a snapshot for which every subsequent revision up to its replicated head has arrived.

Because Region B holds its own copy of `doc_heads`, bumping Region B's epoch cannot fence a partitioned-but-alive Region A. Both regions therefore share a home-region lease backed by a three-region consensus group (matching [Object Storage](08-object-storage.md#replicating-to-another-region)). Region A stops accepting appends safely before its lease expires; Region B waits for the lease expiry plus a clock-skew margin before recording a new epoch and opening rooms.

### Generations and recovering clients ahead of Region B

Suppose Region A acknowledged revisions `1014` and `1015` before dying, while Region B received only up to `1013`. Alice and Bob already display `1015`. If Region B simply appends a fresh edit as revision `1014`, Alice and Bob will silently discard it because they already hold a `1014`.

To separate diverged histories cleanly, Inkwell adds a `generations` table (`PK (doc_id, generation) -> base_rev`), tracks `generation` in `doc_heads`, and includes `generation` in every client `open` handshake.

![Multi-region failover from Region A (gen 3, rev 1015) to Region B (replicated up to 1013). Step 1: Region A's 3-region home-region lease expires plus clock skew. Step 2: Region B runs a 30-second read-only recovery window accepting client-cached 1014 and 1015 verified by server-shared MACs. Step 3: if both recover, gen 4 starts after 1015 seamlessly; if a gap remains, gen 4 starts after 1013 and clients ahead of 1013 enter manual diff review.](assets/collaborative-editing/16-region-failover.svg)

**(1) Lease fence:** After Region A's 3-region lease expires plus skew margin, Region B takes ownership with a new epoch.

**(2) 30-second MAC-verified client recovery:** During normal operation, every committed revision broadcast and `ack` includes a full record signed with a message authentication code (MAC) using a secret key shared only between Regions A and B. Clients cache the last 5 minutes of signed revisions. Upon failover, Region B holds the document read-only for `30 seconds` while clients reconnect and submit cached signed records. Region B verifies each MAC (covering doc, generation, rev, edit ID, author, timestamp, and op) and appends valid missing revisions strictly in order, stopping at the first gap.

**(3) Starting generation 4:**
- **Full recovery:** If both `1014` and `1015` verify, generation `4` starts at `base_rev = 1015` and every connected client resumes editing without data loss.
- **Partial or no recovery:** If a gap remains (for example, all clients holding `1014` are offline, or only viewers with composed diffs connected), generation `4` starts at `base_rev = 1013`. Clients at `<= 1013` migrate smoothly. Any client ahead of `1013` never discards its screen; it saves its local copy, shows a diff against Region B, and lets the user apply chosen changes as fresh edits under a fresh `client_id` (preventing skipped-sequence rejections).

If Region A later returns, its uncopied tail stays quarantined for manual review (deduplicated by edit ID first) and is never auto-merged into generation `4`.

### When to use a CRDT instead of server-ordered OT

Replace server-ordered OT with a text CRDT (such as Yjs or Notion's RGA/Peritext) when any of three triggers applies: devices must merge peer-to-peer without a central server, document bodies are end-to-end encrypted so servers cannot read them, or a proven CRDT library already integrates with your editor.

| Aspect | Inkwell with OT | With a text CRDT (Yjs model) |
| --- | --- | --- |
| Sync metadata | Scalar `base` revision number | Compact state vector + delete set |
| Concurrency rule | Single room transforms late edits in one order | Any peer merges updates in any order |
| Multi-server writes | Strictly one fenced owner per document | Multiple servers can accept updates if they exchange all of them |
| Server validation | Direct inspection of compact operations | Requires running the CRDT engine (impossible under E2EE) |
| Formatting | Bidirectional OT transform rules | Character-ID anchored formatting (such as Peritext) |

![CRDT state-vector sync: step 1 exchanges compact state vectors between Alice (A7:31, B3:11) and Sync Server (A7:30, B3:12); step 2 uploads Alice's missing A7:31, which the server persists durably before acking; step 3 sends Bob's missing B3:12 to Alice so both converge without central revision ordering.](assets/collaborative-editing/17-crdt-sync.svg)

**(1) State-vector exchange:** Alice and the server exchange compact logical-clock summaries (plus delete sets for tombstones in [Yjs](https://docs.yjs.dev/api/document-updates)) to compute exact missing deltas.

**(2) Persist before ack:** The server saves uploaded binary updates durably before acknowledging them; when multiple servers share a document, background anti-entropy must reconcile missed pub/sub messages.

**(3) Binary storage rules:** Store raw CRDT binary snapshots and updates. Never reconstruct a live CRDT from plain JSON, because regenerating fresh character IDs duplicates the entire document when an old client syncs ([Hocuspocus persistence warning](https://tiptap.dev/docs/hocuspocus/guides/persistence)). When compacting updates into a snapshot, track the exact set of merged update IDs before deleting old rows (an earlier storage ID can commit concurrently), and never strip library deletion markers manually.

Even with a CRDT, access revocation, tenant quotas, presence, and E2EE key rotation still need server coordination, which is why systems like [tldraw](https://tldraw.dev/docs/sync) and [Hocuspocus](https://tiptap.dev/docs/hocuspocus/guides/scalability) still route each document to one server room. Under E2EE, servers validate only sender identity and byte size, clients produce encrypted snapshots, and removing a collaborator rotates the encryption key for future edits while older keys remain needed for history.

---

## 10. Full evolved architecture and end-to-end lifecycle

Every component introduced across Sections 3 through 9 now fits into three clean planes:

![Full evolved collaborative editing architecture across three planes. Edge and Client Plane: 10M clients connect via WSS to 72 Edge Servers caching slot maps and splitting edit, viewer-diff, and presence queues. Stateful Rooms and Control Plane: 400 Document Servers (20,000 rooms each) coordinate with etcd Placement Service (65,536 slots, 10 s server leases) and Permission Service (5 s push, 60 s fail-closed TTL). Storage, Derived, and Multi-Region Plane: epoch-fenced appends commit to 200 3-AZ Revision Log shards, checked snapshots and 2 PB versions live in Object Storage, CDC feeds Kafka for derived workers, and async replication plus a 3-region home lease protects Region B failover.](assets/collaborative-editing/18-full-architecture.svg)

**(1) Live edit path:** Alice's client displays `on ` locally in `< 16 ms`, persists `A7:31` in IndexedDB, and sends it over WebSocket to her Edge Server. The Edge hashes `d42` to slot `812`, routes it to `S4`, and `S4`'s room validates Alice's live role, transforms concurrent edits, and queues `A7:31` into its next group-commit batch.

**(2) Fenced durable commit:** `S4` sends a single-shard conditional transaction (`epoch = 307` and expected `head_rev`) through the epoch gate to Revision Log Shard `42` (3-AZ majority commit, `~10 ms`). Once committed, `S4` acknowledges `A7:31` with a MAC-signed record and sends one copy per Edge; Edges emit `100 ms` frames to editors and `1 s` composed diffs to viewers.

**(3) Snapshots, media, and derived pipelines:** Every `500` revisions and on room close, `S4` writes snapshots to Object Storage (media uploads bypass rooms entirely via presigned URLs). Independently, CDC tails committed revisions into Kafka keyed by `doc_id` for debounced search indexing, thumbnails, and mention alerts.

**(4) Failures and failover:** If `S4` crashes, etcd reassigns slot `812` to `S9` under `epoch 312` within `10.5 s`; `S9` fences `doc_heads` before reading the log, recovering all `20,000` rooms within `12–14 s`. If Region A disappears, Region B waits out the 3-region home-region lease, runs the `30 s` MAC-verified recovery window, and opens generation `4`.

### Consistency summary by component

| Component | Guarantee | Behavior during outage |
| --- | --- | --- |
| Revision Log | Single total order per doc; 3-AZ majority commit | Edits buffer locally on clients; open rooms serve read-only until role TTLs expire |
| Document Room | Only current fenced epoch can commit; stale room closes within 30 s | Reopens on healthy server from checked snapshot + log in `12–14 s` |
| Client | Immediate local echo; exact match once synced with empty local queue | Keeps pending edits durably in IndexedDB |
| Viewers' stream | Ordered, up to `~1 s` behind head | Reconnect and catch up |
| Placement table | Eventually consistent cache on Edges; strongly consistent in etcd | Existing rooms keep committing; cold docs open read-only |
| Snapshots | Exact for one committed revision; verified before log pruning | Replay longer revision tail |
| Access checks | `≤5 s` push, `≤60 s` hard fail-closed expiry | Refuse new opens; expire active access at 60 s |
| Presence | Best-effort latest state (`100 ms` frames, `30 s` timeout) | Drops gracefully without affecting document state |
| Derived search | Seconds to minutes behind committed log | Rebuilds from current snapshots |
| Region B DR | Asynchronous (`~seconds` lag) unless sync mode enabled | Wait for 3-region lease expiry + MAC recovery + new generation |

---

## 11. Failure modes, evolution, cost model, and team boundaries

### Operational failure modes and runbook

| Observed symptom | First checks | Recovery and prevention |
| --- | --- | --- |
| **Document server stops** | Lease expiry time in etcd, slot reassignments, room reopen rate | Clients keep typing and resend unacked edits once rooms reopen (`12–14 s`). If `>15 s`, inspect snapshot latency, reopen concurrency, or tails `>500` revs. |
| **Stale-epoch append rejections** | Verify old room closed and Edges refreshed `slot_owner` | A few rejections during moves are expected. Continuous flapping points to GC pauses, failed lease renewals, or placement bugs. Never disable the epoch check. |
| **Duplicate text after reconnect** | Compare `(client_id, client_seq)` on the two committed rows | Different IDs = client bug regenerating ID on retry; identical IDs = missing DB unique index. Fix with a forward delete, never by editing log rows. |
| **One client's screen diverges** | Content-hash mismatch alert; capture client's recent revs + unsaved edits | Replay from last matching hash with identical client/server builds to find the OT bug; disable faulty client build. Reloading fixes one screen, not the bug. |
| **Document fails to open (poison rev)** | Identify failing revision (e.g., `rev 1187`) across releases | Try prior release; if compatible, restore deterministic apply semantics. Never delete `1187` in place; if unrecoverable, serve `1186` read-only, archive log, start a new generation after `1186`, and manually review later edits. |
| **Revoked user keeps editing** | Compare Permission Service commit time, room push receipt, and 60 s TTL | Check for open-only checks, unversioned role caches overwriting revocations, or stale group caches. |
| **Offline edits stuck on "Saving"** | Inspect `reject` reason (`stale_base`, `not_allowed`, pruned log) | Trigger combined catch-up for `stale_base`, preserve local copy for `not_allowed`, show diff UI past 30 days. Never wipe local edits on rejection. |
| **Busy document slows everyone** | Break latency into room queue, DB append batch, and Edge queue | Tune group-commit batching, verify `100 ms` editor frames and `1 s` viewer diffs, isolate noisy room onto a dedicated server. |
| **Boards stutter or shapes jump** | Check pointer rate, edit vs presence queue separation, client layer precedence | Enforce `100 ms` coalesced presence frames and cursor cap (`50`); ensure unacked local layer overrides server layer until ack/reject. |
| **Document opens grow slower** | Measure `head_rev - latest_snapshot_rev` | Snapshot writer is failing; alert past `2,000` revs, fix writer, backfill largest gaps first, and keep log pruning paused until verified. |
| **Deploy pauses many documents** | Count slots draining concurrently and log/snapshot read queues | Drain fewer servers at once, pace room reopens, and add jittered client reconnect backoff. |
| **Edits vanish after region failover** | Compare client `(generation, rev)` against Region B `base_rev` and lag | Run 30 s MAC recovery; send unrecovered clients to manual diff review with new `client_id`. Lower replication lag or enable sync 2-region commits for strict tenants. |

<details><summary>Self-check: An old room has connected viewers, but nobody is typing. How do they reach the new owner if an Edge misses the placement update?</summary>Because nobody appends, `doc_heads` never rejects the old room. However, once the old server's lease expires, every quiet room polls its `doc_heads` row every 30 seconds, observes the higher epoch written by the new owner, and closes itself, forcing the Edge to reconnect those clients to the new owner.</details>

#### Core telemetry

Monitor edit-to-ack and edit-to-collaborator p99 latency, oldest unsaved edit age reported by connected clients, content-hash mismatch count (target `0`), rejected edits/appends by reason, room open latency and revisions-since-snapshot gap, Edge send-queue depth and forced disconnects, cached access-check age, and Region B replication lag. Never log plaintext document content in metrics or standard logs; restrict and auto-expire any captured divergence debug payloads.

### Growth stages and live migrations

Add architectural layers only when measured triggers justify the operational complexity. Keep `(doc_id, rev)`, stable client edit IDs, and the `doc_heads` row from day one so core identifiers never change across stages.

![Four-stage schematic growth staircase: Stage 1 single server and DB upgrades on open latency and crash blast radius to Stage 2 edges, 65K fenced slots, snapshots, and 200 shards; upgrades on 60 Hz pointers and 5K-viewer fan-out to Stage 3 boards, presence frames, viewer diffs, and 5 s auth push; upgrades on regional DR and E2EE to Stage 4 multi-region generations and optional CRDT.](assets/collaborative-editing/19-growth-stages.svg)

#### Four zero-downtime live migrations

1. **Whole-document saves to revision log:** Give each document a `mode` (`whole -> migrating -> revisions`). Flipping to `migrating` stops legacy saves inside the legacy save transaction. Import the latest body as revision `0`, write and verify a snapshot, and switch to `revisions`. Legacy clients save any unsaved local text before reloading so users can compare diffs. Rollback is trivial before the first revision commits; afterward it requires halting edits and exporting back (impossible once revision-only features like comments exist).
2. **Rolling out `epoch` fencing safely:** Pass `epoch` on every append in log-only mode while single-owner routing is static. Once `100%` of appends carry valid epochs, enforce `AND epoch = ?` in the database update. Enable automated slot failover only after enforcement is live. Rollback requires disabling failover and returning to a single writer first.
3. **Evolving the edit format (`format` v1 to v2):** Deploy read support for format `2` (such as tables) across rooms, clients, history, and derived jobs first. Clients advertise supported formats on `open`; outdated clients open format-2 documents read-only until upgraded. Gate format-2 writes behind a per-document feature flag; rolling back flips only the write flag while keeping read support permanently for historical logs and offline clients.
4. **Migrating a document type from OT to CRDT:** Deploy dual-format support across clients, rooms, history, and export. Per document: pause edits and flush connected clients' unsaved work; convert the latest revision once on the server into binary CRDT state (client-side conversion would mint conflicting IDs and duplicate text); verify formatting and comments; start a new generation in CRDT format; retain the old OT log for history and send returning offline OT edits through diff review.

### Cost model

| Component | Primary cost driver | At Inkwell's target scale | Main optimization lever |
| --- | --- | --- | --- |
| Revision Log | Daily edits × row size × 30d × 3 AZs | `28B/day`, `504 TB` across `~200` shards | Solo-typing batching (`2 s` cuts log & shards by `3.6×`) |
| Document Servers | Open rooms ÷ blast-radius cap | `8M` rooms on `400` servers (`20K` each) | Idle-room eviction timeout and per-server room cap |
| Edge Servers | Peak concurrent WebSockets + egress | `10M` conns on `72` servers | Presence/viewer framing and idle connection timeouts |
| Saved versions | Stored docs × retained versions × size | `2 PB` logical (before object redundancy) | Retention thinning policy and delta-compressed versions |
| Snapshots | Changed room closes + periodic interval | `156M` writes/day (`1,800/s`) | Raising revision interval (trades faster writes vs slower opens) |
| Busy-doc delivery | Active editors + viewers × update rate | `6,000 msgs/s` vs `510,000` on `d7` | Per-edge multicast, `100 ms` editor frames, `1 s` viewer diffs |

Marginal sensitivity numbers:

- Adding `1 million` edits/day kept 30 days across 3 zones adds `1M × 200 B × 30 × 3 = 18 GB`.
- Disabling solo batching expands the 30-day log `3.6×` to `1.8 PB` and `~700` shards.
- Keeping one extra `50 KB` saved version per document adds `2B × 50 KB = 100 TB` logical storage.
- Halving the blast-radius cap to `10,000` rooms/server doubles the Document Server fleet to `800` servers while halving crash impact.
- OT pays ongoing engineering cost (testing `N²` transform rules for every new feature); a CRDT pays storage and compute overhead for character IDs and tombstones.

### Team boundaries

| Team | Owns | Explicit contract |
| --- | --- | --- |
| Edge & Connectivity | Edge servers, TLS/WebSockets, auth handshake, slot cache, send queues | Delivers messages in order per connection; never inspects or mutates edit payloads |
| Editing Platform | Rooms, presence frames, slot placement, Revision Log, snapshots, multi-region failover | `open`, `edit`, `catchup`, `content_at(doc, generation, rev)` |
| Editor & Merge Engine | Text/board schemas, OT/LWW rules, edit validation, client editor SDK | Single shared `apply`, `transform`, and `validate` contract + cross-platform TP1 test suite |
| History & Governance | Saved versions, retention thinning, restore, secret purge | `versions(doc)`, `restore(doc, rev)`, `purge(doc)` |
| Permissions | Roles, group inheritance, share links, push invalidation | `check(user, doc) -> (role, version, expiry)` + versioned revocation events |
| Search & Notifications | CDC consumers, search index, thumbnails, mention alerts | Read-only Kafka consumers; zero write access to the Revision Log |

Two hard organizational boundaries protect correctness: one team owns each merge rule on both client and server (splitting them lets asymmetric releases break convergence), and only rooms append to the Revision Log (even restores and purges flow through the room contract).

### Comparing real systems

| System | Merge model | Ordering & ownership | Primary storage |
| --- | --- | --- | --- |
| Google Docs ([2010](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html)) | OT (growing style ranges) | Central revision log; one unacknowledged edit in flight per client | Revision change log |
| Figma ([2019](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/), [2022](https://www.figma.com/blog/making-multiplayer-more-reliable/), [2024](https://www.figma.com/blog/speeding-up-file-load-times-one-page-at-a-time/)) | Per-property LWW + fractional indexes + dynamic page loading | Single process per file; lock table checked on journal writes | Async DynamoDB journal + S3 checkpoints every `30–60 s` |
| Notion ([blocks](https://www.notion.com/blog/data-model-behind-notion), [text](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts)) | RGA text CRDT + Peritext formatting | Server validates/commits whole block transactions | Block records |
| Microsoft [Fluid Framework](https://fluidframework.com/docs/concepts/tob/) | Client-side merge over total-order broadcast | Ordering service numbers and broadcasts ops | Operation log + [summaries](https://fluidframework.com/docs/concepts/summarizer/) from an elected client |
| Yjs + [Hocuspocus](https://tiptap.dev/docs/hocuspocus/guides/persistence) | State-vector CRDT | Order-independent merge; Hocuspocus routes by document ID | Raw Yjs binary updates and snapshots |

Public posts span different years and omit internal details (Google has not published its room placement protocol; Figma's journal post does not state whether collaborators see changes pre-journal). Present Inkwell's design as explicit engineering choices rather than claims about those products' current internals.

---

## 12. Canonical prompts, quick reference, and check yourself

### Canonical interview prompts

| Prompt | How the design adapts |
| --- | --- |
| **Google Docs** | Core design in Sections 3–8: server-ordered OT, one edit in flight, bidirectional formatting, comments/suggestions, fenced rooms, and version history. |
| **Figma / Miro** | Emphasize Section 7–8: per-property LWW, atomic `pos`/`place`, two-layer flicker-free local state, cycle rejection, fractional indexing, 10 Hz drag previews, and viewport/dependency partial loading. |
| **Notion / Wiki** | Tree of blocks with stable IDs; address concurrent typing during block split, parent cycles, inherited page permissions, and offline CRDT sync. |
| **Collaborative spreadsheet** | Assign permanent `row_id` and `column_id` so cell keys `(row_id, col_id)` survive row inserts; LWW per cell; formula engine tracks dependency DAG per revision and rejects cycles. |
| **Code interview editor** | Plain text OT, shared cursors, replay history; execute code inside an isolated sandbox tagged with the exact revision executed. |
| **Overleaf (multi-file LaTeX)** | Separate revision log per file; every compile pins a manifest of exact file revisions so builds never mix inconsistent timestamps. |
| **Offline-first notes** | Use a CRDT (Section 9) if devices sync peer-to-peer or with E2EE; if server-mediated, benchmark OT vs CRDT on maximum offline duration. |

### 90-second recap and key numbers

Spoken summary: separate WebSocket Edge Servers from stateful Document Servers so each open document runs in one in-memory room routed through `65,536` virtual slots in etcd. Clients echo local typing immediately, keep at most one edit in flight in browser storage, and retry under a stable `(client_id, client_seq)`. The room validates roles and structure, runs server-ordered OT for text (or per-property LWW for boards), pipelines up to `50` edits per `10 ms` 3-AZ transaction into a sharded Revision Log, and commits before acknowledging or broadcasting. Every append checks both `head_rev` and the room's monotonic `epoch`; on server failure, a new owner writes its higher epoch to `doc_heads` before reading the log, fencing paused zombies and recovering within `12–14 s`. Cold opens replay a verified snapshot plus at most `500` tail revisions; restores append a forward diff. Ephemeral presence runs in `100 ms` lossy frames, busy documents split into `100 ms` editor frames and `1 s` viewer diffs (`85×` reduction), access revocation combines `5 s` push with `60 s` fail-closed expiry, and regional failover pairs a 3-region home lease with `30 s` MAC-verified client recovery into a new generation.

| Parameter | Value in this design |
| --- | --- |
| Daily keystrokes → edits | `100B` keystrokes/day → `28B` edits/day (`324K/s` avg, `1M/s` peak with 2 s solo batching) |
| Connections & Edges | `10M` peak clients on `72` Edge Servers (`200K` conns/edge @ 70% target) |
| Rooms & Document Servers | `8M` open rooms on `400` servers (`≤20,000` rooms/server for blast radius) |
| Revision Log | `200 B/row`, `168 TB/copy` (`504 TB` across 3 AZs for 30d), `200` shards |
| Snapshots & versions | `100 TB` live, `2 PB` saved versions (logical), `156M` snapshot writes/day (`1,800/s`) |
| Group-commit append | `~10 ms` 3-AZ commit, up to `50` edits/tx (`5,000 edits/s` per doc) |
| Placement & recovery | `65,536` slots, `10 s` per-server lease (renew `3 s`), `12–14 s` recovery (`15 s` NFR) |
| Offline window | `30 days`; `stale_base` combined catch-up past `500` revisions |
| Presence & busy doc `d7` | `100 ms` frames (`≤50` cursors); `d7` drops `510,000 → 6,000 msgs/s` |
| Access & multi-region | `≤5 s` push / `≤60 s` hard TTL; 3-region lease + `30 s` MAC recovery + generations |

Pacing a 45-minute interview:

1. **0–5 min:** Clarify text vs board, server-mediated vs E2EE/P2P, offline duration, busiest audience, and regional RPO.
2. **5–10 min:** Size edits (solo batching), version storage (`2 PB`), and busy-doc fan-out (`510K/s`), then justify server-ordered OT vs LWW vs CRDT.
3. **10–20 min:** Draw the 5-component baseline, trace `A7:31` and `B3:12` highlighting commit-before-broadcast, and unpack the `doc_heads`/`revisions` schema plus group-commit batching and 1-in-flight client state machine.
4. **20–32 min:** Evolve to Edges + 65,536 slots + etcd leases + fence-before-read takeover (`S4` vs `S9`), plus checked snapshots and forward-only restore.
5. **32–45 min:** Deep dive on the interviewer's focus (rich text formatting vs Figma board layers/viewports, `d7` busy-doc fan-out, live access revocation, or multi-region generations + MAC recovery), closing with cost, migration, and team boundaries.

### Check yourself

1. Trace Alice's `on ` from keystroke to Bob's screen. When is its order final, and when is it durable?
<details><summary>Answer</summary>Alice's client renders `on ` immediately (`~16 ms`), persists `A7:31` in IndexedDB, and sends it with `base: 1012`. The room validates and numbers it `1013` in memory. Both its final order and zone-loss durability are established at the exact moment Shard 42 commits the single-shard transaction across two of three availability zones. Only then does the room acknowledge Alice and broadcast `1013` to Bob.</details>

2. Bob's client misses the `ack` for `B3:12` right as `d42`'s room moves from `S4` to `S9`. Why is ` 5pm` never inserted twice?
<details><summary>Answer</summary>Bob's client persists `B3:12` in browser storage and retries under the same `(client_id, client_seq)`. `S9` rebuilds each client's last committed sequence number from the latest snapshot plus newer revisions. If `B3:12` already committed at `1014`, `S9` returns `ack` without re-inserting (backed by the database's `UNIQUE (doc_id, client_id, client_seq)` constraint); Bob also recognizes his own edit ID in revision `1014` on catch-up.</details>

3. `S4` pauses holding Bob's `B3:14`, and `S9` claims slot `812` with `epoch 312`. Why must `S9` write `epoch = 312` to `doc_heads` before reading the log?
<details><summary>Answer</summary>If `S9` read the log first (seeing `1015`), `S4` could still commit `1016` right after `S9`'s read finished, leaving `S9` serving stale text on a quiet document until its next append failed. Writing `epoch = 312` first fences all `epoch 307` transactions so any commit after that point must come from `S9` or a newer owner.</details>

4. If `doc_heads` checks `epoch` on every append, why do you still need server leases, and what happens if etcd goes down?
<details><summary>Answer</summary>The `epoch` prevents stale owners from writing; the lease detects crashed servers so slots can be reassigned. During an etcd outage, already-open rooms keep committing because `doc_heads` still verifies their epochs, and idle rooms check `doc_heads` every `30 s`. Slots cannot move and servers with expired leases stop opening cold rooms for editing, though cold documents can still open read-only from storage.</details>

5. A 3-AZ commit takes `10 ms`. How does one room commit more than `100 edits/s` without broadcasting uncommitted edits?
<details><summary>Answer</summary>While one transaction is in flight, the room continues transforming incoming edits speculatively in memory and queues them without sending acks or broadcasts. When the first transaction commits, the room shares it and commits up to `50` queued revisions in the next transaction, reaching `5,000 edits/s` per document. On a head/epoch failure, the room discards memory and closes; clients resend unacked edits under their original IDs.</details>

6. A Revision Log append times out. Why can the room neither immediately retry with new revision numbers nor immediately assume failure?
<details><summary>Answer</summary>The transaction may already have committed on the database primary, so assigning new revision numbers would duplicate edits. The room halts acks and reads `doc_heads` plus the batch's `(client_id, client_seq)` rows from the database primary. If present, it continues; if `head_rev` and `epoch` are unchanged, it retries the exact same conditional transaction (at most one can match `head_rev`); if another owner took over, it closes.</details>

7. Why does Inkwell commit OT edits before broadcasting them, whereas a board might tolerate async journaling?
<details><summary>Answer</summary>If Bob sees an uncommitted OT revision that is lost in a crash, Bob's subsequent keystrokes carry character indexes counting missing text, breaking the recovered room unless clients undo or supply the missing edit. Board LWW edits set complete property values without depending on text offsets, so a product willing to accept brief crash loss (like Figma's async journal) can decouple durability from display.</details>

8. Bob returns after 3 weeks offline with `5,000` local edits and `20,000` missed server revisions. Why must Bob's client transform against the server's composed catch-up locally rather than letting the room transform Bob's old-base edit?
<details><summary>Answer</summary>Composing both sides avoids `100 million` pairwise transforms, yet transforming past a composed diff can yield a different character order than transforming past each revision one by one (as shown by `ab` yielding `XQb` vs `QXb`). The client therefore applies the composed transform locally and sends the resulting edit anchored to the current server head revision so both sides stay identical.</details>

9. On `Ship on Friday 5pm!`, Alice bolds `on Friday` while Bob inserts `next ` before `Friday`. What goes wrong if only Alice's bold range expands on the server?
<details><summary>Answer</summary>The server transforms Alice's format past Bob's insert and bolds `on next Friday`, while Alice's client transforms Bob's insert past her format without applying bold, leaving `next ` plain. The screens diverge and violate TP1. Both transform directions must apply the rule so every screen bolds `on next Friday`.</details>

10. Why does restoring revision `1012` from `1015` append revision `1016` instead of setting `head_rev = 1012`?
<details><summary>Answer</summary>Resetting `head_rev` to `1012` would reuse revision numbers `1013..1015`, causing live clients already at `1015` to ignore new edits as duplicates and destroying the ability to undo the restore. Appending a forward diff as `1016` preserves history and lets concurrent edits at `base: 1015` transform normally.</details>

11. On board `w9`, Alice drops `N5` at `(400, 120)` while Bob's move to `(250, 300)` commits as rev `58` before Alice's rev `59`. How does Alice avoid visual flicker?
<details><summary>Answer</summary>Alice's client keeps separate server and local layers per property. Rev `58` updates the server layer to `(250, 300)` while the local layer keeps displaying `(400, 120)`. When rev `59` acks, the server layer becomes `(400, 120)` and the local layer clears seamlessly; if Alice's move is rejected, clearing the local layer reveals `(250, 300)`.</details>

12. Document `d7` has `100` editors (`20` typing at `5 edits/s`) and `5,000` viewers. What saturates first and how do you cut traffic by `85×`?
<details><summary>Answer</summary>Outbound fan-out (`100 × 5,100 = 510,000 msgs/s`) saturates long before room commits (`100/s`). Send one copy per Edge (`≤72`), deliver `100 ms` frames of individual revisions to the `100` editors (`1,000 msgs/s`, required for OT transforms), and deliver `1 s` composed diffs to the `5,000` viewers (`5,000 msgs/s`), totaling `6,000 msgs/s`.</details>

13. Bob's edit access is revoked while `d42` is open. What enforces the 5-second and 60-second targets if the revocation event is dropped?
<details><summary>Answer</summary>Normally, the Permission Service pushes a versioned revocation event to `d42`'s room within `5 s`. If that event drops, every cached role decision in the room expires after `60 s` and fails closed when it cannot renew (and version numbers prevent a stale cache reply from overwriting a newer revocation).</details>

14. Region A dies after acknowledging `1015` while Region B replicated only `1013`. How does Region B avoid dual writes and silent revision collisions?
<details><summary>Answer</summary>Region B waits for Region A's 3-region consensus home-region lease to expire plus clock skew before taking ownership. It opens a `30 s` read-only window to recover `1014` and `1015` from reconnecting clients using server-shared MACs, stopping at the first gap. It then starts generation `4` from the last recovered revision; any client ahead of that base keeps its local copy for manual diff review under a fresh `client_id`.</details>

15. When does a text CRDT beat server-ordered OT, and what server problems remain even with a CRDT?
<details><summary>Answer</summary>Choose a CRDT for peer-to-peer offline sync without central ordering, end-to-end encrypted bodies, or leveraging mature libraries like Yjs. Even then, servers must still store raw binary CRDT state (never rebuilding from JSON), track exact merged updates before GC, and coordinate live access revocation, quotas, presence, and E2EE key rotation.</details>

16. Traffic grows `10×`. Which components break first?
<details><summary>Answer</summary>It depends on which dimension grows: `10×` edits pushes the Revision Log to `10M/s` (`~2,000` shards); `10×` concurrently open docs pushes Document Servers to `80M` rooms (`4,000` servers at `20K` rooms each); `10×` version history hits `20 PB`; and `10×` viewers on one doc overflows live WebSocket fan-out into CDN-published snapshots.</details>

### Mistakes that cost points

- Saving the full document on every edit instead of ordered operations, or claiming "use OT/CRDT" without explaining room ownership and durability.
- Broadcasting OT edits to collaborators before committing them to the Revision Log.
- Minting a fresh edit ID on client retries or retrying timed-out log appends with new revision numbers.
- Relying on consistent hashing or server leases alone without checking `epoch` in `doc_heads` on every append.
- Reading the Revision Log on takeover before writing the new owner's `epoch` into `doc_heads`.
- Putting 200,000 rooms on one server because CPU/RAM fits, ignoring crash recovery blast radius.
- Deleting revisions past 30 days without hash-verifying a newer checked snapshot first.
- Restoring an older version by decrementing `head_rev` instead of appending a forward diff.
- Persisting 60 Hz mouse pointers or drag previews into the Revision Log, or sending composed viewer diffs to editors who hold unsaved edits.
- Checking permissions only on document `open`, or assuming offline editing automatically requires a CRDT.
- Reusing revision numbers after an asynchronous regional failover without incrementing `generation`, or auto-merging a returning failed region.

### Related notes and references

- [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) and [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): TP1, TP2, undo, and text CRDT internals
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): paused owners, leases, and fencing tokens
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): edge send queues, reconnects, and connection draining
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md), [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md), and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md), [Chat and Presence](03-realtime-messaging.md), [Object Storage](08-object-storage.md), and [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md)
- Nichols et al., *High-Latency, Low-Bandwidth Windowing in the Jupiter Collaboration System* (1995): central-server OT
- Google, [Conflict resolution](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs_22.html) and [Making collaboration fast](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html) (2010)
- Figma, [Realtime editing of ordered sequences](https://www.figma.com/blog/realtime-editing-of-ordered-sequences/) (2017), [How Figma's multiplayer technology works](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) (2019), [Making multiplayer more reliable](https://www.figma.com/blog/making-multiplayer-more-reliable/) (2022), and [Speeding up file load times, one page at a time](https://www.figma.com/blog/speeding-up-file-load-times-one-page-at-a-time/) (2024)
- Notion, [The data model behind Notion's flexibility](https://www.notion.com/blog/data-model-behind-notion) and [How Notion handles concurrent editing with CRDTs](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts)
- Yjs, [Document updates](https://docs.yjs.dev/api/document-updates) and [Awareness](https://docs.yjs.dev/api/about-awareness); [Hocuspocus persistence](https://tiptap.dev/docs/hocuspocus/guides/persistence) and [scalability](https://tiptap.dev/docs/hocuspocus/guides/scalability)
- Microsoft [Fluid Framework](https://fluidframework.com/docs/concepts/tob/) and Litt et al., *Peritext: A CRDT for Collaborative Rich Text Editing* (2022)

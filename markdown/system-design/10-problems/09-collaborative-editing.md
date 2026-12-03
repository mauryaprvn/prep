# Collaborative Editing (Google Docs, Figma, Miro)

Alice and Bob have document `d42` open in Inkwell, an app for shared documents and whiteboards. It says `Ship Friday`. Alice types `on ` before `Friday`. At the same moment, before Alice's change reaches Bob's screen, Bob types ` 5pm` at the end. They each see their own text at once. A fraction of a second later, both screens should say `Ship on Friday 5pm`.

![Left: each client saves the whole document. Bob's save, "Ship Friday 5pm", replaces Alice's "Ship on Friday", so "on " is lost. Right: the room for d42 stores Alice's insert(5, "on ") as revision 1013, changes Bob's insert(11, " 5pm") to insert(14, " 5pm"), and stores it as revision 1014. The text is "Ship on Friday 5pm".](assets/collaborative-editing/01-two-edits.svg)

If Inkwell saved the whole document each time, the last save would win. Bob's save says `Ship Friday 5pm`, so it would remove Alice's `on `. Inkwell sends small edits instead. Alice's is `insert(5, "on ")`, which puts the text at index 5, counting from 0.

Three parts of the design handle an edit:

1. A **client** is one open tab or app window. It shows its user's edits immediately and sends them to the server. Each edit keeps the same id when it's sent again. Alice's client is `A7` and this is its edit 31, so the edit's id is `A7:31`.
2. A **room** is the in-memory process for one open document. All of `d42`'s edits go to its room, which puts them in one order.
3. The **revision log** stores the document's edits in that order. Each stored edit is a numbered **revision**.

`Ship Friday` is the text at revision 1012. Alice's edit arrives first and becomes revision 1013. Bob wrote `insert(11, " 5pm")` for revision 1012, when the text had 11 characters. Alice has since added three, so the room changes the index to 14 and stores the edit as revision 1014. Rewriting an edit so it can be applied after another one is called **operational transformation (OT)**. [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md) covers its rules and proofs.

Merging edits is only part of the job. The service also has to keep one order when servers fail, store edits before confirming them, and load long documents quickly. It has to handle offline work, removed access, and documents with thousands of viewers. Inkwell's whiteboards, called **boards**, use the same rooms and logs, but with a simpler merge rule for shapes and notes.

---

## 1. The trap, the invariant, and the recognition signal

### The trap

A common first answer sends edits to any of several stateless servers, saves the latest document in a database, and adds "use OT" or "use a CRDT" for conflicts. It has five problems:

- Saving the whole document loses edits, as the figure shows. A version check can reject Bob's save, but Bob's client still has to merge the two texts. When two people type at once, that can happen on almost every save.
- If a letter waits for the server before it appears, typing feels slow. With a 100 ms round trip, every letter is at least 100 ms late.
- Two servers can accept edits to `d42` in different orders, so each has its own revision 1013. Their clients apply different histories and can end up with different text.
- OT and CRDTs explain how to merge edits. You still have to decide which server owns a document, when an edit is safe, and how to stop a paused server that wakes up after another has taken over.
- Pointers can move 60 times a second. If 20 people move theirs on one board, saving every position adds 1,200 rows a second that nobody will read again.

### The invariant

A revision is **committed** once it's stored on a majority of the log's three copies, which are in different zones. The room acknowledges an edit or sends it to anyone else only after its revision is committed. Each revision number has one edit, and each edit is stored at most once. A client that has applied every revision through R and has no unsaved edits shows the document exactly as it was at revision R. After a region failover, a generation number separates the new history from the old one (section 19).

The design follows three rules:

1. Each document has one log. Every append checks the room's **epoch**, a number that goes up whenever the document moves to another server. It also checks the last revision number. A new owner records its epoch in the database before it reads the log (section 12).
2. Commit the revision, then acknowledge it and share it (section 10).
3. The client keeps each edit until it's acknowledged and uses the same id every time it sends it (section 11).

Cursors, selections and pointer positions are temporary. They're never written to the log (section 16).

> [!IMPORTANT]
> Every screen can show the same text and still be wrong. Copies that agree have **converged**. An edit that still does what its author meant has kept its **intention**. Test both. Section 14 has an example where every screen agrees, but a new word in the middle of a bold phrase isn't bold.

### The recognition signal

Several people change the same content at the same time, and each person's own changes must appear immediately. "Design Google Docs", "design Figma" and "shared whiteboard" are typical prompts.

| If the prompt is mainly about | Use |
| --- | --- |
| People sending separate messages to each other | [Chat and presence](03-realtime-messaging.md). Messages need an order, but they don't need to be merged. |
| Syncing whole files between devices and keeping conflicting copies | File sync, B9 in the [prompt index](../12-curriculum/03-prompt-index.md) |
| Two people trying to get the same item or time slot | [Scarce-resource reservation](07-scarce-resource-reservation.md). One request must lose. Here, both edits should usually survive. |
| Calls or multiplayer games | A live session service that streams media or game state |

---

## 2. Requirements

### Functional

- Let several people edit the same text document or board at once. Show each person's own changes immediately.
- Support formatting, comments and suggested edits in documents. Boards have shapes, notes and images that people can move, group and layer.
- Show who's present, along with their cursors, selections and pointers.
- Let people work offline for up to 30 days and merge their edits when they reconnect.
- Let people view and restore older versions, and undo their own changes.
- Share a document with people, or through a link, as viewer, commenter or editor.

### Non-functional

- Latency: a user's own edit appears in the next frame, within about 16 ms. In the same region, other people see it within 300 ms at p99.
- Durability: an acknowledged edit survives the loss of a server or zone. Losing a whole region can lose a few seconds of edits (section 19).
- Convergence: clients with the same revisions and no unsaved edits show the same content.
- Recovery: if a server fails, its documents can save edits again within 15 seconds. People can keep typing in the meantime.
- Access: removing someone's access takes effect within 5 seconds. If the change notice is lost, it takes effect within 60 seconds.
- Size: up to 100 editors and 5,000 viewers in one document, 1 million characters of text, and 100,000 objects on a board.

Real products set similar limits. Google says up to [100 people](https://support.google.com/a/users/answer/9305685) can work in a Docs file at once, and a document can hold [1.02 million characters](https://support.google.com/drive/answer/37603). Figma allows [500 people in a file, 200 of them editing](https://help.figma.com/hc/en-us/articles/1500006775761).

### What not to build (S4)

- Editing that works without Inkwell's servers, or end-to-end encryption. Both need a different way to merge edits (section 20).
- Splitting one document between several rooms. Section 17 explains what that would break.
- Storage for images and other media. Clients upload files to [object storage](08-object-storage.md) through [presigned URLs](../02-identity-and-access/08-presigned-urls.md), and the document stores a reference.
- Search across documents, which is an [inverted index](../09-specialized-structures/03-inverted-index.md) built from change events.
- Chat and calls, or sending notifications for mentions. [Chat](03-realtime-messaging.md) and [notifications](10-notification-system.md) are separate systems.
- Identity, or the rules for inheriting access from folders and organizations. Inkwell calls a permission service.
- A spreadsheet formula engine. Section 24 covers what a spreadsheet adds.

---

## 3. Clarifying questions (S5)

Ask three or four, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| Must copies merge without our servers, or must the servers be unable to read the content? | If either is true, use a CRDT (section 20). Otherwise, one server can order each document's edits. |
| Is the content text, separate objects, or both? | Text needs a merge that keeps both people's typing. For an object's position or colour, the last value can win. |
| How long can someone work offline? | This sets how long to keep every revision. It also decides whether to test OT on long offline sessions or use a CRDT. |
| How many people edit and view the busiest document? | Sending updates becomes the bottleneck long before ordering does (section 17). |
| How large can a document get? | A large board has to load one area at a time (section 15). |
| How much version history should we keep? | Saved versions can take up more space than current documents and recent revisions combined (section 4). |
| How soon must removed access take effect? | If it must be within seconds, checking only when someone opens the document isn't enough (section 18). |
| How much can we lose if a region fails? | To lose nothing, every edit must wait for a second region (section 19). |

This note assumes every edit goes through Inkwell's servers, which can read the content. Inkwell supports text documents and boards, and people can work offline for up to 30 days. Every revision is kept for at least 30 days, and older history is kept as saved versions. Losing a region can lose a few seconds of edits.

---

## 4. Sizing

```text
Users        50M a day, with 10M clients connected at peak
Documents    2B stored, with 8M open at peak
Typing       2,000 keystrokes per user a day = 100B a day
Peak         3 times the average
```

### Edits

If every keystroke were its own edit, Inkwell would have to save 1.2M edits a second on average and 3.5M at peak. Most documents are open in only one client, so nobody else is waiting to see those keystrokes. A client that's alone in a document sends its typing every 2 seconds, about 10 keystrokes at a time. When someone else opens the document, the room tells the client to send what it has. From then on, it sends new edits right away.

Assume people do 80% of their typing while alone in a document:

```text
Alone          80B keystrokes / 10  =  8B edits a day
With others    20B keystrokes       = 20B edits a day
Total          28B edits a day      = 324K/s average, about 1M/s at peak
```

That's 3.6 times fewer edits. The cost is that up to 2 seconds of typing may be stored only on the user's device. It survives a closed tab, but it's gone if the device is lost.

### The revision log

```text
Row        about 200 bytes, including its index entries
A day      28B × 200 B           = 5.6 TB per copy
30 days    5.6 TB × 30           = 168 TB per copy, 504 TB for three copies
Shards     1M appends/s / 5,000  = 200 shards, about 0.84 TB per copy each
```

This assumes a shard can commit 5,000 small transactions a second. The busiest documents need fewer transactions, because each can save several edits (section 10).

### Rooms

A room holds the current content and about 500 recent revisions. Assume it averages 300 KB, and an edit takes about 100 µs of CPU time:

```text
Memory    8M rooms × 300 KB      = 2.4 TB, or 38 servers with 64 GB for rooms
CPU       1M edits/s × 100 µs    = 100 cores
```

CPU and memory would fit on about 40 servers, but each would hold 210,000 rooms. If one crashed, all 210,000 documents would pause and need reloading. Inkwell limits each server to 20,000 rooms so that less work pauses at once and each recovery is smaller:

```text
Servers      8M / 20,000  = 400 servers
Each one     20,000 rooms, 6 GB of room memory, about 2,400 edits/s at peak
One crash    20,000 rooms reopened over 2 s
             = 10,000 snapshot reads and 10,000 log reads a second
```

The log reads are spread over 200 shards, or 50 a second on each. With 210,000 rooms, they'd be more than 10 times as high. This limit, not CPU or memory, sets the number of document servers. Add spare servers for failures and deploys, because 400 would already be full at peak. Section 12 explains how the rooms move.

### Snapshots and version history

A **snapshot** is the document's full content at one revision. Assume a snapshot averages 50 KB and a document averages 20 saved versions:

```text
Current      2B documents × 50 KB       = 100 TB
Versions     2B × 20 versions × 50 KB   = 2 PB
Snapshots    100M when rooms close + 28B edits / 500
             = 156M snapshots a day, or 1,800/s on average
```

This assumes 200M document opens a day, half of which lead to changes. A room also writes a snapshot every 500 revisions. These sizes are for one logical copy, before object storage adds its own redundancy. Version history uses far more logical storage than current content or the log.

### Connections, pointers and cursors

At 200,000 connections per edge server, 10M clients need 50 edge servers, or 72 if each runs at 70% of its tested limit.

Pointer updates can easily outnumber edits. On a board with 20 people, sending every pointer position to everyone else takes 60 × 20 × 19 = 22,800 messages a second. That's almost 10 times the edit rate of a whole document server. Section 16 reduces it to 200.

---

## 5. API and access patterns

HTTP handles creating, sharing, listing and restoring documents. Live editing uses one WebSocket per client. [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) covers the connection itself.

```text
GET  /docs/d42                           type, title and your role
GET  /docs/d42/versions?before=...       saved versions
POST /docs/d42/restore {rev: 1012}       restore by adding a new revision
PUT  /docs/d42/access/bob {role}         change someone's access

Client to server
  open      {doc: d42, client: A7, generation: 3, have: 1012}
  edit      {session: 4, client: A7, seq: 31, base: 1012, op: insert(5, "on ")}
  catchup   {after: 1012, pending: A7:31}    for clients that are far behind
  presence  {client: A7, rev: 1014, cursor: 8}

Server to client
  opened    {session: 4, role, rev, content}, or just the revisions the client is missing
  ack       {client: A7, seq: 31, rev: 1013, ...}    the stored revision's fields
  revs      [{rev: 1014, client: B3, seq: 12, user: bob, op: insert(14, " 5pm")}]
  reject    {seq: 31, reason: stale_base | not_allowed | invalid | too_large | object_deleted}
  presence  the latest state of each person who changed
```

An edit's **base** is the last revision its client had applied when it sent the edit. The room uses it to find the revisions the client hadn't seen. Every `open` starts a new `session` (section 11), and `generation` identifies the document's history after a region failover (section 19).

| Operation | Peak rate | Path | Target |
| --- | --- | --- | --- |
| Show your own edit | 3.5M keystrokes/s | client only | next frame, about 16 ms |
| Save an edit | 1M/s | client → edge → room → revision log | ack in 150 ms at p99, plus up to 2 s when alone |
| Show an edit to others | depends on who's there | room → edges → clients | 300 ms at p99 |
| Open a document | 7K/s | room memory, or a snapshot and newer revisions | 1 s at p99 |
| Reconnect | varies, with spikes after outages | recent revisions in the room, then the log | 500 ms at p99 |
| Update pointers and cursors | up to 10 frames/s per client | room memory → edges, never stored | best effort |
| Write a snapshot | 1,800/s on average | room → object storage | every 500 revisions and when a changed room closes |
| View an old version | rare | nearest version or snapshot, then revisions | 2 s at p99 |
| Change access | rare | permission service → room | 5 s, or 60 s if the notice is lost |

Saving and sharing edits set the latency requirements. Presence sends the most messages, so it has its own lossy path.

---

## 6. Choosing how edits merge

Start with two questions. Can every edit go through Inkwell's servers, and what kind of content is being edited?

| Content | Method | How it resolves a conflict | Main cost |
| --- | --- | --- | --- |
| Text that goes through a server | Server-ordered OT | The room rewrites an edit that arrives with an old base. | It needs one order per document and a tested rule for every pair of operations. |
| Objects and settings that go through a server | **Last write wins (LWW)** for each property | The value in the later revision wins. | If two people change the same property, one change is lost. |
| A structured document whose editor can rebase its edits | Server-ordered rebasing | The server rejects an edit with an old base. The client updates it and tries again. | On a busy document, a slow client may need many tries. |
| Text that must merge without a server, or that the server can't read | Text CRDT | Every character has a permanent id, so copies can merge directly. | Copies store ids and deletion markers. If the server needs to check text edits, it also needs code that understands the CRDT. |

Inkwell uses OT for text and LWW per property for boards. Both use numbered revisions, rooms and the log, so most of the service is the same for both.

OT needs a transform rule for every ordered pair of operation types. Insert, delete and format make 3 × 3 = 9 pairs, and adding a fourth type makes 16. Each rule must meet **TP1**, which says that two concurrent edits must give the same result in either order. OT also has a second property, TP2, for copies that can apply three concurrent edits in different orders. Inkwell has one server order, so it doesn't need TP2. The CRDT and OT note explains [both](../09-specialized-structures/04-crdts-and-operational-transformation.md#3-what-t-must-guarantee-tp1-and-tp2).

> [!NOTE]
> Offline editing doesn't automatically mean you need a CRDT. If every edit still goes through your servers, compare OT and CRDT performance on the longest offline sessions you support. A CRDT can still be a good choice for a server-based product. Libraries such as Yjs already work with popular editors, which can be easier than writing and maintaining OT. Notion syncs through its servers, and its [text CRDT is based on RGA](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts). It also moves pages to its CRDT data model when users [make them available offline](https://www.notion.com/blog/how-we-made-notion-available-offline). This note uses OT because Google described it for Docs, and because it needs strict rules about which server owns a document.

---

## 7. Source of truth

```text
Document   {doc_id, type: text | board, title, owner, home_region}
DocHead    {doc_id, epoch, head_rev, generation}
Revision   {doc_id, rev, epoch, client_id, client_seq, user_id, committed_at, format, op}
Version    {doc_id, version_id, rev, name, created_by, created_at, object_key}
Comment    {doc_id, comment_id, author, quoted_text, body, resolved_at}
Access     {doc_id, person, group or link, role}
```

`DocHead` is one small row for each document. It holds the last revision number, `head_rev`, and the epoch of the room allowed to append. `format` says which encoding the edit uses, so the code can still read it years later (section 22).

| Data | If it's lost |
| --- | --- |
| Revisions and `DocHead` | Acknowledged edits are lost. |
| Saved versions | Any history older than the revisions you've kept is lost. |
| Access | Inkwell can't tell who may open a document, so it must refuse new opens. |
| Comments | Comment threads are lost. Their marks remain in the text (section 14). |

A snapshot is a derived copy only while the log has every revision needed to rebuild it. Once those revisions are deleted, the snapshot becomes part of the source of truth, because nothing else has that content. Before deleting them, Inkwell checks the newer snapshot by starting from an older one, applying the revisions between them, and comparing hashes. It keeps the newer snapshot in versioned object storage until a later one has passed the same check. It never deletes a revision newer than the latest checked snapshot, even after 30 days.

Pending edits on a user's device aren't part of the server's source of truth. They may still be the only copy of that work, so a client must never delete them just because it can't send them.

---

## 8. Derived views

| View | Built from | How far it can lag | How to rebuild it |
| --- | --- | --- | --- |
| Room in memory | the latest snapshot and newer revisions | doesn't lag while its server owns the document | load the snapshot and replay the newer revisions |
| Recent snapshots | committed revisions | up to 500 revisions, or more if writes fail | start from the previous checked snapshot and replay |
| Search index, thumbnails and exports | change events | a few minutes | load the current content of each document |
| Recent files and activity lists | change events | seconds | read the revisions and saved versions that remain |
| Mentions to notify | change events | seconds | reprocess the revisions, skipping mentions already sent |
| Presence | messages from connected clients | about 100 ms | clients send it again |

Change data capture (CDC) reads committed revisions from the log into Kafka, keyed by `doc_id`. Updating the search index after every edit would be wasteful. A worker waits until `d42` hasn't changed for 30 seconds, but never waits longer than 5 minutes, and then indexes its latest text. The worker skips an event if it has already processed that revision or a later one. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers replay and idempotent consumers.

---

## 9. Key design

### Revisions and the head row

```text
doc_heads    PRIMARY KEY (doc_id)
             epoch, head_rev, generation
revisions    PRIMARY KEY (doc_id, rev)
             epoch, client_id, client_seq, user_id, committed_at, format, op
unique       (doc_id, client_id, client_seq)
generations  PRIMARY KEY (doc_id, generation)
             base_rev
```

`generations` records the revision where each generation starts (section 19). All three tables are sharded by `doc_id`, so one append uses one shard. The owner of `d42` has epoch 307, and Alice's append for revision 1013 is:

```sql
BEGIN;
UPDATE doc_heads SET head_rev = 1013
 WHERE doc_id = 'd42' AND epoch = 307 AND head_rev = 1012;
-- This must change exactly one row. If it doesn't, roll back.
INSERT INTO revisions (doc_id, rev, epoch, client_id, client_seq, user_id,
                       committed_at, format, op)
VALUES ('d42', 1013, 307, 'A7', 31, 'alice',
        '2026-11-30T15:04:05Z', 1, 'insert(5, "on ")');
COMMIT;
```

`epoch = 307` stops a room that's been replaced. `head_rev = 1012` stops an append that missed a revision or is being repeated. The update also locks the head row, so two appends to `d42` can't both use number 1013. The transaction commits only once two of the three database copies, each in a different zone, have it.

The room sets `committed_at` just before the append and never moves it back, even if the server's clock does. History uses it to find the document at a given time.

### Edit ids

Each tab creates a random `client_id` and counts its edits with `client_seq`. It saves both with its pending edits in browser storage. If a tab closes with unsent edits, another can recover them using the same `client_id` and edit id. First, it must get a browser lock so that only one tab uses that id.

A client sends one edit at a time, so the room only has to remember the last one it stored for each client:

| Edit number | What the room does |
| --- | --- |
| The next number | Process it as a new edit. |
| The last number stored | Acknowledge the revision where it's stored. |
| An older number | Ignore it, because the client already received that acknowledgement before it sent a newer edit. |
| A number that skips one | Reject it and ask the client to catch up. |

The room rebuilds this list from its snapshot and newer revisions. The unique index is a second check. Inkwell keeps each client's last number for at least 30 days, which is also the longest supported offline session.

### Slots and owners

A **slot** is a fixed group of documents. Each slot is assigned to one server:

```text
slot            hash(doc_id) mod 65,536, so d42 is in slot 812
slot_owner      slot → (server, epoch)    for example, 812 → (S4, 307)
server_lease    server → expiry time
```

The placement service takes every epoch from one counter. Each new assignment therefore has a larger epoch than every earlier one, even when a document moves to a different slot or a dedicated server. At 8M open documents, a slot has about 122 rooms, and each of the 400 servers owns about 164 slots.

### Snapshots and versions

```text
object key    snapshots/d42/3/1000-9f2c       generation, revision and the start of its hash
snapshots     PRIMARY KEY (doc_id, generation, rev, hash)    object_key, size, format, checked_at
versions      PRIMARY KEY (doc_id, version_id)               rev, name, created_by, created_at, object_key
```

A snapshot also holds the last edit number from each client, so checks for repeated edits work without the older revisions. Versions have their own table because people can name them, and some are kept after their revisions are deleted.

### Board objects

```text
object id     client id + counter, for example A7-204
properties    pos {x, y}, size {w, h}, color, text, place {parent, order}
order         a string that sorts between its neighbours, for example "aV" between "a" and "b"
```

Clients choose object ids so they can create objects offline. `pos` is one property, so a conflict can't combine Alice's x with Bob's y. An object's parent and its order under that parent are also one property, as in [Figma](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/).

### Technology choices

| Data | What it needs | Choice | Alternative |
| --- | --- | --- | --- |
| Revisions and head rows | about 1M conditional appends/s at peak, range reads by document, and commits across zones | sharded Postgres or MySQL with majority commits | A key-value database with transactions on one partition. In DynamoDB, the head update and all revisions in one append share its [limits of 100 actions and 4 MB](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html). |
| Slot owners and leases | a few hundred leases, 65,536 assignments, and change notifications | etcd | ZooKeeper, or a platform that routes each document id to one object. [tldraw's template](https://tldraw.dev/docs/sync) uses Cloudflare Durable Objects this way. |
| Snapshots and versions | 2 PB of immutable files | object storage | a blob table, at a smaller scale |
| Change events | replay, in order for each document | Kafka keyed by `doc_id` | Pulsar |
| Access | changes that take effect within seconds | a permission service | an access table, if permissions aren't inherited from folders |

Don't use Kafka as the revision log. A normal Kafka append can't require that `d42` has epoch 307 and a head of 1012. Many documents also share each partition, so reading one document's newest revisions would mean scanning records from the others. Kafka works well for the change events in section 8.

---

## 10. Baseline architecture

![Clients connect to edge servers. Edges use the placement table to send d42's edits to its room on document server S4. The room checks access, appends to the revision log with epoch 307, and writes snapshots to object storage. Change events feed search and other derived views. Images upload directly to object storage.](assets/collaborative-editing/02-architecture.svg)

- **Edge servers** hold the WebSockets, authenticate users and send heartbeats. They keep a copy of the placement table so they can find each document's room.
- **Document servers** run the rooms. Each room processes its messages one at a time from a queue, so two messages never change the document at once.
- **The revision log** is the sharded database from section 9.
- **The placement service** assigns slots to document servers. Section 12 covers failures and moves.
- **Object storage** holds snapshots, saved versions and images.

A small product can run its edges and rooms on the same servers. At this scale, keeping them separate means WebSockets stay open when a room moves. A room also sends each update to an edge once, however many of the document's clients are connected there.

### Following an edit

![Alice's client sends A7:31 with base 1012 through its edge to the room. The room appends revision 1013, then acknowledges it and sends it to Bob. Bob's edit B3:12 also has base 1012. The room moves its index from 11 to 14 and appends it as revision 1014, then acknowledges it and sends it to Alice.](assets/collaborative-editing/03-edit-path.svg)

1. Alice's client applies `insert(5, "on ")` and shows `Ship on Friday`. It saves A7:31 in browser storage, then sends it with base 1012.
2. The edge checks the placement table. `d42` is in slot 812, which belongs to S4, so it sends the edit there.
3. The room takes A7:31 from its queue. It checks Alice's role and the edit's size and format, then makes sure it hasn't already stored the edit. Its head is 1012, so the edit doesn't need to be transformed. The room applies it to its copy in memory, which also checks that its indexes are valid.
4. The room appends revision 1013 with epoch 307. After two zones have stored it, the room acknowledges A7:31 and sends revision 1013 to the edges for everyone else. Alice's client can now delete its saved copy of A7:31.
5. Bob's edit, B3:12, arrives with base 1012. The room transforms it past revision 1013, which moves its index from 11 to 14. It then appends the edit as revision 1014.
6. Alice's client has no unsaved edits, so it applies revision 1014 as received. Bob's client still has B3:12 unsaved when revision 1013 arrives, so it transforms both edits (section 11). Both screens end with `Ship on Friday 5pm`.

The room also has to check that each edit is safe to store. Every client, and every room that loads the document later, will replay it. An insert outside the text or an unknown format could stop the document from opening for anyone (section 21).

### Saving several edits together

An append takes about 10 ms because it waits for another zone. If the room waited for each append before processing the next edit, one document could save only 100 edits a second.

Instead, the room keeps processing edits while one append is running. It transforms each new edit past every earlier revision, including the ones still being saved. Then it applies the edit in memory and gives it the next revision number. When the append finishes, the room saves all the waiting revisions in the next transaction.

![While an append with revision 1013 runs for 10 ms, the room processes three more edits and numbers them 1014 to 1016. Nobody else sees them yet. When the first append commits, the room acknowledges and sends 1013. It then saves 1014 to 1016 in one transaction, and sends them after that commits.](assets/collaborative-editing/04-batched-appends.svg)

With up to 50 edits in each append, the limit rises from 100 to 5,000 edits a second. A hundred people typing 5 characters a second make 500 edits a second, so a busy document's bottleneck is sending updates to its users (section 17).

The room doesn't send a revision to any client until its append commits. If an append fails the epoch or `head_rev` check, the room throws away its copy in memory and closes. Clients reconnect and send any unacknowledged edits again. Those edits keep the same ids, so an edit that had already been committed isn't stored twice.

### When an append times out

A timeout doesn't tell the room whether the append committed. Giving the edit another number could store it twice. The room stops sending acknowledgements. Then it reads the head row and that batch's edit ids from the database primary, because a replica might be behind:

| What the room finds | What it does |
| --- | --- |
| Its edits at the expected revisions | The append committed, so it continues. |
| The old head and its own epoch | It sends the same transaction again. The first request may still be running, but both expect the same head, so only one can commit. If the retry fails the head check, the room reads the rows again before deciding what to do. |
| A newer epoch | A new room has taken over, so this room closes. |
| Anything else | It closes, and a new room loads its state from the log. |

### Why edits are saved before they're shared

Inkwell could instead share each edit immediately and save it a moment later. Here's the trade-off:

| | Save first, then share (Inkwell) | Share first, then save |
| --- | --- | --- |
| Delay before others see an edit | about 10 ms for the append | no append delay |
| After a room crash | every edit someone else saw is in the log | some edits others saw may be missing from the log |
| Work after the crash | clients resend edits that weren't acknowledged | clients can be ahead of the log, so they need a way to undo or recover missing edits |

With OT, losing a shared revision affects later edits too. Suppose Bob sees revision 1013, but it's lost before it's saved. The indexes in Bob's next edit count the three characters Alice added. The new room doesn't have those characters, so it can't use those indexes without first recovering or undoing the missing edit. An LWW edit sets a whole property value, so it doesn't depend on indexes. A client can resend it if the client still has it and knows it wasn't saved. Inkwell saves before sharing for both documents and boards, and an author never waits for the append to see their own edit.

Figma [made a different choice](https://www.figma.com/blog/making-multiplayer-more-reliable/). It writes changes to a journal in DynamoDB asynchronously, and its goal was to lose less than 1 second of changes in a crash. Before the journal, a crash could lose up to 60 seconds of changes. In 2022, Figma reported that 95% of edits were saved within 600 ms. The article doesn't say whether other users can see a change before it's saved.

### Latency budget

This is the time until Bob sees one of Alice's edits when they're in the same region:

| Step | Time |
| --- | --- |
| Alice's client to the edge | 25 ms |
| Edge to room, checks and transform | 3 ms |
| Wait for an append that's already running | up to 10 ms |
| Append committed in two zones | 10 ms |
| Room to Bob's edge | 2 ms |
| Edge to Bob's client, and the next frame on screen | 25 ms + up to 16 ms |

That adds up to at most about 91 ms. The 300 ms p99 target leaves time for slow networks and database commits. It also covers an acknowledgement that holds up Alice's next edit, and the 100 ms frames used for busy documents (section 17).

### Opening a document

![With no room open, S4 checks that it owns slot 812, then loads the snapshot at revision 1000 and replays revisions 1001 to 1015. In one step, the room adds the new client and sends it the content at 1015. Revision 1016 arrives later on the same connection.](assets/collaborative-editing/05-open-and-join.svg)

If `d42` doesn't have a room, the server that owns its slot creates one. It makes sure epoch 307 is in the head row, then loads the snapshot at revision 1000 and the 15 revisions after it. Reading the snapshot takes about 50 ms, and reading the revisions takes another 10 ms. Even the most the room normally replays, 500 revisions, takes about 5 ms if each takes 10 µs.

After the permission check, the room adds the client to its list and prepares the content at revision 1015 in one step. Nothing else can run between those two actions. The room sends the content, then revision 1016 and every later one, in order on the same connection. If it copied the content before adding the client to the list, revision 1016 could be committed between the two steps and the client would miss it.

A returning client sends its generation and last revision. If the generation matches and the revisions are still available, the room sends only what's missing. For a large board, the client can download a recent snapshot from object storage using a short-lived URL. It then asks the room for later revisions, so the room doesn't have to send tens of megabytes. Clients also check that revision numbers have no gaps. If one is missing, they wait and ask for it.

### Checking that clients match

Clients and rooms must apply and transform edits in exactly the same way. Share one implementation, or run the same test cases against every implementation.

Clients also check the content in production. Every 100 revisions, a client with no unsaved edits sends a hash of its content and its revision number. The room saves its own hash at each of those revisions. If they don't match, the client saves its recent edits for debugging and loads the document again. The mismatch also alerts an engineer, because reloading one client doesn't fix the bug.

---

## 11. The client: unsaved edits, retries and offline work

### Typing while an edit is being saved

At revision 1012, Bob's client shows `Ship Friday`. Bob types ` 5pm`, and the client sends B3:12. Before it's acknowledged, Bob types `!`. The client doesn't send a second edit yet. It keeps `!` in its **buffer** and combines any new typing with it. The edit it has sent, B3:12, is **in flight**.

![Bob's client starts with "Ship Friday 5pm!" on screen, insert(11, " 5pm") in flight and insert(15, "!") in the buffer. When revision 1013 inserts "on " at index 5, the two edits move to 14 and 18, and the screen changes to "Ship on Friday 5pm!". After revision 1014 is acknowledged, "!" is sent as B3:13 with base 1014 and becomes revision 1015.](assets/collaborative-editing/06-client-states.svg)

| What happens | Screen | In flight | Buffer |
| --- | --- | --- | --- |
| Bob types ` 5pm`, then `!` | `Ship Friday 5pm!` | B3:12 `insert(11, " 5pm")`, base 1012 | `insert(15, "!")` |
| Revision 1013 arrives: `insert(5, "on ")` | `Ship on Friday 5pm!` | B3:12 `insert(14, " 5pm")` | `insert(18, "!")` |
| B3:12 is acknowledged as revision 1014, so the buffer is sent | `Ship on Friday 5pm!` | B3:13 `insert(18, "!")`, base 1014 | empty |
| B3:13 is acknowledged as revision 1015 | `Ship on Friday 5pm!` | empty | empty |

When revision 1013 arrives, the client transforms it past the in-flight edit and then past the buffer. It then applies the result to the screen. At each step, it also transforms its own edit past the incoming revision, so the next pair is written for the same text. If a buffered edit has nothing left to do, the client drops it. It still sends an in-flight edit, even if it no longer changes anything, because it needs an acknowledgement for that id.

With one edit in flight, its base is always a revision the room has stored. [Google described the same rule for Docs](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html) in 2010. The server kept the revision log, but didn't need to track each client's state. On a slow connection, each edit contains everything typed while the previous one was being saved. It doesn't slow down the author's own screen, but other people see those changes later.

### Losing an acknowledgement

Suppose the room stores B3:12 as revision 1014, but Bob loses the connection before the acknowledgement arrives. Bob's client doesn't know that the edit was stored. It reconnects with `have: 1012` and sends B3:12 again with the same id. The room finds it at revision 1014 and doesn't store it again. The client receives 1013, then sees its own id in 1014 and treats that as the acknowledgement. If it had created a new id, everyone would see ` 5pm` twice.

### Working offline

While offline, the client combines new edits into the buffer. It saves the buffer and any in-flight edit in browser storage. When it reconnects, it opens the document again and resends the in-flight edit with the same id and its latest base. If it had nothing in flight, it sends the buffer as the next edit. The room keeps the latest 500 revisions in memory, so it can transform an edit with a recent base.

Each `open` starts a new session, and every edit includes its session number. For each client id, the room accepts edits only from the latest session. This drops any delayed copy from an older one.

If the base is too old, the room rejects the edit with `stale_base`. This protects a busy room from spending its time on one returning client. The client asks for a combined catch-up, and then:

1. The room checks whether it has already stored the client's in-flight edit. If the edit is waiting to be saved, the room waits for that append to finish. If the edit has been stored, the room finds its revision, N.
2. If the edit has been stored, the server combines the missed revisions before N into one edit and those after N into another. If it hasn't, the server combines all the missed revisions.
3. The client transforms its unsaved edits past the combined edits. At revision N, it treats its own edit as acknowledged.
4. The client sends its next unsaved edit with the current revision as its base. If its in-flight edit hasn't been stored, it sends that edit first with the same id.

Suppose a client has 5,000 unsaved edits and has missed 20,000 revisions. Transforming each edit past each revision takes 100 million operations. Combining the edits on each side leaves only two large edits to transform, or three if the server has to split the missed revisions at revision N. The cost depends on how much text and formatting those edits contain.

> [!CAUTION]
> A combined catch-up can give a different result from transforming past each revision separately. Start with `ab`. The client's unsaved edit is `insert(0, "X")`. The missed revisions are `insert(1, "Q")` and then `delete(0)`. Transforming past them separately gives `XQb`, but transforming past their combined edit gives `QXb`. The client must update its edit first and then send it with the current base. If the room transformed the old edit itself, the client and server could end up with different text.

### When the server can't accept an edit

- If the person's access has been removed, the room rejects the edit with `not_allowed`. The client makes the document read-only but keeps the unsaved text on the device, where the user can copy it.
- If the client has been offline for more than 30 days, the revisions it needs may have been deleted. It first saves its unsaved content and the last content it synced. Then it loads the current document and shows what changed between the two saved copies. The person chooses which changes to add as new edits.
- If an edit is invalid or too large, the client saves a copy of its text, returns to the last server revision, and offers the saved text as a copy.

The app shows "Saving" while it has edits in flight or in its buffer. It shows "Saved" only when both are empty.

### Undo

Undo is a new edit. Each client keeps inverse edits for its own recent changes. If Alice undoes A7:31, the client sends an edit that deletes `on `. When another revision arrives, the client transforms these inverse edits past it, so they still refer to the right text. On a board, undo changes a property only if it still has the value that person set. If someone else has changed it since, undo leaves it alone. [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md#undo) has a worked example for text.

---

## 12. One owner for each document

### Assigning documents to servers

![d42 hashes to slot 812. The placement table assigns slot 812 to S4 with epoch 307. S4 renews one 10-second lease for the whole server, and edges keep a copy of the table. d42's head row also has epoch 307, which the database checks on every append.](assets/collaborative-editing/07-placement.svg)

An edge hashes `d42` to slot 812, then finds S4 in its copy of the placement table. If the table has changed but the edge's copy hasn't, S4 replies that it no longer owns the slot. The edge refreshes the table and tries again.

Each document server renews one 10-second lease every 3 seconds. All its slots depend on that lease. With 400 servers, that's about 130 renewals a second. A lease for every room would need 2.7M a second. When a server's lease expires, the placement service assigns its 164 slots to other servers and gives each slot a new epoch.

Hashing can choose a server, but it can't prevent two servers from claiming the same document. During a change, servers can have different lists of which servers are available. Both S4 and S9 could then think they own `d42`. Even when S4's lease expires, the log also needs a way to reject S4's appends. That's why it checks the epoch.

### Taking over safely

S4 owns slot 812 and has saved revision 1015. Bob's next edit, B3:14 `insert(8, "next ")`, is waiting in S4's memory. S4 last renewed its lease at 0 seconds and then pauses:

![At 0 seconds, S4 renews its lease and pauses with B3:14 waiting. At 10 seconds, its lease expires. At 10.5 seconds, S9 gets slot 812 with epoch 312. It puts 312 in the head row, reads revisions through 1015, and opens the room. Bob resends B3:14, and S9 saves it as revision 1016. At 15 seconds, S4 wakes and tries to append with epoch 307. No row matches, so nothing is saved and S4 closes its room.](assets/collaborative-editing/08-takeover.svg)

1. S4's lease expires at 10 seconds. At 10.5 seconds, the placement service assigns slot 812 to S9 with epoch 312.
2. When a client opens `d42` on S9, S9 records epoch 312 in the head row before it reads any revisions. The update is shown below.
3. After that update commits, S9 reads the latest snapshot and every revision through 1015. No append with epoch 307 can commit after the update.
4. Bob's client opens `d42` again through its edge and resends B3:14. S9 saves it as revision 1016, and the text becomes `Ship on next Friday 5pm!`.
5. S4 wakes at 15 seconds and tries to append its copy of B3:14. The head row has epoch 312, so S4's update matches no rows and the transaction rolls back. S4 closes its room.

This is the update from step 2:

```sql
UPDATE doc_heads SET epoch = 312
 WHERE doc_id = 'd42' AND epoch < 312
RETURNING head_rev;   -- 1015
```

If S4's append had committed before S9's update, `head_rev` would be 1016 and S9 would load B3:14 from the log. When Bob resent the edit, S9 would find its id and acknowledge revision 1016. Either way, the log has it once.

The update might return no row. If S9 reads the row and finds epoch 312, it already recorded the epoch before. This can happen if its first response was lost, or if a room is reopening on S9. If the epoch is higher, another server has taken over and S9 doesn't open the room. Before reopening a room with the same epoch, S9 must wait for any append from the old room to finish. If it can't tell, the head check stops the next append, and the room reloads before trying again.

> [!WARNING]
> S9 must record epoch 312 before reading the log. Otherwise, S4 could commit revision 1016 after S9 has finished reading at 1015. S9's next append would fail, but until then people could see old text in a quiet document. Figma uses a [lock table and conditional journal writes](https://www.figma.com/blog/making-multiplayer-more-reliable/). Its servers use strongly consistent reads, and read the journal only after taking ownership.

### What the lease and epoch each do

| | Lease | Epoch |
| --- | --- | --- |
| Stored in | placement service | the document's head row |
| What it does | Detects that a server has stopped, so its slots can move | Stops a replaced room from saving edits |
| What it can't do | Stop a paused server whose append arrives later | Detect a failed server, or stop an old room from showing old text |

[Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) explains why clocks and leases can't replace the epoch check.

The epoch check also makes it safe to move a slot before its lease expires. For example, the placement service could move S4's slots if many edges report refused connections. Waiting for the lease avoids moving documents when a server is only briefly slow.

An old room might have no edits to append, so its epoch never gets checked. Each server watches the placement table and closes its rooms in any slot that has moved. A server that can't reach the placement service may miss that change. Once its lease expires, it stops starting rooms. It also checks a room's head row before letting in another client. Rooms with no recent appends check their head rows every 30 seconds. If the epoch has changed, the room closes, and its clients open the document again on the new owner.

### How long a failed server takes to recover

If a server fails just after renewing its lease, that lease takes 10 seconds to expire. Assigning a new owner takes about half a second. The edges then reopen the rooms their clients were using. The failed server's 164 slots move to as many as 164 other servers, with about 122 rooms in each slot. Inkwell spreads these openings over about 2 seconds for each server, and opens rooms with unsaved edits first.

The last of those rooms should open in about 12 to 14 seconds, which is within the 15-second target. During that time, people can keep typing in their clients, but they can't see each other's new edits. Once the rooms reopen, clients send their unsaved edits again.

### Planned moves and deploys

When a server is restarting, its slots move a few at a time. Each old room stops accepting new edits, saves the ones it has already numbered, and tells the edges that it's moving. The placement service gives the slot to the new server with a higher epoch. Edges keep the WebSockets open and tell each client to open the document again. Each client sends its last revision to the new room and resends its unacknowledged edit. The pause is usually under a second. If the old server doesn't answer, the new epoch still makes the move safe.

Only a few servers restart at once, so loading thousands of rooms doesn't slow the log and object storage for everyone.

### When the placement service is down

Servers can't renew their leases during a placement outage. If every room closed when its lease expired, 8M open documents would close at once. Instead, existing rooms keep saving edits because the log still checks every append's epoch. Rooms with no appends check their head rows every 30 seconds. If all 8M rooms did this, they'd make about 270K reads a second, or 1,300 on each log shard. Edges keep using their current placement table.

No rooms can move until the placement service returns. If a document server fails during that time, its documents can't be edited. Servers whose leases have expired don't start new rooms either, so nobody can edit a document that isn't already open. Inkwell can still show one read-only by loading its latest snapshot and revisions from storage. Run the placement service on three or five replicas in different zones, and keep the edit path independent of it once a room is open.

---

## 13. Snapshots, version history and restore

![d42's revision log and the snapshot at revision 1000. A room loads that snapshot and then replays revisions 1001 to 1015. To see 3 pm on Tuesday, history replays from the snapshot at 500 to revision 842. To restore revision 1012, the room adds an edit as revision 1016 and keeps the existing revisions.](assets/collaborative-editing/09-history.svg)

### Writing a snapshot

Every 500 committed revisions, the room copies its content and the last edit number for each client. It also writes a snapshot when a document with new revisions closes. Only committed revisions are included, never edits waiting to be saved. The room uploads the file and then adds a row for it in `snapshots`. If the upload succeeds but the row doesn't, a cleanup job deletes the unused file after a week.

A room can write a valid snapshot even after another server takes over, because committed revisions don't change within a generation. If the old owner and the new owner each write a snapshot at revision 1000, both are valid, even if their files have different hashes.

More frequent snapshots make documents faster to open, but they use more storage writes. A snapshot every 500 revisions normally keeps the part to replay to 500 × 200 bytes = 100 KB. If snapshots fail, that part keeps growing. Alert when a document has more than 2,000 revisions since its last snapshot.

### Viewing an older version

To show `d42` at 3 pm on Tuesday, Inkwell finds the last revision with `committed_at` at or before that time. In this example, that's 842. It loads the snapshot at 500 and replays revisions 501 to 842. Each revision has a `user_id`, so the page can show who made each change.

Old snapshots that aren't saved versions are kept for as long as Inkwell keeps the revisions after them. Once it deletes those revisions, people can open only saved versions from that period.

### What to keep

| Age | What's kept | What people can do |
| --- | --- | --- |
| Up to 30 days | every revision | open any revision or point in time |
| Up to 1 year | named versions, plus at most one automatic version a day | open those versions |
| Over 1 year | named versions, plus one automatic version a month | open those versions |

Inkwell makes an automatic version when an editing session ends, after 10 minutes without changes. It keeps all of them for 30 days, then thins them out as shown in the table. [Google Docs](https://developers.google.com/workspace/drive/api/guides/change-overview) may combine editor revisions too, so its API might not list every change. Before deleting revisions, Inkwell follows the checks in section 7.

### Restoring an older version

Suppose Alice restores revision 1012 from 1015. The current text is `Ship on Friday 5pm!`, and revision 1012 says `Ship Friday`. The room compares the two and creates one edit: keep 5 characters, delete 3, keep 6, and delete 5. It stores the edit as revision 1016, and other clients apply it like any other revision. Revisions 1013 to 1015 stay in the history, so Alice can undo the restore. If another edit arrives with base 1015, it's transformed past 1016 as usual.

Don't restore by changing `head_rev` back to 1012. A later edit would then try to reuse number 1013, while some clients might already have revision 1015.

---

## 14. Formatting, comments and structure

Inkwell stores a document as one long sequence. Each character can have attributes such as `bold`. An edit goes through the sequence from the start, keeping, inserting, deleting or formatting runs of characters. In the examples, `insert(8, "next ")` means "keep 8 characters, then insert". `format(5, 14, bold)` makes the characters from index 5 up to, but not including, 14 bold.

### Inserting text in a phrase someone else is making bold

Go back to revision 1015, `Ship on Friday 5pm!`. Alice makes `on Friday` bold with `format(5, 14, bold)`. Concurrently, Bob uses `insert(8, "next ")` to add `next ` before `Friday`. Alice wants the whole phrase to be bold, and the new word is now inside it.

![Bob's insert becomes revision 1016. Without a formatting rule, every screen agrees but "next " isn't bold. If only the range grows, the server makes "on next Friday" bold, but Alice's client doesn't make "next " bold, so the copies differ. With the rule in both directions, every screen makes "on next Friday" bold.](assets/collaborative-editing/10-formatting.svg)

Suppose the room stores Bob's insert first, as revision 1016. There are three possible rules:

| Transform rule | Server, after Alice's format | Alice's client, after Bob's insert |
| --- | --- | --- |
| Formatting doesn't apply to concurrent inserts | `next ` isn't bold | `next ` isn't bold |
| The bold range grows around the insert | all of `on next Friday` is bold | `next ` isn't bold, so the copies differ |
| The range grows, and an insert strictly inside a formatted range gets its formatting | all of `on next Friday` is bold | all of `on next Friday` is bold |

The first rule meets TP1, but it doesn't do what Alice wanted. [Quill's Delta library](https://github.com/slab/delta) works this way. Google's [2010 description](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs_22.html) says that a style range grows around an insert: transforming `bold 10-20` past a three-character insert at 15 gives `bold 10-23`. The post doesn't describe the other direction.

The second rule fails because it covers only one direction. The server transforms Alice's format past Bob's insert, and the range grows to `format(5, 19, bold)`. Alice's client has already made the old text bold, so it transforms Bob's insert past Alice's format. If that insert doesn't get the formatting, `next ` isn't bold on Alice's screen and the copies differ. The last rule handles both transforms, so both copies match. A complete editor also needs these rules:

- If text is inserted at the start or end of a formatted range, the transform doesn't change its formatting. When someone types it, their editor chooses the formatting and includes it in the insert.
- If concurrent edits set different attributes, such as bold and red, the text gets both.
- If they set the same attribute, such as red and blue, the value in the later revision wins.

> [!WARNING]
> Run random tests of TP1 that include formatting, overlapping ranges, deletes, and inserts at both edges of a range. Check the intended formatting separately, because the first rule passes TP1 but leaves `next ` plain.

Attaching bold to character ids, as Peritext does, isn't part of Inkwell's OT design because its characters don't have permanent ids. Peritext fits the CRDT version in section 20.

### Comments

Suppose Alice selects `Friday` and adds comment `c7`. Inkwell first saves its text, its author and the quoted text, `Friday`. Alice's client then sends an edit that adds the attribute `comment:c7` to those six characters. This mark moves with the characters, like their formatting. The inside-the-range rule also applies to marks. Each comment has its own attribute, so marks can overlap.

- If the edit that adds the mark is never stored, a cleanup job removes the comment. It waits at least 30 days, so a mark created offline still has time to arrive. The job checks whether the edit was stored, even if no marked text is left.
- Pasting text removes its comment marks. Otherwise, the copy would point to the original comment.
- If someone deletes all the marked characters, the comment has no mark left, but it keeps the quoted text. This also happens if Alice adds the comment while Bob deletes the text and Bob's edit is stored first. Alice's mark then has no characters to apply to.

The room checks that a commenter sends only suggested edits and changes to their own comments' marks. Deleting a comment also removes its marks.

### Suggested edits

In suggesting mode, inserted text has an attribute such as `suggest_insert:s3`. Text someone suggests deleting stays in the document with `suggest_delete:s3`. To accept a suggestion, the app deletes the text marked for deletion and removes the mark from the inserted text. To reject it, the app deletes the inserted text and removes the deletion mark.

If one reviewer accepts a suggestion while another rejects it, and both send normal edits, the document can lose both the original text and its replacement. Instead, each client asks the room to resolve `s3`, and the room creates the edit. The first decision wins, and the second reviewer is told that `s3` has already been resolved. The request includes its base. If the suggestion has changed since then, the room asks the reviewer to look at it again.

### Paragraphs, tables and blocks

When Alice presses Enter, Inkwell inserts a line-break character. The text after the break doesn't change, so if Bob is typing there, the normal transform moves the edit.

Some editors make each paragraph a separate object, or **block**, with its own text. If Alice presses Enter in the middle of a block, the second half moves to a new block. An edit Bob makes to that half at the same time may still point to the old one. The editor needs a rule to find the text in the new block. [Notion's CRDT](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts) keeps an id for the text when a block is split, along with search labels that show which piece of it each block holds.

Tables need ids for their rows, columns and cells. If one person deletes a row while another types in it, the product might let the deletion win and keep the cell text in history. Another choice is to restore the row. Either way, the room uses the same rule whichever edit arrives first.

---

## 15. Boards: objects, dragging and large canvases

Board `w9` has a note with id `A7-204`. This section calls it N5, and uses similar short names for other objects. At revision 57, N5 is white, at (100, 80), inside frame F2. For each property, the room keeps the value from the latest revision that set it.

### Last write wins for each property

Alice moves N5 to (400, 120) while Bob makes it yellow. They change `pos` and `color`, so both changes are kept. If Alice and Bob move N5 to different places, the position in the later revision wins. The other position is lost, but the note itself is still there and someone can move it again. Replacing a whole paragraph of text that way would lose too much work.

A property edit doesn't need a base revision because setting `pos` doesn't depend on its old value. The room checks it and gives it a revision number. One edit can update several properties or objects, such as moving 30 selected notes. The whole edit becomes one revision, so nobody sees a partly moved group.

### Showing your own change without flickering

Alice moves N5 to (400, 120). Before that move is saved, Bob's move to (250, 300) becomes revision 58. If Alice's client simply applied each update, N5 would jump to Bob's position and then back again when Alice's move became revision 59.

![Alice's client has two layers. The server layer starts at (100, 80), and the local layer has (400, 120), so Alice sees (400, 120). Revision 58 changes the server layer to (250, 300), but the screen doesn't change. After revision 59 is acknowledged, the server value is (400, 120) and the local layer is empty. If Alice's edit is rejected, the screen shows (250, 300).](assets/collaborative-editing/11-board-layers.svg)

The client keeps two layers for each property. The **server layer** has the latest stored value, and the **local layer** has Alice's value until it's acknowledged. If there's a local value, it's the one shown on screen:

| What happens | Server `pos` | Local `pos` | Alice sees |
| --- | --- | --- | --- |
| Before the drag | (100, 80) | none | (100, 80) |
| Alice drops N5 | (100, 80) | (400, 120) | (400, 120) |
| Revision 58 arrives from Bob | (250, 300) | (400, 120) | (400, 120) |
| Alice's edit is acknowledged as revision 59 | (400, 120) | none | (400, 120) |
| If Alice's edit is rejected instead | (250, 300) | none | (250, 300) |

If Alice moves N5 again before the first move is acknowledged, that acknowledgement updates the server layer but leaves the newer local value in place. The server still sends values for properties with local changes, so a rejected edit can fall back to the right value. [Figma](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) also keeps showing unacknowledged changes, and discards incoming values that conflict with them.

### Deletes, parents and layers

- If Alice deletes N5 before Bob's move reaches the room, the room rejects Bob's edit with `object_deleted`. If Bob moved several notes, the room drops only the change to N5 and says so in the acknowledgement. Undoing the delete recreates N5 with the same id, using the values Alice's client kept. In Figma's 2019 design, the client that deletes an object keeps its data for undo.
- A frame can contain notes and other frames. When the room deletes a frame, it deletes everything inside it in the same revision. If another client adds a note to the frame first, the note is deleted too. If the note arrives after the delete, the room rejects it because its parent is gone.
- If Alice moves frame F1 into F2 while Bob moves F2 into F1, accepting both would create a loop. The room rejects the second move. Figma's server does the same.

Each object's `order` is a **fractional index**, a string that sorts between its neighbours. Putting a note between `a` and `b` might give it `aV`. Reordering one note changes only its `place`, not the other notes. If two clients choose the same value under the same parent, the room gives the second note a different value between `aV` and `b`. The acknowledgement includes the new value. Figma's server also [assigns a unique position to the second insert](https://www.figma.com/blog/realtime-editing-of-ordered-sequences/) when two positions would otherwise be identical.

Repeated inserts in the same place make these strings longer. If one gets too long, the room gives all of that parent's children new values in one revision. Two groups of objects added at the same place can also end up mixed together. People can fix that on a board, but it would scramble words in text.

If two people change a note's text as an LWW property, one whole change is lost. When people need to edit a note's text together, give its text the OT rules in this note. Its revisions still go through the board's room.

### Dragging an object

A drag can create 60 positions a second. Saving each one would add 60 revisions a second, but only the final position needs to be saved.

![While Alice drags N5, the client sends its position in presence updates at up to 10 a second. These aren't saved. When Alice drops it, the client sends one edit, set(N5, pos = (400, 120)), which is saved as a revision. If Alice's client disconnects during the drag, the preview expires and everyone sees the last saved position.](assets/collaborative-editing/12-drag.svg)

During the drag, the client sends the current position as a **drag preview**, up to 10 times a second. Previews go through presence (section 16), so a newer position can replace an older one that hasn't been sent. When Alice drops N5, the client sends `set(N5, pos = (400, 120))`. Once that edit commits, other clients remove the preview and show the saved position. If Alice's client disconnects during the drag, the preview expires and everyone sees the last saved position.

### Loading only part of a large board

A board with 100,000 objects at 500 bytes each is about 50 MB. Its snapshot is split into pages and smaller areas. A client first loads the part on screen, plus anything needed to draw it.

![Alice's view includes N5, frame F2, and an arrow to N8. Because the arrow needs N8, the client also loads N8 from outside the view. When N5 moves into view, the room sends the whole note. When N5 moves out, the room tells the client to remove it.](assets/collaborative-editing/13-board-area.svg)

The room keeps a spatial index and a list of the areas each client can see. When a saved move changes N5's position, the room checks whether N5 was visible to the client before and after:

| Before the move | After the move | What the client gets |
| --- | --- | --- |
| outside | outside | no object update |
| inside | inside | the changed property |
| outside | inside | N5 and everything needed to draw it |
| inside | outside | a message to remove N5, unless another visible object needs it |

A visible arrow might point to N8 outside the view. The client needs N8's position to draw the arrow, so the room sends N8 and its later changes too. When a move, link or parent changes what the client needs, the room updates that set.

Each message gives the range of revisions it covers, so skipping objects outside the view doesn't look like a gap. When Alice pans to a new area, the room adds it to the client's subscription and reads its state at the current revision in one step. The client gets that state before any later updates. For content checks, it hashes only the objects it has loaded.

Figma's [dynamic page loading](https://www.figma.com/blog/speeding-up-file-load-times-one-page-at-a-time/) uses a graph of what each object depends on to choose which changes to send. It reported a 33% speed-up on its slowest, most complex file loads and 70% fewer nodes in the client's memory. Editors may need more than what's drawn on screen. For example, editing a component can also change its instances on other pages.

---

## 16. Presence: cursors, selections and pointers

Presence shows who's here and what they're looking at or doing. It includes cursors, selections, pointers, visible areas and drag previews. The room keeps each client's latest state in memory. It isn't saved as a revision or included in a snapshot, so a late or lost update doesn't affect the document.

### A cursor belongs to a revision

After revision 1015, Bob's cursor is at index 8, just before `Friday`. Bob's client sends `cursor: 8, rev: 1015`. The same index can point somewhere else in another revision. If Alice has already applied Bob's next edit, revision 1016 (`insert(8, "next ")`), the client moves Bob's cursor from 8 to 13.

![Bob's cursor is at index 8 in revision 1015, "Ship on Friday 5pm!". Alice's client has applied revision 1016, which inserts "next ", so it shows Bob's cursor at 13, still before "Friday". If Alice's client were at revision 1014, it would wait for revision 1015 before showing the cursor.](assets/collaborative-editing/14-presence.svg)

- If the cursor is from an older revision, the client transforms its index past the revisions after it. Then it moves the index past its own unsaved edits.
- If the cursor is from a newer revision, the client waits until it has applied that revision. Meanwhile, it keeps only the latest state from that person.
- If the client no longer has the revisions it needs, it ignores the cursor and waits for a new one.

This example treats Bob's cursor as attached to `Friday`, the text on its right. If text is inserted exactly at the cursor, the app needs to choose whether to attach the cursor to the text on its left or right. Every client must use the same rule. If Bob selects text, presence sends the start and end. Each client moves both.

### Sending one frame instead of every movement

A **presence frame** combines recent updates and keeps only the latest from each person. A room sends at most one frame every 100 ms. It sends each edge one copy of the frame, and the edge sends it to that document's clients. The table assumes everyone's pointer is moving. It doesn't count messages for joining, leaving or refreshing presence:

| Method | 20 people | 100 people |
| --- | --- | --- |
| Each pointer is sent to every other person 60 times a second | 22,800 messages/s | 594,000 messages/s |
| Each pointer is sent 10 times a second | 3,800 messages/s | 99,000 messages/s |
| Each client gets 10 combined frames a second | 200 messages/s | 1,000 messages/s |

Frames reduce the number of messages, not the pointer data in them. A frame with 20 bytes for each of 100 people is 2 KB. Sending 10 a second to 100 clients takes about 16 Mbit/s. Show each client only the 50 nearest cursors, and list the other people by name or as a count. Figma allows [up to 200 cursors](https://help.figma.com/hc/en-us/articles/1500006775761). In Inkwell, viewers don't send pointers.

Presence and document edits can share a WebSocket, but use separate queues. Send edits first, while leaving some capacity for presence. If the presence queue is full, replace a person's older state with the new one. If a client's edit queue is full, stop sending, then have the client reconnect and catch up. Don't drop individual revisions.

### When someone leaves

When a client disconnects, its edge tells the room, which removes that client's presence. An edge can crash before sending that message, so clients also refresh their presence every 10 seconds. The room removes a client it hasn't heard from in 30 seconds. [Yjs awareness](https://docs.yjs.dev/api/about-awareness) also marks another client as offline after 30 seconds without an update. If a room moves, clients send their presence again when they open the document on its new server.

---

## 17. Scaling bottleneck: busy documents

The company plan, `d7`, has 100 editors and 5,000 viewers. Twenty editors type at once, each sending 5 edits a second. If every edit goes to every client separately:

```text
Edits into the room       20 × 5               = 100/s
Messages to clients       100 × (100 + 5,000)  = 510,000/s
```

The room can save 100 edits a second easily (section 10). Sending them to everyone is the bottleneck.

### Combining updates

![The room sends editors' revisions to edges in 100 ms frames, and each edge sends them to its editors. Viewers get one combined update each second. Editors get 1,000 messages/s and viewers get 5,000/s, for a total of 6,000 messages/s instead of 510,000.](assets/collaborative-editing/15-busy-document.svg)

- The room sends each update once to every edge that has clients in the document. The edge sends the same bytes to each client. Even if all 72 edges have clients for `d7`, the room sends 72 copies instead of 5,100.
- Each editor gets one **frame** every 100 ms. A frame holds every revision since the last one, in order. That makes 100 × 10 = 1,000 messages a second.
- Viewers have no unsaved edits, so the room combines each second's revisions into one edit for them. That makes 5,000 messages a second.

The total is 6,000 messages a second, 85 times fewer, plus acknowledgements and presence. Frames can delay other people's edits by up to 100 ms, and viewers can be a second behind. Authors still see their own edits immediately, and acknowledgements don't wait for a frame. Frames reduce the number of messages, but the edits still take up the same space, so watch bandwidth too.

Editors need every revision separately to transform their unsaved edits (section 11). If a viewer becomes an editor, the client first catches up and joins the editors' stream.

### Limits for large audiences

More people can have edit access, but anyone who joins after the first 100 editors can only view until one leaves. For an audience much larger than 5,000, publish a read-only copy through a CDN and update it every few seconds. A private copy still needs an access check, such as a short-lived signed link. Google tells people to [publish to the web](https://support.google.com/a/users/answer/9305685) when more than 100 people need to view a file at the same time.

### When a client is slow or sends too much

Each client has a 1 MB send queue on its edge. If the queue fills up, the edge closes the connection. The client reconnects and catches up, so it doesn't miss a revision or slow anyone else down.

Inkwell limits each client to 20 edits a second and 1 MB per edit. A "replace all" goes in one edit, so nobody sees it half done. If it's over the limit, the app asks the user to change a smaller part. If `d7` slows down other documents on S4, the placement service moves it to a dedicated server with a higher epoch (section 12).

### Why a document has only one room

Splitting `d7` between two rooms would give it two separate orders. Moving text between the halves, restoring a version or replacing text everywhere would need a transaction across both rooms. It wouldn't fix the bottleneck either, because clients would still need the same messages.

You can give independent parts, such as a board's pages or a workbook's sheets, their own rooms and logs. Moving an object between pages then becomes a saved, multi-step job that can be retried:

1. Mark the source object as moving, so its room rejects edits to it.
2. Create a hidden copy on the destination page.
3. Remove the source object.
4. Show the copy.

Every step uses the same move id. The object can disappear briefly, but it never appears twice, and no edits to it are lost.

### Large documents

Scanning from the start of a document to find index 800,000 is slow. Store the text in a balanced tree, such as a **rope** or **piece tree**, where each node holds the number of characters below it. The room can then find an index in O(log n) time. Clients draw only the text near the visible part of the page. Inkwell limits documents to 1 million characters and uses linked documents for longer work.

---

## 18. Access, safety and tenant isolation

### Checking access

The permission service checks access when someone opens a document. Their access can change while they have it open, so the room also checks their role on every edit.

| Role | Can do |
| --- | --- |
| Viewer | open the current document |
| Commenter | also suggest edits, and add and change their own comments |
| Editor | also edit, and view and restore history |

When Bob loses edit access, the permission service saves the change and sends an event to `d42`'s room. The room then rejects Bob's edits. If Bob can no longer view the document either, the room stops sending content and presence, and the edge disconnects Bob's clients. Nobody can take back text Bob has already seen or copied.

Events normally arrive within 5 seconds. Each access check also expires after 60 seconds. If it can't be renewed, the room stops that client's edits and updates, so a lost event can't keep old access open. Each result has a version number, so an older event can't replace a newer one. Permission caches and group lookups must meet the same deadline. If the permission service is down, nobody can open documents, and existing access ends as the checks expire.

A person's access could change while their edit is being saved. That edit can still commit within the 5-second or 60-second window. If that isn't allowed, the permission version must be checked in the same transaction as the append.

### Checking edits

Every other client will apply a stored edit, so the room must check each one first. It checks the format, indexes, attributes, object ids and parent links. It also checks the person's role, the edit's size and the document's size. The room must be able to apply the edit in memory before saving it. Clients must treat all text as untrusted and allow only safe kinds of links, so a shared document can't run someone else's script.

Set limits for each user and tenant on open documents, connections, edits, stored bytes and catch-up work. Check access before returning history, snapshots, comments or images. Image links are short-lived, but one that's already been issued works until it expires.

### Removing sensitive text from history

If someone pastes a password into a document and deletes it, the password is still in old revisions, snapshots and saved versions. An administrator can purge it:

1. Stop edits. Create a cleaned snapshot and start a new generation from it.
2. Delete or rewrite every affected revision, snapshot, version and comment quote. Rebuild search results, previews and exports.
3. Review offline edits from the old generation before adding them, so they don't bring the password back.
4. Keep an audit record of the purge without the removed text.

The purge must also cover Kafka, database backups, and old versions in object storage. If any of these can't delete the data immediately, document when it expires. A legal hold can block a purge, so decide in advance who can approve one.

---

## 19. Several regions

People connect to a nearby edge, but each document has one **home region** for its room and log. Suppose `d42`'s home is in Europe, and Alice is in the United States with a 90 ms round trip. Alice still sees their own typing immediately. Other people see it later, and each edit can contain several keystrokes typed while the client waits for an acknowledgement. If most editors move to another region, Inkwell can move the document's home region after a short pause.

### What a region failure can lose

| Replication | Effect on edits | If the home region is lost |
| --- | --- | --- |
| Asynchronous (Inkwell) | no wait for another region | The last few seconds of acknowledged edits may be missing. |
| Wait for a second region | adds about one round trip to each append, often 10 to 20 ms between nearby regions | The second region has every acknowledged edit. |

Waiting only delays acknowledgements and what other people see. If a customer can't lose an acknowledged edit when a region fails, use the second option for their documents.

Inkwell copies revisions, head rows and snapshots to region B. They can arrive at different times. Region B opens a document only from a snapshot for which it also has every later revision up to its chosen head.

### Preventing two home regions

Region A might be cut off but still running. Region B has its own copy of the head row, so changing that copy's epoch can't stop A's appends. Both regions use a **home-region lease** from a consensus group spread across three regions. Region A's log stops accepting appends early enough for any in progress to finish before the lease ends. Region B waits for the lease to expire, plus a margin for clock error. It then records a new epoch and opens the document. If it can't get the lease, it doesn't take over. [Object Storage](08-object-storage.md#16-replicating-to-another-region) uses the same rule. A region failover takes longer than moving a room, and clients keep new edits locally in the meantime.

### Clients that are ahead of region B

Suppose region A acknowledged revisions 1014 and 1015, but region B has only the revisions through 1013. Alice's and Bob's screens already show 1015.

![Region A saved revisions through 1015, but region B has only 1013. Clients are at generation 3, revision 1015. If region B used 1014 again in generation 3, clients would skip the new edit because they already have a 1014. Region B either recovers 1014 and 1015 from clients and starts generation 4 after 1015, or starts generation 4 after 1013 and keeps the missing edits for review.](assets/collaborative-editing/16-region-failover.svg)

If region B saved a different edit as 1014, those clients would skip it because they already have a 1014. To prevent this, every history has a **generation** number. Clients send their generation and revision when they reconnect, and region B checks both before accepting edits. It starts generation 4 in one of two ways:

1. **Recover the missing revisions from clients.** The room sends each committed revision with a message authentication code (MAC). Servers in both regions have the secret key, but clients don't. The MAC covers the document, generation, revision, edit id, author, time and edit, so a client can't fake or change it. Clients keep the last five minutes of revisions. Each author gets the full stored record in the acknowledgement, in case nobody else had the document open. Region B keeps the document read-only for 30 seconds while clients reconnect. It checks their records and adds the missing revisions in order, stopping at the first gap. Generation 4 starts after the last one it recovers. If that's 1015, clients at 1015 or earlier can keep editing. If it's 1014, clients at 1015 need a review.
2. **Continue without them.** If nobody can provide a valid revision 1014, generation 4 starts after 1013. A client at 1013 or earlier can switch to generation 4 and keep its unsaved edits. A client ahead of 1013 needs a review.

Recovery isn't guaranteed. The clients that have the missing revisions may be closed, and viewers with combined updates don't have the original revisions. A client that's ahead may have the only copy of an edit, so it must not simply reload. It saves its content, then shows the differences from region B for someone to review. Any edits they choose are sent as new edits with a new client id, because the old id may skip numbers that region B doesn't have. Automatically adding every difference could duplicate someone else's work.

If region A comes back, keep the revisions that region B never received separate, and review them in the same way. Compare edit ids first, because a client may already have resent some of those edits to region B. Don't merge the two logs automatically. [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) covers failover planning.

---

## 20. Using a CRDT instead

Use a CRDT when copies must merge without Inkwell's servers, or when the servers mustn't read the text. It can also be the cheaper choice if a library already supports your editor. Two servers can accept CRDT updates for the same document without agreeing on their order first. Once each copy has the same updates, it has the same content. [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md#10-ids-for-text-that-never-run-out) explains how text CRDTs work.

| Inkwell with OT | With a CRDT |
| --- | --- |
| Each edit has a base revision. | Each copy tracks the updates it has. |
| The room transforms late edits. | Each copy can merge updates in any order. |
| Revision numbers set the merge order. | Storage numbers don't affect the merge. |
| Only the current owner can append. | Several servers can accept updates, as long as they exchange all of them. |
| The room can read and check each edit directly. | The server needs the CRDT library to read and check updates. |

Yjs clients use a **state vector**, a short summary of the updates they have. In this example, Alice's client hasn't received Bob's latest update, and the server hasn't received Alice's. They exchange state vectors and send only what's missing:

![Alice's client has A7 through 31 and B3 through 11. The server has A7 through 30 and B3 through 12. They exchange state vectors. The client sends A7's missing update, and the server saves it before acknowledging it. The server sends B3's missing update. Both end with A7 through 31 and B3 through 12.](assets/collaborative-editing/17-crdt-sync.svg)

The figure counts edits to keep the example simple, but real Yjs clocks don't. A Yjs state vector doesn't cover deletes, so updates also include a set of deleted ids. [Yjs updates](https://docs.yjs.dev/api/document-updates) can arrive in any order or more than once. If one depends on another that hasn't arrived, Yjs holds it. The server saves an update before acknowledging it. When servers share a document, they must also check for and exchange missing updates. A pub/sub message alone can be lost.

### Storage and history

- Save each update, and periodically merge them into a snapshot. Other servers may add updates while that happens. Record exactly which updates the snapshot includes, and delete only those. A single storage number isn't enough if a smaller one can commit later.
- [`mergeUpdates`](https://docs.yjs.dev/api/document-updates) removes duplicates, but it doesn't garbage-collect deleted content. You have to load the document to do that. Don't remove a library's deletion markers yourself.
- Store the Yjs binary data. Rebuilding a live document from JSON gives its text new ids, so merging with an old client can duplicate everything. [Hocuspocus warns about this too](https://tiptap.dev/docs/hocuspocus/guides/persistence).
- A library may discard deleted content, so keep full saved versions. To restore one, add new updates that change the current document to match it.

### What still needs coordination

Access checks, size limits and rules such as "each title must be unique" still need coordination. If several servers are active, all of them must receive access changes within the same limits. A room is still useful for presence, permissions and storage, even though text can merge without it. [tldraw requires one room per document](https://tldraw.dev/docs/sync), and [Hocuspocus suggests](https://tiptap.dev/docs/hocuspocus/guides/scalability) splitting users between servers by document id.

With end-to-end encryption, the server can check who sent an update and how large it is, but it can't read the text. That means it can't check for comment-only edits, search the text, or make snapshots. Clients must do that work. When someone leaves, the others need a new key for later edits. The person who left can still read anything they could before, and the others need the old keys to read older versions.

---

## 21. Failure modes

### A document server stops

Its documents can't save edits. Check when its lease expired, who owns its slots now, and how quickly their rooms are opening. People can keep typing, and their clients resend unacknowledged edits when the rooms open. If recovery takes more than 15 seconds, look for slow snapshot reads, too many rooms opening at once, or rooms replaying far more than 500 revisions.

### Appends with an old epoch are rejected

A few rejections during a move are normal, because they come from the old room. Check that the old room closed and its clients moved. If a slot keeps changing owner, look for long pauses, failed lease renewals or a placement bug. Keep the epoch check on while you investigate.

<details><summary>An old room has people connected, but nobody is typing. How do they reach the new room?</summary>The log can't reject an old room that isn't appending. Edges that get the new placement table move their clients to the new room. If an edge can't get the new table, its clients stay with the old server. That server's lease has expired, so each room without recent appends reads its head row every 30 seconds. It sees the new epoch and closes, and the edge reconnects its clients.</details>

### Text appears twice after someone reconnects

Compare the edit ids on the two revisions. If they're different, the client created a new id for the retry. If they're the same, the uniqueness check failed. Save the id with the unsent edit, and enforce uniqueness when saving the revision. Remove the extra text with a normal delete, not by changing the log.

### One person's text is different

Their content hash doesn't match the room's. Before reloading their client, save its recent revisions and unsaved edits. Find the first revision where the hashes differ, then replay that part with the same client and room versions. Turn off the client version or type of edit that causes it. Reloading fixes one screen, but it doesn't fix the bug.

### A document won't open

Suppose every room fails when it replays revision 1187. First, try the last release that could open the document. If it works, make the new code apply the revision in exactly the same way. Don't edit or delete 1187, because clients and snapshots may already include its effect.

If no release can apply it, show the content at 1186 as read-only and save a copy of the log. Then start a new generation after 1186. Later edits may depend on 1187, so someone needs to review them before adding them. Section 18's checks should have rejected the edit before it was stored.

### Removed people can still see or edit a document

Compare when the permission service saved the change, when the room received it, and when each access check expires. Common causes are checking access only when a document opens, accepting an older result after a newer one, and using old group data from a cache.

### Offline edits stay on "Saving"

Check why the room is rejecting them. For `stale_base`, the client must catch up before sending the edit again. For `not_allowed`, stop sending it and let the person copy their text. If the revisions it needs are gone, show the differences for review. Never clear local edits just because the server rejected them.

### A busy document is slow for everyone

Compare the time spent in the room's queue, in the append, and in the edge queues. If appends are slow, check the log shard and batch sizes. If edge queues are growing, use frames for editors and combined updates for viewers. If the room's CPU is busy, look for large edits or old bases. A dedicated server helps only if other rooms are using the CPU.

### Boards stutter, or an object jumps back and forth

For stuttering, check whether clients send every pointer position, or whether presence uses the same queue as edits. Use 100 ms frames, replace old positions, and limit how many cursors each client sees. If an object jumps back and forth, the client is showing server values over unsaved local ones (section 15).

### Documents take longer and longer to open

Compare each document's head with its latest snapshot. If the gap is growing, snapshot writes are failing. Rooms can still replay from the last good snapshot. Fix the writer, then create snapshots gradually, starting with the largest gaps. Don't delete revisions until a newer snapshot has been checked.

### A deploy pauses many documents

Check how many slots are moving at once, and whether snapshot or log reads are queuing. Move fewer at a time and limit how many rooms open at once. Clients that lose their connection should wait a random time before retrying.

### Recent edits disappear after a region failover

Compare each client's generation and revision with where the new generation starts. Keep the local copies, and use recovery or review from section 19. Never delete a client's local copy just because it has a higher revision number. Check how far behind region B was. If the loss was too large, reduce that delay or wait for a second region on each append.

### What to monitor

| Measure | What it finds |
| --- | --- |
| Time from edit to acknowledgement, and to another person's screen | slow appends or delivery |
| Age of the oldest unsaved edit reported by clients | edits that can't be saved, although offline clients can't report them |
| Content hash mismatches, with a target of zero | merge or client bugs |
| Rejected edits and appends, by reason | old owners, removed access, bad clients and long offline sessions |
| Time to open a room, and revisions since its last snapshot | slow recovery and failed snapshots |
| Edge queue size and forced reconnects | slow clients or too many updates |
| Age of access checks | access that lasts too long |
| How far behind the region B copy is | how much a region failure could lose |

Don't put document text in metrics or normal logs. Debug samples can contain it, so restrict who can see them and delete them after a set time.

---

## 22. Migration playbook (S1)

1. Start with one server and one database. Use `(doc_id, rev)` keys, edit ids and the `doc_heads` epoch from the start, even though there's only one owner.
2. Add snapshots. Compare them with full replays before using them to open documents.
3. Move connections to separate edge servers, with reconnects and saved client edits.
4. Add slots, leases and the epoch check. Test paused owners and lost replies before you turn on automatic moves.
5. Send presence separately and in frames.
6. Add boards, with LWW properties and their own rules for deletes and parents.
7. Add saved versions, and then start deleting old revisions after section 7's checks.
8. Add frames for editors and combined updates for viewers when busy documents need them.
9. Add a second region, with generations, the home-region lease and recovery for clients that are ahead. Test failover before turning it on.
10. Add a CRDT for document types that need one.

### Moving from whole-document saves

Give each document a mode, starting with `whole`:

1. Change it to `migrating`. The old save API checks the mode in the same transaction as each save, so no old save can commit after this.
2. Import the latest content as revision 0, write a snapshot, and compare it with the original.
3. Change it to `revisions` and open it in the new editor. Old clients must reload. They first save any unsaved work so the user can compare it with the new document.

Before any new edits are saved, you can roll back by changing the mode. After that, stop edits, convert the latest content to the old format, and then change the mode. Don't roll back if the old format can't hold something, such as comments.

### Adding the epoch check

Add an epoch to every append, and log mismatches while there's still only one owner. Once every writer sends the right epoch, make the database enforce it. Turn on automatic failover only after that. If you need to roll back to code that doesn't send an epoch, first turn off failover and make sure there's only one writer.

### Changing the edit format

Suppose format 2 adds tables. First, deploy code that can read both formats to rooms, background jobs, history and clients. When a client opens a document, it lists the formats it supports. A client that doesn't support the document's format must update before it can edit, but it can view a version it's able to display. Then use a separate flag to start writing format 2 in a few documents.

To roll back, turn off that flag but keep the code that reads format 2. Keep support for each format for as long as any revision, snapshot, version or offline client may use it. Code changes must not change how existing revisions are applied.

### Moving a document type from OT to a CRDT

You can't make this change only on the server. OT edits use indexes and revision numbers, while CRDT updates use permanent ids. Clients, rooms, history and export must support both formats before you move any documents. For each document:

1. Stop edits and collect unsaved edits from connected clients. Offline edits will need a review later.
2. Convert the latest revision once, on the server. Save the CRDT's binary data with its new character ids. If each client did its own conversion, they'd create different ids and their merged text could be duplicated.
3. Check the text, formatting and comments. Start a new generation in the CRDT format, and then allow edits again.
4. Keep the OT log for history. Offline OT edits need a review before anyone adds them to the new document.

After CRDT edits have been saved, rolling back means converting the latest content to OT and starting another generation. That loses the CRDT's ids and anything OT can't store, so test it on copies first.

---

## 23. Staff-level tradeoffs

### Cost model (S2)

| Component | What sets the cost | At this note's numbers | What changes it |
| --- | --- | --- | --- |
| Revision log | edits a day, row size, days kept and copies | 28B edits a day, 504 TB on three copies, about 200 shards | how often a client that's alone sends edits |
| Document servers | open documents, and how many one crash can pause | 8M rooms on 400 servers | rooms per server, and how quickly idle rooms close |
| Edge servers | connections and bytes sent | 10M clients on 72 servers | idle connections, frames and queue limits |
| Saved versions | documents, versions and their size | 2 PB before redundancy | how many versions are kept, and whether each one stores only its changes |
| Snapshots | changed rooms closing, and revisions | 156M writes a day | revisions between snapshots |
| A busy document | people and messages | 6,000 messages/s instead of 510,000 for `d7` | frames and combined viewer updates |

- A million extra edits a day, kept for 30 days on three copies, take 1M × 200 B × 30 × 3 = 18 GB.
- Sending every keystroke as its own edit would take 3.6 times as much log storage, or 1.8 PB, and about 700 shards.
- One more saved version per document takes 2B × 50 KB = 100 TB.
- Limiting servers to 10,000 rooms would take 800 of them, but a crash would pause half as many documents.

OT costs engineering time, because every new type of edit needs tested transforms. A CRDT costs storage for ids and deletion markers, and the server needs its library to check edits. Compare both on real documents and your longest offline sessions.

### Team boundaries (S3)

| Team | Owns | Contract |
| --- | --- | --- |
| Edge | connections, authentication, routing and send queues | carries messages in order, without changing edits |
| Editing platform | rooms, presence, ownership, the log, snapshots and regions | `open`, `edit`, `catchup`, `content_at(doc, generation, rev)` |
| Documents and boards | edit types, merge rules, checks, and the client editor | shared `apply`, `transform` and `validate` code with its tests |
| History and privacy | versions, retention, restore and purge | `versions(doc)`, `restore(doc, rev)`, `purge(doc)` |
| Permissions | roles, groups and links | `check(user, doc) → role, version, expiry`, plus change events |
| Search and notifications | their indexes and delivery | read change events, but never write to the log |

One team owns each merge rule on both the client and the server. If separate teams owned each side, one could release a change before the other and break convergence. Only rooms append edits to the log. Other teams ask a room to make changes, including restores.

### Consistency by component

| Component | Consistency | When it's down |
| --- | --- | --- |
| Revision log | one order per document, saved on a majority of copies | Edits wait on clients. Open documents can still show their current content until access checks expire. |
| Room | only the current owner can append, but an old room may briefly show old text | Another server opens a room from the snapshot and log. |
| Client | its own edits show immediately; it matches the log once it has every revision and no unsaved edits | Keeps unsaved edits on the device. |
| Viewers' updates | in order, up to about a second behind | Reconnect and catch up. |
| Placement table | may be old on an edge | Existing rooms keep working, but no documents can move. |
| Snapshots | exact for one revision, which may be behind the head | Replay more revisions. |
| Access checks | 5 seconds normally, and 60 at most | Refuse new opens, and end access as checks expire. |
| Presence | the latest state, with no guarantee | Wait for the next update or a timeout. |
| Search | seconds to minutes behind | Rebuild it from documents. |
| Region B copy | normally a few seconds behind | Don't use it until the home-region lease ends and recovery or review is ready. |

### Comparing real systems

| System | How edits merge | Order and ownership | What's stored |
| --- | --- | --- | --- |
| Google Docs, as [described in 2010](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html) | OT | a server revision log, and one unacknowledged change per client | a log of changes |
| Figma ([2019](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/), [2022](https://www.figma.com/blog/making-multiplayer-more-reliable/)) | LWW per property | one process per file, with a lock checked on each journal write | a DynamoDB journal, and S3 checkpoints every 30 to 60 seconds |
| Notion ([blocks](https://www.notion.com/blog/data-model-behind-notion), [text](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts)) | a text CRDT based on RGA, with formatting based on Peritext | the server accepts or rejects a whole transaction in its block model | block records |
| [Fluid Framework](https://fluidframework.com/docs/concepts/tob/) | clients merge operations | the service gives each operation a number, sends it to clients and stores it | operations, plus [summaries](https://fluidframework.com/docs/concepts/summarizer/) from one elected client |
| Yjs with [Hocuspocus](https://tiptap.dev/docs/hocuspocus/guides/persistence) | a CRDT | merging needs no server order, and Hocuspocus suggests splitting users between servers by document id | Yjs binary data |

These sources are from different years and may not match each product today. Google's posts don't explain how Docs chooses and replaces a document's server. Figma's posts don't say whether other people can see a change before it's in the journal. Present this note's answers as design choices, not as how those products work.

---

## 24. Canonical prompts

- **Google Docs**: server-ordered OT, unsaved edits, comments, version history and taking over a document. Sections 10 to 14 cover most of it.
- **Figma or Miro**: LWW properties, parents and order, dragging, large boards and presence (sections 15 and 16). Decide whether people need to edit text inside objects together.
- **Notion or a wiki**: a tree of blocks with stable ids. Cover typing in a block while someone splits it, parent loops, access inherited from pages, and offline edits.
- **A spreadsheet**: give every row and column a permanent id, and store each cell under `(row_id, column_id)`, so adding a row doesn't change other cells' keys. A cell can use LWW. Formulas refer to those ids. The formula engine finds each cell's dependants, recalculates them for a specific revision, and rejects loops.
- **A code interview editor**: plain text, shared cursors and history. Run code in a separate sandbox, and record which revision it ran.
- **Overleaf**: each file can have its own log. A build uses a list of exact file revisions, so it never mixes files from different points in time.
- **Offline notes**: if devices must sync directly with each other, use a CRDT. If everything goes through a server, compare a CRDT with OT on your longest offline sessions.

---

## 25. Drill questions

1. Trace Alice's `on ` from the key press to Bob's screen. When is its order final, and when is it safe?
<details><summary>Answer</summary>Alice's client shows the text immediately, saves A7:31 in browser storage and sends it with base 1012. The room checks it, transforms it if needed, and numbers it 1013 in memory. That order becomes final when the log commits revision 1013 to two of three zones. The same commit makes the edit safe if one zone is lost. Only then does the room acknowledge it and send it to Bob, whose client transforms it past Bob's unsaved edits.</details>

2. Bob's client loses the acknowledgement for B3:12 and the room moves to another server. Why isn't the text added twice?
<details><summary>Answer</summary>The client keeps B3:12 in browser storage and resends it with the same id. The new room knows the last edit number stored for each client, from its snapshot and later revisions. If B3:12 is revision 1014, the room acknowledges 1014 and doesn't store it again. If it wasn't stored, the room stores it once. The unique index is a second check. The client also recognises its own id when it catches up through 1014.</details>

3. S4 pauses with Bob's edit waiting to become revision 1016, and S9 takes over with epoch 312. What happens if S4's append arrives before S9 records its epoch, or after? Why must S9 record it before reading the log?
<details><summary>Answer</summary>If S4's append commits first, the head becomes 1016. S9 then records epoch 312, reads Bob's edit from the log, and acknowledges it when Bob retries. If S9 records its epoch first, S4's append matches no head row and fails. S9 saves Bob's edit as 1016 when Bob retries. If S9 read the log first, S4 could commit 1016 after that read. S9 would then show old text until its next append failed the head check.</details>

4. If every append checks the epoch, why do you still need a lease? What happens when the placement service is down?
<details><summary>Answer</summary>The epoch stops an old owner from saving edits. The lease shows when a server has failed, so its slots can move. If the placement service is down, existing rooms keep saving because the log still checks their epochs. Rooms with no recent appends check their head rows every 30 seconds. Failed servers can't be replaced, and nobody can start editing a document that isn't already open, but it can still be shown read-only.</details>

5. Each append takes 10 ms. How can one document save more than 100 edits a second without showing people unsaved edits?
<details><summary>Answer</summary>While one append runs, the room transforms new edits past all earlier revisions, including the ones still being saved. It numbers the edits and keeps them in memory. When the append finishes, it saves up to 50 in one transaction, so the limit is 5,000 edits a second. It acknowledges and shares them only after they commit. If an append fails the epoch or head check, the room discards its copy in memory and closes. Clients resend their edits with the same ids.</details>

6. An append times out. What should the room do?
<details><summary>Answer</summary>The append may have committed, so the room must not give the edit another id. It stops sending acknowledgements, then reads the head row and the edit ids in that batch. If the batch is there, it continues. If its epoch and the old head are unchanged, it sends the same transaction again. If the first request arrives late, both expect the same head, so only one can commit. If there's a newer epoch, or the result is still unclear, it closes and a new room loads from the log.</details>

7. Why save an edit before showing it to other people? When could you show it first?
<details><summary>Answer</summary>If Bob sees an OT revision that's then lost, the indexes in Bob's next edits include characters the new room doesn't have. Saving first prevents this and adds about 10 ms before other people see the edit. Setting a board property doesn't depend on text indexes, so a product might show it first. It would have to accept some loss and let clients recover when they're ahead of the log. Figma writes to its journal asynchronously, but its article doesn't say when other people see a change.</details>

8. Bob returns after three weeks offline with 5,000 edits and has missed 20,000 revisions. How does Bob's client catch up?
<details><summary>Answer</summary>Transforming each edit past each revision would take 100 million operations. The client keeps its in-flight edit separate and combines the rest. It opens the document again, which starts a new session, so the room ignores delayed edits from the old one. The room checks whether it stored the in-flight edit, at revision N. The server combines the missed revisions, split at N if needed. The client transforms its unsaved edits past them, and then sends them with the current base. Transforming past each revision separately can give a different result, so the room must not transform the old version of the edit. If the revisions have been deleted, Bob reviews the differences instead.</details>

9. Alice makes `on Friday` bold while Bob inserts `next ` before `Friday`. Bob's edit is stored first. What happens if only Alice's bold range grows?
<details><summary>Answer</summary>The server transforms Alice's format past Bob's insert, so the range grows and "next " becomes bold. Alice's client already has the bold text, so it transforms Bob's insert past the format. If the insert doesn't get the format, "next " isn't bold there and the copies differ, which breaks TP1. Giving bold to inserts strictly inside the range makes both copies match and keeps Alice's intention. If neither rule applied, the copies would match, but "next " wouldn't be bold.</details>

10. Alice restores revision 1012 while other people are typing. How does it work, and why not set the head back to 1012?
<details><summary>Answer</summary>The room works out the edit that changes its current content to match revision 1012, and stores it as the next revision. Other clients apply it like any other edit, and concurrent edits are transformed past it. The old revisions stay, so Alice can undo the restore. Setting the head back would reuse revision numbers that clients already have. They would skip the new edits because their numbers look old.</details>

11. Alice moves N5 to (400, 120), but Bob's move to (250, 300) becomes revision 58 first. What does Alice see if Alice's edit is accepted next? What if it's rejected?
<details><summary>Answer</summary>Revision 58 changes the server layer to (250, 300), but Alice still sees (400, 120) from the local layer. If Alice's edit becomes revision 59, the server layer changes to (400, 120) and the local value is removed, so the note doesn't jump. If the edit is rejected, the local value is removed and Alice sees (250, 300). If Alice has moved N5 again in the meantime, the newer local value stays in place.</details>

12. A document has 100 editors and 5,000 viewers. What's the bottleneck, and how do you fix it?
<details><summary>Answer</summary>Twenty people typing make 100 edits a second, which the room can save easily. Sending every edit to 5,100 clients takes 510,000 messages a second. The room sends one copy to each edge. Editors get every revision in 10 frames a second, for 1,000 messages. Viewers get one combined update a second, for 5,000. The total is 6,000, plus acknowledgements and presence. Editors need separate revisions to transform their unsaved edits, but viewers have none. Before a viewer starts editing, the client catches up and joins the editors' stream.</details>

13. Bob loses access while `d42` is open. How quickly does it take effect, and what if the event is lost or arrives late?
<details><summary>Answer</summary>The event normally reaches the room within 5 seconds. Every access check also expires after 60 seconds, so a lost event can't keep old access open for longer. Results have version numbers, so an old one can't replace a newer one. The caches behind each check must be recent enough to meet the same limit. An edit that's already being saved can still commit within that window. If that isn't allowed, check the permission version in the same transaction as the append.</details>

14. Region A acknowledged revision 1015 before it failed, but region B has only 1013. How do you recover safely?
<details><summary>Answer</summary>Region B waits for A's home-region lease to expire, with a margin for clock error, so both regions can't append. It records a new epoch and asks reconnecting clients for revisions 1014 and 1015. It accepts only records with valid MACs, in order, up to the first gap. If it recovers both, generation 4 starts after 1015. Otherwise, it starts after the last revision it has, and clients ahead of that keep their copies for review. Edits chosen in a review get a new client id. If A returns, its missing edits are reviewed and never merged automatically.</details>

15. When would you choose a text CRDT, and what changes in the service?
<details><summary>Answer</summary>Use one if copies must merge directly or the server can't read the text. It can also be cheaper if a good library already supports your editor. Clients exchange state vectors and missing updates, and no longer send base revisions. Several servers can accept updates, as long as all of them get every update. Storage needs the CRDT's binary data, and cleanup must follow the library's rules. Access, size limits and unique names still need coordination. A room is optional for merging, but it's useful for presence, permissions and storage.</details>

16. Traffic grows ten times. What breaks first?
<details><summary>Answer</summary>It depends on what grew. Ten times as many edits means about 10M appends a second and 2,000 log shards. Ten times as many open documents means 80M rooms, or 4,000 servers with 20,000 rooms each. Ten times as many saved versions would take 20 PB. If existing documents get ten times as many viewers, the messages sent to clients become the bottleneck. Check the busiest documents and shards, because averages can hide them.</details>

### Mistakes that cost points

- Letting a whole-document save replace someone else's edits.
- Explaining OT or CRDTs without saying who owns the document, or when an edit is safe.
- Sending an OT edit to other people before it's saved.
- Giving a retry a new edit id.
- Using a lease without checking the epoch on every append.
- Reading the log before recording the new owner's epoch.
- Restoring an old version by moving the head back.
- Using one last-write-wins value for text that people edit together.
- Saving cursor and pointer positions in the log.
- Checking access only when a document opens.
- Splitting one document between rooms without keeping one order.
- Sending combined updates to people with unsaved edits.
- Reusing revision numbers after a region failover without a new generation.
- Saying that offline editing always needs a CRDT.

---

## 26. Quick reference

The 90-second answer: each open document has one room, which puts its edits in order. The room commits every revision before it acknowledges or shares it. Each append checks the owner's epoch and the last revision number. Clients show their own edits immediately and keep them until they're acknowledged. They retry with the same id. Text uses OT, and boards use last write wins for each property. If a server fails, its slots move, and each new owner records its epoch before reading the log. Documents open from a snapshot and the revisions after it, and restoring an old version adds a new revision. In busy documents, editors get every revision in frames, while viewers get combined updates. Presence is separate and never saved. Access changes also apply to open documents. After a region failover, a new generation stops clients from confusing old and new revisions.

| Item | Value |
| --- | --- |
| Edits | 100B keystrokes a day become 28B edits; about 1M edits/s at peak |
| Rooms | 8M at peak on 400 servers, at most 20,000 each |
| Connections | 10M on 72 edge servers |
| Revision log | 200 B a row; 168 TB per copy for 30 days, or 504 TB for three; about 200 shards |
| Snapshots and versions | 100 TB of current snapshots and 2 PB of saved versions, before redundancy |
| Append | about 10 ms; up to 50 edits each, or 5,000 edits/s for one document |
| Snapshots | every 500 revisions and when a changed room closes; 156M a day |
| Ownership | 65,536 slots; one lease per server, 10 seconds long and renewed every 3 |
| Recovery | 12 to 14 seconds after a server fails; target 15 |
| Offline | 30 days; `stale_base` if the base is more than 500 revisions old |
| Presence | at most 10 frames/s; clients time out after 30 seconds |
| Busy document | 100 editors and 5,000 viewers: 6,000 messages/s instead of 510,000 |
| Access changes | within 5 seconds, or 60 if the event is lost |

The order to present in 45 minutes:

1. Ask about text or objects, direct merging, offline time and the busiest document.
2. Size edits, rooms and messages to clients, then choose how edits merge.
3. Draw the edges, rooms, log and snapshots. Follow Alice's and Bob's edits through them.
4. Cover unsaved edits, lost acknowledgements, and a new owner taking over from a paused one.
5. Cover formatting and history for documents, or properties, dragging and presence for boards.
6. Finish with busy documents, access, region failure, cost and the migration plan.

---

## 27. Related notes and references

- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): transforms, TP1 and TP2, text CRDTs and deletion markers.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): paused owners, leases and fencing tokens.
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): send queues, reconnecting and draining edges.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): retries after a lost reply.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): assigning and moving shards.
- [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): replication delay and failover.
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): CDC, replay and idempotent consumers.
- [Chat and Presence](03-realtime-messaging.md), [Object Storage](08-object-storage.md) and [Presigned URLs](../02-identity-and-access/08-presigned-urls.md): message delivery, snapshots and image uploads.
- Nichols and others, *High-Latency, Low-Bandwidth Windowing in the Jupiter Collaboration System* (1995): OT with a central server.
- Google, [Conflict resolution](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs_22.html) and [Making collaboration fast](https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html) (2010): style ranges that grow, the revision log, and one unacknowledged change per client.
- Figma, [How Figma's multiplayer technology works](https://www.figma.com/blog/how-figmas-multiplayer-technology-works/) (2019): LWW properties, unacknowledged values, parents, deletes and undo.
- Figma, [Realtime editing of ordered sequences](https://www.figma.com/blog/realtime-editing-of-ordered-sequences/) (2017): fractional indexes and their limits.
- Figma, [Making multiplayer more reliable](https://www.figma.com/blog/making-multiplayer-more-reliable/) (2022): the journal, checkpoints and file ownership.
- Figma, [Speeding up file load times, one page at a time](https://www.figma.com/blog/speeding-up-file-load-times-one-page-at-a-time/) (2024): loading part of a file.
- Notion, [its block data model](https://www.notion.com/blog/data-model-behind-notion) and [How Notion handles concurrent editing with CRDTs](https://www.notion.com/blog/how-notion-handles-concurrent-editing-with-crdts): grouped changes, text merging and splitting blocks.
- Yjs, [Document updates](https://docs.yjs.dev/api/document-updates) and [Awareness](https://docs.yjs.dev/api/about-awareness): syncing updates and presence.
- Microsoft, [Fluid Framework's ordering service](https://fluidframework.com/docs/concepts/tob/): ordering on the server and merging on clients.
- Litt and others, *Peritext: A CRDT for Collaborative Rich Text Editing* (2022): formatting attached to character ids.

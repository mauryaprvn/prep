# Design Problem Patterns

## 1. How a category is defined

### The baseline design

Most "design X" prompts start from the same baseline. Clients reach a load balancer or API gateway, stateless application servers handle requests, a primary database with read replicas holds the records, a cache absorbs repeated reads, a queue with workers runs slow work in the background, a blob store holds files, and a CDN serves static bytes near users. The system-design-primer's "Design a system that scales to millions of users on AWS" builds this design step by step. A prompt whose requirements the baseline meets, such as a classifieds site or a task tracker at moderate scale, needs only the baseline and a sound data model.

### The differentiator

A **differentiator** is a requirement the baseline cannot meet, so the design needs a mechanism the baseline does not have. Ticketmaster is an example. In the baseline, two application servers can both read seat 14C as available, one from a replica and one from the cache, and both can write it as sold. Preventing the double sale needs a conditional write on the primary and a hold that expires if the buyer does not pay. Every prompt with the same requirement, one unit and many buyers, reuses those two mechanisms, so the requirement names the category.

Each category in sections 4 to 12 opens with its differentiator, lists its problems, and then gives the concepts, data structures, and algorithms that its problems share and that the baseline lacks.

### The commonality test

This note treats a design as seven decisions. Two problems belong to the same category when they make the same choice in at least four of the seven, which is 57% of the design.

| # | Decision | Question it answers |
|---|---|---|
| 1 | Source of truth | Which record is authoritative, and what is its shape? |
| 2 | Partition key | Which value shards the data and the traffic? |
| 3 | Write path | What happens synchronously on a write: a conditional update, an append, a fan-out? |
| 4 | Read path | Where do reads come from: a precomputed view, a cache, a scatter-gather query, a push? |
| 5 | Hot spot | Which key, row, or node saturates first as load grows? |
| 6 | Correctness rule | What must never happen, and how does the system recover after a failure? |
| 7 | Core structure | Which data structure or algorithm makes the main operation cheap? |

Ticketmaster and Airbnb booking match on five decisions:

| Decision | Ticketmaster | Airbnb booking | Same |
|---|---|---|---|
| Source of truth | one row per seat with a status | one row per listing per night with a status | yes |
| Partition key | event ID | listing ID | yes |
| Write path | hold with expiry, then conditional confirm | hold with expiry, then conditional confirm | yes |
| Read path | cached seat map, checked again at hold time | search index, checked again at hold time | yes |
| Hot spot | one event's on-sale moment | search traffic; contention per listing is low | no |
| Correctness rule | a seat is never sold twice; payment is idempotent | a night is never booked twice; payment is idempotent | yes |
| Core structure | seat map | date-range check over night rows | no |

WhatsApp and Facebook Live comments both push messages over open connections, yet they match on only two decisions:

| Decision | WhatsApp | Facebook Live comments | Same |
|---|---|---|---|
| Source of truth | per-conversation message log with delivery state per recipient | comment rows with no state per viewer | no |
| Partition key | conversation ID | video ID | yes |
| Write path | store, then route to each recipient's connection server | store, then publish to the video's channel | yes |
| Read path | push, then sync from the last sequence number after a reconnect | push only; a viewer who reconnects sees new comments | no |
| Hot spot | a large group: one message times many members | one video with millions of viewers | no |
| Correctness rule | no message is lost, and order holds per conversation | best effort; servers may drop comments under load | no |
| Core structure | sequence numbers and acknowledgements per recipient | map from video to the connection servers that hold its viewers | no |

For that reason chat (5.1) and live broadcast (5.2) are separate categories here, although the curriculum's B2 bucket covers both.

### Classifying a new prompt

1. Write the prompt's seven decisions, one line each.
2. Find the category whose problems match at least four of them.
3. If two categories each match on three or four, the prompt is a composite. Section 13 lists the common ones with the dominant category first.

## 2. Sources surveyed

| Source | Design problems | Link |
|---|---|---|
| Hello Interview problem breakdowns | 32 written breakdowns and 4 practice prompts | [hellointerview.com](https://www.hellointerview.com/learn/system-design/problem-breakdowns/overview) |
| *System Design Interview*, volumes 1 and 2 (Alex Xu, Sahn Lam), ByteByteGo | 25 design chapters | [bytebytego.com](https://bytebytego.com/courses/system-design-interview) |
| system-design-primer (Donne Martin) | 8 solved problems and 23 additional prompts | [github.com/donnemartin](https://github.com/donnemartin/system-design-primer) |
| Codemia problem catalog | 128 prompts from Easy to Advanced | [codemia.io](https://codemia.io/system-design) |
| Grokking Modern System Design (Educative) | about 16 case studies and 8 building blocks | [educative.io](https://www.educative.io/courses/grokking-modern-system-design-interview) |
| Grokking the System Design Interview, classic edition (Educative) | 15 case studies | [educative.io](https://www.educative.io/courses/grokking-the-system-design-interview) |

The six sources hold about 260 entries. URL shortener, chat, news feed, web crawler, YouTube, and rate limiter appear in nearly all of them. After merging duplicates and adding a few prompts that are often reported from interviews but missing from these lists (feature flags, A/B testing, Airbnb, Discord, Twitch), the 30 category lists below hold 269 entries, many of them variants of one another, and section 13 adds 33 composite prompts. Section 14 lists the few prompts that are not high-level design problems.

## 3. Category map

![Thirty categories of design problems in nine families, each with its differentiator, example prompts, and whether this repo has a note for it](assets/problem-patterns/01-category-map.svg)

The nine families group categories by what dominates their designs: read amplification, open connections, contended state, bytes, spatial or graph queries, event volume, deferred work, platform internals, and model inference. Green cards have a worked note in this repo, grey cards have a curriculum node with no note yet, and orange cards have no node. Section 15 gives the same mapping as a table.

## 4. Read-heavy views

Reads outnumber writes by 100 to 1 or more in these categories, so the design does work at write time to keep each read cheap.

### 4.1 Feeds and timelines

A post by one account must appear in the home view of every follower, and the view must load in about 200 ms. The baseline builds the view at read time by joining the follow table with the posts table and sorting, and that query grows with the number of accounts the reader follows. One group of designs builds all or part of each reader's view ahead of time. Another keeps recent post entries in memory, so merging them at read time costs less.

Problems: Twitter/X home timeline, Facebook News Feed, Facebook timeline (profile page), Instagram feed, LinkedIn feed, Reddit front page, Quora, Medium home page, Hacker News, Snapchat Stories, Pinterest home feed, nested comment threads.

The problems share a posts table partitioned by author and a follow graph in a separate store. The read path finds post IDs, checks whether the reader can see each post, and loads the post bodies from a cache. With fan-out on write, an account with millions of followers is the hot spot. With a full in-memory index, each post needs one entry per replica, but loading a popular post can still overload one cache key.

| Concept | How it works here |
|---|---|
| Fan-out on write (push) | On each post, a worker appends the post ID to every follower's timeline list in Redis. A read is one list fetch, and a write costs one insert per follower. |
| Fan-out on read (pull) | The read path fetches recent posts from each followed account and merges them. Writes are cheap, and a read costs one fetch per followed account. |
| Recent-post index | Each replica keeps several days of small post entries in memory, grouped by author. A pull becomes one call with a lookup per followed account inside one process. When the index no longer fits on one server, split it by author. |
| Hybrid by follower count | Push for ordinary accounts and pull for accounts above a follower threshold, merged at read time. One post from an account with 100 million followers no longer costs 100 million inserts. |
| ID-only timelines with hydration | Timeline lists hold post IDs only (Twitter kept about 800 per user in Redis), and a multi-get fetches the bodies, so editing a post changes one cache entry. |
| Time-sortable IDs | Snowflake-style IDs (4.2) sort by creation time, so merging lists from several sources needs no timestamp lookup. |
| Cursor pagination | For a newest-first feed, the cursor holds the last post ID the server examined, even if that post was hidden. A cursor on the last post shown can get stuck on a long run of hidden posts. Offset pagination can repeat posts as new ones arrive at the head of the list. |
| Visibility check on every read | Copies can be out of date, so check the reader's follows, blocks and mutes, and the state of each post and account, before returning a post. For a repost, check both the account that reposted it and the original author. |
| Skipping inactive users | Remove the stored timelines of users inactive for N days. When a user returns, mark the timeline as building so fan-out starts adding new posts, then copy older posts without replacing the list. Use pull until it's ready. |
| Candidate generation, then ranking | A ranked feed gathers hundreds or thousands of candidates from followed accounts and recommendations, then scores them with a model (12.1). Saving the ranked order keeps posts from moving between pages. Visibility is still checked on every page. |

| Problem | What changes |
|---|---|
| Twitter/X | Offers a reverse-chronological view; a repost fans out as a reference to the original post. |
| Facebook News Feed | Fully ranked; candidates come from friends, groups, and pages, so the ranking stage takes most of the design. |
| Instagram | Posts carry photos and videos; the feed stores media IDs and the bytes come from the CDN (7.3). |
| Reddit, Hacker News | Each community has its own feed and there is no follow graph; a score that decays with age orders posts, and it needs vote counts (9.1). |
| Nested comments | The view is a tree. Storing a materialized path or a closure table returns a subtree in display order with one query. |

Notes: [Read-Heavy Feeds HLD](../10-problems/02-read-heavy-feeds.md) (B1), drill D3.

### 4.2 Short links and unique IDs

The system must create unique short keys at a high rate, with no two servers ever issuing the same key, and resolve each key with low latency at a read-to-write ratio of 100 to 1 or more. An auto-increment column works on one database and becomes a bottleneck and a single point of failure once writes span many servers.

Problems: TinyURL / bit.ly, Pastebin, GitHub Gist, QR code service, unique ID generator (Twitter Snowflake), sequencer, key generation service, random ID generation.

The problems share small immutable records keyed by a generated key, a key scheme that needs no coordination per request, and a read path served almost entirely from cache.

| Concept | How it works here |
|---|---|
| Base62 encoding | Maps a number to the characters `0-9a-zA-Z`. Seven characters give 62^7, about 3.5 trillion keys. |
| Counter ranges | Each server leases a block of numbers (for example 1,000,000) from a coordinator such as ZooKeeper or a database row and issues them locally. A crash wastes the rest of the block, which costs only unused numbers. |
| Pre-generated key pool | A key generation service creates random keys offline and marks a batch as used when an application server takes it, which removes collision checks from the request path. |
| Hash, then check | Hash the long URL, take the first 7 Base62 characters, and insert with a uniqueness constraint. On a collision, append a salt and retry. The same URL always gets the same key. |
| Snowflake layout | 41 bits of milliseconds since a custom epoch, 10 bits of machine ID, and 12 bits of sequence: 4,096 IDs per millisecond per machine, sorted by time to the millisecond. |
| Clock rollback handling | A Snowflake worker whose clock moves backwards must not issue earlier timestamps, because they could repeat IDs. It either waits until the clock passes the last timestamp it issued or keeps issuing in that last millisecond until the clock catches up. |
| 301 versus 302 | A 301 lets browsers cache the redirect, which cuts load. A 302 sends every click to the service, which click analytics needs. |
| Cache for skewed reads | A small share of links receives most clicks, so an LRU cache in front of the store serves nearly all redirects. |

| Problem | What changes |
|---|---|
| TinyURL / bit.ly | Custom aliases need a conditional insert; click analytics adds an event stream (9.1). |
| Pastebin / Gist | Content up to megabytes goes to a blob store (7.1) with the key in metadata; expiry needs TTL deletion. |
| Snowflake / sequencer | There is no lookup path. The design is the ID layout, worker-ID assignment, and clock handling. |
| QR code service | The key is encoded as an image; generation is CPU work cached by key. |

Notes: drill D1 (URL shortener), [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md) (F18).

### 4.3 Search and typeahead

A query must find matching documents among billions by their content and return the best ones within about 200 ms. B-tree indexes answer lookups by key or by a prefix of a column, and `LIKE '%term%'` scans every row. Search inverts the data: an index from each term to the documents that contain it.

Problems: Google Search, Twitter search, Facebook post search, search autocomplete / typeahead, distributed search, e-commerce product search, tagging service, log search, code search, key-value store for a search engine (a query result cache).

The problems share an ingest pipeline that tokenizes documents into an inverted index, an index sharded across nodes, a query path that fans out to shards and merges their top results, and a cache of popular queries.

| Concept | How it works here |
|---|---|
| Inverted index | Maps each term to a posting list of sorted document IDs, stored as compressed gaps (varint, PForDelta). Intersecting two terms is a merge of two sorted lists. |
| Document versus term partitioning | A document-partitioned shard holds a full index of a subset of documents: every query visits every shard, and a write touches one. A term-partitioned shard holds whole posting lists: a query visits few shards, and a write touches many. Most systems partition by document. |
| Scatter-gather with top-K merge | A broker sends the query to every shard, each returns its local top K, and the broker merges them with a heap. The slowest shard sets the response time, so replicas and hedged requests matter. |
| BM25, then rerank | A cheap lexical score selects a few hundred candidates, and a more expensive model reorders them. |
| Near-real-time segments | New documents go into a small in-memory segment that becomes searchable at the next refresh (Elasticsearch refreshes every second by default). Background merges combine segments, as LSM compaction does. |
| Trie with cached top K | For typeahead, each trie node stores the top K completions for its prefix, so a lookup walks the prefix and searches no subtree. |
| Offline aggregation of query logs | A batch or stream job rebuilds suggestions from query counts and swaps them in; the request path only reads. |
| Prefix sharding and client debounce | The trie is sharded by prefix range, and the client waits about 100 to 200 ms after a keystroke before sending, which cuts requests per typed query. |

| Problem | What changes |
|---|---|
| Google Search | A crawler (9.3) builds the index; ranking uses link analysis and learned models; the index is tiered, with frequent terms in memory. |
| Twitter / Facebook post search | Results are ranked mostly by recency, so the index is partitioned by time and the newest segment is searched first. A post must be searchable within seconds. |
| Typeahead | There are no documents. The data is a counted set of past queries, small enough to hold in memory per shard. |
| Product search | Structured filters (price, brand) combine with text, and facet counts per filter value come from the same index. |
| Tagging service | A small inverted index from tag to item IDs plus a forward index from item to tags. |

Notes: [Search Autocomplete HLD](../10-problems/06-search-autocomplete.md) (B5), [Inverted Index](../09-specialized-structures/03-inverted-index.md), drill D7.

## 5. Live connections

These categories keep a connection open to each client and push data over it, so the design tracks which server holds which connection and what happens when a connection drops.

### 5.1 Chat and messaging

Every message must reach every recipient once, in order within its conversation, including recipients who are offline or switch devices. Request and response cannot push to a client, and millions of clients polling cost more than the messages.

Problems: WhatsApp, Facebook Messenger, Facebook chat, Slack, Discord text channels, Telegram, WeChat, Microsoft Teams chat, team communication tool, customer support chat.

The problems share connection servers that hold WebSockets, a registry from user to connection server, a message store partitioned by conversation ID, sequence numbers per conversation, and push notifications for offline users.

| Concept | How it works here |
|---|---|
| Connection gateway and session registry | Stateful servers hold the sockets. A registry in Redis maps user ID to gateway with a TTL that heartbeats refresh, so the chat service can route a message to the right gateway. |
| Sequence number per conversation | The server gives each message the next number in its conversation. Clients order messages and detect gaps by this number, because device clocks disagree. |
| Sync by cursor | On reconnect, the client sends the last sequence number it holds per conversation, and the server returns everything after it. Missed pushes come back from storage. |
| Client message ID | The client attaches a UUID to each message. A retry after a timeout carries the same ID, and the server stores the message once. |
| Delivery states | Sent (the server stored it), delivered (a device acknowledged it), and read (the user opened it). Each acknowledgement travels back to the sender. |
| Wide-row message store | Cassandra or HBase rows keyed by conversation ID and time bucket, clustered by sequence number, so "the last 50 messages" is one partition read. |
| Group fan-out by size | A message to a small group is written to each member's inbox. A large channel stores it once and members read from the channel, the same push and pull split as in 4.1. |
| Offline push | A message for an offline user triggers an APNs or FCM notification, and the app fetches the content when it opens. |
| End-to-end encryption | The Signal protocol gives each device a key pair, agrees keys with X3DH, and advances them with the double ratchet; groups use sender keys. The server routes ciphertext and cannot search it. |

| Problem | What changes |
|---|---|
| WhatsApp / Signal | End-to-end encryption, phone-number identity, and fan-out to each of a user's devices; the server keeps a message only until it is delivered. |
| Slack / Teams | The server keeps full history and search (4.3); channels have thousands of members, so they use the read-from-channel model. |
| Discord | Very large servers with many channels; member presence (5.2) is a large share of the cost. |
| Support chat | Assigning each conversation to an available agent is a queue problem. |

Notes: [Realtime Messaging HLD](../10-problems/03-realtime-messaging.md) (B2), [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md), drill D4.

### 5.2 Live broadcast and presence

One event must reach a very large set of connected viewers within a second or two, with no delivery state per viewer. A viewer may miss an event, and the system may drop events under load. The cost is the fan-out from one publisher to millions of sockets.

Problems: Facebook Live comments, live comment system, Twitch chat, real-time sports scores, live reactions, online presence indicator, live stock prices in a trading app, live auction price updates, viewers of a shared document, live vote totals.

The problems share topics (a video ID, a match ID, a stock symbol) that viewers subscribe to, gateways that subscribe to the topics their viewers need, and a publish path that sends each event once to each interested gateway, which writes it to its local sockets.

| Concept | How it works here |
|---|---|
| Topic-to-gateway subscription map | A gateway subscribes to a topic only while it holds at least one viewer of that topic, so a publish costs one message per interested gateway instead of one per viewer. |
| Pub/sub tier | Redis pub/sub, NATS, or a partitioned Kafka topic carries events from writers to gateways. |
| Server-sent events | Viewers only receive, so SSE over HTTP is enough, and it passes through proxies more easily than WebSockets. |
| Sampling and rate caps | A stream with 50,000 comments a minute sends each viewer a sample, since no viewer can read the full rate. |
| Coalescing | Viewer and like counts go out as one snapshot per second, however many changes happened in that second. |
| Heartbeat presence with TTL | A client heartbeats every few seconds, and a key with a TTL of a few heartbeats marks it online. The key's expiry marks it offline with no disconnect event needed. |
| Presence fan-out limits | Status changes go only to users who can see them (an open conversation, a visible contact list), because pushing every change to every friend costs one message per friend per change. |
| Reconnect jitter | When a gateway restarts, its clients wait a random delay before reconnecting, so 100,000 clients do not arrive at the other gateways in the same second. |

| Problem | What changes |
|---|---|
| Facebook Live comments | Comments are also stored for replay, and the most recent load when a viewer joins. |
| Twitch chat | Anyone can write at broadcast scale; rate limits per user keep the stream readable. |
| Sports scores / stock prices | One trusted publisher, and each value replaces the previous one, so a slow client receives only the newest snapshot. |
| Presence indicator | No content: the state is one bit per user plus a last-seen time, and the cost is heartbeats. |

Notes: part of the B2 bucket; [Realtime Messaging HLD](../10-problems/03-realtime-messaging.md) covers presence, and [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) covers the transports.

### 5.3 Calls and real-time games

Participants share one session whose state must reach every participant within about 150 ms one way, so the hot path cannot buffer, retry, or write to storage. The session lives in memory on one server near its participants, and media or game state moves over UDP.

Problems: Zoom / Google Meet, video conferencing system, Discord voice, Clubhouse audio rooms, online chess (Lichess), online multiplayer card game, multiplayer action game backend, matchmaking service, live quiz (Kahoot).

The problems share session placement on a regional server, a signaling or control channel separate from the media or state channel, session state held in memory, and a lobby or matchmaking step that forms each session.

| Concept | How it works here |
|---|---|
| Mesh, SFU, MCU | In a mesh, each participant sends to every other, which works up to about four people. A selective forwarding unit (SFU) receives each stream once and forwards it without decoding. A multipoint control unit (MCU) decodes and mixes the streams into one, at a high CPU cost. Large meeting services use SFUs. |
| Simulcast | Each sender uploads its video at three resolutions, and the SFU forwards to each receiver the one its bandwidth and layout can use. |
| ICE with STUN and TURN | STUN tells a client its public address so peers can try a direct path. When a NAT blocks that path, TURN relays the media, so TURN bandwidth is part of the cost model. |
| Jitter buffer and FEC | The receiver delays playback by tens of milliseconds to reorder packets, and forward error correction (in-band FEC in Opus) repairs small losses without retransmission. |
| Authoritative tick loop | A game server advances the world at a fixed rate of 20 to 128 ticks per second, applies player inputs, and sends state snapshots or deltas. |
| Client prediction and reconciliation | The client applies its own input at once and corrects itself when the server's snapshot disagrees. Lag compensation rewinds positions to judge a hit at the time the shooter saw it. |
| Interest management | The server sends each player only the entities near them, so a player's bandwidth depends on how many entities are near them. |
| Matchmaking with widening windows | A queue groups players by rating (Elo, Glicko, TrueSkill) and region, and widens the accepted rating range as a player's wait grows. |
| Session placement and sticky routing | The session goes on one server in the region with the lowest latency for its participants, and every participant connects to that server for the session's life. |

| Problem | What changes |
|---|---|
| Zoom / Meet | Media bandwidth is the main cost; large meetings cascade SFUs across regions; recording is a side stream to object storage. |
| Clubhouse | Few speakers and many listeners: speakers use the SFU, and listeners can receive a broadcast stream (7.3) with more delay. |
| Online chess | Turn based, so a WebSocket over TCP is fast enough; the server keeps the clocks and validates moves, and finished games and ratings go to a database. |
| Action game | Most of the design is the tick loop and client prediction; anti-cheat requires the server to own all state. |
| Matchmaking | No media: a queue and a rating service whose output is a session and a server address. |

Notes: no curriculum bucket yet.

### 5.4 Collaborative editing

Several users edit one document at the same time, each sees their own edits at once, and every copy must converge to the same content. Locking the document makes users take turns, and last-writer-wins on the whole document loses edits.

Problems: Google Docs, collaborative online spreadsheet, Figma, Miro / collaborative whiteboard, Notion, Overleaf, CoderPad, Excalidraw.

The problems share one in-memory session (a room) per document, routed by document ID, an operation log with periodic snapshots, a lossy channel for cursors and presence, and unsaved client edits that are sent again after a reconnect. With a server-ordered log, each edit is committed before it's acknowledged or shown to other people.

| Concept | How it works here |
|---|---|
| Operational transformation (OT) | The server orders operations. When an operation was made against an older version, a transform function adjusts its position for the concurrent operations it missed. Google Docs uses OT with a central server. |
| Sequence CRDTs | Each character gets a unique ID and a position relative to its neighbours (RGA, YATA in Yjs, Fugue), so replicas can apply operations in any order and converge without a central server. Deleted characters stay as tombstones. |
| One owner per document | Documents map to slots, and a placement service assigns each slot to a server with a higher epoch each time it moves. Every append checks that epoch and the last revision number, so a paused old server can't save. A new owner records its epoch before it reads the log. |
| Operation log and snapshots | Edits append to a log with stable edit IDs, so a retry isn't stored twice. A snapshot every N operations bounds load time to the snapshot plus the log tail. History reads a snapshot and the operations after it. Restoring an old version appends a new operation. |
| Last writer wins per property | Figma treats each property of each object as a register ordered by the server. Design objects are not character sequences, so this is simpler than a text CRDT. |
| Lossy presence channel | Cursors and selections go through a separate channel (5.2) and are never stored. Each cursor carries its revision, so clients can move it past later edits. |
| Fanout in a busy document | Sending updates to every client becomes the bottleneck long before ordering does. Editors get every operation in frames. Viewers have no unsaved edits, so they can get combined updates. |

| Problem | What changes |
|---|---|
| Google Docs | Text sequences with OT and rich-text formatting ranges. |
| Spreadsheets | Cells are independent registers; recalculating formulas along the dependency graph is the hard part. |
| Figma / Miro | Object trees with properties and last-writer-wins per property; cursor traffic is a large share of the load. |
| Notion | A tree of blocks; offline edits merge as block-level operations. |

Notes: [Collaborative Editing HLD](../10-problems/09-collaborative-editing.md) (B10), [CRDTs and OT](../09-specialized-structures/04-crdts-and-operational-transformation.md), drill D12.

## 6. Contended state and money

These categories protect a value that many requests change at once: a seat, a balance, an order book. A stale read sells the wrong seat or moves the wrong amount, so the write path decides the design.

### 6.1 Reservations and inventory

A finite unit (a seat, a room-night, a time slot, an item) has many concurrent claimants. The system must never sell it twice and must let a buyer hold it during checkout. Load spikes come from on-sale moments when demand far exceeds supply.

Problems: Ticketmaster, BookMyShow / movie tickets, hotel reservation, Airbnb booking, airline seat booking, OpenTable, conference room booking, doctor appointments, flash sale (Nike), online coupon service, inventory management, parking or EV-charger reservation, employee shift swap, GPU quota reservation.

The problems share a row or count for each kind of unit, a hold with a deadline, and a separate state during payment. Their availability views can be out of date, because every claim checks the database.

| Concept | How it works here |
|---|---|
| Conditional update | `UPDATE seats SET state = 'held', hold_id = 'h7', hold_expires_at = ... WHERE seat_id = '14C' AND state = 'available'` changes one row for the first request. The second request changes zero rows and fails. |
| Claiming several units | Lock the buyer's row, then the seats in ID order. Read the database's time once, after the locks. Check every seat, then change all of them or none. Save the result under the client's key, even if the claim fails. |
| Hold ID and deadline | Every later step must match the hold ID on the seat. A new claim can take over an expired seat, and a worker releases the rest. The clock decides when a hold ends. The row lock and hold ID stop a double sale. |
| `confirming` before payment | One transaction moves the seats to `confirming` and saves the booking and payment request. Only then call the payment service. Mark the seats as sold before collecting the money. When cancelling, release the seats and cancel the booking in the same transaction, so a late payment can only be cancelled or refunded. |
| Optimistic concurrency | A version column in the `WHERE` clause. It suits low contention, such as one hotel room. |
| Pools of identical units | A claim adds to `taken` only if the total stays within the limit. To release a hold, change its state first. Lower `taken` in the same transaction only if that changed one row. If a pool looks full, release its expired holds before saying that none are left. |
| Busy pools | Update the pool last. Then try buckets, a row for each unit with `SKIP LOCKED`, or groups of claims. With buckets, try the others and combine them before saying that none are left. If `SKIP LOCKED` returns no rows, the free ones may just be locked. |
| Virtual waiting room | Shuffle everyone who joins before the sale starts. Call positions at a rate the system can handle, and let people in with a signed pass. If the queue fails, don't let anyone new in. |
| Room nights | Claim every night in one transaction. If the rooms are identical and chosen at check-in, nightly counts are enough for each guest to stay in one room. Specific rooms need their own pool, or a check that every stay still has a room. |
| Exact times | An exclusion constraint stops overlaps between half-open ranges for the same room. End expired holds first, because the constraint can't check the current time. |
| Units on different shards | Move every unit to `confirming`, then save one decision. Only that decision can release or sell them. If a release arrives early, it must end the hold, so a late request to confirm it fails. |
| Commits that wait for another region | Wait before asking for a payment, sending a ticket or emailing an offer. A buyer's own hold can skip the wait if changes are copied in order. |
| Overbooking and outside sales | Data about guests who don't arrive can set a limit above capacity. Don't do this for safety limits or specific seats. If a partner has already sold a unit, record the sale even if it's above the limit, and open a case. |

| Problem | What changes |
|---|---|
| Ticketmaster | Assigned seats, a seat-map view, and a spike far larger than the inventory; the waiting room is central. |
| Hotel / Airbnb | Date ranges, low contention per listing, and most reads go to search and availability calendars. Partner sites can make sales before your system hears about them. |
| Flash sale / coupons | Identical units share a count, or have a limited set of unit rows; handling the spike is most of the design. |
| Appointments / rooms | Fixed slots can have rows. Exact times need a rule against overlaps. |
| Train tickets | Each seat has a bit for each part of the route, so it can be sold again after someone gets off. |
| Inventory management | Stock across warehouses, reserved at order time, and reconciled with physical counts. |

Notes: [Scarce-Resource Reservation HLD](../10-problems/07-scarce-resource-reservation.md) (B6), [Concurrency Control](../06-consistency/02-concurrency-control.md), drill D8.

### 6.2 Payments, wallets, and ledgers

Money must never be created, lost, or moved twice, including across calls to external payment providers that can time out with an unknown result. A balance column that is updated in place loses the history and cannot be reconciled, and a retry after a timeout can charge twice.

Problems: payment system (Stripe), online payment service, digital wallet (PayPal, Venmo), transfers between users, subscription billing, refunds and payouts, scheduled digital transactions, donations platform (GoFundMe).

The problems share a double-entry ledger, a saved operation and a stable key for each outside call, in-transit accounts, and an outbox. They also compare the ledger with provider reports and bank statements.

| Concept | How it works here |
|---|---|
| Double-entry ledger | Each movement is a posting whose debits and credits match in each currency. Entries never change, and corrections are new postings. A posting can balance and still be wrong, so also check in-transit accounts and compare the ledger with outside records. |
| Integer minor units | Store amounts as integers in the currency's smallest unit, such as 1050 cents with a currency code, so sums never pick up floating-point rounding errors. |
| Payment, attempts and operations | One payment can have several attempts, but only one can be captured. It stores how much was captured, refunded and disputed, because one status can't show all three. Reserving a refund's amount under the payment's row lock stops two refunds from paying back too much. |
| Funds check and holds | Lock the balance row, then check `posted − held − floor` in the posting's transaction. A hold reserves money for a purchase that may happen later. Requests are checked, but facts such as disputes are always recorded, even if the balance goes below its floor. |
| Idempotency key | The client sends the same key on every retry. If the first request has finished, the server returns its saved result. Two keys can still be for the same order, so a unique order reference may also be needed. |
| Unknown outcomes | Save the operation before the call. After a timeout, keep it pending until a reply, lookup, webhook or settlement report shows the result. Send the same key to the same endpoint, and stop before the provider may have forgotten it. Only switch providers if it was an authorization that can't also capture the money. |
| Transactional outbox | The ledger write and the "payment captured" event go into one database transaction, and a relay publishes the event afterwards. Consumers deduplicate by event ID and can lag the ledger. |
| In-transit accounts | Move money out of the customer's balance before sending a payout or refund. Once the result is known, make one closing posting, either done or undo. A timeout isn't a result. |
| Transfers between shards | The payer's shard debits the payer and credits an in-transit account. The payee's shard saves either the credit or a rejection. Only a saved rejection can undo the debit. |
| Reconciliation | Compare the ledger with operations, operations with provider reports, and reports with bank deposits. Put money without an explanation in its own account, and give each difference to someone as a case. |
| Daily close | Postings share a lock on the open day. The close takes it exclusively, so no late posting can change the totals. |
| Hot accounts | The company's own accounts, such as the money a provider owes it, are used by every card payment. If no request checks an account's balance, only add entries to it. If requests do check it, save groups of postings together, then split the balance if needed. Mark pending rows as they're released, because reading past the last id can miss rows that commit late. |
| Tokenization vault | Card numbers live in a small isolated service that returns tokens, which keeps the rest of the system out of PCI DSS scope. |

| Problem | What changes |
|---|---|
| Payment gateway (Stripe) | A merchant API, routing across card networks and providers, webhooks to merchants, and inline risk checks (12.1). |
| Digital wallet | Transfers are postings, often between two shards. For 1 million a second, Xu's design rebuilds balances by event sourcing. The B7 note uses a replicated log and one thread per partition. Adding or withdrawing money still needs outside calls. |
| Subscription billing | A scheduler (10.1) creates invoices; proration and retries of failed cards (dunning). |
| Payouts | Money stays in transit until the bank confirms the payout. Bank files keep the same ids when they're sent again. A returned payout needs a new posting. |
| Donations (GoFundMe) | Totals for a popular campaign are a hot counter (9.1); the payment path is standard. |

Notes: [Payments and Ledgers](../10-problems/14-payments-and-ledgers.md) (B7), [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md), [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md), [Distributed Transactions](../06-consistency/03-distributed-transactions.md), drill D9.

### 6.3 Exchanges and auctions

Competing bids for one instrument or item must be processed in one strict order, because the result (which trade happens, who wins) depends on that order. A reservation asks whether a unit is free; here every new order is compared with the best opposing price, so all orders for one symbol pass through a single sequenced process.

Problems: stock exchange (NASDAQ, Binance), automated trading platform, real-time stock trading platform, crypto exchange, online auction (eBay), auction system, sports betting exchange, ad exchange with real-time bidding.

The problems share a sequencer that orders all inputs for an instrument or item, one engine thread per instrument that holds its state in memory, an input log for recovery, and a broadcast of price updates.

| Concept | How it works here |
|---|---|
| Sequencer | Stamps each incoming order with a sequence number and writes it to a log before matching, so the order of events is decided once. |
| Order book | Per symbol, bids and asks grouped by price level, each level a FIFO queue. An array indexed by price tick, with pointers to the best bid and ask, makes matching at the top of the book O(1). |
| Price-time priority | The best price trades first, and at equal prices the earliest order trades first. |
| Single-threaded matching | One thread per symbol, or per group of symbols, matches without locks. LMAX Disruptor ring buffers pass events between pipeline stages. |
| Deterministic replay | Matching depends only on the sequenced input, so a hot standby that replays the same log reaches the same state and can take over. |
| Market data multicast | Trades and book changes go out over UDP multicast to many subscribers at once. |
| Pre-trade risk check | Before an order enters the book, a check confirms the account holds the funds or the position (6.2). |
| Serializing bids per item | For one auction item, a conditional write accepts a bid only if it beats the current high bid by the minimum increment. |
| Proxy bidding and soft close | eBay bids for each bidder automatically up to their stated maximum. Some auction sites extend the end time when a bid arrives in the last minutes, which removes the advantage of a last-second bid. |

| Problem | What changes |
|---|---|
| Stock exchange | Microsecond latency, clients colocated with the exchange, and an audit trail of every message required by regulation. |
| Brokerage app (Robinhood) | Does not match orders: it routes them to exchanges and tracks their state (6.2), and it streams prices to millions of users (5.2). |
| Online auction | Auctions last minutes to days, contention per item is low, and bids trigger notifications (10.2) and end-time jobs (10.1). |
| Ad exchange | Sealed bids collected within about 100 ms per ad impression, with the highest bid winning and no order book. |

Notes: no curriculum bucket yet; the [Prompt Index](03-prompt-index.md) lists the stock exchange as a coverage gap.

## 7. Bytes and media

The payload in these categories is files and streams measured in megabytes to gigabytes, so storage cost, bandwidth, and the durability of bytes dominate, and metadata is stored apart from the bytes.

### 7.1 Object and file storage

The system stores exabytes of immutable or append-only bytes with eleven nines of durability and a low cost per GB, behind a flat key or path namespace. A database cannot hold the bytes, and a single file server does not survive disk and rack failures.

Problems: S3-like object storage, blob store, distributed file system (GFS, HDFS), cloud storage gateway, image hosting (Imgur, Flickr), photo storage at Facebook scale (Haystack), content storage behind Pastebin.

The problems share a metadata service (bucket, key, version, chunk locations) separate from the data nodes that store chunks, replication or erasure coding across failure domains, and background repair.

| Concept | How it works here |
|---|---|
| Metadata and data split | The metadata service maps a key to chunk IDs, and a chunk map lists the nodes that hold each chunk, so repair doesn't rewrite object rows. Payload bytes skip the metadata servers. In S3, clients send them to front ends that stream to storage nodes; in GFS, clients send them directly to chunkservers. |
| Chunking | A large object is split into chunks (GFS used 64 MB) placed on different nodes, so one object's reads spread over many disks. |
| Replication versus erasure coding | Three replicas cost 3x the storage. Reed-Solomon (10, 4) stores 10 data and 4 parity fragments at 1.4x and survives the loss of any 4, at the cost of extra reads to reconstruct. Spread over three zones, one zone holds 5 of the 14, so (10, 4) can't survive losing it. (5, 4) can survive losing a zone and one more fragment, at 1.8x. |
| Placement across failure domains | Replicas or fragments go to different racks and availability zones, so a rack losing power leaves enough copies. |
| Multipart upload | The client uploads parts in parallel and retries only the parts that failed, and a final commit joins the part IDs into one object. |
| Presigned URLs | The API signs a time-limited URL, and the client uploads or downloads directly from storage without passing bytes through application servers. |
| Checksums and scrubbing | Each chunk carries a checksum, and background scrubbers reread data to find silent corruption and trigger re-replication. |
| Small-file packing | Facebook's Haystack appends many small photos into large volume files and keeps an in-memory index from photo ID to volume, offset, and size, so a read is one disk seek with no file-system metadata lookup. |
| Garbage collection | Deletes and abandoned uploads leave unreferenced chunks. A background job compares chunk inventories with metadata and deletes orphans after a grace period. |

| Problem | What changes |
|---|---|
| S3 | Flat namespace, versioning, lifecycle tiers, and strong read-after-write consistency (since December 2020). |
| GFS / HDFS | A hierarchical namespace, append-heavy batch workloads, and one replicated master that holds all metadata in memory. |
| Image hosting | Most objects are small; resized variants are created on upload and delivered by CDN (11.4). |
| Storage gateway | An on-premises cache that speaks NFS or SMB and writes through to object storage. |

Notes: [Object Storage HLD](../10-problems/08-object-storage.md), [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md).

### 7.2 File sync and backup

Many devices hold copies of the same folders, edit them offline, and must converge, while uploading only the bytes that changed. The design prevents two failures: re-uploading a 2 GB file after a one-byte edit, and silently overwriting a concurrent edit.

Problems: Dropbox, Google Drive, OneDrive, iCloud Drive, Box, cloud data backup, multi-device screenshot capture and sync.

The problems share files split into blocks named by their hash, a metadata service with a change journal per user, block storage in an object store (7.1), and clients that sync by cursor.

| Concept | How it works here |
|---|---|
| Block hashing | Files are split into blocks (Dropbox used 4 MB) named by their SHA-256. The client asks which hashes the server lacks and uploads only those blocks. |
| Content-defined chunking | Rabin fingerprints set block boundaries from the content, so inserting bytes near the start of a file changes only the nearby block. With fixed-size blocks, every block after the insert would change. |
| Deduplication | Identical blocks across files and users are stored once, and reference counts or a mark-and-sweep pass decide when a block can be deleted. |
| Change journal with cursor | Each namespace has an append-only journal of file changes. A client stores its last journal position and asks for everything after it. |
| Long-poll notification | Each client holds a long poll that returns when its namespace changes, and then reads the journal. |
| Conflict copies | When two devices edit the same file version offline, the server keeps one edit and saves the other as a separate "conflicted copy" file. |
| Hash-tree diff | Comparing a tree of directory hashes finds the changed subtrees without listing every file. |
| Delta encoding | rsync-style rolling checksums send only the changed byte ranges inside a block. |

| Problem | What changes |
|---|---|
| Dropbox | Desktop sync of large folders, including sync between devices on the same LAN. |
| Google Drive | Documents are edited in the browser (5.4), and sharing permissions are fine grained (11.6). |
| Backup | One-way and versioned, with retention policies; restore speed and dedup ratio matter most. |
| Screenshot sync | Small files uploaded once and pushed to the user's other devices. |

Notes: B9 bucket (not written), [Object Storage HLD](../10-problems/08-object-storage.md), drill D11. Merkle trees (F15) are not written yet.

### 7.3 Video and audio streaming

A file uploaded once is played millions of times on devices with different screens and network speeds. The design spends compute once to transcode and spends CDN bandwidth on every view, and bandwidth is the largest cost.

Problems: YouTube, Netflix, TikTok playback, Instagram Reels, Vimeo, Spotify, podcast hosting platform, live video streaming (Twitch), VR streaming.

The problems share resumable uploads to object storage, a transcode pipeline that produces a ladder of renditions, segment files listed in a manifest, CDN delivery, and metadata and view counts in separate stores.

| Concept | How it works here |
|---|---|
| Resumable chunked upload | A large upload goes in chunks under an upload session ID, so a dropped connection resumes from the last chunk. |
| Transcode DAG | The source is split by time into chunks, which are encoded in parallel and joined into one file per rendition. Each playback segment in that file starts with a keyframe, at the same times in every rendition. A workflow engine (10.1) tracks the steps. |
| Packages and access | A package is an unchanging set of playlists. Publishing changes the current package, while takedowns change a separate policy, so a late encoding job can't make a blocked video available again. Edges check each viewer's token and leave it out of the cache key. |
| Bitrate ladder | Each video is encoded at several resolution and bitrate pairs, from 240p to 4K. Netflix tunes the ladder per title from the content's complexity. |
| HLS and DASH segments | Each rendition is cut into segments of a few seconds listed in a manifest. Players fetch segments over plain HTTP, so any CDN can cache them. |
| Adaptive bitrate | The player chooses the next segment's rendition from measured throughput and buffer level and steps down before the buffer empties. |
| CDN tiers and pre-positioning | Popular titles sit on edge caches. Netflix's Open Connect appliances inside ISPs are filled during off-peak hours with what users are expected to watch. |
| Long-tail origin | Rarely watched videos do not justify edge cache space and are served from regional caches or the origin. Their originals can be archived and HD removed, but a lower-quality version stays ready to play. |
| Live ingest | The broadcaster sends RTMP or SRT to an ingest server, which transcodes in real time into segments of 1 to 2 seconds; low-latency HLS partial segments bring the delay to a few seconds. |
| DRM | Segments are encrypted, and a license server gives keys only to authorized players (Widevine, FairPlay). |

| Problem | What changes |
|---|---|
| YouTube | Very high upload volume and a long tail of rarely watched videos; recommendations (12.1) drive views. |
| Netflix | A small licensed catalog, ladders tuned per title, and appliances inside ISPs. |
| TikTok / Reels | Short clips, so startup time matters most; the next clips are prefetched while one plays. |
| Spotify / podcasts | Audio files are small, so on-device caching and offline downloads matter more than the bitrate ladder. |
| Twitch / live | No complete file to transcode; delay from camera to viewer is the main metric, and chat is a 5.2 problem. |

Notes: [Video Streaming HLD](../10-problems/05-video-streaming.md) (B4), drill D6.

## 8. Space and graphs

These categories query by relationship: distance between points, paths through a road network, or hops through a social graph. A key-value index cannot answer those queries, so each category adds a structure for its relationship.

### 8.1 Proximity and dispatch

The system finds the entities near a point, often while those entities move and report positions every few seconds. B-tree indexes on latitude and longitude answer one range per column and must intersect two large result sets, and moving points keep rewriting the index.

Problems: Yelp / proximity service, nearby friends, Uber / Lyft, food delivery (DoorDash, Uber Eats), local delivery (Gopuff), fresh grocery delivery, Find My device, fleet and vehicle tracking, live positions of public transport, air traffic tracking, Pokémon Go, bike and scooter sharing.

The problems share a spatial index keyed by cell, a search that reads a cell and its neighbours and then filters by exact distance, and, for moving entities, an in-memory index updated by frequent location pings.

| Concept | How it works here |
|---|---|
| Geohash | Interleaves latitude and longitude bits into a base32 string; a shared prefix means a shared cell, and 6 characters give cells of about 1.2 km by 0.6 km. Adjacent cells can have different prefixes, so a search also reads the 8 neighbours. |
| Quadtree | Splits a cell into four when it holds more than N points, so dense city centres get small cells and empty areas stay large. It suits static points held in memory. |
| S2 and H3 | Hierarchical cell systems. S2 projects the sphere onto cube faces and orders cells along a Hilbert curve. H3 uses hexagons at 16 resolutions, and every neighbour of a hexagon is the same distance away, which suits supply counts and surge pricing. |
| k-ring search | Read the cell that contains the point and then rings of cells around it until enough candidates are found, and sort them by exact distance. |
| In-memory location index | Drivers ping about every 4 seconds. The latest position goes to an in-memory index (Redis GEO, or a service sharded by cell) and the history goes to a log, so SQL rows are not updated on every ping. |
| Batched matching | Dispatch collects requests and nearby drivers over a short window and solves an assignment that minimizes total pickup time, instead of giving each request its nearest driver in turn. |
| ETA from a road graph | Straight-line distance misranks drivers across rivers and highways, so dispatch asks the routing service (8.2) for ETAs. |
| Supply and demand per cell | Counts of open requests and free drivers per H3 cell set surge pricing. |
| Geofencing | Point-in-polygon tests for airports, delivery zones, and city limits, using a cell covering of each polygon so most polygons are never tested. |

| Problem | What changes |
|---|---|
| Yelp | Static points and heavy reads; most of the design is reviews and search (4.3), and a database spatial index (PostGIS, an R-tree) is enough. |
| Nearby friends | Moving points and a small friend set: compute the distance to each of the user's friends, which needs no global spatial index, and push friends' updates over pub/sub (5.2). |
| Uber / Lyft | Moving drivers; each match is exclusive, one driver per trip, held as in 6.1; the trip is a state machine. |
| Food delivery | Three parties (restaurant, courier, customer); preparation time enters dispatch, and couriers carry batched orders. |
| Gopuff / grocery | Availability is inventory (6.1) in the nearby warehouses that can deliver within the promised time. |

Notes: [Ride Matching HLD](../10-problems/04-ride-matching.md) (B3), [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md), drill D5.

### 8.2 Maps and routing

The system finds a shortest or fastest path through a continental road graph with hundreds of millions of edges in milliseconds, with edge weights that change with live traffic. Dijkstra's algorithm on the raw graph settles millions of nodes per query.

Problems: Google Maps, ETA service, turn-by-turn navigation, public transport journey planner, map tile server for geospatial images, network connection path analyzer.

The problems share a preprocessed graph partitioned into regions, a query engine that runs on the preprocessed graph, traffic data from GPS probes that updates edge weights, and map tiles served from a CDN.

| Concept | How it works here |
|---|---|
| Dijkstra and A* | Dijkstra settles nodes in order of distance from the source. A* adds a lower bound on the remaining distance, such as straight-line distance at maximum speed, and settles fewer nodes. |
| Contraction hierarchies | Preprocessing removes nodes in order of importance and adds shortcut edges that keep shortest paths intact. A query runs a bidirectional search that only moves to more important nodes, settling hundreds of nodes instead of millions. |
| Graph partitioning | The graph is split into regions with precomputed paths between boundary nodes, so a long query runs on the overlay graph plus the local graphs at each end. |
| Map matching | A hidden Markov model snaps noisy GPS points to the most likely road segments, which turns probe traces into a speed per segment. |
| Live traffic weights | Speeds from probes update segment weights every few minutes. Customizable route planning (CRP) separates the graph structure from the weights, so new weights do not require a full rerun of preprocessing. |
| Map tiles | The map is cut into tiles by zoom level and x, y position (Web Mercator). Vector tiles hold geometry that the client styles, and tiles are immutable within a map version, so CDNs cache them. |
| ETA correction | A model adjusts the graph's travel time with historical patterns for the time of day. |

| Problem | What changes |
|---|---|
| Google Maps | Everything above, plus place search (4.3) and offline map downloads. |
| ETA service | Called by dispatch (8.1) at high QPS, often as a matrix of many origins to many destinations. |
| Transit planner | RAPTOR searches a timetable graph; transfers and departure times replace road speeds. |
| Map tile server | Read-only and fixed per map version; the work is generating the tile pyramid and caching it on CDNs. |
| Network path analyzer | The graph is a computer network, paths are measured in hops or latency, and topology changes arrive as events. |

Notes: no curriculum bucket yet.

### 8.3 Social graphs

Queries walk edges two or three hops from a user (friends of friends, degrees of connection, mutual friends), and some users have millions of edges. With the graph sharded by user ID, each hop lands on different shards, and a two-hop query becomes thousands of cross-shard reads.

Problems: Facebook People You May Know, LinkedIn degrees of connection, mutual friends, data structures for a social network, graph search for a social network, Twitter who-to-follow, follower and following service, large-scale graph processing.

The problems share adjacency lists stored per user, a cache in front of the graph store, online queries limited to one or two hops, and offline jobs that precompute anything deeper.

| Concept | How it works here |
|---|---|
| Objects and associations (TAO) | Facebook's TAO stores nodes and typed edges (user, likes, page) in MySQL behind a large read-through cache, built for "list the edges of type T from node X, newest first". |
| Bidirectional BFS | To find the degree between two users, expand from both ends until the frontiers meet. With branching factor b and distance d, two searches of depth d/2 visit about 2·b^(d/2) nodes instead of b^d. |
| Offline second-degree precompute | A batch job computes friend-of-friend candidates and mutual counts and writes them to a key-value store that online requests read. |
| Graph-aware sharding | Placing connected users on the same shard (Facebook's social hash partitioning) cuts cross-shard hops. |
| High-degree nodes | Traversals cap or sample the edges of accounts with millions of followers, and those edge lists get partitions of their own. |
| Bulk synchronous processing | Pregel-style jobs run graph algorithms (PageRank, connected components) as supersteps: each vertex reads messages from its neighbours, updates itself, and sends new messages. |
| Bloom filter of existing edges | Before suggestions are ranked, a Bloom filter removes users who are already connected or were dismissed. |

| Problem | What changes |
|---|---|
| People You May Know | Second-degree candidates are ranked with features such as mutual friends and shared schools, which pulls in 12.1. |
| LinkedIn degrees | An exact degree up to 3 is shown on every profile view: precompute plus bidirectional search. |
| Graph search | Queries combine hops with attributes ("friends who live in Paris"), which pulls in an inverted index (4.3). |
| Graph processing | Batch only: whole-graph algorithms over billions of edges. |

Notes: no curriculum bucket yet; the [Prompt Index](03-prompt-index.md) lists PYMK and LinkedIn connections as coverage gaps.

## 9. Event streams and aggregation

These categories take in a high-rate stream of small events and answer questions about aggregates, so writes far outnumber reads and the design aggregates events on the way in.

### 9.1 Counters, top-K, and leaderboards

The system counts or ranks millions of events per second, a few keys receive most of the writes, and answers must be seconds old at most. One counter row per video, updated on each view, serializes on its row lock, and counting raw events at read time is too slow.

Problems: YouTube view counter, video view count system, likes counter, distributed counter, ad click aggregator, YouTube top K videos, top K requests in a time interval, trending topics, Amazon sales rank by category, frequently viewed products, web analytics (Google Analytics), real-time gaming leaderboard, game leaderboard (Steam), voting system.

The problems share an event log (Kafka), a stream processor that aggregates events in time windows, a store tuned for reading the aggregates, and a batch job that recomputes exact numbers when the real-time ones are approximate.

| Concept | How it works here |
|---|---|
| Windowed pre-aggregation | A stream processor (Flink, Kafka Streams) groups events into tumbling or sliding windows per key and emits one count per window, so the store gets one write per key per minute. |
| Watermarks and late events | A watermark states that events before time T have arrived. The window closes at the watermark, and later events update a correction or go to a side output. |
| Sharded counters | A hot key is split into N sub-counters; each write picks one at random and a read sums them. |
| Count-Min Sketch with a heap | A d × w array of counters with one hash function per row. An estimate is the minimum across rows and never undercounts. A heap of the current top K keys gives the heavy hitters in fixed memory. |
| HyperLogLog | Estimates distinct counts, such as unique viewers, in fixed memory; Redis uses 12 KB per key with a standard error of 0.81%. |
| Sorted-set leaderboard | A Redis sorted set (a skip list plus a hash table) adds points with `ZINCRBY` and reads a player's rank with `ZREVRANK` in O(log N). |
| Lambda and Kappa | Lambda runs a fast approximate stream path and a slow exact batch path and serves the merged result. Kappa keeps only the stream and recomputes by replaying the log. |
| Event IDs for dedup | Producers attach event IDs, and the aggregator drops repeats within a window. At-least-once delivery would otherwise inflate counts and ad bills. |
| OLAP store | Druid, Pinot, or ClickHouse hold rollups by time and dimension for dashboard queries. |

| Problem | What changes |
|---|---|
| View / like counter | One key per video with very hot keys; the displayed count may be approximate, and exact totals settle later. |
| Ad click aggregator | Counts become bills, so exact counts, dedup, fraud filtering, and reconciliation with a batch recount are required. |
| Top K / trending | The output is a ranking per window, built from sketches and heaps and merged across shards. |
| Leaderboard | Rank queries ("my position among 25 million players") need an ordered structure as well as counts. |
| Web analytics | Each event has many dimensions (page, country, browser), so most of the work is OLAP rollups and grouping events into sessions. |
| Voting | One vote per user per item: a dedup set or a conditional insert runs before the count. |

Notes: [Counters, Top-K and Leaderboards HLD](../10-problems/13-counters-and-analytics.md), [HyperLogLog](../09-specialized-structures/05-hyperloglog.md), [Stream Processing](../08-async/02-stream-processing.md), drill D10, [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md).

### 9.2 Metrics, logs, and traces

The system takes in telemetry from every server or device continuously, keeps months of it cheaply, answers queries over recent data in seconds, and evaluates alerts. The write rate is millions of points per second, and the number of distinct series grows with every new label value.

Problems: metrics monitoring and alerting (Datadog, Prometheus), log collection and analysis (ELK, Splunk), distributed logging, distributed tracing (Jaeger), error tracking (Sentry), network security monitoring, weather reporting, IoT sensor telemetry.

The problems share agents on each host, a buffering log (Kafka), a store partitioned by time with compression and retention tiers, an index on labels, and a separate alert evaluator.

| Concept | How it works here |
|---|---|
| Series per label set | A series is a metric name plus labels, such as `http_requests{service="checkout", code="500"}`. The number of series is the product of each label's distinct values, so one label such as user ID multiplies storage. Cardinality limits per tenant are a main control. |
| Inverted index on labels | Maps each label-value pair to the IDs of the series that carry it, so a query intersects posting lists (4.3) to find its series. |
| Gorilla compression | Timestamps are stored as deltas of deltas and values as XORs with the previous value; Facebook's Gorilla paper reports about 1.37 bytes per point. |
| Downsampling and retention tiers | Raw points for days, 1-minute rollups for weeks, 1-hour rollups for a year, with the older tiers in object storage. |
| Push versus pull | Prometheus pulls from each target, which also detects dead targets. Agents push when targets are short-lived or behind NAT. |
| Alert state machine | Rules run on a schedule. An alert moves from inactive to pending to firing only after its condition has held for a set time, and notifications are grouped and deduplicated. |
| Log pipeline | An agent tails files and ships lines to Kafka, and indexers parse them into time-partitioned indexes. Indexing only some fields, or only labels as Loki does, controls cost. |
| Trace context propagation | A trace ID and span ID travel in request headers across services, each service reports its spans, and a collector joins them by trace ID. |
| Tail-based sampling | Keep a full trace only when it ends slow or with an error, decided after all its spans arrive. Head-based sampling decides at the first span and misses rare failures. |

| Problem | What changes |
|---|---|
| Metrics | Numeric points, a high risk of cardinality growth, and alert evaluation as a main read path. |
| Logs | A log line is about 100 times larger than a metric point, so the cost of indexing decides the design. |
| Tracing | Joining spans across services, and deciding which traces to keep. |
| Security monitoring | Detection rules over network flows and logs, with little tolerance for dropped events. |
| IoT / weather | Devices on weak networks buffer and upload in batches; reads are the latest values and aggregates per region. |

Notes: B15 bucket (not written), drill D16.

### 9.3 Crawlers and batch pipelines

The system processes a very large set of inputs, often from external sources it does not control, and optimizes for throughput and completeness. No user waits on a single input, so latency matters little. Failures are routine at this volume, so every stage checkpoints and can run again.

Problems: web crawler, Wikipedia crawler, news aggregator (Google News), movie reviews aggregator, price tracking (crawl side), search indexing pipeline, big data processing pipeline, database batch auditing service, Mint.com transaction aggregation, ETL into a data warehouse, change data capture pipeline, data infrastructure for ML training.

The problems share a work queue of inputs partitioned across workers, idempotent stages with checkpoints, dedup of inputs and outputs, output to object storage or an index, and a schedule for reprocessing.

| Concept | How it works here |
|---|---|
| URL frontier (Mercator) | Front queues order URLs by priority, and each back queue holds URLs for one host. A heap of each host's next allowed fetch time enforces a delay per host while keeping every fetcher thread busy. |
| robots.txt and DNS caches | Each host's rules and IP address are fetched once and cached; uncached DNS lookups would limit the crawl rate. |
| URL dedup with a Bloom filter | Billions of seen URLs fit in a Bloom filter. A false positive skips one page, which the crawl can tolerate. |
| Near-duplicate detection | SimHash gives similar pages fingerprints that differ in a few bits (Google used 64-bit fingerprints and treated a Hamming distance up to 3 as a duplicate). MinHash with locality-sensitive hashing finds similar sets, which clusters news stories. |
| Recrawl by change rate | Pages that changed often are fetched more often, and each URL's interval adapts. |
| Crawler trap limits | Limits on depth, URL length, and pages per host stop crawls of endless calendars and generated links. |
| MapReduce / Spark | A job splits its input into partitions, maps them in parallel, shuffles by key, and reduces; a failed task reruns on its partition only. |
| Checkpoints and idempotent sinks | Each stage writes output under a deterministic name or key, so a rerun overwrites its earlier output instead of duplicating it. |
| Change data capture | Reading the database's write-ahead log (Debezium) streams row changes into Kafka without dual writes. |

| Problem | What changes |
|---|---|
| Web crawler | Politeness, traps, and the size of the frontier; the output feeds the indexer (4.3). |
| News aggregator | Reads a known set of publisher feeds, clusters similar stories, and ranks by freshness (12.1). |
| Price tracker | Rechecks known product pages on a schedule and alerts subscribers when a price crosses their threshold (10.2). |
| ETL / CDC | Inputs are internal databases; schema changes and exactly-once loads are the hard parts. |
| Mint.com | Inputs are bank APIs with stored credentials and rate limits; transactions are categorized, and budgets trigger alerts. |

Notes: B13 bucket (not written), [Bloom Filters](../09-specialized-structures/01-bloom-filters.md), [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md), drill D14.

## 10. Background work and compute

These categories run work outside the request: at a future time, through an external provider, or as code that users supply. Each design is a queue plus workers, and each category adds the rule that makes its work hard.

### 10.1 Job scheduling and workflows

The system runs each job at its scheduled time, at least once and with the effect of once, across worker crashes, with millions of jobs due in the same minute. A cron daemon on one machine is a single point of failure, and many workers polling a jobs table run some jobs twice unless they claim jobs.

Problems: distributed job scheduler, task scheduler, distributed cron, reminder system, delayed jobs, Apache Airflow, workflow engine (Temporal), event lifecycle management, order fulfilment state machine, airport baggage handling.

The problems share a durable job store indexed by due time, a claim protocol with leases, retries with backoff, idempotent job handlers, and a dead-letter path.

| Concept | How it works here |
|---|---|
| Index by due time | Jobs are stored under their due minute, or in a sorted set scored by due time, so a scanner reads only the current bucket. |
| Timing wheel | An array of slots, each holding the timers due in that tick. Hierarchical wheels cover long delays with O(1) insertion, and Kafka uses them for delayed operations. |
| Lease-based claim | A worker claims a job by setting an owner and a lease expiry. If the worker dies, the lease expires and another worker takes the job. SQS calls this the visibility timeout. |
| `SKIP LOCKED` polling | `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 100` lets many workers pull different due jobs from one Postgres table without blocking each other. |
| Partitioned scanners | Jobs are sharded by hash, and each scanner owns shards through leases, so one leader does not limit throughput. |
| Retries with backoff and jitter | Exponential delays with randomness spread retries over time. After N attempts, the job goes to a dead-letter queue. |
| DAG execution | A workflow's tasks run in topological order: a task becomes ready when all its parents succeed, and the scheduler stores the state of every task. |
| Durable execution | Temporal records the result of every step in an event history. After a crash, a worker replays the history through deterministic workflow code to rebuild state and continue. |
| Fencing tokens | A job carries its lease's token, and downstream systems reject writes with an older token, so a paused worker that lost its lease cannot act. |

| Problem | What changes |
|---|---|
| Distributed cron | Recurring schedules and a policy for runs missed during an outage: run once, run all, or skip. |
| Reminders / delayed jobs | Very many small one-off jobs, so the design is mostly the index by due time. |
| Airflow | DAGs of batch tasks with dependencies, plus backfills for past dates. |
| Temporal | Long-running business processes that wait for days, receive signals, and compensate failed steps (6.2). |
| Order fulfilment / baggage | One state machine per item, driven by scan or status events, with timeouts that raise alerts. |

Notes: [Workflow Engine as a Service HLD](../10-problems/11-workflow-engine-as-a-service.md) and its [Argo flavor](../10-problems/12-workflow-engine-argo-flavor.md) (B14, the "when" half).

### 10.2 Notification delivery

The system delivers a message to a user through external channels (push, SMS, email, webhook) that each have their own rate limits, failure modes, and costs. It respects user preferences and never sends a one-time code or a marketing message twice. The providers fail often, and the system cannot control them.

Problems: notification system (Twilio), push notification service, webhook notification service, email sending (SendGrid), SMS gateway, marketing campaign sender, price alerts, reminder delivery.

The problems share an API that accepts a notification request, a step that applies preferences and templates, one queue per channel, workers that call providers with retries, and a store of delivery status.

| Concept | How it works here |
|---|---|
| Queues and workers per channel | Push, SMS, email, and webhooks each have their own queues and worker pools, so a slow SMS provider does not delay push. |
| Priority lanes | One-time codes and security alerts use a separate high-priority queue from marketing. |
| Preferences, quiet hours, frequency caps | A check before enqueue drops or delays messages the user opted out of or would receive at 3 a.m. local time. |
| Dedup key | Each notification carries a key built from the event ID, user, and channel. The sender records it, so a retried upstream event does not send again. |
| Provider failover | Retry the same provider with backoff, then fail over to a second SMS or email provider; circuit breakers stop calls to a failing provider. |
| Device token cleanup | APNs and FCM report invalid tokens (APNs returns HTTP 410), and the system deletes them so later sends skip dead devices. |
| Webhook signing and retries | Each webhook carries an HMAC signature header and is retried with backoff for hours; receivers dedup by event ID. |
| Campaign fan-out | A send to 50 million users is split into batches by a job (10.1) and rate-limited to provider quotas. |

| Problem | What changes |
|---|---|
| Push | Device tokens per user per device, APNs and FCM rate limits, and payload size limits. |
| Email | Deliverability (SPF, DKIM, DMARC, sender reputation, warming new IP addresses), bounces, and unsubscribes. |
| SMS | Carriers and prices per country; one-time codes need low latency. |
| Webhooks | Receivers are other companies' servers, so most of the work is retries, signatures, and disabling endpoints that keep failing. |

Notes: [Notification Delivery HLD](../10-problems/10-notification-system.md) (B14, the "how and where" half), drill D15.

### 10.3 Code execution and compute platforms

The system runs code it did not write (user submissions, customer functions, CI jobs, containers) on a shared fleet. Each run is isolated from other tenants, placed on a machine with enough resources, and started quickly. Application servers in the baseline run only trusted code.

Problems: LeetCode / competitive programming judge, AWS Lambda / serverless framework, GitHub Actions / CI system, container orchestration (Kubernetes), GPU cluster scheduler for ML training, high-performance computing cluster, virtualization system, hybrid cloud workload orchestrator, resource allocation service, hosted notebooks and online IDEs.

The problems share a submission API with a queue, a scheduler that places work on machines, sandboxed execution with resource limits, result storage, and autoscaling of the worker fleet.

| Concept | How it works here |
|---|---|
| Isolation layers | Containers (namespaces, cgroups, seccomp) for trusted tenants, and gVisor (a user-space kernel) or Firecracker microVMs for untrusted code. AWS Lambda runs functions in Firecracker microVMs. |
| Resource limits | cgroups cap CPU, memory, and process count; wall-clock timeouts kill infinite loops; a judge gives submissions no network access. |
| Warm pools and snapshots | Initialized sandboxes kept ready, or restored from a memory snapshot, avoid cold starts that take seconds. |
| Filter, then score | The Kubernetes scheduler filters out nodes that cannot fit a pod, scores the rest (spreading, bin packing, affinity), and binds the pod to the best one. |
| Bin packing and preemption | Packing work tightly saves machines, and low-priority work is preempted to make room for high-priority work. |
| Gang scheduling | A distributed training job needs all its GPUs at once, so the scheduler allocates them together or not at all, preferring GPUs on the same network switch. |
| Queue per worker class | Separate queues per language, machine type, or GPU class keep a backlog in one from starving the others. |
| Dependency caching | CI caches dependencies keyed by the hash of the lockfile and reuses container image layers. |
| Reconciliation loop | Controllers compare the desired state (5 replicas) with the actual state and act to close the difference (11.5). |

| Problem | What changes |
|---|---|
| LeetCode judge | Short jobs, strict isolation, and hidden test cases; contest spikes need a queue and autoscaling. |
| Lambda / serverless | Invocation latency, cold starts, scaling to zero, and billing per millisecond. |
| GitHub Actions | Workflows are DAGs of jobs (10.1); runners pull jobs and stream logs live. |
| Kubernetes | Long-running services with health checks and rolling updates. |
| GPU scheduler | Scarce, expensive accelerators: gang scheduling, team quotas reserved as in 6.1, and preemption. |

Notes: no curriculum bucket yet; the [Prompt Index](03-prompt-index.md) lists serverless and the code judge as coverage gaps.

## 11. Platform building blocks

These categories are the components the other designs use. Interviewers also ask for them directly ("design Redis", "design Kafka"), and the expected answer is their internals.

### 11.1 Key-value stores, caches, and databases

The prompt asks for the storage system itself, so partitioning, replication, consistency, and the on-disk structure are the answer, with no lower layer to hand them to.

Problems: key-value store (Dynamo), distributed cache (Redis, Memcached), web cache, wide-column database (Bigtable, Cassandra), distributed OLTP database (Spanner, CockroachDB), time-series database, consistent hashing, serving data from multiple data centers, disaster recovery system, distributed linked list.

The problems share consistent hashing or range partitioning, replication with a defined consistency model, failure detection and repair, and an on-disk engine (an LSM tree or a B-tree).

| Concept | How it works here |
|---|---|
| Consistent hashing with virtual nodes | Keys and nodes hash onto a ring, and each node owns many small arcs, so adding a node moves about 1/N of the keys and load stays even. |
| Quorums N, R, W | With N replicas, a write waits for W acknowledgements and a read for R replies. R + W > N makes every read include at least one replica that has the latest acknowledged write. |
| Sloppy quorum and hinted handoff | When a home replica is down, another node accepts the write with a hint and forwards it after recovery, which keeps writes available. |
| Conflict resolution | Last-writer-wins by timestamp (Cassandra) silently drops one of two concurrent writes. Vector clocks (Dynamo) detect concurrent writes and return both versions to the client. |
| Merkle-tree anti-entropy | Replicas compare hash trees of their key ranges and transfer only the ranges whose hashes differ. |
| Gossip and failure detection | Nodes exchange membership state with random peers. A phi accrual detector turns heartbeat timing into a suspicion level that rises the longer a heartbeat is overdue, and each caller picks its own threshold. |
| LSM tree | Writes go to a write-ahead log and a memtable, flush to sorted SSTables, and are compacted in the background; Bloom filters let reads skip SSTables. |
| Raft per range | Distributed SQL databases split key ranges into Raft groups. Each range's leader orders its writes, and transactions across ranges use two-phase commit over the groups. |
| Eviction policies | LRU, LFU, and W-TinyLFU (Caffeine) decide what a full cache drops. Redis approximates LRU by sampling a few keys and evicting the least recently used key in the sample. |
| Stampede protection | Request coalescing, memcache-style leases, or probabilistic early refresh stop many clients from recomputing the same expired key at once. |
| Hot key replication | A key that every request reads is copied to several nodes or cached inside each client process. |

| Problem | What changes |
|---|---|
| Dynamo-style store | Availability first: sloppy quorums, vector clocks, anti-entropy. |
| Redis / Memcached | Memory layout, eviction, replication, and the mapping of hash slots to nodes; persistence is optional. |
| Wide-column (Bigtable) | Range partitioning into tablets, LSM storage, and a master that assigns tablets to servers. |
| Distributed SQL | Consensus per range, MVCC, and clock handling (Spanner waits out TrueTime's uncertainty before committing). |
| Multi-region and DR | Asynchronous replication lag, failover, and recovery point and time objectives (RPO, RTO). |

Notes: [Storage Families](../04-storage/01-storage-families.md), [Database Storage Engines](../04-storage/03-database-storage-engines.md), [LSM Trees](../04-storage/04-lsm-trees.md), the Redis series starting at [Redis Keys, Values, and Commands](../13-redis/01-keys-values-and-commands.md), [Replication](../05-scaling-data/01-replication.md), [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md), [Leaderless Replication](../05-scaling-data/05-leaderless-replication.md), [Multi-Region and DR](../05-scaling-data/03-multi-region-and-disaster-recovery.md), [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md).

### 11.2 Message queues and event logs

The system accepts messages from producers at a high rate, keeps them durably, and delivers them in order per key to consumers that each track their own position. Producers and consumers can then fail and scale independently.

Problems: distributed message queue (Kafka), pub/sub system, distributed messaging system, event bus, task queue (SQS, RabbitMQ).

The problems share topics split into partitions, an append-only log per partition replicated across brokers, an offset per consumer group, and retention by time or size.

| Concept | How it works here |
|---|---|
| Partitioned append-only log | Each partition is an ordered log, and messages with the same key go to the same partition, which gives order per key and parallelism across partitions. |
| Segments and sparse index | A partition is a sequence of segment files with an index entry every few KB from offset to file position, so a fetch from any offset needs one seek. |
| Consumer offsets | A consumer group commits the offset it has processed in each partition, and replay means resetting the offset. |
| Group rebalancing | Partitions are assigned to group members. When a member joins or dies, partitions move, which pauses consumption unless cooperative rebalancing is used. |
| ISR and high watermark | The leader replicates to followers, and the in-sync replica set (ISR) is the followers that are caught up. With `acks=all`, a write is acknowledged when every ISR member has it, and consumers read only up to the high watermark, the offset every ISR member holds. |
| Idempotent producer and transactions | A producer ID with a sequence number per partition lets the broker drop duplicate retries. Transactions write to several partitions and commit consumer offsets atomically. |
| Zero-copy reads | Brokers send file bytes to the socket with `sendfile` without copying them through user space. |
| Log compaction | Keeps only the newest message per key, so a topic can hold current state for CDC or configuration. |
| Queue semantics | SQS-style queues delete a message once a consumer acknowledges it. A visibility timeout returns unacknowledged messages to the queue, and a dead-letter queue collects messages that keep failing. |

| Problem | What changes |
|---|---|
| Kafka-style log | Retention and replay; consumers pull; order holds per partition. |
| SQS / RabbitMQ | Acknowledgement and redelivery per message; a deleted message cannot be replayed. |
| Pub/sub (Google Pub/Sub, SNS) | Fan-out to many subscriptions, each with its own acknowledgements. |

Notes: [Messaging and Streams](../08-async/01-messaging-and-streams.md), [Redis Streams and Work Queues](../13-redis/06-streams-and-work-queues.md).

### 11.3 Locks, rate limits, and coordination

Many nodes must agree on one small piece of shared state (who holds a lock, who is leader, how many requests a key has used) despite node failures and network delays. A wrong answer lets two nodes act at once or lets abusive traffic through.

Problems: distributed lock manager (Chubby), distributed locking system, API rate limiter, distributed rate limiter, leader election service, configuration service (ZooKeeper, etcd), service discovery registry, quota service.

The problems share a small strongly consistent store (Raft or Paxos) or an atomic in-memory store, leases with expiry, and clients that keep a session alive with heartbeats.

| Concept | How it works here |
|---|---|
| Consensus log (Raft, Paxos) | A leader replicates each change to a majority before applying it, so the state survives the failure of a minority and never forks. |
| Leases | A lock or leadership is granted for a time period. The holder renews it, and it expires if the holder dies. |
| Fencing tokens | Each grant carries an increasing number, and the destination installs the new generation before handoff and compares it atomically with protected writes. |
| Ephemeral and sequential nodes | ZooKeeper deletes an ephemeral node when its session dies. Sequential nodes give a queue order for locks and leader election, and each client watches only the node before its own. |
| Watches | Clients subscribe to changes on a key, so configuration updates and leader changes reach them without polling. |
| Token bucket | Tokens refill at rate r up to capacity b, and each request takes one, which allows bursts of up to b requests. |
| Sliding window counter | A weighted sum of the current and previous fixed windows approximates a sliding window with two counters per key. |
| Sliding window log and GCRA | A log of request timestamps gives exact limits at a high memory cost. GCRA stores one timestamp per key, the theoretical arrival time of the next request. |
| Atomic check-and-update | A Redis Lua script, or `INCR` followed by `EXPIRE` in one transaction, makes read, check, and write one step, so two gateways cannot both admit the last allowed request. |
| Local and global limits | An approximate rule tolerates a measured error. A strict quota allocates non-overlapping rights and counts uncertain grants against the cap. |

| Problem | What changes |
|---|---|
| Lock manager | Correctness under process pauses: leases plus fencing, with coarse locks held for minutes to hours. |
| Rate limiter | Millions of checks per second where approximate answers are acceptable, so Redis replaces consensus. |
| Configuration / discovery | Small values read by many clients, with watches, client caching, and continued operation on cached values when the store is down. |
| Leader election | One holder per shard or role, and fencing on every action the leader takes. |

Notes: [Distributed Rate Limiter HLD](../10-problems/01-distributed-rate-limiter.md) (B11), [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md), drills D2 and D18.

### 11.4 Request routing and content delivery

Every request passes through this layer, so it must make each routing decision in microseconds, keep serving when backends fail, and spread load evenly while holding little state of its own.

Problems: load balancer, API gateway, multi-cloud API gateway, CDN (Cloudflare), global content distribution network, DNS, service mesh, reverse proxy, peer-to-peer content distribution.

The problems share health checks and failover, consistent hashing for affinity, caching where content allows, and tiers that run from the edge to the origin.

| Concept | How it works here |
|---|---|
| Anycast and GeoDNS | Anycast announces one IP address from many sites, and BGP routes each user to the nearest. GeoDNS answers with a regional address based on the resolver's location. |
| L4 versus L7 | An L4 balancer routes TCP or UDP connections by address and port. An L7 balancer parses HTTP and routes by path, header, or cookie, at more CPU per request. |
| ECMP and Maglev hashing | Routers spread packets across L4 balancers with ECMP. Google's Maglev fills a consistent hashing table so every balancer sends the same flow to the same backend, even as balancers are added or removed. |
| Direct server return | The backend replies straight to the client, so the L4 balancer carries only the smaller inbound traffic. |
| Health checks and outlier ejection | Active probes and passive error counts remove failing backends, and connection draining lets in-flight requests finish. |
| Balancing algorithms | Round robin, least connections, and power of two random choices (pick two backends at random and use the less loaded one). |
| CDN cache hierarchy | Edge caches fall back to regional caches and an origin shield, so a miss at hundreds of edges becomes one origin request; request collapsing merges concurrent misses for the same object. |
| Cache keys and purge | The cache key normalizes the URL and selected headers. Purges propagate to every edge within seconds, or URLs carry a version and are never purged. |
| DNS hierarchy and TTLs | Resolvers query root, TLD, and authoritative servers in turn and cache each answer for its TTL. A low TTL allows fast failover at the cost of more queries. |
| Gateway functions | Authentication, rate limiting (11.3), routing, protocol translation, and request IDs, all at one entry point. |
| Distributed hash table | Peer-to-peer systems such as BitTorrent use Kademlia to find which peers hold a piece, routing by XOR distance between node and key IDs in O(log N) hops. |

| Problem | What changes |
|---|---|
| Load balancer | Connection handling, health checks, algorithms, and separate L4 and L7 tiers. |
| API gateway | Policy per route: authentication, quotas, transformations, versions. |
| CDN | Cache hit ratio, purge, TLS termination at the edge, and absorbing DDoS traffic. |
| DNS | Delegation down the hierarchy, caching, and anycast authoritative servers. |
| Peer-to-peer | No central data servers: DHT lookup and peers exchanging pieces with each other. |

Notes: [Connections, HTTP, and RPC](../01-request-path/01-connections-http-and-rpc.md). Load balancing and API gateways (F17) are not written yet.

### 11.5 Deployment, feature flags, and experiments

A small piece of desired state (a build version, a flag value, an experiment allocation) must reach thousands of machines or millions of clients in stages that can be stopped and reversed. The fleet must keep working while the system that distributes the state is down.

Problems: code deployment system, feature flag service (LaunchDarkly), configuration management, A/B testing platform, staged app releases to devices.

The problems share a control plane that stores versioned desired state, agents or SDKs that pull or stream that state and cache it locally, staged rollout with health checks between stages, and fast rollback.

| Concept | How it works here |
|---|---|
| Desired-state reconciliation | Each agent compares the desired version with what it runs and converges on it; the control plane sends no step-by-step commands. |
| Staged waves | A change goes to a canary host, then one cell or availability zone, then larger waves, with a wait between waves, so a bad change reaches a small share of the fleet. |
| Automated canary analysis | Error rates and latency on canary hosts are compared with a baseline on the old version, and the rollout stops when they differ significantly (Kayenta, from Netflix and Google). |
| Artifact distribution | Pushing a 1 GB build to 100,000 hosts from one server is slow, so peer-to-peer transfer or regional caches spread it. |
| Local flag evaluation | SDKs download the rule set and evaluate flags in process, with no network call per check, and receive updates over a streaming connection. |
| Deterministic bucketing | `hash(experiment_id + user_id) mod 10000` puts a user in the same variant on every server without storing assignments. |
| Static stability | When the control plane is unreachable, agents keep the last known configuration and keep running. |
| Kill switches | A flag that disables a feature everywhere within seconds, outside the deploy pipeline. |
| Experiment analysis | Exposure events are joined with metric events; a sample ratio mismatch check catches broken assignment, and variance reduction (CUPED) shortens experiments. |

| Problem | What changes |
|---|---|
| Deployment system | Build artifacts, host health, and rollback by redeploying the previous version. |
| Feature flags | Millions of in-process evaluations per second and targeting rules on user attributes. |
| Configuration management | Typed values validated before rollout, because a bad config can break a fleet as badly as bad code. |
| A/B testing | Assignment is one half; the metrics pipeline (9.1) and the statistics are the other. |

Notes: no curriculum bucket yet; the [Prompt Index](03-prompt-index.md) lists code deployment as a coverage gap.

### 11.6 Identity and authorization

Every request must establish who the caller is and whether they may perform this action on this object, in a few milliseconds. A revoked permission must stop working at once, and tenants must not see each other's data or slow each other down.

Problems: secure identity management system, OAuth / SSO provider, Zanzibar-style authorization (Google Drive sharing), cloud IAM, multi-tenant SaaS platform, API key management.

The problems share an identity provider that issues tokens, a store of policies or relations, a low-latency check service with a cache, and a tenant ID on every key and request.

| Concept | How it works here |
|---|---|
| Signed tokens and key rotation | The identity provider signs JWTs with a private key, and services verify them with public keys from a JWKS endpoint. Keys rotate with an overlap, so tokens signed by the previous key still verify. |
| Short access, long refresh | Access tokens expire in minutes, which limits how long a revoked user keeps access without a check on every request; refresh tokens can be revoked on the server. |
| Relation tuples | Zanzibar stores facts such as `doc:42#viewer@user:7` and group memberships as tuples, and a check follows tuples and rewrite rules (every editor is also a viewer). |
| Consistency tokens | Zanzibar returns a token called a zookie with each content change. A check evaluated at a snapshot at least that new cannot miss a permission removed before the change, which prevents the "new enemy" problem. |
| Nested group index | Deeply nested groups make checks recursive, so Zanzibar's Leopard index flattens group membership into sets that can be intersected quickly. |
| Policy engines | RBAC maps roles to permissions, ABAC evaluates rules over attributes, and OPA evaluates Rego policies locally beside each service. |
| Tenant isolation models | Silo (a separate stack per tenant), pool (shared tables with a tenant ID column), or bridge (a mix), with per-tenant quotas (11.3) against noisy neighbours. |
| Check caching | Decisions are cached briefly per subject, object, and permission, invalidated by tuple changes or bounded by the consistency token. |

| Problem | What changes |
|---|---|
| OAuth / SSO provider | Login flows, consent, token issuance, and sessions across applications. |
| Zanzibar / sharing | Permissions per object across billions of tuples. |
| Cloud IAM | Policy documents evaluated on every API call, where an explicit deny overrides any allow. |
| Multi-tenant SaaS | Routing by tenant, data placement per tenant, and quotas. |

Notes: the [identity and access](../02-identity-and-access/01-public-key-cryptography.md) group, B12 bucket (not written), drill D13.

## 12. Ranking and AI

These categories decide per request which items to show or what text to generate, using models trained offline. Each design has an offline path that trains and precomputes and an online path with a strict latency budget.

### 12.1 Recommendations, ads, and fraud scoring

For each request, the system scores a large set of candidates with a model and returns the best few within about 100 ms, using features that must match the ones the model was trained on.

Problems: Netflix and YouTube recommendations, TikTok For You, e-commerce recommendations (Amazon), Facebook News Feed ranking, Google Ads / ad serving, Spotify Discover Weekly, fraud detection, CAPTCHA and bot detection, content moderation.

The problems share a multi-stage funnel (retrieve, rank, rerank), a feature store with offline and online copies, a model serving tier, logs of impressions and outcomes, and an experimentation layer (11.5).

| Concept | How it works here |
|---|---|
| Multi-stage funnel | Retrieval picks thousands of candidates cheaply, a ranking model scores hundreds, and reranking applies diversity and business rules to choose tens. |
| Two-tower embeddings | One network embeds users and another embeds items into the same vector space, so retrieval becomes a nearest-neighbour search over item vectors. |
| ANN index | HNSW graphs, or IVF with product quantization (FAISS), find approximate nearest neighbours among millions of vectors in milliseconds. If items change quickly, use a live segment and sealed segments, then drop whole segments when they expire. |
| Matching releases | A query vector must use the same model release as the item vectors. Choose an index replica first, use its matching query model, and have the replica reject any other release. |
| Feature store | An offline store for training and an online key-value store for serving, filled by the same pipeline. Point-in-time joins keep training examples from using feature values recorded after the label. |
| Real-time features | Counts such as "clicks in the last 10 minutes" come from stream aggregation (9.1). |
| Training-serving skew | Features computed by different code online and offline drift apart. Log the values used at serving time and train on them. If you rebuild older values, use when each value became available to the server, because event time can include values that arrived later. |
| Outcomes that arrive late | Save one training row for each shown item. When late outcomes arrive, replace its row. Adding another row would count the same view twice. |
| Calibration | If training keeps only some negative examples, correct the predictions before combining them. Without this, the order can change. |
| Exploration | Show a small share of new items so the model can learn about them. Filter first, then choose using known probabilities and log each one, so later estimates can correct for how often each item was chosen. |
| Ad auction | Ads are ranked by bid times predicted click-through rate and charged by a second-price rule (GSP) or the first price; budget pacing spreads each campaign's spend across the day. |
| Frequency caps and attribution | Impressions per user per ad are capped, and conversions are joined to earlier clicks within an attribution window. |
| Inline risk scoring | Fraud checks run rules plus a model inside the payment or signup path within tens of milliseconds and send uncertain cases to manual review. |

| Problem | What changes |
|---|---|
| Video / product recommendations | Retrieval from very large catalogs and cold start for new items and users. |
| Feed ranking | Candidates come from the social graph (4.1, 8.3), and the model predicts engagement per action type. |
| Ads | Money: auctions, budgets, pacing, and billing from click counts (9.1). |
| Fraud / bot detection | The decision sits in the request path, attackers adapt to the model, and false positives block real users. |

Notes: [Recommendation System](../10-problems/15-recommendation-system.md) (B16), drill D17, [Embeddings and Vector Retrieval](../../ai/ai-foundations/embeddings-and-vector-retrieval.md), [Vector Search Internals](../../ai/ai-foundations/vector-search-internals.md).

### 12.2 LLM serving and RAG

Each request runs a model on GPUs for seconds and streams tokens back. GPU memory for the KV cache limits how many requests run at once, and answers must be grounded in documents the model was not trained on.

Problems: ChatGPT, LLM inference service, chatbot framework, LLM customer support bot, retrieval over company documents, language translation service, video generation (Sora), AI agent platform, code assistant.

The problems share a gateway with token-based quotas, a scheduler that batches requests onto GPU replicas, token streaming to the client, a conversation store, and, for retrieval, an embedding pipeline and a vector index.

| Concept | How it works here |
|---|---|
| Prefill and decode | Prefill processes the whole prompt in parallel and is compute bound. Decode produces one token per step and is bound by memory bandwidth, so serving systems schedule the two phases separately and sometimes on separate GPUs. |
| Continuous batching | The server adds new requests to the running batch at each decode step instead of waiting for the batch to finish (Orca, vLLM). |
| Paged KV cache | vLLM's PagedAttention stores the KV cache in fixed-size blocks, so memory is not reserved for the maximum length of every request. |
| Prefix caching | Requests that share a prompt prefix, such as a system prompt or a document, reuse its computed KV blocks. |
| Speculative decoding | A small draft model proposes several tokens, and the large model verifies them in one step. |
| Token streaming | Server-sent events push tokens as they are produced, which makes time to first token the latency users notice. |
| Token quotas and model routing | Quotas count tokens per minute, because request sizes vary by orders of magnitude, and a router sends simple requests to smaller models. |
| Retrieval pipeline | Documents are chunked and embedded, the vectors go into an ANN index with metadata, a query retrieves the top K chunks, a cross-encoder reranks them, and the prompt includes the passages with citations. |
| Agent loop | The model calls tools in a loop, the loop state is stored durably so long runs survive restarts, and tools run in sandboxes (10.3). |
| Evals and guardrails | Offline evaluation sets decide whether a model or prompt change ships, and input and output filters run in the request path. |

| Problem | What changes |
|---|---|
| ChatGPT | Conversation history per user, streaming at very high concurrency, and GPU capacity planning. |
| Inference service | Many hosted models, autoscaling GPU replicas, and batching and quotas per customer. |
| Support bot / document retrieval | Retrieval quality, citations, and ingesting source documents with their permissions (11.6). |
| Video generation | A job takes minutes, so it runs as an asynchronous job with progress updates and a completion notification (10.1, 10.2). |

Notes: [AI Foundations](../../ai/ai-foundations/index.md), including [Context-Window Economics](../../ai/ai-foundations/context-window-economics.md), [Prompt Cache](../../ai/ai-foundations/prompt-cache.md), [Agentic Loop](../../ai/ai-foundations/agentic-loop.md), [Evals](../../ai/ai-foundations/evals.md), and [Guardrails](../../ai/ai-foundations/guardrails.md).

## 13. Composite prompts

Many product prompts combine categories. The dominant category decides the source of truth and the hardest part of the design, and the other categories add components to it.

| Prompt | Dominant category | Also uses |
|---|---|---|
| Instagram | 4.1 Feeds | 7.1 storage, 7.3 media delivery, 11.4 CDN |
| TikTok | 12.1 Recommendations | 7.3 streaming, 9.1 counters |
| Pinterest | 4.1 Feeds | 12.1 ranking, 7.1 image storage |
| Reddit, Quora, Stack Overflow | 4.1 Feeds | 9.1 vote counts, 4.3 search |
| Airbnb | 6.1 Reservations | 4.3 search, 8.1 map search |
| Amazon, e-commerce service | 6.1 Inventory at checkout | 6.2 payments, 4.3 product search, 12.1 recommendations |
| Shopify | 11.6 Multi-tenancy | 6.1 inventory, 6.2 payments, 11.4 storefront CDN |
| Uber Eats, DoorDash | 8.1 Dispatch | 10.1 order state machine, 10.2 notifications, 6.2 payments |
| Gopuff, Instacart | 6.1 Inventory near the user | 8.1 delivery zones and dispatch |
| Tinder | 8.1 Proximity for candidates | 12.1 ranking, a Bloom filter of seen profiles, a conditional write that detects a mutual match |
| Strava, fitness tracker | 9.2 Telemetry ingest of GPS points | 4.1 activity feed, 9.1 segment leaderboards |
| Robinhood | 5.2 Price broadcast | 6.2 order state with external exchanges |
| Gmail, distributed email service | 5.1 Store-and-forward mailbox per user | 4.3 search, 12.1 spam scoring, 7.1 attachments |
| Slack | 5.1 Chat | 4.3 message search, 5.2 presence |
| Google Calendar, meeting scheduler | Data model: recurring events (RRULE) expanded per query window, with time zones | 10.1 reminders, 6.1 room booking, free/busy interval queries |
| Google Search | 4.3 Search | 9.3 crawler, 12.1 ranking |
| Google News | 9.3 Pipeline | 12.1 ranking |
| Google Ads, AdSense | 12.1 Ads | 9.1 click aggregation, 6.3 auction |
| Price tracker | 9.3 Crawl | 10.2 alerts |
| GoFundMe | 6.2 Payments | 9.1 campaign totals, 5.2 live totals |
| Spotify | 7.3 Streaming | 12.1 recommendations, 7.2 offline downloads |
| Mint.com | 9.3 Aggregation from bank APIs | 10.2 budget alerts |
| Ebook or app store | 11.4 CDN distribution | 6.2 purchases, DRM licenses |
| Online chess | 5.3 Session-hosted game | 9.1 rating leaderboard |
| Nearby friends | 8.1 Proximity | 5.2 pub/sub of friends' locations |
| Pastebin | 4.2 Short keys | 7.1 blob storage, 9.1 view counts |
| Public transport system | 8.1 Live vehicle positions | 8.2 journey planner |
| Smart home | 9.2 Device telemetry | 11.5 desired state per device (device shadow) |
| Blockchain ledger | 6.2 Ledger | 11.3 Byzantine fault-tolerant consensus |
| Craigslist, review sites | The baseline with a good data model | 4.3 search, 8.1 location filter |
| Task management (Jira, Trello) | The baseline with a good data model | 5.2 live updates, 4.3 search |
| Order tracking | 10.1 Order state machine | 8.1 courier location, 10.2 notifications |
| Air traffic control | 8.1 Tracking moving objects | 9.2 telemetry, conflict alerts with hard latency limits |

## 14. Prompts outside high-level design

The Codemia catalog includes object-oriented design prompts: parking lot, vending machine, ATM, and elevator. They test class design and state machines inside one process, and they belong with the [LLD notes](../../lld/LLD_PLAYBOOK.md), which already include an [elevator](../../lld/elevator-lld.md). The system-design-primer's "Design a garbage collection system" is about a language runtime and is outside this track.

## 15. Categories and curriculum buckets

| Category | Differentiator | Curriculum node | Note in this repo |
|---|---|---|---|
| 4.1 Feeds and timelines | one post reaches every follower's view | B1 | [Read-Heavy Feeds HLD](../10-problems/02-read-heavy-feeds.md) |
| 4.2 Short links and unique IDs | unique short keys with no coordination per request | D1, F18 | [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md) |
| 4.3 Search and typeahead | lookup by content | B5 | [Search Autocomplete HLD](../10-problems/06-search-autocomplete.md) |
| 5.1 Chat and messaging | ordered delivery to every recipient, offline included | B2 | [Realtime Messaging HLD](../10-problems/03-realtime-messaging.md) |
| 5.2 Live broadcast and presence | one event to millions of open connections | B2 | presence in [Realtime Messaging HLD](../10-problems/03-realtime-messaging.md) |
| 5.3 Calls and real-time games | one shared session within 150 ms | none | none |
| 5.4 Collaborative editing | concurrent edits converge | B10 | [Collaborative Editing HLD](../10-problems/09-collaborative-editing.md) |
| 6.1 Reservations and inventory | one unit, many claimants | B6 | [Scarce-Resource Reservation HLD](../10-problems/07-scarce-resource-reservation.md) |
| 6.2 Payments, wallets, and ledgers | money moves once across providers that time out | B7 | [Payments and Ledgers](../10-problems/14-payments-and-ledgers.md) |
| 6.3 Exchanges and auctions | one strict order per instrument or item | none | none |
| 7.1 Object and file storage | durable bytes at exabyte scale | F3, F5 | [Object Storage HLD](../10-problems/08-object-storage.md) |
| 7.2 File sync and backup | devices converge and upload only changed blocks | B9 | not written |
| 7.3 Video and audio streaming | transcode once, serve each view from a CDN | B4 | [Video Streaming HLD](../10-problems/05-video-streaming.md) |
| 8.1 Proximity and dispatch | nearby queries over moving points | B3 | [Ride Matching HLD](../10-problems/04-ride-matching.md) |
| 8.2 Maps and routing | fastest paths on a continental graph | none | none |
| 8.3 Social graphs | multi-hop queries over nodes with millions of edges | none | none |
| 9.1 Counters, top-K, and leaderboards | counting hot keys at millions of events per second | B8 | [Counters, Top-K and Leaderboards HLD](../10-problems/13-counters-and-analytics.md) |
| 9.2 Metrics, logs, and traces | high-cardinality telemetry kept cheaply | B15 | not written |
| 9.3 Crawlers and batch pipelines | throughput over huge external inputs | B13 | [Web Crawler HLD](../10-problems/18-web-crawler.md) |
| 10.1 Job scheduling and workflows | run at time T with the effect of once | B14 | [Workflow Engine HLD](../10-problems/11-workflow-engine-as-a-service.md) |
| 10.2 Notification delivery | external channels with their own failures | B14 | [Notification Delivery HLD](../10-problems/10-notification-system.md) |
| 10.3 Code execution and compute platforms | untrusted code, isolated and placed | none | none |
| 11.1 Key-value stores, caches, and databases | the storage system itself | F3, F5, F6, F8 | storage, scaling, and caching notes |
| 11.2 Message queues and event logs | durable ordered delivery per key | F9 | [Messaging and Streams](../08-async/01-messaging-and-streams.md) |
| 11.3 Locks, rate limits, and coordination | agreement on small shared state | B11, F16 | [Distributed Rate Limiter HLD](../10-problems/01-distributed-rate-limiter.md) |
| 11.4 Request routing and content delivery | fast routing on every request | F17 | partly, [Connections, HTTP, and RPC](../01-request-path/01-connections-http-and-rpc.md) |
| 11.5 Deployment, feature flags, and experiments | staged, reversible desired state | none | none |
| 11.6 Identity and authorization | per-request checks with no stale grants | B12 | identity notes; B12 not written |
| 12.1 Recommendations, ads, and fraud scoring | score many candidates within 100 ms | B16 | [Recommendation System](../10-problems/15-recommendation-system.md) |
| 12.2 LLM serving and RAG | GPU-bound token streaming, grounded answers | AI foundations | [AI Foundations](../../ai/ai-foundations/index.md) |

Six categories have no curriculum node: 5.3, 6.3, 8.2, 8.3, 10.3, and 11.5. The [Prompt Index](03-prompt-index.md) already lists the stock exchange, PYMK, serverless, the code judge, and code deployment as coverage gaps, which fall in four of them. Video calls and games (5.3) and maps and routing (8.2) appear in neither the curriculum nor the gap list. The curriculum's B2 bucket covers both 5.1 and 5.2, and its B14 bucket covers both 10.1 and 10.2.

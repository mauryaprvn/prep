# Access Patterns and Keys

A table can identify every row uniquely and still serve the product badly. An order ID locates one order, but a customer's history needs a collection of orders in time order. A message ID locates one message, but a channel screen needs the newest messages together.

The data model must support both kinds of request while preserving the rules for writes. A useful design explains what one row means, which representation owns each fact, and how a request reaches the rows it needs.

## 1. Writing requirements as access patterns

An **access pattern** states one operation precisely enough to evaluate a data layout. For a read, describe the values available to the caller, the required result, its order, and its freshness and latency requirements:

> Given X, return Y, ordered by Z, with consistency C and latency L.

X determines which lookup paths the caller can use. Y determines the fields and amount of data the read must retrieve. Z determines whether matching rows must also emerge in a particular order. C states which recent writes the result must include, and L limits how much work or coordination the request can afford.

Start with the actual operation rather than an entity name. “We need orders” does not distinguish getting an order by ID, listing a customer's purchases, finding orders awaiting shipment, or calculating revenue. Those operations provide different inputs and need different results.

For a write, also state its precondition and required effect. “Reserve stock” needs more than `UPDATE inventory`: it must decrement the requested SKU only if enough stock remains. A payment retry must identify the original operation. Those requirements can eliminate a proposed layout even when its reads are efficient.

| Product requirement | More precise access pattern | Decision it exposes |
|---|---|---|
| Open a profile | Given `user_id`, return the current profile | Direct lookup; no ordering needed |
| Show order history | Given `customer_id` and a cursor, return the latest 50 orders | Parent-scoped collection and stable order |
| Show channel history | Given `channel_id` and a cursor, return the latest 50 messages | Similar collection shape, potentially very different size and traffic |
| Reserve inventory | Given `sku` and `quantity`, decrement only if sufficient stock remains | Atomic condition on authoritative state |
| Retry a payment | Given customer and operation token, return the original result or claim the operation once | Uniqueness scope and retry lifetime |
| Search products | Given text and filters, return ranked matches | Text lookup and ranking, beyond an ordinary ID lookup |

The inputs constrain a key; they do not uniquely determine it. A request that supplies `customer_id` might use an index on one database, a customer-based partition, or several customer-and-time buckets. Choose after evaluating the store and workload.

### Adding the workload and correctness constraints

Measure how often each operation runs and how much data it touches. Count profile lookups separately from profile creation, and order-history reads separately from order creation. A single total such as “10,000 requests per second” hides whether the database mostly retrieves existing data or accepts new data.

Record both ordinary traffic and short bursts. A service receiving 1,000 history requests/s normally might receive 10,000/s after a notification is sent. A design that only handles the ordinary rate can queue requests or reject them during that burst. The peak's duration matters too: a ten-second burst and an hour at the same rate need different capacity plans.

Request count is only part of the work. Reading one small profile and exporting a customer's entire history are both one request, but they consume different amounts of processing and data transfer. The following values are illustrative inputs, rather than measured database limits:

| Measurement | Example | Why it affects the model |
|---|---|---|
| Read rate for one operation | History reads: 1,000/s normally, 10,000/s at peak | Determines how often the chosen lookup must run |
| Write rate for one operation | Order creation: 100 new orders/s | Determines how often stored rows and their additional indexes must be maintained |
| Typical and maximum result size | A history response is usually 20 KiB and can reach 200 KiB | Determines work and transfer per request; may require a page-size limit |
| Retained data volume | Keep 30 days of events, with growth estimated from the event rate and stored row size | Determines how large the stored collections become, including data rarely read |
| Largest entity or tenant | Most channels have thousands of messages; one has hundreds of millions | Tests whether grouping one parent's data together remains practical |

A **tenant** is a customer or organization whose data shares the service with other customers. “Check the largest tenant” means looking for the customer with the most stored data or the highest request rate; those may be different customers. If the layout groups records by tenant, that customer's group can become too large or too busy while most other groups remain small. The fleet-wide average would hide this.

### Comparing read savings with write work

A **read-heavy** workload retrieves existing data much more often than it changes it. An additional lookup structure, such as an index, can make a particular read cheaper, but the database must store that structure and maintain it as data changes. Decide whether the saved read work justifies that maintenance.

For example, assume a profile service performs 10,000 email lookups/s and creates 10 new profiles/s. An email index lets the lookup find matching profiles without searching all profiles. Each new profile adds an index entry, so the additional structure is maintained for 10 new rows/s while serving 10,000 lookups/s. At that ratio, add the index. [PostgreSQL index maintenance](https://www.postgresql.org/docs/current/indexes-intro.html)

An **append-heavy** audit log mostly adds new events without editing older events. Suppose it accepts 10,000 events/s and is searched only a few times a day. Every additional index must receive entries for those 10,000 events/s, while its read benefit is used infrequently. You might index only the most important search fields and accept a slower batch scan for other investigations, if their latency requirements allow it. A rare investigation with a strict response-time requirement can still justify an index; a low read count does not make the requirement disappear.

A **mixed** workload both reads and changes existing records frequently. Updating an order's indexed status can change where it belongs in the status lookup; updating a value copied into a stored read result requires refreshing that copy. Appending an event adds a new entry, while changing an existing indexed value may require replacing entries or retaining old versions until cleanup. The exact maintenance work depends on the engine and which columns change. [PostgreSQL update behavior](https://www.postgresql.org/docs/current/storage-hot.html)

Use read-to-write ratio as a starting comparison. Also consider how expensive each operation is, whether an existing path is already fast enough, and which guarantees must hold. An inventory reservation performed rarely still needs its atomic stock check; frequency cannot relax that correctness rule. [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) develops the costs of additional read paths.

For channel history, an example contract is: given a channel and optional cursor, return the latest 50 messages ordered newest first, with the sender able to see an acknowledged send. Assume a p99 target under 50 ms, meaning at least 99% of requests should finish within that budget. Record the busiest channel's rates before deciding that all of its history belongs in one partition.

An inventory read has a different contract. A catalog page may show approximate availability, but the reservation write must check current authoritative stock. The same entity can therefore participate in operations with different guarantees.

Keep the simplest indexed database as a candidate while it meets these requirements. Request rate alone does not establish that a particular distributed database, cache or precomputation pipeline is necessary.

The patterns describe what the product does. Next, decide which facts exist independently and which relationships the model must preserve.

## 2. Defining entities and relationship boundaries

An **entity** has an identity and lifecycle that matter to the product. A table's **grain** states what one row represents: one order, one order line, one membership, or one measurement. State that meaning before choosing columns.

Use separate entities when facts can exist, change or be deleted independently. A product exists before anyone orders it, and cancelling an order should not erase the catalog. Conversely, a receipt's price at purchase belongs to that purchase and remains unchanged when the catalog price changes. [Normalization](05-normalization.md) develops fact ownership and dependency tests in detail.

A **logical model** describes these facts and relationships. A **physical layout** arranges their rows, indexes and partitions for the access patterns. “One user has many posts” is a logical relationship; “posts are partitioned by author and ordered by time” is one possible physical representation.

### One-to-one: store together when the lifecycle and access agree

One-to-one cardinality means each entity is associated with at most one entity on the other side. It does not, by itself, require either one table or two.

Start with one record when both parts are normally read and changed together. Split when their size, permissions, access frequency or lifecycle makes independent handling useful. A user's small preferences may fit alongside their profile; a large private identity-verification document has different access and retention needs.

The split has a price: reading both parts may now require another lookup. Choose it because that price is justified by the separation you need.

### One-to-many: reference by default; embed a bounded owned collection

Store independently growing children as separate records carrying the parent's ID. This lets you address, update and page through children without repeatedly rewriting the parent.

For channel messages, embedding the complete history in a channel record makes the parent grow for the channel's lifetime. Every send also changes that shared record. Separate message rows carrying `channel_id` avoid the growing parent value; an index or ordered partition then supplies the efficient history read. The reference alone does not create that lookup path.

Embedding is useful when children are bounded, belong entirely to the parent, and are usually read or changed with it. An order document containing its line items can fit that pattern if the product enforces a maximum order size. A DynamoDB item is capped at 400 KB, so an unbounded embedded list eventually fails the write instead of slowing down. Creating the order and its lines as one unit can then be simpler than coordinating separate records.

Check both the maximum collection size and concurrent updates to the parent. A bounded list can still be too hot to update centrally. If children need their own lifecycle or independent queries, separate records become more useful.

Distinguish owned data from copies. An order line's purchase price records a historical agreement. A live product name copied into thousands of orders needs a propagation rule if it is meant to track today's catalog. [Denormalization](06-denormalization.md) explains when such a copy is worth maintaining.

### Many-to-many: model the relationship as a fact

A user can join many channels and a channel can have many users. Similarly, students enroll in courses and accounts follow other accounts. Represent each relationship as a pair, with any attributes that belong to that relationship:

```text
channel_membership
  channel_id, user_id, joined_at, role
  one row means: this user belongs to this channel
```

Make the pair unique if duplicate relationships have no meaning. Choose `(channel_id, user_id)` as the **primary key**, the columns whose combined values uniquely identify one membership.

Both read directions now matter. Ordering by channel groups its members; ordering by user groups that user's channels.

![The same memberships ordered by channel and by user](assets/access-patterns-and-keys/02-membership-directions.svg)

The left layout serves “members of this channel,” and the right serves “channels for this user.” A relational table can maintain the second order through a **secondary index**, an additional lookup path, on `(user_id, channel_id)`.

On one database holding the whole membership table, the secondary index includes memberships from every channel. Looking up `user_id = 7` in `(user_id, channel_id)` can therefore return both channel 42 and channel 81. The database maintains that index when membership changes; you do not need to create and synchronize a separate `user_channels` table yourself.

Distributing the rows introduces another question: which destination should receive the lookup? Suppose placement is based on `channel_id`. For illustration, channel 42's memberships are on shard A, channel 81's are on shard B, and channel 99's are on shard C. A shard is a subset of the data stored and served separately. Real shards can hold many channels, and replication may keep additional copies; the example isolates the routing decision.

```text
Shard A: channel 42    users 7, 9
Shard B: channel 81    user  7
Shard C: channel 99    user  12
```

“Who belongs to channel 42?” supplies the value used for placement. The router can find shard A and retrieve users 7 and 9 without asking the other shards.

“Which channels does user 7 belong to?” supplies no channel ID. The existing channel-based routing rule cannot identify the destinations containing that user's memberships. Discovering those channels is the question being asked, so you cannot assume their IDs are already available for routing.

Now add an index on `user_id` separately inside each shard. Each index covers only rows stored on that shard. Shard A's index can find user 7's membership in channel 42 quickly, but it contains no entry for the membership in channel 81, because that row lives on shard B.

To get the complete answer through these local indexes, the query still has to contact every relevant shard:

```text
find user 7 on shard A → [channel 42]
find user 7 on shard B → [channel 81]
find user 7 on shard C → []
merge the results     → [channel 42, channel 81]
```

Each local lookup can be fast while the overall request still contacts many destinations. Sorting a shard's index by user does not collect the user's memberships from other shards or tell the router where those memberships are.

A **global secondary index** adds a lookup organized and routed by its own key. For this query, use `user_id` as its routing key and `channel_id` as the order within that user's entries. Entries from different base shards are brought together under the user's index key:

```text
Base membership placement:   route by channel_id
Global membership index:    route by user_id

Index entries for user 7:
  (user 7, channel 42)       derived from the row on shard A
  (user 7, channel 81)       derived from the row on shard B
```

![Local indexes require several shard lookups; a user-routed index collects both channel IDs](assets/access-patterns-and-keys/08-local-and-global-membership.svg)

The left side asks all three base shards and combines their answers. The right side routes directly using user 7 and returns both channel IDs from the index. This is one logical routed lookup, rather than a guarantee about how many physical servers the database uses internally. If the response also needs channel names, it may need another lookup for fields the index does not contain.

The second order must be maintained. When user 7 joins channel 99, the base representation gains `(channel 99, user 7)` and the user-based representation gains `(user 7, channel 99)`. Leaving the channel removes both entries. The database may provide and maintain the global index, or the application may maintain a separate `user_channels` table with the same user-based key. An asynchronous update can temporarily leave “my channels” behind the authoritative membership state.

The distinction is visible in DynamoDB: a local secondary index retains the base table's partition key, while a global secondary index can use a different one. DynamoDB maintains its GSI asynchronously. Other databases offer different maintenance and consistency guarantees. [DynamoDB local indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/LSI.html), [DynamoDB global indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html)

Start with one relationship table and suitable database-managed indexes when they serve the required reads. For distributed data, check whether the second query can route directly. Add a global index or a separately maintained reverse table when its read benefit justifies the additional maintenance. A rare cross-channel query may be allowed to contact several shards instead. The many-to-many relationship determines the membership facts; the query requirements and database capabilities determine their physical representations. [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) explains the maintenance trade-offs.

### Hierarchies: choose by traversal and update frequency

Start with a parent reference when the usual operation is “list this node's direct children.” An index on `parent_id` locates them. For folders `root → a → c` and `root → b`, storing `c.parent_id = a` makes moving `c` a change to its parent reference.

Reading a complete subtree requires following those links recursively. If that operation dominates, storing ancestry can reduce traversal work. A path such as `/root/a/c/` puts descendants under a searchable prefix, but moving `a` changes its descendants' paths too. An ancestor-descendant table would store `(root,a)`, `(root,b)`, `(root,c)` and `(a,c)`; subtree lookup becomes direct at the cost of maintaining those relationships.

Use parent references for frequent moves or one-level expansion. Consider stored ancestry for repeated subtree reads when its maintenance cost is acceptable. [Denormalization](06-denormalization.md) covers the alternative representations, and [SQL Queries](11-sql-queries.md) shows recursive traversal.

### Events, state and large values have different lifecycles

An immutable event records an occurrence, such as an order being paid. A mutable state record answers the current question, such as whether the order is ready to ship. Replaying many events for every status read repeats work, so frequent current-state reads can justify a stored state representation alongside required history. Decide whether events are authoritative and state is derived, or whether the database state is authoritative and events report its changes.

Large media adds a different boundary. Store a video's metadata and an object reference in the database, with the large video bytes in object storage. The metadata ID can be part of the object key, such as `videos/{video_id}/master.mp4`. The stores own different facts; they need a defined upload and deletion lifecycle rather than an assumption that sharing an ID makes their writes atomic.

These boundaries identify the facts. The next decision is which representation may accept changes to each fact, and which rules every accepted change must preserve.

## 3. Choosing authority and recording invariants

A **source of truth** is the authoritative representation of a fact. A **projection** is derived from authoritative data to serve a particular read and can be rebuilt from that data and any retained history the rebuild needs.

Assign authority per fact. A database may own product metadata while an object store owns the image bytes. A payment ledger may own the accounting entries while a balance record stores a derived total. “The database is authoritative” is too vague if several stores or independently written copies contain the same value.

Choose a store by the required operations and guarantees. Relational storage is a useful starting point when transactions, constraints and flexible relationships are important. Key-value storage fits known-key operations when its atomicity and durability match the contract. A document store can keep a bounded aggregate together; a wide-column layout can serve high-rate writes followed by scoped range reads.

These are candidates to evaluate, rather than authority labels attached to database families. A document database can own durable business facts. Redis used as a cache must tolerate entry loss; Redis used as the authoritative store needs an explicit persistence and acceptable-loss contract. A retained event log can own events if its retention and recovery procedure meet the product's needs. [Storage Families](../04-storage/01-storage-families.md) compares the stores in depth.

For a catalog with keyword search, a straightforward arrangement is a database owning product records and a search index derived from them. A lost index can be rebuilt. A search result may lag, so the checkout path validates price and inventory against the authoritative state. The projection's maintenance, version checks and rebuild procedure belong in [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) and [Denormalization](06-denormalization.md).

### Invariants constrain valid keys and placement

An **invariant** is a condition every accepted operation must preserve. Write these alongside the access patterns before committing to the layout:

| Required rule | Consequence for the model |
|---|---|
| One membership per user and channel | Enforce uniqueness of the pair |
| One accepted operation per customer and retry token | Give the token a defined uniqueness scope and lifetime |
| Stock cannot fall below zero | Check and change authoritative stock atomically |
| Two rows must change together | Keep a suitable transaction available, or change the protocol |
| Resource IDs are unique only within a tenant | Include tenant scope in the identity and relevant lookups |

For retry-safe payments, a fresh random payment ID on each attempt cannot recognize that two requests mean the same operation. A stable operation token supplies that identity. An atomic uniqueness mechanism claims it once; retries find the recorded outcome. Retaining the original request meaning and result is part of that contract. [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) develops the enforcement mechanisms.

Placement affects the cost of these rules. Rows that must change atomically may be cheaper to keep in one transaction scope. Distributing them can require cross-partition coordination or a different protocol. Evaluate that cost together with the reads, rather than choosing the distribution first and discovering the constraint afterwards.

Record read guarantees here too. A successful durable write does not ensure that a lagging replica or asynchronous projection already includes it. Specify which read path provides read-your-writes and where staleness is acceptable. The dedicated consistency chapter explains how to implement those guarantees.

With entity boundaries and authority established, you can choose stable identities without confusing them with the layouts needed for reads.

## 4. Distinguishing keys and choosing row identity

Several distinct ideas share the word key. Four of them answer one question, which row is this, and differ only in how much has been committed. A superkey identifies a row and may carry columns it does not need. A candidate key has nothing to spare: drop a column and it stops identifying. A table usually has several, and the primary key is the one you commit to. Every candidate is already unique, so the primary key earns its name from the commitment: other tables reference it, and the database refuses to leave it null. The rest stay enforced as alternate keys, and a foreign key sits outside the group entirely, pointing at another table's key rather than establishing identity of its own. Engines disagree about which of these roles the phrase names, which the second figure in this section works through.

![Superkey, candidate key, primary key and alternate keys, with foreign and physical keys set apart](assets/access-patterns-and-keys/09-key-taxonomy.svg)

In the storage engines themselves the word splits again, into five decisions:

| Term | Question it answers |
|---|---|
| Primary key | Which row is this? |
| Secondary index | How else can I find the row or collection? |
| Composite key or index | Which columns are considered together? |
| Partition key | Which logical group or routing destination contains the data? |
| Sort or clustering key | In what order are rows arranged within that group? |

A composite definition does not imply uniqueness. `INDEX(author_id, created_at)` may contain repeated pairs, while `PRIMARY KEY(tenant_id, resource_id)` rejects repeated combinations and null key values in a relational database. PostgreSQL permits a table without a declared primary key and allows at most one when declared. [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

![The same four key columns declared in PostgreSQL, DynamoDB and Cassandra](assets/access-patterns-and-keys/03-key-terms-by-database.svg)

The database determines how these concepts map to storage. In SQL, an identity key and a history index can be separate structures. In DynamoDB, a defined partition-key-and-sort-key pair is the full primary key. In Cassandra, `PRIMARY KEY ((a, b), c, d)` makes `(a,b)` the partition key and `c,d` clustering columns. Bigtable uses one ordered row-key byte string, so its components must be encoded into that string. [Cassandra logical modeling](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/data-modeling_logical.html), [DynamoDB components](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html)

> [!WARNING]
> In DynamoDB, "the primary key is `user_id`" usually names only the partition key. Once a sort key is defined, the primary key is `(partition_key, sort_key)`, and two items sharing a partition key with different sort keys are different rows.

> [!WARNING]
> In Cassandra, `PRIMARY KEY (a, b, c)` makes only `a` the partition key; `b` and `c` are clustering columns. To partition by `(a, b)` you must write `PRIMARY KEY ((a, b), c)`.

### Natural and generated identities

A **natural key** comes from the domain, such as the pair identifying a membership. A **surrogate key** is generated for identity, such as `order_id`. Prefer a stable, compact surrogate for an entity that is referenced widely and lacks an appropriately stable natural identifier.

An email address is a poor permanent identity if the user can change it. Giving the user an independent ID lets references stay unchanged while a separate unique constraint enforces the current email rule. A membership pair can be a good natural identity because the relationship itself is the fact being identified.

Composite identity is useful when uniqueness is scoped. `(tenant_id, resource_id)` allows different tenants to use the same local resource ID. It can also support tenant-scoped reads in an ordered index. Authorization still decides whether a caller may access that tenant's data.

### Choosing a generated ID

Choose generation based on coordination, representation and storage behavior. A single database sequence is simple when allocation through that database is acceptable. Independently generated IDs are useful when several writers must create identities without contacting one allocator for every row.

Random and time-prefixed IDs have different insertion patterns in an ordered index. Random UUIDv4 values distribute insertion positions. UUIDv7 places time in its leading bits, which can improve locality. On a range-partitioned store, a globally increasing leading value can instead concentrate current writes in one range. UUIDv4 inserts land at random positions, so once the primary-key index exceeds memory each insert reads random pages and splits pages across the whole tree, which is the reason RFC 9562 defines a time-ordered UUID.

| Scheme | Time-sortable | No coordination | Guessable | Size |
|---|---|---|---|---|
| Database sequence / auto-increment | yes | no: one allocator, or an explicit per-writer scheme | yes: the next value is `n + 1` | 8 bytes |
| UUIDv4 | no | yes | no, by construction: 122 random bits | 16 bytes |
| UUIDv7 | yes, 48-bit millisecond prefix | yes | timestamp readable, remainder random or a counter | 16 bytes |
| ULID | yes, 48-bit millisecond prefix | yes | timestamp readable, 80 random bits | 16 bytes, 26 characters as text |
| Snowflake | yes | needs a unique `worker_id` per generator | timestamp, worker and sequence all readable | 8 bytes |

The [UUID standard](https://www.rfc-editor.org/rfc/rfc9562.html#section-5.7) and [ULID specification](https://github.com/ulid/spec) define those formats. A Snowflake-style ID is another compact choice: a timestamp, assigned worker identity and sequence distinguish generated values. It requires unique worker assignments and defined clock-rollback behavior. [Snowflake implementation](https://github.com/twitter-archive/snowflake/tree/snowflake-2010). [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md) covers worker-ID assignment, clock rollback and the other generation schemes.

Do not derive a business ordering guarantee merely from an ID's time prefix. Concurrent generators and clocks complicate that guarantee. If a channel needs a strict accepted-message sequence, select a sequencing mechanism and evaluate its contention.

The storage engine also matters. A clustered primary-key structure stores full rows in key order; PostgreSQL's ordinary primary-key index points into a separate heap. Their key-width and locality costs differ. [Composite and Covering Indexes](08-composite-and-covering-indexes.md) explains those mechanics.

### Public identity and access control

Public and internal IDs can be the same when that is useful. Separate them when URLs need a different lifetime or representation from internal references. If enumeration is a concern, generate the public value with suitable randomness; base62 encoding a sequence changes its representation without hiding the sequence.

Always authorize the resource lookup. An opaque ID is not an access check, and UUIDs must not be treated as security capabilities. A share link whose possession grants access needs a separately designed token or signed URL. [RFC 9562 security considerations](https://www.rfc-editor.org/rfc/rfc9562.html#section-8)

Identity is now defined. The next choice is where related rows should be placed when the store distributes them.

## 5. Choosing the partition key

**Partitioning** divides a dataset into subsets. **Sharding** places those subsets across servers. Replication keeps additional copies for availability, so a partition may have replicas on several servers. Local table partitioning on one server does not by itself distribute the workload.

Choose a partition key by balancing read locality, load distribution and the store's transaction and partition limits. Start with the entity scope that important operations already supply, then test how its largest values behave. High cardinality spreads rows. It does nothing about one value taking the traffic.

For point reads such as a profile by user ID or a short link by code, hashing that ID distributes independent records well. For a customer's order history or a channel's messages, grouping by the parent keeps a collection read local. That grouping also concentrates the parent's data and traffic, so it needs a capacity check.

Evaluate each candidate against the actual workload:

- Does it have enough distinct active values to use the available capacity?
- How uneven are bytes and requests across values?
- Can the main reads route directly, and how many destinations do the other reads need?
- Can required atomic changes be enforced within the chosen transaction scope?
- How large can one group become over the retention period?

Low-cardinality keys such as country or status are weak candidates for distributing a large workload into application-defined hash groups. They offer few independent groups and may be skewed. Adding a finer-grained entity or shard component can distribute work, but readers that supply only the coarse value must then combine those groups.

Some skewed values recur often enough to look for by name. A nullable tenant column collects every unowned row into one group, which is an argument for making `tenant_id` non-null and giving unowned rows an explicit scheme. Today's date collects every current write in a date-partitioned table. A shared mailbox such as `support@` collects a whole company's traffic. And the largest customer is something you can look up today: find the biggest tenant, user or channel, compute its group's size and request rate at peak, and decide before the key ships.

### Hash and range placement preserve different kinds of locality

Hash placement uses the complete partition-key value. With `partition = tenant_id`, the tenant's rows share a logical group. With `partition = (tenant_id, document_id)`, documents hash independently; supplying only the tenant no longer identifies that complete key.

Range placement orders keys and assigns intervals of that order to physical ranges. A leading tenant prefix keeps its rows contiguous, but the store can split that interval into several physical ranges. Contiguous keys and one-server ownership are different properties.

![Message-ID hashing, channel grouping and range-prefix placement compared](assets/access-patterns-and-keys/04-partition-layouts.svg)

In the first panel, hashing `message_id` scatters one channel's messages. A history request must ask several shards and merge their results. This is **scatter-gather**. In the second panel, a Cassandra-style channel partition gives that history read one logical group. In the third, a channel prefix is contiguous but divided by a physical range boundary.

This comparison generalizes to orders by customer and events by device. Hashing each record favors independent distribution; grouping by parent favors scoped reads. Range placement can split collections while preserving key order, although one hot row or the current end of a growing range can still concentrate work. [Bigtable schema design](https://docs.cloud.google.com/bigtable/docs/schema-design)

DynamoDB has an important qualification: items sharing a partition-key value form an item collection, and without local secondary indexes that collection can span physical partitions. Do not universally equate one partition-key value with one physical partition. [DynamoDB data distribution](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.Partitions.html)

### Costing a query that spans partitions

Scatter-gather can be acceptable for a rare administrative query or a small bounded set of destinations. A frequent latency-sensitive read pays for parallel work and the replies it must wait for.

For illustration, assume 64 independent shard latencies, each finishing within 10 ms with probability 0.99:

```text
P(all 64 replies within 10 ms) = 0.99^64 ≈ 0.526
```

The result shows tail amplification under those assumptions. Real latencies may be correlated, and network and merge overhead add costs. Use measured endpoint latency and fan-out rather than treating this calculation as a universal p99 formula.

A missing base partition key does not force a full-cluster read if another routed lookup exists. It may be worth adding a global index for an important second access dimension. Its maintenance and consistency costs are the subject of [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md).

Putting region first, as in `(region, tenant_id, ...)`, lets the routing layer send a request to the region that owns the row. The key alone places nothing; that needs a per-region deployment or a database feature that pins key ranges to locations, such as CockroachDB's `REGIONAL BY ROW` tables. Adding region to the key later is a full re-partition, so the decision is worth making now even when the answer is one region. [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)

Once the request reaches the relevant data, the ordering inside that collection determines how efficiently it can return a range or page.

## 6. Choosing the sort key and continuation boundary

Choose sort columns from the operation: chronological history, a time window, a priority queue or a hierarchy prefix. Columns before a range determine the groups within which that range is contiguous. Test the proposed order against the query instead of assuming that mentioning all its columns is sufficient.

For an ordered relational lookup, a useful starting shape is the fixed equality scope followed by the required result order. Thus a channel-history index can be `(channel_id, sent_at DESC, message_id DESC)`, and an order-history index can substitute `customer_id, created_at, order_id`. Detailed equality, sort and range trade-offs belong in [Composite and Covering Indexes](08-composite-and-covering-indexes.md).

### A secondary lookup can serve the collection

A message table can retain `message_id` as its primary key while adding:

```sql
CREATE INDEX messages_by_channel
  ON messages (channel_id, sent_at DESC, message_id DESC);
```

![Channel history read through an additional ordered index](assets/access-patterns-and-keys/01-query-and-index.svg)

The database seeks to channel 42's entries, reads them in history order and follows the entries to message rows. It can stop once enough visible matching rows have been found. The figure shows a page of three; the product endpoint can use 50.

This layout can solve the collection read on one database without changing row identity or distributing the table. The index is an additional maintained structure, so it costs storage and write work. Verify the resulting plan against the actual query. [PostgreSQL indexes and ordering](https://www.postgresql.org/docs/current/indexes-ordering.html)

### Pagination needs a total order

Make the ordering unique when a request must continue across pages. If the leading sort value is not unique, append a stable unique tie-breaker. A unique per-account sequence may already supply this; timestamps usually do not.

For the example messages, assume the shortened labels compare as `m106 > m105 > ... > m101`. The first page of three ends at `(10:00:02, m104)`, while `m103` has the same timestamp and belongs on the next page.

![Timestamp-only boundaries compared with a time-and-ID cursor](assets/access-patterns-and-keys/06-cursor-boundary.svg)

A strict timestamp boundary skips `m103`. An inclusive timestamp boundary permits previously returned messages to reappear. The pair identifies the exact position within the tied group.

```sql
SELECT message_id, sender_id, sent_at, body
FROM messages
WHERE channel_id = $1
  AND (sent_at, message_id) < ($2, $3)
ORDER BY sent_at DESC, message_id DESC
LIMIT 50;
```

The cursor carries both values from the last returned row. This is **keyset pagination**: continue from a key position. For descending order, the query asks for smaller pairs; the predicate, index and order must agree.

Use it for deep, frequently read lists. `OFFSET` remains usable for small bounded results or when its cost is acceptable, but it computes the skipped rows and discards them, so page 200 costs roughly 200 times page 1 while a keyset page costs one index seek plus its 50 rows at any depth. Concurrent inserts also shift positional boundaries, so a reader can meet the same row on two pages, which is the tie-breaker bug of the previous section arriving by a different route. [PostgreSQL LIMIT and OFFSET](https://www.postgresql.org/docs/current/queries-limit.html)

Keep ordering fields stable across the traversal where possible. Editing message text should not move its original position. A task queue ordered by mutable priority may legitimately reorder while being read; define whether clients see a live traversal or need a fixed snapshot. The cursor alone cannot supply snapshot isolation.

If data spans time buckets or write shards, the cursor also needs enough routing information to resume the right layout. The server should treat scope, filters and layout version as part of its continuation contract. Public token encoding and API behavior are covered in [REST API Design](12-rest-api-design.md).

### Other ordered shapes

For sensor readings, `partition = device_id, sort = (event_time, event_id)` supports a time-window scan. For tickets, `(status, priority, due_at, ticket_id)` groups due dates inside each priority; it does not give one globally due-date-ordered run while priorities vary. Choose `(status, due_at, ticket_id)` when that is the required order.

A stored folder path can support prefix reads. When encoding keys as strings, preserve the intended comparison order: unpadded decimal `10` sorts before `2` lexicographically. Use a suitable fixed-width or order-preserving encoding where numeric order matters.

Reverse timestamps put recent values earlier in ascending key order. They are an encoding option when that scan direction helps, rather than evidence that every store lacks reverse reads. Bigtable supports reverse scans. [Bigtable reads](https://docs.cloud.google.com/bigtable/docs/reads)

The layout now has a routing scope and an internal order. Before accepting it, check whether its largest or busiest groups fit.

## 7. Checking size, skew and hot keys

Average load can hide three different limits: a collection accumulates too many bytes, one value receives too many reads, or one value receives too many simultaneous writes. Measure each separately and choose a remedy that changes the constrained work.

![Retained bytes, read rate and simultaneous writes, with the remedy and the non-remedy for each](assets/access-patterns-and-keys/07-three-limits.svg)

For a read-hot value that changes infrequently, cache it or add read-serving copies. Each copy needs an update or expiry rule. For a write-hot aggregate that can be combined, distribute the increments. A stock reservation with a strict global condition needs a correct allocation protocol; blindly splitting its counter changes the invariant.

For retained history, time bucketing bounds the data grouped together. It also makes long-range reads cross buckets. Choose the bucket width from stored row size, sustained rates, burst duration and the store's practical limits.

### Estimating a time bucket

Consider device telemetry as a worked example. Assume an application target of 256 MiB per logical partition, established for its chosen store and workload. This is an illustrative target, not a database limit. Assume each stored event occupies 1 KiB before replicas and additional indexes, with an ordinary production rate of 100 events/s.

For this estimate, buckets follow event time and the rates count events produced in each interval. Late arrival changes when those rows are written, while the bucket still follows their event timestamp.

```text
one hour:    100 events/s × 3,600 s × 1 KiB = 351.6 MiB
15 minutes:  100 events/s ×   900 s × 1 KiB =  87.9 MiB
```

An hourly bucket already exceeds the target. To evaluate 15 minutes, also assume a burst of 2,000 events/s for at most 10 seconds, with the remaining 890 seconds at no more than 100 events/s:

```text
(2,000 × 10 + 100 × 890) events × 1 KiB
  = 109,000 KiB
  ≈ 106.4 MiB
```

Under those assumptions, `partition = (device_id, bucket_start)` with 15-minute buckets fits. A sustained 2,000 events/s for the interval produces about 1.72 GiB and needs another choice. Use the real maximum size and arrival envelope before treating the estimate as a bound.

Read a recent page by starting in the relevant bucket and continuing into older ones until enough rows have been found. A time-range request identifies the buckets intersecting its interval. Sparse histories may justify a directory of nonempty buckets; a query for the latest page need not scan every historical bucket.

Choose explicitly whether bucket placement uses event time or ingestion time. Delayed events and retries must remain locatable under that choice. If you bucket by ingestion time but read by event time, a late event can be in a newer ingestion bucket than events that happened after it; reading buckets in ingestion order no longer guarantees global event-time order. [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) explains the timestamp and retention policies.

### Spreading simultaneous writes

Time buckets move new work to a fresh group over time. At any one instant, a hot entity's new events still enter its current bucket.

Suppose a workload test gives one logical group an application budget of 500 event writes/s, while the entity needs a 2,000 writes/s burst. Four evenly loaded groups reach the budget with no margin; eight average 250 writes/s each and are a candidate to test.

Add a **write shard**, also called a salt, derived from a stable event ID:

```text
shard = hash(event_id) mod 8
partition key = (device_id, bucket_start, shard)
sort key      = (event_time, event_id)
```

![Time buckets separate accumulated history; write shards divide current traffic](assets/access-patterns-and-keys/05-buckets-and-shards.svg)

The left layout still sends current traffic to one interval. The right divides that interval across eight logical shard values. A reasonably uniform hash distributes events, but physical placement and request rates still need measurement.

Reads now pay for combining those shards. For a fixed dataset and a page of 50, taking up to the newest 50 candidates from each shard is sufficient to select the global newest 50, provided every shard uses the same total order. Merge the candidates and continue into older intervals if necessary.

Keep the shard count and placement version discoverable. Changing the modulus changes routing, so readers cannot find old events by applying the new value blindly. Retries must preserve their original identity and route.

The 500 writes/s budget above is an assumed application benchmark. Real ceilings are published: a DynamoDB physical partition serves at most 3,000 read capacity units and 1,000 write capacity units per second, and consumption per request depends on item size, read consistency and transactional use. Adaptive capacity can isolate one busy item into its own partition, and that item is still capped at those same numbers. A key that needs more has to be sharded or buffered. [DynamoDB partition-key guidance](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html)

### Choosing the remedy

| Measured problem | Candidate response | Cost to evaluate |
|---|---|---|
| One history group grows too large | Time buckets | More destinations for long history; late-event routing |
| One read-hot, rarely changed value | Cache or read-serving copies | Freshness, invalidation and miss behavior |
| Simultaneous writes to a divisible aggregate | Write shards or buffered aggregation | Merge work, delay and exactness requirements |
| Contention on one indivisible decision | Conditional update, admission control or a revised allocation protocol | Serialization and accepted throughput |
| One tenant dominates shared resources | Quotas, finer grouping or dedicated capacity | Operational cost and isolation requirements |

A sharded view counter illustrates a divisible aggregate: increments go to several rows and a read sums them. Buffering can combine many increments into one batch update, reducing operations while delaying visibility and risking loss of unflushed increments. Exact distinct-user counting asks a different question from total views; an approximate answer needs a stated error contract. The counter and analytics designs in [Worked Key Designs](04-worked-key-designs.md) and the consistency chapter explore those choices.

For managed databases, the service handles physical partition maintenance and replicas. Your responsibilities remain the grouping, the operation guarantees and the busiest values. A sound key makes useful capacity possible; it does not provision that capacity.

The main layout is now defensible. The final check is whether the other access patterns require another path, and whether that addition changes earlier guarantees.

## 8. Reviewing additional paths and revisiting decisions

Evaluate every important operation against the proposed layout. State which key values it supplies, which destinations it contacts and what work it performs after routing. A key that serves the dominant read can still leave an important write or secondary read without a direct route.

For messages grouped by channel, “show everything this sender has posted” needs another access dimension. On one relational database, an index on `(sender_id, sent_at, message_id)` serves it. Across channel shards, local indexes still require fan-out. A globally routed index or a sender-based projection can make the read direct, while introducing maintenance and possibly freshness costs.

For orders, the equivalent change is “find all orders awaiting shipment across every customer.” The customer-history layout does not automatically serve that operation. Accept a batch scan for an infrequent sweep. Give a busy dispatch queue its own ordered path. Frequency, latency and correctness determine the choice.

Keep each additional path tied to a read or enforcement purpose. An index may exist to enforce uniqueness even when ordinary queries rarely use it. A copied read model needs a named authority, a freshness contract and a rebuild path. Cache contracts, local/global maintenance and copy economics belong in [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md).

The decisions form dependencies that can require revisiting earlier choices. A transaction requirement can change placement; an unusually large parent can change bucket width; a public ID-only API can require an ID-to-location lookup. Treat these as design consequences to check, rather than forcing every product through a fixed irreversible sequence.

Write the resulting recommendation so another engineer can review it: the meaning of a row, its authority, its identity, the lookup or partition and sort order for each important operation, and the first size or traffic limit. State any accepted fan-out or delay. Detailed index tuning then belongs in chapters 7–10, query semantics in chapter 11, and public resource and pagination contracts in chapter 12.

For lifecycle, record the constraints that can invalidate the key choice: how long data and deduplication state remain, how a row is located after a key-layout change, and which copies must receive deletions. The migration and deletion procedures are taught in [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md).

<details><summary>A design has one unique ID for every row. Does that establish that its access patterns are supported?</summary>No. Identity locates one row only when the request supplies or can resolve that identity. A collection request may instead supply a parent, a state or a time range. Trace that request through the proposed routing and ordering. Add an appropriate lookup or consciously accept its scan and fan-out cost.</details>

<details><summary>A time-bucketed series stays small, but its current writes still throttle. Which decision should you revisit?</summary>The simultaneous write distribution from section 7. All current events still share the current interval, so shortening retention or removing old buckets does not divide those writes. Evaluate stable write shards if the operation can be distributed, including the read merge and placement-version costs.</details>

## Incidents

### A collection read slows as the shard count grows

Signal: one request fans out to more shards while individual shards remain healthy.

<details><summary>Cause and fix</summary>The read's available values do not identify the base routing key, and its indexes are shard-local. Section 5 explains the mismatch. Evaluate a routed lookup for the operation, a different grouping, or an explicit bounded fan-out budget.</details>

### One value throttles while total capacity is available

Signal: bytes or requests concentrate on one entity, tenant or current interval.

<details><summary>Cause and fix</summary>The distribution is skewed. Section 7 separates retained size, hot reads and simultaneous writes, then chooses a remedy for the measured limit. Extra total capacity helps only if the chosen grouping can use it.</details>

### Scrolling skips or repeats equally timed rows

Signal: affected rows share the previous page's final timestamp.

<details><summary>Cause and fix</summary>The continuation boundary is not unique, or the predicate and sort directions disagree. Section 6 uses a total order and a cursor carrying every boundary component. Keep ordering fields stable or specify the behavior of a live traversal.</details>

### A primary-key lookup works but another path misses a recent write

Signal: the source contains the accepted row while a secondary read path temporarily omits it.

<details><summary>Cause and fix</summary>The read path uses a lagging replica or asynchronous projection. Section 3 requires a per-pattern freshness contract. Route reads requiring the committed version appropriately; projection maintenance is covered in the next chapter.</details>

## What this does not solve

A key describes identity, routing or order. The database's transaction, durability and read behavior must still meet the stated contract.

A tenant component scopes identity and placement; authorization remains a separate decision. Check the principal on every resource access.

A cursor defines where a traversal continues. A fixed export or audit snapshot needs a protocol that preserves a defined dataset.

A design that fits current data may reach a different limit later. Record the distribution and capacity assumptions so measurements can tell you when to revisit them.

## Interview Use

Raise these decisions after requirements and workload estimates, before committing to the storage topology. Give a conditional recommendation, show a request using it, and name the requirement that would change your choice.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What does one row represent? | Names an entity or relationship. | States its lifecycle and distinguishes independent facts from copies and historical snapshots. |
| Why this primary key? | Gives stable identity and uniqueness. | Separates business uniqueness from generated identity, then explains generation and engine costs. |
| Why this partition key? | Connects it to a scoped operation. | Evaluates the largest value, skew, atomicity and the reads that still span destinations. |
| Why these sort columns? | Matches the required order. | Demonstrates ties and continuation, and names which other range cannot use the same ordering. |
| How do hot values fit? | Proposes a mitigation. | Identifies whether size, reads, writes or indivisible contention is the limit and accounts for the resulting cost. |
| Why add another index or store? | Names the operation it serves. | Compares the extra maintenance and freshness obligations with the accepted scan or fan-out alternative. |

Common mistakes are choosing a store before describing operations, treating caller inputs as an automatic partition-key recipe, confusing identity with query order, and proposing a hot-key remedy without identifying the constrained work.

## Quick Reference

```text
access pattern   supplied values → result/effect, order, guarantee, budget
entity boundary  one row's meaning, independent lifecycle, bounded ownership
authority        owner per fact; projections need a rebuildable source
invariant        uniqueness scope, conditional state change, transaction boundary
identity         stable natural or surrogate key; generation and engine costs
partition        locality versus distribution; check largest groups and atomicity
sort             required grouping/order; unique continuation boundary
hot value        separate retained bytes, read rate, write rate and contention
additional path  justify its read or constraint purpose; account for maintenance
```

## Related Notes

- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md): the costs and consistency of added access paths and cached results.
- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md): invariant enforcement, retention, deletion, migration and tenant isolation.
- [Worked Key Designs](04-worked-key-designs.md): complete applications of the method to different products.
- [Normalization](05-normalization.md): grain, fact ownership, dependencies and normal forms.
- [Denormalization](06-denormalization.md): when copies pay for their maintenance, and how to update and rebuild them.
- [Index Fundamentals](07-index-fundamentals.md): selectivity, planner decisions and index cost.
- [Composite and Covering Indexes](08-composite-and-covering-indexes.md): column order, row fetching and engine-specific layout.
- [Index Types](09-index-types.md): structures for predicates beyond ordinary ordered lookup.
- [Operating Indexes](10-operating-indexes.md): distributed indexes, live builds and index maintenance.
- [SQL Queries](11-sql-queries.md): joins, recursive traversal, aggregation and query semantics.
- [REST API Design](12-rest-api-design.md): public resource identity, retry contracts and pagination.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): routing, physical placement and rebalancing.
- [Storage Families](../04-storage/01-storage-families.md): selecting a storage family from operations and guarantees.

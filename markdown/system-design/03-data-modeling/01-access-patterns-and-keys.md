# Access Patterns and Keys

A chat service needs to open one message by `message_id` and show the newest messages in a channel given only `channel_id`. The first operation can look up one row by its identifier. The second needs a way to locate a collection and read it in time order. Sending a message adds a third requirement: a network retry must leave one message in the channel.

## 1. Writing requirements as access patterns

An **access pattern** describes one operation precisely enough to evaluate a data layout. Record what the caller supplies, what the server must return or change, which writes the result must reflect, and how much time the operation has.

| Chat operation | Caller supplies | Result or effect | Required guarantee and budget |
|---|---|---|---|
| Open a message | `message_id` | One message | Enforce access to the message's channel |
| Load channel history | `channel_id`, optional cursor | Up to 50 messages, newest first | The sender can see an acknowledged send; at least 99% of requests finish within 50 ms |
| Send a message | `channel_id`, content, a token reused on retries | One new message and its ID | Within the token's retention window, a retry returns the same message ID |

A **cursor** is a marker from a previous response that tells the server where to resume a list. The history operation can start without one. Its 50 ms target is an example **p99** latency budget. If the measured p99 exceeds 50 ms, investigate the slowest requests, including which channels they served.

For writes, state the condition that must hold and the effect that follows. Reserving `quantity` for a SKU, for example, needs a stock check and decrement that behave as one indivisible change. Two concurrent requests must not both spend the same remaining stock.

### Adding the workload and correctness constraints

Measure each operation's rate, its data volume, and where the traffic concentrates. These are illustrative chat workloads. The database limits depend on the layout and the store.

| Measurement | Example | Decision it affects |
|---|---|---|
| History requests/s | 1,000 normally; 10,000 for ten seconds after an announcement | How much read work the service must sustain during a burst |
| Message writes/s | 100 across the service, with 30 on the busiest channel during a burst | How much write work a group and any additional indexes receive |
| Response size | 20 KiB typical, 200 KiB at the high end | Whether to cap page size by bytes as well as row count |
| Data retained | 30 days of messages | How many rows accumulate in each group |

A **tenant** is a customer or organization whose data shares the service with others. The customer with the most retained data can differ from the customer generating the most requests. When the layout groups rows by channel or tenant, check its largest and busiest groups separately.

### Comparing read savings with write work

An **index** is a maintained lookup structure. For example, an email index can find matching profiles without reading the whole profile table. If the service performs 10,000 email lookups/s and creates 10 profiles/s, the structure serves 10,000 lookups per second while each new profile adds one index entry. Check the read savings, the cost of updates to indexed values, and the latency you already get with the current layout. [PostgreSQL index maintenance](https://www.postgresql.org/docs/current/indexes-intro.html)

An audit log that appends 10,000 events/s and runs only a few broad searches per day makes a different trade-off. Every relevant append maintains the index, while the index serves few reads. A slower scan may fit a rare investigation with a generous deadline. A strict investigation deadline can justify the index even when searches are rare.

A caller supplying `channel_id` gives you a possible lookup key. One database may serve history with an index. A distributed store could group messages by channel, or divide a very busy channel into several groups. Before choosing, decide what each row represents and which writes must remain correct.

## 2. Defining entities and relationship boundaries

An **entity** has an identity and lifecycle that matter to the product. A table's **grain** states what one row represents: one order, one order line, one membership, or one measurement. State that meaning before choosing columns.

Use separate entities when facts can exist, change or be deleted independently. A product exists before anyone orders it, and cancelling an order should not erase the catalog. Conversely, a receipt's price at purchase belongs to that purchase and remains unchanged when the catalog price changes. [Normalization](05-normalization.md) develops fact ownership and dependency tests in detail.

A **logical model** describes these facts and relationships. A **physical layout** arranges their rows, indexes and partitions for the access patterns. “One user has many posts” is a logical relationship; “posts are partitioned by author and ordered by time” is one possible physical representation.

### One-to-one: store together when the lifecycle and access agree

One-to-one cardinality means each entity is associated with at most one entity on the other side. Store two parts together when they are usually read and changed together. Split them when size, permissions, or lifecycle makes independent handling useful. Small user preferences may fit alongside a profile. A private identity-verification document may need separate access and retention, which adds a lookup when a workflow reads both.

### One-to-many: reference or embed children

Channel messages keep growing as people send them. Embedding the full history inside the channel makes every send update the same parent and increases the size of that one record. Use separate message rows with `channel_id`, then give the history read an index or an ordered partition to retrieve those rows efficiently.

An order with a product-enforced limit on its number and size of line items can include them in one document. Creating the order and lines together is simpler when one write can store the document. Check the encoded byte limit and how many people can update the parent at once. DynamoDB caps an item at 400 KB, including attribute names and values. [DynamoDB item limits](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Constraints.html#limits-items)

An order line's purchase price records a historical agreement. A live product name copied into many orders has a different job: if it serves the current name, it needs an update rule. [Denormalization](06-denormalization.md) develops that distinction.

### Many-to-many: represent the relationship

One user can join many channels and one channel can have many users. Store one row per membership, including facts such as `joined_at` and `role` that belong to that relationship.

```text
channel_membership(channel_id, user_id, joined_at, role)
PRIMARY KEY (channel_id, user_id)
```

The **primary key** is the chosen row identifier. The pair prevents duplicate memberships while allowing a user in several channels and several users in a channel. A channel's member list needs the pairs ordered by `channel_id`. A user's channel list needs them ordered by `user_id`.

![The same memberships ordered by channel and by user](assets/access-patterns-and-keys/02-membership-directions.svg)

The middle and right panels each show the matching rows in one contiguous region. On a single database, a **secondary index** on `(user_id, channel_id)` can serve the reverse order. The database maintains the index when memberships change. The row still represents the same relationship. Section 5 follows both reads after membership rows are split across servers.

### Hierarchies: choose by traversal and update frequency

Start with a `parent_id` reference and an index on it when the usual operation lists a folder's direct children. In `root → a → c`, moving `c` changes one parent reference. Reading all descendants requires following those references across levels. A stored path such as `/root/a/c/` allows a prefix lookup for the subtree under `a`. Moving `a` under `b` changes `/root/a/c/` to `/root/b/a/c/` and likewise changes every other descendant path. [Denormalization](06-denormalization.md), [SQL Queries](11-sql-queries.md)

An order payment event and an order's current status are separate facts. The event records what happened at one moment. The status answers what the system currently knows. Decide which representation may accept changes and which can be derived.

## 3. Choosing authority and recording invariants

A **source of truth** is the representation that accepts authoritative changes to a fact. A **projection** is a representation built from authoritative data for a particular read. Its rebuild uses the source and any history needed to reconstruct the result.

A chat database owns message text and membership state. A moderation search index built from messages can lag or be rebuilt. If a search result refers to a recently deleted message, the request must check the authoritative message and membership state before serving its body. Searching for candidate IDs and deciding access can therefore follow different paths.

Assign authority per fact even when several stores are involved. A video database can own its title and upload status while object storage owns the video bytes. Sharing a `video_id` lets the application relate them. The application still needs a protocol for the case where accepting the bytes succeeds before recording the upload status.

Choose the store by the guarantees of the authoritative write. An ordered key-value store can own a fact when the operation fits its key scope and durability guarantees. A relational database is a straightforward option for facts that need unique constraints or changes across related rows in a transaction, a group of writes that commit together. Whether an in-memory store can own a fact depends on how it persists or recovers data and how much loss the product permits. [Storage Families](../04-storage/01-storage-families.md)

### Invariants constrain valid keys and placement

An **invariant** is a condition every accepted operation must preserve. Write these alongside the access patterns before committing to the layout:

| Required rule | Consequence for the model |
|---|---|
| One membership per user and channel | Enforce uniqueness of the pair |
| One accepted operation per customer and retry token | Give the token a defined uniqueness scope and lifetime |
| Stock cannot fall below zero | Check and change authoritative stock atomically |
| Two rows must change together | Keep a suitable transaction available, or change the protocol |
| Resource IDs are unique only within a tenant | Include tenant scope in the identity and relevant lookups |

For a chat send, the client keeps one token across attempts. The server enforces a unique `(sender_id, token)` record, storing its channel, content fingerprint, and resulting message ID. The record and the message must be inside one **transaction scope**, the set of records the database can commit together.

1. The first request claims the token and commits message `m106` with the token result. The server acknowledges the send after commit.
2. If the response is lost, a retry finds the committed result and returns `m106`. A concurrent retry waits for the result or gets a retryable response while the first write is unresolved. Reuse of the same token for different inputs returns a conflict.

If a payment also calls a provider outside the database transaction, the provider call needs its own retry key and recovery procedure. [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md)

Placement affects the cost of these rules. Rows that must change atomically may be cheaper to keep in one transaction scope. Distributing them can require cross-partition coordination or a different protocol. Evaluate that cost together with the reads, rather than choosing the distribution first and discovering the constraint afterwards.

The sender’s history read must reflect the acknowledged write, a guarantee called **read-your-writes**. Message `m106` appears if it qualifies for the requested page. A lagging replica may wait until it applies the write or hand the request to an up-to-date source. Moderation search can temporarily omit `m106` while its asynchronously updated index catches up.

With entity boundaries and authority established, you can choose stable identities without confusing them with the layouts needed for reads.

## 4. Distinguishing keys and choosing row identity

### Identifying rows and checking references

Use a row's meaning to decide which values must identify it. Suppose `users` has `user_id`, a required unique `handle`, and `display_name`. `(user_id, display_name)` is a **superkey** because it identifies a row and can contain redundant columns. `user_id` and `handle` are **candidate keys** because each identifies a row with no redundant column. Declare `user_id` the **primary key** and keep `handle` as an **alternate key** with `UNIQUE NOT NULL`. A rule about current test data is insufficient. Enforce the uniqueness the product requires.

![Candidate keys and the chosen primary key in the users table](assets/access-patterns-and-keys/09-key-taxonomy.svg)

A **foreign key** checks that a reference matches a key in a referenced table. In `channel_membership`, `user_id` references `users` and `channel_id` references `channels`. Both reference columns also make up the membership's primary key. A foreign key can reference a unique key eligible for reference, and can refer to the same table, as a folder's `parent_id` does. [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

### Routing and ordering rows

| Role | Question it answers |
|---|---|
| Primary key | Which row does this value or tuple identify? |
| Secondary index | Which other lookup or ordering does the database maintain? |
| Partition key | Which logical group should receive this operation? |
| Sort or clustering key | Which order applies within that group? |

**Composite** means several columns participate together. A composite index such as `(author_id, created_at)` can contain duplicate pairs. A composite primary key must be unique as a whole. Some distributed stores use the partition and sort components together as the row's identity.

Compare three layouts for the same resource history, with one row per event and a fixed `(tenant_id, resource_id)` for the read. The order inside that scope is `(created_at, event_id)`, so two events can share a timestamp.

![The same resource-event identity in PostgreSQL, DynamoDB, and Cassandra](assets/access-patterns-and-keys/03-key-terms-by-database.svg)

In single-node PostgreSQL the primary key enforces uniqueness. Its B-tree index can also serve the ordered history. PostgreSQL allows up to one declared primary key per table. [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

In DynamoDB, a simple primary key consists of the partition key alone. For this history, use a composite primary key with a partition attribute encoding `(tenant_id, resource_id)` and a sort attribute encoding `(created_at, event_id)`. Use an unambiguous encoding for the pair and a sort encoding that preserves the intended order. For example, an ISO UTC timestamp with fixed precision followed by a fixed-format event ID can preserve that order. Two items can share the partition value when their sort values differ. [DynamoDB primary keys](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html#HowItWorks.CoreComponents.PrimaryKey)

In Cassandra, `PRIMARY KEY ((tenant_id, resource_id), created_at, event_id)` places each resource's events into its own logical partition. The inner parentheses select the partition columns. Removing them makes `tenant_id` the only partition column and adds `resource_id` to the order within that tenant. The complete key still identifies an event. [Cassandra logical modeling](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/data-modeling_logical.html)

### Natural and generated identities

A **natural key** comes from the domain, such as the pair identifying a membership. A **surrogate key** is generated for identity, such as `order_id`. Prefer a stable, compact surrogate for an entity that is referenced widely and lacks an appropriately stable natural identifier.

An email address is a poor permanent identity if the user can change it. Giving the user an independent ID lets references stay unchanged while a separate unique constraint enforces the current email rule. A membership pair can be a good natural identity because the relationship itself is the fact being identified.

Composite identity is useful when uniqueness is scoped. `(tenant_id, resource_id)` allows different tenants to use the same local resource ID. It can also support tenant-scoped reads in an ordered index. Authorization still decides whether a caller may access that tenant's data.

### Choosing a generated ID

Choose generation based on coordination, representation and storage behavior. A single database sequence is simple when allocation through that database is acceptable. Independently generated IDs are useful when several writers must create identities without contacting one allocator for every row.

Random UUIDv4 values spread insertions across an ordered index. A large index can then have more cache misses because successive writes touch different pages. UUIDv7 puts a timestamp in the first bits, so recently generated values often hit nearby pages. A range-partitioned store with time first in its routing key can concentrate those same writes in the newest physical range. [RFC 9562 index locality](https://www.rfc-editor.org/rfc/rfc9562.html#section-6.13)

| Scheme | Time-sortable | No coordination | Guessable | Size |
|---|---|---|---|---|
| Database sequence / auto-increment | yes | no: one allocator, or an explicit per-writer scheme | often; depends on allocation | 8 bytes for `bigint` |
| UUIDv4 | no | yes | hard with a sound random generator | 16 bytes |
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

**Partitioning** divides a dataset into subsets. **Sharding** puts subsets on separately served destinations, often across machines. A **logical group** collects rows with the same application partition key, such as one `channel_id`. A **physical partition** is a unit the database places and serves. One physical partition can serve many logical groups. Some engines can spread a large group across physical partitions. **Replication** adds copies of the same data for availability or reads.

Choose a partition key by balancing read locality, load distribution and the store's transaction and partition limits. Start with the entity scope that important operations already supply, then test how its largest values behave. A key with high **cardinality** has many distinct values. Traffic can still concentrate on one active value.

For point reads such as a profile by user ID or a short link by code, a suitable hash can spread distinct record IDs across the available destinations. For a customer's order history or a channel's messages, grouping by the parent keeps a collection read local. That grouping also concentrates the parent's data and traffic, so it needs a capacity check.

Evaluate each candidate against the actual workload:

- Does it have enough distinct active values to use the available capacity?
- How uneven are bytes and requests across values?
- Can the main reads route directly, and how many destinations do the other reads need?
- Can required atomic changes be enforced within the chosen transaction scope?
- How large can one group become over the retention period?

Low-cardinality keys such as country or status are weak candidates for distributing a large workload into application-defined hash groups. They offer few independent groups and may be skewed. Adding a finer-grained entity or shard component can distribute work, but readers that supply only the coarse value must then combine those groups.

If the application puts all unassigned rows under one tenant value, measure that group's load as well. Partitioning on today's date sends on-time writes into the same date group. A large shared inbox may concentrate traffic even when each sender is modest. Check the peak request rate and retained bytes for the busiest and largest values.

### Hash and range placement preserve different kinds of locality

Hash placement uses the complete partition-key value. With `partition = tenant_id`, the tenant's rows share a logical group. With `partition = (tenant_id, document_id)`, documents hash independently; supplying only the tenant no longer identifies that complete key.

Range placement orders full keys and assigns intervals of that order to physical ranges. A leading tenant prefix can define a contiguous interval such as all keys starting with `tenant7/`. One request for that prefix may cross several physical ranges because the store can split within the interval. Hash placement instead needs the full hashed key to select one logical group.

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

### Routing the reverse membership read

Return to the membership rows from section 2. Suppose the store assigns channel 42 to shard A, channel 81 to shard B, and channel 99 to shard C. `channel_id = 42` gives the router what it needs for the member list. The reverse read knows `user_id = 7`, so the channel-based router cannot select the right base destinations.

![Shard-local indexes compared with a user-routed membership index](assets/access-patterns-and-keys/08-local-and-global-membership.svg)

Each local index speeds up the search inside its shard. The service asks A, B, and C to get `[42]`, `[81]`, and `[]`, then merges them. A **globally routed secondary index** instead groups entries by `user_id` and orders them by `channel_id`. The service can ask for user 7's group to get `[42, 81]`. This is one logical lookup. The index's placement and any extra fetches for channel fields determine the physical work.

A join or leave changes the base membership and its index entry. DynamoDB's **local secondary index** keeps the base partition key and changes the sort key. Its **global secondary index** can use a different partition key and is updated asynchronously. A recent leave may still appear in the reverse list, so a permission check needs an appropriately current source. [DynamoDB local indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/LSI.html), [DynamoDB global indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html)

A region attribute can help regional routing when the application or database maps that attribute to a deployment. For example, CockroachDB's `REGIONAL BY ROW` locality policy assigns rows to regions. A change to the physical layout may require moving data and changing routing. [CockroachDB regional tables](https://docs.cockroachlabs.com/docs/stable/regional-tables#regional-by-row-tables)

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

For the first page, the request filters on `channel_id = 42` and sets `ORDER BY sent_at DESC, message_id DESC LIMIT 3`. The database can seek to channel 42's entries and read the rows in that order until it has three visible matches. The example uses three rows per page so both pages fit in the diagram. The product endpoint can request 50.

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
LIMIT 3;
```

Bind `$1 = 42`, `$2 = 10:00:02` on the same date as page one, and `$3 = m104`. For these descending keys, the comparison takes older timestamps and smaller IDs at the same timestamp. It returns `m103`, `m102`, `m101`. The cursor carries both values from the last row. This is **keyset pagination**, which resumes from a position in the ordered keys. Declare ordering columns `NOT NULL` in this example so every pair has a definite comparison. [PostgreSQL row comparisons](https://www.postgresql.org/docs/current/functions-comparisons.html#ROW-WISE-COMPARISON)

With pages of 50, `OFFSET` page 200 asks the database to skip 9,950 rows before returning any. A compatible ordered index lets the keyset query seek from the cursor instead of walking that skipped prefix. Visibility checks and additional filters can still increase the work. `OFFSET` remains usable for shallow lists or when clients need an arbitrary page and can accept the cost. [PostgreSQL LIMIT and OFFSET](https://www.postgresql.org/docs/current/queries-limit.html)

Keep ordering fields stable during traversal where possible. If a new message sorts ahead of the cursor, the next page starts below that cursor and leaves the new message for a refreshed first page. A late insert below the cursor can appear on a later page. Deleting a row can remove it from the remaining results. For an export that needs the exact rows from page one’s read point, use a fixed snapshot or a versioned dataset. The cursor only encodes position.

If data spans time buckets or write shards, the cursor also needs enough routing information to resume the right layout. The server should treat scope, filters and layout version as part of its continuation contract. Public token encoding and API behavior are covered in [REST API Design](12-rest-api-design.md).

### Other ordered shapes

For sensor readings, `partition = device_id, sort = (event_time, event_id)` supports a time-window scan. For tickets, `(status, priority, due_at, ticket_id)` groups due dates inside each priority; it does not give one globally due-date-ordered run while priorities vary. Choose `(status, due_at, ticket_id)` when that is the required order.

A stored folder path can support prefix reads. When encoding keys as strings, preserve the intended comparison order: unpadded decimal `10` sorts before `2` lexicographically. Use a suitable fixed-width or order-preserving encoding where numeric order matters.

Reverse timestamps put recent values earlier in ascending key order. They are an encoding option when that scan direction helps, rather than evidence that every store lacks reverse reads. Bigtable supports reverse scans. [Bigtable reads](https://docs.cloud.google.com/bigtable/docs/reads)

The layout now has a routing scope and an internal order. Before accepting it, check whether its largest or busiest groups fit.

## 7. Checking size, skew and hot keys

Average load can hide three different limits: a collection accumulates too many bytes, one value receives too many reads, or one value receives too many simultaneous writes. Measure each separately and choose a remedy that changes the constrained work.

![Diagnostic signals and responses for retained bytes, hot reads, and write rate](assets/access-patterns-and-keys/07-three-limits.svg)

For a read-hot value that changes infrequently, cache it or add read-serving copies. Each copy needs an update or expiry rule. For a write-hot aggregate that can be combined, distribute the increments. A stock reservation with a strict global condition needs a correct allocation protocol; blindly splitting its counter changes the invariant.

A **time bucket** groups rows by a fixed interval. Each bucket groups fewer rows than an all-time group if the incoming rate and event size stay within the assumed limits. A long-range read may cross several buckets. A **write shard** splits one bucket into more groups so several destinations can share its write load. Bucketing still controls how much history a range read needs to cover. Either method can lower bytes per logical group.

### Estimating a time bucket

Consider device telemetry as a worked example. Assume an application target of 256 MiB per logical partition, established for its chosen store and workload. This is an illustrative target, not a database limit. Assume each stored event occupies 1 KiB before replicas and additional indexes, with an ordinary production rate of 100 events/s.

For this estimate, buckets follow event time. An event stamped 09:57 goes in the 09:45 bucket even if it reaches the server after 10:00. The production-rate estimate determines how many bytes are assigned to a bucket. The arrival rate, including concurrent late arrivals, determines the write load.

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

Time buckets move on-time traffic to a fresh group at each boundary. During the 10:00 interval, on-time events for one device still enter its 10:00 bucket. A batch of late events can also overload an older bucket.

Suppose a workload test gives one logical group an application budget of 500 event writes/s, while the entity needs a 2,000 writes/s burst. Four evenly loaded groups reach the budget with no margin; eight average 250 writes/s each and are a candidate to test.

Add a **write shard**, also called a salt, derived from a stable event ID:

```text
shard = hash(event_id) mod 8
partition key = (device_id, bucket_start, shard)
sort key      = (event_time, event_id)
```

![Time buckets separate accumulated history; write shards divide current traffic](assets/access-patterns-and-keys/05-buckets-and-shards.svg)

The figure shows a late event routed to 09:45 and an on-time event routed to a shard of the 10:00 bucket. Eight logical shard values divide that bucket's writes if the event IDs hash evenly. Test the busiest shard and the physical placement. Several logical shard values can share a physical destination.

Reads now pay for combining those shards. For a fixed dataset and a page of 50, take each shard's newest 50 eligible rows, or all its eligible rows if it has fewer. A row deeper than 50 on its own shard already has at least 50 newer rows ahead of it, so it cannot make the global top 50. Merge the candidates and continue into older intervals if necessary. With one comparable, globally unique `(event_time, event_id)` order, use the last emitted pair as the strict boundary on every shard in the resumed bucket. Keep the bucket and layout version in the cursor.

Keep the shard count and placement version discoverable. Changing the modulus changes routing, so readers cannot find old events by applying the new value blindly. Retries must preserve their original identity and route.

Treat 500 writes/s as an application benchmark for the example. DynamoDB documents a physical partition maximum of 3,000 read units/s and 1,000 write units/s. For example, an ordinary write of up to 1 KiB consumes one write unit. Larger items and transactions can consume more. An isolated hot item can reach the physical limit, while a logical item collection may span physical partitions when there is no local secondary index. [DynamoDB partition-key guidance](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html), [DynamoDB adaptive capacity](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/burst-adaptive-capacity.html)

### Contention and tenant load

Stock reservation may contend because buyers share one remaining-stock decision. A conditional update can preserve the invariant, and admission control can limit the number of concurrent requests. Distributing the decision requires an allocation protocol, such as assigning disjoint quotas whose total stays within stock. When one tenant dominates shared capacity, consider quotas, smaller groups, or dedicated capacity based on where contention occurs.

A sharded view counter illustrates a divisible aggregate: increments go to several rows and a read sums them. Buffering can combine many increments into one batch update, reducing operations while delaying visibility and risking loss of unflushed increments. Exact distinct-user counting asks a different question from total views; an approximate answer needs a stated error contract. The counter and analytics designs in [Worked Key Designs](04-worked-key-designs.md) and the consistency chapter explore those choices.

For managed databases, the service handles physical partition maintenance and replicas. Your responsibilities remain the grouping, the operation guarantees and the busiest values. A sound key makes useful capacity possible; it does not provision that capacity.

The main layout is now defensible. The final check is whether the other access patterns require another path, and whether that addition changes earlier guarantees.

## 8. Reviewing additional paths and revisiting decisions

Evaluate every important operation against the proposed layout. State which key values it supplies, which destinations it contacts and what work it performs after routing. A key that serves the dominant read can still leave an important write or secondary read without a direct route.

Apply this review to the chat workload.

| Operation | Candidate path | Requirement to verify |
|---|---|---|
| Open by `message_id` | Primary-key lookup in a single database | Resolve the channel and authorize the caller |
| Channel history | Index on `(channel_id, sent_at, message_id)` | Page through time ties and read the acknowledged send |
| Send or retry | Atomically store the message and unique `(sender_id, token)` record | A lost response does not create a second message |
| List a user's channels | Secondary index on `(user_id, channel_id)` | Confirm whether a recent join or leave must be visible immediately |

A single database is a useful starting point for these paths. A channel-routed layout becomes a candidate when measured load calls for distribution. Then a public request containing only `message_id` needs a route, such as a derived ID-to-channel lookup or an ID that encodes placement. Check the new path's latency, availability, and update contract before switching. For a busy cross-customer shipping queue, the same review could justify a separate status-and-time lookup. An infrequent sweep might fit a batch scan.

Keep each additional path tied to a read or enforcement purpose. An index may exist to enforce uniqueness even when ordinary queries rarely use it. A copied read model needs a named authority, a freshness contract and a rebuild path. Cache contracts, local/global maintenance and copy economics belong in [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md).

The decisions form dependencies that can require revisiting earlier choices. A transaction requirement can change placement; an unusually large parent can change bucket width; a public ID-only API can require an ID-to-location lookup. Treat these as design consequences to check, rather than forcing every product through a fixed irreversible sequence.

Write the resulting recommendation so another engineer can review it: the meaning of a row, its authority, its identity, the lookup or partition and sort order for each important operation, and the first size or traffic limit. State any accepted fan-out or delay. Detailed index tuning then belongs in chapters 7–10, query semantics in chapter 11, and public resource and pagination contracts in chapter 12.

For lifecycle, record the constraints that can invalidate the key choice: how long data and deduplication state remain, how a row is located after a key-layout change, and which copies must receive deletions. The migration and deletion procedures are taught in [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md).

<details><summary>A design has one unique ID for every row. Does that establish that its access patterns are supported?</summary>No. Identity locates one row only when the request supplies or can resolve that identity. A collection request may instead supply a parent, a state or a time range. Trace that request through the proposed routing and ordering. Add an appropriate lookup or consciously accept its scan and fan-out cost.</details>

<details><summary>A time-bucketed series stays small, but its current writes still throttle. Which decision should you revisit?</summary>The simultaneous write distribution from section 7. All current events still share the current interval, so shortening retention or removing old buckets does not divide those writes. Evaluate stable write shards if the operation can be distributed, including the read merge and placement-version costs.</details>

## Incidents

### A collection read slows as the shard count grows

Signal: one request fans out to more shards. Endpoint p99 rises while the individual shard latency remains stable.

<details><summary>Cause and fix</summary>The read's available values do not identify the base routing key, and its indexes are shard-local. Section 5 explains the mismatch. Evaluate a routed lookup for the operation, a different grouping, or an explicit bounded fan-out budget.</details>

### One value throttles while total capacity is available

Signal: bytes or requests concentrate on one entity, tenant or current interval.

<details><summary>Cause and fix</summary>The distribution is skewed. Section 7 separates retained size, hot reads and simultaneous writes, then chooses a remedy for the measured limit. Extra total capacity helps only if the chosen grouping can use it.</details>

### Scrolling skips or repeats equally timed rows

Signal: affected rows share the previous page's final timestamp.

<details><summary>Cause and fix</summary>The continuation boundary is not unique, or the predicate and sort directions disagree. Section 6 uses a total order and a cursor carrying every boundary component. Keep ordering fields stable or specify the behavior of a live traversal.</details>

### A primary-key lookup works but another path misses a recent write

Signal: a direct read contains the acknowledged message while a secondary read path temporarily omits it.

<details><summary>Cause and fix</summary>The read path uses a lagging replica or asynchronous projection. Section 3 requires a per-pattern freshness contract. Route reads requiring the committed version appropriately; projection maintenance is covered in the next chapter.</details>

## What this does not solve

Record the workload or guarantee that would trigger a design change. For the chat design, examples include a channel that exceeds the write budget of one group and a history endpoint that needs a dedicated read path to meet its p99 target.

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

The channel design now has two membership lookup orders. [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) asks which additional path to maintain and what happens when its answer falls behind.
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

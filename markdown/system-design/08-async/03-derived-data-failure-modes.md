# Derived Data: Failure Modes and Repair

## Beat 1: Why This Playbook Exists

You create derived data because the product needs fast reads.

An order-history page wants one quick lookup. A search page wants a document already shaped for filtering. A support dashboard wants orders grouped by status. A warehouse wants facts ready for aggregation.

So you build projections.

```mermaid
flowchart LR
  source["Source of truth<br/>PostgreSQL orders"] --> event["Change event"]
  event --> view1["orders_by_customer"]
  event --> view2["orders_by_status"]
  event --> view3["support_dashboard"]
```

The danger is that the source can be correct while a projection is wrong.

That is why this playbook exists. It is not about memorizing patterns like outbox, CDC, Kafka, retry queues, or reconciliation. Those are tools. The real job is simpler and harder:

> When the source changes, every derived view should either catch up, prove it is behind, or be repairable from the source.

We will use a concrete system:

```text
Language: Go
Source database: PostgreSQL
Event transport: Kafka-like log
Derived view: order_history_by_customer
```

The first failure starts with code that looks reasonable.

```go
func CreateOrder(ctx context.Context, db *sql.DB, producer Producer, order Order) error {
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()

	if _, err := tx.ExecContext(ctx, `
		INSERT INTO orders (order_id, customer_id, status, created_at)
		VALUES ($1, $2, $3, now())
	`, order.ID, order.CustomerID, "PAID"); err != nil {
		return err
	}

	for _, item := range order.Items {
		if _, err := tx.ExecContext(ctx, `
			INSERT INTO order_items (order_id, product_id, quantity, price_at_purchase)
			VALUES ($1, $2, $3, $4)
		`, order.ID, item.ProductID, item.Quantity, item.PriceAtPurchase); err != nil {
			return err
		}
	}

	if err := tx.Commit(); err != nil {
		return err
	}

	return producer.Publish(ctx, "orders", OrderCreated{
		OrderID:    order.ID,
		CustomerID: order.CustomerID,
	})
}
```

The code writes to PostgreSQL, commits, then publishes `OrderCreated`.

It feels clean.

But there is a tiny gap after `tx.Commit()` and before `producer.Publish()`.

```mermaid
sequenceDiagram
  participant App
  participant PG as PostgreSQL
  participant Kafka
  App->>PG: BEGIN
  App->>PG: INSERT orders, order_items
  App->>PG: COMMIT succeeds
  App--xKafka: crash before Publish
```

PostgreSQL now contains the order.

Kafka never receives the event.

The derived view never updates.

```text
orders says: O-1001 exists.
order_history_by_customer says: O-1001 does not exist.
```

That is the first production-grade lesson:

> A successful source write and a missing event is worse than a failed request. The system now contains a silent disagreement.

The easy answer is "just retry publish."

That is not enough. The process may crash. The machine may die. The deploy may kill the container. The Kafka client may time out after the event was actually accepted. The app may return 500 while the database commit already succeeded.

This is why staff engineers distrust dual writes.

```text
Dual write = update two durable systems without one shared transaction boundary.
```

PostgreSQL and Kafka do not normally share one transaction. PostgreSQL can commit while Kafka does not know. Kafka can accept an event while the app does not know. Retrying can create duplicates. Not retrying can lose events.

The fix is not "be careful." The fix is to move the event record into the same transaction as the source write.

That is the transactional outbox pattern.

```mermaid
sequenceDiagram
  participant App
  participant PG as PostgreSQL
  participant Publisher
  participant Kafka
  App->>PG: BEGIN
  App->>PG: INSERT orders, order_items
  App->>PG: INSERT outbox_events
  App->>PG: COMMIT
  Publisher->>PG: read unpublished outbox row
  Publisher->>Kafka: publish OrderCreated
  Publisher->>PG: mark published
```

Now the app transaction writes both the business fact and the intent to publish.

```sql
CREATE TABLE outbox_events (
  event_id UUID PRIMARY KEY,
  aggregate_type TEXT NOT NULL,
  aggregate_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  payload JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  published_at TIMESTAMPTZ
);
```

The Go write path changes:

```go
func CreateOrder(ctx context.Context, db *sql.DB, order Order) error {
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()

	if _, err := tx.ExecContext(ctx, `
		INSERT INTO orders (order_id, customer_id, status, created_at)
		VALUES ($1, $2, $3, now())
	`, order.ID, order.CustomerID, "PAID"); err != nil {
		return err
	}

	for _, item := range order.Items {
		if _, err := tx.ExecContext(ctx, `
			INSERT INTO order_items (order_id, product_id, quantity, price_at_purchase)
			VALUES ($1, $2, $3, $4)
		`, order.ID, item.ProductID, item.Quantity, item.PriceAtPurchase); err != nil {
			return err
		}
	}

	payload, err := json.Marshal(OrderCreated{
		OrderID:    order.ID,
		CustomerID: order.CustomerID,
	})
	if err != nil {
		return err
	}

	if _, err := tx.ExecContext(ctx, `
		INSERT INTO outbox_events (event_id, aggregate_type, aggregate_id, event_type, payload)
		VALUES ($1, $2, $3, $4, $5)
	`, uuid.NewString(), "order", order.ID, "OrderCreated", payload); err != nil {
		return err
	}

	return tx.Commit()
}
```

Now there is no moment where the order exists but the intent to publish does not.

If the transaction commits, both rows exist.

If the transaction rolls back, neither exists.

The publisher can crash and restart. The Kafka broker can be down. The deploy can interrupt the process. The outbox row remains in PostgreSQL until a publisher successfully handles it.

That changes the failure from silent data loss to delayed delivery.

```text
Bad failure: order committed, event lost forever.
Better failure: order committed, event waiting in outbox, projection is behind but repairable.
```

That difference is the soul of the repair playbook.

We are not trying to make failures impossible. We are trying to make failures observable, retryable, and repairable.

## Beat 2: The Outbox Publisher That Still Fails

The outbox fixed the first bug: the order and event intent now commit together.

But the event is still sitting in PostgreSQL. Something has to publish it.

The naive publisher is simple:

```go
func PublishOutbox(ctx context.Context, db *sql.DB, producer Producer) error {
	rows, err := db.QueryContext(ctx, `
		SELECT event_id, event_type, payload
		FROM outbox_events
		WHERE published_at IS NULL
		ORDER BY created_at
		LIMIT 100
	`)
	if err != nil {
		return err
	}
	defer rows.Close()

	for rows.Next() {
		var event OutboxEvent
		if err := rows.Scan(&event.ID, &event.Type, &event.Payload); err != nil {
			return err
		}

		if err := producer.Publish(ctx, "orders", event); err != nil {
			return err
		}

		if _, err := db.ExecContext(ctx, `
			UPDATE outbox_events
			SET published_at = now()
			WHERE event_id = $1
		`, event.ID); err != nil {
			return err
		}
	}

	return rows.Err()
}
```

This works until you run two publishers.

Both can read the same unpublished row. Both can publish it. Both can mark it published.

```mermaid
sequenceDiagram
  participant P1 as Publisher 1
  participant P2 as Publisher 2
  participant PG as PostgreSQL
  participant Kafka
  P1->>PG: SELECT unpublished E1
  P2->>PG: SELECT unpublished E1
  P1->>Kafka: publish E1
  P2->>Kafka: publish E1 again
  P1->>PG: mark E1 published
  P2->>PG: mark E1 published
```

That duplicate is not a rare edge case. It is the normal shape of distributed work unless you design against it.

The practical PostgreSQL move is to claim rows inside a transaction using row locks:

```sql
SELECT event_id, event_type, payload
FROM outbox_events
WHERE published_at IS NULL
ORDER BY created_at
LIMIT 100
FOR UPDATE SKIP LOCKED;
```

`FOR UPDATE` locks the selected rows.

`SKIP LOCKED` tells other workers to skip rows already locked by another worker instead of waiting.

That gives multiple publishers a clean work-sharing pattern:

```mermaid
flowchart LR
  pg["outbox_events"] --> p1["Publisher 1<br/>claims rows 1-100"]
  pg --> p2["Publisher 2<br/>skips locked<br/>claims rows 101-200"]
  pg --> p3["Publisher 3<br/>skips locked<br/>claims rows 201-300"]
```

The worker now looks more like this:

```go
func PublishBatch(ctx context.Context, db *sql.DB, producer Producer) error {
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()

	rows, err := tx.QueryContext(ctx, `
		SELECT event_id, event_type, payload
		FROM outbox_events
		WHERE published_at IS NULL
		ORDER BY created_at
		LIMIT 100
		FOR UPDATE SKIP LOCKED
	`)
	if err != nil {
		return err
	}

	events, err := scanOutboxEvents(rows)
	if err != nil {
		return err
	}

	for _, event := range events {
		if err := producer.Publish(ctx, "orders", event); err != nil {
			return err
		}

		if _, err := tx.ExecContext(ctx, `
			UPDATE outbox_events
			SET published_at = now()
			WHERE event_id = $1
		`, event.ID); err != nil {
			return err
		}
	}

	return tx.Commit()
}
```

This is better, but still not perfect.

The publisher is holding a PostgreSQL transaction open while calling Kafka. That can be bad if Kafka is slow, because the database locks stay open.

So in production, many teams split claiming from publishing:

```text
1. Claim rows quickly in PostgreSQL.
2. Commit the claim.
3. Publish outside the database transaction.
4. Mark published after publish succeeds.
```

That needs a few more columns:

```sql
ALTER TABLE outbox_events
ADD COLUMN claimed_at TIMESTAMPTZ,
ADD COLUMN claim_id UUID,
ADD COLUMN attempts INT NOT NULL DEFAULT 0,
ADD COLUMN last_error TEXT;
```

Claim rows:

```sql
UPDATE outbox_events
SET claim_id = $1,
    claimed_at = now(),
    attempts = attempts + 1
WHERE event_id IN (
  SELECT event_id
  FROM outbox_events
  WHERE published_at IS NULL
    AND (claimed_at IS NULL OR claimed_at < now() - interval '5 minutes')
  ORDER BY created_at
  LIMIT 100
  FOR UPDATE SKIP LOCKED
)
RETURNING event_id, event_type, payload;
```

Now a crashed publisher does not own the rows forever. After the claim timeout, another worker can reclaim them.

But notice the unavoidable truth:

```mermaid
sequenceDiagram
  participant Pub as Publisher
  participant Kafka
  participant PG as PostgreSQL
  Pub->>Kafka: publish E1 succeeds
  Pub--xPG: crashes before marking published
  Note over PG: E1 still looks unpublished
  Pub->>Kafka: another worker later publishes E1 again
```

The outbox can prevent lost events.

It cannot guarantee that consumers see an event only once.

That is why the downstream projector must be idempotent. The publisher should try to reduce duplicates, but the consumer must survive them.

The operational contract for the publisher is:

| Concern | Practical move |
|---|---|
| Multiple workers | `FOR UPDATE SKIP LOCKED` or claim IDs. |
| Worker crash | Claim timeout and retry. |
| Poison event | Attempt count, last error, dead-letter state. |
| Kafka outage | Backoff, retry, alert on oldest unpublished age. |
| Duplicate publish | Stable `event_id`, idempotent consumers. |
| Unbounded table growth | Archive or delete published rows after retention. |

The most useful metric is not "publisher is running."

The useful metric is:

```text
oldest_unpublished_event_age_seconds
```

If that number grows, your projections are falling behind.

Also track:

```text
outbox_unpublished_count
outbox_publish_attempts_total
outbox_publish_failures_total
outbox_dead_letter_count
```

The unspoken truth: the outbox pattern moves the hard problem. It turns lost events into a queueing, retry, and idempotency problem. That is a much better problem, but it is still a problem.

## Beat 3: The Idempotent Projector

The publisher can publish the same event twice.

So the projector must treat duplicates as normal.

Our read model is:

```sql
CREATE TABLE order_history_by_customer (
  customer_id TEXT NOT NULL,
  order_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL,
  items JSONB NOT NULL,
  total_cents BIGINT NOT NULL,
  source_version BIGINT NOT NULL,
  last_event_id UUID NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (customer_id, order_id)
);

CREATE INDEX idx_order_history_customer_recent
ON order_history_by_customer (customer_id, created_at DESC);
```

The primary key says one customer can have many orders, but each order appears once for that customer.

That key is the first idempotency tool.

Bad projector:

```go
func HandleOrderCreated(ctx context.Context, db *sql.DB, event OrderCreatedEvent) error {
	_, err := db.ExecContext(ctx, `
		INSERT INTO order_history_by_customer (
			customer_id, order_id, created_at, status, items, total_cents,
			source_version, last_event_id
		)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
	`, event.CustomerID, event.OrderID, event.CreatedAt, event.Status, event.ItemsJSON,
		event.TotalCents, event.Version, event.EventID)
	return err
}
```

If the event arrives twice, the second insert fails with a duplicate key error. That may sound safe, but it turns harmless duplicates into noisy failures and retries.

Better projector:

```go
func HandleOrderCreated(ctx context.Context, db *sql.DB, event OrderCreatedEvent) error {
	_, err := db.ExecContext(ctx, `
		INSERT INTO order_history_by_customer (
			customer_id, order_id, created_at, status, items, total_cents,
			source_version, last_event_id
		)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
		ON CONFLICT (customer_id, order_id)
		DO UPDATE SET
			status = EXCLUDED.status,
			items = EXCLUDED.items,
			total_cents = EXCLUDED.total_cents,
			source_version = EXCLUDED.source_version,
			last_event_id = EXCLUDED.last_event_id,
			updated_at = now()
		WHERE order_history_by_customer.source_version < EXCLUDED.source_version
	`, event.CustomerID, event.OrderID, event.CreatedAt, event.Status, event.ItemsJSON,
		event.TotalCents, event.Version, event.EventID)
	return err
}
```

This projector has two safety properties:

```text
Same event twice -> same final row.
Older event after newer event -> ignored.
```

That is idempotency plus versioning.

```mermaid
sequenceDiagram
  participant Log
  participant Projector
  participant View as order_history_by_customer
  Log->>Projector: OrderUpdated v3 SHIPPED
  Projector->>View: upsert if source_version < 3
  Log->>Projector: OrderUpdated v2 PAID arrives late
  Projector->>View: ignore because stored version is 3
```

The `WHERE` clause is the quiet hero:

```sql
WHERE order_history_by_customer.source_version < EXCLUDED.source_version
```

Without it, an older `PAID` event could overwrite a newer `SHIPPED` event.

That bug is common because message brokers usually promise ordering only within a partition, and real systems eventually change partitioning, retry events, replay historical data, or process multiple event types.

There is another practical question: where does `source_version` come from?

For an order, it can be:

```text
orders.version incremented on every order update
PostgreSQL xmin or WAL position in CDC-based designs
monotonic event sequence per aggregate
updated_at if you accept clock limitations
```

Prefer an explicit per-order version:

```sql
ALTER TABLE orders
ADD COLUMN version BIGINT NOT NULL DEFAULT 1;
```

When the order changes:

```sql
UPDATE orders
SET status = $2,
    version = version + 1
WHERE order_id = $1
RETURNING version;
```

Then include that version in the outbox event.

The projector can also keep a processed-event table, but use it carefully:

```sql
CREATE TABLE processed_events (
  event_id UUID PRIMARY KEY,
  processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Inside the projector transaction:

```go
func HandleEvent(ctx context.Context, db *sql.DB, event OrderCreatedEvent) error {
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()

	inserted, err := insertProcessedEvent(ctx, tx, event.EventID)
	if err != nil {
		return err
	}
	if !inserted {
		return tx.Commit()
	}

	if err := upsertOrderHistory(ctx, tx, event); err != nil {
		return err
	}

	return tx.Commit()
}
```

This helps when an event causes side effects that are not naturally idempotent. But do not rely only on `processed_events` if your event stream can contain different events for the same aggregate out of order. You still need version checks on the row you are updating.

The practical projector contract is:

| Risk | Projector defense |
|---|---|
| Same event delivered twice | Stable event ID, upsert, optional `processed_events`. |
| Older event arrives late | `source_version` compare-before-write. |
| Projector crashes mid-write | Database transaction around processed marker and view update. |
| Bad payload | Dead-letter queue with alert and replay path. |
| Schema evolves | Versioned event payloads and backward-compatible readers. |
| View logic has a bug | Replay from source or event log into a rebuilt table. |

The unspoken truth: idempotency is not a library feature. It is a property of your keys, versions, and writes.

## Beat 4: Lag, Drift, And Reconciliation

An idempotent projector is necessary, but it is not enough.

You still need to answer two production questions:

```text
How far behind is the view?
Is the view correct?
```

Those are different questions.

```mermaid
flowchart TB
  projection["Derived view health"] --> lag["Lag<br/>behind but may become correct"]
  projection --> drift["Drift<br/>wrong until repaired"]
```

Lag is normal.

Drift is dangerous.

### Lag

Lag means the source has changed, but the projection has not processed the change yet.

Example:

```text
orders.status = SHIPPED
order_history_by_customer.status = PAID
```

If the `SHIPPED` event is still waiting in the log, the projection is behind. That may be acceptable if the page allows a few seconds of staleness.

You measure lag with offsets or timestamps:

```text
oldest_unprocessed_event_age_seconds
consumer_group_lag_messages
projection_last_processed_event_time
projection_last_processed_lsn
```

A practical projector should store its checkpoint:

```sql
CREATE TABLE projection_checkpoints (
  projection_name TEXT PRIMARY KEY,
  last_event_time TIMESTAMPTZ,
  last_event_id UUID,
  last_source_version BIGINT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Then your alert can say:

```text
order_history_by_customer is 14 minutes behind.
```

That is much better than:

```text
something feels stale.
```

### Drift

Drift means the projection does not match the source, and waiting will not fix it.

Example:

```text
orders.status = SHIPPED
order_history_by_customer.status = PAID
event already processed
```

This can happen because of a projector bug, a bad migration, a manual patch, an out-of-order write without version checks, or a historical backfill overwriting newer data.

Lag is a queue problem.

Drift is a correctness problem.

You find drift by comparing the source against the projection.

```mermaid
flowchart LR
  source["Source tables"] --> expected["Recompute expected view row"]
  view["Derived view"] --> actual["Read actual view row"]
  expected --> compare["Compare"]
  actual --> compare
  compare --> repair["Repair mismatch"]
```

For order history, a reconciliation query might sample recently changed orders:

```sql
SELECT order_id, customer_id, status, version
FROM orders
WHERE updated_at >= now() - interval '1 hour'
ORDER BY updated_at DESC
LIMIT 1000;
```

For each order, the reconciler recomputes what the projection should contain:

```go
func ReconcileOrderHistory(ctx context.Context, db *sql.DB, orderID string) error {
	expected, err := LoadExpectedOrderHistoryRow(ctx, db, orderID)
	if err != nil {
		return err
	}

	actual, err := LoadProjectedOrderHistoryRow(ctx, db, expected.CustomerID, expected.OrderID)
	if errors.Is(err, sql.ErrNoRows) {
		return UpsertOrderHistory(ctx, db, expected)
	}
	if err != nil {
		return err
	}

	if actual.SourceVersion == expected.SourceVersion && actual.Hash == expected.Hash {
		return nil
	}

	return UpsertOrderHistory(ctx, db, expected)
}
```

The `Hash` is a practical trick. Store a stable hash of the projected payload so comparison is cheap:

```sql
ALTER TABLE order_history_by_customer
ADD COLUMN projection_hash TEXT NOT NULL DEFAULT '';
```

When the projector writes the view, compute the same hash from deterministic fields:

```text
hash(customer_id, order_id, status, items, total_cents, source_version)
```

Now reconciliation can compare versions and hashes instead of manually checking every column.

### Repair

Repair should be boring.

That means the repair path uses the same write path as the projector:

```text
source -> expected projection row -> idempotent upsert
```

Do not create a special manual patch path unless you absolutely must. Special patch paths become untested second systems.

A practical repair loop:

```text
1. Scan recently changed source rows.
2. Recompute expected projection rows.
3. Compare expected vs actual.
4. Upsert mismatches through the same projector function.
5. Emit drift metrics.
6. Page only when drift count or drift age crosses a threshold.
```

The staff-level metrics:

| Metric | Meaning |
|---|---|
| `projection_lag_seconds` | How stale the view may be. |
| `projection_drift_count` | How many sampled rows disagree. |
| `projection_oldest_drift_age_seconds` | How long the oldest known mismatch has existed. |
| `projection_repair_attempts_total` | Whether repair is active. |
| `projection_repair_failures_total` | Whether repair is stuck. |
| `projection_rebuild_duration_seconds` | How long full rebuilds take. |

The unspoken truth: if you do not measure drift, you are only measuring whether the pipeline is busy, not whether the answer is correct.

## Beat 5: Backfill Without Breaking Production

Backfill is when a projection design becomes real.

You have a new read model:

```text
order_history_by_customer_v2
```

It needs every historical order, not just new orders created after the deploy.

The dangerous version is:

```text
Create new table.
Run a huge script over all orders.
Switch traffic when the script ends.
Hope no live updates raced with the script.
```

That hope is where bugs hide.

The safe version has a timeline:

```mermaid
flowchart LR
  create["Create v2 table"] --> live["Start live projection"]
  live --> backfill["Backfill old rows"]
  backfill --> compare["Compare v1 vs v2"]
  compare --> shadow["Shadow reads"]
  shadow --> cutover["Gradual cutover"]
  cutover --> cleanup["Cleanup old path"]
```

The key is that live updates and historical backfill overlap safely.

### Step 1: Create The New Table

Create the new projection without changing readers yet.

```sql
CREATE TABLE order_history_by_customer_v2 (
  customer_id TEXT NOT NULL,
  order_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL,
  items JSONB NOT NULL,
  total_cents BIGINT NOT NULL,
  source_version BIGINT NOT NULL,
  projection_hash TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (customer_id, order_id)
);

CREATE INDEX idx_order_history_v2_customer_recent
ON order_history_by_customer_v2 (customer_id, created_at DESC);
```

Readers still use the old path.

### Step 2: Start Live Projection First

Before scanning history, teach the projector to write new changes into v2.

```text
Order event -> v1 projector
Order event -> v2 projector
```

```mermaid
flowchart LR
  log["Order events"] --> v1["v1 projection"]
  log --> v2["v2 projection"]
  readers["Readers"] --> v1
```

This prevents the new table from falling further behind while backfill runs.

### Step 3: Capture A Watermark

Pick a point in the source timeline.

In PostgreSQL, that might be:

```sql
SELECT now() AS backfill_started_at;
```

Or, in a CDC system, it might be a WAL LSN:

```text
backfill_start_lsn = 0/16B6C50
```

The exact marker depends on the system. The purpose is the same:

```text
Backfill everything before this point.
Live projection handles everything after this point.
```

Without a watermark, you cannot reason about what the backfill covered.

### Step 4: Backfill In Small Batches

Do not run one giant transaction.

Batch by stable keys:

```sql
SELECT order_id
FROM orders
WHERE created_at < $1
  AND order_id > $2
ORDER BY order_id
LIMIT 1000;
```

For each order, reuse the same projector write path:

```go
func BackfillOrderHistoryV2(ctx context.Context, db *sql.DB, watermark time.Time) error {
	var afterOrderID string

	for {
		orderIDs, err := LoadOrderBatch(ctx, db, watermark, afterOrderID, 1000)
		if err != nil {
			return err
		}
		if len(orderIDs) == 0 {
			return nil
		}

		for _, orderID := range orderIDs {
			expected, err := LoadExpectedOrderHistoryRow(ctx, db, orderID)
			if err != nil {
				return err
			}
			if err := UpsertOrderHistoryV2(ctx, db, expected); err != nil {
				return err
			}
		}

		afterOrderID = orderIDs[len(orderIDs)-1]
	}
}
```

The important part is not the loop. The important part is that backfill calls the same idempotent upsert as live projection.

That makes this race safe:

```mermaid
sequenceDiagram
  participant Backfill
  participant Live as Live Projector
  participant V2
  Backfill->>V2: write order O-1001 version 2
  Live->>V2: write order O-1001 version 3
  Backfill->>V2: retries order O-1001 version 2
  V2-->>Backfill: ignored by version check
```

Version checks protect newer live updates from older backfill rows.

### Step 5: Compare Before Cutover

Do not switch readers just because the backfill completed.

Compare old and new behavior.

```text
For sampled customers:
read v1 result
read v2 result
normalize ordering and formatting
compare hashes
emit mismatch metric
```

Shadow reads are useful:

```go
func GetOrderHistory(ctx context.Context, customerID string) ([]OrderSummary, error) {
	v1, err := readOrderHistoryV1(ctx, customerID)
	if err != nil {
		return nil, err
	}

	go compareV2InBackground(ctx, customerID, v1)

	return v1, nil
}
```

Readers still return v1, but the system learns whether v2 agrees.

### Step 6: Cut Over Gradually

Use a flag:

```text
0 percent -> 1 percent -> 10 percent -> 50 percent -> 100 percent
```

Watch:

```text
p99 latency
error rate
projection lag
drift count
mismatch samples
support tickets
```

Keep the old path for a while. Rollback should be boring:

```text
flip flag back to v1
keep v2 projector running
repair v2
try again
```

The staff-level playbook:

| Risk | Protection |
|---|---|
| Backfill overloads source DB | Small batches, rate limit, read replicas when safe. |
| Backfill overwrites newer data | `source_version` compare-before-write. |
| Backfill misses rows | Watermark, checkpoint, completion audit. |
| New projection logic is wrong | Shadow reads and mismatch metrics. |
| Cutover causes user impact | Gradual rollout and fast rollback flag. |
| Old projection deleted too soon | Retain until v2 has survived real traffic. |

The unspoken truth: a backfill is a production migration, not a script. Treat it with the same suspicion you would give a schema migration on a hot table.

## Beat 6: CDC vs Outbox In Practice

The outbox pattern made the application write an explicit event row.

CDC takes a different route:

> Let the database tell us what changed.

CDC means **Change Data Capture**. In PostgreSQL, the source of those changes is the WAL, the write-ahead log.

The WAL exists because PostgreSQL must survive crashes. Before a change is considered durable, PostgreSQL records enough information in the WAL to replay it during recovery.

CDC reuses that fact.

```mermaid
flowchart LR
  app["App writes orders"] --> pg["PostgreSQL tables"]
  pg --> wal["WAL<br/>durable change log"]
  wal --> cdc["CDC connector<br/>logical decoding / Debezium"]
  cdc --> kafka["Kafka topic"]
  kafka --> projector["Projector"]
  projector --> view["order_history_by_customer"]
```

Instead of writing this yourself:

```sql
INSERT INTO outbox_events (...);
```

A CDC connector watches committed database changes and emits events like:

```json
{
  "table": "orders",
  "op": "update",
  "key": {"order_id": "O-1001"},
  "before": {"status": "PAID", "version": 2},
  "after": {"status": "SHIPPED", "version": 3}
}
```

That sounds cleaner, and sometimes it is.

But CDC and outbox solve slightly different problems.

### Outbox Produces Business Events

An outbox row can say exactly what the domain means:

```json
{
  "event_type": "OrderShipped",
  "order_id": "O-1001",
  "customer_id": "C-9",
  "version": 3
}
```

That is a business event. It says what happened in product language.

The application chose the name, payload, and semantics.

### CDC Produces Data Changes

CDC usually starts as a row-level change:

```text
orders.status changed from PAID to SHIPPED
```

That is a data event. It says what changed in storage language.

Downstream systems may need to interpret it:

```text
status PAID -> SHIPPED means OrderShipped
status PAID -> CANCELLED means OrderCancelled
```

That interpretation is not free. It moves domain logic into the connector, stream processor, or projector.

### The Practical Comparison

| Question | Outbox | CDC |
|---|---|---|
| Who defines the event shape? | Application. | Database change stream plus connector mapping. |
| Event meaning | Business-level by default. | Row-level by default. |
| App code changes | Must write outbox rows. | May avoid explicit event writes. |
| Coupling | Consumers depend on event contract. | Consumers can accidentally depend on table schema. |
| Backfill | Usually app/job-driven. | Can pair with snapshots and WAL position. |
| Operational burden | Outbox publisher. | CDC connector, replication slots, WAL retention, schema evolution. |
| Best fit | Domain events, explicit contracts, simple ownership. | Replicating tables, many consumers, database-first change stream. |

The hidden cost of CDC is operational.

In PostgreSQL, logical replication uses a replication slot. If the CDC connector stops consuming, PostgreSQL may retain WAL files needed by that slot.

That gives you an important metric:

```text
replication_slot_lag_bytes
```

If that grows too much, disk can fill.

CDC also needs a schema-evolution story. If a column is renamed, deleted, or changes type, downstream consumers may break unless the connector and event format handle compatibility.

So CDC is not magic. It trades application event-writing code for database-log infrastructure.

### CDC Plus Outbox

Many strong systems combine both ideas.

The app writes an outbox row in the same PostgreSQL transaction.

CDC streams the outbox table to Kafka.

```mermaid
sequenceDiagram
  participant App
  participant PG as PostgreSQL
  participant WAL
  participant Debezium
  participant Kafka
  App->>PG: INSERT orders
  App->>PG: INSERT outbox_events
  App->>PG: COMMIT
  PG->>WAL: committed rows recorded
  Debezium->>WAL: read logical changes
  Debezium->>Kafka: publish outbox event
```

This avoids building your own polling publisher, while keeping business-level event contracts.

The table still looks like outbox:

```sql
CREATE TABLE outbox_events (
  event_id UUID PRIMARY KEY,
  aggregate_type TEXT NOT NULL,
  aggregate_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  payload JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

But instead of a Go worker polling `published_at IS NULL`, Debezium or another CDC connector reads committed inserts from the WAL and publishes them.

That gives you this split:

```text
Application owns event meaning.
PostgreSQL owns atomic commit.
CDC owns extraction from database to log.
Projector owns derived-view update.
```

### When To Choose Which

Use an application outbox publisher when:

```text
You want fewer moving parts.
The team can operate a simple poller.
Event volume is moderate.
You want explicit control over publish retries and dead-letter handling.
```

Use CDC when:

```text
You already operate Kafka/connectors.
Many tables or services need change streams.
You want lower application coupling to publishing.
You need snapshot plus streaming workflows.
You can monitor replication slot lag and schema compatibility.
```

Use CDC over an outbox table when:

```text
You still want business events, but do not want custom polling publisher code.
```

The staff-level answer is:

> Outbox solves atomicity between source write and event intent. CDC solves reliable extraction of committed database changes. They are not enemies. Often the best design is an outbox table extracted by CDC.

The unspoken truth: CDC can make event delivery look automatic, but it does not remove the need for event contracts, idempotent consumers, lag monitoring, and replay.

## Beat 7: Ordering, Partitioning, And Versions

People often say:

> Kafka preserves order.

That sentence is incomplete.

Kafka preserves order **inside a partition**.

If two events land in different partitions, Kafka gives you no global ordering between them.

```mermaid
flowchart LR
  e1["Order O-1001<br/>v2 PAID"] --> p1["Partition 3"]
  e2["Order O-1001<br/>v3 SHIPPED"] --> p2["Partition 7"]
  p1 --> c1["Consumer A"]
  p2 --> c2["Consumer B"]
```

If `PAID` and `SHIPPED` for the same order go to different partitions, they can be processed out of order.

That is how a projection can move backward:

```text
1. Projector writes SHIPPED version 3.
2. Late PAID version 2 arrives.
3. Bad projector overwrites status back to PAID.
```

There are two defenses.

First, choose the partition key so events for the same aggregate go to the same partition.

```text
Kafka key = order_id
```

That makes all events for `O-1001` land in the same partition.

```mermaid
flowchart LR
  o1["O-1001 v1 CREATED"] --> key["key: O-1001"]
  o2["O-1001 v2 PAID"] --> key
  o3["O-1001 v3 SHIPPED"] --> key
  key --> p["Partition 3<br/>ordered per order"]
```

Second, still include a version and compare before writing.

Partition ordering reduces disorder. It does not eliminate every stale-write path.

Events can be replayed. Backfills can run. Bugs can duplicate old events. A consumer can process multiple topics. A manual repair can re-drive historical messages.

So the projector still needs this guard:

```sql
ON CONFLICT (customer_id, order_id)
DO UPDATE SET
  status = EXCLUDED.status,
  source_version = EXCLUDED.source_version,
  updated_at = now()
WHERE order_history_by_customer.source_version < EXCLUDED.source_version;
```

The partition key decides processing locality.

The version decides truth freshness.

```text
Partition key: try to process related events in order.
Source version: prevent older facts from overwriting newer facts.
```

The key choice has tradeoffs.

| Kafka key | Benefit | Risk |
|---|---|---|
| `order_id` | Correct per-order ordering. | Hot order is unlikely, but one order's events stay serial. |
| `customer_id` | Customer-level ordering. | High-volume customers can become hot partitions. |
| random key | Great distribution. | No per-aggregate ordering. |
| `tenant_id` | Tenant-local ordering. | Large tenant can dominate one partition. |

For order lifecycle events, `order_id` is usually the right key.

For customer timeline events, `customer_id` may be right.

For analytics firehose events, random or sharded keys may be fine if downstream aggregation is versioned and commutative.

The staff move is to say the boundary explicitly:

```text
I only need ordering per order, so I key the event stream by order_id. I do not rely on global ordering. The projector also stores source_version so replayed or late events cannot move the view backward.
```

One more trap: multiple event types can break your mental model.

```text
OrderPaid(order_id=O-1001, version=2)
OrderAddressChanged(order_id=O-1001, version=3)
OrderShipped(order_id=O-1001, version=4)
```

If all three update the same projection row, they need one version sequence for the order, not separate counters per event type. Otherwise a late address event might overwrite status fields or a late status event might overwrite address fields.

A practical pattern is to project from the full current aggregate state:

```text
Event says order changed.
Projector loads current order state by order_id.
Projector writes projection row with current version.
```

This costs an extra source read but avoids trying to merge partial event payloads perfectly.

Use it when correctness matters more than maximum projector throughput.

The unspoken truth: ordering is not a broker feature you "turn on." It is a contract between event key, aggregate boundary, consumer concurrency, and versioned writes.

## Beat 8: Dead Letters And Poison Events

Some events will not succeed if you retry them 10,000 times.

Examples:

```text
Payload is invalid JSON.
Required field is missing.
Event uses an old schema the projector no longer understands.
Referenced customer does not exist.
Projection code panics for one rare product type.
Database constraint rejects the row.
```

That kind of event is a **poison event**.

If the consumer keeps retrying it forever, the whole partition can get stuck behind one bad message.

```mermaid
flowchart LR
  e1["good event"] --> poison["poison event"]
  poison --> e3["good event waiting behind it"]
  e3 --> e4["more good events waiting"]
```

You need a way to stop the bleeding without pretending the event does not matter.

That is what a dead-letter path is for.

```mermaid
flowchart TB
  event["Event"] --> process["Projector"]
  process -->|success| view["Derived view"]
  process -->|retryable failure| retry["Retry with backoff"]
  retry --> process
  process -->|too many failures| dlq["Dead-letter table / topic"]
  dlq --> repair["Human or automated repair"]
  repair --> redrive["Re-drive"]
  redrive --> process
```

The rule is:

> Never drop a poison event silently. Quarantine it with enough context to fix and replay it.

For a PostgreSQL-backed projector, a dead-letter table can be boring:

```sql
CREATE TABLE projection_dead_letters (
  dead_letter_id UUID PRIMARY KEY,
  projection_name TEXT NOT NULL,
  event_id UUID NOT NULL,
  event_type TEXT NOT NULL,
  aggregate_id TEXT NOT NULL,
  payload JSONB NOT NULL,
  error_class TEXT NOT NULL,
  error_message TEXT NOT NULL,
  attempts INT NOT NULL,
  first_failed_at TIMESTAMPTZ NOT NULL,
  last_failed_at TIMESTAMPTZ NOT NULL,
  resolved_at TIMESTAMPTZ,
  resolution_note TEXT
);
```

The consumer decides whether an error is retryable.

```go
func HandleWithDeadLetter(ctx context.Context, db *sql.DB, event Event) error {
	const maxAttempts = 10

	for attempt := 1; attempt <= maxAttempts; attempt++ {
		err := project(ctx, db, event)
		if err == nil {
			return nil
		}

		if !IsRetryable(err) {
			return WriteDeadLetter(ctx, db, event, err, attempt)
		}

		time.Sleep(backoff(attempt))
	}

	return WriteDeadLetter(ctx, db, event, ErrRetryLimitExceeded, maxAttempts)
}
```

Retryable errors are usually temporary:

```text
database connection reset
lock timeout
rate limit
dependent service temporarily unavailable
```

Non-retryable errors are usually semantic:

```text
missing required field
unknown enum value
invalid schema version
foreign key cannot be resolved
payload cannot be decoded
```

The hard part is that some errors look temporary but are really semantic. For example, "customer not found" may mean the customer event is delayed, or it may mean the order event is corrupt.

That is why the dead-letter row must contain the full payload, the aggregate ID, the error, and the projection name.

A good dead-letter workflow has four states:

```text
open -> investigating -> fixed -> redriven
```

Sometimes the fix is code:

```text
Projector did not understand schema version 2.
Deploy projector that handles version 2.
Re-drive the dead-lettered events.
```

Sometimes the fix is data:

```text
Customer row was missing due to an earlier migration.
Repair customer source row.
Re-drive affected order events.
```

Sometimes the fix is a decision:

```text
Old event type is no longer meaningful.
Mark dead letter resolved with a documented reason.
```

Re-drive should be explicit and idempotent.

```go
func RedriveDeadLetter(ctx context.Context, db *sql.DB, deadLetterID string) error {
	dl, err := LoadDeadLetter(ctx, db, deadLetterID)
	if err != nil {
		return err
	}
	if dl.ResolvedAt.Valid {
		return nil
	}

	event, err := DecodeEvent(dl.EventType, dl.Payload)
	if err != nil {
		return err
	}

	if err := project(ctx, db, event); err != nil {
		return err
	}

	return MarkDeadLetterResolved(ctx, db, deadLetterID, "redriven successfully")
}
```

Because the projector is idempotent, re-driving is safe. If the event was already applied, the upsert and version check should land in the same final state.

The operational signals:

| Metric | Why it matters |
|---|---|
| `projection_dead_letter_count` | Current unresolved poison events. |
| `projection_dead_letter_oldest_age_seconds` | How long the oldest poison event has waited. |
| `projection_retry_attempts_total` | Whether temporary failures are spiking. |
| `projection_redrive_success_total` | Whether repair workflow works. |
| `projection_redrive_failure_total` | Whether dead letters stay stuck. |

The runbook should answer:

```text
How do I inspect a dead-letter payload?
How do I find all dead letters for one aggregate?
How do I know whether the source row is valid?
How do I deploy a projector fix safely?
How do I re-drive one event?
How do I re-drive a filtered batch?
Who can mark an event resolved without re-drive?
```

The unspoken truth: a dead-letter queue is not a trash can. It is a hospital waiting room. Every event in it needs diagnosis, treatment, or a documented decision.

## Beat 9: End-To-End Walkthrough

Now trace one order through the whole system.

The order is `O-1001`.

The customer is `C-9`.

The read model is `order_history_by_customer`.

```mermaid
flowchart LR
  app["Go API"] --> pg["PostgreSQL<br/>orders + outbox"]
  pg --> cdc["Publisher or CDC"]
  cdc --> log["Kafka topic"]
  log --> projector["Idempotent projector"]
  projector --> view["order_history_by_customer"]
  view --> page["Customer order history page"]
  view --> reconcile["Reconciler"]
  reconcile --> pg
```

### Step 1: The Source Write

The API receives a checkout request.

It writes the order, order items, and outbox event in one PostgreSQL transaction.

```text
orders: O-1001, customer=C-9, status=PAID, version=1
order_items: O-1001, P-1, quantity=1, price=$20
outbox_events: E-1, OrderCreated, aggregate=O-1001, version=1
```

If this transaction commits, the event intent exists.

If it rolls back, neither the order nor the event exists.

That removes the first silent-loss bug.

### Step 2: The Publish Path

The publisher claims `E-1`.

It publishes to Kafka.

Then it tries to mark the outbox row as published.

Failure case:

```text
Kafka publish succeeds.
Publisher crashes before marking published.
```

The event may be published again later.

That is acceptable because the projector is idempotent.

The system chose duplicate possibility over event loss.

```text
Lost event: projection never catches up.
Duplicate event: projection handles same event twice and lands in same state.
```

That is the correct trade.

### Step 3: The Event Key

The event is written to Kafka with:

```text
key = order_id = O-1001
```

That keeps lifecycle events for the same order in one partition.

```text
O-1001 v1 CREATED
O-1001 v2 PAID
O-1001 v3 SHIPPED
```

They should be processed in order within that partition.

But the projector still stores `source_version`, because replay and repair can bring old events back.

Ordering is a helpful property. Versioning is the final guard.

### Step 4: The Projection Write

The projector consumes `OrderCreated`.

It writes the read model:

```text
customer_id=C-9
order_id=O-1001
status=PAID
source_version=1
last_event_id=E-1
```

If it sees `E-1` again, the upsert lands in the same state.

If it later sees an old version after a newer one, the version check rejects the stale write.

```mermaid
sequenceDiagram
  participant Log
  participant Projector
  participant View
  Log->>Projector: E-1 OrderCreated v1
  Projector->>View: upsert O-1001 v1
  Log->>Projector: E-1 duplicate
  Projector->>View: same final row
  Log->>Projector: old event v0
  Projector->>View: ignored by version check
```

### Step 5: The Page Reads

The customer opens order history.

The page reads:

```text
PK = customer_id C-9
ORDER BY created_at DESC
LIMIT 50
```

This is fast because the projection is shaped for the read.

But it may be stale.

So the product promise must be clear:

```text
Order history may lag source-of-truth order state by up to N seconds.
```

If the product needs read-your-write after checkout, the API can temporarily read from the source or return the created order directly in the checkout response.

Do not pretend an async projection is instantly consistent unless you built a path that makes it so.

### Step 6: Lag Alert

Kafka is slow for 20 minutes.

The projection is not wrong yet. It is behind.

Metrics show:

```text
oldest_unpublished_event_age_seconds = 1200
projection_lag_seconds = 1180
consumer_group_lag_messages = 250000
```

The alert should say:

```text
order_history_by_customer projection is 19 minutes behind.
```

The operator asks:

```text
Is the source healthy?
Is the log accepting events?
Are projectors running?
Is one poison event blocking a partition?
Is lag decreasing after scaling consumers?
```

Lag is an operations problem first.

### Step 7: Drift Detection

Later, a bug is found: shipped orders for one product category were projected with the wrong total.

The pipeline is caught up, but the view is wrong.

That is drift.

The reconciler samples changed orders, recomputes expected projection rows from source tables, compares hashes, and repairs mismatches through the same idempotent upsert.

```text
source row -> expected projection row -> compare hash -> upsert if mismatch
```

Repair does not invent a third write path.

It reuses the projector's write logic.

### Step 8: Poison Event

One event has a schema version the projector cannot decode.

Retrying blocks the partition.

After the retry budget, the event moves to `projection_dead_letters`.

The dead-letter row includes:

```text
event_id
aggregate_id = O-1001
event_type
payload
error_class
error_message
attempts
timestamps
```

An engineer deploys a projector fix and re-drives the event.

Because the projector is idempotent and versioned, re-drive is safe.

### Step 9: Backfill A New View

A month later, the team adds `order_history_by_customer_v2`.

They do not run a giant script and flip traffic blindly.

They:

```text
1. Create v2.
2. Start live projection into v2.
3. Capture a watermark.
4. Backfill old orders in batches.
5. Compare v1 and v2.
6. Shadow read.
7. Cut over gradually.
8. Keep rollback.
```

Same principle again: make the migration observable, retryable, and reversible.

### The Whole System In One Picture

```mermaid
flowchart TB
  source["PostgreSQL source<br/>orders, order_items"] --> outbox["outbox_events<br/>same transaction"]
  outbox --> publish["Publisher or CDC"]
  publish --> log["Kafka topic<br/>keyed by order_id"]
  log --> project["Projector<br/>idempotent + versioned"]
  project --> view["order_history_by_customer"]
  view --> reads["Fast customer reads"]

  log --> dlq["Dead letters<br/>poison events"]
  dlq --> redrive["Fix + re-drive"]
  redrive --> project

  source --> recon["Reconciler<br/>compare expected vs actual"]
  recon --> view

  source --> backfill["Backfill<br/>batched + watermarked"]
  backfill --> view
```

The staff-level invariant:

> Every derived view is allowed to be temporarily stale, but it must not be silently wrong forever.

That is the whole repair playbook in one sentence.

# Databases in Go — An Interview-Ready Deep Dive

> Thesis: Go's data-access story has two layers. The **standard library** gives you `database/sql` — a thin, driver-agnostic contract for *relational* databases built around a connection **pool** you rarely see but always pay for. Everything else (Postgres-native drivers, MongoDB, Redis) lives **outside** the standard library and brings its own client object. Learn the `database/sql` mental model once — pool, `Query` vs `Exec`, `Scan`, `context`, `Tx` — and 80% of every other client maps onto it.

This note walks five stores you are likely to be asked about, in order of how much they share machinery:

1. **PostgreSQL** — the reference relational DB; we use it to teach `database/sql` *and* the native `pgx` driver.
2. **MySQL** — same `database/sql` contract, different dialect and driver gotchas.
3. **SQLite** — embedded, single-file, single-writer; great for tests and edge apps.
4. **MongoDB** — document store with the official driver and BSON.
5. **Redis** — in-memory key/value with `go-redis`, pipelines, and Lua.

Throughout, watch for three markers:

- **💡 Tip** — makes the code cleaner, safer, or faster.
- **🪤 Trap** — the thing that bites you in code review or production (and in interviews).
- **🎤 Interview** — a question you should be able to answer cold.

---

## 0. The One Mental Model: `database/sql`

Before any specific database, internalize this. `database/sql` is **not** a driver and **not** an ORM. It is an interface (`database/sql/driver`) plus a connection-pool manager. You import the package for the API and a **driver** for the wire protocol — the driver registers itself in its `init()`, which is why you see the blank import:

```go
import (
    "database/sql"
    _ "github.com/jackc/pgx/v5/stdlib" // driver registers under the name "pgx"
)
```

The single most misunderstood fact:

> `sql.DB` is **not a connection**. It is a **pool** of connections, safe for concurrent use by many goroutines. You open it **once** at startup and share the `*sql.DB` everywhere.

```go
db, err := sql.Open("pgx", dsn) // does NOT connect yet — lazy
if err != nil { /* only bad DSN/driver-name errors */ }
defer db.Close()

if err := db.Ping(); err != nil { // THIS actually connects
    log.Fatal(err)
}
```

🪤 **Trap.** `sql.Open` does not talk to the database. It validates arguments and prepares the pool. A wrong password surfaces on the first `Ping`/`Query`, not on `Open`. Interviewers love this one.

🪤 **Trap.** Calling `sql.Open` per request and never closing it leaks connections and file descriptors until the process dies. Open once, store the `*sql.DB`, pass it down (or hang it on a struct).

### Pool tuning — the four knobs

```go
db.SetMaxOpenConns(25)                 // hard ceiling on total connections
db.SetMaxIdleConns(25)                 // connections kept warm when idle
db.SetConnMaxLifetime(5 * time.Minute) // recycle to respect server-side timeouts / LB rotation
db.SetConnMaxIdleTime(1 * time.Minute) // close conns idle this long
```

🎤 **Interview: why cap `MaxOpenConns`?** Because the database has its own connection limit (Postgres default ~100, often lower behind PgBouncer). Unbounded Go pools under load will exhaust the server's slots and every query starts failing with "too many connections." Set `MaxOpenConns` to a budget you've allocated, and set `MaxIdleConns` equal to it so you don't thrash open/close. Set `ConnMaxLifetime` shorter than any idle timeout enforced by the DB or a load balancer, otherwise you hand out a dead connection and get a random error on first use.

### The three execution verbs

| Method | Use for | Returns |
|---|---|---|
| `ExecContext` | `INSERT`/`UPDATE`/`DELETE`/DDL — no rows | `sql.Result` (`RowsAffected`, `LastInsertId`) |
| `QueryContext` | `SELECT` returning many rows | `*sql.Rows` (you **must** close + iterate) |
| `QueryRowContext` | `SELECT` returning exactly one row | `*sql.Row` (defers error to `Scan`) |

💡 **Tip.** Always use the `...Context` variants. The non-context ones (`db.Query`, `db.Exec`) still exist for backwards compatibility but a query you can't cancel is a query that will pin a connection through a client timeout. Context-first is the modern default.

### Reading rows — the canonical loop

```go
rows, err := db.QueryContext(ctx, "SELECT id, email FROM users WHERE active = $1", true)
if err != nil {
    return err
}
defer rows.Close() // CRITICAL — releases the connection back to the pool

var users []User
for rows.Next() {
    var u User
    if err := rows.Scan(&u.ID, &u.Email); err != nil { // pointers, in column order
        return err
    }
    users = append(users, u)
}
return rows.Err() // check for errors that ended the loop (network, decode)
```

🪤 **Trap (the #1 production leak in Go DB code).** Forgetting `defer rows.Close()`, or `return`ing from inside the loop without it. An unclosed `*sql.Rows` holds its connection out of the pool forever. Do enough of these and the pool is exhausted and the app hangs. `rows.Next()` auto-closes when it reaches the end *normally*, but any early `return`/`break`/`panic` leaves it open — so always `defer Close()`.

🪤 **Trap.** Forgetting `rows.Err()`. The `for rows.Next()` loop exits both on "no more rows" (success) and on an error mid-stream (failure). Without `rows.Err()` you silently treat a truncated result as complete.

### `NULL` handling

A SQL `NULL` cannot scan into a `string` or `int` — you get `converting NULL to string is unsupported`. Use the `sql.Null*` types or pointers:

```go
var name sql.NullString
var age  sql.NullInt64
row.Scan(&name, &age)
if name.Valid { use(name.String) }
```

💡 **Tip.** In Go 1.22+ you can use `sql.Null[T]` (generic) instead of the older concrete types.

### Always parameterize — never `fmt.Sprintf` SQL

```go
// 🪤 SQL INJECTION — never do this
db.QueryContext(ctx, "SELECT * FROM users WHERE email = '"+input+"'")

// ✅ placeholders — driver sends value separately from the statement text
db.QueryContext(ctx, "SELECT * FROM users WHERE email = $1", input)
```

🎤 **Interview: placeholder syntax differs by driver** — Postgres uses `$1, $2`, MySQL/SQLite use `?`. This is a dialect difference, not a Go difference, and it's why blindly swapping drivers breaks queries.

That's the whole model. Now the specifics.

---

## 1. PostgreSQL

Two valid ways to reach Postgres from Go, and you should be able to argue between them:

- **`database/sql` + a driver** (`pgx`'s `stdlib` adapter, or the older `lib/pq`). Driver-agnostic, pool-managed, portable code.
- **`pgx` native API** (`pgxpool`). Postgres-specific, faster, exposes Postgres features `database/sql` flattens away (`COPY`, `LISTEN/NOTIFY`, native array/JSONB decoding, batch).

🎤 **Interview: `pgx` vs `lib/pq`?** `lib/pq` is in maintenance mode (the author recommends pgx). `pgx` is the actively developed driver, faster, and supports the binary protocol. Use `pgx`. Use it through `database/sql` when you value portability; use `pgxpool` directly when you want Postgres-native performance and features.

### Connect (database/sql style)

```go
import (
    "database/sql"
    _ "github.com/jackc/pgx/v5/stdlib"
)

dsn := "postgres://user:pass@localhost:5432/app?sslmode=disable"
db, err := sql.Open("pgx", dsn)
// ... pool tuning + Ping as in §0
```

### Connect (native pgxpool — preferred for greenfield)

```go
import "github.com/jackc/pgx/v5/pgxpool"

pool, err := pgxpool.New(ctx, "postgres://user:pass@localhost:5432/app")
if err != nil { return err }
defer pool.Close()

var n int
err = pool.QueryRow(ctx, "SELECT count(*) FROM users").Scan(&n)
```

💡 **Tip.** `pgx.Rows` has a generic helper `pgx.CollectRows` + `pgx.RowToStructByName` that scans straight into structs — far less boilerplate than hand-written `Scan` loops:

```go
rows, _ := pool.Query(ctx, "SELECT id, email FROM users WHERE active=$1", true)
users, err := pgx.CollectRows(rows, pgx.RowToStructByName[User])
```

### Insert returning a generated id

Postgres has no `LastInsertId` — use `RETURNING`:

```go
var id int64
err := db.QueryRowContext(ctx,
    "INSERT INTO users (email) VALUES ($1) RETURNING id", email,
).Scan(&id)
```

🪤 **Trap.** `sql.Result.LastInsertId()` returns an error on Postgres. `RETURNING` is the idiomatic path. (MySQL is the opposite — see §2.)

### Transactions

```go
tx, err := db.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
if err != nil { return err }
defer tx.Rollback() // no-op if already committed — the safety net

if _, err = tx.ExecContext(ctx,
    "UPDATE accounts SET balance = balance - $1 WHERE id = $2", amt, from); err != nil {
    return err // deferred Rollback fires
}
if _, err = tx.ExecContext(ctx,
    "UPDATE accounts SET balance = balance + $1 WHERE id = $2", amt, to); err != nil {
    return err
}
return tx.Commit()
```

💡 **Tip (the rollback-on-defer idiom).** `defer tx.Rollback()` right after `BeginTx` is the standard pattern. If you reach `Commit`, the later `Rollback` is a harmless no-op (`sql.ErrTxDone`). If you return early on any error, the deferred `Rollback` guarantees you never leak an open transaction. This is the single most important transaction idiom in Go.

🪤 **Trap (mixing pool and tx).** Inside a transaction, **only** call methods on `tx`. If you accidentally call `db.ExecContext` you grab a *different* pooled connection that is not in your transaction — your two statements run on different connections and your atomicity is gone, silently.

🎤 **Interview: isolation levels.** `sql.TxOptions{Isolation: ...}` maps to the DB's levels: `LevelReadCommitted` (Postgres default), `LevelRepeatableRead`, `LevelSerializable`. At `Serializable`, Postgres uses SSI and may abort your tx with a serialization failure (`40001`) — you must **retry** the whole transaction. Production transaction helpers wrap this in a retry loop.

### Postgres-specific superpowers worth name-dropping

- **`COPY`** for bulk load (`pool.CopyFrom`) — orders of magnitude faster than row-by-row `INSERT`.
- **`LISTEN/NOTIFY`** for pub/sub without a broker.
- **JSONB / arrays** decode natively in `pgx`; in `database/sql` you scan into `[]byte` and `json.Unmarshal`, or use `pq.Array`.

---

## 2. MySQL

Same `database/sql` contract — but a different driver, dialect, and a famous set of footguns.

### Connect

```go
import (
    "database/sql"
    _ "github.com/go-sql-driver/mysql"
)

// note: parseTime=true so DATETIME/TIMESTAMP scan into time.Time
dsn := "user:pass@tcp(127.0.0.1:3306)/app?parseTime=true&loc=Local&charset=utf8mb4"
db, err := sql.Open("mysql", dsn)
```

🪤 **Trap (parseTime).** Without `parseTime=true` in the DSN, the MySQL driver returns `DATE`/`DATETIME` columns as `[]byte`, not `time.Time`, and your `Scan(&t)` into a `time.Time` fails. This is the most common MySQL-in-Go bug.

🪤 **Trap (charset).** Use `charset=utf8mb4`, not `utf8`. MySQL's `utf8` is a 3-byte subset that can't store emoji or some CJK characters. `utf8mb4` is real UTF-8.

🪤 **Trap (placeholders).** MySQL uses `?`, not `$1`. Code copied from a Postgres example will throw a syntax error.

### Insert with auto-increment id

Here MySQL is the mirror image of Postgres — `LastInsertId` works, there's no `RETURNING`:

```go
res, err := db.ExecContext(ctx, "INSERT INTO users (email) VALUES (?)", email)
if err != nil { return err }
id, err := res.LastInsertId() // works on MySQL; errors on Postgres
```

### Transactions

Identical API to §1 (`BeginTx` / `tx.ExecContext` / `defer tx.Rollback()` / `Commit`). The difference is engine semantics:

🎤 **Interview: InnoDB vs MyISAM.** Transactions only work on **InnoDB** tables. The legacy **MyISAM** engine ignores `BEGIN`/`COMMIT` entirely — writes are never rolled back. If someone reports "my Go rollback isn't rolling back on MySQL," the table is probably MyISAM. Modern MySQL defaults to InnoDB; always confirm.

🎤 **Interview: default isolation.** MySQL/InnoDB defaults to `REPEATABLE READ` (Postgres defaults to `READ COMMITTED`). This difference causes real behavioral surprises when porting an app between the two — e.g. a transaction in MySQL won't see another committed transaction's changes until it ends.

### Prepared statements — the subtle pool interaction

```go
stmt, err := db.PrepareContext(ctx, "SELECT email FROM users WHERE id = ?")
if err != nil { return err }
defer stmt.Close() // leaks a server-side statement otherwise

var email string
err = stmt.QueryRowContext(ctx, 42).Scan(&email)
```

🪤 **Trap.** A `*sql.Stmt` from a pooled `*sql.DB` is bound to the connection it was prepared on. If that connection is busy when you reuse the statement, `database/sql` transparently **re-prepares** it on another connection. Under high concurrency this can multiply prepared statements server-side. For one-off queries, just pass SQL straight to `QueryContext` — the driver still parameterizes safely. Reserve explicit `Prepare` for a statement you run many times in a tight loop on a single connection (e.g. inside a `tx`).

---

## 3. SQLite

Embedded, serverless, single file (or `:memory:`). No network, no separate process. Ideal for tests, CLIs, desktop/edge apps, and as a fast local cache.

Two driver choices:

- **`mattn/go-sqlite3`** — the classic, requires **cgo** (a C compiler at build time).
- **`modernc.org/sqlite`** — pure Go, no cgo, easier cross-compilation.

🎤 **Interview: cgo or not?** `go-sqlite3` is battle-tested but cgo complicates static builds and cross-compiling (and disables some of Go's build speed). `modernc.org/sqlite` is a transpiled pure-Go SQLite — slightly slower, but `CGO_ENABLED=0` static binaries "just work." For containers and cross-platform CLIs, many teams now pick the pure-Go one.

### Connect

```go
import (
    "database/sql"
    _ "modernc.org/sqlite" // driver name: "sqlite"
)

db, err := sql.Open("sqlite", "file:app.db?_pragma=busy_timeout(5000)&_pragma=journal_mode(WAL)")
```

Same `database/sql` API as Postgres/MySQL — `QueryContext`, `ExecContext`, `BeginTx`. Placeholders are `?` (like MySQL).

### The single-writer reality

🪤 **Trap (the defining SQLite gotcha).** SQLite allows **one writer at a time** for the whole database. Go's pool is concurrent by default, so two goroutines writing collide and you get `SQLITE_BUSY: database is locked`. Two essential mitigations:

1. **Enable WAL mode** (`journal_mode=WAL`) — lets readers proceed concurrently with a single writer.
2. **Set a busy timeout** (`busy_timeout=5000`) — a blocked writer waits up to 5s for the lock instead of failing instantly.

💡 **Tip (the bulletproof fix).** For a write-heavy embedded app, force a single connection so writes serialize cleanly:

```go
db.SetMaxOpenConns(1) // SQLite is single-writer; one conn removes all lock contention
```

You lose read parallelism, but you eliminate `database is locked` entirely. A common production pattern is **two** `*sql.DB` handles: one read-only pool (many conns, WAL readers) and one writer (`MaxOpenConns(1)`).

### In-memory for tests

```go
// each :memory: connection is a SEPARATE database unless you share cache
db, _ := sql.Open("sqlite", "file::memory:?cache=shared")
db.SetMaxOpenConns(1) // keep all access on the one in-memory DB
```

🪤 **Trap.** A plain `:memory:` DB is per-connection. With a multi-conn pool, your `CREATE TABLE` might land on one connection and your `INSERT` on another that has no such table. Use `cache=shared` + `MaxOpenConns(1)` for in-memory test databases.

### Transactions

Identical to §1. SQLite transactions are fully ACID (it's famously well-tested). With `MaxOpenConns(1)` plus WAL, transaction semantics are simple and reliable.

---

## 4. MongoDB

A document database — no `database/sql`, no SQL. You use the **official driver** (`go.mongodb.org/mongo-driver`) and think in **collections**, **documents**, and **BSON**.

### Connect

```go
import (
    "go.mongodb.org/mongo-driver/mongo"
    "go.mongodb.org/mongo-driver/mongo/options"
)

ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
defer cancel()

client, err := mongo.Connect(ctx, options.Client().ApplyURI("mongodb://localhost:27017"))
if err != nil { return err }
defer client.Disconnect(context.Background())

if err := client.Ping(ctx, nil); err != nil { return err } // verify reachability

coll := client.Database("app").Collection("users")
```

💡 **Tip.** Like `sql.DB`, `mongo.Client` manages an internal connection pool and is safe for concurrent use. Create **one** and share it. Same lifecycle lesson, different object.

### BSON and struct tags

Documents map to structs via `bson` tags (note: `bson`, not `json`):

```go
type User struct {
    ID    primitive.ObjectID `bson:"_id,omitempty"` // omitempty lets Mongo generate it
    Email string             `bson:"email"`
    Age   int                `bson:"age,omitempty"`
}
```

🎤 **Interview: the four BSON helpers.** You'll see `bson.D`, `bson.M`, `bson.A`, `bson.E`:

- `bson.D{{"age", 21}}` — an **ordered** document (slice of key/value). Use when **order matters**: command documents, sort specs, compound query operators.
- `bson.M{"age": 21}` — an **unordered** map. Convenient for simple filters where order is irrelevant.
- `bson.A{1, 2, 3}` — an array.
- `bson.E` — a single element `{Key, Value}` inside a `bson.D`.

🪤 **Trap.** Using `bson.M` where order matters (e.g. building an aggregation pipeline stage or a multi-key sort) can produce a different query than intended because map iteration order is random. Reach for `bson.D` in pipelines and sorts.

### CRUD

```go
// Create
res, err := coll.InsertOne(ctx, User{Email: "a@b.com", Age: 30})
newID := res.InsertedID.(primitive.ObjectID)

// Read one
var u User
err = coll.FindOne(ctx, bson.M{"email": "a@b.com"}).Decode(&u)
if errors.Is(err, mongo.ErrNoDocuments) { /* not found — NOT a fatal error */ }

// Read many (cursor — the Mongo analogue of sql.Rows)
cur, err := coll.Find(ctx, bson.M{"age": bson.M{"$gte": 18}})
if err != nil { return err }
defer cur.Close(ctx)        // close it — same discipline as rows.Close()
var adults []User
if err := cur.All(ctx, &adults); err != nil { return err } // decode all at once

// Update
_, err = coll.UpdateOne(ctx,
    bson.M{"_id": newID},
    bson.M{"$set": bson.M{"age": 31}}) // MUST use an update operator like $set

// Delete
_, err = coll.DeleteOne(ctx, bson.M{"_id": newID})
```

🪤 **Trap.** `UpdateOne` requires update **operators** (`$set`, `$inc`, …). Passing a raw document `bson.M{"age": 31}` errors with "update document must contain atomic operators." (`ReplaceOne` is the one that takes a whole document.)

🪤 **Trap.** `FindOne` on a missing document returns `mongo.ErrNoDocuments` from `Decode`. Treat it as "not found," not as a failure — `errors.Is(err, mongo.ErrNoDocuments)`.

### Transactions

🎤 **Interview: does MongoDB have transactions?** Yes, **multi-document ACID transactions since 4.0** — but only on a **replica set or sharded cluster**, never a standalone `mongod`. A single-node dev instance can't start one (it has no oplog/replication), which trips people up locally.

```go
session, err := client.StartSession()
if err != nil { return err }
defer session.EndSession(ctx)

_, err = session.WithTransaction(ctx, func(sc mongo.SessionContext) (interface{}, error) {
    if _, err := coll.UpdateOne(sc, filter1, update1); err != nil {
        return nil, err // returning an error aborts the whole transaction
    }
    if _, err := coll.UpdateOne(sc, filter2, update2); err != nil {
        return nil, err
    }
    return nil, nil // returning nil commits
})
```

💡 **Tip.** `WithTransaction` automatically **retries** on transient transaction errors and commit-unknown errors — the recommended high-level API. You pass the `SessionContext` (`sc`) to every operation that must be in the transaction; forgetting to thread `sc` through is the equivalent of the §1 "wrong connection" trap.

🎤 **Interview: when to use Mongo transactions?** Sparingly. Mongo's design encourages embedding related data in **one document** so single-document atomic operations cover most needs without a transaction. Multi-document transactions exist for the genuine cross-document cases but carry performance cost — reaching for them constantly is often a sign the schema should be denormalized differently.

---

## 5. Redis

In-memory key/value store used as a cache, session store, rate limiter, queue, and pub/sub. Driver: **`go-redis`** (`github.com/redis/go-redis/v9`).

### Connect

```go
import "github.com/redis/go-redis/v9"

rdb := redis.NewClient(&redis.Options{
    Addr:     "localhost:6379",
    Password: "",
    DB:       0,
    PoolSize: 10, // connection pool, like sql.DB
})
defer rdb.Close()

if err := rdb.Ping(ctx).Err(); err != nil { return err }
```

💡 **Tip.** Again — one client, internal pool, concurrency-safe, share it. The lifecycle lesson is now a refrain: *open one client at startup, pass it down, close on shutdown.*

### Commands and the error you must handle

Every command takes a `context.Context` and returns a typed result wrapper:

```go
// SET with TTL — the canonical cache write
err := rdb.Set(ctx, "user:42:name", "ada", 10*time.Minute).Err()

// GET
name, err := rdb.Get(ctx, "user:42:name").Result()
if errors.Is(err, redis.Nil) {
    // key does NOT exist — sentinel, not a real error
} else if err != nil {
    return err // actual connection/server error
}

// Atomic counter — great for rate limiting / metrics
n, err := rdb.Incr(ctx, "page:views").Result()

// Hash (store a struct's fields)
rdb.HSet(ctx, "user:42", "name", "ada", "age", 36)
vals, err := rdb.HGetAll(ctx, "user:42").Result() // map[string]string
```

🪤 **Trap (the single most important Redis-in-Go fact).** A missing key returns the sentinel error **`redis.Nil`**, not an empty value. You **must** distinguish `errors.Is(err, redis.Nil)` (cache miss — normal) from a genuine error (network down). Treating `redis.Nil` as fatal turns every cache miss into a 500; ignoring the error distinction hides real outages.

🪤 **Trap (no TTL = memory leak).** `Set(ctx, key, val, 0)` stores the key with **no expiration**. For a cache, always set a TTL. Unbounded keys grow until Redis hits `maxmemory` and starts evicting (or erroring, depending on policy).

### Pipelines — batching round-trips

Each command is a network round-trip. Sending 100 commands one-by-one is 100 RTTs. A **pipeline** sends them in one batch:

```go
pipe := rdb.Pipeline()
incr := pipe.Incr(ctx, "counter")
pipe.Expire(ctx, "counter", time.Hour)
_, err := pipe.Exec(ctx)   // one round-trip for both commands
count := incr.Val()        // read results AFTER Exec
```

🎤 **Interview: pipeline vs transaction in Redis.** A **pipeline** batches for latency — it does *not* guarantee atomicity or isolation; other clients' commands can interleave. `MULTI/EXEC` (via `rdb.TxPipeline()`) groups commands so they execute **atomically** with no interleaving, but Redis has no rollback — if one queued command is bad it's reported, but already-valid commands still ran. For true read-modify-write atomicity, use **optimistic locking with `WATCH`** or, more commonly, a **Lua script**.

### Atomicity done right — Lua / `WATCH`

🎤 **Interview: how do you do an atomic check-and-set in Redis from Go?** Two ways:

**1. Lua script (`EVAL`)** — runs atomically server-side, single round-trip. The standard answer for "compare-and-set," distributed locks, sliding-window rate limiters:

```go
var script = redis.NewScript(`
    if redis.call("GET", KEYS[1]) == ARGV[1] then
        return redis.call("DEL", KEYS[1])
    end
    return 0
`)
// release a lock only if WE still hold it (token match)
released, err := script.Run(ctx, rdb, []string{"lock:job"}, token).Int()
```

**2. `WATCH` + `TxPipeline` (optimistic locking)** — `WATCH` a key, read it, and if it changed before `EXEC`, the transaction aborts and you retry:

```go
err := rdb.Watch(ctx, func(tx *redis.Tx) error {
    n, err := tx.Get(ctx, "balance").Int()
    if err != nil && !errors.Is(err, redis.Nil) { return err }
    if n < amount { return errors.New("insufficient") }
    _, err = tx.TxPipelined(ctx, func(p redis.Pipeliner) error {
        p.Set(ctx, "balance", n-amount, 0)
        return nil
    })
    return err // returns redis.TxFailedErr if the watched key changed — retry
}, "balance")
```

💡 **Tip.** `go-redis` ships `redislock` and you'll also hear about **Redlock** for distributed locks — but interviewers want to hear you mention the **`SET key val NX PX <ttl>`** primitive (set-if-not-exists with expiry) as the lightweight lock, and a Lua script for safe release (only delete if the token matches, as above) to avoid releasing someone else's lock.

---

## 6. Cross-Cutting Patterns (the senior-signal section)

These show up regardless of database and separate a junior answer from a senior one.

### Context is non-negotiable

Every example threaded `ctx` through. Why it matters:

- **Timeouts**: `ctx, cancel := context.WithTimeout(parent, 2*time.Second)` caps how long a query can pin a pooled connection. Without it, one slow query under load drains the pool.
- **Cancellation**: when an HTTP client disconnects, the request `ctx` is cancelled and the in-flight query is aborted instead of running to completion for a response nobody will read.

🪤 **Trap.** Passing `context.Background()` deep inside a request handler throws away the request's deadline and cancellation. Thread the **request** context down to the database call.

### The repository pattern

Wrap the raw client behind an interface so business logic doesn't import `database/sql` or `mongo`:

```go
type UserRepo interface {
    ByID(ctx context.Context, id int64) (User, error)
    Create(ctx context.Context, u User) (int64, error)
}

type pgUserRepo struct{ db *sql.DB } // or *pgxpool.Pool, *mongo.Collection, ...
```

🎤 **Interview: why?** Testability (swap a fake repo in unit tests), and you can change the backing store without touching callers. The trade-off: another layer of indirection — don't over-abstract a CRUD app that will only ever use one database.

### `sqlx` and ORMs — know the landscape

- **`jmoiron/sqlx`** — a thin extension over `database/sql` adding `Get`/`Select` that scan rows straight into structs via `db` tags. Removes the `Scan` boilerplate without hiding SQL. The pragmatic middle ground.
- **`sqlc`** — generates type-safe Go from your raw SQL at build time. You write SQL, it writes the Go. Very popular now; no runtime reflection.
- **GORM** — full ORM (migrations, associations, hooks). Fast to start, but generates SQL you don't see, and its abstractions leak under complex queries.

🎤 **Interview: ORM or raw SQL?** A balanced answer: ORMs accelerate CRUD-heavy apps and migrations; raw SQL (often via `sqlx`/`sqlc`) wins when queries are complex or performance-critical, because you control the exact SQL and there's no reflection overhead or hidden N+1. Many Go teams deliberately avoid heavy ORMs and favor `sqlc`/`sqlx` precisely because Go culture prizes explicitness.

### N+1 queries

🎤 **Interview.** Fetching a list, then looping to fetch each item's children with a separate query, is the **N+1 problem** — 1 query becomes 1+N round-trips. Fix with a `JOIN` or a single `WHERE id IN (...)` batch. ORMs hide this behind lazy associations, which is exactly why they cause it.

### Migrations

Schema changes are versioned files, applied in order, tracked in a `schema_migrations` table. Tools: **`golang-migrate/migrate`** and **`pressly/goose`**. Interviewers expect you to know migrations are **code-reviewed, versioned, and run in CI/CD** — never hand-applied `ALTER TABLE` against production.

### Error handling specifics

- `database/sql`: "no rows" is `sql.ErrNoRows` from `QueryRow().Scan()`. Check `errors.Is(err, sql.ErrNoRows)`.
- Driver-specific errors carry codes — Postgres via `*pgconn.PgError` (`.Code == "23505"` for unique violation), MySQL via `*mysql.MySQLError` (`.Number == 1062`). Use these to turn a unique-constraint violation into a clean "email already taken" instead of a 500.

```go
var pgErr *pgconn.PgError
if errors.As(err, &pgErr) && pgErr.Code == "23505" {
    return ErrDuplicateEmail
}
```

---

## 7. Rapid-Fire Interview Recall

| Question | One-line answer |
|---|---|
| Is `sql.DB` a connection? | No — a concurrency-safe **pool**; open once, share everywhere. |
| Does `sql.Open` connect? | No — lazy; first real connection happens on `Ping`/query. |
| Most common Go DB leak? | Forgetting `defer rows.Close()` → pool exhaustion. |
| Postgres vs MySQL placeholders? | `$1, $2` vs `?`. |
| Get the new id: Postgres vs MySQL? | `RETURNING id` (PG) vs `res.LastInsertId()` (MySQL). |
| Standard transaction idiom? | `BeginTx` → `defer tx.Rollback()` → ops on `tx` → `Commit`. |
| Default isolation PG vs MySQL? | Read Committed (PG) vs Repeatable Read (InnoDB). |
| SQLite's defining limit? | Single writer → `database is locked`; fix with WAL + busy_timeout + `MaxOpenConns(1)`. |
| pgx vs lib/pq? | pgx is actively developed and faster; lib/pq is in maintenance. |
| Mongo transactions need…? | A replica set / sharded cluster — never a standalone node. |
| `bson.D` vs `bson.M`? | Ordered (pipelines/sorts) vs unordered map (simple filters). |
| Redis missing key returns…? | `redis.Nil` sentinel — distinguish from a real error. |
| Redis pipeline vs MULTI/EXEC? | Pipeline = latency batching (not atomic); MULTI/EXEC = atomic, no rollback. |
| Atomic CAS in Redis? | Lua `EVAL` script, or `WATCH` optimistic locking. |
| Always pass…? | `context.Context` — for timeouts and cancellation. |
| Avoid in business logic? | Importing the driver directly — hide it behind a repository interface. |
| N+1? | List query + per-row child query; fix with JOIN or `IN (...)`. |

---

## 8. Driver / Library Cheat Sheet

| Store | Import (driver/client) | `sql.Open` name | Placeholder | Pool object |
|---|---|---|---|---|
| PostgreSQL | `github.com/jackc/pgx/v5` (`/stdlib` for `database/sql`) | `"pgx"` | `$1` | `*sql.DB` or `*pgxpool.Pool` |
| MySQL | `github.com/go-sql-driver/mysql` | `"mysql"` | `?` | `*sql.DB` |
| SQLite | `modernc.org/sqlite` (pure Go) or `github.com/mattn/go-sqlite3` (cgo) | `"sqlite"` / `"sqlite3"` | `?` | `*sql.DB` |
| MongoDB | `go.mongodb.org/mongo-driver/mongo` | — (no `database/sql`) | n/a (BSON filters) | `*mongo.Client` |
| Redis | `github.com/redis/go-redis/v9` | — | n/a (commands) | `*redis.Client` |

> **The takeaway to carry into the room:** relational stores share the `database/sql` pool + `Query`/`Exec`/`Scan`/`Tx` model — learn it deeply and Postgres, MySQL, and SQLite become dialect differences. MongoDB and Redis break from SQL but keep the *same lifecycle discipline*: one pooled client, opened once, `context` on every call, the right "not found" sentinel (`ErrNoDocuments`, `redis.Nil`), and an explicit story for atomicity. Say those things out loud and you sound like someone who has actually run these in production.

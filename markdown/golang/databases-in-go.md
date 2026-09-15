# Databases in Go

Go version: 1.22 or newer. The SQL examples in sections 2 to 8 use SQLite, so you can run them without installing a database server. Drivers used: `github.com/mattn/go-sqlite3` v1.14, `github.com/jackc/pgx/v5`, `github.com/go-sql-driver/mysql` v1.7 or newer, `go.mongodb.org/mongo-driver/v2`, and `github.com/redis/go-redis/v9`.

## 1 How a Go program talks to a database

A database such as PostgreSQL or MySQL is a separate program, usually running on another machine. Your Go program opens a network connection to it, sends a request ("give me the product with id 42"), and reads back the answer. Each database has its own rules for how those requests and answers are encoded on the wire. That set of rules is called the database's protocol.

PostgreSQL, MySQL, and SQLite are SQL databases. They store data in tables made of rows and columns, and you talk to them in a language called SQL. Because all SQL databases work in roughly the same way, Go's standard library has one package for all of them: `database/sql`. It defines the functions you call, such as "run this query" and "read the next row". It does not know any database's protocol. That part comes from a driver, a third-party package written for one specific database.

![The layers between your Go code and a database](assets/databases-in-go/layers.svg)

MongoDB and Redis are not SQL databases. MongoDB stores JSON-like documents, and Redis stores values under keys, mostly in memory. They do not use `database/sql`. Each has its own client library with its own functions. Sections 12 and 13 cover them. The habits you learn with `database/sql` still apply: create one client for the whole program, pass a context to every call, and handle "not found" separately from real errors.

### 1.1 The example: a small shop

Most of this chapter uses one small database for an online shop. It has two tables. `products` holds what the shop sells, and `orders` records each purchase.

```sql
CREATE TABLE products (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE,
    price_cents INTEGER NOT NULL,
    stock       INTEGER NOT NULL DEFAULT 0,
    description TEXT
);

CREATE TABLE orders (
    id         INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity   INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 10)
);
```

A few details in this schema come up later. `id INTEGER PRIMARY KEY` makes SQLite generate an id for each new row. `UNIQUE` on `name` means two products cannot have the same name. `description` has no `NOT NULL`, so it can be empty, which SQL calls `NULL`. `REFERENCES products(id)` means every order must point to a real product. `CHECK` limits an order to between 1 and 10 items.

The Go side uses a matching struct:

```go
type Product struct {
    ID          int64
    Name        string
    PriceCents  int64
    Stock       int
    Description sql.Null[string]
}
```

`sql.Null[string]` holds a value that may be missing. Section 4.4 explains it.

## 2 Connecting to a database

### 2.1 Installing and importing a driver

Add the SQLite driver to your module:

```bash
go get github.com/mattn/go-sqlite3
```

This driver wraps the SQLite C library, so building it needs a C compiler (`cgo`). macOS and most Linux systems already have one. Section 11.1 shows a pure-Go alternative.

You import `database/sql` for the functions you call and the driver for the protocol. The driver import looks odd:

```go
import (
    "database/sql"

    _ "github.com/mattn/go-sqlite3"
)
```

The `_` in front of the import path tells Go "import this package, but I will not use any of its names". You never call the driver directly. Importing it is enough, because the driver has an `init` function that runs when the program starts and registers the driver with `database/sql` under a name, here `"sqlite3"`. You can list the registered names:

```go
fmt.Println(sql.Drivers()) // [sqlite3]
```

### 2.2 `sql.Open` does not connect

To use a database you call `sql.Open` with the driver name and a data source name (DSN). The DSN is a string that tells the driver where the database is and how to log in. Its format depends on the driver. For SQLite it is a file path. For MySQL it looks like `user:password@tcp(host:port)/dbname`.

`sql.Open` does less than its name suggests. It checks that the driver name is registered and saves the DSN. It does not contact the database. This program points at a MySQL server that is not running:

```go
db, err := sql.Open("mysql", "app:secret@tcp(127.0.0.1:3306)/shop")
fmt.Println("open:", err)
fmt.Println("ping:", db.PingContext(ctx))
```

```text
open: <nil>
ping: dial tcp 127.0.0.1:3306: connect: connection refused
```

`Open` succeeded, even though nothing was listening. The failure showed up only when `PingContext` made a real connection. The same thing happens with a wrong password or a database name that does not exist.

So after `sql.Open`, call `PingContext` once at startup. If the database is unreachable, the program fails immediately with a clear message, instead of failing on the first user request.

```go
func openDB(dsn string) (*sql.DB, error) {
    db, err := sql.Open("sqlite3", dsn)
    if err != nil {
        return nil, err
    }

    ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    defer cancel()

    if err := db.PingContext(ctx); err != nil {
        db.Close()
        return nil, fmt.Errorf("connect to database: %w", err)
    }
    return db, nil
}
```

### 2.3 `sql.DB` is a pool, not a connection

The name `sql.DB` suggests one connection to the database. It is not. A `*sql.DB` manages a group of connections, called a connection pool. When your code runs a query, `database/sql` takes a free connection from the pool, uses it, and puts it back. If no connection is free, it opens a new one.

This design has three consequences for how you write programs:

- Create one `*sql.DB` when the program starts and use it everywhere. Opening a new one for each request creates a new pool each time, and the program runs out of connections or file handles.
- A `*sql.DB` is safe to use from many goroutines at once. An HTTP server that handles 100 requests in parallel can share one `*sql.DB`, and the pool gives each query its own connection.
- Call `db.Close()` only when the program shuts down.

The usual way to share the pool is to store it in a struct that holds your database code:

```go
type Store struct {
    db *sql.DB
}

func main() {
    db, err := openDB("shop.db")
    if err != nil {
        log.Fatal(err)
    }
    defer db.Close()

    store := &Store{db: db}
    // pass store to your HTTP handlers, workers, and so on
}
```

Section 5 looks inside the pool.

## 3 Writing data

### 3.1 `ExecContext`

Statements that change data and return no rows, such as `INSERT`, `UPDATE`, `DELETE`, and `CREATE TABLE`, run with `ExecContext`:

```go
func (s *Store) CreateProduct(ctx context.Context, name string, priceCents int64, stock int) (int64, error) {
    res, err := s.db.ExecContext(ctx,
        "INSERT INTO products (name, price_cents, stock) VALUES (?, ?, ?)",
        name, priceCents, stock,
    )
    if err != nil {
        return 0, fmt.Errorf("create product %q: %w", name, err)
    }
    return res.LastInsertId()
}
```

The first argument is a `context.Context`. For now, read it as "the caller's deadline and cancellation signal". Section 6 explains it. The second argument is the SQL. Each `?` is a placeholder, and the values after the SQL fill the placeholders in order.

`ExecContext` returns a `sql.Result` with two methods. `LastInsertId` returns the id the database generated for the new row. `RowsAffected` returns how many rows the statement changed:

```go
keyboardID, _ := store.CreateProduct(ctx, "Keyboard", 4999, 50) // 1
mouseID, _ := store.CreateProduct(ctx, "Mouse", 1999, 3)        // 2

res, err := db.ExecContext(ctx,
    "UPDATE products SET price_cents = price_cents + 100 WHERE price_cents < ?", 10000)
n, _ := res.RowsAffected() // 2: both products cost less than 10000 cents
```

Errors from the database come back as ordinary Go errors. Adding a second product named "Mouse" breaks the `UNIQUE` rule:

```text
create product "Mouse": UNIQUE constraint failed: products.name
```

Not every database supports `LastInsertId`. PostgreSQL does not. It uses `INSERT ... RETURNING id` instead, which section 9.2 shows.

### 3.2 Placeholders and SQL injection

It is tempting to build SQL by joining strings:

```go
query := "SELECT count(*) FROM products WHERE name = '" + input + "'"
```

This lets the person who controls `input` rewrite your query. Suppose a user types this into a search box:

```text
nothing' OR '1'='1
```

The query becomes `SELECT count(*) FROM products WHERE name = 'nothing' OR '1'='1'`, and `'1'='1'` is true for every row. Run against the shop, the joined-string version counts all 3 products. The same input passed through a placeholder counts 0, because the database looks for a product whose name is literally `nothing' OR '1'='1`:

```go
db.QueryRowContext(ctx, "SELECT count(*) FROM products WHERE name = '"+input+"'").Scan(&n) // 3
db.QueryRowContext(ctx, "SELECT count(*) FROM products WHERE name = ?", input).Scan(&n)    // 0
```

This attack is called SQL injection. With a placeholder, the SQL text and the values reach the database separately, so a value can never be read as SQL. Use a placeholder for every value that comes from outside your code. Never build SQL with `+` or `fmt.Sprintf`.

The placeholder symbol depends on the database:

| Database | Placeholder |
| --- | --- |
| SQLite | `?` |
| MySQL | `?` |
| PostgreSQL | `$1`, `$2`, `$3`, ... |

Placeholders work only for values. You cannot use one for a table name, a column name, or the `ASC`/`DESC` in `ORDER BY`. When those come from user input, check the input against a fixed list and use only strings from your own code:

```go
sortColumns := map[string]string{
    "price": "price_cents",
    "name":  "name",
}

column, ok := sortColumns[r.URL.Query().Get("sort")]
if !ok {
    column = "id"
}
query := "SELECT id, name FROM products ORDER BY " + column // column is always one of our strings
```

## 4 Reading data

### 4.1 One row: `QueryRowContext`

When a query returns at most one row, use `QueryRowContext`, then `Scan` the columns into variables:

```go
var ErrNotFound = errors.New("not found")

func (s *Store) ProductByID(ctx context.Context, id int64) (Product, error) {
    var p Product
    err := s.db.QueryRowContext(ctx,
        "SELECT id, name, price_cents, stock, description FROM products WHERE id = ?",
        id,
    ).Scan(&p.ID, &p.Name, &p.PriceCents, &p.Stock, &p.Description)
    if errors.Is(err, sql.ErrNoRows) {
        return Product{}, ErrNotFound
    }
    if err != nil {
        return Product{}, fmt.Errorf("product %d: %w", id, err)
    }
    return p, nil
}
```

`Scan` takes one pointer per column, in the same order as the columns in `SELECT`. It copies each column's value into the variable the pointer points to. The number of pointers must match the number of columns. Passing one pointer for a two-column query fails with `sql: expected 2 destination arguments in Scan, not 1`.

`QueryRowContext` itself never returns an error. It returns a `*sql.Row`, and any error, including a failed query, comes out of `Scan`. That is why the two calls are usually chained.

When no row matches, `Scan` returns the special error `sql.ErrNoRows`. A missing product is a normal situation, not a failure, so `ProductByID` turns it into its own `ErrNotFound`. Callers can then check `errors.Is(err, ErrNotFound)` without importing `database/sql`, and an HTTP handler can return 404 for that error and 500 for everything else.

### 4.2 Many rows: `QueryContext`

When a query can return many rows, use `QueryContext`. It returns a `*sql.Rows`, which you walk through one row at a time:

```go
func (s *Store) ProductsUnder(ctx context.Context, maxCents int64) ([]Product, error) {
    rows, err := s.db.QueryContext(ctx,
        "SELECT id, name, price_cents, stock, description FROM products WHERE price_cents < ? ORDER BY price_cents",
        maxCents,
    )
    if err != nil {
        return nil, err
    }
    defer rows.Close()

    var products []Product
    for rows.Next() {
        var p Product
        if err := rows.Scan(&p.ID, &p.Name, &p.PriceCents, &p.Stock, &p.Description); err != nil {
            return nil, err
        }
        products = append(products, p)
    }
    if err := rows.Err(); err != nil {
        return nil, err
    }
    return products, nil
}
```

This function has four parts, and you will write the same four parts for every multi-row query.

First, check the error from `QueryContext`. It reports problems such as a syntax error in the SQL or a lost connection.

Second, `defer rows.Close()`. While you read rows, the `*sql.Rows` holds a connection from the pool. `Close` gives it back. Section 5.2 shows what happens when you forget.

Third, loop with `rows.Next()`. Each call moves to the next row and returns `true`, or returns `false` when there are no more rows. Inside the loop, `rows.Scan` reads the current row, exactly like `Scan` on a single row.

Fourth, check `rows.Err()` after the loop. `rows.Next()` returns `false` in two situations: when all rows have been read, and when an error stopped the reading partway, for example because the network dropped. The loop cannot tell these apart. `rows.Err()` can. Without it, a half-read result looks like a complete one.

A query that matches nothing is not an error here. The loop runs zero times and the function returns an empty slice.

### 4.3 How `Scan` converts values

`Scan` converts each column value to the type of its destination when it can. An integer column scanned into a `string` works, and the string holds the digits:

```go
var s string
db.QueryRowContext(ctx, "SELECT price_cents FROM products WHERE id = 1").Scan(&s) // s is "5099"
```

A conversion that does not make sense fails and names the column:

```text
sql: Scan error on column index 0, name "name": converting driver.Value type string ("Keyboard") to a int: invalid syntax
```

The usual mapping between SQL types and Go types:

| SQL column type | Go type |
| --- | --- |
| `INTEGER`, `BIGINT` | `int64` (or any integer type) |
| `REAL`, `DOUBLE PRECISION` | `float64` |
| `TEXT`, `VARCHAR` | `string` |
| `BOOLEAN` | `bool` |
| `BLOB`, `BYTEA` | `[]byte` |
| `TIMESTAMP`, `DATETIME` | `time.Time` (with MySQL, only when the DSN has `parseTime=true`; see section 10) |

### 4.4 NULL values

In SQL, `NULL` means "no value". The first product has no description, so its `description` column is `NULL`. A Go `string` has no way to represent "no value". `""` is a value, the empty string. So scanning `NULL` into a `string` fails:

```text
sql: Scan error on column index 0, name "description": converting NULL to string is unsupported
```

There are three ways to scan a column that can be `NULL`.

The first is `sql.Null[T]`, a generic type added in Go 1.22. It has two fields: `V` holds the value, and `Valid` says whether there was one.

```go
var desc sql.Null[string]
err := db.QueryRowContext(ctx, "SELECT description FROM products WHERE id = ?", id).Scan(&desc)
if desc.Valid {
    fmt.Println("description:", desc.V)
}
// id 1 (NULL): {V: Valid:false}
// id 2:        {V:Wireless Valid:true}
```

The second is the older fixed types: `sql.NullString`, `sql.NullInt64`, `sql.NullBool`, `sql.NullTime`, and others. They work the same way, but the value field has a type-specific name such as `String` or `Int64`. You will see them in code written before Go 1.22.

The third is a pointer. Scanning into a `*string` leaves the pointer `nil` for `NULL` and points it at a string otherwise:

```go
var desc *string
db.QueryRowContext(ctx, "SELECT description FROM products WHERE id = ?", id).Scan(&desc)
if desc != nil {
    fmt.Println(*desc)
}
```

Pointers are convenient when the struct is also encoded to JSON, because a `nil` pointer becomes `null`. `sql.Null[T]` is clearer inside database code.

You can also avoid `NULL` in the query itself. `COALESCE(description, '')` returns the empty string when the column is `NULL`. Use this only when "no description" and "empty description" really mean the same thing to your program.

## 5 The connection pool in depth

### 5.1 Borrowing and returning connections

Every call on a `*sql.DB` borrows a connection from the pool and gives it back. When the connection goes back depends on the method:

| Method | Connection goes back |
| --- | --- |
| `ExecContext` | when the call returns |
| `QueryRowContext` | when `Scan` returns |
| `QueryContext` | when `rows.Close` is called, or when `rows.Next` returns `false` |
| `BeginTx` | when `Commit` or `Rollback` is called |

![sql.DB is a pool of connections shared by goroutines](assets/databases-in-go/connection-pool.svg)

When code asks for a connection, the pool gives it an idle one if there is one. Otherwise it opens a new connection, unless the pool has already reached its limit (section 5.3). At the limit, the caller waits until some other code returns a connection.

### 5.2 How a forgotten `rows.Close` stops a program

This program limits the pool to one connection, starts a query, reads one row, and never closes the rows. Then it tries to run a second query with a 500-millisecond timeout:

```go
db.SetMaxOpenConns(1)

rows, _ := db.QueryContext(ctx, "SELECT id FROM products")
rows.Next() // read one row, then forget about rows

s := db.Stats()
fmt.Printf("open=%d inuse=%d idle=%d\n", s.OpenConnections, s.InUse, s.Idle)

ctx2, cancel := context.WithTimeout(ctx, 500*time.Millisecond)
defer cancel()
err := db.QueryRowContext(ctx2, "SELECT count(*) FROM products").Scan(&n)
fmt.Println(err, "waitcount:", db.Stats().WaitCount)
```

```text
open=1 inuse=1 idle=0
context deadline exceeded waitcount: 1
```

The only connection is still held by the unclosed `rows`, so the second query waits for a free connection. The timeout ends the wait. Without the timeout, it would wait forever. After `rows.Close()`, the stats show `inuse=0 idle=1`, and queries work again.

A real pool has more than one connection, so the failure takes longer to appear. Each request that forgets `Close` keeps one more connection. After enough requests, every connection is held, and every later request waits. The server looks frozen, and nothing in the logs explains why.

`rows.Next` closes the rows when it reaches the end, so a loop that reads every row returns the connection even without `Close`. But an early `return`, a `break`, or a panic inside the loop skips that. Always write `defer rows.Close()` right after checking the error from `QueryContext`.

### 5.3 Pool settings

`*sql.DB` has four settings for the pool:

```go
db.SetMaxOpenConns(25)                  // at most 25 connections at once
db.SetMaxIdleConns(25)                  // keep up to 25 unused connections open
db.SetConnMaxLifetime(30 * time.Minute) // replace connections older than this
db.SetConnMaxIdleTime(5 * time.Minute)  // close connections unused for this long
```

`SetMaxOpenConns` limits the total number of connections, in use and idle together. The default is 0, which means no limit. A limit matters because the database has its own. PostgreSQL allows 100 connections by default, and that number is shared by every program that connects to it. If four copies of your service each allow 25 connections, together they can use all 100. Without a limit, a burst of traffic can open more connections than the database accepts, and new queries fail with a "too many connections" error.

`SetMaxIdleConns` sets how many connections stay open while unused. The default is 2. If traffic regularly needs 20 connections and only 2 may stay idle, the pool keeps closing connections and opening new ones, which is slow. Setting it close to `SetMaxOpenConns` avoids that.

`SetConnMaxLifetime` closes connections after they reach a certain age. The default is 0, which means connections live forever. Load balancers, proxies, and database servers often drop connections that have been open for a long time. If the pool hands out a connection that the other side has already dropped, the query fails. Set the lifetime shorter than any such timeout in your setup.

`SetConnMaxIdleTime` closes connections that have sat unused for a while, so a quiet service does not keep connections open that it does not need.

`db.Stats()` reports what the pool is doing. `InUse` and `Idle` count connections. `WaitCount` and `WaitDuration` count how often and for how long code waited for a connection. If `WaitCount` keeps growing, either the limit is too low for your traffic or some code is not returning connections.

## 6 Context: timeouts and cancellation

Every method used so far ends in `Context` and takes a `context.Context` as its first argument. A context carries two things into the call: a deadline, and a signal that the caller no longer wants the result. When the deadline passes or the caller cancels, the driver stops the query, and the method returns an error.

This query counts to a billion, which takes a long time. The context allows 200 milliseconds:

```go
ctx, cancel := context.WithTimeout(context.Background(), 200*time.Millisecond)
defer cancel()

err := db.QueryRowContext(ctx, `
    WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 1000000000)
    SELECT count(*) FROM c`,
).Scan(&n)
fmt.Println(err) // context deadline exceeded, after 200ms
```

Without a deadline, one slow query holds a pool connection for as long as it runs. Under load, a few slow queries can hold every connection, and the whole service waits behind them.

In an HTTP server, each request already has a context, `r.Context()`. It is cancelled when the client disconnects. Pass it down to the database, and add a timeout if you need one:

```go
func (h *Handler) GetProduct(w http.ResponseWriter, r *http.Request) {
    ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
    defer cancel()

    id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
    if err != nil {
        http.Error(w, "bad id", http.StatusBadRequest)
        return
    }

    p, err := h.store.ProductByID(ctx, id)
    if errors.Is(err, ErrNotFound) {
        http.NotFound(w, r)
        return
    }
    if err != nil {
        http.Error(w, "internal error", http.StatusInternalServerError)
        return
    }
    json.NewEncoder(w).Encode(p)
}
```

Do not create a fresh `context.Background()` deep inside request-handling code. It throws away the request's cancellation, so a query keeps running after the client has gone.

The methods without `Context` in their names, such as `db.Query` and `db.Exec`, still exist. They call the `Context` versions with `context.Background()`, which never times out. Use the `Context` versions in new code.

## 7 Transactions

### 7.1 Why transactions exist

Placing an order in the shop takes two statements: reduce the product's stock, and insert a row into `orders`. Suppose the program runs the first statement, then crashes or hits an error before the second. The stock is reduced, but no order exists. The data is now wrong, and no later code can tell what happened.

A transaction groups statements so that they take effect together or not at all. You start a transaction, run the statements, and then either commit, which makes all the changes permanent at once, or roll back, which undoes all of them. Until you commit, other connections do not see your changes. If the program crashes before the commit, the database rolls back automatically.

### 7.2 `BeginTx`, `Commit`, and `Rollback`

```go
var ErrOutOfStock = errors.New("out of stock")

func (s *Store) PlaceOrder(ctx context.Context, productID int64, quantity int) (int64, error) {
    tx, err := s.db.BeginTx(ctx, nil)
    if err != nil {
        return 0, err
    }
    defer tx.Rollback()

    res, err := tx.ExecContext(ctx,
        "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
        quantity, productID, quantity,
    )
    if err != nil {
        return 0, err
    }
    changed, err := res.RowsAffected()
    if err != nil {
        return 0, err
    }
    if changed == 0 {
        return 0, ErrOutOfStock
    }

    res, err = tx.ExecContext(ctx,
        "INSERT INTO orders (product_id, quantity) VALUES (?, ?)",
        productID, quantity,
    )
    if err != nil {
        return 0, err
    }
    orderID, err := res.LastInsertId()
    if err != nil {
        return 0, err
    }

    if err := tx.Commit(); err != nil {
        return 0, err
    }
    return orderID, nil
}
```

`db.BeginTx` starts a transaction and returns a `*sql.Tx`. The second argument holds options, and `nil` means the defaults. A `*sql.Tx` has the same methods as `*sql.DB`: `ExecContext`, `QueryContext`, and `QueryRowContext`. Statements run through `tx` are part of the transaction.

`defer tx.Rollback()` comes right after `BeginTx`. It makes sure the transaction ends no matter how the function returns. If the function returns early with an error, the deferred `Rollback` undoes everything. If the function reaches `tx.Commit()`, the transaction is already finished when the deferred `Rollback` runs, so `Rollback` does nothing except return `sql.ErrTxDone`, which the `defer` ignores. Without this line, an early return would leave the transaction open, holding its connection and any locks it took.

The `UPDATE` does the stock check and the stock change in one statement. `WHERE ... AND stock >= ?` matches the row only if there is enough stock, and `RowsAffected` tells you whether it matched. A version that first reads the stock with `SELECT` and then writes it with `UPDATE` has a gap between the two statements, and another order can take the last items in that gap.

Running it on the shop, where the mouse has 3 in stock and the keyboard has 50:

```go
store.PlaceOrder(ctx, mouseID, 2)     // order 1, nil
store.PlaceOrder(ctx, mouseID, 2)     // 0, out of stock: only 1 left
store.PlaceOrder(ctx, keyboardID, 20) // 0, CHECK constraint failed: quantity BETWEEN 1 AND 10
```

The last call is the interesting one. The `UPDATE` succeeded and reduced the keyboard stock by 20. Then the `INSERT` failed the `CHECK` rule, the function returned the error, and the deferred `Rollback` undid the `UPDATE`. Reading the keyboard again shows stock 50, as if nothing happened.

### 7.3 Every statement must go through `tx`

A transaction runs on one connection. `BeginTx` takes a connection out of the pool and keeps it until `Commit` or `Rollback`.

![A transaction lives on one connection](assets/databases-in-go/tx-one-connection.svg)

If code inside the transaction accidentally calls `s.db` instead of `tx`, that call borrows a different connection. It runs outside the transaction. It cannot see the transaction's uncommitted changes, and a rollback does not undo it. The code compiles and usually seems to work, so this mistake is easy to miss.

With a pool of one connection the mistake becomes visible, because there is no second connection to borrow:

```go
db.SetMaxOpenConns(1)

tx, _ := db.BeginTx(ctx, nil)
tx.ExecContext(ctx, "UPDATE products SET price_cents = 0 WHERE id = 1")

ctx2, cancel := context.WithTimeout(ctx, 500*time.Millisecond)
defer cancel()
err := db.QueryRowContext(ctx2, "SELECT price_cents FROM products WHERE id = 1").Scan(&n)
fmt.Println(err) // context deadline exceeded
```

The `db` call waits for a connection that the transaction is holding, and the transaction cannot finish because the code is stuck waiting. Only the timeout ends it.

When a helper function needs to run both inside and outside transactions, give it a parameter that both `*sql.DB` and `*sql.Tx` satisfy:

```go
type querier interface {
    ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
    QueryContext(ctx context.Context, query string, args ...any) (*sql.Rows, error)
    QueryRowContext(ctx context.Context, query string, args ...any) *sql.Row
}

func insertOrder(ctx context.Context, q querier, productID int64, quantity int) (int64, error) {
    res, err := q.ExecContext(ctx,
        "INSERT INTO orders (product_id, quantity) VALUES (?, ?)", productID, quantity)
    if err != nil {
        return 0, err
    }
    return res.LastInsertId()
}
```

The caller passes `tx` inside a transaction and `db` outside one.

### 7.4 A helper for transactions

The begin, defer-rollback, commit sequence repeats in every transaction. A small helper removes the repetition:

```go
func withTx(ctx context.Context, db *sql.DB, fn func(tx *sql.Tx) error) error {
    tx, err := db.BeginTx(ctx, nil)
    if err != nil {
        return err
    }
    defer tx.Rollback()

    if err := fn(tx); err != nil {
        return err
    }
    return tx.Commit()
}
```

If `fn` returns an error, the transaction rolls back. If it returns `nil`, the transaction commits:

```go
err := withTx(ctx, db, func(tx *sql.Tx) error {
    if _, err := tx.ExecContext(ctx, "UPDATE products SET price_cents = price_cents * 90 / 100"); err != nil {
        return err
    }
    return errors.New("changed my mind")
})
// err is "changed my mind", and every price is unchanged
```

### 7.5 Isolation levels

When two transactions run at the same time, how much should each one see of the other's work? The answer is set by the transaction's isolation level. Stricter levels prevent more surprises but make transactions wait for, or fail because of, each other more often.

With read committed, a transaction sees only committed data, but if it reads the same row twice, the second read can show a change that another transaction committed in between. With repeatable read, rows read once keep looking the same until the transaction ends. With serializable, the result is the same as if the transactions had run one after another. To guarantee this, the database may abort one of two conflicting transactions with a serialization error, and your code must run that transaction again from the start.

| Database | Default level |
| --- | --- |
| PostgreSQL | read committed |
| MySQL (InnoDB) | repeatable read |
| SQLite | serializable |

You choose the level, and whether the transaction only reads, in `sql.TxOptions`:

```go
tx, err := db.BeginTx(ctx, &sql.TxOptions{
    Isolation: sql.LevelSerializable,
    ReadOnly:  false,
})
```

Most application code works well at the default level when each write checks its condition in the statement itself, as the `UPDATE ... WHERE stock >= ?` in `PlaceOrder` does. Section 9.4 shows how to retry after a serialization error in PostgreSQL.

## 8 Prepared statements

Before a database runs SQL, it parses the text and plans how to execute it. A prepared statement does that work once, so you can run the same statement many times with different values:

```go
stmt, err := db.PrepareContext(ctx, "SELECT name FROM products WHERE id = ?")
if err != nil {
    return err
}
defer stmt.Close()

for _, id := range []int64{1, 2, 3} {
    var name string
    if err := stmt.QueryRowContext(ctx, id).Scan(&name); err != nil {
        return err
    }
    fmt.Println(name) // Keyboard, Mouse, Monitor
}
```

A prepared statement belongs to the database connection it was prepared on. Because `*sql.DB` is a pool, `database/sql` handles this for you: when a `*sql.Stmt` runs on a connection where it has not been prepared yet, `database/sql` prepares it there first. Under heavy traffic that can mean one statement is prepared on many connections. Close statements you no longer need, or the database keeps them.

To use a statement you prepared on `db` inside a transaction, convert it with `tx.StmtContext(ctx, stmt)`.

In most code you do not need `PrepareContext` at all. Passing SQL with placeholders straight to `QueryContext` is just as safe from injection, and many drivers prepare and cache statements on their own. The pgx driver, for example, caches prepared statements on each connection by default. Reach for explicit prepared statements when you run the same statement many times in a loop.

## 9 PostgreSQL

### 9.1 Choosing a driver

Two drivers are common for PostgreSQL. `github.com/lib/pq` was the standard choice for years, but it is now in maintenance mode, and its own README recommends pgx. `github.com/jackc/pgx/v5` is actively developed and supports more PostgreSQL features.

pgx can be used in two ways. Through `database/sql`, it works like every other driver in this chapter, and everything in sections 2 to 8 applies. Through its own API, called native pgx, you get more PostgreSQL features and better performance, but your code depends on pgx directly.

### 9.2 pgx through `database/sql`

```go
import (
    "database/sql"

    _ "github.com/jackc/pgx/v5/stdlib"
)

db, err := sql.Open("pgx", "postgres://app:secret@localhost:5432/shop?sslmode=disable")
```

The driver name is `"pgx"`, and the DSN is a URL. If the server is not running, `PingContext` reports it:

```text
failed to connect to `host=localhost user=app database=shop`: dial error (dial tcp [::1]:5432: connect: connection refused)
```

Two things differ from SQLite. Placeholders are numbered: `$1`, `$2`. And `LastInsertId` is not supported. Use `RETURNING` to get generated values back from an `INSERT`, and read them with `QueryRowContext`:

```go
var id int64
err := db.QueryRowContext(ctx,
    "INSERT INTO products (name, price_cents, stock) VALUES ($1, $2, $3) RETURNING id",
    "Keyboard", 4999, 50,
).Scan(&id)
```

### 9.3 Native pgx with `pgxpool`

`pgxpool` is pgx's own connection pool. It plays the same role as `*sql.DB`: create one at startup and share it.

```go
import (
    "github.com/jackc/pgx/v5"
    "github.com/jackc/pgx/v5/pgxpool"
)

pool, err := pgxpool.New(ctx, "postgres://app:secret@localhost:5432/shop")
if err != nil {
    return err
}
defer pool.Close()
```

The methods look like the `database/sql` ones without the `Context` suffix, and they always take a context:

```go
var id int64
err = pool.QueryRow(ctx,
    "INSERT INTO products (name, price_cents, stock) VALUES ($1, $2, $3) RETURNING id",
    "Keyboard", 4999, 50,
).Scan(&id)
```

pgx can scan rows straight into structs, which removes the `rows.Next` loop from section 4.2. `pgx.CollectRows` reads every row, calls a function for each one, and closes the rows for you. `pgx.RowToStructByName` matches columns to struct fields by the `db` tag:

```go
type ProductRow struct {
    ID         int64  `db:"id"`
    Name       string `db:"name"`
    PriceCents int64  `db:"price_cents"`
}

rows, err := pool.Query(ctx,
    "SELECT id, name, price_cents FROM products WHERE price_cents < $1", 10000)
if err != nil {
    return err
}
products, err := pgx.CollectRows(rows, pgx.RowToStructByName[ProductRow])
```

Native pgx has its own "no rows" error, `pgx.ErrNoRows`. Checking for `sql.ErrNoRows` against native pgx code never matches, and a missing row then looks like a server failure:

```go
err := pool.QueryRow(ctx, "SELECT name FROM products WHERE id = $1", id).Scan(&name)
if errors.Is(err, pgx.ErrNoRows) {
    return ErrNotFound
}
```

For queries with many values, `pgx.NamedArgs` lets you name the placeholders:

```go
_, err = pool.Exec(ctx,
    "UPDATE products SET price_cents = @price WHERE name = @name",
    pgx.NamedArgs{"price": 3999, "name": "Keyboard"},
)
```

Transactions work like `withTx` from section 7.4. `pgx.BeginTxFunc` commits when the function returns `nil` and rolls back otherwise:

```go
err = pgx.BeginTxFunc(ctx, pool, pgx.TxOptions{}, func(tx pgx.Tx) error {
    _, err := tx.Exec(ctx, "UPDATE products SET stock = stock - 1 WHERE id = $1", productID)
    return err
})
```

### 9.4 PostgreSQL error codes

Every PostgreSQL error has a five-character code. pgx exposes it through `*pgconn.PgError`. Checking the code lets you turn a database error into a meaningful error for your program, instead of a generic failure:

```go
import "github.com/jackc/pgx/v5/pgconn"

var ErrDuplicateName = errors.New("a product with this name already exists")

_, err := pool.Exec(ctx,
    "INSERT INTO products (name, price_cents, stock) VALUES ($1, $2, $3)", name, price, stock)

var pgErr *pgconn.PgError
if errors.As(err, &pgErr) && pgErr.Code == "23505" {
    return ErrDuplicateName
}
```

The codes you will meet most often:

| Code | Meaning |
| --- | --- |
| `23505` | unique violation: a duplicate value in a `UNIQUE` column |
| `23503` | foreign key violation: a reference to a row that does not exist |
| `23514` | check violation: a `CHECK` rule failed |
| `40001` | serialization failure: retry the whole transaction |
| `40P01` | deadlock detected: retry the whole transaction |

A transaction at the serializable level can fail with `40001` even when your code is correct (section 7.5). The fix is to run the whole transaction again. A small retry loop handles it:

```go
func retrySerializable(ctx context.Context, pool *pgxpool.Pool, fn func(tx pgx.Tx) error) error {
    var err error
    for attempt := 0; attempt < 3; attempt++ {
        err = pgx.BeginTxFunc(ctx, pool, pgx.TxOptions{IsoLevel: pgx.Serializable}, fn)

        var pgErr *pgconn.PgError
        if !errors.As(err, &pgErr) || pgErr.Code != "40001" {
            return err // success, or an error that retrying will not fix
        }
    }
    return err
}
```

The function passed in must not have side effects outside the database, such as sending an email, because it may run more than once.

### 9.5 Features specific to PostgreSQL

`COPY` loads many rows far faster than one `INSERT` per row. pgx exposes it as `CopyFrom`:

```go
newProducts := [][]any{
    {"Cable", 499, 100},
    {"Stand", 2999, 20},
}
count, err := pool.CopyFrom(ctx,
    pgx.Identifier{"products"},
    []string{"name", "price_cents", "stock"},
    pgx.CopyFromRows(newProducts),
)
```

A batch sends several statements to the server in one round trip, instead of one round trip each:

```go
batch := &pgx.Batch{}
batch.Queue("UPDATE products SET stock = stock - 1 WHERE id = $1", 1)
batch.Queue("UPDATE products SET stock = stock - 1 WHERE id = $1", 2)

results := pool.SendBatch(ctx, batch)
if _, err := results.Exec(); err != nil { // result of the first statement
    return err
}
if _, err := results.Exec(); err != nil { // result of the second statement
    return err
}
if err := results.Close(); err != nil {
    return err
}
```

PostgreSQL has array and JSON column types, and pgx scans them into Go slices and maps directly:

```go
var tags []string            // from a text[] column
var attributes map[string]any // from a jsonb column
err := pool.QueryRow(ctx,
    "SELECT tags, attributes FROM products WHERE id = $1", id,
).Scan(&tags, &attributes)
```

Arrays also solve a common problem: finding rows whose id is in a Go slice. You cannot put a slice into `IN (?)`, but you can pass it as one array value:

```go
ids := []int64{1, 2, 3}
rows, err := pool.Query(ctx, "SELECT id, name FROM products WHERE id = ANY($1)", ids)
```

`LISTEN` and `NOTIFY` let one connection receive messages that another sends through the database. Listening needs a dedicated connection, so take one out of the pool with `Acquire`:

```go
conn, err := pool.Acquire(ctx)
if err != nil {
    return err
}
defer conn.Release()

if _, err := conn.Exec(ctx, "LISTEN new_orders"); err != nil {
    return err
}
for {
    n, err := conn.Conn().WaitForNotification(ctx)
    if err != nil {
        return err
    }
    fmt.Println("new order:", n.Payload)
}
```

Any other connection can then run `NOTIFY new_orders, '42'`, and the loop prints `new order: 42`.

## 10 MySQL

MySQL uses `database/sql` with the driver `github.com/go-sql-driver/mysql`. Everything in sections 2 to 8 applies. The differences are in the DSN, a few driver options, and MySQL's own behavior.

The DSN has the form `user:password@tcp(host:port)/dbname?options`. Instead of writing it by hand, you can build it with `mysql.Config`, which also handles special characters in passwords:

```go
import "github.com/go-sql-driver/mysql"

cfg := mysql.NewConfig()
cfg.User = "app"
cfg.Passwd = "secret"
cfg.Net = "tcp"
cfg.Addr = "127.0.0.1:3306"
cfg.DBName = "shop"
cfg.ParseTime = true

fmt.Println(cfg.FormatDSN()) // app:secret@tcp(127.0.0.1:3306)/shop?parseTime=true
db, err := sql.Open("mysql", cfg.FormatDSN())
```

`ParseTime` (`parseTime=true` in the DSN) is the option people forget most. Without it, the driver returns `DATE` and `DATETIME` columns as raw bytes, and scanning them into a `time.Time` fails with an error like `unsupported Scan, storing driver.Value type []uint8 into type *time.Time`. With it, they scan into `time.Time`. The `Loc` option (`loc` in the DSN) sets the time zone used to interpret those values. It defaults to UTC.

Placeholders are `?`, as in SQLite. MySQL has no `RETURNING`, but `LastInsertId` works, so creating a product looks exactly like `CreateProduct` in section 3.1.

For text, use the `utf8mb4` character set in your tables. MySQL's older `utf8` character set stores at most 3 bytes per character and cannot store emoji, which need 4. Recent versions of the Go driver already use `utf8mb4` for the connection, but the table's character set must match.

MySQL error numbers work like PostgreSQL error codes. A duplicate value in a unique column is error 1062:

```go
var myErr *mysql.MySQLError
if errors.As(err, &myErr) && myErr.Number == 1062 {
    return ErrDuplicateName
}
```

Two MySQL behaviors affect transactions. First, transactions work only with the InnoDB storage engine, which is the default. Tables created with the old MyISAM engine ignore transactions, so a rollback does not undo anything. If a rollback seems to have no effect, check the table's engine. Second, InnoDB's default isolation level is repeatable read, while PostgreSQL's is read committed. Code that moves from one database to the other can see different results from the same transaction.

## 11 SQLite

SQLite is different from the other databases in this chapter. There is no server. The whole database is one file, and the driver reads and writes that file directly from your process. That makes SQLite a good fit for command-line tools, desktop apps, small services, and local development.

### 11.1 Two drivers

`github.com/mattn/go-sqlite3`, used so far, wraps the official SQLite C code. It is widely used, but it needs `cgo`, which makes cross-compiling harder and rules out fully static builds with `CGO_ENABLED=0`.

`modernc.org/sqlite` is SQLite translated into pure Go. It needs no C compiler and cross-compiles like any Go package. It is somewhat slower. Its driver name is `"sqlite"`, not `"sqlite3"`.

The two drivers write DSN options differently:

| Option | `mattn/go-sqlite3` | `modernc.org/sqlite` |
| --- | --- | --- |
| Enable WAL | `_journal_mode=WAL` | `_pragma=journal_mode(WAL)` |
| Wait for locks | `_busy_timeout=5000` | `_pragma=busy_timeout(5000)` |
| Enforce foreign keys | `_foreign_keys=1` | `_pragma=foreign_keys(1)` |

```go
db, err := sql.Open("sqlite3", "shop.db?_journal_mode=WAL&_busy_timeout=5000&_foreign_keys=1")
```

SQLite does not check `REFERENCES` rules unless foreign keys are turned on for the connection. With `_foreign_keys=1`, inserting an order for product 999 fails with `FOREIGN KEY constraint failed`. Turn it on, because otherwise the `REFERENCES` in your schema has no effect.

### 11.2 One writer at a time

SQLite allows many readers at once but only one writer for the whole database. Go's pool opens several connections, so two goroutines can try to write at the same moment. The second writer waits for the lock for as long as the busy timeout allows, then fails. This test holds a write open in one transaction and tries a second write with a 100-millisecond busy timeout:

```go
db, _ := sql.Open("sqlite3", "lock.db?_busy_timeout=100")

tx, _ := db.BeginTx(ctx, nil)
tx.ExecContext(ctx, "INSERT INTO t VALUES (1)") // tx now holds the write lock

_, err := db.ExecContext(ctx, "INSERT INTO t VALUES (2)")
fmt.Println(err) // database is locked, after 100ms
```

Three settings make this manageable.

WAL mode (`_journal_mode=WAL`) changes how SQLite writes to disk so that readers do not block the writer and the writer does not block readers. Only writers block each other.

The busy timeout (`_busy_timeout`) sets how long a writer waits for the lock before returning `database is locked`. The `mattn` driver defaults to 5000 milliseconds. Keep your write transactions short so waits stay well under that.

For programs that write a lot, allow only one connection for writing. With `SetMaxOpenConns(1)`, writers wait in Go's pool instead of fighting for SQLite's lock. A common setup uses two `*sql.DB` values for the same file: one with a single connection for writes, and one with several connections for reads.

```go
writeDB, err := sql.Open("sqlite3", "shop.db?_journal_mode=WAL&_busy_timeout=5000&_foreign_keys=1")
writeDB.SetMaxOpenConns(1)

readDB, err := sql.Open("sqlite3", "file:shop.db?_journal_mode=WAL&_busy_timeout=5000&mode=ro")
readDB.SetMaxOpenConns(8)
```

`mode=ro` opens the file read-only, so a write through `readDB` fails with `attempt to write a readonly database`. The `file:` prefix is required for this option. Without it, SQLite ignores `mode=ro`, and writes through `readDB` quietly succeed.

### 11.3 In-memory databases

The DSN `:memory:` creates a database that lives in memory and disappears when closed. It is handy for tests, with one catch: each connection gets its own separate in-memory database. With a pool of several connections, a table created on one connection does not exist on another:

```go
db, _ := sql.Open("sqlite3", ":memory:")
c1, _ := db.Conn(ctx)
c2, _ := db.Conn(ctx)

c1.ExecContext(ctx, "CREATE TABLE t (x INTEGER)")
_, err := c2.ExecContext(ctx, "INSERT INTO t VALUES (1)")
fmt.Println(err) // no such table: t
```

In normal code you would not take connections by hand, but the pool does the same thing behind your back, so the error appears at random. Fix it by limiting the pool to one connection with `db.SetMaxOpenConns(1)`.

## 12 MongoDB

### 12.1 Documents instead of rows

MongoDB stores documents: records shaped like JSON objects, which can contain nested objects and arrays. Documents live in collections, and collections live in a database. The closest SQL equivalents:

| SQL | MongoDB |
| --- | --- |
| table | collection |
| row | document |
| column | field |
| primary key | the `_id` field |

A product document can hold data that SQL would split across tables, such as a list of tags:

```json
{
  "_id": ObjectId("665f1c2e8b3e4a1d2c9b7a10"),
  "name": "Keyboard",
  "price_cents": 4999,
  "stock": 50,
  "tags": ["usb", "mechanical"]
}
```

MongoDB stores documents in BSON, a binary form of JSON with extra types such as dates and `ObjectId`, a 12-byte unique id that MongoDB generates when you do not supply `_id`.

MongoDB does not use `database/sql`. The examples here use version 2 of the official driver, `go.mongodb.org/mongo-driver/v2`.

### 12.2 Connecting

```go
import (
    "go.mongodb.org/mongo-driver/v2/bson"
    "go.mongodb.org/mongo-driver/v2/mongo"
    "go.mongodb.org/mongo-driver/v2/mongo/options"
)

client, err := mongo.Connect(options.Client().ApplyURI("mongodb://localhost:27017"))
if err != nil {
    return err
}
defer client.Disconnect(context.Background())

if err := client.Ping(ctx, nil); err != nil {
    return err
}

products := client.Database("shop").Collection("products")
```

A `*mongo.Client` is like `*sql.DB`. It holds a pool of connections, it is safe to use from many goroutines, and `mongo.Connect`, like `sql.Open`, does not wait for the server. Create one client at startup, check it with `Ping`, and share it.

### 12.3 Mapping documents to structs

The driver converts between Go structs and BSON documents using `bson` struct tags:

```go
type MongoProduct struct {
    ID         bson.ObjectID `bson:"_id,omitempty"`
    Name       string        `bson:"name"`
    PriceCents int64         `bson:"price_cents"`
    Stock      int           `bson:"stock"`
    Tags       []string      `bson:"tags,omitempty"`
}
```

The tag gives each field's name in the document. Without a tag, the driver uses the Go field name in lowercase, so `PriceCents` would be stored as `pricecents`. `omitempty` leaves the field out when it has its zero value. On `ID` this matters: when you insert a product with an empty `ID`, the field is left out, and MongoDB generates a new `ObjectId`.

### 12.4 Filters and the `bson` types

Queries in MongoDB are documents too. A filter is a document that describes what to match. In Go you write filters with types from the `bson` package:

`bson.D` is an ordered document, written as a list of key-value pairs: `bson.D{{"name", "Keyboard"}}`. `bson.E` is one pair inside a `bson.D`. `bson.M` is an unordered document, a Go map: `bson.M{"name": "Keyboard"}`. `bson.A` is an array: `bson.A{"usb", "mechanical"}`.

Go maps have no fixed order. For a simple filter the order of fields does not matter, but for sort specifications, multi-field indexes, and aggregation stages it does. Use `bson.D` for those, and you can use `bson.D` everywhere for consistency.

Comparison operators start with `$`. `{"price_cents": {"$lt": 10000}}` means "`price_cents` less than 10000":

```go
filter := bson.D{{"price_cents", bson.D{{"$lt", 10000}}}}
```

Other common operators are `$gt`, `$gte`, `$lte`, `$ne`, and `$in`.

### 12.5 Creating, reading, updating, and deleting

Insert a document with `InsertOne`. The result holds the generated id:

```go
res, err := products.InsertOne(ctx, MongoProduct{Name: "Keyboard", PriceCents: 4999, Stock: 50})
if err != nil {
    return err
}
id := res.InsertedID.(bson.ObjectID)
```

Read one document with `FindOne` and `Decode`. When nothing matches, `Decode` returns `mongo.ErrNoDocuments`, the MongoDB equivalent of `sql.ErrNoRows`:

```go
var p MongoProduct
err := products.FindOne(ctx, bson.D{{"_id", id}}).Decode(&p)
if errors.Is(err, mongo.ErrNoDocuments) {
    return ErrNotFound
}
if err != nil {
    return err
}
```

Read many documents with `Find`, which returns a cursor. A cursor is like `*sql.Rows`: it holds resources on the server until you close it. `cursor.All` reads every document into a slice:

```go
opts := options.Find().SetSort(bson.D{{"price_cents", 1}}).SetLimit(20)

cursor, err := products.Find(ctx, bson.D{{"price_cents", bson.D{{"$lt", 10000}}}}, opts)
if err != nil {
    return err
}
defer cursor.Close(ctx)

var cheap []MongoProduct
if err := cursor.All(ctx, &cheap); err != nil {
    return err
}
```

For large results, read one document at a time with `for cursor.Next(ctx) { cursor.Decode(&p) }` and check `cursor.Err()` afterwards, the same pattern as `rows.Next` and `rows.Err`.

Update with `UpdateOne`. The second document must use update operators such as `$set` (set a field) or `$inc` (add to a number). The driver rejects an update document without operators, because a plain document would replace the whole stored document. To replace a document on purpose, use `ReplaceOne`.

Here is the stock check from `PlaceOrder` in MongoDB. The filter matches the product only if it has enough stock, and `$inc` subtracts in the same operation:

```go
res, err := products.UpdateOne(ctx,
    bson.D{{"_id", id}, {"stock", bson.D{{"$gte", quantity}}}},
    bson.D{{"$inc", bson.D{{"stock", -quantity}}}},
)
if err != nil {
    return err
}
if res.MatchedCount == 0 {
    return ErrOutOfStock
}
```

A single update on a single document is atomic in MongoDB, so this is safe when many orders arrive at once.

Delete with `DeleteOne` or `DeleteMany`. The result's `DeletedCount` says how many documents were removed:

```go
res, err := products.DeleteOne(ctx, bson.D{{"_id", id}})
```

### 12.6 Indexes and unique fields

Without an index, MongoDB checks every document in the collection to answer a query. An index on a field makes lookups by that field fast. A unique index also rejects duplicates, like `UNIQUE` in SQL:

```go
_, err := products.Indexes().CreateOne(ctx, mongo.IndexModel{
    Keys:    bson.D{{"name", 1}},
    Options: options.Index().SetUnique(true),
})
```

Inserting a second product with the same name then fails, and `mongo.IsDuplicateKeyError(err)` returns `true`.

### 12.7 Transactions

MongoDB supports transactions across several documents and collections, with one requirement that surprises people during local development: the server must be part of a replica set or a sharded cluster. A single standalone `mongod` process cannot run transactions. You can start a local server as a one-member replica set to get around this.

Transactions run inside a session. `WithTransaction` starts the transaction, runs your function, and commits if the function returns no error. It also retries automatically on errors that MongoDB marks as temporary.

```go
session, err := client.StartSession()
if err != nil {
    return err
}
defer session.EndSession(ctx)

_, err = session.WithTransaction(ctx, func(ctx context.Context) (any, error) {
    res, err := products.UpdateOne(ctx,
        bson.D{{"_id", productID}, {"stock", bson.D{{"$gte", quantity}}}},
        bson.D{{"$inc", bson.D{{"stock", -quantity}}}},
    )
    if err != nil {
        return nil, err
    }
    if res.MatchedCount == 0 {
        return nil, ErrOutOfStock
    }
    _, err = orders.InsertOne(ctx, bson.D{{"product_id", productID}, {"quantity", quantity}})
    return nil, err
})
```

Every operation inside the function must use the `ctx` that `WithTransaction` passes in, because that context carries the session. Using the outer context runs the operation outside the transaction. This is the same mistake as calling `db` instead of `tx` in section 7.3.

Because the function can run more than once, it must not do anything outside MongoDB that cannot be repeated.

MongoDB's design often makes transactions unnecessary. Data that is read and changed together, such as an order and its line items, can live in one document, and a change to one document is always atomic. Use multi-document transactions for the cases that truly span documents.

## 13 Redis

### 13.1 What Redis is for

Redis keeps data in memory and stores it under string keys. Reads and writes are very fast, which makes Redis a good place for data that is read often and can be rebuilt if lost: cached query results, sessions, counters, rate limits, and short-lived locks. Each key can have a time to live (TTL), after which Redis deletes it.

Redis values can be plain strings, or structures such as hashes (a map of fields under one key), lists, sets, and sorted sets. You work with them through commands such as `SET`, `GET`, `INCR`, and `HSET`.

The Go client is `github.com/redis/go-redis/v9`.

### 13.2 Connecting and basic commands

```go
import "github.com/redis/go-redis/v9"

rdb := redis.NewClient(&redis.Options{
    Addr: "localhost:6379",
})
defer rdb.Close()

if err := rdb.Ping(ctx).Err(); err != nil {
    return err
}
```

A `*redis.Client`, like `*sql.DB`, holds a pool of connections and is safe to share between goroutines.

Each command is a method that takes a context and returns a command object. `.Err()` returns only the error. `.Result()` returns the value and the error:

```go
err := rdb.Set(ctx, "greeting", "hello", 10*time.Minute).Err()

value, err := rdb.Get(ctx, "greeting").Result() // "hello", nil
```

The last argument to `Set` is the TTL. A TTL of `0` means the key never expires. For cached data, always set a TTL. Keys without one pile up until Redis runs out of memory.

### 13.3 A missing key is `redis.Nil`

When a key does not exist, `Get` returns an error: `redis.Nil`. This is not a failure. It is how the client tells you the key is missing. Check for it separately from real errors:

```go
value, err := rdb.Get(ctx, "product:42").Result()
switch {
case errors.Is(err, redis.Nil):
    // key does not exist: a cache miss
case err != nil:
    return err // Redis is down, timed out, or rejected the command
default:
    fmt.Println(value)
}
```

Getting this wrong fails in two opposite ways. If you treat `redis.Nil` as an error, every cache miss becomes a failed request. If you ignore all errors from `Get`, a Redis outage looks like a stream of cache misses, and nothing alerts you.

### 13.4 Caching database reads

The most common use of Redis next to a SQL database is a cache in front of slow or frequent reads. The pattern is called cache-aside.

![Cache-aside: read from Redis first, fall back to the SQL database](assets/databases-in-go/cache-aside.svg)

```go
type ProductCache struct {
    rdb   *redis.Client
    store *Store
}

func (c *ProductCache) Product(ctx context.Context, id int64) (Product, error) {
    key := fmt.Sprintf("product:%d", id)

    data, err := c.rdb.Get(ctx, key).Bytes()
    switch {
    case err == nil:
        var p Product
        if err := json.Unmarshal(data, &p); err == nil {
            return p, nil
        }
        // unreadable cache entry: fall through and reload it
    case !errors.Is(err, redis.Nil):
        log.Printf("redis get %s: %v", key, err) // Redis failed: use the database
    }

    p, err := c.store.ProductByID(ctx, id)
    if err != nil {
        return Product{}, err
    }

    if data, err := json.Marshal(p); err == nil {
        if err := c.rdb.Set(ctx, key, data, 10*time.Minute).Err(); err != nil {
            log.Printf("redis set %s: %v", key, err)
        }
    }
    return p, nil
}
```

The cache is an optimization, so a Redis failure here is logged and the request still gets its answer from the database. When a product changes, delete its key with `rdb.Del(ctx, key)` so the next read loads the new data. The TTL puts an upper limit on how long a stale entry can survive if a delete is missed.

### 13.5 Counters and hashes

`INCR` adds 1 to a number stored under a key and returns the new value. It creates the key with value 1 if it does not exist. Redis runs each command on its own, one at a time, so two clients calling `Incr` at the same moment never lose an update:

```go
views, err := rdb.Incr(ctx, "views:product:42").Result() // 1, then 2, then 3...
```

A hash stores several fields under one key, which suits small records:

```go
err := rdb.HSet(ctx, "session:abc123", "user_id", 7, "cart_items", 2).Err()

fields, err := rdb.HGetAll(ctx, "session:abc123").Result()
// map[string]string{"user_id": "7", "cart_items": "2"}
```

Redis stores all values as strings, so numbers come back as strings.

### 13.6 Pipelines and `MULTI`/`EXEC`

Each command is a round trip over the network. A pipeline collects several commands and sends them together, which saves round trips. Results are available only after `Exec`:

```go
pipe := rdb.Pipeline()
incr := pipe.Incr(ctx, "views:product:42")
pipe.Expire(ctx, "views:product:42", 24*time.Hour)

if _, err := pipe.Exec(ctx); err != nil {
    return err
}
fmt.Println(incr.Val()) // read the result after Exec
```

A pipeline does not stop other clients' commands from running between yours. When commands must run together with nothing in between, use `TxPipeline`, which wraps them in Redis's `MULTI` and `EXEC` commands. This rate limiter allows each user a fixed number of requests per minute. `Incr` and `Expire` run together, so a key can never be left without its expiry:

```go
func allow(ctx context.Context, rdb *redis.Client, userID string, limit int64) (bool, error) {
    key := "rate:" + userID + ":" + time.Now().UTC().Format("200601021504") // one key per minute

    pipe := rdb.TxPipeline()
    count := pipe.Incr(ctx, key)
    pipe.Expire(ctx, key, time.Minute)
    if _, err := pipe.Exec(ctx); err != nil {
        return false, err
    }
    return count.Val() <= limit, nil
}
```

`MULTI`/`EXEC` in Redis is not a SQL transaction. If one queued command fails, the others still run, and nothing is rolled back. And you cannot read a value and then decide what to write inside `MULTI`, because no command runs until `EXEC`.

### 13.7 Read, decide, write: `WATCH` and Lua scripts

To read a value and write based on it safely, Redis offers two tools.

`WATCH` gives you optimistic locking. You watch a key, read it, and queue writes. If another client changes the key before your `EXEC`, Redis discards your writes and go-redis returns `redis.TxFailedErr`, and you try again:

```go
err := rdb.Watch(ctx, func(tx *redis.Tx) error {
    stock, err := tx.Get(ctx, "stock:42").Int()
    if err != nil {
        return err
    }
    if stock < quantity {
        return ErrOutOfStock
    }
    _, err = tx.TxPipelined(ctx, func(pipe redis.Pipeliner) error {
        pipe.Set(ctx, "stock:42", stock-quantity, 0)
        return nil
    })
    return err
}, "stock:42")

if errors.Is(err, redis.TxFailedErr) {
    // another client changed stock:42 first: run the function again
}
```

A Lua script runs on the Redis server as one command. No other command runs while it executes, so it can read, decide, and write without any gap. The same stock check as a script:

```go
var takeStock = redis.NewScript(`
local stock = tonumber(redis.call("GET", KEYS[1]) or "0")
local want = tonumber(ARGV[1])
if stock < want then
    return -1
end
return redis.call("DECRBY", KEYS[1], want)
`)

left, err := takeStock.Run(ctx, rdb, []string{"stock:42"}, quantity).Int()
if err != nil {
    return err
}
if left < 0 {
    return ErrOutOfStock
}
```

`KEYS` holds the key names you pass and `ARGV` holds the other arguments. Scripts are usually simpler than `WATCH`, because they need one round trip and no retry loop.

### 13.8 A simple lock

Sometimes only one copy of your service should do a job at a time, such as a nightly report. `SetNX` sets a key only if it does not already exist, which gives you a lock. The TTL releases the lock if the holder crashes. The value is a random token, so that you delete only your own lock:

```go
token := uuid.NewString() // any unique random string

ok, err := rdb.SetNX(ctx, "lock:nightly-report", token, 30*time.Second).Result()
if err != nil {
    return err
}
if !ok {
    return nil // someone else holds the lock
}
defer releaseLock.Run(context.Background(), rdb, []string{"lock:nightly-report"}, token)

// ... do the job, finishing well within 30 seconds ...
```

Releasing needs a check and a delete with no gap between them. Otherwise, if your lock expired and another process took it, you would delete their lock. So the release is a Lua script:

```go
var releaseLock = redis.NewScript(`
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
end
return 0
`)
```

This lock is good enough for avoiding duplicate work. If running a job twice would corrupt data, a lock based on one Redis server is not enough, because Redis can lose recent writes when it fails over.

### 13.9 Publish and subscribe

Redis can also pass messages between processes. One client subscribes to a channel, and others publish to it:

```go
sub := rdb.Subscribe(ctx, "orders")
defer sub.Close()

go func() {
    for msg := range sub.Channel() {
        fmt.Println("order placed:", msg.Payload)
    }
}()

rdb.Publish(ctx, "orders", "42")
```

Messages go only to clients subscribed at that moment. A subscriber that is offline misses them. For messages that must not be lost, use Redis Streams or a message queue.

## 14 Organizing database code

### 14.1 Keep SQL in one place

The `Store` type in this chapter holds all the SQL for the shop. The rest of the program calls methods like `ProductByID` and `PlaceOrder` and never sees SQL, `*sql.Rows`, or `sql.ErrNoRows`. This arrangement is often called the repository pattern.

Code that uses the store can depend on an interface that lists only the methods it needs. The interface belongs next to the code that uses it, not next to the store:

```go
// in the HTTP handler package
type productGetter interface {
    ProductByID(ctx context.Context, id int64) (Product, error)
}

type Handler struct {
    store productGetter
}
```

In unit tests for the handler, you can pass a small fake that implements `ProductByID`, without any database. Test the `Store` itself against a real database, ideally the same kind you use in production. SQLite and PostgreSQL differ in placeholders, types, and error messages, so tests against SQLite do not prove that PostgreSQL code works. Tools such as Testcontainers start a real database in Docker for a test run.

Turn database errors into your own errors at the store boundary, as `ProductByID` does with `ErrNotFound` and the insert code does with `ErrDuplicateName`. Callers then handle "not found" and "duplicate" without knowing which database you use.

### 14.2 The N+1 query problem

Suppose a page lists recent orders with their product names. A natural first version loads the orders, then loads each order's product:

```go
orders, _ := store.RecentOrders(ctx) // 1 query
for _, o := range orders {
    p, _ := store.ProductByID(ctx, o.ProductID) // 1 more query per order
    fmt.Println(o.ID, p.Name)
}
```

With 50 orders this runs 51 queries, each a round trip to the database. This is called the N+1 problem, and it gets slower as the data grows. One query with a `JOIN` gets the same result:

```go
rows, err := db.QueryContext(ctx, `
    SELECT o.id, o.quantity, p.name
    FROM orders o
    JOIN products p ON p.id = o.product_id
    ORDER BY o.id`)
```

```text
1 2 Mouse
2 1 Keyboard
3 1 Keyboard
```

When a `JOIN` does not fit, load all the related rows in a second query using the list of ids: `WHERE id = ANY($1)` in PostgreSQL (section 9.5), or `sqlx.In` for databases that need `IN (?, ?, ?)`.

### 14.3 Libraries on top of `database/sql`

Writing `Scan` calls for every query gets repetitive. Three kinds of tools reduce the repetition.

`github.com/jmoiron/sqlx` extends `database/sql` with methods that scan into structs using `db` tags. You still write all the SQL:

```go
type ProductRow struct {
    ID         int64  `db:"id"`
    Name       string `db:"name"`
    PriceCents int64  `db:"price_cents"`
}

dbx := sqlx.NewDb(db, "sqlite3")

var p ProductRow
err := dbx.GetContext(ctx, &p, "SELECT id, name, price_cents FROM products WHERE id = ?", 1)
// {ID:1 Name:Keyboard PriceCents:4999}; sql.ErrNoRows if missing

var all []ProductRow
err = dbx.SelectContext(ctx, &all, "SELECT id, name, price_cents FROM products ORDER BY id")
```

`sqlc` works at build time. You write SQL queries in `.sql` files with a comment naming each one, and `sqlc` generates Go functions and structs with the right types. There is no reflection at run time, and a query that does not match the schema fails when you generate the code, not in production.

ORMs such as GORM map structs to tables and build the SQL for you. They make simple create, read, update, and delete code short. The cost is that you do not see the SQL, so problems such as N+1 queries and slow generated queries are harder to spot. Many Go teams prefer `sqlc` or `sqlx`, which keep the SQL visible.

### 14.4 Migrations

A schema changes over the life of a program: new tables, new columns, new indexes. Migrations are numbered SQL files, each describing one change, applied in order. A table in the database records which ones have already run, so each runs exactly once on each database.

```text
migrations/
    0001_create_products.up.sql
    0001_create_products.down.sql
    0002_create_orders.up.sql
    0002_create_orders.down.sql
```

The `up` file applies the change and the `down` file undoes it. `github.com/golang-migrate/migrate` and `github.com/pressly/goose` are the common tools. Keep migrations in version control, review them like code, and run them from your deploy process rather than by hand against production.

## 15 Exercises

1. This function sometimes makes the service hang after a few hours. Find the bug.

   ```go
   func (s *Store) FirstExpensive(ctx context.Context) (string, error) {
       rows, err := s.db.QueryContext(ctx, "SELECT name, price_cents FROM products")
       if err != nil {
           return "", err
       }
       for rows.Next() {
           var name string
           var price int64
           if err := rows.Scan(&name, &price); err != nil {
               return "", err
           }
           if price > 10000 {
               return name, nil
           }
       }
       return "", rows.Err()
   }
   ```

2. A service starts without errors, but the first request fails with `connection refused`. The startup code calls only `sql.Open`. What is missing?
3. Write `Restock(ctx, productID int64, amount int) error`, which adds `amount` to a product's stock and returns `ErrNotFound` when the product does not exist. Use one statement.
4. A cache function returns an error whenever `rdb.Get` returns an error. What happens to users after a deploy that empties Redis?
5. In section 7.2, why does `PlaceOrder` not first run `SELECT stock` and then decide in Go whether to run the `UPDATE`?

### Solutions

1. The rows are never closed. When the loop returns early at `return name, nil`, `rows.Next` has not reached the end, so the connection stays borrowed. Each call that finds an expensive product keeps one connection, until the pool is empty and every query waits. Add `defer rows.Close()` after the error check. Better still, let the database find the row: `SELECT name FROM products WHERE price_cents > 10000 LIMIT 1` with `QueryRowContext`.
2. `sql.Open` does not connect (section 2.2). Call `db.PingContext` with a timeout at startup and stop the program if it fails.
3. Use `RowsAffected` to detect a missing product:

   ```go
   func (s *Store) Restock(ctx context.Context, productID int64, amount int) error {
       res, err := s.db.ExecContext(ctx,
           "UPDATE products SET stock = stock + ? WHERE id = ?", amount, productID)
       if err != nil {
           return err
       }
       n, err := res.RowsAffected()
       if err != nil {
           return err
       }
       if n == 0 {
           return ErrNotFound
       }
       return nil
   }
   ```

4. Every key is missing, so every `Get` returns `redis.Nil`, and the function treats each miss as a failure. Every request fails until something fills the cache, and nothing fills it, because the code never reaches the database. Check `errors.Is(err, redis.Nil)` and load from the database on a miss.
5. Between the `SELECT` and the `UPDATE`, another request can buy the same items. Both requests see enough stock, both update, and the stock goes negative. Putting the condition in the `UPDATE` (`WHERE stock >= ?`) makes the check and the change one operation.

## Summary

- `database/sql` is one API for SQL databases. A driver, imported with `_`, supplies the protocol for a specific database.
- `sql.Open` does not connect. Call `PingContext` at startup.
- `*sql.DB` is a pool of connections, safe for concurrent use. Create one and share it. Limit it with `SetMaxOpenConns` and watch it with `Stats`.
- Use `ExecContext` for statements without rows, `QueryRowContext` for one row, and `QueryContext` for many.
- For `QueryContext`, always check the error, `defer rows.Close()`, loop with `rows.Next`, and check `rows.Err()`.
- `sql.ErrNoRows`, `pgx.ErrNoRows`, `mongo.ErrNoDocuments`, and `redis.Nil` mean "not found". Handle them separately from real errors, and turn them into your own `ErrNotFound`.
- Scan `NULL` columns into `sql.Null[T]` or a pointer.
- Pass every value through a placeholder. Never build SQL from user input. Use an allowlist for column names.
- Pass a context with a deadline to every call, starting from the request's context.
- Start transactions with `BeginTx`, `defer tx.Rollback()`, run every statement on `tx`, and finish with `Commit`. Put conditions such as a stock check inside the `UPDATE`.
- PostgreSQL uses `$1` placeholders and `RETURNING`. Native pgx adds struct scanning, `COPY`, batches, arrays, and `LISTEN`/`NOTIFY`. Error codes such as `23505` and `40001` tell you what went wrong.
- MySQL needs `parseTime=true` for time columns, `utf8mb4` tables, and InnoDB for transactions.
- SQLite has one writer at a time. Use WAL, a busy timeout, foreign keys on, and a single-connection pool for writes. `:memory:` gives each connection its own database.
- MongoDB stores BSON documents. Use `bson.D` for ordered documents, update operators for updates, and a replica set for transactions, with the transaction's context passed to every call.
- Redis keeps data in memory with TTLs. Use it for caches, counters, rate limits, and locks. Pipelines save round trips, `TxPipeline` groups commands, and Lua scripts make read-decide-write safe.
- Keep SQL inside a store type, avoid N+1 queries with `JOIN`s, and manage schema changes with migrations.

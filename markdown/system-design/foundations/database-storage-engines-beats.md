# Database Storage Engines — A Staff-Level Deep Dive

## 1. The 38 Bytes

Your application sends 38 bytes down a socket:

```sql
SELECT * FROM users WHERE id = 42;
```

Roughly 200 microseconds later, a row comes back. In that 200 µs the database split itself in half and one half answered a question the other half asked.

The asking half is the **query engine**: it reads the bytes off the socket, parses them into a tree, resolves `users` to a real table, picks an access path (probably an index scan on the primary key), and finally calls something that looks like this:

```
tuple = access_method.fetch_by_tid(users_pkey, key=42)
```

That single call crosses into the other half — the **storage engine** — and everything after it is a story about disks, pages, caches, and logs. The query engine asks *what rows do I want?* The storage engine answers *here are those bytes, fast and durable.*

The seam between them is small and stable. Four calls do most of the work:

```
open_scan(index, range)
fetch_by_tid(table, tid)
insert_tuple(table, bytes)
update_tuple(table, tid, bytes)
```

Above that seam lives parsing, planning, optimization, type checking — a separate discipline with its own books. Below it lives this article: the data structures that make those four calls fast, the durability tricks that make them survive a power loss, and the tradeoffs that decide whether your database is good at writes or good at reads (it almost never gets to be both).

The next move is to look at *why* the storage engine's job is hard. The answer is one number.

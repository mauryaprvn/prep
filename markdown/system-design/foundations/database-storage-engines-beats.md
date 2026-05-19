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

---

## 2. The 1000× Cliff

If you remember one number from this article, remember this: **DRAM is about 100 nanoseconds. An SSD is about 100 microseconds.** A factor of a thousand. Six orders of magnitude separate the CPU register from cloud object storage.

![Storage hierarchy and latency](./assets/database-storage-engines/02-storage-hierarchy.svg)

| Tier | Latency | What it costs you, relative to DRAM |
|---|---|---|
| L1 cache | 1 ns | a tenth of a DRAM read |
| DRAM | 100 ns | 1 |
| NVMe SSD (random) | 100 µs | 1,000 |
| HDD (random) | 5–10 ms | 50,000–100,000 |
| Cloud object store | 50–100 ms | 500,000–1,000,000 |

Every storage-engine design choice is downstream of that cliff. Three consequences follow, and they shape the rest of this article.

**Buffer-pool misses dominate latency.** Once a query falls off the DRAM ledge it spends ~100 µs touching the disk — far more than the few microseconds spent parsing, planning, and walking the index combined. The engine's first job is therefore not "be clever," it is *touch the disk as rarely as possible.*

**Sequential I/O crushes random I/O.** A modern NVMe sustains several GB/s sequentially but caps near 1 GB/s on 4 KB random reads. On a spinning disk the gap is 100×. Designs that turn random writes into sequential writes win — that one sentence is the entire intuition behind LSM trees, a few beats from now.

**The unit of I/O is the page, not the byte.** The OS reads in 4 KB blocks. The database stacks its own 8 KB or 16 KB pages on top. Touching one byte costs the same as touching the whole page, so every page had better be packed dense.

That third consequence is the bridge. If the page is the unit, the engine had better have a precise idea of what a page *looks like* — what goes in the header, what goes in the body, and how a single row finds a home inside it.

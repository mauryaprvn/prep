# Redis Memory Layout

## 1. The memory behind one counter key

The quiz game from [note 1](01-keys-values-and-commands.md) plans its Redis instance. A first estimate multiplies each key count by its value size: a rate-limit counter holds two digits, a session holds three short fields, and a leaderboard entry is a name and a score. By that estimate everything fits in a few hundred megabytes. The real number is several times larger, because every key carries a set of objects around its value.

### 1.1 The objects behind one key

Take `rl:player:42:1005`, holding 11 with a 60-second TTL. Redis finds a key with a hash table, so the key lives in a bucket array, and the bucket points to the objects that hold the key, the value, and the deadline:

![The objects that store rl:player:42:1005 and its TTL](assets/how-a-key-is-stored-in-memory/01-one-key.svg)

Each object has its own job:

- The **bucket array** gives O(1) lookup. Redis hashes the key, takes the hash modulo the array size, and reads that slot. Each slot is an 8-byte pointer.
- A **dict entry** holds three pointers: the key, the value, and the next entry in the same bucket. Two keys that hash to the same slot form a chain through `next`.
- The key is an **SDS** (simple dynamic string): a small header with the length, the bytes, and a trailing zero byte. Storing the length makes the key binary safe and its length an O(1) read.
- The value is a **Redis object** (`robj`, 16 bytes). It records the type the commands see (string), the encoding Redis chose for it (here an integer stored directly in the pointer field), 24 bits that eviction uses to judge how recently or often the key was used ([note 4](04-expiry-and-eviction.md)), and a reference count.
- The TTL lives in a second hash table, the **expires table**, whose entry points to the same SDS and stores the deadline in place of a value pointer. Keys without a TTL pay nothing here, and the expiry process can sample only keys that can expire.

### 1.2 Adding up the bytes

The memory allocator (jemalloc, which Redis uses on Linux) hands out memory in size classes of 8, 16, 32, 48, 64, 80 bytes and up, so a 24-byte dict entry occupies 32 bytes. The table stays between half full and full, so a key's share of the bucket array is 8 to 16 bytes. For the counter:

```text
bucket slot in the main table            ~12 B
dict entry: 3 pointers = 24 B            32 B   (allocator rounds up)
key SDS: 1 header + 17 bytes + 1         32 B
robj with the integer inside             16 B
expires entry + its bucket slot          ~44 B
total                                    ~136 B for a value of 2 digits
```

Redis can skip the 16-byte `robj` for integers from 0 to 9999 by pointing at a preallocated shared object. It does that only when eviction does not need a per-key access record, so with an LRU or LFU eviction policy every counter has its own object.

The data is 2 bytes and the key costs about 136. For any small value, memory is roughly the number of keys times 100 to 150 bytes, plus the key and value bytes. At 30 million small keys, that overhead alone is 3 to 4.5 GB.

> [!NOTE]
> Valkey 8.0 stores the key inside the dict entry, and Valkey 8.1 replaced the dict with a more compact hash table, which cuts the per-key overhead noticeably. Measure on your own version with `MEMORY USAGE key`.

## 2. Growing the key table

The bucket array has a power-of-two size. When the number of keys reaches the number of buckets, chains start to grow and lookups slow down, so Redis allocates an array twice as large and moves every entry into it, because an entry's slot depends on the array size.

Moving all entries at once would hold the main thread. The game holds about 4.2 million keys, and [note 2](02-command-execution.md) showed that one long operation delays every client. Redis instead keeps both arrays and moves entries a few buckets at a time:

![Incremental rehashing with two bucket arrays](assets/how-a-key-is-stored-in-memory/02-incremental-rehash.svg)

A rehash index marks the next bucket of the old array to move. Every command that touches the table moves one bucket, and a timer moves more for up to 1 ms every 100 ms (`activerehashing`). While both arrays exist, a lookup checks the old array and then the new one, and an insert goes into the new array, so the old array only shrinks. When the last bucket moves, Redis frees the old array.

No command pays for the whole move, but memory does. The game's 4.2 million keys sit just past 2^22 = 4,194,304, so the main table grows from 4 M to 8 M slots: from 32 MB of pointers to 64 MB, with both arrays allocated during the move. The expires table holds nearly the same keys and doubles at about the same time. At 100 M keys the same step allocates 2 GB at once.

Redis also avoids starting a resize while a forked child writes a snapshot ([note 5](05-persistence-rdb-and-aof.md)). The child shares memory pages with the parent, and writing a new array would make the kernel copy those pages. While a child runs, Redis lets the table fill to 4 keys per bucket before it resizes.

## 3. Small collections in one allocation

A session stored as a full hash table would repeat the structure from section 1 for every field: a bucket array, a dict entry per field, and an SDS for each field name and value. For the game's three-field session that comes to about 250 bytes, most of it pointers and allocator rounding around 27 bytes of data.

Redis stores small collections as a **listpack** instead: one contiguous allocation that holds all elements back to back, with no pointers.

![The session hash as listpack bytes](assets/how-a-key-is-stored-in-memory/03-listpack.svg)

The header gives the total size and the element count. Each element has an encoding byte that says whether it is a small integer or a string and how long it is, then the data, then a back-length byte so Redis can also walk from the end. Small integers such as 42 take one byte. A hash stores field and value as alternating elements. The whole session is 42 bytes, which the allocator rounds to 48, about a fifth of the hash-table layout.

Finding a field in a listpack means scanning from the start. That is fine while the listpack is small: a few hundred bytes sit in a handful of CPU cache lines, so the scan costs about as much as one hash lookup in a scattered table. As the listpack grows, the scan and every insert in the middle (which shifts the bytes after it) cost more. Redis therefore converts a collection to its full structure once it passes a size limit.

## 4. When a collection converts

Each type has two limits: a maximum number of elements and a maximum element size. Crossing either one converts the whole key to the large encoding in one O(N) step:

| Type | Small encoding | Large encoding | Converts when (7.4 defaults) |
|---|---|---|---|
| Hash | listpack | hash table | more than 512 fields, or a value over 64 bytes |
| Sorted set | listpack | skiplist + hash table | more than 128 members, or a member over 64 bytes |
| Set | intset (integers only) or listpack | hash table | more than 512 integers, or more than 128 strings, or a string over 64 bytes |
| List | one listpack | quicklist | over 8 KB |

`OBJECT ENCODING session:9f2c` shows which form a key has. Two consequences follow from that:

1. One long value converts the whole key. If a client writes a 70-byte user agent into the session, `session:9f2c` becomes a hash table, and its memory grows about five times for one field.
2. Hashes, sets, and sorted sets never convert back while the server runs. A hash that briefly held 600 fields stays a hash table after you delete 590 of them. A restart that loads the data from disk rebuilds the compact form. Lists are the exception: since 7.2, a list that shrinks to half the limit converts back.

### 4.1 Packing many small keys into hashes

At tens of millions of tiny keys, the listpack saving justifies a different key layout. The game stores each player's home region, used to route matches, for 30 million registered players. As one string key per player:

```text
region:12345678 → "eu"
key SDS 32 + dict entry 32 + bucket ~12 + value object with "eu" inside 32    ≈ 108 B
30 M keys × 108 B                                                              ≈ 3.2 GB
```

Instead, group players into hashes of 500 by dividing the ID: player 12345678 goes into hash `region:24691` (12345678 / 500), under field `178` (the remainder). Each hash stays under the 512-field limit, so it stays a listpack:

```text
one field: integer 178 (2 B + back-length 1 B) + "eu" (1 + 2 + 1 B)    ≈ 7 B
one hash: 500 fields × 7 B + header and key overhead                     ≈ 3.6 KB
30 M / 500 = 60,000 hashes × 3.6 KB                                      ≈ 220 MB
```

The same data takes about 15 times less memory. Instagram used this layout in 2011 to map 300 million photo IDs to user IDs ([write-up](https://instagram-engineering.com/storing-hundreds-of-millions-of-simple-key-value-pairs-in-redis-1091ae80f74c)). The layout has three costs:

- Each `HGET` scans up to 500 fields instead of following one hash lookup. That is microseconds, but it is CPU on the main thread for every read.
- A field cannot have its own TTL before Redis 7.4, so the layout suits data that lives as long as the bucket, such as this mapping, and not the per-minute counters.
- The bucket size must stay under the threshold. Raising `hash-max-listpack-entries` to fit larger buckets makes every access scan more; check `usec_per_call` in `INFO commandstats` before and after.

## 5. Large encodings and the commands they serve

Past the limits, each type uses the structure its commands need.

### 5.1 Sorted sets: a skiplist and a hash table

The daily board holds 2 million members, far past the 128-member limit. Its commands need two things that no single structure does well: `ZSCORE` and `ZINCRBY` need to find a member by name, and `ZRANGE` and `ZREVRANK` need members in score order. Redis keeps both structures over the same member strings: a hash table from member to score, and a **skiplist** ordered by score.

A skiplist is a sorted linked list with extra levels of forward links. Every node is on level 0, and each node also appears on the next level up with probability 1/4, so each level skips about four times as many nodes as the one below. A search starts at the top level of the header, moves forward while the next node's score is lower than the target, and drops a level when it would overshoot. That visits O(log N) nodes, about a dozen levels for 2 million members.

Each forward link also stores a **span**: the number of level-0 nodes it jumps over. Adding the spans along the search path gives the member's position, which is how `ZRANK` and `ZREVRANK` stay O(log N) without counting members:

![A six-member sorted set as a skiplist with spans, and the search path for player:42](assets/how-a-key-is-stored-in-memory/04-skiplist.svg)

The search for `player:42` (9130) takes the level-1 link from the header to `player:5` (span 2), stops there because the next level-1 node, `player:11`, has 9420, and takes one level-0 step to `player:42` (span 1). The spans add up to 3, so `player:42` is third from the lowest score: `ZRANK` returns 2 and `ZREVRANK` returns 6 − 3 = 3. An insert or a score change walks the same path, unlinks the node, and relinks it at its new position, updating the spans it passes.

A balanced tree could do the same work. Redis uses a skiplist because insertion needs no rebalancing, a range read is a walk along level 0, and spans are simple to maintain.

Each member costs a skiplist node (about 53 bytes on average, including its share of upper-level links), its SDS (16 bytes for a name like `player:1234567`), and a dict entry with its bucket slot (about 44 bytes):

```text
one member                       ≈ 113 B
one daily board, 2 M members     ≈ 230 MB
seven boards kept for a week     ≈ 1.6 GB
```

Old boards are read only for their top entries. Trimming each board to its top 1,000 at midnight with `ZREMRANGEBYRANK lb:daily:2026-11-27 0 -1001` keeps the week's history in a few hundred kilobytes, and only today's board stays full size.

### 5.2 Lists: a linked list of listpacks

A list past 8 KB becomes a **quicklist**: a doubly linked list whose nodes are listpacks of up to 8 KB each. A plain linked list would spend two pointers on every element, and one huge listpack would shift megabytes on every insert at the front. The quicklist keeps pointers per node, not per element, and inserts shift at most one node's bytes. `LPUSH` and `RPOP` touch only the end nodes, which is why a queue stays O(1) at any length.

### 5.3 Strings: integer, embedded, and raw

A string value that parses as a 64-bit integer is stored inside the `robj` pointer field, which is why `INCR` needs no allocation. A string of up to 44 bytes is stored in the same allocation as its `robj` (the **embstr** encoding), because 16 bytes of object, 3 of header, 44 of data, and a zero byte fill exactly one 64-byte size class. A longer string, or one changed in place by `APPEND`, gets its own allocation. The profile JSON is about 200 bytes, so it uses that third form.

## 6. Sizing the game's instance

Putting the pieces together, with the per-key cost from each section:

| Data | Keys or members | Bytes each | Total |
|---|---|---|---|
| Sessions: 3-field listpack hash, 72-byte key, TTL | 3 M sessions | ~232 | ~700 MB |
| Profile cache: 200-byte JSON string, TTL | 1 M profiles | ~360 | ~360 MB |
| Daily leaderboard, today's board at full size | 2 M members | ~113 | ~230 MB |
| Past six boards, trimmed to the top 1,000 | 6 × 1,000 members | ~113 | ~1 MB |
| Rate-limit counters for the current and previous minute | ~200,000 keys | ~136 | ~27 MB |
| Region map, packed into hashes of 500 | 60,000 hashes | ~3,600 | ~220 MB |
| Total `used_memory` | | | ~1.5 GB |

This is the memory that holds data. The host needs more: allocator fragmentation, room for the next table doubling, client buffers, and the extra memory a snapshot uses while it runs ([note 5](05-persistence-rdb-and-aof.md)). [Note 4](04-expiry-and-eviction.md) sets the memory limit and decides what happens when it is reached.

To check an estimate against a running server, `MEMORY USAGE key` reports one key's bytes, `INFO memory` reports the totals, and `redis-cli --bigkeys` and `--memkeys` sample the keyspace for the largest keys.

## 7. Incidents

### Memory jumps by tens of megabytes with no change in traffic

`used_memory` rises in one step as the keyspace grows past a few million keys, and `used_memory_overhead` shows the same step.

<details><summary>Cause and fix</summary>The key table, and usually the expires table with it, crossed a power of two and allocated a doubled bucket array while the old one still exists (section 2). Expect the step at each doubling and keep headroom for it. At 100 M keys it is about 2 GB.</details>

### CPU climbs after a memory optimization

Memory dropped after someone raised hash-max-listpack-entries to 5,000, but main-thread CPU rose and HGET latency doubled.

<details><summary>Cause and fix</summary>Hashes up to 5,000 fields now stay listpacks, so every HGET and HSET scans up to 5,000 entries. Compare usec_per_call for the hash commands before and after, and pick a bucket size that keeps scans short (section 4.1).</details>

### Session memory stays high after a cleanup

A bug wrote hundreds of debug fields into sessions. A job deleted them, but session memory did not go back down.

<details><summary>Cause and fix</summary>The sessions crossed the listpack limit and converted to hash tables, and hashes do not convert back (section 4). The sessions shrink back to listpacks on the next restart from disk, or when they expire and are recreated.</details>

## 8. Interview use

- Size memory as keys × (100 to 150 bytes + key + value), not as keys × value. Say where the overhead comes from: table slot, dict entry, key string, value object, and a second entry for a TTL.
- Keep small collections small on purpose. "A session is a hash of five short fields, so it stays a listpack at about 50 bytes."
- Offer the bucketing move when there are tens of millions of tiny keys, and name its costs: a scan per read and no per-field TTL before 7.4.
- Explain the sorted set as two structures: the hash table answers by member, the skiplist answers by score and rank, and spans make rank O(log N). Then bound the size: 2 M members is about 230 MB.
- Leave headroom: the table doubles at powers of two, and fragmentation and snapshots need memory on top of `used_memory`.

## 9. Check yourself

<details><summary>1. Why does a key with a TTL cost about 44 bytes more than the same key without one?</summary>The deadline lives in the expires table, which needs its own dict entry (32 bytes after rounding) and a bucket slot. The entry points to the same key string, so the key is not copied.</details>

<details><summary>2. During a rehash, a GET arrives for a key that has not moved yet. Where does Redis look, and where does a SET for a new key go?</summary>A lookup checks the old array and then the new one, so it finds the unmoved key in the old array. A new key goes into the new array, so the old array only loses entries.</details>

<details><summary>3. A sorted set holds 100 members with short names. Does ZRANK use spans?</summary>No. With 100 members under 64 bytes it is still a listpack, and ZRANK scans it. Spans exist only in the skiplist encoding.</details>

<details><summary>4. In the skiplist figure, which links does a search for player:7 (9800) take, and what does ZREVRANK return?</summary>Level 2 from the header to player:11 (span 4), then level 0 to player:7 (span 1). The spans add to 5, so ZRANK is 4 and ZREVRANK is 6 − 5 = 1.</details>

<details><summary>5. The region map uses hashes of 500 fields. What happens to memory if the bucket size is changed to 1,000 without changing hash-max-listpack-entries (512)?</summary>Every bucket crosses the limit and converts to a hash table, so the map grows back toward the size of one key per player, and the conversion runs once per bucket as it fills.</details>

## 10. Quick reference

```text
per small key      ~100 to 150 B of overhead + key + value; ~44 B more with a TTL
allocator classes  8, 16, 32, 48, 64, 80, ... B; a 24 B entry takes 32 B
key table          doubles at keys = buckets; both arrays exist during the incremental move
listpack           one allocation, no pointers, linear scan; hash ≤ 512 fields, zset and set ≤ 128, values ≤ 64 B
conversion         one-way for hash, set, sorted set; lists convert back at half the limit (7.2+)
sorted set         skiplist (order, rank via spans) + hash table (member → score); ~113 B per member
string             int inside the object; embstr ≤ 44 B in one 64 B allocation; raw above
inspect            OBJECT ENCODING k | MEMORY USAGE k | INFO memory | redis-cli --bigkeys --memkeys
```

## 11. Related notes

- [Redis Keys, Values, and Commands](01-keys-values-and-commands.md): the game's keys and types.
- [How Redis Runs Commands](02-command-execution.md): why one long operation stalls every client.
- [Hashing](../../../dsa/hashing.md): hash tables, chaining, and load factor in general.
- [LSM Trees](../04-lsm-trees.md): another skiplist, used as a memtable.

Sources: Redis 7.4 source for [`server.h`](https://github.com/redis/redis/blob/7.4.0/src/server.h), [`dict.c`](https://github.com/redis/redis/blob/7.4.0/src/dict.c), [`listpack.c`](https://github.com/redis/redis/blob/7.4.0/src/listpack.c), [`t_zset.c`](https://github.com/redis/redis/blob/7.4.0/src/t_zset.c), [`object.c`](https://github.com/redis/redis/blob/7.4.0/src/object.c), and [`config.c`](https://github.com/redis/redis/blob/7.4.0/src/config.c); Redis docs on [memory optimization](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/memory-optimization/).

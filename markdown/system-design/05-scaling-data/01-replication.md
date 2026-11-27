# Replication

A database on one machine stops serving requests when that machine fails. Restoring a backup can recover the data, but it takes time and may miss changes made since the backup. A second live copy can take over sooner and can also serve reads.

Keeping those copies current is **replication**. Every other decision follows from one number: how many copies must hold a write before the client is told it succeeded. One copy answers fast and loses acknowledged writes when that machine dies. Two copies cost a network round trip on every commit. A quorum pays a fixed cost and keeps working while a minority of copies are down. The same number bounds how stale a read from a replica can be.

## 1. One leader, many followers

Send every write to the same machine and the writes acquire a single order: the order that machine applied them in. Let two machines accept writes for the same row and no such order exists, so conflicting versions have to be reconciled after the fact, which is [Multi-Leader Replication](04-multi-leader-replication.md).

You nominate one machine as the **leader**, also called the primary. Every client write goes there. The other machines are **followers**, also called replicas or standbys. In this design they receive replicated changes rather than accepting independent client writes. A follower can receive the stream directly from the leader or through another follower.

The leader sends every change it makes to each follower, and each follower applies those changes in the same order the leader did. Because the order is identical and the starting point was identical, the followers end up in the same state. Applying two updates to the same row in opposite orders could leave different final values, so reproducing the order matters.

If the leader fails, a sufficiently current follower can take over. Followers can also serve reads, subject to the lag in section 7.

## 2. What actually gets sent

You have a few options for what to put on the wire, and the choice has consequences that show up much later.

**Send the statement.** The leader forwards the update it received and the follower executes it again. Re-execution only reproduces the leader's result if every input is the same, and some inputs are not. A statement that stores the current time, a random number, or a generated identifier computes something different on the second machine. An engine that ships statements has to special-case each source of nondeterminism, which is why this format is the least used of the three.

**Send the physical change.** A database already records what it changed in a **write-ahead log**, or WAL: an ordered sequence of records describing each modification, forced to durable storage before the modified data itself. Recovery after a crash replays that log, so the log is already a complete and ordered description of every change. Shipping it to another machine makes that machine a copy.

Physical replication is fast because the follower is not re-deciding anything. It applies changes the leader already computed and validated. The cost is that the records describe modifications to specific byte ranges in specific pages, so both machines must agree on the exact on-disk layout, which in practice means the same engine at the same major version.

**Send logical row changes.** Decode the log into a stream of "row X in table Y changed from this to that". This costs more CPU to produce, and it discards the knowledge of which page a row lives on, which is exactly what makes it portable: the receiver can be a different version, a different storage engine, or not a database at all. A search index, a warehouse loader, and a migration to a new major version all need this format.

Exposing that same decoded stream to systems outside the database is **change data capture**, or CDC. The stream is identical; the name follows the consumer. A follower that consumes it stays a copy of the database and can be promoted to leader. A CDC consumer builds a different structure from the same records, an inverted index or a set of warehouse rows, which cannot be promoted and can drift from the source in ways a replica cannot.

For a standby on the same engine and version, physical replication is the right default: less CPU, less to go wrong, and the follower stays a byte-level copy that can be promoted. Reach for logical replication when the receiver needs a different version, a subset of tables, or a different shape. Section 8 of [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) covers downstream copies that drift.

> [!WARNING]
> A replica reproduces destructive changes too. A dropped table replicates in milliseconds. Keep recoverable backups or retained history independent of the live replicas; replication alone cannot undo a mistake.

Whichever format you choose, the records have to get from the leader's commit to the follower's data files, and a failure at each step along the way leaves a different outcome. Walk that path once in full.

## 3. One write, end to end

Account 42 pays 25.00. Its balance should fall from 100000 to 97500 cents. Here is everything the leader does, in order.

1. **Check the request.** The account exists, the amount parses, the constraints hold. Nothing has changed yet, and a failure here is a plain error the client can act on.
2. **Change the page in memory.** The page holding account 42's row is modified in the buffer pool. Nothing on disk has changed, so a power loss here loses the change entirely. No client has been told the write succeeded, so losing it breaks no promise.
3. **Append a record describing the change to the log buffer.** Still memory. The record says what bytes on which page now read what.
4. **Force the log, up to and including the commit record, onto durable storage.** After this, a power loss no longer loses the payment: recovery finds the commit record and reproduces the change from the log.
5. **Mark the transaction committed.** The engine records in memory that this transaction committed. A query on account 42 now returns 97500.
6. **Stream the records to each follower.**
7. **Each follower stores the records, then applies them to its own copy of the page.**
8. **Answer the client.**

The new balance went into the buffer-pool page when the leader changed the page, and it has been sitting there ever since. The commit mark moves no data and no reader looks at the log. The mark changes the engine's answer when a reader asks whether that change counts yet, so the same unchanged page reads as 100000 before the mark and 97500 after it.

> [!NOTE]
> How the reader asks is an engine detail. A PostgreSQL row version carries `xmin`, the id of the transaction that wrote it, while the commit status of each transaction lives in a separate small map, `pg_xact`; the reader takes `xmin` from the row and looks it up there. InnoDB keeps `DB_TRX_ID` on the row and older versions in the undo log. [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) and section 4.3 of [Database Storage Engines](../04-storage/03-database-storage-engines.md) cover the visibility rules. Replication needs only the consequence above.

The mark cannot come before the log flush. Otherwise a reader sees 97500 and acts on it, the machine loses power before the commit record reaches disk, and recovery restores 100000, leaving someone holding a number the database never kept. Flush first and anything a reader can see has already survived a crash.

That sequence separates four things that all get called "the write succeeded".

**Committed** means the leader has decided the transaction happened. The decision is made at step 4; before that there is no transaction, only an attempt.

**Durable** means the record of that decision survives the loss of the leader's memory. Also step 4. One step produces both, which is why they are easy to conflate, and they come apart only when an engine is configured to answer the client before forcing the log.

**Replicated** means at least one machine other than the leader holds the record. Step 7, and only for the followers that actually got there.

**Visible** means a reader can see the effect. Step 5 on the leader, and the apply half of step 7 on each follower, which happen at different times.

![One payment moving through the leader's check, memory change, log flush, visibility and replication, with the four properties and the points where the client could be answered](assets/replication/08-write-lifecycle.svg)

The four come apart constantly, and most replication bugs are a confusion between two of them.

A write can be committed and durable but not replicated: the leader forced its log, the network was down, and no follower has it. A write can be durable and replicated but not visible on a follower: the follower holds every byte on disk and has not applied them yet, so a query there still returns 100000. A write can be visible on the leader and not durable anywhere, if the engine answers before forcing the log. A write can be committed, durable and replicated while the client believes it failed, because step 8's answer was lost in the network.

The last of those is an **ambiguous commit**. The client learns the outcome only from the leader's answer, and a lost answer looks exactly like a request that never arrived, so the client cannot tell a completed payment from one that never happened. Its only move is to retry, and the server then has to recognise the second attempt as the same payment and leave the balance at 97500 rather than 95000. [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) covers how.

Nothing forces the answer to the client to come last. Send it once the leader's log is durable and the client waits only for the leader's disk. Send it once a follower holds the records and the client waits for the network and for that follower too. Sections 5 and 8 take those two choices in turn, and every durability guarantee in this note is a claim about where that answer sits.

> [!IMPORTANT]
> An acknowledgement is a promise about which of the four properties held when it was sent. Asking "is this write safe?" has no answer until you say safe against what: the loss of this process, of this machine's memory, of this machine's disk, or of this whole site.

Before the leader can stream anything to a follower, a follower has to exist and has to be holding a copy that the stream can continue from.

## 4. Starting a follower while writes continue

A follower needs its own copy of every page the leader holds, and it gets there in two phases.

**Phase one** runs once: a bulk copy of the leader's data files. It gives each page its entire history up to roughly now.

**Phase two** runs forever: log records, and nothing else. They carry each page from where the copy left it to the present, and keep carrying it for the rest of the follower's life.

Neither phase works without the other. Phase two cannot build a page from nothing, because the leader recycles records once their changes are safely in the data files, so the early history survives only inside the pages themselves. Phase one cannot stand alone either, because the leader will not stop writing while you read it, so the copy reaches each page at a different moment and the file it produces is internally inconsistent. Repairing that inconsistency is where the two phases meet.

### Pages, log records, and LSNs

A **page** is a fixed-size block of a data file, 8 KB in PostgreSQL and 16 KB in InnoDB, and it is the unit the engine reads from and writes to disk; account 42's row sits in one page with its neighbours.

A **log record** is one entry in the WAL. It carries an **LSN** (log sequence number) giving its position in the log, names the page it changes, and holds enough to redo the change.

Applying a record writes its LSN into that page's header, so a page's stamp is always the LSN of the last record applied to it. A stamp of 300 does not mean the page is behind by anything. It means nothing has touched that page since 300.

### The procedure

It all follows from one command, run on the new machine.

*Phase one, the copy.*

1. **The copy tool connects to the leader and asks for a copy.** `pg_basebackup` and Percona XtraBackup do this.
2. **The leader takes a checkpoint, at LSN 500.** A checkpoint writes every dirty page out, so every page in the data files now holds every change up to 500. One number is now a floor for all of them, whatever each page's own stamp reads.
3. **The leader starts retaining its log from 500 onward.** None of it may be recycled while this follower still needs it.
4. **The tool copies the data files page by page, while the leader keeps writing.** A page read early is captured in its checkpoint state. A page read after the leader has written it again is captured with that later change already inside it.
5. **The tool writes 500 into the copy**, in a file beside the data files, `backup_label` in PostgreSQL, and brings the log records written since 500 along with the pages. The follower never works the number out, and it holds records to replay when it starts.

*Phase two, the log.*

6. **The follower starts, reads 500, and replays the log forward from there**, skipping any record its target page already holds.
7. **The follower runs out of records, connects to the leader, and names the LSN it reached.** The leader streams records from that point on, and catching up through a backlog and following in real time become the same operation at different distances.

### Why the copy is inconsistent

Steps 2 to 4 produce a file whose pages disagree with each other.

![A checkpoint at LSN 500 starts the timeline, after which page 1 is read before the leader rewrites it at 510 and page 3 is read after the leader rewrites it at 520, so the copy ends with page 1 at 480, page 2 at 450 and page 3 at 520](assets/replication/09-follower-bootstrap.svg)

No two of those pages come from the same moment. Page 1 was captured before the leader rewrote it at 510, and page 3 after the leader rewrote it at 520. Had 510 and 520 been the two halves of one transfer, the copy would hold the half that debited one account and not the half that credited the other.

### Replay, record by record

Replay never builds a page. It only carries each page forward from whatever the copy delivered, which is why the copy has to come first. It works one record at a time, comparing each record's LSN with the stamp on the page that record targets.

| record | targets | stamp in the copy | action |
|---|---|---|---|
| 510 | page 1 | 480 | 480 is below 510, so apply it; the stamp becomes 510 |
| 520 | page 3 | 520 | 520 is not below 520, so skip it; that change is already in the page |
| 530 | page 2, after the copy finished | 450 | 450 is below 530, so apply it; the stamp becomes 530 |

A page takes the records it missed and ignores the ones it already holds. Nothing has to remember which page was copied when, and no page keeps a list of what it has seen, because records reaching a page arrive in log order: everything at or below the stamp is in the page, everything above it is not, and one number says which is which.

### A page read while the leader was writing it

Take page 1 again, the page holding account 42. It is 8 KB, and the disk accepts it as two 4 KB sectors, so one page write is two device writes.

```text
page 1, 8 KB                       written to disk as 2 sectors
  bytes    0 - 4095    header: the LSN stamp, and the pointers to each row
  bytes 4096 - 8191    the row data itself, account 42's balance among it
```

Record 510 debits account 42 from 100000 to 97500. The leader applies it and writes page 1 out. The first sector lands. Before the second one does, the copy tool reads the file.

```text
on disk, mid-write    [ sector 1: new ]  [ sector 2: still old ]
the tool reads both   [ header LSN 510 ]  [ balance 100000 ]
```

The copy now holds a page whose header says 510 and whose rows say 100000. The leader never had such a page. There is no LSN that describes it.

> [!NOTE]
> A lock does not prevent this. The engine latches a page in its buffer pool so its own backends never collide over one, but the copy tool is a different process reading the file, and a latch held in the engine's memory binds nothing outside it. Underneath both, storage is atomic at sector size, 512 bytes or 4 KB, not at the engine's page size, so one 8 KB page write reaches the disk as several smaller writes whatever lock is held above it. A latch orders access; it cannot make a multi-sector write indivisible.

Now run replay over that page. Record 510 targets page 1. The stamp in the copy reads 510. 510 is not below 510, so replay skips the record, exactly as it correctly skipped record 520 for page 3. The balance stays at 100000 on this follower forever. Nothing reports an error, because from replay's point of view this page was simply copied late.

Had the sectors landed the other way round, the copy would hold the old header beside the new rows: stamp 480, balance 97500. Replay applies record 510, writing 97500 where 97500 already sits, and the page still has 480's pointers in front of 510's row data. A delta rewrites only the bytes it names and assumes everything around them is a valid earlier state. Half of this page is not.

So the log carries a second kind of record. The first time a page changes after a checkpoint, the engine writes the whole 8 KB into the log rather than a description of what changed inside it. Replay begins at a checkpoint, so page 1 receives that complete image before record 510 reaches it, and the mixture is overwritten rather than patched. PostgreSQL calls these **full-page writes** and refuses to take a base backup without them.

This is also why you never meet the problem in ordinary running. Nothing reads a page while the engine writes it, so a tear needs a second reader, which is the copy tool here, or a power loss between the two sector writes, which is section 6.

### What each phase contributed

Phase one supplied every page's content up to 500. Phase two supplied every change after 500, as deltas and, for pages torn or rewritten since the checkpoint, as whole images. The boundary between the two sits in a different place for each page, 480 for one and 520 for another, and nothing anywhere records where those boundaries are: each page carries its own in its header, and replay reads it there. That is how a copy taken over several minutes, from a database that never paused, becomes an exact duplicate.

### What the leader must keep

Step 3 carries a cost that is easy to miss. The leader must keep every log record that any follower still needs, and a log is normally recycled once its contents are safely in the data files, so retaining records for an absent follower means holding disk the leader would otherwise reuse.

Neither direction is free. Retain without limit and a follower that is switched off for a week fills the leader's disk and takes the whole database down, which is a worse outcome than losing the follower. Cap the retention and a follower that falls behind the cap can no longer catch up incrementally, and its only path back is a fresh copy. You are choosing which failure you prefer, so choose deliberately: set the cap from how long a rebuild takes and how much disk you can spare, and alert on retained log size long before either limit.

> [!CAUTION]
> Retention held on behalf of a follower that no longer exists is the common version of this failure. A decommissioned replica whose registration was never removed is indistinguishable, to the leader, from one that will reconnect tomorrow. The leader keeps its promise until the disk is full.

The leader also has to know how far each follower has got, both to decide what it can discard and to judge which follower could be promoted. So each follower reports its progress continuously, and that progress is not a single number.

## 5. The four positions a record passes through, and lag

A record committed on the leader reaches four points before a query on the follower can see its effect. The leader has **sent** the bytes to the socket. The follower has **written** them into its operating system. The follower has **flushed** them to its own durable storage. The follower has **replayed** them, applying each one to its pages by the comparison in section 4.

![One log record from the leader's commit to a visible row on the follower, the four positions, and the status message the follower sends back](assets/replication/01-wal-path.svg)

The leader knows the first of those because it did the sending. It learns the other three from the follower, which sends a short status message back along the same replication connection carrying its write, flush and replay positions. The follower sends one whenever it makes progress, and otherwise every ten seconds in PostgreSQL. The leader keeps the latest message from each follower, and those stored numbers are what the retention decision in section 4 reads, what a lag query reports, and what releases a commit waiting under section 8's rules.

When a follower dies it stops sending, and the leader goes on reporting the last positions it received. The lag computed from them then grows at exactly the rate the leader is writing, which is also what a very slow follower looks like. The leader keeps retaining log for it the whole time.

By default the leader answers the client as soon as its own log is durable and streams the records separately. That is **asynchronous replication**: no client pays for a follower round trip and no slow follower stalls a commit. The gap that opens between the leader's position and a follower's is **replication lag**, and which of the four you measure changes what the number means.

Flushed is the durability boundary: a write that reached it survives the follower losing power, which is why that follower is a safe promotion candidate. Replayed is the visibility boundary: a write that reached it can be read. So a follower can hold every byte of your payment safely on disk and still answer queries with the balance from ten seconds ago, because the records are in its log and not yet in its pages. A dashboard reporting "replication lag: 0" because the bytes arrived tells you nothing about what a query there will return.

Lag has three independent causes. The leader can generate records faster than the network carries them; the network can deliver them faster than the follower applies them; or the follower can be applying promptly and still be working through a queue left by an earlier interruption.

The second cause comes from the design of replay. The leader executed those transactions concurrently across every core it had, while the follower has to reproduce one specific order, and the simplest way to guarantee that order is to apply records one at a time. A leader with thirty-two busy cores can therefore produce log faster than a follower consuming it on one, and the follower falls behind under load the leader handles comfortably. Parallel apply has to prove which records are independent before it reorders them, which is why it arrived long after replication did and is still not the default everywhere.

Keeping up and catching up are therefore different problems, and monitoring usually checks only the first. Keeping up means the apply rate equals the generation rate; draining a backlog needs it to exceed that rate, and only the margin between them does that work.

```text
leader generates        20 MB/s of log
follower applies        22 MB/s
spare capacity           2 MB/s

a 10-minute interruption leaves   20 MB/s x 600 s = 12 GB of backlog
draining it takes                 12,000 MB / 2 MB/s = 6,000 s = 100 minutes
```

A ten-minute interruption costs a hundred minutes during which that follower cannot be promoted. A follower with no spare capacity never drains at all: it tracks the leader at a fixed distance forever, and nothing in its lag graph looks like failure.

An interruption is one of three ways a follower gets into trouble, and the three do not recover the same way.

## 6. When a follower falls behind, restarts, or has to be rebuilt

Three things can go wrong with a follower, and they recover differently.

**The follower's process dies and the machine survives.** Its data files hold changes applied up to some point, its stored log holds records past that point, and memory is gone. On restart it has to find a position it can safely resume from. It cannot simply resume from the last record it applied, because applying a record involves modifying a page in memory and that page may or may not have reached disk before the crash.

The fix is a position the engine establishes periodically by forcing all modified pages to disk and recording that it did so. Restart begins at the most recent such position and replays forward. Everything before it is known to be in the data files; everything after it may or may not be, and replaying it again is harmless for the reason section 4 gave: each page carries the position of its last applied change, and records at or below it are skipped.

**The machine loses power mid-write.** A power loss tears a page the same way a concurrent copy does in section 4, leaving the first part of its new contents beside the last part of its old, and a delta record cannot repair a page with no known starting state. The full-page images are what repair it. Replay begins at a checkpoint, and every page it touches receives a complete image before any delta reaches it, so the same mechanism that makes a base backup usable also makes a crash survivable.

This is also the answer to a question worth asking out loud: why does replaying the log not charge the card twice? Because the records do not say "charge this card". They say "page 7 bytes 120 to 128 now read 97500". The business decision was made once, on the leader, at step 1 of section 3. Everything the follower does is re-application of an outcome already decided, so repeating it converges on the same bytes instead of compounding an effect. A replication stream of statements, from section 2, does not have this property, which is the deeper reason that format is rare.

**The follower is disconnected or too slow for too long.** Here the question is whether incremental catch-up is still possible, and the answer is entirely about whether the leader still holds the records the follower lacks. While it does, catch-up is just replay at a distance. Once the leader has discarded a record the follower needs, there is no incremental path: no amount of waiting produces the missing bytes, and the follower has to be rebuilt from a fresh copy.

The dangerous property here is that nothing announces the transition. A follower seven segments behind and a follower that has fallen past the retention limit look similar on a lag graph, right up to the moment the follower reports that it cannot continue. The signal to watch is the gap between the oldest record the leader still holds and the position each follower needs, and the alert belongs well before that gap closes.

Rebuilding has a cost that catches teams during an incident, because a rebuild is a full copy read from a live machine. If the leader has already failed and you are rebuilding a second follower from the one surviving copy, you are adding a sustained sequential read and a large network transfer to the machine that is currently serving all your production traffic. Capacity for that read is part of your failure budget, not a detail of the procedure.

### The reader that stops replication

There is one more way a follower falls behind, and it has nothing to do with network or disk. It comes from the reads you put on it, and it surprises people because the cause and the symptom are on different machines.

A long-running query on the follower needs the row versions that were current when it started. Meanwhile the leader, knowing nothing about that query, decides those row versions are dead and reclaims their space, and the record describing the reclamation arrives at the follower.

The follower now has no good options. It cannot refuse the record. The leader already did this, durably and irreversibly, and a follower that declines to apply one record stops being a copy of the leader. It cannot apply it either, without destroying data the running query is entitled to read. So it must choose: stall replay until the query finishes, or cancel the query and apply the record.

Both choices are bad in a different direction, so engines make the stall bounded. Replay waits for a configured interval and then cancels the conflicting query. A short interval protects freshness and makes long analytical queries fail unpredictably; a long one lets one query hold replay still, and the follower drifts behind while looking healthy.

> [!WARNING]
> That interval is usually measured from when the record arrived, not from when the query started. A follower that is already behind has spent most of the budget before the query begins, so the grace period a query actually receives shrinks exactly when the follower is least able to afford a stall. Query cancellations arriving in bursts during heavy write load is the signature.

There is a third option, and its cost is the interesting part. The follower can tell the leader which row versions its readers still need, and the leader can hold off reclaiming them. Conflicts stop. In exchange, the leader now retains dead rows on behalf of queries running on another machine, so a long query on the follower makes the leader's tables grow. You have moved the cost from the follower's queries to the leader's storage, which is the right trade when the reads matter more than the space, and the wrong one when a reporting query runs for six hours.

<details><summary>Your follower reports a lag of zero bytes received, yet a report run there is missing the last twenty minutes of payments. What is happening, and which number should you have been watching?</summary><p>The bytes have arrived and have not been applied: the follower is at the leader's position for sent, written and flushed, and far behind on replayed. Replay is almost certainly stalled by a conflicting query on the follower, or by having a single apply path that cannot keep up. Watch the replayed position, because that is the only one of the four that controls what a query returns. The received position measures the network, not the database.</p></details>

So far the leader answers the client as soon as its own log is durable, and sections 5 and 6 are all consequences of followers trailing behind that answer. Reads are the first place that trailing becomes visible to a user.

## 7. Reading from a replica, and the bug it creates

Followers can serve reads, which takes load off the leader. Each follower still stores and replays every write, so this buys read capacity and not write capacity: three followers do not divide the write work, they triple it.

Then you ship it, and support forwards a complaint. A customer paid 25.00, saw the confirmation, went straight to their account page, and the balance still showed the old 100000. They refreshed a second later and it was correct.

![The customer writes through the leader and reads through a follower a few milliseconds later, getting the balance from before their own payment](assets/replication/03-read-your-writes.svg)

The write went to the leader. The read went to a follower that had not replayed it. Nothing is broken: the replication stream is working exactly as designed, and the application is still wrong, because it promised the customer something the topology does not provide.

This is a **read-your-writes** violation, and it is one of four guarantees you should be able to name. Each describes a promise about reads, and each fails in a way a user can see.

- **Read your writes**: after you write something, you can read it back. Broken above.
- **Monotonic reads**: you never see time run backwards. Two consecutive reads land on two followers, the second further behind than the first, and the user watches their change appear and then vanish.
- **Consistent prefix**: you see causally related writes in the order they happened. Otherwise a reply shows up before the comment it answers.
- **Bounded staleness**: what you read is at most N seconds old. Without a bound, a badly lagging follower serves last Tuesday's data with nothing to indicate it.

Notice that these are promises to a user, not properties of a database, which is why the fix lives in your read routing rather than in a setting. Pick the weakest guarantee each read path actually needs.

**Send the read to the leader.** The simplest thing that works, and it gives back the capacity you were trying to gain, so apply it narrowly. Route the reads that immediately follow a write, and leave the rest on followers. The account page straight after a payment goes to the leader. March's transaction history does not.

**Carry the write position with the user.** After the write commits, take the log position of that commit and hand it back to the caller as a token. Before serving that caller's next read, require the follower to have replayed at least that far. This is the general mechanism, and it works because the follower's replayed position is a single comparable number that means exactly "everything up to here is visible".

```sql
-- after the commit, on the leader: a position at or past the commit record
SELECT pg_current_wal_insert_lsn();

-- before the read, on the follower: has it applied that much yet?
SELECT pg_last_wal_replay_lsn() >= '0/1A40'::pg_lsn AS caught_up;
```

Two details decide whether this works in practice. The wait needs a deadline, and on expiry you either route to the leader or tell the caller the data is stale; waiting forever converts a freshness problem into an outage. And the token has to say which history it belongs to, not just how far along it is, because section 10 shows that a position number alone can refer to two different histories after a failover.

**Pin the session to one follower.** Consecutive reads from one follower advancing along one history are monotonic, which fixes the second guarantee. It does not fix the first. Pinning selects where the read goes, while whether the write is there depends on how far that follower has replayed, and choosing a destination does not advance it. Switching followers, or failing over, starts the guarantee again from nothing.

One thing never to do: add a sleep after writes and hope. Lag is unbounded, so a fixed sleep is useless in exactly the cases that produce complaints, and it slows down every write that was already fine.

> [!CAUTION]
> A read that authorises a write needs more than freshness. Reading the leader is not enough on its own, because two callers can both read the same balance before either one updates it, and both will be approved. That needs an atomic conditional update or a transaction that serialises the two, as [Concurrency Control](../06-consistency/02-concurrency-control.md) explains. Freshness and correctness-under-concurrency are different problems with different fixes.

<details><summary>You commit a payment, then pin the user to a follower. Their next read still shows the old balance. What condition is missing?</summary><p>Pinning chose a destination without establishing its progress. The follower must have replayed through a position taken at or after that commit, and the read must use a snapshot taken after it got there. Either wait for that position with a deadline, or send this particular read to the leader.</p></details>

Read routing decides what a user sees. It does nothing about the window in section 5, where an acknowledged payment exists only on the machine that just died. Closing that window means changing where step 8 sits.

## 8. Waiting for a second copy

The leader holds the client's answer back until a second machine has the record on its own disk. Lose either machine after that and the other still holds the payment, so promoting it keeps a write the client was told had succeeded.

The change is narrower than it sounds. The leader still commits exactly as section 3 described: it forces its own log, marks the transaction committed, and makes it visible. Only the answer moves. It waits until a follower reports a position at or past that commit record, in the status message from section 5, and then goes out. Everything else in this section follows from that ordering, including both traps at the end.

### Which position to wait for

![Where the client's answer can be returned: after the leader's own flush, after the follower has the bytes, after the follower has flushed them, and after the follower has applied them](assets/replication/04-sync-levels.svg)

Section 5's four positions are four acknowledgement points, each promising something different.

- After the leader's own flush, you have promised nothing about any other machine.
- After the follower has written the bytes into its operating system, you survive its database process dying, but not its host losing power, because the kernel had not written those bytes out yet.
- After the follower has flushed them, you survive either machine losing power. You lose the write only if both disks fail at once.
- After the follower has replayed them, a read routed to that follower also sees the payment. This is the only point that settles a read guarantee alongside a durability one.

The third is the usual choice. The fourth is how you get read-your-writes on a named follower without the token machinery of section 7.

### What the wait costs

The visible cost is the client waiting for a network round trip plus the follower's storage. It shows up in your p99 and you can measure it.

The larger cost is that the transaction is still open while it waits, so it still holds its locks. Rows this payment touched stay locked for the whole wait, and every transaction that wants them queues behind it. A 4 ms wait on a hot row does not add 4 ms to your latency; it adds 4 ms to the service time of every transaction contending for that row, and under contention that compounds. A latency cost at the client becomes a throughput cost on the server.

### A spare becomes a dependency

You have told the leader it may not answer until one particular machine confirms. If that machine stops confirming while the leader is healthy, writes stop.

Require the confirmation from any one of several candidates instead of from one named machine. A slow follower then stops blocking commits because another answers in its place, and you still never acknowledge a write that only one machine holds. Prefer this whenever your followers are interchangeable, and name a specific machine only when its location is the point, such as requiring the second copy to be in another building.

### A follower that is catching up cannot answer

A follower becomes eligible only once it has drawn level with the leader. While it works through a backlog it is not a candidate for anyone. Section 5's arithmetic is therefore availability arithmetic as well: during those hundred minutes of draining, that follower cannot satisfy the durability requirement, and if it was your only candidate then commits are waiting on a machine that cannot answer yet.

### The commit happens before the wait

The transaction is committed, durable and visible on the leader before the wait starts, so the wait delays the news and not the decision. Two things follow.

If the leader restarts during the wait, recovery finds the commit record and the transaction is simply there, fully committed and visible, with the client having received nothing. If you cancel the waiting query, the engine warns you that the transaction has already committed locally and may not have been replicated.

> [!IMPORTANT]
> The guarantee synchronous replication actually offers is about acknowledgements, not about existence: no client is *told* a write succeeded until a second machine holds it. It does not promise that an un-acknowledged write does not exist. A client that times out cannot conclude the write was lost, which is section 3's ambiguous commit again, now arising from the durability mechanism itself.

### When the wait does not happen

The wait only occurs if there is something to wait for. Set the acknowledgement level strictly, name no eligible candidates, and the cluster is fully asynchronous while looking fully configured. This is a realistic post-incident state: a failover rewrote the configuration, the candidate list came back empty, and the cluster has been acknowledging writes from one machine ever since. Alert on the observed state of the replication connections, never on what the configuration file says.

You now have an acknowledgement rule. The next question is what happens to the writes in flight when the machine making those promises dies.

## 9. Losing the leader, moment by moment

The leader's host fails. What you have lost depends entirely on which step of section 3 it had reached, so take the payment through each one. The customer is the same throughout: account 42, paying 25.00 against a balance of 100000 cents.

![One payment and four moments the leader can die: before its log is durable, after its log is durable but before any follower has the record, after a follower has it durably, and after the client was told it succeeded](assets/replication/10-leader-failure-moments.svg)

**Before the log is durable (steps 1 to 3).** The change existed only in the dead machine's memory, so it is gone, and nothing anywhere records that it was attempted. The client saw a dropped connection. Promote any follower and the balance is 100000, which is the truth: the payment never happened. The client retries and the retry is the first attempt. This is the only one of the four moments with no residue.

**After the log is durable, before any follower has the record (step 4 done, step 7 not reached).** Now the states have come apart in the most awkward way available. The payment is committed and durable, and it is committed and durable on exactly one machine, which is the one that just died. Every surviving follower's history ends before it.

Promote a follower and the balance is 100000. The customer's money is not deducted, the ledger has no entry, and the system is internally consistent and wrong. The payment is not destroyed: it is sitting on the failed host's disk, and if that disk is recoverable you hold a durable record of a transaction the live database says never occurred. Reconciling that is a separate exercise in reading a history that no longer continues anywhere.

![The leader's commits, the follower's durable position behind them, and the two commits that exist on only the failed machine](assets/replication/02-lag-window.svg)

This is the asynchronous data-loss window, and its size is the reason section 5 insisted on measuring the right position. The writes at risk are the ones between the promoted follower's flushed position and the leader's. An average lag figure cannot tell you how many there were, because the failure happens at one instant and what matters is the gap at that instant, which is usually when the leader was busiest.

**After a follower has the record durably, before the client is told (step 7 done, step 8 lost).** Promotion keeps the payment. The balance is 97500, the ledger entry is there, and the system is right.

The client, however, saw a timeout. It cannot distinguish this case from the previous one, which is section 3's ambiguous commit in its most consequential form: the two situations are indistinguishable to the caller and require opposite responses. Retry when the write survived and you charge the customer twice. Do not retry when it was lost and you drop a payment. Neither the client nor the database can resolve this from information either one holds. The resolution has to be built in advance, by making the operation carry an identifier that lets the second attempt be recognised as a repeat of the first. [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) covers the construction.

**After the client was told it succeeded.** The customer has a confirmation number on screen. If a follower had the record, promotion keeps it and nothing is wrong.

If no follower had it, you have told a customer that their payment succeeded and then erased it. There is no recovery procedure for this at the database layer, because the damage is in the customer's knowledge rather than in your data. Preventing it is the entire purpose of section 8: never let step 8 run before step 7 for the writes where this outcome is unacceptable.

> [!IMPORTANT]
> Which of these four you can tolerate is a product decision, not a database one, and it is usually different for different writes. A dropped activity timestamp costs nothing. An erased payment confirmation is a customer-facing failure that survives any later repair. Decide it per class of write, then set the acknowledgement rule from the answer rather than globally.

<details><summary>Your cluster acknowledges only after a second machine has flushed. The leader dies. Can you promise the promoted follower has every acknowledged write?</summary><p>Only if the follower you promote is one of the machines whose flush was being counted, or you can establish that it holds at least as much as one of them. The acknowledgement rule guarantees that <em>some</em> second machine had each acknowledged write; it does not guarantee that the particular machine you are about to promote was that one. If the eligible copy is unreachable and you promote a different follower anyway, you have an asynchronous outcome whatever the configuration said. Matching the two rules is the subject of the next section.</p></details>

Knowing what survived is not the same as having a new leader. Promotion is its own procedure, and it can fail in ways that are worse than the outage it is fixing.

## 10. Failover, and the two leaders problem

Failover replaces the writer and sends clients to the replacement. Five things have to happen, and the order is not negotiable.

**Detect.** Something notices the leader has stopped answering. The only signal available is the absence of a response, which cannot distinguish a dead machine from a slow one or from a healthy one behind a broken network. The timeout you pick is a direct trade: short recovery against failing over a leader that was fine. There is no correct number, only a number you have tested against your recovery target.

**Elect.** Choose a follower to promote. The criterion is not "the most current one", it is "one that provably holds every write that was acknowledged", and section 9's last question is why those differ. If no reachable candidate can be shown to meet that bar, a zero-loss policy means waiting rather than promoting, and waiting means staying down. Deciding in advance which of those you prefer is the single most useful piece of failover planning, because the alternative is deciding it at three in the morning.

**Fence.** Establish that the old writer cannot accept another change. This must complete before the replacement starts writing, and it is the step that fails most often.

**Promote.** The chosen follower stops following and starts accepting writes.

**Reroute.** Clients find the new leader, through a proxy, a virtual address, or DNS.

The reason fencing dominates is that a failed health check does not mean a dead process. Consider the leader that lost its network path to the coordinator and kept running.

![A promoted follower taking writes while the old leader returns, still believing it is the leader, with a client holding a cached connection to it](assets/replication/05-failover-fencing.svg)

From inside, nothing happened to it. It still believes it is the leader, it still holds writes nobody else has, and a client with an established connection is still sending it traffic. Two machines are now accepting writes for the same rows. That is **split brain**, and the damage is not that one of them is wrong: it is that both are locally correct and their histories can no longer be combined, because each contains writes the other never saw and both have been told to clients.

Preventing it needs two things, and the difference between them is where most designs fail.

**One authoritative record of who the writer is.** A single entry some coordination service holds, which exactly one machine can own at a time, carrying a number that only increases. The replacement takes ownership with a higher number than its predecessor held.

**Enforcement at the point that accepts the write.** Writing the new owner's name into the coordinator does nothing to a machine that cannot reach the coordinator. The component that actually performs the side effect has to check the number on each write and refuse anything carrying an older one, including on connections it accepted before the change. This is the part that is easy to describe and hard to have: an ordinary database and proxy do not stamp every write with a generation number, so for most deployments the practical enforcement is making the old machine stop itself.

Which it can do, but only if the timing is deliberate. A machine that cannot renew its ownership has to go read-only *before* its claim expires, leaving a margin, so that the moment of handover has a gap with no writer rather than an overlap with two. An implementation that demotes after expiry has built the window it was trying to close. The hard case is a process that was paused, by a long garbage collection or by the hypervisor, for longer than the margin: it resumes believing it still owns a claim that expired while it was stopped, and only a check at the write path catches that. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) works through the timing argument.

### Two histories with the same position numbers

Suppose fencing worked, the promotion succeeded, and now you want the old leader back as a follower. It holds the writes from section 9's second moment: durable on it, on nothing else. Those writes are not corrupt and they are not wrong. They simply belong to a history that stopped.

Here is the mechanical problem that makes this more than a cleanup task. Both machines have a log record at position X. On the old leader, X is the payment no follower received. On the new leader, X is whatever it accepted after promotion. Same position, different content, both durable.

So a position number does not identify a point in history, and any procedure built on positions alone is unsafe. If the old leader reconnects and asks for everything after X, the honest answer is that the question is ambiguous, and answering it would splice the end of one history onto the middle of another and produce a database that matches neither.

The fix is to give each history an identity. Every promotion starts a new one, numbered higher than the last, and the cluster keeps a small record of where each identity branched from its predecessor and at what position. A point in history is then a pair: which identity, and how far along it. Those are unambiguous, and a rejoining machine can look up its own identity's branch point and compute exactly where it diverged.

![Two histories sharing a prefix and diverging at promotion: the old leader's abandoned suffix, the new leader's continuation under a new history identity, and the branch point a rejoining machine computes](assets/replication/11-divergent-histories.svg)

This identity-plus-position pair is a general pattern, worth recognising by its other names: a timeline in a Postgres cluster, a term in a consensus protocol, a generation or epoch elsewhere. Section 7's read tokens need it too, which is why a bare position is not a safe token across a failover.

With the branch point known, rejoining is mechanical. Discard everything the old machine has after the branch point, take the current history's version of the pages that changed, and start following. Doing this incrementally rather than copying the whole database is a large saving when the divergent suffix is small, which it usually is, and it comes with conditions: the old machine's log has to still reach back to the branch point, and the machine has to have been shut down cleanly so its pages are in a known state. Neither is guaranteed after an abrupt failure.

> [!CAUTION]
> An incremental rewind that fails partway leaves the data directory in a state that is neither history. There is no resuming from there; the only safe next step is a full rebuild. Treat the rewind as an optimisation that is allowed to fail, and keep the rebuild path tested, because an incident is a poor time to discover how long a full copy takes.

And before any of it, preserve the divergent suffix if the writes in it matter. Rewinding discards it, so if those are payments you intend to reconcile, copy that log off the machine first. The procedure that makes the old leader useful again is the procedure that destroys the only remaining evidence of what it accepted.

<details><summary>Failover completed and the old leader was rewound and is following again. A customer says a payment they got a confirmation for is missing. What happened, and was anything misconfigured?</summary><p>The acknowledgement rule let the leader answer before a second machine held the write, so the payment was in section 9's second moment when the host died. The promoted follower never had it, and the rewind then discarded the old leader's copy. Nothing was misconfigured if the cluster was deliberately asynchronous; this is the documented cost of that choice, and the only prevention is requiring a second durable copy before answering. The recovery question is whether that log was preserved before the rewind, and usually it was not.</p></details>

Everything so far routes every write through one machine and accepts a window of downtime whenever that machine has to be replaced. Some systems can accept neither.

Two other designs remove the single writer instead of replacing it after it fails. [Multi-Leader Replication](04-multi-leader-replication.md) lets several machines accept writes and reconcile afterwards, trading the failover window for conflict resolution. [Leaderless Replication](05-leaderless-replication.md) drops the leader entirely and has each client assemble an answer from a quorum of replicas. Both give up the single ordering that sections 1 to 10 rest on, and replacing that ordering is enough work to need a note each.

A third option keeps one leader and folds the election into the replication protocol itself, so that the two cannot disagree.

## 11. Consensus replication, where election and replication are one protocol

Sections 1 to 10 kept two mechanisms apart: the leader ships its log, and something else decides who the leader is. Section 10's difficulty came entirely from making those two agree, because the thing that elects has no way to stop the thing that writes. A consensus protocol merges them. The rule for accepting a log entry and the rule for electing a leader are halves of one protocol, so a machine cannot win an election without already being eligible to hold every committed entry.

### The commit rule

The cluster is a fixed set of voters, usually three or five. In Raft, the leader appends an entry to its own log and sends it to the others, and the entry is **committed** once a majority of voters have durably stored it: two of three, three of five. Nothing is reported to the client before that point, because the protocol's guarantees begin there.

That is a stronger statement than section 8's. There, waiting for a second copy was a setting, and a configuration with no eligible candidate degraded to one machine acknowledging alone, with nothing in the configuration file saying so. Here the majority is the definition of commit, so there is no version of the protocol in which the leader decides by itself.

### Elections and committed entries

![Five voters, a majority holding entry 7, and a majority voting in a later election, with one voter in both](assets/replication/12-majority-intersection.svg)

A committed entry sits on a majority of voters. An election requires votes from a majority of voters. Any two majorities of the same set share at least one member, because two sets of three drawn from five cannot be disjoint. So at least one voter taking part in the election already holds every committed entry.

Overlap alone does not finish the argument, because a voter holding an entry could still elect a candidate that lacks it. The voting rule closes that: a voter refuses its vote to any candidate whose log is less up to date than its own. The shared voter therefore either withholds its vote, leaving the candidate short of a majority, or grants it, in which case the candidate's log is at least as current and already contains the entry. No winner can be missing a committed entry. [Raft paper, sections 5.3 and 5.4](https://raft.github.io/raft.pdf).

### Terms, and the side effects they do not reach

Every election happens in a numbered **term**, and the number only increases. A voter casts one vote per term, and majorities intersect, so two candidates cannot both collect a majority in the same term. At most one leader per term, by the argument above.

This is section 10's generation number, with one difference. It is not a record in a separate coordination service that the writer might never consult. It travels on every entry, and a follower refuses an entry carrying a stale term. An isolated old leader keeps believing it leads and can keep accepting connections, but it cannot commit anything, because the followers it still reaches reject its entries and it can no longer assemble a majority.

A term does not reach outside the cluster. Section 10's enforcement problem is unchanged. If the old leader can still charge a card, send a message, or answer a read from its own stale state, nothing in the protocol prevents it. A term fences an external side effect only when the component performing that side effect checks it.

### Reads under consensus

A committed entry is on a majority, not on every voter, so a read served by whichever replica you reach can be stale by exactly the amount section 5 described. A read served by the leader can be wrong too, because an isolated leader does not know it has been replaced. A linearizable read therefore costs something: the leader must confirm it still holds authority, by exchanging heartbeats with a majority before answering, or by holding a lease whose timing argument has been done correctly.

Recovery after a leader fails is detection, then election, then any catch-up the new leader owes its followers, then client retries. Its duration depends on timeouts, network conditions and load, so measure it against your recovery objective rather than assuming the protocol makes it instant.

### Where you meet this

Distributed SQL systems split their data into ranges or tablets and replicate each one as its own group. CockroachDB, TiKV and YugabyteDB use Raft; Spanner uses Paxos. Different groups can have leaders on different machines, which spreads write capacity across the cluster, and it also means losing one host interrupts many groups at once and their recovery work competes for the same CPU, disk and network. [CockroachDB replication](https://www.cockroachlabs.com/docs/stable/architecture/replication-layer), [TiKV architecture](https://tikv.org/deep-dive/scalability/multi-raft/), [YugabyteDB replication](https://docs.yugabyte.com/stable/architecture/docdb-replication/replication/), [Spanner replication](https://docs.cloud.google.com/spanner/docs/replication).

Every write waits for a majority, so where the voters sit decides both latency and what you survive. With independent voters that fail by crashing, three tolerate one failure and five tolerate two, and losing a majority stops new commits entirely rather than degrading. Membership changes have to preserve the safety rules while the membership itself is changing, which is why adding a voter is a protocol operation and not a configuration edit. [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) applies the placement choices to regions, and [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) works through the election and log-matching rules themselves.

### Replicating underneath the database instead

Aurora moves replication into a shared storage service beneath a single database writer. Its published design stores six copies across three zones and uses a four-of-six write quorum, with three-of-six as the recovery/read quorum. Normal page reads can use an up-to-date storage copy rather than collecting three responses for every query. The read and write quorum sets overlap for recovery. [Aurora quorum design](https://aws.amazon.com/blogs/database/amazon-aurora-under-the-hood-quorum-reads-and-mutating-state/).

Aurora readers share the storage volume, so each reader does not need a separate full database copy. They still receive redo and visibility information to keep their cached pages consistent, which can create reader lag. Shared storage reduces copying and recovery work but leaves one writer’s processing capacity as a limit. It also does not remove the need for independent backups.

## 12. What your database already does for you

Choose the application guarantee first, then check the engine’s acknowledgement, read and failover contracts. Similar terminology can hide different protocols.

- PostgreSQL physical streaming replication uses a single primary; you choose synchronous standbys and a promotion policy. MySQL normally ships logical binlog events, with its own asynchronous, semisynchronous or group-replication rules.
- Cassandra uses leaderless replication with per-operation consistency levels and timestamp-based reconciliation, and leaves repair as an operational responsibility. [Leaderless Replication](05-leaderless-replication.md) covers what that commits you to.
- Dynamo's original leaderless design is not DynamoDB. DynamoDB has partition leaders and write quorums, and a strongly consistent read there has a stronger contract than an eventually consistent one. [DynamoDB architecture](https://www.amazon.science/blog/lessons-learned-from-10-years-of-dynamodb).
- CockroachDB, TiKV and YugabyteDB use per-range or per-tablet Raft. Spanner uses Paxos. You choose supported placement and read policies rather than implementing the consensus protocol yourself.
- Kafka’s KRaft controller quorum manages metadata. Partition records use leader/ISR replication; `acks=all` and `min.insync.replicas` do not turn each partition into a Raft group.
- Managed database services can operate replication and failover for you. Verify the exact deployment option: a service name alone does not establish synchronous durability, readable standbys or a particular recovery time.
- Aurora keeps one writer over a replicated shared-storage volume. Readers share storage but still have cache and visibility state to maintain.

Those are the mechanisms. The rest of this note starts from a symptom and names the section that explains it.

## 13. Incidents

### An acknowledged payment is missing after failover

Signal: a customer holds a confirmation number for a transaction the database has no record of.

<details><summary>Cause and fix</summary><p>The leader answered the client once its own log was durable, and died before any follower received the record, which is the second moment in section 9. The promoted follower's history ends before that write. The write may still exist on the failed host's disk, and a rewind as in section 10 destroys it, so preserve that log before rejoining the old machine. Prevention is section 8: require a second durable copy before answering, for the writes where this outcome is unacceptable, and make promotion eligibility match that rule.</p></details>

### A follower reports no lag and still serves stale rows

Signal: the received position matches the leader, the replayed position is far behind, and queries return old data.

<details><summary>Cause and fix</summary><p>Storing records and applying them are separate steps, and only the replayed position controls what a query sees, as section 5 explains. Either replay is stalled by a conflicting query on the follower, or the single apply path cannot keep up with the leader's concurrency. Alert on the replayed position and on replay throughput, not on bytes received.</p></details>

### Queries on the read replica are cancelled in bursts

Signal: cancellations cluster during heavy write periods on the leader, and the same query succeeds when retried later.

<details><summary>Cause and fix</summary><p>The leader reclaimed row versions the follower's readers still needed, and the follower chose to apply the record rather than stall replay indefinitely, as section 6 describes. The grace period is measured from when the record arrived, so an already-lagging follower gives each query much less than the configured interval. Either let the follower ask the leader to hold its cleanup, accepting growth in the leader's tables, or move long reads off the replica.</p></details>

### The leader's disk fills while the write rate is unchanged

Signal: log retention grows steadily and the oldest retained position stops advancing.

<details><summary>Cause and fix</summary><p>The leader is keeping log records on behalf of a follower that is not consuming them, which section 4 covers. The usual case is a replica that was decommissioned without removing its registration, so the leader waits indefinitely for a machine that will never return. Remove stale registrations, cap retention deliberately, and alert on the gap between the oldest retained position and each follower's position.</p></details>

### Two machines accept writes for the same rows

Signal: rows whose values do not match either history, or primary key collisions after a failover.

<details><summary>Cause and fix</summary><p>Fencing did not complete before the replacement began writing, as section 10 describes. Recording the new owner in a coordinator does not stop a machine that cannot reach the coordinator; enforcement has to happen where the write is accepted, including on connections established earlier. Check that the old machine demotes itself before its claim expires rather than after, and that a long process pause cannot outlive the margin.</p></details>

### A follower stops and reports that it can no longer continue

Signal: replication terminates with a complaint about a missing log position, and restarting does not help.

<details><summary>Cause and fix</summary><p>The leader discarded a record the follower still needed, so no incremental path exists, and the only recovery is a fresh copy, as section 6 explains. If the records were archived elsewhere the follower can fetch them from there. Rebuilding reads a full copy from a live machine, so budget for that read against the surviving leader's capacity.</p></details>

### Commits stall while the leader is healthy

Signal: write latency goes to the client timeout, the leader's own storage is idle, and contention climbs on hot rows.

<details><summary>Cause and fix</summary><p>The leader is waiting for a required second copy that is not answering, which section 8 identifies as converting a follower into a dependency. Waiting transactions hold their locks, so the stall spreads to anything contending for the same rows. Require a confirmation from any one of several interchangeable candidates instead of one named machine, and remember that a follower working through a backlog is not yet eligible.</p></details>

### A transaction is visible on the leader although the client received an error

Signal: the row shows the new value, and the caller logged a timeout or a cancellation.

<details><summary>Cause and fix</summary><p>The transaction was committed and durable before the wait for a second copy began, so a leader restart or a cancelled wait completes it, as section 8 describes. The acknowledgement guarantee is that no client is told of success prematurely, which does not imply that an un-acknowledged write does not exist. The caller cannot resolve this from what it holds, so the retry has to carry an identifier that lets the repeat be recognised.</p></details>

## 14. What this does not solve

**It does not protect you from yourself.** A replica reproduces a dropped table as faithfully as a payment. Replication defends against a machine failing, never against a change you did not mean to make, so it does not replace backups or retained history you can recover to a point in time.

**It does not add write capacity.** Every follower stores and applies every write, so adding followers multiplies the write work rather than dividing it. When the write volume itself is the limit, the answer is [Partitioning and Sharding](02-partitioning-and-sharding.md), not more copies.

**It does not enforce your application's rules.** Copies converge on the same values; they do not check that those values are allowed. No replication setting prevents two concurrent callers from each approving a withdrawal against the same balance. That needs serialisation at the writer, as [Concurrency Control](../06-consistency/02-concurrency-control.md) covers.

**An acknowledgement bounds what you were told, not what exists.** Both the asynchronous and synchronous rules promise something about the writes a client was told succeeded. Neither promises anything about a write whose answer the client never received, so every caller needs a retry that is safe to repeat.

The failure directions are worth stating explicitly, because they are opposite and the choice is yours to make deliberately.

Asynchronous replication **fails open**: the cluster keeps accepting writes through any follower problem, and pays for it with a loss window at failover whose size you cannot know in advance. Synchronous replication **fails closed**: it refuses to acknowledge a write it cannot make safe, which means a follower failure can stop writes on a healthy leader. Fencing must fail closed, and a fencing design that lets writes through when the coordinator is unreachable has inverted the one guarantee it exists to provide.

The same question appears once more in promotion. A policy that promotes the most current reachable follower keeps you available and can lose acknowledged writes. A policy that promotes only a provably complete candidate never loses one and can leave you down with healthy machines available. Decide which before the incident, write it down, and make the acknowledgement rule and the promotion rule enforce the same promise, because a cluster that acknowledges synchronously and promotes opportunistically has the cost of both and the guarantee of neither.

## 15. In an interview

Start with the failure that must be tolerated and the meaning of an acknowledged write. Then choose the replication model and the reads that need current state.

For the payments example: every acknowledged ledger entry must survive one zone failure. Place three data copies across three zones, require a second durable copy before acknowledging, and restrict promotion to a candidate known to contain all acknowledged entries. Route balance checks used to authorise spending through a transaction at the authoritative writer. Historical reads may use followers if their freshness requirement permits it.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Can a confirmed payment disappear? | Async failover can lose writes missing from the promoted copy. | State the failure model and promotion eligibility; zero-loss recovery may stop availability. |
| Can the customer read their new balance? | Route home or wait for replay through a post-commit token. | Bound the wait, use fresh snapshots and handle failover histories. |
| How do you stop two writers? | Use ownership and fencing. | Identify the actual enforcement point, including cached connections and process pauses. |
| What does replication cost? | More storage, log traffic and possibly commit latency. | Include steady-state and catch-up load, with measured latency and a degraded-capacity budget. |

For a first estimate, three full copies require about three times the logical dataset before engine overhead, logs and backups. If the leader produces 20 MB/s of WAL and sends it directly to two followers, that is about 40 MB/s of leader replication egress before protocol overhead. A follower receiving exactly the ongoing rate has no spare throughput to clear a backlog. Validate both steady-state and rebuild capacity.

The database owner should define acknowledgement and promotion settings; the application owner should define read routing and idempotent retry behaviour. An ambiguous commit response needs a retry-safe operation identifier, as [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) explains. Replicas cannot enforce application invariants or replace recoverable history by themselves.

## 16. Quick Reference

```text
four states       committed (decided) · durable (survives memory loss) · replicated (another machine holds it) · visible (a reader sees it)
wire format       statement re-execution · physical page changes · logical row events
bootstrap         checkpoint LSN as the floor, pages copied at mixed LSNs, redo skips what a page already holds
retention         the leader keeps log a follower needs; uncapped fills the disk, capped forces a rebuild
positions         sent → written → flushed → replayed; flushed is durability, replayed is visibility
replay            one order to reproduce, so often one apply path; keeping up is not draining a backlog
torn pages        a delta cannot repair a half-written page, so the log carries whole page images
read guarantees   read your writes · monotonic reads · consistent prefix · bounded staleness
read your writes  authoritative read, or post-commit token + replay check + fresh snapshot
pinning           destination stability; does not establish read-your-writes
standby conflict  the leader's cleanup against the follower's readers: stall replay, cancel the query, or bloat the leader
async             answer after local flush; the promoted history may miss acknowledged writes
sync              answer after a second machine holds it; holds locks while waiting, and can block writes
sync trap         the commit is durable before the wait, so a cancelled wait leaves it committed and unacknowledged
leader failure    before durable (nothing) · durable only (silent loss) · replicated (ambiguous ack) · acknowledged (worst)
failover          detect → elect a provably complete candidate → fence → promote → reroute
fencing           enforce where the write is accepted, on already-open connections too
histories         a position alone is ambiguous after promotion; identity plus position names a point
rejoin            discard the divergent suffix from the branch point, or rebuild; preserve it first if it matters
other designs     multi-leader reconciles concurrent writes · leaderless answers from a quorum
consensus         majorities intersect, and the voting rule makes the shared voter refuse a candidate missing an entry
shared storage    fewer full reader copies; cache and visibility state can still lag
fail direction    async fails open (available, lossy) · sync fails closed (safe, can stall) · fencing must fail closed
```

## 17. Related Notes

- [Partitioning and Sharding](02-partitioning-and-sharding.md): what to do when one machine can't hold the data at all.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): regional placement, durability objectives and recovery procedures.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): how the coordinator in section 10 decides, and why it needs a quorum of its own.
- [Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): why a long-lived snapshot can remain old even after replay catches up.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): making the retries in section 9 safe to repeat.
- [Multi-Leader Replication](04-multi-leader-replication.md): several machines accepting writes at once, and the conflict policy that costs.
- [Leaderless Replication](05-leaderless-replication.md): no leader at all, quorum reads and writes, and the repair that convergence depends on.

# Count-Min Sketch

A search service handles 100 million queries an hour on 20 servers. The trending panel shows the 100 most searched queries of the last hour, and the ranking service asks how often any given query was searched. Counting one query is easy: keep an integer and add 1 each time it arrives. Counting every query means one integer per distinct query, and a search log has tens of millions of distinct queries an hour.

A **Count-Min sketch** answers "how often did I see this key?" from a fixed grid of counters. For this stream the grid is 544 KB, however many distinct queries arrive. It never reports less than the true count. It can report more, by about the same amount for every key, so popular queries come out accurate and rare ones don't. Sketches from different servers and different minutes combine by adding their counters, and a short list of candidates next to the sketch keeps the current top keys.

## 1. Counting per query exactly, and what it costs

The exact answer is a map from query to count:

```go
counts := map[string]uint64{}

func search(q string)           { counts[q]++ }
func frequency(q string) uint64 { return counts[q] }
```

To size it, this note uses a simulated hour of 100 million queries drawn from a Zipf distribution, the long-tailed shape real query logs have. The hour had 20,348,263 distinct queries, and 75.5% of them were searched exactly once. The most searched query appeared 1,344,201 times, the 100th 60,713 times, and the 10,000th 576 times. The top 100 queries made up 20.5% of all searches.

A Go `map[string]uint64` holding those 20.3 million queries, with 24-byte query strings, used 1.22 GB. Three quarters of that memory holds queries seen once, which the trending panel will never show. The map also grows with every new query, so a scraper sending millions of unique queries grows it further.

Frequencies add up across servers: if server A saw `weather` 5 times and server B saw it 2 times, the total is 7. That is different from the distinct counts in the [HyperLogLog note](05-hyperloglog.md), which can't be summed. Twenty per-server maps can be added into one, but each server has to ship every distinct query with its count.

So the structure needs a fixed size, an answer for any key, and summaries that combine by adding. The rest of the note builds one from hashed counters, starting with a single row.

## 2. One row of counters indexed by a hash

Give up storing the keys. Keep an array of `w` counters. To count a query, hash it to one counter and add to that counter. To read a query's count, hash it again and read the same counter.

The running example has 12 queries and `w = 8` counters, with a hash function `h0` that picks the column.

![One row of 8 counters after 12 queries. weather (5) and taxes (2) both hash to column 2, which holds 7. news (3) and recipes (1) share column 5, which holds 4. flights (1) is alone in column 7. estimate(taxes) reads column 2 and gets 7 against a true 2.](assets/count-min-sketch/01-one-row.svg)

`weather` and `taxes` both hash to column 2, so counter 2 holds 5 + 2 = 7. Reading `taxes` returns 7, against a true 2. Reading `weather` also returns 7, against a true 5.

A counter holds the sum of every query that hashes to it. The query you asked about is one of those, and the others can only add to the sum, so the estimate is never below the true count. The error for a query is the total count of the other queries that share its counter.

### How large the error is

Let `N` be the total number of queries counted: 12 in the example, 100 million in the real hour. A good hash spreads queries evenly over the `w` counters, so each counter collects about `N / w` searches from other queries. With `w = 27,183` counters and 100 million searches, that is about 3,679 extra searches per counter on average.

The average hides the real problem. Most counters collect a mix of small queries. A few counters also hold one of the heavy queries, and every query that lands there inherits that heavy count. In the example, `taxes` is wrong because it shares column 2 with `weather`. In the real hour, the worst query in a single row of 27,183 counters shared its counter with the most searched query and read 1.35 million. One row can't tell a collision from a real count.

## 3. Several rows and the minimum

Add more rows, each with its own hash function. An update adds the count to one counter in every row. A read looks at the query's counter in every row and returns the smallest value.

![Three rows of 8 counters with hash functions h0, h1 and h2. taxes reads row 0 column 2 (7: weather 5 + taxes 2), row 1 column 4 (3: taxes 2 + flights 1) and row 2 column 7 (2: taxes alone). min(7, 3, 2) = 2. lyrics, never searched, reads 7, 3 and 8 and gets 3.](assets/count-min-sketch/02-grid-query.svg)

The three rows hold the same 12 queries, placed by three different hash functions. `taxes` collides with `weather` in row 0 and with `flights` in row 1, but it is alone in row 2. Every counter is the true count plus collisions, so the smallest of them is the closest to the truth: `min(7, 3, 2) = 2`, the true count.

The bottom line of the figure shows the failure case. `lyrics` was never searched, but its three counters hold 7, 3 and 8, so its estimate is 3. The minimum is too high only when the query collides with something in every row.

### Why more rows help

The rows use unrelated hash functions, so a query that collides with a heavy query in row 0 is no more likely to collide with one in row 1. Its estimate is bad only if it is unlucky in every row at once. Suppose each row puts a query far off for about 1 query in 3. Two rows are both far off for 1 query in 9, and five rows for 1 in 243. Each row you add multiplies the chance of a bad estimate by the same small fraction.

On the real hour, one row of 27,183 counters left 3.0% of queries off by more than 10,000, and its worst query was off by 1.35 million. Five rows of the same width left none off by more than 10,000 in a sample of 200,000 queries, and the worst was off by 5,148.

### Sizing it

Two numbers describe what you want. `ε` is the error you accept, as a fraction of the stream: `ε = 0.0001` means 10,000 searches out of 100 million. `δ` is how often you accept missing that target: `δ = 0.01` means 1 query in 100. Width controls the size of the error, and depth controls how often the error is larger:

```text
w = ⌈e / ε⌉        about 2.7 / ε         ε = 0.0001  →  27,183 columns
d = ⌈ln(1 / δ)⌉    5 rows for 99%        δ = 0.01    →  5 rows
                   7 rows for 99.9%
```

That is 135,915 counters, 544 KB with 4-byte counters, against 1.22 GB for the exact map. The size depends only on `ε` and `δ`. It doesn't depend on how many distinct queries arrive.

<details><summary>Where the formulas come from</summary><p>One row's error for a query x is the sum of the other queries' counts in x's counter, and its average is at most N / w. Markov's inequality says that a quantity that can't be negative reaches c times its average with chance at most 1/c. With c = e, one row's error reaches e·N / w with chance at most 1/e, about 0.37, the "1 in 3" above. Setting w = e / ε makes e·N / w equal to ε·N. With d independent rows, all of them miss with chance at most e<sup>−d</sup>, and setting that equal to δ gives d = ln(1/δ). Five rows give e<sup>−5</sup> = 0.7%.</p></details>

This is the structure Graham Cormode and S. Muthukrishnan published in "An Improved Data Stream Summary: The Count-Min Sketch and its Applications" (LATIN 2004, Journal of Algorithms 2005). The name comes from its two operations: count in every row, read the minimum.

```text
update(x, c):   for each row r:  C[r][h_r(x)] += c
estimate(x):    min over rows r of C[r][h_r(x)]

guarantee:      count(x) ≤ estimate(x)
                estimate(x) ≤ count(x) + ε·N   with probability ≥ 1 − δ
```

> [!IMPORTANT]
> The error is a fraction of the whole stream, `ε · N`, and it is the same for every key. A query searched a million times and a query searched once both carry it.

## 4. Accuracy and memory

### Error by query count

The sketch adds roughly the same absolute error to every query. Whether that error matters depends on the query's own count. Here is the 5 × 27,183 sketch on the simulated hour, with the error grouped by how often each query was really searched:

```text
true count        queries      mean error    mean error / true count
≥ 100,000              60          1,650         0.9%
10,000-99,999         547          1,622         8.9%
1,000-9,999         5,244          1,629          89%
100-999            50,501          1,628         889%
1                15,362,537         1,627      163,000%
```

The mean error is about 1,630 in every band. For the 60 most searched queries, that is under 1%. For a query searched once, the sketch reports about 1,628, and the answer says nothing useful about the query. Use a Count-Min estimate for keys whose counts are large next to `ε · N`, and treat smaller estimates as "too small to measure" rather than as counts.

The same relationship gives a rule that doesn't depend on `N`. A query with share `p` of the stream has count `p · N` and error at most `ε · N`, so its relative error is at most `ε / p`. With `ε = 0.0001`, any query with at least 1% of the traffic is within 1% of its count, at 100 million queries or 100 billion.

### The guarantee is loose

The sizing promised an error under 10,000 for 99% of queries. The measured median was 1,599, and the worst of 200,000 sampled queries was 5,148. Markov's inequality uses only the average error, so its bound has to cover any spread of collisions, including the worst one, and real collisions are spread far more evenly. Size the sketch from the formula, and expect the typical error to be several times smaller than `ε · N`.

### Width or depth for the same memory

With a fixed budget, wider rows lower the typical error, because each counter is shared by fewer queries. More rows make large errors rarer. Spending all 544 KB on one row of 135,915 counters gave the lowest typical error, but 0.47% of queries were off by more than 10,000. Ten rows of 13,592 had no large errors, but every counter was twice as crowded, so the typical error doubled. Five rows sat between them.

<details><summary>The three shapes measured</summary><pre>
shape                 mean error    p99      max        over 10,000
1 row  × 135,915           763     4,828   1,344,519      0.47%
5 rows × 27,183          1,627     2,264       5,148      0.00%
10 rows × 13,592         3,321     4,067       5,459      0.00%
</pre></details>

### Memory for a given accuracy

```text
ε         δ        w = ⌈e/ε⌉    d = ⌈ln(1/δ)⌉    counters      memory (4 B)
0.001     0.01         2,719         5             13,595         54 KB
0.0001    0.01        27,183         5            135,915        544 KB
0.0001    0.001       27,183         7            190,281        761 KB
0.00001   0.01       271,829         5          1,359,145        5.4 MB
```

Dividing `ε` by 10 multiplies the memory by 10. Dividing `δ` by 10 adds about 2.3 rows, because `ln 10 = 2.3`.

> [!NOTE]
> Redis and Apache Spark size with `w = ⌈2/ε⌉` and `d = ⌈log₂(1/δ)⌉`: each row may miss with chance 1/2 instead of 1/e. In general a row of width `c/ε` misses with chance `1/c`, so the sketch needs `(c / ln c) · ln(1/δ) / ε` counters. That is smallest at `c = e`, and `c = 2` costs about 6% more, since `2 / ln 2 = 2.885` against `e = 2.718`.

> [!TIP]
> Remember one row of the table: `ε = 0.0001`, `δ = 0.01`, 5 × 27,183 counters, 544 KB, error under `N / 10,000` for 99% of keys.

<details><summary>Check yourself: you need the error under 0.1% of the stream for 99.9% of keys. What shape and memory does that take with 4-byte counters?</summary><p>w = ⌈e / 0.001⌉ = 2,719 and d = ⌈ln 1,000⌉ = ⌈6.9⌉ = 7. That is 19,033 counters, 76 KB.</p></details>
<details><summary>Check yourself: the stream doubles to 200 million queries with the same sketch. What happens to the error of the most searched query, and to its relative error?</summary><p>The absolute error doubles, because it is a fraction of N. If the query keeps the same share of traffic, its count doubles too, so its relative error stays about the same: at most ε / p.</p></details>
<details><summary>Check yourself: why take the minimum across rows and not the average?</summary><p>Every row's counter is the true count plus collisions, and collisions only add. The average includes the rows that collided with a heavy query. The minimum is the row with the least added, and it is still never below the true count.</p></details>

## 5. Conservative update

The update in section 3 adds the count to every row, even rows whose counter is already higher than the query's estimate. **Conservative update**, from Cristian Estan and George Varghese's 2002 paper on traffic measurement, adds only what the estimate needs:

```text
conservative update(x, c):
    e = estimate(x) + c
    for each row r:  C[r][h_r(x)] = max(C[r][h_r(x)], e)
```

Take `taxes` arriving once more in the three-row sketch. Its counters are 7, 3 and 2, and its estimate becomes 3. The plain update writes 8, 4 and 3. The conservative update raises only the counters below 3: row 0 stays 7, row 1 stays 3, and row 2 becomes 3. Row 0 already holds `weather`'s count, so adding to it would only raise the error of every query that shares that counter.

The estimate still never undercounts. Before the update, every counter of `x` is at least `count(x)`, so `e` is at least `count(x) + c`, and after the update every counter of `x` is at least `e`. Counters of other queries only rise.

On the simulated hour, conservative update cut the mean error from 1,627 to 872 and made the top 100 queries' estimates exact. The heavy queries gain most. Their counters already hold more than any colliding light query's estimate, so a light query's update leaves them unchanged.

The cost shows up in the next section. A conservatively updated counter is no longer the sum of the counts that hashed to it, so two such sketches can't be subtracted. Adding them still gives an upper bound for every key, but not the counters a conservative update of both streams would have produced. Counts can't be decremented either, and the result depends on the order of arrivals. Redis's `CMS.INCRBY` uses the plain update in every row.

## 6. Merging, windows, and decay

### Merging sketches by adding them

Server B has its own sketch with the same width, depth and hash functions, and it saw `weather` 2 times, `news` 4 times and `lyrics` once.

![Server A's sketch (12 queries) plus server B's sketch (7 queries) added cell by cell gives the merged sketch (19 queries). Merged estimates: weather 7, news 7, taxes 2.](assets/count-min-sketch/03-merge-add.svg)

A plain counter is the sum of the counts that hashed to it. In the merged sketch, each cell should hold the sum over both servers' queries, and that is server A's cell plus server B's cell. So the merge is cell-by-cell addition, and it is exact: the merged sketch is identical to one sketch fed both streams. On the simulated hour, splitting the queries at random across 20 server sketches and adding them gave the same counters as one sketch fed all 100 million queries.

Each server ships 544 KB per hour instead of millions of query strings, and the aggregator adds 20 arrays of 135,915 counters.

> [!WARNING]
> Adding is not idempotent. Merging the same sketch twice doubles its counts: in the simulation, a duplicated merge reported the top query at 2,691,178 against a true 1,344,201. HyperLogLog's register-wise max ignores a duplicate; a Count-Min merge doesn't. Give every shipped sketch an ID such as (server, hour) and store per-server sketches by that ID, so a retried shipment overwrites instead of adding.

Merging requires the same width, depth, hash functions and seeds. Sketches with different widths can't be added, because a query's column depends on `w`.

### Sliding windows by subtracting

Addition can be undone. Keep one sketch per minute, and the sketch for the last hour is the sum of the last 60. When a minute ends, add the new minute's sketch to the hour sketch and subtract the minute that left the window:

```text
hour = hour + minute[12:00] − minute[11:00]
```

After the subtraction, every cell is again the sum of the counts that hashed to it from the queries inside the window. Those counts are all non-negative, so the minimum still never undercounts. Sixty minute sketches of 544 KB take 33 MB. HyperLogLog can't do this, since its max can't be reversed, and a conservatively updated sketch can't either, because its cells are no longer sums.

### Decay

A trending panel often wants recent searches to count more than older ones, without a hard window edge. **Exponential decay** multiplies every counter by a factor, such as 0.5 every hour, so a search from two hours ago weighs a quarter of one from now. Scaling every cell by the same factor scales every estimate by it, so the sketch keeps its guarantee for the decayed counts. Integer counters lose the fraction when halved, so decayed sketches usually store floating-point counters. The [search autocomplete design](../10-problems/06-search-autocomplete.md) counts its trending queries exactly, because the counts fit in memory, and explains when a sketch would be useful.

<details><summary>Check yourself: server C saw weather 4 times in the 12:00 minute, and its shipment reaches the aggregator twice. What does the minute sketch report for weather, and what prevents it?</summary><p>Weather's counters each gain 4 extra, so its estimate is 4 too high. Store shipments by (server, minute) and build the minute sketch from the stored set, so the second copy replaces the first.</p></details>
<details><summary>Check yourself: why can a plain Count-Min sketch drop the 11:00 minute by subtraction, while HyperLogLog can't?</summary><p>A plain counter is a sum, and subtracting the 11:00 minute's counters leaves the sum over the remaining minutes. A HyperLogLog register is a maximum, and a maximum doesn't record which minute produced it, so nothing can be removed.</p></details>
<details><summary>Check yourself: one server was deployed with w = 20,000 and the rest with w = 27,183. Can you merge them?</summary><p>No. A query's column is its hash reduced modulo w, so the same query sits in different columns, and adding the arrays mixes unrelated counters. Pin the width, depth, hash and seeds, and refuse to merge on a mismatch.</p></details>

## 7. Finding the heavy hitters

The trending panel wants the top 100 queries, and the sketch can't list them. It stores no keys, so the only way to find large counts in the sketch alone would be to ask about every possible query.

### A list of candidates next to the sketch

Keep at most `k` candidate queries with their estimates, and note which candidate has the smallest estimate: the weakest. Each arrival updates the sketch and gets the query's new estimate back. Then:

1. If the query is already a candidate, update its estimate.
2. Otherwise, if there are fewer than `k` candidates, add it.
3. Otherwise, if its estimate beats the weakest candidate's, replace the weakest with it.

In an insert-only stream, a query's estimate only goes up. A query that belongs in the top `k` keeps arriving, its estimate keeps growing, and on some arrival it beats the weakest candidate and gets in. After that, only a query with a larger estimate can push it out. The list holds `k` keys, so the memory is the sketch plus `k` keys.

On the simulated hour with `k = 100`, the 544 KB sketch found all of the true top 100. The 54 KB sketch with `ε = 0.001` found 98, although its mean error, about 21,000, is far larger than the 540 searches between the 100th and 101st queries. The order survives because every query gets nearly the same added error: the median was 20,908 and the 99th percentile 27,778. Adding about the same amount to every count leaves their order unchanged. Two neighbours swap only when the difference between their errors is larger than the gap between their counts, and that matters only for queries near rank `k`.

> [!NOTE]
> Space-Saving solves the same problem without a sketch: it keeps `m` counters with their keys and, when a new key arrives with all counters in use, replaces the smallest. Any key with more than `N/m` arrivals is guaranteed to be kept. The [priority queue note](../../dsa/priority-queue.md) works through it. Space-Saving lists keys directly; a Count-Min sketch answers a point query for any key, which the ranking service needs.

### Heavy hitters across servers

Each of the 20 servers has a sketch and a local candidate list. The sketches merge by addition, but the local lists can't be merged by taking each server's top `k`.

![Three regional servers, each with 30 queries. eu's top query is football (10), us's is baseball (10), asia's is cricket (10). election has 9 on each server. Merging each server's top 1 gives football, baseball and cricket at 10. election's true total is 27, and it is on no list. Fix: each server sends every query above 25% of its own count; the candidates are the three sports and election, and the merged sketch reports election 27.](assets/count-min-sketch/04-local-topk.svg)

Each region's favourite sport leads its server with 10 searches, and `election` is second everywhere with 9. Each server's top 1 is its sport, so the merged lists hold three sports at 10. `election` has 27 searches in total, more than any sport, and it appears on no list. Asking each server for its top 2 fixes this example and fails on a slightly bigger one. No `k` per server guarantees the global top `k`.

A threshold does give a guarantee. Pick a fraction `φ`, and ask each server for every query above `φ` of its own traffic. No heavy query can be missed:

1. Suppose a query is above `φ · N` overall, where `N` is all servers' traffic together.
2. If it were at or below `φ · N_i` on every server `i`, adding those up would put it at or below `φ · N` overall.
3. That contradicts step 1, so the query is above `φ · N_i` on at least one server, and that server sends it.

The coordinator takes the union of the servers' lists as candidates and asks the merged sketch for each candidate's total. Overestimates can add a query that isn't really heavy, and the merged estimate ranks it down. They can't drop a heavy one, because an estimate is never low. In the figure, `φ = 25%`: each server sends its sport and `election`, and the merged sketch puts `election` first with 27.

For the trending panel, the 100th query has 60,713 searches, 0.061% of the hour. With `φ = 0.05%`, each server sends the queries it estimates above 0.05% of its own 5 million searches, which is 2,500. Random routing gives each server about a twentieth of every query's searches, so each list holds roughly the queries with 50,000 or more searches in total, a little more than the top 100.

The other fix is to route by query. If every search for `election` goes to the same partition, that partition holds its full count, and the global top `k` is the top `k` of the union of every partition's local top `k`. The [stream processing note](../08-async/02-stream-processing.md#6-counting-and-ranking-across-partitions) covers that design and the hot partition it creates.

<details><summary>Check yourself: why is the threshold merge safe when every estimate may be too high?</summary><p>The error goes one way. A truly heavy query has an estimate at least as large as its count, so it clears its server's threshold and becomes a candidate. Overestimates only add candidates that aren't heavy, and the merged sketch ranks them down.</p></details>
<details><summary>Check yourself: each server sends its top 1,000 instead of its top 100. Is the global top 100 now guaranteed?</summary><p>No. A query just outside the top 1,000 on every server can still lead overall if it appears on enough servers. A larger k makes the miss less likely without ruling it out. Only a threshold relative to each server's own traffic, or routing by query, guarantees it.</p></details>

## 8. Where it sits in a design

### The trending pipeline

![Twenty API servers each keep a per-minute sketch (5 × 27,183, 544 KB) and candidates above φ·N_i. Every minute they ship them under the ID (server, minute), 10.9 MB in all, to an aggregator, which stores shipments by ID, sums the 20 sketches into a minute sketch, updates the hour sketch by adding the new minute and subtracting the old one, and ranks 60 minutes of candidates by the hour sketch. The top 100 go to a trending store read by the panel. A ranking service asks the aggregator for estimate(q). The raw query log feeds a batch job for exact recounts.](assets/count-min-sketch/05-pipeline.svg)

Each API server keeps a sketch and a candidate list for the current minute. When the minute ends, it ships both to the aggregator under the ID (server, minute) and starts a new, empty sketch. Twenty servers ship 20 × 544 KB = 10.9 MB a minute, about 181 KB a second.

The aggregator stores each shipment by its ID, so a retried shipment replaces the first copy. It adds the 20 sketches into a minute sketch, then updates the hour sketch: add the new minute, subtract the minute that left the window. It ranks the last 60 minutes' candidates by the hour sketch and writes the top 100 to the trending store, where the panel reads them. The ranking service gets point estimates from the same hour sketch. If the aggregator restarts, it rebuilds the hour sketch from the stored shipments. A batch job recounts the raw query log exactly for reports that need exact numbers.

The threshold argument from section 7 works for each (server, minute) slice as well as for each server. A query above `φ` of the hour's searches is above `φ` of at least one slice's searches, so some slice reports it as a candidate.

### When you don't need a sketch

For this one panel, exact counting also works. The two-stage job in the stream processing note regroups searches by query, and 20 partitions hold about a million distinct queries each, roughly 60 MB of exact counts per partition. A sketch is the better choice when one of these holds:

1. The number of distinct keys has no limit you control. A scraper or an attack that sends millions of unique keys grows an exact map without bound, and the sketch stays at its fixed size. Edge servers and rate limiters that count per IP address or per API key are in this position.
2. Point queries for any key must come from a small, fixed amount of memory, as the ranking service needs here.
3. The output tolerates an overcount, as a trending panel does and an invoice doesn't.

| What you need | Use | Why not a Count-Min sketch |
| --- | --- | --- |
| Exact counts that become money or votes | Exact counters with deduplication by event ID | It overcounts |
| Top K when the distinct keys fit in memory | Two-stage stream job: pre-aggregate, then regroup by key | Exact, and memory isn't the constraint |
| Exact rank among a known set, such as players | Redis sorted set with `ZINCRBY` and `ZREVRANK` | It has no order and no ranks |
| Only the top list, never other keys' counts | Space-Saving, or Redis `TOPK` (HeavyKeeper) | Those keep the keys directly |
| How many distinct keys | HyperLogLog | It counts per key, not distinct keys |
| How often any key appeared, with unbounded keys, merged across servers and windows | Count-Min sketch, plus a candidate list for top K | This is its case |

<details><summary>Check yourself: an interviewer asks for the top 100 searches per hour at 100 million searches an hour. Do you need a sketch?</summary><p>Not necessarily. About 20 million distinct queries an hour fit as exact counts across 20 partitions at roughly 60 MB each, using pre-aggregation and a regroup by query. Say that first. Choose the sketch when keys are unbounded, when edge servers have fixed memory, or when every key needs a cheap point estimate, and state that rare queries' counts will be overestimates.</p></details>
<details><summary>Check yourself: the aggregator crashes at 12:30. How does it recover the last hour?</summary><p>It reloads the stored (server, minute) shipments for 11:31 to 12:30, sums them into minute sketches and then into the hour sketch, and re-ranks the stored candidates. Storing shipments by ID is what makes both the retry and the rebuild safe.</p></details>

## 9. A Go implementation

The sketch stores its counters as `rows[r][c]`. `Add` and `Estimate` walk the rows, find the key's column in each row, and either add to that counter or read it.

```go
package cms

import (
    "errors"
    "math"
)

// Sketch is a Count-Min sketch: depth rows of width counters.
type Sketch struct {
    rows [][]uint32 // rows[r][c] is the counter in row r, column c
}

func New(width, depth int) *Sketch {
    rows := make([][]uint32, depth)
    for r := range rows {
        rows[r] = make([]uint32, width)
    }
    return &Sketch{rows: rows}
}

// NewForError sizes the sketch so that an estimate exceeds the true count
// by more than eps·N with probability at most delta.
func NewForError(eps, delta float64) *Sketch {
    width := int(math.Ceil(math.E / eps))
    depth := int(math.Ceil(math.Log(1 / delta)))
    return New(width, depth)
}

// Add counts c more occurrences of key and returns its new estimate.
func (s *Sketch) Add(key string, c uint32) uint32 {
    h := hashKey(key)
    estimate := uint32(math.MaxUint32)
    for r, row := range s.rows {
        col := column(h, r, len(row))
        row[col] += c
        estimate = min(estimate, row[col])
    }
    return estimate
}

// Estimate returns the smallest of key's counters, one per row.
func (s *Sketch) Estimate(key string) uint32 {
    h := hashKey(key)
    estimate := uint32(math.MaxUint32)
    for r, row := range s.rows {
        estimate = min(estimate, row[column(h, r, len(row))])
    }
    return estimate
}

var ErrShape = errors.New("cms: sketches have different width or depth")

// Merge adds other into s, counter by counter.
func (s *Sketch) Merge(other *Sketch) error {
    if len(s.rows) != len(other.rows) || len(s.rows[0]) != len(other.rows[0]) {
        return ErrShape
    }
    for r := range s.rows {
        for c := range s.rows[r] {
            s.rows[r][c] += other.rows[r][c]
        }
    }
    return nil
}
```

All rows share one hash of the key. `column` turns that hash into a different column for each row:

```go
import "hash/fnv"

// hashKey hashes the key once. FNV-1a alone mixes its bits weakly,
// so mix spreads every input bit over every output bit.
func hashKey(key string) uint64 {
    h := fnv.New64a()
    h.Write([]byte(key))
    return mix(h.Sum64())
}

// column picks key's column in row r. A different constant per row,
// mixed into the hash, gives each row its own unrelated column.
func column(h uint64, r, width int) int {
    return int(mix(h+uint64(r+1)*0x9e3779b97f4a7c15) % uint64(width))
}

// mix is MurmurHash3's 64-bit finalizer.
func mix(x uint64) uint64 {
    x ^= x >> 33
    x *= 0xff51afd7ed558ccd
    x ^= x >> 33
    x *= 0xc4ceb9fe1a85ec53
    x ^= x >> 33
    return x
}
```

The top-K tracker from section 7 keeps its candidates in a map from key to estimate and remembers which candidate is the weakest. Most arrivals are compared with that one estimate and go no further. The tracker scans the `k` candidates for a new weakest one only when the weakest is replaced or grows, which is rare once the top keys have settled.

```go
import (
    "math"
    "sort"
)

// TopK keeps the k keys with the largest estimates seen so far.
type TopK struct {
    k          int
    sketch     *Sketch
    candidates map[string]uint32 // key -> its estimate at its last arrival
    weakest    string            // the candidate with the smallest estimate
}

func NewTopK(k int, sketch *Sketch) *TopK {
    return &TopK{k: k, sketch: sketch, candidates: map[string]uint32{}}
}

func (t *TopK) Add(key string) {
    estimate := t.sketch.Add(key, 1)
    _, isCandidate := t.candidates[key]

    switch {
    case isCandidate:
        t.candidates[key] = estimate
        if key != t.weakest {
            return // a candidate other than the weakest grew; the weakest is unchanged
        }
    case len(t.candidates) < t.k:
        t.candidates[key] = estimate // room left: every key gets in
    case estimate > t.candidates[t.weakest]:
        delete(t.candidates, t.weakest) // replace the weakest candidate
        t.candidates[key] = estimate
    default:
        return // too small to be a candidate
    }
    t.weakest = t.findWeakest()
}

// findWeakest scans the k candidates for the smallest estimate.
func (t *TopK) findWeakest() string {
    weakest, smallest := "", uint32(math.MaxUint32)
    for key, estimate := range t.candidates {
        if estimate < smallest {
            weakest, smallest = key, estimate
        }
    }
    return weakest
}

type Candidate struct {
    Key      string
    Estimate uint32
}

// Top returns the candidates, largest estimate first.
func (t *TopK) Top() []Candidate {
    top := make([]Candidate, 0, len(t.candidates))
    for key, estimate := range t.candidates {
        top = append(top, Candidate{key, estimate})
    }
    sort.Slice(top, func(i, j int) bool { return top[i].Estimate > top[j].Estimate })
    return top
}
```

> [!NOTE]
> A scan of `k` candidates is cheap for a trending list of 100: the tracker handled the simulated hour's 100 million arrivals in 8 seconds, with the same 100 of 100 found. For thousands of candidates, keep them in a min-heap with a key-to-index map, as the [priority queue note](../../dsa/priority-queue.md) shows, so each change costs `O(log k)` instead of `O(k)`.

### Row hashes must be independent

The [Bloom filter note](01-bloom-filters.md) derives all `k` bit positions from two hash values, `h1 + i·h2`. Deriving a Count-Min sketch's rows the same way breaks the independence that section 3 relies on. Two queries whose `h1` and `h2` agree modulo `w` get the same column in every row. That happens to a pair with chance `1/w²`, about 1 in 739 million at `w = 27,183`, instead of `1/w⁵` for independent rows.

With 20 million distinct queries, that chance adds up. In the simulated hour, 28 tail queries shared all five counters with one of the top 1,000 queries. One of them, searched once, shared every counter with the 35th query and reported 167,583 searches, enough to push the real 100th query out of the top 100. The 54 KB sketch suffered more, because `w² = 7.4 million` is smaller than the number of distinct queries: with `h1 + r·h2` it found 47 of the top 100, against 98 with independent rows.

A Bloom filter tolerates this, because a pair that shares every bit position only makes one key a false positive. In a Count-Min sketch, the pair copies a heavy query's entire count onto a light one. The `column` function above mixes the row number into the hash before reducing it, so each row's column is unrelated to the others.

### Checking it

On the simulated hour, every one of 200,000 sampled queries had an estimate at or above its true count. With independent row hashes, no query below 30,000 searches reported more than 60,713, the 100th query's count.

The `uint32` counters wrap at 4,294,967,295. An hour of 100 million queries is far from that, but a sketch that is never reset and counts billions of events will wrap. A wrapped counter is small, so the estimate silently undercounts. Use `uint64` counters for long-lived sketches, or check for overflow as Redis does.

## 10. Running it in production

### Redis

Redis 8 bundles the Count-Min sketch from the RedisBloom module. `CMS.INITBYDIM key width depth` creates a sketch with an explicit shape. `CMS.INITBYPROB key error probability` computes the shape with `w = ⌈2 / error⌉` and `d = ⌈log₂(1 / probability)⌉`, the variant in section 4's note. Both accept `CELL_SIZE` of 1, 2, 4 or 8 bytes, with 4 as the default.

`CMS.INCRBY key item increment [item increment ...]` adds counts and returns each item's new estimate, which is what the candidate list in section 7 needs. It uses the plain update in every row. If an increment would overflow a counter, Redis rolls back the rows it already changed and returns an error instead of wrapping. `CMS.QUERY key item [item ...]` returns estimates. `CMS.MERGE destination numKeys source [source ...] [WEIGHTS weight ...]` adds sketches into an existing destination, and all of them must have the same width, depth and cell size. Weights multiply a source's counters before adding, which lets one merge combine per-minute sketches with different importance.

Redis's `TOPK.RESERVE` structure is a different algorithm. It uses HeavyKeeper (Gong and others, 2018), which keeps a key fingerprint and a count per bucket. When a different key lands in an occupied bucket, the bucket's count is decremented with a probability that falls as the count grows, so a heavy key keeps its bucket. It returns the top `k` directly, but it tracks counts only for keys that hold a bucket, so it can't estimate a light key's frequency the way a Count-Min sketch can.

### Apache Spark

`df.stat.countMinSketch(column, eps, confidence, seed)` builds a sketch over a DataFrame column. It uses `w = ⌈2 / eps⌉` and `d = ⌈log₂(1 / (1 − confidence))⌉`, with 64-bit counters. Its merge refuses sketches whose depth, width or per-row hash coefficients differ, which is the same compatibility rule as section 6.

### Sizing many sketches

A sketch per country per hour, for 200 countries, is 200 × 544 KB = 109 MB per hour at `ε = 0.0001`. Most countries have far fewer than 100 million searches, and `ε · N` uses each country's own `N`, so a smaller country can use a narrower sketch for the same relative accuracy on its popular queries. Every sketch you intend to merge must share a shape, so choose the shape per merge group, not per key.

## 11. Incidents

### A rare query shows about 1,600 searches

Signal: the ranking service reports 1,600 searches in the last hour for a query that a manual log check shows was searched twice.

<details><summary>Cause and fix</summary><p>The error is a fraction of the whole stream and is the same for every query, about 1,630 for this sketch. A query searched twice gets that error too. Section 4's table shows the relative error passing 100% below about 1,600 searches. Treat estimates below a floor, such as a few times the sketch's typical error, as "low" and don't display them as counts. If small counts matter, keep exact counters for a known set of keys.</p></details>

### Trending counts double after an aggregator restart

Signal: right after the aggregator restarted, every count for one hour is twice what it was.

<details><summary>Cause and fix</summary><p>The servers retried shipments the aggregator had already merged, and adding a sketch twice doubles its counts. Store each shipment under an ID such as (server, minute) and rebuild the sum from the stored set, so a retry overwrites instead of adding. Section 6 shows a duplicated merge reporting the top query at 2,691,178.</p></details>

### Merged counts are wrong, or the merge is refused

Signal: after a deploy, merges fail with a shape error, or merged estimates are far from the sum of the per-server estimates.

<details><summary>Cause and fix</summary><p>One server has a different width, depth, hash function or seed. With a different width the arrays can't be added. With a different seed, a query sits in different columns on different servers, and the sum of the arrays doesn't represent any stream. Pin the shape, hash and seeds, store them with the sketch, and refuse to merge on a mismatch.</p></details>

### The trending panel misses a query that is second in every region

Signal: a query that is top overall, by a batch recount, never appears on the live panel.

<details><summary>Cause and fix</summary><p>The coordinator merges each server's local top k, and a query that is second everywhere is on no list. Section 7's figure shows election at 27 searches missing from a merge of three local top-1 lists. Have each server send every query above a fraction φ of its own count and rank the union with the merged sketch, or route events by query so each partition holds full counts.</p></details>

### A query searched once is in the top 100

Signal: an obscure query, with a handful of searches in the raw log, ranks near the top with an estimate in the hundreds of thousands.

<details><summary>Cause and fix</summary><p>The row columns come from <code>h1 + r·h2</code>, and the obscure query agrees with a heavy query on <code>h1</code> and <code>h2</code> modulo w, so it shares that query's counter in every row. Derive each row's column from an independent mix of the hash, as section 9 measures.</p></details>

### Counts for every query creep upward over days

Signal: a sketch counts since deploy, and the estimates of quiet queries rise from hundreds to tens of thousands over a week. Weeks later, some counts drop to small numbers.

<details><summary>Cause and fix</summary><p>The sketch is never reset, so N grows and every query's error, ε·N, grows with it. Later, 32-bit counters wrap past 4,294,967,295 and the wrapped counters undercount. Count per window and merge or decay as section 6 describes, and use 64-bit counters or overflow checks for long-lived sketches.</p></details>

## 12. What this does not solve

The sketch can't list keys. The counters hold no keys, so finding the heavy hitters needs a candidate structure next to it, as section 7 shows.

It can't count distinct keys. It answers how often one query was searched, and how many different queries were searched needs HyperLogLog.

It isn't accurate for small counts. The error is a fraction of the whole stream, so keys far below `ε · N` get estimates dominated by collisions.

It isn't exact. Ad clicks that become invoices, or vote totals, need exact counts per key, with deduplication by event ID.

The minimum breaks with negative counts. Subtracting whole sketches is safe while every key's count in the window stays non-negative. If individual counts can go negative, as in a stream of balance changes, a collision can pull a counter below the true value, and the minimum then undercounts. The Count Sketch (Charikar, Chen and Farach-Colton, 2002) handles that case: each row adds `+c` or `−c` according to a second hash, and the estimate is the median across rows.

Unlike HyperLogLog's error, Count-Min's error goes one way. An estimate is never low, so a threshold on the estimate never misses a key that is truly above it, and that one-sided error is what makes the threshold merge in section 7 safe.

## 13. Interview Use

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| Do you need a sketch here? | Only if distinct keys are too many for memory, or unbounded. | At 20M distinct queries an hour, an exact two-stage stream job fits in about 60 MB per partition across 20. Say so, then choose by constraint: unbounded keys, fixed edge memory, cheap point estimates. |
| Why not a map of counts? | Memory grows with distinct keys: 1.22 GB for 20M queries in an hour. A 5 × 27,183 sketch is 544 KB. | Three quarters of the map's memory holds keys seen once, which no top-K query will show. |
| Why can't it undercount? | A counter holds the key's count plus the counts of colliding keys, and collisions only add. | The one-sided error makes thresholds safe: a key truly above a threshold always has an estimate above it. |
| How do you size it? | `w ≈ 2.7/ε`, `d = 5` for 99%; error under `ε·N`. | Error is relative to the stream, not the key, so relative error is about `ε/p` for a key with share `p`. Redis and Spark use `2/ε` and `log₂(1/δ)`, about 6% more counters. |
| Width or depth? | Width lowers the typical error; depth makes large errors rare. | At 544 KB, one wide row had the lowest mean but 0.47% of keys off by over 10,000; five rows had none. |
| How do you get the top K? | Keep `k` candidates; an arrival whose estimate beats the weakest candidate replaces it. | Ranking depends on the spread of the error, not its size: a 54 KB sketch with a mean error of 21,000 still found 98 of the top 100, because every key gets about the same error. |
| Top K across 20 servers? | Merge sketches by addition. | Local top-K lists can't be merged; use a threshold `φ·N_i` per server, or partition by key. Merges aren't idempotent, so store shipments by (server, minute). |
| Sliding window? | One sketch per minute, sum the last 60. | Plain sketches subtract, so add the new minute and subtract the old one. Conservative update and HyperLogLog can't. |

## 14. Quick Reference

```text
core   d rows × w counters, each row with its own hash
       add: +c to one counter per row          read: min of the d counters
       never low; too high by about the same amount for every key
       size: w ≈ 2.7/ε, d = 5 for 99%  →  5 × 27,183 = 544 KB at ε = 0.0001
       merge: add cells (not idempotent)       top K: k candidates + per-server threshold φ·N_i

1  exact          map of counts: grows with distinct keys (1.22 GB for 20.3M queries)
2  one row        counter = key + collisions; avg extra N/w; a heavy collision ruins a key
3  d rows, min    bad only if unlucky in every row; w = ⌈e/ε⌉, d = ⌈ln(1/δ)⌉
4  accuracy       error ~1,630 on every key: 0.9% for top keys, useless for rare ones
                  relative error ≈ ε/p; measured max 5,148 against a bound of 10,000
                  width sets typical error, depth sets how rare large errors are
5  conservative   raise counters only to min + c: mean 1,627 → 872; no subtraction
6  merge          add cell by cell, exact; same w, d, hashes, seeds; NOT idempotent
                  window: hour = hour + new minute − old minute; decay: scale all cells
7  heavy hitters  k candidates, replace the weakest; 100/100 at 544 KB, 98/100 at 54 KB
                  local top-K lists can't merge; send keys above φ·N_i, or route by key
8  design         servers ship per-minute sketches by (server, minute); aggregator sums
                  exact two-stage job is fine when keys fit; sketch for unbounded keys
9  code           independent row hashes (h1 + r·h2 shares all rows with chance 1/w²)
                  uint32 counters wrap at 4.29 billion
10 production     Redis CMS.INITBYPROB / INCRBY / QUERY / MERGE [WEIGHTS], 4-byte cells
                  TOPK uses HeavyKeeper; Spark df.stat.countMinSketch, 64-bit counters
12 limits         no key listing, no distinct counts, no small-count accuracy,
                  no negative counts (Count Sketch uses ±c and the median)
```

## 15. Related Notes

- [Data Structures for Scale](00-overview.md): which sketch answers which question.
- [HyperLogLog](05-hyperloglog.md): distinct counts, and a merge by max that is idempotent where this one isn't.
- [Bloom Filters](01-bloom-filters.md): the membership sketch, and the `h1 + i·h2` positions that section 9 replaces for rows.
- [Stream Processing](../08-async/02-stream-processing.md): windows, watermarks, and counting by key across partitions.
- [Priority Queues](../../dsa/priority-queue.md): the size-k min-heap for large candidate lists, and Space-Saving for top-k without a sketch.
- [Search Autocomplete](../10-problems/06-search-autocomplete.md): exact counts for trending suggestions, and when to use Count-Min instead.
- [Counters, Top-K and Leaderboards](../10-problems/13-counters-and-analytics.md): the full counting design, where exact counts fit and a sketch handles per-IP heavy hitters.

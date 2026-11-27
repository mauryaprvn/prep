# Back-of-the-Envelope Estimation

```text
1. assumptions   daily users, actions per user, object size, read:write ratio, retention
2. rate          per second = per day ÷ 10⁵            peak = 3 × average
3. storage       per day × 365 × years × replicas
4. bandwidth     peak reads/s × response size          × 8 for bits/s
5. servers       peak rate ÷ rate per server ÷ 0.6
6. decision      one line per number: what it rules in or out
```

Spend about a minute on assumptions and say them out loud. Round every number, and skip any number that doesn't change a decision.

## 1. Arithmetic tricks

| Trick | Example |
|---|---|
| Write numbers as powers of ten and add the exponents | 10⁸ users × 10² views = 10¹⁰ |
| K × K = M, M × K = B, B × K = T | 4K × 7M = 28B |
| Round to 1 or 3 × 10ⁿ, because 3 × 3 ≈ 10 | 3 × 10⁴ × 3 × 10² ≈ 10⁷ |
| 2¹⁰ ≈ 10³ | 2³⁰ ≈ 10⁹, 2⁴⁰ ≈ 10¹² |
| 2³² ≈ 4 × 10⁹ | int32, IPv4 addresses |
| 2⁶⁴ ≈ 2 × 10¹⁹ | int64 IDs never run out |
| Bits to bytes: ÷ 8, or ÷ 10 with protocol overhead | 10 Gbps ≈ 1 GB/s |
| Doubling time ≈ 72 ÷ growth % per period | 10% a month doubles in about 7 months |

Design choices change at factors of ten, so an answer within 2 or 3× is good enough.

## 2. Time and traffic

![Two aligned rulers: per day on top, per second below, five zeros apart](assets/back-of-the-envelope-estimation/01-per-day-per-second.svg)

| Number | Value | Remember it as |
|---|---|---|
| Seconds in a day | 86,400 ≈ 10⁵ | 24 × 3,600 |
| Seconds in a month | 2.6 × 10⁶ | 30 × 86,400 |
| Seconds in a year | 3.2 × 10⁷ | π × 10⁷ |
| Hours in a year, a month | 8,760, 730 | 24 × 365 = 8,760, and ÷ 12 = 730 |
| 1M a day | ≈ 10 a second | remove five zeros |
| 1B a day | ≈ 10K a second | remove five zeros |
| 1M a month | ≈ 0.4 a second | 10⁶ ÷ 2.6 × 10⁶ |
| Peak hour | 2 to 3 × average | users are awake about 16 hours and busiest in the evening |
| Event spike | 10 × average or more | a sale at noon, a live final |
| Users online at once | daily users × session minutes ÷ 1,440 | 100M users × 30 min ÷ 1,440 ≈ 2M online |

Sanity ceilings: there are 8 × 10⁹ people and about 5.5 × 10⁹ internet users, and the largest apps have 2 to 3 × 10⁹ daily users. Everyone on Earth doing 100 things a day is 8 × 10¹¹ ÷ 10⁵ = 8M requests a second, so an average rate above that for one product is wrong.

Typical read:write ratios: about 100:1 for a URL shortener or a social feed, about 1:1 for chat, and mostly writes for logs and metrics.

## 3. Sizes

![Six boxes from 1 B to 1 PB, each 1,000 times the previous, with an example object in each](assets/back-of-the-envelope-estimation/02-size-ladder.svg)

| Thing | Size | Remember it as |
|---|---|---|
| ASCII character | 1 B | UTF-8 uses 2 to 4 B for most other scripts |
| int32, IPv4 address | 4 B | 32 bits |
| int64, timestamp | 8 B | 64 bits |
| UUID | 16 B | 128 bits |
| Database row with indexes | ≈ 1 KB | about 300 B of fields, then indexes and page overhead |
| JSON API response | 1 to 10 KB | |
| Web page with its assets | ≈ 2 MB | |
| Feed image | ≈ 200 KB | 1.5 megapixels × about 1 bit per pixel |
| Phone photo | 1 to 3 MB | 12 megapixels × 1 to 2 bits per pixel |
| A minute of MP3 | ≈ 1 MB | 128 kbit/s × 60 s |
| An hour of video | SD 1 GB, HD 3 GB, 4K 7 GB | HD streams at about 5 Mbit/s |
| 1 TB | a million photos | 10⁶ × 1 MB |
| 1 PB | a billion photos | 10⁹ × 1 MB |

If you run your own storage, multiply by 3 for replicas. A managed object store such as S3 includes its redundancy in the price. Text and JSON compress 3 to 10× with gzip; images and video are already compressed.

## 4. Latency

![Log axis from 1 ns to 1 s with memory, SSD, datacenter round trip, disk seek, and ocean round trip, and the same values multiplied by a billion](assets/back-of-the-envelope-estimation/03-latency-ladder.svg)

The three anchors are 100 ns, 100 µs, and 100 ms, each 1,000 times the one before. Multiplied by 10⁹, a memory read takes 2 minutes, an SSD read a day, and an ocean round trip 3 years.

| Operation | Latency | Remember it as |
|---|---|---|
| L1 cache | 1 ns | a few CPU cycles |
| Main memory | 100 ns | about 300 cycles at 3 GHz |
| SSD random read | 100 µs | 1,000 × memory |
| Round trip in one datacenter | 0.5 ms | |
| Round trip between zones in a region | 1 to 2 ms | |
| HDD seek | 10 ms | half a turn at 7,200 rpm (4 ms) plus moving the arm |
| US coast to coast round trip | 60 to 70 ms | |
| Cross-ocean round trip | 100 ms | 1,000 × SSD |
| New HTTPS connection | 3 round trips | TCP 1, TLS 1.3 1, then the request |
| Feels instant to a person | 100 ms | |
| Keeps a person's attention | 1 s | |

![Distance axis from 0 to 20,000 km with the minimum round trip for San Francisco–New York, New York–London, London–Singapore, San Francisco–Sydney, and the other side of the Earth](assets/back-of-the-envelope-estimation/04-light-distance.svg)

Light in fibre travels about 200 km per ms, so a round trip costs at least 1 ms per 100 km of distance. New York to London is 5,600 km, so at least 56 ms; measured, about 70 ms.

Sequential calls add up. 20 sequential calls in one datacenter cost 10 ms; the same 20 across an ocean cost 2 s.

## 5. Throughput and IOPS

![Bars for the time to move 1 TB: memory 100 s, NVMe or 10 Gbps 17 minutes, hard disk or 1 Gbps 3 hours, 100 Mbps a day](assets/back-of-the-envelope-estimation/05-move-a-terabyte.svg)

| Device | Rate | Remember it as |
|---|---|---|
| Memory, one core | ≈ 10 GB/s | |
| NVMe SSD, sequential | 1 to 5 GB/s | use 1 GB/s |
| 10 Gbps link | ≈ 1 GB/s | ÷ 8, rounded down for overhead |
| HDD, sequential | 100 to 200 MB/s | |
| 1 Gbps link | ≈ 100 MB/s | |
| 1 TB at 1 GB/s | ≈ 17 minutes | 10¹² ÷ 10⁹ = 1,000 s |
| HDD random reads | ≈ 100 IOPS | 1 ÷ 10 ms |
| NVMe random reads | 100K to 1M IOPS | 1 ÷ 100 µs = 10K, times dozens in parallel |

IOPS (I/O operations per second) is requests in flight ÷ latency per request. A disk that handles one request at a time does 1 ÷ latency.

## 6. One server

![A log axis of per-second rates for one server, from 1K SQL writes to 1M idle connections, with how to rebuild each](assets/back-of-the-envelope-estimation/06-one-server.svg)

A typical cloud server has 32 to 64 cores, 256 GB of memory, a few TB of NVMe, and a 10 to 25 Gbps network card.

| Component | Planning rate | Remember it as |
|---|---|---|
| App server | 1K to 10K requests/s | cores ÷ CPU seconds per request: 32 ÷ 3 ms ≈ 10K |
| SQL indexed reads | ≈ 10K/s | about 1 ms of CPU per query |
| SQL durable writes | 1K to 5K/s | each commit waits for a log flush of 0.1 to 1 ms |
| Redis GET/SET | ≈ 100K/s per instance | one thread, about 10 µs per command; over 1M with pipelining |
| Kafka partition | ≈ 10 MB/s | measure yours; one partition can often take tens of MB/s |
| Idle open connections | ≈ 1M | about 20 KB each, so 20 GB of memory |
| Hot data in memory | ≈ 128 GB | half the RAM; the rest goes to the OS and buffers |

Cache sizing: assume 20% of the objects get 80% of the reads, and cache that 20%. A 99% hit rate sends 1 read in 100 to the database; at 95% it sends 5 times as many.

## 7. Queues and utilization

Little's law: requests in flight = arrival rate × time each request takes. It holds whatever the traffic pattern.

```text
300K requests/s × 20 ms       = 6,000 in flight across the fleet
3K queries/s × 2 ms           = 6 database connections busy
2K jobs/s × 250 ms API wait   = 500 concurrent workers, even with the CPU idle
```

![Simulated number of requests in the system over time for one server at 50% busy and at 90% busy](assets/back-of-the-envelope-estimation/07-queue-50-vs-90.svg)

For one server with random arrivals, time in system = service time ÷ (1 − utilization):

| Busy | Time in system |
|---|---|
| 50% | 2 × service time |
| 80% | 5 × |
| 90% | 10 × |
| 95% | 20 × |

The server clears a backlog only while it's idle, and at 90% it's idle 10% of the time. Plan steady state at 50 to 70%. That margin also absorbs a lost zone: 50 servers at 60% become 40 servers at 75% after 10 fail.

## 8. Availability and tail latency

![Downtime per year at 99% (3.7 days), 99.9% (8.8 hours), 99.99% (53 minutes), and 99.999% (5 minutes)](assets/back-of-the-envelope-estimation/08-nines.svg)

| Availability | Downtime a year | Downtime a month | Remember it as |
|---|---|---|---|
| 99% | 3.7 days | 7.3 hours | a long weekend |
| 99.9% | 8.8 hours | 44 minutes | a working day |
| 99.99% | 53 minutes | 4.4 minutes | a lunch break; needs automatic failover |
| 99.999% | 5 minutes | 26 seconds | a coffee break |

Each added nine divides the downtime by 10. Downtime = (1 − availability) × 8,760 hours.

- In series, availabilities multiply and downtimes add. Five dependencies at 99.9% give about 99.5%, or 5 × 8.8 = 44 hours a year.
- In parallel, failure rates multiply. Two independent copies at 99% are both down 1% × 1% = 0.01% of the time. Copies that share a power feed, a config push, or a deploy fail together.
![A 10 by 10 grid with one orange square, and strips of 10, 70, and 100 calls: 10%, 50%, and 63% of requests include a slow call](assets/back-of-the-envelope-estimation/09-fanout.svg)

- Fan-out: the p99 is the latency that 99% of calls beat. If a request waits for N backends, the chance that at least one is slower than its p99 is 1 − 0.99ᴺ ≈ 1 − e^(−N/100): 10% at N = 10, 50% at N = 70, 63% at N = 100 ([The Tail at Scale](https://research.google/pubs/the-tail-at-scale/)).

## 9. IDs, hashing, and sketches

| Number | Value | Remember it as |
|---|---|---|
| Base62 codes, 6 characters | 62⁶ ≈ 5.7 × 10¹⁰ | 62² ≈ 4,000, so 62⁶ ≈ 4,000³ ≈ 6 × 10¹⁰ |
| Base62 codes, 7 characters | 62⁷ ≈ 3.5 × 10¹² | 62 × the 6-character count |
| Random IDs, first collision | after about √N IDs | birthday problem: 50% at 1.2√N; for 2³² that's 77K |
| Snowflake-style 64-bit ID | 41-bit ms timestamp, 10-bit machine, 12-bit sequence | 2⁴¹ ms ≈ 69 years; 4,096 IDs per ms per machine |
| Bloom filter at 1% false positives | ≈ 10 bits per item | 1B items ≈ 1.2 GB |
| HyperLogLog in Redis | 12 KB, about 0.8% error | counts billions of distinct items |

## 10. Cost

AWS list prices in us-east-1; check the [pricing page](https://aws.amazon.com/s3/pricing/) before quoting them.

| Item | Price | Remember it as |
|---|---|---|
| Compute | $1 an hour ≈ $730 a month | 730 hours in a month |
| 32-vCPU general-purpose instance | $1.50 to $2 an hour | about $1,200 a month |
| S3 Standard | $0.023 per GB-month | $23 per TB-month, $23K per PB-month |
| Data out to the internet | $0.09/GB for the first 10 TB a month, $0.05/GB above 150 TB | $50 to $90 per TB |

Egress usually costs more than storage. Serving 2 PB a day costs about $3M a month at list price; storing 4 PB costs about $90K a month.

## 11. Worked examples

### URL shortener

```text
writes    100M new links a month ÷ 2.6 × 10⁶ s ≈ 40/s, peak 120/s     → one SQL primary
reads     100 : 1 → 4K/s, peak 12K/s                                   → one Redis in front
storage   100M × 12 months × 5 years = 6 × 10⁹ links × 500 B = 3 TB      → fits one database
code      62⁷ ≈ 3.5 × 10¹², well above 6 × 10⁹                         → 7 characters
```

### Photo feed

```text
uploads   100M users × 0.1 = 10M a day → 100/s, peak 300/s              → one SQL primary for metadata
views     100M × 100 = 10B a day → 100K/s, peak 300K/s                   → cache; at 99% hits the DB sees 3K/s
bytes     100K/s × 200 KB = 20 GB/s ≈ 160 Gbps, 2 PB a day               → CDN
storage   10M × 1 MB = 10 TB a day → 4 PB a year                         → object store
```

### Chat

```text
messages  500M users × 40 = 2 × 10¹⁰ a day → 200K/s, peak 600K/s        → partitioned store, not one SQL primary
storage   2 × 10¹⁰ × 200 B = 4 TB a day → 1.5 PB a year, 4.5 PB with 3 replicas
online    500M × 30 min ÷ 1,440 ≈ 10M connections, peak 30M              → 30 to 60 gateway servers
```

### Metrics ingestion

```text
points    1M hosts × 100 metrics every 10 s = 10⁷ points/s
bytes     × 16 B = 160 MB/s raw; about 1.4 B per point compressed → 1.4 TB a day
kafka     160 MB/s ÷ 10 MB/s per partition = 16 → about 50 partitions with headroom
```

## 12. Common mistakes

- Mixing bits and bytes, which puts network numbers 8× off.
- Sizing for the daily average instead of the peak.
- Counting stored bytes and forgetting served bytes, which are often 100× larger and cost more.
- Forgetting replicas, indexes, and retention in storage.
- Computing exact numbers, or numbers that don't change a decision.
- Treating these as measurements. Benchmarks vary 10× with payload size and query shape, so replace them with your own numbers once the system exists.

## Related Notes

- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): hit rates and hot keys
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): when one database runs out
- [Multi-Region and DR](../05-scaling-data/03-multi-region-and-disaster-recovery.md): the speed-of-light floor in replication
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): memory per open connection
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md): bits per item and false-positive rate
- [Drills](../11-drills/00-overview.md): D0 is the timed estimation warmup

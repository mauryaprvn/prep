# Number Sense for Scale

A million users sounds like a large system, and for most products it fits on one database. Ten lakh daily users who make 50 requests each send 5 crore requests a day, which is about 500 a second on average and 1,500 a second at the evening peak. One Postgres server answers about 10,000 indexed reads a second, so the whole product has six times headroom on a single machine. The user count matters less than the multipliers you apply to it, and you only see that in an interview if each conversion takes you seconds.

## 1. Powers of ten in lakh, crore, and million

If you grew up with Indian numbers, you count in lakh and crore, and interview questions arrive in million and billion. A conversion done by feel is where a 10× error enters, because "a million" and "a lakh" both sound like "a big round number". Convert by counting zeros instead.

![A table of powers of ten from 10³ to 10¹² with the Western name, the Indian name, and how long that many seconds lasts; the 10⁵ column is highlighted](assets/number-sense-for-scale/01-powers-of-ten.svg)

A **lakh** is 10⁵ and a **crore** is 10⁷. Western names step every three zeros (thousand, million, billion), while Indian names step every two zeros after the first thousand, which is why 10 lakh is written 10,00,000. Compute with the exponent row, and treat both name rows as labels on it:

```text
1 million  = 10⁶  = 10 lakh
10 million = 10⁷  = 1 crore
1 billion  = 10⁹  = 100 crore
1 trillion = 10¹² = 1 lakh crore
```

Four conversion rules follow from the exponents. Million to lakh is × 10, because 10⁶ is one zero more than 10⁵. Crore to million is × 10 for the same reason. Billion to crore is × 100, because 10⁹ is two zeros more than 10⁷. A trillion is a lakh crore, which is the unit Indian budget headlines use: a ₹50 lakh crore budget is ₹50 trillion.

Once a number is a power of ten, multiplication is addition of exponents. 10 lakh users × 50 requests is 10⁶ × 5 × 10¹ = 5 × 10⁷, which you can read off the table as 5 crore or 50 million. Keep the leading digit and the exponent separate and only combine them at the end.

The bottom row of the figure turns the same exponents into time, and that row is what makes rates fast to compute.

## 2. A lakh seconds in a day

A day has 86,400 seconds, which rounds to 1 lakh. That single coincidence gives you the fastest rate conversion you will use: a count per day, written in lakh, is the same number per second.

```text
1 lakh a day     ≈ 1 a second
5 crore a day    = 500 lakh a day    ≈ 500 a second
100 crore a day  = 10,000 lakh a day ≈ 10,000 a second
```

Dividing by 1 lakh instead of 86,400 makes every rate about 14% low, because 10⁵ ÷ 86,400 = 1.16. The 5 crore requests from the opening are 579 a second exact, and 500 by the rule. Interview estimates only need to be within 2 or 3×, since a design changes at factors of ten, so the error doesn't matter. When the answer sits right at a component's limit, multiply by 1.2 to correct it.

The same anchor works the other way. A process that does 1 thing a second does about 1 lakh things a day, 26 lakh a month, and 3 crore a year. A queue consumer stuck at 1 message a second on a stream of 10 lakh messages a day falls behind by 9 lakh messages every day.

The seconds row in the figure also answers a question interviewers ask less often and candidates get wrong more often: how long does it take to process N items? Divide N by the rate, then read the result off the seconds row.

```text
10 lakh rows    at 100 rows/s     = 10⁴ s ≈ 3 hours
1 crore rows    at 1,000 rows/s   = 10⁴ s ≈ 3 hours
100 crore rows  at 10,000 rows/s  = 10⁵ s ≈ 1 day
```

10⁴ seconds is about 3 hours and 10⁵ seconds is about a day, so a backfill, a re-index, or a migration of a 100-crore-row table at 10,000 rows a second is a one-day job. That answer tells you whether the migration needs to run online alongside live traffic, and that decision is usually why the interviewer asked.

<details><summary>Check: a notification service sends 2 crore pushes a day. What is the peak per second, and how long does a full resend take at 5,000 a second?</summary>2 crore a day is 200 lakh, so about 200 a second on average and 600 at a 3× peak. A full resend is 2 × 10⁷ ÷ 5 × 10³ = 4,000 seconds, a little over an hour.</details>

Rates tell you how busy the system is. The next question is how much a million of anything weighs in bytes.

## 3. A million of anything in bytes

Multiplying by a million moves the unit prefix two steps up, because kilo, mega, giga, and tera are each 10³ apart and 10⁶ is two of those steps. A billion moves it three steps.

```text
10 lakh × 1 B    = 1 MB
10 lakh × 1 KB   = 1 GB
10 lakh × 1 MB   = 1 TB
100 crore × 1 KB = 1 TB
```

So for 10 lakh users, the size of one user's data in some unit is the total in the unit two steps up. A 2 KB profile row per user is 2 GB in total, which fits in the memory of one Redis instance or in the buffer cache of one Postgres server. Fifty photos per user at 2 MB each is 100 MB per user, so 100 TB in total, and that belongs in an object store such as S3. The user count is the same in both cases. The per-user size decides the storage design.

The same move gives sizes for per-user flags. One bit per user for 10 lakh users is 10⁶ bits = 125 KB, so a bitmap of "was active today" for every user is smaller than one phone photo. At 100 crore users it is 125 MB, still one Redis key.

Two facts about a million come from powers of two. 2²⁰ = 1,048,576, so a million is about 2²⁰, and a binary search over 10 lakh sorted items takes 20 comparisons. A database index has much wider nodes: a Postgres B-tree page of 8 KB holds a few hundred bigint keys, so three levels address up to about 400³ = 6.4 crore rows, and 100 crore rows need a fourth level. The top levels stay in memory, so an indexed lookup on 10 lakh rows and on 100 crore rows both cost about one page read from disk. A large table gets slow from scans and write volume, and its row count adds at most one level to a lookup.

Random IDs are where a million gets larger than it sounds. With N possible values and n random IDs, the expected number of colliding pairs is about n² ÷ 2N. For 10 lakh users with random 32-bit IDs that is 10¹² ÷ (2 × 4.3 × 10⁹) ≈ 116 collisions. With 64-bit IDs it is about 3 × 10⁻⁸. A million users is enough to rule out random 32-bit IDs.

You now have rates and sizes for a known count. In an interview the count arrives as "a million users", and before you can multiply you need to know which users the interviewer means.

## 4. From 10 lakh users to requests per second

"Users" is four different numbers, and the multipliers between them are larger than most of the arithmetic that follows.

**Registered users** have an account. Many of them never come back, so this number rarely drives load.

**Monthly active users (MAU)** opened the product at least once in the last 30 days.

**Daily active users (DAU)** opened it at least once today. Load is computed from DAU. DAU ÷ MAU is a common assumption to state out loud: about 20% for an ordinary app and above 50% for messaging, which people open every day.

**Concurrent users** are online at the same moment. If each daily user spends 20 minutes a day in the app, then at a random moment 20 of the day's 1,440 minutes are covered, so DAU × 20 ÷ 1,440 users are online on average. This is the number that sizes open connections.

When the interviewer says "a million users", ask which one. A million registered users with 20% monthly activity and 20% daily stickiness is 40,000 DAU, and the system is 25 times smaller than a million DAU.

Take 10 lakh DAU on a social app and run the chain. Each step uses one assumption, said out loud:

```text
daily users        10 lakh                              = 10⁶
requests a day     × 50 per user       = 5 crore        = 5 × 10⁷
average per second ÷ 1 lakh            = 500/s          (exact: 579/s)
peak per second    × 3                 = 1,500/s
writes             × 2 per user        = 20 lakh a day  → 20/s, peak 60/s
online at once     10⁶ × 20 min ÷ 1,440                 ≈ 14K, peak ≈ 40K
storage            20 lakh writes × 1 KB = 2 GB a day   → 730 GB a year
```

The peak factor of 3 comes from people being awake about 16 hours and busiest in the evening, so the busiest hour carries 2 to 3 times the hourly average.

Each line ends in a number you can hold against one machine. An app server handles 1,000 to 10,000 requests a second, so 1,500 a second needs two servers, and the second one exists for failover. A Postgres primary takes 1,000 to 5,000 durable writes a second and sees 60. 40,000 open connections at about 20 KB each use 800 MB of memory. 730 GB a year fits on one disk for several years. The verdict for 10 lakh DAU is one primary database with a replica, two app servers behind a load balancer, and no cache yet. Say that in the interview, then ask what makes this product larger than its user count suggests.

### Peaks set by an event

The 3× peak assumes traffic that follows the daily routine. Indian products often have peaks set by a clock instead: Tatkal train booking opens at 10:00 for AC classes and 11:00 for the rest, a sale opens at midnight, and a cricket match has a toss. For these, compute the peak from the event and ignore the daily average.

Say 10 lakh users try to book in the first 5 minutes after a Tatkal window opens, and each attempt costs 5 requests (search, seat check, passenger details, payment, confirmation):

```text
attempts      10⁶ ÷ 300 s        ≈ 3,300 users/s
requests      × 5                ≈ 17,000/s
vs daily      500/s average       → about 30 × the average
```

That peak is ten times what the 3× rule predicts, and it hits seat inventory, which is a write against a small number of hot rows. The daily total could match the social app's, and the design would still differ because of the five-minute window.

<details><summary>Check: an interviewer says "design a chat app for 10 lakh users", and you assume each user sends 40 messages a day. Does the message store fit on one SQL primary?</summary>10⁶ × 40 = 4 crore messages a day, so 400 a second on average and 1,200 at a 3× peak. That is already inside the 1,000 to 5,000 writes a second one primary can take, with no headroom for growth or for the event peaks of a group chat. The social app had 20 times fewer writes per user at the same DAU, and it was nowhere near the limit.</details>

The chain above gives one point. Moving DAU up by factors of ten shows where each component runs out.

## 5. Where the design changes as users grow

Every number in the chain scales linearly with DAU, so on log axes each one is a straight line, and the design changes where a line crosses the capacity of one component.

![Log-log chart of peak reads and peak writes per second from 10 lakh to 100 crore daily users, with horizontal lines for one Redis, one SQL database's reads, and a band for one SQL primary's writes; three orange markers show where the lines cross them](assets/number-sense-for-scale/02-where-design-changes.svg)

The chart keeps the per-user assumptions from section 4: 50 reads and 2 writes a day, a 3× peak. Reading left to right:

1. Peak reads pass 10,000 a second, one SQL database's indexed read rate, at about 70 lakh DAU. Repeated reads move to a cache, and the database gets read replicas. The [caching note](../07-read-path/01-caching-and-read-scaling.md) covers both.
2. Peak writes enter the 1,000 to 5,000 a second band of one SQL primary between about 1.7 and 8 crore DAU. Every write has to reach the primary, so read replicas don't help, and the fix is to split the data across several primaries, which the [partitioning note](../05-scaling-data/02-partitioning-and-sharding.md) teaches.
3. Peak reads pass 100,000 a second, one Redis instance, at about 7 crore DAU, and the cache itself has to be split across a Redis cluster.

Storage crosses its own line in the same range. At 10 crore DAU, 2 writes × 1 KB is 200 GB a day and 73 TB a year, more than one server's disks, so a product that size partitions its data even if the write rate alone would not force it.

The per-user multipliers move these crossings by the same factor. The chat app from section 4 writes 20 times more per user, so its writes line sits 20 times higher and reaches the one-primary band at about 8 lakh DAU instead of 1.7 crore. Two products with the same DAU can sit on opposite sides of a crossing, so ask about actions per user before you draw anything.

The chart still answers in your own assumptions. Real systems give you a check against those assumptions.

## 6. Indian systems as sanity ceilings

A few public numbers from Indian systems give you ceilings for an India-only product. If your estimate for one app exceeds the national system it runs on, an assumption is wrong. Each figure below is converted with the lakh-a-day rule from section 2.

**India's population** is about 146 crore. Active internet users were about 96 crore in the [IAMAI-Kantar report for 2025](https://www.businesstoday.in/technology/news/story/indias-internet-user-base-tops-950-million-as-rural-growth-ai-drive-adoption-513353-2026-01-29). An India-only product cannot have more daily users than that, and 100 crore DAU from section 5 is more than every Indian internet user opening it every day. For an India-only product the chart effectively ends around 10 to 20 crore DAU.

**UPI** processed [24.5 billion transactions in August 2026](https://inc42.com/buzz/upi-transactions-rise-4-mom-to-record-24-51-bn-in-august/), which is 2,450 crore in a month:

```text
per day       2,450 crore ÷ 31   ≈ 79 crore
per second    79 crore = 7,900 lakh → ≈ 7,900/s   (exact: 9,100/s)
```

The national payment rail, shared by every bank and payment app in India, averages under 10,000 transactions a second. A single payment app's estimate above that is wrong, and a design for one app's payments needs nothing like a million writes a second.

**Indian Railways** carried [741 crore passengers in 2025-26](https://theprint.in/india/record-1670-million-tonnes-cargo-741-cr-passengers-transported-in-2025-26-railway-ministry/2894368), about 2 crore a day, so about 200 journeys a second (exact: 235). Most of those are unreserved and suburban trips with no online booking: reserved journeys were [about 81 crore in 2024-25](https://www.dtnext.in/news/business/indian-railways-clocks-better-performance-higher-earnings-in-2024-25-830016), about 22 lakh a day or 25 a second on average. A reserved-ticket booking system is sized by the Tatkal window from section 4, because its daily average is tiny.

**JioHotstar** reported a [peak of 6.12 crore concurrent viewers](https://www.icc-cricket.com/media-releases/icc-champions-trophy-2025-becomes-highest-rated-multi-nation-cricket-tournament-ever-in-india-after-blockbuster-final) for the 2025 Champions Trophy final. Concurrent streams set the bandwidth. At an assumed 2 Mbit/s average per stream, mostly phones:

```text
6.12 × 10⁷ streams × 2 × 10⁶ bit/s ≈ 1.2 × 10¹⁴ bit/s = 120 Tbit/s
```

One data centre cannot send that much, so streaming at this scale runs on a CDN with servers placed inside Indian ISPs.

## Interview Use

Bring these numbers up in the first five minutes, while you agree the scope. Name the assumption each step uses and end with the verdict the number supports.

| Interviewer asks | Good answer | Staff answer adds |
|---|---|---|
| "It has a million users." | Asks whether that is registered, MAU, or DAU, then converts DAU to requests a second. | Says 10 lakh DAU at normal usage fits one primary, and asks which per-user action makes this product heavier than that. |
| "What's the peak?" | 3 × the daily average. | Asks whether the peak is set by an event (sale, booking window, match) and sizes from the event window instead. |
| "How much storage?" | Users × size per user, prefix moved two steps per million. | Separates hot data that must be in memory from cold bytes in an object store, and adds replicas and retention. |
| "How long would the migration take?" | Rows ÷ rate, read off 10⁴ s ≈ 3 hours, 10⁵ s ≈ a day. | Uses the answer to decide between an offline cutover and an online backfill with dual writes. |
| "Does it need sharding?" | Compares peak writes to one primary's 1K to 5K a second. | Names the DAU at which writes and storage cross one machine, and shows that the crossing moves with writes per user. |

Problems that use this note: every design problem in [10-problems](../10-problems/00-overview.md) starts with an estimate, and the chat, feed, and ticketing problems turn on the per-user multipliers and event peaks from section 4.

Mistakes that cost points:

- Treating a "million users" as registered users without asking, or as DAU when it was registered.
- Converting lakh to million by feel and ending up 10× off.
- Applying a 3× peak to a product whose traffic arrives in a booking window.
- Scaling to a billion DAU for an India-only product, which is more users than India has online.
- Proposing sharding at 10 lakh DAU for a read-heavy app that one primary serves with room to spare.

## Quick Reference

```text
1  lakh = 10⁵, crore = 10⁷      million → lakh × 10, crore → million × 10, billion → crore × 100
2  N lakh a day ≈ N a second    10⁴ s ≈ 3 hours, 10⁵ s ≈ 1 day, 10⁶ s ≈ 12 days, 10⁹ s ≈ 32 years
3  × 10 lakh moves the prefix up two steps (KB → GB), × 100 crore three (KB → TB)
   10 lakh × 1 bit = 125 KB     2²⁰ ≈ 10⁶     random 32-bit IDs collide ~116 times at 10 lakh users
4  DAU × actions ÷ 1 lakh × 3 = peak/s      online = DAU × minutes ÷ 1,440
   10 lakh DAU × 50 requests = 1,500/s peak → one primary, two app servers
5  reads pass one SQL DB ≈ 70 lakh DAU, writes pass one primary ≈ 1.7 to 8 crore DAU (at 2 writes/user)
6  India: 146 crore people, 96 crore online, UPI ≈ 9,000/s, Railways ≈ 235 journeys/s, 6 crore concurrent streams
```

## Related Notes

- [Back-of-the-Envelope Estimation](01-back-of-the-envelope-estimation.md): the constants used here, including one server's rates and the latency ladder
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): what happens at the first crossing in section 5
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): what happens at the write crossing
- [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md): B-tree depth and why row count alone does not slow a lookup
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): memory per open connection
- [Drills](../11-drills/00-overview.md): D0 is the timed estimation warmup

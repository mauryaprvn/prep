# Inverted Index

A support site holds 100 million tickets. Each one has about 1 KB of text, so together they take up 100 GB. A user searches for `redis failover`. A program that opens every ticket and looks for both words has to read all 100 GB, which takes 50 seconds at 2 GB/s. A search box needs its answer in tens of milliseconds.

A search engine does the reading earlier. When a ticket is added, the engine records which words it contains. A search for `redis failover` then reads the two records for those words and opens only the tickets it's going to show. The structure that holds these records is an **inverted index**.

## 1. From words to documents

Start with three short tickets:

![Three tickets on the left each list their words: doc 0 is T-801, doc 1 is T-802 and doc 2 is T-803. On the right, each word lists the doc IDs that contain it, such as failover with docs 0 and 2.](assets/inverted-index/01-forward-vs-inverted.svg)

The application stores tickets as shown on the left, with each ticket holding its own words. This is the **forward** direction, from a document to its words. To find `failover`, you have to check all three tickets.

The right side stores the same information by word, which is the **inverted** direction. To find `failover`, you read one row and get docs 0 and 2.

Each word the index can look up is called a **term**. Section 3 shows how text becomes terms, so for now you can read "term" as "word". The doc IDs stored for one term form its **posting list**, and each entry in the list is a **posting**. The **term dictionary** lists every term, along with where its posting list is stored.

### Ticket IDs and doc IDs

`T-801` is a **ticket ID**, which the application created. `0` is a **doc ID**, which the search engine assigned. Doc IDs start at 0 and go up by one for each document added. The engine stores each ticket ID with its document, so it can turn docs 0 and 2 back into `T-801` and `T-803` before returning them.

Doc IDs have two useful properties. They're small integers, so they take up little space. And because each new document gets a higher doc ID than the one before, adding it to the end of a posting list keeps the list sorted.

> [!IMPORTANT]
> Applications must store ticket IDs, never doc IDs. Section 11 shows that each part of an index numbers its own documents, and that a document's doc ID can change.

### The index is a copy

The tickets themselves live in the product's database, which is the **source of truth**. The inverted index is built from them, with three consequences:

- The index can fall behind, so a ticket saved a moment ago might not be searchable yet.
- You can delete the index and rebuild it from the database, for example to fix a bug or change how text is processed.
- Deleting a ticket from the database doesn't remove it from the index. The delete has to be sent to the index too.

Section 14 covers how to keep the two in step.

The copy also takes up space. [Lucene](https://lucene.apache.org/core/), the library inside Elasticsearch, OpenSearch and Solr, gives 20% to 30% of the text's size as a rough guide. Your data and settings can push it higher. Section 6 estimates about 35 GB for these tickets, and section 13 adds the other data a search engine stores alongside the index.

## 2. Answering a query with sorted lists

A one-word query reads one posting list. To find tickets that contain both `redis` and `failover`, the engine reads both lists and keeps the doc IDs that appear in each. This is an **intersection**, written `redis AND failover`.

Posting lists are sorted by doc ID. Take slightly longer lists from a larger index, where `redis` is in docs 2, 5, 8, 13, 21 and 34, and `failover` is in docs 5, 13 and 40. The engine starts at the beginning of each list:

![Six comparisons of the redis list and the failover list. The current ID in each list is outlined. Row 2 finds 5 in both lists and row 4 finds 13. After row 6 the redis list is empty, and the answer is 5 and 13.](assets/inverted-index/02-intersection.svg)

In row 1, the current IDs are 2 and 5. The `failover` list starts at 5 and only goes up, so it can't contain 2, and the engine moves the `redis` list forward. In row 2, both lists are at 5, so doc 5 is a match and both lists move forward. The same rule applies to every row: if the IDs match, keep the ID and move both lists. Otherwise, move the list with the smaller ID.

The search stops when either list runs out. Neither list ever moves backward, so the number of steps is at most the two lengths added together. It's the same walk as the merge step in merge sort.

A query for either word is a **union**, written `redis OR failover`. The engine walks the lists in the same way but returns every ID it finds, once each. It has to finish both lists, because any remaining ID is also a match.

> [!NOTE]
> Typing two words doesn't always mean AND. Elasticsearch's [`match` query](https://www.elastic.co/guide/en/elasticsearch/reference/8.19/query-dsl-match-query.html) uses OR unless you set `operator` to `and`. With OR, tickets that contain both words usually rank higher, but tickets with only one can still appear.

### Why use sorted lists instead of hash sets?

A hash set can also answer an AND quickly. For each ID in the shorter list, you check whether it's in the other list's set. Sorted lists are a better fit for a search engine for three reasons:

- They take less space. Neighboring IDs are close together, so the engine can store the differences between them in one or two bytes each (section 6). A hash set stores full IDs and also needs empty slots.
- They can be skipped through. The engine can jump to the first ID at or after 20,450 without reading most of the earlier IDs (section 7).
- They make it easier to score results. The engine moves through all the lists in doc ID order, so it has every matching term for doc 13 at the same time. It can score doc 13, keep it if it's one of the best so far, and move on. This is called **document-at-a-time** processing, and section 8 relies on it.

The lookup only works if the query and the document produce the same terms. A search for `Redis` should find a ticket that says `redis`, so the engine has to process both before comparing them.

## 3. Turning text into terms

An **analyzer** turns text into terms. The engine runs one on each document when it's indexed, and on each query.

![The title "Redis Failover: Running Replicas!" is split into four words, lowercased, and stemmed to redis, failover, run and replica. The query "running replica" goes through the same steps and becomes run and replica.](assets/inverted-index/03-analyzer.svg)

This analyzer has three steps. It first splits the title at spaces and punctuation into four **tokens**. It then changes them to lowercase, so `Redis` becomes `redis`. The last step is **stemming**, which removes word endings, so `running` becomes `run` and `replicas` becomes `replica`. The results are the terms stored in the index. The query goes through the same steps and becomes `run` and `replica`, so it matches this title.

Each step affects which searches find a document:

| Step | Example | Effect on search |
|---|---|---|
| Lowercase | `Redis` → `redis` | Upper and lower case match each other. |
| Split at punctuation | `us-east-1` → `us`, `east`, `1` | Each part can be found, but the index no longer has the whole name as one term. |
| Remove stop words | Drop `the` and `a` | The index is smaller, but the removed words can't be searched for. |
| Stem | `running` → `run` | More tickets match, including some that shouldn't. |
| Add synonyms | `car` → `car`, `automobile` | More tickets match, and the engine has more posting lists to read. |

Stemmers follow rules about word endings, so their output isn't always a real word. An English Porter stemmer reduces both `organization` and `organ` to `organ`, so a search for either one finds both. The widely used [Snowball English stemmer](https://snowballstem.org/algorithms/english/stemmer.html) turns `redis` into `redi` and `failover` into `failov`. Searches still work, because the same rule runs on the query. This note uses a simpler stemmer that leaves those two words alone, so the examples are easier to read.

Names, codes and log fields usually need a different analyzer from ordinary text. One that turns `C++` into `c` would make a search for `C++` match every ticket that contains `c`. For an ID that must match exactly, store the whole value as one term.

> [!TIP]
> If a document is missing from the results, check its terms before you look at ranking. Elasticsearch's `_analyze` API shows the terms an analyzer produces. Run it on both the document text and the query.

> [!WARNING]
> Changing the analyzer doesn't change terms that are already in the index. Old documents keep their old terms, so some searches will stop finding them without any error. You have to reindex the old documents (section 14).

A query can use a different analyzer from the one used for indexing. For example, some systems add synonyms only to queries. The terms it produces still have to exist in the index.

### Each field has its own terms

A ticket has several fields, such as `title`, `body`, `status` and `tenant_id`, and each one can have its own analyzer. The `title` and `body` hold ordinary text. `status` and `tenant_id` are stored whole, because `open` and `acme` must match exactly.

Each field also has its own terms. `title:redis` and `body:redis` are separate terms with separate posting lists. To search both fields, the engine looks up both terms. It can then give a match in the title a higher score than one in the body. The rest of this note leaves out the field name when only one field is involved.

### What a posting stores

In section 1, doc 1 contained the words `redis cache eviction`. If those words are its title, indexing it adds these postings:

```text
title:redis      doc 1   frequency 1   positions [0]
title:cache      doc 1   frequency 1   positions [1]
title:eviction   doc 1   frequency 1   positions [2]
```

A posting can hold several kinds of information. Lucene stores them in separate files, so a query reads only the kinds it needs:

| Information | Used for | Main Lucene file |
|---|---|---|
| Doc ID | Finding matching documents | `.doc` |
| Frequency: how many times the term appears in the field | Ranking (section 4) | `.doc` |
| Positions: where the term appears, counted in words | Phrase searches (section 9) | `.pos` |
| Offsets: where the term starts and ends, counted in characters | Highlighting matches | `.pay` |

A search for `redis AND failover` doesn't need positions, so it never reads `.pos`. That saves a lot of reading, because positions often take up more space than doc IDs and frequencies together. You can choose whether to store positions and offsets for each field.

The index can now find matching tickets. The next step is to decide which ones to show first.

## 4. Ranking the matches with BM25

Millions of tickets may contain `redis` or `failover`, but most users look only at the first ten. To choose those ten, the engine gives each match a score based on three ideas:

1. A ticket that says `failover` five times is probably more about failover than a ticket that says it once. Each extra mention should add less than the one before, or repeating a word would be an easy way to rank higher.
2. Matching a rare word tells you more than matching a common one. If 200,000 tickets contain `failover` and 90 million contain `the`, matching `failover` tells you much more.
3. A long ticket has more chances to contain a word, so a match in a short ticket should usually count for more.

**TF-IDF** is an older scoring method that multiplies how often a term appears in a document by how rare the term is. In its simplest form, 20 mentions score 20 times as much as one, which goes against the first idea. **BM25**, the default in Lucene, limits how much repeated mentions can add and adjusts for length:

```text
score(D, Q) = the sum, over each query term q, of

                       f(q, D) × (k1 + 1)
     IDF(q) × ---------------------------------------
              f(q, D) + k1 × (1 - b + b × |D| / avgdl)

  IDF(q) = ln( 1 + (N - n(q) + 0.5) / (n(q) + 0.5) )

  f(q, D)  how many times q appears in this field of document D
  |D|      the field's length in document D, in terms
  avgdl    the field's average length
  N        the number of documents that have this field
  n(q)     how many of them contain q in this field
  k1, b    settings; Lucene's defaults are k1 = 1.2 and b = 0.75
```

The first part, `IDF(q)`, is **inverse document frequency**, which measures how rare a term is. The fraction, called the **term frequency part** here, covers repeated words and document length.

### Rare terms

IDF depends only on how many documents contain the term. With 100 million tickets:

| Term | Tickets that contain it | IDF |
|---|---:|---:|
| `the` | 90,000,000 | 0.11 |
| `redis` | 3,000,000 | 3.51 |
| `failover` | 200,000 | 6.21 |
| `quorum` | 500 | 12.21 |

The table rounds each IDF, but the calculations in this note use the full values. If everything else is the same, matching `failover` adds about 59 times as much to the score as matching `the`. The later sections use these same counts.

### Repeated words and document length

![The BM25 term frequency part for a document of average length. It's 1.00 at one mention, 1.38 at two, 1.77 at five and 2.08 at 20, and stays below 2.2. The raw count rises in a straight line and quickly leaves the chart.](assets/inverted-index/04-bm25-saturation.svg)

For a ticket of average length, the term frequency part is 1.00 for one mention, 1.38 for two, 1.77 for five and 2.08 for twenty. It gets closer to `k1 + 1`, or 2.2, but never reaches it. A higher `k1` lets repeated words keep adding more to the score, and also raises that limit.

Length is compared with the average, and `b` controls how much it matters. With `b = 0.75`, the length factor `(1 - b + b × |D| / avgdl)` is 0.625 for a ticket half the average length and 1.75 for one twice the average. The factor is in the denominator, so the shorter ticket scores higher. Setting `b = 0` turns off the length adjustment.

### Scoring two tickets

Section 2 found that docs 5 and 13 contain both words. Suppose the average ticket is 170 words long. Doc 5 is twice as long and mentions the words more often:

| | Doc 5: 340 words | Doc 13: 85 words |
|---|---:|---:|
| Length factor | 1.75 | 0.625 |
| `redis` | 3 mentions: 3.51 × 1.294 = 4.54 | 1 mention: 3.51 × 1.257 = 4.41 |
| `failover` | 2 mentions: 6.21 × 1.073 = 6.67 | 1 mention: 6.21 × 1.257 = 7.81 |
| Score | 11.21 | **12.22** |

Doc 13 ranks first because it's short, even though it mentions each word only once. With `b = 0`, length wouldn't count, and doc 5 would win by 14.06 to 9.72. Before you change `k1` or `b`, measure the results on real searches where people have already judged which documents are relevant.

BM25 scores are only useful for comparing results within the same query. A score of 12.22 doesn't mean the ticket is 12.22% relevant, and scores from different queries can't be compared. Many systems also use other signals, such as a higher weight for title matches, how recent a ticket is, or how close the query words are to each other (section 9).

### The highest score a term can add

The term frequency part is always below `k1 + 1`, and a term's IDF is the same for every document in the query. The most a term can add is therefore just under `2.2 × IDF`:

```text
redis      2.2 × 3.51 =  7.7
failover   2.2 × 6.21 = 13.7
```

A ticket that contains only `redis` can never score as high as 7.7, so the engine knows this limit before it looks at the ticket. Section 8 uses it to avoid scoring most matches.

> [!NOTE]
> Lucene 8 and later [leave out the constant `k1 + 1`](https://issues.apache.org/jira/browse/LUCENE-8563), which divides these scores by 2.2. Elasticsearch's default BM25 [adds it back](https://github.com/elastic/elasticsearch/blob/main/server/src/main/java/org/elasticsearch/lucene/similarity/LegacyBM25Similarity.java). The order stays the same as long as every part of the score uses BM25 with the same `k1`. Lucene also rounds document lengths so that each fits in one byte, so a score you calculate by hand can differ slightly.

Before the engine can score anything, it has to find each term's posting list. Section 1 treated the term dictionary as a simple table, but a large index can hold millions of terms.

## 5. Finding a term among millions

Typos, codes and IDs are all terms, so an index can hold 100 million of them. One option is a hash map from each term to its posting list. At about 40 bytes for each term and its pointers, it would need about 4 GB of memory, even though most terms are rarely searched for. You could keep the hash map on disk, but hashing scatters similar words. It couldn't efficiently find every term that starts with `rep`, for example.

Search engines keep the terms in sorted order on disk, divided into blocks. A much smaller **term index** records where the blocks are. It usually stays in the operating system's memory cache for files, called the **page cache**. The term dictionary stays on disk, and the engine reads only the blocks it needs.

### From a trie to a posting list

Lucene's term index stores the prefixes that its blocks have in common. A **trie** does this by storing one letter at each step, so prefixes that begin with the same letters share those steps. To follow a prefix, you start at the root and take one step for each letter.

![The term index on the left has the prefixes q, r and s, with ra, re and ro under r. The prefix re points to block 7. In block 7, the suffix dis stands for redis and gives offset 4096 in the .doc file. At that offset is the posting list for redis.](assets/inverted-index/05-term-dictionary.svg)

The term index holds prefixes of terms, so it doesn't contain `redis` itself. To look up `redis`:

1. The engine follows `r`, then `e`. There's no `d` after `re`, so it stops. The prefix `re` points to block 7, which holds the terms that start with `re`.
2. It loads block 7, from disk if it isn't already in the page cache. All the terms in this block start with `re`, so the block stores only the rest of each term. The engine looks for `dis` and finds offset 4096. The entry also holds the number of documents that contain the term, which is `n(q)` in section 4's IDF formula.
3. It starts reading the `redis` posting list at offset 4096 in the `.doc` file.

Now look up `redix`, which isn't in this index. It starts with the same letters, so the engine loads block 7 and looks for `dix`. It isn't there, so the term doesn't exist and there's no posting list to read. If the term index has no block that could contain a term, the engine can stop before it even loads a block.

By default, a Lucene block holds about 25 to 48 entries. If too many terms share one prefix, Lucene uses longer prefixes or splits the terms across several blocks.

> [!NOTE]
> Many articles, and Lucene versions before 10.3, describe the term index as a **finite state transducer (FST)**. An FST also follows letters to find a value, but it can save more space by sharing matching endings as well as matching beginnings. [Lucene 10.3](https://lucene.apache.org/core/10_3_0/core/org/apache/lucene/codecs/lucene103/blocktree/Lucene103BlockTreeTermsWriter.html) uses a trie for each field. Both connect block prefixes to blocks on disk. Since Lucene 8, the term index [can be read through the page cache](https://issues.apache.org/jira/browse/LUCENE-8635) instead of being loaded into the Java heap.

### Prefixes, wildcards and typos

Because the terms are sorted, every term that starts with `rep` is next to the others. For `rep*`, the engine finds the first term that could match, such as `repair`, and reads forward until the terms no longer start with `rep`. In this example, it finds `repair` and `replica`, and then combines their posting lists in the same way as an OR.

Other searches have to check more terms. Matches for `*over` could be anywhere in the dictionary, so the engine may have to check every term. A **fuzzy** search allows for typos. For example, a search for `failovr` that allows one edit finds `failover`. Sorted terms let the engine skip groups of terms whose prefixes already need too many edits, but a fuzzy search can still match a lot of terms. Each match adds another posting list to combine, so engines limit how many terms these searches can use.

### Autocomplete needs its own index

Autocomplete also starts with a prefix, but it needs different data. The term index holds prefixes of single terms, such as `re`. Autocomplete has to suggest whole searches, such as `redis cluster`, and rank them by how often people use them.

It usually has its own trie or FST, built from past searches. After someone types `r`, checking every search that starts with `r` would take too long. Instead, a busy system stores the best suggestions at each prefix. This takes more memory, and the suggestions have to be updated as people's searches change, but each lookup only has to follow a few letters.

A trie finds matching prefixes. Autocomplete needs other features to correct typos, personalize suggestions, or block ones that shouldn't appear. [Search Autocomplete](../10-problems/06-search-autocomplete.md) covers the full system.

The engine can now find a posting list, but the list itself can be large. The `redis` list has 3 million doc IDs.

## 6. Making posting lists smaller

Each doc ID can be stored in 4 bytes, so the 3 million doc IDs for `redis` take 12 MB. To estimate the size of the whole index, suppose a 1 KB ticket has 170 words, 100 of them different. Each different word creates a posting, so 100 million tickets create 10 billion postings. At 4 bytes each, the doc IDs alone would take 40 GB.

Because the IDs are in order, the engine can store a smaller number: the difference between each ID and the one before it. This is called a **gap**.

![Doc IDs 1, 9, 420, 421 and 900 become the gaps 1, 8, 411, 1 and 479. Five 32-bit numbers take 160 bits. At 9 bits each, the gaps take 45 bits.](assets/inverted-index/06-gap-encoding.svg)

The first gap is measured from 0. The largest gap, 479, needs 9 bits, so all five can be stored at 9 bits each. That takes 45 bits instead of 160, plus a small header that records the width. To get the IDs back, the engine adds up the gaps: 0 + 1 = 1, 1 + 8 = 9, 9 + 411 = 420, and so on.

### Packing postings in blocks

If a whole list used one width, a single large gap would make every gap take up more space. Engines split the list into blocks and choose a width for each block, so a large gap affects only its own block. This note uses blocks of 128 postings, as Lucene 10.3 does. [Lucene 10.4](https://lucene.apache.org/core/10_4_0/core/org/apache/lucene/codecs/lucene104/Lucene104PostingsFormat.html) uses 256.

Common terms have smaller gaps, so each of their postings takes less space. If the matching tickets are spread randomly, the sizes are roughly:

| Term | Average gap | Typical bits per gap | 4-byte IDs | Packed IDs |
|---|---:|---:|---:|---:|
| `redis` | 33 | 8 | 12 MB | 3 MB |
| `failover` | 500 | 12 | 0.8 MB | 0.3 MB |

The width has to fit the largest gap in each block, which is why it's more than the average gap needs. If similar tickets arrive together, such as during an outage, their gaps are smaller and take up even less space.

Packing every gap in a block at the same width is called **Frame of Reference** encoding. Engines use different methods for different lists:

| Method | How it works | Good for |
|---|---|---|
| Variable-byte | Uses 7 bits of each byte for the number and 1 bit to show whether another byte follows. A gap below 128 takes one byte. | Short lists, and postings left over after the last full block |
| Frame of Reference | Uses the width of the block's largest gap. | Blocks with similar gaps, and fast decoding |
| Patched Frame of Reference | Uses a width that fits most of the gaps and stores the few large ones separately. | Blocks with a few unusually large gaps |
| Bitmap | Stores one bit for every document. | Terms found in a large share of documents |

A bitmap for 100 million tickets is always 12.5 MB. That's wasteful for `failover`, but it stores the 90 million doc IDs for `the` at about 1.1 bits each. For more methods and how they compare, see [this survey of inverted index compression](https://arxiv.org/pdf/1908.10598).

### Estimating the size of the index

Suppose a test on sample tickets gives these average sizes:

```text
doc IDs       10 billion postings  × 1.2 bytes  = 12 GB
frequencies   10 billion postings  × 0.3 bytes  =  3 GB
positions     17 billion words     × 1 byte     = 17 GB
term dictionary, skip data and other data       ≈  3 GB
                                          total ≈ 35 GB
```

Most words appear once in a ticket, so frequencies take up little space. There's one position for every word, so positions make up about half of this index. Measure your own data before you choose hardware, because these averages depend on the text and the index settings.

A smaller index also makes searches faster, because more of it fits in the page cache. Reading and decoding a block already in memory takes roughly 100 ns. Reading it from an SSD takes roughly 100 µs, about 1,000 times as long. [Database Storage Engines](../04-storage/03-database-storage-engines.md) explains the page cache.

Gaps do have a downside. To find one doc ID, the engine would normally have to add up every gap before it. The next section shows how to start partway through the list.

## 7. Skipping through a list

Suppose a user searches for `quorum AND redis`. `quorum` is in 500 tickets and `redis` is in 3 million. The method in section 2 could read all 3 million `redis` IDs to find at most 500 matches.

The engine can instead start with the shorter list and use it to decide where to look in the longer one. For each `quorum` ID, it asks for the first `redis` ID that's equal or higher. Lucene calls this operation `advance(d)`, and research papers call it **next-GEQ**, short for "next greater than or equal":

```text
d = the first quorum ID
while d exists:
    r = redis.advance(d)
    if r doesn't exist: stop
    if r == d:
        keep d
        d = the next quorum ID
    otherwise:
        d = quorum.advance(r)
```

If `redis` moves past `d`, that document can't match. Any later match must be at `r` or after it, so the engine moves `quorum` forward to `r` or the next ID after it.

### Finding the right block

To skip a block, the engine needs to know where its doc IDs end. Each block therefore has **skip data** that records its last doc ID and where the next block starts.

![Eight redis blocks with their last doc IDs. Looking for 5,012 decodes block 2 and finds 5,012. Looking for 20,450 decodes block 5 and returns 20,466, which isn't a match. Looking for 30,877 decodes block 7 and finds 30,877. The other five blocks are skipped.](assets/inverted-index/07-skip-jumps.svg)

To find `redis.advance(5,012)`, the engine checks the last ID in each block:

1. Blocks 0 and 1 end at 1,900 and 4,100, so they can't contain 5,012.
2. Block 2 ends at 6,050, so the answer must be there. The engine decodes only this block.
3. The first gap in block 2 is measured from 4,100, the last ID in block 1. The engine starts there and adds the gaps until it reaches 5,012 or goes past it. It finds 5,012, so this is a match.

For the next `quorum` ID, 20,450, the engine skips blocks 3 and 4 and decodes block 5. It finds that the next `redis` ID is 20,466, so 20,450 isn't a match. It then calls `quorum.advance(20,466)`, which returns 30,877. Block 7 contains 30,877, so that's a match. With no `quorum` IDs left, the search ends with 5,012 and 30,877.

### When skipping helps

The `redis` list has 3 million postings, or 23,438 blocks of 128. The 500 `quorum` lookups decode at most 500 of those blocks, about 2%.

Now search for `failover AND redis`. `failover` is in 200,000 tickets, which is about 8.5 lookups for each `redis` block. If those tickets are spread evenly, the engine has to decode almost every block. Starting with `failover` still means fewer lookups than starting with `redis`, but skipping saves little decoding. Skipping saves the most when the short list has far fewer IDs than the long list has blocks.

Checking the skip data for 23,438 blocks also takes time, so Lucene has a second level with one entry for every 32 blocks. That's 733 entries for `redis`. The engine uses the second level to get close to the right place, then checks the blocks in that group.

Skipping works here because an AND needs both terms. If an OR needs every match, it can't skip any IDs. An OR that needs only the best 10 results can skip some, as long as it knows they can't score high enough.

## 8. Skipping documents that can't reach the top results

A search for `redis OR failover` can match up to 3.2 million tickets, but the user needs only the best 10. **Dynamic pruning** finds the same top 10 without scoring every match.

The engine keeps the 10 best tickets it has found so far in a min-heap, with the lowest-scoring one on top. That ticket's score is **θ** (theta), the score to beat. The heap isn't full until the engine has found 10 matches, so it can't skip any tickets based on their scores before then. After that, a new ticket must score above θ to replace the one on top. Each replacement can raise θ, but it never goes down. In this example, the engine breaks ties by keeping the lower doc ID, so a later ticket with the same score can't enter the heap.

### Using the highest score for each term

Section 4 showed that `redis` can add up to 7.7 to a score and `failover` up to 13.7. Together, they can add up to 21.4. The engine compares these limits with θ:

| θ | Tickets that could still beat θ | What the engine does |
|---|---|---|
| Below 7.7 | Those with either word | Checks both lists. |
| From 7.7 up to 13.7 | Those with `failover` | Goes through `failover` and checks whether each ticket also has `redis`. |
| 13.7 or higher | Those with both words | Treats the search as an AND and skips ahead as in section 7. |

Once θ reaches 7.7, a ticket with only `redis` can't make the top 10. The engine no longer uses the 3 million `redis` postings to find tickets. It uses them only to add to the score of tickets found through `failover`, which is in 200,000 tickets.

This method is called **MaxScore**. It also works with more terms. Suppose the search adds `cache`, which is in 5 million tickets and can add up to 6.6. Together, `redis` and `cache` can add up to 14.3. Once θ reaches 14.3, a ticket must contain `failover` to beat it. `redis` and `cache` are then **non-essential terms**, because even together they can't beat θ. The engine finds tickets using the remaining **essential term**, `failover`.

**WAND** (weak AND) applies the same limits to each list's current position. Suppose θ is 15, `redis` is at doc 40, and `failover` is at doc 900. WAND puts the lists in order of their current doc IDs and adds their limits until the total is above θ:

```text
redis      doc 40    adds up to 7.7    total  7.7   can't beat 15
failover   doc 900   adds up to 13.7   total 21.4   can beat 15
```

Docs 40 to 899 can contain only `redis`, so none of them can beat 15. Doc 900, the first one that could, is called the **pivot**. The engine calls `redis.advance(900)`. If that returns 900, doc 900 contains both words and gets scored. If it returns 905, the order has changed and the engine repeats the check, which makes doc 905 the next pivot. It then calls `failover.advance(905)`.

### Using the highest score in each block

A term's overall limit may come from a short ticket that uses the term many times. Most parts of its posting list have lower limits, so the engine also works out a limit for each block. **Block-Max WAND** adds these block limits to WAND, and MaxScore can use them too.

Each term has its own blocks. `failover` is less common than `redis`, so 128 `failover` postings cover a wider range of doc IDs. The engine splits the doc IDs wherever a block for either term ends, then adds the two limits for each range:

![The failover list has two blocks and the redis list has five, covering doc IDs 0 to 42,000. Their edges create six ranges with combined limits of 12.2, 14.8, 11.9, 15.4, 17.6 and 15.9. θ is 15.0, so the first three ranges are skipped.](assets/inverted-index/08-block-max-wand.svg)

When θ is 15.0, the engine can skip the first three ranges, where the limits are 12.2, 14.8 and 11.9. It never has to decode F0, R0 or R1, because those blocks cover only skipped ranges. R2 covers docs 15,001 to 28,000. Its first part is skipped, but the engine still has to decode the block because docs 21,001 to 28,000 could beat θ.

The last three ranges could contain a better result, so the engine looks for matching tickets there. A limit of 15.4 doesn't mean that any ticket actually scores 15.4, because the two highest scores may come from different tickets. If θ rises to 16, the engine can also skip any of the 15.4 and 15.9 ranges it hasn't reached yet.

### How blocks store their limits

A block is never changed after it's written, but its highest score can change. As new tickets arrive, `N`, `n(q)` and the average length change, and so do the BM25 scores. Storing one maximum score for each block would soon give the wrong limit.

Lucene stores the frequency and length pairs that could produce the highest score, which it calls **impacts**. Suppose a `redis` block has three postings:

```text
3 mentions in a 340-word ticket    keep
1 mention  in an 85-word ticket    keep
1 mention  in a 200-word ticket    drop
```

The last ticket can't score higher than the second one, because they have the same number of mentions and the last ticket is longer. The first two can't be compared without the current average length and settings, so Lucene keeps both. During a search, it calculates both scores using the current values. For the tickets in section 4, the scores are 4.54 and 4.41, so the block's limit is 4.54.

### When pruning saves less work

Pruning saves more work when θ rises quickly. [The team that added Block-Max WAND to Lucene 8](https://pmc.ncbi.nlm.nih.gov/articles/PMC7148045/) found that searches ran 3 to 7 times faster in Lucene's own benchmarks. On two large web collections, searches for the top 10 results were 3.2 to 3.4 times faster, but searches for the top 1,000 were only 1.3 to 1.5 times faster. With more results to keep, θ is lower and the engine can skip less. Current Lucene uses a version of MaxScore with block limits for ordinary top-`k` OR searches. It uses WAND with block limits for some others, such as OR searches that must match at least two terms.

> [!CAUTION]
> Pruning doesn't count the documents it skips, so it can't give an exact total. By default, Elasticsearch counts accurately up to 10,000 matches. If there are more, it reports at least 10,000 and can keep skipping. Setting `track_total_hits` to `true` gives the exact total, but makes the engine visit every match.

BM25 uses how often each word appears, but it doesn't check whether the words are next to each other. Phrase searches need to know each word's position too.

## 9. Phrases and positions

A search for `"redis failover"`, in quotes, finds only text where `redis` comes immediately before `failover` in the same field. The positions from section 3 let the engine check this.

The engine first finds documents that contain both words, which gives docs 5 and 13 from section 2. It then reads the positions in each document and looks for a `failover` position that's one higher than a `redis` position:

![Doc 5 has redis at positions 0, 5 and 12, and failover at 6 and 13. The phrase appears at 5 and 6, and at 12 and 13. Doc 13 has redis at 3 and failover at 20, so it doesn't contain the phrase.](assets/inverted-index/09-positions.svg)

Doc 5 contains the phrase twice. Doc 13 contains both words, but they aren't next to each other. Position lists are sorted too, so the engine can compare them as in section 2. The difference is that it looks for positions one apart instead of equal positions. For a three-word phrase, the third word must be two positions after the first.

In section 4, doc 13 ranked above doc 5. If people searching for `redis failover` usually mean the phrase, you can keep the normal search and add a bonus for documents that contain it. Doc 5 could then rank first, and doc 13 would still be in the results. Requiring the phrase would remove doc 13 completely.

### Allowing words between the terms

Phrase searches can allow a limited amount of movement, called **slop**. In Lucene, slop is the number of positions the words may move to match the phrase. `redis cluster failover` matches `"redis failover"~1` because moving `failover` back one position puts the two words next to each other. `failover redis` has the words in reverse order, so it needs a slop of at least 2. Closer matches score higher.

### Choosing how to support phrases

A phrase search has to read the positions for each document that contains all its words. If the words are common, it may have to check many documents, even if few contain the phrase. Section 6 estimated that positions make up about half the index, so you may want to store them only for some fields. An ID field that needs exact matches doesn't need them. The main options for a text field are:

| Option | What it costs | Good for |
|---|---|---|
| Store positions | A larger index, and more reading during phrase searches | Any phrase, or words near each other |
| Index pairs of words as single terms, called **shingles** | Many more terms, and a larger index | Frequent two-word phrases, such as `redis_failover` |
| Check the original text | Slower phrase searches, because the engine has to read the text of each possible match | Logs, where phrase searches are rare and space matters more |

Elasticsearch's [`match_only_text`](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/match-only-text) field uses the last option. It also doesn't rank matches with BM25.

Indexing short sequences of characters, called **character n-grams**, solves a different problem: searching for text inside words. With three-character n-grams, `failover` is stored as `fai`, `ail`, `ilo`, `lov`, `ove` and `ver`, so the engine can look up parts of the word. This makes the index much larger, and the engine may need to check the original text to confirm a longer match.

These searches all look for words. Many also have conditions, such as showing only open tickets from one customer.

## 10. Filters, sorting and returned fields

A support agent at Acme searches for `redis`, but should see only `tenant_id = acme` and `status = open` tickets. These conditions are **filters**. Each ticket either passes or doesn't, and a filter doesn't change its score.

### Finding the documents that pass a filter

The engine chooses how to find matches based on the type of filter:

- For an exact value such as `status = open`, it uses that term's posting list. `open` is a term in the `status` field, so this is a normal index lookup.
- For a range of numbers or dates, such as tickets from the last 30 days, Lucene uses a **BKD tree**. It stores the values in blocks and records the lowest and highest value for each part of the tree. A search can skip any part outside the range.

If another condition has already narrowed down the results, the engine can check each remaining document instead. Suppose the tickets were created evenly over a year. The last 30 days would then include about 8 million of them. A search for `quorum` has only 500 matches, so it's faster to check those 500 dates than to collect 8 million doc IDs. To do this, the engine has to look up the date for each doc ID, using the stored columns described at the end of this section. Lucene compares the cost of the two methods and chooses between them.

### Applying filters before choosing the top results

The engine combines filters as part of the search. A document must pass every filter before it can be added to the top-10 heap:

![For docs 0 to 11, the tenant and status filters are combined. The redis posting list has docs 1, 2, 4, 7, 8 and 10. Docs 1, 7 and 10 pass both filters and are scored. Docs 2, 4 and 8 are skipped.](assets/inverted-index/10-filter-bitsets.svg)

Each filter in the figure is shown as a **bitset**, with one bit for each document. A 1 means the document passes. The engine combines the two filters with AND, then checks the bit for each `redis` match. Docs 2, 4 and 8 don't pass, so they aren't scored. The engine doesn't always need a bitset. It can also move through the filters' posting lists as in section 7.

If the engine filtered after finding the top results, it could miss some. Suppose a search needs two results, and tickets from other customers score 20 and 19. θ would be 19, so pruning would skip an Acme ticket that could score at most 12. The filter would then remove the other two tickets and leave no results, even though Acme had a match. Filtering first lets only Acme tickets raise θ.

### Reusing filter results

If a filter is expensive and used often, the engine can keep its result as a bitset. It does this separately for each **segment**, a part of the index that can't change after it's written (section 11). Because a segment's documents don't change, the cached result stays valid for that segment. Deleted documents are checked separately.

A bitset for 100 million tickets takes 12.5 MB. Caching one for each of 1,000 users would take 12.5 GB, and each user's filter might never be used again. Lucene decides what to cache using these [rules](https://github.com/apache/lucene/blob/main/lucene/core/src/java/org/apache/lucene/search/UsageTrackingQueryCachingPolicy.java):

- It never caches a filter for a single term, such as `status = open`, because reading a posting list is already fast.
- By default, it keeps track of the last 256 filters used. It can cache an expensive one, such as a date range, after 2 uses. Most others need 4 or 5.
- It caches results only for [larger segments](https://github.com/apache/lucene/blob/main/lucene/core/src/java/org/apache/lucene/search/LRUQueryCache.java). They must have more than 10,000 documents and be more than half the average segment size.

> [!TIP]
> Round time ranges when users don't need an exact time. A filter for the last 30 days that starts at `now-30d` has a new start time for every search, so its cached result can't be reused. In Elasticsearch, `now-30d/d` rounds the start to the beginning of the day, so every search that day can use the same result.

### Looking up values by document

A posting list takes you from a value to its documents. Some tasks need the opposite: starting with a document and looking up its values. This is the forward direction from section 1. Search engines store these values in two ways:

- **Doc values** store one field for many documents together, like a column in a table. The engine uses them for sorting by date, for **facets** such as the number of tickets in each category, and for the filter checks above.
- **Stored fields** keep all of a document's saved fields together, like a row in a table. The engine uses them to return the ticket ID, title and other details. In Elasticsearch, the stored `_source` holds the original JSON document.

| Structure | Example question |
|---|---|
| Posting list | Which docs contain `redis`? |
| BKD tree | Which docs were created in the last 30 days? |
| Doc values | When was each of these docs created? |
| Stored fields | What should be shown for doc 5? |

Sorting 10,000 matches by date reads only the `created_at` column. Getting the same dates from stored fields would mean reading 10,000 saved documents. Stored fields work best when the engine needs several fields from a few documents, such as the 10 results it will show.

Every structure so far assumes that its data stays the same. New tickets still arrive all the time, so the engine needs a way to add them.

## 11. Adding, updating and merging documents

Suppose a new ticket contains `redis`. If it has the highest doc ID, its posting belongs at the end of the `redis` list. Adding it there would still change the list's last block, its skip data and the document count in the term dictionary. The ticket's other words have lists that would need the same changes, while searches are reading them. Compressed blocks are usually packed together, so there's no room to grow one without moving the data after it.

Lucene avoids this by never changing an existing list. It collects new documents in memory, then writes them as a new **segment**. Each segment is a complete small index, with its own term dictionary, posting lists and doc IDs. Once a segment has been written, none of its documents or posting lists change.

### Searching several segments

Doc IDs start at 0 in every segment. To tell them apart during a search, Lucene gives each segment a **base** equal to the total number of documents in the segments before it. Suppose segment A has 3 documents and segment B has 2:

```text
segment A   base 0   redis → [0, 1]   search-wide IDs 0 and 1
segment B   base 3   redis → [0, 1]   search-wide IDs 3 and 4
```

These search-wide IDs are only used for the current set of segments. The engine searches each segment and uses one heap for the results, so a high score in A raises θ and can help it skip blocks in B. To calculate IDF, it adds up the document counts from all the segments, so a term has the same IDF in each one. Each segment adds more work, because the engine has to look up every term again and go through another set of posting lists.

### Updating a ticket

Segment A contains the three tickets from section 1. Someone changes T-802 from `redis cache eviction` to `redis cache failover`, and someone else creates T-804 with the text `redis quorum loss`. Segments can't be edited, so the engine handles the update as a delete followed by an add:

1. It looks up T-802 in the index. The ticket ID is stored as a term too, and its posting points to doc 1 in segment A.
2. It marks that document as deleted. Each segment with deleted documents has a **live-docs bitmap**, which uses one bit for each document to show whether it's still live. The bitmap is stored separately. When it changes, Lucene writes a new version and leaves the rest of the segment alone.
3. It adds the new version of T-802 to the memory buffer. T-804 goes into the same buffer.
4. At the next refresh (section 12), the buffer becomes segment B. New searches see the delete and the new version together. Searches that are already running continue to use the old bitmap and segment A, so they see the old version of T-802.

The left side of this figure shows both segments after the refresh:

![Segment A has T-801 at doc 0, the deleted version of T-802 at doc 1 and T-803 at doc 2. Segment B has the new T-802 at doc 0 and T-804 at doc 1. After the merge, segment C has T-801 at doc 0, T-803 at doc 1, T-802 at doc 2 and T-804 at doc 3. Its redis list is 0, 2 and 3.](assets/inverted-index/11-segments.svg)

A search for `redis` finds docs 0 and 1 in both segments. Doc 1 in segment A is deleted, so the engine skips it and returns T-801, T-802 and T-804. The deleted document and its posting still take up space. It's also still included in the document counts used to calculate IDF.

### Merging segments

Segments add up over time, so a background process **merges** some of them into a new one. The right side of the figure shows segments A and B merged into segment C:

1. The merge skips deleted documents and assigns new doc IDs to the rest. In segment A, doc 0 stays doc 0 and doc 2 becomes doc 1. In segment B, docs 0 and 1 become docs 2 and 3.
2. It reads the posting lists for each term in both segments, removes deleted documents, and changes the remaining doc IDs. For `redis`, `[0, 1]` in A becomes `[0]`, and `[0, 1]` in B becomes `[2, 3]`. The merged list is `[0, 2, 3]`. All of segment A's new IDs come before segment B's, so the list is already sorted.
3. It writes segment C. New searches use C instead of A and B. The old files can be deleted once no search or saved commit needs them. Section 12 explains commits.

T-803 was doc 2 before the merge and is now doc 1. Doc IDs can change like this whenever segments merge, so applications can't rely on them.

A document can go through several merges, and each one reads and writes its data again. Merging too little makes searches slow because there are many segments to check. Merging too much uses disk bandwidth that searches and new writes need. Lucene's default `TieredMergePolicy` usually merges segments of similar sizes. It limits how many can build up, and regular merges normally create segments of up to 5 GB.

> [!NOTE]
> [LSM trees](../04-storage/04-lsm-trees.md) also write files that never change and combine them in the background. In an LSM tree, several files can contain versions of the same key, so a read has to find the newest version it's allowed to see. In a search index, the old version is marked as deleted, so only one version is live. A text search still has to check every segment, because a matching document could be in any of them.

### When to use force-merge

**Force-merge** reduces an index to a chosen number of segments, often just one. It can speed up searches on an index that won't receive any more writes, such as last month's logs.

> [!WARNING]
> Don't force-merge an index that still receives writes. This can create segments larger than 5 GB, and [Elasticsearch's guide](https://www.elastic.co/guide/en/elasticsearch/reference/8.17/indices-forcemerge.html) says regular merges don't include them. As their documents are updated or deleted, the old versions take up more space and slow down searches. [Current Lucene code](https://github.com/apache/lucene/blob/main/lucene/core/src/java/org/apache/lucene/index/TieredMergePolicy.java) does allow these segments to be merged again, but by default only when deleted documents make up more than 20% of both the segment and the whole index.

The memory buffer raises two questions: what happens to its documents if the machine crashes, and when can searches find them?

## 12. From write request to commit

A new ticket must be protected from crashes, visible to searches, and saved in the main index files. These happen at different times. This section uses Elasticsearch's names and default settings:

![A timeline with an index request, a translog fsync and acknowledgement, a refresh about 1 second later and a commit. The ticket can survive a crash after the fsync. Searches can find it after the refresh. Its segment is fsynced at the commit.](assets/inverted-index/12-write-lifecycle.svg)

### Protecting the write

When Elasticsearch receives a ticket, it adds the document to the memory buffer. It also writes the request to a log called the **translog**. It then uses `fsync` to make sure the log is on disk. By default, it does this on the primary shard and every allocated replica before it confirms the write. A **shard** is one part of the index, and a **replica** is another copy of that shard on a different machine. Section 13 covers both.

If one of these machines crashes before the next commit, it loads its last commit when it restarts and replays the later translog entries. [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) explains how this works.

### Making the document searchable

A **refresh** turns the memory buffer into a new segment and makes it visible to searches. The new files may exist only in the page cache at this point, so refreshing doesn't have to wait for an `fsync`. The default `refresh_interval` is 1 second. If you haven't set it yourself, Elasticsearch stops background refreshes for a shard that hasn't been searched for 30 seconds. The next search starts a refresh and waits for it to finish.

If a machine crashes after the refresh but before a commit, the new segment may be lost even though searches could already find it. The translog still has the request, so Elasticsearch can rebuild the document after it restarts. **Near real time** refers to the short wait between a confirmed write and the refresh that makes it searchable.

### Saving the segments to disk

A **commit** uses `fsync` on the segment files, then records which segments belong to the index. After a restart, Elasticsearch can use this commit without replaying the translog entries it covers. It can then delete the entries it no longer needs. In Elasticsearch, a **flush** commits the index and starts a new translog file. It does this automatically, for example when the translog gets too large. The main costs are writing to disk and waiting for `fsync`, so it happens much less often than a refresh.

### Finding a document you just saved

Suppose an agent saves T-804 and immediately searches for `quorum`. The write is protected, but the search may not find it until the next refresh. There are several ways to handle this:

- If the next page needs only T-804, get it by ID. By default, Elasticsearch's GET by ID returns the latest version even if it hasn't been refreshed. This doesn't make the document appear in search results.
- If the page needs to search, send the write with `refresh=wait_for`. Elasticsearch won't reply until a refresh makes the write visible. With the default refresh interval, this adds up to about a second to the request. If too many requests are already waiting, Elasticsearch refreshes immediately.
- Avoid using `refresh=true` for every write. It refreshes the affected shards immediately, which creates many small segments that have to be searched and merged.

These options work when the application writes directly to Elasticsearch. Section 14 covers applications that write to a database first.

### Choosing refresh and durability settings

| Setting | Benefit | Cost |
|---|---|---|
| Longer `refresh_interval` | Fewer small segments and merges, and often faster indexing | New documents take longer to appear in search. |
| Shorter `refresh_interval` | New documents appear sooner | More small segments, and more work for searches and merges |
| `translog.durability: async` | Writes don't wait for `fsync`, so more can be processed | A crash can lose confirmed writes. By default, the translog is synced every 5 seconds. |

For a large import, you can turn off automatic refreshes with `refresh_interval: -1`. Turn them back on and refresh the index when the import is done. Use `async` only if you can send any lost writes again from the source.

> [!NOTE]
> Another option is to search new documents while they're still being added to memory. [Earlybird](https://cs.uwaterloo.ca/~jimmylin/publications/Busch_etal_ICDE2012.pdf), Twitter's real-time search engine, used this method to make tweets searchable within 10 seconds. One thread added postings while others read them, and searches checked the newest postings first. Memory barriers made sure readers saw the new data in the right order.

One machine can now add and search documents. The next step is to split an index that's too large for one machine.

## 13. Searching across shards

A large index is divided into **shards**. Each one holds some of the documents and everything needed to search them, so it's a complete index with its own segments. Each shard has a main copy, called the **primary**, and can have extra copies called **replicas** on other machines. Replicas can also answer searches, and they keep the data available if a machine fails. Merges combine only segments from the same copy of a shard.

### Choosing the number of shards

The shard count depends on the size of the whole index, which includes more than posting lists. Suppose a test shows these sizes for the 100 million tickets:

```text
term dictionary, postings and positions (section 6)      35 GB
compressed stored fields, including the ticket text      50 GB
doc values and BKD trees                                 15 GB
                                                 total  100 GB
```

Elasticsearch [recommends](https://www.elastic.co/guide/en/elasticsearch/reference/8.17/size-your-shards.html) 10 GB to 50 GB per shard, and fewer than 200 million documents. At about 25 GB per shard, 100 GB needs 4 primary shards, each with 25 million tickets. With one replica of each, there are 8 shard copies using 200 GB in total. Leave free space too, because a merge has to write its new segment before the old ones can be deleted.

Elasticsearch doesn't let you change the number of primary shards in an existing index. To use a different number, you create a new index by splitting or reindexing the old one. If the data will double before your next planned rebuild, plan for 200 GB and start with 8 primary shards. Shards that are too large take a long time to move or recover. Using too many small ones means each search has to check more of them. Before choosing a number, test real searches on shards of the size you expect.

### Assigning documents to shards

Search engines usually assign each whole document to one shard, often using a hash of its ID. Adding or updating T-804 changes only that shard and its replicas, but a normal search has to check every shard because any of them could contain a match.

Documents can also be assigned by customer. A search for Acme's tickets would then check only Acme's shard, but a large customer could overload theirs. [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) explains how to handle these **hot shards**.

Another approach is to divide the index by term, so that each shard holds the full posting lists for some of the terms. A one-word search would then check only one shard. But adding a ticket with 100 different words could update many shards, and a search for two words may have to send a long posting list from one machine to another. That's why most search engines assign documents to shards instead.

### Finding and fetching the results

The machine that receives the search is the **coordinator**. It sends the search to one copy of each shard, then combines the results. This is called **scatter-gather**. The figure uses the top 3:

![The coordinator sends the query to four shards, which each return the doc IDs and scores of their top 3. It combines the 12 results and chooses 9.3 from shard 1, 8.1 from shard 0 and 7.7 from shard 2. It then fetches those three documents.](assets/inverted-index/13-scatter-gather.svg)

There are two main phases:

1. In the **query phase**, each shard returns the doc IDs and scores of its 3 best results. The coordinator combines these 12 results and keeps the overall top 3. The shards don't return the ticket text yet.
2. In the **fetch phase**, the coordinator asks shards 0, 1 and 2 for their chosen documents. Each request goes to the copy that returned the result in the first phase, and uses the same view of that index. This matters because the doc IDs belong to that view. Shard 3 has nothing to fetch.

If all the scores can be compared fairly, this always finds the correct top 3. Suppose a ticket isn't in its own shard's top 3. At least three tickets on that shard rank above it, so it can't be in the overall top 3 either.

Each search waits for the slowest shard it needs. Suppose each shard is slow for 1% of searches, independently of the others. At least one will be slow for about 4% of searches across 4 shards, 18% across 20 shards, and 63% across 100 shards. The coordinator can try to avoid slow copies. Some systems also send a second request to another copy if the first one takes too long. This is called a **hedged request**, and it adds load. If a shard can't respond, the system can return an error or the results from the other shards. If it returns partial results, the response should say so.

### Why scores can differ between shards

Scores are comparable only if every shard calculates them in the same way. By default, each Elasticsearch shard calculates IDF from its own documents. Suppose each of the four shards has 25 million tickets, but the 200,000 tickets that contain `failover` aren't spread evenly. Shard 0 has 80,000, shard 1 has 20,000, and the other two have 50,000 each. This can happen when tickets are assigned by customer.

Compare two tickets that mention `failover` once. X has 110 words and is on shard 0. Y has 170 words and is on shard 1. The average length on both shards is 170 words:

| Ticket | Score with its shard's IDF | Score with the IDF for all four shards |
|---|---:|---:|
| X, shard 0 | 5.74 × 1.169 = 6.71 | 6.21 × 1.169 = **7.26** |
| Y, shard 1 | 7.13 × 1.000 = **7.13** | 6.21 × 1.000 = 6.21 |

X is shorter, so it should rank higher. With separate IDFs, Y ranks higher because `failover` is rarer on shard 1. When shards have many documents spread evenly, their IDFs are usually close. A small index is more likely to have this problem, and using a single shard often avoids it.

To use the same values everywhere, the engine can add a step before the search to collect term and document counts from each shard. The shards then use the combined totals when they score the results. Elasticsearch calls this `dfs_query_then_fetch`. It adds a round trip, which can be expensive for queries with many terms.

Copies of the same shard can also give different scores. They may merge at different times, and deleted documents still count toward IDF until a merge removes them. If you run the same search twice, two different copies may answer it and put the results in a different order. In Elasticsearch, you can set `preference` to the user's session ID so that repeated searches normally use the same copies. Copies may also refresh at different times, so a new ticket could be missing from one copy for a short time. Using the same copy helps keep results consistent, but it doesn't guarantee that the user will see their latest write ([Elasticsearch's guide to consistent scoring](https://www.elastic.co/guide/en/elasticsearch/reference/8.17/consistent-scoring.html)).

### Getting later pages of results

Page 1,000 at 10 results per page covers results 9,991 to 10,000. All 10,000 best results could be on the same shard, so each shard has to return its top 10,000. With four shards, the coordinator combines up to 40,000 results but shows only 10. Elasticsearch calls this paging with `from` and `size`, and by default it doesn't allow their sum to go above 10,000.

With `search_after`, each request includes the sort values from the last result on the previous page. Each shard returns only the next 10 results after that point. The sort must include a unique value to break ties, or the search could miss or repeat results. New tickets and merges can also affect the order between pages. A **point in time** lets every page use the same view of the index, but Elasticsearch has to keep its older files until that view is closed. This works well for a "next page" button. It can't jump straight to page 1,000 ([Elasticsearch pagination](https://www.elastic.co/guide/en/elasticsearch/reference/8.17/paginate-search-results.html)).

### Counting categories across shards

Top results can be combined exactly, but counts for the top categories may not be. Suppose each of these two shards returns only its largest category:

```text
shard 0   billing 60   login 50     returns billing 60
shard 1   network 58   login 55     returns network 58
```

The coordinator chooses `billing` with 60 tickets, but `login` has 105 in total. Neither shard returned it because it was second on both. Elasticsearch reduces this risk by asking each shard for `size × 1.5 + 10` categories by default, where `size` is the number to show. Asking for more makes the counts more accurate but also takes more work. If there are more categories than the shards return, the counts may still be approximate ([terms aggregation](https://www.elastic.co/guide/en/elasticsearch/reference/8.17/search-aggregations-bucket-terms-aggregation.html)).

### One search from start to finish

Suppose an Acme agent runs an OR search for `redis failover` and wants the top 10 open tickets:

1. The coordinator sends the search to one copy of each shard. The copy analyzes the text to get the terms `redis` and `failover`.
2. For each segment, the copy looks up both terms and the filters for Acme and open tickets.
3. It moves through the posting lists in doc ID order. It skips deleted documents, documents that don't pass the filters, and any that can't score high enough. Each remaining match gets a BM25 score. One top-10 heap is shared by all of that copy's segments.
4. Each shard returns the doc IDs and scores of its top 10. The coordinator combines up to 40 results and keeps the best 10.
5. It fetches the ticket ID, title and other details for those 10 from the shard copies that returned them.

The search is only as up to date as the index. Next, you need a reliable way to send changes from the database to the index.

## 14. Keeping the index up to date

The tickets are stored in a database, and the search index is a copy. Changes reach the database before they appear in search, so decide how long each kind of change can take:

| Delay | What users see until the index is updated |
|---|---|
| **Add lag** | A new ticket is missing. |
| **Update lag** | Old text affects which searches find the ticket and how it ranks. |
| **Delete lag** | A deleted ticket still appears. |
| **Permission lag** | Someone may be unable to find a ticket they now have access to. Someone who lost access may still see it. |

Deleted tickets and removed access usually need to be updated fastest. If a new ticket is briefly missing, it's often just inconvenient. Showing someone a ticket they no longer have access to is a security problem.

Measure the time from when a change is committed in the database to when a search can find it. One way is to update a test ticket regularly and time how long the change takes to appear. Also track the age of the oldest change that hasn't been indexed. The number waiting doesn't tell you how long they've been waiting. A thousand changes might clear in a second, while one stuck change could wait for hours.

### Recording every database change

Suppose the application updates the database and then updates the search index. If it crashes between those steps, the index never gets the change. Updating the index first has a different problem: if the database write fails, search shows a change that doesn't exist. This is called the **dual-write problem**. Retrying doesn't fix it if the process crashes before it can retry.

A safer approach is to save the change in the database first, along with a lasting record that the index needs to be updated. A separate service, the **indexer**, uses those records to update the index. There are two common ways to create them:

- **Transactional outbox:** the same database transaction updates the ticket and adds a row to an outbox table. Either both are saved, or neither is. Another process sends the outbox rows to the indexer.
- **Change data capture (CDC):** a service reads committed changes from the database's replication log and sends them to the indexer.

If the indexer stops, changes wait in the outbox or the log. After a restart, it picks up from its last saved position. It should save a new position only after the index has accepted every change up to that point. If it crashes after updating the index but before saving its position, it will receive some changes again. The index must be able to handle duplicates. [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) covers outbox and CDC failures in more detail.

### Handling duplicate and out-of-order changes

Changes may also arrive in the wrong order. Suppose T-802 is updated to version 7 and then to version 8, but the request for version 7 is delayed:

```text
version 8 arrives   the index saves version 8
version 7 arrives   without a version check, version 7 replaces it
```

To prevent this, the database increases the ticket's version every time it changes, including when it's deleted. The indexer sends this number with each change. With `version_type=external`, Elasticsearch accepts a write only if its version is higher than the one already stored. In this example, it rejects version 7. It also rejects version 8 if it arrives again. Both errors are version conflicts. The indexer can treat them as successful because the index already has the same version or a newer one. It should still retry other errors. Each change must contain the whole ticket. If it contained only some fields, skipping an older change could lose data.

Deletes need more care. Suppose T-802 is deleted at version 9, and a delayed write for version 8 arrives later. After Elasticsearch deletes a document, it keeps the version number for only 60 seconds by default (`index.gc_deletes`). If version 8 arrives after that, Elasticsearch may no longer know about version 9, and the deleted ticket could come back.

There are two main ways to prevent this:

- Process all changes for the same ticket in order. For example, use the ticket ID to send them all to the same partition. Retries must finish before any later change for that ticket. The indexer also needs to make sure a delayed request, or an old worker, can't write after a newer delete.
- Instead of removing the document, replace it with a hidden record that has version 9 and no ticket text. This record is called a **tombstone**, and every search must filter it out. Keep it for as long as an older change could still be retried or replayed.

### Showing users their latest change

Even when the indexer is working normally, someone who just saved a ticket may not see it in their next search. There are two common options:

- Show the saved ticket directly from the database. This works well if the page needs only that ticket. Adding it to search results is harder, because the page has to check whether it matches the filters and where it should rank.
- Return a position from the change log that includes the update, and send it with the next search. Wait until the index has made all changes up to that position searchable. Set a time limit and decide what to show if it runs out. Each search must also use index copies that have reached that position. This takes more work and can slow down searches, but it supports searches that need to include the update.

Setting `refresh=wait_for` on the indexer's requests isn't enough. It makes the indexer wait, but the application has already finished its database write and moved on.

### Checking permissions

Search results can contain old permissions. If someone must never see a ticket after losing access, check the database before showing each result. If the top 10 includes two tickets they can't access, get more results to fill the page.

Filtering by permission in the index is still useful. It avoids fetching many results that would have to be removed. But result counts, facets and highlights also come from the index, so they can reveal information about tickets the user can no longer access. A final check on each result doesn't hide those details. If even that isn't allowed, don't show them, or calculate them using current permissions.

### Rebuilding the index

You may need to rebuild the index to change the analyzer or the number of shards, or to fix damaged data. Tickets can change while the database is being copied, and the new index must include those changes. If it doesn't, some will be missing when users switch to it. The steps are:

1. Save a starting position. Create the new index and record the current position, 500, in the change log. Keep all later changes until the rebuild is finished. Continue updating the old index so it can still be used for searches.
2. Scan the database. After saving the position, read every ticket and add it to the new index with its version. Use the main database, or a replica that has already reached position 500. Wait until every write has succeeded and no scan request can be retried.
3. Replay the changes. Apply each change after position 500 to the new index in order, using version checks. Keep going until it catches up, then continue updating both indexes.
4. Compare the indexes. Check ticket IDs and versions, and compare the results of some real searches. If the analyzer changed, the results may differ even when the tickets match.
5. Switch to the new index. Searches use an **alias**, a name that points to an index. Move the alias from the old index to the new one in a single operation. Keep updating the old index until you're sure you won't need to switch back, then delete it.

This example shows why the replay must start at the saved position:

![Position 500 is saved before the scan. The scan reads T-801 version 5, and then T-801 is deleted at position 520. T-802 is updated to version 8 at position 530, before the scan reads it. T-900 is created at position 540 and isn't part of the scan. The replay deletes T-801, skips T-802 version 8 and adds T-900.](assets/inverted-index/13a-rebuild.svg)

The scan reads T-801 before it's deleted at position 520, so the replay deletes it from the new index. T-802 is updated at 530 before the scan reads it. The scan already has version 8, so the replay skips that change. The scan stops at the highest ticket ID that existed when it started. T-900 is created at 540, so the scan doesn't read it, but the replay adds it. The new index ends up with the correct tickets.

The replay starts only after every scan write is finished. Otherwise, a delayed write could add T-801 version 5 after it was deleted.

The change log must list changes in the order they were committed, and a CDC log can do this. The highest ID in an outbox table isn't a safe starting position. Suppose one transaction updates T-850 and gets outbox ID 499, but hasn't committed yet. Another transaction gets ID 500 and commits first. If you save position 500, the scan can read T-850 before the first transaction commits. The replay starts after 500, so it misses the update. An indexer that reads outbox rows in ID order and remembers only the highest ID can miss changes in the same way.

### Repairing missing changes

To repair part of the index, replay the changes from a position before the problem started. If that part of the log has been deleted, scan the database and compare its ticket IDs and versions with the index. You can check a range of ticket IDs at a time.

Check in both directions:

- Find tickets that are missing from the index or have an older version there, and add or update them.
- Find tickets in the index that are no longer in the database, and delete them or save a tombstone. Either way, use the version of the delete. Keep that version in the database even after the ticket's row is removed, because a lower one could let a delayed update bring the ticket back.

A ticket may change while you're comparing it, so read its current database version again before making a repair. Use the same version rules for repairs as for normal updates. Don't rely only on scanning rows by `updated_at`. If a row has been permanently deleted, it won't appear in the scan. The scan can also miss a transaction that uses an earlier time but commits later.

Once the index is up to date, searches can still miss tickets that use different words for the same idea.

## 15. Combining keyword and vector search

A search for `heart attack` doesn't match a page that says only `myocardial infarction`. They mean the same thing but don't share any terms. This is called **vocabulary mismatch**. Adding synonyms can help with known phrases, but they can't cover every way to say something.

### Searching by meaning

An **embedding model** turns text into a list of numbers called a **vector**. It's trained so that texts with similar meanings have vectors that are close together. The system creates a vector for each ticket before any searches happen. For each search, it creates a vector from the query and looks for the closest ticket vectors. This is called **dense retrieval**.

Dense retrieval can match different wording, and models trained on several languages can match text across those languages. It's often less reliable than keyword search for exact IDs, rare names and code. A match is also harder to explain, because you can't point to the word that caused it. The quality depends on how well the model understands your type of text. If you change the model, you usually have to create every vector again.

Comparing the query with every ticket takes longer as the number of tickets grows. Most large systems use **approximate nearest neighbor (ANN)** search instead. It's faster, but may miss some of the closest vectors. **Recall** is the share of the true closest results that a search finds.

**HNSW** (hierarchical navigable small world) is a common ANN method. It builds a graph that links each vector to others nearby. The bottom layer contains every vector, and each layer above it has fewer. A search starts at the top and moves to closer vectors until it can't find a closer one. It then moves down a layer and starts from there. On the bottom layer, it keeps a list of the best candidates and checks their neighbors. Keeping more candidates usually improves recall but makes the search slower. More links between vectors can also improve recall, but they take more memory and make the graph slower to build. [Vector Search Internals](../../ai/ai-foundations/vector-search-internals.md) covers this in more detail.

Vectors can take up much more space than the inverted index. For 100 million tickets, with 768 numbers for each vector:

```text
4 bytes per number   100 million × 768 × 4 = 307 GB
1 byte per number    100 million × 768     =  77 GB
graph links          100 million × 32 × 4  =  13 GB
```

The graph estimate allows 32 bottom-layer links per vector, at 4 bytes each before compression. Section 6 estimated 35 GB for postings, positions and the term dictionary. Storing each number in 1 byte instead of 4 is a form of **quantization**. It uses less memory but can reduce recall. Some systems use the smaller vectors to find candidates, then rerank them using the full vectors. They can keep the full vectors on disk.

### Filtering vector searches

Filters such as `tenant_id = acme` also apply to vector searches. There are three main ways to use them:

| Method | How it works | Tradeoff |
|---|---|---|
| Exact search | Find the documents that pass the filter, then compare the query with all their vectors. | Finds the true closest matches, but takes longer when many documents pass. |
| Filter after the search | Find the closest vectors, then remove those that don't pass the filter. | It may return fewer than `k` results, even when more documents pass. |
| Filter during the search | Move through the graph, but return only vectors that pass the filter. | A strict filter can make the search check many vectors before it finds enough that pass. |

If Acme has 20,000 tickets, an exact search needs about 15 million multiplications (20,000 × 768). A very strict filter may therefore be the easy case. If 1 million tickets pass, it needs about 768 million. Yet they're still only 1% of the tickets, so the graph search may have to check many that don't pass. The best choice depends on how many tickets pass and how close they are to the query.

Lucene chooses for each segment. It uses exact search if few enough documents pass the filter. Otherwise, it searches the graph and applies the filter during the search. If it would check more vectors than there are documents that pass, it [switches to exact search](https://github.com/apache/lucene/blob/main/lucene/core/src/java/org/apache/lucene/search/AbstractKnnVectorQuery.java). Test recall and response time with strict, moderate and broad filters, because the strictest isn't always the slowest.

### Learned sparse search

**SPLADE** uses a model to choose terms for each document and give each one a weight. It can add related terms that aren't in the text. For example, it might add `vehicle` to a document about cars. A search adds up the matching terms' weights, often after a model chooses terms and weights for the query too.

This is called **learned sparse search**. The terms and weights can be stored in an inverted index, so the engine can also use compressed lists, skipping and score limits. Each document usually has more terms, which makes its posting lists larger and can make searches slower. Creating the terms also means running a model on every document, and often on each query.

### Combining the results

**Hybrid search** combines keyword and vector results:

![A query goes to keyword search and vector search. Each returns its top 100 results. RRF combines the two lists, a cross-encoder scores the top 100 combined results, and the search returns the top 10.](assets/inverted-index/14-hybrid.svg)

Both searches must use the same customer and permission filters. If either leaves one out, tickets that shouldn't be shown can enter the combined list.

BM25 and vector similarity scores use different scales, so you can't add them directly. **Reciprocal rank fusion (RRF)** uses each result's position instead. For each list that contains the document, it adds `1 / (60 + rank)`, with the first result at rank 1. The [original paper](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf) used 60 as the constant. For example:

| Document | Keyword rank | Vector rank | RRF score |
|---|---:|---:|---:|
| A | 1 | not found | 1/61 = 0.0164 |
| B | 3 | 3 | 1/63 + 1/63 = 0.0317 |

B comes first because both searches found it. Another option is to change the scores to use a common scale, then combine them using weights. This uses the differences between scores, which RRF ignores. Choose and test the weights using searches with known good results.

A **cross-encoder** is a model that reads the query and one document together, then gives the pair a score. It's often better at ranking than comparing separate vectors, but it has to run for each pair. Running it on 100 million tickets would be too slow, so it reranks only the best results, such as the top 100. It can't bring back a ticket that neither search found.

### Deciding when to add vector search

Keyword search may be enough if people usually look for IDs, error codes or exact phrases. If they often describe the same problem in different words, test vector search on real queries where people have already marked the relevant tickets. Measure:

- **Recall@100** for the first searches: the share of relevant tickets that appear in the top 100. The cross-encoder can't improve a result that isn't in this list.
- **nDCG@10** for the final list. This score is higher when the most relevant tickets are near the top of the first 10.
- Response time and cost, including the cost of creating new vectors when the model changes.

Compare keyword, vector and hybrid search on the same queries. Check the results for IDs, names, paraphrases and filtered searches separately, because an average can hide a problem with one type. Add vector search only if the improvement is worth the extra cost.

## 16. Incidents

Try to explain each problem before opening the answer.

### The same search returns results in a different order

A user repeats a search, and the same tickets come back in a different order. The order depends on which shard copy answers.

<details><summary>What to check and how to fix it</summary><p>Run the search several times against each copy, and compare their deleted document counts. If each copy always gives its own order, the copies probably calculate different IDFs because they've merged different deleted documents (section 13). Also check that they've all refreshed the same changes, and that tied results are sorted by a unique value.</p><p>Set <code>preference</code> to the user's session ID so their searches normally use the same copies. This gives each user a steadier order, but the copies can still score differently. If the problem is a small index spread across too many shards, use fewer. <code>dfs_query_then_fetch</code> can make scores comparable between shards, but it doesn't make sure every search uses the same copies.</p></details>

### A saved ticket doesn't appear in search

The database has the ticket, but a search for its title can't find it.

<details><summary>What to check and how to fix it</summary><p>Follow the ticket through each step:</p><ol><li>Check that its change reached the outbox or CDC log, and that the indexer processed it. If the change is missing, look for a dual write. If it's waiting, check for a delay or a change that keeps failing.</li><li>Get the ticket from the index by ID. If it isn't there, or its version is too old, look for a rejected write or a rebuild that missed the change (section 14).</li><li>If GET by ID finds the latest version but search doesn't, check the refresh settings (section 12). If refresh is working, check the search filters and compare the terms created from the title and the query (section 3).</li></ol><p>Fix the cause before you reindex the ticket, or the same thing can happen to other tickets. Then compare the database and index for other missing changes.</p></details>

### Searches get slower over several days

Traffic hasn't changed, but searches are slower and each shard has more segments. Merges can't keep up.

<details><summary>What to check and how to fix it</summary><p>Every search checks every segment, so more segments mean more work (section 11). Check how often the index refreshes, how many requests use <code>refresh=true</code>, the write rate, and how busy the disks and merges are. Remove refreshes you don't need, or increase the refresh interval if new tickets can take longer to appear. If there are still too many segments, the merges need more disk capacity. Allowing merges to use more of a disk that's already busy can make searches slower.</p></details>

### Disk use grows but the number of tickets doesn't

Tickets are updated often. The number of live tickets stays the same, but the index keeps getting larger.

<details><summary>What to check and how to fix it</summary><p>Each update leaves the old version in a segment until a merge removes it. Check the size and deleted document count of each segment. Also check whether an older point in time or a long-running search is keeping old files.</p><p>If an index that still receives writes was force-merged, its largest segments may not be merged again until enough documents are deleted (section 11). If you need the space sooner, rebuild the index, and make sure there's enough disk space for both copies while you do. Use normal merges for indexes that still receive writes.</p></details>

### A deleted ticket appears again

Search stops showing a deleted ticket, but an hour later it's back. The database still shows it as deleted.

<details><summary>What to check and how to fix it</summary><p>Compare the ticket's versions in the database, change log and index. Also look for an old write that arrived after the delete, perhaps from a retry, an old worker or a rebuild. Elasticsearch may no longer have the deleted version, so it can accept the old write (section 14).</p><p>Remove the ticket from search and find the old write. To stop this happening again, process each ticket's changes in order and make sure delayed requests and old workers can't write after a newer delete. If you can't guarantee that, keep a tombstone for as long as an old write could arrive. Then check for other deleted tickets that are still in the index.</p></details>

### Some updates are missing after a rebuild

The new index has the right number of tickets, but some have old text. Those tickets changed while the database was being scanned.

<details><summary>What to check and how to fix it</summary><p>Check when the starting position was saved and which position the replay used. If the position was saved after the scan started, the replay may have missed changes to rows that had already been read. Also check for scan writes that finished after the replay started, and for outbox IDs used as positions. A row with a lower ID can be committed later. Section 14 covers each case.</p><p>Switch the alias back to the old index if it still receives every update. Save a new position, then scan the database and replay the changes from that position. Compare ticket IDs and versions before switching again. Matching counts can't show that some tickets have old text.</p></details>

### An exact phrase is slower than a common word

A search for a phrase that appears in only 12 tickets is slower than a search for one of its words, which appears in millions.

<details><summary>What to check and how to fix it</summary><p>Use Elasticsearch's Profile API to see where the time goes. If both words are common, the engine may check millions of tickets that contain them, even though only 12 have them next to each other. It has to read positions to find out (section 9). A search for one common word can use score limits to skip much of its list (section 8).</p><p>Add filters if users need only some of the tickets. If the same two-word phrases are searched often, test shingles. They make phrase searches faster, but they also make the index larger. If the field uses <code>match_only_text</code>, checking the original text may be what's slow.</p></details>

### Adding a filter makes vector search miss good results

Without a filter, vector search finds good matches. With one, it returns fewer results and misses relevant tickets.

<details><summary>What to check and how to fix it</summary><p>First, check whether the filter is applied after the vector search. If it is, good matches that pass the filter may never have been in the list. Apply it during the search instead. Then compare the filtered results with an exact search over the same tickets to measure recall. If the filter is already applied correctly, try keeping more candidates during the graph search. If few enough tickets pass, use exact search. Test filters that let through small, medium and large shares of the tickets (section 15).</p></details>

## 17. Design limits

- Use the database to make changes and confirm important values. The index may have older versions.
- BM25 compares words and doesn't know whether a result helped the user. To judge a ranking change, use real searches where people have already marked the relevant results.
- A search can succeed even when tickets are missing from the index, so error rates won't show the problem. Monitor the delays in section 14, and compare the index with the database regularly.
- Losing the index doesn't lose any tickets, but searches may be unavailable while it's rebuilt. Practice a rebuild so you know that it works and how long it takes. You can also restore a snapshot, then replay every change made since it was taken.

## 18. Interview use

When you're asked to design search, start by finding out what people search for, which filters they use, how much data there is, and how quickly changes must appear. Then explain one search and one update, from start to finish. Use the workload to decide which of these topics to cover in detail.

| Question | Good answer | What to add for a staff-level answer |
|---|---|---|
| Why keep posting lists sorted? | Two lists can be combined in one pass. | Sorted lists also allow gap compression, skipping, and scoring one document at a time. A hash set can do a fast AND too, but it takes more space and can't skip ahead in order. |
| How do you find one term among 100 million? | Use a sorted term dictionary with a small index. | Follow the prefixes in Lucene's term index, load one block, and find the rest of the term. Autocomplete uses its own data because it suggests popular searches. |
| How do you run `a AND b` if `a` is rare and `b` is common? | Start with the shorter list. | Use `advance` to skip blocks in the longer list. Skipping helps most when the short list has far fewer IDs than the long one has blocks. |
| How do you find the top 10 for `a OR b` without scoring every match? | Keep the best results in a heap. | Skip documents whose highest possible score can't beat θ. Block limits help skip more. The top 10 is exact, but the total count may not be. |
| Why use BM25 instead of raw term counts? | It gives rare words more weight and adjusts for document length. | It also limits how much repeated words add. Each shard may use a different IDF, so test search quality on real queries. |
| What happens when a document is updated? | The old version is deleted and a new one is added. | The old one is marked as deleted, and the new one goes into a new segment. A merge removes the old one later and can change doc IDs. |
| What does "near real time" mean? | A new document appears after a short delay. | The translog protects the write, a refresh makes it searchable, and a commit saves its segment. If a separate indexer is used, its delay counts too. |
| How does search work across shards? | Combine the best results from each shard. | Return doc IDs and scores first, then fetch the documents. Explain slow shards, deep pages, different IDFs, and why category counts may be approximate. |
| How do you keep the database and index in sync? | Use an outbox or CDC. | Include versions, duplicates, changes that arrive out of order, and what happens if an old write arrives after a delete. Measure the delay, and compare both systems. |
| How do you rebuild without downtime? | Build a new index and switch the alias. | Save a commit-ordered position before the scan. Finish the scan writes, replay changes from that position, compare the indexes, and keep updating the old one in case you need to switch back. |
| When would you add vector search? | When keyword search misses different wording. | Test it on real searches with known good results. Include the cost of memory, filters and creating vectors again. Keep keyword search for exact IDs and rare names. |

For practice, try [Search Autocomplete](../10-problems/06-search-autocomplete.md). It suggests what someone may want to search for, so explain why a document search index isn't enough.

## 19. Quick reference

![A summary of the whole system. Writes go through the analyzer, memory buffer and translog, refresh, segments and merges. Each segment has a term dictionary, posting lists and data used for filtering, sorting and showing results. Searches look up terms, then filter, skip and score documents before returning the top results. The coordinator combines results from the shards. The indexer uses the database's change log to keep the index up to date.](assets/inverted-index/15-one-page-map.svg)

| Topic | What to remember |
|---|---|
| Index | Each term has a sorted list of doc IDs. Doc IDs belong to a segment and can change, so applications store ticket IDs. |
| Text | Documents and queries must produce matching terms. Changing an analyzer doesn't change existing terms. |
| BM25 | Rare terms count more, repeated words add less each time, and document length affects the score. One term adds less than `(k1 + 1) × IDF`. |
| Finding terms | Lucene follows a block prefix, loads the block, finds the term and gets its posting list. |
| Compression | Gaps are stored in blocks, each with its own bit width. For `redis`, this uses about 1 byte per doc ID instead of 4. |
| Skipping | `advance(d)` uses the last doc ID in each block to choose which one to decode. It can save a lot when the shorter list is much smaller. |
| Top results | The engine skips documents that can't beat θ, the lowest score in the full heap. Impacts let each block's score limit use current statistics. |
| Phrases | First find documents that contain all the words, then compare their positions. |
| Filters | Apply filters before adding a result to the heap. Lucene decides which filters to cache. |
| Segments | Updates mark the old version as deleted and add a new one. Merges remove deleted documents and can change doc IDs. Don't force-merge an index that still receives writes. |
| Writes | With Elasticsearch's default settings, a write is protected when it's confirmed and becomes searchable after a refresh. A commit saves its segment. |
| Shards | Each shard finds its own top results, and the coordinator combines them. A shard may calculate IDF from its own documents. Category counts can be approximate. |
| Updates | Use an outbox or CDC, along with ticket versions. After a delete, keep a tombstone or process each ticket's changes in order and block old writes. |
| Rebuilds | Save the position, scan, finish the scan writes, replay, compare, and switch the alias. Keep updating the old index until you won't need it. |
| Vector search | It can find similar meanings, but it needs more memory and is harder to filter. RRF combines results using their ranks. A cross-encoder reranks only the best results. |

## 20. Check yourself

Try each question before opening the answer.

<details><summary>1. <code>raft</code> is in 1,000 documents and <code>database</code> is in 1 million. With 128 postings per block, up to how many <code>database</code> blocks does <code>raft AND database</code> decode? How would this change if <code>raft</code> were in 500,000 documents?</summary><p>The <code>database</code> list has 7,813 blocks (1,000,000 ÷ 128, rounded up). With 1,000 <code>raft</code> IDs, the search decodes at most 1,000 blocks, or about 13%. With 500,000 IDs, there would be about 64 lookups for each block. If the IDs are spread evenly, the search would decode almost every block.</p></details>

<details><summary>2. In a search for <code>A OR B</code>, <code>A</code> can add up to 4 and <code>B</code> up to 9. If θ is 5, which documents can the engine skip? What if θ is 10?</summary><p>At 5, it can skip documents that contain only <code>A</code>. Documents with <code>B</code>, with or without <code>A</code>, might still beat 5. At 10, a document must contain both words. Together, they can add up to 13.</p></details>

<details><summary>3. Segment A has 4 documents, and doc 2 is deleted. Segment B has 3 documents, and none are deleted. <code>cache</code> is in docs 1, 2 and 3 in A, and docs 0 and 2 in B. If A comes before B in the merge, what's the new posting list?</summary><p>Docs 0, 1 and 3 in A become 0, 1 and 2. Docs 0, 1 and 2 in B become 3, 4 and 5. After doc 2 in A is removed, the <code>cache</code> list is <code>[1, 2, 3, 5]</code>.</p></details>

<details><summary>4. A search on an index with 8 shards asks for results 91 to 100. Assume each shard has at least 100 matches. How many results does each shard return, and how many does the coordinator combine? How many documents does it fetch?</summary><p>Each shard returns its top 100 doc IDs and scores, because all the results needed could be on one shard. The coordinator combines 800 results and fetches 10 documents. With <code>search_after</code>, each shard would return only the next 10 results. The coordinator would combine 80 and still fetch 10.</p></details>

<details><summary>5. A ticket is deleted at version 12. Two minutes later, a delayed write for version 11 arrives. The index uses external versions and removes deleted documents. The default <code>gc_deletes</code> setting hasn't been changed. What could go wrong, and how would you prevent it?</summary><p>Elasticsearch keeps the deleted version for only 60 seconds by default, so it may no longer know about version 12. If so, it would accept version 11, and the ticket would come back. You could keep a tombstone for as long as old writes could arrive, and make every search filter it out. Or you could process each ticket's changes in order and stop delayed requests and old workers from writing after a newer delete. Increasing <code>gc_deletes</code> helps only if the new time is longer than any possible delay.</p></details>

<details><summary>6. During a rebuild, the scan reads ticket T at version 3. The ticket is then updated to version 4. The change log's position is saved only after the scan finishes. What happens to the update in the new index? What should change?</summary><p>The new index keeps version 3. The scan read the ticket before the update, and the replay starts after it. Save the position before the scan starts, finish every scan write, and then replay all changes after that position. The replay will include version 4.</p></details>

<details><summary>7. Document P is second in the keyword results and fourth in the vector results. Document Q is first in the keyword results but isn't in the vector results. With RRF and a constant of 60, which ranks higher?</summary><p>P scores 1/62 + 1/64 = 0.0318, and Q scores 1/61 = 0.0164. P ranks higher.</p></details>

## 21. Related notes

- [Data Structures for Scale](00-overview.md) compares this index with the other data structures in this folder.
- [LSM Trees](../04-storage/04-lsm-trees.md) covers another system that writes fixed files and merges them.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) explains how logs like the translog protect writes.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) covers shard keys, hot shards and resharding.
- [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) has more on outbox, CDC and repairs.
- [Search Autocomplete](../10-problems/06-search-autocomplete.md) applies prefix lookup to a full system design.
- [Vector Search Internals](../../ai/ai-foundations/vector-search-internals.md) explains vector search in more detail.

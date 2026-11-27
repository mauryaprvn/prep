# Inverted Index

You type `redis failover` into the search box of a support site that holds 100 million tickets, about 100 GB of text. The obvious program opens every ticket and checks whether both words are inside. Reading 100 GB at a few GB per second takes tens of seconds, and the search box has to answer in tens of milliseconds, on every keystroke, for every user.

No amount of tuning closes a gap of three orders of magnitude, so the search engine never reads documents at query time. It reads a structure built in advance that goes the other way: from a word straight to the documents that contain it. That structure is the inverted index. With it, a query reads a few lists of document IDs and never opens the documents.

## 1. From words to documents

Open the index at the back of a textbook and look up "hashing". It says `42, 97, 210`. You never read the book to find those pages. Somebody read it once, wrote down every page each word appears on, and sorted the words alphabetically so you can find any one in seconds.

That page at the back of the book is an inverted index. A search engine builds the same thing, with document IDs where the book has page numbers.

![Left, three documents each list their words. Right, the same data flipped: each word lists the IDs of the documents that contain it.](assets/inverted-index/01-forward-vs-inverted.svg)

Take three tiny documents. The left side of the figure is how your application naturally stores them: each document holds its words. This is the **forward** view, document to words. To find the documents that mention `failover` in this view, you have to visit every document.

The right side flips every arrow. Each word now points at the IDs of the documents that contain it. This is the **inverted** view, word to documents, and it is where the name comes from. To find `failover` you look up one row and read `1, 3`. You never touch the documents themselves.

> [!TIP]
> Forward: document → words. Inverted: word → documents. Inverted means the arrow is flipped.

Two names you will see everywhere. The list of document IDs for one word is its **posting list**, and each entry in that list is a **posting**. The set of all words with their lists is the **term dictionary**. A **term** is a word after the engine has cleaned it up, which section 3 explains; until then, read "term" as "word".

### The index is a copy

The documents are the real data. They live in a database or document store that your product owns, and that store is the **source of truth**. The inverted index is built from those documents and holds nothing the documents do not, so it is a derived copy arranged for one question: which documents contain this word.

Three consequences follow. A copy can fall behind the original, so a document written a second ago may not be searchable yet. A copy can be thrown away and rebuilt from the source of truth, which is how you recover from bugs and change how text is processed. And nothing removes an entry from the copy on its own, so deletes need a path of their own. Section 14 comes back to all three.

The copy is not small. A full-text index typically costs 20% to 50% of the size of the text it indexes, at the low end when it stores only document IDs and at the high end when it also stores word positions for phrase search. For the 100 GB of tickets, expect 20 to 50 GB of index.

With the lookup in place, the next question is what to do with a query of more than one word.

## 2. Answering a query with sorted lists

A query of one word is one lookup. A query like `redis failover` asks for documents that contain both words, so you fetch both posting lists and keep only the IDs that appear in both. That operation is an **intersection**, written `redis AND failover`.

With a real corpus the lists are longer. Suppose `redis` appears in documents `2, 5, 8, 13, 21, 34` and `failover` in `5, 13, 40`.

![Two sorted lists drawn on a number line. IDs 5 and 13 appear in both and drop into the answer row.](assets/inverted-index/02-intersection.svg)

Every posting list is kept sorted by document ID, and that one choice makes the intersection simple. Put a pointer at the start of each list and compare the two IDs:

```text
redis    [2, 5, 8, 13, 21, 34]
failover [5, 13, 40]

2 vs 5    2 is smaller, move the redis pointer
5 vs 5    equal: emit 5, move both
8 vs 13   move redis
13 vs 13  equal: emit 13, move both
21 vs 40  move redis
34 vs 40  move redis; redis is finished, so stop
answer    [5, 13]
```

The rule is the one in the figure: when the IDs are equal, emit and move both; otherwise move the pointer that sits on the smaller ID, because that smaller ID cannot appear later in the other list. Each list is read once from left to right, so the cost is the two lengths added together. You may know this from merge sort; it is the same merge step.

A query for either word, `redis OR failover`, is the same walk that emits every ID it sees, once. That is a **union**. The two operations differ in one way that matters later. An AND can stop as soon as either list runs out and can skip parts of the long list, which section 7 exploits. An OR has to visit every ID in every list.

Why sort the lists instead of storing each as a hash set? A hash set also answers "is document 13 in this list?", but sorted order gives you three things a hash set cannot. Two sorted lists intersect in one linear pass. Neighbouring IDs in a sorted list differ by small amounts, which makes the list compress to a fraction of its size (section 6). And a sorted list can jump to "the first ID at or after 10,000,000" without reading what comes before it (section 7). Every later speed-up in this note rests on one of the three.

> [!IMPORTANT]
> Posting lists are sorted by document ID. Intersection, compression and skipping all depend on it.

The lookup only works if the word in the query and the word in the document are spelled the same way. A user who types `Redis` and a document that says `redis` should match, and so should `running` and `run`. That is the job of the analyzer.

## 3. Turning text into terms

Before a document's text goes into the index, an **analyzer** turns it into terms. The same analyzer, or one that agrees with it, runs on the query. When both sides go through the same steps, they produce the same terms, and the dictionary lookup in section 1 finds a match.

![The title "Redis Failover: Running Replicas!" is split into four tokens, lowercased, and stemmed to redis, failover, run, replica. The query "running replica" goes through the same steps and becomes run, replica.](assets/inverted-index/03-analyzer.svg)

Follow the title in the figure. Splitting on spaces and punctuation gives four **tokens**. Lowercasing makes `Redis` and `redis` the same. **Stemming** cuts a word to its root, so `running` becomes `run` and `replicas` becomes `replica`. The four outputs are the terms that go into the dictionary. The query `"running replica"` passes through the same steps and becomes `run` and `replica`, which match.

Each step changes which queries can find the document:

```text
lowercase      Redis -> redis             case-insensitive matching
punctuation    user-id -> user, id        or keep user-id whole; decides codes, logs, SKUs
stop words     drop the, a, but           smaller index, some meaning lost
stemming       running -> run             more matches, some of them wrong
synonyms       car -> automobile          more matches, longer posting lists
```

Tokenisation decides which strings your users can find. Split `C++` into `c`, or `us-east-1` into `us`, `east` and `1`, and the engine works exactly as designed while failing the engineers who search for those strings. Identifiers, SKUs and log fields usually want a different analyzer from prose.

That is why the analyzer runs per field. A product document has a `title`, a `body`, a `tags` field and a `tenant_id`. A title match should count for more than a body match, a tag should match only exactly, and a tenant ID is not text at all: it is a mandatory filter (section 10).

> [!WARNING]
> The terms on disk were produced by the analyzer that was in force when each document was indexed. Change the analyzer and old documents keep their old terms, so queries analysed the new way silently miss them. An analyzer change needs a full reindex (section 14).

### What one posting records

The analyzer emits one entry per occurrence, tagged with where it came from:

```text
doc 42   title "Redis Cache Eviction"

redis    -> (doc 42, field title, position 0)
cache    -> (doc 42, field title, position 1)
eviction -> (doc 42, field title, position 2)
```

Grouped by term, these become the posting lists. A posting can therefore carry more than the document ID, and each extra field answers a question the ID cannot:

```text
doc ID           which document matches
term frequency   how many times the term occurs there; used for ranking (section 4)
positions        where in the document; used for phrase queries (section 9)
field            which field matched, so a title hit can outrank a body hit
offsets          character ranges, used to highlight the match in a snippet
```

These parts are read at different times, so engines store them in separate files. In Lucene, the library inside Elasticsearch, OpenSearch and Solr, document IDs and frequencies go in `.doc`, positions in `.pos`, offsets and payloads in `.pay`, and the term dictionary in `.tim` and `.tip`. A query for `redis AND failover` never opens `.pos`, because it needs no positions. That matters, because positions are the biggest part: on an index that stores them, the position stream is often larger than the document-ID stream.

You can now find the documents that match. A search box shows them in an order, best first, so the next step is deciding what "best" means.

## 4. Ranking the matches with BM25

Ten thousand tickets may contain both `redis` and `failover`. A user reads the first ten. Ranking has to put the useful ten first, using only what the index knows: how often each word appears, how rare each word is, and how long each document is.

Three observations drive every text-ranking formula:

1. A ticket that says `failover` five times is probably more about failover than one that says it once. But the twentieth mention should not count twenty times as much as the first, or anyone can climb the ranking by repeating a word.
2. Matching a rare word tells you much more than matching a common one. Thousands of tickets mention `redis`; very few mention `split-brain`.
3. A ten-thousand-word ticket contains any given word by accident more often than a one-line title does, so long documents need to be marked down.

The classic formula, TF-IDF, multiplies term frequency by a rarity weight. Its term frequency grows in a straight line, so it fails the first point: stuffing a word keeps paying. **BM25** is the formula that replaced it as the default in Lucene and in most search engines. It fixes the first point with a ceiling and the third with a length correction.

```text
score(D, Q) = sum over each query term q of

                       f(q, D) · (k1 + 1)
     IDF(q) · ---------------------------------------
              f(q, D) + k1 · (1 - b + b · |D| / avgdl)

  IDF(q) = ln( 1 + (N - n(q) + 0.5) / (n(q) + 0.5) )

  f(q, D)  times q occurs in D            |D|    length of D in terms
  avgdl    average document length        N      documents in the corpus
  n(q)     documents that contain q
  k1 = 1.2 and b = 0.75 by default in Lucene
```

The formula looks heavy, but each piece maps to one of the three observations.

![BM25's term-frequency part rises steeply for the first few occurrences and flattens toward a ceiling of 2.2. A straight line for raw counts leaves the chart almost at once.](assets/inverted-index/04-bm25-saturation.svg)

**`k1` sets the ceiling.** The fraction on the right grows with `f`, but it can never pass `k1 + 1`, which is 2.2. The figure plots it for a document of average length: one occurrence scores 1.00, two score 1.38, five score 1.77, and twenty score 2.08. The first occurrence earns almost half of everything the word can ever earn. Repeating a word stops paying quickly, which answers the first observation.

**`b` sets the length correction.** The term `|D| / avgdl` compares this document's length with the average. At `b = 0.75`, a document half the average length gets a denominator factor of 0.625, which raises its score, and one twice the average gets 1.75, which lowers it. Setting `b = 0` turns length correction off and `b = 1` applies it in full.

**IDF rewards rare words.** With 100 million documents, a term found in 200,000 of them has `IDF = ln(1 + 99.8M / 200k) ≈ 6.21`. The word `the`, found in 90 million of them, has `IDF = ln(1 + 10M / 90M) ≈ 0.11`. Matching the rare term is worth about 59 times as much. Note that `N` and `n(q)` are counts over the whole corpus; section 13 shows what happens when no single machine knows them.

> [!TIP]
> BM25: rare words count most, repeats saturate at `k1 + 1`, long documents are marked down by `b`.

Production rankers add more signals on top: a boost for title matches, a bonus when query words appear close together (section 9), freshness, popularity, and, increasingly, a score from a neural model (section 15). BM25 stays underneath as the text signal.

BM25 has one more property that section 8 depends on. Each term's contribution has a known maximum: the term-frequency part cannot exceed `k1 + 1`, and IDF is fixed per term. So before scoring a single document, you know the most any term can add.

At this point you have the whole idea: analyse, look up, intersect, rank. The rest of the note is about doing it on hundreds of millions of documents in milliseconds, and the first obstacle is the dictionary itself.

## 5. Finding a term among millions

Section 1 treated the term dictionary as a simple lookup table. On a real corpus it holds tens to hundreds of millions of distinct terms, because every typo, SKU, hex string and identifier is a term.

A hash map from term to list location fails in two ways. Holding a hundred million strings with their pointers takes many gigabytes of heap per shard, more than you can keep in memory, and putting it on disk adds a disk read before every query even starts. A hash map also loses order, so it cannot answer "every term that starts with `rep`", which autocomplete, wildcards and range queries all need.

So engines keep the terms sorted on disk, in blocks, and keep a small index over those blocks in memory:

```text
term index       in RAM    maps a term to the disk block that holds it
term dictionary  on disk   sorted terms, each with offsets into .doc, .pos, .pay
```

The RAM part has to be small enough to fit, which is where its data structure matters.

### From a trie to an FST

A **trie** stores strings as paths of letters from a root, so words that share a prefix share the path that spells it: `repair` and `replica` both start at the same `r → e → p` nodes. Looking up a term means following one edge per letter. Lucene uses a tighter version called a **finite state transducer (FST)**. It shares prefixes like a trie and also shares common endings, so a vocabulary full of `run`, `runs`, `running` and `runner` collapses further. As you walk the FST letter by letter it adds up an output value, and at the end of the word that value is the address of the term's block on disk.

![In RAM, the path r-e-d-i-s is highlighted through an automaton whose prefixes are shared. The walk outputs block 7. On disk, block 7 lists redis, repair and replica with their posting-list offsets, and the redis row points to its posting list. A dashed bracket shows that stopping at "rep" lists repair and replica.](assets/inverted-index/05-term-dictionary.svg)

Follow `redis` through the figure:

```text
lookup("redis")
  1. walk the FST in RAM: r -> e -> d -> i -> s; the output is block 7
  2. read block 7 of the term dictionary from disk
  3. find redis in the block and read its offset: .doc @ 4096
  4. open the posting list at that offset
```

Finding a list costs one step per letter, all in memory. Disk is read only for the block and the list. Mike McCandless reports the FST cutting term-index memory to a fraction of what a sorted map costs, which is how one machine can address billions of terms across its index files. See [Using Finite State Transducers in Lucene](https://blog.mikemccandless.com/2010/12/using-finite-state-transducers-in.html) and [Index 1,600,000,000 Keys with Automata and Rust](https://burntsushi.net/transducers/).

### Autocomplete uses the same structure

Because the structure is ordered, you can stop the walk early. Walk `r → e → p`, then list every word below that node: `repair`, `replica`. That is autocomplete, and in many engines the autocomplete structure and the term index are the same FST, not two copies of the vocabulary.

```text
prefix -> terms that start with it      autocomplete, ranked by what users search
term   -> documents that contain it     search, ranked by relevance
```

Autocomplete ranks by behaviour rather than text: if many people search `redis cluster`, suggest it before `redis cache`, although both match `redis c`. Ranking the whole subtree at query time is too slow for a short prefix like `r`, whose subtree is most of the vocabulary. So high-traffic autocomplete stores the precomputed top completions at each prefix node. That costs memory and a rebuild as user behaviour changes, and in exchange every suggestion is one walk. [Search Autocomplete](../10-problems/06-search-autocomplete.md) builds the full system around this.

The dictionary now takes you to a posting list quickly. The list itself is still a plain array of integers, and for common terms that array is huge.

## 6. Making posting lists small

The term `error` in a log index might appear in ten million documents. Stored as plain 32-bit integers, that one posting list is 40 MB. Across the whole vocabulary, an index stored this way would be larger than the text it indexes.

The fix uses the sorted order from section 2. Since IDs only go up, store the difference between each ID and the one before it, called the **gap**, instead of the ID itself:

![Doc IDs 1, 9, 420, 421, 900 become gaps 1, 8, 411, 1, 479. Raw storage is five 32-bit slots, 160 bits. Packed at 9 bits each, the same five values take 45 bits.](assets/inverted-index/06-gap-encoding.svg)

Gaps are small numbers, and small numbers need few bits. The largest gap in the figure is 479, which fits in 9 bits. Store all five gaps at 9 bits each, write the width 9 once in the block header, and 160 bits become 45. To read the list back, add the gaps up as you go: 1, 1 + 8 = 9, 9 + 411 = 420, and so on.

> [!TIP]
> Common terms compress best. The more documents a term appears in, the closer its IDs sit, so the smaller its gaps. The longest lists are the cheapest per entry.

Real engines pack gaps in blocks of 128 at the block's widest gap, which is the scheme called **Frame of Reference**. Other codecs make other trades:

```text
variable-byte    7 bits of value per byte, 1 bit says "more bytes follow"; a gap under 128 costs one byte
Frame of Ref.    pack each block of 128 at the width of its largest gap
PForDelta        pick a width that covers ~90% of the block, store the outliers separately
Elias-Fano       about 2 + log2(u/n) bits per ID, with a fast built-in "jump to ID"
Roaring bitmap   split IDs into 64K chunks; each chunk is an array, a bitmap or a run list
SIMD-BP128       bit-packing decoded with vector instructions, billions of integers per second
```

One trade runs through all of them: smaller output against faster decoding. Elias-Fano and its relatives produce the smallest lists; Frame of Reference, PForDelta and SIMD-BP128 decode fastest. Ranked search jumps around inside lists far more than it reads them end to end, so decode speed wins, and Lucene's default format is block-based. Surveys put partitioned Elias-Fano and SIMD-BP128 as the practical leaders on different data; see [Pibiri and Venturini](https://arxiv.org/pdf/1908.10598) and the [SIGMOD'17 bitmap study](https://www.cs.purdue.edu/homes/csjgwang/pubs/SIGMOD17-Bitmap.pdf).

The size result: a document ID that costs 4 bytes raw costs 1 to 2 bytes after gap encoding and block packing, and frequencies, which are mostly 1, cost well under a byte. A billion postings at 1.5 bytes is 1.5 GB instead of 4 GB. That difference decides whether the operating system's page cache can hold the index in RAM, and so it decides how fast a query is: decoding a posting block from the page cache takes on the order of 100 ns, and fetching a cold block from SSD takes on the order of 100 µs, a thousand times longer. See [Database Storage Engines](../04-storage/03-database-storage-engines.md).

Compression creates a new problem. To find ID 10,000,000 in a gap-encoded list, you have to add up every gap before it. The list is small now, but you can only read it from the start.

## 7. Jumping through a list

The intersection in section 2 walked both lists from the start. Look at what that costs when one list is short and the other is long. If `failover` has 3 postings and `redis` has 3 million, the walk reads 3 million `redis` IDs to find at most 3 matches.

Turn it around. Loop over the short list, and for each of its IDs ask the long list one question: what is your first ID at or after this one? That operation is called **next-GEQ**, "next greater than or equal", also written `advance(d)`:

```text
for each doc ID d in failover:        3 entries
    redis.advance(d)                  next-GEQ: a jump, not a scan
    if redis.current == d: emit d
```

For this to be fast, the long list must be able to jump to `d` without decoding everything before it. So each block of 128 gaps gets a small header, called **skip data**, that records the last document ID in the block and where the next block starts.

![The failover list has three IDs: 5,012, 20,450 and 30,877. The redis list is eight blocks of 128 IDs, each headed by its last ID. Each failover ID points down to the one redis block whose range covers it; those three blocks are decoded and the other five are skipped.](assets/inverted-index/07-skip-jumps.svg)

Follow `5,012` in the figure. The first block ends at 1,900 and the second at 4,100, so neither can hold 5,012. The third ends at 6,050, so it can. The engine reads the headers, decodes only that block of 128, and finds its answer there. Three lookups decode three blocks. The other five are never decoded.

> [!TIP]
> Drive an AND from the shortest list. The cost becomes the length of the short list times the cost of one jump, whatever the length of the long list.

For very long lists one level of headers is still a lot to scan, so Lucene stacks several levels: a higher level has one entry per many blocks, and `next-GEQ` descends from coarse to fine. The textbook version in [Manning et al.](https://nlp.stanford.edu/IR-book/html/htmledition/faster-postings-list-intersection-via-skip-pointers-1.html) places about `sqrt(P)` evenly spaced skip pointers in a list of length `P`.

Skips speed up AND and do nothing for OR. An AND can jump past any range the short list does not touch. An OR must return every document in either list, so there is nothing to jump past.

Skipping makes matching cheap. It does not help when the query is an OR over common words and the engine must still compute a BM25 score for every match. That is the next problem.

## 8. Not scoring most matches

Search for `redis OR failover OR cache` and millions of documents match. The simple plan scores every match, sorts them, and returns the top 10. Nearly all of that scoring is wasted, because only 10 results survive.

Engines avoid it with **dynamic pruning**: skip any document that provably cannot make the top 10, without scoring it.

Keep the best 10 results found so far in a small heap. The score of the 10th best is the bar a new document must clear to get in. Call it **θ** (theta). It starts at zero and only goes up as better documents arrive.

Now recall the property from section 4: each term's contribution to a BM25 score has a known maximum. Before scoring a document, add up the maximums of the terms it could contain. That is the best score it could possibly reach. If the best case is below θ, the document cannot enter the top 10, so skip it without decoding its frequencies or computing anything.

### Skipping whole blocks

A per-term maximum is a loose bound, because it is the best score anywhere in the corpus. **Block-Max WAND** tightens it. When the engine writes each block of 128 postings (section 6), it also records the highest score any document in that block can get for that term. At query time it adds up the block maximums for each range of document IDs and compares the total with θ.

![Eight columns, one per block of 128 doc IDs. Each column stacks the block maximum for redis and for failover. A dashed line marks θ = 3.0. Three columns reach 3.8, 4.1 and 3.4 and are scored; the other five stay below the line and are skipped without decoding.](assets/inverted-index/08-block-max-wand.svg)

In the figure, θ is 3.0. The first column's best possible total is 1.1, so no document in those 128 can beat the current 10th result, and the block is never decoded. The second column can reach 3.8, so the engine decodes it and scores its documents properly. Five of the eight blocks are skipped whole.

As better results fill the heap, θ rises, more blocks fall below it, and the query skips more. A query gets faster the longer it runs.

### How WAND picks the next document

The original algorithm, **WAND** (weak AND), applies the same bound one document at a time, and Block-Max WAND runs the same loop with block bounds:

```text
WAND
  keep one cursor per query term, each sitting on its current doc ID
  sort the cursors by doc ID
  walk down them, adding each term's maximum score, until the sum reaches θ
    the cursor where the sum first reaches θ is the pivot
    no document before the pivot's doc ID can reach θ
  advance every cursor to the pivot doc ID with next-GEQ (section 7)
  fully score the pivot document; if it beats θ, push it into the heap and raise θ
```

Every document the cursors jump over was ruled out by arithmetic, never scored. **MaxScore** is a related method that splits the terms into those that can reach θ on their own and those that cannot, and only starts candidates from the first group.

All of these return exactly the same top 10 as scoring everything. Pruning only skips documents that could not have made the list. Lucene's move from MaxScore to Block-Max WAND sped up query evaluation by an order of magnitude ([the story](https://www.researchgate.net/publication/340573292_From_MAXSCORE_to_Block-Max_Wand_The_Story_of_How_Lucene_Significantly_Improved_Query_Evaluation_Performance), and [Mallia et al. on making it faster](https://www.antoniomallia.it/uploads/ECIR19a.pdf)).

> [!CAUTION]
> Pruning works only when you need the top k. An exact count of all matches forces the engine to visit every match, so Elasticsearch stops counting at 10,000 by default and reports "10,000+" instead of giving up pruning.

### One shard's query, end to end

Here is everything so far in order, for one machine's share of the index:

```text
analyse the query
  -> look up each term in the in-RAM term index           microseconds
  -> open its posting lists from every segment             page cache
  -> apply filters as cached bitsets                       tenant, time, ACLs (section 10)
  -> Block-Max WAND over BM25                              most matches never scored
  -> local top k
  -> fetch stored fields for the k results                 title, snippet
```

On a warm index, analysis takes the low hundreds of microseconds, term lookups a few microseconds, decoding and WAND from hundreds of microseconds into the low milliseconds depending on how common the terms are, and fetching `k` stored documents a few hundred microseconds. The median query lands in the low milliseconds. The slow tail comes from cold blocks, large ORs and garbage-collection pauses.

One query type does not fit this pipeline: a phrase. Document IDs say that two words occur in the same document, not that they are next to each other.

## 9. Phrases and positions

`"redis failover"` in quotes means the two words must be adjacent and in that order. A ticket with `redis` in the title and `failover` three paragraphs down matches `redis AND failover` but not the phrase. To check adjacency, the engine needs the positions stored in section 3.

Run the document-level intersection first, exactly as before. Then, for each document that survives, intersect the two position lists. The phrase occurs wherever `failover` sits exactly one position after `redis`.

![A number line of positions 0 to 14. redis occurs at 0, 5 and 12; failover at 6 and 13. Arrows marked +1 join 5 to 6 and 12 to 13.](assets/inverted-index/09-positions.svg)

```text
in one document
  redis    at positions [0, 5, 12]
  failover at positions [6, 13]

  5 + 1 = 6     match
  12 + 1 = 13   match
  0 + 1 = 1     failover is not at 1, no match
```

This is the same two-pointer merge over sorted lists from section 2, one level deeper: document IDs inside a posting list, then positions inside a document. A phrase of `n` words walks `n` position lists together.

A **proximity** query relaxes the rule. `"redis failover"~3` matches when the words are within three positions of each other, possibly reordered, and closer matches score higher.

Positions cost a lot. The position stream is often the largest part of the index, which is what pushes an index toward the 50% end of section 1's range, and a phrase query has to read it, so it touches more bytes than a term query and gives pruning less to skip.

> [!TIP]
> If a few phrases are searched constantly, index them as single terms. A **shingle** is a word pair, such as `redis_failover`, stored as one term, so the phrase becomes one dictionary lookup with no position work.

```text
positions          intersect .pos at query time    large .pos stream     any phrase, proximity
shingles           one term lookup                 larger dictionary     known hot phrases
character n-grams  one term lookup                 much larger index     substring, wildcard
```

Enable positions per field. An ID or tag field will never see a phrase query, and storing positions for it inflates the most expensive part of the index for no benefit.

Phrases still get scored. The other half of a typical query never does.

## 10. Filters and doc-values

Most real queries carry conditions that are not about relevance at all: `tenant = acme`, `status = open`, `created_at` in the last 30 days, `acl contains group-7`. A document either passes or it does not. Such a condition is a **filter**, and because it has no score, it can be handled much more cheaply than a ranked term.

Represent each filter as a **bitset**: one bit per document in the segment, 1 if the document passes. Combining filters is then a bitwise AND, which a CPU does 64 documents at a time.

![Columns are documents 0 to 11. Rows show bitsets for redis candidates, tenant = acme and status = open. The AND of the three rows is 1 only at documents 1, 7 and 10.](assets/inverted-index/10-filter-bitsets.svg)

Three properties make filters cheap. A filter is never scored, so none of section 4 or 8 runs. The set of documents with `tenant = acme` is the same for every query this hour, so the bitset can be computed once and reused. And a segment never changes once written (section 11), so a bitset cached for a segment stays valid until a merge replaces that segment. Stored as compressed bitmaps such as Roaring, `tenant = acme AND status = open` costs two cheap intersections.

```text
ranked clause   redis        -> posting lists -> Block-Max WAND -> scored candidates
                                                                       | AND
filter          tenant=acme  -> cached bitset ---------------------------+--> results
filter          status=open  -> cached bitset ---------------------------/
```

> [!CAUTION]
> Cache filters that many queries share, such as tenant, status and language. A per-user filter like `user_id = 12345` or a one-off time range will never be reused, and caching it evicts entries that would have been.

### The forward column you also need

The inverted index answers "which documents have this value?". Sorting by price, counting results per category for facets, and filtering on a numeric range need the opposite: "what is this document's value?". That is the forward direction from section 1, and engines store it separately as **doc-values**: a column per field, one value per document, written next to the inverted index and read through the page cache.

```text
inverted index   "redis" -> [17, 42, 88]               matching
doc-values       price[17] = 9.99, price[42] = 14.50   sorting, facets, range filters
```

A search index is therefore both. Text matching reads the inverted index; sorting and aggregation read doc-values.

Filtering is one place where lexical search clearly beats vector search, as section 15 shows. Before that, there is a question every section so far has avoided: how does a new document get into structures that are sorted, compressed and cached?

## 11. Writing without editing: immutable segments

Picture adding one new ticket that contains `redis`. The `redis` posting list is gap-encoded, packed in blocks with skip headers, possibly cached as part of a filter, and being read by hundreds of queries right now. Inserting an ID into its middle means re-encoding blocks and fixing headers under a lock that blocks those readers. No engine does this.

Instead the index is a set of **segments**. A segment is a small, complete index of its own, with its own term dictionary, posting lists and document numbering, and once it is written nobody edits it.

![Documents gather in a memory buffer. A refresh writes them out as small segments A, B, C and D. Segments B and C each contain one crossed-out deleted document. A merge combines all four into one segment of 11 documents, dropping the two deleted ones.](assets/inverted-index/11-segments.svg)

New documents collect in an in-memory buffer. Every so often the buffer is written out as a new small segment. A query searches every segment and combines the results:

```text
segment A    redis -> [1, 7, 9]      cache -> [7]
segment B    redis -> [2, 4]         slot  -> [4]

query "redis"   read A -> [1, 7, 9]
                read B -> [2, 4]
                combine -> candidates from both
```

Never editing pays off in several places at once. Readers see a stable snapshot with no locks. Lists can be sorted, compressed and memory-mapped because nothing will rewrite them. Cached filter bitsets stay valid. And a new segment appears to queries all at once or not at all.

> [!TIP]
> If you know LSM trees, you already know this design: a segment is an SSTable, and merging segments is compaction. The read, write and space trade-offs in [LSM Trees](../04-storage/04-lsm-trees.md) carry over unchanged.

### Merging

The cost is segment count. Every refresh adds a segment, every query searches every segment, and the per-query work, open files and cache misses grow with the count. So a background process merges small segments into larger ones.

A merge reads data that was already written and writes it again, so merging is a standing write cost. How hard to merge is the same choice LSM compaction makes:

```text
tiered     merge segments of similar size, keep a bounded number per size tier
           lower write cost, more segments for each query to search
           Lucene TieredMergePolicy (the default), Cassandra STCS

levelled   keep non-overlapping levels, merge into the next level down
           fewer segments to search, higher write cost
           RocksDB, Cassandra LCS
```

Lucene's `TieredMergePolicy` works out a budget for how many segments are allowed and, when the index is over budget, picks the cheapest merge that brings it back under. Measured write amplification for tiered designs runs from single digits into the low teens, which is below levelled.

Merge too lazily and queries slow down from searching too many segments. Merge too eagerly and merge I/O steals disk bandwidth from queries. Two levers follow. Merge throttling caps background merge I/O so it cannot starve queries. A **force-merge** collapses an index into one or a few large segments; see McCandless on [visualising segment merges](https://blog.mikemccandless.com/2011/02/visualizing-lucenes-segment-merges.html).

> [!WARNING]
> Force-merge only an index that will never be written again, such as yesterday's log index. On a live index it creates segments too large for the merge policy to ever pick again, so the deleted documents inside them are never reclaimed and disk use grows forever.

### Deletes and updates

A segment cannot be edited, so a delete cannot remove anything. Each segment instead keeps a **live-docs bitmap** with one bit per document, and a delete flips that document's bit to "dead". Queries skip dead documents. The bytes stay on disk until a merge copies the segment without them, which is how the merge in the figure turns 13 documents into 11.

An update is a delete of the old version plus an add of the new one:

```text
add        write the document into a new segment      fast
delete     flip a bit in the live-docs bitmap         fast
reclaim    a merge rewrites the segment without it    later
```

Keep two words apart here, because section 13 depends on it. A segment is local storage: one machine's index is made of many segments. A **shard** is a slice of the whole index that one machine owns, and each shard contains many segments. Segments merge within a shard and never across shards.

Segments explain how data is laid out. They do not explain when a write becomes visible, or when it is safe from a crash. Those are separate moments.

## 12. Durable, searchable, on disk

"The document is indexed" hides three events that happen at different times and cost different amounts.

![A timeline of one write: index request, translog fsync and acknowledgement, refresh about one second later, and a later commit. Three bars underneath show when the write survives a crash (from the fsync), when a query can find it (from the refresh), and when its segment is fsynced (from the commit).](assets/inverted-index/12-write-lifecycle.svg)

```text
index request
  -> analyse, add postings to the in-memory buffer
  -> append the operation to the translog and fsync      DURABLE (now the write is acknowledged)
  -> refresh, about every 1 s: write the buffer as a new
     segment into the page cache                          SEARCHABLE
  -> commit: fsync the segments, start a new translog     ON DISK
  -> merge in the background (section 11)
```

Read the bars in the figure from top to bottom.

**Durable.** Every operation is appended to a write-ahead log, which Elasticsearch calls the **translog**. Under the default `index.translog.durability=request`, the write is not acknowledged until the translog is fsynced on the primary and the replicas. If the machine crashes after that, the engine replays the translog on restart. [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) covers the same durability mechanism.

**Searchable.** A **refresh** turns the buffer into a new segment in the page cache and opens it for queries. Nothing is fsynced, so a refresh is cheap. Elasticsearch refreshes every second by default (`index.refresh_interval`). Since Elasticsearch 7, if you leave that setting at its default, a shard that has received no search for 30 seconds stops refreshing in the background until the next search arrives, and that search waits for a refresh first.

**On disk.** A **commit** (Elasticsearch calls it a flush) fsyncs the segments themselves, after which the translog entries they cover can be dropped. It is expensive, so it runs on size or time thresholds.

> [!IMPORTANT]
> In time order: durable, then searchable, then on disk. An acknowledged write is safe but may not be findable for up to one refresh interval. "Near real time" means that interval.

The knobs move in opposite directions:

```text
longer refresh_interval     staler search, fewer and larger segments, less merging
                            bulk loads often turn refresh off and refresh once at the end
shorter refresh_interval    fresher search, more small segments, more merging and CPU
                            taken too far: segment explosion and slow queries
translog.durability=async   higher write throughput; a crash loses up to sync_interval
                            of writes that were already acknowledged
```

For workloads that need a tweet to be searchable within a second of posting, Twitter's Earlybird is the reference design ([Busch et al.](https://notes.stephenholiday.com/Earlybird.pdf)). It keeps one active in-memory segment uncompressed, so a single writer can append to it while many readers search it, and compresses the segment only once it is full and frozen. That reverses section 6 on purpose: in the active segment, append speed and visibility matter more than size.

One machine can now index and search. When the index outgrows that machine, the data has to be split.

## 13. Shards, replicas, and scores that disagree

Split the index into shards, each a slice of the documents with every posting derived from them, placed on different machines. Each shard is a full index of its slice, made of segments as in section 11, and runs the whole query pipeline from section 8 on its own.

Choose the shard count from a target shard size, commonly tens of GB, small enough that a shard can be merged, recovered and moved in reasonable time. A hundred million documents whose index is about 150 GB, at 10 to 20 GB per shard, needs roughly 8 to 15 primary shards, each with replicas. The chain is corpus size, then index size (section 1), then shard size, then shard count, then replicas, then machines.

Search engines almost always shard by document: if document 42 lives on shard 1, every posting that mentions document 42 lives on shard 1.

```text
by document   a write touches one shard; every query goes to every shard
              the standard choice

by term       a one-term query touches one shard; a write touches many shards
              hot terms, multi-term queries and write fanout make it rare
```

Document sharding keeps writes simple and pays at query time, because every query fans out to every shard.

![A coordinator sends the query to four shards, each made of segments. Each shard returns its local top 3 scores. The coordinator keeps 9.3, 8.1 and 7.7 as the global top 3.](assets/inverted-index/13-scatter-gather.svg)

A **coordinator** node sends the query to one replica of each shard. Each shard returns its local top `k` with scores, and the coordinator merges them into the global top `k`. This is **scatter-gather**. Replicas add read capacity and availability: the coordinator can pick a healthy replica, send a hedged copy to a second replica when the first is slow, and must decide whether to fail, return partial results, or warn when a shard is unreachable. The query finishes only when the slowest shard answers. [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md) covers the general mechanics.

### Why scores stop being comparable

The coordinator in the figure compares 9.3 from shard 1 with 8.1 from shard 0. That comparison assumes both shards scored the same way, and with BM25 they did not.

IDF, from section 4, uses `N`, the number of documents, and `n(q)`, the number containing the term. Both are counts over the whole corpus, and under document sharding no shard knows them. Each shard computes IDF from its own counts. If `failover` happens to be rarer on shard 1 than on shard 0, shard 1 scores it higher, and two equally relevant documents get different scores depending on where they live.

The symptom that produces bug reports is subtler. Replicas of the same shard can hold different numbers of deleted-but-not-yet-merged documents (section 11), and those still count toward local statistics. Run the same query twice, land on different replicas, and the results come back in a different order.

The fix is an extra round trip before scoring. Elasticsearch calls it `dfs_query_then_fetch`: first collect `N` and `n(q)` from every shard, then score everywhere with the global values ([query-then-fetch against DFS query-then-fetch](https://www.elastic.co/blog/understanding-query-then-fetch-vs-dfs-query-then-fetch)). The default skips that trip and relies on each shard holding enough documents for its local counts to be close to the global ones. A small index, where that assumption is weakest, is usually best kept on one shard.

The distributed risks, with their fixes:

```text
hot shard        one tenant or time range overloads one shard
                 fix: a better routing key, or salting (see Partitioning and Sharding)
slow shard       the query waits for the slowest shard
                 fix: hedged requests, timeouts, partial results
replica skew     replicas at different refresh points or delete counts
                 fix: route a user's queries to the same replica
fanout cost      every query burns CPU on every shard
                 fix: fewer, larger shards; route by a filter key where possible
shard-local IDF  scores do not compare across shards
                 fix: dfs_query_then_fetch, or enough documents per shard
global top k     a shard's local top k can miss a globally relevant document
                 fix: ask each shard for k plus a margin
```

Sharding makes the median query parallel and the slowest query slower, and it makes relevance itself local to each shard unless you pay the extra round trip.

That completes the steady state. What remains is what happens when the copy and the source of truth disagree.

## 14. Freshness, deletes, and rebuilds

Section 1 said the index is a copy. Every write to the source of truth therefore raises one question: how long until search reflects it? The right answer depends on what the search is for.

```text
a user edits their profile       they expect to see the edit when they search
public web search                minutes of lag are fine
log search during an incident    seconds matter
marketplace inventory            a stale delete sells something that is gone
permission change                a stale grant and a stale revoke are different risks
```

A stale grant hides a document from someone who may now see it, which is an annoyance. A stale revoke keeps showing a document to someone whose access was removed, which is a security incident.

A typical write path is asynchronous:

```text
write to the document store
  -> emit a durable change event (outbox table or CDC)
  -> indexing workers analyse the document
  -> refresh publishes a new segment (section 12)
  -> search can find it

indexing lag = time from the committed write to the first query that can find it
```

The user's write stays fast, and the document store keeps working when search is down. The cost is lag, and "eventually consistent" does not tell anyone how much. Set four separate budgets:

```text
add lag      how long before a new document appears
update lag   how long before an edit changes results and ranking
delete lag   how long before removed content stops appearing
revoke lag   how long before a permission change is enforced
```

Delete and revoke lag should usually be tighter than add lag. Briefly missing a new document is better than briefly showing one that should be gone.

Where read-your-writes matters, each option costs something. Indexing synchronously in the write path raises write latency and ties the document store's availability to search. Searching a small real-time buffer next to the main index for the author's next query adds a component. Showing the just-written document from the source of truth in the UI while search catches up avoids both, and works only where the UI knows what was written.

### Deleted documents pile up

Section 11 made a delete a bit flip. Until a merge runs, dead documents still take disk, still cost CPU as queries step over them, and still count in the shard statistics from section 13. A merge reclaims space and also keeps scoring accurate.

### Rebuilding

Because the index is derived, you can always build a new one:

```text
read every document from the source of truth
  -> build a new index version in the background, with the new analyzer or mapping
  -> compare document counts and sample queries against the old index
  -> switch the alias so queries go to the new index
  -> delete the old index
```

You need this for analyzer changes (section 3), new languages, new fields, boost changes that affect what was written, and suspected corruption. For the vector half of a hybrid system (section 15), upgrading the embedding model is the same operation.

> [!IMPORTANT]
> Test the rebuild path before you need it. If it has never run, you do not know that it works, and the incident that needs it is the worst time to find out.

### Backfills, and the handoff that loses writes

If the indexing pipeline was down for an hour, you need a repair that does not depend on a queue having kept everything:

```text
replay the change log from a stored offset          durable log or CDC
scan documents updated after a timestamp
rebuild a shard's documents by key range
compare index version against document version      reconcile
```

The usual source of permanently missing documents is the dual write:

```text
write the document store
write the search index      if this fails, the two have diverged
```

If the index write fails, search is missing a real document. If the document write fails after the index write succeeded, search returns a document that does not exist. Retries shrink the window and do not close it, because the process can die between the two writes. A durable change event, from an outbox table or log-based CDC, replaces the second write with something you can replay from a known offset.

Everything so far matches words. That is also where lexical search stops working.

## 15. Vector and hybrid retrieval

BM25 cannot connect `heart attack` to a document that only says `myocardial infarction`, or `how do I cancel` to a page titled `subscription termination process`. No term matches, so no posting list holds the answer. This is **vocabulary mismatch**. Analyzer synonyms patch a few known cases; they do not scale to all of language.

### Dense retrieval

A **dense** retriever uses a neural model to turn every document and every query into a vector, a list of a few hundred numbers, such that texts with similar meaning get nearby vectors. Search becomes "find the document vectors nearest to the query vector". This handles paraphrase, synonyms and even other languages.

It has real costs. You need an embedding model and the compute to run it on every document and query. A vector cannot explain why a document matched. And dense models are weakest where lexical search is strongest: exact identifiers, SKUs, rare names, code symbols and typos. Their quality also depends on how close your domain is to the data the model was trained on, and usually it is not close.

Comparing the query with every vector is linear in the corpus, so production systems use approximate nearest-neighbour search, most often **HNSW** (hierarchical navigable small world). HNSW links each vector to a few nearby vectors and stacks sparser layers of these links on top. A search starts at the sparse top layer, moves greedily toward the query, and descends layer by layer, in roughly logarithmic time. Three settings control it:

```text
M                links per vector              higher: better recall, more memory
                                               M=32 against M=16 roughly doubles the graph
efConstruction   candidates kept while building   higher: better graph, slower build
efSearch         candidates kept while querying   the recall against latency setting
```

On roughly ten million vectors, `efSearch = 500` might reach 98% recall at about 5 ms where `efSearch = 100` gives 85% at about 1 ms ([HNSW parameters](https://zilliz.com/ai-faq/what-are-the-key-configuration-parameters-for-an-hnsw-index-such-as-m-and-efconstructionefsearch-and-how-does-each-influence-the-tradeoff-between-index-size-build-time-query-speed-and-recall), [Pinecone on HNSW](https://www.pinecone.io/learn/series/faiss/hnsw/)). The graph and the vectors live in RAM, so memory dominates the cost; quantisation and disk-based indexes such as DiskANN give up some recall to reduce it. The other common vector index, IVF, groups vectors into clusters and keeps a list of vectors per cluster centre, which is an inverted index whose terms are cluster centres.

### Filters are hard for vectors

Section 10 made `tenant = acme` a cached bitset AND. With HNSW the same filter is hard, and each of the three options gives something up.

Filtering first and searching only the passing vectors is correct. But HNSW moves along links between vectors, and when the filter removes most of them, the remaining vectors are poorly connected, the greedy search loses its path, and recall collapses exactly when the filter is most selective. Searching first and filtering afterwards can return fewer than `k` results, and misses documents that pass the filter but ranked just outside the unfiltered top `k`. Applying the filter during the graph search is what modern vector databases invest in, to get the correctness of the first option at the speed of the second. See [filters in vector search](https://yudhiesh.github.io/2025/05/09/the-achilles-heel-of-vector-search-filters/).

This is a concrete reason heavily filtered, multi-tenant search often stays on the inverted index.

### Learned sparse retrieval

There is a middle option. **SPLADE** uses a neural model to predict which terms a document should be indexed under, with weights, including terms the document never uses: a document about cars also gets `vehicle` and `automobile`. The output is still terms and weights, so it goes into an ordinary inverted index and reuses everything in sections 2 to 8: the posting lists, the skips, the pruning. It costs a model at indexing time and produces heavier posting lists.

```text
lexical sparse (BM25)     exact terms, cheap, explainable, no training
                          fails on vocabulary mismatch
learned sparse (SPLADE)   model-predicted terms; same inverted index
                          needs a model, heavier postings
dense (bi-encoder)        meaning, paraphrase, cross-language
                          opaque, model-dependent, weak on exact and rare terms
```

On the Amazon ESCI product-search benchmark, nDCG@10 is about 0.301 for BM25, 0.324 for off-the-shelf SPLADE and 0.388 for SPLADE fine-tuned on the data ([comparison](https://zilliz.com/learn/comparing-splade-sparse-vectors-with-bm25)).

### Combining retrievers

Production systems rarely choose one. **Hybrid retrieval** runs a lexical and a dense retriever side by side and merges their results.

![The query goes to a lexical retriever (BM25 over the inverted index) and a dense retriever (HNSW over embeddings). Their results meet in RRF, the top 100 go to a cross-encoder, and the output is the top 10.](assets/inverted-index/14-hybrid.svg)

The usual merge is **reciprocal rank fusion (RRF)**. A document's fused score is the sum, over the result lists it appears in, of `1 / (60 + rank)`. It uses only ranks, because a BM25 score and a cosine similarity sit on scales that cannot be compared. It is a few lines of code, and current benchmarks put BM25 fused with dense ahead of either alone, while BM25 still wins outright on a real share of exact and rare-term queries ([hybrid search](https://weaviate.io/blog/hybrid-search-explained)). Weighted score fusion, which normalises the scores and adds them with weights, can tune better and needs calibrating per corpus.

A second stage then improves precision. A **cross-encoder** reads the query and one document together and outputs a relevance score. It is far more accurate than either retriever and far too slow to run on the whole corpus, because nothing can be precomputed per document. So it reranks only the top 50 to 100 candidates. Cross-encoders add roughly 10% to 25% accuracy, more in retrieval-augmented generation ([rerankers](https://www.pinecone.io/learn/series/rag/rerankers/)).

The shape repeats what the inverted index already does inside one shard: cheap candidate generation, then expensive scoring of a few survivors. The hybrid pipeline applies the same pattern with heavier models at each stage.

Vectors are the wrong tool for small corpora, exact-match domains, tight latency or cost budgets, and above all for teams with no evaluation set to prove the model helps on their own queries.

## 16. Incidents

### Relevance changes between two runs of the same query

Signal: the same query on an unchanged index returns the same documents in a different order, and the order follows which replica served it.

<details><summary>Cause and fix</summary><p>Each shard computes IDF from its local document counts, and replicas of the same shard hold different numbers of deleted-but-unmerged documents, so their counts differ (section 13). Confirm by pinning the query to one replica and re-running. Either make sure each shard holds enough documents for local counts to approximate global ones, or pay one extra round trip with <code>dfs_query_then_fetch</code>. A small index is better placed on one shard than tuned.</p></details>

### A document was indexed successfully and cannot be found

Signal: the write was acknowledged, the document exists in the source of truth, and search returns nothing for about a second afterwards, or until the next search on a quiet index.

<details><summary>Cause and fix</summary><p>Acknowledgement means the translog was fsynced, which makes the write durable; searchability waits for the next refresh (section 12). At the default interval that is up to a second. On an index that has had no searches for 30 seconds, background refresh is paused and the next search triggers it. If the gap is much longer than the interval, refresh is being delayed by merge pressure or a very high segment count. If the product needs read-your-writes, section 14 lists the three options.</p></details>

### Query latency rises steadily over days with no change in traffic

Signal: p99 climbs, the segment count per shard climbs with it, and merge threads are busy or throttled.

<details><summary>Cause and fix</summary><p>Too many segments (section 11). Every query searches every segment, so per-query work grows with the count. Usually the refresh interval is too short for the write rate, or merge throttling is set so low that merging cannot keep up. Raise the refresh interval, which costs freshness, or give merges more I/O, which costs query latency. Bulk loads should turn refresh off and refresh once at the end.</p></details>

### Disk use keeps growing while the document count is flat

Signal: an index that replaces documents at a steady rate grows without limit, while the live document count stays level.

<details><summary>Cause and fix</summary><p>An update writes a new version and marks the old one dead, and only a merge removes the dead one (section 11). If someone force-merged this live index earlier, its segments are now too large for the merge policy ever to select, so the dead documents in them stay forever. Check the deleted-document ratio per segment. Force-merge only indexes that take no more writes; recovering a live index from it means reindexing.</p></details>

### Search misses documents that exist, and the gap never closes

Signal: specific documents stay absent from search indefinitely, and reindexing those documents fixes them.

<details><summary>Cause and fix</summary><p>The handoff from the document store to the indexer lost them: the dual-write failure in section 14. Retries do not close it, because the process can die between the two writes. Measure the real gap by comparing counts or versions between the two systems, repair by replaying the change log or scanning by key range, and replace the second write with an outbox or CDC so the handoff can be replayed.</p></details>

### A query that matches almost nothing is slower than one that matches a lot

Signal: a rare multi-word AND is slow, while queries on common words are fast.

<details><summary>Cause and fix</summary><p>The intersection is being driven from the wrong list, scanning a long posting list instead of jumping through it with <code>next-GEQ</code>, or the field has no skip data (section 7). Drive from the shortest list. The other common cause is a query that looks like an AND and is really an OR: an OR cannot skip, so over common terms it visits everything and needs dynamic pruning (section 8) to be affordable.</p></details>

### Adding a filter made the vector half of a hybrid query miss results

Signal: an unfiltered semantic query returns good results, and adding a selective filter returns very few or obviously wrong ones.

<details><summary>Cause and fix</summary><p>The filtered approximate-search problem from section 15. Filtering after the search drops matches that fell outside the unfiltered top <code>k</code>; filtering before it leaves the HNSW graph too sparse to navigate. Measure recall against an exact nearest-neighbour search on the filtered set before tuning anything. When most traffic is filtered and multi-tenant, let the lexical half carry it.</p></details>

## 17. What this does not solve

**It is not a database.** The index holds what was indexed, under the analyzer in force at the time, with no transactions and no promise that it matches the current document. Anything that needs the authoritative value reads the document store.

**It does not understand language.** Terms match terms. Stemming and synonyms imitate meaning by rewriting words at index time, and each one trades precision for recall. Section 15 is the real answer, and it brings failure modes of its own.

**It does not make relevance good.** BM25 ranks by word statistics. That is a reasonable starting point and knows nothing about your product, your users, or what they clicked. Good relevance comes from an evaluation set and a feedback loop, with the index underneath.

**It does not enforce permissions by itself.** A permission filter reads permission data from the copy, which lags the source of truth, and the revoke budget in section 14 is a real exposure window. A design that needs a hard guarantee checks authorisation against the source of truth after retrieval.

The index fails in two opposite directions.

On freshness it fails open. A lagging or half-built index returns fewer results than it should and raises no error, so users see missing content and nobody gets paged. Freshness needs a metric and an alert.

On availability it fails closed, as long as it is treated as derived. Losing the index entirely costs search until a rebuild finishes and costs no data. That holds only if the rebuild path has actually been exercised.

## 18. Interview Use

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why are posting lists sorted? | So two lists intersect in one linear merge. | Two more reasons: neighbouring IDs gap-encode to 1 to 2 bytes, and sorted order makes `next-GEQ` a jump, which skipping and pruning both need. A hash set gives none of the three. |
| How do you find one list among 100M terms? | A sorted term dictionary with an in-memory index over it. | The in-RAM part is an FST: lookup cost is one step per letter, all in memory, disk is read only for the block and the list, and the same structure serves autocomplete. |
| `a AND b` where `a` is rare and `b` is huge. | Intersect the two sorted lists. | Drive from the rare list and `advance` the long one with skip data, so the cost is the short length times one jump. Skips do not help an OR. |
| Rank a billion candidates for `a OR b OR c`. | BM25 over the candidates, keep the top k. | Do not score them. Each term's BM25 contribution is bounded, so Block-Max WAND skips any block whose best possible total is below the current k-th score. Exact top k, and it speeds up as θ rises. |
| Why BM25 over TF-IDF? | It is the modern default. | TF-IDF's term frequency is linear, so stuffing pays; BM25 caps it at `k1 + 1` and corrects for length with `b`. IDF uses corpus-wide counts, which matters once you shard. |
| Define "near real time". | Documents are searchable about a second after indexing. | Three events: translog fsync makes the write durable, refresh makes it searchable, commit puts the segment on disk. Users feel the refresh interval. |
| Relevance flips between runs. Why? | Caching or scoring differences. | IDF is computed per shard, and replicas differ in deleted-document counts. Fix with `dfs_query_then_fetch` and its round trip, enough documents per shard, or one shard for a small index. |
| Segment or shard? | Both are parts of the index. | A segment is local, immutable storage, an SSTable; a shard is the slice one machine owns, and it holds many segments. Merges happen inside a shard. |
| When do you add vectors? | When keyword search misses synonyms. | When an evaluation set proves it on your own queries. Name the costs: recall under selective filters, no explanation of matches, and re-embedding the corpus when the model changes. |

The design problem that uses this note most is [Search Autocomplete](../10-problems/06-search-autocomplete.md). The answer that loses the most ground describes search as "find the matches, then score them", because sections 7 and 8 exist to avoid most of both steps.

## 19. Quick Reference

![The whole index on one page. WRITE: document, analyzer, buffer and translog, refresh, segment, merge. SEGMENT: term dictionary (FST in RAM, term block on disk) leading to a posting list in blocks, plus positions, doc-values, live-docs bitmap and filter bitsets. READ: query, analyzer, term lookup, WAND over BM25, AND filter bitsets, local top-k. SHARDS: coordinator, scatter to one replica per shard, merge global top-k, fetch stored fields.](assets/inverted-index/15-one-page-map.svg)

```text
1  inverted index    word -> sorted doc IDs; a derived copy at 20-50% of the text, rebuildable
2  sorted lists      AND = two-pointer merge, OR = union; sorting also enables gaps and skips
3  analyzer          split, lowercase, stem, per field; query and index must agree
                     changing it means a full reindex
                     posting = doc ID · freq · positions · field · offsets; Lucene .doc .pos .pay .tim .tip
4  BM25              rare words count most (IDF) · repeats cap at k1+1 = 2.2 · length norm b = 0.75
                     TF at f = 1, 2, 5, 20 -> 1.00, 1.38, 1.77, 2.08
                     IDF at 200k of 100M -> 6.21 · "the" at 90M -> 0.11
5  term dictionary   sorted blocks on disk + FST in RAM; lookup = one step per letter
                     the same FST, stopped at a prefix, is autocomplete
6  compression       store gaps, pack 128 per block at the widest gap's bit width
                     4 bytes raw -> 1-2 bytes per posting; page cache ~100 ns vs SSD ~100 µs
7  skips             per-block "last ID" headers; next-GEQ decodes one block
                     drive an AND from the shortest list; skips do not help OR
8  pruning           θ = k-th best score so far; skip anything whose best possible score < θ
                     Block-Max WAND skips whole blocks; exact top k; caps total hit counts
9  phrases           doc intersection, then positions: pos(b) = pos(a) + 1
                     positions are the costliest stream; shingles for hot phrases
10 filters           unscored bitsets, cached per segment, combined with AND
                     doc-values = the forward column for sort, facets, ranges
11 segments          immutable mini-indexes; segment = SSTable, merge = compaction
                     delete = live-docs bit; merge reclaims; never force-merge a live index
12 lifecycle         translog fsync = durable · refresh ~1 s = searchable · commit = on disk
13 shards            shard by document; scatter-gather; slowest shard sets latency
                     IDF is per shard -> dfs_query_then_fetch or enough docs per shard
14 freshness         four budgets: add · update · delete · revoke; revoke tightest
                     rebuild: build new -> validate -> switch alias -> delete old
                     dual writes lose documents; use outbox or CDC
15 hybrid            BM25 or SPLADE + HNSW, fused with RRF 1/(60+rank), cross-encoder on top ~100
                     vectors struggle with selective filters
```

## 20. Related Notes

- [Data Structures for Scale](00-overview.md): where the inverted index sits among the other specialised structures.
- [LSM Trees](../04-storage/04-lsm-trees.md): segments are SSTables and merges are compaction, including the tiered and levelled choice in section 11.
- [Write-Ahead Logging and Crash Recovery](../04-storage/02-write-ahead-logging.md) for the durability mechanism behind the translog.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): the scatter-gather, hot-shard and salting mechanics section 13 applies to search.
- [Search Autocomplete](../10-problems/06-search-autocomplete.md): the full system around the prefix walk in section 5.
- [Bloom Filters](01-bloom-filters.md): another structure that trades exactness for something that fits in memory.

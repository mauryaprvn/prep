# Vector Search Internals

> Companion deep-dive to `embeddings-and-vector-retrieval.md`. That doc taught you the **contract** of a vector index — fuzzy by construction, never says *no*, the embedding model is the schema. This doc opens up the mechanisms underneath: what "close" actually computes, what the index is doing when you call `search(query, k=10)`, and what the three retrieval-layer levers (threshold, re-rank, k) actually move. Written for a software engineer who has built database indexes but never opened a vector one.

## Journey Map

Three short sections, each a stand-alone read.

| Part | What we open up | Why it matters |
| --- | --- | --- |
| **1. How "close" is computed** | Cosine, L2, dot product, and friends | The metric *is* the meaning. Pick wrong and the rest of the stack is wallpapering over it. |
| **2. How "find the nearest" is sped up** | Flat → IVF → HNSW → PQ | Brute force works to a million vectors. After that the index is the entire latency budget. |
| **3. How the retrieval layer adds the "no"** | Threshold θ, cross-encoder re-rank, k tuning | The index never refuses to answer. These are the three levers that *let* you refuse. |

You can read just Part 3 if you only want the operational fix for the doc you came from. You'll get more out of it after Part 1.

---

## Part 1 — How "Close" Is Computed

### "Close in meaning" becomes "close in space"

You have three product descriptions in a catalog. A shopper types *"shoes in red."* Which two products should come back?

A classical inverted index hunts for the exact words *shoes* and *red.* That works when the shopper types the same words your catalog uses. It collapses the first time someone types *"sneakers crimson."* The vector approach is different: every string — query and product alike — gets turned into a list of numbers (a *vector*), and "related" becomes a geometric relationship in the space those numbers live in.

![Three products in a 2D space with a query nearby](assets/vector-search-internals/01-three-products.svg)

The whole field of vector search is two questions stacked. **What does "close" mean numerically?** And **how do you find the closest few without scanning everything?** Part 1 of this doc takes the first question seriously. We'll do the second question in Part 2.

The dimensions in the picture are 2 because that's what fits on a page. Real text embedders produce 768 or 1,024 or 1,536 of them. You cannot visualize those, but every formula in this part still works exactly the same — every operation we'll show is a sum over coordinates, and the math doesn't notice whether the sum is two terms or fifteen hundred.

### Cosine similarity: measuring the angle between two arrows

The most common definition of "close" in text vector search is **cosine similarity.** It asks one question about two vectors: *how aligned are the arrows that go from the origin to those points?*

![Three pairs of vectors at small, medium, and large angles](assets/vector-search-internals/02-cosine-angle.svg)

Two arrows pointing in nearly the same direction get a cosine near +1. Two arrows perpendicular to each other get 0. Two arrows pointing in opposite directions get −1. **The lengths of the arrows do not matter** — only the angle does. That last property turns out to be the whole reason cosine is the default for text.

Here is the formula, with worked numbers on toy 3-dimensional vectors so you can recompute every step by hand.

![Cosine computed step by step on 3D vectors](assets/vector-search-internals/03-cosine-worked.svg)

Three things to read off that picture:

1. **The dot product `a · b`** is just pairwise-multiply-and-sum. It already carries a *lot* of the "are these aligned?" signal — if both vectors have a large positive number in the same coordinate, the product is large and positive there.
2. **The norms `‖a‖` and `‖b‖`** are the lengths of the two arrows. Dividing by them strips out length, leaving only the angle.
3. **The output is a number you can compare** — `0.993` is closer than `0.066`, with no further conversion needed. That number is what the index sorts by.

Now the *why text loves cosine* part, which is the bit most tutorials skip.

When an embedding model encodes a *long* document, the resulting vector tends to have a bigger magnitude (more text, more signal, more arithmetic). When it encodes a *short* one, the magnitude is smaller. If you measured distance with anything that cares about magnitude, the longer documents would systematically rank closer to every query *just because they're long.* Cosine throws that confound away. A two-sentence note about red sneakers can outrank a thousand-word essay tangentially mentioning footwear — because cosine asks *"are these about the same thing?"*, not *"is one a bigger blob than the other?"*

> Cosine is what you reach for when you want similarity to be about **direction in meaning**, not about how much text someone wrote.

That property comes back in Part 2 with consequences for how vectors get stored, so hold onto it.

### L2 distance: measuring the straight-line gap

The other metric that appears in almost every vector library is **L2 distance**, also called Euclidean distance. It is the formula your high-school geometry teacher would recognize: the straight-line gap between two points.

![L2 measures the straight-line gap between tips; cosine measures the angle from the origin](assets/vector-search-internals/04-l2-vs-cosine.svg)

The same two arrows give different *kinds* of answer under the two metrics:

- **L2** asks *"how far apart are the tips?"* — small number = identical, big number = far. It can be any non-negative real.
- **Cosine** asks *"what angle do the arrows make?"* — output is bounded in `[-1, +1]`, and bigger is more similar.

Engineers coming from classical systems often expect these to be interchangeable and are surprised that they're not. Two vectors can be very far apart by L2 (one short, one long, pointing roughly the same way) and very close by cosine (because of that "roughly the same way"). The metric is not a stylistic choice — **it is a definition of similarity**, and the index will rank differently under each.

There's one elegant case where they collapse to the same thing, and it's the case most production systems quietly arrange to be in.

### Normalize, and the two metrics become one

Take any vector and divide every coordinate by the vector's length. The result has length exactly 1. Geometrically, you've moved the tip onto a sphere of radius 1 centered at the origin. This is called **normalizing** the vector, or **L2-normalizing** when you want to be explicit about which norm you're dividing by.

![Vectors projected onto the unit sphere; the L2 chord matches the cosine angle](assets/vector-search-internals/05-unit-sphere.svg)

When *both* vectors lie on the unit sphere, an algebraic identity kicks in:

```text
   ‖a − b‖² = ‖a‖² + ‖b‖² − 2·(a · b)
            = 1 + 1 − 2·(a · b)            (because ‖a‖ = ‖b‖ = 1)
            = 2 − 2·cos(a, b)              (because (a · b) = cos when both are unit)
```

Translation: on the unit sphere, **L2 distance and cosine similarity rank the same pairs the same way.** If `cos(q, x) > cos(q, y)`, then `‖q − x‖ < ‖q − y‖`. The two metrics produce identical top-k lists.

This is why almost every modern text embedder returns *already-normalized* vectors, and why vector databases often let you pick "cosine" or "inner product" or "L2" as a configuration knob without you having to care: behind the scenes they pick whichever one is fastest on the hardware and the ranking is the same. (The reported *score* differs, but the order does not.)

> The practical rule: **normalize on ingestion, then use whichever metric your index implements fastest.** If you skip normalization, the choice of metric starts changing your rankings, and you will spend a frustrating week chasing the bug.

### The metric zoo (briefly)

A few other distance functions show up in the wild. You will rarely use them for text, but it pays to recognize them when you see them in a config file.

| Metric | Formula (intuition) | Output range | When you see it |
| --- | --- | --- | --- |
| **Cosine similarity** | angle between arrows | `[-1, 1]`, higher = closer | Default for text. The metric in this doc. |
| **L2 (Euclidean)** | straight-line distance | `[0, ∞)`, lower = closer | Identical to cosine on unit vectors. Faster on some hardware. |
| **Dot product** | sum of pairwise products | `(-∞, ∞)`, higher = closer | Used when vectors carry learned magnitudes (recommendation systems, two-tower retrieval). Pick this when the embedder *intentionally* uses length to encode importance. |
| **Manhattan (L1)** | sum of absolute differences | `[0, ∞)`, lower = closer | Sometimes shows up in tabular embeddings. Rare for text. |
| **Hamming** | number of differing bits | `[0, B]`, lower = closer | Binary vectors only (image hashes, deduplication, very fast scans). |

The mental model: **cosine is the default for text. L2 is its identical twin on normalized vectors. Dot product is what you use when the embedding was designed to make magnitude meaningful. Hamming is for binary codes.** Anything else is an edge case worth a separate conversation.

We have a definition of "close." Now we need a way to find the closest few without comparing the query to every vector in the database. That's Part 2.

---

## Part 2 — How "Find The Nearest" Is Sped Up

### The brute-force baseline

The most honest possible vector search is to compute the distance from the query to *every* stored vector, sort the results, and return the smallest k. There is no approximation, no heuristic, no index — just a loop.

![Brute-force: compute distance against every stored vector](assets/vector-search-internals/06-brute-force.svg)

The cost is `O(N · d)` per query: `N` vectors, each `d` dimensions. At a million vectors of 1,536 floats each, that's about 1.5 billion multiplications per query. In tight numeric C (or with SIMD on modern CPUs) this runs in about 50 ms. In a vector database that does this honestly, latency scales perfectly linearly with corpus size: 10M vectors → 500 ms, 100M → 5 s, 1B → 50 s. The shape of the function is the same; the constant is whatever your hardware can do per cycle.

For corpora under about a million vectors, **brute force is the right answer.** The cleverer indexes below add complexity in exchange for cutting that linear scan, and the complexity is not free — it costs memory, build time, and (the part teams routinely underestimate) some accuracy. Under a million you don't need to pay it.

Above a million, you do. The next three structures are the production-grade tools for cutting the scan. They attack it differently — partition the space, build a navigable graph, compress the vectors — and they compose with each other.

### IVF: divide the space into neighbourhoods

The idea is one a database engineer will recognize instantly: **partition the data so the query only has to look at a small slice.** A classical B-tree divides keys into ranges; an IVF index divides *vectors* into *cells*.

![IVF partitions the space into cells; queries visit only a few](assets/vector-search-internals/07-ivf-cells.svg)

**Build phase (offline, once per corpus):**

1. Run **k-means clustering** on the entire corpus to produce `N` centroids. Each centroid is a vector of the same dimension as the originals; it represents the "average" of a cluster. Typical `N` is `√(corpus_size)` — for 10M vectors, about 3,000 centroids.
2. For every vector in the corpus, find its nearest centroid and file it under that centroid. The result is `N` buckets, each holding a few thousand vectors.

**Query phase:**

1. Compute distance from the query to every *centroid* (cheap — there are only `N` of them).
2. Pick the `nprobe` nearest centroids. (`nprobe` is the knob, typically 1–32.)
3. Brute-force the query against the vectors in those `nprobe` buckets only.

```text
       cost per query:  O(N + nprobe · (corpus / N) · d)
                          ↑           ↑
                          centroid    only the chosen cells
                          scan        get a full scan
```

For 10M vectors with `N = 3,000` and `nprobe = 8`, that's 3,000 centroid distances plus about 27,000 vector distances — instead of 10M. Two orders of magnitude faster. The cost: **some near-edge vectors live in the "wrong" cell** (their true nearest neighbours might be in a neighbouring cell you didn't probe), so recall is no longer 100%. Raising `nprobe` recovers recall and burns latency. That's the knob.

The IVF mental model: *"k-means up front so the query only has to scan a few neighbourhoods instead of the whole city."*

### HNSW: a skip list for vectors

Where IVF partitions space, **HNSW** (Hierarchical Navigable Small World) builds a *graph* of vectors and lets the query walk it. If you've seen a skip list — the data structure where higher levels skip more keys, letting you binary-search-by-hopping — HNSW is the same idea applied to vectors.

![HNSW: descend layer by layer, hopping greedily toward the query](assets/vector-search-internals/08-hnsw-layers.svg)

**Build phase:**

1. Every inserted vector is assigned a random *maximum level* drawn from a geometric distribution (most get level 0, some get level 1, very few get level 2, vanishingly few get level 3, …). The result is a tower: many vectors at the bottom layer, exponentially fewer at the top.
2. At each level the vector appears in, it gets connected to its `M` nearest neighbours in that layer's graph. The bottom layer contains every vector and has dense local connectivity. Higher layers contain progressively fewer vectors but with longer-range edges.

**Query phase (the walk):**

1. Start at the entry point of the top layer.
2. Greedy step: among the current node's neighbours, jump to the one closest to the query. Repeat until no neighbour is closer than the current node.
3. Drop one layer down, using the current node as the new starting point.
4. Repeat until you've finished the bottom layer's greedy walk.
5. The last few nodes visited are your top-k.

The two knobs:

| Knob | What it does | Tradeoff |
| --- | --- | --- |
| **`M`** | Edges per node | Higher M → denser graph → higher recall, more memory, slower build |
| **`efSearch`** | Candidates kept in the priority queue during the walk | Higher → more thorough walk → better recall, higher latency. Tuned *per query*. |

HNSW gives the best query latency of any structure in this doc at million-to-hundred-million scale — typically 1–5 ms per query at high recall. But it pays for that in three ways: very high memory (you're storing the graph *and* the raw vectors), expensive builds (hours for tens of millions), and **the graph quality degrades under heavy inserts.** A corpus that flips over by 5% will quietly lose recall until you do a full rebuild. Most teams discover this the wrong way.

### PQ: lossy compression that preserves ranking

The third structural trick is orthogonal to the previous two. IVF and HNSW reduce *how many* distance computations you do. **Product quantization** reduces *the cost of each one* — by replacing the raw vectors with tiny codes that approximate them well enough to rank.

![Product quantization: split, look up in codebooks, store IDs](assets/vector-search-internals/09-pq.svg)

The mechanism, in four moves:

1. **Split** each `d`-dimensional vector into `M` consecutive subvectors. For `d = 1536, M = 8`, each subvector is 192-dim.
2. **Train** one codebook per slice by running k-means *on the subvectors of that slice only* across the whole corpus. Use 256 centroids per codebook (so the ID fits in one byte).
3. **Encode** a vector by replacing each of its subvectors with the ID of its nearest centroid in that slice's codebook. A 1,536-dim float32 vector (6,144 bytes) becomes 8 byte-IDs (8 bytes).
4. **Query** by precomputing a small lookup table: for each slice, the distance from the query's subvector to every centroid in that slice's codebook (256 floats). A vector's approximate distance is now `M` table lookups and `M` adds.

The compression ratio is dramatic. 100 million 1,536-dim vectors as raw float32: ~600 GB. The same corpus as PQ codes with `M = 16`: ~1.6 GB. You go from "needs a fleet of memory-optimized machines" to "fits on a laptop." You pay a few points of recall — typically 5–10 — because the codes are lossy. Whether those points matter is a workload question and lives in `evals.md`.

PQ is rarely used alone. It composes:

- **IVF-PQ**: IVF picks the cells; PQ scores the vectors inside them. The combination is what most petabyte-scale systems (FAISS at Meta, Vespa, Milvus) actually deploy.
- **HNSW-PQ**: HNSW for the navigation graph, PQ for the per-vector storage. Used when you want HNSW's latency *and* PQ's memory profile.

### Putting the three together

The decision is two questions stacked.

```text
                       how many vectors do you have?

      < 1M ───────►  Flat. Don't overthink it. 50 ms per query, perfect recall.
      1M – 50M ───►  IVF or HNSW.  Pick by write pattern below.
      50M – 1B ───►  HNSW or IVF-PQ.  Pick by memory budget.
      > 1B ───────►  IVF-PQ (or a sharded variant). Memory is the constraint that wins.

                       what is the write pattern?

      batch / nightly ───►  HNSW is fine. Rebuild during the window.
      heavy streaming ───►  IVF tolerates churn; HNSW degrades.
      append-only forever ─►  Flat or IVF; HNSW only if you accept periodic full rebuilds.
```

The third question — *what is your latency budget?* — collapses to: HNSW < IVF-PQ ≈ IVF < Flat, and the gap between any two adjacent rungs is about 10×. Most teams design backwards from a latency SLA, find the cheapest structure that fits, then verify recall on a labeled set.

> The mistake to avoid: picking HNSW for the prototype because the benchmark blog post used HNSW, then discovering at 50M vectors that you cannot rebuild the graph inside your nightly window and your inserted-since-rebuild docs are quietly under-recalled.

We now have a `search(query, k=10)` call that returns the *approximately* nearest k vectors in milliseconds. Approximate, fuzzy, and — as `embeddings-and-vector-retrieval.md` hammered on — **always returns exactly k, regardless of whether any of them are any good.** Part 3 is where the retrieval layer above the index earns its keep.

---

## Part 3 — How The Retrieval Layer Adds The "No"

### The three levers, and which one does what

When the parent doc said the retrieval layer must *"add a distance threshold, re-rank top-k with a cross-encoder, lower k,"* it listed three operational moves without saying which problem each one solves. They are not interchangeable. Reach for the wrong one and you'll save some tokens without improving precision, or move recall in the wrong direction without realizing.

![Lower k vs distance threshold vs cross-encoder rerank, side by side](assets/vector-search-internals/10-three-levers.svg)

Read the picture in the order it shows.

**Lever 1 — Lower k.** "Ask for fewer results." This is most engineers' first instinct because they're translating from SQL: *"if I ask for `LIMIT 1` instead of `LIMIT 10`, surely I get only the best one?"* But the vector index is not filtering — it's *ranking by distance and returning the top of the ranking.* If the top of the ranking is wrong, asking for fewer items just gives you fewer wrong items. Lowering k saves prompt tokens. **It does not improve precision.**

**Lever 2 — Distance threshold.** "Reject anything whose similarity is weaker than θ." This is the lever that actually gives the retrieval layer the ability to say *no.* You set a similarity bar (call it θ, "theta"); if no result clears the bar, the retrieval function returns an explicit `NOT_FOUND` to its caller instead of returning low-quality matches. The downstream model sees the absence of context and declines to answer, instead of confidently summarizing distractors into a wrong answer. This is the move the parent doc called "the actual fix."

**Lever 3 — Cross-encoder re-rank.** "Take the top 50 from the index, then have a second, smarter model score every (query, doc) pair jointly." This is a precision lever from a different direction — it doesn't filter, it *reorders.* When the right answer is somewhere in the top 50 but ranked 17th (because the first-pass embedding model misjudged it), a cross-encoder typically pulls it up to #1.

The next two beats open levers 2 and 3 properly. Lever 1 we are done with — it has the job it has.

### Distance threshold, opened up

The threshold is a single number, but the work behind it is the work that makes vector retrieval production-grade. We need to answer: *what value of θ, and how do I know?*

The answer is never *"pick something that sounds reasonable."* Cosine similarities are not calibrated probabilities — a `0.8` on one embedding model might be the same quality as a `0.6` on another. You discover the right θ empirically, on a labeled set you built from real queries.

**Step 1: Build the labeled set.** A few hundred `(query, expected_relevant_doc_ids)` pairs sampled from real production logs, with a human marking which document(s) actually answer each query. Yes, this is grunt work. There is no way around it. The labeled set is the same artifact `evals.md` uses for everything downstream, so build it once.

**Step 2: Sweep θ and record what happens.** Run every query through the retriever with no threshold. For each query, record the similarity scores of the *true* matches (the doc IDs your humans marked) and the *false* matches (everything else the retriever returned). Now imagine cutting at different values of θ and ask: at this cut, what fraction of true matches survive (*recall*) and what fraction of survivors are actually true (*precision*)?

**Step 3: Plot, pick the elbow.**

![Precision and recall curves crossing as theta increases](assets/vector-search-internals/11-threshold-plot.svg)

The two curves move in opposite directions. Crank θ up: you reject more results, so the survivors are higher-quality (precision goes up) but you start losing real matches that scored just below θ (recall goes down). Crank it down: more matches survive (recall goes up) but more junk does too (precision goes down).

You pick θ at the *elbow* — usually defined as the smallest θ where precision crosses some bar (say 0.85) before recall has fallen off a cliff. In the example plot, θ ≈ 0.78 gets you 88% precision at 82% recall, which is a tradeoff most teams would take.

**Step 4: Re-measure on a schedule.** The elbow drifts. Two reasons:

- The *corpus* changes — new documents, new domains, deprecated docs. The distribution of "what's in the index" shifts.
- The *query distribution* changes — a product launch, a new persona of user, seasonal spikes. The distribution of "what people ask" shifts.

A θ that worked last quarter may quietly stop working. The labeled set becomes a living artifact; tune θ when an eval run shows the curve has moved.

This is the entire content of the parent doc's line *"The actual fix is a distance threshold: return the top-k whose similarity exceeds θ."* The fix is one line of code (`if score < theta: drop`). Everything around it — labeled set, sweep, elbow pick, re-measurement — is the work that makes the line correct.

### Cross-encoder re-rank, opened up

Lever 3 attacks precision from a different angle, and it needs one new mental model: the difference between a *bi-encoder* and a *cross-encoder.*

![Bi-encoder reads query and doc separately; cross-encoder reads them together](assets/vector-search-internals/12-bi-vs-cross.svg)

**Bi-encoder** is what's behind every vector index in this doc. The query and the document are *each independently* embedded into a vector, and the similarity is a simple math operation on those two vectors (cosine, dot, etc.). The model never sees them in the same forward pass. That separation is what lets you precompute every document's vector once and store it — the query just needs one embedding call at search time. It's what makes vector search fast.

But that separation is also the source of the bi-encoder's blind spots. The embedding for a document was computed *without knowing what query it would face.* It has to summarize the document in a way that's useful for *every possible future query.* That summary loses information. Polysemy ("Apple" the company vs the fruit), negation ("does not support TLS 1.3"), and fine-grained literal overlap ("error E_AUTH_4031") are the categories that pay the price.

**Cross-encoder** is a different architecture entirely. It reads the query and the document *together* in a single forward pass — typically `[CLS] query [SEP] document` — and emits a single relevance score. Because the model sees both texts together, every attention layer can let the query and document influence each other. It catches the things the bi-encoder loses.

The price is the inverse of what makes bi-encoders fast: **you cannot precompute anything.** You have to run the model on every (query, doc) pair at query time. For a corpus of a million docs, scoring every pair would be billions of model calls per query — impossible.

The pattern that makes the cross-encoder usable is the two-stage retriever:

```text
   bi-encoder over 1M docs   →   top 50 candidates    (cheap, fast)
   cross-encoder over 50     →   top 5 reranked       (slow, but only 50 pairs)
```

The bi-encoder handles scale; the cross-encoder handles quality. The bi-encoder's job is *"don't lose the right answer from the top 50"* — a job recall is good at. The cross-encoder's job is *"of these 50, which is actually best?"* — a job precision is good at. The total cost is dominated by 50 cross-encoder calls per query, typically 20–80 ms with a modern reranker — far less than the model call that follows.

On public benchmarks, the quality jump from "bi-encoder top 5" to "cross-encoder reranked top 5 out of 50 bi-encoder candidates" is large — moving NDCG@5 by 10–30 points is common. In production it is often the difference between *the right chunk is somewhere in our top 20* and *the right chunk is the first one we hand the model.*

### The whole pipeline, one picture

Combine everything from Parts 1, 2, and 3, and a production retrieval pipeline looks like this:

![End-to-end pipeline: hybrid retrieval, fusion, threshold, rerank](assets/vector-search-internals/13-full-pipeline.svg)

Read top to bottom:

1. **The query splits in two.** Send it to a classical inverted index (BM25 or equivalent) *and* embed it for the vector index. They are good at different things; running both costs about 2× the infrastructure and catches a class of queries each one alone would miss. (The hybrid argument is in the parent doc.)
2. **Both retrievers return their top-k.** BM25 returns documents that share *literal tokens* with the query. The vector index returns documents that are *semantically close* in embedding space.
3. **Reciprocal Rank Fusion** combines the two ranked lists into one, weighted by rank rather than raw score (because BM25 scores and cosine similarities live on incomparable scales).
4. **The distance threshold** is applied to the fused top score. If it doesn't clear θ, the function returns `NOT_FOUND` and the model downstream declines to answer.
5. **The cross-encoder** reorders the survivors by reading each (query, doc) pair together.
6. **The top-N reranked chunks** are handed to the model with citations.

The contract that comes out of this pipeline is what the parent doc was after: a retrieval function that *says no when nothing's good enough, picks the right thing when something is, and never confidently summarizes distractors.*

### Closer: the staff-level checklist

Six things to carry into a design review:

1. **Pick the metric on purpose.** Cosine for text, by default. Normalize on ingestion so L2 and cosine agree. Use dot product only when the embedder intentionally encodes magnitude.
2. **Pick the index by corpus size first.** Flat under 1M. IVF or HNSW from 1M to 50M. IVF-PQ beyond that or when memory binds. Re-pick when any of (size, latency, write pattern) shifts an order of magnitude.
3. **Lowering k is a token-saving move, not a quality move.** If precision is the problem, the lever is the threshold or the cross-encoder, not k.
4. **The threshold is the *only* mechanism that lets the retrieval layer say *no.*** Tune it on a labeled set. Re-tune on a schedule. The labeled set is also your eval.
5. **Hybrid + rerank is the default shape of a serious retrieval pipeline.** Pure vector + top-k is the demo. The cross-encoder is cheap relative to the model call it precedes.
6. **The full pipeline is auditable end-to-end.** Log the query, both retrievers' top-k, the fused ranks, the threshold decision, the cross-encoder scores. When recall regresses, the log shows where.

The mechanisms in this doc don't make vector search less fuzzy by construction — the index still doesn't know what *no* means. But they give you the levers to add *no* yourself, calibrate them to your data, and verify that the calibration still holds.

> You came in wanting to know how the index works. Leave knowing that the index is the easy part — and the work that turns a vector database into a *retrieval system* lives in the layer above it.

### Where this hands off

| Next read | What it adds on top of this doc |
| --- | --- |
| `embeddings-and-vector-retrieval.md` | The design contract for the retrieval system. This doc is its mechanism layer. |
| `rag-retrieval-augmented-generation.md` (under `markdown/ai/`) | The full RAG pattern: chunking, indexing, retrieval, prompt assembly, citations. |
| `evals.md` | The labeled set in Part 3 is the eval. Where it gets formalized, versioned, and run on every change. |
| `hierarchical-memory-implementation.md` | The vector index in this doc is the *long-term memory store* in that one. |
| `context-window-economics.md` | The retrieved chunks here flow into the RAG slot there. Budget interacts with k and threshold. |

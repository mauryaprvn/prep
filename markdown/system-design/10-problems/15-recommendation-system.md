# Recommendation System (TikTok, YouTube, Pinterest)

Maya opens Home in Pixie at noon. The [news feed](02-read-heavy-feeds.md) finds posts from the 300 accounts she follows. It also asks for posts from accounts she doesn't follow. Pixie can recommend about 200 million posts from the last 48 hours, and it has 150 ms to choose up to 500 of them. It then ranks up to 500 posts from both groups for her new list.

![Pixie goes from 200 million posts to 2,000 candidates and then 500. The feed adds 500 followed posts, ranks up to 500, saves 200 and shows 25 on each page.](assets/recommendation-system/01-stages.svg)

Maya doesn't follow the authors of the three posts used below: `p938` by kofi, `p941` by omar and `p944` by ines, who joined Pixie today. Her new list is `L77`. Names such as `r42` are **releases**, which are versions of models and the files they need.

## 1. Why ranking happens in stages

Suppose one GPU can score 400,000 posts a second with the main model. Scoring all 200M posts for 100K new lists a second would need about 50 million GPUs. Cheaper stages first find posts the main model might rank highly. Pixie then needs to score 500 posts for each list, which takes 125 GPUs before any spares.

A common first design predicts clicks and saves one list for each viewer every day. Those lists miss today's posts and the viewer's latest actions. They also learn mostly from posts the system already chose, so many new posts never get a chance.

The hardest failures don't cause errors. A training job might use a like count from after the post was ranked. A viewer vector from one model version might be compared with post vectors from another. The service still returns posts, but the test results or recommendations are wrong.

> [!IMPORTANT]
> Use matching model, data and index versions for each request. Train on the feature values used when the post was ranked, then add what the viewer did later. Recommending a post never gives someone permission to see it.

Use this design when a system chooses a few items for each person from a catalog too large to score, then learns from what they do. If everyone gets the same results, use [top-K counting](13-counters-and-analytics.md). If items come only from accounts people follow, use the [news feed](02-read-heavy-feeds.md). If people type what they want, start with search and an [inverted index](../09-specialized-structures/03-inverted-index.md).

## 2. Requirements

### Functional requirements

- Find posts Maya may like from accounts she doesn't follow.
- Rank them with posts from accounts she follows.
- Give new viewers useful results, and give new posts a chance to be shown.
- Let viewers choose **Not interested** for a post, author or topic.
- Record what was shown and what people did, so new models can be trained and compared.
- Support experiments and quick rollbacks.

### Non-functional requirements

| Requirement | Target |
| --- | --- |
| Recommended posts | Up to 500 before the feed's 150 ms deadline. The feed leaves them out if they're late. |
| Ranking | A 300 ms deadline, inside the feed's 350 ms for filtering and ranking. |
| New posts | 95% can be found within 2 minutes of being approved for recommendations. |
| Viewer actions | Views and likes can affect a new list within 1 minute at p95. Blocks, mutes and Not interested apply to the next request. |
| Removing a post from recommendations | The feed's final check stops showing it as a recommendation within 5 s, unless a region is cut off. The search index stops returning it within 1 minute at p95. |
| Safety | Don't recommend a post until both the post and its author are approved. |
| Failures | Return useful results from the sources that finished. If ranking fails, the feed shows posts from followed accounts, newest first. |
| Data | Keep training logs for 30 days. Agree on deletion and retraining rules with the privacy team. |

### Clarifying questions (S5)

| Ask | Assume here | What the answer changes |
| --- | --- | --- |
| What can be recommended, and how quickly does it change? | 200M posts, replaced every 48 hours | It sets the size of the index and how often it changes. |
| What should improve? | More people return within 28 days, without more hides or reports | It decides what the models predict and how experiments are judged. |
| How quickly should results respond to the viewer? | Within 1 minute | It decides whether viewer vectors are made for each request or in advance. |
| What can't be recommended? | Unapproved and private posts, and anything the viewer has blocked, muted or rejected | It decides where the checks run. |
| How much can we show at random? | 1% of posts shown | It limits how quickly Pixie can learn about new posts. |
| What data can we keep? | Training logs for 30 days | It affects features, retraining and deletion. |

### Out of scope (S4)

- Ad auctions, budgets and billing.
- The models that decide whether content is allowed. This design uses their decisions.
- Suggesting accounts to follow, which depends more on connections between accounts.
- Deciding which notifications to send. [Notification System](10-notification-system.md) delivers them.
- Building a training platform or vector database. Use existing tools unless tests show that they can't meet the requirements.
- Continuous online training and reinforcement learning in the first version. Start with reliable logs, daily models and experiments.

## 3. Sizing (S2)

Use the traffic from the feed note. People load 9B pages a day, and one in three starts a new list. That's 3B lists a day, or about 35K/s on average and 100K/s at peak. People create 500M posts a day, so there are 1B posts from the last 48 hours. Assume 20% can be recommended.

```text
posts that can be recommended   1B × 20%           = 200M
new posts that can be used      100M a day         ≈ 1.2K/s on average, 3.5K/s at peak
main model scores at peak       100K × 500 posts   = 50M/s
```

### The vector index

The index uses 128 numbers to represent each post. Storing each number as one byte takes 128 bytes. An HNSW graph with `M = 16` adds about 128 bytes for links, and ids and filters add 32 bytes:

```text
one post         128 + 128 + 32 bytes   = 288 bytes
200M posts       200M × 288 bytes       ≈ 58 GB
working space    58 GB × 1.3            ≈ 75 GB
```

The graph estimate comes from the Faiss formula for HNSW, `4d + 8M` bytes for each vector. Here, the vectors take `d` bytes because their numbers are stored as bytes. Links above the graph's bottom layer and other small costs come out of the working space. That space also covers up to 6 extra hours of posts and the next segment while it's built (section 6). [Faiss index guide](https://github.com/facebookresearch/faiss/wiki/Guidelines-to-choose-an-index)

Assume a load test shows that each full copy handles 1,000 searches a second at the target accuracy. At peak, Pixie needs 100 copies. For any two of three zones to handle that traffic, it needs 50 copies in each zone, or 150 in total. That's about 11 TB for one release. During a change, each server holds two releases and needs about 150 GB, so the total is about 22.5 TB. Each copy still fits on a server with 256 GB of memory.

### Ranking

Assume a load test shows that each GPU scores 400K posts a second within the deadline. The peak needs 125 GPUs. If two of three zones can handle it, each zone needs 63. With four GPUs in each server, that rounds up to 16 servers in each zone. The total is 48 servers with 192 GPUs.

Both limits are only for planning. They depend on the model, accuracy, hardware and batch size. Replace them with results from your own tests.

### Features

Each viewer has a 16 KB row of features. One copy for 300M daily viewers takes 4.8 TB. The recommendation and ranking services each load it, so they read 3.2 GB/s in total at peak.

The main model also needs a row for each of the 500 posts. If each row is 128 bytes, loading them remotely needs 50M row reads a second and 6.4 GB/s. It also makes each ranking request wait for many small reads. Instead, each ranking server can keep rows for all 1B posts from the last 48 hours:

```text
post rows        1B × (128 bytes + about 24 for the map)   ≈ 152 GB per server
changed rows     5M every 30 s × 72 bytes                  ≈ 12 MB/s per server
all servers      12 MB/s × 48                              ≈ 0.6 GB/s
```

The example update is 72 bytes because it contains only a post's id and changed values. Local rows use about 11 times less bandwidth than remote reads. They use more memory, and each server must keep them up to date. Use remote reads if posts change so often that sending every update costs more.

### Training logs

People see up to 225B posts a day, or about 75 for each list. Saving every feature would take too much space, so choose 1% of lists using a hash of the list id. This keeps all of the posts shown from a selected list:

```text
training rows    225B × 1%              = 2.25B a day
post features    2.25B × 128 bytes      ≈ 0.29 TB a day
viewer features  30M lists × 16 KB      ≈ 0.48 TB a day
exploration pools                       ≈ 0.14 TB a day
30 days          0.91 TB × 30           ≈ 27 TB, before copies and compression
```

Each of the eight pages in a saved list has a one-in-four chance of an exploration slot (section 9), so a list has two on average. For the 1% of lists, also save the pool for each slot. That's 60M slots a day, each with up to 100 posts. At 24 bytes for each post's id and the values used to choose it, this takes about 0.14 TB a day.

For every other list, save only the chosen post, the method and its probability. At 64 bytes each, all 6B choices take about 0.4 TB a day, or 12 TB for 30 days. Saving the pool for every list would take about 14 TB a day.

## 4. APIs and data model

### APIs

| Interface | What it does |
| --- | --- |
| `Recommend(viewer, context, exclusions, limit, deadline)` | Returns up to 500 posts, with each post's source and retrieval release. Up to 100 are new posts for exploration. Exclusions include followed, blocked and muted accounts, Not interested choices, the seen filter and recently seen ids. |
| `Rank(viewer, list_id, candidates, explore_pool, context, deadline)` | Returns up to 200 posts in order, with their sources. It records the values and releases it used. |
| `POST /v1/impressions` | Saves when any part of a post first appears, and when at least half has been on screen for one second. The second event counts as seen. Each event has its own id, plus a list id, post id, time and position. |
| `POST /v1/outcomes` | Saves likes, comments, hides and viewing time with the same ids. The service that handles a like still saves it. |
| `POST /v1/not-interested` | Saves Maya's choice about a post, author or topic before it succeeds. The choice becomes part of her viewer record. |

The feed service creates a random list id before it requests recommendations. It includes the id with each Home page. Events need the list id, because Maya may see the same post in several places. Without it, a like could be matched with the wrong list.

### Source of truth

| Record | Key and contents |
| --- | --- |
| Recommendation status | The post and account records each store `unknown`, `allowed` or `blocked`, with a version. Both must be `allowed`. |
| Not interested choice | `(viewer_id, target_type, target_id)` |
| Served list | `list_id`: viewer, time, experiment, releases, posts, sources, positions and scores. It includes features and exploration pools for 1% of lists, and the choice and probability for every exploration slot. |
| Viewer event | `event_id`: list, post, viewer, type and event time |
| Release | `release_id`: model files, checksums, feature format, training dates, test results and state |

The post and account databases own the recommendation status. The graph database stores Not interested choices. If a served list isn't logged, Pixie can't recreate the values it used. Return the results anyway, but don't train on or evaluate that list. Compare joined impressions with all impressions, and alert if too many are missing. Check whether losses are higher during busy periods, because they could make the data less representative.

### Derived data

| Copy | What it holds | How it's replaced |
| --- | --- | --- |
| Viewer features | Recent actions, interests and interactions with authors | Replay viewer events |
| Post features | Author, language and counts over recent time windows | Load a snapshot and replay updates |
| Post vectors and index | A vector for each post and release, plus the search index | Make the vectors and index again |
| Training examples | One row for each `(list_id, post_id)`, with served values and outcomes | Join served lists and events again |

This is only possible while the source data is available. Keep a versioned copy or snapshot of anything a rebuild needs, within the agreed time limits.

## 5. High-level design

![The feed service gets recommendations and ranks posts. Events from the app update features and create training examples. New releases must pass tests before they serve viewers.](assets/recommendation-system/02-architecture.svg)

### Serving a list

These steps match the top half of the figure:

1. The feed service loads Maya's viewer record. It sends the accounts and topics to leave out, the seen filter and list id `L77`.
2. The recommendation service loads her features and chooses an index replica. It makes her viewer vector with the same release as that replica.
3. It searches several sources at the same time and removes excluded and duplicate posts. A small model chooses up to 400 of the rest. Up to 100 new posts stay in a separate exploration pool, so the result has at most 500 posts.
4. The feed adds up to 500 posts from followed accounts. It removes posts Maya can't see or has already seen, then uses a fast score to choose up to 500 to rank. It filters the exploration pool too, but keeps it separate.
5. The ranking service loads the features and predicts what Maya might do with each post. It orders the posts, fills any exploration slots, records what it used and returns up to 200.
6. The feed saves the list and checks its posts again before returning each page.

### Learning from results

These steps match the bottom half:

1. The app reports which posts appeared on screen and what Maya did.
2. One job uses these events to update features. Another joins them with the served values to make training examples.
3. Retrieval models train daily. The ranking model also trains daily and can have smaller hourly updates.
4. A release must pass data, replay, accuracy and load tests before it's given to a small group of viewers.

### Latency budget

| Recommendation step | Deadline | Ranking step | Deadline |
| --- | ---: | --- | ---: |
| Load viewer features | 15 ms | Load features | 40 ms |
| Make the viewer vector | 15 ms | Wait for a batch | 20 ms |
| Search all sources | 60 ms | Score posts | 120 ms |
| Filter and choose posts | 25 ms | Choose the order | 20 ms |
| **Total** | **115 ms** | **Total** | **200 ms** |
| **Left from 150 ms** | **35 ms** | **Left from 300 ms** | **100 ms** |

The remaining time covers network delays, queues and other work. These are deadlines for each step, so measure p99 for each full request. The sources run in parallel. Each stops after 60 ms, and the service uses any results it has.

## 6. Finding candidates

### Using several sources

One source can't cover every kind of viewer and post. Pixie uses four:

| Source | Limit | Why it's useful |
| --- | ---: | --- |
| Posts near Maya's vector | 1,000 | Finds posts that match her activity, including new ones. |
| Posts similar to ones she recently liked | 600 | Uses people who liked both posts and similar post content. It can respond to one new interest. |
| Popular posts in her language and region | 300 | Works for new viewers and when other sources fail. |
| Exploration pool | 100 | Gives new posts a chance to be shown. Section 11 explains how. |

That gives up to 2,000 posts before duplicates are removed. Vector similarities and popularity scores use different scales, so don't sort by their raw values. Give each source a limit, then use a small model to compare the first three. Instagram's first-stage ranker learned to predict which posts its larger second-stage ranker would put at the top. [Instagram Explore](https://engineering.fb.com/2023/08/09/ml-applications/scaling-instagram-explore-recommendations-system/)

New viewers have few actions to learn from. Start with their language, region and chosen topics, then use popular posts and exploration. A new post like `p944` can be found before anyone has liked it, because its vector is based on its content and author.

### Making viewer and post vectors

A **two-tower model** has one part, or tower, for viewers and another for posts. Each makes a vector. During training, a viewer's vector moves closer to posts the viewer engages with and farther from other posts. Pixie makes post vectors in advance and a new viewer vector for each request. Finding candidates then becomes a search for nearby vectors.

The two towers run separately, so neither can use a feature about this exact pair. One example is how often Maya likes omar's posts. The ranking model can use that feature because it sees both Maya and the post.

Training often uses other posts in the same batch as negative examples. Popular posts appear more often, so the model can push them down too much. A correction based on how likely each post is to be sampled helps with this. Google described one version in its [2019 retrieval paper](https://research.google/pubs/sampling-bias-corrected-neural-modeling-for-large-corpus-item-recommendations/). Newer work has refined it, so compare the options in your own tests.

Use actions up to one point in time to predict what the viewer does next. Randomly holding back an action can reveal activity from after the event you're predicting. YouTube got better A/B test results by predicting future watches. It also used a fixed number of examples from each viewer, so very active people didn't control the training. [YouTube's 2016 paper](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/45530.pdf)

### Searching posts that change quickly

![New approved posts go to a live segment. Every six hours it's sealed. A search checks every segment, and a segment is dropped when all its posts are over 48 hours old.](assets/recommendation-system/03-index-segments.svg)

**HNSW** links nearby vectors in a graph and searches only part of it. Pixie adds about 100M posts a day, so about half of the posts in the index change each day. Some HNSW libraries have limited delete support, and the Faiss version can't remove vectors. Even where deletes are supported, frequent changes can leave unused space and make searches less accurate.

Split the index by approval time:

1. Add approved posts to a live HNSW segment.
2. After 6 hours and about 25M posts, seal it and start another.
3. Search every segment, combine the results and keep the 1,000 closest posts. Remove posts that were created more than 48 hours ago.
4. When all of a segment's posts are more than 48 hours old, drop the whole segment.

There are up to eight sealed segments plus the live one, so each request makes up to nine searches. Longer segments need fewer searches, but old posts stay in memory longer. Choose the length by testing search time, accuracy and memory. A post that's approved late keeps its original creation time. It stops appearing 48 hours after it was created, even though its segment stays until the newest post in it is that old.

To delete or block a post, add its id to a small set that each search checks. It can be removed when every segment that might contain the post has been dropped. If a replica restarts, load both the segments and this set before it handles requests. The feed's final check covers the time before every replica has the change.

### Filtering search results

If only 5% of posts match Maya's languages, a search needs about 10,000 results to find 500 after filtering, as long as the matches are spread evenly. For a filter that removes most posts, split the index before searching. For example, give each large language its own segments and use exact search for small groups. Posts in several languages can go in several groups, and duplicates are removed later.

Filters such as seen posts and blocked authors often remove only a few results. Request extra posts and filter them afterwards. Some databases filter during an HNSW search, but a strict filter can make it miss good matches. Measure this before using it. [Embeddings and Vector Retrieval](../../ai/ai-foundations/embeddings-and-vector-retrieval.md) explains filtering in more detail.

Compare a sample of these searches with an exact search of the same posts. **Search recall** is the share of the exact results that the index also finds. It doesn't show whether the model chose good posts. To check that, measure how many posts people later engage with appear in the results. Current recommendations affect which posts people can engage with, so include exploration data and run an experiment too. [Vector Search Internals](../../ai/ai-foundations/vector-search-internals.md)

## 7. Changing the retrieval model

### Matching viewer and post vectors

![A viewer vector from r43 doesn't match posts from r42. Choosing the replica first lets the service use the viewer model that matches its posts.](assets/recommendation-system/04-matching-releases.svg)

The towers in a release are trained together, so their vectors use the same space. Retraining can change that space. The same direction might mean pottery in `r42` and travel in `r43`. Even if the distances between posts stay the same, the two releases can use different axes.

A test with 50,000 simulated posts kept every distance the same but rotated the axes for the new release. When both vectors came from the new release, all of the top 500 results matched the original ones. Comparing new viewer vectors with old post vectors gave only 0.3% of the original results. Choosing 500 at random would find about 1%.

The service could update the viewer tower and index separately, but a request between those updates would mix releases. Use this method instead:

1. Choose an index replica and read its current release, such as `r42`.
2. Use the `r42` viewer tower to make Maya's vector.
3. Send both the vector and `r42` to that replica. If it no longer has `r42`, it returns an error without searching.
4. If there's time, use the replica's new release to make another vector and try once more. Otherwise, use the other sources.

Keep the old viewer tower and index until every request that uses them has ended, and until you no longer need them for a rollback. The table shows how often each change could go wrong, based on every possible order of its steps:

| Change | Orders with a problem | Problem |
| --- | ---: | --- |
| Update the viewer tower, then the index | 2 of 6 | Vectors from different releases |
| Update the index, then the viewer tower | 4 of 6 | Vectors from different releases |
| Match the release, but remove the old one right away | 3 of 10 | The old release is missing |
| Match the release, and wait for old requests to finish | 0 of 7 | None |

Pinterest also keeps its index and viewer model versions together. Each search host reports the version of its index, and the service uses the matching viewer model. It keeps older viewer models for rollbacks, according to this [summary of its system](https://www.zenml.io/llmops-database/large-scale-learned-retrieval-system-with-two-tower-architecture).

### Building the new index

A new release needs vectors for all 200M posts while people keep adding, deleting and blocking them:

1. Start adding new approved posts to the `r43` index. Apply deletes and blocked posts too, and remember their ids.
2. Make `r43` vectors for existing posts. Check whether each id was removed and add the post in one step, so a delete can't happen in between. Use status versions, so an old change can't replace a newer one.
3. Compare post counts, recent posts and search results. Check search recall against an exact search.
4. Load `r43` beside `r42` on a small number of replicas. Run the tests in section 12 before adding more.
5. Keep adding new posts and applying deletes to both indexes. Remove `r42` after the 24-hour rollback period, once its last request has ended.

If Pixie copies old posts first, a post published during the change can be missing from `r43`. A delete can also arrive after the job reads a post but before it adds it. If the index hasn't remembered the delete, the post comes back. These are the results for every possible order:

| Step | Orders with a problem |
| --- | ---: |
| Copy old posts, then start adding new ones | 3 of 10 |
| Start adding new posts, then copy old ones | 0 of 10 |
| Apply a delete without remembering its id | 1 of 10 |
| Remember deleted ids while copying posts | 0 of 10 |

At 200K vectors a second, making vectors for 200M posts takes about 17 minutes. Building and checking the index takes longer. While both releases are active, each server needs about 150 GB.

## 8. Keeping serving and training features the same

### Loading features

Maya's 16 KB row holds her recent actions, longer-term interests and how often she interacts with some authors. Keeping these together needs only one viewer read. If an author isn't listed, mark that value as missing. Zero would mean Pixie knows she hasn't interacted with them.

Each ranking server stores a 128-byte row for every post from the last 48 hours. It includes posts from followed accounts as well as posts that can be recommended. Stream jobs update counts for recent time windows, such as 10 minutes and 1 hour. The server loads a snapshot and replays updates from its saved log position. It joins only after it has caught up. [Stream Processing](../08-async/02-stream-processing.md) covers time windows and late events.

Limit how old each feature can be. If one is too old, mark it as missing and use the missing value the model learned in training. Track missing and old values for each feature and model. Values in the wrong unit may look normal, so also check that their minimum, maximum and typical values make sense.

### Saving the values used for ranking

![At 12:00:20, the server ranks p941 with 40 likes. A like from 12:00:05 isn't available until 12:00:35. At 02:00, a training job sees 2,310 likes. Only 40 matches what the model used.](assets/recommendation-system/05-feature-time.svg)

When Pixie ranked `p941` for `L77` at 12:00:20, the server had 40 likes. Someone had liked it at 12:00:05, but the server didn't get that update until 12:00:35. Maya liked it at 12:01:10. By 02:00 the next day, it had 2,310 likes. A training job could use any of these values:

| Source | Likes | Is it correct for `L77`? |
| --- | ---: | --- |
| Values saved while ranking | 40 | Yes. The model used this value. |
| Events up to the time of ranking | 41 | No. One like hadn't reached the server yet. |
| The current count | 2,310 | No. It includes later likes, including Maya's. |

For selected lists, save the features that were sent to the model, before they're transformed for scoring. Include the feature format and model release. Google's [Rules of ML](https://developers.google.com/machine-learning/guides/rules-of-ml) gives the same advice: log features when they're served, then use that log for training. Before release, run saved requests through both the training and serving code. Their scores must match within an agreed margin.

A simulation trained one model on later counts, which could include the viewer's own like, and another on the saved counts. The table shows AUC, which measures how well a model ranks liked posts above others. A random order scores 0.5.

| Training counts | Offline AUC | AUC with serving values | Predicted likes / actual likes |
| --- | ---: | ---: | ---: |
| Later counts | 0.851 | 0.592 | 0.54 |
| Saved counts | 0.592 | 0.592 | 0.96 |

The first model's offline result looked much better, but it ranked no better than the second with serving values. It also predicted 46% too few likes. In other systems, leaked values could affect the order too. This simple test used only a post's like count and how many times it had been viewed before ranking.

### Adding a new feature

Start saving a new feature before using it. Once there's enough data, train with the saved values. If you need older data, join it using when each value became **available to the server**. An event's time isn't enough, as the example shows. Also keep old versions of corrected values, so the job can use what the server knew then.

Check how your tools handle this. By default, Feast's point-in-time joins use event time. They can also return a value that was corrected after the event being joined. [Feast documentation](https://docs.feast.dev/getting-started/concepts/point-in-time-joins)

Each model release lists its feature names, types, units, missing values and transforms. A server must reject a model whose feature format it doesn't support. Renaming a feature or changing its unit creates a new format.

## 9. Ranking posts

### Combining several predictions

The main model predicts several things Maya might do, including liking, commenting, sharing, hiding or reporting a post. It also predicts how long she might spend on it. Ranking only by predicted clicks can favor posts that get people to click but disappoint them. A **value formula** combines the predictions, with negative weights for unwanted actions. Instagram has described a similar formula with a negative weight for "see less". [Instagram Explore](https://engineering.fb.com/2023/08/09/ml-applications/scaling-instagram-explore-recommendations-system/)

To keep this example short, the formula uses only two predictions:

```text
value = P(like) - 10 × P(hide)
```

| Post | Chance of a like | Chance of a hide | Value |
| --- | ---: | ---: | ---: |
| `p938` by kofi | 6.0% | 0.40% | 0.020 |
| `p941` by omar | 3.0% | 0.05% | 0.025 |

More people would like `p938`, but `p941` has a higher value because fewer would hide it. Real weights should come from experiments. Check both the goal and measures that shouldn't get worse, such as hides, reports and the variety of creators shown. Put the weights in the release, so you can repeat or undo a change.

### Correcting the predictions

People don't like most posts they see. Training may keep every liked post but only 10% of the others. That makes likes look more common, so the raw predictions are too high. Correct them before using the value formula. `p` is the model's prediction, and `w` is the share of negative examples kept:

```text
corrected prediction = p / (p + (1 - p) / w)
```

This formula comes from [Facebook's 2014 paper on ad click predictions](https://quinonero.net/Publications/predicting-clicks-facebook.pdf). In this example, `w = 0.1` for likes. Hide predictions don't need correcting because training kept all their negative examples:

| Post | Like prediction before correction | Value before correction | Corrected like prediction | Correct value |
| --- | ---: | ---: | ---: | ---: |
| `p938` | 39.0% | 0.350 | 6.0% | 0.020 |
| `p941` | 23.6% | 0.231 | 3.0% | 0.025 |

Without the correction, `p938` would rank above `p941`. Check **calibration** for each action by dividing the predicted total by the actual total, once all outcomes have arrived. A result near 1 means the totals match. Measure this separately for groups such as new viewers, new posts, languages and devices, because errors in different groups can cancel out.

### Accounting for position

People are more likely to see and choose posts near the top. A model can confuse a post's position with how good it is. YouTube's [2019 ranking paper](https://research.google/pubs/pub49380/) used a small separate network to account for this during training. One option is to train with the position, then use the same value for every post when ranking. Google's Rules of ML also recommends keeping position separate from other features. Test any correction using slots where positions were chosen at random.

### Scoring posts together

At its planned limit, each GPU can handle 800 lists a second. A 5 ms wait collects about four lists, or 2,000 posts. Send a batch when it's full or after 5 ms, whichever comes first. During quiet periods, don't keep one request waiting for a full batch.

A post's score shouldn't depend on the other posts in its batch. Otherwise, the same post could get a different score just because it was grouped with other requests. X's [published ranking model](https://github.com/xai-org/x-algorithm) prevents candidates from using information about each other. Pixie compares posts for variety later, after they've all been scored.

If a request can't finish in time, return an error before starting it. When the GPUs are too busy, the feed can send fewer posts to rank. Ranking 300 posts instead of 500 needs 40% fewer scores, so fewer requests have to fall back. Before using this limit, check how it affects the results. Keep a separate limit on waiting requests, because a long queue just makes more requests miss their deadline.

### Choosing the final order

After scoring, use simple rules to limit posts from the same author or with the same audio. For example, don't show two posts by omar in a row. For more variety, reduce a post's score if it's similar to one already chosen. Run an experiment before adding a rule or changing a score. Keep safety rules separate, so their priority is always clear.

When the list is made, give each 25-post page a one-in-four chance of an exploration slot. Choose its position at random and fill it using section 11. Log the final positions after all changes, because they affect what Maya sees.

## 10. Making training examples

![L77 has a served record for three posts. p941 is seen and liked. p938 is seen, then liked hours later. p944 never appears on screen. At 30 minutes, p941 has a like and p938 doesn't. At 24 hours, p938's row is replaced, and p944 still has none.](assets/recommendation-system/06-training-examples.svg)

### Matching events to a list

The ranking service records what it put in the list, but Maya may not see all of it. The app sends a seen event when at least half of a post has been on screen for one second. It keeps unsent events on the device for a limited time and retries them with the same event ids. Events can still be late, repeated or lost. Stream jobs remove repeated event ids and join events by list and post.

Posts that never appeared on screen aren't negative examples. In `L77`, Maya never scrolls to `p944`, so it has no training row. If a like includes the list id but there's no impression, the post must have been seen. Use the like's time as the time it was seen, but leave this row out when training position effects. Count these cases to find missing impressions.

Keep the viewer actions used as inputs separate from the outcome being predicted. Saving the input values makes sure Maya's later like can't become part of her features for that row. Limit how much training data comes from each viewer, so a small active group doesn't have too much influence. Filter bots and fake activity too, but keep the raw events so the filter can be checked.

### Waiting for outcomes

Maya likes `p941` soon after it appears, but doesn't like `p938` until hours later. Pixie makes training rows at two times:

| Time after the post appeared | What happens | What it's used for |
| --- | --- | --- |
| 30 minutes | Saves version 1 with outcomes so far | Hourly updates for actions that usually happen quickly |
| 24 hours | Replaces it with version 2 | Daily training and final checks |

At 30 minutes, `p941` has a like and `p938` doesn't. At 24 hours, the new row for `p938` replaces its first one. Both rows use `(list_id, post_id)` as their key. If Pixie added another row instead, training would count the same view twice, with different outcomes.

| Method | Orders with the wrong result |
| --- | ---: |
| Keep only the 30-minute row | 1 of 2 |
| Add another row at 24 hours | 2 of 2 |
| Replace the row at 24 hours | 0 of 2 |

This check includes a like before the 24-hour deadline. Decide how to handle later outcomes, and rebuild old training data if that rule changes. Deletion and privacy changes must update both the raw data and training rows.

Recent rows are missing some outcomes. Suppose 90% of likes arrive within 30 minutes. If training counts missing likes as negatives, its average prediction will be about 10% too low. Twitter found the same problem when it trained ad models continuously, and [tested different ways to correct it](https://arxiv.org/abs/1907.06558). Start with hourly updates only for outcomes that usually arrive quickly. Check these models later using the 24-hour results. If they get worse, pause the updates and use the daily model.

The streaming job handles 1% of lists, or 26K impressions a second on average and 78K/s at peak. At 100 bytes each, 30 minutes of them takes about 14 GB at peak, before copies and other overhead. Exploration adds about the same amount. Use a batch job for the 24-hour rows, so the streaming job doesn't have to hold them that long. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) explains how to repeat a join safely.

## 11. Showing new posts

### Choosing an exploration budget

A new post may never be shown if the model ranks it low because it hasn't been seen. Without views, the model can't learn whether the prediction was wrong. **Exploration** sets aside a small share of views to find out.

With a one-in-four chance of a slot on each 25-post page, 1% of views go to exploration. That's up to 2.25B views a day. For 100M new posts, each would get 22.5 views if they were shared equally. A post with a 3% like rate has about a 51% chance of getting no likes in 22 views. Even with 100 views, there's about a 5% chance. A short test can't show whether every new post is good, so stop testing some and give more views to the others.

Set limits for accounts as well as posts. If every post got the same number of views, someone could get more by publishing lots of similar posts. Set a limit for each account, with a lower one for new accounts. Then choose posts within those limits. Check that new creators still get enough views, because strict limits can also affect them.

After applying these limits, the recommendation service uses post vectors and Maya's languages to choose up to 100 new posts that may suit her. This is her exploration pool.

### Saving the probability

![Pixie removes posts Maya can't see before choosing. Some posts need their first 10 views. Other choices use a known formula. p944 is chosen with probability 0.014, which is saved with L77.](assets/recommendation-system/07-exploration.svg)

For each exploration slot:

1. Remove posts that Maya can't see, has already seen or already has in this list. The remaining pool has up to 100 posts.
2. If any have had fewer than 10 views, choose one of those at random with equal chances.
3. Otherwise, choose from the whole pool. Give each post an equal share of 10% of the probability. Split the other 90% using each post's estimated like rate and how uncertain it is.
4. Before returning the list, save the method, the chosen post and its probability. For the 1% of lists, also save the pool and the values used to choose from it.

In step 3, every post in a pool of 100 gets at least a 0.1% chance. If `p944` gets 1.44% from the other rule, its total probability is `0.001 + 0.9 × 0.0144`, or about 0.014. Record which step was used, because step 2 gives a post with at least 10 views no chance when another post still needs its first views. View counts may be a little out of date, so some posts may get a few extra.

Filter posts before choosing, because filtering afterwards changes their probabilities. If the chosen post fails the final check, show the next regular post. Don't choose another exploration post without saving a new probability.

### How well does it find good posts?

A simulation compared five methods using 2,000 posts with unknown like rates, 44,000 views and 200 runs. At the end, each method chose the 20 posts with the highest estimated rates. The best possible 20 would have had a like rate of 13.9%. The known-probability method's formula was fixed before its results were checked:

| Method | Like rate of the chosen 20 | How many of the true top 20 it found | Posts never shown |
| --- | ---: | ---: | ---: |
| Always show posts with the most likes so far | 9.7% | 3.7 | 61% |
| Show each post 22 times | 9.6% | 5.2 | 0% |
| Show posts with the highest estimated rate so far | 11.2% | 7.0 | 19% |
| Show each post 10 times, then use Thompson sampling | 11.2% | 8.0 | 0% |
| Show each post 10 times, then use known probabilities | 11.9% | 9.6 | 0% |

**Thompson sampling** draws a possible like rate for each post, then chooses the post with the highest draw. Posts with uncertain rates can be chosen more often, but calculating the exact probability of each choice is harder. The known-probability method saves that value directly. It did best in this simulation, but that doesn't mean it always will. The test didn't include different viewer interests or posts expiring. Run an experiment before choosing a method.

Showing only the posts with the most likes left 61% with no views. Using the highest estimated rate did better, because unseen posts started at the average rate. Posts with no likes then fell below some that hadn't been shown.

### Estimating a new method's results

Use slots with saved pools, and work out which post a new method would choose from each one. If both methods chose the same post, add its outcome divided by the saved probability. Otherwise, add zero. Divide the total by **all** the slots that reached the screen, even if nobody liked the post. This is called **inverse propensity scoring** (IPS). It can estimate the new method's results as long as every choice it might make had a chance of being shown. [Recommendations as Treatments](https://proceedings.mlr.press/v48/schnabel16.pdf)

The app should report a slot as soon as any part of it appears. The post in that slot shouldn't affect whether Maya reaches it. Requiring one second on screen could leave out posts people skip quickly. If the final check removes the chosen post, count its outcome as zero and keep the slot in the total.

Use only slots where every choice the new method could make had a chance. These are usually slots filled using step 3. In step 2, posts with at least 10 views couldn't be chosen, so those slots can't show how well a method would do with them.

A simulation with 400,000 choices compared these estimates with the new method's true 10.50% like rate:

| Estimate | Logs with random choices | Logs with no random choices |
| --- | ---: | ---: |
| Like rate when both methods chose the same post | 8.47% | 8.59% |
| Each result divided by its probability | 10.49% | 5.42% |

When both methods chose the same post, the first estimate counted each result equally. It gave too much weight to groups where the old method was more likely to make that choice. IPS corrected this when there was some randomness. With none, some of the new method's choices could never appear in the logs, so IPS couldn't measure them.

A small probability can give one result a large weight. A like for `p944` counts as about 71 because `1 / 0.014 ≈ 71`. In step 3, a post in a pool of 100 has at least a 0.1% chance, so its weight can't exceed 1,000. Capping weights further would make estimates less variable but could bias them.

Report confidence intervals and the **effective sample size**, which shows how many equally weighted results would give similar precision. Use this method only for choices made in the same slots, with the same pools and filters. It can't show how a full ranking change affects the rest of the list, so use an A/B test for that.

## 12. Testing and releasing models

A release includes everything needed to repeat its results: the model, feature format, transforms, corrections, value weights and training dates. Retrieval releases also include both towers and the index. Test and approve them together.

### Before viewers see a release

1. Check the training data for missing or repeated rows, old values, unusual changes and the wrong time range. Stop if the checks fail.
2. Train on earlier days and test on later ones. For example, use days 1 to 29 for training and day 30 for testing. Use completed 24-hour outcomes for the final comparison. Google's Rules of ML recommends testing on data from after the training period.
3. Compare results for new viewers, new posts, languages, regions, devices and different levels of activity. Check calibration and important actions, as well as the overall average.
4. Run saved requests through the old and new releases. Check scores, missing features, safety rules and search results. Explain any large changes.
5. Run the new model on a copy of live requests, but don't use its results. Measure errors, latency, memory and how often it misses its deadline. This is often called a **shadow test**. It doesn't show how viewers will react, because they never see its results.

For retrieval, measure both search recall and how many posts people later engage with appear in the results. Offline tests still favor posts the old system chose to show. Use them to reject poor releases, and use an experiment to decide whether a release is better.

### Running an experiment

Start with 1% of viewers. Use a hash of the experiment and viewer ids to put each person in a group, so it doesn't change between requests. Record which releases each person saw. Compare errors, latency and fallback rates before adding more people. Set rollback limits for hides, reports and other measures before starting.

Suppose 40% of people normally return, and you want to find out if that changes by 0.2% of its current value. That's a change of 0.08 percentage points. For a two-sided test with 80% power and a 5% significance level, the estimate below gives about 6M people in each group:

```text
people per group ≈ 16 × p × (1 - p) / change²
                 ≈ 16 × 0.40 × 0.60 / 0.0008²
                 = 6M
```

A 0.5% change needs about 1M people in each group. If 28-day returns are the main measure, wait for each person's full 28 days. Choose the group size and end date in advance. Checking early and stopping as soon as a result looks good makes false positives more likely. Use a sequential test if you need to make decisions before the planned end.

Viewers share a catalog, so a change for one group can affect another. It might give creators more views, change what they post and affect what everyone sees. Randomizing viewers can't fully measure this. Track creator results separately, and consider testing separate regions or groups of creators for large changes. A small group that keeps an older system for longer can show slow changes. Give this group an end date, and make sure safety updates still reach them.

### Rolling back

Keep the previous retrieval release running, with new posts and deletes applied to both indexes. Keep the old ranking model, feature format, corrections and weights together. Don't remove any feature they need until the rollback period ends. A rollback changes future lists but leaves saved lists as they are. If there's a safety problem, block the posts and end any affected lists too.

## 13. Safety, privacy and viewer controls

A post can be recommended only if both it and its author are `allowed`. If either is `unknown` or `blocked`, leave it out. Posts by private accounts are always left out. Followers may still see an unapproved post if the feed's normal rules allow it. Pixie checks approval in three places:

1. Before adding a post to the index or another source.
2. During each search, using recent updates. These may not have reached every replica yet.
3. Before the feed returns each recommended post, using the current post and account records.

The saved Home list includes each post's source. If `p941` was recommended and omar's account becomes blocked, the final check removes it even if the post is still `allowed`. If a post came from both a followed account and a recommendation, the feed saves it as followed. If Maya unfollows that account, the post is removed. If either check can't be completed, don't show the post. Status changes update the feed's post and account caches in the same way as deletes, within 5 seconds unless a region is cut off.

When Maya chooses Not interested, Pixie saves her choice before replying. The feed uses it to filter the next request and every page from a saved list. A model may learn from the choice later, but the filter doesn't wait for training. Let people view and remove these choices, and turn off personalized recommendations if they want to. If they do, leave out personal features and use only popular posts that match their chosen language and region.

Attackers may use groups of accounts to like their own posts. Limit how much each account can affect a post's counts, and use separate signals to find coordinated activity. If you change how suspicious likes are handled, keep the original data and create a new version of the features. Apply exploration limits to groups of connected accounts where possible.

Viewing history is personal data. Limit who can use it, remove unnecessary fields, encrypt it and record access. Store logs in groups based on viewer id, so a deletion job doesn't have to read all of them. The job also removes features and training rows. Keep checking for late events that could add the data again. Work with the privacy team to decide how backups and existing models are handled, and when models must be retrained. Deleting a training row doesn't remove its effect from a model that's already trained.

## 14. Scaling and regions

### When one server can't hold the index

Keep a full copy on each server while it fits and starts quickly enough. If it doesn't, split posts into shards by a hash of their id. Each shard returns its 1,000 closest posts, and the service combines them and keeps the closest 1,000. Every shard in a search must use the same release.

A shard that misses its deadline can be left out, but its best posts won't be found. Track how often this happens and how it affects the results. More shards make it more likely that at least one is slow, so send slow requests to another replica only within a small limit. For the same release, the second replica can use the same viewer vector. If its release is different, make a matching vector and restart the search on every shard.

### When many people request popular posts

The list of popular posts for a language and region is the same for many viewers. Keep a copy in each recommendation server and refresh it in the background. If the source fails, use the last copy for a limited time. The final checks still apply. Post features are already in each ranking server, so popular posts don't all depend on one remote key.

### Using several regions

Make each post vector once, then copy it to each region with its post id and release. On average, 1.2K posts a second × 300 bytes is about 0.35 MB/s to each region. At peak, it's about 1 MB/s. Each region has its own index and ranking servers. Copy all the files in a release and check them before any region starts using it. Regions can use different releases during an update, but each request must use matching ones.

If any two of three regions need to handle the peak, each needs capacity for 50K lists a second:

| Service | Needed for 50K lists/s | In each zone | In each region | Across three regions |
| --- | ---: | ---: | ---: | ---: |
| Index replicas | 50 | 25 | 75 | 225 |
| Ranking GPUs, with four per server | 63 | 32 in 8 servers | 96 in 24 servers | 288 in 72 servers |

In each region, any two of its three zones can handle the 50K lists a second. One release of the index takes about 16.9 TB across all regions, and two releases take about 33.8 TB.

Keep the main copy of Maya's feature row in her home region, and copy changes to others asynchronously. If that region fails, the new region may miss a few recent actions. Her blocks, mutes and Not interested choices must be complete, so they use the feed's graph database. That database waits for a second region before saving changes.

Train in one place if data rules allow it. If some data must stay in its region, train there or use an approved method that doesn't move raw data. Don't copy viewing history between regions just because it makes training easier.

## 15. Failures and recovery

| Problem | What to check | What to do |
| --- | --- | --- |
| Recommendations get worse after an update | The viewer tower and index release for each request, plus mismatched vectors | Route requests to replicas that have the old release, and use its matching viewer tower. Reject searches with the wrong release. |
| New posts don't appear | Approval, vector and index delays, plus the oldest event waiting | Fix the slow step and replay from its last position. Use other sources, but never show unapproved posts. |
| An offline result improves a lot, but the live result doesn't | Saved and current features, when values became available, and the date split | Stop the release. Train on saved values and run the replay test again. |
| Predictions are too high or too low | Missing outcomes, sampling, corrections and feature units for each action and group | Use the old release. Rebuild the training rows or corrections, then test again. |
| Ranking misses its deadline | Queue and batch times, GPU load, slow features and posts per request | Stop new work early, rank fewer posts and add capacity. The feed uses newest first if ranking fails. |
| Post features are old on one server | Its log position and the age of its features | Stop sending it requests. Load a snapshot, replay updates and check it before it returns. |
| Impressions or likes disappear | App version, event delay, duplicate ids and join rate | Pause training for affected groups. Recover stored events and rebuild the examples. |
| A bad post spreads | Its approval, source, fake activity and exploration views | Block it and end saved lists that contain it. Check account limits and why it was approved. |
| One group gets worse while the average looks fine | Results for each group, position, source and exploration slot | Stop or roll back the release. Fix the data or model, then test the affected group again. |

Show the feed's fallback rates beside the recommendation and ranking error rates. A fallback may return a normal-looking page, so request errors can miss the problem. Run a search in each region for a test post that's safe to find, using a test viewer. Also choose random requests and compare their saved scores with a replay. Investigate any difference outside the agreed margin.

## 16. Rollout, cost and ownership

### Growing the system (S1)

1. Start with popular posts for each language and region. Apply all safety and viewer checks.
2. Add list ids, positions, sources, features and outcome events. Check the logs and joins before training a model.
3. Add posts similar to ones the viewer recently liked. Update the list often enough for Pixie's 48-hour posts.
4. Train a simple ranking model on saved features. Run it on CPUs if they can meet the cost and latency targets, then compare it with the popular-post list.
5. Add small exploration slots with saved probabilities and account limits. Later tests need this data.
6. Add the two-tower model and index. Compare it with existing sources, then give it a small share of candidates.
7. Move to a larger model that predicts several actions, using GPUs if an experiment shows that the results justify the cost. Add hourly updates only after checking them against 24-hour outcomes.
8. Add regions. Copy and test complete releases before they handle requests, and practice moving viewers to another region.

Keep the last source or model available while you test each step. Don't remove it until the new one has handled a peak and the rollback period has ended. Safety rules apply to every version.

### What drives the cost (S2)

| Cost | What increases it | How to reduce it |
| --- | --- | --- |
| Ranking | New lists × posts scored × cost per score | Improve earlier stages, rank fewer posts or use a smaller model. Check how results change. |
| Search index | Searches, vector size, releases and number of copies | Use smaller vectors or fewer segments. Check search recall, memory and rebuild time. |
| Features | Viewer row size, posts on each server and updates | Use smaller rows, combine updates and remove unused features. |
| Training and logs | Lists saved, features per row, days kept and training runs | Choose fewer complete lists. Remove features only after checking the model. |
| Exploration | Posts shown for exploration and how much less useful they are | Use limits and stop testing weak posts sooner. Keep enough random choices to learn from. |

```text
cost per 1,000 new lists = hourly serving and training cost
                          / new lists per hour × 1,000
```

Include storage and data transfers. Ranking 300 posts instead of 500 reduces the peak from 50M to 30M scores a second. That needs 75 GPUs instead of 125. With four-GPU servers and two zones able to handle the peak, the total falls from 48 servers to 30. The smaller group might miss better posts, so compare cost, results and fallback rates in an experiment.

### Team responsibilities (S3)

| Team | What it runs | What other teams can rely on |
| --- | --- | --- |
| Recommendations | Sources, vector models and index | It returns posts before the deadline, with matching retrieval releases and sources. |
| Ranking | Predictions, corrections, value formula and order | Scores use a known feature format and release. Each exploration choice has a saved probability. |
| ML platform | Feature updates, training data, training and releases | Feature definitions have versions, and releases can be repeated. |
| Feed | List ids, saved lists and final checks | Every page uses current viewer choices and recommendation status. |
| Safety | Approval and block decisions | Every decision has a version. Unknown posts aren't recommended. |
| Experiments | Viewer groups, results and stopping rules | Groups stay the same during a test, and each report shows the releases people saw. |

The feed makes the final check. A new source or model can't change a safety decision or ignore Maya's choices. Teams agree on feature changes before release, and a server rejects any format it doesn't understand.

### Main tradeoffs

| Choice | Alternative | When to change it |
| --- | --- | --- |
| Make a viewer vector for each new list | Make it in advance, which is cheaper but misses recent actions | Recent actions don't improve results, or the model takes too long |
| Keep all post rows on each ranking server | Read them remotely, which uses less server memory but needs more network reads | Updates or memory cost more than reading them remotely |
| Use separate segments for new and older posts | Use one changing index, which needs reliable deletes and updates | Tests show similar search recall, memory and recovery time |
| Train daily, with limited hourly updates | Train continuously, which reacts faster but needs more checks and recovery | Tests show that faster updates improve results enough to justify the cost |
| Keep 1% of views for exploration | Use less, so current recommendations may improve but new posts get fewer chances | Change it based on the cost of exploration and what Pixie learns |

## 17. Canonical prompts

| Prompt | What changes |
| --- | --- |
| TikTok's For You | The viewer can react quickly to each video, so saved lists should be short. Videos need fast start times, and the goal should include more than watch time. |
| YouTube or Netflix | Videos stay useful for longer. Netflix has a smaller catalog, so it may be able to score more of it. Include the value of finishing a video, especially for long ones. |
| Amazon product recommendations | Check stock, price and delivery again before showing products. Returns and repeat purchases can take weeks to measure. |
| Spotify Discover Weekly | A batch job can make a list each week. Focus on new music and balance the playlist. A live request can handle recent skips. |
| Facebook or Instagram feed ranking | The feed provides posts from friends or followed accounts. Predict several actions, then combine them in one score. |
| Ads | Auctions, budgets, billing and privacy rules need their own design. A predicted click rate used in an auction must be well calibrated. |
| People You May Know | Use the social graph to find candidates and respect privacy before ranking them. Don't recommend people who are blocked or don't want to be suggested. |

## 18. Interview drill

Try the question before opening the answers. For a 45-minute drill, spend 4 minutes on scope, 5 on the data and API, 13 on the main design, 19 on one or two deep dives and 4 on a recap. Start with candidate search and matching releases, or with features and training data. If the interviewer asks about something else, follow their lead. The [interview layout](../12-curriculum/05-interview-and-foundation-layouts.md) also has a 60-minute version.

<details><summary>Draw and explain the design in 90 seconds.</summary>Use several sources to reduce 200M posts to 2,000 candidates. A small model chooses up to 400 of them, and up to 100 others stay in an exploration pool. The feed combines them with followed posts and sends up to 500 to the main model. It predicts several actions, orders the posts and saves the features and exploration probabilities. Events are joined with those saved values to train new models. Every request uses matching releases, and the feed checks each post again before showing it. Two important failures are mixed vector releases and training on feature values from after ranking. A common mistake is to trust a much better offline result without checking how the data was made.</details>

<details><summary>Why can't Pixie score every post with the main model?</summary>Scoring 200M posts for 100K new lists a second would take 2 × 10^13 scores a second. At the planned 400K scores a second for each GPU, that needs 50 million GPUs. Earlier stages reduce the number of posts to 500 for each list, which needs 125 GPUs before spares.</details>

<details><summary>A new viewer tower is live, but the index still has posts from the old release. What goes wrong?</summary>The vectors may use different spaces, so their distances no longer have the same meaning. In the test, rotating one release's axes found only 0.3% of the original results. Read the replica's release first, make the viewer vector with its matching tower and send the release with the search. Reject the search if the replica doesn't have that release.</details>

<details><summary>Why build the new index before copying old posts into it?</summary>Set it up to receive new posts and deletes before copying. Otherwise, a post created during the copy can be missed. Also remember deleted ids until the copy ends, because an older read can add a deleted post again.</details>

<details><summary>A model improves offline AUC from 0.59 to 0.85, but its live result doesn't change. What would you check first?</summary>Check whether its features include information from after ranking, such as later likes or the viewer's own outcome. Compare them with the saved values and check when each value became available. Also check that the test data came after the training data. In the simulation, later counts caused exactly this problem and made the predicted total 46% too low.</details>

<details><summary>Why isn't an event's time enough to recreate an old feature?</summary>The server may not have received the event yet. A like at 12:00:05 that reaches the server at 12:00:35 wasn't available at 12:00:20. Use the saved value or the time it became available. Corrected values also need their older versions.</details>

<details><summary>Training keeps 10% of posts that weren't liked. Can Pixie use the predictions directly?</summary>No. The sampled data makes likes look too common. Correct each prediction with p / (p + (1 - p) / w), where w is 0.1, before combining it with other predictions. In the example, uncorrected predictions put p938 above p941.</details>

<details><summary>Why does p938 get one training row instead of two?</summary>The 30-minute row says it wasn't liked, but the like arrives later. The 24-hour result replaces that row, using the same list and post ids. Adding a second row would count the same view twice with different outcomes. p944 has no row because it never appeared on screen.</details>

<details><summary>Can you use normal logs to estimate any new ranking method?</summary>No. Choices that could never have been shown aren't in the logs. For exploration slots, save the pool and probability after filtering it. IPS can then compare methods that choose from that same pool, as long as every choice had a chance of being shown. Use an A/B test for changes to the full list.</details>

<details><summary>Ranking runs out of GPU capacity. What do you do first?</summary>Reject requests that can't finish before their deadline. Reduce the number of posts from 500 to 300 if tests show that the results are acceptable. This cuts scoring by 40%. Don't let the queue keep growing. Add GPUs, find the cause of the extra load and use the feed's fallback if ranking still fails.</details>

<details><summary>A post was approved when Pixie made Maya's list, but is blocked before page 2. Is it shown?</summary>No. The saved list has only an order and each post's source. Before every page, the feed checks the current status of both the post and its author. If it can't check either one, it leaves out that recommended post.</details>

## 19. Related notes

- [News Feed](02-read-heavy-feeds.md) handles posts from followed accounts, saved lists and the final visibility checks.
- [Embeddings and Vector Retrieval](../../ai/ai-foundations/embeddings-and-vector-retrieval.md) and [Vector Search Internals](../../ai/ai-foundations/vector-search-internals.md) explain distance, HNSW, recall and filters.
- [Stream Processing](../08-async/02-stream-processing.md) covers event time, time windows and joins. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers replay and rebuilding data.
- [Counters and Analytics](13-counters-and-analytics.md) covers busy counters and top-K lists.
- [Bloom Filters](../09-specialized-structures/01-bloom-filters.md) explains the feed's seen filter.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) cover the failover rules used for viewer data.

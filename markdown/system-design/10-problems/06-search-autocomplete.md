# Search Autocomplete

## 1. Interview trap

Pixie Search shows suggestions as people type. A simple design stores every possible suggestion in a **trie**, a tree where each step adds a letter. A full suggestion, such as `redis cluster`, is called a **completion**. When someone types `re`, the server finds that point in the tree, collects all the completions below it, sorts them by popularity and returns the top 10.

Short prefixes make this too slow. Suppose there are 5 million completions and 8% of them start with `a`. Each request for `a` checks 400,000 completions. At 1,000 of these requests a second, the servers check 400 million completions every second, just for `a`.

The other trap is to design only the prefix lookup. A popular suggestion may be unsafe, private or no longer relevant, or it may have been manipulated. A signed-in user's results must never be saved in a shared cache. Results can also arrive out of order, so suggestions for older text could replace the current ones.

## 2. Dominant invariant

Each request does a small, limited amount of work using data prepared in advance. Every suggestion must also pass the current safety and access rules. This leads to four rules:

1. The time spent looking up a prefix depends on the length of the text and a fixed number of results, however many completions match (section 12).
2. Each request uses one complete index version. Nodes switch versions only after checking the new one (section 13).
3. Trending, personalization and typo correction can each be turned off and still leave useful suggestions. Safety and access checks can't be skipped. If a check can't run, the server doesn't show the results it protects (sections 17 and 18).
4. Each user's own data stays out of the shared index and shared caches. A search can be added to the shared index only after it passes the privacy checks (sections 13 and 17).

## 3. Recognition signal

Use this design when most of these are true:

- The system must respond as someone types, before they finish their search.
- It returns a short, ranked list that depends on a prefix.
- There are far more requests for suggestions than changes to the completions.
- Popularity changes slowly for most completions, but a few can become popular within minutes.
- An unsafe or private suggestion can cause harm even if nobody selects it.

Finding documents that match a finished search is a different problem. [Inverted Index](../09-specialized-structures/03-inverted-index.md) covers that problem.

---

## 4. Requirements

### Functional

- Return up to 10 ranked completions for the text typed so far.
- Use recent searches for ranking, and show searches that are becoming popular.
- Find useful completions when the text has a small typo.
- Personalize results for signed-in users who have this turned on.
- Support different languages and ways of typing.
- Stop showing blocked suggestions, and let users clear the search history used for personalization.

### Non-functional

- For 95% of requests, show results within 100 ms of sending the request. With a 50 ms debounce, that's 150 ms after the last key.
- Keep the time on the suggest node below 10 ms for 99% of requests.
- Once a search meets the trending limits, show it within 5 minutes if it passes the automatic checks.
- Make sure blocked suggestions aren't served after about 60 seconds, even if a node stops receiving updates.
- Keep suggestions working if one region fails. People must always be able to search, even when suggestions aren't available.

### What not to build (S4)

- Search results. This system suggests a search, then sends it to the search service.
- Training for ranking models. This design uses a trained model, but another team trains it.
- A complete spelling-correction system for finished searches.
- A tool for finding and reviewing unsafe content. The safety team makes those decisions, and this system applies them.
- A separate index for each user. All users share one index, and personalization changes the order of its results and can add their own recent searches.

---

## 5. Clarifying questions (S5)

Ask the three or four questions that would change the design most, then continue using the answers.

| Question | What the answer changes |
|---|---|
| Are you suggesting searches, or things such as people, products and files? | Searches come from search events. Things come from a catalog, and private ones need an access check before they're shown. |
| Are results the same for everyone, or personalized? | Public results can be cached by a CDN. Personalized results can't be stored in shared caches. |
| How quickly must new trends appear? | A daily index is enough if changes can wait until the next day. If they must appear within minutes, you also need a stream job and a small overlay. |
| How quickly must a bad suggestion be removed? | The time limit controls how long nodes and CDNs can use old data. It also decides whether nodes must stop serving if updates fail. |
| Which typing mistakes and languages should it support? | This determines how text is cleaned up, which other spellings are indexed, and how much work is done to handle typos. |
| How many completions are there, and how long is each one? | This shows whether each node can hold a full copy. Billions of catalog items may need several shards. |
| What can be stored about people's searches? | This affects event fields, retention, where data can be stored, and which searches can become suggestions. |

---

## 6. Sizing

Pixie gets 5 billion searches a day. After debouncing, each one sends an average of five suggestion requests.

### Requests

```text
searches     5 billion/day ÷ 86,400 s                ≈  58,000/s on average
                                        × 3.5 peak   ≈ 200,000/s at peak
suggestions  5 billion × 5 = 25 billion/day          ≈ 290,000/s on average
                                        × 3.5 peak   ≈ 1 million/s at peak
```

Suppose load tests show that one node can handle 10,000 requests a second, including personalization, and still meet the 10 ms limit. The service runs in four regions, and any three must be able to handle all the traffic. At peak, each of those three handles about 333,000 requests a second and needs 34 nodes, so four regions need 136. This assumes traffic is split evenly between the remaining regions and doesn't count on the CDN. Add more nodes to cover uneven traffic, failed nodes or availability zones, and nodes that are out of service during a deployment.

### Index size

The English (US) index has 5 million completions, with an average length of 20 bytes. Section 12 explains each part:

```text
completion text     5 million × 20 bytes                     = 100 MB
scores and flags    5 million × 16 bytes                     =  80 MB
trie nodes          at most 10 million × 24 bytes            = 240 MB
stored result lists fewer than 1 million × 100 IDs × 4 bytes < 400 MB
                                                     total   < 820 MB
```

Across all languages, there are 30 million completions, which take up to about 5 GB. Planning for 6 GB leaves some extra space. While switching versions, a node may hold two copies, or 12 GB. A server with 32 GB of memory can hold both, along with the trending data, block list and application. Each node can therefore hold every language and answer public requests without calling other services. This also makes it easy to move traffic to another node.

### Search events

The system saves one event for each submitted search. The event says whether the user picked a suggestion and includes the last list shown. At 500 bytes each, 5 billion events take 2.5 TB a day. Saving a 500-byte event for all 25 billion suggestion requests would take 12.5 TB. It would also save unfinished text, including text typed or pasted by mistake. To measure when people stop without searching, the page sends a small, anonymous sample of counts without the text they typed.

---

## 7. Access patterns

| Action | How often | Data used | Goal |
|---|---|---|---|
| Get public suggestions | Very often | CDN, then memory on the suggest node | Fast and cacheable |
| Get personalized suggestions | Often | Memory on the suggest node, then the user's profile | Fast and never stored in shared caches |
| Record a submitted search | 58,000/s on average | Search event log | Doesn't delay the search |
| Build the index | Daily | 30 days of counts | Correct and reproducible |
| Update trends | Continuously, with a new set every 30 s | The last 10 minutes of events | Up to date and hard to manipulate |
| Block a suggestion | Rarely | Block list | Takes effect within the time limit |
| Clear search history | Rarely | User profile | Takes effect immediately on that device |

Reading by prefix is by far the most common action, so the index is organized around it. The system turns search events into rankings later, so this doesn't slow down searches or suggestions.

---

## 8. Source of truth

| Data | Source of truth |
|---|---|
| Submitted searches | Search event log, until the retention period ends |
| Products, people and other catalog items | The catalog or service that owns them, including access rules |
| Which suggestions are blocked | The safety team's policy store |
| A user's settings and recent searches | The profile store |

Everything else can be rebuilt from these sources. The safety team's decisions need their own source of truth, because neither search events nor older indexes contain every block. To rebuild an old index, you also need its settings, text-processing rules and the filters used to build it. Keep these with each version.

---

## 9. Derived views and their freshness

| View | Built from | Normal update time |
|---|---|---|
| Daily counts | Search events | Once a day |
| Prefix index | Daily counts, catalog data and the safety rules | Once a day |
| Trending overlay | Search events and the safety rules | Within about 3 minutes of meeting the trending limits |
| Block list on each node | Policy store | Within 10 seconds |
| Profile copy on each node | Profile store | Within 30 seconds, or sooner after history is cleared |
| CDN response | Suggest nodes | Within 30 seconds |

These views update at different rates, so the daily index, trending overlay and block list are sent to nodes separately. This also means the block list applies to every index version. Going back to an older index won't bring blocked suggestions back.

---

## 10. Key design

| Data | Key or partition | Why |
|---|---|---|
| Search event | `user_key`, a pseudonymous ID | Spreads events across partitions and keeps each user's events together. |
| First trending count | `(locale, query, user_key hash % 16)` | Splits a popular search across 16 partitions, with each user always in the same one. |
| Combined trending count | `(locale, query)` | Adds the 16 counts together. |
| Index version | `(locale, index_version)` | Identifies a set of files that never changes. |
| Trending overlay | `(locale, overlay_version)` | Identifies a small set that replaces the previous one. |
| Block list | `block_version`, with `published_at` | Shows which rules a copy has and how old it is. |
| Profile | `user_id`, with `history_version` | Shows whether a copy includes the last time the user cleared their history. |
| Public response in the CDN | `(API version, locale, q)` | Keeps cookies, user IDs and other unrelated values out of the cache key. |

A `locale` combines a language and a country, such as `en-US`. In these keys, `query` is the finished search after text processing. `q` is the text sent from the search box.

In each index version, completions are sorted by their processed text. Each one's position in this order is its **local ID**. If `redis` is ID 4 in v42, it may have a different ID in v43, so other services must never use local IDs. The trending overlay, block list and profiles identify completions by locale and text. Each node matches these to the local IDs in its own version.

---

## 11. Baseline architecture

![The browser sends public requests through the CDN and personal requests through the gateway. Both can reach a suggest node, which keeps the prefix index, trending overlay and block list in memory. It uses the profile store only for personal requests. Submitted searches become events for the daily build and trending job. The safety team publishes the block list.](assets/search-autocomplete-hld/01-architecture.svg)

Signed-out users use the public path, which can return a response from the CDN. Signed-in users who have turned on personalization use a separate path that skips the CDN. This difference is important because when the CDN already has a response, the request never reaches the suggest node. The node can't personalize a result it never sees.

### Public and personal requests

Public requests use `GET` and have only two parameters:

```text
Request
GET /v1/suggest/public?q=red&locale=en-US

Response header
Cache-Control: public, max-age=0, s-maxage=30
```

`s-maxage=30` lets the CDN reuse a response for 30 seconds. `max-age=0` means a browser has to check before reusing its own copy. This endpoint ignores cookies, and the CDN uses only the path, `q` and `locale` as its cache key. Don't use `stale-while-revalidate` or `stale-if-error`, because they'd allow the CDN to use a response for longer than 30 seconds. That could leave a blocked suggestion visible after the time limit.

Public requests put `q` in the URL, so CDN and server logs shouldn't save it.

Personal requests use `POST`, which keeps the typed text out of the URL:

```text
Request
POST /v1/suggest/personal
{"q": "red", "locale": "en-US", "min_history_version": 8}

Response header
Cache-Control: private, no-store
```

The gateway gets the user ID from the sign-in session, never from the request body. Section 15 explains `min_history_version`. Under [HTTP caching rules](https://www.rfc-editor.org/rfc/rfc9111.html), `private` means shared caches can't store the response, and `no-store` means no cache can.

Both responses include `q`, the results and the index version. The page needs `q` to check whether it should show the results. The index version helps with debugging.

### What the suggest node does

For each request, the suggest node:

1. Checks that its block list is recent enough. If not, it stops returning suggestions (section 17).
2. Cleans up the text using the same rules as the index, such as changing it to lowercase. These rules are called **normalization**.
3. Gets up to 100 candidates from the prefix index and adds any matching trending ones.
4. Removes blocked suggestions and any the user doesn't have access to.
5. Looks for typo matches if fewer than three candidates are left, then applies the same checks to them.
6. For personal requests, adds matching searches from the user's recent history, checks those too, and reorders the candidates.
7. Removes duplicates and returns up to 10 suggestions.

Ten results are shown, but the index provides up to 100 so that some can be removed or reordered. This limit also keeps ranking fast. Personalization can only choose from these 100, plus searches from the user's own history. If a useful completion is outside this group, reordering can't find it.

The node doesn't run a safety model for each request. Completions are checked before they're added to the index or overlay, and the block list handles later decisions. If a safety model stops working, nothing new is approved. Existing suggestions continue to work using the latest block list.

### Latency budget

A **debounce** waits for a short pause in typing before sending a request. It's separate from the 100 ms request time:

![A 150 ms target from the last key. It has 50 ms for debounce, 50 ms for the network, 5 ms for the gateway, 10 ms for the suggest node, 10 ms to render the results and 25 ms to spare.](assets/search-autocomplete-hld/02-latency-budget.svg)

The 100 ms after debouncing is a plan for the main parts of a request. You can't add each part's p95 to get the p95 for the whole request. Measure the full time too, because slow steps don't always happen in the same request. In 2010, Facebook said that its typeahead felt jumpy when getting a result took [more than 100 ms](https://engineering.fb.com/2010/05/17/web/the-life-of-a-typeahead-query/).

The time between keystrokes decides whether debouncing reduces requests. Suppose someone types `redis` at 0, 120, 210, 420 and 580 ms:

| Debounce | Requests sent | Time added before each request |
|---:|---|---:|
| 50 ms | `r`, `re`, `red`, `redi`, `redis` | 50 ms |
| 150 ms | `red`, `redi`, `redis` | 150 ms |

Every gap is longer than 50 ms, so a 50 ms debounce doesn't remove any requests in this example. A 150 ms debounce removes two but makes people wait 100 ms longer. Use actual typing data to choose a value.

### Ignoring late responses

A response for older text can arrive after a newer one. In the same example, the request for `red` is sent first but finishes last:

![Requests for red and redi are sent at 260 and 470 ms. The response for redi arrives at 530 ms while the search box says redi, so the page shows it. The response for red arrives at 560 ms, when the box still says redi, so the page ignores it.](assets/search-autocomplete-hld/03-late-response.svg)

The page shows a response only if its `q` exactly matches the text in the box. It also checks that the locale and user haven't changed since it sent the request. This stops personal results from appearing after someone signs out or switches accounts. The page also cancels older requests with `AbortController` to save work, but it still needs these checks. The response may have already arrived before the cancellation.

The page doesn't retry failed suggestion requests. If the user keeps typing, the next key sends a new request, and retries would add traffic when the service is already having problems. The user can still type and search if suggestions don't appear.

### The 90-second version

> Pixie builds a prefix index from submitted searches once a day. Prefixes with more than 100 matching completions have a stored list of the top 100, so every lookup is limited. Each suggest node keeps the index, a trending overlay and a block list in memory. The CDN can cache public results for 30 seconds. Personalized requests skip the CDN and change the order of up to 100 shared candidates. The page ignores responses that don't match the current text. If personalization or trending fails, Pixie uses the remaining data. A node stops returning suggestions if its block list is more than 30 seconds old.

---

## 12. Scaling bottleneck: short prefixes

A short prefix such as `a` can match hundreds of thousands of completions, but only a few are shown. Each lookup needs a fixed limit on its work.

### Giving each prefix a range

Sort completions by their processed text, then use each one's position as its local ID. Completions with the same prefix are next to each other, so a trie node needs only the first and last IDs in its range.

The examples use seven completions. Each score is the expected number of searches per hour, which section 13 explains. `K` is the maximum number of results in a stored list. It's 2 in the figures and 100 in production:

![Seven completions have IDs 0 to 6. The prefix re covers IDs 0 to 6, and red covers 2 to 6. Both store the list 3, 4 for reddit and redis. The prefix redi covers IDs 4 and 5. It has only two completions, so it doesn't need a stored list.](assets/search-autocomplete-hld/04-prefix-index.svg)

A lookup for `red` follows its letters to the range 2–6. Five completions are in this range, which is more than `K`, so the node stores the top two: IDs 3 and 4. Their scores show that `reddit` comes before `redis`.

A lookup for `redi` finds the range 4–5. There are only two completions, so the node checks both scores and sorts them. If two scores are equal, the lower ID comes first. Stored lists use the same rule, so both methods return the same order.

In production, the node does one of these:

- If a prefix has 100 completions or fewer, it checks them all.
- If it has more than 100, it reads the stored top 100.

Either way, it checks at most 100 completions.

### How much memory the lists use

A completion has at most one prefix for each byte, so one that's 20 bytes long can appear under up to 20 prefixes. At that average length, 5 million completions can appear under prefixes up to 100 million times. Each prefix with a stored list has more than 100 of these, so there are fewer than 1 million lists. With 100 four-byte IDs each, they take less than 400 MB.

Storing the same size list for every prefix could take up to 100 million × 400 bytes, or 40 GB. Short ranges don't need lists, which saves most of that space.

The trie also joins steps that have no branches, so it stores `ux` as one step after `red`. Every prefix along that step has the same completions and can share a range and list. A trie like this, called a **radix trie**, has at most two nodes for each completion, not counting the root. That's where section 6 gets its limit of 10 million nodes. A full design should also include the labels on each step and some overhead, so measure the actual files before planning memory.

### Comparing other methods

| Method | How it works | When it fits |
|---|---|---|
| Check every completion | Scores every completion below the prefix, then sorts them. | A small list, or a limit on how many can match |
| Store the top results | Stores up to `K` IDs for larger prefixes. | A fixed `K` and enough memory |
| Search the range | Uses an index to find the highest score in a range. It splits the range there, then repeats this until it has `K` results. | When lists take too much memory or `K` varies |
| Search a weighted FST | Stores weights along its paths and follows the best ones first. | When a compact FST is fast enough in tests |

Searching the range doesn't need a list for each prefix. For `red`, it first finds `reddit` at ID 3. It splits 2–6 into 2–2 and 4–6, then finds the best score in each: `red bull` and `redis`. It chooses `redis` because it has the higher score. Each result can create at most two smaller ranges, so it checks at most `2K + 1` ranges. A **range maximum query (RMQ)** index can find the highest score in each range quickly. eBay's system uses RMQs for its prefix search. In production, it handled about 135,000 queries a second on an 80-core server at 50% CPU, with a [p99 below 2 ms](https://arxiv.org/abs/2005.06213). Its service also includes other search methods and spelling correction, so these figures aren't for RMQs alone.

Pixie uses stored lists because `K` is always 100, and they fit in memory. They're also easy to check when building the index. If a load test shows that the lists use too much memory, Pixie can use range search with the same IDs and scores.

A **finite state transducer (FST)** maps text to values. It can save space by sharing both the beginnings and endings of words, so the same node may be used for several prefixes. For example, `testing` and `resting` can share the nodes after their first letter. If you stored a list on one of those nodes, both prefixes would get the same results, even if they needed different ones. A trie avoids this because each node is reached by only one sequence of letters. You could also store each prefix as its own key in an FST, or use the weighted search in the table. Lucene's [`WFSTCompletionLookup`](https://github.com/apache/lucene/blob/main/lucene/suggest/src/java/org/apache/lucene/search/suggest/fst/WFSTCompletionLookup.java) finds the best paths during each search instead of storing lists for each prefix. The term index used for document search has a different purpose, as [Inverted Index](../09-specialized-structures/03-inverted-index.md) explains in section 5.

### Keeping a full copy on each node

Each node can hold all 30 million completions, so any node can answer any request. Splitting the index wouldn't make normal lookups faster. It would add network calls, and every request would depend on more nodes.

If the data no longer fits on one node, start by giving different locales to different groups of nodes. Each request still uses only one group. If one locale is too large, split it by ranges of prefixes. Some short prefixes could cross a boundary, so store their full top lists in a separate index. Letters also get very different amounts of traffic, so set the boundaries based on requests and memory as well as the number of completions. Run more copies of the busiest parts, and make sure fuzzy searches check every part that could match.

### Growing from one database

At 10,000 users, Pixie has 100,000 completions in PostgreSQL and up to 50 requests a second. A B-tree index helps find matching completions:

```sql
CREATE INDEX suggestion_prefix
ON suggestions (completion text_pattern_ops);

SELECT completion
FROM suggestions
WHERE completion LIKE 'red%'
ORDER BY score DESC, completion
LIMIT 10;
```

This SQL shows a fixed prefix. The application must escape `%`, `_` and the escape character in user input, then pass the pattern as a parameter. If the database doesn't use the C locale, the index needs [`text_pattern_ops`](https://www.postgresql.org/docs/current/indexes-opclass.html) for this search. The index finds the matching rows, but PostgreSQL still has to sort them by score. If 8% start with `a`, it reads 8,000 rows. At 50 requests for `a` a second, it reads 400,000 rows a second. Test that this stays fast enough.

At 10 million users, there are 1 million completions and 20,000 requests a second. Each request for `a` now reads 80,000 rows, so Pixie moves to the in-memory index and builds a new version each day. The CDN caches public results.

At 100 million users, there are 10 million completions and 200,000 requests a second. People also need faster trends, fewer problems from typos and personalized results. Pixie adds these as separate steps, each with its own limit and fallback.

Section 6 describes the last stage, with 30 million completions and a peak of 1 million requests a second. Pixie serves traffic from four regions, each with the full index. Trends are calculated separately for each locale, and each region has its own profile copies. A new index is tested on a small share of traffic before it's used everywhere.

---

## 13. Building and publishing the index

### Counting searches

The build uses submitted searches, not each prefix typed. If someone types `redis` and searches for it once, that's one search, even if their browser sent five suggestion requests. The build checks events from the last 30 days:

1. Remove events from tests, known bots and other invalid sources.
2. Apply the same normalization as the suggest node, plus approved spelling corrections. For example, searches for `recieve` count toward `receive`. Otherwise, a common mistake could become a suggestion.
3. Count each user once per query per day. This stops one person from raising a score by repeating a search. It also prevents retried events from being counted twice on the same day. The day comes from the original event time, and retries keep both that time and the same `user_key`.

Pixie gives recent days more weight. Each older day counts for 0.9 times as much as the next. With three days of searches for `redis`:

```text
                     users    weight
today              110,000    1.00     110,000
yesterday          100,000    0.90      90,000
two days ago        90,000    0.81      72,900

272,900 ÷ (1.00 + 0.90 + 0.81) = 100,701 users a day
100,701 ÷ 24                   ≈ 4,200 an hour
```

Here, "today" means the latest full day. The actual build uses 30 days, and days without searches count as 0 but still affect the total weight. The result is an estimate of users per hour. Since each user counts once a day, this note uses it as the expected number of searches per hour.

### Avoiding a feedback loop

People pick the first suggestion more often because it's easier to see. If every pick adds to its score, it's more likely to stay first. Over time, suggestions shown near the top can keep their place even if others would be more useful.

Events record whether the search was typed in full or picked, and where the suggestion appeared. Pixie uses fully typed searches for popularity and measures picks separately. Suppose people normally pick the first suggestion 10% of the time and the fifth 2% of the time:

| Completion | Position | Picked | Usual for that position | Compared with usual |
|---|---:|---:|---:|---:|
| A | 1 | 8% | 10% | 0.8 times |
| B | 5 | 4% | 2% | 2 times |

A gets more picks, but B does better for its position. These figures are only an example. Usual rates should come from randomized tests or another method that compares similar users and prefixes. Give a small, random share of requests a different order, using only suggestions that are already approved. Without that, the system may never learn about suggestions it rarely shows.

### Keeping private searches out of the index

People type names, addresses and passwords into search boxes. Their searches shouldn't become public suggestions just because they appear in the logs. Before a search can be added, Pixie:

- Checks that enough different users searched for it. For example, it might require at least 50 over 30 days.
- Removes searches that look like phone numbers, email addresses, passwords or other private information.
- Applies the safety rules, including stricter checks for names and other sensitive topics.

The minimum number of users isn't enough on its own. More than 50 people could search for the same private information. The privacy team chooses the limits and how long events are kept. Deleting a user's events affects the index the next time it's built, unless an urgent removal needs a block rule. The block list should store only what it needs, and may use a protected hash instead of private text.

### Filling the stored lists

After filtering, the build sorts the completions by text, assigns local IDs, and finds each prefix's range. It then goes through the completions from highest to lowest score. For each prefix with more than `K` matches, it adds a completion's ID until the list has `K` entries:

![Completions are added from highest to lowest score. Reddit and redis fill the lists for re and red. With K set to 2, both lists are full, so the other five completions aren't added.](assets/search-autocomplete-hld/05-build-lists.svg)

Completions are processed in score order, so each list is already sorted. The build uses local ID to break ties. It visits each completion's prefixes once. For the English index, that's at most 100 million visits, not counting the cost of sorting.

### Publishing a version

Each build creates a new set of files for one locale. A **manifest** lists these files, their checksums, the index version, the file format and the normalization rules used. The build uploads the files first. Once they're all available, it publishes the manifest, so nodes don't start using an incomplete version.

Before publishing v42, the pipeline checks it against v41:

- Are all the files there, and do their checksums match?
- Do the ranges, scores and stored lists match a smaller, slower test build?
- Did the number of completions, or the top results for common prefixes, change more than expected?
- Do important test searches still work, and are any blocked suggestions included?
- Can a node load it within its memory and time limits?

The new version first gets a copy of real requests without showing its results. This is called **shadow traffic**. If that works, 1% of users get v42. Pixie compares speed, safety reports, how often users search without choosing a suggestion, and how often they find a useful result. If nothing goes wrong, it releases v42 gradually in each region.

### Switching versions on a node

Each node prepares v42 while v41 continues to handle requests:

![While requests use v41, the node downloads v42, checks its files, loads it and tests it. It then switches one pointer. Request A started on v41 and finishes with it, while request B starts with v42. The node frees v41 after A finishes.](assets/search-autocomplete-hld/06-switch-index.svg)

1. The node downloads v42 and checks the manifest, files and checksums.
2. It loads the data into memory and runs test searches. Mapping a file with `mmap` doesn't load all its data, so without this step, the first users could wait for disk reads.
3. It gets the trending overlay built for v42, then matches its entries and the current block rules to v42's local IDs. If that overlay isn't ready, it uses only daily results.
4. It puts the index and matching overlay and block data into one object, called a **serving view**. It then switches one pointer so new requests use this view.
5. Requests already in progress keep using the old view. The node frees it after the last one finishes.

Each request chooses one serving view at the start and uses it until the end, so it never mixes IDs from different versions. When trending or block data changes, the node creates another view that uses the same index. If an index and a block update arrive together, the node checks the latest block list again before switching. An older update can't replace a newer one.

Different nodes may use different versions during a release. The personal path sends requests from the same session to the same index version when possible, so suggestions don't keep changing as someone types. A random session ID is enough for this. On the public path, results may change briefly because each prefix is cached separately. To keep them consistent, Pixie could add a release group to the URL and cache key. This would mean fewer requests share the same cached response, so Pixie doesn't do it.

### Going back to an older version

Each node keeps v41 on disk until v42 has proved reliable. To go back, it loads and checks v41, gets an overlay built for v41, matches the overlay and current block rules to v41's IDs, and switches the pointer. It must use the current block list. Otherwise, a suggestion blocked after v41 was built could return.

A server must support the new file format before any version that uses it is published. Keep support for the old format until you no longer need to return to it.

---

## 14. Trending searches

The daily index can't react to events that happen after it's built. Pixie uses recent searches to create a small **trending overlay**. Nodes combine it with the daily index for each request, so a new trend doesn't have to wait for the next build.

### Finding new trends

The trending job counts how many different users search for each query in each locale. It uses the last 10 minutes of data and updates every minute. It multiplies that count by 6 to get an hourly rate, called the **recent rate**. Suppose 6,667 people search for `election results` in 10 minutes. Its recent rate is about 40,000 an hour.

To find out if this is unusual, the job needs a **usual rate** that was counted in the same way. It uses the median rate for the same 10 minutes and day of the week over the last four weeks. For `election results`, that's 200 an hour.

It can't use the daily score for this comparison. That score counts each person once a day and spreads the total over 24 hours, while the recent rate can count the same person in several 10-minute periods. Suppose each person searches for `weather` three times a day, and traffic at the busiest time is 3.5 times the average. The recent rate could be more than 10 times the daily score every day, even when nothing unusual is happening. The usual rate already includes those repeat searches and busy times.

A query must meet all these conditions before it can be added:

- It had at least 1,000 different users in the last 10 minutes.
- Its recent rate is at least 5 times its usual rate. A new query has a usual rate of 0.
- It has enough different networks and account ages to pass the checks for fake activity.
- It passes the privacy filters and current safety rules.

These numbers are examples, so test different limits for each locale. In a small locale, 1,000 users may be too many. A single 10-minute window can also make a trend appear and disappear too often. To prevent this, use a higher limit to add a trend than to remove it.

### Combining trending and daily results

Pixie keeps the daily score and adds half of any increase above the usual rate:

```text
final score = daily score + 0.5 × max(0, recent rate - usual rate)
```

If a query isn't more popular than usual, its score doesn't change. Using half of the increase keeps a short spike from changing the order too much. The increase counts people differently from the daily score, so treat 0.5 as a setting and measure how well it works. For the prefix `el`, the daily score and usual rate for `election results` both happen to be 200:

![Final scores for the prefix el: election results goes from 200 to 20,100, electrician stays at 5,000, election recount goes from 0 to 4,000, and elephant stays at 3,000. Blue shows the daily score, and yellow shows the added trending score.](assets/search-autocomplete-hld/07-trending.svg)

`election results` moves to first place. `election recount` wasn't in the daily index but ranks third. The overlay has its own prefix lookup. If it only changed the scores of existing completions, it couldn't find new ones.

The node combines the top `K` results from the daily index with every overlay result that matches the prefix. Each completion appears once. If the same text is in both, the node uses the higher final score. This always finds the correct top `K` because trending never lowers a score. If a completion isn't in the overlay or the daily top `K`, at least `K` others rank above it, and adding trends can't lower their scores. If trending could lower scores, something outside the daily top `K` could move into the results, and the node might miss it. Personalization and filtering happen after this step and can only use the candidates it finds.

Each locale's overlay has at most 10,000 entries, sorted by text. Scanning every matching entry would still be too much work for a short prefix such as `a`. Each overlay also stores the top `K` **final scores** for larger prefixes, as in section 12. A node combines its daily top `K` with the overlay's top `K`, so it uses at most `2K` candidates. This still gives the correct top `K`. To keep final scores consistent, the overlay is built for a specific index version. The manifest includes that version, so a node can use the overlay only with that index. During a release, the job publishes separate overlays for v41 and v42. If there isn't one for the current index, the node uses only daily results.

### How quickly a trend appears

Once enough people have searched for something, the next steps can take this long:

```text
send events to the stream                       10 s
finish the one-minute count                     60 s
wait for late events                            10 s
run automatic privacy and safety checks         10 s
wait for the next overlay                       30 s
wait for the node to check for updates          10 s
wait for an older CDN response to expire        30 s
                                        total  160 s
```

This takes 160 seconds, so it fits within the 5-minute target with 140 seconds to spare. Check the actual time from start to finish, because delays and retries can add to it. If a person must review the search, it can take longer than 5 minutes. It stays out of the overlay until it's approved.

Each entry expires 10 minutes after the event time of its latest count. Nodes ignore expired entries when finding the top results, so old trends don't stay if the job stops. If any entry has expired, its stored list may be missing the next-best result. The node then stops using the whole overlay and returns daily results until a new overlay arrives. The job normally replaces each overlay before this happens.

### Making trends harder to manipulate

Counting each user once isn't enough, because attackers can create many accounts. Pixie also compares networks, devices and account ages, gives less weight to suspicious activity, and holds unusual increases for review. These checks should run before someone can use a trend to get more attention. The safety team can also block a suggestion using the same process as section 17.

A few common-sense limits are easier to understand and test than a PID controller. A controller could slow down a rising score but can't tell whether the searches are real.

### When to use a sketch

Suppose there are 200,000 searches a second at peak. Over 10 minutes, that's up to 120 million searches. If storing each user, query and locale took 40 bytes, this would need about 4.8 GB across the job's partitions. This estimate doesn't include framework overhead or copies used for recovery, so test the job with real data. It's still small enough that Pixie starts with exact counts.

To handle a very popular search, the first step splits its users across 16 partitions. Each user is always in the same one. The partitions can count users separately, and adding their counts doesn't count anyone twice.

If exact counts no longer fit, a [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md) can estimate how often each query appears. It never undercounts events, but it can overcount them, and it can't list the queries it counted. Keep a separate list of likely queries, then use a method for counting different users before approving any of them. With decay, older searches count for less over time.

---

## 15. Personalization

Pixie can't store the best results for every user and prefix. Instead, it starts with up to 100 shared candidates and adds matching searches from the user's recent history. It then changes their order for that user.

Each profile has the user's settings, recent searches, topics they're interested in, and a `history_version`. The suggest node keeps a copy for up to 30 seconds. If it doesn't have one, it can wait up to 3 ms for the profile store. If that takes too long, it uses the shared order. The rest of the node's 10 ms limit is for the prefix lookup and ranking.

### Ranking for one user

Popular searches can have much higher scores than others, so using them directly could outweigh the user's interests. This example uses `log10(score)` and then adds points. Suppose a developer who often searches for Redis types `red`:

| Completion | Shared score | `log10(score)` | Added points | Final score |
|---|---:|---:|---|---:|
| `redis` | 4,200 | 3.62 | 0.80 for repeated searches | **4.42** |
| `reddit` | 9,000 | 3.95 | 0 | 3.95 |
| `redux` | 2,000 | 3.30 | 0.40 for a programming interest | 3.70 |
| `red bull` | 2,400 | 3.38 | 0 | 3.38 |
| `redis cluster` | 700 | 2.85 | 0.40 for a programming interest | 3.25 |

`redis` moves to first place and `redux` moves ahead of `red bull`. These added points are only an example. A production system might use a trained model, but it should still have a time limit and a tested fallback. If the model is slow or stops working, the node returns the shared order.

When a search comes only from the user's history, it doesn't have a shared score. Give it a base score that allows it to appear, but doesn't always put it first. It still has to pass the normal checks. Show someone's recent searches only in their own results, and never add them to the shared index or public CDN responses.

### Clearing search history

Suppose a user clears their history. The profile store deletes it and increases `history_version` from 7 to 8. The response includes the new version, and the page includes `min_history_version: 8` in its later requests. The node uses a profile only if its version is at least 8:

- If its copy is version 7, it ignores it and asks the profile store for a newer one.
- If a replica of the profile store also returns version 7, the node uses the shared results.
- After getting version 8, it can personalize results without using the deleted searches.

Any new searches after that are added to the version 8 profile. The version increases again if the user clears their history again. A response sent before the history was cleared may arrive afterward, so the page also cancels old requests and clears its results. Before showing any later response, it checks that the request included the current version. If it doesn't, the page ignores it.

On other devices, the server may use the old profile until its copy expires, up to 30 seconds later. If every device must stop using it immediately, the server has to check the latest version for every request. This can be slower and adds another service that must be available. The same rule applies when someone turns off personalization. The server must also remove deleted searches from any data used to create the profile, or a later update could bring them back.

---

## 16. Typos and different languages

### Matching an unfinished word

Suppose someone types `recie` while trying to type `receive`. Turning `recie` into the full word takes two edits: add `e` after `c` to get `receie`, then add `v` to get `receive`. A whole-word check with a limit of one edit would miss it. They haven't finished typing, so the system looks for a prefix that's close to what they've typed:

![With up to one edit, recie matches the prefix rece, which includes receipt, receive and recent. It also matches reci, which includes recipe. It doesn't match reco. When compared as complete words, only recipe is one edit from recie. Receive needs two.](assets/search-autocomplete-hld/08-fuzzy-prefix.svg)

Adding, removing or replacing one character counts as one edit. Swapping two characters next to each other also counts as one. `recie` is one edit from `rece`, so all completions under `rece` can match. It's also one edit from `reci`, so `recipe` can match too. The results include `recipe`, `receipt`, `receive` and `recent`. After the next letter, `reciev` matches only `receive` in this small example.

The node builds a **Levenshtein automaton**, which recognizes text within a set number of edits. The version used here also counts swapped neighboring characters as one edit. It follows the automaton and trie together, and skips any part of the trie that already needs too many edits. When it reaches a matching prefix, it uses that prefix's range and stored list. Lucene's [`FuzzySuggester`](https://github.com/apache/lucene/blob/main/lucene/suggest/src/java/org/apache/lucene/search/suggest/analyzing/FuzzySuggester.java) also matches prefixes with edits. By default, it allows one edit, starts at 3 characters, and requires the first to match exactly.

Pixie uses those defaults and adds some limits of its own. It looks for typos only when fewer than three candidates pass the checks. It stops after 100 matching prefixes or 2 ms, then combines their results and checks them again. This means it may miss some matches. Exact matches always come first, so a common correction can't hide a rare name that was typed correctly. Other completions lose points for each edit before they're ranked. For languages that use more than one byte per character, edits are counted by Unicode character, not by byte.

### Choosing a typo method

| Method | What it can match | Cost |
|---|---|---|
| Match prefixes with a Levenshtein automaton | Unfinished words | More work for each lookup, so it needs limits |
| SymSpell | Whole words with typos | A large index of words with letters removed |
| Character n-grams | Text with similar groups of characters | A larger index, and matches that need more checks |

[SymSpell](https://github.com/wolfgarbe/SymSpell) creates versions of each word with letters removed. At lookup, it does the same with the typed word and looks for matches. Two words can share one of these versions and still need too many edits to match. For example, `abc` and `bca` both become `bc` when `a` is removed, but they're two edits apart. Check the actual number of edits before returning a match.

For a 20-character completion, allowing up to two removals creates 1 + 20 + 190 = 211 versions. Five million completions create about 1 billion entries, or 8.4 GB at 8 bytes each. This doesn't include the text or extra space used by the table. Storing only prefixes of each entry can save memory, but that doesn't make SymSpell match unfinished words.

SymSpell could still correct the finished words in a longer search. A list of 500,000 words with an average length of 8 would need about 18.5 million entries, or 148 MB at the same size. Pixie could use it for those words and the automaton for the last word, which the user is still typing.

### Writing and typing different languages

The build and suggest node must use the same normalization rules, including the same version. The manifest includes that version, so a node can reject an index it can't use. The rules depend on the language. For example, uppercase `I` becomes lowercase `ı` in Turkish and `i` in English. Pixie uses the processed text for matching and keeps the original for display. Removing accents can help people find words, but test it first, because an accent can change a word's meaning.

Not every language uses spaces between words, but matching from the start doesn't need word breaks. `北` is already the start of `北京`. Many people type Chinese words using **pinyin**, which spells them with Latin letters. Adding `beijing` as another way to find `北京` lets the first letters find it. These extra spellings are called **aliases**. For Japanese, aliases can use the pronunciation written in kana. Korean characters can be split into letters, so the unfinished character `하` can match the start of `한국`.

An **input method editor (IME)** turns typed letters or sounds into characters. Before someone confirms their choice, the search box can contain temporary text. `compositionstart` and `compositionend` events tell the page when this process starts and ends. In browsers that support it, an input event's [`isComposing`](https://developer.mozilla.org/en-US/docs/Web/API/InputEvent/isComposing) value is also true during this time. Pixie can use that text to look for aliases, but it must not replace it while the user is typing. For each language, test whether temporary text gives useful results. If it doesn't, wait until the user confirms their choice.

The prefix index finds completions from the beginning, so `bull` doesn't find `red bull`. To match the start of any word, Pixie could add aliases for each one. If completions average three words, 5 million completions need about 15 million keys. An inverted index of the words is another option. It finds completions that contain every finished word and have a word that starts with the last part typed. Both options take more space, so first check whether people need this kind of search.

---

## 17. Safety, removal and private suggestions

Completions pass the safety rules before they're added to the index or overlay, but rules can change after that. The block list applies those changes without waiting for a new index or overlay.

### Removing a suggestion

The safety team's service publishes a new block list as soon as a rule changes. It also publishes a new copy every 5 seconds, even if nothing has changed. Each copy has a version and the time it was published. Nodes check for a new copy every 10 seconds and verify its signature. They never replace a newer version with an older one. Each rule identifies text after normalization and can also cover related spellings. It applies to daily, trending, typo and personalized results.

A node returns suggestions only if its block list was published within the last 30 seconds. It uses the time the service published the list. Downloading an old list again doesn't make it newer. If the list is too old, the node reports that it's unhealthy and returns a `503` error with `Cache-Control: no-store`. Each request checks this too, because it can take time to stop sending traffic to the node. Clocks must stay in sync. If a node's clock may be wrong, stop using that node until it's fixed.

A CDN might save a response just before its node starts using the new list. The response can stay in the cache for 30 more seconds:

![After a block is published, a node that gets updates may use the old list for 10 seconds. The CDN can then return a saved response until 40 seconds. If updates fail, a node may use the old list until 30 seconds, and the CDN may return its saved response until 60 seconds.](assets/search-autocomplete-hld/09-removal.svg)

Normally, the suggestion can be served for about 40 seconds. If updates fail, it can take about 60. Sending requests and responses can add a little more time. If the removal limit were shorter, nodes and the CDN would have to use data for less time. Responses must also include the time they've already spent in any CDN layer. Without it, each layer could keep a response for another 30 seconds. Clearing the CDN can remove responses sooner, but the limit shouldn't depend on it. A suggestion that's already on the page may stay there until the results change. If it needs to disappear sooner, the page must check for updates or hide old results.

If all nodes have old block lists, suggestions stop, but people can still search. Showing suggestions again requires a recent list. Returning old suggestions would break the safety rule, even if it kept the feature available.

### Products, people and private files

Some completions come from a catalog. The system must remove them when an item is deleted, hidden or no longer available. If users can see different items, it must also check their access. Even a private file's name can reveal information, so check access before showing it. Checking only after the user selects it is too late.

Anything that depends on a user's access must use a personal request and can't go in a shared cache. If checking access takes too long, leave the item out. A request that asks for 100 candidates may have fewer than 10 left after these checks. Pixie can ask for more within its time limit, or return fewer results. Checking access after ranking could hide results the user should see. An index split by company or workspace can help find more allowed items, but it still needs a check using the latest permissions.

---

## 18. Consistency and fallback

### What users can expect

| Data | What Pixie guarantees |
|---|---|
| Index, trending and block data | Each request uses one complete serving view. Different nodes may use different views while updates are released. |
| Daily results | They can be up to a day old, plus the time to build and release the index. |
| Trends | Nodes ignore expired entries and can use only daily results. Public responses in the CDN can stay for up to 30 seconds longer. |
| Block list | Nodes don't use a list that's more than 30 seconds old. With the CDN, the limit is about 60 seconds. |
| Cleared history | The device that cleared it uses only profiles with the new version. Other devices may take up to 30 seconds. |
| What the page shows | The page shows a result only if its text, locale, user and history version still match. |

### If something fails

| Problem | What happens |
|---|---|
| Profile or ranking model is slow | Use the shared order. If profile rules, such as blocked topics, can't be checked, leave out affected suggestions. |
| Typo search takes too long | Use the matches found before the limit. If it hasn't found any, use the exact matches. |
| Trending job stops | Let trends expire and use daily results. |
| Daily build fails | Keep using the last good index. Alert the team when it's older than the target. |
| New index fails its checks | Keep using the current one. |
| Block list is too old | Return an error and stop showing suggestions until it's updated. |
| Access check fails | Don't show items that need that check. |
| One region fails | Send requests to the other three. They already have the index and enough capacity. |

When a node is overloaded, first turn off typo matching. It uses the most CPU, and many requests don't need it. If that doesn't help, stop personalization, then turn down some requests quickly. Test this order using real traffic, because another step may use more CPU. Safety and access checks must always run. Turning down some requests early helps stop a long queue from slowing down the rest.

---

## 19. Failure modes

Each incident starts with the first sign of a problem. Decide what you'd check before opening the answer.

### Old suggestions replace newer ones

On slow connections, people type `redi`, but the page switches back to results for `red`.

<details><summary>Cause and fix</summary>Check the order the responses arrive. The older one may finish last. Show it only if its text, locale, user and history version still match. Canceling the old request saves work, but the page still needs this check because the response may already have arrived (section 11).</details>

### Some users get results meant for someone else

Personal searches appear after someone signs out, or in another user's account.

<details><summary>Cause and fix</summary>Stop using the affected cached responses. Check for personal results on the public endpoint, cookies that change public results, and missing <code>private, no-store</code> headers. Keep the two endpoints separate, and don't use cookies on the public one. Cancel old requests when the user changes, and check the user before showing results. Make sure any other shared caches don't store personal responses (sections 11 and 15).</details>

### Requests are slow right after an index update

The new index passes its file checks, but response times rise when each node starts using it.

<details><summary>Cause and fix</summary>Check for page faults, disk reads and memory use. <code>mmap</code> doesn't load the whole file, so the first requests may wait for the disk. Load the data and run test searches before switching. Make sure the node has enough memory for both versions, and keep the old one until its last request finishes (section 13).</details>

### A blocked suggestion returns after going back to an older index

An update has problems, so nodes go back to v41. A suggestion blocked yesterday appears again.

<details><summary>Cause and fix</summary>First, stop returning the suggestion. The list may be part of the index, or the node may have loaded an old list with v41. Publish block lists separately, and never replace a newer list with an older one. Before switching to v41, match its completions to the current rules (sections 13 and 17).</details>

### Suggestions stop in every region at once

All regions return errors, but the indexes are fine. The safety service stopped publishing its block list about 30 seconds ago.

<details><summary>Cause and fix</summary>The nodes are correctly refusing to use an old list. Don't remove this limit just to restore suggestions. Check the publisher, signatures, file storage and clocks, then publish a new signed list. Run the publisher and its storage in more than one region, and send an alert well before 30 seconds. People can still search while suggestions are unavailable (section 17).</details>

### A trend doesn't appear

Enough people search for something, but it still isn't suggested after 5 minutes.

<details><summary>Cause and fix</summary>Follow it through each step. Compare the user count, recent rate, usual rate and limits, then check for late events, account checks, privacy filters or a pending safety review. If it was approved, check for an overlay made for the node's current index. Also look for expired entries, an old serving view or a CDN response. If it's still under review, adding it sooner would skip a safety step (section 14).</details>

### An attack puts a suggestion near the top

Many new accounts search for the same phrase. It reaches the minimum number of users and becomes a trend.

<details><summary>Cause and fix</summary>Block the phrase first, and remove it from the overlay. Compare the accounts, networks, devices and times to find other signs of the attack. Improve the checks, test them on past attacks and normal events, and review other recent trends. Counting each account once won't stop someone who controls many accounts (sections 14 and 17).</details>

### A typo hides the correct name

Someone types an uncommon name correctly, but the top result is a more popular word that's one edit away.

<details><summary>Cause and fix</summary>Check whether typo matches are ranked together with exact matches. Keep exact matches first and lower the score for each edit. Look for typos only when there are too few allowed exact matches. Add uncommon names, languages and text with accents to the test searches (section 16).</details>

### Popular suggestions almost never change

A few suggestions stay at the top, even though people often choose others when they're shown first.

<details><summary>Cause and fix</summary>Check how many searches were typed in full, how many came from suggestions, and where each suggestion appeared. If every pick counts the same, suggestions near the top keep adding to their scores. Count typed searches for popularity, and compare picks with the usual rate for each position. Test a different order with a small, random group (section 13).</details>

---

## 20. Staff-level tradeoffs

| Question | Good answer | What to add for a staff-level answer |
|---|---|---|
| Why not sort all matches for each request? | Short prefixes have too many. | Use numbers to show how much work `a` creates. Store lists only for prefixes with more than `K` matches, and show the limit on memory. Compare this with range search and weighted search. |
| Trie or FST? | An FST takes less space. | An FST may use one node for several prefixes, so don't store a prefix's results on it. Use a trie, store each prefix as a key, or search by weight. |
| Should you split the index? | Not if it fits on each node. | Include both versions needed during an update. Split by locale first. Splitting by prefix also has to handle very short prefixes, uneven traffic and typo searches. |
| How do you publish an index safely? | Build it separately, then switch to it. | Check and warm up the files, use one serving view per request, and keep the old one until its requests finish. Use a separate block list when going back to an older index. |
| How do new trends appear? | Use a stream job. | Compare the recent rate with the usual rate for that time and day, include new searches in the overlay, and explain why the top results are correct. Use expiry times and checks for fake activity. |
| How do you personalize results and use a CDN? | Cache only shared results. | A CDN response can't be personalized later, so use separate paths. Never store personalized results in shared caches. |
| What can fail without stopping suggestions? | Features such as trends and personalization. | Personalization, trends and typo matching have fallbacks. Safety and access checks don't, so suggestions may stop even when the index works. |
| What happens at 10 times the traffic? | Add more nodes. | Work per lookup stays the same, so the number of nodes and network cost grow with traffic. Search data also grows if there are 10 times more searches. The index grows only if there are more completions. |

### Migration playbook (S1)

Pixie can move from PostgreSQL to the new index without stopping suggestions:

1. Start saving events. Record submitted searches, with the required privacy filters and retention period. Keep using PostgreSQL for suggestions.
2. Build indexes without using them. Check all ranges and stored lists against a simpler method. Also check the normalization, privacy and safety rules.
3. Copy some requests to the new nodes. Use shadow traffic, but keep showing PostgreSQL results. First use the same completions and scores in both systems to find bugs. Then change the ranking separately and review the differences.
4. Test the block list and access checks. Run removal, outdated data and permission tests. Both systems must use the same current rules before the new results are shown.
5. Move public traffic gradually. Start with 1% of users, then increase it in each region. Use separate cache keys for results from each system, so they don't mix during the test. Compare speed, errors, how useful suggestions are and any safety reports.
6. Add other features separately. Turn on trending, typo matching and personalization one at a time. Each needs its own fallback. Personalization must use the private path from its first test.
7. Remove the old path. Wait until Pixie has recovered from tests of a failed region, an older index and a block list that stops updating. Before this step, users can be moved back to PostgreSQL if it's still updated and applies the current rules. After this step, going back means loading an older index, with the same current rules.

### Cost model (S2)

These are example prices. Replace them with your own:

| Cost | Calculation | Monthly cost |
|---|---|---:|
| Suggest nodes | 136 nodes × $0.80/hour × 730 hours | about $79,000 |
| Data sent to users | 25 billion/day × 1 KB × 30 days = 750 TB, at $0.03/GB | about $22,500 |
| Search event storage | 2.5 TB/day × 30 days = 75 TB, at $23/TB-month | about $1,700 |

There are about 750 billion requests a month, so suggest nodes cost about $0.11 per million. Each 1 KB response includes headers. These costs don't include the profile store, stream job, daily builds, CDN request fees, replicas of search event data, or extra nodes for failures within a region.

Nodes are the largest cost in this example. A CDN response can save work on a node, but data must still be sent to the user. Fewer requests cut both costs, but a longer debounce makes people wait. Before adding a complex model, check how much CPU time it uses and how many more nodes it needs.

### Team boundaries (S3)

| Team | Owns | What other teams use |
|---|---|---|
| Search client | Debouncing, cancellation and checks on late responses | Searches and suggestion picks with no unfinished text |
| Suggest serving | Request APIs, nodes, time limits, fallbacks and CDN rules | `suggest(q, locale)` for public and personal requests |
| Index and ranking | Event counts, daily builds, quality checks and ranking models | Versioned index files and ranking models |
| Trending | Counts, limits and checks for fake activity | Versioned overlays for each index |
| Safety and privacy | Policies, event filters, reviews and the block list | Signed block lists with the time they were published |
| Profiles | Settings, history and deletion | A profile that meets the requested `history_version` |
| Catalogs | Items, availability and access rules | Item updates and access checks |

The safety and privacy team sets the rules, and the suggest serving team makes sure every response follows them. The serving team can't extend the 30-second block list limit just to keep suggestions working. Versioned files let the index and trending teams release changes separately, while the serving team keeps the final checks in one place.

---

## 21. Canonical prompts

| Prompt | What changes |
|---|---|
| Design search autocomplete or typeahead | Focus on prefix lookup, the latency budget, index updates, CDN use and late responses. |
| Design Google-style search suggestions | Add trends, different languages, safety, personalization and serving from several regions. |
| Design social media user search | Suggest people and hashtags, use each user's connections, and check blocked and private accounts. |
| Design shopping autocomplete | Suggest products and categories, and check stock, location and other selling rules. |
| Design autocomplete for private files | Check access before showing file names. Keep results out of shared caches, and make sure removed access takes effect quickly. |
| Design an address search box | Use location and catalog data. Support different languages, word orders and shortened street names. |

---

## 22. Drill questions

<details><summary>1. A prefix has 100 completions and K is 100. Does it need a stored list? What if it has 101?</summary>With 100, it doesn't need one. The node checks and sorts them all. With 101, it stores the top 100. Either way, a lookup uses at most 100 completions (section 12).</details>

<details><summary>2. There are 2 million completions. Each is 30 bytes long and every character uses one byte. If K is 50, what's the most memory the stored lists can use?</summary>The completions appear under prefixes up to 60 million times. Each list is for a prefix with more than 50 of them, so there are fewer than 1.2 million lists. With 50 four-byte IDs in each, they take less than 240 MB. This doesn't include the trie, text or extra data (section 12).</details>

<details><summary>3. Why can't you simply add a list of results to each node in a minimal FST?</summary>Different prefixes can use the same node when they have the same endings, but need different results. A trie uses a separate node for each prefix. You could also use each prefix as its own key or search weighted paths (section 12).</details>

<details><summary>4. When should you use a weighted or range search instead of stored lists?</summary>Use one if the lists don't fit in memory or you need different numbers of results. Test its worst-case speed. Stored lists are simple and work well when K stays the same and they fit in memory (section 12).</details>

<details><summary>5. The index has 100 candidates. Personalization prefers result 250. Can it be shown?</summary>It can't come from reordering the shared candidates, because it isn't one of them. It can appear if it's also in the user's history and passes the checks. Otherwise, the system needs more candidates or another way to find them (sections 11 and 15).</details>

<details><summary>6. The user types at 0, 100, 220 and 300 ms. Which characters cause requests with a 110 ms debounce?</summary>The gaps are 100, 120 and 80 ms. Only the second gap is longer than 110 ms, so the second character sends a request at 210 ms. The last one sends a request at 410 ms. The first and third don't send requests because the next key arrives within 110 ms (section 11).</details>

<details><summary>7. Personalization happens after the CDN in an architecture diagram. What's wrong?</summary>If the CDN has the response, it returns it without calling the service that personalizes results. Use separate paths. The personal path skips the CDN, and its responses use <code>private, no-store</code> (section 11).</details>

<details><summary>8. A node switches to v42 while a request is still using v41. How do you make this safe?</summary>Check, load and test v42 before switching. Each request chooses one serving view at the start and uses it until the end. New requests use the v42 view. The node frees v41 only after its last request finishes, so it needs enough memory for both versions (section 13).</details>

<details><summary>9. You need to switch back to v41. Which trending data and block rules should it use?</summary>Use an overlay built for v41, or only daily results if there isn't one. Always use the current block list and match its rules to v41's local IDs. An old block list could bring blocked suggestions back (section 13).</details>

<details><summary>10. "Daily news" has a daily score of 1,000, a usual rate of 1,500 and a recent rate of 9,500. What's its final score? Why can the node combine only each source's top results?</summary>Its score is 1,000 + 0.5 × (9,500 - 1,500) = 5,000. Trending can only raise scores, so any correct result must be in the daily top K or the overlay. The overlay's own top K uses final scores, so it includes every overlay result that could make the final list. If trending could lower scores, the daily top K might not have enough results (section 14).</details>

<details><summary>11. A trend expires while it's in an overlay's stored list. Why not just leave it out?</summary>The next-best trend may not be in the list, so the result could be wrong. Stop using the whole overlay and return daily results until a new one arrives. The new one should normally arrive before any trend expires (section 14).</details>

<details><summary>12. The nodes check for block list changes every 20 seconds and can use a list for 45 seconds. The CDN can save a response for 15 seconds. How long can a blocked suggestion be served, not counting the time to send requests and responses?</summary>If updates work, it can take up to 20 + 15 = 35 seconds. If they don't, it can take 45 + 15 = 60 seconds. This assumes every node stops on time and the CDN counts the age of each response correctly (section 17).</details>

<details><summary>13. A user clears their search history. One cached profile is on version 12, but the request needs version 13. What happens?</summary>The node ignores version 12 and asks the profile store for version 13 or later. If it can't get one in time, it returns shared results. It must not use the old profile, or the deleted searches could affect the results (section 15).</details>

<details><summary>14. Why doesn't a one-edit, whole-word search for "recie" find "receive"?</summary>The full word is two edits away. Autocomplete needs to match part of it. <code>recie</code> is one edit from the prefix <code>rece</code>, so the node can show the best completions under it. This can also include other words, such as <code>receipt</code> (section 16).</details>

<details><summary>15. Trending, personalization and the safety service all stop. What can you still show?</summary>First, keep using the last block list. Before it's 30 seconds old, you can show daily results, with any unexpired trends, in the shared order. The trending data already passed its checks before it was published. Once the list is more than 30 seconds old, stop showing suggestions. People can still search (sections 17 and 18).</details>

### Mistakes that cost points

- Sorting every match for short prefixes, without estimating how much work it takes.
- Storing prefix results on shared FST nodes.
- Promising 200 personalized candidates when each list has only 10.
- Personalizing a response after the CDN has already returned it.
- Assuming that `mmap` loads all the files into memory.
- Comparing a trend with a rate that was counted differently, or leaving out new searches.
- Using a method for complete words to correct a word the user is still typing.
- Continuing to show suggestions when safety or access checks don't work.
- Letting people's private searches become public suggestions.

---

## 23. Quick reference

| Topic | What to remember |
|---|---|
| Lookup | Check all completions if there are 100 or fewer. Otherwise, use the stored top 100. |
| Memory | The English index takes less than about 820 MB. All languages take up to about 5 GB, and the plan uses 6 GB for each version. |
| Traffic | There are 25 billion requests a day, with a peak of about 1 million a second. Four regions use 136 nodes, and any three can handle the peak. |
| Speed | Aim for 100 ms after sending a request. A 50 ms debounce makes it 150 ms after the last key. |
| Page checks | Show a response only if its text, locale, user and history version still match. |
| Index updates | Build it, check it, test it with copied requests, release it gradually, and switch one serving view at a time. |
| Popularity | Count each user once per query per day. Measure picks separately, and compare them with the usual rate for each position. |
| Trends | Add half of the increase above the usual rate for that time and day. Include new searches, and ignore overlays after any entry expires. |
| Personalization | Reorder up to 100 shared candidates and add the user's matching searches. Never use a shared cache. |
| Typos | Match unfinished text to nearby prefixes. Limit the work and keep exact matches first. |
| Removal | A node can use a block list for 30 seconds, and the CDN can keep a response for another 30. |
| Fallback | Trends, personalization and typo matching can be turned off. Safety and access checks can't. |

---

## 24. Related notes

- [Inverted Index](../09-specialized-structures/03-inverted-index.md) explains how to find and rank documents after someone submits a search.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md) covers CDN caching and popular keys.
- [Stream Processing](../08-async/02-stream-processing.md) explains windows and late events, which trending uses.
- [Count-Min Sketch](../09-specialized-structures/06-count-min-sketch.md) explains approximate counts and decay.
- [Counters, Top-K and Leaderboards](13-counters-and-analytics.md) covers other counts and top results.
- [Trie interview notes](../../dsa/trie-staff-interview-prep-go.md) cover trie code and problems.
- For the curriculum, see B5 in the [prompt index](../12-curriculum/03-prompt-index.md), section 4.3 in [Design Problem Patterns](../12-curriculum/04-problem-patterns.md), and drill D7 in [Drills](../11-drills/00-overview.md).

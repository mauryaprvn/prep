# Data Modeling And Key Design

A walkthrough of the discipline that sits underneath every distributed system, built one beat at a time. Each beat does one thing — sets up a problem, introduces one concept, or anchors an idea with a concrete example — and then stops, ready for the next move.

## The Failure That Wears A Costume

Most system-design failures I have watched at staff-level interviews are not what they look like.

They look like scaling failures. The candidate sketches a service, the interviewer pushes on load, and within a minute someone has said *"we'll shard it"* or *"we'll put a cache in front."* The diagram grows. The arrows multiply. By the end there is a queue, a cache, a read replica, a search index, and a quiet sense that nothing has actually been answered.

What was missing was never throughput. It was two sentences the candidate could not yet write down:

> *What is the key?*
> *What is the query?*

Until those two sentences exist — concretely, for the specific product in front of you — every infrastructure decision is guesswork. Sharding *what* by *which key*? Caching *what shape*, addressed *how*? You cannot answer those questions by naming a database. You answer them by modeling the data.

That is what this article is about: earning the right to reach for Cassandra, or Redis, or Elasticsearch, by first doing the unglamorous work that every one of those choices silently assumes you have already done.

The discipline has a shape, and the shape only runs in one direction:

> Product requirements → access patterns → entities and invariants → source of truth → keys → indexes, denormalization, caches → consistency and lifecycle → services and scaling.

The arrows do not flow backwards. The moment you start from *"I'll use DynamoDB and Redis,"* you have committed to answers for steps you skipped. Sometimes the answers are the right ones. Usually they are not, and the system pays for it later — at a scale where the fix is no longer a one-week migration.

So we are going to walk that pipeline from the top. The next move is to make the first arrow real: how do you turn an English product requirement into the kind of sentence the data layer can actually be designed against?

## What An Access Pattern Actually Looks Like

A product requirement is written for humans. It sounds like:

> *Show a user the last 50 messages in a channel, so they can pick up the conversation where they left off.*

That sentence is doing useful work — for designers, for product reviews, for a roadmap. It is doing almost no work for a data layer. The data layer cannot consume *"so they can pick up the conversation."* It needs the same idea rewritten in a more demanding form:

> **Given X, return Y, ordered by Z, with consistency C and latency L.**

That is the shape of an **access pattern**. Every word in it earns its place:

- **Given X** — what input the caller has in hand at query time. A `user_id`. A `channel_id`. A cursor. If you cannot name X, you cannot pick a key, because the key is *the thing the caller arrives with*.
- **Return Y** — what fields actually need to come back. Not "the message row" — the *fields*. Sometimes Y is small enough to live in a cache; sometimes it pulls a blob from object storage. The shape of Y silently decides how many stores get touched.
- **Ordered by Z** — what ordering, if any, the result must respect. *"Most recent first"* is an ordering. *"Highest score first"* is an ordering. *"Any order"* is also an ordering, and it is the cheapest one to satisfy — say so explicitly when it is true.
- **Consistency C** — what the caller is allowed to see relative to recent writes. *"Read your own writes"* is a contract. *"Eventual within a few seconds"* is a contract. *"Whatever, this is a leaderboard"* is also a contract. Pick one per pattern, not one for the whole system.
- **Latency L** — the budget. *p99 under 50 ms* and *p99 under 2 seconds* are different systems with the same English description.

Apply the shape to the message-history requirement and the sentence rewrites itself:

> Given a `channel_id` and an optional cursor, return the last 50 messages ordered by timestamp descending, read-your-writes for the sender and eventual within ~1 s for everyone else, p99 under 50 ms.

That second sentence is the one the data layer can be designed against. The key shape *falls out of it* — partition by `channel_id`, sort by `ts` descending, paginate with a cursor — without anyone yet having said the word *"Cassandra."* Pick the database after the access pattern is on the page, not before.

This is also why *"list the user's messages"* and *"get a message by id"* are not the same access pattern, even though they touch the same table. Different X, different Y, different ordering, different latency budget — different design. Treating them as one access pattern is how people end up with a single overgrown query that serves nobody well.

The reader now has the sentence shape. The next move is to see what falls out of it at scale: a translation table that turns a dozen common product requirements into their access-pattern form, and from there into the key shape the storage layer needs.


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

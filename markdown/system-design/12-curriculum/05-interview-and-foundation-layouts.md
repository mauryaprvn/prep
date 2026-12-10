# System Design Interview and Foundation Layouts

## 1. Live high-level design interview

| Elapsed time in a 60-minute interview | Stage | What to have on the board |
|---|---|---|
| 0–5 min | Scope and requirements | Agree on the core actions or system behaviors, usually two or three. Record the quality targets that change the design, such as peak traffic, latency, freshness, or availability. State the main correctness rule in one sentence. |
| 5–12 min | Entities, interface, and access patterns | Name the records or state the system needs. Sketch the public API, event contract, or internal interface. List the important reads and writes. Show the key or schema early if it determines correctness or routing. |
| 12–30 min | Baseline architecture | Draw the smallest end-to-end design that serves the agreed scope. Trace the main flows from input to result. Mark the authoritative state and any copies. Label the arrows with what moves and where a response or acknowledgment occurs. Confirm the direction with the interviewer. |
| 30–55 min | Deep dives | Pick one or two decisions with the greatest effect on correctness, performance, or reliability. Trace a concrete failure or overload case through the baseline, then compare alternatives and choose one against the agreed requirement. Follow the interviewer's priorities. |
| 55–60 min | Recap | State how the design meets the main requirement, summarize the trade-off you accepted, and name the next limit or measurement. |

Estimate when the result will decide something. Do it during scoping if it determines the shape of the system. Do it during a deep dive if it depends on the path you draw, such as the number of writes one published post creates. State the assumptions and units, then tie the result to the decision. For a pipeline such as a crawler, sketch the processing stages just before or while drawing the architecture.

A deep dive starts at a specific requirement. If two requests compete for one seat, trace how both can read it as available. Show how a conditional update lets only one request claim it and what the other caller receives. For a scaling decision, identify the first component that saturates and explain how the proposed change affects its load, cost, or guarantees. At staff depth, discuss rollout, rollback, ongoing cost, and ownership where they affect that choice.

The time boxes are a practice default. If a follow-up starts early, answer it and use the next natural pause to complete the core flow.

## 2. Foundation lesson

| Teaching stage | What the learner should be able to follow |
|---|---|
| 1. Concrete problem and rule | Start with a workload or operation that has a visible cost or failure. Give it one concrete input and state what behavior it needs. |
| 2. Smallest working model | Name the actors, where each piece of state lives, and the inputs and outputs of the operation. Define terms as the example needs them. |
| 3. Walk through operations | Trace the first operation, then repeat it against the state it left behind or trace the paired operation. Show before and after values when the state change explains the mechanism. |
| 4. Change one condition | Introduce a second process, a concurrent write, skewed traffic, or a timeout. Show which assumption changes, the resulting symptom, and the mechanism that handles it. |
| 5. Compare approaches | Name the condition that favors each viable option and its cost. Tie the comparison to a measurable input such as read rate, allowed staleness, or writes per key. |
| 6. Check and apply | Ask the reader to predict an outcome, then use the same mechanism in a small design prompt with a changed requirement. Place the answer after the question. |

Use headings that name the actual operation, such as “Filling the cache after a miss” or “Querying the latest orders for one customer.” Carry the same input across the walkthrough. Use a diagram for a path or state change and a table for a comparison. For a topic like database key design, the smallest model is the record layout and a query. For a topic like rate limiting, it is one decision against one quota.

### Caching

An event listing repeatedly reads `event:42` from the database. With cache-aside, the first request misses, reads the database, and fills the cache. The next request hits the cached copy. If the event changes in the database, the old copy can be served until it expires or the application invalidates it. When the key expires under concurrent traffic, several requests can miss at once. Coalescing those misses lets one database read serve the waiting requests.

At 1,000 reads per second, a 90% hit rate and one database read per miss yield 100 database reads per second in steady state. If the cache goes down and every request bypasses it, the database receives 1,000 reads per second. If only 300 reads per second are available for this endpoint, how much traffic must the application shed during the outage? With one database read per request, it must reject at least 700 requests per second. [AWS Builders’ Library](https://builder.aws.com/content/3K9TeXp6strMiJ4vhakpRD7BQWO/caching-challenges-and-strategies), [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md)

### Rate limiting

One account has a full token bucket with capacity five, refilled at two tokens per second. Each admitted request consumes one token. If six requests arrive together, five pass and the sixth is denied. With no other traffic, one more request can pass half a second later.

Give two gateways independent copies of the full bucket. Ask how many requests the account can get through immediately. Each gateway can admit five, for a total of ten. Local buckets avoid a network lookup and enforce a limit per gateway. An account-wide limit needs one shared bucket. Refilling, checking the balance, and consuming a token must happen as one atomic operation per account. [Redis rate-limiter documentation](https://redis.io/docs/latest/develop/use-cases/rate-limiter/)

### Database key design

Start with “Show the latest 20 orders for customer `c-17`.” In DynamoDB, use the customer ID as the partition key and a time-sortable `timestamp#orderId` as the sort key. Order `o-42` could have the sort key `2026-12-01T06:00:00Z#o-42`. Query `c-17` in descending sort-key order and collect up to 20 orders across pages if needed. [DynamoDB query key conditions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.KeyConditionExpressions.html)

Add “Find an order using only its ID.” The original query needs the customer ID. A global secondary index with order ID as its partition key supports the new lookup. The index adds write and storage cost and can lag behind the table. How can the caller that just created `o-42` read it immediately? The create response can return both pieces of the table key, which lets the caller make a strongly consistent read from the table. [DynamoDB global secondary indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html), [DynamoDB read consistency](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html), [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md)

## 3. Rate limiter interview outline

> Design a shared rate limiter for an API with multiple gateways.

1. Scope and requirements. Limit requests per authenticated account across all gateways in one region. Allow a short burst and return HTTP 429 when the account exhausts its quota. Assume a peak of 20,000 incoming requests per second and an added p99 latency budget of 5 ms. Ask what to do when the limiter is unreachable. Assume the affected route blocks requests when quota cannot be verified.
2. Entities and interface. A quota policy gives an account its refill rate and burst capacity. A bucket keyed by account ID holds the current balance and last refill time. The gateway asks for a decision for one request and receives allow or deny.
3. Baseline architecture. The gateway authenticates the caller and invokes the limiter before routing the request upstream. Limiter instances use the same authoritative bucket for an account. One atomic operation refills the bucket and consumes a token if one is available. The gateway forwards an allowed request or returns 429 for an exhausted quota.
4. Deep dives. With one check per incoming request, 20,000 requests per second require 20,000 decisions per second before retries. Check total capacity and peak load for the busiest account. Partitioning by account spreads different accounts across owners. Every request for one busy account still reaches the same owner. After a timeout, the gateway may have missed a decision that already consumed a token. Retrying can consume a second token for the same request. Under the chosen outage policy, the gateway rejects an unverifiable request with a service error.
5. Recap. The shared decision enforces a single account limit across gateways while the state owner is healthy. A slow or unreachable limiter can block the protected route. Measure peak per-account traffic and the added p99 latency before choosing a more complex design. [Distributed Rate Limiting](../10-problems/01-distributed-rate-limiter.md)

## 4. Use in this curriculum

Give the learner the original prompt before they read the worked solution so they can try scoping and drawing it. Use the live sequence to deliver a timed answer. The full design note unpacks decisions that may take only a sentence on the board. Start with a concrete example under **Understanding the problem** and follow it with requirements. Use a short callout when the opening needs a correctness rule or a common failure. Interface and baseline draw on access patterns, key design, authoritative state, and derived views. Deep dives draw on the scaling bottleneck, failure modes, and staff trade-offs. [Curriculum decision record](01-adr.md#bucket-writing-beats)

Foundation notes teach the mechanism before the design drill asks the learner to select it. Use the [rubric](02-rubric.md) to check that the learner can draw and explain the mechanism in 90 seconds, justify a choice with an access pattern, name two failure modes, and identify a common mistake. Use the [prompt index](03-prompt-index.md) to find a full problem where the mechanism matters.

## 5. Published approaches

| Guide | Published recommendation |
|---|---|
| Hello Interview | Start with requirements, core entities, and the interface. Draw a baseline and improve it during deep dives. Use estimates when they affect a design choice. A data-flow sketch is optional. [Delivery Framework](https://www.hellointerview.com/learn/system-design/in-a-hurry/delivery) |
| ByteByteGo | Agree on scope, reach agreement on a high-level design, examine the important parts in depth, and close with a recap and remaining limits. [A Framework for System Design Interviews](https://bytebytego.com/courses/system-design-interview/a-framework-for-system-design-interviews) |
| DesignGurus | Give scale estimation, API, and data model explicit space before the baseline. Use the closing stage for bottlenecks and failures. Estimation can move later if the architecture determines what to count. [Step-by-Step Guide](https://www.designgurus.io/course-play/grokking-the-system-design-interview/doc/system-design-interviews-a-step-by-step-guide) |
| Educative | Estimate after requirements. Treat the early storage schema as optional, place the API after the high-level design in the published sequence, and evaluate the design against the requirements before discussing the prompt's distinctive component. [RESHADED](https://www.educative.io/courses/grokking-the-system-design-interview/the-reshaded-approach-for-system-design) |
| Aced (formerly Exponent) | Put the API and data model with the baseline, give deep dives and scaling separate time boxes, and finish by reviewing decisions and alternatives. [How to Answer System Design Interview Questions](https://www.aced.io/courses/system-design-interviews/intro-architecture) |
| The System Design Primer | Define use cases and constraints, sketch a high-level design, examine core components, then address bottlenecks and scaling. [System Design Primer](https://github.com/donnemartin/system-design-primer#how-to-approach-a-system-design-interview-question) |

The live layout uses Hello Interview's early entities and interface and ByteByteGo's explicit wrap-up. Put the most important bottleneck in the deep dive so there is time to revise the design after identifying it.

For foundations, Educative teaches reusable components as small designs before composing full systems. Hello Interview distinguishes general concepts, technologies, and recurring design patterns. DesignGurus asks learners to understand the mechanism behind a choice so they can explain what happens when conditions change. Section 2 combines those ideas into a lesson that starts with a single operation and ends with an application. [Educative course structure](https://www.educative.io/courses/grokking-the-system-design-interview/course-structure-for-modern-system-design), [Hello Interview core concepts](https://www.hellointerview.com/learn/system-design/in-a-hurry/core-concepts), [DesignGurus System Design Basics](https://www.designgurus.io/course-play/grokking-the-system-design-interview/doc/system-design-basics)

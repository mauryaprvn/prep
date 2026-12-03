# Design a Ride-Hailing System

Design dispatch for a ride-hailing app. Ada (`R42`) and Ben (`R43`) request cars outside a Lagos station. Both searches return driver `D7`. Booking must choose who can receive that offer and still let the other rider find a car.

![O91 reserves R42 and D7. R43 cannot reserve D7, and a retry of R42 cannot reserve D8.](assets/ride-matching/01-one-driver.svg)

## 1. Finding a driver and reserving a driver

Even a fresh spatial index can return D7 to two workers before either writes. A conditional write on D7 resolves competition for that driver. A retry of R42 can also choose D8, whose driver key is free. The request needs a claim of its own.

> [!IMPORTANT]
> Each driver and each request can belong to at most one live offer or active trip. Creating an offer claims both. Accepting it transfers both claims to the same trip. Each rider account can have one active request across markets.

Dispatch combines a proximity query over moving points, travel time on a road network, and an exclusive reservation. These operations have different keys and freshness requirements. [Geospatial indexing](../09-specialized-structures/02-geospatial-indexing.md) · [Scarce resource reservation](07-scarce-resource-reservation.md)

## 2. Requirements

### Functional requirements

- A rider requests one car for a pickup, destination and product. The app can read the request's current state or cancel it.
- A driver goes online or offline and reports their location about every four seconds while online.
- Dispatch finds eligible drivers and sends one timed offer. The driver accepts or declines. Booking confirms a trip to both clients after acceptance commits.
- Decline, timeout or driver cancellation before pickup can reopen the search with its original queue time. The rider gets an explicit outcome when the search ends.

### Non-functional requirements

| Requirement | Target for the exercise |
| --- | --- |
| Search latency | p99 under 50 ms for local candidate lookup. |
| First offer | p99 under 5 s from submission to the first offer displayed in the driver app, for admitted requests with eligible connected drivers. Measure display acknowledgements. Report offer and confirmation rates across **all** submissions. |
| Location freshness | Start with a 12-second maximum observation age for candidates. Booking checks explicit offline state separately. |
| Correctness | One live offer or trip per driver and per request. Preserve acknowledged booking transitions through the loss of one availability zone. Region-wide recovery requires proof that the replacement has every acknowledged commit. |
| Isolation | One market owns a booking. Overload or an index failure in one market leaves others able to dispatch. |

### Clarifying questions (S5)

| Ask | Assume for this design |
| --- | --- |
| Is this a ride now, a scheduled ride, or a shared ride? | One party, one vehicle now. |
| Does matching end at a displayed offer or at acceptance? | Acceptance commits the trip. Measure machine dispatch and human response separately. |
| Can several drivers see the same request? | One live offer per request. The app has up to 15 seconds to respond, measured by the server's offer deadline. |
| Can drivers serve both sides of a city boundary? | Adjacent areas that share drivers belong to one dispatch market. |

### Out of scope (S4)

Pooling changes the assignment to a passenger itinerary with capacity and detour constraints. Scheduled rides need a future availability policy. Maps supplies pickup travel times. Pricing supplies the fare quote and its expiry. The dispatch interview covers how to use those dependencies and how to handle their failures.

## 3. Growth stages and workload sizing (S2)

![At 250 pings a second Lagos uses PostGIS. At 25,000 in one busy market, isolate GPS updates in Supply. At fleet scale, place markets separately and split hot cells. A burst of 100,000 requests a second needs capacity-aware admission.](assets/ride-matching/06-growth.svg)

At each stage, change the component that hits its limit. Separate GPS writes when their CPU, I/O or write-ahead log traffic hurts booking. Partition Supply when one owner misses its update or query budget. Use a market's actual peak mix of pings, cell crossings and searches to decide when to move.

At fleet scale use five million online drivers, including drivers on trips, and one busy market of 100,000 online drivers. The traffic figures below are exercise assumptions. Use 2,000 new requests/s globally for a sustained planning case and the original 100,000/s as a short **intake burst**. In the busy market, exercise 40/s sustained and 400/s in a local burst. The two burst figures describe separate load-test inputs. Find the largest real market and venue from the traffic distribution before buying capacity.

| Work | Fleet sustained case | Fleet intake burst | Busy market sustained → burst |
| --- | ---: | ---: | ---: |
| New requests submitted | 2,000/s | 100,000/s | 40 → 400/s |
| Location reports at a four-second interval | 1.25M/s | 1.25M/s | 25,000/s |
| GPS payload at 100 bytes per report | 125 MB/s | 125 MB/s | 2.5 MB/s |
| Latest positions at 200 bytes per driver | 1 GB | 1 GB | 20 MB |
| Searches if all requests enter, at 1.25 searches per request | 2,500/s | 125,000/s | 50 → 500/s |
| Route estimates if all enter, at 20 pairs per search | 50,000/s | 2.5M/s | 1,000 → 10,000/s |
| Offer creations if all enter, at 1.25 offers per request | 2,500/s | 125,000/s | 50 → 500/s |

The search and offer rows are offered work before admission, assuming the current retry mix. The two rates can diverge under load. A search can return no candidates. A proposal can lose a race. A driver can decline and free a slot for another offer. Count them separately. The position numbers exclude replication, network framing and index overhead. An hour of raw GPS at 125 MB/s would take 450 GB per copy. Keep a short replay window and a versioned checkpoint of current positions for recovery. A restarted shard replays from its checkpoint and checks the age of the observations before serving them.

Supply also limits accepted ride throughput. At an average of 20 minutes from acceptance to the driver's next availability, five million drivers could finish about 4,167 rides/s even if every driver were continuously busy. At 60% utilization the planning rate is 2,500/s. A 100,000 requests/s burst can be tested at the intake, but the system has to limit how many of those requests reach expensive search and how long it keeps them waiting.

## 4. APIs and data model

The phone creates a stable request token before sending its first booking attempt. Retrying the same token returns R42, including after a lost reply. Reusing it with a different pickup is an error. A rider who taps twice with different tokens still needs one active request. Register the active request against the rider's account with a conditional write.

| Interface | Inputs and result |
| --- | --- |
| `POST /ride-requests` | Rider token, pickup, destination, product and fare quote. Returns the request ID and current state. |
| `GET /ride-requests/{requestId}` · `POST /ride-requests/{requestId}/cancel` | The authenticated rider reads or changes that request. Both return its current state. |
| Driver location stream | Authenticated driver, session generation, sample sequence, capture time and coordinates. |
| `GET /drivers/me/offer` · `POST /offers/{offerId}/response` | The driver fetches their current offer or replies accept/decline to a specific ID. Acceptance returns the committed trip ID. |
| Supply and Booking calls | Search by market, pickup and product. Reserve by market, request ID, attempt, driver ID and proposal ID. |

### Booking records

![R42 and D7 both point to O91 after the reservation commits. O91 stores the pair and deadline. E91 is committed alongside the offer for delivery.](assets/ride-matching/14-booking-records.svg)

Use a transactional database for each market. Its primary owns booking state. Each market-local key includes the market implicitly. In the pilot the rider's active slot can be a row in the same database.

The outbox is a table of deliveries that still have to be attempted. The offer and its outbox entry commit together. A sender can therefore discover O91 after a worker crash. An index on pending offers ordered by deadline lets an expiry worker find due offers. An index on searching requests ordered by `queued_at` gives matchers a way to recover missed work. Store terminal offer outcomes long enough to cover client retries and keep a unique trip reference to the accepted offer.

When the fleet serves multiple markets, keep a small account-directory entry keyed by rider ID that binds the active request to its market. In one directory transaction, claim the rider's active slot and record the client token, booking parameters and assigned request ID. Retain the token result through the retry window even after releasing the slot. If the API crashes before the Lagos request exists, a retry or recovery worker uses that binding to create R42 idempotently. Clear the binding only after the market records a terminal result, and only if it still names R42. A directory outage can delay a new booking. It need not interrupt offers for registered requests.

### Derived views

A cell index answers nearby-driver queries. The server's latest valid sample supplies the position, and updates from the booking database supply a hint about availability. An old hint can include a busy driver or omit a free one. Only the first error reaches the reservation transaction, where the driver check rejects it. The second costs the rider a possible match until the view catches up. Monitor both by sampling index answers against recent observations and booking state.

The queue of waiting requests, the map on the rider's screen and the driver's push notification can also lag. A reconnect reads the market's request or current offer. A client never converts an old push into a confirmed trip on its own.

## 5. High-level design

![The driver edge feeds location reports into Supply. The matcher combines R42, nearby drivers and pickup times. Booking commits O91 and the delivery worker sends it. D7's accept returns to Booking.](assets/ride-matching/02-market-path.svg)

**Pilot.** Start with one dispatch application and PostgreSQL. Keep GPS positions in a separate table from driver booking state so a location write cannot hold the driver row needed for acceptance. Use a PostGIS GiST index on `geography(Point,4326)`, with `ST_DWithin(position, pickup, 2000)` for a two-kilometre shortlist. [PostGIS distance predicates](https://postgis.net/docs/ST_DWithin.html)

**Separated services.** Supply takes the high-rate writes. Booking owns requests, holds and trips. If a matcher crashes before committing, another worker finds R42 through the searching index. After commit, the delivery worker finds E91 in the outbox. The driver app reads the current offer on reconnect.

The driver edge holds one authenticated, long-lived connection per online session and routes both pings and outgoing offers. Five million sessions at an illustrative 32 KB of socket, TLS and application state need about 160 GB across edges before headroom, separate from the 1 GB of coordinate records. Measure reconnect and heartbeat load as well as memory. On a reconnect burst, accept new sessions gradually and keep the newest sample instead of forwarding a backlog of old positions. [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md)

## 6. Indexing moving drivers

### Ordering pings across cell boundaries

![Search both cells around the pickup. D7 returns to A at version 83, so the delayed version-82 removal is ignored.](assets/ride-matching/03-cell-crossing.svg)

D7 logs in and receives a server-issued session generation. Within that session the phone numbers GPS samples in capture order. A driver-keyed location worker validates the session and applies reports in increasing sequence. Track observation age as well as arrival time. A phone can upload an old fix over a new connection. Reject old samples using a checked capture time with bounded clock skew, and expire silent connections using server time. On reconnect, require a fresh fix when the age cannot be established.

Give each cell owner a map from driver ID to versioned location. For the move above, the driver-keyed worker publishes an add to B at version 82 and a removal from A through version 82. Delivery can be retried. A cell applies a mutation only if it is newer than the last one it processed for that driver, including removals. This matters if D7 returns to A at 83 before the delayed removal arrives. Keep removal versions through the replay window, or rebuild the shard from a consistent checkpoint before consuming older events.

Both cells may briefly contain D7. Dedupe before asking Maps for a route. A reader may also miss D7 temporarily, for example if B is unavailable. A later fresh ping repairs membership in the current cell, and old entries age out. Going offline invalidates the session for new pings and changes the durable driver flag, which Booking checks even when the cell still lists D7.

### Reading the cells around a pickup

A pickup just inside A can be closer to D7 in B than to any car in A. Use a grid such as H3 to turn a coordinate into a cell ID. Read the pickup cell and its neighbors together, group the cell IDs by owner for parallel reads, and widen the search if too few candidates survive. H3's `gridDisk(cell, k)` returns cells within a number of adjacency steps. The distance in metres covered by those steps depends on the cells and the pickup's position. [H3 grid traversal](https://h3geo.org/docs/api/traversal/)

Filter by product, observation age and actual distance to the pickup, then cap the shortlist, for example at 20 candidates. Apply service-area or airport pickup rules before routing. A cap on rings, candidates or elapsed time makes this an approximate dispatch search. If a product promises *every* driver within two kilometres, read a covering that includes every cell intersecting that circle and filter the coordinates by exact distance. Stopping once 20 drivers appear cannot deliver that promise.

### Choosing the partition

Smaller cells reduce the number of drivers examined per cell and increase the number of cells read per search. Larger cells reverse that trade. Record cells read, candidate rows examined, useful candidates returned and owner fan-out per request. For H3, an average hexagon is about 0.74 km² at resolution 8 and 0.105 km² at resolution 9. Compare those resolutions with real driver densities and pickup radii. Use the actual coordinate for final distance and polygon checks. Geohash with explicit neighbor coverage and S2 with a region covering also work. H3 fits incremental neighbor reads, while S2 can suit a service that already stores cell ranges and arbitrary region coverings. [H3 cell statistics](https://h3geo.org/docs/core-library/restable/) · [Index comparisons](../09-specialized-structures/02-geospatial-indexing.md)

For deployment, group neighboring fine cells under one owner where practical. To move a group, copy its entries, replay updates through a known position and then change the cell-to-owner map. A stale routing entry can be redirected to the new owner. The cell IDs used by searches stay the same.

A smaller market can use a Redis geospatial key per market and product. A radius query reads one key, which keeps the operational cost low while that key fits one server's update and query budget. Splitting the key across geographic areas requires dispatch to query every area that intersects the search. A dedicated Supply service takes on that routing work when the extra capacity justifies operating it. [Redis GEOSEARCH](https://redis.io/docs/latest/commands/geosearch/)

![An airport cell with 8,000 reporting drivers sends 2,000 pings per second to one owner before a split. Four driver buckets each receive about 500 and a full cell read fans out to all four.](assets/ride-matching/07-hot-cell.svg)

Adding servers leaves an airport cell on one owner if the partition key is still the cell ID. Bucketing by driver spreads its writes and increases lookup fan-out. Split only cells that breach the owner budget. Use a versioned placement map for the split. Backfill the buckets, replay through a known offset, and switch reads and writes together or let the old owner forward to the new ones during cutover. Judge the split by both per-owner update latency and the merged search tail. If the airport assigns drivers in arrival order, maintain a separate durable eligibility queue for the pickup zone. The nearest of 20 cars in a parking lot may be twentieth in line.

## 7. Ranking by pickup time and matching a batch

![D7 sits 300 metres away across a divider but takes a longer route than D8. A routing overlay replaces a chain between two boundary intersections with a summary edge that can be recomputed for traffic.](assets/ride-matching/08-road-routing.svg)

Supply uses straight-line distance to find a shortlist. Maps ranks the shortlist using directed travel times from each driver to a legal pickup entrance. Remove pairs with no route. A routing table can return multiple durations in one response, although the server still pays for the pairs it computes. [OSRM Table service](https://project-osrm.org/docs/v5.24.0/api/#table-service)

### Computing the route estimate

A baseline shortest-path search expands intersections in order of accumulated travel time. With many drivers headed for the same pickup, a search from the pickup on reversed edges can reuse work across origins for a fixed weight snapshot. Production routing can also preprocess the graph. Contraction Hierarchies assign intersections ranks and add shortcuts as lower-ranked intersections are removed. A query searches upward from both ends, following reverse directions on the destination side, and joins at a common intersection. Ordinary shortcuts depend on the weights used during preprocessing. [Contraction Hierarchies](https://publikationen.bibliothek.kit.edu/en/1000015090)

Customizable Route Planning partitions the road graph into areas and stores shortest directed travel times between boundary intersections. The figure's right panel shows a single such summary edge. When traffic changes, Maps can reuse the partition and recalculate metric-dependent travel times before publishing another version. The query uses local street edges near the endpoints and summary edges between them. Key a short-lived ETA cache by directed snapped origin, pickup entrance, routing profile and weight version or traffic time bucket. Carry the estimate's age in the result. [Customizable Route Planning](https://www.microsoft.com/en-us/research/publication/customizable-route-planning-in-road-networks/)

### Two requests at the station

![Arrival order gives Ada D7 and Ben D8 for 11 total pickup minutes. Joint assignment gives Ada D8 and Ben D7 for five.](assets/ride-matching/04-pickup-times.svg)

Start again with both riders searching. The second pairing trades a minute of Ada's time for seven of Ben's. Compare the savings with the delay of forming a batch. [Uber's description of batched matching](https://www.uber.com/us/en/marketplace/matching/)

### Choosing pairs under a deadline

Represent each request and each driver as a vertex. Draw an edge only when the pair is eligible and Maps has a usable ETA within the pickup limit. Each selected edge consumes both endpoints. For this exercise, first maximize the number of feasible pairs, then minimize their total pickup time. Minimizing only the sum of selected ETAs would make choosing zero pairs look optimal.

For a small group where most pairs are eligible, a linear assignment solver such as the Hungarian algorithm can use a cost matrix. To allow a request to wait, add dummy driver choices with a deferral penalty. With at most `n` pairs and a maximum feasible ETA of `T`, a penalty above `n × T` makes serving one more request preferable to any possible savings in driving time. Forbid ineligible edges. Where several choices serve the same number, an age preference can give an older request priority. Cap the total search duration and tell the rider when the system stops looking.

Drivers shared by two requests connect their choices. Split groups that share no drivers and solve those groups independently. In a large connected group, a dense square solver can take cubic time in the padded dimension. Cap the solve time and keep a feasible fallback, such as taking feasible edges in increasing ETA order while skipping either endpoint once used. That shortcut can serve fewer riders or increase pickup time. Record those differences in replay. A feasible proposal still needs a reservation because another worker can act during the solve.

At 40 requests/s a one-second market window collects about 40 requests on average. Only requests with overlapping candidates benefit from waiting. A fixed one-second window also adds about half a second on average for uniformly arriving requests. Dispatch immediately in quiet areas. In dense areas, compare a short window with immediate dispatch on time to pickup, the share of requests served, and long waits. Shorten the window when the oldest request has little time left before the first-offer target.

### Three requests in the same batch

![Hungarian method for R42, R43 and R44. The original ETA matrix reduces to zeros covered by column D7 and row R44. Subtracting the smallest uncovered value, one minute, creates the zero that lets R42 take D8. Read the total of 12 minutes from the original matrix.](assets/ride-matching/09-assignment.svg)

Add R44 and D9. Every complete assignment uses each row and column once, so row and column shifts preserve the ordering by total cost. Two covering lines show why the first set of zeros cannot supply three distinct pairs. Adjusting by the smallest uncovered value creates another zero, and the original matrix gives the final pickup times. Keep forbidden edges forbidden throughout. [Kuhn's assignment method](https://onlinelibrary.wiley.com/doi/10.1002/nav.3800020109)

Choose a dense solver for small, dense components. For an airport-sized component with few feasible edges per rider, a sparse min-cost flow model gives each rider and driver unit capacity and puts ETA on the feasible edges. Push flow to its feasible maximum and minimize cost at that flow. Benchmark it against the dense solver using the actual component size and edge density. An operator can also cap component size by pruning edges with a measurable loss of match quality. Measure that loss against the work saved before turning the cap on.

## 8. Issuing an offer and accepting it

### Reserving both sides

Follow the immediate-dispatch branch, where the matcher proposes R42 with D7. All code that mutates an existing pair takes row locks in the same order, first request, then driver, then offer if it exists. Read authoritative state again after acquiring the locks. In PostgreSQL, a competing row update or locking read must wait for the current holder to finish. [PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)

```text
begin market transaction
  lock request R42 and driver D7
  require R42 is searching for this attempt and within its deadline
  require D7 is online, eligible, free, and owned at this epoch
  insert pending offer O91 for (R42, D7), expiring in 15 seconds
  set R42 to offered(O91) and D7 to held(O91)
  insert outbox event E91 for D7
commit
```

Roll back the whole proposal if either check fails. Unrelated pairs can commit independently. Store the proposal ID with O91 under a unique key. A retry after an unknown commit outcome can return that offer before attempting a new reservation. A request advances its attempt number when it returns to searching, so an old worker cannot create a new hold with a proposal from the previous attempt. A conditional multi-item transaction can implement the same checks in another store.

### Turning O91 into a trip

![In one commit, request R42 and driver D7 move from holding offer O91 to trip T5. O91 records the result, and the outbox queues the rider update.](assets/ride-matching/15-accept-transaction.svg)

The accept command carries O91 and the authenticated driver's identity. An offer keeps the request ID and driver ID it was issued for. The service looks up that pair, locks those rows in order and checks the authoritative deadline using database time **after** any lock wait. In PostgreSQL read `clock_timestamp()` at the check, since `now()` reports when the transaction began. [PostgreSQL clock functions](https://www.postgresql.org/docs/current/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT)

Accept only while O91 is pending, both rows still reference it, and the deadline has time left. A duplicate command reads the saved result even after the deadline.

Expiry uses the same locks. A delayed cleanup worker can leave a held row in storage beyond the deadline. That delays reassignment, but the deadline check already prevents late acceptance. On expiry or decline, release the pair only while both rows still reference O91. Make D7 free if still online, mark the outcome on O91, and return R42 to searching with its original queue time if the rider still wants a car.

![O91 expires, O92 reserves R42 with D8, and a late accept for O91 returns its expiry without changing O92.](assets/ride-matching/05-late-accept.svg)

Resolve a response by its offer ID. R42 can already point to a new offer by the time D7's response arrives.

### Cancellation, decline and retried delivery

| Event | Committed transition | What the client sees |
| --- | --- | --- |
| Ada cancels while R42 is searching or offered | Lock R42. If offered, lock its driver and offer, cancel the offer and release the driver. Mark R42 cancelled in the same transaction. | Ada sees cancelled. A driver who later taps the old offer sees that it ended. |
| Cancellation races D7's accept | The second operation sees the outcome committed by the first. If accept commits first, apply the before-pickup trip cancellation policy to T5. | Both clients converge on the stored trip outcome. A cancelled request never returns to the queue on its own. |
| D7 declines or goes offline while held | End O91 and release R42 under the pair checks. Going offline also disables new reservations. If the driver is held, re-read their current pair under the request-first lock order before updating both sides. | Ada keeps her queue time. Exclude D7 from this request's next attempt. |
| D7 cancels T5 before pickup | Close T5, release its driver and reopen the same request if Ada still wants a ride. Later acceptance creates a new trip ID. | Ada can distinguish rematching from a new booking. A delayed command for T5 cannot end the replacement trip. |
| Sender crashes after delivering O91 but before marking E91 sent | Retry delivery by event ID. App deduplicates O91 and checks its current state and deadline on reconnect. | At most one valid offer exists even when the same notification arrives twice. |

At pickup, advance T5 to in-progress. On completion, close T5, mark R42 completed and release D7 in one transaction conditioned on T5 still being their current trip. The rider-account binding can then be cleared.

Record separately whether the app displayed the offer, whether it expired, and whether the driver declined. Choose a retry policy from those outcomes in section 11.

## 9. Scaling search, routing and booking

![At 100,000 submissions per second, sending every request through 1.25 searches with 20 candidate edges asks Maps for 2.5 million pair estimates per second. In a busy market, capping each search at eight pairs and reusing 25% of estimates cuts 10,000 uncached pairs a second to 3,000.](assets/ride-matching/10-routing-capacity.svg)

The busy-market estimate assumes a Maps replica sustains 2,500 pairs/s at the latency target, with a 60% operating budget before failure headroom. Both cases process the same number of searches. The lower figure depends on the eight-edge cap and 25% reuse holding in that market. Replay should test how often the eight-edge cap omits the best reachable pickup or drops an otherwise feasible match. A server that computes a dense table for a sparse set of pairs can do more work than either estimate, so benchmark the actual request shape.

Give each market a bounded queue, a per-request deadline, and budgets for candidate rows, route pairs and concurrent RPCs. For the five-second target, start with stage budgets of 1 s for admission and the batch window, 50 ms for search, 300 ms for Maps, 100 ms for solving, 200 ms for booking and 1 s for delivery acknowledgement. This leaves 2.35 s for intake, retry and variation. These are deadline allocations. Measure actual end-to-end p99 across correlated delays and stop a stage when its remaining budget runs out. Admit only as much work as can finish before the queue budget expires. Inside that budget, older requests get a turn and retries consume capacity too. Reduce the shortlist or route only the most promising edges before sending work to a saturated Maps queue. If pressure persists, reject new submissions at the edge before creating booking rows. Existing requests can still read their current status or cancel. Enforce admission authoritatively per market before adding a request to the search queue, and apply the rider's idempotency token so a lost reply does not admit a second search. Check search admission, offer display, acceptance and pickup together by market and zone.

At an upper envelope of 125,000 issued offers/s, four row changes to issue and roughly four to resolve produce about one million booking row changes/s across markets before trip creation, request registration, indexes and failed proposals. Holding all offers for 15 seconds would imply up to 1.875 million simultaneous holds at that rate. Measure distribution and lock wait, not just total rows/s. A venue can keep many workers competing for the same D7 even when its market primary has spare I/O. Assign each pickup queue to one scheduling worker at a time, share candidate reads within a batch, and send losers back with bounded retry. Check that lease handoff recovers queued requests. A stale worker may still submit a proposal, and Booking rejects it if the attempt or resources have changed. Correctness still comes from Booking.

A fine H3 cell is a good search key and a poor booking boundary. Two drivers on opposite sides of one cell edge can serve the same request. Splitting the solver along that edge can hide good pairs or cause two solvers to choose D7. Keep connected candidate groups together until they breach the solver budget. Then use overlapping candidate reads and bound how much work each scheduler can generate across the boundary. If the busiest market outgrows a single Booking primary, consider a regional database that supports atomic transactions across its partitions. Partition request and driver rows by their respective IDs and measure the extra coordination on a proposal touching both partitions. Move that market's ownership at a known log position with a fenced cutover. Smaller markets can share a physical database as long as their routing, quotas and recovery are independently controlled. Measure p99 claim latency and failure behavior with realistic cross-partition conflicts before making that move.

## 10. Failures and regional ownership

| Symptom | What to inspect | Recovery and user outcome |
| --- | --- | --- |
| Cars vanish from one neighborhood after a restart | Map missing cells to their owners. Check last applied versions and fresh-ping counts by cell. | Restore a checkpoint and replay newer updates, or repopulate from fresh pings. Mark partial search responses and retry within the request budget. Report limited availability while coverage recovers. |
| The route service times out at the station | Separate unreachable pairs from timeouts. Compare queue time, RPC time and traffic-data age. | Use a recent cached estimate keyed by directed origin, destination and routing profile where policy permits it. If there is no acceptable estimate, defer the pair. A river crossing makes a distance-only fallback risky. |
| An offer appears on the phone with one second left | Compare database commit time, outbox age, send time and display acknowledgement. | Suppress an expired offer at delivery, let expiry release the pair, and reattempt within the rider's search deadline. |
| A venue floods the queue | Check oldest request age, candidates per request, routing load, solve time and failed reservations for the same few drivers. | Cap search and solver work. Use bounded retries with jitter, keep older requests eligible and stop accepting extra work that cannot meet the declared wait limit. Show the rider the delay or the no-driver result. |
| Booking stops acknowledging writes | Check the market's writable primary and synchronous replicas. A timed-out commit has an unknown outcome. | Retry or read by the same request or offer ID. Pause new binding offers until the authoritative writer is available. The app can still show recent positions. |

Keep both ends of a booking in one market transaction domain. A driver has one dispatch home at a time. A border crossing may update the map, but changing booking ownership requires draining any live offer or trip, disabling the old home and advancing a durable ownership generation before enabling the new home. Each market checks the driver's ownership generation when it reserves them. A delayed command to the old home must see a disabled driver or an obsolete generation. A partition that prevents proving release delays the transfer.

![Region A acknowledges O91 at log position 1842. A standby with only 1841 stays read-only. A replacement with 1842 can take writes once the old writer is fenced and the new epoch is active.](assets/ride-matching/11-region-failover.svg)

Choose the failure boundary before choosing replication. Synchronous cross-region replication adds a wide-area acknowledgement to booking commits and protects them through region loss. An asynchronous copy can recover only through its last durable position. Keep bookings paused if any acknowledged state is missing. Fence the old writer at commit through quorum or a write authority, since changing DNS leaves existing connections alive.

## 11. Design tradeoffs, migration and operations

### Decisions to defend

| Choice | Alternative and tradeoff | When to change it |
| --- | --- | --- |
| Use a market transaction to reserve both records | One conditional driver key handles claims on that driver only. A serialized market owner can enforce both holds, with one log and a fenced writer for the entire market. Row transactions let unrelated pairs commit concurrently. | Move to a regional transactional store with cross-partition commits when the busiest market outgrows a primary. |
| Keep one logical dispatch market for shared supply | Independent neighborhood markets reduce contention and failure scope. Drivers near the boundary become harder to share, and cross-market booking needs explicit ownership transfer. | Split where candidate overlap stays low enough to preserve pickup times and match rate. |
| Batch overlapping requests, dispatch sparse demand immediately | Immediate matching removes queue delay. A batch can save driving time when riders compete for the same cars. | Change window size using time to pickup, long waits and acceptance, with replay followed by a market-level experiment. |
| Use H3 for search and cap routing work | A single PostGIS or Redis index is simpler. Cell partitioning spreads updates but increases fan-out and adds versioned handoffs. | Split by evidence from owner latency, and choose the route cap from its measured loss of good pairs. |

### Moving location reads without stopping dispatch (S1)

![PostGIS remains the serving index while a consistent snapshot and later feed updates populate Supply. Shadow reads compare the two. Route reads to Supply with PostGIS kept current for rollback.](assets/ride-matching/12-index-migration.svg)

Keep a version for each driver's position. A consistent snapshot and a feed cursor put Supply at a defined starting point. A partitioned feed needs one cursor per partition. Shadow reads should compare pickup coverage at boundaries, best reachable ETA and p99 latency. Record input versions so a moving driver can be distinguished from an index error. Keep PostGIS current through a local peak so routing reads back is enough to roll back.

Replay candidate snapshots and ETAs to compare matching policies. Driver response to an offer they never saw is unknown in replay. Test that effect by assigning whole markets or alternating time windows with a drain period. Two policies assigned by rider compete for the same cars.

### Declines, parallel offers and pricing

![A silent 15-second offer holds one driver for 15 driver-seconds. Three offers held until D8 accepts at seven seconds consume 21 driver-seconds.](assets/ride-matching/13-offer-policy.svg)

A driver who explicitly declines a destination may decline it again immediately. Start with a short exclusion scoped to that driver and request. An expiry after failed delivery points to a connection problem. A recent decline caused by transient pickup distance can instead get a penalty that decays as the driver moves. Compare acceptance after retry, long waits and repeated offers per driver. When many drivers decline at one venue, inspect pickup restrictions and delivery first, then widen the search within the pickup limit. Respect the rider's product requirements and close the request at its search deadline.

Parallel offers can reduce time to acceptance and spend more driver-seconds on each searching rider. The change requires several pending offers per request, one winning accept on R42, and revocation of the other holds. Measure acceptance latency, held driver-seconds and taps on revoked offers together. Use one offer while driver capacity is scarce.

Pricing sees searching demand and available supply by zone. A fare increase can attract drivers to the zone after a delay. If a controller responds instantly to an imbalance and the matcher also favors the high-fare zone, the two policies can send too many drivers there before the next sample. Compare recent demand with predicted arrivals, limit changes in the quote, and bound any fare-related assignment preference by the pickup ETA limit. Keep pricing updates independent of the booking transaction so a slow rollout of a fare policy cannot interrupt acceptance.

### Team contracts (S3)

| Owner | Contract | Responsibility when it fails |
| --- | --- | --- |
| Supply | Versioned position updates and bounded nearby searches, including coverage and observation age | Recover cell membership and expose stale or partial results. |
| Maps | Directed pickup ETA or an explicit unavailable result for each proposed pair | Identify stale traffic data, routing gaps and timed-out requests. |
| Dispatch policy | Ordered waiting requests and scored proposals with a time budget | Bound queue age, exclusions and fallback work. It can run a shadow policy without issuing offers. |
| Rider account directory | One active request and its market per rider | Recover incomplete registrations with the same request ID. |
| Booking and trip lifecycle | Idempotent request creation, atomic pair reservation, offer response, cancellation and current state | Recover the recorded outcome, release expired holds and publish committed changes. |
| Mobile delivery | Deliver an offer ID and deadline, acknowledge display, fetch current state after reconnect | Retry within the deadline and distinguish delivery from acceptance. |

Choose an alert that corresponds to a rider outcome. A normal citywide median pickup time can hide an airport with almost no matches. Break down search-to-offer latency, accepted trips per request, time to pickup and oldest waiting request by market and pickup zone. Count failed claims by reason. Contention for the same five cars calls for a different change than a backlog of unprocessed expiries. Canary by market. Keep separate switches for batch policy, ETA fallback and new offer issuance so a bad scorer can be rolled back while already-issued offers remain answerable.

## 12. Canonical prompts

| Prompt | Reusable mechanism | Change to the design |
| --- | --- | --- |
| Uber or Lyft | Moving supply, road ETA, exclusive reservation | Match now and handle a driver's time-limited response. |
| Food delivery | Nearby eligible couriers and driving time | Include restaurant ready time. Carrying two orders needs route insertion with capacity and delivery deadlines. |
| Nearby restaurants or friends | Cell covering and exact distance | Restaurants move rarely. For a small authorized friend list, fetching those friends' latest positions can cost less than searching all users nearby. |
| Scheduled airport pickup | Market ownership and eligibility | Reserve future capacity or explicitly promise only a later search. Track flight time changes and pickup-zone rules. |

## 13. Interview drill

Design ride-hailing dispatch in 45 minutes. Spend five minutes agreeing on scope and targets, five on workload and capacity, eight drawing the market architecture, 17 on the search and booking deep dives, and 10 on scaling, failures and tradeoffs. On the board, trace R42 once. Then show the race when two matchers choose D7 and the failover when the booking writer disappears after acknowledging O91. Explain which operation decides each outcome.

### Two matchers reserve different drivers for R42. Which write must they share for one to lose?

<details><summary>Check the answer</summary>
Both must lock or conditionally update the same request row from searching to offered. The losing transaction rolls back its driver claim. A driver-only conditional write lets both succeed.
</details>

### A venue has 8,000 online drivers sending every four seconds. You split its cell across four owners. Which load falls and which load grows?

<details><summary>Check the answer</summary>
The cell receives 2,000 updates/s. With balanced driver hashing, each owner gets roughly 500/s. A lookup covering the full cell must query four buckets and merge their candidates. Measure tail latency when one bucket is slow.
</details>

### At the station, how much can batching save? When does the extra wait erase the gain?

<details><summary>Check the answer</summary>
Driving time falls from 11 to five rider-minutes. The batch can add up to six rider-minutes of total waiting before the gain disappears, or three minutes each if the delay is equal. The five-second first-offer target imposes a much smaller practical limit.
</details>

### D7 accepts O91, the server commits T5, and the response disappears. Fifteen seconds later, what does a retry return?

<details><summary>Check the answer</summary>
O91 already records accepted with trip T5. Return that result to D7. The deadline decides whether a pending offer can be accepted. It cannot reverse a committed acceptance.
</details>

### Draw the design in 90 seconds. Then take away the location service and the booking primary in turn. What can the rider still do?

<details><summary>Check the answer</summary>
Draw the position path into a cell index, nearby search and routing into a matcher, and the pair transaction followed by delivery. With Supply down, new searches lose candidates, but an outstanding offer can still be answered. With Booking down, positions can still update, but both a new claim and an acceptance must wait for authoritative state.
</details>

### The route queue fills while available cars are scarce. Where do you limit work?

<details><summary>Check the answer</summary>
Cap search admissions before creating a Maps backlog. Charge retries and all routed pairs against the same market budget. Shorten the shortlist only if replay shows acceptable loss in coverage. Keep reporting the outcomes of rejected and unserved requests, since latency for successful offers alone will hide the shortage.
</details>

### The surviving region has log position 1841. D7 has already seen O91 from 1842. Can it accept?

<details><summary>Check the answer</summary>
The surviving copy cannot determine whether O91 is still pending, accepted or cancelled. Recover the acknowledged prefix and fence the old writer before accepting more commands. Then handle the driver retry by O91.
</details>

## 14. Related notes

- [Geospatial indexing](../09-specialized-structures/02-geospatial-indexing.md) covers cell boundaries, radius queries and the choice among H3, S2, geohash and tree indexes.
- [Idempotency tokens](../06-consistency/04-idempotency-tokens.md) explains how to preserve the result of a command when its response disappears.
- [Idempotency for external effects](../06-consistency/06-idempotency-for-external-effects.md) follows a committed action across a delivery boundary.
- [Scarce resource reservation](07-scarce-resource-reservation.md) develops timed holds and confirmation for inventory with a fixed location.

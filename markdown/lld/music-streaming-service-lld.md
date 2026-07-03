# Music Streaming Service LLD

## Interview Positioning

"Design Spotify" is usually an HLD prompt, but if the interviewer asks for
**low-level design**, they are not asking for Kafka partition counts, CDN
placement, or global recommendation ranking. They are testing whether you can
model a rich product domain without turning it into a pile of CRUD classes.

At LLD altitude, the interesting problem is a **playback engine plus user library
system**:

- a user can search, browse, and play tracks, albums, artists, and playlists;
- playback has mutable state: play, pause, seek, skip, queue, shuffle, repeat;
- a user may have multiple devices, but only one active playback session should
  own control unless the product explicitly supports group listening;
- subscription and region rules decide whether a track can be streamed;
- offline downloads are cached copies with entitlement checks, not permanent
  ownership;
- recommendations, search ranking, transcoding, CDN, and analytics stay behind
  interfaces.

The staff-level signal is naming ownership precisely:

> **Catalog owns metadata, Library owns user collections, Entitlement owns
> permission to play, PlaybackSession owns ordered playback state, DeviceSession
> owns a live connection, and QueuePolicy owns how "next track" is chosen.**

The shallow answer puts a `List<Song>` on a `User`, stores `isPlaying` as a
boolean, and lets every device mutate the current song. The rigorous answer
separates immutable catalog data from user state, treats playback as a state
machine, makes queue evolution explicit, and hides distribution-heavy pieces
behind contracts that can be swapped later.

---

## What Are We Designing?

An in-process music streaming service core that supports:

- catalog entities: artist, album, track, playlist;
- user library operations: like/unlike track, follow playlist, create/update
  playlist;
- playback operations: play, pause, resume, seek, skip next/previous;
- playback queue modes: normal, shuffle, repeat off, repeat one, repeat all;
- active-device control: one authoritative playback session per user;
- subscription and regional entitlement checks before streaming;
- offline download management for premium users;
- recommendation and search seams, without implementing ranking internals.

Not in scope: audio encoding/transcoding, CDN token generation details, payment
billing workflows, distributed cache topology, global search index design,
ML-ranking internals, social graph scale, podcast ads, royalty accounting, and
multi-region failover. Those are HLD or product-specialist topics.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Are we designing LLD or HLD? | LLD means domain model, interfaces, state machine, queue algorithms, and concurrency ownership. HLD would add storage, CDN, indexing, sharding, and capacity. |
| Is only one device allowed to play per user? | Yes means a per-user `PlaybackSession` has one active `DeviceID`; device handoff is a state transition. No means group sessions or family sessions need extra coordination. |
| Do free users have playback restrictions? | Free-tier rules affect `EntitlementService` and `QueuePolicy`: ads, limited skips, shuffle-only album playback, and lower quality. |
| Can tracks be unavailable by region? | Yes means every play request must check `(trackID, country, subscription)` before generating a stream. |
| Are playlists collaborative? | Collaborative playlists need edit permissions, optimistic versioning, and append/remove audit events. Private playlists are simpler. |
| Is offline playback supported? | Yes introduces `DownloadManager`, cache validation, expiry, and a local playable asset reference. |
| Do we model recommendations deeply? | Usually no for LLD. Treat recommendations as `RecommendationProvider`; focus on how playback consumes its output. |
| Is queue persistence required across app restarts? | Yes means queue snapshots are stored. No means queue is volatile session state. Spotify-like behavior usually persists recent context and queue. |

**Assumptions for this design:** LLD scope; one active playback session per user;
multi-device handoff; free and premium tiers; region-aware track availability;
regular and collaborative playlists; offline download for premium users; queue
snapshots persisted; recommendation/search internals hidden behind interfaces.

---

## How We Derive the Entities

Start from the problem-domain nouns, then filter for software responsibility.
The trap is treating every visible product noun as an entity. "Home page",
"radio", and "daily mix" are often query or recommendation surfaces, not core
state owners.

**Step 1: Nouns from the problem statement:**

> user, artist, album, song, track, playlist, queue, device, session, player,
> subscription, region, stream, download, cache, recommendation, search, genre,
> like, follow, shuffle, repeat, skip, ad, history.

**Step 2: Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| User | Yes | Identity and ownership root for library, devices, subscription, and playback session. |
| Artist | Yes | Catalog entity linked to albums and tracks. |
| Album | Yes | Catalog entity containing ordered tracks and release metadata. |
| Song / Track | Yes as `Track` | The playable catalog item. Use one canonical term to avoid duplicate concepts. |
| Playlist | Yes | User or system-owned ordered collection of track references. Can be collaborative. |
| Queue | Yes | Mutable playback ordering state, separate from playlist/album context. |
| Device | Yes | Endpoint that controls or renders playback. |
| Session / Player | Yes as `PlaybackSession` and `DeviceSession` | Playback session owns player state; device session owns live connection. |
| Subscription | Yes | Drives entitlement, quality, ads, skip limits, and offline support. |
| Region | Field/value | A play constraint on availability, not an independent aggregate. |
| Stream | Boundary | `StreamProvider` returns playable stream info; CDN details are hidden. |
| Download / Cache | Yes | Offline asset lifecycle with expiry and entitlement validation. |
| Recommendation | Interface | Ranking internals are outside LLD; the service consumes recommendations. |
| Search | Interface | Indexing/ranking are outside LLD; the service consumes search results. |
| Genre | Value/tag | Metadata for browse/search/recommendation. |
| Like / Follow | Operation/event | Stored in library collections, not separate entities. |
| Shuffle / Repeat / Skip | Policy/state | Queue behavior, not entities. |
| Ad | Boundary/event | Free-tier monetization can be injected through `AdPolicy`; not core catalog. |
| History | Yes | Append-only playback events for resume, recommendations, and audit. |

**Step 3: One responsibility per surviving entity:**

```text
MusicService          -> application facade for catalog, library, and playback commands
CatalogService        -> read-only metadata access for artists, albums, tracks, playlists
LibraryService        -> user-owned likes, follows, playlists, and saved albums
PlaybackSession       -> aggregate root for player state, queue, active device, and version
PlaybackController    -> validates commands and applies them to a PlaybackSession
QueuePolicy           -> chooses next/previous track for normal, shuffle, and repeat modes
EntitlementService    -> decides whether a user can play/download a track now
StreamProvider        -> returns stream URL/token/quality after entitlement passes
DownloadManager       -> manages offline cached assets and expiry
DeviceRegistry        -> tracks live devices and selects active controller device
SearchProvider        -> returns catalog search results behind an interface
RecommendationProvider -> returns recommended tracks/contexts behind an interface
PlaybackHistory       -> append-only events: started, paused, skipped, completed
Clock                 -> injectable time source for tests and expiry logic
```

---

## Design Patterns Used and Why

| Pattern | Where | Why it fits |
|---|---|---|
| **State** | `PlaybackSession` | Playback has legal transitions: idle -> playing -> paused -> buffering -> stopped. Flags cannot prevent invalid states like `isPlaying=true` while no track is loaded. |
| **Strategy** | `QueuePolicy`, `EntitlementPolicy`, `AdPolicy` | Shuffle, repeat, free-tier skip limits, region rules, and ad insertion vary independently from playback mechanics. |
| **Repository** | `TrackRepository`, `PlaylistRepository`, `SessionRepository` | Hides storage so tests can use memory and production can use a database/cache. |
| **Command** | `PlayCommand`, `PauseCommand`, `SeekCommand`, `SkipCommand` | Commands are validated, version-checked, and applied to one session. This is cleaner than leaking setters on the session. |
| **Observer** | `PlaybackEventBus` | Playback changes notify devices, history, recommendations, analytics, and notifications without coupling the controller to those consumers. |
| **Factory** | `PlaybackContextFactory` | Creates a playback context from album, playlist, artist radio, search result, or recommendation without bloating the controller. |
| **Adapter** | `StreamProvider`, `SearchProvider`, `RecommendationProvider` | External systems keep their own complexity. The LLD core depends on contracts, not vendors or infrastructure. |
| **Optimistic Concurrency** | `PlaybackSession.Version` | Multiple devices may send commands. Versioned updates prevent stale commands from overwriting newer player state. |

### SOLID in This Design

- **SRP.** `PlaybackSession` changes when playback state rules change.
  `QueuePolicy` changes when next-track selection changes. `EntitlementService`
  changes when business rules change. `StreamProvider` changes when streaming
  infrastructure changes.
- **OCP.** Adding a new playback context such as "artist radio" means a new
  `PlaybackContextFactory` implementation or context type, not a rewrite of the
  player. Adding a new quality tier means extending entitlement/stream policy,
  not the queue.
- **LSP.** Every `QueuePolicy` must return a playable next item or a clear
  terminal decision without mutating session state directly. Every
  `StreamProvider` must return stream info only for a track that has already
  passed entitlement.
- **ISP.** Keep catalog reads, playlist writes, playback commands, and stream
  creation separate. A search endpoint should not receive a repository that can
  mutate playback.
- **DIP.** `PlaybackController` depends on interfaces for entitlement, streaming,
  queue policy, session storage, event publishing, and clock. Concrete wiring
  happens at construction time.

---

## Core Types

### Primitives and Enums

```go
type (
    UserID      string
    ArtistID    string
    AlbumID     string
    TrackID     string
    PlaylistID  string
    DeviceID    string
    SessionID   string
    StreamID    string
    DownloadID  string
    Version     uint64
)

type SubscriptionTier uint8

const (
    TierFree SubscriptionTier = iota
    TierPremium
    TierFamily
)

type PlaybackState uint8

const (
    PlaybackIdle PlaybackState = iota
    PlaybackBuffering
    PlaybackPlaying
    PlaybackPaused
    PlaybackStopped
    PlaybackError
)

type RepeatMode uint8

const (
    RepeatOff RepeatMode = iota
    RepeatOne
    RepeatAll
)

type Quality uint8

const (
    QualityLow Quality = iota
    QualityNormal
    QualityHigh
    QualityLossless
)
```

### Value Types

```go
// Track is immutable catalog metadata. Availability and stream URLs are not stored here.
type Track struct {
    ID          TrackID
    Title       string
    ArtistIDs   []ArtistID
    AlbumID     AlbumID
    Duration    time.Duration
    Explicit    bool
    Genres      []string
    AvailableIn map[string]bool // ISO country code -> available
}

// QueueItem is an immutable item inside the playback queue.
type QueueItem struct {
    TrackID TrackID
    Source  PlaybackSource
    AddedBy UserID
    AddedAt time.Time
}

type PlaybackSource struct {
    Kind string // "album", "playlist", "search", "radio", "recommendation"
    ID   string
}

type StreamInfo struct {
    StreamID  StreamID
    TrackID   TrackID
    URL       string
    Quality   Quality
    ExpiresAt time.Time
}

type EntitlementDecision struct {
    Allowed bool
    Reason  string
    Quality Quality
    Offline bool
}

type PlaybackEvent struct {
    SessionID SessionID
    UserID    UserID
    DeviceID  DeviceID
    TrackID   TrackID
    Type      string // started, paused, resumed, skipped, completed, failed
    Position  time.Duration
    At        time.Time
}
```

### Interfaces

```go
// CatalogRepository is called by catalog, queue, and playback flows to load metadata.
type CatalogRepository interface {
    GetTrack(ctx context.Context, id TrackID) (Track, error)
    GetAlbumTracks(ctx context.Context, id AlbumID) ([]TrackID, error)
    GetPlaylistTracks(ctx context.Context, id PlaylistID) ([]TrackID, error)
}

// SessionRepository persists playback snapshots with optimistic concurrency.
type SessionRepository interface {
    GetByUser(ctx context.Context, userID UserID) (*PlaybackSession, error)
    Save(ctx context.Context, session *PlaybackSession, expected Version) error
}

// EntitlementService decides whether the user may play or download a track.
type EntitlementService interface {
    CanStream(ctx context.Context, user User, track Track, country string, requested Quality) (EntitlementDecision, error)
    CanDownload(ctx context.Context, user User, track Track, country string) (EntitlementDecision, error)
}

// StreamProvider creates a short-lived stream after entitlement has passed.
type StreamProvider interface {
    CreateStream(ctx context.Context, user User, track Track, quality Quality) (StreamInfo, error)
}

// QueuePolicy decides next and previous without directly mutating the session.
type QueuePolicy interface {
    Next(session PlaybackSession) (QueueDecision, error)
    Previous(session PlaybackSession) (QueueDecision, error)
}

// PlaybackEventBus publishes session changes to devices and async consumers.
type PlaybackEventBus interface {
    Publish(ctx context.Context, event PlaybackEvent) error
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% -- Interfaces --
    class CatalogRepository {
      <<interface>>
      +GetTrack(ctx, id) Track
      +GetAlbumTracks(ctx, id) []TrackID
      +GetPlaylistTracks(ctx, id) []TrackID
    }
    class SessionRepository {
      <<interface>>
      +GetByUser(ctx, userID) PlaybackSession
      +Save(ctx, session, expected) void
    }
    class EntitlementService {
      <<interface>>
      +CanStream(ctx, user, track, country, quality) EntitlementDecision
      +CanDownload(ctx, user, track, country) EntitlementDecision
    }
    class StreamProvider {
      <<interface>>
      +CreateStream(ctx, user, track, quality) StreamInfo
    }
    class QueuePolicy {
      <<interface>>
      +Next(session) QueueDecision
      +Previous(session) QueueDecision
    }
    class PlaybackEventBus {
      <<interface>>
      +Publish(ctx, event) void
    }

    %% -- Concrete classes --
    class PlaybackController {
      -catalog CatalogRepository
      -sessions SessionRepository
      -entitlements EntitlementService
      -streams StreamProvider
      -queuePolicy QueuePolicy
      -events PlaybackEventBus
      -clock Clock
      +Play(ctx, cmd) PlaybackSnapshot
      +Pause(ctx, cmd) PlaybackSnapshot
      +Seek(ctx, cmd) PlaybackSnapshot
      +SkipNext(ctx, cmd) PlaybackSnapshot
    }
    class PlaybackSession {
      -id SessionID
      -userID UserID
      -activeDevice DeviceID
      -state PlaybackState
      -current QueueItem
      -position time.Duration
      -queue []QueueItem
      -shuffle bool
      -repeat RepeatMode
      -version Version
      +ApplyPlay(item, device, stream) void
      +ApplyPause(device, at) void
      +ApplySeek(device, position) void
      +ApplySkip(decision, stream) void
    }
    class DeviceRegistry {
      -devices map~UserID, []DeviceSession~
      +Register(session) void
      +Unregister(deviceID) void
      +ActiveDevice(userID) DeviceID
    }
    class DownloadManager {
      -catalog CatalogRepository
      -entitlements EntitlementService
      +Download(ctx, user, trackID) DownloadRecord
      +Validate(ctx, user, downloadID) bool
    }

    %% -- Value types --
    class Track {
      +TrackID ID
      +string Title
      +[]ArtistID ArtistIDs
      +AlbumID AlbumID
      +time.Duration Duration
    }
    class QueueItem {
      +TrackID TrackID
      +PlaybackSource Source
      +UserID AddedBy
      +time.Time AddedAt
    }
    class StreamInfo {
      +StreamID StreamID
      +TrackID TrackID
      +string URL
      +Quality Quality
      +time.Time ExpiresAt
    }
    class PlaybackEvent {
      +SessionID SessionID
      +UserID UserID
      +DeviceID DeviceID
      +TrackID TrackID
      +string Type
      +time.Duration Position
    }

    %% -- Relationships --
    PlaybackController o-- "1" CatalogRepository
    PlaybackController o-- "1" SessionRepository
    PlaybackController o-- "1" EntitlementService
    PlaybackController o-- "1" StreamProvider
    PlaybackController o-- "1" QueuePolicy
    PlaybackController o-- "1" PlaybackEventBus
    PlaybackController ..> PlaybackSession
    PlaybackSession *-- "*" QueueItem
    PlaybackSession --> "0..1" StreamInfo
    DownloadManager o-- "1" CatalogRepository
    DownloadManager o-- "1" EntitlementService
    PlaybackEventBus ..> PlaybackEvent
    CatalogRepository ..> Track
```

---

## Conceptual Foundation: Playback Is a State Machine

A player is not just "current song plus boolean playing". It has:

1. a **state** such as idle, buffering, playing, paused, or error;
2. a **current item** from a queue or playback context;
3. a **position** that advances only while playing and must survive pause,
   seek, network stalls, and device handoff.

The naive model with flags drifts into contradictions:

```text
isPlaying = true
isPaused  = true
currentTrack = nil
```

An FSM makes illegal combinations impossible. Commands move the session through
guarded transitions and emit events.

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Buffering: Play [track allowed] / create stream
    Buffering --> Playing: StreamReady / emit started
    Playing --> Paused: Pause / freeze position
    Paused --> Playing: Resume / create or refresh stream
    Playing --> Buffering: Seek / refresh stream at position
    Paused --> Buffering: Seek / update position
    Playing --> Buffering: SkipNext [next exists] / choose next
    Playing --> Stopped: Stop / clear active stream
    Paused --> Stopped: Stop / clear active stream
    Buffering --> Error: StreamFailed / emit failed
    Error --> Buffering: Retry [entitlement still valid] / create stream
    Stopped --> Idle: ClearQueue
```

---

## Core Playback Flow

The load-bearing path is `Play`, because it crosses catalog, entitlement, queue,
stream creation, session persistence, and device notification.

```text
Client Device
    |
    | Play(track/context, deviceID, expectedVersion)
    v
PlaybackController
    |
    | load session and catalog item
    v
EntitlementService
    |
    | allowed? quality? offline?
    v
StreamProvider
    |
    | stream URL/token
    v
PlaybackSession.ApplyPlay(...)
    |
    | CAS save expectedVersion -> newVersion
    v
PlaybackEventBus
    |
    | notify active device, sync other devices, append history
    v
PlaybackSnapshot
```

The critical decision is that the controller does not return a stream until
entitlement passes. It also does not let devices update arbitrary session fields;
all mutations go through commands that carry the active `DeviceID` and expected
session `Version`.

---

## Queue Model

The queue must answer three questions:

1. What is the current item?
2. What is the next item if the user hits skip or the track completes?
3. What should happen when shuffle/repeat changes mid-session?

Use a session-local queue snapshot:

```go
type PlaybackSession struct {
    ID           SessionID
    UserID       UserID
    ActiveDevice DeviceID
    State        PlaybackState
    Current      *QueueItem
    Position     time.Duration
    Queue        []QueueItem
    History      []QueueItem
    Shuffle      bool
    Repeat       RepeatMode
    Stream       *StreamInfo
    Version      Version
    UpdatedAt    time.Time
}

type QueueDecision struct {
    Item       *QueueItem
    Ended      bool
    NewQueue   []QueueItem
    NewHistory []QueueItem
}
```

### Queue Policy Behavior

| Mode | Next-track behavior |
|---|---|
| Normal + repeat off | Pop next item. If queue is empty, stop. |
| Normal + repeat all | Pop next item. If queue is empty, wrap to the original context. |
| Repeat one | Keep current item and reset position to zero. |
| Shuffle | Choose from a precomputed shuffled order, not random every time. This makes previous/next predictable. |
| User-added queue | User-enqueued tracks take priority over context continuation. |

The unspoken truth: "shuffle" is not `rand.Intn()` on every skip. That makes the
previous button incoherent and can repeat tracks too soon. A better design
generates a shuffled permutation for the context and stores a cursor.

---

## Active Device and Concurrency Model

Multi-device is the hidden LLD trap. A user may open the phone app, desktop app,
web player, and smart speaker. If all of them can mutate the session blindly,
the system will lose commands.

Use two controls:

- **active device ownership:** only the active `DeviceID` can mutate playback
  unless the command is an explicit `TransferPlayback`;
- **optimistic versioning:** every command includes `expectedVersion`; stale
  writes fail and the client refreshes the snapshot.

```go
type PlaybackCommand struct {
    UserID          UserID
    DeviceID        DeviceID
    ExpectedVersion Version
    At              time.Time
}

type PlayCommand struct {
    PlaybackCommand
    Source          PlaybackSource
    TrackID         TrackID
    RequestedQuality Quality
    Country         string
}
```

Command validation:

```text
if cmd.DeviceID != session.ActiveDevice:
    reject unless command is TransferPlayback

if cmd.ExpectedVersion != session.Version:
    reject with Conflict(snapshot=current)

apply transition
save with CAS(expectedVersion)
publish event
```

This gives the design a precise answer to "what if phone hits pause while laptop
hits skip?" Exactly one command wins the version race; the loser refreshes and
may retry against the new state.

---

## Entitlement and Stream Creation

Entitlement is a separate policy boundary because "can this user play this track"
depends on business rules, region, labels, explicit-content settings,
subscription tier, family-plan restrictions, and offline expiry.

```text
CanStream(user, track, country, requestedQuality):
    if track not available in country: deny("region_unavailable")
    if explicit track and user disallows explicit: deny("explicit_blocked")
    if requested quality > tier max quality: downgrade quality
    if free tier and skip limit exceeded: deny("skip_limit")
    return allow(quality)
```

`StreamProvider` should be called only after entitlement succeeds. Stream URLs or
tokens should be short-lived; otherwise a user could keep playing after their
subscription or region entitlement changes.

---

## Playlist Model

A playlist is not the same as a queue. A playlist is durable user/library state;
a queue is mutable playback state. Conflating them creates bugs where "skip
next" edits the playlist.

```go
type Playlist struct {
    ID            PlaylistID
    OwnerID       UserID
    Name          string
    Visibility    string // private, public, collaborative
    Tracks        []PlaylistEntry
    Version       Version
    UpdatedAt     time.Time
}

type PlaylistEntry struct {
    TrackID TrackID
    AddedBy UserID
    AddedAt time.Time
}
```

For collaborative playlists, every update should be versioned:

```text
AddTrack(playlistID, trackID, expectedVersion)
RemoveTrack(playlistID, index, expectedVersion)
MoveTrack(playlistID, from, to, expectedVersion)
```

Index-based remove/move operations must use an expected version. Otherwise two
users editing the same playlist can remove or move the wrong track after the
list shifts.

---

## Offline Download Lifecycle

Offline playback is not "the user owns an MP3 forever". It is a cached encrypted
asset that remains playable only while entitlement stays valid.

```mermaid
stateDiagram-v2
    [*] --> NotDownloaded
    NotDownloaded --> Downloading: DownloadRequested [premium and allowed]
    Downloading --> Downloaded: DownloadComplete / store encrypted asset
    Downloading --> Failed: DownloadFailed
    Downloaded --> Expired: EntitlementExpired / block playback
    Downloaded --> NotDownloaded: DeleteRequested / remove asset
    Expired --> Downloading: RenewRequested [premium and allowed]
    Failed --> Downloading: Retry
```

`DownloadManager.Validate` should run before offline playback. If the device has
been offline too long to validate entitlement, the conservative product choice is
to expire or require reconnect depending on business policy.

---

## Public API Shape

These are application-level methods, not HTTP routes. REST, gRPC, or WebSocket
frames can map onto them.

```go
type MusicService interface {
    Search(ctx context.Context, userID UserID, query string) ([]SearchResult, error)
    GetAlbum(ctx context.Context, albumID AlbumID) (AlbumView, error)
    GetPlaylist(ctx context.Context, playlistID PlaylistID) (PlaylistView, error)

    LikeTrack(ctx context.Context, userID UserID, trackID TrackID) error
    CreatePlaylist(ctx context.Context, userID UserID, name string) (PlaylistID, error)
    AddPlaylistTrack(ctx context.Context, userID UserID, playlistID PlaylistID, trackID TrackID, expected Version) error

    Play(ctx context.Context, cmd PlayCommand) (PlaybackSnapshot, error)
    Pause(ctx context.Context, cmd PlaybackCommand) (PlaybackSnapshot, error)
    Seek(ctx context.Context, cmd SeekCommand) (PlaybackSnapshot, error)
    SkipNext(ctx context.Context, cmd PlaybackCommand) (PlaybackSnapshot, error)
    TransferPlayback(ctx context.Context, cmd TransferCommand) (PlaybackSnapshot, error)

    DownloadTrack(ctx context.Context, userID UserID, trackID TrackID, deviceID DeviceID) (DownloadRecord, error)
}
```

---

## Why Not the Naive Approach?

### Naive 1: Store Songs Directly on User

```text
User {
  songs []Song
  currentSong Song
}
```

This fails because catalog metadata and user state evolve differently. If an
artist renames a track, every user copy becomes stale. If a user likes a track,
that is a library edge, not ownership of a catalog object. The correct shape is
`UserLibrary -> TrackID references -> Catalog`.

### Naive 2: Random Shuffle on Every Skip

```text
queue = [A, B, C, D]
current = A
next = random(queue)
```

Failures:

- The next track can be `A` again.
- The previous button has no stable meaning.
- Two devices cannot render the same upcoming queue.
- Replaying a session after restart changes the order.

Use a stored shuffled permutation and cursor.

### Naive 3: Let Every Device Mutate Playback

```text
phone:   pause at version 7
laptop:  skip at version 7
server:  last write wins
```

Last-write-wins is wrong because both commands were valid against different
mental snapshots. Use active device ownership plus expected version. The loser
gets a conflict and refreshes.

---

## Edge Cases the Interviewer Will Probe

| Edge case | Correct handling |
|---|---|
| Track becomes unavailable while playing | Let current short-lived stream finish or stop at next renewal, depending on policy. Always block new stream creation. |
| User downgrades premium to free | Entitlement policy lowers quality, disables offline renewal, and may enforce ad/skip limits. |
| Phone pauses while laptop skips | Version conflict; one wins, the other refreshes. |
| Device loses network during playback | Device may continue buffered audio briefly, but server session moves based on heartbeat timeout and reconnect reconciliation. |
| User seeks beyond track duration | Clamp to track duration or reject with validation error. |
| Playlist track removed while it is in current queue | Queue item can continue because it references a track snapshot/context; playlist mutation does not rewrite active queue unless user reloads context. |
| Collaborative playlist concurrent edits | Versioned playlist updates or operation log. Do not rely on array index alone without expected version. |
| Offline track expires while app is offline | Enforce local expiry. If policy allows grace period, model it explicitly in `DownloadRecord`. |
| Stream URL leaks | Short expiry and token scoping to user/device/track/quality. |
| Recommendation returns unavailable track | Playback still calls entitlement. Recommendations are suggestions, not authorization. |

---

## Extension Points

- **Podcasts/audiobooks:** add `PlayableItem` interface or extend `Track` into
  item types with duration, chapters, and resume position.
- **Group listening:** replace one active device with a `GroupSession` that has
  host permissions and participant lag handling.
- **Ads:** add `AdPolicy` that can insert ad queue items for free-tier sessions.
- **Lyrics:** add `LyricsProvider` keyed by track and timestamp; independent of
  playback state.
- **Crossfade/gapless playback:** prefetch next stream before current track ends;
  queue policy still decides next item.
- **Radio/autoplay:** when queue ends, ask `RecommendationProvider` for an
  autoplay context instead of stopping.
- **Parental controls:** entitlement policy checks explicit-content and account
  age settings.

---

## Staff-Level Summary

In an interview, keep the answer crisp:

1. Separate **catalog metadata** from **user library** and **playback state**.
2. Make `PlaybackSession` the aggregate that owns state, active device, current
   queue, position, stream, and version.
3. Route every player action through commands and guarded FSM transitions.
4. Use `QueuePolicy` for shuffle/repeat/next-track behavior instead of embedding
   branching everywhere.
5. Put subscription, region, explicit-content, quality, and offline rules behind
   `EntitlementService`.
6. Generate streams only after entitlement passes, and make streams short-lived.
7. Use active-device ownership plus optimistic versioning for multi-device
   conflicts.
8. Treat search, recommendation, CDN, analytics, and ads as interfaces unless
   the interviewer explicitly shifts to HLD.

The strongest closing line:

> "The core invariant is that one playback session version owns the user's
> current player state. Catalog, entitlement, queue policy, stream generation,
> and devices can all evolve independently because none of them directly mutate
> that state."

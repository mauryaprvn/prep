# Music Streaming Service LLD

> Design the playback core of a music streaming service. A user plays an album or a playlist on one of their devices. The user can pause, seek, skip to the next track and go back. The user can also add a track to a queue and turn shuffle and repeat on and off.
>
> Every device of the user shows the playback and the tracks up next, and the user can move the playback to another device. Users edit playlists together. A free user can skip 6 tracks in an hour. A track with no license in the user's country does not play. The device that plays the audio reports when a track ends. A play counts for royalties after 30 seconds of listened time.

## 1. Interview Positioning

What the interviewer grades:

- A play order that is a permutation of positions over a copy of the album or playlist. A shuffle toggle changes the order, and never the current track or the user queue.
- A uniform shuffle (Fisher-Yates), and one exact rule for each of Next, Previous, a track end and the three repeat modes.
- An explicit state machine with `Buffering`, instead of an `isPlaying` flag. The position moves only in `Playing`, and no timer moves it.
- One active device for each user. A transfer, a lost device and a late event from an old device each have a defined result.
- Commands and events that name the play they apply to, so two devices that press Next at the same time skip one track.
- A listened time apart from the position, so a seek cannot make a play count for royalties.
- No slow call under the lock. Catalog reads run before it, and pushes and the play log run after it.

**Staff signal:** A strong answer proves that no order of device commands, late events and shuffle toggles can skip two tracks or count one play twice.

## 2. What Are We Designing?

The design is the playback core of a music streaming service, in one process, with one session for each user. It covers play contexts, the play order, the user queue, the devices of a user, play counts and playlist edits. It leaves out search, recommendations, audio files and their delivery, ads, payments and offline downloads. The catalog, the device gateway and the play history are ports. Audio delivery, the catalog store and the play history pipeline are HLD topics.

One example runs through the note. Maya lives in India and has a phone and a laptop. Her collaborative playlist "Road Trip" holds five tracks, A to E, each 3:00 long. Her friend Ravi can edit it. She starts it at B on her phone, then adds X to the queue:

![Maya plays Road Trip from B](assets/music-streaming-service-lld/01-running-example.svg)

The session keeps its own copy of the playlist, the context. The play order is a list of positions in that copy, and the cursor marks the current track. X waits in the user queue, so the apps show X, C, D, E as up next. Both devices show this state; only the phone plays the audio. The service supports these actions:

| Action | What it does | Writes? |
|---|---|---|
| `Play` | Copy an album or a playlist into a new context, and start one of its tracks. | Yes |
| `Pause` / `Resume` | Stop the play clock, or ask the active device to play again. | Yes |
| `Seek` | Move the position inside the current play. | Yes |
| `Next` / `Previous` | Move forward or back in the play order. `Next` is a skip. | Yes |
| `AddToQueue` | Add a track to the user queue. It plays after the current track. | Yes |
| `SetShuffle` / `SetRepeat` | Change how the play order goes on. | Yes |
| `Connect` / `Heartbeat` / `Disconnect` | Put a device online, keep it online, or take it offline. | Yes |
| `Transfer` | Make another online device the active device, at the current position. | Yes |
| `Report` | Apply an event from the active device: buffer ready, buffer empty, track ended or load failed. | Yes |
| `Create` / `Add` / `Remove` | Edit a playlist. `Remove` names an entry ID. | Yes |
| `State` | Return a copy of the playback, with the up next list and the devices. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| User | One account, with a plan, a country and a set of devices. Each user has one `Session`. |
| Device | One app of a user on one phone, laptop or speaker. |
| Active device | The one online device that plays the audio. The other online devices show and control the playback. |
| Context | A copy of the playable tracks of one album or playlist, made when `Play` runs. Later edits do not change it. |
| Play order | A permutation of the context positions. Without shuffle, it is 0, 1, 2 and so on. |
| Cursor | The place in the play order of the newest context track that played. |
| User queue | The tracks that the user added with `AddToQueue`. They play before the play order goes on. |
| Up next | The tracks that `Next` plays, in order: the user queue, then the play order after the cursor. |
| Cycle | One pass through the play order. `RepeatAll` starts a new cycle after the last track. |
| Play | One playback of one track, with its own `PlayID`. A repeat of the same track is a new play. |
| Play clock | The fields `offset` and `since`. In `Playing`, the position is `offset + (now − since)`. |
| Position | The point in the track where the audio is. A seek changes it. |
| Listened time | The time that the current play spent in `Playing`. A seek does not change it. |
| Counted play | A play with 30 s or more of listened time. It goes to the play log one time. |
| Skip | A `Next` from the user. A track end, `Previous` and a load failure are not skips. |
| Stale | A command or event that names a play that is not current, or that comes from a device that is not active. It gets `ErrStale` and changes nothing. |
| Version | A number that goes up by 1 on each change of a session. Each push carries it. |
| Effect | A call that the service makes after it releases the session lock: a push or a play log record. |
| Heartbeat | A message that an online device sends every 10 s to show that it is still connected. |
| Market | A country where the license of a track allows streams. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can two devices of one user play audio at the same time? | No: one device is active, and the others are remote controls. This adds `Session.active` and `Transfer`. |
| What does shuffle do when the user turns it on in the middle of an album? | The current track stays, and the other tracks get a random order. This needs a permutation over a copy, not a shuffle of the playlist. |
| Where do "add to queue" tracks go? | Into a separate user queue that plays first and that shuffle does not touch. This adds `PlayOrder.queue`. |
| What does Previous do? | After 3 s it restarts the track; before that, it goes back one track. This sets `RestartAfter` and `PlayOrder.Previous`. |
| What happens to the playback when someone edits the playlist? | Nothing: the session plays a copy made at `Play`. This makes `Context` a value type. |
| Can a playlist hold the same track two times? | Yes, so edits name an entry ID, not a track or an index. This adds `Entry`. |
| Do free users have limits? | 6 skips in any 60 minutes. This adds `Plan` and a sliding window of skip times. |
| Who knows that a track ended? | The active device, because the session has no audio. This adds `Report` and `DeviceEvent`, which drive the state machine. |
| What if the active device disappears? | No heartbeat for 30 s puts it offline, and the playback pauses at the time of its last heartbeat. This adds `SweepDevices`. |
| When does a play count for royalties? | After 30 s of listened time, one time for each play. This adds `listened`, apart from the position. |
| Must the service check licenses? | Yes: a track with no license in the user's country stays out of the context and the queue. This adds the `Access` port. |

**Assumptions:** one process with one `Session` for each user; the catalog, the device gateway and the play history are ports; each device holds a connection and gets pushes; the audio server checks the license again before it sends audio; the license list of a track does not change during a play.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Start a context | Maya plays Road Trip from B on her phone. | The phone becomes active, and B is `Buffering` until the phone reports `BufferReady`. Then B is `Playing`, with C, D, E up next. |
| Queue before context | Maya adds X, then skips B. | X plays. After X, C plays. |
| Shuffle keeps the current track | Maya turns shuffle on during B. | B goes on as the same play. Up next: X, then A, C, D and E in a random order. |
| Shuffle off goes on in order | Maya turns shuffle off. | Up next: X, C, D, E. |
| Previous | Maya presses Previous 10 s into C, then again 2 s later. | First C restarts from 0:00 as the same play. Then B starts. |
| Repeat one | With `RepeatOne`, B ends. | B plays again as a new play. A `Next` still moves to C. |
| End of the context | E ends with `RepeatOff`. | The session is `Idle`. With `RepeatAll`, A starts. |
| One skip for two presses | The phone and the laptop press Next for play-1 at the same time. | One `Next` succeeds; the other gets `ErrStale`. C plays, and one skip is used. |
| Free skip limit | Maya, on the free plan, skips 6 times in 6 minutes, then a 7th time. | `ErrSkipLimit`, and the version does not change. A track end still moves on, and at 61 minutes a skip works again. |
| Transfer | With 1 s of B left, Maya moves the playback to the laptop. The phone ends B before it reads the push. | The laptop plays the last second of B. The phone's `TrackEnded` gets `ErrStale`, so C plays and is not skipped. |
| Lost device | The phone goes into a tunnel at 1:40. | At 2:15 the sweep puts the phone offline. The session is `Paused` at 1:40, with reason `DeviceLost`. |
| Load failures | Three tracks in a row fail to load. | The first two failures move to the next track. The third pauses the session with `TooManyFailures`. |
| Play count | Maya listens 25 s, seeks to 2:00, listens 4 s, pauses, then listens 6 s more and pauses. | No count at 29 s. At the second pause, the play counts once with 35 s of listened time. |
| License check | Ravi adds Z, which has no license in India, to Road Trip. | Z is not in Maya's context. `Play` from Z and `AddToQueue(Z)` get `ErrNotLicensed`. |
| Playlist edit during playback | Ravi removes C while Maya listens. | Maya's up next still holds C. The next `Play` leaves C out. |

## 6. How We Derive the Entities

**Nouns:** user, album, playlist, device, track, queue, shuffle, repeat, playback, tracks up next, free user, license, country, audio, play, royalties, listened time.

| Noun | Becomes | Reason |
|---|---|---|
| User | Value Object → `User` | The session keeps a copy of the account: ID, plan and country. The account service owns the real record. |
| Album | Value Object → `Album` | Catalog data. The catalog owns it; this design only reads it. |
| Playlist | Entity → `Playlist` | Has an ID, an owner and entries that users change. `Version` goes up on each edit. |
| Device | Entity → `Device` | Has an ID and a lifecycle: offline, online, active. |
| Track | Value Object → `Track` | Catalog data: duration and markets. It never changes during a play. |
| Queue | Attribute → `PlayOrder.queue` | A list of tracks inside the play order, with no identity of its own. |
| Shuffle | Attribute → `Session.shuffle` | A flag. When it changes, `PlayOrder.SetShuffle` builds a new order. |
| Repeat | Attribute → `Session.repeat` | An enum, `RepeatMode`, that the next context also uses. |
| Playback | Entity → `Session` | One for each user, with the state machine, the active device and the current play. |
| Tracks up next | Derived → `StateView.UpNext` | Calculated from the user queue and the play order for each push. Never stored. |
| Free user | Value Object → `Plan` | The skip limit of a subscription. `Free` and `Premium` are two values of one type, not two classes. |
| License | Interface → `Access` | A strategy: the region rule today, and rules such as an explicit-content filter later. |
| Country | Attribute → `User.Country` | `Access` compares it with `Track.Markets`. |
| Audio | Event → `DeviceEvent` | The session has no audio. The active device reports buffer ready, buffer empty, track ended and load failed as immutable events. |
| Play | Attribute → `Session.play` | The current play is a `PlayID` and the clock fields in the session. Only a counted play leaves the session, as a `PlayEvent`. |
| Royalties | Interface → `PlayLog` | A port. The royalty system reads the play log; this design only writes counted plays to it. |
| Listened time | Attribute → `Session.listened` | A duration that only the play clock changes. |

`Context`, `PlayOrder` and `Entry` come from requirements. A playlist edit must not change the tracks that play, so `Play` copies them into a `Context`. Shuffle and repeat need an order apart from the copy, so `PlayOrder` holds it. A playlist can hold one track two times, so each place in a playlist is an `Entry` with an ID. `Notifier` comes from "every device shows the playback".

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Service       owns one Session for each user; resolves contexts before the lock; runs effects after it
Session       the playback of one user: state, active device, current play, play clock and skips
PlayOrder     the play order over one context: cursor, user queue, shuffle and repeat rules
Context       a copy of the playable tracks of one album or playlist
ContextRef    names an album or a playlist
Item          one track in the play order or in the user queue
Device        one app of a user: online or offline, and the time of its last heartbeat
Library       owns the playlists; edits name an entry ID
Playlist      an ordered list of entries, with an owner and a version
Entry         one place in a playlist, with its own ID
Track         catalog data: duration and markets
Album         catalog data: an ordered list of tracks
User          a copy of the account: plan and country
Plan          the skip limit of a subscription
DeviceEvent   one report from the active device about one play
DeviceView    one device as the apps show it
StateView     a read-only copy of a session, sent in each push
PlayEvent     one counted play, for the play log
Config        the limits and timeouts
Catalog       gives albums and tracks
Playlists     gives the track IDs of a playlist
Access        decides if a user may play a track
RegionAccess  Access that compares the user's country with the track's markets
Notifier      pushes a StateView to one device
PlayLog       stores each counted play one time
Clock         gives the time
RealClock     Clock over the time package
Rand          gives random numbers for the shuffle
GlobalRand    Rand over the math/rand/v2 top-level functions
```

## 7. Core Types

The full code, with a test for each requirement in this note, is in [labs/lld/music-streaming](../../labs/lld/music-streaming/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type (
	UserID     string
	DeviceID   string
	TrackID    string
	AlbumID    string
	PlaylistID string
	EntryID    string
	PlayID     string
)

// Country is an ISO 3166-1 alpha-2 code, such as "IN".
type Country string

type ContextKind int

const (
	AlbumContext ContextKind = iota + 1
	PlaylistContext
)

type RepeatMode int

const (
	RepeatOff RepeatMode = iota // the session goes Idle after the last track
	RepeatAll                   // a new cycle starts after the last track
	RepeatOne                   // the current track plays again when it ends
)

// PlayerState is the state of one user's playback.
type PlayerState int

const (
	Idle      PlayerState = iota // no current track
	Buffering                    // the active device waits for audio; the play clock is stopped
	Playing                      // the play clock runs
	Paused                       // the play clock is stopped until Resume
)

// PauseReason says why the session is Paused.
type PauseReason int

const (
	NoReason        PauseReason = iota
	ByUser                      // a Pause command
	DeviceLost                  // the active device went offline
	TooManyFailures             // MaxLoadFailures loads failed in a row
)

// DeviceStatus is derived from Device.Online and Session.active. It is not stored.
type DeviceStatus int

const (
	Offline DeviceStatus = iota // not connected; its commands and events are rejected
	Online                      // connected; can send commands and can take a transfer
	Active                      // online and plays the audio; at most one for each user
)

// DeviceEventKind is a report from the active device about the current play.
type DeviceEventKind int

const (
	BufferReady DeviceEventKind = iota + 1 // the device has audio and plays it
	BufferEmpty                            // the device ran out of audio data
	TrackEnded                             // the device played the track to its end
	LoadFailed                             // the device could not get the audio
)
```

### Value Types

```go
// Track is catalog data for one recording. Immutable.
type Track struct {
	ID       TrackID
	Title    string
	Duration time.Duration
	Markets  []Country // countries where the license allows streams
}

// Album is an ordered list of tracks. Immutable.
type Album struct {
	ID     AlbumID
	Title  string
	Tracks []TrackID
}

// ContextRef names an album or a playlist. Immutable.
type ContextRef struct {
	Kind ContextKind
	ID   string
}

// Context is the list of tracks that one Play call starts, copied at that
// moment. It holds only tracks that the user may play. Later playlist edits do
// not change it. Immutable.
type Context struct {
	Ref    ContextRef
	Tracks []Track
}

// Item is one track in the play order or in the user queue. Immutable.
type Item struct {
	Track Track
	Index int // the position in Context.Tracks; -1 for a user queue item
}

// Plan holds the limits of a subscription. Immutable.
type Plan struct {
	Name       string
	SkipLimit  int           // user skips allowed in each SkipWindow; 0 means no limit
	SkipWindow time.Duration // the length of the sliding window for SkipLimit
}

var (
	Free    = Plan{Name: "free", SkipLimit: 6, SkipWindow: time.Hour}
	Premium = Plan{Name: "premium"}
)

// User is one account. Immutable in this design.
type User struct {
	ID      UserID
	Plan    Plan
	Country Country
}

// DeviceEvent is one report from a device. Immutable.
type DeviceEvent struct {
	Device DeviceID        // the sender; it must be the active device
	Kind   DeviceEventKind // BufferReady, BufferEmpty, TrackEnded or LoadFailed
	Play   PlayID          // the play that the report is about
}

// DeviceView is one device as the apps show it. Immutable.
type DeviceView struct {
	ID     DeviceID
	Name   string
	Status DeviceStatus
}

// StateView is a copy of one user's playback. Every push carries one. Immutable.
type StateView struct {
	Version    int64 // +1 on each change; a device ignores a push with a lower version
	State      PlayerState
	Reason     PauseReason
	Device     DeviceID // the active device; empty when there is none
	Context    ContextRef
	Track      TrackID
	Play       PlayID
	Position   time.Duration // the position at PositionAt
	PositionAt time.Time
	Shuffle    bool
	Repeat     RepeatMode
	UpNext     []TrackID // the user queue first, then the rest of the play order
	Devices    []DeviceView
}

// PlayEvent records one counted play, for royalties and history. Immutable.
type PlayEvent struct {
	User     UserID
	Play     PlayID
	Track    TrackID
	Context  ContextRef
	Listened time.Duration
}

// Config holds the limits. Immutable after NewService.
type Config struct {
	RestartAfter    time.Duration // 3 s: Previous restarts the track after this position
	CountAfter      time.Duration // 30 s: a play counts after this listened time
	DeviceTimeout   time.Duration // 30 s: a device with no heartbeat for this long goes offline
	MaxLoadFailures int           // 3: load failures in a row before the session pauses
	UpNextLen       int           // 10: tracks in StateView.UpNext
}
```

### Interfaces

```go
// Clock is called by Service; implemented by RealClock and the tests' fake clock.
type Clock interface {
	Now() time.Time
}

// Rand is called by PlayOrder to shuffle; implemented by GlobalRand and the tests' fakes.
type Rand interface {
	IntN(n int) int // a value in [0, n)
}

// Catalog is called by Service outside the session lock; implemented by a catalog client.
type Catalog interface {
	Album(id AlbumID) (Album, error)
	// Tracks returns the tracks that exist. A missing ID is not in the map.
	Tracks(ids []TrackID) map[TrackID]Track
}

// Playlists is called by Service outside the session lock; implemented by Library.
type Playlists interface {
	Tracks(id PlaylistID) ([]TrackID, error)
}

// Access is called by Service for each track it puts in a context or the user queue; implemented by RegionAccess.
type Access interface {
	Check(u User, t Track) error
}

// Notifier is called by Service after the session lock is released; implemented by the device gateway.
type Notifier interface {
	Push(user UserID, device DeviceID, v StateView)
}

// PlayLog is called by Service after the session lock is released; implemented by the play history writer.
// It stores each (User, Play) pair at most once.
type PlayLog interface {
	Record(e PlayEvent)
}
```

### Entities

```go
// Session is the playback of one user. Its mutex guards every field
// except user, which never changes.
type Session struct {
	mu      sync.Mutex
	user    User
	devices map[DeviceID]*Device
	active  DeviceID // the device that plays the audio; empty when none

	state    PlayerState
	reason   PauseReason
	shuffle  bool
	repeat   RepeatMode
	order    *PlayOrder    // nil when Idle
	play     PlayID        // the current play; empty when Idle
	offset   time.Duration // the position when the play clock last stopped or moved
	since    time.Time     // when the play clock last started; used only in Playing
	listened time.Duration // listened time of the current play, up to since
	counted  bool          // the current play went to PlayLog
	failures int           // load failures in a row
	skips    []time.Time   // user skips in the last SkipWindow, oldest first
	plays    int           // plays started; makes PlayIDs
	version  int64
}

// Device is one app of one user.
type Device struct {
	ID     DeviceID
	Name   string
	Online bool
	seen   time.Time // server time of the last connect, heartbeat or event
}

// PlayOrder decides which track plays next. It holds a permutation of the
// context positions, a cursor in it, and the user queue. A Session owns one
// PlayOrder and calls it only under the session lock.
type PlayOrder struct {
	ctx     Context
	order   []int   // a permutation of 0..len(ctx.Tracks)-1
	pos     int     // the cursor: order[pos] is the newest context track that played
	queue   []Track // the user queue, oldest first
	cur     Item
	shuffle bool
	repeat  RepeatMode
	rnd     Rand
}

// Playlist is an ordered list of entries that users edit.
type Playlist struct {
	ID            PlaylistID
	Owner         UserID
	Name          string
	Collaborative bool // any user may add and remove entries
	Entries       []Entry
	Version       int64 // +1 on each edit
}

// Entry is one place in a playlist. Two entries can hold the same track, so
// edits name the entry, not the track or the index.
type Entry struct {
	ID      EntryID
	Track   TrackID
	AddedBy UserID
}

// Library owns every playlist. One mutex guards them all, because users of
// different accounts edit the same collaborative playlist.
type Library struct {
	mu        sync.Mutex
	playlists map[PlaylistID]*Playlist
	seq       int
}

// Service owns one Session for each user. Each session has its own lock,
// because two users share no playback state.
type Service struct {
	mu       sync.RWMutex // guards the sessions map only
	sessions map[UserID]*Session

	cfg       Config
	clock     Clock
	rnd       Rand
	catalog   Catalog
	playlists Playlists
	access    Access
	notify    Notifier
	log       PlayLog
}
```

## 8. Entity and Communication Diagram

```mermaid
classDiagram
    direction TB
    %% ── Interfaces ──
    class Clock {
        <<interface>>
        +Now() Time
    }
    class Rand {
        <<interface>>
        +IntN(n int) int
    }
    class Catalog {
        <<interface>>
        +Album(id AlbumID) (Album, error)
        +Tracks(ids []TrackID) map
    }
    class Playlists {
        <<interface>>
        +Tracks(id PlaylistID) ([]TrackID, error)
    }
    class Access {
        <<interface>>
        +Check(u User, t Track) error
    }
    class Notifier {
        <<interface>>
        +Push(user UserID, device DeviceID, v StateView) void
    }
    class PlayLog {
        <<interface>>
        +Record(e PlayEvent) void
    }
    %% ── Concrete classes ──
    class Service {
        -mu sync.RWMutex
        -sessions map of UserID to Session
        -cfg Config
        +AddUser(u User) void
        +Play(u UserID, dev DeviceID, ref ContextRef, start int) error
        +Pause(u UserID, dev DeviceID) error
        +Resume(u UserID, dev DeviceID) error
        +Seek(u UserID, dev DeviceID, play PlayID, pos Duration) error
        +Next(u UserID, dev DeviceID, play PlayID) error
        +Previous(u UserID, dev DeviceID, play PlayID) error
        +AddToQueue(u UserID, dev DeviceID, id TrackID) error
        +SetShuffle(u UserID, dev DeviceID, on bool) error
        +SetRepeat(u UserID, dev DeviceID, m RepeatMode) error
        +Connect(u UserID, dev DeviceID, name string) error
        +Heartbeat(u UserID, dev DeviceID) error
        +Disconnect(u UserID, dev DeviceID) error
        +SweepDevices() void
        +Transfer(u UserID, dev DeviceID, to DeviceID) error
        +Report(u UserID, ev DeviceEvent) error
        +State(u UserID) (StateView, error)
    }
    class Library {
        -mu sync.Mutex
        -playlists map of PlaylistID to Playlist
        -seq int
        +Create(owner UserID, name string, collaborative bool) PlaylistID
        +Add(id PlaylistID, by UserID, t TrackID) (EntryID, error)
        +Remove(id PlaylistID, by UserID, e EntryID) error
        +Get(id PlaylistID) (Playlist, error)
        +Tracks(id PlaylistID) ([]TrackID, error)
    }
    class RegionAccess {
        +Check(u User, t Track) error
    }
    class RealClock {
        +Now() Time
    }
    class GlobalRand {
        +IntN(n int) int
    }
    %% ── Entities ──
    class Session {
        -mu sync.Mutex
        -active DeviceID
        -state PlayerState
        -reason PauseReason
        -shuffle bool
        -repeat RepeatMode
        -play PlayID
        -offset Duration
        -since Time
        -listened Duration
        -counted bool
        -failures int
        -skips []Time
        -version int64
    }
    class Device {
        +ID DeviceID
        +Name string
        +Online bool
        -seen Time
    }
    class PlayOrder {
        -order []int
        -pos int
        -queue []Track
        -cur Item
        -shuffle bool
        -repeat RepeatMode
        +Current() Item
        +Next() (Item, bool)
        +Ended() (Item, bool)
        +Previous() (Item, bool)
        +SetShuffle(on bool) void
        +SetRepeat(m RepeatMode) void
        +Add(t Track) void
        +UpNext(k int) []TrackID
    }
    class Playlist {
        +ID PlaylistID
        +Owner UserID
        +Name string
        +Collaborative bool
        +Version int64
    }
    class Entry {
        +ID EntryID
        +Track TrackID
        +AddedBy UserID
    }
    %% ── Value types ──
    class Track {
        +ID TrackID
        +Title string
        +Duration Duration
        +Markets []Country
    }
    class Album {
        +ID AlbumID
        +Title string
        +Tracks []TrackID
    }
    class ContextRef {
        +Kind ContextKind
        +ID string
    }
    class Context {
        +Ref ContextRef
        +Tracks []Track
    }
    class Item {
        +Track Track
        +Index int
    }
    class Plan {
        +Name string
        +SkipLimit int
        +SkipWindow Duration
    }
    class User {
        +ID UserID
        +Plan Plan
        +Country Country
    }
    class DeviceEvent {
        +Device DeviceID
        +Kind DeviceEventKind
        +Play PlayID
    }
    class DeviceView {
        +ID DeviceID
        +Name string
        +Status DeviceStatus
    }
    class StateView {
        +Version int64
        +State PlayerState
        +Reason PauseReason
        +Device DeviceID
        +Track TrackID
        +Play PlayID
        +Position Duration
        +PositionAt Time
        +Shuffle bool
        +Repeat RepeatMode
        +UpNext []TrackID
        +Devices []DeviceView
    }
    class PlayEvent {
        +User UserID
        +Play PlayID
        +Track TrackID
        +Context ContextRef
        +Listened Duration
    }
    class Config {
        +RestartAfter Duration
        +CountAfter Duration
        +DeviceTimeout Duration
        +MaxLoadFailures int
        +UpNextLen int
    }
    %% ── Realizations ──
    RegionAccess ..|> Access
    Library ..|> Playlists
    RealClock ..|> Clock
    GlobalRand ..|> Rand
    %% ── Aggregations ──
    Service o-- "1" Clock
    Service o-- "1" Rand
    Service o-- "1" Catalog
    Service o-- "1" Playlists
    Service o-- "1" Access
    Service o-- "1" Notifier
    Service o-- "1" PlayLog
    PlayOrder o-- "1" Rand
    %% ── Compositions ──
    Service "1" *-- "*" Session
    Service "1" *-- "1" Config
    Session "1" *-- "1" User : copy
    Session "1" *-- "*" Device
    Session "1" *-- "0..1" PlayOrder
    PlayOrder "1" *-- "1" Context
    PlayOrder "1" *-- "1" Item : current
    Context "1" *-- "1" ContextRef
    Context "1" *-- "*" Track
    Item "1" *-- "1" Track
    User "1" *-- "1" Plan
    Library "1" *-- "*" Playlist
    Playlist "1" *-- "*" Entry
    %% ── Associations ──
    Session "1" --> "0..1" Device : active
    Entry "*" --> "1" Track : track ID
    Album "*" --> "*" Track : track IDs
    %% ── Dependencies ──
    Service ..> ContextRef : Play
    Service ..> DeviceEvent : Report
    Service ..> StateView : State and Push
    Service ..> PlayEvent : Record
    Catalog ..> Album : Album
    Catalog ..> Track : Tracks
    StateView ..> DeviceView : Devices
    Notifier ..> StateView : Push
    PlayLog ..> PlayEvent : Record
    Access ..> User : Check
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Iterator | `PlayOrder` | Callers ask for `Next`, `Previous` or `Ended` and never index the context. Shuffle, repeat and the user queue stay inside one type. |
| Strategy | `Access`, `RegionAccess` | License rules change by country and by account type. `resolve` and `AddToQueue` call `Check` in the same way for every rule. |
| Adapter | `Catalog`, `Playlists`, `Notifier`, `PlayLog`, `Clock`, `Rand` | Each external system is behind one interface. Tests use fakes, and a scripted `Rand` makes each shuffle exact. |
| Observer | `Notifier` | Every device of the user learns each change. A push runs after the unlock, so a slow device cannot hold the lock. |
| Optimistic concurrency | `Session`, `DeviceEvent` | A command or event names the play that its sender saw. If the play changed, it gets `ErrStale`, so a double press or a late event changes nothing. |

### SOLID in This Design

**Single Responsibility:** `PlayOrder` changes when the rules for next, back, shuffle or repeat change. `Session` changes when the state machine or the device rules change. `Library` changes when the playlist edit rules change. `RegionAccess` changes when the license rules change. `Service` changes when the API or the lock and effect rules change.

**Open/Closed:** an explicit-content filter for a child account is a new `Access` that wraps `RegionAccess`. A plan with 10 skips an hour is a new `Plan` value. A push over a different protocol is a new `Notifier`. `Session` and `PlayOrder` do not change for any of them.

**Liskov Substitution:** every `Access` returns nil or an error and never changes the track. Every `Catalog.Tracks` leaves out the IDs that do not exist and never returns a track under a different ID. Every `PlayLog` stores each `(User, Play)` pair at most once, because a retry can send the same record again. Every `Rand.IntN(n)` returns a value in `[0, n)`.

**Interface Segregation:** `Catalog` has two methods, and `Playlists` is a separate port, so the playback core never sees playlist edits. If the catalog client grows search and artist pages, put them on a different interface; playback needs only `Album` and `Tracks`. `Notifier` pushes whole states. If the gateway later needs device commands such as volume, add a separate `DeviceControl` port.

**Dependency Inversion:** `NewService` gets every port in a `Deps` struct. No method calls `time.Now`, `rand.IntN` or the constructor of a port. All time comes through `Clock`, so a test can run the sweep exactly 35 s after the last heartbeat.

## 10. Conceptual Foundations

### A play order over a copy

Maya plays Road Trip from B, and a naive session stores index 1 of the live playlist as the current track. Ravi removes A, so B moves to index 0 and index 1 is now C. Maya presses Next, and index 2 plays: D. C never plays.

The fix keeps the order apart from the tracks:

1. `Play` copies the playable tracks into a `Context`. Nothing changes the copy.
2. The play order is a permutation of the context positions 0 to n − 1. Shuffle replaces the permutation; it never moves a track.
3. The cursor is a place in the play order. The current context track is `ctx.Tracks[order[pos]]`.

Positions also handle duplicates. A playlist with B at positions 1 and 3 has two different positions, so each copy of B plays once in a cycle. A track ID cannot tell the two copies apart.

The user queue is a separate plain list. `Next` takes from it first and does not move the cursor. When the queue is empty, the play order goes on from the same place. This is the Iterator pattern: callers ask `PlayOrder` for the next item and never index the context.

### The Fisher-Yates shuffle

A uniform shuffle gives each of the n! orders the same chance. Fisher-Yates does it in one pass:

1. Walk i from the last position down to 1.
2. Pick j uniformly in `[0, i]`.
3. Swap positions i and j. Position i is now final.

The last position gets each of the n tracks with a chance of 1/n. The same step then runs on the n − 1 tracks that are left. The draws make n × (n − 1) × … × 2 = n! sequences with equal chances, and each sequence gives a different order.

For a toggle, the current track goes to the front, and only the other n − 1 positions get the shuffle. `TestShuffledIsUniform` runs all 24 draw sequences for 4 other tracks and finds 24 different orders.

### The play clock

A timer can move the position: one tick each second for each user. For 10 million users that is 10 million timer callbacks each second. The server position also drifts from the device as soon as the device waits for data.

The session stores two fields instead. `offset` is the position when the clock last stopped or moved. `since` is the time when the clock last started. In `Playing`, the position is `offset + (now − since)`, up to the track's duration. In every other state, it is `offset`:

```go
// position is the position of the current play at now. The play clock runs
// only in Playing, so no timer moves it.
func (ss *Session) position(now time.Time) time.Duration {
	if ss.state != Playing {
		return ss.offset
	}
	return min(ss.offset+max(0, now.Sub(ss.since)), ss.duration())
}
```

Three rules keep the clock correct:

1. The clock runs only in `Playing`. `BufferReady` from the active device starts it.
2. Every transition out of `Playing` calls `checkpoint` first. It moves `now − since` into `offset` and into the listened time.
3. A seek sets `offset` only. The listened time does not change, so a seek cannot make a play count.

The session has no timer for the track end either. The active device plays the audio, so it reports `TrackEnded`.

### Commands that name their play

Maya's phone and laptop both show B. Both send Next in the same second. If Next means "skip the current track", the session skips B, then skips C. Maya used two skips and never heard C.

An absolute command, such as `Pause` or `SetShuffle(true)`, gives the same result when it arrives two times. A command about the current track does not. A second `Next` moves one more track, and a late `Seek` moves the wrong track. So `Next`, `Previous`, `Seek` and every `DeviceEvent` name the play that the sender saw. Only the current play accepts them:

```go
// current checks that dev is connected and that play is the current play.
func (ss *Session) current(dev DeviceID, play PlayID) (*Device, error) {
	d, err := ss.device(dev)
	if err != nil {
		return nil, err
	}
	if ss.state == Idle {
		return nil, ErrWrongState
	}
	if play != ss.play {
		return nil, ErrStale
	}
	return d, nil
}
```

A device that gets `ErrStale` reads the new state and shows it. Each new play gets a new ID, even a repeat of the same track. So a late `TrackEnded` for the first B cannot end the second B.

### One lock for each user, effects after unlock

Each `Session` has its own mutex, because two users share no playback state. Each method checks its guards, changes the state, and adds slow work to a list of effects. The effects run after the unlock:

```go
// effects holds calls that must run after the session lock is released.
type effects []func()

func (fx *effects) add(f func()) { *fx = append(*fx, f) }

func (s *Service) with(ss *Session, fn func(ss *Session, now time.Time, fx *effects) error) error {
	var fx effects
	ss.mu.Lock()
	err := fn(ss, s.clock.Now(), &fx)
	ss.mu.Unlock()
	for _, f := range fx {
		f()
	}
	return err
}
```

`locked(u, fn)` finds the session of `u` under the read lock of `Service.mu`, releases that lock, and then calls `with`. A push or a play log record never runs with a lock held. Two calls can run their effects in a different order than the order in which they held the lock. Each push carries `Version` for that reason; see Notification Flow.

## 11. External Inputs

| Signal | Becomes |
|---|---|
| The device starts to play the audio | `DeviceEvent{Kind: BufferReady}` → `Report` |
| The device runs out of audio data | `DeviceEvent{Kind: BufferEmpty}` → `Report` |
| The device plays to the end of the track | `DeviceEvent{Kind: TrackEnded}` → `Report` |
| The device cannot get the audio: no network, a bad file or a license refusal | `DeviceEvent{Kind: LoadFailed}` → `Report` |
| The app opens, or its connection comes back | `Connect` |
| Every 10 s while the app is connected | `Heartbeat` |
| The app closes | `Disconnect` |
| No heartbeat from a device for 30 s | `SweepDevices` puts the device offline |

```go
// DeviceEvent is one report from a device. Immutable.
type DeviceEvent struct {
	Device DeviceID        // the sender; it must be the active device
	Kind   DeviceEventKind // BufferReady, BufferEmpty, TrackEnded or LoadFailed
	Play   PlayID          // the play that the report is about
}
```

The session has no audio, so it cannot know when a track ends or when the network is too slow. A server timer at `since + duration` fires early as soon as the device waits for data. So the active device reports what happens. The session accepts a report only when it comes from the active device and names the current play.

```go
// Report applies an event from the active device. An event from another
// device, or about an old play, gets ErrStale and changes nothing.
func (s *Service) Report(u UserID, ev DeviceEvent) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.device(ev.Device)
		if err != nil {
			return err
		}
		if ss.active != d.ID || ss.state == Idle || ev.Play != ss.play {
			return ErrStale
		}
		d.seen = now // an event also shows that the device is there
		switch {
		case ev.Kind == BufferReady && ss.state == Buffering:
			ss.state, ss.since, ss.failures = Playing, now, 0
		case ev.Kind == BufferEmpty && ss.state == Playing:
			s.checkpoint(ss, now, fx)
			ss.state = Buffering
		case ev.Kind == TrackEnded && (ss.state == Playing || ss.state == Buffering):
			s.checkpoint(ss, now, fx)
			_, ok := ss.order.Ended()
			s.advance(ss, ok)
		case ev.Kind == LoadFailed && ss.state == Buffering:
			ss.failures++
			if ss.failures >= s.cfg.MaxLoadFailures {
				ss.state, ss.reason = Paused, TooManyFailures
			} else {
				_, ok := ss.order.Next() // not a user skip
				s.advance(ss, ok)
			}
		default:
			return nil // a legal event that changes nothing in this state
		}
		s.changed(ss, now, fx)
		return nil
	})
}
```

The device gateway is the adapter. It holds one connection for each device and turns its messages into `Report`, `Heartbeat` and `Disconnect` calls. In the other direction it implements `Notifier`. The tests call `Report` directly and use a fake `Notifier` that records each push.

## 12. State Machine: Playback

![State machine: Playback](assets/music-streaming-service-lld/02-playback-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | AddUser | | Idle | |
| Idle | Play | start track has a license; sender online | Buffering | copy the context; new play; sender becomes active if no device is |
| Buffering | BufferReady | from the active device, for the current play | Playing | start the play clock; failures = 0 |
| Buffering | LoadFailed | under 3 failures in a row; a next item exists | Buffering | next item as a new play; not a skip |
| Buffering | LoadFailed | under 3 failures in a row; end of the order; RepeatOff | Idle | clear the context |
| Buffering | LoadFailed | third failure in a row | Paused | reason TooManyFailures |
| Buffering | Pause | | Paused | reason ByUser |
| Buffering | device lost | it was the active device | Paused | reason DeviceLost |
| Playing | BufferEmpty | | Buffering | stop the play clock |
| Playing | Transfer | target online | Buffering | stop the play clock; target becomes active |
| Playing | Pause | | Paused | stop the play clock; reason ByUser |
| Playing | device lost | it was the active device | Paused | stop the play clock at the last heartbeat; reason DeviceLost |
| Playing | TrackEnded | RepeatOne | Buffering | the same track as a new play |
| Playing | TrackEnded | a next item exists | Buffering | next item as a new play |
| Playing | TrackEnded | end of the order; RepeatOff | Idle | clear the context |
| Playing | Next | play ID matches; skip allowed; a next item exists | Buffering | stop the play clock; next item as a new play |
| Playing | Next | play ID matches; skip allowed; end of the order; RepeatOff | Idle | clear the context |
| Playing | Previous | position over 3 s, or no track before it in the play order | Playing | position 0; the same play |
| Playing | Previous | position 3 s or less; a track before it in the play order | Buffering | the track before as a new play |
| Playing | Play | | Buffering | new context; new play |
| Paused | Resume | | Buffering | sender becomes active if no device is; failures = 0 |
| Paused | Next | play ID matches; skip allowed; a next item exists | Buffering | next item as a new play |
| Paused | Previous | position 3 s or less; a track before it in the play order | Buffering | the track before as a new play |
| Paused | Play | | Buffering | new context; new play |

`Next`, `Previous` and `Play` act the same in `Buffering` as in `Playing`. A restart by `Previous` keeps the state, so a paused track restarts paused. `Seek`, `SetShuffle`, `SetRepeat` and `AddToQueue` never change the state.

Each state means one thing:

- `Idle`: no current track and no context.
- `Buffering`: the active device has no audio for the current play yet. The play clock is stopped.
- `Playing`: the play clock runs.
- `Paused`: the play clock is stopped until `Resume`. `Reason` says why, so the apps can show "playback stopped on your phone".

`Resume` goes to `Buffering`, not to `Playing`. The device may have dropped its audio during the pause, or a new device may be active. The clock starts only when the device says that it plays. One rule then covers a resume, a transfer and a retry after load failures.

`Next` holds the guarded rows for a skip. The play ID check runs before the skip check, so a stale press does not use a skip:

```go
// Next skips the play named by play. A second Next for the same play gets
// ErrStale, so two devices that press Next together skip one track.
func (s *Service) Next(u UserID, dev DeviceID, play PlayID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.current(dev, play)
		if err != nil {
			return err
		}
		if !ss.allowSkip(now) {
			return ErrSkipLimit
		}
		ss.claim(d)
		s.checkpoint(ss, now, fx)
		_, ok := ss.order.Next()
		s.advance(ss, ok)
		s.changed(ss, now, fx)
		return nil
	})
}
```

`allowSkip` keeps the skip times of the last hour, oldest first. It drops the times that left the window, refuses a skip when 6 remain, and otherwise adds `now`. A refused skip returns before `changed`, so the version stays the same.

```go
// allowSkip records a user skip at now if the plan allows one more skip in
// the sliding window.
func (ss *Session) allowSkip(now time.Time) bool {
	p := ss.user.Plan
	if p.SkipLimit == 0 {
		return true
	}
	cut := now.Add(-p.SkipWindow)
	i := 0
	for i < len(ss.skips) && !ss.skips[i].After(cut) {
		i++
	}
	ss.skips = ss.skips[i:]
	if len(ss.skips) >= p.SkipLimit {
		return false
	}
	ss.skips = append(ss.skips, now)
	return true
}
```

`Previous` holds the two rows for the 3-second rule. The position decides between a restart and a move back:

```go
// Previous restarts the current track after RestartAfter. Before that, it
// goes back one track in the play order. It is never a skip.
func (s *Service) Previous(u UserID, dev DeviceID, play PlayID) error {
	return s.locked(u, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.current(dev, play)
		if err != nil {
			return err
		}
		ss.claim(d)
		s.checkpoint(ss, now, fx)
		if ss.offset > s.cfg.RestartAfter {
			ss.offset = 0 // the same play, from the start
		} else if _, ok := ss.order.Previous(); ok {
			s.start(ss)
		} else {
			ss.offset = 0 // the first track of the cycle
		}
		s.changed(ss, now, fx)
		return nil
	})
}
```

Three helpers keep each change of play the same on every path. `start` gives the current item a new `PlayID`, resets the position, the listened time and the count flag, and sets `Buffering`. `advance` calls `start`, or clears the context and goes `Idle` at the end of the order. `claim` makes the sender the active device when no device is active.

## 13. Sub-Component Lifecycle: Device

The device is the part of the design with the most faults. It is the only part on a mobile network. It can disappear with no message, come back with an old view, and send events about a play that is no longer current. The session must stay correct with no help from it.

![Sub-component lifecycle: Device](assets/music-streaming-service-lld/03-device-lifecycle.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | Connect | | Online | push the state to the device |
| Offline | Connect | | Online | push the state to the device |
| Offline | Heartbeat | | Offline | ErrUnknownDevice; the device must connect again |
| Online | Play, Resume, Next or Previous | no device is active | Active | the playback starts on this device |
| Online | Transfer | the target is this device | Active | the old active device becomes Online; playback goes to Buffering at the position |
| Online | Disconnect | | Offline | |
| Online | sweep | no heartbeat for 30 s | Offline | |
| Active | Transfer | the target is another device | Online | stop the play clock |
| Active | Disconnect | | Offline | session Paused at now; reason DeviceLost |
| Active | sweep | no heartbeat for 30 s | Offline | session Paused at the last heartbeat; reason DeviceLost |

The device has no state field. Two fields store the three states:

| Device state | Fields |
|---|---|
| Offline | `Device.Online == false` |
| Online | `Device.Online`, and `Session.active != Device.ID` |
| Active | `Device.Online`, and `Session.active == Device.ID` |

One field for the active device makes "two active devices" impossible to store. A `Status` field on each device could hold `Active` on two devices after a missed update.

`drop` is the path for a lost device. It stops the play clock at the time of the last heartbeat, not at the time of the sweep:

```go
// drop puts a device offline. If it was the active device, the play clock
// stops at time at, when the session last heard from the device, and the
// session pauses.
func (s *Service) drop(ss *Session, d *Device, at time.Time, fx *effects) {
	d.Online = false
	if ss.active != d.ID {
		return
	}
	ss.active = ""
	if ss.state == Playing || ss.state == Buffering {
		s.checkpoint(ss, at, fx)
		ss.state, ss.reason = Paused, DeviceLost
	}
}
```

`SweepDevices` runs from a ticker every 5 s. It takes a list of the sessions under the read lock of `Service.mu`, releases it, and then locks one session at a time. For each online device with no heartbeat for more than `DeviceTimeout`, it calls `drop(ss, d, d.seen, fx)`.

### Normal path: Maya moves B to the laptop

```text
t = 2:59   phone  ┌────────┐  Transfer(laptop)                ┌────────┐
                  │ Active │ ───────────────────────────────▶ │ Online │
                  └────────┘                                  └────────┘
           laptop ┌────────┐                                  ┌────────┐
                  │ Online │ ───────────────────────────────▶ │ Active │
                  └────────┘                                  └────────┘
           lock:  checkpoint: offset 2:59, listened 2:59, so play-1 counts now
                  active = laptop; Playing → Buffering; version + 1
           after unlock: PlayLog.Record(play-1); push to the phone (stop) and the laptop (load B at 2:59)
t = 3:00   phone  Report(TrackEnded, play-1)   → ErrStale: the phone is not active
t = 3:00   laptop Report(BufferReady, play-1)  → Playing; the clock starts at 2:59
t = 3:01   laptop Report(TrackEnded, play-1)   → C as play-2, Buffering
```

The phone ended B before it read the push. Without the active-device check, both `TrackEnded` events would move the order, and C would never play.

### Error path: the phone goes into a tunnel

```text
t      event                                     phone     laptop    session
0:00   Play(Road Trip, 1), BufferReady           Active    Online    Playing, play-1
0:10   heartbeats every 10 s from both devices
1:40   last heartbeat from the phone
2:10   sweep: phone silent for 30 s, not more    Active    Online    Playing
2:15   sweep: phone silent for 35 s              Offline   Online    Paused at 1:40, DeviceLost
2:20   phone Heartbeat → ErrUnknownDevice        Offline   Online    Paused
2:21   phone Connect                             Online    Online    Paused; push to both devices
2:30   laptop Resume                             Online    Active    Buffering at 1:40
```

The session pauses at 1:40, the last time that it heard from the phone. The phone stopped the audio at about that time, so a position of 2:15 would skip 35 s that Maya never heard. The phone comes back `Online`, not `Active`. The laptop sent `Resume` and no device was active, so the laptop becomes active.

### Device timers and limits

| Knob | Value | Too low | Too high |
|---|---|---|---|
| Heartbeat interval | 10 s | Many messages from each idle app. | Fewer heartbeats fit in `DeviceTimeout`, so one lost message can drop the device. |
| `DeviceTimeout` | 30 s | A short tunnel pauses the music. | The other apps show the phone as active long after it went silent. |
| Sweep interval | 5 s | Each sweep locks every session, so many sweeps waste CPU. | A lost device stays active up to 5 s longer. |
| `MaxLoadFailures` | 3 | One bad file pauses the music. | With no network, the session moves through many tracks before it pauses. |

### The device in the snapshot

`StateView.Device` names the active device, and `StateView.Devices` lists each device with its derived status. The apps show the online devices as transfer targets. A device that sees another ID in `Device` stops its audio. The active device compares `Play` and `Position` with what it plays, and loads or seeks when they differ.

## 14. Why Not the Naive Approach?

### Naive 1: Pick a random track on each Next

```text
input:  a playlist of 50 tracks, shuffle on
naive:  each Next plays tracks[rand.IntN(50)]
result: P(a repeat in the first 10 tracks) = 1 − (50 × 49 × … × 41) / 50^10 = 62%
        Next presses to hear all 50 tracks: 50 × (1 + 1/2 + … + 1/50) ≈ 225 on average
        Previous has no order to go back in
```

**Fails because:** each pick forgets the earlier picks. A shuffle must fix a whole order one time, and then walk it.

### Naive 2: Shuffle the playlist in place

```text
input:  Road Trip = [A, B, C, D, E]; Maya turns shuffle on during B
naive:  rand.Shuffle on Playlist.Entries
result: Road Trip = [E, B, A, D, C] for Ravi and on every device
        shuffle off: the old order is gone
        Ravi's remove of index 2, sent before the shuffle, now removes A
```

**Fails because:** shuffle belongs to one playback, not to the playlist. The order must be a separate permutation over a copy.

### Naive 3: Swap each position with any position

```text
input:  [A, B, C]
naive:  for i := range s { j := rand.IntN(3); s[i], s[j] = s[j], s[i] }
draws:  3 × 3 × 3 = 27 draw sequences with equal chances, for 6 orders
result: ABC 4   ACB 5   BAC 5   BCA 5   CAB 4   CBA 4      (out of 27)
```

**Fails because:** 27 is not a multiple of 6, so some orders must come up more often. ACB comes up 5/27 = 18.5% of the time instead of 16.7%. Fisher-Yates with `IntN(i + 1)` makes 3 × 2 = 6 sequences, one for each order.

### Naive 4: Put queued tracks into the play order

```text
input:  play order [B, C, D, E], cursor on B; Maya adds X
naive:  insert X after the cursor: [B, X, C, D, E]
then:   shuffle on  → [B, D, E, X, C]: X now plays third
        shuffle off → the order is the context positions again, and X has no position: X is gone
```

**Fails because:** X is a request for "next", not a part of the album. The user queue must be a separate list that plays first and that shuffle does not touch.

## 15. Chosen Algorithm: Visualised

The play order has three parts: the context copy, the permutation with its cursor, and the user queue. Each case below changes some of them. The context of Road Trip is `0 A, 1 B, 2 C, 3 D, 4 E`.

![Shuffle on and off during B](assets/music-streaming-service-lld/04-shuffle-toggle.svg)

### Case 1: Next with tracks in the user queue

```text
order:   [0 1 2 3 4]   cursor 1 (B)   queue [X]
Next  →  current X, from the queue    cursor 1   queue []
Next  →  queue empty: cursor 2        current C
```

**Result:** X plays, then C. The cursor does not move for a queue item, so the play order goes on where it stopped.

### Case 2: Next at the end of the order

```text
order [0 1 2 3 4], cursor 4 (E), queue empty
RepeatOff              → no next item: the session goes Idle
RepeatAll, no shuffle  → cursor 0 → A
RepeatAll, shuffle     → last = 4 (E); first = IntN(4) is 0..3, and a value ≥ last moves up by 1,
                         so first is never 4
                         order = [first] + Fisher-Yates over the other 4 positions
```

**Result:** a new shuffled cycle never starts with the track that ended the old one, so E never plays two times in a row.

### Case 3: Shuffle on in the middle of the context

```text
before:  order [0 1 2 3 4], cursor 1 (B), queue [X]
build:   order = [1] + the other positions [0 2 3 4]
draws:   i = 3: IntN(4) = 1 → swap rest[3] and rest[1] → [0 4 3 2]
         i = 2: IntN(3) = 2 → no change                → [0 4 3 2]
         i = 1: IntN(2) = 0 → swap rest[1] and rest[0] → [4 0 3 2]
after:   order [1 4 0 3 2] = B E A D C, cursor 0 (B), queue [X]
up next: X, E, A, D, C
```

**Result:** B goes on as the same play. Every other track, A too, plays one time before the cycle ends.

### Case 4: Shuffle off

```text
before:  order [1 4 0 3 2], cursor 0 (B), queue [X]
after:   order [0 1 2 3 4], cursor = the context position of B = 1
up next: X, C, D, E
```

**Result:** the context goes on in its own order from the current track. A is before B, so A waits for the next cycle.

### Case 5: Previous

```text
position over 3 s                     → restart: position 0, the same play
current is a queue item (X)           → back to the cursor track (B); X does not come back
cursor > 0                            → cursor − 1; that track as a new play
cursor = 0, the first track of cycle  → restart
```

**Result:** Previous walks the same play order as Next, so the two agree after any shuffle toggle or new cycle. A queue item plays one time.

### Case 6: A track end with RepeatOne

```text
RepeatOne, B ends (TrackEnded)  → B again as a new play, play-2, so it can count again
RepeatOne, the user sends Next  → C: a skip always moves on
```

**Result:** `RepeatOne` changes only what a track end does.

## 16. Chosen Algorithm: Code

```go
// Next moves to the next item after a user skip or a track end. It returns
// false at the end of the order with RepeatOff.
func (o *PlayOrder) Next() (Item, bool) {
	if len(o.queue) > 0 { // Case 1: the user queue plays first; the cursor stays
		o.cur, o.queue = Item{Track: o.queue[0], Index: -1}, o.queue[1:]
		return o.cur, true
	}
	if o.pos+1 < len(o.order) {
		o.pos++
		o.cur = o.at(o.pos)
		return o.cur, true
	}
	if o.repeat == RepeatOff { // Case 2: the end of the order
		return Item{}, false
	}
	o.newCycle()
	o.cur = o.at(o.pos)
	return o.cur, true
}

// Ended moves on after the active device played the current track to its end.
func (o *PlayOrder) Ended() (Item, bool) {
	if o.repeat == RepeatOne { // Case 6: only a track end repeats the track
		return o.cur, true
	}
	return o.Next()
}

// Previous moves back one track in the play order. It returns false when the
// cursor is on the first track of the cycle; the caller then restarts the track.
func (o *PlayOrder) Previous() (Item, bool) {
	if o.cur.Index < 0 { // Case 5: from a user queue item, back to the cursor track
		o.cur = o.at(o.pos)
		return o.cur, true
	}
	if o.pos == 0 {
		return o.cur, false
	}
	o.pos--
	o.cur = o.at(o.pos)
	return o.cur, true
}

// SetShuffle builds a new order around the cursor track. The current track
// and the user queue do not change.
func (o *PlayOrder) SetShuffle(on bool) {
	if on == o.shuffle {
		return
	}
	o.shuffle = on
	o.reorder(o.order[o.pos]) // Case 3 and Case 4
}

// reorder builds a new order that starts from the context index i and puts
// the cursor on i.
func (o *PlayOrder) reorder(i int) {
	if o.shuffle {
		o.order, o.pos = shuffled(len(o.ctx.Tracks), i, o.rnd), 0 // Case 3
	} else {
		o.order, o.pos = identity(len(o.ctx.Tracks)), i // Case 4
	}
}

// newCycle starts the order again after its last track. A shuffled cycle gets
// a new permutation whose first track is not the last track of the old cycle.
func (o *PlayOrder) newCycle() {
	n := len(o.order)
	if !o.shuffle || n == 1 {
		o.pos = 0
		return
	}
	last := o.order[n-1]
	first := o.rnd.IntN(n - 1) // any index except last
	if first >= last {
		first++
	}
	o.order, o.pos = shuffled(n, first, o.rnd), 0
}

// shuffled returns the indices 0..n-1 with first at the front and the other
// indices in uniform random order (Fisher-Yates).
func shuffled(n, first int, rnd Rand) []int {
	order := make([]int, 0, n)
	order = append(order, first)
	for i := range n {
		if i != first {
			order = append(order, i)
		}
	}
	rest := order[1:]
	for i := len(rest) - 1; i > 0; i-- {
		j := rnd.IntN(i + 1) // j in [0, i]: a position that is not fixed yet
		rest[i], rest[j] = rest[j], rest[i]
	}
	return order
}
```

`Next`, `Ended` and `Previous` take O(1). A shuffle toggle and a new shuffled cycle take O(n) for a context of n tracks, and the order uses O(n) memory. `UpNext` reads the user queue, then the order after the cursor. It stops at the end of the cycle, because the next shuffled cycle does not exist yet.

`newCycle` picks the first track of the new cycle uniformly from the n − 1 positions other than `last`. `IntN(n - 1)` gives a value in `[0, n − 2]`, and the `+1` step moves the values from `last` up by one. So every position except `last` has the same chance.

> [!WARNING]
> `rnd.IntN(i)` in place of `rnd.IntN(i + 1)` is Sattolo's algorithm. It never leaves a track in its own place, so it makes only cyclic permutations, and most orders never come up. `TestShuffledIsUniform` runs every draw sequence and finds this mistake at once.

> [!CAUTION]
> A `*rand.Rand` from `math/rand/v2` is not safe for concurrent use. Sessions shuffle under their own locks at the same time, so `GlobalRand` uses the top-level `rand.IntN`, which is safe.

## 17. Play Counts

A play counts after 30 s of listened time. The position cannot decide it: after a seek to 2:55, the position is past 30 s after 5 s of sound.

```text
time   event                  position   listened   counted
0:00   BufferReady(play-1)    0:00       0 s
0:25   Seek(play-1, 2:00)     2:00       25 s       no
0:29   Pause                  2:04       29 s       no
0:29   Resume, BufferReady    2:04       29 s
0:35   Pause                  2:10       35 s       yes: PlayLog.Record(play-1, 35 s)
0:35   Resume, BufferReady    2:10       35 s
1:25   TrackEnded             3:00       85 s       already counted
```

`checkpoint` does the count. It runs at every transition out of `Playing`, so the count happens at the first event after 30 s of listened time:

```go
// checkpoint moves the time since the play clock started into the position
// and the listened time, then counts the play once it reaches CountAfter.
// It changes nothing unless the state is Playing.
func (s *Service) checkpoint(ss *Session, t time.Time, fx *effects) {
	if ss.state != Playing {
		return
	}
	run := max(0, min(t.Sub(ss.since), ss.duration()-ss.offset))
	ss.offset += run
	ss.listened += run
	ss.since = t
	if !ss.counted && ss.listened >= s.cfg.CountAfter {
		ss.counted = true
		e := PlayEvent{User: ss.user.ID, Play: ss.play, Track: ss.order.Current().Track.ID,
			Context: ss.order.Context().Ref, Listened: ss.listened}
		fx.add(func() { s.log.Record(e) })
	}
}
```

`run` stops at the end of the track, so a phone that goes silent near the end cannot add listened time past the duration. `since = t` makes a second call safe: it adds only the time after the first call. `counted` makes the count one time for each play. The play log also keeps each `(User, Play)` pair once, so a retry after a crash cannot count twice.

A play that goes on with no event counts at its end, when `TrackEnded` calls `checkpoint`. A track shorter than 30 s never counts.

> [!CAUTION]
> Do not count from the position. A user who seeks to the last 5 s of each track would count a play for each track with 5 s of sound.

## 18. Notification Flow

```mermaid
sequenceDiagram
    participant P as Phone (active)
    participant L as Laptop
    participant S as Service
    participant G as PlayLog
    participant N as Notifier
    P->>S: Next(play-1)
    Note over S: play-1 is current. B counts at 40 s. C is play-2, version 8.
    L->>S: Next(play-1)
    Note over S: play-2 is current, so ErrStale.
    S-->>L: ErrStale
    S->>G: Record(play-1, B, 40 s)
    S->>N: push version 8 to the phone and the laptop
    N->>P: version 8: C, play-2, Buffering
    P->>S: Report(BufferReady, play-2)
    Note over S: Playing, version 9.
    S->>N: push version 9 to the phone and the laptop
    N->>L: version 9 arrives
    N->>L: version 8 arrives late
    Note over L: keeps 9, drops 8
```

Every push and play log record is an effect, so it runs after the unlock. `changed` adds 1 to the version and builds one `StateView` for all devices under the lock:

```go
// changed adds 1 to the version and pushes a copy of the state to every
// online device after the unlock.
func (s *Service) changed(ss *Session, now time.Time, fx *effects) {
	ss.version++
	v := s.view(ss, now)
	for _, d := range ss.devices {
		if d.Online {
			id := d.ID
			fx.add(func() { s.notify.Push(ss.user.ID, id, v) })
		}
	}
}
```

The push holds the whole state, not a command such as "load C" or "seek to 2:00". A device compares the newest state with what it plays and changes only what differs. A lost push does no harm: the next push or a `State` call after a reconnect brings the device up to date. Two effect lists can run in either order, so the device keeps the push with the highest version and drops the others.

> [!NOTE]
> In memory, the effect list is enough. With a database, the process can stop after the commit and before the play log record. An outbox row, written in the same transaction as the state change, closes that gap.

## 19. Concurrency Model

```text
 API goroutines, one per request          device gateway goroutines      ticker goroutine
 Play, Next, Pause, Transfer, ...         Report, Heartbeat, Connect     SweepDevices
          │                                         │                          │
          └──────────────────────┬──────────────────┴──────────────────────────┘
                                 │  find the session under Service.mu (read lock), then release it
                                 ▼
              ┌─────────────────────────────────────────┐
              │ Session.mu: one for each user           │  state, play order, play clock,
              │ check guards, change, add effects       │  devices, skips; held a few µs
              └────────────────────┬────────────────────┘
                                   ▼
 before the lock: Catalog and Playlists reads (Play, AddToQueue)
 after the unlock: Notifier pushes, PlayLog records
 Library.mu: separate; never held together with a Session.mu
```

**Ownership invariant:** only code that holds `Session.mu` changes a session, its devices or its play order. At most one device of a user is active, and only the current play accepts commands and events.

The first hazard is a double skip. Both devices send `Next(play-1)`, and the lock puts the two calls in an order:

![Two Next presses and a late event on one lock](assets/music-streaming-service-lld/05-two-next-race.svg)

The first call moves to play-2. The second call and the late `TrackEnded` both name play-1, so they get `ErrStale` and change nothing.

The second hazard is a slow call under the lock. `Play` reads the playlist and the catalog before it takes the lock, then applies the copy under it:

```go
// Play starts the track at position start of an album or a playlist.
func (s *Service) Play(u UserID, dev DeviceID, ref ContextRef, start int) error {
	ss := s.session(u)
	if ss == nil {
		return ErrNotFound
	}
	ctx, idx, err := s.resolve(ss.user, ref, start) // catalog calls; no lock held
	if err != nil {
		return err
	}
	return s.with(ss, func(ss *Session, now time.Time, fx *effects) error {
		d, err := ss.device(dev)
		if err != nil {
			return err
		}
		ss.claim(d)
		s.checkpoint(ss, now, fx)
		ss.order = NewPlayOrder(ctx, idx, ss.shuffle, ss.repeat, s.rnd)
		ss.failures = 0
		s.start(ss)
		s.changed(ss, now, fx)
		return nil
	})
}
```

`resolve` reads `ss.user` without the lock, because `user` never changes after `AddUser`. Two `Play` calls can resolve at the same time. The second call to take the lock wins, as if the user pressed Play two times in that order.

The third hazard is a deadlock between the library and a session. `Play` reads the library before it takes the session lock, and the library never calls the service. No path holds both locks, so no lock order can form a cycle.

One lock for each user carries the load. A user sends a few commands each minute, and each device sends a heartbeat every 10 s. A user with 5 devices takes the lock less than one time each second. Each hold is a few map reads and writes. Users never wait for each other.

Rejected: one global lock. Assume 10 million users, each with about 0.5 lock takes each second. One mutex then gets 5 million takes each second, and every user waits for every other user.

Rejected: one goroutine for each session that reads commands from a channel. It is also a single-writer design and equally correct. But most sessions are idle, and 10 million goroutines need at least 20 GB for their stacks. The mutex costs nothing for an idle session.

The lab's `TestConcurrentNextSkipsOnce` sends 20 `Next(play-1)` calls from two devices at the same time, and exactly one succeeds. `TestRandomCommandsKeepInvariants` runs 6 goroutines with 400 random commands each, from 3 devices, with views that can be old. Then it checks the invariants under the lock. It also checks that each online device, which keeps only its highest version, shows the final state. All tests run with `-race`.

## 20. Key Design Decisions and Rejected Alternatives

### The play order is a permutation over a copy

**Chosen:** `Play` copies the playable tracks into a `Context`, and `PlayOrder` holds a permutation of its positions with a cursor.

**Rejected: walk the live playlist by index.** A collaborator's remove shifts the indices, so the cursor points at a different track.

**Rejected: shuffle the playlist in place.** Every user of the playlist sees the new order, and shuffle off cannot bring back the old one.

### Previous walks the play order, not a history

**Chosen:** `Previous` moves the cursor back one place. From a queue item, it goes back to the cursor track.

**Rejected: a stack of played tracks.** After a shuffle toggle or a new cycle, the stack and the play order disagree. Previous, then Next, can then play a track that up next did not show.

### Commands and events name their play

**Chosen:** `Next`, `Previous`, `Seek` and every `DeviceEvent` carry a `PlayID`. A mismatch gets `ErrStale`.

**Rejected: "skip the current track".** Two devices that press Next together skip two tracks.

**Rejected: a version number on every command.** Any other change, such as a shuffle toggle on another device, then rejects the skip. The play ID rejects only a command about an old track.

### The device reports the track end; the session calculates the position

**Chosen:** the session stores `offset` and `since`, and the active device sends `TrackEnded`.

**Rejected: a server timer for each play.** It fires early when the device waits for data, and every pause, seek and skip must cancel it.

**Rejected: a position report from the device every second.** It sends millions of messages each second for a value that the session can calculate.

### A lost device pauses the playback at its last heartbeat

**Chosen:** the sweep puts a device offline after 30 s with no heartbeat, and the play clock stops at the last heartbeat.

**Rejected: keep the session in `Playing`.** The other devices show playback that nobody hears, and the position runs past the real one.

**Rejected: move the playback to another device.** The user did not ask for audio on the laptop, which can be in another room.

### Push the whole state with a version

**Chosen:** each change pushes a `StateView` with a version, and a device keeps the highest version.

**Rejected: push commands such as "load C" and "seek to 2:00".** A lost or late command leaves the device wrong, and the device cannot see that.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two devices press Next for the same play | The first moves to play-2. The second names play-1 and gets `ErrStale`, so one track moves and one skip is used. |
| The old device ends the track after a transfer | `Report` accepts events only from the active device, so the phone's `TrackEnded` gets `ErrStale`. |
| An event about the previous play arrives late | The play ID does not match, so `Report` returns `ErrStale` and changes nothing. |
| Pushes arrive out of order | The device keeps the push with the highest version. |
| The active device loses its network | The sweep puts it offline after 30 s. The session pauses at the time of its last heartbeat. |
| The lost device comes back and sends a heartbeat | `ErrUnknownDevice`. It must call `Connect`, and it comes back `Online`, not `Active`. |
| The user pauses as the track ends | If the pause takes the lock first, `TrackEnded` in `Paused` changes nothing. After `Resume`, the device reports the end again. |
| Shuffle on, then off, during one track | The play ID stays the same, and the play keeps its listened time. |
| The playlist holds one track two times | Each copy has its own context position, so each plays once in a cycle. Edits name the entry ID. |
| A collaborator removes the current track | The context is a copy, so the track plays on. The next `Play` leaves it out. |
| Two collaborators remove different copies of one track at the same time | Each `Remove` names an entry ID, so each removes the copy that its user saw. |
| A track has no license in the user's country | `resolve` leaves it out of the context. `Play` from it and `AddToQueue` of it get `ErrNotLicensed`. |
| `RepeatAll` with shuffle, at the end of a cycle | The first track of the new cycle is never the last track of the old cycle. |
| `RepeatOne` and the user presses Next | `Next` moves on. Only a track end repeats the track. |
| Previous on the first track of a cycle | The cursor is at 0, so the track restarts. |
| Previous from a queued track | The session goes back to the cursor track. The queued track does not come back. |
| A free user skips a 7th time in 60 minutes | `ErrSkipLimit`, and the version does not change. |
| A stale Next from a free user | `current` runs before `allowSkip`, so the stale press does not use a skip. |
| Three tracks in a row fail to load | Two failures move to the next track, and the third pauses the session with `TooManyFailures`. `Resume` resets the count. |
| No network at all, with `RepeatAll` | The failure limit pauses the session after 3 tracks. Without the limit, the session would cycle through the context with no end. |
| A seek to 2:55 on a 3:00 track | The position moves, and the listened time does not. A play with 10 s of sound does not count. |
| A track shorter than 30 s | It never counts. |
| The phone stops before it reports `TrackEnded` | The sweep pauses the session at the last heartbeat. `position` never goes past the track's duration. |
| `AddToQueue` while `Idle` | `ErrWrongState`. The user queue belongs to a play order, and `Idle` has none. |

## 22. Extension Points

| Extension | What changes |
|---|---|
| Explicit-content filter for a child account | A new `Access` that wraps `RegionAccess` and checks a new `Track.Explicit` field. `Session` and `PlayOrder` do not change. |
| Autoplay after the context ends | A `Recommender` port, called after the unlock when the order ends with `RepeatOff`. Its tracks start a new `Context` in place of `Idle`. |
| Ads for free users | `Item` gets a `Kind` field. `PlayOrder.Next` adds an ad item every N plays when the `Plan` says so, and `Next` refuses a skip during an ad. |
| Offline downloads | A `Download` record on the device with a license expiry, and an offline `Access`. The session does not change, because the device still reports events. |
| Gapless play or crossfade | The device loads the next track early from `StateView.UpNext`. The session does not change, because `TrackEnded` still marks the change of play. |
| Group session for several users | `Session` gets a member list. Each member's `Next` uses the same play ID check, and the one-active-device rule stays. |
| Podcast resume points | A new `ContextKind`, and `checkpoint` writes the position to a `ResumeStore` port after the unlock. |
| Durable sessions | Each `with` block becomes a transaction on the session row, with `version` as the optimistic lock, and each effect becomes an outbox row. |

## 23. Staff-Level Summary

```text
DEVICES   phone, laptop, speaker ──► Service API          one lock for each user; play ID on track commands
                                        │
DECIDE    Session state machine ◄───────┤                  State machine with Buffering; play clock from offset and since
          PlayOrder ◄───────────────────┤                  Iterator; permutation over a copy; Fisher-Yates; user queue first
                                        │ before the lock
READ      Catalog, Playlists, Access    │                  Ports; Strategy for licenses; copy at Play
                                        ▼ after the unlock
OUTSIDE   Notifier, PlayLog, Clock, Rand                   Observer with versions; each play counted once
```

### Invariants

1. **One active device.** A user has at most one active device, and it is online. The state is `Playing` or `Buffering` only when a device is active.
2. **One move for each skip.** `Next`, `Previous`, `Seek` and every device event name a play. Only the current play accepts them.
3. **Shuffle keeps the current track.** A shuffle toggle changes only the order. The play, the position and the user queue stay.
4. **Each position once in a cycle.** While shuffle stays on, each context position plays at most once before the cycle ends.
5. **The clock runs only in `Playing`.** Only `checkpoint` moves the position and the listened time, and the position never passes the track's duration.
6. **Each play counts once.** A play goes to the `PlayLog` at most once, and only after 30 s of listened time.
7. **The newest state wins.** Each change adds 1 to the version, and a device ignores a push with a lower version.

### Sources

- [Fisher-Yates shuffle](https://en.wikipedia.org/wiki/Fisher%E2%80%93Yates_shuffle): the algorithm, the biased naive swap, and Sattolo's variant.
- [Go `math/rand/v2`](https://pkg.go.dev/math/rand/v2): the top-level functions are safe for concurrent use; a `*Rand` is not.
- [Spotify Web API: Get Playback State](https://developer.spotify.com/documentation/web-api/reference/get-information-about-the-users-current-playback): a real playback state with the active device, shuffle, repeat and progress fields.

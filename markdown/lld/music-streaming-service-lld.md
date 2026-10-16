# Music Streaming Service LLD

## 1. Interview Positioning

- Edits: Ravi removes a track from the playlist that Maya plays. What does Maya hear next?
- Queue: Maya adds X, then turns shuffle on. When does X play?
- Shuffle: how do you show that every order has the same chance?
- Position: which code moves the position each second?
- Double press: the phone and the laptop press Next at the same time. How many tracks move?
- Lost device: the phone goes into a tunnel. Where does the playback stop?
- Skips: a free user skips 6 tracks at 12:59. Can the user skip at 13:00?
- Royalties: Maya seeks to 2:55 and listens 5 s. Does the play count?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design the playback core of a music streaming service. A user plays an album or a playlist on one of their devices. The user can pause, seek, skip to the next track and go back. The user can also add a track to a queue and turn shuffle and repeat on and off.
>
> Every device of the user shows the playback and the tracks up next, and the user can move the playback to another device. Users edit playlists together. A free user can skip 6 tracks in an hour. A track with no license in the user's country does not play. The device that plays the audio reports when a track ends. A play counts for royalties after 30 seconds of listened time.

The design is the playback core, in one process, with one session for each user. It leaves out search, recommendations, audio delivery, ads, payments and offline downloads. The catalog, the device gateway and the play history are ports.

![The components of the music streaming service](assets/music-streaming-service-lld/00-components.svg)

One example runs through the note. Maya lives in India and has a phone and a laptop. Her collaborative playlist "Road Trip" holds five tracks, A to E, each 3:00 long. Her friend Ravi can edit it. She starts it at B on her phone, then calls `AddToQueue(X)`:

![Maya plays Road Trip from B](assets/music-streaming-service-lld/01-running-example.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Play` | Copy an album or a playlist into a new context, and start one of its tracks. | Yes |
| `Pause` / `Resume` | Stop the play clock, or ask the active device to play again. | Yes |
| `Seek` | Move the position inside the current play. | Yes |
| `Next` / `Previous` | Move forward or back in the play order. `Next` is a skip. | Yes |
| `AddToQueue` | Add a licensed catalog track to the user queue of this user. It plays after the current track and after the tracks queued before it. | Yes |
| `SetShuffle` / `SetRepeat` | Change how the play order goes on. | Yes |
| `Connect` / `Heartbeat` / `Disconnect` | Put a device online, keep it online, or take it offline. | Yes |
| `Transfer` | Make another online device the active device, at the current position. | Yes |
| `Report` | Apply an event from the active device: buffer ready, buffer empty, track ended or load failed. | Yes |
| `Create` / `Add` / `Remove` | Edit a shared playlist. `Add` puts a track at the end, and `Remove` names an entry ID. | Yes |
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
| User queue | The tracks that the user added with `AddToQueue`. They play before the play order goes on, and only the session of that user holds them. |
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
| What happens to the playback when someone edits the playlist? | Nothing: the session plays a copy made at `Play`. Layer 1. |
| Can a playlist hold the same track two times? | Yes, so edits name an entry ID, and the order holds positions. Layer 1. |
| Must the service check licenses? | Yes, for each track: a track with no license in the user's country stays out of the context and the queue. Layer 1. |
| Does a queued track play once before the context goes on, or does it join the list? | It plays once, first, as in Spotify. Layer 2. |
| What does shuffle do in the middle of an album? | The current track stays, and the other tracks get a random order. Layer 3. |
| Who knows that a track ended? | The active device, because the session has no audio. Layer 4. |
| What does Previous do? | After 3 s it restarts the track; before that, it goes back one track. Layer 4. |
| Can two devices of one user play audio at the same time? | No: one device is active, and the others are remote controls. Layers 5 and 6. |
| What if the active device disappears? | No heartbeat for 30 s puts it offline, and the playback pauses at its last heartbeat. Layer 6. |
| Do free users have limits? | 6 skips in any 60 minutes. Layer 7. |
| When does a play count for royalties? | After 30 s of listened time, one time for each play. Layer 8. |

**Assumptions:** one process with one `Session` for each user; the catalog, the device gateway and the play history are ports; each device holds a connection and gets pushes; the audio server checks the license again before it sends audio.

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

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: A Play Order Over a Copy

**Requirement:** Ravi removes A while Maya plays B. Maya's next track is still C, and the next `Play` leaves A out.

**First attempt: the session stores an index into the live playlist.**

```text
playlist   [A, B, C, D, E]; current index 1 (B)
Ravi       removes A: [B, C, D, E]; index 1 is now C
Next       index 2: D
result     C never plays
```

**Fails because:** a collaborator's edit shifts the indices under the cursor, which breaks Playlist edit during playback.

**Invariant (safety):** the context of a play never changes after `Play`, and the current track is `ctx.Tracks[order[pos]]`.

**Smallest change:** `Play` copies the playable tracks into a `Context` before it takes the session lock. The play order is a permutation of the context positions, and the cursor is a place in that order:

```text
Playlists.Tracks("road-trip")  [A, B, C, D, E]
Catalog.Tracks(ids)            duration and markets of each
Access.Check(Maya, t)          drop each track not licensed in India
context  [A, B, C, D, E]       never changes
order    [0 1 2 3 4]           positions in the context
cursor   1 (B)                 the place in the order
```

A license belongs to a track, so an album plays without its blocked tracks, and `Play` from a blocked track gets `ErrNotLicensed`. Positions also handle duplicates: B at positions 1 and 3 plays once at each. Edits to the playlist name an `Entry` ID, so two collaborators who remove two copies of one track each remove the copy they saw.

| Operation | Context | What changes |
|---|---|---|
| `Play` | A new copy | The order and the cursor start again, and the user queue starts empty. |
| `SetShuffle` | The same copy | `order` becomes a new permutation, such as `[1 4 0 3 2]`. |
| `AddToQueue` | The same copy | The track goes to the end of `queue`. |
| `Next` / `Previous` | The same copy | `cursor` moves, or `Next` takes the first track of `queue`. |
| A playlist edit by Ravi | The same copy | Nothing in Maya's session until her next `Play`. |

> [!IMPORTANT]
> **P1. Play a copy, and keep the order as positions over it.** Holds when the source can change during the use, and the use must be stable until the user starts it again.

## 7. Layer 2: The User Queue

**Requirement:** Maya adds X, then skips B: X plays, then C. A shuffle toggle does not move X.

**First attempt: insert X into the play order after the cursor.**

```text
order        [B, C, D, E], cursor on B; add X
insert       [B, X, C, D, E]
shuffle on   [B, D, E, X, C]: X now plays fourth
shuffle off  the order is positions again: X is gone
```

**Fails because:** X is a request for "next", not a part of the context, so shuffle and repeat move it or lose it. That breaks Queue before context.

**Invariant (safety):** the user queue plays first, one time for each track, in the order added; shuffle and repeat never touch it, and a queue item does not move the cursor.

**Smallest change:** `PlayOrder.queue`, a separate list. `Next` takes from it first; `Previous` from a queue item goes back to the cursor track. This is the Iterator pattern: callers ask `PlayOrder` for the next item and never index the context:

```go
// Next moves to the next item after a user skip or a track end. It returns
// false at the end of the order with RepeatOff.
func (o *PlayOrder) Next() (Item, bool) {
	if len(o.queue) > 0 { // the user queue plays first; the cursor stays
		o.cur, o.queue = Item{Track: o.queue[0], Index: -1}, o.queue[1:]
		return o.cur, true
	}
	if o.pos+1 < len(o.order) {
		o.pos++
		o.cur = o.at(o.pos)
		return o.cur, true
	}
	if o.repeat == RepeatOff { // the end of the order
		return Item{}, false
	}
	o.newCycle()
	o.cur = o.at(o.pos)
	return o.cur, true
}

// Ended moves on after the active device played the current track to its end.
func (o *PlayOrder) Ended() (Item, bool) {
	if o.repeat == RepeatOne { // only a track end repeats the track
		return o.cur, true
	}
	return o.Next()
}

// Previous moves back one track in the play order. It returns false when the
// cursor is on the first track of the cycle; the caller then restarts the track.
func (o *PlayOrder) Previous() (Item, bool) {
	if o.cur.Index < 0 { // from a user queue item, back to the cursor track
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
```

`Next`, `Ended` and `Previous` take O(1). `UpNext` reads the user queue, then the order after the cursor.

| | `PlaylistStore.Add` | `AddToQueue` |
|---|---|---|
| Who calls it | Any collaborator, such as Ravi | The listener, Maya |
| What changes | The shared playlist, for every user | Only Maya's playback |
| Where the track goes | The end of `Playlist.Entries` | The end of the user queue |
| When Maya hears it | After her next `Play` | After the current track and the tracks queued before it |
| How long it stays | Until a user removes it | One play |

One editable list, as in YouTube Music, is correct only when an added track joins the list.

> [!IMPORTANT]
> **P2. Keep a one-time request in a list apart from the sequence it interrupts.** Holds when the request must survive reorders of the sequence, and must not repeat with it.

## 8. Layer 3: A Uniform Shuffle

**Requirement:** Maya turns shuffle on during B. B goes on as the same play, and each order of the other tracks has the same chance.

**First attempt: swap each position with any position.**

```text
input   [A, B, C]
loop    for each i: j = IntN(3); swap s[i], s[j]
draws   3 × 3 × 3 = 27 sequences for 6 orders
counts  ABC 4  ACB 5  BAC 5  BCA 5  CAB 4  CBA 4
```

**Fails because:** 27 is not a multiple of 6, so some orders come up more often: ACB has 5/27 = 18.5% instead of 16.7%. That breaks Shuffle keeps the current track, which needs a uniform order. A random track on each `Next` fails too: a repeat in the first 10 of 50 tracks has a 62% chance.

**Invariant (safety):** while shuffle stays on, each context position plays at most once in a cycle, and every order of the other positions has the same chance.

**Smallest change:** Fisher-Yates around the current track. The current track goes to the front, and only the other n − 1 positions get the shuffle. Walk i from the last position down to 1, pick j uniformly in `[0, i]`, and swap; position i is then final, so the draws make n! sequences, one for each order:

![Shuffle on and off during B](assets/music-streaming-service-lld/04-shuffle-toggle.svg)

```go
// SetShuffle builds a new order around the cursor track. The current track
// and the user queue do not change.
func (o *PlayOrder) SetShuffle(on bool) {
	if on == o.shuffle {
		return
	}
	o.shuffle = on
	o.reorder(o.order[o.pos])
}

// reorder builds a new order that starts from the context index i and puts
// the cursor on i.
func (o *PlayOrder) reorder(i int) {
	if o.shuffle {
		o.order, o.pos = shuffled(len(o.ctx.Tracks), i, o.rnd), 0
	} else {
		o.order, o.pos = identity(len(o.ctx.Tracks)), i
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

A new shuffled cycle never starts with the track that ended the old one: `IntN(n - 1)` and the `+1` step give every position except `last` the same chance. Shuffle off puts the cursor on the context position of the current track, so the context goes on in its own order.

### Your turn

Order `[0 1 2 3 4]`, cursor on B (1). Shuffle on: the rest is `[0 2 3 4]`, and the draws are `IntN(4) = 1`, `IntN(3) = 2`, `IntN(2) = 0`. What is the new order?

<details><summary>Answer</summary>[1 4 0 3 2], which is B E A D C. i = 3 swaps rest[3] and rest[1]: [0 4 3 2]. i = 2 keeps it. i = 1 swaps rest[1] and rest[0]: [4 0 3 2]. B stays in front.</details>

> [!WARNING]
> `rnd.IntN(i)` in place of `rnd.IntN(i + 1)` is Sattolo's algorithm. It makes only cyclic permutations, so most orders never come up. `TestShuffledIsUniform` runs every draw sequence and finds this mistake.

> [!IMPORTANT]
> **P3. Prove a shuffle: count the orders that all draw sequences give.** Holds when the input is small enough to run every sequence, and the shuffle takes its random numbers from a port.

## 9. Layer 4: The Play Clock and the Track End

**Requirement:** B plays on the phone. The position on every device is right, and C starts when the phone has played B to its end.

**First attempt: a server timer that moves the position each second and ends the track at 3:00.**

```text
0:00   BufferReady; server timer for the end at 3:00
1:10   the phone waits 4 s for data
3:00   timer: B ends; C starts
phone  at 2:56: Maya loses the last 4 s of B
```

**Fails because:** the server has no audio, so its timer fires early as soon as the device waits for data. A tick each second also costs 10 million callbacks a second for 10 million users. That breaks Start a context.

**Invariant (safety):** the position moves only in `Playing`, as `offset + (now − since)` up to the duration, and only a report from the active device ends a track.

**Smallest change:** a lazy play clock. `offset` is the position when the clock last stopped or moved, and `since` is when it last started. `checkpoint` moves `now − since` into `offset` at every transition out of `Playing`. The active device reports `BufferReady`, `BufferEmpty`, `TrackEnded` and `LoadFailed`:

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

`Buffering` keeps the clock stopped until the device plays, so one rule covers a resume, a transfer and a retry after load failures. `RepeatOne` changes only what a track end does: `Ended` returns the same track as a new play, and `Next` still moves on. Three load failures in a row pause the session with `TooManyFailures`.

> [!IMPORTANT]
> **P4. Let the component that does the work report its end, and compute the progress on read.** Holds when the server cannot observe the work, and progress is a linear function of time between reports.

## 10. Layer 5: Commands That Name Their Play

**Requirement:** the phone and the laptop press Next for play-1 at the same time. One `Next` succeeds, the other gets `ErrStale`, and C plays.

**First attempt: `Next` means "skip the current track".**

```text
phone    Next: skip B; C starts as play-2
laptop   Next: skip C; D starts as play-3
result   two skips used; C never plays
```

**Fails because:** a command about the current track is not safe to apply two times, which breaks One skip for two presses.

**Invariant (safety):** `Next`, `Previous`, `Seek` and every `DeviceEvent` name a play, and only the current play accepts them.

**Smallest change:** each new play gets a new `PlayID`, even a repeat of the same track. `current` checks the device and the play before any change, and `Next` checks the play before the skip limit, so a stale press does not use a skip:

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

![Two Next presses and a late event on one lock](assets/music-streaming-service-lld/05-two-next-race.svg)

In the figure, the phone's `Next(play-1)` takes the lock first and moves B to C as play-2. The laptop's `Next(play-1)` and the phone's late `TrackEnded(play-1)` then get `ErrStale`, with no change and no skip.

Each `Session` has its own mutex, and `with` runs the effects after the unlock. A version on every command would also reject a skip after an unrelated change, such as a shuffle toggle on another device; the play ID rejects only a command about an old track.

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

### Your turn

`RepeatOne` is on. B ends, B starts again as play-2, and then the phone's late `TrackEnded(play-1)` arrives. What happens?

<details><summary>Answer</summary>ErrStale, and nothing changes. The event names play-1, and the current play is play-2, so a late event for the first B cannot end the second B.</details>

> [!IMPORTANT]
> **P5. Make a relative command name the item it acts on.** Holds when two clients can send the same relative command, and the server can tell the current item from an old one.

## 11. Layer 6: One Active Device

**Requirement:** the phone goes into a tunnel at 1:40. At 2:15 the sweep puts it offline, and the session is `Paused` at 1:40.

**First attempt: the sweep pauses the session at the time of the sweep.**

```text
1:40   last heartbeat from the phone; the audio stops
2:15   sweep: phone silent for 35 s; pause at 2:15
resume at 2:15: Maya never heard 1:40 to 2:15
```

**Fails because:** the phone stopped the audio at about its last heartbeat, so 35 s of the track are skipped. That breaks Lost device.

**Invariant (safety):** a user has at most one active device, and it is online; when it is lost, the clock stops at its last heartbeat.

**Smallest change:** one field, `Session.active`, names the active device, so two active devices cannot be stored. `drop` stops the play clock at `d.seen`, the last heartbeat:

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

A transfer makes the target active at the current position, in `Buffering`. `Report` accepts events only from the active device, so after a transfer with 1 s of B left, the phone's `TrackEnded` gets `ErrStale`, and C is not skipped. A lost device that comes back is `Online`, not `Active`.

> [!IMPORTANT]
> **P6. Store the one active member as one field, and stop its clock at the last time you heard from it.** Holds when members can vanish with no message, and a heartbeat bounds when they were last alive.

## 12. Layer 7: The Free Skip Limit

**Requirement:** Maya, on the free plan, skips 6 times in 6 minutes, then a 7th time: `ErrSkipLimit`. At 61 minutes a skip works again.

**First attempt: a counter that resets at the top of each hour.**

```text
12:57 to 12:59   6 skips; counter 6
13:00            counter reset to 0
13:00 to 13:02   6 more skips: 12 skips in 5 minutes
```

**Fails because:** the limit is 6 skips in any 60 minutes, and a fixed window allows twice that across the reset. That breaks Free skip limit.

**Invariant (safety):** a free user has at most 6 accepted skips in any 60-minute window; a refused skip changes nothing.

**Smallest change:** a sliding window of skip times. `allowSkip` drops the times that left the window, refuses a skip when 6 remain, and otherwise adds `now`. A refused skip returns before `changed`, so the version stays the same:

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

A track end, `Previous` and a load failure are not skips. `Free` and `Premium` are two values of `Plan`, not two classes.

> [!IMPORTANT]
> **P7. Enforce "N in any window" with a sliding log of times.** Holds when N is small, so the log stays short, and the limit must hold for every window, not only calendar ones.

## 13. Layer 8: Play Counts

**Requirement:** Maya listens 25 s, seeks to 2:00, listens 4 s, pauses, then listens 6 s more and pauses. No count at 29 s; one count with 35 s at the second pause.

**First attempt: count the play when the position passes 30 s.**

```text
0:00   BufferReady; Seek(2:55)
0:05   position 3:00, past 30 s: counted
sound  5 s of audio for one royalty play
```

**Fails because:** a seek moves the position without sound, which breaks Play count.

**Invariant (safety):** a play goes to the `PlayLog` at most once, and only after 30 s of listened time; a seek does not change the listened time.

**Smallest change:** `listened`, apart from the position. `checkpoint` adds the run time to both; `Seek` sets `offset` only:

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

`run` stops at the end of the track, so a silent phone cannot add listened time past the duration. `since = t` makes a second call safe, `counted` makes the count one time for each play, and the play log keeps each `(User, Play)` pair once. A track shorter than 30 s never counts.

> [!IMPORTANT]
> **P8. Count a reward from the measured activity, not from a position the user controls.** Holds when the user can move the position for free, and the reward pays for the activity.

## 14. How We Derive the Entities

| Noun | Becomes | Reason |
|---|---|---|
| Session | Entity → `Session` | From "the playback": one for each user, with the state machine, the devices, the current play and the skips. The name is `Session` because it holds more than the playback. |
| Play order | Entity → `PlayOrder` | From "shuffle keeps the current track": the order must live apart from the tracks. It holds the permutation, the cursor and the user queue, and all three change. |
| Item | Value Object → `Item` | One track in the play order or in the user queue. |
| Context | Value Object → `Context` | From "a playlist edit does not change the playback": `Play` copies the playable tracks. Nothing changes the copy. |
| Context reference | Value Object → `ContextRef` | Names the album or the playlist that a context came from. The apps and the play log show it. |
| Catalog | Interface → `Catalog` | A port. Another system owns the albums and the tracks, and `resolve` reads them before the lock. |
| Playlists | Interface → `Playlists` | A port that gives the track IDs of a playlist. `Service` reads playlists only through it. |
| Playlist store | Entity → `PlaylistStore` | From "users edit playlists together": one store owns every playlist under one lock. It also implements `Playlists`. |
| Playlist | Entity → `Playlist` | Has an ID, an owner and entries that users change. `Version` goes up on each edit. |
| Entry | Entity → `Entry` | From "a playlist can hold one track two times": each place in a playlist has its own ID, and edits name it. |
| Service | Entity → `Service` | The one stateful component that owns the sessions. It reads the catalog before the lock and runs the effects after it. |
| Notifier | Interface → `Notifier` | From "every device shows the playback": a port that pushes each new `StateView` to one device. |
| State view | Derived → `StateView` | A read-only copy of a session, built for each push. Nothing stores it. |
| Up next | Derived → `StateView.UpNext` | Calculated from the user queue and the play order for each push. Never stored. |
| Device view | Value Object → `DeviceView` | One device as the apps show it, inside a `StateView`. |
| Track | Value Object → `Track` | Catalog data: duration and markets. The markets are on the track, because a playlist mixes albums and one album can hold tracks with different rights. |
| Album | Value Object → `Album` | Catalog data. `Catalog` owns it; this design only reads it. |
| Device | Entity → `Device` | Has an ID and a lifecycle: offline, online, active. |
| Device event | Event → `DeviceEvent` | From "the device that plays the audio reports when a track ends": the session has no audio. The active device reports buffer ready, buffer empty, track ended or load failed. |
| User | Value Object → `User` | The session keeps a copy of the account: ID, plan and country. The account service owns the real record. |
| Plan | Value Object → `Plan` | From "a free user can skip 6 tracks in an hour": the skip limit of a subscription. `Free` and `Premium` are two values of one type, not two classes. |
| Access | Interface → `Access` | From "a track with no license in the user's country does not play": a strategy that decides if a user may play a track. One check can join several rules, such as region and explicit content. |
| Region access | Implementation → `RegionAccess` | Implements `Access`: it compares the user's country with the markets of the track. |
| Country | Value Object → `Country` | An ISO country code. `User.Country` holds it, and `Access` compares it with `Track.Markets`. |
| Play | Attribute → `Session.play` | The current play is a `PlayID` and the clock fields in the session. Only a counted play leaves the session, as a `PlayEvent`. |
| Play event | Event → `PlayEvent` | One counted play: the user, the track, the context and the listened time. The session sends it to the play log. |
| Play log | Interface → `PlayLog` | From "a play counts for royalties": a port. This design only writes counted plays; the royalty system reads them. |
| Listened time | Attribute → `Session.listened` | A duration that only the play clock changes. |
| Queue | Attribute → `PlayOrder.queue` | The user queue: a list of tracks inside the play order, with no identity of its own. |
| Shuffle | Attribute → `Session.shuffle` | A flag. When it changes, `PlayOrder.SetShuffle` builds a new order. |
| Repeat mode | Value Object → `RepeatMode` | An enum with three values. `Session.repeat` holds it, and the next context also uses it. |
| Clock | Interface → `Clock` | A port that gives the time. Tests move it to check skips and the 30-second rule. |
| Real clock | Implementation → `RealClock` | Implements `Clock` with the `time` package. |
| Rand | Interface → `Rand` | A port that gives random numbers for the shuffle. Tests make the shuffle fixed. |
| Global rand | Implementation → `GlobalRand` | Implements `Rand` with the `math/rand/v2` top-level functions. |
| Config | Value Object → `Config` | The limits and timeouts, fixed at start. |
| Deps | Value Object → `Deps` | The ports that `NewService` gets, in one struct. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Service        owns one Session for each user; resolves contexts before the lock; runs effects after it
Session        the playback of one user: state, active device, current play, play clock and skips
PlayOrder      the play order over one context: cursor, user queue, shuffle and repeat rules
Context        a copy of the playable tracks of one album or playlist
ContextRef     names an album or a playlist
Item           one track in the play order or in the user queue
Device         one app of a user: online or offline, and the time of its last heartbeat
PlaylistStore  owns the playlists; edits name an entry ID
Playlist       an ordered list of entries, with an owner and a version
Entry          one place in a playlist, with its own ID
Track          catalog data: duration and markets
Album          catalog data: an ordered list of tracks
User           a copy of the account: plan and country
Plan           the skip limit of a subscription
Country        an ISO country code
RepeatMode     what happens after the last track or at a track end: off, all or one
DeviceEvent    one report from the active device about one play
DeviceView     one device as the apps show it
StateView      a read-only copy of a session, sent in each push
PlayEvent      one counted play, for the play log
Config         the limits and timeouts
Deps           the ports that NewService gets
Catalog        gives albums and tracks
Playlists      gives the track IDs of a playlist
Access         decides if a user may play a track
RegionAccess   Access that compares the user's country with the track's markets
Notifier       pushes a StateView to one device
PlayLog        stores each counted play one time
Clock          gives the time
RealClock      Clock over the time package
Rand           gives random numbers for the shuffle
GlobalRand     Rand over the math/rand/v2 top-level functions
```

## 15. Core Types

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

// Playlists is called by Service outside the session lock; implemented by PlaylistStore.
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

// Deps holds the ports. NewService gets all of them; no method creates one.
type Deps struct {
	Clock     Clock
	Rand      Rand
	Catalog   Catalog
	Playlists Playlists
	Access    Access
	Notifier  Notifier
	PlayLog   PlayLog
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

// PlaylistStore owns every playlist. One mutex guards them all, because users of
// different accounts edit the same collaborative playlist.
type PlaylistStore struct {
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

// RegionAccess allows a track only in the countries of its license.
type RegionAccess struct{}

// RealClock is the production Clock: time.Now.
type RealClock struct{}

// GlobalRand uses the math/rand/v2 top-level source, which is safe for
// concurrent use by many sessions.
type GlobalRand struct{}
```

## 16. Entity and Communication Diagram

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
    class PlaylistStore {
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
    class Deps {
        +Clock Clock
        +Rand Rand
        +Catalog Catalog
        +Playlists Playlists
        +Access Access
        +Notifier Notifier
        +PlayLog PlayLog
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
    PlaylistStore ..|> Playlists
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
    PlaylistStore "1" *-- "*" Playlist
    Playlist "1" *-- "*" Entry
    %% ── Associations ──
    Session "1" --> "0..1" Device : active
    Entry "*" --> "1" Track : track ID
    Album "*" --> "*" Track : track IDs
    %% ── Dependencies ──
    Service ..> Deps : NewService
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

## 17. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Iterator | `PlayOrder` | Callers ask for `Next`, `Previous` or `Ended` and never index the context (Layer 2). |
| Strategy | `Access`, `RegionAccess` | License rules change by country and by account type. `resolve` and `AddToQueue` call `Check` the same way for every rule. |
| Adapter | `Catalog`, `Playlists`, `Notifier`, `PlayLog`, `Clock`, `Rand` | Each external system is behind one interface. A scripted `Rand` makes each shuffle exact. |
| Observer | `Notifier` | Every device of the user gets each change, after the unlock. |
| Optimistic concurrency | `Session`, `DeviceEvent` | A command or event names the play that its sender saw (Layer 5). |

### SOLID in This Design

**Single Responsibility:** `PlayOrder` changes when the rules for next, back, shuffle or repeat change. `Session` changes when the state machine or the device rules change. `PlaylistStore` changes when the playlist edit rules change. `RegionAccess` changes when the license rules change.

**Open/Closed:** an explicit-content filter for a child account is a new `Access` type that wraps `RegionAccess`. A push over a different protocol is a new `Notifier` type. `Session` and `PlayOrder` do not change for either.

**Liskov Substitution:** every `Access` returns nil or an error and never changes the track. Every `PlayLog` stores each `(User, Play)` pair at most once. Every `Rand.IntN(n)` returns a value in `[0, n)`.

**Interface Segregation:** `Catalog` has two methods, and `Playlists` is a separate port, so the playback core never sees playlist edits. If the gateway later needs device commands such as volume, add a separate `DeviceControl` port.

**Dependency Inversion:** `NewService` gets every port in a `Deps` struct. No method calls `time.Now` or `rand.IntN`; all time comes through `Clock`, so a test can run the sweep exactly 35 s after the last heartbeat.

## 18. External Inputs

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

The device gateway is the adapter. It holds one connection for each device and turns its messages into `Report`, `Heartbeat` and `Disconnect` calls; in the other direction it implements `Notifier`. `Report` is in Layer 4. The tests call it directly and use a fake `Notifier` that records each push.

## 19. State Machine: Playback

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

## 20. Sub-Component Lifecycle: Device

![Sub-component lifecycle: Device](assets/music-streaming-service-lld/03-device-lifecycle.svg)

`drop` is in Layer 6.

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

`SweepDevices` runs from a ticker every 5 s. It takes a list of the sessions under the read lock of `Service.mu`, releases it, and locks one session at a time.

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

## 21. Notification Flow

![Two devices press Next on play-1](assets/music-streaming-service-lld/06-two-next-calls.svg)

Every push and play log record is an effect, so it runs after the unlock (steps 4 and 5). `changed` adds 1 to the version and builds one `StateView` for all devices under the lock:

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

The push holds the whole state, not a command such as "load C" or "seek to 2:00". A device compares the newest state with what it plays and changes only what differs. A lost push does no harm: the next push or a `State` call after a reconnect brings the device up to date. Two effect lists can run in either order, so the device keeps the push with the highest version and drops the others. In steps 9 and 10, the laptop gets version 9 first and drops version 8.

## 22. Concurrency Model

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
 PlaylistStore.mu: separate; never held together with a Session.mu
```

**Ownership invariant:** only code that holds `Session.mu` changes a session, its devices or its play order. At most one device of a user is active, and only the current play accepts commands and events.

`Play` reads the playlist and the catalog before it takes the session lock, then applies the copy under it:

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

`resolve` reads `ss.user` without the lock, because `user` never changes after `AddUser`. The playlist store has its own lock and never calls the service, so no path holds both locks. A user takes the session lock less than one time each second, and users never wait for each other.

## 23. Key Design Decisions and Rejected Alternatives

### One lock for each user

**Chosen:** one mutex in each `Session`; slow calls run before the lock or after the unlock.

**Rejected: one global lock.** With 10 million users at about 0.5 lock takes each second, one mutex gets 5 million takes each second.

**Rejected: one goroutine for each session.** Most sessions are idle, and 10 million goroutines need at least 20 GB for their stacks.

The layers cover the other decisions: the copy (Layer 1), the separate queue (Layer 2), Fisher-Yates (Layer 3), the device reports and the lazy clock (Layer 4), the play ID (Layer 5), the pause at the last heartbeat (Layer 6), the sliding window (Layer 7), and the listened time (Layer 8).

### Previous walks the play order, not a history

**Chosen:** `Previous` moves the cursor back one place. From a queue item, it goes back to the cursor track.

**Rejected: a stack of played tracks.** After a shuffle toggle or a new cycle, the stack and the play order disagree, so Previous, then Next, can play a track that up next did not show.

### Push the whole state with a version

**Chosen:** each change pushes a `StateView` with a version, and a device keeps the highest version.

**Rejected: push commands such as "load C" and "seek to 2:00".** A lost or late command leaves the device wrong, and the device cannot see that.

## 24. Edge Cases the Interviewer Will Probe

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

## 25. Extension Points

| Extension | What changes |
|---|---|
| Explicit-content filter for a child account | A new `Access` that wraps `RegionAccess` and checks a new `Track.Explicit` field. `Session` and `PlayOrder` do not change. |
| Play a licensed version of the same song | One recording can have several track IDs, such as the single and the album version, with different markets. A new `Catalog` method maps a blocked track to a licensed version, and `resolve` puts that one in the `Context`; Spotify calls this track relinking. |
| Autoplay after the context ends | A `Recommender` port, called after the unlock when the order ends with `RepeatOff`. Its tracks start a new `Context` in place of `Idle`. |
| Ads for free users | `Item` gets a `Kind` field. `PlayOrder.Next` adds an ad item every N plays when the `Plan` says so, and `Next` refuses a skip during an ad. |
| Offline downloads | A `Download` record on the device with a license expiry, and an offline `Access`. The session does not change, because the device still reports events. |
| Gapless play or crossfade | The device loads the next track early from `StateView.UpNext`. The session does not change, because `TrackEnded` still marks the change of play. |
| Group session for several users | `Session` gets a member list. Each member's `Next` uses the same play ID check, and the one-active-device rule stays. |
| Podcast resume points | A new `ContextKind`, and `checkpoint` writes the position to a `ResumeStore` port after the unlock. |
| Durable sessions | Each `with` block becomes a transaction on the session row, with `version` as the optimistic lock, and each effect becomes an outbox row. |

## 26. Staff-Level Summary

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

1. **A stable context.** The context of a play never changes after `Play`. Safety.
2. **Queue first, once.** The user queue plays first, one time for each track, and shuffle and repeat never touch it. Safety.
3. **Shuffle keeps the current track.** A shuffle toggle changes only the order. The play, the position and the user queue stay. Safety.
4. **Each position once in a cycle.** While shuffle stays on, each context position plays at most once before the cycle ends. Safety.
5. **The clock runs only in `Playing`.** Only `checkpoint` moves the position and the listened time, and the position never passes the track's duration. Safety.
6. **One move for each skip.** `Next`, `Previous`, `Seek` and every device event name a play. Only the current play accepts them. Safety.
7. **One active device.** A user has at most one active device, and it is online. Safety.
8. **Skip limit.** A free user has at most 6 accepted skips in any 60 minutes. Safety.
9. **Each play counts once.** A play goes to the `PlayLog` at most once, and only after 30 s of listened time. Safety.
10. **The newest state wins.** Each change adds 1 to the version, and a device ignores a push with a lower version. Safety.

### Sources

- [Fisher-Yates shuffle](https://en.wikipedia.org/wiki/Fisher%E2%80%93Yates_shuffle): the algorithm, the biased naive swap, and Sattolo's variant.
- [Go `math/rand/v2`](https://pkg.go.dev/math/rand/v2): the top-level functions are safe for concurrent use; a `*Rand` is not.
- [Spotify Web API: Get Playback State](https://developer.spotify.com/documentation/web-api/reference/get-information-about-the-users-current-playback): a real playback state with the active device, shuffle, repeat and progress fields.

## 27. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. When the context ends, play recommended tracks.
2. Free users hear an ad every 4 tracks, and cannot skip it.
3. Several users share one session at a party.
4. Podcasts resume where the user stopped.

<details><summary>Answers</summary>1. A Recommender port called after the unlock when the order ends with RepeatOff; its tracks start a new Context in place of Idle, so A stable context still holds. 2. Item gets a Kind field; PlayOrder.Next adds an ad item every N plays when the Plan says so, and Next refuses a skip during an ad. 3. Session gets a member list; each member's Next uses the same play ID check, so One move for each skip holds across users. 4. A new ContextKind; checkpoint writes the position to a ResumeStore port after the unlock.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the playback core of a video course app. A learner plays a course of lessons on a phone, a tablet or a TV, and can move between them. The learner can shuffle a practice set and add a lesson to "watch next". Instructors reorder lessons while learners watch. A lesson counts as complete after 80% of its length is watched. Free learners can unlock 3 lessons a day.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. A session plays a copy of the course; instructor edits apply at the next start. 2. "Watch next" is a separate list. 3. The practice set uses Fisher-Yates around the current lesson. 4. The device reports the end, and the server computes the position on read. 5. Seek and next commands name the lesson play. 6. One active device, paused at its last heartbeat. 7. A sliding window for unlocks. 8. Completion counts watched time, not the position. Where a rule of this note does not apply as it is: 80% of a lesson is a fraction of its length, not a fixed 30 s, and a learner may rewatch a part, so watched time must count each second of the lesson once. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the core again: the types, `PlayOrder.Next`, `Previous`, `SetShuffle`, `shuffled`, `position`, `Report`, `current`, `Next`, `drop`, `allowSkip` and `checkpoint`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Ravi removes A while Maya plays B. What plays next?</summary>C: the session plays a copy, with positions in the order. Counterexample: an index into the live playlist plays D.</details>

<details><summary>P2. Maya adds X, then turns shuffle on. When does X play?</summary>Next, from the separate user queue. Counterexample: X inserted into the order moves to fourth place.</details>

<details><summary>P3. How do you show that the shuffle is uniform?</summary>Run every draw sequence and count one order for each. Counterexample: swap with any position gives ACB 5 of 27.</details>

<details><summary>P4. Which code moves the position each second?</summary>None: position is offset + (now − since), and the device reports the end. Counterexample: a server timer ends B 4 s early.</details>

<details><summary>P5. Two devices press Next at once. How many tracks move?</summary>One: the second names an old play and gets ErrStale. Counterexample: "skip the current track" skips C too.</details>

<details><summary>P6. The phone goes into a tunnel at 1:40. Where does the playback stop?</summary>At 1:40, the last heartbeat. Counterexample: a pause at the sweep time skips 35 s.</details>

<details><summary>P7. Six skips at 12:59. Can the user skip at 13:00?</summary>No: the window slides. Counterexample: a reset each hour allows 12 skips in 5 minutes.</details>

<details><summary>P8. Seek to 2:55 and listen 5 s. Does the play count?</summary>No: the count reads listened time. Counterexample: a count from the position.</details>

<details><summary>Invariant: A stable context</summary>Play makes a copy that nothing changes. Counterexample: a live playlist index.</details>

<details><summary>Invariant: Queue first, once</summary>A separate list that shuffle and repeat skip. Counterexample: RepeatAll plays an inserted X in each cycle.</details>

<details><summary>Invariant: Shuffle keeps the current track</summary>The current track goes to the front of the new order. Counterexample: a full reshuffle restarts B as a new play.</details>

<details><summary>Invariant: Each position once in a cycle</summary>A permutation, walked once. Counterexample: a random track on each Next.</details>

<details><summary>Invariant: The clock runs only in Playing</summary>checkpoint at each transition out of Playing. Counterexample: a clock that runs in Buffering.</details>

<details><summary>Invariant: One move for each skip</summary>The play ID check. Counterexample: two Next presses skip two tracks.</details>

<details><summary>Invariant: One active device</summary>One field, Session.active. Counterexample: a Status on each device holds Active on two.</details>

<details><summary>Invariant: Skip limit</summary>A sliding log of skip times. Counterexample: a counter reset at the top of the hour.</details>

<details><summary>Invariant: Each play counts once</summary>counted and the (User, Play) key. Counterexample: a retry after a crash counts twice.</details>

<details><summary>Invariant: The newest state wins</summary>A device keeps the highest version. Counterexample: two effect lists arrive out of order.</details>

## 28. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Play a copy, and keep the order as positions over it | The source can change during the use. | [Food delivery](food-delivery-lld.md): order lines |
| P2. Keep a one-time request in a list apart from the sequence it interrupts | The request must survive reorders, and must not repeat. | None yet |
| P3. Prove a shuffle: count the orders that all draw sequences give | The input is small enough to run every sequence, and the random numbers come from a port. | [Chess](chess-game-lld.md): perft |
| P4. Let the component that does the work report its end, and compute the progress on read | The server cannot observe the work. | [Chess](chess-game-lld.md): lazy clock |
| P5. Make a relative command name the item it acts on | Two clients can send the same relative command. | [Chess](chess-game-lld.md): ply number |
| P6. Store the one active member as one field, and stop its clock at the last heartbeat | Members can vanish with no message. | None yet |
| P7. Enforce "N in any window" with a sliding log of times | N is small, and the limit must hold for every window. | [Rate limiter](rate-limiter-lld.md) |
| P8. Count a reward from the measured activity, not from a position the user controls | The user can move the position for free. | None yet |

## 29. Evidence

The lab is [labs/lld/music-streaming](../../labs/lld/music-streaming/). `go test -race ./...` passes all 30 tests.

| Claim | Test | Status |
|---|---|---|
| A playlist edit does not change the context; edits name entry IDs; only editors edit (Layer 1). | `TestPlaylistEditDoesNotChangeTheContext`, `TestRemoveByEntryID`, `TestOnlyEditorsEdit` | Passes |
| Licenses are checked for each track, and an album plays without blocked tracks (Layer 1). | `TestLicensing`, `TestAlbumContext` | Passes |
| The user queue plays first and the cursor stays (Layer 2). | `TestQueuePlaysFirstAndCursorStays`, `TestQueueThenContext` | Passes |
| Previous walks the play order (Layer 2). | `TestPreviousWalksTheOrder`, `TestPrevious` | Passes |
| The end of the order goes `Idle`, or a new cycle with `RepeatAll` (Layer 2). | `TestEndOfOrder`, `TestEndOfContext` | Passes |
| Fisher-Yates is uniform, and the naive swap is biased (Layer 3). | `TestShuffledIsUniform`, `TestNaiveShuffleIsBiased` | Passes |
| A shuffle toggle keeps the current track; a new cycle does not start with the last track (Layer 3). | `TestShuffleToggle`, `TestShuffleCycles` | Passes |
| The position is computed on read, and the example of this note plays as described (Layer 4). | `TestLazyPosition`, `TestRunningExample` | Passes |
| `RepeatOne` repeats only on a track end (Layer 4). | `TestRepeatOne`, `TestRepeatOneRepeatsOnlyOnTrackEnd` | Passes |
| Three load failures pause the session (Layer 4). | `TestLoadFailures` | Passes |
| Two Next presses skip one track, also under concurrent calls (Layer 5). | `TestTwoDevicesPressNext`, `TestConcurrentNextSkipsOnce` | Passes |
| Events for old plays are stale; a track end while paused changes nothing (Layer 5). | `TestEventsForOldPlaysAreStale`, `TestTrackEndedWhilePaused` | Passes |
| A transfer moves the playback; a lost device pauses at its last heartbeat (Layer 6). | `TestTransfer`, `TestDeviceLost` | Passes |
| The free skip limit uses a sliding window (Layer 7). | `TestFreeSkipLimit` | Passes |
| A play counts once after 30 s of listened time; a seek to the end does not count (Layer 8). | `TestPlayCount`, `TestSeekToEndDoesNotCount` | Passes |
| Random commands from three devices keep every invariant. | `TestRandomCommandsKeepInvariants` | Passes |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

// Package musicstreaming is the playback core of a music streaming service:
// play contexts, the play order with shuffle and repeat, the user queue, one
// active device for each user, and play counts.
package musicstreaming

import (
	"errors"
	"time"
)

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

func DefaultConfig() Config {
	return Config{
		RestartAfter:    3 * time.Second,
		CountAfter:      30 * time.Second,
		DeviceTimeout:   30 * time.Second,
		MaxLoadFailures: 3,
		UpNextLen:       10,
	}
}

var (
	ErrNotFound      = errors.New("not found")
	ErrUnknownDevice = errors.New("device is not connected")
	ErrWrongState    = errors.New("not allowed in this state")
	ErrStale         = errors.New("the command or event names a play that is not current")
	ErrSkipLimit     = errors.New("skip limit reached")
	ErrNotLicensed   = errors.New("track is not licensed in this country")
	ErrBadPosition   = errors.New("position is outside the track")
	ErrForbidden     = errors.New("user may not edit this playlist")
)

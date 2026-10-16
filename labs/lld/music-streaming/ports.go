package musicstreaming

import (
	"math/rand/v2"
	"slices"
	"time"
)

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

// RegionAccess allows a track only in the countries of its license.
type RegionAccess struct{}

func (RegionAccess) Check(u User, t Track) error {
	if slices.Contains(t.Markets, u.Country) {
		return nil
	}
	return ErrNotLicensed
}

type RealClock struct{}

func (RealClock) Now() time.Time { return time.Now() }

// GlobalRand uses the math/rand/v2 top-level source, which is safe for
// concurrent use by many sessions.
type GlobalRand struct{}

func (GlobalRand) IntN(n int) int { return rand.IntN(n) }

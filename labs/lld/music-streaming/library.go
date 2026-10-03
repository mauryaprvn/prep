package musicstreaming

import (
	"fmt"
	"slices"
	"sync"
)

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

func NewLibrary() *Library {
	return &Library{playlists: map[PlaylistID]*Playlist{}}
}

func (l *Library) Create(owner UserID, name string, collaborative bool) PlaylistID {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.seq++
	id := PlaylistID(fmt.Sprintf("pl-%d", l.seq))
	l.playlists[id] = &Playlist{ID: id, Owner: owner, Name: name, Collaborative: collaborative}
	return id
}

// Add appends t to the playlist and returns the new entry's ID.
func (l *Library) Add(id PlaylistID, by UserID, t TrackID) (EntryID, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	p, err := l.editable(id, by)
	if err != nil {
		return "", err
	}
	l.seq++
	e := Entry{ID: EntryID(fmt.Sprintf("e-%d", l.seq)), Track: t, AddedBy: by}
	p.Entries = append(p.Entries, e)
	p.Version++
	return e.ID, nil
}

// Remove deletes one entry. A second call for the same entry changes nothing.
func (l *Library) Remove(id PlaylistID, by UserID, e EntryID) error {
	l.mu.Lock()
	defer l.mu.Unlock()
	p, err := l.editable(id, by)
	if err != nil {
		return err
	}
	i := slices.IndexFunc(p.Entries, func(x Entry) bool { return x.ID == e })
	if i < 0 {
		return nil // already removed
	}
	p.Entries = slices.Delete(p.Entries, i, i+1)
	p.Version++
	return nil
}

// Get returns a copy of the playlist.
func (l *Library) Get(id PlaylistID) (Playlist, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	p := l.playlists[id]
	if p == nil {
		return Playlist{}, ErrNotFound
	}
	c := *p
	c.Entries = slices.Clone(p.Entries)
	return c, nil
}

// Tracks returns the track IDs in playlist order. It implements Playlists.
func (l *Library) Tracks(id PlaylistID) ([]TrackID, error) {
	p, err := l.Get(id)
	if err != nil {
		return nil, err
	}
	ids := make([]TrackID, len(p.Entries))
	for i, e := range p.Entries {
		ids[i] = e.Track
	}
	return ids, nil
}

func (l *Library) editable(id PlaylistID, by UserID) (*Playlist, error) {
	p := l.playlists[id]
	if p == nil {
		return nil, ErrNotFound
	}
	if p.Owner != by && !p.Collaborative {
		return nil, ErrForbidden
	}
	return p, nil
}

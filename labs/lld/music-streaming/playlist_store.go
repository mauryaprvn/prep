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

// PlaylistStore owns every playlist. One mutex guards them all, because users of
// different accounts edit the same collaborative playlist.
type PlaylistStore struct {
	mu        sync.Mutex
	playlists map[PlaylistID]*Playlist
	seq       int
}

func NewPlaylistStore() *PlaylistStore {
	return &PlaylistStore{playlists: map[PlaylistID]*Playlist{}}
}

func (ps *PlaylistStore) Create(owner UserID, name string, collaborative bool) PlaylistID {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	ps.seq++
	id := PlaylistID(fmt.Sprintf("pl-%d", ps.seq))
	ps.playlists[id] = &Playlist{ID: id, Owner: owner, Name: name, Collaborative: collaborative}
	return id
}

// Add appends t to the playlist and returns the new entry's ID.
func (ps *PlaylistStore) Add(id PlaylistID, by UserID, t TrackID) (EntryID, error) {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	p, err := ps.editable(id, by)
	if err != nil {
		return "", err
	}
	ps.seq++
	e := Entry{ID: EntryID(fmt.Sprintf("e-%d", ps.seq)), Track: t, AddedBy: by}
	p.Entries = append(p.Entries, e)
	p.Version++
	return e.ID, nil
}

// Remove deletes one entry. A second call for the same entry changes nothing.
func (ps *PlaylistStore) Remove(id PlaylistID, by UserID, e EntryID) error {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	p, err := ps.editable(id, by)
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
func (ps *PlaylistStore) Get(id PlaylistID) (Playlist, error) {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	p := ps.playlists[id]
	if p == nil {
		return Playlist{}, ErrNotFound
	}
	c := *p
	c.Entries = slices.Clone(p.Entries)
	return c, nil
}

// Tracks returns the track IDs in playlist order. It implements Playlists.
func (ps *PlaylistStore) Tracks(id PlaylistID) ([]TrackID, error) {
	p, err := ps.Get(id)
	if err != nil {
		return nil, err
	}
	ids := make([]TrackID, len(p.Entries))
	for i, e := range p.Entries {
		ids[i] = e.Track
	}
	return ids, nil
}

func (ps *PlaylistStore) editable(id PlaylistID, by UserID) (*Playlist, error) {
	p := ps.playlists[id]
	if p == nil {
		return nil, ErrNotFound
	}
	if p.Owner != by && !p.Collaborative {
		return nil, ErrForbidden
	}
	return p, nil
}

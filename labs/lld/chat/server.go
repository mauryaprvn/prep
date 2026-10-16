package chat

import (
	"fmt"
	"sync"
	"time"
)

// PageSize is the most messages that one Sync returns.
const PageSize = 100

// Server is the entry point. The transport adapter calls it for each frame.
// Lock order: Server.mu, then Chat.mu, then Hub.mu, then Conn.mu.
type Server struct {
	mu     sync.RWMutex
	chats  map[ChatID]*Chat
	byUser map[UserID]map[ChatID]bool // the chats of each user
	groups int                        // the number of groups made; names the next one
	hub    *Hub
	notify Notifier
	now    func() time.Time
}

func NewServer(n Notifier, now func() time.Time) *Server {
	return &Server{
		chats:  make(map[ChatID]*Chat),
		byUser: make(map[UserID]map[ChatID]bool),
		hub:    newHub(now),
		notify: n,
		now:    now,
	}
}

// Connect opens a connection for one device. The device must call
// Chats and Sync after Connect: a message stored between the calls
// then comes by push, by Sync or by both, never by neither.
func (s *Server) Connect(u UserID, d DeviceID) *Conn {
	c := newConn(u, d)
	s.hub.add(c)
	return c
}

// Disconnect closes c. After the last device of a user disconnects, the user
// is offline.
func (s *Server) Disconnect(c *Conn) {
	s.hub.remove(c)
	c.close()
}

// Serve writes the events of c with write until the queue closes or write
// fails. The transport adapter runs it in one goroutine for each connection.
func (s *Server) Serve(c *Conn, write func(Event) error) {
	defer s.Disconnect(c)
	for ev := range c.Events() {
		if err := write(ev); err != nil {
			return
		}
	}
}

// Direct returns the direct chat of a and b, and makes it on first
// use. The ID comes from the sorted pair, so two users who start the
// chat at the same time get one chat.
func (s *Server) Direct(a, b UserID) ChatID {
	if b < a {
		a, b = b, a
	}
	id := ChatID("d:" + string(a) + ":" + string(b))
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.chats[id] == nil {
		s.addLocked(newChat(id, Direct, s.hub, []UserID{a, b}))
	}
	return id
}

// CreateGroup makes a group. The user who makes it is its admin.
func (s *Server) CreateGroup(admin UserID, members ...UserID) ChatID {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.groups++
	id := ChatID(fmt.Sprintf("g:%d", s.groups))
	c := newChat(id, Group, s.hub, append([]UserID{admin}, members...))
	c.members[admin].Admin = true
	s.addLocked(c)
	return id
}

func (s *Server) addLocked(c *Chat) {
	s.chats[c.id] = c
	for u := range c.members {
		s.indexLocked(u, c.id, true)
	}
}

func (s *Server) indexLocked(u UserID, id ChatID, in bool) {
	if !in {
		delete(s.byUser[u], id)
		return
	}
	if s.byUser[u] == nil {
		s.byUser[u] = make(map[ChatID]bool)
	}
	s.byUser[u][id] = true
}

// AddMember lets a group admin add u. u sees messages from the Added message on.
func (s *Server) AddMember(id ChatID, by, u UserID) error {
	s.mu.Lock() // a write lock: the index changes with the members
	defer s.mu.Unlock()
	c := s.chats[id]
	if c == nil {
		return ErrNoChat
	}
	if err := c.addMember(by, u, s.now()); err != nil {
		return err
	}
	s.indexLocked(u, id, true)
	return nil
}

// RemoveMember lets a group admin remove u, or lets u leave when by == u.
func (s *Server) RemoveMember(id ChatID, by, u UserID) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	c := s.chats[id]
	if c == nil {
		return ErrNoChat
	}
	if err := c.removeMember(by, u, s.now()); err != nil {
		return err
	}
	s.indexLocked(u, id, false)
	return nil
}

func (s *Server) chat(id ChatID) (*Chat, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	c := s.chats[id]
	if c == nil {
		return nil, ErrNoChat
	}
	return c, nil
}

// Send stores a message and pushes it to every member's devices. A retry with
// the same ClientMsgID returns the first message and pushes nothing.
func (s *Server) Send(id ChatID, from UserID, cid ClientMsgID, text string) (Message, error) {
	c, err := s.chat(id)
	if err != nil {
		return Message{}, err
	}
	m, offline, err := c.send(from, cid, text, s.now())
	if err != nil {
		return Message{}, err
	}
	for _, u := range offline { // after the unlock: a slow push service holds no chat
		s.notify.Notify(u, m)
	}
	return m, nil
}

// Sync returns up to limit messages after the Seq after, in Seq order.
func (s *Server) Sync(id ChatID, u UserID, after Seq, limit int) ([]Message, error) {
	c, err := s.chat(id)
	if err != nil {
		return nil, err
	}
	if limit <= 0 || limit > PageSize {
		limit = PageSize
	}
	return c.sync(u, after, limit)
}

// Chats returns the last Seq of each chat of u. A device calls
// it after Connect to find the chats that have messages it does not have.
func (s *Server) Chats(u UserID) map[ChatID]Seq {
	s.mu.RLock()
	defer s.mu.RUnlock()
	heads := make(map[ChatID]Seq, len(s.byUser[u]))
	for id := range s.byUser[u] {
		heads[id] = s.chats[id].last()
	}
	return heads
}

// Ack says that a device of u has every message up to upTo.
func (s *Server) Ack(id ChatID, u UserID, upTo Seq) error {
	c, err := s.chat(id)
	if err != nil {
		return err
	}
	return c.advance(u, Delivered, upTo)
}

// MarkRead says that u read every message up to upTo.
func (s *Server) MarkRead(id ChatID, u UserID, upTo Seq) error {
	c, err := s.chat(id)
	if err != nil {
		return err
	}
	return c.advance(u, Read, upTo)
}

// Ticks returns the ticks of the messages that u sent in chat id.
func (s *Server) Ticks(id ChatID, u UserID) (Ticks, error) {
	c, err := s.chat(id)
	if err != nil {
		return Ticks{}, err
	}
	return c.ticks(u)
}

// Status returns the ticks of message seq.
func (s *Server) Status(id ChatID, seq Seq) (Status, error) {
	c, err := s.chat(id)
	if err != nil {
		return 0, err
	}
	return c.status(seq)
}

// Typing tells the other members' online devices that u types now.
func (s *Server) Typing(id ChatID, u UserID) error {
	c, err := s.chat(id)
	if err != nil {
		return err
	}
	return c.typing(u)
}

// Presence reports whether u has a device online, and else when u was last seen.
func (s *Server) Presence(u UserID) (online bool, lastSeen time.Time) {
	return s.hub.presence(u)
}

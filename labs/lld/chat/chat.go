package chat

import (
	"slices"
	"sync"
	"time"
)

// Chat is the aggregate for one chat. One mutex guards the members,
// the log and the client IDs, so the order of Seqs is the order of the lock.
type Chat struct {
	mu      sync.Mutex
	id      ChatID
	kind    ChatKind
	members map[UserID]*Member
	log     []Message       // log[i].Seq == i+1; append only
	sent    map[sendKey]Seq // the Seq that each (sender, client ID) got
	hub     *Hub
}

type sendKey struct {
	from UserID
	id   ClientMsgID
}

// Member is one user in one chat, with their two cursors.
// Read <= Delivered <= the last Seq at all times.
type Member struct {
	User      UserID
	Admin     bool
	Joined    Seq // the first Seq that the member may see
	Delivered Seq // every message up to here is on at least one of their devices
	Read      Seq // they read every message up to here

	ticks Ticks // the last Ticks pushed to this member as a sender
}

// newChat makes a chat whose members see it from Seq 1.
func newChat(id ChatID, kind ChatKind, hub *Hub, users []UserID) *Chat {
	c := &Chat{
		id:      id,
		kind:    kind,
		members: make(map[UserID]*Member),
		sent:    make(map[sendKey]Seq),
		hub:     hub,
	}
	for _, u := range users {
		c.members[u] = &Member{User: u, Joined: 1}
	}
	return c
}

func (c *Chat) last() Seq {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.lastLocked()
}

func (c *Chat) lastLocked() Seq { return Seq(len(c.log)) }

// send stores a message and pushes it to every member's devices.
// It returns the members other than the sender with no device online.
func (c *Chat) send(from UserID, id ClientMsgID, text string, now time.Time) (Message, []UserID, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.members[from] == nil {
		return Message{}, nil, ErrNotMember
	}
	key := sendKey{from, id}
	if seq, ok := c.sent[key]; ok {
		return c.log[seq-1], nil, nil // Case 2: a retry gets the first message; nothing is pushed
	}
	// Case 1: a new message gets the next Seq and goes to every member.
	m := c.appendLocked(Message{From: from, ClientID: id, Kind: Text, Text: text, SentAt: now})
	c.sent[key] = m.Seq
	return m, c.pushLocked(m), nil
}

// appendLocked gives m the next Seq and adds it to the log.
func (c *Chat) appendLocked(m Message) Message {
	m.Chat = c.id
	m.Seq = c.lastLocked() + 1
	c.log = append(c.log, m)
	return m
}

// pushLocked sends m to every member's devices, the sender's devices too.
// It returns the members other than the sender with no device online.
func (c *Chat) pushLocked(m Message) (offline []UserID) {
	for u := range c.members {
		if !c.hub.push(u, m) && u != m.From {
			offline = append(offline, u)
		}
	}
	return offline
}

// sync returns up to limit messages after the Seq after that u may see.
func (c *Chat) sync(u UserID, after Seq, limit int) ([]Message, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	mem := c.members[u]
	if mem == nil {
		return nil, ErrNotMember
	}
	lo := max(after, mem.Joined-1)
	hi := min(lo+Seq(limit), c.lastLocked())
	if lo >= hi {
		return nil, nil
	}
	return slices.Clone(c.log[lo:hi]), nil // a copy: the caller cannot change the log
}

// advance moves the Delivered or Read cursor of u up to upTo. The move can
// change the ticks of the messages that it covers, so their senders get new
// Ticks. A Read also goes to the devices of u, so that they clear the badge.
func (c *Chat) advance(u UserID, st Status, upTo Seq) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	mem := c.members[u]
	switch {
	case mem == nil:
		return ErrNotMember
	case upTo > c.lastLocked():
		return ErrBadSeq
	}
	old := mem.Delivered
	if st == Read {
		old = mem.Read
	}
	if upTo <= old {
		return nil // an old or repeated receipt changes nothing
	}
	if st == Read {
		mem.Read = upTo
	}
	mem.Delivered = max(mem.Delivered, upTo) // a read message is a delivered message

	c.tellLocked(old, upTo)
	if st == Read {
		c.hub.push(u, Receipt{Chat: c.id, User: u, UpTo: upTo})
	}
	return nil
}

// ticksLocked computes the ticks of sender a: the lowest cursors over the
// other members. A member who joins starts with both cursors at the last Seq,
// so the member never holds back a message from before they joined.
func (c *Chat) ticksLocked(a UserID) Ticks {
	t := Ticks{Chat: c.id, Delivered: c.lastLocked(), Read: c.lastLocked()}
	for u, m := range c.members {
		if u != a {
			t.Delivered = min(t.Delivered, m.Delivered)
			t.Read = min(t.Read, m.Read)
		}
	}
	return t
}

// tellLocked pushes new Ticks to each member who sent a message in
// (from, to]. Only those messages can change their ticks.
func (c *Chat) tellLocked(from, to Seq) {
	senders := make(map[UserID]bool)
	for _, m := range c.log[from:to] {
		senders[m.From] = true
	}
	for u := range senders {
		mem := c.members[u]
		if mem == nil {
			continue // the sender left
		}
		if t := c.ticksLocked(u); t != mem.ticks {
			mem.ticks = t
			c.hub.push(u, t)
		}
	}
}

// ticks returns the current Ticks of u. A device calls it after it connects.
func (c *Chat) ticks(u UserID) (Ticks, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.members[u] == nil {
		return Ticks{}, ErrNotMember
	}
	return c.ticksLocked(u), nil
}

// status returns the ticks of message seq, as its sender sees them.
func (c *Chat) status(seq Seq) (Status, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if seq == 0 || seq > c.lastLocked() {
		return 0, ErrBadSeq
	}
	return c.ticksLocked(c.log[seq-1].From).Of(seq), nil
}

// typing pushes a Typing event to the devices of the other members.
// Nothing is stored.
func (c *Chat) typing(u UserID) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.members[u] == nil {
		return ErrNotMember
	}
	ev := Typing{Chat: c.id, User: u}
	for v := range c.members {
		if v != u {
			c.hub.push(v, ev)
		}
	}
	return nil
}

// addMember lets an admin add u. The Added message is the first message u sees.
func (c *Chat) addMember(by, u UserID, now time.Time) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if err := c.canChangeLocked(by, u); err != nil {
		return err
	}
	if c.members[u] != nil {
		return nil // already a member
	}
	last := c.lastLocked()
	c.members[u] = &Member{User: u, Joined: last + 1, Delivered: last, Read: last}
	c.pushLocked(c.appendLocked(Message{From: by, Kind: Added, Member: u, SentAt: now}))
	return nil
}

// removeMember lets an admin remove u, or lets u leave. The Removed message is
// the last message u gets from this chat.
func (c *Chat) removeMember(by, u UserID, now time.Time) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if err := c.canChangeLocked(by, u); err != nil {
		return err
	}
	if c.members[u] == nil {
		return ErrNotMember
	}
	c.pushLocked(c.appendLocked(Message{From: by, Kind: Removed, Member: u, SentAt: now}))
	read := c.members[u].Read
	delete(c.members, u)
	c.tellLocked(read, c.lastLocked()) // u no longer holds back these ticks
	return nil
}

// canChangeLocked allows a group admin to add or remove u, and allows u to leave.
func (c *Chat) canChangeLocked(by, u UserID) error {
	switch {
	case c.kind == Direct:
		return ErrDirect
	case c.members[by] == nil:
		return ErrNotMember
	case by != u && !c.members[by].Admin:
		return ErrNotAdmin
	}
	return nil
}

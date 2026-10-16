// Package chat is the in-process core of a chat application: chats
// with one order for every device, devices that sync after they reconnect,
// and receipts kept as cursors.
package chat

import (
	"errors"
	"time"
)

type (
	UserID      string
	DeviceID    string
	ChatID      string
	ClientMsgID string // made by the sending device; a retry sends the same ID
)

// Seq is the place of a message in its chat: 1, 2, 3, with no holes.
type Seq uint64

// ChatKind says who may change the members.
type ChatKind uint8

const (
	Direct ChatKind = iota // two fixed members
	Group                  // admins add and remove members
)

// MsgKind separates text from the records of membership changes.
type MsgKind uint8

const (
	Text    MsgKind = iota
	Added           // From added Member
	Removed         // From removed Member; Member left when From == Member
)

// Status is the ticks of one message as its sender sees them. The order
// matters: the status of a group message is the min over the other members.
type Status uint8

const (
	Sent      Status = iota // stored with a Seq: one grey tick
	Delivered               // on a device of every other member: two grey ticks
	Read                    // read by every other member: two blue ticks
)

func (s Status) String() string {
	switch s {
	case Sent:
		return "Sent"
	case Delivered:
		return "Delivered"
	case Read:
		return "Read"
	}
	return "Status(?)"
}

// Message is immutable once it has a Seq.
type Message struct {
	Chat     ChatID
	Seq      Seq
	From     UserID
	ClientID ClientMsgID // lets the sending device match its pending message
	Kind     MsgKind
	Text     string
	Member   UserID    // Added and Removed only: the user who joined or left
	SentAt   time.Time // server time; shown to users, never used for order
}

// Ticks gives the ticks of every message that the receiving user sent in
// Chat: two blue ticks up to Read, two grey ticks up to Delivered, and one
// grey tick after that. Only Chat computes it, from the cursors of the members.
type Ticks struct {
	Chat      ChatID
	Delivered Seq // every other member has each message up to here on a device
	Read      Seq // every other member read each message up to here
}

// Of returns the ticks of message seq, which the receiving user sent.
func (t Ticks) Of(seq Seq) Status {
	switch {
	case seq <= t.Read:
		return Read
	case seq <= t.Delivered:
		return Delivered
	}
	return Sent
}

// Receipt says that User read every message up to UpTo. The server pushes it
// to the devices of User, so that each one clears its unread badge.
type Receipt struct {
	Chat ChatID
	User UserID
	UpTo Seq
}

// Typing says that User types in Chat now. The server does not store it.
type Typing struct {
	Chat ChatID
	User UserID
}

// Event is called by Client, which switches on its type; implemented by
// Message, Ticks, Receipt and Typing. It is one item that the server pushes to a device.
type Event interface{ isEvent() }

func (Message) isEvent() {}
func (Ticks) isEvent()   {}
func (Receipt) isEvent() {}
func (Typing) isEvent()  {}

// Notifier is called by Server after the chat lock is released;
// implemented by an APNs or FCM adapter. It wakes a user with no device
// online. It must not block: a real adapter puts the job on a queue.
type Notifier interface {
	Notify(u UserID, m Message)
}

var (
	ErrNoChat    = errors.New("chat: no such chat")
	ErrNotMember = errors.New("chat: not a member")
	ErrNotAdmin  = errors.New("chat: only an admin can do this")
	ErrDirect    = errors.New("chat: a direct chat has fixed members")
	ErrBadSeq    = errors.New("chat: no message with this seq")
	ErrClosed    = errors.New("chat: the server closed the connection")
)

package chat

import "fmt"

// Client is the app on one device. It keeps a copy of each chat in
// Seq order with no gaps, and tells the server how far it got.
type Client struct {
	User   UserID
	Device DeviceID

	srv      *Server
	conn     *Conn
	last     map[ChatID]Seq // the highest Seq held; every lower visible Seq is held too
	msgs     map[ChatID][]Message
	ticks    map[ChatID]Ticks // the ticks of the messages that this user sent
	receipts []Receipt
	typing   []Typing
	sends    int // makes client message IDs
}

func NewClient(srv *Server, u UserID, d DeviceID) *Client {
	return &Client{
		User:   u,
		Device: d,
		srv:    srv,
		last:   make(map[ChatID]Seq),
		msgs:   make(map[ChatID][]Message),
		ticks:  make(map[ChatID]Ticks),
	}
}

// Connect opens a connection, then syncs each chat that has new messages
// and fetches its ticks. The order matters: see Server.Connect.
func (cl *Client) Connect() error {
	if cl.conn != nil {
		cl.srv.Disconnect(cl.conn)
	}
	cl.conn = cl.srv.Connect(cl.User, cl.Device)
	for id, last := range cl.srv.Chats(cl.User) {
		if last > cl.last[id] {
			if err := cl.sync(id); err != nil {
				return err
			}
		}
		t, err := cl.srv.Ticks(id, cl.User)
		if err != nil {
			return err
		}
		cl.setTicks(t)
	}
	return nil
}

// Status returns the ticks that this device shows on message seq, which this
// user sent. The device never computes ticks; it only stores the last Ticks.
func (cl *Client) Status(id ChatID, seq Seq) Status {
	return cl.ticks[id].Of(seq)
}

// setTicks keeps the higher of each cursor, so a late or repeated Ticks
// never moves a tick back.
func (cl *Client) setTicks(t Ticks) {
	old := cl.ticks[t.Chat]
	cl.ticks[t.Chat] = Ticks{Chat: t.Chat, Delivered: max(old.Delivered, t.Delivered), Read: max(old.Read, t.Read)}
}

// Disconnect closes the connection, as when the app goes to the background.
func (cl *Client) Disconnect() {
	if cl.conn != nil {
		cl.srv.Disconnect(cl.conn)
		cl.conn = nil
	}
}

// Send sends text with a new client message ID. The message comes back to
// this device through its queue, as to every other device.
func (cl *Client) Send(id ChatID, text string) (Message, error) {
	cl.sends++
	cid := ClientMsgID(fmt.Sprintf("%s/%d", cl.Device, cl.sends))
	return cl.srv.Send(id, cl.User, cid, text)
}

// MarkRead marks every message of the chat on this device as read.
func (cl *Client) MarkRead(id ChatID) error {
	return cl.srv.MarkRead(id, cl.User, cl.last[id])
}

// Drain handles each event in the queue and returns when the queue is empty.
// It returns ErrClosed when the server closed the connection.
func (cl *Client) Drain() error {
	if cl.conn == nil {
		return ErrClosed
	}
	for {
		select {
		case ev, ok := <-cl.conn.Events():
			if !ok {
				return ErrClosed
			}
			if err := cl.handle(ev); err != nil {
				return err
			}
		default:
			return nil
		}
	}
}

func (cl *Client) handle(ev Event) error {
	switch ev := ev.(type) {
	case Message:
		return cl.apply(ev)
	case Ticks:
		cl.setTicks(ev)
	case Receipt:
		cl.receipts = append(cl.receipts, ev)
	case Typing:
		cl.typing = append(cl.typing, ev)
	}
	return nil
}

// apply adds a pushed message to the device's copy of its chat.
func (cl *Client) apply(m Message) error {
	last := cl.last[m.Chat]
	switch {
	case m.Seq <= last: // Case 4: a duplicate; the device has it
		return nil
	case m.Seq > last+1: // Case 5: a gap; Sync returns the gap and m
		return cl.sync(m.Chat)
	}
	cl.add(m) // Case 3: the next message
	if m.Kind == Removed && m.Member == cl.User {
		return nil // this user left; there is nothing to acknowledge
	}
	return cl.srv.Ack(m.Chat, cl.User, m.Seq)
}

// sync fetches every message after the device's last Seq, a page at a time.
func (cl *Client) sync(id ChatID) error {
	for {
		page, err := cl.srv.Sync(id, cl.User, cl.last[id], PageSize)
		if err != nil {
			return err
		}
		for _, m := range page {
			cl.add(m)
		}
		if len(page) < PageSize {
			return cl.srv.Ack(id, cl.User, cl.last[id])
		}
	}
}

func (cl *Client) add(m Message) {
	cl.msgs[m.Chat] = append(cl.msgs[m.Chat], m)
	cl.last[m.Chat] = m.Seq
}

# Chat Application LLD

## 1. Interview Positioning

- Order: how do all devices agree on one order, and how does a device find a message that it does not have?
- Retry: the reply to a send is lost and the phone sends again. What stops a second copy?
- Ticks: what does the server store to show delivered and read, and which numbers belong to a member and which to one device?
- Reconnect: a phone comes back after an hour. In which order does it connect and sync?
- Slow device: one laptop no longer reads its socket. What happens to the next send in the group?
- Storage: which events go in the log, and which ones does the server forget?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a chat app. Users send messages in direct chats and in groups. A user can have the client open on several devices, and each client holds a connection. Every member must see the messages of a chat in the same order. A user who was offline must get every message when they come back, and a notifier wakes a user with no open client. Clients send receipts, and the sender sees ticks for sent, delivered and read. Members see when another member types, and whether a user is online or when they were last seen. A group admin adds and removes members.

The design is the chat core in one process: chats, connections, receipts and the rule on each device that keeps its copy in order. It leaves out accounts, contacts, media upload, end-to-end encryption, search and the storage engine. Many servers and many regions are an HLD topic.

![The components of the chat app](assets/chat-application-lld/00-components.svg)

A device calls `Server`, and each event comes back through its `Conn`. Layers 1 to 9 derive each box.

One example runs through the note. Alice, Bob and Carol share the group Trip, and its log holds Seq 1 to 5. Bob has a phone and a laptop:

![Group Trip: the log and the devices](assets/chat-application-lld/00-running-example.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Connect` / `Disconnect` | Open or close the connection of one device. | Yes |
| `Direct` | Return the one direct chat of two users. Make it on first use. | Yes |
| `CreateGroup` | Make a group. The user who makes it is its admin. | Yes |
| `AddMember` / `RemoveMember` | Change the members of a group. A message in the log records the change. | Yes |
| `Send` | Store a message with the next Seq. Push it to each device of each member. | Yes |
| `Ack` / `MarkRead` | Move the `Delivered` or `Read` cursor of a member. Push new ticks to the senders. | Yes |
| `Sync` | Return the messages after a Seq. | No |
| `Chats` | Return the last Seq of each chat of a user. | No |
| `Ticks` / `Status` | Return the ticks of a user's messages, or of one message. | No |
| `Typing` | Tell the other members that a user types. Store nothing. | No |
| `Presence` | Return online, or the time when the user was last seen. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Chat | A direct chat or a group. It owns the members, the log and the cursors. |
| Member | A user inside one chat. |
| Seq | The place of a message in its chat: 1, 2, 3, with no holes. |
| Log | The messages of one chat in Seq order. The chat only appends to it. |
| Cursor | A Seq that means "every message up to here". Each member has two: `Delivered` and `Read`. |
| Ticks | The status that the sender sees: `Sent` (one grey tick), `Delivered` (two grey ticks) or `Read` (two blue ticks). The chat computes them and pushes them to the sender. |
| Device | One phone or computer of a user, named by a `DeviceID`. A user can have several. |
| Client | The app on one device. It holds one connection. |
| Connection | The live link of one device to the server. It has a queue of events. |
| Push | The server puts an event in the queue of a connection. A push never waits. |
| Receipt | A report from a device that a member has every message up to a Seq: delivered (`Ack`) or read (`MarkRead`). The server passes a read receipt on to the reader's other devices. |
| Typing event | A `Typing` value: it says that a member types now. The server does not store it. |
| Last Seq | The highest Seq that a device holds for a chat. The device also holds every lower Seq. |
| Gap | A pushed message whose Seq is more than the last Seq + 1. |
| Sync | A device asks the server for every message after its last Seq. |
| Client message ID | An ID that a device makes for a new message. The device sends the same ID on each retry. |
| Presence | Online while the user has a connection. Else, the time when the last connection closed ("last seen"). |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| One device per user, or several? | Several. A member has one shared cursor, and each device keeps its own last Seq so that it can sync what it missed. Layer 5. |
| Must every member see the same order? | Yes, inside one chat. The order across chats is not defined. Layer 1. |
| Exactly-once delivery? | No. The network can deliver one send or one push more than once. The design shows each message once on each device instead. Layers 2 and 6. |
| Does the server keep messages after delivery? | Yes. The log is the source of truth, so a device that was offline syncs from it. |
| How large is a group? | A few hundred members. Each send pushes to each member. A channel with 100,000 members needs another fan-out; see Extension Points. |
| Read receipts and typing? | Yes. A receipt moves a stored cursor. A typing event is never stored. Layers 3 and 9. |
| Can a new member read old messages? | No. A member sees messages from the Seq of the message that added them. Layer 8. |
| Which transport? | WebSocket. The core puts events into a `Conn` queue and knows nothing about sockets. A WebSocket adapter reads the queue and writes each event to the device. |

**Assumptions:** one process with the log in memory; WebSocket; text messages, where a photo is a URL in the text; groups up to a few hundred members. The examples use the group Trip from What Are We Designing?

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| One order | Bob sends "On my way" and Alice sends "See you" at the same moment. | They get Seq 6 and 7. Every device shows them in that order. |
| Safe retry | Alice's phone gets no reply and sends "Gate 4" again with the same client message ID. | The server returns the first message. No member sees two copies. |
| Offline delivery | Carol is offline when Alice sends Seq 5. | Carol gets a notification. When she reconnects, her phone syncs Seq 5. |
| Ticks | Seq 5 is on Bob's phone, but not on a device of Carol. | Alice sees one grey tick on Seq 5. After Carol syncs, Alice sees two grey ticks. |
| Several devices | Bob reads the chat on his phone. His laptop is open. | Bob's shared `Read` cursor advances. The server pushes it to Bob's laptop, so the laptop clears its unread badge. |
| Slow device | Bob's laptop no longer reads its queue. | The server closes that connection. The laptop syncs when it reconnects. No other device waits. |
| New member | Alice adds Dave at Seq 6. | Dave sees Seq 6 and later. The ticks of older messages do not wait for Dave. |
| Removed member | Alice removes Carol. | Carol gets the message that records the removal, then nothing more from Trip. |
| Typing | Bob types. | The online devices of Alice and Carol show "Bob is typing". The log does not change. |
| Presence | Carol closes the app on her last device. | Other users see Carol offline, last seen at that time. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: One Order

**Requirement:** Alice sends "Land at 9", and Bob replies "Which airport?". Every device in Trip must show the two messages in one order, the question first.

**First attempt: sort by the sender's clock.** Each message carries the time on the sender's phone, and every device sorts by (time, sender).

```text
Alice's clock is 2 s fast.

sent at    message                   stamp
10:00:00   Alice: "Land at 9"        10:00:02
10:00:01   Bob:   "Which airport?"   10:00:01

every device shows:
           Bob:   "Which airport?"
           Alice: "Land at 9"
```

**Fails because:** the reply shows above its question, which breaks One order. The key is the same on every device, so the devices agree with each other, but on the wrong order. Two more failures need no trace. A message that arrives late moves messages that the screen already shows. A device cannot tell whether a message between two stamps exists, which breaks Offline delivery. A server timestamp removes the clock error, but a device still cannot find a gap.

Bob sees "Land at 9" only after the server stored it, so with a number from the server his reply comes later.

**Invariant (safety):** the messages of a chat have Seq 1, 2, 3 with no holes and no repeats, and a message never changes after it gets a Seq. This assumes that one process owns each chat and its lock.

**Smallest change:** a `Seq` field in `Message`, an append-only `log` in `Chat`, and the mutex `Chat.mu`. The chat sets the Seq while it holds the mutex:

```go
// appendLocked gives m the next Seq and adds it to the log. The caller holds c.mu.
func (c *Chat) appendLocked(m Message) Message {
	m.Chat = c.id
	m.Seq = c.lastLocked() + 1 // lastLocked is len(c.log)
	c.log = append(c.log, m)
	return m
}
```

Two sends at the same moment have no correct order: the network can delay either one, so the order in which they reach the lock is chance. The Seq picks one order, and every device shows it.

> [!IMPORTANT]
> **P1. One owner gives each item the next number in its stream.** Holds when one process owns the stream, and readers need one order only inside a stream.

## 7. Layer 2: Safe Retry

**Requirement:** Alice's phone sends "Gate 4". The server stores it as Seq 6, but the reply is lost. After 5 seconds the phone sends it again.

**First attempt: the server makes every message ID, and the phone retries.**

```text
Alice's phone   send "Gate 4"
server          store Seq 6, reply
network         lose the reply
Alice's phone   no reply in 5 s: send "Gate 4" again
server          store Seq 7
```

**Fails because:** every device shows "Gate 4" two times, which breaks Safe retry. A lost reply and a lost request look the same to the phone, so the phone must retry. An ID that the server makes cannot link the two sends. Only an ID that exists before the first try can do that.

**Invariant (safety):** one (sender, client message ID) pair has at most one Seq. This assumes that the device sends the same ID on each retry, and that the server keeps each pair longer than the longest retry.

**Smallest change:** a `ClientMsgID` that the device makes, the key `sendKey`, and the map `Chat.sent` from each key to its Seq:

```go
// Chat.send, under c.mu:
key := sendKey{from, id}
if seq, ok := c.sent[key]; ok {
	return c.log[seq-1], nil, nil // a retry gets the first message; nothing is pushed
}
m := c.appendLocked(Message{From: from, ClientID: id, Kind: Text, Text: text, SentAt: now})
c.sent[key] = m.Seq
return m, c.pushLocked(m), nil // the members with no open device go to the Notifier
```

> [!IMPORTANT]
> **P2. The client names each request, so a retry applies once.** Holds when the client keeps the name until it gets a reply, and the server keeps each name longer than the longest retry.

## 8. Layer 3: Delivered and Read Cursors

**Requirement:** for each member of Trip, the server must know which messages are on one of their devices, and which ones they read.

**First attempt: a flag for each message and member.** The server keeps `read[seq][member]` and `delivered[seq][member]`.

```text
action                        flags written
Bob reads up to Seq 50        50
a send to 200 members         200
```

**Fails because:** the cost grows with the messages, though the answers are correct. One receipt costs one write for each message, and one send costs one flag for each member.

Messages reach a device in Seq order with no holes (Layer 6 keeps this), and the member reads them in that order. So one number says "every message up to here". Each member has two of these numbers, the cursors `Delivered` and `Read`.

**Invariant (safety):** `Read <= Delivered <= last Seq` for each member, and a cursor never moves back. This assumes that each device holds a prefix of the log.

**Smallest change:** the entity `Member` with `Delivered` and `Read`, and the method `Chat.advance`. Its core, under `Chat.mu`:

```go
// Teaching version: Layer 5 replaces this.
if upTo > c.lastLocked() {
	return ErrBadSeq // a cursor never passes the end of the log
}
if st == Read {
	mem.Read = max(mem.Read, upTo)
}
mem.Delivered = max(mem.Delivered, upTo) // a read message is a delivered message
```

### Your turn

Carol's Delivered is 4. Her web client sends `MarkRead 5` with no `Ack` first. What are her two cursors after the call?

<details><summary>Answer</summary>Read 5 and Delivered 5. A read message is also a delivered message, so one MarkRead moves both cursors.</details>

> [!IMPORTANT]
> **P3. One number "every item up to N" replaces a flag for each item.** Holds when items reach the reader in order with no holes, and the reader takes them in that order.

## 9. Layer 4: Ticks for the Sender

**Requirement:** Alice sees two grey ticks on her message when every other member has it on a device. She sees two blue ticks when every other member read it.

**First attempt: send each receipt to every member, and let each phone compute the ticks.**

```text
group of 200, one message that all members read
receipts    200
pushes      200 receipts x 200 members = 40,000
```

**Fails because:** it makes Ticks expensive and fragile. Each phone must hold the member list and every member's cursors, and a phone that was offline lacks the receipts that it missed.

**Invariant (safety):** the `Ticks` of a sender are the lowest `Delivered` and the lowest `Read` over the other members. **Liveness:** when a cursor move raises them, each open device of the sender gets the new `Ticks`, while it stays connected. A device that was offline calls `Ticks` after it connects.

**Smallest change:** the value `Ticks`, `Chat.ticksLocked`, and `Chat.tellLocked`, which `advance` calls after a cursor move. `Member.ticks` holds the last `Ticks` pushed, so an equal value is not pushed again:

```go
// ticksLocked computes the ticks of sender a: the lowest cursors over the other members.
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
```

`Ticks` says "up to Seq N", not one Seq. So a device that misses one `Ticks` gets the full state from the next one.

### Your turn

Bob is at Delivered 5, Read 3, and Carol is at Delivered 4, Read 4. Alice sent Seq 1, 3 and 5. What ticks does each of her messages show?

<details><summary>Answer</summary>Alice's Delivered is min(5, 4) = 4, and her Read is min(3, 4) = 3. Seq 1 and Seq 3 are at or below 3, so they show two blue ticks. Seq 5 is above 4, so it shows one grey tick until Carol's phone sends Ack 5.</details>

> [!IMPORTANT]
> **P4. Compute a value where all of its inputs are, and push only the result.** Holds when the result is smaller than its inputs, and the receivers only read it.

## 10. Layer 5: Several Devices

**Requirement:** Bob's phone has Seq 1 to 5. His laptop sent Ack 2 and went to sleep. Then Bob reads Trip on his phone.

**First attempt: one pair of cursors for each device.** Alice's ticks use the lowest cursor over every device of the other members.

```text
device         Delivered   Read   state
Bob's phone    5           5      Bob read Seq 3 to 5 here
Bob's laptop   2           2      asleep for a week
```

**Fails because:** Alice's Seq 3 to 5 keep one grey tick for a week, though Bob read them on his phone. That breaks Ticks: Alice asks "did Bob get it?", and one device answers that. The laptop still needs its own number to sync, so the design keeps that number on the device.

![Group Trip: what the server stores, what each device holds](assets/chat-application-lld/01-trip-log-and-cursors.svg)

So the design keeps the numbers in three places:

| Number | Kept by | One for each | Moved by |
|---|---|---|---|
| `Delivered`, `Read` | the server, in `Member` | member in a chat | an `Ack` or `MarkRead` from any device of the member |
| `last` Seq | each device, in `Client` | device in a chat | the device, when it adds a message |
| `Ticks` | the sender's devices | sender in a chat | the server, which pushes it |

**Invariant (safety):** a member cursor is the highest report from any of the member's devices. A device's last Seq is the highest Seq that it holds, and it holds every lower Seq from `Joined`. This assumes Layer 6.

**Smallest change:** the map `Client.last`, and the event `Receipt`. `advance` now ignores an old receipt, calls `tellLocked` (Layer 4), and pushes a `Receipt` to the devices of the reader. This replaces the Layer 3 version:

```go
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
mem.Delivered = max(mem.Delivered, upTo)
c.tellLocked(old, upTo)
if st == Read {
	c.hub.push(u, Receipt{Chat: c.id, User: u, UpTo: upTo}) // the reader's other devices clear the badge
}
```

> [!IMPORTANT]
> **P5. Keep each number at the scope of the question that it answers.** Holds when each question has one scope: "did Bob get it?" is about a member, and "what does this laptop hold?" is about a device.

## 11. Layer 6: Offline and Back

**Requirement:** Carol goes offline at Seq 4. Alice sends Seq 5. Carol's phone must show Seq 5 once when it comes back, and every later message too.

**First attempt: sync first, then connect.**

```text
Carol's phone   Sync(after 4)   gets Seq 5
Alice           sends Seq 6     no connection: no push
Carol's phone   Connect         pushes start here
```

**Fails because:** Seq 6 comes by neither path, which breaks Offline delivery. It shows only when a later message reveals the gap, and in a quiet chat none comes. With connect first, each message comes by push, by sync, or by both.

"By both" means that a device gets copies. The network can also deliver a push two times. So each device runs one rule on each pushed message: drop a Seq at or below its last Seq, add the next Seq, and sync on a gap.

**Invariant (safety):** a device's copy of a chat is a prefix of the log, with no holes and no copies. **Liveness:** each message reaches each device of each member, while the log keeps the messages and the device reconnects.

**Smallest change:** `Client.apply`, `Client.sync`, and the order inside `Client.Connect`:

```go
// apply adds a pushed message to the device's copy of its chat.
func (cl *Client) apply(m Message) error {
	last := cl.last[m.Chat]
	switch {
	case m.Seq <= last: // a copy: the device has it
		return nil
	case m.Seq > last+1: // a gap: Sync returns the gap and m
		return cl.sync(m.Chat)
	}
	cl.add(m) // the next message
	if m.Kind == Removed && m.Member == cl.User {
		return nil // this user left; there is nothing to acknowledge
	}
	return cl.srv.Ack(m.Chat, cl.User, m.Seq)
}

// Connect opens a connection first, then syncs each chat with new messages.
// The lab version also closes an old connection and fetches Ticks (Layer 4).
func (cl *Client) Connect() error {
	cl.conn = cl.srv.Connect(cl.User, cl.Device) // pushes reach this device from now on
	for id, last := range cl.srv.Chats(cl.User) {
		if last > cl.last[id] {
			if err := cl.sync(id); err != nil {
				return err
			}
		}
	}
	return nil
}
```

`Client.sync` asks for pages of 100 (`PageSize`) until a page is short, then sends one `Ack` for its new last Seq. The drop is safe because a message never changes after it gets a Seq (Layer 1), so the copy that the device drops is equal to the one it holds.

### Your turn

Bob's laptop wakes with last Seq 2 and connects. Alice sends Seq 6, and the push goes into the laptop's queue. Then `Sync(after 2)` returns Seq 3 to 6. Then the queue gives the laptop Seq 6, and later Seq 7. What does `apply` do with each push?

<details><summary>Answer</summary>After the sync, last is 6. The push of Seq 6 is at or below 6, so the laptop drops it. Seq 7 is 6 + 1, so the laptop adds it, sets last to 7 and sends Ack 7. The laptop shows Seq 6 one time.</details>

> [!IMPORTANT]
> **P6. Accept copies on the way, and drop them on arrival by sequence number.** Holds when each item has a number that never changes, a copy is equal to the original, and the receiver can fetch a gap.

## 12. Layer 7: A Slow Device

**Requirement:** Bob's laptop is on a bad network and no longer reads its socket. Alice and Carol must still send without delay.

**First attempt: write to each socket inside `Send`, under the chat lock.**

```text
Send(Seq 6), chat lock held
  Alice's phone   write: 2 ms
  Bob's phone     write: 3 ms
  Bob's laptop    write: buffer full, waits 30 s
Send(Seq 7)       Carol waits 30 s for the lock
```

**Fails because:** the slowest device sets the latency of every sender in the group, which breaks Slow device.

Each connection gets a queue of 64 events (`QueueSize`), and one goroutine per connection writes the queue to the socket. The chat only puts the event in the queue.

When the laptop's queue is full, `push` has three choices. A wait holds the chat lock again. A dropped event leaves a gap that the laptop finds only at the next message, hours later in a quiet chat. A closed connection makes the laptop reconnect and sync, the path from Layer 6, so `push` closes it.

**Invariant (safety):** no goroutine waits for a device while it holds `Chat.mu`. **Liveness:** a device that falls behind loses its connection and syncs, while the transport ends a blocked write and the device reconnects.

**Smallest change:** the entity `Conn` with a buffered queue, `Conn.push`, and `Server.Serve`, which the transport adapter runs in one goroutine per connection:

```go
// push puts ev in the queue and never waits. A full queue closes the connection.
func (c *Conn) push(ev Event) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.closed {
		return
	}
	select {
	case c.queue <- ev:
	default:
		c.closeLocked() // the device reconnects and syncs
	}
}

// Serve writes the events of c with write until the queue closes or write fails.
func (s *Server) Serve(c *Conn, write func(Event) error) {
	defer s.Disconnect(c)
	for ev := range c.Events() {
		if err := write(ev); err != nil {
			return
		}
	}
}
```

A closed queue does not stop a write that is in progress. `Serve` checks the queue only between two writes:

```text
Serve(laptop)   write(Seq 6) blocks: the socket buffer is full
chat            Seq 7 to 70 fill the queue; push closes it
Serve           still inside write(Seq 6)
Hub             still lists the laptop: Bob gets no notification
```

The lab test `TestServeStopsWhenTheQueueCloses` releases the blocked write by hand. It shows that `Serve` ends after the write returns, not that a blocked write returns. So the transport adapter must give each write a deadline, or cancel the write when the queue closes. A sketch of the WebSocket adapter, which is not in the lab:

```go
go srv.Serve(conn, func(ev Event) error {
	ws.SetWriteDeadline(time.Now().Add(WriteTimeout)) // a device that does not read fails the write
	return ws.WriteJSON(frame(ev))
})
```

The `Notifier` call to APNs or FCM is slow too. So `Chat.send` returns the members with no open device, and `Server.Send` calls `Notify` for each of them after the unlock.

> [!IMPORTANT]
> **P7. Never wait for a consumer while you hold a lock that other producers need.** Holds when the consumer can recover without the lost events, here by `Sync` from the log, and the transport can end a blocked write.

## 13. Layer 8: Members Join and Leave

**Requirement:** Alice adds Dave at Seq 6. Dave sees Seq 6 and later, and the ticks of older messages do not wait for him. Later Alice removes Carol, and Carol gets nothing more from Trip.

**First attempt: a new member starts with Delivered 0 and Read 0.**

```text
step            result
Dave joins      Delivered 0, Read 0
Alice's ticks   min(5, 4, 0) = 0: Seq 1 and 3 fall to one grey tick
Dave syncs      Sync(after 0) returns Seq 1 to 6
```

**Fails because:** old ticks fall back, which breaks Ticks, and Dave gets messages from before he joined, which breaks New member. A removed member has the same problem in reverse: if Carol stays in the minimum, she holds back Alice's ticks with no end.

**Invariant (safety):** a member's cursors start at `Joined - 1`, `Sync` never returns a Seq below `Joined`, and a member who leaves no longer counts in any minimum.

**Smallest change:** the field `Member.Joined`, the kinds `Added` and `Removed` of `MsgKind`, which record each change in the log, and a lower bound in `Chat.sync`. `addMember` sets `Joined` to the Seq of the `Added` message, and `removeMember` calls `tellLocked` after it deletes the member:

```go
// addMember: the new member starts just below the Added message.
last := c.lastLocked()
c.members[u] = &Member{User: u, Joined: last + 1, Delivered: last, Read: last}
c.pushLocked(c.appendLocked(Message{From: by, Kind: Added, Member: u, SentAt: now}))

// sync: a member never gets a Seq below Joined.
lo := max(after, mem.Joined-1)
```

Dave's first push is Seq 6 and his last Seq is 0, so `apply` sees a gap and syncs. `Sync` starts at `Joined - 1 = 5` and returns Seq 6 only. Carol gets the `Removed` message last, because the chat pushes it before it deletes her.

> [!IMPORTANT]
> **P8. Record each membership change as an item in the same stream.** Holds when readers must know which items each member may see, and the stream already has one order.

## 14. Layer 9: Typing and Presence

**Requirement:** members see "Bob is typing" and "Carol, last seen 10:42".

**First attempt: store each typing event in the log, as a message with a Seq.**

```text
Bob types for 1 minute   30 typing events: Seq 6 to 35
Carol reconnects         syncs 30 old typing events
offline members          the Notifier wakes them 30 times
```

**Fails because:** the log changes, which breaks Typing. A typing event has no use after a few seconds, so the server pushes it to the devices that are online now and forgets it.

**Invariant (safety):** the log holds only messages and membership records. Typing events and presence never enter it.

**Smallest change:** the event `Typing`, the method `Chat.typing`, and the map `Hub.lastSeen`. `Hub.remove` sets last seen when the last connection of a user closes. Presence is online while one connection is open:

```go
// typing pushes a Typing event to the devices of the other members. Nothing is stored.
ev := Typing{Chat: c.id, User: u}
for v := range c.members {
	if v != u {
		c.hub.push(v, ev)
	}
}
```

> [!IMPORTANT]
> **P9. Store only what a reader needs later. Push the rest and forget it.** Holds when a late copy has no use, such as "Bob is typing" one minute later.

## 15. How We Derive the Entities

**Nouns:** chat, message, direct chat, group, client, connection, member, notifier, receipt, sender, ticks, typing, last seen, admin; from the requirements: seq, server, hub, event, send key, device ID, user ID.

| Noun | Becomes | Reason |
|---|---|---|
| Chat | Entity → `Chat` | Layer 1: `Send` needs one owner of the Seq, the log, the members and the cursors under one lock. Without it, two sends can get the same Seq. |
| Message | Event → `Message` | Layer 1: an immutable record that a member said something. Without its `Seq`, a device cannot drop a copy (Layer 6). |
| Seq | Value Object → `Seq` | Layer 1: the place of a message in its chat. Without it, a device cannot find a gap. |
| Member | Entity → `Member` | Layer 3: `Ack` and `MarkRead` move its two cursors. Without it, ticks need a flag for each message. |
| Server | Entity → `Server` | One process serves every client. Without it, the transport adapter must find each chat and call the `Notifier` itself. |
| Hub | Entity → `Hub` | Layer 6: from "whether a user is online". `Send` asks it which devices to push to. Without it, no push and no presence. |
| Connection | Entity → `Conn` | Layer 7: the queue of one device. Without it, `Send` writes to sockets under the lock. |
| Client | Entity → `Client` | Layer 6: the app on one device. It runs `apply`. Without it, nothing keeps the copy of a device in order. |
| Event | Interface → `Event` | Layer 7: a port for the four kinds that a queue carries. `Message`, `Ticks`, `Receipt` and `Typing` implement it. |
| Receipt | Event → `Receipt` | Layer 5: `MarkRead` pushes it to the reader's other devices. Without it, Bob's laptop keeps its badge. |
| Ticks | Derived → `Ticks` | Layer 4: computed from the cursors and pushed to the sender. Without it, each phone needs every member's cursor. |
| Notifier | Interface → `Notifier` | Layer 6: a port to APNs or FCM. Without it, a user with no open client never learns of a message. |
| Typing | Event → `Typing` | Layer 9: says that a member types now. It is pushed and never stored. |
| Send key | Value Object → `sendKey` | Layer 2: the sender and the client message ID. Without it, a retry stores a second message. |
| Direct chat | Attribute → `Chat.kind` | The kind `Direct`: two fixed members and no admins. It needs no behavior of its own. |
| Group | Attribute → `Chat.kind` | The kind `Group`: admins can change the members. |
| Device ID | Value Object → `DeviceID` | Layer 5: names one device of a user. A new connection with the same `DeviceID` replaces the old one. |
| User ID | Value Object → `UserID` | A user is an ID in this core. Profiles and contacts live in another service. |
| Sender | Attribute → `Message.From` | A role in one message. It has no lifecycle. |
| Last seen | Attribute → `Hub.lastSeen` | Layer 9: set when the last connection of a user closes. |
| Admin | Attribute → `Member.Admin` | Layer 8: a flag. Only an admin adds or removes another member. |

> [!NOTE]
> In [Splitwise](splitwise-expense-sharing-lld.md), `Group` is the entity because that note keeps every expense inside a group. Here a direct chat and a group need the same members, log and cursors under one lock. So the entity is `Chat`, and a group is only a value of its `kind` field.

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Server    send each call to its chat; notify offline users after the lock
Chat      give each message the next Seq; own the log, the members and the cursors
Member    hold the admin flag, the Joined Seq and the two cursors of one user
Hub       map each user to the connections of their devices; record last seen
Conn      queue events for one client; close when the client falls behind
Client    keep each chat in Seq order on one device; sync on a gap
Message   record one message and its Seq; never change
Ticks     tell a sender the ticks of their messages: Delivered and Read up to a Seq
Receipt   tell the devices of a reader how far the reader read
Typing    say that a member types now
Event     carry one item from the server to a client
Notifier  wake a user who has no connection
sendKey   name one send by its sender and client message ID, so a retry finds the first Seq
Seq       order the messages of one chat
Status    give the ticks of one message: Sent, Delivered or Read
UserID    name one user; profiles live in another service
DeviceID  name one device of a user
```

## 16. Core Types

The full code, with a test for each example in this note, is in [labs/lld/chat](../../labs/lld/chat/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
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

// Status is the ticks of one message as its sender sees them. The order matters.
type Status uint8
const (
	Sent      Status = iota // stored with a Seq: one grey tick
	Delivered               // on a device of every other member: two grey ticks
	Read                    // read by every other member: two blue ticks
)
```

### Value Types

```go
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

// Ticks gives the ticks of every message that the receiving user sent in Chat.
// Only Chat computes it, from the cursors of the members.
type Ticks struct {
	Chat      ChatID
	Delivered Seq // every other member has each message up to here on a device
	Read      Seq // every other member read each message up to here
} // Of(seq) returns Read at or below Read, Delivered at or below Delivered, else Sent.

// Receipt says that User read every message up to UpTo. Each device of User clears its badge.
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
```

### Interfaces

```go
// Event is called by Client, which switches on its type; implemented by
// Message, Ticks, Receipt and Typing. The unexported method closes the set.
type Event interface{ isEvent() }

func (Message) isEvent() {}
func (Ticks) isEvent()   {}
func (Receipt) isEvent() {}
func (Typing) isEvent()  {}

// Notifier is called by Server after the chat lock is released; implemented by
// an APNs or FCM adapter. It must not block: a real adapter queues the job.
type Notifier interface {
	Notify(u UserID, m Message)
}
```

### Entities

```go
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

// Chat is the aggregate for one chat. One mutex guards the members, the log and the client IDs.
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

// Hub maps each user to the open connections of their devices.
type Hub struct {
	mu       sync.RWMutex
	conns    map[UserID]map[DeviceID]*Conn
	lastSeen map[UserID]time.Time
	now      func() time.Time
}

// Conn is the connection of one device. One socket goroutine reads its queue.
type Conn struct {
	User   UserID
	Device DeviceID

	mu     sync.Mutex // guards closed and each send on queue
	closed bool
	queue  chan Event
}

// Client is the app on one device. It keeps a copy of each chat in Seq order.
type Client struct {
	User   UserID
	Device DeviceID

	srv      *Server
	conn     *Conn
	last     map[ChatID]Seq // the highest Seq held; every lower visible Seq is held too
	msgs     map[ChatID][]Message
	ticks    map[ChatID]Ticks // the ticks of the messages that this user sent
}
```

## 17. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Event {
        <<interface>>
        -isEvent() void
    }
    class Notifier {
        <<interface>>
        +Notify(u UserID, m Message) void
    }
    %% ── Concrete classes ──
    class Server {
        -chats map of ChatID to Chat
        -hub *Hub
        -notify Notifier
        +Connect(u UserID, d DeviceID) *Conn
        +Disconnect(c *Conn) void
        +Serve(c *Conn, write func) void
        +Direct(a UserID, b UserID) ChatID
        +CreateGroup(admin UserID, members UserID...) ChatID
        +AddMember(id ChatID, by UserID, u UserID) error
        +RemoveMember(id ChatID, by UserID, u UserID) error
        +Send(id ChatID, from UserID, cid ClientMsgID, text string) (Message, error)
        +Sync(id ChatID, u UserID, after Seq, limit int) ([]Message, error)
        +Chats(u UserID) map of ChatID to Seq
        +Ack(id ChatID, u UserID, upTo Seq) error
        +MarkRead(id ChatID, u UserID, upTo Seq) error
        +Ticks(id ChatID, u UserID) (Ticks, error)
        +Status(id ChatID, seq Seq) (Status, error)
        +Typing(id ChatID, u UserID) error
        +Presence(u UserID) (bool, time.Time)
    }
    class Chat {
        -mu sync.Mutex
        -id ChatID
        -kind ChatKind
        -members map of UserID to Member
        -log []Message
        -sent map of sendKey to Seq
        -hub *Hub
        -send(from UserID, id ClientMsgID, text string, now time.Time) (Message, []UserID, error)
        -sync(u UserID, after Seq, limit int) ([]Message, error)
        -advance(u UserID, st Status, upTo Seq) error
        -ticksLocked(a UserID) Ticks
        -tellLocked(from Seq, to Seq) void
        -status(seq Seq) (Status, error)
        -typing(u UserID) error
        -addMember(by UserID, u UserID, now time.Time) error
        -removeMember(by UserID, u UserID, now time.Time) error
    }
    class Member {
        +User UserID
        +Admin bool
        +Joined Seq
        +Delivered Seq
        +Read Seq
        -ticks Ticks
    }
    class Hub {
        -mu sync.RWMutex
        -conns map of UserID to map of DeviceID to Conn
        -lastSeen map of UserID to time.Time
        -add(c *Conn) void
        -remove(c *Conn) void
        -push(u UserID, ev Event) bool
        -presence(u UserID) (bool, time.Time)
    }
    class Conn {
        +User UserID
        +Device DeviceID
        -mu sync.Mutex
        -closed bool
        -queue chan~Event~
        +Events() chan~Event~
        -push(ev Event) void
        -close() void
    }
    class Client {
        +User UserID
        +Device DeviceID
        -srv *Server
        -conn *Conn
        -last map of ChatID to Seq
        -msgs map of ChatID to []Message
        -ticks map of ChatID to Ticks
        +Connect() error
        +Disconnect() void
        +Send(id ChatID, text string) (Message, error)
        +MarkRead(id ChatID) error
        +Drain() error
        +Status(id ChatID, seq Seq) Status
        -apply(m Message) error
        -sync(id ChatID) error
    }
    %% ── Value types ──
    class Message {
        +Chat ChatID
        +Seq Seq
        +From UserID
        +ClientID ClientMsgID
        +Kind MsgKind
        +Text string
        +Member UserID
        +SentAt time.Time
    }
    class Ticks {
        +Chat ChatID
        +Delivered Seq
        +Read Seq
        +Of(seq Seq) Status
    }
    class Receipt {
        +Chat ChatID
        +User UserID
        +UpTo Seq
    }
    class Typing {
        +Chat ChatID
        +User UserID
    }
    class sendKey {
        -from UserID
        -id ClientMsgID
    }
    %% ── Realizations ──
    Message ..|> Event
    Ticks ..|> Event
    Receipt ..|> Event
    Typing ..|> Event
    %% ── Aggregations and compositions ──
    Server "1" *-- "1" Hub
    Server "1" *-- "*" Chat
    Server o-- "1" Notifier
    Chat "1" *-- "*" Member
    Chat "1" *-- "*" Message : log
    Chat o-- "1" Hub
    Hub o-- "*" Conn
    %% ── Associations ──
    Client --> "1" Server
    Client --> "0..1" Conn
    %% ── Dependencies ──
    Conn ..> Event : queues
    Client ..> Event : handles
    Chat ..> Ticks : pushes
    Chat ..> Receipt : pushes
    Chat ..> Typing : pushes
    Chat ..> sendKey : keys of sent
```

## 18. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Mediator | `Server`, `Chat`, `Client` | Each `Client` holds only `Server`, and no client refers to another. `Chat` sends each message to the devices of each member, so a new member changes one map. |
| Observer | `Hub`, `Conn` | `Hub.add` and `Hub.remove` subscribe and unsubscribe a connection, and `Hub.push` sends one event to each connection of a user. The hazard is a slow subscriber; a full queue closes it (Layer 7). |
| Aggregate | `Chat`, `Member` | The Seq, the log, the members and the cursors change together under one lock. Without one owner, two sends could get the same Seq. |
| Facade | `Server` | One entry point holds the chats, the `Hub`, the `Notifier` and the clock. The transport adapter calls only `Server`. |

### SOLID in This Design

**Single Responsibility:** `Chat` changes when the rules of one chat change: order, members or cursors. `Hub` changes with the rules for connections. `Conn` changes with the queue policy. `Client` changes with the rule that places a pushed message. `Server` changes when the API changes.

**Open/Closed:** a new push provider is a new type that implements `Notifier` and goes into `NewServer`; no current type changes. A new transport, such as Server-Sent Events, is a new adapter that calls `Serve` with its own write function; `Chat`, `Hub` and `Conn` do not change.

**Liskov Substitution:** every `Notifier` must return fast. It must also accept notifications out of Seq order and more than once for one user. Every `Event` must be immutable, because one value goes into several queues.

**Interface Segregation:** `Notifier` has one method. If badge counts and email digests join it, split it. `Client` uses five methods of `Server`: `Connect`, `Chats`, `Sync`, `Ack` and `MarkRead`. An interface with these five lets a device test run without a server.

**Dependency Inversion:** `NewServer` receives the `Notifier` and the clock. Each `Chat` receives the `Hub` from the `Server`. No business method constructs its own dependency.

## 19. State Machine: Message Ticks

The device decides `Pending` and `Failed` alone, before the server has the message. `Chat` decides `Delivered` and `Read` from the cursors (Layer 4).

![State machine: ticks of message Seq 5](assets/chat-application-lld/02-message-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | Send tapped | | Pending | make a client message ID; show a clock icon |
| Pending | `Send` returns the Seq, or the own push arrives | | Sent | one grey tick |
| Pending | no reply | after the last try | Failed | show a retry button |
| Failed | retry tapped | | Pending | send again with the same client message ID |
| Sent | `Ticks` | Seq ≤ `Ticks.Delivered` | Delivered | two grey ticks |
| Sent | `Ticks` | Seq ≤ `Ticks.Read` | Read | two blue ticks |
| Delivered | `Ticks` | Seq ≤ `Ticks.Read` | Read | two blue ticks |

While a message is `Pending`, the device sends it again with the same client message ID after each timeout (Layer 2). The figure leaves out `Failed` and the move from `Sent` straight to `Read`; the table has every move.

## 20. Communication Protocol

![Send and Ack in the chat Trip](assets/chat-application-lld/03-send-and-ack.svg)

Steps 4 and 8 both bring Seq 5 to Alice's phone. Step 4 is the push to Alice's phone, the same push that Bob's phone gets in step 5. Step 8 is the value that `Send` returns, and only the phone that called `Send` gets it. The phone keeps the first copy and drops the second by its Seq (Layer 6). In step 10, Bob's `Delivered` moves to 5, but Carol is still at 4. Alice's ticks do not change, so the chat pushes nothing (Layer 4).

**Event type.** The transport adapter takes the user from the login token, not from the frame, so a device cannot act as another user. `Event` is a closed interface with four types. The device switches on the type. No string tags exist.

**Queue.** Each connection has a `chan Event` with a buffer of 64 (`QueueSize`). 64 events hold a burst from a busy group and a few seconds of a slow network. A device that is more than 64 events behind gets the messages faster from `Sync` (Layer 7).

**Lock scope.** The chat lock covers the Seq, the append and the pushes. A push is a channel send with `select` and `default`, so it does no I/O. The `Notifier` runs after the unlock (step 7).

**Why not one shared mutex?** Every send in every chat then waits for the same lock, and one busy group slows all the others. A mutex for each chat makes only the sends that need one order wait for each other.

## 21. Notification Flow

![Carol comes back online](assets/chat-application-lld/04-reconnect.svg)

Steps 3 to 7 connect first and sync second (Layer 6). Steps 9 and 13 call `advance` (Layer 5). In step 10 Alice's `Delivered` rises, so the chat pushes `Ticks`. In step 13 her `Read` does not change, so Alice gets nothing, and only Carol's devices get a `Receipt` (steps 14 and 15).

| Event | Pushed to | Stored |
|---|---|---|
| `Message` | Each device of each member, the devices of the sender too. | Yes, in the log. |
| `Ticks` | Each device of a sender whose ticks rose. | No. `Chat` computes it from the cursors. |
| `Receipt` | Each device of the reader, after a `Read`. | Yes, as the `Read` cursor of the member. |
| `Typing` | Each device of the other members. | No. |

A failed notification changes nothing: the message is in the log, and the device syncs when the user opens the app.

## 22. Concurrency Model

```text
 call goroutines, one per frame                          socket goroutines, one per Conn
 Send, Ack, MarkRead, Typing, Sync                       Serve: range c.Events()
          │                                                         ▲
          │ Server.mu RLock: find the chat                          │ the only reader
          ▼                                                         │
 ┌──────────────────────────────────────┐   push: select, never waits
 │ Chat.mu                  one mutex   │ ────────────────────► Conn queue, buffered 64
 │ Seq, log, members, cursors, sent     │   Hub.mu RLock, then Conn.mu   full: close
 └──────────────────┬───────────────────┘
                    │ after the unlock
                    ▼
             Notifier.Notify
```

The lock order is `Server.mu`, then `Chat.mu`, then `Hub.mu`, then `Conn.mu`. No code takes two of them in another order, so no cycle of waits can form. `AddMember` and `RemoveMember` hold the `Server.mu` write lock while they change the members, so the index of chats by user changes at the same time. Two chats can push to one device at the same time. `Conn.mu` puts each push and the close in a line, so no push sends on a closed channel.

**Ownership invariant:** The members, the log, the client IDs and the cursors of a chat change only under its mutex. A queue gets events only through `push`, and its one reader is the `Serve` goroutine of its connection.

**Concurrency patterns:**

- Producer-consumer, in `Conn`: chats put events in the queue, and one socket goroutine takes them out. The buffer holds bursts, and a full buffer closes the connection.

## 23. Key Design Decisions and Rejected Alternatives

### One Seq per chat, assigned under its lock

**Chosen:** the chat gives each new message `last + 1` while it holds its mutex.

**Rejected: a timestamp as the sort key.** A reply can show above its question, a late message moves shown messages, and a device cannot find a gap. Layer 1.

**Rejected: an actor per chat.** It gives the same order. But `Send` must return the Seq, so each call needs a reply channel, and each idle chat keeps a goroutine.

### One log, and two cursors per member

**Chosen:** the log stores each message once. The `Delivered` and `Read` cursors of the members give the ticks.

**Rejected: a flag for each message and member.** "Bob read up to 50" costs 50 writes. Layer 3.

**Rejected: one cursor for each device.** One laptop that sleeps holds back the ticks of a member who read on a phone. Layer 5.

### A push never waits, and a full queue closes the connection

**Chosen:** a send that never waits, into a queue of 64, and a write deadline in the transport.

**Rejected: write to the socket inside `Send`.** The slowest device sets the latency of every sender in the chat. Layer 7.

**Rejected: drop the event and keep the connection.** The device finds the gap only at the next message, so the last message of a quiet chat can wait for hours. Layer 7.

### A client message ID for retries, and the Seq for copies

**Chosen:** the device makes the ID before the first try, and the chat returns the first message for a repeated pair. A device drops each Seq at or below its last Seq.

**Rejected: the server makes every ID.** The server cannot tell a retry from a new message. Layer 2.

### The chat pushes ticks to the sender

**Chosen:** after a cursor move, the chat computes the lowest cursors over the other members and pushes `Ticks` to each sender whose ticks rose.

**Rejected: push each receipt to every member.** A group of 200 makes 40,000 pushes for one message, and each phone must track every cursor. Layer 4.

## 24. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two members send at the same moment | The chat mutex lets one send in first. That send gets the lower Seq, and every device shows the same order. |
| Twenty retries of one send arrive at the same time | They take the lock one at a time. The first stores the message, and the others find the pair in `Chat.sent` and return it. |
| A device falls 64 events behind | `push` closes its queue. `Serve` ends after its current write and calls `Disconnect`. The device reconnects and syncs. |
| A device no longer reads while a socket write blocks | The closed queue does not end the write. The transport's write deadline must end it; the lab has no transport. |
| A device reconnects before the server sees the old connection close | `Hub.add` closes and replaces the old connection. The late `Disconnect` of the old connection keeps the new one. |
| A member leaves while a message waits for their receipt | `removeMember` calls `tellLocked`, and the senders get their new `Ticks` at once. |
| Two users open a direct chat with each other at the same moment | The ID comes from the sorted pair under the server lock, so both users get one chat. |

## 25. Extension Points

| Extension | What changes |
|---|---|
| Edit and delete | New `MsgKind` values `Edited` and `Deleted`, and a `Ref Seq` field in `Message`. The log stays append only, and `Client` applies them to the referenced message. |
| Durable storage | A `MessageStore` interface replaces `Chat.log`, with `Append` and `Range(after, limit)`. The cursors and the client IDs go in the same transaction. |
| Large channels | `Chat.pushLocked` pushes only to members with the chat open. Other devices sync when they open it, and `Status` is not available. |
| Many servers | Chats are split across servers by ID. Each server holds the lock and the Seq of its chats, and `Hub` becomes a lookup of which server holds each connection. This is an HLD topic. |
| Read receipts off | A `HideReads` flag in `Member`. `ticksLocked` skips the `Read` cursor of that member. |

## 26. Staff-Level Summary

```text
DEVICE   Client: last Seq per chat; next, copy or gap
            │ Send, Ack, MarkRead, Typing, Sync              ▲ Message, Ticks, Receipt, Typing
            ▼                                                │
EDGE     transport adapter ──► Server (Facade)           Serve: range Conn.Events(); write deadline
            │ find the chat                                  ▲
            ▼                                                │
CORE     Chat (Mediator, Aggregate): one mutex               │
            Seq, log, members, cursors                       │
            │ push, never waits (Observer: Hub, Conn) ───────┘
            │ after the unlock
            ▼
PORTS    Notifier: an APNs or FCM adapter
```

### Invariants

1. **One order.** The chat assigns each Seq under its mutex, with no holes, and a message never changes after it gets a Seq. Safety.
2. **One message per send.** A repeated (sender, client message ID) pair gets the first message back. Safety.
3. **Nothing lost.** A device connects before it syncs, and a device that falls behind loses its connection and syncs. Liveness, while the log keeps the messages, the transport ends a blocked write, and the device reconnects.
4. **Nothing shown two times.** A device drops each Seq at or below its last Seq. Safety.
5. **Ticks follow the cursors.** `Read ≤ Delivered ≤ last Seq` for every member, a cursor never moves back, and only `Chat` computes ticks from the lowest cursors. Safety.
6. **No wait under the lock.** A push never blocks, and the `Notifier` runs after the unlock. Safety.

### Sources

- [Telegram API: Working with updates](https://core.telegram.org/api/updates): sequence numbers per update stream, and how a client finds and fills a gap.
- [gorilla/websocket chat example](https://github.com/gorilla/websocket/tree/main/examples/chat): a `Hub`, one write goroutine for each connection, and a write deadline on each write.
- [XEP-0184: Message Delivery Receipts](https://xmpp.org/extensions/xep-0184.html) and [XEP-0333: Displayed Markers](https://xmpp.org/extensions/xep-0333.html): delivered and read as two separate signals.

## 27. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Users can edit and delete messages.
2. A channel has 100,000 members.
3. Messages must survive a restart.
4. A user turns off read receipts.

<details><summary>Answers</summary>1. An edit is a new message with a Ref field that names the old Seq. Message and MsgKind change; the log stays append only, so One order and Nothing shown two times still hold. 2. The first decision is the fan-out. Chat.pushLocked pushes only to members with the channel open, and the others sync when they open it. The lowest cursor over 100,000 members says nothing useful, so Ticks go away; One order still holds. 3. A MessageStore interface replaces Chat.log. The message, its sendKey and the cursor moves go in one transaction, so One message per send still holds after a restart. 4. A HideReads flag in Member. ticksLocked skips that member's Read cursor; Ticks follow the cursors still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the order-status feed of a food delivery app. The restaurant posts "Accepted" and "Ready". The rider posts "Picked up" and "Near you". The customer has the app on a phone and on the web. The rider's phone loses its network in a lift and sends "Picked up" again. The customer's phone is in a tunnel for 3 minutes. Support staff must see whether the customer has seen the latest update. The rider's map position changes every 2 seconds.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. The order assigns a number to each update; the clocks of the restaurant and the rider do not decide the order. 2. The rider's app makes an update ID, so the second "Picked up" is stored once. 3. Each customer device keeps its last number, drops a number that it has, and syncs on a gap; the phone in the tunnel connects first, then syncs. 4. "Seen by the customer" is one Read number for the order; support reads it. 5. A push to a slow web tab never blocks the restaurant or the rider. 6. The map position is pushed and is not in the update log. Where a rule of this note does not apply as it is: a newer position replaces an older one. So a full queue can drop the old position and keep the connection. One customer reads the feed, so "seen" needs no minimum over members. Support may need the last position, so keep one latest value for each order, not none. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the chat core again: the types, `Send`, `apply`, `advance` and `push`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Who orders the messages of a chat?</summary>The chat gives each message the next Seq under its lock. Counterexample: a sort by phone time shows a reply above its question when the asker's clock is fast.</details>

<details><summary>P2. How does the server tell a retry from a new message?</summary>The device makes a client message ID before the first try and sends it on each retry. Counterexample: with server-made IDs, a lost reply makes "Gate 4" show as Seq 6 and Seq 7.</details>

<details><summary>P3. Why is one Read number enough for a member?</summary>Messages arrive in Seq order with no holes, and the member reads them in that order. Counterexample: with a flag per message, "read up to 50" costs 50 writes.</details>

<details><summary>P4. Who computes a sender's ticks?</summary>The chat, as the lowest cursors over the other members, and it pushes only the result. Counterexample: a push of each receipt to each member costs 40,000 pushes for one message in a group of 200.</details>

<details><summary>P5. Bob's phone has Seq 5 and his laptop has Seq 2. What is Bob's Delivered?</summary>5. A member cursor is the highest report from any device; each device keeps its own last Seq to sync. Counterexample: a cursor per device lets one laptop that sleeps hold back Alice's ticks.</details>

<details><summary>P6. What does a device do with a pushed message?</summary>At or below last Seq: drop it. Last Seq + 1: add it and Ack. Higher: sync the gap. Counterexample: without the drop, a push that arrives during a sync shows two times.</details>

<details><summary>P7. A device's queue is full. What does push do, and why?</summary>It closes the connection; the device reconnects and syncs. Counterexample: a wait holds the chat lock, and a dropped event leaves a gap that a quiet chat never shows.</details>

<details><summary>P8. Why record a member change as a message in the log?</summary>Its Seq sets the first message that a new member may see, and its cursors start just below it. Counterexample: a new member with cursors at 0 pulls two blue ticks on old messages back to one grey tick.</details>

<details><summary>P9. Does a typing event go in the log?</summary>No. It is pushed to online devices and forgotten. Counterexample: in the log, one minute of typing gives 30 Seqs that every device syncs.</details>

<details><summary>Invariant: One order</summary>Each Seq is assigned under the chat mutex with no holes, and a message never changes after it gets one. Counterexample: two sends without the lock can both read last 5 and both get Seq 6.</details>

<details><summary>Invariant: One message per send</summary>A repeated (sender, client message ID) pair gets the first message. Counterexample: if the server forgets the pair before the last retry, the retry stores a copy.</details>

<details><summary>Invariant: Nothing lost</summary>A device connects before it syncs, and a device that falls behind reconnects and syncs. Counterexample: with no write deadline, Serve stays inside one blocked write, and the device stays online in Hub with no notification.</details>

<details><summary>Invariant: Nothing shown two times</summary>A device drops each Seq at or below its last Seq. Counterexample: a device that adds every push shows a message two times when the push and Sync both bring it.</details>

<details><summary>Invariant: Ticks follow the cursors</summary>Read ≤ Delivered ≤ last Seq, a cursor never moves back, and only Chat computes ticks. Counterexample: if a late Ack 2 from the laptop lowered Bob's Delivered from 5, Alice's ticks would go back.</details>

<details><summary>Invariant: No wait under the lock</summary>A push never blocks, and the Notifier runs after the unlock. Counterexample: a socket write under the lock makes every sender in the chat wait 30 s for one laptop.</details>

## 28. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. One owner gives each item the next number in its stream | One process owns the stream, and readers need one order only inside a stream. | None yet |
| P2. The client names each request, so a retry applies once | The client keeps the name until it gets a reply, and the server keeps each name longer than the longest retry. | [Movie ticket booking](movie-ticket-booking-lld.md): booking ID. [Splitwise](splitwise-expense-sharing-lld.md): expense ID. |
| P3. One number "every item up to N" replaces a flag for each item | Items reach the reader in order with no holes, and the reader takes them in that order. | None yet |
| P4. Compute a value where all of its inputs are, and push only the result | The result is smaller than its inputs, and the receivers only read it. | None yet |
| P5. Keep each number at the scope of the question that it answers | Each question has one scope, such as a member or a device. | None yet |
| P6. Accept copies on the way, and drop them on arrival by sequence number | Each item has a number that never changes, a copy equals the original, and the receiver can fetch a gap. | None yet |
| P7. Never wait for a consumer while you hold a lock that other producers need | The consumer can recover without the lost events, and the transport can end a blocked write. | None yet |
| P8. Record each membership change as an item in the same stream | Readers must know which items each member may see, and the stream has one order. | None yet |
| P9. Store only what a reader needs later | A late copy of the value has no use. | None yet |

## 29. Evidence

The lab is [labs/lld/chat](../../labs/lld/chat/). `go test -race ./...` passes all 18 tests.

| Claim | Test | Status |
|---|---|---|
| Every device holds the same messages in Seq order (Layer 1). | `TestEveryDeviceHasTheSameOrder` | Passes |
| A sort by phone time puts a reply above its question, moves shown messages, and hides gaps (Layer 1). | None | Not checked |
| A retry returns the first message and pushes nothing (Layer 2). | `TestRetryReturnsTheFirstMessage` | Passes |
| Twenty concurrent retries of one send store one message (Layer 2). | `TestConcurrentRetriesStoreOnce` | Passes |
| The cursors and ticks of the Trip figure (Layers 3 and 4). | `TestTripCursorsAndTicks` | Passes |
| An old or repeated receipt changes nothing, and a read also moves Delivered (Layer 3). | `TestReceiptRules` | Passes |
| Ticks wait for every other member, and a removed member no longer holds them back (Layers 4 and 8). | `TestTicksWaitForEveryOtherMember` | Passes |
| A read on one device sends a `Receipt` to the other devices of the reader (Layer 5). | `TestReadOnOneDeviceTellsTheOthers` | Passes |
| An offline user gets a notification and syncs (Layer 6). | `TestOfflineUserIsNotifiedAndSyncs` | Passes |
| A push that arrives during a sync is dropped as a copy (Layer 6). | `TestPushDuringSyncIsDroppedAsDuplicate` | Passes |
| `Sync` returns pages, and the device asks until a page is short (Layer 6). | `TestSyncPages` | Passes |
| Random devices that send, read, type, drop and reconnect end with the same log, and every cursor keeps `Read ≤ Delivered ≤ last`. | `TestRandomDevicesConverge` | Passes |
| A slow device loses its connection, recovers by sync, and no other device waits (Layer 7). | `TestSlowDeviceIsClosedAndSyncs` | Passes |
| `Serve` ends and disconnects after the queue closes, once the blocked write returns (Layer 7). | `TestServeStopsWhenTheQueueCloses` | Passes |
| A write deadline ends a blocked socket write (Layer 7). | None | Not checked |
| A new member syncs from the `Added` message, and old ticks do not wait for them (Layer 8). | `TestNewMemberSyncsFromTheAddedMessage` | Passes |
| A removed member gets the `Removed` message last, then nothing (Layer 8). | `TestRemovedMemberGetsNoMore` | Passes |
| Typing events reach the other members and never enter the log (Layer 9). | `TestTypingIsNotStored` | Passes |
| Presence, last seen, and a replaced connection (Layer 9). | `TestPresenceAndReplacedConnection` | Passes |
| Two users get one direct chat. | `TestDirectIsOnePerPair` | Passes |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

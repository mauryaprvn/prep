package musicstreaming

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

// NewPlayOrder starts ctx at the context index start.
func NewPlayOrder(ctx Context, start int, shuffle bool, repeat RepeatMode, rnd Rand) *PlayOrder {
	o := &PlayOrder{ctx: ctx, shuffle: shuffle, repeat: repeat, rnd: rnd}
	o.reorder(start)
	o.cur = o.at(o.pos)
	return o
}

func (o *PlayOrder) Current() Item    { return o.cur }
func (o *PlayOrder) Context() Context { return o.ctx }

func (o *PlayOrder) SetRepeat(m RepeatMode) { o.repeat = m }

// Add puts t at the end of the user queue.
func (o *PlayOrder) Add(t Track) { o.queue = append(o.queue, t) }

// Next moves to the next item after a user skip or a track end. It returns
// false at the end of the order with RepeatOff.
func (o *PlayOrder) Next() (Item, bool) {
	if len(o.queue) > 0 { // Case 1: the user queue plays first; the cursor stays
		o.cur, o.queue = Item{Track: o.queue[0], Index: -1}, o.queue[1:]
		return o.cur, true
	}
	if o.pos+1 < len(o.order) {
		o.pos++
		o.cur = o.at(o.pos)
		return o.cur, true
	}
	if o.repeat == RepeatOff { // Case 2: the end of the order
		return Item{}, false
	}
	o.newCycle()
	o.cur = o.at(o.pos)
	return o.cur, true
}

// Ended moves on after the active device played the current track to its end.
func (o *PlayOrder) Ended() (Item, bool) {
	if o.repeat == RepeatOne { // Case 6: only a track end repeats the track
		return o.cur, true
	}
	return o.Next()
}

// Previous moves back one track in the play order. It returns false when the
// cursor is on the first track of the cycle; the caller then restarts the track.
func (o *PlayOrder) Previous() (Item, bool) {
	if o.cur.Index < 0 { // Case 5: from a user queue item, back to the cursor track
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

// SetShuffle builds a new order around the cursor track. The current track
// and the user queue do not change.
func (o *PlayOrder) SetShuffle(on bool) {
	if on == o.shuffle {
		return
	}
	o.shuffle = on
	o.reorder(o.order[o.pos]) // Case 3 and Case 4
}

// UpNext returns up to k tracks that Next plays, in order. It stops at the end
// of the cycle.
func (o *PlayOrder) UpNext(k int) []TrackID {
	out := make([]TrackID, 0, k)
	for _, t := range o.queue {
		if len(out) == k {
			return out
		}
		out = append(out, t.ID)
	}
	for p := o.pos + 1; p < len(o.order) && len(out) < k; p++ {
		out = append(out, o.ctx.Tracks[o.order[p]].ID)
	}
	return out
}

// reorder builds a new order that starts from the context index i and puts
// the cursor on i.
func (o *PlayOrder) reorder(i int) {
	if o.shuffle {
		o.order, o.pos = shuffled(len(o.ctx.Tracks), i, o.rnd), 0 // Case 3
	} else {
		o.order, o.pos = identity(len(o.ctx.Tracks)), i // Case 4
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

func (o *PlayOrder) at(p int) Item {
	i := o.order[p]
	return Item{Track: o.ctx.Tracks[i], Index: i}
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

func identity(n int) []int {
	order := make([]int, n)
	for i := range order {
		order[i] = i
	}
	return order
}

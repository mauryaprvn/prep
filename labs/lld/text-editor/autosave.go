package texteditor

// Autosaver writes snapshots to a recovery file on its own goroutine, so
// that typing never waits for the disk. It writes one snapshot at a time and
// keeps only the newest one that waits, so an old snapshot never overwrites
// a newer one.
type Autosaver struct {
	next  chan Snapshot // capacity 1: the newest snapshot that waits
	write func(Snapshot) error
	done  chan struct{}
	err   error // the result of the last write; read it after done closes
}

// NewAutosaver starts the writer goroutine. write must write the whole
// snapshot, for example to a temp file that it then renames.
func NewAutosaver(write func(Snapshot) error) *Autosaver {
	a := &Autosaver{next: make(chan Snapshot, 1), write: write, done: make(chan struct{})}
	go a.run()
	return a
}

// Offer queues s and never blocks. It replaces a snapshot that still waits,
// because s holds all of its text. Only the editor goroutine calls Offer.
func (a *Autosaver) Offer(s Snapshot) {
	select {
	case <-a.next: // drop the older snapshot
	default:
	}
	a.next <- s // cannot block: the editor goroutine is the only sender
}

// Close writes the snapshot that waits, stops the goroutine and returns the
// error of the last write. Do not call Offer after Close.
func (a *Autosaver) Close() error {
	close(a.next)
	<-a.done
	return a.err
}

func (a *Autosaver) run() {
	defer close(a.done)
	for s := range a.next {
		a.err = a.write(s)
	}
}

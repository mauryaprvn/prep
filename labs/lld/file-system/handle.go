package filesystem

import "io"

// Handle is an open file: Read, Write, Seek and Close work on it as on an
// *os.File. It points at the inode, not at a path, so a rename or a remove
// does not change what it reads and writes. One goroutine uses a Handle at
// a time; open one handle for each goroutine.
type Handle struct {
	fsys   *FS
	f      *file
	off    int64 // where the next Read or Write starts
	append bool
	closed bool
}

// Read reads from the offset of h and moves the offset past the bytes read.
func (h *Handle) Read(p []byte) (int, error) {
	if h.closed {
		return 0, ErrClosed
	}
	f := h.f
	f.mu.RLock()
	defer f.mu.RUnlock()
	if h.off >= int64(len(f.data)) {
		return 0, io.EOF
	}
	n := copy(p, f.data[h.off:])
	h.off += int64(n)
	return n, nil
}

// Write writes p at the offset of h, or at the end of the file with Append.
// It writes all of p or nothing: when the new bytes do not fit, it returns
// ErrNoSpace and the file does not change.
func (h *Handle) Write(p []byte) (int, error) {
	if h.closed {
		return 0, ErrClosed
	}
	f := h.f
	f.mu.Lock()
	defer f.mu.Unlock()
	if h.append {
		h.off = int64(len(f.data)) // under f.mu, so two appends never get one offset
	}
	end := h.off + int64(len(p))
	if grow := end - int64(len(f.data)); grow > 0 {
		if err := h.fsys.reserve(grow); err != nil {
			return 0, err
		}
		f.data = append(f.data, make([]byte, grow)...)
	}
	copy(f.data[h.off:], p)
	h.off = end
	return len(p), nil
}

// Seek sets the offset for the next Read or Write, as io.Seeker says. An
// offset past the end is allowed: a Write there fills the gap with zeros.
func (h *Handle) Seek(offset int64, whence int) (int64, error) {
	if h.closed {
		return 0, ErrClosed
	}
	var from int64
	switch whence {
	case io.SeekStart:
	case io.SeekCurrent:
		from = h.off
	case io.SeekEnd:
		h.f.mu.RLock()
		from = int64(len(h.f.data))
		h.f.mu.RUnlock()
	default:
		return 0, ErrInvalid
	}
	if from+offset < 0 {
		return 0, ErrInvalid
	}
	h.off = from + offset
	return h.off, nil
}

// Close closes h. When h was the last reference to a removed file, the
// file gives its bytes back.
func (h *Handle) Close() error {
	if h.closed {
		return ErrClosed
	}
	h.closed = true
	h.fsys.release(h.f.close())
	return nil
}

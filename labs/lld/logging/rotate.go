package logging

import (
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"sync"
	"time"
)

// FileState is the state of a RotatingFile.
type FileState int

const (
	FileOpen   FileState = iota // writes go to the file
	FileBroken                  // writes go to the fallback until a reopen works
	FileClosed
)

func (s FileState) String() string {
	return [...]string{"Open", "Broken", "Closed"}[s]
}

type RotateConfig struct {
	Path     string
	MaxBytes int64         // rotate before a write that would pass this size
	Backups  int           // keep path.1 .. path.N; path.1 is the newest
	Fallback io.Writer     // os.Stderr in production
	MinRetry time.Duration // first wait in Broken before a reopen
	MaxRetry time.Duration // the wait doubles up to this cap
	Now      func() time.Time
}

// RotatingFile is an Output that renames the file when it is full and
// keeps the process alive when the disk fails.
type RotatingFile struct {
	mu      sync.Mutex
	cfg     RotateConfig
	state   FileState
	f       *os.File
	size    int64
	retry   time.Duration // current wait in Broken
	retryAt time.Time
	lost    int64 // writes sent to the fallback
}

// OpenRotatingFile fails if the first open fails: a bad path is a
// configuration error, and startup is the time to report it.
func OpenRotatingFile(cfg RotateConfig) (*RotatingFile, error) {
	if cfg.MaxBytes <= 0 || cfg.Backups < 1 {
		return nil, errors.New("logging: MaxBytes and Backups must be positive")
	}
	if cfg.Fallback == nil {
		cfg.Fallback = os.Stderr
	}
	if cfg.Now == nil {
		cfg.Now = time.Now
	}
	w := &RotatingFile{cfg: cfg}
	if err := w.open(); err != nil {
		return nil, err
	}
	return w, nil
}

func (w *RotatingFile) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	switch w.state {
	case FileClosed:
		return 0, ErrClosed
	case FileBroken:
		if w.cfg.Now().Before(w.retryAt) {
			return w.fallback(p)
		}
		if err := w.open(); err != nil {
			w.fail()
			return w.fallback(p)
		}
		w.state, w.retry = FileOpen, 0
	}
	if w.size > 0 && w.size+int64(len(p)) > w.cfg.MaxBytes {
		if err := w.rotate(); err != nil {
			w.fail()
			return w.fallback(p)
		}
	}
	n, err := w.f.Write(p)
	w.size += int64(n)
	if err != nil {
		w.fail()
		return w.fallback(p)
	}
	return n, nil
}

// rotate shifts path.N-1 → path.N, ..., path → path.1, then opens a new path.
func (w *RotatingFile) rotate() error {
	if err := w.f.Close(); err != nil {
		return err
	}
	w.f = nil
	p := w.cfg.Path
	for i := w.cfg.Backups - 1; i >= 1; i-- {
		err := os.Rename(fmt.Sprintf("%s.%d", p, i), fmt.Sprintf("%s.%d", p, i+1))
		if err != nil && !errors.Is(err, fs.ErrNotExist) {
			return err
		}
	}
	if err := os.Rename(p, p+".1"); err != nil {
		return err
	}
	return w.open()
}

func (w *RotatingFile) open() error {
	f, err := os.OpenFile(w.cfg.Path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		return err
	}
	st, err := f.Stat()
	if err != nil {
		f.Close()
		return err
	}
	w.f, w.size = f, st.Size()
	return nil
}

// fail moves to Broken and doubles the wait before the next reopen.
func (w *RotatingFile) fail() {
	if w.f != nil {
		w.f.Close()
		w.f = nil
	}
	w.state = FileBroken
	w.retry = min(max(2*w.retry, w.cfg.MinRetry), w.cfg.MaxRetry)
	w.retryAt = w.cfg.Now().Add(w.retry)
}

func (w *RotatingFile) fallback(p []byte) (int, error) {
	w.lost++
	return w.cfg.Fallback.Write(p)
}

// Reopen closes and opens the same path. Call it on SIGHUP after an
// external tool such as logrotate has renamed the file.
func (w *RotatingFile) Reopen() error {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.state == FileClosed {
		return ErrClosed
	}
	if w.f != nil {
		w.f.Close()
		w.f = nil
	}
	if err := w.open(); err != nil {
		w.fail()
		return err
	}
	w.state, w.retry = FileOpen, 0
	return nil
}

func (w *RotatingFile) Sync() error {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.f == nil {
		return nil
	}
	return w.f.Sync()
}

func (w *RotatingFile) Close() error {
	w.mu.Lock()
	defer w.mu.Unlock()
	w.state = FileClosed
	if w.f == nil {
		return nil
	}
	err := w.f.Close()
	w.f = nil
	return err
}

// State and Lost are the file's part of the sink snapshot.
func (w *RotatingFile) State() FileState {
	w.mu.Lock()
	defer w.mu.Unlock()
	return w.state
}

func (w *RotatingFile) Lost() int64 {
	w.mu.Lock()
	defer w.mu.Unlock()
	return w.lost
}

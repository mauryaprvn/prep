package logging

import (
	"errors"
	"io"
	"time"
)

// Level is the severity of a record. A logger writes a record only when
// the record's level is at or above the logger's threshold.
type Level int32

const (
	Debug Level = iota
	Info
	Warn
	Error
	Off // threshold only: a logger at Off writes nothing
)

func (l Level) String() string {
	switch l {
	case Debug:
		return "DEBUG"
	case Info:
		return "INFO"
	case Warn:
		return "WARN"
	case Error:
		return "ERROR"
	case Off:
		return "OFF"
	}
	return "LEVEL(?)"
}

var ErrClosed = errors.New("logging: sink closed")

// Field is one key-value pair attached to a record.
type Field struct {
	Key   string
	Value any
}

// F builds a Field.
func F(key string, value any) Field { return Field{Key: key, Value: value} }

// Record is one log event. It is immutable after Logger.log builds it:
// Fields is a new slice that no caller can change.
type Record struct {
	Time   time.Time
	Level  Level
	Logger string
	Msg    string
	Fields []Field
}

// Encoder is called by SyncSink and AsyncSink; implemented by TextEncoder and JSONEncoder.
// It appends one record, with its trailing newline, to dst.
type Encoder interface {
	Encode(dst []byte, r Record) []byte
}

// Sink is called by Logger; implemented by SyncSink and AsyncSink.
// Write must not keep r.Fields after it returns.
type Sink interface {
	Write(r Record) error
	Flush() error
	Close() error
}

// Output is called by SyncSink and AsyncSink; implemented by RotatingFile and Stream.
// Each Write call gets exactly one encoded record.
type Output interface {
	io.Writer
	Sync() error
	Close() error
}

// Stream adapts stdout, stderr or a buffer to Output. Close does not close W.
type Stream struct{ W io.Writer }

func (s Stream) Write(p []byte) (int, error) { return s.W.Write(p) }

func (s Stream) Sync() error {
	if f, ok := s.W.(interface{ Sync() error }); ok {
		return f.Sync()
	}
	return nil
}

func (s Stream) Close() error { return nil }

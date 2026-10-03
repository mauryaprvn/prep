package logging

import (
	"errors"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Logger is the API that application code calls. A Logger is never
// changed after it is built, except its level, which is an atomic shared
// with the Registry. Many goroutines can use one Logger.
type Logger struct {
	name   string
	level  *atomic.Int32 // owned by the Registry; changed at run time
	sinks  []Sink
	fields []Field // from With; never changed after creation
	now    func() time.Time
	errs   *atomic.Int64 // sink errors; a log call never returns an error
}

// Enabled is one atomic load. Callers can guard expensive fields with it.
func (l *Logger) Enabled(lv Level) bool { return lv >= Level(l.level.Load()) }

func (l *Logger) Debug(msg string, fields ...Field) { l.log(Debug, msg, fields) }
func (l *Logger) Info(msg string, fields ...Field)  { l.log(Info, msg, fields) }
func (l *Logger) Warn(msg string, fields ...Field)  { l.log(Warn, msg, fields) }
func (l *Logger) Error(msg string, fields ...Field) { l.log(Error, msg, fields) }

func (l *Logger) log(lv Level, msg string, fields []Field) {
	if !l.Enabled(lv) { // before any allocation or formatting
		return
	}
	// Copy: the caller may reuse its slice after we return, and an async
	// sink reads the record later on another goroutine.
	all := make([]Field, 0, len(l.fields)+len(fields))
	all = append(all, l.fields...)
	all = append(all, fields...)
	r := Record{Time: l.now(), Level: lv, Logger: l.name, Msg: msg, Fields: all}
	for _, s := range l.sinks {
		if err := s.Write(r); err != nil {
			l.errs.Add(1)
		}
	}
}

// With returns a child logger that adds fields to every record.
// The parent does not change.
func (l *Logger) With(fields ...Field) *Logger {
	c := *l
	// The full slice expression sets cap = len, so append always copies.
	// Two children of one parent never share a backing array.
	c.fields = append(l.fields[:len(l.fields):len(l.fields)], fields...)
	return &c
}

// Registry builds named loggers and owns their levels and sinks.
// A name is dotted: "app.db.pool" inherits a rule set on "app.db" or "app".
type Registry struct {
	mu      sync.Mutex
	root    Level
	rules   map[string]Level         // prefix → level, set by SetLevel
	loggers map[string]*atomic.Int32 // name → resolved level, shared with each Logger
	sinks   []Sink
	now     func() time.Time
	errs    atomic.Int64
}

func NewRegistry(root Level, sinks ...Sink) *Registry {
	return &Registry{
		root:    root,
		rules:   make(map[string]Level),
		loggers: make(map[string]*atomic.Int32),
		sinks:   sinks,
		now:     time.Now,
	}
}

// Logger returns a logger for name. Two calls with one name share a level.
func (r *Registry) Logger(name string) *Logger {
	r.mu.Lock()
	defer r.mu.Unlock()
	lv, ok := r.loggers[name]
	if !ok {
		lv = new(atomic.Int32)
		lv.Store(int32(r.resolve(name)))
		r.loggers[name] = lv
	}
	return &Logger{name: name, level: lv, sinks: r.sinks, now: r.now, errs: &r.errs}
}

// SetLevel sets the level for prefix and every name under it, at run time.
// An empty prefix sets the root level. Loggers already built see the change
// on their next call, because each holds a pointer to its atomic level.
func (r *Registry) SetLevel(prefix string, lv Level) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if prefix == "" {
		r.root = lv
	} else {
		r.rules[prefix] = lv
	}
	for name, v := range r.loggers {
		v.Store(int32(r.resolve(name)))
	}
}

// resolve walks up the dotted name: "a.b.c", then "a.b", then "a", then root.
// "app.dbx" never matches a rule on "app.db".
func (r *Registry) resolve(name string) Level {
	for n := name; ; {
		if lv, ok := r.rules[n]; ok {
			return lv
		}
		i := strings.LastIndexByte(n, '.')
		if i < 0 {
			return r.root
		}
		n = n[:i]
	}
}

// Errors is the number of sink writes that failed.
func (r *Registry) Errors() int64 { return r.errs.Load() }

// Flush waits until every sink has written and synced what it holds.
// Call it before os.Exit.
func (r *Registry) Flush() error {
	var errs []error
	for _, s := range r.sinks {
		errs = append(errs, s.Flush())
	}
	return errors.Join(errs...)
}

// Close drains and closes every sink.
func (r *Registry) Close() error {
	var errs []error
	for _, s := range r.sinks {
		errs = append(errs, s.Close())
	}
	return errors.Join(errs...)
}

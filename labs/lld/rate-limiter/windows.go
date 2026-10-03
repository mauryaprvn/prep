package ratelimiter

import (
	"math"
	"slices"
	"sort"
	"time"
)

func checkWindow(limit int64, window time.Duration, maxKeys int) error {
	if limit <= 0 || window <= 0 || maxKeys <= 0 || window > math.MaxInt64/2 {
		return ErrInvalidConfig
	}
	return nil
}

// FixedWindow allows limit in each calendar window, such as 10,000 for each
// UTC day. Windows start at multiples of window since the zero time.
type FixedWindow struct {
	limit  int64
	window time.Duration
	table  *Table[counter]
}

type counter struct {
	start time.Time // the start of the window that count belongs to
	count int64
}

func NewFixedWindow(limit int64, window time.Duration, maxKeys int) (*FixedWindow, error) {
	if err := checkWindow(limit, window, maxKeys); err != nil {
		return nil, err
	}
	f := &FixedWindow{limit: limit, window: window}
	f.table = newTable(maxKeys, window, func(now time.Time) counter {
		return counter{start: now.Truncate(window)}
	})
	return f, nil
}

func (f *FixedWindow) Limit() int64 { return f.limit }

func (f *FixedWindow) Take(key string, cost int64, now time.Time) (Result, error) {
	return f.table.do(key, now, func(s *counter) Result {
		if start := now.Truncate(f.window); start.After(s.start) {
			s.start, s.count = start, 0 // a new window: the count starts again
		}
		if s.count+cost <= f.limit {
			s.count += cost
			return Result{Allowed: true, Remaining: f.limit - s.count}
		}
		return Result{Remaining: f.limit - s.count, RetryAfter: s.start.Add(f.window).Sub(now)}
	}), nil
}

func (f *FixedWindow) Refund(key string, cost int64, now time.Time) {
	f.table.do(key, now, func(s *counter) Result {
		if now.Truncate(f.window).Equal(s.start) { // after a roll, the charge is already gone
			s.count = max(0, s.count-cost)
		}
		return Result{}
	})
}

func (f *FixedWindow) Sweep(now time.Time) int { return f.table.Sweep(now) }

// SlidingLog keeps one timestamp for each token and allows limit in any
// window. It is exact, but memory grows with limit, so use it for small
// limits such as login attempts.
type SlidingLog struct {
	limit  int64
	window time.Duration
	table  *Table[[]int64] // Unix nanoseconds, sorted
}

func NewSlidingLog(limit int64, window time.Duration, maxKeys int) (*SlidingLog, error) {
	if err := checkWindow(limit, window, maxKeys); err != nil {
		return nil, err
	}
	l := &SlidingLog{limit: limit, window: window}
	l.table = newTable(maxKeys, window, func(time.Time) []int64 { return nil })
	return l, nil
}

func (l *SlidingLog) Limit() int64 { return l.limit }

func (l *SlidingLog) Take(key string, cost int64, now time.Time) (Result, error) {
	t := now.UnixNano()
	return l.table.do(key, now, func(log *[]int64) Result {
		s := trim(*log, t-int64(l.window)) // drop entries that left the window
		*log = s
		n := int64(len(s))
		if cost > l.limit {
			return Result{Remaining: l.limit - n}
		}
		if n+cost <= l.limit {
			i := sort.Search(len(s), func(i int) bool { return s[i] > t }) // len(s), unless now is late
			add := make([]int64, cost)
			for j := range add {
				add[j] = t
			}
			*log = slices.Insert(s, i, add...)
			return Result{Allowed: true, Remaining: l.limit - n - cost}
		}
		// cost fits when the oldest n+cost-limit entries have left. Entry e leaves at e+window.
		e := s[n+cost-l.limit-1]
		return Result{Remaining: l.limit - n, RetryAfter: time.Duration(e + int64(l.window) - t)}
	}), nil
}

// trim keeps the entries newer than cut. It reuses the slice's memory.
func trim(s []int64, cut int64) []int64 {
	i := sort.Search(len(s), func(i int) bool { return s[i] > cut })
	return s[:copy(s, s[i:])]
}

func (l *SlidingLog) Refund(key string, cost int64, now time.Time) {
	t := now.UnixNano()
	l.table.do(key, now, func(log *[]int64) Result {
		s := *log
		lo := sort.Search(len(s), func(i int) bool { return s[i] >= t })
		hi := sort.Search(len(s), func(i int) bool { return s[i] > t })
		k := min(int64(hi-lo), cost) // remove up to cost entries with this Take's time
		*log = slices.Delete(s, hi-int(k), hi)
		return Result{}
	})
}

func (l *SlidingLog) Sweep(now time.Time) int { return l.table.Sweep(now) }

// SlidingWindow estimates the count in the last window from two counters:
// all of the current fixed window, plus the share of the previous window
// that the last window still covers. It assumes the previous window's
// requests were spread evenly.
type SlidingWindow struct {
	limit  int64
	window time.Duration
	table  *Table[pair]
}

type pair struct {
	start      time.Time // start of the current window
	prev, curr int64
}

func NewSlidingWindow(limit int64, window time.Duration, maxKeys int) (*SlidingWindow, error) {
	if err := checkWindow(limit, window, maxKeys); err != nil {
		return nil, err
	}
	w := &SlidingWindow{limit: limit, window: window}
	// Two windows after the last request, both counters are zero again.
	w.table = newTable(maxKeys, 2*window, func(now time.Time) pair {
		return pair{start: now.Truncate(window)}
	})
	return w, nil
}

func (w *SlidingWindow) Limit() int64 { return w.limit }

func (w *SlidingWindow) Take(key string, cost int64, now time.Time) (Result, error) {
	return w.table.do(key, now, func(s *pair) Result {
		w.roll(s, now) // a new window moves curr to prev; two or more windows clear both
		elapsed := max(0, now.Sub(s.start))
		weight := 1 - float64(elapsed)/float64(w.window) // share of the previous window still inside
		est := float64(s.curr) + float64(s.prev)*weight
		if est+float64(cost) <= float64(w.limit) {
			s.curr += cost
			return Result{Allowed: true, Remaining: int64(float64(w.limit) - est - float64(cost))}
		}
		return Result{Remaining: max(0, int64(float64(w.limit)-est)), RetryAfter: w.wait(s, cost, elapsed)}
	}), nil
}

func (w *SlidingWindow) roll(s *pair, now time.Time) {
	start := now.Truncate(w.window)
	switch {
	case !start.After(s.start): // the same window, or a request that read the clock late
	case start.Equal(s.start.Add(w.window)):
		s.prev, s.curr, s.start = s.curr, 0, start
	default: // two or more windows passed
		s.prev, s.curr, s.start = 0, 0, start
	}
}

// wait returns when est+cost first fits, as an offset from now.
func (w *SlidingWindow) wait(s *pair, cost int64, elapsed time.Duration) time.Duration {
	size := float64(w.window)
	var at float64 // offset from s.start
	if room := w.limit - s.curr - cost; room >= 0 {
		// Fits in this window once prev × (1 − e/size) ≤ room.
		at = size * (1 - float64(room)/float64(s.prev))
	} else {
		// Needs the next window, where curr becomes prev: curr × (1 − e/size) ≤ limit − cost.
		at = size + size*(1-float64(w.limit-cost)/float64(s.curr))
	}
	return time.Duration(math.Ceil(at)) - elapsed
}

func (w *SlidingWindow) Refund(key string, cost int64, now time.Time) {
	w.table.do(key, now, func(s *pair) Result {
		switch start := now.Truncate(w.window); {
		case start.Equal(s.start):
			s.curr = max(0, s.curr-cost)
		case start.Add(w.window).Equal(s.start): // the window rolled after the Take
			s.prev = max(0, s.prev-cost)
		}
		return Result{}
	})
}

func (w *SlidingWindow) Sweep(now time.Time) int { return w.table.Sweep(now) }

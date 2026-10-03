package ratelimiter

import (
	"context"
	"fmt"
	"slices"
	"sync/atomic"
	"time"
)

// Limiter checks each request against its rules. It holds no lock: the rules
// are an immutable snapshot, and each Algorithm guards its own state.
type Limiter struct {
	rules    atomic.Pointer[[]Rule]
	now      func() time.Time
	observer Observer
}

type nopObserver struct{}

func (nopObserver) Observe(Event) {}

// NewLimiter builds a Limiter. A nil now uses time.Now; a nil obs drops events.
func NewLimiter(rules []Rule, now func() time.Time, obs Observer) (*Limiter, error) {
	l := &Limiter{now: now, observer: obs}
	if l.now == nil {
		l.now = time.Now
	}
	if l.observer == nil {
		l.observer = nopObserver{}
	}
	return l, l.Reload(rules)
}

// Reload replaces all rules in one step. Each request sees the old rules or
// the new rules, never a mix. To keep the state of a rule, pass its Algo again.
func (l *Limiter) Reload(rules []Rule) error {
	ids := make(map[string]bool, len(rules))
	algos := make(map[Algorithm]bool, len(rules))
	for _, r := range rules {
		if r.ID == "" || ids[r.ID] || r.Key == nil || r.Algo == nil || algos[r.Algo] {
			return ErrInvalidRule
		}
		ids[r.ID], algos[r.Algo] = true, true
	}
	snapshot := slices.Clone(rules)
	l.rules.Store(&snapshot)
	return nil
}

type step struct {
	rule *Rule
	key  string
}

// Allow decides one request. It charges every rule that applies, or none.
func (l *Limiter) Allow(req Request) (Decision, error) {
	if req.Cost == 0 {
		req.Cost = 1
	}
	if req.Cost < 0 {
		return Decision{}, ErrInvalidCost
	}
	rules := *l.rules.Load()
	now := l.now() // one time for every rule, so a Refund matches its Take

	// Check: find the rules that apply. Nothing changes yet.
	steps := make([]step, 0, len(rules))
	for i := range rules {
		r := &rules[i]
		if r.Match != nil && !r.Match(req) {
			continue
		}
		key := r.Key(req)
		if key == "" {
			continue
		}
		if req.Cost > r.Algo.Limit() && !r.DryRun {
			return Decision{RuleID: r.ID, Limit: r.Algo.Limit()}, ErrCostTooHigh // no wait helps
		}
		steps = append(steps, step{r, key})
	}

	// Charge: take from each rule in order. If one denies, refund the rules already charged.
	d := Decision{Allowed: true}
	charged := make([]step, 0, len(steps))
	for _, s := range steps {
		res, err := s.rule.Algo.Take(s.key, req.Cost, now)
		if err != nil {
			l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: StoreError, Err: err})
			if s.rule.FailOpen || s.rule.DryRun {
				continue
			}
			l.refund(charged, req.Cost, now)
			return Decision{RuleID: s.rule.ID, Limit: s.rule.Algo.Limit()},
				fmt.Errorf("%w: rule %s: %w", ErrUnavailable, s.rule.ID, err)
		}
		if !res.Allowed {
			if s.rule.DryRun {
				l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: WouldDeny})
				continue
			}
			l.refund(charged, req.Cost, now)
			l.observer.Observe(Event{RuleID: s.rule.ID, Key: s.key, Outcome: Denied})
			return Decision{RuleID: s.rule.ID, Limit: s.rule.Algo.Limit(),
				Remaining: res.Remaining, RetryAfter: res.RetryAfter}, nil
		}
		charged = append(charged, s)
		if !s.rule.DryRun && (d.RuleID == "" || res.Remaining < d.Remaining) {
			d.RuleID, d.Limit, d.Remaining = s.rule.ID, s.rule.Algo.Limit(), res.Remaining
		}
	}
	return d, nil
}

func (l *Limiter) refund(charged []step, cost int64, now time.Time) {
	for i := len(charged) - 1; i >= 0; i-- {
		charged[i].rule.Algo.Refund(charged[i].key, cost, now)
	}
}

// Sweep removes idle state from each rule's Algorithm that keeps state in memory.
func (l *Limiter) Sweep() int {
	now := l.now()
	n := 0
	for _, r := range *l.rules.Load() {
		if s, ok := r.Algo.(Sweeper); ok {
			n += s.Sweep(now)
		}
	}
	return n
}

// RunSweeper calls Sweep at each tick until ctx ends.
func (l *Limiter) RunSweeper(ctx context.Context, every time.Duration) {
	t := time.NewTicker(every)
	defer t.Stop()
	for {
		select {
		case <-t.C:
			l.Sweep()
		case <-ctx.Done():
			return
		}
	}
}

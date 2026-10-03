package ratelimiter

import (
	"errors"
	"net/netip"
	"slices"
	"time"
)

var (
	ErrInvalidCost   = errors.New("ratelimiter: cost must not be negative")
	ErrCostTooHigh   = errors.New("ratelimiter: cost is above the rule limit")
	ErrUnavailable   = errors.New("ratelimiter: limit store unavailable")
	ErrInvalidRule   = errors.New("ratelimiter: invalid rule set")
	ErrInvalidConfig = errors.New("ratelimiter: invalid algorithm config")
)

// Request holds the fields that rules match on and count by.
// The HTTP adapter builds it once for each request. Immutable after that.
type Request struct {
	Route  string // route template, such as "/v1/search"; never the raw path
	Method string
	APIKey string // set after authentication; empty for an anonymous caller
	Tenant string
	IP     string // from ClientIP; never read straight from X-Forwarded-For
	Cost   int64  // tokens this request uses; 0 means 1
}

// Result is what one Algorithm decides for one key. Immutable.
type Result struct {
	Allowed    bool
	Remaining  int64         // what the key can still take now
	RetryAfter time.Duration // set when denied: the wait before the same cost can pass
}

// Decision is what Limiter.Allow returns for one request. Immutable.
type Decision struct {
	Allowed    bool
	RuleID     string // the rule that denied; when allowed, the rule with the least remaining
	Limit      int64  // Limit() of that rule; 0 when no enforced rule applied
	Remaining  int64
	RetryAfter time.Duration // set when denied
}

// Outcome names an event that the Observer receives.
type Outcome int

const (
	Denied     Outcome = iota // an enforced rule denied the request
	WouldDeny                 // a dry-run rule would have denied it
	StoreError                // Take failed; the rule's FailOpen decided
)

// Event is one outcome for one rule that operators must see. Immutable.
type Event struct {
	RuleID  string
	Key     string
	Outcome Outcome
	Err     error // set for StoreError
}

// Algorithm is called by Limiter; implemented by TokenBucket, FixedWindow, SlidingLog and SlidingWindow.
// Take checks and charges in one atomic step. The caller keeps cost at or below Limit().
type Algorithm interface {
	Take(key string, cost int64, now time.Time) (Result, error)
	// Refund gives back a charge that Take made with the same now. It is best effort.
	Refund(key string, cost int64, now time.Time)
	// Limit is the largest cost that one Take can ever allow.
	Limit() int64
}

// Sweeper is called by Limiter.Sweep; implemented by every in-memory Algorithm.
// Sweep removes only state that equals a new entry, so no decision changes.
type Sweeper interface {
	Sweep(now time.Time) int
}

// Observer is called by Limiter after a decision, with no lock held; implemented by metrics or logging code.
// Observe must not block, because it runs on the request path.
type Observer interface {
	Observe(e Event)
}

// Rule is one limit. Rules do not change after NewLimiter or Reload.
type Rule struct {
	ID       string
	Match    func(Request) bool   // nil matches every request
	Key      func(Request) string // which caller to count; "" means the rule does not apply
	Algo     Algorithm            // a pointer that no other rule holds
	DryRun   bool                 // report WouldDeny, but allow
	FailOpen bool                 // when Take fails: true allows, false denies
}

// ByAPIKey counts each API key. Anonymous requests skip the rule.
func ByAPIKey(r Request) string { return r.APIKey }

// ByTenant counts each tenant.
func ByTenant(r Request) string { return r.Tenant }

// Global counts all requests together.
func Global(Request) string { return "*" }

// ByIP counts each IPv4 address and each IPv6 /64. One host often holds a
// whole /64, so a key for each IPv6 address gives it 2^64 buckets.
func ByIP(r Request) string {
	a, err := netip.ParseAddr(r.IP)
	if err != nil {
		return r.IP
	}
	if a = a.Unmap(); a.Is6() {
		p, _ := a.Prefix(64)
		return p.String()
	}
	return a.String()
}

// OnRoute matches requests whose route template is one of routes.
func OnRoute(routes ...string) func(Request) bool {
	return func(r Request) bool { return slices.Contains(routes, r.Route) }
}

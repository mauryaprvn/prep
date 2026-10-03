package ratelimiter

import (
	"errors"
	"net/http"
	"net/netip"
	"strconv"
	"strings"
	"time"
)

// Middleware runs the Limiter before the next handler.
type Middleware struct {
	Limiter *Limiter
	Build   func(*http.Request) Request // reads route, API key, tenant, client IP and cost
}

func (m Middleware) Wrap(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		d, err := m.Limiter.Allow(m.Build(r))
		writeHeaders(w.Header(), d)
		switch {
		case errors.Is(err, ErrUnavailable): // a fail-closed rule lost its store
			http.Error(w, "rate limiter unavailable", http.StatusServiceUnavailable)
		case err != nil: // ErrCostTooHigh or ErrInvalidCost: a retry cannot pass
			http.Error(w, err.Error(), http.StatusBadRequest)
		case !d.Allowed:
			http.Error(w, "rate limit exceeded", http.StatusTooManyRequests)
		default:
			next.ServeHTTP(w, r)
		}
	})
}

func writeHeaders(h http.Header, d Decision) {
	if d.Limit > 0 {
		h.Set("X-RateLimit-Limit", strconv.FormatInt(d.Limit, 10))
		h.Set("X-RateLimit-Remaining", strconv.FormatInt(max(0, d.Remaining), 10))
	}
	if !d.Allowed && d.RetryAfter > 0 {
		// Retry-After holds whole seconds. Round up: a client that retries early gets another 429.
		secs := (d.RetryAfter + time.Second - 1) / time.Second
		h.Set("Retry-After", strconv.FormatInt(int64(secs), 10))
	}
}

// ClientIP returns the address of the caller. It reads X-Forwarded-For only
// when the direct peer is a trusted proxy, and it reads the header from the
// right. Each proxy appends the address it got the request from, so the
// left entries are whatever the client wrote.
func ClientIP(r *http.Request, trusted []netip.Prefix) string {
	peer, err := netip.ParseAddrPort(r.RemoteAddr)
	if err != nil {
		return ""
	}
	addr := peer.Addr().Unmap()
	if !isTrusted(addr, trusted) {
		return addr.String() // a direct client: its header means nothing
	}
	hops := strings.Split(strings.Join(r.Header.Values("X-Forwarded-For"), ","), ",")
	for i := len(hops) - 1; i >= 0; i-- {
		a, err := netip.ParseAddr(strings.TrimSpace(hops[i]))
		if err != nil {
			break // entries left of a bad entry cannot be trusted
		}
		addr = a.Unmap()
		if !isTrusted(addr, trusted) {
			return addr.String()
		}
	}
	return addr.String()
}

func isTrusted(a netip.Addr, trusted []netip.Prefix) bool {
	for _, p := range trusted {
		if p.Contains(a) {
			return true
		}
	}
	return false
}

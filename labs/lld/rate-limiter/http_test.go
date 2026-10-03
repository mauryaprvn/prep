package ratelimiter

import (
	"net/http"
	"net/http/httptest"
	"net/netip"
	"testing"
	"time"
)

var trusted = []netip.Prefix{netip.MustParsePrefix("10.0.0.0/8")} // our load balancers

func TestMiddleware(t *testing.T) {
	a := newAcme(t)
	c := newClock()
	l := must(NewLimiter(a.rules, c.now, nil))
	h := Middleware{Limiter: l, Build: func(r *http.Request) Request {
		cost := int64(1)
		if r.URL.Path == "/v1/search" {
			cost = 5
		}
		return Request{Route: r.URL.Path, Method: r.Method, APIKey: r.Header.Get("X-API-Key"),
			Tenant: "acme", IP: ClientIP(r, trusted), Cost: cost}
	}}.Wrap(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {}))

	send := func() *httptest.ResponseRecorder {
		r := httptest.NewRequest("GET", "/v1/search", nil)
		r.Header.Set("X-API-Key", "k1")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		return w
	}
	want := func(w *httptest.ResponseRecorder, code int, remaining, retry string) {
		t.Helper()
		if w.Code != code || w.Header().Get("X-RateLimit-Limit") != "10" ||
			w.Header().Get("X-RateLimit-Remaining") != remaining || w.Header().Get("Retry-After") != retry {
			t.Fatalf("got %d %v", w.Code, w.Header())
		}
	}
	want(send(), 200, "5", "")
	want(send(), 200, "0", "")
	c.advance(730 * ms)         // 3 tokens back; 5 are needed; the wait is 270 ms
	want(send(), 429, "3", "1") // 270 ms rounds up to 1 s
	c.advance(time.Second)      // at 1.730 the bucket holds 8; the search leaves 3
	want(send(), 200, "3", "")
}

func TestClientIP(t *testing.T) {
	for _, c := range []struct {
		name, peer, xff, want string
	}{
		{"direct client, no header", "203.0.113.7:51000", "", "203.0.113.7"},
		{"direct client writes the header", "203.0.113.7:51000", "1.2.3.4", "203.0.113.7"},
		{"behind our proxy", "10.0.0.2:443", "203.0.113.7", "203.0.113.7"},
		{"behind our proxy, client wrote a fake entry", "10.0.0.2:443", "1.2.3.4, 203.0.113.7", "203.0.113.7"},
		{"two of our proxies", "10.0.0.2:443", "203.0.113.7, 10.0.0.9", "203.0.113.7"},
		{"bad entry", "10.0.0.2:443", "1.2.3.4, junk, 10.0.0.9", "10.0.0.9"},
		{"IPv4 in IPv6 form", "[::ffff:203.0.113.7]:51000", "", "203.0.113.7"},
	} {
		r := httptest.NewRequest("GET", "/", nil)
		r.RemoteAddr = c.peer
		if c.xff != "" {
			r.Header.Set("X-Forwarded-For", c.xff)
		}
		if got := ClientIP(r, trusted); got != c.want {
			t.Fatalf("%s: got %s, want %s", c.name, got, c.want)
		}
	}
}

func TestByIPGroupsIPv6By64(t *testing.T) {
	a := ByIP(Request{IP: "2001:db8:1:2:aaaa::1"})
	b := ByIP(Request{IP: "2001:db8:1:2:ffff::9"})
	if a != b || a != "2001:db8:1:2::/64" {
		t.Fatalf("got %s and %s", a, b)
	}
	if got := ByIP(Request{IP: "203.0.113.7"}); got != "203.0.113.7" {
		t.Fatalf("got %s", got)
	}
}

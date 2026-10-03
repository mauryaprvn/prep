package urlshortener

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func do(t *testing.T, h http.Handler, method, path, user, body string) *httptest.ResponseRecorder {
	t.Helper()
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	if user != "" {
		r.Header.Set("X-User", user)
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	return w
}

func TestHTTP(t *testing.T) {
	w := setup(t)
	h := API{w.s}.Routes()

	res := do(t, h, "POST", "/links", "alice", `{"url":"`+post+`"}`)
	if res.Code != http.StatusCreated {
		t.Fatalf("create: %d %s", res.Code, res.Body)
	}
	var out map[string]string
	json.NewDecoder(res.Body).Decode(&out)
	if out["code"] != "ZiKOg2Q" || out["short_url"] != "https://s.example/ZiKOg2Q" {
		t.Fatalf("create body %v", out)
	}

	res = do(t, h, "GET", "/ZiKOg2Q", "", "")
	if res.Code != http.StatusFound || res.Header().Get("Location") != post {
		t.Fatalf("redirect: %d %q", res.Code, res.Header().Get("Location"))
	}

	cases := []struct {
		method, path, user, body string
		want                     int
	}{
		{"POST", "/links", "bob", `{"url":"javascript:alert(1)"}`, 400},
		{"POST", "/links", "bob", `{"url":"` + flyer + `","alias":"go-tips"}`, 201},
		{"POST", "/links", "carol", `{"url":"` + launch + `","alias":"go-tips"}`, 409},
		{"POST", "/links", "carol", `{"url":"` + launch + `","ttl_seconds":60}`, 201},
		{"POST", "/links", "carol", `not json`, 400},
		{"GET", "/nope123", "", "", 404},
		{"DELETE", "/links/go-tips", "carol", "", 403},
		{"DELETE", "/links/go-tips", "bob", "", 204},
		{"GET", "/go-tips", "", "", 410},
	}
	for _, c := range cases {
		if res := do(t, h, c.method, c.path, c.user, c.body); res.Code != c.want {
			t.Errorf("%s %s: got %d, want %d (%s)", c.method, c.path, res.Code, c.want, res.Body)
		}
	}

	w.clock.advance(time.Minute) // Carol's 60-second link
	if res := do(t, h, "GET", "/BCtC8qL", "", ""); res.Code != http.StatusGone {
		t.Fatalf("expired: %d", res.Code)
	}
}

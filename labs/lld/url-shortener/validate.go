package urlshortener

import (
	"net/url"
	"strings"
)

// MaxURLLen is the longest long URL we store: a common safe limit for
// browsers and proxies.
const MaxURLLen = 2048

// normalizeURL checks a long URL and returns it in one canonical form.
// ownHost is the host of the short links, such as "s.example".
func normalizeURL(raw, ownHost string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" || len(raw) > MaxURLLen { // 2048
		return "", ErrInvalidURL
	}
	u, err := url.Parse(raw)
	if err != nil {
		return "", ErrInvalidURL
	}
	u.Scheme = strings.ToLower(u.Scheme)
	if u.Scheme != "http" && u.Scheme != "https" { // javascript:, data:, file:
		return "", ErrInvalidURL
	}
	if u.Host == "" || u.User != nil { // https://bank.example@evil.example hides the real host
		return "", ErrInvalidURL
	}
	u.Host = strings.ToLower(u.Host)
	if u.Hostname() == ownHost { // a short link to a short link can loop
		return "", ErrInvalidURL
	}
	return u.String(), nil
}

// reserved holds paths that the HTTP server uses. An alias cannot take them.
var reserved = map[string]bool{"admin": true, "links": true, "health": true, "static": true, "login": true}

// checkAlias accepts 4 to 32 characters from [0-9a-zA-Z_-] that are not a reserved path.
func checkAlias(a Code) error {
	if len(a) < 4 || len(a) > 32 || reserved[strings.ToLower(string(a))] {
		return ErrInvalidAlias
	}
	for i := 0; i < len(a); i++ {
		if c := a[i]; !isBase62(c) && c != '-' && c != '_' {
			return ErrInvalidAlias
		}
	}
	return nil
}

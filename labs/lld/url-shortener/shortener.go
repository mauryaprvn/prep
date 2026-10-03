package urlshortener

import (
	"errors"
	"net/url"
	"time"
)

// ClickRecorder is called by Shortener.Resolve; implemented by ClickCounter.
// Record must not wait for I/O: it runs on every redirect.
type ClickRecorder interface {
	Record(c Code)
}

// Config is fixed when the Shortener starts.
type Config struct {
	BaseURL    string // "https://s.example/"
	MaxRetries int    // tries for a generated code before ErrExhausted
}

// Shortener validates input, picks a code, and applies status rules.
// It holds no mutable state of its own, so any number of goroutines can call it.
type Shortener struct {
	cfg    Config
	host   string // "s.example": a long URL to this host is rejected
	links  LinkStore
	gen    Generator
	clicks ClickRecorder
	now    func() time.Time
}

func New(cfg Config, links LinkStore, gen Generator, clicks ClickRecorder, now func() time.Time) (*Shortener, error) {
	u, err := url.Parse(cfg.BaseURL)
	if err != nil || u.Host == "" {
		return nil, ErrInvalidURL
	}
	if cfg.MaxRetries <= 0 {
		cfg.MaxRetries = 5
	}
	return &Shortener{cfg: cfg, host: u.Hostname(), links: links, gen: gen, clicks: clicks, now: now}, nil
}

// Create saves a new link and returns it.
func (s *Shortener) Create(req CreateRequest) (Link, error) {
	long, err := normalizeURL(req.LongURL, s.host)
	if err != nil {
		return Link{}, err
	}
	if req.TTL < 0 {
		return Link{}, ErrInvalidTTL
	}
	l := Link{LongURL: long, Owner: req.Owner, CreatedAt: s.now(), Status: Active}
	if req.TTL > 0 {
		l.ExpiresAt = l.CreatedAt.Add(req.TTL)
	}

	if req.Alias != "" {
		if err := checkAlias(req.Alias); err != nil {
			return Link{}, err
		}
		l.Code = req.Alias
		err := s.links.Insert(l)
		// Case 5: the user chose this code. Never pick another one.
		if errors.Is(err, ErrCodeTaken) {
			return Link{}, ErrAliasTaken
		}
		// Case 4
		return l, err
	}

	for range s.cfg.MaxRetries {
		code, err := s.gen.Next() // Case 1 and Case 2 run inside Next
		if err != nil {
			return Link{}, err
		}
		l.Code = code
		err = s.links.Insert(l)
		if !errors.Is(err, ErrCodeTaken) {
			return l, err // nil on success
		}
		// Case 3: an alias or an earlier random code holds it. Try the next code.
	}
	return Link{}, ErrExhausted
}

// Resolve returns the long URL for a code and counts one click.
func (s *Shortener) Resolve(c Code) (string, error) {
	l, err := s.links.Get(c)
	if err != nil {
		return "", err
	}
	if l.StatusAt(s.now()) != Active {
		return "", ErrGone
	}
	s.clicks.Record(c)
	return l.LongURL, nil
}

// Delete marks the link Deleted. Only the owner can delete. The code stays
// taken, so no later Create can point it at a new URL.
func (s *Shortener) Delete(c Code, caller UserID) error {
	return s.links.Update(c, func(l *Link) error {
		if caller == "" || l.Owner != caller { // an anonymous link has no owner who can delete it
			return ErrForbidden
		}
		l.Status = Deleted // a second Delete changes nothing
		return nil
	})
}

// Disable blocks an Active link, for example after an abuse report. Admin only.
func (s *Shortener) Disable(c Code) error {
	return s.links.Update(c, func(l *Link) error {
		if l.Status == Deleted {
			return ErrGone
		}
		l.Status = Disabled
		return nil
	})
}

// Restore makes a Disabled link Active again. Admin only.
// A restored link past its ExpiresAt reads as Expired.
func (s *Shortener) Restore(c Code) error {
	return s.links.Update(c, func(l *Link) error {
		if l.Status == Deleted {
			return ErrGone // a deleted link never comes back
		}
		l.Status = Active
		return nil
	})
}

// ShortURL returns the full short URL for a code.
func (s *Shortener) ShortURL(c Code) string { return s.cfg.BaseURL + string(c) }

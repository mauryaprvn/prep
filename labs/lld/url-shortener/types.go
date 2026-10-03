package urlshortener

import (
	"errors"
	"time"
)

// Code is the path part of a short URL, such as "ZiKOg2Q". Codes are case-sensitive.
type Code string

// UserID identifies the owner of a link. Authentication runs before the Shortener.
type UserID string

// Status is the status of a link. Active, Disabled and Deleted are stored.
// Expired is never stored: Link.StatusAt computes it from ExpiresAt.
type Status int

const (
	Active   Status = iota
	Disabled        // an admin blocked the link, for example after an abuse report
	Deleted         // the owner deleted the link; the code stays taken forever
	Expired         // computed on read; never stored
)

func (s Status) String() string {
	return [...]string{"Active", "Disabled", "Deleted", "Expired"}[s]
}

// Link maps one code to one long URL. Code, LongURL, Owner, CreatedAt and
// ExpiresAt never change after LinkStore.Insert. Only Status changes.
type Link struct {
	Code      Code
	LongURL   string
	Owner     UserID
	CreatedAt time.Time
	ExpiresAt time.Time // zero: the link never expires
	Status    Status
}

// StatusAt returns the status a reader sees at time now.
func (l Link) StatusAt(now time.Time) Status {
	if l.Status == Active && !l.ExpiresAt.IsZero() && !now.Before(l.ExpiresAt) {
		return Expired
	}
	return l.Status
}

// CreateRequest is the input of Shortener.Create.
type CreateRequest struct {
	LongURL string
	Owner   UserID
	Alias   Code          // empty: generate a code
	TTL     time.Duration // zero: the link never expires
}

var (
	ErrInvalidURL   = errors.New("invalid long URL")
	ErrInvalidAlias = errors.New("invalid alias")
	ErrInvalidTTL   = errors.New("negative TTL")
	ErrCodeTaken    = errors.New("code already taken")  // from LinkStore.Insert
	ErrAliasTaken   = errors.New("alias already taken") // to the caller of Create
	ErrNotFound     = errors.New("link not found")
	ErrGone         = errors.New("link expired, disabled or deleted")
	ErrForbidden    = errors.New("caller does not own the link")
	ErrExhausted    = errors.New("no free code") // retries used up, or the counter reached Space
)

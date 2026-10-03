package urlshortener

import (
	"encoding/json"
	"errors"
	"net/http"
	"time"
)

// API adapts HTTP requests to Shortener calls. Authentication runs before
// it and puts the user ID in the X-User header.
type API struct{ S *Shortener }

func (a API) Routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /links", a.create)
	mux.HandleFunc("DELETE /links/{code}", a.delete)
	mux.HandleFunc("GET /{code}", a.redirect)
	return mux
}

type createBody struct {
	URL        string `json:"url"`
	Alias      string `json:"alias,omitempty"`
	TTLSeconds int64  `json:"ttl_seconds,omitempty"`
}

func (a API) create(w http.ResponseWriter, r *http.Request) {
	var b createBody
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<10)).Decode(&b); err != nil {
		http.Error(w, "bad JSON", http.StatusBadRequest)
		return
	}
	l, err := a.S.Create(CreateRequest{LongURL: b.URL, Owner: UserID(r.Header.Get("X-User")),
		Alias: Code(b.Alias), TTL: time.Duration(b.TTLSeconds) * time.Second})
	if err != nil {
		http.Error(w, err.Error(), statusFor(err))
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusCreated)
	json.NewEncoder(w).Encode(map[string]string{"code": string(l.Code), "short_url": a.S.ShortURL(l.Code)})
}

func (a API) redirect(w http.ResponseWriter, r *http.Request) {
	long, err := a.S.Resolve(Code(r.PathValue("code")))
	if err != nil {
		http.Error(w, err.Error(), statusFor(err))
		return
	}
	// 302, not 301: a browser caches a 301 and stops asking, so later clicks
	// are not counted and a Delete or Disable never reaches that browser.
	w.Header().Set("Cache-Control", "private, max-age=0")
	http.Redirect(w, r, long, http.StatusFound)
}

func (a API) delete(w http.ResponseWriter, r *http.Request) {
	err := a.S.Delete(Code(r.PathValue("code")), UserID(r.Header.Get("X-User")))
	if err != nil {
		http.Error(w, err.Error(), statusFor(err))
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

// statusFor maps a Shortener error to an HTTP status.
func statusFor(err error) int {
	switch {
	case errors.Is(err, ErrInvalidURL), errors.Is(err, ErrInvalidAlias), errors.Is(err, ErrInvalidTTL):
		return http.StatusBadRequest // 400
	case errors.Is(err, ErrForbidden):
		return http.StatusForbidden // 403
	case errors.Is(err, ErrNotFound):
		return http.StatusNotFound // 404
	case errors.Is(err, ErrAliasTaken):
		return http.StatusConflict // 409
	case errors.Is(err, ErrGone):
		return http.StatusGone // 410
	case errors.Is(err, ErrExhausted):
		return http.StatusServiceUnavailable // 503
	default:
		return http.StatusInternalServerError
	}
}

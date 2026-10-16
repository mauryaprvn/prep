package library

import (
	"sort"
	"strings"
	"sync"
	"unicode"
)

// IndexCatalog is an inverted index: each lower-case word of a title, an
// author or a subject maps to the books that contain it. It holds catalog
// data only. Copy counts change on every loan, so Library reads them from
// the book at search time.
type IndexCatalog struct {
	mu    sync.RWMutex
	index map[string]map[ISBN]bool
	title map[ISBN]string
}

func NewIndexCatalog() *IndexCatalog {
	return &IndexCatalog{index: make(map[string]map[ISBN]bool), title: make(map[ISBN]string)}
}

func words(s string) []string {
	return strings.FieldsFunc(strings.ToLower(s), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsDigit(r)
	})
}

func (c *IndexCatalog) Add(info BookInfo) {
	text := info.Title + " " + strings.Join(info.Authors, " ") + " " + strings.Join(info.Subjects, " ")
	c.mu.Lock()
	defer c.mu.Unlock()
	c.title[info.ISBN] = info.Title
	for _, w := range words(text) {
		if c.index[w] == nil {
			c.index[w] = make(map[ISBN]bool)
		}
		c.index[w][info.ISBN] = true
	}
}

// Search returns the books that contain every word of the query, ordered by title.
func (c *IndexCatalog) Search(query string) []ISBN {
	ws := words(query)
	if len(ws) == 0 {
		return nil
	}
	c.mu.RLock()
	defer c.mu.RUnlock()
	var out []ISBN
	for isbn := range c.index[ws[0]] {
		all := true
		for _, w := range ws[1:] {
			if !c.index[w][isbn] {
				all = false
				break
			}
		}
		if all {
			out = append(out, isbn)
		}
	}
	sort.Slice(out, func(i, j int) bool { return c.title[out[i]] < c.title[out[j]] })
	return out
}

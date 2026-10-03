package ridehailing

import (
	"math"
	"sort"
	"sync"
)

// Grid cuts the city into square cells of Size meters. Immutable.
type Grid struct{ Size int }

// Cell is one grid square. Cell{0, 0} holds X and Y in [0, Size). Immutable.
type Cell struct{ X, Y int }

// CellOf returns the cell that holds p. It rounds down, also for negative values.
func (g Grid) CellOf(p Point) Cell {
	return Cell{floorDiv(p.X, g.Size), floorDiv(p.Y, g.Size)}
}

// floorDiv rounds toward minus infinity. Go's / rounds toward zero, so -1/1000
// is 0, and cell 0 would hold X from -999 to 999.
func floorDiv(a, b int) int {
	q := a / b
	if a%b != 0 && (a < 0) != (b < 0) {
		q--
	}
	return q
}

// ring returns the 8r cells at Chebyshev distance r from c. Ring 0 is c.
func ring(c Cell, r int) []Cell {
	if r == 0 {
		return []Cell{c}
	}
	cells := make([]Cell, 0, 8*r)
	for dx := -r; dx <= r; dx++ {
		cells = append(cells, Cell{c.X + dx, c.Y - r}, Cell{c.X + dx, c.Y + r})
	}
	for dy := -r + 1; dy <= r-1; dy++ {
		cells = append(cells, Cell{c.X - r, c.Y + dy}, Cell{c.X + r, c.Y + dy})
	}
	return cells
}

func dist(a, b Point) float64 {
	return math.Hypot(float64(a.X-b.X), float64(a.Y-b.Y))
}

type gridEntry struct {
	at        Point
	vehicle   VehicleType
	available bool
}

// GridIndex holds the last position of every online driver, by cell.
// RideService may hold its own lock when it calls GridIndex. GridIndex never
// calls RideService, so the two locks cannot deadlock.
type GridIndex struct {
	mu      sync.RWMutex
	grid    Grid
	maxRing int
	cells   map[Cell]map[DriverID]gridEntry
	where   map[DriverID]Cell
}

func NewGridIndex(g Grid, maxRing int) *GridIndex {
	return &GridIndex{grid: g, maxRing: maxRing,
		cells: make(map[Cell]map[DriverID]gridEntry), where: make(map[DriverID]Cell)}
}

func (x *GridIndex) Upsert(id DriverID, v VehicleType, at Point, available bool) {
	x.mu.Lock()
	defer x.mu.Unlock()
	c := x.grid.CellOf(at)
	if old, ok := x.where[id]; ok && old != c {
		x.drop(id, old)
	}
	if x.cells[c] == nil {
		x.cells[c] = make(map[DriverID]gridEntry)
	}
	x.cells[c][id] = gridEntry{at, v, available}
	x.where[id] = c
}

func (x *GridIndex) Remove(id DriverID) {
	x.mu.Lock()
	defer x.mu.Unlock()
	if c, ok := x.where[id]; ok {
		x.drop(id, c)
		delete(x.where, id)
	}
}

func (x *GridIndex) drop(id DriverID, c Cell) {
	delete(x.cells[c], id)
	if len(x.cells[c]) == 0 {
		delete(x.cells, c)
	}
}

// Nearby scans rings of cells around the pickup. It stops when no cell outside
// the scanned rings can hold a driver nearer than the k-th one found.
func (x *GridIndex) Nearby(at Point, v VehicleType, k int) []Spot {
	if k <= 0 {
		return nil
	}
	x.mu.RLock()
	defer x.mu.RUnlock()
	center := x.grid.CellOf(at)
	var found []Spot
	for r := 0; r <= x.maxRing; r++ {
		for _, c := range ring(center, r) {
			for id, e := range x.cells[c] {
				if e.available && e.vehicle == v {
					found = append(found, Spot{id, e.at, dist(at, e.at)})
				}
			}
		}
		sortSpots(found)
		// Every cell outside rings 0..r is at least r*Size meters from the pickup.
		if len(found) >= k && found[k-1].Meters <= float64(r*x.grid.Size) {
			return found[:k] // Case 1: the k nearest are final
		}
		// Case 2: fewer than k so far, or ring r+1 can hold a nearer driver
	}
	return found[:min(k, len(found))] // Case 3: the ring limit; can be fewer than k
}

func sortSpots(s []Spot) {
	sort.Slice(s, func(i, j int) bool {
		if s[i].Meters != s[j].Meters {
			return s[i].Meters < s[j].Meters
		}
		return s[i].Driver < s[j].Driver
	})
}

package parkinglot

import (
	"container/heap"
	"sort"
)

// NearestFit gives each vehicle the nearest free spot of the smallest size
// that fits. It keeps one min-heap of free spots for each size, ordered by Rank.
// It is not safe for concurrent use: Lot calls it under its lock.
type NearestFit struct {
	free   [numSizes]spotHeap
	known  map[SpotID]bool
	isFree map[SpotID]bool
	counts map[floorSize]int
}

type floorSize struct {
	floor int
	size  SpotSize
}

func NewNearestFit(spots []Spot) *NearestFit {
	a := &NearestFit{
		known:  make(map[SpotID]bool),
		isFree: make(map[SpotID]bool),
		counts: make(map[floorSize]int),
	}
	for _, s := range spots {
		if a.known[s.ID] {
			continue // the same ID twice in the layout
		}
		a.known[s.ID] = true
		a.isFree[s.ID] = true
		a.counts[floorSize{s.Floor, s.Size}]++
		a.free[s.Size] = append(a.free[s.Size], s)
	}
	for i := range a.free {
		heap.Init(&a.free[i])
	}
	return a
}

// Take removes and returns the nearest free spot of the smallest size that fits v.
func (a *NearestFit) Take(v VehicleType) (Spot, bool) {
	for size := minSize[v]; size < numSizes; size++ {
		h := &a.free[size]
		if h.Len() == 0 {
			continue // Case 2: no free spot of this size; try the next size up
		}
		s := heap.Pop(h).(Spot) // Case 1: the nearest free spot of the smallest size
		a.isFree[s.ID] = false
		a.counts[floorSize{s.Floor, s.Size}]--
		return s, true
	}
	return Spot{}, false // Case 3: no size that fits has a free spot
}

// Release puts s back in the heap of its own size.
// A spot that is unknown or already free is ignored, so no spot is in a heap twice.
func (a *NearestFit) Release(s Spot) { // Case 4
	if !a.known[s.ID] || a.isFree[s.ID] {
		return
	}
	a.isFree[s.ID] = true
	a.counts[floorSize{s.Floor, s.Size}]++
	heap.Push(&a.free[s.Size], s)
}

// Free returns the free spots per floor and size, by floor, then size.
func (a *NearestFit) Free() []Count {
	out := make([]Count, 0, len(a.counts))
	for k, n := range a.counts {
		out = append(out, Count{Floor: k.floor, Size: k.size, Free: n})
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Floor != out[j].Floor {
			return out[i].Floor < out[j].Floor
		}
		return out[i].Size < out[j].Size
	})
	return out
}

// spotHeap is a min-heap of spots by Rank, then ID.
type spotHeap []Spot

func (h spotHeap) Len() int { return len(h) }
func (h spotHeap) Less(i, j int) bool {
	if h[i].Rank != h[j].Rank {
		return h[i].Rank < h[j].Rank
	}
	return h[i].ID < h[j].ID
}
func (h spotHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *spotHeap) Push(x any)   { *h = append(*h, x.(Spot)) }
func (h *spotHeap) Pop() any {
	old := *h
	s := old[len(old)-1]
	*h = old[:len(old)-1]
	return s
}

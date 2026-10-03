package ridehailing

import (
	"sort"
	"time"
)

// NearestETA ranks drivers by drive time to the pickup. The index finds the K
// nearest drivers by straight line; the maps service gives each drive time.
type NearestETA struct {
	Index  DriverIndex
	Routes RouteEstimator
	K      int     // drivers to send to the maps service
	Speed  float64 // meters per second; used when the maps service fails
}

func (m NearestETA) Rank(pickup Point, v VehicleType, skip map[DriverID]bool) []Candidate {
	var out []Candidate
	for _, s := range m.Index.Nearby(pickup, v, m.K+len(skip)) {
		if skip[s.Driver] {
			continue
		}
		eta := time.Duration(s.Meters / m.Speed * float64(time.Second))
		if r, err := m.Routes.Estimate(s.At, pickup); err == nil {
			eta = r.Duration
		}
		out = append(out, Candidate{s.Driver, eta})
		if len(out) == m.K {
			break
		}
	}
	// Case 4: straight-line order is not drive-time order
	sort.Slice(out, func(i, j int) bool {
		if out[i].ETA != out[j].ETA {
			return out[i].ETA < out[j].ETA
		}
		return out[i].Driver < out[j].Driver
	})
	return out
}

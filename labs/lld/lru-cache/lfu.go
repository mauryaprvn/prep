package lrucache

// LFU evicts the key with the lowest frequency. Keys with the same frequency
// sit in one bucket, and each bucket is an LRU, so a tie goes to the least
// recent key. LFU is the follow-up: the only new type, and it writes no list code.
type LFU[K comparable] struct {
	freq    map[K]int       // accesses of each key since it entered; Add counts as 1
	buckets map[int]*LRU[K] // frequency -> the keys with that frequency
	minFreq int             // lowest frequency in buckets; 0 means unknown
}

func NewLFU[K comparable]() *LFU[K] {
	return &LFU[K]{freq: make(map[K]int), buckets: make(map[int]*LRU[K])}
}

func (f *LFU[K]) Add(key K) {
	f.freq[key] = 1
	f.bucket(1).Add(key)
	f.minFreq = 1 // a new key always has the lowest frequency
}

func (f *LFU[K]) Access(key K) {
	n := f.freq[key]
	f.take(key, n)
	if f.minFreq == n && f.buckets[n] == nil {
		f.minFreq = n + 1 // no key is below n, and this key is now at n+1
	}
	f.freq[key] = n + 1
	f.bucket(n + 1).Add(key)
}

func (f *LFU[K]) Remove(key K) {
	n := f.freq[key]
	delete(f.freq, key)
	f.take(key, n)
	if f.minFreq == n && f.buckets[n] == nil {
		f.minFreq = 0 // the next lowest frequency can be anything above n
	}
}

func (f *LFU[K]) Evict() (K, bool) {
	if f.minFreq == 0 {
		f.minFreq = f.lowest()
	}
	b, ok := f.buckets[f.minFreq]
	if !ok {
		var zero K
		return zero, false
	}
	key, _ := b.Oldest() // the least recent key among the least frequent
	f.Remove(key)
	return key, true
}

// take removes key from the bucket for frequency n and drops the bucket when it is empty.
func (f *LFU[K]) take(key K, n int) {
	b := f.buckets[n]
	b.Remove(key)
	if b.Len() == 0 {
		delete(f.buckets, n)
	}
}

func (f *LFU[K]) bucket(n int) *LRU[K] {
	b, ok := f.buckets[n]
	if !ok {
		b = NewLRU[K]()
		f.buckets[n] = b
	}
	return b
}

// lowest scans the buckets in O(number of buckets). Cache.Put never reaches
// it: Put calls Evict only when the cache is full, and an Add, which sets
// minFreq to 1, always runs between a Remove or an Evict and the next Evict.
// A caller that evicts twice in a row, such as a shrink, pays for the scan.
func (f *LFU[K]) lowest() int {
	low := 0
	for n := range f.buckets {
		if low == 0 || n < low {
			low = n
		}
	}
	return low
}

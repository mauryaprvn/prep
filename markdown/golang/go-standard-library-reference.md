# Go Standard Library Reference for DSA and LLD

Go 1.26. A tag such as (1.23) marks the release that added a call; check an online judge's Go version before you use a tagged call.

Deeper notes: [slices](golang-slices-staff-cheat-sheet.md), [streaming with io](streaming-in-go.md), [concurrency](concurrency-deep-dive.md), [generics](golang-generics-tutorial.md), [heaps](../dsa/priority-queue.md).

## Builtins and language forms

| Call | Result and notes |
| --- | --- |
| `len(x)`, `cap(x)` | `len` of a string counts bytes, not characters. `len` of a nil slice, map or channel is 0. |
| `make([]T, n)`, `make([]T, 0, n)` | Length `n` with zero values, or empty with room for `n` appends. |
| `make(map[K]V, hint)`, `make(chan T, buf)` | The map hint presizes buckets; it is not a limit. |
| `new(T)`, `new(expr)` (1.26) | Pointer to a zero `T`, or to a copy of `expr`: `Age: new(30)` fills an optional `*int` field. |
| `append(s, x)`, `append(a, b...)` | Returns the new slice header. Always assign the result. |
| `copy(dst, src)` | Copies `min(len(dst), len(src))` elements and returns that count. |
| `delete(m, k)` | No-op when the key is missing or the map is nil. |
| `clear(m)`, `clear(s)` (1.21) | Empties a map; zeroes every element of a slice without changing its length. |
| `min(a, b, c)`, `max(...)` (1.21) | Any ordered type, strings included. |
| `close(ch)` | Receivers drain the buffer, then get the zero value with `ok == false`. |
| `panic(v)`, `recover()` | `recover` returns non-nil only inside a deferred function. |

| Form | Meaning |
| --- | --- |
| `for i := range n` (1.22) | `i` runs from 0 to `n-1`. |
| `for i, r := range s` | `i` is a byte offset, `r` is a rune. |
| `v, ok := m[k]` / `v, ok := <-ch` / `t, ok := x.(T)` | Comma-ok: missing key, closed channel, failed assertion. |
| `switch v := x.(type)` | Type switch; `v` has the matched type in each case. |
| `for cond { }` / `for { }` | Go's only loop keyword covers while and infinite loops. |
| Map key `[2]int`, `struct{ r, c int }`, `[26]int` | Arrays and structs of comparable fields are comparable. Slices, maps and funcs are not. |

> [!WARNING]
> Integer overflow wraps silently, and `int` is 64 bits on amd64 and arm64. Check `a > math.MaxInt-b` before `a + b` when the inputs can reach that range.

## Collections built from slices and maps

The standard library has no stack, queue, set or ordered map type. These forms replace them.

| Need | Go form |
| --- | --- |
| Stack | push `st = append(st, x)`; pop `x := st[len(st)-1]; st = st[:len(st)-1]` |
| Queue (BFS) | push `q = append(q, x)`; pop `x := q[0]; q = q[1:]` |
| Deque, monotonic window | slice with pops from both ends, or `container/list` |
| Set | `seen := map[T]struct{}{}`; `seen[x] = struct{}{}`; `_, ok := seen[x]` |
| Counter | `cnt := map[T]int{}`; `cnt[x]++` works on a missing key |
| Fixed alphabet counter | `var freq [26]int`; `freq[s[i]-'a']++`; usable as a map key to group anagrams |
| Memo over two indexes | `memo := map[[2]int]int{}` or a 2D slice filled with `-1` |
| Adjacency list | `adj := make([][]int, n)`; `adj[u] = append(adj[u], v)` |
| Priority queue | `container/heap` (below) |
| Ordered map, TreeMap | Not in the standard library. Use a sorted slice with `slices.BinarySearch` and `slices.Insert` (O(n) insert), a heap with lazy deletion, or write a treap or skip list. |

A grid needs every row allocated:

```go
grid := make([][]int, rows) // rows are nil until the loop runs
for r := range grid {
	grid[r] = make([]int, cols)
}

dirs := [4][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}
for _, d := range dirs {
	nr, nc := r+d[0], c+d[1]
	if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
		continue
	}
	// visit grid[nr][nc]
}
```

> [!NOTE]
> `q = q[1:]` keeps the popped elements in the backing array until the next reallocation. That is fine for one BFS; a long-lived queue in a service should use a ring buffer or reset the slice when it empties.

## Sorting and searching: slices, sort, cmp

| Call | Result and notes |
| --- | --- |
| `slices.Sort(s)` | Ascending, in place, not stable. |
| `slices.SortFunc(s, func(a, b T) int)` | Comparator returns negative, zero or positive. Build it with `cmp.Compare`. |
| `slices.SortStableFunc(s, cmp)` | Keeps the input order of equal elements. |
| `slices.BinarySearch(s, x)` | `(i, found)`: `i` is the first index with `s[i] >= x` (lower bound). |
| `slices.BinarySearchFunc(s, target, cmp)` | Same on a slice of structs, keyed by `cmp(elem, target)`. |
| `slices.Contains`, `slices.Index`, `slices.IndexFunc`, `slices.ContainsFunc` | Linear scans. |
| `slices.Min(s)`, `slices.Max(s)` | Panic on an empty slice. `MinFunc` and `MaxFunc` take a comparator. |
| `slices.Reverse(s)` | In place. |
| `slices.Equal(a, b)` | Element-wise `==`. |
| `slices.Insert(s, i, v...)`, `slices.Delete(s, i, j)` | O(n) shifts; return the new slice. `Delete` zeroes the vacated tail (1.22). |
| `slices.Compact(s)` | Drops consecutive duplicates; sort first to dedupe. |
| `slices.Clone(s)`, `slices.Concat(a, b)` (1.22) | New backing array. |
| `slices.Repeat([]int{-1}, n)` (1.23) | A DP row prefilled with `-1`. |
| `slices.Sorted(seq)`, `slices.Collect(seq)` (1.23) | Turn an iterator into a slice. |
| `slices.All`, `slices.Values`, `slices.Backward`, `slices.Chunk(s, k)` (1.23) | Iterators for `for range`. |
| `sort.Search(n, f)` | Smallest `i` in `[0, n)` with `f(i)` true, or `n`. `f` must be false then true. |
| `sort.Slice(s, less)`, `sort.SliceStable` | Older index-based API, still common in older answers. |
| `cmp.Compare(a, b)`, `cmp.Less(a, b)` | Three-way and boolean compare for any ordered type. |
| `cmp.Or(vals...)` (1.22) | First non-zero argument: chains sort keys, or picks a default (`cmp.Or(port, "8080")`). |
| `cmp.Ordered` | Constraint for generic code: ints, floats, strings. |

Sort by age descending, then name ascending:

```go
slices.SortFunc(people, func(a, b Person) int {
	return cmp.Or(
		cmp.Compare(b.Age, a.Age), // b before a: descending
		cmp.Compare(a.Name, b.Name),
	)
})
```

Lower bound, upper bound, and binary search on the answer:

```go
nums := []int{1, 3, 3, 5}
lo, found := slices.BinarySearch(nums, 3)                             // 1, true
hi := sort.Search(len(nums), func(i int) bool { return nums[i] > 3 }) // 3
count := hi - lo                                                      // 2 copies of 3

// Smallest speed k in [1, max] that eats all piles within h hours.
// hours(piles, k) sums ceil(p / k) over the piles.
k := 1 + sort.Search(slices.Max(piles), func(i int) bool { return hours(piles, i+1) <= h })
```

The last line is [LC 875 Koko Eating Bananas](https://leetcode.com/problems/koko-eating-bananas/). `sort.Search` tries indexes `0..n-1`, so the speed `i+1` covers `1..n`, and the `1 +` turns the found index back into a speed.

> [!WARNING]
> A comparator written as `return a - b` overflows near `math.MaxInt` and sorts wrongly without an error: `[MinInt+1, 5, MaxInt-1, -3]` comes out as `[5, MaxInt-1, MinInt+1, -3]`. Return `cmp.Compare(a, b)`.

## Maps

| Call | Result and notes |
| --- | --- |
| `maps.Keys(m)`, `maps.Values(m)` (1.23) | Iterators, not slices. `slices.Sorted(maps.Keys(m))` gives sorted keys. |
| `maps.All(m)`, `maps.Collect(seq2)` (1.23) | Iterate pairs; build a map from pairs. |
| `maps.Clone(m)` | Shallow copy. |
| `maps.Copy(dst, src)` | Overwrites keys in `dst`. |
| `maps.DeleteFunc(m, func(k K, v V) bool)` | Deletes matching entries. |
| `maps.Equal(a, b)` | Same keys and `==` values. |

- Range order over a map is random on every loop. Sort the keys before printing or comparing output.
- Reading a nil map returns zero values; writing to one panics.
- `m[k].Field = v` does not compile for struct values. Store pointers (`map[K]*T`) or copy, modify and store back.
- Deleting keys inside `for k := range m` is allowed.

> [!WARNING]
> Concurrent writes to a plain map crash the process with `fatal error: concurrent map writes`, which `recover` cannot catch. Guard the map with a mutex.

## Heaps and linked lists: container/heap, container/list

`container/heap` runs the sift logic over a type you define. Your `Push` and `Pop` only append to and remove from the end of the slice.

```go
type MinHeap []int

func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i] < h[j] } // > for a max-heap
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MinHeap) Pop() any {
	old := *h
	x := old[len(old)-1]
	*h = old[:len(old)-1]
	return x
}

h := &MinHeap{5, 2, 8}
heap.Init(h)           // O(n) heapify
heap.Push(h, 1)        // O(log n)
top := (*h)[0]         // peek: 1
x := heap.Pop(h).(int) // 1
```

![heap.Push calls your Push to append 1, then sifts it up to the root; heap.Pop swaps the root to the end, sifts down over the first three cells, then calls your Pop to remove and return 1](assets/go-standard-library-reference/heap-push-pop.svg)

| Call | Result and notes |
| --- | --- |
| `heap.Init(h)` | Heapify an existing slice in O(n). |
| `heap.Push(h, x)`, `heap.Pop(h)` | O(log n). `Pop` returns `any`; assert the type. |
| `heap.Fix(h, i)` | Restore order after you change the priority of element `i`. Needs an `index` field kept up to date in `Swap`. |
| `heap.Remove(h, i)` | Remove element `i` in O(log n). |

> [!WARNING]
> Call `heap.Push(h, x)` and `heap.Pop(h)`, never `h.Push(x)` or `h.Pop()`. The methods skip the sift, and the slice stops being a heap without any error.

`container/list` is a doubly linked list of `any` values. An LRU cache pairs it with a map from key to element:

```go
type entry struct{ key, val int }

type LRU struct {
	cap   int
	order *list.List            // front = most recently used
	items map[int]*list.Element // key -> node in order
}

func NewLRU(capacity int) *LRU {
	return &LRU{cap: capacity, order: list.New(), items: make(map[int]*list.Element)}
}

func (c *LRU) Get(key int) (int, bool) {
	e, ok := c.items[key]
	if !ok {
		return 0, false
	}
	c.order.MoveToFront(e)
	return e.Value.(*entry).val, true
}

func (c *LRU) Put(key, val int) {
	if e, ok := c.items[key]; ok {
		e.Value.(*entry).val = val
		c.order.MoveToFront(e)
		return
	}
	c.items[key] = c.order.PushFront(&entry{key, val})
	if c.order.Len() > c.cap {
		oldest := c.order.Back()
		c.order.Remove(oldest)
		delete(c.items, oldest.Value.(*entry).key)
	}
}
```

Other `list` calls: `PushBack`, `Front`, `Back`, `MoveToBack`, `InsertBefore`, `e.Next()`, `e.Prev()`, `Len`. Full design in [LRU cache LLD](../lld/lru-cache-lld.md).

## Text: strings, strconv, unicode, bytes

| Call | Result and notes |
| --- | --- |
| `strings.Fields(s)` | Splits on runs of whitespace and drops empty fields. |
| `strings.Split(s, sep)` | Keeps empty fields: `Split("a,,b", ",")` is `["a" "" "b"]`, and `Split("", ",")` is `[""]` (length 1). |
| `strings.SplitN(s, sep, n)`, `strings.Join(xs, sep)` | Split into at most `n` parts; join with a separator. |
| `strings.Cut(s, sep)` | `before, after, found`: parses `"key=value"` in one call. |
| `strings.CutPrefix(s, p)`, `CutSuffix` (1.20) | Remainder plus whether the prefix was there. |
| `strings.Contains`, `ContainsRune`, `ContainsAny`, `HasPrefix`, `HasSuffix` | Boolean tests. |
| `strings.Index`, `LastIndex`, `IndexByte`, `Count` | Byte offsets, `-1` when absent. |
| `strings.TrimSpace`, `TrimPrefix`, `TrimSuffix` | Remove whitespace or one exact prefix or suffix. |
| `strings.Trim`, `TrimLeft`, `TrimRight` | The second argument is a set of characters, not a prefix. |
| `strings.ToLower`, `ToUpper`, `EqualFold(a, b)` | Case conversion; case-insensitive compare. |
| `strings.Repeat`, `Replace(s, old, new, n)`, `ReplaceAll` | `n = -1` replaces every match. |
| `strings.NewReplacer("a", "1", "b", "2").Replace(s)` | Many replacements in one pass. |
| `strings.Lines`, `SplitSeq`, `FieldsSeq` (1.24) | Iterator forms; no slice allocation. `Lines` keeps the `\n`. |
| `strings.NewReader(s)` | An `io.Reader` over a string, for tests and parsers. |
| `strings.Builder` | `WriteString`, `WriteByte`, `WriteRune`, `Grow`, `String`. O(n) total instead of O(n²) from `+=` in a loop. |

`strings.TrimLeft("abba-x", "ab")` is `"-x"`, while `strings.TrimPrefix("abba-x", "ab")` is `"ba-x"`.

`bytes` has the same functions over `[]byte`, plus `bytes.Buffer`, which is both an `io.Reader` and an `io.Writer`.

| Call | Result and notes |
| --- | --- |
| `strconv.Itoa(n)`, `strconv.Atoi(s)` | `int` to string and back. `Atoi` returns an error for bad input. |
| `strconv.ParseInt(s, base, bits)`, `ParseUint`, `ParseFloat(s, 64)`, `ParseBool` | Base 0 reads the `0x`, `0o` and `0b` prefixes. |
| `strconv.FormatInt(n, base)` | Base 2 to 36: `FormatInt(5, 2)` is `"101"`; base 36 gives short IDs. |
| `strconv.Quote(s)` | Go-quoted string, for debug output. |
| `strconv.AppendInt(buf, n, 10)` | Appends digits to a byte slice without an extra allocation. |

| Call | Result and notes |
| --- | --- |
| `unicode.IsLetter`, `IsDigit`, `IsSpace`, `IsUpper`, `IsLower`, `IsPunct` | Take a `rune`. |
| `unicode.ToLower(r)`, `unicode.ToUpper(r)` | Rune case conversion. |
| `utf8.RuneCountInString(s)` | Character count. |
| `utf8.DecodeRuneInString(s)` | First rune and its byte width. |
| `utf8.RuneLen(r)`, `utf8.ValidString(s)` | Encoded width; validity check. |

Bytes and runes:

```go
s := "héllo"
len(s)                    // 6: é takes 2 bytes
utf8.RuneCountInString(s) // 5
s[1]                      // 195, a byte of é, not a character
rs := []rune(s)           // O(n) copy; then rs[1] == 'é'

d := int(s[i] - '0')      // ASCII digit to int
c := byte('a' + k)        // k-th lowercase letter
```

> [!CAUTION]
> `string(65)` is `"A"`, not `"65"`, and `go vet` flags it. Use `strconv.Itoa` for numbers and `string(rune(x))` when you want the character.

## Numbers: math, math/bits, math/big, math/rand/v2

| Call | Result and notes |
| --- | --- |
| `math.MaxInt`, `math.MinInt`, `math.MaxInt32`, `math.MaxInt64` | Sentinels for "infinity" in min and max DP. |
| `math.Inf(1)`, `math.MaxFloat64` | Float infinity. |
| `math.Abs`, `Sqrt`, `Pow`, `Floor`, `Ceil`, `Round`, `Log2`, `Hypot` | All take and return `float64`. There is no integer `Abs`. |
| `(a + b - 1) / b` | Integer ceiling division for non-negative `a` and positive `b`. |
| `((a % m) + m) % m` | Non-negative remainder: `-7 % 3` is `-1` in Go, and `-7 / 3` is `-2`. |
| `bits.OnesCount(uint(x))` | Set bits (popcount). |
| `bits.Len(uint(x))` | Bits needed to represent `x`: `Len(8)` is 4, so `floor(log2 x) = Len(x) - 1`. |
| `bits.TrailingZeros(uint(x))`, `bits.LeadingZeros64(x)` | Index of the lowest set bit; zeros above the highest. |
| `x & -x`, `x & (x - 1)` | Lowest set bit; clear the lowest set bit. |
| `hi, lo := bits.Mul64(a, b)` | 128-bit product: `hi != 0` means `a*b` overflowed `uint64`. |
| `big.NewInt(n)`, `z.Add(x, y)`, `Mul`, `Exp(x, y, m)`, `Cmp`, `SetString(s, 10)` | Arbitrary precision. Results go into the receiver `z`. |
| `rand.IntN(n)`, `rand.Float64()` (1.22, `math/rand/v2`) | Seeded automatically; there is no `Seed` to call. |
| `rand.Shuffle(n, swap)`, `rand.Perm(n)` | Random order; random permutation of `0..n-1`. |
| `rand.N(500 * time.Millisecond)` | Random duration below the bound: retry jitter. |
| `rand.New(rand.NewPCG(1, 2))` | Reproducible generator for tests. |

`math/rand/v2` is predictable. Use `crypto/rand` for tokens and secrets. Bit tricks in depth: [bitmask](../dsa/bitmask.md).

## Formatting: fmt

| Verb | Output for `p := Person{"cy", 40}` or the value shown |
| --- | --- |
| `%v`, `%+v`, `%#v` | `{cy 40}`, `{Name:cy Age:40}`, `main.Person{Name:"cy", Age:40}` |
| `%T` | `main.Person` |
| `%d`, `%b`, `%o`, `%x`, `%X` | Integer in base 10, 2, 8, 16. |
| `%08b` | `00000101` for 5: bitmask debugging. |
| `%5d`, `%-5d` | Right-padded `   42`, left-padded `42   `. |
| `%.2f`, `%e` | `3.14`; scientific notation. |
| `%s`, `%q` | String; quoted string `"hi"`. |
| `%c`, `%U` | Rune as character `A`; Unicode code point `U+0041`. |
| `%t`, `%p`, `%%` | Bool, pointer, a literal `%`. |
| `%w` | Wrap an error; only in `fmt.Errorf`. |

| Call | Use |
| --- | --- |
| `fmt.Println`, `Printf`, `Sprintf` | Print; format to a string. |
| `fmt.Fprintf(w, ...)`, `Fprintln(w, ...)` | Write to any `io.Writer`. |
| `fmt.Errorf("ctx: %w", err)` | New error that wraps `err`. |
| `fmt.Fscan(r, &a, &b)`, `Sscanf(s, "%d-%d", &a, &b)` | Read whitespace-separated values; parse a string by pattern. |

A type with `String() string` prints through that method with `%v` and `%s`.

> [!WARNING]
> Inside `String()`, `fmt.Sprintf("%v", p)` on the same value calls `String()` again and recurses until the stack overflows. Format the fields instead.

## I/O: io, bufio, os

Every source and sink implements one of two methods, so any wrapper works with any file, socket, buffer or HTTP body:

```go
type Reader interface{ Read(p []byte) (n int, err error) }
type Writer interface{ Write(p []byte) (n int, err error) }
```

![Reading chain os.Open to gzip.NewReader to bufio.NewScanner; writing chain bufio.NewWriter to io.MultiWriter to stdout and a file; io.Copy from resp.Body to a file](assets/go-standard-library-reference/io-reader-writer-chains.svg)

| Call | Result and notes |
| --- | --- |
| `io.ReadAll(r)` | Whole stream in memory. Wrap untrusted input in `io.LimitReader(r, n)` first. |
| `io.Copy(dst, src)` | Streams until EOF with a 32 KiB buffer; returns bytes copied. |
| `io.CopyN(dst, src, n)`, `io.ReadFull(r, buf)` | Exactly `n` bytes, or exactly `len(buf)`, else an error. |
| `io.LimitReader(r, n)` | Stops after `n` bytes. |
| `io.TeeReader(r, w)` | Copies everything read from `r` into `w` (hash while you save). |
| `io.MultiReader(r1, r2)`, `io.MultiWriter(w1, w2)` | Concatenate readers; send each write to every writer. |
| `pr, pw := io.Pipe()` | Synchronous pipe: a writer goroutine feeds a reader. |
| `io.Discard`, `io.NopCloser(r)`, `io.WriteString(w, s)` | Sink that drops bytes; add a no-op `Close`; write a string. |
| `io.EOF` | Sentinel for a clean end. `Read` may return `n > 0` together with `io.EOF`. |

> [!IMPORTANT]
> In a manual `Read` loop, process `p[:n]` before you check `err`, because the last chunk often arrives with `io.EOF`.

| Call | Result and notes |
| --- | --- |
| `sc := bufio.NewScanner(r)` | `for sc.Scan() { sc.Text() }`, then check `sc.Err()`. |
| `sc.Split(bufio.ScanWords)` | Token per word instead of per line. `ScanRunes` gives runes. |
| `sc.Buffer(make([]byte, 0, 1<<20), 1<<20)` | Raise the 64 KiB token limit; longer lines make `Scan` return false. |
| `br := bufio.NewReader(r)` | `ReadString('\n')` keeps the delimiter; `ReadRune`; `Peek(n)`. |
| `bw := bufio.NewWriter(w)` | 4 KiB buffer. Call `bw.Flush()` before exit. |

Fast input and output for a judge that reads stdin:

```go
in := bufio.NewReader(os.Stdin)
out := bufio.NewWriter(os.Stdout)
defer out.Flush()

var n int
fmt.Fscan(in, &n)
nums := make([]int, n)
for i := range nums {
	fmt.Fscan(in, &nums[i])
}
fmt.Fprintln(out, slices.Max(nums))
```

For around 10⁶ numbers, `bufio.Scanner` with `ScanWords` and `strconv.Atoi` is faster than `fmt.Fscan`.

| Call | Result and notes |
| --- | --- |
| `os.ReadFile(name)`, `os.WriteFile(name, data, 0o644)` | Whole file in one call. |
| `os.Open(name)` | Read-only `*os.File`; `defer f.Close()`. |
| `os.Create(name)` | Creates or truncates for writing. |
| `os.OpenFile(name, flags, 0o644)` | Custom flags, for example append-only logs (below). |
| `os.Stdin`, `os.Stdout`, `os.Stderr`, `os.Args` | Standard streams; command-line arguments. |
| `os.Getenv(k)`, `os.LookupEnv(k)` | `LookupEnv` tells unset apart from empty. |
| `os.MkdirAll`, `os.Remove`, `os.RemoveAll`, `os.Stat` | Filesystem operations. |
| `errors.Is(err, fs.ErrNotExist)` | Missing-file check. |
| `filepath.Join`, `Base`, `Ext`, `Dir`, `WalkDir` | OS paths. Use package `path` for URL paths. |
| `os.Exit(code)` | Exits immediately; deferred calls do not run. |

```go
f, err := os.OpenFile("app.log", os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
```

## Errors

```go
var ErrNotFound = errors.New("not found") // sentinel: compare with errors.Is

type ValidationError struct{ Field string }

func (e *ValidationError) Error() string { return "invalid " + e.Field }

func find(id string) error {
	return fmt.Errorf("find %s: %w", id, ErrNotFound) // add context, keep the cause
}

err := find("42")
errors.Is(err, ErrNotFound)                    // true: walks the %w chain
var ve *ValidationError
errors.As(err, &ve)                            // false here; on true, ve is set
ve, ok := errors.AsType[*ValidationError](err) // (1.26) same check, no var needed
both := errors.Join(err, &ValidationError{"qty"}) // Is and As match either error
```

- `%w` keeps the cause reachable; `%v` flattens it to text. `fmt.Errorf` accepts several `%w` verbs (1.20).
- `err == ErrNotFound` fails once the error is wrapped. Use `errors.Is`.
- `errors.Unwrap(err)` returns one level down; you rarely need it directly.

> [!WARNING]
> A function that returns a nil `*ValidationError` as `error` returns a non-nil error, because the interface holds a type with a nil value. Return a literal `nil` on success.

## Time

| Call | Result and notes |
| --- | --- |
| `time.Now()`, `time.Since(t)`, `time.Until(t)` | `Since` and `Until` use the monotonic clock, so wall-clock jumps do not affect them. |
| `t.Add(d)`, `t.Sub(u)`, `t.Before(u)`, `t.After(u)`, `t.Equal(u)` | Compare times with `Equal`, not `==`. |
| `t.Truncate(time.Minute)` | Start of the current minute: the key for a fixed-window rate limiter. |
| `t.Unix()`, `t.UnixMilli()`, `time.Unix(sec, 0)`, `time.UnixMilli(ms)` | Epoch conversions. |
| `2 * time.Second`, `time.Duration(n) * time.Millisecond` | A variable `int` needs the conversion before it multiplies a `Duration`. |
| `d.Seconds()`, `d.Milliseconds()` | `float64` seconds; `int64` milliseconds. |
| `time.Sleep(d)`, `<-time.After(d)` | Block; timeout case in a `select`. |
| `time.NewTimer(d)`, `t.Stop()`, `t.Reset(d)` | One-shot timer you can cancel or rearm. |
| `time.NewTicker(d)`, `tk.Stop()` | Fires every `d`: cleanup loops, token refill. |
| `time.AfterFunc(d, f)` | Runs `f` on its own goroutine after `d`: TTL eviction. |
| `t.Format(layout)`, `time.Parse(layout, s)` | Layout is written using the reference time `2006-01-02 15:04:05`. |
| `time.RFC3339`, `time.DateTime`, `time.DateOnly` (1.20) | Predefined layouts. |

Since Go 1.23, an unreferenced timer or ticker is garbage collected even without `Stop`, and `Reset` or `Stop` discards a stale value in its channel.

> [!TIP]
> For LLD classes that depend on time (rate limiter, TTL cache, parking fees), take a `now func() time.Time` field so tests can control the clock. `testing/synctest` (1.25) runs a test with a fake clock that advances only when every goroutine is blocked.

## Concurrency: sync, sync/atomic, channels

| Call | Result and notes |
| --- | --- |
| `mu.Lock()`, `defer mu.Unlock()` | `sync.Mutex`. Not reentrant: a locked method that calls another locked method deadlocks. |
| `rw.RLock()`, `rw.RUnlock()` | `sync.RWMutex`: many readers or one writer. |
| `wg.Go(func() { ... })` (1.25) | `sync.WaitGroup`: does `Add(1)`, `go`, and `Done` for you. Then `wg.Wait()`. |
| `wg.Add(1)`, `defer wg.Done()` | The pre-1.25 form. Call `Add` before `go`, not inside the goroutine. |
| `once.Do(f)`, `sync.OnceValue(f)` (1.21) | Run `f` exactly once; `OnceValue` also caches its result (lazy singleton). |
| `sync.Map`: `Load`, `Store`, `LoadOrStore`, `LoadAndDelete`, `Range` | For keys written once and read many times, or goroutines touching disjoint keys. Otherwise use a map with a mutex. |
| `sync.Pool`: `Get`, `Put` | Reuse buffers. The pool can drop items at any GC. |
| `sync.Cond`: `Wait`, `Signal`, `Broadcast` | Wait for a condition under a lock (bounded blocking queue). |
| `atomic.Int64`: `Add`, `Load`, `Store`, `CompareAndSwap` | Lock-free counters and ID generators. Also `atomic.Bool`, `atomic.Uint64`. |
| `atomic.Pointer[T]`: `Load`, `Store`, `Swap` | Replace a whole config snapshot; readers never lock. |

A thread-safe LLD class keeps the check and the update under one lock:

```go
var ErrOutOfStock = errors.New("out of stock")

type Inventory struct {
	mu    sync.RWMutex
	stock map[string]int
}

func NewInventory() *Inventory {
	return &Inventory{stock: make(map[string]int)}
}

func (inv *Inventory) Get(sku string) int {
	inv.mu.RLock()
	defer inv.mu.RUnlock()
	return inv.stock[sku]
}

func (inv *Inventory) Reserve(sku string, n int) error {
	inv.mu.Lock()
	defer inv.mu.Unlock()
	if inv.stock[sku] < n { // check and update under the same lock
		return ErrOutOfStock
	}
	inv.stock[sku] -= n
	return nil
}
```

> [!WARNING]
> A value receiver or a struct copy copies the mutex too, and each copy locks independently. Use pointer receivers on types that hold a lock; `go vet` reports the copy.

| Channel form | Meaning |
| --- | --- |
| `make(chan T)` | Unbuffered: a send waits for a receiver. |
| `make(chan T, n)` | Buffered: a send waits only when `n` items are queued. |
| `close(ch)` | Only the sender closes. Sending on a closed channel or closing twice panics. |
| `for v := range ch` | Ends after `close` and the buffer drains. |
| `select { ... default: }` | `default` makes the select non-blocking. |
| `var ch chan T` (nil) | Blocks forever. Set a select case's channel to nil to turn that case off. |

## Cancellation: context

| Call | Result and notes |
| --- | --- |
| `context.Background()` | Root context in `main`, tests and top-level jobs. `context.TODO()` marks a missing one. |
| `ctx, cancel := context.WithCancel(parent)` | `cancel()` closes `ctx.Done()` for this context and its children. |
| `context.WithTimeout(parent, d)`, `WithDeadline(parent, t)` | Cancel automatically after `d` or at `t`. |
| `context.WithValue(parent, key, v)` | Request-scoped data (request ID, user). Use an unexported key type. |
| `ctx.Done()`, `ctx.Err()` | Channel closed on cancel; then `context.Canceled` or `context.DeadlineExceeded`. |
| `context.WithCancelCause`, `context.Cause(ctx)` (1.20) | Cancel with a specific error and read it back. |
| `context.AfterFunc(ctx, f)` (1.21) | Run `f` when `ctx` is cancelled. |
| `context.WithoutCancel(ctx)` (1.21) | Keeps values, drops cancellation: background work after a request ends. |

```go
func worker(ctx context.Context, jobs <-chan int, out chan<- int) error {
	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case j, ok := <-jobs:
			if !ok {
				return nil // jobs closed: normal end
			}
			out <- j * j
		}
	}
}

ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
defer cancel() // releases the timer even when the work finishes early
err := worker(ctx, jobs, out)
```

Pass `ctx` as the first parameter. Do not store it in a struct.

## Networking: net/http, net, net/url

HTTP server with method-and-path routing (1.22), middleware and graceful shutdown:

```go
func main() {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /items/{id}", getItem) // other methods get 405
	mux.HandleFunc("POST /items", createItem)

	srv := &http.Server{
		Addr:         ":8080",
		Handler:      logRequests(mux),
		ReadTimeout:  5 * time.Second,
		WriteTimeout: 10 * time.Second,
		IdleTimeout:  60 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go func() {
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatal(err)
		}
	}()

	<-ctx.Done() // Ctrl-C or SIGTERM
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	srv.Shutdown(shutdownCtx) // stop accepting, wait for in-flight requests
}

func getItem(w http.ResponseWriter, r *http.Request) {
	item, ok := store[r.PathValue("id")]
	if !ok {
		http.Error(w, "not found", http.StatusNotFound)
		return // http.Error does not stop the handler
	}
	w.Header().Set("Content-Type", "application/json") // headers before the body
	json.NewEncoder(w).Encode(item)
}

func createItem(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, 1<<20) // reject bodies over 1 MiB
	var item Item
	if err := json.NewDecoder(r.Body).Decode(&item); err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	// save item; store is shared by every request goroutine, so lock it
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusCreated)
	json.NewEncoder(w).Encode(item)
}

func logRequests(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		next.ServeHTTP(w, r)
		slog.Info("request", "method", r.Method, "path", r.URL.Path, "took", time.Since(start))
	})
}
```

HTTP client:

```go
client := &http.Client{Timeout: 5 * time.Second} // http.DefaultClient never times out

req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
if err != nil {
	return err
}
resp, err := client.Do(req)
if err != nil {
	return err
}
defer resp.Body.Close()

if resp.StatusCode != http.StatusOK {
	return fmt.Errorf("get %s: status %d", url, resp.StatusCode)
}
var item Item
err = json.NewDecoder(resp.Body).Decode(&item)
```

| Rule | Why |
| --- | --- |
| Set headers before `WriteHeader` or the first `Write` | Later header changes are ignored. |
| Check `resp.StatusCode` | A 404 or 500 is a successful `Do` with `err == nil`. |
| Close the body; drain it with `io.Copy(io.Discard, resp.Body)` when you skip it | An unread body prevents connection reuse. |
| Set server and client timeouts | `http.ListenAndServe` and `http.DefaultClient` have none. |
| Guard shared state in handlers | Each request runs on its own goroutine. |

Handler tests without a network:

```go
req := httptest.NewRequest("GET", "/items/1", nil)
rec := httptest.NewRecorder()
mux.ServeHTTP(rec, req) // through the mux so PathValue is set
// rec.Code == 200, rec.Body.String() holds the JSON

srv := httptest.NewServer(mux) // real listener on a random port for client tests
defer srv.Close()
resp, err := http.Get(srv.URL + "/items/1")
```

TCP and URLs:

| Call | Result and notes |
| --- | --- |
| `ln, err := net.Listen("tcp", ":9000")`; `conn, err := ln.Accept()` | Server loop; handle each `conn` in a goroutine. |
| `net.DialTimeout("tcp", addr, 2*time.Second)` | Client connection with a connect timeout. |
| `conn.SetDeadline(time.Now().Add(d))` | Read and write timeout on a `net.Conn`. |
| `io.Copy(conn, conn)` | Echo server body. |
| `net.SplitHostPort`, `net.JoinHostPort` | Handles IPv6 brackets correctly. |
| `netip.ParseAddr(s)`, `netip.ParsePrefix("10.0.0.0/8")`, `p.Contains(a)` | Comparable IP values; CIDR allowlists. |
| `u, err := url.Parse(raw)` | `u.Scheme`, `u.Host`, `u.Path`, `u.Query().Get("page")`. |
| `url.Values{"q": {"go"}}.Encode()` | Query string with keys sorted. |
| `url.QueryEscape(s)`, `url.PathEscape(s)`, `url.JoinPath(base, elems...)` | Escape a query value or path segment; join path parts. |

Address and routing problems as DSA: [networking](../dsa/networking.md).

## JSON: encoding/json

```go
type Item struct {
	ID        string    `json:"id"`
	Name      string    `json:"name"`
	Price     float64   `json:"price,omitempty"`     // dropped when 0
	CreatedAt time.Time `json:"created_at,omitzero"` // dropped when zero (1.24)
	Internal  string    `json:"-"`                   // never encoded
	secret    string    // unexported: never encoded
}
```

| Call | Result and notes |
| --- | --- |
| `json.Marshal(v)`, `json.MarshalIndent(v, "", "  ")` | `[]byte`. Map keys come out sorted. |
| `json.Unmarshal(data, &v)` | Pass a pointer. Field names match case-insensitively. |
| `dec := json.NewDecoder(r)`; `dec.Decode(&v)` | Reads from any `io.Reader`, such as a request body. |
| `dec.DisallowUnknownFields()` | Reject typos in API input. |
| `dec.UseNumber()` | Numbers in `any` become `json.Number` instead of `float64`. |
| `json.NewEncoder(w).Encode(v)` | Writes to an `io.Writer` and appends a newline. |
| `json.RawMessage` | Defer decoding a field, for example until a `"type"` field picks the struct. |

- A nil slice encodes as `null`; an empty slice encodes as `[]`.
- `omitempty` never drops a struct value such as `time.Time`. Use `omitzero`.
- Decoding into `any` turns every number into `float64`, which loses precision above 2⁵³.

## Hashing, IDs and other encodings

| Call | Use |
| --- | --- |
| `h := fnv.New64a(); h.Write([]byte(key)); h.Sum64()` | Fast hash, stable across processes: sharding, consistent hashing, Bloom filters. |
| `crc32.ChecksumIEEE(b)` | Checksums; ring positions. |
| `hash/maphash` | Fast, but seeded per process. Do not use it for anything shared between machines. |
| `sha256.Sum256(data)` | `[32]byte` digest; `hex.EncodeToString(sum[:])` for text. |
| `rand.Text()` (1.24, `crypto/rand`) | 26-character random base32 string: session tokens, API keys. |
| `rand.Read(b)` (`crypto/rand`) | Fill a byte slice with secure random bytes. |
| `base64.RawURLEncoding.EncodeToString(b)` | URL-safe, unpadded: tokens in URLs. `StdEncoding` keeps `+`, `/`, `=`. |
| `strconv.FormatInt(id, 36)` | Short IDs. Base 62 is not in the standard library; write the digit loop. |
| `binary.BigEndian.PutUint64(b, v)`, `Uint64(b)` | Fixed-width keys that sort correctly as bytes; wire formats. |
| `csv.NewReader(r).ReadAll()`, `csv.NewWriter(w).Write(rec)` | CSV with quoting handled; `Flush` the writer. |

URL shortener IDs in depth: [URL shortener LLD](../lld/url-shortener-lld.md).

## Logging: log/slog

```go
logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelDebug}))
slog.SetDefault(logger)

reqLog := logger.With("request_id", "r1") // attached to every line from reqLog
reqLog.Info("order placed", "order_id", 42, "total", 99.5)
// {"time":"...","level":"INFO","msg":"order placed","request_id":"r1","order_id":42,"total":99.5}
```

| Call | Use |
| --- | --- |
| `slog.Debug`, `Info`, `Warn`, `Error` | Message then alternating keys and values. |
| `slog.NewTextHandler`, `slog.NewJSONHandler` | `key=value` text for local runs; JSON for log pipelines. |
| `logger.With(k, v)`, `slog.Group(name, ...)` | Fixed fields; nested fields. |
| `log.Printf`, `log.Fatal` | Older `log` package. `Fatal` calls `os.Exit(1)`, so deferred calls do not run. |

Design of a logging library: [logging framework LLD](../lld/logging-framework-lld.md).

## Iterators: iter

A function of type `iter.Seq[V]`, which is `func(yield func(V) bool)`, works with `for range` (1.23). The loop body runs inside `yield`, and `break` makes `yield` return false.

```go
type Node struct {
	Val         int
	Left, Right *Node
}

// Inorder yields a BST's values in sorted order and stops when the loop breaks.
func (n *Node) Inorder() iter.Seq[int] {
	return func(yield func(int) bool) {
		n.walk(yield)
	}
}

func (n *Node) walk(yield func(int) bool) bool {
	if n == nil {
		return true
	}
	return n.Left.walk(yield) && yield(n.Val) && n.Right.walk(yield)
}

for v := range root.Inorder() {
	if v > k {
		break // walk unwinds: yield returned false
	}
}
```

- `iter.Seq2[K, V]` yields pairs, like `maps.All`.
- `next, stop := iter.Pull(seq)` turns a sequence into a pull function: walk two BSTs in lockstep or merge two sorted iterators. Call `stop()` when done.

> [!WARNING]
> Calling `yield` again after it returned false panics at run time. Return as soon as `yield` returns false.

## Testing

```go
func TestReserve(t *testing.T) {
	tests := []struct {
		name    string
		stock   int
		n       int
		wantErr error
	}{
		{"enough", 5, 3, nil},
		{"short", 2, 3, ErrOutOfStock},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			inv := NewInventory()
			inv.stock["a"] = tc.stock
			if err := inv.Reserve("a", tc.n); !errors.Is(err, tc.wantErr) {
				t.Fatalf("Reserve(%d) = %v, want %v", tc.n, err, tc.wantErr)
			}
		})
	}
}
```

| Call or command | Use |
| --- | --- |
| `t.Errorf`, `t.Fatalf` | Fail and continue; fail and stop this test. |
| `t.Run(name, f)`, `t.Parallel()` | Subtests; run subtests at the same time. |
| `t.Cleanup(f)`, `t.TempDir()`, `t.Context()` (1.24) | Teardown; a temporary directory; a context cancelled when the test ends. |
| `for b.Loop() { ... }` (1.24) | Benchmark body. Replaces `for i := 0; i < b.N; i++`. |
| `synctest.Test(t, func(t *testing.T) { ... })` (1.25) | Fake clock: `time.Sleep(time.Hour)` returns at once. |
| `go test ./...`, `go test -run 'TestReserve/short' -v` | All packages; one subtest. |
| `go test -race ./...` | Detects data races. Run it on every concurrent LLD class. |
| `go test -bench . -benchmem`, `go vet ./...` | Benchmarks with allocations; static checks (copied locks, lost `cancel`). |

## Smaller packages worth knowing

| Package and call | Use |
| --- | --- |
| `regexp.MustCompile("[0-9]+")`, `re.FindAllString(s, -1)`, `re.FindStringSubmatch(s)`, `re.ReplaceAllString` | Compile once at package level. RE2 syntax: linear time, no backreferences. |
| `signal.NotifyContext(ctx, os.Interrupt, syscall.SIGTERM)` | Context cancelled on Ctrl-C or SIGTERM. |
| `exec.CommandContext(ctx, "git", "status").Output()` | Run a process, capture stdout, kill it on cancel. |
| `flag.Int("port", 8080, "listen port")`, `flag.Parse()` | Command-line flags; returns a pointer. |
| `tabwriter.NewWriter(os.Stdout, 0, 8, 2, ' ', 0)` | Aligned columns from tab-separated `Fprintln` calls; `Flush` at the end. |
| `runtime.NumGoroutine()` | Goroutine leak checks in tests. |

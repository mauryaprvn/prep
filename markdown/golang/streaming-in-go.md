# Streaming in Go: A Layered Study Guide

> Thesis: A stream is **bytes you never fully hold**. You keep a reader, pull a small window, process it, let it go — memory stays flat no matter how big the source. Every layer in this guide adds one thing to that same flowing byte stream, until you're streaming rows out of a database without ever holding the result set.

Read top to bottom. Each beat assumes the one before it and adds exactly one idea. Three markers recur:

- 🔧 **Tweak** — a small variation that changes what the snippet can do.
- 🪤 **Trap** — the thing that bites you in review or at 3 a.m.
- 🧠 **Recall** — a hook to get the idea back in an interview, fast.

## The Layers

| # | Layer | What it adds | Core API |
|---|-------|--------------|----------|
| 0 | The atom | "bytes, on demand" | `io.Reader` |
| 1 | The pump | move bytes A→B | `io.Copy` |
| 2 | Compose | tap / cap / fan | `Tee`, `Limit`, `MultiWriter` |
| 3 | Frame | bytes → lines/tokens | `bufio.Scanner` |
| 4 | Decode | bytes → meaning | `json.Decoder` |
| 5 | Values | stream *typed values*, not bytes | channels |
| 6 | Process | cross a subprocess boundary | `exec` pipes |
| 7 | Network | cross the wire | SSE / `http` |
| 8 | Database | cross the DB boundary | `sql.Rows` |

---

## Beat 0 — The atom: `io.Reader`

Everything starts with one tiny interface. A reader is *anything you can pull bytes from*:

```go
type Reader interface {
	Read(p []byte) (n int, err error) // fill p, return how many, then io.EOF
}
```

You hand `Read` a buffer; it fills as much as it can and tells you how many bytes landed. A file, a socket, an HTTP body, a `strings.Reader`, `os.Stdin` — all the same shape. That uniformity is *why* streaming composes: write your logic against `io.Reader` once and it works on every source.

🧠 **Recall:** "Give it a bucket, it tells you how full." The contract is `(n, err)` — and `n > 0` bytes can come back *together with* `io.EOF`, so always handle `n` before checking the error.

---

## Beat 1 — The pump: `io.Copy`

You rarely call `Read` yourself. You connect a reader to a writer and let Go pump:

```go
n, err := io.Copy(dst, src) // loops Read→Write until src returns io.EOF
```

That one line streams a 50 GB file with a tiny fixed buffer (32 KB internally). Constant memory, any size source.

🔧 **Tweak:** control the buffer (e.g. reuse one across calls to cut allocations):

```go
buf := make([]byte, 64<<10)
io.CopyBuffer(dst, src, buf)
```

🪤 **Trap:** if `dst` implements `ReaderFrom` or `src` implements `WriterTo`, `io.Copy` quietly uses them — meaning file-to-socket can become a kernel `sendfile` with **zero copies into user space**. Don't hand-roll a `Read`/`Write` loop; you'd lose that fast path.

🧠 **Recall:** "**`io.Copy` is a pump, not a bucket.**" It moves bytes through; it never holds them.

---

## Beat 2 — Compose the stream: tap, cap, fan

Same bytes, now routed. Three composable wrappers cover most needs:

```go
// TAP — observe bytes as they flow (checksum without a second pass):
h := sha256.New()
io.Copy(dst, io.TeeReader(src, h)) // bytes go to dst AND into h
sum := h.Sum(nil)

// FAN — write once, land in many sinks:
io.Copy(io.MultiWriter(file, gzipW, hash), src)

// CAP — refuse to read more than N bytes (anti-OOM on uploads):
io.Copy(dst, io.LimitReader(req.Body, 10<<20)) // hard 10 MB ceiling
```

Each returns a plain `io.Reader`/`io.Writer`, so they nest and still cost O(1) memory.

🔧 **Tweak:** `io.MultiReader(a, b, c)` concatenates readers — stream a synthetic header in front of a body without ever buffering either.

🧠 **Recall:** "**Tee taps, Limit caps, Multi fans.**" Three verbs, three wrappers.

---

## Beat 3 — Frame the bytes: `bufio.Scanner`

Raw bytes have no structure. `Scanner` slices the stream into *tokens* — lines by default:

```go
sc := bufio.NewScanner(src)
for sc.Scan() {
	line := sc.Bytes() // this token
}
if err := sc.Err(); err != nil { /* real error, not EOF */ }
```

🔧 **Tweak:** change the split function to retokenize the *same* stream — words, runes, or your own framing:

```go
sc.Split(bufio.ScanWords) // now Scan() yields whitespace-separated words
```

🪤 **Trap (two, and they're the classic interview gotchas):**
1. **The 64 KB ceiling.** A single line longer than `bufio.MaxScanTokenSize` returns `ErrTooLong`. Raise it explicitly: `sc.Buffer(make([]byte, 0, 64<<10), 1<<20)`.
2. **Borrowed bytes.** `sc.Bytes()` points into the scanner's *reused* buffer — valid only until the next `Scan()`. Keeping it means keeping garbage. Use `sc.Text()` (copies to a string) or `append([]byte(nil), sc.Bytes()...)`.

🧠 **Recall:** "**64K ceiling, borrowed bytes.**" Both traps in four words.

---

## Beat 4 — Decode to meaning: `json.Decoder`

`Scanner` gave bytes *shape*; `json.Decoder` gives them *meaning* — and it can do it incrementally instead of slurping the whole document:

```go
dec := json.NewDecoder(src)
dec.Token()        // read the opening '['
for dec.More() {   // is there another array element?
	var item Item
	if err := dec.Decode(&item); err != nil { /* handle */ }
	// process item, then it's eligible for GC — memory stays flat
}
dec.Token()        // read the closing ']'
```

This streams a multi-GB JSON array element-by-element. `json.Unmarshal`, by contrast, would load the entire thing into memory first.

🔧 **Tweak:** `dec.DisallowUnknownFields()` flips on strict mode — unexpected keys become errors instead of silent drops. The hidden switch every API handler should set.

🧠 **Recall:** "**`More()` means another element.**" `Decoder` streams; `Unmarshal` slurps.

---

## Beat 5 — Stream values, not bytes: channels

Step off the byte stream. A channel is Go's native stream of *typed values*, produced and consumed concurrently:

```go
func gen(nums ...int) <-chan int {
	out := make(chan int)
	go func() {
		defer close(out)        // close = "no more values" broadcast
		for _, n := range nums {
			out <- n
		}
	}()
	return out
}

for v := range out { /* ranges until the channel is closed */ }
```

`close(out)` is the EOF of the channel world: every `range` ends, every receive returns the zero value with `ok == false`.

🔧 **Tweak — the nil-channel trick** (the one almost nobody remembers): a `nil` channel **blocks forever**, so assigning `nil` *disables* a `select` case without touching the others:

```go
for in != nil || other != nil {
	select {
	case v, ok := <-in:
		if !ok { in = nil; continue } // mute this case, keep draining `other`
		use(v)
	case v, ok := <-other:
		if !ok { other = nil; continue }
		use(v)
	}
}
```

🪤 **Trap:** sending on a closed channel **panics**, and only the sender should close. Closing from a receiver, or twice, crashes the program.

🧠 **Recall:** "**Close to broadcast done; nil to mute a case.**"

---

## Beat 6 — Cross the process boundary: `exec` pipes

The reader can live in *another program*. `StdoutPipe` hands you the child's stdout as an `io.Reader`, so everything above (Beat 3's `Scanner`!) composes onto a subprocess:

```go
cmd := exec.CommandContext(ctx, "tail", "-f", "/var/log/app.log")
out, _ := cmd.StdoutPipe()
cmd.Start()

sc := bufio.NewScanner(out) // frame the child's live output, line by line
for sc.Scan() {
	handle(sc.Text())       // reacts as each line is emitted, not after exit
}
cmd.Wait()                  // AFTER the pipe is fully drained
```

🪤 **Trap:** the ordering `Start → drain → Wait` is load-bearing. The pipe's OS buffer is small; if you call `Wait()` before draining, the child blocks trying to write into a full pipe while you block in `Wait()` — **deadlock**.

🧠 **Recall:** "**Drink before you Wait.**" Drain the pipe, then reap the process.

---

## Beat 7 — Cross the wire: SSE / HTTP

`http.ResponseWriter` is an `io.Writer`, and `resp.Body` is an `io.Reader` — so streaming over the network is the same shapes, plus one network-only verb: **flush**.

**Server (Server-Sent Events):** push each event the instant it's ready instead of waiting for the buffer to fill:

```go
func stream(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	rc := http.NewResponseController(w) // Go 1.20+
	for ev := range events {
		fmt.Fprintf(w, "data: %s\n\n", ev)
		rc.Flush()                       // without this, the client sees nothing live
	}
}
```

**Client:** to get connection reuse (keep-alive), you must read the body to EOF *and* close it:

```go
resp, err := http.DefaultClient.Do(req)
if err != nil { return err }
defer resp.Body.Close()
// ... process resp.Body as a stream ...
io.Copy(io.Discard, resp.Body) // drain any remainder, or the conn can't be reused
```

🪤 **Trap:** forgetting `Flush()` turns a "streaming" endpoint into a buffered one — it works in tests, then "hangs" in prod. Forgetting to drain+close the client body leaks sockets under load.

🧠 **Recall:** "**Flush to push, drain to reuse.**"

---

## Beat 8 — Cross the DB boundary: `sql.Rows`

The last boundary. `sql.Rows` is a *cursor* — a stream of rows from the database. You iterate it exactly like `Scanner`, and it carries the same two-trap shape:

```go
rows, err := db.QueryContext(ctx, "SELECT id, name FROM big_table")
if err != nil { return err }
defer rows.Close()           // (1) without this, the connection leaks

for rows.Next() {            // pulls one row at a time — never the whole table
	var id int
	var name string
	if err := rows.Scan(&id, &name); err != nil { return err }
	process(id, name)
}
return rows.Err()            // (2) Next() returned false — was it EOF, or an error?
```

🪤 **Trap:** `rows.Next()` returns `false` on **both** "no more rows" *and* "something broke mid-stream." If you skip `rows.Err()`, a network blip halfway through looks identical to clean completion — you silently process half the data and report success.

🧠 **Recall:** "**`Next()` lies on error — ask `Err()`.**" And `defer rows.Close()` the instant the query succeeds.

---

## The Layered Recap

One pass to rebuild the whole stack from memory:

| Layer | One trick | 🧠 Recall hook |
|-------|-----------|----------------|
| `io.Reader` | `(n, err)`; handle `n` before `err` | Give it a bucket, it says how full |
| `io.Copy` | uses `sendfile` if it can | Pump, not a bucket |
| compose | wrap and nest, still O(1) | Tee taps, Limit caps, Multi fans |
| `bufio.Scanner` | `Buffer()` + `Split()` | 64K ceiling, borrowed bytes |
| `json.Decoder` | `More()` loop, strict mode | `More()` means another element |
| channels | `close` broadcasts EOF | Close to signal, nil to mute |
| `exec` pipes | drain pipe, then `Wait` | Drink before you Wait |
| SSE / HTTP | `Flush` server, drain client | Flush to push, drain to reuse |
| `sql.Rows` | `defer Close` + check `Err()` | `Next()` lies on error |

The whole guide collapses to one sentence: **everything is an `io.Reader` until it needs structure (`Scanner`), meaning (`Decoder`), a value type (channels), or a boundary (`exec` / `http` / `sql`) — and at every layer the win is the same: hold the reader, not the data.**

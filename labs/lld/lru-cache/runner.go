package lrucache

import (
	"bufio"
	"fmt"
	"io"
	"strconv"
	"strings"
)

// DemoScript is the static script. It is compiled into the binary, so a run
// with -demo needs no console. With capacity 2, LRU and LFU evict different
// keys at PUT c.
const DemoScript = `
# run with capacity 2
PUT a 1
PUT b 2
GET a
GET a
GET b
PUT c 3    # full: LRU evicts a (least recent), LFU evicts b (lowest frequency)
GET a
GET b
GET c
DELETE c
SIZE
`

// Runner reads commands from any io.Reader, runs each one on the cache, and
// writes one result line for each. The static script and the console use the same Runner.
type Runner struct {
	cache *Cache[string, string]
	out   io.Writer
	Echo  bool // write "> line" before each result, for a script or a pipe
}

func NewRunner(c *Cache[string, string], out io.Writer) *Runner {
	return &Runner{cache: c, out: out}
}

// Run reads lines until EOF or EXIT. A bad line writes an ERROR result and
// the run goes on. Run returns only a read error.
func (r *Runner) Run(in io.Reader) error {
	sc := bufio.NewScanner(in)
	for sc.Scan() {
		line := sc.Text()
		if i := strings.IndexByte(line, '#'); i >= 0 {
			line = line[:i] // a comment runs to the end of the line
		}
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		if r.Echo {
			fmt.Fprintf(r.out, "> %s\n", line)
		}
		cmd, err := Parse(line)
		if err != nil {
			fmt.Fprintf(r.out, "ERROR: %v\n", err)
			continue
		}
		if cmd.Op == OpExit {
			return nil
		}
		fmt.Fprintln(r.out, r.exec(cmd))
	}
	return sc.Err()
}

func (r *Runner) exec(c Command) string {
	switch c.Op {
	case OpPut:
		if k, evicted := r.cache.Put(c.Key, c.Value); evicted {
			return "OK, evicted " + k
		}
		return "OK"
	case OpGet:
		if v, ok := r.cache.Get(c.Key); ok {
			return v
		}
		return "NOT FOUND"
	case OpDelete:
		if r.cache.Delete(c.Key) {
			return "DELETED"
		}
		return "NOT FOUND"
	case OpSize:
		return strconv.Itoa(r.cache.Len())
	}
	return fmt.Sprintf("ERROR: no handler for op %d", c.Op) // Parse returns only the ops above
}

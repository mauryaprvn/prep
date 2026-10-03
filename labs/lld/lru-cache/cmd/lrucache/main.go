// Command lrucache runs cache commands from the built-in script (static input)
// or from standard input (dynamic input).
//
//	go run ./cmd/lrucache -demo                # static input, LRU
//	go run ./cmd/lrucache -demo -policy lfu    # static input, LFU
//	go run ./cmd/lrucache                      # dynamic input: type commands, EXIT or Ctrl-D to stop
//	go run ./cmd/lrucache < commands.txt       # dynamic input from a file
package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"strings"

	"prep/lrucache"
)

func main() {
	capacity := flag.Int("capacity", 2, "the most keys the cache holds")
	policyName := flag.String("policy", "lru", "eviction policy: lru or lfu")
	demo := flag.Bool("demo", false, "run the built-in script instead of standard input")
	flag.Parse()

	policy, err := lrucache.NewPolicy[string](*policyName)
	if err != nil {
		fail(err)
	}
	cache, err := lrucache.New[string, string](*capacity, policy)
	if err != nil {
		fail(err)
	}

	var in io.Reader = os.Stdin
	if *demo {
		in = strings.NewReader(lrucache.DemoScript)
	}
	interactive := !*demo && isTerminal(os.Stdin)
	if interactive {
		fmt.Fprintln(os.Stderr, "commands: PUT key value | GET key | DELETE key | SIZE | EXIT")
	}

	runner := lrucache.NewRunner(cache, os.Stdout)
	runner.Echo = !interactive // a person at a terminal already sees each line
	if err := runner.Run(in); err != nil {
		fail(err)
	}
}

func isTerminal(f *os.File) bool {
	st, err := f.Stat()
	return err == nil && st.Mode()&os.ModeCharDevice != 0
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "lrucache:", err)
	os.Exit(1)
}

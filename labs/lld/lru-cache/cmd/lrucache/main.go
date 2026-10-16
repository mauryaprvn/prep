// Command lrucache runs cache commands from the static script (DemoScript)
// or from the console (standard input).
//
//	go run ./cmd/lrucache -demo                # static script, LRU
//	go run ./cmd/lrucache -demo -policy lfu    # static script, LFU
//	go run ./cmd/lrucache                      # console: type commands, EXIT or Ctrl-D to stop
//	go run ./cmd/lrucache < commands.txt       # console, from a file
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

	var in io.Reader = os.Stdin // Console
	if *demo {
		in = strings.NewReader(lrucache.DemoScript) // StaticScript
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

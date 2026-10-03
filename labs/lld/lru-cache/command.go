package lrucache

import (
	"fmt"
	"strings"
)

// Op is the operation of one input line.
type Op int

const (
	OpPut Op = iota + 1
	OpGet
	OpDelete
	OpSize
	OpExit
)

// Command is one parsed input line. It is a value: nothing changes it after Parse.
type Command struct {
	Op    Op
	Key   string
	Value string
}

// grammar holds each command word and its number of arguments.
var grammar = map[string]struct {
	op   Op
	args int
}{
	"PUT":    {OpPut, 2},
	"GET":    {OpGet, 1},
	"DELETE": {OpDelete, 1},
	"SIZE":   {OpSize, 0},
	"EXIT":   {OpExit, 0},
}

// Parse turns one line into a Command. The command word is case-insensitive;
// keys and values are single tokens and keep their case.
func Parse(line string) (Command, error) {
	f := strings.Fields(line)
	if len(f) == 0 {
		return Command{}, fmt.Errorf("empty line")
	}
	word := strings.ToUpper(f[0])
	g, ok := grammar[word]
	if !ok {
		return Command{}, fmt.Errorf("unknown command %q", f[0])
	}
	if got := len(f) - 1; got != g.args {
		return Command{}, fmt.Errorf("%s takes %d argument(s), got %d", word, g.args, got)
	}
	c := Command{Op: g.op}
	if g.args >= 1 {
		c.Key = f[1]
	}
	if g.args == 2 {
		c.Value = f[2]
	}
	return c, nil
}

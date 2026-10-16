// Package filesystem is an in-memory file system with directories, files,
// hard links and open handles. The note is markdown/lld/file-system-lld.md.
package filesystem

import (
	"errors"
	"io/fs"
)

// Flag says how OpenFile opens a file. Flags combine with |.
type Flag uint8

const (
	Create Flag = 1 << iota // make the file when the name is free
	Trunc                   // empty the file when it opens
	Append                  // put each Write at the end of the file
)

// The errors. Each FS method wraps them in an *fs.PathError, so a caller
// tests them with errors.Is.
var (
	ErrNotExist = fs.ErrNotExist // no entry has the name
	ErrExist    = fs.ErrExist    // the name is taken
	ErrInvalid  = fs.ErrInvalid  // a bad path, or a directory moved into itself
	ErrClosed   = fs.ErrClosed   // the handle is closed
	ErrNotDir   = errors.New("not a directory")
	ErrIsDir    = errors.New("is a directory")
	ErrNotEmpty = errors.New("directory not empty")
	ErrNoSpace  = errors.New("no space left")
)

// Info describes one name. It is an immutable copy: a later change to the
// file does not change an Info that a caller holds.
type Info struct {
	Name  string
	Ino   uint64 // the inode number; all names of one file have the same Ino
	IsDir bool
	Size  int64 // the length of the content; 0 for a directory
	Links int   // the number of names of a file; 1 for a directory
}

// node is called by the walk, Stat, ReadDir and Find; implemented by *file
// and *dir. A directory entry points at a node: an inode.
type node interface {
	info(name string) Info
}

// Filter is called by FS.Find; implemented by NameMatch, LargerThan, Files,
// And, or any func of this type. It must not call the FS, because Find runs
// it while it holds the namespace lock.
type Filter func(path string, info Info) bool

func pathErr(op, path string, err error) error {
	return &fs.PathError{Op: op, Path: path, Err: err}
}

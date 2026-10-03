package logging

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type fakeClock struct{ t time.Time }

func (c *fakeClock) Now() time.Time          { return c.t }
func (c *fakeClock) Advance(d time.Duration) { c.t = c.t.Add(d) }

func read(t *testing.T, path string) string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestRotateKeepsNewestBackups(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "app.log")
	w, err := OpenRotatingFile(RotateConfig{Path: path, MaxBytes: 10, Backups: 2})
	if err != nil {
		t.Fatal(err)
	}
	for _, line := range []string{"aaaaaaa\n", "bbbbbbb\n", "ccccccc\n", "ddddddd\n"} {
		w.Write([]byte(line)) // each line is 8 bytes; two never fit in 10
	}
	w.Close()
	got := []string{read(t, path), read(t, path+".1"), read(t, path+".2")}
	want := []string{"ddddddd\n", "ccccccc\n", "bbbbbbb\n"} // "a" fell off the end
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("file %d: %q, want %q", i, got[i], want[i])
		}
	}
	if _, err := os.Stat(path + ".3"); !os.IsNotExist(err) {
		t.Fatal("kept more than Backups files")
	}
}

func TestBrokenFileUsesFallbackThenRecovers(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "logs")
	os.Mkdir(dir, 0o755)
	path := filepath.Join(dir, "app.log")
	var fb bytes.Buffer
	clk := &fakeClock{t: t0}
	w, err := OpenRotatingFile(RotateConfig{Path: path, MaxBytes: 10, Backups: 1,
		Fallback: &fb, MinRetry: time.Second, MaxRetry: 4 * time.Second, Now: clk.Now})
	if err != nil {
		t.Fatal(err)
	}
	w.Write([]byte("one.....\n"))
	os.RemoveAll(dir) // the disk "fails": rotation cannot rename

	w.Write([]byte("two.....\n")) // rotate fails → Broken, retry in 1s
	if w.State() != FileBroken || !strings.Contains(fb.String(), "two") {
		t.Fatalf("state %v, fallback %q", w.State(), fb.String())
	}
	clk.Advance(time.Second)
	w.Write([]byte("three...\n")) // reopen fails → wait doubles to 2s
	clk.Advance(time.Second)
	w.Write([]byte("four....\n")) // 1s < 2s: fallback, no reopen
	if w.Lost() != 3 || w.State() != FileBroken {
		t.Fatalf("lost %d, state %v", w.Lost(), w.State())
	}

	os.Mkdir(dir, 0o755) // the disk is back
	clk.Advance(time.Second)
	w.Write([]byte("five....\n"))
	if w.State() != FileOpen || read(t, path) != "five....\n" {
		t.Fatalf("state %v, file %q", w.State(), read(t, path))
	}
	w.Close()
}

func TestReopenAfterExternalRename(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "app.log")
	w, _ := OpenRotatingFile(RotateConfig{Path: path, MaxBytes: 1 << 20, Backups: 1})
	w.Write([]byte("old\n"))
	os.Rename(path, path+".rotated") // logrotate moves the file
	w.Write([]byte("lost to old inode\n"))
	w.Reopen() // SIGHUP handler
	w.Write([]byte("new\n"))
	w.Close()
	if read(t, path) != "new\n" || !strings.Contains(read(t, path+".rotated"), "old inode") {
		t.Fatal("Reopen did not switch to the new file")
	}
}

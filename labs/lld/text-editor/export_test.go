package texteditor

import (
	"errors"
	"strings"
	"testing"
)

func TestPlainText(t *testing.T) {
	e, _ := runningExample(t)
	var b strings.Builder
	if err := (PlainText{}).Export(&b, e.Snapshot()); err != nil {
		t.Fatal(err)
	}
	if b.String() != "The quick fox jumps." {
		t.Fatalf("plain text = %q", b.String())
	}
}

func TestHTML(t *testing.T) {
	e, _ := runningExample(t)
	mustSelect(t, e, 20, 20)
	e.Paste("\n<done> & dusted")
	mustSelect(t, e, 22, 26)
	e.ToggleAttr(Italic)
	e.Format(func(s Style) Style { s.Font, s.Size = "Georgia", 12; return s })

	var b strings.Builder
	if err := (HTML{}).Export(&b, e.Snapshot()); err != nil {
		t.Fatal(err)
	}
	want := "<p>The <b>quick</b> fox jumps.</p>\n" +
		`<p>&lt;<span style="font-family:Georgia;font-size:12pt"><i>done</i></span>&gt; &amp; dusted</p>` + "\n"
	if b.String() != want {
		t.Fatalf("html =\n%s\nwant\n%s", b.String(), want)
	}
}

type failWriter struct{}

func (failWriter) Write([]byte) (int, error) { return 0, errors.New("disk full") }

func TestSaveErrorKeepsModified(t *testing.T) {
	e, c := newEditor(fox)
	typeKeys(e, c, ">")
	if err := e.Save(failWriter{}, PlainText{}); err == nil {
		t.Fatal("Save did not fail")
	}
	if !e.Modified() {
		t.Fatal("a failed save cleared Modified")
	}
}

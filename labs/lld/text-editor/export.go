package texteditor

import (
	"bufio"
	"fmt"
	"html"
	"io"
	"strings"
)

// Exporter is called by Editor.Save and by autosave writers; implemented by
// PlainText and HTML. It writes one Snapshot in one file format.
type Exporter interface {
	Export(w io.Writer, s Snapshot) error
}

// PlainText writes the text and drops the styles.
type PlainText struct{}

func (PlainText) Export(w io.Writer, s Snapshot) error {
	bw := bufio.NewWriter(w)
	for text := range s.Runs(s.All()) {
		bw.WriteString(text)
	}
	return bw.Flush()
}

// HTML writes each line as a paragraph and each style as tags.
type HTML struct{}

func (HTML) Export(w io.Writer, s Snapshot) error {
	bw := bufio.NewWriter(w)
	bw.WriteString("<p>")
	for text, st := range s.Runs(s.All()) {
		open, end := tags(st)
		for i, line := range strings.Split(text, "\n") {
			if i > 0 {
				bw.WriteString("</p>\n<p>")
			}
			if line != "" {
				bw.WriteString(open + html.EscapeString(line) + end)
			}
		}
	}
	bw.WriteString("</p>\n")
	return bw.Flush()
}

var attrTags = []struct {
	attr      Attr
	open, end string
}{{Bold, "<b>", "</b>"}, {Italic, "<i>", "</i>"}, {Underline, "<u>", "</u>"}}

// tags returns the tags that open and close a run in style st.
func tags(st Style) (open, end string) {
	var css []string
	if st.Font != "" {
		css = append(css, "font-family:"+st.Font)
	}
	if st.Size != 0 {
		css = append(css, fmt.Sprintf("font-size:%dpt", st.Size))
	}
	if len(css) > 0 {
		open, end = `<span style="`+html.EscapeString(strings.Join(css, ";"))+`">`, "</span>"
	}
	for _, t := range attrTags {
		if st.Attrs&t.attr != 0 {
			open, end = open+t.open, t.end+end
		}
	}
	return open, end
}

# Text Editor and Word Processor LLD

## 1. Interview Positioning

- Buffer: what does one key cost in the middle of a 10 MB document?
- Styles: where does the bold of a word live, so that one undo restores text and format?
- Undo: what does the history keep, so that undo of a 10 MB delete copies no text?
- Steps: which keys does one Ctrl+Z remove?
- Saved: how does the editor know that the text differs from the file, also after an undo?
- Autosave: how does a 500 ms disk write run while the user types?
- Views: a second view has its own caret. What tells it where its caret moved?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a text editor that is also a simple word processor. It opens a file and shows the text with a caret. Typed text goes in at the caret or in place of the selection. Backspace and Delete remove text, and cut, copy and paste move it. A format command sets the style of text: bold, italic or underlined, its font and its size. Each change goes into the history: undo and redo revert and repeat one step, and text typed without a pause is one step. Replace all changes each match in one step. Save writes the document to a writer, such as a file, as plain text or HTML. The autosaver writes a snapshot to a recovery file with no wait for the disk. The editor knows whether the document has unsaved changes, and tells each listener, such as a view, about each change.

The design is the core of a word processor in one process. It leaves out layout (line wrap, pages, glyphs), the screen, spell check, tables, images and collaboration. The UI turns a pixel into a `Pos` and a key into text, so the core never sees pixels or key codes, and a test drives it with plain calls and a fake clock.

![The components of the text editor](assets/text-editor-lld/00-components.svg)

The UI calls `Editor` for each key, click and menu command. Layers 1 to 7 derive each box. The running example: the file holds `The fox jumps.`. The user puts the caret before `fox` and types `quick `, then selects `quick` and presses Ctrl+B:

![After Ctrl+B on quick: two buffers and four pieces](assets/text-editor-lld/01-running-example.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Type` | Put text in place of the selection, in the typing style. Keys without a pause join one undo step. | Yes |
| `Backspace` / `Delete` | Remove the selection, or one rune before or after the caret. | Yes |
| `Paste` / `Cut` | Insert text, or remove the selection, as one undo step. | Yes |
| `Format` / `ToggleAttr` | Change the style of the selection. At a caret, set the style of the next typed text. | Yes |
| `ReplaceAll` | Replace each match of a query as one undo step. | Yes |
| `Undo` / `Redo` | Revert or repeat one step, and put back its selection. | Yes |
| `Select` | Move the caret or the selection. End the open undo step. | No |
| `Copy` / `FindAll` | Return the selected text, or the range of each match. | No |
| `Snapshot` | Return a frozen copy of the text for another goroutine. | No |
| `Save` | Write a snapshot with an `Exporter`, and remember the saved version. | No |
| `Modified` | Say whether the text differs from the last save. | No |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Rune | One Unicode code point. Each position and each length counts runes. |
| Position | A place between two runes, of type `Pos`. 0 is before the first rune. |
| Selection | The anchor, where the user started to select, and the head, where the caret is now. An empty selection is a caret. |
| Original buffer | The runes of the loaded file. Nothing writes to it after the load. |
| Add buffer | Each rune that the user inserted, in the order of insertion. It only grows. |
| Piece | A start, a length and a style in one buffer. The text is the pieces in order. |
| Piece table | The two buffers and the list of pieces. |
| Style | The character format: bold, italic, underline, font and size. Each piece has one. |
| Run | The longest span of text with one style. An exporter writes one run at a time. |
| Change | One edit of the piece list: at index `at`, the pieces `out` became the pieces `in`. |
| Step | One undo step: the changes of one user action, with the selection before and after them. |
| Open step | The last step, while more keys of its kind can join it. |
| Typing pause | One second with no key. After it, the next key starts a new step. |
| Pending style | The style for the next text typed at the caret. Ctrl+B with no selection sets it. |
| Delta | What one change did to the text: at a position, some runes removed and some inserted. |
| Snapshot | A frozen copy of the text that any goroutine can read with no lock. |
| Version | The id of the top undo step. The editor keeps the version of the last save. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| How large is a document? | Up to 10 MB of text. A key must cost microseconds at that size, so no key may move the text. Layer 1. |
| A plain text editor, or a word processor? | A word processor: each rune has a style. Layer 2. |
| What does one undo revert? | One user action. Keys typed with no pause are one action. Layers 3 and 4. |
| A linear history or an undo tree? | Linear. A new edit after an undo drops the redo stack. |
| Who else reads the text while the user types? | Autosave and export. Each reads a `Snapshot` on its own goroutine. Layer 6. |
| Do other views show the document? | Yes, each with its own caret. Each change sends a `Delta`. Layer 7. |
| What does a position count? | Runes. A UI that counts UTF-16 units or bytes converts at its edge. |
| What does Ctrl+B do with no selection? | It sets the pending style for the next typed text, as Word and Google Docs do. |
| Which file formats? | Plain text in. Plain text and HTML out, each through an `Exporter`. |

**Assumptions:** one process, one user, and one goroutine that owns the editor; text up to 10 MB; positions in runes; character styles only.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Fast keys | The user types in the middle of a 10 MB report. | A key costs microseconds, for any text size. No key moves text. |
| Styled text | The user selects `quick` and presses Ctrl+B. | `quick` is bold; the rest keeps its style. |
| Exact undo of a format | `quick` is bold. The user selects `The quick`, presses Ctrl+B, then Ctrl+Z. | `quick` is bold again, and `The ` is plain again. |
| Undo of a large delete | The user selects all 10 MB, presses Delete, then Ctrl+Z. | The text comes back. The history held a few pieces. |
| One step per action | The user types `quick ` and presses Ctrl+Z. | The six keys go away in one undo. |
| New step after a pause | The user types `quick `, waits two seconds, and types `red `. | Ctrl+Z removes `red ` and keeps `quick `. |
| Replace all | The user replaces each `cat` with `tiger`. | One Ctrl+Z gives back each `cat`. |
| Unsaved changes | The user saves, types a key, then presses Ctrl+Z. | `Modified` is true after the key and false after the undo. |
| Autosave | Autosave writes a snapshot while the user types. | No key waits for the disk. The recovery file never goes back to an older text. |
| Other views | A second view shows the same document with its own caret. | When the user types above it, that caret stays on the same word. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Fast Keys

**Requirement:** the user types in the middle of a 10 MB report. Each key costs microseconds, for any text size.

**First attempt: one array of runes.**

```text
text      [ 5 million runes | caret | 5 million runes ]   40 MB
key 'q'   slices.Insert at the caret: move 20 MB          0.8 ms
key 'u'   move the same 20 MB again                       0.8 ms
```

**Fails because:** each key moves half of the text, which breaks Fast keys. A gap buffer makes keys at one place fast, but a jump of the caret copies 40 MB, and the array still changes in place, so autosave needs a full copy or a lock (Layer 6).

**Invariant (safety):** the original buffer never changes and the add buffer only grows, so no edit moves a rune, and a piece stays valid for the life of the document.

**Smallest change:** the piece table. Two buffers and a list of pieces; an edit appends to the add buffer and changes only the list. `replace` builds the new piece, and `splice` keeps the parts of the end pieces outside the range and joins neighbours:

```go
// replace returns the Change that puts text, in style st, in place of r.
func (d *Document) replace(r Range, text string, st Style) Change {
	var mid []piece
	if text != "" {
		n := len(d.add)
		d.add = append(d.add, []rune(text)...)
		mid = []piece{{src: added, start: n, len: len(d.add) - n, style: st}}
	}
	return d.splice(r, mid)
}

// splice returns the Change that puts the pieces mid in place of the text in r.
func (d *Document) splice(r Range, mid []piece) Change {
	i, off := d.find(r.Start)
	j, endOff := d.find(r.End)
	if endOff > 0 {
		j++ // the piece that holds r.End keeps its tail
	}
	lo, hi := max(i-1, 0), min(j+1, len(d.pieces))
	in := slices.Clone(d.pieces[lo:i]) // the left neighbour
	if off > 0 {
		in = append(in, d.pieces[i].cut(0, off)) // r starts inside a piece: keep its head
	}
	in = append(in, mid...) // the pieces inside r are not copied, so they drop out
	if endOff > 0 {
		last := d.pieces[j-1]
		in = append(in, last.cut(endOff, last.len)) // keep the tail after r
	}
	in = append(in, d.pieces[j:hi]...) // the right neighbour
	inserted := 0
	for _, p := range mid {
		inserted += p.len
	}
	return Change{at: lo, out: slices.Clone(d.pieces[lo:hi]), in: join(in),
		delta: Delta{At: r.Start, Removed: r.Len(), Inserted: inserted}}
}
```

`join` merges two neighbours when the second starts where the first ends, in the same buffer, with the same style. So keys typed at one place extend one piece, and the list grows only when the caret jumps. In the lab, a key costs about 0.5 µs with few pieces and about 18 µs with 10,000 pieces.

### Your turn

The text is `o[0,14)`, `The fox jumps.`. The user types `q` at position 4, then `u`. What is the piece list after each key?

<details><summary>Answer</summary>After q: o[0,4) a[0,1) o[4,14). The piece splits in three. After u: o[0,4) a[0,2) o[4,14). a[0,1) ends at 1 and the new a[1,2) starts at 1 with the same style, so join makes one piece.</details>

> [!IMPORTANT]
> **P1. Never move the data: edit a list of pointers into buffers that only grow.** Holds when the old data must stay readable, and edits are small next to the data.

## 7. Layer 2: Styles

**Requirement:** the user selects `quick` and presses Ctrl+B. `quick` becomes bold, and the rest keeps its style.

**First attempt: a second list of style runs beside the text.**

```text
text     The quick fox jumps.
styles   [0,4) plain   [4,9) bold   [9,20) plain
insert   "red " at 4: shift every style run after 4 by 4
undo     restore the text, then restore the style list too
```

**Fails because:** each insert and delete must also shift the style list, and an undo must restore two structures in step. One missed shift makes the wrong word bold. That breaks Styled text.

**Invariant (safety):** each rune has exactly one style, the style of the piece that holds it, and one `Change` records an edit of text or style.

**Smallest change:** a `Style` field in each piece. `format` cuts the pieces at both ends of the range and gives the pieces inside the new style, through the same `splice`:

```go
// format returns the Change that gives the text in r the style fn returns.
func (d *Document) format(r Range, fn func(Style) Style) Change {
	mid := d.cover(r) // copies of the pieces in r, cut at both ends
	for k := range mid {
		mid[k].style = fn(mid[k].style)
	}
	return d.splice(r, mid)
}
```

`ToggleAttr` turns bold on for all of a selection that is only partly bold, and off when all of it is bold. A format that changes nothing returns a change whose `in` equals its `out`, and `commit` drops it.

> [!IMPORTANT]
> **P2. Keep a property in the same record as the data that it describes.** Holds when every edit of the data can change the property, and one undo must restore both.

## 8. Layer 3: Exact Undo

**Requirement:** `quick` is bold and `The ` is plain. The user selects `The quick`, presses Ctrl+B, then Ctrl+Z. `quick` is bold again, and `The ` is plain again. An undo of a 10 MB delete copies no text.

**First attempt: a hand-written inverse for each kind of edit.**

```text
before   "The quick"      "quick" bold, "The " plain
Ctrl+B   BoldOn [0, 9)    inverse: BoldOff [0, 9)
Ctrl+Z   BoldOff [0, 9)   "The quick" all plain
wanted                    "quick" bold, "The " plain
```

**Fails because:** the inverse of a format depends on the old style of each rune, so the command must save the old styles anyway, and each kind of edit needs its own inverse code. That breaks Exact undo of a format. A copy of the text for each step fails the other way: 1,000 steps of a 40 MB array need 40 GB.

**Invariant (safety):** each `Change` keeps the pieces that it replaced, and undo runs only after every later change is undone, so the inverse always fits.

**Smallest change:** every edit returns a `Change`: at index `at`, the pieces `out` became the pieces `in`. The inverse swaps them, and `apply` is the only code that changes the piece list:

![The Change of Backspace on "quick fox ", and its inverse](assets/text-editor-lld/02-change-and-undo.svg)

```go
// apply puts c into the piece list. It is the only code that changes pieces.
func (d *Document) apply(c Change) {
	d.pieces = slices.Replace(d.pieces, c.at, c.at+len(c.out), c.in...)
	d.size += c.delta.Inserted - c.delta.Removed
}

func (c Change) inverse() Change {
	d := c.delta
	return Change{at: c.at, out: c.in, in: c.out, delta: Delta{At: d.At, Removed: d.Inserted, Inserted: d.Removed}}
}

func (e *Editor) Undo() bool {
	s, ok := e.hist.popUndo()
	if !ok {
		return false
	}
	for _, c := range slices.Backward(s.changes) {
		e.apply(c.inverse()) // put the old pieces back, last change first
	}
	e.sel, e.pending = s.before, nil
	return true
}
```

Two facts keep the inverse exact. The buffers keep each rune, so the old pieces still point at the right runes. Undo is last in, first out, so the piece list is exactly as that change left it, and `at` is still correct. `out` and the left neighbour in `in` are clones: if `join` grew a piece of `d.pieces` in place, an earlier change would change too.

### Your turn

The pieces are `o[0,4) a[0,5)B a[5,6) o[4,14)`. The user deletes `[4, 14)`, `quick fox `, then presses Ctrl+Z. What is the change, and what does undo apply?

<details><summary>Answer</summary>The delete keeps the tail o[8,14) and drops a[0,5)B and a[5,6): at 0, out [o[0,4) a[0,5)B a[5,6) o[4,14)], in [o[0,4) o[8,14)]. Undo applies the inverse: out and in swap, so the old pieces come back, and quick is bold again.</details>

> [!IMPORTANT]
> **P3. Record each edit as the old and new values of what it replaced, so that the inverse is a swap.** Holds when the old values stay valid, and undo runs in reverse order.

## 9. Layer 4: Undo Steps

**Requirement:** the user types `quick ` and presses Ctrl+Z: the six keys go away in one undo. The user types `quick `, waits two seconds, types `red `, and Ctrl+Z removes only `red `.

**First attempt: one step for each key.**

```text
type     q u i c k _       6 steps
Ctrl+Z   removes "_"       1 of 6
40 keys  40 presses of Ctrl+Z for one sentence
```

**Fails because:** one undo removes one key, not one action, which breaks One step per action. One step until the caret moves fails the other way: ten minutes of typing with no caret move becomes one step.

**Invariant (safety):** a key joins the open step only when it is of the same kind and comes within `TypingPause` of the last change. A caret move, `Save`, `Undo` or another kind of edit closes the step.

**Smallest change:** `History.record` joins changes into the open step by kind and time:

```go
func (h *History) record(kind stepKind, changes []Change, before, after Selection, now time.Time) {
	h.redo = nil
	if s := h.open; s != nil && s.kind == kind && now.Sub(s.last) < TypingPause {
		s.changes = append(s.changes, changes...)
		s.after, s.last = after, now
		return
	}
	h.ids++
	s := &step{id: h.ids, kind: kind, changes: changes, before: before, after: after, last: now}
	h.undo = append(h.undo, s)
	h.open = nil
	if kind != single {
		h.open = s
	}
}
```

`Paste`, `Cut`, `Format` and `ReplaceAll` record `single` steps, which never stay open. `ReplaceAll` replaces each match from the last to the first, so an edit never moves a match that is still to come, and records all the changes as one step. A new edit after an undo clears the redo stack.

> [!IMPORTANT]
> **P4. Group events into one user action by their kind and the time between them.** Holds when the user thinks of a burst of the same input as one act.

## 10. Layer 5: Unsaved Changes

**Requirement:** the user saves, types a key, then presses Ctrl+Z. `Modified` is true after the key and false after the undo.

**First attempt: a dirty flag that an edit sets and a save clears.**

```text
save      dirty = false
key 'x'   dirty = true
Ctrl+Z    the text equals the file again; dirty stays true
```

**Fails because:** an undo back to the saved text does not clear the flag, which breaks Unsaved changes. A flag that undo clears is wrong too: an undo of a step from before the save makes the text differ again.

**Invariant (safety):** `Modified` is true exactly when the id of the top undo step differs from the id at the last save.

**Smallest change:** the version is the id of the top step. `Save` closes the open step and stores the version; `Modified` compares:

```go
func (e *Editor) Save(w io.Writer, x Exporter) error {
	e.hist.close() // else the next key joins the saved step, and Modified stays false
	if err := x.Export(w, e.doc.Snapshot()); err != nil {
		return err // saved does not change, so Modified stays true
	}
	e.saved = e.hist.version()
	return nil
}

func (e *Editor) Modified() bool { return e.hist.version() != e.saved }
```

> [!WARNING]
> `Save` must close the open step. Else the keys after the save join the saved step, its id does not change, and `Modified` stays false while the text differs from the file.

> [!IMPORTANT]
> **P5. Derive a dirty bit from a version, not from a flag.** Holds when undo can return the state to a saved version.

## 11. Layer 6: Autosave

**Requirement:** autosave writes the text to a recovery file every 30 seconds while the user types. No key waits for the disk, and the recovery file never goes back to an older text.

**First attempt: a mutex on the `Document`, held while the autosaver writes.**

```text
t=0 ms     autosave: lock; write 10 MB to a slow disk
t=0-500    each key waits for the lock
every 30 s the editor stops for up to 500 ms
```

**Fails because:** a key waits for the disk, which breaks Autosave. Two writer goroutines fail the other way: they can finish out of order, and an older text overwrites a newer one.

**Invariant (safety):** one goroutine owns the `Editor`; other goroutines read only a `Snapshot`, and no goroutine writes a buffer index that a snapshot can see. One writer writes snapshots in order, so the recovery file never goes back.

**Smallest change:** `Snapshot` copies the piece list and shares both buffers: the original buffer never changes, and an append to the add buffer writes only past the length that the snapshot holds. `Autosaver` keeps a mailbox of one snapshot, and `Offer` replaces a snapshot that still waits:

![Autosave while the user types](assets/text-editor-lld/04-autosave.svg)

```go
// Offer queues s and never blocks. It replaces a snapshot that still waits,
// because s holds all of its text. Only the editor goroutine calls Offer.
func (a *Autosaver) Offer(s Snapshot) {
	select {
	case <-a.next: // drop the older snapshot
	default:
	}
	a.next <- s // cannot block: the editor goroutine is the only sender
}

func (a *Autosaver) run() {
	defer close(a.done)
	for s := range a.next { // one writer: snapshots are written in order
		a.err = a.write(s)
	}
}
```

In step 8 of the figure, v3 replaces v2, which still waits, so the writer never writes v2. The editor goroutine pays only the copy of the piece list: about 0.5 MB for 10,000 pieces. The write function writes a temp file and renames it, so a crash leaves the old copy or the new one.

> [!IMPORTANT]
> **P6. Give other goroutines an immutable snapshot, and keep only the newest one in a mailbox of one.** Holds when the reader needs only the latest state, and a snapshot is cheap to make.

## 12. Layer 7: Change Events

**Requirement:** a second view shows the same document with its own caret on `jumps`. The user types `quick ` above it, and that caret stays on `jumps`.

**First attempt: the view keeps its caret as a position, and redraws on each change.**

```text
view B     caret at 8, before "jumps" in "The fox jumps."
user       types "quick " at 4
text       "The quick fox jumps."
view B     caret still 8: now inside "quick"
```

**Fails because:** the position of the caret did not move with the text, which breaks Other views. The view cannot know what changed without a description of the change.

**Invariant (safety):** every change goes through `Editor.apply`, so each listener gets its `Delta` and the history records it.

**Smallest change:** each `Change` carries a `Delta`, and `Editor.apply` tells each `Listener`. A view maps its own positions with `Delta.Map`:

![Type "q", type "u", then Ctrl+Z](assets/text-editor-lld/05-type-and-undo.svg)

```go
// apply changes the document and tells each listener.
func (e *Editor) apply(c Change) {
	e.doc.apply(c)
	for _, l := range e.listeners {
		l.Changed(c.delta)
	}
}

func (d Delta) Map(p Pos) Pos {
	switch {
	case p <= d.At:
		return p
	case p >= d.At+Pos(d.Removed):
		return p + Pos(d.Inserted-d.Removed)
	}
	return d.At + min(p-d.At, Pos(d.Inserted)) // inside removed text
}
```

An undo of a step with two changes sends two deltas, last change first, and a view must map them in that order. A listener runs on the editor goroutine, inside `apply`, so it must return fast and must not call the `Editor`; real work runs on another goroutine with a `Snapshot`.

### Your turn

View B has its caret at 8. The user types `quick ` at 4: one delta `{At 4, Removed 0, Inserted 6}`. Where is the caret of view B?

<details><summary>Answer</summary>At 14. 8 is after the change point plus the removed runes (4 + 0), so Map adds Inserted − Removed = 6. The caret stays before jumps.</details>

> [!IMPORTANT]
> **P7. Publish what changed as a position delta, and let each reader map its own positions.** Holds when readers keep positions of their own, and deltas arrive in the order of the changes.

## 13. How We Derive the Entities

**Nouns:** editor, writer, caret, selection, style, font, size, change, history, step, pause, range, document, plain text, html, autosaver, snapshot, recovery file, unsaved changes, listener; from the requirements: piece, piece table, delta, exporter.

| Noun | Becomes | Reason |
|---|---|---|
| Editor | Entity → `Editor` | The one stateful entry point that the UI calls. It owns the document, the selection and the history. |
| Document | Entity → `Document` | Layer 1: the piece table that the editor changes. |
| Piece table | Entity → `pieceTable` | Layer 1: two buffers and the pieces that put them in order. `Document` and `Snapshot` embed it. |
| Piece | Value Object → `piece` | Layers 1 and 2: a span of one buffer with one style. Without it, an edit moves text. |
| Change | Event → `Change` | Layer 3: an immutable record that an edit happened. Undo applies its inverse. |
| Delta | Value Object → `Delta` | Layer 7: what one change did to the text, in positions that a listener can use. |
| History | Entity → `History` | Layer 4: the undo and redo stacks, which change with each step. |
| Step | Entity → `step` | Layer 4: it has an id, and it grows while keys join it. |
| Selection | Value Object → `Selection` | Two positions with no identity. |
| Caret | Attribute → `Selection.Head` | An empty selection is a caret, so the caret needs no type. |
| Style | Value Object → `Style` | Layer 2: the character format of a piece, compared with `==`. |
| Snapshot | Value Object → `Snapshot` | Layer 6: a frozen copy of the text that any goroutine can read. |
| Autosaver | Entity → `Autosaver` | Layer 6: a stateful component with its own goroutine and its mailbox. |
| Listener | Interface → `Listener` | Layer 7: a port. Views, the word count and the autosave flag receive each `Delta`. |
| Exporter | Interface → `Exporter` | A strategy that writes a `Snapshot` in one file format. |
| Plain text | Implementation → `PlainText` | Implements `Exporter`: it writes the text and drops the styles. |
| HTML | Implementation → `HTML` | Implements `Exporter`: each line as a paragraph and each style as tags. |
| Writer | Interface → `Writer` | A port: `io.Writer`. `Save` writes any writer, so tests use buffers. |
| Recovery file | Interface → `Autosaver.write` | Layer 6: a port, held as a func field. |
| Unsaved changes | Derived → `Editor.Modified` | Layer 5: computed from the top step id and the saved id. |
| Range | Value Object → `Range` | A span of text. `FindAll` returns each match as a `Range`. |
| Pause | Attribute → `step.last` | Layer 4: the time of the last change in a step. |
| Font | Attribute → `Style.Font` | A field of the style. |
| Size | Attribute → `Style.Size` | A field of the style, in points. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Editor      run each user action as one step; keep the selection; tell the listeners
Document    hold the text as a piece table; compute and apply each Change
pieceTable  hold two buffers and the pieces that put them in order
piece       point at a span of one buffer, with one style
Change      replace one span of pieces; give its exact inverse
History     keep the undo and redo stacks; join keys into the open step
step        hold the changes of one action and the selection before and after
Selection   hold the anchor and the head
Range       name a span of text: a match or a selection
Style       hold the character format of a piece
Delta       tell a listener what one change did to the text
Listener    receive each Delta: a view, the word count, the autosave flag
Snapshot    give a frozen copy of the text to any goroutine
Exporter    write a Snapshot in one file format
PlainText   write the text and drop the styles
HTML        write each line as a paragraph and each style as tags
Writer      take the bytes of a saved file: io.Writer
Autosaver   write the newest snapshot to the recovery file on its own goroutine
```

## 14. Core Types

The full code, with a test for each example in this note, is in [labs/lld/text-editor](../../labs/lld/text-editor/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Pos is a place between two runes. 0 is before the first rune.
type Pos int

// Attr is a set of character attributes.
type Attr uint8
const (
	Bold Attr = 1 << iota
	Italic
	Underline
)

// source names the buffer that a piece points into.
type source uint8
const (
	original source = iota // the loaded file; never changes
	added                  // every inserted rune; only appended to
)

// stepKind says which edits may join an open step.
type stepKind uint8
const (
	single  stepKind = iota // paste, cut, format, replace all: never extended
	typing                  // Type
	erasing                 // Backspace and Delete
)

// TypingPause ends an undo step.
const TypingPause = time.Second
```

### Value Types

```go
// Range is the half-open span [Start, End) of the text.
type Range struct{ Start, End Pos }

// Selection is what the user selected. An empty selection is a caret.
type Selection struct{ Anchor, Head Pos }

// Style is the character format of a run of text. It is an immutable value.
type Style struct {
	Attrs Attr
	Font  string // "" is the default font
	Size  int    // points; 0 is the default size
}

// Delta tells a Listener what one change did: Removed runes at At became Inserted runes.
type Delta struct {
	At       Pos
	Removed  int
	Inserted int
}

// piece is a run of text in one buffer, with one style. An edit makes new
// pieces and never changes a piece in the list.
type piece struct {
	src   source
	start int // the index of the first rune in the buffer
	len   int
	style Style
}

// Change is one edit of the piece list: at index at, the pieces out became
// the pieces in. It is immutable.
type Change struct {
	at      int
	out, in []piece
	delta   Delta
}

// Snapshot is a frozen copy of the text. Any goroutine can read it.
type Snapshot struct{ pieceTable }
```

### Interfaces

```go
// Listener is called by Editor after each change; implemented by views,
// the word count and the autosave flag. It must return fast and must not call the Editor.
type Listener interface {
	Changed(d Delta)
}

// Exporter is called by Editor.Save and by autosave writers; implemented by
// PlainText and HTML. It writes one Snapshot in one file format.
type Exporter interface {
	Export(w io.Writer, s Snapshot) error
}

// Writer is called by Exporter; implemented by a file or a buffer. It is io.Writer.
type Writer interface {
	Write(p []byte) (n int, err error)
}
```

### Entities

```go
// pieceTable is the text: two buffers and the pieces that put them in order.
type pieceTable struct {
	orig   []rune  // the loaded file
	add    []rune  // every inserted rune, in the order the user typed them
	pieces []piece // the text is these pieces, in this order
	size   int     // the sum of the piece lengths
}

// Document is the piece table that the editor changes. Its edits go through Editor.
type Document struct{ pieceTable }

type PlainText struct{}
type HTML struct{}

// step is one undo step: the changes of one user action, and the selection
// before and after them.
type step struct {
	id            int
	kind          stepKind
	changes       []Change
	before, after Selection
	last          time.Time // when the last change joined the step
}

// History holds the undo and redo stacks of steps.
type History struct {
	undo, redo []*step
	open       *step // the top undo step while more keys of its kind may join it
	ids        int   // the last step id given out
}

// Editor is the one entry point for a UI. One goroutine owns an Editor.
type Editor struct {
	doc       *Document
	sel       Selection
	pending   *Style // the style for the next text typed at the caret; nil: take it from the text
	hist      History
	saved     int // the history version of the last save
	listeners []Listener
	now       func() time.Time
}

// Autosaver writes snapshots to a recovery file on its own goroutine.
type Autosaver struct {
	next  chan Snapshot // capacity 1: the newest snapshot that waits
	write func(Snapshot) error
	done  chan struct{}
	err   error // the result of the last write; read it after done closes
}
```

## 15. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Listener {
        <<interface>>
        +Changed(d Delta) void
    }
    class Writer {
        <<interface>>
        +Write(p []byte) (int, error)
    }
    class Exporter {
        <<interface>>
        +Export(w Writer, s Snapshot) error
    }
    %% ── Concrete classes ──
    class Editor {
        -doc *Document
        -sel Selection
        -pending *Style
        -hist History
        -saved int
        -listeners []Listener
        -now func
        +Select(s Selection) error
        +Type(text string) void
        +Paste(text string) void
        +Backspace() void
        +Delete() void
        +Copy() string
        +Cut() string
        +Format(fn func) void
        +ToggleAttr(a Attr) void
        +ReplaceAll(query string, with string) int
        +Undo() bool
        +Redo() bool
        +Snapshot() Snapshot
        +Save(w Writer, x Exporter) error
        +Modified() bool
        +Subscribe(l Listener) void
        -commit(kind stepKind, after Selection, c Change) void
        -apply(c Change) void
    }
    class Document {
        +Snapshot() Snapshot
        -replace(r Range, text string, st Style) Change
        -format(r Range, fn func) Change
        -splice(r Range, mid []piece) Change
        -apply(c Change) void
    }
    class pieceTable {
        -orig []rune
        -add []rune
        -pieces []piece
        -size int
        +Len() int
        +Slice(r Range) string
        +StyleAt(p Pos) Style
        +Runs(r Range) iter.Seq2
        +FindAll(query string) []Range
        -find(p Pos) (int, int)
        -cover(r Range) []piece
    }
    class History {
        -undo []*step
        -redo []*step
        -open *step
        -ids int
        -record(kind stepKind, changes []Change, before Selection, after Selection, now time.Time) void
        -close() void
        -popUndo() (*step, bool)
        -popRedo() (*step, bool)
        -version() int
    }
    class step {
        -id int
        -kind stepKind
        -changes []Change
        -before Selection
        -after Selection
        -last time.Time
    }
    class Autosaver {
        -next chan~Snapshot~
        -write func
        -done chan
        -err error
        +Offer(s Snapshot) void
        +Close() error
        -run() void
    }
    class PlainText {
        +Export(w Writer, s Snapshot) error
    }
    class HTML {
        +Export(w Writer, s Snapshot) error
    }
    %% ── Value types ──
    class Snapshot {
        +Len() int
        +Slice(r Range) string
        +Runs(r Range) iter.Seq2
    }
    class Change {
        -at int
        -out []piece
        -in []piece
        -delta Delta
        -inverse() Change
        -noop() bool
    }
    class piece {
        -src source
        -start int
        -len int
        -style Style
        -cut(from int, to int) piece
        -joins(q piece) bool
    }
    class Style {
        +Attrs Attr
        +Font string
        +Size int
    }
    class Selection {
        +Anchor Pos
        +Head Pos
        +Range() Range
    }
    class Range {
        +Start Pos
        +End Pos
        +Len() int
        +Empty() bool
    }
    class Delta {
        +At Pos
        +Removed int
        +Inserted int
        +Map(p Pos) Pos
    }
    %% ── Realizations ──
    PlainText ..|> Exporter
    HTML ..|> Exporter
    %% ── Aggregations and compositions ──
    Editor o-- "1" Document
    Editor *-- "1" History
    Editor *-- "1" Selection : sel
    Editor --> "0..1" Style : pending
    Editor o-- "*" Listener
    Document *-- "1" pieceTable : embeds
    Snapshot *-- "1" pieceTable : embeds
    pieceTable *-- "*" piece
    piece *-- "1" Style
    History *-- "*" step
    step *-- "*" Change
    step *-- "2" Selection : before, after
    Change *-- "*" piece : out, in
    Change *-- "1" Delta
    Autosaver *-- "0..1" Snapshot : waits
    %% ── Dependencies ──
    Document ..> Change : computes
    Document ..> Snapshot : returns
    Editor ..> Exporter : Save
    Exporter ..> Writer : writes
    Exporter ..> Snapshot : reads
    Listener ..> Delta : receives
    Selection ..> Range : returns
```

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Facade | `Editor` | The UI calls one type. It hides the order of the work: compute the change, apply it, tell the listeners, record the step. |
| Command | `Change`, `History` | Each edit is a value with an exact inverse. `History` stores, undoes and redoes changes, and never asks which kind of edit made them (Layer 3). |
| Observer | `Editor`, `Listener` | `Subscribe` adds a listener, and `apply` sends each `Delta` to all of them. The hazard is a slow listener on the editor goroutine (Layer 7). |
| Strategy | `Exporter`, `PlainText`, `HTML` | `Save` takes the file format as a value. A new format is a new type. |
| Iterator | `Document`, `Snapshot` | `Runs` yields the text one run at a time, so an exporter never sees pieces or buffers. |
| Value Object | `Style`, `Selection`, `Delta`, `piece` | Each is immutable and compared with `==`. |

### SOLID in This Design

**Single Responsibility:** `Document` changes when the text storage changes, for example a tree of pieces. `History` changes when the undo rules change. `Editor` changes when a user action is added. Each `Exporter` changes with its file format, and `Autosaver` with the save policy.

**Open/Closed:** a Markdown export is a new `Exporter`, and a word count is a new `Listener`; no type changes. A new action, such as Delete Word, computes a range and calls `replace`; its undo needs no new code, because every edit returns a `Change`.

**Liskov Substitution:** every `Exporter` writes the whole snapshot or returns an error. Every `Listener` returns fast, never calls the `Editor`, and accepts the deltas of an undo in reverse order.

**Interface Segregation:** `Listener` has one method. If views also want selection events, add a second small interface. `Exporter` only writes; a native format that also loads gets a separate `Importer`, because `HTML` can never load.

**Dependency Inversion:** `NewEditor` receives the `Document` and the clock. `Save` receives the `io.Writer` and the `Exporter`. `NewAutosaver` receives the write function.

## 17. State Machine: Undo Step

The history decides for each edit whether it joins the open step or starts a new one (Layer 4).

![State machine: the open undo step](assets/text-editor-lld/03-undo-step-states.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | load | | Closed | |
| Closed | `Type` | | Typing | push a new step; open it |
| Closed | `Backspace` or `Delete` | | Erasing | push a new step; open it |
| Closed | `Paste`, `Cut`, `Format` or `ReplaceAll` | | Closed | push a new step; keep it closed |
| Typing | `Type` | before the typing pause | Typing | add the change to the open step |
| Typing | `Type` | after the typing pause | Typing | push a new step; open it |
| Typing | `Backspace` or `Delete` | | Erasing | push a new step; open it |
| Typing | `Select`, `Undo`, `Redo` or `Save` | | Closed | close the step |
| Typing | `Paste`, `Cut`, `Format` or `ReplaceAll` | | Closed | push a new step; keep it closed |
| Erasing | `Backspace` or `Delete` | before the typing pause | Erasing | add the change to the open step |
| Erasing | `Backspace` or `Delete` | after the typing pause | Erasing | push a new step; open it |
| Erasing | `Type` | | Typing | push a new step; open it |
| Erasing | `Select`, `Undo`, `Redo` or `Save` | | Closed | close the step |
| Erasing | `Paste`, `Cut`, `Format` or `ReplaceAll` | | Closed | push a new step; keep it closed |

`Format` at a caret changes no text. It sets the pending style and closes the step, so the keys before Ctrl+B and the keys after it are two steps.

## 18. Concurrency Model

```text
 event loop goroutine: the only owner of Editor, Document, History
   keys, clicks, menus ──► Editor ──► Document.apply, History.record
                              └─► Listener.Changed(delta)   same goroutine
   timer tick, text changed ──► ed.Snapshot()   copy the piece list: O(pieces)
                              │  Offer: chan Snapshot, capacity 1
                              ▼
 autosave goroutine: range next ──► write(snapshot) ──► recovery file
   reads: orig (never written), add[:n] (appends go past n), its own piece list
```

The `Editor` has no mutex. With a mutex, every read of the UI, such as a repaint, pays for a lock that only autosave needs. `go test -race` runs 3,000 keys against a busy autosave writer in the lab, with no race.

**Ownership invariant:** the `Editor`, its `Document`, its `History` and its selection are read and written only by the event loop goroutine. Other goroutines read only a `Snapshot`, and no goroutine writes a buffer index that a `Snapshot` can see.

**Concurrency patterns:**

- Producer-consumer, in `Autosaver`: the event loop produces snapshots, and one writer goroutine writes them in order. The mailbox holds one snapshot, and a newer one replaces it.

## 19. Key Design Decisions and Rejected Alternatives

### A piece table for the text

**Chosen:** two buffers that never lose a rune, and a list of pieces that puts them in order.

**Rejected: one array or one string.** Each key in the middle of 10 MB moves 20 MB. Layer 1.

**Rejected: a gap buffer.** The array changes in place, so autosave needs a full copy or a lock, and undo still copies text. Layer 1.

**Rejected: a rope.** A split copies a chunk, and undo must keep the removed text unless the rope is persistent. A piece table gets cheap undo from its two buffers with less code.

### The style lives in the piece

**Chosen:** each piece has one `Style`.

**Rejected: a second list of style runs.** Each insert and delete must shift that list too. Layer 2.

### Undo puts the old pieces back

**Chosen:** each edit returns a `Change` with the pieces it replaced.

**Rejected: a hand-written inverse for each kind of edit.** "Bold off" is not the inverse of "bold on" when part of the range was bold. Layer 3.

**Rejected: a snapshot of the text for each step.** 1,000 steps of a 40 MB array need 40 GB. Layer 3.

### Keys join the open step until a pause or a caret move

**Chosen:** a key joins the open step when it is of the same kind and comes within `TypingPause`.

**Rejected: one step for each key, or one step until the caret moves.** Too many presses of Ctrl+Z, or one press that removes ten minutes of work. Layer 4.

### One goroutine owns the editor; others read snapshots

**Chosen:** the event loop owns the `Editor`; autosave and export read a `Snapshot`.

**Rejected: a mutex on the `Document`.** A write of 10 MB holds the lock for up to 500 ms. Layer 6.

**Rejected: an actor goroutine for the `Document`.** Every repaint becomes a channel round trip.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Backspace at position 0 | `Backspace` returns with no change and records no step. |
| Ctrl+B with no selection | `Format` sets the pending style and closes the step. A caret move drops it. |
| A key right after a bold word | The text takes the style of the rune before the caret, so it is bold too, as in Word. |
| A new edit after an undo | `record` clears the redo stack. The undone runes stay in the add buffer. |
| Replace all where the new text contains the query | `FindAll` finds every match before the first edit, so no match is found twice. |
| An emoji with a skin tone, which is two runes | `Backspace` removes one rune. The UI moves the caret by grapheme cluster (Unicode UAX #29). |
| A file with Windows line ends | `Open` keeps `\r\n` as two runes, so a save writes the same bytes back. |
| The add buffer grows all day | Undone and deleted runes stay in it. 100,000 keys a day use 400 KB. A compaction on save is an extension. |
| The caret of a second view is inside deleted text | `Delta.Map` moves it to the delete point. |
| 10,000 pieces after a long session | `find` walks the list: about 18 µs a key. A balanced tree makes it O(log n). |

## 21. Extension Points

| Extension | What changes |
|---|---|
| Very large files | `pieceTable.pieces` becomes a balanced tree that keeps the text length of each subtree, as in the VS Code piece tree. `find` becomes O(log n). |
| UTF-8 buffers | `pieceTable.orig` and `pieceTable.add` become `[]byte`, and each `piece` keeps its rune count. |
| Go to line N | Each `piece` keeps its count of `\n`, so `find` for a line reads no text. |
| Paragraph styles | A paragraph style lives on the `\n` that ends the paragraph, as in Word. |
| Native file format | A new `Importer` interface beside `Exporter`, and a format that writes each run with its style. |
| Several carets | `Editor.sel` becomes a `[]Selection`. Each action makes one change for each caret, from the last to the first, as `ReplaceAll` does. |
| Undo tree | `History.redo` becomes the children of each `step`. `Change` does not change. |
| Collaboration | Each `Delta` becomes an operation for operational transform, or the `pieceTable` becomes a sequence CRDT. |

## 22. Staff-Level Summary

```text
UI        event loop, one goroutine: keys, clicks, menus, the autosave timer
            │ Type, Select, Format, Undo, Save
            ▼
FACADE    Editor: selection, pending style, Modified
            │ compute, apply          │ record              │ Delta
            ▼                         ▼                     ▼
CORE      Document: piece table     History (Command)     Listener (Observer)
          two buffers, pieces       steps, undo, redo     views, word count
            │ Snapshot (Value Object)
            ▼
PORTS     Exporter (Strategy): PlainText, HTML
          Autosaver (Producer-consumer): recovery file
```

### Invariants

1. **One mutation path.** `Document.apply` is the only code that changes the piece list. Safety.
2. **Exact inverse.** Each `Change` keeps the pieces it replaced, and undo runs only after every later change is undone. Safety.
3. **No rune is lost.** The original buffer never changes, and the add buffer only grows. Safety.
4. **No piece could join its neighbour.** `splice` joins pieces after each edit, so typed text extends one piece. Safety.
5. **One owner.** One goroutine owns the `Editor`. Other goroutines read only a `Snapshot`. Safety.
6. **Every edit reaches the listeners.** Every change goes through `Editor.apply`. Safety.
7. **Modified means a different version.** `Modified` is true exactly when the top step id differs from the id at the last save. Safety.

### Sources

- [Charles Crowley: Data Structures for Text Sequences](https://www.cs.unm.edu/~crowley/papers/sds.pdf): the array, the gap buffer, the line list and the piece table, compared.
- [VS Code: Text Buffer Reimplementation](https://code.visualstudio.com/blogs/2018/03/23/text-buffer-reimplementation): a piece table in a balanced tree, with line counts in each node.
- [Xi editor: Rope science](https://xi-editor.io/docs/rope_science_00.html): the rope alternative, with persistent trees for undo.
- [Unicode UAX #29: Text Segmentation](https://www.unicode.org/reports/tr29/): grapheme clusters, the unit of a caret move.

## 23. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Documents grow to 1 GB with 1 million pieces.
2. The user can have several carets.
3. Undo must allow a branch: undo, edit, and still reach the old redo.
4. Two users edit the same document on two machines.

<details><summary>Answers</summary>1. The first decision is the piece index: pieces become a balanced tree with the text length of each subtree, so find is O(log n), and Change records a position; One mutation path still holds. 2. Editor.sel becomes a []Selection, and each action makes one change per caret from the last to the first, recorded as one step; Exact inverse still holds. 3. History.redo becomes the children of each step; Change does not change, and Exact inverse still holds. 4. Each Delta becomes an operation for operational transform, or the piece table becomes a sequence CRDT; the server side is an HLD topic, and One owner holds only per machine.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the timeline of a video editor. A project has clips that point into large media files on disk; the user cuts, trims, moves and deletes ranges of the timeline, and applies an effect, such as black and white, to a range. Undo and redo revert one user action, and a drag of a trim handle is one action. An export of the timeline runs for minutes in the background while the user goes on with edits. A second panel shows the same timeline with its own playhead.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. The timeline is a list of clips that point into media files that never change; an edit changes only the list. 2. An effect is a field of the clip, so one structure holds media and effect. 3. Each edit records the clips that it replaced, and undo swaps them back. 4. The events of one drag join one step, by kind and time. 5. Export reads an immutable copy of the clip list on its own goroutine. 6. Each change sends a delta in timeline time, and the second panel maps its playhead. Where a rule of this note does not apply as it is: a background export runs for minutes, so the newest-only mailbox of autosave is wrong; each export request must run to the end with the copy that it took. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the core again: the types, `replace`, `splice`, `format`, `apply`, `inverse`, `History.record`, `Save` and `Autosaver.Offer`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. What does one key cost in a 10 MB document?</summary>About a microsecond: the key appends to the add buffer and edits the piece list. Counterexample: one array moves 20 MB, 0.8 ms per key.</details>

<details><summary>P2. Where does the bold of quick live?</summary>In the style of the piece that holds quick. Counterexample: a separate style list must shift on each insert, and one missed shift bolds the wrong word.</details>

<details><summary>P3. How does undo restore a format exactly?</summary>The Change keeps the old pieces with their styles, and the inverse swaps out and in. Counterexample: BoldOff as the inverse of BoldOn makes quick plain.</details>

<details><summary>P4. Which keys does one Ctrl+Z remove?</summary>The keys of one kind typed without a one-second pause. Counterexample: one step per key needs 40 Ctrl+Z for a sentence.</details>

<details><summary>P5. How does Modified become false after an undo to the saved text?</summary>It compares the top step id with the id at the save. Counterexample: a dirty flag stays true after the undo.</details>

<details><summary>P6. How does autosave run while the user types?</summary>It writes an immutable snapshot on its own goroutine; a mailbox of one keeps the newest. Counterexample: a mutex on the document makes keys wait 500 ms for the disk.</details>

<details><summary>P7. How does a second view keep its caret on the same word?</summary>It maps its caret with each Delta. Counterexample: a caret kept as 8 lands inside quick after the insert.</details>

<details><summary>Invariant: One mutation path</summary>Only Document.apply changes the piece list. Counterexample: an edit that writes pieces directly skips the history and the listeners.</details>

<details><summary>Invariant: Exact inverse</summary>Each Change keeps what it replaced, and undo is LIFO. Counterexample: an undo out of order applies an inverse at a stale index.</details>

<details><summary>Invariant: No rune is lost</summary>The original buffer never changes, and the add buffer only grows. Counterexample: a compaction during the session breaks the pieces that undo will restore.</details>

<details><summary>Invariant: No piece could join its neighbour</summary>splice joins after each edit. Counterexample: without join, each key adds a piece and find slows.</details>

<details><summary>Invariant: One owner</summary>One goroutine owns the Editor; others read a Snapshot. Counterexample: two goroutines that edit at once race on the piece list.</details>

<details><summary>Invariant: Every edit reaches the listeners</summary>Every change goes through Editor.apply. Counterexample: a change applied in Document only leaves view B's caret stale.</details>

<details><summary>Invariant: Modified means a different version</summary>True exactly when the top step id differs from the saved id. Counterexample: a save that does not close the open step keeps Modified false after new keys.</details>

## 24. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Never move the data: edit a list of pointers into buffers that only grow | The old data must stay readable, and edits are small next to the data. | None yet |
| P2. Keep a property in the same record as the data that it describes | Every edit of the data can change the property, and one undo must restore both. | None yet |
| P3. Record each edit as the old and new values of what it replaced, so that the inverse is a swap | The old values stay valid, and undo runs in reverse order. | [Splitwise](splitwise-expense-sharing-lld.md): each expense saves its debts. |
| P4. Group events into one user action by their kind and the time between them | The user thinks of a burst of the same input as one act. | None yet |
| P5. Derive a dirty bit from a version, not from a flag | Undo can return the state to a saved version. | None yet |
| P6. Give other goroutines an immutable snapshot, and keep only the newest one in a mailbox of one | The reader needs only the latest state, and a snapshot is cheap to make. | [Logging framework](logging-framework-lld.md): the queue carries bytes, not caller memory. |
| P7. Publish what changed as a position delta, and let each reader map its own positions | Readers keep positions of their own, and deltas arrive in the order of the changes. | None yet |

## 25. Evidence

The lab is [labs/lld/text-editor](../../labs/lld/text-editor/). `go test -race ./...` passes all 33 tests.

| Claim | Test | Status |
|---|---|---|
| The first key splits the original piece in three, and each next key extends one add piece (Layer 1). | `TestTypingSplitsThenExtends` | Passes |
| A delete keeps the end parts and drops the middle pieces, and neighbours join (Layer 1). | `TestDeleteAcrossPieces`, `TestDeleteJoinsNeighbours` | Passes |
| An empty document and rune counts in `FindAll` (Layer 1). | `TestEmptyDocument`, `TestFindAllCountsRunes` | Passes |
| A format splits the pieces at both ends, and a second toggle joins them; runs merge by style (Layer 2). | `TestFormatSplitsAndJoins`, `TestRunsMergeSameStyle` | Passes |
| Bold on a mixed selection, bold on bold, the pending style, and the style on the left (Layer 2). | `TestToggleBoldOnMixedSelection`, `TestBoldOnBoldIsNoStep`, `TestPendingStyleAtCaret`, `TestTypingTakesStyleOnTheLeft` | Passes |
| Undo puts the old pieces back with their styles (Layer 3). | `TestUndoPutsPiecesBack` | Passes |
| Random edits match a model, and undo of every step gives the loaded text (Layer 3). | `TestRandomEditsMatchModel` | Passes |
| Typing is one step; a pause, a caret move or Backspace starts a new one (Layer 4). | `TestTypingIsOneStep`, `TestPauseStartsNewStep`, `TestCaretMoveStartsNewStep`, `TestBackspaceAfterTypingIsNewStep` | Passes |
| Redo, and a new edit clears redo (Layer 4). | `TestRedoAndNewEditClearsRedo` | Passes |
| Replace all is one step and keeps the style of each match (Layer 4). | `TestReplaceAllIsOneStep`, `TestReplaceKeepsStyleOfMatch` | Passes |
| `Modified` follows undo, and a failed save keeps it true (Layer 5). | `TestModifiedFollowsUndo`, `TestSaveErrorKeepsModified` | Passes |
| Autosave writes the newest snapshot and never an older one (Layer 6). | `TestAutosaveKeepsNewest` | Passes |
| Typing while autosave runs has no race, and a snapshot does not change (Layer 6). | `TestTypingWhileAutosave`, `TestSnapshotDoesNotChange` | Passes |
| Each listener hears each change, and `Delta.Map` keeps another caret on its word (Layer 7). | `TestListenerHearsEachChange`, `TestDeltaMapKeepsOtherCaret`, `TestDeltaMap` | Passes |
| Cut, copy, paste, selections, and plain text and HTML export. | `TestCutCopyPaste`, `TestSelectionBackwards`, `TestSelectOutsideText`, `TestPlainText`, `TestHTML` | Passes |
| A key costs about 0.5 µs with few pieces and 18 µs with 10,000 pieces. | `BenchmarkTypeInMiddleOfLargeDocument`, `BenchmarkTypeWith10kPieces` are benchmarks, not tests. | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |

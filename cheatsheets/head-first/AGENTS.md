# Head First Chapters

These rules apply to `cheatsheets/head-first/`. They add to the root `AGENTS.md`. A Head First chapter retells one Markdown note as a visual, conversational chapter in the style of the Head First books. The Markdown note stays the reference; the chapter is the version you read to learn it.

The ASD-STE100 rules and the no-metaphor rule in the root `AGENTS.md` do not apply to chapter prose. Everything else in the root prose rules does, including the AI-pattern audit.

## Files

```text
cheatsheets/head-first/
  AGENTS.md                      this playbook
  kit/hf.css                     shared look: paper, fonts, boxes, notes, cards
  kit/hf.js                      shared drawing: sequence diagrams, annotated code, packet lanes, maps
  src/<note-stem>.html           the chapter you edit (a fragment of <section class="page"> blocks)
  <note-stem>.html               generated, self-contained output; do not edit
scripts/build-head-first.py      src → output, inlines the kit
scripts/check-head-first.py      fact and link coverage against the reference note
```

Name the source after the reference note's file stem, so `markdown/system-design/01-request-path/01-connections-http-and-rpc.md` becomes `src/01-connections-http-and-rpc.html`. The first two lines of a source are:

```html
<!-- title: Connections, HTTP Versions, and RPC Styles -->
<!-- source: markdown/system-design/01-request-path/01-connections-http-and-rpc.md -->
```

Add `<!-- paper: dots -->` as a third line to pick the default paper: `lined` (default, ruled notebook with a red margin), `grid` (engineering graph paper), `dots` (dot grid), `legal` (yellow legal pad), `kraft` (brown kraft paper), or `plain`. Readers can switch paper with the switcher in the bottom-right corner; their choice is kept in their browser. Set `data-switcher="off"` on `<body>` to hide it.

Add `<!-- theme: slate -->` to recolour a chapter without redrawing it: white paper, slate ink, indigo accent, and sans lettering instead of the handwriting fonts. The build swaps the hf colour values in `kit/hf.css`, `kit/hf.js`, and the chapter source (see `THEMES` in `scripts/build-head-first.py`), then adds `kit/slate.css` and `kit/slate.js`, which scales SVG text sized for Caveat to the sans font. Keep drawing chapters in the hf colours listed under Drawing rules; the theme maps them. `src/03-websockets-and-sse.html` uses it with `<!-- paper: plain -->`.

## Source of truth

- Write the chapter from the newest version of the note. Check `git log -1 main -- <note>` and read it with `git show main:<note>` when the working checkout is behind `main`. Never retell an older copy.
- Keep every fact: every number, setting, default, version, RFC or CVE, code block, and link. Restyle tables into pictures, cards, or exercises, but do not drop rows. A fact may move into an exercise only if the Solutions page states it in full.
- When the note itself is unclear or contradicts itself, draw what is correct and tell the user, so the note gets fixed too.
- Run `scripts/check-head-first.py <src> --ref main` before you finish. It must report no missing code spans and no broken links. Review the missing numbers it lists by hand.

## How a chapter teaches

The Head First method, in rules a chapter can be checked against:

1. Story first. Open with a scenario and a cast. Each step starts from a problem the reader can feel (a ticket, a complaint, a pager alert), not from a definition.
2. Picture before paragraph. Put the figure where the reader meets the idea. Put words inside the picture, next to the thing they name, not in a caption below.
3. Talk to the reader. Second person, short sentences, plain words. Characters say the rules out loud in speech bubbles. A thought bubble shows a wrong belief, and the next lines correct it.
4. Make the reader do something every page or two: predict, compute, match, order, find the bug. Put the answers on a Solutions page at the end.
5. Say the important things more than once, in different forms: a picture, a sentence, a sticky note, an exercise, a bullet point.
6. Surprise and stakes. Show the failure (the 3 a.m. page, the outage graph) before the fix.
7. Retrieval over rereading. End sections with things to recall (flip cards, pager cards, Who am I?), not with summaries to reread.

## Chapter shape

```text
Opener          chapter number, title, a hook question, one drawing of the core idea,
                a "Remember this" box, a BRAIN POWER box with the note's interview questions
Story           the scenario and cast, the you-are-here map at step 0, the first number that hurts,
                a first Sharpen your pencil, the "obvious fixes" (the note's Alternatives)
Steps 1..N      for each step:
                  you-are-here map
                  ticket (the problem in the story)
                  picture of the mechanism
                  the explanation, in short paragraphs, sticky notes and character bubbles
                  annotated code, if the note has code
                  Watch it! for traps, There are no Dumb Questions for the likely confusions
                  an exercise every one or two steps
Under the hood  the note's Logical vs Physical
Cheat cards     the note's Variants and Settings
Casebook        the note's Failure Modes as pager cards (symptom on the front, cause and metric inside)
Limits          the note's What This Does Not Solve, with fail-open or fail-closed as flip cards
Numbers         the note's Numbers
Interview       the note's Interview Use as a dialogue with the interviewer
Bullet points   one line per idea, then the note's Quick Reference
Solutions       every exercise, answered in full
Next            the note's Related Notes, plus a link back to the note itself
```

Order the steps for the story when that reads better than the note's order. Each fix should cause or reveal the next ticket.

## Components

The kit turns these blocks into drawings. Write them by hand in the source.

| Block | Use it for | Markup |
|---|---|---|
| Page | One printed page of content | `<section class="page">` |
| You-are-here map | Top of each step | `<div class="hf-here" data-steps="TCP, TLS, Pool" data-at="2"></div>` |
| Ticket | The story problem that opens a step | `<div class="hf-ticket"><div class="src">TICKET #101</div><div class="msg">"…"<small>…</small></div></div>` |
| Character | A rule said out loud, a question, a wrong belief | `<div class="hf-say" data-who="ops" data-name="ON-CALL">…</div>`; add `think` for a thought bubble, `right` to flip sides |
| Box | Head First callouts | `<div class="hf-box" data-kind="watch">…</div>` |
| Sequence diagram | Any message exchange | `<pre class="hf-seq">` with the line syntax below |
| Annotated code | Every code block that has lines worth explaining | `<pre class="hf-code">`; end a line with `//✎ note` (blue) or `//✗ note` (red) |
| Packet lanes | Ordering, loss, queues | `<pre class="hf-lanes">` with the lane syntax below |
| Sticky note | One fact you want remembered | `<div class="sticky">`, `sticky blue`, `sticky green`; tilt with `tl`, `tr`, `tl2`, `tr2` |
| Flip card | Definitions, terms, "which way does it fail" | `<div class="flips"><details class="flip"><summary>front</summary><div>back</div></details></div>` |
| Pager card | Failure modes | `<details class="pager"><summary>symptom</summary><div>cause and metric</div></details>` |
| Mini-diagram cards | Side-by-side comparisons | `<div class="cards"><div class="card"><div class="hand">title</div>…</div></div>` |
| Fireside chat | Two easily confused things argue | `<div class="hf-box" data-kind="fireside"><div class="fire"><div class="sp">A</div><div>…</div><div class="sp b">B</div><div>…</div></div></div>` |
| Matching | Settings to failures, terms to meanings | `<div class="match"><div>left</div><i>• • •</i><div>right</div>…</div>` |
| Code magnets | Ordering steps | `<div class="hf-magnets"><span>…</span>…</div>` inside a `magnets` box |
| Marks | Emphasis in prose | `.hl` highlighter, `.circ` circled, `.under` wavy underline, `.cross` crossed out, `.hand` handwriting |

Characters: `you`, `ops`, `pm`, `user`, `interviewer`, `kernel`. Use they/them or names, never gendered pronouns.

Box kinds: `brain`, `sharpen`, `nodumb` (a `<dl>` of `<dt>` questions and `<dd>` answers), `watch`, `relax`, `fireside`, `magnets`, `whoami`, `spotbug`, `bethe`, `bullets`, `solution`, `remember`. Override the label with `data-title`.

Sequence diagram lines:

```text
actors: Client | Server
> SYN  seq=ISN_c          arrow left to right; >r red, >b blue, >g grey
< SYN+ACK                 arrow right to left; <b, <r, <g colour it (in the HTML source, type &lt;b)
-- requests flow here     a band across both lifelines
[L] ESTABLISHED           state note beside the last arrow end on the left; [R] on the right
]3 1 RTT / then send      red bracket over the last 3 arrows; / breaks the label into lines
#L TIME_WAIT / 60 s       blue bar down the left lifeline from the last left arrow end
```

`data-width`, `data-l` and `data-r` set the canvas width and the two lifeline positions (defaults 960, 250, 640). Use `data-width="260" data-l="40" data-r="220"` inside a mini-diagram card.

Lane lines:

```text
## HTTP/2, one TCP connection           a handwritten heading
conn: A1 B1 !B2 ~C2 | note              plain = delivered, !x = lost, ~x = held; | note, |! red note
note: |! a note on its own line
```

Hand-drawn SVG for anything else: put shapes in `<g class="rough">` (the wobble filter) and keep text outside it. Use the markers `url(#hf-ak)`, `url(#hf-ab)`, `url(#hf-ar)`, `url(#hf-ag)` for ink, blue, red, grey arrowheads.

## Drawing rules

Use the [shared layout guidance](../../instructions/diagrams/AGENTS.md). The Head First kit supplies the rendering conventions and palette for these HTML chapters.

- Colours: ink for structure, blue for notes and server-to-client, red only for failure and warnings, grey for things that wait or do not matter, yellow for highlight. No other colours.
- Text never crosses a line or an arrowhead. Labels sit above arrows, state notes sit beside lifelines.
- Every figure has a `role="img"` and an `aria-label` that states what it shows.
- Inside `<pre>` blocks, escape `<` and `&` (`&lt;`, `&amp;`). A line such as `<b 200 OK` is otherwise parsed as an HTML tag.
- Mono text must not show ligatures: `<-`, `!=` and `==` must look as typed. The kit already turns them off; do not override `font-variant-ligatures` on code.

## Voice

- Conversational and light, but every sentence still teaches. Jokes are short and sit in bubbles, tickets, or titles, never inside a fact.
- Facts keep the note's exact wording where wording matters (defaults, limits, rules).
- Run the AI-pattern audit from the root `AGENTS.md` on the prose, ideally with the `anthropic-skills:humanizer` skill: no em dashes, no "not X, but Y", no rule-of-three padding, no signposting, no upbeat closers. The Head First voice is allowed; filler is not.

## Canvas projections

A canvas projection is a second chapter style: the note laid out on landscape sheets, like a teacher's board or a student's notebook page. It is for PDF readers and GoodNotes, so it is static. The reference sample is `kit/canvas-sample.html` (Stack Variation 4 of `markdown/dsa/monotonic-stack-queue-recreated.md`).

The note is the source; the sheets are a projection of it. When the note changes, rebuild the sheets from it. These rules replace "Story first", tickets, exercises, and the Voice section for canvas projections.

Text:

- Use every sentence of the section word for word, in the note's order within each sheet. Do not add, reword, or summarize prose.
- Labels on drawings are phrases cut from the note, or bare values from the note's own examples (indexes, heights, `i`, `h[i]`). Do not add worked results the note does not state.
- A code comment may move into the margin beside its own line, with the same words. Keep the code otherwise unchanged.
- A character bubble only quotes a sentence from the note.

Sheets:

- A sheet is 1600 × 1000 units and scales as one piece, so screen and print match. Print A4 landscape, one sheet per page.
- Put the diagram at the centre and at its full size. Place the note's sentences around it as annotations, near the part they describe.
- Draw the note's own example. A step-by-step strip of frames may show the same example over time; its captions are note phrases.

Marks, as on a board:

- An arrow from a sentence to the bar, box, or code line it names.
- A circle on the code token a sentence is about, with the note's words beside it.
- A bracket under a span, labelled with the note's phrase ("strictly between them").
- A cross on popped or removed items; a dashed outline for virtual or gone items.
- No highlighter.

Note elements as paper objects:

- A tip or GitHub alert becomes a sticky note or a margin box: terracotta for `[!WARNING]` and `[!CAUTION]`, sage for `[!NOTE]`, `[!TIP]` and `[!IMPORTANT]`. The words stay the note's.
- A "Problems:" line becomes an index card.
- A Decision Summary row becomes a recall card, front "If the variation says...", back "Think...".

Colours: ink `#23303f` for structure, terracotta `#c8654a` for walls, arrivals, and warnings, sage `#4f7a63` for answers and the popped item, on paper `#fbfaf6`. Fonts: Caveat for headings and marks, Kalam for annotations, Source Serif 4 for the note's prose, JetBrains Mono with ligatures off for code.

Check: every line of the section must appear in the sheets (only code comments moved to the margin may differ), and no prose may appear that is not in the note. Print the PDF and inspect each page for overlaps and clipped text.

## Build and check

```bash
python3 scripts/build-head-first.py cheatsheets/head-first/src/<stem>.html
python3 scripts/check-head-first.py cheatsheets/head-first/src/<stem>.html --ref main
python3 scripts/build-reader.py        # lists the chapter under Cheat Sheets in the reader
scripts/serve-reader.sh
```

Open the chapter in the reader (Cheat Sheets in the left pane), or directly at `http://localhost:8787/cheatsheets/head-first/<stem>.html`, and check at 1280 px and at 375 px:

- No console errors, and no `pre.hf-seq`, `pre.hf-code` or `pre.hf-lanes` left unconverted.
- No horizontal page scroll. Wide tables and code may scroll inside their own box.
- No label overlaps a line, an arrowhead, or another label in any figure.
- Every exercise has its answer on the Solutions page.

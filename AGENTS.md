# Agent Instructions

This repository is for personal preparation and leveling up as a software developer. Treat it as a long-lived study knowledge base, not as a throwaway notes folder.

## Core Rules

- Do not use experimental skills unless explicitly requested.
- Prefer creating or updating Markdown source notes under `markdown/`.
- Treat `markdown/` as the source of truth and the easiest place to iterate from feedback.
- Treat `pdf/` as generated output. Do not manually edit PDFs unless the user explicitly asks.
- Use `cheatsheets/` for standalone visual cheat sheets that are meant to be read as a single HTML page or generated PDF.
- Generated PDF files are ignored by Git by default.
- Keep `markdown/` and `pdf/` as mirrored folder trees. If a note exists at `markdown/<topic>/<name>.md`, its generated PDF should belong at `pdf/<topic>/<name>.pdf`.
- Use clear topic folders such as `lld/`, `system-design/`, `dsa/`, `golang/`, `ai/`, or another concise topic name when more appropriate.
- Rules for writing notes live in `AGENTS.md` files, not in any one agent's private memory, so every agent and machine follows the same rules. This file holds the rules for all notes. A folder can add its own `AGENTS.md` with stricter or topic-specific rules, and those win inside that folder:
  - `markdown/lld/AGENTS.md`: LLD section order, diagrams, code, and the ASD-STE100 writing style.
  - `markdown/dsa/AGENTS.md`: the DSA tutorial playbook.
  - `markdown/system-design/AGENTS.md`: HLD study-note rules and the curriculum layout. It is the only `AGENTS.md` for `system-design/` and covers every subfolder.
  - `markdown/ai/ai-engineering-with-labs/AGENTS.md`: the AI engineering labs track.
- Read the `AGENTS.md` of a folder before you create or edit a note in it.

## Default Note Workflow

When the user asks a preparation question, asks for study material, or asks to explain a topic:

1. Create or update a Markdown note unless the user explicitly asks for a chat-only answer.
2. Place it under the best matching topic folder in `markdown/`.
3. Use a descriptive kebab-case filename, for example `rate-limiter-design.md`.
4. Include diagrams, images, or SVGs when they materially improve understanding.
5. Store non-text assets near the Markdown under an `assets/` directory scoped by note name, for example `markdown/system-design/assets/rate-limiter/`.
6. Avoid shared catch-all asset folders unless an asset is intentionally reused by multiple notes.
7. Reference assets with relative paths so Typora and PDF generation can resolve them reliably.
8. Keep PDFs out of the Markdown tree. The PDF cron job or Typora export should write to the mirrored path under `pdf/`.

## Visual Cheatsheets

- Store standalone visual cheat sheets under `cheatsheets/`.
- Keep each visual cheat sheet self-contained as a single `.html` file when practical; generated `.pdf` snapshots may live beside it.
- Do not put note-scoped assets under `cheatsheets/` unless the user explicitly asks for a multi-file visual artifact.
- Keep the deeper editable explanation under `markdown/` when the topic deserves durable notes, and link or mirror only the condensed visual version into `cheatsheets/`.

## HTML Preview And PDF Generation

- Markdown files should be written so they render cleanly in Typora.
- Use standard Markdown, fenced code blocks with language tags, tables, and relative image links.
- Do not add Mermaid diagrams to notes. Draw every diagram as a hand-authored SVG (see Diagrams And SVGs). About 30 older notes still contain Mermaid blocks; when you edit a section that holds one, replace the block with an SVG. Until then, the preview script renders those blocks to SVG with `mmdc`, so no preview or PDF shows raw Mermaid code.
- If asked to open a note, open the Markdown file in Typora.
- For polished visual notes, create a sibling HTML preview beside the Markdown source:
  - Source: `markdown/<topic>/<name>.md`
  - Preview: `markdown/<topic>/<name>-preview.html`
  - PDF: `pdf/<topic>/<name>.pdf`
- Prefer the HTML preview flow over Pandoc for rich PDFs. Pandoc output is not the default for this repo.
- The maintained rich-PDF path is:
  - Markdown source
  - generated or maintained HTML preview
  - hand-authored SVG figures, plus `mmdc` renders of any Mermaid blocks left in older notes
  - Chrome/Chromium headless print-to-PDF
  - mirrored PDF output under `pdf/`
- `scripts/build-pdfs.sh` should first run `scripts/generate-html-previews.py`, then render `*-preview.html` files to mirrored PDFs with headless Chrome/Chromium using print CSS.
- `scripts/generate-html-previews.py` should scan Markdown notes, generate sibling previews, extract any Mermaid blocks left in older notes into note-scoped `assets/<note>/mermaid/` folders, render them with `mmdc`, and embed the generated SVGs.
- Prefer SVG for diagrams in PDFs because it keeps text sharp, scales cleanly, and avoids blurry screenshots.
- Use note-scoped asset folders:
  - `markdown/<topic>/assets/<note-name>/`
  - `markdown/<topic>/assets/<note-name>/mermaid/` (generated, older notes only)
- Generated Mermaid artifacts should use deterministic names such as `mermaid-01.mmd` and `mermaid-01.svg`.
- Code fences in generated study PDFs should use a light theme for readability on paper and tablets.
- Mark generated previews with a clear comment, for example `<!-- generated-by: scripts/generate-html-previews.py -->`.
- Do not overwrite handcrafted HTML previews unless they are marked as generated, the Markdown contains Mermaid blocks that need export-safe rendering, or the user explicitly requests regeneration.
- Generated previews, generated Mermaid render folders, and generated PDFs should be ignored by Git unless the user explicitly asks to publish them.
- HTML previews may include richer layout, syntax highlighting, print-specific CSS, and `?print=1` behavior such as expanding code sections before PDF export.
- Keep assets referenced with relative paths from both Markdown and HTML preview files so Typora, browser preview, and PDF export resolve them reliably.
- If a polished PDF is requested and no HTML preview exists, create or update the preview first instead of falling back to Pandoc.
- If Chrome or `mmdc` needs sandbox permissions, request escalation instead of replacing the workflow with a lower-quality renderer.
- Typora export is acceptable for quick drafts, but the maintained rich-PDF path is HTML preview to Chrome print-to-PDF.
- Do not make AI agents depend on Goodnotes or iCloud Drive as the sync mechanism.
- Goodnotes and Apple Notes should be treated as published reading/annotation targets, not as the editable source of truth.

## Diagrams And SVGs

- Draw diagrams as SVG, written by hand or produced by a small Python helper under `scripts/` (for example `scripts/feed-figures.py`). Do not use Mermaid. Add a figure when it makes the mechanism clearer.
- Keep the figure and its prose in sync. Place the figure directly above the prose that uses it, and refer only to elements visible in the figure.
- In a detailed figure, mark the important points with numbered circles and explain them by the same numbers, such as **(1)**, in the paragraphs below. Keep explanatory sentences out of the figure, so it stays clean and has room for useful values. Start at 1, use each number for only one point, and explain every number. Make the circles look different from any numbers that are part of the example. A small key for colours or symbols is fine.
- Use portable system font stacks: `ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif` for labels and `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` for values and code. Do not depend on web fonts.
- Choose dimensions, layout, and colour roles that suit the diagram; 1200px is a useful default for a landscape teaching figure, not a fixed requirement.
- When deliberate alignment needs preserved spaces, add `text { white-space: pre }` and `xml:space="preserve"` on the root element.
- Render every SVG with `rsvg-convert` and inspect the PNG before you finish. Check for clipped text and overlapping labels.

## Typora Constraints

Typora's live editor is a primary reading surface, and it does not give raw HTML full browser behaviour (https://support.typora.io/HTML/). Typora's HTML and PDF export do not have these limits.

- In the live editor, `<script>`, `<style>` and `<meta>` are not applied, and `id`, `class` and `data-*` attributes are dropped. Do not put interactive or CSS-dependent HTML in a note. Use static SVG or plain Markdown, and keep interactive widgets for the reader site, previews, or `cheatsheets/`.
- Write `<details><summary>...</summary>...</details>` as one block with no blank line inside it. A blank line closes the block early in Typora and in CommonMark.
- Fences nested with four backticks around three do not survive the live editor.
- To show alternatives side by side, use the tabs syntax: a `:: tab Title` paragraph directly before each fence. A run of such pairs becomes one tab widget in Typora (plugin `praveen.tabs`), in the reader (`buildTabWidgets` in `reader/app.js`), and in previews and PDFs (a label above each block). Example:

  ````markdown
  :: tab Template 1
  ```go
  // code
  ```

  :: tab Template 2
  ```go
  // code
  ```
  ````

- Never put a bare `<` or `<=` in a tab title, because Typora treats it as unclosed HTML and can hide the rest of the note. Wrap comparisons in backticks: `` :: tab Template 1 · `lo < hi` ``.
- Use tabs only when two or more already-taught approaches solve the same problem. Do not invent variants to fill tabs. If a technique does not apply, say so in one sentence.

## Content Style

- Optimize for future review: concise explanations, strong structure, and examples that are easy to revisit.
- Prefer reusable learning artifacts: definitions, mental models, tradeoffs, diagrams, implementation notes, interview framing, and practice prompts.
- For code-heavy topics, include runnable or idiomatic examples where helpful.
- Keep edits iterative. If the user gives feedback, update the source Markdown first.
- Treat user confusion as a section-quality signal. If the user asks "why this condition?", "why shrink here?", or a similar local question, add the explanation near the relevant code or diagram rather than only in a generic summary elsewhere.
- Avoid dumping unrelated material into a note. Create separate notes when topics naturally diverge.

### Prose rules

Notes are study notes: a reader learns from them on first read and comes back to them at any time. Every sentence must teach something.

- Open a note with content: a list, table, schema, or the first concept. No scene-setting first paragraph, and no "not X, but Y" framing. An "Interview Positioning" section is fine as a bare list of graded signals. Keep section openers to one functional line.
- Explain the mechanism, not the shape of the explanation. Cut framing such as "everything after this is filling two blanks" or "two independent dials", tables whose columns only restate the coming section headings, and splitting a problem's name into words as if that were insight.
- Cut announcement and pep-talk sentences: "this is the crux", "here is the swap in full, because this is the best place to learn it", "you just saved the interview", appeals to what staff interviewers want. A bridge between sections is one or two plain sentences that state the one thing that changes.
- Lead with the plain noun of the thing being tracked ("the farthest index reached"), and add the term ("frontier") only after the plain version has done its job.
- No metaphors, not even single figurative words ("milestone", "ambush", "costume"). Write plain, concrete technical English.
- No wh-clefts ("What you pay is a second round trip", "What it gives you is one authoritative copy"). The cleft holds the noun phrase back for emphasis and costs the reader a clause before the sentence says anything. Write the plain sentence: "A scatter-gather read costs a second round trip."
- Do not announce an analogy ("think of it as a phone book", "imagine a warehouse"). Describe the mechanism in its own terms. A comparison to a real system the reader may meet is different and is welcome, because the comparison itself teaches something: a partition map in Kafka, a heap tuple in Postgres.
- Do not state a guarantee and then negate a neighbouring claim ("the overlap argument guarantees that a read intersects a completed write; it says nothing about a write still in progress"). Re-derive the condition the guarantee rests on and show where it fails, so the limit is a consequence of the mechanism instead of a claim set beside it.
- Optimize for comprehension, not minimum word count. Use connected prose to explain causality and preserve sentences that help the reader follow the reasoning. Use a formula, diff, table, or one-line statement when it communicates the idea more clearly; do not compress an explanation into disconnected fragments or repeat what an example already shows.
- Headings and figure titles name what the section or figure covers: the problem, the operation, or the input ("Removing the lowest set bit", "Subsets of [1, 2, 3]"). Never a slogan or a claim. Put the insight in the body.
- Use GitHub alerts for real callouts, chosen by what the sentence already is: `[!IMPORTANT]` for a core rule the section depends on, `[!WARNING]` for a silent failure or infinite-loop trap, `[!CAUTION]` for an action with a real cost (wrong answer, slow path), `[!NOTE]` for a skimmable aside, `[!TIP]` for an optional technique. Turn a bold-lead sentence ("**Rule.**") into the matching alert. Keep the alert as short as the sentence it replaced, and do not wrap numbered lists or problem blocks in alerts.
- Before you finish, audit the prose for AI-writing patterns and remove them: em dashes, bold scattered through sentences, bullet lists with bold inline headers, groups of three for rhythm, "-ing" tails that add fake depth, "not X, it's Y" parallelism, authority phrases ("at its core", "the real question is"), signposting ("let's dive in"), and upbeat closing lines. Do not add a manufactured voice in their place.
- Run the audit with the `anthropic-skills:humanizer` skill when it is available. Use its pattern list only: do not add the "voice" or "personality" it suggests, because the rules above win.
- Audit across `markdown/`, not only inside the note you are writing. A construction can read well once and be a tic at twenty uses, and a per-note audit never sees it, because every single instance passes. Before you call a note done, grep the whole tree for the shapes you just used. "says nothing about", "What X is", "buys you" and "in your head" each reached more than a dozen files one clean-looking note at a time.
- An audit counts only when it produced output you can show: the commands you ran and the counts before and after. Do not report the audit as done on the strength of having reread the note. A note whose commit message claims the audit ran, with the patterns still in the text, is worse than one that never claimed it.
- Check continuity while you write, not only at the end. Each time you finish a section, read it together with the section before it, and confirm that the transition follows from what the reader already knows, that neither section repeats the other, and that no term or mechanism is used before it is taught. Fix what you find then, while both sections are in front of you.
- After an edit, reread the whole section, not only the changed lines. Check that no sentence repeats another, contradicts another, or refers to something you removed, and that the prose still matches the code it describes. Then read across section boundaries for continuity: remove repeated explanations, relocate digressions, and check that each transition follows from what the reader already understands.

## Interview Tutorial Pattern

For interview-prep tutorials:

- Write for long-lived review, not for a one-time blog-style read.
- Aim for medium-to-hard and staff-level preparedness when the topic supports it.
- Start from intuition and problem shape before naming the pattern or presenting code.
- Explain why the technique works, what invariant is maintained, and what each state transition means.
- Prefer visual explanations whenever they reduce cognitive load. Use SVGs, diagrams, timelines, arrays, stacks, queues, state transitions, or small tables where a picture is clearer than another paragraph.
- Avoid filler sections such as generic cheat sheets, recognition drills, scripts, or broad motivational text unless they directly improve recall.
- Introduce implementation details only after the mental model is clear.
- Keep examples memorable and reusable: each example should teach a reusable move, not just solve one instance.
- For polished/tutorial-heavy notes, maintain both the Markdown source and an HTML preview when the visual layout matters.

## Suggested Structure

```text
markdown/
  ai/
  dsa/
  golang/
  lld/
  system-design/

pdf/
  ai/
  dsa/
  golang/
  lld/
  system-design/

cheatsheets/
  golang-slices-staff-cheat-sheet.html
```

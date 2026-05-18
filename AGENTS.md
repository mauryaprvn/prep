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
- Mermaid diagrams are acceptable when useful. Do not leave Mermaid blocks as raw code in generated previews or PDFs; render Mermaid fences to SVG with `mmdc` and embed the generated SVGs in the HTML preview.
- If asked to open a note, open the Markdown file in Typora.
- For polished visual notes, create a sibling HTML preview beside the Markdown source:
  - Source: `markdown/<topic>/<name>.md`
  - Preview: `markdown/<topic>/<name>-preview.html`
  - PDF: `pdf/<topic>/<name>.pdf`
- Prefer the HTML preview flow over Pandoc for rich PDFs. Pandoc output is not the default for this repo.
- The maintained rich-PDF path is:
  - Markdown source
  - generated or maintained HTML preview
  - Mermaid rendered to SVG via `mmdc`
  - Chrome/Chromium headless print-to-PDF
  - mirrored PDF output under `pdf/`
- `scripts/build-pdfs.sh` should first run `scripts/generate-html-previews.py`, then render `*-preview.html` files to mirrored PDFs with headless Chrome/Chromium using print CSS.
- `scripts/generate-html-previews.py` should scan Markdown notes, generate sibling previews, extract Mermaid blocks into note-scoped `assets/<note>/mermaid/` folders, render them with `mmdc`, and embed the generated SVGs.
- Prefer SVG for diagrams in PDFs because it keeps text sharp, scales cleanly, and avoids blurry screenshots.
- Use note-scoped asset folders:
  - `markdown/<topic>/assets/<note-name>/`
  - `markdown/<topic>/assets/<note-name>/mermaid/`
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

## Content Style

- Optimize for future review: concise explanations, strong structure, and examples that are easy to revisit.
- Prefer reusable learning artifacts: definitions, mental models, tradeoffs, diagrams, implementation notes, interview framing, and practice prompts.
- For code-heavy topics, include runnable or idiomatic examples where helpful.
- Keep edits iterative. If the user gives feedback, update the source Markdown first.
- Treat user confusion as a section-quality signal. If the user asks "why this condition?", "why shrink here?", or a similar local question, add the explanation near the relevant code or diagram rather than only in a generic summary elsewhere.
- Avoid dumping unrelated material into a note. Create separate notes when topics naturally diverge.

## Interview Tutorial Pattern

For interview-prep tutorials, especially DSA, Go, LLD, and system design notes:

- Write for long-lived review, not for a one-time blog-style read.
- Aim for medium-to-hard and staff-level preparedness when the topic supports it.
- Start from intuition and problem shape before naming the pattern or presenting code.
- Explain why the technique works, what invariant is maintained, and what each state transition means.
- Make the common interview questions concrete: include the problem statement, the pattern fit, the key trick, and related variants.
- Prefer visual explanations whenever they reduce cognitive load. Use SVGs, diagrams, timelines, arrays, stacks, queues, state transitions, or small tables where a picture is clearer than another paragraph.
- Avoid filler sections such as generic cheat sheets, recognition drills, scripts, or broad motivational text unless they directly improve recall.
- Use implementation details only after the mental model is clear. For Go-heavy notes, include idiomatic Go code with meaningful variable names and concise comments.
- Show code diffs only when the next idea truly builds from the previous one. If a problem changes conceptually, first explain the new state, invariant, or boundary behavior instead of forcing a fake diff.
- Call out subtle interview choices explicitly, for example why indexes are stored instead of values, what a pop proves, how circular traversal changes the search space, or why prefix sums turn a problem into an ordering problem.
- Keep examples memorable and reusable: each example should teach a reusable move, not just solve one instance.
- For polished/tutorial-heavy notes, maintain both the Markdown source and an HTML preview when the visual layout matters.

## Staff-Level HLD Pattern

For system design HLD notes:

- Separate the system-specific HLD from dependency deep dives. For example, keep a rate limiter HLD focused on rate limiting and extract Redis internals into a separate Redis HLD.
- Explain not only what component is used, but how it satisfies non-functional requirements such as latency, availability, consistency, durability, scaling, memory, and operability.
- When introducing terms such as descriptor, slot, quorum, shard, key shape, lease, or partition, immediately give a definition, example, why it exists, and how it maps to implementation.
- Distinguish logical concepts from physical storage, such as rule vs descriptor vs Redis key, cluster membership vs failover quorum, slot ownership vs replication, and cache vs source of truth.
- Make tradeoffs explicit. Staff-level answers should name what is approximate, what is exact, what can fail open, and what must fail closed.
- Add "what this does not solve" sections for major mechanisms such as Redis Cluster, replication, local limiting, leases, or sharding.
- Treat production failure modes as first-class content, not an afterthought.
- Include organization or engineering-blog lessons only when they teach reusable design patterns, not as trivia.

## Staff System Design Curriculum

For staff-level system design curriculum work, use `markdown/system-design/adr.md`
as the source of truth for the learning DAG and curriculum decisions.

- Keep curriculum notes organized under:
  - `markdown/system-design/foundations/`
  - `markdown/system-design/buckets/`
  - `markdown/system-design/drills/`
- Keep note-scoped assets inside the matching area, for example `markdown/system-design/foundations/assets/<note-name>/` or `markdown/system-design/buckets/assets/<note-name>/`.
- Do not create a `markdown/system-design/calibration/` folder.
- Link external engineering posts, papers, talks, and blogs inline from the relevant foundation, bucket, or drill note instead of managing a separate calibration track.
- Learn foundations to interview-ready depth first, then study buckets by dominant invariant.
- Create topic notes one node at a time; do not create empty notes for every DAG node upfront.
- Use `markdown/system-design/rubric.md` for exit criteria, drill standards, and staff signals.
- Every bucket note should include the 13 writing beats from the ADR and the S1-S5 staff signals from the rubric.
- Treat drills as gates. If a drill fails, update the prerequisite foundation or bucket notes before moving forward.

## Suggested Structure

```text
markdown/
  ai/
  dsa/
  golang/
  lld/
  system-design/
    adr.md
    rubric.md
    foundations/
      index.md
      assets/
    buckets/
      index.md
      assets/
    drills/
      index.md

pdf/
  ai/
  dsa/
  golang/
  lld/
  system-design/

cheatsheets/
  golang-slices-staff-cheat-sheet.html
```

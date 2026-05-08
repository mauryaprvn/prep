# Agent Instructions

This repository is for personal preparation and leveling up as a software developer. Treat it as a long-lived study knowledge base, not as a throwaway notes folder.

## Core Rules

- Do not use experimental skills unless explicitly requested.
- Prefer creating or updating Markdown source notes under `markdown/`.
- Treat `markdown/` as the source of truth and the easiest place to iterate from feedback.
- Treat `pdf/` as generated output. Do not manually edit PDFs unless the user explicitly asks.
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

## Typora And PDF Generation

- Markdown files should be written so they render cleanly in Typora.
- Use standard Markdown, fenced code blocks with language tags, tables, and relative image links.
- Mermaid diagrams are acceptable when useful, but prefer checked-in SVG or image assets for diagrams that must render consistently in exported PDFs.
- If asked to open a note, open the Markdown file in Typora.
- PDF generation is expected to happen from Markdown through `scripts/build-pdfs.sh`, Typora, or an automation job.
- Do not make AI agents depend on Goodnotes or iCloud Drive as the sync mechanism.
- Goodnotes and Apple Notes should be treated as published reading/annotation targets, not as the editable source of truth.

## Content Style

- Optimize for future review: concise explanations, strong structure, and examples that are easy to revisit.
- Prefer reusable learning artifacts: definitions, mental models, tradeoffs, diagrams, implementation notes, interview framing, and practice prompts.
- For code-heavy topics, include runnable or idiomatic examples where helpful.
- Keep edits iterative. If the user gives feedback, update the source Markdown first.
- Avoid dumping unrelated material into a note. Create separate notes when topics naturally diverge.

## Suggested Structure

```text
markdown/
  ai/
  dsa/
  golang/
  lld/
  system-design/
    assets/
      rate-limiter/

pdf/
  ai/
  dsa/
  golang/
  lld/
  system-design/
```

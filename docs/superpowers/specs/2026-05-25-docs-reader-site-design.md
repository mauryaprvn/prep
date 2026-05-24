# Docs Reader Site Design

## Goal

Create a visually minimal, comfortable local website for reading every Markdown document under `markdown/` without trimming or summarizing the content. The site should make the existing study corpus easier to browse, search, and read while keeping `markdown/` as the source of truth.

The approved direction is a focused single-page reader with JavaScript. The reader should feel like a quiet documentation app: searchable library on the left, full article in the center, section outline on the right, and small controls for reading comfort.

## Scope

The first version covers all Markdown notes found under `markdown/`, excluding note-scoped generated assets. It includes topic grouping, document search, document navigation, full rendered content, heading outline, responsive layout, and persistent local reading preferences.

The implementation may use JavaScript, but should avoid adding a framework unless the vanilla implementation becomes awkward. This repo is a study knowledge base, not a product surface. The unspoken risk is spending time polishing a dashboard instead of making the notes easier to read.

## Non-Goals

This version will not add accounts, cloud sync, annotations, progress tracking, edit-in-browser flows, or a public publishing pipeline. It will not replace Typora, the Markdown source workflow, the PDF workflow, or existing `*-preview.html` generation.

## Architecture

Add a small generated static reader:

- `scripts/build-docs-site.py` scans `markdown/` and builds the reader data.
- `docs-site/index.html` contains the app shell.
- `docs-site/assets/site.css` contains the minimal reading design.
- `docs-site/assets/site.js` handles navigation, search, outline generation, preference persistence, and scroll memory.
- `docs-site/generated/` contains generated document HTML and a manifest. This folder should be ignored by Git because it is derived from `markdown/`.

The app should be served locally with a simple static server, for example `python3 -m http.server` from `docs-site/`, or a helper script if that proves cleaner.

## Content Pipeline

The build script should scan every `*.md` file under `markdown/`, excluding files inside asset directories. It should preserve complete document content and convert Markdown to HTML using a structured parser when available. If no parser dependency is already present, the script can start with a conservative in-repo converter based on the existing preview generator, but the design should not depend on regex-only parsing for complex Markdown forever.

Each generated document record should include:

- source path
- title derived from the first `h1` or filename
- topic derived from the path
- rendered HTML
- plain-text search body
- heading outline
- approximate word count
- modified timestamp

Images and SVGs should keep relative references working from generated document HTML. Mermaid blocks should use the already established SVG rendering path where possible, rather than leaving raw Mermaid code in the reader.

## UI Design

The desktop layout uses three zones:

1. Left rail: topic filters, search, and document list.
2. Center reader: full article content with readable line length, generous spacing, clean code blocks, tables, blockquotes, and images.
3. Right rail: current document outline generated from headings.

The mobile layout collapses rails into accessible controls so the article remains the primary surface. The reader should avoid a marketing-style homepage. The first screen should immediately show the corpus and an active document.

Reading controls should be small and practical:

- font size
- reading width
- light and warm themes
- copy source path
- open Markdown source path display

Preferences should persist in `localStorage`. The app should also remember last opened document and per-document scroll offset locally.

## Search And Navigation

Search should filter by title, path, headings, and body text. Results must not hide or alter document content after opening. URL hash routing should allow direct links to documents and headings, for example `#doc=system-design/foundations/database-storage-engines.md`.

If a route points to a missing document, the app should show a clear empty state and offer the nearest available library view.

## Error Handling

If generated content is missing, the app should show a build instruction rather than a blank page. If a document fails to render, the build script should report the file path and continue only when the failure is non-fatal. Broken images should remain visible as missing assets in the page rather than being silently removed.

## Verification

Implementation is complete when:

- the build includes all 68 current Markdown docs unless the count changes due to repo edits
- no document content is intentionally trimmed
- search returns relevant docs across at least `dsa`, `system-design`, `lld`, `golang`, and `ai`
- images and SVG diagrams render in representative notes
- code blocks, tables, lists, and blockquotes render cleanly
- the app works on desktop and mobile widths
- the local server opens the reader at a working URL

Use browser screenshots for desktop and mobile after implementation because this is a reading UI, and layout regressions are visual.

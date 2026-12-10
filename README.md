# Prep

Personal preparation workspace for leveling up as a software developer.

## Model

- `markdown/` is the source of truth.
- `pdf/` is generated from `markdown/`.
- `cheatsheets/` holds standalone visual one-pagers as single HTML files or generated PDFs.
- Topic folders should mirror between `markdown/` and `pdf/`.
- Assets live beside the Markdown topic under note-scoped folders, for example `markdown/system-design/assets/rate-limiter/`.

## Workflow

1. Create or update notes in `markdown/`.
2. Add images, SVGs, or diagrams under the note's scoped asset folder.
3. For visual cheat sheets, create a self-contained HTML page under `cheatsheets/`.
4. Run `scripts/build-pdfs.sh`.
5. Publish generated PDFs from `pdf/` into Goodnotes and/or Apple Notes when you want them available on iPad.

## Local Setup

Install Pandoc and a PDF engine before generating PDFs locally:

```bash
brew install pandoc basictex
```

After installing BasicTeX, restart the terminal or make sure the TeX binaries are on your `PATH`.

## Read The Notes

`reader/` is a local reading site for everything under `markdown/`. It renders the
Markdown at runtime and never modifies a note.

```bash
./scripts/serve-reader.sh
```

That refreshes the index, serves the repo on port 8787, and opens the reader.
If the reader is already running when you add a note to `markdown/`, rebuild
the index and reload the page:

```bash
python3 scripts/build-reader.py
```

The reader has to be served from the repo root, because notes reference their
assets with paths relative to `markdown/`.

Keys: `⌘K` or `/` search titles, sections, and full note text · `f` focus mode
hides both rails · `t` theme · `w` reading width · `[` and `]` move between notes
· `\` toggles the library on narrow screens.

Layout: `reader/index.html` is the shell, `reader/app.js` renders and navigates,
`reader/app.css` holds the design, `reader/vendor/` holds pinned copies of
marked, highlight.js, and mermaid so the reader works offline, and
`reader/data/` is generated and ignored by Git.

## Build PDFs

```bash
./scripts/build-pdfs.sh
```

The script maps:

```text
markdown/<topic>/<note>.md
```

to:

```text
pdf/<topic>/<note>.pdf
```

## GitHub

For web agents and version history, keep this folder as a private GitHub repository. GitHub stores the Markdown source, assets, scripts, and instructions. Generated PDFs are intentionally ignored by default.

```bash
git init
git add .
git commit -m "Initialize prep workspace"
gh repo create prep --private --source=. --remote=origin --push
```

If you do not use GitHub CLI, create a private empty repository in GitHub first, then run:

```bash
git remote add origin <repo-url>
git branch -M main
git push -u origin main
```

## Published PDFs

Generated PDFs are local build artifacts and are ignored by Git:

```text
pdf/**/*.pdf
cheatsheets/**/*.pdf
```

Use them as published snapshots:

- Import or drag generated PDFs from `pdf/` into Goodnotes on Mac when you want Goodnotes/iPad review.
- Attach generated PDFs from `pdf/` into Apple Notes when you want Apple Notes/iCloud Notes sync.
- Keep `markdown/` as the editable source of truth. If a note changes, rebuild the PDF and republish the generated PDF.
- Do not treat Goodnotes or Apple Notes as live mirrors of the repo. Treat them as reading and annotation surfaces.

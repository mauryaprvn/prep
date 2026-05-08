# Prep

Personal preparation workspace for leveling up as a software developer.

## Model

- `markdown/` is the source of truth.
- `pdf/` is generated from `markdown/`.
- Topic folders should mirror between `markdown/` and `pdf/`.
- Assets live beside the Markdown topic under note-scoped folders, for example `markdown/system-design/assets/rate-limiter/`.

## Workflow

1. Create or update notes in `markdown/`.
2. Add images, SVGs, or diagrams under the note's scoped asset folder.
3. Run `scripts/build-pdfs.sh`.
4. Optionally run `scripts/sync-pdfs-to-icloud.sh` to copy generated PDFs into iCloud Drive.

## Local Setup

Install Pandoc and a PDF engine before generating PDFs locally:

```bash
brew install pandoc basictex
```

After installing BasicTeX, restart the terminal or make sure the TeX binaries are on your `PATH`.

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

## Sync PDFs To iCloud Drive

```bash
./scripts/sync-pdfs-to-icloud.sh
```

By default this copies `pdf/` to:

```text
~/Library/Mobile Documents/com~apple~CloudDocs/Prep PDFs/
```

Override the destination when needed:

```bash
ICLOUD_PDF_DIR="/path/to/folder" ./scripts/sync-pdfs-to-icloud.sh
```

## GitHub

For web agents and version history, initialize this folder as a private GitHub repository. The included GitHub Actions workflow can regenerate PDFs on pushes to `markdown/`, manual runs, and a nightly schedule.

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

## Optional Mac Automation

Install the launchd job to pull the latest repo changes, build PDFs, and sync them to iCloud Drive every 30 minutes:

```bash
cp launchd/com.prmaurya.prep-pdf-sync.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.prmaurya.prep-pdf-sync.plist
```

Stop it later with:

```bash
launchctl unload ~/Library/LaunchAgents/com.prmaurya.prep-pdf-sync.plist
```

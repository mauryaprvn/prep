# Docs Reader Site Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local JavaScript reader website that renders every Markdown note under `markdown/` without trimming content.

**Architecture:** A Python build script scans `markdown/`, reuses the existing preview renderer for Markdown and Mermaid support, emits generated per-document HTML plus a JSON manifest under `docs-site/generated/`, and serves a static single-page reader from `docs-site/index.html`. Vanilla JavaScript handles search, topic filters, document loading, outline navigation, reading controls, route state, and local scroll memory.

**Tech Stack:** Python 3 standard library, existing `scripts/generate-html-previews.py` renderer loaded via `importlib`, vanilla HTML/CSS/JavaScript, local static serving with `python3 -m http.server`.

---

## File Structure

- Create `scripts/build-docs-site.py`: scans Markdown notes, renders full HTML, rewrites asset paths, extracts metadata, and writes generated reader data.
- Create `tests/test_build_docs_site.py`: stdlib `unittest` coverage for scan rules, slug generation, title extraction, heading outline, asset path rewriting, manifest writing, and full-content preservation.
- Create `docs-site/index.html`: static app shell for the reader.
- Create `docs-site/assets/site.css`: minimal responsive reading layout and document typography.
- Create `docs-site/assets/site.js`: client-side reader app, search, routing, preferences, and scroll memory.
- Modify `.gitignore`: ignore `docs-site/generated/` because it is derived from `markdown/`.
- Generated during verification: `docs-site/generated/manifest.json` and `docs-site/generated/docs/**/*.html`.

## Task 1: Builder Skeleton And Scan Rules

**Files:**
- Create: `scripts/build-docs-site.py`
- Create: `tests/test_build_docs_site.py`
- Modify: `.gitignore`

- [ ] **Step 1: Write failing unit tests for scan, slug, and title behavior**

Create `tests/test_build_docs_site.py` with this content:

```python
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-docs-site.py"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_docs_site", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class BuildDocsSiteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.builder = load_builder()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.markdown = self.root / "markdown"
        self.markdown.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_note(self, rel: str, text: str) -> Path:
        path = self.markdown / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_iter_notes_excludes_assets_and_sorts(self) -> None:
        first = self.write_note("dsa/sliding-window.md", "# Sliding Window\n")
        second = self.write_note("ai/tool-use.md", "# Tool Use\n")
        self.write_note("dsa/assets/sliding-window/raw.md", "# Asset Note\n")

        notes = list(self.builder.iter_notes(self.markdown))

        self.assertEqual(notes, [second, first])

    def test_slug_for_note_uses_markdown_relative_path(self) -> None:
        note = self.write_note("system-design/foundations/database-storage-engines.md", "# Storage\n")

        self.assertEqual(
            self.builder.slug_for_note(self.markdown, note),
            "system-design/foundations/database-storage-engines",
        )

    def test_title_from_markdown_prefers_first_h1(self) -> None:
        text = "intro\n\n# Database Storage Engines\n\n## Heap Files\n"

        self.assertEqual(
            self.builder.title_from_markdown("fallback-title", text),
            "Database Storage Engines",
        )

    def test_title_from_markdown_falls_back_to_filename(self) -> None:
        text = "No heading here\n"

        self.assertEqual(
            self.builder.title_from_markdown("lru-cache-lld", text),
            "Lru Cache Lld",
        )


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests and verify they fail because the builder does not exist**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: `ERROR` with a missing `scripts/build-docs-site.py` path or missing functions.

- [ ] **Step 3: Add the builder skeleton**

Create `scripts/build-docs-site.py` with this content:

```python
#!/usr/bin/env python3
"""Build the local docs reader site from Markdown notes."""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
from pathlib import Path
import re
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
MARKDOWN_DIR = ROOT / "markdown"
SITE_DIR = ROOT / "docs-site"
GENERATED_DIR = SITE_DIR / "generated"


def load_preview_renderer() -> Any:
    renderer_path = ROOT / "scripts" / "generate-html-previews.py"
    spec = importlib.util.spec_from_file_location("prep_preview_renderer", renderer_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load preview renderer at {renderer_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def iter_notes(markdown_dir: Path) -> list[Path]:
    notes: list[Path] = []
    for note in markdown_dir.rglob("*.md"):
        if "assets" in note.relative_to(markdown_dir).parts:
            continue
        notes.append(note)
    return sorted(notes)


def slug_for_note(markdown_dir: Path, note: Path) -> str:
    return note.relative_to(markdown_dir).with_suffix("").as_posix()


def title_from_markdown(fallback_slug: str, text: str) -> str:
    for line in text.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return match.group(1).strip()
    return fallback_slug.rsplit("/", 1)[-1].replace("-", " ").title()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--markdown-dir", type=Path, default=None)
    parser.add_argument("--site-dir", type=Path, default=None)
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Ignore generated site output**

Modify `.gitignore` so the generated reader content is not committed:

```gitignore
docs-site/generated/
```

Keep the existing `.superpowers/` ignore rule.

- [ ] **Step 5: Run tests and verify they pass**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: 4 tests pass.

- [ ] **Step 6: Commit Task 1**

Run:

```bash
git add .gitignore scripts/build-docs-site.py tests/test_build_docs_site.py
git commit -m "Add docs reader builder skeleton"
```

## Task 2: Render Full Documents And Metadata

**Files:**
- Modify: `scripts/build-docs-site.py`
- Modify: `tests/test_build_docs_site.py`

- [ ] **Step 1: Add failing tests for content rendering, asset rewriting, heading outline, and search text**

Append these tests inside `BuildDocsSiteTests`:

```python
    def test_rewrite_asset_sources_points_back_to_markdown_tree(self) -> None:
        note = self.write_note("dsa/assets-demo.md", "# Demo\n\n![Chart](assets/assets-demo/chart.svg)\n")
        html_text = '<p><img src="assets/assets-demo/chart.svg" alt="Chart"></p>'

        rewritten = self.builder.rewrite_asset_sources(
            html_text,
            note=note,
            markdown_dir=self.markdown,
        )

        self.assertIn('src="../markdown/dsa/assets/assets-demo/chart.svg"', rewritten)

    def test_enrich_headings_adds_ids_and_outline(self) -> None:
        html_text = "<h1>Title</h1>\n<h2>Why This Works</h2>\n<h2>Why This Works</h2>"

        enriched, outline = self.builder.enrich_headings(html_text)

        self.assertIn('<h1 id="title">Title</h1>', enriched)
        self.assertIn('<h2 id="why-this-works">Why This Works</h2>', enriched)
        self.assertIn('<h2 id="why-this-works-2">Why This Works</h2>', enriched)
        self.assertEqual(
            outline,
            [
                {"level": 1, "id": "title", "text": "Title"},
                {"level": 2, "id": "why-this-works", "text": "Why This Works"},
                {"level": 2, "id": "why-this-works-2", "text": "Why This Works"},
            ],
        )

    def test_build_document_preserves_full_content_and_metadata(self) -> None:
        note = self.write_note(
            "golang/maps.md",
            "# Go Maps\n\nIntro paragraph.\n\n## Lookup\n\n```go\nvalue := table[key]\n```\n\nFinal paragraph.\n",
        )

        document = self.builder.build_document(
            root=self.root,
            markdown_dir=self.markdown,
            site_dir=self.root / "docs-site",
            note=note,
            renderer=self.builder.load_preview_renderer(),
        )

        self.assertEqual(document["slug"], "golang/maps")
        self.assertEqual(document["sourcePath"], "markdown/golang/maps.md")
        self.assertEqual(document["topic"], "golang")
        self.assertEqual(document["title"], "Go Maps")
        self.assertIn("Intro paragraph.", document["searchText"])
        self.assertIn("Final paragraph.", document["searchText"])
        self.assertEqual(document["wordCount"], 6)
        self.assertEqual(document["contentPath"], "generated/docs/golang/maps.html")
        self.assertEqual(document["outline"][1]["text"], "Lookup")
```

- [ ] **Step 2: Run tests and verify they fail on missing functions**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: failures for `rewrite_asset_sources`, `enrich_headings`, and `build_document`.

- [ ] **Step 3: Implement metadata and rendering helpers**

Add these helpers to `scripts/build-docs-site.py` after `title_from_markdown`:

```python
def slugify_heading(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "section"


def strip_tags(value: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", value)
    return html.unescape(re.sub(r"\s+", " ", without_tags)).strip()


def plain_text_from_html(value: str) -> str:
    return strip_tags(value)


def rewrite_asset_sources(html_text: str, *, note: Path, markdown_dir: Path) -> str:
    note_dir = note.parent

    def replace(match: re.Match[str]) -> str:
        quote = match.group(1)
        src = match.group(2)
        if re.match(r"^(?:[a-z]+:|/|#)", src):
            return match.group(0)
        target = (note_dir / src).resolve()
        rel_to_markdown = target.relative_to(markdown_dir.resolve()).as_posix()
        return f'src={quote}../markdown/{rel_to_markdown}{quote}'

    return re.sub(r'src=(["\'])([^"\']+)\1', replace, html_text)


def enrich_headings(html_text: str) -> tuple[str, list[dict[str, Any]]]:
    seen: dict[str, int] = {}
    outline: list[dict[str, Any]] = []

    def replace(match: re.Match[str]) -> str:
        level = int(match.group(1))
        attrs = match.group(2)
        body = match.group(3)
        text = strip_tags(body)
        base = slugify_heading(text)
        seen[base] = seen.get(base, 0) + 1
        heading_id = base if seen[base] == 1 else f"{base}-{seen[base]}"
        outline.append({"level": level, "id": heading_id, "text": text})
        attrs_without_id = re.sub(r'\s+id=(["\']).*?\1', "", attrs)
        return f'<h{level}{attrs_without_id} id="{heading_id}">{body}</h{level}>'

    enriched = re.sub(r"<h([1-6])([^>]*)>(.*?)</h\1>", replace, html_text, flags=re.DOTALL)
    return enriched, outline


def topic_for_slug(slug: str) -> str:
    return slug.split("/", 1)[0]


def word_count(value: str) -> int:
    return len(re.findall(r"\b[\w+-]+\b", value))


def build_document(
    *,
    root: Path,
    markdown_dir: Path,
    site_dir: Path,
    note: Path,
    renderer: Any,
) -> dict[str, Any]:
    text = note.read_text(encoding="utf-8")
    slug = slug_for_note(markdown_dir, note)
    mermaid_blocks = renderer.collect_mermaid_blocks(text)
    mermaid_assets = renderer.render_mermaid_assets(root, note, mermaid_blocks)
    rendered = renderer.markdown_to_html(note, text, mermaid_assets)
    rendered = rewrite_asset_sources(rendered, note=note, markdown_dir=markdown_dir)
    rendered, outline = enrich_headings(rendered)
    plain_text = plain_text_from_html(rendered)
    content_rel = Path("generated") / "docs" / Path(slug).with_suffix(".html")
    return {
        "slug": slug,
        "sourcePath": note.relative_to(root).as_posix(),
        "topic": topic_for_slug(slug),
        "title": title_from_markdown(slug, text),
        "contentPath": content_rel.as_posix(),
        "searchText": plain_text,
        "outline": outline,
        "wordCount": word_count(plain_text),
        "modified": int(note.stat().st_mtime),
    }
```

- [ ] **Step 4: Run tests and verify they pass**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit Task 2**

Run:

```bash
git add scripts/build-docs-site.py tests/test_build_docs_site.py
git commit -m "Render docs reader content metadata"
```

## Task 3: Emit Generated Reader Data

**Files:**
- Modify: `scripts/build-docs-site.py`
- Modify: `tests/test_build_docs_site.py`

- [ ] **Step 1: Add failing build-output test**

Append this test inside `BuildDocsSiteTests`:

```python
    def test_build_site_writes_manifest_and_document_html(self) -> None:
        self.write_note("ai/rag.md", "# RAG\n\nRetrieval text.\n")
        self.write_note("lld/lru-cache.md", "# LRU Cache\n\nCache text.\n")
        site_dir = self.root / "docs-site"

        result = self.builder.build_site(
            root=self.root,
            markdown_dir=self.markdown,
            site_dir=site_dir,
        )

        manifest_path = site_dir / "generated" / "manifest.json"
        ai_doc = site_dir / "generated" / "docs" / "ai" / "rag.html"
        lld_doc = site_dir / "generated" / "docs" / "lld" / "lru-cache.html"

        self.assertEqual(result["count"], 2)
        self.assertTrue(manifest_path.exists())
        self.assertTrue(ai_doc.exists())
        self.assertTrue(lld_doc.exists())

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual([doc["slug"] for doc in manifest["documents"]], ["ai/rag", "lld/lru-cache"])
        self.assertEqual(manifest["topics"], ["ai", "lld"])
        self.assertIn("Retrieval text.", ai_doc.read_text(encoding="utf-8"))
```

Add `import json` near the top of `tests/test_build_docs_site.py`.

- [ ] **Step 2: Run tests and verify they fail on missing `build_site`**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: failure for missing `build_site`.

- [ ] **Step 3: Implement generated output writing**

Add these functions to `scripts/build-docs-site.py`:

```python
def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_document_html(site_dir: Path, document: dict[str, Any], html_text: str) -> None:
    output = site_dir / document["contentPath"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html_text, encoding="utf-8")


def build_site(*, root: Path, markdown_dir: Path, site_dir: Path) -> dict[str, Any]:
    renderer = load_preview_renderer()
    documents: list[dict[str, Any]] = []
    generated_docs_dir = site_dir / "generated" / "docs"
    generated_docs_dir.mkdir(parents=True, exist_ok=True)

    for note in iter_notes(markdown_dir):
        text = note.read_text(encoding="utf-8")
        slug = slug_for_note(markdown_dir, note)
        mermaid_blocks = renderer.collect_mermaid_blocks(text)
        mermaid_assets = renderer.render_mermaid_assets(root, note, mermaid_blocks)
        rendered = renderer.markdown_to_html(note, text, mermaid_assets)
        rendered = rewrite_asset_sources(rendered, note=note, markdown_dir=markdown_dir)
        rendered, outline = enrich_headings(rendered)
        plain_text = plain_text_from_html(rendered)
        content_rel = Path("generated") / "docs" / Path(slug).with_suffix(".html")
        document = {
            "slug": slug,
            "sourcePath": note.relative_to(root).as_posix(),
            "topic": topic_for_slug(slug),
            "title": title_from_markdown(slug, text),
            "contentPath": content_rel.as_posix(),
            "searchText": plain_text,
            "outline": outline,
            "wordCount": word_count(plain_text),
            "modified": int(note.stat().st_mtime),
        }
        write_document_html(site_dir, document, rendered)
        documents.append(document)

    topics = sorted({document["topic"] for document in documents})
    manifest = {
        "generatedBy": "scripts/build-docs-site.py",
        "documentCount": len(documents),
        "topics": topics,
        "documents": documents,
    }
    write_json(site_dir / "generated" / "manifest.json", manifest)
    return {"count": len(documents), "manifest": manifest}
```

Replace `main` with:

```python
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--markdown-dir", type=Path, default=None)
    parser.add_argument("--site-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    root = args.root.resolve()
    markdown_dir = (args.markdown_dir or root / "markdown").resolve()
    site_dir = (args.site_dir or root / "docs-site").resolve()

    if not markdown_dir.is_dir():
        print(f"No markdown directory found at {markdown_dir}", file=sys.stderr)
        return 1

    result = build_site(root=root, markdown_dir=markdown_dir, site_dir=site_dir)
    print(f"Built docs reader data for {result['count']} document(s).")
    print(f"Manifest: {(site_dir / 'generated' / 'manifest.json').relative_to(root)}")
    return 0
```

- [ ] **Step 4: Run tests and verify they pass**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: all tests pass.

- [ ] **Step 5: Run builder on the real repo**

Run:

```bash
python3 scripts/build-docs-site.py
```

Expected: `Built docs reader data for 68 document(s).` unless the Markdown count has changed.

- [ ] **Step 6: Commit Task 3**

Run:

```bash
git add scripts/build-docs-site.py tests/test_build_docs_site.py
git commit -m "Generate docs reader manifest"
```

## Task 4: Static Reader Shell And Styling

**Files:**
- Create: `docs-site/index.html`
- Create: `docs-site/assets/site.css`

- [ ] **Step 1: Create the app shell**

Create `docs-site/index.html`:

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Prep Docs Reader</title>
  <link rel="stylesheet" href="assets/site.css">
</head>
<body>
  <div class="app-shell">
    <aside class="library-panel" aria-label="Document library">
      <header class="library-header">
        <p class="eyebrow">Prep Docs</p>
        <h1>Reader</h1>
        <p id="doc-count" class="count-label">Loading docs</p>
      </header>
      <label class="search-box">
        <span>Search</span>
        <input id="search-input" type="search" aria-label="Search title, path, heading, and body" autocomplete="off">
      </label>
      <nav id="topic-filters" class="topic-filters" aria-label="Topics"></nav>
      <div id="doc-list" class="doc-list" role="list"></div>
    </aside>

    <main class="reader-panel">
      <div class="reader-toolbar" aria-label="Reading controls">
        <button id="library-toggle" class="icon-button mobile-only" type="button" aria-label="Toggle library">☰</button>
        <div class="doc-path" id="doc-path">Select a document</div>
        <div class="toolbar-spacer"></div>
        <button id="font-minus" class="text-button" type="button">A-</button>
        <button id="font-plus" class="text-button" type="button">A+</button>
        <button id="width-toggle" class="text-button" type="button">Width</button>
        <button id="theme-toggle" class="text-button" type="button">Warm</button>
      </div>
      <article id="article" class="article" aria-live="polite">
        <section class="empty-state">
          <h2>Build the reader data</h2>
          <p>Run <code>python3 scripts/build-docs-site.py</code>, then refresh this page.</p>
        </section>
      </article>
    </main>

    <aside class="outline-panel" aria-label="Document outline">
      <h2>Outline</h2>
      <nav id="outline"></nav>
    </aside>
  </div>
  <script src="assets/site.js"></script>
</body>
</html>
```

- [ ] **Step 2: Create the minimal reading CSS**

Create `docs-site/assets/site.css` with this complete stylesheet:

```css
:root {
  color-scheme: light;
  --bg: #f6f7f9;
  --panel: #ffffff;
  --ink: #172033;
  --muted: #667085;
  --soft: #eef1f5;
  --line: #d8dee8;
  --accent: #2563eb;
  --code-bg: #f8fafc;
  --shadow: 0 18px 48px rgba(15, 23, 42, 0.08);
  --reader-width: 820px;
  --reader-font: 16px;
}

:root[data-theme="warm"] {
  --bg: #f8f5ef;
  --panel: #fffdf8;
  --ink: #201a14;
  --muted: #766a5d;
  --soft: #f0e8dc;
  --line: #ded3c3;
  --accent: #8a4b19;
  --code-bg: #fbf7ef;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}

button,
input {
  font: inherit;
}

.app-shell {
  min-height: 100vh;
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr) 240px;
}

.library-panel,
.outline-panel {
  position: sticky;
  top: 0;
  height: 100vh;
  overflow: auto;
  background: var(--panel);
  border-color: var(--line);
}

.library-panel {
  border-right: 1px solid var(--line);
  padding: 24px 18px;
}

.outline-panel {
  border-left: 1px solid var(--line);
  padding: 28px 18px;
}

.library-header h1 {
  margin: 0;
  font-size: 28px;
  line-height: 1.1;
}

.eyebrow,
.count-label {
  margin: 0 0 6px;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.search-box {
  display: grid;
  gap: 7px;
  margin: 24px 0 16px;
  color: var(--muted);
  font-size: 12px;
}

.search-box input {
  width: 100%;
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 10px 11px;
  background: var(--panel);
  color: var(--ink);
}

.topic-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 16px;
}

.topic-filter,
.doc-link,
.text-button,
.icon-button {
  border: 1px solid var(--line);
  background: var(--panel);
  color: var(--ink);
  cursor: pointer;
}

.topic-filter {
  border-radius: 999px;
  padding: 5px 9px;
  color: var(--muted);
  font-size: 12px;
}

.topic-filter.active {
  border-color: var(--accent);
  color: var(--accent);
}

.doc-list {
  display: grid;
  gap: 7px;
}

.doc-link {
  width: 100%;
  text-align: left;
  border-radius: 9px;
  padding: 10px 11px;
}

.doc-link.active {
  border-color: var(--accent);
  box-shadow: inset 3px 0 0 var(--accent);
}

.doc-title {
  display: block;
  font-weight: 650;
}

.doc-meta {
  display: block;
  margin-top: 3px;
  color: var(--muted);
  font-size: 12px;
}

.reader-panel {
  min-width: 0;
  padding: 0 28px 56px;
}

.reader-toolbar {
  position: sticky;
  top: 0;
  z-index: 3;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 58px;
  background: color-mix(in srgb, var(--bg) 92%, transparent);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line);
}

.doc-path {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
  font-size: 13px;
}

.toolbar-spacer {
  flex: 1;
}

.text-button,
.icon-button {
  border-radius: 8px;
  padding: 7px 10px;
}

.article {
  max-width: var(--reader-width);
  margin: 0 auto;
  padding: 34px 0 90px;
  font-size: var(--reader-font);
}

.article h1,
.article h2,
.article h3,
.article h4 {
  line-height: 1.22;
  color: var(--ink);
}

.article h1 {
  margin: 0 0 26px;
  font-size: 2.1em;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}

.article h2 {
  margin: 2.1em 0 0.75em;
  font-size: 1.45em;
}

.article h3 {
  margin: 1.7em 0 0.6em;
  font-size: 1.18em;
}

.article p,
.article li {
  color: color-mix(in srgb, var(--ink) 90%, var(--muted));
}

.article a {
  color: var(--accent);
  text-decoration-thickness: 1px;
  text-underline-offset: 3px;
}

.article img {
  display: block;
  max-width: 100%;
  margin: 20px auto 26px;
}

.article table {
  width: 100%;
  border-collapse: collapse;
  margin: 18px 0 24px;
  font-size: 0.92em;
}

.article th,
.article td {
  border: 1px solid var(--line);
  padding: 8px 10px;
  vertical-align: top;
}

.article th {
  background: var(--soft);
  text-align: left;
}

.article code {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  font-size: 0.9em;
  background: var(--soft);
  padding: 0.12em 0.3em;
  border-radius: 4px;
}

.article pre {
  overflow-x: auto;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--code-bg);
  padding: 14px 16px;
}

.article pre code {
  background: transparent;
  padding: 0;
}

.article blockquote {
  margin: 18px 0;
  padding: 10px 16px;
  border-left: 3px solid var(--accent);
  background: var(--soft);
}

.outline-panel h2 {
  margin: 0 0 14px;
  font-size: 13px;
  color: var(--muted);
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.outline-link {
  display: block;
  padding: 5px 0;
  color: var(--muted);
  text-decoration: none;
  font-size: 13px;
}

.outline-link[data-level="3"] {
  padding-left: 12px;
}

.outline-link[data-level="4"],
.outline-link[data-level="5"],
.outline-link[data-level="6"] {
  padding-left: 22px;
}

.empty-state {
  margin: 60px auto;
  padding: 24px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel);
  box-shadow: var(--shadow);
}

.mobile-only {
  display: none;
}

@media (max-width: 1080px) {
  .app-shell {
    grid-template-columns: 280px minmax(0, 1fr);
  }

  .outline-panel {
    display: none;
  }
}

@media (max-width: 760px) {
  .app-shell {
    grid-template-columns: 1fr;
  }

  .library-panel {
    position: fixed;
    z-index: 10;
    inset: 0 auto 0 0;
    width: min(86vw, 340px);
    transform: translateX(-105%);
    transition: transform 180ms ease;
    box-shadow: var(--shadow);
  }

  body.library-open .library-panel {
    transform: translateX(0);
  }

  .reader-panel {
    padding: 0 18px 48px;
  }

  .mobile-only {
    display: inline-flex;
  }
}
```

- [ ] **Step 3: Run a static shell smoke check**

Run:

```bash
test -f docs-site/index.html && test -f docs-site/assets/site.css
```

Expected: command exits with status 0.

- [ ] **Step 4: Commit Task 4**

Run:

```bash
git add docs-site/index.html docs-site/assets/site.css
git commit -m "Add docs reader shell"
```

## Task 5: Reader JavaScript

**Files:**
- Create: `docs-site/assets/site.js`

- [ ] **Step 1: Create the client app**

Create `docs-site/assets/site.js`:

```javascript
const state = {
  manifest: null,
  documents: [],
  activeTopic: "all",
  activeDoc: null,
  query: "",
  preferences: loadPreferences()
};

const els = {
  docCount: document.querySelector("#doc-count"),
  search: document.querySelector("#search-input"),
  topics: document.querySelector("#topic-filters"),
  list: document.querySelector("#doc-list"),
  article: document.querySelector("#article"),
  outline: document.querySelector("#outline"),
  path: document.querySelector("#doc-path"),
  fontMinus: document.querySelector("#font-minus"),
  fontPlus: document.querySelector("#font-plus"),
  widthToggle: document.querySelector("#width-toggle"),
  themeToggle: document.querySelector("#theme-toggle"),
  libraryToggle: document.querySelector("#library-toggle")
};

function loadPreferences() {
  try {
    return JSON.parse(localStorage.getItem("prepDocsReaderPrefs") || "{}");
  } catch {
    return {};
  }
}

function savePreferences() {
  localStorage.setItem("prepDocsReaderPrefs", JSON.stringify(state.preferences));
}

function applyPreferences() {
  const theme = state.preferences.theme || "light";
  const fontSize = state.preferences.fontSize || 16;
  const width = state.preferences.width || 820;
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.setProperty("--reader-font", `${fontSize}px`);
  document.documentElement.style.setProperty("--reader-width", `${width}px`);
  els.themeToggle.textContent = theme === "warm" ? "Light" : "Warm";
}

function routeSlug() {
  const params = new URLSearchParams(location.hash.replace(/^#/, ""));
  return params.get("doc");
}

function setRoute(slug, headingId) {
  const params = new URLSearchParams();
  params.set("doc", slug);
  if (headingId) {
    params.set("section", headingId);
  }
  history.replaceState(null, "", `#${params.toString()}`);
}

function normalize(value) {
  return value.toLowerCase();
}

function filteredDocuments() {
  const query = normalize(state.query.trim());
  return state.documents.filter((doc) => {
    const topicMatch = state.activeTopic === "all" || doc.topic === state.activeTopic;
    const queryMatch = !query || normalize(`${doc.title} ${doc.sourcePath} ${doc.searchText}`).includes(query);
    return topicMatch && queryMatch;
  });
}

function renderTopics() {
  const topics = ["all", ...state.manifest.topics];
  els.topics.innerHTML = topics.map((topic) => {
    const label = topic === "all" ? "All" : topic;
    const active = topic === state.activeTopic ? " active" : "";
    return `<button class="topic-filter${active}" type="button" data-topic="${topic}">${label}</button>`;
  }).join("");
}

function renderList() {
  const docs = filteredDocuments();
  els.list.innerHTML = docs.map((doc) => {
    const active = state.activeDoc && state.activeDoc.slug === doc.slug ? " active" : "";
    return `
      <button class="doc-link${active}" type="button" data-slug="${doc.slug}">
        <span class="doc-title">${escapeHtml(doc.title)}</span>
        <span class="doc-meta">${escapeHtml(doc.topic)} · ${doc.wordCount.toLocaleString()} words</span>
      </button>
    `;
  }).join("");
  els.docCount.textContent = `${docs.length} of ${state.documents.length} docs`;
}

function renderOutline(doc) {
  if (!doc || !doc.outline.length) {
    els.outline.innerHTML = '<p class="count-label">No headings</p>';
    return;
  }
  els.outline.innerHTML = doc.outline.map((heading) => {
    return `<a class="outline-link" data-level="${heading.level}" href="#${heading.id}" data-heading="${heading.id}">${escapeHtml(heading.text)}</a>`;
  }).join("");
}

function rememberScroll(slug) {
  if (!slug) return;
  const positions = JSON.parse(localStorage.getItem("prepDocsReaderScroll") || "{}");
  positions[slug] = window.scrollY;
  localStorage.setItem("prepDocsReaderScroll", JSON.stringify(positions));
}

function restoreScroll(slug) {
  const params = new URLSearchParams(location.hash.replace(/^#/, ""));
  const section = params.get("section");
  if (section) {
    document.getElementById(section)?.scrollIntoView();
    return;
  }
  const positions = JSON.parse(localStorage.getItem("prepDocsReaderScroll") || "{}");
  window.scrollTo({ top: positions[slug] || 0 });
}

async function openDocument(slug, options = {}) {
  const doc = state.documents.find((candidate) => candidate.slug === slug) || state.documents[0];
  if (!doc) return;
  if (state.activeDoc && state.activeDoc.slug !== doc.slug) {
    rememberScroll(state.activeDoc.slug);
  }
  const response = await fetch(doc.contentPath);
  if (!response.ok) {
    els.article.innerHTML = `<section class="empty-state"><h2>Document missing</h2><p>Run <code>python3 scripts/build-docs-site.py</code> and refresh.</p></section>`;
    return;
  }
  const html = await response.text();
  state.activeDoc = doc;
  state.preferences.lastDoc = doc.slug;
  savePreferences();
  els.article.innerHTML = html;
  els.path.textContent = doc.sourcePath;
  renderList();
  renderOutline(doc);
  setRoute(doc.slug, options.headingId);
  requestAnimationFrame(() => restoreScroll(doc.slug));
  document.body.classList.remove("library-open");
}

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  }[char]));
}

function bindEvents() {
  els.search.addEventListener("input", () => {
    state.query = els.search.value;
    renderList();
  });

  els.topics.addEventListener("click", (event) => {
    const button = event.target.closest("[data-topic]");
    if (!button) return;
    state.activeTopic = button.dataset.topic;
    renderTopics();
    renderList();
  });

  els.list.addEventListener("click", (event) => {
    const button = event.target.closest("[data-slug]");
    if (!button) return;
    openDocument(button.dataset.slug);
  });

  els.outline.addEventListener("click", (event) => {
    const link = event.target.closest("[data-heading]");
    if (!link || !state.activeDoc) return;
    event.preventDefault();
    setRoute(state.activeDoc.slug, link.dataset.heading);
    document.getElementById(link.dataset.heading)?.scrollIntoView({ behavior: "smooth" });
  });

  els.fontMinus.addEventListener("click", () => {
    state.preferences.fontSize = Math.max(14, (state.preferences.fontSize || 16) - 1);
    savePreferences();
    applyPreferences();
  });

  els.fontPlus.addEventListener("click", () => {
    state.preferences.fontSize = Math.min(21, (state.preferences.fontSize || 16) + 1);
    savePreferences();
    applyPreferences();
  });

  els.widthToggle.addEventListener("click", () => {
    state.preferences.width = (state.preferences.width || 820) === 820 ? 980 : 820;
    savePreferences();
    applyPreferences();
  });

  els.themeToggle.addEventListener("click", () => {
    state.preferences.theme = (state.preferences.theme || "light") === "light" ? "warm" : "light";
    savePreferences();
    applyPreferences();
  });

  els.libraryToggle.addEventListener("click", () => {
    document.body.classList.toggle("library-open");
  });

  window.addEventListener("beforeunload", () => {
    rememberScroll(state.activeDoc?.slug);
  });
}

async function init() {
  applyPreferences();
  bindEvents();
  try {
    const response = await fetch("generated/manifest.json");
    if (!response.ok) throw new Error(`manifest status ${response.status}`);
    state.manifest = await response.json();
    state.documents = state.manifest.documents;
    renderTopics();
    renderList();
    await openDocument(routeSlug() || state.preferences.lastDoc || state.documents[0]?.slug);
  } catch (error) {
    els.docCount.textContent = "Reader data missing";
    els.article.innerHTML = `<section class="empty-state"><h2>Build the reader data</h2><p>Run <code>python3 scripts/build-docs-site.py</code>, then refresh this page.</p></section>`;
  }
}

init();
```

- [ ] **Step 2: Build generated data**

Run:

```bash
python3 scripts/build-docs-site.py
```

Expected: generated manifest and document HTML are written under `docs-site/generated/`.

- [ ] **Step 3: Commit Task 5**

Run:

```bash
git add docs-site/assets/site.js
git commit -m "Add docs reader app"
```

## Task 6: Full Verification And Visual Checks

**Files:**
- No source edits expected unless verification exposes defects.

- [ ] **Step 1: Run unit tests**

Run:

```bash
python3 -m unittest tests.test_build_docs_site -v
```

Expected: all tests pass.

- [ ] **Step 2: Rebuild reader data from the real corpus**

Run:

```bash
python3 scripts/build-docs-site.py
```

Expected: `Built docs reader data for 68 document(s).` unless the current Markdown note count has changed.

- [ ] **Step 3: Check manifest count against source count**

Run:

```bash
python3 - <<'PY'
import json
from pathlib import Path

source = [
    path for path in Path("markdown").rglob("*.md")
    if "assets" not in path.relative_to("markdown").parts
]
manifest = json.loads(Path("docs-site/generated/manifest.json").read_text())
print(f"source={len(source)} manifest={manifest['documentCount']}")
raise SystemExit(0 if len(source) == manifest["documentCount"] else 1)
PY
```

Expected: source count equals manifest count.

- [ ] **Step 4: Start the local server**

Run from `docs-site/`:

```bash
python3 -m http.server 4173
```

Expected: server listens at `http://localhost:4173/`. If the sandbox blocks local listening with `EPERM`, rerun the command with escalated permission.

- [ ] **Step 5: Open desktop browser and inspect core behavior**

Open:

```text
http://localhost:4173/
```

Verify:

- the left library lists documents
- search for `redis` returns system-design notes
- search for `lru` returns the LLD cache note
- opening a document shows the full article
- the right outline links scroll to sections
- font, width, and warm theme controls work
- representative SVG diagrams render in `markdown/dsa/graph-staff-interview-prep-go.md` or another diagram-heavy note

- [ ] **Step 6: Inspect mobile width**

Use a browser viewport near `390x844`.

Verify:

- the library is hidden until toggled
- the article remains readable
- toolbar controls do not overlap
- code blocks scroll horizontally instead of breaking layout

- [ ] **Step 7: Stop the local server**

Stop the server session with `Ctrl-C` after screenshots and checks are complete.

- [ ] **Step 8: Commit verification fixes or final state**

If verification required fixes:

```bash
git add scripts/build-docs-site.py tests/test_build_docs_site.py docs-site/index.html docs-site/assets/site.css docs-site/assets/site.js
git commit -m "Polish docs reader verification"
```

If no fixes were required, do not create an empty commit.

## Self-Review Checklist

- Spec coverage: the plan builds a focused JavaScript reader, scans every Markdown note, preserves full content, provides search/topic filters, renders an outline, persists reading preferences, and includes desktop/mobile verification.
- Placeholder scan: this plan contains concrete file paths, code, commands, and expected outcomes.
- Type consistency: builder functions use `Path`, document records use `slug`, `sourcePath`, `topic`, `title`, `contentPath`, `searchText`, `outline`, `wordCount`, and `modified` consistently across Python tests, generated manifest, and JavaScript.

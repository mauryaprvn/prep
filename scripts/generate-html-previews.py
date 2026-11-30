#!/usr/bin/env python3
"""Generate HTML previews for Markdown notes and render Mermaid blocks.

This script intentionally supports the Markdown subset used in this prep repo:
headings, paragraphs, lists, blockquotes, tables, images, fenced code blocks, and
Mermaid diagrams. It leaves handwritten previews alone unless they contain the
generator marker below.
"""

from __future__ import annotations

import html
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


MARKER = "<!-- generated-by: scripts/generate-html-previews.py -->"

ALERT_TYPES = {"NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"}


CSS = r"""
:root {
  color-scheme: light;
  --ink: #182230;
  --muted: #526071;
  --line: #d6dde8;
  --code-bg: #f8fafc;
  --code-line: #d9e2ec;
  --code-ink: #1f2937;
  --accent: #1f6feb;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #fff;
  color: var(--ink);
  font: 15px/1.58 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
main {
  max-width: 960px;
  margin: 0 auto;
  padding: 42px 46px 64px;
}
h1, h2, h3, h4, h5, h6 {
  line-height: 1.22;
  color: #0f172a;
}
h1 {
  font-size: 34px;
  margin: 0 0 28px;
  padding-bottom: 14px;
  border-bottom: 2px solid var(--line);
}
h2 { font-size: 24px; margin: 34px 0 14px; padding-top: 8px; }
h3 { font-size: 18px; margin: 26px 0 10px; }
h4 { font-size: 16px; margin: 20px 0 8px; }
p { margin: 10px 0; }
a { color: var(--accent); text-decoration: none; }
ul, ol { padding-left: 24px; margin: 10px 0 14px; }
li { margin: 4px 0; }
blockquote {
  margin: 16px 0;
  padding: 10px 16px;
  border-left: 4px solid var(--accent);
  background: #f3f7ff;
  color: #1f2937;
}
blockquote.alert { border-left-color: var(--tone); background: var(--tone-bg); }
blockquote.alert-note      { --tone: #1f6feb; --tone-bg: #eef4ff; }
blockquote.alert-tip       { --tone: #1a7f37; --tone-bg: #eafbea; }
blockquote.alert-important { --tone: #8250df; --tone-bg: #f6f0ff; }
blockquote.alert-warning   { --tone: #9a6700; --tone-bg: #fff8e6; }
blockquote.alert-caution   { --tone: #cf222e; --tone-bg: #fff0f0; }
.alert-label {
  margin: 0 0 4px;
  color: var(--tone);
  font: 700 11px/1.2 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  text-transform: uppercase;
  letter-spacing: .04em;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 16px 0 22px;
  font-size: 13px;
}
th, td {
  border: 1px solid var(--line);
  padding: 8px 10px;
  vertical-align: top;
}
th { background: #eef2f7; text-align: left; font-weight: 700; }
tr:nth-child(even) td { background: #fafbfe; }
code {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  font-size: 0.9em;
  background: #eef2f7;
  color: #1f2937;
  padding: 0.12em 0.32em;
  border-radius: 4px;
}
.tab-label {
  margin: 18px 0 0;
  font-size: 0.82em;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--muted, #6b7280);
}
.tab-label + pre {
  margin-top: 6px;
}
pre {
  margin: 16px 0 20px;
  padding: 14px 16px;
  overflow-x: auto;
  border: 1px solid var(--code-line);
  border-radius: 8px;
  background: var(--code-bg);
  color: var(--code-ink);
  white-space: pre-wrap;
  word-break: break-word;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.65);
}
pre code {
  background: transparent;
  color: inherit;
  padding: 0;
  border-radius: 0;
  font-size: 12.5px;
}
.tok-keyword { color: #0f5ca8; font-weight: 700; }
.tok-type { color: #7c3aed; font-weight: 600; }
.tok-string { color: #047857; }
.tok-number { color: #b45309; }
.tok-comment { color: #64748b; font-style: italic; }
.tok-func { color: #9333ea; font-weight: 600; }
.tok-builtin { color: #0369a1; font-weight: 600; }
.tok-method { color: #2563eb; }
.tok-http-method { color: #0f5ca8; font-weight: 700; }
.tok-http-status { color: #b45309; font-weight: 700; }
img {
  max-width: 100%;
  display: block;
  margin: 18px auto 24px;
}
.mermaid-render {
  margin: 18px auto 24px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  page-break-inside: avoid;
}
.mermaid-render img { margin: 0 auto; }
hr {
  border: 0;
  border-top: 1px solid var(--line);
  margin: 28px 0;
}
@page { margin: 0.6in; }
@media print {
  body { font-size: 11.2pt; }
  main { max-width: none; padding: 0; }
  h1 { font-size: 25pt; }
  h2 { font-size: 18pt; page-break-after: avoid; }
  h3 { font-size: 14pt; page-break-after: avoid; }
  table, pre, blockquote, .mermaid-render, img { page-break-inside: avoid; }
  a { color: inherit; }
}
"""


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def inline(text: str) -> str:
    text = html.escape(text)
    # Set code spans aside first, so `Sum[int](xs)` is not read as a link.
    codes: list[str] = []

    def stash(m: re.Match) -> str:
        codes.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash, text)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)]+)\)",
        lambda m: f'<img src="{esc(m.group(2))}" alt="{esc(m.group(1))}">',
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: f'<a href="{esc(m.group(2))}">{m.group(1)}</a>',
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)


GO_KEYWORDS = {
    "break",
    "case",
    "chan",
    "const",
    "continue",
    "default",
    "defer",
    "else",
    "fallthrough",
    "for",
    "func",
    "go",
    "goto",
    "if",
    "import",
    "interface",
    "map",
    "package",
    "range",
    "return",
    "select",
    "struct",
    "switch",
    "type",
    "var",
}

GO_TYPES = {
    "bool",
    "byte",
    "complex64",
    "complex128",
    "error",
    "float32",
    "float64",
    "int",
    "int8",
    "int16",
    "int32",
    "int64",
    "rune",
    "string",
    "uint",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "uintptr",
}

GO_BUILTINS = {
    "append",
    "cap",
    "close",
    "complex",
    "copy",
    "delete",
    "imag",
    "len",
    "make",
    "new",
    "panic",
    "print",
    "println",
    "real",
    "recover",
    "nil",
    "true",
    "false",
    "iota",
}


def span(css_class: str, value: str) -> str:
    return f'<span class="{css_class}">{html.escape(value)}</span>'


def highlight_go(code: str) -> str:
    token_re = re.compile(
        r"//.*?$|/\*.*?\*/|`[^`]*`|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b",
        re.MULTILINE | re.DOTALL,
    )

    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.startswith("//") or token.startswith("/*"):
            return span("tok-comment", token)
        if token.startswith(("\"", "'", "`")):
            return span("tok-string", token)
        if re.fullmatch(r"\d+(?:\.\d+)?", token):
            return span("tok-number", token)
        if token in GO_KEYWORDS:
            return span("tok-keyword", token)
        if token in GO_TYPES:
            return span("tok-type", token)
        if token in GO_BUILTINS:
            return span("tok-builtin", token)
        return html.escape(token)

    escaped_parts: list[str] = []
    last = 0
    for match in token_re.finditer(code):
        escaped_parts.append(html.escape(code[last : match.start()]))
        escaped_parts.append(repl(match))
        last = match.end()
    escaped_parts.append(html.escape(code[last:]))
    highlighted = "".join(escaped_parts)
    highlighted = re.sub(
        r'(<span class="tok-keyword">func</span>\s+)([A-Za-z_][A-Za-z0-9_]*)',
        r'\1<span class="tok-func">\2</span>',
        highlighted,
    )
    return highlighted


def highlight_lua(code: str) -> str:
    keywords = {
        "and",
        "break",
        "do",
        "else",
        "elseif",
        "end",
        "false",
        "for",
        "function",
        "if",
        "in",
        "local",
        "nil",
        "not",
        "or",
        "repeat",
        "return",
        "then",
        "true",
        "until",
        "while",
    }
    token_re = re.compile(
        r"--.*?$|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b",
        re.MULTILINE,
    )

    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.startswith("--"):
            return span("tok-comment", token)
        if token.startswith(("\"", "'")):
            return span("tok-string", token)
        if re.fullmatch(r"\d+(?:\.\d+)?", token):
            return span("tok-number", token)
        if token in keywords:
            return span("tok-keyword", token)
        if token in {"tonumber", "math", "redis"}:
            return span("tok-builtin", token)
        return html.escape(token)

    parts: list[str] = []
    last = 0
    for match in token_re.finditer(code):
        parts.append(html.escape(code[last : match.start()]))
        parts.append(repl(match))
        last = match.end()
    parts.append(html.escape(code[last:]))
    return "".join(parts)


def highlight_http(code: str) -> str:
    highlighted = html.escape(code)
    highlighted = re.sub(
        r"^(GET|POST|PUT|PATCH|DELETE|HTTP/\d(?:\.\d)?)(.*)$",
        lambda m: span("tok-http-method", m.group(1)) + html.escape(m.group(2)),
        highlighted,
        flags=re.MULTILINE,
    )
    highlighted = re.sub(
        r"\b(429|200|201|400|401|403|404|500|503)\b",
        lambda m: span("tok-http-status", m.group(1)),
        highlighted,
    )
    highlighted = re.sub(
        r"^([A-Za-z-]+):",
        lambda m: span("tok-method", m.group(1)) + ":",
        highlighted,
        flags=re.MULTILINE,
    )
    return highlighted


def highlight_text(code: str) -> str:
    highlighted = html.escape(code)
    highlighted = re.sub(
        r"(&quot;[^&]*?&quot;|'[^']*?'|`[^`]*?`)",
        lambda m: span("tok-string", html.unescape(m.group(1))),
        highlighted,
    )
    highlighted = re.sub(
        r"\b(\d+(?:\.\d+)?)(ms|s|rps|rpm|%)?\b",
        lambda m: span("tok-number", m.group(0)),
        highlighted,
    )
    highlighted = re.sub(
        r"(^|\s)(ALLOW|DENY|ERROR|OK|OVER_LIMIT|GET|POST|PUT|DELETE|PATCH)(?=\s|:|$)",
        lambda m: m.group(1) + span("tok-keyword", m.group(2)),
        highlighted,
        flags=re.MULTILINE,
    )
    return highlighted


def highlight_code(code: str, language: str) -> str:
    normalized = language.lower()
    if normalized == "go":
        return highlight_go(code)
    if normalized == "lua":
        return highlight_lua(code)
    if normalized == "http":
        return highlight_http(code)
    if normalized in {"text", "txt"}:
        return highlight_text(code)
    return html.escape(code)


def is_table_separator(line: str) -> bool:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return "|" in line and bool(cells) and all(
        re.fullmatch(r":?-{3,}:?", cell or "") for cell in cells
    )


def parse_table(lines: list[str], index: int) -> tuple[str, int]:
    header = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
    rows: list[list[str]] = []
    index += 2
    while index < len(lines) and lines[index].strip() and "|" in lines[index]:
        rows.append([cell.strip() for cell in lines[index].strip().strip("|").split("|")])
        index += 1

    parts = ["<table><thead><tr>"]
    parts.extend(f"<th>{inline(cell)}</th>" for cell in header)
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append("<tr>")
        parts.extend(f"<td>{inline(cell)}</td>" for cell in row)
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts), index


def find_mmdc() -> str | None:
    env_path = os.environ.get("MMDC_BIN")
    if env_path and Path(env_path).is_file():
        return env_path

    path_candidate = shutil.which("mmdc")
    if path_candidate:
        return path_candidate

    common = Path.home() / ".nvm/versions/node/v22.22.1/bin/mmdc"
    if common.is_file():
        return str(common)

    return None


def ensure_puppeteer_config() -> str:
    config = Path(tempfile.gettempdir()) / "mmdc-puppeteer-config.json"
    config.write_text(
        '{"args":["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage"]}\n',
        encoding="utf-8",
    )
    return str(config)


def render_mermaid_assets(root: Path, note: Path, blocks: list[str]) -> list[str]:
    if not blocks:
        return []

    mmdc = find_mmdc()
    if not mmdc:
        raise RuntimeError(
            "Mermaid diagrams found, but mmdc is not installed. "
            "Set MMDC_BIN or install @mermaid-js/mermaid-cli."
        )

    asset_dir = note.parent / "assets" / note.stem / "mermaid"
    asset_dir.mkdir(parents=True, exist_ok=True)
    config = ensure_puppeteer_config()
    rendered: list[str] = []

    for index, block in enumerate(blocks, 1):
        mmd = asset_dir / f"mermaid-{index:02d}.mmd"
        svg = asset_dir / f"mermaid-{index:02d}.svg"
        mmd.write_text(block.strip() + "\n", encoding="utf-8")

        cmd = [
            mmdc,
            "-i",
            str(mmd),
            "-o",
            str(svg),
            "-b",
            "transparent",
            "-t",
            "default",
            "-p",
            config,
        ]
        print(f"Rendering Mermaid {mmd.relative_to(root)} -> {svg.relative_to(root)}")
        subprocess.run(cmd, check=True)
        rendered.append(str(svg.relative_to(note.parent)))

    return rendered


def collect_mermaid_blocks(text: str) -> list[str]:
    blocks: list[str] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        if lines[index].startswith("```mermaid"):
            index += 1
            block: list[str] = []
            while index < len(lines) and not lines[index].startswith("```"):
                block.append(lines[index])
                index += 1
            blocks.append("\n".join(block).strip() + "\n")
        index += 1
    return blocks


def markdown_to_html(note: Path, text: str, mermaid_assets: list[str]) -> str:
    lines = text.splitlines()
    output: list[str] = []
    index = 0
    in_code = False
    code_lang = ""
    code_lines: list[str] = []
    paragraph: list[str] = []
    list_type: str | None = None
    blockquote: list[str] = []
    mermaid_index = 0

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            joined = " ".join(part.strip() for part in paragraph)
            output.append(f"<p>{inline(joined)}</p>")
            paragraph = []

    def flush_list() -> None:
        nonlocal list_type
        if list_type:
            output.append(f"</{list_type}>")
            list_type = None

    def flush_blockquote() -> None:
        nonlocal blockquote
        if blockquote:
            lines_ = blockquote
            alert = re.fullmatch(r"\[!(\w+)\]", lines_[0].strip()) if lines_ else None
            kind = alert.group(1).upper() if alert else None
            if kind in ALERT_TYPES:
                body = "".join(f"<p>{inline(line)}</p>" for line in lines_[1:])
                output.append(
                    f'<blockquote class="alert alert-{kind.lower()}">'
                    f'<p class="alert-label">{esc(kind.title())}</p>'
                    f"{body}</blockquote>"
                )
            else:
                output.append(
                    "<blockquote>"
                    + "".join(f"<p>{inline(line)}</p>" for line in lines_)
                    + "</blockquote>"
                )
            blockquote = []

    def close_blocks() -> None:
        flush_paragraph()
        flush_list()
        flush_blockquote()

    while index < len(lines):
        line = lines[index]

        if in_code:
            if line.startswith("```"):
                code = "\n".join(code_lines)
                if code_lang == "mermaid":
                    mermaid_index += 1
                    rel = mermaid_assets[mermaid_index - 1]
                    output.append(
                        f'<div class="mermaid-render"><img src="{esc(rel)}" '
                        f'alt="Mermaid diagram {mermaid_index}"></div>'
                    )
                else:
                    css_class = f' class="language-{esc(code_lang)}"' if code_lang else ""
                    highlighted = highlight_code(code, code_lang)
                    output.append(f"<pre><code{css_class}>{highlighted}</code></pre>")
                in_code = False
                code_lang = ""
                code_lines = []
            else:
                code_lines.append(line)
            index += 1
            continue

        if line.startswith("```"):
            close_blocks()
            in_code = True
            code_lang = line[3:].strip()
            code_lines = []
            index += 1
            continue

        if re.match(r"^</?[a-zA-Z]", line.strip()):
            close_blocks()
            html_lines: list[str] = []
            while index < len(lines) and lines[index].strip():
                html_lines.append(lines[index])
                index += 1
            output.append("\n".join(html_lines))
            continue

        if not line.strip():
            close_blocks()
            index += 1
            continue

        if line.strip() == "---":
            close_blocks()
            output.append("<hr>")
            index += 1
            continue

        # `:: tab Title` names the fence that follows it. In Typora and in the
        # reader those runs become clickable tabs; a printed page has no tabs,
        # so each one becomes a label above its code block and all of them stay
        # visible.
        tab_marker = re.match(r"^::\s*tab\s+(.+?)\s*$", line.strip())
        if tab_marker:
            close_blocks()
            output.append(f'<p class="tab-label">{inline(tab_marker.group(1))}</p>')
            index += 1
            continue

        if index + 1 < len(lines) and "|" in line and is_table_separator(lines[index + 1]):
            close_blocks()
            table, index = parse_table(lines, index)
            output.append(table)
            continue

        # Keep explicit Markdown fragment targets in generated previews.
        anchor = re.fullmatch(r'<a id="([A-Za-z][A-Za-z0-9_-]*)"></a>', line)
        if anchor:
            close_blocks()
            output.append(f'<a id="{anchor.group(1)}"></a>')
            index += 1
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            close_blocks()
            level = len(heading.group(1))
            output.append(f"<h{level}>{inline(heading.group(2).strip())}</h{level}>")
            index += 1
            continue

        if line.startswith(">"):
            flush_paragraph()
            flush_list()
            blockquote.append(line.lstrip(">").strip())
            index += 1
            continue

        bullet = re.match(r"^\s*[-*]\s+(.*)$", line)
        if bullet:
            flush_paragraph()
            flush_blockquote()
            if list_type != "ul":
                flush_list()
                output.append("<ul>")
                list_type = "ul"
            output.append(f"<li>{inline(bullet.group(1).strip())}</li>")
            index += 1
            continue

        numbered = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if numbered:
            flush_paragraph()
            flush_blockquote()
            if list_type != "ol":
                flush_list()
                output.append("<ol>")
                list_type = "ol"
            output.append(f"<li>{inline(numbered.group(1).strip())}</li>")
            index += 1
            continue

        if re.fullmatch(r"\s*!\[[^\]]*\]\([^)]+\)\s*", line):
            close_blocks()
            output.append(inline(line.strip()))
            index += 1
            continue

        flush_list()
        flush_blockquote()
        paragraph.append(line)
        index += 1

    close_blocks()
    return "\n".join(output)


def should_write_preview(preview: Path, has_mermaid: bool) -> bool:
    if not preview.exists():
        return True
    if has_mermaid:
        return True
    return MARKER in preview.read_text(encoding="utf-8", errors="ignore")


def build_preview(root: Path, note: Path, force: bool) -> bool:
    preview = note.with_name(note.stem + "-preview.html")
    text = note.read_text(encoding="utf-8")
    mermaid_blocks = collect_mermaid_blocks(text)
    if not force and not should_write_preview(preview, bool(mermaid_blocks)):
        print(f"Skipping handwritten preview {preview.relative_to(root)}")
        return False

    mermaid_assets = render_mermaid_assets(root, note, mermaid_blocks)
    title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), note.stem)
    body = markdown_to_html(note, text, mermaid_assets)

    preview.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{MARKER}
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
""",
        encoding="utf-8",
    )
    print(f"Generated {preview.relative_to(root)}")
    return True


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    markdown_dir = root / "markdown"
    force = os.environ.get("FORCE_PREVIEWS") == "1"

    if not markdown_dir.is_dir():
        print(f"No markdown directory found at {markdown_dir}", file=sys.stderr)
        return 0

    generated = 0
    for note in sorted(markdown_dir.rglob("*.md")):
        if "/assets/" in str(note):
            continue
        if build_preview(root, note, force):
            generated += 1

    print(f"Generated or updated {generated} preview(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

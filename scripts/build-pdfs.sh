#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$ROOT/markdown"
OUT_DIR="$ROOT/pdf"
CHROME_BIN="${CHROME_BIN:-}"

if [ -z "$CHROME_BIN" ]; then
  for candidate in \
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
    "/Applications/Chromium.app/Contents/MacOS/Chromium" \
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
  do
    if [ -x "$candidate" ]; then
      CHROME_BIN="$candidate"
      break
    fi
  done
fi

if [ -z "$CHROME_BIN" ] || [ ! -x "$CHROME_BIN" ]; then
  echo "Chrome/Chromium was not found." >&2
  echo "Set CHROME_BIN to a browser executable that supports --headless --print-to-pdf." >&2
  exit 1
fi

if [ ! -d "$SRC_DIR" ]; then
  echo "No markdown directory found at $SRC_DIR"
  exit 0
fi

echo "Generating HTML previews and Mermaid SVG assets"
python3 "$ROOT/scripts/generate-html-previews.py"

mkdir -p "$OUT_DIR"

found=0

while IFS= read -r -d '' html; do
  found=1
  rel="${html#"$SRC_DIR"/}"
  base="${rel%-preview.html}"
  out="$OUT_DIR/$base.pdf"
  url_path="${html// /%20}"

  mkdir -p "$(dirname "$out")"

  echo "Rendering $base.pdf from ${rel}"
  "$CHROME_BIN" \
    --headless \
    --disable-gpu \
    --no-first-run \
    --no-default-browser-check \
    --print-to-pdf="$out" \
    --print-to-pdf-no-header \
    "file://$url_path?print=1" >/dev/null
done < <(find "$SRC_DIR" -type f -name '*-preview.html' -print0 | sort -z)

if [ "$found" -eq 0 ]; then
  echo "No HTML preview files found under $SRC_DIR"
  echo "Expected files like: markdown/<topic>/<note>-preview.html"
fi

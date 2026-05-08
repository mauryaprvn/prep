#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$ROOT/markdown"
OUT_DIR="$ROOT/pdf"

if ! command -v pandoc >/dev/null 2>&1; then
  echo "pandoc is required to build PDFs." >&2
  echo "Install it locally with: brew install pandoc basictex" >&2
  exit 1
fi

if [ ! -d "$SRC_DIR" ]; then
  echo "No markdown directory found at $SRC_DIR"
  exit 0
fi

mkdir -p "$OUT_DIR"

found=0

while IFS= read -r -d '' md; do
  found=1
  rel="${md#"$SRC_DIR"/}"
  out="$OUT_DIR/${rel%.md}.pdf"
  note_dir="$(dirname "$md")"

  mkdir -p "$(dirname "$out")"

  echo "Building ${rel%.md}.pdf"
  pandoc "$md" \
    --from=gfm+smart \
    --pdf-engine=xelatex \
    --resource-path="$note_dir:$SRC_DIR:$ROOT" \
    -o "$out"
done < <(find "$SRC_DIR" -type f -name '*.md' ! -path '*/assets/*' -print0 | sort -z)

if [ "$found" -eq 0 ]; then
  echo "No Markdown notes found under $SRC_DIR"
fi

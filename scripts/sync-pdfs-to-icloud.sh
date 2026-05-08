#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PDF_DIR="$ROOT/pdf"
ICLOUD_PDF_DIR="${ICLOUD_PDF_DIR:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/Prep PDFs}"
BUILD_FIRST="${BUILD_FIRST:-1}"
PULL_FIRST="${PULL_FIRST:-0}"

cd "$ROOT"

if [ "$PULL_FIRST" = "1" ] && [ -d "$ROOT/.git" ]; then
  git pull --ff-only
fi

if [ "$BUILD_FIRST" = "1" ]; then
  "$ROOT/scripts/build-pdfs.sh"
fi

mkdir -p "$ICLOUD_PDF_DIR"
rsync -a --delete "$PDF_DIR/" "$ICLOUD_PDF_DIR/"

echo "Synced PDFs to $ICLOUD_PDF_DIR"

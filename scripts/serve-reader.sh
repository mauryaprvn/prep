#!/usr/bin/env bash
# Serve the repo so the reader can fetch markdown/ and its assets directly.
# The reader must be served from the repo root, not from reader/, because notes
# reference their assets with paths relative to markdown/.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${1:-8787}"

if [ ! -f "$ROOT/reader/data/index.json" ]; then
  echo "Building the index first..."
  python3 "$ROOT/scripts/build-reader.py"
fi

URL="http://localhost:$PORT/reader/"
echo "Prep Reader → $URL"
echo "Ctrl-C to stop."

if command -v open >/dev/null 2>&1; then
  ( sleep 1; open "$URL" ) &
fi

cd "$ROOT"
exec python3 -m http.server "$PORT" --bind 127.0.0.1

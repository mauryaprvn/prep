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
# Cache-Control: no-cache makes the browser revalidate every file, so an edited
# app.js or note shows on a normal reload. Unchanged files still come back as 304.
exec python3 -c '
import http.server, sys
class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
' "$PORT"

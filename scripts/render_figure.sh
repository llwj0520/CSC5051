#!/usr/bin/env bash
# Render the overview figure assets/tvr_overview.svg (the source; edit that file) to
#   assets/tvr_overview.png  2x raster for the README
#   assets/tvr_overview.pdf  vector, for the LaTeX report and the poster
# Needs Chrome or Chromium (set CHROME=/path/to/chrome if it is not found).
set -euo pipefail
cd "$(dirname "$0")/.."

CHROME=${CHROME:-$(command -v chromium || command -v google-chrome || command -v chromium-browser || true)}
MAC_CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
[ -z "$CHROME" ] && [ -x "$MAC_CHROME" ] && CHROME=$MAC_CHROME
[ -z "$CHROME" ] && { echo "Chrome/Chromium not found; set CHROME=..." >&2; exit 1; }

SVG="$PWD/assets/tvr_overview.svg"
W=1200 H=560
FLAGS=(--headless --disable-gpu --hide-scrollbars --no-sandbox)

"$CHROME" "${FLAGS[@]}" --force-device-scale-factor=2 --window-size=$W,$H \
  --screenshot="$PWD/assets/tvr_overview.png" "file://$SVG" 2>/dev/null

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
printf '<!doctype html><meta charset="utf-8"><style>@page{size:%spx %spx;margin:0}html,body{margin:0}img{display:block}</style><img src="file://%s">' \
  "$W" "$H" "$SVG" > "$TMP/page.html"
"$CHROME" "${FLAGS[@]}" --no-pdf-header-footer --print-to-pdf="$PWD/assets/tvr_overview.pdf" "file://$TMP/page.html" 2>/dev/null

echo "wrote assets/tvr_overview.png and assets/tvr_overview.pdf"

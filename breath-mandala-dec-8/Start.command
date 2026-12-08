#!/bin/bash
# Double-click on the Mac: serves this folder on localhost and opens the game in Chrome.
# Close this Terminal window to stop it.
cd "$(dirname "$0")"
PORT=8642
URL="http://localhost:$PORT/index.html"
if command -v python3 >/dev/null 2>&1; then
  python3 -m http.server "$PORT" --bind 127.0.0.1 >/dev/null 2>&1 &
  SERVER=$!
  trap 'kill $SERVER 2>/dev/null' EXIT
  sleep 1
  open -a "Google Chrome" "$URL" || open "$URL"
  echo "Breath Mandala running at $URL  (close this window to stop)"
  wait $SERVER
else
  open -a "Google Chrome" "index.html" || open "index.html"
fi

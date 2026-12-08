#!/bin/bash
# Double-click on a Mac (or run in Terminal): update KAFE from GitHub, then start it and open it in the browser.
#
# Always-on and anywhere (docs/INFRASTRUCTURE.md): run once with --always-on. KAFE then runs in the background (no window),
# starts when you sign in, keeps the Mac awake while plugged in, and, with Tailscale installed, is reachable at
# https://<this-mac>.<tailnet>.ts.net:10000 from any device signed in to your Tailscale. --no-always-on turns it off again.
# With always-on, running this file updates KAFE (stop, update, start) and then the window can be closed.
# Updates come from the main branch, the same one Check for updates in the browser uses.
cd "$(dirname "$0")" || exit 1
DATA="${KAFE_DATA:-$HOME/KAFE-data}"
PORT=8780
[ "$1" = "--no-always-on" ] && python3 kafe_service.py uninstall
ALWAYS_ON=0
[ -f "$HOME/Library/LaunchAgents/com.kafe.server.plist" ] && ALWAYS_ON=1
[ "$1" = "--always-on" ] && ALWAYS_ON=1
[ "$ALWAYS_ON" = "1" ] && python3 kafe_service.py stop && sleep 1   # stop before updating, start the new code after
echo "Getting the latest KAFE from GitHub..."
if [ "$(git rev-parse --abbrev-ref HEAD 2>/dev/null)" != "main" ] && git fetch -q origin main 2>/dev/null; then
  git checkout -q main 2>/dev/null || git checkout -q -b main --track origin/main || echo "Could not switch to the main branch."
fi
git pull --ff-only origin main || echo "Could not update; starting the copy you have."
if lsof -nP -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Something is already running on port $PORT (a KAFE window from before?). Close it, then run this again."
  exit 1
fi
NAME=$(scutil --get LocalHostName 2>/dev/null)
if [ "$ALWAYS_ON" = "1" ]; then
  if [ "$1" = "--always-on" ]; then python3 kafe_service.py install || exit 1; else python3 kafe_service.py start || exit 1; fi
  # Tailscale: try on --always-on, or once a day until it is set up (it can wait on an approval in the browser)
  TRIED="$DATA/tailscale-tried"
  if [ "$1" = "--always-on" ] || { [ ! -f "$DATA/tailscale-name" ] && [ "$(cat "$TRIED" 2>/dev/null)" != "$(date +%F)" ]; }; then
    mkdir -p "$DATA"; date +%F > "$TRIED"
    python3 kafe_service.py tailscale || echo "(Tailscale is not set up yet: see the message above or docs/INFRASTRUCTURE.md. KAFE still runs on this Mac.)"
  fi
  sleep 2
  open "http://localhost:$PORT/"
  echo ""
  echo "=================================================="
  echo "  On this Mac:   http://localhost:$PORT/"
  [ -f "$DATA/tailscale-name" ] && echo "  Anywhere:      https://$(cat "$DATA/tailscale-name"):10000/   (devices with Tailscale on)"
  [ -n "$NAME" ] && echo "  Same Wi-Fi:    http://$NAME.local:$PORT/"
  echo "=================================================="
  echo "KAFE is running in the background. You can close this window."
  exit 0
fi
( sleep 1.5; open "http://localhost:$PORT/" ) &
echo "Starting KAFE. Leave this window open; close it (or press Control-C) to stop it."
echo "To keep it always on and reach it from anywhere with Tailscale:  ./KAFE.command --always-on"
exec python3 app/server.py --port "$PORT"

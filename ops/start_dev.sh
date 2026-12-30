#!/bin/zsh
# Start the dev server the way launchd starts production.
#
# Do not wrap this in `nohup` or `env`. Both live in /usr/bin, System Integrity
# Protection strips every DYLD_* variable when macOS execs a protected binary,
# and DYLD_LIBRARY_PATH never reaches python. Both interpreters here need it:
# Homebrew's python@3.11 and python@3.10 each ship a pyexpat built against
# Homebrew's expat 2.8.4 but linked to /usr/lib/libexpat.1.dylib, which on this
# macOS is older and lacks _XML_SetAllocTrackerActivationThreshold. Without the
# variable the main venv cannot parse XML and the TC-SRF generator subprocess
# dies on import -- which surfaces as a batch of zero candidates, several turns
# away from the cause. The launchd plist sets it in EnvironmentVariables and
# execs python directly, so production never had the problem.
#
# `trap '' HUP` keeps the server alive after this shell exits; SIG_IGN survives
# exec, which is what nohup would otherwise be here for.
set -e
cd "${0:A:h}/.."
source ops/env.sh
export AMPILOT_AUTH_MODE=${AMPILOT_AUTH_MODE:-local}
# One port per worktree, because two of them share this script. The port was written in
# four places here, including a pkill, so a second worktree starting its own server killed
# the first worktree's -- two sessions working in parallel would have taken turns shutting
# each other down without either knowing why. Set AMPILOT_DEV_PORT in the worktree
# (ops/env.sh is sourced above and is the place for it); 8767 stays the default so the
# existing worktree needs no change.
# Per-worktree settings, if this worktree has any: the cd above puts us at the repo root, so
# this path is unambiguous. Not in version control, so one worktree can take another port
# without every other worktree carrying the diff.
[[ -f ops/env.local.sh ]] && source ops/env.local.sh
PORT=${AMPILOT_DEV_PORT:-8767}
LOG=${AMPILOT_DEV_LOG:-/tmp/ampilot-dev-$PORT.log}
# Stop whatever is already serving $PORT first. Starting a second one leaves the old
# process alive while a child holds the socket, and that child serves the code its parent
# imported -- so a restart appears to succeed and the server keeps running the previous
# revision. Two verification rounds were spent on stale code before this was noticed.
existing=$(pgrep -f "uvicorn backend.server:app.*--port $PORT" || true)
if [[ -n "$existing" ]]; then
  echo "stopping existing dev server: $(echo $existing | tr '\n' ' ')"
  kill $existing 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.5
    pgrep -f "uvicorn backend.server:app.*--port $PORT" >/dev/null || break
  done
  pkill -9 -f "uvicorn backend.server:app.*--port $PORT" 2>/dev/null || true
  sleep 0.5
fi
# Not --reload. It was tried here and hangs: this app holds long-lived SSE connections, and
# uvicorn's reloader waits for them to close, so the first edit leaves the server stuck on
# "Waiting for connections" and unreachable. The staleness it was meant to prevent -- a fix
# committed, the server not restarted, the next test silently running the previous revision,
# which has happened three times -- is caught instead by /api/health reporting the revision
# actually serving, so one call answers "is this fix even running".
trap '' HUP
.venv/bin/python -m uvicorn backend.server:app --host 127.0.0.1 --port "$PORT" --no-access-log \
  >> "$LOG" 2>&1 &
started=$!
sleep 2
if ! kill -0 "$started" 2>/dev/null; then
  echo "dev server failed to start · see $LOG" >&2
  exit 1
fi
echo "dev server pid $started · port $PORT · log $LOG · revision $(git rev-parse --short HEAD)"
echo "/api/health reports the revision actually serving · restart after every commit you intend to test"

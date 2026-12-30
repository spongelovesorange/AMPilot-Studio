#!/bin/bash
# Start AMPilot's backend and local embedding service from a Terminal session.
#
# Normally launchd runs these (ops/org.ampilot.*.plist). A launchd agent that
# touches ~/Documents needs macOS file-access consent, and while that consent is
# pending every such agent blocks in open() before it prints anything -- the job
# shows as "running" while nothing listens. Until the consent is granted, start
# them from a Terminal instead: a process started there inherits Terminal's own
# file access and runs normally.
#
# Idempotent: anything already listening is left alone.
#
#   bash ops/start_services.sh
set -u
cd "$(dirname "$0")/.."
ROOT="$PWD"
LOGS="$HOME/Library/Logs/AMPilot"
mkdir -p "$LOGS"

listening() { /usr/sbin/lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

if listening 8770; then
  echo "embedding service : already listening on 8770"
else
  echo "embedding service : starting"
  nohup "$ROOT/.venv-generator/bin/python" "$ROOT/ops/local_embedding_server.py" \
    >>"$LOGS/embed.stdout.log" 2>&1 </dev/null & disown
fi

if listening 8765; then
  echo "backend           : already listening on 8765"
else
  echo "backend           : starting"
  env AEGIS_RUNTIME_ROOT="$ROOT/.amp_runtime" \
      AMPILOT_AGENT_ENGINE=compatible \
      AMPILOT_AUTH_MODE=guest \
      AMPILOT_DAILY_MODEL_REQUESTS=100000000 \
      AMPILOT_DAILY_TURNS=0 \
      AMPILOT_EMBEDDING_BASE_URL=http://127.0.0.1:8770/v1 \
      DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib \
      PATH=/opt/homebrew/bin:/usr/bin:/bin \
      PYTHONUNBUFFERED=1 \
    nohup "$ROOT/.venv/bin/python" -m uvicorn backend.server:app \
      --host 127.0.0.1 --port 8765 --no-access-log --timeout-graceful-shutdown 5 \
      >>"$LOGS/app.stderr.log" 2>&1 </dev/null & disown
fi

for _ in $(seq 1 20); do
  sleep 2
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8765/api/health 2>/dev/null)
  [ "$code" = "200" ] && break
done
echo "backend health    : ${code:-no response}"
echo "public site       : $(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "${AMPILOT_PUBLIC_URL:-https://ampilotlab.com/}" 2>/dev/null)"

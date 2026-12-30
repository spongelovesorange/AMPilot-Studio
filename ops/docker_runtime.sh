#!/usr/bin/env bash
# Run from the checkout; use the same COMPOSE_PROJECT_NAME as the application.
set -euo pipefail
operation=${1:?Usage: bash ops/docker_runtime.sh backup|restore /absolute/archive.tar.gz}
archive=${2:?Provide an absolute archive path}
case "$operation" in backup|restore) ;; *) exit 2;; esac
case "$archive" in /*) ;; *) echo 'Use an absolute archive path' >&2; exit 2;; esac
if [ -n "$(docker compose ps --status running -q ampilot)" ]; then
  echo 'Stop the service with docker compose stop first.' >&2; exit 1
fi
# Restore is refused by the Python utility unless the target volume is empty.
docker compose run --rm --no-deps -T \
  -v "$(dirname "$archive"):/backup" \
  ampilot python tools/runtime_archive.py "$operation" \
  --root /app/.amp_runtime --archive "/backup/$(basename "$archive")"

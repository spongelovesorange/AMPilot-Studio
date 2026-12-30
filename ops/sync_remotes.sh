#!/bin/bash
# Push this project to both of its homes, each getting what belongs there.
#
#   ops/sync_remotes.sh            # both
#   ops/sync_remotes.sh igem       # the public one only
#   ops/sync_remotes.sh github     # the private mirror only
#
# Two remotes, two different trees, on purpose:
#
#   igem   gitlab.igem.org, PUBLIC, judged. Gets `main` only: source code, tests and the
#          documentation a clone needs to run the software.
#   origin github.com, private mirror. Gets `main` and the retained branches, so nothing
#          depends on one machine's disk to survive.
#
# The guard below is the point of this script: only `main` is ever pushed to the public
# remote, and no amount of care at the command line is a substitute for refusing the rest
# here.
set -euo pipefail

cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WHICH="${1:-both}"
DEV_BRANCH="$(git rev-parse --abbrev-ref HEAD)"

if [ -n "$(git status --porcelain)" ]; then
  echo "工作区有未提交的改动，先提交或 stash。" >&2
  git status --short >&2
  exit 1
fi

# The project's own interpreter, not whichever one is first on PATH. A run with miniconda
# ahead of the venv got "No module named pytest" and refused to push -- which is the safe
# direction, but the next interpreter along could have run and tested the wrong environment.
# DYLD_LIBRARY_PATH is here for the same reason it is in ops/start_dev.sh: without it this
# venv cannot parse XML.
PY="$(pwd)/.venv/bin/python"
[ -x "$PY" ] || PY=python
export DYLD_LIBRARY_PATH="${DYLD_LIBRARY_PATH:-/opt/homebrew/opt/expat/lib}"

for suite in \
  "AEGIS_RUNTIME_ROOT=.amp_runtime_test \"$PY\" -m pytest tests packages/amp-select/tests -q" \
  "npm test" "npm run typecheck"; do
  echo "== $suite"
  eval "$suite" >/dev/null || { echo "测试没过，不推。" >&2; exit 1; }
done

if [ "$WHICH" = "both" ] || [ "$WHICH" = "igem" ]; then
  echo "== igem  <-  $DEV_BRANCH:main   (公开，只有源码)"
  git push igem "$DEV_BRANCH:main"
fi

if [ "$WHICH" = "both" ] || [ "$WHICH" = "github" ]; then
  echo "== origin  <-  $DEV_BRANCH:main"
  git push origin "$DEV_BRANCH:main"
  echo "== origin  <-  archive:archive   (全量，私有)"
  git branch -f archive-sync archive >/dev/null 2>&1 || true
  git push origin archive:archive
fi

echo "完成。archive 分支只在 origin，从不去 igem。"

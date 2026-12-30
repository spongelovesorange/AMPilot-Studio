#!/bin/bash
# Install the login services for this deployment.
#
# The plists under ops/launchd/ are templates: launchd needs absolute paths, and a
# repository cannot know where it was cloned to. This substitutes the two it needs and
# copies the result into ~/Library/LaunchAgents.
#
#   ops/install_launchd.sh            # app, tunnel, log rotation, embedder
#   ops/install_launchd.sh app        # just one of them
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
mkdir -p "$AGENTS" "$HOME/Library/Logs/AMPilot"

for template in "$ROOT"/ops/launchd/org.ampilot.*.plist.template; do
  label="$(basename "$template" .plist.template)"
  if [ "$#" -gt 0 ] && [ "org.ampilot.$1" != "$label" ]; then continue; fi
  sed -e "s|__AMPILOT_ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" "$template" > "$AGENTS/$label.plist"
  echo "wrote $AGENTS/$label.plist"
  echo "  launchctl bootstrap gui/$(id -u) $AGENTS/$label.plist"
done

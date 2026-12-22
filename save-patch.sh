#!/bin/bash
# Save your changes in vendor/pokered to patches/coop.patch, which is what this repo tracks.
set -euo pipefail
cd "$(dirname "$0")"
git -C vendor/pokered add -AN .
git -C vendor/pokered diff --binary HEAD >build/coop.patch.new
[ -s build/coop.patch.new ] || { echo "No changes found in vendor/pokered; patch left alone." >&2; exit 1; }
mv build/coop.patch.new patches/coop.patch
git -C vendor/pokered diff --stat HEAD | tail -1

#!/bin/bash
# Open one linked Game Boy window per player.
# Usage: ./play.sh [--color] [--fresh]
set -euo pipefail
cd "$(dirname "$0")"
boot=dmg
for arg in "$@"; do
    case $arg in
        --color) boot=cgb ;;
        --fresh) rm -f build/player1.sav build/player2.sav ;;
        *) echo "Usage: ./play.sh [--color] [--fresh]"; exit 1 ;;
    esac
done
if [ -f vendor/sameboy/build/lib/libsameboy.a ]; then ./build.sh; else ./setup.sh; fi
exec build/play build/coop.gb "vendor/sameboy/build/bin/BootROMs/${boot}_boot.bin" build/player1.sav build/player2.sav

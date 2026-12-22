#!/bin/bash
# Build the game (build/coop.gb) and the two-window player (build/play).
set -euo pipefail
cd "$(dirname "$0")"
[ -d vendor/pokered ] && [ -x vendor/rgbds/rgbasm ] || { echo "Run ./setup.sh first." >&2; exit 1; }
mkdir -p build
make -C vendor/pokered -j8 RGBDS="$PWD/vendor/rgbds/" red >build/rom.log 2>&1 || { tail -20 build/rom.log; exit 1; }
cp vendor/pokered/pokered.gbc build/coop.gb
if [ player/play.c -nt build/play ]; then
    # shellcheck disable=SC2046
    clang -O2 -Wall -Wno-nullability-completeness -std=gnu11 -Ivendor/sameboy/Core player/play.c \
        vendor/sameboy/build/lib/libsameboy.a $(sdl2-config --cflags --libs) -o build/play
fi
echo "Built build/coop.gb and build/play"

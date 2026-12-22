#!/bin/bash
# Install everything needed to build, play and test. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")"

RGBDS_VERSION=1.0.4
RGBDS_SHA256=62d1669bbe3b2bf2cfc2e72076d3c8c00fc023a9cc15d458f0c723bd9d0312c4
POKERED_COMMIT=1982c0c7c5fee5ce28c6e3406cca1f4dc6b2b9c7
SAMEBOY_COMMIT=ea667ad79aa28409f034b1fd6da7304e1844750d

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

# fetch <folder> <repository> <commit>
fetch() {
    git init -q "$1"
    git -C "$1" remote add origin "$2" 2>/dev/null || true
    git -C "$1" fetch -q --depth 1 origin "$3"
    git -C "$1" checkout -q "$3"
}

[ "$(uname)" = Darwin ] || die "this script only supports macOS for now"
xcode-select -p >/dev/null 2>&1 || die "run 'xcode-select --install', then run this again"
command -v brew >/dev/null || die "install Homebrew from https://brew.sh, then run this again"
command -v python3 >/dev/null || die "python3 is missing: brew install python"
mkdir -p vendor build

say "SDL2 (windows, keyboard and sound)"
command -v sdl2-config >/dev/null || brew install sdl2
sdl2-config --version

say "RGBDS $RGBDS_VERSION (Game Boy assembler)"
if ! vendor/rgbds/rgbasm --version 2>/dev/null | grep -q "v$RGBDS_VERSION"; then
    curl -fsSL -o build/rgbds.zip "https://github.com/gbdev/rgbds/releases/download/v$RGBDS_VERSION/rgbds-macos.zip"
    echo "$RGBDS_SHA256  build/rgbds.zip" | shasum -a 256 -c -
    rm -rf vendor/rgbds && mkdir vendor/rgbds
    unzip -q build/rgbds.zip -d vendor/rgbds
    chmod +x vendor/rgbds/rgb{asm,link,fix,gfx}
fi
vendor/rgbds/rgbasm --version

say "pokered (Pokemon Red disassembly) with the co-op patch"
if [ -d vendor/pokered ]; then
    echo "vendor/pokered already exists; leaving your copy alone"
else
    rm -rf vendor/pokered.tmp
    fetch vendor/pokered.tmp https://github.com/pret/pokered.git "$POKERED_COMMIT"
    git -C vendor/pokered.tmp apply --whitespace=nowarn "$PWD/patches/coop.patch"
    mv vendor/pokered.tmp vendor/pokered
fi

say "SameBoy (emulator core)"
if [ ! -f vendor/sameboy/build/lib/libsameboy.a ]; then
    [ "$(git -C vendor/sameboy rev-parse HEAD 2>/dev/null)" = "$SAMEBOY_COMMIT" ] ||
        fetch vendor/sameboy https://github.com/LIJI32/SameBoy.git "$SAMEBOY_COMMIT"
    PATH="$PWD/vendor/rgbds:$PATH" make -C vendor/sameboy CONF=release bootroms build/lib/libsameboy.a >build/sameboy.log 2>&1 ||
        die "SameBoy did not build; see build/sameboy.log"
fi
ls vendor/sameboy/build/lib/libsameboy.a

./build.sh
say "Done. Play with ./play.sh"

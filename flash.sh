#!/bin/bash
# Build the game and put it on a flash cart, using a GBxCart RW.
# Usage: ./flash.sh [--check]
# --check only compares the cart with the game, and never writes.
set -euo pipefail
cd "$(dirname "$0")"

FLASHGBX_COMMIT=c82c65a2ca65cfd0e0bfc6dc2f3e99c46eb8ebaa
OFF_SECONDS=5 # an LSDJ cart shows an empty page if its power comes back too soon
rom=$PWD/build/coop.gb app=$PWD/vendor/flashgbx log=$PWD/build/flash.log read=$PWD/build/cart.gb

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
flashgbx() {
    sleep "$OFF_SECONDS"
    (cd "$app" && ../flashgbx-env/bin/python run.py --cli --cfgdir subdir --mode dmg --ignore-bad-header "$@" </dev/null)
}
matches() {
    rm -f "$read"
    flashgbx --action backup-rom --dmg-mbc 0x1B --dmg-romsize 1mb "$read" >"$log" 2>&1 || true
    cmp -s "$rom" "$read"
}

check=''
case "${1:-}" in
    '') ;;
    --check) check=1 ;;
    *) sed -n '3,4s/^# //p' "$0"; exit 1 ;;
esac

if [ "$(git -C "$app" rev-parse HEAD 2>/dev/null)" != "$FLASHGBX_COMMIT" ]; then
    echo "Downloading FlashGBX..."
    git init -q "$app"
    git -C "$app" fetch -q --depth 1 https://github.com/lesserkuma/FlashGBX.git "$FLASHGBX_COMMIT"
    git -C "$app" checkout -q "$FLASHGBX_COMMIT"
fi
if [ ! -f vendor/flashgbx-env/ready ]; then
    python3 -m venv vendor/flashgbx-env
    vendor/flashgbx-env/bin/pip -q --disable-pip-version-check install pyserial==3.5 reedsolo==1.7.0 pillow requests python-dateutil packaging
    touch vendor/flashgbx-env/ready
fi
mkdir -p "$app/FlashGBX/config"
cp flash/fc_*.txt "$app/FlashGBX/config/"
./build.sh

flashgbx --action info >"$log" 2>&1 || true
grep -q '^Connected to' "$log" || die "no GBxCart RW found. Plug it in, and close other programs that use it."
title=$(sed -n 's/^ROM Title: *//p' "$log")
grep -q 'Boot Logo: *OK' "$log" || title="nothing readable (an empty cart, or dirty contacts)"
echo "On the cart now: $title"

if [ "$check" ]; then
    matches || die "the cart does not hold this version of the game."
    echo "The cart holds exactly this version of the game."
    exit
fi
if [ "$title" != "POKEMON RED" ]; then
    read -r -p "Erase it and write the game? Its save memory is overwritten once you save in the game. [y/N] " answer
    [[ $answer = [yY]* ]] || die "cancelled; nothing was written."
fi

echo "Writing. Don't touch the cart..."
flashgbx --action flash-rom --flashcart-type autodetect --compare-sectors "$rom" >"$log" 2>&1 || true
if ! grep -q 'written and verified successfully' "$log"; then
    tr '\r' '\n' <"$log" | grep -v ETA | tail -8
    die "the cart was not written properly. Clean its contacts, reseat it and try again."
fi
echo "Written. Checking it once more after a power-off..."
matches || die "the cart reads back wrong. Clean its contacts, reseat it and try again."
echo "Done: every byte matches. You can take the cart out."

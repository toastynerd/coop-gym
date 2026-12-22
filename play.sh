#!/bin/bash
# Open one linked Game Boy window per player.
# Usage: ./play.sh [--color] [--fresh]
#        ./play.sh [--color] --gyms|--area2|--area3 [STARTER1 STARTER2]
# --gyms starts outside the first gyms with a starter each (charmander and squirtle by default).
# --area2 and --area3 start in the second and third area, with a few more Pokémon.
# They always start from the same point, and leave the normal saves alone.
set -euo pipefail
cd "$(dirname "$0")"
usage() { sed -n '3,7s/^# //p' "$0"; exit 1; }
boot=dmg gyms='' fresh='' starters=()
for arg in "$@"; do
    case $arg in
        --color) boot=cgb ;;
        --fresh) fresh=1 ;;
        --gyms|--area2|--area3) gyms=${arg#--} ;;
        charmander|squirtle|bulbasaur) starters+=("$arg") ;;
        *) usage ;;
    esac
done
[ ${#starters[@]} = 0 ] || { [ "$gyms" ] && [ ${#starters[@]} = 2 ] && [ "${starters[0]}" != "${starters[1]}" ]; } || usage
[ -z "$fresh" ] || rm -f build/player1.sav build/player2.sav
if [ -f vendor/sameboy/build/lib/libsameboy.a ]; then ./build.sh; else ./setup.sh; fi
run=(build/play build/coop.gb "vendor/sameboy/build/bin/BootROMs/${boot}_boot.bin")
[ "$gyms" ] || exec "${run[@]}" build/player1.sav build/player2.sav

# A snapshot only fits the exact ROM it was made with, so make new ones after every change.
[ ${#starters[@]} = 2 ] || starters=(charmander squirtle)
dir=build/snapshots
name="$dir/$gyms-$boot-${starters[0]}-${starters[1]}-$(shasum build/coop.gb | cut -c1-12)"
if [ ! -f "$name-2.state" ]; then
    echo "Playing up to the gyms..."
    mkdir -p "$dir"
    rm -f "$dir/$gyms-$boot-${starters[0]}-${starters[1]}"-*.state
    python3 linktest/snapshot.py "$gyms" "$boot" "${starters[@]}" "$name-1.state" "$name-2.state"
fi
exec "${run[@]}" "$dir/player1.sav" "$dir/player2.sav" -1 "$name-1.state" "$name-2.state"

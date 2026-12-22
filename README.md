# Co-op Gym

A prototype co-op game for two **original Game Boys** joined by a normal link cable, built on the Pokémon Red engine.

Each player has their own copy of a small gym. Beating a trainer opens a door in your **partner's** game, not yours, so the only way through is to help each other. The link runs in the background while you walk, battle and use menus. If the cable comes out, keep playing: progress catches up when it's plugged back in.

## Play on a Mac

```
./setup.sh   # once: installs and builds everything
./play.sh    # opens a linked window for each player
```

Click a window to control that player.

| Key | Action |
|---|---|
| Arrow keys | Move |
| X / Z | A / B |
| Return / Backspace | Start / Select |
| Tab | Switch to the other player |
| C | Unplug or replug the link cable |
| Space (hold) | Fast-forward |

Choose **NEW GAME** in both windows. Use Start → SAVE in the game to save; closing the windows without it loses progress.

- `./play.sh --fresh` deletes both players' saves first.
- `./play.sh --color` emulates a Game Boy Color.

`setup.sh` needs macOS, the Xcode command line tools and [Homebrew](https://brew.sh).

## Play on real Game Boys

Put `build/coop.gb` on two flash cartridges and connect the Game Boys with a link cable. **This is untested so far.**

## Change the game

The game code is [pokered](https://github.com/pret/pokered) plus `patches/coop.patch`. Setup puts a patched copy in `vendor/pokered`, which git ignores.

1. Edit files in `vendor/pokered`.
2. Run `./play.sh`, which rebuilds first.
3. Run `./save-patch.sh` to update the patch, then commit it.

`setup.sh` never overwrites an existing `vendor/pokered`. To pick up a newer patch, save your own changes, delete that folder and run setup again.

| Where | What |
|---|---|
| `vendor/pokered/engine/coop/coop_link.asm` | The link protocol |
| `vendor/pokered/scripts/RedsHouse2F.asm` | The gym: starter, doors and dialogue (it replaces Red's bedroom) |
| `vendor/pokered/data/maps/objects/RedsHouse2F.asm` | Where the characters stand |
| `player/play.c` | The two-window player |
| `linktest/` | Automated tests |
| `docs/feasibility.md` | The original research, about a Raspberry Pi server design |

## How the link works

Each Game Boy continuously repeats its complete progress in a 5-byte packet, one byte per frame. Nothing is acknowledged or resent: a lost byte is simply replaced by the next packet. The two units take random turns offering to run the clock until one leads and the other follows.

## Test

```
python3 linktest/test_link.py            # everything, about 20 seconds
python3 linktest/test_link.py blackout   # one test
```

The tests run two emulated Game Boys with scripted players. They cover full playthroughs, unplugging mid-battle, flickering cables, lost interrupts, losing a battle and power cycling.

## Prototype limits

- Both players get a level 15 Charmander.
- You can't see your partner on screen.
- The Cable Club (normal trading and battling) is disabled.

## Legal

This is an unofficial fan project, not affiliated with Nintendo, Game Freak or The Pokémon Company. This repository contains no ROMs. Please don't share built ROMs.

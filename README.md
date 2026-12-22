# Co-op Gym

A prototype co-op game for two **original Game Boys** joined by a normal link cable, built on the Pokémon Red engine.

1. **Lobby.** You start here for a new game or a continue. The door opens once your partner is connected and in the game.
2. **Starter room.** Choose Charmander, Squirtle or Bulbasaur. You can't both have the same one.
3. **Field.** Leave the building once you have a starter. There's nothing else out here yet.

In the building and the field you see your partner walking around. You can walk through each other, so nobody can block a door.

The link runs in the background while you walk, battle and use menus. If the cable comes out, keep playing: it reconnects by itself when plugged back in.

There is also a **gym**, which nothing leads to at the moment. Each player has their own copy, and beating a trainer opens a door in your **partner's** game, not yours, so the only way through is to help each other.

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
| Cmd+U | Unplug or replug the link cable (the windows get a red border while unplugged) |
| Space (hold) | Fast-forward |

Choose **NEW GAME** in both windows and pick a name. Use Start → SAVE in the game to save; closing the windows without it loses progress.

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
| `vendor/pokered/scripts/RedsHouse2F.asm` | The starter building: lobby, starters and doors (it replaces Red's bedroom) |
| `vendor/pokered/scripts/PalletTown.asm` | The field (it replaces Pallet Town) |
| `vendor/pokered/scripts/RedsHouse1F.asm` | The unused gym (it replaces the ground floor of Red's house). To use it, point a warp at `REDS_HOUSE_1F, 1` |
| `vendor/pokered/data/maps/objects/` | Warps, signs and where the characters stand, in files of the same names |
| `vendor/pokered/engine/coop/partner_sprite.asm` | Showing the partner |
| `player/play.c` | The two-window player |
| `linktest/` | Automated tests |
| `docs/feasibility.md` | The original research, about a Raspberry Pi server design |

## How the link works

Each Game Boy continuously repeats its complete progress and position in an 8-byte packet, one byte per frame. Nothing is acknowledged or resent: a lost byte is simply replaced by the next packet. The two units take random turns offering to run the clock until one leads and the other follows.

Choosing a starter is the one thing that needs agreement. A Game Boy announces its claim, then waits until its partner's packets confirm having seen it. If both claim the same one at once, the unit running the clock wins.

## Test

```
python3 linktest/test_link.py            # everything, under a minute
python3 linktest/test_link.py blackout   # one test
```

The tests run two emulated Game Boys with scripted players. They cover the lobby, starters and field, full playthroughs of the gym, unplugging mid-battle, flickering cables, lost interrupts, losing a battle, power cycling, and both players grabbing the same starter at once.

## Prototype limits

- If two saves that weren't made together own the same starter, the lobby door stays shut until one player starts a new game.
- Your partner freezes on your screen while you have a menu or text box open, then catches up.
- Everyone sees themselves as Red and their partner as Blue.
- The Cable Club (normal trading and battling) is disabled.

## Legal

This is an unofficial fan project, not affiliated with Nintendo, Game Freak or The Pokémon Company. This repository contains no ROMs. Please don't share built ROMs.

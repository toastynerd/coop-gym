# Co-op Gym

A prototype co-op game for two **original Game Boys** joined by a normal link cable, built on the Pokémon Red engine.

1. **Lobby.** You start here for a new game or a continue. The door opens once your partner is connected and in the game.
2. **Starter room.** Choose Charmander, Squirtle or Bulbasaur. You can't both have the same one.
3. **First area.** Three gyms: Grass, Fire and Water. Each has an apprentice, and a leader behind a locked door.
4. **Pokémon Center.** A guard lets you in once the two of you have beaten two different leaders. Only here can you heal and trade. Its right-hand door leads on.
5. **Second area.** Five gyms and some tall grass. Beat any three leaders between you to open the hall in the middle.
6. **Third area.** A boss rush. The two of you take turns, and items you win go to your partner. You finish once both of you have beaten the last boss.

A clock at the top of the screen, shared by both players, starts with the first starter and stops at the finish.

### How the gyms work

Each player has their own copy of every gym. Beating an apprentice opens that gym's leader door in your **partner's** game, not yours. A leader gives you a Pokémon of the gym's type, which you need for the apprentice who is holding up your partner.

For example, with Charmander (strong against Grass) and Squirtle (strong against Fire):

1. Charmander beats the Fire apprentice. Blaine's door opens for Squirtle.
2. Squirtle beats Blaine and gets Vulpix.
3. Vulpix beats the Grass apprentice, who Squirtle can't manage alone. Erika's door opens for Charmander.
4. Charmander beats Erika. That makes two gyms, and the Pokémon Center opens for both.

Every pair of starters works out like this. If you lose, you return to the starter building with your party healed, and can try again.

You see your partner walking around. You can walk through each other, so nobody can block a door. The link runs in the background while you walk, battle and use menus. If the cable comes out, keep playing: it reconnects by itself when plugged back in.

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
- `./play.sh --gyms` skips the menus and starts both players outside the first gyms, linked, as Charmander and Squirtle. Name two others to change that: `./play.sh --gyms bulbasaur squirtle`. It always starts from the same point and leaves your normal saves alone.
- `./play.sh --area2` does the same in the second area, and `./play.sh --area3` at the boss rush.

`setup.sh` needs macOS, the Xcode command line tools and [Homebrew](https://brew.sh).

## Play on real Game Boys

You need two flash cartridges with at least 1 MB of ROM and 32 KB of save memory, and a link cable. With a [GBxCart RW](https://shop.insidegadgets.com) plugged in, for each cart:

```
./flash.sh           # builds the game, writes it and checks every byte
./flash.sh --check   # only compares the cart with the game
```

It uses [FlashGBX](https://github.com/lesserkuma/FlashGBX), which it downloads on the first run. If the cart holds something else, it asks before erasing. The link has worked between two real Game Boys.

If an LSDJ cart shows a black box instead of the Nintendo logo, switch off and wait 10 seconds before switching on again. `flash/` holds the FlashGBX profile for that cart.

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
| `vendor/pokered/engine/coop/gym_scripts.asm` | How the gyms work, and their rewards |
| `vendor/pokered/engine/coop/map_scripts.asm` | Shared by all maps: progress, news about the partner, doors, the two-gym rule |
| `vendor/pokered/scripts/` | `PalletTown` is the first area, `RedsHouse1F` the Grass gym, `BluesHouse` Fire, `OaksLab` Water, `ViridianPokecenter` the Center and trade desk, `CinnabarIsland` the second area, `ViridianMart`, `ViridianSchoolHouse`, `ViridianNicknameHouse`, `ViridianGym` and `DiglettsCaveRoute2` its gyms (Brock, Lt. Surge, Koga, Sabrina, Lance), and `ViridianForestNorthGate` the third area |
| `vendor/pokered/data/trainers/parties.asm` | The trainers' Pokémon (look for "Co-op gyms") |
| `vendor/pokered/data/maps/objects/` | Warps, signs and where the characters stand, in files of the same names |
| `vendor/pokered/engine/coop/partner_sprite.asm` | Showing the partner |
| `vendor/pokered/engine/coop/timer_sprites.asm` | Showing the clock |
| `vendor/pokered/data/wild/maps/CoopArea2.asm` | The wild Pokémon |
| `player/play.c` | The two-window player |
| `linktest/` | Automated tests |
| `docs/feasibility.md` | The original research, about a Raspberry Pi server design |

## How the link works

Each Game Boy continuously repeats its complete progress, clock and position in a 13-byte packet, one byte per frame. Nothing is acknowledged or resent: a lost byte is simply replaced by the next packet. The two units take random turns offering to run the clock until one leads and the other follows.

Choosing a starter is the one thing that needs agreement. A Game Boy announces its claim, then waits until its partner's packets confirm having seen it. If both claim the same one at once, the unit running the clock wins.

## Test

```
python3 linktest/test_link.py            # everything, about two minutes
python3 linktest/test_link.py gifts      # one test
python3 linktest/balance.py 4            # how often each Pokémon beats each trainer of area 2, several minutes
python3 linktest/balance.py 4 --bosses   # the same for area 3
```

The tests run two emulated Game Boys with scripted players. They cover the lobby and starters, the first area with every pair of starters, losing in every gym, the two-gym rule, healing and trading, saving, unplugging mid-battle and mid-trade, flickering cables and lost interrupts.

## Prototype limits

- If two saves that weren't made together own the same starter, the lobby door stays shut until one player starts a new game.
- Your partner freezes on your screen while you have a menu or text box open, then catches up.
- Everyone sees themselves as Red and their partner as Blue.
- Trading uses the original trade screen, which waits forever if the cable stays out. Your game is saved just before, so you can switch off.
- Link battles are disabled.
- With six Pokémon or a full bag, a gym's reward or prize is lost. Items from your partner wait until there is room.
- Losing in the third area leads back to its entrance. Anywhere else, it leads back to the starter building.

## Legal

This is an unofficial fan project, not affiliated with Nintendo, Game Freak or The Pokémon Company. This repository contains no ROMs. Please don't share built ROMs.

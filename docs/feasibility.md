# Co-op Pokémon Red on real Game Boys with a Raspberry Pi server: feasibility

*Researched 2026-12-22*

## Verdict

**Feasible, and hard in a specific place.** Every hardware piece has been done before. The hard part is Game Boy assembly: adding always-on networking to a game that has almost no free memory.

| Piece | Feasibility | Why |
|---|---|---|
| Game Boy ↔ Pi over a link cable | Proven | Existing projects already do it with Red/Blue/Yellow |
| Central server for several players | Proven | Ordinary networking, tiny amounts of data |
| Modifying Red/Blue/Yellow | Proven | Complete disassemblies build byte-identical ROMs |
| Seeing your partner walk around | Realistic, moderately hard | Needs new network code, a sprite slot and scarce RAM |
| Co-op puzzles | Realistic | Builds on the game's own event flags, switches and boulders |
| Whole story playable in co-op | Very large | Hundreds of story flags and scripts assume one player |
| Co-op (2v2) battles | Avoid at first | The battle engine is built for 1v1 |

**Recommendation:** build a short co-op adventure (one hub and 3–5 puzzle rooms) on the Pokémon Red engine. Don't start by converting the full game.

I found no existing project that does overworld co-op in Gen 1 on original hardware. That isn't proof there is none, but expect to break some new ground.

## What already exists

- **[GB-Link Pro](https://github.com/GB-Link/gblink-pro)** connects a Game Boy to a Pi Zero 2W's SPI pins through a level shifter. It supports online Tetris and Gen 1–3 trading. This is very nearly your hardware setup.
- **[PokemonGB_Online_Trades_and_Battles](https://github.com/Lorenzooone/PokemonGB_Online_Trades_and_Battles)** has a server, plus trading and battling for unmodified Gen 1/2 games. It works with a USB adapter or the BGB emulator.
- **[GBA MMO](https://github.com/maciel310/gba-mmo)** is a custom multiplayer game on real hardware, using a [Pi as the link cable proxy](https://github.com/maciel310/gba-mmo-proxy) to a game server. It's the closest match to your architecture, but on the much more capable GBA. The Pi proxy is now deprecated in favor of a Pi Pico or custom hardware.
- **[PkMultiplayer](https://mochx07.github.io/PkMultiplayer/)** advertises two-player co-op through the Gen 1/2 games, with a shared story and 2v2 battles. It is a mod for Gen2Recomped, not a Game Boy ROM, so it won't run on your hardware. It is worth playing for design ideas.
- **[LinkCable](https://linkcable.app/guide)** shows players to each other on the same maps, but runs the games in a browser.

## Hardware

### Let the Pi drive the clock

One side of a link cable generates the clock and the other follows. **The Pi should generate it**, for three reasons:

1. Linux is good at being an SPI master and poor at being an SPI slave.
2. The Game Boy is an easygoing follower. [Pan Docs](https://gbdev.io/pandocs/Serial_Data_Transfer_(Link_Cable).html) says an external clock can run at any speed up to a reported 500 kHz, with irregular pulses.
3. The server then decides when everyone communicates.

Nintendo did the same thing. The [DMG-07 four-player adapter](https://gbdev.io/pandocs/Four_Player_Adapter.html) clocks every connected Game Boy itself, at about 62.7 kHz, with roughly 1.4 ms between bytes. Those are good starting values.

### Suggested setup

```
Game Boy A ──link cable── Pico + level shifter ──USB──┐
                                                      ├── Raspberry Pi (server)
Game Boy B ──link cable── Pico + level shifter ──USB──┘
```

- **Use one Pico per player.** It handles the precise timing, while the Pi runs the game logic. The link port has no chip-select line, so two Game Boys can't simply share one SPI bus.
- **Direct Pi wiring is fine for a one-player test,** and GB-Link Pro shows how.
- **A level shifter is mandatory.** The Game Boy uses 5V, and Pi pins are 3.3V and [not 5V tolerant](https://alexisbalbachan.github.io/blog/2023/09/23/Pokemon-GEN-I-and-II-Link-Cable-Protocol.html). GB-Link uses SparkFun's BOB-12009.
- **Check the wires with a multimeter.** Cables cross the data lines, and wire colors aren't reliable.

### Shopping list

- 2 Game Boys and 2 link cables (or breakout boards)
- 2 Picos and 2 level shifters, or 2 [GB-Link USB DIY boards](https://github.com/GB-Link/GB-Link-USB-DIY)
- 1 Raspberry Pi; any recent model has ample power
- 2 flash cartridges that support MBC3/MBC5. Listings I saw put the EverDrive GB X5 around $100 and the X7 around $148

You can put off all of this, because early development can happen entirely in emulators.

## Is the link fast enough?

Yes, if you send small updates instead of whole game states.

| Item | Figure |
|---|---|
| Example packet | 8 bytes each way, once per frame |
| Data rate needed | About 480 bytes/s each way |
| Game Boy's own clock (8192 Hz) | About 1,000 bytes/s |
| Wire time per byte at 62.5 kHz | 128 µs |
| Time to walk one tile | 16 frames, about 270 ms |

A player only changes tile about four times a second, so a few frames of delay is easy to hide.

An example 8-byte packet: `header, sequence, map, X, Y, facing/state, event, checksum`

The real risk is **dropped bytes**. The Game Boy must re-arm its serial port after every byte, and it can be late if it's busy with its once-per-frame screen and audio work. The protocol needs gaps between bytes, a checksum, sequence numbers, and events that repeat until acknowledged.

## The game code

[pokered](https://github.com/pret/pokered) (Red/Blue) and [pokeyellow](https://github.com/pret/pokeyellow) are full disassemblies. I built Red and Yellow, and both matched the retail ROM checksums. These are the measured limits:

| Free space | Red | Yellow |
|---|---|---|
| Switchable ROM | 161,699 bytes | 177,191 bytes |
| Always-available ROM (ROM0) | **156 bytes** | **21 bytes** |
| Work RAM | **30 bytes** | **0 bytes** |
| Fast RAM (HRAM) | **0 bytes** | **0 bytes** |
| Cartridge save RAM | 7,646 bytes, split over 4 banks | 7,646 bytes, split over 4 banks |

### Main obstacles

1. **RAM (hardest).** Thirty bytes won't hold the network buffers plus partner state. You would need to reclaim memory from features you cut, and keep less urgent data in save RAM. A cut-down game makes this much easier.
2. **The serial code assumes the Cable Club.** The serial interrupt is already enabled during normal play, which helps. But the stock handler treats the first byte it receives as connection setup, and the exchange routines block while they wait. Co-op needs its own non-blocking handler.
3. **Sprite slots.** The engine has 16, including the player. Saffron City uses 15 for its own characters, so it has no room for a partner. Most maps do, and you control this on new maps.
4. **Sprite graphics.** Only about 10 walking-character graphics fit at once. A partner who looks like the player could probably share the player's graphics, but would then also appear to change when the player gets on a bike.
5. **Pauses.** Menus, text and battles take over the main loop. The partner needs a "busy" state, and puzzles must tolerate one player being in a battle.

### Red or Yellow?

**Use Red.** It has slightly more of the memory that matters. Yellow is still a useful reference: its Pikachu follower is a working example of an extra character walking around the overworld, though its code is about 1,600 lines.

## Puzzle design

The server should own shared puzzle state. Each Game Boy reports what its player did, and the server tells both what changed. If a cable is unplugged, the server can resend the current state on reconnect.

| Puzzle | How it works | Difficulty |
|---|---|---|
| Remote switch | A's switch opens a door for B | Easy |
| Split information | A sees the code that B must enter | Easy |
| Two pressure plates | Both must be standing on plates | Easy |
| Version-exclusive paths | Each player's ROM has different passages | Easy |
| Item relay | A finds a key that B can use | Medium |
| Shared boulders | A pushes a boulder and B sees it move | Harder: conflicts need resolving |
| Precise simultaneous timing | Both press A on the same frame | Avoid: use a generous window |

The first four **don't need the partner to be visible at all**, so you can have a real co-op game before solving the sprite problem. Victory Road's boulder switches are a good example in the original code to adapt.

## Suggested plan

Each step gives a clear go/no-go answer.

1. **Build pokered and change something small,** such as a sign's text. Run it in an emulator.
2. **Send one byte.** Show a value from a local script in the overworld. BGB can link over a network connection, and the trading project above includes working client code for it.
3. **Prove the link stays up.** Exchange packets while walking, changing maps, opening menus and battling. ***This is the key test: if it's stable, the project is viable.***
4. **Remote switch.** Player A's switch opens player B's door through the server. This is the first real co-op moment.
5. **Move to real hardware.** Repeat steps 3 and 4 with Picos and flash carts. Do this early, because emulators hide timing problems.
6. **Show the partner** on one custom map.
7. **Build the adventure,** with reconnects and saving.

## If it proves too hard

- **Write an original game** with [GB Studio](https://www.gbstudio.dev/) or [GBDK](https://github.com/gbdk-2020/gbdk-2020). You lose Pokémon's battles and content, but control the memory layout from day one. You could also share it freely if the art is your own.
- **Require a Game Boy Color.** It has 32 KB of work RAM instead of 8 KB, which eases the worst constraint, but drops the original Game Boy.
- **Use the GBA,** following GBA MMO.

## Legal note

The Pokémon code and assets belong to Nintendo and its partners. For anything you share, the usual ROM-hacking practice is to distribute a patch, not a ROM. That lowers the risk but doesn't remove it.

## What was and wasn't checked

- **Checked directly:** ROM builds and free memory, serial and sprite code (pokered commit `1982c0c`), Pan Docs text, and GB-Link Pro's Pi code.
- **Taken from project pages, not tested:** what the existing projects say they support. Prices came from search listings and may be out of date.
- **From general knowledge:** the Game Boy Color RAM figure, the fallback tools, and the legal note.
- **Not tested:** anything on physical hardware, or continuous networking in the overworld. Step 3 exists to answer that.

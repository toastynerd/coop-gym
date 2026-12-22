"""How often does a team win against each trainer of area 2 or 3? Usage: python3 balance.py [trials] [gym ...] | trials --bosses"""
import itertools, random, re, sys
from concurrent.futures import ProcessPoolExecutor
import test_link as T
from test_link import *
from rig import FRAME, OUT
import ctypes

P = f"{ROOT}/vendor/pokered/"
def _const(path, macro="const"):
    v, out = 0, {}
    for l in open(P + path):
        l = l.split(";")[0].split()
        if not l: continue
        if l[0] == "const_def": v = int(l[1]) if len(l) > 1 else 0
        elif l[0] == "const_skip": v += int(l[1]) if len(l) > 1 else 1
        elif l[0] == macro: out[l[1]] = v; v += 1
    return out
MON, MOVE = _const("constants/pokemon_constants.asm"), _const("constants/move_constants.asm")
TYPE = {}
v = 0
for l in open(P + "constants/type_constants.asm"):
    l = l.split(";")[0].split()
    if l[:1] == ["const_def"]: v = 0
    elif l[:1] == ["const_next"]: v = int(l[1])
    elif l[:1] == ["const"]: TYPE[l[1]] = v; v += 1
PP = {m[0]: int(m[1]) for m in re.findall(r"move (\w+),.*,\s*(\d+)\s*$", open(P + "data/moves/moves.asm").read(), re.M)}
EVOS = open(P + "data/pokemon/evos_moves.asm").read()

def mon(name, level, rnd):
    """A party_struct for a Pokémon with random DVs, as if it had been given at this level."""
    f = open(P + f"data/pokemon/base_stats/{name.lower().replace('_', '')}.asm").read()
    db = [re.sub(r";.*", "", l).strip()[3:].split(",") for l in f.splitlines() if l.strip().startswith("db ")]
    base = [int(x) for x in db[1]]; types = [TYPE[x.strip()] for x in db[2]]
    moves = [m.strip() for m in db[5] if m.strip() != "NO_MOVE"]
    label = {"NIDORAN_M": "NidoranM"}.get(name, name.capitalize())
    for l, m in re.findall(r"db (\d+), (\w+)\n", re.search(rf"^{label}EvosMoves:\n(.*?)(?=^\w+EvosMoves:)", EVOS, re.M | re.S)[1].split("; Learnset")[1]):
        if int(l) <= level and m not in moves: moves = (moves + [m])[-4:]
    dv = [rnd.randrange(16) for _ in range(4)]; hp = sum((d & 1) << 3 - k for k, d in enumerate(dv))
    stats = [((b + d) * 2 * level) // 100 + (level + 10 if k == 0 else 5) for k, (b, d) in enumerate(zip(base, [hp] + dv))]
    w = lambda n: [n >> 8, n & 255]
    pad = lambda l: (l + [0] * 4)[:4]; exp = level ** 3
    s = [MON[name]] + w(stats[0]) + [level, 0] + types + [45] + pad([MOVE[m] for m in moves]) + [0, 0] + [exp >> 16, exp >> 8 & 255, exp & 255] + [0] * 10
    s += [dv[0] << 4 | dv[1], dv[2] << 4 | dv[3]] + pad([PP[m] for m in moves]) + [level] + [x for n in stats for x in w(n)]
    assert len(s) == 44; return s

SPOTS = dict(apprentice=((10, 3), 2), leader=((2, 3), 3), side=((6, 3), 4)) # where to stand, and the event's bit
AREA3 = 8 # instead of a gym
def in_front_of(gym, who):
    """A snapshot of player 1 standing in front of a trainer."""
    if gym == AREA3: return in_front_of_boss(who)
    path = f"{OUT}/balance-{gym}-{who}.state"; g = at_center(gym)
    def onward(i): yield from g.travel(i, 9, 6); yield from g.go(i, "down", AREA_2); yield from g.visit(i, gym)
    g.do(onward(0), onward(1), limit=9000)
    if who == "leader": cheat(g, 1, gym, 5); g.frames(120); g.do(a=g.close(0))
    if who == "side": g.do(a=g.travel(0, 7, 9)); g.do(b=g.travel(1, 10, 3))
    if who == "apprentice": g.do(b=g.travel(1, 7, 9))
    g.do(a=g.travel(0, *SPOTS[who][0])); g.frames(60); g.snapshot(0, path); return path

def in_front_of_boss(who):
    path = f"{OUT}/balance-boss-{who}.state"; g = at_area_3(who); last = min(who, 5) - 1
    if who > 5: # the trainer beside boss who - 5
        k = who - 6
        if k: beat_bosses(g, 0, 1 << k - 1); beat_bosses(g, 1, (1 << k - 1) - 1); quiet(g)
        else: g.do(a=g.travel(0, *BOSS_SWITCH)); g.do(b=g.travel(1, *boss_spot(0)))
        g.do(a=g.travel(0, *helper_spot(k)))
    else:
        if last: beat_bosses(g, 1, (1 << last) - 1); quiet(g)
        else: g.do(b=g.travel(1, *BOSS_SWITCH))
        g.do(a=g.travel(0, *boss_spot(last)))
    g.frames(60); g.snapshot(0, path); return path

def fight(path, gym, who, team, seed):
    rnd = random.Random(seed); g = Rig(); g.__class__ = Game; g.started = False; g.min_alive = 0
    assert not g.L.unit_load_state(g.p, 0, path.encode())
    poke = lambda name, off, v: g.L.unit_write(g.p, 0, g.sym[name] + off, v)
    poke("wOptions", 0, 0xC1) # no animations, fast text
    poke("wPartyCount", 0, len(team)); poke("wPartySpecies", len(team), 0xFF)
    for k, (name, level) in enumerate(team):
        s = mon(name, level, rnd); poke("wPartySpecies", k, s[0])
        for j, b in enumerate(s): poke("wPartyMon1Species", k * 44 + j, b)
        for j in range(2): poke("wPartyMon1OTID", k * 44 + j, g.r(0, "wPlayerID", j))
        for j in range(11): poke("wPartyMonNicks", k * 11 + j, (0x80 + k, 0x50)[j > 0]); poke("wPartyMonOT", k * 11 + j, (0x80, 0x50)[j > 0])
    if gym == AREA3: won = lambda: bosses(g, 0) >> who - 1 & 1 if who < 6 else g.r(0, "wCoopGiftsSent"); end = lambda: won() or g.pos(0)[1] == 30
    else: won = lambda: g.r(0, "wEventFlags", 0x9C0 // 8 + gym) >> SPOTS[who][1] & 1; end = lambda: won() or g.r(0, "wCurMap") == BUILDING
    def bot():
        for _ in range(rnd.randint(1, 90)): yield
        yield from g.talk(0, "up"); yield from g.mash(0, lambda: g.r(0, "wIsInBattle")); yield from g.battle(0, end)
    b = bot(); hp = 0
    for t in range(20000):
        if next(b, 1): break
        g.L.unit_run(g.p, 0, ctypes.c_double(FRAME))
    else: g.L.pair_free(g.p); return None
    w = won(); g.L.pair_free(g.p); return bool(w), t

def run(a): return a, fight(*a)

TEAMS = {"Charmander": [("CHARMANDER", 17)], "Squirtle": [("SQUIRTLE", 17)], "Bulbasaur": [("BULBASAUR", 17)], "Geodude": [("GEODUDE", 17)], "Pikachu": [("PIKACHU", 17)],
         "Gastly": [("GASTLY", 17)], "Drowzee": [("DROWZEE", 17)], "Dratini": [("DRATINI", 17)], "Sandshrew": [("SANDSHREW", 15)],
         "Char+Bell": [("CHARMANDER", 17), ("BELLSPROUT", 15)], "Squi+Vulp": [("SQUIRTLE", 17), ("VULPIX", 15)], "Bulb+Poli": [("BULBASAUR", 17), ("POLIWAG", 15)]}
if "--pairs" in sys.argv: # what two players can have together after area 1, and later on
    sys.argv.remove("--pairs"); short = dict(CHARMANDER="Char", SQUIRTLE="Squi", BULBASAUR="Bulb", BELLSPROUT="Bell", VULPIX="Vulp", POLIWAG="Poli", GEODUDE="Geod", GASTLY="Gast", DROWZEE="Drow", PIKACHU="Pika")
    TEAMS = {"+".join(short[n] for n, _ in t): t for t in ([(a, 18), (b, 17)] for a, b in
             (("CHARMANDER", "BULBASAUR"), ("BULBASAUR", "VULPIX"), ("BELLSPROUT", "VULPIX"), ("CHARMANDER", "BELLSPROUT"), ("SQUIRTLE", "BELLSPROUT"), ("CHARMANDER", "SQUIRTLE"),
              ("SQUIRTLE", "VULPIX"), ("GEODUDE", "SQUIRTLE"), ("GASTLY", "GEODUDE"), ("DROWZEE", "SQUIRTLE")))}
if "--bosses" in sys.argv: # what a player may bring after two areas
    TEAMS = {"starter 18": [("CHARMANDER", 18)], "2 mons": [("SQUIRTLE", 19), ("VULPIX", 17)], "Char+Geo+Bell": [("CHARMANDER", 19), ("GEODUDE", 18), ("BELLSPROUT", 17)],
             "Squi+Pika+Vul": [("SQUIRTLE", 19), ("PIKACHU", 18), ("VULPIX", 17)], "Bulb+Drow+Pol": [("BULBASAUR", 19), ("DROWZEE", 18), ("POLIWAG", 17)], "Squi+Gast+Geo": [("SQUIRTLE", 19), ("GASTLY", 18), ("GEODUDE", 18)],
             "4 mons": [("CHARMANDER", 20), ("PIKACHU", 18), ("GEODUDE", 18), ("DROWZEE", 18)],
             "3 later": [("SQUIRTLE", 22), ("GEODUDE", 20), ("PIKACHU", 20)], "4 later": [("BULBASAUR", 22), ("GEODUDE", 20), ("DROWZEE", 20), ("POLIWAG", 19)]}
if __name__ == "__main__":
    T._build(); trials = int(sys.argv[1]) if len(sys.argv) > 1 else 5; gyms = [int(x) for x in sys.argv[2:] if x[0] != "-"] or [3, 4, 5, 6, 7]
    names = {3: "Brock", 4: "Surge", 5: "Koga", 6: "Sabrina", 7: "Lance", AREA3: "Boss"}; whos = ["apprentice", "leader"] if len(TEAMS) == 10 else list(SPOTS)
    with ProcessPoolExecutor(6) as ex:
        spots = [(AREA3, w) for w in [int(x) for x in sys.argv[2:] if x[0] != "-"] or range(1, 10)] if "--bosses" in sys.argv else [(g, w) for g in gyms for w in whos]; paths = dict(zip(spots, ex.map(in_front_of, *zip(*spots))))
        jobs = [(paths[s], *s, tuple(team), 1000 * k + n) for s in spots for n, team in enumerate(TEAMS.values()) for k in range(trials)]
        wins, ts = {}, []
        for (_, gym, who, team, _), r in ex.map(run, jobs, chunksize=2):
            wins.setdefault((gym, who, team), []).append(r and r[0]); ts.append(r[1] if r else 20000)
    print(" " * 20 + " ".join(f"{n[-9:]:>9}" for n in TEAMS))
    for g, w in spots: print(f"{names[g] + ' ' + str(w):20}" + " ".join(f"{sum(map(bool, r)) / len(r):9.0%}" for r in (wins[g, w, tuple(t)] for t in TEAMS.values())))
    print(f"battles take {seconds(sorted(ts)[len(ts) // 2])} (median), {seconds(max(ts))} at most")

"""Scenario tests for the co-op link. Usage: python3 test_link.py [name ...]"""
import os, random, re, sys, time, traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from rig import ROOT, Rig, _build

CHARMANDER, SQUIRTLE, BULBASAUR = 1, 2, 3
SPECIES = {CHARMANDER: 0xB0, SQUIRTLE: 0xB1, BULBASAUR: 0x99}
FIELD, AREA_2, BUILDING, CENTER, AREA_3 = 0x00, 0x08, 0x26, 0x29, 0x2F # maps
GRASS, FIRE, WATER = 0, 1, 2 # gyms
BROCK, SURGE, KOGA, SABRINA, LANCE = range(3, 8) # the gyms of area 2
GYM_MAPS = {GRASS: 0x25, FIRE: 0x27, WATER: 0x28, BROCK: 0x2A, SURGE: 0x2B, KOGA: 0x2C, SABRINA: 0x2D, LANCE: 0x2E}
TARGET = {CHARMANDER: GRASS, SQUIRTLE: FIRE, BULBASAUR: WATER} # the gym each starter is strong against
OWN = {CHARMANDER: FIRE, SQUIRTLE: WATER, BULBASAUR: GRASS} # the gym of the same type
REWARD = {GRASS: 0xBC, FIRE: 0x52, WATER: 0x47} # Bellsprout, Vulpix, Poliwag
AREA_2_REWARDS = {BROCK: 0xA9, SURGE: 0x54, KOGA: 0x19, SABRINA: 0x30, LANCE: 0x58} # Geodude, Pikachu, Gastly, Drowzee, Dratini
FIELD_DOORS = {BUILDING: (15, 21), 0x25: (8, 13), 0x27: (18, 13), 0x28: (28, 13), CENTER: (15, 5)}
AREA_2_DOORS = {0x2A: (8, 5), 0x2B: (18, 5), 0x2C: (28, 5), 0x2D: (8, 17), 0x2E: (28, 17), CENTER: (15, 25), AREA_3: (18, 17)}
BLOCKSETS = {m: open(f"{ROOT}/vendor/pokered/gfx/blocksets/{n}.bst", "rb").read() for n, ms in
             dict(overworld=(FIELD, AREA_2), gym=(0x25, 0x26, 0x27, 0x28, 0x2A, 0x2B, 0x2C, 0x2D, 0x2E, AREA_3), pokecenter=(CENTER,)).items() for m in ms}
def _battle_data():
    """Moves as (power, type, accuracy), and how well each type does against others, from the game's source."""
    src = lambda f: re.sub(r";.*", "", open(f"{ROOT}/vendor/pokered/{f}").read())
    types = {}; n = 0
    for c in re.findall(r"^\s*(const_def|const_next|const)[ \t]*(\w*)", src("constants/type_constants.asm"), re.M):
        if c[0] == "const": types[c[1]] = n; n += 1
        else: n = int(c[1] or 0)
    moves = {k + 1: (int(m[0]), types[m[1]], int(m[2]) / 100) for k, m in enumerate(re.findall(r"^\s*move \w+,\s*\w+,\s*(\d+),\s*(\w+),\s*(\d+)", src("data/moves/moves.asm"), re.M))}
    factor = dict(SUPER_EFFECTIVE=2, NOT_VERY_EFFECTIVE=.5, NO_EFFECT=0)
    return moves, {(types[a], types[b]): factor[f] for a, b, f in re.findall(r"^\s*db (\w+),\s*(\w+),\s*(\w+)", src("data/types/type_matchups.asm"), re.M)}
MOVES, MATCHUPS = _battle_data()
STEPS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
BALL_X = {CHARMANDER: 2, SQUIRTLE: 5, BULBASAUR: 8}

def seconds(frames): return f"{frames / 59.73:.2f}s"

class Game(Rig):
    """A Rig that always checks that nobody believes in progress that never happened."""
    def __init__(self, **k):
        super().__init__(**k)
        self.started = False; self.min_alive = 99; self.allow_same = False
        self.watch.append(self.check)
    def check(self):
        if not self.started: return
        for i in (0, 1):
            extra = self.live(i) & ~self.flags(1 - i)
            assert not extra, f"unit {i} accepted flags its partner never sent: {extra:#x}"
            assert self.allow_same or not self.starter(0) or self.starter(0) != self.starter(1), "both players got the same starter"
            self.min_alive = min(self.min_alive, self.r(i, "wCoopAlive"))
    def flags(self, i):
        """What unit i has achieved: bits 0-7 apprentices, bits 8-15 leaders."""
        f = 0
        for gym in range(8):
            e = self.r(i, "wEventFlags", 0x9C0 // 8 + gym); f |= (e >> 2 & 1) << gym | (e >> 3 & 1) << (gym + 8)
        return f
    def word(self, i, name): return self.r(i, name) | self.r(i, name, 1) << 8
    def live(self, i): return self.word(i, "wCoopPartnerLive")
    def beat_apprentice(self, i, gym): return self.flags(i) >> gym & 1
    def beat_leader(self, i, gym): return self.flags(i) >> (gym + 8) & 1
    def time(self, i): return "%02x:%02x" % (self.r(i, "wCoopTime"), self.r(i, "wCoopTime", 1))
    def linked(self): return all(self.r(i, "wCoopAlive") for i in (0, 1)) and self.r(0, "wCoopRole") != self.r(1, "wCoopRole")
    def starter(self, i): return {v: k for k, v in SPECIES.items()}.get(self.r(i, "wPlayerStarter"), 0)
    def ready(self, i): return self.r(i, "wCoopAlive") and self.r(i, "wCoopPartnerActive")
    def start(self, link=True):
        """Both players start a new game and stand in the lobby."""
        self.bots = [self.new_game(0), self.new_game(1)]
        self.until(lambda: self.bots == [None, None], 6000, "both players in the lobby")
        self.started = True
        if link:
            self.until(self.linked, 1200, "link up")
            self.do(*[self.mash(i, lambda i=i: self.door(i, "lobby") and self.idle(i) and self.text_done(i)) for i in (0, 1)])
        self.min_alive = 99
        return self
    def text_done(self, i): return self.r(i, "wCoopLobbyOpen") and self.r(i, "wCoopDoorsShown") & 4 and self.r(i, "hWY") == 0x90
    def to_ball(self, i, which):
        yield from self.path(i, (4, 9), (BALL_X[which], 9))
        yield from self.tap(i, "down", 4, 20)
    def choose(self, i, which, stop=None):
        """Walk to a ball and press A until the choice is settled."""
        yield from self.to_ball(i, which)
        stop = stop or (lambda: self.starter(i))
        yield from self.mash(i, stop)
        yield from self.mash(i, lambda: self.r(i, "hWY") == 0x90, "b")
    def play(self, a=CHARMANDER, b=SQUIRTLE):
        """From power-on to the field, with a starter each."""
        self.start()
        self.do(self.choose(0, a), self.choose(1, b), what="both choose a starter")
        assert (self.starter(0), self.starter(1)) == (a, b)
        self.do(self.leave(0), self.leave(1), what="both walk out to the field")
        assert self.pos(0) == self.pos(1) == (15, 22)
        self.min_alive = 99
        return self
    # --- finding the way ---
    def warps(self, i): return [(self.r(i, "wWarpEntries", 4 * k + 1), self.r(i, "wWarpEntries", 4 * k)) for k in range(self.r(i, "wNumberOfWarps"))]
    def passable(self, i):
        """Every tile that can be stood on right now, by the game's own rules."""
        m = self.r(i, "wCurMap"); w, h = self.r(i, "wCurMapWidth"), self.r(i, "wCurMapHeight")
        c = self.r(i, "wTilesetCollisionPtr") | self.r(i, "wTilesetCollisionPtr", 1) << 8; ok = set()
        while (v := self.r(i, c)) != 0xFF: ok.add(v); c += 1
        solid = {(self.r(i, f"wSprite{k:02}StateData2MapX") - 4, self.r(i, f"wSprite{k:02}StateData2MapY") - 4) for k in range(2, self.r(i, "wNumSprites") + 1)}
        out = set()
        for y in range(2 * h):
            for x in range(2 * w):
                b = self.r(i, "wOverworldMap", (y // 2 + 3) * (w + 6) + x // 2 + 3)
                if BLOCKSETS[m][b * 16 + (y % 2 * 2 + 1) * 4 + x % 2 * 2] in ok and (x, y) not in solid: out.add((x, y))
        return out
    def route(self, i, to):
        """Shortest way to a tile without stepping on a door, or None."""
        ok = self.passable(i) - (set(self.warps(i)) - {to}); at = self.pos(i); prev = {at: None}; todo = [at]
        for p in todo:
            if p == to: break
            for dx, dy in STEPS.values():
                q = (p[0] + dx, p[1] + dy)
                if q in ok and q not in prev: prev[q] = p; todo.append(q)
        if to not in prev: return None
        way = [to]
        while prev[way[-1]]: way.append(prev[way[-1]])
        return way[::-1]
    def travel(self, i, x, y):
        while self.pos(i) != (x, y):
            for _ in range(60): # a door may be about to open
                if way := self.route(i, (x, y)): break
                yield
            assert way, f"no way from {self.pos(i)} to {(x, y)} on map {self.r(i, 'wCurMap'):#x}"
            yield from self.walk(i, *way[1])
    def talk(self, i, k):
        """Face something and press A until a text box opens."""
        while self.r(i, "wSpritePlayerStateData1FacingDirection") != dict(down=0, up=4, left=8, right=12)[k]: yield from self.tap(i, k, 4, 12)
        while self.r(i, "hWY"): yield from self.tap(i, "a", 4, 16)
    def close(self, i):
        for _ in range(20): yield
        yield from self.mash(i, lambda: self.r(i, "hWY") == 0x90, "b")
    def go(self, i, k, to):
        """Hold a direction until another map has loaded."""
        self.key(i, k, 1)
        while self.r(i, "wCurMap") != to: yield
        self.key(i, k, 0)
        for _ in range(100): yield
    def leave(self, i):
        """From wherever we are indoors to the area outside."""
        m = self.r(i, "wCurMap")
        if m in (FIELD, AREA_2): return
        area2 = 0x2A <= m <= AREA_3
        x, y = {BUILDING: (4, 12), CENTER: (3, 6), AREA_3: (6, 30)}.get(m, (6, 14) if area2 else (4, 14))
        yield from self.travel(i, x, y)
        yield from self.go(i, "down", AREA_2 if area2 else FIELD)
        yield from self.close(i)
    def enter(self, i, to=BUILDING):
        """From outside, through a door."""
        x, y = (AREA_2_DOORS if self.r(i, "wCurMap") == AREA_2 else FIELD_DOORS)[to]
        yield from self.travel(i, x, y + 1)
        yield from self.go(i, "up", to)
        yield from self.close(i)
    def visit(self, i, gym):
        if self.r(i, "wCurMap") != GYM_MAPS[gym]:
            yield from self.leave(i)
            yield from self.enter(i, GYM_MAPS[gym])
    def door(self, i, n):
        """True if a door is open in unit i's map."""
        y = {"leader": 3, "lobby": 3, "starter": 6}[n]
        return self.r(i, "wOverworldMap", (y + 3) * (5 + 6) + 3 + 2) in (0x05, 0x04)
    def idle(self, i):
        return not self.r(i, "wIsInBattle") and not self.r(i, "wJoyIgnore") and not self.r(i, "wRedsHouse2FCurScript")
    # --- battles, as a sensible player would fight them ---
    def best_move(self, i):
        """The slot of the move that should do the most damage, or None if we can only struggle."""
        best = (0, None); foe = [self.r(i, "wEnemyMonType", k) for k in (0, 1)]; own = [self.r(i, "wBattleMonType", k) for k in (0, 1)]
        for k in range(4):
            m = self.r(i, "wBattleMonMoves", k)
            if not m or not self.r(i, "wBattleMonPP", k) & 0x3F: continue
            power, type, accuracy = MOVES[m]; score = 1 + power * accuracy * (1.5 if type in own else 1)
            for f in set(foe): score *= MATCHUPS.get((type, f), 1)
            best = max(best, (score, k), key=lambda b: b[0])
        return best[1]
    def battle(self, i, stop):
        """Fight, and press A through everything else, until stop()."""
        def text(x, y, s): return all(self.r(i, "wTileMap", y * 20 + x + k) == (ord(c) - 65 + 0x80 if c.isupper() else ord(c) - 97 + 0xA0) for k, c in enumerate(s))
        alive = lambda k: self.r(i, f"wPartyMon{k + 1}HP") | self.r(i, f"wPartyMon{k + 1}HP", 1)
        while not stop():
            k = "a"
            if self.r(i, "wIsInBattle") == 2:
                if text(1, 9, "TYPE"):
                    slot = self.best_move(i)
                    if slot is not None and self.r(i, "wCurrentMenuItem") != slot + 1: k = "down"
                elif text(1, 14, "Bring"):
                    if alive(self.r(i, "wPlayerMonNumber")): k = "b" # asked whether to change; no
                    elif not alive(self.r(i, "wCurrentMenuItem")): k = "down"
            yield from self.tap(i, k, 3, 9)
    def lead_with(self, i, species):
        """Put a Pokémon first in the party, through the menus."""
        n = self.r(i, "wPartyCount"); slot = next(k for k in range(n) if self.r(i, "wPartySpecies", k) == species)
        if slot:
            yield from self.tap(i, "start", 4, 40)
            while self.r(i, "wCurrentMenuItem"): yield from self.tap(i, "up", 4, 12)
            yield from self.tap(i, "a", 4, 90)
            while self.r(i, "wCurrentMenuItem") != slot: yield from self.tap(i, "down", 4, 12)
            for k in ("a", "down", "a"): yield from self.tap(i, k, 4, 30)
            while self.r(i, "wCurrentMenuItem"): yield from self.tap(i, "up", 4, 12)
            yield from self.tap(i, "a", 4, 90)
            assert self.r(i, "wPartySpecies") == species, "could not change the party's order"
            for _ in range(3): yield from self.tap(i, "b", 4, 60)
    losses = 0
    def fight(self, i, gym, leader=False, tries=8):
        """Go and beat a gym's apprentice or leader, from anywhere, as often as it takes."""
        won = lambda: (self.beat_leader if leader else self.beat_apprentice)(i, gym)
        for _ in range(tries):
            yield from self.visit(i, gym)
            yield from (self.travel(i, 4, 3) if leader else self.travel(i, 6, 11))
            yield from self.talk(i, "up" if leader else "right")
            yield from self.mash(i, lambda: self.r(i, "wIsInBattle"))
            yield from self.battle(i, lambda: self.idle(i) and (won() or self.r(i, "wCurMap") == BUILDING))
            for _ in range(90): yield
            yield from self.close(i) # progress is only sent once the text is closed
            if won():
                for _ in range(90): yield
                yield from self.close(i)
                return
            self.losses += 1
        raise AssertionError(f"player {i + 1} can't win in gym {gym}")
    def path(self, i, *points):
        def bot():
            for x, y in points: yield from self.walk(i, x, y)
        return bot()
    def do(self, a=None, b=None, limit=25000, what="bots to finish"):
        self.bots = [a, b]
        self.until(lambda: self.bots == [None, None], limit, what)
    def pos(self, i): return self.r(i, "wXCoord"), self.r(i, "wYCoord")

def cheat(g, i, gym, bits):
    """Give unit i a gym's event flags. 1 = beat the apprentice, 2 = beat the leader, 4 = has the reward and prizes."""
    a = g.sym["wEventFlags"] + 0x9C0 // 8 + gym; g.L.unit_write(g.p, i, a, g.r(i, a) | (bits & 3) << 2 | (0xE0 if bits & 4 else 0))

def playthrough(a, b, seed=0, **k):
    """The whole first area, as it is meant to be played."""
    rnd = random.Random(seed); g = Game(offset=rnd.uniform(0, 60), ratio=1 + rnd.uniform(-2e-4, 2e-4), **k).play(a, b); mons = (a, b)
    # One player's starter is the type of the other's target gym. They open the first door.
    p = next(i for i in (0, 1) if OWN[mons[i]] == TARGET[mons[1 - i]]); q = 1 - p
    first, second = TARGET[mons[q]], TARGET[mons[p]]
    bots = lambda x, y: (x, y) if p == 0 else (y, x)
    assert g.route(p, (15, 6)) is None, "the guard doesn't block the Pokémon Center"
    g.do(*bots(None, g.visit(q, first))); assert not g.door(q, "leader") and g.route(q, (4, 3)) is None, "the leader's door should start closed"
    g.bots = list(bots(g.fight(p, first), None)); g.until(lambda: g.r(p, "wCoopMyFlags"), 25000, "the first apprentice"); t = g.t
    g.until(lambda: g.door(q, "leader"), 600, "the partner's door opens"); lat = g.t - t; g.frames(40); g.shot(f"gym-door-{first}"); g.do(*g.bots)
    assert not g.door(p, "leader"), "the player's own door must stay closed"
    g.do(*bots(None, g.fight(q, first, leader=True)))
    assert g.r(q, "wPartyCount") == 2 and g.r(q, "wPartySpecies", 1) == REWARD[first], "no reward"
    g.do(*bots(g.visit(p, second), g.lead_with(q, REWARD[first]))); assert g.route(p, (4, 3)) is None
    before = g.losses
    g.do(*bots(None, g.fight(q, second))); g.until(lambda: g.door(p, "leader"), 600, "the second door"); hard = g.losses - before
    g.do(*bots(None, g.leave(q))); assert g.route(q, (15, 6)) is None, "one gym must not be enough"
    g.do(*bots(g.fight(p, second, leader=True), None)); assert g.r(p, "wPartySpecies", 1) == REWARD[second]
    g.do(*bots(g.leave(p), g.mash(q, lambda: g.t > t + 9e9 or (g.r(q, "wCoopNewsShown", 2) & 1 and g.r(q, "hWY") == 0x90), "b")))
    g.frames(120); g.do(g.close(0), g.close(1)); g.shot("gate-open")
    g.do(g.enter(0, CENTER), g.enter(1, CENTER))
    assert g.min_alive > 0, "link dropped during play"
    return g, lat, hard

def summary(r): return f"door open {seconds(r[1])} after the win; {r[0].losses} fights lost on the way, {r[2]} of them with the reward; {seconds(r[0].t)} in all"
PAIRS = [(a, b) for a in (1, 2, 3) for b in (1, 2, 3) if a != b]
def playthrough_pair(n): return summary(playthrough(*PAIRS[n], seed=n, cgb=n % 2 == 1))

def pokemon_center():
    """Heal, trade, trade back, and go on to the next area."""
    g = at_center(20, rewards=True)
    for i in (0, 1): g.L.unit_write(g.p, i, g.sym["wPartyMon1HP"], 0); g.L.unit_write(g.p, i, g.sym["wPartyMon1HP"] + 1, 1)
    def heal(i):
        yield from g.travel(i, 3, 3); yield from g.talk(i, "up")
        yield from g.mash(i, lambda: g.r(i, "wPartyMon1HP", 1) > 1)
        for _ in range(60): yield
        yield from g.mash(i, lambda: g.r(i, "hWY") == 0x90, "b")
    g.do(heal(0), heal(1)); full = lambda i, k: [g.r(i, f"wPartyMon{k}{n}", o) for n in ("HP", "MaxHP") for o in (0, 1)]
    for i in (0, 1):
        for k in (1, 2): h = full(i, k); assert h[:2] == h[2:], f"not healed: {h}"
    g.shot("center")
    party = lambda i: [g.r(i, "wPartySpecies", k) for k in range(g.r(i, "wPartyCount"))]
    before = [party(0), party(1)]
    trade(g, "trade"); after = [party(0), party(1)]
    assert after == [[before[0][1], before[1][0]], [before[1][1], before[0][0]]], (before, after)
    g.frames(300); assert g.linked() and all(g.r(i, "wCurMap") == CENTER for i in (0, 1)), "co-op link didn't come back"
    g.shot("after-trade")
    trade(g); assert g.linked()
    # what was saved agrees with what we have
    now = party(1); restart(g, 1, "continue_game"); assert party(1) == now, "the trade wasn't saved"
    g.do(b=g.mash(1, lambda: g.text_done(1))); g.do(b=g.leave(1)); g.do(b=g.enter(1, CENTER))
    def onward(i): yield from g.travel(i, 9, 6); yield from g.go(i, "down", AREA_2)
    g.do(onward(0), onward(1)); assert g.pos(0) == g.pos(1) == (15, 26); g.do(b=g.path(1, (15, 27), (17, 27))); g.frames(60); g.shot("area-2")
    assert g.r(0, "wSprite01StateData1ImageIndex") != 0xFF, "partner not shown in the next area"
    def back(i): yield from g.go(i, "up", CENTER)
    g.do(a=back(0)); assert g.pos(0) == (9, 7); g.do(a=g.leave(0)); assert g.pos(0) == (15, 6)
    return f"healed, {before} became {after}, saved, reached the next area and came back"

def to_desk(g, i):
    yield from g.travel(i, 11, 3); yield from g.talk(i, "up")
    yield from g.mash(i, lambda: g.r(i, "wCoopActive") & 2)
def trade(g, shot=None, glitch=None):
    """Both players trade the first Pokémon in their party. glitch() is called at the menu."""
    g.do(to_desk(g, 0), None); g.frames(120); assert not g.r(0, "wCoopSuspended"), "didn't wait for the partner"
    g.do(b=to_desk(g, 1)); g.until(lambda: g.r(0, "wCoopSuspended") and g.r(1, "wCoopSuspended"), 600, "both at the trade desk")
    menu = lambda i: g.r(i, "wTileMap", 16 * 20 + 2) == 0x82 and g.r(i, "wTileMap", 16 * 20 + 7) == 0x8B # CANCEL
    g.until(lambda: menu(0) and menu(1), 3000, "trade menu"); g.frames(60)
    if shot: g.shot(shot)
    if glitch: glitch()
    def offer(i):
        yield from g.tap(i, "a", 4, 40); yield from g.tap(i, "right", 4, 40); yield from g.tap(i, "a", 4, 40)
        yield from g.mash(i, lambda: g.r(i, "wPartySpecies") != old[i]) # the first choice is TRADE
        for _ in range(300): yield
        yield from g.mash(i, lambda: menu(i), "b")
    old = [g.r(i, "wPartySpecies") for i in (0, 1)]
    g.do(offer(0), offer(1), limit=9000, what="the trade")
    def leave(i):
        for _ in range(60): yield
        while g.r(i, "wCurrentMenuItem") != g.r(i, "wPartyCount") - 1: yield from g.tap(i, "down", 4, 12)
        for k in ("down", "a"): yield from g.tap(i, k, 4, 30)
        while g.r(i, "wCoopSuspended"): yield
        for _ in range(60): yield
        yield from g.close(i)
    g.do(leave(0), leave(1), limit=4000, what="leaving the trade screen"); g.frames(60)
    for i in (0, 1): assert not g.r(i, "wFontLoaded") and g.r(i, "wSprite03StateData1ImageIndex") != 0xFF and not g.r(i, "wJoyIgnore"), "still busy after the trade"
    g.until(g.linked, 1500, "the co-op link to return")

def at_center(seed=0, rewards=False):
    g = Game(offset=10 + seed).play()
    for i, gym in ((0, GRASS), (1, FIRE)): cheat(g, i, gym, 3 if rewards else 7)
    g.frames(120); g.do(g.close(0), g.close(1)); g.frames(60); g.do(g.close(0), g.close(1))
    if rewards:
        for _ in range(2): g.do(g.visit(0, GRASS), g.visit(1, FIRE)); g.frames(120); g.do(g.close(0), g.close(1))
        g.do(g.leave(0), g.leave(1))
    g.do(g.enter(0, CENTER), g.enter(1, CENTER)); return g

def trade_unplugged(seed):
    """The cable comes out while both look at the trade menu, and goes back in."""
    rnd = random.Random(seed); g = at_center(30 + seed); a, b = (g.r(i, "wPartySpecies") for i in (0, 1))
    def glitch():
        for _ in range(8):
            g.cable(False); g.L.pair_run(g.p, __import__("ctypes").c_double(rnd.uniform(0, 3e6))); g.cable(True); g.frames(rnd.randint(1, 20))
    trade(g, glitch=glitch); assert (g.r(0, "wPartySpecies"), g.r(1, "wPartySpecies")) == (b, a)
    return "carried on once it was back in"

def trade_desk_alone(seed=0):
    """Waiting can be cancelled, and survives the partner disconnecting, at any moment."""
    g = at_center(seed * 7); n = 0
    g.do(a=to_desk(g, 0)); g.key(0, "b", 1); g.until(lambda: not g.r(0, "wCoopActive") & 2, 200, "cancelling"); g.key(0, "b", 0)
    g.do(a=g.close(0)); g.frames(60); assert not g.r(1, "wCoopPartnerActive") & 2
    g.do(a=to_desk(g, 0)); g.cable(False); g.until(lambda: not g.r(0, "wCoopActive") & 2, 400, "giving up"); g.do(a=g.close(0))
    assert g.pos(0) == (11, 3) and not g.r(0, "wCoopSuspended"), (g.pos(0), g.r(0, "wCoopSuspended"))
    g.do(a=g.mash(0, lambda: g.r(0, "hWY") == 0)); g.do(a=g.close(0)); g.cable(True); g.until(g.linked, 1500, "link")
    # one cancels in the very moment that the other arrives: both must agree
    for wait in range(seed, 110, 4):
        g.do(a=to_desk(g, 0)); g.do(b=to_desk(g, 1)); g.frames(wait); g.key(0, "b", 1); g.frames(150); g.key(0, "b", 0)
        s = [g.r(i, "wCoopSuspended") for i in (0, 1)]; assert s[0] == s[1], f"only one of them went on to trade ({wait}): {s}"
        n += s[0]
        if s[0]: return f"cancelled, disconnected, and cancelled {wait // 4} times at the last moment without disagreeing"
        g.key(1, "b", 1); g.frames(30); g.key(1, "b", 0); g.do(g.close(0), g.close(1))
    return "cancelled and disconnected"

def news_arrives_mid_battle():
    g = Game(offset=11).play()
    g.do(b=g.visit(1, FIRE))
    def enter(i):
        yield from g.travel(i, 6, 11); yield from g.talk(i, "right"); yield from g.mash(i, lambda: g.r(i, "wIsInBattle") == 2)
        for _ in range(600): yield
    g.do(b=enter(1)); g.do(a=g.fight(0, FIRE))
    assert g.r(1, "wIsInBattle") == 2, "player 2 should still be in battle"
    g.until(lambda: g.r(1, "wCoopPartnerLive") & 1 << FIRE, 300, "news during battle")
    g.do(b=g.battle(1, lambda: g.idle(1) and (g.beat_apprentice(1, FIRE) or g.r(1, "wCurMap") == BUILDING)))
    g.do(b=g.visit(1, FIRE)); g.frames(60); assert g.door(1, "leader") and g.r(1, "wCoopNewsShown") & 1 << FIRE and g.min_alive > 0
    return "received mid-battle, announced and door open afterwards"

def cable_pulled_mid_battle():
    g = Game(offset=5).play(); g.do(b=g.visit(1, FIRE))
    g.bots = [g.fight(0, FIRE), None]
    g.until(lambda: g.r(0, "wIsInBattle") == 2, 6000, "battle"); g.frames(200); g.cable(False)
    g.until(lambda: g.bots[0] is None, 20000, "win while unplugged"); g.frames(300)
    assert not g.live(1) and not g.linked() and not g.door(1, "leader")
    g.cable(True); t = g.t
    g.until(lambda: g.door(1, "leader"), 1800, "door after reconnecting")
    return f"caught up {seconds(g.t - t)} after replugging"

def every_gym(gym):
    """Each gym alone: its door, trainers and reward, and that nothing happens twice."""
    other = (gym + 1) % 3; me = {v: k for k, v in TARGET.items()}[gym]; g = Game(offset=40 + gym).play(me, me % 3 + 1)
    g.do(a=g.visit(0, gym)); assert g.route(0, (4, 3)) is None
    cheat(g, 1, other, 1); g.frames(120); g.do(a=g.close(0)); assert not g.door(0, "leader"), "the wrong gym's door opened"
    g.frames(30); g.shot(f"gym-{gym}")
    cheat(g, 1, gym, 1); g.until(lambda: g.r(0, "hWY") == 0, 200, "the news"); g.frames(60); g.shot(f"gym-news-{gym}"); g.do(a=g.close(0)); assert g.door(0, "leader")
    def talk():
        yield from g.travel(0, 4, 3); yield from g.talk(0, "up")
        for _ in range(60): yield
    g.do(a=talk()); g.shot(f"gym-leader-{gym}")
    g.do(a=g.close(0)) if not g.r(0, "wJoyIgnore") else None
    g.bots = [g.mash(0, lambda: g.r(0, "wIsInBattle") == 2), None]; g.until(lambda: g.bots[0] is None, 3000, "battle"); g.frames(500); g.shot(f"gym-battle-{gym}")
    g.do(a=g.battle(0, lambda: g.idle(0) and (g.beat_leader(0, gym) or g.r(0, "wCurMap") == BUILDING)))
    if not g.beat_leader(0, gym): g.do(a=g.fight(0, gym, leader=True))
    g.frames(90); g.do(a=g.close(0)); g.frames(200); assert g.r(0, "wPartyCount") == 2 and g.r(0, "wPartySpecies", 1) == REWARD[gym]
    g.do(a=g.leave(0)); g.do(a=g.visit(0, gym)); g.frames(200); assert g.r(0, "wPartyCount") == 2 and g.door(0, "leader") and g.r(0, "hWY") == 0x90
    g.do(a=talk()); g.frames(60); assert not g.r(0, "wIsInBattle"); g.do(a=g.close(0)); assert g.idle(0)
    return "door, leader and reward are right, and only happen once"

def gate():
    """The guard steps aside for two different gyms, whoever won them, and only then."""
    done = []
    for wins in ([(0, GRASS), (1, FIRE)], [(1, WATER), (1, GRASS)], [(0, FIRE), (0, WATER)]):
        g = Game(offset=8).play(); shut = lambda i: g.route(i, (15, 6)) is None
        for i in (0, 1):
            for gym in range(3): cheat(g, i, gym, 1) # apprentices don't count
        g.L.unit_write(g.p, 0, g.sym["wCoopNewsShown"], 7); g.L.unit_write(g.p, 1, g.sym["wCoopNewsShown"], 7)
        a, b = wins; cheat(g, *a, 7); cheat(g, 1 - a[0], a[1], 7); g.frames(200); g.do(g.close(0), g.close(1)); g.frames(60)
        assert shut(0) and shut(1), "the same gym counted twice"
        cheat(g, *b, 7); g.until(lambda: not shut(0) and not shut(1), 400, "the guard to move")
        for _ in range(3): g.frames(60); g.do(g.close(0), g.close(1))
        g.do(g.travel(0, 15, 6), g.travel(1, 14, 7)); g.frames(30); g.shot("guard-aside"); done.append(1)
    return f"{len(done)} ways to win two gyms"

def find_each_other(seed):
    """Time to link from power-on with random offset and clock drift, then after replugging."""
    rnd = random.Random(seed); times = []
    g = Game(offset=rnd.uniform(0, 300), ratio=1 + rnd.uniform(-2e-4, 2e-4), cable=False).start(link=False)
    for _ in range(12):
        g.cable(False); g.frames(rnd.randint(100, 400)); assert not g.linked()
        g.L.pair_run(g.p, __import__("ctypes").c_double(rnd.uniform(0, 140448)))
        g.cable(True); t = g.t
        g.until(g.linked, 3000, "link after replug"); times.append(g.t - t)
    return times

def noisy_cable(seed):
    """A bad connection flickering many times per second must never create false progress."""
    import ctypes
    rnd = random.Random(seed); g = Game(offset=rnd.uniform(0, 60)).start()
    for _ in range(4000):
        g.L.pair_run(g.p, ctypes.c_double(rnd.expovariate(1 / 20000))); g.cable(rnd.random() < .6); g.check()
    assert not any(g.word(i, "wCoopPartnerFlags") for i in (0, 1))
    g.cable(True); t = g.t; g.until(g.linked, 1800, "recovery")
    return f"no false progress; recovered in {seconds(g.t - t)}"

def lost_interrupts(part, parts=4, steps=80, **k):
    """Destroy one finished transfer's pending interrupt (as DisableLCD does) at every relative
    timing of the two units. Returns the slowest recovery."""
    import ctypes
    run = lambda c: g.L.pair_run(g.p, ctypes.c_double(c))
    g = Game(offset=3, **k).start(); worst = 0; n = 0
    for step in range(steps):
        g.L.unit_run(g.p, 0, ctypes.c_double(140448 / steps)) # shift the units' relative timing
        if step % parts != part: continue
        for role in (0, 1):
            g.frames(30); g.until(lambda: g.linked() and min(g.r(0, "wCoopAlive"), g.r(1, "wCoopAlive")) > 80, 2000, "steady link")
            i = 0 if g.r(0, "wCoopRole") == role else 1
            ie = g.r(i, 0xFFFF); g.L.unit_write(g.p, i, 0xFFFF, ie & ~8) # hold the interrupt off
            for _ in range(20000):
                run(16)
                if g.r(i, 0xFF0F) & 8: break
            else: raise AssertionError("never caught a pending interrupt")
            g.L.unit_write(g.p, i, 0xFF0F, g.r(i, 0xFF0F) & ~8); g.L.unit_write(g.p, i, 0xFFFF, ie); n += 1
            # recovered once both sides have accepted a packet sent after the loss
            t = g.t; last = [g.r(j, "wCoopAlive") for j in (0, 1)]; fresh = [False, False]
            while not all(fresh):
                g.frames(1); assert g.t - t < 600, "never recovered"
                for j in (0, 1):
                    now = g.r(j, "wCoopAlive")
                    if now > last[j] and g.t - t > 5: fresh[j] = True
                    last[j] = now
            worst = max(worst, g.t - t)
    assert worst < 45, f"slowest recovery took {worst} frames"
    return f"{n} timings, slowest recovery {worst} frames"

def cable_glitch(part, parts=4, steps=32, **k):
    """Lose contact for part of a single byte, at every relative timing and bit position."""
    import ctypes
    run = lambda c: g.L.pair_run(g.p, ctypes.c_double(c))
    g = Game(offset=3, **k).start(); took = []
    for step in range(steps):
        g.L.unit_run(g.p, 0, ctypes.c_double(140448 / steps))
        if step % parts != part: continue
        for bit in range(1, 8):
            g.frames(10); g.until(lambda: g.linked() and min(g.r(0, "wCoopAlive"), g.r(1, "wCoopAlive")) > 80, 2000, "steady link")
            m = 0 if g.r(0, "wCoopRole") else 1
            g.frames(1); start = g.L.unit_bits(g.p, m)
            while g.L.unit_bits(g.p, m) % 8 or g.L.unit_bits(g.p, m) == start: run(64)
            base = g.L.unit_bits(g.p, m)
            while g.L.unit_bits(g.p, m) < base + bit: run(64)
            g.cable(False)
            while g.L.unit_bits(g.p, m) < base + 8: run(64)
            g.cable(True)
            t = g.t; last = [g.r(j, "wCoopAlive") for j in (0, 1)]; fresh = [False, False]
            while not all(fresh):
                g.frames(1); assert g.t - t < 900, "never recovered"
                for j in (0, 1):
                    now = g.r(j, "wCoopAlive")
                    if now > last[j] and g.t - t > 5: fresh[j] = True
                    last[j] = now
            took.append(g.t - t)
    slow = sum(x > 45 for x in took); worst = max(took)
    assert worst < 45, f"{slow} of {len(took)} glitches took over 45 frames; worst {worst}"
    return f"{len(took)} glitches, slowest recovery {worst} frames"

def blackout(gym):
    """Losing to an apprentice or a leader is a loss: back to the start, healed, with nothing won."""
    me = {v: k for k, v in TARGET.items()}[gym]; g = Game(offset=9 + gym).play(me, me % 3 + 1)
    cheat(g, 1, gym, 1); g.frames(100); g.do(a=g.close(0))
    def weaken():
        if g.r(0, "wIsInBattle") == 2: # one HP left, and no strength to win by accident
            for v in ("wBattleMonHP", "wBattleMonAttack", "wBattleMonSpecial"):
                if g.r(0, v) or g.r(0, v, 1) > 1: g.L.unit_write(g.p, 0, g.sym[v], 0); g.L.unit_write(g.p, 0, g.sym[v] + 1, 1)
    def lose(leader):
        yield from g.visit(0, gym); yield from (g.travel(0, 4, 3) if leader else g.travel(0, 6, 11)); yield from g.talk(0, "up" if leader else "right")
        yield from g.mash(0, lambda: g.r(0, "wIsInBattle") == 2); yield from g.mash(0, lambda: g.idle(0) and not g.r(0, "wIsInBattle"))
        for _ in range(200): yield
        yield from g.close(0)
    for leader in (False, True):
        g.watch.append(weaken); g.do(a=lose(leader), limit=15000); g.watch.remove(weaken)
        assert not g.flags(0) and g.r(0, "wCurMap") == BUILDING and g.pos(0) == (4, 3), f"lost, but has {g.flags(0):#x} on map {g.r(0, 'wCurMap'):#x}"
        assert g.r(0, "wPartyMon1HP", 1) > 1 and g.linked() and g.door(0, "lobby") and g.door(0, "starter") and g.r(0, "wPartyCount") == 1
    g.do(a=g.fight(0, gym, leader=True)); return "back in the starting building, healed, still linked, and can try again"

def save(g, i):
    def bot():
        for _ in range(4): yield from g.tap(i, "b")
        yield from g.tap(i, "start", 4, 40)
        for _ in range(3): yield from g.tap(i, "down", 4, 12)
        for _ in range(12): yield from g.tap(i, "a", 4, 40)
        for _ in range(60): yield
    g.do(*([bot(), None] if i == 0 else [None, bot()]))

def restart(g, i, how="new_game"):
    g.started = False; g.reset(i)
    g.do(*([getattr(g, how)(i), None] if i == 0 else [None, getattr(g, how)(i)]), limit=6000)
    g.started = True

def save_and_continue():
    """Continuing starts in the lobby, waits for the partner, and keeps all progress."""
    g = Game(offset=9).play()
    g.do(a=g.fight(0, FIRE)); g.frames(120); g.do(b=g.close(1)); g.do(b=g.fight(1, FIRE, leader=True))
    save(g, 1); g.cable(False); restart(g, 1, "continue_game")
    assert g.pos(1) == (4, 3), f"continued at {g.pos(1)}, not in the lobby"
    assert g.starter(1) == SQUIRTLE and g.r(1, "wPartyCount") == 2
    assert g.word(1, "wCoopPartnerFlags") == 1 << FIRE and g.door(1, "starter"), "saved progress was lost"
    g.frames(300); assert not g.door(1, "lobby"), "lobby door opened without a partner"
    assert g.r(1, "hWY") == 0x90, "old news announced again"
    g.shot("continue-in-lobby")
    g.cable(True); g.do(b=g.mash(1, lambda: g.text_done(1)))
    g.do(b=g.visit(1, FIRE)); g.frames(100); assert g.door(1, "leader") and g.r(1, "wPartyCount") == 2 and g.r(1, "hWY") == 0x90, "gym progress was lost"
    save(g, 1); g.do(b=g.leave(1)); assert g.pos(1) == (18, 14)
    # a new game forgets all of it, but still hears of the partner's win
    restart(g, 1); assert not g.flags(1) and not g.r(1, "wPartyCount"); g.do(b=g.mash(1, lambda: g.text_done(1) and g.r(1, "wCoopNewsShown")))
    return "waited in the lobby with all progress; a new game starts afresh"

def lobby_waits_for_partner():
    g = Game(offset=30, cable=False)
    g.do(a=g.new_game(0), limit=6000)
    g.do(a=g.path(0, (4, 9))); assert g.pos(0)[1] <= 5 and not g.door(0, "lobby"), "got out without a cable"
    g.do(a=g.mash(0, lambda: g.r(0, "hWY") == 0x90, "b"))
    g.cable(True); g.until(lambda: g.r(0, "wCoopAlive"), 1500, "link with a partner at the title screen"); g.frames(300)
    assert not g.door(0, "lobby"), "opened for a partner who is still at the title screen"
    g.shot("lobby-waiting")
    g.do(a=g.mash(0, lambda: g.r(0, "hWY") == 0x90, "b"), b=g.new_game(1), limit=6000)
    g.until(lambda: g.door(0, "lobby") and g.door(1, "lobby"), 600, "both lobby doors"); g.frames(40); g.shot("lobby-open")
    g.do(*[g.mash(i, lambda i=i: g.text_done(i)) for i in (0, 1)])
    g.cable(False); g.frames(300); assert g.door(0, "lobby"), "door shut again behind the player"
    return "closed with no cable and at the title screen, opened once the partner was in"

def name_selection():
    g = Game(offset=12)
    decode = lambda i: "".join(chr(c - 0x80 + 65) if 0x80 <= c < 0x9A else "?" for c in
                               iter_name(g.r(i, "wPlayerName", k) for k in range(11)))
    def pick(i, downs, typed):
        for _ in range(400): yield
        n = 0
        while not g.on_name_list(i): yield from g.tap(i, "start" if n % 2 else "a", 4, 14); n += 1
        for _ in range(30): yield
        g.shot(f"name-menu-{i}")
        for _ in range(downs): yield from g.tap(i, "down", 4, 16)
        yield from g.tap(i, "a", 4, 90)
        if typed:
            g.shot("name-typing")
            for step in typed: yield from g.tap(i, step, 4, 16)
            yield from g.tap(i, "start", 4, 60)
        while not (g.r(i, "wCoopActive") == 1 and g.r(i, "wCurMap") == 0x26): yield from g.tap(i, "a", 4, 14)
    g.do(a=pick(0, 1, None), limit=6000); a = decode(0)
    g.do(b=pick(1, 0, ["a", "right", "a", "right", "a"]), limit=6000); b = decode(1)
    assert a == "RED" and b == "ABC", (a, b)
    return f"preset name {a}, typed name {b}"
def iter_name(codes):
    for c in codes:
        if c == 0x50: return
        yield c

def starter_already_taken():
    g = Game(offset=21).start()
    g.do(a=g.choose(0, SQUIRTLE)); assert g.starter(0) == SQUIRTLE and g.r(0, "wPartyMon1Species") == SPECIES[SQUIRTLE]
    g.frames(90); g.do(b=g.to_ball(1, SQUIRTLE)); g.shot("starter-room")
    g.do(b=g.mash(1, lambda n=[0]: n.__setitem__(0, n[0] + 1) or n[0] > 40)); assert not g.starter(1)
    g.do(b=g.mash(1, lambda: g.r(1, "hWY") == 0x90, "b"))
    g.do(a=g.leave(0), b=g.path(1, (4, 9), (4, 13)))
    assert g.r(0, "wCurMap") == FIELD and g.pos(1)[1] <= 11, "player 2 left without a starter"
    g.do(b=g.path(1, (4, 9))); g.do(b=g.choose(1, BULBASAUR)); assert g.starter(1) == BULBASAUR
    return "taken ball gone, no exit without a starter, another choice works"

def both_grab_the_same(part, unplug=False, parts=4, rounds=64):
    """Both players confirm the same starter at nearly the same moment, over and over."""
    import ctypes
    g = Game(offset=17 + part).start(); wins = [0, 0]; none = 0; rnd = random.Random(part); lag = []; hits = [0]
    claim = lambda i: g.r(i, "wCoopMyPicks") & 3
    g.watch.append(lambda: hits.__setitem__(0, hits[0] + 1) if claim(0) == claim(1) == SQUIRTLE and not clash.__contains__(1) and not clash.append(1) else None)
    clash = [1]
    g.do(g.to_ball(0, SQUIRTLE), g.to_ball(1, SQUIRTLE))
    starter = g.sym["wPlayerStarter"]
    for r in range(part, rounds, parts):
        d = round((r - rounds / 2) * (2 if r % 8 else 4)); clash.clear()
        g.L.unit_run(g.p, 0, ctypes.c_double(rnd.uniform(0, 140448)))
        def ask(i): # get to the YES/NO box
            for _ in range(60):
                if g.r(i, "wCoopChoice") == SQUIRTLE and g.r(i, "wTextBoxID") == 0x14 and g.r(i, "wMenuWatchedKeys") == 3: return
                yield from g.tap(i, "a", 3, 25)
        for i in (0, 1): g.L.unit_write(g.p, i, g.sym["wTextBoxID"], 0); g.L.unit_write(g.p, i, g.sym["wCoopChoice"], 0)
        g.do(ask(0), ask(1))
        assert not g.starter(0) and not g.starter(1), "answered too early"
        def answer(i, wait):
            for _ in range(wait): yield
            yield from g.tap(i, "a", 3, 0)
        t = g.t; g.do(answer(0, max(0, d)), answer(1, max(0, -d)))
        if unplug:
            g.frames(rnd.randint(0, 150)); g.cable(False); g.frames(200); g.cable(True)
        settled = lambda: (g.starter(0) or g.starter(1)) if not unplug else g.t > t + 420 and g.linked()
        g.until(settled, 1500, "somebody gets it"); lag.append(g.t - t); g.frames(60)
        got = [bool(g.starter(i)) for i in (0, 1)]; assert sum(got) <= 1
        if sum(got): wins[got.index(True)] += 1
        else: none += 1; assert unplug, "nobody got it"
        # undo, so the same ball can be fought over again
        g.do(*[g.mash(i, lambda i=i: g.r(i, "hWY") == 0x90, "b") for i in (0, 1)])
        for i in (0, 1):
            g.L.unit_write(g.p, i, starter, 0); g.L.unit_write(g.p, i, g.sym["wPartyCount"], 0)
            g.L.unit_write(g.p, i, g.sym["wSprite04StateData2MapY"], 10 + 4)
        g.until(lambda: g.linked() and not any(g.r(i, "wCoopPartnerPicks") & 7 for i in (0, 1)), 1500, "claims cleared"); g.frames(30)
    return f"{sum(wins) + none} clashes: player 1 won {wins[0]}, player 2 won {wins[1]}" + f"; {hits[0]} with both claims in flight" + (f", cancelled {none}" if unplug else f"; settled within {seconds(max(lag))}")

def grab_then_unplug(part): return both_grab_the_same(part, unplug=True)

def mismatched_saves():
    """Two saves that own the same starter must not be let into the gym together."""
    g = Game(offset=14).start()
    g.do(a=g.choose(0, CHARMANDER)); save(g, 0)
    restart(g, 0) # a new game, without saving: player 1's old save still owns Charmander
    g.do(*[g.mash(i, lambda i=i: g.text_done(i)) for i in (0, 1)])
    g.do(b=g.choose(1, CHARMANDER)); assert g.starter(1) == CHARMANDER and not g.starter(0)
    g.frames(120); assert g.r(0, "wSprite03StateData2MapY") == 0, "the taken ball should be gone"
    g.allow_same = True; restart(g, 0, "continue_game"); g.until(g.linked, 1500, "link"); g.frames(300)
    assert g.starter(0) == CHARMANDER and not g.door(0, "lobby"), "same starters were let in"
    return "lobby door stays shut"

def field():
    """Out of the building, around the field, and back in."""
    g = Game(offset=33).start()
    g.do(g.choose(0, CHARMANDER), g.choose(1, BULBASAUR)); g.shot("starter-room-exit")
    g.do(g.leave(0), g.leave(1)); g.shot("field")
    assert [g.r(i, "wCurMap") for i in (0, 1)] == [FIELD] * 2 and g.linked()
    # the trees must hold on every side, all the way round
    seen = set()
    def explore(i):
        """Visit every tile that can be reached, depth first."""
        back = {"up": "down", "down": "up", "left": "right", "right": "left"}
        def step(k):
            p = g.pos(i); g.key(i, k, 1)
            for _ in range(24):
                yield
                if g.r(i, "wWalkCounter"): break
            g.key(i, k, 0)
            while g.r(i, "wWalkCounter"): yield
            for _ in range(3): yield
            assert g.r(i, "wCurMap") == FIELD, f"left the field at {p} going {k}"
        d = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}; trail = []; seen.add(g.pos(i)); tried = set()
        while True:
            x, y = g.pos(i)
            k = next((k for k, (a, b) in d.items() if (x + a, y + b) not in seen and (x, y, k) not in tried and (x + a, y + b) not in FIELD_DOORS.values()), None)
            if k:
                tried.add((x, y, k)); yield from step(k)
                if g.pos(i) != (x, y): seen.add(g.pos(i)); trail.append(k)
            elif trail:
                yield from step(back[trail.pop()]); assert g.pos(i) != (x, y), "blocked on the way back"
            else: return
    g.do(a=explore(0), limit=60000)
    assert all(2 <= x <= 29 and 2 <= y <= 23 for x, y in seen), "walked into the trees"
    assert seen == {p for p in g.passable(0) - set(g.warps(0)) if g.route(0, p)}, "the route finder disagrees with the game"
    assert all((x, y + 1) in seen for m, (x, y) in FIELD_DOORS.items() if m != CENTER) and (15, 6) not in seen
    for x, y in ((13, 21), (3, 13), (13, 13), (23, 13)):
        g.do(a=g.travel(0, x, y + 1)); g.do(a=g.talk(0, "up")); g.frames(90); g.shot(f"field-sign-{x}-{y}"); g.do(a=g.close(0))
    g.do(a=g.travel(0, 15, 7)); g.do(a=g.talk(0, "up")); g.frames(90); g.shot("guard"); g.do(a=g.close(0))
    for m in (0x25, 0x27, 0x28): g.do(a=g.enter(0, m)); assert g.pos(0) == (4, 15); g.do(a=g.leave(0))
    # back inside, with everything as it was
    g.do(g.enter(0), g.enter(1)); g.shot("back-inside")
    assert g.pos(0) == (4, 13) and g.door(0, "lobby") and g.door(0, "starter")
    assert g.r(0, "wSprite03StateData2MapY") == g.r(0, "wSprite05StateData2MapY") == 0 != g.r(0, "wSprite04StateData2MapY")
    g.do(g.path(0, (4, 3)), g.path(1, (4, 3))); assert g.pos(0) == g.pos(1) == (4, 3)
    g.do(g.leave(0), g.leave(1)); assert g.min_alive > 0
    # one player saves outside and restarts; the other stays out in the field
    save(g, 1); g.do(b=g.mash(1, lambda: g.r(1, "hWY") == 0x90, "b")); restart(g, 1, "continue_game"); assert g.pos(1) == (4, 3)
    g.do(b=g.mash(1, lambda: g.text_done(1))); g.do(b=g.leave(1)); assert g.r(1, "wCurMap") == FIELD
    return f"{len(seen)} tiles reachable, no way out; building re-entered; rejoined after a restart"

def see_each_other(seed):
    """Each player sees the other where they really are, moving smoothly, on both maps."""
    rnd = random.Random(seed)
    g = Game(offset=rnd.uniform(0, 60), ratio=1 + rnd.uniform(-2e-4, 2e-4), cgb=seed % 2 == 1).start()
    s8 = lambda v: v - 256 if v > 127 else v
    def shown(i): return g.r(i, "wSprite01StateData1ImageIndex") != 0xFF
    def place(i): return tuple(s8(g.r(i, f"wSprite01StateData2Map{a}")) - 4 for a in "XY")
    def pixels(i):
        """Where the partner is drawn, in map pixels."""
        out = []
        for a, base in (("X", 64), ("Y", 60)):
            own = g.r(i, f"w{a}Coord") * 16; wc = g.r(i, "wWalkCounter")
            if wc: own += s8(g.r(i, f"wSpritePlayerStateData1{a}StepVector")) * (8 - wc) * 2
            out.append((g.r(i, f"wSprite01StateData1{a}Pixels") - base + own + 128 - own % 256 + 0) % 256 - 128 + own % 256)
        return tuple(out)
    seen = [None, None]; stats = {"jump": 0, "lag": 0, "shown": 0}; tracking = [False]; behind = [0, 0]; walk = [(0, 0), (0, 0)]; gap = [1, 1]
    def track():
        """Runs every frame."""
        for i in (0, 1):
            same = g.r(0, "wCurMap") == g.r(1, "wCurMap"); a = place(i); b = g.pos(1 - i)
            if not tracking[0] or not same or not shown(i): seen[i] = None; behind[i] = 0; continue
            # A step's counter runs out just before the position changes. Between the two, pixels() is a step off.
            last, walk[i] = walk[i], (g.r(i, "wWalkCounter"), g.pos(i))
            if last[0] and not walk[i][0] and last[1] == walk[i][1]: gap[i] = 2; continue
            stats["shown"] += 1; now = pixels(i)
            if seen[i] is not None:
                d = [abs((p - q + 128) % 256 - 128) for p, q in zip(now, seen[i])]
                stats["jump"] = max(stats["jump"], max(d)); assert max(d) <= 6 * gap[i] and min(d) <= 2 * gap[i], f"partner jumped by {d} pixels at {a}"
            # (2 pixels of this may come from looking halfway through a scroll update)
            seen[i] = now; gap[i] = 1; behind[i] = behind[i] + 1 if a != b else 0
            stats["lag"] = max(stats["lag"], abs(a[0] - b[0]) + abs(a[1] - b[1]))
            assert stats["lag"] <= 2, f"partner shown at {a}, but is at {b}"
    g.watch.append(track)
    def settle():
        g.frames(60)
        for i in (0, 1):
            x, y = g.pos(i); X, Y = g.pos(1 - i)
            if g.r(0, "wCurMap") != g.r(1, "wCurMap"): assert not shown(i), "partner shown on the wrong map"; continue
            near = -4 <= X - x <= 5 and -4 <= Y - y <= 4
            assert not near or shown(i), f"partner missing: we are at {(x, y)}, they are at {(X, Y)}"
            if near:
                assert place(i) == (X, Y), f"partner shown at {place(i)}, but is at {(X, Y)}"
                assert g.r(i, "wSprite01StateData1FacingDirection") == g.r(1 - i, "wSpritePlayerStateData1FacingDirection"), "facing the wrong way"
    def wander(i, steps, box):
        for _ in range(steps):
            x, y = g.pos(i); k, dx, dy = rnd.choice([("up", 0, -1), ("down", 0, 1), ("left", -1, 0), ("right", 1, 0)]); n = rnd.randint(1, 5)
            tx = min(max(x + dx * n, box[0]), box[2]); ty = min(max(y + dy * n, box[1]), box[3])
            g.key(i, k, 1) if (tx, ty) != (x, y) else None
            for _ in range(140): # hold the key, for uninterrupted walking
                p = g.pos(i); step = (g.r(i, "wWalkCounter") > 0); ahead = (p[0] + dx * step, p[1] + dy * step)
                if ahead == (tx, ty): break
                yield
            g.key(i, k, 0)
            while g.r(i, "wWalkCounter"): yield
            for _ in range(rnd.choice([3, 3, 20])): yield
    # they start on the same tile, and can walk through each other
    settle(); assert place(0) == g.pos(1) == g.pos(0) == (4, 3); g.shot("partner-lobby")
    tracking[0] = True
    g.do(g.path(0, (4, 5), (2, 5), (2, 3)), g.path(1, (4, 5), (3, 5))); settle()
    g.do(g.path(0, (2, 5), (5, 5))); assert g.pos(0) == (5, 5), "the partner is solid"; settle(); g.do(b=g.path(1, (4, 5)))
    tracking[0] = False
    g.do(g.choose(0, CHARMANDER), g.choose(1, SQUIRTLE)); g.do(g.leave(0)); settle()
    g.do(b=g.leave(1)); settle(); g.shot("partner-field")
    tracking[0] = True; box = (4, 14, 27, 15)
    g.do(g.travel(0, 15, 14), g.travel(1, 17, 14)); settle()
    for _ in range(5): g.do(wander(0, 12, box), wander(1, 12, box)); settle()
    if seed == 0: g.do(g.path(0, (14, 14)), g.path(1, (17, 14))); g.frames(40); g.bots = [g.path(0, (14, 16)), g.path(1, (13, 14))]; g.frames(36); g.shot("partner-walking"); g.do(*g.bots); settle()
    # talk to the partner
    tracking[0] = False
    g.do(g.path(0, (14, 14)), g.path(1, (15, 14))); g.do(g.path(0, (13, 14), (14, 14))); g.do(g.tap(0, "a", 4, 60)); assert g.r(0, "hWY") == 0, "can't talk to the partner"
    g.shot("partner-talk"); g.do(b=g.path(1, (21, 14), (21, 17))); g.do(a=g.mash(0, lambda: g.r(0, "hWY") == 0x90, "b")); settle()
    # unplugging hides the partner, and they come back
    g.do(b=g.path(1, (17, 17), (17, 14))); g.cable(False); g.frames(200); assert not shown(0) and not shown(1), "a disconnected partner is still shown"
    g.cable(True); g.until(g.linked, 1500, "link"); settle(); assert shown(0) and shown(1)
    # one goes back in, then the other
    g.do(b=g.enter(1)); settle(); g.do(a=g.enter(0)); settle(); assert shown(0) and shown(1)
    assert g.min_alive >= 0
    return f"{stats['shown'] // 2} frames checked; never more than {stats['jump']} pixels per frame, nor {stats['lag']} tiles behind"

def at_area_2(seed=0, **k):
    """Both in area 2, with a Pokémon that wins easily, unless team says otherwise."""
    g = at_center(seed)
    def onward(i): yield from g.travel(i, 9, 6); yield from g.go(i, "down", AREA_2); yield from g.close(i)
    g.do(onward(0), onward(1)); [give_team(g, i, **k) for i in (0, 1)]; g.min_alive = 99; return g

def give_team(g, i, team=(("MEWTWO", 60),), stranger=False, names=False):
    from balance import mon
    poke = lambda name, off, v: g.L.unit_write(g.p, i, g.sym[name] + off, v)
    poke("wPartyCount", 0, len(team)); poke("wPartySpecies", len(team), 0xFF)
    for k, (name, level) in enumerate(team):
        s = mon(name, level, random.Random(k)); poke("wPartySpecies", k, s[0])
        for j, b in enumerate(s): poke("wPartyMon1Species", k * 44 + j, b)
        for j in range(2): poke("wPartyMon1OTID", k * 44 + j, g.r(i, "wPlayerID", j) ^ (0x55 if stranger else 0))
        for j in range(11):
            poke("wPartyMonNicks", k * 11 + j, (ord(name[j]) - 65 + 0x80 if j < len(name) else 0x50) if names else 0x50 if j else 0x80)
            poke("wPartyMonOT", k * 11 + j, g.r(i, "wPlayerName", j) if names else 0x50 if j else 0x80)

APPRENTICE_SPOT, LEADER_SPOT, SIDE_SPOT, SWITCH = (10, 3), (2, 3), (6, 3), (7, 9)
def bag(g, i): return {g.r(i, "wBagItems", 2 * k): g.r(i, "wBagItems", 2 * k + 1) for k in range(g.r(i, "wNumBagItems"))}
def event(g, i, gym, bit): return g.r(i, "wEventFlags", 0x9C0 // 8 + gym) >> bit & 1
def challenge(g, i, gym, spot, bit):
    """Go to a trainer, fight, and close whatever they say afterwards."""
    yield from g.travel(i, *spot); yield from g.talk(i, "up"); yield from g.mash(i, lambda: g.r(i, "wIsInBattle"))
    yield from g.battle(i, lambda: g.idle(i) and (event(g, i, gym, bit) or g.r(i, "wCurMap") == BUILDING))
    assert event(g, i, gym, bit), "lost"
    for _ in range(3):
        for _ in range(90): yield
        yield from g.close(i)

def switcheroo(gym):
    """A gym of area 2 as it is meant to be done: at no point does either player have to wait for a battle."""
    g = at_area_2(gym); a, b = gym % 2, 1 - gym % 2; duo = lambda x, y: g.do(*((x, y) if a == 0 else (y, x))); both = [0, 0]
    g.do(g.visit(0, gym), g.visit(1, gym)); way = lambda i, spot: g.route(i, spot) is not None; rooms = (APPRENTICE_SPOT, SIDE_SPOT, LEADER_SPOT)
    assert not any(way(i, s) for i in (0, 1) for s in rooms), "a room is open from the start"
    # nobody gets through alone
    duo(g.travel(a, *SWITCH), None); g.frames(40); assert way(a, APPRENTICE_SPOT) and way(b, APPRENTICE_SPOT) and not way(b, SIDE_SPOT)
    g.shot(f"switch-{gym}"); duo(g.travel(a, 7, 8), None); g.frames(40); assert not way(a, APPRENTICE_SPOT) and not way(b, APPRENTICE_SPOT), "still open without anyone on the switch"
    duo(g.travel(a, *SWITCH), None); duo(None, g.travel(b, *APPRENTICE_SPOT)); g.frames(40)
    assert way(a, SIDE_SPOT) and not way(a, LEADER_SPOT), "nothing to do for the first player"
    # both fight at once
    def count(): both[0] += g.r(0, "wIsInBattle") == g.r(1, "wIsInBattle") == 2
    g.watch.append(count); before = [bag(g, 0), bag(g, 1)]
    duo(challenge(g, a, gym, SIDE_SPOT, 4), challenge(g, b, gym, APPRENTICE_SPOT, 2)); assert both[0] > 100, "they never fought at the same time"
    assert all(bag(g, i) != before[i] for i in (0, 1)), "no prize"
    g.frames(60); g.do(g.close(0), g.close(1)); g.frames(60); assert way(a, LEADER_SPOT) and not way(b, LEADER_SPOT), "the leader's door"
    # and again, the other way round
    both[0] = 0; duo(g.travel(a, *LEADER_SPOT), g.travel(b, 7, 9)); g.frames(40); assert way(b, SIDE_SPOT), "nothing to do for the second player"
    n = g.r(a, "wPartyCount"); duo(challenge(g, a, gym, LEADER_SPOT, 3), challenge(g, b, gym, SIDE_SPOT, 4)); assert both[0] > 100, "they never fought at the same time"
    g.frames(60); g.do(g.close(0), g.close(1)); assert g.r(a, "wPartyCount") == n + 1 and g.r(a, "wPartySpecies", n) == AREA_2_REWARDS[gym], "no reward"
    # nothing happens twice, and everyone can leave
    after = [(bag(g, i), g.r(i, "wPartyCount")) for i in (0, 1)]
    g.do(g.leave(0), g.leave(1)); g.do(g.visit(0, gym), g.visit(1, gym)); g.frames(200); g.do(g.close(0), g.close(1))
    assert after == [(bag(g, i), g.r(i, "wPartyCount")) for i in (0, 1)] and g.min_alive > 0
    return f"both won {before} -> {[x[0] for x in after]}"

def nobody_locked_in():
    """Whoever is behind a door can get out, even if the partner leaves or the cable does."""
    g = at_area_2(3); g.do(g.visit(0, BROCK), g.visit(1, BROCK))
    g.do(a=g.travel(0, *SWITCH)); g.do(b=g.travel(1, 12, 5)); g.do(a=g.leave(0)); g.frames(60)
    assert g.route(1, (6, 14)), "locked in with the apprentice"; g.cable(False); g.frames(300); assert g.route(1, (6, 14)), "locked in without a partner"
    g.do(b=g.travel(1, 7, 10)); g.frames(60); assert not g.route(1, APPRENTICE_SPOT), "still open"
    g.cable(True); g.until(g.linked, 1500, "link"); g.do(a=g.visit(0, BROCK))
    g.do(a=g.travel(0, *SWITCH)); g.do(b=g.travel(1, *APPRENTICE_SPOT)); g.do(a=g.travel(0, 6, 5)); g.do(b=g.travel(1, 11, 5)); g.frames(60)
    assert g.route(0, (6, 14)), "locked in the middle room"; g.do(g.leave(0), g.leave(1))
    # losing in there works as anywhere else
    g.do(g.visit(0, BROCK), g.visit(1, BROCK)); g.do(a=g.travel(0, *SWITCH)); give_team(g, 1, [("RATTATA", 2)])
    def lose(): yield from g.travel(1, *APPRENTICE_SPOT); yield from g.talk(1, "up"); yield from g.battle(1, lambda: g.r(1, "wCurMap") == BUILDING and g.idle(1))
    g.do(b=lose()); g.frames(60); assert not g.flags(1) & 1 << BROCK
    return "always a way out"

def quiet(g, n=4):
    """Read all the news there is, unless in battle."""
    for _ in range(n): g.frames(90); g.do(*[None if g.r(i, "wIsInBattle") else g.close(i) for i in (0, 1)])

def hall_opens():
    """Three leaders of area 2, whoever beats them, open area 3 for both. Two don't, nor do more in area 1."""
    g = at_area_2(5); front = (18, 18)
    cheat(g, 0, WATER, 7); cheat(g, 0, SURGE, 7); cheat(g, 1, SURGE, 7); cheat(g, 1, LANCE, 7); quiet(g); assert not g.route(0, front) and not g.route(1, front), "open too early"
    g.do(a=g.travel(0, 18, 19)); g.do(a=g.talk(0, "up")); g.frames(60); g.shot("hall-guard"); g.do(a=g.close(0))
    cheat(g, 1, KOGA, 7); quiet(g); assert g.route(0, front) and g.route(1, front), "still closed"
    g.do(g.enter(0, AREA_3), g.enter(1, AREA_3)); assert g.pos(0) == g.pos(1) == (6, 31); g.do(g.leave(0), g.leave(1)); assert g.pos(0) == g.pos(1) == (18, 18)
    t = g.time(0); g.frames(120); assert g.time(0) > t; return "open to both, and the clock goes on"

BOSS_ITEMS = (0x13, 0x35, 0x13, 0x34) # Super Potion, Revive, Super Potion, Full Heal
BOSS_SWITCH, OAK_SPOT = (11, 31), (6, 3)
def boss_spot(k): return (2, 27 - 8 * k) if k < 4 else OAK_SPOT
def helper_spot(k): return (10, 27 - 8 * k)
def bosses(g, i): return (g.r(i, "wEventFlags", 0x560 // 8) | g.r(i, "wEventFlags", 0x568 // 8) << 8) >> 2 & 0x1F
def beat_bosses(g, i, bits): a = g.sym["wEventFlags"] + 0x560 // 8; g.L.unit_write(g.p, i, a, g.r(i, a) | bits << 2)
def items(g, i): return sum(bag(g, i).get(n, 0) for n in {*BOSS_ITEMS})

def at_area_3(seed=0, **k):
    g = at_area_2(seed, **k); [cheat(g, 0, gym, 7) for gym in (BROCK, SURGE, KOGA)]; quiet(g)
    g.do(g.enter(0, AREA_3), g.enter(1, AREA_3)); quiet(g, 1); g.min_alive = 99; return g

def meet(g, i, spot):
    """Walk up to a trainer and start the battle."""
    yield from g.travel(i, *spot); yield from g.talk(i, "up"); yield from g.mash(i, lambda: g.r(i, "wIsInBattle"))
def boss(g, i, k):
    yield from meet(g, i, boss_spot(k)); yield from g.battle(i, lambda: g.idle(i) and (bosses(g, i) >> k & 1 or g.pos(i)[1] >= 30)); yield from g.close(i)
    assert bosses(g, i) >> k & 1, f"lost to boss {k + 1}"
def helper(g, i, k):
    n = g.r(i, "wCoopGiftsSent"); yield from meet(g, i, helper_spot(k)); yield from g.battle(i, lambda: g.idle(i) and g.r(i, "wCoopGiftsSent") > n); yield from g.close(i)

def boss_rush(seed):
    """Area 3 as it is meant to be done, by either player first."""
    g = at_area_3(seed); a = seed % 2; way = lambda i, spot: g.route(i, spot) is not None; duo = lambda i, x, y=None: g.do(*((x, y) if i == 0 else (y, x)))
    bossy = lambda i: [k for k in range(5) if way(i, boss_spot(k))]; helps = lambda i: [k for k in range(4) if way(i, helper_spot(k))]; both = [0]
    g.watch.append(lambda: both.__setitem__(0, both[0] + (g.r(0, "wIsInBattle") == g.r(1, "wIsInBattle") == 2)))
    assert not any(bossy(i) + helps(i) for i in (0, 1)), "open from the start"; g.shot("bosses-0")
    g.do(g.travel(0, *BOSS_SWITCH), g.travel(1, *BOSS_SWITCH)); g.frames(60); assert not bossy(0) and not bossy(1), "both could go in"
    duo(a, g.travel(a, 8, 30)); g.frames(60); assert bossy(a) == [0] and not bossy(1 - a)
    for k in range(4):
        me, you = (a, 1 - a) if k % 2 == 0 else (1 - a, a)
        assert bossy(me) == [k] and not bossy(you), f"boss {k + 1}: open to {bossy(me)} and {bossy(you)}"
        duo(me, g.travel(me, *boss_spot(k))); g.frames(60); assert not bossy(you) and helps(you) == [k] and not helps(me), "nothing to do for the partner"
        both[0] = 0; n = items(g, me); duo(you, helper(g, you, k), boss(g, me, k)); assert both[0] > 100, "they never fought at the same time"
        quiet(g); hall = 29 - 8 * k; g.do(g.travel(0, 6, hall), g.travel(1, 7, hall)); g.frames(60); assert items(g, me) == n + 1, f"{n} items became {items(g, me)}"; g.shot(f"bosses-{k + 1}")
        assert bosses(g, 0) | bosses(g, 1) == (2 << k) - 1 and not bosses(g, 0) & bosses(g, 1)
    # both have to beat the last one, with the same team
    assert bossy(0) == bossy(1) == [4] and not helps(0) and not helps(1); g.do(g.travel(0, *OAK_SPOT), g.travel(1, *OAK_SPOT))
    g.frames(30); g.shot("oak"); g.do(meet(g, 0, OAK_SPOT), meet(g, 1, OAK_SPOT)); g.frames(300)
    team = lambda i: [(g.r(i, "wEnemyPartySpecies", k), g.r(i, "wEnemyMon1Level", 44 * k)) for k in range(g.r(i, "wEnemyPartyCount"))]
    assert team(0) == team(1) and len(team(0)) == 4, (team(0), team(1)); fight = lambda i: g.battle(i, lambda: g.idle(i) and bosses(g, i) >> 4 & 1)
    duo(a, fight(a)); quiet(g, 1); assert not g.r(0, "wCoopFinished") and not g.r(1, "wCoopFinished") and helps(a) == [3], "the winner can't help"
    duo(1 - a, fight(1 - a)); g.do(g.close(0), g.close(1)); g.until(lambda: g.r(0, "wCoopFinished") and g.r(1, "wCoopFinished"), 300, "the finish")
    def read(i):
        while not (g.r(i, "wCoopNews") == 23 and g.r(i, "hWY") == 0): yield from g.tap(i, "b", 4, 30)
        for _ in range(90): yield
        yield from g.tap(i, "a", 4, 90)
    g.do(read(0), read(1)); g.shot("finished"); t = g.time(0), g.time(1); quiet(g, 3); g.frames(300)
    assert t == (g.time(0), g.time(1)) and t[0] == t[1], f"the clocks show {t}, then {(g.time(0), g.time(1))}"
    assert all(g.r(i, "hWY") == 0x90 for i in (0, 1)) and g.min_alive > 0; g.do(g.leave(0), g.leave(1)); return f"finished at {t[0]}"

def gifts():
    """Items reach the partner in the middle of a battle, exactly once, whatever happens to the cable, the save or the bag."""
    g = at_area_3(4); put = lambda i, n, v: g.L.unit_write(g.p, i, g.sym[n], v); send = lambda: put(1, "wCoopGiftsSent", g.r(1, "wCoopGiftsSent") + 1)
    fill = lambda n: [g.L.unit_write(g.p, 0, g.sym["wNumBagItems"] + k, v) for k, v in enumerate([n] + [x for j in range(n) for x in (0x50 + j, 1)] + [0xFF])]
    fill(1); g.do(b=g.travel(1, *BOSS_SWITCH)); g.do(a=g.travel(0, *boss_spot(0))); g.do(b=meet(g, 1, helper_spot(0))); g.do(a=meet(g, 0, boss_spot(0)))
    menu = lambda: g.r(0, "wTileMap", 14 * 20 + 16) == 0xE1; g.do(a=g.mash(0, menu)); species = g.r(0, "wBattleMonSpecies")
    send(); send(); g.frames(120); assert items(g, 0) == 0, "arrived while choosing"
    def turn():
        """Use whatever move comes first, until the next turn."""
        g.L.unit_write(g.p, 0, g.sym["wEnemyMonHP"], 3); yield from g.tap(0, "a", 4, 40)
        while items(g, 0) < 2: yield from g.tap(0, "a", 3, 9); g.r(0, "wIsInBattle") or 1 / 0
    g.do(a=turn()); assert g.r(0, "wIsInBattle") == 2 and g.r(0, "wBattleMonSpecies") == species and bag(g, 0) == {0x50: 1, 0x13: 1, 0x35: 1}, bag(g, 0)
    g.do(a=g.battle(0, lambda: g.idle(0) and bosses(g, 0) & 1)); quiet(g, 2); assert items(g, 0) == 2 and g.r(0, "wPartyMon1Species") == species
    # a full bag: it waits
    fill(20); send(); g.frames(200); assert g.r(0, "wCoopGiftsReceived") == 2 and g.idle(0) and g.r(0, "hWY") == 0x90; fill(3); g.frames(120); g.do(a=g.close(0)); assert bag(g, 0)[0x13] == 1 and g.r(0, "wCoopGiftsReceived") == 3
    # unplugged: they come later
    g.cable(False); g.frames(200); send(); send(); g.frames(100); assert items(g, 0) == 1; g.cable(True); g.until(g.linked, 1500, "link"); quiet(g, 3); assert items(g, 0) == 3, items(g, 0)
    # after a restart, nothing comes twice
    g.do(b=g.battle(1, lambda: g.idle(1) and g.r(1, "wCoopGiftsSent") == 6)); quiet(g, 3); assert items(g, 0) == 4
    save(g, 0); g.do(a=g.close(0)); restart(g, 0, "continue_game"); g.until(g.linked, 1500, "link"); quiet(g, 4); assert items(g, 0) == 4 and g.r(0, "wCoopGiftsReceived") == 6
    # nor is anything stuck if the sender goes back to an old save
    put(1, "wCoopGiftsSent", 2); g.frames(120); assert g.r(0, "wCoopGiftsReceived") == 2 and items(g, 0) == 4; send(); quiet(g, 2); assert items(g, 0) == 5
    return "six sent, six received"

def boss_defeat():
    """Losing leads back to the hall's entrance, healed, with the gates still open, and the other player keeps helping."""
    g = at_area_3(6); beat_bosses(g, 0, 1); quiet(g); assert g.route(1, boss_spot(1)) and not g.route(0, boss_spot(1)) and g.route(0, helper_spot(1)); give_team(g, 1, [("RATTATA", 2)])
    def lose(): yield from meet(g, 1, boss_spot(1)); yield from g.battle(1, lambda: g.idle(1) and g.pos(1)[1] == 30)
    g.do(b=lose()); g.frames(60); assert g.r(1, "wCurMap") == AREA_3 and g.pos(1) == (6, 30) and g.r(1, "wPartyMon1HP", 1) == g.r(1, "wPartyMon1MaxHP", 1) and not bosses(g, 1)
    g.shot("boss-defeat"); assert g.route(1, boss_spot(1)) and g.route(0, helper_spot(1)); g.do(a=g.travel(0, 7, 29)); g.frames(40); assert g.r(1, "wSprite01StateData1ImageIndex") != 0xFF
    # nobody is locked in
    g.do(a=g.travel(0, 12, 19)); beat_bosses(g, 1, 2); g.frames(120); g.do(g.close(0), g.close(1)); assert g.route(0, (6, 30)) and not g.route(1, helper_spot(1))
    g.do(a=g.travel(0, 2, 11)); g.cable(False); g.frames(200); assert g.route(0, (6, 30)); g.do(a=g.leave(0)); g.cable(True); g.until(g.linked, 1500, "link")
    # losing elsewhere still leads to the starter building, and a restart to the lobby
    g.do(b=g.leave(1)); g.do(b=g.visit(1, SURGE)); g.do(a=g.visit(0, SURGE)); g.do(a=g.travel(0, *SWITCH)); give_team(g, 1, [("RATTATA", 2)])
    def lose2(): yield from meet(g, 1, APPRENTICE_SPOT); yield from g.battle(1, lambda: g.r(1, "wCurMap") == BUILDING and g.idle(1))
    g.do(b=lose2()); g.do(a=g.leave(0)); g.do(a=g.enter(0, AREA_3)); save(g, 0); g.do(a=g.close(0)); restart(g, 0, "continue_game"); assert g.r(0, "wCurMap") == BUILDING
    return "back at the entrance"

def timer():
    """The clocks start with the first starter, agree, survive a restart, and never go back."""
    g = Game(offset=21).start(); g.frames(300); assert g.time(0) == g.time(1) == "00:00", "started without a starter"
    g.do(a=g.choose(0, CHARMANDER)); g.frames(300); assert g.time(0) > "00:04" and g.time(1) == "00:00", (g.time(0), g.time(1))
    g.do(b=g.choose(1, SQUIRTLE)); sec = lambda i: (lambda m, s: int(m) * 60 + int(s))(*g.time(i).split(":")); worst = [0]
    def agree(): worst[0] = max(worst[0], abs(sec(0) - sec(1)))
    g.frames(60); g.watch.append(agree); t, s = g.t, sec(0); g.frames(3600); assert abs(sec(0) - s - 60) <= 1, f"{sec(0) - s} seconds in {seconds(g.t - t)}"
    digits = lambda i: [(g.r(i, "wShadowOAM", 4 * k), g.r(i, "wShadowOAM", 4 * k + 1), g.r(i, "wShadowOAM", 4 * k + 2) - 108) for k in range(35, 40)]
    want = lambda: [(16, 8 + 8 * n, 10 if c == ":" else int(c)) for n, c in enumerate(g.time(0))]
    g.until(lambda: digits(0) == want(), 20, "the digits on the screen") # we may look while they are being drawn
    for i in (0, 1): [g.L.unit_write(g.p, i, g.sym["wCoopTime"] + k, v) for k, v in enumerate((0x09, 0x58))]
    g.frames(180); assert g.time(0) in ("10:00", "10:01"), g.time(0)
    # unplugged, each goes on alone; the later one counts afterwards
    g.watch.remove(agree); g.cable(False); g.frames(200); g.L.unit_write(g.p, 1, g.sym["wCoopTime"], 0x12); g.cable(True); g.until(g.linked, 1500, "link"); g.frames(60)
    assert g.time(0) >= "12:00" and abs(sec(0) - sec(1)) <= 1, (g.time(0), g.time(1))
    before = g.time(1); save(g, 1); g.do(b=g.close(1)); g.cable(False); restart(g, 1, "continue_game"); assert before <= g.time(1) < "12:59", (before, g.time(1))
    g.cable(True); g.until(g.linked, 1500, "link"); g.frames(60); assert abs(sec(0) - sec(1)) <= 1
    for i in (0, 1): [g.L.unit_write(g.p, i, g.sym["wCoopTime"] + k, v) for k, v in enumerate((0x99, 0x57))]
    g.frames(400); assert g.time(0) == g.time(1) == "99:59", g.time(0)
    assert worst[0] <= 1; return "in step to the second"

def partners_pokemon_obey():
    """A traded Pokémon above level 10 does as it's told, without any badges."""
    g = at_area_2(7, team=[("PIKACHU", 30)], stranger=True); g.do(g.visit(0, SURGE), g.visit(1, SURGE)); g.do(a=g.travel(0, *SWITCH)); bad = []
    rows = lambda: "".join(chr(v - 0x80 + 65) if 0x80 <= v < 0x9A else chr(v - 0xA0 + 97) if 0xA0 <= v < 0xBA else " " for v in (g.r(1, "wTileMap", k) for k in range(240, 360)))
    g.watch.append(lambda: bad.append(rows()) if g.r(1, "wIsInBattle") and g.t % 8 == 0 and any(w in rows() for w in ("obey", "loafing", "orders", "turned", "nap")) else None)
    g.do(b=challenge(g, 1, SURGE, APPRENTICE_SPOT, 2)); assert not bad, bad[0]; return "no complaints"

def tall_grass():
    """Wild Pokémon appear in area 2's grass, one can be caught, and nobody can leave the area on foot."""
    g = at_area_2(9); seen = set(); ok = {p for p in g.passable(0) if g.route(0, p)}
    assert all(2 <= x <= 29 and 2 <= y <= 29 for x, y in ok) and all((x, y + 1) in ok for m, (x, y) in AREA_2_DOORS.items() if m != AREA_3), "the trees have a gap, or a door is blocked"
    [g.L.unit_write(g.p, 0, g.sym["wNumBagItems"] + k, v) for k, v in enumerate((1, 1, 9, 0xFF))] # master balls
    def hunt():
        k = 0
        while not g.r(0, "wIsInBattle"): yield from g.walk(0, 12 + k % 4, 21); k += 1
        for _ in range(400): yield
        assert g.r(0, "wIsInBattle") == 1; seen.add(g.r(0, "wEnemyMonSpecies")); assert 10 <= g.r(0, "wEnemyMonLevel") <= 16; g.shot("wild")
        yield from g.mash(0, lambda: g.r(0, "wTileMap", 14 * 20 + 16) == 0xE1) # PKMN, in the battle menu
        yield from g.tap(0, "down", 4, 20)
        for _ in range(2): yield from g.tap(0, "a", 4, 60)
        n = 0
        while g.r(0, "wIsInBattle") or not g.idle(0): yield from g.tap(0, "b" if n > 3 else "a", 4, 20); n += 1
    g.do(a=g.travel(0, 12, 22)); g.do(a=hunt()); g.frames(120); g.do(a=g.close(0)); assert g.r(0, "wPartyCount") == 2 and g.r(0, "wPartySpecies", 1) in seen, "not caught"
    assert g.linked() and g.min_alive > 0; return f"{len(ok)} tiles, caught {seen}"

def no_room():
    """With a full party and bag, prizes are lost, but the game goes on."""
    g = at_area_2(11, team=[("MEWTWO", 60)] * 6); [g.L.unit_write(g.p, 0, g.sym["wNumBagItems"] + k, v) for k, v in enumerate([20] + [x for n in range(20) for x in (0x50 + n, 1)] + [0xFF])]
    cheat(g, 1, BROCK, 1); g.frames(120); g.do(a=g.close(0)); g.do(g.visit(0, BROCK), g.visit(1, BROCK))
    g.do(a=challenge(g, 0, BROCK, LEADER_SPOT, 3)); g.do(b=g.travel(1, *SWITCH)); g.do(a=challenge(g, 0, BROCK, APPRENTICE_SPOT, 2))
    g.frames(200); g.do(a=g.close(0)); g.frames(100); assert g.r(0, "wPartyCount") == 6 and g.r(0, "wNumBagItems") == 20 and g.idle(0) and g.r(0, "hWY") == 0x90
    return "said so, once"

def switched_on_together():
    """Two units in perfect lockstep still connect once their players do different things."""
    g = Game(offset=0, ratio=1)
    def late():
        for _ in range(900): yield
        yield from g.new_game(1)
    g.bots = [g.new_game(0), late()]
    g.until(lambda: g.bots == [None, None] and g.door(0, "lobby") and g.door(1, "lobby"), 5000, "lobby doors")
    return f"lobby open after {seconds(g.t)}"

TESTS = {f.__name__: (f, ()) for f in (field, pokemon_center, save_and_continue, gate, news_arrives_mid_battle, cable_pulled_mid_battle,
                                       name_selection, lobby_waits_for_partner, starter_already_taken, mismatched_saves, switched_on_together,
                                       nobody_locked_in, hall_opens, gifts, boss_defeat, timer, partners_pokemon_obey, tall_grass, no_room)}
TESTS |= {f"switcheroo_{s}": (switcheroo, (s,)) for s in range(3, 8)}
TESTS |= {f"boss_rush_{s}": (boss_rush, (s,)) for s in range(4)}
TESTS |= {f"playthrough_{s}": (playthrough_pair, (s,)) for s in range(6)}
TESTS |= {f"blackout_{s}": (blackout, (s,)) for s in range(3)}
TESTS |= {f"trade_unplugged_{s}": (trade_unplugged, (s,)) for s in range(3)}
TESTS |= {f"trade_desk_alone_{s}": (trade_desk_alone, (s,)) for s in range(4)}
TESTS |= {f"every_gym_{s}": (every_gym, (s,)) for s in range(3)}
TESTS |= {f"find_each_other_{s}": (find_each_other, (s,)) for s in range(6)}
TESTS |= {f"lost_interrupts_{s}": (lost_interrupts, (s,)) for s in range(4)}
TESTS |= {f"cable_glitch_{s}": (cable_glitch, (s,)) for s in range(4)}
TESTS |= {f"both_grab_the_same_{s}": (both_grab_the_same, (s,)) for s in range(4)}
TESTS |= {f"grab_then_unplug_{s}": (grab_then_unplug, (s,)) for s in range(4)}
TESTS |= {f"see_each_other_{s}": (see_each_other, (s,)) for s in range(12)}
TESTS |= {f"noisy_cable_{s}": (noisy_cable, (s,)) for s in range(2)}

def run(name):
    t = time.time(); f, a = TESTS[name]; os.environ["RIG_TEST"] = name
    try: return name, True, f(*a), time.time() - t
    except Exception as e:
        return name, False, " < ".join([str(e) or type(e).__name__] + [f"{x.name}:{x.lineno}" for x in traceback.extract_tb(e.__traceback__)[::-1][:4]]), time.time() - t

if __name__ == "__main__":
    _build(); names = sys.argv[1:] or list(TESTS); bad = 0; link = []
    with ProcessPoolExecutor(8) as ex:
        for fut in as_completed([ex.submit(run, n) for n in names]):
            n, ok, msg, dt = fut.result(); bad += not ok
            if isinstance(msg, list): link += msg; msg = "worst " + seconds(max(msg))
            print(f"{'ok  ' if ok else 'FAIL'} {n} [{dt:.0f}s] {msg}", flush=True)
    if link: print(f"linking: {len(link)} attempts, median {seconds(sorted(link)[len(link)//2])}, worst {seconds(max(link))}")
    sys.exit(bool(bad))

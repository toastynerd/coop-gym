"""Scenario tests for the co-op link. Usage: python3 test_link.py [name ...]"""
import random, sys, time, traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from rig import Rig, _build

CHARMANDER, SQUIRTLE, BULBASAUR = 1, 2, 3
SPECIES = {CHARMANDER: 0xB0, SQUIRTLE: 0xB1, BULBASAUR: 0x99}
FIELD, GYM, BUILDING = 0x00, 0x25, 0x26 # maps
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
            extra = self.r(i, "wCoopPartnerLive") & ~self.flags(1 - i)
            assert not extra, f"unit {i} accepted flags its partner never sent: {extra:#x}"
            assert self.allow_same or not self.starter(0) or self.starter(0) != self.starter(1), "both players got the same starter"
            self.min_alive = min(self.min_alive, self.r(i, "wCoopAlive"))
    def flags(self, i): return self.r(i, "wEventFlags", 0x9F8 // 8) >> 1 & 3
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
        """From power-on to the gym's entrance, with a starter each."""
        self.start()
        self.do(self.choose(0, a), self.choose(1, b), what="both choose a starter")
        assert (self.starter(0), self.starter(1)) == (a, b)
        self.do(self.leave(0), self.leave(1), what="both walk out to the field")
        assert self.pos(0) == self.pos(1) == (9, 10)
        self.do(self.enter_gym(0), self.enter_gym(1), what="both enter the gym")
        self.min_alive = 99
        return self
    def go(self, i, k, to):
        """Hold a direction until another map has loaded."""
        self.key(i, k, 1)
        while self.r(i, "wCurMap") != to: yield
        self.key(i, k, 0)
        for _ in range(100): yield
    def leave(self, i):
        """From the starter room to the field."""
        yield from self.path(i, (4, 9), (4, 12))
        yield from self.go(i, "down", FIELD)
    def enter(self, i):
        yield from self.path(i, (9, 10))
        yield from self.go(i, "up", BUILDING)
    def enter_gym(self, i):
        """Nothing leads to the gym yet, so make the building's door lead there."""
        yield from self.path(i, (9, 10))
        assert self.r(i, "wWarpEntries", 3) == BUILDING
        self.L.unit_write(self.p, i, self.sym["wWarpEntries"] + 3, GYM)
        yield from self.go(i, "up", GYM)
        yield from self.path(i, (4, 18))
    def door(self, i, n):
        """True if a door is open in unit i's map."""
        y = {1: 5, 2: 2, "lobby": 3, "starter": 6}[n]
        return self.r(i, "wOverworldMap", (y + 3) * (5 + 6) + 3 + 2) in (0x05, 0x04)
    def idle(self, i):
        return not self.r(i, "wIsInBattle") and not self.r(i, "wJoyIgnore") and not self.r(i, "wRedsHouse2FCurScript")
    def type_move_first(self, i):
        """The bots always use the first move, so make that Ember, Water Gun or Vine Whip."""
        moves, pp = self.sym["wPartyMon1Moves"], self.sym["wPartyMon1PP"]
        slot = next(k for k in range(4) if self.r(i, moves + k) in (52, 55, 22))
        for a in (moves, pp):
            first, best = self.r(i, a), self.r(i, a + slot)
            self.L.unit_write(self.p, i, a, best); self.L.unit_write(self.p, i, a + slot, first)
        self.L.unit_write(self.p, i, pp, 30) # and never let it run out
    def fight(self, i, n):
        """Walk into trainer n's view, win, and return to the overworld."""
        def bot():
            self.type_move_first(i)
            won = lambda: self.flags(i) >> (n - 1) & 1
            for attempt in range(5): # the bot only uses its first move, so it may still lose
                if n == 2 and self.pos(i)[1] > 12: yield from self.path(i, (4, 16), (2, 16), (2, 12), (4, 12))
                yield from self.walk(i, 4, {1: 15, 2: 9}[n])
                for _ in range(30): yield
                yield from self.mash(i, lambda: self.idle(i) and (won() or self.pos(i) == (4, 18)))
                for _ in range(60): yield
                yield from self.mash(i, lambda: self.r(i, "hWY") == 0x90, "b") # progress is only sent once the text is closed
                if won(): break
            for _ in range(60): yield
        return bot()
    def path(self, i, *points):
        def bot():
            for x, y in points: yield from self.walk(i, x, y)
        return bot()
    def do(self, a=None, b=None, limit=12000, what="bots to finish"):
        self.bots = [a, b]
        self.until(lambda: self.bots == [None, None], limit, what)
    def pos(self, i): return self.r(i, "wXCoord"), self.r(i, "wYCoord")

def playthrough(a, b, **k):
    g = Game(**k).play(a, b)
    assert not any(g.door(i, n) for i in (0, 1) for n in (1, 2)), "doors should start closed"
    g.do(b=g.path(1, (2, 18), (2, 12), (4, 12), (4, 9)), limit=3000)
    assert g.pos(1)[1] >= 11, f"walked through a closed door: {g.pos(1)}"
    g.do(b=g.path(1, (2, 12), (2, 18)), limit=3000)
    g.bots = [g.fight(0, 1), None]
    g.until(lambda: g.flags(0) & 1, 12000, "player 1 beats trainer 1"); t = g.t
    g.until(lambda: g.r(1, "wCoopPartnerLive") & 1, 600, "player 2 hears about it"); lat = g.t - t
    g.until(lambda: g.door(1, 1), 600, "player 2's door opens"); lat2 = g.t - t
    g.shot("door-opened")
    assert not g.door(0, 1), "player 1's own door must stay closed"
    g.do(g.bots[0], g.mash(1, lambda: g.t > t + 240))
    g.do(b=g.fight(1, 1)); g.until(lambda: g.door(0, 1), 600, "player 1's first door")
    g.do(g.path(0, (2, g.pos(0)[1]), (2, 12), (4, 12), (4, 9)), g.path(1, (2, g.pos(1)[1]), (2, 12), (4, 12), (4, 9)))
    g.do(g.fight(0, 2), g.fight(1, 2), what="both beat trainer 2 at the same time")
    g.until(lambda: g.door(0, 2) and g.door(1, 2), 900, "second doors")
    g.shot("second-doors")
    ys = [g.pos(i)[1] for i in (0, 1)]
    g.do(*[g.path(i, (2, ys[i]), (2, 6), (4, 6), (4, 3)) for i in (0, 1)])
    if not g.pos(0) == g.pos(1) == (4, 3): g.shot("goal-failure")
    assert g.pos(0) == g.pos(1) == (4, 3), (g.pos(0), g.pos(1))
    g.shot("goal")
    assert g.min_alive > 0, "link dropped during play"
    return f"flag crossed in {seconds(lat)}, door open in {seconds(lat2)}; link margin never below {g.min_alive}/90 frames"

def playthrough_dmg(): return playthrough(CHARMANDER, SQUIRTLE, offset=23, ratio=1.0001)
def playthrough_color(): return playthrough(BULBASAUR, CHARMANDER, offset=51, ratio=0.9998, cgb=True)

def news_arrives_mid_battle():
    g = Game(offset=11).play()
    def enter(i):
        yield from g.walk(i, 4, 15)
        yield from g.mash(i, lambda: g.r(i, "wIsInBattle") == 2)
        for _ in range(600): yield
    g.do(b=enter(1))
    g.do(a=g.fight(0, 1))
    assert g.r(1, "wIsInBattle") == 2, "player 2 should still be in battle"
    g.until(lambda: g.r(1, "wCoopPartnerLive") & 1, 300, "news during battle")
    g.do(b=g.mash(1, lambda: g.flags(1) & 1 and g.door(1, 1)))
    assert g.min_alive > 0
    return "received mid-battle, door open afterwards"

def cable_pulled_mid_battle():
    g = Game(offset=5).play()
    g.bots = [g.fight(0, 1), None]
    g.until(lambda: g.r(0, "wIsInBattle") == 2, 3000, "battle"); g.frames(200); g.cable(False)
    g.until(lambda: g.bots[0] is None, 12000, "win while unplugged"); g.frames(300)
    assert not g.r(1, "wCoopPartnerLive") and not g.linked()
    g.cable(True); t = g.t
    g.until(lambda: g.door(1, 1), 1800, "door after reconnecting")
    return f"caught up {seconds(g.t - t)} after replugging"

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
    assert not any(g.r(i, "wCoopPartnerFlags") for i in (0, 1))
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

def blackout():
    g = Game(offset=9).play()
    def weaken():
        if g.r(0, "wIsInBattle") == 2 and g.r(0, "wBattleMonHP", 1) > 1:
            g.L.unit_write(g.p, 0, g.sym["wBattleMonHP"], 0); g.L.unit_write(g.p, 0, g.sym["wBattleMonHP"] + 1, 1)
        if g.r(0, "wIsInBattle") == 2: # and make sure it can't win by accident
            g.L.unit_write(g.p, 0, g.sym["wBattleMonAttack"], 0); g.L.unit_write(g.p, 0, g.sym["wBattleMonAttack"] + 1, 1)
    g.watch.append(weaken)
    g.bots = [g.path(0, (4, 15)), None]
    g.until(lambda: g.r(0, "wIsInBattle") == 2, 3000, "battle")
    g.bots[0] = g.mash(0, lambda: False)
    g.until(lambda: g.r(0, "wIsInBattle") == 0xFF or g.flags(0) & 1, 9000, "a result")
    assert not g.flags(0) & 1, "bot won before losing; test needs adjusting"
    g.until(lambda: g.pos(0) == (4, 18) and g.r(0, "wIsInBattle") == 0, 2000, "return to the start"); g.bots[0] = None
    g.watch.remove(weaken); g.frames(200)
    assert g.r(0, "wCurMap") == GYM and g.r(0, "wPartyMon1HP", 1) > 1 and g.linked()
    return "back at the start, healed, still linked"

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
    g.do(a=g.fight(0, 1)); g.do(b=g.mash(1, lambda: g.r(1, "wCoopDoorsShown") & 1 and g.idle(1)))
    g.frames(120); save(g, 1); g.cable(False); restart(g, 1, "continue_game")
    assert g.pos(1) == (4, 3), f"continued at {g.pos(1)}, not in the lobby"
    assert g.starter(1) == SQUIRTLE and g.r(1, "wPartyCount") == 1
    assert g.r(1, "wCoopPartnerFlags") & 1 and g.door(1, "starter"), "saved progress was lost"
    g.frames(300); assert not g.door(1, "lobby"), "lobby door opened without a partner"
    g.shot("continue-in-lobby")
    g.cable(True); g.do(b=g.mash(1, lambda: g.text_done(1)))
    g.do(b=g.leave(1)); g.do(b=g.enter_gym(1)); assert g.pos(1) == (4, 18) and g.door(1, 1), "gym progress was lost"
    save(g, 1); g.do(b=g.path(1, (4, 19))); g.do(b=g.go(1, "down", FIELD)); assert g.pos(1) == (9, 10)
    return "waited in the lobby, then walked back to the gym and out again"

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
            g.L.unit_write(g.p, i, g.sym["wSprite03StateData2MapY"], 10 + 4)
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
    g.frames(120); assert g.r(0, "wSprite02StateData2MapY") == 0, "the taken ball should be gone"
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
            k = next((k for k, (a, b) in d.items() if (x + a, y + b) not in seen and (x, y, k) not in tried and (x + a, y + b) != (9, 9)), None)
            if k:
                tried.add((x, y, k)); yield from step(k)
                if g.pos(i) != (x, y): seen.add(g.pos(i)); trail.append(k)
            elif trail:
                yield from step(back[trail.pop()]); assert g.pos(i) != (x, y), "blocked on the way back"
            else: return
    g.do(a=explore(0), limit=30000)
    assert all(2 <= x <= 17 and 2 <= y <= 15 for x, y in seen), "walked into the trees"
    g.do(a=g.path(0, (9, 11), (7, 11), (7, 10))); g.do(a=g.tap(0, "up", 4, 20)); g.do(a=g.tap(0, "a", 4, 90))
    assert g.r(0, "hWY") == 0, "the sign says nothing"
    g.shot("field-sign"); g.do(a=g.mash(0, lambda: g.r(0, "hWY") == 0x90, "b")); g.do(a=g.path(0, (7, 11), (9, 11)))
    # back inside, with everything as it was
    g.do(g.enter(0), g.enter(1)); g.shot("back-inside")
    assert g.pos(0) == (4, 13) and g.door(0, "lobby") and g.door(0, "starter")
    assert g.r(0, "wSprite02StateData2MapY") == g.r(0, "wSprite04StateData2MapY") == 0 != g.r(0, "wSprite03StateData2MapY")
    g.do(g.path(0, (4, 3)), g.path(1, (4, 3))); assert g.pos(0) == g.pos(1) == (4, 3)
    g.do(g.leave(0), g.leave(1)); assert g.min_alive > 0
    # one player saves outside and restarts; the other stays out in the field
    save(g, 1); g.do(b=g.mash(1, lambda: g.r(1, "hWY") == 0x90, "b")); restart(g, 1, "continue_game"); assert g.pos(1) == (4, 3)
    g.do(b=g.mash(1, lambda: g.text_done(1))); g.do(b=g.leave(1)); assert g.r(1, "wCurMap") == FIELD
    return f"{len(seen)} tiles reachable, no way out; building re-entered; rejoined after a restart"

TESTS = {f.__name__: (f, ()) for f in (playthrough_dmg, playthrough_color, name_selection,
                                       lobby_waits_for_partner, starter_already_taken, mismatched_saves, field, news_arrives_mid_battle,
                                       cable_pulled_mid_battle, blackout, save_and_continue)}
TESTS |= {f"find_each_other_{s}": (find_each_other, (s,)) for s in range(6)}
TESTS |= {f"lost_interrupts_{s}": (lost_interrupts, (s,)) for s in range(4)}
TESTS |= {f"cable_glitch_{s}": (cable_glitch, (s,)) for s in range(4)}
TESTS |= {f"both_grab_the_same_{s}": (both_grab_the_same, (s,)) for s in range(4)}
TESTS |= {f"grab_then_unplug_{s}": (grab_then_unplug, (s,)) for s in range(4)}
TESTS |= {f"noisy_cable_{s}": (noisy_cable, (s,)) for s in range(2)}

def run(name):
    t = time.time(); f, a = TESTS[name]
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

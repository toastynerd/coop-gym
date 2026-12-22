"""Scenario tests for the co-op link. Usage: python3 test_link.py [name ...]"""
import random, sys, time, traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from rig import Rig, _build

def seconds(frames): return f"{frames / 59.73:.2f}s"

class Game(Rig):
    """A Rig that always checks that nobody believes in progress that never happened."""
    def __init__(self, **k):
        super().__init__(**k)
        self.started = False; self.min_alive = 99
        self.watch.append(self.check)
    def check(self):
        if not self.started: return
        for i in (0, 1):
            extra = self.r(i, "wCoopPartnerLive") & ~self.flags(1 - i)
            assert not extra, f"unit {i} accepted flags its partner never sent: {extra:#x}"
            self.min_alive = min(self.min_alive, self.r(i, "wCoopAlive"))
    def flags(self, i): return self.r(i, "wEventFlags", 0x9F8 // 8) >> 1 & 3
    def linked(self): return all(self.r(i, "wCoopAlive") for i in (0, 1)) and self.r(0, "wCoopRole") != self.r(1, "wCoopRole")
    def start(self, link=True):
        self.bots = [self.new_game(0), self.new_game(1)]
        self.until(lambda: self.bots == [None, None], 3000, "both players in the arena")
        self.started = True
        if link: self.until(self.linked, 1200, "link up")
        self.min_alive = 99
        return self
    def door(self, i, n):
        """True if door n (1 or 2) is open in unit i's map."""
        y = {1: 5, 2: 2}[n]
        return self.r(i, "wOverworldMap", (y + 3) * (5 + 6) + 3 + 2) == 0x05
    def idle(self, i):
        return not self.r(i, "wIsInBattle") and not self.r(i, "wJoyIgnore") and not self.r(i, "wRedsHouse2FCurScript")
    def fight(self, i, n):
        """Walk into trainer n's view, win, and return to the overworld."""
        def bot():
            yield from self.walk(i, 4, {1: 15, 2: 9}[n])
            for _ in range(30): yield
            yield from self.mash(i, lambda: self.flags(i) >> (n - 1) & 1 and self.idle(i))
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

def playthrough(**k):
    g = Game(**k).start()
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

def playthrough_dmg(): return playthrough(offset=23, ratio=1.0001)
def playthrough_color(): return playthrough(offset=51, ratio=0.9998, cgb=True)

def news_arrives_mid_battle():
    g = Game(offset=11).start()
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
    g = Game(offset=5).start()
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
    g = Game(offset=9).start()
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
    assert g.r(0, "wCurMap") == 0x26 and g.r(0, "wPartyMon1HP", 1) > 1 and g.linked()
    return "back at the start, healed, still linked"

def save_and_reset():
    g = Game(offset=9).start()
    g.do(a=g.fight(0, 1)); g.do(b=g.mash(1, lambda: g.r(1, "wCoopDoorsShown") & 1 and g.idle(1)))
    g.frames(120)
    def save():
        yield from g.mash(1, lambda: False, "b") if False else iter(())
        for _ in range(4): yield from g.tap(1, "b")
        yield from g.tap(1, "start", 4, 40)
        for _ in range(3): yield from g.tap(1, "down", 4, 12)
        for _ in range(12): yield from g.tap(1, "a", 4, 40)
        for _ in range(60): yield
    g.do(b=save()); g.cable(False)
    g.started = False; g.reset(1); g.do(b=g.new_game(1), limit=3000)
    g.started = True
    assert g.r(1, "wCoopPartnerFlags") & 1 and g.door(1, 1), "saved partner progress was lost"
    g.cable(True); g.until(g.linked, 1800, "relink after reset")
    return "partner progress survived a power cycle without the cable"

TESTS = {f.__name__: (f, ()) for f in (playthrough_dmg, playthrough_color, news_arrives_mid_battle,
                                       cable_pulled_mid_battle, blackout, save_and_reset)}
TESTS |= {f"find_each_other_{s}": (find_each_other, (s,)) for s in range(6)}
TESTS |= {f"lost_interrupts_{s}": (lost_interrupts, (s,)) for s in range(4)}
TESTS |= {f"cable_glitch_{s}": (cable_glitch, (s,)) for s in range(4)}
TESTS |= {f"noisy_cable_{s}": (noisy_cable, (s,)) for s in range(2)}

def run(name):
    t = time.time(); f, a = TESTS[name]
    try: return name, True, f(*a), time.time() - t
    except Exception as e:
        return name, False, "".join(traceback.format_exception(e)[-3:]), time.time() - t

if __name__ == "__main__":
    _build(); names = sys.argv[1:] or list(TESTS); bad = 0; link = []
    with ProcessPoolExecutor(8) as ex:
        for fut in as_completed([ex.submit(run, n) for n in names]):
            n, ok, msg, dt = fut.result(); bad += not ok
            if isinstance(msg, list): link += msg; msg = "worst " + seconds(max(msg))
            print(f"{'ok  ' if ok else 'FAIL'} {n} [{dt:.0f}s] {msg}", flush=True)
    if link: print(f"linking: {len(link)} attempts, median {seconds(sorted(link)[len(link)//2])}, worst {seconds(max(link))}")
    sys.exit(bool(bad))

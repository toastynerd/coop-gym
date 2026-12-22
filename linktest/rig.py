"""Drive two linked Game Boys from Python."""
import ctypes as C, os, struct, subprocess, zlib
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SB = f"{ROOT}/vendor/sameboy"
OUT = f"{ROOT}/build/linktest"
LIB = f"{OUT}/librig.dylib"
FRAME = 70224 * 2  # SameBoy counts in 8 MHz units
KEYS = dict(right=0, left=1, up=2, down=3, a=4, b=5, select=6, start=7)

def _build():
    src = f"{HERE}/shim.c"
    if os.path.exists(LIB) and os.path.getmtime(LIB) > os.path.getmtime(src): return
    os.makedirs(OUT, exist_ok=True)
    subprocess.check_call(["clang", "-O2", "-w", "-shared", "-fPIC", "-std=gnu11", f"-I{SB}/Core", src,
                           f"{SB}/build/lib/libsameboy.a", "-o", LIB])

def _symbols(path):
    out = {}
    for line in open(path or f"{ROOT}/vendor/pokered/pokered.sym"):
        p = line.split(";")[0].split()
        if len(p) == 2 and ":" in p[0]: out[p[1]] = int(p[0].split(":")[1], 16)
    return out

class Rig:
    def __init__(self, cgb=False, offset=0, ratio=1.0, cable=True, rom=None, sym=None):
        _build()
        L = self.L = C.CDLL(LIB)
        L.pair_new.restype = C.c_void_p
        L.pair_collisions.restype = L.unit_bits.restype = C.c_ulong
        L.unit_pixels.restype = C.POINTER(C.c_uint32)
        self.p = C.c_void_p(L.pair_new((rom or f"{ROOT}/build/coop.gb").encode(),
                            f"{SB}/build/bin/BootROMs/{'cgb' if cgb else 'dmg'}_boot.bin".encode(), int(cgb)))
        assert self.p.value, "could not load ROM"
        L.pair_ratio(self.p, C.c_double(ratio)); L.pair_cable(self.p, int(cable))
        self.sym = _symbols(sym); self.t = 0; self.bots = [None, None]; self.watch = []
        L.pair_render(self.p, 0)
        if offset: L.unit_run(self.p, 0, C.c_double(offset * FRAME))
    def close(self): self.L.pair_free(self.p)
    def frames(self, n=1):
        for _ in range(int(n)):
            for i, b in enumerate(self.bots):
                if b:
                    try: next(b)
                    except StopIteration: self.bots[i] = None
            self.L.pair_run(self.p, C.c_double(FRAME)); self.t += 1
            for w in self.watch: w()
    def cable(self, on): self.L.pair_cable(self.p, int(on))
    def key(self, i, k, d): self.L.unit_key(self.p, i, KEYS[k], int(d))
    def r(self, i, name, off=0): return self.L.unit_read(self.p, i, (self.sym[name] if isinstance(name, str) else name) + off)
    def snapshot(self, i, path): assert not self.L.unit_save_state(self.p, i, path.encode()), f"could not write {path}"
    def reset(self, i): self.L.unit_reset(self.p, i)
    def until(self, cond, limit, what):
        for _ in range(limit):
            if cond(): return
            self.frames()
        name = os.environ.get("RIG_TEST", ""); self.shot(f"failure-{name}")
        state = [{k: hex(self.r(i, k)) for k in ("wCurMap", "wXCoord", "wYCoord", "wIsInBattle", "wJoyIgnore", "hWY", "wPartyCount")} for i in (0, 1)]
        raise AssertionError(f"timed out waiting for: {what} (see build/linktest/failure-{name}.png) {state}")
    def shot(self, name):
        self.L.pair_render(self.p, 1) # run on for two frames, without the bots
        for _ in range(2): self.L.pair_run(self.p, C.c_double(FRAME))
        self.L.pair_render(self.p, 0)
        rows = []
        px = [self.L.unit_pixels(self.p, i) for i in (0, 1)]
        for y in range(144):
            row = bytearray(b"\0")
            for i in (0, 1):
                for x in range(160):
                    v = px[i][y * 160 + x]; row += bytes((v >> 16 & 255, v >> 8 & 255, v & 255)) * 2
                if i == 0: row += b"\xff\0\0" * 8
            rows += [bytes(row)] * 2
        ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
        path = f"{OUT}/{name}.png"
        open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 648, 288, 8, 2, 0, 0, 0))
                               + ch(b"IDAT", zlib.compress(b"".join(rows))) + ch(b"IEND", b""))
        return path

    # --- bots: generators advanced once per frame ---
    def tap(self, i, k, hold=4, gap=8):
        self.key(i, k, 1)
        for _ in range(hold): yield
        self.key(i, k, 0)
        for _ in range(gap): yield
    def new_game(self, i):
        """From power-on to standing in the lobby. Moves down first, so NEW GAME is chosen even with a save."""
        yield from self._enter(i, new=True)
    def on_name_list(self, i): # "NEW NAME" at the top of a menu, as opposed to "NEW GAME"
        return self.r(i, "wTileMap", 42) == 0x8D and self.r(i, "wTileMap", 46) == 0x8D
    def continue_game(self, i):
        yield from self._enter(i, new=False)
    def _enter(self, i, new):
        n = 0
        for _ in range(400): yield # boot ROM; RAM is random until the game clears it
        while not (self.r(i, "wCoopActive") == 1 and self.r(i, "wCurMap") == 0x26):
            on_menu = self.r(i, "wSaveFileStatus") == 2 and self.r(i, "wMaxMenuItem") == 2 and self.r(i, "wTileMap", 42) == 0x82
            if new and on_menu and not self.r(i, "wCurrentMenuItem"): yield from self.tap(i, "down", 4, 12)
            elif new and on_menu: yield from self.tap(i, "a", 4, 12)
            elif self.on_name_list(i): # take the first preset name
                yield from self.tap(i, "a" if self.r(i, "wCurrentMenuItem") else "down", 4, 12)
            else: yield from self.tap(i, "start" if n % 2 else "a", 4, 12)
            n += 1
        for _ in range(60): yield
    def mash(self, i, stop, k="a"):
        while not stop(): yield from self.tap(i, k, 3, 9)
    def walk(self, i, x, y):
        """Walk to a tile: vertical first, then horizontal. Presses A if something interrupts."""
        stuck = 0
        while (pos := (self.r(i, "wXCoord"), self.r(i, "wYCoord"))) != (x, y):
            if self.r(i, "wIsInBattle"): return
            k = ("down" if y > pos[1] else "up") if y != pos[1] else ("right" if x > pos[0] else "left")
            self.key(i, k, 1)
            for _ in range(20): # let go as soon as the step starts, so we never take two
                yield
                if self.r(i, "wWalkCounter"): break
            self.key(i, k, 0)
            for _ in range(40):
                yield
                if not self.r(i, "wWalkCounter"): break
            for _ in range(4): yield
            if (self.r(i, "wXCoord"), self.r(i, "wYCoord")) == pos:
                stuck += 1; yield from self.tap(i, "a")
                if stuck > 40: return
            else: stuck = 0

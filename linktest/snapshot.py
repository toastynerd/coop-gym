"""Make the snapshots that ./play.sh --gyms, --area2 and --area3 start from: both players outside, linked,
with a starter each and the game saved. In area 2 they also have the reward of a gym each,
and in area 3 a team like the one they might have by then, and some items.
Usage: python3 snapshot.py gyms|area2|area3 dmg|cgb STARTER1 STARTER2 FILE1 FILE2"""
import sys
from test_link import AREA_2, AREA_3, BROCK, BULBASAUR, CENTER, CHARMANDER, FIELD, KOGA, SABRINA, SQUIRTLE, TARGET, Game, cheat, give_team, save

place, boot, *names, file1, file2 = sys.argv[1:]
starters = [dict(charmander=CHARMANDER, squirtle=SQUIRTLE, bulbasaur=BULBASAUR)[n] for n in names]
g = Game(offset=7.3, cgb=boot == "cgb").play(*starters)
def settle():
    for _ in range(3): g.frames(90); g.do(g.close(0), g.close(1))
if place != "gyms":
    for i in (0, 1): cheat(g, i, TARGET[starters[i]], 3)
    settle(); g.do(*[g.visit(i, TARGET[starters[i]]) for i in (0, 1)]); settle()
    g.do(g.leave(0), g.leave(1)); g.do(g.enter(0, CENTER), g.enter(1, CENTER))
    def onward(i): yield from g.travel(i, 9, 6); yield from g.go(i, "down", AREA_2)
    g.do(onward(0), onward(1)); settle(); assert g.r(0, "wPartyCount") == g.r(1, "wPartyCount") == 2
if place == "area3":
    mons = [[("GEODUDE", 18), ("DROWZEE", 18)], [("GASTLY", 18), ("SANDSHREW", 17)]]; first = dict(charmander="VULPIX", squirtle="POLIWAG", bulbasaur="BELLSPROUT")
    for i in (0, 1):
        for gym in (BROCK, KOGA, SABRINA): cheat(g, i, gym, 7 if i == 0 else 5)
        give_team(g, i, [(names[i].upper(), 20), (first[names[1 - i]], 18), *mons[i]], names=True)
        for k, v in enumerate((3, 0x13, 3, 0x35, 1, 0x34, 1, 0xFF)): g.L.unit_write(g.p, i, g.sym["wNumBagItems"] + k, v)
    for _ in range(3): settle()
    g.do(g.enter(0, AREA_3), g.enter(1, AREA_3)); settle()
for i in (0, 1): save(g, i)
settle()
assert g.linked() and all(g.r(i, "wCurMap") == dict(gyms=FIELD, area2=AREA_2, area3=AREA_3)[place] and g.r(i, "wSaveFileStatus") == 2 for i in (0, 1))
g.shot("snapshot")
for i, f in enumerate((file1, file2)): g.snapshot(i, f)

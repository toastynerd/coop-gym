"""Make the snapshots that ./play.sh --gyms starts from: both players in the first area, linked,
with a starter each and the game saved. Usage: python3 snapshot.py dmg|cgb STARTER1 STARTER2 FILE1 FILE2"""
import sys
from test_link import BULBASAUR, CHARMANDER, FIELD, SQUIRTLE, Game, save

boot, *names, file1, file2 = sys.argv[1:]
a, b = (dict(charmander=CHARMANDER, squirtle=SQUIRTLE, bulbasaur=BULBASAUR)[n] for n in names)
g = Game(offset=7.3, cgb=boot == "cgb").play(a, b)
for i in (0, 1): save(g, i)
g.do(g.close(0), g.close(1)); g.frames(60)
assert g.linked() and all(g.r(i, "wCurMap") == FIELD and g.r(i, "wSaveFileStatus") == 2 for i in (0, 1))
g.shot("snapshot")
for i, f in enumerate((file1, file2)): g.snapshot(i, f)

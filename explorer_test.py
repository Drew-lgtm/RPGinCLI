"""Checks for explorer.py: generated floors are solvable, and a bot can play whole runs.

Usage: python explorer_test.py [floors to generate] [runs to play]
"""
import builtins
import collections
import io
import os
import random
import sys
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DROWNED_CROWN_TEST"] = "1"  # never touch the real achievements file
import drowned_crown as dc  # noqa: E402
import explorer as ex  # noqa: E402

dc.NO_COLOR = True
ex.SAVE = os.path.join(os.path.dirname(ex.SAVE), "explorer-test-save.json")


def check_floors(n):
    for seed in range(n):
        rng = random.Random(seed)
        for num in (1, 2, 3, 4):
            f = ex.make_floor(num, rng)
            g = f.grid
            cells = {c: g[c[1]][c[0]] for c in ((x, y) for y in range(ex.H) for x in range(ex.W))}
            stairs = [c for c, t in cells.items() if t == ">"]
            assert len(stairs) == 1, (seed, num, "stairs")
            reach = ex.bfs(g, f.start, lambda t: t not in "#~")
            assert stairs[0] in reach, (seed, num, "stairs unreachable")
            for c, t in cells.items():
                if t in "$!=k&?" and (c not in reach and c not in f.vault and t != "="):
                    raise AssertionError((seed, num, "unreachable item", t, c))
            keys = [c for c, t in cells.items() if t == "k"]
            if any(t == "L" for t in cells.values()):
                free = ex.bfs(g, f.start, lambda t: t not in "#~%L")
                assert keys and all(k in free for k in keys), (seed, num, "key behind its own door")
            for m in f.mobs:
                assert g[m.y][m.x] != "#" and (m.x, m.y) != f.start, (seed, num, "mob placement")
    boss = ex.make_boss_floor()
    assert ex.bfs(boss.grid, boss.start, lambda t: t not in "#~")[(53, 7)] >= 0
    print(f"floors ok ({n * 4} generated)")


def make_input(rng, state):
    def fake(prompt=""):
        if "name" in prompt:
            return "Bot"
        if "answer" in prompt:
            return "river"
        if "[1-" not in prompt:
            return ""
        n = int(prompt.split("[1-")[1].split("]")[0])
        g = state["g"]
        if prompt.startswith("Action"):
            p = g.player
            if p.hp < p.max_hp * 0.4 and g.inv.get("potion", 0):
                return "3"
            return "2" if p.focus >= 2 and rng.random() < 0.6 else "1"
        if prompt.startswith("Item"):
            return "1" if g.inv.get("potion", 0) else str(n)
        if prompt.startswith("Points"):
            return "13"
        if prompt.startswith("Ready"):
            return "1"
        return str(rng.randint(1, n))
    return fake


def bot_key(run, rng):
    if run.confirming:
        return "y"
    g = run.g
    if (g.player.hp < g.player.max_hp * 0.45 or (g.companion and g.companion.hp < g.companion.max_hp * 0.3)) \
            and g.inv.get("potion", 0):
        return "h"
    grid = run.f.grid
    goal = None
    for y in range(ex.H):
        for x in range(ex.W):
            if grid[y][x] in ">*":
                goal = (x, y)
    if goal is None:
        goal = next(((m.x, m.y) for m in run.f.mobs if m.kind == "morvane"), None)
    if goal is None:
        return "."
    dist = ex.bfs(grid, goal, lambda t: t not in "#~")
    here = (run.px, run.py)
    best = None
    for key, (dx, dy) in (("d", (1, 0)), ("a", (-1, 0)), ("s", (0, 1)), ("w", (0, -1))):
        c = (here[0] + dx, here[1] + dy)
        if c in dist and (best is None or dist[c] < dist[best[1]]):
            best = (key, c)
    return best[0] if best else "."


def play(seed, diff, start_floor=1):
    rng = random.Random(seed)
    random.seed(seed)
    state = {"g": None}
    g = dc.Game()
    g.player = dc.Unit("Bot", dc.S(14, 14, 14, 12, 12, 12), 30, 15, ["Sword", "1d8", "STR"], max_focus=5,
                       abilities=["searing", "cinder"], tags=[])
    cls = rng.choice(list(dc.CLASSES))
    c = dc.CLASSES[cls]
    g.player.cls, g.player.origin, g.player.background = cls, "Human", "Soldier"
    g.player.skills = ["athletics", "perception"]
    g.player.abilities = list(c["abilities"][1]) if c["abilities"] else ["searing", "cinder"]
    g.player.weapon = c["weapon"] or ["Sword", "1d8", "STR"]
    g.difficulty = diff
    g.inv["potion"] = 3
    g.player.hp = g.player.max_hp = 30
    g.player.base_ac = c["ac"]
    state["g"] = g
    if rng.random() < 0.7:
        with redirect_stdout(io.StringIO()):
            g.recruit(rng.choice(["mira", "tolm", "grik"]))
    run = ex.Run(g, start_floor, seed=seed)
    steps = {"n": 0}

    def key():
        steps["n"] += 1
        if steps["n"] > 6000:
            raise RuntimeError("bot is stuck")
        return bot_key(run, rng)

    run.key = key
    fake_input = make_input(rng, state)
    old_input = builtins.input
    builtins.input = fake_input
    buf = io.StringIO()
    out = "won"
    try:
        with redirect_stdout(buf):
            run.play()
        out = run.done or "quit"
    except dc.GameOver:
        out = f"died on floor {run.floor}"
    finally:
        builtins.input = old_input
    return out


if __name__ == "__main__":
    check_floors(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    for diff in ("story", "normal", "tactician"):
        res = collections.Counter(play(s, diff) for s in range(runs))
        print(f"{diff:<10} {dict(sorted(res.items()))}")
    for p in (ex.SAVE,):
        if os.path.exists(p):
            os.remove(p)

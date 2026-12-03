"""Bot runs of the Endless Depths: no crashes, sensible depth reached, save/continue works.

Usage: python endless_test.py [runs per difficulty]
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

HERE = os.path.dirname(os.path.abspath(__file__))
dc.NO_COLOR = True
dc.ENDLESS_SAVE = os.path.join(HERE, "endless-test-save.json")
dc.ENDLESS_BEST = os.path.join(HERE, "endless-test-best.json")
dc.SAVE_FILE = os.path.join(HERE, "endless-test-story.json")
MAX_DEPTH = 60


class Stop(Exception):
    pass


def bot(rng, state, diff):
    lines = []

    def pr(*a, **k):
        lines.append(" ".join(map(str, a)))

    def inp(prompt=""):
        seen = list(lines)
        lines.clear()
        if "name" in prompt:
            return "Bot"
        if "[1-" not in prompt:
            return ""
        n = int(prompt.split("[1-")[1].split("]")[0])
        opts = [l.strip() for l in seen if l.strip()[:2].rstrip(".").isdigit()][-n:]
        g = state.get("g")
        if any("Tactician" in o for o in opts):
            return str(diff)
        if g and g.player:
            p = g.player
            st = g.flags.get("endless", {})
            if st.get("depth", 0) >= MAX_DEPTH:
                raise Stop()
            if prompt.startswith("Action"):
                if p.hp < p.max_hp * 0.4 and g.inv.get("potion", 0):
                    return "3"
                return "2" if p.focus >= 3 and rng.random() < 0.6 else "1"
            if prompt.startswith("Item"):
                return "1" if g.inv.get("potion", 0) else str(n)
            if prompt.startswith(("Ability", "Target")):
                return str(rng.randint(1, max(1, n - 1)))
            if prompt.startswith("Ally"):
                return "1"
            for i, o in enumerate(opts):
                if "Make camp" in o and p.hp < p.max_hp * 0.5:
                    return str(i + 1)
            for i, o in enumerate(opts):
                if o.split(". ", 1)[-1].startswith("Go deeper"):
                    return str(i + 1)
        if prompt.startswith("Points"):
            return "13"
        if prompt.startswith("Ready"):
            return "1"
        return str(rng.randint(1, n))

    return pr, inp


def play(seed, diff, game=None):
    rng = random.Random(seed)
    random.seed(seed)
    state = {}
    orig_init = dc.Game.__init__

    def init(self):
        orig_init(self)
        state["g"] = self

    dc.Game.__init__ = init
    if game:
        state["g"] = game
    pr, inp = bot(rng, state, diff)
    old = builtins.print, builtins.input
    builtins.print, builtins.input = pr, inp
    try:
        try:
            dc.start_endless(game)
        except Stop:
            pass
    finally:
        builtins.print, builtins.input = old
        dc.Game.__init__ = orig_init
    g = state["g"]
    return g.flags["endless"]["depth"], g


if __name__ == "__main__":
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    for p in (dc.ENDLESS_BEST, dc.ENDLESS_SAVE):
        if os.path.exists(p):
            os.remove(p)
    for diff, name in ((1, "story"), (2, "normal"), (3, "tactician")):
        depths = [play(s, diff)[0] for s in range(runs)]
        print(f"{name:<10} depth reached: median {sorted(depths)[len(depths) // 2]}, "
              f"min {min(depths)}, max {max(depths)}")

    # the board keeps the five deepest runs
    best = dc.endless_scores()
    assert 1 <= len(best) <= 5 and best == sorted(best, key=lambda s: -s["depth"]), best

    # a story hero can carry on into the depths (level 5, paragon levels)
    g = dc.Game()
    g.player = dc.Unit("Veteran", dc.S(16, 14, 14, 10, 12, 10), 60, 17, ["Ember greatsword", "2d6", "STR"],
                       max_focus=8, abilities=["searing", "cinder", "inferno", "phoenix"], level=5, xp=700)
    g.player.cls, g.player.origin, g.player.background = "Ashblade", "Human", "Soldier"
    g.player.skills = ["athletics", "intimidation"]
    with redirect_stdout(io.StringIO()):
        g.recruit("mira")
    depth, g = play(99, 2, game=g)
    assert g.flags.get("paragon", 0) >= 1, "no Paragon level reached"
    print(f"story hero carried on to depth {depth}, Paragon {g.flags['paragon']}")

    # save + continue: the room you were in starts again
    g = dc.Game()
    g.player = dc.Unit("Saver", dc.S(14, 14, 14, 10, 12, 10), 30, 15, ["Sword", "1d8", "STR"], max_focus=5,
                       abilities=["searing"])
    g.player.cls, g.player.origin, g.player.background = "Ashblade", "Human", "Soldier"
    g.flags["endless"] = {"depth": 7, "supplies": 2}
    g.save(dc.ENDLESS_SAVE)
    loaded = dc.Game.load(dc.ENDLESS_SAVE)
    assert loaded.flags["endless"] == {"depth": 7, "supplies": 2} and loaded.player.name == "Saver"
    print("save/continue ok")
    for p in (dc.ENDLESS_BEST, dc.ENDLESS_SAVE, dc.SAVE_FILE):
        if os.path.exists(p):
            os.remove(p)
    print("endless ok")

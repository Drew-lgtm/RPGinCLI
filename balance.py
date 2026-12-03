"""Balance check: a simple sensible bot plays full games on each difficulty.

Usage: python balance.py [games per difficulty]
"""
import builtins
import collections
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DROWNED_CROWN_TEST"] = "1"  # never touch the real achievements file
import drowned_crown as dc  # noqa: E402

dc.NO_COLOR = True
dc.SAVE_FILE = os.path.join(os.path.dirname(dc.SAVE_FILE), "balance-save.json")


def run(seed, diff):
    random.seed(seed)
    rng = random.Random(seed)
    lines = []
    game = [None]

    def pr(*a, **k):
        lines.append(" ".join(map(str, a)))

    def inp(prompt=""):
        seen = list(lines)
        lines.clear()
        if "name" in prompt:
            return "Bot"
        if "answer" in prompt:
            return "river"
        if "[1-" not in prompt:
            return ""
        n = int(prompt.split("[1-")[1].split("]")[0])
        opts = [l.strip() for l in seen if l.strip()[:2].rstrip(".").isdigit()][-n:]
        if any("Tactician" in o for o in opts):
            return str(diff)
        g = game[0]
        if prompt.startswith("Action"):
            p = g.player
            if p.hp < p.max_hp * 0.4 and g.inv.get("potion", 0):
                return "3"
            if p.focus >= 2 and rng.random() < 0.6:
                return "2"
            return "1"
        if prompt.startswith("Item"):
            for i, o in enumerate(opts):
                if "Healing" in o:
                    return str(i + 1)
            return str(n)
        if prompt.startswith(("Ability", "Target")):
            return str(rng.randint(1, max(1, n - 1)))
        if prompt.startswith("Ally"):
            return "1"
        if prompt.startswith(("Ready", "Points")):
            return "1" if prompt.startswith("Ready") else "13"
        for i, o in enumerate(opts):
            if any(w in o for w in ("Set out", "Descend", "Travel with me", "Come with me")):
                if "Set out" in o and g.companion is None:
                    continue
                return str(i + 1)
        return str(rng.randint(1, n))

    orig_init = dc.Game.__init__

    def init(self):
        orig_init(self)
        game[0] = self

    dc.Game.__init__ = init
    rp, ri = builtins.print, builtins.input
    builtins.print, builtins.input = pr, inp
    out = "won"
    try:
        g = dc.Game()
        g.create_character()
        g.play()
    except dc.GameOver:
        out = "died in chapter %d" % (game[0].chapter + 1)
    finally:
        builtins.print, builtins.input = rp, ri
        dc.Game.__init__ = orig_init
    return out, game[0].player.cls


if __name__ == "__main__":
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    for diff, name in ((1, "story"), (2, "normal"), (3, "tactician")):
        res = collections.Counter()
        by_class = collections.Counter()
        for s in range(games):
            out, cls = run(s, diff)
            res[out] += 1
            by_class[(cls, out == "won")] += 1
        wins = {c: f"{by_class[(c, True)]}/{by_class[(c, True)] + by_class[(c, False)]}" for c in dc.CLASSES}
        print(f"{name:<10} {dict(sorted(res.items()))}")
        print(f"{'':<10} wins by class: {wins}")
    if os.path.exists(dc.SAVE_FILE):
        os.remove(dc.SAVE_FILE)

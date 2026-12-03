"""Automated smoke test: plays many full games with random choices and checks nothing crashes."""
import builtins
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DROWNED_CROWN_TEST"] = "1"  # never touch the real achievements file
import drowned_crown as dc  # noqa: E402

dc.SAVE_FILE = os.path.join(os.path.dirname(dc.SAVE_FILE), "playtest-save.json")


def run(seed):
    random.seed(seed)
    rng = random.Random(seed * 7 + 1)
    calls = {"n": 0}

    def fake_input(prompt=""):
        calls["n"] += 1
        if calls["n"] > 20000:
            raise RuntimeError("stuck in a loop")
        if "name" in prompt:
            return "Tester"
        if "answer" in prompt:
            return rng.choice(["river", "a fish", "the river"])
        if "[1-" in prompt:
            n = int(prompt.split("[1-")[1].split("]")[0])
            if prompt.startswith("Action"):
                return str(rng.choice([1, 1, 1, 2, 2, 3, 4]))
            if "Ready" in prompt:
                return "1"
            if prompt.startswith("Points"):
                return str(rng.choice([1, 2, 3, 4, 5, 6, 13]))
            if prompt.startswith("Choose") and "Set out for the crypt" in last[0]:
                return str(rng.randint(1, n)) if rng.random() < 0.7 else str(n)
            return str(rng.randint(1, n))
        return ""

    last = [""]
    real_print = builtins.print

    def quiet_print(*a, **k):
        last[0] = " ".join(map(str, a))

    builtins.input, builtins.print = fake_input, quiet_print
    outcome = "won"
    try:
        g = dc.Game()
        g.create_character()
        g.play()
    except dc.GameOver:
        outcome = "died"
    finally:
        builtins.input, builtins.print = input_orig, real_print
    return outcome, g


input_orig = builtins.input
dc.NO_COLOR = True
results = {"won": 0, "died": 0}
for s in range(int(sys.argv[1]) if len(sys.argv) > 1 else 200):
    out, g = run(s)
    results[out] += 1
if os.path.exists(dc.SAVE_FILE):
    os.remove(dc.SAVE_FILE)
print(results)

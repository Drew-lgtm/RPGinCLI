"""Checks natural 20 / natural 1 rules: skill checks, Inspiration rerolls, attack crits, fumbles, saves."""
import builtins
import io
import os
import random
import sys
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DROWNED_CROWN_TEST"] = "1"  # never touch the real achievements file
import drowned_crown as dc  # noqa: E402

dc.NO_COLOR = True


def forced(*values):
    """Make d20 return the given values in order (then 10s)."""
    it = iter(values)
    dc.d20 = lambda adv=0: next(it, 10)


def game():
    g = dc.Game()
    g.player = dc.Unit("Hero", dc.S(10, 10, 10, 10, 10, 10), 30, 12, ["Sword", "1d8", "STR"], max_focus=5)
    g.player.cls = "Ashblade"
    return g


def quiet(fn, answers=()):
    it = iter(answers)
    builtins.input = lambda p="": next(it, "2")
    buf = io.StringIO()
    with redirect_stdout(buf):
        result = fn()
    return result, buf.getvalue()


# natural 20 succeeds even against an impossible DC, and grants Inspiration
g = game()
forced(20)
ok, out = quiet(lambda: g.check("lore", 40))
assert ok and g.flags["inspiration"] == 1 and "CRITICAL SUCCESS" in out, out

# Inspiration caps at 3; a fourth natural 20 restores focus instead
g.flags["inspiration"] = 3
g.player.focus = 1
forced(20)
quiet(lambda: g.check("lore", 10))
assert g.flags["inspiration"] == 3 and g.player.focus == 3

# natural 1 fails an easy check and costs 2 focus
g = game()
forced(1)
ok, out = quiet(lambda: g.check("lore", 2))
assert not ok and g.player.focus == 3 and "CRITICAL FAILURE" in out

# a failed check with Inspiration: spend it (answer 1) and the reroll succeeds
g = game()
g.flags["inspiration"] = 1
forced(2, 19)
ok, _ = quiet(lambda: g.check("lore", 15), answers=["1"])
assert ok and g.flags["inspiration"] == 0

# ... or decline (answer 2) and keep the Inspiration
g = game()
g.flags["inspiration"] = 1
forced(2)
ok, _ = quiet(lambda: g.check("lore", 15), answers=["2"])
assert not ok and g.flags["inspiration"] == 1

# attacks: natural 20 is a critical hit, natural 1 a fumble that never knocks anyone out
for seed in range(200):
    random.seed(seed)
    g = game()
    g.recruit = None
    ally = dc.make_companion("mira", 1)
    g.companion = ally
    foe = dc.make_enemy("bandit", "normal")
    b = dc.Battle(g, [foe])
    b.current = g.player
    g.player.hp = 1
    ally.hp = 1
    forced(1)
    dealt, out = quiet(lambda: b.attack(g.player, foe))
    assert dealt == 0 and "FUMBLE" in out, out
    assert g.player.hp >= 1 and ally.hp >= 1 and g.player.focus >= 0
    forced(20)
    foe.hp = foe.max_hp = 999
    dealt, out = quiet(lambda: b.attack(g.player, foe))
    assert dealt > 0 and "NATURAL 20! CRITICAL HIT!" in out, out

# an exposed target is attacked with advantage
g = game()
foe = dc.make_enemy("bandit", "normal")
b = dc.Battle(g, [foe])
g.player.status["exposed"] = 1
seen = {}
dc.d20 = lambda adv=0: seen.setdefault("adv", adv) or 10
quiet(lambda: b.attack(foe, g.player))
assert seen["adv"] == 1

# saves: natural 20 resists any DC, natural 1 fails any DC
forced(20)
assert quiet(lambda: b.save(foe, "DEX", 99))[0] is True
forced(1)
assert quiet(lambda: b.save(foe, "DEX", -5))[0] is False

print("crit rules ok")

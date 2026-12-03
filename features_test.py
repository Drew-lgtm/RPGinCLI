"""Checks for hit chances, enemy intentions, weaknesses/resistances, loot/equipment and achievements."""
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
HERE = os.path.dirname(os.path.abspath(__file__))


def ach_file():
    return open(dc.ACH_FILE).read() if os.path.exists(dc.ACH_FILE) else None


ACH_BEFORE = ach_file()


def quiet(fn, answers=()):
    it = iter(answers)
    builtins.input = lambda p="": next(it, "1")
    with redirect_stdout(io.StringIO()) as buf:
        result = fn()
    return result, buf.getvalue()


def hero(cls="Ashblade"):
    g = dc.Game()
    g.player = dc.Unit("Hero", dc.S(16, 12, 14, 10, 12, 10), 30, 15, ["Ember greatsword", "2d6", "STR"],
                       max_focus=6, abilities=["searing"])
    g.player.cls, g.player.origin, g.player.background = cls, "Human", "Soldier"
    return g


# --- weaknesses and resistances
g = hero()
b = dc.Battle(g, [dc.make_enemy("thrall", "normal")])
thrall = b.units[1]
assert thrall.weak_to == ["fire", "radiant"] and thrall.resists == ["cold"]
hp = thrall.hp = thrall.max_hp = 100
quiet(lambda: b.damage(g.player, thrall, 10, "fire"))
assert thrall.hp == 85, thrall.hp          # x1.5
quiet(lambda: b.damage(g.player, thrall, 10, "cold"))
assert thrall.hp == 80, thrall.hp          # x0.5
quiet(lambda: b.damage(g.player, thrall, 10, ""))
assert thrall.hp == 70, thrall.hp          # untyped: as is
assert "weak_spot" in dc.ACH_SESSION       # first weak-spot hit unlocks the achievement

# --- hit chance: +5 to hit (STR +3, prof +2) vs AC 13 hits on 8..20 = 65%
g = hero()
b = dc.Battle(g, [dc.make_enemy("skeleton", "normal")])
sk = b.units[1]
assert b.hit_chance(g.player, sk) == 65, b.hit_chance(g.player, sk)
g.player.status["lucky"] = 2               # advantage: 1 - 0.35^2
assert b.hit_chance(g.player, sk) == 88
g.player.status = {"blind": 1}             # disadvantage: 0.65^2
assert b.hit_chance(g.player, sk) == 42
g.player.status = {}
g.player.crit_range = 19                   # Keen Edge doesn't change much here (19 already hits)
assert b.hit_chance(g.player, sk) == 65
_, label = quiet(lambda: print(b.odds(g.player, sk, dict(hit="weapon", kind="radiant"))))
assert "RADIANT WEAK SPOT" in label, label
_, label = quiet(lambda: print(b.odds(g.player, sk, dict(hit="weapon", kind="poison"))))
assert "resisted" in label, label

# --- enemy intentions: planned at the start, shown, carried out, then re-planned
g = hero()
with redirect_stdout(io.StringIO()):
    g.recruit("mira")
random.seed(1)
b = dc.Battle(g, [dc.make_enemy("rourke", "normal"), dc.make_enemy("bandit", "normal")])
for u in b.units:
    u.intent = None
    dc.plan(b, u)
rourke = b.units[2]
assert rourke.intent and rourke.intent[1] in (g.player, g.companion), rourke.intent
_, notes = quiet(lambda: print(b.foe_notes(rourke)))
assert "next:" in notes, notes
g.companion.hp = 0                         # the planned target falls: a new one is picked
rourke.intent = ("axe", g.companion, "axe swing at Mira")
quiet(lambda: dc.act_on_plan(b, rourke))
assert rourke.intent[1] is g.player        # re-planned against the only one standing
for _ in range(30):                        # Morvane: tide of souls every third turn is announced
    m = dc.make_enemy("morvane", "normal")
    m.turns = 2
    bb = dc.Battle(hero(), [m])
    dc.plan(bb, m)
    assert m.intent[0] == "tide"

# --- loot: every slot and rarity generates and describes; equip/unequip restores stats exactly
random.seed(7)
for rarity in dc.RARITY:
    for slot in ("weapon", "armour", "trinket"):
        for _ in range(20):
            it = dc.make_item(rarity, "Ember greatsword", slot)
            assert it["slot"] == slot and it["rarity"] == rarity and dc.describe(it) != "no effect", it
g = hero()
before = (g.player.atk_bonus, g.player.dmg_bonus, g.player.base_ac, g.player.max_hp, g.player.max_focus,
          g.player.crit_range, g.skill_bonus("persuasion"))
items = [dict(slot="weapon", rarity="legendary", value=150, name="Flaming blade", atk=2, dmg=2, rider=["1d6", "fire"]),
         dict(slot="armour", rarity="legendary", value=150, name="Kingsbane plate", ac=2, hp=8, resist="cold"),
         dict(slot="trinket", rarity="rare", value=60, name="Brooch", skills={"persuasion": 3}, crit=1)]
for it in items:
    quiet(lambda it=it: g.equip(it))
assert g.player.atk_bonus == before[0] + 2 and g.player.base_ac == before[2] + 2
assert g.player.rider == ["1d6", "fire"] and "cold" in g.player.resists
assert g.skill_bonus("persuasion") == before[6] + 3 and g.player.crit_range == before[5] - 1
# a fire rider turns weapon hits into fire damage (and finds the thrall's weak spot)
b = dc.Battle(g, [dc.make_enemy("thrall", "normal")])
dc.d20, real_d20 = (lambda adv=0: 15), dc.d20
_, out = quiet(lambda: b.attack(g.player, b.units[1]))
dc.d20 = real_d20
assert "fire damage. WEAK SPOT!" in out, out
# the armour's cold resistance halves cold damage to the hero
g.player.hp = 30
quiet(lambda: b.damage(None, g.player, 10, "cold"))
assert g.player.hp == 25
for slot in ("weapon", "armour", "trinket"):
    quiet(lambda s=slot: g.unequip(s))
after = (g.player.atk_bonus, g.player.dmg_bonus, g.player.base_ac, g.player.max_hp, g.player.max_focus,
         g.player.crit_range, g.skill_bonus("persuasion"))
assert after == before, (before, after)
assert getattr(g.player, "rider", None) is None and "cold" not in g.player.resists
assert len(g.bag()) == 3

# the bag never grows past its size
g = hero()
for i in range(dc.BAG_SIZE + 3):
    quiet(lambda: g.find_item(), answers=["2"])
assert len(g.bag()) == dc.BAG_SIZE, len(g.bag())

# gear survives a save and load
g = hero()
quiet(lambda: g.equip(items[0]))
path = os.path.join(HERE, "features-test-save.json")
g.save(path)
g2 = dc.Game.load(path)
os.remove(path)
assert g2.gear()["weapon"]["name"] == "Flaming blade" and g2.player.rider == ["1d6", "fire"]

# a +2 DEX boost on a light-armour class keeps AC from gear (it used to reset it)
g = hero("Shadowdancer")
g.player.stats["DEX"] = 14
g.player.base_ac = 12 + 2 + 2              # class 12 + DEX 2 + armour 2
quiet(lambda: g.pick_talent(), answers=[str(len([t for t in dc.TALENTS][:3]) + 1), "2"])
assert g.player.base_ac == 12 + 3 + 2, g.player.base_ac

# --- achievements: unlocked once, shown, never written in test runs
dc.ACH_SESSION.clear()
seen = []
dc.NOTIFY = seen.append
dc.achieve("nat20")
dc.achieve("nat20")
dc.NOTIFY = None
assert len(seen) == 1 and "Lucky star" in seen[0], seen
assert ach_file() == ACH_BEFORE, "a test run changed the real achievements file"
print("features ok")

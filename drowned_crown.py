#!/usr/bin/env python3
"""The Drowned Crown - a small command-line RPG in the spirit of Baldur's Gate.

Build a hero (origin, class, background, ability scores), gather a companion,
talk your way past trouble with skill checks or fight it out in turn-based,
d20-driven battles, and decide what happens to the crown of a dead king.

Run:  python drowned_crown.py   (optional: --seed 42)
"""
import json
import os
import random
import re
import sys

if os.name == "nt":
    os.system("")  # turns on ANSI colours in the Windows console

SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "savegame.json")
WIDTH = 78
STATS = ["STR", "DEX", "CON", "INT", "WIS", "CHA"]
STAT_NAMES = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
              "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}

# ---------------------------------------------------------------- terminal ---

_C = {"r": "\033[31m", "g": "\033[32m", "y": "\033[33m", "b": "\033[34m", "m": "\033[35m",
      "c": "\033[36m", "w": "\033[1m", "d": "\033[2m", "x": "\033[0m"}
NO_COLOR = bool(os.environ.get("NO_COLOR")) or not sys.stdout.isatty()


_ANSI = re.compile(r"\033\[[0-9;]*m")


def col(text, c):
    return text if NO_COLOR or not c else _C[c] + text + _C["x"]


def vlen(text):
    """Visible length: ignores colour codes."""
    return len(_ANSI.sub("", text))


def wrap(text, width=WIDTH, indent=0):
    """Word-wrap text that may contain colour codes; continuation lines are indented by `indent`."""
    text = text.rstrip()
    lead = len(text) - len(text.lstrip(" "))
    lines, cur, started = [], " " * lead, False
    for word in text.lstrip(" ").split(" "):
        if started and word and vlen(cur) + 1 + vlen(word) > width:
            lines.append(cur.rstrip())
            cur = " " * indent + word
        else:
            cur = cur + (" " if started else "") + word
        started = True
    lines.append(cur.rstrip())
    return lines


LOG = None  # while a battle runs: lines collected here and shown framed before each of your turns


def say(text="", c=None):
    """Print wrapped text. Continuation lines keep the paragraph's own indent.
    During a battle the text goes to the battle log instead (see flush_log)."""
    width = WIDTH - 4 if LOG is not None else WIDTH
    for para in str(text).split("\n"):
        indent = len(para) - len(para.lstrip(" "))
        for line in wrap(para, width, indent) if para else [""]:
            if LOG is not None:
                LOG.append(col(line, c))
            else:
                print(col(line, c))


def tell(text="", c=None):
    """Print straight to the screen even during a battle (menus, warnings)."""
    global LOG
    flush_log()
    saved, LOG = LOG, None
    try:
        say(text, c)
    finally:
        LOG = saved


def flush_log(heading="Battle log"):
    """Show the collected battle lines inside a frame."""
    if not LOG:
        return
    lines = []
    for line in LOG:
        blank = not _ANSI.sub("", line).strip()
        if blank and (not lines or not _ANSI.sub("", lines[-1]).strip()):
            continue
        lines.append(line)
    LOG.clear()
    while lines and not _ANSI.sub("", lines[-1]).strip():
        lines.pop()
    if not lines:
        return
    inner = WIDTH - 4
    print()
    print(col("+-- ", "c") + col(heading, "w") + col(" " + "-" * (WIDTH - 6 - len(heading)) + "+", "c"))
    for line in lines:
        print(col("| ", "c") + line + " " * max(0, inner - vlen(line)) + col(" |", "c"))
    print(col("+" + "-" * (WIDTH - 2) + "+", "c"))


def title(text):
    print()
    say("=" * WIDTH, "d")
    say(text.center(WIDTH), "w")
    say("=" * WIDTH, "d")


def say_hanging(text, indent, c=None):
    """Print one wrapped line whose continuation lines start at column `indent`."""
    for line in wrap(text, WIDTH, indent):
        print(col(line, c))


def section(text, c="c"):
    """A section heading: -- Text ------------"""
    print(col("-- ", c) + col(text, c) + col(" " + "-" * max(0, WIDTH - vlen(text) - 4), c))


def bar(cur, mx, width=20, c=None):
    """A [#####-----] gauge; colour follows how full it is unless given."""
    frac = max(cur, 0) / max(mx, 1)
    n = round(frac * width)
    if c is None:
        c = "g" if frac > 0.6 else "y" if frac > 0.3 else "r"
    return "[" + col("#" * n, c) + col("-" * (width - n), "d") + "]"


def chance(bonus, dc):
    """Chance in % that d20 + bonus reaches dc (a natural 20 always succeeds, a 1 always fails)."""
    return max(5, min(95, (21 - (dc - bonus)) * 5))


def ask(prompt="> "):
    flush_log()
    try:
        return input(col(prompt, "c")).strip()
    except EOFError:
        print()
        say("The river keeps your secrets. Farewell, traveller.")
        sys.exit(0)


def pause():
    ask("  (press Enter) ")


HUD = None  # set to a function returning the party status line; shown above menus outside battle


def choose(options, prompt="Choose", hang=0):
    """Numbered menu. Long options wrap; `hang` indents continuation lines further (e.g. to a
    description column)."""
    flush_log()
    status = HUD() if HUD else None
    if status:
        print(status)
    for i, o in enumerate(options, 1):
        prefix = f"  {i}. " if len(options) < 10 else f"  {i:>2}. "
        lines = wrap(prefix + o, WIDTH, len(prefix) + hang)
        lines[0] = lines[0].replace(prefix, prefix.replace(str(i), col(str(i), "y")), 1)
        print("\n".join(lines))
    while True:
        a = ask(f"{prompt} [1-{len(options)}]> ")
        if a.isdigit() and 1 <= int(a) <= len(options):
            return int(a) - 1
        say("  Pick a number from the list.", "d")


# ------------------------------------------------------------ achievements ---

ACH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "achievements.json")
ACHIEVEMENTS = {
    "first_win": ("First blood", "Win your first battle."),
    "nat20": ("Lucky star", "Roll a natural 20 on a skill check."),
    "fumble": ("Butterfingers", "Fumble an attack with a natural 1."),
    "weak_spot": ("Weak spot", "Hit an enemy where it is weak."),
    "diplomat": ("No blood on the bridge", "Get past Rourke's toll bridge without a fight."),
    "vell": ("Redemption", "Free Sister Vell from the crown."),
    "kingslayer": ("Kingslayer", "Defeat Morvane, the Drowned King."),
    "crownbreaker": ("Crownbreaker", "Shatter the crown at the end of the story."),
    "no_potions": ("Iron will", "Finish the story without drinking a healing draught."),
    "solo": ("Lone wolf", "Finish the story without a companion."),
    "legendary": ("Treasure hunter", "Find a legendary item."),
    "explorer": ("Cartographer", "Finish a run of the map mode."),
    "depth10": ("Deep diver", "Reach depth 10 of the Endless Depths."),
    "depth25": ("Abyss walker", "Reach depth 25 of the Endless Depths."),
    "paragon": ("Beyond mortal", "Reach a Paragon level."),
}
NOTIFY = None  # set by the map mode so unlocks show in its log instead of on top of the map


def unlocked():
    try:
        with open(ACH_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def achieve(key):
    """Unlock an achievement once, for good (test runs never write the file)."""
    done = unlocked() | ACH_SESSION
    if key in done:
        return
    ACH_SESSION.add(key)
    if not os.environ.get("DROWNED_CROWN_TEST"):
        try:
            with open(ACH_FILE, "w", encoding="utf-8") as f:
                json.dump(sorted(done | {key}), f)
        except OSError:
            pass
    name, desc = ACHIEVEMENTS[key]
    text = f"** Achievement unlocked: {name} - {desc} **"
    if NOTIFY:
        NOTIFY(text)
    else:
        say("  " + text, "y")


ACH_SESSION = set()


def show_achievements():
    done = unlocked() | ACH_SESSION
    title(f"ACHIEVEMENTS  {len(done & set(ACHIEVEMENTS))}/{len(ACHIEVEMENTS)}")
    for key, (name, desc) in ACHIEVEMENTS.items():
        if key in done:
            say_hanging("  " + col(f"[x] {name:<24}", "y") + desc, 31)
        else:
            say_hanging("  " + col(f"[ ] {name:<24}", "d") + col(desc, "d"), 31)
    pause()


# ------------------------------------------------------------------- dice ---

def roll(expr):
    """Roll dice like '2d6' or '1d8+2'."""
    expr = expr.replace(" ", "")
    bonus = 0
    if "+" in expr:
        expr, b = expr.split("+")
        bonus = int(b)
    if "d" not in expr:
        return int(expr) + bonus
    n, s = expr.split("d")
    return sum(random.randint(1, int(s)) for _ in range(int(n or 1))) + bonus


def d20(adv=0):
    a, b = random.randint(1, 20), random.randint(1, 20)
    return max(a, b) if adv > 0 else min(a, b) if adv < 0 else a


def mod(score):
    return (score - 10) // 2


def S(*values):
    return dict(zip(STATS, values))


# ------------------------------------------------------------------- units ---

class Unit:
    def __init__(self, name, stats, max_hp, ac, weapon, side="hero", max_focus=0,
                 abilities=None, ai=None, level=1, xp=0, tags=None):
        self.name = name
        self.stats = dict(stats)
        self.max_hp = max_hp
        self.hp = max_hp
        self.base_ac = ac
        self.weapon = list(weapon)          # [name, dice, stat]
        self.side = side
        self.max_focus = max_focus
        self.focus = max_focus
        self.abilities = list(abilities or [])
        self.ai = ai
        self.level = level
        self.xp = xp
        self.tags = list(tags or [])
        self.status = {}
        self.used = []
        self.talents = []
        self.skills = []
        self.atk_bonus = 0
        self.dmg_bonus = 0
        self.crit_range = 20
        self.turns = 0
        self.cls = None
        self.origin = None
        self.background = None

    @property
    def alive(self):
        return self.hp > 0

    @property
    def ac(self):
        return self.base_ac + (4 if "shield" in self.status else 0) + (2 if "guard" in self.status else 0)

    @property
    def prof(self):
        return 2 + (self.level >= 4)

    def m(self, stat):
        return mod(self.stats[stat])

    def line(self):
        text = f"{self.name:<26} {bar(self.hp, self.max_hp, 12)} HP {max(self.hp, 0):>3}/{self.max_hp:<3} AC {self.ac:<2}"
        if self.max_focus:
            text += col(f"  Focus {self.focus}/{self.max_focus}", "b")
        if self.status:
            text += "  " + col(", ".join(f"{STATUS_SHORT[k]} {v}" for k, v in self.status.items()), "m")
        return text

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        u = cls.__new__(cls)
        u.__dict__.update(d)
        return u


STATUS_TEXT = {
    "burn": "set ablaze", "poison": "poisoned", "stun": "stunned",
    "shield": "shielded (+4 AC)", "guard": "on guard (+2 AC)",
    "veil": "wrapped in smoke (attacks against it have disadvantage)",
    "weak": "weakened (deals half damage)", "deadeye": "marked for death (next hit is critical)",
    "lucky": "feeling lucky (advantage on attacks)", "charmed": "charmed (skips turns until hurt)",
    "blind": "blinded (disadvantage on attacks)",
    "exposed": "exposed (attacks against it have advantage)",
}
STATUS_SHORT = {"burn": "burning", "poison": "poisoned", "stun": "stunned", "shield": "shielded",
                "guard": "guarding", "veil": "veiled", "weak": "weakened", "deadeye": "marked",
                "lucky": "lucky", "charmed": "charmed", "blind": "blinded", "exposed": "exposed"}

# --------------------------------------------------------------- abilities ---


def ab_searing(b, u, t):
    if b.attack(u, t, extra="1d6", kind="fire", verb="brings a burning blade down on") and t.alive:
        b.add_status(t, "burn", 2)


def ab_cinder(b, u, t):
    say(f"  {u.name} raises a wall of roaring embers.")
    b.add_status(u, "shield", 2)


def ab_inferno(b, u, t):
    say(f"  {u.name} spins, trailing a ring of fire!")
    for e in b.foes(u):
        b.area(u, e, "2d6", "STR", "DEX", kind="fire")


def ab_phoenix(b, u, t):
    say(f"  Fire floods {u.name}'s veins and the wounds close.")
    b.heal(u, roll("3d8") + u.m("CON"))
    b.add_status(u, "lucky", 2)


def ab_hexbolt(b, u, t):
    b.attack(u, t, dice="1d10", stat="INT", kind="necrotic", verb="hurls a crackling hex at")


def ab_wither(b, u, t):
    say(f"  {u.name} whispers a word that rots the air around {t.name}.")
    b.damage(u, t, roll("2d6") + max(0, u.m("INT")), "necrotic")
    if t.alive and not b.save(t, "CON", b.dc(u, "INT")):
        b.add_status(t, "weak", 3)


def ab_chain(b, u, t):
    say(f"  Black chains leap from {u.name}'s fingers to every foe.")
    for e in b.foes(u):
        if not b.area(u, e, "1d8", "INT", "CON", kind="necrotic") and e.alive:
            b.add_status(e, "poison", 3)


def ab_siphon(b, u, t):
    dealt = b.attack(u, t, dice="4d6", stat="INT", kind="necrotic", verb="tears at the soul of")
    if dealt:
        b.heal(u, dealt // 2)


def ab_mend(b, u, t):
    say(f"  {u.name} speaks the grave-words of mending over {t.name}.")
    b.heal(t, roll("2d8") + u.m("WIS"))


def ab_chill(b, u, t):
    if b.attack(u, t, dice="1d10", stat="WIS", kind="cold", verb="lays a grave-cold hand on") and t.alive:
        if not b.save(t, "CON", b.dc(u, "WIS")):
            b.add_status(t, "stun", 1)


def ab_rally(b, u, t):
    say(f"  {u.name} strikes the floor. Old bones knit together and rise!")
    b.summon(Unit("Risen Skeleton", S(12, 12, 12, 3, 8, 3), 10 + 3 * u.level, 12,
                  ["Old bones", "1d6", "STR"], side=u.side, ai="brute", tags=["undead", "summon"]))


def ab_rites(b, u, t):
    say(f"  {u.name} intones the Last Rites. Pale light pours through the dark.")
    for e in b.foes(u):
        b.area(u, e, "4d8" if "undead" in e.tags else "2d6", "WIS", "WIS", kind="radiant")


def ab_backstab(b, u, t):
    b.attack(u, t, extra="2d6", adv=1, verb="slips behind and stabs")


def ab_veil(b, u, t):
    say(f"  {u.name} vanishes into a swirl of smoke.")
    b.add_status(u, "veil", 2)


def ab_fan(b, u, t):
    say(f"  {u.name} flicks a fan of poisoned needles.")
    for e in b.foes(u):
        if not b.area(u, e, "1d6", "DEX", "DEX", kind="poison") and e.alive:
            b.add_status(e, "poison", 2)


def ab_mark(b, u, t):
    say(f"  {u.name} studies the enemy, finding the gap in every guard.")
    b.add_status(u, "deadeye", 3)


def ab_dice(b, u, t):
    r = random.randint(1, 6)
    say(f"  {u.name} throws the loaded dice... {r}!", "y")
    if r == 1:
        say("  Snake eyes. The dice bite back.")
        b.damage(None, u, roll("1d6"), "force")
    elif r <= 3:
        b.damage(u, t, roll("2d6") + u.m("CHA"), "force")
    elif r <= 5:
        b.damage(u, t, roll("3d6") + u.m("CHA"), "force")
        if t.alive:
            b.add_status(t, "stun", 1)
    else:
        say("  A JACKPOT OF SIXES! Every foe is hit.", "y")
        for e in b.foes(u):
            b.damage(u, e, roll("3d8"), "force")


def ab_tongue(b, u, t):
    say(f"  {u.name} smiles and says something truly charming to {t.name}.")
    if "boss" in t.tags:
        say(f"  {t.name} is beyond flattery.")
        return
    if not b.save(t, "WIS", b.dc(u, "CHA")):
        b.add_status(t, "charmed", 2)


def ab_coin(b, u, t):
    say(f"  {u.name} flips a lucky coin. Heads, always heads.")
    b.add_status(u, "lucky", 3)


def ab_jackpot(b, u, t):
    m = random.randint(1, 4)
    dmg = roll("1d12") * m + u.m("CHA")
    say(f"  {u.name} goes all in: the wheel spins... x{m}!", "y")
    b.damage(u, t, max(1, dmg), "force")


ABIL = {
    "searing": dict(name="Searing Strike", cost=2, target="enemy", fn=ab_searing,
                    desc="Weapon attack +1d6 fire, sets the target burning."),
    "cinder": dict(name="Cinder Wall", cost=1, target="self", fn=ab_cinder, desc="+4 AC for two rounds."),
    "inferno": dict(name="Inferno Sweep", cost=3, target="all", fn=ab_inferno,
                    desc="2d6 fire to every foe (DEX save for half)."),
    "phoenix": dict(name="Phoenix Blood", cost=3, target="self", fn=ab_phoenix, once=True,
                    desc="Heal 3d8+CON and gain advantage. Once per battle."),
    "hexbolt": dict(name="Hex Bolt", cost=1, target="enemy", fn=ab_hexbolt,
                    desc="Spell attack, 1d10 necrotic. Cheap and reliable."),
    "wither": dict(name="Wither", cost=2, target="enemy", fn=ab_wither,
                   desc="2d6+INT necrotic that never misses; on a failed CON save the target deals half damage."),
    "chain": dict(name="Chain Curse", cost=3, target="all", fn=ab_chain,
                  desc="1d8 to every foe; those who fail a CON save are poisoned."),
    "siphon": dict(name="Soul Siphon", cost=3, target="enemy", fn=ab_siphon,
                   desc="Spell attack, 4d6 necrotic; heal half of it."),
    "mend": dict(name="Grave Mend", cost=2, target="ally", fn=ab_mend, desc="Heal an ally for 2d8+WIS."),
    "chill": dict(name="Grave Chill", cost=2, target="enemy", fn=ab_chill,
                  desc="Attack for 1d10 cold; a failed CON save stuns."),
    "rally": dict(name="Rally the Dead", cost=3, target="self", fn=ab_rally, once=True,
                  desc="Raise a skeleton to fight for you. Once per battle."),
    "rites": dict(name="Last Rites", cost=4, target="all", fn=ab_rites,
                  desc="4d8 radiant to undead, 2d6 to others (WIS save half)."),
    "backstab": dict(name="Backstab", cost=2, target="enemy", fn=ab_backstab,
                     desc="Attack with advantage, +2d6 damage."),
    "veil": dict(name="Smoke Veil", cost=1, target="self", fn=ab_veil,
                 desc="Attacks against you have disadvantage for two rounds."),
    "fan": dict(name="Needle Fan", cost=3, target="all", fn=ab_fan,
                desc="1d6 to every foe; a failed DEX save poisons."),
    "mark": dict(name="Death Mark", cost=2, target="self", fn=ab_mark, desc="Your next hit is a critical hit."),
    "dice": dict(name="Loaded Dice", cost=2, target="enemy", fn=ab_dice,
                 desc="Roll a d6: anything from a bite back to a jackpot hitting all foes."),
    "tongue": dict(name="Silver Tongue", cost=2, target="enemy", fn=ab_tongue,
                   desc="WIS save or the target is charmed and skips turns until hurt."),
    "coin": dict(name="Lucky Coin", cost=1, target="self", fn=ab_coin,
                 desc="Advantage on attacks for three rounds."),
    "jackpot": dict(name="Jackpot", cost=3, target="enemy", fn=ab_jackpot,
                    desc="1d12 force damage times a d4. Fortune favours the bold."),
}

# ----------------------------------------------------------- character data ---

# How each enemy-targeting ability lands, for the % shown in the target menu:
# hit = stat of an attack roll ("weapon" = your weapon's), auto = never misses, save = (their save, your stat)
ABIL_AIM = {
    "searing": dict(hit="weapon", kind="fire"), "hexbolt": dict(hit="INT", kind="necrotic"),
    "wither": dict(auto=True, kind="necrotic"), "siphon": dict(hit="INT", kind="necrotic"),
    "chill": dict(hit="WIS", kind="cold"), "backstab": dict(hit="weapon", adv=1),
    "dice": dict(auto=True, kind="force"), "tongue": dict(save=("WIS", "CHA")),
    "jackpot": dict(auto=True, kind="force"),
}
ABILITY_HANG = 25


def ability_label(key):
    """'Hex Bolt        1 focus  Spell attack, 2d8 necrotic.' - description starts at column 25."""
    a = ABIL[key]
    tag = " (once per battle)" if a.get("once") and "Once per battle" not in a["desc"] else ""
    return f"{a['name']:<15} {col(str(a['cost']) + ' focus', 'b')}  {a['desc']}{tag}"


ORIGINS = {
    "Human": dict(bonus={s: 1 for s in STATS}, tags=[], desc="+1 to every ability. Adaptable and stubborn."),
    "Wood Elf": dict(bonus={"DEX": 2, "WIS": 1}, tags=["keen_senses"],
                     desc="+2 DEX, +1 WIS. Keen senses: +2 to Wisdom checks."),
    "Dwarf": dict(bonus={"CON": 2, "STR": 1}, tags=["stout"], desc="+2 CON, +1 STR. Stout: +5 max HP."),
    "Tiefling": dict(bonus={"CHA": 2, "INT": 1}, tags=["fireproof"],
                     desc="+2 CHA, +1 INT. Infernal blood: fire hurts you half as much, never burns."),
    "Half-Orc": dict(bonus={"STR": 2, "CON": 1}, tags=["relentless"],
                     desc="+2 STR, +1 CON. Relentless: once per battle drop to 1 HP instead of 0."),
}

CLASSES = {
    "Ashblade": dict(primary="STR", secondary="WIS", hit_die=10, focus=4, ac=16, dex_ac=False,
                     weapon=["Ember greatsword", "2d6", "STR"], skill="athletics",
                     abilities={1: ["searing", "cinder"], 2: ["inferno"], 3: ["phoenix"]},
                     desc="A warrior who forged a pact with fire. Heavy armour, big blade, burning strikes."),
    "Hexweaver": dict(primary="INT", secondary="DEX", hit_die=8, focus=8, ac=12, dex_ac=True,
                      weapon=["Bone wand", "1d8", "INT"], skill="lore",
                      abilities={1: ["hexbolt", "wither"], 2: ["chain"], 3: ["siphon"]},
                      desc="A scholar of curses. Fragile, but weakens and drains whole groups of foes."),
    "Grave Warden": dict(primary="WIS", secondary="STR", hit_die=8, focus=6, ac=16, dex_ac=False,
                         weapon=["Spirit-bound mace", "1d8", "WIS"], skill="insight",
                         abilities={1: ["mend", "chill"], 2: ["rally"], 3: ["rites"]},
                         desc="Keeper of the dead's rest. Heals allies, chills foes, raises bones, burns undead."),
    "Shadowdancer": dict(primary="DEX", secondary="CHA", hit_die=8, focus=5, ac=12, dex_ac=True,
                         weapon=["Twin daggers", "2d4", "DEX"], skill="stealth",
                         abilities={1: ["backstab", "veil"], 2: ["fan"], 3: ["mark"]},
                         desc="A blade in the smoke. Hard to hit, deadly from behind."),
    "Hedge Gambler": dict(primary="CHA", secondary="DEX", hit_die=8, focus=6, ac=12, dex_ac=True,
                          weapon=["Hand crossbow", "1d8", "DEX"], skill="persuasion",
                          abilities={1: ["dice", "tongue"], 2: ["coin"], 3: ["jackpot"]},
                          desc="A charming rogue who bets on luck magic. Wild, swingy and great in conversation."),
    "Wanderer": dict(primary=None, secondary="CON", hit_die=8, focus=5, ac=13, dex_ac=True,
                     weapon=None, skill=None, abilities={},
                     desc="Your own build: choose a weapon, a skill and mix abilities from every class."),
}

STAT_HELP = {"STR": "melee hits, Athletics", "DEX": "light-armour AC, bows and daggers, Stealth",
             "CON": "hit points", "INT": "Hexweaver spells, Lore", "WIS": "Grave Warden prayers, Insight, Perception",
             "CHA": "Hedge Gambler tricks, Persuasion"}


def stat_label(s, primary, secondary, text=None):
    """Ability name marked for the class: '* Intelligence (main stat)' yellow, '+ Dexterity (useful)' cyan."""
    text = text or STAT_NAMES[s]
    if s == primary:
        return col(f"* {text}  (main stat)", "y")
    if s == secondary:
        return col(f"+ {text}  (also useful)", "c")
    return f"  {text}"


def stat_key(primary, secondary):
    return (col("* main stat for your class", "y") + col("   + also useful", "c")
            + col("   (see the help next to each score)", "d"))


def class_main(name):
    c = CLASSES[name]
    if not c["primary"]:
        return "(main stat: whatever your weapon uses)"
    return f"(main stat: {STAT_NAMES[c['primary']]})"


WEAPONS = [["Longsword", "1d10", "STR"], ["Rapier", "1d8", "DEX"], ["Longbow", "1d8", "DEX"],
           ["Runed staff", "1d8", "INT"], ["Prayer flail", "1d8", "WIS"], ["Singing blade", "1d8", "CHA"]]

BACKGROUNDS = {
    "Soldier": dict(skills=["athletics", "intimidation"], gold=20, items={"potion": 1},
                    desc="Athletics, Intimidation. Starts with an extra healing draught."),
    "Scholar": dict(skills=["lore", "insight"], gold=20, items={"tonic": 1},
                    desc="Lore, Insight. Starts with an extra focus tonic."),
    "Street Rat": dict(skills=["stealth", "perception"], gold=35, items={},
                       desc="Stealth, Perception. Starts with some stolen coin."),
    "Noble": dict(skills=["persuasion", "lore"], gold=60, items={},
                  desc="Persuasion, Lore. Starts with a fat purse."),
    "Hunter": dict(skills=["survival", "perception"], gold=20, items={"bomb": 1},
                   desc="Survival, Perception. Starts with a fire bomb."),
}

SKILLS = {"athletics": "STR", "stealth": "DEX", "lore": "INT", "insight": "WIS", "perception": "WIS",
          "survival": "WIS", "persuasion": "CHA", "intimidation": "CHA"}

TALENTS = {
    "Toughness": "+8 max HP.",
    "Deep Reserves": "+3 max focus.",
    "Weapon Master": "+1 to attack rolls, +2 weapon damage.",
    "Iron Hide": "+1 AC.",
    "Keen Edge": "Critical hits on a 19 or 20.",
    "Bloodthirst": "Heal 1d6 whenever you fell a foe.",
    "Meditative": "Regain 1 focus at the start of each of your turns.",
    "Lucky": "Once per battle, reroll a missed attack.",
    "Silver Voice": "+3 to Persuasion and Intimidation checks.",
}

TRAITS = {
    "keen_senses": ("Keen senses", "Elf: +2 to Wisdom checks (Insight, Perception, Survival)."),
    "stout": ("Stout", "Dwarf: +5 max HP."),
    "fireproof": ("Infernal blood", "Tiefling: fire hurts you half as much and can't set you burning."),
    "relentless": ("Relentless", "Half-Orc: once per battle you drop to 1 HP instead of falling."),
    "steadfast": ("Isel's Tidebreaker", "Coral charm: you can't be stunned (+1 AC included)."),
}
GEAR = {
    "whetstone": ("Grey-iron whetstone", "+2 weapon damage (included above)."),
    "ring": ("Ring of warding", "+1 AC (included above)."),
    "blessed": ("Lantern's Blessing", "+4 max HP (included above)."),
    "elixir": ("Sea-glass elixir", "+8 max HP (included above)."),
}

ITEMS = {
    "potion": dict(name="Healing draught", price=15, desc="Heals an ally 2d4+4."),
    "tonic": dict(name="Focus tonic", price=20, desc="Restores 5 focus."),
    "bomb": dict(name="Fire bomb", price=25, desc="2d6 fire to every foe (DEX save half)."),
}

# ---- loot: weapon / armour / trinket, common / rare / legendary
RARITY = {"common": ("w", 1, 20), "rare": ("c", 2, 60), "legendary": ("y", 3, 150)}  # colour, power, value
RUNES = [("Flaming", "fire"), ("Frostbitten", "cold"), ("Blessed", "radiant"), ("Venomous", "poison"),
         ("Thundering", "force"), ("Hungering", "necrotic")]
ARMOUR = {"common": ["Sturdy leather jerkin", "Padded gambeson", "Riveted vest"],
          "rare": ["Rune-stitched coat", "Coral mail", "Drowned knight's brigandine"],
          "legendary": ["Kingsbane plate", "Mantle of the Lantern", "Tidewalker's scale"]}
TRINKETS = [("Ring of vigour", lambda p: {"hp": 2 + 4 * p}),
            ("Amulet of focus", lambda p: {"focus": p}),
            ("Lucky rabbit's foot", lambda p: {"crit": 1, "atk": p - 1}),
            ("Silver-tongue brooch", lambda p: {"skills": {"persuasion": 1 + p, "intimidation": 1 + p}}),
            ("Owl-feather pendant", lambda p: {"skills": {"perception": 1 + p, "insight": 1 + p, "lore": 1 + p}}),
            ("Shadow-step boots", lambda p: {"skills": {"stealth": 1 + p, "athletics": 1 + p}, "ac": p // 3})]
BAG_SIZE = 8


def roll_rarity(quality=0):
    r = random.random()
    if quality >= 2:
        return "legendary"
    if quality == 1:
        return "legendary" if r < 0.2 else "rare"
    return "legendary" if r < 0.05 else "rare" if r < 0.3 else "common"


def make_item(rarity, weapon_name, slot=None):
    slot = slot or random.choice(["weapon", "armour", "trinket", "trinket"])
    power = RARITY[rarity][1]
    item = dict(slot=slot, rarity=rarity, value=RARITY[rarity][2])
    if slot == "weapon":
        if power == 1:
            prefix, mods = random.choice([("Keen", dict(atk=1)), ("Heavy", dict(dmg=2))])
        else:
            prefix, kind = random.choice(RUNES)
            mods = dict(atk=power - 1, dmg=power - 1, rider=["1d4" if power == 2 else "1d6", kind])
        item.update(name=f"{prefix} {weapon_name.lower()}", **mods)
    elif slot == "armour":
        item.update(name=random.choice(ARMOUR[rarity]), ac=1 if power < 3 else 2, hp=[0, 0, 5, 8][power])
        if power == 3:
            item["resist"] = random.choice(["fire", "cold", "poison", "necrotic"])
    else:
        name, fn = random.choice(TRINKETS)
        item.update(name=name, **fn(power))
    return item


def describe(item):
    parts = []
    if item.get("atk"):
        parts.append(f"+{item['atk']} to hit")
    if item.get("dmg"):
        parts.append(f"+{item['dmg']} damage")
    if item.get("rider"):
        parts.append(f"+{item['rider'][0]} {item['rider'][1]} on weapon hits")
    if item.get("ac"):
        parts.append(f"+{item['ac']} AC")
    if item.get("hp"):
        parts.append(f"+{item['hp']} max HP")
    if item.get("focus"):
        parts.append(f"+{item['focus']} max focus")
    if item.get("crit"):
        parts.append("crits on 1 lower")
    for skill, v in item.get("skills", {}).items():
        parts.append(f"+{v} {skill.title()}")
    if item.get("resist"):
        parts.append(f"resist {item['resist']}")
    return ", ".join(parts) or "no effect"


def item_name(item):
    c = RARITY[item["rarity"]][0]
    return col(item["name"], c) + col(f" ({item['rarity']} {item['slot']})", "d")


MAX_INSPIRATION = 3
XP_LEVELS = [0, 60, 160, 320, 520]
PARAGON_XP = 250
MAX_LEVEL = 5


# (takes x1.5 from, takes half from). Shown next to each enemy in battle.
WEAKNESS = {
    "wolf": (("fire",), ()),
    "skeleton": (("radiant", "force"), ("poison",)),
    "thrall": (("fire", "radiant"), ("cold",)),
    "ghoul": (("radiant", "fire"), ("poison",)),
    "vell": (("fire",), ("cold",)),
    "morvane": (("radiant",), ("cold", "poison")),
}


def make_enemy(kind, difficulty):
    data = {
        "bandit": lambda: Unit("Bandit", S(12, 12, 12, 9, 9, 9), 11, 12, ["Shortsword", "1d6", "STR"],
                               side="foe", ai="brute", xp=20),
        "archer": lambda: Unit("Bandit Archer", S(10, 14, 10, 10, 12, 9), 9, 12, ["Shortbow", "1d6", "DEX"],
                               side="foe", ai="brute", xp=20),
        "rourke": lambda: Unit("Rourke the Toll-Taker", S(15, 13, 14, 10, 10, 12), 30, 14,
                               ["Notched axe", "1d8", "STR"], side="foe", ai="chief", xp=80, level=2),
        "wolf": lambda: Unit("Marsh Wolf", S(12, 15, 12, 3, 12, 6), 12, 13, ["Bite", "1d6", "DEX"],
                             side="foe", ai="brute", xp=20),
        "skeleton": lambda: Unit("Skeleton", S(10, 14, 12, 6, 8, 5), 13, 13, ["Rusted blade", "1d6", "DEX"],
                                 side="foe", ai="brute", xp=20, tags=["undead"]),
        "thrall": lambda: Unit("Drowned Thrall", S(14, 8, 14, 3, 6, 3), 18, 11, ["Bloated fists", "1d8", "STR"],
                               side="foe", ai="brute", xp=25, tags=["undead"]),
        "ghoul": lambda: Unit("Crypt Ghoul", S(13, 15, 12, 7, 10, 6), 24, 12, ["Claws", "2d4", "DEX"],
                              side="foe", ai="ghoul", xp=50, tags=["undead"]),
        "vell": lambda: Unit("Sister Vell", S(10, 14, 12, 16, 14, 13), 36, 13, ["Coral knife", "1d6", "DEX"],
                             side="foe", ai="witch", xp=100, level=3),
        "morvane": lambda: Unit("Morvane, the Drowned King", S(18, 12, 16, 14, 14, 16), 80, 15,
                                ["Black trident", "2d6", "STR"], side="foe", ai="morvane", xp=200, level=5,
                                tags=["undead", "boss"]),
    }
    u = data[kind]()
    u.weak_to, u.resists = (list(x) for x in WEAKNESS.get(kind, ((), ())))
    factor = {"story": 0.6, "normal": 0.85, "tactician": 1.15}[difficulty]
    u.max_hp = u.hp = max(1, round(u.max_hp * factor))
    if difficulty == "tactician":
        u.atk_bonus += 1
    return u


def make_companion(key, level):
    extra = 6 * (level - 1)
    if key == "mira":
        u = Unit("Mira Thornfield", S(10, 16, 12, 10, 14, 10), 15 + extra, 14, ["Yew longbow", "1d8", "DEX"],
                 ai="archer", level=level)
    elif key == "tolm":
        u = Unit("Brother Tolm", S(12, 8, 14, 10, 16, 12), 17 + extra, 16, ["Lantern mace", "1d6", "STR"],
                 ai="healer", level=level, max_focus=6)
    else:
        u = Unit("Grik", S(8, 16, 12, 12, 10, 8), 13 + extra, 14, ["Rusty shiv", "1d6", "DEX"],
                 ai="rogue", level=level)
    u.tags.append("companion:" + key)
    return u


# ------------------------------------------------------------------ battle ---

class Battle:
    def __init__(self, game, enemies, can_flee=True):
        self.g = game
        counts = {}
        for e in enemies:
            counts[e.name] = counts.get(e.name, 0) + 1
        seen = {}
        for e in enemies:
            if counts[e.name] > 1:
                seen[e.name] = seen.get(e.name, 0) + 1
                e.name = f"{e.name} {'ABCDEF'[seen[e.name] - 1]}"
        self.units = game.party() + enemies
        self.can_flee = can_flee
        self.round = 0
        self.hooks = []
        self.current = None
        self.order = []

    # helpers
    def foes(self, u):
        return [x for x in self.units if x.side != u.side and x.alive]

    def allies(self, u):
        return [x for x in self.units if x.side == u.side and x.alive]

    def dc(self, u, stat):
        return 8 + u.prof + u.m(stat)

    def save(self, t, stat, dc):
        die = d20()
        r = die + t.m(stat) + (t.prof if "boss" in t.tags else 0)
        ok = die == 20 or (die != 1 and r >= dc)
        note = " (natural 20)" if die == 20 else " (natural 1)" if die == 1 else ""
        say(f"    {t.name} {stat} save: {r} vs DC {dc}{note} - {'resisted' if ok else 'failed'}", "d")
        return ok

    def add_status(self, t, s, turns):
        if s == "burn" and "fireproof" in t.tags:
            say(f"  {t.name}'s infernal blood shrugs off the flames.")
            return
        if s == "stun" and ("steadfast" in t.tags or "boss" in t.tags and random.random() < 0.5):
            say(f"  {t.name} stands firm and is not stunned.")
            return
        if t is self.current:
            turns += 1  # the effect ticks down at the end of this very turn
        t.status[s] = max(t.status.get(s, 0), turns)
        say(f"  {t.name} is {STATUS_TEXT[s]}.", "m")

    def heal(self, t, amount):
        amount = max(0, min(amount, t.max_hp - t.hp))
        t.hp += amount
        say(f"  {t.name} recovers {amount} HP. ({t.hp}/{t.max_hp})", "g")

    def damage(self, src, t, amount, kind=""):
        if src is not None and "weak" in src.status:
            amount //= 2
        note = ""
        if kind and kind in getattr(t, "weak_to", ()):
            amount = amount * 3 // 2
            note = " WEAK SPOT!"
        elif kind and (kind in getattr(t, "resists", ()) or (kind == "fire" and "fireproof" in t.tags)):
            amount //= 2
            note = " (resisted)"
        amount = max(1, amount)
        t.hp -= amount
        c = "r" if t.side == "hero" else "y" if note == " WEAK SPOT!" else None
        say(f"  {t.name} takes {amount}{' ' + kind if kind else ''} damage.{note} ({max(t.hp, 0)}/{t.max_hp})", c)
        if note == " WEAK SPOT!" and src is not None and src.side == "hero":
            achieve("weak_spot")
        if "charmed" in t.status:
            del t.status["charmed"]
            say(f"  The pain snaps {t.name} out of the charm.")
        if t.hp <= 0:
            if "relentless" in t.tags and "relentless" not in t.used:
                t.used.append("relentless")
                t.hp = 1
                say(f"  {t.name} refuses to fall! (Relentless)", "y")
            else:
                t.hp = 0
                say(f"  {t.name} falls!", "w")
                if src is not None and src.alive and src.side != t.side and "Bloodthirst" in src.talents:
                    self.heal(src, roll("1d6"))
        return amount

    @staticmethod
    def advantage(a, t, adv=0):
        adv += ("lucky" in a.status) - ("blind" in a.status) - ("veil" in t.status)
        adv += ("stun" in t.status or "charmed" in t.status or "exposed" in t.status)
        return max(-1, min(1, adv))

    def hit_chance(self, a, t, stat=None, adv=0):
        """Chance in % that an attack hits, with advantage, crit range and the Lucky reroll."""
        if "deadeye" in a.status:
            return 100
        stat = stat or a.weapon[2]
        adv = self.advantage(a, t, adv)
        bonus = a.m(stat) + a.prof + a.atk_bonus
        p = sum(1 for r in range(1, 21) if r >= a.crit_range or (r != 1 and r + bonus >= t.ac)) / 20
        p = 1 - (1 - p) ** 2 if adv > 0 else p * p if adv < 0 else p
        if "Lucky" in a.talents and "lucky" not in a.used:
            p = 1 - (1 - p) ** 2
        return round(p * 100)

    def attack(self, a, t, dice=None, stat=None, extra=None, adv=0, kind="", verb="attacks"):
        dice = dice or a.weapon[1]
        stat = stat or a.weapon[2]
        adv = self.advantage(a, t, adv)
        sure = "deadeye" in a.status
        tag = " with advantage" if adv > 0 else " with disadvantage" if adv < 0 else ""
        bonus = a.m(stat) + a.prof + a.atk_bonus

        def swing():
            r = d20(adv)
            crit = sure or r >= a.crit_range
            return r, crit, crit or (r != 1 and r + bonus >= t.ac)

        r, crit, hit = swing()
        if not hit and "Lucky" in a.talents and "lucky" not in a.used:
            a.used.append("lucky")
            say(f"  {a.name} misses... but luck intervenes. Reroll!", "y")
            r, crit, hit = swing()
        if not hit:
            if r == 1:
                say(f"  {a.name} {verb} {t.name}{tag}: NATURAL 1!", "r" if a.side == "hero" else "g")
                self.fumble(a)
            else:
                say(f"  {a.name} {verb} {t.name}{tag}. Rolled {r} {bonus:+d} = {r + bonus} vs AC {t.ac}: miss.")
            return 0
        if sure:
            del a.status["deadeye"]
        dmg = roll(dice) + (roll(extra) if extra else 0)
        if crit:
            dmg += roll(dice) + (roll(extra) if extra else 0)
        dmg += max(0, a.m(stat)) + (a.dmg_bonus if dice == a.weapon[1] else 0)
        rider = getattr(a, "rider", None)
        if rider and dice == a.weapon[1]:
            dmg += roll(rider[0])
            kind = kind or rider[1]
        verdict = "NATURAL 20! CRITICAL HIT!" if crit and r == 20 else "CRITICAL HIT!" if crit else "HIT."
        say(f"  {a.name} {verb} {t.name}{tag}. Rolled {r} {bonus:+d} = {r + bonus} vs AC {t.ac}: {verdict}",
            "y" if crit else None)
        return self.damage(a, t, dmg, kind)

    def fumble(self, a):
        """Natural 1 on an attack. Self and friendly-fire damage never knocks anyone out."""
        c = "r" if a.side == "hero" else "g"
        if a is self.g.player:
            achieve("fumble")
        others = [x for x in self.allies(a) if x is not a]
        kind = random.randint(1, 4)
        if kind == 2 and not a.focus:
            kind = 1
        if kind == 3 and not others:
            kind = 4
        if kind == 1:
            say(f"  FUMBLE! {a.name} overreaches and is left wide open.", c)
            self.add_status(a, "exposed", 1)
        elif kind == 2:
            a.focus -= 1
            say(f"  FUMBLE! {a.name} loses concentration (-1 focus).", c)
        else:
            victim = random.choice(others) if kind == 3 else a
            amount = min(roll("1d4"), victim.hp - 1)
            victim.hp -= amount
            what = f"catches {victim.name} by accident" if kind == 3 else "hurts themself"
            say(f"  FUMBLE! {a.name}'s wild attack {what}: {amount} damage. "
                f"({victim.hp}/{victim.max_hp})", c)

    def area(self, u, t, dice, stat, save_stat, kind=""):
        """Damage with a save for half. Returns True if the target saved."""
        dmg = roll(dice) + max(0, u.m(stat))
        saved = self.save(t, save_stat, self.dc(u, stat))
        self.damage(u, t, dmg // 2 if saved else dmg, kind)
        return saved

    def summon(self, unit):
        self.units.append(unit)
        self.order.append(unit)

    def over(self):
        if not self.g.player.alive:
            return "lose"
        if not [x for x in self.units if x.side == "foe" and x.alive]:
            return "win"
        return None

    def show(self):
        print()
        for side, label, c in (("hero", "YOUR PARTY", "g"), ("foe", "ENEMIES", "r")):
            print(col(label, c))
            for u in self.units:
                if u.side == side and u.alive:
                    print("\n".join(wrap("  " + u.line(), WIDTH, 4)))
                    if side == "foe":
                        print("\n".join(wrap("      " + self.foe_notes(u), WIDTH, 8)))

    def foe_notes(self, u):
        """'next: axe swing at Aria | weak: fire | resists: cold' under each enemy."""
        parts = []
        intent = getattr(u, "intent", None)
        if intent and not ("stun" in u.status or "charmed" in u.status):
            parts.append(col("next: ", "d") + col(intent[2], "r" if intent[0] == "tide" else "m"))
        elif "stun" in u.status or "charmed" in u.status:
            parts.append(col("next: nothing (can't act)", "d"))
        if getattr(u, "weak_to", None):
            parts.append(col("weak: " + ", ".join(u.weak_to), "y"))
        if getattr(u, "resists", None):
            parts.append(col("resists: " + ", ".join(u.resists), "d"))
        return col(" | ", "d").join(parts)

    # turn flow
    def start_turn(self, u):
        if "burn" in u.status:
            say(f"  {u.name} burns.")
            self.damage(None, u, roll("1d4"), "fire")
        if "poison" in u.status and u.alive:
            say(f"  Poison courses through {u.name}.")
            self.damage(None, u, roll("1d4"), "poison")
        if "Meditative" in u.talents:
            u.focus = min(u.max_focus, u.focus + 1)
        if not u.alive:
            return False
        if "stun" in u.status:
            say(f"  {u.name} is stunned and loses the turn.", "m")
            return False
        if "charmed" in u.status:
            say(f"  {u.name} gazes dreamily at the enemy and does nothing.", "m")
            return False
        return True

    def end_turn(self, u):
        for s in list(u.status):
            u.status[s] -= 1
            if u.status[s] <= 0:
                del u.status[s]

    def run(self):
        """The battle screen shows its own HP bars, so the menu status line is off meanwhile.
        Everything that happens is collected in LOG and shown framed before each of your turns."""
        global HUD, LOG
        saved, HUD = HUD, None
        LOG = []
        try:
            return self._run()
        finally:
            flush_log()
            LOG = None
            HUD = saved

    def _run(self):
        for u in self.units:
            u.status, u.used, u.turns = {}, [], 0
        self.order = sorted(self.units, key=lambda x: d20() + x.m("DEX"), reverse=True)
        for u in self.units:
            u.intent = None
            plan(self, u)
        say("Initiative: " + ", ".join(u.name for u in self.order), "d")
        result = None
        while not result:
            self.round += 1
            say("")
            say(f"~ Round {self.round} ~", "w")
            for hook in self.hooks:
                hook(self)
            for u in list(self.order):
                result = self.over()
                if result:
                    break
                if not u.alive:
                    continue
                self.current = u
                if u is not self.g.player:
                    say("")
                if self.start_turn(u):
                    u.turns += 1
                    if u is self.g.player:
                        if self.player_turn(u) == "fled":
                            result = "fled"
                            break
                    else:
                        AI[u.ai](self, u)
                self.end_turn(u)
            result = result or self.over()
        for u in self.g.party():
            u.status = {}
        return result

    def pick_target(self, units, prompt="Target", aim=None):
        """Choose a unit. With `aim` (attacker, ABIL_AIM-style dict) each enemy shows your odds."""
        if len(units) == 1 and not aim:
            return units[0]
        labels = []
        for u in units:
            label = u.line()
            if aim:
                label += "  " + self.odds(aim[0], u, aim[1])
            labels.append(label)
        i = choose(labels + ["Back"], prompt)
        return None if i == len(units) else units[i]

    def odds(self, a, t, aim):
        if aim.get("auto"):
            text, pct = "always hits", None
        elif aim.get("save"):
            their, mine = aim["save"]
            if "boss" in t.tags:
                return col("immune", "d")
            need = self.dc(a, mine) - t.m(their)   # they resist on d20 >= need
            pct = max(5, min(95, (need - 1) * 5))
            text = f"works {pct}%"
        else:
            stat = a.weapon[2] if aim.get("hit") in (None, "weapon") else aim["hit"]
            pct = self.hit_chance(a, t, stat, aim.get("adv", 0))
            text = f"hit {pct}%"
        c = "g" if pct is None or pct >= 65 else "y" if pct >= 40 else "r"
        out = col(text, c)
        kind = aim.get("kind")
        if kind and kind in getattr(t, "weak_to", ()):
            out += col(f" {kind.upper()} WEAK SPOT", "y")
        elif kind and kind in getattr(t, "resists", ()):
            out += col(f" ({kind} resisted)", "d")
        return out

    def player_turn(self, p):
        while True:
            flush_log()
            self.show()
            print()
            print(col(f">> Your turn, {p.name}. What do you do?", "c"))
            opts = [f"Attack with {p.weapon[0]} ({p.weapon[1]})", "Use an ability", "Use an item",
                    "Defend (+2 AC, regain 1 focus)"]
            if self.can_flee:
                opts.append("Flee")
            c = choose(opts, "Action")
            if c == 0:
                rider = getattr(p, "rider", None)
                t = self.pick_target(self.foes(p), aim=(p, dict(hit="weapon", kind=rider[1] if rider else None)))
                if t:
                    self.attack(p, t)
                    return None
            elif c == 1:
                if self.ability_menu(p):
                    return None
            elif c == 2:
                if self.item_menu(p):
                    return None
            elif c == 3:
                say(f"  {p.name} raises a guard and steadies their breath.")
                p.status["guard"] = 2
                p.focus = min(p.max_focus, p.focus + 1)
                return None
            else:
                dc = 8 + 2 * len(self.foes(p))
                r = d20() + p.m("DEX")
                if r >= dc:
                    say(f"  You break away and run! (DEX {r} vs {dc})", "y")
                    return "fled"
                say(f"  You try to run, but they cut you off. (DEX {r} vs {dc})", "r")
                return None

    def ability_menu(self, p):
        if not p.abilities:
            tell("  You have no abilities.")
            return False
        labels = []
        for key in p.abilities:
            a = ABIL[key]
            if a.get("once") and key in p.used:
                note = col(" [used this battle]", "d")
            elif p.focus < a["cost"]:
                note = col(" [not enough focus]", "d")
            else:
                note = ""
            labels.append(ability_label(key) + note)
        tell(f"  You have {col(f'{p.focus}/{p.max_focus} focus', 'b')}.")
        i = choose(labels + ["Back"], "Ability", hang=ABILITY_HANG)
        if i == len(p.abilities):
            return False
        key = p.abilities[i]
        a = ABIL[key]
        if a.get("once") and key in p.used:
            tell("  You've already used that this battle.", "r")
            return False
        if p.focus < a["cost"]:
            tell("  Not enough focus.", "r")
            return False
        t = None
        if a["target"] == "enemy":
            t = self.pick_target(self.foes(p), aim=(p, ABIL_AIM.get(key, dict(auto=True))))
        elif a["target"] == "ally":
            t = self.pick_target(self.allies(p), "Ally")
        if a["target"] in ("enemy", "ally") and t is None:
            return False
        p.focus -= a["cost"]
        if a.get("once"):
            p.used.append(key)
        a["fn"](self, p, t)
        return True

    def item_menu(self, p):
        inv = self.g.inv
        keys = [k for k in ITEMS if inv.get(k, 0) > 0]
        if not keys:
            tell("  Your pack is empty.")
            return False
        i = choose([f"{ITEMS[k]['name'] + ' x' + str(inv[k]):<20} {ITEMS[k]['desc']}" for k in keys] + ["Back"],
                   "Item", hang=21)
        if i == len(keys):
            return False
        k = keys[i]
        if k == "potion":
            t = self.pick_target(self.allies(p), "Ally")
            if not t:
                return False
            self.g.flags["potions_used"] = self.g.flags.get("potions_used", 0) + 1
            say(f"  {p.name} uncorks a healing draught for {t.name}.")
            self.heal(t, roll("2d4+4"))
        elif k == "tonic":
            p.focus = min(p.max_focus, p.focus + 5)
            say(f"  The bitter tonic clears your head. Focus {p.focus}/{p.max_focus}.", "b")
        else:
            say("  You hurl the fire bomb!")
            for e in self.foes(p):
                dmg = roll("2d6")
                self.damage(p, e, dmg // 2 if self.save(e, "DEX", 13) else dmg, "fire")
        inv[k] -= 1
        return True


# ----------------------------------------------------------------- enemy AI ---

def pick_victim(b, u):
    foes = b.foes(u)
    if random.random() < 0.4:
        return min(foes, key=lambda x: x.hp)
    return random.choice(foes)


# Enemies plan their next move in advance (shown to the player as "next: ..."), then carry it out.
# A plan is (action, target, text); if the target has fallen by then, a new one is picked.

def plan_brute(b, u):
    t = pick_victim(b, u)
    return ("attack", t, f"attack {t.name}")


def plan_chief(b, u):
    t = pick_victim(b, u)
    if (u.turns + 1) % 3 == 1:
        return ("sand", t, f"throw sand in {t.name}'s eyes (blinds)")
    return ("axe", t, f"axe swing at {t.name}")


def plan_ghoul(b, u):
    t = pick_victim(b, u)
    return ("claw", t, f"claw {t.name} (can paralyse)")


def plan_witch(b, u):
    hurt = [x for x in b.allies(u) if x.hp < x.max_hp / 2]
    if hurt and random.random() < 0.5:
        return ("hymn", hurt[0], f"heal {hurt[0].name}")
    t = pick_victim(b, u)
    if random.random() < 0.6:
        return ("water", t, f"black water at {t.name} (cold)")
    return ("drown", t, f"curse {t.name} (weakens)")


def plan_morvane(b, u):
    if (u.turns + 1) % 3 == 0:
        return ("tide", None, "TIDE OF SOULS - hits everyone (cold)")
    t = pick_victim(b, u)
    if random.random() < 0.3:
        return ("lungs", t, f"drown {t.name} (cold, can stun)")
    return ("trident", t, f"trident thrust at {t.name}")


PLANS = {"brute": plan_brute, "chief": plan_chief, "ghoul": plan_ghoul, "witch": plan_witch,
         "morvane": plan_morvane}


def plan(b, u):
    if u.alive and b.foes(u) and u.ai in PLANS:
        u.intent = PLANS[u.ai](b, u)


def act_on_plan(b, u):
    """Carry out the enemy's announced move, then plan the next one."""
    if u.ai == "morvane" and u.hp <= u.max_hp // 2 and "phase2" not in u.used:
        u.used.append("phase2")
        say("\n  Morvane roars, and the black pool boils. Drowned courtiers claw their way out!", "r")
        for _ in range(2):
            th = make_enemy("thrall", b.g.difficulty)
            th.name = "Drowned Courtier"
            th.max_hp = th.hp = max(8, th.max_hp - 6)
            b.summon(th)
            plan(b, th)
        plan(b, u)
        return
    if not getattr(u, "intent", None):
        plan(b, u)
    action, t, _ = u.intent
    if action == "hymn":
        if not (t and t.alive):
            hurt = [x for x in b.allies(u) if x.hp < x.max_hp]
            t = min(hurt, key=lambda x: x.hp) if hurt else None
    elif action != "tide" and not (t and t.alive):
        t = pick_victim(b, u)
    if action == "attack":
        b.attack(u, t, verb="attacks")
    elif action == "sand":
        say(f"  {u.name} flings a fistful of sand at {t.name}'s eyes!")
        if not b.save(t, "DEX", 13):
            b.add_status(t, "blind", 2)
    elif action == "axe":
        b.attack(u, t, verb="swings his axe at")
    elif action == "claw":
        if b.attack(u, t, verb="rakes its claws across") and t.alive and not b.save(t, "CON", 12):
            say("  The ghoul's touch locks the muscles.")
            b.add_status(t, "stun", 1)
    elif action == "hymn":
        if t:
            say(f"  {u.name} sings a drowned hymn over {t.name}.")
            b.heal(t, roll("2d6+3"))
        else:
            b.attack(u, pick_victim(b, u), dice="2d8", stat="INT", kind="cold", verb="hurls black water at")
    elif action == "water":
        b.attack(u, t, dice="2d8", stat="INT", kind="cold", verb="hurls black water at")
    elif action == "drown":
        say(f"  {u.name} whispers to the water in {t.name}'s lungs.")
        if not b.save(t, "CON", b.dc(u, "INT")):
            b.add_status(t, "weak", 2)
    elif action == "tide":
        say("  Morvane lifts the trident: TIDE OF SOULS! Screaming water floods the chamber.", "r")
        for x in b.foes(u):
            b.area(u, x, "2d6", "CHA", "WIS", kind="cold")
    elif action == "lungs":
        say(f"  Morvane points at {t.name}. Water fills their lungs.")
        b.damage(u, t, roll("1d8"), "cold")
        if t.alive and not b.save(t, "CON", 14):
            b.add_status(t, "stun", 1)
    else:
        b.attack(u, t, verb="drives the black trident at")
    plan(b, u)


def ai_archer(b, u):
    if u.turns % 3 == 0:
        say(f"  {u.name} looses a volley of arrows!")
        for e in b.foes(u):
            b.damage(u, e, roll("1d6"))
    else:
        b.attack(u, min(b.foes(u), key=lambda x: x.hp), verb="shoots")


def ai_healer(b, u):
    hurt = sorted([x for x in b.allies(u) if x.hp < x.max_hp / 2], key=lambda x: x.hp)
    if hurt and u.focus >= 2:
        u.focus -= 2
        say(f"  {u.name} raises his lantern over {hurt[0].name}. Warm light spills out.")
        b.heal(hurt[0], roll("2d8") + u.m("WIS"))
    else:
        undead = [e for e in b.foes(u) if "undead" in e.tags]
        t = random.choice(undead) if undead and random.random() < 0.5 else pick_victim(b, u)
        undead = "undead" in t.tags
        b.attack(u, t, extra="1d4" if undead else None, kind="radiant" if undead else "",
                 verb="turns lantern light on" if undead else "smites")


def ai_rogue(b, u):
    t = pick_victim(b, u)
    if b.attack(u, t, adv=1 if len(b.allies(u)) > 1 else 0, verb="darts in and stabs") \
            and t.alive and random.random() < 0.4:
        b.add_status(t, "poison", 2)


AI = {"brute": act_on_plan, "chief": act_on_plan, "ghoul": act_on_plan, "witch": act_on_plan,
      "morvane": act_on_plan, "archer": ai_archer, "healer": ai_healer, "rogue": ai_rogue}


class GameOver(Exception):
    pass


# -------------------------------------------------------------------- game ---

class Game:
    def __init__(self):
        self.player = None
        self.companion = None
        self.gold = 0
        self.inv = {"potion": 2, "tonic": 0, "bomb": 0}
        self.flags = {}
        self.chapter = 0
        self.difficulty = "normal"

    # ---- state
    def party(self):
        return [self.player] + ([self.companion] if self.companion else [])

    def save(self, path=None):
        data = dict(player=self.player.to_dict(), companion=self.companion.to_dict() if self.companion else None,
                    gold=self.gold, inv=self.inv, flags=self.flags, chapter=self.chapter, difficulty=self.difficulty)
        with open(path or SAVE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)

    @classmethod
    def load(cls, path=None):
        with open(path or SAVE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        g = cls()
        g.player = Unit.from_dict(d["player"])
        g.companion = Unit.from_dict(d["companion"]) if d["companion"] else None
        g.gold, g.inv, g.flags = d["gold"], d["inv"], d["flags"]
        g.chapter, g.difficulty = d["chapter"], d["difficulty"]
        return g

    def hud(self):
        """One-line party status: HP bars, focus, gold, potions, Inspiration."""
        p = self.player
        if p is None:
            return None
        def hp(u):
            frac = max(u.hp, 0) / max(u.max_hp, 1)
            return col(f"{u.hp}/{u.max_hp}", "g" if frac > 0.6 else "y" if frac > 0.3 else "r")

        parts = [f"{p.name[:12]} HP {bar(p.hp, p.max_hp, 8)} {hp(p)}",
                 col(f"Focus {p.focus}/{p.max_focus}", "b"),
                 f"Potions {self.inv.get('potion', 0)}",
                 col(f"Gold {self.gold}", "y")]
        if self.flags.get("inspiration"):
            parts.append(col("Insp " + "*" * self.flags["inspiration"], "y"))
        c = self.companion
        if c:
            short = c.name.split()[-1] if c.name.startswith("Brother") else c.name.split()[0]
            parts.insert(1, f"{short} {hp(c)}")
        while vlen("> " + "  ".join(parts)) > WIDTH and len(parts) > 3:
            parts.pop()
        return col("> ", "d") + "  ".join(parts)

    def comp_is(self, key):
        return bool(self.companion) and ("companion:" + key) in self.companion.tags

    # ---- checks and rewards
    def skill_bonus(self, skill):
        p = self.player
        stat = SKILLS[skill]
        if skill == "intimidation" and p.m("STR") > p.m("CHA"):
            stat = "STR"
        bonus = p.m(stat) + (p.prof if skill in p.skills else 0)
        if skill in ("persuasion", "intimidation") and "Silver Voice" in p.talents:
            bonus += 3
        if stat == "WIS" and "keen_senses" in p.tags:
            bonus += 2
        return bonus + self.flags.get("skill_gear", {}).get(skill, 0)

    def opt(self, skill, dc, text):
        """A dialogue option with a skill check: [Persuasion DC 14, 45%] text"""
        pct = chance(self.skill_bonus(skill), dc)
        c = "g" if pct >= 65 else "y" if pct >= 40 else "r"
        return f"{col(f'[{skill.title()} DC {dc},', 'm')} {col(f'{pct}%', c)}{col(']', 'm')} {text}"

    def check(self, skill, dc, adv=0):
        bonus = self.skill_bonus(skill)
        while True:
            r = d20(adv)
            ok = r == 20 or (r != 1 and r + bonus >= dc)
            verdict = "CRITICAL SUCCESS" if r == 20 else "CRITICAL FAILURE" if r == 1 else \
                "SUCCESS" if ok else "FAILURE"
            say(f"  [{skill.title()} check vs DC {dc}] rolled {r} {bonus:+d} = {r + bonus}: {verdict}",
                "g" if ok else "r")
            if r == 20:
                say("  " + self.crit_success(), "y")
            elif r == 1:
                say("  " + self.crit_failure(), "r")
            if ok or not self.flags.get("inspiration"):
                return ok
            if choose([f"Spend Inspiration to reroll ({self.flags['inspiration']} left)", "Accept the failure"],
                      "Inspiration") == 1:
                return ok
            self.flags["inspiration"] -= 1

    def crit_success(self):
        """Natural 20 on a skill check: gain Inspiration (max 3), spendable to reroll a failed check."""
        achieve("nat20")
        n = self.flags.get("inspiration", 0)
        if n >= MAX_INSPIRATION:
            self.player.focus = min(self.player.max_focus, self.player.focus + 2)
            return "Natural 20! You are already brimming with Inspiration, so you regain 2 focus instead."
        self.flags["inspiration"] = n + 1
        return f"Natural 20! You gain Inspiration ({n + 1}/{MAX_INSPIRATION}): spend it to reroll a failed check."

    def crit_failure(self):
        """Natural 1 on a skill check: it rattles you and costs 2 focus."""
        p = self.player
        lost = min(2, p.focus)
        p.focus -= lost
        return f"Natural 1! It goes embarrassingly wrong, and it rattles you (-{lost} focus)."

    def gain_xp(self, amount):
        p = self.player
        p.xp += amount
        say(f"  +{amount} XP ({p.xp} total)", "y")
        while p.level < MAX_LEVEL and p.xp >= XP_LEVELS[p.level]:
            self.level_up()
        if p.level >= MAX_LEVEL and "endless" in self.flags:
            while p.xp >= self.paragon_next():
                self.flags["paragon_next"] = self.paragon_next() + PARAGON_XP
                self.paragon()

    def paragon_next(self):
        return self.flags.get("paragon_next", XP_LEVELS[-1] + PARAGON_XP)

    def paragon(self):
        """Past level 5 (Endless Depths only): small boosts plus a talent, forever."""
        p = self.player
        n = self.flags["paragon"] = self.flags.get("paragon", 0) + 1
        achieve("paragon")
        title(f"PARAGON {n}! {p.name} grows beyond mortal limits")
        p.max_hp += 4
        p.max_focus += 1
        say("  +4 max HP, +1 max focus.")
        self.pick_talent()
        p.hp, p.focus = p.max_hp, p.max_focus
        if self.companion:
            self.companion.max_hp += 3
            self.companion.hp = self.companion.max_hp
            say(f"  {self.companion.name} grows stronger too (+3 max HP).")

    def gain_gold(self, amount):
        self.gold += amount
        say(f"  +{amount} gold ({self.gold})", "y")

    def hurt_party(self, dice, why):
        for u in self.party():
            dmg = roll(dice)
            u.hp = max(1, u.hp - dmg)
            say(f"  {u.name} takes {dmg} damage from {why}. ({u.hp}/{u.max_hp})", "r")

    def full_rest(self):
        for u in self.party():
            u.hp, u.focus = u.max_hp, u.max_focus

    # ---- equipment
    def gear(self):
        return self.flags.setdefault("gear", {})

    def bag(self):
        return self.flags.setdefault("bag", [])

    def apply_item(self, item, sign):
        p = self.player
        p.atk_bonus += sign * item.get("atk", 0)
        p.dmg_bonus += sign * item.get("dmg", 0)
        p.base_ac += sign * item.get("ac", 0)
        p.crit_range -= sign * item.get("crit", 0)
        p.max_hp += sign * item.get("hp", 0)
        p.max_focus += sign * item.get("focus", 0)
        if sign > 0:
            p.hp += item.get("hp", 0)
            p.focus += item.get("focus", 0)
        p.hp = max(1, min(p.hp, p.max_hp))
        p.focus = max(0, min(p.focus, p.max_focus))
        if item.get("rider"):
            p.rider = item["rider"] if sign > 0 else None
        if item.get("resist"):
            res = list(getattr(p, "resists", []))
            if sign > 0:
                res.append(item["resist"])
            elif item["resist"] in res:
                res.remove(item["resist"])
            p.resists = res
        skills = self.flags.setdefault("skill_gear", {})
        for skill, v in item.get("skills", {}).items():
            skills[skill] = skills.get(skill, 0) + sign * v

    def equip(self, item):
        old = self.gear().get(item["slot"])
        if old:
            self.apply_item(old, -1)
            self.bag().append(old)
        self.apply_item(item, +1)
        self.gear()[item["slot"]] = item
        if item in self.bag():
            self.bag().remove(item)
        say(f"  You equip {item_name(item)}.", "g")

    def unequip(self, slot):
        item = self.gear().pop(slot, None)
        if item:
            self.apply_item(item, -1)
            self.bag().append(item)
            say(f"  You take off {item_name(item)} and put it in your bag.")

    def find_item(self, quality=0, item=None):
        """A piece of gear turns up: compare it with what you wear, then equip, bag or leave it."""
        item = item or make_item(roll_rarity(quality), self.player.weapon[0])
        if item["rarity"] == "legendary":
            achieve("legendary")
        print()
        say("  You found " + item_name(item) + ("!" if item["rarity"] != "common" else "."), "w")
        say_hanging("    " + describe(item), 4)
        old = self.gear().get(item["slot"])
        if old:
            say_hanging(col(f"    Now wearing: {old['name']} - {describe(old)}", "d"), 6)
        opts, acts = ["Equip it" + (f" (your {old['name']} goes to the bag)" if old else "")], ["equip"]
        if len(self.bag()) < BAG_SIZE:
            opts.append(f"Put it in your bag ({len(self.bag())}/{BAG_SIZE})")
            acts.append("bag")
        opts.append("Leave it")
        acts.append("leave")
        act = acts[choose(opts)]
        if act == "equip":
            self.equip(item)
            while len(self.bag()) > BAG_SIZE:
                dropped = self.bag().pop(0)
                say(f"  Your bag is full: you leave {dropped['name']} behind.", "d")
        elif act == "bag":
            self.bag().append(item)
            say("  Into the bag it goes.")

    def equipment_menu(self):
        while True:
            print()
            section("Equipment")
            for slot in ("weapon", "armour", "trinket"):
                item = self.gear().get(slot)
                text = f"{item_name(item)} - {describe(item)}" if item else col("(nothing)", "d")
                say_hanging(f"  {slot.title():<8} {text}", 11)
            bag = self.bag()
            say(f"\n  Bag ({len(bag)}/{BAG_SIZE}):" + ("" if bag else col(" empty", "d")))
            for it in bag:
                say_hanging(f"    {item_name(it)} - {describe(it)}", 6)
            opts, acts = [], []
            if bag:
                opts.append("Equip something from the bag")
                acts.append("equip")
                opts.append("Throw something away")
                acts.append("drop")
            for slot in ("weapon", "armour", "trinket"):
                if self.gear().get(slot) and len(bag) < BAG_SIZE:
                    opts.append(f"Take off your {slot}")
                    acts.append("off:" + slot)
            opts.append("Back")
            acts.append("back")
            act = acts[choose(opts)]
            if act == "back":
                return
            if act.startswith("off:"):
                self.unequip(act[4:])
                continue
            i = choose([f"{item_name(it)} - {describe(it)}" for it in bag] + ["Back"], "Which")
            if i == len(bag):
                continue
            if act == "equip":
                self.equip(bag[i])
            else:
                say(f"  You throw away {bag.pop(i)['name']}.")

    def level_up(self):
        p = self.player
        p.level += 1
        cls = CLASSES[p.cls]
        title(f"LEVEL UP! {p.name} is now level {p.level}")
        hp = max(1, cls["hit_die"] // 2 + 1 + p.m("CON"))
        p.max_hp += hp
        p.max_focus += 1
        say(f"  +{hp} max HP, +1 max focus.")
        if p.level == 4:
            say("  Your proficiency bonus rises to +3.")
        if p.cls == "Wanderer":
            pool = [k for c in CLASSES.values() for k in c["abilities"].get(p.level, []) if k not in p.abilities]
            if pool:
                say("\nChoose a new ability for your build:", "w")
                i = choose([ability_label(k) for k in pool], hang=ABILITY_HANG)
                p.abilities.append(pool[i])
        else:
            for k in cls["abilities"].get(p.level, []):
                p.abilities.append(k)
                say(f"  New ability: {ABIL[k]['name']} - {ABIL[k]['desc']}", "c")
        self.pick_talent()
        p.hp, p.focus = p.max_hp, p.max_focus
        if self.companion:
            c = self.companion
            c.level = p.level
            c.max_hp += 6
            c.hp = c.max_hp
            c.focus = c.max_focus
            say(f"  {c.name} grows stronger too (+6 max HP).")

    def pick_talent(self):
        p = self.player
        offer = random.sample([t for t in TALENTS if t not in p.talents], k=min(3, len(TALENTS) - len(p.talents)))
        say("\nChoose a talent:", "w")
        i = choose([f"{t:<14} {TALENTS[t]}" for t in offer] + [f"{'Ability Boost':<14} +2 to one ability score."],
                   hang=15)
        if i == len(offer):
            primary = CLASSES[p.cls]["primary"] or p.weapon[2]
            secondary = CLASSES[p.cls]["secondary"]
            j = choose([stat_label(s, primary, secondary, f"{STAT_NAMES[s]} ({p.stats[s]})") for s in STATS],
                       "Ability")
            s = STATS[j]
            before_con, before_dex = p.m("CON"), min(p.m("DEX"), 4)
            p.stats[s] = min(20, p.stats[s] + 2)
            if s == "CON":
                p.max_hp += (p.m("CON") - before_con) * p.level
            if s == "DEX" and CLASSES[p.cls]["dex_ac"]:
                # add only the change, so gear, talents and charms that raise AC are kept
                p.base_ac += min(p.m("DEX"), 4) - before_dex
            return
        t = offer[i]
        p.talents.append(t)
        if t == "Toughness":
            p.max_hp += 8
        elif t == "Deep Reserves":
            p.max_focus += 3
        elif t == "Weapon Master":
            p.atk_bonus += 1
            p.dmg_bonus += 2
        elif t == "Iron Hide":
            p.base_ac += 1
        elif t == "Keen Edge":
            p.crit_range = 19

    def fight(self, kinds, can_flee=True, setup=None, loot=0, drop=0.3, quality=0):
        enemies = [make_enemy(k, self.difficulty) for k in kinds]
        b = Battle(self, enemies, can_flee)
        if setup:
            setup(b, enemies)
        result = b.run()
        if result == "lose":
            self.game_over()
        if result == "fled":
            say("\nYou escape, bruised and breathless.", "y")
            return result
        print()
        say("Victory!", "g")
        achieve("first_win")
        if "morvane" in kinds:
            achieve("kingslayer")
        self.gain_xp(sum(e.xp for e in b.units if e.side == "foe"))
        if loot:
            self.gain_gold(loot + random.randint(0, 10))
        if random.random() < drop:
            self.find_item(quality)
        for u in self.party():
            if not u.alive:
                u.hp = 1
                say(f"  {u.name} staggers back to their feet.")
            u.focus = min(u.max_focus, u.focus + max(1, u.max_focus // 2))
            u.hp = min(u.max_hp, u.hp + u.max_hp // 3)
        say("  You catch your breath and bind your wounds (+1/3 HP, +half focus).", "d")
        pause()
        return result

    def game_over(self):
        title("YOU HAVE FALLEN")
        say("The black water closes over you. Somewhere below, a drowned king laughs.", "r")
        raise GameOver()

    # ---- character creation
    def create_character(self):
        title("CREATE YOUR HERO")
        name = ask("What is your name, traveller? ") or "Nameless"
        name = name[:20]

        say("\nChoose a difficulty:", "w")
        d = choose(["Story     - for the tale, not the tactics (weaker foes)",
                    "Normal    - fair fights, real danger",
                    "Tactician - tougher, sharper foes"])
        self.difficulty = ["story", "normal", "tactician"][d]

        say("\nChoose your origin:", "w")
        origins = list(ORIGINS)
        origin = origins[choose([f"{o:<10} {ORIGINS[o]['desc']}" for o in origins], hang=11)]

        say("\nChoose your class:", "w")
        classes = list(CLASSES)
        cname = classes[choose([f"{c:<14} {CLASSES[c]['desc']} {col(class_main(c), 'd')}" for c in classes],
                               hang=15)]
        cls = CLASSES[cname]

        weapon, primary, abilities, cskill = cls["weapon"], cls["primary"], [], cls["skill"]
        if cname == "Wanderer":
            say("\nChoose your weapon (its ability score becomes your main one):", "w")
            weapon = WEAPONS[choose([f"{w[0]:<12} {w[1]:<5} uses {STAT_NAMES[w[2]]}" for w in WEAPONS])]
            primary = weapon[2]
            pool = [k for c in CLASSES.values() for k in c["abilities"].get(1, [])]
            say("\nChoose two starting abilities from any class:", "w")
            for _ in range(2):
                left = [k for k in pool if k not in abilities]
                i = choose([ability_label(k) for k in left], hang=ABILITY_HANG)
                abilities.append(left[i])
            say("\nChoose a trained skill:", "w")
            skl = list(SKILLS)
            cskill = skl[choose([f"{s.title()} ({SKILLS[s]})" for s in skl])]
        else:
            abilities = list(cls["abilities"][1])

        say("\nChoose your background:", "w")
        bgs = list(BACKGROUNDS)
        bg = bgs[choose([f"{b:<11} {BACKGROUNDS[b]['desc']}" for b in bgs], hang=12)]

        stats = self.assign_stats(primary, cls["secondary"])
        for s, v in ORIGINS[origin]["bonus"].items():
            stats[s] += v

        con = mod(stats["CON"])
        hp = cls["hit_die"] + con + 12 + (5 if origin == "Dwarf" else 0)
        ac = cls["ac"] + (min(mod(stats["DEX"]), 4) if cls["dex_ac"] else 0)
        p = Unit(name, stats, hp, ac, weapon, max_focus=cls["focus"], abilities=abilities,
                 tags=list(ORIGINS[origin]["tags"]))
        p.cls, p.origin, p.background = cname, origin, bg
        p.skills = sorted(set(BACKGROUNDS[bg]["skills"] + [cskill]))
        self.player = p
        self.gold = 30 + BACKGROUNDS[bg]["gold"]
        for k, v in BACKGROUNDS[bg]["items"].items():
            self.inv[k] = self.inv.get(k, 0) + v
        self.sheet()
        if choose(["Begin the adventure", "Start over"], "Ready?") == 1:
            self.inv = {"potion": 2, "tonic": 0, "bomb": 0}
            return self.create_character()

    def assign_stats(self, primary, secondary):
        say("\nAbility scores:", "w")
        for s in STATS:
            mark, c, note = ("*", "y", "  <- main stat") if s == primary else \
                ("+", "c", "  <- also useful") if s == secondary else (" ", "d", "")
            print(col(f"  {mark} {STAT_NAMES[s]:<13} {STAT_HELP[s]}", c) + col(note, c))
        print()
        c = choose(["Recommended for this class",
                    "Spend points yourself (15 points, scores 8-15)",
                    "Roll them, old school (4d6, drop lowest)"])
        if c == 0:
            stats = {s: 10 for s in STATS}
            stats.update({primary: 15, "CON": 13 if primary != "CON" else 15})
            if secondary not in (primary, "CON"):
                stats[secondary] = 12
            for s in STATS:
                if s not in (primary, "CON", secondary):
                    stats[s] = 8
            stats[[s for s in STATS if s not in (primary, "CON", secondary)][0]] = 10
            return stats
        if c == 2:
            while True:
                vals = sorted((sum(sorted(random.randint(1, 6) for _ in range(4))[1:]) for _ in STATS), reverse=True)
                say(f"  You rolled: {', '.join(map(str, vals))}")
                if choose(["Keep these", "Roll again"]) == 0:
                    break
            stats = {}
            for v in vals:
                left = [s for s in STATS if s not in stats]
                if len(left) == 1:
                    stats[left[0]] = v
                    break
                say(f"Put {v} into:")
                stats[left[choose([stat_label(s, primary, secondary) for s in left])]] = v
            return stats
        stats = {s: 8 for s in STATS}
        points = 15
        while True:
            def tag(s):
                text = f"{s} {stats[s]}"
                return col("*" + text, "y") if s == primary else col("+" + text, "c") if s == secondary else " " + text
            print()
            print(col(f"  Points left: {points}   ", "w") + "  ".join(tag(s) for s in STATS))
            i = choose([f"Raise {stat_label(s, primary, secondary)}" for s in STATS]
                       + [f"Lower {stat_label(s, primary, secondary)}" for s in STATS] + ["Done"], "Points")
            if i == 12:
                if points > 0 and choose(["Keep the unspent points (they are lost)", "Back"]) == 1:
                    continue
                return stats
            s = STATS[i % 6]
            if i < 6:
                if points > 0 and stats[s] < 15:
                    stats[s] += 1
                    points -= 1
                else:
                    say("  Can't raise that further.", "r")
            elif stats[s] > 8:
                stats[s] -= 1
                points += 1

    def sheet(self):
        p = self.player
        cls = CLASSES[p.cls]
        main = cls["primary"] or p.weapon[2]
        title(f"{p.name.upper()}  -  level {p.level} {p.origin} {p.cls}  -  {p.background}")

        print()
        print(f"  {'Health':<8} {bar(p.hp, p.max_hp)} {p.hp}/{p.max_hp}")
        print(f"  {'Focus':<8} {bar(p.focus, p.max_focus, c='b')} {p.focus}/{p.max_focus}"
              + col("   pays for abilities", "d"))
        if p.level < MAX_LEVEL:
            nxt = f"{XP_LEVELS[p.level]} for level {p.level + 1}"
        elif "endless" in self.flags:
            nxt = f"{self.paragon_next()} for Paragon {self.flags.get('paragon', 0) + 1}"
        else:
            nxt = "max level"
        print(f"  {'Armour':<8} AC {p.ac:<5}" + col("enemies must roll this or higher to hit you", "d"))
        print(f"  {'XP':<8} {p.xp} / {nxt}")
        print(f"  {'Gold':<8} {col(str(self.gold), 'y')}")
        insp = self.flags.get("inspiration", 0)
        print(f"  {'Inspire':<8} {col('*' * insp + '.' * (MAX_INSPIRATION - insp), 'y')}"
              + col("   natural 20 gives one; spend to reroll a failed check", "d"))

        print()
        section("Ability scores" + col("   * main stat   + also useful", "d"))
        second = cls["secondary"]
        for s in STATS:
            score, m = p.stats[s], p.m(s)
            mark, c = ("*", "y") if s == main else ("+", "c") if s == second else (" ", None)
            gauge = col("#" * score, c or ("g" if m > 0 else "d" if m == 0 else "r"))
            name = col(f"{mark} {s}  {STAT_NAMES[s]:<13} {score:>2}  {m:+d}".ljust(27), c or "")
            note = col("main stat", "y") if s == main else col("also useful", "c") if s == second else ""
            print(f" {name}  {gauge}" + " " * (21 - score) + note)

        print()
        section("Weapon")
        to_hit = p.m(p.weapon[2]) + p.prof + p.atk_bonus
        dmg = f"{p.weapon[1]}{max(0, p.m(p.weapon[2])) + p.dmg_bonus:+d}"
        rider = getattr(p, "rider", None)
        if rider:
            dmg += f" +{rider[0]} {rider[1]}"
        print(f"  {p.weapon[0]:<22} to hit {to_hit:+d}   damage {dmg}   uses {STAT_NAMES[p.weapon[2]]}")

        print()
        section(f"Abilities ({p.focus}/{p.max_focus} focus)")
        for k in p.abilities:
            say_hanging("  " + ability_label(k), 2 + ABILITY_HANG)

        print()
        section("Skills" + col("  (d20 + bonus vs DC; trained skills add your proficiency)", "d"))
        names = list(SKILLS)
        half = (len(names) + 1) // 2
        for left, right in zip(names[:half], names[half:] + [None]):
            row = "  " + self._skill_cell(left)
            if right:
                row += "   " + self._skill_cell(right)
            print(row)

        extras = [(t, TALENTS[t]) for t in p.talents]
        extras += [TRAITS[t] for t in p.tags if t in TRAITS]
        extras += [GEAR[f] for f in GEAR if self.flags.get(f)]
        if extras:
            print()
            section("Talents, traits and gear")
            for name, desc in extras:
                say_hanging(f"  {name:<18} {desc}", 21)

        print()
        section(f"Equipment  {col(f'(bag {len(self.bag())}/{BAG_SIZE})', 'd')}")
        for slot in ("weapon", "armour", "trinket"):
            item = self.gear().get(slot)
            text = f"{item_name(item)} - {describe(item)}" if item else col("(nothing yet)", "d")
            say_hanging(f"  {slot.title():<8} {text}", 11)

        print()
        section("Pack")
        items = [f"{ITEMS[k]['name']} x{v}" for k, v in self.inv.items() if v]
        say("  " + (",  ".join(items) if items else "empty"))

        if self.companion:
            c = self.companion
            print()
            section("Companion")
            print(f"  {c.name:<22} {bar(c.hp, c.max_hp, 12)} HP {c.hp}/{c.max_hp}   AC {c.ac}   "
                  f"{c.weapon[0]} ({c.weapon[1]})")
        print()
        if self.gear() or self.bag():
            if choose(["Back", "Manage equipment"]) == 1:
                self.equipment_menu()

    def _skill_cell(self, skill):
        b = self.skill_bonus(skill)
        trained = skill in self.player.skills
        text = f"{skill.title():<13}{SKILLS[skill]}  {b:+d}  {'trained' if trained else '':<7}"
        return col(text, "w") if trained else col(text, "d")

    # ---- chapters
    def play(self):
        chapters = [self.ch_town, self.ch_road, self.ch_camp, self.ch_crypt, self.ch_sanctum,
                    self.ch_boss, self.ch_epilogue]
        global HUD
        HUD = self.hud
        while self.chapter < len(chapters):
            self.save()
            chapters[self.chapter]()
            self.chapter += 1
        if os.path.exists(SAVE_FILE):
            os.remove(SAVE_FILE)

    def ch_town(self):
        title("CHAPTER I - GREYWATER")
        say("Greywater was a fishing town until the river turned black. Three weeks ago the bells of the old "
            "crypt rang at midnight, though no bell has hung there for a hundred years. Since then the drowned "
            "walk the shallows, and children wake speaking in a dead king's voice.\n\n"
            "The council has nailed a notice to every door: 300 GOLD to whoever silences the crypt of "
            "MORVANE, THE DROWNED KING.\n\n"
            "You push open the door of the Rusty Anchor. Rain drips from your cloak.")
        heard = self.flags.setdefault("rumours", [])
        while True:
            print()
            say("The Rusty Anchor. Smoke, wet wool and nervous laughter.", "w")
            opts, acts = [], []
            if len(heard) < 3:
                opts.append("Talk to Hesta, the barkeep")
                acts.append(self.town_hesta)
            if not self.comp_is("mira"):
                opts.append("Approach the hooded ranger by the fire")
                acts.append(self.town_mira)
            if not self.comp_is("tolm"):
                opts.append("Sit with the priest nursing a candle")
                acts.append(self.town_tolm)
            if not self.comp_is("grik") and not self.flags.get("grik_gone"):
                opts.append("Watch the goblin selling 'genuine crypt maps'")
                acts.append(self.town_grik)
            opts += ["Visit Old Wenna's stall", "Character sheet", "Set out for the crypt"]
            acts += [self.shop, self.sheet, None]
            i = choose(opts)
            if acts[i] is None:
                if not self.companion and choose(["Go alone", "Stay a while"],
                                                 "You have no companion. Brave or foolish?") == 1:
                    continue
                return
            acts[i]()

    def town_hesta(self):
        heard = self.flags["rumours"]
        say('\nHesta wipes a mug that will never be clean. "Ask, love. Asking is free. Ale is not."')
        rumours = {
            "crown": ("About Morvane.",
                      '"He drowned his whole court rather than give up his crown. Folk say the crown still wants '
                      'a head to sit on."'),
            "signet": ("Anything strange lately?",
                       '"Rourke\'s gang holds the toll bridge on the Mill Road. They robbed a gravedigger who came '
                       'up from the crypt clutching a silver signet. He hasn\'t spoken since."'),
            "riddle": ("How does one get into the crypt?",
                       '"My granddad said the crypt door asks a question. Said the answer always comes back to '
                       'what made this town: the thing that runs but never walks."'),
        }
        left = [k for k in rumours if k not in heard]
        i = choose([rumours[k][0] for k in left] + ["Never mind"])
        if i < len(left):
            heard.append(left[i])
            say(rumours[left[i]][1])

    def pick_companion(self):
        say("\nA companion offers to come with you:", "w")
        keys = ["mira", "tolm", "grik", None]
        i = choose(["Mira Thornfield, ranger - shoots from afar",
                    "Brother Tolm, lantern priest - heals the party",
                    "Grik, goblin rogue - sneaky stabs",
                    "Go alone"])
        if keys[i]:
            self.recruit(keys[i])

    def recruit(self, key):
        if self.companion:
            if choose([f"Part ways with {self.companion.name} and take this one", "Keep your current companion"]) == 1:
                return False
            say(f"  {self.companion.name} nods stiffly and leaves you to it.")
        self.companion = make_companion(key, self.player.level)
        say(f"  {self.companion.name} joins your party!", "g")
        return True

    def town_mira(self):
        say('\nThe ranger lowers her hood: a scarred young woman with a quiver of grey-fletched arrows. '
            '"Mira. The thralls took my brother Tam from the riverbank. If you\'re going down there, '
            'I\'m going too. I shoot. I don\'t miss much."')
        if choose(["Travel with me, Mira", "Not now"]) == 0:
            self.recruit("mira")

    def town_tolm(self):
        say('\nThe priest has a lantern instead of a holy symbol. "Brother Tolm, of the Lantern. '
            'My chapel lost three novices to the river this month." He looks at your hands. '
            '"You will bleed down there. I can stop it. Usually."')
        if choose(["Come with me, Brother", "Not now"]) == 0:
            self.recruit("tolm")

    def town_grik(self):
        say('\nA goblin in a too-large hat waves a roll of paper. "Map! Map of the crypt! Genuine! '
            'Only ten gold, friend, only ten!"')
        opts = ["Buy the map (10 gold)" if not self.flags.get("map") else "Ask about joining you",
                self.opt("persuasion", 12, "You know the crypt? Come with me, share the reward."),
                self.opt("intimidation", 10, "Hand over that map. Now."),
                "Leave him be"]
        i = choose(opts)
        if i == 0 and not self.flags.get("map"):
            if self.gold >= 10:
                self.gold -= 10
                self.flags["map"] = True
                say('"Pleasure, pleasure!" The map is crude, but the trap markings look... surprisingly real.')
            else:
                say('"No coin, no map. Business is business."')
        elif i == 0 or i == 1:
            if i == 0 or self.check("persuasion", 12):
                say('Grik\'s ears go up. "A share? A real share? Grik is a hero now. Grik always wanted to be."')
                self.recruit("grik")
                self.flags["map"] = True
            else:
                say('"Grik works alone. Grik also lives longer alone."')
        elif i == 2:
            if self.check("intimidation", 10):
                say('He squeaks and throws the map at you. Then he throws himself out the window.')
                self.flags["map"] = True
                self.flags["grik_gone"] = True
            else:
                say('"Ooh, scary. Grik has seen scarier in his soup."')

    def shop(self, greeting="Old Wenna squints at you over her jars."):
        stock = dict(ITEMS)
        extras = {"whetstone": ("Grey-iron whetstone", 60, "+2 weapon damage, permanently."),
                  "ring": ("Ring of warding", 80, "+1 AC, permanently.")}
        while True:
            say(f"\n{greeting} You have {self.gold} gold.", "w")
            keys = list(stock) + [k for k in extras if not self.flags.get(k)]
            labels = [f"{ITEMS[k]['name']:<20} {col(str(ITEMS[k]['price']).rjust(3) + 'g', 'y')}  {ITEMS[k]['desc']} "
                      + col(f"(have {self.inv.get(k, 0)})", "d")
                      if k in ITEMS else
                      f"{extras[k][0]:<20} {col(str(extras[k][1]).rjust(3) + 'g', 'y')}  {extras[k][2]}" for k in keys]
            sell = ["Sell gear from your bag"] if self.bag() else []
            i = choose(labels + sell + ["Leave"], "Buy", hang=27)
            if i == len(keys) + len(sell):
                return
            if i == len(keys):
                bag = self.bag()
                j = choose([f"{item_name(it)} - {col(str(it['value'] // 2) + 'g', 'y')}" for it in bag] + ["Back"],
                           "Sell")
                if j < len(bag):
                    it = bag.pop(j)
                    self.gold += it["value"] // 2
                    say(f"  Sold {it['name']} for {it['value'] // 2} gold.", "y")
                continue
            k = keys[i]
            price = ITEMS[k]["price"] if k in ITEMS else extras[k][1]
            if self.gold < price:
                say('"Come back with more coin, dearie."', "r")
                continue
            self.gold -= price
            if k in ITEMS:
                self.inv[k] = self.inv.get(k, 0) + 1
            else:
                self.flags[k] = True
                if k == "whetstone":
                    self.player.dmg_bonus += 2
                else:
                    self.player.base_ac += 1
            say("  Bought.", "g")

    def ch_road(self):
        title("CHAPTER II - THE ROAD TO THE CRYPT")
        say("The crypt lies a day's walk upriver. Two ways lead there: the Mill Road, where Rourke's gang "
            "holds the old toll bridge, and the marsh path, which people stopped using after the river turned.")
        i = choose(["Take the Mill Road and its bridge", self.opt("survival", 12, "Pick your way through the marsh")])
        if i == 0:
            self.road_bridge()
            if not self.flags.get("bridge_fought"):
                achieve("diplomat")
        else:
            self.road_marsh()
        self.road_pilgrim()

    def road_bridge(self):
        say("\nA wagon is turned across the bridge. Four bandits lounge on it. The biggest, a bald man with a "
            "notched axe and a silver signet on a thong around his neck, stands up.\n"
            '"Toll\'s fifty gold. Price went up. Everything\'s gone up since the river turned."')
        opts, acts = [], []
        if self.gold >= 50:
            opts.append("Pay the 50 gold")
            acts.append("pay")
        opts.append(self.opt("persuasion", 14, "That signet came from the crypt. Let's talk about it."))
        acts.append("persuade")
        opts.append(self.opt("intimidation", 15, "Move the wagon, or I move you."))
        acts.append("intimidate")
        if self.comp_is("grik"):
            opts.append(col("[Grik]", "m") + " Let Grik talk to 'the boys'.")
            acts.append("grik")
        opts.append(self.opt("stealth", 13, "Slip under the bridge along the pilings."))
        acts.append("sneak")
        opts.append("Draw your weapon")
        acts.append("fight")
        act = acts[choose(opts)]
        if act == "pay":
            self.gold -= 50
            say("Rourke bites each coin. \"Pleasure.\" The wagon rolls aside.")
            self.gain_xp(30)
            return
        if act == "grik":
            say('Grik hops onto the wagon. "Rourkey! It\'s Grik! You owe Grik for the thing with the chickens!" '
                "Rourke goes pale, mutters, and tosses the signet at your feet. \"We're square, goblin.\"")
            return self.got_signet(60)
        if act == "persuade":
            if self.check("persuasion", 14):
                say('Rourke fingers the signet. "Cursed thing whispers at night. Keeps calling me \'Your '
                    'Majesty\'." He studies you. "Twenty gold and it\'s yours, and you can cross for free."')
                if self.gold >= 20 and choose(["Pay 20 gold for the signet", "Just cross"]) == 0:
                    self.gold -= 20
                    return self.got_signet(60)
                self.gain_xp(60)
                return
            say('"Nice speech. Still fifty gold. Or blood." The bandits stand.')
        elif act == "intimidate":
            if self.check("intimidation", 15):
                say("Something in your face convinces them. The bandits scatter into the reeds. Rourke backs away, "
                    "trips, and runs, leaving the signet and his purse in the mud.")
                self.gain_gold(25)
                return self.got_signet(60)
            say('Rourke laughs. "Get them, lads."')
        elif act == "sneak":
            if self.check("stealth", 13):
                say("You slip along the slimy pilings and climb up on the far side. Rourke stands with his back "
                    "to you, the signet dangling against his belt.")
                if choose([self.opt("stealth", 15, "Lift the signet"), "Leave it and walk away"]) == 0:
                    if self.check("stealth", 15):
                        say("The thong parts under your knife. Rourke doesn't notice a thing.")
                        return self.got_signet(60)
                    say('"OI!" Rourke spins around. "Thief!"')
                else:
                    self.gain_xp(60)
                    return
            else:
                say("A rotten plank cracks under you. \"Well, well. A rat under my bridge.\"")
        gang = {"story": ["bandit", "rourke"], "normal": ["bandit", "archer", "rourke"],
                "tactician": ["bandit", "bandit", "archer", "rourke"]}[self.difficulty]
        self.flags["bridge_fought"] = True
        result = self.fight(gang, loot=30, drop=1.0, quality=1)
        if result == "fled":
            say("You flee back down the road and take the marsh path instead.")
            self.road_marsh(check=False)
            return
        say("Rourke's signet lies in the mud: a drowned crown engraved in silver.")
        self.got_signet(0)

    def got_signet(self, xp):
        self.flags["signet"] = True
        say("  You take the Silver Signet of Morvane's court. It is cold, and it hums.", "c")
        if xp:
            self.gain_xp(xp)

    def road_marsh(self, check=True):
        say("\nThe marsh smells of iron and old rot. Pale lights drift between the reeds.")
        if check and self.check("survival", 12):
            say("You find the old causeway stones under the water and follow them. Beside the path stands a "
                "half-sunken shrine with a carved lantern.")
            self.marsh_shrine()
            return
        say("You lose the path. Something circles you in the reeds, low and grey. Wolves, gaunt and "
            "black-eyed, drinking from the cursed river.")
        if self.fight(["wolf", "wolf"] + (["wolf"] if self.difficulty != "story" else [])) == "fled":
            say("You run blindly until the reeds thin out and you stumble onto the road again.")
        else:
            say("Past the wolves' den you find a half-sunken shrine with a carved lantern.")
            self.marsh_shrine()

    def marsh_shrine(self):
        i = choose([self.opt("lore", 12, "Read the worn prayer on the stone"), "Leave a coin and move on"])
        if i == 0 and (self.check("lore", 12) or self.player.cls == "Grave Warden"):
            say("You speak the old prayer of the Lantern. The carved flame glows, and warmth settles in your "
                "chest. (Lantern's Blessing: +4 max HP, fully healed.)", "g")
            self.player.max_hp += 4
            self.full_rest()
            self.flags["blessed"] = True
            self.gain_xp(20)
        else:
            say("You leave a coin in the bowl. Something unseen seems grateful.")
            self.gold = max(0, self.gold - 1)

    def road_pilgrim(self):
        say("\nNear the crypt, an old man in a soaked grey robe sits against a milestone, a gash across his leg. "
            '"Please," he says. "The thralls... I only wanted to see my sister."')
        opts, acts = [], []
        if self.inv.get("potion", 0):
            opts.append("Give him a healing draught")
            acts.append("potion")
        if self.player.cls == "Grave Warden" or self.comp_is("tolm"):
            opts.append(col("[Healer]", "m") + " Tend the wound with a prayer")
            acts.append("pray")
        opts.append(self.opt("survival", 12, "Bind the wound with marsh moss"))
        acts.append("bind")
        opts.append("Search his pack while he's weak")
        acts.append("rob")
        opts.append("Leave him")
        acts.append("leave")
        act = acts[choose(opts)]
        helped = False
        if act == "potion":
            self.inv["potion"] -= 1
            helped = True
        elif act == "pray":
            helped = True
        elif act == "bind":
            helped = self.check("survival", 12)
            if not helped:
                say("You make a mess of it. He thanks you anyway and limps off toward the town.")
        elif act == "rob":
            say("He doesn't resist. You find 15 gold and a lantern charm, which you toss away. He just watches you.")
            self.gain_gold(15)
            self.flags["cruel"] = True
            if self.companion:
                say(f"  {self.companion.name} looks at you differently now.", "r")
                self.flags["companion_disgusted"] = True
        else:
            say("You walk on. When you look back, he is praying.")
        if helped:
            say('The colour returns to his face. "I am Aldric. My sister Vell serves in that crypt... or something '
                'serves through her. If you see her, tell her Aldric still keeps the lantern lit."', "c")
            self.flags["aldric"] = True
            self.gain_xp(20)
        pause()

    def ch_camp(self):
        title("CHAPTER III - CAMP AT THE WATCHTOWER")
        say("You make camp in a broken watchtower above the crypt. Below, the river is black as ink, and the "
            "crypt's mouth breathes cold mist. You rest. Your wounds close.")
        self.full_rest()
        talked = False
        while True:
            print()
            opts = ["Talk with " + (self.companion.name if self.companion else "the fire"), "Character sheet",
                    "Descend into the crypt at dawn"]
            i = choose(opts)
            if i == 0 and not talked:
                talked = True
                self.camp_talk()
            elif i == 0:
                say("You've already talked tonight.")
            elif i == 1:
                self.sheet()
            else:
                return

    def camp_talk(self):
        c = self.companion
        if not c:
            say("You talk to the fire. The fire does not answer, but you sort out your thoughts.")
            if self.check("insight", 12):
                say("You fall asleep clear-headed. (+1 max focus)", "g")
                self.player.max_focus += 1
                self.player.focus += 1
            return
        if self.flags.get("companion_disgusted"):
            say(f"{c.name} sits on the far side of the fire and won't meet your eye. \"Let's just get this done.\"")
            return
        lines = {
            "mira": ("Mira turns a small wooden fish over in her fingers, again and again.",
                     "\"Tam carved it. He was nine.\" She finally cries, quietly. \"Thank you for not telling me "
                     "he's alive.\" She restrings her bow. \"I'll keep you alive instead.\""),
            "tolm": ("Tolm keeps his lantern lit even though the fire is bright enough.",
                     "\"I haven't felt the Lantern answer me since the river turned,\" he admits. \"But you're "
                     "here. Maybe that's the answer.\" He smiles for the first time."),
            "grik": ("Grik is polishing a dented tin badge he made himself. It says 'HERO'.",
                     "\"Everyone laughs at Grik,\" he mutters. \"Grik is small, Grik steals. But Grik came.\" "
                     "You pin the badge on him properly. He sits up very straight."),
        }
        key = c.tags[-1].split(":")[1]
        say(lines[key][0])
        if self.check("insight", 12):
            say(lines[key][1], "c")
            say(f"  You and {c.name} have bonded. (+1 to their attacks, +5 max HP)", "g")
            c.atk_bonus += 1
            c.max_hp += 5
            c.hp = c.max_hp
            self.flags["bond"] = True
        else:
            say(f"{c.name} says little, and you don't push. The night is long and quiet.")

    def ch_crypt(self):
        title("CHAPTER IV - THE CRYPT OF MORVANE")
        say("Stone steps lead down into water up to your ankles. A bronze gate blocks the way, its face carved "
            "as a weeping king. As you approach, the lips move:\n")
        say('"I have a mouth but never eat. I have a bed but never sleep. I run, but never walk. '
            'What am I?"', "c")
        if "riddle" in self.flags.get("rumours", []):
            say("  (Hesta's words come back to you: the thing that made this town, that runs but never walks.)", "d")
        studied = forced = False
        wrong = 0
        while True:
            opts, acts = ["Answer the riddle"], ["answer"]
            if not studied:
                opts.append(self.opt("lore", 12, "Study the carvings around the gate"))
                acts.append("study")
            if not forced:
                opts.append(self.opt("athletics", 15, "Force the gate open"))
                acts.append("force")
            act = acts[choose(opts)]
            if act == "answer":
                a = ask("Your answer: ").lower().strip(" .!?")
                if a.split()[-1:] in (["river"], ["stream"]):
                    say("The bronze face smiles. With a groan, the gate swings inward.", "g")
                    self.gain_xp(30)
                    break
                wrong += 1
                say("The mouth spits a jet of black water at you!", "r")
                self.hurt_party("1d6", "the water jet")
                if wrong >= 3:
                    say("After the third wrong answer, the face sighs and the gate grinds open anyway. "
                        "Apparently even curses get bored.")
                    break
            elif act == "study":
                studied = True
                if self.check("lore", 12):
                    say("The carvings show a riverbed, the river's mouth, and water running through the town. "
                        "The answer is obvious now.")
                else:
                    say("Fish, crowns, more fish. Nothing makes sense.")
            else:
                forced = True
                if self.check("athletics", 15):
                    say("You heave. Metal shrieks, and the gate gives way.", "g")
                    self.gain_xp(30)
                    break
                self.hurt_party("1d4", "strained muscles and a slammed gate")
        self.crypt_hall()
        self.crypt_sarcophagus()

    def crypt_hall(self):
        say("\nA long hall of drowned statues. The floor tiles are uneven, some slightly raised.")
        if self.flags.get("map"):
            say("Grik's map marks this hall with a skull and the words 'NO STEP ON SQUARES'. You don't. "
                "Hidden blades stay in the walls.", "g")
        elif self.check("perception", 13):
            say("You spot the pressure plates and the blade slots in the walls. You guide everyone through.", "g")
            self.gain_xp(20)
        else:
            say("Click. Blades scythe out from the walls!", "r")
            self.hurt_party("2d6", "the blades")
        say("\nAt the end of the hall, the statues move. Water pours from their stone mouths, and inside them "
            "are bones.")
        hall = {"story": ["skeleton", "skeleton"], "normal": ["skeleton", "thrall"],
                "tactician": ["skeleton", "skeleton", "thrall"]}[self.difficulty]
        self.fight(hall, can_flee=False, loot=20)

    def crypt_sarcophagus(self):
        say("\nA side chamber holds a single sarcophagus carved with a weeping queen. Something scratches, "
            "faintly, from inside.")
        read = False
        while True:
            opts, acts = [], []
            if not read:
                opts.append(self.opt("lore", 13, "Read the inscription"))
                acts.append("read")
            if self.flags.get("isel"):
                opts.append("Speak the queen's name: Isel")
                acts.append("name")
            opts += ["Pry the lid open", "Leave it alone"]
            acts += ["open", "leave"]
            act = acts[choose(opts)]
            if act == "read":
                read = True
                if self.check("lore", 13):
                    say('"Here lies ISEL, who refused the crown and was drowned for it. Speak her name and she '
                        'will know you are no servant of the king."')
                    self.flags["isel"] = True
                else:
                    say("The script is old and the water has worn it smooth.")
            elif act == "name":
                say("The scratching stops. The lid slides aside on its own. Inside, a peaceful skeleton holds a "
                    "coral charm, which it lets go as you reach for it.", "g")
                self.give_charm()
                self.gain_xp(50)
                return
            elif act == "open":
                say("The lid crashes down and a GHOUL lunges out, starving for a hundred years!", "r")
                self.fight(["ghoul"], can_flee=False, drop=1.0)
                say("Under the ghoul's nest, among the bones, lies a coral charm.")
                self.give_charm()
                return
            else:
                say("Some doors are better left closed.")
                return

    def give_charm(self):
        self.flags["charm"] = True
        self.player.base_ac += 1
        self.player.tags.append("steadfast")
        say("  You take Isel's Tidebreaker: +1 AC and you can no longer be stunned.", "c")

    def ch_sanctum(self):
        title("CHAPTER V - THE SANCTUM")
        say("The passage opens into a flooded chapel. A woman in coral-crusted vestments kneels at the edge of "
            "a black pool, chanting. Ropes of water rise from the pool and wrap her wrists. She turns, and "
            "her eyes are the colour of the river.\n"
            '"The King is waking," she says in two voices at once. "You will kneel, or you will drown."')
        dc = 15
        insight_done = False
        while True:
            opts, acts = [], []
            if not insight_done:
                opts.append(self.opt("insight", 13, "Study her"))
                acts.append("insight")
            if self.flags.get("aldric") and dc > 10:
                opts.append(col("[Aldric]", "m") + ' "Aldric still keeps the lantern lit."')
                acts.append("aldric")
            opts.append(self.opt("persuasion", dc, "Urge her to break free of the crown"))
            acts.append("persuade")
            opts.append("Attack her")
            acts.append("fight")
            act = acts[choose(opts)]
            if act == "insight":
                insight_done = True
                if self.check("insight", 13):
                    say("Her own voice is fighting the other one. The water ropes are not ornaments: they are "
                        "chains, and they lead into the pool. She is a prisoner, not a priestess.", "c")
                    dc = min(dc, 12)
                else:
                    say("You see only a fanatic and her cold, terrible faith.")
            elif act == "aldric":
                dc = 10
                say("She freezes. The second voice stutters. \"Al...dric?\" A tear cuts through the river "
                    "water on her face.", "c")
            elif act == "persuade":
                if self.check("persuasion", dc):
                    say("\"I... am not his.\" Vell screams and wrenches her wrists free. The water chains shatter "
                        "like glass, and from deep in the pool comes a roar of pain.\n"
                        '"He has lost my strength," she gasps. "Go. I will help you as I can."', "g")
                    self.flags["vell_freed"] = True
                    achieve("vell")
                    self.gain_xp(100)
                    say("  Vell presses her coral-bound reliquary into your hands.", "c")
                    self.find_item(quality=1)
                    pause()
                    return
                say("\"Lies!\" The two voices become one. \"KNEEL!\"", "r")
                break
            else:
                break
        self.fight(["vell", "thrall"], can_flee=False, loot=40, drop=1.0, quality=1)
        self.flags["vell_dead"] = True
        say("Vell sinks into the shallows. Her last breath sounds, strangely, like relief.")
        pause()

    def ch_boss(self):
        title("CHAPTER VI - THE DROWNED KING")
        say("The pool rises like a wave and stands up. Inside the water stands a king in rusted armour, a crown "
            "of black coral on his brow and a trident in his hand. His beard is weed, his eyes are pearls.\n"
            '"Another head for my crown," says MORVANE, THE DROWNED KING. "Kneel."')
        say("\nYou do not kneel.", "w")
        pause()

        def setup(b, enemies):
            boss = enemies[0]
            if self.flags.get("signet"):
                say("The silver signet in your pack burns cold. Morvane flinches: his own seal is turned "
                    "against him. (Morvane's AC is lowered by 2.)", "c")
                boss.base_ac -= 2
            if self.flags.get("vell_freed"):
                say("Without Vell's strength, the king's watery body is thinner. (Morvane starts badly hurt.)", "c")
                boss.hp -= round(boss.max_hp * 0.25)

            def hook(bt):
                if bt.round == 3 and self.flags.get("vell_freed") and boss.alive:
                    say("\nVell's voice rings out from the passage, and the water around Morvane freezes solid!", "c")
                    boss.status["stun"] = 1
                if "phase2" in boss.used and self.flags.get("aldric") and not bt.__dict__.get("aldric_done"):
                    bt.aldric_done = True
                    say("\nA warm light floods the chamber. Old Aldric stands in the doorway, lantern raised, "
                        "praying with everything he has.", "y")
                    for u in bt.allies(self.player):
                        bt.heal(u, roll("2d8"))
            b.hooks.append(hook)

        self.fight(["morvane"], can_flee=False, setup=setup, drop=1.0, quality=2)
        say("Morvane comes apart into ordinary river water. It splashes to the floor, warm for the first "
            "time in three weeks. Only the crown remains, black coral, lying in the shallows.")

    def ch_epilogue(self):
        title("EPILOGUE - THE CROWN OF TIDES")
        say("The crown lies at your feet. It whispers your name, and it promises things: a kingdom under the "
            "river, a court that will never leave you, a death that will never come.")
        opts, acts = ["Shatter the crown", "Put it on", "Take it to the council for the reward"], \
                     ["shatter", "wear", "council"]
        if self.flags.get("vell_freed"):
            opts.insert(2, "Give it to Vell to keep sealed forever")
            acts.insert(2, "vell")
        act = acts[choose(opts)]
        print()
        if act == "shatter":
            say("You bring the crown down on the altar stone. It cracks with a sound like a breaking wave. "
                "Upstream, the river runs clear by morning.", "g")
        elif act == "wear":
            say("The crown fits perfectly. The water rises to meet you, cool and loving. Your companions shout "
                "something, but you can't hear them over the beautiful singing.\n\n"
                "In Greywater they say the crypt bells ring again at midnight, and the new king is kinder than "
                "the old one. Mostly.", "m")
        elif act == "vell":
            say("Vell takes the crown in her shaking hands and wraps it in her stole. \"I know its voice. It "
                "will not trick me twice.\" She becomes the crypt's keeper, and the river runs clear.", "g")
        else:
            say("The council pays you the reward twice over for the 'artifact', and puts it in a glass case in "
                "the town hall. The river clears... mostly. Some nights the case is found open.", "y")
            self.gain_gold(300)
        if act != "council":
            self.gain_gold(300)
        lines = []
        if self.companion and act != "wear":
            key = self.companion.tags[-1].split(":")[1]
            bonded = self.flags.get("bond")
            lines.append({
                "mira": "Mira finds Tam's name carved on the crypt wall and finally takes his wooden fish home."
                        + (" She stays in Greywater and keeps a spare arrow for you." if bonded else ""),
                "tolm": "Brother Tolm's lantern burns with real light again."
                        + (" He says the Lantern spoke your name." if bonded else ""),
                "grik": "Grik tells the story in every tavern, a little bigger each time."
                        + (" He still wears the HERO badge." if bonded else ""),
            }[key])
        if self.flags.get("aldric"):
            lines.append("Aldric " + ("embraces his sister at the crypt door." if self.flags.get("vell_freed")
                                       else "lights a lantern for his sister every night."))
        if self.flags.get("cruel"):
            lines.append("And somewhere on the road, an old man you robbed tells people not to trust heroes.")
        if self.flags.get("signet") and act != "wear":
            lines.append("The silver signet you leave on Isel's tomb, where it belongs.")
        for l in lines:
            say("\n" + l)
        p = self.player
        title("THE END")
        if act == "shatter":
            achieve("crownbreaker")
        if self.chapter == 6:  # the story itself (the map mode borrows this ending too)
            if not self.flags.get("potions_used"):
                achieve("no_potions")
            if not self.companion:
                achieve("solo")
        say(f"{p.name}, level {p.level} {p.origin} {p.cls}. {p.xp} XP, {self.gold} gold.")
        say("Thanks for playing The Drowned Crown.", "c")
        pause()


# --------------------------------------------------------- endless depths ---

ENDLESS_SAVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "endless-save.json")
ENDLESS_BEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "endless-best.json")
ENDLESS_TIERS = [(1, ["wolf", "bandit", "archer"]),
                 (4, ["bandit", "archer", "skeleton", "wolf"]),
                 (7, ["skeleton", "thrall", "wolf", "archer"]),
                 (10, ["skeleton", "thrall", "ghoul", "archer"]),
                 (14, ["thrall", "ghoul", "skeleton", "ghoul"])]
ENDLESS_BOSSES = [("Rourke's ghost crew", ["rourke", "bandit", "archer"]),
                  ("The crypt ghoul's nest", ["ghoul", "skeleton", "skeleton"]),
                  ("A drowned priestess", ["vell", "thrall"]),
                  ("An echo of the Drowned King", ["morvane"])]


def endless_scores():
    try:
        with open(ENDLESS_BEST, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def show_endless_scores():
    scores = endless_scores()
    section("Deepest runs")
    if not scores:
        say("  Nobody has gone down yet.", "d")
    for i, s in enumerate(scores, 1):
        say(f"  {i}. depth {s['depth']:>3}  {s['name']:<16} level {str(s['level']):<6} {s['cls']:<14} "
            f"{s['difficulty']}")


class Endless:
    """The Endless Depths: room after room, deeper and harder, until you fall or walk away."""

    def __init__(self, game):
        self.g = game
        self.st = game.flags.setdefault("endless", {"depth": 0, "supplies": 3})

    @property
    def depth(self):
        return self.st["depth"]

    def dc(self, base=10):
        return min(20, base + self.depth // 3)

    def run(self):
        global HUD
        HUD = self.g.hud
        try:
            while True:
                self.st["depth"] += 1
                self.g.save(ENDLESS_SAVE)
                self.room()
                if self.depth >= 10:
                    achieve("depth10")
                if self.depth >= 25:
                    achieve("depth25")
                if self.depth % 5 == 0:
                    self.st["supplies"] += 1
                    say(f"\n  You find a cache of camp supplies (+1, now {self.st['supplies']}).", "g")
                if not self.between():
                    self.finish("You climb back to the surface, alive.")
                    return
        except GameOver:
            self.finish(None)
            pause()

    # -- rooms
    def room(self):
        d = self.depth
        title(f"THE ENDLESS DEPTHS - DEPTH {d}")
        if d % 5 == 0:
            name, kinds = ENDLESS_BOSSES[(d // 5 - 1) % len(ENDLESS_BOSSES)]
            helpers = 0 if d == 5 else min(len(kinds) - 1, 1 + d // 20)
            say(f"The air turns cold and heavy. {name} waits here, guarding the way down.", "r")
            self.battle(kinds[:1 + helpers], can_flee=False, loot=30 + 4 * d, drop=1.0,
                        quality=2 if d >= 15 else 1)
            return
        r = random.random()
        if r < 0.55:
            self.ambush()
        elif r < 0.9:
            random.choice([self.ev_bridge, self.ev_idol, self.ev_sentries, self.ev_survivor,
                           self.ev_corridor, self.ev_shrine])()
        else:
            self.ev_treasure()

    def pool(self):
        return [kinds for start, kinds in ENDLESS_TIERS if self.depth >= start][-1]

    def scale(self, b, enemies):
        d = self.depth
        for e in enemies:
            e.max_hp = e.hp = round(e.max_hp * (1 + 0.07 * (d - 1)))
            e.atk_bonus += (d - 1) // 4
            e.dmg_bonus += (d - 1) // 5
            e.base_ac += (d - 1) // 8
            e.xp = round(e.xp * (1 + 0.04 * d))

    def battle(self, kinds, can_flee=True, loot=0, ambushed=None, drop=0.3, quality=0):
        def setup(b, enemies):
            self.scale(b, enemies)
            if ambushed:
                def hook(bt):
                    if bt.round == 1:
                        say("  You strike while they sleep!", "y")
                        for e in enemies:
                            e.status["stun"] = 1
                b.hooks.append(hook)
        return self.g.fight(kinds, can_flee=can_flee, setup=setup, loot=loot, drop=drop, quality=quality)

    def ambush(self):
        n = min(4, 1 + (self.depth + 2) // 4)
        kinds = [random.choice(self.pool()) for _ in range(n)]
        names = ", ".join(sorted({make_enemy(k, "normal").name.lower() for k in kinds}))
        say(f"Shapes move in the dark ahead: {names}. They have seen you.")
        self.battle(kinds, loot=5 + 2 * self.depth)

    def xp(self):
        return 15 + 2 * self.depth

    def ev_bridge(self):
        g = self.g
        say("A rope bridge sways over a chasm of black water. Half the planks are gone.")
        i = choose([g.opt("athletics", self.dc(), "Cross it quickly"),
                    g.opt("survival", self.dc(11), "Find a safer way down the cliff")])
        skill = ["athletics", "survival"][i]
        if g.check(skill, self.dc() if i == 0 else self.dc(11)):
            say("You make it across without a scratch.", "g")
            g.gain_xp(self.xp())
        else:
            say("A rope snaps. You crash against the rocks before you scramble up.", "r")
            g.hurt_party(f"1d6+{self.depth // 3}", "the fall")

    def ev_idol(self):
        g = self.g
        say("A coral idol stands in a niche, whispering in a dead king's voice.")
        i = choose([g.opt("lore", self.dc(), "Decipher its whispers"),
                    g.opt("athletics", self.dc(12), "Smash it and see what's inside"), "Leave it alone"])
        if i == 2:
            say("You walk on. The whispering follows you for a while.")
            return
        if g.check("lore" if i == 0 else "athletics", self.dc() if i == 0 else self.dc(12)):
            if i == 0:
                say("It is a prayer of rest. Your mind clears completely.", "g")
                for u in g.party():
                    u.focus = u.max_focus
            else:
                say("The idol cracks open. Old coins spill out.", "g")
                g.gain_gold(15 + 3 * self.depth)
            g.gain_xp(self.xp())
        else:
            say("The whispers claw at your thoughts.", "r")
            g.hurt_party(f"1d6+{self.depth // 4}", "the whispers")

    def ev_sentries(self):
        g = self.g
        n = min(4, 1 + (self.depth + 2) // 4)
        kinds = [random.choice(self.pool()) for _ in range(n)]
        say(f"{n} figures slump around a dead campfire, asleep. A purse hangs from a belt.")
        i = choose([g.opt("stealth", self.dc(), "Sneak past and lift the purse"),
                    "Attack while they sleep (they lose their first turn)", "Back away quietly"])
        if i == 2:
            say("You slip away the way you came and find another path down.")
            return
        if i == 0:
            if g.check("stealth", self.dc()):
                say("Not one of them stirs. The purse is heavy.", "g")
                g.gain_gold(10 + 3 * self.depth)
                g.gain_xp(self.xp())
                return
            say("A loose stone clatters. Eyes snap open!", "r")
            self.battle(kinds, loot=5 + 2 * self.depth)
            return
        self.battle(kinds, loot=5 + 2 * self.depth, ambushed=True)

    def ev_survivor(self):
        g = self.g
        say("A wounded delver sits against the wall, clutching a lantern. \"Help me... or don't.\"")
        opts, acts = [], []
        if g.inv.get("potion", 0):
            opts.append("Give a healing draught")
            acts.append("give")
        opts += [g.opt("insight", self.dc(), "Ask what lies below"),
                 g.opt("intimidation", self.dc(11), "Demand the lantern and the pack"), "Walk on"]
        acts += ["insight", "rob", "leave"]
        act = acts[choose(opts)]
        if act == "give":
            g.inv["potion"] -= 1
            say("\"Bless you.\" Pressed into your hand: a lucky charm and a map of the next stair.", "g")
            g.flags["inspiration"] = min(MAX_INSPIRATION, g.flags.get("inspiration", 0) + 1)
            say(f"  You gain Inspiration ({g.flags['inspiration']}/{MAX_INSPIRATION}).", "y")
            g.gain_xp(self.xp() * 2)
        elif act == "insight":
            if g.check("insight", self.dc()):
                say("\"Camp at the third bend; the water there is clean.\" (+1 camp supply)", "g")
                self.st["supplies"] += 1
                g.gain_xp(self.xp())
            else:
                say("He rambles about crowns and drowning. Nothing useful.")
        elif act == "rob":
            if g.check("intimidation", self.dc(11)):
                say("He hands everything over, shaking.", "y")
                g.inv["potion"] = g.inv.get("potion", 0) + 1
                g.gain_gold(10 + 2 * self.depth)
            else:
                say("He spits at you and limps off into the dark with his pack.", "r")
        else:
            say("You leave him to his lantern.")

    def ev_corridor(self):
        g = self.g
        say("A long corridor of carved faces. The floor tiles are not quite level.")
        if g.check("perception", self.dc()):
            say("You spot the pressure plates and, behind a loose face, a hidden cache.", "g")
            k = random.choice(["potion", "tonic", "bomb"])
            g.inv[k] = g.inv.get(k, 0) + 1
            say(f"  Inside: {ITEMS[k]['name']}.", "g")
            g.gain_xp(self.xp())
        else:
            say("Click. Darts hiss out of the walls!", "r")
            g.hurt_party(f"2d4+{self.depth // 3}", "the darts")

    def ev_shrine(self):
        g = self.g
        cost = 20 + 3 * self.depth
        say("A small shrine of the Lantern glows in the dark, untouched by the river.")
        opts = ["Pray (heals the party fully)"]
        if g.gold >= cost:
            opts.append(f"Leave an offering of {cost} gold (+3 max HP for good, and a full heal)")
        opts.append("Walk past")
        i = choose(opts)
        if opts[i].startswith("Pray") or opts[i].startswith("Leave"):
            if opts[i].startswith("Leave"):
                g.gold -= cost
                g.player.max_hp += 3
                say("The flame flares gold. You feel sturdier. (+3 max HP)", "g")
            g.full_rest()
            say("Warm light washes over you. Every wound closes.", "g")

    def ev_treasure(self):
        g = self.g
        say("An old chest sits in a dry alcove, its lock rusted through.")
        loot = random.choice(["potion", "tonic", "bomb", "gold", "gear", "gear"])
        if loot == "gold":
            g.gain_gold(20 + 4 * self.depth)
        elif loot == "gear":
            g.find_item(quality=1 if self.depth >= 8 else 0)
        else:
            g.inv[loot] = g.inv.get(loot, 0) + 1
            say(f"  Inside: {ITEMS[loot]['name']}.", "g")

    # -- between rooms
    def between(self):
        g = self.g
        while True:
            print()
            say(f"You cleared depth {self.depth}. The stairs lead further down.", "w")
            opts, acts = [f"Go deeper (depth {self.depth + 1})"], ["deeper"]
            if self.st["supplies"]:
                opts.append(f"Make camp ({self.st['supplies']} supplies): heal half your wounds, restore focus")
                acts.append("camp")
            if self.depth % 5 == 0:
                opts.append("Trade with the wandering merchant")
                acts.append("shop")
            opts += ["Character sheet", f"Leave the depths and keep your score (depth {self.depth})"]
            acts += ["sheet", "leave"]
            act = acts[choose(opts)]
            if act == "deeper":
                return True
            if act == "leave":
                return False
            if act == "camp":
                self.st["supplies"] -= 1
                for u in g.party():
                    u.hp = min(u.max_hp, u.hp + u.max_hp // 2)
                    u.focus = u.max_focus
                say("You rest by a small fire. Wounds close and minds clear.", "g")
            elif act == "shop":
                g.shop("A merchant with a lantern and no shadow spreads out his wares.")
            else:
                g.sheet()

    def finish(self, message):
        g, p = self.g, self.g.player
        depth = self.depth if message else self.depth - 1
        if message:
            say("\n" + message, "g")
        title(f"THE ENDLESS DEPTHS - {p.name.upper()} REACHED DEPTH {max(depth, 0)}")
        paragon = g.flags.get("paragon", 0)
        entry = dict(depth=max(depth, 0), name=p.name[:16], level=f"{p.level}" + (f"+P{paragon}" if paragon else ""),
                     cls=p.cls, difficulty=g.difficulty)
        scores = sorted(endless_scores() + [entry], key=lambda s: -s["depth"])[:5]
        if any(s is entry for s in scores):
            if scores[0] is entry:
                say("  A new record!", "y")
            try:
                with open(ENDLESS_BEST, "w", encoding="utf-8") as f:
                    json.dump(scores, f, indent=1)
            except OSError:
                pass
        show_endless_scores()
        if os.path.exists(ENDLESS_SAVE):
            os.remove(ENDLESS_SAVE)


def start_endless(game=None):
    """New run (or the story hero, if given), with an intro."""
    if game is None:
        game = Game()
        game.create_character()
        game.pick_companion()
    game.flags.setdefault("endless", {"depth": 0, "supplies": 3})
    title("THE ENDLESS DEPTHS")
    say("Below the crypt of Morvane the stairs go on, down and down, further than any map. Every depth is "
        "colder and every foe stronger. Nobody has found the bottom.\n\n"
        "Every 5th depth a guardian bars the way. You start with 3 camp supplies and find one more after "
        "each guardian. Walk away whenever you like: your deepest depth goes on the board.")
    pause()
    Endless(game).run()


HELP = """How to play:
- Pick options by typing their number and pressing Enter.
- Purple [Skill DC x, 55%] options are skill checks: d20 + your bonus must reach the DC.
  The percentage is your chance. Trained skills add your proficiency bonus.
- Natural 20 on a skill check: critical success and you gain Inspiration (max 3). Spend it to reroll
  a failed check. Natural 1: critical failure, you lose 2 focus.
- Natural 20 on an attack is a critical hit (double dice). Natural 1 is a fumble: you are left
  exposed, lose focus, hit an ally or hurt yourself. Enemies fumble too.
- Saving throws: a natural 20 always resists, a natural 1 always fails.
- Combat is turn-based. Attacks roll d20 + ability modifier + proficiency against the target's AC.
  Abilities cost focus. Defending gives +2 AC and 1 focus. You regain half your focus after each fight.
- Advantage means rolling two d20s and keeping the higher; disadvantage keeps the lower.
- Talking, sneaking or scaring your way past a fight gives as much XP as winning it.
- In battle, everything that happened since your last turn is shown in a framed battle log.
- Each enemy shows its next move ("next: ...") and its weak spots and resistances. A weak spot takes
  x1.5 damage, a resistance halves it. Target menus show your chance to hit each enemy.
- Gear (weapon, armour, trinket) drops from fights and chests: common, rare or legendary. Manage it
  from the character sheet. Achievements are listed on the main menu.
- The game saves automatically at the start of each chapter. If you fall, continue from there.
- The Endless Depths: an endless run of fights, skill-check events and guardians (every 5th depth),
  getting harder as you go. Camp supplies heal you between depths. Past level 5 you gain Paragon
  levels. Leave whenever you like; your deepest depth goes on the board."""


def main():
    global HUD
    if "--seed" in sys.argv:
        random.seed(int(sys.argv[sys.argv.index("--seed") + 1]))
    while True:
        HUD = None
        title("THE DROWNED CROWN")
        say("A small tale of a black river, a dead king and the choices you make.".center(WIDTH), "d")
        print()
        has_save = os.path.exists(SAVE_FILE)
        n_done = len((unlocked() | ACH_SESSION) & set(ACHIEVEMENTS))
        opts = ["New game"] + (["Continue"] if has_save else []) \
            + ["The Endless Depths (endless mode)", f"Achievements ({n_done}/{len(ACHIEVEMENTS)})",
               "How to play", "Quit"]
        c = opts[choose(opts)]
        if c == "Quit":
            say("The river keeps your secrets. Farewell.")
            return
        if c.startswith("Achievements"):
            show_achievements()
            continue
        if c == "How to play":
            say(HELP)
            pause()
            continue
        try:
            if c.startswith("The Endless"):
                endless_menu()
                continue
            if c == "Continue":
                game = Game.load()
                say(f"\nWelcome back, {game.player.name}.", "c")
            else:
                game = Game()
                game.create_character()
            game.play()
            HUD = None
            print()
            if choose([f"Take {game.player.name} down into the Endless Depths (keeps everything)",
                       "Back to the menu"], "The story is over. Go on?") == 0:
                start_endless(game)
        except GameOver:
            pause()


def endless_menu():
    global HUD
    while True:
        HUD = None
        title("THE ENDLESS DEPTHS")
        say("Down and down, deeper and harder, until you fall or walk away.".center(WIDTH), "d")
        print()
        show_endless_scores()
        print()
        saved = None
        if os.path.exists(ENDLESS_SAVE):
            try:
                saved = Game.load(ENDLESS_SAVE)
            except (OSError, ValueError, KeyError):
                saved = None
        opts = ["New run"]
        if saved:
            opts.append(f"Continue: {saved.player.name}, level {saved.player.level} {saved.player.cls}, "
                        f"at depth {saved.flags['endless']['depth']}")
        opts.append("Back")
        c = opts[choose(opts)]
        if c == "Back":
            return
        if c.startswith("Continue"):
            saved.flags["endless"]["depth"] -= 1  # the room you were in starts again
            say(f"\nWelcome back, {saved.player.name}.", "c")
            Endless(saved).run()
        else:
            start_endless()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
        say("The river keeps your secrets. Farewell.")

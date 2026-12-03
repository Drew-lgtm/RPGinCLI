#!/usr/bin/env python3
"""The Drowned Crown: Explorer - the same heroes, but on a map made of characters.

Walk with the arrow keys or WASD. You are @, enemies are letters, walls are #.
Bump into an enemy to start the turn-based battle from drowned_crown.py, so your
class, abilities and talents work exactly as in the story game.

Run:  python explorer.py
"""
import json
import os
import random
import shutil
import sys
from collections import deque

import drowned_crown as dc

W, H = 60, 16
FLOORS = 5
SAVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "explorer-save.json")
NAMES = {1: "The Flooded Stair", 2: "Bandit Cellars", 3: "The Bone Gallery",
         4: "The Weeping Chapel", 5: "The Drowned Throne"}
DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]
BLOCK_SIGHT = set("#+L%")
MOB_WALK = set(".'^$!=k&?>*")

TILE_STYLE = {"#": "34", ".": "", "~": "36", "+": "33", "L": "1;31", "'": "33", "%": "2;33",
              "^": "1;31", "$": "1;33", "!": "32", "=": "33", "k": "1;33", "&": "1;36",
              "?": "35", ">": "1;32", "*": "1;35"}
CLASS_STYLE = {"Ashblade": "1;31", "Hexweaver": "1;35", "Grave Warden": "1;37",
               "Shadowdancer": "1;34", "Hedge Gambler": "1;33", "Wanderer": "1;36"}
MOBS = {"wolf": ("w", "33", "fast"), "bandit": ("b", "31", "normal"), "archer": ("a", "1;31", "normal"),
        "rourke": ("R", "1;31", "normal"), "skeleton": ("s", "37", "normal"),
        "thrall": ("t", "32", "slow"), "ghoul": ("G", "35", "normal"),
        "vell": ("V", "1;36", "still"), "morvane": ("K", "1;35", "still")}
COMPANION_GLYPH = {"mira": "M", "tolm": "T", "grik": "g"}
MOB_NAMES = {"wolf": "wolf", "bandit": "bandit", "archer": "archer", "rourke": "Rourke (boss)",
             "skeleton": "skeleton", "thrall": "thrall", "ghoul": "ghoul", "vell": "Sister Vell (boss)",
             "morvane": "Drowned King (boss)"}
ITEM_NAMES = {">": "stairs down", "*": "the crown", "k": "key", "$": "gold", "!": "healing draught",
              "=": "chest", "&": "shrine (heals)", "?": "stranger"}
OBSTACLE_NAMES = {"L": "locked door (key or Athletics check)", "%": "rubble (Athletics check)",
                  "+": "door", "^": "trap"}
TERRAIN_NAMES = {"~": "deep water", "#": "wall"}
LEGEND_LINES = 3
LOG_LINES = 4
LOG_WIDTH = 73  # "| > " + text + " |" = 79 columns


def layout():
    """(legend lines, log lines) for the terminal height. The screen is 19 rows plus these two, so:
    26+ rows -> 3 + 4, 25 rows -> 2 + 4, 24 rows (the minimum) -> 2 + 3."""
    rows = shutil.get_terminal_size((80, 24)).lines
    return (3 if rows >= 26 else 2), (4 if rows >= 25 else 3)
SPAWN = {1: ["wolf", "bandit", "archer"], 2: ["bandit", "archer", "skeleton", "wolf"],
         3: ["skeleton", "thrall", "skeleton", "ghoul"], 4: ["thrall", "ghoul", "skeleton", "ghoul"]}

HELP = """Keys
  Arrow keys / WASD   move (bump into things to interact)
  .  or  Space        wait a turn
  h                   drink a healing draught
  c                   character sheet
  l                   show/hide the legend under the map (it lists what you can see right now)
  i                   this help
  q                   back to the menu (progress is saved when a floor begins)

Map
  @ you        M T g your companion       w b a R s t G V K enemies (dim = asleep)
  #  wall      ~  deep water (impassable)  +  door (bump to open)
  L  locked door: use a key (k) or force it (Athletics)
  %  rubble: break it with Athletics        ^  trap (hidden until you trip or spot it)
  $  gold   !  healing draught   =  chest   &  shrine (full heal)   ?  a stranger
  >  stairs down                   *  the crown

Dice: a natural 20 on a skill check gives Inspiration (max 3), which lets you reroll a failed
check. A natural 1 costs 2 focus. In battle a natural 20 is a critical hit and a natural 1 a fumble.

Sleeping enemies wake when you get close; stealth helps. Hit a sleeper and it loses its first turn.
Awake enemies chase you until you are about 12 steps away. Fleeing a battle freezes them for three turns."""


def paint(ch, code):
    if dc.NO_COLOR or not code:
        return ch
    return f"\033[{code}m{ch}\033[0m"


def flush_keys():
    """Drop key presses still waiting (e.g. a held arrow key) so they don't leak into prompts."""
    try:
        if os.name == "nt":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        elif sys.stdin.isatty():
            import termios
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:
        pass


def read_key():
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(msvcrt.getwch(), "")
        if ch == "\x03":
            raise KeyboardInterrupt
        return "enter" if ch == "\r" else ch.lower()
    if not sys.stdin.isatty():
        line = input()
        return line[:1].lower() or "."
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        # Read raw bytes from the file descriptor: sys.stdin's buffer would swallow the rest of an
        # arrow-key sequence (ESC [ C) and select() would then report nothing left to read.
        data = os.read(fd, 1)
        if not data:
            raise EOFError
        if data == b"\x1b":
            while len(data) < 3 and select.select([fd], [], [], 0.05)[0]:
                data += os.read(fd, 1)
            if len(data) == 3 and data[1:2] in (b"[", b"O"):
                return {b"A": "up", b"B": "down", b"D": "left", b"C": "right"}.get(data[2:], "")
            return "esc" if len(data) == 1 else ""
        if data[0] >= 0x80:
            while select.select([fd], [], [], 0)[0] and len(data) < 4:
                data += os.read(fd, 1)
        ch = data.decode("utf-8", "replace")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    if ch == "\x03":
        raise KeyboardInterrupt
    return "enter" if ch in ("\r", "\n") else ch.lower()


# ------------------------------------------------------------ level building ---

class Mob:
    def __init__(self, kind, x, y, asleep):
        self.kind, self.x, self.y, self.asleep = kind, x, y, asleep


class Floor:
    def __init__(self, grid, start, mobs, hidden, vault, name, event=None):
        self.grid, self.start, self.mobs = grid, start, mobs
        self.hidden, self.vault, self.name, self.event = hidden, vault, name, event


def bfs(grid, start, passable, limit=None):
    dist = {start: 0}
    q = deque([start])
    while q:
        x, y = q.popleft()
        d = dist[(x, y)]
        if limit is not None and d >= limit:
            continue
        for dx, dy in DIRS:
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in dist and passable(grid[ny][nx]):
                dist[(nx, ny)] = d + 1
                q.append((nx, ny))
    return dist


def make_floor(num, rng):
    while True:
        f = _try_floor(num, rng)
        if f:
            return f


def _try_floor(num, rng):
    grid = [["#"] * W for _ in range(H)]
    rooms = []
    for _ in range(80):
        w, h = rng.randint(5, 11), rng.randint(4, 6)
        x, y = rng.randint(1, W - w - 2), rng.randint(1, H - h - 2)
        if any(x - 2 < r[0] + r[2] and r[0] - 2 < x + w and y - 2 < r[1] + r[3] and r[1] - 2 < y + h
               for r in rooms):
            continue
        rooms.append((x, y, w, h))
        if len(rooms) == 7:
            break
    if len(rooms) < 5:
        return None
    rooms.sort()
    for x, y, w, h in rooms:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                grid[yy][xx] = "."

    def center(r):
        return r[0] + r[2] // 2, r[1] + r[3] // 2

    def in_room(x, y):
        return any(r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3] for r in rooms)

    def line(a, b):
        step = 1 if b >= a else -1
        return range(a, b + step, step)

    def dig(a, b):
        (ax, ay), (bx, by) = center(a), center(b)
        if rng.random() < 0.5:
            cells = [(x, ay) for x in line(ax, bx)] + [(bx, y) for y in line(ay, by)]
        else:
            cells = [(ax, y) for y in line(ay, by)] + [(x, by) for x in line(ax, bx)]
        for x, y in cells:
            grid[y][x] = "."
        return cells

    chain = [dig(rooms[i], rooms[i + 1]) for i in range(len(rooms) - 1)]
    extra = [dig(rooms[i], rooms[i + 2]) for i in range(len(rooms) - 2) if rng.random() < 0.25]
    path = {c for cells in chain + extra for c in cells}

    for r in rooms[1:-1]:
        if r[2] >= 7 and r[3] >= 5 and rng.random() < 0.6:
            for _ in range(rng.randint(3, 6)):
                x = rng.randint(r[0] + 2, r[0] + r[2] - 3)
                y = rng.randint(r[1] + 2, r[1] + r[3] - 3)
                if grid[y][x] == "." and (x, y) not in path:
                    grid[y][x] = "~"

    vault = set()
    if rng.random() < 0.8:
        for _ in range(30):
            r = rng.choice(rooms)
            x, y = rng.randint(r[0] + 1, r[0] + r[2] - 2), r[1]
            if y - 3 >= 1 and all(grid[yy][xx] == "#" for xx in (x - 1, x, x + 1) for yy in (y - 3, y - 2, y - 1)):
                grid[y - 1][x], grid[y - 2][x] = "%", "="
                vault.add((x, y - 2))
                break

    start, stairs = center(rooms[0]), center(rooms[-1])
    grid[stairs[1]][stairs[0]] = ">"
    reach = bfs(grid, start, lambda t: t not in "#~%")
    used = {start, stairs}

    def pick(idxs, away=None):
        cells = [(x, y) for i in idxs for y in range(rooms[i][1], rooms[i][1] + rooms[i][3])
                 for x in range(rooms[i][0], rooms[i][0] + rooms[i][2])
                 if grid[y][x] == "." and (x, y) in reach and (x, y) not in used
                 and (away is None or max(abs(x - away[0]), abs(y - away[1])) >= 2)]
        if not cells:
            return None
        c = rng.choice(cells)
        used.add(c)
        return c

    def walkable(x, y):
        return 0 <= x < W and 0 <= y < H and grid[y][x] not in "#~"

    def choke(c):
        x, y = c
        if grid[y][x] != "." or in_room(x, y):
            return False
        l, r, u, d = walkable(x - 1, y), walkable(x + 1, y), walkable(x, y - 1), walkable(x, y + 1)
        return l + r + u + d == 2 and ((l and r) or (u and d))

    n_rooms = len(rooms)
    m = n_rooms // 2 - 1
    cand = [c for c in chain[m] if choke(c)]
    if cand:
        lx, ly = cand[len(cand) // 2]
        grid[ly][lx] = "L"
        kc = pick(range(0, m + 1))
        if kc:
            grid[kc[1]][kc[0]] = "k"
            if kc not in bfs(grid, start, lambda t: t not in "#~%L"):
                grid[ly][lx] = "+"
        else:
            grid[ly][lx] = "+"
    for cells in chain:
        doors = [c for c in cells if choke(c)]
        if doors and rng.random() < 0.5:
            x, y = rng.choice(doors)
            grid[y][x] = "+"

    hidden = set()
    traps = [c for cells in chain + extra for c in cells
             if grid[c[1]][c[0]] == "." and not in_room(*c) and abs(c[0] - start[0]) + abs(c[1] - start[1]) > 3]
    for c in rng.sample(traps, min(len(traps), 1 + num)):
        hidden.add(c)

    mobs = []
    for _ in range(2 + num):
        c = pick(range(1, n_rooms))
        if c:
            kind = rng.choice(SPAWN[num])
            mobs.append(Mob(kind, c[0], c[1], rng.random() < (0.3 if kind == "wolf" else 0.55)))
    boss = {2: "rourke", 4: "vell"}.get(num)
    if boss:
        c = pick([n_rooms - 1], away=stairs)
        if c:
            mobs.append(Mob(boss, c[0], c[1], False))

    for tile, count in (("$", 4), ("!", rng.randint(1, 2)), ("=", 2)):
        for _ in range(count):
            c = pick(range(0, n_rooms))
            if c:
                grid[c[1]][c[0]] = tile
    if num >= 2:
        c = pick(range(1, n_rooms - 1))
        if c:
            grid[c[1]][c[0]] = "&"
    event = rng.choice(["pilgrim", "idol", "ghost"])
    c = pick(range(1, n_rooms - 1))
    if c:
        grid[c[1]][c[0]] = "?"
    return Floor(grid, start, mobs, hidden, vault, NAMES[num], event)


def make_boss_floor():
    grid = [["#"] * W for _ in range(H)]
    for y in range(1, H - 1):
        for x in range(1, W - 1):
            grid[y][x] = "."
    for x in (12, 22, 32, 42):
        for y in (3, 12):
            grid[y][x] = "#"
    for x in range(16, 20):
        for y in range(6, 10):
            grid[y][x] = "~"
    for x in range(36, 41):
        for y in range(6, 10):
            grid[y][x] = "~"
    grid[3][4] = "&"
    mobs = [Mob("morvane", 53, 7, False), Mob("thrall", 27, 3, True), Mob("thrall", 27, 12, True),
            Mob("ghoul", 46, 4, True)]
    hidden = {(10, 7), (25, 8), (31, 10), (44, 7)}
    return Floor(grid, (3, 7), mobs, hidden, set(), NAMES[FLOORS])


# ---------------------------------------------------------------- save/load ---

def save_run(g, floor):
    data = dict(player=g.player.to_dict(), companion=g.companion.to_dict() if g.companion else None,
                gold=g.gold, inv=g.inv, flags=g.flags, difficulty=g.difficulty, floor=floor)
    with open(SAVE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def load_run():
    with open(SAVE, encoding="utf-8") as f:
        d = json.load(f)
    g = dc.Game()
    g.player = dc.Unit.from_dict(d["player"])
    g.companion = dc.Unit.from_dict(d["companion"]) if d["companion"] else None
    g.gold, g.inv, g.flags, g.difficulty = d["gold"], d["inv"], d["flags"], d["difficulty"]
    return g, d["floor"]


# ---------------------------------------------------------------------- run ---

class Run:
    def __init__(self, game, floor, seed=None):
        self.g = game
        self.rng = random.Random(seed)
        self.log = []
        self.turn = 0
        self.grace = 0
        self.done = None
        self.confirming = False
        self.floor_changed = False
        self.trail = None
        self.show_legend = True
        self.enter_floor(floor, arrival=floor > 1)

    # -- screen
    def enter_screen(self):
        sys.stdout.write("\033[2J\033[H\033[?25l")
        sys.stdout.flush()
        dc.NOTIFY = lambda text: self.msg(text, "1;33")  # achievements go to the framed log

    def leave_screen(self):
        dc.NOTIFY = None
        sys.stdout.write("\033[0m\033[2J\033[H\033[?25h")
        sys.stdout.flush()
        flush_keys()

    def msg(self, text, style=""):
        """Add a message to the framed log; long ones wrap onto a second line."""
        self.msg_count = getattr(self, "msg_count", 0) + 1
        lines = dc.wrap(text, LOG_WIDTH, 2)
        self.log = (self.log + [(line, style, self.msg_count) for line in lines])[-LOG_LINES:]

    def legend(self, rows=LEGEND_LINES):
        """A few lines explaining the symbols on screen, grouped as Party / Enemies / Items / Obstacles."""
        g, f = self.g, self.f
        party = [(paint("@", CLASS_STYLE.get(g.player.cls, "1")), "@", "you")]
        if self.companion_pos():
            key = g.companion.tags[-1].split(":")[1]
            party.append((paint(COMPANION_GLYPH[key], "1;36"), COMPANION_GLYPH[key], g.companion.name.split()[0]))
        enemies, sleeping = [], False
        for kind in MOBS:
            mobs = [m for m in f.mobs if m.kind == kind and (m.x, m.y) in self.vis]
            if mobs:
                glyph, style, _ = MOBS[kind]
                enemies.append((paint(glyph, style), glyph, MOB_NAMES[kind]))
                sleeping |= any(m.asleep for m in mobs)
        if sleeping:
            enemies.append((paint("dim", "2"), "dim", "= asleep"))
        tiles = {f.grid[y][x] for (x, y) in self.seen}
        items = [(paint(t, TILE_STYLE.get(t, "")), t, n) for t, n in ITEM_NAMES.items() if t in tiles]
        obstacles = [(paint(t, TILE_STYLE.get(t, "")), t, n) for t, n in OBSTACLE_NAMES.items() if t in tiles]
        terrain = [(paint(t, TILE_STYLE.get(t, "")), t, n) for t, n in TERRAIN_NAMES.items() if t in tiles]

        pieces = []  # (coloured text, visible length); least important last, so it is cut first
        for label, style, entries in (("Party:", "1;36", party), ("Enemies:", "1;31", enemies),
                                      ("Obstacles:", "1;34", obstacles), ("Items:", "1;33", items),
                                      ("Terrain:", "34", terrain)):
            for i, (coloured, glyph, name) in enumerate(entries):
                text = coloured + " " + paint(name, "" if entries is party else "2")
                size = len(glyph) + 1 + len(name)
                if i == 0:
                    text = paint(label, style) + " " + text
                    size += len(label) + 1
                pieces.append((text, size))
        width, more = 79, "(more: press i)"
        lines, used = [""], 0
        for n, (text, size) in enumerate(pieces):
            gap = 2 if used else 0
            last_line = len(lines) == rows
            room = width - (len(more) + 2 if last_line and n < len(pieces) - 1 else 0)
            if used + gap + size > room:
                if last_line:
                    lines[-1] += ("  " if used else "") + paint(more, "2")
                    break
                lines.append("")
                used, gap = 0, 0
            lines[-1] += " " * gap + text
            used += gap + size
        return lines + [""] * (rows - len(lines))

    def key(self):
        return read_key()

    def render(self):
        g, p, f = self.g, self.g.player, self.f
        left = f" Floor {self.floor}/{FLOORS}: {f.name}"
        frac = max(p.hp, 0) / max(p.max_hp, 1)
        hp_style = "1;32" if frac > 0.6 else "1;33" if frac > 0.3 else "1;31"
        n = round(frac * 10)
        right = f"HP [{'#' * n}{'-' * (10 - n)}] {max(p.hp, 0)}/{p.max_hp} "
        frame = [paint(left.ljust(79 - len(right)), "1") + paint(right, hp_style)]
        comp = g.companion
        panel = [(p.name[:17], "1"), (f"L{p.level} {p.cls}"[:17], ""),
                 (f"HP {max(p.hp, 0)}/{p.max_hp}", "32"), (self.bar(p.hp, p.max_hp), "32"),
                 (f"Focus {p.focus}/{p.max_focus}", "34"), (self.bar(p.focus, p.max_focus), "34"),
                 (f"AC {p.ac}   XP {p.xp}", ""), (f"Gold {g.gold}", "33"),
                 (f"Potions {g.inv.get('potion', 0)}  Keys {g.flags.get('keys', 0)}", "")]
        if g.inv.get("tonic", 0) or g.inv.get("bomb", 0):
            panel.append((f"Tonic {g.inv.get('tonic', 0)}  Bomb {g.inv.get('bomb', 0)}", ""))
        if g.flags.get("inspiration"):
            panel.append((f"Inspiration {'*' * g.flags['inspiration']}", "1;33"))
        panel.append(("", ""))
        if comp:
            panel += [(comp.name[:17], "36"), (f"HP {comp.hp}/{comp.max_hp}", "32"), (self.bar(comp.hp, comp.max_hp), "32")]
        panel += [("", "")] * (H - len(panel))
        mob_at = {(m.x, m.y): m for m in f.mobs}
        ck = self.companion_pos()
        for y in range(H):
            row = []
            for x in range(W):
                pos = (x, y)
                if pos in self.vis:
                    if pos == (self.px, self.py):
                        row.append(paint("@", CLASS_STYLE.get(p.cls, "1")))
                    elif ck == pos:
                        row.append(paint(COMPANION_GLYPH[comp.tags[-1].split(":")[1]], "1;36"))
                    elif pos in mob_at:
                        m = mob_at[pos]
                        glyph, style, _ = MOBS[m.kind]
                        row.append(paint(glyph, "2" if m.asleep else style))
                    else:
                        t = f.grid[y][x]
                        row.append(paint(t, TILE_STYLE.get(t, "")))
                elif pos in self.seen:
                    row.append(paint(f.grid[y][x], "2"))
                else:
                    row.append(" ")
            text, style = panel[y]
            frame.append("".join(row) + "  " + paint(text.ljust(17), style))
        rows, log_rows = layout()
        for line in (self.legend(rows) if self.show_legend else [""] * rows):
            frame.append(line + "\033[K")
        # the exploration log, in a frame whose bottom edge carries the key hints
        border = "36"
        frame.append(paint("+-- ", border) + paint("Log", "1") + paint(" " + "-" * (79 - 9) + "+", border))
        recent = self.log[-log_rows:]
        shown = recent + [("", "", None)] * (log_rows - len(recent))
        newest = self.log[-1][2] if self.log else None
        first = next((i for i, entry in enumerate(shown) if entry[2] == newest), None)
        for i, (text, style, n) in enumerate(shown):
            mark = paint(">", "1;36") if i == first and newest is not None else " "
            body = paint(text.ljust(LOG_WIDTH), style if n == newest and n is not None else (style or "2"))
            frame.append(paint("|", border) + " " + mark + " " + body + " " + paint("|", border))
        keys = " Arrows/WASD move  h heal  c sheet  l legend  i help  q menu "
        frame.append(paint("+-", border) + paint(keys, "2") + paint("-" * (79 - 3 - len(keys)) + "+", border))
        sys.stdout.write("\033[H" + "\n".join(frame) + "\033[J")
        sys.stdout.flush()

    @staticmethod
    def bar(cur, mx, width=15):
        n = round(max(cur, 0) / max(mx, 1) * width)
        return "[" + "#" * n + "-" * (width - n) + "]"

    def companion_pos(self):
        if self.g.companion and self.trail and self.trail != (self.px, self.py):
            return self.trail
        return None

    # -- floors
    def enter_floor(self, n, arrival=True):
        self.floor = n
        self.f = make_boss_floor() if n == FLOORS else make_floor(n, self.rng)
        self.px, self.py = self.f.start
        self.trail = None
        self.seen, self.vis = set(), set()
        self.grace = 0
        self.log = []
        self.g.flags["keys"] = 0
        if arrival:
            for u in self.g.party():
                u.hp = min(u.max_hp, u.hp + (u.max_hp - u.hp) // 2)
                u.focus = u.max_focus
        save_run(self.g, n)
        self.msg(f"Floor {n}: {self.f.name}." + (" You catch your breath on the landing." if arrival else ""), "36")
        self.update_vis()

    def update_vis(self):
        vis = {(self.px, self.py)}
        r = 11
        for y in range(max(0, self.py - r // 2), min(H, self.py + r // 2 + 1)):
            for x in range(max(0, self.px - r), min(W, self.px + r + 1)):
                if (x - self.px) ** 2 + ((y - self.py) * 2) ** 2 <= r * r and self.line_clear(x, y):
                    vis.add((x, y))
        self.vis = vis
        self.seen |= vis

    def line_clear(self, x1, y1):
        x0, y0 = self.px, self.py
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx, sy = (1 if x1 > x0 else -1), (1 if y1 > y0 else -1)
        err = dx - dy
        x, y = x0, y0
        while (x, y) != (x1, y1):
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy
            if (x, y) != (x1, y1) and self.f.grid[y][x] in BLOCK_SIGHT:
                return False
        return True

    def mob_at(self, x, y):
        return next((m for m in self.f.mobs if m.x == x and m.y == y), None)

    def roll(self, skill, target):
        g = self.g
        bonus = g.skill_bonus(skill)
        while True:
            r = dc.d20()
            ok = r == 20 or (r != 1 and r + bonus >= target)
            verdict = "CRITICAL SUCCESS" if r == 20 else "CRITICAL FAILURE" if r == 1 else \
                "success" if ok else "failure"
            self.msg(f"[{skill.title()} check vs DC {target}] rolled {r} {bonus:+d} = {r + bonus}: {verdict}",
                     "32" if ok else "31")
            if r == 20:
                self.msg(g.crit_success(), "1;33")
            elif r == 1:
                self.msg(g.crit_failure(), "1;31")
            n = g.flags.get("inspiration", 0)
            if ok or not n or not self.ask_yes(f"Spend Inspiration ({n} left) to reroll? (y/n)"):
                return ok
            g.flags["inspiration"] = n - 1

    # -- main loop
    def play(self):
        dc.HUD = self.g.hud
        self.enter_screen()
        try:
            while not self.done:
                self.render()
                r = self.handle(self.key())
                if r == "quit":
                    return "quit"
                if r and not self.floor_changed and not self.done:
                    self.end_turn()
                self.floor_changed = False
        finally:
            self.leave_screen()
        return self.done

    def handle(self, k):
        moves = {"w": (0, -1), "up": (0, -1), "s": (0, 1), "down": (0, 1),
                 "a": (-1, 0), "left": (-1, 0), "d": (1, 0), "right": (1, 0)}
        if k in moves:
            return self.try_move(*moves[k])
        if k in (".", " ", "enter", "5"):
            self.msg("You wait and listen.", "2")
            return True
        if k == "h":
            return self.heal()
        if k == "l":
            self.show_legend = not self.show_legend
            return False
        if k in ("c", "i"):
            self.leave_screen()
            if k == "c":
                self.g.sheet()
            else:
                dc.say(HELP)
            dc.pause()
            self.enter_screen()
            return False
        if k == "q":
            if self.ask_yes("Return to the menu? Progress since this floor began is lost. (y/n)"):
                return "quit"
        return False

    def ask_yes(self, text):
        before = list(self.log)
        self.msg(text, "1;33")
        self.confirming = True
        self.render()
        k = self.key()
        self.confirming = False
        self.log = before
        return k == "y"

    def heal(self):
        g = self.g
        if g.inv.get("potion", 0) <= 0:
            self.msg("You have no healing draughts left.", "31")
            return False
        hurt = [u for u in g.party() if u.hp < u.max_hp]
        if not hurt:
            self.msg("Everyone is in good shape.")
            return False
        t = hurt[0]
        if len(hurt) > 1:
            self.leave_screen()
            t = hurt[dc.choose([f"{u.name} ({u.hp}/{u.max_hp})" for u in hurt], "Heal who")]
            self.enter_screen()
        g.inv["potion"] -= 1
        g.flags["potions_used"] = g.flags.get("potions_used", 0) + 1
        amt = min(dc.roll("2d4+4"), t.max_hp - t.hp)
        t.hp += amt
        self.msg(f"{t.name} drinks a healing draught and recovers {amt} HP.", "32")
        return True

    # -- player movement and interaction
    def try_move(self, dx, dy):
        nx, ny = self.px + dx, self.py + dy
        if not (0 <= nx < W and 0 <= ny < H):
            return False
        f = self.f
        m = self.mob_at(nx, ny)
        if m:
            self.engage(m)
            return True
        t = f.grid[ny][nx]
        if t == "#":
            return False
        if t == "~":
            self.msg("Black water, far too deep. You would never come back up.", "36")
            return False
        if t == "+":
            f.grid[ny][nx] = "'"
            self.msg("You push the door open.")
            self.update_vis()
            return True
        if t == "L":
            if self.g.flags.get("keys", 0) > 0:
                self.g.flags["keys"] -= 1
                f.grid[ny][nx] = "'"
                self.msg("The key turns. The door swings open.", "32")
            elif self.roll("athletics", 13):
                f.grid[ny][nx] = "'"
                self.msg("You break the lock with your shoulder.", "32")
            else:
                p = self.g.player
                p.hp = max(1, p.hp - 1)
                self.msg("The lock holds. Your shoulder aches.", "31")
            self.update_vis()
            return True
        if t == "%":
            if self.roll("athletics", 11):
                f.grid[ny][nx] = "."
                self.msg("You heave the rubble aside.", "32")
            else:
                self.msg("The rubble will not budge. Try again.")
            self.update_vis()
            return True
        self.trail = (self.px, self.py)
        self.px, self.py = nx, ny
        self.step_on(nx, ny)
        self.update_vis()
        return not self.floor_changed

    def step_on(self, x, y):
        g, f = self.g, self.f
        if (x, y) in f.hidden:
            f.hidden.discard((x, y))
            f.grid[y][x] = "^"
            if self.roll("perception", 12):
                self.msg("You spot a tripwire just in time and step over it.", "32")
            else:
                dmg = dc.roll("1d6") + self.floor
                g.player.hp = max(1, g.player.hp - dmg)
                self.msg(f"Click! A hidden trap bites you for {dmg} damage.", "31")
            return
        t = f.grid[y][x]
        if t == "$":
            amt = self.rng.randint(4, 12) * self.floor
            g.gold += amt
            f.grid[y][x] = "."
            self.msg(f"You pocket {amt} gold.", "1;33")
        elif t == "!":
            g.inv["potion"] = g.inv.get("potion", 0) + 1
            f.grid[y][x] = "."
            self.msg("You find a healing draught.", "32")
        elif t == "k":
            g.flags["keys"] = g.flags.get("keys", 0) + 1
            f.grid[y][x] = "."
            self.msg("You pick up an iron key. Somewhere a door is locked.", "1;33")
        elif t == "=":
            f.grid[y][x] = "."
            self.open_chest(x, y)
        elif t == "&":
            f.grid[y][x] = "."
            g.full_rest()
            self.msg("A drowned saint's shrine. Warm light heals you and your companion fully.", "1;36")
        elif t == "?":
            self.event(x, y)
        elif t == ">":
            if self.ask_yes("Descend to the next floor? (y/n)"):
                self.enter_floor(self.floor + 1)
                self.floor_changed = True
        elif t == "*":
            self.finish()

    def open_chest(self, x, y):
        g = self.g
        if (x, y) in self.f.vault:
            reward = self.rng.choice(["whetstone", "ring", "elixir"])
            g.flags[reward] = True
            if reward == "whetstone":
                g.player.dmg_bonus += 2
                self.msg("Hidden vault! A grey-iron whetstone: +2 weapon damage for good.", "1;35")
            elif reward == "ring":
                g.player.base_ac += 1
                self.msg("Hidden vault! A ring of warding: +1 AC for good.", "1;35")
            else:
                g.player.max_hp += 8
                g.player.hp += 8
                self.msg("Hidden vault! A vial of sea-glass elixir: +8 max HP for good.", "1;35")
            self.leave_for(lambda: (dc.say("Vault found! +15 XP.", "y"), g.gain_xp(15), dc.pause()))
            return
        r = self.rng.random()
        if r < 0.35:
            self.msg("The chest holds a piece of gear.", "1;36")
            self.leave_for(lambda: (g.find_item(quality=1 if self.floor >= 4 else 0), dc.pause()))
        elif r < 0.55:
            amt = self.rng.randint(10, 25) * self.floor
            g.gold += amt
            self.msg(f"The chest holds {amt} gold.", "1;33")
        elif r < 0.7:
            g.inv["potion"] = g.inv.get("potion", 0) + 1
            self.msg("The chest holds a healing draught.", "32")
        elif r < 0.8:
            g.inv["tonic"] = g.inv.get("tonic", 0) + 1
            self.msg("The chest holds a focus tonic.", "34")
        elif r < 0.9:
            g.inv["bomb"] = g.inv.get("bomb", 0) + 1
            self.msg("The chest holds a fire bomb.", "31")
        else:
            g.player.hp = max(1, g.player.hp - 3)
            self.msg("A needle in the lock stings you for 3 damage. The chest is empty.", "31")

    def leave_for(self, fn):
        self.leave_screen()
        fn()
        self.enter_screen()

    def event(self, x, y):
        g, f = self.g, self.f
        self.leave_screen()
        kind = f.event
        if kind == "pilgrim":
            dc.say("A hooded pilgrim sits against the wall, a wound in his side. \"The thralls... "
                   "I know this crypt. I could draw you the way.\"")
            opts = ["Leave him", "Rob him while he is weak", g.opt("persuasion", 12, "Ask him to draw the map anyway")]
            if g.inv.get("potion", 0):
                opts.insert(1, "Give him a healing draught")
            i = dc.choose(opts)
            label = opts[i]
            helped = False
            if label.startswith("Give"):
                g.inv["potion"] -= 1
                helped = True
            elif label.startswith("Rob"):
                dc.say("You take what little he has. He watches you do it.")
                g.gain_gold(15)
                g.flags["cruel"] = True
                f.grid[y][x] = "."
            elif "map" in label:
                helped = g.check("persuasion", 12)
            if helped:
                dc.say("He sketches the floor on the stones with a wet finger. You will not get lost.", "c")
                for yy in range(H):
                    for xx in range(W):
                        if f.grid[yy][xx] != "#" or any(0 <= xx + a < W and 0 <= yy + b < H and f.grid[yy + b][xx + a] != "#"
                                                        for a, b in DIRS):
                            self.seen.add((xx, yy))
                g.gain_xp(25)
                f.grid[y][x] = "."
        elif kind == "idol":
            dc.say("A coral idol whispers in a language you almost understand. Its pearl eyes follow you.")
            opts = [g.opt("lore", 12, "Decipher its whispers"), g.opt("athletics", 13, "Smash it open"), "Leave it"]
            i = dc.choose(opts)
            if i == 0:
                if g.check("lore", 12):
                    dc.say("It is a lullaby. Singing it back calms your mind. (+1 max focus)", "g")
                    g.player.max_focus += 1
                    g.player.focus += 1
                    f.grid[y][x] = "."
                else:
                    dc.say("The whispers claw at your thoughts.", "r")
                    g.hurt_party("1d6", "the whispers")
            elif i == 1:
                if g.check("athletics", 13):
                    dc.say("The idol cracks. Gold spills out of its belly.", "g")
                    g.gain_gold(20 + 10 * self.floor)
                    f.grid[y][x] = "."
                else:
                    dc.say("It does not break. Your hands do.", "r")
                    g.hurt_party("1d4", "the stone")
        else:
            dc.say("A pale shopkeeper stands in the water, a lantern in one hand. \"Coin buys comfort, even here.\"")
            while True:
                keys = list(dc.ITEMS)
                i = dc.choose([f"{dc.ITEMS[k]['name']:<20} {dc.col(str(dc.ITEMS[k]['price']).rjust(3) + 'g', 'y')}  "
                               f"{dc.ITEMS[k]['desc']} " + dc.col(f"(have {g.inv.get(k, 0)})", "d") for k in keys]
                              + [f"Leave ({g.gold} gold)"], "Buy", hang=27)
                if i == len(keys):
                    break
                k = keys[i]
                if g.gold < dc.ITEMS[k]["price"]:
                    dc.say("\"Not enough.\"", "r")
                else:
                    g.gold -= dc.ITEMS[k]["price"]
                    g.inv[k] = g.inv.get(k, 0) + 1
                    dc.say("Bought.", "g")
        self.enter_screen()

    # -- encounters
    def engage(self, mob):
        f, g = self.f, self.g
        if mob.kind == "vell":
            return self.vell_scene(mob)
        boss = mob.kind == "morvane"
        group = [mob] + [m for m in f.mobs if m is not mob and not m.asleep and MOBS[m.kind][2] != "still"
                         and max(abs(m.x - self.px), abs(m.y - self.py)) <= 3]
        group = group[:3]
        kinds = [m.kind for m in group]
        self.leave_screen()
        if boss:
            dc.say("The black pool ahead rises like a wave and stands up. Inside the water stands a king in "
                   "rusted armour, a crown of black coral on his brow.\n"
                   "\"Another head for my crown,\" says MORVANE, THE DROWNED KING. \"Kneel.\"")
            dc.pause()

        def setup(b, enemies):
            sleepers = [e for e, m in zip(enemies, group) if m.asleep]
            if sleepers:
                def ambush(bt):
                    if bt.round == 1:
                        dc.say("  You strike while they sleep!", "y")
                        for e in sleepers:
                            e.status["stun"] = 1
                b.hooks.append(ambush)
            if boss:
                self.boss_setup(b, enemies[0])

        result = g.fight(kinds, can_flee=not boss, setup=setup, loot=4 * self.floor)
        if result == "fled":
            dc.pause()
            self.grace = 3
        else:
            for m in group:
                f.mobs.remove(m)
            if "rourke" in kinds:
                g.flags["signet"] = True
                dc.say("Rourke's silver signet lies in the dirt: a drowned crown, cold and humming. You take it.", "c")
                dc.pause()
            if boss:
                f.grid[mob.y][mob.x] = "*"
                dc.say("Morvane comes apart into ordinary river water. Only the crown remains, "
                       "black coral, lying in the shallows.")
                dc.pause()
        self.enter_screen()
        self.update_vis()

    def boss_setup(self, b, boss):
        g = self.g
        if g.flags.get("signet"):
            dc.say("The silver signet in your pack burns cold. Morvane flinches. (his AC is lowered by 2)", "c")
            boss.base_ac -= 2
        if g.flags.get("vell_freed"):
            dc.say("Without Vell's strength the king's watery body is thinner. (he starts badly hurt)", "c")
            boss.hp -= round(boss.max_hp * 0.25)

            def hook(bt):
                if bt.round == 3 and boss.alive:
                    dc.say("\nVell's voice rings out and the water around Morvane freezes solid!", "c")
                    boss.status["stun"] = 1
            b.hooks.append(hook)

    def vell_scene(self, mob):
        g, f = self.g, self.f
        self.leave_screen()
        dc.say("A woman in coral-crusted vestments kneels at a black pool. Ropes of water rise from it and "
               "wrap her wrists. She turns, and her eyes are the colour of the river.\n"
               "\"The King is waking,\" says SISTER VELL in two voices at once. \"You will kneel, or you will drown.\"")
        target, studied = 15, False
        while True:
            opts, acts = [], []
            if not studied:
                opts.append(g.opt("insight", 13, "Study her"))
                acts.append("study")
            opts.append(g.opt("persuasion", target, "Urge her to break free of the crown"))
            acts.append("persuade")
            opts.append("Attack her")
            acts.append("fight")
            act = acts[dc.choose(opts)]
            if act == "study":
                studied = True
                if g.check("insight", 13):
                    dc.say("Her own voice is fighting the other. The water ropes are chains. She is a prisoner.", "c")
                    target = 12
                else:
                    dc.say("You see only a fanatic and her cold, terrible faith.")
            elif act == "persuade":
                if g.check("persuasion", target):
                    dc.say("\"I... am not his.\" Vell wrenches her wrists free. The chains shatter like glass and "
                           "from deep below comes a roar of pain. \"Go. I will help you as I can.\"", "g")
                    g.flags["vell_freed"] = True
                    dc.achieve("vell")
                    g.gain_xp(100)
                    f.mobs.remove(mob)
                    g.find_item(quality=1)
                    dc.pause()
                    break
                dc.say("\"Lies!\" The two voices become one. \"KNEEL!\"", "r")
                act = "fight"
            if act == "fight":
                g.fight(["vell", "thrall"], can_flee=False, loot=40, drop=1.0, quality=1)
                f.mobs.remove(mob)
                g.flags["vell_dead"] = True
                dc.say("Vell sinks into the shallows. Her last breath sounds, strangely, like relief.")
                dc.pause()
                break
        self.enter_screen()
        self.update_vis()

    def finish(self):
        self.leave_screen()
        dc.achieve("explorer")
        self.g.ch_epilogue()
        if os.path.exists(SAVE):
            os.remove(SAVE)
        self.done = "won"

    # -- the world's turn
    def end_turn(self):
        self.turn += 1
        g, f = self.g, self.f
        if self.turn % 10 == 0:
            for u in g.party():
                u.hp = min(u.max_hp, u.hp + 1)
        if self.turn % 6 == 0:
            for u in g.party():
                u.focus = min(u.max_focus, u.focus + 1)
        dist = bfs(f.grid, (self.px, self.py), lambda t: t in MOB_WALK, limit=12)
        sb = g.skill_bonus("stealth")
        for m in f.mobs:
            if m.asleep:
                d = dist.get((m.x, m.y))
                if d is not None and d <= 4 and self.rng.randint(1, 20) + sb < (11 if d <= 2 else 8):
                    m.asleep = False
                    if (m.x, m.y) in self.vis:
                        self.msg(f"The {m.kind} wakes up!", "1;31")
        if self.grace > 0:
            self.grace -= 1
        else:
            self.move_mobs(dist)
        self.update_vis()
        if self.grace == 0:
            for m in list(f.mobs):
                if MOBS[m.kind][2] == "still":
                    if max(abs(m.x - self.px), abs(m.y - self.py)) <= 2 and (m.x, m.y) in self.vis:
                        self.engage(m)
                        return
                elif not m.asleep and abs(m.x - self.px) + abs(m.y - self.py) == 1:
                    self.engage(m)
                    return

    def move_mobs(self, dist):
        occ = {(m.x, m.y) for m in self.f.mobs}
        for m in self.f.mobs:
            mode = MOBS[m.kind][2]
            if m.asleep or mode == "still" or (mode == "slow" and self.turn % 2):
                continue
            for _ in range(2 if mode == "fast" else 1):
                d = dist.get((m.x, m.y))
                if d is None or d <= 1:
                    break
                best = None
                dirs = DIRS[:]
                self.rng.shuffle(dirs)
                for dx, dy in dirs:
                    c = (m.x + dx, m.y + dy)
                    nd = dist.get(c)
                    if nd is not None and nd < d and c not in occ and c != (self.px, self.py) \
                            and (best is None or nd < dist[best]):
                        best = c
                if best:
                    occ.discard((m.x, m.y))
                    m.x, m.y = best
                    occ.add(best)


# --------------------------------------------------------------------- menu ---

def main():
    while True:
        dc.HUD = None
        dc.title("THE DROWNED CROWN - EXPLORER")
        dc.say("Five floors under the black river. Walk, fight, and find the crown.".center(dc.WIDTH), "d")
        print()
        n_done = len((dc.unlocked() | dc.ACH_SESSION) & set(dc.ACHIEVEMENTS))
        opts = ["New run"] + (["Continue (from the start of your last floor)"] if os.path.exists(SAVE) else []) \
            + [f"Achievements ({n_done}/{len(dc.ACHIEVEMENTS)})", "How to play", "Quit"]
        c = opts[dc.choose(opts)]
        if c == "Quit":
            return
        if c.startswith("Achievements"):
            dc.show_achievements()
            continue
        if c == "How to play":
            dc.say(HELP)
            dc.pause()
            continue
        size = shutil.get_terminal_size()
        if size.columns < 80 or size.lines < 24:
            dc.say(f"\nYour terminal is {size.columns}x{size.lines}. The map needs at least 80x24: "
                   "please enlarge the window.", "y")
            dc.pause()
        try:
            if c.startswith("Continue"):
                g, floor = load_run()
            else:
                g = dc.Game()
                g.create_character()
                g.pick_companion()
                floor = 1
                dc.say("\nThe black river has swallowed Greywater's crypt. Fight down through five floors "
                       "and silence MORVANE, THE DROWNED KING.\nMove with the arrow keys or WASD. Press i for help.")
                dc.pause()
            Run(g, floor).play()
        except dc.GameOver:
            dc.pause()
        sys.stdout.write("\033[?25h")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.stdout.write("\033[0m\033[?25h\n")
        dc.say("The river keeps your secrets. Farewell.")

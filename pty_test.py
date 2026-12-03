"""Linux/macOS only: plays explorer.py in a real pseudo-terminal by sending key presses,
including arrow-key escape sequences, and checks the hero actually moves.

Usage: python3 pty_test.py
"""
import os
import pty
import re
import select
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["DROWNED_CROWN_TEST"] = "1"  # the game it starts never touches the real achievements file
SAVE = os.path.join(HERE, "explorer-save.json")


def read_all(fd, wait=0.6):
    out = b""
    end = time.time() + wait
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.05)
        if r:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            end = time.time() + wait
    return out.decode("utf-8", "replace")


def hero_pos(screen):
    """Find @ in the last full map frame (rows start after the title line)."""
    frame = screen.split("\x1b[H")[-1]
    lines = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", frame).split("\n")
    for y, line in enumerate(lines[1:17]):
        x = line.find("@")
        if 0 <= x < 60:
            return x, y
    return None


def main():
    if os.path.exists(SAVE):
        os.remove(SAVE)
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["COLUMNS"], os.environ["LINES"] = "100", "30"
        os.execvp(sys.executable, [sys.executable, os.path.join(HERE, "explorer.py")])
    import fcntl
    import struct
    import termios
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))

    def send(text, wait=0.6):
        os.write(fd, text.encode())
        return read_all(fd, wait)

    read_all(fd)
    # menu: New run, name, Story, Human, Ashblade, recommended stats, Soldier, begin, go alone
    for answer in ["1", "Tester", "1", "1", "1", "1", "1", "1", "4"]:
        send(answer + "\r")
    screen = send("\r", 1.0)  # past the intro pause
    start = hero_pos(screen)
    assert start, "map not drawn:\n" + screen[-2000:]
    print("map drawn, hero at", start)

    # Walls may block a step, so a key counts as correct if the hero moved the right way or stayed put,
    # and every direction must move the hero at least once across a few presses.
    expect = {"right": (1, 0), "left": (-1, 0), "down": (0, 1), "up": (0, -1)}
    keys = {"right": ["\x1b[C", "d"], "left": ["\x1b[D", "a"], "down": ["\x1b[B", "s"], "up": ["\x1b[A", "w"]}
    problems, moved_ok = [], set()
    for _ in range(3):
        for direction, (arrow, letter) in keys.items():
            for label, k in ((direction + " arrow", arrow), (letter, letter)):
                before = hero_pos(screen)
                screen = send(k)
                after = hero_pos(screen)
                if after is None:
                    plain = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", screen)
                    if "Ability scores" in plain or "Arrow keys / WASD" in plain:
                        problems.append(f"{label}: a stray key opened the character sheet or help")
                        break
                    # Walked into something real (a stranger, a battle...): leave it and carry on.
                    for _ in range(40):
                        menu = re.findall(r"\[1-(\d+)\]>", plain)
                        screen = send((menu[-1] if menu else "") + "\r")
                        plain = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", screen)
                        after = hero_pos(screen)
                        if after:
                            break
                    if after is None:
                        problems.append(f"{label}: could not get back to the map")
                        break
                    continue
                step = (after[0] - before[0], after[1] - before[1])
                if step == expect[direction]:
                    moved_ok.add(label)
                elif step != (0, 0):
                    problems.append(f"{label}: hero moved {step}, expected {expect[direction]}")
            if problems:
                break
        if problems:
            break
    print("  keys that moved the hero:", ", ".join(sorted(moved_ok)))
    send("q")
    send("y")
    send("4\r")
    os.close(fd)
    os.waitpid(pid, 0)
    if os.path.exists(SAVE):
        os.remove(SAVE)
    assert not problems, "\n".join(problems)
    assert len(moved_ok) >= 6, f"too few keys moved the hero: {sorted(moved_ok)}"
    print("pty test ok")


if __name__ == "__main__":
    main()

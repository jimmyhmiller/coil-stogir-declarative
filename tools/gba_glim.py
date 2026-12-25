#!/usr/bin/env python3
"""Play examples/gba/glim.coil to its end without a window: tools/gba_glim.py CORE CARTRIDGE [PICTURES]

First the flame waits for the water until no life is left, and the title is back with its lamp cold. Then it
lights every lamp of every cellar, and the title's is lit. The cellars are read from the source; where the
drops are is known from how long a cellar has been played. PICTURES is a folder for one of each cellar.
"""
import re
import sys
from collections import deque
from pathlib import Path

import gba
import gba_play

WIDE, HIGH, STEP = 15, 9, 8      # squares, and pictures from one to the next
WAYS = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1), None: (0, 0)}
WALL, COLD, LIT, FLAME = (6, 6, 11), (15, 13, 11), (31, 23, 7), (27, 7, 2)


def cellars():
    table = (gba.HERE / "glim.coil").read_text().split("(def CELLARS", 1)[1].split("])", 1)[0]
    rows = re.findall(r'"([^"]*)"', table)
    if len(rows) % HIGH or any(len(row) != WIDE for row in rows):
        raise SystemExit("FAIL glim.coil: a cellar is not nine rows of 15")
    return [rows[i:i + HIGH] for i in range(0, len(rows), HIGH)]


def colour(pixel):
    """As the console's five bits of each, of which the emulator shows six of green."""
    return round(pixel[0] * 31 / 255), round(pixel[1] * 63 / 255) >> 1, round(pixel[2] * 31 / 255)


class Glim:
    def __init__(self, core, cartridge):
        self.player, self.rows = gba_play.Player(core, cartridge), None

    def play(self, pictures, held=None):
        for _ in range(pictures):
            self.rows = self.player.play(1, (held,) if held else ())

    def square(self, x, y):
        """What is at a square: a wall, a lamp, or neither."""
        if colour(self.rows[y * 16][x * 16]) == WALL:
            return "#"
        if colour(self.rows[y * 16 + 12][x * 16 + 4]) != COLD:      # its foot
            return " "
        return "*" if colour(self.rows[y * 16 + 6][x * 16 + 6]) == (31, 31, 20) or colour(self.rows[y * 16 + 6][x * 16 + 7]) == LIT else "."

    def shows(self, cellar):
        return all((self.square(x, y) == "#") == (cellar[y][x] == "#") for y in range(HIGH) for x in range(WIDE))

    def until(self, what, seen, pictures=200, held=None):
        for _ in range(pictures):
            self.play(1, held)
            if seen():
                return
        raise SystemExit(f"FAIL glim: {what} was not seen in {pictures} pictures")

    def lives(self):
        return sum(any(colour(p) == FLAME for row in self.rows[144:160] for p in row[i * 16:i * 16 + 16]) for i in range(3))


def drops(cellar):
    """For each picture, where each drop is."""
    ways = {"-": (1, 0), "|": (0, 1)}
    now = [[x * 16, y * 16, *ways[cellar[y][x]]] for y in range(HIGH) for x in range(WIDE) if cellar[y][x] in ways]
    seen = []
    while True:
        seen.append([(x, y) for x, y, _, _ in now])
        for drop in now:
            x, y, across, down = drop
            if x % 16 == y % 16 == 0 and cellar[y // 16 + down][x // 16 + across] == "#":
                across, down = -across, -down
                if cellar[y // 16 + down][x // 16 + across] == "#":
                    raise SystemExit(f"FAIL glim: the drop at {(x // 16, y // 16)} has no way to go")
            drop[:] = x + across, y + down, across, down
        yield seen


def way(cellar, seen, start, step, lamps):
    """The shortest way from START to a lamp that no drop comes near, some pictures sooner or later than it should."""
    def dry(x, y, across, down, step):
        for k in range(-4, STEP + 5):
            at = max(step * STEP + k, 0)
            fx, fy = x * 16 + across * 2 * min(max(k, 0), STEP), y * 16 + down * 2 * min(max(k, 0), STEP)
            while len(seen[0]) <= at:
                next(seen[1])
            if any(abs(fx - dx) < 13 and abs(fy - dy) < 13 for dx, dy in seen[0][at]):
                return False
        return True
    waiting, been = deque([(start, step, ())]), {(start, step)}
    while waiting:
        (x, y), step, path = waiting.popleft()
        if (x, y) in lamps:
            return path
        for name, (across, down) in WAYS.items():
            to = ((x + across, y + down), step + 1)
            if cellar[to[0][1]][to[0][0]] != "#" and to not in been and len(path) < 200 and dry(x, y, across, down, step):
                been.add(to)
                waiting.append((*to, path + (name,)))
    raise SystemExit("FAIL glim: a lamp cannot be reached")


def lit(glim, cellar, number, folder):
    """Lights every lamp of CELLAR, which has just been entered."""
    find = lambda what: {(x, y) for y in range(HIGH) for x in range(WIDE) if cellar[y][x] == what}
    lamps, at, step = find("."), next(iter(find("@"))), 0
    going = drops(cellar)
    seen = (next(going), going)
    while lamps:
        for name in way(cellar, seen, at, step, lamps):
            glim.play(STEP, name)
            at, step = (at[0] + WAYS[name][0], at[1] + WAYS[name][1]), step + 1
            lamps.discard(at)
            if folder and step == 24:
                (folder / f"cellar{number}.png").write_bytes(gba_play.png(glim.rows))
        if glim.lives() != 3:
            raise SystemExit(f"FAIL glim: a drop was met in cellar {number} where there should be none")
    glim.play(4)
    # The flame is in front of the last; that it is lit too is seen from what comes next.
    dark = [(x, y) for y in range(HIGH) for x in range(WIDE) if (x, y) != at and (glim.square(x, y) == "*") != (cellar[y][x] == ".")]
    if dark:
        raise SystemExit(f"FAIL glim: in cellar {number} squares {dark} are not as they should be when all lamps are lit")
    return step * STEP


def played(core, cartridge, folder=None):
    title, *others = cellars()
    glim = Glim(core, cartridge)
    glim.until("the title", lambda: glim.shows(title))
    glim.play(60)       # a button that is held before the title is there counts for nothing
    glim.until("the first cellar", lambda: glim.shows(others[0]), held="start")
    for left in (2, 1, 0):
        glim.play(24, "down")       # to where a drop comes by
        glim.until(f"the flame with {left} lives", (lambda: glim.lives() == left) if left else (lambda: glim.shows(title)), 400)
    glim.play(60)
    if glim.square(7, 8) != ".":
        raise SystemExit("FAIL glim: the title's lamp is not cold for who has lost")
    if folder:
        (folder / "title.png").write_bytes(gba_play.png(glim.rows))
    took = []
    for number, cellar in enumerate(others, 1):
        glim.until(f"cellar {number}", lambda: glim.shows(cellar), held="start" if number == 1 else None)
        took.append(lit(glim, cellar, number, folder))
    glim.until("the title", lambda: glim.shows(title))
    glim.play(60)
    if glim.square(7, 8) != "*":
        raise SystemExit("FAIL glim: the title's lamp is not lit for who has lit them all")
    return took


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    took = played(sys.argv[1], sys.argv[2], Path(sys.argv[3]) if len(sys.argv) == 4 else None)
    print(f"glim: lost once, and then every lamp of {len(took)} cellars lit, in {' and '.join(map(str, took))} pictures")

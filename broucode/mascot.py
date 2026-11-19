"""The BrouCode mascot for the terminal: a 32x32 pixel sprite drawn with half blocks (two pixels per
character cell, 24-bit colour). It dissolves in pixel by pixel, then the shades drop on.
Falls back to plain text when the output is not a colour terminal."""
from __future__ import annotations

import json
import os
import random
import sys
import time
from pathlib import Path

SPRITE = Path(__file__).with_name("assets") / "brou_sprite.json"
KEYS = "0123456789abcdefghijklmnopqrstuv"


def load() -> dict | None:
    try:
        return json.loads(SPRITE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def grid(data: dict, shades_dy: int | None = 0, shown: set | None = None) -> list[list]:
    """RGB tuples (None = transparent). shades_dy: shades offset (None = no shades); shown: visible pixels."""
    pal = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in data["palette"]]
    g = [[None if k == "." or (shown is not None and (x, y) not in shown) else pal[KEYS.index(k)]
          for x, k in enumerate(row)] for y, row in enumerate(data["rows"])]
    if shades_dy is not None:
        sh = data["shades"]
        for dy, row in enumerate(sh["rows"]):
            y = sh["y"] + dy + shades_dy
            for dx, k in enumerate(row):
                if k != "." and 0 <= y < data["h"] and 0 <= sh["x"] + dx < data["w"]:
                    g[y][sh["x"] + dx] = pal[KEYS.index(k)]
    return g


def half_blocks(g: list[list]) -> list[str]:
    """Two pixel rows per line: '▀' with the top pixel as foreground and the bottom one as background."""
    lines = []
    for y in range(0, len(g), 2):
        bottom = g[y + 1] if y + 1 < len(g) else [None] * len(g[y])
        cells = []
        for t, b in zip(g[y], bottom):
            if t is None and b is None:
                cells.append("\x1b[0m ")
            elif b is None:
                cells.append(f"\x1b[0m\x1b[38;2;{t[0]};{t[1]};{t[2]}m▀")
            elif t is None:
                cells.append(f"\x1b[0m\x1b[38;2;{b[0]};{b[1]};{b[2]}m▄")
            else:
                cells.append(f"\x1b[38;2;{t[0]};{t[1]};{t[2]};48;2;{b[0]};{b[1]};{b[2]}m▀")
        lines.append("".join(cells) + "\x1b[0m")
    return lines


def _colour_terminal(stream) -> bool:
    if not (hasattr(stream, "isatty") and stream.isatty()) or os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    if os.name == "nt":  # turn on ANSI escapes for the classic Windows console (Windows Terminal already has them)
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h, mode = k.GetStdHandle(-11), ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 4)
        except (AttributeError, OSError):
            return False
    return True


def banner(text: list[str], stream=None, animate: bool = True) -> None:
    """Print the mascot with `text` beside it (or just the text when colour is not available)."""
    stream = stream or sys.stdout
    data = load()
    if data is None or not _colour_terminal(stream):
        stream.write("\n".join(text) + "\n")
        return
    rows = (data["h"] + 1) // 2
    top = max(0, (rows - len(text)) // 2)
    side = [""] * top + [f"   {line}" for line in text] + [""] * rows

    def frame(g, with_text=False):
        art = half_blocks(g)
        return [a + (side[i] if with_text else "") for i, a in enumerate(art)]

    def draw(lines, first=False):
        stream.write(("" if first else f"\x1b[{rows}F") + "".join(f"\x1b[2K{line}\n" for line in lines))
        stream.flush()

    try:
        if animate:
            pixels = [(x, y) for y, row in enumerate(data["rows"]) for x, k in enumerate(row) if k != "."]
            random.Random(7).shuffle(pixels)
            shown: set = set()
            steps = 14
            for i in range(steps):  # dissolve in
                shown.update(pixels[len(pixels) * i // steps:len(pixels) * (i + 1) // steps])
                draw(frame(grid(data, None, shown)), first=i == 0)
                time.sleep(.03)
            for dy in (-14, -9, -5, -2, 0, 1, 0):  # the shades drop, with a little bounce
                draw(frame(grid(data, dy)))
                time.sleep(.045)
            draw(frame(grid(data), with_text=True))
        else:
            draw(frame(grid(data), with_text=True), first=True)
    except UnicodeEncodeError:
        stream.write("\n".join(text) + "\n")

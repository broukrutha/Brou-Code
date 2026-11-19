"""The terminal mascot: half-block rendering, the shades layer, and the plain-text fallback."""
import io
import re

from broucode import mascot

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class TTY(io.StringIO):
    def isatty(self):
        return True


def test_sprite_renders_as_16_lines_of_32_cells():
    d = mascot.load()
    lines = mascot.half_blocks(mascot.grid(d))
    assert len(lines) == d["h"] // 2 == 16
    assert all(len(ANSI.sub("", line)) == d["w"] == 32 for line in lines)
    assert "38;2;" in lines[8] and "▀" in lines[8]                          # 24-bit colour half blocks


def test_shades_layer_drops_in_and_clips_above_the_top():
    d = mascot.load()
    on, off, high = mascot.grid(d, 0), mascot.grid(d, None), mascot.grid(d, -40)
    sh = d["shades"]
    assert on[sh["y"]][sh["x"] + 8] != off[sh["y"]][sh["x"] + 8]            # the bar sits over the face
    assert high == off                                                      # fully above the sprite: nothing drawn


def test_banner_falls_back_to_plain_text_without_a_colour_terminal(monkeypatch):
    out = io.StringIO()
    mascot.banner(["BROUCODE", "repo  x"], stream=out)
    assert out.getvalue() == "BROUCODE\nrepo  x\n"
    monkeypatch.setenv("NO_COLOR", "1")
    tty = TTY()
    mascot.banner(["hi"], stream=tty)
    assert tty.getvalue() == "hi\n"


def test_banner_animates_on_a_terminal(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(mascot.time, "sleep", lambda s: None)
    tty = TTY()
    mascot.banner(["BROUCODE  open-model coding agent"], stream=tty)
    text = tty.getvalue()
    assert text.count("\x1b[16F") == 14 + 7 + 1 - 1                          # every frame after the first redraws in place
    assert "BROUCODE  open-model coding agent" in ANSI.sub("", text).splitlines()[-9]

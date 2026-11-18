"""Formatting helpers."""
import re


def duration(ms):
    """'m:ss' under an hour, 'h:mm:ss' from one hour; partial seconds are dropped."""
    if ms < 0:
        raise ValueError("negative duration")
    total = ms // 1000
    h, rest = divmod(total, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def plays(n):
    """Thousands separators: 1234567 -> '1,234,567'."""
    if n < 0:
        raise ValueError("negative count")
    return f"{n:,}"


def slug(text):
    """URL slug: lowercase ascii words joined by single dashes, no leading or trailing dashes."""
    text = text.lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def total_label(ms):
    """Playlist footer: 'X hr Y min' from one hour, otherwise 'Y min Z sec'."""
    total = ms // 1000
    h, rest = divmod(total, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h} hr {m} min"
    return f"{m} min {s} sec"

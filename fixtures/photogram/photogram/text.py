"""Text helpers: usernames, hashtags, mentions, counters, relative time."""
import re

USERNAME = re.compile(r"^[a-z0-9._]{1,30}$")
TAG = re.compile(r"#(\w+)")
MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9._]{1,30})")


def normalize_username(name):
    """Lowercase, strip a leading @ and surrounding spaces; raise ValueError if invalid."""
    value = name.strip().lstrip("@").lower()
    if not USERNAME.match(value):
        raise ValueError(f"invalid username: {name!r}")
    if value.startswith(".") or value.endswith(".") or ".." in value:
        raise ValueError(f"invalid username: {name!r}")
    return value


def extract_hashtags(caption):
    """Unique hashtags in order of first appearance, lowercased, without '#'."""
    seen = []
    for tag in TAG.findall(caption):
        tag = tag.lower()
        if tag not in seen:
            seen.append(tag)
    return seen


def extract_mentions(caption):
    """Unique @mentions in order, lowercased, without '@'."""
    seen = []
    for name in MENTION.findall(caption):
        name = name.lower().rstrip(".")
        if name and name not in seen:
            seen.append(name)
    return seen


def format_count(n):
    """999 -> '999', 1200 -> '1.2K', 15000 -> '15K', 3400000 -> '3.4M' (one decimal, dropped when .0)."""
    if n < 1000:
        return str(n)
    for size, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= size:
            value = n / size
            text = f"{value:.1f}".rstrip("0").rstrip(".") if value < 100 else str(int(value))
            return text + suffix
    return str(n)


def time_ago(seconds):
    """Compact relative time: <60s 'just now', then minutes 'm', hours 'h', days 'd', weeks 'w'."""
    if seconds < 0:
        raise ValueError("seconds must not be negative")
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    if days < 7:
        return f"{days}d"
    return f"{days // 7}w"


def truncate_caption(caption, limit=125):
    """Shorten long captions for previews, cutting at a word boundary and adding '…'."""
    if len(caption) <= limit:
        return caption
    cut = caption[:limit]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip() + "…"

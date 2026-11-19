"""Listening statistics."""
from .models import Play

MIN_PLAY_MS = 30_000


def record(history, user, track_id, ms_played, day):
    """Append a listen. It only counts as a play (returns True) after at least 30 seconds."""
    if ms_played < 0:
        raise ValueError("negative listen time")
    if ms_played < MIN_PLAY_MS:
        return False
    history.append(Play(user, track_id, ms_played, day))
    return True


def total_ms(history, user):
    return sum(p.ms_played for p in history if p.user == user)


def top_artists(library, history, user, n=5):
    """Artists by number of plays for this user; ties alphabetical."""
    counts = {}
    for p in history:
        if p.user != user:
            continue
        artist = library.get(p.track_id).artist
        counts[artist] = counts.get(artist, 0) + 1
    return sorted(counts, key=lambda a: (-counts[a], a))[:n]


def streak(history, user, today):
    """Consecutive days ending today (or yesterday) with at least one play."""
    days = {p.day for p in history if p.user == user}
    start = today if today in days else today - 1
    if start not in days:
        return 0
    count = 0
    while start - count in days:
        count += 1
    return count


def wrapped(library, history, user):
    """Year-in-review summary: minutes listened (rounded down), top artist, number of distinct tracks."""
    mine = [p for p in history if p.user == user]
    artists = top_artists(library, history, user, 1)
    return {"minutes": total_ms(history, user) // 60000, "top_artist": artists[0] if artists else None,
            "distinct_tracks": len({p.track_id for p in mine})}

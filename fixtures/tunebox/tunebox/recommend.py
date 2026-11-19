"""Recommendations from genre overlap and listening history."""


def jaccard(a, b):
    a, b = set(a), set(b)
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def similar(library, track_id, n=5):
    """Tracks most similar to the given one: genre Jaccard similarity, +0.5 for the same artist.

    Never the track itself; tracks with score 0 are left out; ties go to the more played, then lower id.
    """
    seed = library.get(track_id)
    scored = []
    for t in library.tracks.values():
        if t.id == seed.id:
            continue
        score = jaccard(seed.genres, t.genres) + (0.5 if t.artist == seed.artist else 0.0)
        if score > 0:
            scored.append((-score, -library.play_counts[t.id], t.id))
    scored.sort()
    return [library.get(s[2]) for s in scored[:n]]


def daily_mix(library, history, n=10, allow_explicit=True):
    """A mix from the user's favourite genres (by plays in history) that skips tracks heard in history.

    Genres are weighted by how often they occur in the history; a track's score is the sum of its genres' weights.
    """
    weights = {}
    heard = set()
    for play in history:
        heard.add(play.track_id)
        for g in library.get(play.track_id).genres:
            weights[g] = weights.get(g, 0) + 1
    candidates = []
    for t in library.tracks.values():
        if t.id in heard or (t.explicit and not allow_explicit):
            continue
        score = sum(weights.get(g, 0) for g in t.genres)
        if score > 0:
            candidates.append((-score, t.title, t.id))
    candidates.sort()
    return [library.get(c[2]) for c in candidates[:n]]

from tunebox.models import Play
from tunebox.recommend import daily_mix, jaccard, similar


def test_jaccard():
    """Genre similarity is shared genres over all genres; two empty sets score 0."""
    assert jaccard(("a", "b"), ("b", "c")) == 1 / 3
    assert jaccard((), ()) == 0.0
    assert jaccard(("a",), ("a",)) == 1.0


def test_similar_prefers_genre_and_artist(lib):
    """Similar tracks rank by genre overlap plus a bonus for the same artist, never the track itself."""
    ids = [t.id for t in similar(lib, 1)]
    assert ids[0] == 2 and 1 not in ids
    assert ids == [2, 3]


def test_similar_excludes_zero_scores_and_breaks_ties_by_plays(lib):
    """Tracks with no genre or artist in common are left out; equal scores go to the more played track."""
    lib.add("Pop Song", "Zed", "Z", 100_000, genres=("pop",))
    lib.record_play(7)
    ids = [t.id for t in similar(lib, 3)]
    assert ids[:2] == [7, 4] or ids[0] == 7
    assert 6 not in ids


def test_similar_limit(lib):
    """Similar returns at most n tracks."""
    assert len(similar(lib, 2, n=1)) == 1


def test_daily_mix_uses_favourite_genres_and_skips_heard(lib):
    """The daily mix favours genres you play most and skips tracks you have already heard."""
    history = [Play("u", 1, 60_000, 1), Play("u", 2, 60_000, 1)]
    ids = [t.id for t in daily_mix(lib, history)]
    assert 1 not in ids and 2 not in ids
    assert ids[0] == 5
    assert set(ids) == {3, 5}


def test_daily_mix_clean(lib):
    """The daily mix can leave out explicit tracks."""
    history = [Play("u", 3, 60_000, 1), Play("u", 4, 60_000, 1)]
    lib.add("Loud", "X", "Y", 100_000, explicit=True, genres=("rock",))
    assert 7 in [t.id for t in daily_mix(lib, history)]
    assert 7 not in [t.id for t in daily_mix(lib, history, allow_explicit=False)]


def test_daily_mix_empty_history(lib):
    """With no listening history there is nothing to base a mix on."""
    assert daily_mix(lib, []) == []

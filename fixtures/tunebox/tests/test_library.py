import pytest


def test_add_and_get(lib):
    """Tracks get sequential ids and can be fetched; unknown ids raise KeyError."""
    assert lib.get(1).title == "Blue Sky"
    with pytest.raises(KeyError):
        lib.get(99)


def test_add_rejects_bad_duration(lib):
    """A track must have a positive duration."""
    with pytest.raises(ValueError):
        lib.add("x", "y", "z", 0)


def test_genres_lowercased(lib):
    """Genres are stored lowercase."""
    t = lib.add("x", "y", "z", 1000, genres=("Jazz", "SOUL"))
    assert t.genres == ("jazz", "soul")


def test_search_ranks_title_over_artist_over_album(lib):
    """Search ranks title matches above artist matches above album matches."""
    lib.add("Tides of Time", "Zed", "Misc", 100_000)
    lib.add("Other", "Tidesman", "Misc", 100_000)
    titles = [t.title for t in lib.search("tides")]
    assert titles[:2] == ["Tides of Time", "Other"]
    assert set(titles[2:]) == {"Ocean Blue", "Lullaby"}


def test_search_prefers_more_plays(lib):
    """Within the same rank, more-played tracks come first."""
    lib.record_play(5)
    assert [t.title for t in lib.search("blue")] == ["Ocean Blue", "Blue Sky"]
    assert [t.title for t in lib.search("BLUE")][:1] == ["Ocean Blue"]


def test_search_ties_alphabetical_and_empty(lib):
    """Without plays, matches of the same rank are alphabetical; an empty query finds nothing."""
    assert [t.title for t in lib.search("sky")] == ["Blue Sky", "Skyline"]
    assert lib.search("   ") == []


def test_search_limit(lib):
    """Search returns at most `limit` tracks."""
    assert len(lib.search("a", limit=2)) == 2


def test_by_artist(lib):
    """An artist's tracks are newest first, then by title, matched case-insensitively."""
    assert [t.title for t in lib.by_artist("atlas")] == ["Skyline", "Thunder"]


def test_albums_oldest_first(lib):
    """An artist's albums are listed oldest first."""
    assert lib.albums("Atlas") == ["Storm", "City Lights"]


def test_top_tracks(lib):
    """Top tracks are the most played, ties by title, and unplayed tracks are excluded."""
    for tid in (3, 3, 1, 2):
        lib.record_play(tid)
    assert [t.title for t in lib.top_tracks()] == ["Skyline", "Blue Sky", "Night Drive"]
    assert [t.title for t in lib.top_tracks(1)] == ["Skyline"]


def test_record_play_unknown(lib):
    """Recording a play for an unknown track raises KeyError."""
    with pytest.raises(KeyError):
        lib.record_play(42)

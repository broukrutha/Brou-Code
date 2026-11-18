import pytest

from tunebox.stats import record, streak, top_artists, total_ms, wrapped


def test_play_counts_after_thirty_seconds():
    """A listen counts as a play only from 30 seconds; negative times are errors."""
    h = []
    assert record(h, "u", 1, 29_999, 1) is False
    assert record(h, "u", 1, 30_000, 1) is True
    assert len(h) == 1
    with pytest.raises(ValueError):
        record(h, "u", 1, -1, 1)


def test_total_ms_per_user():
    """Total listening time only counts that user's plays."""
    h = []
    record(h, "u", 1, 40_000, 1)
    record(h, "v", 1, 50_000, 1)
    record(h, "u", 2, 60_000, 2)
    assert total_ms(h, "u") == 100_000


def test_top_artists(lib):
    """Top artists are by play count, ties alphabetical, limited to n."""
    h = []
    for tid in (3, 4, 1, 5, 6):
        record(h, "u", tid, 60_000, 1)
    assert top_artists(lib, h, "u") == ["Atlas", "Mira", "Nova"]
    assert top_artists(lib, h, "u", 1) == ["Atlas"]


def test_streak():
    """A streak counts consecutive days with plays ending today, or yesterday if nothing yet today."""
    h = []
    for day in (3, 4, 5, 7):
        record(h, "u", 1, 60_000, day)
    assert streak(h, "u", 7) == 1
    assert streak(h, "u", 6) == 3
    assert streak(h, "u", 9) == 0
    assert streak(h, "v", 7) == 0


def test_wrapped(lib):
    """Wrapped reports whole minutes listened, the top artist and distinct tracks."""
    h = []
    record(h, "u", 1, 90_000, 1)
    record(h, "u", 1, 90_000, 2)
    record(h, "u", 3, 59_000, 2)
    assert wrapped(lib, h, "u") == {"minutes": 3, "top_artist": "Nova", "distinct_tracks": 2}
    assert wrapped(lib, h, "nobody") == {"minutes": 0, "top_artist": None, "distinct_tracks": 0}

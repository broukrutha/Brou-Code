import pytest

from tunebox.fmt import duration, plays, slug, total_label


@pytest.mark.parametrize("ms,label", [(0, "0:00"), (999, "0:00"), (61_000, "1:01"), (59_999, "0:59"), (600_000, "10:00"),
                                      (3_599_000, "59:59"), (3_600_000, "1:00:00"), (3_725_000, "1:02:05")])
def test_duration(ms, label):
    """Durations show as m:ss, and as h:mm:ss from one hour."""
    assert duration(ms) == label


def test_duration_negative():
    """A negative duration is an error."""
    with pytest.raises(ValueError):
        duration(-1)


def test_plays_separators():
    """Play counts use thousands separators."""
    assert plays(1234567) == "1,234,567" and plays(999) == "999"
    with pytest.raises(ValueError):
        plays(-5)


@pytest.mark.parametrize("text,s", [("Blue Sky", "blue-sky"), ("  Rock & Roll!! ", "rock-and-roll"), ("--Hi--", "hi"), ("Song 2", "song-2")])
def test_slug(text, s):
    """Slugs are lowercase words joined by single dashes, with & spelled 'and'."""
    assert slug(text) == s


@pytest.mark.parametrize("ms,label", [(59_000, "0 min 59 sec"), (754_000, "12 min 34 sec"), (3_600_000, "1 hr 0 min"), (5_520_000, "1 hr 32 min")])
def test_total_label(ms, label):
    """Playlist totals read 'Y min Z sec', or 'X hr Y min' from one hour."""
    assert total_label(ms) == label

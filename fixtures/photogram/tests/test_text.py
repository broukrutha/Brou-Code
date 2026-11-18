import pytest

from photogram.text import extract_hashtags, extract_mentions, format_count, normalize_username, time_ago, truncate_caption


def test_username_is_normalized():
    """Usernames are stored lowercase without a leading @ or spaces."""
    assert normalize_username("  @Ana.Smith ") == "ana.smith"


@pytest.mark.parametrize("bad", ["", "a" * 31, "has space", "émile", ".dot", "dot.", "two..dots"])
def test_invalid_usernames_rejected(bad):
    """Usernames must be 1-30 chars of a-z, 0-9, '.', '_' and cannot start/end with '.' or contain '..'."""
    with pytest.raises(ValueError):
        normalize_username(bad)


def test_username_length_limit_is_inclusive():
    """A 30-character username is allowed."""
    assert normalize_username("a" * 30) == "a" * 30


def test_hashtags_unique_lowercase_in_order():
    """Hashtags are extracted once each, lowercased, in the order they first appear."""
    assert extract_hashtags("#Sun at the #beach, more #sun! #Beach") == ["sun", "beach"]


def test_no_hashtags():
    """A caption without hashtags has none."""
    assert extract_hashtags("plain caption") == []


def test_mentions_ignore_emails_and_dedupe():
    """@mentions are extracted once, lowercased, and email addresses are not mentions."""
    assert extract_mentions("hi @Ben and @ben, mail me at x@y.com, cc @cai.") == ["ben", "cai"]


@pytest.mark.parametrize("n,label", [(0, "0"), (999, "999"), (1000, "1K"), (1200, "1.2K"), (15000, "15K"),
                                     (999_000, "999K"), (1_000_000, "1M"), (3_450_000, "3.5M"), (2_000_000_000, "2B")])
def test_format_count(n, label):
    """Counts show as 999, 1.2K, 15K, 3.5M, 2B (one decimal, no trailing .0)."""
    assert format_count(n) == label


@pytest.mark.parametrize("s,label", [(0, "just now"), (59, "just now"), (60, "1m"), (3599, "59m"), (3600, "1h"),
                                     (86399, "23h"), (86400, "1d"), (6 * 86400, "6d"), (7 * 86400, "1w"), (30 * 86400, "4w")])
def test_time_ago(s, label):
    """Relative times: under a minute is 'just now', then m, h, d and w."""
    assert time_ago(s) == label


def test_time_ago_rejects_negative():
    """A negative age is an error."""
    with pytest.raises(ValueError):
        time_ago(-1)


def test_short_caption_unchanged():
    """Captions within the limit are shown in full."""
    assert truncate_caption("hello world", 20) == "hello world"


def test_long_caption_cut_at_word():
    """Long captions are cut at a word boundary and end with an ellipsis."""
    out = truncate_caption("the quick brown fox jumps over the lazy dog", 20)
    assert out == "the quick brown fox…"
    assert len(out) <= 21

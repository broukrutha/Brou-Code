import pytest

from tunebox.queue import PlayQueue


def test_next_until_end():
    """Next walks the queue and returns None at the end when repeat is off."""
    q = PlayQueue([1, 2, 3])
    assert q.next() == 2 and q.next() == 3 and q.next() is None


def test_repeat_all_wraps():
    """With repeat all, the queue wraps to the start."""
    q = PlayQueue([1, 2])
    q.set_repeat("all")
    assert [q.next(), q.next(), q.next()] == [2, 1, 2]


def test_repeat_one():
    """With repeat one, next keeps playing the same track."""
    q = PlayQueue([1, 2])
    q.set_repeat("one")
    assert q.next() == 1 and q.next() == 1


def test_bad_repeat_mode():
    """Unknown repeat modes are rejected."""
    with pytest.raises(ValueError):
        PlayQueue([1]).set_repeat("twice")


def test_empty_queue_rejected():
    """A queue needs at least one track."""
    with pytest.raises(ValueError):
        PlayQueue([])


def test_previous_restarts_after_three_seconds():
    """Previous restarts the current track if more than 3 s have played, otherwise goes back one track."""
    q = PlayQueue([1, 2, 3])
    q.next()
    assert q.previous(5000) == 2
    assert q.previous(3000) == 1
    assert q.previous(0) == 1


def test_shuffle_keeps_current_and_all_tracks():
    """Shuffling keeps the current track playing and still contains every track exactly once."""
    q = PlayQueue(list(range(1, 11)), seed=7)
    q.next()
    q.shuffle()
    assert q.current == 2 and q.order[:2] == [1, 2]
    assert sorted(q.order) == list(range(1, 11))
    assert q.order != list(range(1, 11))


def test_shuffled_plays_every_track_once():
    """A shuffled queue plays every track once before ending."""
    q = PlayQueue(list(range(1, 9)), seed=3)
    q.shuffle()
    heard = [q.current]
    while (t := q.next()) is not None:
        heard.append(t)
    assert sorted(heard) == list(range(1, 9))


def test_unshuffle_continues_from_current():
    """Turning shuffle off restores the original order and continues after the current track."""
    q = PlayQueue([1, 2, 3, 4, 5], seed=1)
    q.shuffle()
    q.next()
    cur = q.current
    q.unshuffle()
    assert q.order == [1, 2, 3, 4, 5] and q.current == cur and not q.shuffled


def test_play_next_and_add_to_end():
    """Play-next inserts right after the current track; add-to-end appends."""
    q = PlayQueue([1, 2, 3])
    q.play_next(9)
    q.add_to_end(8)
    assert q.order == [1, 9, 2, 3, 8]
    assert q.next() == 9


def test_upcoming():
    """Upcoming lists the next tracks, wrapping only when repeat is 'all'."""
    q = PlayQueue([1, 2, 3])
    q.next()
    assert q.upcoming(5) == [3]
    q.set_repeat("all")
    assert q.upcoming(4) == [3, 1, 2, 3]

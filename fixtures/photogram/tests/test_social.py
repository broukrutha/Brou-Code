import pytest

from photogram.accounts import block
from photogram.social import (accept_request, can_view, follow, followers, following, is_following, mutuals,
                              suggestions, unfollow)


def test_follow_public(store, people):
    """Following a public account takes effect immediately."""
    assert follow(store, people["ana"].id, people["ben"].id) == "following"
    assert is_following(store, people["ana"].id, people["ben"].id)


def test_follow_private_creates_request(store, people):
    """Following a private account creates a pending request until it is accepted."""
    a, d = people["ana"].id, people["dee"].id
    assert follow(store, a, d) == "requested"
    assert not is_following(store, a, d)
    accept_request(store, d, a)
    assert is_following(store, a, d)


def test_accept_unknown_request(store, people):
    """Accepting a request that was never made raises KeyError."""
    with pytest.raises(KeyError):
        accept_request(store, people["dee"].id, people["ana"].id)


def test_cannot_follow_self(store, people):
    """You cannot follow yourself."""
    with pytest.raises(ValueError):
        follow(store, people["ana"].id, people["ana"].id)


def test_cannot_follow_when_blocked(store, people):
    """If either user blocked the other, following is refused."""
    block(store, people["ben"].id, people["ana"].id)
    with pytest.raises(PermissionError):
        follow(store, people["ana"].id, people["ben"].id)


def test_follow_twice_is_idempotent(store, people):
    """Following someone you already follow changes nothing."""
    follow(store, people["ana"].id, people["ben"].id)
    assert follow(store, people["ana"].id, people["ben"].id) == "following"
    assert followers(store, people["ben"].id) == [people["ana"].id]


def test_unfollow_also_cancels_request(store, people):
    """Unfollowing removes a follow and cancels a pending request."""
    a, b, d = people["ana"].id, people["ben"].id, people["dee"].id
    follow(store, a, b)
    follow(store, a, d)
    unfollow(store, a, b)
    unfollow(store, a, d)
    assert not is_following(store, a, b)
    with pytest.raises(KeyError):
        accept_request(store, d, a)


def test_followers_and_following_sorted(store, people):
    """Follower and following lists are sorted by user id."""
    a, b, c = people["ana"].id, people["ben"].id, people["cai"].id
    follow(store, c, a)
    follow(store, b, a)
    follow(store, a, c)
    follow(store, a, b)
    assert followers(store, a) == [b, c]
    assert following(store, a) == [b, c]


def test_mutuals(store, people):
    """Mutuals are the accounts both users follow."""
    a, b, c, d = (people[n].id for n in ("ana", "ben", "cai", "dee"))
    follow(store, a, c)
    follow(store, b, c)
    follow(store, a, b)
    assert mutuals(store, a, b) == [c]


def test_suggestions_rank_friends_of_friends(store):
    """Suggestions are friends of friends, most shared connections first, excluding you and people you follow."""
    from photogram.accounts import register
    u = {n: register(store, n).id for n in "abcdef"}
    follow(store, u["a"], u["b"])
    follow(store, u["a"], u["c"])
    follow(store, u["b"], u["d"])
    follow(store, u["c"], u["d"])
    follow(store, u["c"], u["e"])
    follow(store, u["b"], u["a"])
    follow(store, u["c"], u["b"])
    assert suggestions(store, u["a"]) == [u["d"], u["e"]]


def test_suggestions_limit_and_blocked(store):
    """Suggestions respect the limit and never include blocked users."""
    from photogram.accounts import register
    u = {n: register(store, n).id for n in "abcde"}
    follow(store, u["a"], u["b"])
    for n in "cde":
        follow(store, u["b"], u[n])
    block(store, u["a"], u["c"])
    assert suggestions(store, u["a"], limit=1) == [u["d"]]
    assert u["c"] not in suggestions(store, u["a"])


def test_can_view_private(store, people):
    """Private accounts are visible only to the owner and accepted followers."""
    a, d = people["ana"].id, people["dee"].id
    assert can_view(store, d, d)
    assert not can_view(store, a, d)
    follow(store, a, d)
    accept_request(store, d, a)
    assert can_view(store, a, d)


def test_can_view_blocked_public(store, people):
    """A blocked user cannot see a public account."""
    a, b = people["ana"].id, people["ben"].id
    assert can_view(store, a, b)
    block(store, b, a)
    assert not can_view(store, a, b)

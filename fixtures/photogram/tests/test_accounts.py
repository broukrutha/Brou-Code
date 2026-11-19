import pytest

from photogram.accounts import block, find_user, get_user, is_blocked, register, rename, unblock
from photogram.social import follow, is_following


def test_register_and_find(store):
    """A registered user can be found by name in any case, with or without @."""
    u = register(store, "Ana")
    assert find_user(store, "@ANA").id == u.id


def test_duplicate_username_rejected(store):
    """Two accounts cannot share a username, even with different case."""
    register(store, "ana")
    with pytest.raises(ValueError):
        register(store, "ANA")


def test_bio_limit(store):
    """Bios longer than 150 characters are rejected; exactly 150 is fine."""
    register(store, "ok", bio="x" * 150)
    with pytest.raises(ValueError):
        register(store, "toolong", bio="x" * 151)


def test_find_missing_user(store):
    """Looking up an unknown or invalid name returns None."""
    assert find_user(store, "nobody") is None
    assert find_user(store, "bad name") is None


def test_get_user_missing_raises(store):
    """Getting a user id that does not exist raises KeyError."""
    with pytest.raises(KeyError):
        get_user(store, 999)


def test_rename(store, people):
    """Users can rename themselves to a free name; taking someone else's name fails."""
    rename(store, people["ana"].id, "ana2")
    assert find_user(store, "ana2").id == people["ana"].id
    with pytest.raises(ValueError):
        rename(store, people["ana"].id, "ben")


def test_rename_to_same_name_allowed(store, people):
    """Renaming to your own current name is allowed."""
    rename(store, people["ana"].id, "ANA")
    assert people["ana"].username == "ana"


def test_block_removes_follows_both_ways(store, people):
    """Blocking removes the follow relationship in both directions."""
    a, b = people["ana"].id, people["ben"].id
    follow(store, a, b)
    follow(store, b, a)
    block(store, a, b)
    assert not is_following(store, a, b) and not is_following(store, b, a)
    assert is_blocked(store, b, a)


def test_cannot_block_self(store, people):
    """You cannot block yourself."""
    with pytest.raises(ValueError):
        block(store, people["ana"].id, people["ana"].id)


def test_unblock(store, people):
    """Unblocking lifts the block."""
    a, b = people["ana"].id, people["ben"].id
    block(store, a, b)
    unblock(store, a, b)
    assert not is_blocked(store, a, b)

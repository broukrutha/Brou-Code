"""User accounts."""
from .models import User
from .text import normalize_username

MAX_BIO = 150


def register(store, username, bio="", private=False):
    name = normalize_username(username)
    if find_user(store, name) is not None:
        raise ValueError(f"username taken: {name}")
    if len(bio) > MAX_BIO:
        raise ValueError("bio too long")
    user = User(store.new_id(), name, bio, private)
    store.users[user.id] = user
    return user


def find_user(store, username):
    """Look a user up by name, case-insensitively and with or without '@'. None if missing."""
    try:
        name = normalize_username(username)
    except ValueError:
        return None
    for user in store.users.values():
        if user.username == name:
            return user
    return None


def get_user(store, user_id):
    user = store.users.get(user_id)
    if user is None:
        raise KeyError(f"no user {user_id}")
    return user


def rename(store, user_id, new_name):
    user = get_user(store, user_id)
    name = normalize_username(new_name)
    other = find_user(store, name)
    if other is not None and other.id != user_id:
        raise ValueError(f"username taken: {name}")
    user.username = name
    return user


def block(store, blocker_id, blocked_id):
    """Blocking removes follows in both directions and pending requests."""
    if blocker_id == blocked_id:
        raise ValueError("cannot block yourself")
    store.blocks.add((blocker_id, blocked_id))
    for pair in ((blocker_id, blocked_id), (blocked_id, blocker_id)):
        store.follows.discard(pair)
        store.requests.discard(pair)


def unblock(store, blocker_id, blocked_id):
    store.blocks.discard((blocker_id, blocked_id))


def is_blocked(store, a, b):
    """True if either user blocked the other."""
    return (a, b) in store.blocks or (b, a) in store.blocks

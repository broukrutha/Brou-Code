"""Follow graph."""
from .accounts import get_user, is_blocked


def follow(store, follower_id, followee_id):
    """Follow someone. Private accounts get a pending request instead. Returns 'following' or 'requested'."""
    if follower_id == followee_id:
        raise ValueError("cannot follow yourself")
    if is_blocked(store, follower_id, followee_id):
        raise PermissionError("blocked")
    target = get_user(store, followee_id)
    if (follower_id, followee_id) in store.follows:
        return "following"
    if target.private:
        store.requests.add((follower_id, followee_id))
        return "requested"
    store.follows.add((follower_id, followee_id))
    return "following"


def accept_request(store, owner_id, requester_id):
    if (requester_id, owner_id) not in store.requests:
        raise KeyError("no such request")
    store.requests.discard((requester_id, owner_id))
    store.follows.add((requester_id, owner_id))


def unfollow(store, follower_id, followee_id):
    store.follows.discard((follower_id, followee_id))
    store.requests.discard((follower_id, followee_id))


def is_following(store, follower_id, followee_id):
    return (follower_id, followee_id) in store.follows


def followers(store, user_id):
    return sorted(a for a, b in store.follows if b == user_id)


def following(store, user_id):
    return sorted(b for a, b in store.follows if a == user_id)


def mutuals(store, a, b):
    """Accounts that both a and b follow."""
    return sorted(set(following(store, a)) & set(following(store, b)))


def suggestions(store, user_id, limit=5):
    """Friends of friends, ranked by how many of your followees follow them (ties: lower id first).

    Never suggests yourself, people you already follow, or anyone blocked either way.
    """
    mine = set(following(store, user_id))
    scores = {}
    for friend in mine:
        for candidate in following(store, friend):
            if candidate == user_id or candidate in mine or is_blocked(store, user_id, candidate):
                continue
            scores[candidate] = scores.get(candidate, 0) + 1
    ranked = sorted(scores, key=lambda uid: (-scores[uid], uid))
    return ranked[:limit]


def can_view(store, viewer_id, author_id):
    """Public accounts are visible to all non-blocked users; private ones to followers and the owner."""
    if viewer_id == author_id:
        return True
    if is_blocked(store, viewer_id, author_id):
        return False
    author = get_user(store, author_id)
    return not author.private or is_following(store, viewer_id, author_id)

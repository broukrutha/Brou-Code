"""Search users and hashtags."""
from .text import extract_hashtags


def search_users(store, query, limit=10):
    """Case-insensitive username search: exact match first, then prefix matches, then substring matches.

    Within a group, shorter usernames come first, then alphabetical.
    """
    q = query.strip().lstrip("@").lower()
    if not q:
        return []
    exact, prefix, contains = [], [], []
    for user in store.users.values():
        name = user.username
        if name == q:
            exact.append(user)
        elif name.startswith(q):
            prefix.append(user)
        elif q in name:
            contains.append(user)
    key = lambda u: (len(u.username), u.username)
    return (sorted(exact, key=key) + sorted(prefix, key=key) + sorted(contains, key=key))[:limit]


def posts_with_tag(store, tag):
    """Posts whose caption contains #tag (case-insensitive), newest first, excluding archived posts."""
    tag = tag.lstrip("#").lower()
    hits = [p for p in store.posts.values() if not p.archived and tag in extract_hashtags(p.caption)]
    return sorted(hits, key=lambda p: (p.created_at, p.id), reverse=True)


def trending_tags(store, limit=5):
    """Most used hashtags across all non-archived posts; ties broken alphabetically."""
    counts = {}
    for post in store.posts.values():
        if post.archived:
            continue
        for tag in extract_hashtags(post.caption):
            counts[tag] = counts.get(tag, 0) + 1
    return sorted(counts, key=lambda t: (-counts[t], t))[:limit]

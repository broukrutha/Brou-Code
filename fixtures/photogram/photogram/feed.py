"""Home feed and explore."""
from .accounts import is_blocked
from .posts import like_count
from .social import can_view, following


def home_feed(store, user_id, page=1, page_size=10):
    """Your posts and posts of people you follow, newest first, paginated (page 1 is the first page)."""
    if page < 1 or page_size < 1:
        raise ValueError("page and page_size must be positive")
    authors = set(following(store, user_id)) | {user_id}
    posts = [p for p in store.posts.values() if p.author_id in authors and not p.archived]
    posts.sort(key=lambda p: (p.created_at, p.id), reverse=True)
    start = (page - 1) * page_size
    return posts[start:start + page_size]


def explore(store, user_id, limit=10):
    """Popular posts from public accounts you don't follow (not your own), most liked first, then newest."""
    followed = set(following(store, user_id))
    candidates = [p for p in store.posts.values()
                  if p.author_id != user_id and p.author_id not in followed and not p.archived
                  and not is_blocked(store, user_id, p.author_id) and can_view(store, user_id, p.author_id)]
    candidates.sort(key=lambda p: (-like_count(store, p.id), -p.created_at))
    return candidates[:limit]


def has_more(store, user_id, page, page_size=10):
    """True if a later page of the home feed has posts."""
    return len(home_feed(store, user_id, page + 1, page_size)) > 0

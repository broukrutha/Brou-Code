from photogram.accounts import register
from photogram.posts import archive, create_post
from photogram.search import posts_with_tag, search_users, trending_tags


def test_search_ranking(store):
    """User search lists exact matches, then prefix matches, then other matches; shorter names first in a group."""
    for n in ("annabel", "ann", "joann", "anna", "bob"):
        register(store, n)
    assert [u.username for u in search_users(store, "ann")] == ["ann", "anna", "annabel", "joann"]


def test_search_case_and_at(store):
    """Search ignores case and a leading @."""
    register(store, "photo.fan")
    assert [u.username for u in search_users(store, "@PHOTO")] == ["photo.fan"]


def test_search_empty_and_limit(store):
    """An empty query finds nothing; results respect the limit."""
    for n in ("aa", "ab", "ac"):
        register(store, n)
    assert search_users(store, "  ") == []
    assert len(search_users(store, "a", limit=2)) == 2


def test_posts_with_tag(store):
    """Tag search is case-insensitive, newest first, and skips archived posts."""
    u = register(store, "ana").id
    p1 = create_post(store, u, "#Sun day")
    p2 = create_post(store, u, "more #sun")
    p3 = create_post(store, u, "#sun archived")
    create_post(store, u, "#sunset is different")
    archive(store, u, p3.id)
    assert [p.id for p in posts_with_tag(store, "#SUN")] == [p2.id, p1.id]


def test_trending_tags(store):
    """Trending tags are the most used, ties alphabetical, counting each post once per tag."""
    u = register(store, "ana").id
    create_post(store, u, "#b #a #b")
    create_post(store, u, "#b")
    create_post(store, u, "#c #a")
    create_post(store, u, "#b")
    create_post(store, u, "#d")
    assert trending_tags(store, limit=2) == ["b", "a"]
    assert trending_tags(store) == ["b", "a", "c", "d"]

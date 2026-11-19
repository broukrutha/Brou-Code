import pytest

from photogram.accounts import block
from photogram.feed import explore, has_more, home_feed
from photogram.posts import archive, create_post, like
from photogram.social import follow, unfollow


def test_home_feed_newest_first_with_own_posts(store, people):
    """The home feed shows your posts and followed accounts' posts, newest first."""
    a, b, c = people["ana"].id, people["ben"].id, people["cai"].id
    follow(store, a, b)
    p1 = create_post(store, b, "b1")
    p2 = create_post(store, c, "c1")
    p3 = create_post(store, a, "a1")
    p4 = create_post(store, b, "b2")
    assert [p.id for p in home_feed(store, a)] == [p4.id, p3.id, p1.id]
    assert p2.id not in [p.id for p in home_feed(store, a)]


def test_unfollow_removes_from_feed(store, people):
    """After unfollowing someone, their posts leave your feed."""
    a, b = people["ana"].id, people["ben"].id
    follow(store, a, b)
    create_post(store, b, "x")
    unfollow(store, a, b)
    assert home_feed(store, a) == []


def test_feed_pagination(store, people):
    """The feed is paginated: page 1 has the newest page_size posts, later pages continue, past the end is empty."""
    a = people["ana"].id
    posts = [create_post(store, a, str(i)) for i in range(5)]
    assert [p.id for p in home_feed(store, a, 1, 2)] == [posts[4].id, posts[3].id]
    assert [p.id for p in home_feed(store, a, 3, 2)] == [posts[0].id]
    assert home_feed(store, a, 4, 2) == []


def test_has_more(store, people):
    """has_more tells whether another feed page exists."""
    a = people["ana"].id
    for i in range(3):
        create_post(store, a, str(i))
    assert has_more(store, a, 1, 2)
    assert not has_more(store, a, 2, 2)


def test_feed_rejects_bad_pages(store, people):
    """Page numbers and sizes below 1 are errors."""
    with pytest.raises(ValueError):
        home_feed(store, people["ana"].id, 0)
    with pytest.raises(ValueError):
        home_feed(store, people["ana"].id, 1, 0)


def test_archived_not_in_feed(store, people):
    """Archived posts do not appear in the feed."""
    a = people["ana"].id
    p = create_post(store, a, "x")
    archive(store, a, p.id)
    assert home_feed(store, a) == []


def test_explore_most_liked_first(store, people):
    """Explore shows public posts from accounts you don't follow, most liked first, then newest."""
    a, b, c = people["ana"].id, people["ben"].id, people["cai"].id
    p1 = create_post(store, b, "old popular")
    p2 = create_post(store, c, "new")
    p3 = create_post(store, c, "newer")
    like(store, a, p1.id)
    like(store, c, p1.id)
    assert [p.id for p in explore(store, a)] == [p1.id, p3.id, p2.id]


def test_explore_excludes_followed_own_private_blocked(store, people):
    """Explore never shows your own posts, followed accounts, private accounts or blocked users."""
    a, b, c, d = (people[n].id for n in ("ana", "ben", "cai", "dee"))
    create_post(store, a, "mine")
    create_post(store, b, "followed")
    create_post(store, d, "private")
    p = create_post(store, c, "blocked")
    follow(store, a, b)
    assert [x.id for x in explore(store, a)] == [p.id]
    block(store, c, a)
    assert explore(store, a) == []


def test_explore_limit(store, people):
    """Explore returns at most `limit` posts."""
    for i in range(4):
        create_post(store, people["ben"].id, str(i))
    assert len(explore(store, people["ana"].id, limit=3)) == 3

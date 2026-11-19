import pytest

from photogram.posts import (add_comment, archive, comments_for, create_post, delete_comment, delete_post, get_post,
                             like, like_count, liked_by, unlike)
from photogram.social import accept_request, follow


def test_create_and_get(store, people):
    """A new post can be fetched by anyone allowed to see its author."""
    p = create_post(store, people["ana"].id, "hello")
    assert get_post(store, people["ben"].id, p.id).caption == "hello"


def test_caption_limit(store, people):
    """Captions over 2200 characters are rejected; exactly 2200 is fine."""
    create_post(store, people["ana"].id, "x" * 2200)
    with pytest.raises(ValueError):
        create_post(store, people["ana"].id, "x" * 2201)


def test_private_post_hidden(store, people):
    """Posts of a private account are hidden from non-followers."""
    p = create_post(store, people["dee"].id, "secret")
    with pytest.raises(PermissionError):
        get_post(store, people["ana"].id, p.id)


def test_like_idempotent_and_count(store, people):
    """Liking twice counts once; the like count and liker list update."""
    p = create_post(store, people["ana"].id, "x")
    like(store, people["ben"].id, p.id)
    like(store, people["ben"].id, p.id)
    like(store, people["cai"].id, p.id)
    assert like_count(store, p.id) == 2
    assert liked_by(store, p.id) == [people["ben"].id, people["cai"].id]


def test_unlike(store, people):
    """Unliking removes your like."""
    p = create_post(store, people["ana"].id, "x")
    like(store, people["ben"].id, p.id)
    unlike(store, people["ben"].id, p.id)
    assert like_count(store, p.id) == 0


def test_cannot_like_invisible_post(store, people):
    """You cannot like a post you are not allowed to see."""
    p = create_post(store, people["dee"].id, "x")
    with pytest.raises(PermissionError):
        like(store, people["ana"].id, p.id)


def test_delete_post_only_author(store, people):
    """Only the author can delete a post, and its likes and comments disappear with it."""
    p = create_post(store, people["ana"].id, "x")
    like(store, people["ben"].id, p.id)
    add_comment(store, people["ben"].id, p.id, "nice")
    with pytest.raises(PermissionError):
        delete_post(store, people["ben"].id, p.id)
    delete_post(store, people["ana"].id, p.id)
    assert like_count(store, p.id) == 0 and comments_for(store, p.id) == []


def test_delete_missing_post(store, people):
    """Deleting a post that does not exist raises KeyError."""
    with pytest.raises(KeyError):
        delete_post(store, people["ana"].id, 404)


def test_archived_post_hidden_from_others(store, people):
    """Archived posts are hidden from others but still visible to the author."""
    p = create_post(store, people["ana"].id, "x")
    archive(store, people["ana"].id, p.id)
    assert get_post(store, people["ana"].id, p.id).archived
    with pytest.raises(KeyError):
        get_post(store, people["ben"].id, p.id)


def test_archive_only_author(store, people):
    """Only the author can archive a post."""
    p = create_post(store, people["ana"].id, "x")
    with pytest.raises(PermissionError):
        archive(store, people["ben"].id, p.id)


def test_comments_trimmed_and_validated(store, people):
    """Comments are trimmed; empty comments and comments over 500 characters are rejected."""
    p = create_post(store, people["ana"].id, "x")
    assert add_comment(store, people["ben"].id, p.id, "  hi  ").text == "hi"
    with pytest.raises(ValueError):
        add_comment(store, people["ben"].id, p.id, "   ")
    with pytest.raises(ValueError):
        add_comment(store, people["ben"].id, p.id, "x" * 501)
    add_comment(store, people["ben"].id, p.id, "x" * 500)


def test_comment_order(store, people):
    """Comments are oldest first by default and newest first on request."""
    p = create_post(store, people["ana"].id, "x")
    c1 = add_comment(store, people["ben"].id, p.id, "first")
    c2 = add_comment(store, people["cai"].id, p.id, "second")
    assert [c.id for c in comments_for(store, p.id)] == [c1.id, c2.id]
    assert [c.id for c in comments_for(store, p.id, newest_first=True)] == [c2.id, c1.id]


def test_delete_comment_permissions(store, people):
    """A comment can be deleted by its author or by the post's author, but nobody else."""
    p = create_post(store, people["ana"].id, "x")
    c1 = add_comment(store, people["ben"].id, p.id, "one")
    c2 = add_comment(store, people["ben"].id, p.id, "two")
    with pytest.raises(PermissionError):
        delete_comment(store, people["cai"].id, c1.id)
    delete_comment(store, people["ben"].id, c1.id)
    delete_comment(store, people["ana"].id, c2.id)
    assert comments_for(store, p.id) == []


def test_follower_of_private_can_comment(store, people):
    """An accepted follower can comment on a private account's post."""
    p = create_post(store, people["dee"].id, "x")
    follow(store, people["ana"].id, people["dee"].id)
    accept_request(store, people["dee"].id, people["ana"].id)
    assert add_comment(store, people["ana"].id, p.id, "hey").post_id == p.id

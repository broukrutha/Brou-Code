"""Posts, likes and comments."""
from .models import Comment, Post
from .social import can_view

MAX_CAPTION = 2200
MAX_COMMENT = 500


def create_post(store, author_id, caption, image=""):
    if len(caption) > MAX_CAPTION:
        raise ValueError("caption too long")
    post = Post(store.new_id(), author_id, caption, store.tick(), image)
    store.posts[post.id] = post
    return post


def get_post(store, viewer_id, post_id):
    post = store.posts.get(post_id)
    if post is None or post.archived and post.author_id != viewer_id:
        raise KeyError(f"no post {post_id}")
    if not can_view(store, viewer_id, post.author_id):
        raise PermissionError("not allowed")
    return post


def delete_post(store, user_id, post_id):
    """Only the author can delete; likes and comments go with the post."""
    post = store.posts.get(post_id)
    if post is None:
        raise KeyError(f"no post {post_id}")
    if post.author_id != user_id:
        raise PermissionError("only the author can delete a post")
    del store.posts[post_id]
    store.likes = {(u, p) for u, p in store.likes if p != post_id}
    for cid in [c.id for c in store.comments.values() if c.post_id == post_id]:
        del store.comments[cid]


def archive(store, user_id, post_id):
    post = store.posts[post_id]
    if post.author_id != user_id:
        raise PermissionError("only the author can archive a post")
    post.archived = True


def like(store, user_id, post_id):
    """Idempotent: liking twice counts once."""
    get_post(store, user_id, post_id)
    store.likes.add((user_id, post_id))


def unlike(store, user_id, post_id):
    store.likes.discard((user_id, post_id))


def like_count(store, post_id):
    return sum(1 for _, p in store.likes if p == post_id)


def liked_by(store, post_id):
    return sorted(u for u, p in store.likes if p == post_id)


def add_comment(store, user_id, post_id, text):
    text = text.strip()
    if not text:
        raise ValueError("empty comment")
    if len(text) > MAX_COMMENT:
        raise ValueError("comment too long")
    get_post(store, user_id, post_id)
    comment = Comment(store.new_id(), post_id, user_id, text, store.tick())
    store.comments[comment.id] = comment
    return comment


def comments_for(store, post_id, newest_first=False):
    items = sorted((c for c in store.comments.values() if c.post_id == post_id), key=lambda c: (c.created_at, c.id))
    return list(reversed(items)) if newest_first else items


def delete_comment(store, user_id, comment_id):
    """The comment author or the post author may delete a comment."""
    comment = store.comments.get(comment_id)
    if comment is None:
        raise KeyError(f"no comment {comment_id}")
    post = store.posts.get(comment.post_id)
    if user_id != comment.author_id and (post is None or user_id != post.author_id):
        raise PermissionError("not allowed")
    del store.comments[comment_id]

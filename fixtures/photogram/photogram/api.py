"""A tiny JSON-style request router over the services (no web framework)."""
from . import accounts, feed, posts, social
from .text import format_count


def handle(store, method, path, user_id=None, body=None):
    """Returns (status_code, payload). user_id None means not logged in."""
    body = body or {}
    parts = [p for p in path.strip("/").split("/") if p]
    try:
        if not parts:
            return 404, {"error": "not found"}
        if user_id is None and not (method == "GET" and parts[0] == "users"):
            return 401, {"error": "login required"}
        if method == "GET" and parts == ["feed"]:
            page = int(body.get("page", 1))
            return 200, {"posts": [p.id for p in feed.home_feed(store, user_id, page)],
                         "more": feed.has_more(store, user_id, page)}
        if method == "POST" and parts == ["posts"]:
            post = posts.create_post(store, user_id, body.get("caption", ""), body.get("image", ""))
            return 201, {"id": post.id}
        if len(parts) == 3 and parts[0] == "posts" and parts[2] == "like":
            post_id = int(parts[1])
            if method == "POST":
                posts.like(store, user_id, post_id)
            elif method == "DELETE":
                posts.unlike(store, user_id, post_id)
            else:
                return 405, {"error": "method not allowed"}
            return 200, {"likes": posts.like_count(store, post_id), "label": format_count(posts.like_count(store, post_id))}
        if method == "DELETE" and len(parts) == 2 and parts[0] == "posts":
            posts.delete_post(store, user_id, int(parts[1]))
            return 204, {}
        if method == "GET" and len(parts) == 2 and parts[0] == "users":
            user = accounts.find_user(store, parts[1])
            if user is None:
                return 404, {"error": "no such user"}
            return 200, {"id": user.id, "username": user.username, "followers": len(social.followers(store, user.id)),
                         "following": len(social.following(store, user.id)), "private": user.private}
        if method == "POST" and len(parts) == 3 and parts[0] == "users" and parts[2] == "follow":
            target = accounts.find_user(store, parts[1])
            if target is None:
                return 404, {"error": "no such user"}
            return 200, {"status": social.follow(store, user_id, target.id)}
        return 404, {"error": "not found"}
    except KeyError as exc:
        return 404, {"error": str(exc)}
    except PermissionError as exc:
        return 403, {"error": str(exc)}
    except ValueError as exc:
        return 400, {"error": str(exc)}

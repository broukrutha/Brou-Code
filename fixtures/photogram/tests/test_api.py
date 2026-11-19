from photogram.api import handle
from photogram.posts import create_post


def test_login_required(store, people):
    """Most endpoints need a logged-in user; public profile lookups do not."""
    assert handle(store, "GET", "/feed")[0] == 401
    assert handle(store, "GET", "/users/ana")[0] == 200


def test_create_and_like_flow(store, people):
    """Creating a post returns 201 and its id; liking returns the count and a formatted label."""
    status, body = handle(store, "POST", "/posts", people["ana"].id, {"caption": "hi"})
    assert status == 201
    status, body = handle(store, "POST", f"/posts/{body['id']}/like", people["ben"].id)
    assert status == 200 and body == {"likes": 1, "label": "1"}


def test_unlike_and_bad_method(store, people):
    """DELETE on a like removes it; other methods on the like endpoint are 405."""
    p = create_post(store, people["ana"].id, "x")
    handle(store, "POST", f"/posts/{p.id}/like", people["ben"].id)
    assert handle(store, "DELETE", f"/posts/{p.id}/like", people["ben"].id)[1]["likes"] == 0
    assert handle(store, "PUT", f"/posts/{p.id}/like", people["ben"].id)[0] == 405


def test_delete_post_status_codes(store, people):
    """Deleting someone else's post is 403, a missing post 404, your own 204."""
    p = create_post(store, people["ana"].id, "x")
    assert handle(store, "DELETE", f"/posts/{p.id}", people["ben"].id)[0] == 403
    assert handle(store, "DELETE", "/posts/999", people["ana"].id)[0] == 404
    assert handle(store, "DELETE", f"/posts/{p.id}", people["ana"].id)[0] == 204


def test_profile_counts(store, people):
    """A profile shows follower and following counts and whether it is private."""
    handle(store, "POST", "/users/ben/follow", people["ana"].id)
    handle(store, "POST", "/users/ben/follow", people["cai"].id)
    status, body = handle(store, "GET", "/users/BEN")
    assert status == 200 and body["followers"] == 2 and body["following"] == 0 and body["private"] is False


def test_follow_private_via_api(store, people):
    """Following a private account through the API reports 'requested'."""
    assert handle(store, "POST", "/users/dee/follow", people["ana"].id)[1] == {"status": "requested"}


def test_unknown_routes(store, people):
    """Unknown users and routes are 404; a caption over the limit is 400."""
    assert handle(store, "GET", "/users/nobody")[0] == 404
    assert handle(store, "GET", "/nope", people["ana"].id)[0] == 404
    assert handle(store, "GET", "/", people["ana"].id)[0] == 404
    assert handle(store, "POST", "/posts", people["ana"].id, {"caption": "x" * 3000})[0] == 400


def test_feed_endpoint_pages(store, people):
    """The feed endpoint returns post ids and whether more pages exist."""
    for i in range(12):
        create_post(store, people["ana"].id, str(i))
    status, body = handle(store, "GET", "/feed", people["ana"].id)
    assert status == 200 and len(body["posts"]) == 10 and body["more"] is True
    assert handle(store, "GET", "/feed", people["ana"].id, {"page": 2})[1]["more"] is False

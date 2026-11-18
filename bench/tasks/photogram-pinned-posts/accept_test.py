import os, sys
sys.path.insert(0, os.environ["BROUCODE_REPO"])
REPO = os.environ["BROUCODE_REPO"]

import pytest
from photogram.models import Store
from photogram.accounts import register
from photogram.posts import create_post, pin_post, unpin_post, profile_posts, archive

def setup():
    s = Store(); a, b = register(s, "ana").id, register(s, "ben").id
    return s, a, b, [create_post(s, a, str(i)) for i in range(5)]

def test_pinned_first_then_newest():
    s, a, b, p = setup()
    pin_post(s, a, p[1].id); pin_post(s, a, p[3].id)
    assert [x.id for x in profile_posts(s, b, a)] == [p[3].id, p[1].id, p[4].id, p[2].id, p[0].id]

def test_limits_and_permissions():
    s, a, b, p = setup()
    for i in range(3):
        pin_post(s, a, p[i].id)
    pin_post(s, a, p[0].id)
    with pytest.raises(ValueError):
        pin_post(s, a, p[3].id)
    with pytest.raises(PermissionError):
        pin_post(s, b, p[4].id)

def test_unpin_and_archived():
    s, a, b, p = setup()
    pin_post(s, a, p[0].id); unpin_post(s, a, p[0].id); archive(s, a, p[4].id)
    assert [x.id for x in profile_posts(s, b, a)] == [p[3].id, p[2].id, p[1].id, p[0].id]

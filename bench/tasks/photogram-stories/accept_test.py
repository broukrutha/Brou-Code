import os, sys
sys.path.insert(0, os.environ["BROUCODE_REPO"])
REPO = os.environ["BROUCODE_REPO"]

import pytest
from photogram.models import Store
from photogram.accounts import register, block
from photogram.social import follow
from photogram.stories import post_story, active_stories

def setup():
    s = Store(); a, b, c = (register(s, n).id for n in ("ana", "ben", "cai")); return s, a, b, c

def test_followed_and_own_newest_first():
    s, a, b, c = setup(); follow(s, a, b)
    s1 = post_story(s, b, "b story"); s2 = post_story(s, a, "mine"); post_story(s, c, "not followed")
    assert [x.id for x in active_stories(s, a)] == [s2.id, s1.id]

def test_expiry():
    s, a, b, c = setup(); follow(s, a, b); st = post_story(s, b, "x")
    s.clock = st.created_at + 86399
    assert [x.id for x in active_stories(s, a)] == [st.id]
    s.clock = st.created_at + 86400
    assert active_stories(s, a) == []

def test_blank_rejected_and_blocked_hidden():
    s, a, b, c = setup(); follow(s, a, b)
    with pytest.raises(ValueError):
        post_story(s, a, "   ")
    post_story(s, b, "x"); block(s, b, a)
    assert active_stories(s, a) == []

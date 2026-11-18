import os, sys
sys.path.insert(0, os.environ["BROUCODE_REPO"])
REPO = os.environ["BROUCODE_REPO"]

import pytest
from tunebox.queue import PlayQueue

def test_remove_upcoming():
    q = PlayQueue([1, 2, 3, 2]); q.remove(2)
    assert q.order == [1, 3, 2] and q.current == 1
    q.unshuffle(); assert q.order == [1, 3, 2]

def test_remove_current_moves_on():
    q = PlayQueue([1, 2, 3]); q.next(); q.remove(2)
    assert q.current == 3 and q.order == [1, 3]
    q.remove(3); assert q.current == 1 and q.order == [1]

def test_errors():
    q = PlayQueue([1, 2]);
    with pytest.raises(KeyError):
        q.remove(9)
    q.remove(2)
    with pytest.raises(ValueError):
        q.remove(1)

import pytest


def test_create_requires_name(pls):
    """A playlist needs a non-blank name."""
    with pytest.raises(ValueError):
        pls.create("u", "   ")
    assert pls.create("u", " Mix ").name == "Mix"


def test_add_skips_duplicates(pls):
    """Adding a track twice is skipped unless duplicates are allowed."""
    pl = pls.create("u", "Mix")
    assert pls.add("u", pl.id, 1) is True
    assert pls.add("u", pl.id, 1) is False
    assert pls.add("u", pl.id, 1, allow_duplicates=True) is True
    assert pl.track_ids == [1, 1]


def test_add_unknown_track(pls):
    """Adding a track that is not in the library raises KeyError."""
    pl = pls.create("u", "Mix")
    with pytest.raises(KeyError):
        pls.add("u", pl.id, 99)


def test_only_owner_or_collaborator_edits(pls):
    """Only the owner and collaborators can edit; only the owner can add collaborators."""
    pl = pls.create("u", "Mix")
    with pytest.raises(PermissionError):
        pls.add("v", pl.id, 1)
    with pytest.raises(PermissionError):
        pls.add_collaborator("v", pl.id, "w")
    pls.add_collaborator("u", pl.id, "v")
    assert pls.add("v", pl.id, 1)


def test_remove_first_occurrence(pls):
    """Removing a track removes only its first occurrence; a missing track raises KeyError."""
    pl = pls.create("u", "Mix")
    for t in (1, 2, 1):
        pls.add("u", pl.id, t, allow_duplicates=True)
    pls.remove("u", pl.id, 1)
    assert pl.track_ids == [2, 1]
    with pytest.raises(KeyError):
        pls.remove("u", pl.id, 5)


def test_move(pls):
    """Moving a track puts it at the target position; out-of-range positions raise IndexError."""
    pl = pls.create("u", "Mix")
    for t in (1, 2, 3, 4):
        pls.add("u", pl.id, t)
    pls.move("u", pl.id, 0, 3)
    assert pl.track_ids == [2, 3, 4, 1]
    pls.move("u", pl.id, 3, 0)
    assert pl.track_ids == [1, 2, 3, 4]
    with pytest.raises(IndexError):
        pls.move("u", pl.id, 4, 0)
    with pytest.raises(IndexError):
        pls.move("u", pl.id, 0, -1)


def test_total_ms(pls):
    """A playlist's total is the sum of its track durations."""
    pl = pls.create("u", "Mix")
    pls.add("u", pl.id, 1)
    pls.add("u", pl.id, 3)
    assert pls.total_ms(pl.id) == 380_000


def test_dedupe(pls):
    """Dedupe keeps the first occurrence of each track and reports how many it removed."""
    pl = pls.create("u", "Mix")
    for t in (1, 2, 1, 3, 2):
        pls.add("u", pl.id, t, allow_duplicates=True)
    assert pls.dedupe("u", pl.id) == 2
    assert pl.track_ids == [1, 2, 3]


def test_clean_version(pls):
    """The clean version drops explicit tracks and belongs to the copier; private playlists cannot be copied by others."""
    pl = pls.create("u", "Loud")
    for t in (3, 4, 5):
        pls.add("u", pl.id, t)
    copy = pls.clean_version("v", pl.id)
    assert copy.track_ids == [3, 5] and copy.owner == "v" and copy.name == "Loud (clean)"
    secret = pls.create("u", "Secret", public=False)
    with pytest.raises(PermissionError):
        pls.clean_version("v", secret.id)


def test_visible_to(pls):
    """Users see public playlists, their own private ones and ones they collaborate on, sorted by name."""
    a = pls.create("u", "b-side")
    pls.create("u", "Zzz", public=False)
    c = pls.create("w", "Alpha", public=False)
    pls.add_collaborator("w", c.id, "v")
    assert [p.name for p in pls.visible_to("v")] == ["Alpha", "b-side"]
    assert [p.name for p in pls.visible_to("u")] == ["b-side", "Zzz"]

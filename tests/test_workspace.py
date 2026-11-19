import os

import pytest

from broucode.workspace import PatchError, PathError, StalePatchError, Workspace, sha256_bytes


def test_rejects_paths_outside_workspace(shop, tmp_path):
    ws = Workspace(shop)
    for bad in ["../x", "/etc/passwd", "C:\\Windows\\win.ini", "~/.ssh/id_rsa", "shop/../../x", ".git/config", ""]:
        with pytest.raises(PathError):
            ws.resolve(bad)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_symlink_escape_rejected_and_hidden(shop, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOKEN=abc")
    os.symlink(secret, shop / "link.txt")
    ws = Workspace(shop)
    with pytest.raises(PathError):
        ws.read_lines("link.txt")
    assert "link.txt" not in ws.list_files()
    assert not any("TOKEN" in h for h in ws.search("TOKEN"))


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_no_write_through_internal_symlink(shop):
    os.symlink(shop / "shop" / "pricing.py", shop / "alias.py")
    ws = Workspace(shop)
    with pytest.raises(PathError):
        ws.build_patch("p1", "alias.py", [{"old": "DEFAULT_PROMO_PERCENT = 10", "new": "X = 1"}])


def test_patch_validation_errors(shop):
    ws = Workspace(shop)
    with pytest.raises(PatchError, match="not found"):
        ws.build_patch("p1", "shop/pricing.py", [{"old": "nonexistent text", "new": "x"}])
    with pytest.raises(PatchError, match="occurs"):
        ws.build_patch("p1", "shop/pricing.py", [{"old": "return", "new": "return"}])
    with pytest.raises(PatchError, match="SyntaxError"):
        ws.build_patch("p1", "shop/pricing.py", [{"old": "DEFAULT_PROMO_PERCENT = 10", "new": "DEFAULT_PROMO_PERCENT = ("}])
    with pytest.raises(PatchError, match="no change"):
        ws.build_patch("p1", "shop/pricing.py", [{"old": "DEFAULT_PROMO_PERCENT = 10", "new": "DEFAULT_PROMO_PERCENT = 10"}])


def test_stale_patch_not_applied(shop):
    ws = Workspace(shop)
    p = ws.build_patch("p1", "shop/pricing.py", [{"old": "DEFAULT_PROMO_PERCENT = 10", "new": "DEFAULT_PROMO_PERCENT = 15"}])
    f = shop / "shop" / "pricing.py"
    f.write_text(f.read_text() + "\n# user edit\n")
    with pytest.raises(StalePatchError):
        ws.apply_patch(p)
    assert "# user edit" in f.read_text() and "= 10" in f.read_text()


def test_apply_is_idempotent(shop):
    ws = Workspace(shop)
    p = ws.build_patch("p1", "shop/pricing.py", [{"old": "DEFAULT_PROMO_PERCENT = 10\n", "new": "DEFAULT_PROMO_PERCENT = 10\nEXTRA = 1\n"}])
    assert ws.apply_patch(p) == "applied"
    assert ws.apply_patch(p) == "already_applied"
    assert (shop / "shop" / "pricing.py").read_text().count("EXTRA = 1") == 1


def test_crlf_files_keep_windows_line_endings(shop):
    f = shop / "shop" / "pricing.py"
    f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    ws = Workspace(shop)
    p = ws.build_patch("p1", "shop/pricing.py",
                       [{"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}])
    ws.apply_patch(p)
    data = f.read_bytes()
    assert b"if percent is None:\r\n        percent = DEFAULT_PROMO_PERCENT\r\n" in data
    assert b"\n" not in data.replace(b"\r\n", b"")
    assert sha256_bytes(data) == p.new_sha


def test_create_file(shop):
    ws = Workspace(shop)
    p = ws.build_patch("p1", "tests/test_new.py", [{"old": "", "new": "def test_x():\n    assert True\n"}], create=True)
    ws.apply_patch(p)
    assert (shop / "tests" / "test_new.py").read_text().startswith("def test_x")
    with pytest.raises(PatchError, match="already exists"):
        ws.build_patch("p2", "tests/test_new.py", [{"old": "", "new": "x = 1\n"}], create=True)


def test_search_and_read_ranges(shop):
    ws = Workspace(shop)
    hits = ws.search(r"def discounted_price")
    assert hits and hits[0].startswith("shop/pricing.py:")
    r = ws.read_lines("shop/pricing.py", 6, 8)
    assert r.start == 6 and r.end == 8 and "def discounted_price" in r.text


def test_lenient_match_tolerates_collapsed_blank_lines(tmp_path):
    from broucode.workspace import lenient_replace
    src = 'import re\n\n\ndef a():\n    """A."""\n    return 1\n\n\ndef b():\n    return 2\n'
    old = 'import re\n\ndef a():\n    """A."""\n    return 1\n\ndef b():\n    return 2'
    new = old + '\n\ndef c(x):\n    """C."""\n    return x\n'
    out = lenient_replace(src, old, new)
    assert out.startswith('import re\n\n\ndef a():') and "\n\n\ndef b():" in out      # file layout kept
    assert out.rstrip().endswith('def c(x):\n    """C."""\n    return x')
    compile(out, "x", "exec")
    # change in the middle keeps surrounding blank lines
    out2 = lenient_replace(src, "def a():\n    return 1", "def a():\n    return 42")
    assert out2 is None  # docstring line missing from old: non-blank lines must match exactly
    out3 = lenient_replace(src, 'def a():\n    """A."""\n    return 1\ndef b():', 'def a():\n    """A."""\n    return 42\ndef b():')
    assert out3 == src.replace("return 1", "return 42")
    assert lenient_replace(src + src, "def b():\n    return 2", "x") is None  # ambiguous


def test_copied_line_number_prefixes_are_stripped(shop):
    ws = Workspace(shop)
    p = ws.build_patch("p1", "shop/pricing.py", [{"old": " 6| def discounted_price(price, percent=None):",
                                                  "new": " 6| def discounted_price(price, percent=None):  # noqa"}])
    assert "+def discounted_price(price, percent=None):  # noqa" in p.diff


def test_line_range_edits_replace_insert_and_refuse_bad_ranges(shop):
    ws = Workspace(shop)
    fix = "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"
    p = ws.build_patch("p1", "shop/pricing.py", [{"start_line": 11, "end_line": 11, "new": fix},
                                                 {"start_line": 3, "end_line": 2, "new": "# promo"}])   # insert before line 3
    text = p.new_bytes.decode()
    assert "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n    if not 0" in text
    assert text.splitlines()[2] == "# promo" and "percent or DEFAULT" not in text
    end = ws.build_patch("p2", "shop/pricing.py", [{"start_line": 20, "end_line": 19, "new": "X = 1"}]).new_bytes.decode()
    assert end.endswith("round(amount * rate, 2)\nX = 1\n")                                            # append at the end
    for bad in ([{"start_line": 0, "end_line": 1, "new": "x"}], [{"start_line": 19, "end_line": 25, "new": "x"}],
                [{"start_line": 11, "end_line": 12, "new": "a"}, {"start_line": 12, "end_line": 13, "new": "b"}]):
        with pytest.raises(PatchError):
            ws.build_patch("p3", "shop/pricing.py", bad)


def test_line_edits_at_the_end_of_a_file_without_final_newline():
    from broucode.workspace import _apply_line_edits
    assert _apply_line_edits("a\nb", [{"start_line": 3, "end_line": 2, "new": "c"}], "\n", "x") == "a\nb\nc"
    assert _apply_line_edits("a\nb", [{"start_line": 2, "end_line": 2, "new": "c"}], "\n", "x") == "a\nc"
    assert _apply_line_edits("a\r\nb", [{"start_line": 3, "end_line": 2, "new": "c\nd"}], "\r\n", "x") == "a\r\nb\r\nc\r\nd"


def test_not_found_hint_names_the_concrete_mistake(shop):
    ws = Workspace(shop)
    remembered = ("    def test_explicit_discount():\n        assert discounted_price(200, 25) == 150\n\n"
                  "    def test_no_discount():\n        assert discounted_price(100) == 90\n")
    with pytest.raises(PatchError) as exc:
        ws.build_patch("p1", "tests/test_pricing.py", [{"old": remembered, "new": remembered + "x = 1\n"}])
    msg = str(exc.value)
    assert "Closest line is 4: 'def test_explicit_discount():'" in msg
    assert "indented 4 spaces; that line has 0" in msg and "not in the file at all: 'def test_no_discount():'" in msg
    assert "quote only 1-3 lines" in msg


def test_search_spreads_hits_across_files(shop):
    (shop / "aaa_noise.py").write_text("".join(f"discount_{i} = {i}\n" for i in range(100)))   # sorts first, matches a lot
    hits = Workspace(shop).search("discount", max_results=20)
    files = {h.split(":")[0] for h in hits}
    assert len(hits) == 20 and "shop/pricing.py" in files and "shop/cart.py" in files and len(files) >= 4


def test_reindent_repairs_a_uniformly_misindented_quote(shop):
    from broucode.workspace import reindent_replace
    content = "def f(x):\n    if x:\n        return 1\n    return 2\n"
    fixed = reindent_replace(content, "        if x:\n            return 1\n", "        if x is not None:\n            return 1\n")
    assert fixed == "def f(x):\n    if x is not None:\n        return 1\n    return 2\n"           # shifted back by 4, structure kept
    assert reindent_replace("a:\n  x = 1\nb:\n  x = 1\n", "x = 1\n", "x = 2\n") is None          # ambiguous: refuse
    ws = Workspace(shop)
    p = ws.build_patch("p1", "shop/pricing.py", [{"old": "        percent = percent or DEFAULT_PROMO_PERCENT\n",
                                                  "new": "        if percent is None:\n            percent = DEFAULT_PROMO_PERCENT\n"}])
    assert "\n    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n" in p.new_bytes.decode()


def test_empty_old_appends_to_an_existing_file(shop):
    ws = Workspace(shop)
    p = ws.build_patch("p1", "tests/test_pricing.py", [{"old": "", "new": "\n\ndef test_zero():\n    assert discounted_price(100, 0) == 100"}])
    text = p.new_bytes.decode()
    assert text.endswith("assert compute_tax(100, 0.2) == 20\n\n\ndef test_zero():\n    assert discounted_price(100, 0) == 100\n")
    with pytest.raises(PatchError, match="empty SEARCH"):
        ws.build_patch("p2", "tests/test_pricing.py", [{"old": "", "new": "x = 1\n"}], create=True)

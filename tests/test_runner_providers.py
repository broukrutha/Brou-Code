import json
import os
import sys

import pytest

from codeagent.config import DEFAULTS, resolve_profile
from codeagent.providers import ProviderError, parse_tool_text, provider_from_profile
from codeagent.runner import Runner, excerpt_structured
from codeagent.tools import ToolValidationError, validate_call
from codeagent.workspace import PathError, Workspace


def test_runner_rejects_injection_and_outside_targets(shop):
    r = Runner(Workspace(shop), ["python", "-m", "pytest", "{target}"])
    for bad in ["tests; rm -rf /", "-k x", "../../etc", "tests/$(id).py", "nope_test.py"]:
        with pytest.raises(PathError):
            r.validate_target(bad)
    assert r.validate_target("tests/test_pricing.py::test_tax") == "tests/test_pricing.py::test_tax"


def test_runner_timeout_and_bounded_output(shop):
    (shop / "tests" / "test_slow.py").write_text(
        "import time\n\ndef test_slow():\n    print('x' * 200000)\n    time.sleep(30)\n")
    r = Runner(Workspace(shop), [sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", "{target}"],
               timeout_s=3, max_output_bytes=4000)
    res = r.run("tests/test_slow.py")
    assert res.timed_out and not res.passed and res.duration_s < 15
    assert len(res.output) < 6000


def test_runner_scrubs_secrets(shop, monkeypatch):
    monkeypatch.setenv("MY_API_KEY", "sekrit")
    (shop / "tests" / "test_env.py").write_text("import os\n\ndef test_env():\n    assert 'MY_API_KEY' not in os.environ\n")
    res = Runner(Workspace(shop), [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "{target}"]).run("tests/test_env.py")
    assert res.passed, res.output


def test_container_command_is_isolated(shop):
    r = Runner(Workspace(shop), ["python", "-m", "pytest", "-q", "{target}"], mode="podman", image="img:1")
    cmd = r.build_command("tests")
    assert cmd[:3] == ["podman", "run", "--rm"] and "--network=none" in cmd
    mount = cmd[cmd.index("-v") + 1]
    assert mount.startswith(str(shop)) and ":/work:ro" in mount
    assert cmd[cmd.index("img:1") + 1:] == ["python", "-m", "pytest", "-q", "tests"]


def test_structured_excerpt_keeps_assertion_and_frames():
    out = """============================= test session starts ==============================
collected 3 items

tests/test_pricing.py .F.                                                [100%]

=================================== FAILURES ===================================
_______________ test_default_promo_applies_when_percent_omitted ________________

    def test_default_promo_applies_when_percent_omitted():
>       assert discounted_price(100) == 90
E       assert 100 == 90
E        +  where 100 = discounted_price(100)

tests/test_pricing.py:9: AssertionError
=========================== short test summary info ============================
FAILED tests/test_pricing.py::test_default_promo_applies_when_percent_omitted - assert 100 == 90
========================= 1 failed, 2 passed in 0.03s ==========================
""" + "noise line\n" * 500
    ex = excerpt_structured(out)
    assert "assert 100 == 90" in ex and "tests/test_pricing.py:9" in ex and "FAILED tests/test_pricing.py" in ex
    assert "noise" not in ex and len(ex) < 800


def test_parse_tool_text_variants():
    assert parse_tool_text('{"tool": "read_file", "args": {"path": "a.py"}}').name == "read_file"
    assert parse_tool_text('<think>hmm</think>```json\n{"tool":"show_diff","args":{}}\n```').name == "show_diff"
    tc = parse_tool_text('<tool_call>\n{"name": "run_tests", "arguments": "{\\"target\\": \\"t\\"}"}\n</tool_call>')
    assert tc.name == "run_tests" and tc.args == {"target": "t"}
    assert parse_tool_text('{"tool": "x", "args": {"s": "brace } in string"}}').args == {"s": "brace } in string"}
    with pytest.raises(ValueError):
        parse_tool_text("no json here")


def test_schema_validation_and_coercion():
    assert validate_call("read_file", {"path": "a", "start_line": "3", "bogus": 1}) == {"path": "a", "start_line": 3}
    with pytest.raises(ToolValidationError):
        validate_call("propose_patch", {"path": "a", "edits": [{"old": "x"}]})
    with pytest.raises(ToolValidationError):
        validate_call("rm_rf", {})


def test_remote_profile_requires_explicit_opt_in(monkeypatch):
    cfg = json.loads(json.dumps(DEFAULTS))
    prof = resolve_profile(cfg, "remote")
    monkeypatch.setenv("CODEAGENT_REMOTE_BASE_URL", "https://gpu.example.com/v1")
    with pytest.raises(ProviderError, match="--allow-remote"):
        provider_from_profile(prof)
    p = provider_from_profile(prof, allow_remote=True)
    assert not p.is_local and p.native_tools


def test_local_profile_does_not_fall_back(monkeypatch):
    prof = resolve_profile(json.loads(json.dumps(DEFAULTS)), "local")
    prof["base_url"] = "http://127.0.0.1:9/v1"  # nothing listens here
    p = provider_from_profile(prof)
    assert p.is_local
    with pytest.raises(ProviderError, match="cannot reach"):
        p.complete([{"role": "user", "content": "hi"}])


def test_java_target_class_mapping(shop):
    (shop / "src" / "test" / "java" / "com" / "acme").mkdir(parents=True)
    (shop / "src" / "test" / "java" / "com" / "acme" / "FooTest.java").write_text("class FooTest {}")
    r = Runner(Workspace(shop), ["mvn", "-q", "test", "-Dtest={target_class}"])
    assert r.build_command("src/test/java/com/acme/FooTest.java::adds")[-1] == "-Dtest=com.acme.FooTest#adds"
    assert r.build_command("") == ["mvn", "-q", "test"]


def test_search_replace_blocks_need_no_json_escaping():
    text = ('{"tool": "propose_patch", "args": {"path": "a.py"}}\n'
            '<<<<<<< SEARCH\ndef f():\n    """Doc "quoted"."""\n    return 1\n=======\ndef f():\n    """Doc "quoted"."""\n    return 2\n>>>>>>> REPLACE\n')
    tc = parse_tool_text(text)
    assert tc.name == "propose_patch" and tc.args["path"] == "a.py"
    assert tc.args["edits"] == [{"old": 'def f():\n    """Doc "quoted"."""\n    return 1\n',
                                 "new": 'def f():\n    """Doc "quoted"."""\n    return 2\n'}]
    create = parse_tool_text('{"tool": "propose_patch", "args": {"path": "t.py", "create": true}}\n<<<<<<< SEARCH\n=======\nx = 1\n>>>>>>> REPLACE')
    assert create.args["edits"] == [{"old": "", "new": "x = 1\n"}] and create.args["create"] is True
    with pytest.raises(ValueError):
        parse_tool_text('{"tool": "propose_patch", "args": {"path": "a.py"}}\n<<<<<<< SEARCH\nx\n>>>>>>> REPLACE')


def test_repairs_unescaped_python_triple_quotes():
    raw = ('{"tool": "propose_patch", "args": {"path": "t.py", "edits": [{"SEARCH": "def f():\\n    """Doc."""\\n    return 1",'
           ' "REPLACE": "def f():\\n    """Doc."""\\n    return 2"}]}}')
    tc = parse_tool_text(raw)
    args = validate_call(tc.name, tc.args)
    assert args["edits"] == [{"old": 'def f():\n    """Doc."""\n    return 1', "new": 'def f():\n    """Doc."""\n    return 2'}]

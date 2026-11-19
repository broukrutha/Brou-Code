"""Build a shareable summary without exporting prompts, file contents or test logs."""
import hashlib


def receipt(state):
    trace = state["trace"]
    checks = state["tests"]
    changes = state["applied"]
    final = {}
    for edit in changes:
        final[edit["path"]] = hashlib.sha256(edit["after"].encode()).hexdigest()
    usage = [e.get("usage", {}) for e in trace if e["event"] == "model"]
    token_count = None
    if len(usage) == state["calls"] and usage and all(isinstance(u, dict) and
            isinstance(u.get("prompt_tokens"), int) and isinstance(u.get("completion_tokens"), int) for u in usage):
        token_count = sum(u["prompt_tokens"] + u["completion_tokens"] for u in usage)
    origin = state.get("trial_source", state)
    return dict(format_version=1, base_commit=origin["base"], branch=origin.get("branch"),
                patch_exported=state.get("patch_exported"), patch_sha256=state.get("patch_sha256"),
                profile=state["profile"], model=state["model"], phase=state["phase"],
                passed=state.get("passed", False), operator_suite_sha256=(state.get("acceptance") or {}).get("sha256"),
                file_hashes=final, approvals=sum(e["event"]=="approved" for e in trace),
                model_calls=state["calls"], tokens=token_count,
                checks=[dict(scope=t.get("scope","repository"), exit=t["exit"], seconds=t["seconds"]) for t in checks])

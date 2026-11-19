"""Typed tool schemas (JSON Schema subset) shared by every inference adapter, plus a validator.

The same schemas are sent as native OpenAI-style `tools` or rendered into the prompt for
JSON-mode models. The controller validates every call before executing it.
"""
from __future__ import annotations

TOOL_SCHEMAS: dict[str, dict] = {
    "list_files": {
        "description": "List repository files (git-tracked and untracked, ignoring build dirs). Optional glob like '*.py' or 'src/*'.",
        "parameters": {"type": "object", "properties": {"glob": {"type": "string"}}, "required": []},
    },
    "search_text": {
        "description": "Regex search over repository text files. Returns 'path:line: text' hits.",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string"}, "glob": {"type": "string"},
            "max_results": {"type": "integer"}}, "required": ["pattern"]},
    },
    "read_file": {
        "description": "Read a line range of a file (1-based, inclusive). Output lines are prefixed with 'N| ' which is NOT part of the file.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}},
            "required": ["path"]},
    },
    "propose_patch": {
        "description": ("Propose an edit to ONE file as exact search/replace pairs. Each 'old' must appear exactly once "
                        "in the current file (copy it without line-number prefixes). Instead of 'old' an edit may give "
                        "start_line and end_line (from your latest read_file of this file) to replace those lines with 'new'; "
                        "end_line = start_line - 1 inserts before start_line. An empty 'old' appends 'new' to the end of the file. For a new file set create=true "
                        "and give one edit with old=\"\" and new=<full content>. The user reviews the diff before it is applied."),
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "edits": {"type": "array", "items": {"type": "object", "properties": {
                "old": {"type": "string"}, "new": {"type": "string"},
                "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, "required": ["new"]}},
            "create": {"type": "boolean"}}, "required": ["path", "edits"]},
    },
    "show_diff": {
        "description": "Show the unified diff of all changes made in this session so far.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    "run_tests": {
        "description": "Run the project's configured test command. Optional target: a test file or pytest node id (path::test_name). Empty target runs the whole suite.",
        "parameters": {"type": "object", "properties": {"target": {"type": "string"}}, "required": []},
    },
    "use_skill": {
        "description": "Load an expert playbook (skill) by name and follow its instructions. Use it when a listed skill matches the task.",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    "run_command": {
        "description": ("Run one command in the repository folder without a shell (no pipes or redirection), e.g. "
                        "`git status`, `python -m pylint pkg`, `mvn -q compile`. The user approves each command unless it is "
                        "allow-listed. Use run_tests for tests."),
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
    },
    "mcp_call": {
        "description": "Call a tool on a configured MCP server (listed below with its arguments). The user approves each call unless it is allow-listed.",
        "parameters": {"type": "object", "properties": {"server": {"type": "string"}, "tool": {"type": "string"},
                                                        "arguments": {"type": "object"}}, "required": ["server", "tool"]},
    },
    "web_search": {
        "description": "Search the web. Returns numbered results [n] with title, URL and snippet; cite them as [n].",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    "web_fetch": {
        "description": "Open a web page (a URL from web_search results or from the user) and read it as text. Cite it as [n].",
        "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
    },
    "finish": {
        "description": "Declare the task complete. The controller re-runs the full test suite; finishing only succeeds if it passes.",
        "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]},
    },
}

_PY_TYPES = {"string": str, "integer": int, "boolean": bool, "object": dict, "array": list}


class ToolValidationError(ValueError):
    pass


def _check(value, schema: dict, where: str) -> None:
    t = schema.get("type")
    if t:
        py = _PY_TYPES[t]
        ok = isinstance(value, py) and not (t == "integer" and isinstance(value, bool))
        if not ok:
            raise ToolValidationError(f"{where} must be {t}, got {type(value).__name__}")
    if t == "object":
        for req in schema.get("required", []):
            if req not in value:
                raise ToolValidationError(f"{where} is missing required field '{req}'")
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                _check(v, props[k], f"{where}.{k}")
    if t == "array" and "items" in schema:
        for i, item in enumerate(value):
            _check(item, schema["items"], f"{where}[{i}]")


_EDIT_ALIASES = {"old": ("old", "search", "SEARCH", "old_text", "find", "before"),
                 "new": ("new", "replace", "REPLACE", "new_text", "replacement", "after")}


def coerce_args(name: str, args: dict) -> dict:
    """Small, safe coercions for common small-model slips (e.g. "12" for an integer)."""
    props = TOOL_SCHEMAS[name]["parameters"].get("properties", {})
    if name == "propose_patch" and isinstance(args.get("edits"), dict):
        args = {**args, "edits": [args["edits"]]}
    if name == "propose_patch" and isinstance(args.get("edits"), list):
        # blocks mode: a header with start_line/end_line applies to blocks whose SEARCH part is empty
        top = {k: args[k] for k in ("start_line", "end_line") if k in args}
        fixed = []
        for e in args["edits"]:
            if isinstance(e, dict):
                lines = {k: e.get(k, top.get(k)) for k in ("start_line", "end_line")}
                e = {k: next((e[a] for a in aliases if a in e), None) for k, aliases in _EDIT_ALIASES.items()}
                e = {k: v for k, v in e.items() if v is not None}
                if not e.get("old") and not args.get("create") and lines["start_line"] is not None:
                    e.pop("old", None)
                    for k, v in lines.items():
                        if v is not None:
                            e[k] = int(v) if isinstance(v, str) and v.strip().lstrip("-").isdigit() else v
            fixed.append(e)
        args = {**args, "edits": fixed}
    out = dict(args)
    for k, v in args.items():
        if k not in props:
            out.pop(k)  # drop unknown fields rather than failing
            continue
        t = props[k].get("type")
        if t == "integer" and isinstance(v, str) and v.strip().lstrip("-").isdigit():
            out[k] = int(v)
        elif t == "boolean" and isinstance(v, str) and v.lower() in ("true", "false"):
            out[k] = v.lower() == "true"
        elif t == "string" and v is None:
            out.pop(k)
    return out


def validate_call(name: str, args) -> dict:
    if name not in TOOL_SCHEMAS:
        raise ToolValidationError(f"unknown tool '{name}'. Valid tools: {', '.join(TOOL_SCHEMAS)}")
    if not isinstance(args, dict):
        raise ToolValidationError("arguments must be a JSON object")
    args = coerce_args(name, args)
    _check(args, TOOL_SCHEMAS[name]["parameters"], name)
    return args


def openai_tools() -> list[dict]:
    return [{"type": "function", "function": {"name": n, "description": s["description"], "parameters": s["parameters"]}}
            for n, s in TOOL_SCHEMAS.items()]


BLOCKS_PATCH_DOC = ("- propose_patch(path: string, create?: boolean) followed by SEARCH/REPLACE blocks: edit ONE file. "
                    "SEARCH must appear exactly once in the current file (copy it without line-number prefixes). "
                    "The user reviews the diff before it is applied.")


def prompt_tool_list(edit_format: str = "json", mcp: bool = False, web: bool = False) -> str:
    lines = []
    for n, s in TOOL_SCHEMAS.items():
        if (n == "mcp_call" and not mcp) or (n.startswith("web_") and not web):
            continue
        if n == "propose_patch" and edit_format == "blocks":
            lines.append(BLOCKS_PATCH_DOC)
            continue
        props = s["parameters"].get("properties", {})
        req = set(s["parameters"].get("required", []))
        sig = ", ".join(f"{k}{'' if k in req else '?'}: {v.get('type')}" for k, v in props.items())
        lines.append(f"- {n}({sig}): {s['description']}")
    return "\n".join(lines)

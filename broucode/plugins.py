"""Plugins and connectors.

A plugin is a folder in the Claude Code plugin layout, so existing plugins install as they are:
`.claude-plugin/plugin.json` (or `plugin.json`) with a name, `skills/<name>/SKILL.md`, `commands/<name>.md`, and MCP
servers in `.mcp.json` or the manifest's `mcpServers`. BrouCode uses the skills, the commands (as skills) and the
stdio MCP servers; hooks and agents in a plugin are not used.

A connector is an MCP server BrouCode can call (see mcp.py). Connectors come from installed plugins, from
`~/.broucode/connectors.json` (added with `broucode connector add` or the web app), and from `[mcp.servers]` in the
config file; on a name clash the config file wins. Everything here lives in your BrouCode home, never in a
repository: plugins and connectors run on your computer, so install only ones you trust.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .session import broucode_home
from .skills import Skill, parse_skill

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class PluginError(Exception):
    pass


def plugins_dir() -> Path:
    return broucode_home() / "plugins"


def _manifest(folder: Path) -> dict:
    for rel in (".claude-plugin/plugin.json", "plugin.json"):
        try:
            data = json.loads((folder / rel).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            continue
    return {}


def _check_name(name: str) -> str:
    if not NAME.match(name or ""):
        raise PluginError(f"{name!r} is not a valid name: use lowercase letters, digits and dashes")
    return name


def install(source: str) -> dict:
    """Install from a local folder or a git URL into ~/.broucode/plugins/<name>."""
    src, tmp = Path(source).expanduser(), None
    try:
        if not src.is_dir():
            if not re.match(r"^(https://|git@|ssh://)\S+$", source):
                raise PluginError("Give a plugin folder or a git URL (https://... or git@...).")
            tmp = tempfile.mkdtemp(prefix="broucode-plugin-")
            src = Path(tmp) / "plugin"
            r = subprocess.run(["git", "clone", "--depth", "1", "--", source, str(src)], capture_output=True, text=True, timeout=180)
            if r.returncode:
                raise PluginError(f"git clone failed: {(r.stderr or r.stdout).strip()[:300]}")
        meta = _manifest(src)
        name = _check_name(re.sub(r"[^a-z0-9-]+", "-", str(meta.get("name") or src.name).lower()).strip("-"))
        if not (meta or (src / "skills").is_dir() or (src / "commands").is_dir() or (src / ".mcp.json").is_file()):
            raise PluginError(f"{source} does not look like a plugin (no plugin.json, skills/, commands/ or .mcp.json)")
        dest = plugins_dir() / name
        if dest.exists():
            raise PluginError(f"{name} is already installed; remove it first to reinstall")
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git"))
        return describe(dest)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def remove(name: str) -> None:
    folder = plugins_dir() / _check_name(name)
    if not folder.is_dir():
        raise PluginError(f"no plugin named {name}")
    shutil.rmtree(folder)


def _skill_dirs(folder: Path) -> list[Path]:
    custom = _manifest(folder).get("skills")
    dirs = [folder / "skills"] + ([folder / custom] if isinstance(custom, str) else [])
    return [d for d in dict.fromkeys(d.resolve() for d in dirs) if d.is_dir() and d.is_relative_to(folder.resolve())]


def plugin_skills() -> dict[str, Skill]:
    """Skills and slash commands from every installed plugin."""
    out: dict[str, Skill] = {}
    for folder in installed_folders():
        src = f"plugin:{folder.name}"
        for d in _skill_dirs(folder):
            for md in sorted(d.glob("*/SKILL.md")):
                s = parse_skill(md, src)
                if s:
                    out[s.name] = s
        for md in sorted((folder / "commands").glob("*.md")):
            s = parse_skill(md, src)
            if s and NAME.match(md.stem.lower()):
                s.name = md.stem.lower()
                out[s.name] = s
    return out


def plugin_connectors() -> dict[str, dict]:
    """stdio MCP servers declared by installed plugins (${CLAUDE_PLUGIN_ROOT} is the plugin's folder)."""
    out: dict[str, dict] = {}
    for folder in installed_folders():
        servers = dict(_manifest(folder).get("mcpServers") or {})
        try:
            servers.update(json.loads((folder / ".mcp.json").read_text(encoding="utf-8")).get("mcpServers") or {})
        except (OSError, ValueError, AttributeError):
            pass
        for name, spec in servers.items():
            if not isinstance(spec, dict) or not spec.get("command"):
                continue  # shortcut: http/sse MCP servers are skipped, only stdio is supported
            fill = lambda v: str(v).replace("${CLAUDE_PLUGIN_ROOT}", str(folder))  # noqa: E731
            out[name] = {"command": [fill(spec["command"]), *map(fill, spec.get("args") or [])],
                         "env": {k: fill(v) for k, v in (spec.get("env") or {}).items()}, "source": f"plugin:{folder.name}"}
    return out


def installed_folders() -> list[Path]:
    root = plugins_dir()
    return sorted(p for p in root.iterdir() if p.is_dir() and NAME.match(p.name)) if root.is_dir() else []


def describe(folder: Path) -> dict:
    meta = _manifest(folder)
    skills = [md.parent.name for d in _skill_dirs(folder) for md in sorted(d.glob("*/SKILL.md"))]
    commands = [md.stem for md in sorted((folder / "commands").glob("*.md"))]
    conns = [n for n, s in plugin_connectors().items() if s["source"] == f"plugin:{folder.name}"]
    return {"name": folder.name, "version": str(meta.get("version", "")), "description": str(meta.get("description", ""))[:200],
            "skills": skills, "commands": commands, "connectors": conns}


def installed() -> list[dict]:
    return [describe(f) for f in installed_folders()]


# ---------------------------------------------------------------- connectors added by you
def _connectors_file() -> Path:
    return broucode_home() / "connectors.json"


def user_connectors() -> dict[str, dict]:
    try:
        data = json.loads(_connectors_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: {**v, "source": "you"} for k, v in data.items() if isinstance(v, dict) and v.get("command")}


def add_connector(name: str, command: list[str], allow_tools: list[str] | None = None) -> None:
    _check_name(name)
    if not command or not all(isinstance(a, str) and a for a in command):
        raise PluginError("a connector needs a command, e.g. npx -y @modelcontextprotocol/server-filesystem .")
    data = {k: {kk: vv for kk, vv in v.items() if kk != "source"} for k, v in user_connectors().items()}
    data[name] = {"command": command, "allow_tools": list(allow_tools or [])}
    path = _connectors_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def remove_connector(name: str) -> None:
    data = {k: {kk: vv for kk, vv in v.items() if kk != "source"} for k, v in user_connectors().items()}
    if data.pop(name, None) is None:
        raise PluginError(f"no connector named {name} that you added (plugin and config connectors are removed there)")
    _connectors_file().write_text(json.dumps(data, indent=2), encoding="utf-8")


def all_connectors(cfg: dict) -> dict[str, dict]:
    """Every connector BrouCode can start: plugins < yours < the config file."""
    config = {k: {**v, "source": "config"} for k, v in (cfg.get("mcp", {}).get("servers") or {}).items() if isinstance(v, dict)}
    return {**plugin_connectors(), **user_connectors(), **config}

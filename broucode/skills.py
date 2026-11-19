"""Skills and project instructions.

A skill is a folder with a SKILL.md: a small frontmatter block (name, description) and markdown
instructions. The model sees only names + descriptions until it loads one with `use_skill`
(progressive disclosure); a user can also invoke one directly as `/name ...`.

Search order (later wins on name clashes): built-in -> ~/.broucode/skills -> installed plugins -> repo .claude/skills
-> repo .broucode/skills. The SKILL.md format is the one Claude Code uses, so existing skills work.

Repository-provided skills and instruction files are written by the repository owner; they guide
the model but can never change what the controller permits (paths, approvals, commands, budgets).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .session import broucode_home

BUILTIN_DIR = Path(__file__).with_name("builtin_skills")
PROJECT_NOTE_FILES = ("BROUCODE.md", "AGENTS.md", "CLAUDE.md")
MAX_SKILL_CHARS = 6000
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


@dataclass
class Skill:
    name: str
    description: str
    body: str
    source: str        # builtin | user | project
    path: str

    def to_json(self) -> dict:
        return {"name": self.name, "description": self.description, "source": self.source}


def parse_skill(path: Path, source: str) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    meta: dict[str, str] = {}
    body = text
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith((" ", "\t", "#")):
                k, _, v = line.partition(":")
                meta[k.strip().lower()] = v.strip().strip('"').strip("'")
        body = m.group(2)
    name = (meta.get("name") or path.parent.name).strip().lower()
    if not _NAME.match(name):
        return None
    desc = meta.get("description") or next((l.strip() for l in body.splitlines() if l.strip() and not l.startswith("#")), "")
    return Skill(name, desc[:300], body.strip()[:MAX_SKILL_CHARS], source, str(path))


def load_skills(repo_root: str | Path | None = None) -> dict[str, Skill]:
    from .plugins import plugin_skills
    project = [(Path(repo_root) / ".claude" / "skills", "project"), (Path(repo_root) / ".broucode" / "skills", "project")] if repo_root else []
    skills: dict[str, Skill] = {}
    for root, source in [(BUILTIN_DIR, "builtin"), (broucode_home() / "skills", "user"), (None, "plugins"), *project]:
        if source == "plugins":
            skills.update(plugin_skills())
            continue
        if not root.is_dir():
            continue
        for skill_md in sorted(root.glob("*/SKILL.md")):
            s = parse_skill(skill_md, source)
            if s:
                skills[s.name] = s
    return skills


def skills_prompt(skills: dict[str, Skill], task: str = "", limit: int = 8) -> str:
    """The `limit` skills most relevant to the task get a description; the rest are listed by name only.

    Keeps the prompt small for local models while every skill stays discoverable.
    """
    if not skills:
        return ""
    words = {w for w in re.findall(r"[a-z]{4,}", task.lower())}
    def score(s: Skill) -> tuple:
        text = f"{s.name} {s.description}".lower()
        return (-sum(1 for w in words if w in text), s.source != "project", s.name)
    ranked = sorted(skills.values(), key=score)
    lines = [f"- {s.name}: {s.description[:160]}" for s in ranked[:limit]]
    rest = ", ".join(s.name for s in sorted(ranked[limit:], key=lambda s: s.name))
    return ("\nSkills (expert playbooks). When one matches the task, load it first with use_skill and follow it:\n"
            + "\n".join(lines) + (f"\nOther skills: {rest}" if rest else ""))


def load_project_notes(repo_root: str | Path, limit: int = 4000) -> str:
    """BROUCODE.md / AGENTS.md / CLAUDE.md at the repo root, concatenated and bounded."""
    parts, used = [], 0
    for name in PROJECT_NOTE_FILES:
        p = Path(repo_root) / name
        if not p.is_file() or p.is_symlink():
            continue
        try:
            text = p.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            continue
        room = limit - used
        if room <= 200:
            break
        chunk = text[:room]
        parts.append(f"[{name}]\n{chunk}")
        used += len(chunk)
    return "\n\n".join(parts)


def expand_invocation(text: str, skills: dict[str, Skill]) -> tuple[str, str | None]:
    """'/fix-bug the cart total is wrong' -> (skill instructions + request, 'fix-bug')."""
    m = re.match(r"^/([a-z0-9][a-z0-9-]*)\b\s*(.*)$", text.strip(), re.S)
    if not m or m.group(1) not in skills:
        return text, None
    s = skills[m.group(1)]
    request = m.group(2).strip() or "(no extra details given; apply the skill to this repository)"
    return (f"The user invoked the skill /{s.name}. Follow its instructions.\n<skill name=\"{s.name}\">\n{s.body}\n</skill>\n\n"
            f"User request: {request}"), s.name

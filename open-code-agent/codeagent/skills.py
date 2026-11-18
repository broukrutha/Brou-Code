"""Load a single task-matched skill from the packaged, trusted catalog."""
from functools import lru_cache
from importlib.resources import files
import json
import re


@lru_cache
def catalog():
    root = files("codeagent").joinpath("builtins")
    routing = json.loads(root.joinpath("routing.json").read_text(encoding="utf-8"))
    return {name: (set(words.split()), root.joinpath(name, "SKILL.md").read_text(encoding="utf-8").split("---", 2)[2].strip())
            for name, words in routing.items()}


def choose(task):
    skills = catalog()
    explicit = re.match(r"^/([\w-]+)(?:\s|$)", task.strip())
    if explicit and explicit[1] in skills:
        return explicit[1]
    words = set(re.findall(r"[a-z]+", task.lower()))
    ranked = sorted(skills, key=lambda name: -len(words & skills[name][0]))
    return ranked[0] if words & skills[ranked[0]][0] else None


def guidance(task):
    name = choose(task)
    return f"\nSelected skill /{name}\n{catalog()[name][1]}" if name else ""

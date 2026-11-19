"""A compact map of the repository's definitions, ranked by how much each file shares with the task.

Small models mostly fail at *finding* the code (localization), not at writing the fix. Like Aider's repo map,
this hands the model an outline (classes, functions, methods, with line numbers) of the files that look most
related to the request, within a fixed budget. Python is parsed with `ast`; other languages use simple patterns.
"""
from __future__ import annotations

import ast
import re

from .workspace import PathError, Workspace

_WORD = re.compile(r"[A-Za-z][a-z0-9]+|[A-Z]+(?![a-z])|\d+")
_STOP = {"the", "and", "for", "with", "that", "this", "should", "when", "from", "into", "not", "are", "fix", "add",
         "test", "tests", "run", "make", "bug", "report", "what", "happens", "now", "then", "find", "cause",
         "regression", "relevant", "it", "is", "be", "of", "to", "in", "a", "an", "def", "self", "return"}
_OTHER = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:public\s+|private\s+|protected\s+|static\s+|final\s+)*"
                    r"(?:function\*?|class|interface|enum|struct|type|func|fn|def|record)\s+[A-Za-z_]\w*[^{]*")
_JAVA_METHOD = re.compile(r"^\s*(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?[\w<>\[\], ]+\s+\w+\s*\([^)]*\)")
_CODE = (".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".kt", ".cs", ".rb", ".php", ".swift", ".c", ".h", ".cpp")


def words(text: str) -> set[str]:
    """Lower-case word parts, splitting snake_case and camelCase: 'discountedPrice' -> {'discounted', 'price'}."""
    return {w.lower() for w in _WORD.findall(text)} - _STOP


def outline(path: str, text: str) -> list[str]:
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        lines = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines.append(f"L{node.lineno} def {node.name}({ast.unparse(node.args)})")
            elif isinstance(node, ast.ClassDef):
                methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                bases = ", ".join(ast.unparse(b) for b in node.bases)
                lines.append(f"L{node.lineno} class {node.name}{f'({bases})' if bases else ''}"
                             + (f": {', '.join(methods)}" if methods else ""))
        return lines
    return [f"L{i} {m.group(0).strip().rstrip(' :{')[:110]}" for i, line in enumerate(text.splitlines(), 1)
            if (m := _OTHER.match(line) or _JAVA_METHOD.match(line))][:40]


def repo_map(ws: Workspace, task: str, budget_chars: int = 2400) -> str:
    want = words(task)
    scored = []
    for path in ws.list_files(limit=2000):
        if not path.endswith(_CODE):
            continue
        try:
            data = ws.read_bytes(path)
        except (PathError, OSError):
            continue
        if len(data) > 300_000:
            continue
        defs = outline(path, data.decode("utf-8", "replace"))
        if not defs:
            continue
        score = 3 * len(words(path) & want) + sum(len(words(d.split(" ", 2)[-1]) & want) for d in defs)
        is_test = bool(re.search(r"(^|/)(tests?/|test_[^/]*$|[^/]*_test\.\w+$|[^/]*Test\.java$)", path))
        if is_test:  # the fix is usually in the code under test: rank tests lower and keep their outline short
            score, defs = score / 2, defs[:6]
        scored.append((score, path, defs))
    scored.sort(key=lambda s: (-s[0], s[1]))
    out, used = [], 0
    for score, path, defs in scored:
        block = path + "\n" + "\n".join("  " + d for d in defs[:25]) + "\n"
        if used + len(block) > budget_chars:
            if out:
                break
            block = block[:budget_chars]
        out.append(block)
        used += len(block)
    return "".join(out).rstrip()

"""Web research: search engines, page fetching (HTML to text) and a static-site check.

Only used when you turn web access on (research mode, `--web`, or `[web] enabled = true`): the model's search
queries go to the search engine you chose, and pages it opens are downloaded. Everything else stays local.

Search backends:
  searxng     your own SearXNG instance (open source, no key): [web] searxng_url = "http://127.0.0.1:8888"
  brave       Brave Search API: key in BRAVE_API_KEY or `broucode connector secret web BRAVE_API_KEY`
  duckduckgo  the default when nothing is configured: DuckDuckGo's no-JavaScript HTML page
"""
from __future__ import annotations

import html
import ipaddress
import json
import os
import re
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

UA = "Mozilla/5.0 (compatible; BrouCode research; +https://github.com/broukrutha/git)"
MAX_BYTES = 2_000_000


class WebError(Exception):
    pass


# ---------------------------------------------------------------- HTML to text
class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "template", "iframe"}
    BLOCK = {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "dt", "dd"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.title, self._skip, self._in_title = [], "", 0, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("h1", "h2", "h3") and not self._skip:
            self.out.append("#" * int(tag[1]) + " ")
        if tag == "li" and not self._skip:
            self.out.append("- ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.out.append(data)


def html_to_text(page: str) -> tuple[str, str]:
    """(title, readable text) of an HTML page: scripts, styles and navigation dropped, blank lines squeezed."""
    p = _Text()
    try:
        p.feed(page)
        p.close()
    except Exception:  # html.parser is lenient, but never let a bad page crash a turn
        pass
    lines = [" ".join(l.split()) for l in "".join(p.out).splitlines()]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return " ".join(p.title.split()), text


# ---------------------------------------------------------------- fetching
def _public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return True  # let urllib report the DNS error
    return all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


class _NoPrivateRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl, allow_private=False)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_url(url: str, allow_private: bool) -> urllib.parse.SplitResult:
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebError(f"only http(s) URLs can be opened, not {url[:80]!r}")
    if not allow_private and not _public(u.hostname):
        raise WebError(f"{u.hostname} is a local or private address; BrouCode only opens public web pages")
    return u


def http_get(url: str, headers: dict | None = None, timeout: float = 20, allow_private: bool = False) -> tuple[str, bytes]:
    """(content type, body) of a GET; refuses local/private addresses (also after redirects) unless allowed."""
    _check_url(url, allow_private)
    handlers = [] if allow_private else [_NoPrivateRedirect()]
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5",
                                               **(headers or {})})
    try:
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as resp:
            return resp.headers.get("Content-Type", ""), resp.read(MAX_BYTES)
    except urllib.error.HTTPError as exc:
        raise WebError(f"{url[:100]} answered HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise WebError(f"could not open {url[:100]}: {getattr(exc, 'reason', exc)}") from None


def fetch(url: str, max_chars: int = 5000, allow_private: bool = False) -> dict:
    """{url, title, text, truncated} of a page, as readable text."""
    ctype, body = http_get(url, allow_private=allow_private)
    charset = (re.search(r"charset=([\w-]+)", ctype) or [None, "utf-8"])[1]
    try:
        raw = body.decode(charset, "replace")   # e.g. windows-1252, still common on the web
    except LookupError:                          # a charset Python does not know: assume UTF-8
        raw = body.decode("utf-8", "replace")
    if "html" in ctype or raw.lstrip()[:15].lower().startswith(("<!doctype html", "<html")):
        title, text = html_to_text(raw)
    elif ctype.startswith(("text/", "application/json", "application/xml")):
        title, text = "", raw
    else:
        raise WebError(f"{url[:100]} is {ctype.split(';')[0] or 'binary'}, not a web page BrouCode can read")
    return {"url": url, "title": title, "text": text[:max_chars], "truncated": len(text) > max_chars}


# ---------------------------------------------------------------- search
def _ddg(query: str, n: int) -> list[dict]:
    # shortcut: parses DuckDuckGo's no-JavaScript HTML page, which can change without notice; use searxng or brave for anything serious
    _, body = http_get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query}))
    page = body.decode("utf-8", "replace")
    out = []
    for m in re.finditer(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="[^"]*result__a|$)', page, re.S):
        href, title, rest = m.groups()
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(href)).query)
        url = q.get("uddg", [html.unescape(href)])[0]
        snip = re.search(r'class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</(?:a|td|div)>', rest, re.S)
        if url.startswith("http") and "duckduckgo.com/y.js" not in url:
            out.append({"title": _strip(title), "url": url, "snippet": _strip(snip.group(1)) if snip else ""})
        if len(out) >= n:
            break
    return out


def _strip(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def _searxng(base: str, query: str, n: int) -> list[dict]:
    # your own instance: may be on this machine, so local addresses are allowed here (you configured the URL)
    _, body = http_get(base.rstrip("/") + "/search?" + urllib.parse.urlencode({"q": query, "format": "json"}), allow_private=True)
    data = json.loads(body)
    return [{"title": r.get("title", ""), "url": r["url"], "snippet": " ".join(str(r.get("content", "")).split())}
            for r in data.get("results", []) if isinstance(r, dict) and r.get("url")][:n]


def _brave(key: str, query: str, n: int) -> list[dict]:
    _, body = http_get("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": n}),
                       headers={"Accept": "application/json", "X-Subscription-Token": key})
    data = json.loads(body)
    return [{"title": r.get("title", ""), "url": r["url"], "snippet": _strip(str(r.get("description", "")))}
            for r in (data.get("web") or {}).get("results", []) if r.get("url")][:n]


def backend(cfg: dict) -> str:
    web = cfg or {}
    if web.get("engine"):
        return web["engine"]
    if web.get("searxng_url"):
        return "searxng"
    return "brave" if brave_key() else "duckduckgo"


def brave_key() -> str:
    from .vault import get_secret
    return os.environ.get("BRAVE_API_KEY") or get_secret("web", "BRAVE_API_KEY") or ""


def search(query: str, cfg: dict | None = None, n: int = 6) -> list[dict]:
    cfg = cfg or {}
    engine = backend(cfg)
    try:
        if engine == "searxng":
            return _searxng(cfg["searxng_url"], query, n)
        if engine == "brave":
            if not brave_key():
                raise WebError("Brave Search needs an API key: set BRAVE_API_KEY or run `broucode connector secret web BRAVE_API_KEY`")
            return _brave(brave_key(), query, n)
        if engine == "duckduckgo":
            return _ddg(query, n)
    except (ValueError, KeyError) as exc:
        raise WebError(f"{engine} returned something unexpected ({exc})") from None
    raise WebError(f"unknown search engine {engine!r}: use searxng, brave or duckduckgo")


# ---------------------------------------------------------------- static site check
class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        for k in ("href", "src"):
            if a.get(k) and not (tag == "a" and k == "src"):
                self.refs.append(a[k])


def site_check(root: str, files: list[str]) -> tuple[bool, str]:
    """Every local link and asset (href/src) in the HTML files points at a file that exists."""
    pages = [f for f in files if f.lower().endswith((".html", ".htm"))]
    problems = []
    for page in pages:
        p = _Links()
        try:
            p.feed(Path(root, page).read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            problems.append(f"{page}: cannot read ({exc})")
            continue
        for ref in p.refs:
            u = urllib.parse.urlsplit(ref)
            if u.scheme or ref.startswith(("//", "#", "mailto:", "tel:", "data:", "javascript:")) or not u.path:
                continue
            path = urllib.parse.unquote(u.path)   # "my%20page.html" is the file "my page.html"
            target = (Path(root) / path.lstrip("/")) if path.startswith("/") else (Path(root, page).parent / path)
            target = target / "index.html" if path.endswith("/") else target
            if not target.exists():
                problems.append(f"{page}: {ref} not found")
    if not pages:
        return False, "no HTML pages to check"
    if problems:
        return False, "site check failed:\n" + "\n".join(problems[:20])
    return True, f"site check passed: {len(pages)} page(s); every local link and asset exists"


# ---------------------------------------------------------------- what tests rarely catch: config files
def _dockerfile_problems(root: str, f: str, text: str) -> list[str]:
    out, ctx = [], Path(root, f).parent
    instr = [l.strip() for l in re.sub(r"\\\s*\n", " ", text).splitlines() if l.strip() and not l.strip().startswith("#")]
    if not instr or instr[0].split()[0].upper() not in ("FROM", "ARG"):
        out.append(f"{f}: the first instruction must be FROM")
    for line in instr:
        parts = line.split()
        if parts[0].upper() not in ("COPY", "ADD") or any(a.startswith("--from") for a in parts[1:]):
            continue
        args = [a for a in parts[1:] if not a.startswith("--")]
        if args and args[0].startswith("["):
            continue  # shortcut: the JSON form of COPY is not checked; rare in practice
        for src in args[:-1]:
            if not re.search(r"[*?$]|://", src) and not (ctx / src).exists():
                out.append(f"{f}: {parts[0].upper()} {src}: no such file or folder next to the Dockerfile")
    return out


def config_problems(root: str, files: list[str]) -> tuple[list[str], int]:
    """(problems, files checked) for JSON, YAML and Dockerfiles among `files`."""
    problems, checked = [], 0
    for f in files:
        name, low = f.rsplit("/", 1)[-1], f.lower()
        try:
            text = Path(root, f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if low.endswith(".json") and not (name.startswith(("tsconfig", "jsconfig")) or "/.vscode/" in "/" + f or name == "devcontainer.json"):
            checked += 1   # (tsconfig and editor settings allow comments, so they are not strict JSON)
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                problems.append(f"{f}: invalid JSON at line {exc.lineno}: {exc.msg}")
        elif low.endswith((".yml", ".yaml")):
            checked += 1
            tab = next((i for i, l in enumerate(text.splitlines(), 1) if "\t" in l[:len(l) - len(l.lstrip())]), None)
            if tab:
                problems.append(f"{f}: line {tab} is indented with a tab; YAML allows only spaces")
                continue
            try:
                import yaml   # optional: a full parse when PyYAML is installed
            except ImportError:
                continue
            try:
                list(yaml.safe_load_all(text))
            except yaml.YAMLError as exc:
                problems.append(f"{f}: invalid YAML: {' '.join(str(exc).split())[:160]}")
        elif name == "Dockerfile" or name.startswith("Dockerfile.") or low.endswith(".dockerfile"):
            checked += 1
            problems += _dockerfile_problems(root, f, text)
    return problems, checked


def project_check(root: str, files: list[str]) -> tuple[bool, str]:
    """Page links and assets, and config files, among `files`. (ok, message); the message is "" when nothing applied."""
    pages = [f for f in files if f.lower().endswith((".html", ".htm"))]
    problems, done = [], []
    if pages:
        ok, msg = site_check(root, pages)
        (done.append(msg) if ok else problems.extend(msg.splitlines()[1:]))
    cfg, n = config_problems(root, files)
    problems += cfg
    if n:
        done.append(f"{n} config file(s) well-formed")
    if problems:
        return False, "project check failed:\n" + "\n".join(problems[:20])
    return True, "; ".join(done)

"""Replaceable inference adapters.

`OpenAICompatProvider` talks to any OpenAI-compatible /v1/chat/completions server:
Ollama, llama.cpp `llama-server`, llama-cpp-python, vLLM, LM Studio, or a hosted endpoint.
`ScriptedProvider` replays deterministic replies for integration tests (no model involved).

Two tool protocols:
  native - send `tools`, read `message.tool_calls` (needs server-side tool-call parsing)
  json   - tools are described in the system prompt and the model answers with one JSON
           object {"tool": ..., "args": {...}}; optionally grammar-constrained with
           response_format=json_object. Works on every server, including small local models.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from .tools import openai_tools


class ProviderError(Exception):
    """Transport-level failure (connection refused, HTTP error, timeout)."""


@dataclass
class ToolCall:
    name: str
    args: dict
    id: str = "call_0"


@dataclass
class ModelReply:
    text: str
    tool_call: ToolCall | None
    parse_error: str | None
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    model: str = ""
    tokens_estimated: bool = False
    raw_message: dict = field(default_factory=dict)
    cost_usd: float | None = None     # reported by the endpoint (e.g. OpenRouter) or from configured prices


def is_loopback_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).hostname or ""
    if host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# ------------------------------------------------------------------ parsing
def _first_json_object(text: str) -> str | None:
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        start = text.find("{", start + 1)
    return None


BLOCK_RE = re.compile(r"<<<<<<< SEARCH\n(.*?)^=======\n(.*?)^>>>>>>> REPLACE", re.S | re.M)


def parse_edit_blocks(text: str) -> list[dict]:
    """SEARCH/REPLACE blocks written as raw text (no JSON escaping of code)."""
    return [{"old": m.group(1), "new": m.group(2)} for m in BLOCK_RE.finditer(text.replace("\r\n", "\n"))]


_UNESCAPED_TRIPLE = re.compile(r'(?<!\\)"""')


def _repair_json(text: str):
    """Targeted repair for the most common small-model slip: Python triple quotes left unescaped
    inside a JSON string. Unescaped \"\"\" can never occur in valid JSON, so this cannot alter valid input."""
    if '"""' not in text:
        return None
    fixed = _UNESCAPED_TRIPLE.sub(r'\\"\\"\\"', text)
    blob = _first_json_object(fixed)
    try:
        obj = json.loads(blob) if blob else None
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_tool_text(text: str) -> ToolCall:
    """Parse a JSON-mode reply. Raises ValueError with a message suitable for the model.

    A propose_patch call may carry its edits as SEARCH/REPLACE blocks after the JSON header.
    """
    text = text or ""
    if "<<<<<<< SEARCH" in text:
        head, _, _ = text.partition("<<<<<<< SEARCH")
        blocks = parse_edit_blocks(text)
        try:
            call = parse_tool_text(head)
        except ValueError:
            raise ValueError("put the JSON header {\"tool\": \"propose_patch\", \"args\": {\"path\": ...}} BEFORE the SEARCH/REPLACE blocks") from None
        if call.name == "propose_patch":
            if not blocks:
                raise ValueError("malformed SEARCH/REPLACE block: use <<<<<<< SEARCH, =======, >>>>>>> REPLACE each on its own line")
            call.args = {**call.args, "edits": blocks}
        return call
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    cleaned = re.sub(r"```(?:json)?", "", cleaned)
    m = re.search(r"<tool_call>(.*?)</tool_call>", cleaned, flags=re.S)
    if m:
        cleaned = m.group(1)
    blob = _first_json_object(cleaned)
    if blob is None:
        raise ValueError("no JSON object found; reply with exactly one JSON object {\"tool\": ..., \"args\": {...}}")
    try:
        obj = json.loads(blob)
    except json.JSONDecodeError as exc:
        obj = _repair_json(cleaned)
        if obj is None:
            raise ValueError(f"invalid JSON ({exc.msg} at char {exc.pos}); escape quotes as \\\" and newlines as \\n inside strings") from None
    if not isinstance(obj, dict):
        raise ValueError("reply must be a JSON object")
    name = obj.get("tool") or obj.get("name") or obj.get("function")
    args = obj.get("args", obj.get("arguments", obj.get("parameters", {})))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            if name != "finish":
                raise ValueError("'args' must be a JSON object") from None
            args = {"summary": args}   # {"tool": "finish", "args": "<the summary>"}: the intent is clear
    if not isinstance(name, str):
        raise ValueError(f"missing string field 'tool' in {blob[:80]!r}; expected {{\"tool\": <name>, \"args\": {{...}}}}")
    return ToolCall(name=name, args=args if isinstance(args, dict) else {})


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


# ------------------------------------------------------------------ providers
def _read_stream(resp, on_text: Callable[[str], None], model: str) -> dict:
    """Server-sent events -> the same shape as a non-streamed response; on_text gets the text so far."""
    text, calls, usage, finished, reason = "", {}, None, False, None
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except ValueError:
            continue
        usage, model = chunk.get("usage") or usage, chunk.get("model") or model
        for choice in chunk.get("choices") or []:
            finished = finished or bool(choice.get("finish_reason"))
            reason = choice.get("finish_reason") or reason
            delta = choice.get("delta") or {}
            if delta.get("content"):
                text += delta["content"]
                on_text(text)
            for tc in delta.get("tool_calls") or []:  # native tool calls arrive as fragments, keyed by index
                slot = calls.setdefault(tc.get("index", 0), {"id": "call_0", "type": "function", "function": {"name": "", "arguments": ""}})
                slot["id"] = tc.get("id") or slot["id"]
                slot["function"]["name"] += (tc.get("function") or {}).get("name") or ""
                slot["function"]["arguments"] += (tc.get("function") or {}).get("arguments") or ""
                on_text(f'{slot["function"]["name"]} {slot["function"]["arguments"]}')
    msg = {"role": "assistant", "content": text}
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    return {"model": model, "choices": [{"message": msg, "finish_reason": reason}], "usage": usage or {}, "_finished": finished}


class Provider:
    name = "base"
    native_tools = False
    is_local = True
    model = ""

    def complete(self, messages: list[dict]) -> ModelReply:  # pragma: no cover - interface
        raise NotImplementedError


OPTIONAL_FIELDS = {"seed", "stream", "stream_options"}
RETRIES = 3   # for 429 / 503 answers


class OpenAICompatProvider(Provider):
    def __init__(self, base_url: str, model: str, api_key: str | None = None, tool_mode: str = "json",
                 temperature: float = 0.0, max_tokens: int = 1024, timeout_s: float = 300.0,
                 json_response_format: bool = True, seed: int | None = 0, extra_body: dict | None = None,
                 price_input_per_mtok: float | None = None, price_output_per_mtok: float | None = None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.native_tools = tool_mode == "native"
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_s = timeout_s
        self.json_response_format = json_response_format
        self.seed = seed
        self.extra_body = extra_body or {}
        self.prices = (price_input_per_mtok, price_output_per_mtok)
        self.is_local = is_loopback_url(base_url)
        self.on_text: Callable[[str], None] | None = None   # set by the web app to stream replies as they are written
        self.name = f"openai-compat:{model}"
        self.plain = False   # True once the server refused our optional fields (seed, streaming): never send them again

    def _request(self, method: str, path: str, body: dict | None = None, timeout: float | None = None,
                 on_text: Callable[[str], None] | None = None) -> dict:
        url = f"{self.base_url}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if self.is_local else urllib.request.build_opener()
        for attempt in range(RETRIES + 1):
            try:
                with opener.open(req, timeout=timeout or self.timeout_s) as resp:
                    if on_text and "text/event-stream" in resp.headers.get("Content-Type", ""):
                        return _read_stream(resp, on_text, self.model)
                    raw = resp.read()
                try:
                    return json.loads(raw.decode("utf-8"))
                except ValueError:
                    raise ProviderError(f"{url} did not answer with JSON (is base_url an OpenAI-compatible /v1 address?): "
                                        f"{raw[:120].decode('utf-8', 'replace')!r}") from None
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:500]
                if exc.code in (429, 503) and attempt < RETRIES:   # rate limit or busy (e.g. a free Gemini key): wait, then ask again
                    try:
                        wait = float(exc.headers.get("Retry-After") or "")
                    except ValueError:
                        wait = 4.0 * 2 ** attempt
                    time.sleep(min(60.0, max(0.0, wait)))
                    continue
                raise ProviderError(f"HTTP {exc.code} from {url}: {detail}") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
                raise ProviderError(f"cannot reach {url}: {exc}") from None

    def list_models(self) -> list[str]:
        d = self._request("GET", "/models", timeout=15)
        return [m.get("id", "") for m in d.get("data", [])]

    def complete(self, messages: list[dict]) -> ModelReply:
        body: dict = {"model": self.model, "messages": messages, "temperature": self.temperature,
                      "max_tokens": self.max_tokens, "stream": False}
        if self.seed is not None:
            body["seed"] = self.seed
        if self.native_tools:
            body["tools"] = openai_tools()
            body["tool_choice"] = "required"
        elif self.json_response_format:
            body["response_format"] = {"type": "json_object"}
        else:
            body["stop"] = ["<tool_output", "\n<|im_start|>"]  # don't let the model invent tool results
        body.update(self.extra_body)
        if self.on_text and not self.plain:  # someone is watching (the web app): stream, so the reply appears as it is written
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}   # exact token counts where the server supports it
            self.on_text("")  # a new reply: drop the previous one
        if self.plain:
            body = {k: v for k, v in body.items() if k not in OPTIONAL_FIELDS}
        t0 = time.monotonic()
        try:
            d = self._request("POST", "/chat/completions", body, on_text=None if self.plain else self.on_text)
        except ProviderError as exc:
            if self.plain or not str(exc).startswith("HTTP 400") or not OPTIONAL_FIELDS & body.keys():
                raise
            self.plain = True   # a strict server (e.g. Gemini's OpenAI layer may refuse fields it does not know): retry without them
            body = {k: v for k, v in body.items() if k not in OPTIONAL_FIELDS}
            d = self._request("POST", "/chat/completions", body)
        if not isinstance(d, dict):
            raise ProviderError(f"malformed completion response: {str(d)[:300]}")
        if d.get("_finished") is False:  # the stream was cut off (e.g. another client's request): ask again, plainly
            self.on_text("")
            body = {k: v for k, v in body.items() if k not in ("stream", "stream_options")}
            d = self._request("POST", "/chat/completions", body)
        latency = time.monotonic() - t0
        try:
            msg = d["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(f"malformed completion response: {str(d)[:300]}") from None
        text = msg.get("content") or ""
        cut = (d["choices"][0] or {}).get("finish_reason") == "length"   # hit max_tokens: the reply is incomplete
        usage = d.get("usage") or {}
        pt, ct = usage.get("prompt_tokens"), usage.get("completion_tokens")
        estimated = pt is None or ct is None
        if estimated:
            pt = sum(estimate_tokens(str(m.get("content", ""))) for m in messages)
            ct = estimate_tokens(text + json.dumps(msg.get("tool_calls") or ""))
        call, err = None, None
        if self.native_tools and msg.get("tool_calls"):
            tc = msg["tool_calls"][0]
            fn = tc.get("function", {})
            try:
                args = fn.get("arguments") or "{}"
                args = json.loads(args) if isinstance(args, str) else args
                call = ToolCall(fn.get("name", ""), args if isinstance(args, dict) else {}, tc.get("id", "call_0"))
            except json.JSONDecodeError as exc:
                err = f"tool call arguments are not valid JSON: {exc.msg}"
        else:
            try:
                call = parse_tool_text(text)
            except ValueError as exc:
                err = str(exc)
        if cut and not (call and call.name == "finish"):   # an incomplete edit is never usable, even if its start parses
            call, err = None, (f"your reply was cut off at the length limit ({self.max_tokens} tokens). Take smaller steps: one "
                               "file per edit, and write a long new file in parts (create it with the first part, then add the "
                               "rest with edits whose SEARCH part is empty: they append)")
        cost = usage.get("cost") if isinstance(usage.get("cost"), (int, float)) else None
        if cost is None and None not in self.prices:
            cost = (pt * self.prices[0] + ct * self.prices[1]) / 1e6
        return ModelReply(text, call, err, int(pt), int(ct), latency, d.get("model", self.model), estimated, msg, cost)


class ScriptedProvider(Provider):
    """Deterministic provider for integration tests: replays a list of replies.

    Each item is either a dict {"tool": name, "args": {...}} or a raw string (to simulate
    malformed output), or a callable(messages) -> item.
    """

    def __init__(self, script: list, name: str = "scripted"):
        self.script = list(script)
        self.calls = 0
        self.name = name
        self.model = name

    def complete(self, messages: list[dict]) -> ModelReply:
        if self.calls >= len(self.script):
            item = {"tool": "finish", "args": {"summary": "script exhausted"}}
        else:
            item = self.script[self.calls]
        self.calls += 1
        if callable(item):
            item = item(messages)
        text = item if isinstance(item, str) else json.dumps(item)
        call, err = None, None
        try:
            call = parse_tool_text(text)
        except ValueError as exc:
            err = str(exc)
        pt = sum(estimate_tokens(str(m.get("content", ""))) for m in messages)
        return ModelReply(text, call, err, pt, estimate_tokens(text), 0.0, self.name, True)


def provider_from_profile(profile: dict, allow_remote: bool = False) -> Provider:
    kind = profile.get("kind", "openai")
    if kind == "scripted":
        return ScriptedProvider(profile.get("script", []))
    base_url = os.environ.get(profile.get("base_url_env", ""), "") or profile.get("base_url", "")
    if not base_url:
        raise ProviderError(f"profile '{profile.get('name')}' has no base_url (set {profile.get('base_url_env') or 'base_url'})")
    if not is_loopback_url(base_url) and not allow_remote:
        raise ProviderError(
            f"profile '{profile.get('name')}' points at a non-local endpoint ({urllib.parse.urlparse(base_url).hostname}). "
            "Repository content would leave this machine. Re-run with --allow-remote to confirm.")
    if not profile.get("model"):
        raise ProviderError(f"profile '{profile.get('name')}' has no model: copy the exact model id from the "
                            "provider's model list into your config")
    api_key = os.environ.get(profile["api_key_env"]) if profile.get("api_key_env") else None
    return OpenAICompatProvider(base_url, profile["model"], api_key=api_key, tool_mode=profile.get("tool_mode", "json"),
                                temperature=float(profile.get("temperature", 0.0)),
                                max_tokens=int(profile.get("max_tokens", 2048)),
                                # a local CPU model writes ~3 tokens/s: a long, healthy reply can take 10 minutes
                                timeout_s=float(profile.get("timeout_s", 900 if is_loopback_url(base_url) else 300)),
                                json_response_format=bool(profile.get("json_response_format", True)),
                                seed=profile.get("seed", 0), extra_body=profile.get("extra_body"),
                                price_input_per_mtok=profile.get("price_input_per_mtok"),
                                price_output_per_mtok=profile.get("price_output_per_mtok"))


ReplyFn = Callable[[list[dict]], dict]

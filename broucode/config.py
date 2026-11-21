"""Configuration: built-in defaults < user config file < CLI flags.

The config file lives OUTSIDE the repository (default ~/.broucode/config.toml, or
$BROUCODE_CONFIG). Repository files are never read as configuration, because a repo could
otherwise choose which commands run or where its content is sent.
Endpoint URLs and API keys can be indirected through environment variables
(base_url_env / api_key_env) so they never appear in source control.
"""
from __future__ import annotations

import copy
import os
import shutil
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore

from .session import broucode_home

DEFAULTS: dict = {
    "default_profile": "local",
    "profiles": {
        # local CPU models write ~3 tokens/s: 2048-token replies (a whole file) and a 15-minute wait per reply
        # Ollama on Windows/Linux/macOS: `ollama pull qwen3:4b-instruct-2507-q4_K_M`
        # edit_format "blocks" + no JSON grammar: measured 6/13 vs 2/13 tasks for Qwen3-4B (docs/benchmark.md)
        "local": {"kind": "openai", "base_url": "http://127.0.0.1:11434/v1",
                  "model": "qwen3:4b-instruct-2507-q4_K_M", "tool_mode": "json", "edit_format": "blocks",
                  "json_response_format": False, "temperature": 0.0, "max_tokens": 2048, "timeout_s": 900},
        # llama.cpp `llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf --port 8080 -c 16384 --jinja`
        "llamacpp": {"kind": "openai", "base_url": "http://127.0.0.1:8080/v1",
                     "model": "Qwen3-4B-Instruct-2507-Q4_K_M", "tool_mode": "json", "edit_format": "blocks",
                     "json_response_format": False, "temperature": 0.0, "max_tokens": 2048, "timeout_s": 900},
        # OpenRouter: one key, many hosted open models (e.g. DeepSeek). Content LEAVES your machine:
        # needs --allow-remote, OPENROUTER_API_KEY, and a model id copied from openrouter.ai/models.
        "openrouter": {"kind": "openai", "base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY",
                       "model": "", "tool_mode": "json", "edit_format": "blocks", "json_response_format": False,
                       "temperature": 0.0, "max_tokens": 2048, "timeout_s": 300,
                       "extra_body": {"usage": {"include": True}}},  # OpenRouter then reports the real cost per call
        # Any OpenAI-compatible server you run on a GPU box (vLLM, SGLang, llama-server, ...).
        "remote": {"kind": "openai", "base_url_env": "BROUCODE_REMOTE_BASE_URL",
                   "api_key_env": "BROUCODE_REMOTE_API_KEY", "model": "Qwen/Qwen3-Coder-30B-A3B-Instruct",
                   "tool_mode": "native", "temperature": 0.0, "max_tokens": 2048, "timeout_s": 300},
    },
    "runner": {
        "mode": "auto",                     # auto | podman | docker | local
        "image": "localhost/broucode-runner:py312",
        "test_command": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "{target}"],
        "timeout_s": 120,
        "max_output_bytes": 64000,
    },
    "budgets": {},
    "options": {},
    "approval": {"edits": "ask"},           # ask | auto
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def config_path(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit)
    if os.environ.get("BROUCODE_CONFIG"):
        return Path(os.environ["BROUCODE_CONFIG"])
    return broucode_home() / "config.toml"


def load_config(explicit: str | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    path = config_path(explicit)
    if path.exists():
        if tomllib is None:
            raise RuntimeError("Python 3.11+ is required to read TOML config")
        with open(path, "rb") as fh:
            cfg = _merge(cfg, tomllib.load(fh))
    cfg["_path"] = str(path)
    return cfg


def resolve_profile(cfg: dict, name: str | None) -> dict:
    name = name or cfg.get("default_profile", "local")
    if name not in cfg["profiles"]:
        raise KeyError(f"unknown profile '{name}'. Known: {', '.join(cfg['profiles'])}")
    prof = dict(cfg["profiles"][name])
    prof["name"] = name
    return prof


def resolve_runner_mode(mode: str) -> str:
    if mode != "auto":
        return mode
    for exe in ("podman", "docker"):
        if shutil.which(exe):
            return exe
    raise RuntimeError("No container runtime found for isolated test runs. Install Podman, or opt in to "
                       "running repository tests directly with `--runner local` (or [runner] mode = \"local\").")

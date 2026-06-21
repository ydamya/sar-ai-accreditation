"""
Shared LLM helpers — wraps Ollama for text and structured-JSON generation.

Both helpers return None on any failure (Ollama down, timeout, invalid JSON),
so callers can transparently fall back to deterministic templates.

Disk cache: identical (prompt, model, temperature, num_predict, kind) tuples
are cached on disk via `diskcache`. The cache survives uvicorn restarts; clear
it with `python -c "import diskcache; diskcache.Cache(r'<path>').clear()"`.
"""
from __future__ import annotations
import hashlib
import json
import time
from typing import Any
from ..config import (
    USE_LLM, OLLAMA_URL, OLLAMA_MODEL,
    LLM_CACHE_ENABLED, LLM_CACHE_DIR,
)


_DEFAULT_NUM_PREDICT = 4096
_cache = None  # lazy-init


def _get_cache():
    global _cache
    if not LLM_CACHE_ENABLED:
        return None
    if _cache is None:
        try:
            import diskcache
            LLM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _cache = diskcache.Cache(str(LLM_CACHE_DIR), size_limit=1 << 30)  # 1 GB
        except Exception as exc:
            print(f"[llm-cache] disabled (init failed): {exc}")
            return None
    return _cache


def _cache_key(kind: str, prompt: str, temperature: float, num_predict: int) -> str:
    payload = f"{kind}|{active_model()}|{temperature}|{num_predict}|{prompt}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def is_enabled() -> bool:
    return USE_LLM


# ---- Per-run model selection ----
# The pipeline calls set_active_model() at the start of each run with the run's
# chosen generation model (or None for the server default). Runs are serialised
# by the single job-queue worker, so a module-level value is safe and is visible
# to the ThreadPoolExecutor workers that fan out the narrative/score calls.
_ACTIVE_MODEL: str | None = None


def set_active_model(name: str | None) -> None:
    global _ACTIVE_MODEL
    _ACTIVE_MODEL = (name or "").strip() or None


def active_model() -> str:
    """The model the next generation call will use (run override, else default)."""
    return _ACTIVE_MODEL or OLLAMA_MODEL


def list_models() -> list[str]:
    """Generation models installed in the local Ollama, via /api/tags. Returns []
    on any failure so the UI falls back to the configured default; the embedding
    model is filtered out because it cannot generate prose."""
    try:
        import httpx
        with httpx.Client(timeout=5.0) as client:
            r = client.get(f"{OLLAMA_URL}/api/tags")
            r.raise_for_status()
            names = [m.get("name", "") for m in r.json().get("models", [])]
            return [n for n in names if n and "embed" not in n.lower()]
    except Exception:
        return []


def call_text(prompt: str, timeout: float = 90.0, num_predict: int = _DEFAULT_NUM_PREDICT,
              temperature: float = 0.4) -> str | None:
    """Generate free-form prose. Returns None if Ollama is unavailable."""
    if not USE_LLM:
        return None

    cache = _get_cache()
    if cache is not None:
        key = _cache_key("text", prompt, temperature, num_predict)
        cached = cache.get(key)
        if cached is not None:
            print(f"[llm] call_text CACHE HIT ({len(cached)} chars)")
            return cached

    started = time.time()
    try:
        import httpx
        with httpx.Client(timeout=timeout) as client:
            r = client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": active_model(), "prompt": prompt, "stream": False,
                    "options": {"num_predict": num_predict, "temperature": temperature},
                },
            )
            r.raise_for_status()
            text = r.json().get("response", "").strip()
            print(f"[llm] call_text OK ({len(text)} chars, {time.time()-started:.1f}s)")
            if cache is not None and text:
                cache.set(_cache_key("text", prompt, temperature, num_predict), text)
            return text
    except Exception as exc:
        print(f"[llm] call_text FAILED after {time.time()-started:.1f}s: {type(exc).__name__}: {exc}")
        return None


def call_json(prompt: str, timeout: float = 120.0, num_predict: int = _DEFAULT_NUM_PREDICT,
              temperature: float = 0.3) -> Any | None:
    """
    Generate structured JSON. Uses Ollama's `format: "json"` mode so the model
    is constrained to valid JSON. Returns parsed dict/list, or None on failure.
    Retries once with a salvage parser when the response is truncated mid-string.
    """
    if not USE_LLM:
        return None

    cache = _get_cache()
    if cache is not None:
        key = _cache_key("json", prompt, temperature, num_predict)
        cached = cache.get(key)
        if cached is not None:
            print(f"[llm] call_json CACHE HIT")
            return cached

    started = time.time()
    try:
        import httpx
        with httpx.Client(timeout=timeout) as client:
            r = client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": active_model(), "prompt": prompt, "stream": False, "format": "json",
                    "options": {"num_predict": num_predict, "temperature": temperature},
                },
            )
            r.raise_for_status()
            text = r.json().get("response", "").strip()
            if not text:
                print(f"[llm] call_json EMPTY response after {time.time()-started:.1f}s")
                return None
            parsed = None
            try:
                parsed = json.loads(text)
                print(f"[llm] call_json OK ({time.time()-started:.1f}s, keys={list(parsed.keys()) if isinstance(parsed, dict) else type(parsed).__name__})")
            except json.JSONDecodeError as je:
                parsed = _salvage_truncated_json(text)
                if parsed is not None:
                    print(f"[llm] call_json SALVAGED truncated JSON ({time.time()-started:.1f}s, recovered keys={list(parsed.keys()) if isinstance(parsed, dict) else 'n/a'})")
                else:
                    print(f"[llm] call_json INVALID JSON after {time.time()-started:.1f}s: {je}; first 200 chars: {text[:200]!r}")
                    return None
            if cache is not None and parsed is not None:
                cache.set(_cache_key("json", prompt, temperature, num_predict), parsed)
            return parsed
    except Exception as exc:
        print(f"[llm] call_json FAILED after {time.time()-started:.1f}s: {type(exc).__name__}: {exc}")
        return None


def _salvage_truncated_json(text: str) -> Any | None:
    """When Ollama hits num_predict mid-response, close any open string and
    container so the partial result parses. Returns parsed object or None."""
    in_string = False
    escape_next = False
    stack: list[str] = []
    for ch in text:
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack and stack[-1] == ch:
            stack.pop()
    candidate = text
    if in_string:
        candidate += '"'
    candidate = candidate.rstrip().rstrip(",")
    while stack:
        candidate += stack.pop()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None


# ---------- Embedding API ----------

_EMBED_FAILURES_IN_A_ROW = 0
_EMBED_DISABLED_THIS_PROCESS = False
_EMBED_FAILURE_THRESHOLD = 3


def embed(text: str, timeout: float = 8.0) -> list[float] | None:
    """Return a single embedding vector for `text` via Ollama, or None on failure.
    Uses OLLAMA_EMBED_MODEL (default: nomic-embed-text).

    Fails fast: after 3 consecutive failures, embedding is disabled for the
    rest of the process to avoid 30+ second hangs on every call when Ollama
    is unreachable or the embed model isn't pulled."""
    global _EMBED_FAILURES_IN_A_ROW, _EMBED_DISABLED_THIS_PROCESS
    if _EMBED_DISABLED_THIS_PROCESS:
        return None
    if not text or not text.strip():
        return None
    from ..config import OLLAMA_EMBED_MODEL

    cache = _get_cache()
    if cache is not None:
        key = "embed|" + hashlib.sha256(f"{OLLAMA_EMBED_MODEL}|{text}".encode("utf-8")).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return cached

    try:
        import httpx
        with httpx.Client(timeout=timeout) as client:
            r = client.post(
                f"{OLLAMA_URL}/api/embeddings",
                json={"model": OLLAMA_EMBED_MODEL, "prompt": text},
            )
            r.raise_for_status()
            vec = r.json().get("embedding")
            if not vec:
                _EMBED_FAILURES_IN_A_ROW += 1
                _maybe_disable_embed()
                return None
            if cache is not None:
                cache.set(key, vec)
            _EMBED_FAILURES_IN_A_ROW = 0
            return vec
    except Exception as exc:
        _EMBED_FAILURES_IN_A_ROW += 1
        if _EMBED_FAILURES_IN_A_ROW <= _EMBED_FAILURE_THRESHOLD:
            print(f"[llm] embed FAILED ({_EMBED_FAILURES_IN_A_ROW}/{_EMBED_FAILURE_THRESHOLD}): {type(exc).__name__}: {exc}")
        _maybe_disable_embed()
        return None


def _maybe_disable_embed() -> None:
    global _EMBED_DISABLED_THIS_PROCESS
    if _EMBED_FAILURES_IN_A_ROW >= _EMBED_FAILURE_THRESHOLD and not _EMBED_DISABLED_THIS_PROCESS:
        _EMBED_DISABLED_THIS_PROCESS = True
        print(f"[llm] embed DISABLED after {_EMBED_FAILURES_IN_A_ROW} consecutive failures; "
              f"semantic evidence search will fall back to keyword search.")

"""LLM client with Gemini, Groq and any OpenAI-compatible provider, plus automatic fallback.

All providers are called through the OpenAI-compatible `chat/completions` endpoint:
  * Gemini : https://generativelanguage.googleapis.com/v1beta/openai
  * Groq   : https://api.groq.com/openai/v1
  * generic: LLM_BASE_URL (OpenAI, OpenRouter, Ollama, ...)

Keys live only on the backend (NFR-03). Providers are tried in LLM_PROVIDERS order; if one fails
(rate limit, outage, bad JSON) the next one is used. If every provider fails, or none is configured,
functions return None and each agent falls back to its deterministic heuristic, so the app always works.
"""
import json
import logging
import re
import time
from dataclasses import dataclass

import httpx

import config

log = logging.getLogger("freelancemate.llm")


class LLMError(Exception):
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    api_key: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.name}:{self.model}"


def providers() -> list[Provider]:
    """Configured providers (those with a key), in priority order."""
    table = {
        "gemini": Provider("gemini", config.GEMINI_BASE_URL, config.GEMINI_API_KEY, config.GEMINI_MODEL),
        "groq": Provider("groq", config.GROQ_BASE_URL, config.GROQ_API_KEY, config.GROQ_MODEL),
        "openai": Provider("openai", config.LLM_BASE_URL, config.LLM_API_KEY, config.LLM_MODEL),
    }
    order = [n for n in config.LLM_PROVIDERS if n in table] or list(table)
    return [table[n] for n in order if table[n].api_key]


def available() -> bool:
    return bool(providers())


def status() -> dict:
    """Public status for /health and the Settings tab. Never includes keys."""
    table = {"gemini": (config.GEMINI_API_KEY, config.GEMINI_MODEL), "groq": (config.GROQ_API_KEY, config.GROQ_MODEL),
             "openai": (config.LLM_API_KEY, config.LLM_MODEL)}
    active = [p.name for p in providers()]
    return {
        "mode": "llm" if active else "offline-heuristic",
        "order": active,
        "providers": [
            {"name": n, "model": table[n][1], "configured": bool(table[n][0]),
             "primary": bool(active) and active[0] == n}
            for n in ("gemini", "groq", "openai")
        ],
    }


def _extras(p: Provider) -> dict:
    """Provider-specific tuning. Rejected extras are dropped automatically on a 400 (see _call)."""
    eff = config.LLM_REASONING_EFFORT
    if eff in ("low", "medium", "high") and (p.name == "gemini" or "gpt-oss" in p.model.lower()):
        return {"reasoning_effort": eff}
    return {}


def _call(p: Provider, system: str, user: str, json_mode: bool, temperature: float) -> str:
    payload = {
        "model": p.model,
        "temperature": temperature,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        **_extras(p),
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": f"Bearer {p.api_key}"}
    url = f"{p.base_url}/chat/completions"

    for attempt in range(3):
        try:
            r = httpx.post(url, headers=headers, json=payload, timeout=config.LLM_TIMEOUT)
        except httpx.HTTPError as e:
            raise LLMError(f"{p.name}: could not reach the provider ({type(e).__name__}).") from e

        if r.status_code == 400 and attempt == 0:
            # Some models reject optional parameters; retry once with the bare minimum.
            payload.pop("reasoning_effort", None)
            payload.pop("response_format", None)
            if json_mode:
                payload["messages"][0]["content"] += "\nOutput raw JSON only, no markdown fences."
            continue
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code >= 400:
            raise LLMError(f"{p.name}: provider returned HTTP {r.status_code}.")
        try:
            content = r.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise LLMError(f"{p.name}: unexpected response format.") from e
        if not content or not content.strip():
            raise LLMError(f"{p.name}: empty response.")
        return content
    raise LLMError(f"{p.name}: no usable response.")


def _parse_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise json.JSONDecodeError("no object", text, 0)
    data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise json.JSONDecodeError("not an object", text, 0)
    return data


def complete_json(system: str, user: str, temperature: float = 0.2) -> dict | None:
    for p in providers():
        try:
            text = _call(p, system + "\nReply with a single JSON object only.", user, True, temperature)
            return _parse_json(text)
        except (LLMError, json.JSONDecodeError) as e:
            log.warning("LLM JSON call failed on %s, trying next: %s", p.name, e)
    return None


def complete_text(system: str, user: str, temperature: float = 0.6) -> str | None:
    for p in providers():
        try:
            return _call(p, system, user, False, temperature).strip()
        except LLMError as e:
            log.warning("LLM text call failed on %s, trying next: %s", p.name, e)
    return None


def ping() -> list[dict]:
    """Test every configured provider individually (used by the Settings 'Test AI' button)."""
    out = []
    for p in providers():
        t0 = time.time()
        try:
            _call(p, "Reply with the single word: ok", "ping", False, 0)
            out.append({"provider": p.name, "model": p.model, "ok": True, "ms": int((time.time() - t0) * 1000)})
        except LLMError as e:
            out.append({"provider": p.name, "model": p.model, "ok": False, "error": str(e)})
    return out

"""Talking to a model: one client for every OpenAI-compatible chat server, local or hosted.

Ollama, LM Studio, llama.cpp's server, vLLM, OpenAI and OpenRouter all speak POST {base_url}/chat/completions, so a
single small client (standard library only) covers them. Presets only fill in the default address and the variable that
holds the API key.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

from . import config

# name: (default base URL, environment variable holding the API key or None)
PRESETS: dict[str, tuple[str, str | None]] = {
    "ollama": ("http://localhost:11434/v1", None),
    "lmstudio": ("http://localhost:1234/v1", None),
    "llamacpp": ("http://localhost:8080/v1", None),
    "vllm": ("http://localhost:8000/v1", "VLLM_API_KEY"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "custom": ("", "LLM_IN_CHROME_API_KEY"),
}

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


class ProviderError(Exception):
    """The model server could not be reached or refused the request."""


class ToolsUnsupported(ProviderError):
    """The server or model does not accept the `tools` parameter (the agent switches to JSON mode)."""


class ImagesUnsupported(ProviderError):
    """The model does not accept images (the agent switches to text-only)."""


@dataclass
class ToolCall:
    name: str
    arguments: dict | str
    id: str = ""


@dataclass
class Reply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


def is_local(url: str) -> bool:
    return (urlparse(url).hostname or "") in LOCAL_HOSTS


class OpenAICompatible:
    def __init__(self, base_url: str, model: str = "", api_key: str | None = None, timeout: float = 180,
                 temperature: float = 0.2):
        if not base_url:
            raise ProviderError("no base URL: pass --base-url or set \"base_url\" in the config")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature
        self.model = model
        # Local servers must never go through a proxy; hosted ones follow the usual proxy variables.
        handlers = [urllib.request.ProxyHandler({})] if is_local(self.base_url) else []
        self._opener = urllib.request.build_opener(*handlers)

    # ---- HTTP
    def _request(self, path: str, body: dict | None = None) -> dict:
        headers = {"Content-Type": "application/json", "User-Agent": "llm-in-chrome"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers,
                                     method="POST" if body is not None else "GET")
        try:
            with self._opener.open(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace") or "{}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:600]
            raise _classify(e.code, detail) from None
        except urllib.error.URLError as e:
            raise ProviderError(f"cannot reach {self.base_url} ({e.reason}). Is the model server running?") from None
        except (TimeoutError, OSError) as e:
            raise ProviderError(f"{self.base_url} did not answer ({e})") from None
        except json.JSONDecodeError:
            raise ProviderError(f"{self.base_url} did not return JSON") from None

    # ---- API
    def list_models(self) -> list[str]:
        data = self._request("/models")
        return [m.get("id", "") for m in data.get("data", []) if m.get("id")]

    def ensure_model(self) -> str:
        """Pick the first listed model when none was given."""
        if not self.model:
            models = self.list_models()
            if not models:
                raise ProviderError(f"{self.base_url} lists no models. Pull or load one first, or pass --model.")
            self.model = models[0]
        return self.model

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        body = {"model": self.ensure_model(), "messages": messages, "temperature": self.temperature, "stream": False}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        data = self._request("/chat/completions", body)
        if "error" in data:
            raise _classify(400, json.dumps(data["error"])[:600])
        try:
            msg = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(f"unexpected reply from {self.base_url}: {json.dumps(data)[:200]}") from None
        calls = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function") or {}
            if fn.get("name"):
                calls.append(ToolCall(fn["name"], fn.get("arguments") or {}, c.get("id") or f"call_{i}"))
        return Reply(_content_text(msg.get("content")), calls)


def _content_text(content) -> str:
    if isinstance(content, list):     # some servers answer with content parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def _classify(code: int, detail: str) -> ProviderError:
    low = detail.lower()
    if code in (400, 422, 500, 501) and re.search(r"\btools?\b|function.?call|tool_choice", low):
        return ToolsUnsupported(f"the model server does not accept tool calls here ({detail[:200]})")
    if code in (400, 422, 500) and re.search(r"image|vision|multimodal|image_url", low):
        return ImagesUnsupported(f"the model does not accept images ({detail[:200]})")
    if code in (401, 403):
        return ProviderError(f"the model server refused the API key (HTTP {code})")
    if code == 404:
        return ProviderError(f"not found (HTTP 404): check the base URL and the model name. {detail[:200]}")
    return ProviderError(f"HTTP {code}: {detail[:300]}")


def make(cfg: dict, provider: str | None = None, model: str | None = None, base_url: str | None = None,
         api_key: str | None = None) -> OpenAICompatible:
    """Build a client from the config, with command-line overrides."""
    name = (provider or cfg.get("provider") or "ollama").lower()
    if name not in PRESETS:
        raise ProviderError(f"unknown provider {name!r}. Known: {', '.join(PRESETS)}")
    default_url, key_var = PRESETS[name]
    url = base_url or cfg.get("base_url") or default_url
    key = api_key or (os.environ.get(key_var) if key_var else None) or config.env("API_KEY")
    return OpenAICompatible(url, model or cfg.get("model") or "", key, float(cfg.get("request_timeout", 180)),
                            float(cfg.get("temperature", 0.2)))


# ---------------------------------------------------------------- JSON mode (models without native tool calls)
def parse_action(text: str) -> tuple[str, dict] | None:
    """Find one action in a model's free text: {"tool": "...", "args": {...}} (also "name"/"action" and
    "arguments"/"parameters"), or {"answer": "..."} for done. Looks inside ```json fences first, then at every
    top-level {...} in the text. Returns (tool name, args) or None."""
    if not text:
        return None
    candidates = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL) + list(_objects(text))
    for raw in candidates:
        obj = _loads(raw)
        if not isinstance(obj, dict):
            continue
        name = obj.get("tool") or obj.get("name") or obj.get("action") or obj.get("function")
        args = obj.get("args", obj.get("arguments", obj.get("parameters", obj.get("input"))))
        if isinstance(name, dict):        # {"action": {"name": ..., "args": ...}}
            args, name = name.get("args", name.get("arguments")), name.get("name")
        if isinstance(name, str) and name:
            if isinstance(args, str):
                args = _loads(args) or {}
            if not isinstance(args, dict):
                args = {k: v for k, v in obj.items() if k not in ("tool", "name", "action", "function")}
            return name, args
        if isinstance(obj.get("answer"), str):
            return "done", {"answer": obj["answer"]}
    return None


def _objects(text: str):
    """Yield each balanced top-level {...} substring (string-aware)."""
    depth, start, in_str, esc = 0, -1, False, False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"' and depth:
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                yield text[start:i + 1]


def _loads(raw: str):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    fixed = re.sub(r",\s*([}\]])", r"\1", raw)                 # trailing commas
    fixed = re.sub(r"(?<![\w\"])'([^'\n]*)'", r'"\1"', fixed)   # single quotes
    fixed = re.sub(r"\bTrue\b", "true", re.sub(r"\bFalse\b", "false", fixed))
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        return None

import http.server
import json
import threading

import pytest

from llm_in_chrome import providers
from llm_in_chrome.providers import ImagesUnsupported, ProviderError, ToolsUnsupported, parse_action


class FakeServer:
    """A tiny OpenAI-compatible server. `answer` decides each chat reply: (status, body dict)."""

    def __init__(self):
        self.requests = []
        self.models = ["qwen2.5vl:7b", "llama3.2:3b"]
        self.answer = lambda body: (200, {"choices": [{"message": {"role": "assistant", "content": "hi"}}]})
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append(("GET", self.path, dict(self.headers), None))
                self._send(200, {"data": [{"id": m} for m in outer.models]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(("POST", self.path, dict(self.headers), body))
                self._send(*outer.answer(body))

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"


@pytest.fixture
def server():
    s = FakeServer()
    yield s
    s.srv.shutdown()


def test_lists_models_and_picks_the_first(server):
    c = providers.OpenAICompatible(server.url)
    assert c.list_models() == ["qwen2.5vl:7b", "llama3.2:3b"]
    assert c.ensure_model() == "qwen2.5vl:7b"


def test_chat_sends_tools_and_parses_tool_calls(server):
    server.answer = lambda body: (200, {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "browser_click", "arguments": "{\"element\": 4}"}}]}}]})
    c = providers.OpenAICompatible(server.url, "m", api_key="secret")
    r = c.chat([{"role": "user", "content": "go"}], [{"type": "function", "function": {"name": "browser_click"}}])
    assert r.tool_calls[0].name == "browser_click" and r.tool_calls[0].arguments == "{\"element\": 4}"
    method, path, headers, body = server.requests[-1]
    assert path == "/v1/chat/completions" and body["model"] == "m" and body["tools"] and body["stream"] is False
    assert headers["Authorization"] == "Bearer secret"


def test_content_parts_are_joined(server):
    server.answer = lambda body: (200, {"choices": [{"message": {"content": [{"type": "text", "text": "a"},
                                                                             {"type": "text", "text": "b"}]}}]})
    assert providers.OpenAICompatible(server.url, "m").chat([]).text == "ab"


@pytest.mark.parametrize("status,error,kind", [
    (400, {"error": {"message": "registry.ollama.ai/library/gemma2:2b does not support tools"}}, ToolsUnsupported),
    (400, {"error": {"message": "Model does not support images. Please use a vision model"}}, ImagesUnsupported),
    (401, {"error": "bad key"}, ProviderError),
    (404, {"error": "model 'nope' not found"}, ProviderError),
])
def test_errors_are_classified(server, status, error, kind):
    server.answer = lambda body: (status, error)
    with pytest.raises(kind):
        providers.OpenAICompatible(server.url, "m").chat([{"role": "user", "content": "x"}])


def test_error_inside_a_200_reply(server):
    server.answer = lambda body: (200, {"error": {"message": "this model does not support tools"}})
    with pytest.raises(ToolsUnsupported):
        providers.OpenAICompatible(server.url, "m").chat([], [{"type": "function"}])


def test_unreachable_server_is_a_readable_error():
    c = providers.OpenAICompatible("http://127.0.0.1:9/v1", "m", timeout=2)
    with pytest.raises(ProviderError, match="Is the model server running"):
        c.chat([])


def test_presets_and_overrides(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k1")
    c = providers.make({"provider": "openrouter", "model": "", "base_url": ""})
    assert c.base_url == "https://openrouter.ai/api/v1" and c.api_key == "k1"
    c = providers.make({"provider": "ollama"}, model="qwen3:8b")
    assert c.base_url == "http://localhost:11434/v1" and c.model == "qwen3:8b" and c.api_key is None
    c = providers.make({"provider": "ollama"}, provider="lmstudio", base_url="http://10.0.0.5:1234/v1/")
    assert c.base_url == "http://10.0.0.5:1234/v1"
    with pytest.raises(ProviderError, match="unknown provider"):
        providers.make({}, provider="nope")
    with pytest.raises(ProviderError, match="no base URL"):
        providers.make({"provider": "custom"})


def test_is_local():
    assert providers.is_local("http://localhost:11434/v1") and providers.is_local("http://127.0.0.1:1234/v1")
    assert not providers.is_local("https://api.openai.com/v1")


@pytest.mark.parametrize("text,expected", [
    ('{"tool": "browser_click", "args": {"element": 3}}', ("browser_click", {"element": 3})),
    ('Sure!\n```json\n{"tool": "browser_open", "args": {"url": "https://x.org"}}\n```', ("browser_open", {"url": "https://x.org"})),
    ('{"name": "browser_type", "arguments": "{\\"element\\": 1, \\"text\\": \\"hi\\"}"}', ("browser_type", {"element": 1, "text": "hi"})),
    ("{'tool': 'browser_scroll', 'args': {'direction': 'down',}}", ("browser_scroll", {"direction": "down"})),
    ('{"action": "browser_click", "element": 7}', ("browser_click", {"element": 7})),
    ('I think so. {"tool": "done", "args": {"answer": "It costs {12} euros"}}', ("done", {"answer": "It costs {12} euros"})),
    ('{"answer": "Paris"}', ("done", {"answer": "Paris"})),
    ("I will now click the button.", None),
    ("", None),
])
def test_parse_action(text, expected):
    assert parse_action(text) == expected

"""Test doubles: a browser without Chrome and a model without a server."""
from llm_in_chrome.browser import BrowserError, View
from llm_in_chrome.providers import Reply, ToolCall

ELEMENTS = [
    {"i": 1, "tag": "input", "type": "text", "role": "", "label": "Search box", "value": "", "flags": []},
    {"i": 2, "tag": "button", "type": "submit", "role": "", "label": "Go", "value": "", "flags": []},
    {"i": 3, "tag": "button", "type": "button", "role": "", "label": "Buy now", "value": "", "flags": []},
    {"i": 4, "tag": "input", "type": "password", "role": "", "label": "Password", "value": "", "flags": []},
]


class FakeBrowser:
    """Records actions; looks like a small shop page."""

    def __init__(self, cfg=None):
        self.cfg = cfg or {}
        self.calls = []
        self.notes = []
        self.url = None
        self.info = {"elements": ELEMENTS}
        self.blocked = set()

    def _need(self):
        if not self.url:
            raise BrowserError("no tab open: call browser_open(url) first")

    def say(self, note):
        self.notes.append(note)

    def open(self, url):
        if any(b in url for b in self.blocked):
            raise BrowserError(f"blocked: {url} is not in allowed_hosts")
        self.url = url
        self.calls.append(("open", url))

    def look(self, screenshot=True):
        self._need()
        text = f"PAGE: Shop | {self.url}\n" + "\n".join(f'[{e["i"]}] {e["tag"]} "{e["label"]}"' for e in ELEMENTS)
        return View(text, b"\xff\xd8\xffJPEG" if screenshot else b"", None)

    def element(self, n):
        for e in ELEMENTS:
            if e["i"] == n:
                return e
        raise BrowserError(f"element [{n}] is not in the latest list; call browser_look and use the new numbers")

    def label_at(self, x, y):
        return "Buy now" if (x, y) == (50, 50) else "map"

    def read(self, max_chars=6000):
        self._need()
        return "Welcome to the shop. Price: 12 euros."[:max_chars]

    def click(self, n):
        self._need()
        e = self.element(n)
        self.calls.append(("click", n))
        return f'clicked [{n}] "{e["label"]}"'

    def click_at(self, x, y):
        self._need()
        self.calls.append(("click_at", x, y))
        return f"clicked at ({x}, {y})"

    def type(self, n, text, submit=False):
        self._need()
        self.element(n)
        self.calls.append(("type", n, text, submit))
        return f"typed into [{n}]"

    def press(self, key):
        self._need()
        self.calls.append(("press", key))
        return f"pressed {key}"

    def scroll(self, direction, amount=500):
        self._need()
        self.calls.append(("scroll", direction, amount))
        return f"scrolled {direction}"

    def back(self):
        self._need()
        return "went back"

    def wait(self, seconds):
        return f"waited {seconds:g}s"

    def upload(self, n, path):
        self.calls.append(("upload", n, path))
        return "uploaded"

    def close(self):
        self.url = None


class ScriptedModel:
    """Plays back replies. Each item is a Reply, an exception to raise, or a callable(messages, tools) -> Reply."""

    def __init__(self, *script, model="fake-model"):
        self.script = list(script)
        self.requests = []          # (messages snapshot, tools) per call
        self.model = model
        self.base_url = "http://localhost:9/v1"

    def ensure_model(self):
        return self.model

    def chat(self, messages, tools=None):
        import copy
        self.requests.append((copy.deepcopy(messages), tools))
        if not self.script:
            return Reply("I am not sure what to do.")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(messages, tools)
        return item


def call(name, **args):
    """A native tool call reply."""
    import json
    return Reply("", [ToolCall(name, json.dumps(args), f"id_{name}")])


def text(s):
    return Reply(s)

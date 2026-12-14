"""The browser tools, defined once.

Both front doors use this module: the MCP server (server.py) and the built-in agent loop (agent.py). A tool is a name,
a description, a JSON-schema for its arguments and a function that drives the Browser. `execute()` runs one tool and
always returns a Result (errors become readable text, never exceptions), so a small model can see what went wrong and
try something else.

Everything here must run on the Browser's own thread (Playwright's sync API).
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .browser import Browser, BrowserError

# Words on a button or link that usually mean "this changes something for real". Used by the agent loop to pause for
# the user's OK (config "confirm": "risky"). Deliberately broad: a needless question is cheap, a wrong purchase is not.
RISKY = re.compile(
    r"\b(buy|purchase|pay|payment|checkout|check out|place order|order now|delete|remove|erase|send|post|publish|"
    r"tweet|reply|comment|submit|confirm|subscribe|unsubscribe|transfer|withdraw|donate|book now|reserve|"
    r"sign out|log out|deactivate|share|invite|accept|approve|save changes)\b", re.IGNORECASE)


@dataclass
class Result:
    text: str
    image: bytes | None = None     # JPEG screenshot with numbered boxes, when the tool returns a view
    error: bool = False
    done: bool = False             # the agent called `done`


@dataclass
class Tool:
    name: str
    description: str
    params: dict = field(default_factory=dict)          # JSON-schema "properties"
    required: list = field(default_factory=list)
    run: Callable[[Browser, dict], str] | None = None   # returns a short line; a view is added by execute()
    view: bool = True                                    # return a fresh page view afterwards
    note: str = ""                                       # default badge text

    def schema(self) -> dict:
        """OpenAI-style function tool definition."""
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": self.params, "required": self.required}}}


def _int(desc: str) -> dict:
    return {"type": "integer", "description": desc}


def _str(desc: str, **kw) -> dict:
    return {"type": "string", "description": desc, **kw}


NOTE = {"note": _str("A few words shown to the user on the page, e.g. 'Searching for aurora photos'")}

TOOLS: list[Tool] = [
    Tool("browser_open", "Open a URL in a NEW background tab of the user's Chrome. Only allowed sites work. "
         "Returns the page view.", {"url": _str("Full URL, e.g. https://en.wikipedia.org"), **NOTE}, ["url"],
         lambda b, a: (b.open(a["url"]), f"opened {a['url']}")[1], note="Opening the page"),
    Tool("browser_look", "Look at the current page again: screenshot plus the numbered list of clickable elements.",
         {}, [], lambda b, a: ""),
    Tool("browser_read", "Return the visible text of the page. Use it to read articles, results and tables.",
         {"max_chars": _int("How much text to return (default 6000)")}, [],
         lambda b, a: b.read(int(a.get("max_chars") or 6000)), view=False),
    Tool("browser_click", "Click element [number] from the LATEST view.",
         {"element": _int("The element number, e.g. 12"), **NOTE}, ["element"],
         lambda b, a: b.click(int(a["element"]))),
    Tool("browser_click_at", "Click viewport coordinates from the screenshot. Only for things without an element "
         "number (canvas, charts, maps).", {"x": _int("x in pixels"), "y": _int("y in pixels"), **NOTE}, ["x", "y"],
         lambda b, a: b.click_at(int(a["x"]), int(a["y"]))),
    Tool("browser_type", "Click a text box [number], clear it and type text. submit=true presses Enter afterwards.",
         {"element": _int("The text box's element number"), "text": _str("What to type"),
          "submit": {"type": "boolean", "description": "Press Enter afterwards"}, **NOTE}, ["element", "text"],
         lambda b, a: b.type(int(a["element"]), str(a["text"]), bool(a.get("submit", False)))),
    Tool("browser_press", "Press a key on the focused element: Enter, Tab, Escape, ArrowDown, PageDown, ...",
         {"key": _str("Key name"), **NOTE}, ["key"], lambda b, a: b.press(str(a["key"]))),
    Tool("browser_scroll", "Scroll the page to reveal more.",
         {"direction": _str("'down' or 'up'", enum=["down", "up"]), "amount": _int("Pixels, default 500"), **NOTE},
         [], lambda b, a: b.scroll(str(a.get("direction") or "down"), int(a.get("amount") or 500))),
    Tool("browser_back", "Go back one page in the tab's history.", {**NOTE}, [], lambda b, a: b.back(),
         note="Going back"),
    Tool("browser_wait", "Wait 1-30 seconds for something to load, then look again.",
         {"seconds": {"type": "number", "description": "Seconds, default 3"}, **NOTE}, [],
         lambda b, a: b.wait(float(a.get("seconds") or 3)), note="Waiting"),
    Tool("browser_upload", "Click the upload button [number] and give the file at path to the file picker. Only "
         "files inside the user's upload_dirs are allowed.",
         {"element": _int("The upload button's element number"), "path": _str("File path"), **NOTE},
         ["element", "path"], lambda b, a: b.upload(int(a["element"]), str(a["path"])), note="Uploading a file"),
    Tool("browser_close", "Close the agent's tab when the task is finished.", {}, [],
         lambda b, a: (b.close(), "tab closed")[1], view=False),
]

# Only the agent loop has this one: how the model says it is finished.
DONE = Tool("done", "Call this when the task is finished (or cannot be done). `answer` is what you tell the user.",
            {"answer": _str("The result, in a few sentences")}, ["answer"], None, view=False)

BY_NAME = {t.name: t for t in TOOLS + [DONE]}


def coerce(tool: Tool, args: Any) -> dict:
    """Make small-model arguments usable: parse JSON strings, turn "12" into 12, "true" into True, drop junk."""
    if isinstance(args, str):
        try:
            args = json.loads(args) if args.strip() else {}
        except json.JSONDecodeError as e:
            raise BrowserError(f"the arguments for {tool.name} are not valid JSON ({e.msg})") from None
    if not isinstance(args, dict):
        raise BrowserError(f"the arguments for {tool.name} must be an object")
    out = {}
    for k, v in args.items():
        spec = tool.params.get(k)
        if spec is None:
            continue
        t = spec.get("type")
        try:
            if t == "integer" and not isinstance(v, bool):
                v = int(float(str(v).strip().strip("[]#")))
            elif t == "number" and not isinstance(v, bool):
                v = float(v)
            elif t == "boolean" and isinstance(v, str):
                v = v.strip().lower() in ("1", "true", "yes", "y")
            elif t == "string" and not isinstance(v, str):
                v = str(v)
        except (TypeError, ValueError):
            raise BrowserError(f"{k} for {tool.name} should be a {t}, got {v!r}") from None
        out[k] = v
    missing = [r for r in tool.required if r not in out]
    if missing:
        raise BrowserError(f"{tool.name} needs {', '.join(missing)}")
    return out


def risk(browser: Browser, name: str, args: dict) -> str | None:
    """Why this action deserves the user's OK, or None. Never raises."""
    try:
        if name == "browser_upload":
            return f"upload the file {args.get('path')}"
        if name in ("browser_click", "browser_type"):
            e = browser.element(int(args["element"]))
            if name == "browser_type" and e.get("type") == "password":
                return f'type into the password field "{e["label"]}"'
            if name == "browser_click" and RISKY.search(e.get("label", "")):
                return f'click "{e["label"]}"'
            if name == "browser_type" and args.get("submit") and RISKY.search(e.get("label", "")):
                return f'type into "{e["label"]}" and press Enter'
        if name == "browser_click_at":
            label = browser.label_at(int(args["x"]), int(args["y"]))
            if RISKY.search(label):
                return f'click "{label}" at ({args["x"]}, {args["y"]})'
    except Exception:  # noqa: BLE001  (a stale element number is reported by execute())
        return None
    return None


def execute(browser: Browser, name: str, args: Any, screenshot: bool = True) -> Result:
    """Run one tool. Errors come back as text; after an acting tool a fresh view is attached when possible."""
    tool = BY_NAME.get(name)
    if tool is None or tool is DONE:
        known = ", ".join(t.name for t in TOOLS)
        return Result(f"ERROR: there is no tool called {name!r}. Tools: {known}, done", error=True)
    try:
        a = coerce(tool, args)
    except BrowserError as e:
        return Result(f"ERROR: {e}", error=True)
    try:
        if name != "browser_open":
            browser.say(a.get("note") or tool.note)
        line = tool.run(browser, a)
        if name == "browser_open":
            browser.say(a.get("note") or tool.note)
        if not tool.view:
            return Result(line)
        v = browser.look(screenshot=screenshot)
        text = f"{line}\n{v.text}" if line else v.text
        if v.path:
            text += f"\n(screenshot saved at {v.path})"
        return Result(text, v.jpeg or None)
    except Exception as e:  # noqa: BLE001  (BrowserError and Playwright errors alike)
        msg = f"ERROR: {_short(e)}"
        if isinstance(e, BrowserError) and str(e).startswith("blocked:"):
            return Result(msg, error=True)
        try:
            v = browser.look(screenshot=screenshot)
            return Result(f"{msg}\n\n{v.text}", v.jpeg or None, error=True)
        except Exception:  # noqa: BLE001
            return Result(msg, error=True)


def _short(e: Exception) -> str:
    if isinstance(e, BrowserError):
        return str(e)
    s = str(e)
    return s.splitlines()[0][:240] if s else type(e).__name__

"""Configuration: one JSON file (default ~/.llm-in-chrome/config.json) merged over safe defaults.

Older installs used ~/.gemini-in-chrome and GEMINI_IN_CHROME_* variables. Both are still read, so upgrading keeps
working; new names win when both exist.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlparse


def env(name: str, default: str | None = None) -> str | None:
    """LLM_IN_CHROME_<name>, falling back to the old GEMINI_IN_CHROME_<name>."""
    return os.environ.get(f"LLM_IN_CHROME_{name}") or os.environ.get(f"GEMINI_IN_CHROME_{name}") or default


def _home() -> Path:
    if env("HOME"):
        return Path(env("HOME"))
    new, old = Path.home() / ".llm-in-chrome", Path.home() / ".gemini-in-chrome"
    return old if old.exists() and not new.exists() else new


HOME = _home()

DEFAULTS = {
    # "auto"   = attach to YOUR running Chrome (turn on chrome://inspect/#remote-debugging, Chrome 144+)
    # "launch" = start a separate Chrome with its own profile (works with any Chrome; sign in once)
    # "http://127.0.0.1:9222" = attach to a Chrome you started with --remote-debugging-port
    "connect": "auto",
    "user_data_dir": "",                       # auto mode: override where Chrome keeps DevToolsActivePort
    "chrome_path": "",                         # launch mode: empty = auto-detect
    "launch_profile": str(HOME / "profile"),
    "debug_port": 9222,                        # launch mode
    "viewport": [1280, 800],                   # launch mode only; null = real window size (your own Chrome always keeps its size)
    # The agent can only open and stay on these sites (a host also matches its subdomains). "*" = anything.
    "allowed_hosts": ["example.com", "wikipedia.org", "github.com", "google.com", "youtube.com", "duckduckgo.com"],
    "allow_file_urls": False,
    # browser_upload may only send files from inside these folders
    "upload_dirs": [],
    "focus_tab": "never",                      # "never" = work in a background tab, "always" = pull it to the front
    "agent_name": "LLM",                       # text on the cursor, badge and tab title ("run" uses the model name)
    "colors": ["#22d3ee", "#818cf8", "#c084fc", "#f472b6", "#34d399"],
    "overlay": True,                           # glow, cursor, badge, tab marker (numbered boxes stay on)
    "max_elements": 120,
    "screenshot_quality": 65,
    "save_screenshots": True,
    # ---- the built-in agent loop (llm-in-chrome run): any OpenAI-compatible server, local or hosted
    "provider": "ollama",                      # ollama | lmstudio | llamacpp | vllm | openai | openrouter | custom
    "model": "",                               # empty = the first model the server lists
    "base_url": "",                            # empty = the provider's default
    "vision": "auto",                          # "auto" = send screenshots, fall back to text if refused; true | false
    "tool_mode": "auto",                       # "auto" = native tool calls, fall back to JSON; "tools" | "json"
    "max_steps": 25,
    "confirm": "risky",                        # ask before risky actions: "risky" | "always" | "never"
    "temperature": 0.2,
    "request_timeout": 180,
}


def config_path() -> Path:
    return Path(env("CONFIG") or HOME / "config.json")


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    p = config_path()
    if p.exists():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    hosts = env("HOSTS")                                  # convenience: comma separated, replaces the list
    if hosts:
        cfg["allowed_hosts"] = [h.strip() for h in hosts.split(",") if h.strip()]
    return cfg


def save(cfg: dict) -> Path:
    """Write only the keys that differ from the defaults, so upgrades keep picking up new defaults."""
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({k: v for k, v in cfg.items() if DEFAULTS.get(k) != v}, indent=2) + "\n", encoding="utf-8")
    return p


def normalize_host(value: str) -> str:
    value = value.strip().lower()
    if value == "*":
        return value
    host = urlparse(value if "//" in value else "//" + value).hostname or value
    return host.removeprefix("www.")


def host_allowed(cfg: dict, url: str) -> bool:
    if url == "about:blank":
        return True
    u = urlparse(url)
    if u.scheme == "file":
        return bool(cfg["allow_file_urls"])
    if u.scheme not in ("http", "https"):
        return False
    host = (u.hostname or "").removeprefix("www.")
    return any(h == "*" or host == h or host.endswith("." + h) for h in cfg["allowed_hosts"])

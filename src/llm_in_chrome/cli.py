"""llm-in-chrome command line."""
import argparse
import json
import os
import shutil
import socket
import sys

from . import __version__, config
from .browser import BrowserError, devtools_endpoint, find_chrome, launch_chrome

HELP = """llm-in-chrome: let any LLM use your Chrome, local (Ollama, LM Studio, ...) or hosted, with or without MCP.

  run "<task>" [--provider P] [--model M]     let a model do a task in your Chrome (built-in agent loop, no MCP needed)
  providers                                   list the model servers it knows and which ones are running
  install [--client agy|print] [--no-allow]   register the MCP tools with agy (or print the config for other clients)
  doctor                                      check that everything is ready
  allow <site...>                             let the agent use these sites (e.g. allow youtube.com), "*" = any site
  deny <site...>                              remove sites from the allow-list
  config                                      show the effective settings and where the config file lives
  set <key> <json-value>                      change a setting, e.g. set upload_dirs '["C:/clips"]'
  launch                                      start the separate Chrome profile (connect="launch") to sign in once
  serve                                       run the MCP server on stdio (agents start this themselves)
"""


def _snippet() -> dict:
    return {"command": sys.executable, "args": ["-m", "llm_in_chrome", "serve"]}


def cmd_install(client: str, allow: bool):
    from . import install
    if client == "print":
        print("Add this MCP server to your client's config (name: llm-in-chrome):\n")
        print(json.dumps({"mcpServers": {"llm-in-chrome": _snippet()}}, indent=2))
        print("\nClaude Desktop, Cursor, Gemini CLI (~/.gemini/settings.json), LM Studio (mcp.json) and most other")
        print("clients take the block above as is.")
        print(f'Claude Code: claude mcp add llm-in-chrome -- "{sys.executable}" -m llm_in_chrome serve')
        print("\nNo MCP client? Use the built-in agent instead: llm-in-chrome run \"<task>\" --provider ollama")
        return 0
    return install.install_agy(allow)


def cmd_providers() -> int:
    from . import providers
    cfg = config.load()
    print("Model servers (any OpenAI-compatible /v1 endpoint works; pick one with --provider or --base-url):\n")
    for name, (url, key_var) in providers.PRESETS.items():
        if not url:
            print(f"  {name:<11} --base-url <your server>/v1" + (f"   key: ${key_var}" if key_var else ""))
            continue
        status = "hosted, not checked"
        if providers.is_local(url):
            client = providers.OpenAICompatible(url, timeout=2)
            try:
                models = client.list_models()
                status = f"running: {', '.join(models[:6]) or 'no models loaded'}" + (" ..." if len(models) > 6 else "")
            except providers.ProviderError:
                status = "not running"
        elif key_var and not os.environ.get(key_var):
            status = f"needs ${key_var}"
        mark = "*" if name == cfg["provider"] else " "
        print(f"{mark} {name:<11} {url:<32} {status}")
    print("\n* = the default (change it with: llm-in-chrome set provider lmstudio)")
    return 0


def cmd_run(a) -> int:
    from . import providers
    from .agent import Agent
    from .browser import Browser

    cfg = config.load()
    if a.max_steps:
        cfg["max_steps"] = a.max_steps
    if a.vision is not None:
        cfg["vision"] = a.vision
    if a.mode:
        cfg["tool_mode"] = a.mode
    if a.yes:
        cfg["confirm"] = "never"
    try:
        client = providers.make(cfg, a.provider, a.model, a.base_url)
        model = client.ensure_model()
    except providers.ProviderError as e:
        print(f"Model server: {e}\nSee which servers are running with: llm-in-chrome providers", file=sys.stderr)
        return 2
    if not providers.is_local(client.base_url):
        print(f"Note: {client.base_url} is not on this computer. Screenshots and text of the pages the agent visits "
              "(including signed-in pages) are sent there.", file=sys.stderr)
    if cfg["agent_name"] == config.DEFAULTS["agent_name"]:
        cfg["agent_name"] = model.split("/")[-1].split(":")[0][:24] or "LLM"

    say = (lambda *x: None) if a.quiet else (lambda *x: print(*x, file=sys.stderr))
    say(f"llm-in-chrome {__version__}: {model} at {client.base_url}")

    def confirm(reason: str) -> bool:
        if not sys.stdin.isatty():
            say(f"  ! needs your OK to {reason}; no terminal to ask in, so it was declined (use --yes to allow)")
            return False
        try:
            return input(f"  ? The agent wants to {reason}. Allow? [y/N] ").strip().lower() in ("y", "yes")
        except EOFError:
            return False

    def on_step(s):
        if s.tool == "done":
            return
        shown = {k: v for k, v in s.args.items() if k != "note"}
        first = s.result.splitlines()[0] if s.result else ""
        say(f"  {s.n:>2}. {s.tool}({json.dumps(shown, ensure_ascii=False)[1:-1]})  {'-> ' + first[:110] if first else ''}")

    def on_text(t):
        if a.verbose:
            say("     model: " + t.replace("\n", " ")[:200])

    browser = Browser(cfg)
    agent = Agent(browser, client, cfg, confirm=confirm, on_step=on_step, on_text=on_text)
    try:
        out = agent.run(a.task, start_url=a.url)
    except providers.ProviderError as e:
        print(f"Model server: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    finally:
        if not a.keep_open:
            browser.close()
    if out.reason != "done":
        say(f"(stopped: {out.reason} after {len(out.steps)} steps)")
    print(out.answer or "(no answer)")
    return 0 if out.finished else 1


def cmd_doctor() -> int:
    cfg = config.load()
    ok = True

    def row(name, good, detail, fatal=True):
        nonlocal ok
        if not good and fatal:
            ok = False
        print(f"  [{'OK' if good else '!!' if fatal else '--'}] {name}: {detail}")

    print(f"llm-in-chrome {__version__} doctor")
    row("python", sys.version_info >= (3, 10), sys.version.split()[0])
    for mod in ("playwright", "mcp"):
        try:
            __import__(mod)
            row(mod, True, "installed")
        except ImportError:
            row(mod, False, "missing (pip install llm-in-chrome)")
    mode = cfg["connect"]
    if mode == "auto":
        try:
            ep = devtools_endpoint(cfg)
            port = int(ep.split(":")[2].split("/")[0])
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass
            row("your Chrome", True, f"remote debugging is on (port {port})")
        except (BrowserError, OSError):
            row("your Chrome", False, "not reachable. Open chrome://inspect/#remote-debugging and tick 'Allow remote "
                "debugging for this browser instance' (Chrome 144+), keep Chrome open. Older Chrome: set connect=launch")
    elif mode == "launch":
        try:
            row("Chrome", True, find_chrome(cfg["chrome_path"]))
        except BrowserError as e:
            row("Chrome", False, str(e))
    else:
        row("endpoint", True, mode)
    hosts = cfg["allowed_hosts"]
    row("allowed sites", bool(hosts), ", ".join(hosts) if hosts else "none (run: llm-in-chrome allow <site>)")
    row("uploads", True, ", ".join(cfg["upload_dirs"]) if cfg["upload_dirs"] else "disabled (set upload_dirs to enable)", False)
    from . import providers
    try:
        client = providers.make(cfg)
        client.timeout = 2
        models = client.list_models()
        row("model server", True, f"{cfg['provider']} at {client.base_url} ({len(models)} models)", False)
    except providers.ProviderError as e:
        row("model server", False, f"{cfg['provider']}: {e} (only needed for 'run')", False)
    agy = shutil.which("agy")
    if agy:
        import subprocess
        out = subprocess.run([agy, "mcp", "list"], capture_output=True, text=True).stdout
        row("agy", "llm-in-chrome" in out, "registered" if "llm-in-chrome" in out
            else "found, but not registered (run: llm-in-chrome install)", False)
    else:
        row("agy", False, "not found (fine if you use another MCP client)", False)
    print("\nAll good." if ok else "\nFix the items marked !!.")
    return 0 if ok else 1


def cmd_allow(sites, remove=False):
    cfg = config.load()
    hosts = list(cfg["allowed_hosts"])
    for s in sites:
        h = config.normalize_host(s)
        if remove and h in hosts:
            hosts.remove(h)
        elif not remove and h not in hosts:
            hosts.append(h)
    cfg["allowed_hosts"] = hosts
    p = config.save(cfg)
    print(f"Allowed sites: {', '.join(hosts) or '(none)'}\n(saved to {p})")
    if "*" in hosts:
        print("Warning: '*' lets the agent open ANY site while you are signed in to your accounts.")


def cmd_set(key, value):
    cfg = config.load()
    if key not in config.DEFAULTS:
        print(f"Unknown setting '{key}'. Known: {', '.join(config.DEFAULTS)}")
        return 1
    try:
        cfg[key] = json.loads(value)
    except json.JSONDecodeError:
        cfg[key] = value
    print(f"{key} = {json.dumps(cfg[key])}\n(saved to {config.save(cfg)})")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="llm-in-chrome", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="let a model do a task in your Chrome")
    r.add_argument("task")
    r.add_argument("--provider", help="ollama, lmstudio, llamacpp, vllm, openai, openrouter or custom")
    r.add_argument("--model", help="model name as the server knows it (default: the config, else the first listed)")
    r.add_argument("--base-url", help="any OpenAI-compatible endpoint, e.g. http://localhost:11434/v1")
    r.add_argument("--url", help="open this page first")
    r.add_argument("--max-steps", type=int)
    v = r.add_mutually_exclusive_group()
    v.add_argument("--vision", dest="vision", action="store_const", const=True, help="always send screenshots")
    v.add_argument("--no-vision", dest="vision", action="store_const", const=False, help="text only (element list)")
    r.add_argument("--mode", choices=["auto", "tools", "json"], help="native tool calls, JSON in text, or auto")
    r.add_argument("--yes", action="store_true", help="do not ask before risky actions (not recommended)")
    r.add_argument("--keep-open", action="store_true", help="leave the agent's tab open afterwards")
    r.add_argument("-v", "--verbose", action="store_true", help="also print what the model says")
    r.add_argument("-q", "--quiet", action="store_true", help="print only the final answer")
    sub.add_parser("providers")
    i = sub.add_parser("install")
    i.add_argument("--client", choices=["agy", "print"], default="agy")
    i.add_argument("--no-allow", action="store_true", help="keep agy's per-tool approval prompts")
    sub.add_parser("doctor")
    sub.add_parser("allow").add_argument("sites", nargs="+")
    sub.add_parser("deny").add_argument("sites", nargs="+")
    sub.add_parser("config")
    s = sub.add_parser("set")
    s.add_argument("key")
    s.add_argument("value")
    sub.add_parser("launch")
    sub.add_parser("serve")
    a = ap.parse_args(argv)

    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "providers":
        return cmd_providers()
    if a.cmd == "serve":
        from .server import main as serve
        serve()
    elif a.cmd == "install":
        return cmd_install(a.client, not a.no_allow)
    elif a.cmd == "doctor":
        return cmd_doctor()
    elif a.cmd in ("allow", "deny"):
        cmd_allow(a.sites, remove=a.cmd == "deny")
    elif a.cmd == "config":
        print(f"config file: {config.config_path()} ({'exists' if config.config_path().exists() else 'not created yet'})")
        print(json.dumps(config.load(), indent=2))
    elif a.cmd == "set":
        return cmd_set(a.key, a.value)
    elif a.cmd == "launch":
        cfg = config.load()
        cfg["connect"] = "launch"
        print(f"Chrome started with its own profile ({launch_chrome(cfg)}). Sign in to the sites you want the agent to use, "
              'then set "connect": "launch" with: llm-in-chrome set connect launch')
    return 0


def legacy_main() -> int:
    """The old `gemini-in-chrome` command: same tool, new name."""
    print("Note: gemini-in-chrome is now llm-in-chrome; the old command still works for now.", file=sys.stderr)
    return main()


if __name__ == "__main__":
    sys.exit(main())

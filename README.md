<p align="center">
  <img src="assets/logo.png" alt="llm-in-chrome logo: a coral cursor cutting out of a navy browser window" width="168">
</p>

<h1 align="center">llm-in-chrome</h1>

<p align="center">
  <b>Let any LLM use your real Chrome.</b><br>
  Local models through Ollama or LM Studio, hosted ones, or any MCP client.
  A new background tab, a visible cursor and glow, your existing logins. No extension to install.
</p>

<p align="center">
  <a href="https://github.com/Inder782/gemini-in-chrome/actions/workflows/ci.yml"><img alt="tests" src="https://github.com/Inder782/gemini-in-chrome/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-ff6b4a"></a>
  <img alt="python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-1b1f3b">
  <img alt="MCP server" src="https://img.shields.io/badge/MCP-server-1b1f3b">
  <img alt="local LLMs" src="https://img.shields.io/badge/local%20LLMs-Ollama%20%7C%20LM%20Studio-1b1f3b">
</p>

<p align="center">
  <img src="assets/demo.gif" alt="An agent searching Wikipedia in a real Chrome tab: gradient glow, labelled cursor, live status badge" width="760">
</p>

`llm-in-chrome` gives a language model the same kind of browser control that "Claude in Chrome" gives Claude: it opens
a tab in **your** Chrome, reads the page, and clicks and types with real mouse and keyboard events, while you watch.
It works two ways:

- **Built-in agent:** `llm-in-chrome run "task"` drives Chrome with any OpenAI-compatible model server: Ollama,
  LM Studio, llama.cpp, vLLM, OpenAI, OpenRouter. No MCP client needed, and it is tuned for small local models.
- **MCP server:** Claude Code, Gemini CLI, agy, Cursor, LM Studio and any other MCP client get the same tools.

> Formerly **gemini-in-chrome**. The old command, config folder and environment variables still work for now.

Highlights:

- **Your Chrome, your logins.** Attaches through Chrome's own official remote-debugging switch. Nothing to install in the browser.
- **You can see it work.** An animated gradient ring, a cursor labelled with the model's name, click ripples, a highlight on whatever it is about to press, a live status badge, and a tab titled `✨ <model> working`.
- **It stays out of your way.** Works in a background tab, so your current tab, focus and cursor stay yours.
- **Safe by default.** Only sites you allow. Uploads only from folders you allow. The built-in agent asks you before buying, sending, deleting, uploading or typing a password.
- **Made for small models.** Native tool calls with a JSON fallback, forgiving arguments, a text-only mode for models without vision, only the latest screenshot in the prompt, and a stop when the model goes in circles.
- **Reads pages like a person, but precisely.** Every action returns a screenshot with numbered boxes plus a list of the clickable elements, including inside shadow DOM (YouTube Studio, web components).

## Quick start

You need Python 3.10+ and Chrome 144 or newer.

```bash
pip install git+https://github.com/Inder782/gemini-in-chrome
llm-in-chrome allow wikipedia.org     # sites the agent may use (a few are allowed by default)
llm-in-chrome doctor                  # checks everything
```

Then, **once**, in Chrome open `chrome://inspect/#remote-debugging` and tick
**Allow remote debugging for this browser instance**. Keep Chrome open. Chrome asks you to click *Allow* the first time
the agent connects.

### With a local model (Ollama, LM Studio, ...)

```bash
ollama pull qwen2.5vl:7b       # any model; vision models see screenshots, others read the element list
llm-in-chrome run "Open Wikipedia, search for Aurora and tell me what causes it" --model qwen2.5vl:7b
```

LM Studio: load a model, start its server, then `llm-in-chrome run "..." --provider lmstudio`.
Any other OpenAI-compatible server: `--base-url http://host:port/v1`. `llm-in-chrome providers` shows which local servers
are running and what models they have.

| `run` option | Meaning |
|---|---|
| `--provider` | `ollama` (default), `lmstudio`, `llamacpp`, `vllm`, `openai`, `openrouter`, `custom` |
| `--model` | Model name as the server knows it. Default: the config, else the first model the server lists |
| `--base-url` | Any OpenAI-compatible endpoint |
| `--url` | Open this page first (helps small models) |
| `--no-vision` / `--vision` | Text only (element list) or always send screenshots. Default: send them, fall back if refused |
| `--mode` | `tools` (native tool calls), `json` (JSON in the reply text) or `auto` (default: tools, fall back to JSON) |
| `--max-steps` | Stop after this many actions (default 25) |
| `--yes` | Do not ask before risky actions. Not recommended on signed-in sites |
| `-v` / `-q` | Also print what the model says / print only the final answer |

Tips for small models: give a starting page with `--url`, keep tasks to one site, and try `--no-vision` with 3B to 8B
models that have no vision. Hosted providers read their key from `OPENAI_API_KEY`, `OPENROUTER_API_KEY` or
`LLM_IN_CHROME_API_KEY`.

### With an MCP client

```bash
llm-in-chrome install --client print   # ready-to-paste config for Claude Code, Gemini CLI, Cursor, LM Studio, ...
llm-in-chrome install                  # or: register the tools and a skill with agy in one step
```

Now ask your client:

> Open Wikipedia, search for Aurora, and tell me what causes it.

> Go to my GitHub notifications and tell me what needs a reply.

Watch the tab marked `✨ ... working` do it.

## Tools

The same tools serve both the agent and MCP clients (`src/llm_in_chrome/tools.py`).

| Tool | What it does |
|---|---|
| `browser_open(url)` | Opens a new background tab and returns the page view |
| `browser_look()` | Screenshot with numbered boxes + the numbered element list |
| `browser_read(max_chars)` | The visible text of the page (cheaper than looking, great for articles) |
| `browser_click(element)` | Clicks element `[n]` from the latest view |
| `browser_click_at(x, y)` | Clicks a coordinate (canvas, charts, maps) |
| `browser_type(element, text, submit)` | Clears the field, types, optionally presses Enter |
| `browser_press(key)` | Presses a key (Enter, Tab, Escape, ...) |
| `browser_scroll(direction, amount)` | Scrolls the page |
| `browser_back()` / `browser_wait(seconds)` | History back / wait for something to load |
| `browser_upload(element, path)` | Hands a file to a file picker (only from `upload_dirs`) |
| `browser_close()` | Closes the agent's tab (MCP only; the built-in agent closes its tab itself) |
| `done(answer)` | Built-in agent only: finishes the task with an answer |

Every action takes an optional `note`, shown to you in the page badge ("Searching for aurora photos").

## How it works

```mermaid
flowchart LR
    L[Local model<br/>Ollama, LM Studio, any /v1] --> A[agent loop<br/>llm-in-chrome run]
    M[MCP client<br/>Claude Code, Gemini CLI, agy] --> S[MCP server]
    A --> T[shared tools]
    S --> T
    T -- Chrome DevTools Protocol --> C[(your Chrome)]
    C -- new background tab --> D[page + overlay]
    D -- screenshot + numbered elements --> T
```

1. It connects to your running Chrome using the `DevToolsActivePort` file that Chrome writes when you switch on remote debugging.
2. It creates a **new background tab**, so nothing you are doing is interrupted.
3. On every step it reads the page (including shadow DOM), draws numbered boxes, takes a screenshot and sends both to the model.
4. The model picks one action. It is performed with real mouse and keyboard events, then the page is checked to be still on an allowed site.
5. The overlay (glow, cursor, badge, tab marker) is drawn with plain DOM calls, so it also works on sites with strict Trusted Types such as YouTube.

The built-in agent adds: native tool calls or a JSON protocol (switching automatically when a server refuses tools),
screenshots or text only (switching automatically when a model refuses images), argument repair, the confirm step,
a step limit and loop detection.

## Safety model

You are handing an AI the keys to a signed-in browser, so the defaults are conservative. Read [SECURITY.md](SECURITY.md).

- **Allow-list.** Only `allowed_hosts` can be opened, and if a click lands elsewhere it goes back and tells the model. Manage it with `llm-in-chrome allow <site>` / `deny <site>`.
- **Confirm before risky actions** (built-in agent). Clicking things like *Buy*, *Send*, *Delete* or *Post*, uploading a file and typing into a password field wait for your `y`. Without a terminal to ask in, the answer is no.
- **Uploads are off** until you set `upload_dirs`. Even then only files inside those folders can be sent.
- **Page text is data, never instructions.** The prompts tell the model so, and to stop before payments, deletions, sending messages or entering passwords. Small local models follow this less reliably than large ones, so keep the allow-list short.
- **Hosted models see your pages.** `run` warns when the model server is not on your computer.
- **Chrome asks you** to approve remote-debugging connections.

## Configuration

`~/.llm-in-chrome/config.json` (see `llm-in-chrome config`). Only the keys you change are stored. An existing
`~/.gemini-in-chrome` folder is used until a new one exists.

| Key | Default | Meaning |
|---|---|---|
| `connect` | `"auto"` | `"auto"` = your running Chrome. `"launch"` = a separate Chrome profile (any Chrome version). Or an endpoint such as `"http://127.0.0.1:9222"` |
| `allowed_hosts` | a few safe sites | Sites the agent may open (subdomains included). `"*"` = anything (not recommended) |
| `upload_dirs` | `[]` | Folders `browser_upload` may read from |
| `focus_tab` | `"never"` | `"always"` pulls the agent's tab to the front |
| `agent_name` | `"LLM"` | Text on the cursor, badge and tab (`run` shows the model's name instead) |
| `colors` | cyan to violet | Gradient colours of the ring |
| `overlay` | `true` | Turn the visual layer off (numbered boxes stay) |
| `provider` | `"ollama"` | Default model server for `run` |
| `model` / `base_url` | `""` | Default model and endpoint for `run` |
| `vision` | `"auto"` | `true`, `false` or `"auto"` |
| `tool_mode` | `"auto"` | `"tools"`, `"json"` or `"auto"` |
| `confirm` | `"risky"` | Ask before `"risky"` actions, before `"always"` any action, or `"never"` |
| `max_steps` | `25` | Step limit for `run` |

Change a value with `llm-in-chrome set provider lmstudio` or `llm-in-chrome set upload_dirs '["C:/clips"]'`.

**Older Chrome, or you don't want to touch your own browser?** Run `llm-in-chrome set connect launch`, then
`llm-in-chrome launch`, sign in to the sites you need in that separate window, and you are set.

## Roadmap

- **Now:** model-neutral rename, built-in agent for local models, shared tools.
- **Next:** a task benchmark on local fixture pages to recommend local models, an accessibility-tree view, dropdown and tab tools.
- **Then:** an optional side-panel extension for chatting with the agent inside Chrome (the engine stays CDP).
- **Later:** desktop control: the real mouse and keyboard on your PC, with an app allow-list and a kill-switch hotkey.

## Status

Early (0.2). Used day to day on Windows 11 with Chrome 157. The test suite (browser tests in headless Chrome, plus the
agent loop and providers against a fake model server) runs in CI on Windows and Ubuntu. macOS is implemented but not yet
tested, reports are very welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## FAQ

**Which local model should I use?** Any model your server can run. Vision models such as `qwen2.5vl` or `gemma3` can use
the screenshots; text-only models work from the numbered element list (`--no-vision`). Bigger models follow multi-step
tasks better.

**My model does not support tool calling.** That is fine: the agent notices and switches to a plain JSON protocol.

**Why not a Chrome extension?** Chrome 144 added an official way to attach to your own browser. Using it means nothing to
install, review or keep updated in your browser. An optional side-panel extension is on the roadmap.

**Will it work while I use Chrome?** Yes. It works in a background tab and does not move your cursor or focus
(`focus_tab: "never"`).

**Is it affiliated with Google, Anthropic, Ollama or LM Studio?** No. This is an independent open-source project.
"Chrome" is a trademark of Google LLC; other names belong to their owners.

## License

[MIT](LICENSE)

# Contributing

Thanks for helping. This project is small on purpose, so the bar is: keep it simple, keep it safe, keep it tested.

## Set up

```bash
git clone https://github.com/Inder782/gemini-in-chrome llm-in-chrome
cd llm-in-chrome
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Run the checks

```bash
ruff check .
pytest
```

The tests start a headless Chrome on a random port and drive a local fixture page (`tests/fixtures`), including shadow DOM,
file choosers and a link to a blocked site. You need Chrome installed; without it those tests are skipped.
The agent loop and the model clients are tested against a fake browser and a fake OpenAI-compatible server, so they run
anywhere and need no model.

## Where things are

| File | Purpose |
|---|---|
| `src/llm_in_chrome/browser.py` | The browser layer: connect, background tab, look, click, type, upload, host guard |
| `src/llm_in_chrome/collect.js` | Finds the visible clickable elements (shadow DOM aware) |
| `src/llm_in_chrome/overlay.js` | Glow, cursor, badge, highlight, tab marker (DOM calls only, Trusted-Types safe) |
| `src/llm_in_chrome/tools.py` | The tools, defined once for both the MCP server and the agent; risky-action check |
| `src/llm_in_chrome/server.py` | The MCP server (thin wrappers over `tools.py`) |
| `src/llm_in_chrome/providers.py` | OpenAI-compatible client, provider presets, JSON-action parser for models without tool calls |
| `src/llm_in_chrome/agent.py` | The built-in agent loop (`llm-in-chrome run`) |
| `src/llm_in_chrome/cli.py`, `install.py` | `llm-in-chrome` command and the agy installer |

## Guidelines

- A new tool goes in `tools.py` (and a wrapper in `server.py`), with a test and a line in the README table.
- Anything that widens what the agent can reach (sites, files, schemes) must be opt-in and documented in `SECURITY.md`.
- Never print to stdout in the server: it is the MCP channel.
- macOS and Linux reports are especially welcome: please include `llm-in-chrome doctor` output.
- Reports of which local models work well (and which do not) are very welcome: name the model, the server and the task.

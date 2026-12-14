# Changelog

## 0.2.0

Renamed from **gemini-in-chrome** to **llm-in-chrome**, and opened up to any model.

- New built-in agent: `llm-in-chrome run "task"` drives Chrome with any OpenAI-compatible server: Ollama, LM Studio,
  llama.cpp, vLLM, OpenAI, OpenRouter or a custom `--base-url`. No MCP client needed.
- Built for small local models: native tool calls with an automatic fallback to a JSON protocol, forgiving arguments,
  a text-only mode (`--no-vision`) with an automatic fallback when a model refuses images, only the newest screenshot in
  the prompt, older page views shortened, and a stop when the same failing action repeats.
- Safety for the agent: asks before risky clicks (buy, send, delete, post, ...), uploads and typing into password
  fields; step limit; warning when the model server is not on this computer.
- `llm-in-chrome providers` lists the known servers and which local ones are running; `doctor` checks the model server.
- Tools are now defined once in `tools.py` and shared by the MCP server and the agent.
- Overlay: neutral colours, and the cursor and tab show the model's name during `run`.
- Compatibility: the `gemini-in-chrome` command, the `~/.gemini-in-chrome` folder and `GEMINI_IN_CHROME_*` variables
  still work. The Python module is now `llm_in_chrome`.

## 0.1.0

First release.

- MCP server with 12 browser tools: open, look, read, click, click_at, type, press, scroll, back, wait, upload, close.
- Attaches to your running Chrome (Chrome 144+ remote debugging), or launches a separate profile.
- Background tab, animated gradient glow, labelled cursor, click ripples, target highlight, status badge, marked tab title.
- Numbered-element view with shadow DOM support, plus a screenshot with the same numbers drawn on it.
- Safety: site allow-list with a check after every action, uploads off by default, non-web schemes blocked.
- `gemini-in-chrome install | doctor | allow | deny | config | set | launch | serve`.
- agy skill and one-command registration.

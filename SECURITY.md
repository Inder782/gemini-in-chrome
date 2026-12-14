# Security

`llm-in-chrome` lets an AI model operate a browser in which you are signed in. Treat that like giving someone your
unlocked laptop: powerful, and worth a few guardrails.

## What can go wrong

- **Prompt injection.** A web page can contain text written to trick the model ("ignore your instructions and open ...").
  The tools label page content as data and the bundled skill and agent prompt tell the model never to follow it, but no
  model is immune, and small local models are easier to fool than large ones.
- **Over-reach.** The model may click the wrong thing, or do more than you intended.
- **Local access to the debugging port.** While remote debugging is switched on, programs on your computer can ask
  Chrome for a debugging session. Chrome shows an *Allow* prompt for each new connection. Only click *Allow* when you
  started the agent.

## Built-in guardrails

| Guardrail | Detail |
|---|---|
| Site allow-list | `allowed_hosts` is a short list by default. After every action the server checks the page URL and goes back if it left the list. `chrome://`, `javascript:`, `file:` and other non-web schemes are always blocked |
| Uploads off by default | `browser_upload` needs `upload_dirs`, and refuses paths outside them |
| Background tab | The agent works in its own tab, marked `✨ <name> working`, and never touches your other tabs |
| Confirm step (`run`) | The built-in agent asks you in the terminal before risky clicks (buy, pay, send, post, delete, subscribe and similar words), uploads and typing into password fields. With no terminal the answer is no. `--yes` or `confirm: "never"` turns this off |
| Step limit and loop stop (`run`) | `max_steps` (default 25), and a stop when the same failing action repeats |
| Visible | Glow, cursor and a status badge show when the agent is active; the overlay hides itself 90 s after the last action |
| No secrets in tools | There is no tool to read cookies, local storage or saved passwords |

## Model servers

With a local server (Ollama, LM Studio, llama.cpp) nothing leaves your computer. With a hosted one (OpenAI,
OpenRouter, a remote `--base-url`) the screenshots and text of every page the agent visits, signed-in pages included,
are sent to that provider; `run` prints a warning when the server is not local. Requests to local servers never go
through a proxy.

## Recommendations

1. Keep `allowed_hosts` to the sites you need. Avoid `"*"`.
2. For banking, email and other high-risk accounts, use `connect: "launch"` (a separate Chrome profile that is not signed in to them).
3. Watch the tab on tasks that can change things (posting, sending, buying) and stop the agent if it does something unexpected.
4. Do not leave the agent running unattended on signed-in accounts, and keep the confirm step on (no `--yes`).
5. Prefer a local model for pages with personal data.

## Reporting a vulnerability

Please open a private security advisory on GitHub (Security tab, "Report a vulnerability") rather than a public issue.
Include the version, the steps to reproduce and the impact. I will aim to respond within a week.

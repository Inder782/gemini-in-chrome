import json

from fakes import FakeBrowser, ScriptedModel, call, text

from llm_in_chrome.agent import Agent
from llm_in_chrome.providers import ImagesUnsupported, ToolsUnsupported

CFG = {"max_steps": 10, "confirm": "risky", "vision": "auto", "tool_mode": "auto", "upload_dirs": []}


def agent(model, ask=None, **cfg):
    b = FakeBrowser()
    return Agent(b, model, {**CFG, **cfg}, confirm=ask), b


def images(messages):
    return sum(1 for m in messages if isinstance(m.get("content"), list)
               for p in m["content"] if p.get("type") == "image_url")


def test_native_tool_calls_to_done():
    model = ScriptedModel(call("browser_open", url="https://shop.example"),
                          call("browser_type", element=1, text="lamp", submit=True),
                          call("done", answer="The lamp costs 12 euros."))
    a, b = agent(model)
    out = a.run("Find the lamp price")
    assert out.finished and out.reason == "done" and out.answer == "The lamp costs 12 euros."
    assert b.calls == [("open", "https://shop.example"), ("type", 1, "lamp", True)]
    names = {t["function"]["name"] for t in model.requests[0][1]}
    assert {"browser_open", "done"} <= names and "browser_close" not in names and "browser_upload" not in names
    last = model.requests[-1][0]
    assert any(m["role"] == "tool" and "PAGE: Shop" in m["content"] for m in last)


def test_only_the_latest_screenshot_is_sent():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("browser_scroll"),
                          call("browser_scroll", direction="up"), call("done", answer="ok"))
    a, _ = agent(model)
    a.run("look around")
    assert [images(req[0]) for req in model.requests] == [0, 1, 1, 1]


def test_text_only_mode_sends_no_images():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("done", answer="ok"))
    a, _ = agent(model, vision=False)
    a.run("x")
    assert images(model.requests[-1][0]) == 0
    assert "screenshot" not in model.requests[0][0][0]["content"].split("Rules")[0]


def test_falls_back_to_json_when_tools_are_refused():
    model = ScriptedModel(ToolsUnsupported("no tools"),
                          text('{"tool": "browser_open", "args": {"url": "https://shop.example"}}'),
                          text('Done! ```json\n{"tool": "done", "args": {"answer": "found it"}}\n```'))
    a, b = agent(model)
    out = a.run("x")
    assert out.answer == "found it" and b.calls == [("open", "https://shop.example")]
    assert model.requests[1][1] is None and '{"tool": "<tool name>"' in model.requests[1][0][0]["content"]
    assert any(m["role"] == "user" and str(m["content"]).startswith("RESULT") or isinstance(m["content"], list)
               for m in model.requests[2][0])


def test_falls_back_to_text_only_when_images_are_refused():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), ImagesUnsupported("no images"),
                          call("done", answer="ok"))
    a, _ = agent(model)
    assert a.run("x").finished
    assert images(model.requests[-1][0]) == 0 and a.vision is False


def test_tool_call_written_as_text_still_works():
    model = ScriptedModel(text('{"tool": "browser_open", "args": {"url": "https://shop.example"}}'),
                          call("done", answer="ok"))
    a, b = agent(model)
    assert a.run("x").finished and b.calls == [("open", "https://shop.example")]


def test_risky_click_needs_ok_and_a_no_is_reported_to_the_model():
    asked = []
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("browser_click", element=3),
                          call("done", answer="I did not buy it."))
    a, b = agent(model, ask=lambda reason: asked.append(reason) or False)
    out = a.run("buy the lamp")
    assert asked == ['click "Buy now"'] and ("click", 3) not in b.calls
    assert any("the user declined" in str(m.get("content")) for m in model.requests[-1][0])
    assert out.finished


def test_risky_click_goes_ahead_after_yes_and_never_mode_skips_asking():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("browser_click", element=3),
                          call("done", answer="bought"))
    a, b = agent(model, ask=lambda reason: True)
    a.run("buy")
    assert ("click", 3) in b.calls
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("browser_click", element=3),
                          call("done", answer="bought"))
    a, b = agent(model, ask=lambda reason: 1 / 0, confirm="never")
    a.run("buy")
    assert ("click", 3) in b.calls


def test_without_a_way_to_ask_risky_actions_are_declined():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("browser_type", element=4, text="pw"),
                          call("done", answer="stopped"))
    a, b = agent(model)
    a.run("log in")
    assert not any(c[0] == "type" for c in b.calls)


def test_repeating_a_failing_action_stops():
    model = ScriptedModel(*[call("browser_click", element=99)] * 5)
    a, _ = agent(model)
    out = a.run("x", start_url="https://shop.example")
    assert out.reason == "stuck" and len(out.steps) == 4      # the start page + 3 failures


def test_step_limit():
    model = ScriptedModel(*[call("browser_scroll")] * 20)
    a, _ = agent(model, max_steps=3)
    out = a.run("x", start_url="https://shop.example")
    assert out.reason == "step limit" and not out.finished


def test_plain_text_twice_ends_with_that_text():
    model = ScriptedModel(text("Paris is the capital."), text("Paris is the capital of France."))
    a, _ = agent(model)
    out = a.run("capital of France?")
    assert out.reason == "no action" and out.answer == "Paris is the capital of France."
    assert "Reply with one tool call" in model.requests[1][0][-1]["content"]


def test_bad_arguments_come_back_as_an_error_the_model_can_fix():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("browser_click", element="the button"),
                          call("browser_click", element=2), call("done", answer="ok"))
    a, b = agent(model)
    out = a.run("x")
    assert out.steps[1].error and "should be a integer" in out.steps[1].result
    assert ("click", 2) in b.calls


def test_old_observations_are_shortened():
    model = ScriptedModel(call("browser_open", url="https://shop.example"),
                          *[call("browser_scroll", amount=100 + i) for i in range(6)], call("done", answer="ok"))
    a, b = agent(model)
    b.look = (lambda orig: lambda screenshot=True: type(orig(screenshot))(orig(screenshot).text + "\n" + "x" * 2000,
                                                                          orig(screenshot).jpeg, None))(b.look)
    a.run("x")
    tool_msgs = [m for m in model.requests[-1][0] if m["role"] == "tool"]
    assert len(tool_msgs) == 7
    assert all(len(m["content"]) < 500 for m in tool_msgs[:-3]) and all(len(m["content"]) > 2000 for m in tool_msgs[-3:])


def test_history_is_valid_openai_shape():
    model = ScriptedModel(call("browser_open", url="https://shop.example"), call("done", answer="ok"))
    a, _ = agent(model)
    a.run("x")
    msgs = model.requests[-1][0]
    assert msgs[0]["role"] == "system" and msgs[1]["role"] == "user"
    tc = next(m for m in msgs if m.get("tool_calls"))
    assert json.loads(tc["tool_calls"][0]["function"]["arguments"]) == {"url": "https://shop.example"}
    assert msgs[msgs.index(tc) + 1] == {"role": "tool", "tool_call_id": tc["tool_calls"][0]["id"],
                                        "content": msgs[msgs.index(tc) + 1]["content"]}


def test_end_to_end_over_http_with_a_model_that_lacks_tool_support():
    """A real HTTP round trip: the server refuses `tools` (like a small Ollama model), the agent switches to JSON."""
    from test_providers import FakeServer

    from llm_in_chrome import providers
    replies = iter(['{"tool": "browser_open", "args": {"url": "https://shop.example"}}',
                    '{"tool": "done", "args": {"answer": "12 euros"}}'])

    def answer(body):
        if body.get("tools"):
            return 400, {"error": {"message": "gemma2:2b does not support tools"}}
        return 200, {"choices": [{"message": {"role": "assistant", "content": next(replies)}}]}

    server = FakeServer()
    server.answer = answer
    try:
        a, b = agent(providers.OpenAICompatible(server.url, "gemma2:2b"))
        out = a.run("price?")
    finally:
        server.srv.shutdown()
    assert out.answer == "12 euros" and b.calls == [("open", "https://shop.example")]
    sent = [r[3] for r in server.requests if r[0] == "POST"]
    assert "tools" in sent[0] and "tools" not in sent[1] and "tools" not in sent[2]
    assert any(p.get("type") == "image_url" for m in sent[2]["messages"] if isinstance(m["content"], list)
               for p in m["content"])

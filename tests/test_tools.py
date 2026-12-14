import pytest
from fakes import FakeBrowser

from llm_in_chrome import tools
from llm_in_chrome.browser import BrowserError


def test_every_tool_has_a_valid_schema():
    for t in tools.TOOLS + [tools.DONE]:
        s = t.schema()["function"]
        assert s["name"] == t.name and s["description"]
        assert set(s["parameters"]["required"]) <= set(s["parameters"]["properties"])


@pytest.mark.parametrize("raw,expected", [
    ({"element": "12"}, {"element": 12}),
    ({"element": "[12]"}, {"element": 12}),
    ({"element": 12.0, "note": 5}, {"element": 12, "note": "5"}),
    ('{"element": 3}', {"element": 3}),
    ({"element": 1, "made_up": True}, {"element": 1}),
])
def test_coerce_forgives_small_model_arguments(raw, expected):
    assert tools.coerce(tools.BY_NAME["browser_click"], raw) == expected


def test_coerce_booleans_and_errors():
    t = tools.BY_NAME["browser_type"]
    assert tools.coerce(t, {"element": 1, "text": "x", "submit": "true"})["submit"] is True
    with pytest.raises(BrowserError, match="needs text"):
        tools.coerce(t, {"element": 1})
    with pytest.raises(BrowserError, match="should be a integer"):
        tools.coerce(t, {"element": "the search box", "text": "x"})
    with pytest.raises(BrowserError, match="not valid JSON"):
        tools.coerce(t, "{element: ")


def test_execute_returns_view_and_note():
    b = FakeBrowser()
    r = tools.execute(b, "browser_open", {"url": "https://shop.example", "note": "Opening the shop"})
    assert not r.error and r.image and "PAGE: Shop" in r.text
    assert b.notes[-1] == "Opening the shop"
    r = tools.execute(b, "browser_click", {"element": 2})
    assert r.text.startswith('clicked [2] "Go"') and ("click", 2) in b.calls


def test_execute_text_only_has_no_image():
    b = FakeBrowser()
    r = tools.execute(b, "browser_open", {"url": "https://shop.example"}, screenshot=False)
    assert r.image is None and "[1]" in r.text


def test_execute_errors_are_text_with_a_fresh_view():
    b = FakeBrowser()
    assert "no tab open" in tools.execute(b, "browser_click", {"element": 1}).text
    tools.execute(b, "browser_open", {"url": "https://shop.example"})
    r = tools.execute(b, "browser_click", {"element": 99})
    assert r.error and "latest list" in r.text and "PAGE: Shop" in r.text
    r = tools.execute(b, "browser_fly", {})
    assert r.error and "no tool called" in r.text


def test_blocked_error_returns_no_view():
    b = FakeBrowser()
    b.blocked.add("evil")
    r = tools.execute(b, "browser_open", {"url": "https://evil.example"})
    assert r.error and r.text.startswith("ERROR: blocked:") and r.image is None


def test_read_has_no_view():
    b = FakeBrowser()
    tools.execute(b, "browser_open", {"url": "https://shop.example"})
    r = tools.execute(b, "browser_read", {"max_chars": "20"})
    assert r.text == "Welcome to the shop." and r.image is None


@pytest.mark.parametrize("name,args,risky", [
    ("browser_click", {"element": 3}, True),          # "Buy now"
    ("browser_click", {"element": 2}, False),         # "Go"
    ("browser_type", {"element": 4, "text": "x"}, True),       # password field
    ("browser_type", {"element": 1, "text": "x", "submit": True}, False),
    ("browser_upload", {"element": 1, "path": "a.txt"}, True),
    ("browser_click_at", {"x": 50, "y": 50}, True),    # lands on "Buy now"
    ("browser_click_at", {"x": 5, "y": 5}, False),
    ("browser_scroll", {}, False),
    ("browser_click", {"element": 99}, False),        # stale number: execute() reports it
])
def test_risk(name, args, risky):
    assert (tools.risk(FakeBrowser(), name, args) is not None) is risky


@pytest.mark.parametrize("label,risky", [
    ("Place order", True), ("Send", True), ("Delete repository", True), ("Subscribe", True),
    ("Search", False), ("Next page", False), ("Sender details", False), ("Ordering tips", False),
])
def test_risky_words(label, risky):
    assert bool(tools.RISKY.search(label)) is risky

"""Rights per access token in Frieda's panel: switches per area, new tokens read-only, deleted tokens forgotten."""

from __future__ import annotations

import pytest

CLAUDE = "tok-claude-0001"  # the mock's token id, not a secret


def test_the_rights_of_each_token(open_panel) -> None:
    panel = open_panel("frieda")
    rows = panel.js(
        "return [...root.querySelectorAll('.acclist li.acc')].map((li) => [li.querySelector('.nm').textContent, li.querySelector('.badge').textContent,"
        " [...li.querySelectorAll('input[data-scope]')].filter((i) => i.checked).map((i) => i.dataset.scope)]);"
    )
    assert rows[0] == ["Claude Desktop", "Alles erlaubt", ["mail", "send", "calendar", "contacts", "notes", "delete"]]
    assert rows[1] == ["Kurzbefehle iPhone", "Eingeschränkt", ["calendar"]]
    assert rows[2][0] == "Gelöschtes Token"
    # taking sending away from Claude
    # by keyboard (Safari does not focus a checkbox on a mouse click)
    panel.js('root.querySelector(\'input[data-token="tok-claude-0001"][data-scope="send"]\').focus();')
    panel.page.keyboard.press("Space")
    panel.js("await wait(400);")
    call = panel.js("return window.__accessCalls.at(-1);")
    assert call["token_id"] == CLAUDE and "send" not in call["scopes"] and "delete" in call["scopes"]
    assert panel.text(".acclist li.acc:first-child .badge") == "Eingeschränkt"
    focus = panel.js("return [root.activeElement?.dataset.token, root.activeElement?.dataset.scope];")
    assert focus == ["tok-claude-0001", "send"]  # focus kept after the redraw
    # all on again: no limit (null), as for a token never limited
    panel.js('root.querySelector(\'input[data-token="tok-claude-0001"][data-scope="send"]\').click(); await wait(400);')
    assert panel.js("return window.__accessCalls.at(-1).scopes;") is None
    # new tokens read-only, and a deleted token forgotten
    panel.js("root.querySelector('#acc-new-ro').click(); await wait(400);")
    assert panel.js("return window.__accessCalls.at(-1).new_read_only;") is True
    panel.click('[data-action="access-forget"]', 400)
    assert panel.count(".acclist li.acc") == 2


@pytest.mark.parametrize("dark", [False, True])
def test_the_rights_fit_a_phone(open_panel, dark: bool) -> None:
    panel = open_panel("frieda", phone=True, dark=dark)
    assert panel.problems == []
    assert panel.count(".acclist li.acc") == 3
    assert panel.page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1


@pytest.mark.parametrize("phone", [False, True], ids=["desktop", "phone"])
def test_hostile_names_stay_text(open_panel, phone: bool) -> None:
    """Token names (chosen by whoever made the token), client names, subjects and errors: text, nothing runs."""
    panel = open_panel("frieda", "xss=1&approvals=1", phone=phone)
    probe = "return { ran: !!window.__xss, nodes: root.querySelectorAll('[data-xss], script, [onerror], [onload]').length };"
    assert panel.js(probe) == {"ran": False, "nodes": 0}
    assert "<img src=x" in panel.text(".acclist")
    for tab in ("approvals", "activity"):
        panel.js(f"el._layout.setOpt('tabs', 'current', '{tab}'); el._render(); await wait(400);")
        panel.js("root.querySelectorAll('[data-action=\"audit-open\"]').forEach((b) => b.click()); await wait(200);")
        assert panel.js(probe) == {"ran": False, "nodes": 0}, tab

"""Categories of an extension (Frieda Postfach's AI sorting) on mail_search and mail_get (issue #25)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.friedafetch.const import CONF_APP_PASSWORD, CONF_APPLE_ID, DOMAIN, LLM_API_ID
from custom_components.friedafetch.mail import ICloudMail, _uid_ranges

from .conftest import APP_PASSWORD, APPLE_ID

SEARCH = "custom_components.friedafetch.mail.ICloudMail.async_search"
GET = "custom_components.friedafetch.mail.ICloudMail.async_get_message"


def _entry(**options) -> MockConfigEntry:
    return MockConfigEntry(
        minor_version=2,
        domain=DOMAIN,
        title=APPLE_ID,
        unique_id=APPLE_ID,
        data={CONF_APPLE_ID: APPLE_ID, CONF_APP_PASSWORD: APP_PASSWORD},
        options=options,
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    with patch("custom_components.friedafetch.carddav_client.ICloudCardDav.async_search", AsyncMock(return_value=[])):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def _api(hass: HomeAssistant) -> llm.APIInstance:
    ctx = llm.LLMContext(platform="test", context=Context(), language="de", assistant=None, device_id=None)
    return await llm.async_get_api(hass, LLM_API_ID, ctx)


async def _call(api: llm.APIInstance, name: str, **args):
    return await api.async_call_tool(llm.ToolInput(tool_name=name, tool_args=args))


class Categories:
    """What Frieda Postfach registers: the categories and which mails carry them."""

    def __init__(self, known: dict[str, dict[str, Any]], places: dict[str, list[int]], unlocated: int = 0) -> None:
        self.known = known  # message_id -> category
        self.places = places
        self.unlocated = unlocated
        self.located: list[str] = []

    def names(self) -> list[str]:
        return ["Versand", "Belege"]

    def annotate(self, messages: list[dict[str, Any]]) -> None:
        for m in messages:
            if (cat := self.known.get(m.get("message_id"))) is not None:
                m["category"] = dict(cat)

    def locate(self, name: str) -> dict[str, Any]:
        if name.casefold() not in {n.casefold() for n in self.names()}:
            raise ValueError(f"Unknown category '{name}'")
        self.located.append(name)
        return {"places": self.places, "unlocated": self.unlocated}


def _msg(uid: int, mid: str, date: str, box: str = "INBOX") -> dict[str, Any]:
    return {"uid": uid, "mailbox": box, "message_id": mid, "subject": mid, "date": date}


SHIPPING = {"name": "Versand", "source": "ai", "confidence": "high"}


def test_uid_ranges() -> None:
    assert _uid_ranges([9, 3, 4, 5, 5, 12]) == "3:5,9,12"
    assert _uid_ranges([7]) == "7"


async def test_search_limited_to_uids() -> None:
    mail = ICloudMail(
        "u@icloud.com", "pw", from_address="u@icloud.com", imap_host="h", imap_port=993, smtp_host="s", smtp_port=587
    )
    assert await mail.async_search("INBOX", uids=[]) == []  # nothing of the category: no IMAP command
    seen: list[tuple] = []

    async def run(op, *args, **kwargs):
        client = SimpleNamespace(uid_search=AsyncMock(return_value=SimpleNamespace(result="OK", lines=[b"4 5"])))
        mail._select = AsyncMock()  # noqa: SLF001
        mail._fetch_summaries = AsyncMock(return_value=[{"uid": 5}, {"uid": 4}])  # noqa: SLF001
        result = await op(client)
        seen.append(client.uid_search.await_args.args)
        return result

    mail._run = run  # noqa: SLF001
    assert await mail.async_search("INBOX", uids=[4, 5, 6], unseen_only=True) == [{"uid": 5}, {"uid": 4}]
    assert seen == [("UID", "4:6", "UNSEEN")]


async def test_without_extension_no_category(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    await _setup(hass, _entry())
    api = await _api(hass)
    tool = next(t for t in api.tools if t.name == "mail_search")
    assert "category" not in {str(k) for k in tool.parameters.schema}
    with patch(SEARCH, AsyncMock(return_value=[_msg(1, "a", "2026-12-18T10:00+01:00")])):
        result = await _call(api, "mail_search")
    assert result.error is False and "category" not in result.data["messages"][0]


async def test_category_on_messages_and_filter(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry()
    await _setup(hass, entry)
    cats = Categories(
        {"a": SHIPPING, "b": SHIPPING, "c": {"name": "Belege", "source": "correction", "confidence": None}},
        {"INBOX": [1, 3], "Versand": [7]},
        unlocated=2,
    )
    entry.runtime_data.extensions["mail"] = SimpleNamespace(mail_categories=cats)
    api = await _api(hass)
    tool = next(t for t in api.tools if t.name == "mail_search")
    assert "category" in {str(k) for k in tool.parameters.schema}
    assert any("Versand, Belege" in str(getattr(k, "description", "")) for k in tool.parameters.schema)

    # every search: the category where it is known
    found = [_msg(1, "a", "2026-12-18T10:00+01:00"), _msg(2, "x", "2026-12-18T09:00+01:00")]
    with patch(SEARCH, AsyncMock(return_value=found)):
        result = await _call(api, "mail_search")
    assert result.data["messages"][0]["category"] == SHIPPING and "category" not in result.data["messages"][1]

    # the filter: every folder that holds mails of the category, with the other filters, newest first
    inbox = [_msg(3, "c", "2026-12-19T08:00+01:00"), _msg(1, "a", "2026-12-18T10:00+01:00")]
    folder = [_msg(7, "b", "2026-12-19T07:30+00:00", "Versand")]
    search = AsyncMock(side_effect=lambda box, **kw: inbox if box == "INBOX" else folder)
    with patch(SEARCH, search):
        result = await _call(api, "mail_search", category="versand", since="2026-12-17")
    assert result.error is False, result.data
    # "c" was corrected to Belege since: not listed
    assert [m["message_id"] for m in result.data["messages"]] == ["b", "a"]
    assert result.data["mailbox"] == ["INBOX", "Versand"] and result.data["not_located"] == 2
    calls = {c.args[0]: c.kwargs for c in search.await_args_list}
    assert calls["INBOX"]["uids"] == [1, 3] and calls["Versand"]["uids"] == [7]
    assert calls["INBOX"]["since"] is not None

    # one folder only
    with patch(SEARCH, AsyncMock(return_value=folder)) as one:
        result = await _call(api, "mail_search", category="Versand", mailbox="Versand")
    assert result.data["count"] == 1 and one.await_count == 1

    # a folder without mails of the category: no IMAP search at all
    with patch(SEARCH, AsyncMock()) as none:
        result = await _call(api, "mail_search", category="Versand", mailbox="Archive")
    assert result.data["count"] == 0 and none.await_count == 0

    # an unknown category is an error the assistant can read
    result = await _call(api, "mail_search", category="Nope")
    assert result.error is True

    # mail_get carries it too
    with patch(GET, AsyncMock(return_value={**_msg(1, "a", "2026-12-18T10:00+01:00"), "body": "…"})):
        result = await _call(api, "mail_get", uid=1)
    assert result.data["category"] == SHIPPING


async def test_category_errors_never_break_reading(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry()
    await _setup(hass, entry)

    def broken(messages):
        raise RuntimeError("boom")

    def no_names():
        raise RuntimeError("boom")

    cats = SimpleNamespace(names=no_names, annotate=broken, locate=lambda n: {"places": {}})
    entry.runtime_data.extensions["mail"] = SimpleNamespace(mail_categories=cats)
    api = await _api(hass)
    with patch(SEARCH, AsyncMock(return_value=[_msg(1, "a", "2026-12-18T10:00+01:00")])):
        result = await _call(api, "mail_search")
    assert result.error is False and result.data["count"] == 1
    result = await _call(api, "mail_search", category="Versand")
    assert result.error is False and result.data["count"] == 0

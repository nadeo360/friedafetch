"""Providers other than iCloud (Frieda 3.0): setup, servers, safety, tool names, migration."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.friedafetch import build_clients
from custom_components.friedafetch.config_flow import _host_ok, _server_data
from custom_components.friedafetch.const import (
    CONF_APP_PASSWORD,
    CONF_APPLE_ID,
    CONF_ENABLE_CALENDAR,
    CONF_ENABLE_CONTACTS,
    CONF_ENABLE_NOTES,
    CONF_EXPOSE,
    CONF_LEGACY_TOOL_NAMES,
    DOMAIN,
    LLM_API_ID,
)
from custom_components.friedafetch.mail import ICloudMail, MailAuthError
from custom_components.friedafetch.providers import (
    CONF_CALDAV_URL,
    CONF_IMAP_HOST,
    CONF_IMAP_PORT,
    CONF_PROVIDER,
    CONF_SMTP_HOST,
    CONF_SMTP_PORT,
    CONF_SMTP_SECURITY,
    ICLOUD,
    PROVIDERS,
    provider_of,
)
from custom_components.friedafetch.tool_names import CURRENT_NAMES, LEGACY_NAMES, current_name, served_name

GMAIL = "anna.beispiel@gmail.com"
PASSWORD = "abcd efgh ijkl mnop"  # noqa: S105 - test value  # nosec B105


def _context() -> llm.LLMContext:
    return llm.LLMContext(platform="test", context=Context(), language="de", assistant=None, device_id=None)


def _gmail(**options: Any) -> MockConfigEntry:
    return MockConfigEntry(
        minor_version=2,
        domain=DOMAIN,
        title=GMAIL,
        unique_id=GMAIL,
        data={CONF_PROVIDER: "gmail", CONF_APPLE_ID: GMAIL, CONF_APP_PASSWORD: PASSWORD},
        options=options,
    )


@pytest.fixture
def mail_login() -> Any:
    with patch("custom_components.friedafetch.mail.ICloudMail.async_test_login", new_callable=AsyncMock) as mocked:
        yield mocked


async def test_gmail_flow_checks_imap_and_offers_mail_only(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PROVIDER: "gmail"})
    assert result["step_id"] == "login"
    assert result["description_placeholders"]["provider"] == "Gmail"
    with (
        patch("custom_components.friedafetch.caldav_client.ICloudCalDav.async_discover", new_callable=AsyncMock) as dav,
        patch("custom_components.friedafetch.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_APPLE_ID: f" {GMAIL.upper()} ", CONF_APP_PASSWORD: PASSWORD}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PROVIDER] == "gmail"
    assert result["data"][CONF_APPLE_ID] == GMAIL
    # Gmail has no calendar, contacts or notes for Frieda: none switched on, no CalDAV contacted
    assert result["options"][CONF_ENABLE_CALENDAR] is False
    assert result["options"][CONF_ENABLE_CONTACTS] is False
    assert result["options"][CONF_ENABLE_NOTES] is False
    assert dav.await_count == 0
    assert mail_login.await_count == 1


async def test_gmail_flow_refused_password(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PROVIDER: "gmail"})
    with patch(
        "custom_components.friedafetch.mail.ICloudMail.async_test_login",
        new_callable=AsyncMock,
        side_effect=MailAuthError("no"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_APPLE_ID: GMAIL, CONF_APP_PASSWORD: "wrong"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_own_server_only_with_encryption(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PROVIDER: "other"})
    assert result["step_id"] == "server"
    form = {
        CONF_APPLE_ID: "ich@mail.example",
        CONF_APP_PASSWORD: PASSWORD,
        CONF_IMAP_HOST: "https://imap.mail.example",
        CONF_IMAP_PORT: 993,
        CONF_SMTP_HOST: "smtp.mail.example:25",
        CONF_SMTP_PORT: 587,
        CONF_SMTP_SECURITY: "starttls",
        CONF_CALDAV_URL: "http://dav.mail.example/",
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], form)
    assert result["errors"] == {
        CONF_IMAP_HOST: "invalid_host",
        CONF_SMTP_HOST: "invalid_host",
        CONF_CALDAV_URL: "https_only",
    }
    assert mail_login.await_count == 0  # nothing was sent anywhere
    form |= {CONF_IMAP_HOST: "IMAP.mail.example", CONF_SMTP_HOST: "smtp.mail.example"}
    form.pop(CONF_CALDAV_URL)
    with patch("custom_components.friedafetch.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    p = provider_of(result["data"])
    assert (p.imap_host, p.smtp_host, p.smtp_port, p.smtp_security) == (
        "imap.mail.example",
        "smtp.mail.example",
        587,
        "starttls",
    )
    assert p.caldav_url is None


def test_host_check() -> None:
    assert _host_ok("imap.example.com")
    for bad in ("", "imap.example.com:993", "https://imap.example.com", "imap example", "imap/x", "a" * 254):
        assert not _host_ok(bad), bad
    data, errors = _server_data({CONF_IMAP_HOST: "imap.example", CONF_SMTP_HOST: "smtp.example", "smtp_security": "x"})
    assert not errors
    assert data[CONF_SMTP_SECURITY] == "ssl"  # anything unknown: TLS from the first byte


def test_profiles_use_tls_and_known_servers() -> None:
    for pid, p in PROVIDERS.items():
        if pid == "other":
            continue
        assert p.imap_port == 993, pid
        assert p.smtp_security in ("ssl", "starttls"), pid
        for url in (p.caldav_url, p.carddav_url):
            assert url is None or url.startswith("https://"), pid
        assert p.help_url.startswith("https://"), pid
    assert provider_of({}).id == ICLOUD  # entries from before 3.0
    assert provider_of({CONF_PROVIDER: "unknown"}).id == ICLOUD


async def test_gmail_account_offers_only_mail_tools(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    entry = _gmail()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.friedafetch.caldav_client.ICloudCalDav.async_discover", new_callable=AsyncMock
    ) as dav:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert dav.await_count == 0
    api = await llm.async_get_api(hass, LLM_API_ID, _context())
    names = {t.name for t in api.tools}
    assert "mail_search" in names
    assert "mail_send" in names
    assert not any(n.startswith(("calendar_", "contacts_", "notes_")) for n in names)
    assert not any(n.startswith("icloud_") for n in names)
    assert f"{GMAIL} (Gmail: mail)" in api.api_prompt
    # calendar and contacts are missing at the provider, not switched off by an admin
    assert "Disabled by the administrator" not in api.api_prompt


async def test_gmail_smtp_uses_tls_from_the_first_byte(hass: HomeAssistant) -> None:
    entry = _gmail()
    entry.add_to_hass(hass)
    mail = build_clients(hass, entry).mail
    assert (mail._imap_host, mail._smtp_host, mail._smtp_port, mail._smtp_ssl) == (  # noqa: SLF001
        "imap.gmail.com",
        "smtp.gmail.com",
        465,
        True,
    )


async def test_refused_password_stops_all_logins(hass: HomeAssistant) -> None:
    """One refusal: no further login attempt from any connection of the account, and a reauth flow."""
    entry = _gmail()
    entry.add_to_hass(hass)
    clients = build_clients(hass, entry)
    second = clients.mail_factory()  # type: ignore[misc]
    client = AsyncMock()
    client.login.return_value = type("R", (), {"result": "NO", "lines": []})()
    with (
        patch("custom_components.friedafetch.mail.aioimaplib.IMAP4_SSL", return_value=client) as imap,
        patch.object(entry, "async_start_reauth") as reauth,
    ):
        with pytest.raises(MailAuthError):
            await clients.mail.async_test_login()
        assert clients.mail.auth_failed and second.auth_failed
        with pytest.raises(MailAuthError):
            await second.async_test_login()
        assert imap.call_count == 1  # the second connection did not even connect
        reauth.assert_called_once()


async def test_setup_with_refused_password_asks_again(hass: HomeAssistant) -> None:
    entry = _gmail()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.friedafetch.mail.ICloudMail.async_test_login",
        new_callable=AsyncMock,
        side_effect=MailAuthError("no"),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_hidden_account_has_no_tools_for_assistants(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    entry = _gmail(**{CONF_EXPOSE: False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert LLM_API_ID not in [a.id for a in llm.async_get_apis(hass)]
    from custom_components.friedafetch.mcp_http import async_served_tools  # noqa: PLC0415

    assert async_served_tools(hass) == []


async def test_old_accounts_keep_their_tool_names(hass: HomeAssistant) -> None:
    """Migration 1.1 -> 1.2: iCloud, legacy names on; the switch turns them off."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="alt@icloud.com",
        unique_id="alt@icloud.com",
        data={CONF_APPLE_ID: "alt@icloud.com", CONF_APP_PASSWORD: PASSWORD},
        options={},
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.friedafetch.caldav_client.ICloudCalDav.async_discover",
        new_callable=AsyncMock,
        return_value="https://p01-caldav.icloud.com/1/calendars/",
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.minor_version == 2
        assert entry.data[CONF_PROVIDER] == ICLOUD
        assert entry.options[CONF_LEGACY_TOOL_NAMES] is True
        api = await llm.async_get_api(hass, LLM_API_ID, _context())
        names = {t.name for t in api.tools}
        assert {"icloud_search_mail", "icloud_list_calendars", "icloud_create_note"} <= names
        assert "icloud_list_calendars" in api.api_prompt
        assert not any(n.startswith(("mail_", "calendar_")) for n in names)
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_LEGACY_TOOL_NAMES: False})
        await hass.async_block_till_done()
        api = await llm.async_get_api(hass, LLM_API_ID, _context())
        names = {t.name for t in api.tools}
    assert {"mail_search", "calendar_list", "notes_create"} <= names
    assert not any(n.startswith("icloud_") for n in names)


def test_name_maps_are_complete_and_reversible() -> None:
    assert len(LEGACY_NAMES) == len(CURRENT_NAMES)
    for new, old in LEGACY_NAMES.items():
        assert old.startswith("icloud_")
        assert new.split("_", 1)[0] in ("mail", "calendar", "contacts", "notes", "frieda")
        assert served_name(new, True) == old
        assert served_name(new, False) == new
        assert current_name(old) == new
    assert current_name("friedafetch_mail_ai_sort") == "friedafetch_mail_ai_sort"


def test_every_tool_has_a_legacy_name() -> None:
    from custom_components.friedafetch.llm_api import ALL_TOOLS  # noqa: PLC0415

    for cls in ALL_TOOLS:
        assert cls.name in LEGACY_NAMES, cls.name


async def test_older_records_show_the_new_names(hass: HomeAssistant, hass_storage: dict[str, Any]) -> None:
    """Audit log and usage from before 3.0 name the tools icloud_…: read under the new names, counts merged."""
    from custom_components.friedafetch.audit import AuditLog  # noqa: PLC0415
    from custom_components.friedafetch.usage import STORAGE_KEY, UsageStats  # noqa: PLC0415

    hass_storage[f"{DOMAIN}.audit.e1"] = {
        "version": 1,
        "key": f"{DOMAIN}.audit.e1",
        "data": {"entries": [{"tool": "icloud_send_mail"}, {"tool": "friedafetch_mail_ai_sort"}], "seq": 2},
    }
    audit = AuditLog(hass, "e1", GMAIL)
    await audit.async_load()
    assert [e["tool"] for e in audit._entries] == ["mail_send", "friedafetch_mail_ai_sort"]  # noqa: SLF001
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "key": STORAGE_KEY,
        "data": {
            "accounts": {
                "e1": {"tools": {"icloud_search_mail": 3, "mail_search": 2}, "last": {"tool": "icloud_get_mail"}}
            },
            "clients": {},
        },
    }
    usage = UsageStats(hass)
    await usage.async_load()
    acc = usage._data["accounts"]["e1"]  # noqa: SLF001
    assert acc["tools"] == {"mail_search": 5}
    assert acc["last"]["tool"] == "mail_get"


async def test_diagnostics_hide_an_own_server(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    import json  # noqa: PLC0415

    from custom_components.friedafetch.diagnostics import async_get_config_entry_diagnostics  # noqa: PLC0415

    entry = MockConfigEntry(
        minor_version=2,
        domain=DOMAIN,
        title="ich@firma-beispiel.example",
        unique_id="ich@firma-beispiel.example",
        data={
            CONF_PROVIDER: "other",
            CONF_APPLE_ID: "ich@firma-beispiel.example",
            CONF_APP_PASSWORD: PASSWORD,
            CONF_IMAP_HOST: "imap.firma-beispiel.example",
            CONF_SMTP_HOST: "smtp.firma-beispiel.example",
        },
        options={},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diag)
    assert "firma-beispiel" not in text
    assert PASSWORD not in text
    assert diag["provider"] == "other"
    assert diag["features"] == ["mail"]
    assert diag["calendars"] == "the provider has no calendars"


GMAIL_LIST = [
    b'(\\HasNoChildren) "/" "INBOX"',
    b'(\\HasChildren \\Noselect) "/" "[Gmail]"',
    b'(\\All \\HasNoChildren) "/" "[Gmail]/Alle Nachrichten"',
    b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Papierkorb"',
    b'(\\Flagged \\HasNoChildren) "/" "[Gmail]/Markiert"',
    b'(\\HasNoChildren \\Important) "/" "[Gmail]/Wichtig"',
    b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Gesendet"',
    b'(\\HasNoChildren \\Junk) "/" "[Gmail]/Spam"',
    b'(\\HasNoChildren) "/" "Rechnungen"',
    b"OK done",
]


async def test_gmail_views_and_archive() -> None:
    """Gmail: All Mail, Starred and Important are views; archiving moves to All Mail (drops the label)."""
    mail = ICloudMail(
        GMAIL,
        PASSWORD,
        from_address=GMAIL,
        imap_host="imap.gmail.com",
        imap_port=993,
        smtp_host="smtp.gmail.com",
        smtp_port=465,
        smtp_ssl=True,
        provider="gmail",
    )
    client = AsyncMock()
    client.list.return_value = type("R", (), {"result": "OK", "lines": GMAIL_LIST})()

    async def run(op: Any, *args: Any, **kwargs: Any) -> Any:
        return await op(client, *args)

    with patch.object(mail, "_run", side_effect=run):
        boxes = {b["name"]: b for b in await mail.async_mailboxes()}
        assert "[Gmail]" not in boxes
        assert {n for n, b in boxes.items() if b["virtual"]} == {
            "[Gmail]/Alle Nachrichten",
            "[Gmail]/Markiert",
            "[Gmail]/Wichtig",
        }
        assert not boxes["Rechnungen"]["virtual"]
        assert await mail.async_special_mailbox("archive") == "[Gmail]/Alle Nachrichten"
        assert await mail.async_special_mailbox("trash") == "[Gmail]/Papierkorb"
        assert await mail.async_special_mailbox("sent") == "[Gmail]/Gesendet"


def _entry(provider: str, login: str, minutes: int, **options: Any) -> MockConfigEntry:
    from datetime import UTC, datetime, timedelta  # noqa: PLC0415

    entry = MockConfigEntry(
        minor_version=2,
        domain=DOMAIN,
        title=login,
        unique_id=login,
        data={CONF_PROVIDER: provider, CONF_APPLE_ID: login, CONF_APP_PASSWORD: PASSWORD},
        options=options,
    )
    object.__setattr__(entry, "created_at", datetime(2026, 12, 1, tzinfo=UTC) + timedelta(minutes=minutes))
    return entry


def test_further_accounts_are_named_after_their_provider_not_the_person() -> None:
    from custom_components.friedafetch.accounts import account_label  # noqa: PLC0415

    old = _entry("icloud", "anna.example@me.com", 0, **{CONF_LEGACY_TOOL_NAMES: True})
    gmail = _entry("gmail", "anna.example@gmail.com", 1)
    gmail2 = _entry("gmail", "ben@gmail.com", 2)
    work = _entry("gmail", "carla@gmail.com", 3, account_label="Arbeit")
    everyone = [old, gmail, gmail2, work]
    assert account_label(old, everyone) == "anna_example"  # from before 3.0: unchanged
    assert account_label(gmail, everyone) == "gmail"
    assert account_label(gmail2, everyone) == "gmail_ben"  # an older Gmail account exists
    assert account_label(work, everyone) == "arbeit"
    # a later account does not rename an earlier one
    assert account_label(gmail, [old, gmail]) == account_label(gmail, everyone)


async def test_tool_description_names_the_provider_not_the_address(hass: HomeAssistant) -> None:
    from custom_components.friedafetch.mcp_http import ServedTool  # noqa: PLC0415

    entry = _entry("gmail", "anna.example@gmail.com", 1)
    entry.add_to_hass(hass)
    tool = type("T", (), {"name": "mail_search", "description": "Search mail."})()
    served = ServedTool(name="mail_search_gmail", tool=tool, entry=entry)  # type: ignore[arg-type]
    assert served.description == "Search mail. (account: Gmail)"
    assert "anna" not in served.description
    labelled = _entry("gmail", "ben@gmail.com", 2, account_label="arbeit")
    labelled.add_to_hass(hass)
    assert ServedTool(name="x", tool=tool, entry=labelled).description == "Search mail. (account: arbeit, Gmail)"  # type: ignore[arg-type]


async def test_many_accounts_stay_apart(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    """Two Gmail accounts, a Telekom account, two with the same label and a hidden one: every tool name on the MCP
    endpoint and every LLM API belongs to exactly one account, and a call reaches that account only."""
    from custom_components.friedafetch.const import CONF_ACCOUNT_LABEL  # noqa: PLC0415
    from custom_components.friedafetch.mcp_http import async_served_tools  # noqa: PLC0415

    entries = [
        _entry("gmail", "anna@gmail.com", 0),
        _entry("gmail", "ben@gmail.com", 1),
        _entry("telekom", "carla@t-online.de", 2, **{CONF_ACCOUNT_LABEL: "arbeit"}),
        _entry("gmail", "dora@gmail.com", 3, **{CONF_ACCOUNT_LABEL: "arbeit"}),
        _entry("gmail", "eva@gmail.com", 4, **{CONF_EXPOSE: False}),
    ]
    for entry in entries:
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert all(e.state is ConfigEntryState.LOADED for e in entries)

    served = async_served_tools(hass)
    names = [s.name for s in served]
    assert len(names) == len(set(names))  # no name points at two accounts
    owners = {s.entry.entry_id for s in served}
    assert entries[4].entry_id not in owners  # hidden from assistants
    search = {s.name: s.entry.data[CONF_APPLE_ID] for s in served if s.tool.name == "mail_search"}
    assert search["mail_search"] == "anna@gmail.com"
    assert search["mail_search_gmail_ben"] == "ben@gmail.com"
    assert search["mail_search_arbeit"] == "carla@t-online.de"
    dora = next(n for n, login in search.items() if login == "dora@gmail.com")
    assert dora.startswith("mail_search_arbeit_") and dora != "mail_search_arbeit"
    # no address in the descriptions, only label and provider
    assert all("@" not in s.description for s in served)

    apis = [a.id for a in llm.async_get_apis(hass) if a.id.startswith(LLM_API_ID)]
    assert len(apis) == len(set(apis)) == 4  # the hidden account has none

    # each tool runs against its own account's mail client
    for s in served:
        if s.tool.name == "mail_list_mailboxes":
            assert s.tool.clients is s.entry.runtime_data  # type: ignore[attr-defined]


async def test_approval_status_finds_the_request_of_another_account(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    from custom_components.friedafetch.approvals import ApprovalError  # noqa: PLC0415
    from custom_components.friedafetch.const import CONF_APPROVAL_SEND  # noqa: PLC0415
    from custom_components.friedafetch.mcp_http import async_served_tools  # noqa: PLC0415

    on = {CONF_APPROVAL_SEND: True}
    first, second = _entry("gmail", "anna@gmail.com", 0, **on), _entry("gmail", "ben@gmail.com", 1, **on)
    for entry in (first, second):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    status = {s.name: s.tool for s in async_served_tools(hass) if s.tool.name == "frieda_approval_status"}
    plain = status["frieda_approval_status"]
    with (
        patch.object(first.runtime_data.approvals, "status", side_effect=ApprovalError("not found")),
        patch.object(second.runtime_data.approvals, "status", return_value={"id": "ab12cd34", "status": "executed"}),
    ):
        result = await plain.run(hass, {"request_id": "ab12cd34"})  # type: ignore[attr-defined]
    assert result["status"] == "executed"


async def test_display_name_is_set_once_in_frieda(hass: HomeAssistant, mail_login: AsyncMock) -> None:
    """The display name option is what every module shows; a device name given by hand is its starting value and
    gives way once the option is saved."""
    from homeassistant.helpers import device_registry as dr  # noqa: PLC0415

    from custom_components.friedafetch.accounts import display_name, display_names  # noqa: PLC0415
    from custom_components.friedafetch.const import CONF_DISPLAY_NAME  # noqa: PLC0415

    core = _entry("gmail", "anna@gmail.com", 0)
    core.add_to_hass(hass)
    assert await hass.config_entries.async_setup(core.entry_id)
    await hass.async_block_till_done()
    assert display_name(hass, core) == "Gmail"  # nothing given: the provider

    # an extension's device of this account, named by hand
    ext = MockConfigEntry(domain=f"{DOMAIN}_mail", data={"account": core.entry_id})
    ext.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=ext.entry_id, identifiers={(f"{DOMAIN}_mail", ext.entry_id)}, name="Frieda Postfach (gmail)"
    )
    devices.async_update_device(device.id, name_by_user="Annas Gmail")
    assert display_name(hass, core) == "Annas Gmail"

    # the options offer it as the starting value; saving moves the name into Frieda and clears the hand-given one
    result = await hass.config_entries.options.async_init(core.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "tools"})
    suggested = next(k.description["suggested_value"] for k in result["data_schema"].schema if k == CONF_DISPLAY_NAME)
    assert suggested == "Annas Gmail"
    with patch("custom_components.friedafetch.mail.ICloudMail.async_test_login", new_callable=AsyncMock):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"enable_mail": True, CONF_DISPLAY_NAME: "  Anna   privat  "}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert core.options[CONF_DISPLAY_NAME] == "Anna privat"
    assert devices.async_get(device.id).name_by_user is None  # type: ignore[union-attr]
    assert display_names(hass, [core]) == {core.entry_id: "Anna privat"}

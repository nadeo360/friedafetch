"""Forwarding a message (used by Frieda Postfach's rules): the original goes along unchanged, and never twice."""

from __future__ import annotations

from email import message_from_bytes, policy
from email.message import EmailMessage
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.friedafetch.guard import Guard, PolicyError
from custom_components.friedafetch.mail import ForwardLoopError, ICloudMail, MailError
from custom_components.friedafetch.tools_mail import async_checked_forward


def _mail() -> ICloudMail:
    return ICloudMail(
        "u", "p", from_address="me@example.com", imap_host="h", imap_port=993, smtp_host="s", smtp_port=465
    )


def _original(**headers: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "Shop <shop@example.org>"
    msg["Subject"] = "Your invoice"
    msg["Date"] = "Sat, 12 Dec 2026 10:00:00 +0100"
    msg["Message-ID"] = "<orig@example.org>"
    for key, value in headers.items():
        msg[key] = value
    msg.set_content("Hello")
    return msg


async def test_forward_attaches_the_original_and_marks_the_copy() -> None:
    mail = _mail()
    sent: list[tuple[EmailMessage, list[str]]] = []

    async def deliver(msg, recipients):
        sent.append((msg, recipients))
        return "Sent"

    with (
        patch.object(mail, "async_fetch_raw", AsyncMock(return_value=(None, _original()))),
        patch.object(mail, "_deliver", deliver),
    ):
        result = await mail.async_forward("INBOX", 7, ["anna@example.com"], note="Rule: invoices")
    msg, recipients = sent[0]
    assert recipients == ["anna@example.com"] and result["subject"] == "Fwd: Your invoice"
    assert msg["X-Frieda-Forwarded"] == "1" and msg["References"] == "<orig@example.org>"
    parsed = message_from_bytes(msg.as_bytes(), policy=policy.default)
    parts = list(parsed.iter_parts())  # type: ignore[union-attr]
    assert "Rule: invoices" in parts[0].get_content() and "shop@example.org" in parts[0].get_content()
    assert parts[1].get_content_type() == "message/rfc822"
    # RFC 2046 forbids base64 for message/rfc822; mail clients then show the forwarded mail as empty.
    assert parts[1]["Content-Transfer-Encoding"] in (None, "7bit", "8bit")
    assert parts[1].get_filename() == "Your invoice.eml"
    inner = parts[1].get_content()
    assert inner["Subject"] == "Your invoice" and inner.get_content().strip() == "Hello"


async def test_forward_keeps_an_html_only_original_readable() -> None:
    mail = _mail()
    original = EmailMessage()
    original["From"] = "Roblox <noreply@example.org>"
    original["Subject"] = "Neue Anmeldung: Ä/Ö?"
    original.set_content("<p>Grüße aus dem Spiel</p>", subtype="html")
    sent: list[EmailMessage] = []

    async def deliver(msg, recipients):
        sent.append(msg)
        return None

    with (
        patch.object(mail, "async_fetch_raw", AsyncMock(return_value=(None, original))),
        patch.object(mail, "_deliver", deliver),
    ):
        await mail.async_forward("INBOX", 8, ["anna@example.com"])
    parsed = message_from_bytes(sent[0].as_bytes(), policy=policy.default)
    attached = list(parsed.iter_parts())[1]  # type: ignore[union-attr]
    assert attached["Content-Transfer-Encoding"] != "base64"
    assert attached.get_filename() == "Neue Anmeldung Ä Ö.eml"
    assert "Grüße aus dem Spiel" in attached.get_content().get_content()


async def test_a_forwarded_message_is_not_forwarded_again() -> None:
    mail = _mail()
    deliver = AsyncMock()
    with (
        patch.object(mail, "async_fetch_raw", AsyncMock(return_value=(None, _original(**{"X-Frieda-Forwarded": "1"})))),
        patch.object(mail, "_deliver", deliver),
        pytest.raises(ForwardLoopError),
    ):
        await mail.async_forward("INBOX", 7, ["anna@example.com"])
    deliver.assert_not_called()


async def test_a_sent_mail_counts_as_sent_when_the_copy_cannot_be_stored() -> None:
    mail = _mail()
    with (
        patch("custom_components.friedafetch.mail.aiosmtplib.send", AsyncMock()) as send,
        patch.object(mail, "async_fetch_raw", AsyncMock(return_value=(None, _original()))),
        patch.object(mail, "async_special_mailbox", AsyncMock(side_effect=MailError("connection lost"))),
    ):
        result = await mail.async_forward("INBOX", 7, ["anna@example.com"])  # no error: a retry would send it twice
    send.assert_awaited_once()
    assert result["stored_in"] is None


def _clients(**options) -> SimpleNamespace:
    mail = MagicMock()
    mail.async_forward = AsyncMock(return_value={"message_id": "<x>"})
    return SimpleNamespace(options=options, guard=Guard(options), features={"mail"}, mail=mail)


async def test_checked_forward_follows_the_send_rules() -> None:
    off = _clients(allow_send_mail=False)
    with pytest.raises(PolicyError, match="switched off"):
        await async_checked_forward(off, "INBOX", 1, ["anna@example.com"])
    off.mail.async_forward.assert_not_called()

    strict = _clients(send_policy="allowlist", send_allowlist=["@example.net"])
    with pytest.raises(PolicyError, match="allowlist"):
        await async_checked_forward(strict, "INBOX", 1, ["anna@example.com"])
    await async_checked_forward(strict, "INBOX", 1, ["anna@example.net"])
    strict.mail.async_forward.assert_awaited_once()

    quota = _clients(limit_mail_send=1)
    await async_checked_forward(quota, "INBOX", 1, ["a@example.com"])
    with pytest.raises(PolicyError):
        await async_checked_forward(quota, "INBOX", 2, ["a@example.com"])

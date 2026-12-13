"""Mail providers: where an account's servers are and what the account offers besides mail.

An account stores its provider under ``provider`` in the entry data; entries made before Frieda knew other providers
have none and are iCloud. The login is kept under ``apple_id`` and the password under ``app_password`` for every
provider (the historic keys: extensions such as Frieda Postfach read them, and a downgrade keeps working).

Security: IMAP always uses TLS from the first byte (port 993 style), SMTP either TLS from the first byte or STARTTLS
that must succeed; certificates are always checked. There is no plain-text mode and no switch to skip the check,
also not for a server the user enters.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .const import CALDAV_URL, CARDDAV_URL, IMAP_HOST, IMAP_PORT, SMTP_HOST, SMTP_PORT

CONF_PROVIDER = "provider"
CONF_IMAP_HOST = "imap_host"
CONF_IMAP_PORT = "imap_port"
CONF_SMTP_HOST = "smtp_host"
CONF_SMTP_PORT = "smtp_port"
CONF_SMTP_SECURITY = "smtp_security"  # "ssl" (TLS from the first byte) or "starttls"
CONF_CALDAV_URL = "caldav_url"
CONF_CARDDAV_URL = "carddav_url"

SMTP_SSL = "ssl"
SMTP_STARTTLS = "starttls"

ICLOUD = "icloud"
OTHER = "other"


@dataclass(frozen=True, slots=True)
class Provider:
    """What Frieda knows about a provider."""

    id: str
    name: str
    imap_host: str = ""
    imap_port: int = 993
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: str = SMTP_SSL
    caldav_url: str | None = None
    carddav_url: str | None = None
    notes: bool = False  # the IMAP mailbox "Notes" (only iCloud)
    app_password: bool = True  # the provider has passwords for single apps (else: the account's own password)
    help_url: str = ""  # where the user gets the password for Frieda
    max_connections: int = 10  # simultaneous IMAP connections Frieda may open (the provider's limit is higher)


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            ICLOUD,
            "iCloud",
            IMAP_HOST,
            IMAP_PORT,
            SMTP_HOST,
            SMTP_PORT,
            SMTP_STARTTLS,
            CALDAV_URL,
            CARDDAV_URL,
            notes=True,
            help_url="https://account.apple.com",
        ),
        Provider(
            "gmail",
            "Gmail",
            "imap.gmail.com",
            993,
            "smtp.gmail.com",
            465,
            help_url="https://myaccount.google.com/apppasswords",
            max_connections=8,  # Google allows 15 per account, shared with every other mail app
        ),
        Provider(
            "telekom",
            "Telekom (t-online.de, magenta.de)",
            "secureimap.t-online.de",
            993,
            "securesmtp.t-online.de",
            465,
            app_password=False,  # a password for mail programs of its own, not the login of the Telekom account
            help_url="https://www.telekom.de/hilfe/apps-dienste/e-mail/einstellungen/posteingang-postausgang-server",
        ),
        Provider(
            "gmx",
            "GMX",
            "imap.gmx.net",
            993,
            "mail.gmx.net",
            465,
            help_url="https://hilfe.gmx.net/pop-imap/einschalten.html",
        ),
        Provider(
            "webde",
            "WEB.DE",
            "imap.web.de",
            993,
            "smtp.web.de",
            465,
            help_url="https://hilfe.web.de/pop-imap/einschalten.html",
        ),
        Provider(
            "posteo",
            "Posteo",
            "posteo.de",
            993,
            "posteo.de",
            465,
            caldav_url="https://posteo.de:8443/",
            carddav_url="https://posteo.de:8843/",
            app_password=False,
            help_url="https://posteo.de/hilfe",
        ),
        Provider(
            "mailbox_org",
            "mailbox.org",
            "imap.mailbox.org",
            993,
            "smtp.mailbox.org",
            465,
            caldav_url="https://dav.mailbox.org/",
            carddav_url="https://dav.mailbox.org/",
            help_url="https://kb.mailbox.org",
        ),
        Provider(OTHER, "", app_password=False),
    )
}


def provider_id(data: Mapping[str, Any]) -> str:
    """The provider of an account's entry data (entries from before 3.0 are iCloud)."""
    value = str(data.get(CONF_PROVIDER) or ICLOUD)
    return value if value in PROVIDERS else ICLOUD


def provider_of(data: Mapping[str, Any]) -> Provider:
    """The provider with the servers of this account (for "other" those the user entered)."""
    pid = provider_id(data)
    base = PROVIDERS[pid]
    if pid != OTHER:
        return base
    security = str(data.get(CONF_SMTP_SECURITY) or SMTP_SSL)
    return Provider(
        OTHER,
        str(data.get(CONF_IMAP_HOST) or ""),
        imap_host=str(data.get(CONF_IMAP_HOST) or ""),
        imap_port=int(data.get(CONF_IMAP_PORT) or 993),
        smtp_host=str(data.get(CONF_SMTP_HOST) or ""),
        smtp_port=int(data.get(CONF_SMTP_PORT) or 465),
        smtp_security=security if security in (SMTP_SSL, SMTP_STARTTLS) else SMTP_SSL,
        caldav_url=str(data.get(CONF_CALDAV_URL) or "") or None,
        carddav_url=str(data.get(CONF_CARDDAV_URL) or "") or None,
        app_password=False,
    )


def has_calendar(data: Mapping[str, Any]) -> bool:
    return bool(provider_of(data).caldav_url)


def has_contacts(data: Mapping[str, Any]) -> bool:
    return bool(provider_of(data).carddav_url)


def has_notes(data: Mapping[str, Any]) -> bool:
    return provider_of(data).notes


def provider_name(data: Mapping[str, Any]) -> str:
    """Name for texts: "iCloud", "Gmail", … or "mail" for a server the user entered."""
    p = provider_of(data)
    return PROVIDERS[p.id].name if p.id != OTHER else "mail"

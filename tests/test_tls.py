"""Post-quantum key exchange stays on: the integration never picks TLS ciphers, groups or versions itself.

Home Assistant's Python (OpenSSL 3.5 and newer) offers the hybrid key exchange X25519MLKEM768 first; iCloud's
CalDAV and CardDAV servers take it, its mail servers (IMAP, SMTP) not yet. As long as no code here narrows what
OpenSSL offers, every server that supports it gets it, without a change here.
"""

from __future__ import annotations

import re
from pathlib import Path

CODE = Path(__file__).resolve().parent.parent / "custom_components"
NARROWING = re.compile(
    r"set_ciphers|set_ecdh_curve|set_groups|OP_NO_TLS|maximum_version|minimum_version|PROTOCOL_TLS|ssl\.SSLContext\("
)


def test_no_code_narrows_what_tls_offers() -> None:
    found = [
        f"{path.relative_to(CODE)}:{number}"
        for path in sorted(CODE.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if NARROWING.search(line)
    ]
    assert found == []


def test_tls_contexts_come_from_home_assistant() -> None:
    """Every context is Home Assistant's client_context() (or aiohttp's default): both keep OpenSSL's groups."""
    for path in sorted(CODE.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "create_default_context(" not in text or "client_context" in text, path.name

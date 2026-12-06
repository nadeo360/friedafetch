"""Do the installed files match the release they came from?

The release workflow puts integrity.json into the signed zip: the SHA-256 of every file. On start the integration
compares its folder with it and raises a repair issue for changed, missing or extra code files (a download that
broke off, an update that only half arrived, files of two versions mixed). Without integrity.json (a copy from git,
a development build) nothing is checked.

This finds damage and mix-ups, not an attacker who can write to /config (who could change the list as well): that
is what the release's signature is for (scripts/verify_release.sh, gh attestation verify).
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

LIST_NAME = "integrity.json"
ISSUE_FILES_CHANGED = "files_changed"
CODE_SUFFIXES = (".py", ".js")  # an extra file of these would run; others (caches, notes) do not matter
SHOWN = 5


@dataclass(slots=True)
class IntegrityResult:
    version: str | None = None
    changed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)

    @property
    def problems(self) -> list[str]:
        return self.changed + self.missing + self.extra


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def _could_run(name: str) -> bool:
    """Code Python or the browser would load: hidden files (macOS copies leave `._name.py` next to each file when
    copied over a network share) and caches are never imported."""
    parts = name.split("/")
    return name.endswith(CODE_SUFFIXES) and "__pycache__" not in parts and not any(p.startswith(".") for p in parts)


def check_folder(folder: Path) -> IntegrityResult | None:
    """Compare a folder with its integrity.json; None when there is no list (nothing to compare)."""
    listing = folder / LIST_NAME
    if not listing.is_file():
        return None
    data = json.loads(listing.read_text(encoding="utf-8"))
    files: dict[str, str] = data.get("files") or {}
    result = IntegrityResult(version=data.get("version"))
    for name, expected in sorted(files.items()):
        path = folder / name
        if not path.is_file():
            result.missing.append(name)
        elif _sha256(path) != expected:
            result.changed.append(name)
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if not _could_run(name) or not path.is_file():
            continue
        if name not in files:
            result.extra.append(name)
    return result


async def async_check_integrity(hass: HomeAssistant, folder: Path | None = None) -> IntegrityResult | None:
    """Raise (or clear) the repair issue for files that differ from the release."""
    result = await hass.async_add_executor_job(check_folder, folder or Path(__file__).parent)
    if result is None or not result.problems:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_FILES_CHANGED)
        return result
    shown = ", ".join(f"`{name}`" for name in result.problems[:SHOWN])
    more = len(result.problems) - SHOWN
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_FILES_CHANGED,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_FILES_CHANGED,
        translation_placeholders={
            "version": str(result.version or "?"),
            "count": str(len(result.problems)),
            "files": shown + (f" (+{more})" if more > 0 else ""),
        },
    )
    _LOGGER.warning(
        "%d file(s) differ from release %s: changed %s, missing %s, extra %s. Reinstall the release",
        len(result.problems),
        result.version,
        result.changed[:SHOWN],
        result.missing[:SHOWN],
        result.extra[:SHOWN],
    )
    return result

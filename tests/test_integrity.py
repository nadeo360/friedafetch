"""The integration compares its files with the integrity.json of its release and says so when they differ."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.friedafetch.integrity import ISSUE_FILES_CHANGED, async_check_integrity, check_folder

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("integrity_list", ROOT / "scripts" / "integrity_list.py")
integrity_list = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(integrity_list)  # type: ignore[union-attr]


def _release(tmp_path: Path) -> Path:
    folder = tmp_path / "friedafetch"
    (folder / "frontend").mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"domain": "friedafetch", "version": "9.9.9"}), encoding="utf-8")
    (folder / "__init__.py").write_text("x = 1\n", encoding="utf-8")
    (folder / "frontend" / "panel.js").write_text("export {};\n", encoding="utf-8")
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__" / "x.cpython-314.pyc").write_bytes(b"\0")
    (folder / "integrity.json").write_text(json.dumps(integrity_list.listing(folder)), encoding="utf-8")
    return folder


def test_a_release_as_built_has_nothing_to_report(tmp_path: Path) -> None:
    result = check_folder(_release(tmp_path))
    assert result is not None and result.version == "9.9.9" and result.problems == []


def test_changed_missing_and_extra_code_files_are_found(tmp_path: Path) -> None:
    folder = _release(tmp_path)
    (folder / "__init__.py").write_text("x = 2\n", encoding="utf-8")
    (folder / "frontend" / "panel.js").unlink()
    (folder / "sneaky.py").write_text("import os\n", encoding="utf-8")
    (folder / "notes.txt").write_text("only text\n", encoding="utf-8")  # not code: does not matter
    result = check_folder(folder)
    assert result is not None
    assert (result.changed, result.missing, result.extra) == (["__init__.py"], ["frontend/panel.js"], ["sneaky.py"])


def test_hidden_copies_from_a_mac_are_not_code(tmp_path: Path) -> None:
    """Copying over a network share from macOS leaves `._name.py` next to each file; Python never imports them."""
    folder = _release(tmp_path)
    (folder / "._.__init__.py").write_bytes(b"\0\5\26\7")
    (folder / "._init__.py").write_bytes(b"\0\5\26\7")
    (folder / "frontend" / "._panel.js").write_bytes(b"\0\5\26\7")
    (folder / ".hidden").mkdir()
    (folder / ".hidden" / "x.py").write_text("x = 1\n", encoding="utf-8")
    result = check_folder(folder)
    assert result is not None and result.problems == []


def test_without_a_list_nothing_is_checked(tmp_path: Path) -> None:
    folder = _release(tmp_path)
    (folder / "integrity.json").unlink()
    assert check_folder(folder) is None
    assert check_folder(ROOT / "custom_components" / "friedafetch") is None  # the working tree has no list


async def test_the_repair_issue_comes_and_goes(hass: HomeAssistant, tmp_path: Path) -> None:
    folder = _release(tmp_path)
    (folder / "__init__.py").write_text("x = 2\n", encoding="utf-8")
    await async_check_integrity(hass, folder)
    issue = ir.async_get(hass).async_get_issue("friedafetch", ISSUE_FILES_CHANGED)
    assert issue is not None
    assert issue.translation_placeholders == {"version": "9.9.9", "count": "1", "files": "`__init__.py`"}
    (folder / "__init__.py").write_text("x = 1\n", encoding="utf-8")
    await async_check_integrity(hass, folder)
    assert ir.async_get(hass).async_get_issue("friedafetch", ISSUE_FILES_CHANGED) is None

"""The panels' code is checked for what a Content Security Policy would forbid."""

from __future__ import annotations

from pathlib import Path

FRONTEND = Path(__file__).resolve().parent.parent / "custom_components" / "friedafetch" / "frontend"


# ------------------------------------------------------------------ what the page may never do (a CSP cannot be set
# for a panel: Home Assistant sends the headers and all panels share its page, so the code itself is checked)
FORBIDDEN_SINKS = {
    r"\beval\s*\(": "eval",
    r"\bnew\s+Function\s*\(": "new Function",
    r"\bdocument\.write(ln)?\s*\(": "document.write",
    r"\bset(Timeout|Interval)\s*\(\s*[\"'`]": "a timer with code as text",
    r"\bouterHTML\s*=": "outerHTML",
    r"javascript:": "a javascript: address",
    r"\.srcdoc\s*=": "an iframe from text",
}


def test_the_panels_use_no_dangerous_sinks() -> None:
    import re  # noqa: PLC0415

    found = []
    for path in sorted(FRONTEND.glob("*.js")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            code = line.split("//", 1)[0] if "://" not in line else line
            for pattern, what in FORBIDDEN_SINKS.items():
                if re.search(pattern, code):
                    found.append(f"{path.name}:{number}: {what}")
    assert found == []


def test_every_new_window_goes_through_the_web_check() -> None:
    """window.open only for http(s) addresses: everything else in the panels uses the checked helper."""
    for path in sorted(FRONTEND.glob("*.js")):
        text = path.read_text(encoding="utf-8")
        assert text.count("window.open(") <= 1, path.name
        if "window.open(" in text:
            assert "if (/^https?:$/.test(u.protocol)) window.open(" in text, path.name

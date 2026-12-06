"""Fuzzing with structure: hostile MIME trees, attachment names, server XML and calendar data.

The flat fuzz tests (test_fuzz.py) throw random bytes at the parsers; these build input that looks like the real
thing and is broken in the places attackers and odd senders break it: nesting, charsets, transfer encodings,
file names, entities and dates.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from icalendar import Calendar

from custom_components.friedafetch.attachments import safe_name, safe_subfolder
from custom_components.friedafetch.caldav_client import CalendarInfo, EventRecord, ICloudCalDav
from custom_components.friedafetch.dav import DavError, parse_multistatus
from custom_components.friedafetch.mail import extract_body, parse_message

FAST = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])

# ------------------------------------------------------------------ MIME trees
TYPES = ["text/plain", "text/html", "application/pdf", "image/png", "message/rfc822", "text/calendar", "x/y", ""]
CHARSETS = ["utf-8", "iso-8859-1", "utf-7", "x-unknown", "", "utf-16", "gb2312", '"']
ENCODINGS = ["7bit", "8bit", "base64", "quoted-printable", "x-uuencode", "bogus", ""]
NAMES = st.one_of(
    st.none(),
    st.text(max_size=40),
    st.sampled_from(
        ["../../etc/passwd", "..\\..\\boot.ini", "/abs/path.pdf", "a\x00b.pdf", ".", "..", "=?utf-8?b?Li4vLi4veA==?="]
    ),
)


def _leaf(ctype: str, charset: str, cte: str, name: str | None, body: bytes) -> bytes:
    head = f"Content-Type: {ctype}" + (f'; charset="{charset}"' if charset else "")
    if name is not None:
        head += f'; name="{name}"\r\nContent-Disposition: attachment; filename="{name}"'
    if cte:
        head += f"\r\nContent-Transfer-Encoding: {cte}"
    return head.encode("utf-8", "surrogateescape") + b"\r\n\r\n" + body


LEAVES = st.builds(
    _leaf,
    st.sampled_from(TYPES),
    st.sampled_from(CHARSETS),
    st.sampled_from(ENCODINGS),
    NAMES,
    st.binary(max_size=300),
)


def _multipart(kind: str, boundary: str, parts: list[bytes], close: bool) -> bytes:
    out = f'Content-Type: multipart/{kind}; boundary="{boundary}"\r\n\r\n'.encode()
    for part in parts:
        out += f"--{boundary}\r\n".encode() + part + b"\r\n"
    return out + (f"--{boundary}--\r\n".encode() if close else b"")


TREES = st.recursive(
    LEAVES,
    lambda children: st.builds(
        _multipart,
        st.sampled_from(["mixed", "alternative", "related", "x-odd"]),
        st.sampled_from(["b1", "b2", "=_x", "", "a" * 70]),
        st.lists(children, max_size=4),
        st.booleans(),  # an unclosed multipart, as truncated mails have
    ),
    max_leaves=10,
)


@FAST
@given(tree=TREES, subject=st.text(max_size=60), prefer_html=st.booleans())
def test_hostile_mime_trees_parse_to_text_and_safe_attachments(tree: bytes, subject: str, prefer_html: bool) -> None:
    raw = (
        b"From: a@example.com\r\nSubject: "
        + subject.encode("utf-8", "surrogateescape")
        + b"\r\nMIME-Version: 1.0\r\n"
        + tree
    )
    msg = parse_message(raw)
    text, ctype, attachments = extract_body(msg, prefer_html=prefer_html)
    assert isinstance(text, str) and isinstance(ctype, str)
    for att in attachments:
        assert isinstance(att, dict)


def test_deep_nesting_is_parsed_without_recursion_errors() -> None:
    tree = _leaf("text/plain", "utf-8", "", None, b"innen")
    for i in range(300):
        tree = _multipart("mixed", f"b{i}", [tree], True)
    started = time.monotonic()
    text, _, _ = extract_body(parse_message(b"Subject: tief\r\nMIME-Version: 1.0\r\n" + tree))
    assert time.monotonic() - started < 5
    assert isinstance(text, str)


# ------------------------------------------------------------------ attachment names on disk
@given(st.text(max_size=200))
def test_a_file_name_is_always_one_harmless_segment(value: str) -> None:
    name = safe_name(value)
    assert name and len(name) <= 80
    assert "/" not in name and "\\" not in name and "\x00" not in name
    assert name not in (".", "..") and not name.startswith(".")


@given(st.one_of(st.none(), st.text(max_size=200)))
def test_a_subfolder_never_leaves_the_attachment_folder(value: str | None) -> None:
    segments = safe_subfolder(value)
    assert len(segments) <= 4
    base = PurePosixPath("/config/friedafetch/attachments")
    path = base.joinpath(*segments, safe_name("x.pdf"))
    assert path.parts[: len(base.parts)] == base.parts and ".." not in path.parts


# ------------------------------------------------------------------ server XML (CalDAV, CardDAV)
@given(st.text(max_size=500))
def test_multistatus_parser_raises_only_its_own_error(text: str) -> None:
    try:
        parse_multistatus(text, "https://caldav.example.com/")
    except DavError:
        pass


def test_external_entities_are_not_resolved(tmp_path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("GEHEIM", encoding="utf-8")
    xml = (
        f'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file://{secret}">]>'
        '<d:multistatus xmlns:d="DAV:"><d:response><d:href>/a/</d:href><d:propstat><d:prop>'
        "<d:displayname>&x;</d:displayname></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"
    )
    try:
        responses = parse_multistatus(xml, "https://caldav.example.com/")
    except DavError:
        return
    assert all("GEHEIM" not in str(r.__dict__) for r in responses)


def test_entity_expansion_bombs_are_cut_short() -> None:
    lol = '<!ENTITY a0 "lol">' + "".join(f'<!ENTITY a{i} "{f"&a{i - 1};" * 10}">' for i in range(1, 10))
    xml = (
        f'<?xml version="1.0"?><!DOCTYPE d [{lol}]><d:multistatus xmlns:d="DAV:"><d:href>&a9;</d:href></d:multistatus>'
    )
    started = time.monotonic()
    with pytest.raises(DavError):
        parse_multistatus(xml, "https://caldav.example.com/")
    assert time.monotonic() - started < 2


# ------------------------------------------------------------------ calendar data from the server
ICS_VALUES = st.one_of(
    st.sampled_from(
        [
            "20261020T100000Z",
            "20261020",
            "20261020T100000",
            "2026-10-20",
            "99999999T999999Z",
            "",
            "TZID=Nowhere/Never:20261020T100000",
            "P1D",
            "-PT1H",
        ]
    ),
    st.text(alphabet=st.characters(blacklist_characters="\r\n"), max_size=20),
)


def _ics(dtstart: str, dtend: str, rrule: str, summary: str, rid: str | None) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VEVENT", "UID:fuzz@example.com"]
    if dtstart:
        lines.append(f"DTSTART:{dtstart}")
    if dtend:
        lines.append(f"DTEND:{dtend}")
    if rrule:
        lines.append(f"RRULE:{rrule}")
    if rid is not None:
        lines.append(f"RECURRENCE-ID:{rid}")
    lines += [f"SUMMARY:{summary}", "END:VEVENT", "END:VCALENDAR", ""]
    return "\r\n".join(lines)


def _client() -> ICloudCalDav:
    client = ICloudCalDav.__new__(ICloudCalDav)
    client._tz = UTC
    return client


@FAST
@given(
    dtstart=ICS_VALUES,
    dtend=ICS_VALUES,
    rrule=st.one_of(
        st.just(""),
        st.sampled_from(["FREQ=DAILY", "FREQ=DAILY;COUNT=99999999", "FREQ=NOPE", "FREQ=SECONDLY"]),
        st.text(max_size=20),
    ),
    summary=st.text(alphabet=st.characters(blacklist_characters="\r\n"), max_size=40),
    rid=st.one_of(st.none(), ICS_VALUES),
)
def test_broken_events_from_the_server_never_break_the_list(dtstart, dtend, rrule, summary, rid) -> None:
    text = _ics(dtstart, dtend, rrule, summary, rid)
    try:
        calendar = Calendar.from_ical(text)
    except Exception:  # noqa: BLE001 - such resources are skipped before (ICloudCalDav._records)
        return
    cal = CalendarInfo(id="home", href="/cal/home/", name="Home")
    start = datetime(2026, 10, 1, tzinfo=UTC)
    started = time.monotonic()
    events = _client()._expand_safely(
        EventRecord(href="/cal/home/x.ics", etag=None, calendar=calendar), cal, start, start + timedelta(days=60)
    )
    assert time.monotonic() - started < 2
    assert isinstance(events, list)


@pytest.mark.parametrize(
    ("rule", "most"),
    [("FREQ=SECONDLY", 1), ("FREQ=MINUTELY;INTERVAL=1", 1), ("FREQ=HOURLY", 1000), ("FREQ=DAILY", 61)],
)
def test_rules_from_long_ago_expand_quickly(rule: str, most: int) -> None:
    """A rule by the second from 2016 would keep Home Assistant busy for minutes; an hourly one is capped."""
    calendar = Calendar.from_ical(_ics("20160101T000000Z", "20160101T000030Z", rule, "x", None))
    cal = ICloudCalDav.__new__(ICloudCalDav)
    cal._tz = UTC
    info = CalendarInfo(id="home", href="/cal/home/", name="Home")
    start = datetime(2026, 10, 1, tzinfo=UTC)
    started = time.monotonic()
    events = cal._expand_safely(EventRecord("/cal/home/x.ics", None, calendar), info, start, start + timedelta(days=60))
    assert time.monotonic() - started < 3
    assert len(events) <= most
    assert events or most == 1  # by the second or minute: not expanded (the one from 2016 is outside the window)

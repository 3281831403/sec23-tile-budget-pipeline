"""Intake for raw pass dispatch lines.

A dispatch line has exactly six ``|`` separated segments::

    pass|shader|width|height|samples|us

Anything else is refused: wrong segment count, a pass name that does not match
``[a-z][a-z0-9_-]{1,15}``, an unknown (case-insensitive) shader spelling, a
field that is not a plain decimal integer, an odd width/height, or a value
outside its documented range.  Refused lines carry a reason code so the run
summary can account for every line that was handed over.

Intake charges one unit per raw line; the index charges one unit per accepted
record.  Nothing is charged twice for the same line.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ('fs_basic', 'fs_pbr', 'fs_skin', 'fs_water')

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_NUMBER = re.compile(r"-?[0-9]{1,7}\Z")

# field name, lowest allowed, highest allowed, must be even
FIELDS = (
    ("w", 128, 7680, True),
    ("h", 128, 4320, True),
    ("samples", 1, 64, False),
    ("us", 100, 1000000, False),
)


def clean_kind(kind):
    """Normalise a shader spelling: trim and lower-case it."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def check_line(line):
    """Return ``(record_without_id, "")`` or ``(None, reason_code)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind, t1, t2, t3, t4 = parts
    if not _NAME.match(name):
        return None, "bad_name"
    if clean_kind(kind) not in KINDS:
        return None, "bad_shader"
    payload = {"pass": name, "shader": clean_kind(kind)}
    for text, (field, low, high, even) in zip((t1, t2, t3, t4), FIELDS):
        if not _NUMBER.match(text):
            return None, "bad_number"
        value = int(text)
        if even and value % 2:
            return None, "bad_alignment"
        if not low <= value <= high:
            return None, "bad_range"
        payload[field] = value
    return payload, ""


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        text = line.strip() if isinstance(line, str) else ""
        payload, code = check_line(text)
        if payload is None:
            _bump(reasons, code)
            continue
        payload["id"] = len(records)
        records.append(payload)
    return records, reasons

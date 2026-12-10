"""Intake for raw pass dispatch lines.

Every line is checked on its own before it is admitted.  A line must split into
exactly six segments; the pass name must follow the documented spelling, the
shader must be one of the known kinds (case insensitive and space tolerant), and
each of the four numbers must be spelled as an integer inside its range.  Width
and height must also be even.

A refused line contributes a short reason code to the tally and nothing else:
it never reaches the record table, never shifts an id and never disturbs the
counters of an earlier run.

Each raw line costs one unit to look at.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ('fs_basic', 'fs_pbr', 'fs_skin', 'fs_water')

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
NUMBER_PATTERN = re.compile(r"-?[0-9]{1,7}\Z")

# field name, low, high, must be even
FIELDS = (
    ('w', 128, 7680, True),
    ('h', 128, 4320, True),
    ('samples', 1, 64, False),
    ('us', 100, 1000000, False),
)

_REASON = {
    'w': 'bad_width',
    'h': 'bad_height',
    'samples': 'bad_samples',
    'us': 'bad_us',
}


def clean_kind(kind):
    """Normalise a shader spelling for display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def check_line(line):
    """Return ``(record_without_id, "")`` or ``(None, reason_code)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind, *texts = parts
    if not NAME_PATTERN.match(name):
        return None, "bad_name"
    kind = clean_kind(kind)
    if kind not in KINDS:
        return None, "bad_kind"
    values = {}
    for text, (field, low, high, even) in zip(texts, FIELDS):
        if not NUMBER_PATTERN.match(text):
            return None, _REASON[field]
        value = int(text)
        if even and value % 2:
            return None, _REASON[field]
        if not low <= value <= high:
            return None, _REASON[field]
        values[field] = value
    return (
        {
            "pass": name,
            "shader": kind,
            "w": values['w'],
            "h": values['h'],
            "samples": values['samples'],
            "us": values['us'],
        },
        "",
    )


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
        payload, code = check_line(line)
        if payload is None:
            _bump(reasons, code)
            continue
        payload["id"] = len(records)
        records.append(payload)
    return records, reasons

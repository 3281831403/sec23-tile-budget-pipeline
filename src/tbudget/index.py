"""Pass budget estimates and tile tier postings.

Every accepted record is filed only under the tiers it can actually serve, so a
request walks a short posting list instead of the whole table.  The estimate is
a percentage of the tier budget that reaches the output, capped at ``SCORE_MAX``.

Serialisation is a compact, deterministic payload: no wall clock reading, no
host-specific values, postings kept in tier order, and the whole document is
deflated.  Feeding the same records in the same order therefore always produces
the same bytes, and a payload written out after a read comes back identical to
the original.

Cost is one unit per accepted record; filing a record under a tier it can serve
is part of accepting it, not a separately measured step.
"""

from __future__ import annotations

import json
import zlib

from . import Meter

LEVELS = (
    {"name": 'b16k', "px": 16384, 'samples': 2, 'us': 4000},
    {"name": 'b64k', "px": 65536, 'samples': 4, 'us': 8000},
    {"name": 'b256k', "px": 262144, 'samples': 8, 'us': 16000},
    {"name": 'b1m', "px": 1048576, 'samples': 16, 'us': 32000},
    {"name": 'b4m', "px": 4194304, 'samples': 32, 'us': 64000},
)

LEVEL_BY_NAME = {level["name"]: level for level in LEVELS}
LEVEL_NAMES = tuple(level["name"] for level in LEVELS)

SCORE_MAX = 1000

_MAGIC = "RTP1"

_RECORD_FIELDS = ("pass", "shader", "w", "h", "samples", "us")


def feeds(record, level):
    """True when this record can serve the tier at all."""
    return (
        record["w"] * record["h"] <= level["px"]
        and record["samples"] <= level["samples"]
        and record["us"] <= level["us"]
    )


def score_of(record, level):
    """Predicted score for one record at one tier, a capped percentage."""
    area = record["w"] * record["h"]
    area_slack = (level["px"] - area) * 1000 // level["px"]
    layer_slack = (level["samples"] - record["samples"]) * 1000 // level["samples"]
    time_slack = (level["us"] - record["us"]) * 1000 // level["us"]
    score = SCORE_MAX - (area_slack + layer_slack + time_slack) // 4
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def _structure(records, postings, indexed):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": indexed,
    }


def build(records, meter=None):
    """File every record under the tiers it can serve."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    indexed = 0
    for record in records:
        meter.charge(1)
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(record["id"])
                indexed += 1
    return _structure(records, postings, indexed)


def _packed_records(records):
    """One compact list per record; field order fixed by ``_RECORD_FIELDS``."""
    return [[record[field] for field in _RECORD_FIELDS] for record in records]


def _unpacked_records(rows):
    return [dict(zip(_RECORD_FIELDS, row)) for row in rows]


def serialize(index):
    """Write the index out as deterministic bytes."""
    payload = {
        "magic": _MAGIC,
        "postings": {name: list(index["postings"].get(name, ())) for name in LEVEL_NAMES},
        "records": _packed_records(index["records"]),
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return _MAGIC.encode("ascii") + zlib.compress(raw, 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    data = bytes(data)
    if not data.startswith(_MAGIC.encode("ascii")):
        raise ValueError("unknown index payload")
    payload = json.loads(zlib.decompress(data[len(_MAGIC):]).decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    records = _unpacked_records(payload["records"])
    postings = {name: list(payload["postings"].get(name, ())) for name in LEVEL_NAMES}
    indexed = sum(len(ids) for ids in postings.values())
    return _structure(records, postings, indexed)

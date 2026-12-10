"""Pass budget estimates, tile tier postings and a compact payload.

Every accepted record is filed under the tiers it can actually serve; the
posting list of a tier is kept ordered best first so a request only has to walk
a short prefix.  The estimate is a percentage of the tier budget that reaches
the output, clamped to ``[0, SCORE_MAX]``.

Serialisation is a small deterministic binary payload: a header, the record
count and one packed record per line.  It carries no wall clock reading and no
derived data (postings are rebuilt on read), so writing the same records twice
produces the same bytes and a decoded payload re-encodes byte for byte.

One unit is charged per record filed.
"""

from __future__ import annotations

from . import Meter

KINDS = ('fs_basic', 'fs_pbr', 'fs_skin', 'fs_water')
_KIND_CODE = {name: position for position, name in enumerate(KINDS)}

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

_MAGIC = b"TB2"
_NUMBER_FIELDS = ("w", "h", "samples", "us")


def score_of(record, level):
    """Predicted score for one record at one tier, as a percentage."""
    area = record["w"] * record["h"]
    area_slack = (level["px"] - area) * 1000 // level["px"]
    layer_slack = (level["samples"] - record["samples"]) * 1000 // level["samples"]
    time_slack = (level["us"] - record["us"]) * 1000 // level["us"]
    score = 1000 - (area_slack + layer_slack + time_slack) // 4
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, level):
    """True when this record can serve the tier at all."""
    return (
        record["w"] * record["h"] <= level["px"]
        and record["samples"] <= level["samples"]
        and record["us"] <= level["us"]
    )


def _postings(records):
    """Ordered posting list per tier; best score first, ties by pass name."""
    postings = {}
    for level in LEVELS:
        rows = []
        for record in records:
            if feeds(record, level):
                rows.append((score_of(record, level), record["pass"], record["id"]))
        rows.sort(key=lambda row: (-row[0], row[1]))
        postings[level["name"]] = [row[2] for row in rows]
    return postings


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under the tiers it feeds; one unit per record."""
    meter = meter if meter is not None else Meter()
    records = list(records)
    meter.charge(len(records))
    return _structure(records, _postings(records))


def _varint(value):
    out = bytearray()
    while True:
        chunk = value & 0x7F
        value >>= 7
        if value:
            out.append(chunk | 0x80)
        else:
            out.append(chunk)
            return bytes(out)


def _read_varint(data, cursor):
    value = 0
    shift = 0
    while True:
        if cursor[0] >= len(data):
            raise ValueError("truncated index payload")
        byte = data[cursor[0]]
        cursor[0] += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value
        shift += 7


def serialize(index):
    """Write the records of an index out as deterministic bytes."""
    records = index["records"]
    out = bytearray(_MAGIC)
    out += _varint(len(records))
    for record in records:
        name = record["pass"].encode("ascii")
        if len(name) > 255:
            raise ValueError("pass name too long")
        out.append(len(name))
        out += name
        out.append(_KIND_CODE[record["shader"]])
        for field in _NUMBER_FIELDS:
            value = record[field]
            if value < 0:
                raise ValueError("negative %s" % field)
            out += _varint(value)
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    data = bytes(data)
    if data[:len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown index payload")
    cursor = [len(_MAGIC)]
    count = _read_varint(data, cursor)
    records = []
    for position in range(count):
        if cursor[0] >= len(data):
            raise ValueError("truncated index payload")
        name_length = data[cursor[0]]
        cursor[0] += 1
        end = cursor[0] + name_length
        if end > len(data):
            raise ValueError("truncated index payload")
        name = data[cursor[0]:end].decode("ascii")
        cursor[0] = end
        if cursor[0] >= len(data):
            raise ValueError("truncated index payload")
        kind_code = data[cursor[0]]
        cursor[0] += 1
        if kind_code >= len(KINDS):
            raise ValueError("unknown shader kind")
        record = {"id": position, "pass": name, "shader": KINDS[kind_code]}
        for field in _NUMBER_FIELDS:
            record[field] = _read_varint(data, cursor)
        records.append(record)
    if cursor[0] != len(data):
        raise ValueError("trailing index payload")
    return _structure(records, _postings(records))

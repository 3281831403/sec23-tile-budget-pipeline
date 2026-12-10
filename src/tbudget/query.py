"""Request validation and result assembly.

A request is validated in full before it can touch any state: exactly the three
documented keys, a tier that exists, an integer score floor inside
``[0, SCORE_MAX]`` and an integer limit inside ``[1, LIMIT_MAX]``.  ``bool`` is
explicitly refused even though it subclasses ``int``.  A refused request costs
nothing and changes nothing; the caller sees ``ok`` false.

Assembly walks the tier posting list, which is already ordered best first, and
stops as soon as it has the requested number of entries that clear the floor, so
the work is bounded by the answer size rather than the table size.  One unit is
charged per emitted hit.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("tier", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    tier = spec["tier"]
    if not isinstance(tier, str) or tier not in index_mod.LEVEL_BY_NAME:
        return False, "bad_tier"
    floor = spec["min_score"]
    if not _is_int(floor) or not 0 <= floor <= SCORE_MAX:
        return False, "bad_min_score"
    limit = spec["limit"]
    if not _is_int(limit) or not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["pass"],
        "tier": name,
        "score": score,
        "us": record["us"],
    }


def _assemble(index, spec, meter):
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    level = index_mod.LEVEL_BY_NAME[name]
    records = index["records"]
    hits = []
    for record_id in index["postings"].get(name, ()):
        record = records[record_id]
        score = index_mod.score_of(record, level)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break
    meter.charge(len(hits))
    return hits


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request."""
    ok, _reason = validate(spec)
    if not ok:
        return []
    meter = meter if meter is not None else Meter()
    cached = cache.get(spec)
    if cached is not None:
        return [dict(hit) for hit in cached]
    hits = _assemble(index, spec, meter)
    cache.put(spec, hits)
    return [dict(hit) for hit in hits]

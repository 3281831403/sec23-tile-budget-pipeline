"""Run summary.

The summary is the only thing most operators look at, so it stays small, flat
and deterministic: counters plus the busiest shaders.  Nothing that depends on
the wall clock or on identity leaks in, so the same run rendered twice gives the
same text byte for byte.

``total`` counts every raw line seen, accepted and refused alike.
"""

from __future__ import annotations

import json

TOP_SHADERS = 3


def _top_shaders(records, top=TOP_SHADERS):
    counts = {}
    for record in records:
        name = record["shader"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache_stats = state["cache"].stats()
    return {
        "passes": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "indexed": int(state["index"].get("indexed", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats.get("hits", 0)),
        "cache_misses": int(cache_stats.get("misses", 0)),
        "top_shaders": _top_shaders(state["records"]),
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)

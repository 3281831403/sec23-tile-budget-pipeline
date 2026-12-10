"""Bounded store for assembled request results.

An entry is keyed by everything that changes the answer: the tier, the score
floor and the limit.  A key that left the floor out would hand the same list to
two different requests, so the floor is part of the key.

The store is a bounded LRU: reading or writing an entry makes it the newest and,
when a fresh key arrives at capacity, the least recently used entry leaves.
Capacity zero keeps nothing, which is a valid configuration rather than an
error.  Values are handed back as copies so a caller cannot mutate a resident.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("min_score"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return [dict(hit) for hit in self._data[key]]
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key in self._data:
            self._data.move_to_end(key)
        else:
            while len(self._data) >= self.capacity:
                self._data.popitem(last=False)
        self._data[key] = list(value)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)

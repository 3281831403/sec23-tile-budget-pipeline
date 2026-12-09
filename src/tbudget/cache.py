"""Bounded store for assembled request results.

The key of an entry is the whole request: tier, score floor and limit all decide
the result, so all three take part.  When the store is full the least recently
used entry is dropped, so a burst of distinct requests cannot grow it without
bound and a repeated request still finds its answer.

Values are stored immutably (as tuples) and handed back as fresh lists, so a
caller can never mutate a resident answer and poison a later request.  A
capacity of zero or less stores nothing.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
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
            return list(self._data[key])
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        self._data[key] = tuple(value)
        self._data.move_to_end(key)
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)

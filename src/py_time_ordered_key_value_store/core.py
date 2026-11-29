"""Time ordered key value store.

Entries are stored by key and indexed by a monotonically increasing
sequence number drawn from an injectable clock. The clock returns an
integer tick rather than a wall-clock float so that ordering is exact
and tests are deterministic.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple


@dataclass(frozen=True)
class Entry:
    """A single stored value together with the tick at which it was written."""

    key: str
    value: Any
    tick: int
    sequence: int = field(compare=False, default=0)


class TimeOrderedStore:
    """A key-value store indexed by insertion order.

    The store keeps one entry per key. Writing an existing key replaces the
    previous entry but assigns a fresh tick, so the old position in the
    timeline is dropped. This is the documented interpretation: the store
    indexes *current* entries by their *latest* insertion time, not the full
    history of writes.

    Ticks come from ``clock``, a callable returning an integer. Pass a fake
    clock in tests to keep behaviour deterministic. Ticks must be
    non-decreasing across calls; if a clock ever returns a value smaller than
    the previous tick, the store raises ``ValueError`` rather than silently
    producing an out-of-order index.
    """

    def __init__(self, clock: Optional[Callable[[], int]] = None) -> None:
        # A single shared counter is the safest default: it is monotonic even
        # if the process clock jumps backwards, and it costs nothing.
        self._counter = 0

        def _default_clock() -> int:
            self._counter += 1
            return self._counter

        self._clock: Callable[[], int] = clock if clock is not None else _default_clock
        self._entries: Dict[str, Entry] = {}
        # Parallel arrays: ticks[i] is the tick of entries[i]. Kept sorted so
        # bisect can answer range queries without scanning every entry.
        self._ticks: List[int] = []
        self._ordered: List[Entry] = []
        self._last_tick: Optional[int] = None
        self._sequence = 0

    def _next_tick(self) -> int:
        tick = self._clock()
        if not isinstance(tick, int) or isinstance(tick, bool):
            raise TypeError("clock must return an int")
        if self._last_tick is not None and tick < self._last_tick:
            raise ValueError(
                "clock returned %d after %d; ticks must be non-decreasing"
                % (tick, self._last_tick)
            )
        self._last_tick = tick
        return tick

    def put(self, key: str, value: Any) -> Entry:
        """Store ``value`` under ``key`` and return the resulting entry.

        Replacing an existing key removes the previous entry from the time
        index before inserting the new one.
        """
        if not isinstance(key, str):
            raise TypeError("key must be a str")
        tick = self._next_tick()
        self._sequence += 1
        entry = Entry(key=key, value=value, tick=tick, sequence=self._sequence)

        old = self._entries.get(key)
        if old is not None:
            self._remove_from_index(old)

        self._entries[key] = entry
        # Ticks are non-decreasing, so the new tick belongs at the end of the
        # tick array. Inserting the entry at the same position preserves
        # insertion order for equal ticks, which is what range queries and
        # iteration promise.
        idx = bisect.bisect_right(self._ticks, tick)
        self._ticks.insert(idx, tick)
        self._ordered.insert(idx, entry)
        return entry

    def get(self, key: str, default: Any = None) -> Any:
        """Return the value stored under ``key``, or ``default`` if absent."""
        entry = self._entries.get(key)
        if entry is None:
            return default
        return entry.value

    def entry(self, key: str) -> Optional[Entry]:
        """Return the full entry for ``key``, or ``None`` if absent."""
        return self._entries.get(key)

    def delete(self, key: str) -> bool:
        """Remove ``key``. Returns True if it was present."""
        entry = self._entries.pop(key, None)
        if entry is None:
            return False
        self._remove_from_index(entry)
        return True

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def __len__(self) -> int:
        return len(self._entries)

    def _remove_from_index(self, entry: Entry) -> None:
        # Locate by tick, then disambiguate equal ticks by identity. Equal
        # ticks are possible when a fake clock is frozen, so identity is the
        # only reliable discriminator.
        idx = bisect.bisect_left(self._ticks, entry.tick)
        while idx < len(self._ordered):
            candidate = self._ordered[idx]
            if candidate.tick != entry.tick:
                break
            if candidate is entry:
                del self._ticks[idx]
                del self._ordered[idx]
                return
            idx += 1
        raise KeyError("entry %r missing from index" % (entry.key,))

    def range(self, start: int, end: int, inclusive: bool = True) -> List[Entry]:
        """Return entries whose tick falls in ``[start, end]`` (or ``[start, end)``).

        ``inclusive=False`` makes the upper bound exclusive. Results are
        ordered by tick, then by insertion sequence for equal ticks.
        """
        if start > end:
            return []
        left = bisect.bisect_left(self._ticks, start)
        if inclusive:
            right = bisect.bisect_right(self._ticks, end)
        else:
            right = bisect.bisect_left(self._ticks, end)
        return list(self._ordered[left:right])

    def latest(self, n: int) -> List[Entry]:
        """Return the ``n`` most recently inserted entries, newest first.

        ``n`` is clamped to the number of entries. Negative ``n`` yields an
        empty list rather than raising, which keeps callers simple.
        """
        if n <= 0:
            return []
        if n >= len(self._ordered):
            selected = self._ordered
        else:
            selected = self._ordered[len(self._ordered) - n:]
        return list(reversed(selected))

    def keys(self) -> List[str]:
        """Return all keys in insertion order."""
        return [entry.key for entry in self._ordered]

    def values(self) -> List[Any]:
        """Return all values in insertion order."""
        return [entry.value for entry in self._ordered]

    def items(self) -> List[Tuple[str, Any]]:
        """Return all (key, value) pairs in insertion order."""
        return [(entry.key, entry.value) for entry in self._ordered]

    def __iter__(self) -> Iterator[Entry]:
        return iter(self._ordered)

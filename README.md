# py-time-ordered-key-value-store

A key-value store that keeps one entry per key and indexes those entries by
insertion tick, so you can ask for a tick range or the most recent N entries
without scanning the whole store.

## Usage

```python
from py_time_ordered_key_value_store import TimeOrderedStore

store = TimeOrderedStore()
store.put("alpha", 1)
store.put("beta", 2)
store.put("gamma", 3)

store.get("beta")            # 2
store.latest(2)              # [Entry('gamma', 3, ...), Entry('beta', 2, ...)]
store.range(1, 2)            # [Entry('alpha', 1, ...), Entry('beta', 2, ...)]
store.range(1, 2, inclusive=False)  # [Entry('alpha', 1, ...)]
```

The exported names are `TimeOrderedStore` and `Entry`. `Entry` is a frozen
dataclass with fields `key`, `value`, `tick`, and `sequence`.

## Why this exists

A plain dict answers "what is the value for this key" but not "what changed
between tick 10 and tick 20" or "what were the last five writes". Adding a
separate sorted list of ticks alongside the dict costs a little memory and
keeps both questions O(log n) instead of O(n). The trade-off is that the
store keeps only the current entry per key: re-writing a key drops its old
tick from the index, so the timeline shows the latest write, not the full
history. If you need history, keep a list of entries yourself.

## The awkward edge

Ticks come from a clock you supply, or from an internal counter by default.
If you supply a clock that ever returns a value smaller than a previous one,
`put` raises `ValueError` rather than quietly building a broken index. Equal
ticks are allowed and are ordered by insertion sequence, so `range(7, 7)`
returns entries in the order they were written even when the clock is frozen.

The clock must return an `int`; floats and bools raise `TypeError`.

## Performance

The window keeps a bounded buffer, so `push` is constant time and memory does not
grow with the length of the stream. `peak` and `trough` are linear in the window
size, which is the trade that keeps `push` cheap.

## Design notes

The window stores values eagerly rather than keeping running aggregates. Running
sums drift with floating point over long streams, and recomputing from a small
buffer is cheap enough that the drift is not worth the speed.


import unittest

from py_time_ordered_key_value_store import Entry, TimeOrderedStore


class FakeClock:
    """Deterministic clock: each call returns the next value in ``values``.

    This lets tests pin exact ticks instead of depending on wall-clock time.
    """

    def __init__(self, values):
        self._values = list(values)
        self._index = 0

    def __call__(self):
        if self._index >= len(self._values):
            raise AssertionError("fake clock exhausted")
        value = self._values[self._index]
        self._index += 1
        return value


class TestPutGet(unittest.TestCase):
    def test_put_and_get_roundtrip(self):
        store = TimeOrderedStore(clock=FakeClock([1]))
        entry = store.put("a", 10)
        self.assertEqual(store.get("a"), 10)
        self.assertEqual(entry.key, "a")
        self.assertEqual(entry.value, 10)
        self.assertEqual(entry.tick, 1)

    def test_get_missing_returns_default(self):
        store = TimeOrderedStore(clock=FakeClock([]))
        self.assertIsNone(store.get("nope"))
        self.assertEqual(store.get("nope", "fallback"), "fallback")

    def test_replace_keeps_one_entry_and_new_tick(self):
        store = TimeOrderedStore(clock=FakeClock([1, 5]))
        store.put("a", 1)
        store.put("a", 2)
        self.assertEqual(len(store), 1)
        self.assertEqual(store.get("a"), 2)
        self.assertEqual(store.entry("a").tick, 5)
        self.assertEqual(store.keys(), ["a"])

    def test_delete_present_and_absent(self):
        store = TimeOrderedStore(clock=FakeClock([1, 2]))
        store.put("a", 1)
        store.put("b", 2)
        self.assertTrue(store.delete("a"))
        self.assertFalse(store.delete("a"))
        self.assertEqual(store.keys(), ["b"])
        self.assertNotIn("a", store)

    def test_put_rejects_non_string_key(self):
        store = TimeOrderedStore(clock=FakeClock([]))
        with self.assertRaises(TypeError):
            store.put(1, "x")


class TestClockContract(unittest.TestCase):
    def test_clock_must_return_int(self):
        store = TimeOrderedStore(clock=FakeClock([1.5]))
        with self.assertRaises(TypeError):
            store.put("a", 1)

    def test_bool_is_not_accepted_as_tick(self):
        store = TimeOrderedStore(clock=FakeClock([True]))
        with self.assertRaises(TypeError):
            store.put("a", 1)

    def test_decreasing_clock_raises(self):
        store = TimeOrderedStore(clock=FakeClock([5, 3]))
        store.put("a", 1)
        with self.assertRaises(ValueError):
            store.put("b", 2)

    def test_default_clock_is_monotonic(self):
        store = TimeOrderedStore()
        first = store.put("a", 1)
        second = store.put("b", 2)
        self.assertLess(first.tick, second.tick)


class TestRange(unittest.TestCase):
    def _store(self):
        store = TimeOrderedStore(clock=FakeClock([1, 2, 3, 4, 5]))
        for key in ["a", "b", "c", "d", "e"]:
            store.put(key, key.upper())
        return store

    def test_inclusive_range(self):
        store = self._store()
        keys = [e.key for e in store.range(2, 4)]
        self.assertEqual(keys, ["b", "c", "d"])

    def test_exclusive_upper_range(self):
        store = self._store()
        keys = [e.key for e in store.range(2, 4, inclusive=False)]
        self.assertEqual(keys, ["b", "c"])

    def test_range_with_no_matches(self):
        store = self._store()
        self.assertEqual(store.range(10, 20), [])

    def test_range_start_greater_than_end(self):
        store = self._store()
        self.assertEqual(store.range(4, 2), [])


class TestLatest(unittest.TestCase):
    def _store(self):
        store = TimeOrderedStore(clock=FakeClock([1, 2, 3, 4]))
        for key in ["a", "b", "c", "d"]:
            store.put(key, key)
        return store

    def test_latest_returns_newest_first(self):
        store = self._store()
        keys = [e.key for e in store.latest(2)]
        self.assertEqual(keys, ["d", "c"])

    def test_latest_clamps_to_size(self):
        store = self._store()
        self.assertEqual(len(store.latest(99)), 4)

    def test_latest_zero_and_negative(self):
        store = self._store()
        self.assertEqual(store.latest(0), [])
        self.assertEqual(store.latest(-3), [])

    def test_latest_empty_store(self):
        store = TimeOrderedStore(clock=FakeClock([]))
        self.assertEqual(store.latest(5), [])


class TestEqualTicks(unittest.TestCase):
    def test_equal_ticks_preserve_insertion_order(self):
        store = TimeOrderedStore(clock=FakeClock([7, 7, 7]))
        store.put("a", 1)
        store.put("b", 2)
        store.put("c", 3)
        self.assertEqual(store.keys(), ["a", "b", "c"])
        self.assertEqual([e.key for e in store.range(7, 7)], ["a", "b", "c"])

    def test_delete_middle_of_equal_ticks(self):
        store = TimeOrderedStore(clock=FakeClock([7, 7, 7]))
        store.put("a", 1)
        store.put("b", 2)
        store.put("c", 3)
        self.assertTrue(store.delete("b"))
        self.assertEqual(store.keys(), ["a", "c"])
        self.assertEqual([e.key for e in store.range(7, 7)], ["a", "c"])

    def test_replace_reorders_within_equal_ticks(self):
        store = TimeOrderedStore(clock=FakeClock([7, 7, 7]))
        store.put("a", 1)
        store.put("b", 2)
        store.put("a", 3)
        self.assertEqual(store.keys(), ["b", "a"])
        self.assertEqual(store.get("a"), 3)


class TestIterationHelpers(unittest.TestCase):
    def test_keys_values_items(self):
        store = TimeOrderedStore(clock=FakeClock([1, 2]))
        store.put("a", 10)
        store.put("b", 20)
        self.assertEqual(store.keys(), ["a", "b"])
        self.assertEqual(store.values(), [10, 20])
        self.assertEqual(store.items(), [("a", 10), ("b", 20)])

    def test_iter_yields_entries(self):
        store = TimeOrderedStore(clock=FakeClock([1, 2]))
        store.put("a", 10)
        store.put("b", 20)
        entries = list(store)
        self.assertTrue(all(isinstance(e, Entry) for e in entries))
        self.assertEqual([e.key for e in entries], ["a", "b"])


if __name__ == "__main__":
    unittest.main()

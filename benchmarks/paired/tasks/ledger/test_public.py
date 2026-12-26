import unittest

from solution import apply


class Public(unittest.TestCase):
    def test_replay(self):
        events = [("a", "book", 3), ("a", "book", 3)]
        self.assertEqual(apply({}, events), {"book": 3})

    def test_stock(self):
        self.assertEqual(apply({"book": 3}, [("b", "book", -3)]), {"book": 0})

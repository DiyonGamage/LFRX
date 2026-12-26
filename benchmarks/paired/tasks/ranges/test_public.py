import unittest

from solution import normalize


class Public(unittest.TestCase):
    def test_overlap(self):
        self.assertEqual(normalize([(0, 4), (2, 7)]), [(0, 7)])

    def test_touch(self):
        self.assertEqual(normalize([(2, 4), (0, 2)]), [(0, 4)])

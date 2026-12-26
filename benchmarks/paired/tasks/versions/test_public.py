import unittest

from solution import compare


class Public(unittest.TestCase):
    def test_patch_number(self):
        self.assertEqual(compare("1.0.9", "1.0.10"), -1)

    def test_release(self):
        self.assertEqual(compare("1.0.0", "1.0.0-rc.1"), 1)

import unittest

from solution import slugify


class Public(unittest.TestCase):
    def test_words(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_cleanup(self):
        self.assertEqual(slugify("..A / B!!"), "a-b")

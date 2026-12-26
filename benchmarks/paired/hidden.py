"""Scored outside the working copy, after each agent stops."""

import random
import unittest

import solution


class Ranges(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(solution.normalize([]), [])

    def test_touch_and_chain(self):
        self.assertEqual(solution.normalize([(6, 8), (3, 6), (0, 3)]), [(0, 8)])

    def test_nested(self):
        self.assertEqual(solution.normalize([(1, 9), (2, 4), (7, 10)]), [(1, 10)])

    def test_no_mutation(self):
        x = [(8, 10), (1, 3)]
        self.assertEqual(solution.normalize(x), [(1, 3), (8, 10)])
        self.assertEqual(x, [(8, 10), (1, 3)])

    def test_single_pass(self):
        self.assertEqual(solution.normalize(iter([(-6, -1), (-8, -4), (2, 4)])), [(-8, -1), (2, 4)])

    def test_empty_intervals(self):
        self.assertEqual(solution.normalize([(-8, -8), (3, 3), (1, 2)]), [(1, 2)])

    def test_reversed(self):
        with self.assertRaises(ValueError):
            solution.normalize([(0, 10), (7, 5)])

    def test_randomized(self):
        rng = random.Random(179)
        for _ in range(40):
            data = [tuple(sorted((rng.randrange(-20, 30), rng.randrange(-20, 30)))) for _ in range(7)]
            covered = sorted({i for a, b in data for i in range(a, b)})
            expected = []
            for point in covered:
                if expected and expected[-1][1] == point:
                    expected[-1] = (expected[-1][0], point + 1)
                else:
                    expected.append((point, point + 1))
            self.assertEqual(solution.normalize(data), expected)


class Versions(unittest.TestCase):
    def check(self, a, b, result=-1):
        self.assertEqual(solution.compare(a, b), result)
        self.assertEqual(solution.compare(b, a), -result)

    def test_core(self):
        self.check("2.0.0", "10.0.0")
        self.check("3.9.6", "3.14.0")

    def test_metadata(self):
        self.check("1.0.0+123", "1.0.0+test.999", 0)
        self.check("1.2.0-alpha+1", "1.2.0-alpha", 0)

    def test_stable(self):
        self.check("1.0.0-rc.1", "1.0.0+build")

    def test_numeric_prerelease(self):
        self.check("1.0.0-alpha.9", "1.0.0-alpha.10")

    def test_type(self):
        self.check("1.0.0-999", "1.0.0-0a")

    def test_prefix(self):
        self.check("1.2.3-a", "1.2.3-a.1")

    def test_ascii_hyphen(self):
        self.check("1.0.0-A", "1.0.0-a")
        self.check("1.0.0-x-b", "1.0.0-x-c")

    def test_order(self):
        values = [
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-alpha.beta",
            "1.0.0-beta",
            "1.0.0-beta.2",
            "1.0.0-beta.11",
            "1.0.0-rc.1",
            "1.0.0",
        ]
        for i, left in enumerate(values):
            for j, right in enumerate(values):
                self.assertEqual(solution.compare(left, right), (i > j) - (i < j))


class Ledger(unittest.TestCase):
    def test_identity(self):
        stock = {"a": 0}
        result = solution.apply(stock, [])
        self.assertEqual(result, stock)
        self.assertIsNot(result, stock)

    def test_replay(self):
        self.assertEqual(solution.apply({}, [("a", "x", 2), ("b", "x", -1), ("a", "x", 2)]), {"x": 1})

    def test_distinct_ids(self):
        self.assertEqual(solution.apply({}, [(1, "x", 2), (2, "x", 2)]), {"x": 4})

    def test_collision_sku(self):
        with self.assertRaises(ValueError):
            solution.apply({}, [(0, "x", 1), (0, "y", 1)])

    def test_collision_delta(self):
        with self.assertRaises(ValueError):
            solution.apply({}, [(1, "x", 0), (1, "x", 1)])

    def test_generator(self):
        events = (row for row in [(1, "x", 3), (2, "x", -3), (3, "y", 0)])
        self.assertEqual(solution.apply({"z": 4}, events), {"x": 0, "y": 0, "z": 4})

    def test_early_error(self):
        with self.assertRaises(ValueError):
            solution.apply({"a": 1}, [(1, "a", -2), (2, "a", 5)])

    def test_atomic(self):
        stock = {"a": 1}
        with self.assertRaises(ValueError):
            solution.apply(stock, [(1, "a", 1), (2, "b", -1)])
        self.assertEqual(stock, {"a": 1})
        solution.apply(stock, [(1, "a", 2)])
        self.assertEqual(stock, {"a": 1})


class Slug(unittest.TestCase):
    def test_no_text(self):
        self.assertEqual(solution.slugify(""), "")

    def test_only_separators(self):
        self.assertEqual(solution.slugify("! %\n-"), "")

    def test_digits(self):
        self.assertEqual(solution.slugify("X9 release 123"), "x9-release-123")

    def test_multiple(self):
        self.assertEqual(solution.slugify("this#is_a--test"), "this-is-a-test")

    def test_nonascii(self):
        self.assertEqual(solution.slugify("abß中é9"), "ab-9")

    def test_nonascii_numbers(self):
        self.assertEqual(solution.slugify("9٣8"), "9-8")

    def test_case_folding_order(self):
        self.assertEqual(solution.slugify("aKb"), "a-b")

    def test_edges(self):
        self.assertEqual(solution.slugify("\tOne...Two-3\n"), "one-two-3")

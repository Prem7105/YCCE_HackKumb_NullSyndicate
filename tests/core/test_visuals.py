import unittest

from visual_state import SceneError, SearchCursor, binary_search_steps, build_scene


class VisualTests(unittest.TestCase):
    def test_search_endpoints_duplicates_and_single(self):
        for values, target, index in [
            ([1, 3, 7, 10, 19], 1, 0), ([1, 3, 7, 10, 19], 7, 2),
            ([1, 3, 7, 10, 19], 19, 4), ([1, 3, 3, 5], 3, 1),
            ([18], 18, 0),
        ]:
            with self.subTest(values=values, target=target):
                final = binary_search_steps(values, target)[-1]
                self.assertEqual((final["result"], final["mid"]), ("found", index))
                self.assertEqual(final["line"], 4)

    def test_search_missing_and_unsorted(self):
        for values, target in [([2, 4, 7, 9], 8), ([1], -1), ([1], 3)]:
            final = binary_search_steps(values, target)[-1]
            self.assertEqual(final["result"], "missing")
            self.assertGreater(final["low"], final["high"])
            self.assertNotIn("mid", final)
        for values in ([2, 1], [], [True], [float("nan")], list(range(17))):
            with self.assertRaises(SceneError):
                binary_search_steps(values, 2)

    def test_navigation_and_changed_target(self):
        cursor = SearchCursor.start([3, 6, 9, 27], 27)
        second = cursor.move(1)
        self.assertEqual(second.move(-1).scene(), cursor.scene())
        self.assertIn("= 1", second.explain_midpoint()["expression"])
        changed = SearchCursor.start(cursor.values, 3)
        self.assertEqual(changed.scene()["step"], 1)
        self.assertEqual(changed.scene()["target"], 3)
        resumed = second.move(0)
        self.assertEqual(resumed.index, second.index)

    def test_formula_and_code(self):
        formula = build_scene({"type": "formula"}, {"formula": "F = m a"})
        self.assertEqual(formula["expression"], "F = m a")
        code = build_scene({"type": "code", "lines": ["low = 0"], "line": 1})
        self.assertEqual(code["type"], "code")

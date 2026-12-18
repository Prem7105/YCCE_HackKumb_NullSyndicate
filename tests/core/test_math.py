import unittest

import sympy as sp

from math_engine import MathError, calculate, grade_quantity, modify


OHM_LAW = {
    "operation": "calculate", "target": "V", "relation": {"op": "multiply", "args": ["I", "R"]},
    "variables": {"I": {"value": 2, "unit": "ampere"}, "R": {"value": 10, "unit": "ohm"}},
}


class MathTests(unittest.TestCase):
    def test_ohm_law_and_confirmed_edits(self):
        result = calculate(OHM_LAW)
        self.assertTrue(result["verified"])
        self.assertEqual((result["value"], result["unit"]), (20, "volt"))
        _, halved = modify(OHM_LAW, {"variable": "I", "operation": "multiply", "factor": 0.5})
        self.assertEqual(halved["value"], 10)
        _, edited = modify(OHM_LAW, {"variable": "I", "operation": "set", "value": 500, "unit": "mA"})
        self.assertEqual(edited["value"], 5)
        self.assertIn("5 V", edited["scene"]["steps"][-1])
        self.assertEqual(OHM_LAW["variables"]["I"]["value"], 2)

    def test_derivative(self):
        request = {
            "operation": "differentiate", "expression": {"op": "multiply", "args": [
                {"op": "power", "args": ["x", 2]}, {"op": "sin", "args": ["x"]},
            ]},
        }
        x = sp.Symbol("x", real=True)
        self.assertEqual(calculate(request)["value"], str(2*x*sp.sin(x) + x*x*sp.cos(x)))

    def test_quadratic_integral_conversion_and_matrix(self):
        self.assertEqual(calculate({
            "operation": "solve", "expression": {"op": "subtract", "args": [
                {"op": "power", "args": ["x", 2]}, 4,
            ]},
        })["value"], ["-2", "2"])
        self.assertEqual(calculate({"operation": "integrate", "expression": "x", "bounds": [0, 2]})["value"], "2")
        self.assertEqual(calculate({"operation": "integrate", "expression": {"op": "sin", "args": ["x"]}})["value"], "-cos(x)")
        self.assertEqual(calculate({"operation": "convert", "value": 500, "from_unit": "mA", "to_unit": "A"})["value"], 0.5)
        self.assertEqual(calculate({"operation": "matrix", "action": "determinant", "left": [[2, 3], [4, 1]]})["value"], "-10")
        self.assertEqual(calculate({"operation": "percentage", "percent": 30, "value": 40})["value"], 12)

    def test_invalid_operations(self):
        with self.assertRaises(MathError):
            modify(OHM_LAW, {"variable": "I", "operation": "set", "value": 500, "unit": "m"})
        with self.assertRaises(MathError):
            modify(OHM_LAW, {"variable": "V", "operation": "set", "value": 50})
        for request in (
            {"operation": "calculate", "relation": {"op": "divide", "args": [3, 0]}},
            {"operation": "calculate", "relation": True},
            {"operation": "calculate", "relation": {"op": "power", "args": [2, 8000000]}},
            {**OHM_LAW, "output_unit": "second"},
            {"operation": "matrix", "action": "inverse", "left": [[0]]},
            {"operation": "factor", "expression": "x**2"},
        ):
            with self.subTest(request=request), self.assertRaises(MathError):
                calculate(request)

    def test_numerical_grading_distinguishes_unclear_answers(self):
        expected = {"value": 0.5, "unit": "ampere"}
        self.assertEqual(grade_quantity("उत्तर ५०० milliampere आहे", expected), "correct")
        self.assertEqual(grade_quantity("0.4 ampere", expected), "unresolved")
        self.assertEqual(grade_quantity("500", expected), "ungraded")
        self.assertEqual(grade_quantity("unclear", expected), "ungraded")

    def test_rejects_complexity(self):
        node = 1
        for _ in range(10):
            node = {"op": "multiply", "args": [node, 1]}
        with self.assertRaises(MathError):
            calculate({"operation": "calculate", "relation": node})

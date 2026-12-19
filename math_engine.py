"""Deterministic verification of bounded, explicitly supplied relations."""
import re
from dataclasses import dataclass

import pint
import sympy as sp
from sympy.matrices.exceptions import MatrixError

REGISTRY = pint.UnitRegistry()
MAX_MAGNITUDE = 1e12
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,15}\Z")
UNITS = {
    "": "dimensionless", "dimensionless": "dimensionless", "%": "percent", "percent": "percent",
    "a": "ampere", "amp": "ampere", "ampere": "ampere", "amperes": "ampere",
    "एम्पियर": "ampere", "अँपिअर": "ampere", "अॅम्पिअर": "ampere",
    "ua": "microampere", "µa": "microampere", "μa": "microampere", "microampere": "microampere",
    "ka": "kiloampere", "kiloampere": "kiloampere",
    "ma": "milliampere", "milliamp": "milliampere", "milliampere": "milliampere", "milliamperes": "milliampere",
    "v": "volt", "volt": "volt", "volts": "volt", "mv": "millivolt", "millivolt": "millivolt",
    "kv": "kilovolt", "kilovolt": "kilovolt",
    "वोल्ट": "volt", "व्होल्ट": "volt", "मिलीएम्पियर": "milliampere",
    "ω": "ohm", "ohm": "ohm", "ohms": "ohm", "kω": "kiloohm", "kiloohm": "kiloohm", "kohm": "kiloohm",
    "ओम": "ohm", "ओहम": "ohm",
    "w": "watt", "watt": "watt", "kw": "kilowatt", "kilowatt": "kilowatt",
    "s": "second", "second": "second", "seconds": "second", "ms": "millisecond",
    "millisecond": "millisecond", "min": "minute", "minute": "minute", "h": "hour", "hour": "hour",
    "m": "meter", "meter": "meter", "metre": "meter", "km": "kilometer", "kilometer": "kilometer",
    "cm": "centimeter", "centimeter": "centimeter", "mm": "millimeter", "millimeter": "millimeter",
    "g": "gram", "gram": "gram", "kg": "kilogram", "kilogram": "kilogram",
    "hz": "hertz", "hertz": "hertz", "khz": "kilohertz", "kilohertz": "kilohertz",
    "µf": "microfarad", "μf": "microfarad", "uf": "microfarad", "microfarad": "microfarad",
    "µs": "microsecond", "μs": "microsecond", "us": "microsecond", "microsecond": "microsecond",
    "n": "newton", "newton": "newton", "j": "joule", "joule": "joule", "pa": "pascal", "pascal": "pascal",
    "f": "farad", "farad": "farad", "henry": "henry", "coulomb": "coulomb",
    "m/s": "meter / second", "meter / second": "meter / second",
    "km/h": "kilometer / hour", "kilometer / hour": "kilometer / hour",
    "m/s^2": "meter / second ** 2", "m/s\u00b2": "meter / second ** 2",
    "m/s2": "meter / second ** 2", "meter / second ** 2": "meter / second ** 2",
    "meters per second squared": "meter / second ** 2",
    "metres per second squared": "meter / second ** 2",
    "meters per second": "meter / second", "metres per second": "meter / second",
    "meters": "meter", "metres": "meter", "kilograms": "kilogram", "watts": "watt",
    "newtons": "newton", "joules": "joule", "coulombs": "coulomb",
    "k": "kelvin", "kelvin": "kelvin", "°c": "degree_Celsius",
    "celsius": "degree_Celsius", "degree_celsius": "degree_Celsius",
    "°f": "degree_Fahrenheit", "fahrenheit": "degree_Fahrenheit", "degree_fahrenheit": "degree_Fahrenheit",
}
TARGET_UNITS = {"V": "volt", "I": "ampere", "R": "ohm", "P": "watt"}
BINARY = {"add": "+", "subtract": "−", "multiply": "×", "divide": "÷", "power": "^"}
TRIG = {"sin": sp.sin, "cos": sp.cos, "exp": sp.exp}


class MathError(ValueError):
    """Unsupported, ambiguous, or invalid mathematical input."""


def number(value):
    if type(value) not in (int, float) or not -MAX_MAGNITUDE <= value <= MAX_MAGNITUDE:
        raise MathError("Expected a finite number in the supported range.")
    return value


def quantity(value, name):
    if (not isinstance(name, str) or len(name) > 64 or name.strip().casefold() not in UNITS
            or name.strip() in {"MA", "MV", "MS", "MM"}):
        raise MathError("Unknown or unsupported unit.")
    return REGISTRY.Quantity(number(value), UNITS[name.strip().casefold()])


def display(value: float) -> str:
    return f"{value:.12g}"


def show_unit(unit) -> str:
    return "" if str(unit) == "dimensionless" else f" {unit:~}"


@dataclass(frozen=True)
class Result:
    value: float | str | list
    unit: str
    formula: str
    steps: list[str]

    def payload(self) -> dict:
        return {
            "verified": True, "value": self.value, "unit": self.unit,
            "formula": self.formula, "steps": self.steps,
            "scene": {"type": "formula", "title": "Verified calculation",
                      "expression": self.formula, "steps": self.steps},
        }


class Expression:
    def __init__(self, values, *, symbolic=False, polynomial=False):
        self.values = values
        self.symbolic = symbolic
        self.polynomial = polynomial
        self.nodes = 0

    def build(self, node, depth=0):
        self.nodes += 1
        if self.nodes > 40 or depth > 8:
            raise MathError("Expression is too complex.")
        if type(node) in (int, float):
            value = number(node)
            return (sp.Rational(str(value)) if self.symbolic else quantity(value, "")), display(value)
        if isinstance(node, str):
            if len(node) > 16 or node not in self.values:
                raise MathError("Expression references an unknown variable.")
            return self.values[node], node
        if not isinstance(node, dict) or set(node) != {"op", "args"}:
            raise MathError("Expected a structured expression.")
        operation, args = node["op"], node["args"]
        if not isinstance(operation, str) or not isinstance(args, list):
            raise MathError("Invalid expression operation.")
        if operation in TRIG and self.symbolic and not self.polynomial and len(args) == 1:
            if not isinstance(args[0], str) or args[0] not in self.values:
                raise MathError("Trigonometric and exponential arguments must be the selected variable.")
            value, text = self.build(args[0], depth + 1)
            return TRIG[operation](value), f"{operation}({text})"
        if operation not in BINARY or len(args) != 2:
            raise MathError("Unsupported expression operation.")
        if operation == "power":
            exponent = args[1]
            if type(exponent) is not int or not 0 <= exponent <= 8:
                raise MathError("Exponent must be an integer from 0 to 8.")
            # Limit symbolic polynomial growth even when powers are nested.
            if self.symbolic and not isinstance(args[0], str):
                raise MathError("Symbolic powers require a single variable base.")
        if self.polynomial and operation == "divide" and type(args[1]) not in (int, float):
            raise MathError("Polynomial division requires a constant denominator.")
        left, a = self.build(args[0], depth + 1)
        right, b = self.build(args[1], depth + 1)
        if operation == "add":
            result = left + right
        elif operation == "subtract":
            result = left - right
        elif operation == "multiply":
            result = left * right
        elif operation == "divide":
            if right == 0 or not self.symbolic and right.magnitude == 0:
                raise MathError("Division by zero.")
            result = left / right
        else:
            result = left ** args[1]
        if not self.symbolic:
            number(result.magnitude)
        return result, f"({a} {BINARY[operation]} {b})"


def numeric(request):
    operation = request["operation"]
    if operation == "convert":
        original = quantity(request.get("value"), request.get("from_unit"))
        destination = quantity(1, request.get("to_unit")).units
        result = original.to(destination)
        text = f"{display(original.magnitude)}{show_unit(original.units)} = {display(result.magnitude)}{show_unit(result.units)}"
        return Result(number(result.magnitude), str(result.units), text, [text])
    if operation == "probability":
        favorable, outcomes = request.get("favorable"), request.get("outcomes")
        if (type(favorable) is not int or type(outcomes) is not int
                or not 0 <= favorable <= outcomes <= MAX_MAGNITUDE or outcomes == 0):
            raise MathError("Expected favorable counts from a positive number of equally likely outcomes.")
        probability = favorable / outcomes
        formula = f"P = {favorable} / {outcomes}"
        return Result(probability, "", formula, [formula, f"P = {display(probability)}"])
    if operation == "percentage":
        part = number(request.get("percent"))
        base = quantity(request.get("value"), request.get("unit", ""))
        result = base * (part / 100)
        text = f"{display(part)}% × {display(base.magnitude)} = {display(result.magnitude)}{show_unit(result.units)}"
        return Result(number(result.magnitude), str(result.units), text, [text])

    target = request.get("target", "result")
    if not isinstance(target, str) or not IDENTIFIER.fullmatch(target):
        raise MathError("Select a single target variable.")
    variables = request.get("variables", {})
    if not isinstance(variables, dict) or len(variables) > 12 or target in variables:
        raise MathError("Variables must be bounded and the target must be unknown.")
    values = {}
    for name, spec in variables.items():
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or not isinstance(spec, dict):
            raise MathError("Invalid variable declaration.")
        values[name] = quantity(spec.get("value"), spec.get("unit", ""))
    relation, label = Expression(values).build(request.get("relation"))
    expected_unit = TARGET_UNITS.get(target)
    output_unit = request.get("output_unit")
    if output_unit is None:
        output_unit = expected_unit
    elif expected_unit is not None and output_unit != expected_unit:
        relation.to(expected_unit)
    result = relation.to(quantity(1, output_unit).units) if output_unit is not None else relation.to_base_units()
    formula = f"{target} = {label.removeprefix('(').removesuffix(')')}" if isinstance(request.get("relation"), dict) else f"{target} = {label}"
    substitutions = ", ".join(
        f"{name} = {display(value.magnitude)}{show_unit(value.units)}" for name, value in values.items()
    )
    steps = [formula]
    if substitutions:
        steps.append(substitutions)
    steps.append(f"{target} = {display(result.magnitude)}{show_unit(result.units)}")
    return Result(number(result.magnitude), str(result.units), formula, steps)


def antiderivative(expression, symbol):
    if expression.is_polynomial(symbol):
        polynomial = sp.Poly(expression, symbol)
        if polynomial.degree() > 16:
            raise MathError("Polynomial degree exceeds the supported integration limit.")
        return polynomial.integrate().as_expr()
    if expression.is_Add:
        return sp.Add(*(antiderivative(term, symbol) for term in expression.args))
    factor, dependent = expression.as_independent(symbol, as_Add=False)
    primitives = {sp.sin(symbol): -sp.cos(symbol), sp.cos(symbol): sp.sin(symbol), sp.exp(symbol): sp.exp(symbol)}
    if dependent in primitives:
        return factor * primitives[dependent]
    raise MathError("Integration supports polynomials and linear combinations of sin, cos, or exp.")


def calculus(request):
    operation = request["operation"]
    variable = request.get("variable", "x")
    if not isinstance(variable, str) or not IDENTIFIER.fullmatch(variable):
        raise MathError("Select a single variable.")
    symbol = sp.Symbol(variable, real=True)
    tree = Expression({variable: symbol}, symbolic=True, polynomial=operation == "solve")
    expression, _ = tree.build(request.get("expression"))
    if operation == "differentiate":
        result = sp.diff(expression, symbol)
        if result.has(sp.zoo, sp.nan, sp.oo, -sp.oo):
            raise MathError("Derivative is undefined.")
        text = f"d/d{variable} ({expression}) = {result}"
        return Result(str(result), "", text, [text])

    if operation == "integrate":
        result = antiderivative(expression, symbol)
        bounds = request.get("bounds")
        if bounds is not None:
            if not isinstance(bounds, list) or len(bounds) != 2:
                raise MathError("Definite integration requires two bounds.")
            low, high = (sp.Rational(str(number(value))) for value in bounds)
            result = result.subs(symbol, high) - result.subs(symbol, low)
            number(float(result))
            text = f"Integral from {low} to {high} = {result}"
        else:
            text = f"Integral of {expression} = {result} + C"
        return Result(str(result), "", text, [text])

    polynomial = sp.Poly(expression, symbol)
    if polynomial.degree() not in (1, 2):
        raise MathError("Expected a linear or quadratic equation equal to zero.")
    coefficients = polynomial.all_coeffs()
    if polynomial.degree() == 1:
        slope, intercept = coefficients
        roots = [-intercept / slope]
    else:
        a, b, c = coefficients
        discriminant = b * b - 4 * a * c
        roots = [] if discriminant < 0 else [
            (-b - sp.sqrt(discriminant)) / (2 * a),
            (-b + sp.sqrt(discriminant)) / (2 * a),
        ]
    solutions = [str(root) for root in dict.fromkeys(roots) if sp.expand(polynomial.eval(root)) == 0]
    text = f"{expression} = 0"
    conclusion = f"{variable} = {', '.join(solutions)}" if solutions else "No real solutions"
    return Result(solutions, "", text, [text, conclusion])


def matrix(request):
    def read(rows):
        if not isinstance(rows, list) or not 1 <= len(rows) <= 4:
            raise MathError("Matrices must have one to four rows.")
        if any(not isinstance(row, list) or not 1 <= len(row) <= 4 for row in rows):
            raise MathError("Matrices must have one to four columns.")
        if any(len(row) != len(rows[0]) for row in rows):
            raise MathError("Matrix rows must have matching lengths.")
        return sp.Matrix([[sp.Rational(str(number(value))) for value in row] for row in rows])

    action = request.get("action")
    left = read(request.get("left"))
    if action in ("add", "multiply"):
        right = read(request.get("right"))
        result = left + right if action == "add" else left * right
    elif action == "transpose":
        result = left.T
    elif action == "determinant":
        result = left.det()
    elif action == "inverse":
        result = left.inv()
    else:
        raise MathError("Unsupported matrix operation.")
    if isinstance(result, sp.MatrixBase):
        value = [[str(entry) for entry in row] for row in result.tolist()]
    else:
        value = str(result)
    text = f"Matrix {action} = {result.tolist() if isinstance(result, sp.MatrixBase) else result}"
    return Result(value, "", text, [text])


def calculate(request: dict) -> dict:
    """Evaluate allowlisted operations without parsing model-generated expressions."""
    if not isinstance(request, dict) or len(request) > 14:
        raise MathError("Invalid mathematical request.")
    if request.get("constraints"):
        raise MathError("Additional constraints must be resolved before calculation.")
    operation = request.get("operation")
    try:
        if operation in ("calculate", "convert", "percentage", "probability"):
            result = numeric(request)
        elif operation in ("solve", "differentiate", "integrate"):
            result = calculus(request)
        elif operation == "matrix":
            result = matrix(request)
        else:
            raise MathError("Unsupported mathematical operation.")
    except (pint.PintError, ArithmeticError, TypeError, sp.PolynomialError, MatrixError) as exc:
        raise MathError("Incompatible units, dimensions, or mathematical domain.") from exc
    payload = result.payload()
    payload["scene"]["steps"] = [step[:180] for step in payload["steps"]][:16]
    payload["scene"]["expression"] = payload["formula"][:4096]
    if operation == "calculate":
        payload["variables"] = {
            **{name: {"value": spec["value"], "unit": spec.get("unit", "")}
               for name, spec in request.get("variables", {}).items()},
            request.get("target", "result"): {"value": result.value, "unit": result.unit},
        }
    return payload


LESSON_QUANTITIES = {
    "voltage": ("V", "volt"), "resistance": ("R", "ohm"), "resistor": ("R", "ohm"),
    "current": ("I", "ampere"),
    "power": ("P", "watt"), "mass": ("m", "kilogram"),
    "acceleration": ("a", "m/s^2"), "force": ("F", "newton"),
    "distance": ("d", "meter"),
    "time": ("t", "second"), "speed": ("v", "m/s"),
    "initial velocity": ("u", "m/s"), "final velocity": ("v", "m/s"),
    "work": ("W", "joule"), "energy": ("E", "joule"),
}
LESSON_UNITS = dict(LESSON_QUANTITIES.values())
_QUANTITY_NAME = "|".join(sorted(LESSON_QUANTITIES, key=len, reverse=True))
SPOKEN_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20,
}
_SPOKEN_NUMBER = "|".join(sorted(SPOKEN_NUMBERS, key=len, reverse=True))
_LESSON_NUMBER = rf"[+-]?(?:\d+(?:\.\d+)?|\.\d+)|{_SPOKEN_NUMBER}"
QUANTITY_DECLARATION = re.compile(
    rf"(?:the )?(?P<name>{_QUANTITY_NAME})\s*(?:(?:is|equals|to|of)\s+|=\s*)"
    rf"(?P<value>{_LESSON_NUMBER})\s*"
    r"(?P<unit>[\w\u00b5\u03bc\u03a9\u00b0/\u00b2^* ]{1,48})",
    re.IGNORECASE,
)
OHM_VALUE_DECLARATION = re.compile(
    rf"(?P<value>{_LESSON_NUMBER})\s*(?P<unit>volts?|ohms?)",
    re.IGNORECASE,
)
CALCULATION_TARGET = re.compile(
    rf"(?:now )?(?:(?:calculate|compute|find) (?:the )?|what is (?:the )?|how much (?:is (?:the )?)?)"
    rf"(?P<name>{_QUANTITY_NAME})",
    re.IGNORECASE,
)


def lesson_quantities(text):
    """Accept complete spoken quantities with explicit, dimension-checked units."""
    text = text.strip().rstrip(".!?")
    text = re.sub(r"\s+current value$", "", text, flags=re.IGNORECASE)
    correction = re.match(r"(?:now )?(?:change|set|make) ", text, re.IGNORECASE)
    if correction:
        text = text[correction.end():]
    request = CALCULATION_TARGET.match(text)
    if request:
        remainder = text[request.end():].strip()
        connector = re.match(r"(?:for|with|given|when)\s+", remainder, re.IGNORECASE)
        if connector:
            text = remainder[connector.end():]
    parts = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", text, flags=re.IGNORECASE)
    if len(parts) > 4:
        if request and connector:
            raise MathError("State one complete value for each quantity.")
        return {}, False
    matches = [QUANTITY_DECLARATION.fullmatch(part) or OHM_VALUE_DECLARATION.fullmatch(part)
               for part in parts]
    if not all(matches):
        if request and connector and any(matches):
            raise MathError("The numerical request has an incomplete or incompatible quantity.")
        return {}, False
    givens = {}
    for match in matches:
        if match.re is OHM_VALUE_DECLARATION:
            name, expected = (("V", "volt") if match["unit"].lower().startswith("volt")
                              else ("R", "ohm"))
        else:
            name, expected = LESSON_QUANTITIES[match["name"].lower()]
        if name in givens:
            raise MathError("State one value per quantity.")
        spoken = match["value"].lower()
        value = float(SPOKEN_NUMBERS[spoken]) if spoken in SPOKEN_NUMBERS else float(spoken)
        unit = match["unit"].strip()
        try:
            quantity(value, unit).to(quantity(1, expected).units)
        except pint.PintError as exc:
            raise MathError("The quantity has incompatible dimensions.") from exc
        if name in {"t", "m"} and value <= 0 or name == "R" and value < 0:
            raise MathError("Value is outside the supported physical range.")
        givens[name] = {"value": value, "unit": unit}
    return givens, correction is not None


def lesson_calculation(question, topic, givens, *, target=None):
    """Select a formula only for covered named quantities and complete inputs."""
    question = question.strip().rstrip(".!?")
    match = CALCULATION_TARGET.match(question)
    remainder = question[match.end():].strip() if match else ""
    if (target is None and match and
            (not remainder or re.match(r"(?:for|with|given|when)\b", remainder, re.IGNORECASE))):
        target = LESSON_QUANTITIES[match["name"].lower()][0]
    if target is None and {"V", "R"} <= givens.keys() and re.search(
            r"\bcurrent value\b", question, re.IGNORECASE):
        target = "I"
    if (target is None and {"V", "R"} <= givens.keys()
            and topic and re.search(r"\b(?:ohm|circuit|electrical)\b", topic, re.IGNORECASE)):
        target = "I"
    if target is None:
        return None

    formulas = {
        "I": ("divide", ["V", "R"]), "V": ("multiply", ["I", "R"]),
        "R": ("divide", ["V", "I"]), "P": ("multiply", ["V", "I"]),
        "F": ("multiply", ["m", "a"]),
        "v": ("divide", ["d", "t"]),
        "a": ("divide", [{"op": "subtract", "args": ["v", "u"]}, "t"]),
    }
    if target not in formulas:
        return None
    operation, args = formulas[target]
    required = args if target != "a" else ["v", "u", "t"]
    if not all(name in givens for name in required):
        return None
    if target == "P" and topic and re.search(r"\b(?:mechanical|work|energy)\b", topic, re.IGNORECASE):
        return None
    return {
        "operation": "calculate", "target": target, "relation": {"op": operation, "args": args},
        "output_unit": LESSON_UNITS[target], "variables": {key: givens[key] for key in required},
    }


def spoken_ohm_voltage_request(text):
    """Use explicitly named resistance and current values for a voltage question."""
    if not re.search(r"\bvoltage\b|\u0935\u094b\u0932\u094d\u091f\u0947\u091c|\u0935\u093f\u092d\u0935\u093e\u0902\u0924\u0930", text, re.IGNORECASE):
        return None
    patterns = {
        "R": (r"\b(?:resistance|resistor)\b|\u092a\u094d\u0930\u0924\u093f\u0930\u094b\u0927|\u0930\u0947\u091c\u093f\u0938\u094d\u091f\u0947\u0902\u0938",
              r"ohms?|\u0913\u092e", "ohm"),
        "I": (r"\bcurrent\b|\u0915\u0930\u0902\u091f|\u0935\u093f\u0926\u094d\u092f\u0941\u0924\s+\u092a\u094d\u0930\u0935\u093e\u0939",
              r"amperes?|amps?|\u090f\u092e\u094d\u092a\u093f\u092f\u0930|\u0905\u0901\u092a\u093f\u0905\u0930", "ampere"),
    }
    givens = {}
    for symbol, (name, unit, canonical_unit) in patterns.items():
        matches = re.findall(
            rf"(?:{name})\s+(\d+(?:\.\d+)?)\s*(?:{unit})(?!\w)",
            text, re.IGNORECASE,
        )
        if len(matches) != 1:
            return None
        givens[symbol] = {"value": float(matches[0]), "unit": canonical_unit}
    return lesson_calculation(text, "circuits", givens, target="V")


def current_from_charge(text):
    """Recognize a current request with an explicitly stated charge and interval."""
    if not re.search(r"\b(?:current|amperage)\b", text, re.IGNORECASE):
        return None
    charge = re.findall(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*(?:coulombs?|C)\b", text)
    interval = re.findall(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*(?:seconds?|s)\b", text)
    if len(charge) != 1 or len(interval) != 1:
        return None
    return {
        "operation": "calculate", "target": "I",
        "relation": {"op": "divide", "args": ["Q", "t"]},
        "variables": {"Q": {"value": float(charge[0]), "unit": "coulomb"},
                      "t": {"value": float(interval[0]), "unit": "second"}},
        "output_unit": "ampere",
    }


def kirchhoff_example(*, voltage=False):
    """A single-loop voltage example or a junction with two outgoing branches."""
    unit = "volt" if voltage else "ampere"
    given, first, remaining = ("V_source", "V_1", "V_2") if voltage else ("I_in", "I_1", "I_2")
    return {
        "operation": "calculate", "target": remaining,
        "relation": {"op": "subtract", "args": [given, first]},
        "variables": {given: {"value": 12 if voltage else 5, "unit": unit},
                      first: {"value": 7 if voltage else 2, "unit": unit}},
    }


def grade_quantity(answer: str, expected: dict) -> str:
    """Compare a recognized numerical answer against an already verified result."""
    if type(expected.get("value")) not in (int, float):
        return "ungraded"
    clean = answer.strip().rstrip(".।!?").replace("−", "-")
    match = re.fullmatch(
        r"(?:(?:the answer is|answer is|उत्तर|जवाब|मूल्य)\s+)?"
        r"(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?P<unit>[^\d]{0,48}?)"
        r"(?:\s+(?:है|आहे))?", clean, flags=re.IGNORECASE,
    )
    if not match:
        return "ungraded"
    unit = match["unit"].strip()
    if not unit and expected["unit"] not in {"", "dimensionless"}:
        return "ungraded"
    try:
        actual = quantity(float(match["value"]), unit).to(quantity(1, expected["unit"]).units)
    except (MathError, pint.PintError):
        return "ungraded"
    error = abs(actual.magnitude - expected["value"])
    return "correct" if error <= max(1e-9, abs(expected["value"]) * 1e-6) else "unresolved"


def describe_result(result: dict, language: str) -> str:
    value = result["value"]
    if isinstance(value, list) and value and all(isinstance(row, list) for row in value):
        row_names = {
            "en-IN": ("first", "second", "third", "fourth"),
            "hi-IN": ("पहली", "दूसरी", "तीसरी", "चौथी"),
            "mr-IN": ("पहिली", "दुसरी", "तिसरी", "चौथी"),
        }.get(language, ("first", "second", "third", "fourth"))
        row_word = {"hi-IN": "पंक्ति", "mr-IN": "ओळ"}.get(language, "row")
        rows = [f"{row_names[index]} {row_word} " + " and ".join(row)
                for index, row in enumerate(value)]
        lead = {"hi-IN": "परिणामी मैट्रिक्स में ",
                "mr-IN": "परिणामी मॅट्रिक्समध्ये "}.get(language, "The resulting matrix has ")
        return lead + ", and ".join(rows) + "."
    if type(value) in (int, float):
        unit = " " + result["unit"] if result["unit"] not in {"", "dimensionless"} else ""
        text = display(value) + unit
    else:
        text = result["steps"][-1].replace("**", " to the power ").replace("*", " times ")
    reply = {
        "hi-IN": "{value} मिलता है।",
        "mr-IN": "उत्तर {value} येते।",
        "en-IN": "The result is {value}.",
    }.get(language, "The result is {value}.")
    return reply.format(value=text)


def describe_calculation_steps(result, language):
    steps = ". ".join(result["steps"][:-1])
    prefix = {"hi-IN": "\u092a\u0939\u0932\u0947 \u0926\u0940 \u0917\u0908 \u0930\u093e\u0936\u093f\u092f\u093e\u0901 \u0938\u0942\u0924\u094d\u0930 \u092e\u0947\u0902 \u0930\u0916\u094b\u0964 ",
              "mr-IN": "\u0906\u0927\u0940 \u0926\u093f\u0932\u0947\u0932\u0940 \u092a\u0930\u093f\u092e\u093e\u0923\u0947 \u0938\u0942\u0924\u094d\u0930\u093e\u0924 \u0918\u093e\u0932\u093e. "}.get(
                  language, "Substitute the given values into the formula. ")
    return f"{prefix}{steps}. {describe_result(result, language)}" if steps else describe_result(result, language)


def modify(request: dict, edit: dict) -> tuple[dict, dict]:
    name = edit.get("variable")
    variables = request.get("variables", {})
    if not name or name not in variables:
        raise MathError("Specify an independent variable from the confirmed calculation.")
    saved = variables[name]
    unit = saved.get("unit", "")
    original = quantity(saved["value"], unit)
    if edit.get("operation") == "multiply":
        replacement = original * number(edit.get("factor"))
    elif edit.get("operation") == "set":
        unit = edit.get("unit") or unit
        try:
            replacement = quantity(edit.get("value"), unit)
            replacement.to(original.units)
        except pint.PintError as exc:
            raise MathError("New value has incompatible units.") from exc
    else:
        raise MathError("Unsupported variable edit.")
    updated = {**request, "variables": {
        **variables, name: {"value": number(replacement.magnitude), "unit": unit},
    }}
    return updated, calculate(updated)

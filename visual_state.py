"""Computed scene snapshots. Rendering and playback remain browser-owned."""
from dataclasses import dataclass
from math import isfinite

from contracts import SCENE


class SceneError(ValueError):
    """A scene request needs different or additional inputs."""


def validate_values(values, *, sorted_input=True):
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 16:
        raise SceneError("Provide a sorted list of one to sixteen values.")
    for value in values:
        if type(value) not in (int, float) or not -1e12 <= value <= 1e12:
            raise SceneError("Array values must be finite numbers.")
    if sorted_input and any(left > right for left, right in zip(values, values[1:])):
        raise SceneError("Binary search requires ascending sorted values.")
    return tuple(values)


def validate_target(target):
    if type(target) not in (int, float) or not -1e12 <= target <= 1e12 or not isfinite(target):
        raise SceneError("Provide a finite numerical target.")
    return target


def binary_search_steps(values, target) -> list[dict]:
    values = validate_values(values)
    target = validate_target(target)
    low, high = 0, len(values) - 1
    steps = []

    def step(title, explanation, line, result, mid=None, **extras):
        steps.append({
            "type": "array", "title": title, "explanation": explanation,
            "values": list(values), "target": target, "low": low, "high": high,
            "mid": mid, "snippet": "binary_search", "line": line,
            "result": result, "step": len(steps) + 1, **extras,
        })

    while low <= high:
        mid = low + (high - low) // 2
        value = values[mid]
        step("Find the midpoint", f"Index {mid} contains {value:g}. Compare it with {target:g}.",
             3, "searching", mid)
        if value == target:
            step("Target found", f"Target {target:g} is at index {mid}.", 4, "found", mid)
            break
        if value < target:
            step("Search the right half", f"{value:g} is below {target:g}. Move low to {mid + 1}.",
                 5, "searching", mid, next_low=mid + 1, next_high=high)
            low = mid + 1
        else:
            step("Search the left half", f"{value:g} is above {target:g}. Move high to {mid - 1}.",
                 6, "searching", mid, next_low=low, next_high=mid - 1)
            high = mid - 1
    else:
        step("Target absent", f"No remaining index can contain {target:g}.", 8, "missing")
    return [validate_scene({**item, "total_steps": len(steps)}) for item in steps]


def validate_scene(scene: dict) -> dict:
    return SCENE.validate_python(scene).model_dump(exclude_none=True)


@dataclass(frozen=True)
class SearchCursor:
    values: tuple
    target: float
    index: int = 0

    @classmethod
    def start(cls, values, target):
        return cls(validate_values(values), validate_target(target))

    def scene(self):
        return binary_search_steps(self.values, self.target)[self.index]

    def move(self, offset: int):
        last = len(binary_search_steps(self.values, self.target)) - 1
        return SearchCursor(self.values, self.target, min(last, max(0, self.index + offset)))

    def explain_midpoint(self):
        scene = self.scene()
        if "mid" not in scene:
            raise SceneError("There is no midpoint in an empty search range.")
        low, high, mid = (scene[key] for key in ("low", "high", "mid"))
        return validate_scene({
            "type": "formula", "title": "Why this midpoint?",
            "expression": f"{low} + floor(({high} − {low}) / 2) = {mid}",
            "explanation": f"Start at index {low} and add half the distance to {high}, rounded down. The midpoint is {mid}.",
        })


def build_scene(intent: dict, session_state: dict | None = None) -> dict:
    """Build trusted search state or validate bounded display-only text."""
    kind = intent.get("type")
    if kind == "binary_search":
        return SearchCursor.start(intent.get("values"), intent.get("target")).scene()
    if kind == "array":
        return validate_scene({
            "type": "array", "title": intent.get("title", "Array"),
            "values": list(validate_values(intent.get("values"), sorted_input=False)),
        })
    if kind == "formula" and session_state and session_state.get("formula"):
        return validate_scene({
            "type": "formula", "title": "Formula", "expression": session_state["formula"],
        })
    if kind == "code":
        return validate_scene({
            "type": "code", "title": intent.get("title", "Code"),
            "lines": intent.get("lines"), "line": intent.get("line"),
        })
    raise SceneError("Unsupported visual intent.")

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


BINARY_SEARCH_CODE = {
    "python": [
        "def binary_search(values, target):",
        "    low, high = 0, len(values) - 1",
        "    while low <= high:",
        "        mid = low + (high - low) // 2",
        "        if values[mid] == target:",
        "            return mid",
        "        if values[mid] < target:",
        "            low = mid + 1",
        "        else:",
        "            high = mid - 1",
        "    return -1",
    ],
    "c++": [
        "#include <vector>",
        "int binary_search(const std::vector<int>& values, int target) {",
        "    int low = 0, high = static_cast<int>(values.size()) - 1;",
        "    while (low <= high) {",
        "        int mid = low + (high - low) / 2;",
        "        if (values[mid] == target) return mid;",
        "        if (values[mid] < target) low = mid + 1;",
        "        else high = mid - 1;",
        "    }",
        "    return -1;",
        "}",
    ],
}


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


def describe_scene(scene: dict, language: str, cursor: SearchCursor) -> str:
    if language not in {"hi-IN", "mr-IN"}:
        return scene["explanation"]
    if scene["type"] == "formula":
        current = cursor.scene()
        values = {name: current[name] for name in ("low", "high", "mid")}
        template = (
            "Low {low} से high {high} तक की दूरी का आधा नीचे round करके जोड़ो। Mid index {mid} है।"
            if language == "hi-IN" else
            "Low {low} पासून high {high} पर्यंतच्या अंतराचा अर्धा भाग खाली round करून जोडा. Mid index {mid} आहे."
        )
        return template.format(**values)
    if scene["result"] == "missing":
        return "Search range खाली है। Target नहीं मिला।" if language == "hi-IN" else "Search range रिकामी आहे. Target मिळाला नाही."
    mid = scene["mid"]
    value = scene["values"][mid]
    target = scene["target"]
    if scene["result"] == "found":
        return f"Target {target:g} index {mid} पर मिला।" if language == "hi-IN" else f"Target {target:g} index {mid} वर मिळाला."
    if "next_low" in scene and scene["next_low"] != scene["low"]:
        next_low = scene["next_low"]
        return f"{value:g} target से छोटा है। Low को {next_low} करो।" if language == "hi-IN" else f"{value:g} target पेक्षा कमी आहे. Low {next_low} करा."
    if "next_high" in scene:
        next_high = scene["next_high"]
        return f"{value:g} target से बड़ा है। High को {next_high} करो।" if language == "hi-IN" else f"{value:g} target पेक्षा मोठा आहे. High {next_high} करा."
    return f"Mid index {mid} पर {value:g} है। इसे target {target:g} से मिलाओ।" if language == "hi-IN" else f"Mid index {mid} वर {value:g} आहे. त्याची target {target:g} शी तुलना करा."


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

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


# Reviewed examples use inclusive bounds for search and zero-based indices.
ALGORITHM_CODE = {
    "binary search": BINARY_SEARCH_CODE,
    "linear search": {
        "python": """def linear_search(values, target):
    for index, value in enumerate(values):
        if value == target:
            return index
    return -1""".splitlines(),
        "c++": """#include <vector>
int linear_search(const std::vector<int>& values, int target) {
    for (int index = 0; index < static_cast<int>(values.size()); ++index) {
        if (values[index] == target) return index;
    }
    return -1;
}""".splitlines(),
    },
    "bubble sort": {
        "python": """def bubble_sort(values):
    for stop in range(len(values) - 1, 0, -1):
        swapped = False
        for index in range(stop):
            if values[index] > values[index + 1]:
                values[index], values[index + 1] = values[index + 1], values[index]
                swapped = True
        if not swapped:
            break
    return values""".splitlines(),
        "c++": """#include <utility>
#include <vector>
void bubble_sort(std::vector<int>& values) {
    for (int stop = static_cast<int>(values.size()) - 1; stop > 0; --stop) {
        bool swapped = false;
        for (int index = 0; index < stop; ++index) {
            if (values[index] > values[index + 1]) {
                std::swap(values[index], values[index + 1]);
                swapped = true;
            }
        }
        if (!swapped) break;
    }
}""".splitlines(),
    },
    "insertion sort": {
        "python": """def insertion_sort(values):
    for index in range(1, len(values)):
        item = values[index]
        position = index
        while position > 0 and values[position - 1] > item:
            values[position] = values[position - 1]
            position -= 1
        values[position] = item
    return values""".splitlines(),
        "c++": """#include <vector>
void insertion_sort(std::vector<int>& values) {
    for (int index = 1; index < static_cast<int>(values.size()); ++index) {
        int item = values[index], position = index;
        while (position > 0 && values[position - 1] > item) {
            values[position] = values[position - 1];
            --position;
        }
        values[position] = item;
    }
}""".splitlines(),
    },
    "sliding window": {
        "python": """def max_window_sum(values, width):
    if not 1 <= width <= len(values):
        raise ValueError("width must fit the list")
    total = sum(values[index] for index in range(width))
    best = total
    for index in range(width, len(values)):
        total += values[index] - values[index - width]
        best = max(best, total)
    return best""".splitlines(),
        "c++": """#include <algorithm>
#include <stdexcept>
#include <vector>
long long max_window_sum(const std::vector<int>& values, int width) {
    const int size = static_cast<int>(values.size());
    if (width < 1 || width > size) throw std::invalid_argument("invalid width");
    long long total = 0;
    for (int index = 0; index < width; ++index) total += values[index];
    long long best = total;
    for (int index = width; index < size; ++index) {
        total += static_cast<long long>(values[index]) - values[index - width];
        best = std::max(best, total);
    }
    return best;
}""".splitlines(),
    },
    "two pointers": {
        "python": """def sorted_pair_sum(values, target):
    left, right = 0, len(values) - 1
    while left < right:
        total = values[left] + values[right]
        if total == target:
            return left, right
        if total < target:
            left += 1
        else:
            right -= 1
    return None""".splitlines(),
        "c++": """#include <utility>
#include <vector>
std::pair<int, int> sorted_pair_sum(const std::vector<int>& values, long long target) {
    int left = 0, right = static_cast<int>(values.size()) - 1;
    while (left < right) {
        const long long total = static_cast<long long>(values[left]) + values[right];
        if (total == target) return {left, right};
        if (total < target) ++left;
        else --right;
    }
    return {-1, -1};
}""".splitlines(),
    },
    "factorial": {
        "python": """def factorial(number):
    if number < 0:
        raise ValueError("factorial requires a nonnegative integer")
    result = 1
    for factor in range(2, number + 1):
        result *= factor
    return result""".splitlines(),
        "c++": """#include <stdexcept>
unsigned long long factorial(int number) {
    if (number < 0 || number > 20) throw std::out_of_range("use 0 to 20");
    unsigned long long result = 1;
    for (int factor = 2; factor <= number; ++factor) result *= factor;
    return result;
}""".splitlines(),
    },
    "fibonacci": {
        "python": """def fibonacci(index):
    if index < 0:
        raise ValueError("index must be nonnegative")
    previous, current = 0, 1
    for _ in range(index):
        previous, current = current, previous + current
    return previous""".splitlines(),
        "c++": """#include <stdexcept>
unsigned long long fibonacci(int index) {
    if (index < 0 || index > 93) throw std::out_of_range("use 0 to 93");
    if (index == 0) return 0;
    unsigned long long previous = 0, current = 1;
    for (int step = 1; step < index; ++step) {
        const auto next = previous + current;
        previous = current;
        current = next;
    }
    return current;
}""".splitlines(),
    },
    "basic recursion": {
        "python": """def sum_prefix(values, count=None):
    if count is None:
        count = len(values)
    if not 0 <= count <= len(values):
        raise ValueError("count must fit the list")
    if count == 0:
        return 0
    return values[count - 1] + sum_prefix(values, count - 1)""".splitlines(),
        "c++": """#include <vector>
#include <stdexcept>
long long sum_prefix(const std::vector<int>& values, std::size_t count) {
    if (count > values.size()) throw std::out_of_range("invalid prefix length");
    if (count == 0) return 0;
    return static_cast<long long>(values[count - 1]) + sum_prefix(values, count - 1);
}""".splitlines(),
    },
}
ALGORITHM_COMPLEXITY = {
    "binary search": ("O(log n)", "O(1)"), "linear search": ("O(n)", "O(1)"),
    "bubble sort": ("O(n^2)", "O(1)"), "insertion sort": ("O(n^2)", "O(1)"),
    "sliding window": ("O(n)", "O(1)"), "two pointers": ("O(n)", "O(1)"),
    "factorial": ("O(n)", "O(1)"), "fibonacci": ("O(n)", "O(1)"), "basic recursion": ("O(n)", "O(n)"),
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

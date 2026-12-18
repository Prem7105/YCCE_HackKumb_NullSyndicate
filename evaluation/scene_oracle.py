"""Independent binary-search reference for QA, not imported by the live app."""
import math


def validate(values):
    if (not isinstance(values, list) or not 1 <= len(values) <= 16
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in values)
            or any(a > b for a, b in zip(values, values[1:]))):
        raise ValueError("Expected 1–16 finite sorted values")


def midpoint(values, low, high):
    validate(values)
    if type(low) is not int or type(high) is not int or not 0 <= low <= high < len(values):
        raise ValueError("Invalid nonempty search bounds")
    mid = low + (high - low) // 2
    return mid, values[mid]


def search(values, target):
    validate(values)
    if type(target) not in (int, float) or not math.isfinite(target):
        raise ValueError("Invalid target")
    low, high = 0, len(values) - 1
    while low <= high:
        mid, value = midpoint(values, low, high)
        if value == target:
            return mid
        if value < target:
            low = mid + 1
        else:
            high = mid - 1
    return None

"""Incrementally extract spoken clauses and the starter's plain-text pipe card."""

import json
import re

_ABBREVIATION = re.compile(
    r"(?:\b(?:e\.g|i\.e|etc|vs|Dr|Mr|Mrs|Prof|Fig|Eq|No|approx|ref|vol|sec|min|cm|mm|kg|Hz|उदा|डॉ|क्र)"
    r"|\b[A-Za-z](?:\.[A-Za-z])*)\.$", re.IGNORECASE,
)
_CODE_LINE = re.compile(
    r"^\s*(?:(?:def|class|import|from|return|print|console\.\w+|const|let|var|function|for|while|if)"
    r"\s*\(|(?:def|class|import|from|return|const|let|var|function)\s+[A-Za-z_]|"
    r"[A-Za-z_]\w*\s*=\s*[^=]+;\s*$|[A-Za-z_]\w*\([^)]*\)\s*;?\s*$|"
    r"<[/!]?\w+[^>]*>)", re.MULTILINE,
)
_OPERATORS = re.compile(r"(?<=[\w)])\s*([=×÷+−^]|(?<=\d)[*]|[ ]/[ ]|(?<=\d)/(?=\d))\s*(?=[\w(])")
_WORDS = {
    "hi-IN": {"=": "बराबर", "×": "गुना", "*": "गुना", "÷": "भाग", "/": "भाग",
              "+": "जोड़", "−": "घटा", "^": "की घात"},
    "mr-IN": {"=": "बरोबर", "×": "गुणिले", "*": "गुणिले", "÷": "भागिले", "/": "भागिले",
              "+": "अधिक", "−": "वजा", "^": "चा घात"},
    "en-IN": {"=": "equals", "×": "times", "*": "times", "÷": "divided by", "/": "divided by",
              "+": "plus", "−": "minus", "^": "to the power of"},
}


def _spoken(text, language):
    lines = []
    for line in text.splitlines():
        if _CODE_LINE.match(line) or re.search(r"==|=>|:=|\+\+|\+=|&&|\|\||\\[A-Za-z]", line):
            continue
        line = re.sub(r"^\s*(?:#{1,6}\s+|[-*>]\s+|\d+[.)]\s+)", "", line)
        lines.append(line)
    words = _WORDS[language]
    text = _OPERATORS.sub(lambda match: f" {words[match[1].strip()]} ", " ".join(lines))
    text = re.sub(r"\*+|(?<!\w)_+|_+(?!\w)|~~|[|]", "", text)
    return " ".join(text.split())


def _protected_end(text, index, final):
    """Return the end of a code, JSON, or Markdown link span, if complete."""
    char = text[index]
    if char == "`":
        end = index + 1
        while end < len(text) and text[end] == "`":
            end += 1
        marker = text[index:end]
        closing = text.find(marker, end)
        return closing + len(marker) if closing >= 0 else None
    if char == "{" or (char == "[" and re.match(r'\[\s*(?:[\[{"]|[+-]?\d|true\b|false\b|null\b|\])', text[index:])):
        try:
            _, end = json.JSONDecoder().raw_decode(text, index)
            return end
        except ValueError:
            return None
    bracket = text.find("]", index + 1)
    if bracket < 0 or (bracket + 1 == len(text) and not final):
        return None
    if text[bracket + 1:bracket + 2] == "(":
        closing = text.find(")", bracket + 2)
        return closing + 1 if closing >= 0 else None
    return bracket + 1


class ClauseChunker:
    def __init__(self, language):
        self.language = language
        self._pending = ""
        self._card = None

    @property
    def card(self):
        return (self._card or "").strip()[:180]

    def feed(self, delta):
        if self._card is not None:
            self._card = (self._card + delta).lstrip()[:180]
            return []
        self._pending += delta
        return self._drain(final=False)

    def finish(self):
        return self._drain(final=True)

    def _drain(self, final):
        clauses = []
        while self._pending and self._card is None:
            part = self._take(final)
            if part is None:
                break
            index, plain, card = part
            self._pending = self._pending[index:]
            clause = _spoken(plain, self.language)
            if clause and any(char.isalnum() for char in clause):
                clauses.append(clause)
            if card:
                self._card = self._pending.lstrip()[:180]
                self._pending = ""
        return clauses

    def _take(self, final):
        text = self._pending
        plain = []
        depth = 0
        index = 0
        while index < len(text):
            char = text[index]
            following = text[index + 1:index + 2]
            if char in "`[{":
                end = _protected_end(text, index, final)
                if end is None:
                    return (len(text), "".join(plain), False) if final else None
                plain.append(" ")
                index = end
                continue
            if char == "|" and not depth:
                line_start = text.rfind("\n", 0, index) + 1
                inline_marker = index > 0 and text[index - 1].isspace() and following.isspace()
                if not text[line_start:index].strip() or inline_marker:
                    return index + 1, "".join(plain), True
            if char == "(":
                depth += 1
            elif char == ")":
                depth = max(0, depth - 1)
            plain.append(char)
            index += 1
            if depth or char not in ".।!?":
                continue
            if char == ".":
                if not following and not final:
                    return None
                if (following and not following.isspace()) or _ABBREVIATION.search("".join(plain)):
                    continue
            return index, "".join(plain), False
        return (len(text), "".join(plain), False) if final else None

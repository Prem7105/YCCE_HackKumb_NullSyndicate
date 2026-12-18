"""Parse bounded lesson requests for the trusted scene builder. No wire events."""

import math
import re
import unicodedata

_BINARY = r"(?:\bbinary[ _-]+search\b|बायनरी\s+सर्च|बाइनरी\s+सर्च|द्विआधारी\s+खोज)"
_PAUSE = r"(?:pause|stop|wait|ruko|thamb|रुको|रुकिए|थांब|थांबा)"
_TARGET = r"(?:target|टार्गेट|लक्ष्य)"
_NUMBER_WORDS = {}
for value, words in enumerate((
    "zero शून्य", "one ek एक", "two do don दो दोन", "three teen tin तीन",
    "four char चार", "five panch paach पाँच पांच पाच", "six chhah saha छह सहा",
    "seven saat सात", "eight aath आठ", "nine nau नौ नऊ", "ten das daha दस दहा",
)):
    for word in words.split():
        _NUMBER_WORDS[word] = value

_CONTROLS = (
    ("explain_midpoint", r"(?:(?:why|explain|how)\s+(?:the\s+)?(?:current\s+)?(?:mid|midpoint)(?:\s+(?:index|was\s+calculated))?|(?:mid|midpoint|मिड|मध्यबिंदु|मध्यबिंदू)\s+(?:kaise\s+nikala|kaise\s+nikalte\s+hain|क्यों|कैसे\s+निकाला|कैसे|कसा\s+काढला|कसा|का))"),
    ("previous", r"(?:(?:show\s+)?(?:the\s+)?(?:previous|last|pichla|pichhla|पिछला|मागचा|मागील)\s+(?:step|स्टेप|चरण|पायरी)(?:\s+(?:dikhao|दिखाओ|दिखाइए|दाखव|दाखवा))?|go\s+back)"),
    ("next", r"(?:(?:show\s+)?(?:the\s+)?(?:next|agla|अगला|पुढचा|पुढील)\s+(?:step|स्टेप|चरण|पायरी)(?:\s+(?:dikhao|दिखाओ|दिखाइए|दाखव|दाखवा))?)"),
    ("resume", r"(?:(?:resume|continue)(?:\s+(?:karo|kara|करो|करा|the\s+explanation))?|आगे\s+बढ़ो|जारी\s+रखो|पुढे\s+(?:चालू\s+करा|सांगा|जा))"),
    ("explain_formula", r"(?:(?:explain|show)\s+(?:(?:a|the|current)\s+)?(?:formula|equation)|(?:formula|फॉर्म्युला|फॉर्मूला|सूत्र)\s+(?:samjhao|समझाओ|समझाइए|समजावून\s+सांगा|समजाव))"),
    ("show_code", r"(?:(?:show|explain)\s+(?:(?:a|the|current)\s+)?(?:code(?:\s+(?:step|line))?)|(?:code|कोड)\s+(?:(?:step|स्टेप)\s+)?(?:dikhao|दिखाओ|दिखाइए|दाखव|दाखवा))"),
)


def _normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("−", "-")
    text = "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)
    return re.sub(r"\s+", " ", text).strip().rstrip(".?!। ")


def _number(text):
    text = text.strip()
    if text in _NUMBER_WORDS:
        return _NUMBER_WORDS[text]
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", text) or len(text) > 32:
        raise ValueError
    value = float(text) if "." in text else int(text)
    if not math.isfinite(value) or abs(value) > 2 ** 53 - 1:
        raise ValueError
    return value


def _array(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1].strip()
    if not text:
        return None, "missing_values"
    groups = re.split(r"\s*[,;]\s*", text)
    if any(not group for group in groups):
        return None, "ambiguous_values"
    tokens = []
    for group in groups:
        group = re.sub(r"(?:^|\s)(?:and|aur|aani|और|आणि|व)(?=\s|$)", " ", group)
        tokens.extend(group.split())
    try:
        values = [_number(token) for token in tokens]
    except ValueError:
        return None, "ambiguous_values"
    if not 1 <= len(values) <= 16:
        return None, "array_size"
    if any(left > right for left, right in zip(values, values[1:])):
        return None, "unsorted_values"
    return values, None


def _intent(action, *, issue=None, **fields):
    return {"topic": "binary_search", "action": action, **fields,
            **({"clarification": issue} if issue else {})}


def _start(text):
    text = re.sub(_BINARY, " ", text, count=1).strip()
    text = re.sub(r"^(?:please\s+)?(?:explain|show|visuali[sz]e|start|समझाओ|समझाइए|दिखाओ|दाखव|दाखवा|समजावून\s+सांगा)(?:\s+|$)", "", text)
    text = re.sub(r"^(?:(?:in|on|with|using|array|values|the|list|में|मे|मध्ये|या|मधील|मधून|पर)(?:\s+|$))+", "", text)
    text = re.sub(r"\s+(?:दिखाओ|दिखाइए|दाखव|दाखवा|समझाओ|समझाइए|समजावून\s+सांगा|खोजो|ढूँढो|शोध|शोधा)$", "", text).strip()
    match = re.search(rf"(?:^|\s)(?:for|{_TARGET}|के\s+लिए|साठी|में|मे|मध्ये|मधून|से)(?:\s*[:=]\s*|\s+|$)", text)
    if match:
        raw_values, raw_target = text[:match.start()].strip(), text[match.end():].strip()
    else:
        suffix = re.fullmatch(r"(.+?)\s+([^\s,]+)\s+(?:के\s+लिए|साठी)", text)
        raw_values, raw_target = suffix.groups() if suffix else (text, "")
    raw_target = re.sub(rf"^{_TARGET}\s*[:=]?\s*|\s+(?:के\s+लिए|साठी)$", "", raw_target).strip()
    values, issue = _array(raw_values)
    if issue:
        return _intent("start", issue=issue)
    if not raw_target:
        return _intent("start", issue="missing_target", values=values)
    try:
        target = _number(raw_target)
    except ValueError:
        return _intent("start", issue="ambiguous_target", values=values)
    return _intent("start", values=values, target=target)


def parse_visual_intent(text, paused_cursor=None):
    """Return a local intent dict, a clarification, or None for ordinary speech.

    The cursor is a read-only mapping supplied by the session. Only its topic
    is inspected here. Cursor interpretation and computation belong to core.
    """
    text = _normalize(text)
    has_cursor = paused_cursor is not None and paused_cursor.get("topic") == "binary_search"
    if re.fullmatch(_PAUSE, text):
        return _intent("pause") if has_cursor else {"action": "pause"}
    text = re.sub(rf"^{_PAUSE}[, ]+", "", text).strip()
    change = re.fullmatch(
        rf"(?:(?:change|set|update)\s+(?:the\s+)?{_TARGET}(?:\s+(?:to\s+)?(.+))?|"
        rf"{_TARGET}\s+(?:change\s+(?:karo|kara|करो|करा)|बदलो|बदल|बदला)(?:\s+(.+))?)", text
    )
    if change:
        raw_target = next((value for value in change.groups() if value is not None), "")
        if not raw_target:
            return _intent("change_target", issue="missing_target")
        try:
            target = _number(raw_target)
        except ValueError:
            return _intent("change_target", issue="ambiguous_target")
        return _intent("change_target", issue=None if has_cursor else "missing_cursor", target=target)
    update = re.fullmatch(
        r"(?:(?:change|set|update|replace)\s+(?:the\s+)?(?:array(?:\s+values)?|values)(?:\s+(?:to\s+|with\s+)?(.+))?|"
        r"(?:array|अ‍ॅरे|ॲरे|ऐरे|values|व्हॅल्यूज)\s+(?:बदलो|बदल|बदला|update\s+(?:karo|kara))(?:\s+(.+))?)", text
    )
    if update:
        values, issue = _array(next((value for value in update.groups() if value is not None), ""))
        if issue:
            return _intent("update_values", issue=issue)
        return _intent("update_values", issue=None if has_cursor else "missing_cursor", values=values)
    for action, pattern in _CONTROLS:
        if re.fullmatch(pattern, text):
            return _intent(action, issue=None if has_cursor else "missing_cursor")
    topic = re.search(_BINARY, text)
    if topic:
        if re.fullmatch(rf"(?:show|explain)\s+(?:the\s+)?{_BINARY}\s+(?:formula|code(?:\s+step)?)", text):
            return _intent("explain_formula" if text.endswith("formula") else "show_code")
        tail = text[topic.end():].lstrip()
        head = text[:topic.start()].strip()
        if (re.fullmatch(r"(?:please\s+)?(?:show|start|visuali[sz]e|दिखाओ|दाखव|दाखवा)(?:\s+the)?", head)
                or re.fullmatch(r"दिखाओ|दिखाइए|दाखव|दाखवा", tail)
                or re.split(r"[ ,;]", tail, maxsplit=1)[0] in _NUMBER_WORDS
                or re.match(r"(?:[0-9+\-.,\[]|(?:in|on|with|using|array|values|for|target|में|मध्ये|टार्गेट)(?:\s|$))", tail)):
            return _start(text)
        return None
    if (re.match(r"(?:draw|plot|visuali[sz]e)\b", text)
            or re.search(r"\bvisuali[sz]ation\b", text)
            or re.fullmatch(r"show\s+.+\s+(?:diagram|code|step)", text)):
        return {"action": "unsupported"}
    return None

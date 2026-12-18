"""Local viva rubrics and teach-back for playback-confirmed lesson concepts."""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from uuid import uuid4


@dataclass(frozen=True)
class LearningSnapshot:
    """Concept IDs supplied by core from its delivered-clause history only."""

    completed_concepts: tuple[str, ...] = ()
    language: str = "hi-IN"


@dataclass(frozen=True)
class Answer:
    text: str
    clear: bool = True


@dataclass(frozen=True)
class Attempt:
    response: str
    correctness: str | None
    outcome: str
    hint_used: bool
    retry_count: int


@dataclass(frozen=True)
class _Rubric:
    topic: str
    kind: str
    prompt: tuple[str, str]
    hint: tuple[str, str]
    correction: tuple[str, str]
    required: tuple[str, ...] = ()
    contrary: str = ""
    numeric: int | None = None
    missing: tuple[tuple[str, str], ...] = ()


_CURRENT = r"(?:\bcurrent\b|करंट|धारा|प्रवाह)"
_RESISTANCE = r"(?:\bresistance\b|रेसिस्टेंस|रेझिस्टन्स|प्रतिरोध|रोध)"
_VOLTAGE = r"(?:\bvoltage\b|व्होल्टेज|वोल्टेज|विभवांतर)"
_DOWN = r"(?:decreas\w*|fall\w*|drop\w*|goes\s+down|कम|कमी|घट\w*)"
_UP = r"(?:increas\w*|ris\w*|goes\s+up|बढ़\w*|बढ\w*|वाढ\w*)"
_FIXED = r"(?:\b(?:fixed|constant|same|unchanged)\b|स्थिर|समान|अपरिवर्तित|कायम)"
# Stop before another variable rather than borrowing its direction.
_BETWEEN = rf"(?:(?!{_CURRENT}|{_RESISTANCE}|{_VOLTAGE}|\b(?:not|never)\b|नहीं|नाही|[।,.!?;]).){{0,40}}?"
_CURRENT_DOWN = rf"{_CURRENT}{_BETWEEN}{_DOWN}"
_CURRENT_UP = rf"{_CURRENT}{_BETWEEN}{_UP}"
_RESISTANCE_UP = rf"{_RESISTANCE}{_BETWEEN}{_UP}"
_VOLTAGE_FIXED = rf"(?:{_VOLTAGE}{_BETWEEN}{_FIXED}|{_FIXED}\s+{_VOLTAGE})"
_NO_DECREASE = rf"(?:{_CURRENT}{_BETWEEN}(?:not|never|नहीं|नाही)\s+{_DOWN}|{_CURRENT_DOWN}\s+(?:नहीं|नाही))"
_WRONG_CURRENT = rf"(?:{_CURRENT_UP}|{_NO_DECREASE})"
_SHORT_DOWN = rf"^\s*{_DOWN}(?:\s+(?:होतो|होता|जाता|है|आहे|जाईल))*[।.! ]*$"
_SHORT_UP = rf"^\s*{_UP}(?:\s+(?:होतो|होता|जाता|है|आहे|जाईल))*[।.! ]*$"
_SORTED = r"(?:\bsorted\b|क्रमबद्ध|क्रमवारीत|चढ़ते\s+क्रम|चढत्या\s+क्रम)"
_UNSORTED_OK = r"(?:does(?:n't| not)\s+need\s+(?:to be\s+)?sorted|unsorted.{0,20}(?:works|valid)|works?\s+(?:on|with)\s+unsorted|(?:not|no)\s+(?:need\s+for\s+)?sorted|sorted.{0,16}(?:ज़रूरी नहीं|गरजेचे नाही))"
_COMPARE = r"(?:compar\w*|तुलना|मिलाते|ताडून)"
_HALF = r"(?:\bhalf\b|\bdiscard\w*|आधा|आधे|अर्धा|अर्धी|अर्धा\s+भाग)"
_DERIVATIVE_WRONG = r"(?:^(?:the\s+)?(?:average|secant)\b|\bderivative\s+(?:is|gives|measures)\s+(?:the\s+)?(?:average|secant)\b|(?:औसत|सरासरी)\s+(?:दर|उतार))"
_SAMPLING_WRONG = r"(?:\b(?:never|cannot)\s+(?:cause\s+)?alias\w*|\balways\s+preserves?\s+(?:the\s+)?frequenc\w*|aliasing\s+(?:नहीं|नाही))"

_OHM_TRANSFER = _Rubric(
    "ohms_law", "reasoning",
    ("Voltage स्थिर हो और resistance बढ़े, तो current का क्या होगा?",
     "Voltage स्थिर असताना resistance वाढला, तर current चे काय होईल?"),
    ("एक ही voltage पर ज़्यादा resistance से charge का बहना आसान होगा या मुश्किल?",
     "त्याच voltage वर जास्त resistance मुळे charge वाहणे सोपे होईल की कठीण?"),
    ("स्थिर voltage पर resistance बढ़ने से current घटता है।",
     "स्थिर voltage ला resistance वाढला तर current कमी होतो।"),
    (rf"(?:{_CURRENT_DOWN}|{_SHORT_DOWN})",), rf"(?:{_WRONG_CURRENT}|{_SHORT_UP})",
)
_BINARY_ORDER = _Rubric(
    "binary_search", "conceptual",
    ("Binary search शुरू करने से पहले array कैसा होना चाहिए?",
     "Binary search सुरू करण्यापूर्वी array कसा असायला हवा?"),
    ("सोचो कि बीच की value से बाईं और दाईं तरफ़ के बारे में क्या पता चलता है।",
     "मधल्या value वरून डाव्या आणि उजव्या बाजूबद्दल काय समजते याचा विचार करा।"),
    ("Array sorted होना चाहिए, ताकि बीच की value देखकर सही आधा भाग चुना जा सके।",
     "Array sorted हवा, म्हणजे मधली value पाहून योग्य अर्धा भाग निवडता येतो।"),
    (_SORTED,), rf"{_UNSORTED_OK}|\bunsorted\b",
)
_BINARY_REASON = _Rubric(
    "binary_search", "reasoning",
    ("Binary search एक comparison के बाद आधा भाग क्यों छोड़ सकता है?",
     "Binary search एका comparison नंतर अर्धा भाग का वगळू शकतो?"),
    ("Sorted array में midpoint से छोटी values किस तरफ़ होती हैं?",
     "Sorted array मध्ये midpoint पेक्षा लहान values कोणत्या बाजूला असतात?"),
    ("Sorted क्रम में midpoint से तुलना बताती है कि target किस तरफ़ हो सकता है। दूसरा आधा छोड़ सकते हैं।",
     "Sorted क्रमात midpoint शी तुलना केली की target कोणत्या बाजूला असू शकतो ते कळते। दुसरा अर्धा भाग वगळता येतो।"),
    (_SORTED, _COMPARE, _HALF), _UNSORTED_OK,
    missing=(
        ("Array का sorted होना भी ज़रूरी है। ", "Array sorted असणेही गरजेचे आहे। "),
        ("Midpoint से तुलना का कारण भी बताओ। ", "Midpoint शी तुलना का करतो तेही सांगा। "),
        ("बताओ कि किस वजह से आधा हिस्सा छोड़ सकते हैं। ", "अर्धा भाग का वगळता येतो ते सांगा। "),
    ),
)
_RUBRICS = {
    "ohms_law": (
        _Rubric("ohms_law", "conceptual",
                ("Current और resistance का उल्टा संबंध किस शर्त पर लागू होता है?",
                 "Current आणि resistance यांचा व्यस्त संबंध कोणत्या अटीवर लागू होतो?"),
                ("तीसरी राशि के बारे में सोचो। किसे स्थिर रखा है?",
                 "तिसऱ्या राशीचा विचार करा। कोणती राशी स्थिर आहे?"),
                _OHM_TRANSFER.correction, (_VOLTAGE_FIXED,), _WRONG_CURRENT),
        _Rubric("ohms_law", "application",
                ("तीन ampere का current चार ohm के resistor से गुज़रता है। Voltage कितने volt है?",
                 "चार ohm च्या resistor मधून तीन ampere current वाहतो। Voltage किती volt आहे?"),
                ("Current और resistance को गुणा करो।", "Current आणि resistance यांचा गुणाकार करा।"),
                ("तीन गुना चार, यानी बारह volt।", "तीन गुणिले चार, म्हणजे बारा volt।"), numeric=12),
        _OHM_TRANSFER,
    ),
    "binary_search": (
        _BINARY_ORDER,
        _Rubric("binary_search", "application",
                ("Sorted array में target, midpoint की value से बड़ा है। अब किस तरफ़ खोजोगे?",
                 "Sorted array मध्ये target हा midpoint च्या value पेक्षा मोठा आहे। आता कोणत्या बाजूला शोधाल?"),
                ("बड़ी values किस तरफ़ होती हैं?", "मोठ्या values कोणत्या बाजूला असतात?"),
                ("दाईं तरफ़ खोजो। छोटी values वाला हिस्सा छोड़ दो।",
                 "उजव्या बाजूला शोधा। लहान values असलेला भाग वगळा।"),
                (r"\bright\b|दाईं|दायीं|दाहिनी|उजव\w*",), r"^\s*(?:left|बाईं|डावीकडे)\s*[।.!]?$"),
        _BINARY_REASON,
    ),
    "derivative": (
        _Rubric("derivative", "conceptual",
                ("किसी point पर derivative क्या बताता है?", "एखाद्या point वर derivative काय सांगतो?"),
                ("उस point की tangent का slope याद करो।", "त्या point वरील tangent चा slope आठवा।"),
                ("Derivative उस point पर बदलाव की दर है। यह tangent का slope है।",
                 "Derivative म्हणजे त्या point वरील बदलाचा दर। तो tangent चा slope आहे।"),
                (r"(?:rate of change|\btangent\b.{0,20}\bslope\b|\bslope\b.{0,20}\btangent\b|बदल\w*\s+(?:की|चा)\s+दर)",),
                _DERIVATIVE_WRONG),
    ),
    "sampling": (
        _Rubric("sampling", "conceptual",
                ("Signal को बहुत कम sampling rate पर sample करने से कौन सी समस्या हो सकती है?",
                 "Signal चा sampling rate खूप कमी असेल तर कोणती समस्या येऊ शकते?"),
                ("सोचो कि ऊँची frequency किसी कम frequency जैसी क्यों दिख सकती है।",
                 "उच्च frequency ही कमी frequency सारखी का दिसू शकते याचा विचार करा।"),
                ("Aliasing हो सकती है। ऊँची frequency कम frequency जैसी दिखाई दे सकती है।",
                 "Aliasing होऊ शकते। उच्च frequency कमी frequency सारखी दिसू शकते।"),
                (r"\baliasing\b|एलियासिंग|अॅलियसिंग|अ‍ॅलियसिंग",), _SAMPLING_WRONG),
    ),
}


def _local(pair, language):
    return pair[language == "mr-IN"]


@dataclass(frozen=True)
class Question:
    id: str
    language: str
    _rubric: _Rubric = field(repr=False)
    attempts: tuple[Attempt, ...] = ()
    finished: bool = False
    transfer: bool = False

    @property
    def topic(self):
        return self._rubric.topic

    @property
    def kind(self):
        return self._rubric.kind

    @property
    def prompt(self):
        return _local(self._rubric.prompt, self.language)


@dataclass(frozen=True)
class Grade:
    question: Question
    attempt: Attempt
    feedback: str
    resolved_concept: str | None = None


@dataclass(frozen=True)
class Viva:
    questions: tuple[Question, ...]

    @property
    def current(self):
        return next((question for question in self.questions if not question.finished), None)

    def answer(self, response):
        question = self.current
        if question is None:
            raise ValueError("There is no open viva question")
        grade = grade_answer(question, response)
        return Viva(tuple(grade.question if item.id == question.id else item
                          for item in self.questions)), grade


@dataclass(frozen=True)
class TeachBack:
    question: Question | None
    feedback: str
    misconception: str | None = None


def _question(rubric, language, *, transfer=False):
    return Question(uuid4().hex, language, rubric, transfer=transfer)


def start_viva(snapshot):
    """Prepare at most three questions. Expose only Viva.current to the learner."""
    topics = dict.fromkeys(snapshot.completed_concepts)
    eligible = [rubric for topic in topics for rubric in _RUBRICS.get(topic, ())]
    ordered = [rubric for kind in ("conceptual", "application", "reasoning")
               for rubric in eligible if rubric.kind == kind]
    # Cover the distinct skills first, then fill any spare slots.
    first = {kind: next((item for item in ordered if item.kind == kind), None)
             for kind in ("conceptual", "application", "reasoning")}
    selected = [item for item in first.values() if item is not None]
    selected.extend(item for item in ordered if item not in selected)
    return Viva(tuple(_question(item, snapshot.language) for item in selected[:3]))


_REPEAT = ("आवाज़ साफ़ नहीं आई। कृपया अपना जवाब फिर से कहो।",
           "आवाज स्पष्ट आला नाही। कृपया उत्तर पुन्हा सांगा।")
_CORRECT = ("सही।", "बरोबर।")
_PARTIAL = ("जवाब का कुछ हिस्सा सही है। ", "उत्तराचा काही भाग बरोबर आहे। ")
_UNCLEAR = re.compile(r"(?:\[?(?:inaudible|unclear|noise|unintelligible|garbled)\]?|अस्पष्ट)[।.!? ]*")
_NUMERIC = re.compile(r"(?:it\s+is\s+|answer\s+is\s+)?([+-]?[0-9]+(?:\.[0-9]+)?|twelve|बारह|बारा)\s*(v|volts?|volt|वोल्ट|व्होल्ट)?\s*(?:है|आहे)?[।.!? ]*")
_EXPLICIT_UNKNOWN = re.compile(r"(?:i\s+don['’]?t\s+know|पता नहीं|माहित नाही|माहीत नाही)[।.!? ]*")


def _response(response):
    if not isinstance(response, Answer):
        response = Answer(response or "")
    text = unicodedata.normalize("NFKC", response.text).casefold().strip()
    text = "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)
    if not response.clear or not any(char.isalnum() for char in text) or _UNCLEAR.fullmatch(text):
        return response.text, ""
    return response.text, text


def _assess(rubric, text):
    if _EXPLICIT_UNKNOWN.fullmatch(text):
        return "incorrect"
    if rubric.numeric is not None:
        match = _NUMERIC.fullmatch(text)
        if match:
            value = match[1]
            return "correct" if value in ("twelve", "बारह", "बारा") or float(value) == rubric.numeric else "incorrect"
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?\s*(?:amperes?|amps?|a|ohms?|ω|ओम|अँपिअर)[।.!? ]*", text):
            return "incorrect"
        return None
    if rubric.contrary and re.search(rubric.contrary, text):
        return "incorrect"
    evidence = [re.search(pattern, text) for pattern in rubric.required]
    if all(evidence):
        for match in evidence:
            before = text[max(0, match.start() - 28):match.start()]
            after = text[match.end():match.end() + 20]
            if re.search(r"\b(?:no|not|never)\s+(?:(?:a|need|required|be|is|have\s+to\s+be)\s+)*$", before) or re.match(r"\s*(?:नहीं|नाही)", after):
                return "incorrect"
        return "correct"
    if any(evidence):
        return "partial"
    if re.search(r"\b(?:current|resistance|voltage|midpoint|left|right|unsorted|frequency|quantization|integral)\b|करंट|रोध|धारा|बाईं|डावी|वाढ|घट|कमी", text):
        return "incorrect"
    return None


def grade_answer(question, response, *, hint_used=False):
    """Grade an answer against a private rubric without mutating session state."""
    if question.finished:
        raise ValueError("This question is already complete")
    original, text = _response(response)
    rubric, lang = question._rubric, question.language
    used_hint = hint_used or any(item.hint_used for item in question.attempts)
    retry = any(item.correctness in {"incorrect", "partial"} for item in question.attempts)
    correctness = _assess(rubric, text) if text else None
    resolved = None
    finished = False
    if correctness is None:
        outcome, feedback = "ungraded", _local(_REPEAT, lang)
    elif correctness == "correct":
        outcome, feedback, finished = ("assisted" if used_hint else "independent"), _local(_CORRECT, lang), True
        if question.transfer:
            resolved = question.topic
    elif retry:
        outcome, feedback, finished = "unresolved", _local(rubric.correction, lang), True
    else:
        outcome = "unresolved"
        feedback = _local(("एक बार फिर कोशिश करो।", "एकदा पुन्हा प्रयत्न करा।"), lang) if used_hint else _local(rubric.hint, lang)
        if correctness == "partial":
            missing = next((_local(label, lang) for pattern, label in zip(rubric.required, rubric.missing)
                            if not re.search(pattern, text)), "")
            feedback = _local(_PARTIAL, lang) + missing + feedback
    attempt = Attempt(original, correctness, outcome, used_hint or (correctness is not None and not finished),
                      int(retry and correctness is not None))
    updated = replace(question, attempts=(*question.attempts, attempt), finished=finished)
    return Grade(updated, attempt, feedback, resolved)


def teach_back(snapshot, explanation):
    """Identify a supported misconception and pose a transfer question."""
    _, text = _response(explanation)
    lang = snapshot.language
    if not text:
        return TeachBack(None, _local(_REPEAT, lang))
    if "ohms_law" in snapshot.completed_concepts and re.search(_CURRENT, text) and re.search(_RESISTANCE, text):
        question = _question(_OHM_TRANSFER, lang, transfer=True)
        suggests_wrong_relation = re.search(_CURRENT_UP, text) and re.search(_RESISTANCE_UP, text)
        at_fixed_voltage = not re.search(_VOLTAGE, text) or re.search(_VOLTAGE_FIXED, text)
        misconception = "current_increases_with_resistance" if suggests_wrong_relation and at_fixed_voltage else None
        return TeachBack(question, question.prompt, misconception)
    if "binary_search" in snapshot.completed_concepts and re.search(r"\bbinary\s+search\b|बायनरी\s+सर्च|बाइनरी\s+सर्च", text):
        rubric = replace(_BINARY_ORDER, kind="reasoning", prompt=(
            "अगर array का बीच वाला मान सबसे छोटा हो, तो क्या Binary search भरोसेमंद होगी? Array को पहले कैसा होना चाहिए?",
            "Array च्या मधली value सर्वांत लहान असेल, तर Binary search विश्वासार्ह ठरेल का? Array आधी कसा हवा?",
        ))
        question = _question(rubric, lang, transfer=True)
        misconception = "binary_search_on_unsorted_array" if re.search(_UNSORTED_OK, text) else None
        return TeachBack(question, question.prompt, misconception)
    for topic, cue, contrary, misconception, prompt in (
        ("derivative", r"\bderivative\b|अवकलज|डेरिवेटिव", _DERIVATIVE_WRONG,
         "derivative_as_average_rate",
         ("दो रास्तों की औसत ढलान एक है। क्या एक मोड़ पर उनकी ढलान अलग हो सकती है? उस point का derivative क्या बताता है?",
          "दोन रस्त्यांचा सरासरी उतार सारखा आहे। एखाद्या वळणावर त्यांचा उतार वेगळा असू शकतो का? त्या point चा derivative काय सांगतो?")),
        ("sampling", r"\bsampl\w+\b|सॅम्पलिंग|सैंपलिंग|नमुना", _SAMPLING_WRONG,
         "undersampling_preserves_frequency",
         ("तेज़ घूमता पहिया वीडियो में धीमा दिखता है। कम sampling rate से होने वाली इस समस्या का नाम क्या है?",
          "वेगाने फिरणारे चाक व्हिडिओत हळू दिसते। कमी sampling rate मुळे होणाऱ्या या समस्येला काय म्हणतात?")),
    ):
        if topic in snapshot.completed_concepts and re.search(cue, text):
            rubric = replace(_RUBRICS[topic][0], kind="reasoning", prompt=prompt)
            question = _question(rubric, lang, transfer=True)
            return TeachBack(question, question.prompt, misconception if re.search(contrary, text) else None)
    return TeachBack(None, _local(("हमने जो concept पूरा किया, उसका एक उदाहरण देकर समझाओ।",
                                   "आपण पूर्ण केलेली संकल्पना एका उदाहरणाने समजावून सांगा।"), lang))

"""Confidence-gated deterministic STEM routing and verified educational knowledge cache."""
from dataclasses import dataclass
import re
from math_engine import MathError, calculate, lesson_calculation

CONTENT_VERSION = "1.0"

_CONTEXT_DEPENDENT = re.compile(
    r"\b(?:this|that|it|they|above|previous|earlier|again|example|numerical|code|python|why|how|compare|difference|not|more|detail|details)\b|"
    r"(?:^|\s)(?:यह|ये|वह|वो|इसका|उसका|पिछला|उदाहरण|कोड|क्यों|कैसे|नहीं|नही|अधिक|विस्तार|हे|ते|त्याचा|याचा|मागचा|नाही)(?:\s|$)",
    re.IGNORECASE,
)

_COMPLEXITY = {
    "binary search": ("O(log n)", "Binary search halves the sorted search space each step, so its time complexity is O(log n).",
                      "बाइनरी सर्च हर चरण में सॉर्टेड सर्च स्पेस को आधा करता है, इसलिए इसकी टाइम कॉम्प्लेक्सिटी O(log n) है।",
                      "बायनरी सर्च प्रत्येक पायरीत सॉर्टेड सर्च स्पेस निम्मा करतो, म्हणून त्याची टाइम कॉम्प्लेक्सिटी O(log n) आहे."),
    "linear search": ("O(n)", "Linear search checks elements one by one, so its worst-case time complexity is O(n).",
                      "लीनियर सर्च तत्वों को एक-एक करके जांचता है, इसलिए इसकी वर्स्ट-केस टाइम कॉम्प्लेक्सिटी O(n) है।",
                      "लिनियर सर्च घटक एक-एक करून तपासतो, म्हणून त्याची वर्स्ट-केस टाइम कॉम्प्लेक्सिटी O(n) आहे."),
    "merge sort": ("O(n log n)", "Merge sort divides and merges arrays recursively, giving O(n log n) time complexity in all cases.",
                   "मर्ज सॉर्ट ऐरे को रिकर्सिवली विभाजित और मर्ज करता है, जिससे सभी मामलों में O(n log n) टाइम कॉम्प्लेक्सिटी मिलती है।",
                   "मर्ज सॉर्ट अॅरे रिकर्सिव्हली विभागतो आणि मर्ज करतो, ज्यामुळे सर्व प्रकरणांत O(n log n) टाइम कॉम्प्लेक्सिटी मिळते."),
    "dijkstra": ("O((V + E) log V)", "Dijkstra's algorithm with a binary heap runs in O((V + E) log V) time for non-negative edge weights.",
                 "नॉन-नेगेटिव एज वेट्स के लिए बाइनरी हीप के साथ डाइक्स्ट्रा एल्गोरिदम O((V + E) log V) समय में चलता है।",
                 "नॉन-नेगेटिव्ह एज वेट्ससाठी बायनरी हीपसह डायक्स्ट्रा अल्गोरिदम O((V + E) log V) वेळेत चालतो."),
}

def _pick_lang(lang: str, en: str, hi: str, mr: str) -> str:
    if lang.startswith("mr"):
        return mr
    if lang.startswith("hi"):
        return hi
    return en


def solve_local_stem(question: str, lang: str) -> tuple[str, str] | None:
    """Return (spoken_text, formula_card) only when inputs are explicit and unambiguous."""
    text = " ".join(question.strip().split())
    if not text or len(text) > 200:
        return None
    low = text.casefold()

    # Only answer a named algorithm and an unambiguous complexity measure.
    if "complexity" in low or "कॉम्प्लेक्सिटी" in low:
        measure = "space" if "space" in low else "time" if "time" in low else None
        case = "best" if "best" in low else "worst" if "worst" in low else None
        if measure and not ("space" in low and "time" in low):
            for algo, (worst_time, _, _, _) in _COMPLEXITY.items():
                if algo not in low:
                    continue
                space = {"binary search": "O(1)", "linear search": "O(1)",
                         "merge sort": "O(n)", "dijkstra": "O(V + E)"}[algo]
                best = {"binary search": "O(1)", "linear search": "O(1)",
                        "merge sort": "O(n log n)", "dijkstra": worst_time}[algo]
                cost = space if measure == "space" else best if case == "best" else worst_time
                qualifier = (case + "-case " if case else "") + measure
                sentence = _pick_lang(lang,
                    f"The {qualifier} complexity of {algo} is {cost}.",
                    f"{algo} की {qualifier} कॉम्प्लेक्सिटी {cost} है।",
                    f"{algo} ची {qualifier} कॉम्प्लेक्सिटी {cost} आहे.")
                return sentence, f"{algo.title()} {qualifier}: {cost}"

    # 2. Explicit unit conversion: "convert 5 km to m" or "500 mA in A"
    conv = re.search(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*(km|m|cm|kv|v|mv|a|ma|kohm|ohm)\s+(?:to|in|into|में|मध्ये)\s+(km|m|cm|kv|v|mv|a|ma|kohm|ohm)\b", low)
    if conv:
        try:
            verified = calculate({"operation": "convert", "value": float(conv[1]),
                                  "from_unit": conv[2], "to_unit": conv[3]})
        except MathError:
            pass
        else:
            res_s = f"{verified['value']:.12g}"
            return (
                _pick_lang(
                    lang,
                    f"{conv[1]} {conv[2]} equals {res_s} {conv[3]}.",
                    f"{conv[1]} {conv[2]} बराबर {res_s} {conv[3]} होता है।",
                    f"{conv[1]} {conv[2]} म्हणजे {res_s} {conv[3]} होते.",
                ),
                f"{conv[1]} {conv[2]} = {res_s} {conv[3]}",
            )

    # 3. Extract explicit named quantities, then use the shared Pint/SymPy engine.
    patterns = {
        "V": r"\bvoltage\s*(?:=|is|of)?\s*([+-]?\d+(?:\.\d+)?)\s*(v|volts?)\b",
        "I": r"\bcurrent\s*(?:=|is|of)?\s*([+-]?\d+(?:\.\d+)?)\s*(a|amps?|amperes?)\b",
        "R": r"\bresistance\s*(?:=|is|of)?\s*([+-]?\d+(?:\.\d+)?)\s*(ohms?)\b",
    }
    givens = {}
    for name, pattern in patterns.items():
        found = list(re.finditer(pattern, low))
        if len(found) > 1:
            return None
        if found:
            givens[name] = {"value": float(found[0][1]), "unit": found[0][2]}
    if len(givens) == 2:
        target = ({"V", "I", "R"} - givens.keys()).pop()
        label = {"V": "voltage", "I": "current", "R": "resistance"}[target]
        if re.search(r"\b" + label + r"\b", low):
            try:
                request = lesson_calculation(text, "electrical circuit", givens, target=target)
                verified = calculate(request) if request else None
            except MathError:
                return None
            if verified:
                value = f"{verified['value']:.12g}"
                unit = {"V": "V", "I": "A", "R": "ohm"}[target]
                formula = {"V": "I * R", "I": "V / R", "R": "V / I"}[target]
                card = f"{target} = {formula} = {value} {unit}"
                return (_pick_lang(lang,
                    f"By Ohm's law, {label} is {value} {unit}.",
                    f"ओम के नियम से {label} {value} {unit} है।",
                    f"ओहमच्या नियमानुसार {label} {value} {unit} आहे."), card)

    return None


@dataclass(frozen=True)
class KnowledgeEntry:
    topic: str
    concept: str
    aliases: tuple[str, ...]
    formula: str
    en: str
    hi: str
    mr: str
    version: str = CONTENT_VERSION


KNOWLEDGE_BASE: tuple[KnowledgeEntry, ...] = (
    KnowledgeEntry(
        "circuits", "ohms_law", ("ohm's law", "ohms law", "ओम का नियम", "ओहमचा नियम"),
        "V = I * R",
        "Ohm's law states that voltage across a conductor is directly proportional to current at constant temperature, so V = I * R.",
        "ओम का नियम कहता है कि स्थिर तापमान पर किसी कंडक्टर के सिरों पर वोल्टेज करंट के समानुपाती होता है, यानी V = I * R।",
        "ओहमचा नियम सांगतो की स्थिर तापमानाला वाहकावरील व्होल्टेज करंटच्या समप्रमाणात असते, म्हणजेच V = I * R.",
    ),
    KnowledgeEntry(
        "circuits", "kirchhoff_laws", ("kirchhoff's law", "kirchhoffs law", "kirchhoff's laws", "kcl", "kvl"),
        "sum(I_in) = sum(I_out); sum(V_loop) = 0",
        "Kirchhoff's current law states that total current entering a node equals total current leaving it, and Kirchhoff's voltage law states that the sum of voltages around any closed loop is zero.",
        "किरचॉफ का करंट नियम कहता है कि किसी नोड में आने वाला कुल करंट बाहर जाने वाले कुल करंट के बराबर होता है, और वोल्टेज नियम कहता है कि किसी बंद लूप में सभी वोल्टेज का योग शून्य होता है।",
        "किर्चॉफचा करंट नियम सांगतो की नोडमध्ये येणारा एकूण करंट बाहेर जाणाऱ्या एकूण करंटइतका असतो, आणि व्होल्टेज नियम सांगतो की बंद लूपमधील सर्व व्होल्टेजची बेरीज शून्य असते.",
    ),
    KnowledgeEntry(
        "circuits", "capacitance", ("capacitance", "capacitor", "धारिता", "कॅपॅसिटर"),
        "C = Q / V",
        "Capacitance measures how much electric charge a capacitor stores per unit voltage, given by C = Q / V in farads.",
        "कैपेसिटेंस यह मापता है कि कोई कैपेसिटर प्रति यूनिट वोल्टेज कितना इलेक्ट्रिक चार्ज स्टोर करता है, जिसे फैरड में C = Q / V से दर्शाते हैं।",
        "कॅपॅसिटन्स मोजतो की कॅपॅसिटर प्रति युनिट व्होल्टेज किती इलेक्ट्रिक चार्ज साठवतो, जो फॅरडमध्ये C = Q / V ने दर्शवला जातो.",
    ),
    KnowledgeEntry(
        "algorithms", "binary_search", ("binary search", "बाइनरी सर्च", "बायनरी सर्च"),
        "mid = (low + high) // 2 | O(log n)",
        "Binary search finds a target in a sorted array by repeatedly checking the middle element and halving the search interval, running in O(log n) time.",
        "बाइनरी सर्च किसी सॉर्टेड ऐरे में बीच के तत्व की जांच करके और सर्च अंतराल को आधा करके टारगेट खोजता है, और यह O(log n) समय में चलता है।",
        "बायनरी सर्च सॉर्टेड अॅरेमध्ये मधला घटक तपासून आणि सर्च अंतराल निम्मा करून लक्ष्य शोधतो, आणि तो O(log n) वेळेत चालतो.",
    ),
    KnowledgeEntry(
        "algorithms", "big_o", ("big o notation", "big-o notation", "big o", "बिग ओ"),
        "f(n) = O(g(n))",
        "Big-O notation describes the upper bound on how an algorithm's runtime or space grows as the input size n becomes large.",
        "बिग-ओ नोटेशन यह बताता है कि इनपुट आकार n बढ़ने पर किसी एल्गोरिदम का रनटाइम या स्पेस अधिकतम किस दर से बढ़ता है।",
        "बिग-ओ नोटेशन हे दर्शवते की इनपुट आकार n वाढल्यावर अल्गोरिदमचा रनटाइम किंवा स्पेस जास्तीत जास्त कोणत्या दराने वाढतो.",
    ),
    KnowledgeEntry(
        "algorithms", "dijkstra", ("dijkstra's algorithm", "dijkstra algorithm", "dijkstra"),
        "O((V + E) log V)",
        "Dijkstra's algorithm finds shortest paths from a source vertex to all other vertices in a graph with non-negative edge weights.",
        "डाइक्स्ट्रा एल्गोरिदम नॉन-नेगेटिव एज वेट्स वाले ग्राफ में एक सोर्स वर्टेक्स से सभी अन्य वर्टेक्स तक सबसे छोटा रास्ता खोजता है।",
        "डायक्स्ट्रा अल्गोरिदम नॉन-नेगेटिव्ह एज वेट्स असलेल्या ग्राफमध्ये सोर्स व्हर्टेक्सपासून इतर सर्व व्हर्टेक्सपर्यंतचा सर्वात लहान मार्ग शोधतो.",
    ),
    KnowledgeEntry(
        "linear_algebra", "eigenvalues", ("eigenvalue", "eigenvalues", "आयगेनवैल्यू", "आयगेनव्हॅल्यू"),
        "A * v = lambda * v",
        "An eigenvalue lambda of a matrix A is a scalar factor by which a non-zero eigenvector v is scaled when multiplied by A.",
        "किसी मैट्रिक्स A की आयगेनवैल्यू lambda वह स्केलर गुणांक है जिससे एक नॉन-ज़ीरो आयगेनवेक्टर v, A से गुणा होने पर स्केल होता है।",
        "मॅट्रिक्स A ची आयगेनव्हॅल्यू lambda म्हणजे असा स्केलर घटक आहे ज्याने नॉन-झिरो आयगेनव्हेक्टर v, A ने गुणल्यावर स्केल होतो.",
    ),
    KnowledgeEntry(
        "calculus", "derivatives", ("derivative", "derivatives", "अवकलज", "डेरिव्हेटिव्ह"),
        "f'(x) = lim(h->0) (f(x+h) - f(x)) / h",
        "A derivative measures the instantaneous rate of change of a function with respect to its input variable.",
        "डेरिवेटिव किसी फंक्शन के इनपुट वेरिएबल के सापेक्ष तात्कालिक परिवर्तन की दर को मापता है।",
        "डेरिव्हेटिव्ह फंक्शनच्या इनपुट व्हेरिएबलच्या सापेक्ष तात्कालिक बदलाचा दर मोजतो.",
    ),
    KnowledgeEntry(
        "signals", "sampling", ("nyquist", "sampling theorem", "सैम्पलिंग", "सॅम्पलिंग"),
        "f_s >= 2 * f_max",
        "The Nyquist sampling theorem states that a band-limited signal can be reconstructed exactly if sampled at least twice its highest frequency.",
        "नाइक्विस्ट सैम्पलिंग प्रमेय कहता है कि किसी बैंड-लिमिटेड सिग्नल को उसकी अधिकतम आवृत्ति से कम से कम दोगुनी दर पर सैम्पल करने पर पूरी तरह पुनर्निर्मित किया जा सकता है।",
        "नायक्विस्ट सॅम्पलिंग प्रमेय सांगतो की बँड-लिमिटेड सिग्नल त्याच्या कमाल वारंवारतेच्या किमान दुप्पट दराने सॅम्पल केल्यास अचूकपणे पुन्हा तयार करता येतो.",
    ),
    KnowledgeEntry(
        "probability", "probability", ("basic probability", "probability", "प्रायिकता", "संभाव्यता"),
        "P(E) = favorable / total (0 <= P(E) <= 1)",
        "Probability quantifies how likely an event is to occur on a scale from 0 to 1, equal to favorable outcomes divided by total equally likely outcomes.",
        "प्रायिकता किसी घटना के घटित होने की संभावना को 0 से 1 के पैमाने पर मापती है, जो अनुकूल परिणामों और कुल समान संभावित परिणामों का अनुपात है।",
        "संभाव्यता एखाद्या घटनेची शक्यता 0 ते 1 या प्रमाणात मोजते, जी अनुकूल परिणाम आणि एकूण समान संभाव्य परिणामांचे गुणोत्तर असते.",
    ),
)


def lookup_knowledge(question: str, lang: str) -> tuple[KnowledgeEntry, str] | None:
    """Strict self-contained concept lookup; returns None for contextual or ambiguous queries."""
    text = " ".join(question.strip().split())
    if not text or len(text) > 120 or _CONTEXT_DEPENDENT.search(text):
        return None
    low = text.casefold().strip("?.!। ")
    # Require explicit definitional framing so we don't hijack open-ended questions.
    frame = re.match(r"^(?:what is|define|explain|tell me about)\s+", low)
    if frame:
        concept = re.sub(r"^(?:a|an|the)\s+", "", low[frame.end():])
    else:
        frame = re.fullmatch(r"(.+?)\s+(?:क्या है|किसे कहते हैं|म्हणजे काय)", low)
        if not frame:
            return None
        concept = frame[1]
    for entry in KNOWLEDGE_BASE:
        if concept in entry.aliases:
            return entry, _pick_lang(lang, entry.en, entry.hi, entry.mr)
    return None


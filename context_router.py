"""Read-only multilingual context routing and STEM sense disambiguation."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

CANONICAL_DOMAINS = (
    "circuits",
    "graph",
    "calculus",
    "signals",
    "complexity",
    "algebra",
    "probability",
    "ml",
)

DOMAIN_ALIASES = {
    "circuit": "circuits",
    "circuits": "circuits",
    "electric": "circuits",
    "electrical": "circuits",
    "electronics": "circuits",
    "electricity": "circuits",
    "ohm": "circuits",
    "ohms": "circuits",
    "kirchhoff": "circuits",
    "सर्किट": "circuits",
    "परिपथ": "circuits",
    "graph": "graph",
    "graphs": "graph",
    "graph theory": "graph",
    "ग्राफ": "graph",
    "calculus": "calculus",
    "differentiation": "calculus",
    "integration": "calculus",
    "अवकलन": "calculus",
    "समाकलन": "calculus",
    "signal": "signals",
    "signals": "signals",
    "dsp": "signals",
    "सिग्नल": "signals",
    "complexity": "complexity",
    "algorithm": "complexity",
    "algorithms": "complexity",
    "data structures": "complexity",
    "binary search": "complexity",
    "sliding window": "complexity",
    "algebra": "algebra",
    "linear algebra": "algebra",
    "बीजगणित": "algebra",
    "probability": "probability",
    "statistics": "probability",
    "stats": "probability",
    "संभाव्यता": "probability",
    "ml": "ml",
    "machine learning": "ml",
    "deep learning": "ml",
    "मशीन लर्निंग": "ml",
}

LANGUAGE_CODES = {
    "hindi": "hi-IN",
    "हिन्दी": "hi-IN",
    "हिंदी": "hi-IN",
    "marathi": "mr-IN",
    "मराठी": "mr-IN",
    "english": "en-IN",
    "अंग्रेजी": "en-IN",
    "इंग्रजी": "en-IN",
    "auto": "auto",
}

RESET_PHRASES = frozenset({
    "reset",
    "reset session",
    "start over",
    "clear session",
    "clear memory",
    "new session",
    "session reset karo",
    "session reset करो",
    "session रीसेट कर",
    "सत्र रीसेट करा",
    "सब कुछ रीसेट करो",
    "नए सिरे से शुरू करो",
    "पुन्हा पहिल्यापासून सुरू कर",
})

ACK_WORDS = frozenset({
    "ok",
    "okay",
    "k",
    "kk",
    "yes",
    "yeah",
    "yep",
    "yup",
    "sure",
    "got it",
    "understood",
    "alright",
    "all right",
    "thanks",
    "thank you",
    "thx",
    "cool",
    "nice",
    "fine",
    "great",
    "hmm",
    "hm",
    "hmmm",
    "uh huh",
    "right",
    "theek",
    "thik",
    "theek hai",
    "thik hai",
    "haan",
    "han",
    "ji",
    "ji haan",
    "achha",
    "accha",
    "acha",
    "samajh gaya",
    "samajh gayi",
    "samajh aaya",
    "shukriya",
    "dhanyawad",
    "धन्यवाद",
    "ठीक",
    "ठीक है",
    "हाँ",
    "हां",
    "जी",
    "अच्छा",
    "हूँ",
    "हम",
    "हं",
    "समझ गया",
    "समझ आया",
    "हो",
    "होय",
    "बरं",
    "बरे",
    "ठीक आहे",
    "समजलं",
    "समजले",
    "कळलं",
    "कळले",
    "आभार",
    "chan",
    "chhan",
    "bara",
    "barobar",
    "बरोबर",
})

INCOMPLETE_FRAGMENTS = frozenset({
    "and",
    "आणि",
    "और",
    "tell",
    "till",
    "um",
    "uh",
    "tell me about",
    "what is",
    "explain me",
    "click",
    "double it",
    "half it",
    "halve it",
    "triple it",
})

UNNAMED_RETURN_PHRASES = frozenset({
    "previous",
    "previous topic",
    "previous question",
    "previous problem",
    "last topic",
    "last question",
    "go back",
    "go back to previous",
    "go back to the previous topic",
    "go back to the previous question",
    "go back to previous topic",
    "go back to previous question",
    "back to previous",
    "back to previous topic",
    "back to previous question",
    "back to the previous topic",
    "back to the previous question",
    "return to previous",
    "return to previous topic",
    "return to the previous topic",
    "return to the previous question",
    "पहले वाला",
    "पहले वाला समझाओ",
    "पिछला वाला",
    "पिछला सवाल",
    "पिछला विषय",
    "पिछले सवाल पर वापस जाओ",
    "पिछले विषय पर वापस जाओ",
    "पिछले प्रश्न पर जाओ",
    "मागचा प्रश्न",
    "मागचा विषय",
    "मागचा प्रश्न पुन्हा सांग",
    "आधीचा विषय",
    "आधीच्या विषयावर परत जा",
    "आधीच्या प्रश्नावर परत जा",
    "मागील विषयावर परत जा",
    "pehle wala",
    "pehle wala question",
    "pehle wala topic",
    "pehle wala samjhao",
    "pichla topic",
    "pichla question",
    "pichle sawal par wapas jao",
    "magcha prashna",
    "magcha topic",
    "adhichya vishayavar parat ja",
})

FOLLOWUP_CUES = frozenset({
    "same question",
    "the same question",
    "answer the same question",
    "same example",
    "another example",
    "give example",
    "give an example",
    "give me an example",
    "with example",
    "with an example",
    "example please",
    "example do",
    "numerical example",
    "explain again",
    "explain it",
    "sorry explain",
    "please explain",
    "repeat",
    "repeat that",
    "say that again",
    "iska answer",
    "iska example",
    "iska formula",
    "tyacha example",
    "tyacha answer",
    "tyache uttar",
    "तोच प्रश्न",
    "पुन्हा समजावून सांग",
    "वही सवाल",
    "फिर समझाओ",
    "उदाहरण दो",
    "उदाहरण द्या",
    "मराठीत उदाहरण द्या",
    "हिंदी में उदाहरण दो",
})

# Strong, domain-specific keyword cues (ordered by specificity; ASCII words matched on boundaries).
DOMAIN_CUES: dict[str, tuple[str, ...]] = {
    "circuits": (
        "ohm's law",
        "ohms law",
        "kirchhoff",
        "kcl",
        "kvl",
        "circuits",
        "circuit",
        "electronics",
        "electricity",
        "voltage",
        "volt",
        "volts",
        "millivolt",
        "ohm",
        "ohms",
        "kiloohm",
        "ampere",
        "amperes",
        "milliampere",
        "milliamp",
        "microampere",
        "coulomb",
        "coulombs",
        "resistor",
        "resistivity",
        "conductance",
        "impedance",
        "reactance",
        "capacitance",
        "capacitor",
        "inductance",
        "inductor",
        "potential difference",
        "voltage divider",
        "current divider",
        "series circuit",
        "parallel circuit",
        "short circuit",
        "open circuit",
        "watt",
        "watts",
        "kilowatt",
        "electric current",
        "electrical resistance",
        "electrical power",
        "electric field",
        "magnetic field",
        "diode",
        "transistor",
        "सर्किट",
        "परिपथ",
        "व्होल्टेज",
        "वोल्टेज",
        "वोल्ट",
        "व्होल्ट",
        "रेझिस्टन्स",
        "रेजिस्टेंस",
        "प्रतिरोध",
        "ओम",
        "ओहम",
        "एम्पियर",
        "किरचॉफ",
        "किर्चॉफ",
        "विद्युत",
        "धारा",
        "विभव",
    ),
    "graph": (
        "graph theory",
        "directed graph",
        "undirected graph",
        "weighted graph",
        "adjacency list",
        "adjacency matrix",
        "breadth-first search",
        "depth-first search",
        "breadth first search",
        "depth first search",
        "bfs",
        "dfs",
        "dijkstra",
        "eulerian",
        "topological sort",
        "in-degree",
        "out-degree",
        "spanning tree",
        "connected component",
        "vertex",
        "vertices",
        "edge",
        "edges",
        "edge weight",
        "binary tree",
        "tree root",
        "root node",
        "linked list",
        "व्हर्टेक्स",
        "शीर्ष",
        "अॅडजेसन्सी",
        "डायक्स्ट्रा",
    ),
    "calculus": (
        "calculus",
        "derivative",
        "differentiation",
        "differentiate",
        "differential",
        "integration",
        "integrate",
        "integrand",
        "antiderivative",
        "definite integral",
        "indefinite integral",
        "partial derivative",
        "directional derivative",
        "chain rule",
        "product rule",
        "quotient rule",
        "integration by parts",
        "inflection point",
        "local minimum",
        "local maximum",
        "taylor series",
        "tangent",
        "secant",
        "nabla",
        "curve plot",
        "function plot",
        "plot of",
        "coordinate plane",
        "डेरिव्हेटिव्ह",
        "डेरिवेटिव",
        "इंटीग्रल",
        "अवकलन",
        "समाकलन",
    ),
    "signals": (
        "signals",
        "signal processing",
        "amplitude",
        "angular frequency",
        "phase shift",
        "wavelength",
        "sampling rate",
        "sample period",
        "nyquist",
        "aliasing",
        "convolution",
        "impulse response",
        "step response",
        "fourier",
        "laplace",
        "bandwidth",
        "passband",
        "stopband",
        "low-pass filter",
        "high-pass filter",
        "signal-to-noise",
        "spectrum",
        "spectrogram",
        "hertz",
        "hz",
        "khz",
        "mhz",
        "discrete signal",
        "quantization",
        "फ्रिक्वेन्सी",
        "सॅम्पलिंग",
        "नायक्विस्ट",
        "अॅलियसिंग",
        "फूरिये",
    ),
    "complexity": (
        "binary search",
        "sliding window",
        "asymptotic",
        "big o",
        "big omega",
        "big theta",
        "time complexity",
        "space complexity",
        "auxiliary space",
        "amortized",
        "recurrence",
        "linearithmic",
        "quadratic time",
        "logarithmic",
        "worst case",
        "average case",
        "recursion depth",
        "sorted array",
        "quicksort",
        "mergesort",
        "algorithm",
        "algorithms",
        "data structures",
        "subroutine",
        "bisect",
        "बिग ओ",
        "अमॉर्टाइज्ड",
        "रिकरन्स",
        "काल जटिलता",
    ),
    "algebra": (
        "algebra",
        "linear algebra",
        "algebraic field",
        "finite field",
        "galois",
        "coefficient",
        "polynomial",
        "monomial",
        "factorization",
        "quadratic equation",
        "discriminant",
        "linear system",
        "eigenvalue",
        "eigenvector",
        "matrix rank",
        "determinant",
        "exponent",
        "square root",
        "cube root",
        "polynomial root",
        "equation root",
        "inequality",
        "slope-intercept",
        "गुणांक",
        "बहुपद",
        "बीजगणित",
        "घातांक",
        "डिस्क्रिमिनंट",
    ),
    "probability": (
        "probability",
        "statistics",
        "statistical",
        "sample space",
        "conditional probability",
        "mutually exclusive",
        "permutation",
        "combination",
        "random variable",
        "expected value",
        "variance",
        "standard deviation",
        "bernoulli",
        "binomial distribution",
        "probability mass",
        "bayes",
        "posterior",
        "prior",
        "likelihood",
        "sampling bias",
        "estimator bias",
        "relative frequency",
        "frequency table",
        "histogram",
        "संभाव्यता",
        "सशर्त प्रायिकता",
        "क्रमचय",
        "संचय",
        "विचरण",
    ),
    "ml": (
        "machine learning",
        "supervised learning",
        "unsupervised learning",
        "gradient descent",
        "neural network",
        "neural",
        "overfitting",
        "underfitting",
        "confusion matrix",
        "cross validation",
        "hyperparameter",
        "learning rate",
        "regularization",
        "loss function",
        "feature vector",
        "training set",
        "validation set",
        "holdout set",
        "data leakage",
        "class imbalance",
        "classification",
        "regression",
        "model bias",
        "bias-variance",
        "model weight",
        "weights and biases",
        "मशीन लर्निंग",
        "ओव्हरफिटिंग",
        "ग्रेडियंट डिसेंट",
        "वर्गीकरण",
    ),
}

# Ambiguous STEM terms (Task 4) and their candidate domains + clarification choices.
AMBIGUOUS_TERMS: dict[str, dict[str, Any]] = {
    "node": {
        "candidates": ("circuits", "graph"),
        "choices": [
            {"domain": "circuits", "sense": "junction", "label": "Circuit junction"},
            {"domain": "graph", "sense": "vertex", "label": "Graph vertex"},
        ],
    },
    "power": {
        "candidates": ("circuits", "algebra"),
        "choices": [
            {"domain": "circuits", "sense": "electrical_power", "label": "Electrical power (P = V * I)"},
            {"domain": "algebra", "sense": "exponent", "label": "Exponent / algebraic power"},
        ],
    },
    "bias": {
        "candidates": ("circuits", "probability", "ml"),
        "choices": [
            {"domain": "circuits", "sense": "circuit_bias", "label": "Electronics / circuit biasing"},
            {"domain": "probability", "sense": "statistical_bias", "label": "Statistics / sampling bias"},
            {"domain": "ml", "sense": "model_bias", "label": "Machine learning model bias"},
        ],
    },
    "gradient": {
        "candidates": ("calculus", "ml"),
        "choices": [
            {"domain": "calculus", "sense": "vector_gradient", "label": "Calculus gradient (partial derivatives)"},
            {"domain": "ml", "sense": "gradient_descent", "label": "ML gradient descent optimization"},
        ],
    },
    "frequency": {
        "candidates": ("signals", "probability"),
        "choices": [
            {"domain": "signals", "sense": "signal_frequency", "label": "Signal / wave frequency (Hz)"},
            {"domain": "probability", "sense": "statistical_frequency", "label": "Statistics / occurrence frequency"},
        ],
    },
    "sample": {
        "candidates": ("signals", "probability"),
        "choices": [
            {"domain": "signals", "sense": "signal_sample", "label": "Signals / discrete sampling"},
            {"domain": "probability", "sense": "statistical_sample", "label": "Probability / statistical sample"},
        ],
    },
    "weight": {
        "candidates": ("ml", "graph"),
        "choices": [
            {"domain": "ml", "sense": "model_weight", "label": "ML model parameter weight"},
            {"domain": "graph", "sense": "edge_weight", "label": "Graph edge weight"},
        ],
    },
    "root": {
        "candidates": ("algebra", "graph"),
        "choices": [
            {"domain": "algebra", "sense": "equation_root", "label": "Algebraic / equation root"},
            {"domain": "graph", "sense": "tree_root", "label": "Tree / graph root node"},
        ],
    },
    "field": {
        "candidates": ("circuits", "algebra"),
        "choices": [
            {"domain": "circuits", "sense": "electric_field", "label": "Electric / magnetic field"},
            {"domain": "algebra", "sense": "algebraic_field", "label": "Algebraic field"},
        ],
    },
    "function": {
        "candidates": ("algebra", "complexity"),
        "choices": [
            {"domain": "algebra", "sense": "math_function", "label": "Mathematical function f(x)"},
            {"domain": "complexity", "sense": "code_function", "label": "Programming function / subroutine"},
        ],
    },
    "graph": {
        "candidates": ("graph", "calculus"),
        "choices": [
            {"domain": "graph", "sense": "graph_theory", "label": "Graph theory (vertices & edges)"},
            {"domain": "calculus", "sense": "function_plot", "label": "Function graph / curve plot"},
        ],
    },
}

# Multilingual aliases for ambiguous STEM terms -> canonical term key.
AMBIGUOUS_ALIASES = {
    "node": "node",
    "nodes": "node",
    "नोड": "node",
    "power": "power",
    "पॉवर": "power",
    "शक्ति": "power",
    "bias": "bias",
    "बायस": "bias",
    "gradient": "gradient",
    "ग्रेडियंट": "gradient",
    "frequency": "frequency",
    "फ्रिक्वेन्सी": "frequency",
    "आवृत्ति": "frequency",
    "sample": "sample",
    "samples": "sample",
    "सॅम्पल": "sample",
    "weight": "weight",
    "weights": "weight",
    "वेट": "weight",
    "भार": "weight",
    "root": "root",
    "roots": "root",
    "रूट": "root",
    "मूल": "root",
    "field": "field",
    "fields": "field",
    "फील्ड": "field",
    "क्षेत्र": "field",
    "function": "function",
    "functions": "function",
    "फंक्शन": "function",
    "graph": "graph",
    "graphs": "graph",
    "ग्राफ": "graph",
}

TEMPORAL_CURRENT_RE = re.compile(
    r"\bcurrent\s+(?:step|line|index|value|element|mid|low|high|array|state|code|position|version|topic|thread)\b"
)
NON_ELECTRICAL_RESISTANCE_RE = re.compile(
    r"\b(?:air|wind|fluid|water|thermal|antibiotic|drug|pest)\s+resistance\b"
)
ELECTRICAL_UNIT_RE = re.compile(
    r"(?:^|\b)\d+(?:\.\d+)?\s*(?:v|volt|volts|mv|a|amp|amps|ampere|amperes|ma|µa|μa|ohm|ohms|ω|w|watt|watts|coulomb|coulombs)\b",
    re.IGNORECASE,
)
SIGNAL_UNIT_RE = re.compile(
    r"(?:^|\b)\d+(?:\.\d+)?\s*(?:hz|khz|mhz|ghz)\b",
    re.IGNORECASE,
)
CODE_LINE_RE = re.compile(
    r"(?:what happens (?:on|at)|explain|show|check|read)?\s*(?:line|लाइन)\s*(?:number\s*)?(\d+)\b"
)
CODE_LANG_RE = re.compile(
    r"\b(python|javascript|typescript|java|c\+\+|cpp|c#|rust|go)\b"
)
CODE_REQUEST_RE = re.compile(
    r"\b(?:code|program|implementation|implement|snippet|script|write a function|write a program)\b"
    r"|code\s+(?:dijiye|do|de|batao|दिखाओ|दीजिए|द्या|सांगा)"
)
NEW_PROBLEM_RE = re.compile(
    r"\b(?:new|another|second|third|different|next|fresh)\s+(?:problem|example|question|circuit|array|case|equation)\b"
    r"|नया\s+(?:सवाल|उदाहरण|सर्किट)|दूसरा\s+(?:सवाल|उदाहरण|सर्किट)|नवीन\s+(?:प्रश्न|उदाहरण|सर्किट)|दुसरे\s+(?:उदाहरण|सर्किट)"
)
NEW_TOPIC_INTRO_RE = re.compile(
    r"^(?:now\s+(?:explain|teach|tell|show|do|solve|let'?s)|अच्छा\s+अब|अब\s+|आता\s+|next\s+topic)\b"
)
RETURN_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:return|go\s+back|back)\s+to\s+(?:the\s+)?(.+)$"
)
SWITCH_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:switch(?:\s+back)?|move|change\s+topic|jump|open|select)\s+(?:to\s+)?(?:the\s+)?(.+)$"
)
HINDI_RETURN_RE = re.compile(
    r"^(.+?)\s+(?:पर\s+वापस\s+जाओ|पर\s+लौट\s+जाओ|वर\s+परत\s+जा|वर\s+जा|par\s+wapas\s+jao|var\s+parat\s+ja)$"
)
LANGUAGE_ONLY_RE = re.compile(
    r"^(?:(?:again|once\s+again|repeat|explain|say\s+it|answer|reply|speak|tell\s+me)\s+)?in\s+(hindi|marathi|english)\b$"
    r"|^(?:switch(?:\s+language)?\s+to|change\s+language\s+to|switch\s+back\s+to)\s+(hindi|marathi|english|auto)\b$"
    r"|^(hindi|marathi|english)\s+(?:please|mein|mein\s+bolo|mein\s+batao|mein\s+bataiye|mein\s+samjhao|madhe|madhe\s+sang|madhe\s+sanga|t)\b$"
    r"|^(?:mala\s+)?(marathi)(?:t|madhe|\s+madhe)?\s+(?:sang|sanga|song|explain\s+kar|samjav)$"
    r"|^(?:फिर\s+से\s+)?(हिंदी|मराठी|अंग्रेजी|इंग्रजी)(?:\s*(?:में|मध्ये|त))?\s*(?:बोलो|बताओ|बताइए|समझाओ|समजावून\s+सांगा|सांगा|सांग|explain\s+कर)?$"
    r"|^(?:मला\s+)?(मराठी)(?:मध्ये|त)?\s+(?:समजावून\s+सांग(?:ा)?|सांग(?:ा)?|explain\s+कर)$"
)
EMBEDDED_LANG_RE = re.compile(
    r"\bin\s+(hindi|marathi|english)\b"
    r"|\b(hindi|marathi|english)\s+(?:mein|madhe)\b"
    r"|(हिंदी|मराठी|इंग्रजी|अंग्रेजी)(?:मध्ये|त|\s+में)"
)
VAR_VALUE_RE = re.compile(
    r"\b(?P<name>voltage|current|resistance|power|v|i|r|p)\b\s*"
    r"(?:=|is|to|at|को|कर\s+दो|करा)?\s*"
    r"(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*"
    r"(?P<unit>volts?|v|mv|ohms?|ω|amps?|amperes?|a|ma|µa|μa|watts?|w|coulombs?|c|ओम|ओहम|वोल्ट|व्होल्ट|एम्पियर)?\b",
    re.IGNORECASE,
)
VAR_NAME_MAP = {
    "voltage": "V",
    "v": "V",
    "current": "I",
    "i": "I",
    "resistance": "R",
    "r": "R",
    "power": "P",
    "p": "P",
}
UNIT_CANONICAL = {
    "v": "volt",
    "volt": "volt",
    "volts": "volt",
    "वोल्ट": "volt",
    "व्होल्ट": "volt",
    "mv": "millivolt",
    "ohm": "ohm",
    "ohms": "ohm",
    "ω": "ohm",
    "ओम": "ohm",
    "ओहम": "ohm",
    "a": "ampere",
    "amp": "ampere",
    "amps": "ampere",
    "ampere": "ampere",
    "amperes": "ampere",
    "एम्पियर": "ampere",
    "ma": "milliampere",
    "µa": "microampere",
    "μa": "microampere",
    "w": "watt",
    "watt": "watt",
    "watts": "watt",
    "c": "coulomb",
    "coulomb": "coulomb",
    "coulombs": "coulomb",
}


_TOKEN_RE = re.compile(r"[^\s.,?!;:/()\[\]{}\"']+")
_GRAPH_THEORY_HINT_RE = re.compile(
    r"\b(?:node|nodes|root|roots|weight|weights|path|paths|cycle|cycles|tree|trees|directed|undirected|connected)\b"
    r"|graph\s+(?:में|मे|मध्ये)|\bin\s+(?:a\s+)?graph\b"
)
_GRAPH_PLOT_HINT_RE = re.compile(r"\b(?:function|curve|plot|axis|axes|slope|parabola|line|f\(x\))\b")
_CUE_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def _compile_cue_regex(cue: str) -> re.Pattern[str]:
    cached = _CUE_REGEX_CACHE.get(cue)
    if cached is None:
        if cue.isascii() and cue.replace("-", "").replace("'", "").replace(" ", "").isalnum():
            cached = re.compile(rf"(?<![a-z0-9_]){re.escape(cue)}(?![a-z0-9_])")
        else:
            cached = re.compile(re.escape(cue))
        _CUE_REGEX_CACHE[cue] = cached
    return cached


_DOMAIN_CUES_COMPILED: dict[str, tuple[tuple[re.Pattern[str], int], ...]] = {
    domain: tuple(
        (_compile_cue_regex(cue), 2 if (" " in cue or cue in CANONICAL_DOMAINS or cue == "ohm's law") else 1)
        for cue in cues
    )
    for domain, cues in DOMAIN_CUES.items()
}
_ALIAS_COMPILED: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (_compile_cue_regex(alias), canonical)
    for alias, canonical in DOMAIN_ALIASES.items()
    if alias not in {"graph", "graphs", "ग्राफ"}
)


def _normalize_for_match(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text).replace("−", "-")
    return " ".join(norm.split()).strip(" ,।!?;:")


def _contains_cue(folded: str, cue: str) -> bool:
    if cue.isascii() and cue.replace("-", "").replace("'", "").replace(" ", "").isalnum():
        return _compile_cue_regex(cue).search(folded) is not None
    return cue in folded


def _score_domains(folded: str) -> dict[str, int]:
    scores: dict[str, int] = {}
    for domain, compiled_cues in _DOMAIN_CUES_COMPILED.items():
        count = 0
        for pattern, weight in compiled_cues:
            if pattern.search(folded) is not None:
                count += weight
        if count:
            scores[domain] = count

    if ELECTRICAL_UNIT_RE.search(folded):
        scores["circuits"] = scores.get("circuits", 0) + 2
    if SIGNAL_UNIT_RE.search(folded):
        scores["signals"] = scores.get("signals", 0) + 2

    # Handle "current" and "resistance" carefully.
    if _contains_cue(folded, "current") or "करंट" in folded:
        if not TEMPORAL_CURRENT_RE.search(folded):
            scores["circuits"] = scores.get("circuits", 0) + 1
    if _contains_cue(folded, "resistance") or "रेझिस्टन्स" in folded or "रेजिस्टेंस" in folded or "प्रतिरोध" in folded:
        if not NON_ELECTRICAL_RESISTANCE_RE.search(folded):
            scores["circuits"] = scores.get("circuits", 0) + 1

    # Explicit domain aliases (e.g. "electronics", "statistics", "calculus")
    for pattern, canonical in _ALIAS_COMPILED:
        if pattern.search(folded) is not None:
            scores[canonical] = scores.get(canonical, 0) + 2

    # Disambiguate "graph" when paired with graph-theory or function-plot context.
    if _contains_cue(folded, "graph") or _contains_cue(folded, "graphs") or "ग्राफ" in folded:
        if _GRAPH_THEORY_HINT_RE.search(folded):
            scores["graph"] = scores.get("graph", 0) + 3
        elif _GRAPH_PLOT_HINT_RE.search(folded):
            scores["calculus"] = scores.get("calculus", 0) + 3

    return scores


def _detect_ambiguous_terms(folded: str) -> list[str]:
    found: list[str] = []
    for tok in _TOKEN_RE.findall(folded):
        term = AMBIGUOUS_ALIASES.get(tok)
        if term and term not in found:
            found.append(term)
    return found


def _extract_language(folded: str) -> str | None:
    match = EMBEDDED_LANG_RE.search(folded)
    if not match:
        return None
    name = next((group for group in match.groups() if group is not None), None)
    return LANGUAGE_CODES.get(name) if name else None


def _extract_variables(folded: str) -> dict[str, dict[str, Any]]:
    updates: dict[str, dict[str, Any]] = {}
    for match in VAR_VALUE_RE.finditer(folded):
        raw_name = match.group("name").casefold()
        symbol = VAR_NAME_MAP.get(raw_name)
        if not symbol:
            continue
        val = float(match.group("value"))
        raw_unit = (match.group("unit") or "").casefold()
        unit = UNIT_CANONICAL.get(raw_unit, "")
        updates[symbol] = {"value": int(val) if val.is_integer() else val, "unit": unit}
    return updates


def _threads_by_recency(memory: Any) -> list[dict[str, Any]]:
    if memory is None:
        return []
    if hasattr(memory, "threads_by_recency"):
        return memory.threads_by_recency()
    snapshot = memory.public_snapshot()
    rows = []
    for item in reversed(snapshot.get("threads", [])):
        thread = memory.get(item["id"])
        if thread is not None:
            rows.append(thread)
    return rows


def _thread_match_score(
    target_folded: str,
    thread: dict[str, Any],
    *,
    is_active: bool,
    target_scores: dict[str, int] | None = None,
) -> int:
    score = 0
    label = (thread.get("label") or "").casefold()
    domain = (thread.get("domain") or "").casefold()
    last_q = (thread.get("last_question") or "").casefold()
    code_lang = (thread.get("code_language") or "").casefold()
    has_code = thread.get("current_code") is not None

    if label and label in target_folded:
        score += 10
    target_tokens = {
        tok for tok in _TOKEN_RE.findall(target_folded)
        if len(tok) > 2 and tok not in {"the", "program", "topic", "question", "problem", "code"}
    }
    label_tokens = set(_TOKEN_RE.findall(label))
    last_q_tokens = set(_TOKEN_RE.findall(last_q))
    score += 4 * len(target_tokens & label_tokens)
    score += 2 * len(target_tokens & last_q_tokens)

    if code_lang and code_lang in target_folded and has_code:
        score += 8
    if ("code" in target_folded or "program" in target_folded or "प्रोग्राम" in target_folded) and has_code:
        score += 4

    if target_scores is None:
        target_scores = _score_domains(target_folded)
    if domain and domain in target_scores:
        score += 3 + target_scores[domain]
    for pattern, canonical in _ALIAS_COMPILED:
        if canonical == domain and pattern.search(target_folded) is not None:
            score += 4

    if score > 0 and not is_active:
        score += 1
    return score


def _find_matching_thread(
    target_folded: str,
    threads: list[dict[str, Any]],
    active_id: str | None,
    *,
    prefer_inactive: bool = True,
    require_lexical_overlap: bool = False,
    target_scores: dict[str, int] | None = None,
) -> dict[str, Any] | None:
    if target_scores is None:
        target_scores = _score_domains(target_folded)
    best_thread = None
    best_score = 0
    min_score = 6 if require_lexical_overlap else 3
    for thread in threads:
        is_active = thread["id"] == active_id
        if prefer_inactive and is_active:
            continue
        score = _thread_match_score(target_folded, thread, is_active=is_active, target_scores=target_scores)
        if score > best_score:
            best_score = score
            best_thread = thread
    if best_thread is None and prefer_inactive:
        for thread in threads:
            if thread["id"] == active_id:
                score = _thread_match_score(target_folded, thread, is_active=True, target_scores=target_scores)
                if score >= max(4, min_score):
                    return thread
    return best_thread if best_score >= min_score else None


def _match_clarification_choice(direct: str, choices: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not choices:
        return None
    ordinals = {
        "1": 0, "first": 0, "one": 0, "पहला": 0, "पहिले": 0,
        "2": 1, "second": 1, "two": 1, "दूसरा": 1, "दुसरे": 1,
        "3": 2, "third": 2, "three": 2, "तीसरा": 2, "तिसरे": 2,
    }
    if direct in ordinals:
        idx = ordinals[direct]
        return choices[idx] if idx < len(choices) else None

    for choice in choices:
        dom = (choice.get("domain") or "").casefold()
        sense = (choice.get("sense") or "").casefold().replace("_", " ")
        label = (choice.get("label") or "").casefold()
        if dom and _contains_cue(direct, dom):
            return choice
        if sense and sense in direct:
            return choice
        if label and any(_contains_cue(direct, w) for w in re.findall(r"[a-z]{4,}", label)):
            return choice
    for alias, canonical in DOMAIN_ALIASES.items():
        if _contains_cue(direct, alias):
            for choice in choices:
                if (choice.get("domain") or "").casefold() == canonical:
                    return choice
    return None


def _decision(
    *,
    action: str = "continue",
    thread_id: str | None = None,
    domain: str | None = None,
    explicit_domain: str | None = None,
    query: str = "",
    confidence: float = 0.0,
    choices: list[dict[str, Any]] | None = None,
    **extras: Any,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "action": action,
        "thread_id": thread_id,
        "domain": domain,
        "explicit_domain": explicit_domain,
        "query": query,
        "confidence": round(float(confidence), 3),
        "choices": [dict(item) for item in (choices or [])],
    }
    for key, value in extras.items():
        if value is not None:
            result[key] = value
    return result


def resolve_context(
    text: str,
    memory: Any,
    *,
    language: str,
    mode: str = "tutor",
) -> dict[str, Any]:
    """Resolve turn routing, language switches, topic switches, and STEM disambiguation without mutating memory."""
    if not isinstance(text, str):
        return _decision(action="clarify", query="", confidence=0.0, reason="empty")

    preserved = unicodedata.normalize("NFKC", text).strip()[:1024]
    cleaned = _normalize_for_match(text)
    if not cleaned:
        return _decision(action="clarify", query="", confidence=0.0, reason="empty")

    folded = cleaned.casefold()
    direct = folded.rstrip(".")

    active = memory.active() if memory is not None else None
    active_id = active["id"] if active else None
    active_domain = active["domain"] if active else None
    threads = _threads_by_recency(memory)

    # 1. Reset
    if direct in RESET_PHRASES:
        return _decision(action="reset", query="", confidence=1.0, reason="reset")

    # 2. Acknowledgements (never overwrite last_question or switch topics)
    if direct in ACK_WORDS:
        return _decision(
            action="acknowledge",
            thread_id=active_id,
            domain=active_domain,
            query="",
            confidence=0.98,
            reason="acknowledgement",
        )
    words = direct.split()
    if len(words) == 2 and all(w in ACK_WORDS for w in words):
        return _decision(
            action="acknowledge",
            thread_id=active_id,
            domain=active_domain,
            query="",
            confidence=0.96,
            reason="acknowledgement",
        )

    # 3. Language-only switch (never treat as a subject switch or overwrite last_question)
    lang_match = LANGUAGE_ONLY_RE.fullmatch(direct)
    if lang_match:
        name = next((g for g in lang_match.groups() if g is not None), None)
        target_lang = LANGUAGE_CODES.get(name, language)
        one_turn = "again" in direct or "फिर से" in direct or "समजावून" in direct
        preserved_q = (active.get("last_question") or "") if active else ""
        return _decision(
            action="language",
            thread_id=active_id,
            domain=active_domain,
            query=preserved_q,
            confidence=0.98,
            target_language=target_lang,
            one_turn_language=one_turn,
            reason="language_switch",
        )

    # 4. Incomplete fragments
    if direct in INCOMPLETE_FRAGMENTS:
        return _decision(
            action="clarify",
            thread_id=active_id,
            domain=active_domain,
            query=preserved,
            confidence=0.4,
            reason="incomplete",
        )

    # 5. Pending clarification resolution
    if active and active.get("pending_clarification"):
        pending = active["pending_clarification"]
        choices = pending.get("choices") or []
        chosen = _match_clarification_choice(direct, choices)
        if chosen is not None:
            chosen_domain = chosen.get("domain")
            orig_query = pending.get("query") or preserved
            if active_domain is None:
                return _decision(
                    action="continue",
                    thread_id=active_id,
                    domain=chosen_domain,
                    explicit_domain=chosen_domain,
                    query=orig_query,
                    confidence=0.95,
                    reason="clarification_resolved",
                )
            existing = next((t for t in threads if t.get("domain") == chosen_domain), None)
            if existing:
                return _decision(
                    action="switch",
                    thread_id=existing["id"],
                    domain=chosen_domain,
                    explicit_domain=chosen_domain,
                    query=orig_query,
                    confidence=0.95,
                    reason="clarification_resolved",
                )
            return _decision(
                action="new",
                thread_id=None,
                domain=chosen_domain,
                explicit_domain=chosen_domain,
                query=orig_query,
                confidence=0.95,
                reason="clarification_resolved",
            )

    # 6. Unnamed return to previous context
    if direct in UNNAMED_RETURN_PHRASES:
        prev = memory.previous() if hasattr(memory, "previous") else next(
            (t for t in threads if t["id"] != active_id), None
        )
        if prev is not None:
            return _decision(
                action="return",
                thread_id=prev["id"],
                domain=prev["domain"],
                query=preserved,
                confidence=0.95,
                reason="return_previous",
            )
        return _decision(
            action="clarify",
            thread_id=active_id,
            domain=active_domain,
            query=preserved,
            confidence=0.4,
            reason="no_previous_thread",
        )

    embedded_lang = _extract_language(folded)
    line_match = CODE_LINE_RE.search(folded)
    code_line = int(line_match.group(1)) if line_match else None
    code_lang_match = CODE_LANG_RE.search(folded)
    code_lang = code_lang_match.group(1).casefold() if code_lang_match else None
    if code_lang == "cpp":
        code_lang = "c++"
    is_code_req = bool(CODE_REQUEST_RE.search(folded) or code_line is not None)
    var_updates = _extract_variables(folded)

    # 7. Named return or explicit switch phrase
    is_return_cue = False
    is_switch_cue = False
    target_phrase = ""
    if m := RETURN_PREFIX_RE.match(direct):
        is_return_cue = True
        target_phrase = m.group(1)
    elif m := HINDI_RETURN_RE.match(direct):
        is_return_cue = True
        target_phrase = m.group(1)
    elif m := SWITCH_PREFIX_RE.match(direct):
        is_switch_cue = True
        target_phrase = m.group(1)

    if is_return_cue or is_switch_cue:
        # Strip trailing follow-up clauses like ", explain line 4 in Hindi"
        head = re.split(r"[,;]|(?:\band\b|\bexplain\b)", target_phrase, maxsplit=1)[0].strip()
        match_thread = _find_matching_thread(head or target_phrase, threads, active_id, prefer_inactive=True)
        if match_thread is not None:
            action = "continue" if match_thread["id"] == active_id else ("return" if is_return_cue else "switch")
            return _decision(
                action=action,
                thread_id=match_thread["id"],
                domain=match_thread["domain"],
                explicit_domain=match_thread["domain"],
                query=preserved,
                confidence=0.95,
                target_language=embedded_lang,
                code_line=code_line,
                code_language=code_lang,
                variables_update=var_updates or None,
                reason="named_return" if is_return_cue else "explicit_switch",
            )

    # 8. Domain scoring & STEM disambiguation
    domain_scores = _score_domains(folded)
    ranked_domains = sorted(domain_scores.items(), key=lambda kv: (-kv[1], kv[0]))
    explicit_domain = None
    if ranked_domains:
        top_dom, top_score = ranked_domains[0]
        second_score = ranked_domains[1][1] if len(ranked_domains) > 1 else 0
        if top_score > second_score:
            explicit_domain = top_dom

    ambiguous_terms = _detect_ambiguous_terms(folded)

    # In viva/teach_back mode, non-switching answers continue on active thread.
    if mode in {"viva", "teach_back"} and active is not None and explicit_domain is None and not (is_return_cue or is_switch_cue):
        return _decision(
            action="continue",
            thread_id=active_id,
            domain=active_domain,
            query=preserved,
            confidence=0.9,
            target_language=embedded_lang,
            variables_update=var_updates or None,
            reason="learning_mode_continue",
        )

    # Disambiguate ambiguous STEM terms when no unambiguous explicit domain won.
    if ambiguous_terms and explicit_domain is None:
        term = ambiguous_terms[0]
        spec = AMBIGUOUS_TERMS[term]
        candidates = spec["candidates"]

        # Check if multiple candidate domains scored equally in the utterance itself.
        if active_domain in candidates:
            return _decision(
                action="continue",
                thread_id=active_id,
                domain=active_domain,
                query=preserved,
                confidence=0.85,
                target_language=embedded_lang,
                reason="context_disambiguated",
            )
        # Check established concepts on active thread if domain wasn't set.
        if active:
            active_concepts = " ".join(active.get("concepts") or ()).casefold()
            for cand in candidates:
                if cand in active_concepts:
                    return _decision(
                        action="continue",
                        thread_id=active_id,
                        domain=cand,
                        query=preserved,
                        confidence=0.82,
                        target_language=embedded_lang,
                        reason="concept_disambiguated",
                    )
        return _decision(
            action="clarify",
            thread_id=active_id if (active and active_domain is None) else None,
            domain=None,
            explicit_domain=None,
            query=preserved,
            confidence=0.35,
            choices=spec["choices"],
            clarify_term=term,
            reason="ambiguous_term",
        )

    # 9. Code follow-up / numerical correction / general follow-up on active thread
    if explicit_domain is None:
        if is_code_req or direct in FOLLOWUP_CUES or var_updates:
            if active is not None:
                return _decision(
                    action="continue",
                    thread_id=active_id,
                    domain=active_domain,
                    query=preserved,
                    confidence=0.9,
                    target_language=embedded_lang,
                    code_line=code_line,
                    code_language=code_lang,
                    variables_update=var_updates or None,
                    reason="code_followup" if is_code_req else ("numerical_correction" if var_updates else "followup"),
                )
            if code_line is not None or direct in FOLLOWUP_CUES:
                return _decision(
                    action="clarify",
                    thread_id=None,
                    domain=None,
                    query=preserved,
                    confidence=0.4,
                    reason="missing_active_context",
                )

    # 10. Explicit domain present: decide new vs continue vs switch
    if explicit_domain is not None:
        is_new_problem = bool(NEW_PROBLEM_RE.search(folded))
        is_new_intro = bool(NEW_TOPIC_INTRO_RE.search(folded))

        # Check if this matches an existing non-active thread when switching topics.
        if active_domain != explicit_domain:
            matching_other = _find_matching_thread(
                folded, threads, active_id, prefer_inactive=True, require_lexical_overlap=True, target_scores=domain_scores
            )
            if matching_other is not None and not is_new_problem and not is_new_intro:
                return _decision(
                    action="switch",
                    thread_id=matching_other["id"],
                    domain=matching_other["domain"],
                    explicit_domain=explicit_domain,
                    query=preserved,
                    confidence=0.9,
                    target_language=embedded_lang,
                    code_line=code_line,
                    code_language=code_lang,
                    variables_update=var_updates or None,
                    reason="topic_switch",
                )
            return _decision(
                action="new",
                thread_id=None,
                domain=explicit_domain,
                explicit_domain=explicit_domain,
                query=preserved,
                confidence=0.92,
                target_language=embedded_lang,
                code_line=code_line,
                code_language=code_lang,
                variables_update=var_updates or None,
                reason="new_subject",
            )

        # Same domain as active thread: distinguish new problem vs continuation.
        if is_new_problem:
            return _decision(
                action="new",
                thread_id=None,
                domain=explicit_domain,
                explicit_domain=explicit_domain,
                query=preserved,
                confidence=0.92,
                target_language=embedded_lang,
                variables_update=var_updates or None,
                reason="new_problem_same_domain",
            )

        if is_new_intro and not var_updates and not is_code_req:
            # e.g. "Now explain Kirchhoff's law" when active is "Ohm's law"
            existing_match = _find_matching_thread(
                folded, threads, active_id, prefer_inactive=True, require_lexical_overlap=True, target_scores=domain_scores
            )
            if existing_match is not None:
                return _decision(
                    action="switch",
                    thread_id=existing_match["id"],
                    domain=existing_match["domain"],
                    explicit_domain=explicit_domain,
                    query=preserved,
                    confidence=0.88,
                    target_language=embedded_lang,
                    reason="topic_switch",
                )
            active_score = _thread_match_score(folded, active, is_active=True, target_scores=domain_scores) if active else 0
            if active_score < 6:
                return _decision(
                    action="new",
                    thread_id=None,
                    domain=explicit_domain,
                    explicit_domain=explicit_domain,
                    query=preserved,
                    confidence=0.86,
                    target_language=embedded_lang,
                    reason="new_problem_same_domain",
                )

        if active is not None:
            return _decision(
                action="continue",
                thread_id=active_id,
                domain=explicit_domain,
                explicit_domain=explicit_domain,
                query=preserved,
                confidence=0.9,
                target_language=embedded_lang,
                code_line=code_line,
                code_language=code_lang,
                variables_update=var_updates or None,
                reason="continue_domain",
            )
        return _decision(
            action="new",
            thread_id=None,
            domain=explicit_domain,
            explicit_domain=explicit_domain,
            query=preserved,
            confidence=0.92,
            target_language=embedded_lang,
            code_line=code_line,
            code_language=code_lang,
            variables_update=var_updates or None,
            reason="new_subject",
        )

    # 11. General utterance with no explicit domain and no ambiguity
    if active is not None:
        if NEW_PROBLEM_RE.search(folded) or NEW_TOPIC_INTRO_RE.search(folded):
            return _decision(
                action="new",
                thread_id=None,
                domain=None,
                explicit_domain=None,
                query=preserved,
                confidence=0.75,
                target_language=embedded_lang,
                code_language=code_lang,
                reason="new_subject",
            )
        return _decision(
            action="continue",
            thread_id=active_id,
            domain=active_domain,
            query=preserved,
            confidence=0.75,
            target_language=embedded_lang,
            code_line=code_line,
            code_language=code_lang,
            variables_update=var_updates or None,
            reason="continue_active",
        )

    return _decision(
        action="new",
        thread_id=None,
        domain=None,
        explicit_domain=None,
        query=preserved,
        confidence=0.7,
        target_language=embedded_lang,
        code_language=code_lang,
        reason="new_cold",
    )

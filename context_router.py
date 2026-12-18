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
    "इलेक्ट्रॉनिक्स": "circuits",
    "विद्युत": "circuits",
    "graph": "graph",
    "graphs": "graph",
    "graph theory": "graph",
    "ग्राफ": "graph",
    "calculus": "calculus",
    "differentiation": "calculus",
    "integration": "calculus",
    "अवकलन": "calculus",
    "समाकलन": "calculus",
    "कैलकुलस": "calculus",
    "signal": "signals",
    "signals": "signals",
    "dsp": "signals",
    "सिग्नल": "signals",
    "सिग्नल्स": "signals",
    "complexity": "complexity",
    "data structures": "complexity",
    "binary search": "complexity",
    "sliding window": "complexity",
    "बाइनरी सर्च": "complexity",
    "बायनरी सर्च": "complexity",
    "समय जटिलता": "complexity",
    "काल जटिलता": "complexity",
    "algebra": "algebra",
    "linear algebra": "algebra",
    "अलजेब्रा": "algebra",
    "लीनियर अलजेब्रा": "algebra",
    "बीजगणित": "algebra",
    "probability": "probability",
    "statistics": "probability",
    "stats": "probability",
    "संभाव्यता": "probability",
    "प्रायिकता": "probability",
    "ml": "ml",
    "machine learning": "ml",
    "deep learning": "ml",
    "मशीन लर्निंग": "ml",
}

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Canonical ASCII equivalents for Devanagari STEM transliterations used in thread matching.
DEVANAGARI_TRANSLITERATIONS: tuple[tuple[str, str], ...] = (
    ("बाइनरी सर्च", "binary search"),
    ("बायनरी सर्च", "binary search"),
    ("स्लाइडिंग विंडो", "sliding window"),
    ("समय जटिलता", "time complexity"),
    ("काल जटिलता", "time complexity"),
    ("ब्रेड्थ फर्स्ट सर्च", "breadth-first search"),
    ("डेप्थ फर्स्ट सर्च", "depth-first search"),
    ("टोपोलॉजिकल सॉर्ट", "topological sort"),
    ("स्पैनिंग ट्री", "spanning tree"),
    ("डायक्स्ट्रा", "dijkstra"),
    ("बीएफएस", "bfs"),
    ("डीएफएस", "dfs"),
    ("एल्गोरिदम", "algorithm"),
    ("अल्गोरिदम", "algorithm"),
    ("पायथन", "python"),
    ("पाइथन", "python"),
    ("सी++", "c++"),
    ("किरचॉफ", "kirchhoff"),
    ("किर्चॉफ", "kirchhoff"),
    ("ओम का नियम", "ohms law"),
    ("ओम के नियम", "ohms law"),
    ("ओमचा नियम", "ohms law"),
    ("सर्किट", "circuit"),
    ("परिपथ", "circuit"),
    ("ओम", "ohm"),
    ("ओहम", "ohm"),
    ("वोल्टेज", "voltage"),
    ("व्होल्टेज", "voltage"),
    ("रेजिस्टेंस", "resistance"),
    ("रेझिस्टन्स", "resistance"),
    ("प्रतिरोधकता", "resistivity"),
    ("प्रतिरोध", "resistance"),
    ("विद्युत धारा", "electric current"),
    ("विद्युत प्रवाह", "electric current"),
    ("करंट", "current"),
    ("पॉवर", "power"),
    ("पावर", "power"),
    ("लीनियर अलजेब्रा", "linear algebra"),
    ("अलजेब्रा", "algebra"),
    ("मैट्रिक्स रैंक", "matrix rank"),
    ("मैट्रिक्स", "matrix"),
    ("मॅट्रिक्स", "matrix"),
    ("डिटरमिनेंट", "determinant"),
    ("आइगेनवैल्यू", "eigenvalue"),
    ("डेरिव्हेटिव्ह", "derivative"),
    ("डेरिवेटिव", "derivative"),
    ("इंटिग्रेशन", "integration"),
    ("इंटीग्रेशन", "integration"),
    ("ग्रेडियंट डिसेंट", "gradient descent"),
    ("न्यूरल नेटवर्क", "neural network"),
    ("कन्वॉल्यूशन", "convolution"),
    ("लाप्लास", "laplace"),
    ("हर्ट्ज़", "hertz"),
    ("संभाव्यता", "probability"),
    ("प्रायिकता", "probability"),
    ("ग्राफ", "graph"),
    ("नोड", "node"),
)

SPOKEN_LANGUAGE_TOKENS = {
    "hindi": "hi-IN",
    "hindit": "hi-IN",
    "हिंदी": "hi-IN",
    "हिन्दी": "hi-IN",
    "हिंदीत": "hi-IN",
    "हिंदीमध्ये": "hi-IN",
    "marathi": "mr-IN",
    "marathit": "mr-IN",
    "मराठी": "mr-IN",
    "मराठीत": "mr-IN",
    "मराठीमध्ये": "mr-IN",
    "english": "en-IN",
    "englisht": "en-IN",
    "अंग्रेजी": "en-IN",
    "अंग्रेज़ी": "en-IN",
    "इंग्रजी": "en-IN",
    "इंग्रजीत": "en-IN",
    "इंग्रजीमध्ये": "en-IN",
    "auto": "auto",
}

LANGUAGE_CODES = SPOKEN_LANGUAGE_TOKENS

LANGUAGE_FILLER_TOKENS = frozenset({
    "please", "can", "you", "could", "would", "ok", "okay", "that", "this", "it",
    "same", "answer", "uttar", "question", "again", "once", "more", "dubara", "dobara",
    "phir", "phirse", "se", "punha", "parat", "ek", "bar", "baar", "ekda",
    "aur", "ajun", "ankhi", "aanikhi", "आणखी", "अजून", "और", "फिरसे",
    "explain", "say", "speak", "reply", "tell", "repeat", "translate", "switch", "change",
    "back", "to", "in", "into", "language", "mein", "me", "madhe", "madhye", "t",
    "mala", "mujhe", "aap", "tumhi", "bolo", "batao", "bataiye", "samjhao",
    "samjav", "samjavun", "sang", "sanga", "song", "kar", "kara", "karo",
    "do", "de", "dya", "dijiye", "दो", "दे", "द्या", "दीजिए",
    "एक", "बार", "एकदा", "फिर", "से", "दोबारा", "पुन्हा", "परत",
    "मला", "मुझे", "आप", "तुम्ही", "में", "मध्ये", "त",
    "बोलो", "बताओ", "बताइए", "समझाओ", "समजावून", "समजाव", "सांग", "सांगा",
    "कर", "करा", "करो", "ते", "हे", "हा", "यह", "वह", "उत्तर", "जवाब", "कृपया",
})

ONE_TURN_LANGUAGE_CUES = frozenset({
    "again", "once", "repeat", "translate", "dubara", "dobara", "phir", "phirse", "punha", "parat",
    "explain", "samjhao", "samjav", "samjavun", "batao", "bataiye", "sang", "sanga",
    "फिर", "फिरसे", "दोहराओ", "दोबारा", "पुन्हा", "परत", "समझाओ", "समजावून", "समजाव",
    "सांग", "सांगा", "बताओ", "बताइए",
})

PERSISTENT_LANGUAGE_CUES = frozenset({
    "switch", "change", "auto", "language",
})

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

CORE_ACK_TOKENS = frozenset({
    "ok", "okay", "k", "kk", "yes", "yeah", "yep", "yup", "sure", "right",
    "fine", "cool", "nice", "great", "thanks", "thx", "understood", "alright",
    "perfect", "hmm", "hm", "hmmm", "theek", "thik", "haan", "han", "ji",
    "achha", "accha", "acha", "samajh", "bilkul", "sahi", "mast", "badhiya",
    "shukriya", "dhanyawad", "धन्यवाद", "ठीक", "हाँ", "हां", "जी", "अच्छा",
    "बिल्कुल", "सही", "मस्त", "बढ़िया", "परफेक्ट", "हूँ", "हम", "हं", "समझ",
    "हो", "होय", "ho", "hoy", "बरं", "बरे", "छान", "खूप", "खुप", "वाह", "वा",
    "समजलं", "समजले", "कळलं", "कळले", "कळाले", "आभार", "chan", "chhan", "bara",
    "barobar", "बरोबर", "samajla", "samajle", "kalala", "kalale",
})

AUX_ACK_TOKENS = frozenset({
    "got", "it", "thank", "you", "all", "very", "much", "that", "makes", "sense",
    "uh", "huh", "bhai", "yaar", "sir", "madam", "mala", "mujhe", "bahut", "khup", "khub",
    "hai", "aaya", "aa", "gaya", "gayi", "ahe", "है", "आया", "आ", "गया", "गई", "आहे",
    "मला", "मुझे", "बहुत",
})

ACK_TOKENS = CORE_ACK_TOKENS | AUX_ACK_TOKENS

INCOMPLETE_FRAGMENTS = frozenset({
    "and",
    "ani",
    "aur",
    "lekin",
    "mag",
    "आणि",
    "और",
    "tell",
    "tell me",
    "till",
    "um",
    "uh",
    "tell me about",
    "what is",
    "what about",
    "explain",
    "explain about",
    "explain me",
    "click",
    "double it",
    "half it",
    "halve it",
    "triple it",
})

PREVIOUS_CUE_TOKENS = frozenset({
    "previous", "earlier", "prior", "former", "last",
    "pehle", "pehla", "pichla", "pichle", "pichhla", "pichhle", "piche",
    "magcha", "magchya", "adhicha", "adhichya", "adhiche", "magil",
    "purvicha", "purviche", "purvichya",
    "पहले", "पहला", "पिछला", "पिछले", "पीछे",
    "मागचा", "मागच्या", "आधीचा", "आधीच्या", "आधीचे", "मागील",
    "पूर्वीचा", "पूर्वीचे", "पूर्वीच्या",
})

RETURN_TOPIC_NOUNS = frozenset({
    "topic", "question", "problem", "example", "subject", "lesson", "discussion",
    "thread", "context", "wala", "wali", "wale", "one",
    "sawal", "sawaal", "vishay", "prashna", "prashnavar", "vishayavar", "udaharana", "udaharan",
    "टॉपिक", "विषय", "विषयावर", "विषयाकडे", "सवाल", "प्रश्न", "प्रश्नावर", "प्रश्नाकडे",
    "उदाहरण", "वाला", "वाली", "वाले",
})

RETURN_ACTION_VERBS = frozenset({
    "back", "return", "reopen", "resume", "open", "explain", "repeat",
    "take", "bring", "wapas", "parat", "kholo", "khol",
    "samjhao", "sang", "sanga", "ja", "jao", "jau", "jauya", "chalo", "chalte", "chalu", "batao",
    "वापस", "परत", "लौट", "खोलो", "खोल", "समझाओ",
    "सांग", "सांगा", "जा", "जाओ", "जाऊया", "चलो", "चला", "चलते", "चलू", "बोलो", "बताओ",
})

RETURN_FILLER_TOKENS = frozenset({
    "go", "come", "to", "the", "a", "an", "we", "me", "us", "had", "was", "were", "that", "which",
    "same", "let's", "lets", "pe", "par", "var", "ya", "hain", "hai", "he", "do", "de", "dya",
    "में", "पर", "वर", "पुन्हा", "punha", "फिर", "से", "one", "jo", "था", "थी", "थे",
    "होता", "होती", "होते", "चल", "रहा", "रही", "रहे", "वही", "त्यावर", "त्याच्यावर",
    "जो", "दो", "दे", "द्या", "या", "हैं", "आहे", "ना",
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
    "इसका उदाहरण दो",
    "इसका उत्तर दो",
    "याचे उदाहरण द्या",
    "tyacha example",
    "tyacha answer",
    "tyacha formula",
    "tyacha formula sang",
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

FOLLOWUP_PATTERNS = re.compile(
    r"\b(?:example|examples|numerical|formula)\b"
    r"|उदाहरण|सूत्र|फॉर्मूला"
    r"|\b(?:iska|iske|tyacha|tyache)\s+(?:answer|example|formula|uttar)\b"
    r"|(?:दूसरा|और\s+एक|अजून\s+एक|दुसरे)\s+(?:उदाहरण|example)"
)

# Strong, domain-specific keyword cues (ordered by specificity).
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
        "प्रतिरोधकता",
        "ओम",
        "ओहम",
        "एम्पियर",
        "किरचॉफ",
        "किर्चॉफ",
        "विद्युत धारा",
        "विद्युत प्रवाह",
        "विद्युत",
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
        "बीएफएस",
        "डीएफएस",
        "ब्रेड्थ फर्स्ट सर्च",
        "डेप्थ फर्स्ट सर्च",
        "टोपोलॉजिकल सॉर्ट",
        "स्पैनिंग ट्री",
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
        "इंटिग्रेशन",
        "इंटीग्रेशन",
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
        "बाइनरी सर्च",
        "बायनरी सर्च",
        "स्लाइडिंग विंडो",
        "एल्गोरिदम",
        "अल्गोरिदम",
        "बिग ओ",
        "अमॉर्टाइज्ड",
        "रिकरन्स",
        "काल जटिलता",
        "समय जटिलता",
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
        "matrix",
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
        "अलजेब्रा",
        "लीनियर अलजेब्रा",
        "मैट्रिक्स रैंक",
        "मैट्रिक्स",
        "डिटरमिनेंट",
        "आइगेनवैल्यू",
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
        "likelihood",
        "sampling bias",
        "estimator bias",
        "relative frequency",
        "frequency table",
        "histogram",
        "संभाव्यता",
        "प्रायिकता",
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

AMBIGUOUS_ALIASES = {
    "node": "node",
    "nodes": "node",
    "नोड": "node",
    "नोड्स": "node",
    "power": "power",
    "पॉवर": "power",
    "पावर": "power",
    "शक्ति": "power",
    "bias": "bias",
    "बायस": "bias",
    "gradient": "gradient",
    "ग्रेडियंट": "gradient",
    "ग्रेडिअंट": "gradient",
    "frequency": "frequency",
    "फ्रिक्वेन्सी": "frequency",
    "फ्रीक्वेंसी": "frequency",
    "आवृत्ति": "frequency",
    "sample": "sample",
    "samples": "sample",
    "सॅम्पल": "sample",
    "सैंपल": "sample",
    "सैम्पल": "sample",
    "weight": "weight",
    "weights": "weight",
    "वेट": "weight",
    "भार": "weight",
    "root": "root",
    "roots": "root",
    "रूट": "root",
    "रूट्स": "root",
    "मूल": "root",
    "field": "field",
    "fields": "field",
    "फील्ड": "field",
    "क्षेत्र": "field",
    "function": "function",
    "functions": "function",
    "फंक्शन": "function",
    "फ़ंक्शन": "function",
    "graph": "graph",
    "graphs": "graph",
    "ग्राफ": "graph",
}

ORDINAL_WORDS = {
    "first": 1, "1st": 1, "one": 1,
    "पहली": 1, "पहला": 1, "पहिला": 1, "पहिली": 1, "पहिले": 1, "एक": 1,
    "second": 2, "2nd": 2, "two": 2,
    "दूसरी": 2, "दूसरा": 2, "दुसरी": 2, "दुसरा": 2, "दुसरे": 2, "दो": 2, "दोन": 2,
    "third": 3, "3rd": 3, "three": 3,
    "तीसरी": 3, "तीसरा": 3, "तिसरी": 3, "तिसरा": 3, "तिसरे": 3, "तीन": 3,
    "fourth": 4, "4th": 4, "four": 4,
    "चौथी": 4, "चौथा": 4, "चौथे": 4, "चार": 4,
    "fifth": 5, "5th": 5, "five": 5,
    "पांचवीं": 5, "पाँचवीं": 5, "पांचवां": 5, "पाचवी": 5, "पाचवा": 5, "पांच": 5, "पाच": 5,
    "sixth": 6, "6th": 6, "six": 6,
    "छठी": 6, "छठवीं": 6, "सहावी": 6, "सहा": 6, "छह": 6,
    "seventh": 7, "7th": 7, "seven": 7,
    "सातवीं": 7, "सातवी": 7, "सात": 7,
    "eighth": 8, "8th": 8, "eight": 8,
    "आठवीं": 8, "आठवी": 8, "आठ": 8,
    "ninth": 9, "9th": 9, "nine": 9,
    "नौवीं": 9, "नववी": 9, "नौ": 9, "नऊ": 9,
    "tenth": 10, "10th": 10, "ten": 10,
    "दसवीं": 10, "दहावी": 10, "दस": 10, "दहा": 10,
}

ORDINAL_ALT = "|".join(sorted(ORDINAL_WORDS, key=len, reverse=True))
TEMPORAL_CURRENT_RE = re.compile(
    r"\bcurrent\s+(?:step|line|index|value|element|mid|low|high|array|state|code|position|version|topic|thread)\b"
)
NON_ELECTRICAL_RESISTANCE_RE = re.compile(
    r"\b(?:air|wind|fluid|water|thermal|antibiotic|drug|pest)\s+resistance\b"
)
RESISTANCE_DEVANAGARI_RE = re.compile(r"(?<![\u0900-\u097f])(?:प्रतिरोध|रोध|रेजिस्टेंस|रेझिस्टन्स)(?!कता)")
RESISTIVITY_RE = re.compile(r"\bresistivity\b|प्रतिरोधकता")
ELECTRICAL_UNIT_RE = re.compile(
    r"(?:^|(?<=[\s(=]))\d+(?:\.\d+)?\s*"
    r"(?:v|volt|volts|mv|a|amp|amps|ampere|amperes|ma|µa|μa|ohm|ohms|ω|w|watt|watts|coulomb|coulombs|ओम|ओहम|वोल्ट|व्होल्ट|एम्पियर)"
    r"(?=$|[\s,.)।!?])",
    re.IGNORECASE,
)
SIGNAL_UNIT_RE = re.compile(
    r"(?:^|\b)\d+(?:\.\d+)?\s*(?:hz|khz|mhz|ghz)\b",
    re.IGNORECASE,
)
CODE_LINE_DIGIT_RE = re.compile(
    r"(?:what happens (?:on|at)|explain|show|check|read)?\s*(?:line|लाइन|ओळ|ओळी)\s*(?:number\s*|क्रमांक\s*)?(\d+)\b"
)
CODE_LINE_ORDINAL_RE = re.compile(
    rf"(?:^|(?<=[\s,]))(?P<ord>{ORDINAL_ALT})\s+(?:line|लाइन|ओळ|ओळी)(?=$|[\s,.)।!?])"
    rf"|(?:^|(?<=[\s,]))(?:line|लाइन|ओळ)\s+(?:number\s*|क्रमांक\s*)?(?P<card>{ORDINAL_ALT})(?=$|[\s,.)।!?])"
)
CODE_LANG_RE = re.compile(
    r"(?<![a-z0-9_])(?P<lang>python|javascript|typescript|java|c\+\+|cpp|c#|rust|golang|पायथन|पाइथन|जावास्क्रिप्ट|जावा|सी\+\+)(?![a-z0-9_+#])"
    r"|\b(?:in|write|use|to|into|convert)\s+(?P<go>go)(?![a-z0-9_+#])"
    r"|(?<![a-z0-9_])(?P<c_pre>c)(?=\s+(?:code|program|implementation|snippet|language)\b)"
    r"|\bin\s+(?P<c_post>c)(?=(?:[.\s]*(?:$|\bplease|\bcode|\bprogram|त्याचा|त्याचे|में|मध्ये|कर|करा|दो|द्या)))"
)
CODE_REQUEST_RE = re.compile(
    r"\b(?:code|program|implementation|implement|snippet|script|write a function|write a program)\b"
    r"|code\s+(?:dijiye|do|de|batao|दिखाओ|दीजिए|द्या|दाखव|सांगा)|प्रोग्राम"
)
_NEW_MODIFIERS = (
    r"new|another|second|third|different|next|fresh|"
    r"नया|नये|नए|दूसरा|दूसरे|अगला|अलग|नवीन|नवा|नवे|दुसरा|दुसरे|वेगळा|वेगळी|वेगळे|पुढचा|"
    r"naya|naye|dusra|doosra|agla|alag|navin|nava|nave|dusre|vegla|vegli|vegle|pudhcha"
)
_NEW_NOUNS = (
    r"problem|example|question|circuit|array|case|equation|sum|"
    r"सवाल|उदाहरण|प्रश्न|सर्किट|प्रॉब्लेम|केस|समीकरण|"
    r"sawal|sawaal|prashna|udaharan|udaharana"
)
NEW_PROBLEM_RE = re.compile(
    rf"(?<![a-z0-9_])(?:{_NEW_MODIFIERS})(?:\s+[^\s]+){{0,2}}\s+(?:{_NEW_NOUNS})(?![a-z0-9_])"
)
NEW_TOPIC_INTRO_RE = re.compile(
    r"^(?:now\s+(?:explain|teach|tell|show|do|solve|let'?s)|अच्छा\s+अब|अब\s+|आता\s+|ata\s+|next\s+topic)\b"
)
RETURN_PREFIX_RE = re.compile(
    r"^(?:(?:ok|okay|haan|han|ho|अच्छा|तो|now|अब|आता)\s+)?(?:please\s+)?"
    r"(?:return|go\s+back|back|come\s+back|take\s+(?:me|us)\s+back|bring\s+(?:me|us)\s+back|let'?s\s+(?:go\s+back|return))"
    r"\s+to\s+(?:the\s+)?(.+)$"
)
SWITCH_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:switch(?:\s+back)?|move|change\s+topic|jump|open|select)\s+(?:to\s+)?(?:the\s+)?(.+)$"
)
HINDI_RETURN_RE = re.compile(
    r"^(?:(?:अब|आता|अच्छा|तो|चलो|ok|okay|haan|ho|कृपया|please)\s+)?"
    r"(.+?)\s+"
    r"(?:(?:वाले|वाला|वाली|के|की|का|chya|che|cha|च्या)\s+"
    r"(?:सवाल|प्रश्न|टॉपिक|विषय|उदाहरण|प्रश्नावर|विषयावर|टॉपिकवर|प्रश्नाकडे|विषयाकडे"
    r"|sawal|sawaal|prashna|prashnavar|topic|vishay|vishayavar|example)\s*)?"
    r"(?:(?:पर|पे|में|को|वर|कडे|pe|par|var)\s+)?"
    r"(?:वापस\s+(?:जाओ|जा|चलो|चलते\s+हैं|खोलो|खोल\s+दो|आओ)"
    r"|लौट\s+(?:जाओ|आओ|चलो)"
    r"|फिर\s+से\s+खोल(?:\s+दो|ो)?"
    r"|परत\s+(?:जाऊया|जा|चलू\s+या|चला|ये)"
    r"|पुन्हा\s+जा"
    r"|को\s+(?:फिर\s+से\s+)?खोल(?:\s+दो|ो)?"
    r"|(?<=पर\s)जाओ|(?<=वर\s)जा"
    r"|wapas\s+(?:jao|ja|chalo|chalte\s+hain|kholo|khol\s+do|aao)"
    r"|parat\s+(?:jao|ja|jauya|chalu\s+ya|chala|ye)"
    r"|(?<=pe\s)jao|(?<=par\s)jao|(?<=var\s)ja)(?:\s+(?:please|कृपया))?$"
)
EMBEDDED_LANG_RE = re.compile(
    r"\b(?:in|to|into)\s+(hindi|marathi|english)\b"
    r"|\b(hindi|marathi|english)\s+(?:mein|me|madhe|madhye)\b"
    r"|\b(marathit|hindit|englisht)\b"
    r"|(हिंदी|मराठी|इंग्रजी|अंग्रेजी|अंग्रेज़ी)(?:मध्ये|त|\s*(?:में|मध्ये))?"
)
VAR_VALUE_RE = re.compile(
    r"(?:^|(?<=[\s,=(]))(?P<name>voltage|current|resistance|power|v|i|r|p"
    r"|वोल्टेज|व्होल्टेज|विभव|करंट|विद्युत\s+धारा|विद्युत\s+प्रवाह|धारा"
    r"|रेजिस्टेंस|रेझिस्टन्स|प्रतिरोध(?!कता)|रोध|पॉवर|पावर)\s*"
    r"(?:(?:=|is|are|was|were|to|at|as|now|ab|ata|ko|ki|ka|la|var"
    r"|पर|को|की|का|ला|अब|अभी|आता|कर\s+दो|कर|करा|ठेवा|ठेव|बना\s+दो|set\s+to|equal\s+to)\s*){0,2}"
    r"(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*"
    r"(?P<unit>volts?|v|mv|ohms?|ω|amps?|amperes?|a|ma|µa|μa|watts?|w|coulombs?|c"
    r"|ओम|ओहम|वोल्ट|व्होल्ट|एम्पियर|अँपिअर|मिलीएम्पियर|वॉट|वट)?"
    r"(?=$|[\s,.)।!?])",
    re.IGNORECASE,
)
VALUE_FIRST_VAR_RE = re.compile(
    r"(?:^|(?<=[\s,=(]))(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*"
    r"(?P<unit>volts?|v|mv|ohms?|ω|amps?|amperes?|a|ma|µa|μa|watts?|w"
    r"|ओम|ओहम|वोल्ट|व्होल्ट|एम्पियर|अँपिअर|मिलीएम्पियर|वॉट|वट)?\s*"
    r"(?:(?:as|for|to|of|का|की|के|चा|ची|चे)\s+)?"
    r"(?P<name>voltage|current|resistance|power"
    r"|वोल्टेज|व्होल्टेज|विभव|करंट|विद्युत\s+धारा|विद्युत\s+प्रवाह|धारा"
    r"|रेजिस्टेंस|रेझिस्टन्स|प्रतिरोध(?!कता)|रोध|पॉवर|पावर)"
    r"(?=$|[\s,.)।!?])",
    re.IGNORECASE,
)
UNIT_FALLBACK_RE = re.compile(
    r"(?<![A-Za-z0-9_.+-])(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*"
    r"(?P<unit>volts?|mv|ohms?|ω|amps?|amperes?|ma|µa|μa|watts?"
    r"|ओम|ओहम|वोल्ट|व्होल्ट|एम्पियर|अँपिअर|मिलीएम्पियर|वॉट|वट)"
    r"(?=$|[\s,.)।!?])",
    re.IGNORECASE,
)
UPPER_UNIT_FALLBACK_RE = re.compile(
    r"(?<![A-Za-z0-9_.+-])(?P<value>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s+(?P<unit>V|W)(?=$|[\s,.)।!?])"
)
_BAYESIAN_PRIOR_CONTEXT_RE = re.compile(
    r"\b(?:bayes|bayesian|posterior|likelihood|probability|distribution|conjugate|belief|statistic|hypothesis|parameter)\b"
    r"|प्रायिकता|संभाव्यता"
)
_RESET_NEGATION_RE = re.compile(
    r"(?:\b(?:do\s+not|don't|dont|never|not|mat|no|without)\b|मत|नही|नहीं|नाही|नको)"
)
_RESET_COMPOUND_RE = re.compile(
    r"^(?:please\s+)?(?:(?:reset|clear|wipe|restart)\s+(?:the\s+|this\s+|my\s+)?(?:session|memory|chat|conversation|context|everything|all)"
    r"|clear\s+(?:everything|all|session|chat|memory)|start\s+over)"
    r"(?:\s+and\s+(?:start\s+over|restart|reset|clear|begin\s+again))?(?:\s+please)?$"
    r"|^(?:कृपया\s+)?(?:सत्र|सेशन|चैट|मेमोरी|सब\s+कुछ|सगळं|सर्व)\s+(?:रीसेट|साफ|क्लियर|clear|reset)"
    r"\s+(?:कर|करो|करा|करके\s+(?:फिर\s+से\s+)?शुरू\s+करो)$"
)
_HESITATION_PREFIX_RE = re.compile(
    r"^(?:hmm+|hm+|um+|uh+|ah+|well|so|ok|okay|acha|achha|accha|haan|han|ho|ठीक\s+है)(?:[,.\s]+)"
)
_TRAILING_ELLIPSIS_RE = re.compile(r"(?:\.\.\.|…)\s*$")
_INCOMPLETE_START_TOKENS = frozenset({
    "and", "ani", "aur", "lekin", "mag", "to", "then", "or",
    "आणि", "और", "पण", "मग", "तो", "तर", "tell", "explain", "what", "why", "how",
})
VAR_NAME_MAP = {
    "voltage": "V",
    "v": "V",
    "वोल्टेज": "V",
    "व्होल्टेज": "V",
    "विभव": "V",
    "current": "I",
    "i": "I",
    "करंट": "I",
    "धारा": "I",
    "विद्युत धारा": "I",
    "विद्युत प्रवाह": "I",
    "resistance": "R",
    "r": "R",
    "रेजिस्टेंस": "R",
    "रेझिस्टन्स": "R",
    "प्रतिरोध": "R",
    "रोध": "R",
    "power": "P",
    "p": "P",
    "पॉवर": "P",
    "पावर": "P",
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
    "अँपिअर": "ampere",
    "ma": "milliampere",
    "मिलीएम्पियर": "milliampere",
    "µa": "microampere",
    "μa": "microampere",
    "w": "watt",
    "watt": "watt",
    "watts": "watt",
    "वॉट": "watt",
    "वट": "watt",
    "c": "coulomb",
    "coulomb": "coulomb",
    "coulombs": "coulomb",
}
UNIT_TO_VAR = {
    "volt": "V",
    "millivolt": "V",
    "ohm": "R",
    "ampere": "I",
    "milliampere": "I",
    "microampere": "I",
    "watt": "P",
}

_TOKEN_RE = re.compile(r"[^\s.,?!;:/()\[\]{}\"']+")
_GRAPH_THEORY_HINT_RE = re.compile(
    r"\b(?:node|nodes|root|roots|weight|weights|path|paths|cycle|cycles|tree|trees|directed|undirected|connected)\b"
    r"|नोड|रूट|ट्री|शीर्ष|व्हर्टेक्स"
    r"|(?:graph|ग्राफ)\s*(?:में|मे|मध्ये)"
    r"|\bin\s+(?:a\s+)?graph\b"
)
_GRAPH_PLOT_HINT_RE = re.compile(r"\b(?:function|curve|plot|axis|axes|slope|parabola|line|f\(x\))\b")
_CUE_REGEX_CACHE: dict[str, re.Pattern[str]] = {}

_GENERIC_CLARIFY_WORDS = frozenset({
    "a", "an", "the", "and", "or", "of", "in", "on", "to", "for", "with",
    "node", "power", "bias", "gradient", "frequency", "sample", "weight",
    "root", "field", "function", "graph",
})


def _compile_cue_regex(cue: str) -> re.Pattern[str]:
    cached = _CUE_REGEX_CACHE.get(cue)
    if cached is None:
        if cue.isascii() and cue.replace("-", "").replace("'", "").replace(" ", "").isalnum():
            cached = re.compile(rf"(?<![a-z0-9_]){re.escape(cue)}(?![a-z0-9_])")
        else:
            cached = re.compile(re.escape(cue))
        _CUE_REGEX_CACHE[cue] = cached
    return cached


_HIGH_PRIORITY_CUES = frozenset({
    "binary search", "sliding window", "quicksort", "mergesort",
    "dijkstra", "bfs", "dfs", "breadth-first search", "depth-first search",
    "topological sort", "spanning tree", "eulerian", "fourier", "laplace",
    "ohm's law", "ohms law", "kirchhoff", "kcl", "kvl",
    "gradient descent", "neural network", "linear algebra", "matrix rank",
    "समय जटिलता", "काल जटिलता", "बाइनरी सर्च", "बायनरी सर्च",
    "डायक्स्ट्रा", "बीएफएस", "डीएफएस", "ब्रेड्थ फर्स्ट सर्च", "डेप्थ फर्स्ट सर्च",
    "लीनियर अलजेब्रा", "मैट्रिक्स रैंक",
})

_DOMAIN_CUES_COMPILED: dict[str, tuple[tuple[re.Pattern[str], int], ...]] = {
    domain: tuple(
        (
            _compile_cue_regex(cue),
            3 if cue in _HIGH_PRIORITY_CUES else (2 if (" " in cue or cue in CANONICAL_DOMAINS) else 1),
        )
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


def _expand_transliterations(folded: str) -> str:
    expanded = folded
    for src, dst in DEVANAGARI_TRANSLITERATIONS:
        if src in expanded:
            expanded = expanded.replace(src, f" {dst} ")
    return " ".join(expanded.split())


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

    if _contains_cue(folded, "prior") and _BAYESIAN_PRIOR_CONTEXT_RE.search(folded):
        scores["probability"] = scores.get("probability", 0) + 2

    # Handle "current" and "resistance" vs "resistivity" carefully.
    if _contains_cue(folded, "current") or "करंट" in folded:
        if not TEMPORAL_CURRENT_RE.search(folded):
            scores["circuits"] = scores.get("circuits", 0) + 1
    if (_contains_cue(folded, "resistance") or RESISTANCE_DEVANAGARI_RE.search(folded)) and not RESISTIVITY_RE.search(folded):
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


_HAS_DIGIT_RE = re.compile(r"\d")


def _extract_code_line(folded: str) -> int | None:
    if _HAS_DIGIT_RE.search(folded):
        digit_match = CODE_LINE_DIGIT_RE.search(folded)
        if digit_match:
            return int(digit_match.group(1))
    ord_match = CODE_LINE_ORDINAL_RE.search(folded)
    if ord_match:
        word = ord_match.group("ord") or ord_match.group("card")
        return ORDINAL_WORDS.get(word)
    return None


def _extract_code_language(folded: str) -> str | None:
    match = CODE_LANG_RE.search(folded)
    if not match:
        return None
    raw = (
        match.group("lang")
        or match.group("go")
        or match.group("c_pre")
        or match.group("c_post")
        or match.group(0)
    )
    matched = raw.casefold()
    if matched in {"पायथन", "पाइथन", "python"}:
        return "python"
    if matched in {"cpp", "c++", "सी++"}:
        return "c++"
    if matched in {"जावा", "java"}:
        return "java"
    if matched in {"जावास्क्रिप्ट", "javascript"}:
        return "javascript"
    if matched == "golang":
        return "go"
    if matched == "c":
        if "coulomb" in folded and not CODE_REQUEST_RE.search(folded):
            return None
        return "c"
    return matched


def _record_var(
    updates: dict[str, dict[str, Any]],
    symbol: str,
    raw_value: str,
    raw_unit: str | None,
) -> None:
    val = float(raw_value)
    unit = UNIT_CANONICAL.get((raw_unit or "").casefold(), "")
    updates[symbol] = {"value": int(val) if val.is_integer() else val, "unit": unit}


def _extract_variables(folded: str, preserved_digits: str = "") -> dict[str, dict[str, Any]]:
    if not _HAS_DIGIT_RE.search(folded):
        return {}
    updates: dict[str, dict[str, Any]] = {}
    used_spans: list[tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in used_spans)

    for match in VAR_VALUE_RE.finditer(folded):
        raw_name = " ".join(match.group("name").casefold().split())
        symbol = VAR_NAME_MAP.get(raw_name)
        if not symbol:
            continue
        _record_var(updates, symbol, match.group("value"), match.group("unit"))
        used_spans.append(match.span())

    for match in VALUE_FIRST_VAR_RE.finditer(folded):
        if overlaps(*match.span()):
            continue
        raw_name = " ".join(match.group("name").casefold().split())
        symbol = VAR_NAME_MAP.get(raw_name)
        if not symbol or symbol in updates:
            continue
        _record_var(updates, symbol, match.group("value"), match.group("unit"))
        used_spans.append(match.span())

    for match in UNIT_FALLBACK_RE.finditer(folded):
        if overlaps(*match.span()):
            continue
        unit_canon = UNIT_CANONICAL.get((match.group("unit") or "").casefold(), "")
        symbol = UNIT_TO_VAR.get(unit_canon)
        if symbol and symbol not in updates:
            _record_var(updates, symbol, match.group("value"), match.group("unit"))
            used_spans.append(match.span())

    if preserved_digits:
        for match in UPPER_UNIT_FALLBACK_RE.finditer(preserved_digits):
            if overlaps(*match.span()):
                continue
            unit_canon = UNIT_CANONICAL.get(match.group("unit").casefold(), "")
            symbol = UNIT_TO_VAR.get(unit_canon)
            if symbol and symbol not in updates:
                _record_var(updates, symbol, match.group("value"), match.group("unit"))
                used_spans.append(match.span())

    return updates


def _is_reset_command(direct: str) -> bool:
    if _RESET_NEGATION_RE.search(direct):
        return False
    if direct in RESET_PHRASES:
        return True
    return _RESET_COMPOUND_RE.match(direct) is not None


def _is_pure_acknowledgement(direct: str) -> bool:
    tokens = _TOKEN_RE.findall(direct)
    if not tokens or len(tokens) > 7:
        return False
    if not all(tok in ACK_TOKENS for tok in tokens):
        return False
    return any(tok in CORE_ACK_TOKENS for tok in tokens)


def _is_incomplete_fragment(folded: str, direct: str) -> bool:
    if direct in INCOMPLETE_FRAGMENTS:
        return True
    stripped = _HESITATION_PREFIX_RE.sub("", direct).strip(" ,।!?;:.")
    if stripped and stripped in INCOMPLETE_FRAGMENTS:
        return True
    if _TRAILING_ELLIPSIS_RE.search(folded):
        tokens = _TOKEN_RE.findall(stripped or direct)
        if tokens and len(tokens) <= 4 and tokens[0] in _INCOMPLETE_START_TOKENS:
            return True
    return False


def _detect_language_only_switch(
    direct: str,
    domain_scores: dict[str, int] | None = None,
    ambiguous_terms: list[str] | None = None,
) -> tuple[str, bool] | None:
    if FOLLOWUP_PATTERNS.search(direct) or CODE_LANG_RE.search(direct):
        return None
    if CODE_LINE_DIGIT_RE.search(direct) or CODE_LINE_ORDINAL_RE.search(direct):
        return None

    tokens = _TOKEN_RE.findall(direct)
    if not tokens:
        return None

    detected_lang = None
    has_one_turn = False
    has_persistent = False
    for tok in tokens:
        if tok in SPOKEN_LANGUAGE_TOKENS:
            detected_lang = SPOKEN_LANGUAGE_TOKENS[tok]
            continue
        if tok not in LANGUAGE_FILLER_TOKENS:
            return None
        if tok in ONE_TURN_LANGUAGE_CUES:
            has_one_turn = True
        if tok in PERSISTENT_LANGUAGE_CUES:
            has_persistent = True

    if detected_lang is None:
        return None
    if detected_lang == "auto" and not has_persistent:
        return None
    if (domain_scores if domain_scores is not None else _score_domains(direct)) or (
        ambiguous_terms if ambiguous_terms is not None else _detect_ambiguous_terms(direct)
    ):
        return None
    one_turn = has_one_turn and not has_persistent
    return detected_lang, one_turn


_UNNAMED_FOLLOWUP_TRAPS = frozenset({
    "another", "new", "naya", "naye", "dusra", "doosra", "dusre", "vegla", "vegle",
    "navin", "nava", "nave", "नया", "नवीन", "दूसरा", "दुसरा", "दुसरे", "वेगळे",
    "formula", "numerical", "सूत्र", "फॉर्मूला", "calculation",
})


def _is_unnamed_return(
    direct: str,
    domain_scores: dict[str, int] | None = None,
    ambiguous_terms: list[str] | None = None,
) -> bool:
    if "step" in direct or "पायरी" in direct or "स्टेप" in direct:
        return False
    if CODE_LANG_RE.search(direct) or CODE_REQUEST_RE.search(direct):
        return False
    if direct in {"go back", "previous", "पहले वाला", "पिछला वाला", "pehle wala"}:
        return True

    tokens = _TOKEN_RE.findall(direct)
    if not tokens or len(tokens) > 14:
        return False
    if any(tok in _UNNAMED_FOLLOWUP_TRAPS for tok in tokens):
        return False
    has_prev = any(tok in PREVIOUS_CUE_TOKENS for tok in tokens)
    if not has_prev:
        return False
    has_verb = any(tok in RETURN_ACTION_VERBS for tok in tokens)
    has_noun = any(tok in RETURN_TOPIC_NOUNS for tok in tokens)
    if not (has_verb or has_noun):
        return False
    if "example" in tokens and not has_verb:
        return False
    allowed = PREVIOUS_CUE_TOKENS | RETURN_TOPIC_NOUNS | RETURN_ACTION_VERBS | RETURN_FILLER_TOKENS
    if not all(tok in allowed for tok in tokens):
        return False
    if (domain_scores if domain_scores is not None else _score_domains(direct)) or (
        ambiguous_terms if ambiguous_terms is not None else _detect_ambiguous_terms(direct)
    ):
        return False
    return True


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
    expanded = _expand_transliterations(target_folded)
    score = 0
    label = (thread.get("label") or "").casefold()
    domain = (thread.get("domain") or "").casefold()
    last_q = (thread.get("last_question") or "").casefold()
    code_lang = (thread.get("code_language") or "").casefold()
    has_code = thread.get("current_code") is not None

    if label and (label in target_folded or label in expanded):
        score += 10
    target_tokens = {
        tok.removesuffix("'s").removesuffix("’s")
        for tok in _TOKEN_RE.findall(expanded)
        if len(tok.removesuffix("'s").removesuffix("’s")) > 2
        and tok not in {"the", "program", "topic", "question", "problem", "code", "discussion", "lesson", "subject"}
    }
    label_tokens = {tok.removesuffix("'s").removesuffix("’s") for tok in _TOKEN_RE.findall(_expand_transliterations(label))}
    last_q_tokens = {tok.removesuffix("'s").removesuffix("’s") for tok in _TOKEN_RE.findall(_expand_transliterations(last_q))}
    score += 4 * len(target_tokens & label_tokens)
    score += 2 * len(target_tokens & last_q_tokens)

    if code_lang and code_lang in expanded and has_code:
        score += 8
    if ("code" in expanded or "program" in expanded or "प्रोग्राम" in target_folded) and has_code:
        score += 4

    learning_ref = thread.get("learning_ref")
    if isinstance(learning_ref, dict) and learning_ref:
        ref_text = " ".join(
            str(v) for k, v in learning_ref.items() if k in {"kind", "mode", "topic", "status"} and v
        ).casefold()
        if any(cue in target_folded for cue in ("viva", "वाइवा", "teach back", "teach-back", "teachback")):
            if any(cue in ref_text for cue in ("viva", "teach_back", "teach back")):
                score += 8
        elif ref_text:
            ref_tokens = {tok for tok in _TOKEN_RE.findall(ref_text) if len(tok) > 2}
            score += 3 * len(target_tokens & ref_tokens)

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


def match_clarification_choice(text: str, choices: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> dict[str, Any] | None:
    """Resolve a user clarification reply to one unique choice, or None if ambiguous/unmatched."""
    if not isinstance(text, str) or not isinstance(choices, (list, tuple)) or not choices:
        return None
    valid_choices = [item for item in choices if isinstance(item, dict)]
    if not valid_choices:
        return None

    direct = _normalize_for_match(text).translate(DEVANAGARI_DIGITS).casefold().rstrip(".")
    if not direct:
        return None

    tokens = _TOKEN_RE.findall(direct)
    if not tokens:
        return None

    # 1. Exact or phrased ordinal selection (1-based).
    if len(tokens) <= 3:
        ordinal_hits = [ORDINAL_WORDS[tok] - 1 for tok in tokens if tok in ORDINAL_WORDS]
        if not ordinal_hits and direct.isdigit():
            ordinal_hits = [int(direct) - 1]
        else:
            for tok in tokens:
                if tok.isdigit():
                    ordinal_hits.append(int(tok) - 1)
        unique_ordinals = set(ordinal_hits)
        if len(unique_ordinals) == 1:
            idx = next(iter(unique_ordinals))
            if 0 <= idx < len(valid_choices):
                return valid_choices[idx]
        elif len(unique_ordinals) > 1:
            return None

    # Compute label tokens that appear across multiple choices so generic words are never matched.
    label_token_counts: dict[str, int] = {}
    per_choice_tokens: list[set[str]] = []
    for choice in valid_choices:
        label = (choice.get("label") or "").casefold()
        c_tokens = {
            tok for tok in _TOKEN_RE.findall(label)
            if len(tok) >= 3 and tok not in _GENERIC_CLARIFY_WORDS
        }
        per_choice_tokens.append(c_tokens)
        for tok in c_tokens:
            label_token_counts[tok] = label_token_counts.get(tok, 0) + 1

    # 2. Score each choice by domain, alias, sense, and unique distinctive label tokens.
    matched_indices: set[int] = set()
    expanded = _expand_transliterations(direct)

    for idx, choice in enumerate(valid_choices):
        dom = (choice.get("domain") or "").casefold()
        sense = (choice.get("sense") or "").casefold().replace("_", " ")
        label = (choice.get("label") or "").casefold()

        if label and direct == label:
            matched_indices.add(idx)
            continue
        if dom and (_contains_cue(direct, dom) or _contains_cue(expanded, dom)):
            matched_indices.add(idx)
            continue
        if sense and (sense in direct or sense in expanded):
            matched_indices.add(idx)
            continue

        unique_tokens = {tok for tok in per_choice_tokens[idx] if label_token_counts.get(tok, 0) == 1}
        if any(_contains_cue(direct, tok) or _contains_cue(expanded, tok) for tok in unique_tokens):
            matched_indices.add(idx)
            continue

    # Check domain aliases (e.g. "electronics" -> "circuits", "statistics" -> "probability", "machine learning" -> "ml").
    for pattern, canonical in _ALIAS_COMPILED:
        if pattern.search(direct) is not None or pattern.search(expanded) is not None:
            for idx, choice in enumerate(valid_choices):
                if (choice.get("domain") or "").casefold() == canonical:
                    matched_indices.add(idx)

    if len(matched_indices) == 1:
        return valid_choices[next(iter(matched_indices))]
    return None


def _match_clarification_choice(direct: str, choices: list[dict[str, Any]]) -> dict[str, Any] | None:
    return match_clarification_choice(direct, choices)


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

    folded = cleaned.translate(DEVANAGARI_DIGITS).casefold()
    direct = folded.rstrip(".")

    active = memory.active() if memory is not None else None
    active_id = active["id"] if active else None
    active_domain = active["domain"] if active else None
    threads = _threads_by_recency(memory)

    # 1. Reset (strictly reject negated phrases such as "do not reset")
    if _is_reset_command(direct):
        return _decision(action="reset", query="", confidence=1.0, reason="reset")

    # 2. Pure acknowledgements (never overwrite last_question or switch topics; follow-ups stay actionable)
    if _is_pure_acknowledgement(direct):
        return _decision(
            action="acknowledge",
            thread_id=active_id,
            domain=active_domain,
            query="",
            confidence=0.98 if len(direct.split()) <= 2 else 0.95,
            reason="acknowledgement",
        )

    # 3. Language-only switch (never treat as a subject switch or overwrite last_question)
    lang_switch = _detect_language_only_switch(direct)
    if lang_switch is not None:
        target_lang, one_turn = lang_switch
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

    # 4. Incomplete fragments (including hesitation-prefixed or trailing-ellipsis fragments)
    if _is_incomplete_fragment(folded, direct):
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
        chosen = match_clarification_choice(direct, choices)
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

    # 6. Unnamed return to previous context (compositional, yields to named STEM subjects)
    if _is_unnamed_return(direct):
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

    preserved_digits = cleaned.translate(DEVANAGARI_DIGITS)
    embedded_lang = _extract_language(folded)
    code_line = _extract_code_line(folded)
    code_lang = _extract_code_language(folded)
    is_code_req = bool(CODE_REQUEST_RE.search(folded) or code_line is not None or code_lang is not None)
    var_updates = _extract_variables(folded, preserved_digits)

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
        if is_code_req or direct in FOLLOWUP_CUES or FOLLOWUP_PATTERNS.search(direct) or var_updates:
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
            if code_line is not None or direct in FOLLOWUP_CUES or FOLLOWUP_PATTERNS.search(direct):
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
                    code_language=code_lang,
                    variables_update=var_updates or None,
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

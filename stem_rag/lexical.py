"""Offline phrase, symbol and unit evidence from the public card vocabulary."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from . import schema


# A transliteration of a shared word is still ambiguous, even if only one
# author used that spelling as a standalone alias.
_SHARED = {
    "node": "nodes नोड नोड्स नोडचा नोडला",
    "sample": "samples सैंपल सॅम्पल नमूना नमुना namuna namoona",
    "power": "powers पावर पॉवर शक्ति शक्ती shakti",
    "bias": "बायस पक्षपात bayas",
    "weight": "weights वेट वजन भार vajan wajan",
    "gradient": "gradients ग्रेडिएंट ग्रेडियंट प्रवणता gradent gradiyent",
}

# These clues can disambiguate an anchored concept, never supply one by
# themselves. E.g. "population" distinguishes a sample from an audio sample.
_CONTEXT = {
    "circuits": """circuit circuits circuitry electrical electric electronic electronics resistor
        battery kcl kirchhoff voltage current ampere diode transistor junction dc
        परिपथ सर्किट सर्किटमध्ये विद्युत करंट धारा वोल्टेज व्होल्टेज डायोड वीज बिजली डीसी
        paripath vidyut bijli sarkit""",
    "graph": """graph graphs vertex vertices edge edges adjacency adjacent bfs dfs
        traversal dijkstra ग्राफ ग्राफमध्ये ग्राफमधील ग्राफमधला आलेख आलेखात शीर्ष शिरोबिंदू
        किनारा कडा एज डायक्स्ट्रा graf graphmadhe""",
    "calculus": """calculus multivariable derivative derivatives partials nabla vector
        scalar tangent अवकलन सदिश कलन फलन कैलकुलस कॅल्क्युलस avkalan ganitkalan""",
    "signals": """signal signals waveform audio amplitude frequency spectrum nyquist
        dsp snr rms सिग्नल संकेत तरंग आवृत्ति वारंवारता सिग्नलमधील ध्वनि तरंगरूप""",
    "complexity": "complexity asymptotic runtime जटिलता गुंतागुंत jatilta",
    "algebra": "algebra exponent exponentiation polynomial base बीजगणित घातांक बहुपद ghatank",
    "probability": """probability statistics statistical estimator estimation population
        survey random expectation प्रायिकता संभाव्यता जनसंख्या लोकसंख्या
        आंकड़े सांख्यिकी सांख्यिकीय आकलक अंदाजक sankhyiki sambhavyata छात्र छात्रों
        विद्यार्थी विद्यार्थियों विद्यार्थ्यां""",
    "ml": """ml neural neuron model feature features training classifier backpropagation
        optimizer optimization intercept loss backprop epochs epoch descent prediction
        मशीन मॉडल मॉडेल प्रशिक्षण न्यूरल लॉस एमएल""",
}
_PHRASE_CLUES = {
    "ml": ("machine learning", "learning rate", "deep learning"),
    "signals": ("mean square", "time domain", "discrete time"),
    "probability": ("expected value", "sampling distribution"),
    "calculus": ("partial derivative", "partial derivatives", "steepest ascent",
                 "scalar field", "of a function", "of function"),
    "algebra": ("power of a number", "raised to", "integer power", "mathematical power", "math power"),
}

# Common out-of-taxonomy homonyms that otherwise contain a valid alias.
_UNSUPPORTED = {
    "node": ("lymph", "node js", "nodejs", "dom node", "html", "xml", "blockchain", "bitcoin",
             "ethereum", "network server", "kubernetes", "k8s", "docker", "swarm", "cluster",
             "worker", "लसीका"),
    "sample": ("blood", "urine", "tissue", "perfume", "blood sample", "soil"),
    "weight": ("mass", "gravity", "physical", "body", "kilograms", "newtons", "वस्तुमान",
               "द्रव्यमान", "किलोग्राम", "human", "person", "object", "weighing", "pound",
               "pounds", "lb", "lbs", "gram", "grams", "ounce", "oz", "barbell", "dumbbell",
               "diet", "gym", "weight loss", "शरीर", "शरीराचे", "पाउंड", "ग्राम", "गुरुत्वाकर्षण",
               "sharir", "sharirache", "vajan kami"),
    "power": ("political", "politics", "government", "superpower", "purchasing power",
              "muscle power", "willpower", "horsepower", "military power", "firepower",
              "manpower"),
    "bias": ("social", "racial", "gender", "cognitive", "confirmation bias", "media",
             "implicit", "selection bias", "survivorship", "unconscious", "hiring",
             "clinical trial", "clinical trials", "society", "journalism", "समाज",
             "समाजातील", "सामाजिक", "राजकीय", "जाती", "लिंग", "samaj", "samajatil", "samajik"),
    "gradient": ("css", "color", "colour", "road gradient", "pressure gradient", "temperature gradient"),
    "current": ("ocean", "river", "current affairs", "current date", "current time", "current events",
                "current account", "current news", "current location", "current president",
                "current weather", "current year", "current month", "current price",
                "current version", "current status", "current situation", "current trend",
                "current temperature", "prime minister", "exchange rate", "market share",
                "legislation", "economy", "समुद्र", "समुद्री", "नदी", "नदीचा", "समाचार",
                "घडामोडी", "samudra", "nadi"),
    "ohms_law": ("air", "wind", "aerodynamic", "drag", "fluid", "water", "thermal",
                 "insulation", "rolling", "tire", "tyre", "friction", "antibiotic",
                 "bacteria", "bacterial", "immune", "insulin", "drug", "disease",
                 "antimicrobial", "political", "civil", "peaceful", "social", "military",
                 "gym", "training", "exercise", "muscle", "falling", "ball", "parachute",
                 "projectile", "हवा", "वायु", "हवेचा", "हवेतील", "घर्षण", "प्रतिजैविक",
                 "औषध", "राजकीय", "शारीरिक", "चेंडू", "hawa", "vayu", "havecha", "gharshan"),
    "limit": ("speed limit", "credit limit", "age limit", "time limit", "blood sugar",
              "glucose", "cholesterol", "alcohol", "calorie", "highway", "memory limit",
              "rate limit", "budget", "spending", "storage", "data limit"),
}

# Polysemous single-word aliases (keyed by card["concept"]) that must have
# independent domain/unit evidence when used inside a multi-word query (while
# still resolving on bare 1-word alias lookups or explicit domain overrides).
_POLYSEMOUS_SINGLES = {
    "ohms_law": frozenset({"resistance", "प्रतिरोध", "रोध", "pratirodh", "rodh"}),
    "current": frozenset({"current", "धारा", "प्रवाह", "करंट"}),
    "limit": frozenset({"limit", "सीमा"}),
}
_SELF_CLUES = {
    "circuits": frozenset({"current", "धारा", "प्रवाह", "करंट"}),
}
_NEGATE = frozenset("not except excluding without nahi nahin नको नहीं नाही".split())
_LANGUAGE = frozenset("""english hindi marathi हिंदी हिन्दी मराठी मराठीत मराठीमध्ये
    मराठीमधून अंग्रेजी अंग्रेज़ी इंग्रजी इंग्रजीत marathit marathimadhe""".split())
_FOLLOWUP = frozenset("""in please explain say tell me it that this again same answer translate repeat
    give an example now switch to language reply speak only with
    mein me mai madhe madhye se bolo bol batao bataiye samjhao samjha do sang sanga kara kar
    udaharan dya पुन्हा फिर से इसे वही मुझे मला हे ते में मध्ये बताओ समझाओ बोलो
    समजावून सांगा सांग करा उदाहरण द्या दो बताइए कृपया अब ही""".split())

# Recognize short, case-sensitive spellings of the reviewed circuit equations.
# These are search phrases only. No expression is evaluated.
_FORMULAS = {
    "electric_power": re.compile(r"(?<!\w)P\s*=\s*(?:I\s*[·*×]?\s*V|V\s*[·*×]?\s*I)(?!\w)"),
    "electric_current": re.compile(r"(?<!\w)(?:I\s*=\s*)?Δ?Q\s*/\s*Δ?t(?!\w)"),
    "linear_resistance_law": re.compile(r"(?<!\w)V\s*=\s*I\s*[·*×]?\s*R(?!\w)"),
}
_TRANSLATE = str.maketrans({"’": "'", "−": "-", "\u200c": None, "\u200d": None})


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_TRANSLATE)


def words(text: str) -> str:
    # Python's \w splits vowel signs and viramas from Devanagari consonants.
    return " ".join(re.findall(r"[\w\u0900-\u0963\u0970-\u097f]+", normalize(text).casefold()))


def contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in text


_DOMAIN_TERMS = {domain: frozenset(words(clues).split()) for domain, clues in _CONTEXT.items()}
_LOCATIVE_ENDINGS = ("ातील", "मधील", "मध्ये", "मधला", "मधले", "मधली", "ात")
_MARATHI_QUESTION_ENDINGS = (" म्हणजे काय", " काय आहे")


# High-frequency function words excluded from BM25 and fuzzy matching so
# general question framing never drives retrieval on its own.
_STOPWORDS = frozenset("""a an and are as at be by for from has have how if in into is it its
    of on or that the this to was what when where which while who why with without your
    explain define state tell give show compare calculate find compute help about after
    before between does did can could would should may might will also over under per
    का की के को में से पर है हैं था थे होता होती होते क्या कैसे क्यों किसे किस कौन और या तो ही भी एक
    चा ची चे मध्ये आणि किंवा आहे आहेत म्हणजे काय कसा कशी कसे कोणी हे ते हा ही या पण तर नाही नको
    kya hai hain ka ki ke ko me mein se par kyaa kasa kashi kase mhanje kay sanga batao samjhao""".split())

_ALL_UNSUPPORTED = frozenset(w for phrases in _UNSUPPORTED.values() for phrase in phrases for w in phrase.split())

# Generic cross-domain words that must not independently corroborate a fuzzy
# alias hit or trigger single-word fuzzy substitution collisions (e.g.
# "function" vs "junction", or generic "point" corroborating an electrical node).
_GENERIC_TERMS = frozenset("""point points value values change changes changing rate rates
    field fields current power function functions number numbers total where equals equal
    using gives given small large first second single between higher lower based means
    called known""".split())

_GENERIC_STEMS = frozenset({
    "point", "value", "chang", "change", "rate", "field", "current", "power",
    "function", "number", "total", "where", "equal", "using", "give", "given",
    "small", "large", "first", "second", "single", "between", "higher", "lower",
    "base", "mean", "call", "known",
})


def _normalize_spelling(token: str) -> str:
    """Fold common British/American -ise/-ize spellings on longer Latin tokens."""
    if len(token) >= 6 and token.isascii() and token.isalpha():
        for src, dst in (
            ("isation", "ization"),
            ("ised", "ized"),
            ("ising", "izing"),
            ("ise", "ize"),
            ("isd", "izd"),
        ):
            if token.endswith(src):
                return token[:-len(src)] + dst
    return token


def _stem_token(token: str) -> str:
    """Lightweight deterministic stemmer preserving short technical terms and scripts."""
    norm = _normalize_spelling(token)
    if norm.isascii() and norm.isalpha():
        if len(norm) >= 6:
            if norm.endswith("ies"):
                return norm[:-3] + "y"
            if norm.endswith("ing") and len(norm) - 3 >= 4:
                return norm[:-3]
            if norm.endswith("ed") and len(norm) - 2 >= 4:
                return norm[:-2]
            if norm.endswith("ly") and len(norm) - 2 >= 4:
                return norm[:-2]
        if len(norm) >= 5:
            if norm.endswith("es") and len(norm) - 2 >= 4:
                return norm[:-2]
            if norm.endswith("s") and not norm.endswith("ss") and len(norm) - 1 >= 4:
                return norm[:-1]
        return norm
    for ending in _LOCATIVE_ENDINGS:
        if token.endswith(ending) and len(token) - len(ending) >= 2:
            return token[:-len(ending)]
    return token


def _is_osa_distance_one(a: str, b: str) -> bool:
    """True iff optimal string alignment (Damerau-Levenshtein) distance is exactly 1."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = [i for i in range(la) if a[i] != b[i]]
        if len(diffs) == 1:
            return True
        if len(diffs) == 2 and diffs[1] == diffs[0] + 1:
            i, j = diffs
            return a[i] == b[j] and a[j] == b[i]
        return False
    short, long = (a, b) if la < lb else (b, a)
    i = j = 0
    skipped = False
    while i < len(short) and j < len(long):
        if short[i] == long[j]:
            i += 1
            j += 1
        elif not skipped:
            skipped = True
            j += 1
        else:
            return False
    return True


def _char_trigrams(text: str) -> frozenset[str]:
    clean = [t for t in text.split() if len(t) >= 3 and t not in _STOPWORDS and not t.isascii()]
    grams = set()
    for token in clean:
        if len(token) >= 4:
            for i in range(len(token) - 2):
                grams.add(token[i:i + 3])
    return frozenset(grams)


def symbol_pattern(symbol: str) -> re.Pattern:
    # Match punctuation literally. Do not flatten P(A|B) into the words P A B.
    parts = re.findall(r"\w+|[^\w\s]", normalize(symbol))
    return re.compile(r"(?<!\w)" + r"\s*".join(map(re.escape, parts)) + r"(?!\w)")


@dataclass(frozen=True)
class Entry:
    card: dict
    aliases: frozenset[str]
    shared: frozenset[str]
    symbols: tuple[re.Pattern, ...]
    relations: tuple[re.Pattern, ...]
    units: frozenset[str]
    exclusions: tuple[str, ...]
    keywords: frozenset[str]
    fuzzy_terms: frozenset[str]
    term_counts: dict[str, int]
    doc_len: int
    dev_trigrams: frozenset[str]


_ALL_SHARED = frozenset(w for v in _SHARED.values() for w in words(v).split()) | frozenset(_SHARED)


def _content_stems(text: str) -> list[str]:
    toks = words(text).split()
    out = []
    for t in toks:
        if t in _STOPWORDS or t in _NEGATE or t in _GENERIC_TERMS:
            continue
        if len(t) >= 2:
            stem = _stem_token(t)
            if stem not in _GENERIC_STEMS:
                out.append(stem)
    return out


def compile_entry(card: dict) -> Entry:
    concept = card["concept"]
    shared = set()
    if concept in _SHARED:
        shared.update(words(_SHARED[concept]).split())
        shared.add(concept)
    aliases = {words(alias) for group in card["aliases"].values() for alias in group}
    aliases.add(words(concept.replace("_", " ")))
    # Single Latin letters collide with pronouns, articles and variables.
    symbols = tuple(symbol_pattern(s) for s in card["symbols"] if len(s) > 1 or s in {"η", "λ"})
    relations = tuple(symbol_pattern(s) for s in card["symbols"] if any(op in s for op in "=<>≤≥"))
    if card["sense"] in _FORMULAS:
        symbols += (_FORMULAS[card["sense"]],)
    definitions = words(" ".join(card["definition"].values()))
    examples = words(" ".join(card["example"].values()))
    labels = words(" ".join(card["sense_label"].values()))
    alias_text = " ".join(sorted(aliases))

    # Distinctive ASCII terms eligible for bounded edit-distance-1 typo recovery.
    fuzzy_source = " ".join((
        concept.replace("_", " "),
        card["sense_label"]["en-IN"],
        " ".join(card["aliases"]["en-IN"]),
        " ".join(card["aliases"]["romanized"]),
    ))
    fuzzy_terms = frozenset(
        _normalize_spelling(t)
        for t in words(fuzzy_source).split()
        if t.isascii() and t.isalpha() and len(t) >= 6
        and t not in _STOPWORDS and t not in _ALL_SHARED
        and t not in _ALL_UNSUPPORTED and t not in _NEGATE
    )

    # Field-weighted stemmed term counts for lightweight BM25 scoring.
    counts: Counter[str] = Counter()
    for t in _content_stems(labels):
        counts[t] += 2
    for t in _content_stems(alias_text):
        counts[t] += 2
    for t in _content_stems(definitions):
        counts[t] += 1
    for t in _content_stems(examples):
        counts[t] += 1
    doc_len = sum(counts.values()) or 1
    dev_trigrams = _char_trigrams(labels + " " + definitions + " " + examples + " " + alias_text)

    return Entry(
        card, frozenset(aliases - shared), frozenset(shared), symbols, relations,
        frozenset(map(normalize, card["units"])), tuple(map(words, card["exclusions"])),
        frozenset(w for w in definitions.split() if len(w) >= 5 and w not in _GENERIC_TERMS),
        fuzzy_terms, dict(counts), doc_len, dev_trigrams,
    )


def _bm25_stats(entries: tuple[Entry, ...]) -> tuple[dict[str, float], float]:
    n = len(entries)
    if not n:
        return {}, 1.0
    df: Counter[str] = Counter()
    total_len = 0
    for entry in entries:
        total_len += entry.doc_len
        for term in entry.term_counts:
            df[term] += 1
    avgdl = total_len / n
    idf = {term: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
    return idf, avgdl


_bm25_snapshot: tuple[tuple[Entry, ...], dict[str, float], float] | None = None


def _bm25_for(entries: tuple[Entry, ...]) -> tuple[dict[str, float], float]:
    global _bm25_snapshot
    snap = _bm25_snapshot
    if snap is not None and snap[0] is entries:
        return snap[1], snap[2]
    idf, avgdl = _bm25_stats(entries)
    _bm25_snapshot = (entries, idf, avgdl)
    return idf, avgdl


@lru_cache(maxsize=1)
def corpus() -> tuple[str, tuple[Entry, ...]]:
    """Cache only the validated public snapshot, never requests or results."""
    cards = schema.load_cards()
    if not cards or schema.validate_cards(cards) or any(
        c["review_status"] != "reviewed" or c["eligible"] is not True for c in cards
    ):
        raise ValueError("Invalid retrieval corpus")
    return schema.corpus_version(cards), tuple(compile_entry(card) for card in cards)


_UNIT_WORDS = {
    "ampere": "A", "amperes": "A", "amps": "A", "volt": "V", "volts": "V",
    "watt": "W", "watts": "W", "वॉट": "W", "वॅट": "W", "ohm": "Ω", "ohms": "Ω",
    "hertz": "Hz", "kilogram": "kg", "newton": "N", "न्यूटन": "N", "किलो": "kg",
}
# Keep SI case intact, including unsupported alternatives such as MA vs mA.
_UNITS = frozenset("A mA μA MA V mV Ω kΩ W kW mW MW Hz kHz MHz ms μs dBW dBm kg N C".split())
_PARAMETER_UNITS = {
    "electric_power": {"Ω", "kΩ", "A", "mA", "μA", "V", "mV"},
    "electric_current": {"C", "s", "ms", "μs"},
    "ac_impedance": {"Hz", "kHz", "MHz"},
}
_NEGATED_MEASUREMENT = re.compile(
    r"\b(?:not|never)\s+(?:measured|expressed|reported|given)\s+in\s+(\S+)", re.IGNORECASE
)


def query_units(raw: str) -> tuple[set[str], set[str]]:
    targets, quantities = set(), set()
    for match in re.finditer(r"[a-zA-ZΩμ]+(?:/s)?|[\u0900-\u0963]+", raw):
        token = match[0]
        if token.casefold() in _UNIT_WORDS:
            unit = _UNIT_WORDS[token.casefold()]
        elif token in _UNITS or token in ("s", "C/s", "J/s", "rad/s"):
            prefix = raw[max(0, match.start() - 16):match.start()].rstrip()
            labeled = re.search(r"(?:^|\s)(?:in|units?|में)$", prefix, re.IGNORECASE)
            if not (len(token) > 1 or (prefix and prefix[-1].isdigit()) or labeled or token == "Ω"):
                continue
            unit = token
        else:
            continue
        prefix = raw[max(0, match.start() - 16):match.start()].rstrip()
        (quantities if prefix and prefix[-1].isdigit() else targets).add(unit)
    for units in (targets, quantities):
        if units & {"kHz", "MHz"}:
            units.add("Hz")
    return targets, quantities


@dataclass(frozen=True)
class Evidence:
    card: dict
    strength: int
    context: bool
    unit: bool
    excluded: bool
    overlap: int
    bm25: float = 0.0
    bm25_hits: int = 0
    is_comparison: bool = False


def _negated(tokens: list[str]) -> set[str]:
    # A negated domain contributes neither a positive clue nor an exclusion
    # against the requested alternative ("graph node, not a circuit").
    negative = set()
    for pos, token in enumerate(tokens):
        if token in _NEGATE:
            if token in {"नाही", "नहीं", "नको", "nahi", "nahin"} and pos:
                negative.add(tokens[pos - 1])
            else:
                following = (w for w in tokens[pos + 1:] if w not in {"a", "an", "the", "in"})
                negative.add(next(following, ""))
    return negative


def _strength(entry: Entry, text: str, raw: str, tokens: set[str]) -> int:
    # Strongest match only. A whole phrase/symbol beats a contained alias
    # ("sample space" vs "sample", P(A|B) inside the full Bayes formula).
    head = text.strip()
    for ending in _MARATHI_QUESTION_ENDINGS:
        if head.endswith(ending):
            head = head.removesuffix(ending)
            break
    if (head in entry.aliases or any(p.fullmatch(raw) for p in entry.symbols)
            or any(p.search(raw) for p in entry.relations)):
        return 7
    matches = [alias for alias in entry.aliases if contains(text, alias)]
    if any(" " in alias for alias in matches) or any(p.search(raw) for p in entry.symbols):
        return 5
    if matches:
        return 3
    if tokens & entry.shared:
        return 1
    return 0


def analyze(query: str, entries: tuple[Entry, ...], explicit: str | None = None) -> tuple[bool, list[Evidence]]:
    raw = _NEGATED_MEASUREMENT.sub(" ", normalize(query).strip())
    tokens = words(raw).split()
    unique = set(tokens)
    if unique & _LANGUAGE and unique <= (_LANGUAGE | _FOLLOWUP):
        return True, []

    negative = _negated(tokens)
    text = " " + " ".join(t for t in tokens if t not in negative) + " "
    unique -= negative
    target_units, quantity_units = query_units(raw)
    units = target_units | quantity_units
    context_tokens = unique | {
        token[:-len(ending)] for token in unique for ending in _LOCATIVE_ENDINGS
        if token.endswith(ending)
    }
    domains = {
        d for d, clues in _DOMAIN_TERMS.items()
        if context_tokens & clues or any(contains(text, p) for p in _PHRASE_CLUES.get(d, ()))
    }
    if "nod" in unique and domains.intersection({"circuits", "graph"}):
        unique.add("node")
    if re.search(r"\bpower of \d|\w\s*\^\s*\d", raw, re.IGNORECASE):
        domains.add("algebra")
    current_and_voltage = bool(units & {"A", "mA", "μA"} and units & {"V", "mV"})
    if current_and_voltage:
        domains.add("circuits")
    # A neighbouring concept in "node in BFS" supports the requested
    # subject instead of becoming the answer itself.
    focus = re.search(r"\b(node|bias|weight|gradient|sample|power) (?:in |at |from |of |on |for |with |$)", text)
    compare = unique.intersection({"or", "vs", "versus", "and", "या", "और", "आणि", "किंवा"})
    versus = bool(unique & {"vs", "versus", "बनाम", "विरुद्ध"})
    # In a question about Dijkstra's constraints, the edge weight describes
    # the constraint. The algorithm remains the subject of the question.
    dijkstra_constraint = bool(unique & {"dijkstra", "डायक्स्ट्रा"}) and bool(
        re.search(r" negative edge weights? ", text)
    )
    idf, avgdl = _bm25_for(entries)
    q_stems = list(dict.fromkeys(_content_stems(text)))
    q_dev_trigrams = _char_trigrams(text)
    q_fuzzy_candidates = [
        _normalize_spelling(t)
        for t in unique
        if t.isascii() and t.isalpha() and len(t) >= 6
        and t not in _STOPWORDS and t not in _ALL_SHARED
        and t not in _ALL_UNSUPPORTED and t not in _NEGATE
        and t not in _GENERIC_TERMS
        and t.casefold() not in _UNIT_WORDS
    ]
    k1, b = 1.2, 0.75
    results = []
    for entry in entries:
        card = entry.card
        domain, concept = card["domain"], card["concept"]
        if dijkstra_constraint and concept == "weight":
            continue
        if any(contains(text, phrase) for phrase in _UNSUPPORTED.get(concept, ())):
            continue
        if concept == "weight" and units & {"kg", "N"}:
            continue
        if negative & _DOMAIN_TERMS[domain] and domain not in domains:
            continue

        strength = _strength(entry, text, raw, unique)
        # Recognize one observed truncation in an explicitly calculus query.
        if concept == "derivative" and "calculus" in domains and "derivativ" in unique:
            strength = max(strength, 3)
        # Positive domain gating for highly polysemous single-word aliases in
        # multi-word queries: bare "resistance", "current", or "limit" must carry
        # independent domain/unit evidence (or an explicit domain override) instead
        # of forcing an unrelated STEM card on everyday or physics questions.
        poly = _POLYSEMOUS_SINGLES.get(concept)
        if poly and strength == 3 and len(tokens) > 1:
            non_poly_hit = any(
                a not in poly and contains(text, a) for a in entry.aliases
            ) or any(p.search(raw) for p in entry.symbols)
            if not non_poly_hit:
                self_clues = _SELF_CLUES.get(domain, frozenset())
                other_ctx = bool(
                    (context_tokens & (_DOMAIN_TERMS[domain] - self_clues))
                    or any(contains(text, p) for p in _PHRASE_CLUES.get(domain, ()))
                )
                unit_hit = bool(entry.units & units) or (
                    domain == "circuits" and bool(units & {"Ω", "kΩ", "V", "mV", "A", "mA", "μA", "C", "s"})
                )
                if not (other_ctx or unit_hit or explicit == domain):
                    continue
        if focus and concept != focus[1] and strength <= 3:
            continue
        # Explicit selection supersedes implicit context on a shared term.
        # Unsupported meanings, negated domains and unit conflicts still veto.
        explicit_shared = domain == explicit and bool(unique & entry.shared)
        if strength == 1 and domains and domain not in domains and not units and not explicit_shared:
            continue
        overlap = len(unique & entry.keywords)
        # Lightweight BM25 over field-weighted stemmed terms (plus tiny Devanagari trigram boost).
        bm25_score = 0.0
        bm25_hits = 0
        dl_norm = k1 * (1.0 - b + b * (entry.doc_len / avgdl))
        matched_stems = set()
        for stem in q_stems:
            tf = entry.term_counts.get(stem, 0)
            if tf:
                bm25_hits += 1
                matched_stems.add(stem)
                bm25_score += idf.get(stem, 0.0) * (tf * (k1 + 1.0)) / (tf + dl_norm)
        if q_dev_trigrams and entry.dev_trigrams:
            shared_tri = len(q_dev_trigrams & entry.dev_trigrams)
            if shared_tri >= 2:
                bm25_score += min(2.0, 0.4 * shared_tri)
        unit = bool(entry.units & units)
        if card["sense"] == "electric_power" and current_and_voltage:
            unit = True
        # Do not redirect an incompatible measurement to another concept.
        if entry.units or concept in _SHARED:
            parameters = _PARAMETER_UNITS.get(card["sense"], set())
            if (target_units and not entry.units & target_units
                    or quantity_units and not unit and not quantity_units <= parameters):
                continue
        # Bounded Damerau-Levenshtein distance-1 typo recovery on long non-ambiguous
        # alias/concept words. Skip plain inflections/plurals (same stem) and require
        # independent corroboration from *other* tokens so a single word can never
        # self-corroborate (e.g. "charges" -> "charge").
        if strength == 0 and q_fuzzy_candidates and entry.fuzzy_terms:
            fuzzy_hits = 0
            first_char_same = False
            fuzzy_stems = set()
            for qt in q_fuzzy_candidates:
                if qt in entry.fuzzy_terms:
                    continue
                q_stem = _stem_token(qt)
                for ct in entry.fuzzy_terms:
                    # Never treat plain plural/inflection suffix differences as typos.
                    if qt in (ct + "s", ct + "es", ct + "d", ct + "ed") or ct in (qt + "s", qt + "es"):
                        break
                    if _is_osa_distance_one(qt, ct):
                        if len(qt) == len(ct) and qt[0] != ct[0] and qt[1:] == ct[1:]:
                            if domain in domains:
                                fuzzy_hits += 1
                                fuzzy_stems.add(q_stem)
                        else:
                            fuzzy_hits += 1
                            first_char_same = True
                            fuzzy_stems.add(q_stem)
                        break
            other_bm25 = len(matched_stems - fuzzy_stems)
            other_kw = len({w for w in (unique & entry.keywords) if _stem_token(w) not in fuzzy_stems})
            if fuzzy_hits and (fuzzy_hits >= 2 or domain in domains
                               or (first_char_same and (other_kw >= 1 or other_bm25 >= 1))):
                strength = 3
        excluded = any(contains(text, phrase) for phrase in entry.exclusions)
        # In a comparison the other named domain is a proposed alternative.
        # Preserve both choices instead of each one excluding the other.
        if explicit_shared or compare and len(domains) > 1 and domain in domains and concept in _SHARED:
            excluded = False
        if versus and (strength >= 3 or (len(domains) > 1 and domain in domains and concept in _SHARED and strength >= 1)):
            strength = max(strength, 5)
            excluded = False
        results.append(Evidence(
            card, strength, domain in domains, unit, excluded, overlap,
            bm25_score, bm25_hits, versus,
        ))
    return False, results

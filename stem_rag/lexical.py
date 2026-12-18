"""Offline phrase, symbol and unit evidence from the public card vocabulary."""

import re
import unicodedata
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
    "node": ("lymph", "node js", "nodejs", "dom node", "blockchain", "network server", "लसीका"),
    "sample": ("blood", "urine", "tissue", "perfume", "blood sample", "soil"),
    "weight": ("mass", "gravity", "physical", "body", "kilograms", "newtons", "वस्तुमान",
               "द्रव्यमान", "किलोग्राम", "human", "person", "object", "weighing"),
    "power": ("political", "politics", "government", "superpower", "purchasing power"),
    "bias": ("social", "racial", "gender", "cognitive", "confirmation bias", "media"),
    "gradient": ("css", "color", "colour", "road gradient", "pressure gradient", "temperature gradient"),
    "current": ("ocean", "river", "current affairs", "current date", "current time", "current events",
                "current account", "current news", "current location", "current president",
                "current weather", "current year", "current month", "current price",
                "current version", "current status", "current situation", "current trend",
                "current temperature"),
    "limit": ("speed limit", "credit limit", "age limit", "time limit"),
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
    return Entry(
        card, frozenset(aliases - shared), frozenset(shared), symbols, relations,
        frozenset(map(normalize, card["units"])), tuple(map(words, card["exclusions"])),
        frozenset(w for w in definitions.split() if len(w) >= 5),
    )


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
        if focus and concept != focus[1] and strength <= 3:
            continue
        # Explicit selection supersedes implicit context on a shared term.
        # Unsupported meanings, negated domains and unit conflicts still veto.
        explicit_shared = domain == explicit and bool(unique & entry.shared)
        if strength == 1 and domains and domain not in domains and not units and not explicit_shared:
            continue
        overlap = len(unique & entry.keywords)
        unit = bool(entry.units & units)
        if card["sense"] == "electric_power" and current_and_voltage:
            unit = True
        # Do not redirect an incompatible measurement to another concept.
        if entry.units or concept in _SHARED:
            parameters = _PARAMETER_UNITS.get(card["sense"], set())
            if (target_units and not entry.units & target_units
                    or quantity_units and not unit and not quantity_units <= parameters):
                continue
        excluded = any(contains(text, phrase) for phrase in entry.exclusions)
        # In a comparison the other named domain is a proposed alternative.
        # Preserve both choices instead of each one excluding the other.
        if explicit_shared or compare and len(domains) > 1 and domain in domains and concept in _SHARED:
            excluded = False
        if versus and (strength >= 3 or (len(domains) > 1 and domain in domains and concept in _SHARED and strength >= 1)):
            strength = max(strength, 5)
            excluded = False
        results.append(Evidence(card, strength, domain in domains, unit, excluded, overlap))
    return False, results

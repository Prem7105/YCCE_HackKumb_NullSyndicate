"""Small concept lexicon supplementing the router. Never rewrite learner text with it."""
import re

# Roots are deliberately limited to Devanagari inflections. Roman tokens require word boundaries.
TOPICS = {
    "physics": """
    motion projectile trajectories swing bounce spin kinetic dynamics momentum inertia torque buoyancy
    acceleration resonance pendulum elasticity refraction reflection diffraction optics scattering tides
    expansion contraction boiling conduction convection radiation insulation evaporation condensation
    thermodynamics vibration acoustics amplitude wavelength lens lenses mirror microwave magnetism
    electrostatics pitch gravity gravitation mass waves friction lever equilibrium
    prakash dhwani dhvani awaaz aawaj aavaj gati gurutva gurutvakarshan bal dabav daab urja ushma
    roshni veg chumbak ghanata gharshan tarang kiran grahan
    ध्वनि ध्वनी आवाज ऊष्मा ऊर्ज उष्णता किरण दाब गुरुत्वाकर्षण चुंबक चुम्बक घर्षण घनता त्वरण
    अपवर्तन परावर्तन लेंस भिंग कंपन कंपने ध्वनिलहरी लहर तरंग चाप लोलक लंबक
    """,
    "life": """
    plant leaves roots stomata transpiration photosynthesis digestion immunity immune hormones muscles
    tissues organ adaptation circulatory bacteria fungi evolution ecology habitats pollination germination
    microbes viruses infection metabolism proteins vaccine vaccines nervous reproductive nutrition
    chloroplast nucleus blood breathing lungs brain foodchain respiration skeleton membranes membrane perspiration sweating sweat digestion
    paudhe paudha paudhon vruksh zad zade zadanchi jhad jhade pan paan rakt raktat raktacha raktatil khoon saans shwas sharir pasina gham
    शरीर रक्त हृदय पचन श्वास फेफड़ झाड वृक्ष जड़ पाने पत्त वनस्पत रोग संक्रमण पाचन प्रतिरक्षा
    """,
    "matter": """
    chemical molecular physical elements bonding metals ions solution mixture oxidation reduction catalysis filtration distillation purification desalination yeast
    combustion fermentation rust corrosion molecule compounds acid base sugar salt soap bubbles
    baking melting freezing solubility water vapor vapour periodic isotope electrons protons neutrons
    reactants products boiling enzyme catalyst crystallization polymer
    pani paani panyache paanyache jal bashpibhavan baraf barf loha lohe lohand jang anu paramanu anuchi rasayan
    पानी पाण जलचक्र जल बर्फ आंबत दही किण्वन बाष्पीकरण बाष्पीभवन अणू अणु रासायनिक रसायन लोह इलेक्ट्रॉन आम्ल धातू
    """,
    "earth": """
    astronomy spaceflight planet moon earth eclipse sun sky rainbow thunder lightning monsoon rainfall
    climate ocean earthquake tides cloud clouds volcano orbit satellites satellite rocks fossil seasons
    dharti pruthvi prithvi surya chand chandra paus paaus barish badal akash aakash
    बादल पृथ्वी ग्रह आकाश सूर्य चंद्र चाँद पाऊस भूकंप खगोल चंद्रमा
    """,
    "engineering": """
    refrigerator fridge freezer oven thermostat dynamo generator motors motor engines amplifier
    sarkit transistor diode resistor capacitor led solar panels windmill turbine gears bridges bridge dam
    machines electricity pressure cooker hydraulic pump pumps switch sensor refrigeration coolant
    compressors compressor electromagnetic elevator brake brakes gearbox crane wheel pulley rocket
    aerodynamics aircraft airplanes drone robots robot feedback electronic semiconductor signal wavelength
    sampling undersampling oversampling aliasing nyquist frequencies waveforms harmonics modulation
    सैंपलिंग सॅम्पलिंग वारंवारिता आवृत्तियाँ संकेतक तरंगदैर्घ्य प्रतिचयन अनुनाद तरंगलांबी
    charging charger batteries frequency voltage resistance electric lightning circuit circuits
    bijli bijali vidyut vidyutpravah pravah pankha bulb taar
    बिजली वीज विजे डायोड सर्किट विद्युत धातु यंत्र पंख बांध पूल पुल मशीन परिपथ धारा प्रवाह
    """,
    "math": """
    fraction decimal percent percentage geometry area perimeter radius diameter circumference algebra
    exponent quadratic polynomial factor factorial ratio proportion average averages arithmetic
    standard deviation distribution variance expectation mean median mode sample random bayes statistics
    likelihood combinatorics permutations combinations regression correlation statistical
    coefficient coefficients monomial binomial denominator numerator asymptote gradient
    derivatives integrals eigenvalues eigenvectors parabola logarithms factorization factorisation
    inequalities binomials proportionality percentile covariance histogram bayesian posterior
    आव्यूह बहुपद गुणांक अवकलज अवकल व्युत्पन्न कलन ढाल विचरण माध्यिका अनुपात गुणोत्तर
    चलराशी चलराशि आलेख त्रिज्या परिमिती परिमाप घातांक छेदक भाजक भाज्य
    derivative integral slope tangent limits differentiation integration sine cosine square cube
    modulus theorem sum subtraction addition multiply divide division function logarithm primes
    vectors vector probability angles radians equations numbers ellipse euclidean series sequence
    ganit ganith ghatank kshetrafal apurnank apurnaank ausat sarasari sambhavna sambhavana trikon varg
    गणित अपूर्णांक त्रिभुज कोण जटिलता सदिश फलन समाकल त्रिकोण वर्तुळ क्षेत्रफळ क्षेत्रफल प्रायिकता संभाव्यता संभावना
    सरासरी औसत नमूना नमुना प्रतिदर्श सांख्यिकी प्रतिशत संख्या आकडेवारी समीकरण वर्गमूळ
    """,
    "computing": """
    blockchain machinelearning cloud computing voting cybersecurity malware antivirus authentication
    firewall encryption decryption algorithms algorithm pseudocode flowchart diagramming sorting queue
    recursion recursive iteration compiler interpreter runtime variable cache storage disk compression
    filetype binary digital data database indexing schema programming python javascript typescript
    programming sorting complexity compiler debugging datasets neural learning bias classification
    regression clustering robotics spam wifi bluetooth internet protocol bandwidth packets injection
    sanganak sanganakachi taknik tantradyan
    overfitting underfitting backpropagation classifier classifiers convolution embeddings
    ओवरफिट ओव्हरफिट अंडरफिट डेटासेट न्यूरल न्यूरॉन प्रोग्रामिंग प्रशिक्षणसंच
    ग्राफ लॉस मॉडेल संगणक कंप्यूटर कम्प्यूटर अल्गोरिदम संगणकीय तंत्रज्ञान सॉफ्टवेयर
    """
}
# These words commonly have a nontechnical sense. Require context or qualified phrases.
POLYSEMOUS = set("pitch pan led switch base products panels feedback standard mode sample mean voting learning "
                 "bias storage filetype electric digital function data spaceflight injection series solution "
                 "physical cloud water leaves roots plant blood muscles training bridge bridges orbit".split())
WORDS = {t: name for name, vocabulary in TOPICS.items() for t in vocabulary.split()
         if t.isascii() and t not in POLYSEMOUS}
INDIC = [(t, name) for name, vocabulary in TOPICS.items() for t in vocabulary.split() if not t.isascii()]
PHRASE = re.compile(
    r"\b(?:water cycle|water vapou?r|cloud computing|operating system|playing cards probability|"
    r"model (?:ka |के )?(?:bias|wajan|weight)|loss (?:ka )?gradient|feature weights?|[a-z]_[a-z]|regulari[sz]ation|"
    r"electronic voting|machine learning|deep learning|ai safety|prompt injection|digital signal|"
    r"data structures?|data science|foreign key|network security|electrical? (?:power|current)|"
    r"electric (?:charge|field)|time complexity|food (?:chain|web)|linear regression|"
    r"led (?:light|bulb|glow|lamp)|light emitting diode|solar (?:energy|panel)|pressure cooker|sound waves?|standard deviation|normal distribution|"
    r"digital (?:samples?|audio|signals?)|(?:bread|dough) (?:rise|rises|expand)|(?:brakes?|breaks?) (?:stop|slow)|"
    r"charge carriers?|voltage drop|time series|seat belts?|mean value|sample size)\b|जल चक्र"
)
ASR = {
    "buy nary": "binary", "binary serch": "binary search", "new ton": "newton",
    "ohms low": "ohm law", "re frigerator": "refrigerator", "photo synthesis": "photosynthesis",
    "die ode": "diode", "at om": "atom", "a gain": "again", "die a gram": "diagram",
    "pie thon": "python", "semi conductor": "semiconductor", "java script": "javascript",
    "el ee dee": "led", "a ray sort": "array sort", "currant": "current",
    "watt is": "what is", "egg zample": "example", "current see": "currency",
}
REPAIRS = re.compile(r"\b(?:" + "|".join(map(re.escape, ASR)) + r")\b")


def concept(text):
    for token in re.findall("[a-z]+", text):
        if token in WORDS:
            return WORDS[token]
    if not text.isascii():
        for root, name in INDIC:
            if root in text:
                return name
    if PHRASE.search(text) or paired_evidence(text):
        return "stem"
    return None


# Require complementary evidence for words also used in everyday conversation.
QUANTITY = re.compile(r"\b(?:functions?|curves?|variables?|quantit(?:y|ies)|values?|f\(x\))(?=\W|$)|"
                      r"मान |मूल्य|किंमत|राशी|राशि|परिमाण")
CHANGE = re.compile(r"\b(?:rate of change|chang(?:es?|ing)|varies|varying|instantaneous|steepness)\b|"
                    r"बदल|परिवर्तन|वाढत|घटत|कमी होत|वृद्धि")
INFERENCE = re.compile(r"\b(?:prior|beliefs?|odds|chances?|probabilities)\b|विश्वास|पूर्वानुमान")
OBSERVATION = re.compile(r"\b(?:evidence|observations?|conditional|observed|updat(?:e|ing|ed))\b|साक्ष्य|पुरावा|प्रमाण मिलने")
MODEL = re.compile(r"\b(?:models?|training|validation)\b|मॉड(?:े)?ल|प्रशिक्षण|ट्रेनिंग")
TRAIN = re.compile(r"\b(?:dataset|data|accuracy|weights?|epochs?|features?|labels?)\b|डेटा|डाटा|अचूकता|सटीकता|लेबल|वेट्स")


def paired_evidence(text):
    return ((QUANTITY.search(text) and CHANGE.search(text))
            or (INFERENCE.search(text) and OBSERVATION.search(text))
            or (MODEL.search(text) and TRAIN.search(text)))


# A small closed vocabulary. Index single deletions once. A shared deletion alone
# is insufficient for equal lengths, so verify substitution or adjacent swap.
SPELL = frozenset("""
    polynomial coefficient denominator numerator logarithm quadratic derivative integral
    probability variance calculus permutation theorem fraction equation geometry arithmetic
    frequency sampling amplitude resistance voltage transistor capacitor wavelength
    acceleration velocity momentum gravity friction density diffusion membrane metabolism
    respiration photosynthesis chlorophyll molecule neutron chemistry recursion algorithm
    compiler variable database function classifier convolution regression
""".split())
DELETED = {}
for word in sorted(SPELL):
    for i in range(len(word)):
        DELETED.setdefault(word[:i] + word[i+1:], set()).add(word)


def _near(word):
    if word in SPELL or word in DELETED:
        return True
    for i in range(len(word)):
        short = word[:i] + word[i+1:]
        if short in SPELL:
            return True
        for term in DELETED.get(short, ()):
            if term[:i] == word[:i] and term[i+1:] == word[i+1:]:
                return True
        if i and word[:i-1] + word[i] + word[i-1] + word[i+1:] in SPELL:
            return True
    return False


def spelling_evidence(text):
    if len(text) > 256:
        return False
    # Only whole long tokens, never a substring of a name, URL or identifier.
    candidates = re.findall(r"\b[a-z]{7,17}\b", text)
    return any(_near(t) for t in candidates[:6] if t not in POLYSEMOUS)


# Only join speech fragments into known long STEM terms. Never modify code or the
# transcript that goes to retrieval, the student or the model.
LONG_TERMS = {word for word in WORDS if len(word) >= 6} | {"example", "diagram", "resistance"} | SPELL


def repair_fragments(text):
    tokens = text.split()
    if len(tokens) > 96 or not any(len(word) <= 4 for word in tokens):
        return text
    parts = []
    i = 0
    while i < len(tokens):
        if tokens[i].isascii() and tokens[i].isalpha():
            for size in (3, 2):
                joined = "".join(tokens[i:i+size])
                if i+size <= len(tokens) and joined in LONG_TERMS:
                    parts.append(joined)
                    i += size
                    break
            else:
                parts.append(tokens[i])
                i += 1
        else:
            parts.append(tokens[i])
            i += 1
    return " ".join(parts)

# Optional read-only vocabulary at process startup. Build a small, bounded index.
# No card text, model, retrieval API, learner content or per-turn disk access.
def _words(text):
    return re.findall(r"[\w\u0900-\u0963\u0970-\u097f]+", text.casefold())


def _load_aliases():
    try:
        from stem_rag.schema import load_cards, CANONICAL_DOMAINS
        index = {}
        for card in load_cards()[:256]:
            domain = card["domain"]
            if domain not in CANONICAL_DOMAINS:
                continue
            for group in card["aliases"].values():
                for value in group[:32]:
                    words = tuple(_words(value))
                    if not 1 <= len(words) <= 5 or len(value) > 96:
                        continue
                    if len(words) == 1 and (len(words[0]) < 3 or words[0] in {
                        "limit", "current", "resistance", "junction", "power", "bias", "weight", "sample"
                    }):
                        continue
                    index[words] = domain if index.get(words, domain) == domain else "stem"
        return index
    except (ImportError, OSError, ValueError, KeyError, AttributeError, TypeError):
        return {}


ALIASES = _load_aliases()


def reviewed_domain(text):
    if not ALIASES:
        return ""
    words = _words(text)[:96]
    for i in range(len(words)):
        for size in range(min(5, len(words)-i), 0, -1):
            domain = ALIASES.get(tuple(words[i:i+size]))
            if domain:
                return domain
    return ""

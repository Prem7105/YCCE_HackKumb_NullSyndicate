"""Explicit local controls for English, Hindi, Marathi, and mixed speech."""
import re
import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Intent:
    intent: str
    confidence: float = 1.0
    values: dict = field(default_factory=dict)


COMMANDS = {
    "hint": {"hint", "give me a hint", "hint do", "hint दे", "संकेत दो", "इशारा दे"},
    "stop": {"stop", "pause", "ruko", "ruk jao", "bas", "thamb", "थांब", "थांबा", "रुको", "बस", "रुक जाओ"},
    "repeat": {"repeat", "say that again", "repeat that", "dobara bolo", "punha sang", "दोबारा बोलो", "फिर से बोलो", "पुन्हा सांग", "पुन्हा सांगा"},
    "slow": {"slowly explain", "explain slowly", "slow down", "dheere bolo", "halu sang", "धीरे समझाओ", "धीरे बोलो", "हळू सांग", "हळू सांगा"},
    "previous": {"previous step", "go back one step", "pichla step", "पिछला step", "मागची पायरी", "मागचा step"},
    "next": {"next step", "agla step", "अगला step", "पुढचा step", "पुढची पायरी"},
    "resume": {"continue", "resume", "continue explaining", "aage bolo", "आगे बोलो", "पुढे सांग", "पुढे चालू ठेवा"},
    "formula": {"show formula", "show the formula", "show previous formula", "formula dikhao", "formula दिखाओ", "सूत्र दाखव", "formula दाखव"},
    "bookmark": {"bookmark this", "save this step", "हे जतन कर", "इसे bookmark करो"},
    "doubt": {"save this doubt", "park this doubt", "doubt save karo", "हा doubt जतन कर"},
    "notes": {"generate notes", "show notes", "make notes", "notes banao", "notes बनाओ", "नोट्स तयार कर"},
    "viva": {"start viva", "viva shuru karo", "viva शुरू करो", "viva सुरू कर"},
    "tutor": {"end viva", "stop viva", "viva band karo", "viva बंद करो", "viva बंद कर"},
    "revision": {"start revision", "revision shuru karo", "revision सुरू कर", "revision शुरू करो"},
    "teach_back": {"teach back", "start teach back", "let me explain", "मी समजावून सांगतो", "मुझे समझाने दो"},
    "reset": {"reset session", "start over", "session reset karo", "session reset करो", "session रीसेट कर"},
    "midpoint": {"explain midpoint", "why midpoint", "why mid", "how did you get mid", "mid kaise nikala", "mid कैसे निकाला", "mid कसा काढला", "midpoint कसा काढला"},
}
MODE_COMMANDS = {"viva", "tutor", "revision", "teach_back"}
ACTIONS = {phrase: name for name, phrases in COMMANDS.items() for phrase in phrases}
LANGUAGES = {
    "hindi": "hi-IN", "हिंदी": "hi-IN", "हिन्दी": "hi-IN", "marathi": "mr-IN",
    "मराठी": "mr-IN", "english": "en-IN", "अंग्रेजी": "en-IN", "इंग्रजी": "en-IN",
    "auto": "auto",
}
PROGRAMMING_LANGUAGES = ("python", "javascript", "typescript", "java", "c++", "c#")


def programming_language(text):
    names = "|".join(re.escape(name) for name in PROGRAMMING_LANGUAGES)
    direct = normalize(text)
    matches = list(re.finditer(rf"(?<!\w)({names})(?![\w+#])", direct))
    c_match = re.search(r"\b(?:in|to|into|using|language)\s+c\b", direct)
    if c_match:
        matches.append(c_match)
    if not matches:
        return None
    latest = max(matches, key=lambda match: match.start())
    return "c" if re.search(r"\bc\s*$", latest.group(0)) else latest.group(1)


VARIABLES = {
    "current": "I", "करंट": "I", "धारा": "I", "प्रवाह": "I", "i": "I",
    "resistance": "R", "प्रतिरोध": "R", "रोध": "R", "रेझिस्टन्स": "R", "r": "R",
    "voltage": "V", "वोल्टेज": "V", "व्होल्टेज": "V", "विभव": "V", "v": "V",
}
FACTORS = {
    "half": 0.5, "halve": 0.5, "aadha": 0.5, "अर्धा": 0.5, "अर्धे": 0.5,
    "आधा": 0.5, "double": 2.0, "dugna": 2.0, "दोगुना": 2.0, "दुप्पट": 2.0,
    "triple": 3.0, "तिगुना": 3.0, "तिप्पट": 3.0,
}
NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
END = r"(?:\s+(?:kar do|kar diya|karo|kara|hai|ahe|केला तर|कर दो|करो|करा|कर|है|आहे|ठेवा))?"
UNIT_WORD = r"[a-zωµμ°%\u0900-\u097f]+(?:/[a-z]+(?:\^[23])?)?"
UNITS = rf"{UNIT_WORD}(?:\s+{UNIT_WORD}){{0,2}}"
FACTOR = "|".join(FACTORS)
CARDINALS = {
    "एक": 1, "दो": 2, "दोन": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "पाच": 5,
    "छह": 6, "सहा": 6, "सात": 7, "आठ": 8, "नौ": 9, "नऊ": 9, "दस": 10, "दहा": 10,
    "बीस": 20, "वीस": 20, "पचास": 50, "पन्नास": 50, "पांच सौ": 500, "पाँच सौ": 500, "पाचशे": 500,
}
SPOKEN_NUMBER = NUMBER + "|" + "|".join(sorted(CARDINALS, key=len, reverse=True))


def numeric_value(text: str) -> float:
    return float(CARDINALS[text]) if text in CARDINALS else float(text)


def normalize(text: str, *, preserve_case: bool = False) -> str:
    text = unicodedata.normalize("NFKC", text).replace("−", "-")
    text = " ".join(text.split()).strip(" ,।!?;:")
    return text if preserve_case else text.casefold()


def topic_navigation(text):
    """Require a lesson command rather than a domain mentioned in an answer."""
    direct = normalize(text)
    english_or_scripted = re.match(
        r"^(?:(?:please )?(?:return to|go back to|back to|switch to|switch back to|change topic to|"
        r"move to|(?:open|select) (?:the |topic |lesson )|next topic|"
        r"now (?:explain|teach|show|solve|tell me about)|new topic)\b"
        r"|(?:\u0905\u092c|\u0906\u0924\u093e)\s+.+(?:\u0938\u092e\u091d\u093e\u0913|\u0938\u092e\u091d\u093e\u0907\u090f|\u092c\u0924\u093e\u0913|\u092c\u0924\u093e\u0907\u090f|\u0938\u092e\u091c\u093e\u0935\u0942\u0928\s+\u0938\u093e\u0902\u0917(?:\u093e)?|\u0938\u093e\u0902\u0917(?:\u093e)?|explain|teach|show)(?:[ .!?]|$))",
        direct,
    )
    romanized = re.match(
        r"^(?:ab|ata|aata)\s+.+\s+(?:samjhao|samjha[o]?|samjha(?:iye|aiye)|"
        r"samjawa|samja|samjun\s+sanga|sanga|sang|batao|bataiye|shikva|shikav)[.!?]*$",
        direct,
    )
    return bool(english_or_scripted or romanized)


def new_academic_question(text):
    direct = normalize(text)
    return topic_navigation(text) or bool(re.match(
        r"^(?:explain|teach|tell me about|calculate|solve|differentiate|integrate|"
        r"what (?:is|are|causes)|why (?:is|does|do)|how (?:is|does|do|can))\s+\S", direct,
    ))


def classify(text: str, variables: tuple[str, ...] = (), *, mode: str = "tutor") -> Intent:
    original = normalize(text, preserve_case=True)
    text = original.casefold()
    known = {name.casefold(): name for name in variables}
    aliases = {alias: known.get(symbol.casefold(), symbol) for alias, symbol in VARIABLES.items()}
    aliases.update(known)
    variable_names = "|".join(re.escape(name) for name in sorted(aliases, key=len, reverse=True))
    direct = text.rstrip(".")
    if re.fullmatch(r"i (?:don't|do not)(?: (?:understand|speak|want))? (?:hindi|marathi|english)", direct):
        return Intent('clarify', .5, {'reason':'language'})
    if direct in {'tell','till','um','uh'}:
        return Intent('clarify', .5, {'reason':'incomplete'})
    if direct in {"ok", "okay", "theek", "thik", "theek hai", "barobar", "ho barobar",
                  "\u0920\u0940\u0915", "\u0920\u0940\u0915 \u0939\u0948", "\u092c\u0930\u094b\u092c\u0930"}:
        return Intent("acknowledge")
    if mode == 'tutor':
        mixed_example = re.fullmatch(
            r"(marathit|hindi mein|\u092e\u0930\u093e\u0920\u0940\u0924|\u0939\u093f\u0902\u0926\u0940 \u092e\u0947\u0902) "
            r"(?:(?:numerical|\u0938\u093e\u0902\u0916\u094d\u092f\u093f\u0915) )?(?:example|udaharana?|\u0909\u0926\u093e\u0939\u0930\u0923) "
            r"(?:dya|do|de|dijiye|\u0926\u094d\u092f\u093e|\u0926\u094b|\u0926\u0940\u091c\u093f\u090f)", direct,
        )
        if mixed_example:
            language = "mr-IN" if mixed_example[1] in {"marathit", "\u092e\u0930\u093e\u0920\u0940\u0924"} else "hi-IN"
            request = ("Give a concrete numerical example with quantities and result"
                       if "numerical" in direct or "\u0938\u093e\u0902\u0916\u094d\u092f\u093f\u0915" in direct
                       else "Give a concrete example")
            return Intent("followup", values={"request": request, "language": language})
        implementation = re.fullmatch(
            r"(?:write it in|change it to|convert it (?:to|into)|(?:give|show|write)(?: me)?(?: the)?) "
            r"(python|javascript|java|c\+\+)(?: code)?", direct,
        )
        if implementation:
            return Intent("followup", values={"request": f"Show the full code in {implementation[1]}"})
        if direct in {"show its implementation", "show me its implementation"}:
            return Intent("followup", values={"request": "Show the full implementation"})
        complexity = re.fullmatch(r"(?:give|explain|what is)(?: me)?(?: the| its)? (time|space) complexity", direct)
        if complexity:
            return Intent("followup", values={"request": f"Explain its {complexity[1]} complexity",
                                              "prose": True, "code_detail": complexity[1]})
        if direct in {"dry run this", "dry run it", "dry run the algorithm", "dry run the same algorithm"}:
            return Intent("followup", values={"request": "Dry run the displayed algorithm with a concrete example",
                                              "prose": True, "code_detail": "dry_run"})
        line = re.fullmatch(r'(?:what happens (?:on|at)|explain|show) line (\d+)', direct)
        if line:
            return Intent('code_explain', values={'line': int(line[1])})
        if direct in {'explain it line by line', 'explain line by line', 'explain this code line by line', 'can you explain me line to line', 'can you explain it line by line', 'explain it line to line'}:
            return Intent('code_explain')
        code = re.fullmatch(r'(?:give|show|write|provide)(?: me)?(?: the)?(?: full)? code(?: in (python|javascript|java|c\+\+))?', direct)
        if code:
            return Intent('followup', values={'request': original})
        example = re.fullmatch(
            r"(?:now )?(?:give|show|view)(?: me)?(?: a| an| another)? "
            r"(?:(numerical|practical) )?example(?: in (english|hindi|marathi))?", direct,
        )
        if example:
            request = {"numerical": "Give a concrete numerical example with quantities and result",
                       "practical": "Give a practical example grounded in a real application"}.get(
                           example[1], "Give a concrete example, not just a definition")
            values = {"request": request}
            if example[2]:
                values["language"] = LANGUAGES[example[2]]
            return Intent("followup", values=values)
        steps = re.fullmatch(r"(?:explain|show) (?:the )?(?:calculation|answer)"
                             r"(?: step by step)?(?: in (english|hindi|marathi))?", direct)
        if steps:
            return Intent("calculation_steps", values={"language": LANGUAGES.get(steps[1])})
        simple = re.fullmatch(r"(?:explain (?:it|that)|say it) in simple (english|hindi|marathi)", direct)
        if simple:
            return Intent("language", values={"value": LANGUAGES[simple[1]], "explain": True, "simple": True})
    if mode == 'tutor' and direct in {'in python', 'python में', 'python मध्ये'}:
        return Intent('followup', values={'request': 'Show the full Python code for this topic'})
    if direct in {"and", "आणि", "और", "tell me about", "what is", "explain me", "click"}:
        return Intent("clarify", 0.5, {"reason": "incomplete"})
    if mode == 'tutor' and direct in {
        'same question', 'the same question', 'answer the same question',
        'explain again', 'sorry explain', 'please explain', 'explain it',
        'तोच प्रश्न', 'पुन्हा समजावून सांग', 'वही सवाल', 'फिर समझाओ',
    }:
        return Intent('reexplain')
    if mode == 'tutor' and direct in {'with example', 'with an example', 'give an example', 'give me an example', 'example please', 'example do', 'उदाहरण दो', 'उदाहरण द्या', 'example 2 numerical', 'another numerical example', 'code dijiye', 'show the code', 'code please'}:
        return Intent('followup', values={'request': original})
    if direct == "return to previous code":
        return Intent("restore_code")
    translation = re.fullmatch(r"translate (?:it|that|this|the last answer) (?:to|into) (english|hindi|marathi)", direct)
    if translation:
        return Intent("translate_once", values={"value": LANGUAGES[translation[1]]})
    if direct in {"automatic language", "auto language", "use automatic language", "switch back to auto"}:
        return Intent("language", values={"value": "auto"})
    short_language = re.fullmatch(r'(?:in|explain in|say it in|answer in)\s+(.+)', direct)
    if short_language and short_language[1] in LANGUAGES:
        return Intent('language', values={'value': LANGUAGES[short_language[1]], 'explain': True})
    if re.fullmatch(r"(?:मला\s+)?मराठी(?:मध्ये|त)?\s+(?:explain\s+कर|समजावून\s+सांग(?:ा)?|सांग(?:ा)?)", direct) or re.fullmatch(
        r"(?:mala\s+)?marathi(?:t|madhe|\s+madhe)?\s+(?:sang|sanga|song|explain\s+kar)", direct
    ):
        return Intent("language", values={"value": "mr-IN", "explain": True})
    if mode == "viva" and direct in {"next question", "another question", "अगला सवाल", "पुढचा प्रश्न"}:
        return Intent("next")
    action = ACTIONS.get(direct)
    if action:
        if action in MODE_COMMANDS:
            return Intent("mode", values={"value": action})
        return Intent(action)
    # A stop word before a question leaves that question intact.
    stripped = re.sub(r"^(?:ruko|thamb|stop|रुको|थांब)[ ,]+", "", direct)
    if stripped in COMMANDS["midpoint"]:
        return Intent("midpoint")

    language = re.fullmatch(
        r"(?:switch(?: language)? to |change language to |speak |reply in )(.+)"
        r"|(.+?)(?: mein bolo| mein bataiye| mein batao| madhe sang| में बोलो| में बताइए| मध्ये सांग| मध्ये सांगा)", direct,
    )
    if language:
        name = next(value for value in language.groups() if value is not None)
        if name in LANGUAGES:
            return Intent("language", values={"value": LANGUAGES[name]})
        return Intent("clarify", 0.5, {"reason": "language"})

    factor = re.fullmatch(rf"(?:make\s+)?(?P<name>{variable_names})\s+(?P<factor>{FACTOR}){END}", direct)
    if not factor:
        factor = re.fullmatch(rf"(?P<factor>{FACTOR})\s+(?:the\s+)?(?P<name>{variable_names}){END}", direct)
    if factor:
        return Intent("modify_variable", values={
            "variable": aliases[factor["name"]], "operation": "multiply", "factor": FACTORS[factor["factor"]],
        })
    if re.fullmatch(rf"(?:make )?(?:(?:{FACTOR}) it|it (?:{FACTOR})){END}", direct):
        return Intent("clarify", 0.5, {"reason": "variable"})
    value = re.fullmatch(
        rf"(?:(?:set|change|make)\s+(?:the\s+)?)?(?P<name>{variable_names}|target)\s*"
        rf"(?:=\s*|(?:to|is)\s+)?(?P<value>{SPOKEN_NUMBER}){END}(?:\.)?", text,
    )
    if not value:
        value = re.fullmatch(
            rf"(?:(?:set|change|make)\s+(?:the\s+)?)?(?P<name>{variable_names})\s*"
            rf"(?:=\s*|(?:to|is)\s+)?(?P<value>{SPOKEN_NUMBER})\s*(?P<unit>{UNITS}?){END}(?:\.)?", original, flags=re.IGNORECASE,
        )
    if value:
        name = value["name"].casefold()
        if name == "target":
            return Intent("target", values={"target": numeric_value(value["value"])})
        return Intent("modify_variable", values={
            "variable": aliases[name], "operation": "set", "value": numeric_value(value["value"]),
            "unit": value.groupdict().get("unit"),
        })

    array = rf"\[\s*{NUMBER}(?:\s*,\s*{NUMBER}){{0,15}}\s*\]"
    search = re.fullmatch(
        rf"(?:(?P<fresh>(?:new|another|different)(?: binary search)? problem)\s*:\s*)?"
        rf"(?:(?:use|show|run) )?binary search (?:on |in )?(?P<array>{array})\s*[, ]*"
        rf"(?:for|target\s*=?)\s*(?P<target>{NUMBER})", direct,
    )
    if search:
        values = [float(item.strip()) for item in search["array"][1:-1].split(",")]
        options = {"values": values, "target": float(search["target"])}
        if search["fresh"]:
            options["new_problem"] = True
        return Intent("binary_search", values=options)
    change = re.fullmatch(rf"(?:change|set|use) (?:the )?array (?:to )?(?P<array>{array})", direct)
    if change:
        return Intent("array_edit", values={
            "values": [float(item.strip()) for item in change["array"][1:-1].split(",")],
        })
    if re.fullmatch(rf"(?:save|park) (?:this )?doubt\s*:\s*.{{1,250}}", direct):
        return Intent("doubt", values={"text": text.partition(":")[2].strip()})
    return Intent("question", confidence=0.0)


MESSAGES = {
    'code_missing': ('Code has not been created and displayed for this topic yet. Ask me to generate it again.',
                     'इस विषय का code अभी बना और दिखाया नहीं गया है। कृपया code फिर से माँगें।',
                     'या विषयाचा code अजून तयार होऊन दिसलेला नाही। कृपया code पुन्हा मागा।'),
    'code_line_missing': ('That line is not in the displayed code. Choose a visible line number.',
                          'यह line दिखाए गए code में नहीं है। दिखाई देने वाली line चुनें।',
                          'ही line दिसणाऱ्या code मध्ये नाही। दिसणारा line क्रमांक निवडा।'),
    'code_failed': ('The code response was incomplete or invalid for the requested task. Please ask for the code again.',
                    'Code का जवाब अधूरा था। कृपया code फिर से माँगें।',
                    'Code चे उत्तर अपूर्ण होते। कृपया code पुन्हा मागा।'),
    "code_time": ("The worst-case running time is {cost}.",
                  "Worst case \u092e\u0947\u0902 time complexity {cost} \u0939\u0948\u0964",
                  "Worst case \u092e\u0927\u094d\u092f\u0947 time complexity {cost} \u0906\u0939\u0947."),
    "code_space": ("The auxiliary space is {cost}.", "Extra space {cost} \u0939\u0948\u0964",
                   "Extra space {cost} \u0906\u0939\u0947."),
    "code_search_values": ("Search the sorted list 1, 3, 5, 7, 9 for target 7. ",
                           "Sorted list 1, 3, 5, 7, 9 \u092e\u0947\u0902 target 7 \u0916\u094b\u091c\u094b\u0964 ",
                           "Sorted list 1, 3, 5, 7, 9 \u092e\u0927\u094d\u092f\u0947 target 7 \u0936\u094b\u0927\u093e. "),
    "code_window": ("This example finds the largest sum of a fixed-width window.",
                    "\u092f\u0939 code fixed-width window \u0915\u093e \u0938\u092c\u0938\u0947 \u092c\u0921\u093c\u093e sum \u0928\u093f\u0915\u093e\u0932\u0924\u093e \u0939\u0948\u0964",
                    "\u0939\u093e code fixed-width window \u091a\u0940 \u0938\u0930\u094d\u0935\u093e\u0924 \u092e\u094b\u0920\u0940 \u092c\u0947\u0930\u0940\u091c \u0915\u093e\u0922\u0924\u094b."),
    "code_pair": ("This example finds two indices with the requested sum in a sorted list.",
                  "\u092f\u0939 code sorted list \u092e\u0947\u0902 target sum \u0935\u093e\u0932\u0947 \u0926\u094b indices \u0916\u094b\u091c\u0924\u093e \u0939\u0948\u0964",
                  "\u0939\u093e code sorted list \u092e\u0927\u094d\u092f\u0947 target sum \u091a\u0947 \u0926\u094b\u0928 indices \u0936\u094b\u0927\u0924\u094b."),
    "code_recursion": ("This example sums a prefix by reducing its length on each call.",
                       "\u0939\u0930 recursive call \u092e\u0947\u0902 prefix \u091b\u094b\u091f\u093e \u0939\u094b\u0924\u093e \u0939\u0948\u0964",
                       "\u092a\u094d\u0930\u0924\u094d\u092f\u0947\u0915 recursive call \u092e\u0927\u094d\u092f\u0947 prefix \u0932\u0939\u093e\u0928 \u0939\u094b\u0924\u094b."),
    'code_ready': ('The requested code is on the lesson panel. You can copy it or ask about a line.',
                   'माँगा गया code lesson panel पर है। इसे copy करें या किसी line के बारे में पूछें।',
                   'मागितलेला code lesson panel वर आहे। तो copy करा किंवा एखाद्या line बद्दल विचारा।'),
    "hint_missing": ("Start a viva question first.", "पहले एक viva सवाल शुरू करो।", "आधी एक viva प्रश्न सुरू करा।"),
    "viva_correct": ("Correct. Say next question to continue.", "सही है। अगले सवाल के लिए next step बोलो।", "बरोबर. पुढच्या प्रश्नासाठी next step म्हणा."),
    "viva_incorrect": ("Try the calculation again and check the units.", "दोबारा हिसाब लगाओ और units देखो।", "पुन्हा हिशोब करा आणि units तपासा."),
    "viva_ungraded": ("Please repeat your answer with the units where needed.", "अपना जवाब फिर से बोलो और ज़रूरी units बताओ।", "उत्तर पुन्हा सांगा आणि आवश्यक units सांगा."),
    "viva_next": ("Name a topic or say next question to continue.", "विषय बताओ या next step बोलो।", "विषय सांगा किंवा next step म्हणा."),
    "language": ("I’ll use this reply language.", "मैं इसी भाषा में जवाब दूँगा।", "मी याच भाषेत उत्तर देईन।"),
    "tutor": ("Tutor mode is active.", "अब हम ट्यूटर मोड में हैं।", "आता ट्यूटर मोड सुरू आहे।"),
    "viva": ("Viva mode is active. Which topic should we start with?", "Viva शुरू है। किस विषय से शुरू करें?", "Viva सुरू आहे. कोणत्या विषयापासून सुरू करूया?"),
    "revision": ("Which topic would you like to revise?", "किस विषय का रिवीजन करें?", "कोणत्या विषयाची उजळणी करूया?"),
    "teach_back": ("Explain the concept in your own words.", "यह बात अपने शब्दों में समझाओ।", "ही संकल्पना तुमच्या शब्दांत समजावून सांगा।"),
    "bookmark": ("I saved your bookmark.", "मैंने इसे बुकमार्क कर लिया।", "मी हा बुकमार्क जतन केला।"),
    "doubt": ("I saved your doubt for later.", "मैंने तुम्हारा सवाल बाद के लिए रख लिया।", "मी तुमची शंका नंतरसाठी जतन केली।"),
    "example_current": (
        "Suppose 5 A enters a junction and 2 A leaves through one branch. The other branch carries the difference. ",
        "\u092e\u093e\u0928\u094b junction \u092e\u0947\u0902 5 A \u0906\u0924\u093e \u0939\u0948 \u0914\u0930 \u090f\u0915 branch \u0938\u0947 2 A \u091c\u093e\u0924\u093e \u0939\u0948\u0964 \u0926\u0942\u0938\u0930\u0940 branch \u092e\u0947\u0902 \u092c\u091a\u093e current \u091c\u093e\u0924\u093e \u0939\u0948\u0964 ",
        "\u0938\u092e\u091c\u093e junction \u092e\u0927\u094d\u092f\u0947 5 A \u092f\u0947\u0924\u094b \u0906\u0923\u093f \u090f\u0915\u093e branch \u092e\u0927\u0942\u0928 2 A \u091c\u093e\u0924\u094b. \u0926\u0941\u0938\u0931\u094d\u092f\u093e branch \u092e\u0927\u0942\u0928 \u0909\u0930\u0932\u0947\u0932\u093e current \u091c\u093e\u0924\u094b. ",
    ),
    "example_voltage": (
        "Suppose a single loop has a 12 V source and a 7 V drop across the first component. The second drop is the difference. ",
        "\u092e\u093e\u0928\u094b loop \u092e\u0947\u0902 source 12 V \u0939\u0948 \u0914\u0930 \u092a\u0939\u0932\u093e voltage drop 7 V \u0939\u0948\u0964 \u0926\u0942\u0938\u0930\u093e drop \u0907\u0928\u0915\u093e \u0905\u0902\u0924\u0930 \u0939\u0948\u0964 ",
        "\u0938\u092e\u091c\u093e loop \u092e\u0927\u0940\u0932 source 12 V \u0906\u0939\u0947 \u0906\u0923\u093f \u092a\u0939\u093f\u0932\u093e voltage drop 7 V \u0906\u0939\u0947. \u0926\u0941\u0938\u0930\u093e drop \u092f\u093e\u0902\u091a\u094d\u092f\u093e\u0924\u0940\u0932 \u092b\u0930\u0915 \u0906\u0939\u0947. ",
    ),
    "clarify_context_capacity": (
        "Topic memory is full. Finish a pending question or reset the session before opening a new topic.",
        "\u0928\u092f\u093e topic \u0916\u094b\u0932\u0928\u0947 \u0938\u0947 \u092a\u0939\u0932\u0947 \u092c\u093e\u0915\u0940 \u0938\u0935\u093e\u0932 \u092a\u0942\u0930\u093e \u0915\u0930\u0947\u0902 \u092f\u093e session reset \u0915\u0930\u0947\u0902\u0964",
        "\u0928\u0935\u093e topic \u0909\u0918\u0921\u0923\u094d\u092f\u093e\u092a\u0942\u0930\u094d\u0935\u0940 \u0909\u0930\u0932\u0947\u0932\u093e \u092a\u094d\u0930\u0936\u094d\u0928 \u092a\u0942\u0930\u094d\u0923 \u0915\u0930\u093e \u0915\u093f\u0902\u0935\u093e session reset \u0915\u0930\u093e.",
    ),
    "clarify_context": ("Which topic or problem should we work on?",
                        "\u0915\u093f\u0938 \u0935\u093f\u0937\u092f \u092f\u093e \u0938\u0935\u093e\u0932 \u092a\u0930 \u0915\u093e\u092e \u0915\u0930\u0947\u0902?",
                        "\u0915\u094b\u0923\u0924\u094d\u092f\u093e \u0935\u093f\u0937\u092f\u093e\u0935\u0930 \u0915\u093f\u0902\u0935\u093e \u092a\u094d\u0930\u0936\u094d\u0928\u093e\u0935\u0930 \u0915\u093e\u092e \u0915\u0930\u093e\u092f\u091a\u0947?"),
    "clarify_language": ("Choose Hindi, Marathi, or English.", "हिंदी, मराठी या English चुनो।", "हिंदी, मराठी किंवा English निवडा।"),
    "clarify_incomplete": ("Please finish your question.", "कृपया अपना सवाल पूरा बताइए।", "कृपया तुमचा प्रश्न पूर्ण सांगा।"),
    "clarify_variable": ("Which independent quantity and unit should I change?", "कौन सी दी हुई राशि और unit बदलनी है?", "कोणते दिलेले परिमाण आणि unit बदलायचे?"),
    "math_givens": ("I have the given quantities. What should we calculate?",
                    "\u0926\u0940 \u0917\u0908 \u0930\u093e\u0936\u093f\u092f\u093e\u0901 \u092e\u093f\u0932 \u0917\u0908\u0902\u0964 \u0915\u094d\u092f\u093e \u0928\u093f\u0915\u093e\u0932\u0947\u0902?",
                    "\u0926\u093f\u0932\u0947\u0932\u0940 \u092a\u0930\u093f\u092e\u093e\u0923\u0947 \u092e\u093f\u0933\u093e\u0932\u0940. \u0915\u093e\u092f \u0915\u093e\u0922\u0942\u092f\u093e?"),
    "clarify_calculation": ("Please provide the quantities, units, and what I should calculate.", "दी हुई राशियाँ, units और क्या निकालना है, बताओ।", "दिलेली परिमाणे, units आणि काय काढायचे ते सांगा।"),
    "missing_calculation": ("Tell me the formula or quantities first.", "पहले formula या राशियाँ बताओ।", "आधी formula किंवा परिमाणे सांगा।"),
    "missing_array": ("Give me a sorted array and a target to search for.", "एक sorted array और target बताओ।", "एक sorted array आणि target सांगा।"),
    "unsorted_array": ("Give me one to sixteen values sorted in ascending order and a target.", "एक से सोलह values बढ़ते क्रम में और एक target बताओ।", "एक ते सोळा values चढत्या क्रमात आणि target सांगा।"),
    "missing_repeat": ("Which explanation should I repeat?", "कौन सा explanation दोहराऊँ?", "कोणते explanation पुन्हा सांगू?"),
}


LOCAL_RECOVERY_CODES = {
    "provider_rate_limit", "provider_timeout", "provider_disconnected", "empty_speech",
    "invalid_structured_output", "chat_truncated", "chat_blocked",
}
MESSAGES.update({
    "provider_rate_limit": (
        "The provider reached its rate limit. Wait briefly, then ask again.",
        "\u0938\u0947\u0935\u093e \u0915\u0940 \u0938\u0940\u092e\u093e \u092a\u0942\u0930\u0940 \u0939\u094b \u0917\u0908\u0964 \u0925\u094b\u0921\u093c\u0940 \u0926\u0947\u0930 \u092c\u093e\u0926 \u092b\u093f\u0930 \u092a\u0942\u091b\u094b\u0964",
        "\u0938\u0947\u0935\u0947\u091a\u0940 \u092e\u0930\u094d\u092f\u093e\u0926\u093e \u0938\u0902\u092a\u0932\u0940. \u0925\u094b\u0921\u094d\u092f\u093e \u0935\u0947\u0933\u093e\u0928\u0947 \u092a\u0941\u0928\u094d\u0939\u093e \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
    "provider_timeout": (
        "The response timed out. Ask again to continue.",
        "\u091c\u0935\u093e\u092c \u0938\u092e\u092f \u092a\u0930 \u0928\u0939\u0940\u0902 \u0906\u092f\u093e\u0964 \u092b\u093f\u0930 \u092a\u0942\u091b\u094b\u0964",
        "\u0909\u0924\u094d\u0924\u0930 \u0935\u0947\u0933\u0947\u0924 \u0906\u0932\u0947 \u0928\u093e\u0939\u0940. \u092a\u0941\u0928\u094d\u0939\u093e \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
    "provider_disconnected": (
        "The provider connection closed. You can ask again in this session.",
        "\u0938\u0947\u0935\u093e \u0915\u093e \u0938\u0902\u092a\u0930\u094d\u0915 \u091f\u0942\u091f \u0917\u092f\u093e\u0964 \u0907\u0938\u0940 session \u092e\u0947\u0902 \u092b\u093f\u0930 \u092a\u0942\u091b\u094b\u0964",
        "\u0938\u0947\u0935\u0947\u091a\u0940 \u091c\u094b\u0921\u0923\u0940 \u0924\u0941\u091f\u0932\u0940. \u092f\u093e\u091a session \u092e\u0927\u094d\u092f\u0947 \u092a\u0941\u0928\u094d\u0939\u093e \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
    "empty_speech": (
        "The speech provider returned no audio. Ask again to continue.",
        "\u0906\u0935\u093e\u091c\u093c \u0928\u0939\u0940\u0902 \u092c\u0928 \u092a\u093e\u0908\u0964 \u092b\u093f\u0930 \u092a\u0942\u091b\u094b\u0964",
        "\u0906\u0935\u093e\u091c \u0924\u092f\u093e\u0930 \u091d\u093e\u0932\u093e \u0928\u093e\u0939\u0940. \u092a\u0941\u0928\u094d\u0939\u093e \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
    "invalid_structured_output": (
        "The tutor returned incomplete or invalid structured output. Ask again.",
        "\u091c\u0935\u093e\u092c \u0905\u0927\u0942\u0930\u093e \u092f\u093e \u0917\u0932\u0924 \u0925\u093e\u0964 \u092b\u093f\u0930 \u092a\u0942\u091b\u094b\u0964",
        "\u0909\u0924\u094d\u0924\u0930 \u0905\u092a\u0942\u0930\u0947 \u0915\u093f\u0902\u0935\u093e \u091a\u0941\u0915\u0940\u091a\u0947 \u0939\u094b\u0924\u0947. \u092a\u0941\u0928\u094d\u0939\u093e \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
    "chat_truncated": (
        "The tutor reached its response limit. Ask for the remaining step.",
        "\u091c\u0935\u093e\u092c \u0915\u0940 \u0938\u0940\u092e\u093e \u092a\u0942\u0930\u0940 \u0939\u094b \u0917\u0908\u0964 \u092c\u091a\u093e \u0939\u0941\u0906 step \u092a\u0942\u091b\u094b\u0964",
        "\u0909\u0924\u094d\u0924\u0930\u093e\u091a\u0940 \u092e\u0930\u094d\u092f\u093e\u0926\u093e \u0938\u0902\u092a\u0932\u0940. \u0909\u0930\u0932\u0947\u0932\u0940 \u092a\u093e\u092f\u0930\u0940 \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
    "chat_blocked": (
        "The provider filtered the reply. Try rephrasing the question.",
        "\u0938\u0947\u0935\u093e \u0928\u0947 \u091c\u0935\u093e\u092c \u0930\u094b\u0915 \u0926\u093f\u092f\u093e\u0964 \u0938\u0935\u093e\u0932 \u092b\u093f\u0930 \u0938\u0947 \u092c\u0924\u093e\u0913\u0964",
        "\u0938\u0947\u0935\u0947\u0928\u0947 \u0909\u0924\u094d\u0924\u0930 \u0925\u093e\u0902\u092c\u0935\u0932\u0947. \u092a\u094d\u0930\u0936\u094d\u0928 \u0926\u0941\u0938\u0931\u094d\u092f\u093e \u0936\u092c\u094d\u0926\u093e\u0902\u0924 \u0935\u093f\u091a\u093e\u0930\u093e.",
    ),
})


def localized(name: str, language: str) -> str:
    return MESSAGES[name][{"hi-IN": 1, "mr-IN": 2}.get(language, 0)]


def numeric_candidate(text: str) -> bool:
    """Send explicit mathematical tasks to a structured request adapter."""
    text = normalize(text)
    if re.search(r"\b(?:matrix|matrices)\b", text) and re.search(
            r"\b(?:find|calculate|compute|transpose|add|multiply|inverse|product)\b", text):
        return True
    electrical_target = re.search(
        r"\b(?:voltage|current|resistance|power)\b|\u0935\u094b\u0932\u094d\u091f\u0947\u091c|"
        r"\u0935\u093f\u092d\u0935\u093e\u0902\u0924\u0930|\u0915\u0930\u0902\u091f|\u092a\u094d\u0930\u0935\u093e\u0939",
        text,
    )
    electrical_values = re.findall(
        r"\d+(?:\.\d+)?\s*(?:ohms?|amperes?|amps?|volts?|\u0913\u092e|"
        r"\u090f\u092e\u094d\u092a\u093f\u092f\u0930|\u0905\u0901\u092a\u093f\u0905\u0930)", text,
    )
    if electrical_target and len(electrical_values) >= 2:
        return True
    explicit = re.search(
        r"\b(?:calculate|compute|differentiate|integrate|convert|solve|determinant|kitna|kitni|kiti)\b"
        r"|कितना|किती|निकालो|मोजा|काढा", text,
    )
    quantities = re.search(r"\d\s*(?:ohms?|amps?|amperes?|volts?|watts?|ma|ω|ओम|वोल्ट)\b", text)
    return bool(explicit or quantities and re.search(r"\b(?:find|what|how much)\b", text))

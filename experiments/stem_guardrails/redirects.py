"""Local speech only. Never interpolate untrusted text into a spoken redirect."""
import re

from context_router import AMBIGUOUS_TERMS
from router import normalize
from stem_scope import REDIRECT
from .patterns import AMBIGUOUS

# English, Hindi, Marathi, Hindi with familiar English technical terms.
LINES = {
    "sport": (
        "Want to learn how batting averages and strike rates are calculated?",
        "बल्लेबाज़ का औसत और स्ट्राइक रेट कैसे निकालते हैं, समझें?",
        "फलंदाजीची सरासरी आणि स्ट्राइक रेट कसा काढतात ते पाहूया का?",
        "Batting average और strike rate का हिसाब समझें?"),
    "sport_alt": (
        "Shall we explore why a spinning ball curves?",
        "घूमती गेंद रास्ता क्यों बदलती है, जानना चाहेंगे?",
        "फिरणारा चेंडू का वळतो ते पाहूया का?",
        "Spin से ball का रास्ता क्यों बदलता है, समझें?"),
    "food": (
        "Shall we explore how heat travels through dough?",
        "आटे में गर्मी कैसे फैलती है, समझें?",
        "पिठात उष्णता कशी पसरते ते पाहूया का?",
        "Dough में heat transfer कैसे होता है, समझें?"),
    "food_alt": (
        "Would you like to learn why yeast makes dough rise?",
        "खमीर से आटा कैसे फूलता है, जानना चाहेंगे?",
        "यीस्टमुळे पीठ कसे फुगते ते पाहूया का?",
        "Yeast से dough कैसे फूलता है, जानें?"),
    "music": (
        "Want to explore how sound waves create musical notes?",
        "ध्वनि तरंगों से सुर कैसे बनते हैं, समझें?",
        "ध्वनिलहरींमधून सूर कसे तयार होतात ते पाहूया का?",
        "Sound waves से सुर कैसे बनते हैं, समझें?"),
    "music_alt": (
        "Shall we explore how frequency changes pitch?",
        "आवृत्ति बदलने से सुर कैसे बदलता है, समझें?",
        "वारंवारतेनुसार सूर कसा बदलतो ते पाहूया का?",
        "Frequency से pitch कैसे बदलती है, समझें?"),
    "other": (
        "I teach science, technology, engineering and maths. What would you like to explore?",
        "मैं विज्ञान, तकनीक और गणित पढ़ाता हूँ। इनमें से क्या समझना चाहेंगे?",
        "मी विज्ञान, तंत्रज्ञान आणि गणित शिकवतो. यातलं काय शिकायचं आहे?",
        "Science, engineering या maths में क्या सीखना चाहेंगे?"),
    "other_alt": (
        "We can continue a lesson or start a new science question.",
        "पाठ आगे बढ़ाएँ या विज्ञान का नया सवाल पूछें?",
        "धडा पुढे नेऊया की विज्ञानाचा नवा प्रश्न घेऊया?",
        "Lesson आगे बढ़ाएँ या नया STEM सवाल लें?"),
    "current": (
        "Do you mean electric current or your current lesson?",
        "आप विद्युत धारा की बात कर रहे हैं या अभी के पाठ की?",
        "तुम्हाला विद्युत प्रवाह म्हणायचं आहे की सध्याचा धडा?",
        "Electric current या अभी का lesson?"),
    "clarify": (
        "Which science, technology or maths topic do you mean?",
        "आप विज्ञान, तकनीक या गणित के किस विषय की बात कर रहे हैं?",
        "तुम्ही विज्ञान, तंत्रज्ञान किंवा गणितातला कोणता विषय विचारत आहात?",
        "किस STEM topic की बात कर रहे हैं?"),
}
THEMES = (
    ("sport", re.compile("cricket|match|player|football|क्रिकेट|सामना|मैच")),
    ("music", re.compile("song|music|guitar|gana|gaana|geet|गीत|गाण|गाना")),
    ("food", re.compile("cook|pizza|food|recipe|खाना|पिझ्झा|पिज़्ज़ा")),
)


def local_response(state, result):
    lang = result.language
    text = normalize(state.question) if isinstance(state.question, str) and len(state.question) <= 1024 else ""
    index = {"en-IN": 0, "hi-IN": 1, "mr-IN": 2}[lang]
    if (index == 1 and getattr(state, "preference", "auto") == "auto"
            and re.search("[a-z]", text) and re.search(r"[\u0900-\u097f]|\b(?:hai|do|karo|bajao|sunao|kya)\b", text)):
        index = 3
    if result.decision == "CLARIFY":
        match = AMBIGUOUS.fullmatch(text.rstrip("."))
        term = match[1] if match else ""
        if (term in AMBIGUOUS_TERMS and state.memory is not None and not state.pending_clarification
                and state.mode == "tutor"):
            choices = AMBIGUOUS_TERMS[term]["choices"][:3]
            state.set_clarification(state.question, choices)
            return LINES["clarify"][index] + " " + " / ".join(c["label"] for c in choices)
        return LINES["current" if term in ("current", "धारा") else "clarify"][index]
    theme = "other"
    if result.reason != "override":
        theme = next((key for key, pattern in THEMES if pattern.search(text)), "other")
    # Usage is replaced by Session.reset. Retain one template ID, never the question.
    epoch = id(state.usage)
    previous = getattr(state, "_last_redirect", None)
    # Offer to resume once before suggesting a different topic if an unfinished
    # lesson has not delivered even one clause.
    if (state.last_question and not getattr(state, "completed", None)
            and (not previous or previous[0] != epoch)):
        state._last_redirect = epoch, "resume"
        return REDIRECT[lang]
    if previous == (epoch, theme):
        theme += "_alt"
    state._last_redirect = epoch, theme
    return LINES[theme][index]

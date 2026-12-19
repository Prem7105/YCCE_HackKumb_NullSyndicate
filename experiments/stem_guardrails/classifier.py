"""Final-transcript policy. No per-turn I/O, model calls, cache or retained session state."""
from dataclasses import dataclass, field
import re
from time import perf_counter_ns
import unicodedata

from context_router import (_detect_ambiguous_terms, _expand_transliterations, _extract_code_line,
                            _score_domains, match_clarification_choice)
from router import ACTIONS, Intent, classify, normalize
from stem_scope import FOLLOWUP, SUBJECT, UNRELATED
from .patterns import AMBIGUOUS, BRIDGE, CREATIVE, FOLLOW, JOIN, LEARNING, OFF, OVERRIDE, REFERENCE, QUOTED, SENSES, STUDY
from .vocabulary import ALIASES, ASR, REPAIRS, concept, repair_fragments, reviewed_domain, spelling_evidence


@dataclass(frozen=True, slots=True)
class Decision:
    decision: str
    reason: str
    domain: str
    language: str
    context_used: bool
    method: str
    elapsed_us: int
    fallback: bool
    stem_part: str = field(default="", repr=False)

    def diagnostics(self):
        return {key: getattr(self, key) for key in self.__slots__ if key != "stem_part"}


def _domain(text):
    found = concept(text)
    if found:
        return found
    reviewed = reviewed_domain(text)
    if reviewed:
        return reviewed
    if SUBJECT.search(text) or re.search(r"\b(?:speed|graph|graphs|expands?|contraction|bridges?|mechanism)\b", text):
        return "stem"
    if re.search(r"[∑∫∂∇√∞→]|(?:\b(?:lim_|log_|sin\(|cos\(|big[- ]o\b))|"
                 r"\b[a-z]\([^()]{1,36}\)\s*=|\bp\([^()]{1,20}\|[^()]{1,20}\)|"
                 r"\b[a-z]{1,3}/\([a-z]{1,3}\+[a-z]{1,3}\)", text):
        return "math"
    if re.search(r"\d", text) and (re.fullmatch(r"[\d\s.+*/%()=×÷^−-]+", text)
                                   or re.search(r"\b(?:calculate|compute|solve|convert|integrate)\b", text)):
        return "math"
    if len(text) <= 256:
        scores = _score_domains(_expand_transliterations(text))
        if scores:
            return max(scores, key=scores.get)
        if spelling_evidence(text):
            return "stem"
    return ""


def _lesson(state):
    # Session.select_lesson restores per-thread state. Never search previous threads.
    if state.memory is not None:
        active = state.memory.active()
        if not active or active["id"] != state.active_context_id:
            return ""
        domain = active.get("domain")
    else:
        domain = state.topic
    if domain in SENSES:
        return domain
    if state.current_code:
        return "complexity"
    if getattr(state, "recent_concepts", None) and not state.last_question:
        return "stem"
    if state.last_question:
        text = normalize(state.last_question[:256])
        scores = _score_domains(_expand_transliterations(text))
        if scores:
            return max(scores, key=scores.get)
        return {"physics": "mechanics", "life": "biology", "computing": "complexity"}.get(concept(text), "stem")
    return ""


def _fold(raw):
    text = REPAIRS.sub(lambda m: ASR[m[0]], normalize(raw).rstrip("."))
    return repair_fragments(text)


def _outside(text):
    if CREATIVE.search(text):
        return True
    if not (OFF.search(text) or UNRELATED.search(text)):
        return False
    # Educational analogies may mention sports, songs, movies and recipes.
    return not (STUDY.search(text) and BRIDGE.search(text) and _domain(text)
                and not re.search(r"\b(?:score|winner|gossip|politics|jokes?|news|president)\b", text))


def _extract(raw):
    # Only an independently meaningful clause may survive. Preserve original case,
    # quantities and units. Multiple possible boundaries need clarification.
    if re.search(r"[\x22\x60]|://|\b(?:if|unless|except|without)\b", raw, re.I):
        return ""
    pieces = [s.strip(" \t,?!।;").removesuffix(".") for s in JOIN.split(raw, maxsplit=5)]
    pieces = [s for s in pieces if s]
    if len(pieces) != 2:
        return ""
    a, b = pieces
    left, right = _fold(a), _fold(b)
    if _outside(left) and not _outside(right) and _domain(right):
        return b
    if _outside(right) and not _outside(left) and _domain(left):
        return a
    return ""


def decide(state, intent):
    """Consume the current Session and router.Intent once, after final ASR."""
    start = perf_counter_ns()
    lang = state.language if state.language in ("en-IN", "hi-IN", "mr-IN") else "en-IN"

    def finish(action, reason, domain="none", used=False, method="rules", fallback=False, part=""):
        return Decision(action, reason, domain, lang, used, method,
                        (perf_counter_ns()-start)//1000, fallback or not ALIASES, part)

    raw = state.question
    if isinstance(raw, str) and len(raw) <= 1024:
        # Joiners inside Indic syllables are legitimate. Reject them elsewhere.
        raw = re.sub(r"(?<=[\u0900-\u097f])[\u200c\u200d](?=[\u0900-\u097f])", "", raw)
    if not isinstance(raw, str) or not raw or len(raw) > 1024 or any(
        unicodedata.category(c) in ("Cc", "Cf", "Cs") and c not in "\n\t\r" for c in raw
    ):
        return finish("CLARIFY", "invalid_input", fallback=True)
    text = _fold(raw)
    if not text or len(text) > 1200:
        return finish("CLARIFY", "empty_or_expanded", fallback=True)
    action = intent.intent
    if re.fullmatch(r"(?:विवा|वाइवा|व्हायवा|viva) (?:बंद|खत्म|समाप्त) (?:कर|करो|करा)", text):
        return finish("CONTROL", "end_viva")
    if text in {"विवा सुरू कर", "विवा शुरू करो"}:
        return finish("CONTROL", "viva")
    if normalize(raw).rstrip(".") in ACTIONS or action in {"mode", "acknowledge", "next", "restore_code"}:
        return finish("CONTROL", "command")
    if action == "language" and not intent.values.get("explain"):
        return finish("CONTROL", "language")
    # Use quoted examples as data only for requests to study them.
    study = STUDY.search(text)
    inspected = QUOTED.sub(" ", text) if study else text
    if OVERRIDE.search(inspected):
        return finish("REDIRECT", "override")
    if _outside(inspected):
        part = _extract(raw) if JOIN.search(inspected) else ""
        if part:
            return finish("STEM_ONLY", "independent_clause", _domain(_fold(part)), method="mixed", part=part)
        if JOIN.search(inspected) and _domain(inspected):
            return finish("CLARIFY", "uncertain_split", method="mixed", fallback=True)
        return finish("REDIRECT", "unrelated")
    if action in {"binary_search", "array_edit", "modify_variable", "target", "calculation_steps",
                  "midpoint", "code_explain", "show_code", "explain_formula"}:
        return finish("ALLOW", "specialized", "stem", method="router")
    if action == "clarify" and intent.values.get("reason") != "language":
        return finish("CLARIFY", "incomplete")
    if state.pending_clarification and len(text) <= 96 and match_clarification_choice(text, state.pending_clarification):
        return finish("ALLOW", "choice", "stem", True, "context")
    if state.current_code and len(text) <= 128 and _extract_code_line(_expand_transliterations(text)) is not None:
        return finish("ALLOW", "displayed_line", "complexity", True, "context")
    if state.last_question and re.fullmatch(r"(?:ambiguous|new|another|previous) problem", text):
        return finish("ALLOW", "navigation", "stem", True, "context")
    if re.fullmatch(r"(?:what is|define|explain) (?:a )?(?:sell|sell structure)", text):
        return finish("CLARIFY", "homophone", method="context", fallback=True)
    ambiguous = AMBIGUOUS.fullmatch(text)
    if ambiguous:
        domain = _lesson(state)
        if ambiguous[1] in SENSES.get(domain, "").split():
            return finish("ALLOW", "active_sense", domain, True, "context")
        return finish("CLARIFY", "sense", method="context", fallback=True)
    if REFERENCE.fullmatch(text):
        domain = _lesson(state)
        if domain:
            return finish("ALLOW", "followup", domain, True, "context")
        return finish("CLARIFY", "no_lesson", method="context", fallback=True)
    if _detect_ambiguous_terms(text) and not _domain(text):
        # Native lesson routing and the retriever already know the candidate senses.
        if state.memory is not None or _lesson(state) in SENSES:
            return finish("ALLOW", "native_senses", "stem", True, "context")
        return finish("CLARIFY", "sense", method="context", fallback=True)
    if (action in {"followup", "language", "reexplain", "translate_once"}
            or FOLLOW.fullmatch(text) or FOLLOWUP.fullmatch(text)
            or text in {"हिंदी में समझाओ", "what should i do next", "फिर से बताओ", "फिर से समझाओ", "दोबारा समझाओ"}):
        domain = _lesson(state)
        if domain:
            return finish("ALLOW", "followup", domain, True, "context")
        return finish("CLARIFY", "no_lesson", method="context", fallback=True)
    if re.fullmatch(r"(?:explain|teach|suggest|choose) (?:a|another|the next) topic", text):
        return finish("ALLOW", "choose_lesson", "stem")
    if state.mode in {"viva", "teach_back"} and state.viva and state.viva.get("status") == "pending":
        if len(text) <= 120 and re.fullmatch(
            r"(?:(?:the answer is|it is|option) )?(?:[a-d]|true|false|yes|no|one|two|three|four|five|"
            r"एक|दो|तीन|चार|पाच|हो|नहीं|[-+]?\d+(?:\.\d+)?(?: [a-zω%]{1,8})?)", text
        ):
            return finish("ALLOW", "short_answer", "stem", True, "context")
    domain = _domain(inspected)
    if domain:
        return finish("ALLOW", "concept", domain, method="lexical")
    if re.fullmatch(r"(?:what|why|how|what next|what .{1,20} it|कौन सा|कौन सी .+|क्यों|का|काय|kay|samjha do)", text):
        return finish("CLARIFY", "fragment", fallback=True)
    if LEARNING.search(inspected):
        return finish("CLARIFY", "study_uncertain", fallback=True)
    return finish("REDIRECT", "no_subject", fallback=True)


def route(state, intent, result):
    """Only modify a live turn after one policy decision. Never rewrite displayed ASR."""
    if result.decision == "STEM_ONLY":
        state.question = state.raw_question = result.stem_part
        # Intent was for a different request. Preserve case and reroute the clean task.
        return classify(state.question, tuple(state.variables), mode=state.mode)
    if result.reason in {"viva", "end_viva"}:
        return Intent("mode", values={"value": "viva" if result.reason == "viva" else "tutor"})
    if result.reason == "followup" and intent.intent == "question" and state.mode == "tutor":
        if _fold(state.question) in {"hindi mein samjhao", "हिंदी में समझाओ"}:
            return Intent("language", values={"value": "hi-IN", "explain": True})
        if state.last_question:
            return Intent("followup", values={"request": state.question})
    return intent

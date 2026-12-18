"""Session-facing tutor router for the existing streaming voice pipeline."""

import asyncio
import logging
import re
from dataclasses import dataclass, replace

from learning import Answer, Grade, LearningSnapshot, Question, TeachBack, Viva
from learning import grade_answer, start_viva, teach_back
from providers.chat import ChatDelta
from providers.pipeline import TutorResult, tutor as stream_tutor
from visual_intent import parse_visual_intent

_LOG = logging.getLogger(__name__)
_VIVA = re.compile(r"(?:start (?:my |a )?viva|take my viva|(?:mera |मेरा |माझा )?(?:viva|वाइवा|व्हायवा)(?: (?:lo|लो|घ्या|सुरू करा))?)")
_TEACH = re.compile(r"(?:teach[ -]back|let me explain|ab main samjhata hoon|अब मैं समझाता हूँ|मैं समझाऊँ|आता मी समजावतो|मी समजावून सांगते)")

_CLARIFY = {
    "missing_values": ("Binary search के लिए sorted array की values बताओ।", "Binary search साठी sorted array च्या values सांगा।"),
    "ambiguous_values": ("Array की values एक-एक करके फिर से बताओ।", "Array च्या values एकेक करून पुन्हा सांगा।"),
    "array_size": ("एक से सोलह values वाला sorted array बताओ।", "एक ते सोळा values असलेला sorted array सांगा।"),
    "unsorted_values": ("कृपया array की values छोटे से बड़े क्रम में बताओ।", "कृपया array च्या values लहान ते मोठ्या क्रमाने सांगा।"),
    "missing_target": ("कौन सी value खोजनी है?", "कोणती value शोधायची आहे?"),
    "ambiguous_target": ("कृपया एक target value बताओ।", "कृपया एक target value सांगा।"),
    "missing_cursor": ("पहले Binary search का array और target बताओ।", "आधी Binary search चा array आणि target सांगा।"),
}


def _say(pair, language):
    return pair[language == "mr-IN"]


@dataclass(frozen=True)
class VisualReply:
    """Verified spoken explanation and optional legacy card from core."""

    speech: str
    card: str = ""


@dataclass(frozen=True)
class TutorTurn:
    turn: int
    voice: TutorResult | None = None
    intent: dict | None = None
    viva: Viva | None = None
    grade: Grade | None = None
    teach_back: TeachBack | None = None
    teach_back_requested: bool = False
    synthesized_text: str = ""


class _LocalReply:
    provider = "local"
    model = ""

    def __init__(self, speech, card=""):
        self.speech = speech
        self.card = card

    async def stream(self, system, history):
        yield ChatDelta(self.speech)
        if self.card:
            yield ChatDelta(f"\n| {self.card}")


class _SpeechOnly:
    def __init__(self, ui):
        self.ui = ui

    async def send_json(self, event):
        if event["kind"] != "card":
            await self.ui.send_json(event)


def _require_current(turn, is_current):
    if asyncio.current_task().cancelling() or (is_current is not None and not is_current(turn)):
        raise asyncio.CancelledError


async def tutor(ui, headers, http, turn, lang, history, *, snapshot=None, viva: Viva | None = None,
                transfer: Question | None = None, teach_back_active=False, response_clear=True,
                paused_cursor=None, resolve_visual=None, is_current=None, chat=None, tts=None,
                session_id=None, retry=False, on_attempt=None):
    """Run the starter callable with optional context from the session owner.

    Core supplies a delivery-confirmed snapshot and activates returned learning
    prompts after playback. It may pass a synchronous visual resolver taking
    (turn, intent, paused_cursor) and returning VisualReply or None. The resolver
    computes locally and returns data without sending browser events.
    """
    _require_current(turn, is_current)
    latest = next((item["content"] for item in reversed(history) if item["role"] == "user"), "")
    command = re.sub(r"[.?!।\s]+$", "", " ".join(latest.casefold().split()))
    snapshot = LearningSnapshot(language=lang) if snapshot is None else replace(snapshot, language=lang)
    reply = None
    result = TutorTurn(turn)
    speech_only = False

    if response_clear and _VIVA.fullmatch(command):
        started = start_viva(snapshot)
        result = replace(result, viva=started)
        if started.current:
            reply = _LocalReply(started.current.prompt)
        else:
            reply = _LocalReply(_say(("Viva से पहले एक concept पूरा करते हैं।",
                                      "Viva आधी एक संकल्पना पूर्ण करूया।"), lang))
    elif response_clear and _TEACH.fullmatch(command):
        result = replace(result, teach_back_requested=True)
        reply = _LocalReply(_say(("जो concept हमने पूरा किया, उसे अपने शब्दों में समझाओ।",
                                  "आपण पूर्ण केलेली संकल्पना तुमच्या शब्दांत समजावून सांगा।"), lang))
    elif transfer is not None:
        grade = grade_answer(replace(transfer, language=lang), Answer(latest, response_clear))
        result = replace(result, grade=grade)
        reply = _LocalReply(grade.feedback)
    elif viva is not None and viva.current is not None:
        next_viva, grade = viva.answer(Answer(latest, response_clear))
        result = replace(result, viva=next_viva, grade=grade)
        speech = grade.feedback
        if grade.question.finished and next_viva.current is not None:
            speech += " " + next_viva.current.prompt
        reply = _LocalReply(speech)
    elif teach_back_active:
        check = teach_back(snapshot, Answer(latest, response_clear))
        result = replace(result, teach_back=check)
        reply = _LocalReply(check.feedback)
    elif response_clear:
        try:
            intent = parse_visual_intent(latest, paused_cursor)
            if intent:
                result = replace(result, intent=intent)
                action = intent["action"]
                if action == "pause":
                    _require_current(turn, is_current)
                    return result
                if issue := intent.get("clarification"):
                    reply = _LocalReply(_say(_CLARIFY[issue], lang))
                elif action != "unsupported" and resolve_visual is not None:
                    verified = resolve_visual(turn, dict(intent), paused_cursor)
                    _require_current(turn, is_current)
                    if verified is not None:
                        reply = _LocalReply(verified.speech, verified.card)
                speech_only = reply is None
        except Exception as exc:
            _LOG.warning("Visual routing failed (%s)", type(exc).__name__)
            result = replace(result, intent=None)
            speech_only = True

    _require_current(turn, is_current)
    # Synthesis completion does not prove playback. The pipeline can append to
    # its private working history. Core owns delivered history and receipts.
    working_history = list(history)
    voice = await stream_tutor(_SpeechOnly(ui) if speech_only else ui, headers, http, turn,
                               lang, working_history, chat=reply if reply is not None else chat,
                               tts=tts, is_current=is_current, session_id=session_id, retry=retry,
                               on_attempt=on_attempt)
    _require_current(turn, is_current)
    assistant = working_history[-1]
    # Core's legacy output consumes this per-reply scratch list in finish().
    # The starter WebSocket and its persistent history have no such method.
    if callable(getattr(ui, "finish", None)):
        history.append(assistant)
    return replace(result, voice=voice, synthesized_text=assistant["content"])

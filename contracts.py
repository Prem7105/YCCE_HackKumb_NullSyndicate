"""Aaroh voice wire protocol. Browser JSON uses event; server JSON uses kind.

Microphone frames are binary. PCM replies are base64-encoded signed PCM16.
Frame and offset are browser sample positions, on the browser clock only.
A completion receipt is a claim of rendered samples, not of comprehension.
"""
import base64
import binascii
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, TypeAdapter,
    field_validator, model_validator,
)

SAMPLE_RATE = 16_000
MAX_MIC_BYTES = 32_000
MAX_CONTROL_BYTES = 16_384
MAX_PCM_CHARS = 262_144
MAX_SAFE_INTEGER = (1 << 53) - 1
CLIENT_EVENTS = (
    "speech_start", "speech_end", "text.question", "terms", "language", "playback.start",
    "playback.complete", "playback.cut", "mode", "hint", "snapshot", "reset", "ping", "context.select",
)
SERVER_KINDS = (
    "ready", "transcript.partial", "transcript.final", "pcm", "card", "ack",
    "error", "visual", "playback.start", "playback.complete", "playback.cut",
    "playback.end", "mode", "snapshot", "telemetry", "reset", "pong",
)
WORKLET_KINDS = ("mic", "level", "first", "speech_start", "speech_end")
PLANNED_IDS = ("session", "turn", "clause")
PLANNED_RECEIPTS = ("playback.complete", "playback.cut")
Mode = Literal["tutor", "viva", "revision", "teach_back"]
Language = Literal["auto", "hi-IN", "mr-IN", "en-IN"]
SessionId = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]
Turn = Annotated[int, Field(ge=0, le=MAX_SAFE_INTEGER)]
Clause = Annotated[int, Field(ge=1, le=MAX_SAFE_INTEGER)]
Index = Annotated[int, Field(ge=0, le=16)]
Title = Annotated[str, StringConstraints(min_length=1, max_length=180)]
Content = Annotated[str, StringConstraints(min_length=1, max_length=4096)]
Number = Annotated[FiniteFloat, Field(ge=-1e12, le=1e12)]


class WireModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore", allow_inf_nan=False)


class ClientEvent(WireModel):
    session: SessionId | None = None


class SpeechBoundary(ClientEvent):
    """frame is the render block start; offset is an index inside that block.

    For speech_end, decisionFrame is the absolute sample just after the last
    input block. It takes precedence over frame + offset when supplied.
    """

    event: Literal["speech_start", "speech_end"]
    decision_frame: Turn | None = Field(default=None, alias="decisionFrame")
    turn: Annotated[Turn, Field(gt=0)]
    frame: Turn | None = None
    offset: Annotated[int, Field(ge=0, le=4095)] | None = None


class TextQuestion(ClientEvent):
    event: Literal["text.question"]
    session: SessionId
    turn: Annotated[Turn, Field(gt=0)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=1024)]


def normalize_terms(terms: list[str]) -> list[str]:
    unique = {}
    if len(terms) > 256:
        raise ValueError("Too many vocabulary entries")
    for term in terms:
        clean = term.strip()
        if len(clean) > 64 or any(not ch.isprintable() for ch in clean):
            raise ValueError("Each keyterm must have at most 64 printable characters")
        if clean:
            unique.setdefault(clean.casefold(), clean)
    if len(unique) > 50:
        raise ValueError("At most 50 distinct keyterms are supported")
    return list(unique.values())


class Terms(ClientEvent):
    event: Literal["terms"]
    terms: list[str] = Field(max_length=256)
    revision: Turn | None = None
    topic: Title | None = None

    @field_validator("terms")
    @classmethod
    def normalize(cls, terms: list[str]) -> list[str]:
        return normalize_terms(terms)


class LanguageChange(ClientEvent):
    event: Literal["language"]
    value: Language


class PlaybackReceipt(ClientEvent):
    event: Literal["playback.start", "playback.complete", "playback.cut"]
    session: SessionId
    turn: Annotated[Turn, Field(gt=0)]
    clause: Clause
    frame: Turn
    offset: Annotated[int, Field(ge=0, le=4095)] = 0
    samples: Turn | None = None


class ModeChange(ClientEvent):
    event: Literal["mode"]
    value: Mode


class Hint(ClientEvent):
    event: Literal["hint"]
    session: SessionId
    turn: Annotated[Turn, Field(gt=0)]
    question_id: Annotated[str, StringConstraints(pattern=r"^\d{1,16}:\d{1,2}$")] | None = None


class SessionControl(ClientEvent):
    event: Literal["snapshot", "reset"]


class ContextSelect(ClientEvent):
    event: Literal["context.select"]
    session: SessionId
    turn: Turn
    context_revision: Turn
    thread_id: SessionId


class Ping(ClientEvent):
    event: Literal["ping"]
    nonce: Turn | None = None


ClientMessage = Annotated[
    SpeechBoundary | TextQuestion | Terms | LanguageChange | PlaybackReceipt | ModeChange | Hint | SessionControl | Ping | ContextSelect,
    Field(discriminator="event"),
]
CLIENT = TypeAdapter(ClientMessage)


def parse_client(payload: str) -> ClientMessage:
    if len(payload) > MAX_CONTROL_BYTES or len(payload.encode("utf-8")) > MAX_CONTROL_BYTES:
        raise ValueError("Control payload exceeds limit")
    return CLIENT.validate_json(payload)


def validate_mic(payload: bytes) -> None:
    if not payload or len(payload) % 2 or len(payload) > MAX_MIC_BYTES:
        raise ValueError("Expected bounded mono PCM16 microphone frame")


class SceneBase(WireModel):
    title: Title
    step: Annotated[int, Field(ge=1, le=64)] | None = None
    explanation: Content | None = None


class ArrayScene(SceneBase):
    type: Literal["array"]
    values: list[Number] = Field(min_length=1, max_length=16)
    target: Number | None = None
    low: Index | None = None
    mid: Index | None = None
    high: Annotated[int, Field(ge=-1, le=15)] | None = None
    snippet: Literal["binary_search"] | None = None
    line: Annotated[int, Field(ge=1, le=8)] | None = None
    result: Literal["searching", "found", "missing"] | None = None
    next_low: Index | None = None
    next_high: Annotated[int, Field(ge=-1, le=15)] | None = None
    total_steps: Annotated[int, Field(ge=1, le=64)] | None = None

    @model_validator(mode="after")
    def check_bounds(self):
        size = len(self.values)
        if self.low is not None and self.low > size:
            raise ValueError("Low pointer exceeds search range")
        if self.high is not None and self.high >= size:
            raise ValueError("High pointer exceeds search range")
        if self.mid is not None:
            if self.low is None or self.high is None or not self.low <= self.mid <= self.high:
                raise ValueError("Midpoint must be within the search range")
        if self.next_low is not None and self.next_low > size:
            raise ValueError("Next low pointer exceeds search range")
        if self.next_high is not None and self.next_high >= size:
            raise ValueError("Next high pointer exceeds search range")
        if self.step is not None and self.total_steps is not None and self.step > self.total_steps:
            raise ValueError("Step exceeds total steps")
        return self


class FormulaScene(SceneBase):
    type: Literal["formula"]
    expression: Content
    steps: list[Title] = Field(default_factory=list, max_length=16)


class CodeScene(SceneBase):
    type: Literal["code"]
    # Blank lines are valid source formatting; Title's minimum length rejected
    # otherwise complete generated programs as an incomplete code response.
    lines: list[Annotated[str, StringConstraints(max_length=180)]] = Field(min_length=1, max_length=24)
    line: Annotated[int, Field(ge=1, le=24)] | None = None

    @model_validator(mode="after")
    def check_line(self):
        if not any(line.strip() for line in self.lines):
            raise ValueError('Code cannot be entirely blank')
        if self.line is not None and self.line > len(self.lines):
            raise ValueError("Line exceeds code length")
        return self


Scene = Annotated[ArrayScene | FormulaScene | CodeScene, Field(discriminator="type")]
SCENE = TypeAdapter(Scene)


class ServerEvent(WireModel):
    session: SessionId | None = None
    turn: Turn | None = None
    clause: Clause | None = None


class Features(WireModel):
    modes: bool = False
    hints: bool = False
    context_v1: bool | None = None


class Ready(ServerEvent):
    kind: Literal["ready"]
    sample_rate: Literal[16000] = SAMPLE_RATE
    provider: Title | None = None
    features: Features | None = None


class Transcript(ServerEvent):
    kind: Literal["transcript.partial", "transcript.final"]
    turn: Turn
    text: Annotated[str, StringConstraints(max_length=4096)]
    lang: Language
    detected: Annotated[str, StringConstraints(max_length=32)] | None = None
    input_source: Literal["speech", "text"] | None = None


class PCM(ServerEvent):
    kind: Literal["pcm"]
    turn: Turn
    audio: str = Field(min_length=4, max_length=MAX_PCM_CHARS)
    text: Content | None = None

    @field_validator("audio")
    @classmethod
    def check_pcm(cls, value: str) -> str:
        try:
            raw = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Invalid base64 PCM") from exc
        if not raw or len(raw) % 2:
            raise ValueError("Expected complete PCM16 samples")
        return value


class Card(ServerEvent):
    kind: Literal["card"]
    turn: Turn
    text: Content


class Visual(ServerEvent):
    kind: Literal["visual"]
    session: SessionId
    turn: Turn
    clause: Clause
    scene: Scene


class Playback(ServerEvent):
    kind: Literal["playback.start", "playback.complete", "playback.cut", "playback.end"]
    session: SessionId
    turn: Turn
    clause: Clause | None = None
    frame: Turn | None = None
    offset: Annotated[int, Field(ge=0, le=4095)] | None = None
    samples: Turn | None = None
    text: Content | None = None
    cancelled_turn: Turn | None = None
    reason: Title | None = None
    code: Title | None = None
    stage: Title | None = None


class Acknowledgement(ServerEvent):
    kind: Literal["ack"]
    event: Literal["terms"] = "terms"
    revision: Turn | None = None
    terms: list[str] | None = None
    topic: Title | None = None

    @field_validator("terms")
    @classmethod
    def normalize(cls, terms: list[str] | None) -> list[str] | None:
        return normalize_terms(terms) if terms is not None else None


class Error(ServerEvent):
    kind: Literal["error"]
    text: Content
    code: Title | None = None
    fatal: bool = False
    stage: Title | None = None
    status: Annotated[int, Field(ge=100, le=599)] | None = None
    # Present for vocabulary configuration failures so the client can match a
    # diagnostic to the pending update instead of showing it for a newer edit.
    revision: Turn | None = None


class ModeState(ServerEvent):
    kind: Literal["mode"]
    value: Mode


RagDomain = Literal["circuits", "graph", "calculus", "signals", "complexity", "algebra", "probability", "ml"]
ConceptId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")]


class ReviewedSource(WireModel):
    source_id: ConceptId
    source_label: Title
    source_url: Annotated[str, StringConstraints(max_length=512)] | None

    @field_validator("source_url")
    @classmethod
    def safe_url(cls, value):
        if value is not None:
            parsed = urlsplit(value)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or any(char.isspace() or char == "\\" for char in value)):
                raise ValueError("Expected an HTTPS source URL")
        return value


class RetrievalHit(ReviewedSource):
    card_id: ConceptId
    domain: RagDomain
    sense: ConceptId
    text: Annotated[str, StringConstraints(min_length=1, max_length=480)]


class RetrievalChoice(WireModel):
    domain: RagDomain
    sense: ConceptId
    label: Annotated[str, StringConstraints(min_length=1, max_length=80)]


class RetrievalResult(WireModel):
    v: Literal[1]
    status: Literal["resolved", "clarify", "miss", "unavailable"]
    domain: RagDomain | None
    sense: ConceptId | None
    hits: Annotated[list[RetrievalHit], Field(max_length=2)]
    choices: Annotated[list[RetrievalChoice], Field(max_length=3)]
    method: Literal["lexical", "hybrid", "none"]
    corpus_version: ConceptId | None

    @model_validator(mode="after")
    def check_status(self):
        if self.status == "resolved":
            if not self.hits or self.choices or self.domain is None or self.sense is None:
                raise ValueError("Resolved retrieval requires reviewed hits and a sense")
        else:
            if self.hits or self.domain is not None or self.sense is not None:
                raise ValueError("Unresolved retrieval cannot carry hits or a sense")
            if self.status == "clarify" and not 2 <= len(self.choices) <= 3:
                raise ValueError("Clarification requires two or three choices")
            if self.status != "clarify" and self.choices:
                raise ValueError("Unexpected choices for retrieval status")
        return self


class Snapshot(ServerEvent):
    """Public session snapshot. Shape of the learning fields in state:

    mode: tutor | viva | revision | teach_back
    viva: {active_question: id or null, prompt: string or null, hint_used: bool,
           hint_available: bool, counts: {independent, assisted, unresolved, ungraded},
           history: [{id, turn, topic, prompt, question, status, used_hint, attempts, original, latest_answer}]}
    attempts: [{turn, text, status, source}]. Unanswered items are pending or abandoned and do not affect counts.
    original is the first submitted answer; latest_answer is the most recent.
    Both are independent of the bounded attempts list. A changed answer that
    was graded correct is also published as correction for notes exports.
    corrected_misconceptions and revision_topics are lists of strings.
    session and turn identify the owner; revision increases for each emitted
    snapshot. token_ledger is a bounded list of per-turn rows containing id,
    session_id, turn_id, route, local_bypass, elapsed_ms, status, quality, and
    attempts. An incomplete attempt log is null; a confirmed zero-request turn
    has attempts=[]. Each attempt uses attempt_id/provider/model/status/retry
    plus usage {total_tokens,input_tokens,output_tokens,cached_tokens,
    reasoning_tokens,repeated_context_tokens}. Unknown provider counts remain
    null and speech usage is not included in this LLM ledger. The evaluation
    runner supplies quality grades and workload IDs when assembling a run.
    token_attempts is the matching flat array for evidence/attempt_import.py:
    each finalized record repeats session_id and turn_id alongside the attempt
    fields. In-flight records are omitted until their provider attempt closes.
    completed contains receipt-confirmed clauses keyed by (turn, clause), with
    text, formula, and optional calculation {value, unit, steps, inputs}.
    interrupted is separate. notes holds {formulas, examples, mistakes, doubts,
    bookmarks, viva}. Formula and example rows are keyed by (turn, clause);
    examples retain original input quantities and units. Mistake rows include
    turn, original and optional delivered correction.
    A question appears only after its playback completion. Hidden hints, expected
    answers and grading rubrics stay in server-owned state.
    """

    kind: Literal["snapshot"]
    state: dict


class Telemetry(ServerEvent):
    kind: Literal["telemetry"]
    event: Title
    ms: Annotated[FiniteFloat, Field(ge=0)]
    metrics: dict = Field(default_factory=dict)


class Reset(ServerEvent):
    kind: Literal["reset"]


class Pong(ServerEvent):
    kind: Literal["pong"]
    nonce: Turn | None = None


ServerMessage = Annotated[
    Ready | Transcript | PCM | Card | Visual | Playback | Acknowledgement | Error |
    ModeState | Snapshot | Telemetry | Reset | Pong,
    Field(discriminator="kind"),
]
SERVER = TypeAdapter(ServerMessage)

"""Connection-owned state. Mutations are synchronous on the owning asyncio loop."""
import asyncio
from copy import deepcopy
import logging
from collections import deque
from dataclasses import dataclass, field
from time import monotonic, perf_counter
from uuid import uuid4

from contracts import PlaybackReceipt
from router import programming_language

LOG = logging.getLogger(__name__)


@dataclass
class ClauseState:
    turn: int
    clause: int
    text: str
    scene: dict | None = None
    formula: str | None = None
    calculation: dict | None = None
    cursor: object | None = None
    topic: str | None = None
    viva_question: dict | None = None
    viva_hint_id: str | None = None
    learning_mode: str | None = None
    correction: str | None = None
    question: str = ""
    samples: int = 0
    sent_samples: int = 0
    end_sent: bool = False
    start: int | None = None
    status: str = "pending"
    thread_id: str | None = None
    sources: tuple[dict, ...] = ()
    lesson_calculation: bool = False
    transient: bool = False

@dataclass
class Usage:
    turns: int = 0
    bypass: int = 0
    calls: int = 0
    cancelled: int = 0
    retried: int = 0
    providers: dict = field(default_factory=dict)

    def record(self, provider: str, usage: dict) -> None:
        totals = self.providers.setdefault(provider, {
            "input_tokens": None, "output_tokens": None, "total_tokens": None,
            "unknown_usage": 0,
        })
        unknown = False
        for field_name in ("input_tokens", "output_tokens", "total_tokens"):
            count = usage.get(field_name)
            if type(count) is int and count >= 0:
                totals[field_name] = (totals[field_name] or 0) + count
            else:
                unknown = True
        totals["unknown_usage"] += int(unknown)

    def snapshot(self) -> dict:
        return {
            "turns": self.turns, "local_bypass": self.bypass, "llm_calls": self.calls,
            "cancelled_calls": self.cancelled, "retried_calls": self.retried,
            "providers": {name: value.copy() for name, value in self.providers.items()},
        }

@dataclass
class TurnLedger:
    """Private, bounded per-turn request log using token_eval's wire schema."""
    session: str
    turn: int
    started: float = field(default_factory=monotonic)
    route: str | None = None
    local_bypass: bool | None = None
    completion_status: str = "pending"
    attempts: list | None = None
    finished: float | None = None

    def export(self) -> dict:
        incomplete = self.completion_status == "pending" or (
            self.attempts is not None and any("_started" in attempt for attempt in self.attempts)
        )
        attempts = None if self.attempts is None or incomplete else [
            {key: (dict(value) if key == "usage" else value)
             for key, value in attempt.items() if not key.startswith("_")}
            for attempt in self.attempts
        ]
        status = {"pending": "pending", "ok": "ok", "cancelled": "error",
                  "failed": "error", "timeout": "timeout"}.get(self.completion_status, "error")
        identities = {(attempt.get("provider"), attempt.get("model")) for attempt in self.attempts or []}
        return {
            "id": str(self.turn),
            "session_id": self.session, "turn_id": self.turn, "route": self.route,
            "local_bypass": self.local_bypass,
            "elapsed_ms": round(max(0.0, ((self.finished or monotonic()) - self.started) * 1000), 3),
            "completion_status": self.completion_status, "status": status,
            "quality": "unreviewed", "attempts": attempts,
            "comparison_valid": len(identities) <= 1,
            "comparison_reason": None if len(identities) <= 1 else "provider_model_fallback",
        }


# These fields are private to the active lesson. Provider, vocabulary and ledger
# state stay on the connection when a student changes lessons.
LESSON_FIELDS = (
    "mode", "topic", "topics", "completed", "visible", "completed_scene",
    "last_visible_step", "last_completed_step", "visual_cursor", "visible_clause",
    "completed_visual_clause", "search_visible_clause", "search_completed_clause",
    "calculation", "formula", "variables", "known_quantities", "viva", "learning", "misconceptions",
    "mistake_rows", "bookmarks", "doubts", "last_question", "user_requests",
    "current_code", "previous_code", "code_version", "code_versions", "code_failed",
    "programming_language", "pending_clarification", "clarification_query",
    "reviewed_sources", "recent_concepts",
)


class Session:
    def __init__(self, *, recent_turns: int = 2, idle_seconds: float = 900, memory=None):
        self.memory = memory
        self.id = uuid4().hex
        self.turn = 0
        self.started = perf_counter()
        self.last_activity = monotonic()
        self.idle_seconds = idle_seconds
        self.recent_turns = min(4, max(0, recent_turns))
        self.closed = False
        self.generation = None
        self.tts = None
        self.tasks: set[asyncio.Task] = set()
        self.clear_state()

    def clear_state(self):
        self.active = False
        self.clause = 0
        self.recognition = "idle"
        self.detected = None
        self.language = "hi-IN"
        self.preference = "auto"
        self.preference_source = 'auto'
        self.terms = []
        self.terms_revision = 0
        self.pending_terms = None
        self.pending_topic = None
        self.vocabulary_topic = None
        self.clauses: dict[int, ClauseState] = {}
        self.interrupted = deque(maxlen=12)
        self.slow = False
        self.usage = Usage()
        self.latency = deque(maxlen=128)
        self.turn_times = {}
        self.speech_end_frame = None
        self.first_playback_clause = None
        self.health = "connecting"
        self.question = ""
        self.raw_question = ""
        self.ledger: dict[int, TurnLedger] = {}
        self.attempt_sequence = 0
        self.revision = getattr(self, "revision", 0) + 1
        self.active_context_id = None
        self.lesson_states = {}
        self.late_clauses = deque(maxlen=16)
        self.turn_context_json = None
        self.playback_cut_turn = None
        self.turn_sources = []
        self.clear_lesson()

    def clear_lesson(self):
        self.reviewed_sources = []
        self.recent_concepts = deque(maxlen=4)
        self.mode = "tutor"
        self.topic = None
        self.topics = deque(maxlen=24)
        self.completed = deque(maxlen=48)
        self.visible = None
        self.completed_scene = None
        self.last_visible_step = None
        self.last_completed_step = None
        self.visual_cursor = None
        self.visible_clause = None
        self.completed_visual_clause = None
        self.search_visible_clause = None
        self.search_completed_clause = None
        self.calculation = None
        self.formula = None
        self.variables = {}
        self.known_quantities = {}
        self.viva = None
        self.learning = deque(maxlen=32)
        self.misconceptions = {}
        self.mistake_rows = {}
        self.bookmarks = deque(maxlen=12)
        self.doubts = deque(maxlen=12)
        # Last learner request is retained across interruption, independently
        # of receipt-confirmed assistant history and completed notes.
        self.last_question = ""
        self.user_requests = deque(maxlen=6)
        self.current_code = None
        self.code_failed = False
        self.previous_code = None
        self.code_version = 0
        self.code_versions = {}
        self.programming_language = None
        self.pending_clarification = None
        self.clarification_query = None

    def set_clarification(self, question=None, choices=()):
        self.pending_clarification = tuple(deepcopy(choices[:3])) or None
        self.clarification_query = question if self.pending_clarification else None
        self.save_lesson()

    @staticmethod
    def recent_exchanges(completed):
        exchanges = {}
        for row in sorted(completed, key=lambda item: (item["turn"], item["clause"])):
            exchange = exchanges.setdefault(row["turn"], [row["question"], []])
            exchange[1].append(row["text"])
        return [{"question": question[:512], "answer": " ".join(answers)[:1024]}
                for question, answers in list(exchanges.values())[-2:]]

    def save_lesson(self):
        thread_id = self.active_context_id
        if thread_id is None:
            return
        self.lesson_states[thread_id] = {key: getattr(self, key) for key in LESSON_FIELDS}
        # Store delivered exchanges and public references. Grades stay in the private lesson view.
        clarification = None
        if self.clarification_query and self.pending_clarification and all(
            isinstance(choice, dict) for choice in self.pending_clarification
        ):
            clarification = {
                "query": self.clarification_query[:1024],
                "choices": [{key: choice[key] for key in ("domain", "sense", "label") if key in choice}
                            for choice in self.pending_clarification],
            }
        cursor = self.visual_cursor
        learning = None
        if self.viva and self.viva.get("status") == "pending":
            learning = {"id": self.viva["id"], "status": "pending"}
        try:
            self.memory.update(
                thread_id, last_question=self.last_question,
                recent=self.recent_exchanges(self.completed),
                code_language=self.programming_language, pending_clarification=clarification,
                variables=deepcopy(self.variables), formula=self.formula,
                math_request=deepcopy(self.calculation["request"]) if self.calculation else None,
                current_code=deepcopy(self.current_code), code_version=self.code_version,
                visual_cursor={"values": list(cursor.values), "target": cursor.target, "index": cursor.index}
                if cursor else None,
                last_completed_step=self.last_completed_step, learning_ref=learning,
            )
        except ValueError:
            LOG.warning("Topic context rejected a lesson update")
        self.prune_lessons()

    def prune_lessons(self):
        existing = {item["id"] for item in self.memory.public_snapshot()["threads"]}
        self.lesson_states = {key: value for key, value in self.lesson_states.items() if key in existing}

    def activate_lesson(self, thread, *, save=True):
        thread_id = thread["id"]
        if thread_id == self.active_context_id:
            return
        if save:
            self.save_lesson()
        self.active_context_id = thread_id
        self.clear_lesson()
        self.topic = thread.get("label")
        self.last_question = thread.get("last_question") or ""
        self.programming_language = thread.get("code_language")
        if pending := thread.get("pending_clarification"):
            self.clarification_query = pending["query"]
            self.pending_clarification = tuple(deepcopy(pending["choices"]))
        for key, value in self.lesson_states.get(thread_id, {}).items():
            setattr(self, key, value)
        self.prune_lessons()

    def select_lesson(self, thread_id):
        if self.memory.get(thread_id) is None:
            raise ValueError("Unknown context thread")
        if thread_id != self.active_context_id:
            self.save_lesson()
        self.activate_lesson(self.memory.select(thread_id), save=False)

    def create_lesson(self, *, domain=None, label=None):
        self.save_lesson()
        try:
            thread = self.memory.create(domain=domain, label=label)
        except ValueError:
            self.prune_lessons()
            return False
        self.activate_lesson(thread, save=False)
        return True

    def lesson_busy(self):
        return (
            self.recognition != "idle"
            or any(task and not task.done() for task in (self.generation, self.tts))
            or any(clause.samples and clause.status in {"pending", "started"} for clause in self.clauses.values())
        )

    def public_context(self):
        snapshot = self.memory.public_snapshot()
        return {
            "v": 1, "revision": snapshot["revision"], "active_id": snapshot["active_id"],
            "threads": [
                {"id": item["id"], "label": (item["label"] or "STEM")[:80], "domain": item["domain"]}
                for item in snapshot["threads"]
            ],
            "language": self.language, "sources": deepcopy(self.reviewed_sources),
        }

    def touch(self):
        self.last_activity = monotonic()

    def expired(self, now: float | None = None) -> bool:
        current = monotonic() if now is None else now
        return current - self.last_activity >= self.idle_seconds

    def accepts(self, session_id: str | None) -> bool:
        return session_id is None or session_id == self.id

    def current(self, turn: int) -> bool:
        return self.active and not self.closed and self.turn == turn

    def start_turn(self, turn: int) -> bool:
        if self.closed or turn <= self.turn:
            return False
        self.cancel_turn()
        prior = self.ledger.get(self.turn)
        if prior is not None and prior.completion_status == "pending":
            prior.completion_status = "cancelled"
            prior.finished = monotonic()
            if prior.attempts is None:
                prior.attempts = None
        self.turn = turn
        self.active = True
        self.clause = 0
        self.clauses.clear()
        self.turn_context_json = None
        self.turn_sources = []
        self.turn_times.clear()
        self.speech_end_frame = None
        self.first_playback_clause = None
        self.recognition = "speaking"
        self.question = ""
        self.raw_question = ""
        self.ledger[turn] = TurnLedger(self.id, turn)
        if len(self.ledger) > 64:
            oldest = next(iter(self.ledger))
            if oldest != turn:
                del self.ledger[oldest]
        self.revision += 1
        self.touch()
        return True

    def ledger_route(self, turn: int, route: str, *, local_bypass: bool) -> None:
        row = self.ledger.get(turn)
        if row is None:
            return
        row.route = route[:64]
        row.local_bypass = local_bypass
        if local_bypass and row.attempts is None:
            row.attempts = []
        elif not local_bypass and row.attempts is None:
            row.attempts = []
        self.revision += 1

    def begin_attempt(self, turn: int, provider: str, model: str, *, retry: bool) -> dict | None:
        row = self.ledger.get(turn)
        if row is None:
            return None
        if row.attempts is None:
            row.attempts = []
        self.attempt_sequence += 1
        attempt = {
            "attempt_id": f"{self.id[:12]}-{turn}-{self.attempt_sequence}",
            "provider": provider, "model": model, "status": "error", "retry": bool(retry),
            "usage": {key: None for key in (
                "total_tokens", "input_tokens", "output_tokens", "cached_tokens",
                "reasoning_tokens", "repeated_context_tokens",
            )},
            "_started": monotonic(),
        }
        row.attempts.append(attempt)
        self.revision += 1
        return attempt

    def finish_attempt(self, turn: int, attempt: dict | None, status: str, usage: dict | None = None) -> None:
        if attempt is None:
            return
        row = self.ledger.get(turn)
        if row is None or attempt not in (row.attempts or ()):
            return
        if "_started" not in attempt:
            return
        attempt["status"] = status if status in {"ok", "error", "timeout", "cancelled"} else "error"
        # Provider getters expose the latest cumulative snapshot. Merge partial fields,
        # never sum snapshots, and leave every unreported count null.
        usage = usage if isinstance(usage, dict) else {}
        for key in attempt["usage"]:
            value = usage.get(key)
            if type(value) is int and value >= 0:
                attempt["usage"][key] = value
        attempt.pop("_started", None)
        self.revision += 1

    def capture_provider_attempt(self, turn: int, attempt: dict | None, record: dict) -> None:
        """Accept a correlated provider callback into the already reserved attempt."""
        if not isinstance(record, dict) or record.get("session_id") != self.id or record.get("turn_id") != turn:
            return
        if attempt is None or record.get("retry") is not attempt["retry"]:
            return
        if isinstance(record.get("attempt_id"), str) and record["attempt_id"]:
            attempt["attempt_id"] = record["attempt_id"][:128]
        if isinstance(record.get("provider"), str):
            attempt["provider"] = record["provider"][:48]
        if isinstance(record.get("model"), str):
            attempt["model"] = record["model"][:128]
        self.finish_attempt(turn, attempt, record.get("status", "error"), record.get("usage"))

    def finish_ledger(self, turn: int, status: str) -> None:
        row = self.ledger.get(turn)
        if row is not None:
            if row.completion_status == "pending":
                row.completion_status = status if status in {"ok", "cancelled", "failed", "timeout"} else "failed"
                row.finished = monotonic()
            self.revision += 1

    def attempt_export(self) -> list[dict]:
        """Flatten finalized calls for feature/evidence/evaluation/attempt_import.py."""
        rows = []
        for turn in self.ledger.values():
            if turn.completion_status == "pending":
                continue
            for attempt in turn.attempts or ():
                if "_started" in attempt:
                    continue
                rows.append({
                    "session_id": turn.session, "turn_id": turn.turn,
                    "attempt_id": attempt["attempt_id"], "provider": attempt["provider"],
                    "model": attempt["model"], "status": attempt["status"],
                    "retry": attempt["retry"], "usage": dict(attempt["usage"]),
                })
        return rows

    def cancel_turn(self):
        self.active = False
        self.recognition = "idle"
        for clause in self.clauses.values():
            if clause.status == "started":
                if self.memory is not None and clause.thread_id and clause.end_sent:
                    self.late_clauses.append(clause)
                self.interrupted.append({"turn": clause.turn, "clause": clause.clause, "scene": clause.scene})
                clause.status = "cut"
        if self.viva:
            self.viva["hint_pending"] = False
        jobs = {task for task in (self.generation, self.tts) if task and not task.done()}
        for task in jobs:
            task.cancel()
        self.generation = self.tts = None
        return jobs

    def remember_code(self, scene):
        if self.memory is not None:
            identity = (scene["title"], scene["lines"])
            version = next((version for version, code in self.code_versions.items()
                            if (code["title"], code["lines"]) == identity), None)
            if version is None:
                version = max(self.code_versions, default=0) + 1
                self.code_versions[version] = deepcopy(scene)
                if len(self.code_versions) > 6:
                    del self.code_versions[next(iter(self.code_versions))]
            if version != self.code_version:
                self.previous_code = self.current_code
                self.code_version = version
            self.programming_language = programming_language(scene["title"])
        self.current_code = deepcopy(scene)
        self.code_failed = False

    def fail_playback(self):
        self.playback_cut_turn = self.turn
        for clause in self.clauses.values():
            if clause.status == "started":
                self.interrupted.append({"turn": clause.turn, "clause": clause.clause, "scene": clause.scene})
                clause.status = "cut"
            elif clause.status == "pending":
                clause.status = "cut"

    def register_background(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self.tasks.add(task)

        def forget(done):
            self.tasks.discard(done)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(forget)
        return task

    def register(self, coro, *, tts: bool = False) -> asyncio.Task:
        task = self.register_background(coro)
        if tts:
            self.tts = task
        else:
            self.generation = task
        return task

    def new_clause(self, turn: int, text: str = "", **details) -> ClauseState:
        if not self.current(turn) or self.clause >= 16:
            raise ValueError("Turn does not accept more clauses")
        self.clause += 1
        clause = ClauseState(turn, self.clause, text[:1024], question=self.question,
                             thread_id=self.active_context_id, sources=tuple(deepcopy(self.turn_sources)), **details)
        self.clauses[clause.clause] = clause
        return clause

    @staticmethod
    def record_completed(history, clause):
        if clause.text and not clause.transient:
            history.append({
                "turn": clause.turn, "clause": clause.clause, "question": clause.question,
                "text": clause.text, "formula": clause.formula, "topic": clause.topic,
                "calculation": {
                    **{key: clause.calculation[key] for key in ("value", "unit", "steps")},
                    "inputs": {
                        name: {"value": spec["value"], "unit": spec.get("unit", "")}
                        for name, spec in clause.calculation.get("request", {}).get("variables", {}).items()
                    },
                } if clause.calculation else None,
            })

    def late_receipt(self, event):
        for clause in self.late_clauses:
            if (event.turn, event.clause) != (clause.turn, clause.clause):
                continue
            if event.event == "playback.cut":
                self.late_clauses.remove(clause)
                return False  # Let the existing cut path record the frame once.
            if (event.event != "playback.complete" or event.frame + event.offset < clause.start
                    or event.samples is not None and event.samples != clause.sent_samples):
                return False
            self.late_clauses.remove(clause)
            history = self.lesson_states.get(clause.thread_id)
            if history is None or self.memory.get(clause.thread_id) is None:
                return False
            completed = history["completed"]
            ordered = list(completed)
            self.record_completed(ordered, clause)
            ordered.sort(key=lambda row: (row["turn"], row["clause"]))
            completed.clear()
            completed.extend(ordered)
            try:
                self.memory.update(clause.thread_id, recent=self.recent_exchanges(completed))
            except ValueError:
                LOG.warning("Topic context could not synchronize a delayed playback receipt")
            self.prune_lessons()
            for entry in self.interrupted:
                if (entry["turn"], entry["clause"]) == (event.turn, event.clause):
                    self.interrupted.remove(entry)
                    break
            return True
        return False

    def receipt(self, event: PlaybackReceipt) -> bool:
        if not self.accepts(event.session):
            return False
        if not self.current(event.turn):
            if self.late_receipt(event):
                return True
            if event.event == "playback.cut":
                for entry in reversed(self.interrupted):
                    if (event.turn, event.clause) == (entry["turn"], entry["clause"]) and "frame" not in entry:
                        entry.update({"frame": event.frame, "offset": event.offset})
                        return True
            return False
        clause = self.clauses.get(event.clause)
        if not clause or not clause.sent_samples or clause.thread_id != self.active_context_id:
            return False
        frame = event.frame + event.offset
        if event.event == "playback.start" and clause.status == "pending":
            clause.start = frame
            clause.status = "started"
            if not clause.transient:
                self.reviewed_sources = list(clause.sources)
            if self.first_playback_clause is None:
                self.first_playback_clause = clause.clause
            if clause.viva_hint_id is not None and self.viva and self.viva["id"] == clause.viva_hint_id:
                self.viva["used_hint"] = True
                self.viva["hint_pending"] = False
            if clause.scene is not None:
                self.visible = clause.scene
                if clause.scene.get('type') == 'code':
                    self.remember_code(clause.scene)
                self.last_visible_step = clause.scene.get("step")
                self.visible_clause = (clause.turn, clause.clause)
                if clause.cursor is not None:
                    self.visual_cursor = clause.cursor
                    self.search_visible_clause = self.visible_clause
            self.save_lesson()
            return True
        if event.event == "playback.cut" and clause.status == "cut":
            for entry in reversed(self.interrupted):
                if (event.turn, event.clause) == (entry["turn"], entry["clause"]) and "frame" not in entry:
                    entry.update({"frame": event.frame, "offset": event.offset})
                    return True
        if clause.status != "started" or frame < clause.start:
            return False
        if event.event == "playback.cut":
            clause.status = "cut"
            self.interrupted.append({"turn": clause.turn, "clause": clause.clause, "scene": clause.scene,
                                     "frame": event.frame, "offset": event.offset})
            return True
        if event.event != "playback.complete" or not clause.end_sent:
            return False
        if event.samples is not None and event.samples != clause.sent_samples:
            return False
        clause.status = "complete"
        if clause.transient:
            return True
        self.record_completed(self.completed, clause)
        if clause.scene is not None:
            self.completed_scene = clause.scene
            self.last_completed_step = clause.scene.get("step")
            self.completed_visual_clause = (clause.turn, clause.clause)
            if clause.cursor is not None:
                self.search_completed_clause = self.completed_visual_clause
        if clause.topic:
            self.topic = clause.topic
            if clause.topic not in self.topics:
                self.topics.append(clause.topic)
        if clause.learning_mode == "teach_back" and self.mode == "tutor":
            self.mode = "teach_back"
        if clause.viva_question:
            self.open_question(clause.viva_question, clause.turn, clause.clause)
        if clause.correction:
            self.remember_misconception(clause.correction, corrected=True, correction=clause.text)
        if clause.formula:
            self.formula = clause.formula
        if clause.calculation:
            self.calculation = clause.calculation
            self.variables = clause.calculation.get("variables", {})
            if clause.lesson_calculation:
                self.known_quantities.update(deepcopy(clause.calculation["request"]["variables"]))
        self.save_lesson()
        return True

    def begin_terms(self, terms: list[str], revision: int | None, topic: str | None = None) -> int | None:
        if self.pending_terms is not None:
            return None
        revision = self.terms_revision + 1 if revision is None else revision
        if revision <= self.terms_revision:
            return None
        self.pending_terms = (revision, terms.copy())
        self.pending_topic = topic.strip() if topic is not None else None
        return revision

    def abandon_terms(self):
        self.pending_terms = None
        self.pending_topic = None

    def confirm_terms(self, revision: int) -> bool:
        if self.pending_terms is None or self.pending_terms[0] != revision:
            return False
        self.terms_revision, self.terms = self.pending_terms
        if self.pending_topic and self.pending_topic != self.vocabulary_topic:
            self.vocabulary_topic = self.pending_topic
            if self.memory is None:
                self.topic = self.pending_topic
                self.visual_cursor = None
        self.abandon_terms()
        return True

    def context(self) -> dict:
        return {
            "topic": self.topic, "language": self.language, "mode": self.mode,
            "variables": self.variables, "formula": self.formula,
            "last_completed_step": self.last_completed_step,
            "weak_concepts": [key for key, corrected in self.misconceptions.items() if not corrected],
            "bookmarks": list(self.bookmarks)[-3:], "pending_doubts": list(self.doubts)[-3:],
        }

    def history(self) -> list[dict]:
        turns = {}
        if not self.recent_turns:
            return []
        for clause in self.completed:
            if clause["turn"] not in turns:
                turns[clause["turn"]] = [clause["question"], []]
            turns[clause["turn"]][1].append(clause["text"])
        messages = []
        for question, clauses in list(turns.values())[-self.recent_turns:]:
            if question:
                messages.append({"role": "user", "content": question[:512]})
            messages.append({"role": "assistant", "content": " ".join(clauses)[:1024]})
        return messages

    def full_history(self) -> list[dict]:
        """All receipt-confirmed conversational context for opt-in baseline runs."""
        turns = {}
        for clause in self.completed:
            if clause["turn"] not in turns:
                turns[clause["turn"]] = [clause["question"], []]
            turns[clause["turn"]][1].append(clause["text"])
        messages = []
        for question, clauses in turns.values():
            if question:
                messages.append({"role": "user", "content": question[:512]})
            messages.append({"role": "assistant", "content": " ".join(clauses)[:1024]})
        return messages

    def set_mode(self, value: str):
        if self.mode == value:
            return
        if self.viva is not None and self.viva["status"] == "pending":
            self.viva["status"] = "unresolved" if self.viva["attempts"] else "abandoned"
        self.viva = None
        self.mode = value

    def open_question(self, question: dict, turn: int, clause: int):
        # Member 3 may propose a private, rubric-backed question through TutorTurn.
        # Core activates it only at the playback receipt, then owns its public ID
        # and subsequent scoring lifecycle.
        if question.get("speech_question") is not None and self.mode == "tutor":
            self.mode = "viva"
        if self.mode not in {"viva", "teach_back"}:
            return
        if self.viva is not None and self.viva["status"] == "pending":
            self.viva["status"] = "unresolved" if self.viva["attempts"] else "abandoned"
        self.viva = {
            **question, "id": f"{turn}:{clause}", "turn": turn,
            "used_hint": False, "hint_pending": False, "attempts": [], "status": "pending",
            "original": None, "latest_answer": None, "has_unresolved_attempt": False,
        }
        self.learning.append(self.viva)

    def record_answer(self, text: str, result: str, source: str):
        question = self.viva
        if question is None or question["status"] != "pending":
            return None
        if any(item["turn"] == self.turn for item in question["attempts"]):
            return None
        status = result
        if result == "correct":
            status = "assisted" if question["used_hint"] else "independent"
            question["status"] = status
        answer = text[:512]
        if question["original"] is None:
            question["original"] = answer
        question["latest_answer"] = answer
        question["has_unresolved_attempt"] |= result == "unresolved"
        question["attempts"] = [
            *question["attempts"][-7:],
            {"turn": self.turn, "text": answer, "status": status, "source": source},
        ]
        return status

    def learning_snapshot(self) -> list[dict]:
        public = ("id", "turn", "topic", "prompt", "status", "used_hint", "attempts", "kind", "text", "feedback", "original", "latest_answer")
        return [{key: record[key] for key in public if key in record} for record in self.learning]

    def public_viva(self) -> dict:
        active = self.viva if self.mode in {"viva", "teach_back"} and self.viva and self.viva["status"] == "pending" else None
        history = []
        for source, record in zip(self.learning, self.learning_snapshot()):
            if "id" not in record:
                continue
            status = record["status"]
            if status in {"pending", "unresolved"} and record["attempts"]:
                status = "unresolved" if source["has_unresolved_attempt"] else "ungraded"
            entry = {**record, "status": status, "question": record["prompt"]}
            if status in {"independent", "assisted"} and record["latest_answer"] != record["original"]:
                entry["correction"] = record["latest_answer"]
            history.append(entry)
        return {
            "counts": self.viva_counts(), "active_question": active["id"] if active else None,
            "prompt": active["prompt"] if active else None, "history": history,
            "hint_used": bool(active and active["used_hint"]),
            "hint_available": bool(active and not active["used_hint"] and not active["hint_pending"]),
        }

    def viva_counts(self) -> dict:
        counts = {"independent": 0, "assisted": 0, "unresolved": 0, "ungraded": 0}
        for record in self.learning:
            if not record.get("prompt") or not record.get("attempts"):
                continue
            status = record["status"]
            if status in {"independent", "assisted"}:
                counts[status] += 1
            elif not record["has_unresolved_attempt"]:
                counts["ungraded"] += 1
            else:
                counts["unresolved"] += 1
        return counts

    def remember_misconception(self, concept: str, corrected: bool = False, correction: str = "") -> None:
        key = " ".join(concept.casefold().split())[:160]
        if key:
            if key not in self.misconceptions and len(self.misconceptions) >= 24:
                oldest = next(iter(self.misconceptions))
                del self.misconceptions[oldest]
                self.mistake_rows.pop(oldest, None)
            self.misconceptions[key] = corrected or self.misconceptions.get(key, False)
            row = self.mistake_rows.setdefault(key, {"turn": self.turn, "original": concept[:160]})
            if correction:
                row["correction"] = correction

    def notes(self, viva: dict) -> dict:
        formulas, examples = [], []
        for clause in self.completed:
            ids = {"turn": clause["turn"], "clause": clause["clause"]}
            if clause["formula"]:
                formulas.append({**ids, "text": clause["formula"]})
            if calculation := clause["calculation"]:
                examples.append({**ids, **calculation, "text": " · ".join(calculation["steps"])})
        return {
            "formulas": formulas, "examples": examples, "mistakes": list(self.mistake_rows.values()),
            "doubts": list(self.doubts), "bookmarks": list(self.bookmarks), "viva": viva["history"],
        }

    def snapshot(self) -> dict:
        self.revision += 1
        viva = self.public_viva()
        return {
            **self.context(),
            **({"context": self.public_context()} if self.memory is not None else {}),
            "session": self.id, "turn": self.turn, "revision": self.revision,
            "evaluation_mode": getattr(self, "evaluation_mode", "optimized"),
            "detected": self.detected, "preference": self.preference,
            "keyterms": self.terms.copy(), "terms_revision": self.terms_revision,
            "pending_terms": self.pending_terms, "pending_topic": self.pending_topic,
            "vocabulary_topic": self.vocabulary_topic, "visible": self.visible,
            "last_visible_step": self.last_visible_step, "completed_scene": self.completed_scene,
            "completed": list(self.completed), "interrupted": list(self.interrupted),
            "bookmarks": list(self.bookmarks), "pending_doubts": list(self.doubts),
            "learning": self.learning_snapshot(), "misconceptions": self.misconceptions.copy(),
            "topics": list(self.topics), "revision_topics": list(self.topics),
            "viva": viva, "notes": self.notes(viva),
            "corrected_misconceptions": [key for key, corrected in self.misconceptions.items() if corrected],
            "usage": self.usage.snapshot(),
            "token_ledger": [row.export() for row in self.ledger.values()],
            "token_attempts": self.attempt_export(), "health": self.health,
        }

    def reset(self):
        self.cancel_turn()
        if self.memory is not None:
            self.memory.reset()
        self.clear_state()
        self.touch()

    async def close(self):
        self.closed = True
        self.cancel_turn()
        jobs = set(self.tasks)
        for task in jobs:
            task.cancel()
        if jobs:
            await asyncio.wait(jobs, timeout=2)
        if self.memory is not None:
            self.memory.reset()
            self.clear_state()

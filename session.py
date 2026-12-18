"""Connection-owned state. Mutations are synchronous on the owning asyncio loop."""
import asyncio
from collections import deque
from dataclasses import dataclass, field
from time import monotonic
from uuid import uuid4

from contracts import PlaybackReceipt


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
    question: str = ""
    samples: int = 0
    sent_samples: int = 0
    end_sent: bool = False
    start: int | None = None
    status: str = "pending"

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


class Session:
    def __init__(self, *, recent_turns: int = 2, idle_seconds: float = 900):
        self.id = uuid4().hex
        self.turn = 0
        self.started = self.last_activity = monotonic()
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
        self.mode = "tutor"
        self.topic = None
        self.terms = []
        self.terms_revision = 0
        self.pending_terms = None
        self.clauses: dict[int, ClauseState] = {}
        self.completed = deque(maxlen=48)
        self.interrupted = deque(maxlen=12)
        self.visible = None
        self.completed_scene = None
        self.last_visible_step = None
        self.last_completed_step = None
        self.visual_cursor = None
        self.visible_clause = None
        self.completed_visual_clause = None
        self.calculation = None
        self.formula = None
        self.variables = {}
        self.viva = None
        self.learning = deque(maxlen=32)
        self.misconceptions = {}
        self.bookmarks = deque(maxlen=12)
        self.doubts = deque(maxlen=12)
        self.slow = False
        self.usage = Usage()
        self.latency = deque(maxlen=128)
        self.turn_times = {}
        self.health = "connecting"
        self.question = ""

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
        self.turn = turn
        self.active = True
        self.clause = 0
        self.clauses.clear()
        self.turn_times.clear()
        self.recognition = "speaking"
        self.question = ""
        self.touch()
        return True

    def cancel_turn(self):
        self.active = False
        self.recognition = "idle"
        for clause in self.clauses.values():
            if clause.status == "started":
                self.interrupted.append({"turn": clause.turn, "clause": clause.clause, "scene": clause.scene})
                clause.status = "cut"
        jobs = {task for task in (self.generation, self.tts) if task and not task.done()}
        for task in jobs:
            task.cancel()
        self.generation = self.tts = None
        return jobs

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
        clause = ClauseState(turn, self.clause, text[:1024], question=self.question, **details)
        self.clauses[clause.clause] = clause
        return clause

    def receipt(self, event: PlaybackReceipt) -> bool:
        if not self.accepts(event.session) or not self.current(event.turn):
            return False
        clause = self.clauses.get(event.clause)
        if not clause or not clause.sent_samples:
            return False
        frame = event.frame + event.offset
        if event.event == "playback.start" and clause.status == "pending":
            clause.start = frame
            clause.status = "started"
            if clause.scene is not None:
                self.visible = clause.scene
                self.last_visible_step = clause.scene.get("step")
                self.visible_clause = (clause.turn, clause.clause)
                if clause.cursor is not None:
                    self.visual_cursor = clause.cursor
            return True
        if clause.status != "started" or frame < clause.start:
            return False
        if event.event == "playback.cut":
            clause.status = "cut"
            self.interrupted.append({"turn": clause.turn, "clause": clause.clause, "scene": clause.scene})
            return True
        if event.event != "playback.complete" or not clause.end_sent or frame <= clause.start:
            return False
        clause.status = "complete"
        if clause.text:
            self.completed.append({
                "turn": clause.turn, "clause": clause.clause, "question": clause.question,
                "text": clause.text, "formula": clause.formula,
            })
        if clause.scene is not None:
            self.completed_scene = clause.scene
            self.last_completed_step = clause.scene.get("step")
            self.completed_visual_clause = (clause.turn, clause.clause)
        if clause.topic:
            self.topic = clause.topic
        if clause.formula:
            self.formula = clause.formula
        if clause.calculation:
            self.calculation = clause.calculation
            self.variables = clause.calculation.get("variables", {})
        return True

    def begin_terms(self, terms: list[str], revision: int | None) -> int | None:
        if self.pending_terms is not None:
            return None
        revision = self.terms_revision + 1 if revision is None else revision
        if revision <= self.terms_revision:
            return None
        self.pending_terms = (revision, terms.copy())
        return revision

    def confirm_terms(self, revision: int) -> bool:
        if self.pending_terms is None or self.pending_terms[0] != revision:
            return False
        self.terms_revision, self.terms = self.pending_terms
        self.pending_terms = None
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

    def remember_misconception(self, concept: str, corrected: bool = False) -> None:
        key = " ".join(concept.casefold().split())[:160]
        if key:
            if key not in self.misconceptions and len(self.misconceptions) >= 24:
                del self.misconceptions[next(iter(self.misconceptions))]
            self.misconceptions[key] = corrected or self.misconceptions.get(key, False)

    def snapshot(self) -> dict:
        return {
            **self.context(), "detected": self.detected, "preference": self.preference,
            "keyterms": self.terms.copy(), "terms_revision": self.terms_revision,
            "pending_terms": self.pending_terms, "visible": self.visible,
            "last_visible_step": self.last_visible_step, "completed_scene": self.completed_scene,
            "completed": list(self.completed), "interrupted": list(self.interrupted),
            "bookmarks": list(self.bookmarks), "pending_doubts": list(self.doubts),
            "learning": list(self.learning), "misconceptions": self.misconceptions.copy(),
            "viva": self.viva, "usage": self.usage.snapshot(), "health": self.health,
        }

    def reset(self):
        self.cancel_turn()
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

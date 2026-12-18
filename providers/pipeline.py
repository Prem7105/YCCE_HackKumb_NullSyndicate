"""Tutor pipeline using the starter callable and browser event contract."""

import asyncio
from contextlib import aclosing
from dataclasses import dataclass

from contracts import SAMPLE_RATE

from .chat import ChatAttempt, ChatProvider, TokenUsage
from .clauses import ClauseChunker
from .errors import ProviderError
from .tts import BulbulTTS, check_cancelled

_LANGUAGES = {"hi-IN": "Hindi in Devanagari", "mr-IN": "Marathi in Devanagari", "en-IN": "English"}


@dataclass(frozen=True)
class TutorResult:
    provider: str
    model: str
    usage: TokenUsage | None
    attempt: ChatAttempt | None = None


async def tutor(ui, headers, http, turn, lang, history, *, chat=None, tts=None,
                is_current=None, timeout=25, session_id=None, retry=False, on_attempt=None):
    """Stream one answer. The session cancels this task on speech onset.

    Optionally pass is_current(turn) as a second check against the session's
    active turn. The browser still filters already-sent packets by turn ID.
    """
    from stem_scope import SCOPE_RULE
    system = SCOPE_RULE + f"""Teach STEM in conversational {_LANGUAGES[lang]}.
Keep English technical terms in English. Start with the answer or a useful question.
Use at most two short sentences by default. Explain further when the learner asks.
Say numbers, units and math operators as you would aloud. Use plain speech only.
Keep JSON, Markdown, raw code and formulas out of the spoken explanation.
For code questions explain the idea in speech. Ask one question if a value or assumption is ambiguous.
If useful, put a single plain-text formula, code line or concept on a separate final line starting with |.
Everything after that marker is visual and will not be spoken."""
    owner = asyncio.current_task()
    chat = chat if chat is not None else ChatProvider.from_env(http, headers)
    tts = tts if tts is not None else BulbulTTS(headers)
    chunker = ClauseChunker(lang)
    queue = asyncio.Queue(maxsize=4)
    spoken = []
    usage = None
    attempt = None
    messages = [dict(message) for message in history[-6:]]

    def check_turn():
        check_cancelled()
        if not owner.cancelling() and is_current is not None and not is_current(turn):
            owner.cancel()
        if owner.cancelling():
            raise asyncio.CancelledError

    async def speak():
        async with tts.connect(lang, SAMPLE_RATE) as voice:
            while (clause := await queue.get()) is not None:
                check_turn()
                async with aclosing(voice.synthesize(clause)) as audio:
                    async for chunk in audio:
                        check_turn()
                        await ui.send_json({"kind": "pcm", "turn": turn, "audio": chunk})
                check_turn()
                spoken.append(clause)

    def capture(finalized):
        nonlocal attempt
        attempt = finalized
        if on_attempt is not None:
            on_attempt(finalized.as_record())

    check_turn()
    try:
        async with asyncio.timeout(timeout):
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(speak())
                if isinstance(chat, ChatProvider):
                    stream = chat.stream(system, messages, session_id=session_id, turn_id=turn,
                                         retry=retry, on_attempt=capture)
                else:
                    stream = chat.stream(system, messages)
                async with aclosing(stream) as deltas:
                    async for delta in deltas:
                        check_turn()
                        if delta.usage is not None:
                            usage = delta.usage
                        for clause in chunker.feed(delta.text):
                            await queue.put(clause)
                for clause in chunker.finish():
                    await queue.put(clause)
                await queue.put(None)
            check_turn()
            if not spoken:
                raise ProviderError("tutor", "missing_spoken_content")
            if chunker.card:
                await ui.send_json({"kind": "card", "turn": turn, "text": chunker.card})
            check_turn()
    except TimeoutError:
        raise ProviderError("tutor", "timeout") from None
    except ExceptionGroup as errors:
        if len(errors.exceptions) == 1:
            raise errors.exceptions[0] from None
        raise
    history.append({"role": "assistant", "content": " ".join(spoken)})
    return TutorResult(chat.provider, chat.model, usage, attempt)

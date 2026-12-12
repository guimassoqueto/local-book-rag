"""Answers questions from retrieved passages, with every claim traceable to its source."""

import logging
import re
from collections.abc import Generator, Iterator, Sequence
from dataclasses import dataclass, replace
from time import perf_counter

from app.config.settings import RetrievalConfig, Settings
from app.errors import BookRagError, GenerationError
from app.generation.base import (
    FINISHED_BY_LENGTH,
    Attempt,
    AttemptFailed,
    Generation,
    GenerationParameters,
    LLMProvider,
    Message,
    TextDelta,
)
from app.generation.choices import ModelChoices, failed_attempt, moves_on
from app.generation.citations import Citation, normalize_citations, resolve_citations
from app.generation.downloads import file_name, name_part
from app.generation.prompts import (
    NO_EVIDENCE_MARKER,
    abstention_check_messages,
    format_passage,
    question_answering_messages,
)
from app.ingestion.chunker import Chunk
from app.ingestion.language import known_language, question_language
from app.retrieval.base import Passage, RetrievalFilters
from app.retrieval.pipeline import RetrievalResult
from app.services.retrieval_service import RetrievalService
from app.utils.logging import get_logger, log_event, new_execution_id

logger = get_logger("generation.questions")

# The answer when no passage could be given to a model, which then isn't asked: the application writes
# it, in the language the model would have been told to answer in (.specify/bugs/english-only-strings).
_NOTHING_RETRIEVED = {
    "English": "The selected sources hold no passage that could answer this question.",
    "Portuguese": "As fontes selecionadas não têm nenhum trecho que possa responder a esta pergunta.",
    "Spanish": "Las fuentes seleccionadas no contienen ningún pasaje que pueda responder a esta pregunta.",
    "French": "Les sources sélectionnées ne contiennent aucun passage qui puisse répondre à cette question.",
    "German": "Die ausgewählten Quellen enthalten keine Textstelle, die diese Frage beantworten könnte.",
    "Italian": "Le fonti selezionate non contengono alcun passaggio che possa rispondere a questa domanda.",
}
NOTHING_RETRIEVED = _NOTHING_RETRIEVED["English"]


def answer_language(question: str, language: str | None) -> str | None:
    """The language a model is told to answer in, when the application has texts in it: the one
    chosen, or the question's, as question_answering_messages() tells it. None for any other.

    Args:
        question: what was asked.
        language: the language to answer in, a name in any case or a code such as `pt`. None means
            the question's.
    """
    return known_language(language or question_language(question))


def nothing_retrieved(question: str, language: str | None) -> str:
    """The answer when no passage could be given to a model, in the language it would have answered
    in; English when the application has no sentence in that one."""
    return _NOTHING_RETRIEVED.get(answer_language(question, language) or "English", NOTHING_RETRIEVED)


# gpt-oss can write the marker's hyphen as a non-breaking one (U+2011), or as another dash, and
# another local model translated the marker itself, as [NO-EVIDÊNCIA]. Both read as the marker.
_DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-"))
_MARKER_START = NO_EVIDENCE_MARKER[: NO_EVIDENCE_MARKER.index("EVID") + len("EVID")]
_MARKER = re.compile(re.escape(_MARKER_START) + r"\w{0,12}\]", re.IGNORECASE)
_MAX_MARKER_LENGTH = 30  # held back no longer than this while it could still be the marker

# The check's verdict is its first word, whatever surrounds it: **No**, "YES." and the like. NO
# means the reply gives nothing that was asked: an abstention. Matching the word anywhere would
# misread an explanation, where "no" is a common word.
_VERDICT = re.compile(r"\W*(YES|NO)\b", re.IGNORECASE)

_OPENING_BRACKETS = "【［〔"
_CLOSING_BRACKETS = "】］〕"
_MAX_CITATION_LENGTH = 40  # a bracket still open after this many characters isn't a citation


@dataclass(frozen=True)
class Answer:
    """An answer and everything that explains it.

    Attributes:
        question: what was asked.
        text: the answer, without the model's reasoning.
        citations: the sources it relies on, the passages they point to being in `passages`.
        invented_citations: numbers it cited that match no passage.
        insufficient_evidence: the model said the sources can't answer the question.
        retrieval: the search behind it, with every candidate and score.
        passages: the passages that fit in the context, in the order they were numbered.
        messages: the exact prompt.
        thinking: the model's reasoning, for inspection.
        generation: the inference's statistics. None when no inference was needed.
        total_seconds: the whole operation.
        model: the model that wrote the answer, as its provider reported it; when none was
            called, the first of the sequence.
        provider: its provider's name.
        attempts: the failures before it, in order.
        check: the reply check's generation, when the model's profile asked for one: None when none
            was made, or when its call failed.
    """

    question: str
    text: str
    citations: tuple[Citation, ...]
    invented_citations: tuple[int, ...]
    insufficient_evidence: bool
    retrieval: RetrievalResult
    passages: tuple[Passage, ...]
    messages: tuple[Message, ...]
    thinking: str
    generation: Generation | None
    total_seconds: float
    model: str
    provider: str
    attempts: tuple[Attempt, ...] = ()
    check: Generation | None = None

    @property
    def tokens(self) -> tuple[int, int] | None:
        """The tokens read and generated by the reply and its check together, both of which its
        provider bills, as a benchmark's rows count them (.specify/bugs/reply-check-tokens). None
        when no model wrote it."""
        if self.generation is None:
            return None
        calls = [self.generation.stats] + ([self.check.stats] if self.check is not None else [])
        return sum(stats.prompt_tokens for stats in calls), sum(stats.completion_tokens for stats in calls)


@dataclass(frozen=True)
class AnswerFile:
    """An answer as a Markdown file of its own, which the Chat tab downloads with the ensemble on
    (specs/013-llm-ensemble).

    Attributes:
        name: the file's name, with `.md`: `answer_` and the question's words, then a panel
            member's model.
        text: the question as a title, the answer as the tab shows it, the sources it cites, and a
            closing note naming the model that wrote it.
    """

    name: str
    text: str


@dataclass(frozen=True)
class AnswerParts:
    """What a downloaded answer is made of, which a vault's entry is written from too
    (specs/016-obsidian-vault, research.md R13).

    Attributes:
        question: the question, its whitespace collapsed.
        text: the answer as the tab shows it.
        sources: a line for each source it cites, `[n] reference`, in the order of their numbers.
        invented: the warning naming the numbers that point to no passage, or None.
        note: the closing note, naming the model that wrote it.
    """

    question: str
    text: str
    sources: tuple[str, ...]
    invented: str | None
    note: str


@dataclass(frozen=True)
class Reply:
    """What a model's reply says, whichever way that model writes it."""

    text: str
    citations: tuple[Citation, ...]
    invented_citations: tuple[int, ...]
    insufficient_evidence: bool


def read_reply(generation: Generation | None, chunks: Sequence[Chunk]) -> Reply:
    """Read a finished generation against the passages it was given.

    Raises:
        GenerationError: the model produced no answer.
    """
    text, insufficient = _read_marker(normalize_citations(_usable_text(generation)))
    citations, invented = resolve_citations(text, chunks)
    return Reply(text, tuple(citations), tuple(invented), insufficient)


def check_abstention(llm: LLMProvider, question: str, reply: Reply, parameters: GenerationParameters) -> Reply:
    """Read a reply without the marker again for an abstention in words, if the model's profile asks.

    Some models sometimes abstain without the no-evidence marker: asked who did something, they
    reply that the passages say only "someone". Rewording the prompt made gpt-oss abstain on
    questions its passages answer (.specify/bugs/unmarked-abstentions), so the model that wrote the
    reply reads it again instead, without the passages. The application shows an abstention only
    once the reply is finished, so one recognized here is shown as any other.

    A verdict that can't be read, a failed call, or a check too long for the context leaves the
    reply an answer, and is logged: a check must never cost the reader an answer.

    Args:
        llm: the model that wrote the reply, whose profile says whether to check.
        question: what was asked.
        reply: the reply, as read_reply() read it.
        parameters: the reply's parameters. The check keeps its token limit, at temperature 0.
    """
    return abstention_checked(llm, question, reply, parameters)[0]


def abstention_checked(
    llm: LLMProvider, question: str, reply: Reply, parameters: GenerationParameters
) -> tuple[Reply, Generation | None]:
    """check_abstention()'s reply, and the check's own generation: None when no check was made, or
    when its call failed. A benchmark counts its tokens and time beside the reply's, since its
    provider bills them too (specs/013-llm-ensemble, FR-031)."""
    if reply.insufficient_evidence or not llm.check_abstentions:
        return reply, None
    messages = abstention_check_messages(question, reply.text)
    needed = sum(llm.count_tokens(message.content) for message in messages) + parameters.max_tokens
    if needed > llm.context_size():
        log_event(logger, "abstention check skipped", logging.WARNING, model=llm.model, reason="context")
        return reply, None
    try:
        check = llm.generate(messages, replace(parameters, temperature=0))
    except BookRagError as exc:
        log_event(logger, "abstention check skipped", logging.WARNING, model=llm.model, reason=type(exc).__name__)
        return reply, None
    verdict = _VERDICT.match(check.text)
    if verdict is None:
        log_event(logger, "abstention check skipped", logging.WARNING, model=llm.model, reason="unreadable")
        return reply, check
    return replace(reply, insufficient_evidence=verdict.group(1).upper() == "NO"), check


def invented_note(numbers: Sequence[int]) -> str:
    """What is said under an answer's sources when the model cited numbers that match no passage it was
    given: in the tab, in the download and in a vault note alike (specs/016-obsidian-vault, SC-008)."""
    return f"⚠️ The model cited sources that don't exist: {', '.join(str(number) for number in numbers)}."


def answer_text(parts: AnswerParts) -> str:
    """A downloaded answer's text: the question as its title, the answer, its sources, the numbers that
    point to no passage, and the closing note after a rule."""
    blocks = [f"# {parts.question}", parts.text]
    if parts.sources:
        blocks.append("## Sources\n\n" + "\n".join(f"- {line}" for line in parts.sources))
    if parts.invented:
        blocks.append(parts.invented)
    blocks += ["---", parts.note]
    return "\n\n".join(blocks) + "\n"


class QuestionAnsweringService:
    def __init__(self, settings: Settings, retrieval: RetrievalService, models: ModelChoices) -> None:
        self._settings = settings
        self._retrieval = retrieval
        self._models = models

    def label_of(self, provider: str) -> str:
        return self._models.label_of(provider)

    def origin_of(self, provider: str) -> str:
        return self._models.origin_of(provider)

    def answer_file(self, answer: Answer, note: str | None = None, author: str | None = None) -> AnswerFile | None:
        """The answer as a Markdown file to download, made from the answer alone, as a summary's is,
        or None when no model wrote it: nothing was retrieved, or, in an ensemble, every member
        found nothing.

        The file has left the tab behind, so it carries what the tab shows around the answer: the
        question as its title, the sources it cites, which its numbers point to, the numbers that
        point to no passage, which the tab warns of too, and a closing note naming the model that
        wrote it.

        Args:
            answer: the answer.
            note: the closing note, in place of the one naming the model that wrote it.
            author: a model to name at the end of the file's name too: a panel member's, whose
                answer would otherwise have the final one's name.
        """
        parts = self.answer_parts(answer, note)
        if parts is None:
            return None
        question = name_part(answer.question)
        head = f"answer_{question}" if question else "answer"
        return AnswerFile(file_name(head, [name_part(author)] if author else []), answer_text(parts))

    def answer_parts(self, answer: Answer, note: str | None = None) -> AnswerParts | None:
        """What the answer's file is made of, or None when no model wrote it (research.md R13).

        Args:
            answer: the answer.
            note: the closing note, in place of the one naming the model that wrote it.
        """
        if answer.generation is None:
            return None
        return AnswerParts(
            question=" ".join(answer.question.split()),
            text=answer.text.strip(),
            sources=tuple(f"[{citation.number}] {citation.reference}" for citation in answer.citations),
            invented=invented_note(answer.invented_citations) if answer.invented_citations else None,
            note=note or f"Written by `{answer.model}`, {self.origin_of(answer.provider)}.",
        )

    def answer(
        self,
        question: str,
        filters: RetrievalFilters,
        language: str | None = None,
        retrieval_config: RetrievalConfig | None = None,
        model: str | None = None,
        fallbacks: Sequence[str] = (),
    ) -> Answer:
        """Answer a question. See stream()."""
        for event in self.stream(question, filters, language, retrieval_config, model, fallbacks):
            if isinstance(event, Answer):
                return event
        raise AssertionError("stream() always ends with an Answer")

    def stream(
        self,
        question: str,
        filters: RetrievalFilters,
        language: str | None = None,
        retrieval_config: RetrievalConfig | None = None,
        model: str | None = None,
        fallbacks: Sequence[str] = (),
    ) -> Iterator[RetrievalResult | TextDelta | AttemptFailed | Answer]:
        """Answer a question, reporting progress as it happens.

        The search runs once, and each model of the sequence gets its passages, in the same order,
        fitted to its own context, until one answers (FR-011, FR-017).

        Args:
            question: what was asked.
            filters: where to look.
            language: the language to answer in. None means the question's.
            retrieval_config: a strategy other than the configured one, for experiments.
            model: the model picked for the question. None means the local model.
            fallbacks: the cloud models to ask, in order, if it fails, before the local model.

        Yields:
            The retrieval result; then, for each model asked, its text as it arrives and, if it
            fails, an AttemptFailed, which withdraws that text; then the Answer.

        Raises:
            ModelChoiceError: the sequence is refused, before anything is searched or sent.
            AllModelsFailedError: the local model failed after other models did.
            GenerationError: the local model, asked alone, produced no answer; it raises what it
                raises on its own otherwise.
        """
        started = perf_counter()
        sequence = self._models.sequence(model, fallbacks)
        result = self.search(question, filters, retrieval_config)
        yield result
        yield from self.stream_from(result, sequence, question, language, started)

    def search(
        self, question: str, filters: RetrievalFilters, retrieval_config: RetrievalConfig | None = None
    ) -> RetrievalResult:
        """The search behind a question, which runs once whatever models answer it."""
        return self._retrieval.search(question, filters, retrieval_config)

    def stream_from(
        self,
        result: RetrievalResult,
        sequence: Sequence[LLMProvider],
        question: str,
        language: str | None,
        started: float,
        execution_id: str | None = None,
    ) -> Iterator[TextDelta | AttemptFailed | Answer]:
        """Answer from a search already made: what stream() yields after it.

        Args:
            result: the search.
            sequence: the models to ask, in order, until one answers.
            question: what was asked.
            language: the language to answer in. None means the question's.
            started: when the request started, for the answer's total time.
            execution_id: the request's, when it is an ensemble's, whose members logged under it; a
                new one otherwise.

        Raises:
            As stream() does, but ModelChoiceError: the sequence is given.
        """
        execution_id = execution_id or new_execution_id()
        frame = question_answering_messages(question, [], language)
        attempts: list[Attempt] = []
        for position, llm in enumerate(sequence, start=1):
            passages = self.fit_passages(llm, result.passages, frame)
            if not passages:
                yield self._nothing_retrieved(question, language, result, llm, attempts, started)
                return
            chunks = [passage.chunk for passage in passages]
            messages = question_answering_messages(question, chunks, language)
            try:
                generation, reply, check = yield from self.reply_stream(llm, question, messages, chunks)
            except BookRagError as exc:
                last = position == len(sequence)
                if (last and not attempts) or not (last or moves_on(exc)):
                    raise
                attempt = failed_attempt(llm, exc)
                attempts.append(attempt)
                log_event(
                    logger,
                    "model failed",
                    logging.WARNING,
                    execution_id=execution_id,
                    provider=attempt.provider,
                    model=attempt.model,
                    reason=attempt.reason.value,
                    position=position,
                )
                if last:
                    raise self._models.all_failed(attempts, exc) from exc
                following = sequence[position]
                yield AttemptFailed(attempt, following.model, following.provider)
                continue

            answer = Answer(
                question=question,
                text=reply.text,
                citations=reply.citations,
                invented_citations=reply.invented_citations,
                insufficient_evidence=reply.insufficient_evidence,
                retrieval=result,
                passages=tuple(passages),
                messages=tuple(messages),
                thinking=generation.thinking,
                generation=generation,
                total_seconds=perf_counter() - started,
                model=generation.stats.model,
                provider=llm.provider,
                attempts=tuple(attempts),
                check=check,
            )
            read, generated = answer.tokens or (None, None)
            # One event at the end: Gradio resumes this generator from different contexts, which
            # rules out the `operation` context manager. It never carries the text of a book or a
            # question.
            log_event(
                logger,
                "question answered",
                execution_id=execution_id,
                operation="answer_question",
                books=sorted({chunk.book_id for chunk in chunks}),
                model=generation.stats.model,
                provider=llm.provider,
                failed_attempts=len(attempts),
                retrieved_passages=len(result.candidates),
                context_passages=len(passages),
                prompt_tokens=read,
                completion_tokens=generated,
                insufficient_evidence=reply.insufficient_evidence,
                duration_seconds=answer.total_seconds,
            )
            yield answer
            return

    def reply_stream(
        self, llm: LLMProvider, question: str, messages: Sequence[Message], chunks: Sequence[Chunk]
    ) -> Generator[TextDelta, None, tuple[Generation, Reply, Generation | None]]:
        """Stream one model's reply through the marker and citation filters, then read it, and check
        it for an abstention in words when the model's profile asks.

        Returns:
            The generation; the reply as read against the passages, numbered from 1 in `chunks`'
            order; and the reply check's generation, None when none was made or its call failed,
            whose tokens the request logs with the reply's (.specify/bugs/reply-check-tokens).

        Raises:
            BookRagError: what the model raises, or GenerationError for a reply without text.
        """
        generation: Generation | None = None
        marker = _MarkerFilter()
        citations = _CitationFilter()
        for event in llm.stream(messages, self.parameters()):
            if isinstance(event, Generation):
                generation = event
            elif visible := citations.feed(marker.feed(event.text)):
                yield TextDelta(visible)
        if leftover := citations.feed(marker.flush()) + citations.flush():
            yield TextDelta(leftover)

        reply, check = abstention_checked(llm, question, read_reply(generation, chunks), self.parameters())
        assert generation is not None  # read_reply() raises without one
        return generation, reply, check

    def _nothing_retrieved(
        self,
        question: str,
        language: str | None,
        result: RetrievalResult,
        llm: LLMProvider,
        attempts: Sequence[Attempt],
        started: float,
    ) -> Answer:
        return Answer(
            question=question,
            text=nothing_retrieved(question, language),
            citations=(),
            invented_citations=(),
            insufficient_evidence=True,
            retrieval=result,
            passages=(),
            messages=(),
            thinking="",
            generation=None,
            total_seconds=perf_counter() - started,
            model=llm.model,
            provider=llm.provider,
            attempts=tuple(attempts),
        )

    def parameters(self) -> GenerationParameters:
        """The question-answering task's parameters, which every model answering a question gets."""
        task = self._settings.generation.question_answering
        llm = self._settings.llm
        return GenerationParameters(
            temperature=llm.temperature if task.temperature is None else task.temperature,
            max_tokens=task.max_tokens or llm.max_tokens,
        )

    def budget(self, llm: LLMProvider) -> int:
        """The tokens a prompt may take in a model's window: its context, less the safety margin and
        the reply's limit."""
        margin = self._settings.generation.context.safety_margin
        return int(llm.context_size() * (1 - margin)) - self.parameters().max_tokens

    def fit_passages(
        self, llm: LLMProvider, passages: Sequence[Passage], frame: Sequence[Message], reserve: int = 0
    ) -> list[Passage]:
        """Keep the best passages that fit the model's context, since Ollama silently cuts a prompt
        that doesn't.

        A cut prompt would still get an answer, from whatever text happened to survive.

        Args:
            llm: the model the prompt goes to.
            passages: the candidates, best first.
            frame: the prompt without its passages.
            reserve: tokens to set aside besides the frame, such as the answers a synthesis adds.
        """
        budget = self.budget(llm) - reserve - sum(llm.count_tokens(message.content) for message in frame)

        selected: list[Passage] = []
        for number, passage in enumerate(passages, start=1):
            cost = llm.count_tokens(format_passage(number, passage.chunk))
            if cost > budget:
                break
            budget -= cost
            selected.append(passage)
        return selected


class _MarkerFilter:
    """Holds a reply's first characters back until they can't be the no-evidence marker."""

    def __init__(self) -> None:
        self._held = ""
        self._decided = False

    def feed(self, text: str) -> str:
        if self._decided:
            return text
        self._held += text
        reply = self._held.lstrip()
        if length := _marker_length(reply):
            self._decided = True
            return reply[length:].lstrip()
        if _could_become_marker(reply):
            return ""
        self._decided = True
        return self._held

    def flush(self) -> str:
        return "" if self._decided else self._held


class _CitationFilter:
    """Normalizes citations as they stream, holding one back until it closes.

    `gpt-oss` cites as `【3】`, and the parts can arrive in separate pieces. Without this, the text
    streamed to a reader would cite differently from the finished answer and its list of sources.
    """

    def __init__(self) -> None:
        self._held = ""

    def feed(self, text: str) -> str:
        self._held += text
        opening = max(self._held.rfind(bracket) for bracket in _OPENING_BRACKETS)
        unclosed = opening >= 0 and not any(bracket in self._held[opening:] for bracket in _CLOSING_BRACKETS)
        if unclosed and len(self._held) - opening < _MAX_CITATION_LENGTH:
            ready, self._held = self._held[:opening], self._held[opening:]
        else:
            ready, self._held = self._held, ""
        return normalize_citations(ready)

    def flush(self) -> str:
        held, self._held = self._held, ""
        return normalize_citations(held)


def _usable_text(generation: Generation | None) -> str:
    """The reply's text. A reply without text raises with its stats, whose tokens were billed."""
    if generation is None or not generation.text.strip():
        stats = generation.stats if generation else None
        if stats is not None and stats.finish_reason == FINISHED_BY_LENGTH:
            raise GenerationError(
                "The model used its whole token limit on reasoning, without reaching an answer. "
                "Raise max_tokens in config/generation.yaml.",
                stats,
            )
        raise GenerationError("The model finished without an answer.", stats)
    return generation.text


def _read_marker(text: str) -> tuple[str, bool]:
    stripped = text.strip()
    if length := _marker_length(stripped):
        return stripped[length:].strip(), True
    return stripped, False


def _marker_length(reply: str) -> int:
    """How long the marker that opens a reply is, or 0 if none does. Dashes map one to one."""
    match = _MARKER.match(reply.translate(_DASHES))
    return match.end() if match else 0


def _could_become_marker(reply: str) -> bool:
    """Whether more text could still make this the marker: the start of it, or its bracket still open."""
    start = reply.translate(_DASHES).upper()
    if len(start) <= len(_MARKER_START):
        return _MARKER_START.startswith(start)
    return start.startswith(_MARKER_START) and "]" not in start and len(start) < _MAX_MARKER_LENGTH

"""An ensemble's answer to a question: a panel of models answers it, each on its own, and a
synthesizer writes the final answer from theirs (specs/013-llm-ensemble, contracts/services.md).

Every member answers as a single model does, through QuestionAnsweringService's steps, so its reply
is filtered, read and checked the same way (FR-011). The members run at the same time, each in a
thread of its own; the request's generator is the only thing that reads what they produce, and it
writes its log events when a step ends, since Gradio may resume it from a different thread.
"""

from collections.abc import Callable, Generator, Iterator, Sequence
from dataclasses import dataclass, replace
from random import Random
from time import perf_counter

from app.config.settings import Settings
from app.errors import BookRagError, GenerationError, PromptTooLongError
from app.generation.base import (
    FINISHED_BY_LENGTH,
    Attempt,
    Generation,
    GenerationParameters,
    LLMProvider,
    Message,
    TextDelta,
)
from app.generation.choices import failed_attempt
from app.generation.ensemble import (
    Emitted,
    EnsembleOutcome,
    MemberLog,
    MemberOutcome,
    Panel,
    PanelChoices,
    in_parallel,
    listed,
    log_abandoned_synthesis,
    log_crashed_member,
    log_local_failure,
    too_long,
)
from app.generation.prompts import PanelAnswer, answer_letter, question_answering_messages, synthesis_messages
from app.generation.question_answering import (
    Answer,
    AnswerFile,
    AnswerParts,
    QuestionAnsweringService,
    Reply,
    abstention_checked,
    answer_language,
    nothing_retrieved,
    read_reply,
)
from app.ingestion.chunker import Chunk
from app.retrieval.base import Passage, RetrievalFilters
from app.retrieval.pipeline import RetrievalResult
from app.utils.logging import get_logger, log_event, new_execution_id

logger = get_logger("generation.ensemble")

# The final answer when every member abstained, which no model writes, so it is written here in the
# answer's language: in English alone, it ended five Portuguese questions of the benchmark in the
# wrong language, its members having abstained in Portuguese (FR-012).
_ALL_ABSTAINED = {
    "English": "No member of the panel found the answer in the passages.",
    "Portuguese": "Nenhum membro do painel encontrou a resposta nos trechos.",
    "Spanish": "Ningún miembro del panel encontró la respuesta en los pasajes.",
    "French": "Aucun membre du panel n'a trouvé la réponse dans les passages.",
    "German": "Kein Mitglied des Panels hat die Antwort in den Textstellen gefunden.",
    "Italian": "Nessun membro del panel ha trovato la risposta nei passaggi.",
}
ALL_ABSTAINED = _ALL_ABSTAINED["English"]
TOO_LONG = "the answers don't fit its context"


def all_abstained(question: str, language: str | None) -> str:
    """The final answer when every member that answered abstained (FR-012), in the language the
    members were asked to answer in: the one chosen, or the question's. English when neither is
    known in it.

    Args:
        question: what was asked.
        language: the language to answer in. None means the question's.
    """
    # A name as `ask --language` takes it, whatever its case, or a code such as `pt`: the members were
    # told to write in it as given (FR-012).
    return _ALL_ABSTAINED.get(answer_language(question, language) or "English", ALL_ABSTAINED)


@dataclass(frozen=True)
class MemberAnswer:
    """A member's part in an ensemble's answer.

    Attributes:
        index: its position in the panel.
        model: the model, as the panel names it; `answer.model` holds the name its provider reported.
        provider: its provider's name.
        outcome: answered, abstained or failed.
        answer: its whole answer, as a single model's: citations, invented numbers, prompt,
            reasoning and statistics. None when it failed.
        failure: why it failed.
        seconds: from its request to its end.
    """

    index: int
    model: str
    provider: str
    outcome: MemberOutcome
    answer: Answer | None
    failure: Attempt | None
    seconds: float


@dataclass(frozen=True)
class MemberDelta:
    """A member's next text, filtered as a single model's is."""

    index: int
    text: str


@dataclass(frozen=True)
class MemberDone:
    """A member's end: its answer, or its failure, which withdraws the text it streamed."""

    member: MemberAnswer


@dataclass(frozen=True)
class MembersAsked:
    """The passages fitted, and the members are asked now. A search that found nothing, or nothing
    that fits, asks no member, and never yields this (Edge Cases)."""


@dataclass(frozen=True)
class FinalStarted:
    """Who writes the final answer: the synthesizer, from `answers` answers, or the local model
    alone after every member failed, from none."""

    model: str
    provider: str
    synthesis: bool
    answers: int = 0


@dataclass(frozen=True)
class EnsembleAnswer:
    """An ensemble's answer, and everything that explains it.

    Attributes:
        question: what was asked.
        retrieval: the one search.
        passages: the passages everyone got, numbered from 1 in this order.
        members: in the panel's order; none when nothing was retrieved.
        order: the members whose answers the synthesizer got, in its order: A, B and on.
        synthesizer: the synthesizer, as the panel names it.
        synthesizer_provider: its provider's name.
        outcome: how the request ended.
        final: the final answer: the synthesizer's, the abstention, the local model's, or today's
            answer when nothing was retrieved. None when the synthesizer failed.
        synthesizer_failure: why the synthesizer failed.
        total_seconds: the whole request.
        synthesis_messages: the synthesis prompt, when one was sent, whether its reply came or not.
        member_messages: the prompt every member was sent, one and the same, kept even when every
            member failed (FR-026); empty when nothing was retrieved.
    """

    question: str
    retrieval: RetrievalResult
    passages: tuple[Passage, ...]
    members: tuple[MemberAnswer, ...]
    order: tuple[int, ...]
    synthesizer: str
    synthesizer_provider: str
    outcome: EnsembleOutcome
    final: Answer | None
    synthesizer_failure: Attempt | None
    total_seconds: float
    synthesis_messages: tuple[Message, ...] = ()
    member_messages: tuple[Message, ...] = ()

    def letter_of(self, index: int) -> str | None:
        """A member's letter in the synthesis, or None when its answer wasn't sent."""
        return answer_letter(self.order.index(index)) if index in self.order else None


def panel_answer(answer: Answer) -> PanelAnswer:
    """A member's answer as a synthesis gets it: its text as read, and whether it abstained or
    stopped at its token limit."""
    cut_off = answer.generation is not None and answer.generation.stats.finish_reason == FINISHED_BY_LENGTH
    return PanelAnswer(answer.text, answer.insufficient_evidence, cut_off)


def synthesis_prompt(
    synthesizer: LLMProvider,
    question: str,
    chunks: Sequence[Chunk],
    answers: Sequence[PanelAnswer],
    language: str | None,
    budget: int,
) -> list[Message]:
    """The synthesis prompt, counted exactly once the answers are in (research.md R4).

    Args:
        synthesizer: the model it goes to.
        question: what was asked.
        chunks: the passages every member got.
        answers: the members' answers, in the drawn order.
        language: the language to answer in. None means the question's.
        budget: the tokens the prompt may take in the synthesizer's window.

    Raises:
        PromptTooLongError: the prompt is over the budget. It is neither sent nor cut: Ollama would
            cut it without a word, and a cloud model would bill it.
    """
    messages = synthesis_messages(question, chunks, answers, language)
    if sum(synthesizer.count_tokens(message.content) for message in messages) > budget:
        raise PromptTooLongError(TOO_LONG)
    return messages


def synthesize(
    synthesizer: LLMProvider,
    question: str,
    chunks: Sequence[Chunk],
    answers: Sequence[PanelAnswer],
    language: str | None,
    parameters: GenerationParameters,
    budget: int,
) -> tuple[list[Message], Generation, Reply, Generation | None]:
    """Write a final answer from the members' answers without streaming it, as the integration test
    of the synthesis does (tests/integration/test_ensemble.py): its prompt, its generation, its
    reply, read and checked as any answer's, and the reply check's own generation, None when none
    was made.

    Raises:
        PromptTooLongError: as synthesis_prompt() does.
        BookRagError: what the synthesizer raises, or GenerationError for a reply without text.
    """
    messages = synthesis_prompt(synthesizer, question, chunks, answers, language, budget)
    generation = synthesizer.generate(messages, parameters)
    reply, check = abstention_checked(synthesizer, question, read_reply(generation, chunks), parameters)
    return messages, generation, reply, check


class EnsembleAnswering:
    """Answers questions with a panel of models and a synthesizer.

    Args:
        settings: the configuration.
        questions: the single model's service, whose search and steps every member goes through.
        choices: the panels a request may name.
        random: makes the generator that draws each request's order; the system seeds the app's.
    """

    def __init__(
        self,
        settings: Settings,
        questions: QuestionAnsweringService,
        choices: PanelChoices,
        random: Callable[[], Random] = Random,
    ) -> None:
        self._settings = settings
        self._questions = questions
        self._choices = choices
        self._random = random

    def answer(
        self,
        question: str,
        filters: RetrievalFilters,
        language: str | None = None,
        members: Sequence[str] | None = None,
        synthesizer: str | None = None,
    ) -> EnsembleAnswer:
        """Answer a question with the ensemble. See stream()."""
        for event in self.stream(question, filters, language, members, synthesizer):
            if isinstance(event, EnsembleAnswer):
                return event
        raise AssertionError("stream() always ends with an EnsembleAnswer")

    def answer_file(self, answer: EnsembleAnswer) -> AnswerFile | None:
        """The final answer as a Markdown file to download, its note naming the synthesizer and the
        members whose answers it drew on, or the local model and the members that failed; None when
        no model wrote a final answer: the synthesizer failed, every member found nothing, or
        nothing was retrieved."""
        if answer.final is None:
            return None
        return self._questions.answer_file(answer.final, self._final_note(answer))

    def answer_parts(self, answer: EnsembleAnswer) -> AnswerParts | None:
        """What the final answer's file is made of, with the ensemble's closing note, or None when no
        model wrote a final answer (specs/016-obsidian-vault, research.md R13)."""
        if answer.final is None:
            return None
        return self._questions.answer_parts(answer.final, self._final_note(answer))

    def _final_note(self, answer: EnsembleAnswer) -> str | None:
        """The final answer's closing note: the synthesizer and the members it drew on, or the local
        model and the members that failed."""
        final = answer.final
        label = self._questions.label_of
        named = {member.index: f"`{member.model}` ({label(member.provider)})" for member in answer.members}
        note = None
        if answer.outcome is EnsembleOutcome.SYNTHESIZED:
            # In the panel's order: the order drawn for the synthesis means nothing to a reader.
            drawn = listed([name for index, name in named.items() if index in answer.order])
            origin = self._questions.origin_of(final.provider)
            note = f"Synthesized by `{final.model}`, {origin}, from answers by {drawn}."
        elif answer.outcome is EnsembleOutcome.LOCAL_ALONE:
            failed = listed(list(named.values()))
            note = f"Written by `{final.model}`, a local model, after every member of the panel failed: {failed}."
        return note

    def member_file(self, member: MemberAnswer) -> AnswerFile | None:
        """A member's answer as a Markdown file to download, whatever becomes of the final one, its
        name and its note naming the member's model; None when the member failed."""
        if member.answer is None:
            return None
        origin = self._questions.origin_of(member.provider)
        note = f"Written by `{member.model}`, {origin}, as a member of the ensemble's panel."
        return self._questions.answer_file(member.answer, note, author=member.model)

    def stream(
        self,
        question: str,
        filters: RetrievalFilters,
        language: str | None = None,
        members: Sequence[str] | None = None,
        synthesizer: str | None = None,
    ) -> Iterator[
        RetrievalResult | MembersAsked | MemberDelta | MemberDone | FinalStarted | TextDelta | EnsembleAnswer
    ]:
        """Answer a question with the ensemble, reporting progress as it happens.

        Args:
            question: what was asked.
            filters: where to look.
            language: the language to answer in. None means the question's.
            members: the panel, None for the default.
            synthesizer: the synthesizer, None for the default.

        Yields:
            The retrieval result; that the members are asked, when a passage fits; the members' text
            as it arrives, and each member's end; who writes the final answer, and its text as it
            arrives; then the EnsembleAnswer.

        Raises:
            ModelChoiceError: the panel is refused, before anything is searched or sent.
            AllModelsFailedError: every member failed, and the local model too, or as one of them.
        """
        started = perf_counter()
        panel = self._choices.resolve(members, synthesizer)
        execution_id = new_execution_id()
        result = self._questions.search(question, filters)
        yield result

        passages = self._fit(panel, question, result.passages, language)
        if not passages:
            text = nothing_retrieved(question, language)
            final = self._fixed(question, text, result, passages, panel.synthesizer, started)
            outcome = EnsembleOutcome.NOTHING_RETRIEVED
            answer = self._ended(question, result, passages, panel, (), (), outcome, started, final)
            self._log(execution_id, panel, answer)
            yield answer
            return

        chunks = [passage.chunk for passage in passages]
        messages = question_answering_messages(question, chunks, language)
        log = MemberLog()
        errors: dict[int, BookRagError] = {}
        tasks = [
            self._member(index, llm, question, messages, result, passages, (execution_id, log, errors))
            for index, llm in enumerate(panel.members)
        ]
        ended: dict[int, MemberAnswer] = {}
        yield MembersAsked()
        try:
            for event in in_parallel(tasks):
                if isinstance(event, Emitted):
                    yield MemberDelta(event.index, str(event.item))
                elif event.result is not None:
                    ended[event.index] = event.result
                    yield MemberDone(event.result)
            done = tuple(ended[index] for index in range(len(panel.members)))
            answering = [member for member in done if member.outcome is not MemberOutcome.FAILED]

            if not answering:
                log.write_all({})
                final = yield from self._alone(panel, done, errors, result, question, language, (execution_id, started))
                answer = self._ended(
                    question, result, passages, panel, done, (), EnsembleOutcome.LOCAL_ALONE, started, final
                )
            elif all(member.outcome is MemberOutcome.ABSTAINED for member in answering):
                log.write_all({})
                final = self._fixed(
                    question, all_abstained(question, language), result, passages, panel.synthesizer, started
                )
                answer = self._ended(
                    question, result, passages, panel, done, (), EnsembleOutcome.ALL_ABSTAINED, started, final
                )
            else:
                order = [member.index for member in answering]
                self._random().shuffle(order)
                answer = yield from self._synthesis(
                    panel, done, tuple(order), log, question, result, passages, language, (execution_id, started)
                )
        except BaseException:
            # Abandoned, its page closed or its command interrupted, or a bug, before the synthesizer
            # was asked: what ended is written without a letter. Once the events are written, as they
            # are once it was asked, this writes nothing again (FR-011, FR-034).
            log.abandon()
            raise
        answer = replace(answer, member_messages=tuple(messages))
        self._log(execution_id, panel, answer)
        yield answer

    def _synthesis(
        self,
        panel: Panel,
        done: tuple[MemberAnswer, ...],
        order: tuple[int, ...],
        log: MemberLog,
        question: str,
        result: RetrievalResult,
        passages: Sequence[Passage],
        language: str | None,
        request: tuple[str, float],
    ) -> Generator[FinalStarted | TextDelta, None, EnsembleAnswer]:
        """The final answer from the members', in the drawn order. The members get their letters, in
        the log and in the answer, only once the synthesizer is asked: a prompt that doesn't fit sends
        nothing, and a caller that stops at FinalStarted never resumes it, which stream() logs as
        abandoned (data-model.md, letter_of). A synthesis abandoned once the synthesizer was asked,
        its page closed or its command interrupted, is logged: that request was sent, and billed
        (FR-034)."""
        execution_id, started = request
        synthesizer = panel.synthesizer
        chunks = [passage.chunk for passage in passages]
        answers = [panel_answer(done[index].answer) for index in order if done[index].answer is not None]
        outcome = EnsembleOutcome.SYNTHESIZER_FAILED
        try:
            prompt = synthesis_prompt(
                synthesizer, question, chunks, answers, language, self._questions.budget(synthesizer)
            )
        except BookRagError as error:
            # Nothing was sent: a prompt too long says so, never as the provider's rejection (FR-025).
            log.write_all({})
            failed = self._ended(question, result, passages, panel, done, (), outcome, started)
            too = isinstance(error, PromptTooLongError)
            return replace(
                failed,
                synthesizer_failure=too_long(synthesizer, TOO_LONG) if too else failed_attempt(synthesizer, error),
            )
        sent = tuple(prompt)
        asked = False
        try:
            yield FinalStarted(synthesizer.model, synthesizer.provider, True, len(answers))
            asked = True
            log.write_all({index: answer_letter(position) for position, index in enumerate(order)})
            generation, reply, check = yield from self._questions.reply_stream(synthesizer, question, prompt, chunks)
        except BookRagError as error:
            failed = self._ended(question, result, passages, panel, done, order, outcome, started)
            failure = failed_attempt(synthesizer, error, **_billed(error))
            return replace(failed, synthesizer_failure=failure, synthesis_messages=sent)
        except (GeneratorExit, KeyboardInterrupt):
            if asked:
                log_abandoned_synthesis(execution_id, "answer_question", synthesizer, perf_counter() - started)
            raise
        final = Answer(
            question=question,
            text=reply.text,
            citations=reply.citations,
            invented_citations=reply.invented_citations,
            insufficient_evidence=reply.insufficient_evidence,
            retrieval=result,
            passages=tuple(passages),
            messages=sent,
            thinking=generation.thinking,
            generation=generation,
            total_seconds=perf_counter() - started,
            model=generation.stats.model,
            provider=synthesizer.provider,
            check=check,
        )
        answer = self._ended(
            question, result, passages, panel, done, order, EnsembleOutcome.SYNTHESIZED, started, final
        )
        return replace(answer, synthesis_messages=sent)

    def _alone(
        self,
        panel: Panel,
        done: tuple[MemberAnswer, ...],
        errors: dict[int, BookRagError],
        result: RetrievalResult,
        question: str,
        language: str | None,
        request: tuple[str, float],
    ) -> Generator[FinalStarted | TextDelta, None, Answer]:
        """The local model, answering alone from the same search after every member failed (FR-024).
        Its failure is logged as a sequence's last one is, after the members' (FR-034)."""
        execution_id, started = request
        failures = [member.failure for member in done if member.failure is not None]
        local = panel.local
        if any(_same(llm, local) for llm in panel.members):
            raise self._choices.all_failed(failures, errors[len(done) - 1])
        yield FinalStarted(local.model, local.provider, False)
        try:
            # Under the request's execution ID, so its events join the members' (FR-034).
            for event in self._questions.stream_from(result, [local], question, language, started, execution_id):
                if isinstance(event, Answer):
                    return event
                if isinstance(event, TextDelta):
                    yield event
        except BookRagError as error:
            attempt = failed_attempt(local, error)
            log_local_failure(execution_id, "answer_question", attempt)
            raise self._choices.all_failed([*failures, attempt], error) from error
        raise AssertionError("stream_from() always ends with an Answer")

    def _member(
        self,
        index: int,
        llm: LLMProvider,
        question: str,
        messages: Sequence[Message],
        result: RetrievalResult,
        passages: Sequence[Passage],
        request: tuple[str, MemberLog, dict[int, BookRagError]],
    ) -> Callable[[Callable[[object], None]], MemberAnswer]:
        """A member's task, run in its own thread: its answer, as a single model's, and its log event."""
        execution_id, log, errors = request
        chunks = [passage.chunk for passage in passages]

        def task(emit: Callable[[object], None]) -> MemberAnswer:
            started = perf_counter()
            try:
                generation, reply, check = _relay(self._questions.reply_stream(llm, question, messages, chunks), emit)
            except BookRagError as error:
                errors[index] = error
                failure = failed_attempt(llm, error, **_billed(error))
                member = MemberAnswer(
                    index, llm.model, llm.provider, MemberOutcome.FAILED, None, failure, perf_counter() - started
                )
            except Exception:
                # A bug, which reaches the request through in_parallel(): its request was sent, so its
                # event is kept first, and written as the request ends, its reason never the error's text
                # (FR-034, contracts/services.md).
                seconds = perf_counter() - started
                log.ended(
                    index, lambda letter: log_crashed_member(execution_id, "answer_question", llm, letter, seconds)
                )
                raise
            else:
                seconds = perf_counter() - started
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
                    total_seconds=seconds,
                    model=generation.stats.model,
                    provider=llm.provider,
                    check=check,
                )
                outcome = MemberOutcome.ABSTAINED if reply.insufficient_evidence else MemberOutcome.ANSWERED
                member = MemberAnswer(index, llm.model, llm.provider, outcome, answer, None, seconds)
            log.ended(index, lambda letter: _log_member(execution_id, member, letter))
            return member

        return task

    def _fit(self, panel: Panel, question: str, passages: Sequence[Passage], language: str | None) -> list[Passage]:
        """The first passages that fit every member and the synthesizer, the members' answers set
        aside at their limit in the synthesizer's window (research.md R4)."""
        frame = question_answering_messages(question, [], language)
        counts = [len(self._questions.fit_passages(llm, passages, frame)) for llm in panel.members]
        members = len(panel.members)
        # Each answer under its longest label, empty: its text is the reserve, at the reply's limit.
        synthesis_frame = synthesis_messages(question, [], [PanelAnswer("", True, True)] * members, language)
        reserve = members * self._questions.parameters().max_tokens
        counts.append(len(self._questions.fit_passages(panel.synthesizer, passages, synthesis_frame, reserve)))
        return list(passages[: min(counts)])

    def _fixed(
        self,
        question: str,
        text: str,
        result: RetrievalResult,
        passages: Sequence[Passage],
        llm: LLMProvider,
        started: float,
    ) -> Answer:
        """An answer no model wrote, naming the model the request picked to write it."""
        return Answer(
            question=question,
            text=text,
            citations=(),
            invented_citations=(),
            insufficient_evidence=True,
            retrieval=result,
            passages=tuple(passages),
            messages=(),
            thinking="",
            generation=None,
            total_seconds=perf_counter() - started,
            model=llm.model,
            provider=llm.provider,
        )

    def _ended(
        self,
        question: str,
        result: RetrievalResult,
        passages: Sequence[Passage],
        panel: Panel,
        done: tuple[MemberAnswer, ...],
        order: tuple[int, ...],
        outcome: EnsembleOutcome,
        started: float,
        final: Answer | None = None,
    ) -> EnsembleAnswer:
        return EnsembleAnswer(
            question=question,
            retrieval=result,
            passages=tuple(passages),
            members=done,
            order=order,
            synthesizer=panel.synthesizer.model,
            synthesizer_provider=panel.synthesizer.provider,
            outcome=outcome,
            final=final,
            synthesizer_failure=None,
            total_seconds=perf_counter() - started,
        )

    def _log(self, execution_id: str, panel: Panel, answer: EnsembleAnswer) -> None:
        """The request's end, once: its numbers, never a text (FR-034). Its tokens are the
        synthesizer's, its reply check's included, and a reply's that came back without text, which
        was billed too; none when it wasn't asked: the local model alone logs its own, in its
        `question answered` event."""
        final = answer.final
        synthesized = answer.outcome is EnsembleOutcome.SYNTHESIZED and final is not None
        tokens = final.tokens if synthesized and final is not None else None
        outcomes = [member.outcome for member in answer.members]
        # A failed synthesizer's reason, as a failed member's is in its event.
        failure = answer.synthesizer_failure
        failed = {"reason": failure.reason.value} if failure is not None else {}
        if tokens is not None:
            spent: tuple[int | None, int | None] = tokens
        else:
            spent = (failure.prompt_tokens, failure.completion_tokens) if failure is not None else (None, None)
        log_event(
            logger,
            "question answered by ensemble",
            execution_id=execution_id,
            books=sorted({passage.chunk.book_id for passage in answer.passages}),
            outcome=answer.outcome.value,
            synthesizer=answer.synthesizer,
            provider=answer.synthesizer_provider,
            members=[llm.model for llm in panel.members],
            answered=outcomes.count(MemberOutcome.ANSWERED),
            abstained=outcomes.count(MemberOutcome.ABSTAINED),
            failed=outcomes.count(MemberOutcome.FAILED),
            retrieved_passages=len(answer.retrieval.candidates),
            context_passages=len(answer.passages),
            prompt_tokens=spent[0],
            completion_tokens=spent[1],
            insufficient_evidence=final.insufficient_evidence if final is not None else None,
            duration_seconds=answer.total_seconds,
            **failed,
        )


def _relay(
    stream: Generator[TextDelta, None, tuple[Generation, Reply, Generation | None]], emit: Callable[[object], None]
) -> tuple[Generation, Reply, Generation | None]:
    """Run a reply's stream in a member's thread: each piece of its text emitted, what it returns returned."""
    while True:
        try:
            delta = next(stream)
        except StopIteration as stop:
            return stop.value
        emit(delta.text)


def _billed(error: BookRagError) -> dict[str, int]:
    """The tokens of a reply that came back to its end without usable text, its whole limit spent on
    reasoning, say, which its provider billed all the same; none for a failure that ended it sooner
    (FR-034). A single model's attempt keeps none, as before the ensemble."""
    stats = error.stats if isinstance(error, GenerationError) else None
    return {"prompt_tokens": stats.prompt_tokens, "completion_tokens": stats.completion_tokens} if stats else {}


def _log_member(execution_id: str, member: MemberAnswer, letter: str | None) -> None:
    """A member's end: its numbers, and its letter when its answer was sent, never a text (FR-034).
    Its tokens are its reply's and its reply check's. A failed member's are its reply's, when it came
    back without text, and none otherwise."""
    tokens = member.answer.tokens if member.answer is not None else None
    if tokens is not None:
        spent: tuple[int | None, int | None] = tokens
    else:
        failure = member.failure
        spent = (failure.prompt_tokens, failure.completion_tokens) if failure is not None else (None, None)
    fields: dict[str, object] = {
        "execution_id": execution_id,
        "operation": "answer_question",
        "letter": letter,
        "provider": member.provider,
        "model": member.model,
        "outcome": member.outcome.value,
        "prompt_tokens": spent[0],
        "completion_tokens": spent[1],
        "duration_seconds": member.seconds,
    }
    if member.failure is not None:
        fields |= {"reason": member.failure.reason.value, "step": member.failure.step}
    log_event(logger, "ensemble member finished", **fields)


def _same(llm: LLMProvider, other: LLMProvider) -> bool:
    return (llm.model, llm.provider) == (other.model, other.provider)

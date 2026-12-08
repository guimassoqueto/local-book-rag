"""An ensemble's summary of a chapter: each member of a panel writes its whole summary, at the same
time, and a synthesizer writes the final one from theirs (specs/013-llm-ensemble, contracts/services.md,
research.md R8, R9).

Every member summarizes as a single model does, through ChapterSummarizer's steps, with a run of its
own. The synthesis is a final step: its statements are cited by lookup, as any summary's are.
"""

from collections.abc import Callable, Generator, Iterator, Sequence
from dataclasses import dataclass, replace
from random import Random
from time import perf_counter
from typing import Any

from app.config.settings import Settings
from app.errors import BookRagError, GenerationError, PromptTooLongError
from app.generation.base import Attempt, LLMProvider, Message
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
from app.generation.prompts import PanelAnswer, answer_letter, summary_synthesis_messages
from app.generation.summarization import (
    ChapterSummarizer,
    ChapterSummary,
    SummaryFile,
    SummaryRun,
    chapter_text,
    uncited,
)
from app.ingestion.chunker import Chunk
from app.storage.catalog import Book
from app.utils.logging import get_logger, log_event, new_execution_id, tagged

logger = get_logger("generation.ensemble")

TOO_LONG = "the summaries don't fit its context"


@dataclass(frozen=True)
class MemberSummary:
    """A member's part in an ensemble's summary.

    Attributes:
        index: its position in the panel.
        model: the model, as the panel names it.
        provider: its provider's name.
        outcome: answered or failed: summaries don't abstain.
        summary: its whole summary, as a single model's, with its report's figures. None when it
            failed.
        failure: why it failed, with the step and the tokens of the steps it finished.
        seconds: from its first step to its end.
    """

    index: int
    model: str
    provider: str
    outcome: MemberOutcome
    summary: ChapterSummary | None
    failure: Attempt | None
    seconds: float


@dataclass(frozen=True)
class EnsembleSummary:
    """An ensemble's summary of a chapter, and how it was made.

    Attributes:
        book_id, book_title, chapter_number, chapter_title, summary_type, language: as a single
            model's summary has them.
        members: in the panel's order.
        order: the members whose summaries the synthesizer got, in its order: A, B and on.
        synthesizer: the synthesizer, as the panel names it.
        synthesizer_provider: its provider's name.
        outcome: synthesized, local alone, or synthesizer failed; never all abstained.
        final: the synthesis, its strategy `synthesis`; the local model's summary; or None.
        read_chapter: whether the synthesizer was given the chapter's text.
        synthesizer_failure: why the synthesizer failed.
        total_seconds: the whole request.
    """

    book_id: str
    book_title: str
    chapter_number: int
    chapter_title: str
    summary_type: str
    language: str | None
    members: tuple[MemberSummary, ...]
    order: tuple[int, ...]
    synthesizer: str
    synthesizer_provider: str
    outcome: EnsembleOutcome
    final: ChapterSummary | None
    read_chapter: bool
    synthesizer_failure: Attempt | None
    total_seconds: float

    def letter_of(self, index: int) -> str | None:
        """A member's letter in the synthesis, or None when its summary wasn't sent."""
        return answer_letter(self.order.index(index)) if index in self.order else None

    @property
    def synthesizer_asked(self) -> bool:
        """Whether the synthesis prompt was sent, with the chapter's text when `read_chapter` says so:
        a prompt too long for the synthesizer, every member failing, and a closed page send none, and
        give no member a letter (FR-009, FR-021)."""
        return bool(self.order)


class EnsembleSummarizer:
    """Summarizes chapters with a panel of models and a synthesizer.

    Args:
        settings: the configuration.
        summaries: the single model's summarizer, whose steps every member and the synthesis go through.
        choices: the panels a request may name.
        random: makes the generator that draws each request's order; the system seeds the app's.
    """

    def __init__(
        self,
        settings: Settings,
        summaries: ChapterSummarizer,
        choices: PanelChoices,
        random: Callable[[], Random] = Random,
    ) -> None:
        self._settings = settings
        self._summaries = summaries
        self._choices = choices
        self._random = random

    def summarize(
        self,
        book_id: str,
        chapter_number: int,
        summary_type: str,
        language: str | None = None,
        on_progress: Callable[[str], None] | None = None,
        members: Sequence[str] | None = None,
        synthesizer: str | None = None,
    ) -> EnsembleSummary:
        """Summarize a chapter with the ensemble.

        Args:
            book_id: the book.
            chapter_number: the chapter, as a position in the book.
            summary_type: one of the summarizer's types.
            language: the language to write in. None means the book's.
            on_progress: told what is happening, from the calling thread, each message prefixed with
                its model.
            members: the panel, None for the default.
            synthesizer: the synthesizer, None for the default.

        Raises:
            ModelChoiceError: the panel is refused, before the chapter is read.
            ConfigurationError: the summary type doesn't exist.
            ChapterNotFoundError: the book has no such chapter.
            AllModelsFailedError: every member failed, and the local model too, or as one of them.
        """
        report = on_progress or (lambda message: None)
        for event in self.stream(book_id, chapter_number, summary_type, language, report, members, synthesizer):
            if isinstance(event, EnsembleSummary):
                return event
            report(event)
        raise AssertionError("stream() always ends with an EnsembleSummary")

    def stream(
        self,
        book_id: str,
        chapter_number: int,
        summary_type: str,
        language: str | None = None,
        on_progress: Callable[[str], None] | None = None,
        members: Sequence[str] | None = None,
        synthesizer: str | None = None,
    ) -> Iterator[str | EnsembleSummary]:
        """summarize(), for a caller that may stop reading, as the Summarization tab does when its page
        closes. The members' progress, and the line that says who writes the final summary, are
        yielded as they happen, from the calling thread; the steps of the synthesis, or of the local
        model alone, go to on_progress. A caller that stops reading before then never resumes it, so
        no synthesizer is asked for an abandoned request (Edge Cases; FR-011): the members already
        asked run to their end, and are logged.

        Yields:
            Progress lines, each prefixed with its model, then the EnsembleSummary.

        Raises:
            As summarize().
        """
        started = perf_counter()
        report = on_progress or (lambda message: None)
        panel = self._choices.resolve(members, synthesizer)
        self._summaries.style_of(summary_type)
        book, chunks = self._summaries.chapter(book_id, chapter_number)

        log = MemberLog()
        errors: dict[int, BookRagError] = {}
        execution_id = new_execution_id()
        tasks = [
            self._member(index, llm, book, chunks, summary_type, language, (execution_id, log, errors))
            for index, llm in enumerate(panel.members)
        ]
        ended: dict[int, MemberSummary] = {}
        try:
            for event in in_parallel(tasks):
                if isinstance(event, Emitted):
                    yield str(event.item)
                elif event.result is not None:
                    ended[event.index] = event.result
            done = tuple(ended[index] for index in range(len(panel.members)))
            written = [member for member in done if member.summary is not None]

            def ending(outcome: EnsembleOutcome, **fields: Any) -> EnsembleSummary:
                return EnsembleSummary(
                    book_id=book.book_id,
                    book_title=book.title,
                    chapter_number=chapter_number,
                    chapter_title=chunks[0].chapter_title,
                    summary_type=summary_type,
                    language=language,
                    members=done,
                    order=fields.pop("order", ()),
                    synthesizer=panel.synthesizer.model,
                    synthesizer_provider=panel.synthesizer.provider,
                    outcome=outcome,
                    final=fields.pop("final", None),
                    read_chapter=fields.pop("read_chapter", False),
                    synthesizer_failure=fields.pop("synthesizer_failure", None),
                    total_seconds=perf_counter() - started,
                )

            if not written:
                log.write_all({})
                local = self._local_alone(panel, done, errors)
                yield f"Every member failed: {local.model} summarizes it alone, locally."
                final = self._alone(local, done, (book, chunks, summary_type, language), execution_id, report)
                final = replace(final, total_seconds=perf_counter() - started)
                summary = ending(EnsembleOutcome.LOCAL_ALONE, final=final)
            else:
                order = [member.index for member in written]
                self._random().shuffle(order)
                request = (book, chunks, summary_type, language)
                summary = yield from self._synthesis(
                    panel, done, tuple(order), request, (execution_id, started, log), report, ending
                )
        except BaseException:
            # Abandoned, its page closed or its command interrupted, or a bug, before the synthesizer
            # was asked: what ended is written without a letter. Once the events are written, as they
            # are once it was asked, this writes nothing again (FR-011, FR-034).
            log.abandon()
            raise
        self._log(execution_id, panel, summary)
        yield summary

    def _synthesis(
        self,
        panel: Panel,
        done: tuple[MemberSummary, ...],
        order: tuple[int, ...],
        request: tuple[Book, list[Chunk], str, str | None],
        execution: tuple[str, float, MemberLog],
        report: Callable[[str], None],
        ending: Callable[..., EnsembleSummary],
    ) -> Generator[str, None, EnsembleSummary]:
        """The final summary from the members', and the chapter's text when it fits (research.md R8).
        Its first line is yielded once the prompt fits, just before the synthesizer is asked, and the
        members get their letters in the log once the caller reads on: a prompt that doesn't fit
        sends nothing, and a caller that stops at that line never resumes it, so no member gets a
        letter, and stream() writes their events without (data-model.md, letter_of).

        Args:
            execution: the request's execution ID, when it started, and its members' log.
        """
        book, chunks, summary_type, language = request
        execution_id, started, log = execution
        synthesizer = panel.synthesizer
        summaries = [member.summary for index in order if (member := done[index]).summary is not None]
        try:
            messages, read_chapter = self.synthesis_prompt(synthesizer, book, chunks, summary_type, language, summaries)
        except PromptTooLongError:
            log.write_all({})
            return ending(EnsembleOutcome.SYNTHESIZER_FAILED, synthesizer_failure=too_long(synthesizer, TOO_LONG))
        count = f"{len(summaries)} summar{'y' if len(summaries) == 1 else 'ies'}"
        yield f"{synthesizer.model}: Writing the final summary from {count}"
        log.write_all({index: answer_letter(position) for position, index in enumerate(order)})
        run = SummaryRun(synthesizer, book.language, language, chunks[0].chapter_title)
        try:
            final = self.write_synthesis(run, book, chunks, summary_type, messages, read_chapter, summaries, report)
        except BookRagError as error:
            failure = failed_attempt(synthesizer, error, run.steps, run.prompt_tokens, run.completion_tokens)
            return ending(
                EnsembleOutcome.SYNTHESIZER_FAILED, order=order, read_chapter=read_chapter, synthesizer_failure=failure
            )
        except KeyboardInterrupt:
            # Its command interrupted once the synthesizer was asked, which yields nothing until it
            # ends: the request was sent, and its finished steps billed, so its end is logged (FR-034).
            spent = (run.prompt_tokens, run.completion_tokens, run.steps)
            log_abandoned_synthesis(execution_id, "summarize_chapter", synthesizer, perf_counter() - started, spent)
            raise
        summary = ending(EnsembleOutcome.SYNTHESIZED, order=order, read_chapter=read_chapter, final=final)
        return replace(summary, final=replace(final, total_seconds=summary.total_seconds))

    def synthesis_prompt(
        self,
        synthesizer: LLMProvider,
        book: Book,
        chunks: list[Chunk],
        summary_type: str,
        language: str | None,
        summaries: Sequence[ChapterSummary],
    ) -> tuple[list[Message], bool]:
        """The synthesis prompt from the members' whole summaries, in the drawn order, and whether it
        holds the chapter's text, which goes in when it fits beside them (research.md R8). A benchmark
        builds its syntheses here too.

        Raises:
            PromptTooLongError: the summaries don't fit without the chapter either. They are never cut.
        """
        drafts = [_as_written(summary) for summary in summaries]
        return self._prompt(synthesizer, book, chunks, summary_type, language, drafts)

    def write_synthesis(
        self,
        run: SummaryRun,
        book: Book,
        chunks: list[Chunk],
        summary_type: str,
        messages: Sequence[Message],
        read_chapter: bool,
        summaries: Sequence[ChapterSummary],
        report: Callable[[str], None],
    ) -> ChapterSummary:
        """The synthesis, written by the run's model as a final step, its statements cited by lookup.
        It covers the whole chapter when the synthesizer read it, and otherwise what the member that
        covered most did.

        Raises:
            BookRagError: what the synthesizer raises; the run keeps the counts of the steps it finished.
        """
        model = run.llm.model
        final = self._summaries.write_from(
            run, book, chunks, summary_type, messages, "synthesis", _prefixed(report, model)
        )
        covered = len(chunks) if read_chapter else max(summary.chunks_covered for summary in summaries)
        return replace(final, chunks_covered=covered)

    def _prompt(
        self,
        synthesizer: LLMProvider,
        book: Book,
        chunks: list[Chunk],
        summary_type: str,
        language: str | None,
        drafts: Sequence[PanelAnswer],
    ) -> tuple[list[Message], bool]:
        """The synthesis prompt, with the chapter's text when it fits beside the summaries, and whether
        it does. The chapter is left out first; the summaries are never cut.

        Raises:
            PromptTooLongError: the summaries don't fit without the chapter either.
        """
        style = self._summaries.style_of(summary_type)
        budget = self._summaries.final_budget(synthesizer, summary_type)

        def prompt(text: str | None) -> list[Message]:
            return summary_synthesis_messages(
                book.title,
                chunks[0].chapter_title,
                drafts,
                style.target_words,
                style.style,
                language,
                book.language,
                text,
            )

        for text in (chapter_text(chunks), None):
            messages = prompt(text)
            if sum(synthesizer.count_tokens(message.content) for message in messages) <= budget:
                return messages, text is not None
        raise PromptTooLongError(TOO_LONG)

    def _local_alone(
        self, panel: Panel, done: tuple[MemberSummary, ...], errors: dict[int, BookRagError]
    ) -> LLMProvider:
        """The local model, which summarizes alone after every member failed, unless it was one of
        them (FR-024).

        Raises:
            AllModelsFailedError: the local model was a member.
        """
        local = panel.local
        if any((llm.model, llm.provider) == (local.model, local.provider) for llm in panel.members):
            failures = [member.failure for member in done if member.failure is not None]
            raise self._choices.all_failed(failures, errors[len(done) - 1])
        return local

    def _alone(
        self,
        local: LLMProvider,
        done: tuple[MemberSummary, ...],
        request: tuple[Book, list[Chunk], str, str | None],
        execution_id: str,
        report: Callable[[str], None],
    ) -> ChapterSummary:
        """The local model, summarizing alone after every member failed (FR-024). Its failure is
        logged as a sequence's last one is, after the members' (FR-034)."""
        book, chunks, summary_type, language = request
        failures = [member.failure for member in done if member.failure is not None]
        try:
            # Under the request's execution ID, so its `chapter summarized` joins the members' (FR-034).
            with tagged(execution_id=execution_id, operation="summarize_chapter"):
                return self._summaries.summarize_with(
                    [local], book, chunks, summary_type, language, _prefixed(report, local.model)
                )
        except BookRagError as error:
            attempt = failed_attempt(local, error)
            log_local_failure(execution_id, "summarize_chapter", attempt)
            raise self._choices.all_failed([*failures, attempt], error) from error

    def _member(
        self,
        index: int,
        llm: LLMProvider,
        book: Book,
        chunks: list[Chunk],
        summary_type: str,
        language: str | None,
        request: tuple[str, MemberLog, dict[int, BookRagError]],
    ) -> Callable[[Callable[[object], None]], MemberSummary]:
        """A member's task, run in its own thread: its whole summary, as a single model's, and its log event."""
        execution_id, log, errors = request

        def task(emit: Callable[[object], None]) -> MemberSummary:
            started = perf_counter()
            run = SummaryRun(llm, book.language, language, chunks[0].chapter_title)
            try:
                written = self._summaries.write(run, book, chunks, summary_type, _prefixed(emit, llm.model))
            except BookRagError as error:
                errors[index] = error
                failure = failed_attempt(llm, error, run.steps, run.prompt_tokens, run.completion_tokens)
                member = MemberSummary(
                    index, llm.model, llm.provider, MemberOutcome.FAILED, None, failure, perf_counter() - started
                )
                # Said as it happens, not only in the report (FR-023).
                reason = failure.reason.describe(failure.detail)
                emit(f"⚠️ {llm.model} ({self._summaries.label_of(llm.provider)}) failed: {reason}.")
            except Exception:
                # A bug, which reaches the request through in_parallel(): its request was sent, so its
                # event is kept first, and written as the request ends, with the tokens its finished steps
                # spent, its reason never the error's text (FR-034, contracts/services.md).
                seconds = perf_counter() - started
                spent = (run.prompt_tokens, run.completion_tokens, run.steps)
                log.ended(
                    index,
                    lambda letter: log_crashed_member(execution_id, "summarize_chapter", llm, letter, seconds, spent),
                )
                raise
            else:
                seconds = perf_counter() - started
                written = replace(written, total_seconds=seconds)
                member = MemberSummary(index, llm.model, llm.provider, MemberOutcome.ANSWERED, written, None, seconds)
            log.ended(index, lambda letter: _log_member(execution_id, member, letter))
            return member

        return task

    def save(self, summary: EnsembleSummary) -> str:
        """Keep the final summary, with its record and the ensemble's, and return where it went
        (contracts/records.md). The members' summaries aren't saved (FR-028).

        Raises:
            GenerationError: there is no final summary: the synthesizer failed (FR-025).
        """
        final = self._final(summary)
        return self._summaries.save(final, {"ensemble": self._record(summary)})

    def summary_file(self, summary: EnsembleSummary) -> SummaryFile:
        """The final summary as a Markdown file to download, its note naming the synthesizer and the
        members whose summaries it drew on, or the local model and the members that failed.

        Raises:
            GenerationError: there is no final summary: the synthesizer failed (FR-025).
        """
        final = self._final(summary)
        label = self._summaries.label_of
        if summary.outcome is EnsembleOutcome.SYNTHESIZED:
            drawn = listed(
                [f"`{member.model}` ({label(member.provider)})" for member in summary.members if member.summary]
            )
            origin = self._summaries.origin_of(final.provider)
            note = f"Synthesized by `{final.model}`, {origin}, from summaries by {drawn}."
        else:
            failed = listed([f"`{member.model}` ({label(member.provider)})" for member in summary.members])
            note = f"Written by `{final.model}`, a local model, after every member of the panel failed: {failed}."
        return self._summaries.summary_file(final, note)

    def member_file(self, member: MemberSummary) -> SummaryFile | None:
        """A member's summary as a Markdown file to download, whatever became of the final one, its
        name and its note naming the member's model; None when the member failed. It is that
        model's whole summary, cited as a single model's is. Downloading it saves nothing: the
        members' summaries are never kept (FR-028)."""
        if member.summary is None:
            return None
        origin = self._summaries.origin_of(member.provider)
        note = f"Written by `{member.model}`, {origin}, as a member of the ensemble's panel."
        return self._summaries.summary_file(member.summary, note, author=member.model)

    def _final(self, summary: EnsembleSummary) -> ChapterSummary:
        if summary.final is None:
            raise GenerationError(
                "The synthesizer failed, so there is no final summary: the members' summaries aren't saved."
            )
        return summary.final

    def _record(self, summary: EnsembleSummary) -> dict[str, Any]:
        """The record's `ensemble` key: the outcome, the synthesizer, and each member in the panel's order."""
        members = []
        for member in summary.members:
            record: dict[str, Any] = {
                "letter": summary.letter_of(member.index),
                "model": member.model,
                "provider": member.provider,
                "outcome": member.outcome.value,
            }
            if member.failure is not None:
                attempt = self._summaries.attempt_record(member.failure)
                record |= {key: attempt[key] for key in ("reason", "detail", "step")}
                record |= {"tokens": attempt["tokens"]} if "tokens" in attempt else {}
            elif member.summary is not None:
                record["steps"] = member.summary.steps
                record |= self._summaries.tokens_record(
                    member.provider, member.summary.prompt_tokens, member.summary.completion_tokens
                )
            members.append(record)
        synthesizer = {
            "model": summary.synthesizer,
            "provider": summary.synthesizer_provider,
            "read_chapter": summary.read_chapter,
        }
        return {"outcome": summary.outcome.value, "synthesizer": synthesizer, "members": members}

    def _log(self, execution_id: str, panel: Panel, summary: EnsembleSummary) -> None:
        """The request's end, once: its numbers, never a text (FR-034). Its tokens are the
        synthesizer's, a failed synthesis's included, which were billed too; none when it wasn't
        asked: the local model alone has its own `chapter summarized` event, as a single model's,
        under the same execution ID. A failed synthesizer's reason and step are its, as a failed
        member's are in its event."""
        final = summary.final
        synthesized = summary.outcome is EnsembleOutcome.SYNTHESIZED
        failure = summary.synthesizer_failure
        spent = final if synthesized else failure
        outcomes = [member.outcome for member in summary.members]
        failed = {"reason": failure.reason.value, "step": failure.step} if failure is not None else {}
        log_event(
            logger,
            "chapter summarized by ensemble",
            execution_id=execution_id,
            book_id=summary.book_id,
            chapter=summary.chapter_number,
            outcome=summary.outcome.value,
            synthesizer=summary.synthesizer,
            provider=summary.synthesizer_provider,
            members=[llm.model for llm in panel.members],
            answered=outcomes.count(MemberOutcome.ANSWERED),
            failed=outcomes.count(MemberOutcome.FAILED),
            read_chapter=summary.read_chapter,
            citations=len(final.citations) if final is not None else None,
            prompt_tokens=spent.prompt_tokens if spent is not None else None,
            completion_tokens=spent.completion_tokens if spent is not None else None,
            duration_seconds=summary.total_seconds,
            **failed,
        )


def _as_written(summary: ChapterSummary | None) -> PanelAnswer:
    """A member's summary as the synthesizer gets it: as its model wrote it, and whether a step that
    wrote it stopped at its token limit. The claim check's step writes none of it, so its cut-off
    doesn't count (contracts/prompts.md)."""
    assert summary is not None
    return PanelAnswer(uncited(summary.text), cut_off=summary.incomplete_steps > int(summary.verification_cut_off))


def _prefixed(report: Callable[[str], None] | Callable[[object], None], model: str) -> Callable[[str], None]:
    """A member's or the synthesizer's progress, each message prefixed with its model."""
    return lambda message: report(f"{model}: {message}")


def _log_member(execution_id: str, member: MemberSummary, letter: str | None) -> None:
    """A member's end: its numbers, and its letter when its summary was sent, never a text (FR-034)."""
    if member.summary is not None:
        prompt, completion, step = member.summary.prompt_tokens, member.summary.completion_tokens, None
    else:
        failure = member.failure
        prompt = failure.prompt_tokens if failure else None
        completion = failure.completion_tokens if failure else None
        step = failure.step if failure else None
    fields: dict[str, object] = {
        "execution_id": execution_id,
        "operation": "summarize_chapter",
        "letter": letter,
        "provider": member.provider,
        "model": member.model,
        "outcome": member.outcome.value,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "duration_seconds": member.seconds,
    }
    if member.failure is not None:
        fields |= {"reason": member.failure.reason.value, "step": step}
    log_event(logger, "ensemble member finished", **fields)

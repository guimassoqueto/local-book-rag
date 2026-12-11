"""Turns results into what the interface shows. Nothing here touches Gradio or a service."""

import html
import math
import re
from collections.abc import Sequence
from typing import Literal

from app.errors import AllModelsFailedError
from app.generation.base import Attempt, AttemptFailed, GenerationStats, Message
from app.generation.choices import ModelChoices, ModelOption
from app.generation.citations import Citation
from app.generation.ensemble import EnsembleOutcome, MemberOutcome
from app.generation.ensemble_answers import EnsembleAnswer, MemberAnswer
from app.generation.ensemble_summaries import EnsembleSummary, MemberSummary
from app.generation.question_answering import Answer, invented_note
from app.generation.summarization import ChapterSummary
from app.retrieval.base import Passage
from app.services.library_service import ReindexReport
from app.services.vault_service import SavedNote
from app.storage.catalog import Book, IndexRecord
from app.utils.gpu import GpuStatus
from app.utils.ollama_runtime import LoadedModel
from app.utils.progress import ProgressView, StageView

ALL_CHAPTERS = -1

BOOK_COLUMNS = [
    "ID",
    "Title",
    "Author",
    "Format",
    "Lang",
    "Chapters",
    "Chunks",
    "Status",
    "Embedding model",
    "Index",
    "Added",
    "Indexed",
    "Details",
]
BOOK_COLUMN_WIDTHS = [90, 260, 170, 90, 60, 90, 80, 110, 190, 70, 150, 150, 300]
SCORE_COLUMNS = ["In context", "Chunk", "Chapter", "Dense", "BM25", "Fusion", "Reranker"]


def book_rows(books: Sequence[Book]) -> list[list[object]]:
    return [
        [
            book.book_id,
            book.title,
            book.author or "",
            book.format,
            book.language or "",
            book.chapter_count,
            book.chunk_count,
            book.status.value,
            book.embedding_model or "",
            f"v{book.index_version}" if book.index_version else "",
            _minutes(book.created_at),
            _minutes(book.indexed_at),
            book.status_detail or "",
        ]
        for book in books
    ]


def _minutes(timestamp: str | None) -> str:
    return timestamp[:16].replace("T", " ") if timestamp else ""


def book_choices(books: Sequence[Book]) -> list[tuple[str, str]]:
    return [(f"{book.book_id} · {book.title}", book.book_id) for book in books]


def chapter_choices(chapters: Sequence[tuple[int, str]], include_all: bool = True) -> list[tuple[str, int]]:
    choices = [(title, number) for number, title in chapters]
    return [("All chapters", ALL_CHAPTERS), *choices] if include_all else choices


def index_status(active: IndexRecord | None, needs_reindex: bool) -> str:
    if active is None:
        return "No index yet: the first book creates it."
    description = f"Index **v{active.version}** in `{active.collection}`, built with `{active.embedding_model}`."
    if needs_reindex:
        return (
            f"⚠️ {description} The embedding or chunking configuration no longer matches it. New books are "
            "refused until you run **Reindex the library**. Questions keep working on the current index."
        )
    return description


def sources_markdown(answer: Answer) -> str:
    """List the sources an answer cites, and what the reader should distrust about it."""
    lines = [f"- **[{citation.number}]** {citation.reference}" for citation in answer.citations]
    notes = []
    if answer.insufficient_evidence:
        notes.append("The model found no answer in the selected books.")
    elif not answer.citations:
        notes.append("⚠️ This answer cites no source.")
    if answer.invented_citations:
        notes.append(invented_note(answer.invented_citations))
    return "\n".join([*lines, *(f"\n{note}" for note in notes)])


def passages_markdown(passages: Sequence[Passage], citations: Sequence[Citation]) -> str:
    """Show the original text of each passage the model was given."""
    cited = {citation.number for citation in citations}
    sections = []
    for number, passage in enumerate(passages, start=1):
        chunk = passage.chunk
        place = [chunk.book_title, chunk.chapter_title, chunk.section_title]
        mark = " · cited" if number in cited else ""
        quoted = "\n".join(f"> {line}" if line else ">" for line in chunk.text.splitlines())
        title = ", ".join(part for part in place if part)
        sections.append(f"**[{number}]** {title}{mark}\n\n{quoted}")
    return "\n\n".join(sections) if sections else "No passages."


Subject = Literal["question", "chapter"]


def option_label(option: ModelOption) -> str:
    """How the Model dropdown lists a model: `<model> · <provider label>`, `local` for the local model."""
    return f"{option.name} · {option.provider_label}"


def model_notice(options: Sequence[ModelOption], subject: Subject) -> str:
    """What a sequence sends, and where, said before anything is sent (FR-008, FR-010).

    Empty for the local model alone, which sends nothing anywhere.
    """
    cloud = [option for option in options if not option.local]
    if not cloud:
        return ""
    parts: list[str] = []
    label = None
    for option in cloud:
        parts.append(option.name if option.provider_label == label else f"{option.provider_label}: {option.name}")
        label = option.provider_label
    sent = "The question and the passages found go to" if subject == "question" else "The chapter's text goes to"
    failing = "If it fails" if len(cloud) == 1 else "If they fail"
    done = "answers" if subject == "question" else "summarizes it"
    return f"{sent} {', then '.join(parts)}. {failing}, {options[-1].name} {done}, locally."


def found_status(count: int, first: ModelOption) -> str:
    """The Chat tab's status line once the passages are found, naming a cloud model asked first."""
    if first.local:
        return f"Found {count} passages. Writing the answer…"
    return f"Found {count} passages. Asking {first.name} ({first.provider_label})…"


def failure_status(event: AttemptFailed, models: ModelChoices) -> str:
    """The Chat tab's status line when a model fails and the next one is asked."""
    return f"⚠️ {event.attempt.describe(models.label_of(event.attempt.provider))} Asking {event.next_model}…"


def every_model_failed_status(error: AllModelsFailedError) -> str:
    """The Chat tab's status line when the last model of a sequence failed too: every failure."""
    return f"⚠️ {error}"


def timing_markdown(answer: Answer, models: ModelChoices | None = None) -> str:
    """The Chat tab's last status line. It names the model that answered when it is a cloud model
    or another one failed first, with a line per failure (FR-018)."""
    timing = f"in **{answer.total_seconds:.1f} s**"
    if answer.generation is not None:
        stats = answer.generation.stats
        timing = f"{timing} · {stats.completion_tokens} tokens at {stats.tokens_per_second:.0f} tokens/s"
    if models is None or answer.generation is None or not _named(answer, models):
        return f"Answered {timing}"
    lines = [f"Answered by {answer.model} ({models.label_of(answer.provider)}) {timing}"]
    lines += [f"⚠️ {attempt.describe(models.label_of(attempt.provider))}" for attempt in answer.attempts]
    return "\n\n".join(lines)


def _named(answer: Answer, models: ModelChoices) -> bool:
    """Whether an answer names its model: a cloud model's, or one that came after a failure."""
    return models.is_cloud_provider(answer.provider) or bool(answer.attempts)


def score_rows(answer: Answer) -> list[list[object]]:
    """List every candidate the search considered, best first, with the score of each stage."""
    in_context = {passage.chunk.chunk_id: number for number, passage in enumerate(answer.passages, start=1)}
    return [
        [
            f"[{in_context[passage.chunk.chunk_id]}]" if passage.chunk.chunk_id in in_context else "",
            passage.chunk.chunk_id,
            passage.chunk.chapter_title,
            _score(passage.dense_score),
            _score(passage.bm25_score),
            _score(passage.fusion_score),
            _score(passage.rerank_score),
        ]
        for passage in sorted(answer.retrieval.candidates, key=_rank, reverse=True)
    ]


def _rank(passage: Passage) -> float:
    for score in (passage.rerank_score, passage.fusion_score, passage.dense_score, passage.bm25_score):
        if score is not None:
            return score
    return 0.0


def _score(value: float | None) -> str:
    return "" if value is None else f"{value:.3f}"


def run_markdown(answer: Answer, embedding: str, reranker: str, models: ModelChoices | None = None) -> str:
    """Report a question's models, counts and timings.

    The LLM is the one that answered, or, when none was called, the one picked. A cloud model's
    answer, or one that came after a failure, names its provider and each failure first; a cloud
    model's measures that its provider doesn't report read "unavailable", and those the app takes
    itself say so, since they include the network (FR-024, FR-025).
    """
    retrieval = answer.retrieval
    named = models is not None and _named(answer, models)
    llm = f"`{answer.model}`"
    if named:
        llm = f"{llm} ({models.label_of(answer.provider)})"
    lines = [
        "| Measure | Value |",
        "| --- | --- |",
        f"| LLM | {llm} |",
    ]
    if named:
        for attempt in answer.attempts:
            failure = attempt.reason.describe(attempt.detail)
            lines.append(f"| Failed first | `{attempt.model}` ({models.label_of(attempt.provider)}): {failure} |")
    lines += [
        f"| Embedding model | `{embedding}` |",
        f"| Reranker | `{reranker}` |",
        f"| Candidates retrieved | {len(retrieval.candidates)} |",
        f"| Passages in the context | {len(answer.passages)} of {len(retrieval.passages)} selected |",
        f"| Retrieval | {retrieval.retrieval_seconds:.2f} s |",
        f"| Reranking | {retrieval.rerank_seconds:.2f} s |",
    ]
    if answer.generation is not None:
        cloud = models is not None and models.is_cloud_provider(answer.provider)
        lines.extend(_generation_rows(answer.generation.stats, measured_by_app=cloud))
    lines.append(f"| Total | {answer.total_seconds:.2f} s |")
    return "\n".join(lines)


def _generation_rows(stats: GenerationStats, measured_by_app: bool = False) -> list[str]:
    """The inference's rows. A measure the provider doesn't report reads "unavailable"; the app's own
    measures of a cloud model say so."""
    by_app = " (measured by the app)" if measured_by_app else ""
    return [
        f"| Prompt tokens | {stats.prompt_tokens} |",
        f"| Generated tokens | {stats.completion_tokens} |",
        f"| Time to first token | {stats.time_to_first_token:.2f} s |",
        f"| Generation speed | {stats.tokens_per_second:.1f} tokens/s{by_app} |",
        f"| Model loading | {_seconds(stats.load_seconds)} |",
        f"| Prompt processing | {_seconds(stats.prompt_seconds)} |",
        f"| Generation | {stats.generation_seconds:.2f} s{by_app} |",
        f"| Finished because | {stats.finish_reason} |",
    ]


def _seconds(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.2f} s"


def reasoning_label(answer: Answer, models: ModelChoices) -> str:
    """The label of a reasoning that the provider summarized, or nothing for one shown as it is."""
    if answer.generation is None or not answer.generation.thinking_summarized:
        return ""
    return f"A summary of the reasoning, as {models.label_of(answer.provider)} returns it"


def reasoning_text(answer: Answer, models: ModelChoices) -> str:
    """The reasoning, or, for a cloud model that returned none, that none came back (FR-025)."""
    if not answer.thinking and answer.generation is not None and models.is_cloud_provider(answer.provider):
        return "None came back."
    return answer.thinking


def gpu_markdown(gpu: GpuStatus | None, loaded: Sequence[LoadedModel]) -> str:
    if gpu is None:
        return "No GPU is visible to the application."
    lines = [f"**{gpu.name}**: {gpu.memory_used_mb} of {gpu.memory_total_mb} MiB in use."]
    for model in loaded:
        size = f"{model.size_bytes / 1e9:.1f} GB"
        lines.append(f"- `{model.name}`: {size}, {model.gpu_fraction:.0%} on the GPU, context {model.context_length}")
    if not loaded:
        lines.append("No model is loaded in Ollama.")
    return "\n".join(lines)


def prompt_text(messages: Sequence[Message]) -> str:
    return "\n\n".join(f"=== {message.role} ===\n{message.content}" for message in messages)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def summary_report(summary: ChapterSummary, models: ModelChoices | None = None) -> str:
    """Say how a summary was made, and what the reader should distrust about it.

    A summary that a cloud model wrote, or that came after a failure, names its provider, and a
    cloud model's adds the tokens it spent; a line per failed attempt follows (FR-022). A local
    summary with no failure reads as before.
    """
    cloud = models is not None and models.is_cloud_provider(summary.provider)
    how = f"{summary.strategy}, `{summary.model}`"
    if models is not None and (cloud or summary.attempts):
        how = f"{how}, {models.label_of(summary.provider)}"
    first = (
        f"Read **{summary.chunks_covered} of {summary.chunks_total}** chunks of the chapter, "
        f"in {_count(summary.steps, 'step')} and {summary.total_seconds:.0f} s "
        f"({how}). Cites {_count(len(summary.citations), 'passage')}."
    )
    if cloud:
        first += f" Read {summary.prompt_tokens:,} tokens and generated {summary.completion_tokens:,}."
    lines = [first]
    if models is not None:
        lines += [f"⚠️ {summary_attempt_line(attempt, models)}" for attempt in summary.attempts]
    lines += _summary_warnings(summary)
    return "\n\n".join(lines)


def _summary_warnings(summary: ChapterSummary) -> list[str]:
    """What the reader should distrust about a summary: what its steps lost, and what lookup found."""
    lines = []
    lost = summary.chunks_total - summary.chunks_covered
    if lost:
        lines.append(f"⚠️ {_count(lost, 'chunk')} cut off by the token limit.")
    if summary.incomplete_steps:
        steps = _count(summary.incomplete_steps, "step")
        lines.append(f"⚠️ {steps} hit the token limit: raise it in the configuration.")
    if summary.statements_without_source:
        statements = _count(summary.statements_without_source, "statement")
        lines.append(f"⚠️ {statements} resembling no passage of the chapter: check those first.")
    if summary.verification:
        lines.append(f"**Claim check:** {summary.verification}")
    return lines


def summary_attempt_line(attempt: Attempt, models: ModelChoices, separators: bool = True) -> str:
    """A summary's failed attempt, with the tokens a cloud attempt spent before it failed, which
    were billed too: "<model> (<provider label>) failed at step 3: it limited the rate, after reading
    9,120 tokens and generating 1,804." """
    where = f" at step {attempt.step}" if attempt.step else ""
    label = models.label_of(attempt.provider)
    line = f"{attempt.model} ({label}) failed{where}: {attempt.reason.describe(attempt.detail)}"
    if models.is_cloud_provider(attempt.provider) and attempt.prompt_tokens:
        read, generated = attempt.prompt_tokens, attempt.completion_tokens or 0
        if separators:
            line += f", after reading {read:,} tokens and generating {generated:,}"
        else:
            line += f", after reading {read} tokens and generating {generated}"
    return f"{line}."


def answer_attempt_line(attempt: Attempt, models: ModelChoices, separators: bool = True) -> str:
    """An ensemble answer's failed member or synthesizer, with the tokens its reply spent when it came
    back without text, as a summary's failed attempt gives them: "<model> (<provider label>) failed:
    <reason>, after reading 3,401 tokens and generating 802." Any other failure spent none that were
    counted, and reads as `Attempt.describe` words it."""
    line = attempt.describe(models.label_of(attempt.provider))
    if attempt.prompt_tokens is None:
        return line
    read, generated = attempt.prompt_tokens, attempt.completion_tokens or 0
    if separators:
        return f"{line.removesuffix('.')}, after reading {read:,} tokens and generating {generated:,}."
    return f"{line.removesuffix('.')}, after reading {read} tokens and generating {generated}."


def kept_summaries_origin(report: ReindexReport) -> str:
    """Who wrote the summaries a rebuild kept, as the report says: a cloud model, or also the
    ensemble, whichever model its synthesizer was (specs/013-llm-ensemble, contracts/records.md)."""
    if report.summaries_synthesized:
        return "written by a cloud model or synthesized by the ensemble"
    return "written by a cloud model"


def kept_summaries_notice(report: ReindexReport) -> str:
    """The summaries that a rebuild left as a cloud model wrote them, or nothing (FR-023)."""
    if not report.summaries_kept:
        return ""
    return (
        f"Kept as they were, {kept_summaries_origin(report)}: {'; '.join(report.summaries_kept)}. "
        "Their references "
        "may name sections that the rebuild changed: summarize a chapter again to refresh its summary."
    )


# The progress of library operations (specs/004-library-progress). The services report the stages,
# counts and times left; these only write them in the forms of FR-002.

# Scoped to the progress area by Gradio. A JavaScript template string: no dollar-brace in here.
PROGRESS_CSS = """
.progress { display: flex; flex-direction: column; gap: 4px; padding: 8px 0; }
.progress .head { display: flex; justify-content: space-between; gap: 12px; }
.progress .elapsed { font-variant-numeric: tabular-nums; opacity: 0.8; }
.progress .detail, .progress .meanwhile { opacity: 0.8; font-size: 0.95em; }
.progress progress { width: 100%; height: 10px; }
.progress.failed { color: var(--error-text-color, #b91c1c); }
"""


def elapsed_text(seconds: float) -> str:
    """0:38, or 1:02:05 past an hour."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def time_left_text(seconds: float) -> str:
    """Under a minute, rounded up to 5 s; from a minute on, to the nearest minute; "almost done" at zero."""
    if seconds <= 0:
        return "almost done"
    if seconds < 60:
        return f"about {max(5, math.ceil(seconds / 5) * 5)} s left"
    return f"about {round(seconds / 60)} min left"


def _position(stage: StageView, kind: str) -> str | None:
    return f"{kind} {stage.position} of {stage.stages}" if stage.position is not None else None


def _count_text(stage: StageView) -> str | None:
    if stage.total is None or stage.done is None:
        return None
    return f"{stage.done} of {stage.total} {stage.unit}" if stage.unit else f"{stage.done} of {stage.total}"


def _stage_parts(stage: StageView, kind: str) -> list[str]:
    """The stage as the commands write it: position, label, count, time left, note."""
    parts = [part for part in (_position(stage, kind), stage.label, _count_text(stage)) if part]
    if stage.time_left is not None:
        parts.append(time_left_text(stage.time_left))
    if stage.note:
        parts.append(stage.note)
    return parts


def _head(view: ProgressView) -> str:
    return f"{view.operation}, {view.subject}" if view.subject else view.operation


def _lower_first(label: str) -> str:
    return label[:1].lower() + label[1:]


def progress_text(view: ProgressView) -> str:
    """One line for the commands' error stream."""
    prefix = f"[{elapsed_text(view.elapsed)}] {_head(view)}"
    if view.outcome is not None:
        if view.outcome.succeeded:
            return f"{prefix}: done"
        return f"{prefix}: failed{_where(view)}"
    if view.stage is None:
        return f"{prefix}: starting"
    line = f"{prefix}: " + ", ".join(_stage_parts(view.stage, "stage"))
    if view.step is not None:
        line += ": " + ", ".join(_stage_parts(view.step, "step"))
    return line


def _where(view: ProgressView) -> str:
    """Where a failed operation stopped: " while embedding the chunks", and the book of a reindex."""
    outcome = view.outcome
    if outcome is None or outcome.stage is None:
        return ""
    where = f" while {_lower_first(outcome.stage)}"
    if outcome.item:
        where += f", at {outcome.item}"
    if outcome.step:
        where += f", while {_lower_first(outcome.step)}"
    return where


def failed_line(view: ProgressView) -> str:
    """Failed after 0:15, while embedding the chunks: Ollama is down."""
    where = _where(view)
    error = view.outcome.error if view.outcome else None
    return f"Failed after {elapsed_text(view.elapsed)}{',' + where if where else ''}: {error}"


def _bar(stage: StageView) -> str:
    if stage.total is None or stage.done is None:
        return "<progress></progress>"
    if stage.total == 0:
        return '<progress value="1" max="1"></progress>'
    return f'<progress value="{stage.done}" max="{stage.total}"></progress>'


def _stage_html(stage: StageView, kind: str) -> str:
    """A stage, or a step: its name and position, its bar, and its count, time left and note."""
    title = " — ".join(part for part in (stage.label, _position(stage, kind)) if part)
    detail = [part for part in (_count_text(stage),) if part]
    if stage.time_left is not None:
        detail.append(time_left_text(stage.time_left))
    if stage.note:
        detail.append(stage.note)
    lines = [f'<div class="line">{html.escape(title)}</div>', _bar(stage)]
    if detail:
        lines.append(f'<div class="detail">{html.escape(" · ".join(detail))}</div>')
    return "".join(lines)


def progress_html(view: ProgressView | None) -> str:
    """The progress area while an operation runs, or its failure once it has failed. Empty before it begins."""
    if view is None:
        return ""
    if view.outcome is not None and not view.outcome.succeeded:
        return outcome_html(failed_line(view), succeeded=False)
    head = html.escape(view.operation) + (f" · {html.escape(view.subject)}" if view.subject else "")
    parts = [
        f'<div class="head"><strong>{head}</strong><span class="elapsed">{elapsed_text(view.elapsed)}</span></div>'
    ]
    if view.stage is not None:
        parts.append(_stage_html(view.stage, "stage"))
    if view.step is not None:
        parts.append(_stage_html(view.step, "step"))
    if view.stage is None:
        parts.append("<progress></progress>")
    if view.meanwhile:
        parts.append(f'<div class="meanwhile">{html.escape(view.meanwhile)}</div>')
    return f'<div class="progress">{"".join(parts)}</div>'


def starting_html(label: str) -> str:
    """What the area shows from the click until the operation's progress begins."""
    return f'<div class="progress"><div class="line">{html.escape(label)}: starting</div><progress></progress></div>'


def outcome_html(line: str, succeeded: bool) -> str:
    """The line the area keeps once the operation has ended."""
    classes = "progress" if succeeded else "progress failed"
    return f'<div class="{classes}"><div class="line">{html.escape(line)}</div></div>'


def added_line(book: Book, elapsed: float) -> str:
    return (
        f"Added in {elapsed_text(elapsed)}. {book.book_id}: {book.title}, "
        f"with {book.chapter_count} chapters and {book.chunk_count} chunks."
    )


def replaced_line(book: Book, elapsed: float) -> str:
    return f"Replaced in {elapsed_text(elapsed)}. {book.book_id} is now {book.title}, with {book.chunk_count} chunks."


def reprocessed_line(book: Book, elapsed: float) -> str:
    return f"Processed again in {elapsed_text(elapsed)}. {book.book_id}: {book.chunk_count} chunks."


def removed_line(book_id: str, archived: bool, elapsed: float) -> str:
    original = "its original is in the archive" if archived else "its original was deleted"
    return f"Removed in {elapsed_text(elapsed)}. {book_id} is gone; {original}."


def reindexed_line(report: ReindexReport, elapsed: float) -> str:
    notes = [
        f"Reindexed in {elapsed_text(elapsed)}.",
        f"Index v{report.index_version} is active: {report.books} books, {report.chunks} chunks.",
    ]
    if report.adopted:
        notes.append(f"Brought back from their originals: {', '.join(report.adopted)}.")
    if report.failed:
        notes.append(f"Still failing: {', '.join(report.failed)}.")
    if report.summaries_failed:
        failed = len(report.summaries_failed)
        notes.append(f"{failed} {'summary' if failed == 1 else 'summaries'} not written.")
    return " ".join(notes)


def index_reset_line(elapsed: float) -> str:
    return (
        f"Reset in {elapsed_text(elapsed)}. The index is gone and the originals are kept. "
        "Reindex the library to rebuild it."
    )


def everything_reset_line(elapsed: float) -> str:
    return f"Reset in {elapsed_text(elapsed)}. The library is empty."


# The ensemble (specs/013-llm-ensemble, contracts/interface.md)

WRITING = "Writing…"
ALL_ABSTAINED_NOTE = "No member of the panel found an answer in the selected books."
SYNTHESIS_CUT_OFF = "⚠️ The final answer stopped at its token limit: raise max_tokens in config/generation.yaml."


def _and(items: Sequence[str]) -> str:
    """Items as a sentence lists them: `a`, `a and b`, `a, b and c`."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _named_option(option: ModelOption) -> str:
    return f"{option.name} ({option.provider_label})"


def ensemble_found_status(count: int, members: Sequence[ModelOption]) -> str:
    """The Chat tab's status line once the passages are found: the members asked."""
    return f"Found {count} passages. Asking {_and([_named_option(option) for option in members])}…"


def member_end_line(member: MemberAnswer, models: ModelChoices) -> str:
    """A member's end, as the Chat tab's status and `ask` say it: answered, found nothing, or failed."""
    label = models.label_of(member.provider)
    if member.failure is not None:
        return member.failure.describe(label)
    if member.outcome is MemberOutcome.ABSTAINED:
        return f"{member.model} ({label}) found no answer in the passages."
    return f"{member.model} ({label}) answered in {member.seconds:.1f} s."


def member_end_status(member: MemberAnswer, waiting: Sequence[ModelOption], models: ModelChoices) -> str:
    """The Chat tab's status line when a member ends, and the members still writing."""
    line = member_end_line(member, models)
    if member.failure is not None:
        line = f"⚠️ {line}"
    if waiting:
        line += f" Waiting for {_and([_named_option(option) for option in waiting])}…"
    return line


def final_started_status(model: str, label: str, synthesis: bool, answers: int) -> str:
    """The Chat tab's status line when the final answer starts: the synthesis, or the local model alone."""
    if synthesis:
        return f"{model} ({label}) is writing the final answer from {_count(answers, 'answer')}…"
    return f"⚠️ Every member failed. {model} is answering alone, locally…"


def final_started_line(model: str, label: str, synthesis: bool) -> str:
    """`ask`'s line when the final answer starts: the synthesis, or the local model alone."""
    if synthesis:
        return f"{model} ({label}) writes the final answer."
    return f"Every member failed: {model} answers alone, locally."


def member_writing_title(option: ModelOption) -> str:
    """A member's accordion title while it writes: closed, the accordion shows no more than this."""
    return f"{option_label(option)}: writing…"


def _member_name(model: str, provider: str, models: ModelChoices) -> str:
    return f"{model} · {models.label_of(provider)}"


def member_title(member: MemberAnswer, models: ModelChoices) -> str:
    """A member's accordion title once it ended: its model and how it ended. It scores and ranks
    nothing (FR-017)."""
    name = _member_name(member.model, member.provider, models)
    if member.answer is None:
        return f"⚠️ {name}: failed"
    if member.outcome is MemberOutcome.ABSTAINED:
        return f"{name}: found no answer"
    return f"{name}: answered in {member.seconds:.1f} s"


def member_summary_title(member: MemberSummary, models: ModelChoices) -> str:
    """A member's accordion title in the Summarization tab: its model and how it ended."""
    name = _member_name(member.model, member.provider, models)
    if member.summary is None:
        return f"⚠️ {name}: failed"
    return f"{name}: summarized in {member.seconds:.0f} s"


def member_box(member: MemberAnswer) -> str:
    """A member's box once it ended: its answer and what follows it, or why it failed. It scores and
    ranks nothing (FR-017)."""
    if member.answer is None:
        failure = member.failure
        reason = failure.reason.describe(failure.detail) if failure else "it gave no answer"
        # How long it was waited on, as an answer's box says its time (FR-015).
        failed = f"⚠️ Failed after {member.seconds:.1f} s: {reason}."
        if failure is not None and failure.prompt_tokens is not None:
            # Its reply came back without text, and spent its tokens all the same: an answer's box gives them.
            return f"{failed}\n\n{failure.prompt_tokens:,} tokens read, {failure.completion_tokens or 0:,} generated"
        return failed
    answer = member.answer
    parts = [answer.text]
    if answer.generation is not None and answer.generation.stats.finish_reason == "length":
        parts.append("⚠️ Stopped at its token limit.")
    if member.outcome is MemberOutcome.ABSTAINED:
        # The sources it cited, if any, the numbers it invented, and its time and tokens below, as `ask`
        # prints them (FR-015).
        cited = [f"- **[{citation.number}]** {citation.reference}" for citation in answer.citations]
        parts += ["Found no answer in the passages.", "\n".join(cited)]
        if answer.invented_citations:
            parts.append(invented_note(answer.invented_citations))
    else:
        parts.append(sources_markdown(answer))
    if answer.generation is not None:
        stats = answer.generation.stats
        parts.append(
            f"{member.seconds:.1f} s · {stats.prompt_tokens:,} tokens read, {stats.completion_tokens:,} generated"
        )
    return "\n\n".join(part for part in parts if part)


def ensemble_status(answer: EnsembleAnswer, models: ModelChoices) -> str:
    """The Chat tab's last status line for an ensemble's answer, by its outcome."""
    synthesizer = f"{answer.synthesizer} ({models.label_of(answer.synthesizer_provider)})"
    final = answer.final
    failed = [f"⚠️ {answer_attempt_line(member.failure, models)}" for member in answer.members if member.failure]
    # A failed member is said in every outcome's last status, as the Summarization report says it, with
    # the tokens its reply spent when it came back without text (FR-023).
    if answer.outcome is EnsembleOutcome.SYNTHESIZER_FAILED and answer.synthesizer_failure is not None:
        failure = answer_attempt_line(answer.synthesizer_failure, models)
        return "\n\n".join([f"⚠️ {failure} The members' answers are below; no final answer was written.", *failed])
    if answer.outcome is EnsembleOutcome.ALL_ABSTAINED:
        abstained = (
            f"No member found the answer in the passages, so {synthesizer} wasn't asked. "
            f"In **{answer.total_seconds:.1f} s**"
        )
        return "\n\n".join([abstained, *failed])
    if final is None or answer.outcome is EnsembleOutcome.NOTHING_RETRIEVED:
        return timing_markdown(final, models) if final is not None else ""
    timing = f"in **{answer.total_seconds:.1f} s**"
    if final.generation is not None:
        stats = final.generation.stats
        timing = f"{timing} · {stats.completion_tokens} tokens at {stats.tokens_per_second:.0f} tokens/s"
    if answer.outcome is EnsembleOutcome.LOCAL_ALONE:
        lines = [f"Answered by {final.model} ({models.label_of(final.provider)}) {timing}", *failed]
    else:
        lines = [f"Synthesized by {synthesizer} from {_count(len(answer.order), 'answer')} {timing}", *failed]
        if final.generation is not None and final.generation.stats.finish_reason == "length":
            lines.append(SYNTHESIS_CUT_OFF)
    return "\n\n".join(lines)


def ensemble_sources_markdown(answer: EnsembleAnswer) -> str:
    """The sources under the main box: the final answer's, as a single answer's are listed."""
    if answer.outcome is EnsembleOutcome.ALL_ABSTAINED:
        return ALL_ABSTAINED_NOTE
    return sources_markdown(answer.final) if answer.final is not None else ""


def ensemble_passages_markdown(answer: EnsembleAnswer) -> str:
    """The passages the final answer was given, or, without one, those the members were."""
    if answer.final is not None and answer.final.passages:
        return passages_markdown(answer.final.passages, answer.final.citations)
    return passages_markdown(answer.passages, ())


def ensemble_run_markdown(answer: EnsembleAnswer, embedding: str, reranker: str, models: ModelChoices) -> str:
    """Report an ensemble's question: who wrote the final answer, each member, then the rest as today
    (FR-026). Nothing scores or ranks a member (FR-017)."""
    synthesizer = f"`{answer.synthesizer}` ({models.label_of(answer.synthesizer_provider)})"
    final = answer.final
    if answer.outcome is EnsembleOutcome.SYNTHESIZED:
        llm = f"{synthesizer}, from the panel's answers"
    elif answer.outcome is EnsembleOutcome.ALL_ABSTAINED:
        llm = f"none: every member found no answer, so `{answer.synthesizer}` wasn't asked"
    elif answer.outcome is EnsembleOutcome.SYNTHESIZER_FAILED and answer.synthesizer_failure is not None:
        failure = answer.synthesizer_failure
        llm = f"{synthesizer} failed: {failure.reason.describe(failure.detail)}"
        if failure.prompt_tokens is not None:
            llm += f", {failure.prompt_tokens} + {failure.completion_tokens or 0} tokens"
    elif answer.outcome is EnsembleOutcome.LOCAL_ALONE and final is not None:
        llm = f"`{final.model}`, alone, after every member failed"
    elif answer.outcome is EnsembleOutcome.NOTHING_RETRIEVED:
        # Said, not left to the synthesizer's name, which would read as the model that answered (FR-026).
        found = "no passage fitted" if answer.retrieval.passages else "nothing was retrieved"
        llm = f"none: {found}, so no model was asked"
    else:
        llm = f"`{answer.synthesizer}`"
    lines = ["| Measure | Value |", "| --- | --- |", f"| LLM | {llm} |"]
    for member in answer.members:
        letter = answer.letter_of(member.index)
        name = f"`{member.model}` ({models.label_of(member.provider)})"
        if (failure := member.failure) is not None:
            what = f"failed after {member.seconds:.1f} s: {failure.reason.describe(failure.detail)}"
            if failure.prompt_tokens is not None:
                # Its reply came back without text: the tokens it spent, as an answer's row gives them.
                what += f", {failure.prompt_tokens} + {failure.completion_tokens or 0} tokens"
        else:
            what = f"{member.outcome.value}, {member.seconds:.1f} s"
            if member.answer is not None and member.answer.generation is not None:
                stats = member.answer.generation.stats
                what += f", {stats.prompt_tokens} + {stats.completion_tokens} tokens"
        lines.append(f"| Member{f' {letter}' if letter else ''} | {name}: {what} |")
    retrieval = answer.retrieval
    passages = final.passages if final is not None and final.passages else answer.passages
    lines += [
        f"| Embedding model | `{embedding}` |",
        f"| Reranker | `{reranker}` |",
        f"| Candidates retrieved | {len(retrieval.candidates)} |",
        f"| Passages in the context | {len(passages)} of {len(retrieval.passages)} selected |",
        f"| Retrieval | {retrieval.retrieval_seconds:.2f} s |",
        f"| Reranking | {retrieval.rerank_seconds:.2f} s |",
    ]
    if final is not None and final.generation is not None:
        lines.extend(_generation_rows(final.generation.stats, measured_by_app=models.is_cloud_provider(final.provider)))
    lines.append(f"| Total | {answer.total_seconds:.2f} s |")
    return "\n".join(lines)


def ensemble_context(answer: EnsembleAnswer) -> Sequence[Message]:
    """The final context, as sent: the synthesis prompt, or the local model's when it answered alone."""
    if answer.synthesis_messages:
        return answer.synthesis_messages
    return answer.final.messages if answer.final is not None else ()


def members_prompt(answer: EnsembleAnswer) -> Sequence[Message]:
    """The prompt every member got, one and the same, even when every member failed (FR-026)."""
    return answer.member_messages


def ensemble_score_rows(answer: EnsembleAnswer) -> list[list[object]]:
    """The search's candidates, "In context" marking the final context's passages: the local model's
    own, fitted to its window, when it answered alone, and otherwise the ones everyone got (FR-026)."""
    alone = answer.outcome is EnsembleOutcome.LOCAL_ALONE and answer.final is not None
    return score_rows(answer.final if alone else answer)  # type: ignore[arg-type]


def sent_to(summary: EnsembleSummary) -> str:
    """What a synthesizer that failed was asked with, for the report to say whether the chapter's
    text went (FR-009, FR-021); empty when it wasn't asked, which its failure says."""
    if not summary.synthesizer_asked:
        return ""
    if summary.read_chapter:
        return "It was asked with the members' summaries and the chapter's text."
    return "It was asked with the members' summaries, without the chapter's text, which didn't fit."


def ensemble_summary_report(summary: EnsembleSummary, models: ModelChoices) -> str:
    """Say how an ensemble's summary was made, and what the reader should distrust about it
    (contracts/interface.md, "The Summarization tab"): the synthesis, or the local model's summary
    after every member failed, or the synthesizer's failure; then a line per failed member."""
    final = summary.final
    failed = [f"⚠️ {summary_attempt_line(member.failure, models)}" for member in summary.members if member.failure]
    synthesizer = f"{summary.synthesizer} ({models.label_of(summary.synthesizer_provider)})"
    if summary.outcome is EnsembleOutcome.SYNTHESIZER_FAILED and summary.synthesizer_failure is not None:
        # Its step and the tokens it spent, which were billed, as a failed member's line gives them, and
        # whether the chapter's text went with what it was sent (FR-009, FR-021).
        line = " ".join(
            part for part in (summary_attempt_line(summary.synthesizer_failure, models), sent_to(summary)) if part
        )
        return "\n\n".join(
            [
                f"⚠️ {line} The members' summaries are below; no final summary was written, so there is "
                "nothing to download.",
                *failed,
            ]
        )
    if final is None:
        return "\n\n".join(failed)
    if summary.outcome is EnsembleOutcome.LOCAL_ALONE:
        # Said in the report that stays, not only in the progress (FR-024).
        alone = f"⚠️ Every member failed, so `{final.model}` summarized the chapter alone, locally."
        return "\n\n".join([alone, summary_report(final, models), *failed])
    chapter = "with the chapter's text" if summary.read_chapter else "without the chapter's text, which didn't fit"
    first = (
        f"Synthesized by {synthesizer} from {len(summary.order)} summar{'y' if len(summary.order) == 1 else 'ies'}, "
        f"{chapter}, in {_count(final.steps, 'step')} and {summary.total_seconds:.0f} s. "
        f"Cites {_count(len(final.citations), 'passage')}."
    )
    if models.is_cloud_provider(final.provider):
        first += f" Read {final.prompt_tokens:,} tokens and generated {final.completion_tokens:,}."
    return "\n\n".join([first, *_summary_warnings(final), *failed])


def member_summary_box(member: MemberSummary, models: ModelChoices) -> str:
    """A member's part, in its accordion under the final summary: its report line, as a single
    model's summary report reads, and its whole summary, with its own citations; or why it failed."""
    if member.summary is None or member.failure is not None:
        failure = member.failure
        return f"⚠️ {summary_attempt_line(failure, models)}" if failure else "⚠️ Failed."
    return f"{summary_report(member.summary, models)}\n\n{member.summary.text}"


def saved_status(saved: SavedNote) -> str:
    """A save's message, as the tab's status line shows it: a path in the vault may hold characters
    that Markdown would read as formatting (specs/016-obsidian-vault)."""
    return re.sub(r"([\\`*_{}\[\]<>|~!#])", r"\\\1", saved.message)

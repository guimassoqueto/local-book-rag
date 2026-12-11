"""Command line entry point. Gradio and these commands call the same service layer."""

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.container import Container, build_container
from app.errors import AllModelsFailedError, BookRagError, NothingToSaveError
from app.generation.base import AttemptFailed, TextDelta
from app.generation.choices import ModelChoices
from app.generation.ensemble import EnsembleChoice, EnsembleOutcome, SingleChoice
from app.generation.ensemble_answers import EnsembleAnswer, FinalStarted, MemberAnswer, MemberDone
from app.generation.ensemble_summaries import EnsembleSummary
from app.generation.question_answering import Answer
from app.generation.summarization import ChapterSummary
from app.interface.formatting import (
    answer_attempt_line,
    final_started_line,
    kept_summaries_origin,
    member_end_line,
    model_notice,
    progress_text,
    sent_to,
    summary_attempt_line,
)
from app.retrieval.base import RetrievalFilters
from app.services.reset_service import CONFIRM_RESET_EVERYTHING, CONFIRM_RESET_INDEX
from app.services.vault_service import SavedNote
from app.utils.huggingface import local_snapshot
from app.utils.progress import Progress
from app.utils.tokenization import create_token_counter

_FALLBACK_HELP = "a cloud model to ask if the one before it fails; repeat, in order. The local model answers last"
# argparse only parses the ensemble's options: the service decides what they ask for (FR-038).
_MEMBER_HELP = "a model of the ensemble's panel, in place of ENSEMBLE_MEMBERS; repeat for each"


def main(argv: list[str] | None = None) -> None:
    arguments = _build_parser().parse_args(argv)
    try:
        arguments.handler(build_container(console_logs=arguments.handler is _serve), arguments)
    except BookRagError as exc:
        sys.exit(f"error: {exc}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="book-rag", description="Local book RAG research platform")
    commands = parser.add_subparsers(required=True, metavar="command")

    serve = commands.add_parser("serve", help="start the Gradio interface")
    serve.set_defaults(handler=_serve)

    doctor = commands.add_parser("doctor", help="check the services, models and GPU")
    doctor.add_argument("--inference", action="store_true", help="also run the models, which loads them into memory")
    doctor.set_defaults(handler=_doctor)

    pull = commands.add_parser("pull-models", help="download the configured models")
    pull.add_argument("--all", action="store_true", help="also every model with a profile, for benchmarks")
    pull.set_defaults(handler=_pull_models)

    add_book = commands.add_parser("add-book", help="add a Markdown book (.md, .markdown) to the library")
    add_book.add_argument("path", type=Path, help="the file to add")
    add_book.set_defaults(handler=_add_book)

    list_books = commands.add_parser("list-books", help="list the books in the library")
    list_books.set_defaults(handler=_list_books)

    replace_book = commands.add_parser("replace-book", help="swap a book for a new Markdown file, keeping its ID")
    replace_book.add_argument("book", help="a book ID")
    replace_book.add_argument("path", type=Path, help="the new Markdown file")
    replace_book.set_defaults(handler=_replace_book)

    remove_book = commands.add_parser("remove-book", help="remove a book and everything derived from it")
    remove_book.add_argument("book", help="a book ID")
    remove_book.add_argument("--archive", action="store_true", help="keep the original in data/archive")
    remove_book.add_argument("--confirm", help="the book's ID again, instead of being asked")
    remove_book.set_defaults(handler=_remove_book)

    reindex_book = commands.add_parser("reindex-book", help="process a book again from its original")
    reindex_book.add_argument("book", help="a book ID")
    reindex_book.set_defaults(handler=_reindex_book)

    reindex_all = commands.add_parser("reindex-all", help="rebuild the index from the original documents")
    reindex_all.add_argument("--regenerate-summaries", action="store_true", help="also write the saved summaries again")
    reindex_all.set_defaults(handler=_reindex_all)

    reset_index = commands.add_parser("reset-index", help="delete everything derived, keeping the originals")
    reset_index.add_argument("--confirm", help=f"'{CONFIRM_RESET_INDEX}', instead of being asked")
    reset_index.set_defaults(handler=_reset_index)

    reset_everything = commands.add_parser("reset-everything", help="delete the library, originals included")
    reset_everything.add_argument("--confirm", help=f"'{CONFIRM_RESET_EVERYTHING}', instead of being asked")
    reset_everything.set_defaults(handler=_reset_everything)

    search = commands.add_parser("search", help="show the passages retrieved for a question")
    search.add_argument("question")
    search.add_argument("--book", action="append", default=[], help="a book ID; repeat for several")
    search.add_argument("--chapter", action="append", type=int, default=[], help="a chapter number; repeat for several")
    search.add_argument("--section", action="append", default=[], help="a section title; repeat for several")
    search.add_argument("--language", action="append", default=[], help="an ISO 639-1 code; repeat for several")
    search.set_defaults(handler=_search)

    ask = commands.add_parser("ask", help="answer a question from the library")
    ask.add_argument("question")
    ask.add_argument("--book", action="append", default=[], help="a book ID; repeat for several")
    ask.add_argument("--chapter", action="append", type=int, default=[], help="a chapter number; repeat for several")
    ask.add_argument("--language", help="the language to answer in, such as Portuguese")
    ask.add_argument("--model", help="the model to answer with: the local one unless a cloud model is named")
    ask.add_argument("--fallback", action="append", default=[], help=_FALLBACK_HELP)
    ask.add_argument(
        "--ensemble", action="store_true", help="answer with the ensemble: a panel of models, then a synthesizer"
    )
    ask.add_argument("--member", action="append", help=_MEMBER_HELP)
    ask.add_argument("--synthesizer", help="the model that writes the final answer, in place of ENSEMBLE_SYNTHESIZER")
    ask.add_argument(
        "--vault", action="store_true", help="save the final answer to the Obsidian vault (OBSIDIAN_VAULT)"
    )
    ask.set_defaults(handler=_ask)

    summarize = commands.add_parser("summarize", help="summarize a chapter")
    summarize.add_argument("book", help="a book ID")
    summarize.add_argument("chapter", type=int, help="the chapter's number")
    summarize.add_argument("--type", default="standard", help="brief, standard, comprehensive or analytical")
    summarize.add_argument("--language", help="the language to write in, such as Portuguese")
    summarize.add_argument("--save", action="store_true", help="keep the summary in data/summaries")
    summarize.add_argument("--model", help="the model to write with: the local one unless a cloud model is named")
    summarize.add_argument("--fallback", action="append", default=[], help=_FALLBACK_HELP)
    summarize.add_argument(
        "--ensemble", action="store_true", help="summarize with the ensemble: a panel of models, then a synthesizer"
    )
    summarize.add_argument("--member", action="append", help=_MEMBER_HELP)
    summarize.add_argument(
        "--synthesizer", help="the model that writes the final summary, in place of ENSEMBLE_SYNTHESIZER"
    )
    summarize.add_argument(
        "--vault", action="store_true", help="save the final summary to the Obsidian vault (OBSIDIAN_VAULT)"
    )
    summarize.set_defaults(handler=_summarize)

    validate = commands.add_parser("validate-benchmark", help="check the benchmark's questions against its books")
    validate.set_defaults(handler=_validate_benchmark)

    benchmark = commands.add_parser("benchmark", help="run an experiment from benchmarks/experiments")
    benchmark.add_argument("experiment", type=Path, help="the experiment's YAML file")
    benchmark.add_argument("--limit", type=int, help="questions per book and category, for a quick pass")
    benchmark.add_argument("--commit", help="the code's commit, recorded with the results")
    benchmark.set_defaults(handler=_benchmark)

    report = commands.add_parser("benchmark-report", help="show a benchmark run's results as Markdown")
    report.add_argument("results", type=Path, help="the run's directory, in benchmarks/results")
    report.add_argument("--baseline", help="a variant to compare the others with, item by item")
    report.set_defaults(handler=_benchmark_report)

    return parser


def _serve(container: Container, _: argparse.Namespace) -> None:
    from app.interface.gradio_app import serve  # gradio is slow to import, and only this command needs it

    serve(container)


def _doctor(container: Container, arguments: argparse.Namespace) -> None:
    results = container.health.run(inference=arguments.inference, providers=True)
    for result in results:
        print(f"[{' ok ' if result.ok else 'FAIL'}] {result.name:<20} {result.detail}")
    if not all(result.ok for result in results):
        sys.exit(1)


def _pull_models(container: Container, arguments: argparse.Namespace) -> None:
    settings = container.settings
    models = {settings.llm.model, settings.embedding.model}
    if arguments.all:
        models |= set(settings.llm_profiles) | set(settings.embedding_profiles)
    for model in sorted(models):
        print(f"{model}:")
        last_status = None
        for progress in container.runtime.pull(model):
            if progress.status != last_status:
                print(f"  {progress.status}")
                last_status = progress.status

    print(f"{settings.reranker.model}:\n  {local_snapshot(settings.reranker.model)}")
    # A configured cloud provider's models count tokens with its profile's tokenizer, downloaded here
    # so that a first cloud request doesn't fetch it. No provider is contacted, and without the
    # settings nothing more is downloaded or printed (FR-002).
    configured = {provider.name for provider, _ in container.models.cloud_setup.providers}
    tokenizers = [settings.embedding_profile.tokenizer, settings.llm_profile.tokenizer]
    tokenizers += [profile.tokenizer for name, profile in settings.cloud_profiles.items() if name in configured]
    for tokenizer in dict.fromkeys(tokenizers):
        create_token_counter(tokenizer).count("downloads the tokenizer once")
        print(f"tokenizer {tokenizer.name}: ready")


# A count line at most every 2 seconds for a stage (specs/004-library-progress, FR-014).
_PROGRESS_INTERVAL = 2.0


def _progress() -> Progress:
    """A library operation's stages and counts on the error stream, so standard output stays its result."""
    return Progress(
        sink=lambda view: print(progress_text(view), file=sys.stderr, flush=True), interval=_PROGRESS_INTERVAL
    )


def _add_book(container: Container, arguments: argparse.Namespace) -> None:
    book = container.books.add_book(arguments.path, arguments.path.name, progress=_progress())
    print(f"{book.book_id}: {book.title} ({book.chapter_count} chapters, {book.chunk_count} chunks, {book.status})")


def _replace_book(container: Container, arguments: argparse.Namespace) -> None:
    book = container.books.replace_book(arguments.book, arguments.path, arguments.path.name, progress=_progress())
    print(f"{book.book_id}: {book.title} ({book.chapter_count} chapters, {book.chunk_count} chunks, {book.status})")


def _remove_book(container: Container, arguments: argparse.Namespace) -> None:
    confirmation = arguments.confirm or input(f"Type {arguments.book} to remove it: ")
    container.books.remove_book(arguments.book, confirmation, archive_original=arguments.archive, progress=_progress())
    print(f"{arguments.book} removed.")


def _reindex_book(container: Container, arguments: argparse.Namespace) -> None:
    book = container.books.reindex_book(arguments.book, progress=_progress())
    print(f"{book.book_id}: {book.title} ({book.chapter_count} chapters, {book.chunk_count} chunks, {book.status})")


def _reindex_all(container: Container, arguments: argparse.Namespace) -> None:
    report = container.library.reindex_all(arguments.regenerate_summaries, progress=_progress())
    print(f"Index v{report.index_version} ({report.collection}) is active, built with {report.embedding_model}:")
    print(f"  {report.books} books, {report.chunks} chunks")
    if report.adopted:
        print(f"  brought back from their originals: {', '.join(report.adopted)}")
    if report.failed:
        print(f"  still failing: {', '.join(report.failed)}")
    if report.summaries_regenerated:
        print(f"  {report.summaries_regenerated} summaries written again")
    for failure in report.summaries_failed:
        print(f"  summary not written: {failure}")
    if report.summaries_kept:
        print(f"  kept as they were, {kept_summaries_origin(report)}: {'; '.join(report.summaries_kept)}")
        print("  their references may name sections that the rebuild changed: summarize a chapter again to refresh it")


def _reset_index(container: Container, arguments: argparse.Namespace) -> None:
    prompt = f"This deletes the index, summaries and catalog, keeping the originals. Type {CONFIRM_RESET_INDEX}: "
    container.resets.reset_index(arguments.confirm or input(prompt), progress=_progress())
    print("The index is gone and the originals are kept. reindex-all rebuilds the library from them.")


def _reset_everything(container: Container, arguments: argparse.Namespace) -> None:
    prompt = f"This deletes the whole library, original documents included. Type {CONFIRM_RESET_EVERYTHING}: "
    container.resets.reset_everything(arguments.confirm or input(prompt), progress=_progress())
    print("The library is empty.")


def _list_books(container: Container, _: argparse.Namespace) -> None:
    for book in container.books.list_books():
        print(f"{book.book_id}  {book.status:<10} {book.format:<8} {book.chunk_count:>5} chunks  {book.title}")


def _choice(container: Container, arguments: argparse.Namespace) -> SingleChoice | EnsembleChoice:
    """What a request asks for, which the service decides from every option given (FR-038). A
    namespace without the ensemble's options, as the commands built before it, asks for one model."""
    return container.panels.choose(
        getattr(arguments, "ensemble", False),
        arguments.model,
        arguments.fallback,
        getattr(arguments, "member", None),
        getattr(arguments, "synthesizer", None),
    )


def _vault_asked(container: Container, arguments: argparse.Namespace) -> bool:
    """Whether the request saves to the vault, which is checked first: before any notice, and before
    a model call spent on what couldn't be kept (specs/016-obsidian-vault, FR-027). A namespace
    without the option, as the commands built before it, saves nothing."""
    if getattr(arguments, "vault", False):
        container.vault.require()
        return True
    return False


def _save_to_vault(save: Callable[[], SavedNote], kind: str, failure: str | None = None) -> None:
    """Save the final answer or summary, and say where it went on standard error. With nothing to
    save, the command ends with status 1, after the line that says why there's no final one, if any."""
    try:
        saved = save()
    except NothingToSaveError:
        if failure:
            print(failure, file=sys.stderr)
        sys.exit(f"Nothing was saved to the vault: no model wrote {kind}.")
    print(saved.message, file=sys.stderr)


def _ask(container: Container, arguments: argparse.Namespace) -> None:
    filters = RetrievalFilters(book_ids=tuple(arguments.book), chapter_numbers=tuple(arguments.chapter))
    models = container.models
    vault = _vault_asked(container, arguments)
    choice = _choice(container, arguments)
    if isinstance(choice, EnsembleChoice):
        _ask_ensemble(container, arguments, filters, choice, vault)
        return
    model, fallbacks = choice.model, choice.fallbacks
    # Before anything is sent, what goes where (FR-008). A refused name stops here, as an error.
    if notice := model_notice(models.describe(model, fallbacks), "question"):
        print(notice, file=sys.stderr, flush=True)
    question, language = arguments.question, arguments.language
    printed = False  # by the model being asked
    answer: Answer | None = None
    try:
        for event in container.questions.stream(question, filters, language, model=model, fallbacks=fallbacks):
            if isinstance(event, TextDelta):
                print(event.text, end="", flush=True)
                printed = True
            elif isinstance(event, AttemptFailed):
                # A terminal can't take back what it printed, so the failed model's text is marked.
                failure = event.attempt.describe(models.label_of(event.attempt.provider))
                print(
                    f"\n{failure} The text above is discarded: {event.next_model} answers from the start.",
                    file=sys.stderr,
                    flush=True,
                )
                printed = False
            elif isinstance(event, Answer):
                _print_sources(event, models)
                answer = event
    except AllModelsFailedError:
        if printed:  # the last model's text, which no answer follows
            print("\nThe text above is discarded: no model could answer.", file=sys.stderr, flush=True)
        raise
    if vault and answer is not None:
        _save_to_vault(lambda: container.vault.save_answer(answer, filters, language), "an answer")


def _ask_ensemble(
    container: Container,
    arguments: argparse.Namespace,
    filters: RetrievalFilters,
    choice: EnsembleChoice,
    vault: bool = False,
) -> None:
    """Ask the ensemble: each member's end and who writes the final answer on standard error, the
    final answer streamed on standard output, then each member's answer whole (specs/013-llm-ensemble,
    contracts/interface.md)."""
    models, panels = container.models, container.panels
    # Before anything is sent, what goes where (FR-009). choose() refused a panel that breaks a rule.
    print(panels.notice(panels.describe(choice.members, choice.synthesizer), "question"), file=sys.stderr, flush=True)
    printed = False
    answer: EnsembleAnswer | None = None
    stream = container.ensemble_answers.stream  # type: ignore[union-attr]
    try:
        for event in stream(arguments.question, filters, arguments.language, choice.members, choice.synthesizer):
            if isinstance(event, MemberDone):
                print(member_end_line(event.member, models), file=sys.stderr, flush=True)
            elif isinstance(event, FinalStarted):
                line = final_started_line(event.model, models.label_of(event.provider), event.synthesis)
                print(line, file=sys.stderr, flush=True)
            elif isinstance(event, TextDelta):
                print(event.text, end="", flush=True)
                printed = True
            elif isinstance(event, EnsembleAnswer):
                answer = event
    except AllModelsFailedError:
        if printed:  # the local model's text, which no answer follows
            print("\nThe text above is discarded: no model could answer.", file=sys.stderr, flush=True)
        raise
    assert answer is not None  # stream() always ends with an EnsembleAnswer
    if answer.final is not None:
        if answer.outcome is EnsembleOutcome.ALL_ABSTAINED:
            print(answer.final.text, end="")
        _print_ensemble_sources(answer, models)
    elif printed:
        print("\nThe text above is discarded: no final answer was written.", file=sys.stderr, flush=True)
    for member in answer.members:
        _print_member(member, answer.letter_of(member.index), models)
    ending = None
    if failure := answer.synthesizer_failure:
        # With the tokens its reply spent when it came back without text, as a summary's synthesizer's line.
        line = answer_attempt_line(failure, models, separators=False).removesuffix(".")
        ending = f"{line}; no final answer was written."
    if vault:
        _save_to_vault(lambda: container.vault.save_answer(answer, filters, arguments.language), "an answer", ending)
    if ending:
        sys.exit(ending)


def _print_ensemble_sources(answer: EnsembleAnswer, models: ModelChoices) -> None:
    """The final answer's sources, then its closing line, which names who wrote it."""
    final = answer.final
    assert final is not None
    print("\n\nSources:")
    for citation in final.citations:
        print(f"  [{citation.number}] {citation.reference}")
    if final.invented_citations:
        print(f"  The model cited sources that don't exist: {list(final.invented_citations)}")
    if answer.outcome is EnsembleOutcome.ALL_ABSTAINED:
        print("  No member of the panel found an answer in the sources.")
    elif final.insufficient_evidence:
        print("  The model found no answer in the sources.")
    stats = final.generation.stats if final.generation else None
    if answer.outcome is EnsembleOutcome.SYNTHESIZED and stats and stats.finish_reason == "length":
        # As the Chat tab's status warns (FR-014).
        print("  The final answer stopped at its token limit: raise max_tokens in config/generation.yaml.")
    if answer.outcome is EnsembleOutcome.SYNTHESIZED:
        answers = f"{len(answer.order)} answer{'s' if len(answer.order) != 1 else ''}"
        print(f"Synthesized by {answer.synthesizer} ({models.label_of(answer.synthesizer_provider)}) from {answers}")
    elif answer.outcome is EnsembleOutcome.LOCAL_ALONE:
        print(f"Answered by {final.model} ({models.label_of(final.provider)}), alone, after every member failed")
    timing = f"{answer.total_seconds:.1f}s in total"
    if stats:
        speed = f"{stats.prompt_tokens} + {stats.completion_tokens} tokens at {stats.tokens_per_second:.0f} tokens/s"
        timing = f"{timing}, {speed}"
    print(timing)


def _print_member(member: MemberAnswer, letter: str | None, models: ModelChoices) -> None:
    """A member's answer, whole, under its model and its letter in the synthesis, or why it failed."""
    label = models.label_of(member.provider)
    if member.answer is None or member.failure is not None:
        failure = member.failure
        reason = failure.reason.describe(failure.detail) if failure else "it gave no answer"
        if failure is not None and failure.prompt_tokens is not None:
            # Its reply came back without text: the tokens it spent, as an answer's line gives them.
            reason += f", {failure.prompt_tokens} + {failure.completion_tokens or 0} tokens"
        print(f"\n--- {member.model} ({label}): failed after {member.seconds:.1f} s: {reason} ---")
        return
    answer = member.answer
    print(f"\n--- {member.model} ({label}){f', answer {letter}' if letter else ''} ---")
    print(answer.text)
    print("\nSources:")
    for citation in answer.citations:
        print(f"  [{citation.number}] {citation.reference}")
    if answer.invented_citations:
        print(f"  The model cited sources that don't exist: {list(answer.invented_citations)}")
    if answer.insufficient_evidence:
        print("  The model found no answer in the sources.")
    stats = answer.generation.stats if answer.generation else None
    if stats and stats.finish_reason == "length":
        print("  It stopped at its token limit.")
    print(f"{member.seconds:.1f}s, {stats.prompt_tokens} + {stats.completion_tokens} tokens" if stats else "")


def _print_sources(answer: Answer, models: ModelChoices) -> None:
    print("\n\nSources:")
    for citation in answer.citations:
        print(f"  [{citation.number}] {citation.reference}")
    if answer.invented_citations:
        print(f"  The model cited sources that don't exist: {list(answer.invented_citations)}")
    if answer.insufficient_evidence:
        print("  The model found no answer in the sources.")
    if answer.generation is not None and (models.is_cloud_provider(answer.provider) or answer.attempts):
        print(f"Answered by {answer.model} ({models.label_of(answer.provider)})")
    stats = answer.generation.stats if answer.generation else None
    timing = f"{answer.total_seconds:.1f}s in total"
    if stats:
        speed = f"{stats.prompt_tokens} + {stats.completion_tokens} tokens at {stats.tokens_per_second:.0f} tokens/s"
        timing = f"{timing}, {speed}"
    print(timing)


def _summarize(container: Container, arguments: argparse.Namespace) -> None:
    summaries = container.summaries
    models = container.models
    vault = _vault_asked(container, arguments)
    choice = _choice(container, arguments)
    if isinstance(choice, EnsembleChoice):
        _summarize_ensemble(container, arguments, choice, vault)
        return
    # Before anything is sent, what goes where (FR-008). A refused name stops here, as an error.
    fallbacks = choice.fallbacks
    if notice := model_notice(models.describe(choice.model, fallbacks), "chapter"):
        print(notice, file=sys.stderr, flush=True)
    request = (arguments.book, arguments.chapter, arguments.type, arguments.language)
    options: dict[str, Any] = {
        "on_progress": lambda message: print(message, file=sys.stderr),
        "model": choice.model,
        "fallbacks": fallbacks,
    }
    if arguments.save:  # a change to the library: the service holds it while the summary is made
        summary, saved = container.saved_summaries.summarize_and_save(*request, **options)  # type: ignore[union-attr]
    else:
        summary, saved = summaries.summarize(*request, **options), None
    print(summary.text)
    for attempt in summary.attempts:
        print(summary_attempt_line(attempt, models, separators=False), file=sys.stderr)
    print(_summary_line(summary, models), file=sys.stderr)
    if saved:
        print(f"Saved to {saved}", file=sys.stderr)
    if vault:  # after --save, which holds the library while the summary is made
        _save_to_vault(lambda: container.vault.save_summary(summary), "a summary")


def _summarize_ensemble(
    container: Container, arguments: argparse.Namespace, choice: EnsembleChoice, vault: bool = False
) -> None:
    """Summarize with the ensemble: the progress, each line prefixed with its model, and the report on
    standard error; the final summary, then each member's, on standard output (specs/013-llm-ensemble,
    contracts/interface.md)."""
    models, panels = container.models, container.panels
    # Before anything is sent, what goes where (FR-009). choose() refused a panel that breaks a rule.
    print(panels.notice(panels.describe(choice.members, choice.synthesizer), "chapter"), file=sys.stderr, flush=True)
    request = (arguments.book, arguments.chapter, arguments.type, arguments.language)
    options: dict[str, Any] = {
        "on_progress": lambda message: print(message, file=sys.stderr),
        "members": choice.members,
        "synthesizer": choice.synthesizer,
    }
    if arguments.save:  # a change to the library: the service holds it while the summary is made
        summary, saved = container.saved_summaries.summarize_ensemble_and_save(*request, **options)  # type: ignore[union-attr]
    else:
        summary, saved = container.ensemble_summaries.summarize(*request, **options), None  # type: ignore[union-attr]
    final = summary.final
    if final is not None:
        print(final.text)
    for member in summary.members:
        label = models.label_of(member.provider)
        if member.summary is None:
            reason = member.failure.reason.describe(member.failure.detail) if member.failure else "it gave no summary"
            print(f"\n--- {member.model} ({label}): failed: {reason} ---")
            continue
        letter = summary.letter_of(member.index)
        print(f"\n--- {member.model} ({label}){f', summary {letter}' if letter else ''} ---")
        print(member.summary.text)
        # Its steps, its time and, for a cloud model, its tokens, as a single model's report gives them (FR-021).
        print(_summary_line(member.summary, models))
    if final is not None:
        print(_ensemble_summary_line(summary, models), file=sys.stderr)
    for member in summary.members:
        if member.failure is not None:
            print(summary_attempt_line(member.failure, models, separators=False), file=sys.stderr)
    if failure := summary.synthesizer_failure:
        line = summary_attempt_line(failure, models, separators=False).removesuffix(".")
        # Whether the chapter's text went with what the synthesizer was sent (FR-009, FR-021).
        message = " ".join(part for part in (f"{line}; no final summary was written.", sent_to(summary)) if part)
        message = f"{message} Nothing was saved." if arguments.save else message
        if vault:
            _save_to_vault(lambda: container.vault.save_summary(summary), "a summary", message)
        sys.exit(message)
    if saved:
        print(f"Saved to {saved}", file=sys.stderr)
    if vault:
        _save_to_vault(lambda: container.vault.save_summary(summary), "a summary")


def _ensemble_summary_line(summary: EnsembleSummary, models: ModelChoices) -> str:
    """The report line of an ensemble's summary: the synthesis's, or the local model's as today."""
    final = summary.final
    assert final is not None
    if summary.outcome is not EnsembleOutcome.SYNTHESIZED:
        return _summary_line(final, models)
    chapter = "with" if summary.read_chapter else "without"
    count = len(summary.order)
    line = (
        f"\nsynthesis: {final.steps} steps, {len(final.citations)} cited, "
        f"{final.statements_without_source} statements without a source, "
        f"{summary.total_seconds:.1f}s, {final.model} ({models.label_of(final.provider)}), from {count} "
        f"summar{'y' if count == 1 else 'ies'} {chapter} the chapter's text"
    )
    if models.is_cloud_provider(final.provider):
        line += f", {final.prompt_tokens} tokens read and {final.completion_tokens} generated"
    return line


def _summary_line(summary: ChapterSummary, models: ModelChoices) -> str:
    """A summary's report line: how it was made, and, for a cloud model or after a failure, by whom."""
    last = (
        f"\n{summary.strategy}: {summary.chunks_covered}/{summary.chunks_total} chunks in {summary.steps} steps, "
        f"{len(summary.citations)} cited, {summary.statements_without_source} statements without a source, "
        f"{summary.total_seconds:.1f}s"
    )
    cloud = models.is_cloud_provider(summary.provider)
    if cloud or summary.attempts:
        last += f", {summary.model} ({models.label_of(summary.provider)})"
    if cloud:
        last += f", {summary.prompt_tokens} tokens read and {summary.completion_tokens} generated"
    return last


def _validate_benchmark(container: Container, _: argparse.Namespace) -> None:
    from app.evaluation.benchmark import BenchmarkRunner  # loads the evaluation stack

    problems = BenchmarkRunner(container.settings, container.environment).validate()
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems")
    if problems:
        sys.exit(1)


def _benchmark(container: Container, arguments: argparse.Namespace) -> None:
    from app.evaluation.benchmark import BenchmarkRunner, load_experiment  # loads the evaluation stack

    runner = BenchmarkRunner(container.settings, container.environment)
    print(f"Results: {runner.run(load_experiment(arguments.experiment), arguments.limit, arguments.commit)}")


def _benchmark_report(_: Container, arguments: argparse.Namespace) -> None:
    from app.evaluation.report import render  # needs nothing the other commands load

    path = arguments.results / "results.json"
    if not path.is_file():
        sys.exit(f"error: {arguments.results} holds no results.json")
    print(render(json.loads(path.read_text(encoding="utf-8")), arguments.baseline), end="")


def _search(container: Container, arguments: argparse.Namespace) -> None:
    filters = RetrievalFilters(
        book_ids=tuple(arguments.book),
        chapter_numbers=tuple(arguments.chapter),
        section_titles=tuple(arguments.section),
        languages=tuple(arguments.language),
    )
    result = container.retrieval.search(arguments.question, filters)
    print(f"{len(result.candidates)} candidates in {result.retrieval_seconds:.2f}s, ", end="")
    print(f"reranked in {result.rerank_seconds:.2f}s")
    for passage in result.passages:
        chunk = passage.chunk
        place = ", ".join(part for part in (chunk.chapter_title, chunk.section_title) if part)
        scores = {"dense": passage.dense_score, "bm25": passage.bm25_score, "rerank": passage.rerank_score}
        shown = " ".join(f"{name}={value:.3f}" for name, value in scores.items() if value is not None)
        print(f"\n{chunk.chunk_id} ({place}) {shown}")
        print(f"  {chunk.text[:200]!r}")


if __name__ == "__main__":
    main()

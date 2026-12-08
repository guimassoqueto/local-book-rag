"""Saving a chapter summary in the library: a change to it, under its lock and in its journal.

A saved summary is library data: removing, replacing or resetting a book deletes it, and
`reindex-all --regenerate-summaries` writes it again. So `summarize --save` holds the library lock
from before the model starts until both files are in, as regeneration does for all of them, and
every save opens a journal entry that recovery finishes or undoes (.specify/bugs/summaries-journal).
"""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from app.generation.ensemble_summaries import EnsembleSummarizer, EnsembleSummary
from app.generation.summarization import ChapterSummarizer, ChapterSummary
from app.services.recovery_service import SAVE_SUMMARY, LibraryGuard
from app.storage.catalog import BookCatalog
from app.storage.repositories import SummaryDocuments
from app.utils.logging import get_logger, operation

logger = get_logger("services.summaries")


class JournaledSummaries:
    """Where the summarizer saves: each save in a journal entry of its own, from before its first
    file is written to after its last is moved in. An error leaves the entry for recovery, which
    finishes or undoes the save (SummaryDocuments.repair)."""

    def __init__(self, catalog: BookCatalog, documents: SummaryDocuments) -> None:
        self._catalog = catalog
        self._documents = documents

    def save(self, book_id: str, name: str, text: str, metadata: dict[str, Any]) -> Path:
        operation_id = self._catalog.begin_operation(SAVE_SUMMARY, book_id, name=name)
        path = self._documents.save(book_id, name, text, metadata)
        self._catalog.end_operation(operation_id)
        return path


class SummaryService:
    """Makes a summary and saves it, holding the library while it does.

    No book can be removed, replaced or reset while a summary of it that will be saved is being
    made, so the summary saved is always of the book in the library. A library busy with another
    change refuses before any model is called.
    """

    def __init__(
        self, guard: LibraryGuard, summarizer: ChapterSummarizer, ensemble: EnsembleSummarizer | None = None
    ) -> None:
        self._guard = guard
        self._summarizer = summarizer
        self._ensemble = ensemble

    def summarize_and_save(
        self,
        book_id: str,
        chapter_number: int,
        summary_type: str,
        language: str | None = None,
        on_progress: Callable[[str], None] | None = None,
        model: str | None = None,
        fallbacks: Sequence[str] = (),
    ) -> tuple[ChapterSummary, str]:
        """Summarize a chapter, as ChapterSummarizer.summarize does, and save the summary.

        Returns:
            The summary, and where it was saved.

        Raises:
            LibraryBusyError: another operation is changing the library. No model was called.
        """
        with self._guard.exclusive(), operation(logger, SAVE_SUMMARY, book_id=book_id):
            summary = self._summarizer.summarize(
                book_id,
                chapter_number,
                summary_type,
                language,
                on_progress=on_progress,
                model=model,
                fallbacks=fallbacks,
            )
            return summary, self._summarizer.save(summary)

    def summarize_ensemble_and_save(
        self,
        book_id: str,
        chapter_number: int,
        summary_type: str,
        language: str | None = None,
        on_progress: Callable[[str], None] | None = None,
        members: Sequence[str] | None = None,
        synthesizer: str | None = None,
    ) -> tuple[EnsembleSummary, str | None]:
        """Summarize a chapter with the ensemble, as EnsembleSummarizer.summarize does, and save the
        final summary.

        Returns:
            The ensemble's summary, and where its final summary was saved: None when the synthesizer
            wrote none, and nothing was saved.

        Raises:
            LibraryBusyError: another operation is changing the library. No model was called.
        """
        assert self._ensemble is not None, "the ensemble's summaries come with an ensemble summarizer"
        with self._guard.exclusive(), operation(logger, SAVE_SUMMARY, book_id=book_id):
            summary = self._ensemble.summarize(
                book_id,
                chapter_number,
                summary_type,
                language,
                on_progress=on_progress,
                members=members,
                synthesizer=synthesizer,
            )
            return summary, (self._ensemble.save(summary) if summary.final is not None else None)

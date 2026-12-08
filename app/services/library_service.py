"""Rebuilding the whole library from its original documents."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.errors import BookRagError, MissingOriginalError, NothingToReindexError
from app.generation.summarization import ChapterSummarizer
from app.ingestion.base import DocumentFormat
from app.services.book_service import indexed_update
from app.services.index_service import IndexService
from app.services.ingestion_service import INGEST_STEPS, IngestionService
from app.services.library_data import LibraryData
from app.services.recovery_service import REINDEX_ALL, LibraryGuard
from app.storage.catalog import Book, BookStatus, BookUpdate, IndexRecord
from app.storage.chroma import ChunkStore
from app.storage.repositories import OriginalRecord
from app.utils.logging import get_logger, log_event, operation
from app.utils.progress import Progress, Stage, StageSpec

logger = get_logger("services.library")

# What the Library tab and the commands show of a reindex (specs/004-library-progress).
REINDEXING = "Reindexing the library"
MEANWHILE = "Questions keep working on the current index meanwhile."
_ADOPT = StageSpec("adopt", "Bringing back kept originals", unit="originals")
_BOOKS = StageSpec("books", "Indexing the books", unit="books", steps=INGEST_STEPS)
_SWITCH = StageSpec("switch", "Switching to the new index")
_SUMMARIES = StageSpec("summaries", "Writing the summaries again", unit="summaries")

_NO_REVISION = 0
# Books with no working revision to protect: they must not stand in the way of the rest.
_NOTHING_TO_LOSE = (BookStatus.FAILED, BookStatus.PENDING)


@dataclass(frozen=True)
class ReindexReport:
    """What a rebuild did.

    Attributes:
        index_version: the index now active.
        collection: the collection that holds it.
        embedding_model: the model that built it.
        books: how many books it holds.
        chunks: how many chunks they came to.
        adopted: books brought back from preserved originals.
        failed: books with no working revision that still can't be indexed.
        summaries_regenerated: saved summaries written again.
        summaries_failed: saved summaries that couldn't be, and why. The index is live anyway.
        summaries_kept: saved summaries that a cloud model wrote, or the ensemble synthesized, left
            as they were, each as "book_001, chapter_04_standard (<model>, <provider label>)", or
            "(synthesized by <model>, <provider label>, from <members>)" (specs/013). Their
            references may name sections that the rebuild changed (FR-023).
        summaries_synthesized: whether any summary kept was an ensemble's synthesis, which the
            notice then names beside the cloud models (specs/013-llm-ensemble).
    """

    index_version: int
    collection: str
    embedding_model: str
    books: int
    chunks: int
    adopted: tuple[str, ...]
    failed: tuple[str, ...]
    summaries_regenerated: int
    summaries_failed: tuple[str, ...]
    summaries_kept: tuple[str, ...] = ()
    summaries_synthesized: bool = False


class LibraryService:
    def __init__(
        self,
        data: LibraryData,
        guard: LibraryGuard,
        ingestion: IngestionService,
        indexes: IndexService,
        summarizer: ChapterSummarizer,
    ) -> None:
        self._data = data
        self._catalog = data.catalog
        self._guard = guard
        self._ingestion = ingestion
        self._indexes = indexes
        self._summarizer = summarizer

    def reindex_all(self, regenerate_summaries: bool = False, progress: Progress | None = None) -> ReindexReport:
        """Rebuild the whole index from the original documents, with the current configuration.

        This is what changes the embedding model, its dimensions, the chunking or the metadata
        schema. The new index fills up in a staging collection while the old one keeps serving
        searches, and every book moves to it in one transaction. A failure leaves the library
        exactly as it was.

        Originals that a reset kept, and the catalog no longer knows about, come back here.

        Args:
            regenerate_summaries: write the saved summaries again, from the new chunks.
            progress: told of each book and its stages, the switch and the summaries, once the
                checks that can refuse the reindex have passed.

        Raises:
            MissingOriginalError: an original is gone. Nothing has changed.
            NothingToReindexError: the library has no documents.
            LibraryBusyError: another operation is running.
            BookRagError: a book failed. Nothing has changed.
        """
        progress = progress or Progress()
        with self._guard.exclusive(), operation(logger, REINDEX_ALL):
            adopted = self._adopt_preserved_originals()
            books = self._catalog.list_books()
            if not books:
                raise NothingToReindexError("The library has no documents to rebuild from.")
            _require_originals(books)

            stages = (
                *((_ADOPT,) if adopted else ()),
                _BOOKS,
                _SWITCH,
                *((_SUMMARIES,) if regenerate_summaries else ()),
            )
            with progress.operation(REINDEXING, stages, meanwhile=MEANWHILE):
                return self._rebuild(books, adopted, regenerate_summaries, progress)

    def _rebuild(
        self, books: list[Book], adopted: list[str], regenerate_summaries: bool, progress: Progress
    ) -> ReindexReport:
        """Everything reindex_all does once its checks have passed, reporting it as it goes."""
        if adopted:
            with progress.stage("adopt") as stage:  # done already, before the checks: report it at once
                stage.count(len(adopted))
                stage.advance(len(adopted))
        staging = self._indexes.create_staging()
        store = self._indexes.store(staging)
        revisions = {book.book_id: book.revision + 1 for book in books}
        statuses = {book.book_id: book.status.value for book in books}
        previous = self._catalog.active_index()
        journal = self._catalog.begin_operation(
            REINDEX_ALL,
            collection=staging.collection,
            revisions=revisions,
            statuses=statuses,
            previous_collection=previous.collection if previous else None,
            previous_revisions={book.book_id: book.revision for book in books},
        )
        changes: list[BookUpdate] = []
        failed: list[str] = []
        try:
            with progress.stage("books") as stage:
                stage.count(len(books))
                for book in books:
                    stage.item(book.book_id, book.title)
                    change = self._rebuild_book(book, revisions[book.book_id], staging, store, progress)
                    if change is None:
                        failed.append(book.book_id)
                    else:
                        changes.append(change)
                    stage.advance()
        except Exception:
            self._abandon(staging, revisions, statuses)
            self._catalog.end_operation(journal)
            raise

        with progress.stage("switch"):
            self._catalog.finish_rebuild(staging.version, changes)
            for book in books:
                self._data.record_source(book)
            self._drop_previous(previous, books, changes)
            self._catalog.end_operation(journal)

        regenerated, summaries_failed, summaries_kept, synthesized = (
            self._regenerate_summaries(progress) if regenerate_summaries else (0, [], [], False)
        )
        result = ReindexReport(
            index_version=staging.version,
            collection=staging.collection,
            embedding_model=staging.embedding_model,
            books=len(changes),
            chunks=sum(change.fields["chunk_count"] for change in changes),
            adopted=tuple(adopted),
            failed=tuple(failed),
            summaries_regenerated=regenerated,
            summaries_failed=tuple(summaries_failed),
            summaries_kept=tuple(summaries_kept),
            summaries_synthesized=synthesized,
        )
        log_event(logger, "library rebuilt", books=result.books, chunks=result.chunks)
        return result

    def recover(self) -> list[str]:
        """Clean up after an interrupted process. Call this when the application starts."""
        return self._guard.recover()

    def _adopt_preserved_originals(self) -> list[str]:
        """Bring back the originals that a reset kept while it cleared the catalog."""
        known = {book.book_id for book in self._catalog.list_books()}
        checksums = {book.checksum for book in self._catalog.list_books()}
        adopted = []
        for record in self._data.originals.discover():
            if record.book_id not in known and record.checksum not in checksums:
                self._catalog.add(_book_from(record))
                checksums.add(record.checksum)
                adopted.append(record.book_id)
        return adopted

    def _rebuild_book(
        self, book: Book, revision: int, staging: IndexRecord, store: ChunkStore, progress: Progress
    ) -> BookUpdate | None:
        """Index one book into the staging index.

        Returns:
            What to record for it, or None for a book with no working revision that still
            fails: a book that never worked must not stand in the way of the rest of the library.
        """
        self._catalog.update(book.book_id, status=BookStatus.REINDEXING)
        try:
            processed = self._ingestion.ingest(
                Path(book.original_path),
                DocumentFormat(book.format),
                book.book_id,
                revision,
                Path(book.original_filename).stem,
                staging,
                store,
                progress,
            )
        except Exception as exc:
            if book.status not in _NOTHING_TO_LOSE:
                raise
            store.delete_revision(book.book_id, revision)
            self._data.processed.delete_revision(book.book_id, revision)
            self._catalog.update(book.book_id, status=BookStatus.FAILED, status_detail=str(exc))
            return None
        return indexed_update(book, revision, processed, staging)

    def _abandon(self, staging: IndexRecord, revisions: dict[str, int], statuses: dict[str, str]) -> None:
        self._data.server.delete_collection(staging.collection)
        for book_id, revision in revisions.items():
            self._data.processed.delete_revision(book_id, revision)
        for book_id, status in statuses.items():
            self._catalog.update(book_id, status=BookStatus(status))

    def _drop_previous(self, previous: IndexRecord | None, books: list[Book], changes: list[BookUpdate]) -> None:
        if previous is not None:
            self._data.server.delete_collection(previous.collection)
        rebuilt = {change.book_id for change in changes}
        for book in books:
            if book.book_id in rebuilt and book.revision != _NO_REVISION:
                self._data.processed.delete_revision(book.book_id, book.revision)

    def _regenerate_summaries(self, progress: Progress) -> tuple[int, list[str], list[str], bool]:
        """Write saved summaries again with the local model, in the language they were saved in.

        The rebuild is live by now, so a summary that fails is reported, not raised, as is one whose
        record can't be read, and a summary whose chapter no longer exists is left alone. So is one
        that a cloud model wrote, whether or not its provider is configured now: no cloud model is
        called (FR-023). So is an ensemble's synthesis, whichever model the synthesizer was
        (specs/013-llm-ensemble, FR-029).

        This runs after the rebuild's journal entry has closed, still under the library lock. Each
        save is journaled on its own (summary_service.JournaledSummaries), so one cut short is
        finished or undone, and every summary stays whole, the old or the new. Nothing else is left
        to finish: recovery doesn't call a model, and the next --regenerate-summaries writes them again
        (.specify/bugs/summaries-journal).

        Returns:
            How many were written, a description of each that failed, and of each kept, and whether
            any kept was an ensemble's synthesis.
        """
        written = 0
        failed: list[str] = []
        kept: list[str] = []
        synthesized = False
        with progress.stage("summaries") as stage:
            remaining = []
            for book_id, path in self._data.summaries.saved():
                try:
                    metadata = self._data.summaries.metadata(path)
                except (OSError, ValueError) as exc:  # a record lost or cut short before saves were journaled
                    failed.append(f"{book_id}, {path.stem}: its record can't be read ({exc})")
                    continue
                if self._summarizer.kept(metadata):
                    kept.append(f"{book_id}, {path.stem} ({self._kept_origin(metadata)})")
                    synthesized = synthesized or _synthesized(metadata)
                    continue
                number, summary_type = _parse_summary_name(path)
                if number in {chapter for chapter, _ in self._catalog.chapters(book_id)}:
                    remaining.append((book_id, path, number, summary_type, metadata.get("language")))
            stage.count(len(remaining))
            for book_id, path, number, summary_type, language in remaining:
                stage.item(book_id, f"{book_id}, chapter {number}")
                try:
                    summary = self._summarizer.summarize(
                        book_id, number, summary_type, language, on_progress=_noting(stage, book_id, number)
                    )
                    self._summarizer.save(summary)
                    written += 1
                except BookRagError as exc:
                    failed.append(f"{book_id}, {path.stem}: {exc}")
                stage.advance()
        return written, failed, kept, synthesized

    def _kept_origin(self, metadata: dict[str, Any]) -> str:
        """Who wrote a kept summary: its model and provider, or an ensemble's synthesizer, then the
        members whose summaries it drew on (specs/013-llm-ensemble, contracts/records.md)."""
        label = self._summarizer.label_of(metadata.get("provider") or "")
        ensemble = metadata.get("ensemble") or {}
        if not _synthesized(metadata):
            return f"{metadata.get('model')}, {label}"
        synthesizer = (ensemble.get("synthesizer") or {}).get("model") or metadata.get("model")
        members = [member.get("model") for member in ensemble.get("members", []) if member.get("outcome") != "failed"]
        drawn = members[0] if len(members) == 1 else f"{', '.join(members[:-1])} and {members[-1]}"
        return f"synthesized by {synthesizer}, {label}, from {drawn}"


def _synthesized(metadata: dict[str, Any]) -> bool:
    """Whether a saved summary is an ensemble's synthesis (specs/013-llm-ensemble, contracts/records.md)."""
    return (metadata.get("ensemble") or {}).get("outcome") == "synthesized"


def _require_originals(books: list[Book]) -> None:
    missing = [book.book_id for book in books if not Path(book.original_path).exists()]
    if missing:
        raise MissingOriginalError(f"The original documents of {', '.join(missing)} are gone. Nothing was changed.")


def _book_from(record: OriginalRecord) -> Book:
    return Book(
        book_id=record.book_id,
        title=Path(record.original_filename).stem,
        author=None,
        original_filename=record.original_filename,
        original_path=record.original_path,
        checksum=record.checksum,
        format=record.format,
        language=None,
        chapter_count=0,
        chunk_count=0,
        embedding_model=None,
        index_version=None,
        status=BookStatus.PENDING,
        status_detail=None,
        revision=_NO_REVISION,
        created_at=record.created_at,
        indexed_at=None,
    )


def _parse_summary_name(path: Path) -> tuple[int, str]:
    """Read back the chapter and type from a name like chapter_04_standard."""
    _, number, summary_type = path.stem.split("_", 2)
    return int(number), summary_type


def _noting(stage: Stage, book_id: str, number: int) -> Callable[[str], None]:
    """Show what a summary is doing beside the count of summaries."""
    return lambda message: stage.note(f"{book_id}, chapter {number}: {message}")

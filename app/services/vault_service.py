"""Saving answers and summaries to the owner's Obsidian vault (specs/016-obsidian-vault).

The vault holds the owner's notes, not the library's data: nothing in the library reads it, and the
app writes into it only when the owner saves. Each book has a folder, found by the checksum in its
book note wherever the owner moved it, holding a note for the book and a folder and note for each
chapter. A summary goes into its chapter's folder, replacing the one of its type; an answer becomes
a new note, filed by what it cites. Nothing is deleted, and the one note ever overwritten is a
summary note, by a newer summary of the same chapter and type (Principle II).
"""

import json
import threading
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any
from zoneinfo import ZoneInfo

from app.errors import BookNotFoundError, NothingToSaveError, VaultError
from app.generation.citations import Citation
from app.generation.downloads import FILE_NAME_LIMIT
from app.generation.ensemble import EnsembleOutcome
from app.generation.ensemble_answers import EnsembleAnswer, EnsembleAnswering
from app.generation.ensemble_summaries import EnsembleSummarizer, EnsembleSummary
from app.generation.question_answering import Answer, QuestionAnsweringService
from app.generation.summarization import ChapterSummarizer, ChapterSummary
from app.retrieval.base import RetrievalFilters
from app.storage.catalog import Book, BookCatalog
from app.storage.vault import MARKER, VaultFolder, VaultNote
from app.utils.logging import get_logger, log_event

logger = get_logger(__name__)

NOT_SET = "The vault isn't set: set OBSIDIAN_VAULT in .env and run make up."
NO_ANSWER = "There is no answer to save: no model wrote one."
NO_SUMMARY = "There is no summary to save: no model wrote one."

# The folder of answers that cite several books, at the vault's top, and of a book's answers that
# cite several of its chapters, in its folder.
QUESTIONS = "Questions"

# What a file system or an Obsidian link refuses in a name (research.md R7). Obsidian's help: "A
# string which contains the following characters may not work as a link: # | ^ : %% [[ ]]". The
# rest is what Windows, macOS and Linux refuse, so a vault synced to another system still opens.
_REFUSED = frozenset('/\\:*?"<>|#^[]%')
_LINE_BREAKS = frozenset("\u0085  ﻿")
_DEVICES = frozenset(
    ["CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))]
)

# A name leaves room for a collision's suffix and the extension, ` (99).md`: the limit then holds for
# the whole name. Most file systems take 255 bytes for a name, which 100 characters of some scripts
# pass, so a name is cut at a number of bytes too.
_SUFFIX_ROOM = len(" (99).md")
NAME_ROOM = FILE_NAME_LIMIT - _SUFFIX_ROOM
_NAME_BYTES = 240
# A name is cut at a word when one ends within this many characters of the limit.
_CUT_WINDOW = 20
_QUESTION_WORDS = 8
# A name is tried with suffixes up to this one before the save gives up.
_MOST_SUFFIXES = 999


def note_name(text: str, fallback: str, room: int = NAME_ROOM) -> str:
    """A name every file system and Obsidian take, made from a title or a question (research.md R7).

    It is normalized to NFC; each character a file system or a link refuses, and each control
    character, becomes a space; spaces collapse, and spaces and dots go from both ends. A Windows
    device name, such as `CON`, gets ` _`. The name is cut to `room` characters, at a word when one
    ends near the limit. It is a single path part, whatever the text: no `/`, no `\\`, never `..`.

    Args:
        text: what the name says.
        fallback: the name when nothing is left of the text.
        room: the most characters it may have.
    """
    text = unicodedata.normalize("NFC", text)
    text = "".join(" " if _refused(character) else character for character in text)
    text = " ".join(text.split()).strip(" .") or fallback
    stem = text.split(".")[0].rstrip(" ")
    if stem.upper() in _DEVICES:
        text = f"{stem} _{text[len(stem) :]}"
    return _cut(text, room)


def _refused(character: str) -> bool:
    return character in _REFUSED or character in _LINE_BREAKS or unicodedata.category(character) == "Cc"


def _cut(text: str, room: int, size: int = _NAME_BYTES) -> str:
    """The text cut to `room` characters and `size` bytes, at a word when one ends within the last
    _CUT_WINDOW characters."""
    if len(text) <= room and len(text.encode("utf-8")) <= size:
        return text
    cut = text[: max(room, 1)]
    while len(cut.encode("utf-8")) > size:
        cut = cut[:-1]
    if text[len(cut) : len(cut) + 1] != " ":
        space = cut.rfind(" ", max(len(cut) - _CUT_WINDOW, 1))
        if space > 0:
            cut = cut[:space]
    return cut.rstrip(" .") or cut


def book_name(title: str) -> str:
    """The name of a book's folder and of its book note."""
    return note_name(title, "Untitled")


def chapter_name(number: int, title: str | None, width: int) -> str:
    """The name of a chapter's folder and of its chapter note: its number, padded so that the folders
    sort in order, and its title."""
    padded = f"{number:0{width}d}"
    return note_name(f"{padded} {title or ''}", padded)


def chapter_width(numbers: Iterable[int]) -> int:
    """The digits of a book's chapter numbers, at least two."""
    return max(2, len(str(max(numbers, default=0))))


def summary_name(chapter_folder: str, summary_type: str) -> str:
    """The name of a summary note: its chapter's folder, and its type."""
    tail = f" - {note_name(summary_type, 'chapter')} summary"
    return note_name(chapter_folder, "Chapter", NAME_ROOM - len(tail)) + tail


def answer_name(saved: datetime, question: str) -> str:
    """The name of an answer note: when it was saved, to the minute, and the question's first words."""
    stamp = saved.strftime("%Y-%m-%d %H%M")
    words = " ".join(question.split()[:_QUESTION_WORDS])
    return f"{stamp} {note_name(words, 'Question', NAME_ROOM - len(stamp) - 1)}"


def suffixed(name: str, count: int) -> str:
    """The name a collision gives: ` (2)`, ` (3)` and on; the name itself first."""
    return name if count == 1 else f"{name} ({count})"


def chapter_label(number: int, title: str | None) -> str:
    """How a link to a chapter reads: `2. The dual revolution`."""
    return f"{number}. {title}" if title else str(number)


def link(path: PurePosixPath, label: str) -> str:
    """An Obsidian link to a note, as a path from the vault's root, which still resolves when two
    notes share a name, such as two books' chapter notes (research.md R5)."""
    label = " ".join(label.replace("[", " ").replace("]", " ").replace("|", " ").split())
    target = path.with_suffix("").as_posix()
    return f"[[{target}|{label}]]" if label else f"[[{target}]]"


def frontmatter(properties: dict[str, Any]) -> str:
    """Obsidian's properties: text quoted, links included, numbers and checkboxes plain, date-times as
    `2020-08-21T10:30:00`, and lists one item a line (research.md R5). A property whose value is None
    is left out."""
    lines = ["---"]
    for key, value in properties.items():
        if value is None:
            continue
        if isinstance(value, list):
            lines.append(f"{key}:" if value else f"{key}: []")
            lines += [f"  - {_scalar(item)}" for item in value]
        else:
            lines.append(f"{key}: {_scalar(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%S")
    # A JSON string is a YAML double-quoted one. YAML takes no control character in it, and reads a
    # line separator as a line break, so those become spaces first.
    text = "".join(
        " " if character in _LINE_BREAKS or unicodedata.category(character) == "Cc" else character
        for character in str(value)
    )
    return json.dumps(text, ensure_ascii=False)


@dataclass(frozen=True)
class Place:
    """Where an answer is filed (data-model.md, Filing an answer).

    Attributes:
        book_id: the book whose folder holds it; None for the Questions folder at the vault's top.
        chapter_number: the chapter whose folder holds it; None for the book's Questions folder.
    """

    book_id: str | None = None
    chapter_number: int | None = None


def file_answer(filters: RetrievalFilters, citations: Sequence[Citation]) -> Place:
    """Where an answer goes, the first rule that applies deciding (FR-014):

    1. The request named one book and one of its chapters: that chapter's folder.
    2. All its citations point to one chapter: that chapter's folder.
    3. All its citations point to one book: that book's Questions folder.
    4. Its citations point to several books: the vault's Questions folder.
    5. It cites nothing: its book's Questions folder when the request named one book, otherwise the
       vault's.

    Args:
        filters: what the request was asked with, kept since then: the dropdowns may have changed.
        citations: the answer's resolved citations, the invented ones left out.
    """
    if len(filters.book_ids) == 1 and len(filters.chapter_numbers) == 1:
        return Place(filters.book_ids[0], filters.chapter_numbers[0])
    if citations:
        chapters = {(citation.book_id, citation.chapter_number) for citation in citations}
        if len(chapters) == 1:
            [(book_id, chapter_number)] = chapters
            return Place(book_id, chapter_number)
        books = {book_id for book_id, _ in chapters}
        return Place(books.pop()) if len(books) == 1 else Place()
    return Place(filters.book_ids[0]) if len(filters.book_ids) == 1 else Place()


@dataclass(frozen=True)
class SavedNote:
    """A save's result.

    Attributes:
        path: the note's path in the vault, with `/` separators.
        replaced: whether it took an earlier summary's place.
        message: what the tab and the command show.
    """

    path: str
    replaced: bool
    message: str


@dataclass(frozen=True)
class _Chapter:
    number: int
    title: str
    folder: PurePosixPath
    note: PurePosixPath


@dataclass(frozen=True)
class _Shelf:
    """A book's place in the vault: its folder, its book note and its chapters."""

    book: Book
    folder: PurePosixPath
    note: PurePosixPath
    chapters: dict[int, _Chapter] = field(default_factory=dict)

    @property
    def questions(self) -> PurePosixPath:
        return self.folder / QUESTIONS


def _kind(note: VaultNote) -> str:
    return str(note.properties.get(MARKER))


def _number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class VaultService:
    """Saves the final answer or summary a tab shows, or a command prints, to the vault.

    Args:
        folder: the vault; None when it isn't set, and nothing is saved.
        catalog: where a book's title, author, language, checksum and chapters are read.
        summaries, ensemble_summaries, questions, ensemble_answers: the services whose files a
            download holds: a note holds exactly that text (FR-016, FR-017).
        timezone: the zone of the dates in names and properties; None for UTC (research.md R6).
        clock: the time now, in that zone; for tests.
    """

    def __init__(
        self,
        folder: VaultFolder | None,
        catalog: BookCatalog | None = None,
        summaries: ChapterSummarizer | None = None,
        ensemble_summaries: EnsembleSummarizer | None = None,
        questions: QuestionAnsweringService | None = None,
        ensemble_answers: EnsembleAnswering | None = None,
        timezone: str | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._folder = folder
        self._catalog = catalog
        self._summaries = summaries
        self._ensemble_summaries = ensemble_summaries
        self._questions = questions
        self._ensemble_answers = ensemble_answers
        self.zone = timezone or "UTC"
        zone = ZoneInfo(timezone) if timezone else UTC
        self._clock = clock or (lambda: datetime.now(zone))
        self._lock = threading.Lock()

    @classmethod
    def off(cls) -> "VaultService":
        """No vault: the tabs offer downloads, and the commands refuse `--vault`."""
        return cls(None)

    @property
    def enabled(self) -> bool:
        return self._folder is not None

    @property
    def root(self) -> str | None:
        """The vault inside the container, for `doctor`."""
        return str(self._folder.root) if self._folder is not None else None

    def require(self) -> None:
        """Check that the vault is set, before a command spends a model call on what it can't keep.

        Raises:
            VaultError: it isn't.
        """
        if self._folder is None:
            raise VaultError(NOT_SET)

    def save_summary(self, summary: ChapterSummary | EnsembleSummary) -> SavedNote:
        """Save a summary into its chapter's folder, replacing the note of its type, whatever its
        language or model, or creating one (FR-011, FR-012). The book's folder and the notes of the
        book and of every chapter are created first, where missing (FR-010).

        Raises:
            VaultError: the vault isn't set; no model wrote the summary; its book is no longer in the
                library; the vault holds two book notes of the book, or two summaries of the type in
                the chapter; or the note couldn't be written. The step that refuses writes nothing.
        """
        self.require()
        if isinstance(summary, EnsembleSummary):
            final = summary.final
            if final is None:
                raise NothingToSaveError(NO_SUMMARY)
            body = self._ensemble_summaries.summary_file(summary).text
            models, synthesizer = _ensemble_models(
                summary.outcome, summary.members, summary.order, summary.synthesizer, final
            )
        else:
            final = summary
            body = self._summaries.summary_file(summary).text
            models, synthesizer = [summary.model], None
        with self._lock, _writing():
            book = self._book(final.book_id, final.book_title)
            saved = self._now()
            notes = self._folder.scan()
            shelf = self._shelve(book, notes)
            chapter = self._chapter(shelf, final.chapter_number)
            properties = {
                MARKER: "summary",
                "book": link(shelf.note, book.title),
                "chapter": link(chapter.note, chapter_label(chapter.number, chapter.title)),
                "summary-type": final.summary_type,
                "language": final.language,
                "models": models,
                "synthesizer": synthesizer,
                "saved": saved,
                "statements": final.statements,
                "uncited": final.statements_without_source,
            }
            text = frontmatter(properties) + body
            found = _summaries(notes, chapter, final.summary_type)
            if found:
                path, replaced = found[0].path, True
                self._folder.replace(path, text)
            else:
                path, replaced = self._new_summary(chapter, final.summary_type, text)
            if replaced:
                message = f"Replaced the {final.summary_type} summary in the vault: {path}"
            else:
                message = f"Saved to the vault: {path}"
            log_event(logger, "summary saved to the vault", path=str(path), replaced=replaced)
            return SavedNote(str(path), replaced, message)

    def save_answer(
        self, answer: Answer | EnsembleAnswer, filters: RetrievalFilters, language: str | None = None
    ) -> SavedNote:
        """Save an answer as a new note, filed by the filters it was asked with and what it cites
        (FR-013, FR-014). The folders and notes of every book it involves are created first, where
        missing.

        Args:
            answer: the final answer, a single model's or an ensemble's.
            filters: what the request was asked with.
            language: the language asked for, if any.

        Raises:
            VaultError: the vault isn't set; no model wrote the answer; a book it involves is no
                longer in the library; the vault holds two book notes of one of them; or the note
                couldn't be written.
        """
        self.require()
        if isinstance(answer, EnsembleAnswer):
            final = answer.final
            file = self._ensemble_answers.answer_file(answer)
        else:
            final = answer
            file = self._questions.answer_file(answer)
        if final is None or file is None:
            raise NothingToSaveError(NO_ANSWER)
        if isinstance(answer, EnsembleAnswer):
            models, synthesizer = _ensemble_models(
                answer.outcome, answer.members, answer.order, answer.synthesizer, final
            )
        else:
            models, synthesizer = [answer.model], None
        citations = final.citations
        place = file_answer(filters, citations)
        titles = {citation.book_id: citation.book_title for citation in citations}
        linked = list(dict.fromkeys(titles)) or (list(filters.book_ids) if len(filters.book_ids) == 1 else [])
        involved = list(dict.fromkeys(linked + ([place.book_id] if place.book_id else [])))
        with self._lock, _writing():
            books = [self._book(book_id, titles.get(book_id, book_id)) for book_id in involved]
            saved = self._now()
            notes = self._folder.scan()
            # A book's new folder is at the vault's top, inside no other book's: one scan serves all.
            shelves = {book.book_id: self._shelve(book, notes) for book in books}
            chapters = []
            for book_id, number in dict.fromkeys((citation.book_id, citation.chapter_number) for citation in citations):
                chapter = shelves[book_id].chapters.get(number)
                if chapter is not None:
                    chapters.append(link(chapter.note, chapter_label(chapter.number, chapter.title)))
            if place.book_id is None:
                folder = PurePosixPath(QUESTIONS)
            else:
                shelf = shelves[place.book_id]
                chapter = shelf.chapters.get(place.chapter_number) if place.chapter_number is not None else None
                folder = chapter.folder if chapter is not None else shelf.questions
            question = " ".join(final.question.split())
            properties = {
                MARKER: "answer",
                "question": question,
                "books": [link(shelves[book_id].note, shelves[book_id].book.title) for book_id in linked],
                "chapters": chapters,
                "models": models,
                "synthesizer": synthesizer,
                "language": language,
                "saved": saved,
                "abstained": final.insufficient_evidence,
            }
            self._folder.folder(folder)
            path = self._create_free(folder, answer_name(saved, question), frontmatter(properties) + file.text)
            log_event(logger, "answer saved to the vault", path=str(path))
            return SavedNote(str(path), False, f"Saved to the vault: {path}")

    def _now(self) -> datetime:
        return self._clock().replace(microsecond=0)

    def _book(self, book_id: str, title: str) -> Book:
        try:
            return self._catalog.get(book_id)
        except BookNotFoundError:
            raise VaultError(
                f"{title} is no longer in the library, so its notes can't be filed. Ask again once it's added back."
            ) from None

    def _chapter(self, shelf: _Shelf, number: int) -> _Chapter:
        chapter = shelf.chapters.get(number)
        if chapter is None:
            raise VaultError(
                f"{shelf.book.title} is no longer in the library, so its notes can't be filed. Ask again once "
                "it's added back."
            )
        return chapter

    def _shelve(self, book: Book, notes: list[VaultNote], rescanned: bool = False) -> _Shelf:
        """Find the book's folder by its checksum, or make one at the vault's top, and create whatever
        is missing of its book note and of every chapter's folder and note (research.md R8)."""
        found = [
            note for note in notes if _kind(note) == "book" and str(note.properties.get("checksum")) == book.checksum
        ]
        if len(found) > 1:
            raise VaultError(
                f"Two book notes in the vault are the same book: {found[0].path} and {found[1].path}. "
                "Keep one, and save again."
            )
        listed = self._catalog.chapters(book.book_id)
        width = chapter_width(number for number, _ in listed)
        if found:
            folder, note = found[0].path.parent, found[0].path
        else:
            folder = self._new_book_folder(book, rescanned)
            if isinstance(folder, _Shelf):
                return folder
            note = folder / f"{folder.name}.md"
            planned = [(number, title, folder / chapter_name(number, title, width)) for number, title in listed]
            self._folder.create(note, self._book_note(book, [(n, t, f / f"{f.name}.md") for n, t, f in planned]))
            notes = [*notes, VaultNote(note, {MARKER: "book", "checksum": book.checksum})]
        owned = self._chapter_notes(folder, notes)
        chapters = {}
        for number, title in listed:
            name = chapter_name(number, title, width)
            mine = owned.get(number, [])
            if len(mine) > 1:
                raise VaultError(
                    f"Two notes of chapter {number} of {book.title} are in the vault: {mine[0].path} and "
                    f"{mine[1].path}. Keep one, and save again."
                )
            if mine:
                chapters[number] = _Chapter(number, title, mine[0].path.parent, mine[0].path)
                continue
            chapters[number] = self._new_chapter(book, folder, note, number, title, name)
        return _Shelf(book, folder, note, chapters)

    def _new_chapter(
        self, book: Book, folder: PurePosixPath, note: PurePosixPath, number: int, title: str, name: str
    ) -> _Chapter:
        """Create a chapter's note, in the folder of its name, made if missing. When the note's name is
        taken, the vault is scanned once more, in case another process just wrote this chapter's note;
        otherwise the note takes a free name, and the note there is left alone (research.md R8)."""
        chapter_folder = folder / name
        self._folder.folder(chapter_folder)
        text = self._chapter_note(book, note, number, title)
        try:
            path = chapter_folder / f"{name}.md"
            self._folder.create(path, text)
            return _Chapter(number, title, chapter_folder, path)
        except FileExistsError:
            found = self._chapter_notes(folder, self._folder.scan()).get(number, [])
            if found:
                return _Chapter(number, title, found[0].path.parent, found[0].path)
            return _Chapter(number, title, chapter_folder, self._create_free(chapter_folder, name, text))

    def _new_summary(self, chapter: _Chapter, summary_type: str, text: str) -> tuple[PurePosixPath, bool]:
        """Create a chapter's summary note of a type under its name, and whether it replaced one. When
        the name is taken, the vault is scanned once more, in case another process just saved a summary
        of this type, which is then replaced; otherwise the note there is the owner's, left alone, and
        the summary takes a free name (FR-011, research.md R8)."""
        name = summary_name(chapter.folder.name, summary_type)
        path = chapter.folder / f"{name}.md"
        try:
            self._folder.create(path, text)
            return path, False
        except FileExistsError:
            found = _summaries(self._folder.scan(), chapter, summary_type)
            if found:
                self._folder.replace(found[0].path, text)
                return found[0].path, True
            return self._create_free(chapter.folder, name, text), False

    def _new_book_folder(self, book: Book, rescanned: bool) -> "PurePosixPath | _Shelf":
        """Claim a free name at the vault's top for a new book's folder: its title, then ` (2)` and on,
        never `Questions` (FR-015, FR-021). When another process claims the name first, the vault is
        scanned once more, in case it was this book's own folder (research.md R8, Concurrency)."""
        name = book_name(book.title)
        for count in range(1, _MOST_SUFFIXES + 1):
            candidate = PurePosixPath(suffixed(name, count))
            if candidate.name.casefold() == QUESTIONS.casefold() or self._folder.exists(candidate):
                continue
            try:
                self._folder.new_folder(candidate)
                return candidate
            except FileExistsError:
                if not rescanned:
                    return self._shelve(book, self._folder.scan(), rescanned=True)
        raise VaultError(f"{name} has no free name left at the vault's top: the note wasn't saved.")

    @staticmethod
    def _chapter_notes(folder: PurePosixPath, notes: list[VaultNote]) -> dict[int, list[VaultNote]]:
        """The chapter notes in a book's folder, by number: those whose nearest folder holding a book
        note is this one, so a book moved inside another's folder keeps its chapters apart."""
        book_folders = {note.path.parent for note in notes if _kind(note) == "book"}
        owned: dict[int, list[VaultNote]] = {}
        for note in notes:
            number = _number(note.properties.get("number"))
            if _kind(note) != "chapter" or number is None:
                continue
            owner = next((parent for parent in note.path.parents if parent in book_folders), None)
            if owner == folder:
                owned.setdefault(number, []).append(note)
        return owned

    @staticmethod
    def _book_note(book: Book, chapters: list[tuple[int, str, PurePosixPath]]) -> str:
        properties = {
            MARKER: "book",
            "title": book.title,
            "author": book.author or None,
            "language": book.language or None,
            "checksum": book.checksum,
        }
        lines = [f"# {book.title}", ""]
        if book.author:
            lines += [f"By {book.author}.", ""]
        lines += ["## Chapters", ""]
        lines += [f"- {link(path, chapter_label(number, title))}" for number, title, path in chapters]
        return frontmatter(properties) + "\n".join(lines) + "\n"

    @staticmethod
    def _chapter_note(book: Book, book_note: PurePosixPath, number: int, title: str) -> str:
        properties = {MARKER: "chapter", "book": link(book_note, book.title), "number": number, "title": title or None}
        heading = chapter_label(number, title)
        return frontmatter(properties) + f"# {heading}\n\nA chapter of {link(book_note, book.title)}.\n"

    def _create_free(self, folder: PurePosixPath, name: str, text: str) -> PurePosixPath:
        """Create a note under the name, or the first free one with a suffix: a note there is never
        replaced (FR-013)."""
        for count in range(1, _MOST_SUFFIXES + 1):
            path = folder / f"{suffixed(name, count)}.md"
            try:
                self._folder.create(path, text)
                return path
            except FileExistsError:
                continue
        raise VaultError(f"{folder / name} has no free name left: the note wasn't saved.")


def _summaries(notes: list[VaultNote], chapter: _Chapter, summary_type: str) -> list[VaultNote]:
    """The chapter's summary note of a type, found in its folder whatever its name, or none.

    Raises:
        VaultError: two of them are there; the owner keeps one.
    """
    found = [
        note
        for note in notes
        if note.path.parent == chapter.folder
        and _kind(note) == "summary"
        and str(note.properties.get("summary-type")) == summary_type
    ]
    if len(found) > 1:
        raise VaultError(
            f"Two {summary_type} summaries of chapter {chapter.number} are in the vault: "
            f"{found[0].path} and {found[1].path}. Keep one, and save again."
        )
    return found


def _ensemble_models(
    outcome: EnsembleOutcome, members: Sequence[Any], order: Sequence[int], synthesizer: str, final: Any
) -> tuple[list[str], str | None]:
    """The models an ensemble's text rests on, and its synthesizer: the members whose answers or
    summaries the synthesizer got, in the panel's order, or the local model, alone, after every
    member failed, with no synthesizer."""
    if outcome is EnsembleOutcome.SYNTHESIZED:
        return [member.model for member in members if member.index in order], synthesizer
    return [final.model], None


@contextmanager
def _writing() -> Iterator[None]:
    """Turn a failed write into the owner's message: a full disk or a refused permission is said as
    the system says it (contracts/vault.md, Refusals)."""
    try:
        yield
    except OSError as error:
        raise VaultError(f"The note couldn't be written to the vault: {error.strerror or error}.") from error

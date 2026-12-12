"""Saving answers and summaries to the owner's Obsidian vault (specs/016-obsidian-vault).

The vault holds the owner's notes, not the library's data: nothing in the library reads it, and the
app writes into it only when the owner saves. Each book has a folder, found by the checksum in its
card wherever the owner moved it. A chapter has one summary note, which the next summary of the
chapter replaces, whatever its type. An answer is an entry added at the end of a questions file: its
book's, or the vault's when it was asked of several books, or of the whole library without a single
book in its sources. Nothing is deleted, and a file changes only by those two writes (Principle II).
"""

import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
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
from app.generation.question_answering import Answer, AnswerParts, QuestionAnsweringService
from app.generation.summarization import ChapterSummarizer, ChapterSummary
from app.retrieval.base import RetrievalFilters
from app.storage.catalog import Book, BookCatalog
from app.storage.vault import MARKER, VaultFolder, VaultNote
from app.utils.logging import get_logger, log_event

logger = get_logger(__name__)

NOT_SET = "The vault isn't set: set OBSIDIAN_VAULT in .env and run make up."
NO_ANSWER = "There is no answer to save: no model wrote one."
NO_SUMMARY = "There is no summary to save: no model wrote one."

# The questions file of each book, in its folder, and of the vault, at its top (contracts/vault.md).
QUESTIONS_FILE = "Questions and answers"
# The folder of a book's summaries, one per chapter.
SUMMARIES = "Summaries"
# The opening line of the vault's questions file (contracts/vault.md, The text of a questions file).
VAULT_QUESTIONS = (
    "The questions saved about several books, or about the whole library without a single book in their "
    "sources, oldest first."
)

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
    """The name of a book's folder and of its card."""
    return note_name(title, "Untitled")


def chapter_width(numbers: Iterable[int]) -> int:
    """The digits of a book's chapter numbers, at least two."""
    return max(2, len(str(max(numbers, default=0))))


def summary_name(number: int, title: str | None, width: int) -> str:
    """The name of a chapter's summary note, in its book's Summaries folder: the chapter's number,
    padded so that the notes sort in the book's order, and its title (contracts/vault.md, Names)."""
    padded = f"{number:0{width}d}"
    return note_name(f"{padded} {title or ''}", padded)


def suffixed(name: str, count: int) -> str:
    """The name a collision gives: ` (2)`, ` (3)` and on; the name itself first."""
    return name if count == 1 else f"{name} ({count})"


def chapter_words(number: int, title: str | None) -> str:
    """How an entry names a chapter: `chapter 2, The dual revolution`, or `chapter 2` when it has no
    title."""
    return f"chapter {number}, {title}" if title else f"chapter {number}"


def chapters_words(numbers: Sequence[int]) -> str:
    """How an entry names the chapters picked for several books: `chapter 2`, `chapters 2 and 5`."""
    return f"chapter {numbers[0]}" if len(numbers) == 1 else f"chapters {listing([str(n) for n in numbers])}"


def listing(items: Sequence[str]) -> str:
    """Items in a sentence: `a`, `a and b`, `a, b and c`."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


# An ATX heading: up to three spaces, one to six #, then a space, a tab or the line's end. A fence opens
# and closes a code block, whose lines are code, not headings.
_HEADING = re.compile(r"^( {0,3})(#{1,6})(?=[ \t]|$)")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def nest_headings(text: str, levels: int = 2) -> str:
    """The text with each of its headings moved down, to at most `######`, so that a model's own
    headings sit under the question's in a questions file's outline (research.md R13). Lines in
    fenced code blocks stay as they are, and so does every other character."""
    lines = text.splitlines(keepends=True)
    fence: str | None = None
    for index, line in enumerate(lines):
        opened = _FENCE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                if not line[opened.end() :].strip():
                    fence = None
            continue
        if opened:
            fence = opened.group(1)
            continue
        heading = _HEADING.match(line)
        if heading:
            marks = "#" * min(6, len(heading.group(2)) + levels)
            lines[index] = heading.group(1) + marks + line[heading.end() :]
    return "".join(lines)


def book_card(book: Book) -> str:
    """A book's card: its title, author, language and checksum as properties, by which its folder is
    found, and a heading. It lists no chapters, and the app never changes it (data-model.md, Book
    card)."""
    properties = {
        MARKER: "book",
        "title": book.title,
        "author": book.author or None,
        "language": book.language or None,
        "checksum": book.checksum,
    }
    lines = [f"# {book.title}"]
    if book.author:
        lines += ["", f"By {book.author}."]
    return frontmatter(properties) + "\n".join(lines) + "\n"


def questions_opening(card: PurePosixPath | None, title: str | None) -> str:
    """A new questions file, before its first entry: its properties and its opening line, which name
    the book whose file it is, or none for the vault's (contracts/vault.md, The text of a questions
    file)."""
    if card is None:
        return frontmatter({MARKER: "questions"}) + VAULT_QUESTIONS + "\n"
    book = link(card, title or "")
    return frontmatter({MARKER: "questions", "book": book}) + f"The questions saved about {book}, oldest first.\n"


def entry_text(parts: AnswerParts, asked_of: str, language: str | None, saved: datetime) -> str:
    """An answer's entry in a questions file: the question as its heading, what it was asked of, the
    answer with its own headings moved down, its sources, the numbers that point to no passage, and
    the closing note with the date and time it was saved (data-model.md, Entry; research.md R13).

    Args:
        parts: what the downloaded answer is made of.
        asked_of: what the question was asked of, links included.
        language: the language asked for, if any.
        saved: when it was saved, in the vault's zone.
    """
    language = " ".join((language or "").split())
    blocks = [
        f"## {parts.question}",
        f"Asked of {asked_of}{f', in {language}' if language else ''}.",
        nest_headings(parts.text),
    ]
    if parts.sources:
        blocks.append("### Sources\n\n" + "\n".join(f"- {line}" for line in parts.sources))
    if parts.invented:
        blocks.append(parts.invented)
    blocks += ["---", f"{parts.note} Saved on {saved:%Y-%m-%d} at {saved:%H:%M}."]
    return "\n\n".join(blocks) + "\n"


def notes_of(notes: Sequence[VaultNote], folder: PurePosixPath | None, kind: str) -> list[VaultNote]:
    """The notes of a kind that belong to a book's folder, or to no book's when the folder is None: a
    note belongs to the nearest folder above it that holds a book card (research.md R4). So a note the
    owner moved anywhere inside its book's folder is still the book's, and a book's folder moved inside
    another's keeps its notes apart."""
    cards = {note.path.parent for note in notes if _kind(note) == "book"}
    return [
        note
        for note in notes
        if _kind(note) == kind and next((parent for parent in note.path.parents if parent in cards), None) == folder
    ]


def link(path: PurePosixPath, label: str) -> str:
    """An Obsidian link to a note, as a path from the vault's root, which still resolves when two
    notes share a name, such as two books' summaries of the same chapter (research.md R5)."""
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


def file_answer(filters: RetrievalFilters, citations: Sequence[Citation]) -> str | None:
    """The book whose questions file takes an answer, or None for the vault's, the first rule that
    applies deciding (FR-014; data-model.md, Filing an answer):

    1. The request named one book, whatever its chapters: that book's.
    2. It named several: the vault's, whatever the answer cites.
    3. It named none, and the citations all point to one book: that book's.
    4. It named none, and they point to several books or none: the vault's.

    Args:
        filters: what the request was asked with, kept since then: the dropdowns may have changed.
        citations: the answer's resolved citations, the invented ones left out.
    """
    asked = set(filters.book_ids)
    if asked:
        return asked.pop() if len(asked) == 1 else None
    cited = {citation.book_id for citation in citations}
    return cited.pop() if len(cited) == 1 else None


@dataclass(frozen=True)
class SavedNote:
    """A save's result.

    Attributes:
        path: the path in the vault, with `/` separators, of the summary note, or of the questions file
            the answer was added to.
        replaced: whether a summary took an earlier summary's place.
        message: what the tab and the command show.
    """

    path: str
    replaced: bool
    message: str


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
            download holds: a summary note holds that text, and an entry the same parts (FR-016,
            FR-017).
        timezone: the zone of the dates the notes carry; None for UTC (research.md R6).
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
        """Save a summary as its chapter's one summary note: the one already among the book's notes is
        replaced, whatever its type, language or model, name or place in the book's folder; without
        one, a note is created in the book's Summaries folder (FR-011, FR-012). The book's folder and
        card are created first, when the vault has no card of the book (FR-010).

        Raises:
            VaultError: the vault isn't set; no model wrote the summary; its book is no longer in the
                library; the vault holds two cards of the book, or two summaries of the chapter; or the
                note couldn't be written. The step that refuses writes nothing.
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
        with self._folder.lock(), _writing():
            book = self._book(final.book_id, final.book_title)
            saved = self._now()
            listed = self._catalog.chapters(book.book_id)
            number = final.chapter_number
            titles = dict(listed)
            if number not in titles:
                raise VaultError(_gone(book.title))
            notes = self._folder.scan()
            folder, card = self._place(book, notes)
            properties = {
                MARKER: "summary",
                "book": link(card, book.title),
                "chapter": number,
                "chapter-title": titles[number] or None,
                "summary-type": final.summary_type,
                "language": final.language,
                "models": models,
                "synthesizer": synthesizer,
                "saved": saved,
                "statements": final.statements,
                "uncited": final.statements_without_source,
            }
            text = frontmatter(properties) + body
            found = _chapter_summaries(notes, folder, number, book.title)
            if found:
                path, replaced = found[0].path, True
                self._folder.replace(path, text)
            else:
                name = summary_name(number, titles[number], chapter_width(titles))
                path, replaced = self._create_free(folder / SUMMARIES, name, text), False
            if replaced:
                message = f"Replaced chapter {number}'s summary in the vault: {path}"
            else:
                message = f"Saved to the vault: {path}"
            log_event(logger, "summary saved to the vault", path=str(path), replaced=replaced)
            return SavedNote(str(path), replaced, message)

    def save_answer(
        self, answer: Answer | EnsembleAnswer, filters: RetrievalFilters, language: str | None = None
    ) -> SavedNote:
        """Add an answer as an entry at the end of its questions file: its book's, or the vault's, by
        what it was asked of and what it cites (FR-013, FR-014). The file is created, with its
        properties and opening line, when the vault has none; the cards of the book whose file takes
        it, and of the books it was asked of when there were several, are created first, where missing
        (research.md R8).

        Args:
            answer: the final answer, a single model's or an ensemble's.
            filters: what the request was asked with.
            language: the language asked for, if any.

        Raises:
            VaultError: the vault isn't set; no model wrote the answer; a book it involves is no
                longer in the library; the vault holds two cards of one of them, or two questions files
                where the answer goes; the file kept changing; or the note couldn't be written. The step
                that refuses writes nothing.
        """
        self.require()
        if isinstance(answer, EnsembleAnswer):
            final, parts = answer.final, self._ensemble_answers.answer_parts(answer)
        else:
            final, parts = answer, self._questions.answer_parts(answer)
        if final is None or parts is None:
            raise NothingToSaveError(NO_ANSWER)
        owner = file_answer(filters, final.citations)
        asked = list(dict.fromkeys(filters.book_ids))
        linked = asked if len(asked) > 1 else []
        titles = {citation.book_id: citation.book_title for citation in final.citations}
        with self._folder.lock(), _writing():
            books = {
                book_id: self._book(book_id, titles.get(book_id, book_id))
                for book_id in dict.fromkeys([*([owner] if owner else []), *linked])
            }
            saved = self._now()
            notes = self._folder.scan()
            # Every refusal comes before the first write: two cards of a book, or two questions files.
            found = {book_id: self._card_of(book, notes) for book_id, book in books.items()}
            held = self._questions_file(owner, books, found, notes)
            places = {book_id: self._place(book, notes, found[book_id]) for book_id, book in books.items()}
            asked_of = self._asked_of(filters, books, places, notes)
            text = entry_text(parts, asked_of, language, saved)
            path = self._add(held, owner, books, places, text)
            log_event(logger, "answer saved to the vault", path=str(path))
            return SavedNote(str(path), False, f"Saved to the vault: {path}")

    def _questions_file(
        self,
        owner: str | None,
        books: dict[str, Book],
        found: dict[str, VaultNote | None],
        notes: list[VaultNote],
    ) -> VaultNote | None:
        """The questions file that takes the answer, or None when there is none yet: among its book's
        notes, or among the notes of no book for the vault's (FR-015).

        Raises:
            VaultError: there are two; the owner keeps one.
        """
        if owner is None:
            files, whose = notes_of(notes, None, "questions"), "the vault"
        elif found[owner] is None:
            return None
        else:
            files, whose = notes_of(notes, found[owner].path.parent, "questions"), books[owner].title
        if len(files) > 1:
            raise VaultError(
                f"Two questions files of {whose} are in the vault: {files[0].path} and {files[1].path}. "
                "Keep one, and save again."
            )
        return files[0] if files else None

    def _asked_of(
        self,
        filters: RetrievalFilters,
        books: dict[str, Book],
        places: dict[str, tuple[PurePosixPath, PurePosixPath]],
        notes: list[VaultNote],
    ) -> str:
        """What a question was asked of, as its entry says it (contracts/vault.md, the `Asked of`
        table): a book's chapters, each linked to its summary when the vault holds one; the whole
        book; the books, each linked to its card, after the chapters picked; or the whole library."""
        asked = list(dict.fromkeys(filters.book_ids))
        chapters = list(dict.fromkeys(filters.chapter_numbers))
        if len(asked) == 1:
            if not chapters:
                return "the whole book"
            [book_id] = asked
            listed = dict(self._catalog.chapters(book_id))
            summaries = notes_of(notes, places[book_id][0], "summary")
            named = []
            for number in chapters:
                words = chapter_words(number, listed.get(number))
                held = [note for note in summaries if _number(note.properties.get("chapter")) == number]
                named.append(link(held[0].path, words) if len(held) == 1 else words)
            return listing(named)
        where = listing([link(places[book_id][1], books[book_id].title) for book_id in asked]) if asked else None
        if chapters:
            return f"{chapters_words(chapters)} of {where or 'the whole library'}"
        return where or "the whole library"

    def _add(
        self,
        held: VaultNote | None,
        owner: str | None,
        books: dict[str, Book],
        places: dict[str, tuple[PurePosixPath, PurePosixPath]],
        text: str,
    ) -> PurePosixPath:
        """Add the entry at the end of the questions file, or create the file with it, under a free
        name, when there is none, or when the owner removed it since the scan (contracts/vault.md, A
        save, step by step)."""
        if held is not None:
            try:
                self._folder.append(held.path, text)
                return held.path
            except FileNotFoundError:
                pass
        if owner is None:
            folder, opening = PurePosixPath(), questions_opening(None, None)
        else:
            folder, card = places[owner]
            opening = questions_opening(card, books[owner].title)
        return self._create_free(folder, QUESTIONS_FILE, f"{opening}\n{text}")

    def _now(self) -> datetime:
        return self._clock().replace(microsecond=0)

    def _book(self, book_id: str, title: str) -> Book:
        try:
            return self._catalog.get(book_id)
        except BookNotFoundError:
            raise VaultError(_gone(title)) from None

    def _place(
        self, book: Book, notes: list[VaultNote], found: VaultNote | None = None
    ) -> tuple[PurePosixPath, PurePosixPath]:
        """The book's folder and card: the card with the book's checksum, wherever it is in the vault,
        or a new folder at the vault's top, with a new card and nothing else (research.md R8).

        Args:
            book: the book.
            notes: the vault's notes, from the save's scan.
            found: the book's card, when the save has already looked for it.
        """
        found = found or self._card_of(book, notes)
        if found is not None:
            return found.path.parent, found.path
        folder = self._new_book_folder(book)
        card = folder / f"{folder.name}.md"
        self._folder.create(card, book_card(book))
        return folder, card

    @staticmethod
    def _card_of(book: Book, notes: list[VaultNote]) -> VaultNote | None:
        """The book's card, found by its checksum, or None.

        Raises:
            VaultError: two cards carry the checksum; the owner keeps one.
        """
        found = [
            note for note in notes if _kind(note) == "book" and str(note.properties.get("checksum")) == book.checksum
        ]
        if len(found) > 1:
            raise VaultError(
                f"Two book cards in the vault are the same book: {found[0].path} and {found[1].path}. "
                "Keep one, and save again."
            )
        return found[0] if found else None

    def _new_book_folder(self, book: Book) -> PurePosixPath:
        """Claim a free name at the vault's top for a new book's folder: its title, then ` (2)` and on
        (FR-021). The vault's lock keeps the app's other saves out, so a name
        taken meanwhile is the owner's, and the next is tried (research.md R12)."""
        name = book_name(book.title)
        for count in range(1, _MOST_SUFFIXES + 1):
            candidate = PurePosixPath(suffixed(name, count))
            if self._folder.exists(candidate):
                continue
            try:
                self._folder.new_folder(candidate)
                return candidate
            except FileExistsError:
                continue
        raise VaultError(f"{name} has no free name left at the vault's top: the note wasn't saved.")

    def _create_free(self, folder: PurePosixPath, name: str, text: str) -> PurePosixPath:
        """Create a note under the name, or the first free one with a suffix: a note of the owner's
        there is never replaced (FR-024)."""
        for count in range(1, _MOST_SUFFIXES + 1):
            path = folder / f"{suffixed(name, count)}.md"
            try:
                self._folder.create(path, text)
                return path
            except FileExistsError:
                continue
        raise VaultError(f"{folder / name} has no free name left: the note wasn't saved.")


def _chapter_summaries(notes: list[VaultNote], folder: PurePosixPath, number: int, title: str) -> list[VaultNote]:
    """The chapter's summary note among the book's notes, wherever the owner moved or renamed it in the
    book's folder, or none (data-model.md, Summary note).

    Raises:
        VaultError: two of them are there; the owner keeps one.
    """
    found = [note for note in notes_of(notes, folder, "summary") if _number(note.properties.get("chapter")) == number]
    if len(found) > 1:
        raise VaultError(
            f"Two summaries of chapter {number} of {title} are in the vault: {found[0].path} and {found[1].path}. "
            "Keep one, and save again."
        )
    return found


def _gone(title: str) -> str:
    """The refusal of a save whose book has left the library since."""
    return f"{title} is no longer in the library, so its notes can't be filed. Ask again once it's added back."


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

"""Saving answers and summaries to the Obsidian vault: names, filing, replacing, and finding a book again
(specs/016-obsidian-vault)."""

import dataclasses
import hashlib
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path, PurePosixPath

import pytest
import yaml

from app.errors import VaultError
from app.generation.choices import ModelChoices
from app.generation.citations import Citation
from app.generation.ensemble import EnsembleOutcome, MemberOutcome, PanelChoices
from app.generation.ensemble_answers import EnsembleAnswer, EnsembleAnswering, MemberAnswer
from app.generation.ensemble_summaries import EnsembleSummarizer, EnsembleSummary, MemberSummary
from app.generation.question_answering import QuestionAnsweringService
from app.retrieval.base import RetrievalFilters
from app.services.vault_service import (
    NAME_ROOM,
    NO_ANSWER,
    NO_SUMMARY,
    NOT_SET,
    QUESTIONS_FILE,
    VAULT_QUESTIONS,
    VaultService,
    book_card,
    file_answer,
    frontmatter,
    nest_headings,
    note_name,
    notes_of,
    summary_name,
)
from app.storage.vault import HEAD_LIMIT, VaultFolder, VaultNote, read_properties
from tests.fakes import FakeLLM
from tests.library import Library, other_text, upload

SAVED = datetime(2026, 12, 11, 22, 14, 5)


# Names (research.md R7, contracts/vault.md, Names).


def test_each_character_a_file_system_or_a_link_refuses_becomes_a_space():
    assert note_name('a/b\\c:d*e?f"g<h>i|j#k^l[m]n%o\x00p\x1fq\u2028r', "x") == "a b c d e f g h i j k l m n o p q r"


def test_names_are_normalized_to_nfc():
    assert note_name("Revoluc\u0327a\u0303o", "x") == "Revolução"


def test_spaces_collapse_and_spaces_and_dots_leave_both_ends():
    assert note_name("  ..A \t  tale..  ", "x") == "A tale"


@pytest.mark.parametrize("text", ["", "   ", "..", "//", "[[]]", "#|^"])
def test_a_name_with_nothing_left_is_its_fallback(text):
    assert note_name(text, "Untitled") == "Untitled"


@pytest.mark.parametrize(
    ("text", "name"),
    [("con", "con _"), ("NUL", "NUL _"), ("Com1", "Com1 _"), ("LPT9.notes", "LPT9 _.notes"), ("Console", "Console")],
)
def test_a_windows_device_name_gets_an_underscore(text, name):
    assert note_name(text, "x") == name


def test_a_long_name_is_cut_at_a_word_leaving_room_for_a_suffix():
    name = note_name("word " * 40, "x")

    assert len(name) <= NAME_ROOM and set(name.split()) == {"word"} and not name.endswith(" ")
    assert len(f"{name} (99).md") <= 100


def test_a_long_name_without_spaces_is_cut_at_the_limit():
    assert note_name("x" * 300, "y") == "x" * NAME_ROOM


def test_a_name_in_a_wide_script_is_cut_to_what_a_file_system_takes():
    name = note_name("語" * 100, "x")

    assert len(f"{name} (99).md".encode()) <= 255


@pytest.mark.parametrize(
    "text", ["..", ".", "/", "\\", ":", "#", "|", "[", "]", "a" * 300, "../../etc/passwd", "C:\\x"]
)
def test_whatever_the_text_its_name_is_a_single_path_part(text):
    name = note_name(text, "Untitled")

    assert PurePosixPath(name).parts == (name,) and name not in (".", "..") and "/" not in name and "\\" not in name


def test_properties_read_back_as_written_with_links_quoted_and_the_date_as_obsidian_writes_it():
    properties = {
        "book-rag": "answer",
        "question": 'He said "no": #1 | [x] \\ — 語',
        "books": ["[[A/B|C]]", "[[D/E|F]]"],
        "chapters": [],
        "number": 3,
        "abstained": False,
        "saved": SAVED,
        "left-out": None,
    }

    text = frontmatter(properties)

    assert 'books:\n  - "[[A/B|C]]"\n  - "[[D/E|F]]"\n' in text
    assert "saved: 2026-12-11T22:14:05\n" in text and "left-out" not in text
    assert yaml.safe_load(text.strip("-\n")) == {key: value for key, value in properties.items() if value is not None}


def test_control_characters_and_line_separators_leave_a_property_as_spaces():
    text = frontmatter({"question": "a\nb\x7fc\u2028d"})

    assert yaml.safe_load(text.strip("-\n")) == {"question": "a b c d"}


# The new layout's names, card, ownership and headings (contracts/vault.md; research.md R4, R13).


def test_a_summary_notes_name_is_its_chapters_padded_number_and_title():
    assert summary_name(2, "The dual revolution", 2) == "02 The dual revolution"
    assert summary_name(7, "Seven", 3) == "007 Seven"
    assert summary_name(3, None, 2) == "03"
    assert summary_name(4, "///", 2) == "04"


@pytest.mark.parametrize(
    "title", ['a/b\\c:d*e?f"g<h>i|j#k^l[m]n%o', "..", "../../etc/passwd", "word " * 60, "語" * 120]
)
def test_a_summary_notes_name_from_a_hostile_title_is_one_path_part_every_file_system_takes(title):
    name = summary_name(12, title, 2)

    assert name.startswith("12") and PurePosixPath(name).parts == (name,) and "/" not in name
    assert len(f"{name} (99).md") <= 100 and len(f"{name} (99).md".encode()) <= 255


def test_no_name_the_new_layout_gives_holds_a_date():
    names = [QUESTIONS_FILE, summary_name(1, "One", 2), note_name("A book", "Untitled")]

    assert QUESTIONS_FILE == "Questions and answers"
    assert not any(re.search(r"\d{4}-\d{2}-\d{2}|\d{4}", name) for name in names)


def catalog_book(library, book, **changes):
    return dataclasses.replace(library.catalog.get(book.book_id), **changes)


def test_a_book_card_holds_the_books_facts_and_no_chapter_list(library, book):
    text = book_card(catalog_book(library, book, author="Eric Hobsbawm"))

    head, body = text.split("\n---\n", 1)
    assert yaml.safe_load(head.strip("-\n")) == {
        "book-rag": "book",
        "title": "one",
        "author": "Eric Hobsbawm",
        "language": "en",
        "checksum": book.checksum,
    }
    assert body == "# one\n\nBy Eric Hobsbawm.\n"


def test_a_book_card_without_an_author_leaves_the_author_out(library, book):
    text = book_card(catalog_book(library, book, author=""))

    assert "author" not in text and text.endswith("---\n# one\n")


def vault_note(path, kind, **properties):
    return VaultNote(PurePosixPath(path), {"book-rag": kind, **properties})


def test_a_note_belongs_to_the_nearest_folder_above_it_holding_a_card():
    notes = [
        vault_note("A/A.md", "book"),
        vault_note("A/Summaries/01 One.md", "summary"),
        vault_note("A/Somewhere/deeper/02 Two.md", "summary"),
        vault_note("A/Inner/Inner.md", "book"),
        vault_note("A/Inner/Summaries/01 One.md", "summary"),
        vault_note("Questions and answers.md", "questions"),
        vault_note("Elsewhere/Questions and answers.md", "questions"),
        vault_note("A/Questions and answers.md", "questions"),
    ]

    assert [note.path.as_posix() for note in notes_of(notes, PurePosixPath("A"), "summary")] == [
        "A/Summaries/01 One.md",
        "A/Somewhere/deeper/02 Two.md",
    ]
    assert [note.path.as_posix() for note in notes_of(notes, PurePosixPath("A/Inner"), "summary")] == [
        "A/Inner/Summaries/01 One.md"
    ]
    assert [note.path.as_posix() for note in notes_of(notes, None, "questions")] == [
        "Questions and answers.md",
        "Elsewhere/Questions and answers.md",
    ]
    assert [note.path.as_posix() for note in notes_of(notes, PurePosixPath("A"), "questions")] == [
        "A/Questions and answers.md"
    ]


@pytest.mark.parametrize(
    ("text", "nested"),
    [
        ("# Title\nText.\n## Part\n", "### Title\nText.\n#### Part\n"),
        ("##### Five\n###### Six\n", "###### Five\n###### Six\n"),
        ("#tag and #another\n#\tTabbed\n", "#tag and #another\n###\tTabbed\n"),
        ("Before\n```python\n# a comment\n```\n# After\n", "Before\n```python\n# a comment\n```\n### After\n"),
        ("~~~\n# kept\n~~~\n", "~~~\n# kept\n~~~\n"),
        ("   # Indented heading\n    # code\n", "   ### Indented heading\n    # code\n"),
        ("No heading [1].", "No heading [1]."),
    ],
)
def test_an_answers_headings_move_two_levels_down_outside_code(text, nested):
    assert nest_headings(text) == nested


# Filing an answer (data-model.md, Filing an answer; FR-014).


def cite(number, book_id="b1", chapter=1):
    return Citation(number, f"c{number}", book_id, f"Title {book_id}", chapter, f"Chapter {chapter}", None, "...")


@pytest.mark.parametrize(
    ("filters", "citations", "owner"),
    [
        # 1: one book asked, whatever its chapters and whatever is cited.
        (RetrievalFilters(("b1",)), [cite(1, "b2", 1)], "b1"),
        (RetrievalFilters(("b1",), (3,)), [cite(1, "b1", 1), cite(2, "b1", 2)], "b1"),
        (RetrievalFilters(("b1",), (1, 2)), [], "b1"),
        (RetrievalFilters(("b1", "b1")), [], "b1"),
        # 2: several books asked: the vault's, even when the answer cites one of them.
        (RetrievalFilters(("b1", "b2")), [cite(1, "b1", 1)], None),
        (RetrievalFilters(("b1", "b2")), [cite(1, "b1", 1), cite(2, "b2", 1)], None),
        (RetrievalFilters(("b1", "b2"), (2,)), [], None),
        # 3: the whole library, its citations in one book, whatever their chapters.
        (RetrievalFilters(), [cite(1, "b1", 1), cite(2, "b1", 2)], "b1"),
        (RetrievalFilters((), (2,)), [cite(1, "b1", 2)], "b1"),
        # 4: the whole library, citing several books or none.
        (RetrievalFilters(), [cite(1, "b1", 1), cite(2, "b2", 1)], None),
        (RetrievalFilters(), [], None),
    ],
)
def test_an_answer_is_filed_by_the_first_rule_that_applies(filters, citations, owner):
    assert file_answer(filters, citations) == owner


# Saving, over a real library with fake models.


@pytest.fixture
def library(settings, tmp_path):
    return Library(settings, tmp_path / "data")


@pytest.fixture
def root(tmp_path) -> Path:
    root = tmp_path / "vault"
    root.mkdir()
    return root


def service_over(library, root, clock=lambda: SAVED, replies=("An answer about the dog [1].",)):
    questions = QuestionAnsweringService(
        library.settings, library.retrieval, ModelChoices.local_only(FakeLLM(list(replies)))
    )
    return VaultService(
        VaultFolder(root),
        library.catalog,
        library.summarizer,
        EnsembleSummarizer(library.settings, library.summarizer, PanelChoices.off()),
        questions,
        EnsembleAnswering(library.settings, questions, PanelChoices.off()),
        clock=clock,
    )


@pytest.fixture
def vault(library, root):
    return service_over(library, root)


@pytest.fixture
def book(library, tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir(exist_ok=True)
    return library.add(uploads)


def add(library, tmp_path, name, label=None):
    uploads = tmp_path / "uploads"
    uploads.mkdir(exist_ok=True)
    return library.books.add_book(upload(uploads, name, other_text(label or name)), name)


def files(root: Path) -> dict[str, str]:
    """Every file in the vault, with its checksum."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def note(root: Path, path: str) -> tuple[dict, str]:
    """A note's properties and its body."""
    text = (root / path).read_text(encoding="utf-8")
    head, body = text.split("\n---\n", 1)
    return read_properties(root / path), body


def test_without_a_vault_every_save_is_refused_saying_how_to_set_it(library, book):
    service = VaultService.off()

    assert not service.enabled
    for save in (
        lambda: service.require(),
        lambda: service.save_summary(None),
        lambda: service.save_answer(None, RetrievalFilters()),
    ):
        with pytest.raises(VaultError) as raised:
            save()
        assert str(raised.value) == NOT_SET == "The vault isn't set: set OBSIDIAN_VAULT in .env and run make up."


SUMMARY = "one/Summaries/01 One.md"


def test_the_first_save_of_a_summary_makes_the_books_folder_its_card_and_the_summary_and_nothing_else(
    library, vault, root, book
):
    summary = library.summarizer.summarize(book.book_id, 1, "brief")

    saved = vault.save_summary(summary)

    assert saved.path == SUMMARY and not saved.replaced and saved.message == f"Saved to the vault: {SUMMARY}"
    assert set(files(root)) == {"one/one.md", SUMMARY}
    properties, body = note(root, SUMMARY)
    assert properties == {
        "book-rag": "summary",
        "book": "[[one/one|one]]",
        "chapter": 1,
        "chapter-title": "One",
        "summary-type": "brief",
        "models": ["fake-llm"],
        "saved": SAVED,
        "statements": summary.statements,
        "uncited": summary.statements_without_source,
    }
    assert body == library.summarizer.summary_file(summary).text
    assert (root / "one" / "one.md").read_text(encoding="utf-8") == book_card(library.catalog.get(book.book_id))


def test_a_summary_replaces_its_chapters_whatever_its_type_and_leaves_every_other_file_as_it_was(
    library, vault, root, book
):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    vault.save_summary(library.summarizer.summarize(book.book_id, 2, "brief"))
    card = root / "one" / "one.md"
    card.write_text(card.read_text(encoding="utf-8") + "\nMy own thoughts.\n", encoding="utf-8")
    (root / "one" / "Mine.md").write_text("my note\n", encoding="utf-8")
    before = files(root)
    library.llm.replies = ["## Again\nA second summary with enough words to look up."]

    saved = vault.save_summary(library.summarizer.summarize(book.book_id, 1, "standard", language="pt"))

    assert saved.replaced and saved.message == f"Replaced chapter 1's summary in the vault: {SUMMARY}"
    after = files(root)
    assert set(after) == set(before) and after[SUMMARY] != before[SUMMARY]
    assert {name: digest for name, digest in after.items() if name != SUMMARY} == {
        name: digest for name, digest in before.items() if name != SUMMARY
    }
    properties, body = note(root, SUMMARY)
    assert properties["summary-type"] == "standard" and properties["language"] == "pt"
    assert "A second summary" in body


def test_a_summary_the_owner_renamed_or_moved_in_its_books_folder_is_still_the_one_replaced(library, vault, root, book):
    save_brief(library, vault, book)
    (root / SUMMARY).rename(root / "one" / "Summaries" / "What chapter one says.md")

    saved = save_brief(library, vault, book)

    assert saved.replaced and saved.path == "one/Summaries/What chapter one says.md"
    (root / "one" / "Reading").mkdir()
    (root / saved.path).rename(root / "one" / "Reading" / "Chapter one.md")

    saved = save_brief(library, vault, book)

    assert saved.replaced and saved.path == "one/Reading/Chapter one.md"
    assert set(files(root)) == {"one/one.md", "one/Reading/Chapter one.md"}


def test_a_summary_moved_into_another_books_folder_is_that_books_no_longer(library, vault, root, book, tmp_path):
    second = add(library, tmp_path, "two.md")
    save_brief(library, vault, book)
    save_brief(library, vault, second, 2)
    (root / SUMMARY).rename(root / "two" / "Summaries" / "From one.md")
    moved = files(root)["two/Summaries/From one.md"]

    saved = save_brief(library, vault, book)

    assert saved.path == SUMMARY and not saved.replaced
    assert files(root)["two/Summaries/From one.md"] == moved


def test_a_note_of_the_owners_with_the_summarys_name_is_never_replaced(library, vault, root, book):
    save_brief(library, vault, book, 2)
    mine = root / SUMMARY
    mine.write_text("my own note\n", encoding="utf-8")

    saved = save_brief(library, vault, book)

    assert saved.path == "one/Summaries/01 One (2).md" and not saved.replaced
    assert mine.read_text(encoding="utf-8") == "my own note\n"


def test_two_summaries_of_one_chapter_refuse_the_save_naming_both_and_writing_nothing(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    shutil.copy(root / SUMMARY, root / "one" / "Summaries" / "Copy.md")
    before = files(root)

    with pytest.raises(VaultError) as raised:
        vault.save_summary(library.summarizer.summarize(book.book_id, 1, "standard"))

    assert str(raised.value) == (
        f"Two summaries of chapter 1 of one are in the vault: {SUMMARY} and one/Summaries/Copy.md. "
        "Keep one, and save again."
    )
    assert files(root) == before


def test_a_summaries_folder_the_owner_deleted_is_made_again(library, vault, root, book):
    save_brief(library, vault, book)
    shutil.rmtree(root / "one" / "Summaries")

    assert save_brief(library, vault, book, 2).path == "one/Summaries/02 Two.md"
    assert set(files(root)) == {"one/one.md", "one/Summaries/02 Two.md"}


def test_a_summary_of_a_book_no_longer_in_the_library_is_refused_writing_nothing(library, vault, root, book):
    summary = library.summarizer.summarize(book.book_id, 1, "brief")

    with pytest.raises(VaultError) as raised:
        vault.save_summary(dataclasses.replace(summary, book_id="book_999"))

    assert str(raised.value) == (
        "one is no longer in the library, so its notes can't be filed. Ask again once it's added back."
    )
    assert files(root) == {}


def ensemble_summary(library, book, outcome=EnsembleOutcome.SYNTHESIZED, final=True):
    summary = library.summarizer.summarize(book.book_id, 1, "brief")
    members = (
        MemberSummary(0, "claude-x", "anthropic", MemberOutcome.ANSWERED, summary, None, 1.0),
        MemberSummary(1, "gpt-y", "openai", MemberOutcome.FAILED, None, None, 1.0),
        MemberSummary(2, "gemini-z", "gemini", MemberOutcome.ANSWERED, summary, None, 1.0),
    )
    return EnsembleSummary(
        book.book_id,
        book.title,
        1,
        "One",
        "brief",
        None,
        members,
        (2, 0),
        "claude-x",
        "anthropic",
        outcome,
        dataclasses.replace(summary, strategy="synthesis") if final else None,
        True,
        None,
        3.0,
    )


def test_an_ensembles_summary_names_the_members_it_drew_on_and_its_synthesizer(library, vault, root, book):
    summary = ensemble_summary(library, book)

    vault.save_summary(summary)

    properties, body = note(root, SUMMARY)
    assert properties["models"] == ["claude-x", "gemini-z"] and properties["synthesizer"] == "claude-x"
    assert (
        body == EnsembleSummarizer(library.settings, library.summarizer, PanelChoices.off()).summary_file(summary).text
    )


def test_an_ensembles_summary_written_by_the_local_model_alone_names_it_without_a_synthesizer(
    library, vault, root, book
):
    vault.save_summary(ensemble_summary(library, book, EnsembleOutcome.LOCAL_ALONE))

    properties, _ = note(root, SUMMARY)
    assert properties["models"] == ["fake-llm"] and "synthesizer" not in properties


def test_an_ensembles_summary_whose_synthesizer_failed_is_refused(library, vault, root, book):
    with pytest.raises(VaultError) as raised:
        vault.save_summary(ensemble_summary(library, book, EnsembleOutcome.SYNTHESIZER_FAILED, final=False))

    assert str(raised.value) == NO_SUMMARY and files(root) == {}


# Answers (US2: data-model.md, Entry; contracts/vault.md, The text of a questions file).


QUESTIONS = "one/Questions and answers.md"
LIBRARY_QUESTIONS = "Questions and answers.md"


def library_answer(library, vault, question="What does the fox do?"):
    return vault._questions.answer(question, RetrievalFilters())


def ask(vault, filters=None, question="Where is the dog?"):
    return vault._questions.answer(question, filters or RetrievalFilters())


def chapter_citation(number, book, chapter, title):
    return Citation(number, f"c{number}", book.book_id, book.title, chapter, title, None, "...")


def entries(root, path):
    """A questions file's entries, as text: what follows each question's heading."""
    return re.split(r"^## ", (root / path).read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]


def asked_line(root, path, index=-1):
    return next(line for line in entries(root, path)[index].splitlines() if line.startswith("Asked of "))


def test_the_first_answer_about_a_book_starts_its_questions_file_and_makes_its_card(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,))
    answer = ask(vault, filters)
    parts = vault._questions.answer_parts(answer)
    assert parts.sources and parts.invented is None

    saved = vault.save_answer(answer, filters)

    assert saved.path == QUESTIONS and not saved.replaced and saved.message == f"Saved to the vault: {QUESTIONS}"
    assert set(files(root)) == {"one/one.md", QUESTIONS}
    assert (root / QUESTIONS).read_text(encoding="utf-8") == (
        '---\nbook-rag: "questions"\nbook: "[[one/one|one]]"\n---\n'
        "The questions saved about [[one/one|one]], oldest first.\n\n"
        "## Where is the dog?\n\nAsked of the whole book.\n\n"
        f"{parts.text}\n\n### Sources\n\n- {parts.sources[0]}\n\n---\n\n"
        "Written by `fake-llm`, a local model. Saved on 2026-12-11 at 22:14.\n"
    )
    assert note(root, QUESTIONS)[0] == {"book-rag": "questions", "book": "[[one/one|one]]"}


def test_a_second_answer_follows_the_first_and_every_byte_before_it_stays(library, root, book):
    filters = RetrievalFilters((book.book_id,))
    first = service_over(library, root)
    first.save_answer(ask(first, filters), filters)
    before = (root / QUESTIONS).read_bytes()
    later = service_over(library, root, clock=lambda: datetime(2026, 12, 12, 9, 5, 30))

    saved = later.save_answer(ask(later, filters, "What does the fox do?"), filters)

    after = (root / QUESTIONS).read_bytes()
    assert saved.path == QUESTIONS and after.startswith(before)
    added = after[len(before) :].decode("utf-8")
    assert added.startswith("\n## What does the fox do?\n\nAsked of the whole book.\n\n")
    assert added.endswith("Written by `fake-llm`, a local model. Saved on 2026-12-12 at 09:05.\n")
    assert set(files(root)) == {"one/one.md", QUESTIONS}


def test_the_same_question_saved_twice_makes_two_entries(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,))
    answer = ask(vault, filters)

    vault.save_answer(answer, filters)
    vault.save_answer(answer, filters)

    assert [entry.splitlines()[0] for entry in entries(root, QUESTIONS)] == ["Where is the dog?"] * 2


def test_the_owners_text_in_the_middle_and_at_the_end_of_a_questions_file_stays(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    path = root / QUESTIONS
    text = path.read_text(encoding="utf-8")
    edited = text.replace("oldest first.\n", "oldest first.\n\nMy reading plan, in the middle.\n") + "A thought.\n"
    path.write_text(edited, encoding="utf-8")

    vault.save_answer(ask(vault, filters, "What does the fox do?"), filters)

    after = path.read_text(encoding="utf-8")
    assert after.startswith(edited) and after[len(edited) :].startswith("\n## What does the fox do?\n")


def test_bytes_that_arent_utf8_in_a_long_questions_file_stay(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    path = root / QUESTIONS
    held = path.read_bytes() + b"x" * HEAD_LIMIT + b"\nNotas: caf\xe9 \xff\n"
    path.write_bytes(held)

    vault.save_answer(ask(vault, filters, "What does the fox do?"), filters)

    assert path.read_bytes().startswith(held + b"\n## What does the fox do?\n")
    assert set(files(root)) == {"one/one.md", QUESTIONS}


def test_an_entrys_closing_note_says_which_numbers_point_to_no_passage(library, root, book):
    vault = service_over(library, root, replies=["The dog [1] and the fox [9]."])
    filters = RetrievalFilters((book.book_id,))

    vault.save_answer(ask(vault, filters), filters)

    [entry] = entries(root, QUESTIONS)
    cited = {int(number) for number in re.findall(r"\[(\d+)\]", entry.split("### Sources")[0])}
    listed = {int(number) for number in re.findall(r"^- \[(\d+)\] ", entry, flags=re.MULTILINE)}
    assert cited == {1, 9} and listed == {1}
    assert "\n\n⚠️ The model cited sources that don't exist: 9.\n\n---\n\n" in entry


def test_an_answers_own_headings_sit_under_its_question(library, root, book):
    vault = service_over(library, root, replies=["# Where\n\nThe dog [1].\n\n## Why\n\nIt rests."])
    filters = RetrievalFilters((book.book_id,))

    vault.save_answer(ask(vault, filters), filters)

    headings = [line for line in (root / QUESTIONS).read_text(encoding="utf-8").splitlines() if line.startswith("#")]
    assert headings == ["## Where is the dog?", "### Where", "#### Why", "### Sources"]


def test_an_abstention_is_saved_as_an_entry_filed_by_what_it_was_asked_of(library, root, book):
    vault = service_over(library, root, replies=["[NO-EVIDENCE] The source doesn't say."])
    filters = RetrievalFilters((book.book_id,))
    answer = ask(vault, filters)
    assert answer.insufficient_evidence and not answer.citations

    assert vault.save_answer(answer, filters).path == QUESTIONS
    assert vault.save_answer(answer, RetrievalFilters()).path == LIBRARY_QUESTIONS
    assert "### Sources" not in (root / QUESTIONS).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("asked", "line"),
    [
        (lambda one, two: RetrievalFilters((one,), (1,)), "Asked of [[one/Summaries/01 One|chapter 1, One]]."),
        (lambda one, two: RetrievalFilters((one,), (2,)), "Asked of chapter 2, Two."),
        (
            lambda one, two: RetrievalFilters((one,), (1, 2)),
            "Asked of [[one/Summaries/01 One|chapter 1, One]] and chapter 2, Two.",
        ),
        (lambda one, two: RetrievalFilters((one,), (9,)), "Asked of chapter 9."),
        (lambda one, two: RetrievalFilters((one,)), "Asked of the whole book."),
        (lambda one, two: RetrievalFilters((one, two)), "Asked of [[one/one|one]] and [[two/two|two]]."),
        (
            lambda one, two: RetrievalFilters((one, two), (2,)),
            "Asked of chapter 2 of [[one/one|one]] and [[two/two|two]].",
        ),
        (
            lambda one, two: RetrievalFilters((one, two), (1, 2)),
            "Asked of chapters 1 and 2 of [[one/one|one]] and [[two/two|two]].",
        ),
        (lambda one, two: RetrievalFilters(), "Asked of the whole library."),
        (lambda one, two: RetrievalFilters((), (2,)), "Asked of chapter 2 of the whole library."),
    ],
)
def test_an_entry_says_what_it_was_asked_of(library, vault, root, book, tmp_path, asked, line):
    second = add(library, tmp_path, "two.md")
    save_brief(library, vault, book)
    filters = asked(book.book_id, second.book_id)

    saved = vault.save_answer(ask(vault), filters)

    assert asked_line(root, saved.path) == line


def test_an_entry_names_the_language_asked_for(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,), (2,))

    vault.save_answer(ask(vault, filters), filters, "Portuguese")

    assert asked_line(root, QUESTIONS) == "Asked of chapter 2, Two, in Portuguese."


def test_every_link_in_the_vault_leads_to_a_note_the_app_wrote(library, vault, root, book, tmp_path):
    second = add(library, tmp_path, "two.md")
    save_brief(library, vault, book)
    for filters in (
        RetrievalFilters((book.book_id,), (1, 2)),
        RetrievalFilters((book.book_id, second.book_id), (1,)),
        RetrievalFilters((second.book_id,), (1,)),
    ):
        vault.save_answer(ask(vault, filters), filters)

    targets = {
        target
        for path in root.rglob("*.md")
        for target in re.findall(r"\[\[([^|\]]+)", path.read_text(encoding="utf-8"))
    }
    assert targets == {"one/one", "two/two", "one/Summaries/01 One"}
    assert all((root / f"{target}.md").is_file() for target in targets)


def test_cards_are_made_for_the_book_whose_file_takes_the_answer_and_for_the_books_it_links(
    library, vault, root, book, tmp_path
):
    second = add(library, tmp_path, "two.md")
    answer = ask(vault)
    others = dataclasses.replace(
        answer, citations=(chapter_citation(1, book, 1, "One"), chapter_citation(2, second, 1, "two"))
    )

    vault.save_answer(others, RetrievalFilters())
    assert set(files(root)) == {LIBRARY_QUESTIONS}

    vault.save_answer(dataclasses.replace(answer, citations=(chapter_citation(1, book, 1, "One"),)), RetrievalFilters())
    assert set(files(root)) == {LIBRARY_QUESTIONS, "one/one.md", QUESTIONS}

    vault.save_answer(answer, RetrievalFilters((book.book_id, second.book_id)))
    assert set(files(root)) == {LIBRARY_QUESTIONS, "one/one.md", QUESTIONS, "two/two.md"}
    assert (
        (root / LIBRARY_QUESTIONS)
        .read_text(encoding="utf-8")
        .startswith(f'---\nbook-rag: "questions"\n---\n{VAULT_QUESTIONS}\n\n## ')
    )
    assert note(root, LIBRARY_QUESTIONS)[0] == {"book-rag": "questions"}


def test_a_questions_file_the_owner_renamed_or_moved_in_its_books_folder_still_takes_the_answers(
    library, vault, root, book
):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    (root / "one" / "Reading").mkdir()
    (root / QUESTIONS).rename(root / "one" / "Reading" / "Asked.md")

    saved = vault.save_answer(ask(vault, filters), filters)

    assert saved.path == "one/Reading/Asked.md" and len(entries(root, saved.path)) == 2
    assert set(files(root)) == {"one/one.md", "one/Reading/Asked.md"}


def test_a_questions_file_the_owner_deleted_is_started_again(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    (root / QUESTIONS).unlink()

    saved = vault.save_answer(ask(vault, filters), filters)

    assert saved.path == QUESTIONS and len(entries(root, QUESTIONS)) == 1


def test_a_questions_file_removed_between_the_scan_and_the_append_is_started_again(
    library, vault, root, book, monkeypatch
):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    real = VaultFolder.scan

    def owner_deletes_it_after(self):
        notes = real(self)
        (root / QUESTIONS).unlink()
        return notes

    monkeypatch.setattr(VaultFolder, "scan", owner_deletes_it_after)
    saved = vault.save_answer(ask(vault, filters), filters)

    assert saved.path == QUESTIONS and len(entries(root, QUESTIONS)) == 1
    assert note(root, QUESTIONS)[0]["book-rag"] == "questions"


def test_a_note_of_the_owners_with_the_questions_files_name_is_left_alone(library, vault, root, book):
    save_brief(library, vault, book)
    (root / QUESTIONS).write_text("my own questions\n", encoding="utf-8")
    filters = RetrievalFilters((book.book_id,))

    saved = vault.save_answer(ask(vault, filters), filters)

    assert saved.path == "one/Questions and answers (2).md"
    assert (root / QUESTIONS).read_text(encoding="utf-8") == "my own questions\n"


@pytest.mark.parametrize("vaults", [False, True])
def test_two_questions_files_refuse_the_save_naming_both_and_writing_nothing(library, vault, root, book, vaults):
    filters = RetrievalFilters() if vaults else RetrievalFilters((book.book_id,))
    answer = dataclasses.replace(ask(vault, filters), citations=())  # the vault's file, when no book was asked
    saved = vault.save_answer(answer, filters)
    copy = PurePosixPath(saved.path).with_name("Copy.md")
    shutil.copy(root / saved.path, root / copy)
    before = files(root)

    with pytest.raises(VaultError) as raised:
        vault.save_answer(answer, filters)

    whose = "the vault" if vaults else "one"
    first, second = sorted([saved.path, str(copy)])
    assert str(raised.value) == (
        f"Two questions files of {whose} are in the vault: {first} and {second}. Keep one, and save again."
    )
    assert files(root) == before


def test_a_questions_file_that_keeps_changing_refuses_the_save_saying_so(library, vault, root, book, monkeypatch):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    real = VaultFolder._write_temporary

    def obsidian_saves_meanwhile(self, folder, data, mode=None):
        temporary = real(self, folder, data, mode)
        with (root / QUESTIONS).open("a", encoding="utf-8") as file:
            file.write("typing\n")
        return temporary

    monkeypatch.setattr(VaultFolder, "_write_temporary", obsidian_saves_meanwhile)
    with pytest.raises(VaultError) as raised:
        vault.save_answer(ask(vault, filters), filters)

    assert str(raised.value) == (
        f"{QUESTIONS} kept changing while the answer was added: save again once it's saved in Obsidian."
    )
    assert len(entries(root, QUESTIONS)) == 1


def test_two_answers_saved_at_once_both_end_up_in_the_file_each_whole(library, root, book):
    filters = RetrievalFilters((book.book_id,))
    ours, theirs = service_over(library, root), service_over(library, root)
    first, second = ask(ours, filters, "Where is the dog?"), ask(theirs, filters, "What does the fox do?")

    saving_at_once(lambda: ours.save_answer(first, filters), lambda: theirs.save_answer(second, filters))

    texts = entries(root, QUESTIONS)
    assert sorted(entry.splitlines()[0] for entry in texts) == ["What does the fox do?", "Where is the dog?"]
    assert all(entry.rstrip().endswith("Saved on 2026-12-11 at 22:14.") for entry in texts)
    assert set(files(root)) == {"one/one.md", QUESTIONS}


def test_no_file_or_folder_a_save_makes_has_a_date_in_its_name(library, vault, root, book, tmp_path):
    second = add(library, tmp_path, "two.md")
    save_brief(library, vault, book)
    for filters in (RetrievalFilters((book.book_id,)), RetrievalFilters((book.book_id, second.book_id))):
        vault.save_answer(ask(vault, filters), filters)

    names = [path.name for path in root.rglob("*")]
    assert names and not [name for name in names if re.search(r"\d{4}-\d{2}-\d{2}|\d{4} ?\d{2}", name)]


def test_an_ensembles_answer_ends_with_its_note_or_is_refused_without_a_final_one(library, vault, root, book):
    answer = library_answer(library, vault)
    members = (
        MemberAnswer(0, "claude-x", "anthropic", MemberOutcome.ANSWERED, answer, None, 1.0),
        MemberAnswer(1, "gpt-y", "openai", MemberOutcome.ABSTAINED, answer, None, 1.0),
    )
    ensemble = EnsembleAnswer(
        answer.question,
        answer.retrieval,
        answer.passages,
        members,
        (1, 0),
        "gpt-y",
        "openai",
        EnsembleOutcome.SYNTHESIZED,
        answer,
        None,
        2.0,
    )

    saved = vault.save_answer(ensemble, RetrievalFilters((book.book_id,)))

    note_line = vault._ensemble_answers.answer_parts(ensemble).note
    assert note_line.endswith("from answers by `claude-x` (anthropic) and `gpt-y` (openai).")
    assert entries(root, saved.path)[-1].endswith(f"---\n\n{note_line} Saved on 2026-12-11 at 22:14.\n")
    failed = dataclasses.replace(ensemble, outcome=EnsembleOutcome.SYNTHESIZER_FAILED, final=None)
    with pytest.raises(VaultError, match=re.escape(NO_ANSWER)):
        vault.save_answer(failed, RetrievalFilters())


def test_an_answer_about_a_book_no_longer_in_the_library_is_refused(library, vault, root, book):
    gone = dataclasses.replace(chapter_citation(1, book, 1, "One"), book_id="book_999", book_title="Gone")
    answer = dataclasses.replace(library_answer(library, vault), citations=(gone,))

    with pytest.raises(VaultError) as raised:
        vault.save_answer(answer, RetrievalFilters())

    assert str(raised.value) == (
        "Gone is no longer in the library, so its notes can't be filed. Ask again once it's added back."
    )
    assert files(root) == {}


def test_an_answer_no_model_wrote_is_refused(library, vault, root, book):
    answer = dataclasses.replace(library_answer(library, vault), generation=None)

    with pytest.raises(VaultError) as raised:
        vault.save_answer(answer, RetrievalFilters())

    assert str(raised.value) == NO_ANSWER and files(root) == {}


@pytest.mark.skipif(os.getuid() == 0, reason="root writes whatever the mode says")
def test_a_write_that_fails_is_said_as_the_system_says_it(library, vault, root, book):
    root.chmod(0o555)
    try:
        with pytest.raises(VaultError) as raised:
            vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    finally:
        root.chmod(0o755)

    assert str(raised.value) == "The note couldn't be written to the vault: Permission denied."


# Finding a book again (US3, research.md R8).


def save_brief(library, vault, book, chapter=1):
    return vault.save_summary(library.summarizer.summarize(book.book_id, chapter, "brief"))


def test_a_book_whose_folder_was_renamed_or_moved_is_found_by_its_checksum(library, vault, root, book):
    save_brief(library, vault, book)
    (root / "one").rename(root / "My book")

    assert save_brief(library, vault, book, 2).path == "My book/Summaries/02 Two.md"

    (root / "Library").mkdir()
    (root / "My book").rename(root / "Library" / "My book")

    assert save_brief(library, vault, book, 2).path == "Library/My book/Summaries/02 Two.md"
    assert not (root / "one").exists()


def test_a_book_added_again_under_a_new_id_keeps_its_folder_its_summaries_and_its_questions_file(
    library, vault, root, book, tmp_path
):
    save_brief(library, vault, book)
    vault.save_answer(ask(vault, RetrievalFilters((book.book_id,))), RetrievalFilters((book.book_id,)))
    library.books.remove_book(book.book_id, book.book_id)
    again = library.add(tmp_path / "uploads")
    assert again.book_id != book.book_id and again.checksum == book.checksum

    filters = RetrievalFilters((again.book_id,))
    assert save_brief(library, vault, again).replaced
    assert vault.save_answer(ask(vault, filters), filters).path == QUESTIONS
    assert set(files(root)) == {"one/one.md", SUMMARY, QUESTIONS} and len(entries(root, QUESTIONS)) == 2


def test_a_books_questions_file_moved_to_the_vaults_top_becomes_the_vaults(library, vault, root, book):
    filters = RetrievalFilters((book.book_id,))
    vault.save_answer(ask(vault, filters), filters)
    (root / QUESTIONS).rename(root / "Moved.md")
    nothing = dataclasses.replace(ask(vault), citations=())

    assert vault.save_answer(nothing, RetrievalFilters()).path == "Moved.md"
    assert vault.save_answer(ask(vault, filters), filters).path == QUESTIONS
    (root / LIBRARY_QUESTIONS).write_bytes((root / "Moved.md").read_bytes())
    before = files(root)

    with pytest.raises(VaultError) as raised:
        vault.save_answer(nothing, RetrievalFilters())

    assert str(raised.value) == (
        f"Two questions files of the vault are in the vault: Moved.md and {LIBRARY_QUESTIONS}. Keep one, and save "
        "again."
    )
    assert files(root) == before


def test_a_card_the_owner_wrote_in_stays_byte_for_byte_after_later_saves(library, vault, root, book):
    save_brief(library, vault, book)
    card = root / "one" / "one.md"
    card.write_bytes(card.read_bytes() + b"\nWhy I read it: the dual revolution.\n")
    written = card.read_bytes()
    filters = RetrievalFilters((book.book_id,))

    save_brief(library, vault, book, 2)
    vault.save_answer(ask(vault, filters), filters)
    vault.save_answer(ask(vault), RetrievalFilters((book.book_id, book.book_id)))

    assert card.read_bytes() == written


def test_a_vault_of_the_first_layout_still_saves_and_its_old_notes_stay_as_they_were(library, vault, root, book):
    old = {
        "one/one.md": frontmatter({"book-rag": "book", "title": "one", "checksum": book.checksum})
        + "# one\n\n## Chapters\n\n- [[one/01 One/01 One|1. One]]\n",
        "one/01 One/01 One.md": frontmatter(
            {"book-rag": "chapter", "book": "[[one/one|one]]", "number": 1, "title": "One"}
        )
        + "# 1. One\n",
        "one/01 One/01 One - brief summary.md": frontmatter(
            {"book-rag": "summary", "book": "[[one/one|one]]", "chapter": "[[one/01 One/01 One|1. One]]"}
        )
        + "# A summary\n",
        "one/Questions/2026-12-11 2214 Where is the dog.md": frontmatter(
            {"book-rag": "answer", "question": "Where is the dog?", "books": ["[[one/one|one]]"]}
        )
        + "# Where is the dog?\n",
        "Questions/2026-12-11 2215 What.md": frontmatter({"book-rag": "answer", "question": "What?"}) + "# What?\n",
    }
    for path, text in old.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    before = files(root)
    filters = RetrievalFilters((book.book_id,), (1,))

    summary = save_brief(library, vault, book)
    answer = vault.save_answer(ask(vault, filters), filters)
    library_wide = vault.save_answer(dataclasses.replace(ask(vault), citations=()), RetrievalFilters())

    assert (summary.path, summary.replaced) == (SUMMARY, False)
    assert (answer.path, library_wide.path) == (QUESTIONS, LIBRARY_QUESTIONS)
    assert note(root, SUMMARY)[0]["book"] == "[[one/one|one]]"
    after = files(root)
    assert {path: after[path] for path in before} == before
    assert set(after) - set(before) == {SUMMARY, QUESTIONS, LIBRARY_QUESTIONS}


def lengthen(path: Path, character: str = "ç") -> None:
    """Make a note longer than a scan reads, the read cut inside a character, as a long summary or the
    owner's own writing in Portuguese can make it."""
    data = path.read_bytes()
    path.write_bytes(data + b"x" * (HEAD_LIMIT - len(data) - 1) + character.encode() * 50)


def test_a_summary_note_longer_than_a_scan_reads_is_still_the_one_replaced(library, vault, root, book):
    save_brief(library, vault, book)
    lengthen(root / SUMMARY)

    saved = save_brief(library, vault, book)

    assert saved.replaced and saved.path == SUMMARY
    assert set(files(root)) == {"one/one.md", SUMMARY}


def test_a_book_card_longer_than_a_scan_reads_keeps_its_folder(library, vault, root, book):
    save_brief(library, vault, book)
    lengthen(root / "one" / "one.md")

    assert save_brief(library, vault, book, 2).path == "one/Summaries/02 Two.md"
    assert {path.split("/")[0] for path in files(root)} == {"one"}


def test_a_book_card_in_obsidians_trash_doesnt_count(library, vault, root, book):
    save_brief(library, vault, book)
    (root / ".trash").mkdir()
    (root / "one").rename(root / ".trash" / "one")

    save_brief(library, vault, book)

    assert (root / "one" / "one.md").is_file()


def test_a_deleted_book_card_leads_to_a_new_folder_and_leaves_the_old_one(library, vault, root, book):
    save_brief(library, vault, book)
    (root / "one" / "one.md").unlink()
    before = files(root)

    save_brief(library, vault, book)

    after = files(root)
    assert {name: after[name] for name in before} == before
    assert set(after) - set(before) == {"one (2)/one (2).md", "one (2)/Summaries/01 One.md"}


def test_two_books_with_one_title_get_their_own_folders(library, vault, root, book, tmp_path):
    other = library.books.add_book(upload(tmp_path / "uploads", "one.md", other_text("another")), "one.md")
    assert other.title == book.title

    save_brief(library, vault, book)
    save_brief(library, vault, other)

    assert note(root, "one/one.md")[0]["checksum"] == book.checksum
    assert note(root, "one (2)/one (2).md")[0]["checksum"] == other.checksum


def test_two_book_cards_of_one_book_refuse_the_save_naming_both(library, vault, root, book):
    save_brief(library, vault, book)
    shutil.copytree(root / "one", root / "Copy")
    before = files(root)

    with pytest.raises(VaultError) as raised:
        save_brief(library, vault, book)

    assert str(raised.value) == (
        "Two book cards in the vault are the same book: Copy/one.md and one/one.md. Keep one, and save again."
    )
    assert files(root) == before


def saving_at_once(*saves):
    """Run the saves in threads at once, and return what each gave, in order, raising what any raised."""
    results, errors = [None] * len(saves), []

    def run(index, save):
        try:
            results[index] = save()
        except Exception as error:  # noqa: BLE001 - raised again below, in the test's thread
            errors.append(error)

    threads = [threading.Thread(target=run, args=(index, save)) for index, save in enumerate(saves)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    if errors:
        raise errors[0]
    return results


def test_two_saves_of_one_chapter_at_once_wait_for_each_other_and_leave_one_folder_and_one_summary(library, root, book):
    ours, theirs = service_over(library, root), service_over(library, root)
    first = library.summarizer.summarize(book.book_id, 1, "brief")
    second = library.summarizer.summarize(book.book_id, 1, "brief")

    saved = saving_at_once(lambda: ours.save_summary(first), lambda: theirs.save_summary(second))

    notes = VaultFolder(root).scan()
    assert {path.split("/")[0] for path in files(root)} == {"one"}
    assert [note.properties["book-rag"] for note in notes].count("book") == 1
    assert [note.properties["book-rag"] for note in notes].count("summary") == 1
    assert sorted(result.replaced for result in saved) == [False, True]


def test_a_folder_the_owner_makes_meanwhile_under_the_books_name_is_left_alone(library, vault, root, book, monkeypatch):
    real = VaultFolder.new_folder

    def owner_makes_it_first(self, path):
        monkeypatch.setattr(VaultFolder, "new_folder", real)
        (root / path.as_posix()).mkdir()
        return real(self, path)

    monkeypatch.setattr(VaultFolder, "new_folder", owner_makes_it_first)
    save_brief(library, vault, book)

    assert not any((root / "one").iterdir())
    assert note(root, "one (2)/one (2).md")[0]["checksum"] == book.checksum

"""Saving answers and summaries to the Obsidian vault: names, filing, replacing, and finding a book again
(specs/016-obsidian-vault)."""

import dataclasses
import hashlib
import os
import re
import shutil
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
    Place,
    VaultService,
    answer_name,
    chapter_name,
    file_answer,
    frontmatter,
    note_name,
    summary_name,
)
from app.storage.vault import HEAD_LIMIT, VaultFolder, read_properties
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


def test_a_chapters_name_is_its_padded_number_and_its_title():
    assert chapter_name(2, "The dual revolution", 2) == "02 The dual revolution"
    assert chapter_name(7, "Seven", 3) == "007 Seven"
    assert chapter_name(3, None, 2) == "03"
    assert chapter_name(4, "///", 2) == "04"


def test_a_summarys_name_is_its_chapter_and_its_type_even_when_the_chapter_is_long():
    assert summary_name("02 Two", "standard") == "02 Two - standard summary"
    long = summary_name("02 " + "word " * 30, "standard")
    assert long.endswith(" - standard summary") and len(long) <= NAME_ROOM


def test_an_answers_name_is_the_minute_it_was_saved_and_the_questions_first_words():
    question = "What is the  dual revolution, and who named it first? Really"

    assert answer_name(SAVED, question) == "2026-12-11 2214 What is the dual revolution, and who named"
    assert answer_name(SAVED, "??? ###") == "2026-12-11 2214 Question"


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


# Filing an answer (data-model.md, Filing an answer; FR-014).


def cite(number, book_id="b1", chapter=1):
    return Citation(number, f"c{number}", book_id, f"Title {book_id}", chapter, f"Chapter {chapter}", None, "...")


@pytest.mark.parametrize(
    ("filters", "citations", "place"),
    [
        # 1: one book and one chapter asked, whatever is cited.
        (RetrievalFilters(("b1",), (3,)), [cite(1, "b1", 1), cite(2, "b1", 2)], Place("b1", 3)),
        (RetrievalFilters(("b1",), (3,)), [], Place("b1", 3)),
        # 2: the citations point to one chapter.
        (RetrievalFilters(), [cite(1, "b1", 2), cite(2, "b1", 2)], Place("b1", 2)),
        (RetrievalFilters(("b1",), (1, 2)), [cite(1, "b1", 2)], Place("b1", 2)),
        # 3: to one book.
        (RetrievalFilters(), [cite(1, "b1", 1), cite(2, "b1", 2)], Place("b1")),
        # 4: to several books.
        (RetrievalFilters(("b1", "b2")), [cite(1, "b1", 1), cite(2, "b2", 1)], Place()),
        # 5: nothing cited.
        (RetrievalFilters(("b1",)), [], Place("b1")),
        (RetrievalFilters(("b1", "b2")), [], Place()),
        (RetrievalFilters(), [], Place()),
    ],
)
def test_an_answer_is_filed_by_the_first_rule_that_applies(filters, citations, place):
    assert file_answer(filters, citations) == place


# Saving, over a real library with fake models.


@pytest.fixture
def library(settings, tmp_path):
    return Library(settings, tmp_path / "data")


@pytest.fixture
def root(tmp_path) -> Path:
    root = tmp_path / "vault"
    root.mkdir()
    return root


def service_over(library, root, clock=lambda: SAVED):
    questions = QuestionAnsweringService(
        library.settings, library.retrieval, ModelChoices.local_only(FakeLLM(["An answer about the dog [1]."]))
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


def skeleton(title="one"):
    return {
        f"{title}/{title}.md",
        f"{title}/01 One/01 One.md",
        f"{title}/02 Two/02 Two.md",
    }


def test_without_a_vault_every_save_is_refused_saying_how_to_set_it(library, book):
    service = VaultService.off()

    assert not service.enabled
    for save in (lambda: service.require(), lambda: service.save_summary(None)):
        with pytest.raises(VaultError) as raised:
            save()
        assert str(raised.value) == NOT_SET == "The vault isn't set: set OBSIDIAN_VAULT in .env and run make up."


def test_the_first_save_of_a_summary_makes_the_books_folder_its_notes_and_the_summary(library, vault, root, book):
    summary = library.summarizer.summarize(book.book_id, 1, "brief")

    saved = vault.save_summary(summary)

    path = "one/01 One/01 One - brief summary.md"
    assert saved.path == path and not saved.replaced and saved.message == f"Saved to the vault: {path}"
    assert set(files(root)) == skeleton() | {path}
    properties, body = note(root, path)
    assert properties == {
        "book-rag": "summary",
        "book": "[[one/one|one]]",
        "chapter": "[[one/01 One/01 One|1. One]]",
        "summary-type": "brief",
        "models": ["fake-llm"],
        "saved": SAVED,
        "statements": summary.statements,
        "uncited": summary.statements_without_source,
    }
    assert body == library.summarizer.summary_file(summary).text


def test_the_book_and_chapter_notes_carry_their_properties_and_link_each_other(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))

    book_properties, book_body = note(root, "one/one.md")
    assert book_properties == {"book-rag": "book", "title": "one", "language": "en", "checksum": book.checksum}
    assert book_body == "# one\n\n## Chapters\n\n- [[one/01 One/01 One|1. One]]\n- [[one/02 Two/02 Two|2. Two]]\n"
    chapter_properties, chapter_body = note(root, "one/02 Two/02 Two.md")
    assert chapter_properties == {"book-rag": "chapter", "book": "[[one/one|one]]", "number": 2, "title": "Two"}
    assert chapter_body == "# 2. Two\n\nA chapter of [[one/one|one]].\n"


def test_every_link_points_to_a_note_the_app_wrote(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    vault.save_answer(library_answer(library, vault), RetrievalFilters())

    for path in root.rglob("*.md"):
        for target in re.findall(r"\[\[([^|\]]+)", path.read_text(encoding="utf-8")):
            assert (root / f"{target}.md").is_file(), (path, target)


def test_a_summary_replaces_only_the_note_of_its_type_and_leaves_every_other_note_as_it_was(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "standard"))
    chapter = root / "one" / "01 One" / "01 One.md"
    chapter.write_text(chapter.read_text(encoding="utf-8") + "\nMy own thoughts.\n", encoding="utf-8")
    (root / "one" / "01 One" / "Mine.md").write_text("my note\n", encoding="utf-8")
    before = files(root)
    library.llm.replies = ["## Again\nA second summary with enough words to look up."]

    saved = vault.save_summary(library.summarizer.summarize(book.book_id, 1, "standard", language="pt"))

    path = "one/01 One/01 One - standard summary.md"
    assert saved.replaced and saved.message == f"Replaced the standard summary in the vault: {path}"
    after = files(root)
    assert set(after) == set(before) and after[path] != before[path]
    assert {name: digest for name, digest in after.items() if name != path} == {
        name: digest for name, digest in before.items() if name != path
    }
    properties, body = note(root, path)
    assert properties["language"] == "pt" and "A second summary" in body


def test_a_summary_note_the_owner_renamed_is_still_the_one_replaced(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    folder = root / "one" / "01 One"
    (folder / "01 One - brief summary.md").rename(folder / "What the chapter says.md")

    saved = vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))

    assert saved.replaced and saved.path == "one/01 One/What the chapter says.md"
    assert sorted(path.name for path in folder.iterdir()) == ["01 One.md", "What the chapter says.md"]


def test_a_note_of_the_owners_with_the_summarys_name_is_never_replaced(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 2, "brief"))
    mine = root / "one" / "01 One" / "01 One - brief summary.md"
    mine.parent.mkdir(exist_ok=True)
    mine.write_text("my own note\n", encoding="utf-8")

    saved = vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))

    assert saved.path == "one/01 One/01 One - brief summary (2).md" and not saved.replaced
    assert mine.read_text(encoding="utf-8") == "my own note\n"


def test_two_summaries_of_one_type_refuse_the_save_naming_both_and_writing_nothing(library, vault, root, book):
    vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))
    folder = root / "one" / "01 One"
    shutil.copy(folder / "01 One - brief summary.md", folder / "Copy.md")
    before = files(root)

    with pytest.raises(VaultError) as raised:
        vault.save_summary(library.summarizer.summarize(book.book_id, 1, "brief"))

    assert str(raised.value) == (
        "Two brief summaries of chapter 1 are in the vault: one/01 One/01 One - brief summary.md and "
        "one/01 One/Copy.md. Keep one, and save again."
    )
    assert files(root) == before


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

    properties, body = note(root, "one/01 One/01 One - brief summary.md")
    assert properties["models"] == ["claude-x", "gemini-z"] and properties["synthesizer"] == "claude-x"
    assert (
        body == EnsembleSummarizer(library.settings, library.summarizer, PanelChoices.off()).summary_file(summary).text
    )


def test_an_ensembles_summary_written_by_the_local_model_alone_names_it_without_a_synthesizer(
    library, vault, root, book
):
    vault.save_summary(ensemble_summary(library, book, EnsembleOutcome.LOCAL_ALONE))

    properties, _ = note(root, "one/01 One/01 One - brief summary.md")
    assert properties["models"] == ["fake-llm"] and "synthesizer" not in properties


def test_an_ensembles_summary_whose_synthesizer_failed_is_refused(library, vault, root, book):
    with pytest.raises(VaultError) as raised:
        vault.save_summary(ensemble_summary(library, book, EnsembleOutcome.SYNTHESIZER_FAILED, final=False))

    assert str(raised.value) == NO_SUMMARY and files(root) == {}


# Answers.


def library_answer(library, vault, question="What does the fox do?"):
    return vault._questions.answer(question, RetrievalFilters())


def chapter_citation(number, book, chapter, title):
    return Citation(number, f"c{number}", book.book_id, book.title, chapter, title, None, "...")


def test_an_answer_becomes_a_new_note_with_its_properties_and_the_downloads_text(library, vault, root, book):
    answer = library_answer(library, vault)
    answer = dataclasses.replace(answer, citations=(chapter_citation(1, book, 2, "Two"),))

    saved = vault.save_answer(answer, RetrievalFilters(), language="pt")

    path = "one/02 Two/2026-12-11 2214 What does the fox do.md"
    assert saved == dataclasses.replace(saved, path=path, replaced=False, message=f"Saved to the vault: {path}")
    properties, body = note(root, path)
    assert properties == {
        "book-rag": "answer",
        "question": "What does the fox do?",
        "books": ["[[one/one|one]]"],
        "chapters": ["[[one/02 Two/02 Two|2. Two]]"],
        "models": ["fake-llm"],
        "language": "pt",
        "saved": SAVED,
        "abstained": False,
    }
    assert body == vault._questions.answer_file(answer).text
    for number in re.findall(r"\[(\d+)\]", body.split("## Sources")[0]):
        assert f"- [{number}] " in body


def test_an_answer_note_says_which_numbers_it_cites_no_passage_has(library, vault, root, book):
    answer = dataclasses.replace(
        library_answer(library, vault),
        text="An answer about the dog [1][6].",
        citations=(chapter_citation(1, book, 2, "Two"),),
        invented_citations=(6,),
    )

    saved = vault.save_answer(answer, RetrievalFilters())

    _, body = note(root, saved.path)
    assert body == vault._questions.answer_file(answer).text
    assert "\n\n⚠️ The model cited sources that don't exist: 6.\n\n---\n\n" in body


def test_answers_are_filed_by_their_filters_and_citations(library, vault, root, book, tmp_path):
    second = add(library, tmp_path, "two.md")
    answer = library_answer(library, vault)
    one, two = chapter_citation(1, book, 1, "One"), chapter_citation(2, book, 2, "Two")
    other = chapter_citation(3, second, 1, "One")
    cases = [
        (RetrievalFilters((book.book_id,), (2,)), (one,), "one/02 Two"),
        (RetrievalFilters(), (one,), "one/01 One"),
        (RetrievalFilters(), (one, two), "one/Questions"),
        (RetrievalFilters(), (one, other), "Questions"),
        (RetrievalFilters((second.book_id,)), (), "two/Questions"),
        (RetrievalFilters(), (), "Questions"),
    ]

    for count, (filters, citations, folder) in enumerate(cases):
        saved = vault.save_answer(
            dataclasses.replace(answer, question=f"Question {count}", citations=citations), filters
        )

        assert saved.path == f"{folder}/2026-12-11 2214 Question {count}.md"


def test_an_answer_citing_two_books_makes_both_books_folders(library, vault, root, book, tmp_path):
    second = add(library, tmp_path, "two.md")
    answer = library_answer(library, vault)
    citations = (chapter_citation(1, book, 1, "One"), chapter_citation(2, second, 2, "Two"))

    vault.save_answer(dataclasses.replace(answer, citations=citations), RetrievalFilters())

    assert skeleton("one") | skeleton("two") <= set(files(root))
    properties, _ = note(root, "Questions/2026-12-11 2214 What does the fox do.md")
    assert properties["books"] == ["[[one/one|one]]", "[[two/two|two]]"]
    assert properties["chapters"] == ["[[one/01 One/01 One|1. One]]", "[[two/02 Two/02 Two|2. Two]]"]


def test_an_abstention_is_saved_as_one_in_its_books_questions(library, vault, root, book):
    answer = dataclasses.replace(library_answer(library, vault), citations=(), insufficient_evidence=True)

    saved = vault.save_answer(answer, RetrievalFilters((book.book_id,)))

    properties, _ = note(root, saved.path)
    assert saved.path.startswith("one/Questions/") and properties["abstained"] is True
    assert properties["chapters"] == [] and properties["books"] == ["[[one/one|one]]"]


def test_two_answers_saved_in_one_minute_get_two_notes(library, vault, root, book):
    answer = library_answer(library, vault)

    first = vault.save_answer(answer, RetrievalFilters())
    second = vault.save_answer(answer, RetrievalFilters())

    assert second.path == first.path.removesuffix(".md") + " (2).md"
    assert (root / first.path).is_file() and (root / second.path).is_file()


def test_a_book_titled_questions_never_takes_the_vaults_questions_folder(library, vault, root, tmp_path):
    book = add(library, tmp_path, "questions.md")
    answer = library_answer(library, vault)
    answer = dataclasses.replace(answer, citations=(chapter_citation(1, book, 1, "One"),))

    vault.save_answer(answer, RetrievalFilters())
    vault.save_answer(dataclasses.replace(answer, citations=()), RetrievalFilters())

    assert {path.split("/")[0] for path in files(root)} == {"questions (2)", "Questions"}


def test_an_answer_no_model_wrote_is_refused(library, vault, root, book):
    answer = dataclasses.replace(library_answer(library, vault), generation=None)

    with pytest.raises(VaultError) as raised:
        vault.save_answer(answer, RetrievalFilters())

    assert str(raised.value) == NO_ANSWER and files(root) == {}


def test_an_ensembles_answer_names_its_members_and_synthesizer_or_is_refused_without_a_final_one(
    library, vault, root, book
):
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

    saved = vault.save_answer(ensemble, RetrievalFilters())

    properties, body = note(root, saved.path)
    assert properties["models"] == ["claude-x", "gpt-y"] and properties["synthesizer"] == "gpt-y"
    assert body == vault._ensemble_answers.answer_file(ensemble).text
    failed = dataclasses.replace(ensemble, outcome=EnsembleOutcome.SYNTHESIZER_FAILED, final=None)
    with pytest.raises(VaultError, match=re.escape(NO_ANSWER)):
        vault.save_answer(failed, RetrievalFilters())


def test_an_answer_citing_a_book_no_longer_in_the_library_is_refused(library, vault, root, book):
    gone = dataclasses.replace(chapter_citation(1, book, 1, "One"), book_id="book_999", book_title="Gone")
    answer = dataclasses.replace(library_answer(library, vault), citations=(gone,))

    with pytest.raises(VaultError) as raised:
        vault.save_answer(answer, RetrievalFilters())

    assert str(raised.value) == (
        "Gone is no longer in the library, so its notes can't be filed. Ask again once it's added back."
    )
    assert files(root) == {}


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

    assert save_brief(library, vault, book, 2).path == "My book/02 Two/02 Two - brief summary.md"

    (root / "Library").mkdir()
    (root / "My book").rename(root / "Library" / "My book")

    assert save_brief(library, vault, book, 2).path == "Library/My book/02 Two/02 Two - brief summary.md"
    assert not (root / "one").exists()


def test_a_book_added_again_under_a_new_id_keeps_its_folder(library, vault, root, book, tmp_path):
    save_brief(library, vault, book)
    library.books.remove_book(book.book_id, book.book_id)
    again = library.add(tmp_path / "uploads")
    assert again.book_id != book.book_id and again.checksum == book.checksum

    assert save_brief(library, vault, again, 2).path == "one/02 Two/02 Two - brief summary.md"
    assert {path.split("/")[0] for path in files(root)} == {"one"}


def lengthen(path: Path, character: str = "ç") -> None:
    """Make a note longer than a scan reads, the read cut inside a character, as a long summary or the
    owner's own writing in Portuguese can make it."""
    data = path.read_bytes()
    path.write_bytes(data + b"x" * (HEAD_LIMIT - len(data) - 1) + character.encode() * 50)


def test_a_summary_note_longer_than_a_scan_reads_is_still_the_one_replaced(library, vault, root, book):
    save_brief(library, vault, book)
    folder = root / "one" / "01 One"
    lengthen(folder / "01 One - brief summary.md")

    saved = save_brief(library, vault, book)

    assert saved.replaced and saved.path == "one/01 One/01 One - brief summary.md"
    assert sorted(path.name for path in folder.iterdir()) == ["01 One - brief summary.md", "01 One.md"]


def test_a_book_note_longer_than_a_scan_reads_keeps_its_folder(library, vault, root, book):
    save_brief(library, vault, book)
    lengthen(root / "one" / "one.md")

    assert save_brief(library, vault, book, 2).path == "one/02 Two/02 Two - brief summary.md"
    assert {path.split("/")[0] for path in files(root)} == {"one"}


def test_a_book_note_in_obsidians_trash_doesnt_count(library, vault, root, book):
    save_brief(library, vault, book)
    (root / ".trash").mkdir()
    (root / "one").rename(root / ".trash" / "one")

    save_brief(library, vault, book)

    assert (root / "one" / "one.md").is_file()


def test_a_deleted_book_note_leads_to_a_new_folder_and_leaves_the_old_one(library, vault, root, book):
    save_brief(library, vault, book)
    (root / "one" / "one.md").unlink()
    before = files(root)

    save_brief(library, vault, book)

    after = files(root)
    assert {name: after[name] for name in before} == before
    assert skeleton("one (2)") <= set(after) and "one (2)/01 One/01 One - brief summary.md" in after


def test_two_books_with_one_title_get_their_own_folders(library, vault, root, book, tmp_path):
    other = library.books.add_book(upload(tmp_path / "uploads", "one.md", other_text("another")), "one.md")
    assert other.title == book.title

    save_brief(library, vault, book)
    save_brief(library, vault, other)

    assert note(root, "one/one.md")[0]["checksum"] == book.checksum
    assert note(root, "one (2)/one (2).md")[0]["checksum"] == other.checksum


def test_two_book_notes_of_one_book_refuse_the_save_naming_both(library, vault, root, book):
    save_brief(library, vault, book)
    shutil.copytree(root / "one", root / "Copy")
    before = files(root)

    with pytest.raises(VaultError) as raised:
        save_brief(library, vault, book)

    assert str(raised.value) == (
        "Two book notes in the vault are the same book: Copy/one.md and one/one.md. Keep one, and save again."
    )
    assert files(root) == before


def test_a_chapter_note_the_owner_deleted_is_made_again_in_its_folder(library, vault, root, book):
    save_brief(library, vault, book)
    (root / "one" / "01 One" / "01 One.md").unlink()

    save_brief(library, vault, book)

    assert note(root, "one/01 One/01 One.md")[0]["number"] == 1
    assert sorted(path.name for path in (root / "one").iterdir()) == ["01 One", "02 Two", "one.md"]


def test_a_chapter_folder_the_owner_renamed_is_found_by_its_notes_number(library, vault, root, book):
    save_brief(library, vault, book)
    (root / "one" / "01 One").rename(root / "one" / "Beginning")

    saved = save_brief(library, vault, book)

    assert saved.replaced and saved.path == "one/Beginning/01 One - brief summary.md"
    assert not (root / "one" / "01 One").exists()


def test_a_books_folder_another_process_claims_first_is_found_on_the_scan_that_follows(
    library, root, book, monkeypatch
):
    ours, theirs = service_over(library, root), service_over(library, root)
    real = VaultFolder.new_folder

    def claimed_first(self, path):
        monkeypatch.setattr(VaultFolder, "new_folder", real)
        save_brief(library, theirs, book, 2)
        return real(self, path)

    monkeypatch.setattr(VaultFolder, "new_folder", claimed_first)
    saved = save_brief(library, ours, book)

    assert saved.path == "one/01 One/01 One - brief summary.md"
    assert {path.split("/")[0] for path in files(root)} == {"one"}


def test_a_chapter_note_another_process_writes_first_is_found_on_the_scan_that_follows(
    library, root, book, monkeypatch
):
    ours, theirs = service_over(library, root), service_over(library, root)
    save_brief(library, ours, book)
    (root / "one" / "02 Two" / "02 Two.md").unlink()
    real = VaultFolder.create

    def written_first(self, path, text):
        if path.name == "02 Two.md":
            monkeypatch.setattr(VaultFolder, "create", real)
            save_brief(library, theirs, book)
        return real(self, path, text)

    monkeypatch.setattr(VaultFolder, "create", written_first)
    save_brief(library, ours, book, 2)

    assert sorted(path.name for path in (root / "one" / "02 Two").iterdir()) == [
        "02 Two - brief summary.md",
        "02 Two.md",
    ]


def test_a_summary_another_process_saves_first_is_replaced_on_the_scan_that_follows(library, root, book, monkeypatch):
    ours, theirs = service_over(library, root), service_over(library, root)
    save_brief(library, ours, book, 2)
    library.llm.replies = ["## Ours\nOur summary of the chapter, with enough words to look up."]
    summary = library.summarizer.summarize(book.book_id, 1, "brief")
    real = VaultFolder.create

    def saved_first(self, path, text):
        if path.name == "01 One - brief summary.md":
            monkeypatch.setattr(VaultFolder, "create", real)
            library.llm.replies = ["## Theirs\nTheir summary of the chapter, with enough words to look up."]
            save_brief(library, theirs, book)
        return real(self, path, text)

    monkeypatch.setattr(VaultFolder, "create", saved_first)
    saved = ours.save_summary(summary)

    path = "one/01 One/01 One - brief summary.md"
    assert saved.replaced and saved.message == f"Replaced the brief summary in the vault: {path}"
    assert sorted(path.name for path in (root / "one" / "01 One").iterdir()) == [
        "01 One - brief summary.md",
        "01 One.md",
    ]
    assert "Our summary" in note(root, path)[1]


def test_a_note_of_the_owners_with_a_chapter_notes_name_is_left_alone(library, vault, root, book):
    mine = root / "one" / "02 Two" / "02 Two.md"
    save_brief(library, vault, book)
    mine.unlink()
    mine.write_text("my own note about chapter two\n", encoding="utf-8")

    save_brief(library, vault, book, 2)

    assert mine.read_text(encoding="utf-8") == "my own note about chapter two\n"
    assert note(root, "one/02 Two/02 Two (2).md")[0]["number"] == 2

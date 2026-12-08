"""Saving a summary is a change to the library: under its lock, in its journal, and finished or undone
by recovery when a process dies midway (.specify/bugs/summaries-journal).

As in test_recovery, a BaseException stands in for the process dying, and a new Library on the same
data is the restarted process, or another one running beside it.
"""

import json
from pathlib import Path

import pytest

from app.errors import GenerationError, LibraryBusyError
from app.services.reset_service import CONFIRM_RESET_EVERYTHING
from tests.library import Library, other_text, trace_journal, upload

NAME = "chapter_01_brief"
OLD, NEW = "## Old\nThe summary saved first.", "## New\nThe summary saved again."


class ProcessDied(BaseException):
    pass


@pytest.fixture
def library(settings, tmp_path):
    return Library(settings, tmp_path / "data")


def other_process(library):
    return Library(library.settings, library.root)


def folder(library, book_id):
    return library.root / "summaries" / book_id


def saved(library, book_id):
    """The summary's text and its record's "text" key, and every file in the book's folder."""
    directory = folder(library, book_id)
    files = sorted(path.name for path in directory.iterdir()) if directory.exists() else []
    if f"{NAME}.md" not in files:
        return None, files
    record = json.loads((directory / f"{NAME}.json").read_text(encoding="utf-8"))
    return ((directory / f"{NAME}.md").read_text(encoding="utf-8"), record["text"]), files


def die_after_file_operations(monkeypatch, count):
    """Let a save's first `count` file operations happen, then die. A save makes four: it writes the
    record, then the text, beside their places, then moves the record in, then the text."""
    done = []
    for name in ("write_text", "replace"):
        real = getattr(Path, name)

        def operation(self, *args, _real=real, **kwargs):
            result = _real(self, *args, **kwargs)
            done.append(self.name)
            if len(done) == count:
                raise ProcessDied
            return result

        monkeypatch.setattr(Path, name, operation)


# The save, cut short at each step


@pytest.mark.parametrize(
    ("operations", "left"),
    [(1, (OLD, "old")), (2, (OLD, "old")), (3, (NEW, "new")), (4, (NEW, "new"))],
    ids=["record written", "text written", "record moved in", "text moved in"],
)
def test_a_save_cut_short_is_finished_or_undone_never_mixed(library, tmp_path, monkeypatch, operations, left):
    book = library.add(tmp_path)
    library.summary_store.save(book.book_id, NAME, OLD, {"text": "old"})
    die_after_file_operations(monkeypatch, operations)
    with pytest.raises(ProcessDied):
        library.summary_store.save(book.book_id, NAME, NEW, {"text": "new"})
    monkeypatch.undo()

    restarted = other_process(library)

    assert restarted.library.recover() == [f"save_summary {book.book_id}"]
    assert saved(restarted, book.book_id) == (left, [f"{NAME}.json", f"{NAME}.md"])
    assert restarted.catalog.open_operations() == []


def test_a_first_save_cut_short_before_its_files_moved_in_leaves_nothing(library, tmp_path, monkeypatch):
    book = library.add(tmp_path)
    die_after_file_operations(monkeypatch, 2)
    with pytest.raises(ProcessDied):
        library.summary_store.save(book.book_id, NAME, NEW, {"text": "new"})
    monkeypatch.undo()

    restarted = other_process(library)
    restarted.library.recover()

    assert saved(restarted, book.book_id) == (None, [])
    assert restarted.summary_documents.saved() == []


# summarize --save holds the library while the summary is made


def test_a_save_is_journaled(library, tmp_path):
    book = library.add(tmp_path)
    journal = trace_journal(library)

    summary, path = library.saved_summaries.summarize_and_save(book.book_id, 1, "brief")

    assert journal == [("begin", "save_summary", book.book_id, {"name": NAME}), ("end",)]
    assert path.endswith(f"{book.book_id}/{NAME}.md")
    assert Path(path).read_text(encoding="utf-8") == summary.text


def test_no_book_can_be_removed_replaced_or_reset_while_a_summary_to_save_is_made(library, tmp_path, monkeypatch):
    book = library.add(tmp_path)
    other = other_process(library)
    replacement = upload(tmp_path, "new.md", other_text("new"))
    attempts = {
        "remove": lambda: other.books.remove_book(book.book_id, confirmation=book.book_id),
        "replace": lambda: other.books.replace_book(book.book_id, replacement, "new.md"),
        "reset": lambda: other.resets.reset_everything(CONFIRM_RESET_EVERYTHING),
    }
    refused = []
    summarize = library.summarizer.summarize

    def summarize_while_others_try(*args, **kwargs):
        for name, attempt in attempts.items():
            with pytest.raises(LibraryBusyError):
                attempt()
            refused.append(name)
        return summarize(*args, **kwargs)

    monkeypatch.setattr(library.summarizer, "summarize", summarize_while_others_try)

    library.saved_summaries.summarize_and_save(book.book_id, 1, "brief")

    assert refused == ["remove", "replace", "reset"]
    record = json.loads((folder(library, book.book_id) / f"{NAME}.json").read_text(encoding="utf-8"))
    assert record["book_title"] == library.catalog.get(book.book_id).title
    assert library.catalog.get(book.book_id).revision == book.revision


def test_a_busy_library_refuses_a_save_before_any_model_is_called(library, tmp_path):
    book = library.add(tmp_path)
    calls = len(library.llm.calls)

    with other_process(library).guard.exclusive(), pytest.raises(LibraryBusyError):
        library.saved_summaries.summarize_and_save(book.book_id, 1, "brief")

    assert len(library.llm.calls) == calls
    assert library.summary_documents.saved() == []


def test_a_summary_that_fails_saves_nothing_and_leaves_the_journal_closed(library, tmp_path, monkeypatch):
    book = library.add(tmp_path)

    def fail(*args, **kwargs):
        raise GenerationError("The model finished without an answer.")

    monkeypatch.setattr(library.summarizer, "summarize", fail)

    with pytest.raises(GenerationError):
        library.saved_summaries.summarize_and_save(book.book_id, 1, "brief")

    assert library.summary_documents.saved() == []
    assert library.catalog.open_operations() == []
    other_process(library).books.remove_book(book.book_id, confirmation=book.book_id)  # the lock is free again


# reindex-all --regenerate-summaries


def test_regeneration_journals_each_save_of_its_own(library, tmp_path):
    book = library.add(tmp_path)
    library.summarizer.save(library.summarizer.summarize(book.book_id, 1, "brief"))
    library.summarizer.save(library.summarizer.summarize(book.book_id, 2, "brief"))
    journal = trace_journal(library)

    report = library.library.reindex_all(regenerate_summaries=True)

    assert report.summaries_regenerated == 2
    assert [entry[:2] for entry in journal] == [
        ("begin", "reindex_all"),
        ("end",),
        ("begin", "save_summary"),
        ("end",),
        ("begin", "save_summary"),
        ("end",),
    ]


def test_a_summary_whose_record_cant_be_read_is_reported_and_the_others_written_again(library, tmp_path):
    book = library.add(tmp_path)
    library.summarizer.save(library.summarizer.summarize(book.book_id, 1, "brief"))
    library.summarizer.save(library.summarizer.summarize(book.book_id, 2, "brief"))
    (folder(library, book.book_id) / f"{NAME}.json").unlink()  # as a save before this fix could leave it

    report = library.library.reindex_all(regenerate_summaries=True)

    assert report.index_version == 2
    assert report.summaries_regenerated == 1
    [failure] = report.summaries_failed
    assert failure.startswith(f"{book.book_id}, {NAME}: its record can't be read (")

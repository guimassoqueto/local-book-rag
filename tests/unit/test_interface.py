import dataclasses
import json
import re
import threading
import time
from datetime import datetime

import gradio as gr
import pytest

from app.config.settings import EnsembleSettings, EnvironmentSettings
from app.container import Container
from app.errors import BookNotFoundError, ModelFailedError, ServiceUnavailableError
from app.generation.base import FINISHED_BY_LENGTH, Attempt, FailureReason, Generation, Message
from app.generation.choices import ModelChoices
from app.generation.citations import citation_for
from app.generation.ensemble import EnsembleOutcome, MemberOutcome, PanelChoices, create_panel_choices
from app.generation.ensemble_answers import EnsembleAnswer, EnsembleAnswering
from app.generation.ensemble_summaries import EnsembleSummarizer, EnsembleSummary, MemberSummary
from app.generation.factory import CloudSetup
from app.generation.prompts import NO_EVIDENCE_MARKER
from app.generation.question_answering import NOTHING_RETRIEVED, Answer, QuestionAnsweringService
from app.generation.summarization import ChapterSummarizer, ChapterSummary
from app.interface import formatting
from app.interface.common import follow, reports_errors
from app.interface.gradio_app import build_interface
from app.retrieval.base import Passage, RetrievalFilters
from app.retrieval.pipeline import RetrievalResult
from app.services.health_service import HealthService
from app.services.library_service import ReindexReport
from app.services.vault_service import VaultService
from app.storage.catalog import Book, BookStatus, IndexRecord
from app.storage.vault import VaultFolder
from app.utils.gpu import GpuStatus
from app.utils.ollama_runtime import LoadedModel
from app.utils.progress import Outcome, Progress, ProgressView, StageSpec, StageView
from tests.fakes import FakeCloud, FakeLLM, make_chunk, make_stats
from tests.library import Library, other_text, upload


def book(**overrides):
    values = {
        "book_id": "book_001",
        "title": "The Title",
        "author": None,
        "original_filename": "b.md",
        "original_path": "x",
        "checksum": "c",
        "format": "markdown",
        "language": "en",
        "chapter_count": 3,
        "chunk_count": 30,
        "embedding_model": "model",
        "index_version": 2,
        "status": BookStatus.INDEXED,
        "status_detail": None,
        "revision": 1,
        "created_at": "2026-11-06T10:20:30+00:00",
        "indexed_at": "2026-11-06T10:21:30+00:00",
    }
    return Book(**(values | overrides))


def passage(index=0, **scores):
    return Passage(make_chunk(f"Text of passage {index}.", index=index), **scores)


def answer(passages=None, citations=None, candidates=None, generation=True, **overrides):
    passages = passages if passages is not None else [passage(0, rerank_score=0.9)]
    retrieval = RetrievalResult("Q?", tuple(passages), tuple(candidates or passages), 0.5, 4.0)
    stats = make_stats(prompt_tokens=2000, completion_tokens=500)
    values = {
        "question": "Q?",
        "text": "An answer [1].",
        "citations": tuple(citations or [citation_for(1, passages[0].chunk)] if passages else ()),
        "invented_citations": (),
        "insufficient_evidence": False,
        "retrieval": retrieval,
        "passages": tuple(passages),
        "messages": (Message("system", "Be careful."), Message("user", "Passages")),
        "thinking": "",
        "generation": Generation("An answer [1].", "", stats) if generation else None,
        "total_seconds": 12.5,
        "model": "fake-llm",
        "provider": "ollama",
    }
    return Answer(**(values | overrides))


def summary(**overrides):
    values = {
        "book_id": "book_001",
        "book_title": "T",
        "chapter_number": 1,
        "chapter_title": "One",
        "summary_type": "brief",
        "language": None,
        "text": "Text.",
        "citations": (),
        "chunks_total": 10,
        "chunks_covered": 10,
        "strategy": "map_reduce",
        "statements": 12,
        "statements_without_source": 0,
        "steps": 4,
        "incomplete_steps": 0,
        "verification": None,
        "model": "m",
        "total_seconds": 30.0,
        "provider": "ollama",
    }
    return ChapterSummary(**(values | overrides))


def test_a_book_row_lines_up_with_the_columns():
    [row] = formatting.book_rows([book()])

    assert len(row) == len(formatting.BOOK_COLUMNS) == len(formatting.BOOK_COLUMN_WIDTHS)
    assert dict(zip(formatting.BOOK_COLUMNS, row, strict=True))["Status"] == "INDEXED"
    assert dict(zip(formatting.BOOK_COLUMNS, row, strict=True))["Index"] == "v2"
    assert dict(zip(formatting.BOOK_COLUMNS, row, strict=True))["Added"] == "2026-11-06 10:20"


def test_a_failed_book_says_why():
    [row] = formatting.book_rows([book(status=BookStatus.FAILED, status_detail="Ollama is down", indexed_at=None)])

    assert "Ollama is down" in row
    assert "FAILED" in row


def test_book_choices_show_the_title_and_return_the_id():
    assert formatting.book_choices([book()]) == [("book_001 · The Title", "book_001")]


def test_chapter_choices_can_offer_all_chapters():
    assert formatting.chapter_choices([(4, "Costs")]) == [("All chapters", formatting.ALL_CHAPTERS), ("Costs", 4)]
    assert formatting.chapter_choices([(4, "Costs")], include_all=False) == [("Costs", 4)]


def index(version=1):
    return IndexRecord(version, f"book_chunks_v{version}", "model", "d", 1024, "{}", "f", True, "now")


def test_the_index_status_warns_when_a_reindex_is_needed():
    assert formatting.index_status(None, False).startswith("No index")
    assert "⚠️" not in formatting.index_status(index(), False)
    assert "Reindex the library" in formatting.index_status(index(), True)


def test_sources_list_what_the_answer_cites():
    text = formatting.sources_markdown(answer())

    assert "- **[1]** Title, Chapter 1, Section" in text
    assert "p. " not in text


def test_an_answer_without_sources_is_flagged():
    assert "cites no source" in formatting.sources_markdown(answer(citations=[], text="Claim.", passages=[]))


def test_a_model_that_found_nothing_is_not_flagged_as_uncited():
    text = formatting.sources_markdown(answer(passages=[], insufficient_evidence=True))

    assert "found no answer" in text
    assert "cites no source" not in text


def test_invented_citations_are_flagged():
    assert "don't exist: 9" in formatting.sources_markdown(answer(invented_citations=(9,)))


def test_passages_show_the_original_text_and_what_was_cited():
    passages = [passage(0), passage(1)]
    text = formatting.passages_markdown(passages, [citation_for(1, passages[0].chunk)])

    assert "**[1]** Title, Chapter 1, Section · cited" in text
    assert "> Text of passage 0." in text
    assert "**[2]** Title, Chapter 1, Section\n" in text
    assert "p. " not in text


def test_timing_reports_the_inference():
    assert formatting.timing_markdown(answer()) == "Answered in **12.5 s** · 500 tokens at 2500 tokens/s"
    assert formatting.timing_markdown(answer(generation=False)) == "Answered in **12.5 s**"


def test_scores_show_every_stage_with_the_best_first():
    candidates = [passage(0, dense_score=0.5, rerank_score=0.2), passage(1, bm25_score=4.0, rerank_score=0.9)]

    rows = formatting.score_rows(answer(passages=candidates[1:], candidates=candidates))

    assert formatting.SCORE_COLUMNS == ["In context", "Chunk", "Chapter", "Dense", "BM25", "Fusion", "Reranker"]
    assert [row[1] for row in rows] == [candidates[1].chunk.chunk_id, candidates[0].chunk.chunk_id]
    assert all(len(row) == len(formatting.SCORE_COLUMNS) for row in rows)
    assert rows[0][0] == "[1]"
    assert rows[1][0] == ""
    assert rows[0][4] == "4.000"
    assert rows[0][3] == ""


def test_the_run_report_covers_what_the_spec_asks_for():
    text = formatting.run_markdown(answer(model="llm-model"), "embedding-model", "reranker-model")

    for expected in (
        "llm-model",
        "embedding-model",
        "reranker-model",
        "Candidates retrieved",
        "Prompt tokens | 2000",
        "Generated tokens | 500",
        "Time to first token",
        "Generation speed",
        "Total",
    ):
        assert expected in text


def test_gpu_memory_is_reported_when_available():
    gpu = GpuStatus("RTX", 13000, 16000)
    loaded = [LoadedModel("gpt-oss:20b", 12_700_000_000, 12_700_000_000, 8192)]

    text = formatting.gpu_markdown(gpu, loaded)

    assert "13000 of 16000 MiB" in text
    assert "100% on the GPU" in text
    assert "No GPU" in formatting.gpu_markdown(None, [])


def test_the_final_context_shows_each_message():
    assert formatting.prompt_text([Message("user", "Hello")]) == "=== user ===\nHello"


def test_a_clean_summary_report_has_no_warnings():
    text = formatting.summary_report(summary())

    assert "**10 of 10**" in text
    assert "⚠️" not in text


def test_a_summary_report_warns_about_what_went_wrong():
    text = formatting.summary_report(summary(chunks_covered=8, incomplete_steps=1, statements_without_source=1))

    assert "2 chunks cut off" in text
    assert "1 step hit" in text
    assert "1 statement resembling" in text


def test_errors_reach_the_user_with_their_message():
    @reports_errors
    def handler():
        raise BookNotFoundError("There is no book with ID book_999.")

    with pytest.raises(gr.Error, match="book_999"):
        handler()


def test_errors_during_streaming_reach_the_user_too():
    @reports_errors
    def handler():
        yield "first"
        raise BookNotFoundError("There is no book with ID book_999.")

    stream = handler()
    assert next(stream) == "first"
    with pytest.raises(gr.Error, match="book_999"):
        next(stream)


@pytest.fixture
def library(settings, tmp_path):
    return Library(settings, tmp_path / "data")


@pytest.fixture
def interface(library):
    return interface_on(library, ModelChoices.local_only(FakeLLM(["An answer about the dog [1]."])))


def vault_over(library, root, questions, summaries, panels=None):
    """The vault in `root`, saving as the container's would, with the time frozen; off without a root
    (specs/016-obsidian-vault)."""
    if root is None:
        return VaultService.off()
    panels = panels or PanelChoices.off()
    return VaultService(
        VaultFolder(root),
        library.catalog,
        summaries,
        EnsembleSummarizer(library.settings, summaries, panels),
        questions,
        EnsembleAnswering(library.settings, questions, panels),
        clock=lambda: VAULT_SAVED,
    )


def interface_on(library, models, summarizer=None, vault_root=None):
    """The whole interface, its questions going to the given models, and its summaries too if given,
    with the vault in `vault_root` if given."""
    questions = QuestionAnsweringService(library.settings, library.retrieval, models)
    summaries = summarizer or library.summarizer
    container = Container(
        settings=library.settings,
        environment=EnvironmentSettings(),
        runtime=library.runtime,
        health=HealthService(library.settings, library.runtime, library.server, library.indexes, models=models),
        indexes=library.indexes,
        books=library.books,
        library=library.library,
        resets=library.resets,
        retrieval=library.retrieval,
        questions=questions,
        summaries=summaries,
        models=models,
        vault=vault_over(library, vault_root, questions, summaries),
    )
    return build_interface(container)


def handler(interface, name):
    return next(fn.fn for fn in interface.fns.values() if fn.api_name == name)


def handler_name(fn):
    """The name of an event's Python function, or None for an event that runs JavaScript alone."""
    return getattr(fn.fn, "__name__", None)


def test_every_primary_operation_is_reachable(interface):
    names = {fn.api_name for fn in interface.fns.values()}

    assert {
        "add_book",
        "replace_book",
        "reindex_book",
        "remove_book",
        "reindex_all",
        "reset_index",
        "reset_everything",
        "ask",
        "summarize",
        "system_status",
    } <= names
    assert "save_summary" not in names  # keeping a summary in the library is the command line's


def test_the_list_of_books_refreshes_after_a_failure_too(interface):
    """Gradio's `then` doesn't run after an error, which is exactly when a failed book appears."""
    changes = {
        fn._id: fn.api_name
        for fn in interface.fns.values()
        if fn.api_name in ("add_book", "replace_book", "reindex_book", "remove_book", "reindex_all")
        or fn.api_name in ("reset_index", "reset_everything")
    }
    on_failure = {fn.trigger_after for fn in interface.fns.values() if fn.trigger_only_on_failure}

    assert set(changes) <= on_failure


def test_adding_through_the_interface_uses_the_service(interface, library, tmp_path):
    path = upload(tmp_path, "my book.md")

    list(handler(interface, "add_book")(str(path)))

    assert [book.original_filename for book in library.books.list_books()] == ["my book.md"]


def test_a_duplicate_upload_is_a_visible_error(interface, library, tmp_path):
    library.add(tmp_path)

    with pytest.raises(gr.Error, match="already in the library"):
        list(handler(interface, "add_book")(str(upload(tmp_path, "one.md"))))


def test_adding_nothing_is_a_visible_error(interface):
    values = []

    with pytest.raises(gr.Error, match="Choose a file"):
        for value in handler(interface, "add_book")(None):
            values.append(value)

    assert values == [""]  # the starting line goes


def test_removing_with_the_wrong_confirmation_keeps_the_book(interface, library, tmp_path):
    book = library.add(tmp_path)

    with pytest.raises(gr.Error, match="confirmation"):
        list(handler(interface, "remove_book")(book.book_id, "yes", False))

    assert library.books.list_books() == [book]


def test_removing_with_the_right_confirmation_clears_the_field(interface, library, tmp_path):
    book = library.add(tmp_path)

    area, confirmation = list(handler(interface, "remove_book")(book.book_id, book.book_id, False))[-1]
    assert confirmation == "" and "Removed in" in area
    assert library.books.list_books() == []


@pytest.mark.parametrize(
    ("name", "phrase"), [("reset_index", "RESET INDEX"), ("reset_everything", "DELETE EVERYTHING")]
)
def test_resets_need_their_exact_phrase(interface, library, tmp_path, name, phrase):
    library.add(tmp_path)

    with pytest.raises(gr.Error, match=phrase):
        list(handler(interface, name)("yes"))
    assert library.books.list_books()

    area, confirmation = list(handler(interface, name)(phrase))[-1]
    assert confirmation == "" and "Reset in" in area
    assert library.books.list_books() == []


def test_a_question_streams_and_ends_with_the_full_answer(interface, library, tmp_path):
    library.add(tmp_path)

    updates = list(handler(interface, "ask")("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question"))

    assert "Searching" in updates[0][0]
    assert any("Writing the answer" in update[0] for update in updates)
    status, text, sources, passages, full, *_ = updates[-1]
    assert "Answered in" in status
    assert text == "An answer about the dog [1]."
    assert "**[1]**" in sources
    assert ">" in passages
    assert isinstance(full, Answer)


def test_an_empty_question_is_a_visible_error(interface):
    with pytest.raises(gr.Error, match="Write a question"):
        list(handler(interface, "ask")("  ", [], formatting.ALL_CHAPTERS, "Same as the question"))


def test_asking_an_empty_library_is_a_visible_error(interface):
    with pytest.raises(gr.Error, match="empty"):
        list(handler(interface, "ask")("Q?", [], formatting.ALL_CHAPTERS, "Same as the question"))


def test_a_summary_can_be_generated_and_downloaded(interface, library, tmp_path):
    book = library.add(tmp_path)

    report, text, name, file_text, _ = handler(interface, "summarize")(book.book_id, 1, "brief", "Same as the book")

    assert "of" in report
    assert "Chapter overview" in text
    assert name.endswith(".md") and "Chapter overview" in file_text
    assert library.summary_documents.saved() == []  # the tab writes nothing into the library


def test_summarizing_needs_a_chapter(interface):
    with pytest.raises(gr.Error, match="Choose a book"):
        handler(interface, "summarize")("book_001", None, "brief", "Same as the book")


# The download (specs/011-summary-download, contracts/summarization-tab.md)


def button_labelled(interface, label):
    return next(
        (block for block in interface.blocks.values() if isinstance(block, gr.Button) and block.value == label), None
    )


def test_the_download_waits_for_a_summary_and_nothing_offers_to_save(interface):
    assert button_labelled(interface, "Download the summary").interactive is False
    assert button_labelled(interface, "Save the summary") is None


def test_a_generated_summary_comes_with_its_file(interface, library, tmp_path):
    book = library.add(tmp_path)

    report, text, name, file_text, button = handler(interface, "summarize")(
        book.book_id, 1, "brief", "Same as the book"
    )

    assert name == "one_chapter_01_brief.md"
    assert file_text.startswith("# one, chapter 1")
    assert text.strip() in file_text
    assert file_text.endswith("\n\n---\n\nWritten by `fake-llm`, a local model.\n")
    assert button.interactive is True


def test_the_download_is_made_in_the_browser_from_the_two_hidden_boxes(interface):
    download = button_labelled(interface, "Download the summary")
    summarize = next(fn for fn in interface.fns.values() if fn.api_name == "summarize")
    event = next(fn for fn in interface.fns.values() if (download._id, "click") in fn.targets)
    name_box, text_box = summarize.outputs[2], summarize.outputs[3]

    assert event.fn is None  # the click reaches no server: nothing there can expire (research.md R1, R2)
    assert "new Blob" in event.js and ".download" in event.js
    assert list(event.inputs) == [name_box, text_box]
    assert list(event.outputs) == []
    assert event.api_visibility == "private"
    assert all(isinstance(box, gr.Textbox) and box.visible is False for box in (name_box, text_box))
    assert summarize.outputs[4] is download


def test_replacing_through_the_interface_uses_the_service(interface, library, tmp_path):
    book = library.add(tmp_path)

    list(handler(interface, "replace_book")(book.book_id, str(upload(tmp_path, "new.md", other_text("new")))))

    assert library.books.get_book(book.book_id).revision == 2


def test_the_interface_has_its_four_tabs_in_order(interface):
    tabs = [block.label for block in interface.blocks.values() if isinstance(block, gr.Tab)]

    assert tabs == ["Library", "Chat", "Summarization", "Research"]


def test_the_interface_clears_gradios_copies_of_uploads_within_the_hour(interface):
    frequency, age = interface.delete_cache

    assert frequency + age <= 3600


def test_sigterm_shuts_gradio_down_as_an_interrupt_does():
    from app.interface.gradio_app import stop_on_sigterm

    with pytest.raises(KeyboardInterrupt):
        stop_on_sigterm(15, None)


# The progress of library operations (specs/004-library-progress): the formatting


def stage_view(key="extract", label="Extracting the text", position=2, stages=5, **values):
    return StageView(key=key, label=label, position=position, stages=stages, **values)


def progress_view(stage=None, step=None, elapsed=12.0, outcome=None, **values):
    defaults = {"operation": "Adding a book", "subject": "book_003", "meanwhile": None}
    return ProgressView(stage=stage, step=step, elapsed=elapsed, outcome=outcome, **{**defaults, **values})


@pytest.mark.parametrize(
    ("seconds", "text"), [(0, "0:00"), (38, "0:38"), (38.9, "0:38"), (125, "2:05"), (3725, "1:02:05")]
)
def test_the_elapsed_time_reads_as_minutes_and_seconds(seconds, text):
    assert formatting.elapsed_text(seconds) == text


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (12.1, "about 15 s left"),
        (5, "about 5 s left"),
        (0.4, "about 5 s left"),
        (59, "about 60 s left"),
        (61, "about 1 min left"),
        (89, "about 1 min left"),
        (91, "about 2 min left"),
        (0, "almost done"),
    ],
)
def test_the_time_left_is_rounded(seconds, text):
    assert formatting.time_left_text(seconds) == text


def test_a_counted_stage_has_a_filling_bar():
    view = progress_view(
        stage_view(
            key="embed", label="Embedding the chunks", position=4, done=130, total=244, unit="chunks", time_left=9.2
        )
    )

    html = formatting.progress_html(view)

    assert '<progress value="130" max="244">' in html
    assert "130 of 244 chunks" in html and "about 10 s left" in html
    assert "Embedding the chunks" in html and "stage 4 of 5" in html
    assert "Adding a book" in html and "book_003" in html and "0:12" in html


def test_an_uncounted_stage_has_a_moving_bar():
    html = formatting.progress_html(progress_view(stage_view(key="prepare", label="Preparing the chunks", position=3)))

    assert "<progress></progress>" in html and " of " not in html.split("stage 3 of 5")[1]


def test_an_empty_count_reads_zero_of_zero_with_a_full_bar():
    html = formatting.progress_html(progress_view(stage_view(key="summaries", done=0, total=0, unit="summaries")))

    assert "0 of 0 summaries" in html and '<progress value="1" max="1">' in html


def test_a_stage_without_a_position_shows_none():
    html = formatting.progress_html(progress_view(stage_view(key="bogus", label="bogus", position=None, stages=None)))

    assert "bogus" in html and "stage" not in html.split("bogus", 1)[1]


def test_a_reindex_shows_its_stage_its_step_and_what_keeps_working():
    view = progress_view(
        stage_view(
            key="books",
            label="Indexing the books",
            position=2,
            stages=3,
            done=1,
            total=5,
            unit="books",
            note="Quincas Borba",
        ),
        step=stage_view(
            key="embed", label="Embedding the chunks", position=3, stages=4, done=120, total=454, unit="chunks"
        ),
        operation="Reindexing the library",
        subject=None,
        meanwhile="Questions keep working on the current index meanwhile.",
    )

    html = formatting.progress_html(view)

    assert "Indexing the books" in html and "stage 2 of 3" in html and "1 of 5 books" in html
    assert "Quincas Borba" in html and "Embedding the chunks" in html and "step 3 of 4" in html
    assert '<progress value="120" max="454">' in html and "Questions keep working" in html


def test_text_from_a_book_is_escaped():
    html = formatting.progress_html(progress_view(stage_view(note="<b>Fish & Chips</b>")))

    assert "&lt;b&gt;Fish &amp; Chips&lt;/b&gt;" in html


def test_the_starting_line():
    html = formatting.starting_html("Adding a book")

    assert "Adding a book: starting" in html and "<progress></progress>" in html


def test_a_failure_names_the_stage():
    view = progress_view(
        stage_view(key="embed", label="Embedding the chunks"),
        elapsed=15,
        outcome=Outcome(succeeded=False, stage="Embedding the chunks", error="Ollama is down."),
    )

    assert formatting.failed_line(view) == "Failed after 0:15, while embedding the chunks: Ollama is down."
    assert "Failed after 0:15" in formatting.progress_html(view)


def test_a_failed_reindex_names_the_book_and_the_step():
    outcome = Outcome(
        succeeded=False,
        stage="Indexing the books",
        step="Embedding the chunks",
        item="book_002, Quincas Borba",
        error="Ollama is down.",
    )

    line = formatting.failed_line(progress_view(elapsed=40, outcome=outcome, operation="Reindexing the library"))

    assert line == (
        "Failed after 0:40, while indexing the books, at book_002, Quincas Borba, while embedding the chunks: "
        "Ollama is down."
    )


def test_a_failure_before_any_stage():
    view = progress_view(elapsed=1, outcome=Outcome(succeeded=False, error="No."))

    assert formatting.failed_line(view) == "Failed after 0:01: No."


def test_the_outcome_lines_of_each_operation():
    added = book(title="Think Python", chapter_count=23, chunk_count=425, book_id="book_003")
    report = ReindexReport(
        4, "book_chunks_v4", "qwen3-embedding:0.6b", 4, 1313, ("book_001",), ("book_005",), 0, ("x",)
    )

    assert formatting.added_line(added, 38) == "Added in 0:38. book_003: Think Python, with 23 chapters and 425 chunks."
    assert formatting.replaced_line(added, 40) == "Replaced in 0:40. book_003 is now Think Python, with 425 chunks."
    assert formatting.reprocessed_line(added, 29) == "Processed again in 0:29. book_003: 425 chunks."
    assert formatting.removed_line("book_003", True, 1) == (
        "Removed in 0:01. book_003 is gone; its original is in the archive."
    )
    assert (
        formatting.removed_line("book_003", False, 1) == "Removed in 0:01. book_003 is gone; its original was deleted."
    )
    assert formatting.reindexed_line(report, 72) == (
        "Reindexed in 1:12. Index v4 is active: 4 books, 1313 chunks. Brought back from their originals: book_001. "
        "Still failing: book_005. 1 summary not written."
    )
    assert formatting.index_reset_line(1) == (
        "Reset in 0:01. The index is gone and the originals are kept. Reindex the library to rebuild it."
    )
    assert formatting.everything_reset_line(1) == "Reset in 0:01. The library is empty."
    assert "Added in 0:38." in formatting.outcome_html("Added in 0:38.", succeeded=True)


def test_the_commands_lines():
    count = progress_view(
        stage_view(
            key="embed", label="Embedding the chunks", position=4, done=58, total=244, unit="chunks", time_left=17.5
        ),
        elapsed=4,
    )
    reindex = progress_view(
        stage_view(
            key="books",
            label="Indexing the books",
            position=2,
            stages=3,
            done=2,
            total=5,
            unit="books",
            note="Quincas Borba",
        ),
        step=stage_view(
            key="embed", label="Embedding the chunks", position=3, stages=4, done=120, total=454, unit="chunks"
        ),
        operation="Reindexing the library",
        subject=None,
        elapsed=40,
    )

    assert formatting.progress_text(progress_view(elapsed=0)) == "[0:00] Adding a book, book_003: starting"
    assert formatting.progress_text(count) == (
        "[0:04] Adding a book, book_003: stage 4 of 5, Embedding the chunks, 58 of 244 chunks, about 20 s left"
    )
    assert formatting.progress_text(reindex) == (
        "[0:40] Reindexing the library: stage 2 of 3, Indexing the books, 2 of 5 books, Quincas Borba: "
        "step 3 of 4, Embedding the chunks, 120 of 454 chunks"
    )
    assert formatting.progress_text(progress_view(elapsed=28, outcome=Outcome(succeeded=True))) == (
        "[0:28] Adding a book, book_003: done"
    )
    failed = progress_view(elapsed=15, outcome=Outcome(succeeded=False, stage="Embedding the chunks", error="x"))
    assert formatting.progress_text(failed) == "[0:15] Adding a book, book_003: failed while embedding the chunks"


# The progress of library operations: following an operation from the tab


STAGES = (StageSpec("embed", "Embedding the chunks", unit="chunks", estimate=True),)


def test_following_yields_while_the_operation_runs_and_returns_its_result():
    progress = Progress()

    def call():
        with progress.operation("Adding a book", STAGES), progress.stage("embed") as stage:
            stage.count(3)
            for _ in range(3):
                time.sleep(0.05)
                stage.advance()
        return "the book"

    stream = follow(call, progress, lambda view: view.stage.done if view and view.stage else None, poll=0.02)
    seen = []
    with pytest.raises(StopIteration) as stopped:
        while True:
            seen.append(next(stream))

    counts = [value for value in seen if value is not None]
    assert stopped.value.value == "the book"
    assert counts and counts == sorted(counts)


def test_following_yields_at_least_once_a_second_even_without_change():
    progress = Progress()
    release = threading.Event()

    def call():
        with progress.operation("Removing a book", ()):
            release.wait(5)

    stream = follow(call, progress, lambda view: view.elapsed if view else None, poll=0.05, beat=0.2)
    started = time.monotonic()
    first, second = next(stream), next(stream)
    release.set()
    list(stream)

    assert second > first and time.monotonic() - started < 2


def test_following_a_failure_yields_its_final_view_then_raises_the_same_error():
    progress = Progress()
    error = ConnectionError("Ollama is down")

    def call():
        with progress.operation("Adding a book", STAGES), progress.stage("embed"):
            raise error

    stream = follow(call, progress, lambda view: view.outcome if view else "nothing", poll=0.02)
    values = []
    with pytest.raises(ConnectionError) as raised:
        for value in stream:
            values.append(value)

    assert raised.value is error and values[-1] == Outcome(False, stage="Embedding the chunks", error="Ollama is down")


def test_following_a_refusal_yields_an_empty_view_then_raises():
    def call():
        raise BookNotFoundError("There is no book with ID book_999.")

    stream = follow(call, Progress(), lambda view: "empty" if view is None else "shown", poll=0.02)

    with pytest.raises(BookNotFoundError):
        assert list(stream) == ["empty"]


def test_closing_the_page_leaves_the_operation_running():
    progress = Progress()
    finished = threading.Event()
    release = threading.Event()

    def call():
        with progress.operation("Reindexing the library", ()):
            release.wait(5)
        finished.set()

    stream = follow(call, progress, lambda view: view, poll=0.02)
    next(stream)
    stream.close()  # what Gradio does when the page goes away
    release.set()

    assert finished.wait(5)


# The progress of library operations: the Library tab (specs/004-library-progress, contracts/library-tab.md)

BUTTONS = (
    "Add to the library",
    "Replace the book",
    "Process again from its original",
    "Remove the book",
    "Reindex the library",
    "Reset the index",
    "Reset everything",
)


def library_buttons(interface):
    return {block._id for block in interface.blocks.values() if isinstance(block, gr.Button) and block.value in BUTTONS}


def chain(interface, name):
    """The events of a button: the one that disables, the operation, and those that enable again."""
    fns = {fn._id: fn for fn in interface.fns.values()}
    operation = next(fn for fn in fns.values() if fn.api_name == name)
    disable = fns[operation.trigger_after]
    after = [fn for fn in fns.values() if fn.trigger_after == operation._id]
    buttons = library_buttons(interface)
    enabling = [fn for fn in after if {output._id for output in fn.outputs} == buttons]
    return disable, operation, enabling


@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("add_book", "Adding a book"),
        ("replace_book", "Replacing a book"),
        ("reindex_book", "Processing a book again"),
        ("reindex_all", "Reindexing the library"),
        ("remove_book", "Removing a book"),
        ("reset_index", "Resetting the index"),
        ("reset_everything", "Resetting everything"),
    ],
)
def test_a_book_button_disables_the_seven_runs_and_enables_them_again(interface, name, label):
    disable, operation, enabling = chain(interface, name)

    assert len(library_buttons(interface)) == 7
    assert not disable.queue and disable.api_visibility == "private"
    outputs = {output._id for output in disable.outputs}
    assert library_buttons(interface) < outputs and len(outputs) == 8  # the seven buttons and the area
    *updates, area = disable.fn()
    assert all(update.get("interactive") is False for update in updates) and f"{label}: starting" in area
    assert operation.show_progress == "hidden" and operation.outputs[0].__class__ is gr.HTML
    assert sorted((fn.trigger_only_on_success, fn.trigger_only_on_failure) for fn in enabling) == [
        (False, True),
        (True, False),
    ]
    assert all(update.get("interactive") is True for fn in enabling for update in fn.fn())


def test_adding_yields_the_outcome_line(interface, tmp_path):
    values = list(handler(interface, "add_book")(str(upload(tmp_path, "my book.md"))))

    assert "Added in" in values[-1] and "book_001" in values[-1] and "chunks" in values[-1]


def test_replacing_and_processing_again_yield_their_outcome_lines(interface, library, tmp_path):
    book = library.add(tmp_path)

    replaced = list(handler(interface, "replace_book")(book.book_id, str(upload(tmp_path, "n.md", other_text("n")))))
    reprocessed = list(handler(interface, "reindex_book")(book.book_id))

    assert "Replaced in" in replaced[-1] and "Processed again in" in reprocessed[-1]


def test_a_refused_addition_empties_the_area_and_raises(interface, library, tmp_path):
    library.add(tmp_path)
    values = []

    with pytest.raises(gr.Error, match="already in the library"):
        for value in handler(interface, "add_book")(str(upload(tmp_path, "one.md"))):
            values.append(value)

    assert values == [""]


def test_a_failed_addition_shows_where_it_failed(interface, library, tmp_path):
    library.embedder.failure = ServiceUnavailableError("Ollama is down")
    values = []

    with pytest.raises(gr.Error, match="Ollama is down"):
        for value in handler(interface, "add_book")(str(upload(tmp_path, "one.md"))):
            values.append(value)

    assert "while embedding the chunks" in values[-1] and "Ollama is down" in values[-1]


def test_reindexing_yields_its_outcome_line(interface, library, tmp_path):
    library.add(tmp_path)

    values = list(handler(interface, "reindex_all")(False))

    assert "Reindexed in" in values[-1] and "Index v2 is active: 1 books" in values[-1]


def test_a_removal_yields_its_outcome_line_and_empties_the_confirmation(interface, library, tmp_path):
    book = library.add(tmp_path)

    values = list(handler(interface, "remove_book")(book.book_id, book.book_id, True))

    area, confirmation = values[-1]
    assert confirmation == "" and "Removed in" in area and "its original is in the archive" in area


def test_a_refused_removal_empties_the_area_and_keeps_the_confirmation(interface, library, tmp_path):
    book = library.add(tmp_path)
    values = []

    with pytest.raises(gr.Error, match="confirmation"):
        for value in handler(interface, "remove_book")(book.book_id, "yes", False):
            values.append(value)

    assert values == [("", gr.skip())]


# Markdown only (specs/005-markdown-only, FR-004, contracts/books.md, research.md R3)


def pickers(interface):
    return [block for block in interface.blocks.values() if isinstance(block, gr.File)]


def test_both_pickers_offer_only_markdown(interface):
    found = pickers(interface)

    assert len(found) == 2
    assert all(picker.file_types == [".md", ".markdown"] for picker in found)
    assert all(picker.label == "Markdown book (.md, .markdown)" for picker in found)


def test_the_tab_says_books_are_markdown_and_how_to_convert_one(interface):
    notes = [
        block.value
        for block in interface.blocks.values()
        if isinstance(block, gr.Markdown) and "Books are Markdown files" in str(block.value)
    ]

    assert notes == [
        "Books are Markdown files. Convert a PDF or an EPUB to Markdown first, with MarkItDown for example. "
        "The file's name becomes the book's title."
    ]


def test_each_picker_refuses_a_pdf_before_any_handler_runs(interface, tmp_path):
    from gradio.data_classes import FileData

    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"stand-in")

    for picker in pickers(interface):
        with pytest.raises(gr.Error, match="Invalid file type"):
            picker.preprocess(FileData(path=str(pdf), orig_name="book.pdf"))


# Cloud models in the Chat tab (specs/008-cloud-llm-providers, research.md R13, contracts/interface.md)

RATE_LIMITED = ModelFailedError("fc-a", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")


def cloud_models():
    """The local model, and FakeCloud's fc-a, which fails after two words, and fc-b, which answers."""
    local = FakeLLM(["An answer about the dog [1]."])
    failing = FakeLLM(model="fc-a", provider="fakecloud", cloud=True, fail=RATE_LIMITED, text_before_failure="Half an")
    answering = FakeLLM(["A cloud answer about the dog [1]."], model="fc-b", provider="fakecloud", cloud=True)
    provider = FakeCloud(models={"fc-a": failing, "fc-b": answering})
    return ModelChoices(local, CloudSetup(((provider, ("fc-a", "fc-b")),), (), {"fakecloud": "FakeCloud"}))


@pytest.fixture
def cloud_interface(library):
    models = cloud_models()
    summarizer = ChapterSummarizer(
        library.settings, models, library.catalog, library.processed, library.summary_documents, library.retrieval
    )
    return interface_on(library, models, summarizer)


def model_dropdowns(interface):
    return [block for block in interface.blocks.values() if isinstance(block, gr.Dropdown) and block.label == "Model"]


def model_change(interface):
    return next(fn.fn for fn in interface.fns.values() if handler_name(fn) == "on_model_change")


def test_without_cloud_models_no_model_choice_shows(interface):
    assert model_dropdowns(interface)
    assert not any(dropdown.visible for dropdown in model_dropdowns(interface))


def test_with_cloud_models_the_choice_lists_them_and_starts_on_the_local_model(cloud_interface):
    [dropdown, *_] = model_dropdowns(cloud_interface)

    assert dropdown.visible
    assert dropdown.choices == [
        ("fake-llm · local", "fake-llm"),
        ("fc-a · FakeCloud", "fc-a"),
        ("fc-b · FakeCloud", "fc-b"),
    ]
    assert dropdown.value == "fake-llm"


def test_picking_a_cloud_model_shows_what_goes_where(cloud_interface):
    _, notice = model_change(cloud_interface)("fc-b")
    _, back = model_change(cloud_interface)("fake-llm")

    assert notice.value == (
        "The question and the passages found go to FakeCloud: fc-b. If it fails, fake-llm answers, locally."
    )
    assert notice.visible
    assert (back.value, back.visible) == ("", False)


def ask_with(interface, model):
    ask = handler(interface, "ask")
    return list(ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question", model))


def test_a_cloud_answer_names_its_model(cloud_interface, library, tmp_path):
    library.add(tmp_path)

    updates = ask_with(cloud_interface, "fc-b")

    assert any(update[0].startswith("Found") and update[0].endswith("Asking fc-b (FakeCloud)…") for update in updates)
    status, text, *_ = updates[-1]
    assert status.startswith("Answered by fc-b (FakeCloud) in **")
    assert text == "A cloud answer about the dog [1]."


def test_a_failed_model_s_text_is_withdrawn_and_the_failure_said(cloud_interface, library, tmp_path):
    library.add(tmp_path)

    updates = ask_with(cloud_interface, "fc-a")

    written = [update[1] for update in updates if isinstance(update[1], str)]
    assert "Half an " in written
    failure = "⚠️ fc-a (FakeCloud) failed: it limited the rate. Asking fake-llm…"
    position = next(index for index, update in enumerate(updates) if update[0] == failure)
    assert updates[position][1] == ""
    status, text, *_ = updates[-1]
    assert text == "An answer about the dog [1]."
    assert status.startswith("Answered by fake-llm (local) in **")
    assert status.endswith("\n\n⚠️ fc-a (FakeCloud) failed: it limited the rate.")


def test_a_local_answer_without_failures_reads_as_today(cloud_interface, library, tmp_path):
    library.add(tmp_path)

    status, *_ = ask_with(cloud_interface, "fake-llm")[-1]

    assert status.startswith("Answered in **")


# Cloud models in the Summarization and Library tabs (specs/008-cloud-llm-providers, contracts/interface.md)


def model_changes(interface):
    return [fn.fn for fn in interface.fns.values() if handler_name(fn) == "on_model_change"]


def test_each_tab_keeps_its_own_model_choice(cloud_interface):
    chat, summaries = model_dropdowns(cloud_interface)

    assert chat is not summaries
    assert chat.visible and summaries.visible
    assert (chat.value, summaries.value) == ("fake-llm", "fake-llm")


def test_the_summarization_notice_speaks_of_the_chapter(cloud_interface):
    _, summaries = model_changes(cloud_interface)

    assert summaries("fc-b")[1].value == (
        "The chapter's text goes to FakeCloud: fc-b. If it fails, fake-llm summarizes it, locally."
    )


def test_a_cloud_summary_names_its_provider_and_its_tokens(cloud_interface, library, tmp_path):
    book = library.add(tmp_path)

    report, text, _, file_text, _ = handler(cloud_interface, "summarize")(
        book.book_id, 1, "brief", "Same as the book", "fc-b"
    )

    first = report.split("\n\n")[0]
    assert "(direct, `fc-b`, FakeCloud)" in first
    assert first.endswith("Read 100 tokens and generated 20.")
    assert file_text.endswith("Written by `fc-b`, a cloud model from FakeCloud.\n")


def test_a_summary_after_a_failure_lists_it_with_the_tokens_it_spent():
    attempt = Attempt("fc-a", "fakecloud", FailureReason.RATE_LIMITED, "", 9120, 1804, step=3)

    text = formatting.summary_report(summary(model="fake-llm", attempts=(attempt,)), cloud_models())

    assert "(map_reduce, `fake-llm`, local)" in text
    assert (
        "⚠️ fc-a (FakeCloud) failed at step 3: it limited the rate, after reading 9,120 tokens and generating 1,804."
        in text.split("\n\n")
    )


def test_a_local_summary_without_failures_reports_as_before():
    local_only = ModelChoices.local_only(FakeLLM(["A summary."], model="m"))

    assert formatting.summary_report(summary(), local_only) == formatting.summary_report(summary())
    assert "Read 0 tokens" not in formatting.summary_report(summary(), local_only)


KEPT = "book_001, chapter_04_standard (claude-sonnet-5-5, Anthropic)"


def test_the_summaries_kept_by_a_rebuild_are_said_with_their_references_caveat():
    report = ReindexReport(2, "c", "m", 1, 3, (), (), 1, (), (KEPT,))

    assert formatting.kept_summaries_notice(report) == (
        "Kept as they were, written by a cloud model: book_001, chapter_04_standard (claude-sonnet-5-5, "
        "Anthropic). Their references may name sections that the rebuild changed: summarize a chapter again to "
        "refresh its summary."
    )
    assert formatting.kept_summaries_notice(ReindexReport(2, "c", "m", 1, 3, (), (), 1, ())) == ""


def test_the_kept_summaries_name_the_ensemble_when_the_report_says_one_was_synthesized():
    synthesized = "book_001, chapter_05_standard (synthesized by fc-c, FakeCloud, from fc-a and fc-b)"
    report = ReindexReport(2, "c", "m", 1, 3, (), (), 1, (), (KEPT, synthesized), summaries_synthesized=True)

    assert formatting.kept_summaries_notice(report).startswith(
        "Kept as they were, written by a cloud model or synthesized by the ensemble: "
    )
    # The wording follows the report, not the text of its lines (Principle IV).
    unsaid = ReindexReport(2, "c", "m", 1, 3, (), (), 1, (), (synthesized,))
    assert formatting.kept_summaries_notice(unsaid).startswith("Kept as they were, written by a cloud model: ")


def test_the_library_tab_tells_of_the_summaries_kept(interface, library, tmp_path, monkeypatch):
    book = library.add(tmp_path)
    library.summarizer.save(library.summarizer.summarize(book.book_id, 1, "brief"))
    path = library.root / "summaries" / book.book_id / "chapter_01_brief.json"
    metadata = json.loads(path.read_text(encoding="utf-8")) | {"provider": "anthropic", "model": "claude-sonnet-5-5"}
    path.write_text(json.dumps(metadata), encoding="utf-8")
    told = []
    monkeypatch.setattr(gr, "Info", told.append)

    list(handler(interface, "reindex_all")(True))

    kept = "Kept as they were, written by a cloud model: book_001, chapter_01_brief (claude-sonnet-5-5, Anthropic)."
    assert any(message.startswith(kept) for message in told)


# Fallbacks in the tabs (specs/008-cloud-llm-providers, US3, research.md R13)


def fallbacks_change(interface):
    return next(fn.fn for fn in interface.fns.values() if handler_name(fn) == "on_fallbacks_change")


def test_the_fallbacks_show_once_a_cloud_model_is_picked_offering_the_other_ones(cloud_interface):
    fallbacks = [
        block
        for block in cloud_interface.blocks.values()
        if isinstance(block, gr.Dropdown) and block.label == "If it fails, then"
    ]
    picked, _ = model_change(cloud_interface)("fc-a")
    local, _ = model_change(cloud_interface)("fake-llm")

    assert len(fallbacks) == 2 and not any(dropdown.visible for dropdown in fallbacks)
    assert all(dropdown.multiselect for dropdown in fallbacks)
    assert "local model answers last" in fallbacks[0].info
    assert picked.visible and picked.choices == [("fc-b · FakeCloud", "fc-b")] and picked.value == []
    assert not local.visible


def test_the_notice_follows_the_sequence_in_its_order(cloud_interface):
    notice = fallbacks_change(cloud_interface)("fc-b", ["fc-a"])

    assert notice.value == (
        "The question and the passages found go to FakeCloud: fc-b, then fc-a. If they fail, fake-llm answers, locally."
    )


def test_a_refused_list_shows_its_refusal_in_place_of_the_notice(cloud_interface):
    notice = fallbacks_change(cloud_interface)("fc-b", ["fc-b"])

    assert notice.value.startswith("fc-b is given more than once. Offered: fake-llm (local), fc-a (FakeCloud)")
    assert notice.visible


def test_the_fallbacks_reach_the_service_in_their_order(cloud_interface, library, tmp_path):
    library.add(tmp_path)
    ask = handler(cloud_interface, "ask")

    updates = list(ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question", "fc-a", ["fc-b"]))

    status, text, *_ = updates[-1]
    assert text == "A cloud answer about the dog [1]."
    assert status.startswith("Answered by fc-b (FakeCloud) in **")
    assert "⚠️ fc-a (FakeCloud) failed: it limited the rate." in status


def test_each_tab_changes_only_its_own_components(cloud_interface):
    names = ("on_model_change", "on_fallbacks_change")
    changes = [fn for fn in cloud_interface.fns.values() if handler_name(fn) in names]

    outputs = [{id(component) for component in fn.outputs} for fn in changes]
    chat = outputs[0] | outputs[1]
    summaries = outputs[2] | outputs[3]
    assert len(changes) == 4 and not chat & summaries


# The Research tab (specs/008-cloud-llm-providers, US4, contracts/interface.md)

MAIN_RUN = """| Measure | Value |
| --- | --- |
| LLM | `fake-llm` |
| Embedding model | `embedding-model` |
| Reranker | `reranker-model` |
| Candidates retrieved | 1 |
| Passages in the context | 1 of 1 selected |
| Retrieval | 0.50 s |
| Reranking | 4.00 s |
| Prompt tokens | 2000 |
| Generated tokens | 500 |
| Time to first token | 0.10 s |
| Generation speed | 2500.0 tokens/s |
| Model loading | 0.00 s |
| Prompt processing | 0.10 s |
| Generation | 0.20 s |
| Finished because | stop |
| Total | 12.50 s |"""


def cloud_answer(thinking="He weighs the passages."):
    """fc-b's answer, after fc-a failed, with the stats and the reasoning a cloud provider gives."""
    stats = make_stats(prompt_tokens=2000, completion_tokens=500, model="fc-b", cloud=True)
    attempt = Attempt("fc-a", "fakecloud", FailureReason.UNKNOWN_MODEL)
    generation = Generation("An answer [1].", thinking, stats, thinking_summarized=True)
    cloud = answer(thinking=thinking, model="fc-b", provider="fakecloud", attempts=(attempt,))
    return dataclasses.replace(cloud, generation=generation)


def test_a_local_answer_without_failures_reports_as_on_main():
    local_only = ModelChoices.local_only(FakeLLM(["An answer."]))

    assert formatting.run_markdown(answer(), "embedding-model", "reranker-model", local_only) == MAIN_RUN


def test_a_cloud_answer_names_its_model_its_failures_and_what_its_provider_doesnt_report():
    rows = formatting.run_markdown(cloud_answer(), "embedding-model", "reranker-model", cloud_models()).splitlines()

    assert rows[2:4] == [
        "| LLM | `fc-b` (FakeCloud) |",
        "| Failed first | `fc-a` (FakeCloud): it doesn't know this model |",
    ]
    assert "| Model loading | unavailable |" in rows and "| Prompt processing | unavailable |" in rows
    assert "| Generation speed | 2500.0 tokens/s (measured by the app) |" in rows
    assert "| Generation | 0.20 s (measured by the app) |" in rows
    assert "| Prompt tokens | 2000 |" in rows and "| Generated tokens | 500 |" in rows


def test_with_nothing_retrieved_the_model_picked_is_named_and_no_generation_shows():
    nothing = answer(generation=False, model="fc-a", provider="fakecloud")

    text = formatting.run_markdown(nothing, "embedding-model", "reranker-model", cloud_models())

    assert "| LLM | `fc-a` (FakeCloud) |" in text.splitlines()
    assert "Prompt tokens" not in text and "Finished because" not in text


def test_a_cloud_models_reasoning_is_labeled_a_summary_or_said_missing():
    models = cloud_models()

    assert formatting.reasoning_label(cloud_answer(), models) == "A summary of the reasoning, as FakeCloud returns it"
    assert formatting.reasoning_text(cloud_answer(), models) == "He weighs the passages."
    assert formatting.reasoning_text(cloud_answer(thinking=""), models) == "None came back."
    assert formatting.reasoning_label(answer(), models) == ""


def checks_after_an_answer(interface):
    return next(fn.fn for fn in interface.fns.values() if handler_name(fn) == "on_answer_checks")


def test_the_checks_after_an_answer_leave_the_providers_alone_and_check_again_asks_them(library, monkeypatch):
    provider = FakeCloud(models={"fc-b": FakeLLM(["A cloud answer."], model="fc-b", provider="fakecloud")})
    models = ModelChoices(FakeLLM(["An answer."]), CloudSetup(((provider, ("fc-b",)),), (), {"fakecloud": "FakeCloud"}))
    interface = interface_on(library, models)
    monkeypatch.setattr("app.interface.diagnostics.query_gpu", lambda: None)

    _, after_answer = checks_after_an_answer(interface)()
    asked = provider.check_calls[:]
    _, again = handler(interface, "system_status")()

    assert asked == [] and not any(row[0].startswith("fakecloud") for row in after_answer)
    assert provider.check_calls == [["fc-b"]]
    assert ["fakecloud fc-b", "yes", "a fake model"] in again


# The last model's text, when every model fails (specs/008, Phase 9: Convergence, T075; FR-017)


def failing_after(words, error):
    return FakeLLM(fail=error, text_before_failure=words)


def collect(stream, error_match):
    updates = []
    with pytest.raises(gr.Error, match=error_match):
        for update in stream:
            updates.append(update)
    return updates


def test_when_every_model_fails_the_last_ones_text_is_withdrawn_before_the_error(library, tmp_path):
    library.add(tmp_path)
    local = failing_after("Half a local answer", ServiceUnavailableError("Ollama went away."))
    cloud = FakeLLM(model="fc-a", provider="fakecloud", cloud=True, fail=RATE_LIMITED)
    provider = FakeCloud(models={"fc-a": cloud})
    models = ModelChoices(local, CloudSetup(((provider, ("fc-a",)),), (), {"fakecloud": "FakeCloud"}))
    ask = handler(interface_on(library, models), "ask")

    updates = collect(ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question", "fc-a"), "No model")

    assert any(update[1] == "Half a local answer " for update in updates)
    status, text, *_ = updates[-1]
    assert text == ""
    assert status.startswith("⚠️ No model could answer. fc-a (FakeCloud) failed: it limited the rate.")


def test_the_local_model_failing_alone_leaves_its_text_as_on_main(library, tmp_path):
    library.add(tmp_path)
    local = failing_after("Half a local answer", ServiceUnavailableError("Ollama went away."))
    ask = handler(interface_on(library, ModelChoices.local_only(local)), "ask")

    updates = collect(ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question"), "Ollama went away")

    assert updates[-1][1] == "Half a local answer "


# OpenAI beside Anthropic (specs/009-openai-provider, US3 and US4)

BOTH_PROVIDERS = {
    "ANTHROPIC_API_KEY": "sk-ant-test",
    "ANTHROPIC_MODELS": "claude-a",
    "OPENAI_API_KEY": "sk-test-openai",
    "OPENAI_MODELS": "gpt-a,gpt-b",
}


def both_providers(settings):
    """The local model, and Claude's and OpenAI's models, built as the container builds them."""
    from app.container import CLOUD_PROVIDERS
    from app.generation.factory import create_cloud_providers

    local = FakeLLM(["A local answer [1]."], model="gpt-oss:20b")
    return ModelChoices(local, create_cloud_providers(settings, BOTH_PROVIDERS, CLOUD_PROVIDERS))


@pytest.mark.parametrize(
    ("model", "fallbacks", "notice"),
    [
        (
            "claude-a",
            ["gpt-a"],
            "The question and the passages found go to Anthropic: claude-a, then OpenAI: gpt-a. "
            "If they fail, gpt-oss:20b answers, locally.",
        ),
        (
            "gpt-a",
            ["gpt-b", "claude-a"],
            "The question and the passages found go to OpenAI: gpt-a, then gpt-b, then Anthropic: claude-a. "
            "If they fail, gpt-oss:20b answers, locally.",
        ),
        (
            "gpt-b",
            [],
            "The question and the passages found go to OpenAI: gpt-b. If it fails, gpt-oss:20b answers, locally.",
        ),
    ],
)
def test_a_sequence_across_providers_names_each_in_its_order(settings, model, fallbacks, notice):
    options = both_providers(settings).describe(model, fallbacks)

    assert formatting.model_notice(options, "question") == notice


def test_an_openai_models_summary_notice_speaks_of_the_chapter(settings):
    options = both_providers(settings).describe("gpt-a", [])

    assert formatting.model_notice(options, "summary") == (
        "The chapter's text goes to OpenAI: gpt-a. If it fails, gpt-oss:20b summarizes it, locally."
    )


def openai_answer(thinking="It weighs the passages."):
    """gpt-a's answer, as OpenAI reported it, after gpt-b's account ran out of credit."""
    stats = make_stats(prompt_tokens=2000, completion_tokens=500, model="gpt-a-20261101", cloud=True)
    attempt = Attempt("gpt-b", "openai", FailureReason.OUT_OF_CREDIT, "credit_balance_exhausted")
    generation = Generation("An answer [1].", thinking, stats, thinking_summarized=True)
    answered = answer(thinking=thinking, model="gpt-a-20261101", provider="openai", attempts=(attempt,))
    return dataclasses.replace(answered, generation=generation)


def test_the_research_tab_names_openai_its_reported_model_and_what_it_doesnt_report(settings):
    rows = formatting.run_markdown(openai_answer(), "embedding-model", "reranker-model", both_providers(settings))

    assert rows.splitlines()[2:4] == [
        "| LLM | `gpt-a-20261101` (OpenAI) |",
        "| Failed first | `gpt-b` (OpenAI): its account is out of credit or over a spending or usage limit "
        "(credit_balance_exhausted) |",
    ]
    lines = rows.splitlines()
    assert "| Model loading | unavailable |" in lines and "| Prompt processing | unavailable |" in lines


def test_openais_reasoning_is_labeled_a_summary_or_said_missing(settings):
    models = both_providers(settings)

    assert formatting.reasoning_label(openai_answer(), models) == "A summary of the reasoning, as OpenAI returns it"
    assert formatting.reasoning_text(openai_answer(), models) == "It weighs the passages."
    assert formatting.reasoning_text(openai_answer(thinking=""), models) == "None came back."


# Gemini beside Anthropic and OpenAI (specs/012-gemini-provider, US3 and US4)

GEMINI_KEY = "AIza-test-gemini"
THREE_PROVIDERS = BOTH_PROVIDERS | {"GEMINI_API_KEY": GEMINI_KEY, "GEMINI_MODELS": "gemini-a,gemini-b"}


def three_providers(settings):
    """The local model, and Claude's, OpenAI's and Gemini's models, built as the container builds them."""
    from app.container import CLOUD_PROVIDERS
    from app.generation.factory import create_cloud_providers

    local = FakeLLM(["A local answer [1]."], model="gpt-oss:20b")
    return ModelChoices(local, create_cloud_providers(settings, THREE_PROVIDERS, CLOUD_PROVIDERS))


@pytest.mark.parametrize(
    ("model", "fallbacks", "notice"),
    [
        (
            "gemini-a",
            ["claude-a"],
            "The question and the passages found go to Google: gemini-a, then Anthropic: claude-a. "
            "If they fail, gpt-oss:20b answers, locally.",
        ),
        (
            "gpt-a",
            ["gemini-b", "claude-a"],
            "The question and the passages found go to OpenAI: gpt-a, then Google: gemini-b, then Anthropic: "
            "claude-a. If they fail, gpt-oss:20b answers, locally.",
        ),
        (
            "gemini-b",
            [],
            "The question and the passages found go to Google: gemini-b. If it fails, gpt-oss:20b answers, locally.",
        ),
    ],
)
def test_a_sequence_across_three_providers_names_each_in_its_order(settings, model, fallbacks, notice):
    options = three_providers(settings).describe(model, fallbacks)

    assert formatting.model_notice(options, "question") == notice


def test_a_gemini_models_summary_notice_speaks_of_the_chapter(settings):
    options = three_providers(settings).describe("gemini-a", [])

    assert formatting.model_notice(options, "summary") == (
        "The chapter's text goes to Google: gemini-a. If it fails, gpt-oss:20b summarizes it, locally."
    )


def gemini_answer(thinking="It weighs the passages."):
    """gemini-a's answer, as Google reported it, after gemini-b's reply recited its source."""
    stats = make_stats(prompt_tokens=2000, completion_tokens=500, model="gemini-a-001", cloud=True)
    attempt = Attempt("gemini-b", "gemini", FailureReason.DECLINED, "its reply repeated its source too closely")
    generation = Generation("An answer [1].", thinking, stats, thinking_summarized=True)
    answered = answer(thinking=thinking, model="gemini-a-001", provider="gemini", attempts=(attempt,))
    return dataclasses.replace(answered, generation=generation)


def test_the_research_tab_names_google_its_reported_model_and_what_it_doesnt_report(settings):
    rows = formatting.run_markdown(gemini_answer(), "embedding-model", "reranker-model", three_providers(settings))

    assert rows.splitlines()[2:4] == [
        "| LLM | `gemini-a-001` (Google) |",
        "| Failed first | `gemini-b` (Google): it declined the request (its reply repeated its source too closely) |",
    ]
    lines = rows.splitlines()
    assert "| Model loading | unavailable |" in lines and "| Prompt processing | unavailable |" in lines
    assert GEMINI_KEY not in rows


def test_geminis_reasoning_is_labeled_a_summary_or_said_missing(settings):
    models = three_providers(settings)

    assert formatting.reasoning_label(gemini_answer(), models) == "A summary of the reasoning, as Google returns it"
    assert formatting.reasoning_text(gemini_answer(), models) == "It weighs the passages."
    assert formatting.reasoning_text(gemini_answer(thinking=""), models) == "None came back."


# The ensemble in the Chat and Research tabs (specs/013-llm-ensemble, contracts/interface.md)

RESTS = "Alpha says the dog rests [1]."
JUMPS = "Beta says the dog jumps [1]."
SYNTHESIS = "The dog jumps, then rests [1]."
MEMBERS_PROMPT_LABEL = "The members' prompt, as sent to each"


def fake_cloud(name, replies=None, **options):
    replies = list(replies or [f"{name} answers about the dog [1]."])
    return FakeLLM(replies, model=name, provider="fakecloud", cloud=True, **options)


def fake_rate_limit(name):
    return ModelFailedError(name, "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")


def ensemble_interface(library, scripted=None, local=None, default=False, vault_root=None):
    """The whole interface with the ensemble on: the local model, and FakeCloud offering fc-a and
    fc-b, the default panel, and fc-c, the default synthesizer, each scripted unless given. With
    `default`, the tabs open on the ensemble (ENSEMBLE_DEFAULT), and with `vault_root`, the vault is
    there. Returns it with the models, by name."""
    llms = {
        "fc-a": fake_cloud("fc-a", [RESTS]),
        "fc-b": fake_cloud("fc-b", [JUMPS]),
        "fc-c": fake_cloud("fc-c", [SYNTHESIS]),
    }
    llms.update(scripted or {})
    local = local or FakeLLM(["An answer about the dog [1]."])
    provider = FakeCloud(models=llms)
    models = ModelChoices(local, CloudSetup(((provider, tuple(llms)),), (), {"fakecloud": "FakeCloud"}))
    panels = create_panel_choices(models, EnsembleSettings(True, ("fc-a", "fc-b"), "fc-c", default=default))
    questions = QuestionAnsweringService(library.settings, library.retrieval, models)
    summarizer = ChapterSummarizer(
        library.settings, models, library.catalog, library.processed, library.summary_documents, library.retrieval
    )
    container = Container(
        settings=library.settings,
        environment=EnvironmentSettings(),
        runtime=library.runtime,
        health=HealthService(
            library.settings, library.runtime, library.server, library.indexes, models=models, panels=panels
        ),
        indexes=library.indexes,
        books=library.books,
        library=library.library,
        resets=library.resets,
        retrieval=library.retrieval,
        questions=questions,
        summaries=summarizer,
        models=models,
        panels=panels,
        ensemble_answers=EnsembleAnswering(library.settings, questions, panels),
        ensemble_summaries=EnsembleSummarizer(library.settings, summarizer, panels),
        vault=vault_over(library, vault_root, questions, summarizer, panels),
    )
    return build_interface(container), {**llms, "local": local}


def handler_named(interface, name):
    """The first event handler of that name: the Chat tab's, of those both tabs have."""
    return next(fn.fn for fn in interface.fns.values() if handler_name(fn) == name)


def labelled(interface, kind, label):
    return [block for block in interface.blocks.values() if isinstance(block, kind) and block.label == label]


def ask_ensemble(interface, members=("fc-a", "fc-b"), synthesizer="fc-c"):
    ask = handler(interface, "ask")
    return list(
        ask(
            "Where is the dog?",
            [],
            formatting.ALL_CHAPTERS,
            "Same as the question",
            "<ensemble>",
            [],
            list(members),
            synthesizer,
        )
    )


def file_of(update):
    """The final answer's file in an update: its name, its text and its download button."""
    return update[5:8]


def places_of(update):
    """Each member's place in an update, in the panel's order: its accordion, its box, its file's
    name and text, and its download button."""
    rest = update[8:]
    return [rest[index : index + 5] for index in range(0, len(rest), 5)]


def boxes_of(update):
    return [place[1] for place in places_of(update)]


def box_texts(updates, index):
    """What a member's box read, update after update, leaving out the updates that left it alone."""
    return [boxes_of(update)[index] for update in updates if isinstance(boxes_of(update)[index], str)]


def statuses(updates):
    return [update[0] for update in updates if isinstance(update[0], str)]


def test_with_the_ensemble_off_the_tabs_and_the_ask_endpoint_are_as_before(cloud_interface):
    [dropdown, *_] = model_dropdowns(cloud_interface)
    [ask] = [fn for fn in cloud_interface.fns.values() if fn.api_name == "ask"]

    assert ("Ensemble", "<ensemble>") not in dropdown.choices
    assert not labelled(cloud_interface, gr.Dropdown, "Panel") and not labelled(
        cloud_interface, gr.Dropdown, "Synthesizer"
    )
    assert not labelled(cloud_interface, gr.Accordion, MEMBERS_PROMPT_LABEL)
    assert [component.label for component in ask.inputs] == [
        "Question",
        "Books",
        "Chapter",
        "Answer in",
        "Model",
        "If it fails, then",
    ]
    # Today's five, and the answer's download: its two hidden boxes and its button (specs/016-obsidian-vault, FR-005).
    assert len(ask.outputs) == 8


def test_with_the_ensemble_on_it_ends_the_model_choice_and_the_local_model_is_still_picked(library):
    interface, _ = ensemble_interface(library)
    [dropdown, *_] = model_dropdowns(interface)
    [ask] = [fn for fn in interface.fns.values() if fn.api_name == "ask"]

    assert dropdown.choices == [
        ("fake-llm · local", "fake-llm"),
        ("fc-a · FakeCloud", "fc-a"),
        ("fc-b · FakeCloud", "fc-b"),
        ("fc-c · FakeCloud", "fc-c"),
        ("Ensemble", "<ensemble>"),
    ]
    assert dropdown.value == "fake-llm"
    assert [component.label for component in ask.inputs][-2:] == ["Panel", "Synthesizer"]
    assert len(ask.outputs) == 5 + 3 + 5 * 4
    assert labelled(interface, gr.Accordion, MEMBERS_PROMPT_LABEL)


def test_picking_the_ensemble_hides_the_fallbacks_and_shows_its_panel_its_synthesizer_and_the_notice(library):
    interface, _ = ensemble_interface(library)
    [panel, *_] = labelled(interface, gr.Dropdown, "Panel")
    [synthesizer, *_] = labelled(interface, gr.Dropdown, "Synthesizer")

    fallbacks, notice, shown_panel, shown_synthesizer = handler_named(interface, "on_model_pick")(
        "<ensemble>", ["fc-a", "fc-b"], "fc-c"
    )
    back = handler_named(interface, "on_model_pick")("fake-llm", ["fc-a", "fc-b"], "fc-c")

    assert (panel.value, synthesizer.value) == (["fc-a", "fc-b"], "fc-c")
    assert not panel.visible and not synthesizer.visible
    assert synthesizer.choices == [("fake-llm · local", "fake-llm"), ("fc-c · FakeCloud", "fc-c")]
    assert not fallbacks.visible
    assert shown_panel.visible and shown_synthesizer.visible
    assert notice.visible
    assert notice.value == (
        "The question and the passages found go to FakeCloud: fc-a and fc-b, which answer it each on their own. "
        "Their answers, with the question and the passages, then go to FakeCloud: fc-c, which writes the final "
        "answer. If a member fails, the final answer is written from the others'. If every member fails, fake-llm "
        "answers alone, locally. If fc-c fails, you get the members' answers, without a final one."
    )
    assert not back[2].visible and not back[3].visible and not back[1].visible


def test_a_change_updates_the_notice_and_a_refused_choice_is_refused_when_asked(library, tmp_path):
    library.add(tmp_path)
    interface, llms = ensemble_interface(library)

    synthesizer, notice = handler_named(interface, "on_members_pick")("<ensemble>", ["fc-a", "fc-b", "fc-c"], "fc-c")
    changed = handler_named(interface, "on_synthesizer_pick")("<ensemble>", ["fc-a", "fc-b", "fc-c"], "fake-llm")
    refused = handler_named(interface, "on_members_pick")("<ensemble>", ["fc-a"], "fc-c")[1]

    assert (synthesizer.value, synthesizer.choices) == (None, [("fake-llm · local", "fake-llm")])
    assert notice.value.startswith("Name the model that writes the final answer. Offered: fake-llm (local), ")
    assert "then go to fake-llm, locally, which writes the final answer." in changed.value
    assert refused.value.startswith("A panel needs two or more models. Offered: ")
    with pytest.raises(gr.Error, match="A panel needs two or more models"):
        ask_ensemble(interface, members=["fc-a"])
    assert all(llm.calls == [] for llm in llms.values())


# The tabs opening on the ensemble (specs/015-ensemble-default, contracts/interface.md)

OPENS_ON_THE_ENSEMBLE = "The ensemble unless you pick another for this tab."
OPENS_ON_THE_LOCAL_MODEL = "The local model unless you pick another for this tab."


def openings(interface):
    """The page-load events that open a tab on the ensemble, in the tabs' order: Chat, then
    Summarization."""
    return [fn for fn in interface.fns.values() if handler_name(fn) == "on_page_load"]


def model_picks(interface):
    """Each tab's event for a pick of the Model, in the tabs' order."""
    return [fn for fn in interface.fns.values() if handler_name(fn) == "on_model_pick"]


def test_with_the_default_on_the_chat_tab_opens_on_the_ensemble_with_its_notice_in_one_update(library):
    interface, _ = ensemble_interface(library, default=True)
    chat, *_ = openings(interface)
    [pick, _] = model_picks(interface)
    [model, _] = model_dropdowns(interface)
    [synthesizer, _] = labelled(interface, gr.Dropdown, "Synthesizer")

    opened_model, fallbacks, notice, panel, shown_synthesizer = chat.fn()
    picked_notice = pick.fn("<ensemble>", ["fc-a", "fc-b"], "fc-c")[1]

    assert (interface._id, "load") in chat.targets and chat.api_visibility == "private"
    # It reads nothing from the page, so that every load starts over, whatever was picked before.
    assert chat.inputs == []
    assert [block._id for block in chat.outputs] == [model._id, *(block._id for block in pick.outputs)]
    assert opened_model.value == "<ensemble>"
    assert (fallbacks.choices, fallbacks.value, fallbacks.visible) == ([], [], False)
    assert panel.visible and shown_synthesizer.visible
    assert notice.visible and notice.value == picked_notice.value
    assert notice.value.startswith("The question and the passages found go to FakeCloud: fc-a and fc-b")
    assert synthesizer.value == "fc-c"
    assert synthesizer.choices == [("fake-llm · local", "fake-llm"), ("fc-c · FakeCloud", "fc-c")]


def test_with_the_default_on_the_model_is_still_built_on_the_local_model_and_says_what_the_tab_opens_on(library):
    """The API's default for the Model is its value at build (research.md R3): it stays local."""
    interface, _ = ensemble_interface(library, default=True)

    assert [dropdown.value for dropdown in model_dropdowns(interface)] == ["fake-llm", "fake-llm"]
    assert [dropdown.info for dropdown in model_dropdowns(interface)] == [OPENS_ON_THE_ENSEMBLE] * 2


def test_with_the_default_on_the_model_is_locked_until_the_opening_picks_the_ensemble(library):
    """The opening sets the Model whatever it holds, so a pick made before it arrived would be lost
    (.specify/bugs/page-load-keeps-pick): none can be made until then."""
    interface, _ = ensemble_interface(library, default=True)
    chat, summarization = openings(interface)

    opened = [opening.fn()[0] for opening in (chat, summarization)]

    assert [dropdown.interactive for dropdown in model_dropdowns(interface)] == [False, False]
    assert [(model.value, model.interactive) for model in opened] == [("<ensemble>", True)] * 2


def test_a_question_asked_from_the_opened_tab_goes_to_the_panel_and_the_synthesizer(library, tmp_path):
    library.add(tmp_path)
    interface, llms = ensemble_interface(library, default=True)
    chat, *_ = openings(interface)
    opened_model, _, _, _, _ = chat.fn()
    [panel, _] = labelled(interface, gr.Dropdown, "Panel")
    [synthesizer, _] = labelled(interface, gr.Dropdown, "Synthesizer")

    ask_ensemble(interface, members=panel.value, synthesizer=synthesizer.value)

    assert opened_model.value == "<ensemble>"
    assert all(llms[name].calls for name in ("fc-a", "fc-b", "fc-c"))
    assert llms["local"].calls == []


def test_with_the_default_off_no_tab_opens_on_the_ensemble(library, cloud_interface):
    interface, _ = ensemble_interface(library)

    assert openings(interface) == [] and openings(cloud_interface) == []
    assert [dropdown.info for dropdown in model_dropdowns(interface)] == [OPENS_ON_THE_LOCAL_MODEL] * 2
    assert [dropdown.info for dropdown in model_dropdowns(cloud_interface)] == [OPENS_ON_THE_LOCAL_MODEL] * 2
    # Nothing to wait for, so nothing locked: the Model can be picked from the first draw.
    assert [dropdown.interactive for dropdown in model_dropdowns(interface)] == [None, None]
    assert [dropdown.interactive for dropdown in model_dropdowns(cloud_interface)] == [None, None]


def endpoint_defaults(interface, name):
    """Each input's default as the API publishes it: what a call that leaves the input out gets."""
    parameters = interface.get_api_info()["named_endpoints"][f"/{name}"]["parameters"]
    return {parameter["label"]: parameter["parameter_default"] for parameter in parameters}


def test_with_the_default_on_a_call_that_names_no_model_still_goes_to_the_local_model(library):
    """specs/015-ensemble-default FR-010: only the page opens on the ensemble."""
    interface, _ = ensemble_interface(library, default=True)
    ask, summarize = endpoint_defaults(interface, "ask"), endpoint_defaults(interface, "summarize")

    assert ask["Model"] == summarize["Model"] == "fake-llm"
    assert (ask["Panel"], ask["Synthesizer"]) == (["fc-a", "fc-b"], "fc-c")
    assert summarize["Summary type"] == "comprehensive"
    assert not [name for name in interface.get_api_info()["named_endpoints"] if "page_load" in name]


def test_each_member_writes_into_its_own_box_then_ends_with_its_sources_and_numbers(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library)

    updates = ask_ensemble(interface)

    found = next(index for index, update in enumerate(updates) if str(update[0]).startswith("Found"))
    assert updates[found][0].endswith(" passages. Asking fc-a (FakeCloud) and fc-b (FakeCloud)…")
    first, second, *_ = places_of(updates[found])
    assert (first[0].label, first[0].visible, first[0].open, first[1]) == (
        "fc-a · FakeCloud: writing…",
        True,
        False,
        "Writing…",
    )
    assert (second[0].label, second[0].visible, second[1]) == ("fc-b · FakeCloud: writing…", True, "Writing…")
    texts = box_texts(updates[found + 1 :], 0)
    assert texts[0] == "Alpha "
    assert texts[-1].startswith(f"{RESTS}\n\n- **[1]**")
    assert re.search(r"\n\n\d+\.\d s · 100 tokens read, 20 generated$", texts[-1])


def test_with_no_passage_that_fits_no_member_ever_shows_as_writing(library, tmp_path):
    # The synthesizer's window holds no passage, so none fits for anyone, and no member is asked
    # (Edge Cases): its accordion never shows, not even for a moment.
    library.add(tmp_path)
    interface, llms = ensemble_interface(library, {"fc-c": fake_cloud("fc-c", [SYNTHESIS], context_size=10)})

    updates = ask_ensemble(interface)

    assert not any(
        isinstance(place[0], gr.Accordion) and place[0].visible for update in updates for place in places_of(update)
    )
    assert not any("Asking" in status for status in statuses(updates))
    assert updates[-1][1] == NOTHING_RETRIEVED
    assert all(llm.calls == [] for llm in llms.values())


def test_a_members_box_says_when_it_found_nothing_or_stopped_at_its_limit(library, tmp_path):
    library.add(tmp_path)
    scripted = {
        "fc-a": fake_cloud("fc-a", [f"{NO_EVIDENCE_MARKER} The passages don't say where."]),
        "fc-b": fake_cloud("fc-b", ["The dog is in the"], finish_reasons=["length"]),
    }
    interface, _ = ensemble_interface(library, scripted)

    updates = ask_ensemble(interface)

    assert re.fullmatch(
        r"The passages don't say where\.\n\nFound no answer in the passages\.\n\n"
        r"\d+\.\d s · 100 tokens read, 20 generated",
        box_texts(updates, 0)[-1],
    )
    assert box_texts(updates, 1)[-1].startswith("The dog is in the\n\n⚠️ Stopped at its token limit.")


def test_an_abstaining_members_box_warns_of_the_sources_it_invented(library, tmp_path):
    library.add(tmp_path)
    scripted = {"fc-a": fake_cloud("fc-a", [f"{NO_EVIDENCE_MARKER} They only say it is a dog [1][7]."])}
    interface, _ = ensemble_interface(library, scripted)

    box = box_texts(ask_ensemble(interface), 0)[-1]

    # As an answer's sources warn, and as `ask` prints it (FR-015, Edge Cases).
    assert "Found no answer in the passages.\n\n- **[1]**" in box
    assert "\n\n⚠️ The model cited sources that don't exist: 7.\n\n" in box


def test_a_failed_members_text_is_withdrawn_and_the_failure_said(library, tmp_path):
    library.add(tmp_path)
    failing = fake_cloud("fc-a", fail=fake_rate_limit("fc-a"), text_before_failure="Half an")
    interface, _ = ensemble_interface(library, {"fc-a": failing, "fc-b": fake_cloud("fc-b", [JUMPS], delay=0.3)})

    updates = ask_ensemble(interface)

    assert "Half an " in box_texts(updates, 0)
    assert re.fullmatch(r"⚠️ Failed after \d+\.\d s: it limited the rate\.", box_texts(updates, 0)[-1])
    assert "⚠️ fc-a (FakeCloud) failed: it limited the rate. Waiting for fc-b (FakeCloud)…" in statuses(updates)
    status = statuses(updates)[-1]
    assert status.startswith("Synthesized by fc-c (FakeCloud) from 1 answer in **")
    assert status.endswith("\n\n⚠️ fc-a (FakeCloud) failed: it limited the rate.")


def test_a_synthesis_streams_into_the_main_box_with_its_sources(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, {"fc-b": fake_cloud("fc-b", [JUMPS], delay=0.2)})

    updates = ask_ensemble(interface)

    assert (
        "fc-a (FakeCloud) answered in " in statuses(updates)[2]
        and "Waiting for fc-b (FakeCloud)…" in statuses(updates)[2]
    )
    assert "fc-c (FakeCloud) is writing the final answer from 2 answers…" in statuses(updates)
    status, text, sources, passages, full, *_ = updates[-1]
    assert re.match(r"Synthesized by fc-c \(FakeCloud\) from 2 answers in \*\*\d+\.\d s\*\* · 20 tokens at", status)
    assert text == SYNTHESIS
    assert "**[1]**" in sources and ">" in passages
    assert isinstance(full, EnsembleAnswer)
    assert all(part == gr.skip() for place in places_of(updates[-1]) for part in place)
    shown = " ".join(statuses(updates) + box_texts(updates, 0) + box_texts(updates, 1)).casefold()
    assert not any(word in shown for word in ("score", "rank", "best", "winner"))


def test_a_synthesis_at_its_limit_is_shown_with_a_warning(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(
        library, {"fc-c": fake_cloud("fc-c", ["The dog jumps"], finish_reasons=["length"])}
    )

    status, text, *_ = ask_ensemble(interface)[-1]

    assert text == "The dog jumps"
    assert status.endswith(
        "\n\n⚠️ The final answer stopped at its token limit: raise max_tokens in config/generation.yaml."
    )


def test_when_every_member_found_nothing_the_synthesizer_isnt_asked(library, tmp_path):
    library.add(tmp_path)
    scripted = {
        "fc-a": fake_cloud("fc-a", [f"{NO_EVIDENCE_MARKER} Nothing."]),
        "fc-b": fake_cloud("fc-b", [f"{NO_EVIDENCE_MARKER} Nothing either."]),
    }
    interface, llms = ensemble_interface(library, scripted)

    status, text, sources, *_ = ask_ensemble(interface)[-1]

    assert text == "No member of the panel found the answer in the passages."
    assert status.startswith("No member found the answer in the passages, so fc-c (FakeCloud) wasn't asked. In **")
    assert sources == "No member of the panel found an answer in the selected books."
    assert llms["fc-c"].calls == []


def test_when_every_member_fails_the_local_model_answers_alone(library, tmp_path):
    library.add(tmp_path)
    scripted = {
        "fc-a": fake_cloud("fc-a", fail=fake_rate_limit("fc-a")),
        "fc-b": fake_cloud("fc-b", fail=fake_rate_limit("fc-b")),
    }
    interface, _ = ensemble_interface(library, scripted)

    updates = ask_ensemble(interface)

    assert "⚠️ Every member failed. fake-llm is answering alone, locally…" in statuses(updates)
    status, text, *_ = updates[-1]
    assert text == "An answer about the dog [1]."
    assert status.startswith("Answered by fake-llm (local) in **")
    assert status.endswith(
        "\n\n⚠️ fc-a (FakeCloud) failed: it limited the rate.\n\n⚠️ fc-b (FakeCloud) failed: it limited the rate."
    )


def test_when_the_synthesizer_fails_the_members_answers_stand_without_a_final_one(library, tmp_path):
    library.add(tmp_path)
    failing = fake_cloud("fc-c", fail=fake_rate_limit("fc-c"), text_before_failure="The dog")
    interface, _ = ensemble_interface(library, {"fc-c": failing})

    updates = ask_ensemble(interface)

    status, text, sources, *_ = updates[-1]
    assert text == ""
    assert status == (
        "⚠️ fc-c (FakeCloud) failed: it limited the rate. The members' answers are below; no final answer was written."
    )
    assert box_texts(updates, 0)[-1].startswith(RESTS)


def test_a_failed_member_is_in_the_last_status_whatever_the_outcome(library, tmp_path):
    library.add(tmp_path)
    abstained = {
        "fc-a": fake_cloud("fc-a", [f"{NO_EVIDENCE_MARKER} Nothing."]),
        "fc-b": fake_cloud("fc-b", fail=fake_rate_limit("fc-b")),
    }
    failed = {
        "fc-a": fake_cloud("fc-a", fail=fake_rate_limit("fc-a")),
        "fc-c": fake_cloud("fc-c", fail=fake_rate_limit("fc-c")),
    }

    for scripted, first in (
        (abstained, "No member found the answer in the passages, so fc-c (FakeCloud) wasn't asked."),
        (failed, "⚠️ fc-c (FakeCloud) failed: it limited the rate. The members' answers are below;"),
    ):
        interface, _ = ensemble_interface(library, scripted)
        status, *_ = ask_ensemble(interface)[-1]

        # Said in the status that stays, as the other outcomes and the Summarization report say it (FR-023).
        assert status.startswith(first)
        member = "fc-b" if scripted is abstained else "fc-a"
        assert status.endswith(f"\n\n⚠️ {member} (FakeCloud) failed: it limited the rate.")


def test_when_nothing_fits_the_answer_names_the_synthesizer_and_no_box_shows(library, tmp_path):
    library.add(tmp_path)
    interface, llms = ensemble_interface(library, {"fc-c": fake_cloud("fc-c", context_size=2000)})

    last = ask_ensemble(interface)[-1]
    status, text, sources, passages, full, *_ = last

    assert text == "The selected sources hold no passage that could answer this question."
    assert status.startswith("Answered in **")
    assert full.final.model == "fc-c"
    assert all(not place[0].visible for place in places_of(last))
    assert not file_of(last)[2].interactive
    assert all(llm.calls == [] for llm in llms.values())
    # The Research tab says no model was asked, rather than naming the synthesizer as the one (FR-026).
    run, *_ = research(interface, full)
    assert "| LLM | none: no passage fitted, so no model was asked |" in run


def test_a_synthesis_that_abstains_is_shown_as_one_and_the_members_boxes_stay(library, tmp_path):
    library.add(tmp_path)
    abstaining = fake_cloud("fc-c", [f"{NO_EVIDENCE_MARKER} The source doesn't contain enough information."])
    interface, _ = ensemble_interface(library, {"fc-c": abstaining})

    updates = ask_ensemble(interface)

    _, text, sources, *_ = updates[-1]
    assert text == "The source doesn't contain enough information."
    assert "found no answer" in sources
    assert box_texts(updates, 0)[-1].startswith(RESTS)
    assert box_texts(updates, 1)[-1].startswith(JUMPS)


def last_place(updates, index):
    """A member's place as the last update that titled its accordion left it."""
    shown = [
        places_of(update)[index]
        for update in updates
        if isinstance(places_of(update)[index][0], gr.Accordion) and places_of(update)[index][0].label
    ]
    return shown[-1]


def test_each_member_ends_in_a_closed_accordion_named_for_its_model_offering_its_answer(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library)

    updates = ask_ensemble(interface)

    for index, (model, text) in enumerate((("fc-a", RESTS), ("fc-b", JUMPS))):
        accordion, box, name, file_text, button = last_place(updates, index)
        assert re.fullmatch(rf"{model} · FakeCloud: answered in \d+\.\d s", accordion.label)
        # Gradio sends only what an update was given: the accordion stays as the reader left it,
        # closed when the request started.
        assert "open" not in accordion.constructor_args
        assert box.startswith(text)
        assert (name, button.interactive) == (f"answer_where-is-the-dog_{model}.md", True)
        assert file_text.startswith(f"# Where is the dog?\n\n{text}\n\n## Sources\n\n- [1] ")
        assert file_text.endswith(
            f"\n\n---\n\nWritten by `{model}`, a cloud model from FakeCloud, as a member of the ensemble's panel.\n"
        )
    name, file_text, button = file_of(updates[-1])
    assert (name, button.interactive) == ("answer_where-is-the-dog.md", True)
    assert file_text.startswith(f"# Where is the dog?\n\n{SYNTHESIS}\n\n## Sources\n\n- [1] ")
    assert file_text.endswith(
        "Synthesized by `fc-c`, a cloud model from FakeCloud, from answers by `fc-a` (FakeCloud) and `fc-b` "
        "(FakeCloud).\n"
    )


def test_a_member_whose_reply_came_back_without_text_shows_the_tokens_it_spent(library, tmp_path):
    library.add(tmp_path)
    # Its whole limit spent on reasoning: its reply came back to its end, and was billed (FR-015, FR-034).
    empty = fake_cloud("fc-a", [""], finish_reasons=[FINISHED_BY_LENGTH])
    interface, _ = ensemble_interface(library, {"fc-a": empty})

    updates = ask_ensemble(interface)

    box = box_texts(updates, 0)[-1]
    assert re.fullmatch(r"⚠️ Failed after \d+\.\d s: it gave no answer\.\n\n100 tokens read, 20 generated", box)
    failed = "\n\n⚠️ fc-a (FakeCloud) failed: it gave no answer, after reading 100 tokens and generating 20."
    assert statuses(updates)[-1].endswith(failed)
    run = research(interface, updates[-1][4])[0]
    member = r"\| Member \| `fc-a` \(FakeCloud\): failed after \d+\.\d s: it gave no answer, 100 \+ 20 tokens \|"
    assert re.search(member, run)


def test_a_synthesizer_whose_reply_came_back_without_text_shows_the_tokens_it_spent(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, {"fc-c": fake_cloud("fc-c", [""], finish_reasons=[FINISHED_BY_LENGTH])})

    updates = ask_ensemble(interface)

    assert updates[-1][0] == (
        "⚠️ fc-c (FakeCloud) failed: it gave no answer, after reading 100 tokens and generating 20. "
        "The members' answers are below; no final answer was written."
    )
    run = research(interface, updates[-1][4])[0]
    assert "| LLM | `fc-c` (FakeCloud) failed: it gave no answer, 100 + 20 tokens |" in run


def test_a_failures_tokens_are_said_only_when_its_reply_was_counted():
    # A local model's reply that came back without text is counted too, as its answer's tokens are (FR-015).
    models = ModelChoices.local_only(FakeLLM(model="local-model"))
    counted = Attempt("local-model", "ollama", FailureReason.NO_ANSWER, prompt_tokens=3401, completion_tokens=802)
    broken = Attempt("local-model", "ollama", FailureReason.UNREACHABLE)

    line = "local-model (local) failed: it gave no answer, after reading 3,401 tokens and generating 802."
    assert formatting.answer_attempt_line(counted, models) == line
    assert formatting.answer_attempt_line(counted, models, separators=False) == line.replace("3,401", "3401")
    assert formatting.answer_attempt_line(broken, models) == "local-model (local) failed: it can't be reached."


def test_a_failed_member_is_titled_as_failed_and_offers_nothing(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, {"fc-a": fake_cloud("fc-a", fail=fake_rate_limit("fc-a"))})

    updates = ask_ensemble(interface)

    accordion, box, name, file_text, button = last_place(updates, 0)
    assert accordion.label == "⚠️ fc-a · FakeCloud: failed"
    assert re.fullmatch(r"⚠️ Failed after \d+\.\d s: it limited the rate\.", box)
    assert (name, file_text, button.interactive) == ("", "", False)
    assert file_of(updates[-1])[2].interactive
    assert file_of(updates[-1])[1].endswith("from answers by `fc-b` (FakeCloud).\n")


def test_without_a_final_answer_the_members_answers_are_still_offered(library, tmp_path):
    library.add(tmp_path)
    failing = fake_cloud("fc-c", fail=fake_rate_limit("fc-c"))
    abstaining = {
        "fc-a": fake_cloud("fc-a", [f"{NO_EVIDENCE_MARKER} Nothing."]),
        "fc-b": fake_cloud("fc-b", [f"{NO_EVIDENCE_MARKER} Nothing either."]),
    }

    for scripted, title in (({"fc-c": failing}, "answered in"), (abstaining, "found no answer")):
        interface, _ = ensemble_interface(library, scripted)
        updates = ask_ensemble(interface)

        assert not file_of(updates[-1])[2].interactive and file_of(updates[-1])[0] == ""
        for index in (0, 1):
            accordion, _, name, _, button = last_place(updates, index)
            assert title in accordion.label and button.interactive and name.endswith(f"_fc-{'ab'[index]}.md")


def test_a_single_models_answer_is_offered_too_and_hides_the_members(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library)
    ask = handler(interface, "ask")

    updates = list(
        ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question", "fake-llm", [], [], None)
    )

    assert all(not place[0].visible for place in places_of(updates[0]))
    name, file_text, button = file_of(updates[-1])
    assert (name, button.interactive) == ("answer_where-is-the-dog.md", True)
    assert file_text.endswith("\n\n---\n\nWritten by `fake-llm`, a local model.\n")


def test_with_the_ensemble_off_and_no_vault_a_single_models_answer_can_be_downloaded(
    cloud_interface, library, tmp_path
):
    """specs/016-obsidian-vault FR-005, in place of specs/013's "the chat tab offers no download"."""
    library.add(tmp_path)
    ask = handler(cloud_interface, "ask")

    updates = list(ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question", "fc-b"))

    assert button_labelled(cloud_interface, "Download the answer").interactive is False
    assert not button_labelled(cloud_interface, "Save to vault")
    assert updates[0][5:] == ("", "", updates[0][7]) and updates[0][7].interactive is False
    answer = updates[-1][4]
    name, text, button = updates[-1][5:]
    file = QuestionAnsweringService(library.settings, library.retrieval, cloud_models()).answer_file(answer)
    assert (name, text) == (file.name, file.text) and button.interactive is True


def research(interface, answer):
    return handler_named(interface, "on_any_answer")(answer)


def test_the_research_tab_shows_the_synthesis_the_members_and_their_prompt(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, {"fc-b": fake_cloud("fc-b", fail=fake_rate_limit("fc-b"))})
    answer = ask_ensemble(interface)[-1][4]

    run, rows, context, thinking, members, members_shown = research(interface, answer)

    assert members_shown.visible is True
    assert "| LLM | `fc-c` (FakeCloud), from the panel's answers |" in run
    assert re.search(r"\| Member A \| `fc-a` \(FakeCloud\): answered, \d+\.\d s, 100 \+ 20 tokens \|", run)
    assert re.search(r"\| Member \| `fc-b` \(FakeCloud\): failed after \d+\.\d s: it limited the rate \|", run)
    assert "| Generated tokens | 20 |" in run
    assert rows
    assert "Answers written from these passages:" in context
    assert "Question: Where is the dog?" in members and "Answers written" not in members
    assert thinking.value == "some reasoning"
    member_rows = [line for line in run.splitlines() if line.startswith("| Member")]
    assert not any(word in " ".join(member_rows).casefold() for word in ("score", "rank", "best", "winner"))


@pytest.mark.parametrize(
    ("scripted", "llm"),
    [
        (
            {
                "fc-a": fake_cloud("fc-a", [f"{NO_EVIDENCE_MARKER} Nothing."]),
                "fc-b": fake_cloud("fc-b", [f"{NO_EVIDENCE_MARKER} No."]),
            },
            "| LLM | none: every member found no answer, so `fc-c` wasn't asked |",
        ),
        (
            {"fc-c": fake_cloud("fc-c", fail=fake_rate_limit("fc-c"))},
            "| LLM | `fc-c` (FakeCloud) failed: it limited the rate |",
        ),
        (
            {
                "fc-a": fake_cloud("fc-a", fail=fake_rate_limit("fc-a")),
                "fc-b": fake_cloud("fc-b", fail=fake_rate_limit("fc-b")),
            },
            "| LLM | `fake-llm`, alone, after every member failed |",
        ),
    ],
    ids=["all abstained", "synthesizer failed", "local alone"],
)
def test_the_research_tab_says_who_wrote_the_final_answer_whatever_the_outcome(library, tmp_path, scripted, llm):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, scripted)
    answer = ask_ensemble(interface)[-1][4]

    run, _, context, _, members, members_shown = research(interface, answer)

    assert llm in run
    assert members_shown.visible is True
    assert run.count("| Member") == 2
    assert "Question: Where is the dog?" in members, "the members' prompt, even when every member failed"
    if answer.synthesis_messages:
        assert "Answers written from these passages:" in context
    if answer.outcome.value == "all abstained":
        assert context == ""


def test_when_the_local_model_answers_alone_in_context_marks_its_own_passages(library, tmp_path):
    library.add(tmp_path)
    failing = {name: fake_cloud(name, fail=fake_rate_limit(name)) for name in ("fc-a", "fc-b")}
    interface, _ = ensemble_interface(library, failing)
    answer = ask_ensemble(interface)[-1][4]
    assert len(answer.passages) > 1
    # Its own window held fewer passages than everyone shared.
    answer = dataclasses.replace(answer, final=dataclasses.replace(answer.final, passages=answer.final.passages[:1]))

    _, rows, *_ = research(interface, answer)

    assert [row[0] for row in rows if row[0]] == ["[1]"]


def test_the_research_tab_still_shows_a_single_models_answer(library, tmp_path):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library)
    ask = handler(interface, "ask")
    answer = list(
        ask("Where is the dog?", [], formatting.ALL_CHAPTERS, "Same as the question", "fake-llm", [], [], None)
    )[-1][4]

    run, _, context, _, members, members_shown = research(interface, answer)

    assert "| LLM | `fake-llm` |" in run
    assert "Question: Where is the dog?" in context
    # A single model's answer has no members: the accordion of their prompt is hidden (FR-033).
    assert members == ""
    assert members_shown.visible is False
    [accordion] = labelled(interface, gr.Accordion, MEMBERS_PROMPT_LABEL)
    assert accordion.visible is False, "hidden until an ensemble's answer"
    assert research(interface, None)[-1].visible is False


# The ensemble in the Summarization tab (specs/013-llm-ensemble, contracts/interface.md, "The Summarization tab")

SUMMARY_A = "## Chapter overview\nAlpha says the quick brown fox jumps over the lazy dog."
SUMMARY_B = "## Chapter overview\nBeta says the fox goes back to the forest to rest for the day."
SUMMARY_FINAL = "## Chapter overview\nThe quick brown fox jumps over the lazy dog, then rests in the forest."


def summary_models(**changes):
    scripted = {
        "fc-a": fake_cloud("fc-a", [SUMMARY_A]),
        "fc-b": fake_cloud("fc-b", [SUMMARY_B]),
        "fc-c": fake_cloud("fc-c", [SUMMARY_FINAL]),
    }
    scripted.update(changes)
    return scripted


def summary_places(places):
    """Each member's place among the Summarization tab's outputs, as places_of() reads the Chat tab's."""
    return [places[index : index + 5] for index in range(0, len(places), 5)]


def summarize_with_ensemble(interface, library, tmp_path, members=("fc-a", "fc-b"), synthesizer="fc-c"):
    """The Summarization tab's last update: its handler yields while the models write."""
    book = library.add(tmp_path)
    summarize = handler(interface, "summarize")
    *_, last = summarize(book.book_id, 1, "brief", "Same as the book", "<ensemble>", [], list(members), synthesizer)
    return last


def test_a_summary_whose_page_closed_while_the_members_wrote_asks_no_synthesizer(library, tmp_path):
    interface, llms = ensemble_interface(library, summary_models())
    book = library.add(tmp_path)
    summarize = handler(interface, "summarize")

    updates = summarize(book.book_id, 1, "brief", "Same as the book", "<ensemble>", [], ["fc-a", "fc-b"], "fc-c")
    waiting = next(updates)
    # Gradio stops a generator at its next yield once the page is gone, and a plain handler never.
    updates.close()

    assert all(part == gr.skip() for part in waiting)
    assert llms["fc-c"].calls == []


def test_with_the_ensemble_off_the_summarization_tab_is_as_before(interface):
    [summarize] = [fn for fn in interface.fns.values() if fn.api_name == "summarize"]

    assert not labelled(interface, gr.Accordion, "The panel's summaries")
    assert [component.label for component in summarize.inputs] == [
        "Book",
        "Chapter",
        "Summary type",
        "Write in",
        "Model",
        "If it fails, then",
    ]
    assert len(summarize.outputs) == 5


def test_the_summarization_tab_offers_the_ensemble_with_a_notice_about_the_chapter(library):
    interface, _ = ensemble_interface(library, summary_models())
    picks = [fn.fn for fn in interface.fns.values() if handler_name(fn) == "on_model_pick"]

    _, notice, shown_panel, _ = picks[1]("<ensemble>", ["fc-a", "fc-b"], "fc-c")

    assert len(picks) == 2
    assert notice.value.startswith(
        "The chapter's text goes to FakeCloud: fc-a and fc-b, which summarize it each on their own."
    )
    assert shown_panel.visible
    assert labelled(interface, gr.Dropdown, "Panel")[1].info == "Two or more models, each summarizing on its own."
    assert labelled(interface, gr.Dropdown, "Synthesizer")[1].info == "Writes the final summary from the panel's."


def test_with_the_default_on_the_summarization_tab_opens_on_the_ensemble_with_the_chapters_notice(library):
    """specs/015-ensemble-default, User Story 2."""
    interface, _ = ensemble_interface(library, summary_models(), default=True)
    [chat, summarization] = openings(interface)
    [chat_pick, pick] = model_picks(interface)
    [_, model] = model_dropdowns(interface)

    opened_model, fallbacks, notice, panel, synthesizer = summarization.fn()
    picked_notice = pick.fn("<ensemble>", ["fc-a", "fc-b"], "fc-c")[1]
    chat_pick.fn("fake-llm", ["fc-a", "fc-b"], "fc-c")  # each tab keeps its own choice

    assert (interface._id, "load") in summarization.targets and summarization.api_visibility == "private"
    assert summarization.inputs == []
    assert [block._id for block in summarization.outputs] == [model._id, *(block._id for block in pick.outputs)]
    assert opened_model.value == "<ensemble>" and not fallbacks.visible
    assert panel.visible and synthesizer.visible
    assert notice.value == picked_notice.value
    assert notice.value.startswith("The chapter's text goes to FakeCloud: fc-a and fc-b")
    assert summarization.fn()[0].value == "<ensemble>"
    assert chat.fn()[2].value.startswith("The question and the passages found go to")


def summary_type(interface):
    [radio] = labelled(interface, gr.Radio, "Summary type")
    return radio


@pytest.mark.parametrize("default", [False, True])
def test_the_summary_type_opens_on_comprehensive_whatever_the_ensembles_settings(library, interface, default):
    """specs/015-ensemble-default FR-008: the tab's opening value; `summarize` keeps standard."""
    opened, _ = ensemble_interface(library, default=default)

    assert summary_type(interface).value == "comprehensive"
    assert summary_type(opened).value == "comprehensive"


def test_without_a_comprehensive_type_the_summary_type_opens_with_none_picked(library, monkeypatch):
    monkeypatch.setattr(ChapterSummarizer, "summary_types", lambda self: ["brief", "standard"])

    interface, _ = ensemble_interface(library)

    assert summary_type(interface).value is None


def test_a_synthesized_summary_is_reported_and_offered_with_the_panels_summaries(library, tmp_path):
    interface, _ = ensemble_interface(library, summary_models())

    report, text, name, file_text, download, *places = summarize_with_ensemble(interface, library, tmp_path)
    (first, first_box, *_), (second, second_box, *_), *rest = summary_places(places)

    assert re.match(
        r"Synthesized by fc-c \(FakeCloud\) from 2 summaries, with the chapter's text, in 1 step and \d+ s\. "
        r"Cites \d+ passages?\. Read 100 tokens and generated 20\.",
        report,
    )
    assert text.startswith("## Chapter overview\nThe quick brown fox")
    assert name.endswith("_chapter_01_brief.md") and download.interactive
    assert file_text.endswith(
        "Synthesized by `fc-c`, a cloud model from FakeCloud, from summaries by `fc-a` (FakeCloud) and `fc-b` "
        "(FakeCloud).\n"
    )
    assert re.fullmatch(r"fc-a · FakeCloud: summarized in \d+ s", first.label) and first.visible and not first.open
    assert first_box.startswith("Read **") and "Alpha says the quick brown fox" in first_box
    assert second.label.startswith("fc-b · FakeCloud: summarized in ") and second.visible
    assert all(not place[0].visible for place in rest)


def test_a_step_at_its_token_limit_is_said_in_the_report_and_in_its_members_box(library, tmp_path):
    cut_off = {"finish_reasons": [FINISHED_BY_LENGTH]}
    scripted = {
        "fc-a": fake_cloud("fc-a", [SUMMARY_A], **cut_off),
        "fc-c": fake_cloud("fc-c", [SUMMARY_FINAL], **cut_off),
    }
    interface, _ = ensemble_interface(library, summary_models(**scripted))

    report, *outputs = summarize_with_ensemble(interface, library, tmp_path)
    (_, first_box, *_), (_, second_box, *_), *_ = summary_places(outputs[4:])

    # The synthesis's step and a member's, each said where its summary is, as a single model's (SC-012).
    warning = "⚠️ 1 step hit the token limit: raise it in the configuration."
    assert report.startswith("Synthesized by fc-c (FakeCloud)") and warning in report
    assert warning in first_box
    assert "hit the token limit" not in second_box


def test_a_failed_member_has_its_line_in_the_report_and_its_box(library, tmp_path):
    interface, _ = ensemble_interface(
        library, summary_models(**{"fc-b": fake_cloud("fc-b", fail=fake_rate_limit("fc-b"))})
    )

    report, *outputs = summarize_with_ensemble(interface, library, tmp_path)
    _, second, *_ = summary_places(outputs[4:])

    assert report.startswith("Synthesized by fc-c (FakeCloud) from 1 summary, with the chapter's text")
    assert report.endswith("\n\n⚠️ fc-b (FakeCloud) failed at step 1: it limited the rate.")
    assert second[0].label == "⚠️ fc-b · FakeCloud: failed"
    assert second[1] == "⚠️ fc-b (FakeCloud) failed at step 1: it limited the rate."
    assert (second[2], second[3], second[4].interactive) == ("", "", False)


def test_when_the_synthesizer_fails_there_is_nothing_to_download_and_the_members_summaries_show(library, tmp_path):
    interface, _ = ensemble_interface(
        library, summary_models(**{"fc-c": fake_cloud("fc-c", fail=fake_rate_limit("fc-c"))})
    )

    report, text, name, _, download, *places = summarize_with_ensemble(interface, library, tmp_path)
    first, second, *_ = summary_places(places)

    # The chapter fitted, so it went with the summaries, and the report says so (FR-009, FR-021).
    assert report == (
        "⚠️ fc-c (FakeCloud) failed at step 1: it limited the rate. It was asked with the members' summaries and "
        "the chapter's text. The members' summaries are below; no final summary was written, so there is nothing "
        "to download."
    )
    assert (text, name) == ("", "")
    assert not download.interactive
    assert "Alpha says" in first[1] and "Beta says" in second[1]
    # Each member's summary is still offered, under its model's name: it is that model's own.
    assert first[2].endswith("_chapter_01_brief_fc-a.md") and first[4].interactive
    assert second[3].endswith("Written by `fc-b`, a cloud model from FakeCloud, as a member of the ensemble's panel.\n")


def test_when_every_member_fails_the_report_says_so_then_is_the_local_summarys_then_their_lines(library, tmp_path):
    failing = {name: fake_cloud(name, fail=fake_rate_limit(name)) for name in ("fc-a", "fc-b")}
    interface, _ = ensemble_interface(library, summary_models(**failing))

    report, text, _, file_text, download, *_ = summarize_with_ensemble(interface, library, tmp_path)

    alone, local = report.split("\n\n")[:2]
    assert alone == "⚠️ Every member failed, so `fake-llm` summarized the chapter alone, locally."
    assert local.startswith("Read **")
    assert report.endswith(
        "\n\n⚠️ fc-a (FakeCloud) failed at step 1: it limited the rate.\n\n⚠️ fc-b (FakeCloud) failed at step 1: it "
        "limited the rate."
    )
    assert download.interactive
    assert "Written by `fake-llm`, a local model, after every member of the panel failed" in file_text


def test_a_synthesis_without_the_chapter_says_so():
    final = summary(strategy="synthesis", model="fc-c", provider="fakecloud", steps=1)
    member = MemberSummary(0, "fc-a", "fakecloud", MemberOutcome.ANSWERED, summary(), None, 1.0)
    ensemble = EnsembleSummary(
        "book_001",
        "The Book",
        4,
        "Costs",
        "standard",
        None,
        (member,),
        (0,),
        "fc-c",
        "fakecloud",
        EnsembleOutcome.SYNTHESIZED,
        final,
        False,
        None,
        41.0,
    )

    report = formatting.ensemble_summary_report(ensemble, cloud_models())

    assert report.startswith(
        "Synthesized by fc-c (FakeCloud) from 1 summary, without the chapter's text, which didn't fit, in 1 step "
        "and 41 s."
    )


def failed_synthesis(order, read_chapter, failure):
    member = MemberSummary(0, "fc-a", "fakecloud", MemberOutcome.ANSWERED, summary(), None, 1.0)
    return EnsembleSummary(
        "book_001",
        "The Book",
        4,
        "Costs",
        "standard",
        None,
        (member,),
        order,
        "fc-c",
        "fakecloud",
        EnsembleOutcome.SYNTHESIZER_FAILED,
        None,
        read_chapter,
        failure,
        41.0,
    )


def test_a_failed_synthesis_asked_without_the_chapter_says_its_text_didnt_go():
    declined = Attempt("fc-c", "fakecloud", FailureReason.DECLINED, step=1)

    report = formatting.ensemble_summary_report(failed_synthesis((0,), False, declined), cloud_models())

    # The notice said the chapter may go: the report says it didn't (FR-009, FR-021).
    assert report.startswith(
        "⚠️ fc-c (FakeCloud) failed at step 1: it declined the request. It was asked with the members' summaries, "
        "without the chapter's text, which didn't fit. The members' summaries are below;"
    )


def test_a_synthesis_too_long_to_send_says_nothing_was_sent():
    too_long = Attempt("fc-c", "fakecloud", FailureReason.TOO_LONG, "the summaries don't fit its context")

    report = formatting.ensemble_summary_report(failed_synthesis((), True, too_long), cloud_models())

    # Never the provider's rejection of a request it didn't see, nor what it was asked with (FR-025).
    assert report.startswith(
        "⚠️ fc-c (FakeCloud) failed: the summaries don't fit its context, so nothing was sent. The members' "
        "summaries are below;"
    )


# Another panel or synthesizer for a tab's requests (specs/013-llm-ensemble, US3, FR-007)


def test_a_panel_changed_in_one_tab_is_that_tabs_alone(library, tmp_path):
    interface, llms = ensemble_interface(library, summary_models())
    book = library.add(tmp_path)
    ask = handler(interface, "ask")
    summarize = handler(interface, "summarize")

    *_, (_, _, _, _, answer, *_) = ask(
        "Where is the dog?",
        [],
        formatting.ALL_CHAPTERS,
        "Same as the question",
        "<ensemble>",
        [],
        ["fc-a", "fake-llm"],
        "fc-b",
    )
    summary_panel = labelled(interface, gr.Dropdown, "Panel")[1].value
    synthesizer = labelled(interface, gr.Dropdown, "Synthesizer")[1].value
    list(summarize(book.book_id, 1, "brief", "Same as the book", "<ensemble>", [], summary_panel, synthesizer))

    assert [member.model for member in answer.members] == ["fc-a", "fake-llm"]
    assert answer.synthesizer == "fc-b"
    assert (summary_panel, synthesizer) == (["fc-a", "fc-b"], "fc-c")
    assert len(llms["fc-c"].calls) == 1


def test_a_page_load_brings_back_the_local_model_and_the_defaults(library):
    interface, _ = ensemble_interface(library)

    models = [dropdown.value for dropdown in model_dropdowns(interface)]
    panels = [dropdown.value for dropdown in labelled(interface, gr.Dropdown, "Panel")]
    synthesizers = [dropdown.value for dropdown in labelled(interface, gr.Dropdown, "Synthesizer")]

    assert models == ["fake-llm", "fake-llm"]
    assert panels == [["fc-a", "fc-b"], ["fc-a", "fc-b"]]
    assert synthesizers == ["fc-c", "fc-c"]


def test_the_synthesizers_choices_leave_out_the_panels_members(library):
    interface, _ = ensemble_interface(library)

    synthesizer, _ = handler_named(interface, "on_members_pick")("<ensemble>", ["fake-llm", "fc-c"], "fc-b")

    assert synthesizer.choices == [("fc-a · FakeCloud", "fc-a"), ("fc-b · FakeCloud", "fc-b")]
    assert synthesizer.value == "fc-b"


def test_a_page_left_open_across_a_restart_naming_a_model_no_longer_offered_is_refused(library, tmp_path):
    library.add(tmp_path)
    interface, llms = ensemble_interface(library)

    with pytest.raises(gr.Error, match=r"fc-z isn't offered\. Offered: fake-llm \(local\), fc-a \(FakeCloud\)"):
        ask_ensemble(interface, members=["fc-a", "fc-z"])

    assert all(llm.calls == [] for llm in llms.values())


# The Obsidian vault (specs/016-obsidian-vault, contracts/interface.md).

VAULT_SAVED = datetime(2026, 12, 11, 22, 14)


@pytest.fixture
def vault_root(tmp_path):
    root = tmp_path / "vault"
    root.mkdir()
    return root


def vault_files(root):
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def keeper_of(interface, api_name):
    """The keeper's components among an endpoint's outputs: the held item, "Save to vault" and the
    status line, with a vault; the download's two hidden boxes and its button, without."""
    event = next(fn for fn in interface.fns.values() if fn.api_name == api_name)
    start = 2 if api_name == "summarize" else 5
    return event.outputs[start : start + 3]


def save_event(interface, button):
    return next(fn for fn in interface.fns.values() if (button._id, "click") in fn.targets)


def test_with_a_vault_the_summarization_tab_saves_its_summary_in_place_of_the_download(library, tmp_path, vault_root):
    interface = interface_on(
        library, ModelChoices.local_only(FakeLLM(["An answer about the dog [1]."])), vault_root=vault_root
    )
    book = library.add(tmp_path)
    held, button, status = keeper_of(interface, "summarize")
    assert isinstance(held, gr.State) and button.value == "Save to vault" and button.interactive is False
    assert isinstance(status, gr.Markdown)
    assert not button_labelled(interface, "Download the summary")

    report, text, summary, offered, line = handler(interface, "summarize")(book.book_id, 1, "brief", "Same as the book")

    assert isinstance(summary, ChapterSummary) and offered.interactive is True and line == ""
    save = save_event(interface, button)
    assert save.api_visibility == "private" and list(save.outputs) == [button, status]
    after, said = save.fn(summary)
    path = "one/Summaries/01 One.md"
    assert after.interactive is False and said == f"Saved to the vault: {path}"
    assert path in vault_files(vault_root)
    assert save.fn(summary)[1] == f"Replaced chapter 1's summary in the vault: {path}"
    assert library.summary_documents.saved() == []  # the save writes nothing into the library


def test_a_refused_save_shows_as_an_error_and_leaves_the_button_as_it_was(library, tmp_path, vault_root):
    interface = interface_on(
        library, ModelChoices.local_only(FakeLLM(["An answer about the dog [1]."])), vault_root=vault_root
    )
    book = library.add(tmp_path)
    _, button, _ = keeper_of(interface, "summarize")
    *_, summary, _, _ = handler(interface, "summarize")(book.book_id, 1, "brief", "Same as the book")

    with pytest.raises(gr.Error, match="no longer in the library"):
        save_event(interface, button).fn(dataclasses.replace(summary, book_id="book_999"))

    assert vault_files(vault_root) == []


def test_with_a_vault_an_ensembles_final_summary_is_saved_and_its_members_keep_their_downloads(
    library, tmp_path, vault_root
):
    interface, _ = ensemble_interface(library, summary_models(), vault_root=vault_root)
    _, button, _ = keeper_of(interface, "summarize")

    last = summarize_with_ensemble(interface, library, tmp_path)

    summary, offered = last[2], last[3]
    assert isinstance(summary, EnsembleSummary) and offered.interactive is True
    # The panel's two members, of the views built for every model offered.
    assert [place[4].interactive for place in summary_places(last[5:])[:2]] == [True, True]
    save_event(interface, button).fn(summary)
    assert "one/Summaries/01 One.md" in vault_files(vault_root)


def test_with_a_vault_a_failed_synthesis_leaves_nothing_to_save(library, tmp_path, vault_root):
    failing = fake_cloud("fc-c", fail=fake_rate_limit("fc-c"))
    interface, _ = ensemble_interface(library, summary_models(**{"fc-c": failing}), vault_root=vault_root)

    last = summarize_with_ensemble(interface, library, tmp_path)

    assert last[2] is None and last[3].interactive is False


def test_with_a_vault_the_chat_tab_saves_a_single_models_answer_by_the_filters_it_was_asked_with(
    library, tmp_path, vault_root
):
    interface = interface_on(
        library, ModelChoices.local_only(FakeLLM(["An answer about the dog [1]."])), vault_root=vault_root
    )
    book = library.add(tmp_path)
    held, button, status = keeper_of(interface, "ask")
    assert button.value == "Save to vault" and not button_labelled(interface, "Download the answer")

    updates = list(handler(interface, "ask")("Where is the dog?", [book.book_id], 2, "Same as the question"))

    assert updates[0][5] is None and updates[0][6].interactive is False and updates[0][7] == ""
    asked, offered, line = updates[-1][5:8]
    assert asked.filters == RetrievalFilters((book.book_id,), (2,)) and offered.interactive is True and line == ""
    # The dropdowns may have changed since: the save takes the filters kept with the answer.
    _, said = save_event(interface, button).fn(asked)
    assert said == "Saved to the vault: one/Questions and answers.md"
    # A second save adds a second entry to the same file.
    assert save_event(interface, button).fn(asked)[1] == said
    text = (vault_root / "one" / "Questions and answers.md").read_text(encoding="utf-8")
    assert text.count("## Where is the dog?\n\nAsked of chapter 2, Two.\n") == 2


def test_with_a_vault_the_chat_tab_saves_an_ensembles_answer_and_its_members_keep_their_downloads(
    library, tmp_path, vault_root
):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, vault_root=vault_root)
    _, button, _ = keeper_of(interface, "ask")

    updates = ask_ensemble(interface)

    assert updates[0][5] is None and updates[0][6].interactive is False
    asked, offered = updates[-1][5:7]
    assert isinstance(asked.answer, EnsembleAnswer) and offered.interactive is True
    # Each member's download, as the last update that changed it left it.
    buttons = [[place[4] for place in places_of(update)] for update in updates]
    last = [next(row[index] for row in reversed(buttons) if isinstance(row[index], gr.Button)) for index in (0, 1)]
    assert [button.interactive for button in last] == [True, True]
    assert save_event(interface, button).fn(asked)[1].startswith("Saved to the vault: ")


@pytest.mark.parametrize(
    "scripted",
    [
        {"fc-c": fake_cloud("fc-c", fail=fake_rate_limit("fc-c"))},  # the synthesizer failed
        {"fc-c": fake_cloud("fc-c", [SYNTHESIS], context_size=10)},  # nothing retrieved
    ],
)
def test_with_a_vault_an_answer_no_model_wrote_leaves_nothing_to_save(library, tmp_path, vault_root, scripted):
    library.add(tmp_path)
    interface, _ = ensemble_interface(library, scripted, vault_root=vault_root)

    last = ask_ensemble(interface)[-1]

    assert last[5] is None and last[6].interactive is False


def test_no_endpoint_saves_to_the_vault(library, vault_root):
    """FR-029: a script saves through the commands, where the note's path is printed."""
    interface, _ = ensemble_interface(library, vault_root=vault_root)
    saves = [save_event(interface, keeper_of(interface, name)[1]) for name in ("ask", "summarize")]

    assert all(save.api_visibility == "private" for save in saves)
    public = [fn.api_name for fn in interface.fns.values() if fn.api_visibility != "private"]
    assert not [name for name in public if "vault" in str(name) or "save" in str(name)]

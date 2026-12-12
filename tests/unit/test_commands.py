"""The commands' progress on the error stream (specs/004-library-progress, US4, contracts/commands.md)."""

import argparse
import dataclasses
import json
import logging
import re
from datetime import datetime
from random import Random

import anthropic
import httpx2
import openai
import pytest
from google.genai import _interactions as gemini_errors
from pydantic import SecretStr

from app import main
from app.config.settings import EnsembleSettings, EnvironmentSettings, ProviderCredentials
from app.container import Container
from app.errors import AllModelsFailedError, LibraryBusyError, ModelFailedError, ServiceUnavailableError
from app.generation.anthropic_provider import AnthropicCloud
from app.generation.base import FINISHED_BY_LENGTH, FailureReason
from app.generation.choices import ModelChoices
from app.generation.ensemble import create_panel_choices
from app.generation.ensemble_answers import ALL_ABSTAINED, EnsembleAnswering
from app.generation.ensemble_summaries import EnsembleSummarizer
from app.generation.factory import CloudSetup, create_cloud_providers
from app.generation.prompts import NO_EVIDENCE_MARKER
from app.generation.question_answering import QuestionAnsweringService
from app.generation.summarization import ChapterSummarizer
from app.retrieval.base import RetrievalFilters
from app.services.health_service import CheckResult, HealthService
from app.services.summary_service import SummaryService
from app.services.vault_service import VaultService
from app.storage.vault import VaultFolder
from tests.fakes import (
    FakeAnthropicClient,
    FakeCloud,
    FakeInteraction,
    FakeLLM,
    FakeResponse,
    WordCounter,
    anthropic_model_info,
    gemini_model,
    gemini_models_error,
    gemini_status_error,
    openai_model,
    openai_status_error,
)
from tests.library import Library, other_text, trace_journal, upload


@pytest.fixture
def library(settings, tmp_path):
    return Library(settings, tmp_path / "data")


@pytest.fixture
def container(library):
    return Container(
        settings=library.settings,
        environment=EnvironmentSettings(),
        runtime=library.runtime,
        health=HealthService(library.settings, library.runtime, library.server, library.indexes),
        indexes=library.indexes,
        books=library.books,
        library=library.library,
        resets=library.resets,
        retrieval=library.retrieval,
        questions=None,
        summaries=library.summarizer,
        models=ModelChoices.local_only(library.llm),
        saved_summaries=library.saved_summaries,
    )


def run(handler, container, capsys, **arguments):
    handler(container, argparse.Namespace(**arguments))
    captured = capsys.readouterr()
    return captured.out, captured.err.splitlines()


def test_adding_prints_its_result_and_its_stages(container, capsys, tmp_path):
    out, err = run(main._add_book, container, capsys, path=upload(tmp_path, "one.md"))

    assert out.startswith("book_001: one (") and out.endswith("chunks, INDEXED)\n") and out.count("\n") == 1
    assert err[0] == "[0:00] Adding a book, book_001: stage 1 of 5, Storing the file"
    assert any("stage 4 of 5, Embedding the chunks" in line for line in err)
    assert err[-1] == "[0:00] Adding a book, book_001: done"


def test_replacing_and_processing_again_print_their_stages(container, library, capsys, tmp_path):
    book = library.add(tmp_path)

    out, err = run(
        main._replace_book, container, capsys, book=book.book_id, path=upload(tmp_path, "n.md", other_text("n"))
    )
    assert out.startswith(f"{book.book_id}: ") and err[-1].endswith("Replacing a book, book_001: done")
    assert any("Swapping in the new version" in line for line in err)

    out, err = run(main._reindex_book, container, capsys, book=book.book_id)
    assert out.startswith(f"{book.book_id}: ") and err[-1].endswith("Processing a book again, book_001: done")


def test_reindexing_prints_only_its_report_on_standard_output(container, library, capsys, tmp_path):
    library.add(tmp_path)

    out, err = run(main._reindex_all, container, capsys, regenerate_summaries=False)

    assert out.splitlines()[0].startswith("Index v2 (book_chunks_v2) is active, built with")
    assert "Indexing" not in out
    assert any("stage 1 of 2, Indexing the books" in line for line in err)
    assert any(": step 3 of 4, Embedding the chunks" in line for line in err)
    assert err[-1].endswith("Reindexing the library: done")


def test_removing_and_resetting_print_their_steps(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    library.add(tmp_path, "two.md", other_text("two"))

    out, err = run(main._remove_book, container, capsys, book=book.book_id, confirm=book.book_id, archive=False)
    assert out == f"{book.book_id} removed.\n"
    assert any("stage 4 of 5, Deleting its original" in line for line in err) and err[-1].endswith("done")

    out, err = run(main._reset_index, container, capsys, confirm="RESET INDEX")
    assert out == "The index is gone and the originals are kept. reindex-all rebuilds the library from them.\n"
    assert any("Keeping a record of the originals" in line for line in err) and err[-1].endswith("done")

    out, err = run(main._reset_everything, container, capsys, confirm="DELETE EVERYTHING")
    assert out == "The library is empty.\n"
    assert any("Deleting the originals" in line for line in err) and err[-1].endswith("done")


def test_a_failing_addition_ends_its_error_stream_with_where_it_failed(container, library, capsys, tmp_path):
    library.embedder.failure = ServiceUnavailableError("Ollama is down")

    with pytest.raises(ServiceUnavailableError):
        main._add_book(container, argparse.Namespace(path=upload(tmp_path, "one.md")))

    # Unconfigured, as in the tests, logging also writes the failure there; a command logs to its file only.
    progress = [line for line in capsys.readouterr().err.splitlines() if line.startswith("[")]
    assert progress[-1] == "[0:00] Adding a book, book_001: failed while embedding the chunks"


# Markdown only (specs/005-markdown-only, FR-004, contracts/books.md)


def test_the_help_names_markdown_as_the_only_format():
    usage = main._build_parser().format_help()

    assert "add a Markdown book (.md, .markdown) to the library" in usage
    assert "swap a book for a new Markdown file, keeping its ID" in usage
    assert "PDF" not in usage and "EPUB" not in usage


def test_adding_a_pdf_exits_with_the_way_forward(container, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: container)

    with pytest.raises(SystemExit) as stopped:
        main.main(["add-book", str(upload(tmp_path, "book.pdf", "x"))])

    assert stopped.value.code == (
        "error: This is a PDF. Books are Markdown files: convert it to Markdown first, with MarkItDown for "
        "example, and add the .md file."
    )


def test_search_has_no_page_range(capsys):
    with pytest.raises(SystemExit):
        main._build_parser().parse_args(["search", "dog", "--page-start", "1"])

    assert "--page-start" in capsys.readouterr().err


def test_search_shows_where_each_passage_is_without_pages(container, library, capsys, tmp_path):
    library.add(tmp_path)

    out, _ = run(main._search, container, capsys, question="dog", book=[], chapter=[], section=[], language=[])

    assert re.search(r"book_001_chapter_0\d_chunk_\d{4} \((One|Two)(, Sub)?\) ", out)
    assert "p. " not in out and "no pages" not in out


def test_fetching_the_benchmark_books_is_gone(capsys):
    """The application can't read what it would download (specs/005-markdown-only, FR-018)."""
    with pytest.raises(SystemExit):
        main._build_parser().parse_args(["fetch-benchmark-books"])

    assert "invalid choice: 'fetch-benchmark-books'" in capsys.readouterr().err


def test_a_report_on_a_kind_the_benchmark_doesnt_run_fails_and_prints_nothing(container, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: container)
    experiment = {"name": "old", "kind": "extraction", "description": "An old run."}
    (tmp_path / "results.json").write_text(json.dumps({"experiment": experiment}), encoding="utf-8")
    (tmp_path / "reading.csv").write_text("variant,question,mark\n", encoding="utf-8")

    with pytest.raises(SystemExit) as stopped:
        main.main(["benchmark-report", str(tmp_path)])

    assert "'extraction' kind" in stopped.value.code
    assert capsys.readouterr().out == ""


# Cloud models (specs/008-cloud-llm-providers, research.md R5)


def pull(container, monkeypatch, capsys):
    """Run pull-models with nothing downloaded, recording each tokenizer it readies."""
    monkeypatch.setattr(container.runtime, "pull", lambda model: iter(()), raising=False)
    monkeypatch.setattr(main, "local_snapshot", lambda model: "ready")
    readied = []
    monkeypatch.setattr(main, "create_token_counter", lambda config: readied.append(config.name) or WordCounter())
    out, _ = run(main._pull_models, container, capsys, all=False)
    return out.splitlines(), readied


def test_pull_models_all_pulls_one_local_llm_and_the_embedding_models(container, settings, monkeypatch, capsys):
    """--all pulls every model with a profile, for benchmarks: with the shipped configuration, gpt-oss:20b is
    the only LLM among them (specs/014-one-local-llm, FR-003)."""
    pulled = []
    monkeypatch.setattr(container.runtime, "pull", lambda model: pulled.append(model) or iter(()), raising=False)
    monkeypatch.setattr(main, "local_snapshot", lambda model: "ready")
    monkeypatch.setattr(main, "create_token_counter", lambda config: WordCounter())

    out, _ = run(main._pull_models, dataclasses.replace(container, settings=settings), capsys, all=True)

    assert pulled == ["bge-m3", "gpt-oss:20b", "qwen3-embedding:0.6b"]
    assert f"{settings.reranker.model}:" in out.splitlines()


def test_without_cloud_settings_pull_models_readies_no_cloud_tokenizer(container, monkeypatch, capsys):
    lines, readied = pull(container, monkeypatch, capsys)

    assert "tokenizer o200k_base: ready" not in lines
    assert "o200k_base" not in readied


def test_pull_models_readies_a_configured_providers_tokenizer_contacting_no_provider(
    container, library, monkeypatch, capsys
):
    client = FakeAnthropicClient()
    credentials = ProviderCredentials("anthropic", SecretStr("sk-ant-test"), ("claude-a",))
    cloud = AnthropicCloud(credentials, library.settings.cloud_profiles["anthropic"], client.factory)
    models = ModelChoices(library.llm, CloudSetup(((cloud, ("claude-a",)),), (), {"anthropic": "Anthropic"}))

    lines, readied = pull(dataclasses.replace(container, models=models), monkeypatch, capsys)

    assert "tokenizer o200k_base: ready" in lines
    assert readied.count("o200k_base") == 1
    assert client.calls == 0


# Cloud models in ask and doctor (specs/008-cloud-llm-providers, research.md R14, contracts/interface.md)

LOCAL_ANSWER = "An answer about the dog [1]."
CLOUD_ANSWER = "A cloud answer about the dog [1]."
TIMING = re.compile(r"^\d+\.\ds in total, \d+ \+ \d+ tokens at \d+ tokens/s$")


def cloud_models():
    """The local model, and FakeCloud's fc-a, which fails after two words, and fc-b, which answers."""
    failure = ModelFailedError("fc-a", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    failing = FakeLLM(model="fc-a", provider="fakecloud", cloud=True, fail=failure, text_before_failure="Half an")
    answering = FakeLLM([CLOUD_ANSWER], model="fc-b", provider="fakecloud", cloud=True)
    provider = FakeCloud(models={"fc-a": failing, "fc-b": answering})
    local = FakeLLM([LOCAL_ANSWER], model="fake-llm")
    return ModelChoices(local, CloudSetup(((provider, ("fc-a", "fc-b")),), (), {"fakecloud": "FakeCloud"}))


def asking(container, library, models):
    questions = QuestionAnsweringService(library.settings, library.retrieval, models)
    return dataclasses.replace(container, questions=questions, models=models)


def ask(container, capsys, model=None, fallbacks=()):
    arguments = {"question": "Where is the dog?", "book": [], "chapter": [], "language": None}
    return run(main._ask, container, capsys, **arguments, model=model, fallback=list(fallbacks))


@pytest.mark.parametrize("models", [lambda: ModelChoices.local_only(FakeLLM([LOCAL_ANSWER])), cloud_models])
def test_ask_without_a_model_prints_what_it_printed_before(container, library, capsys, tmp_path, models):
    library.add(tmp_path)

    out, err = ask(asking(container, library, models()), capsys)

    lines = out.splitlines()
    assert lines[0].strip() == LOCAL_ANSWER
    assert lines[1:3] == ["", "Sources:"]
    assert lines[3].startswith("  [1] ")
    assert TIMING.match(lines[4]) and len(lines) == 5
    assert err == []


def test_ask_with_a_cloud_model_says_where_the_question_goes_and_who_answered(container, library, capsys, tmp_path):
    library.add(tmp_path)

    out, err = ask(asking(container, library, cloud_models()), capsys, model="fc-b")

    assert err == ["The question and the passages found go to FakeCloud: fc-b. If it fails, fake-llm answers, locally."]
    lines = out.splitlines()
    assert lines[0].strip() == CLOUD_ANSWER
    assert lines[-2] == "Answered by fc-b (FakeCloud)"
    assert TIMING.match(lines[-1])


def test_ask_marks_a_failed_models_text_as_discarded(container, library, capsys, tmp_path):
    library.add(tmp_path)

    out, err = ask(asking(container, library, cloud_models()), capsys, model="fc-a")

    assert err[-1] == (
        "fc-a (FakeCloud) failed: it limited the rate. The text above is discarded: fake-llm answers from the start."
    )
    assert out.startswith("Half an ") and LOCAL_ANSWER in out
    assert out.splitlines()[-2] == "Answered by fake-llm (local)"


def test_ask_with_a_model_not_offered_stops_before_searching(container, library, monkeypatch, capsys, tmp_path):
    asked = asking(container, library, cloud_models())
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)

    with pytest.raises(SystemExit) as stopped:
        main.main(["ask", "Where is the dog?", "--model", "fc-x"])

    assert stopped.value.code == (
        "error: fc-x isn't offered. Offered: fake-llm (local), fc-a (FakeCloud), fc-b (FakeCloud)."
    )
    assert capsys.readouterr().out == ""


class Health:
    """Health checks that answer with given rows, and record how they were asked."""

    def __init__(self, rows):
        self.rows = rows
        self.asked = []

    def run(self, inference=False, providers=False):
        self.asked.append((inference, providers))
        return self.rows


def test_doctor_checks_the_providers_and_fails_on_a_failing_row(container, capsys):
    health = Health(
        [
            CheckResult("ollama", True, "version 0.40.15"),
            CheckResult("fakecloud fc-a", True, "Fake A, 1000000-token window"),
            CheckResult("fakecloud fc-x", False, "FakeCloud doesn't know this model"),
        ]
    )

    with pytest.raises(SystemExit) as stopped:
        main._doctor(dataclasses.replace(container, health=health), argparse.Namespace(inference=False))

    out = capsys.readouterr().out.splitlines()
    assert stopped.value.code == 1
    assert health.asked == [(False, True)]
    assert out[1:] == [
        "[ ok ] fakecloud fc-a       Fake A, 1000000-token window",
        "[FAIL] fakecloud fc-x       FakeCloud doesn't know this model",
    ]


# Cloud models in summarize and reindex-all (specs/008-cloud-llm-providers, contracts/interface.md)

LAST_LINE = re.compile(r"^direct: \d+/\d+ chunks in \d+ steps, \d+ cited, \d+ statements without a source, \d+\.\ds")


def summarizing(container, library, models):
    summarizer = ChapterSummarizer(
        library.settings, models, library.catalog, library.processed, library.summary_store, library.retrieval
    )
    saving = SummaryService(library.guard, summarizer)
    return dataclasses.replace(container, summaries=summarizer, models=models, saved_summaries=saving)


def summarize(container, capsys, book_id, model=None, fallbacks=()):
    arguments = {"book": book_id, "chapter": 1, "type": "brief", "language": None, "save": False}
    return run(main._summarize, container, capsys, **arguments, model=model, fallback=list(fallbacks))


def test_summarize_without_a_model_prints_what_it_printed_before(container, library, capsys, tmp_path):
    book = library.add(tmp_path)

    out, err = summarize(summarizing(container, library, cloud_models()), capsys, book.book_id)

    assert out.strip().startswith(LOCAL_ANSWER)
    assert LAST_LINE.match(err[-1]) and err[-1].endswith("s")
    assert not any("FakeCloud" in line or "goes to" in line for line in err)


def test_summarize_with_a_cloud_model_says_where_the_chapter_goes_and_its_tokens(container, library, capsys, tmp_path):
    book = library.add(tmp_path)

    out, err = summarize(summarizing(container, library, cloud_models()), capsys, book.book_id, model="fc-b")

    assert err[0] == "The chapter's text goes to FakeCloud: fc-b. If it fails, fake-llm summarizes it, locally."
    assert out.strip().startswith(CLOUD_ANSWER)
    assert LAST_LINE.match(err[-1])
    assert err[-1].endswith(", fc-b (FakeCloud), 100 tokens read and 20 generated")


def test_summarize_reports_a_failure_and_the_model_that_wrote_it(container, library, capsys, tmp_path):
    book = library.add(tmp_path)

    _, err = summarize(summarizing(container, library, cloud_models()), capsys, book.book_id, model="fc-a")

    assert "fc-a (FakeCloud) failed: it limited the rate. Starting again with fake-llm." in err
    assert "fc-a (FakeCloud) failed at step 1: it limited the rate." in err
    assert err[-1].endswith(", fake-llm (local)")


def test_reindex_all_lists_the_summaries_a_cloud_model_wrote_and_kept(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    library.summarizer.save(library.summarizer.summarize(book.book_id, 1, "brief"))
    path = library.root / "summaries" / book.book_id / "chapter_01_brief.json"
    metadata = json.loads(path.read_text(encoding="utf-8")) | {"provider": "anthropic", "model": "claude-sonnet-5-5"}
    path.write_text(json.dumps(metadata), encoding="utf-8")

    out, _ = run(main._reindex_all, container, capsys, regenerate_summaries=True)

    assert out.splitlines()[-2:] == [
        "  kept as they were, written by a cloud model: book_001, chapter_01_brief (claude-sonnet-5-5, Anthropic)",
        "  their references may name sections that the rebuild changed: summarize a chapter again to refresh it",
    ]


# Fallbacks in ask and summarize (specs/008-cloud-llm-providers, US3, FR-008)


def test_ask_takes_its_fallbacks_in_order(container, library, capsys, tmp_path):
    library.add(tmp_path)

    out, err = ask(asking(container, library, cloud_models()), capsys, model="fc-a", fallbacks=["fc-b"])

    assert err[0] == (
        "The question and the passages found go to FakeCloud: fc-a, then fc-b. If they fail, fake-llm answers, locally."
    )
    discarded = (
        "fc-a (FakeCloud) failed: it limited the rate. The text above is discarded: fc-b answers from the start."
    )
    assert discarded in err
    assert CLOUD_ANSWER in out and out.splitlines()[-2] == "Answered by fc-b (FakeCloud)"


def test_summarize_takes_its_fallbacks_in_order(container, library, capsys, tmp_path):
    book = library.add(tmp_path)

    out, err = summarize(summarizing(container, library, cloud_models()), capsys, book.book_id, "fc-a", ["fc-b"])

    assert err[0] == (
        "The chapter's text goes to FakeCloud: fc-a, then fc-b. If they fail, fake-llm summarizes it, locally."
    )
    assert out.strip().startswith(CLOUD_ANSWER)
    assert err[-1].endswith(", fc-b (FakeCloud), 100 tokens read and 20 generated")


OFFERED = "Offered: fake-llm (local), fc-a (FakeCloud), fc-b (FakeCloud)."


@pytest.mark.parametrize("command", ["ask", "summarize"])
@pytest.mark.parametrize(
    ("names", "problem"),
    [
        (["--model", "fc-a", "--fallback", "fc-x"], "fc-x isn't offered."),
        (["--model", "fc-a", "--fallback", "fc-b", "--fallback", "fc-b"], "fc-b is given more than once."),
        (
            ["--model", "fc-a", "--fallback", "fake-llm"],
            "fake-llm answers last in every sequence, so it can't be a fallback.",
        ),
        (["--fallback", "fc-a"], "fake-llm answers alone, so it takes no fallback."),
        (["--model", "fake-llm", "--fallback", "fc-a"], "fake-llm answers alone, so it takes no fallback."),
    ],
)
def test_a_refused_sequence_ends_the_command_naming_the_models_offered(
    container, library, monkeypatch, capsys, command, names, problem
):
    models = cloud_models()
    asked = summarizing(asking(container, library, models), library, models)
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)
    arguments = ["ask", "Where is the dog?"] if command == "ask" else ["summarize", "book_001", "1"]

    with pytest.raises(SystemExit) as stopped:
        main.main([*arguments, *names])

    assert stopped.value.code == f"error: {problem} {OFFERED}"
    assert capsys.readouterr().out == ""


# The last model's text, when every model fails (specs/008, Phase 9: Convergence, T075; FR-017)

QUESTION = {"question": "Where is the dog?", "book": [], "chapter": [], "language": None}


def failing_local():
    error = ServiceUnavailableError("Ollama went away.")
    return FakeLLM(model="fake-llm", fail=error, text_before_failure="Half an answer")


def test_ask_says_the_last_models_text_is_discarded_when_every_model_fails(container, library, capsys, tmp_path):
    library.add(tmp_path)
    failure = ModelFailedError("fc-a", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    cloud = FakeLLM(model="fc-a", provider="fakecloud", cloud=True, fail=failure)
    provider = FakeCloud(models={"fc-a": cloud})
    models = ModelChoices(failing_local(), CloudSetup(((provider, ("fc-a",)),), (), {"fakecloud": "FakeCloud"}))

    with pytest.raises(AllModelsFailedError):
        main._ask(asking(container, library, models), argparse.Namespace(**QUESTION, model="fc-a", fallback=[]))

    captured = capsys.readouterr()
    assert captured.out.startswith("Half an answer")
    assert captured.err.splitlines()[-1] == "The text above is discarded: no model could answer."


def test_ask_with_the_local_model_failing_alone_prints_as_on_main(container, library, capsys, tmp_path):
    library.add(tmp_path)

    with pytest.raises(ServiceUnavailableError):
        local_only = asking(container, library, ModelChoices.local_only(failing_local()))
        main._ask(local_only, argparse.Namespace(**QUESTION, model=None, fallback=[]))

    assert capsys.readouterr().err == ""


# OpenAI in ask (specs/009-openai-provider, US1, SC-001)

OPENAI_ENVIRON = {"OPENAI_API_KEY": "sk-test-openai", "OPENAI_MODELS": "gpt-a,gpt-b"}


def openai_models(library, environ=None):
    """The local model, and the cloud models that an environment configures, built as the container
    builds them: OpenAI's on the `openai_client` fixture's fake client."""
    from app.container import CLOUD_PROVIDERS

    local = FakeLLM([LOCAL_ANSWER], model="fake-llm")
    setup = create_cloud_providers(library.settings, OPENAI_ENVIRON if environ is None else environ, CLOUD_PROVIDERS)
    return ModelChoices(local, setup)


def test_ask_with_an_openai_model_says_it_goes_to_openai_and_names_the_reported_model(
    container, library, capsys, tmp_path, openai_client
):
    library.add(tmp_path)
    openai_client.script(FakeResponse(text=CLOUD_ANSWER, model="gpt-a-2026-11-01"))

    out, err = ask(asking(container, library, openai_models(library)), capsys, model="gpt-a")

    assert err == ["The question and the passages found go to OpenAI: gpt-a. If it fails, fake-llm answers, locally."]
    lines = out.splitlines()
    assert lines[0].strip() == CLOUD_ANSWER
    assert lines[-2] == "Answered by gpt-a-2026-11-01 (OpenAI)"
    assert openai_client.options["api_key"] == "sk-test-openai"
    assert len(openai_client.create_calls) == 1


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (
            openai_status_error(openai.RateLimitError, 429, code="credit_balance_exhausted"),
            "its account is out of credit or over a spending or usage limit (credit_balance_exhausted)",
        ),
        (openai_status_error(openai.AuthenticationError, 401, code="invalid_api_key"), "it refused the API key"),
    ],
)
def test_ask_with_a_failing_openai_model_is_answered_by_the_local_one(
    container, library, capsys, tmp_path, openai_client, error, words
):
    library.add(tmp_path)
    openai_client.script(FakeResponse(error=error))

    out, err = ask(asking(container, library, openai_models(library)), capsys, model="gpt-a")

    assert err[-1] == f"gpt-a (OpenAI) failed: {words}. The text above is discarded: fake-llm answers from the start."
    assert LOCAL_ANSWER in out and out.splitlines()[-2] == "Answered by fake-llm (local)"
    assert "sk-test-openai" not in out + " ".join(err)


def test_ask_with_a_name_openai_doesnt_offer_lists_its_models(container, library, monkeypatch, capsys, openai_client):
    asked = asking(container, library, openai_models(library))
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)

    with pytest.raises(SystemExit) as stopped:
        main.main(["ask", "Where is the dog?", "--model", "gpt-x"])

    assert stopped.value.code == (
        "error: gpt-x isn't offered. Offered: fake-llm (local), gpt-a (OpenAI), gpt-b (OpenAI)."
    )
    assert openai_client.calls == 0


@pytest.mark.parametrize(
    "environ", [{}, {"ANTHROPIC_API_KEY": "sk-ant-test", "ANTHROPIC_MODELS": "claude-a"}], ids=["none", "claude"]
)
def test_without_openais_settings_ask_prints_as_before_and_openai_is_never_reached(
    container, library, capsys, tmp_path, openai_client, environ
):
    library.add(tmp_path)
    models = openai_models(library, environ=environ)

    out, err = ask(asking(container, library, models), capsys)

    assert "OpenAI" not in " ".join(f"{option.name} ({option.provider_label})" for option in models.offered())
    assert out.splitlines()[0].strip() == LOCAL_ANSWER and err == []
    assert openai_client.options is None and openai_client.calls == 0


# OpenAI in doctor (specs/009-openai-provider, US4, FR-017)

BOTH = OPENAI_ENVIRON | {"ANTHROPIC_API_KEY": "sk-ant-test", "ANTHROPIC_MODELS": "claude-a"}


@pytest.fixture
def anthropic_client(monkeypatch):
    client = FakeAnthropicClient(models={"claude-a": anthropic_model_info("claude-a")})
    monkeypatch.setattr(anthropic, "Anthropic", client.factory)
    return client


def health_of(library, environ):
    models = openai_models(library, environ)
    return HealthService(library.settings, library.runtime, library.server, library.indexes, models=models)


def provider_rows(results):
    return [(row.name, row.ok, row.detail) for row in results if row.name.split()[0] in ("anthropic", "openai")]


def test_doctor_checks_openai_after_claude_model_by_model(library, openai_client, anthropic_client):
    openai_client.script(FakeResponse(), models={"gpt-a": openai_model("gpt-a"), "gpt-b": openai_model("gpt-b")})

    rows = provider_rows(health_of(library, BOTH).run(providers=True))

    assert [name for name, _, _ in rows] == ["anthropic claude-a", "openai gpt-a", "openai gpt-b"]
    assert rows[1:] == [
        ("openai gpt-a", True, "gpt-a, owned by openai"),
        ("openai gpt-b", True, "gpt-b, owned by openai"),
    ]
    assert openai_client.create_calls == []


def test_a_key_openai_refuses_is_one_failing_row_and_claudes_are_unchanged(library, openai_client, anthropic_client):
    refused = openai_status_error(openai.AuthenticationError, 401, code="invalid_api_key")
    openai_client.script(FakeResponse(), models={"gpt-a": refused, "gpt-b": openai_model("gpt-b")})

    rows = provider_rows(health_of(library, BOTH).run(providers=True))

    assert rows[0][:2] == ("anthropic claude-a", True)
    assert rows[1:] == [("openai", False, "OpenAI refused the API key")]


def test_a_model_the_project_may_not_use_fails_its_row_only(library, openai_client, anthropic_client):
    forbidden = openai_status_error(openai.PermissionDeniedError, 403, code="model_not_allowed")
    openai_client.script(FakeResponse(), models={"gpt-a": forbidden, "gpt-b": openai_model("gpt-b")})

    rows = provider_rows(health_of(library, OPENAI_ENVIRON).run(providers=True))

    assert rows == [
        ("openai gpt-a", False, "OpenAI rejected the request: model_not_allowed"),
        ("openai gpt-b", True, "gpt-b, owned by openai"),
    ]


def test_one_openai_setting_alone_is_a_failing_row_naming_the_other(library, openai_client):
    rows = provider_rows(health_of(library, {"OPENAI_MODELS": "gpt-a"}).run(providers=True))

    assert rows == [("openai", False, "OPENAI_MODELS is set and OPENAI_API_KEY isn't: no model of OpenAI's is offered")]
    assert openai_client.calls == 0


def test_the_checks_that_run_on_their_own_leave_openai_alone(library, openai_client):
    health_of(library, OPENAI_ENVIRON).run()

    assert openai_client.calls == 0


def test_doctor_prints_openais_rows_and_fails_on_a_failing_one(container, library, capsys, openai_client):
    refused = openai_status_error(openai.AuthenticationError, 401, code="invalid_api_key")
    openai_client.script(FakeResponse(), models={"gpt-a": refused})
    checked = dataclasses.replace(container, health=health_of(library, OPENAI_ENVIRON))

    with pytest.raises(SystemExit) as stopped:
        main._doctor(checked, argparse.Namespace(inference=False))

    out = capsys.readouterr().out
    assert stopped.value.code == 1
    assert "[FAIL] openai" in out and "OpenAI refused the API key" in out
    assert "sk-test-openai" not in out


# Gemini in ask and summarize (specs/012-gemini-provider, US1, US2, SC-001, SC-002)

GEMINI_KEY = "AIza-test-gemini-key"
GEMINI_ENVIRON = {"GEMINI_API_KEY": GEMINI_KEY, "GEMINI_MODELS": "gemini-a,gemini-b"}
RECITED = "it declined the request (its reply repeated its source too closely)"


@pytest.fixture
def records():
    """Every record the app's loggers emit during the test, whatever handlers they have."""
    caught = []

    class Catch(logging.Handler):
        def emit(self, record):
            caught.append(f"{record.getMessage()} {record.__dict__}")

    handler = Catch()
    loggers = [logging.getLogger("book_rag"), logging.getLogger("book_rag.inference")]
    for logger in loggers:
        logger.addHandler(handler)
    yield caught
    for logger in loggers:
        logger.removeHandler(handler)


def test_ask_with_a_gemini_model_says_it_goes_to_google_and_names_the_reported_model(
    container, library, capsys, tmp_path, gemini_client
):
    library.add(tmp_path)
    gemini_client.script(FakeInteraction(text=CLOUD_ANSWER, model="gemini-a-001"))

    out, err = ask(asking(container, library, openai_models(library, GEMINI_ENVIRON)), capsys, model="gemini-a")

    assert err == [
        "The question and the passages found go to Google: gemini-a. If it fails, fake-llm answers, locally."
    ]
    lines = out.splitlines()
    assert lines[0].strip() == CLOUD_ANSWER
    assert lines[-2] == "Answered by gemini-a-001 (Google)"
    assert gemini_client.options["api_key"] == GEMINI_KEY
    assert len(gemini_client.create_calls) == 1


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        (FakeInteraction(text="The passage says, word for word,", error_code="recitation"), RECITED),
        (
            FakeInteraction(error=gemini_status_error(gemini_errors.RateLimitError, 429, code="quota_exceeded")),
            "its account is out of credit or over a spending or usage limit (quota_exceeded)",
        ),
        (
            FakeInteraction(
                error=gemini_status_error(
                    gemini_errors.AuthenticationError, 401, code="authentication", message=f"Bad key {GEMINI_KEY}"
                )
            ),
            "it refused the API key",
        ),
    ],
    ids=["recitation after text", "quota", "refused key"],
)
def test_ask_with_a_failing_gemini_model_is_answered_by_the_local_one_and_the_key_is_nowhere(
    container, library, capsys, tmp_path, gemini_client, records, reply, words
):
    library.add(tmp_path)
    gemini_client.script(reply)

    out, err = ask(asking(container, library, openai_models(library, GEMINI_ENVIRON)), capsys, model="gemini-a")

    assert err[-1] == (
        f"gemini-a (Google) failed: {words}. The text above is discarded: fake-llm answers from the start."
    )
    assert LOCAL_ANSWER in out and out.splitlines()[-2] == "Answered by fake-llm (local)"
    assert GEMINI_KEY not in out + " ".join(err) + " ".join(records)
    assert "Bad key" not in out + " ".join(err) + " ".join(records)


def test_ask_with_a_name_google_doesnt_offer_lists_its_models(container, library, monkeypatch, capsys, gemini_client):
    asked = asking(container, library, openai_models(library, GEMINI_ENVIRON))
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)

    with pytest.raises(SystemExit) as stopped:
        main.main(["ask", "Where is the dog?", "--model", "gemini-x"])

    assert stopped.value.code == (
        "error: gemini-x isn't offered. Offered: fake-llm (local), gemini-a (Google), gemini-b (Google)."
    )
    assert gemini_client.calls == 0


@pytest.mark.parametrize(
    "environ",
    [{}, {"ANTHROPIC_API_KEY": "sk-ant-test", "ANTHROPIC_MODELS": "claude-a"}, OPENAI_ENVIRON],
    ids=["none", "claude", "openai"],
)
def test_without_geminis_settings_ask_prints_as_before_and_google_is_never_reached(
    container, library, capsys, tmp_path, gemini_client, environ
):
    library.add(tmp_path)
    models = openai_models(library, environ=environ)

    out, err = ask(asking(container, library, models), capsys)

    assert "Google" not in " ".join(f"{option.name} ({option.provider_label})" for option in models.offered())
    assert out.splitlines()[0].strip() == LOCAL_ANSWER and err == []
    assert gemini_client.options is None and gemini_client.calls == 0


def test_summarize_with_a_gemini_model_says_the_chapter_goes_to_google_and_its_tokens(
    container, library, capsys, tmp_path, gemini_client
):
    book = library.add(tmp_path)
    gemini_client.script(FakeInteraction(text=CLOUD_ANSWER, model="gemini-b-001"))
    models = openai_models(library, GEMINI_ENVIRON)

    out, err = summarize(summarizing(container, library, models), capsys, book.book_id, model="gemini-b")

    assert err[0] == "The chapter's text goes to Google: gemini-b. If it fails, fake-llm summarizes it, locally."
    assert out.strip().startswith(CLOUD_ANSWER)
    assert LAST_LINE.match(err[-1])
    assert err[-1].endswith(", gemini-b-001 (Google), 120 tokens read and 40 generated")


# Gemini in doctor (specs/012-gemini-provider, US4, FR-018)

THREE = BOTH | GEMINI_ENVIRON


def gemini_rows(results):
    return [(row.name, row.ok, row.detail) for row in results if row.name.split()[0] == "gemini"]


def test_doctor_checks_gemini_after_claude_and_openai_model_by_model(
    library, openai_client, anthropic_client, gemini_client
):
    openai_client.script(FakeResponse(), models={"gpt-a": openai_model("gpt-a"), "gpt-b": openai_model("gpt-b")})
    gemini_client.script(
        FakeInteraction(), models={"gemini-a": gemini_model("gemini-a"), "gemini-b": gemini_model("gemini-b")}
    )

    results = health_of(library, THREE).run(providers=True)

    names = [row.name for row in results if row.name.split()[0] in ("anthropic", "openai", "gemini")]
    assert names == ["anthropic claude-a", "openai gpt-a", "openai gpt-b", "gemini gemini-a", "gemini gemini-b"]
    assert gemini_rows(results) == [
        ("gemini gemini-a", True, "Display gemini-a, 1048576 tokens in"),
        ("gemini gemini-b", True, "Display gemini-b, 1048576 tokens in"),
    ]
    assert gemini_client.create_calls == []


@pytest.mark.parametrize(
    "refused",
    [gemini_models_error(401, "UNAUTHENTICATED"), gemini_models_error(400, "INVALID_ARGUMENT", "API_KEY_INVALID")],
    ids=["401", "API_KEY_INVALID"],
)
def test_a_key_google_refuses_is_one_failing_row_in_either_form(library, gemini_client, refused):
    gemini_client.script(FakeInteraction(), models={"gemini-a": refused, "gemini-b": gemini_model("gemini-b")})

    rows = gemini_rows(health_of(library, GEMINI_ENVIRON).run(providers=True))

    assert rows == [("gemini", False, "Google refused the API key")]
    assert gemini_client.get_calls == ["gemini-a"]


def test_google_silent_is_one_failing_row_after_one_request(library, gemini_client):
    request = httpx2.Request("GET", "https://generativelanguage.googleapis.com/v1beta/models/gemini-a")
    silent = httpx2.ReadTimeout("timed out", request=request)
    gemini_client.script(FakeInteraction(), models={"gemini-a": silent, "gemini-b": gemini_model("gemini-b")})

    rows = gemini_rows(health_of(library, GEMINI_ENVIRON).run(providers=True))

    assert rows == [("gemini", False, "Google sent nothing for 120 s")]
    assert gemini_client.get_calls == ["gemini-a"]


@pytest.mark.parametrize(
    ("info", "words"),
    [
        (gemini_models_error(403, "PERMISSION_DENIED"), "Google rejected the request: PERMISSION_DENIED"),
        (gemini_model("gemini-a", thinking=False), "Google describes it as not thinking, which the profile needs"),
        (gemini_models_error(404, "NOT_FOUND"), "Google doesn't know this model"),
    ],
    ids=["403", "not thinking", "unknown"],
)
def test_a_rejected_unfit_or_unknown_gemini_model_fails_its_row_only(library, gemini_client, info, words):
    gemini_client.script(FakeInteraction(), models={"gemini-a": info, "gemini-b": gemini_model("gemini-b")})

    rows = gemini_rows(health_of(library, GEMINI_ENVIRON).run(providers=True))

    assert rows == [
        ("gemini gemini-a", False, words),
        ("gemini gemini-b", True, "Display gemini-b, 1048576 tokens in"),
    ]


def test_one_gemini_setting_alone_is_a_failing_row_naming_the_other(library, gemini_client):
    rows = gemini_rows(health_of(library, {"GEMINI_MODELS": "gemini-a"}).run(providers=True))

    assert rows == [("gemini", False, "GEMINI_MODELS is set and GEMINI_API_KEY isn't: no model of Google's is offered")]
    assert gemini_client.calls == 0


def test_the_checks_that_run_on_their_own_leave_google_alone(library, gemini_client):
    health_of(library, GEMINI_ENVIRON).run()

    assert gemini_client.calls == 0


def test_doctor_prints_geminis_rows_and_never_the_key(container, library, capsys, gemini_client):
    refused = gemini_models_error(400, "INVALID_ARGUMENT", "API_KEY_INVALID", message=f"Key {GEMINI_KEY} is bad")
    gemini_client.script(FakeInteraction(), models={"gemini-a": refused})
    checked = dataclasses.replace(container, health=health_of(library, GEMINI_ENVIRON))

    with pytest.raises(SystemExit) as stopped:
        main._doctor(checked, argparse.Namespace(inference=False))

    out = capsys.readouterr().out
    assert stopped.value.code == 1
    assert "[FAIL] gemini" in out and "Google refused the API key" in out
    assert GEMINI_KEY not in out


# The ensemble in ask (specs/013-llm-ensemble, contracts/interface.md, "ask --ensemble")

ALPHA = "Alpha says the dog rests [1]."
BETA = "Beta says the dog jumps [1]."
FINAL = "The dog jumps, then rests [1]."
ASKED = {"question": "Where is the dog?", "book": [], "chapter": [], "language": None, "model": None, "fallback": []}


def fake_cloud(name, replies=(), **options):
    return FakeLLM(
        list(replies) or [f"{name} on the dog [1]."], model=name, provider="fakecloud", cloud=True, **options
    )


def ensemble_container(container, library, scripted=None, enabled=True, local=None, default=False):
    """The container with FakeCloud offering fc-a and fc-b, the default panel, and fc-c, the default
    synthesizer, each scripted unless given, the local model too, and the order drawn from a seeded
    generator. With `default`, the tabs open on the ensemble (ENSEMBLE_DEFAULT). Returns it with the
    models, by name."""
    llms = {
        "fc-a": fake_cloud("fc-a", [ALPHA]),
        "fc-b": fake_cloud("fc-b", [BETA]),
        "fc-c": fake_cloud("fc-c", [FINAL]),
    }
    llms.update(scripted or {})
    provider = FakeCloud(models=llms)
    models = ModelChoices(
        local or FakeLLM([LOCAL_ANSWER]), CloudSetup(((provider, tuple(llms)),), (), {"fakecloud": "FakeCloud"})
    )
    defaults = EnsembleSettings(True, ("fc-a", "fc-b"), "fc-c", default=default) if enabled else EnsembleSettings()
    panels = create_panel_choices(models, defaults)
    questions = QuestionAnsweringService(library.settings, library.retrieval, models)
    answering = EnsembleAnswering(library.settings, questions, panels, lambda: Random(0))
    summaries = ChapterSummarizer(
        library.settings, models, library.catalog, library.processed, library.summary_store, library.retrieval
    )
    ensemble_summaries = EnsembleSummarizer(library.settings, summaries, panels, lambda: Random(0))
    replaced = dataclasses.replace(
        container,
        questions=questions,
        models=models,
        panels=panels,
        ensemble_answers=answering,
        summaries=summaries,
        ensemble_summaries=ensemble_summaries,
        saved_summaries=SummaryService(library.guard, summaries, ensemble_summaries),
    )
    return replaced, llms


def ask_ensemble(container, capsys, **options):
    return run(main._ask, container, capsys, **(ASKED | {"ensemble": True} | options))


# The tabs opening on the ensemble leave the commands as they were (specs/015-ensemble-default FR-009)


def test_with_the_tabs_opening_on_the_ensemble_ask_and_summarize_still_go_to_the_local_model(
    container, library, capsys, tmp_path
):
    book = library.add(tmp_path)
    opened, llms = ensemble_container(container, library, default=True)
    arguments = {"chapter": 1, "type": "brief", "language": None, "save": False, "model": None, "fallback": []}

    asked, asked_err = run(main._ask, opened, capsys, **ASKED)
    summarized, _ = run(main._summarize, opened, capsys, book=book.book_id, **arguments)

    assert opened.panels.opens_tabs
    assert asked.splitlines()[0].strip() == LOCAL_ANSWER
    assert asked_err == []
    assert summarized.strip().startswith(LOCAL_ANSWER)
    assert all(llm.calls == [] for llm in llms.values())


def test_the_commands_name_no_model_and_summarize_writes_a_standard_summary_unless_told():
    parser = main._build_parser()

    asked = parser.parse_args(["ask", "Where is the dog?"])
    summarized = parser.parse_args(["summarize", "book_001", "4"])

    assert (asked.model, asked.ensemble) == (None, False)
    assert (summarized.model, summarized.ensemble, summarized.type) == (None, False, "standard")


def test_ask_with_the_ensemble_says_where_the_question_goes_each_members_end_and_who_writes(
    container, library, capsys, tmp_path
):
    library.add(tmp_path)
    asked, _ = ensemble_container(container, library, {"fc-b": fake_cloud("fc-b", [BETA], delay=0.2)})

    _, err = ask_ensemble(asked, capsys)

    assert err[0].startswith(
        "The question and the passages found go to FakeCloud: fc-a and fc-b, which answer it each on their own."
    )
    assert re.fullmatch(r"fc-a \(FakeCloud\) answered in \d+\.\d s\.", err[1])
    assert re.fullmatch(r"fc-b \(FakeCloud\) answered in \d+\.\d s\.", err[2])
    assert err[3:] == ["fc-c (FakeCloud) writes the final answer."]


def test_ask_with_the_ensemble_prints_the_final_answer_its_sources_then_each_member_whole(
    container, library, capsys, tmp_path
):
    library.add(tmp_path)
    asked, _ = ensemble_container(container, library)

    out, _ = ask_ensemble(asked, capsys)

    lines = out.splitlines()
    assert lines[0].strip() == FINAL
    sources = lines.index("Sources:")
    assert lines[sources + 1].startswith("  [1] ")
    assert lines[sources + 2] == "Synthesized by fc-c (FakeCloud) from 2 answers"
    assert TIMING.match(lines[sources + 3])
    headers = [line for line in lines if line.startswith("--- ")]
    assert [re.sub(r"answer [AB] ---$", "answer ? ---", header) for header in headers] == [
        "--- fc-a (FakeCloud), answer ? ---",
        "--- fc-b (FakeCloud), answer ? ---",
    ]
    assert sorted(header[-5] for header in headers) == ["A", "B"]
    first = lines.index(headers[0])
    assert lines[first + 1 : first + 4] == [ALPHA, "", "Sources:"]
    assert lines[first + 4].startswith("  [1] ")
    assert re.fullmatch(r"\d+\.\ds, 100 \+ 20 tokens", lines[first + 5])


def test_ask_warns_when_the_synthesis_stopped_at_its_token_limit(container, library, capsys, tmp_path):
    library.add(tmp_path)
    asked, _ = ensemble_container(container, library, {"fc-c": fake_cloud("fc-c", [FINAL], finish_reasons=["length"])})

    out, _ = ask_ensemble(asked, capsys)

    lines = out.splitlines()
    warning = "  The final answer stopped at its token limit: raise max_tokens in config/generation.yaml."
    closing = "Synthesized by fc-c (FakeCloud) from 2 answers"
    assert lines.index("Sources:") < lines.index(warning) < lines.index(closing)


def test_ask_prints_a_failed_member_as_failed(container, library, capsys, tmp_path):
    library.add(tmp_path)
    failure = ModelFailedError("fc-b", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    asked, _ = ensemble_container(container, library, {"fc-b": fake_cloud("fc-b", fail=failure)})

    out, err = ask_ensemble(asked, capsys)

    assert "fc-b (FakeCloud) failed: it limited the rate." in err
    assert any(
        re.fullmatch(r"--- fc-b \(FakeCloud\): failed after \d+\.\d s: it limited the rate ---", line)
        for line in out.splitlines()
    )
    assert "Synthesized by fc-c (FakeCloud) from 1 answer" in out.splitlines()


def test_ask_prints_the_tokens_a_reply_without_text_spent(container, library, capsys, tmp_path):
    library.add(tmp_path)
    # Each reply came back to its end without text, its whole limit spent on reasoning, and was billed (FR-015).
    empty = {name: fake_cloud(name, [""], finish_reasons=[FINISHED_BY_LENGTH]) for name in ("fc-b", "fc-c")}
    asked, _ = ensemble_container(container, library, empty)

    with pytest.raises(SystemExit) as stopped:
        main._ask(asked, argparse.Namespace(**(ASKED | {"ensemble": True})))

    assert stopped.value.code == (
        "fc-c (FakeCloud) failed: it gave no answer, after reading 100 tokens and generating 20; "
        "no final answer was written."
    )
    member = r"--- fc-b \(FakeCloud\): failed after \d+\.\d s: it gave no answer, 100 \+ 20 tokens ---"
    assert any(re.fullmatch(member, line) for line in capsys.readouterr().out.splitlines())


def failing_members(*names):
    return {
        name: fake_cloud(name, fail=ModelFailedError(name, "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud"))
        for name in names
    }


def test_ask_prints_the_sentence_no_model_wrote_when_every_member_abstained(container, library, capsys, tmp_path):
    library.add(tmp_path)
    abstention = f"{NO_EVIDENCE_MARKER} The passages don't say."
    abstaining = {name: fake_cloud(name, [abstention]) for name in ("fc-a", "fc-b")}
    asked, llms = ensemble_container(container, library, abstaining)

    out, err = ask_ensemble(asked, capsys)

    # The sentence isn't streamed, since no model writes it: the command prints it (FR-012).
    lines = out.splitlines()
    assert lines[0] == ALL_ABSTAINED
    sources = lines.index("Sources:")
    assert "  No member of the panel found an answer in the sources." in lines[sources:]
    assert not any(line.startswith("Synthesized by ") for line in lines)
    assert llms["fc-c"].calls == []
    # After the notice, each member's end, and no line saying who writes the final answer.
    assert sorted(err[1:]) == [
        "fc-a (FakeCloud) found no answer in the passages.",
        "fc-b (FakeCloud) found no answer in the passages.",
    ]
    # Each member's abstention, whole, under no letter, since none was sent.
    assert [line for line in lines if line.startswith("--- ")] == [
        "--- fc-a (FakeCloud) ---",
        "--- fc-b (FakeCloud) ---",
    ]
    assert lines.count("  The model found no answer in the sources.") == 2


def test_ask_says_the_local_model_answered_alone_when_every_member_failed(container, library, capsys, tmp_path):
    library.add(tmp_path)
    asked, llms = ensemble_container(container, library, failing_members("fc-a", "fc-b"))

    out, err = ask_ensemble(asked, capsys)

    # Said as it starts, and again under its sources (FR-024).
    assert err[-1] == "Every member failed: fake-llm answers alone, locally."
    assert sorted(err[1:3]) == [
        "fc-a (FakeCloud) failed: it limited the rate.",
        "fc-b (FakeCloud) failed: it limited the rate.",
    ]
    lines = out.splitlines()
    assert lines[0].startswith(LOCAL_ANSWER.removesuffix("[1]."))
    sources = lines.index("Sources:")
    assert "Answered by fake-llm (local), alone, after every member failed" in lines[sources:]
    assert llms["fc-c"].calls == []
    failed = [line for line in lines if line.startswith("--- ")]
    assert [re.sub(r"\d+\.\d s", "? s", line) for line in failed] == [
        "--- fc-a (FakeCloud): failed after ? s: it limited the rate ---",
        "--- fc-b (FakeCloud): failed after ? s: it limited the rate ---",
    ]


def test_ask_discards_the_local_models_text_when_every_model_failed(container, library, capsys, tmp_path):
    library.add(tmp_path)
    asked, llms = ensemble_container(container, library, failing_members("fc-a", "fc-b"), local=failing_local())

    with pytest.raises(AllModelsFailedError):
        main._ask(asked, argparse.Namespace(**(ASKED | {"ensemble": True})))

    captured = capsys.readouterr()
    assert captured.out.startswith("Half an answer")
    err = captured.err.splitlines()
    assert "Every member failed: fake-llm answers alone, locally." in err
    assert err[-1] == "The text above is discarded: no model could answer."
    assert llms["fc-c"].calls == []


def test_when_the_synthesizer_fails_ask_prints_the_members_and_ends_with_status_1(container, library, capsys, tmp_path):
    library.add(tmp_path)
    failure = ModelFailedError("fc-c", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    failing = fake_cloud("fc-c", fail=failure, text_before_failure="The dog")
    asked, _ = ensemble_container(container, library, {"fc-c": failing})

    with pytest.raises(SystemExit) as stopped:
        main._ask(asked, argparse.Namespace(**(ASKED | {"ensemble": True})))

    assert stopped.value.code == "fc-c (FakeCloud) failed: it limited the rate; no final answer was written."
    captured = capsys.readouterr()
    assert ALPHA in captured.out and BETA in captured.out
    assert "The text above is discarded: no final answer was written." in captured.err


@pytest.mark.parametrize(
    ("options", "enabled", "message"),
    [
        (
            [],
            False,
            "The ensemble isn't enabled: set ENSEMBLE_ENABLED, ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER in .env, "
            "then run make up, which empties the library.",
        ),
        (
            ["--model", "fc-a"],
            True,
            "The ensemble's models are its panel and its synthesizer: it takes no model or fallbacks of its own.",
        ),
        (
            ["--fallback", "fc-a"],
            True,
            "The ensemble's models are its panel and its synthesizer: it takes no model or fallbacks of its own.",
        ),
    ],
)
def test_ask_with_the_ensemble_is_refused_by_the_service_before_anything_is_searched(
    container, library, monkeypatch, capsys, tmp_path, options, enabled, message
):
    library.add(tmp_path)
    asked, llms = ensemble_container(container, library, enabled=enabled)
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)

    with pytest.raises(SystemExit) as stopped:
        main.main(["ask", "Where is the dog?", "--ensemble", *options])

    assert stopped.value.code == f"error: {message}"
    assert capsys.readouterr().out == ""
    assert all(llm.calls == [] for llm in llms.values())


# The ensemble in summarize (specs/013-llm-ensemble, contracts/interface.md, "summarize --ensemble")

SUMMARY_A = "## Chapter overview\nAlpha says the quick brown fox jumps over the lazy dog."
SUMMARY_B = "## Chapter overview\nBeta says the fox goes back to the forest to rest for the day."
SUMMARY_FINAL = "## Chapter overview\nThe quick brown fox jumps over the lazy dog, then rests in the forest."
SUMMARIZED = {"chapter": 1, "type": "brief", "language": None, "save": False, "model": None, "fallback": []}


def summary_container(container, library, **changes):
    scripted = {
        "fc-a": fake_cloud("fc-a", [SUMMARY_A]),
        "fc-b": fake_cloud("fc-b", [SUMMARY_B]),
        "fc-c": fake_cloud("fc-c", [SUMMARY_FINAL]),
    }
    scripted.update(changes)
    return ensemble_container(container, library, scripted)


def summarize_ensemble(container, capsys, book_id, **options):
    return run(main._summarize, container, capsys, **(SUMMARIZED | {"book": book_id, "ensemble": True} | options))


def test_summarize_with_the_ensemble_says_where_the_chapter_goes_each_models_progress_and_the_report(
    container, library, capsys, tmp_path
):
    book = library.add(tmp_path)
    asked, _ = summary_container(container, library)

    _, err = summarize_ensemble(asked, capsys, book.book_id)

    assert err[0].startswith(
        "The chapter's text goes to FakeCloud: fc-a and fc-b, which summarize it each on their own."
    )
    assert "fc-a: Writing the final summary" in err and "fc-b: Writing the final summary" in err
    assert "fc-c: Writing the final summary from 2 summaries" in err
    [line] = [line for line in err if line.startswith("synthesis: ")]
    assert re.fullmatch(
        r"synthesis: \d+ steps, \d+ cited, \d+ statements without a source, \d+\.\ds, fc-c \(FakeCloud\), "
        r"from 2 summaries with the chapter's text, 100 tokens read and 20 generated",
        line,
    )


def test_summarize_with_the_ensemble_prints_the_final_summary_then_each_members(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    asked, _ = summary_container(container, library)

    out, _ = summarize_ensemble(asked, capsys, book.book_id)

    lines = out.splitlines()
    assert lines[:2] == ["## Chapter overview", lines[1]] and lines[1].startswith("The quick brown fox jumps")
    headers = [line for line in lines if line.startswith("--- ")]
    assert [re.sub(r"summary [AB] ---$", "summary ? ---", header) for header in headers] == [
        "--- fc-a (FakeCloud), summary ? ---",
        "--- fc-b (FakeCloud), summary ? ---",
    ]
    assert out.index("Alpha says") > out.index(headers[0]) and out.index("Beta says") > out.index(headers[1])
    reports = [line for line in lines if re.match(r"\w+: \d+/\d+ chunks in \d+ steps, ", line)]
    assert len(reports) == 2
    for name, report in zip(("fc-a", "fc-b"), reports, strict=True):
        assert re.search(rf"\d+\.\ds, {name} \(FakeCloud\), \d+ tokens read and \d+ generated$", report)
    assert out.index(reports[0]) < out.index(headers[1])


def test_summarize_with_the_ensemble_saves_only_the_final_summary(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    asked, _ = summary_container(container, library)

    _, err = summarize_ensemble(asked, capsys, book.book_id, save=True)

    [saved] = [line for line in err if line.startswith("Saved to ")]
    assert saved.endswith(f"{book.book_id}/chapter_01_brief.md")
    folder = library.root / "summaries" / book.book_id
    assert [path.name for path in folder.glob("*.md")] == ["chapter_01_brief.md"]
    record = json.loads((folder / "chapter_01_brief.json").read_text(encoding="utf-8"))
    assert (record["model"], record["ensemble"]["outcome"]) == ("fc-c", "synthesized")


def test_when_the_synthesizer_fails_summarize_prints_the_members_saves_nothing_and_ends_with_status_1(
    container, library, capsys, tmp_path
):
    book = library.add(tmp_path)
    failure = ModelFailedError("fc-c", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    asked, _ = summary_container(container, library, **{"fc-c": fake_cloud("fc-c", fail=failure)})

    with pytest.raises(SystemExit) as stopped:
        main._summarize(
            asked, argparse.Namespace(**(SUMMARIZED | {"book": book.book_id, "save": True, "ensemble": True}))
        )

    assert stopped.value.code == (
        "fc-c (FakeCloud) failed at step 1: it limited the rate; no final summary was written. It was asked with "
        "the members' summaries and the chapter's text. Nothing was saved."
    )
    out = capsys.readouterr().out
    assert "Alpha says" in out and "Beta says" in out
    assert not list((library.root / "summaries").rglob("*.json"))


# summarize --save changes the library, under its lock and in its journal (.specify/bugs/summaries-journal)


def test_summarize_save_saves_through_the_library_and_says_where(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    journal = trace_journal(library)

    out, err = run(main._summarize, container, capsys, **(SUMMARIZED | {"book": book.book_id, "save": True}))

    assert err[-1] == f"Saved to {library.root}/summaries/{book.book_id}/chapter_01_brief.md"
    assert [entry[:2] for entry in journal] == [("begin", "save_summary"), ("end",)]
    assert (library.root / "summaries" / book.book_id / "chapter_01_brief.md").read_text() == out.rstrip("\n")


def test_summarize_save_is_refused_before_any_model_is_called_while_the_library_changes(
    container, library, capsys, tmp_path
):
    book = library.add(tmp_path)
    calls = len(library.llm.calls)

    with Library(library.settings, library.root).guard.exclusive(), pytest.raises(LibraryBusyError):
        run(main._summarize, container, capsys, **(SUMMARIZED | {"book": book.book_id, "save": True}))

    assert len(library.llm.calls) == calls
    assert not list((library.root / "summaries").rglob("*.md"))


def test_summarize_without_save_takes_no_lock(container, library, capsys, tmp_path):
    book = library.add(tmp_path)

    with Library(library.settings, library.root).guard.exclusive():
        out, err = run(main._summarize, container, capsys, **(SUMMARIZED | {"book": book.book_id}))

    assert out.strip() and not any(line.startswith("Saved to") for line in err)


def test_summarize_says_a_failed_member_as_it_fails_and_in_the_report(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    asked, llms = summary_container(container, library, **failing_members("fc-b"))

    out, err = summarize_ensemble(asked, capsys, book.book_id)

    # As it happens, then at the report's end, with the step it failed at (FR-023, FR-021).
    assert "⚠️ fc-b (FakeCloud) failed: it limited the rate." in err
    assert "fc-c: Writing the final summary from 1 summary" in err
    assert err[-1] == "fc-b (FakeCloud) failed at step 1: it limited the rate."
    [synthesis] = [line for line in err if line.startswith("synthesis: ")]
    assert "from 1 summary with the chapter's text" in synthesis
    lines = out.splitlines()
    assert "--- fc-b (FakeCloud): failed: it limited the rate ---" in lines
    assert "--- fc-a (FakeCloud), summary A ---" in lines
    assert len(llms["fc-c"].calls) == 1


def test_summarize_says_the_local_model_summarized_alone_when_every_member_failed(container, library, capsys, tmp_path):
    book = library.add(tmp_path)
    scripted = failing_members("fc-a", "fc-b") | {"fc-c": fake_cloud("fc-c", [SUMMARY_FINAL])}
    asked, llms = ensemble_container(container, library, scripted, local=FakeLLM([SUMMARY_A]))

    out, err = summarize_ensemble(asked, capsys, book.book_id)

    # Said as it starts, then the local summary's report, as today's, then each failure (FR-024).
    assert "Every member failed: fake-llm summarizes it alone, locally." in err
    assert err[-2:] == [
        "fc-a (FakeCloud) failed at step 1: it limited the rate.",
        "fc-b (FakeCloud) failed at step 1: it limited the rate.",
    ]
    assert not [line for line in err if line.startswith("synthesis: ")]
    lines = out.splitlines()
    assert lines[:2] == SUMMARY_A.splitlines()
    assert [line for line in lines if line.startswith("--- ")] == [
        "--- fc-a (FakeCloud): failed: it limited the rate ---",
        "--- fc-b (FakeCloud): failed: it limited the rate ---",
    ]
    assert llms["fc-c"].calls == []


# Another panel or synthesizer for a command (specs/013-llm-ensemble, US3, FR-008, FR-038)

ENSEMBLE_OFFERED = "Offered: fake-llm (local), fc-a (FakeCloud), fc-b (FakeCloud), fc-c (FakeCloud)."


def test_member_and_synthesizer_each_replace_their_own_default(container, library, capsys, monkeypatch, tmp_path):
    library.add(tmp_path)
    asked, llms = ensemble_container(container, library)
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)

    main.main(
        ["ask", "Where is the dog?", "--ensemble", "--member", "fc-a", "--member", "fake-llm", "--synthesizer", "fc-c"]
    )
    err = capsys.readouterr().err.splitlines()
    main.main(["ask", "Where is the dog?", "--ensemble", "--synthesizer", "fake-llm"])
    other = capsys.readouterr().err.splitlines()

    assert err[0].startswith(
        "The question and the passages found go to FakeCloud: fc-a, and to fake-llm, locally, which answer it each on "
        "their own. Their answers, with the question and the passages, then go to FakeCloud: fc-c, which writes"
    )
    assert "If every member fails, the request ends with an error." in err[0]
    assert len(llms["fc-b"].calls) == 1  # asked by the second request only
    assert other[0].startswith("The question and the passages found go to FakeCloud: fc-a and fc-b, which answer")
    assert "then go to fake-llm, locally, which writes the final answer." in other[0]


@pytest.mark.parametrize("command", ["ask", "summarize"])
@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--member", "fc-a"], f"A panel needs two or more models. {ENSEMBLE_OFFERED}"),
        (["--member", "fc-a", "--member", "fc-a"], f"fc-a is in the panel twice. {ENSEMBLE_OFFERED}"),
        (["--member", "fc-a", "--member", "fc-x"], f"fc-x isn't offered. {ENSEMBLE_OFFERED}"),
        (["--synthesizer", "fc-x"], f"fc-x isn't offered. {ENSEMBLE_OFFERED}"),
        (["--synthesizer", ""], f"Name the model that writes the final answer. {ENSEMBLE_OFFERED}"),
        (
            ["--synthesizer", "fc-a"],
            "fc-a is in the panel, so it can't write the final answer: pick a model outside the panel. "
            f"{ENSEMBLE_OFFERED}",
        ),
    ],
)
def test_a_panel_that_breaks_a_rule_is_refused_by_the_service_before_anything_is_searched(
    container, library, capsys, monkeypatch, tmp_path, command, options, message
):
    book = library.add(tmp_path)
    asked, llms = ensemble_container(container, library)
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)
    arguments = ["ask", "Where is the dog?"] if command == "ask" else ["summarize", book.book_id, "1"]

    with pytest.raises(SystemExit) as stopped:
        main.main([*arguments, "--ensemble", *options])

    assert stopped.value.code == f"error: {message}"
    assert capsys.readouterr().out == ""
    assert all(llm.calls == [] for llm in llms.values())


@pytest.mark.parametrize("command", ["ask", "summarize"])
@pytest.mark.parametrize("options", [["--member", "fc-a", "--member", "fc-b"], ["--synthesizer", "fc-c"]])
def test_a_panel_or_a_synthesizer_without_the_ensemble_is_refused_by_the_service(
    container, library, capsys, monkeypatch, tmp_path, command, options
):
    book = library.add(tmp_path)
    asked, llms = ensemble_container(container, library)
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)
    arguments = ["ask", "Where is the dog?"] if command == "ask" else ["summarize", book.book_id, "1"]

    with pytest.raises(SystemExit) as stopped:
        main.main([*arguments, *options])

    assert stopped.value.code == "error: A panel and a synthesizer belong to the ensemble: ask for it to name them."
    assert all(llm.calls == [] for llm in llms.values())


# The commands' --vault (specs/016-obsidian-vault, contracts/interface.md, The commands).

VAULT_SAVED = datetime(2026, 12, 11, 22, 14)


def with_vault(container, library, root):
    """The container with the vault in `root`, saving through its own services, the time frozen."""
    vault = VaultService(
        VaultFolder(root),
        library.catalog,
        container.summaries,
        container.ensemble_summaries,
        container.questions,
        container.ensemble_answers,
        clock=lambda: VAULT_SAVED,
    )
    return dataclasses.replace(container, vault=vault)


@pytest.fixture
def vault_root(tmp_path):
    root = tmp_path / "vault"
    root.mkdir()
    return root


def vault_files(root):
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


@pytest.mark.parametrize("argv", [["ask", "Where is the dog?", "--vault"], ["summarize", "book_001", "1", "--vault"]])
def test_without_a_vault_vault_stops_before_any_notice_or_model_call(container, library, monkeypatch, capsys, argv):
    asked, llms = ensemble_container(container, library)
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: asked)

    with pytest.raises(SystemExit) as stopped:
        main.main([*argv, "--model", "fc-b"])

    assert stopped.value.code == "error: The vault isn't set: set OBSIDIAN_VAULT in .env and run make up."
    assert capsys.readouterr().err == ""
    assert all(llm.calls == [] for llm in llms.values())


def test_ask_vault_prints_the_answer_as_before_and_where_its_note_went(
    container, library, capsys, tmp_path, vault_root
):
    library.add(tmp_path)
    asked = with_vault(
        asking(container, library, ModelChoices.local_only(FakeLLM([LOCAL_ANSWER]))), library, vault_root
    )

    out, err = run(main._ask, asked, capsys, **ASKED, vault=True)

    assert out.splitlines()[0].strip() == LOCAL_ANSWER
    assert vault_files(vault_root) == ["one/Questions and answers.md", "one/one.md"]
    assert err == ["Saved to the vault: one/Questions and answers.md"]
    # The service, given the same answer, writes the same file.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    answer = asked.questions.answer(ASKED["question"], RetrievalFilters())
    with_vault(asked, library, elsewhere).vault.save_answer(answer, RetrievalFilters())
    path = "one/Questions and answers.md"
    assert (vault_root / path).read_bytes() == (elsewhere / path).read_bytes()


def test_ask_vault_with_the_ensemble_saves_its_final_answer(container, library, capsys, tmp_path, vault_root):
    library.add(tmp_path)
    asked, _ = ensemble_container(container, library)

    out, err = run(main._ask, with_vault(asked, library, vault_root), capsys, **ASKED, ensemble=True, vault=True)

    assert FINAL in out
    path = "one/Questions and answers.md"
    assert err[-1] == f"Saved to the vault: {path}"
    assert "Synthesized by `fc-c`" in (vault_root / path).read_text(encoding="utf-8")


def test_ask_vault_without_a_final_answer_says_nothing_was_saved_after_why(
    container, library, capsys, tmp_path, vault_root
):
    library.add(tmp_path)
    failure = ModelFailedError("fc-c", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    asked, _ = ensemble_container(container, library, {"fc-c": fake_cloud("fc-c", fail=failure)})

    with pytest.raises(SystemExit) as stopped:
        main._ask(with_vault(asked, library, vault_root), argparse.Namespace(**ASKED, ensemble=True, vault=True))

    assert stopped.value.code == "Nothing was saved to the vault: no model wrote an answer."
    err = capsys.readouterr().err.splitlines()
    assert err[-1] == "fc-c (FakeCloud) failed: it limited the rate; no final answer was written."
    assert vault_files(vault_root) == []


def test_summarize_vault_saves_the_summary_and_says_where(container, library, capsys, tmp_path, vault_root):
    book = library.add(tmp_path)
    summarizing = with_vault(container, library, vault_root)

    out, err = run(main._summarize, summarizing, capsys, **SUMMARIZED, book=book.book_id, vault=True)

    assert "Chapter overview" in out
    assert err[-1] == "Saved to the vault: one/Summaries/01 One.md"
    _, again = run(main._summarize, summarizing, capsys, **SUMMARIZED, book=book.book_id, vault=True)
    assert again[-1] == "Replaced chapter 1's summary in the vault: one/Summaries/01 One.md"


def test_summarize_save_and_vault_keeps_it_in_the_library_then_in_the_vault(
    container, library, capsys, tmp_path, vault_root
):
    book = library.add(tmp_path)

    _, err = run(
        main._summarize,
        with_vault(container, library, vault_root),
        capsys,
        **(SUMMARIZED | {"save": True}),
        book=book.book_id,
        vault=True,
    )

    assert err[-2].startswith("Saved to ") and err[-1] == "Saved to the vault: one/Summaries/01 One.md"
    assert len(library.summary_documents.saved()) == 1
    assert vault_files(vault_root) == ["one/Summaries/01 One.md", "one/one.md"]


def test_summarize_vault_with_the_ensemble_saves_its_final_summary_or_says_nothing_was_saved(
    container, library, capsys, tmp_path, vault_root
):
    book = library.add(tmp_path)
    asked, _ = summary_container(container, library)

    _, err = summarize_ensemble(with_vault(asked, library, vault_root), capsys, book.book_id, vault=True)

    assert err[-1] == "Saved to the vault: one/Summaries/01 One.md"
    failure = ModelFailedError("fc-c", "fakecloud", FailureReason.RATE_LIMITED, label="FakeCloud")
    failing, _ = summary_container(container, library, **{"fc-c": fake_cloud("fc-c", fail=failure)})
    with pytest.raises(SystemExit) as stopped:
        summarize_ensemble(with_vault(failing, library, vault_root), capsys, book.book_id, vault=True)
    assert stopped.value.code == "Nothing was saved to the vault: no model wrote a summary."


def test_a_refused_save_ends_with_its_error_after_the_answer_was_printed(
    container, library, monkeypatch, capsys, tmp_path, vault_root
):
    book = library.add(tmp_path)
    summarizing = with_vault(container, library, vault_root)
    (vault_root / "one").mkdir()
    for name in ("one.md", "Copy.md"):
        (vault_root / "one" / name).write_text(f"---\nbook-rag: book\nchecksum: {book.checksum}\n---\n")
    monkeypatch.setattr(main, "build_container", lambda console_logs=False: summarizing)

    with pytest.raises(SystemExit) as stopped:
        main.main(["summarize", book.book_id, "1", "--type", "brief", "--vault"])

    assert stopped.value.code == (
        "error: Two book cards in the vault are the same book: one/Copy.md and one/one.md. Keep one, and save again."
    )
    assert "Chapter overview" in capsys.readouterr().out


def test_the_help_offers_vault_on_ask_and_summarize():
    parser = main._build_parser()
    commands = next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))

    ask, summarize = (" ".join(commands.choices[name].format_help().split()) for name in ("ask", "summarize"))

    assert "--vault save the final answer to the Obsidian vault (OBSIDIAN_VAULT)" in ask
    assert "--vault save the final summary to the Obsidian vault (OBSIDIAN_VAULT)" in summarize

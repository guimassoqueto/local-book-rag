"""Runs the ensemble's synthesis on the real models, as the application reads it.

Each allowed cloud model, and the stack's local model, writes the final answer from members'
answers written for the test (specs/013-llm-ensemble, SC-005, FR-039; constitution V). A provider
runs only when its two settings are both set in the shell that runs `make test-integration`, and is
skipped on its own otherwise; the local model's cases go to the stack's Ollama, on localhost:11434
unless OLLAMA_BASE_URL says otherwise, as test_generation.py's do. With ENSEMBLE_ENABLED,
ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER exported too, one question goes end to end through the
default panel. Every cloud case is a paid request.

The run also prints, for each model, each synthesis prompt's estimate beside the count the provider
reported. Run with `-s` to see it.
"""

import os
import re
from pathlib import Path
from time import perf_counter

import pytest
import yaml

from app.config.loader import load_settings
from app.config.settings import EnvironmentSettings, read_ensemble_settings
from app.container import CLOUD_PROVIDERS
from app.generation.base import Generation
from app.generation.choices import ModelChoices
from app.generation.ensemble import EnsembleOutcome, Finished, MemberOutcome, create_panel_choices, in_parallel
from app.generation.ensemble_answers import EnsembleAnswering, synthesize
from app.generation.ensemble_summaries import EnsembleSummarizer
from app.generation.factory import CloudSetup, create_llm_provider
from app.generation.prompts import _SECTIONS, PanelAnswer, question_answering_messages, summary_synthesis_messages
from app.generation.question_answering import QuestionAnsweringService
from app.generation.summarization import ChapterSummarizer, SummaryRun, chapter_text, uncited
from app.ingestion.chunker import Chunk
from app.ingestion.language import reply_language
from app.retrieval.base import Passage, RetrievalFilters
from app.retrieval.pipeline import RetrievalResult
from app.storage.catalog import BookCatalog
from app.storage.repositories import SummaryDocuments
from app.utils.ollama_runtime import OllamaRuntime
from tests.fakes import FakeChunks, WordLocator
from tests.integration.test_cloud_generation import (
    CREDENTIALS,
    MEASURES,
    Measured,
    excerpt_book,
    pairs,
    parameters,
)

HERE = Path(__file__).parent
CASES = yaml.safe_load((HERE / "ensemble_cases.yaml").read_text(encoding="utf-8"))
CLOUD_CASES = yaml.safe_load((HERE / "cloud_cases.yaml").read_text(encoding="utf-8"))
EXCERPT = CLOUD_CASES["excerpt"]
SUMMARY_TYPE = CLOUD_CASES["summary_type"]
LOCAL = "local"

pytestmark = pytest.mark.integration


def synthesizers():
    """Each allowed cloud model, then the stack's local model."""
    return [*pairs(), pytest.param(LOCAL, None, id="local")]


def two_of_a_kind():
    """Each provider allowing two models or more, with its first two; the others are skipped."""
    params = []
    for name, credentials in CREDENTIALS.items():
        if credentials.api_key is not None and len(credentials.models) >= 2:
            params.append(pytest.param(name, credentials.models[:2], id=name))
        else:
            reason = f"{name.upper()}_API_KEY and two models in {name.upper()}_MODELS aren't set"
            params.append(pytest.param(name, None, marks=pytest.mark.skip(reason=reason), id=name))
    return params


@pytest.fixture(scope="module")
def settings():
    return load_settings(EnvironmentSettings().config_dir)


@pytest.fixture(scope="module")
def clouds(settings):
    """Each configured provider, with the repository's profile, as the container builds it."""
    return {
        name: CLOUD_PROVIDERS[name](credentials, settings.cloud_profiles[name])
        for name, credentials in CREDENTIALS.items()
        if credentials.api_key is not None and credentials.models
    }


@pytest.fixture(scope="module")
def local(settings):
    """The stack's local model, through its Ollama, as the container builds it."""
    url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    return create_llm_provider(settings, OllamaRuntime(url, settings.ollama.request_timeout_seconds))


@pytest.fixture(scope="module")
def chunks():
    return [
        Chunk(
            chunk_id=f"book_test_chapter_01_chunk_{index:04d}",
            book_id="book_test",
            book_title=EXCERPT["book_title"],
            chapter_number=1,
            chapter_title=EXCERPT["chapter_title"],
            section_title=section["title"],
            chunk_index=index,
            language="en",
            text=" ".join(section["text"].split()),
        )
        for index, section in enumerate(EXCERPT["sections"])
    ]


@pytest.fixture(scope="module", autouse=True)
def synthesis_report():
    """Prints, after the module's tests, each synthesis prompt's estimate beside the provider's count."""
    yield
    for (provider, model), rows in sorted(MEASURES.items()):
        rows = [row for row in rows if row[0].startswith(("synthesis", "member"))]
        if not rows:
            continue
        print(f"\n{provider} {model}: estimate, counted, ratio, generated, finish")
        for what, estimate, counted, generated, finish in rows:
            print(f"  {what:<44} {estimate:>6} {counted:>6} {counted / estimate:>6.3f} {generated:>6} {finish}")


class ExcerptRetrieval:
    """A search that finds the excerpt's passages, in its order, whatever is asked."""

    def __init__(self, chunks):
        self.passages = tuple(Passage(chunk, rerank_score=1.0) for chunk in chunks)

    def search(self, query, filters, config=None):
        return RetrievalResult(query, self.passages, self.passages, 0.0, 0.0)


def mentions(text):
    """The phrases of the cases' list that a text holds, in any case."""
    return [phrase for phrase in CASES["mentions"] if phrase.casefold() in text.casefold()]


@pytest.mark.parametrize(("provider", "model"), synthesizers())
@pytest.mark.parametrize("case", CASES["answers"], ids=lambda case: case["name"])
def test_a_synthesis_keeps_to_the_passages_and_never_mentions_the_drafts(
    settings, clouds, local, chunks, provider, model, case
):
    llm = local if provider == LOCAL else clouds[provider].model(model)
    measured = Measured(llm, provider, f"synthesis: {case['name'][:33]}")
    task = parameters(settings)
    budget = int(llm.context_size() * (1 - settings.generation.context.safety_margin)) - task.max_tokens
    answers = [
        PanelAnswer(" ".join(answer["text"].split()), answer.get("abstained", False)) for answer in case["answers"]
    ]

    _, generation, reply, _ = synthesize(measured, case["question"], chunks, answers, None, task, budget)

    assert not reply.insufficient_evidence, reply.text
    assert not reply.invented_citations, reply.text
    assert case["cites"] in {citation.number for citation in reply.citations}, reply.text
    assert generation.stats.finish_reason != "length", reply.text
    assert not mentions(reply.text), reply.text
    if "absent" in case:
        assert case["absent"] not in reply.text, reply.text
    if "language" in case:
        assert reply_language(reply.text) == case["language"], reply.text


def test_a_question_goes_end_to_end_through_the_default_panel(settings, clouds, local, chunks):
    ensemble = read_ensemble_settings(os.environ)
    if not ensemble.enabled:
        pytest.skip("ENSEMBLE_ENABLED, ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER aren't exported")
    kinds = {name: cloud.label for name, cloud in clouds.items()}
    setup = CloudSetup(tuple((cloud, CREDENTIALS[name].models) for name, cloud in clouds.items()), (), kinds)
    models = ModelChoices(local, setup)
    questions = QuestionAnsweringService(settings, ExcerptRetrieval(chunks), models)
    answering = EnsembleAnswering(settings, questions, create_panel_choices(models, ensemble))

    answer = answering.answer(CASES["answers"][0]["question"], RetrievalFilters())

    assert answer.outcome is EnsembleOutcome.SYNTHESIZED, answer.synthesizer_failure
    assert [member.outcome for member in answer.members] == [MemberOutcome.ANSWERED] * len(answer.members)
    final = answer.final
    assert final.citations and not final.invented_citations, final.text
    assert final.generation.stats.finish_reason != "length", final.text
    assert not mentions(final.text), final.text


@pytest.mark.parametrize(("provider", "models"), two_of_a_kind())
def test_two_models_of_one_provider_answer_at_the_same_time_through_its_client(
    settings, clouds, local, chunks, provider, models
):
    """Members of one provider share its SDK client (research.md R3): two of them, at once."""
    cloud = clouds[provider]
    questions = QuestionAnsweringService(settings, ExcerptRetrieval(chunks), ModelChoices(local, CloudSetup()))
    question = CASES["answers"][0]["question"]
    messages = question_answering_messages(question, chunks, None)

    def task(name):
        llm = Measured(cloud.model(name), provider, f"member: {name[:36]}")

        def run(emit):
            started = perf_counter()
            stream = questions.reply_stream(llm, question, messages, chunks)
            while True:
                try:
                    next(stream)
                except StopIteration as stop:
                    _, reply, _ = stop.value
                    return started, perf_counter(), reply

        return run

    ended = {
        event.index: event for event in in_parallel([task(name) for name in models]) if isinstance(event, Finished)
    }

    assert [ended[index].failure for index in (0, 1)] == [None, None]
    (first_started, first_ended, first), (second_started, second_ended, second) = (ended[0].result, ended[1].result)
    assert first_started < second_ended and second_started < first_ended, "the two requests didn't overlap"
    for reply in (first, second):
        assert reply.citations and not reply.invented_citations, reply.text


class Recorded:
    """A model whose replies are kept, to read what it wrote before lookup cited it."""

    def __init__(self, llm):
        self._llm = llm
        self.model = llm.model
        self.provider = llm.provider
        self.check_abstentions = llm.check_abstentions
        self.texts = []

    def context_size(self):
        return self._llm.context_size()

    def count_tokens(self, text):
        return self._llm.count_tokens(text)

    def stream(self, messages, parameters):
        for event in self._llm.stream(messages, parameters):
            if isinstance(event, Generation):
                self.texts.append(event.text)
            yield event

    def generate(self, messages, parameters):
        generation = self._llm.generate(messages, parameters)
        self.texts.append(generation.text)
        return generation


def excerpt_summarizer(settings, models, chunks, directory):
    catalog = BookCatalog(directory / "catalog.db")
    catalog.add(excerpt_book(chunks))
    documents = SummaryDocuments(directory / "summaries")
    return ChapterSummarizer(settings, models, catalog, FakeChunks(chunks), documents, WordLocator(chunks))


@pytest.mark.parametrize(("provider", "model"), synthesizers())
@pytest.mark.parametrize("case", CASES["summaries"], ids=lambda case: case["name"])
def test_a_summary_synthesis_keeps_the_types_sections_and_writes_no_citation(
    settings, clouds, local, chunks, provider, model, case, tmp_path
):
    llm = local if provider == LOCAL else clouds[provider].model(model)
    recorded = Recorded(Measured(llm, provider, f"synthesis: {case['name'][:33]}"))
    summaries = excerpt_summarizer(settings, ModelChoices(local, CloudSetup()), chunks, tmp_path)
    book, loaded = summaries.chapter("book_test", 1)
    style = summaries.style_of(SUMMARY_TYPE)
    drafts = [PanelAnswer(summary["text"].strip()) for summary in case["summaries"]]
    text = None if case.get("without_chapter") else chapter_text(loaded)
    messages = summary_synthesis_messages(
        book.title, loaded[0].chapter_title, drafts, style.target_words, style.style, None, book.language, text
    )
    run = SummaryRun(recorded, book.language, None, loaded[0].chapter_title)

    final = summaries.write_from(run, book, loaded, SUMMARY_TYPE, messages, "synthesis", lambda message: None)

    written = recorded.texts[0]
    missing = [heading for heading in _SECTIONS["English"] if f"## {heading}".casefold() not in written.casefold()]
    assert not missing, written
    assert not re.search(r"\[\d+\]", written), written
    assert final.incomplete_steps == 0, written
    assert not mentions(written), written
    for absent in case.get("absent", []):
        assert absent not in written, written
    assert final.statements > 0, written


def test_a_summary_goes_end_to_end_through_the_default_panel(settings, clouds, local, chunks, tmp_path):
    ensemble = read_ensemble_settings(os.environ)
    if not ensemble.enabled:
        pytest.skip("ENSEMBLE_ENABLED, ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER aren't exported")
    kinds = {name: cloud.label for name, cloud in clouds.items()}
    setup = CloudSetup(tuple((cloud, CREDENTIALS[name].models) for name, cloud in clouds.items()), (), kinds)
    models = ModelChoices(local, setup)
    summaries = excerpt_summarizer(settings, models, chunks, tmp_path)
    service = EnsembleSummarizer(settings, summaries, create_panel_choices(models, ensemble))

    summary = service.summarize("book_test", 1, SUMMARY_TYPE)

    assert summary.outcome is EnsembleOutcome.SYNTHESIZED, summary.synthesizer_failure
    assert [member.outcome for member in summary.members] == [MemberOutcome.ANSWERED] * len(summary.members)
    final = summary.final
    assert final.strategy == "synthesis" and summary.read_chapter
    assert final.statements > 0 and final.citations, final.text
    assert final.incomplete_steps == 0, final.text
    assert not mentions(uncited(final.text)), final.text

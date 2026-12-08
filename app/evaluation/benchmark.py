"""Runs reproducible experiments and writes machine-readable results.

An experiment is a YAML file in benchmarks/experiments: a kind, and variants that are the normal
configuration plus overrides. Everything runs in benchmarks/workspace, on its own catalog, files
and ChromaDB collections, so the real library is never touched. Variants that index the same way
share a workspace, so a book is only ever indexed once for each way of indexing it.
"""

import csv
import hashlib
import json
import platform
import re
import statistics
import subprocess
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from random import Random
from time import perf_counter
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from app.config.settings import EnvironmentSettings, JudgeConfig, Settings
from app.container import Container, assemble, build_pipeline
from app.errors import BookRagError, ConfigurationError, GenerationError, PromptTooLongError
from app.evaluation.dataset import (
    BenchmarkQuestion,
    ChapterKeyPoints,
    dataset_checksum,
    load_dataset,
    relevant_chunks,
    validate_against_book,
)
from app.evaluation.generation_metrics import (
    RagasJudge,
    abstention_is_correct,
    citation_accuracy,
    language_matches,
)
from app.evaluation.kinds import ExperimentKind
from app.evaluation.performance import measure
from app.evaluation.retrieval_metrics import (
    context_precision,
    context_recall,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)
from app.evaluation.summary_metrics import SummaryJudge
from app.generation.base import FINISHED_BY_LENGTH, Generation, GenerationParameters, LLMProvider
from app.generation.ensemble import PanelChoices
from app.generation.ensemble_answers import all_abstained, synthesize
from app.generation.ensemble_summaries import EnsembleSummarizer
from app.generation.factory import create_llm_provider
from app.generation.prompts import PanelAnswer, answer_letter, question_answering_messages
from app.generation.question_answering import Reply, abstention_checked, read_reply
from app.generation.summarization import ChapterSummary, SummaryRun, uncited
from app.ingestion.chunker import Chunk
from app.ingestion.validation import validate_upload
from app.retrieval.base import RetrievalFilters
from app.services.reset_service import CONFIRM_RESET_EVERYTHING
from app.storage.catalog import Book, BookStatus, utc_now
from app.utils.gpu import query_gpu
from app.utils.hashing import file_checksum
from app.utils.ollama_runtime import OllamaRuntime

_SEED = 0
_PERFORMANCE_CONTEXT_CHUNKS = 4
# The packages a result's numbers pass through, read first when two runs differ. Every installed
# distribution is recorded too, under "installed" (.specify/bugs/judge-packages).
_TRACKED_PACKAGES = (
    "bm25s",  # lexical retrieval
    "chromadb",
    "instructor",  # the RAGAS judge's structured output
    "llama-index-core",
    "llama-index-embeddings-ollama",  # every embedding
    "llama-index-llms-ollama",  # every local model call: answers, summaries, judges
    "markdown",  # every book's text
    "ollama",
    "openai",  # the RAGAS judge's embeddings, and the OpenAI provider
    "py3langid",  # language_consistency, and the language a prompt asks for
    "pystemmer",  # lexical retrieval
    "ragas",
    "sentence-transformers",
    "tiktoken",  # token counts: chunks and prompts
    "tokenizers",  # token counts: chunks and prompts
    "torch",
    "transformers",
)

_RETRIEVAL_METRICS = ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_10", "context_precision", "context_recall")
_GENERATION_METRICS = (
    "faithfulness",
    "answer_correctness",
    "answer_relevance",
    "citation_accuracy",
    "language_consistency",
    "abstention_quality",
)
_PERFORMANCE_METRICS = (
    "load_seconds",
    "time_to_first_token",
    "prompt_tokens_per_second",
    "generation_tokens_per_second",
    "total_seconds",
    "idle_vram_mb",
    "peak_vram_mb",
    "idle_ram_mb",
    "peak_ram_mb",
    "gpu_fraction",
)
_SUMMARY_METRICS = (
    "argument_coverage",
    "concept_preservation",
    "factual_consistency",
    "coherence",
    "completeness",
    "citation_traceability",
    "chunks_covered_share",
)


class EnsembleVariant(BaseModel):
    """An ensemble of local models, as a variant runs it (specs/013-llm-ensemble, contracts/benchmark.md).

    Attributes:
        members: the panel, two or more, none twice, each with a profile in llm_profiles.
        synthesizer: the model that writes the final answer or summary, outside the panel.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    members: tuple[str, ...]
    synthesizer: str


class VariantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    overrides: dict[str, Any] = Field(default_factory=dict)
    # The variant's overrides apply to every model of the ensemble.
    ensemble: EnsembleVariant | None = None


class Experiment(BaseModel):
    """One experiment file.

    Attributes:
        name: names the results.
        kind: what it measures.
        description: why it exists.
        variants: the configurations it compares.
        judge: the model that scores generation and summaries.
        runs: measured runs per variant, for performance.
        max_tokens: tokens to generate per run, for performance.
        prompt_book: the dataset's book to take the prompt from, for performance. The first by default.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    kind: ExperimentKind
    description: str
    variants: tuple[VariantConfig, ...]
    judge: JudgeConfig | None = None
    runs: PositiveInt = 3
    max_tokens: PositiveInt = 256
    prompt_book: str | None = None

    @model_validator(mode="after")
    def distinct_variants(self) -> "Experiment":
        names = [variant.name for variant in self.variants]
        if len(set(names)) != len(names):
            raise ValueError("variant names have to differ: results are grouped by them")
        return self


def load_experiment(path: Path) -> Experiment:
    """Read and validate an experiment file."""
    try:
        return Experiment.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise ConfigurationError(f"Invalid experiment {path}: {exc}") from exc


def apply_overrides(settings: Settings, overrides: Mapping[str, Any]) -> Settings:
    """Derive a variant's configuration. Validation is the same as for the files in config/."""
    return Settings.model_validate(_merged(settings.model_dump(), overrides))


def _merged(base: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in changes.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _merged(result[key], value)
        else:
            result[key] = value
    return result


def index_key(settings: Settings) -> str:
    """Identify what shapes an index: variants with the same key can share one."""
    shape = {
        "embedding": settings.embedding.model,
        "profile": settings.embedding_profile.model_dump(),
        "chunking": settings.chunking.model_dump(),
    }
    return hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()[:10]


@dataclass(frozen=True)
class Workspace:
    """A separate library for one way of indexing, holding the dataset's books."""

    container: Container
    settings: Settings
    books: Mapping[str, Book]
    chunks: Mapping[str, Sequence[Chunk]]

    def filters(self, question: BenchmarkQuestion) -> RetrievalFilters:
        """Search as a reader would: the question's book, and its chapter if it names one."""
        book = self.books[question.book]
        chapters: tuple[int, ...] = ()
        if question.category == "chapter_specific":
            numbers = {title: number for number, title in self.container.books.chapters(book.book_id)}
            chapters = (numbers[question.chapter],)
        return RetrievalFilters(book_ids=(book.book_id,), chapter_numbers=chapters)


class BenchmarkRunner:
    def __init__(
        self,
        settings: Settings,
        environment: EnvironmentSettings,
        say: Callable[[str], None] = print,
    ) -> None:
        self._settings = settings
        self._environment = environment
        self._root = environment.benchmarks_dir
        self._dataset_directory = self._root / "datasets"
        self._dataset = load_dataset(self._dataset_directory)
        self._say = say

    def run(self, experiment: Experiment, limit: int | None = None, commit: str | None = None) -> Path:
        """Run an experiment and write its results.

        Args:
            experiment: what to run.
            limit: for a quick pass, how many questions to take per book and category, or
                chapters per book. A full run leaves it out.
            commit: the code's commit, recorded with the results: the container holds no .git.

        Returns:
            The directory holding the results.

        Raises:
            ConfigurationError: a book's file is missing or isn't the expected one.
        """
        self._check_books()
        self._check_variants(experiment)
        environment = self._describe_environment(experiment, commit)  # first: a run can take hours
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        directory = self._root / "results" / f"{experiment.name}_{stamp}"
        directory.mkdir(parents=True)
        rows = _Rows(directory / "rows.jsonl")

        metrics: Sequence[str] = ()
        match experiment.kind:
            case "retrieval":
                self._run_retrieval(experiment, limit, rows)
                metrics = _RETRIEVAL_METRICS
            case "generation":
                self._run_generation(experiment, limit, rows)
                metrics = _GENERATION_METRICS
            case "summarization":
                self._run_summarization(experiment, limit, rows)
                metrics = _SUMMARY_METRICS
            case "performance":
                self._run_performance(experiment, rows)
                metrics = _PERFORMANCE_METRICS
        self._write(directory, experiment, environment, rows.all, metrics, limit)
        return directory

    def _check_variants(self, experiment: Experiment) -> None:
        """Refuse an ensemble variant that breaks a rule, before any model is asked (contracts/benchmark.md).

        A cloud model has no profile in llm_profiles, so the first rule refuses it, with no request
        to any provider: benchmarks run local models only (Principle I).
        """
        for variant in experiment.variants:
            ensemble = variant.ensemble
            if ensemble is None:
                continue
            prefix = f"Variant {variant.name}:"
            if experiment.kind not in ("generation", "summarization"):
                raise ConfigurationError(
                    f"{prefix} an ensemble answers or summarizes, so a {experiment.kind} experiment can't hold one."
                )
            profiles = apply_overrides(self._settings, variant.overrides).llm_profiles
            unknown = next((name for name in (*ensemble.members, ensemble.synthesizer) if name not in profiles), None)
            if unknown is not None:
                raise ConfigurationError(
                    f"{prefix} {unknown} has no profile in llm_profiles. Benchmarks run local models only."
                )
            if len(ensemble.members) < 2:
                raise ConfigurationError(f"{prefix} a panel needs two or more models.")
            repeated = next((name for name in ensemble.members if ensemble.members.count(name) > 1), None)
            if repeated is not None:
                raise ConfigurationError(f"{prefix} {repeated} is in the panel twice.")
            if ensemble.synthesizer in ensemble.members:
                raise ConfigurationError(
                    f"{prefix} {ensemble.synthesizer} is in the panel, so it can't write the final answer."
                )

    def _model_settings(self, variant: VariantConfig, model: str) -> Settings:
        """An ensemble model's configuration: the variant's overrides, with its model."""
        return apply_overrides(self._settings, _merged(variant.overrides, {"llm": {"model": model}}))

    def _shared(self, experiment: Experiment) -> dict[str, dict[str, str]]:
        """For each ensemble variant, its members that run as a single variant of the experiment runs
        its model, with the same configuration, and that variant's name. Their replies and summaries
        are computed once, whichever comes first (FR-031)."""
        singles: dict[str, str] = {}
        for variant in experiment.variants:
            if variant.ensemble is None:
                singles.setdefault(_settings_key(apply_overrides(self._settings, variant.overrides)), variant.name)
        shared: dict[str, dict[str, str]] = {}
        for variant in experiment.variants:
            for model in variant.ensemble.members if variant.ensemble else ():
                if (single := singles.get(_settings_key(self._model_settings(variant, model)))) is not None:
                    shared.setdefault(variant.name, {})[model] = single
        return shared

    def _check_books(self) -> None:
        """Stop before any work when a book isn't the file the dataset names.

        The dataset's books are the owner's Markdown conversions, and its questions hold only for
        the files they were validated against (specs/005-markdown-only, FR-018).
        """
        for book in self._dataset.books:
            path = self._root / "books" / book.filename
            if not path.is_file():
                raise ConfigurationError(
                    f"{book.key}: {path} is missing. The benchmark's books are Markdown conversions that the owner "
                    "makes: see README, Benchmarks."
                )
            if (checksum := file_checksum(path)) != book.sha256:
                raise ConfigurationError(
                    f"{book.key}: {path} isn't the file the dataset names: its sha256 is {checksum}, not "
                    f"{book.sha256}. Its evidence quotes may not be found in it."
                )

    def validate(self) -> list[str]:
        """Check every question against the real text of its book, as the current code extracts it.

        Raises:
            ConfigurationError: a book's file is missing or isn't the one the dataset names.
        """
        self._check_books()
        pipeline = build_pipeline(self._settings)
        problems: list[str] = []
        for entry in self._dataset.books:
            self._say(f"checking {entry.title}")
            path = self._root / "books" / entry.filename
            title = Path(entry.filename).stem  # as the library titles it
            processed = pipeline.process(path, validate_upload(path, entry.filename, 2**30), "book", title)
            chapters = [chapter.title for chapter in processed.structure.chapters]
            problems.extend(validate_against_book(self._dataset, entry.key, processed.chunks, chapters))
        return problems

    def _questions(self, limit: int | None, answerable_only: bool = False) -> list[BenchmarkQuestion]:
        taken: dict[tuple[str, str], int] = defaultdict(int)
        selected = []
        for question in self._dataset.questions:
            if answerable_only and not question.answerable:
                continue
            key = (question.book, question.category)
            if limit is None or taken[key] < limit:
                taken[key] += 1
                selected.append(question)
        return selected

    def _open(self, settings: Settings) -> Workspace:
        """Open a variant's workspace, indexing the dataset's books the first time.

        Changes to the ingestion code aren't detected: after one, delete benchmarks/workspace.
        """
        key = index_key(settings)
        directory = self._root / "workspace" / key
        new = not directory.exists()
        environment = self._environment.model_copy(update={"data_dir": directory})
        container = assemble(settings, environment, collection_prefix=f"bench_{key}_v")
        if new:  # a workspace deleted by hand leaves collections that its first index would fill again
            container.resets.reset_everything(CONFIRM_RESET_EVERYTHING)
        container.library.recover()
        if container.indexes.needs_reindex():  # the embedding model pulled again, say
            self._say(f"  rebuilding {key}, whose index no longer matches the configuration")
            container.library.reindex_all()

        books: dict[str, Book] = {}
        chunks: dict[str, Sequence[Chunk]] = {}
        known = {book.checksum: book for book in container.books.list_books()}
        for entry in self._dataset.books:
            path = self._root / "books" / entry.filename
            book = known.get(file_checksum(path))
            if book is None or book.status is not BookStatus.INDEXED:  # adding retries a failed book
                self._say(f"  indexing {entry.title} for {key}")
                book = container.books.add_book(path, entry.filename)
            books[entry.key] = book
            chunks[entry.key] = container.books.chunks(book.book_id)
        return Workspace(container, settings, books, chunks)

    def _run_retrieval(self, experiment: Experiment, limit: int | None, rows: "_Rows") -> None:
        questions = self._questions(limit, answerable_only=True)
        for variant in experiment.variants:
            self._say(f"{variant.name}: {len(questions)} questions")
            workspace = self._open(apply_overrides(self._settings, variant.overrides))
            for question in questions:
                evidence = relevant_chunks(question, workspace.chunks[question.book])
                result = workspace.container.retrieval.search(
                    question.question, workspace.filters(question), workspace.settings.retrieval
                )
                ranking = [passage.chunk.chunk_id for passage in result.candidates]
                context = [passage.chunk.chunk_id for passage in result.passages]
                rows.append(
                    {
                        "variant": variant.name,
                        "question": question.id,
                        "book": question.book,
                        "category": question.category,
                        **_relevant_places(evidence, workspace.chunks[question.book]),
                        "recall_at_5": recall_at_k(ranking, evidence, 5),
                        "recall_at_10": recall_at_k(ranking, evidence, 10),
                        "mrr": reciprocal_rank(ranking, evidence),
                        "ndcg_at_10": ndcg_at_k(ranking, evidence, 10),
                        "context_precision": context_precision(context, evidence),
                        "context_recall": context_recall(context, evidence),
                        "retrieval_seconds": result.retrieval_seconds,
                        "rerank_seconds": result.rerank_seconds,
                        # What the scores read, so that a row shows what ranked above its evidence.
                        "ranking": ranking,
                        "context": context,
                    }
                )

    def _run_generation(self, experiment: Experiment, limit: int | None, rows: "_Rows") -> None:
        """Compare LLMs on identical contexts: retrieval runs once, before any of them answers.

        A model's reply to a question is computed once in a run, by the first variant that needs it:
        its own, or an ensemble it is a member of (contracts/benchmark.md).
        """
        judge_config = _require_judge(experiment)
        workspace = self._open(self._settings)
        judge = RagasJudge(
            self._judge_llm(judge_config, workspace.container.runtime),
            _judge_parameters(judge_config),
            judge_config,
            self._environment.ollama_base_url,
            self._settings.ollama.request_timeout_seconds,
        )
        try:
            # Before any model answers: a run that can't judge stops here (.specify/bugs/judge-build-failure).
            judge.prepare()
            questions = self._questions(limit)
            self._say(f"retrieving contexts for {len(questions)} questions")
            contexts = {
                question.id: [
                    passage.chunk
                    for passage in workspace.container.retrieval.search(
                        question.question, workspace.filters(question), workspace.settings.retrieval
                    ).passages
                ]
                for question in questions
            }
            computed: dict[str, dict[str, _Answered | _Failed]] = {}
            shared = self._shared(experiment)
            for variant in experiment.variants:
                if variant.ensemble is not None:
                    self._run_ensemble_generation(
                        variant, questions, contexts, workspace, judge, computed, shared, rows
                    )
                    continue
                settings = apply_overrides(self._settings, variant.overrides)
                answers = self._replies(
                    variant.name, settings, questions, contexts, workspace.container.runtime, computed
                )
                for position, question in enumerate(questions, start=1):
                    self._say(f"{variant.name}: judging {position} of {len(questions)}")
                    chunks = contexts[question.id]
                    answered = answers[question.id]
                    row = {
                        "variant": variant.name,
                        "question": question.id,
                        "book": question.book,
                        "category": question.category,
                        "model": settings.llm.model,
                        "failed": isinstance(answered, _Failed),
                        # Every row has its tokens: an answer's with its reply check's, which its provider
                        # bills, and a failed reply's, those it spent before it failed, null when it gave
                        # none, as an ensemble's member counts them (FR-031, contracts/benchmark.md).
                        "prompt_tokens": answered.prompt_tokens,
                        "completion_tokens": answered.completion_tokens,
                    }
                    if isinstance(answered, _Answered):
                        stats = answered.generation.stats
                        row |= self._judge_answer(question, answered.reply, chunks, judge, workspace)
                        row["answer"] = answered.reply.text
                        row["tokens_per_second"] = stats.tokens_per_second
                        row["total_seconds"] = stats.total_seconds
                    rows.append(row)
        finally:
            judge.close()  # its event loop and the embeddings' client (.specify/bugs/relevance-event-loop)

    def _replies(
        self,
        name: str,
        settings: Settings,
        questions: Sequence[BenchmarkQuestion],
        contexts: Mapping[str, Sequence[Chunk]],
        runtime: OllamaRuntime,
        computed: dict[str, dict[str, "_Answered | _Failed"]],
    ) -> dict[str, "_Answered | _Failed"]:
        """A model's reply to every question, as the application reads it, computed once in a run
        for every variant that runs the model with this configuration. A failed reply keeps the
        tokens it spent, when it came back without text."""
        key = _settings_key(settings)
        if key in computed:
            return computed[key]
        llm = create_llm_provider(settings, runtime)
        parameters = _answer_parameters(settings)
        answers: dict[str, _Answered | _Failed] = {}
        for position, question in enumerate(questions, start=1):
            self._say(f"{name}: answering {position} of {len(questions)}")
            chunks = contexts[question.id]
            messages = question_answering_messages(question.question, chunks, None)
            try:
                generation = llm.generate(messages, parameters)
                reply, check = abstention_checked(llm, question.question, read_reply(generation, chunks), parameters)
                answers[question.id] = _Answered(generation, reply, check)
            except BookRagError as exc:
                self._say(f"  {question.id}: {exc}")
                answers[question.id] = _Failed.of(exc)
        computed[key] = answers
        return answers

    def _run_ensemble_generation(
        self,
        variant: VariantConfig,
        questions: Sequence[BenchmarkQuestion],
        contexts: Mapping[str, Sequence[Chunk]],
        workspace: Workspace,
        judge: RagasJudge,
        computed: dict[str, dict[str, "_Answered | _Failed"]],
        shared: Mapping[str, Mapping[str, str]],
        rows: "_Rows",
    ) -> None:
        """An ensemble variant, phase by phase: each member answers every question, then the
        synthesizer writes every final answer, then the judge scores them (contracts/benchmark.md).
        A question that no member answered, or whose synthesizer failed, is a failed row: no local
        model answers alone in a benchmark."""
        assert variant.ensemble is not None
        ensemble = variant.ensemble
        runtime = workspace.container.runtime
        members = [
            self._replies(
                f"{variant.name}: {model}", self._model_settings(variant, model), questions, contexts, runtime, computed
            )
            for model in ensemble.members
        ]
        settings = self._model_settings(variant, ensemble.synthesizer)
        synthesizer: LLMProvider | None = None
        finals: dict[str, _Final] = {}
        for position, question in enumerate(questions, start=1):
            replies = [answers[question.id] for answers in members]
            answering = [index for index, answered in enumerate(replies) if isinstance(answered, _Answered)]
            if not answering:
                finals[question.id] = _Final("every member failed")
            elif all(answered.reply.insufficient_evidence for answered in replies if isinstance(answered, _Answered)):
                text = all_abstained(question.question, None)
                finals[question.id] = _Final("all abstained", reply=Reply(text, (), (), True))
            else:
                self._say(f"{variant.name}: synthesizing {position} of {len(questions)}")
                synthesizer = synthesizer or create_llm_provider(settings, runtime)
                order = list(answering)
                Random(f"{_SEED}:{question.id}").shuffle(order)
                finals[question.id] = self._synthesis(
                    synthesizer, settings, question, contexts[question.id], replies, order
                )

        for position, question in enumerate(questions, start=1):
            self._say(f"{variant.name}: judging {position} of {len(questions)}")
            final = finals[question.id]
            row: dict[str, Any] = {
                "variant": variant.name,
                "question": question.id,
                "book": question.book,
                "category": question.category,
                "model": ensemble.synthesizer,
                "failed": final.reply is None,
            }
            if final.reply is not None:
                row |= self._judge_answer(question, final.reply, contexts[question.id], judge, workspace)
                row["answer"] = final.reply.text
            synthesis = final.generation.stats if final.generation is not None else None
            if synthesis is not None:
                row["tokens_per_second"] = synthesis.tokens_per_second
                row["total_seconds"] = synthesis.total_seconds
            # The synthesis's tokens: a reply's with its check's, or those a failed one spent (FR-031).
            seconds: float | None = None
            spent = final.spent
            if final.generation is not None:
                read, generated, seconds = _spent(final.generation, final.check)
                spent = (read, generated)
            letters = {index: answer_letter(position) for position, index in enumerate(final.order)}
            ran = shared.get(variant.name, {})
            panel = [
                _member_reply_row(model, members[index][question.id], letters.get(index), ran.get(model))
                for index, model in enumerate(ensemble.members)
            ]
            row |= {
                "outcome": final.outcome,
                "order": [ensemble.members[index] for index in final.order],
                "members": panel,
                "synthesis_prompt_tokens": spent[0] if spent else None,
                "synthesis_completion_tokens": spent[1] if spent else None,
                "synthesis_seconds": seconds,
                "prompt_tokens": _total(panel, "prompt_tokens") + (spent[0] if spent else 0),
                "completion_tokens": _total(panel, "completion_tokens") + (spent[1] if spent else 0),
            }
            rows.append(row)

    def _synthesis(
        self,
        synthesizer: LLMProvider,
        settings: Settings,
        question: BenchmarkQuestion,
        chunks: Sequence[Chunk],
        replies: Sequence["_Answered | _Failed"],
        order: Sequence[int],
    ) -> "_Final":
        """A final answer, from the members' replies in the drawn order, as the application writes
        one, through generate rather than a stream."""
        parameters = _answer_parameters(settings)
        budget = int(synthesizer.context_size() * (1 - settings.generation.context.safety_margin))
        answers = [_panel_answer(replies[index]) for index in order]
        try:
            _, generation, reply, check = synthesize(
                synthesizer, question.question, chunks, answers, None, parameters, budget - parameters.max_tokens
            )
        except BookRagError as exc:
            self._say(f"  {question.id}: {exc}")
            # A prompt that didn't fit was never sent, so no member stands for a letter, as in the app.
            if isinstance(exc, PromptTooLongError):
                return _Final("synthesizer failed")
            # One that was keeps the tokens its reply spent when it came back without text (FR-031).
            return _Final("synthesizer failed", tuple(order), spent=_Failed.of(exc).spent)
        return _Final("synthesized", tuple(order), reply, generation, check)

    def _judge_llm(self, judge: JudgeConfig, runtime: OllamaRuntime) -> LLMProvider:
        """The judge at the widest window: it has to read an answer and its sources, and still reply."""
        window = self._settings.generation.context.max_size
        overrides: dict[str, Any] = {"llm": {"model": judge.model, "context_size": window}}
        if judge.reasoning is not None:
            overrides["llm_profiles"] = {judge.model: {"reasoning": judge.reasoning}}
        return create_llm_provider(apply_overrides(self._settings, overrides), runtime)

    def _judge_answer(
        self, question: BenchmarkQuestion, reply: Any, chunks: Sequence[Chunk], judge: RagasJudge, workspace: Workspace
    ) -> dict[str, Any]:
        scores: dict[str, Any] = {
            "abstained": reply.insufficient_evidence,
            "abstention_quality": float(abstention_is_correct(question.answerable, reply.insufficient_evidence)),
            "language_consistency": float(language_matches(reply.text, question.language)),
            "invented_citations": len(reply.invented_citations),
        }
        if not question.answerable:
            return scores
        evidence = relevant_chunks(question, workspace.chunks[question.book])
        # Abstaining is right when retrieval missed the evidence: this tells the two failures apart.
        scores["evidence_in_context"] = context_recall([chunk.chunk_id for chunk in chunks], evidence)
        if reply.insufficient_evidence:
            return scores
        cited = [citation.chunk_id for citation in reply.citations]
        scores["citation_accuracy"] = citation_accuracy(cited, evidence)
        scores |= asdict(
            judge.score(question.question, reply.text, [chunk.text for chunk in chunks], question.expected_answer)
        )
        return scores

    def _key_points(self, limit: int | None) -> list[ChapterKeyPoints]:
        taken: dict[str, int] = defaultdict(int)
        selected = []
        for points in self._dataset.key_points:
            if limit is None or taken[points.book] < limit:
                taken[points.book] += 1
                selected.append(points)
        return selected

    def _run_summarization(self, experiment: Experiment, limit: int | None, rows: "_Rows") -> None:
        """Compare LLMs on whole chapters. A model's summary of a chapter is computed once in a run, by
        the first variant that needs it: its own, or an ensemble it is a member of."""
        judge_config = _require_judge(experiment)
        computed: dict[str, dict[tuple[str, str], ChapterSummary | _Failed]] = {}
        shared = self._shared(experiment)
        for variant in experiment.variants:
            settings = apply_overrides(self._settings, variant.overrides)
            workspace = self._open(settings)
            judge = SummaryJudge(
                self._judge_llm(judge_config, workspace.container.runtime), _judge_parameters(judge_config)
            )
            if variant.ensemble is not None:
                self._run_ensemble_summarization(variant, limit, workspace, judge, computed, shared, rows)
                continue
            chapters = self._chapters(limit, workspace)
            # Written as an ensemble's member writes its own, so that a failed one counts alike (FR-031).
            summaries = self._summaries(variant.name, settings, chapters, workspace, computed)
            for points, number in chapters:
                summary = summaries[(points.book, points.chapter)]
                if isinstance(summary, _Failed):
                    # The tokens its finished steps spent before it failed, which were billed.
                    failed = {"failed": True, "prompt_tokens": summary.prompt_tokens}
                    failed["completion_tokens"] = summary.completion_tokens
                    rows.append({"variant": variant.name, "book": points.book, "chapter": points.chapter, **failed})
                    continue
                sources = [chunk.text for chunk in workspace.chunks[points.book] if chunk.chapter_number == number]
                scores = judge.score(summary, points.key_points, sources)
                rows.append(
                    {
                        "variant": variant.name,
                        "book": points.book,
                        "chapter": points.chapter,
                        "failed": False,
                        "model": settings.llm.model,
                        "strategy": summary.strategy,
                        "steps": summary.steps,
                        "incomplete_steps": summary.incomplete_steps,
                        "chunks_covered_share": summary.chunks_covered / summary.chunks_total,
                        "total_seconds": summary.total_seconds,
                        **asdict(scores),
                        "summary": summary.text,
                        "prompt_tokens": summary.prompt_tokens,
                        "completion_tokens": summary.completion_tokens,
                    }
                )

    def _chapters(self, limit: int | None, workspace: Workspace) -> list[tuple[ChapterKeyPoints, int]]:
        """The chapters to summarize, each with its number in the workspace's library."""
        chapters = []
        for points in self._key_points(limit):
            book = workspace.books[points.book]
            numbers = {title: number for number, title in workspace.container.books.chapters(book.book_id)}
            chapters.append((points, numbers[points.chapter]))
        return chapters

    def _summaries(
        self,
        name: str,
        settings: Settings,
        chapters: Sequence[tuple[ChapterKeyPoints, int]],
        workspace: Workspace,
        computed: dict[str, dict[tuple[str, str], "ChapterSummary | _Failed"]],
    ) -> dict[tuple[str, str], "ChapterSummary | _Failed"]:
        """A model's summary of every chapter, each written as one model's whole summary, computed
        once in a run for every variant that runs the model with this configuration: its own, or an
        ensemble it is a member of. A failed one keeps the tokens its finished steps spent."""
        summaries = computed.setdefault(_settings_key(settings), {})
        summarizer = workspace.container.summaries
        llm: LLMProvider | None = None
        for points, number in chapters:
            if (points.book, points.chapter) in summaries:
                continue
            self._say(f"{name}: summarizing {points.chapter[:50]}")
            llm = llm or create_llm_provider(settings, workspace.container.runtime)
            book, chunks = summarizer.chapter(workspace.books[points.book].book_id, number)
            run = SummaryRun(llm, book.language, None, chunks[0].chapter_title)
            started = perf_counter()
            try:
                written = summarizer.write(run, book, chunks, "standard", lambda message: None)
            except BookRagError as exc:
                self._say(f"  {exc}")
                summaries[(points.book, points.chapter)] = _Failed(run.prompt_tokens, run.completion_tokens)
                continue
            summaries[(points.book, points.chapter)] = replace(written, total_seconds=perf_counter() - started)
        return summaries

    def _run_ensemble_summarization(
        self,
        variant: VariantConfig,
        limit: int | None,
        workspace: Workspace,
        judge: SummaryJudge,
        computed: dict[str, dict[tuple[str, str], "ChapterSummary | _Failed"]],
        shared: Mapping[str, Mapping[str, str]],
        rows: "_Rows",
    ) -> None:
        """An ensemble variant, phase by phase: each member summarizes every chapter, then the
        synthesizer writes every final summary, then the judge scores them (contracts/benchmark.md)."""
        assert variant.ensemble is not None
        ensemble = variant.ensemble
        chapters = self._chapters(limit, workspace)
        members = [
            self._summaries(
                f"{variant.name}: {model}", self._model_settings(variant, model), chapters, workspace, computed
            )
            for model in ensemble.members
        ]
        settings = self._model_settings(variant, ensemble.synthesizer)
        ensembles = EnsembleSummarizer(settings, workspace.container.summaries, PanelChoices.off())
        synthesizer: LLMProvider | None = None
        finals: dict[tuple[str, str], _FinalSummary] = {}
        for points, number in chapters:
            key = (points.book, points.chapter)
            written = [summaries[key] for summaries in members]
            answering = [index for index, summary in enumerate(written) if isinstance(summary, ChapterSummary)]
            if not answering:
                finals[key] = _FinalSummary("every member failed")
                continue
            self._say(f"{variant.name}: synthesizing {points.chapter[:50]}")
            synthesizer = synthesizer or create_llm_provider(settings, workspace.container.runtime)
            order = list(answering)
            Random(f"{_SEED}:{points.book}:{points.chapter}").shuffle(order)
            book, chunks = workspace.container.summaries.chapter(workspace.books[points.book].book_id, number)
            drafts = [summary for index in order if isinstance(summary := written[index], ChapterSummary)]
            started = perf_counter()
            run: SummaryRun | None = None
            read_chapter = False
            try:
                messages, read_chapter = ensembles.synthesis_prompt(synthesizer, book, chunks, "standard", None, drafts)
                run = SummaryRun(synthesizer, book.language, None, chunks[0].chapter_title)
                final = ensembles.write_synthesis(
                    run, book, chunks, "standard", messages, read_chapter, drafts, lambda message: None
                )
            except BookRagError as exc:
                self._say(f"  {exc}")
                # A prompt that didn't fit was never sent: no letters, no tokens, as in the app. One that
                # was keeps the tokens its finished steps spent (FR-031).
                if run is None:
                    finals[key] = _FinalSummary("synthesizer failed")
                else:
                    spent = (run.prompt_tokens, run.completion_tokens)
                    finals[key] = _FinalSummary(
                        "synthesizer failed", tuple(order), read_chapter=read_chapter, spent=spent
                    )
                continue
            final = replace(final, total_seconds=perf_counter() - started)
            finals[key] = _FinalSummary("synthesized", tuple(order), final, read_chapter)

        for points, number in chapters:
            key = (points.book, points.chapter)
            final = finals[key]
            letters = {index: answer_letter(position) for position, index in enumerate(final.order)}
            ran = shared.get(variant.name, {})
            panel = [
                _member_summary_row(model, members[index][key], letters.get(index), ran.get(model))
                for index, model in enumerate(ensemble.members)
            ]
            ensemble_fields = {
                "outcome": final.outcome,
                "order": [ensemble.members[index] for index in final.order],
                "read_chapter": final.read_chapter,
                "members": panel,
            }
            summary = final.summary
            if summary is None:
                spent = final.spent
                rows.append(
                    {
                        "variant": variant.name,
                        "book": points.book,
                        "chapter": points.chapter,
                        "failed": True,
                        "model": ensemble.synthesizer,
                        **ensemble_fields,
                        # What the members and a failed synthesis spent, as a failed generation row keeps it.
                        "synthesis_prompt_tokens": spent[0] if spent else None,
                        "synthesis_completion_tokens": spent[1] if spent else None,
                        "synthesis_seconds": None,
                        "prompt_tokens": _total(panel, "prompt_tokens") + (spent[0] if spent else 0),
                        "completion_tokens": _total(panel, "completion_tokens") + (spent[1] if spent else 0),
                    }
                )
                continue
            self._say(f"{variant.name}: judging {points.chapter[:50]}")
            sources = [chunk.text for chunk in workspace.chunks[points.book] if chunk.chapter_number == number]
            scores = judge.score(summary, points.key_points, sources)
            rows.append(
                {
                    "variant": variant.name,
                    "book": points.book,
                    "chapter": points.chapter,
                    "failed": False,
                    "model": ensemble.synthesizer,
                    "strategy": summary.strategy,
                    "steps": summary.steps,
                    "incomplete_steps": summary.incomplete_steps,
                    "chunks_covered_share": summary.chunks_covered / summary.chunks_total,
                    "total_seconds": summary.total_seconds,
                    **asdict(scores),
                    "summary": summary.text,
                    **ensemble_fields,
                    # The synthesizer's own, apart from the members', as a generation row has them (FR-031).
                    "synthesis_prompt_tokens": summary.prompt_tokens,
                    "synthesis_completion_tokens": summary.completion_tokens,
                    "synthesis_seconds": summary.total_seconds,
                    "prompt_tokens": _total(panel, "prompt_tokens") + summary.prompt_tokens,
                    "completion_tokens": _total(panel, "completion_tokens") + summary.completion_tokens,
                }
            )

    def _run_performance(self, experiment: Experiment, rows: "_Rows") -> None:
        workspace = self._open(self._settings)
        book = experiment.prompt_book or self._dataset.books[0].key
        passages = list(workspace.chunks[book])[:_PERFORMANCE_CONTEXT_CHUNKS]
        prompt = question_answering_messages("What is the main argument of this text?", passages, None)[-1].content
        runtime = workspace.container.runtime
        for variant in experiment.variants:
            settings = apply_overrides(self._settings, variant.overrides)
            self._say(f"{variant.name}: {settings.llm.model} at {settings.llm.context_size} tokens of context")
            llm = create_llm_provider(settings, runtime)
            result = measure(
                llm, runtime, prompt, experiment.runs, experiment.max_tokens, lambda step: self._say(f"  {step}")
            )
            info = runtime.model_info(settings.llm.model)
            rows.append(
                {
                    "variant": variant.name,
                    **asdict(result),
                    "digest": info.digest,
                    "quantization": info.quantization,
                    "parameters": info.parameter_size,
                }
            )

    def _write(
        self,
        directory: Path,
        experiment: Experiment,
        environment: dict[str, Any],
        rows: list[dict[str, Any]],
        metrics: Sequence[str],
        limit: int | None,
    ) -> None:
        summary = summarize(rows, metrics)
        report: dict[str, Any] = {
            "experiment": experiment.model_dump(mode="json"),
            "complete": limit is None,
            "sample_limit": limit,
            "environment": environment,
            "summary": summary,
            "by_category": summarize(rows, metrics, "category") if rows and "category" in rows[0] else [],
            "by_book": summarize(rows, metrics, "book") if rows and "book" in rows[0] else [],
            "rows": rows,
        }
        if any(variant.ensemble is not None for variant in experiment.variants):
            # Each ensemble's members that shared their replies or summaries with their own variant (FR-031).
            report["shared"] = self._shared(experiment)
        (directory / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
        _write_csv(directory / "summary.csv", summary or rows)
        _write_csv(directory / "rows.csv", rows)

    def _describe_environment(self, experiment: Experiment, commit: str | None = None) -> dict[str, Any]:
        """Say exactly what was measured: results mean nothing without it."""
        timeout = self._settings.ollama.request_timeout_seconds
        runtime = OllamaRuntime(self._environment.ollama_base_url, timeout)
        models = {self._settings.llm.model, self._settings.embedding.model}
        for variant in experiment.variants:
            settings = apply_overrides(self._settings, variant.overrides)
            models |= {settings.llm.model, settings.embedding.model}
            if variant.ensemble is not None:
                models |= {*variant.ensemble.members, variant.ensemble.synthesizer}
        if experiment.judge is not None:
            models |= {experiment.judge.model, experiment.judge.embedding_model}
        gpu = query_gpu()
        environment = {
            "date": utc_now(),
            "dataset_sha256": dataset_checksum(self._dataset_directory),
            "configuration_sha256": hashlib.sha256(self._settings.model_dump_json().encode()).hexdigest(),
            "configuration": self._settings.model_dump(),
            "ollama_version": runtime.version(),
            "models": {model: asdict(runtime.model_info(model)) for model in sorted(models)},
            "hardware": {
                "cpu": _cpu_model(),
                "gpu": gpu.name if gpu else None,
                "gpu_memory_mb": gpu.memory_total_mb if gpu else None,
                "gpu_driver": _gpu_driver(),
            },
            "python": platform.python_version(),
            "packages": {name: _package_version(name) for name in _TRACKED_PACKAGES},
            "installed": _installed_packages(),
            "commit": commit,
            "book_sha256": {
                entry.key: file_checksum(path) if (path := self._root / "books" / entry.filename).is_file() else None
                for entry in self._dataset.books
            },
        }
        if any(variant.ensemble is not None for variant in experiment.variants):
            # How each answer's and summary's letters were drawn, so that the run can be repeated.
            environment["ensemble_order"] = {
                "seed": _SEED,
                "answers": "Random(f'{seed}:{question.id}')",
                "summaries": "Random(f'{seed}:{book}:{chapter}')",
            }
        return environment


def _relevant_places(evidence: Sequence[set[str]], chunks: Sequence[Chunk]) -> dict[str, str]:
    """Say where a question's evidence is under this chunking: the dataset only holds the quotes."""
    relevant = set().union(*evidence) if evidence else set()
    found = [chunk for chunk in chunks if chunk.chunk_id in relevant]
    return {
        "relevant_chapters": "; ".join(dict.fromkeys(chunk.chapter_title for chunk in found)),
        "relevant_chunks": "; ".join(chunk.chunk_id for chunk in found),
    }


class _Rows:
    """Results as they come, kept on disk at once: a run can take hours, and fail near its end."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.all: list[dict[str, Any]] = []

    def append(self, row: dict[str, Any]) -> None:
        self.all.append(row)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


@dataclass(frozen=True)
class _Answered:
    """A model's reply to a question, as the application reads it, and its reply check's generation,
    None when none was made. What it cost counts both, as its provider bills both (FR-031)."""

    generation: Generation
    reply: Reply
    check: Generation | None = None

    @property
    def prompt_tokens(self) -> int:
        return _spent(self.generation, self.check)[0]

    @property
    def completion_tokens(self) -> int:
        return _spent(self.generation, self.check)[1]

    @property
    def seconds(self) -> float:
        return _spent(self.generation, self.check)[2]


@dataclass(frozen=True)
class _Final:
    """An ensemble's final answer to a question: its outcome, the members' order in the synthesis,
    and the reply, None for a failed row."""

    outcome: str
    order: tuple[int, ...] = ()
    reply: Reply | None = None
    generation: Generation | None = None
    check: Generation | None = None
    # A failed synthesis's tokens, those its reply spent when it came back without text; None otherwise.
    spent: tuple[int, int] | None = None


@dataclass(frozen=True)
class _Failed:
    """A model's failed reply or summary, and the tokens it spent before it failed, which its
    provider bills (FR-031): a reply's own when it came back without text, a summary's finished
    steps'. None when it spent none that were counted, such as a reply that broke off."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    @classmethod
    def of(cls, error: BookRagError) -> "_Failed":
        """A reply's failure: its tokens, when it came back without text."""
        stats = error.stats if isinstance(error, GenerationError) else None
        return cls(stats.prompt_tokens, stats.completion_tokens) if stats is not None else cls()

    @property
    def spent(self) -> tuple[int, int] | None:
        if self.prompt_tokens is None:
            return None
        return self.prompt_tokens, self.completion_tokens or 0


@dataclass(frozen=True)
class _FinalSummary:
    """An ensemble's final summary of a chapter, None for a failed row."""

    outcome: str
    order: tuple[int, ...] = ()
    summary: ChapterSummary | None = None
    read_chapter: bool = False
    # A failed synthesis's tokens, those its finished steps spent; None when it wasn't sent.
    spent: tuple[int, int] | None = None


def _settings_key(settings: Settings) -> str:
    """Identify a model's configuration: the same key, the same replies and summaries."""
    return hashlib.sha256(settings.model_dump_json().encode()).hexdigest()


def _answer_parameters(settings: Settings) -> GenerationParameters:
    """A question's parameters, as the application's, with the run's seed."""
    task = settings.generation.question_answering
    return GenerationParameters(
        temperature=settings.llm.temperature if task.temperature is None else task.temperature,
        max_tokens=task.max_tokens or settings.llm.max_tokens,
        seed=_SEED,
    )


def _panel_answer(answered: _Answered | _Failed) -> PanelAnswer:
    """A member's reply as a synthesis gets it."""
    assert isinstance(answered, _Answered)
    cut_off = answered.generation.stats.finish_reason == FINISHED_BY_LENGTH
    return PanelAnswer(answered.reply.text, answered.reply.insufficient_evidence, cut_off)


def _member_reply_row(
    model: str, answered: _Answered | _Failed, letter: str | None, shared: str | None
) -> dict[str, Any]:
    """A member's part in an ensemble's generation row. A failed member's has the tokens its reply
    spent, when it came back without text (FR-031)."""
    if isinstance(answered, _Failed):
        tokens = {"prompt_tokens": answered.prompt_tokens, "completion_tokens": answered.completion_tokens}
        empty = dict.fromkeys(("answer", "abstained", "invented_citations"))
        return {
            "letter": None,
            "model": model,
            "outcome": "failed",
            **empty,
            **tokens,
            "seconds": None,
            "shared": shared,
        }
    reply = answered.reply
    return {
        "letter": letter,
        "model": model,
        "outcome": "abstained" if reply.insufficient_evidence else "answered",
        "answer": reply.text,
        "abstained": reply.insufficient_evidence,
        "invented_citations": len(reply.invented_citations),
        "prompt_tokens": answered.prompt_tokens,
        "completion_tokens": answered.completion_tokens,
        "seconds": answered.seconds,
        "shared": shared,
    }


def _member_summary_row(
    model: str, summary: ChapterSummary | _Failed, letter: str | None, shared: str | None
) -> dict[str, Any]:
    """A member's part in an ensemble's summarization row: its summary as its model wrote it, or,
    for a failed one, the tokens its finished steps spent (FR-031)."""
    if isinstance(summary, _Failed):
        tokens = {"prompt_tokens": summary.prompt_tokens, "completion_tokens": summary.completion_tokens}
        empty = dict.fromkeys(("summary", "steps", "statements_without_source"))
        return {
            "letter": None,
            "model": model,
            "outcome": "failed",
            **empty,
            **tokens,
            "seconds": None,
            "shared": shared,
        }
    return {
        "letter": letter,
        "model": model,
        "outcome": "answered",
        "summary": uncited(summary.text),
        "steps": summary.steps,
        "statements_without_source": summary.statements_without_source,
        "prompt_tokens": summary.prompt_tokens,
        "completion_tokens": summary.completion_tokens,
        "seconds": summary.total_seconds,
        "shared": shared,
    }


def _spent(generation: Generation, check: Generation | None) -> tuple[int, int, float]:
    """The tokens read and generated, and the seconds, of a reply and its reply check together."""
    stats = generation.stats
    if check is None:
        return stats.prompt_tokens, stats.completion_tokens, stats.total_seconds
    extra = check.stats
    return (
        stats.prompt_tokens + extra.prompt_tokens,
        stats.completion_tokens + extra.completion_tokens,
        stats.total_seconds + extra.total_seconds,
    )


def _total(panel: Sequence[Mapping[str, Any]], field: str) -> int:
    """A field added up over an ensemble's members, a failed member's counting nothing."""
    return sum(member[field] or 0 for member in panel)


def _judge_parameters(judge: JudgeConfig) -> GenerationParameters:
    return GenerationParameters(temperature=0.0, max_tokens=judge.max_tokens, seed=_SEED)


def _require_judge(experiment: Experiment) -> JudgeConfig:
    if experiment.judge is None:
        raise ConfigurationError(f"The experiment {experiment.name} needs a judge.")
    return experiment.judge


def summarize(
    rows: Iterable[Mapping[str, Any]], metrics: Sequence[str], group: str | None = None
) -> list[dict[str, Any]]:
    """Average each metric per variant, leaving out what a row doesn't have.

    Args:
        rows: the detailed results.
        metrics: the metrics to average.
        group: a field to split each variant by, such as the category.

    Returns:
        One row per variant, or per variant and group, with the number of samples of each metric.
    """
    groups: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(row["variant"], row[group]) if group else (row["variant"],)].append(row)

    result = []
    for key, members in groups.items():
        entry: dict[str, Any] = {"variant": key[0], "samples": len(members)}
        if group:
            entry[group] = key[1]
        for metric in metrics:
            values = [member[metric] for member in members if member.get(metric) is not None]
            entry[metric] = round(statistics.fmean(values), 4) if values else None
            entry[f"{metric}_samples"] = len(values)
        failed = sum(1 for member in members if member.get("failed"))
        if failed:
            entry["failed"] = failed
        result.append(entry)
    return result


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    columns: dict[str, None] = {}
    for row in rows:
        columns.update(dict.fromkeys(row))
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows({key: _cell(value) for key, value in row.items()} for row in rows)


def _cell(value: Any) -> Any:
    """A list in one cell, its items joined as relevant_chunks is: a retrieval row's ranking and context.
    A list of mappings, an ensemble's members, is written as JSON."""
    if isinstance(value, list) and any(isinstance(item, Mapping) for item in value):
        return json.dumps(value, ensure_ascii=False, default=str)
    return "; ".join(map(str, value)) if isinstance(value, list) else value


def _package_version(name: str) -> str | None:
    """None for a package left out with its extra, which an experiment may not need."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _installed_packages() -> dict[str, str]:
    """Every installed distribution's version, under its normalized name (PEP 503), sorted.

    A name found twice on the path keeps its first version, the one Python imports.
    """
    installed: dict[str, str] = {}
    for distribution in metadata.distributions():
        if name := distribution.metadata["Name"]:
            installed.setdefault(re.sub(r"[-_.]+", "-", name).lower(), distribution.version)
    return dict(sorted(installed.items()))


def _cpu_model() -> str | None:
    for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return None


def _gpu_driver() -> str | None:
    command = ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None

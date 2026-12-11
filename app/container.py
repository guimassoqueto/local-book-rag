"""Composition root: the one place that builds the application's object graph."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.config.loader import load_settings
from app.config.settings import EnvironmentSettings, Settings, read_ensemble_settings, read_vault_settings
from app.embeddings.factory import create_embedding_provider
from app.generation.anthropic_provider import AnthropicCloud
from app.generation.choices import ModelChoices
from app.generation.cloud import CloudProvider
from app.generation.ensemble import PanelChoices, create_panel_choices
from app.generation.ensemble_answers import EnsembleAnswering
from app.generation.ensemble_summaries import EnsembleSummarizer
from app.generation.factory import create_cloud_providers, create_llm_provider
from app.generation.gemini_provider import GeminiCloud
from app.generation.openai_provider import OpenAICloud
from app.generation.question_answering import QuestionAnsweringService
from app.generation.summarization import ChapterSummarizer
from app.ingestion.base import DocumentFormat
from app.ingestion.chunker import Chunker
from app.ingestion.markdown_loader import MarkdownLoader
from app.ingestion.normalizer import Normalizer
from app.ingestion.pipeline import IngestionPipeline
from app.retrieval.reranker import CrossEncoderReranker
from app.services.book_service import BookService
from app.services.health_service import HealthService
from app.services.index_service import COLLECTION_PREFIX, IndexService
from app.services.ingestion_service import IngestionService
from app.services.library_data import LibraryData
from app.services.library_service import LibraryService
from app.services.recovery_service import LibraryGuard
from app.services.reset_service import ResetService
from app.services.retrieval_service import RetrievalService
from app.services.summary_service import JournaledSummaries, SummaryService
from app.services.vault_service import VaultService
from app.storage.catalog import BookCatalog
from app.storage.chroma import ChromaServer
from app.storage.repositories import OriginalDocuments, ProcessedDocuments, SummaryDocuments
from app.storage.vault import VaultFolder
from app.utils.logging import configure_logging, get_logger, log_event
from app.utils.ollama_runtime import OllamaRuntime
from app.utils.tokenization import create_token_counter

logger = get_logger("container")

# Each cloud provider kind the app implements, under the name that keys its profile in
# cloud_profiles and prefixes its settings (ANTHROPIC_API_KEY and ANTHROPIC_MODELS, OPENAI_API_KEY
# and OPENAI_MODELS, GEMINI_API_KEY and GEMINI_MODELS). Its order is the order the tabs offer their
# models in. The only place that names a cloud provider's class (Principle I).
CLOUD_PROVIDERS: dict[str, type[CloudProvider]] = {
    "anthropic": AnthropicCloud,
    "openai": OpenAICloud,
    "gemini": GeminiCloud,
}


@dataclass(frozen=True)
class Container:
    settings: Settings
    environment: EnvironmentSettings
    runtime: OllamaRuntime
    health: HealthService
    indexes: IndexService
    books: BookService
    library: LibraryService
    resets: ResetService
    retrieval: RetrievalService
    questions: QuestionAnsweringService
    summaries: ChapterSummarizer
    models: ModelChoices
    # The ensemble's (specs/013-llm-ensemble). A container built by hand, as a test builds one, gets
    # those of a deployment whose flag is off.
    panels: PanelChoices = field(default_factory=PanelChoices.off)
    ensemble_answers: EnsembleAnswering | None = None
    ensemble_summaries: EnsembleSummarizer | None = None
    # summarize --save, under the library lock (.specify/bugs/summaries-journal). A container built by
    # hand, as a test builds one, has none unless it saves.
    saved_summaries: SummaryService | None = None
    # The owner's Obsidian vault, off unless OBSIDIAN_VAULT is set (specs/016-obsidian-vault).
    vault: VaultService = field(default_factory=VaultService.off)


def build_container(console_logs: bool = False) -> Container:
    """Validate the configuration and wire the application together.

    Args:
        console_logs: also log to stdout, for a long-running server.
    """
    environment = EnvironmentSettings()
    settings = load_settings(environment.config_dir)
    configure_logging(
        environment.log_level, settings.logging.inference_level, environment.logs_dir, console=console_logs
    )
    return assemble(settings, environment, environ=os.environ)


def assemble(
    settings: Settings,
    environment: EnvironmentSettings,
    collection_prefix: str = COLLECTION_PREFIX,
    environ: Mapping[str, str] | None = None,
) -> Container:
    """Wire the application together for given settings.

    Benchmarks build several of these, each over its own data directory and collection prefix,
    so that nothing they do can reach the real library. They pass no environment, so they hold no
    cloud provider: benchmarks run on local models only (Principle I).

    Args:
        settings: the configuration.
        environment: the services and directories.
        collection_prefix: what this library's ChromaDB collections start with.
        environ: where the cloud providers' settings, the ensemble's and the vault's are read; none
            offers no cloud model, no ensemble and no vault.

    Raises:
        ConfigurationError: cloud_profiles names a provider kind the app doesn't implement, or a
            provider's models are allowed without a profile, or the ensemble's settings break a
            rule (specs/013-llm-ensemble). Nothing contacts a provider. Or the vault is set but isn't
            a folder the app can write to, or TZ names no zone (specs/016-obsidian-vault): checked
            without writing anything into the vault.
    """
    vault_settings = read_vault_settings(environ or {})
    vault_folder = VaultFolder.open(vault_settings.directory) if vault_settings.directory is not None else None
    runtime = OllamaRuntime(environment.ollama_base_url, settings.ollama.request_timeout_seconds)
    chroma = ChromaServer(environment.chroma_host, environment.chroma_port)
    root = environment.data_dir
    catalog = BookCatalog(root / "metadata" / "catalog.db")
    processed = ProcessedDocuments(root / "processed")
    data = LibraryData(
        catalog=catalog,
        originals=OriginalDocuments(root / "original_books", root / "archive"),
        processed=processed,
        summaries=SummaryDocuments(root / "summaries"),
        server=chroma,
        collection_prefix=collection_prefix,
    )
    guard = LibraryGuard(root / "metadata" / "library.lock", data)
    indexes = IndexService(settings, catalog, chroma, runtime, collection_prefix)
    ingestion = IngestionService(
        settings=settings,
        pipeline=build_pipeline(settings),
        processed=processed,
        embedder=create_embedding_provider(settings, runtime),
        runtime=runtime,
    )
    retrieval = RetrievalService(settings, catalog, indexes, processed, CrossEncoderReranker(settings.reranker))
    llm = create_llm_provider(settings, runtime)
    models = ModelChoices(llm, create_cloud_providers(settings, environ or {}, CLOUD_PROVIDERS))
    for problem in models.cloud_setup.problems:
        log_event(
            logger, "cloud provider not offered", logging.WARNING, provider=problem.provider, missing=problem.missing
        )
    # After the warnings, which say why a provider's models aren't offered to the ensemble either.
    panels = create_panel_choices(models, read_ensemble_settings(environ or {}))
    summarizer = ChapterSummarizer(
        settings, models, catalog, processed, JournaledSummaries(catalog, data.summaries), retrieval
    )
    ensemble_summaries = EnsembleSummarizer(settings, summarizer, panels)
    questions = QuestionAnsweringService(settings, retrieval, models)
    ensemble_answers = EnsembleAnswering(settings, questions, panels)
    vault = VaultService.off()
    if vault_folder is not None:
        vault = VaultService(
            vault_folder,
            catalog,
            summarizer,
            ensemble_summaries,
            questions,
            ensemble_answers,
            timezone=vault_settings.timezone,
        )
    return Container(
        settings=settings,
        environment=environment,
        runtime=runtime,
        health=HealthService(settings, runtime, chroma, indexes, models=models, panels=panels, vault=vault),
        indexes=indexes,
        books=BookService(data, guard, ingestion, indexes, settings.uploads.max_size_mb * 2**20),
        library=LibraryService(data, guard, ingestion, indexes, summarizer),
        resets=ResetService(data, guard),
        retrieval=retrieval,
        questions=questions,
        summaries=summarizer,
        models=models,
        panels=panels,
        ensemble_answers=ensemble_answers,
        ensemble_summaries=ensemble_summaries,
        saved_summaries=SummaryService(guard, summarizer, ensemble_summaries),
        vault=vault,
    )


def build_pipeline(settings: Settings) -> IngestionPipeline:
    """Build the ingestion pipeline the configuration describes."""
    counter = create_token_counter(settings.embedding_profile.tokenizer)
    return IngestionPipeline(
        loaders={DocumentFormat.MARKDOWN: MarkdownLoader()},
        normalizer=Normalizer(),
        chunker=Chunker(settings.chunking, counter),
        supported_languages=settings.languages.supported,
    )

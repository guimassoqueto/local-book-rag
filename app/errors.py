"""Failures the application reports to the user, whichever interface started the work."""

from collections.abc import Sequence

from app.generation.base import Attempt, FailureReason, GenerationStats


class BookRagError(Exception):
    """Base class. The message is shown to the user as it is."""


class ConfigurationError(BookRagError):
    """A configuration file is missing, malformed or inconsistent."""


class ServiceUnavailableError(BookRagError):
    """Ollama or ChromaDB cannot be reached."""


class ModelNotFoundError(BookRagError):
    """A configured model is not on the Ollama server."""


class InvalidDocumentError(BookRagError):
    """An upload is not a readable Markdown file."""


class EmptyDocumentError(BookRagError):
    """A document was read successfully, but it holds no text."""


class UnsupportedLanguageError(BookRagError):
    """A document's language is not in the supported list."""


class DuplicateBookError(BookRagError):
    """The same file is already in the library."""

    def __init__(self, book_id: str, title: str) -> None:
        super().__init__(f"This file is already in the library as {book_id} ('{title}').")
        self.book_id = book_id


class BookNotFoundError(BookRagError):
    """No book in the catalog has the given ID."""


class EmbeddingDimensionError(BookRagError):
    """A model produced vectors of a size other than the configured or indexed one."""


class ReindexRequiredError(BookRagError):
    """The embedding or chunking configuration no longer matches the index."""


class IndexingError(BookRagError):
    """Vectors could not be stored, or the stored ones failed verification."""


class NothingToSearchError(BookRagError):
    """No indexed book matches what a search asked for."""


class GenerationError(BookRagError):
    """The model finished without a usable answer.

    Attributes:
        stats: the reply's, when it came back to its end without usable text, its whole limit spent
            on reasoning, say: its tokens were billed all the same (specs/013-llm-ensemble, FR-034).
            None otherwise.
    """

    def __init__(self, message: str, stats: GenerationStats | None = None) -> None:
        super().__init__(message)
        self.stats = stats


class PromptTooLongError(BookRagError):
    """A prompt doesn't fit its model's window, so it isn't sent: Ollama would cut it without a word.

    A synthesis whose answers or summaries don't fit fails this way, its attempt's reason `too
    long`, never worded as a request its provider rejected: nothing was sent (specs/013-llm-ensemble,
    research.md R4, FR-025).
    """


class ModelChoiceError(BookRagError):
    """A request named models that can't make a sequence, or a panel that breaks a rule. A refusal of
    the models named lists the models offered; one of the request's shape doesn't, since no model
    offered would mend it: the ensemble asked for while it is off, a panel or a synthesizer named
    without it, or a model or fallbacks named with it (specs/013-llm-ensemble, PanelChoices.choose())."""


class ModelFailedError(BookRagError):
    """A cloud model failed a request, so the next model of the sequence, if any, is asked.

    Its message reads "<model> (<provider label>) failed: it limited the rate.", and never holds the
    key.

    Attributes:
        model: the model that failed.
        provider: its provider's name.
        reason: why it failed.
        detail: the provider's words, such as a refusal's category or the API's error type.
    """

    def __init__(
        self, model: str, provider: str, reason: FailureReason, detail: str = "", label: str | None = None
    ) -> None:
        super().__init__(f"{model} ({label or provider}) failed: {reason.describe(detail)}.")
        self.model = model
        self.provider = provider
        self.reason = reason
        self.detail = detail


class AllModelsFailedError(BookRagError):
    """The last model of a sequence, the local one, failed after the others did.

    Attributes:
        attempts: every failure, in order, the local model's last.
    """

    def __init__(self, attempts: Sequence[Attempt], descriptions: Sequence[str]) -> None:
        super().__init__("No model could answer. " + " ".join(descriptions))
        self.attempts = tuple(attempts)


class ChapterNotFoundError(BookRagError):
    """A book has no chapter with the given number."""


class LibraryBusyError(BookRagError):
    """Another operation is changing the library."""


class ConfirmationRequiredError(BookRagError):
    """A destructive operation was not confirmed with what it asks for."""


class MissingOriginalError(BookRagError):
    """A book's original document is no longer on disk."""


class NothingToReindexError(BookRagError):
    """The library has no documents to rebuild from."""


class BenchmarkDatasetError(BookRagError):
    """The benchmark dataset is malformed, or doesn't match its books."""


class BenchmarkJudgeError(BookRagError):
    """A benchmark's judge can't give a verdict it could be trusted on."""


class VaultError(BookRagError):
    """A save to the Obsidian vault was refused, or the vault isn't set (specs/016-obsidian-vault).
    Its message is the owner's: what happened, and what to do."""


class NothingToSaveError(VaultError):
    """No model wrote the answer or summary a save was asked for: nothing was retrieved, every member
    of an ensemble found nothing, or its synthesizer failed."""

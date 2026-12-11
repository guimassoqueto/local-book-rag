"""The ensemble: a panel of models that answer each on their own, and a synthesizer that writes the
final answer or summary from theirs (specs/013-llm-ensemble, research.md R2, R3 and R6).

`PanelChoices` holds the defaults and every rule of a panel, as `ModelChoices` holds a sequence's,
so that the tabs and the commands can't differ on one (Principle IV). `in_parallel()` asks the
members at the same time. Nothing in this module contacts a provider: the services that run a panel
do, and the names of the models come from the configuration.
"""

import logging
import queue
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from app.config.settings import EnsembleSettings
from app.errors import AllModelsFailedError, BookRagError, ConfigurationError, ModelChoiceError
from app.generation.base import Attempt, FailureReason, LLMProvider
from app.generation.choices import ModelChoices, ModelOption
from app.utils.logging import get_logger, log_event

logger = get_logger("generation.ensemble")

Subject = Literal["question", "chapter"]

DISABLED = (
    "The ensemble isn't enabled: set ENSEMBLE_ENABLED, ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER in .env, "
    "then run make up, which empties the library."
)


class MemberOutcome(StrEnum):
    """How a member's request ended. A summary's member answers or fails: summaries don't abstain."""

    ANSWERED = "answered"
    ABSTAINED = "abstained"
    FAILED = "failed"


class EnsembleOutcome(StrEnum):
    """How an ensemble's request ended (research.md R6).

    - `nothing retrieved`: the search found nothing to send, so no model was asked (answers only).
    - `synthesized`: at least one member's answer isn't an abstention, and the synthesizer wrote the
      final one from theirs.
    - `all abstained`: every member that answered abstained, so the final answer is an abstention,
      with no model asked.
    - `local alone`: every member failed, and the local model answered alone.
    - `synthesizer failed`: there is no final answer, and the members' answers stand.
    """

    NOTHING_RETRIEVED = "nothing retrieved"
    SYNTHESIZED = "synthesized"
    ALL_ABSTAINED = "all abstained"
    LOCAL_ALONE = "local alone"
    SYNTHESIZER_FAILED = "synthesizer failed"


@dataclass(frozen=True)
class PanelOptions:
    """A panel described, as the notice and the refusals need it, building no provider.

    Attributes:
        members: each member, in the order given.
        synthesizer: the model that writes the final answer or summary.
        local: the local model, which answers alone when every member fails.
    """

    members: tuple[ModelOption, ...]
    synthesizer: ModelOption
    local: ModelOption


@dataclass(frozen=True)
class Panel:
    """A panel resolved into providers: what the services run.

    Attributes:
        members: in the panel's order.
        synthesizer: the model that writes the final answer or summary.
        local: the app's local model, which answers alone when every member fails.
    """

    members: tuple[LLMProvider, ...]
    synthesizer: LLMProvider
    local: LLMProvider


@dataclass(frozen=True)
class SingleChoice:
    """A request for one model, then its fallbacks, as a sequence: None stands for the local model."""

    model: str | None
    fallbacks: tuple[str, ...] = ()


@dataclass(frozen=True)
class EnsembleChoice:
    """A request for the ensemble: None stands for the default panel, or the default synthesizer."""

    members: tuple[str, ...] | None = None
    synthesizer: str | None = None


class PanelChoices:
    """The ensemble's defaults, and the rules of a panel (FR-003, FR-007, FR-008).

    Built by create_panel_choices(), which checks the defaults, or by off(), for a deployment without
    the ensemble.

    Args:
        models: the models offered; None only for off().
        settings: the ensemble's settings.
    """

    def __init__(self, models: ModelChoices | None, settings: EnsembleSettings) -> None:
        self._models = models
        self._settings = settings

    @classmethod
    def off(cls) -> "PanelChoices":
        """The choices of a deployment whose flag is off: every request for the ensemble is refused."""
        return cls(None, EnsembleSettings())

    @property
    def enabled(self) -> bool:
        return self._models is not None and self._settings.enabled

    @property
    def opens_tabs(self) -> bool:
        """Whether the Chat and Summarization tabs open on the ensemble, with its default panel and
        synthesizer: the owner's ENSEMBLE_DEFAULT, beside the flag (specs/015-ensemble-default
        FR-012). The tabs show it and decide nothing; the commands and the tabs' API never read it."""
        return self.enabled and self._settings.default

    def defaults(self) -> tuple[tuple[str, ...], str | None] | None:
        """The default panel and synthesizer, for the tabs and the commands to show; None when off."""
        if not self.enabled:
            return None
        return self._settings.members, self._settings.synthesizer

    def offered(self) -> list[ModelOption]:
        """The models that may take either role: every model offered, or none when the ensemble is off."""
        return self._models.offered() if self._models is not None and self.enabled else []

    def synthesizers(self, members: Sequence[str]) -> list[ModelOption]:
        """The models that may write the final answer beside these members: those offered, outside the
        panel (FR-003). The tabs offer these, so that they decide nothing (Principle IV)."""
        return [option for option in self.offered() if option.name not in members]

    def describe(self, members: Sequence[str] | None, synthesizer: str | None) -> PanelOptions:
        """The panel a request would go to, building no provider. None takes the default.

        Raises:
            ModelChoiceError: the ensemble is off, or the panel breaks a rule (contracts/services.md).
        """
        models = self._enabled_models()
        names = self._settings.members if members is None else tuple(members)
        chosen = self._settings.synthesizer if synthesizer is None else synthesizer
        offered = {option.name: option for option in models.offered()}
        if len(names) < 2:
            raise self._refusal("A panel needs two or more models.")
        repeated = next((name for name in names if names.count(name) > 1), None)
        if repeated is not None:
            raise self._refusal(f"{repeated} is in the panel twice.")
        unknown = next((name for name in names if name not in offered), None)
        if unknown is not None:
            raise self._refusal(f"{unknown} isn't offered.")
        if chosen is None or not chosen.strip():
            raise self._refusal("Name the model that writes the final answer.")
        if chosen not in offered:
            raise self._refusal(f"{chosen} isn't offered.")
        if chosen in names:
            raise self._refusal(
                f"{chosen} is in the panel, so it can't write the final answer: pick a model outside the panel."
            )
        local = next(option for option in offered.values() if option.local)
        return PanelOptions(tuple(offered[name] for name in names), offered[chosen], local)

    def resolve(self, members: Sequence[str] | None, synthesizer: str | None) -> Panel:
        """The providers of the panel a request goes to, contacting none. None takes the default.

        Raises:
            ModelChoiceError: as describe() does.
        """
        options = self.describe(members, synthesizer)
        models = self._enabled_models()
        return Panel(
            tuple(models.provider_of(option.name) for option in options.members),
            models.provider_of(options.synthesizer.name),
            models.local,
        )

    def choose(
        self,
        ensemble: bool,
        model: str | None,
        fallbacks: Sequence[str],
        members: Sequence[str] | None,
        synthesizer: str | None,
    ) -> SingleChoice | EnsembleChoice:
        """What a request asks for, from everything a tab or a command was given (FR-008, FR-038).

        The tabs and the commands call it first, and route the request by what it returns. One model
        with its fallbacks is checked when the request runs, as today; the ensemble is checked here.

        Args:
            ensemble: whether the ensemble was asked for.
            model: the model picked, None for the local one.
            fallbacks: the models to ask if it fails.
            members: the panel named, None for the default.
            synthesizer: the synthesizer named, None for the default.

        Raises:
            ModelChoiceError: a panel or a synthesizer named without the ensemble; the ensemble when
                it is off, or with a model or fallbacks; or a panel that breaks a rule.
        """
        if not ensemble:
            if members is not None or synthesizer is not None:
                raise ModelChoiceError("A panel and a synthesizer belong to the ensemble: ask for it to name them.")
            return SingleChoice(model, tuple(fallbacks))
        self._enabled_models()
        if model is not None or fallbacks:
            raise ModelChoiceError(
                "The ensemble's models are its panel and its synthesizer: it takes no model or fallbacks of its own."
            )
        self.describe(members, synthesizer)
        return EnsembleChoice(None if members is None else tuple(members), synthesizer)

    def notice(self, options: PanelOptions, subject: Subject) -> str:
        """What a panel's request sends, and where, said before anything is sent (FR-009).

        A cloud model is written with its provider's label, which models of one provider in a row
        share, and the local model as running locally, in either role (contracts/interface.md).
        """
        question = subject == "question"
        final, finals = ("answer", "answers") if question else ("summary", "summaries")
        if question:
            sent, work, done = "The question and the passages found go to", "answer it", "answers"
            given = "Their answers, with the question and the passages,"
        else:
            sent, work, done = "The chapter's text goes to", "summarize it", "summarizes it"
            given = "Their summaries, with the chapter's text when it fits,"
        if any(option.local for option in options.members):
            alone = "If every member fails, the request ends with an error."
        else:
            alone = f"If every member fails, {options.local.name} {done} alone, locally."
        return (
            f"{sent} {_members_written(options.members)}, which {work} each on their own. {given} then go to "
            f"{_written(options.synthesizer)}, which writes the final {final}. If a member fails, the final "
            f"{final} is written from the others'. {alone} If {options.synthesizer.name} fails, you get the "
            f"members' {finals}, without a final one."
        )

    def all_failed(self, attempts: Sequence[Attempt], last_error: BookRagError) -> AllModelsFailedError:
        """The error that ends a request whose members all failed, and the local model too, or as one
        of them: every failure, in the panel's order, then the local model's."""
        return self._enabled_models().all_failed(attempts, last_error)

    def _enabled_models(self) -> ModelChoices:
        if self._models is None or not self._settings.enabled:
            raise ModelChoiceError(DISABLED)
        return self._models

    def _refusal(self, problem: str) -> ModelChoiceError:
        return ModelChoiceError(f"{problem} Offered: {self._enabled_models().offered_list()}.")


def create_panel_choices(models: ModelChoices, settings: EnsembleSettings) -> PanelChoices:
    """The ensemble's choices, its defaults checked against the models offered when its flag is on.

    With the flag off, nothing is checked. Contacts nothing: a model is offered when the
    configuration names it, as for a sequence.

    Raises:
        ConfigurationError: a default breaks a rule, the first found in the order of
            contracts/configuration.md.
    """
    if settings.enabled:
        problem = _default_problem(models, settings)
        if problem is not None:
            raise ConfigurationError(problem)
    return PanelChoices(models, settings)


def _default_problem(models: ModelChoices, settings: EnsembleSettings) -> str | None:
    offered = {option.name for option in models.offered()}
    offered_line = f"Offered: {models.offered_list()}."
    members, synthesizer = settings.members, settings.synthesizer
    if not members:
        return f"ENSEMBLE_ENABLED is true, but ENSEMBLE_MEMBERS names no model. {offered_line}"
    if len(members) == 1:
        return f"ENSEMBLE_MEMBERS names one model, and a panel needs two or more. {offered_line}"
    repeated = next((name for name in members if members.count(name) > 1), None)
    if repeated is not None:
        return f"ENSEMBLE_MEMBERS names {repeated} twice. {offered_line}"
    unknown = next((name for name in members if name not in offered), None)
    if unknown is not None:
        return f"ENSEMBLE_MEMBERS names {unknown}, which isn't offered. {offered_line}"
    if synthesizer is None:
        return f"ENSEMBLE_ENABLED is true, but ENSEMBLE_SYNTHESIZER names no model. {offered_line}"
    if "," in synthesizer:
        names = listed(synthesizer.split(","))
        return f"ENSEMBLE_SYNTHESIZER names more than one model, {names}; it takes one. {offered_line}"
    if synthesizer not in offered:
        return f"ENSEMBLE_SYNTHESIZER names {synthesizer}, which isn't offered. {offered_line}"
    if synthesizer in members:
        return (
            f"ENSEMBLE_SYNTHESIZER names {synthesizer}, which ENSEMBLE_MEMBERS names too: "
            f"the synthesizer has to be outside the panel. {offered_line}"
        )
    return None


def listed(items: Sequence[str]) -> str:
    """Items as a sentence lists them: `a`, `a and b`, `a, b and c`."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _written(option: ModelOption) -> str:
    return f"{option.name}, locally" if option.local else f"{option.provider_label}: {option.name}"


def _members_written(members: Sequence[ModelOption]) -> str:
    """The cloud members in the panel's order, those of one provider in a row sharing its label, then
    the local model, set apart: it is the only one that runs on this machine."""
    parts: list[str] = []
    label = None
    for option in members:
        if not option.local:
            parts.append(option.name if option.provider_label == label else _written(option))
            label = option.provider_label
    text = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    local = next((option for option in members if option.local), None)
    return text if local is None else f"{text}, and to {_written(local)}"


# Asking the members at the same time (research.md R3)


@dataclass(frozen=True)
class Emitted:
    """Something a task produced while it ran, such as a member's next text."""

    index: int
    item: object


@dataclass(frozen=True)
class Finished[T]:
    """A task's end: its result, or its failure when it raised one of the app's errors."""

    index: int
    result: T | None = None
    failure: BookRagError | None = None


@dataclass(frozen=True)
class _Crashed:
    error: Exception


def in_parallel[T](tasks: Sequence[Callable[[Callable[[object], None]], T]]) -> Iterator[Emitted | Finished[T]]:
    """Run the tasks at the same time, each in a daemon thread of its own.

    Each task is given an `emit` that hands what it produces to the caller, who gets it as
    `Emitted`, in the order the task emitted it, then `Finished` when the task ends. One of the
    app's errors is the task's failure. Any other exception is raised once every task has stopped:
    a bug must not pass for a failed member. A caller that stops reading leaves the tasks to run to
    their end, and, as daemons, they don't keep an interrupted command from exiting.
    """
    events: queue.Queue[Emitted | Finished[T] | _Crashed] = queue.Queue()

    def run(index: int, task: Callable[[Callable[[object], None]], T]) -> None:
        try:
            result = task(lambda item: events.put(Emitted(index, item)))
        except BookRagError as error:
            events.put(Finished(index, failure=error))
        except Exception as error:
            events.put(_Crashed(error))
        else:
            events.put(Finished(index, result=result))

    for index, task in enumerate(tasks):
        threading.Thread(target=run, args=(index, task), name=f"ensemble-task-{index}", daemon=True).start()
    running = len(tasks)
    crash: Exception | None = None
    while running:
        event = events.get()
        if isinstance(event, _Crashed):
            crash = crash or event.error
            running -= 1
            continue
        if isinstance(event, Finished):
            running -= 1
        yield event
    if crash is not None:
        raise crash


def too_long(synthesizer: LLMProvider, detail: str) -> Attempt:
    """The synthesizer's failure when its prompt doesn't fit its context: nothing was sent, so its
    reason is its own, never a provider's rejection (FR-025)."""
    return Attempt(synthesizer.model, synthesizer.provider, FailureReason.TOO_LONG, detail)


def log_local_failure(execution_id: str, operation: str, attempt: Attempt) -> None:
    """The local model's failure, alone after every member failed, as a sequence logs its last
    model's: stream_from() and summarize_with() asked it alone, with no earlier attempt to log it
    beside (FR-024, FR-034)."""
    log_event(
        logger,
        "model failed",
        logging.WARNING,
        execution_id=execution_id,
        operation=operation,
        provider=attempt.provider,
        model=attempt.model,
        reason=attempt.reason.value,
    )


# A member's reason in its log event when its own task ended with an error that is neither a model's
# nor the app's: a bug, which no `FailureReason` names, since no interface shows it as a model's.
UNEXPECTED_ERROR = "unexpected error"


def log_crashed_member(
    execution_id: str,
    operation: str,
    llm: LLMProvider,
    letter: str | None,
    seconds: float,
    spent: tuple[int | None, int | None, int | None] = (None, None, None),
) -> None:
    """A member whose own task ended with an unexpected error: its request was sent, and may have
    been billed, so its event is written as any failed member's, its reason saying only that the
    error was unexpected, never its text, which may quote a book (FR-034).

    Args:
        spent: the tokens read and generated, and the step that failed, for a summary whose finished
            steps counted them; None for an answer's, whose reply never came back.
    """
    prompt_tokens, completion_tokens, step = spent
    log_event(
        logger,
        "ensemble member finished",
        execution_id=execution_id,
        operation=operation,
        letter=letter,
        provider=llm.provider,
        model=llm.model,
        outcome=MemberOutcome.FAILED.value,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        duration_seconds=seconds,
        reason=UNEXPECTED_ERROR,
        step=step,
    )


def log_abandoned_synthesis(
    execution_id: str,
    operation: str,
    synthesizer: LLMProvider,
    seconds: float,
    spent: tuple[int, int, int] | None = None,
) -> None:
    """A synthesis its caller stopped once the synthesizer was asked, its page closed or its command
    interrupted: the request's end, in place of its outcome, since the request was sent and may have
    been billed (FR-034).

    Args:
        spent: the tokens read and generated by the summary synthesis's finished steps, and the step
            it was in; None for an answer's, whose stream never gave its tokens.
    """
    counted = {} if spent is None else dict(zip(("prompt_tokens", "completion_tokens", "step"), spent, strict=True))
    log_event(
        logger,
        "ensemble synthesis abandoned",
        execution_id=execution_id,
        operation=operation,
        synthesizer=synthesizer.model,
        provider=synthesizer.provider,
        duration_seconds=seconds,
        **counted,
    )


class MemberLog:
    """Writes each member's log event once (FR-011, FR-034).

    The event names the member's letter, which only the order, drawn once every member has ended,
    gives. So a member's end is kept until then, and written with its letter. A request abandoned
    before then, its page closed or its command interrupted, sent no answer anywhere: what ended is
    written without a letter, and each member still running writes its own when it ends, from its
    thread, so that what was billed is recorded.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiting: dict[int, Callable[[str | None], None]] = {}
        self._abandoned = False

    def ended(self, index: int, write: Callable[[str | None], None]) -> None:
        """A member's end, from its own thread, with what writes its event given its letter."""
        with self._lock:
            if not self._abandoned:
                self._waiting[index] = write
                return
        write(None)

    def write_all(self, letters: Mapping[int, str]) -> None:
        """Write every member's event, once the order is drawn: each with its letter if its answer
        was sent."""
        with self._lock:
            waiting, self._waiting = self._waiting, {}
        for index in sorted(waiting):
            waiting[index](letters.get(index))

    def abandon(self) -> None:
        """The request stopped before its order was drawn: write what ended, without letters."""
        with self._lock:
            self._abandoned = True
            waiting, self._waiting = self._waiting, {}
        for index in sorted(waiting):
            waiting[index](None)

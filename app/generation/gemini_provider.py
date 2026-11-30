"""Google's Gemini models, through Google's own SDK and the Gemini API's Interactions API
(specs/012-gemini-provider, research.md R1 to R4, R8, R9).

Nothing here contacts Google until a request streams or a check runs: the client, and each model's
provider, are built without a request. The key reaches the SDK's client and nothing else. Every
argument that the SDK would otherwise read from the environment is given: the Gemini API, never
Vertex AI; the key; Google's address and API version; one attempt, so that only this module tries
a request again; and no record or replay mode, which would write requests and replies to files
(FR-016, research.md R8).
"""

import logging
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Any

import httpx
import httpx2
from google import genai
from google.genai import _interactions as interaction_errors  # where the SDK exports the Interactions API's errors
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from google.genai.client import DebugConfig

from app.config.settings import CloudProfile, ProviderCredentials
from app.errors import ModelFailedError
from app.generation.base import (
    FINISHED_BY_LENGTH,
    FailureReason,
    Generation,
    GenerationParameters,
    GenerationStats,
    Message,
    TextDelta,
)
from app.generation.cloud import RETRY_WAITS, ProviderCheck, retry_wait
from app.utils.logging import INFERENCE_LOGGER, get_logger, log_event
from app.utils.tokenization import TokenCounter, create_token_counter

logger = get_logger("gemini")
inference_logger = logging.getLogger(INFERENCE_LOGGER)

GEMINI_ADDRESS = "https://generativelanguage.googleapis.com/"
GEMINI_API_VERSION = "v1beta"

# The project can't pay, or a quota that a short wait can't restore (research.md R4).
_OUT_OF_CREDIT = frozenset({"payment_required", "quota_exceeded"})
_RATE_LIMITED = frozenset({"rate_limit_exceeded", "too_many_requests", "resource_exhausted"})
# A bad key, as Google names it in either of its error forms, its status or its reason.
_KEY_REFUSED = frozenset({"authentication", "unauthenticated", "api_key_invalid"})
_UNKNOWN_MODEL = frozenset({"model_not_found", "not_found"})
_OUTAGE = frozenset({"api_error", "service_unavailable", "deadline_exceeded", "internal", "unavailable"})
# Google's generation-blocked codes: a decline, said with the code, the recitation in words.
_DECLINED = frozenset(
    {"recitation", "safety", "prohibited_content", "spii", "blocklist", "language", "content_blocked"}
)
_RECITED = "its reply repeated its source too closely"
# A status the stream ends on whose reply is an answer when it has text.
_ANSWERED = frozenset({"completed", "incomplete"})
# A status that ends the interaction, whether or not `interaction.completed` follows: a stream that
# closes after one is never sent again (research.md R3).
_FINAL = _ANSWERED | {"failed", "cancelled", "budget_exceeded", "requires_continuation"}
# The numbers of a step error's `Status`, which are gRPC's, by the names `_coded` reads.
_GRPC = {
    1: "cancelled",
    2: "unknown",
    3: "invalid_argument",
    4: "deadline_exceeded",
    5: "not_found",
    6: "already_exists",
    7: "permission_denied",
    8: "resource_exhausted",
    9: "failed_precondition",
    10: "aborted",
    11: "out_of_range",
    12: "unimplemented",
    13: "internal",
    14: "unavailable",
    15: "data_loss",
    16: "unauthenticated",
}
# What the Models API raises below the SDK's errors: its client reaches httpx or httpx2 directly.
_TIMEOUTS = (httpx.TimeoutException, httpx2.TimeoutException)
_UNREACHABLE = (httpx.HTTPError, httpx2.HTTPError)


class GeminiCloud:
    """Google's Gemini models, sharing one client and the provider's profile.

    Args:
        credentials: the key and the allowed models.
        profile: `cloud_profiles.gemini`.
        client_factory: builds the SDK's client, `google.genai.Client` by default.
        sleep: waits between tries, `time.sleep` by default.
    """

    name = "gemini"
    label = "Google"
    # Google's thinking levels; its profile must name one, or each model would think at its own default.
    efforts = frozenset({"minimal", "low", "medium", "high", "xhigh"})

    def __init__(
        self,
        credentials: ProviderCredentials,
        profile: CloudProfile,
        client_factory: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        key = credentials.api_key.get_secret_value() if credentials.api_key else None
        self._client = (client_factory or genai.Client)(
            vertexai=False,
            api_key=key,
            debug_config=DebugConfig(client_mode=None, replays_directory=None, replay_id=None),
            http_options=genai_types.HttpOptions(
                base_url=GEMINI_ADDRESS,
                api_version=GEMINI_API_VERSION,
                # Milliseconds; the Interactions client applies it between bytes, so it bounds a
                # silence, not a whole reply (research.md R1, R4).
                timeout=int(profile.request_timeout_seconds * 1000),
                retry_options=genai_types.HttpRetryOptions(attempts=1),
            ),
        )
        self._profile = profile
        self._sleep = sleep or time.sleep
        self._counter = create_token_counter(profile.tokenizer)

    def model(self, name: str) -> "GeminiLLMProvider":
        return GeminiLLMProvider(name, self._client, self._profile, self._counter, self._sleep, self.label)

    def check(self, models: Sequence[str]) -> list[ProviderCheck]:
        """Read each model's description, which sends the key and its name and runs no inference.

        A refused key, Google out of reach, or a description that doesn't come in time ends the
        check with one row, so the check waits the profile's time once at most. A model that
        Google doesn't know, rejects, or describes as unable to serve the profile fails its own
        row, and the check goes on (research.md R9).
        """
        rows: list[ProviderCheck] = []
        for model in models:
            try:
                info = self._client.models.get(model=model)
            except (genai_errors.APIError, genai_errors.UnknownApiResponseError, *_UNREACHABLE) as exc:
                reason, detail = _check_failure(exc, self._profile.request_timeout_seconds)
                words = f"{self.label} {reason.describe(detail).removeprefix('it ')}"
                if reason in (FailureReason.KEY_REFUSED, FailureReason.UNREACHABLE, FailureReason.TIMED_OUT):
                    return [*rows, ProviderCheck(self.name, False, words)]
                rows.append(ProviderCheck(f"{self.name} {model}", False, words))
                continue
            problem = _unfit(info, self._profile)
            if problem:
                rows.append(ProviderCheck(f"{self.name} {model}", False, problem))
                continue
            limit = f", {info.input_token_limit} tokens in" if info.input_token_limit is not None else ""
            rows.append(ProviderCheck(f"{self.name} {model}", True, f"{info.display_name or model}{limit}"))
        return rows


@dataclass
class _Reply:
    """What a stream has said so far, apart from its text and its thinking."""

    status: str | None = None
    usage: Any = None
    model: str | None = None
    ended: bool = False
    failure: tuple[FailureReason, str] | None = None

    def read(self, interaction: Any) -> None:
        self.status = interaction.status or self.status
        self.usage = interaction.usage or self.usage
        self.model = interaction.model or self.model


class GeminiLLMProvider:
    """One Gemini model. Every failure of its own raises ModelFailedError, never the SDK's errors."""

    provider = "gemini"

    def __init__(
        self,
        model: str,
        client: Any,
        profile: CloudProfile,
        counter: TokenCounter,
        sleep: Callable[[float], None],
        label: str,
    ) -> None:
        self.model = model
        self.check_abstentions = profile.check_abstentions
        self._client = client
        self._profile = profile
        self._counter = counter
        self._sleep = sleep
        self._label = label

    def context_size(self) -> int:
        """The profile's window, with the thinking's room set aside."""
        return self._profile.context_size - self._profile.reasoning_tokens

    def count_tokens(self, text: str) -> int:
        """With the profile's tokenizer, which the integration tests measure against Google's count."""
        return self._counter.count(text)

    def stream(self, messages: Sequence[Message], parameters: GenerationParameters) -> Iterator[TextDelta | Generation]:
        request = self._request(messages, parameters)
        waits = iter(RETRY_WAITS)
        started = perf_counter()
        while True:
            first: float | None = None
            text: list[str] = []
            thinking: list[str] = []
            reply = _Reply()
            steps: dict[int, str | None] = {}
            try:
                # One request: the SDK never continues an unfinished reply with another (research.md R1).
                with self._client.interactions.create(**request, automatic_continuation=False) as events:
                    for event in events:
                        kind = getattr(event, "event_type", None)
                        if kind in ("interaction.created", "interaction.completed"):
                            reply.read(event.interaction)
                            if kind == "interaction.completed":
                                reply.ended = True
                                # A failed interaction may carry its error on a step only.
                                if reply.status not in _ANSWERED:
                                    reply.failure = _step_failure(event.interaction)
                                break
                        elif kind == "interaction.status_update":
                            reply.status = event.status or reply.status
                            reply.usage = event.usage or reply.usage
                        elif kind == "step.start":
                            steps[event.index] = getattr(event.step, "type", None)
                            error = getattr(event.step, "error", None)
                            if error is not None:
                                reply.failure = _status_failure(error)
                                break
                        elif kind == "step.delta":
                            delta = event.delta
                            delta_kind = getattr(delta, "type", None)
                            if delta_kind == "text" and steps.get(event.index) != "thought":
                                first = first or perf_counter()
                                text.append(delta.text)
                                yield TextDelta(delta.text)
                            elif delta_kind == "thought_summary":
                                first = first or perf_counter()
                                thinking.append(getattr(delta.content, "text", None) or "")
                            # Thought signatures, annotations and any other delta are dropped:
                            # neither shown, logged nor recorded (FR-015).
                        elif kind == "step.stop":
                            reply.usage = event.usage or reply.usage
                        elif kind == "error":
                            reply.failure = _coded((event.error.code if event.error else None) or "")
                            break
                        elif kind == "UNKNOWN" and _raw_type(event) == "interaction.cancelled":
                            # The SDK has no type for this event, and hands it over unparsed.
                            reply.status, reply.ended = "cancelled", True
                            break
            except interaction_errors.APIError as exc:
                reason, detail = _failure(exc, self._profile.request_timeout_seconds)
                headers = _headers(exc)
            else:
                outcome = _outcome(reply, bool(text))
                if outcome is None:
                    break
                reason, detail = outcome
                headers = None
            wait = retry_wait(headers, reason, waits) if first is None else None
            if wait is None:
                # Raised without the SDK's error, whose text holds Google's whole reply.
                raise ModelFailedError(self.model, self.provider, reason, detail, self._label) from None
            self._sleep(wait)

        ended = perf_counter()
        usage = reply.usage
        stats = GenerationStats(
            model=reply.model or self.model,
            prompt_tokens=(usage.total_input_tokens or 0) if usage else 0,
            completion_tokens=_generated(usage),
            time_to_first_token=(first or ended) - started,
            load_seconds=None,
            prompt_seconds=None,
            generation_seconds=ended - (first or ended),
            total_seconds=ended - started,
            finish_reason=FINISHED_BY_LENGTH if reply.status == "incomplete" else "stop",
        )
        log_event(
            inference_logger,
            "generation finished",
            model=stats.model,
            prompt_tokens=stats.prompt_tokens,
            completion_tokens=stats.completion_tokens,
            tokens_per_second=stats.tokens_per_second,
            time_to_first_token=stats.time_to_first_token,
            total_seconds=stats.total_seconds,
            finish_reason=stats.finish_reason,
        )
        yield Generation("".join(text), "".join(thinking), stats, thinking_summarized=True)

    def generate(self, messages: Sequence[Message], parameters: GenerationParameters) -> Generation:
        for event in self.stream(messages, parameters):
            if isinstance(event, Generation):
                return event
        raise AssertionError("stream() always ends with a Generation")

    def _request(self, messages: Sequence[Message], parameters: GenerationParameters) -> dict[str, Any]:
        """The request's arguments, and nothing more (research.md R2): the prompt as written, its
        system messages as the system instruction; no sampling or safety setting; no tools, so the
        reply can come from the passages only; and not stored."""
        request: dict[str, Any] = {"model": self.model}
        system = "\n\n".join(message.content for message in messages if message.role == "system")
        if system:
            request["system_instruction"] = system
        request["input"] = [
            {
                "type": "model_output" if message.role == "assistant" else "user_input",
                "content": [{"type": "text", "text": message.content}],
            }
            for message in messages
            if message.role != "system"
        ]
        request["generation_config"] = {
            "max_output_tokens": parameters.max_tokens + self._profile.reasoning_tokens,
            "thinking_level": self._profile.reasoning,
            "thinking_summaries": "auto",
        }
        request["store"] = False
        request["stream"] = True
        return request


def _generated(usage: Any) -> int:
    """The reply's and the thinking's tokens, each counted once (FR-019, research.md R3).

    Whether the output count already holds the thinking isn't documented, so the total is used
    when Google reports one: it holds each once, whichever way the output is counted.
    """
    if usage is None:
        return 0
    if usage.total_tokens is not None:
        spent = (usage.total_input_tokens or 0) + (usage.total_tool_use_tokens or 0)
        return max(usage.total_tokens - spent, 0)
    return (usage.total_output_tokens or 0) + (usage.total_thought_tokens or 0)


def _outcome(reply: _Reply, has_text: bool) -> tuple[FailureReason, str] | None:
    """Why a stream that ended without an SDK error failed, or None when it is an answer."""
    if reply.failure is not None:
        return reply.failure
    if not reply.ended and reply.status not in _FINAL:
        # Nothing said the interaction ended: the stream was cut, and may be sent again.
        return FailureReason.UNREACHABLE, ""
    if reply.status in _ANSWERED:
        return None if has_text else (FailureReason.NO_ANSWER, "")
    # Left unfinished for a continuation, over a budget, cancelled, failed without an error event,
    # or a status this provider doesn't know: never sent again (FR-014).
    return FailureReason.REJECTED, reply.status or "no status"


def _coded(code: str, status: int | None = None) -> tuple[FailureReason, str]:
    """Google's error code's reason, and the code to show, the HTTP status deciding when the code
    doesn't (research.md R4)."""
    if code in _KEY_REFUSED or status == 401:
        return FailureReason.KEY_REFUSED, ""
    if code in _OUT_OF_CREDIT or (status == 402 and not code):
        return FailureReason.OUT_OF_CREDIT, code or "payment_required"
    if code in _RATE_LIMITED or status == 429:
        return FailureReason.RATE_LIMITED, code or str(status)
    if code in _UNKNOWN_MODEL or status == 404:
        return FailureReason.UNKNOWN_MODEL, ""
    if code == "recitation":
        return FailureReason.DECLINED, _RECITED
    if code in _DECLINED:
        return FailureReason.DECLINED, code
    if code in _OUTAGE or (status is not None and status >= 500):
        return FailureReason.OUTAGE, code or str(status)
    # A 403 among them: a rejection with Google's code, as OpenAI's 403 is (research.md R4).
    return FailureReason.REJECTED, code or (str(status) if status else "error")


def _failure(error: Exception, timeout: float) -> tuple[FailureReason, str]:
    """An Interactions API error's reason, from Google's code and the HTTP status, never from its
    message. The timeout before the connection error it is a kind of."""
    if isinstance(error, interaction_errors.APITimeoutError):
        return FailureReason.TIMED_OUT, f"{timeout:g} s"
    if isinstance(error, interaction_errors.APIConnectionError):
        return FailureReason.UNREACHABLE, ""
    status = getattr(error, "status_code", None)
    code, reasons = _code(getattr(error, "body", None))
    if "API_KEY_INVALID" in reasons:
        return FailureReason.KEY_REFUSED, ""
    return _coded(code, status)


def _code(body: Any) -> tuple[str, list[str]]:
    """Google's code in an error's body, and the reasons of its details.

    The Interactions API answers in two forms (research.md R4). Its own, `{"error": {"code":
    "payment_required", ...}}`, names the code. Google's older one, which it uses for a bad key, is a
    list holding `{"error": {"code": 400, "status": "INVALID_ARGUMENT", "details": [{"reason":
    "API_KEY_INVALID"}]}}`: its status, lowercased, stands for the code, and its details give the
    reasons. "" and no reason without either.
    """
    if isinstance(body, list) and body:
        body = body[0]
    error = body.get("error", body) if isinstance(body, Mapping) else None
    if not isinstance(error, Mapping):
        return "", []
    code = error.get("code")
    if not isinstance(code, str):
        status = error.get("status")
        code = status.lower() if isinstance(status, str) else ""
    return code, _reasons(error)


def _status_failure(status: Any) -> tuple[FailureReason, str]:
    """A failed step's `Status`: its reason, from the first detail that names one, or else its code,
    a gRPC number, by its name, so that an outage is one here as over HTTP. Its message is never
    read."""
    for detail in status.details or []:
        reason = detail.get("reason") if isinstance(detail, Mapping) else None
        if isinstance(reason, str) and reason:
            return _coded(reason.lower())
    name = _GRPC.get(status.code) if isinstance(status.code, int) else None
    if name is not None:
        return _coded(name)
    return FailureReason.REJECTED, f"status {status.code}" if status.code is not None else "error"


def _step_failure(interaction: Any) -> tuple[FailureReason, str] | None:
    """The first error that a step of a finished interaction carries, by its code, or None."""
    for step in interaction.steps or []:
        error = getattr(step, "error", None)
        if error is not None:
            return _status_failure(error)
    return None


def _raw_type(event: Any) -> str | None:
    """The type of an event that the SDK couldn't parse, as Google sent it."""
    raw = getattr(event, "raw", None)
    return raw.get("event_type") if isinstance(raw, Mapping) else None


def _check_failure(error: Exception, timeout: float) -> tuple[FailureReason, str]:
    """A Models API error's reason (research.md R4): its HTTP code, Google's status name and the
    reason of its details; never its message."""
    if isinstance(error, _TIMEOUTS):
        return FailureReason.TIMED_OUT, f"{timeout:g} s"
    if not isinstance(error, genai_errors.APIError):
        # A connection error, or a reply that isn't Google's JSON, such as a proxy's page.
        return FailureReason.UNREACHABLE, ""
    code, name = error.code, error.status or ""
    if code == 401 or "API_KEY_INVALID" in _reasons(error.details):
        return FailureReason.KEY_REFUSED, ""
    if code == 404:
        return FailureReason.UNKNOWN_MODEL, ""
    if code == 429:
        return FailureReason.RATE_LIMITED, name
    if code is not None and code >= 500:
        return FailureReason.OUTAGE, name or str(code)
    return FailureReason.REJECTED, name or str(code)


def _reasons(details: Any) -> list[str]:
    """The reasons that an error's ErrorInfo details give, in Google's older error form."""
    if isinstance(details, list) and details:
        details = details[0]
    error = details.get("error", details) if isinstance(details, Mapping) else None
    entries = error.get("details") if isinstance(error, Mapping) else None
    return [
        entry["reason"]
        for entry in entries or []
        if isinstance(entry, Mapping) and isinstance(entry.get("reason"), str)
    ]


def _unfit(info: Any, profile: CloudProfile) -> str:
    """Why Google's description of a model says the profile can't serve it, or "" (research.md R9)."""
    if info.thinking is False:
        return "Google describes it as not thinking, which the profile needs"
    if info.supported_actions is not None and "generateContent" not in info.supported_actions:
        return "Google describes it as not generating text"
    if info.input_token_limit is not None and info.input_token_limit < profile.context_size:
        limit, window = info.input_token_limit, profile.context_size
        return f"its input limit, {limit} tokens, is below the profile's window, {window}"
    return ""


def _headers(error: Exception) -> Any:
    """The failed response's headers, for its retry-after; None when no response came back."""
    response = getattr(error, "response", None)
    return response.headers if response is not None else None

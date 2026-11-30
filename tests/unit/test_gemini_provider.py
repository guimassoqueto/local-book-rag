"""The Gemini provider, on a fake client (specs/012-gemini-provider, research.md R1 to R4, R8, R9)."""

import logging

import pytest
from google.genai import _interactions as gemini_errors
from google.genai import types as genai_types
from google.genai.client import DebugConfig
from pydantic import SecretStr

from app.config.settings import CloudProfile, ProviderCredentials, TokenizerConfig
from app.errors import ModelFailedError
from app.generation import gemini_provider
from app.generation.base import FINISHED_BY_LENGTH, FailureReason, GenerationParameters, Message, TextDelta
from app.generation.cloud import ProviderCheck
from app.generation.gemini_provider import GeminiCloud
from tests.fakes import (
    SIGNATURE,
    FakeGeminiClient,
    FakeInteraction,
    WordCounter,
    gemini_connection_error,
    gemini_model,
    gemini_models_error,
    gemini_rpc_error,
    gemini_timeout_error,
)
from tests.fakes import gemini_status_error as status

KEY = "AIzaSy-test-key-0123456789"
MODEL = "gemini-test-1"
MESSAGES = [
    Message("system", "You answer from passages."),
    Message("system", "Cite them."),
    Message("user", "Passages: [1] Mill on liberty. Question: What does Mill defend?"),
]
PARAMETERS = GenerationParameters(temperature=0.2, max_tokens=1500, seed=7)
RECITED = "its reply repeated its source too closely"
# Every variable that Google's SDK reads when it isn't given the setting (research.md R8).
GOOGLE_VARIABLES = {
    "GEMINI_API_KEY": "AIza-from-the-environment",
    "GOOGLE_API_KEY": "AIza-google-from-the-environment",
    "GOOGLE_GENAI_USE_VERTEXAI": "true",
    "GOOGLE_GENAI_USE_ENTERPRISE": "true",
    "GOOGLE_GEMINI_BASE_URL": "http://elsewhere.example/",
    "GOOGLE_GENAI_API_VERSION": "v9",
    "GOOGLE_GENAI_CLIENT_MODE": "record",
    "GOOGLE_GENAI_REPLAYS_DIRECTORY": "/tmp/replays",
    "GOOGLE_GENAI_REPLAY_ID": "a-replay",
    "GOOGLE_CLOUD_PROJECT": "a-project",
    "GOOGLE_CLOUD_LOCATION": "us-central1",
}


def make_profile(**changes):
    values = {
        "tokenizer": TokenizerConfig(kind="tiktoken", name="o200k_base"),
        "context_size": 65536,
        "reasoning": "low",
        "reasoning_tokens": 4000,
        "check_abstentions": False,
        "request_timeout_seconds": 120,
    }
    values.update(changes)
    return CloudProfile(**values)


def make_cloud(client, waits=None, **profile_changes):
    credentials = ProviderCredentials(name="gemini", api_key=SecretStr(KEY), models=(MODEL,))
    return GeminiCloud(
        credentials,
        make_profile(**profile_changes),
        client_factory=client.factory,
        sleep=(waits if waits is not None else []).append,
    )


def run(provider, messages=MESSAGES, parameters=PARAMETERS):
    events = list(provider.stream(messages, parameters))
    return [event.text for event in events if isinstance(event, TextDelta)], events[-1]


def failing(error, error_after=None):
    return FakeGeminiClient([FakeInteraction(error=error, error_after=error_after)])


def failure_of(client, waits=None):
    with pytest.raises(ModelFailedError) as failure:
        run(make_cloud(client, waits).model(MODEL))
    return failure.value


@pytest.fixture
def logged(monkeypatch):
    """Every event the provider logs, as (logger, message, fields)."""
    events = []

    def record(logger, message, level=logging.INFO, **fields):
        events.append((logger.name, message, fields))

    monkeypatch.setattr(gemini_provider, "log_event", record)
    return events


# The client (research.md R8)


def test_the_client_is_pinned_whatever_the_environment_says_and_calls_nothing(monkeypatch):
    for name, value in GOOGLE_VARIABLES.items():
        monkeypatch.setenv(name, value)
    client = FakeGeminiClient()

    make_cloud(client).model(MODEL)

    assert client.options == {
        "vertexai": False,
        "api_key": KEY,
        "debug_config": DebugConfig(client_mode=None, replays_directory=None, replay_id=None),
        "http_options": genai_types.HttpOptions(
            base_url="https://generativelanguage.googleapis.com/",
            api_version="v1beta",
            timeout=120_000,
            retry_options=genai_types.HttpRetryOptions(attempts=1),
        ),
    }
    assert client.calls == 0


def test_the_real_client_built_so_reaches_the_gemini_api_with_the_key_in_a_header(monkeypatch):
    """The SDK's own client, built with the provider's arguments: neither Vertex AI nor the
    environment's key or address, and the key in a header, never in an address."""
    from google import genai

    for name, value in GOOGLE_VARIABLES.items():
        monkeypatch.setenv(name, value)
    captured = {}

    def build(**options):
        captured["client"] = genai.Client(**options)
        return captured["client"]

    credentials = ProviderCredentials(name="gemini", api_key=SecretStr(KEY), models=(MODEL,))
    GeminiCloud(credentials, make_profile(), client_factory=build)

    api = captured["client"]._api_client
    assert api.vertexai is False
    assert api.api_key == KEY
    assert api._http_options.base_url == "https://generativelanguage.googleapis.com/"
    assert api._http_options.api_version == "v1beta"
    assert api._http_options.headers["x-goog-api-key"] == KEY
    assert KEY not in api._http_options.base_url
    assert type(api).__name__ != "ReplayApiClient"


def test_the_kind_is_named_gemini_labelled_google_and_takes_googles_levels_but_none_at_all():
    assert (GeminiCloud.name, GeminiCloud.label) == ("gemini", "Google")
    assert GeminiCloud.efforts == frozenset({"minimal", "low", "medium", "high", "xhigh"})


# The request (research.md R2)


def test_the_request_carries_the_prompt_as_written_the_limit_the_level_and_nothing_else():
    client = FakeGeminiClient()

    run(make_cloud(client).model(MODEL))

    assert client.create_calls == [
        {
            "model": MODEL,
            "system_instruction": "You answer from passages.\n\nCite them.",
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {"type": "text", "text": "Passages: [1] Mill on liberty. Question: What does Mill defend?"}
                    ],
                }
            ],
            "generation_config": {
                "max_output_tokens": 1500 + 4000,
                "thinking_level": "low",
                "thinking_summaries": "auto",
            },
            "store": False,
            "stream": True,
            "automatic_continuation": False,
        }
    ]


def test_an_assistant_turn_is_sent_as_model_output_and_no_system_message_sends_no_instruction():
    client = FakeGeminiClient()
    messages = [Message("user", "First."), Message("assistant", "A reply."), Message("user", "Second.")]

    run(make_cloud(client).model(MODEL), messages)

    [request] = client.create_calls
    assert "system_instruction" not in request
    assert [(step["type"], step["content"][0]["text"]) for step in request["input"]] == [
        ("user_input", "First."),
        ("model_output", "A reply."),
        ("user_input", "Second."),
    ]


def test_the_reply_check_through_generate_sends_the_same_kind_of_request():
    client = FakeGeminiClient()

    make_cloud(client).model(MODEL).generate(MESSAGES, PARAMETERS)

    [request] = client.create_calls
    assert request["store"] is False and request["automatic_continuation"] is False
    assert set(request) == {
        "model",
        "system_instruction",
        "input",
        "generation_config",
        "store",
        "stream",
        "automatic_continuation",
    }


# The stream (research.md R3)


def test_the_text_streams_and_the_generation_holds_the_thought_summary_and_the_stats():
    reply = FakeInteraction(
        text="Mill defends liberty [1].", thinking="He reads the passage.", model="gemini-test-1-001"
    )
    client = FakeGeminiClient([reply])

    deltas, generation = run(make_cloud(client).model(MODEL))

    assert "".join(deltas).split() == ["Mill", "defends", "liberty", "[1]."]
    assert generation.text.strip() == "Mill defends liberty [1]."
    assert generation.thinking.strip() == "He reads the passage."
    assert generation.thinking_summarized is True
    stats = generation.stats
    assert (stats.model, stats.prompt_tokens) == ("gemini-test-1-001", 120)
    assert stats.load_seconds is None and stats.prompt_seconds is None
    assert stats.time_to_first_token > 0
    assert stats.generation_seconds >= 0
    assert stats.total_seconds >= stats.time_to_first_token
    assert stats.finish_reason == "stop"


@pytest.mark.parametrize(
    ("total_tokens", "output_tokens", "completion"),
    [
        (160, 30, 40),  # the output leaves the thinking out: 160 - 120
        (150, 30, 30),  # the output already counts the thinking: 150 - 120
        (None, 30, 40),  # no total: the output and the thinking, added
    ],
)
def test_the_generated_tokens_count_the_reply_and_the_thinking_once(total_tokens, output_tokens, completion):
    reply = FakeInteraction(input_tokens=120, output_tokens=output_tokens, thought_tokens=10, total_tokens=total_tokens)

    _, generation = run(make_cloud(FakeGeminiClient([reply])).model(MODEL))

    assert generation.stats.completion_tokens == completion


def test_the_allowed_name_is_recorded_when_google_reports_no_model():
    _, generation = run(make_cloud(FakeGeminiClient([FakeInteraction(model=None)])).model(MODEL))

    assert generation.stats.model == MODEL


def test_thought_signatures_and_annotations_are_dropped(logged):
    client = FakeGeminiClient([FakeInteraction(thinking="A summary.", annotation=True)])

    deltas, generation = run(make_cloud(client).model(MODEL))

    assert SIGNATURE not in generation.thinking + generation.text + "".join(deltas) + str(logged)
    assert generation.text.strip() == "An answer [1]."


def test_a_reply_without_thinking_has_none():
    _, generation = run(make_cloud(FakeGeminiClient([FakeInteraction(thinking="")])).model(MODEL))

    assert generation.thinking == ""


def test_a_reply_cut_off_by_its_limit_with_text_ends_by_length():
    reply = FakeInteraction(text="A long answer", status="incomplete")

    _, generation = run(make_cloud(FakeGeminiClient([reply])).model(MODEL))

    assert generation.stats.finish_reason == FINISHED_BY_LENGTH
    assert generation.text.strip() == "A long answer"


@pytest.mark.parametrize("final", ["completed", "incomplete"])
def test_a_reply_with_no_text_has_no_answer(final):
    failure = failure_of(FakeGeminiClient([FakeInteraction(text="", status=final)]))

    assert failure.reason == FailureReason.NO_ANSWER


@pytest.mark.parametrize("final", ["requires_continuation", "budget_exceeded", "cancelled", "failed"])
def test_a_reply_that_ends_otherwise_is_rejected_with_its_status_after_one_request(final):
    client = FakeGeminiClient([FakeInteraction(status=final)])

    failure = failure_of(client)

    assert failure.reason == FailureReason.REJECTED
    assert str(failure) == f"{MODEL} (Google) failed: it rejected the request: {final}."
    assert len(client.create_calls) == 1


def test_a_stream_with_no_final_event_is_unreachable():
    failure = failure_of(FakeGeminiClient([FakeInteraction(final=False)]))

    assert failure.reason == FailureReason.UNREACHABLE


def test_the_finished_generation_is_logged_without_the_text_or_the_thinking(logged):
    client = FakeGeminiClient([FakeInteraction(text="Secret words [1].", thinking="Private thoughts.")])

    run(make_cloud(client).model(MODEL))

    [(logger, _, fields)] = [event for event in logged if event[1] == "generation finished"]
    assert logger == "book_rag.inference"
    assert fields["model"] == MODEL and fields["prompt_tokens"] == 120 and fields["finish_reason"] == "stop"
    assert "Secret" not in str(logged) and "Private" not in str(logged) and KEY not in str(logged)


def test_generate_returns_the_streams_generation():
    client = FakeGeminiClient([FakeInteraction(text="Whole answer [1].")])

    generation = make_cloud(client).model(MODEL).generate(MESSAGES, PARAMETERS)

    assert generation.text.strip() == "Whole answer [1]."


def test_the_window_sets_the_thinking_aside_and_the_tokens_come_from_the_profiles_tokenizer(monkeypatch):
    monkeypatch.setattr(gemini_provider, "create_token_counter", lambda config: WordCounter())
    provider = make_cloud(FakeGeminiClient()).model(MODEL)

    assert provider.context_size() == 65536 - 4000
    assert provider.count_tokens("three words here") == 3
    assert provider.provider == "gemini" and provider.model == MODEL
    assert provider.check_abstentions is False
    assert make_cloud(FakeGeminiClient(), check_abstentions=True).model(MODEL).check_abstentions is True


# Failures (research.md R4)


@pytest.mark.parametrize(
    ("error", "reason", "words"),
    [
        (gemini_timeout_error(), FailureReason.TIMED_OUT, "it sent nothing for 120 s"),
        (gemini_connection_error(), FailureReason.UNREACHABLE, "it can't be reached"),
        (
            status(gemini_errors.AuthenticationError, 401, code="authentication"),
            FailureReason.KEY_REFUSED,
            "it refused the API key",
        ),
        (
            status(gemini_errors.PermissionDeniedError, 403, code="permission_denied"),
            FailureReason.REJECTED,
            "it rejected the request: permission_denied",
        ),
        (
            status(gemini_errors.NotFoundError, 404, code="model_not_found"),
            FailureReason.UNKNOWN_MODEL,
            "it doesn't know this model",
        ),
        (
            status(gemini_errors.RateLimitError, 429, code="rate_limit_exceeded"),
            FailureReason.RATE_LIMITED,
            "it limited the rate",
        ),
        (
            status(gemini_errors.InternalServerError, 503, code="service_unavailable"),
            FailureReason.OUTAGE,
            "it is down or overloaded (service_unavailable)",
        ),
        (status(gemini_errors.InternalServerError, 500), FailureReason.OUTAGE, "it is down or overloaded (500)"),
        (
            status(gemini_errors.BadRequestError, 400, code="failed_precondition"),
            FailureReason.REJECTED,
            "it rejected the request: failed_precondition",
        ),
        (
            status(gemini_errors.BadRequestError, 400, code="invalid_request"),
            FailureReason.REJECTED,
            "it rejected the request: invalid_request",
        ),
        (status(gemini_errors.BadRequestError, 400), FailureReason.REJECTED, "it rejected the request: 400"),
        # Google's older form, which the real API sent for a bad key (2026-11-30), not the documented 401.
        (
            gemini_rpc_error(gemini_errors.BadRequestError, 400, "INVALID_ARGUMENT", reason="API_KEY_INVALID"),
            FailureReason.KEY_REFUSED,
            "it refused the API key",
        ),
        (
            gemini_rpc_error(gemini_errors.PermissionDeniedError, 403, "PERMISSION_DENIED"),
            FailureReason.REJECTED,
            "it rejected the request: permission_denied",
        ),
        (
            gemini_rpc_error(gemini_errors.RateLimitError, 429, "RESOURCE_EXHAUSTED"),
            FailureReason.RATE_LIMITED,
            "it limited the rate",
        ),
        (
            gemini_rpc_error(gemini_errors.BadRequestError, 400, "INVALID_ARGUMENT"),
            FailureReason.REJECTED,
            "it rejected the request: invalid_argument",
        ),
    ],
)
def test_each_failure_has_its_reason_and_words_and_never_the_key(error, reason, words):
    failure = failure_of(failing(error))

    assert failure.reason == reason
    assert str(failure) == f"{MODEL} (Google) failed: {words}."
    assert KEY not in str(failure) and "A message." not in str(failure)
    assert failure.__cause__ is None and failure.__suppress_context__


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (status(gemini_errors.APIStatusError, 402, code="payment_required"), "payment_required"),
        (status(gemini_errors.RateLimitError, 429, code="quota_exceeded"), "quota_exceeded"),
    ],
)
def test_a_project_that_cant_pay_or_a_spent_quota_is_out_of_credit_and_tried_once(error, code):
    client, waits = failing(error), []

    failure = failure_of(client, waits)

    assert failure.reason == FailureReason.OUT_OF_CREDIT
    assert str(failure) == (
        f"{MODEL} (Google) failed: its account is out of credit or over a spending or usage limit ({code})."
    )
    assert len(client.create_calls) == 1 and waits == []


def test_a_429_whose_code_doesnt_say_is_a_rate_limit():
    client, waits = failing(status(gemini_errors.RateLimitError, 429, code="spend_limit_tier_1")), []

    failure = failure_of(client, waits)

    assert failure.reason == FailureReason.RATE_LIMITED
    assert len(client.create_calls) == 3


@pytest.mark.parametrize("where", ["error event", "step error", "raised"])
def test_a_recitation_is_a_decline_said_in_words_wherever_it_arrives_even_after_text(where):
    reply = {
        "error event": FakeInteraction(text="The passage says, word for word,", error_code="recitation"),
        "step error": FakeInteraction(
            text="The passage says, word for word,", step_error={"code": 3, "details": [{"reason": "RECITATION"}]}
        ),
        "raised": FakeInteraction(
            text="The passage says, word for word,",
            error=status(gemini_errors.BadRequestError, 400, code="recitation"),
            error_after=6,  # the thought step's three events, the output step's start, two words
        ),
    }[where]
    client = FakeGeminiClient([reply])

    with pytest.raises(ModelFailedError) as failure:
        list(make_cloud(client).model(MODEL).stream(MESSAGES, PARAMETERS))

    assert failure.value.reason == FailureReason.DECLINED
    assert str(failure.value) == f"{MODEL} (Google) failed: it declined the request ({RECITED})."
    assert len(client.create_calls) == 1


@pytest.mark.parametrize("code", ["safety", "prohibited_content", "spii", "blocklist", "language", "content_blocked"])
def test_a_block_is_a_decline_with_googles_code(code):
    failure = failure_of(FakeGeminiClient([FakeInteraction(error_code=code)]))

    assert failure.reason == FailureReason.DECLINED
    assert str(failure) == f"{MODEL} (Google) failed: it declined the request ({code})."


@pytest.mark.parametrize(
    ("code", "reason", "words"),
    [
        (13, FailureReason.OUTAGE, "it is down or overloaded (internal)"),
        (14, FailureReason.OUTAGE, "it is down or overloaded (unavailable)"),
        (8, FailureReason.RATE_LIMITED, "it limited the rate"),
        (16, FailureReason.KEY_REFUSED, "it refused the API key"),
        (7, FailureReason.REJECTED, "it rejected the request: permission_denied"),
        (99, FailureReason.REJECTED, "it rejected the request: status 99"),
    ],
)
def test_a_step_error_without_a_reason_is_read_by_its_grpc_code(code, reason, words):
    failure = failure_of(FakeGeminiClient([FakeInteraction(step_error={"code": code, "message": "A message."})]))

    assert failure.reason == reason
    assert str(failure) == f"{MODEL} (Google) failed: {words}."


def test_an_outage_in_a_step_error_before_any_text_is_tried_twice_more():
    unavailable = FakeInteraction(text="", signature=False, step_error={"code": 14})
    client, waits = FakeGeminiClient([unavailable]), []

    failure = failure_of(client, waits)

    assert failure.reason == FailureReason.OUTAGE
    assert len(client.create_calls) == 3 and waits == [2.0, 6.0]


def test_a_recitation_carried_only_by_the_failed_interactions_step_is_a_decline():
    reply = FakeInteraction(
        text="The passage says,", status="failed", final_step_error={"code": 3, "details": [{"reason": "RECITATION"}]}
    )

    failure = failure_of(FakeGeminiClient([reply]))

    assert failure.reason == FailureReason.DECLINED
    assert str(failure) == f"{MODEL} (Google) failed: it declined the request ({RECITED})."


def test_an_outage_carried_only_by_the_failed_interactions_step_is_tried_again():
    failed = FakeInteraction(text="", signature=False, status="failed", final_step_error={"code": 14})
    client, waits = FakeGeminiClient([failed, FakeInteraction(text="Second try [1].")]), []

    _, generation = run(make_cloud(client, waits).model(MODEL))

    assert generation.text.strip() == "Second try [1]."
    assert len(client.create_calls) == 2 and waits == [2.0]


@pytest.mark.parametrize("final", ["failed", "cancelled", "budget_exceeded", "requires_continuation"])
def test_a_stream_that_closes_after_saying_it_ended_is_never_sent_again(final):
    client, waits = FakeGeminiClient([FakeInteraction(text="", status=final, final=False, status_only=True)]), []

    failure = failure_of(client, waits)

    assert (failure.reason, failure.detail) == (FailureReason.REJECTED, final)
    assert len(client.create_calls) == 1 and waits == []


def test_a_stream_that_closes_after_saying_it_completed_is_an_answer():
    reply = FakeInteraction(text="A whole answer [1].", status="completed", final=False, status_only=True)

    _, generation = run(make_cloud(FakeGeminiClient([reply])).model(MODEL))

    assert generation.text.strip() == "A whole answer [1]."


def test_a_cancelled_event_the_sdk_cant_parse_ends_the_request_without_sending_it_again():
    client, waits = FakeGeminiClient([FakeInteraction(text="", final=False, cancelled=True)]), []

    failure = failure_of(client, waits)

    assert (failure.reason, failure.detail) == (FailureReason.REJECTED, "cancelled")
    assert len(client.create_calls) == 1 and waits == []


@pytest.mark.parametrize(
    ("reply", "reason", "calls"),
    [
        (FakeInteraction(text="", signature=False, error_code="resource_exhausted"), FailureReason.RATE_LIMITED, 3),
        (FakeInteraction(text="", signature=False, error_code="unauthenticated"), FailureReason.KEY_REFUSED, 1),
        (
            FakeInteraction(
                text="", signature=False, step_error={"code": 3, "details": [{"reason": "API_KEY_INVALID"}]}
            ),
            FailureReason.KEY_REFUSED,
            1,
        ),
    ],
    ids=["resource_exhausted", "unauthenticated", "API_KEY_INVALID reason"],
)
def test_googles_older_names_without_an_http_status_are_read_as_their_http_kin(reply, reason, calls):
    client, waits = FakeGeminiClient([reply]), []

    failure = failure_of(client, waits)

    assert failure.reason == reason
    assert len(client.create_calls) == calls


def test_a_failed_attempts_thinking_goes_with_its_text():
    reply = FakeInteraction(text="Half an answer", thinking="Private reasoning.", error_code="recitation")
    client = FakeGeminiClient([reply])
    events = []

    with pytest.raises(ModelFailedError):
        for event in make_cloud(client).model(MODEL).stream(MESSAGES, PARAMETERS):
            events.append(event)

    assert all(isinstance(event, TextDelta) for event in events)
    assert "Private" not in "".join(event.text for event in events)


@pytest.mark.parametrize(
    "error",
    [
        status(gemini_errors.RateLimitError, 429, code="rate_limit_exceeded"),
        status(gemini_errors.InternalServerError, 503, code="service_unavailable"),
        gemini_connection_error(),
    ],
)
def test_a_rate_limit_an_overload_or_a_lost_connection_is_tried_twice_more(error):
    client, waits = failing(error), []

    failure_of(client, waits)

    assert len(client.create_calls) == 3 and waits == [2.0, 6.0]


@pytest.mark.parametrize(("retry_after", "wait"), [("3", 3.0), ("30", 2.0)])
def test_a_short_retry_after_is_waited_and_a_long_one_is_not(retry_after, wait):
    error = status(gemini_errors.RateLimitError, 429, code="rate_limit_exceeded", headers={"retry-after": retry_after})
    client, waits = failing(error), []

    failure_of(client, waits)

    assert waits[0] == wait


def test_a_timeout_is_never_tried_again():
    client, waits = failing(gemini_timeout_error()), []

    failure = failure_of(client, waits)

    assert failure.reason == FailureReason.TIMED_OUT
    assert len(client.create_calls) == 1 and waits == []


def test_nothing_is_tried_again_once_text_has_arrived():
    error = status(gemini_errors.InternalServerError, 503, code="service_unavailable")
    client, waits = failing(error, error_after=5), []

    with pytest.raises(ModelFailedError):
        list(make_cloud(client, waits).model(MODEL).stream(MESSAGES, PARAMETERS))

    assert len(client.create_calls) == 1 and waits == []


def test_a_retry_that_succeeds_answers():
    error = status(gemini_errors.RateLimitError, 429, code="rate_limit_exceeded")
    client = FakeGeminiClient([FakeInteraction(error=error), FakeInteraction(text="Second try [1].")])

    _, generation = run(make_cloud(client).model(MODEL))

    assert generation.text.strip() == "Second try [1]."
    assert len(client.create_calls) == 2


def test_no_failure_carries_googles_message_or_body_or_the_key(logged):
    error = status(gemini_errors.AuthenticationError, 401, code="authentication", message=f"Bad key {KEY}")

    failure = failure_of(failing(error))

    assert KEY not in str(failure) and "Bad key" not in str(failure)
    assert failure.__cause__ is None and failure.__suppress_context__
    assert KEY not in str(logged)


# The check (research.md R9)


def test_the_check_reads_each_model_once_and_runs_no_inference():
    client = FakeGeminiClient(models={"gemini-a": gemini_model("gemini-a"), "gemini-b": gemini_model("gemini-b")})

    rows = make_cloud(client).check(["gemini-a", "gemini-b"])

    assert rows == [
        ProviderCheck("gemini gemini-a", True, "Display gemini-a, 1048576 tokens in"),
        ProviderCheck("gemini gemini-b", True, "Display gemini-b, 1048576 tokens in"),
    ]
    assert client.get_calls == ["gemini-a", "gemini-b"] and client.create_calls == []


@pytest.mark.parametrize(
    ("info", "words"),
    [
        (gemini_model("gemini-a", thinking=False), "Google describes it as not thinking, which the profile needs"),
        (gemini_model("gemini-a", supported_actions=("embedContent",)), "Google describes it as not generating text"),
        (
            gemini_model("gemini-a", input_token_limit=32768),
            "its input limit, 32768 tokens, is below the profile's window, 65536",
        ),
        (gemini_models_error(404, "NOT_FOUND"), "Google doesn't know this model"),
        (gemini_models_error(403, "PERMISSION_DENIED"), "Google rejected the request: PERMISSION_DENIED"),
        (
            gemini_models_error(400, "FAILED_PRECONDITION"),
            "Google rejected the request: FAILED_PRECONDITION",
        ),
    ],
)
def test_a_model_the_profile_cant_serve_unknown_or_rejected_fails_its_own_row_and_the_check_goes_on(info, words):
    client = FakeGeminiClient(models={"gemini-a": info, "gemini-b": gemini_model("gemini-b")})

    rows = make_cloud(client).check(["gemini-a", "gemini-b"])

    assert rows == [
        ProviderCheck("gemini gemini-a", False, words),
        ProviderCheck("gemini gemini-b", True, "Display gemini-b, 1048576 tokens in"),
    ]


def test_a_description_that_says_nothing_of_thinking_or_actions_passes():
    info = gemini_model("gemini-a", supported_actions=None, thinking=None)

    [row] = make_cloud(FakeGeminiClient(models={"gemini-a": info})).check(["gemini-a"])

    assert row.ok


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (gemini_models_error(400, "INVALID_ARGUMENT", reason="API_KEY_INVALID"), "Google refused the API key"),
        (gemini_models_error(401, "UNAUTHENTICATED"), "Google refused the API key"),
    ],
)
def test_a_refused_key_in_either_form_is_one_failing_row_and_ends_the_check(error, words):
    client = FakeGeminiClient(models={"gemini-a": error, "gemini-b": gemini_model("gemini-b")})

    rows = make_cloud(client).check(["gemini-a", "gemini-b"])

    assert rows == [ProviderCheck("gemini", False, words)]
    assert client.get_calls == ["gemini-a"]


@pytest.mark.parametrize(
    ("kind", "words"),
    [("timeout", "Google sent nothing for 120 s"), ("unreachable", "Google can't be reached")],
)
def test_google_out_of_reach_or_silent_is_one_failing_row_after_one_request(kind, words):
    import httpx2

    request = httpx2.Request("GET", "https://generativelanguage.googleapis.com/v1beta/models/gemini-a")
    raised = {
        "timeout": httpx2.ReadTimeout("timed out", request=request),
        "unreachable": httpx2.ConnectError("refused", request=request),
    }[kind]
    client = FakeGeminiClient(models={"gemini-a": raised, "gemini-b": gemini_model("gemini-b")})

    rows = make_cloud(client).check(["gemini-a", "gemini-b"])

    assert rows == [ProviderCheck("gemini", False, words)]
    assert client.get_calls == ["gemini-a"]


def test_a_reply_that_isnt_googles_json_is_one_failing_row_and_ends_the_check():
    """A proxy's or a captive portal's page, which the SDK can't read (research.md R9)."""
    from google.genai import errors as genai_errors

    page = genai_errors.UnknownApiResponseError("Failed to parse response as JSON. Raw response: <html>")
    client = FakeGeminiClient(models={"gemini-a": page, "gemini-b": gemini_model("gemini-b")})

    rows = make_cloud(client).check(["gemini-a", "gemini-b"])

    assert rows == [ProviderCheck("gemini", False, "Google can't be reached")]
    assert "html" not in rows[0].detail and client.get_calls == ["gemini-a"]


def test_the_checks_row_never_shows_googles_message():
    error = gemini_models_error(400, "INVALID_ARGUMENT", reason="API_KEY_INVALID", message=f"Key {KEY} is bad")

    [row] = make_cloud(FakeGeminiClient(models={"gemini-a": error})).check(["gemini-a"])

    assert KEY not in row.detail and "bad" not in row.detail

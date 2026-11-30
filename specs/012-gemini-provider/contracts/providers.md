# Contract: the Gemini provider

The new module, `app/generation/gemini_provider.py`, behind 008's `CloudProvider` and
`LLMProvider` interfaces, and what the user sees of it. Nothing else in `app/` changes but its
registration in `app/container.py` (research.md R5, R7).

## `app/generation/gemini_provider.py`

```python
GEMINI_ADDRESS = "https://generativelanguage.googleapis.com/"
GEMINI_API_VERSION = "v1beta"


class GeminiCloud:
    """Google's Gemini models, sharing one client and the provider's profile."""

    name = "gemini"
    label = "Google"
    # Google's thinking levels; its profile must name one, or each model would think at its default.
    efforts = frozenset({"minimal", "low", "medium", "high", "xhigh"})

    def __init__(
        self,
        credentials: ProviderCredentials,
        profile: CloudProfile,
        client_factory: Callable[..., Any] | None = None,   # genai.Client by default
        sleep: Callable[[float], None] | None = None,       # time.sleep by default
    ) -> None: ...

    def model(self, name: str) -> "GeminiLLMProvider": ...       # contacts nothing
    def check(self, models: Sequence[str]) -> list[ProviderCheck]: ...


class GeminiLLMProvider:
    """One Gemini model. Every failure of its own raises ModelFailedError, never the SDK's errors."""

    provider = "gemini"

    model: str
    check_abstentions: bool                          # the profile's

    def context_size(self) -> int: ...               # context_size - reasoning_tokens
    def count_tokens(self, text: str) -> int: ...    # the profile's tokenizer
    def stream(self, messages, parameters) -> Iterator[TextDelta | Generation]: ...
    def generate(self, messages, parameters) -> Generation: ...   # the stream, read to its end
```

### The client (research.md R8)

Built once by `GeminiCloud`, from the credentials, contacting nothing:

| Argument | Value | Pins |
| -------- | ----- | ---- |
| `vertexai` | `False` | `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE` |
| `api_key` | the key, from `SecretStr` | `GOOGLE_API_KEY`, `GEMINI_API_KEY` |
| `debug_config` | `DebugConfig(client_mode=None, replays_directory=None, replay_id=None)` | `GOOGLE_GENAI_CLIENT_MODE`, `GOOGLE_GENAI_REPLAYS_DIRECTORY`, `GOOGLE_GENAI_REPLAY_ID` |
| `http_options.base_url` | `GEMINI_ADDRESS` | `GOOGLE_GEMINI_BASE_URL` |
| `http_options.api_version` | `GEMINI_API_VERSION` | `GOOGLE_GENAI_API_VERSION` |
| `http_options.timeout` | `request_timeout_seconds × 1000` | |
| `http_options.retry_options` | `HttpRetryOptions(attempts=1)` | the SDK's own retries |

The key travels in the `x-goog-api-key` header that the SDK sets, never in an address. A unit test
builds the client with every variable in the "Pins" column set in the environment, and checks
each argument.

### The request (research.md R2)

`client.interactions.create(**request, automatic_continuation=False)`, where `request` is exactly:

```python
{
    "model": self.model,
    "system_instruction": "\n\n".join(m.content for m in messages if m.role == "system"),  # omitted when empty
    "input": [
        {"type": "user_input", "content": [{"type": "text", "text": m.content}]}       # role "user"
        | {"type": "model_output", "content": [{"type": "text", "text": m.content}]}   # role "assistant"
        for m in messages if m.role != "system"
    ],
    "generation_config": {
        "max_output_tokens": parameters.max_tokens + profile.reasoning_tokens,
        "thinking_level": profile.reasoning,
        "thinking_summaries": "auto",
    },
    "store": False,
    "stream": True,
}
```

No other key. A unit test compares the whole dictionary, so that a tool, a sampling or safety
setting, a label, a service tier, background mode or a reference to an earlier interaction can't
be added without changing it (FR-012, SC-005).

### The stream (research.md R3)

| Event | Effect |
| ----- | ------ |
| `interaction.created`, `interaction.status_update` | status, usage and model kept |
| `step.start` | the step's type kept |
| `step.delta`, `text`, in a `model_output` step | `yield TextDelta(text)`; the first sets the time to first token |
| `step.delta`, `thought_summary` | appended to the reasoning |
| `step.delta`, `thought_signature` | dropped |
| `step.delta`, any other (a text annotation, a tool's) | ignored, neither shown nor recorded |
| `step.stop` | its usage kept |
| `interaction.completed` | the end: the final status, usage and model |
| `error` | the end: a failure by its code |

Then one `Generation(text, reasoning, stats, thinking_summarized=True)`, or `ModelFailedError`:

| Final status | Outcome |
| ------------ | ------- |
| `completed`, text | answer, `finish_reason="stop"` |
| `incomplete`, text | answer, finish reason by length |
| `completed` or `incomplete`, no text | `NO_ANSWER` |
| `failed`, or a step with an `error` | by the error's code, even after text |
| `requires_continuation`, `budget_exceeded`, `cancelled`, other | `REJECTED`, the status as detail |
| `failed`, its error only on the completed interaction's steps | by that error's code |
| no final event, after a status update naming a final status | that status's outcome, never sent again |
| `interaction.cancelled`, unparsed by the SDK (`UNKNOWN`) | `REJECTED`, `cancelled`, never sent again |
| no final event, nothing saying it ended | `UNREACHABLE`, tried again |

`GenerationStats`: `model` as Google reports it (the allowed name when it reports none),
`prompt_tokens = usage.total_input_tokens`, `completion_tokens = usage.total_tokens −
usage.total_input_tokens − (usage.total_tool_use_tokens or 0)` when Google reports `total_tokens`,
and `usage.total_output_tokens + usage.total_thought_tokens` when it doesn't, so that the
reasoning's tokens are counted once either way; the app's timings, `load_seconds` and
`prompt_seconds` `None`.

A failure yields no `Generation`, so the attempt's reasoning is dropped with its text. The reply
check, when the profile turns it on, is `generate()`, so its request is built by the same rules.

### Failures (research.md R4)

| From Google | `FailureReason` | detail | tried again |
| ----------- | --------------- | ------ | ----------- |
| the client's timeout | `TIMED_OUT` | `"120 s"` | never |
| a connection error | `UNREACHABLE` | | twice |
| 401 `authentication`, as documented; a 400 whose reason is `API_KEY_INVALID`, in Google's older form, as the real API sends a bad key | `KEY_REFUSED` | | never |
| 403 `permission_denied` | `REJECTED` | `permission_denied` | never |
| 402 `payment_required` | `OUT_OF_CREDIT` | `payment_required` | never |
| 429 `quota_exceeded` | `OUT_OF_CREDIT` | `quota_exceeded` | never |
| 429, any other code | `RATE_LIMITED` | the code | twice |
| 404 `model_not_found`, `not_found` | `UNKNOWN_MODEL` | | never |
| 5xx | `OUTAGE` | the code | twice |
| `recitation` | `DECLINED` | `its reply repeated its source too closely` | never |
| `safety`, `prohibited_content`, `spii`, `blocklist`, `language`, `content_blocked` | `DECLINED` | the code | never |
| any other | `REJECTED` | the code, or the HTTP status | never |

"Twice" is 009's rule, from `app/generation/cloud.py`, unchanged: before anything has streamed,
after 2 then 6 seconds, or a shorter `retry-after` from the error response's headers. A recitation
or a block counts wherever it arrives: an `error` event, a failed interaction's errors, or a
step's `error`. The error is raised `from None`, and neither Google's message nor the SDK error's
string, which holds the response body, reaches a message or a log: only the HTTP status and
Google's code or reason.

### The check (research.md R9)

`client.models.get(model=name)` for each allowed model, in order:

| Outcome | Row |
| ------- | --- |
| found, and Google's description doesn't rule it out | `gemini <model>` ok: `<display name>, <input limit> tokens in` |
| `thinking` is `False` | `gemini <model>` fails: "Google describes it as not thinking, which the profile needs" |
| `supported_actions` given, no `generateContent` | `gemini <model>` fails: "Google describes it as not generating text" |
| `input_token_limit` below the whole `context_size` | `gemini <model>` fails: "its input limit, <n> tokens, is below the profile's window, <m>" |
| an unknown model | `gemini <model>` fails: "Google doesn't know the model", and the check goes on |
| a rejection (403, a region Google doesn't serve, any other) | `gemini <model>` fails: "Google rejected the request: <code>", and the check goes on |
| a refused key (400 `API_KEY_INVALID`, 401), Google unreachable, a reply that isn't Google's JSON, or no description within the profile's timeout | one row, `gemini`, fails ("Google refused the API key", whichever form), and the check ends, having waited the timeout once at most |

## `app/container.py`

```python
CLOUD_PROVIDERS: dict[str, type[CloudProvider]] = {
    "anthropic": AnthropicCloud,
    "openai": OpenAICloud,
    "gemini": GeminiCloud,
}
```

## What the user sees

The interfaces word Google's models and failures with 008's code, through the label and
`FailureReason.describe()`, as they do for the other providers:

| Where | Text |
| --- | --- |
| choice, fallbacks | `gemini-4-neon (Google)` |
| Chat tab's notice, Google alone | "The question and the passages found go to Google: gemini-4-neon. If it fails, gpt-oss:20b answers, locally." |
| Chat tab's notice, a mixed sequence | "The question and the passages found go to Google: gemini-4-neon, then Anthropic: claude-sonnet-5-5. If they fail, gpt-oss:20b answers, locally." |
| Summarization tab's notice | "The chapter's text goes to Google: gemini-4-hydrogen. If it fails, gpt-oss:20b summarizes it, locally." |
| status, then a recitation | "Found 5 passages. Asking gemini-4-neon (Google)…", then "⚠️ gemini-4-neon (Google) failed: it declined the request (its reply repeated its source too closely). Asking gpt-oss:20b…" |
| an exhausted quota | "⚠️ gemini-4-carbon (Google) failed: its account is out of credit or over a spending or usage limit (quota_exceeded)." |
| `ask --model` on standard error | the notice, before anything is sent |
| Chat tab, answered | "Answered by gemini-4-neon (Google) in **3.1 s** · …" |
| Research tab | the reasoning under "A summary of the reasoning, as Google returns it", or "None came back." |
| `doctor` | `[ ok ] gemini gemini-4-neon  Gemini 4 Neon, 1048576 tokens in` |
| `reindex-all` | "Kept as they were, written by a cloud model: book_001, chapter_04 (gemini-4-neon, Google)" |
| the downloaded summary's note | the model and Google, as 011 words it |

The wording is 008's (`specs/008-cloud-llm-providers/contracts/interface.md`,
`app/interface/formatting.py`), with Google's label; no word is new outside the provider's details.
The unit tests check it through the label.

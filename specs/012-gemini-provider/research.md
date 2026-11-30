# Research: Gemini models for chat and summaries, opt-in

The decisions behind `plan.md`, each with what was chosen, why, and what else was weighed. The
sources are Google's own pages, read on 2026-11-28 (the models, thinking, safety, rate limits,
pricing, the Interactions API and its errors, at `ai.google.dev/gemini-api/docs/`), and the source
of Google's SDK for Python, `google-genai` 3.6.1, the version `uv add` would lock today, read in
the session's scratch directory, not installed in the project. What Google doesn't document is
marked as such, with how the provider handles it and how the checks on the real models settle it
(`quickstart.md` § 2).

Spec 009 is the model for most of this: where a decision is 009's unchanged, it says so, and only
what Gemini changes is argued.

## R1. Which of Google's APIs: the Interactions API, streamed

**Decision**: The provider calls the Gemini API's Interactions API (`client.interactions.create`),
streamed, through Google's SDK, `google-genai`, added as a direct dependency. The doctor's check
reads the Models API (`client.models.get`), which runs no model.

**Rationale**:
- **Google steers new work to it.** Its pages call the Interactions API "our new interface", and
  the older `generateContent` "legacy", though "fully supported". OpenAI's Responses API was chosen
  in 009 for the same reason, and for the reasoning summary, which both of Google's APIs return.
- **Its errors say what the spec has to tell apart**, by a code of their own, where
  `generateContent`'s come as gRPC statuses whose meaning hides in their details: `authentication`
  (401) for a missing or invalid key, where `generateContent` answers an invalid key with a 400
  `INVALID_ARGUMENT` and the reason `API_KEY_INVALID`; `payment_required` (402) for a prepaid
  balance used up; `rate_limit_exceeded` against `quota_exceeded` (both 429), which
  `generateContent` sends alike as `RESOURCE_EXHAUSTED`, apart only in a `QuotaFailure` detail;
  `model_not_found` (404); and "generation blocked" codes, `recitation` among them (R4).
- **Its request names every setting the spec needs**: `system_instruction`, `store`, and in
  `generation_config` the `thinking_level`, `thinking_summaries` and `max_output_tokens` (R2).

**What it costs**:
- **It stores by default.** An interaction is kept for 55 days on a project with billing, one day
  on the free tier, so that a later one can continue it, unless the request sends `store: false`.
  The provider always sends it, and a unit test holds every request to it (R2, FR-012).
- **Its client retries on its own.** The SDK's Interactions client, unlike its `generateContent`
  path, tries a failed request again up to four times, within 30 seconds, unless the client's
  retry options say one attempt (`_gaos/google_genai.py`, `_translate_retry_config`). The client
  is built with one attempt (R8).
- **It continues on its own.** A stream that the server ends with `requires_continuation` is sent
  again by the SDK with a continuation token, re-billing its input on each hop, unless
  `automatic_continuation=False`. The provider passes it, so that a request is one request and the
  profile's timeout bounds it (R2, R3).
- **Its SDK code is newer**: generated (`google/genai/_gaos/`), with its own error classes. The
  unit tests' fakes are built from the SDK's own types, as 009's were from OpenAI's, so a release
  that changes what the provider reads fails `make test` when `make update` brings it (R10).

**Alternatives considered**:
- **`generateContent`, streamed** (`models.generate_content_stream`): mature, stores nothing for
  later requests by design, and its client doesn't retry by default. Rejected: Google calls it
  legacy, its errors would need their gRPC details parsed to tell a quota from a rate limit and an
  invalid key from a bad request, and its client's timeout sends Google an `X-Server-Timeout`
  header, a deadline on the whole request, which would cut a long summary after 120 seconds of
  generation rather than of silence (`_api_client.py`, `populate_server_timeout_header`). The
  Interactions client sends no such header: its timeout is httpx's, between bytes.
- **The Gemini API's OpenAI-compatible endpoint**, through OpenAI's provider with another address:
  ruled out by the spec (FR-016). It would also hide Google's error codes, and the reasoning
  summary, behind OpenAI's shapes.
- **REST by hand, over httpx**: no SDK to trust or update, but every type, error and stream event
  written and kept by the app. Rejected: the other two providers use their SDKs, and the SDK's
  types are what the fakes are built from.

## R2. What a request carries

**Decision**: Each request sends exactly:

| Argument | Value | Why |
| -------- | ----- | --- |
| `model` | the allowed name | |
| `system_instruction` | the prompt's system messages, joined by a blank line | as Claude's provider sends them |
| `input` | the other messages, in order: `user` as a `user_input` step, `assistant` as a `model_output` step, each one text content | the prompt's roles and text, as written (FR-008) |
| `generation_config.max_output_tokens` | the task's `max_tokens` + `reasoning_tokens` | reasoning counts against it, as for Claude and OpenAI |
| `generation_config.thinking_level` | the profile's `reasoning` | one level for every model (Clarifications) |
| `generation_config.thinking_summaries` | `"auto"` | the summary the Research tab shows |
| `store` | `false` | nothing kept for later requests (FR-012) |
| `stream` | `true` | FR-010 |
| `automatic_continuation` | `False` (the SDK's argument, not sent) | one request, bounded by the timeout (R1) |

And nothing else: no `temperature`, `top_p` or `seed` (no sampling setting, FR-012, so
`config/generation.yaml`'s temperature doesn't apply, as for the other providers); no `tools`,
`tool_choice` or `environment`, so the reply comes from the passages only; no `safety_settings`, so
Google's defaults apply, which are off for Gemini 2.5 and later in every category a request can
set; no
`labels`, `service_tier`, `background`, `previous_interaction_id`, `continuation_token`,
`cached_content`, `response_format`, `response_mime_type` or `webhook_config`.

Today every prompt is one system message and one user message (`app/generation/prompts.py`), so a
request carries one `system_instruction` and one `user_input` step. The mapping of `assistant`
messages is there so that a prompt that grows a turn is still sent as written.

**Rationale**: 009's R2, for Google's names. A prompt too long isn't cut by Google: it is refused
(`invalid_request`), so nothing like OpenAI's `truncation: disabled` is needed; the window still
caps every request before it is sent (FR-011).

**Alternatives considered**: `input` as one string, the user message alone: the same today, but it
would drop an `assistant` turn without a word. `thinking_summaries: "none"`: the Research tab would
lose the reasoning the spec asks it to show (FR-019).

## R3. Reading the stream

**Decision**: The provider reads the SDK's server events, in order:

| Event | What the provider does |
| ----- | ---------------------- |
| `interaction.created`, `interaction.status_update` | keeps the latest status, usage and model; marks that something arrived (silence, R4) |
| `step.start` | notes the step's type: `thought`, `model_output`, or another |
| `step.delta` with a `text` delta, in a `model_output` step | yields it as a `TextDelta`; the first one sets the time to first token |
| `step.delta` with a `thought_summary` delta | appends its text to the reasoning; it can set the time to first token too, as OpenAI's summary deltas do |
| `step.delta` with a `thought_signature` delta | dropped: neither shown, logged nor recorded (FR-015) |
| `step.delta` of any other kind (an annotation, a tool's) | ignored, neither shown nor recorded: no tool is enabled, so none is expected (spec, Assumptions) |
| `step.stop` | keeps its usage when it carries one |
| `interaction.completed` | the end: its interaction holds the final status, usage and model |
| `error` | the end, as a failure, by its code (R4) |

The answer is the text deltas joined. Its stats, in 008's `GenerationStats`:
- **model**: the interaction's `model`, as Google reports it; the allowed name when it reports
  none.
- **prompt tokens**: `usage.total_input_tokens`.
- **completion tokens**: the reply's and the reasoning's, each counted once (FR-019). Whether
  `usage.total_output_tokens` already includes `usage.total_thought_tokens` isn't documented, so
  the provider doesn't add them blindly: when Google reports `total_tokens`, the completion is
  `total_tokens − total_input_tokens − total_tool_use_tokens` (the last absent, so zero, with no
  tool), which counts the reasoning once whichever way the output is counted; when it doesn't,
  `total_output_tokens + total_thought_tokens`. The integration run prints all four, and
  `docs/decisions.md` records which held (`quickstart.md` § 2).
- **timings**: time to first token, generation and total time, measured by the app; model loading
  and prompt processing unavailable (`None`), as for the other providers.
- **finish reason**: `stop` for `completed`, the app's "by length" for `incomplete` with text.

The final status decides, after the stream ends:

| Final status | Outcome |
| ------------ | ------- |
| `completed`, with text | an answer |
| `completed`, without text | `NO_ANSWER` |
| `incomplete`, with text | an answer, cut by its token limit |
| `incomplete`, without text | `NO_ANSWER`, such as a reply that spent its limit on reasoning |
| `failed` | by the code of a step's error, on the step's start or on the completed interaction's steps (R4); `REJECTED`, `failed`, without one |
| `requires_continuation`, `budget_exceeded`, `cancelled`, any other | `REJECTED`, with the status as its detail (FR-014's "any other reason") |
| no final event, after a status update that names one of the statuses above | that status's outcome: the interaction ended, and is never sent again |
| an `interaction.cancelled` event, which the SDK has no type for and hands over as `UNKNOWN`, its raw type kept | `REJECTED`, `cancelled`, never sent again |
| no final event, and no status that ended it | `UNREACHABLE`, as for OpenAI, tried again |

A `model_output` step that carries an `error` (a `Status`) fails the request by that error's code,
even when text had arrived, which the services then withdraw (FR-014). A `Status` names its reason
in its details, or else only a gRPC number, read by its name: 13 `internal` and 14 `unavailable`
are outages, tried again, 8 `resource_exhausted` a rate limit, 16 `unauthenticated` a refused key,
and a number without a name a rejection with it. A failed attempt yields no
`Generation`, so its reasoning, held until the end, is dropped with its text: the Research tab
shows the reasoning of the model that answered, as for the other providers.

The reply check (`check_abstentions`), when the profile turns it on, is the provider's own
`generate()`, so it sends a request built by the same rules (R2): not stored, no tool.

**What isn't documented**: where a recitation lands, as an `error` event, as a failed interaction's
`errors`, or as a step's `error`; and whether `incomplete` is the status of a reply cut by its
limit. The provider reads all three places for an error, and treats `incomplete` as above. The
integration tests' cases and the probe on `book_001` record what each model sent
(`quickstart.md` § 2, § 7), and `docs/decisions.md` says it.

**Alternatives considered**: the SDK's non-streamed `create`, then the text: it would stream
nothing (FR-010). Reading `interaction.output_text` from the final event: it would hold the text
only at the end, and a stream cut before it would lose what was shown.

## R4. Failures, and how each is said

**Decision**: Every error is mapped by Google's code first, then by the HTTP status, and never by
Google's message, which is neither shown nor logged (FR-004). The SDK's error classes, whose
string holds the whole response body, are never formatted, and the provider raises
`ModelFailedError` from `None`, as 009's does.

| Google's code (status) | Reason | Detail shown | Tried again |
| ---------------------- | ------ | ------------ | ----------- |
| the client's timeout | `TIMED_OUT` | the profile's seconds | never |
| a connection error | `UNREACHABLE` | | twice |
| `authentication` (401), as documented; a 400 with the reason `API_KEY_INVALID`, in Google's older error form, which the real API sent for a bad key (2026-11-30) | `KEY_REFUSED` | | never |
| `permission_denied` (403) | `REJECTED` | `permission_denied` | never |
| `payment_required` (402) | `OUT_OF_CREDIT` | `payment_required` | never |
| `quota_exceeded` (429) | `OUT_OF_CREDIT` | `quota_exceeded` | never |
| `rate_limit_exceeded`, `too_many_requests`, any other 429 | `RATE_LIMITED` | the code | twice |
| `model_not_found`, `not_found` (404) | `UNKNOWN_MODEL` | | never |
| `api_error` (500), `service_unavailable` (503), `deadline_exceeded` (504), any 5xx | `OUTAGE` | the code | twice |
| `recitation` | `DECLINED` | "its reply repeated its source too closely" | never |
| `safety`, `prohibited_content`, `spii`, `blocklist`, `language`, `content_blocked` | `DECLINED` | the code | never |
| `failed_precondition` (400), such as a region the API doesn't serve or billing disabled | `REJECTED` | the code | never |
| `invalid_request`, `parameter_unknown` (400), any other | `REJECTED` | the code, or the status | never |

- **A 403 is a rejection, as OpenAI's is.** Google's 403 is `permission_denied`: the key lacks
  permission, the project is restricted, needs verification or billing changes, or the key was
  reported as leaked and blocked. Most of these are the key's or its project's, but Google doesn't
  say that none is a model's, and 009 made only an authentication error a refused key. So a 403 is
  `REJECTED` with Google's code: the request moves on, and the check fails that model's row and
  goes on, so a per-model 403 can't end it early; a project-wide one fails every row with the same
  code (spec, Corrections from the requirements checklist). The README says what the code means
  and where in Google AI Studio to look.
- **The words** come from 008's reasons: "gemini-4-neon (Google) failed: it declined the request
  (its reply repeated its source too closely)." That names the recitation in words (FR-014), with
  no new reason.
- **The waits** are 009's, from `app/generation/cloud.py`, before anything has streamed: the
  error response's `retry-after` header, when Google sends one and it is shorter than 10 seconds,
  else 2 then 6 seconds. The Interactions API's error body holds a code and a message only, so
  there is no other suggested delay to read; the shared rule applies as it is (FR-014).
- **A quota that Google's code doesn't tell apart** is a 429 with another code, or none: a rate
  limit, tried twice (spec, Edge Cases). Google's spend-based limit, per usage tier over ten
  minutes, also comes as a 429, its code undocumented: when it is `quota_exceeded`, or a code that
  names a spend limit, it is out of credit; otherwise a rate limit, which costs two short waits
  before the next model. The real models' wrong-key and limit checks record what Google sent.
- **Silence**: the client's timeout is httpx's, applied between bytes, so a stream that keeps
  sending events never times out, and one that sends nothing for the profile's 120 seconds does,
  once.
- **In a stream**: an `error` event, a failed interaction's first error, or a step's error, is
  mapped by its code as above, even after text; the services withdraw what was shown.
- **The check's errors** come from the Models API, through the SDK's `google.genai.errors`
  (`APIError`, with `code`, the HTTP status, and `status`, Google's gRPC name): 400 with the
  reason `API_KEY_INVALID`, and 401, are a refused key; 403 a rejection with its status, on that
  model's row; 404 an unknown model; 429 a rate limit; 5xx an outage; any other a rejection with
  the status name. The check isn't tried again, as 009's isn't. Only the code, the status and the
  reason are read from the error: `APIError`'s text holds the whole body, and is never formatted.

**What isn't documented**: the exact code of each case in a stream, the spend limit's code, and
whether a 403 can be per model. The provider maps the documented codes, falls back on the HTTP
status, and `docs/decisions.md` records what the real models and the wrong-key checks showed
(`quickstart.md` § 2, § 4).

## R5. No new reason, and no shared change

**Decision**: Gemini needs nothing from the structure that 008 built and 009 extended:
- `CloudProfile.reasoning` already takes every name Gemini uses: `minimal`, `low`, `medium`,
  `high` and `xhigh` are among OpenAI's.
- The factory's startup rules (efforts per kind, a name offered twice or equal to the local
  model's) are written for any kind.
- `FailureReason` has every reason R4 needs: the recitation is a decline with words of its own, an
  exhausted prepaid balance or quota is out of credit.
- `retry_wait` reads the `retry-after` header of any provider's error response.

So `app/config/settings.py`, `app/generation/base.py`, `app/generation/cloud.py` and
`app/generation/factory.py` don't change, nor do the services, the tabs or the commands
(FR-022, SC-012). The change is a new module, its registration, its profile, its two settings in
Compose, and the dependency.

**Alternatives considered**: a `RECITED` reason of its own, with its own words: clearer in the
logs, but a shared change that names what one provider does, which FR-022 asks to avoid when a
detail can say it. A `PERMISSION_DENIED` reason: the same.

## R6. The profile

**Decision**: `cloud_profiles.gemini`:

| Setting | Value | Why |
| ------- | ----- | --- |
| `tokenizer` | `tiktoken`, `o200k_base` | Gemini's tokenizer, a SentencePiece vocabulary that Gemma's models share, isn't shipped: Gemma's needs a Hugging Face login (`config/models.yaml`), and the SDK's `local_tokenizer` downloads it at run time and needs `sentencepiece`. An approximation, as Claude's is, measured by SC-010 |
| `context_size` | `65536` | as for Claude and OpenAI: a cap on what one request sends and costs, far below Gemini 4's window of 1,048,576 tokens, input and output together |
| `reasoning` | `low` | a level that all four allowed models take (`low`, `medium`, `high`; none takes `minimal`); the tasks read passages and write a short answer or a summary; the other profiles' level |
| `reasoning_tokens` | `4000` | as for the others; raised if a reply runs out during its reasoning |
| `check_abstentions` | `false` | planned off, since a check costs a call per answer; turned on if a model abstains in words on the integration tests' cases |
| `request_timeout_seconds` | `120` | the owner's bound for the others |

The kind's `efforts` are `{"minimal", "low", "medium", "high", "xhigh"}`, Google's thinking levels
in the SDK (`ThinkingLevel`), without `None`: a profile without a level would let each model think
at its default, `medium` or `high` (FR-003). A level that one allowed model doesn't take, such as
`minimal` for the Gemini 4 models, isn't caught at startup, since the levels each model takes
aren't in its description: the first request finds out, as rejected, and the README says so.

Each value stays while the checks on the real models pass, by 009's rules: a case that a higher
level passes raises the level; a reply that stops at its limit without text doubles
`reasoning_tokens`; an abstention in words turns `check_abstentions` on; and the largest token
ratio goes into the profile's comments, with what the window caps in Google's tokens when it is
above 1.11 (SC-010).

## R7. Registration, settings and order

**Decision**: `CLOUD_PROVIDERS` in `app/container.py` gains `"gemini": GeminiCloud`, after
`"openai"`. The kind's `name` is `gemini`, which keys `cloud_profiles.gemini` and prefixes
`GEMINI_API_KEY` and `GEMINI_MODELS`, read by 008's `read_provider_credentials` as the others'
are. Its `label` is "Google", which the interface shows: "gemini-4-neon (Google)", "sent to
Google". Registration order is the choice's order (FR-007): local, Anthropic, OpenAI, Google.
`docker-compose.yml` passes both settings to the app container, `${GEMINI_API_KEY:-}` and
`${GEMINI_MODELS:-}`, and `devtools/.env.sample` lists them, empty, explained.

`tests/unit/test_container.py` takes `gemini` as its example of a profile naming a provider that
the app doesn't implement; it takes another name, `mistral`.

## R8. The client, and the environment

**Decision**: One client per kind, built once, from the credentials, contacting nothing:

```python
genai.Client(
    vertexai=False,
    api_key=key,
    debug_config=DebugConfig(client_mode=None, replays_directory=None, replay_id=None),
    http_options=HttpOptions(
        base_url="https://generativelanguage.googleapis.com/",
        api_version="v1beta",
        timeout=request_timeout_seconds * 1000,
        retry_options=HttpRetryOptions(attempts=1),
    ),
)
```

Each argument pins what the SDK would otherwise read from the environment (`_api_client.py`,
`client.py`):
- `vertexai=False`: `GOOGLE_GENAI_USE_VERTEXAI` and `GOOGLE_GENAI_USE_ENTERPRISE` would send the
  requests to Vertex AI, with Google Cloud's credentials and terms.
- `api_key`: with none, the SDK reads `GOOGLE_API_KEY`, before `GEMINI_API_KEY`. Given, it reads
  neither. The key goes in the `x-goog-api-key` header, never in the address (FR-016).
- `base_url`: `GOOGLE_GEMINI_BASE_URL` would send the key and the text elsewhere.
- `api_version`: `GOOGLE_GENAI_API_VERSION` would change it; `v1beta` is the version Google's
  Interactions pages use, and the Models API serves it too.
- `debug_config`: its defaults read `GOOGLE_GENAI_CLIENT_MODE`, `GOOGLE_GENAI_REPLAYS_DIRECTORY`
  and `GOOGLE_GENAI_REPLAY_ID`, and `record` would make the client write its requests and replies,
  a book's text among them, to files.
- `timeout`: in milliseconds; httpx's, between bytes, for the Interactions client; the profile's
  silence (R4).
- `retry_options`: one attempt, so the provider's own rules are the only retries (R1, FR-014).

`GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION` are still read into the client, and unused when
`vertexai` is false. `GOOGLE_GENAI_HTTP_CLIENT` picks httpx or httpx2 (the default, already in
`uv.lock` for Anthropic's SDK); either reaches the same address. `SSL_CERT_FILE` and `SSL_CERT_DIR`
are the system's own.

**The other libraries that read Google's variables**:
- **ChromaDB**'s Google embedding function reads `GEMINI_API_KEY`. The app never uses it: its
  collections are created and opened with `embedding_function=None`
  (`app/storage/chroma.py:80`, `:100`), and the vectors are the app's own. A unit test holds both
  calls to it (SC-009).
- **`instructor`**, through RAGAS, reads `GOOGLE_API_KEY` in its Google branches only, when a
  client is built from a `google/…` provider name. RAGAS's judges are built on the OpenAI client
  that reaches Ollama (009's R10), so those branches never run. The unit test of 009 that builds
  the judges' client with OpenAI's variables set runs with Google's set too (SC-009).
- **LangChain's community package**, a dependency of RAGAS, reads `GOOGLE_API_KEY` in its Google
  integrations, which nothing in the app builds.

The list is closed as of 2026-11-28: it is what a search of the installed packages' sources for
the two names found (`grep -rlE "GEMINI_API_KEY|GOOGLE_API_KEY" .venv/lib/python3.13/site-packages
--include=*.py`, then each hit read). `docs/decisions.md` records the command, so that it can be
run again after `make update`, as FR-017 asks. Only `GEMINI_API_KEY` and `GEMINI_MODELS` reach the
app container, so in the stack only the libraries that read `GEMINI_API_KEY` matter.

**The library's own headers**: `x-goog-api-client` and `user-agent` carry
`google-genai-sdk/<version> gl-python/<version>`, which name the SDK's and Python's versions, and
nothing of the user, the machine or the library (`_api_client.py`,
`append_library_version_headers`). They are accepted, and the provider adds no header of its own
(FR-012).

**Alternatives considered**: removing Google's variables from the environment before building the
client: it would change the process's environment for every library, and still leave the SDK's
defaults in charge. Passing every setting explicitly leaves nothing to the environment.

## R9. The check

**Decision**: For each allowed model, `client.models.get(model=name)`, which sends the key and the
name, and runs no model. A row passes with the model's display name and input limit, and fails, on
its own row, when Google's description shows that the profile can't serve it (FR-018):
- `thinking` is `False`: the model doesn't reason. `None`, not said, passes.
- `supported_actions` is given and holds no `generateContent`: the model doesn't generate text,
  such as an embedding model. Whether Google lists the Interactions API under another action name
  for the Gemini 4 models isn't documented; `quickstart.md` § 2 prints what each lists, and the
  rule is adjusted before the pull request if a text model lacks `generateContent`.
- `input_token_limit` is given and below the profile's whole `context_size`, which holds the
  prompt, the reply and the reasoning's room. Gemini 4's window is unified, input and output
  together; comparing the whole profile window with the described limit is right whether the
  limit is unified or the input's alone.

A reply that isn't Google's JSON, such as a proxy's or a captive portal's page, which the SDK
raises as `UnknownApiResponseError`, is Google out of reach. A refused key, Google out of reach,
or a description that doesn't come within the profile's
timeout ends the check with one row, as 008's check of Claude does, so the check waits the
profile's 120 seconds once at most, not once per model. An unknown model, or one Google rejects (a
403, a region it doesn't serve), fails its own row, and the check goes on (R4). The refused key's
row reads "Google refused the API key" whichever form the refusal took. The Research tab's own
checks after an answer don't include Google, as they don't include the other providers (FR-018).

## R10. Tests

**Decision**:
- **New**: `tests/unit/test_gemini_provider.py`: the client's arguments with every variable of R8
  set in the environment, the record mode's among them; the request's arguments, exactly, the
  reply check's included (R2); the stream read into text, reasoning, stats and the reported model,
  thought signatures and annotations dropped, the reasoning's tokens counted once with and without
  `total_tokens` (R3); each final status, an unfinished reply with one request; each code of R4
  and its retries, a 403 as a rejection; a recitation after text, wherever it arrives, its
  reasoning dropped; silence; the check's rows (R9), a 403, a timeout and an input limit below the
  window among them; and the key in no message, log or error.
- **Fakes**: `tests/fakes.py` gains Google's SDK as the provider reads it, built from the SDK's own
  types: server events, an interaction, a model's description, and each error class. A fixture in
  `tests/conftest.py` gives the container's Gemini provider a fake client, as 009's does for
  OpenAI's.
- **Cases in existing files**, as 009 added them: `test_config.py` (the settings read),
  `test_model_choices.py` (order after OpenAI; names clashing across three providers; efforts),
  `test_generation_metrics.py` (the judges' client with Google's variables set; ChromaDB's
  `embedding_function=None`), `test_benchmark.py` (an experiment or a judge naming a Gemini model
  refused), `test_provider_kinds.py` (no service, tab or command names Google or Gemini; no
  Gemini model named in `app/`, by the pattern `gemini-[0-9]`), `test_container.py` (R7),
  `test_commands.py`, `test_question_answering.py`, `test_summarization.py` (a recitation in a
  step restarts the summary with the next model), `test_library_rebuild.py`, and
  `test_interface.py` (a three-provider notice; the Research tab for a Gemini answer).
- **Unchanged**: `tests/unit/test_anthropic_provider.py` and `tests/unit/test_openai_provider.py`
  pass without a change (SC-013).
- **Integration**: `tests/integration/test_cloud_generation.py` runs every kind in
  `CLOUD_PROVIDERS` whose settings are exported, so Gemini's four models join it with no new
  case. It gains, per Gemini reply, a print of `total_output_tokens` and `total_thought_tokens`
  apart (R3), and of each check's `supported_actions` (R9), for `docs/decisions.md`.

## R11. Records

**Decision**:
- **`README.md`**: its opening names Google beside Anthropic and OpenAI; "Cloud models" gains
  Google's settings and everything FR-023 lists, each of Google's figures quoted with its page and
  the date it was read: the free tier against billing, where AI Studio shows the project's tier,
  and the models the free tier doesn't serve; the 55-day storage that `store: false` turns off;
  abuse monitoring; implicit caching, on prompts of at least 4,096 tokens, for a time Google
  doesn't give; AI Studio's logs, which a request's storage choice doesn't control; what a 403's
  code means; recitation; the safety defaults; the levels each allowed model takes; no Vertex AI;
  plain model names. Deployment notes and Configuration name the two settings.
- **`docs/decisions.md`**, "Cloud models": FR-024's entries, each with its measurement: why the
  Interactions API, and what it needed (`store`, one attempt, no automatic continuation); the
  client's pinned arguments, the libraries kept from the key, and the search that found them; how
  Google's errors are told apart, a 403 as a rejection, as OpenAI's; what the real models settled
  of the undocumented behaviors (where a recitation arrives, the status of a reply cut by its
  limit, how the reasoning's tokens are counted, a 403's scope, the actions a model lists); the
  profile's values; the token ratio; what the four models write differently; and the recitation
  count on the excerpt and on `book_001`, as an indication, not a rate (SC-004).
- **`devtools/.env.sample`**: the two settings (R7).

## R12. The stack, and the library

**Decision**: The paid checks on the real models run first, from the host, needing no stack
(`quickstart.md` § 2). The stack checks then run on the running stack, keeping `book_001`, as
009's did by the owner's choice: the locked `google-genai` installed into the app container's
environment, `app/` and `config/` copied in, and the app restarted, Gemini's settings passed to
each command (`docker compose exec -e`). The container's environment then differs from its image
until the next `make up`, which rebuilds it from `uv.lock`.

The browser check needs the settings in the app's own environment, so it takes `make up`, which
recreates the app container and **deletes the library**, `book_001` and anything saved from it,
the logs, and the container's downloaded tokenizers and weights (Principle II). Before it, the
book's original, `/app/data/original_books/book_001/original.md`, is copied out of the container,
so that it can be added again afterwards. `quickstart.md` § 0 and § 9 say this before the command.

**Alternatives considered**: `make up` first, as 008 did: the library would be emptied before the
paid checks had shown that the provider works, and SC-004's count needs `book_001`.

---

description: "Task list for Gemini models in chat and summaries, opt-in"
---

# Tasks: Gemini models for chat and summaries, opt-in

**Input**: Design documents from `specs/012-gemini-provider/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. SC-013 lists the unit tests, FR-025 and SC-003 the integration tests, and
research.md R10 says how each is built. Each phase writes its tests first and sees them fail, and
its implementation makes them pass. Two kinds of test:
- **New-behavior tests** check what the feature adds, and fail until their phase's implementation.
- **Guard tests** keep `main`'s behavior: `tests/unit/test_anthropic_provider.py` and
  `tests/unit/test_openai_provider.py`, which pass with no change to them (FR-021, SC-013), and
  the existing tests of the services, the tabs and the commands, which pass unchanged since none
  of those files changes (SC-012).

**Organization**: The provider comes first, since every story reaches Google through it (Phase 2).
No shared module changes (research.md R5). The stories then add the tests that prove each one
works through 008's interfaces, which need no change:
- **US1** (P1): a question answered by a Gemini model, and the real models checked. The MVP.
- **US2** (P2): a chapter summarized by a Gemini model; saved summaries, downloads and
  `reindex-all`.
- **US3** (P3): sequences across three providers.
- **US4** (P4): the Research tab and the checks.

The stack's checks keep the library until the browser check, whose `make up` deletes it, so that
one comes last, after the owner says go (Phase 7).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, and no dependency on an unfinished task.
- **[Story]**: the user story the task belongs to (US1 to US4).

## Path Conventions

The existing application, as `plan.md` lays it out: `app/` for the code, `config/` for the
configuration, `tests/unit/` and `tests/integration/` for the tests, at the repository's root.

---

## Phase 1: Setup

**Purpose**: The dependency and the deployment's two settings.

- [X] T001 Add Google's SDK as a direct dependency with `uv add --raw google-genai`, which changes `pyproject.toml` and `uv.lock`; check that the lock holds `google-genai` 3.6.1 or newer, that it reuses the `httpx2` already locked for Anthropic's SDK, and that nothing else moves beyond what it pulls (`google-auth` and its own dependencies) (research.md R1, plan.md Technical Context)
- [X] T002 [P] Pass `GEMINI_API_KEY` and `GEMINI_MODELS` to the app service in `docker-compose.yml`, after OpenAI's two settings, empty by default, with no other service getting them and no other Google variable passed; reword the comment above the cloud settings for three providers (contracts/configuration.md, "docker-compose.yml"; FR-005, FR-017)
- [X] T003 [P] Add Google's block to `devtools/.env.sample`, after OpenAI's, both settings empty, with the comments of contracts/configuration.md, ".env" (FR-005)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The Gemini provider, its registration and its profile. Every story needs them.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

### Test support and tests (write first, and see them fail)

- [X] T004 [P] Extend `tests/fakes.py` and `tests/conftest.py` with Google's SDK, as far as the provider reads it, built from the installed SDK's own types, so that an SDK release that changes them fails the tests (research.md R1, R10):
  - **Errors**: builders for the error classes that `client.interactions.create(...)` raises, as the installed SDK defines them (a 400, 401, 402, 403, 404, 429 and 5xx, each with a body holding Google's `code` and a `message`, and response headers such as `retry-after`), its connection and timeout errors, and `google.genai.errors.APIError` for the Models API, with `code`, `status` and details holding a `reason` such as `API_KEY_INVALID`.
  - **Events**: builders for `interaction.created`, `interaction.status_update`, `step.start` (a `thought` or a `model_output` step), `step.delta` with a `text`, `thought_summary`, `thought_signature` or `text_annotation` delta, `step.stop`, `interaction.completed` carrying an interaction with `status`, `model`, `usage` (`total_input_tokens`, `total_output_tokens`, `total_thought_tokens`, `total_tokens`, `total_tool_use_tokens`) and `errors`, a `model_output` step carrying an `error`, and the `error` event.
  - **A model's description**: `name`, `display_name`, `input_token_limit`, `supported_actions` and `thinking`.
  - **`FakeGeminiClient`**: records every `interactions.create(...)` and `models.get(...)` call with its arguments (`automatic_continuation` included), plays scripted event streams or raises scripted errors, including an error raised after some events, and a stream that ends with no final event.
  - **A fixture `gemini_client`** in `tests/conftest.py`, beside `openai_client`: it patches the SDK client's constructor that `app/generation/gemini_provider.py` calls, so that the container, which builds `GeminiCloud` from its credentials and profile alone, gets a `FakeGeminiClient`; it records the constructor's arguments and yields the fake for the test to script. Every task below that says "with a `FakeGeminiClient`" uses it.
- [X] T005 [P] Rename the unimplemented provider in `tests/unit/test_container.py`: the profile that names a provider the app doesn't implement takes `mistral` where it took `gemini`, and the expected message lists `anthropic`, `openai` and `gemini` as implemented (research.md R7). It fails until T009.
- [X] T006 Tests in `tests/unit/test_model_choices.py`, on `create_cloud_providers()` and `ModelChoices`, after T004:
  - Gemini's settings read as data-model.md, Gemini's settings, `ProviderCredentials.api_key` and `ProviderCredentials.models` define them: both, one or neither set; spaces; empty entries; a name listed twice; a name in another case kept as written; a name with `models/` kept as written (FR-001, FR-002, SC-013). One setting alone offers nothing, and is a failing row naming the missing setting.
  - Gemini's profile refused at startup per data-model.md, The provider kind, `efforts`: an empty `cloud_profiles.gemini.reasoning`, and `max`, with the messages of contracts/configuration.md, "What startup does", checked whether the provider is configured or not; `minimal` accepted (FR-003).
  - A name offered by two of the three providers, or offered by Gemini and equal to `llm.model`, stops the setup with the contract's messages (FR-006).
  - With the three providers configured, the choices list the local model, Anthropic's models, OpenAI's, then Google's, each in its list's order, each labelled with its provider (FR-007).
  - When every rule passes, the setup logs nothing new (SC-001).
- [X] T007 New `tests/unit/test_gemini_provider.py`, on `GeminiCloud` and `GeminiLLMProvider` with a `FakeGeminiClient` (contracts/providers.md; research.md R1 to R4, R8, R9), after T004:
  - **Building** (SC-009): with `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_GEMINI_BASE_URL`, `GOOGLE_GENAI_API_VERSION`, `GOOGLE_GENAI_CLIENT_MODE`, `GOOGLE_GENAI_REPLAYS_DIRECTORY` and `GOOGLE_GENAI_REPLAY_ID` set in the environment, the client gets exactly the arguments of contracts/providers.md, "The client": `vertexai=False`, the key from data-model.md, Gemini's settings, `ProviderCredentials.api_key`, a `DebugConfig` with no client mode, replays directory or replay id, and `http_options` with Google's address, `v1beta`, the profile's timeout in milliseconds and one attempt. Building the kind or a model contacts nothing.
  - **The request** (research.md R2, FR-012): the whole dictionary passed to `interactions.create`, compared as a whole: the model; `system_instruction` as the prompt's system messages joined by a blank line, omitted when there is none; `input` as `user_input` and `model_output` steps of text, in order; `generation_config` with `max_output_tokens` (the task's limit plus data-model.md, The profile, `reasoning_tokens`), `thinking_level` (data-model.md, The profile, `reasoning`) and `thinking_summaries: "auto"`; `store=False`; `stream=True`; and `automatic_continuation=False` beside it. No other key. The reply check's request, through `generate()`, is built the same way (FR-008).
  - **The stream** (research.md R3): text deltas of a `model_output` step are yielded as they come; thought summary deltas become the reasoning, marked as a summary; thought signature and annotation deltas are dropped, and appear in no `Generation`, log record or error.
  - **Stats** (data-model.md, "What the stream becomes"): the model as Google reported it, and the allowed name when it reports none; prompt tokens from `total_input_tokens`; completion tokens from `total_tokens − total_input_tokens − total_tool_use_tokens` when `total_tokens` is reported, and `total_output_tokens + total_thought_tokens` when it isn't, so that the reasoning is counted once either way; the time to first token from the first text or thought summary delta; load and prompt processing as `None`; finish reason `stop` for `completed`, by length for `incomplete` with text.
  - **Final statuses**: `completed` and `incomplete` without text are `NO_ANSWER`; `requires_continuation`, `budget_exceeded` and `cancelled` are `REJECTED` with the status, after one request only; a stream with no final event is `UNREACHABLE`.
  - **Failures**: every row of contracts/providers.md, Failures, mapped to its reason and detail, per data-model.md, Failure reasons. Only a 401 is a refused key; a 403 is a rejection with `permission_denied`. `payment_required` and `quota_exceeded` are out of credit, tried once. Another 429 is a rate limit. `recitation` is a decline whose detail reads "its reply repeated its source too closely", whether it comes as an `error` event, as the interaction's errors or as a step's error, before or after text; the safety codes are declines. Any other code is a rejection with the code.
  - **Retries**: a rate limit, an outage or a lost connection is tried twice before any text or reasoning, after 2 then 6 seconds or a `retry-after` under 10 (a fake `sleep`), and not after text has arrived; a timeout is never tried again.
  - **The reasoning of a failed attempt**: a failure after thought summary deltas yields no `Generation`, so the reasoning goes with the text.
  - **The key**: no `ModelFailedError` carries the key, Google's message, the error's body, or a cause or context holding the SDK's error; the log records of an attempt hold no key, text, question or reasoning (FR-004, FR-015).
  - **The check** (research.md R9): one row per model, found with its display name and input limit; `thinking=False`, `supported_actions` without `generateContent`, or an input limit below data-model.md, The profile, `context_size` fail that model's row; an unknown model, a 403 or a region refusal fail their own row while the check goes on; a refused key (400 with `API_KEY_INVALID`, or 401), Google unreachable or a timeout end it with one row, "Google refused the API key" for both forms of refusal. It sends only `models.get` calls.

### Implementation

- [X] T008 New `app/generation/gemini_provider.py`: `GeminiCloud` and `GeminiLLMProvider` as contracts/providers.md gives them. The module docstring says that nothing contacts Google until a request streams or a check runs, that the key reaches the SDK's client only, and that every argument the SDK would otherwise read from the environment is given (research.md R8).
  - `name = "gemini"`, `label = "Google"` and `efforts`, per data-model.md, The provider kind, `name`, `label` and `efforts`, without `None`.
  - The client is built as T007 says, from the key of data-model.md, Gemini's settings, `ProviderCredentials.api_key`, read with `get_secret_value()` only there. Each model's provider has the profile's `check_abstentions`, `context_size() = context_size - reasoning_tokens`, and `count_tokens()` with the profile's tokenizer.
  - `stream()` sends the request of research.md R2 through `client.interactions.create(**request, automatic_continuation=False)` and reads the events as research.md R3 says. It yields the `Generation` that data-model.md, "What the stream becomes", gives, with the reasoning marked as a summary, empty when none came back, and the provider `gemini`, which the saved summary records.
  - Failures map as research.md R4 says, through one `_failure()` function for the SDK's errors and one `_outcome()` for the stream's final state, the most specific case first; retries go through the shared `retry_wait()` of `app/generation/cloud.py`; every `ModelFailedError` is raised `from None`, and no error's text is formatted.
  - `check()` follows research.md R9.
  - No model's name appears in the module, in code, docstrings or comments (Principle I): the allowed names live in `GEMINI_MODELS` and the profile's comments only. `app/config/`, `app/generation/base.py`, `app/generation/cloud.py` and `app/generation/factory.py` don't change (SC-012); if one has to, stop, and correct the spec and the plan first. T007 passes.
- [X] T009 Register `"gemini": GeminiCloud` in `CLOUD_PROVIDERS` in `app/container.py`, after OpenAI, and update the comment above it to name the three providers' settings (research.md R7, contracts/providers.md, "app/container.py"). T005 passes.
- [X] T010 Add `cloud_profiles.gemini` to `config/models.yaml`, after `openai`, as contracts/configuration.md gives it, with data-model.md, The profile, `tokenizer`, `context_size`, `reasoning`, `reasoning_tokens`, `check_abstentions` and `request_timeout_seconds`. The comments in angle brackets stay as placeholders until T019 measures them, and the comment above `cloud_profiles` names Google's settings beside the others'.
- [X] T011 Run `make lint` and `make test`. Every Phase 2 test passes, and so does every existing test, `tests/unit/test_anthropic_provider.py` and `tests/unit/test_openai_provider.py` with no change to them, which `git diff main -- tests/unit/test_anthropic_provider.py tests/unit/test_openai_provider.py` shows empty.

**Checkpoint**: Gemini is a configured provider kind; every story can now be proved through it.

---

## Phase 3: User Story 1 - A question answered by a Gemini model (Priority: P1) 🎯 MVP

**Goal**: With both settings, the Chat tab and `ask` offer Gemini's models after OpenAI's, say
what goes to Google, stream its answer with resolving citations and abstentions, say a recitation
as such, and fall back to the next model when it fails. Without them, nothing changes.

**Independent Test**: The unit tests below with fake clients; then, on the real models, quickstart
§ 2, from the host, before the stack is touched.

### Tests for User Story 1 (write first, and see them fail)

- [X] T012 [P] [US1] Tests in `tests/unit/test_commands.py`, with the container built from an environment holding Gemini's two settings and a `FakeGeminiClient`:
  - `ask --model <a Gemini name>` prints the notice naming Google on standard error before any request, then the answer with its sources, and "Answered by <reported model> (Google)".
  - With the fake failing (a recitation after text, an exhausted quota, a refused key), the local model answers, standard error says that the text above is discarded where text had arrived, and names the failure in contracts/providers.md's words, "What the user sees".
  - A name that isn't offered is refused before any search, listing Gemini's names with "(Google)".
  - With neither Gemini setting, `ask` and `doctor` print what they print on `main`, with Claude's and OpenAI's settings set and without them (SC-001).
- [X] T013 [P] [US1] Tests in `tests/unit/test_question_answering.py`, through `QuestionAnsweringService` with a Gemini model on a `FakeGeminiClient`:
  - the search returns the same passages, in the same order, as for the local model;
  - the request's `system_instruction` and `input` carry exactly the prompt the local model gets, and the answer's `messages` are the final context the Research tab shows (FR-008, SC-005);
  - citations resolve, an invented one is reported, and the marker is shown as an abstention;
  - a recitation after text has streamed emits the failure, the text is withdrawn, and the local model answers;
  - in a session of local, Claude and OpenAI answers, the Gemini client counts no request (SC-002).
- [X] T014 [P] [US1] Tests in `tests/unit/test_generation_metrics.py` (SC-009, FR-017):
  - with `GEMINI_API_KEY` and `GOOGLE_API_KEY` set beside `OPENAI_API_KEY` and `OPENAI_BASE_URL`, building `RagasJudge`'s metrics gives the judges' client Ollama's address and its own key, as the existing test checks without Google's variables;
  - a test reads every `.py` file under `app/` and checks that each construction of `genai.Client(` passes `vertexai=`, `api_key=`, `debug_config=` and `http_options=`;
  - a test reads `app/storage/chroma.py` and checks that every collection it creates or opens is given `embedding_function=None`.
- [X] T015 [P] [US1] Tests in `tests/unit/test_benchmark.py`: an experiment whose variant names a Gemini model, and one whose judge does, are each refused before the run starts, with no request to the provider (FR-020, SC-009), as the Claude and OpenAI cases are.
- [X] T016 [P] [US1] Tests in `tests/unit/test_provider_kinds.py`, beside OpenAI's:
  - no file in `app/services/`, `app/interface/` or `app/main.py` names Google or Gemini, case ignored (SC-012's guard);
  - no `.py` file under `app/` names one of Gemini's models: none matches `gemini-[0-9]`, case ignored (Principle I).

### Implementation for User Story 1

- [X] T017 [US1] Extend `tests/integration/test_cloud_generation.py` (research.md R3, R9, R10; FR-025): Gemini's four models join through `CLOUD_PROVIDERS`, with no change to the existing cases. New, for the record of FR-024 and SC-010, a case run for Gemini's pairs only, skipped for the other providers: it sends one answerable question's prompt through the kind's client as the provider builds the request, and prints the final status and `total_input_tokens`, `total_output_tokens`, `total_thought_tokens` and `total_tokens`; and it prints each model's `supported_actions`, `thinking` and `input_token_limit` from `models.get`. It prints, never asserts, Google's undocumented values. The case names no key, and runs with `-s`.
- [X] T018 [US1] Run `make lint` and `make test`: T012 to T016 pass. None of `app/services/`, `app/interface/` or `app/main.py` changed to make them pass; if one had to, stop, and correct the spec first (SC-012).
- [X] T019 [US1] Run quickstart § 2 from the host: `set -a; . ./.env; set +a`, then `uv run pytest -m integration tests/integration/test_cloud_generation.py -s`. Never print the key. Then apply research.md R6's rules in quickstart § 2's order, running again after each change:
  - drop a model the project can't use from `.env`'s `GEMINI_MODELS`, and note Google's code;
  - turn `check_abstentions` on after an abstention in words;
  - double `reasoning_tokens` after a reply ran out during its thinking;
  - correct the completion count in `app/generation/gemini_provider.py` if the printed usage shows the thinking counted twice, with T007's case updated to match;
  - adjust the check's `supported_actions` rule if a text model lacks `generateContent` (research.md R9).

  Every case then passes on every model that remains (SC-003). Fill the angle-bracket comments of `cloud_profiles.gemini` in `config/models.yaml`: the largest ratio, the date, and what it means for `context_size`. Keep the run's numbers, the replies' notable forms (citations, abstentions, reasoning, recitations and where Google sent them), the final statuses and the actions each model lists for T033, T034 and T039.

**Checkpoint**: A Gemini model answers questions in the app, and its output is read correctly on
the real models. This is the MVP.

---

## Phase 4: User Story 2 - A chapter summarized by a Gemini model (Priority: P2)

**Goal**: The Summarization tab and `summarize` offer Gemini's models, record the provider, the
model and the tokens, name them in the download, and `reindex-all` leaves a Gemini summary as it
was.

**Independent Test**: The unit tests below; the real-model summary case of T019; quickstart § 7 on
the stack.

### Tests for User Story 2 (write first, and see them fail)

- [X] T020 [P] [US2] Tests in `tests/unit/test_summarization.py`, with a Gemini model on a `FakeGeminiClient`:
  - A summary in one step and in several follows the local steps; its record names provider `gemini` and the reported model, with the tokens summed over its steps (data-model.md, "What a Gemini model's work records").
  - A step stopped for recitation restarts the summary from its first step with the next model, the failed attempt recording its step and tokens, and the report saying why the Gemini model failed (User Story 2, scenario 4).
  - A saved summary's JSON record, read back: `provider: gemini`, the model as Google reported it, and the tokens read and generated (FR-013, SC-013).
  - Its download's note names the model and Google, as for the other providers (FR-013).
- [X] T021 [P] [US2] Tests in `tests/unit/test_library_rebuild.py`: a saved summary whose provider is `gemini` is left byte for byte by `reindex-all --regenerate-summaries`, with no request to the client, and is listed as "…(<model>, Google)" (data-model.md, "What a Gemini model's work records"), whether or not Gemini's settings are set (SC-006).

### Implementation for User Story 2

- [X] T022 [US2] Run `make test`: T020 and T021 pass through 008's summary, download and regeneration code, with no change under `app/services/` or `app/interface/` (SC-012). If one fails, the fix belongs in `app/generation/gemini_provider.py`, never in a service or a tab.

**Checkpoint**: Summaries from Gemini are made, saved, downloaded and kept like the other cloud
providers'.

---

## Phase 5: User Story 3 - Sequences across three providers (Priority: P3)

**Goal**: A sequence may mix Claude's, OpenAI's and Gemini's models in any order, the local model
last; the notices name the providers in order; each failure moves on to the next model.

**Independent Test**: The unit tests below; quickstart § 6 on the stack.

### Tests for User Story 3 (write first, and see them fail)

- [X] T023 [P] [US3] Tests in `tests/unit/test_model_choices.py`, with the three providers configured:
  - a Gemini model's fallback options hold every other offered cloud model, Claude's and OpenAI's included, in the order offered, and a Claude model's hold Gemini's;
  - `describe()` of a Gemini model with a Claude fallback, and of the reverse, ends with the local model;
  - a name given twice across providers is refused.
- [X] T024 [P] [US3] Tests in `tests/unit/test_interface.py`: `model_notice()` for a Gemini model with a Claude fallback reads "The question and the passages found go to Google: …, then Anthropic: …. If they fail, gpt-oss:20b answers, locally.", and the Summarization notice names Google and the chapter's text (contracts/providers.md, "What the user sees").
- [X] T025 [P] [US3] Tests in `tests/unit/test_question_answering.py`, with a `GeminiCloud` on a `FakeGeminiClient` beside the existing Anthropic and OpenAI fakes:
  - a failing Gemini model followed by a Claude one: Claude answers, and the local model isn't called;
  - a failing OpenAI model followed by a Gemini one: Gemini answers;
  - three failing, one per provider: the local model answers, and the three failures are listed in order, each with its provider (SC-007).

### Implementation for User Story 3

- [X] T026 [US3] Run `make test`: T023 to T025 pass with no change to `app/generation/choices.py`, `app/interface/` or `app/services/`. A three-provider sequence is 008's rules applied to three kinds.

**Checkpoint**: Fallbacks cross the three providers.

---

## Phase 6: User Story 4 - The Research tab and the checks see Gemini (Priority: P4)

**Goal**: The Research tab names Google and the reported model, its tokens, timings and reasoning
summary, or that none came back. `doctor` and "Check again" report Google's key and models, and
the models the profile can't serve.

**Independent Test**: The unit tests below; quickstart § 4 and § 9 on the stack.

### Tests for User Story 4 (write first, and see them fail)

- [X] T027 [P] [US4] Tests in `tests/unit/test_interface.py`, for an answer from a Gemini model:
  - the Research tab's model line names the reported model and "Google";
  - the measures show load and prompt processing as unavailable;
  - the reasoning reads "A summary of the reasoning, as Google returns it", or "None came back." when none came;
  - after a Gemini attempt that failed with reasoning and a local answer, the tab shows the local model's reasoning only (FR-014, FR-019).
- [X] T028 [P] [US4] Tests in `tests/unit/test_commands.py`, `doctor` with Gemini's settings and a `FakeGeminiClient`:
  - its rows follow Claude's and OpenAI's;
  - a refused key is one failing row, "Google refused the API key", for a 401 and for a 400 with `API_KEY_INVALID`;
  - a timeout is one failing row, after one request;
  - one setting alone is a failing row naming the missing one;
  - a 403, a model described with `thinking=False`, and an unknown model each fail their own row only, and the check goes on.

  The checks that run on their own after an answer make no request to the client (FR-018).

### Implementation for User Story 4

- [X] T029 [US4] Run `make test`: T027 and T028 pass with no change to `app/interface/`, `app/services/` or `app/main.py`.

**Checkpoint**: Every story is proved in the unit tests and on the real models.

---

## Phase 7: Polish & Cross-Cutting Concerns (the records, the stack)

**Purpose**: The records that make the feature done (Principle VIII), and the checks on the
stack, the library kept until the last.

- [X] T030 [P] Run quickstart § 1's search for the libraries that read Google's key variables, from the host, after T001: `grep -rlE "GEMINI_API_KEY|GOOGLE_API_KEY" .venv/lib/python3.13/site-packages --include=*.py`. Expected: `chromadb`, `google`, `instructor`, `langchain_community` and `ragas`. Read any other hit before going on, and add it to the spec's Edge Cases and to T034, or keep it from the key (FR-017).
- [X] T031 Run quickstart § 3 to § 8 on the running stack, keeping `book_001`: the locked SDK installed into the app container as root, `app/` and `config/` copied in, the app restarted, `list-books` showing `book_001`; then, with Gemini's settings passed to each command, never printed:
  - `doctor` with the right key, a wrong key, a missing setting and an unknown model (§ 4), noting the status and code Google sent for the wrong key;
  - questions, an abstention and Portuguese answers (§ 5);
  - fallbacks across the three providers (§ 6);
  - Neon's four requests on `book_001` (§ 7; spec, Session 2026-11-30): count the recitations per kind of request, then delete the log. **If more than one of the four stops for recitation, or the summary does, stop and tell the owner, with the counts, before going on** (SC-004);
  - the key nowhere in the container's logs and library (§ 8).

  Note each outcome against its success criterion, for T039.
- [X] T032 [P] Update `README.md` (FR-023, research.md R11):
  - The opening names Google beside Anthropic and OpenAI.
  - "Cloud models" covers the three providers, with everything FR-023 lists, each of Google's figures quoted with its page and the date it was read:
    - the settings, with `GEMINI_MODELS` holding plain names of Gemini 3 and later, and the thinking levels the allowed models take;
    - what a request sends, and that every request asks not to be stored;
    - Google's data terms and where to read them: the free tier against a project with billing, where AI Studio shows the project's tier, and the models the free tier doesn't serve; the 55 days an interaction is stored when it isn't asked not to be; abuse monitoring; implicit caching, on prompts of at least 4,096 tokens, for a time Google doesn't give; AI Studio's logs, which a request's storage choice doesn't control and the owner checks are off;
    - recitation, and that the next model then answers; the safety defaults, with their date;
    - what Google's 403 codes mean and where to look;
    - that the reasoning may come back in another language;
    - a Gemini API key against a Google One or Gemini app subscription; no Vertex AI;
    - which `config/generation.yaml` settings don't apply;
    - what `doctor` can and can't tell about a model;
    - the window's cap, in Google's tokens if T019's ratio exceeds 1.11;
    - the integration tests, and that a model allowed later is trusted once it passes them.
  - "Deployment notes" and "Configuration" name the two settings, and say that changing either recreates the container, emptying the library.
- [X] T033 [P] Update `docs/decisions.md`, "Cloud models" (FR-024, research.md R11), with T019's and T031's measurements:
  - why Gemini came through 008's structure, and that it needed no shared change (research.md R5);
  - the Interactions API, why not `generateContent` or the OpenAI-compatible endpoint, and what it needed: `store: false`, one attempt, no automatic continuation;
  - the client's pinned arguments, the libraries kept from the key, and T030's search command, to repeat after `make update`;
  - how Google's errors are told apart: an invalid key in both forms, a 403 as a rejection, as OpenAI's, a quota from a rate limit;
  - what the real models settled of Google's undocumented behaviors: where a recitation arrives, the status of a reply cut by its limit, how the thinking's tokens are counted, a 403's scope, the actions a model lists;
  - the token estimate as measured, and the profile's values and what kept each;
  - what Gemini 4 Neon, the one allowed model (spec, Session 2026-11-30), wrote differently from the local models, Claude and OpenAI;
  - the recitation counts on the excerpt and on `book_001`, as an indication, not a rate;
  - any model dropped, with Google's code.
- [X] T034 Run `make lint-check` and `make test`, then the `git diff main --stat` of `specs/012-gemini-provider/quickstart.md` § 1, which lists nothing (SC-012, SC-013, FR-021).
- [X] T035 **Ask the owner before this task.** It recreates the app container, which deletes the library: `book_001` and everything derived from it (quickstart § 0, § 9). With the owner's go, and `.env` holding Gemini's settings, run quickstart § 9: copy the book's original out of the container, outside the repository; `make up`; `reset-everything`; add the book back; `list-books`.
- [X] T036 Run `specs/012-gemini-provider/quickstart.md` § 10 on the stack from T035: an experiment and a judge naming a Gemini model refused before they run, then `make test-integration` with the settings exported, so that SC-003 holds for the whole suite: the cloud cases on every remaining model of the three providers, and the local and stack tests as on `main`.
- [X] T037 The owner checks the tabs in the browser (`specs/012-gemini-provider/quickstart.md` § 9):
  - the choice's order;
  - a three-provider sequence's notice;
  - an answer streaming from `gemini-4-neon`;
  - the Research tab's model, measures and reasoning, and "Check again";
  - the Summarization tab's notice, and a saved summary's download naming Google.
- [X] T038 Delete the copy of the original, `~/a-era-das-revolucoes.md` from T035, once the owner has confirmed `book_001` back, unless the owner keeps it.
- [X] T039 Add a "Results of the implementation" section to `specs/012-gemini-provider/spec.md`, as `specs/009` has, with:
  - each success criterion's outcome, and the numbers of T019 and T031;
  - the recitation counts, and what the owner decided if T031 stopped for them;
  - any model dropped from `GEMINI_MODELS`;
  - any correction made during implementation.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none. T001 before T004, whose fakes are built from the SDK's types, and before T008, which imports it.
- **Foundational (Phase 2)**: after Setup; blocks every story. Within it:
  - the tests T004 to T007 come first; T005 needs nothing else, while T006 and T007 need T004's fakes and fixture;
  - T008 before T009, and T009 and T010 before T011.
- **US1 (Phase 3)**: after Phase 2. T017 before T019. T019 needs the owner's key in `.env`, and no stack.
- **US2, US3, US4 (Phases 4 to 6)**: after Phase 2, each independent of the others and of US1's T017 and T019. Their tests share files with US1's (`test_question_answering.py`, `test_commands.py`, `test_interface.py`, `test_model_choices.py`), so the same file's tasks run one after the other.
- **Polish (Phase 7)**: after every story. T030 needs only T001. T031 needs T019's profile. T032 and T033 need T019's and T031's numbers. T035 needs the owner's go, and T036 to T038 need T035. T037 is the owner's. T039 comes last.

### Within Each User Story

Tests first, and seen to fail where they test new behavior; then the run that makes them pass. The
stories need no application code of their own: if one does, the fix goes in
`app/generation/gemini_provider.py`, never in a service, a tab, a command or a shared module
(SC-012).

### Parallel Opportunities

- Phase 1: T002 and T003.
- Phase 2: T004 and T005 together; then T006 and T007 together, once T004 is done (not marked `[P]`, since they need it).
- US1: T012 to T016, five files.
- US2: T020 and T021. US3: T023, T024 and T025. US4: T027 and T028. Each set touches its own files, except where it shares a file with another story.
- Polish: T030 at any time after T001; T032 and T033 together.

---

## Parallel Example: Phase 2

```text
Task: "T004 Google's SDK fakes and the gemini_client fixture in tests/fakes.py and tests/conftest.py"
Task: "T005 The unimplemented provider renamed in tests/unit/test_container.py"

# then, once T004 is done:
Task: "T006 Tests in tests/unit/test_model_choices.py: settings, efforts, clashes across three, order"
Task: "T007 New tests/unit/test_gemini_provider.py: client, request, stream, stats, statuses, failures, retries, check, key"
```

## Parallel Example: User Story 1

```text
Task: "T012 ask --model with a Gemini model in tests/unit/test_commands.py"
Task: "T013 QuestionAnsweringService with a Gemini model in tests/unit/test_question_answering.py"
Task: "T014 The judges' client, every genai.Client and ChromaDB's embedding function in tests/unit/test_generation_metrics.py"
Task: "T015 Experiments naming a Gemini model in tests/unit/test_benchmark.py"
Task: "T016 No service, tab or command names Google or Gemini in tests/unit/test_provider_kinds.py"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 and Phase 2: the provider, `make test` green, Claude and OpenAI unchanged, no shared
   module touched.
2. Phase 3: the questions' tests, then the real models from the host (T019). Stop here and check:
   Gemini answers in the unit tests and on the real models, before the stack is touched.

### Incremental Delivery

1. US1: questions, and the real models.
2. US2: summaries, saved, downloaded and kept.
3. US3: sequences across three providers.
4. US4: the Research tab and the checks.
5. Polish: the libraries' search, the stack with the library kept, the README and the decisions,
   then, with the owner's go, `make up` and the owner's browser check.

Each story adds tests only. 008's interfaces carry Google through every service, tab and command,
which is what SC-012 measures.

---

## Notes

- `[P]` tasks touch different files and depend on no unfinished task.
- `[Story]` maps a task to its user story, for traceability.
- The key is read into the shell only for T019, T031 and T036; never print it, and close the shell
  afterwards.
- What the checks print holds the book's text: read it on the terminal, and delete any file that
  holds it once counted (spec, Assumptions).
- Commit only when the owner asks; the pull request is titled `feat: …` (v0.12.0).
- `checklists/data-sharing-and-model-output.md` is resolved; its three owner defaults stand unless
  the owner says otherwise.

### Corrections during implementation

- **Gemini's settings are read in `tests/unit/test_config.py`**, beside the other providers', where
  T006 said `test_model_choices.py` (the analysis's F1, as 009 found too). The same file holds a
  test of the shipped `cloud_profiles.gemini` (the analysis's C1), which T010 makes pass.
- **The key nowhere** (the analysis's C2): T012's failing-model cases check `ask`'s output and every
  record of the app's loggers, and T027's Research tab case its rows. T012 also covers
  `summarize --model` with a Gemini model (the analysis's C4).
- **A failed attempt's reasoning** is checked through the service, in
  `tests/unit/test_question_answering.py`, where the answer's reasoning is decided, rather than in
  `test_interface.py` (T027).
- **An existing guard test changed**: `test_container.py`'s list of provider kinds now ends with
  `gemini`, as 009 changed it for `openai`.
- **`tenacity` moved down**, from 9.2.1 to 9.1.4, since `google-genai` 3.6.1 requires it below 9.2
  (T001). Every test passes on it; `docs/decisions.md` records it.
- **The Interactions API's errors** are imported from `google.genai._interactions`, where the SDK
  re-exports them as its compatibility surface: it exports them nowhere public.
- **A bad key comes in Google's older error form** (T031): the Interactions API answered a wrong
  key, on 2026-11-30, with a 400 holding `{"error": {"code": 400, "status": "INVALID_ARGUMENT",
  "details": [{"reason": "API_KEY_INVALID"}]}}` in a list, not the documented 401
  `authentication`. The provider read it as "rejected: 400". It now reads both forms, a unit test
  holds the real body's shape, and the stack's wrong-key question said "it refused the API key".
  The spec, research.md R4, the data model, the contract and `docs/decisions.md` say so.
- **Neon alone** (spec, Session 2026-11-30): T019 and T031 ran on `gemini-4-neon`, the owner's
  choice; § 7 made four requests, not sixteen.
- **§ 7's chapter is the app's chapter 9**, the book's "Capítulo 2: A revolução industrial": the
  app's chapter 2, which the quickstart named, is the title page, one chunk.
- **§ 6 used the models `.env` allows**: `claude-opus-5-5` where the quickstart says
  `claude-haiku-5-5`.
- **The review's six fixes**, after convergence, in `app/generation/gemini_provider.py`,
  `tests/fakes.py`, `tests/unit/test_gemini_provider.py` and `pyproject.toml`: the completed
  interaction's step errors read; gRPC numbers read by name; a stream that closed after a final
  status, or an unparsed `interaction.cancelled`, never sent again; older names without an HTTP
  status; a non-JSON reply one check row; `httpx2` declared. The spec's results and
  `docs/decisions.md` record them.

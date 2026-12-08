---

description: "Task list for an ensemble of models for chat and summaries, opt-in"
---

# Tasks: An ensemble of models for chat and summaries, opt-in

**Input**: Design documents from `specs/013-llm-ensemble/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. SC-012 lists the unit tests, and FR-039 and SC-005 the integration tests. Each
phase writes its tests first and sees them fail, and its implementation makes them pass. Two kinds
of test:
- **New-behavior tests** check what the feature adds, and fail until their phase's implementation.
- **Guard tests** keep `main`'s behavior. The existing tests of the question-answering and
  summarization services pass with no change to them while their steps become public (FR-033,
  research.md R13). With the flag off, the tabs, the commands and `doctor` stay as on `main`
  (SC-001).

**Organization**: the foundation comes first, since every story needs it (Phase 2): the settings,
the panel's rules, the parallel runner and the test fakes. Then each story adds what it shows or
runs:
- **US1** (P1): a question answered by the ensemble, with the defaults, and the real models checked.
  The MVP.
- **US2** (P2): a chapter summarized by the ensemble; saved summaries, downloads and `reindex-all`.
- **US3** (P3): another panel or synthesizer for a request, and a provider added later.
- **US4** (P4): the ensemble measured on local models.

The stack's checks keep the library until the tabs' check, whose `make up` deletes it, so that one
comes last, after the owner says go (Phase 7). Anything found that is beyond a task becomes a bead,
`discovered-from` iss-n0f, not a change on the spot (`AGENTS.md`, Issues).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, and no dependency on an unfinished task.
- **[Story]**: the user story the task belongs to (US1 to US4).

## Path Conventions

The existing application, as `plan.md` lays it out: `app/` for the code, `tests/unit/` and
`tests/integration/` for the tests, at the repository's root.

---

## Phase 1: Setup

**Purpose**: The deployment's three settings.

- [X] T001 [P] Pass `ENSEMBLE_ENABLED` (default `false`), `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER` to the app service in `docker-compose.yml`, after the providers' six, under the comment that says changing them recreates the container and empties the library; no other service gets them (contracts/configuration.md, "docker-compose.yml"; FR-001).
- [X] T002 [P] Append the ensemble's block of contracts/configuration.md, "devtools/.env.sample", to `devtools/.env.sample`, after the providers' settings (FR-004). The file holds the owner's uncommitted edits to the providers' lines: keep them. Line 14's cut comment is iss-7ky's: leave it.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The settings, the panel's rules, the parallel runner, `doctor`'s row and the test
fakes. Every story needs them.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

### Test support and tests (write first, and see them fail)

- [X] T003 [P] Extend `tests/fakes.py` with the fake models the ensemble's tests need (research.md R3, R7):
  - a fake that takes a set time to answer, and records when each request starts and ends;
  - a fake that fails, with a given `ModelFailedError`, after part of its text has streamed;
  - a fake whose reply stops at its token limit, with text in it (finish reason `length`);
  - a fake that records every prompt it is sent, and its parameters.
- [X] T004 [P] Tests of `read_ensemble_settings()` in `tests/unit/test_config.py`, per data-model.md, `EnsembleSettings.enabled`, `EnsembleSettings.members` and `EnsembleSettings.synthesizer` (FR-001, FR-002):
  - the flag: `true` and `false` in any case; unset or empty reading as `false`; any other value refused with the message of contracts/configuration.md;
  - with the flag off, the other two settings never read, by an environment that records which keys are read;
  - the members split on commas, stripped, empty entries dropped, the order kept, a repeat kept;
  - the synthesizer stripped, `None` when empty, and a comma refused with the contract's message.
- [X] T005 New `tests/unit/test_ensemble_choices.py`, after T003, on `create_panel_choices()`, `PanelChoices`, `ModelChoices.provider_of()` and `in_parallel()` (contracts/services.md, contracts/configuration.md; research.md R1 to R3):
  - **At startup**: each fault of contracts/configuration.md, "At startup", refused with its message and the offered models listed as a sequence's refusal lists them, contacting no provider (FR-003). With the flag off, nothing is checked.
  - **Per request**: `describe()` and `resolve()` refuse each case of contracts/services.md, the flag off included, before anything else (FR-007, FR-008). `None` takes the default; each of the panel and the synthesizer replaces its own default only.
  - **`choose()`**: it returns a `SingleChoice` or an `EnsembleChoice`. It refuses a panel or a synthesizer without the ensemble, and the ensemble with a model or fallbacks, with the messages of contracts/services.md (FR-008, FR-038).
  - **The notice**: the two texts of contracts/interface.md, "The notice", for the owner's setup; the local model written `gpt-oss:20b, locally` in either role; "If every member fails, the request ends with an error." when it is a member (FR-009).
  - **`provider_of()`**: the local model's provider, and a cloud model's from its kind, as `sequence()` builds them.
  - **`in_parallel()`**:
    - two tasks of 2 s and 3 s end within 3.5 s;
    - each task's emitted items come in its own order;
    - `Finished` carries a result or a failure, a `BookRagError` being a failure;
    - any other exception is raised once both have stopped;
    - the threads are daemons;
    - a caller that stops reading leaves the tasks to run to their end.
- [X] T006 [P] Tests in `tests/unit/test_health_service.py` (FR-027, SC-001): with the flag on, the `ensemble` row of contracts/configuration.md, "doctor", built without contacting anything; with the flag off, no row, and the rows as on `main`.
- [X] T007 [P] Tests in `tests/unit/test_container.py` (research.md R1):
  - `assemble()` reads the three settings from its `environ`;
  - each startup fault stops it with the contract's message;
  - with no `environ`, as a benchmark builds it, the ensemble is off;
  - with the flag off, the panel choices say `enabled: False`, and everything else is built as today.

### Implementation

- [X] T008 Add `EnsembleSettings` and `read_ensemble_settings(environ)` to `app/config/settings.py`, beside `read_provider_credentials()`. Its fields are data-model.md, `EnsembleSettings.enabled`, `EnsembleSettings.members` and `EnsembleSettings.synthesizer`, with contracts/configuration.md's messages for the flag and for a comma (research.md R1). T004 passes.
- [X] T009 Add `ModelChoices.provider_of(name)` to `app/generation/choices.py`, and have `sequence()` build its providers through it, with no change in behavior (contracts/services.md). `tests/unit/test_model_choices.py` passes unchanged.
- [X] T010 New `app/generation/ensemble.py` (contracts/services.md; research.md R2, R3, R6). The module names no model and no provider (FR-005), and its docstring says that nothing in it contacts a provider. It holds:
  - `MemberOutcome`, per data-model.md, `MemberOutcome`, and `EnsembleOutcome`, per data-model.md, `EnsembleOutcome`, its five values;
  - `PanelOptions`, per data-model.md, `PanelOptions.members`, `PanelOptions.synthesizer` and `PanelOptions.local`;
  - `Panel`, per data-model.md, `Panel.members`, `Panel.synthesizer` and `Panel.local`, the last `None` in a benchmark;
  - `PanelChoices` and `create_panel_choices()`, with the rules and messages of contracts/configuration.md and contracts/services.md, `notice()` with the words of contracts/interface.md, and `choose()`, returning a `SingleChoice` or an `EnsembleChoice` per data-model.md, `SingleChoice.model`, `SingleChoice.fallbacks`, `EnsembleChoice.members` and `EnsembleChoice.synthesizer`, so that every rule of a choice is the service's (FR-038);
  - `in_parallel()`, `Emitted` and `Finished`: a daemon thread per task and a `queue.Queue`.

  T005 passes.
- [X] T011 In `app/container.py`, `assemble()` reads `read_ensemble_settings(environ or {})` and builds `create_panel_choices(models, …)`; `Container` gains `panels: PanelChoices`. In `app/services/health_service.py`, the `ensemble` row (FR-027). T006 and T007 pass.
- [X] T012 Run the `Makefile`'s `lint` and `test` targets. Every Phase 2 test passes, and so does every existing test.

**Checkpoint**: The ensemble is configured, checked at startup and shown in `doctor`; the stories
can now build on it.

---

## Phase 3: User Story 1 - A question answered by the ensemble (Priority: P1) 🎯 MVP

**Goal**: With the flag on, the Chat tab and `ask --ensemble` send a question to the default panel,
stream each member into a box of its own, then stream the synthesis, with its sources. The Research
tab shows it from the inside. With the flag off, nothing changes.

**Independent Test**: The unit tests below with fake models; then, on the real models,
quickstart § 2's answer cases, and § 5's questions on the stack.

### Tests for User Story 1 (write first, and see them fail)

- [X] T013 [P] [US1] Tests of the public steps in `tests/unit/test_question_answering.py`, appended, the existing tests unchanged (research.md R13, FR-033):
  - `fit_passages(llm, passages, frame, reserve)` keeps what `_fit_in_context` kept for a question's frame, and fewer with a reserve;
  - `reply_stream()` yields the filtered text and returns the generation and the reply, as `_reply` did;
  - `parameters()`;
  - `stream_from(result, sequence, …)` yields what `stream()` yields after its search.
- [X] T014 [P] [US1] New `tests/unit/test_ensemble_answers.py`, on `EnsembleAnswering` with the fakes of T003 (contracts/services.md; research.md R4 to R7, R10):
  - **The events**, in the order of data-model.md, "Events of `EnsembleAnswering.stream()`".
  - **At the same time**: with members of 2 s and 3 s, the synthesizer is asked less than 3.5 s after the search (SC-003).
  - **One list of passages**: the members and the synthesizer get the same numbered passages; a local member narrows it; the synthesizer's reserve sets the members' answers aside at their limit. When none fits, the outcome is `nothing retrieved`, no model is asked, and the answer names the synthesizer (FR-010).
  - **The outcomes** (FR-012, FR-022 to FR-024, SC-007):
    - `synthesized`, from one answer as well as two;
    - `all abstained`, with the synthesizer receiving no request;
    - `local alone`, the local model answering from the same search with the passages it fits itself;
    - `AllModelsFailedError` when the local model was a member or fails too, the members' failures in the panel's order, then its own.
  - **`synthesizer failed`**: a `ModelFailedError`, a decline, and a prompt over its budget, which is never sent (FR-025).
  - **The prompt** (contracts/prompts.md; FR-013, SC-004):
    - nothing but the question, the passages and the answers: no name, provider, prompt, reasoning, time or token count;
    - a generator seeded to draw B first puts B first in the prompt and the record, and one seeded the other way puts A first;
    - an abstention and a reply that stopped at its limit labelled;
    - the members' citations kept, an invented number as written;
    - no score, ranking or notes asked for (contracts/prompts.md, "What every synthesis prompt leaves out"; FR-017).
  - **The synthesis**: the question-answering limits; a reply that stops at its limit with text is the final answer, flagged (FR-014). A synthesis that opens with the marker is an abstention, the members' answers kept (Edge Cases). A member's reply check goes to its own model (FR-011).
  - **A member that fails after its text** ends with a failed `MemberDone` (FR-016).
  - **An abandoned request**: the generator closed after the members' events, before `FinalStarted`, makes no request to the synthesizer; the members' outcomes are still logged (FR-011).
  - **Two requests at once** on one service share nothing: each gets its own members' answers, letters and outcome (Edge Cases).
  - **The log events** of contracts/services.md, with no key, and no text of a book, a question or an answer (FR-034, SC-011).
- [X] T015 [P] [US1] Tests of the Chat and Research tabs in `tests/unit/test_interface.py` (contracts/interface.md):
  - **The flag off**: no Ensemble option, no panel, synthesizer or box, and the `ask` endpoint's inputs as on `main` (SC-001).
  - **The flag on**:
    - Ensemble after the single models, the local model preselected;
    - picking it hides the fallbacks, shows the panel and the synthesizer filled with the defaults, and shows the notice;
    - a change to the panel or the synthesizer updates the notice at once, and a refused choice shows its refusal in place of the notice, its request refused before anything is searched or sent (FR-009).
  - **The boxes**:
    - `Writing…` until a member's first words, then its streamed text;
    - its end lines: sources with time and tokens, found no answer, stopped at its limit;
    - a failed member's text withdrawn, and the failure said;
    - no box, status line or Research row scores or ranks a member (FR-017).
  - **The status lines and the main box** for each outcome of "The Chat tab, at the end", with the warning when the synthesis stopped at its limit; and, for a synthesis that abstains although the members answered, the main box an abstention, the members' boxes kept (Edge Cases).
  - **The Research tab** (FR-026):
    - the LLM row, the members' rows, the synthesis prompt, the members' prompt and the reasoning;
    - what it shows for `all abstained`, `synthesizer failed`, `local alone` and `nothing retrieved`.
- [X] T016 [P] [US1] Tests of `ask --ensemble` in `tests/unit/test_commands.py` (contracts/interface.md, "ask --ensemble"):
  - **Standard error**: the notice, then a line as each member ends, then who writes the final answer.
  - **Standard output**: the final answer, its sources and closing line, then each member whole.
  - **The synthesizer failing**: the members printed, the message, status 1.
  - **Refusals**, each by the service, before anything is searched or sent, with status 1: the flag off; `--ensemble` with `--model` or `--fallback` (FR-008, FR-038).
- [X] T017 [P] [US1] New `tests/integration/test_ensemble.py`, with its cases in new `tests/integration/ensemble_cases.yaml`, finding models as `test_cloud_generation.py` does, plus `gpt-oss:20b` through the stack's Ollama at `localhost:11434` (research.md R12; FR-039, SC-005). The answer cases, each model as the synthesizer, on an excerpt and members' answers written for the test:
  - **The cases**: two that agree; one with a claim the passages lack, a name the test looks for, beside one without it; an abstention beside a supported answer; one in Portuguese.
  - **The checks**: every citation resolves; no phrase of the cases' list of mentions, in English and in Portuguese; no synthesis stopped at its limit.
  - **Also**: the tokens printed beside the provider's count. With `ENSEMBLE_*` exported, one question end to end through the default panel. When a provider allows two models, those two as members at once (research.md R3).

  Each provider's cases are skipped without its settings.

### Implementation for User Story 1

- [X] T018 [P] [US1] Add `synthesis_messages(question, passages, answers, language)` to `app/generation/prompts.py`, with the text of contracts/prompts.md, "An answer's synthesis". It reuses `format_passage()` and the language rule, takes each answer as its text with its abstention and cut-off flags, in the drawn order, and leaves the single-model prompts unchanged (FR-013, FR-033).
- [X] T019 [P] [US1] Make `fit_passages()`, `reply_stream()`, `parameters()` and `stream_from()` public in `app/generation/question_answering.py`, with `stream()` calling them, and no change in behavior (research.md R13). T013 passes, and the existing tests pass unchanged.
- [X] T020 [US1] New `app/generation/ensemble_answers.py`, after T018 and T019 (contracts/services.md, "EnsembleAnswering"):
  - **The events**: data-model.md, `MemberDelta.index`, `MemberDelta.text`, `MemberDone.member`, `FinalStarted.model`, `FinalStarted.provider` and `FinalStarted.synthesis`.
  - **`MemberAnswer`**: data-model.md, `MemberAnswer.index`, `MemberAnswer.model`, `MemberAnswer.provider`, `MemberAnswer.outcome`, `MemberAnswer.answer`, `MemberAnswer.failure` and `MemberAnswer.seconds`.
  - **`EnsembleAnswer`**: data-model.md, `EnsembleAnswer.question`, `EnsembleAnswer.retrieval`, `EnsembleAnswer.passages`, `EnsembleAnswer.members`, `EnsembleAnswer.order`, `EnsembleAnswer.synthesizer`, `EnsembleAnswer.synthesizer_provider`, `EnsembleAnswer.outcome`, `EnsembleAnswer.final`, `EnsembleAnswer.synthesizer_failure` and `EnsembleAnswer.total_seconds`, with `letter_of()`.
  - **`EnsembleAnswering.stream()` and `answer()`**: the steps of the contract; the fitting of research.md R4; the outcomes of R6; the abandoned request of R3; the log events of R10.

  A synthesis function that takes the synthesizer, the question, the passages, the answers in order and the parameters, and returns its generation and reply, serves the benchmark too (T049). T014 passes.
- [X] T021 [US1] In `app/container.py`, `Container` gains `ensemble_answers: EnsembleAnswering`, built in `assemble()` from the question-answering service and the panel choices.
- [X] T022 [US1] Add to `app/interface/formatting.py` what contracts/interface.md gives the Chat and Research tabs: the status lines, the boxes' text and end lines, the final status for each outcome with the warning for a synthesis at its limit, and the Research tab's rows for an ensemble answer. `model_notice()` stays as it is.
- [X] T023 [US1] In `app/interface/model_choice.py`, when `container.panels.enabled`:
  - the Model choice ends with `Ensemble`, whose value is `<ensemble>`;
  - `ModelChoice` gains `members` and `synthesizer`, filled with `panels.defaults()`, which `None` stands for with the flag off;
  - picking Ensemble hides the fallbacks, and shows the two controls and `panels.notice()`, or the refusal from `describe()` (FR-006, FR-007, FR-009);
  - a change to either control updates the notice, or shows the refusal in its place, at once, so that a request goes only to the models the notice named (FR-009, Principle I).

  With the flag off, nothing new is built (SC-001).
- [X] T024 [US1] In `app/interface/chat.py`, after T020 to T023:
  - one hidden box per model offered, built only with the flag on;
  - `on_ask` asks `container.panels.choose()` what the request is, the model `<ensemble>` meaning the ensemble. It sends an ensemble's request to `container.ensemble_answers.stream()`, and turns each event into the status, the boxes and the main answer, each update naming only the components it changes;
  - `last_answer` holds an `Answer` or an `EnsembleAnswer` (FR-015, FR-016).
- [X] T025 [US1] In `app/interface/diagnostics.py`, `on_answer` shows an `EnsembleAnswer` as contracts/interface.md, "The Research tab", gives it, with the members' prompt in an accordion built only with the flag on (FR-026). T015 passes.
- [X] T026 [US1] In `app/main.py`, `ask` takes `--ensemble`, which `argparse` only parses. It passes it, with `--model` and `--fallback`, to `container.panels.choose()`, which refuses what can't go together, and calls the service that the choice names. It prints as contracts/interface.md, "ask --ensemble", gives it, ending with status 1 when the synthesizer failed. T016 passes.
- [X] T027 [US1] Run the `Makefile`'s `lint` and `test` targets: every test passes, the existing ones of the question-answering service unchanged.
- [X] T028 [US1] Run the answer cases of `tests/integration/test_ensemble.py` on the real models from the host, before the stack is touched (quickstart § 2): each allowed model and `gpt-oss:20b` as the synthesizer, the end-to-end question, and the two-members case.
  - **When a case fails**, change the wording of contracts/prompts.md and T018, run the cases again on every model, and note the reply that caused the change, for T054 (FR-036).
  - **When the two-members case fails**, apply research.md R3's fallback, a client for each member, and note it.
  - **Note**, for T054: the token ratios, the finish reasons, and what each model writes.

**Checkpoint**: The ensemble answers questions in the app, with the defaults, and its synthesis is
read correctly on the real models.

---

## Phase 4: User Story 2 - A chapter summarized by the ensemble (Priority: P2)

**Goal**: The Summarization tab and `summarize --ensemble` have each member write its whole
summary, then the synthesizer the final one, cited by lookup. They report every model, save a
record that names them, download a file whose note names them, and `reindex-all` keeps a
synthesized summary.

**Independent Test**: The unit tests below; the summary cases of T034 on the real models;
quickstart § 5's summary and `reindex-all` on the stack.

### Tests for User Story 2 (write first, and see them fail)

- [X] T029 [P] [US2] Tests in `tests/unit/test_summarization.py`, appended, the existing tests unchanged (research.md R9, R13):
  - `chapter()`, `write()`, `summarize_with()` and `cite()` behave as the private steps they come from;
  - `kept(metadata)` keeps a cloud provider's summary, and a synthesized one whichever model the synthesizer was;
  - it doesn't keep a local summary, or one that the local model wrote alone after the panel failed;
  - it reads a summary saved before the feature as before.
- [X] T030 [P] [US2] New `tests/unit/test_ensemble_summaries.py`, on `EnsembleSummarizer` with the fakes of T003 (contracts/services.md, contracts/prompts.md, contracts/records.md; research.md R8, R9; FR-018 to FR-020, FR-028, SC-007):
  - **The members** write at the same time, each with its own run; the progress is prefixed with each member's model, and reported from the calling thread.
  - **The synthesis prompt**:
    - the members' summaries as written, without lookup's citations or references, under the drawn letters;
    - the chapter when it fits, and left out first when it doesn't;
    - the members' summaries never cut: when they don't fit without the chapter, the synthesizer fails.
  - **The type's final limit**: a synthesis at it counts as a step at its limit.
  - **The claim check**, with `verify_claims` on: run by the synthesizer on the final summary, and by each member on its own.
  - **The final summary**:
    - cited by lookup, its unsourced statements counted;
    - strategy `synthesis`;
    - `chunks_covered`: the whole chapter when the synthesizer read it, and otherwise the most any member covered.
  - **Failures**:
    - a member failing midway through map-reduce, said with its step and tokens;
    - every member failing, leaving the local model alone;
    - `AllModelsFailedError`;
    - the synthesizer failing, after which `save()` and `summary_file()` refuse.
  - **The record and the file**: the saved record of contracts/records.md, its outcome among its keys; a single model's record exactly as today; `summary_file()`'s note for each outcome; the log event.
- [X] T031 [P] [US2] Tests in `tests/unit/test_library_rebuild.py` (FR-029, SC-006):
  - `reindex-all --regenerate-summaries` keeps a synthesized ensemble summary byte for byte, whichever model the synthesizer was, and lists it with contracts/records.md's line;
  - it writes again, with the local model, one that the local model wrote alone, its new record a local summary's;
  - it calls no cloud model.
- [X] T032 [P] [US2] Tests of the Summarization tab in `tests/unit/test_interface.py` (contracts/interface.md, "The Summarization tab"):
  - the notice;
  - the report for each outcome, with and without the chapter, and a line per failed member;
  - "The panel's summaries";
  - the download offered only with a final summary;
  - with the flag off, nothing new (SC-001).
- [X] T033 [P] [US2] Tests of `summarize --ensemble` in `tests/unit/test_commands.py` (contracts/interface.md, "summarize --ensemble"):
  - **Standard error**: the notice, the progress prefixed with each model, and the report line.
  - **Standard output**: the final summary, then the members'.
  - **`--save`** saves only a final summary.
  - **The synthesizer failing**: the members printed, nothing saved, status 1.
- [X] T034 [US2] Add the summary cases to `tests/integration/test_ensemble.py` and `ensemble_cases.yaml`, after T017, each model as the synthesizer (research.md R12, SC-005):
  - two summaries, whose synthesis keeps the type's sections and writes no citation;
  - two summaries that give different years for one event, without the chapter, whose synthesis gives neither year;
  - with `ENSEMBLE_*` exported, one summary end to end through the default panel.

### Implementation for User Story 2

- [X] T035 [P] [US2] Add `summary_synthesis_messages(...)` to `app/generation/prompts.py`, after T018, with the text of contracts/prompts.md, "A summary's synthesis", with and without the chapter, and the label of a summary that stopped at its limit (FR-019).
- [X] T036 [P] [US2] Make `chapter()`, `write()`, `summarize_with()` and `cite()` public in `app/generation/summarization.py`, with `summarize()` calling them, and add `kept(metadata)` in place of `cloud_written(provider)`, with no change for a single model's summary (research.md R9, R13). T029 passes, and the existing tests pass unchanged.
- [X] T037 [US2] New `app/generation/ensemble_summaries.py`, after T035 and T036 (contracts/services.md, "EnsembleSummarizer"; contracts/records.md; research.md R8, R9; FR-018 to FR-021, FR-028):
  - **`MemberSummary`**: data-model.md, `MemberSummary.index`, `MemberSummary.model`, `MemberSummary.provider`, `MemberSummary.outcome` (`answered` or `failed` only), `MemberSummary.summary`, `MemberSummary.failure` and `MemberSummary.seconds`.
  - **`EnsembleSummary`**: data-model.md, `EnsembleSummary.book_id` and the other fields it shares with `ChapterSummary`, `EnsembleSummary.members`, `EnsembleSummary.order`, `EnsembleSummary.synthesizer`, `EnsembleSummary.synthesizer_provider`, `EnsembleSummary.outcome` (never `all abstained`), `EnsembleSummary.final`, `EnsembleSummary.read_chapter`, `EnsembleSummary.synthesizer_failure` and `EnsembleSummary.total_seconds`.
  - **`EnsembleSummarizer.summarize()`, `save()` and `summary_file()`**.

  T030 passes.
- [X] T038 [US2] In `app/services/library_service.py`, `_regenerate_summaries` asks `kept(metadata)`, and lists a kept ensemble summary with contracts/records.md's line. T031 passes.
- [X] T039 [US2] In `app/container.py`, `Container` gains `ensemble_summaries: EnsembleSummarizer`, built in `assemble()` from the summarizer and the panel choices.
- [X] T040 [US2] In `app/interface/formatting.py` and `app/interface/summarization.py`, after T023 (FR-021, FR-025):
  - the Ensemble choice of T023 in this tab, its request routed by `container.panels.choose()` as T024 routes the Chat tab's;
  - the report lines;
  - "The panel's summaries": an accordion of one hidden box per model offered, built only with the flag on;
  - the download offered only with a final summary.

  T032 passes.
- [X] T041 [US2] In `app/main.py`, `summarize` takes `--ensemble`, and prints and saves as contracts/interface.md, "summarize --ensemble", gives it, ending with status 1 when the synthesizer failed. T033 passes.
- [X] T042 [US2] Run `make lint` and `make test`, then the summary cases of `tests/integration/test_ensemble.py` on the real models from the host (quickstart § 2), as T028 does for the answers, noting the same for T054.

**Checkpoint**: The ensemble summarizes chapters; its summaries are reported, saved, downloaded and
kept as the spec says.

---

## Phase 5: User Story 3 - Another panel or synthesizer for a request (Priority: P3)

**Goal**: A tab's panel and synthesizer can be changed for its own requests, and the commands take
`--member` and `--synthesizer`, each replacing its own default. A provider added later is offered
in either role with no change to the ensemble.

**Independent Test**: The unit tests below; quickstart § 5's other panel and refusals on the
stack.

### Tests for User Story 3 (write first, and see them fail)

- [X] T043 [P] [US3] Tests in `tests/unit/test_interface.py` (FR-007, SC-008):
  - a panel or a synthesizer changed in one tab is used by that tab's requests only, and the other tab keeps its own;
  - a page load brings back the local model and the defaults;
  - the synthesizer's choices leave out the panel's members;
  - a request from a page left open across a restart that changed the settings, naming a model no longer offered, is refused with the models offered (Edge Cases). The notice following a change, and a refusal in its place, are US1's (T015).
- [X] T044 [P] [US3] Tests in `tests/unit/test_commands.py` (FR-008, SC-008):
  - `--member`, repeated, and `--synthesizer`, each replacing its own default, the notice naming the models used;
  - each refusal of contracts/services.md before anything is searched or sent, status 1;
  - `--member` or `--synthesizer` without `--ensemble`, refused by the service with status 1, before anything is searched or sent (FR-038).
- [X] T045 [P] [US3] Tests in `tests/unit/test_provider_kinds.py` (FR-005, FR-038, SC-009):
  - `FakeCloud`, registered only in the container's provider kinds, serves as a member and as the synthesizer in both tabs and both commands, with no change to the ensemble's modules;
  - a guard that `app/generation/ensemble.py`, `ensemble_answers.py` and `ensemble_summaries.py`, the tabs and the commands name no provider and no model.

### Implementation for User Story 3

- [X] T046 [US3] In `app/main.py`, `ask` and `summarize` take `--member`, repeated, and `--synthesizer`, which `argparse` only parses. They are passed to `container.panels.choose()`, which applies each alone and refuses either without `--ensemble` (contracts/interface.md, "The commands"; FR-038). T044 passes.
- [X] T047 [US3] In `app/interface/model_choice.py` (FR-007), the notice already following every change (T023):
  - the synthesizer's choices leave out the panel's members;
  - the tab's values reset with the page.

  T043 and T045 pass.

**Checkpoint**: Any offered model, from any provider, takes either role per request.

---

## Phase 6: User Story 4 - The ensemble measured on local models (Priority: P4)

**Goal**: Ensemble variants of local models in the benchmark, run phase by phase and recorded in
full, and the run that FR-032 fixes, read by its rule.

**Independent Test**: The unit tests below; quickstart § 9's sample run and refusal on the stack,
then the whole run.

### Tests for User Story 4 (write first, and see them fail)

- [X] T048 [US4] Tests in `tests/unit/test_benchmark.py`, with fake local models (contracts/benchmark.md; research.md R11; FR-030, FR-031):
  - **Checks before the run**: the `ensemble` block's schema, and each message of contracts/benchmark.md, "Checked before the run", a cloud name refused with no request made.
  - **The generation phases**: each member answers every question, then the synthesizer writes every final answer, then the judge scores them, in that order, as the fakes record.
  - **Shared answers**: a member's reply to a question is computed once and shared with its own variant, and the result says so.
  - **The letters' order**: drawn from `Random(f"{seed}:{question.id}")`, and the same in two runs.
  - **Failed rows**: a question whose members all failed, or whose synthesizer failed.
  - **The rows**:
    - an ensemble row's `members`, `outcome`, `order`, and each model's tokens and seconds;
    - every row's tokens, a single variant's too.
  - **The environment**: every member and synthesizer in `models`, and `ensemble_order`.
  - **`_cell`**: a list of mappings written as JSON, and a list of strings joined as today.
  - **Summarization**: the same phases, rows and records.

### Implementation for User Story 4

- [X] T049 [US4] In `app/evaluation/benchmark.py`, after T020 and T037 (contracts/benchmark.md; research.md R11). T048 passes. It holds:
  - **`EnsembleVariant`**, per data-model.md, `EnsembleVariant.members` and `EnsembleVariant.synthesizer`, and `VariantConfig.ensemble`;
  - **`_check_variants()`**, run before `_describe_environment()`;
  - **The phases** of "How it runs", for generation and summarization. The members answer through `read_reply()` and `check_abstention()`, and the synthesis comes from T020's synthesis function and from `EnsembleSummarizer`'s, with local providers built by `create_llm_provider()` and `Panel.local` set to `None`;
  - **The rows and the environment** of "What it records";
  - **`_cell`**.
- [X] T050 [P] [US4] New `specs/013-llm-ensemble/benchmarks/experiments/ensemble_generation.yaml` and `ensemble_summarization.yaml`, with the text of contracts/benchmark.md, "The run" (FR-032).
- [X] T051 [US4] Run the measurement on the running stack, which keeps the library, as `specs/013-llm-ensemble/quickstart.md` § 3 and § 9 give it, and record it in `docs/benchmark-results.md` (FR-032, SC-010). This is the first task that changes the stack:
  1. **Before the branch's code goes in**, save `main`'s `doctor` output, as quickstart § 3 does first, into `~/ensemble-checks/doctor-main.txt`. T052 compares with it (SC-001).
  2. Put the branch's code in, and restart the app (quickstart § 3).
  3. Restore the benchmark as the README says, with this feature's experiments.
  4. Pull the models, and validate the dataset.
  5. Run a copy that names a cloud model, and see it refused.
  6. Run a sample with `--limit 1`.
  7. Run both experiments whole, with `--commit`.
  8. Run `benchmark-report --baseline gpt_oss_20b`, and read the rows.
  9. Apply FR-032's rule.
  10. Copy the results out, and record the run and its reading in `docs/benchmark-results.md`.

**Checkpoint**: The ensemble's effect on local models is measured, and its record says what the
README may claim.

---

## Phase 7: Polish & Cross-Cutting Concerns (the records, the stack)

**Purpose**: The records that make the feature done (Principle VIII), and the checks on the stack,
the library kept until the last.

- [X] T052 Run `specs/013-llm-ensemble/quickstart.md` § 3 to § 5, § 7 and § 8 on the running stack, keeping `book_001` (SC-001, SC-002, SC-006 to SC-008, SC-011):
  1. `main`'s `doctor` output, which T051 saved before any of the branch's code went in;
  2. the latest code put in again if it changed after T051, the app restarted, `list-books` showing `book_001`;
  3. § 4, the flag off: `doctor` unchanged, `ask --ensemble` refused;
  4. § 5, with the settings passed to each command: `doctor`'s row; the questions, the abstention, the summary saved and regenerated with its checksums unchanged; another panel; every refusal; the startup refusals;
  5. § 7, a member failing and a synthesizer failing;
  6. § 8, no key and no question in the logs and the library.

  Note each outcome against its success criterion, for T059.
- [X] T053 [P] Update `README.md` as research.md R14 and FR-035 say. A section, "Ensembles", after "Cloud models", says everything FR-035 lists, including:
  - what a startup refusal costs;
  - that the members already asked are billed;
  - that one provider's output goes to another, under each provider's terms;
  - that a local model can narrow the passages;
  - that a model is to pass the integration tests before it is picked;
  - what T051's run found, by FR-032's rule.

  "Questions", "Summaries", "Configuration", "Deployment notes", "Layout" and "Benchmarks" gain their lines.
- [X] T054 [P] Update `docs/decisions.md` as research.md R14 and FR-036 say: a section, "Ensembles", after "Cloud models", and a note where "a summary is written by one model" is recorded. It holds:
  - every decision FR-036 lists;
  - the rule fixed for reading the run, and what the run found (T051);
  - what each real model wrote as the synthesizer, the token ratios, and each change to the prompts with the reply that caused it (T028, T042);
  - whether the members of one provider shared its client;
  - T052's findings.
- [X] T055 Run `make lint-check` and `make test` (SC-012). Then, with `git diff main`, check two things:
  - **The existing tests are unchanged** (research.md R13, SC-001). Every test file that gains tests gained only tests: `tests/unit/test_question_answering.py`, `test_summarization.py`, `test_interface.py`, `test_commands.py`, `test_health_service.py`, `test_container.py`, `test_config.py`, `test_library_rebuild.py`, `test_benchmark.py` and `test_provider_kinds.py`. Any line removed or changed is explained, or undone. `tests/unit/test_model_choices.py`, which gains none, has no diff at all (T009).
  - **The history is untouched** (FR-037). `git diff main --stat -- specs/0{01..12}-*` lists nothing.
- [X] T056 **Ask the owner before this task.** It recreates the app container, which deletes the library: `book_001` and everything derived from it (`specs/013-llm-ensemble/quickstart.md` § 0, § 6). With the owner's go, run § 6's commands:
  1. copy the book's original out of the container, outside the repository;
  2. add the three settings to `.env`;
  3. `make up`, then `reset-everything`;
  4. add the book back, and `list-books`.

  Done by the owner on 2026-12-07: the app container has the three settings, and `list-books` shows `book_001` back, indexed, 831 chunks.
- [X] T057 The owner checks the tabs in the browser, as `specs/013-llm-ensemble/quickstart.md` § 6 gives it (SC-002, SC-008):
  - the Chat tab's choice, notice, boxes and synthesis;
  - a local member added;
  - the page reloaded;
  - the Research tab, the members' prompt included;
  - the Summarization tab's summary, panel and download.

  Then run `make test-integration` with the settings exported, so that SC-005 holds for the whole suite.

  The owner's first check, on 2026-12-07, passed but for what the members' boxes showed, which T060 to T066 change. The check was made again on the image built after them, and passed (T067). The owner then ran the integration suite with `.env` exported: 75 passed, 51 skipped, none failed, in 9 min (spec.md, SC-005).
- [X] T058 Delete the copies outside the repository, `~/a-era-das-revolucoes.md` from T056 and `~/ensemble-checks` from T051, once the owner has confirmed `book_001` back, unless the owner keeps them.

  Done on 2026-12-07: the book's copy was already gone, and `~/ensemble-checks` held only `doctor-main.txt`, whose comparison `docs/decisions.md` records.
- [X] T059 Add a "Results of the implementation" section to `specs/013-llm-ensemble/spec.md`, as `specs/012` has, with:
  - each success criterion's outcome;
  - the numbers of T028, T042, T051 and T052;
  - any prompt changed after the real models, and any fallback applied;
  - any correction made during implementation.

## Phase 8: The members in accordions, with their downloads (the owner's request of 2026-12-07)

**Goal**: The owner's check of the tabs found that the Chat tab didn't say which model wrote each member's answer, and that the Summarization tab didn't show who wrote the summaries or the members' summaries. Each member's answer or summary goes in an accordion of its own, titled with its model and closed until opened, with a download of its own; only the final one is open, and its download stays the main button (spec.md, Session 2026-12-07; FR-015, FR-016, FR-021, FR-025).

- [X] T060 Move the download's name helpers to `app/generation/downloads.py` (`file_name()`, `name_part()`), add `ModelChoices.origin_of()` in `app/generation/choices.py`, and let `ChapterSummarizer.summary_file()` take an `author`, a member's model at the end of the file's name, in `app/generation/summarization.py`.
- [X] T061 Add `AnswerFile` and `QuestionAnsweringService.answer_file()` in `app/generation/question_answering.py`, `EnsembleAnswering.answer_file()` and `member_file()` in `app/generation/ensemble_answers.py`, and `EnsembleSummarizer.member_file()` in `app/generation/ensemble_summaries.py`, each returning None when there is nothing to download (contracts/services.md, contracts/interface.md).
- [X] T062 Add `DOWNLOAD_JS`, `Download`, `build_download()`, `MemberView` and `build_member_views()` to `app/interface/common.py`, and the accordions' titles to `app/interface/formatting.py` (`member_writing_title()`, `member_title()`, `member_summary_title()`).
- [X] T063 In `app/interface/chat.py`, with the ensemble on: "Download the answer" under the sources, and an accordion for each model offered, its title and text streaming, its download offered once its member ended. In `app/interface/summarization.py`: an accordion for each member in place of "The panel's summaries", each with its download.
- [X] T064 Unit tests: in `tests/unit/test_interface.py`, the outputs counted again, the titles, the closed accordions, and the downloads of both tabs, the final one's and each member's, and when there is none; in `test_question_answering.py`, `test_ensemble_answers.py` and `test_ensemble_summaries.py`, the files' names, texts and notes. `make lint-check` and `make test`: 1,772 tests, all passing.
- [X] T065 Render both tabs in Chrome, headless, on fake models: the accordions' titles, closed and opened, and the four downloads, whose names and texts the browser saved as the services built them.
- [X] T066 Update `specs/013-llm-ensemble/spec.md` (stories 1 and 2, FR-012, FR-015, FR-016, FR-021, FR-025, SC-007, SC-012, the session of 2026-12-07, a correction), `contracts/interface.md`, `contracts/services.md`, `quickstart.md`, `research.md` R7, `data-model.md`, `README.md` and `docs/decisions.md`.
- [X] T067 **Ask the owner before this task.** `make up` rebuilds the image and recreates the app container, which deletes the library again: `book_001` and everything derived from it. With the owner's go, copy the book out, `make up`, `reset-everything`, add it back, and the owner checks both tabs again, as `quickstart.md` § 6 now gives it (T057).

  Done by the owner on 2026-12-07: the app runs the image with `app/generation/downloads.py`, `book_001` is back, indexed, and the owner's check passed: "Everything works as defined."

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies; T001 and T002 run in parallel.
- **Foundational (Phase 2)**: after Setup. It blocks every story.
- **US1 (Phase 3)**: after Phase 2.
- **US2 (Phase 4)**: after Phase 2.
  - T035 changes `app/generation/prompts.py` after T018.
  - T040 builds on T023's choice.
  - T034 extends T017's files.
- **US3 (Phase 5)**: after US1 and US2, whose tabs and commands it extends: T046 changes the options added by T026 and T041, and T047 the choice of T023.
- **US4 (Phase 6)**: after T020 and T037, whose synthesis it reuses. Its run, T051, can start once T049 and T050 are done, while Phase 5 goes on.
- **Polish (Phase 7)**: after every story. T056 to T058 come last, after the owner's go.

### Within Each Phase

- Tests first, seen to fail; then the implementation that makes them pass.
- The prompts and the public steps before the services that use them; the services before the container, the tabs and the commands.
- `app/container.py`, `app/main.py`, `app/interface/formatting.py` and `tests/unit/test_interface.py` are changed by several tasks, so those tasks don't run in parallel with each other.

### Parallel Opportunities

- **Phase 1**: T001 and T002.
- **Phase 2**: T003, T004, T006 and T007; then T005 after T003.
- **US1**: T013 to T017 together, then T018 and T019 together.
- **US2**: T029 to T033 together, then T035 and T036 together.
- **US3**: T043 to T045 together.
- **US4**: T050 beside T048 and T049.
- **Polish**: T053 and T054 together.

---

## Parallel Example: User Story 1

```bash
# The tests, each in its own file:
Task: "T013 Tests of the public steps in tests/unit/test_question_answering.py"
Task: "T014 New tests/unit/test_ensemble_answers.py"
Task: "T015 Tests of the Chat and Research tabs in tests/unit/test_interface.py"
Task: "T016 Tests of ask --ensemble in tests/unit/test_commands.py"
Task: "T017 New tests/integration/test_ensemble.py and ensemble_cases.yaml"

# Then the two independent pieces the service needs:
Task: "T018 synthesis_messages() in app/generation/prompts.py"
Task: "T019 The public steps in app/generation/question_answering.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 and Phase 2.
2. Phase 3: a question answered by the ensemble with the defaults, in the Chat tab and `ask`, and
   the synthesis checked on the real models (T028).
3. **Stop and validate**: the unit tests, quickstart § 2's answer cases, and § 5's questions on the
   stack.

### Incremental Delivery

1. Setup and Foundational: the settings, the rules and `doctor`'s row.
2. US1: answers. The MVP.
3. US2: summaries, saved, downloaded and kept.
4. US3: other panels per request, and providers to come.
5. US4: the measurement, which decides what the README may claim (FR-032).
6. Polish: the records, the stack, then the tabs after the owner's go.

The feature lands as one pull request, titled `feat:`, once every phase is done: the README can't
be written before the measurement (FR-035).

---

## Notes

- [P] tasks are in different files, with no dependency on an unfinished task.
- [Story] maps each task to its user story.
- See each test fail before implementing.
- `/speckit-converge` follows `/speckit-implement` until it reports "Converged" (`AGENTS.md`).
- Commit after each task or logical group, with conventional messages.
- Stop at any checkpoint to validate the story on its own.

## Phase 9: Convergence

- [X] T068 CRITICAL: move the rule of which models may be the synthesizer out of the tab: add a `PanelChoices` method in `app/generation/ensemble.py` that lists the models offered as synthesizer for a given panel, and have `synthesizer_choices` and `on_members_pick` in `app/interface/model_choice.py` only show what it returns, with a unit test in `tests/unit/test_ensemble_choices.py` per Constitution IV, FR-038 (contradicts)
- [X] T069 CRITICAL: rewrite the docstring of `ModelChoices.offered_list` in `app/generation/choices.py`, which this feature added and which names models as an example rather than to explain a workaround, so that it names none per Constitution I (contradicts)
- [X] T070 Say a member's failed summary as it happens: in the member task of `EnsembleSummarizer` (`app/generation/ensemble_summaries.py`), emit a progress line naming the member, its provider and why it failed, which the Summarization tab's progress and `summarize`'s standard error show, with a unit test in `tests/unit/test_ensemble_summaries.py` per FR-023 (partial)
- [X] T071 Complete `summarize --ensemble`'s report in `app/main.py`: each member's steps and time, and for a cloud model its tokens read and generated, as each accordion's report gives them, and the synthesis's steps; update the `summarize --ensemble` section of `contracts/interface.md` and `tests/unit/test_commands.py` per FR-021, SC-006 (partial)
- [X] T072 **The owner decides.** `devtools/.env.sample`'s provider block was rewritten beyond FR-004: Gemini's warning (on the free tier Google may use what it is sent, and people may read it) and the model-name notes were replaced by bare URLs, where `contracts/configuration.md` says the providers' lines stay as they are. Restore `main`'s provider lines in this feature, keeping the URLs beside them if wanted, or move that edit to a `chore:` change of its own per FR-004 (unrequested)
  Done with the owner's choice: `main`'s comments are back, the Gemini warning included, and the owner's URL lines stay beside them.
- [X] T073 Show an abstaining member's sources, time and tokens in its Chat tab accordion (`member_box` in `app/interface/formatting.py`), as `ask` prints them; update `contracts/interface.md` and `tests/unit/test_interface.py` per FR-015, US1/AC7 (partial)
- [X] T074 Keep the members' prompt when every member failed: record the messages sent to the members on `EnsembleAnswer` (`app/generation/ensemble_answers.py`), and have `members_prompt` (`app/interface/formatting.py`) show them in the `local alone` outcome, with a unit test per FR-026, SC-002 (partial)
- [X] T075 In the Research tab, when the local model answered alone, mark the "In context" column by the passages it was given (`answer.final.passages`), not the shared fit (`score_rows(answer)` in `app/interface/diagnostics.py`), with a unit test in `tests/unit/test_interface.py` per FR-026 (partial)
- [X] T076 Print a warning in `ask --ensemble` when the synthesis stopped at its token limit with text in it (`_print_ensemble_sources` in `app/main.py`), as the Chat tab's status does, with a unit test in `tests/unit/test_commands.py` per FR-014 (partial)
- [X] T077 Add the models offered to the startup refusals that leave them out: a member named twice and the synthesizer among the members (`app/generation/ensemble.py`), and more than one synthesizer, which also names neither name (`read_ensemble_settings` in `app/config/settings.py`); update `contracts/configuration.md`'s table and `tests/unit/test_ensemble_choices.py`, `tests/unit/test_config.py` per FR-003 (partial)
- [X] T078 Report and log a failed synthesis's tokens: a summary's `synthesizer_failure` keeps them, but the tab's report (`ensemble_summary_report` in `app/interface/formatting.py`), `summarize` (`app/main.py`) and the `chapter summarized by ensemble` event (`_log` in `app/generation/ensemble_summaries.py`) drop them, and an answer's synthesizer failure (`app/generation/ensemble_answers.py`, `failed_attempt(synthesizer, error)`) records none; with unit tests per FR-021, FR-025, FR-034 (partial)
  An answer's failed synthesis is a stream that broke, which reports no tokens, as a single model's failed answer records none (`question_answering.py`), so it logs null; `contracts/services.md` says so.
- [X] T079 Say in the Summarization tab's report, when every member failed, that the local model summarized alone (`ensemble_summary_report` in `app/interface/formatting.py`, `LOCAL_ALONE`), as `summarize`'s standard error does; update `contracts/interface.md` and `tests/unit/test_interface.py` per FR-024 (partial)
- [X] T080 Label a member's summary "which stopped at its token limit" only when a step that wrote its text was cut off, and not for a claim-check step, which writes none of it (`_as_written` in `app/generation/ensemble_summaries.py` reads `incomplete_steps > 0`), with a unit test per FR-019, contracts/prompts.md (partial)
- [X] T081 Record the synthesizer's own tokens and time in summary rows, `synthesis_prompt_tokens`, `synthesis_completion_tokens` and `synthesis_seconds`, as generation rows have them (`app/evaluation/benchmark.py`); update `contracts/benchmark.md` and `tests/unit/test_benchmark.py` per FR-031 (partial)
- [X] T082 Complete the reading of the measurement's rows in `docs/benchmark-results.md`, Ensembles, from the run's results in `benchmarks/results/` (`ensemble_generation_20261206T204648933383Z`, `ensemble_summarization_20261207T000531154524Z`): for answers, the synthesis's length beside its members', and the questions where a member was right and the synthesis wasn't; for summaries, the synthesis's length beside each member's per FR-032, SC-010 (partial)
  The one question where the synthesis scored far below members the judge scored right, `think_python_conceptual_02`, says what both said: the judge's noise, recorded as such.
- [X] T083 Complete SC-011's check on the running stack, after an ensemble request with a failing member: search the app's logs for the question's text, the answer's text and a passage of `book_001`, and the served page for any key; record the result in `specs/013-llm-ensemble/spec.md`'s Results per SC-011 (partial)
  Done with the owner's go: one paid request, the results in `spec.md`, SC-011.
- [X] T084 Justify or remove the refusal of an ensemble variant in a retrieval or performance experiment (`app/evaluation/benchmark.py`, "a {kind} experiment can't hold one"), which no contract or task calls for; if it stays, record it in `contracts/benchmark.md` and README's Benchmarks per FR-030 (unrequested)
  Kept, and recorded in `contracts/benchmark.md`, README's Benchmarks and `docs/decisions.md`.
- [X] T085 Name `specs/013-llm-ensemble/benchmarks/` where README's Benchmarks section lists where the experiments' last versions are (`README.md`, its opening paragraph). The constitution's Development Workflow keeps the same list: the owner amends it through `/speckit-constitution`, a PATCH, per Constitution VIII (partial)
  README done. The constitution's line is the owner's to amend, through `/speckit-constitution`.

## Phase 10: Convergence

- [X] T086 CRITICAL: have the service say how many answers the synthesizer gets: add the count, from the drawn order, to `FinalStarted` in `app/generation/ensemble_answers.py`, and have the Chat tab's status (`app/interface/chat.py`, `final_started_status` in `app/interface/formatting.py`) show it instead of counting the members whose answer isn't None; with a unit test in `tests/unit/test_ensemble_answers.py` per Constitution IV, FR-038 (contradicts)
- [X] T087 CRITICAL: have the rebuild's report say whether a kept summary was synthesized by the ensemble: `ReindexReport` in `app/services/library_service.py` carries that fact, and `kept_summaries_origin` in `app/interface/formatting.py` reads it instead of searching the listed lines for "(synthesized by "; with unit tests in `tests/unit/test_library_rebuild.py` and `tests/unit/test_interface.py` per Constitution IV (contradicts)
- [X] T088 Count the reply check in a benchmark row's tokens and time: `_replies` in `app/evaluation/benchmark.py` keeps the check's generation, which `check_abstention` (`app/generation/question_answering.py`) makes for a profile with `check_abstentions`, and a single variant's row and `_member_reply_row` add its tokens and seconds; update `contracts/benchmark.md` and `tests/unit/test_benchmark.py`. The recorded run left them out: say in `docs/benchmark-results.md`, Ensembles, "Cost", and in README's "Measured" paragraph, that its answer costs for `gemma4:12b`, `qwen3.5:9b` and the ensemble are lower bounds, without running it again, per FR-031 (partial)
  Done without running the benchmark again: the recorded figures are marked as lower bounds in `docs/benchmark-results.md` and README.
- [X] T089 Check, without a model, whether Gradio 6 runs a plain handler on after its page closes: a throwaway Blocks app in the scratchpad whose slow handler writes a file after a delay, its client closed midway. If it runs on, have the Summarization tab's ensemble request (`app/interface/summarization.py`, `EnsembleSummarizer` in `app/generation/ensemble_summaries.py`) ask no synthesizer once its page is gone, with a unit test; if it stops, record why the tab needs nothing in `contracts/services.md` per Edge Cases (a request abandoned midway), FR-011 (partial)
  Measured on Gradio 6.32 with a throwaway app and no model: with its page closed, a plain handler ran to its end and a generator stopped at its next yield. The tab's ensemble handler now yields at each line of `EnsembleSummarizer.stream()`.
- [X] T090 Stop the request events from putting the local model's tokens under the synthesizer's name: in the `local alone` outcome, `question answered by ensemble` (`_log` in `app/generation/ensemble_answers.py`) and `chapter summarized by ensemble` (`_log` in `app/generation/ensemble_summaries.py`) carry no tokens for a synthesizer that wasn't asked, the local model's own event (`question answered`, `chapter summarized`) keeping them; update `contracts/services.md`'s log events and add unit tests per FR-034 (contradicts)
- [X] T091 Log the local model's failure after every member failed: `_alone` in `app/generation/ensemble_answers.py` calls `stream_from([local])` with no earlier attempts, which raises without the `model failed` event a sequence's last failure writes (`question_answering.py`); log it with its provider, model and reason, and check that the summary path (`_alone` in `app/generation/ensemble_summaries.py`) logs it too, with unit tests per FR-024, FR-034 (partial)
- [X] T092 Complete `docs/benchmark-results.md`'s Reproducing section with the ensembles: `cp -r specs/013-llm-ensemble/benchmarks/. benchmarks/` and the `make benchmark EXPERIMENT=ensemble_generation` and `ensemble_summarization` lines, each with its time from the run; and add the copy to README's Benchmarks setup block, beside the other experiments' per contracts/benchmark.md ("The result goes into `docs/benchmark-results.md`"), Constitution VIII (partial)
- [X] T093 Give the members no letters when the synthesis prompt was never sent: on `PromptTooLongError`, the answer's `order` (`_synthesis` in `app/generation/ensemble_answers.py`) and the summary's (`_synthesis` in `app/generation/ensemble_summaries.py`) stay empty, and the members' log events are written without a letter, so `ask`, `summarize` and the Research tab show none; with unit tests per data-model.md (`letter_of`: "none when its answer wasn't sent"), FR-026 (contradicts)
- [X] T094 Show a failed member's time, `MemberAnswer.seconds`: in its Chat tab accordion (`member_box` in `app/interface/formatting.py`), its Research tab row (`formatting.py`) and `ask`'s line (`_print_member` in `app/main.py`); update `contracts/interface.md`, `tests/unit/test_interface.py` and `tests/unit/test_commands.py` per FR-015, FR-026 (partial)
- [X] T095 Show the members' accordions, and the "Asking …" status, only once the members are asked: when the search finds nothing or no passage fits, the Chat tab (`app/interface/chat.py`) shows no member as writing, however briefly. The service says when the members start (`app/generation/ensemble_answers.py`), and the tab only shows it; with a unit test in `tests/unit/test_interface.py` per Edge Cases (a search that finds nothing: "no member's accordion shows") (partial)
- [X] T096 Replace "side by side" with the accordions where the records still say it: `docs/decisions.md`, Ensembles ("The answers are shown side by side, for the reader"), and FR-035's item in `specs/013-llm-ensemble/spec.md`, as the 2026-12-07 correction did for the requirements it changed, per FR-035 (contradicts)
- [X] T097 Bring the design documents up to the code: in `data-model.md`, `EnsembleAnswer.member_messages` in its table, and the members' prompt read from it rather than from a member's `answer.messages`; in `contracts/services.md`, `PanelChoices.synthesizers(members)`, `ModelChoices.offered_list()`, and `defaults()`'s return type, `tuple[tuple[str, ...], str | None] | None`, per plan: data model, contracts (partial)

## Phase 11: Convergence

- [X] T098 Say whether the chapter's text went to the synthesizer when a summary's synthesis fails: `ensemble_summary_report` in `app/interface/formatting.py` (its synthesizer-failed branch) and `summarize`'s failure line in `app/main.py` read `EnsembleSummary.read_chapter` once a synthesis prompt was sent, "with the chapter's text" or "without it, which didn't fit", and say nothing went when none was sent; update the synthesizer-failed wording in `contracts/interface.md` and add unit tests (a synthesizer that declines at step 1 after reading the chapter, and one whose prompt didn't fit), per FR-009, FR-021 (partial)
- [X] T099 Stop calling a synthesis that was never sent a provider's rejection: a prompt too long for the synthesizer, in `_synthesis` of `app/generation/ensemble_answers.py` and of `app/generation/ensemble_summaries.py`, now reads "it rejected the request: the answers don't fit its context" through `failed_attempt()`'s `REJECTED`; give it words that say nothing was sent, such as "the answers don't fit its context, so nothing was sent", in the Chat status, the Summarization report, the Research tab's LLM row and `ask`'s and `summarize`'s error, and its own reason value in the logs if `FailureReason` needs one; update `contracts/services.md` (the "rejected: the answers don't fit its context" step and the summary steps) and the unit tests that assert the old words, per FR-025, Edge Cases (contradicts)
  Done with a new failure reason, `too long` (`FailureReason.TOO_LONG`), which only an ensemble's synthesis gives; `failed_attempt()` is unchanged, so a single model's sequence keeps its words (FR-033).
- [X] T100 Log the synthesizer's attempt on every path: `question answered by ensemble` and `chapter summarized by ensemble` carry the synthesizer's `reason`, and for a summary its `step`, when it failed, as `ensemble member finished` does for a member; and an answer whose caller stops reading after `FinalStarted` (a page closed mid-synthesis, `GeneratorExit` through `_synthesis` in `app/generation/ensemble_answers.py`) still logs the request's end, naming the synthesizer that was asked; update the log events table in `contracts/services.md` and add unit tests, per FR-034 (partial)
- [X] T101 Tie the local model's events to the request in `local alone`: `_alone` in `app/generation/ensemble_answers.py` calls `stream_from()`, which mints its own `execution_id`, so its `question answered` event can't be joined to the members' and the request's, while its `model failed` event (T091) can; pass the request's id through, check `_alone` in `app/generation/ensemble_summaries.py` for the same, and add unit tests, per FR-034 (partial)
- [X] T102 Give the failed members' lines in every final Chat status: `ensemble_status` in `app/interface/formatting.py` returns before the `⚠️ <member> failed: <reason>` lines for `all abstained` and `synthesizer failed`, which `synthesized` and `local alone` append and the Summarization report gives for every outcome; append them, update the status table in `contracts/interface.md`, and add unit tests, per FR-023 (partial)
- [X] T103 Say in the Research tab that no model was asked when nothing was retrieved or nothing fitted: `ensemble_run_markdown` in `app/interface/formatting.py` falls through to an LLM row of just the synthesizer's name; word it as the other outcomes are, such as "none: nothing was retrieved, so no model was asked", and add a unit test, per FR-026 (partial)
- [X] T104 Show an abstaining member's invented citations in its Chat accordion: `member_box` in `app/interface/formatting.py` lists only the resolved citations of an abstention, while `_print_member` in `app/main.py` and `sources_markdown()` for an answer warn of the invented numbers; add the same warning, and a unit test, per FR-015, Edge Cases (partial)
- [X] T105 Match the language of the all-abstained sentence as the prompts match it: `all_abstained()` in `app/generation/ensemble_answers.py` looks the name up case included, so `ask --language portuguese` gets the English sentence while the members were told to write in Portuguese; match the configured names regardless of case, falling back to English only for a language it has no sentence for, and add unit tests, per FR-012 (partial)
- [X] T106 Give every benchmark row its tokens, failed rows included: in `app/evaluation/benchmark.py`, a failed ensemble summarization row keeps the members' totals in `prompt_tokens` and `completion_tokens` as a failed ensemble generation row does, a failed summary synthesis counts the tokens its finished steps spent (`synthesis_*` and the totals), and a single variant's failed row has the two fields, null when nothing is known; update `contracts/benchmark.md` and `tests/unit/test_benchmark.py`, per FR-031, contracts/benchmark.md (partial)
  The benchmark also gave members letters for a synthesis prompt that didn't fit, which the app stopped doing in T093; both its answer and summary syntheses now give none, as in the app.
- [X] T107 Say how long an ensemble's request takes in `README.md`, Ensembles, "Costs and time": the figures of the stack check in `docs/decisions.md` (38.8 s for an answer, 51.9 s for a summary with the owner's panel) beside the shape it gives now; and make "A request abandoned midway … never asks the synthesizer" say "if it hadn't been asked yet", per FR-035, FR-011 (partial)
- [X] T108 Correct the records that say what the code doesn't do: `docs/decisions.md`, Ensembles, "Refusals" (around line 968), and SC-008's result in `spec.md`, say which refusals list the models offered (the panel rules and a model not offered) and which don't (a panel or synthesizer without the ensemble, a flag that isn't `true` or `false`); `data-model.md`'s `synthesizer` row and `research.md` R1 say that empty entries are dropped and two names are refused, not that a comma stops the app; `data-model.md` says `ChapterSummary` gained `verification_cut_off` (T080), which no record saves, in place of "doesn't change"; `contracts/prompts.md` says the answers go as `PanelAnswer(text, abstained, cut_off)`, per FR-036, data-model.md, contracts (contradicts)

## Phase 12: Convergence

- [X] T109 Log the tokens of a reply that streamed to its end without usable text: when a member's or the answer synthesizer's reply finishes with no text, its whole limit spent on reasoning (`_usable_text` in `app/generation/question_answering.py` raises `GenerationError` after the stream's stats are known), keep its `prompt_tokens` and `completion_tokens` in its `Attempt` and in `ensemble member finished` and `question answered by ensemble`, which log null now, leaving a single model's events as on `main`; check a summary's failing step the same way; correct the "a stream that broke, which reports no tokens" reasoning in `docs/decisions.md` (Ensembles, "A failed synthesis's tokens…") and in the log events note of `contracts/services.md`; add unit tests, per FR-034 (partial)
- [X] T110 Write the members' letters to the log only once the synthesizer is asked: `_synthesis` in `app/generation/ensemble_answers.py` writes them before `yield FinalStarted(…)`, and in `app/generation/ensemble_summaries.py` before yielding "Writing the final summary…", so a page closed at that yield asks no synthesizer but logs letters for summaries or answers never sent; write them after that yield, with `log.abandon()` when the caller stops there; reorder step 4 of `EnsembleSummarizer` in `contracts/services.md`, which prescribes the old order against its own paragraph on closed pages; add unit tests closing each stream at that yield, per FR-034, data-model.md `letter_of` (partial)
- [X] T111 End every path of an ensemble request in `log.write_all()` or `log.abandon()`, an unexpected error included: in `stream()` of `app/generation/ensemble_answers.py` the `except BaseException` that abandons covers only the panel's loop, so an error after it and before the letters, such as a tokenizer's in `synthesis_prompt()`, leaves every member's event held and never written; cover the summary side's `stream()` the same way, and add unit tests, per FR-034 (partial)
- [X] T112 Show the Research tab's "The members' prompt, as sent to each" accordion only for an ensemble's answer: `app/interface/diagnostics.py` builds it with the flag on and shows it, empty, after a single model's answer, which the contract doesn't describe and `main` doesn't show; update `contracts/interface.md` and add a unit test, per FR-033, contracts/interface.md (unrequested)
- [X] T113 Correct the records that still say what the code doesn't do: `data-model.md` (the `PanelOptions` rules, "each refusal … naming the models offered: the ensemble enabled; …") and `research.md` R2 say the disabled-ensemble refusal lists the models offered; `docs/decisions.md`, Ensembles, says "Every startup refusal lists the models offered" (a flag that isn't `true` or `false` doesn't) and "A closed page stops only the generator, so the synthesizer is never asked" (only if it hadn't been asked yet, as README says since T107); the `PromptTooLongError` docstring in `app/errors.py` says a synthesis that doesn't fit fails "as a request its model rejected", which T099 changed, per FR-036, data-model.md, research.md (contradicts)

## Phase 13: Convergence

- [X] T114 Show a failed member's tokens when its reply came back without text, which T109 keeps in its `Attempt` but no view shows: its Chat accordion (`member_box` in `app/interface/formatting.py`), its Research tab row (`ensemble_run_markdown`) and `ask`'s failed line (`_print_member` in `app/main.py`), as a summary's failed member already shows its own; update the failed-member formats in `contracts/interface.md` and add unit tests, per FR-015, FR-026 (partial)
- [X] T115 Keep in the benchmark's rows the tokens of a reply or a run that failed after it was billed: in `app/evaluation/benchmark.py`, `_synthesis` drops a `GenerationError`'s `stats` when the synthesizer's answer came back without text, `_replies` stores a member's such answer as `None`, and the ensemble summarization's member loop stores a failed member's summary as `None`, losing the tokens its finished steps spent; write them into the member's fields, `synthesis_prompt_tokens` and `synthesis_completion_tokens`, and the row's totals, as the summary synthesis already does; count a single variant's failed row the same way, so the ensemble and its baselines compare alike, and correct `contracts/benchmark.md`'s "its error doesn't say what it spent"; add unit tests, per FR-031, contracts/benchmark.md (partial)
- [X] T116 Log a member whose own task ends with an unexpected error: in `app/generation/ensemble_answers.py` and `app/generation/ensemble_summaries.py`, `_member`'s task catches only `BookRagError` before `log.ended()`, so another exception reaches `in_parallel` as `_Crashed` and that member's `ensemble member finished` is never written, though its request was sent, against `contracts/services.md` step 6 ("Whatever ends the request, an unexpected error included, each member's event is written") and `docs/decisions.md`'s fourth review; write its event, outcome `failed`, with a reason that says the error was unexpected and never its text, before the error is raised in the request, and add unit tests for both sides, per FR-034 (contradicts)
- [X] T117 Correct the records that still say what the code doesn't do: the `ModelChoiceError` docstring in `app/errors.py` says every refusal lists the models offered, which the ensemble off and `choose()`'s two refusals don't; `contracts/interface.md`'s commands table gives `summarize --synthesizer` `ask`'s help ("the final answer"), where the code says "the final summary"; `research.md` R3 says a closed page means "the synthesizer is never asked" (only if it hadn't been asked yet), and R7's events lack `MembersAsked` and `FinalStarted`'s `answers`; `contracts/services.md` gives `ChapterSummarizer.write(llm, book, chunks, summary_type, language, report)`, where the code takes `write(run, book, chunks, summary_type, report)`; the `ChapterSummary` docstring in `app/generation/summarization.py` gives no `synthesis` strategy and says `chunks_covered` is the finished steps' chunks, which a synthesis replaces, and the `SummaryFile` docstring names neither a member's model in the file's name nor an ensemble's note, per FR-036, data-model.md, contracts/services.md, contracts/interface.md, research.md (contradicts)

## Phase 14: Convergence

- [X] T118 Log a `summarize --ensemble` interrupted once its synthesizer was asked: in `_synthesis` of `app/generation/ensemble_summaries.py`, a `KeyboardInterrupt` raised from `write_synthesis()` after the members' letters are written reaches `stream()`'s `log.abandon()`, which writes nothing more, so a synthesizer that was asked, and billed for its finished steps, leaves no request event, where the answer side writes `ensemble synthesis abandoned` (`_synthesis` in `app/generation/ensemble_answers.py`); write that event with `operation` `summarize_chapter`, the synthesizer, its provider, the time, and the tokens and step its run had reached, then re-raise; update the event's row and the paragraph "A summary closed while its members wrote asks no synthesizer" in `contracts/services.md`, and add a unit test in `tests/unit/test_ensemble_summaries.py`, per FR-034, docs/decisions.md ("the synthesizer's attempt is logged on every path") (partial)
- [X] T119 Test the views of the outcomes that only the services' tests cover: in `tests/unit/test_commands.py`, `ask --ensemble` when every member abstained (the all-abstained sentence printed on standard output, which isn't streamed, and `No member of the panel found an answer in the sources.`), when the local model answered alone (its start line and `Answered by … alone, after every member failed`), and when every model failed (the discard line, then `AllModelsFailedError`), and `summarize --ensemble` with a failed member (its `⚠️` line on standard error and its `failed` header on standard output) and with the local model alone (`Every member failed: …`); in `tests/unit/test_interface.py`, the Summarization tab's report when a synthesis step stopped at its token limit, and a member's accordion when one of its steps did, per SC-012, FR-021, FR-023, FR-024 (partial)
  The test of a failed member found the synthesis's start line saying "from 1 summaries" (`ensemble_summaries.py`); it says "from 1 summary" now.
- [X] T120 Say in `contracts/benchmark.md` what an ensemble row's time fields hold: a generation row's `total_seconds` and `tokens_per_second`, and a summarization row's `total_seconds`, `steps` and `incomplete_steps`, are the synthesis's alone (`_run_ensemble_generation` and `_run_ensemble_summarization` in `app/evaluation/benchmark.py`), the members' being in `members[].seconds`, while the row's `prompt_tokens` and `completion_tokens` add up the members' and the synthesizer's; the contract defines these keys only for a single variant, so `rows.csv` read across variants shows an ensemble as faster than its baseline, per FR-031 (partial)

## Phase 15: Convergence

- [X] T121 Make `Panel.local` say what the code does: `PanelChoices.resolve()` (`app/generation/ensemble.py`) builds the only `Panel`, always with `models.local`, which `ModelChoices.local` types as an `LLMProvider`, and the benchmark builds none (it calls `synthesize()`, and `synthesis_prompt()`/`write_synthesis()` with `PanelChoices.off()`), so the `None` that `data-model.md`'s `Panel` table and the `Panel` docstring give "in a benchmark, which runs no fallback" never happens, and the `local is None` branches of `_alone` in `app/generation/ensemble_answers.py` and of `_local_alone` in `app/generation/ensemble_summaries.py` can't run; type `local` as `LLMProvider`, drop those branches and the benchmark clause, and keep the unit tests passing, per data-model.md (contradicts)
- [X] T122 Correct the validation guide and the plan where they say what the code doesn't do: in `quickstart.md` § the questions, the second question, asked in Portuguese, ends with `all_abstained()`'s Portuguese sentence (T105), not `No member of the panel found the answer in the passages.`; in § the summary, `summarize --ensemble`'s report line on standard error names the synthesizer and its own tokens, each member's line with its tokens being printed under its header on standard output (contracts/interface.md, `summarize --ensemble`); in `plan.md`, Constitution Check II says `reindex-all`'s regeneration runs "inside its journaled operation as today", where it runs under the library lock after the rebuild's entry closes, as on `main` (bead iss-0w9), and Scale/Scope and the Source Code tree leave out `app/generation/downloads.py` (new, T060), `app/errors.py`, `app/generation/base.py`, `app/interface/common.py` and `app/utils/logging.py`, per plan.md, quickstart.md, FR-021, FR-012 (contradicts)

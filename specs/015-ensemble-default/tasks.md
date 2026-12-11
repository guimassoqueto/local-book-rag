---

description: "Task list for the tabs that open on the ensemble"
---

# Tasks: Tabs that open on the ensemble

**Input**: Design documents from `specs/015-ensemble-default/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. The constitution's Development Workflow asks for automated tests of every
significant component, and research.md R7 lists them. Each story's tests are written first and fail
until its implementation lands. Existing tests that assert today's opening state with the ensemble
off stay as they are, except where the summary type changes (T012).

**Organization**: By user story, in priority order. The setting and `PanelChoices.opens_tabs`
(Phase 2) come first, since every story reads them.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, and no dependency on an unfinished task.
- **[Story]**: the user story the task belongs to (US1 to US3).

---

## Phase 1: Setup

**Purpose**: A known starting point.

- [X] T001 Run `make lint-check` and `make test` (`app/`, `tests/unit/`) on `feat/ensemble-default`
  before any change, and note any failure that is already there, so that later runs aren't blamed
  for it.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The setting, read and refused at startup, and the service's answer to "do the tabs
open on the ensemble?" (research.md R1, R2).

**⚠️ CRITICAL**: Every story reads `PanelChoices.opens_tabs`.

- [X] T002 [P] Write tests in `tests/unit/test_config.py` for `read_ensemble_settings()` and
  data-model.md `EnsembleSettings.default`:
  - `true`, `TRUE` and ` true ` beside `ENSEMBLE_ENABLED=true` read as `True`;
  - unset, empty, `false` and ` FALSE ` read as `False`, with the flag on and off;
  - `ENSEMBLE_DEFAULT=yes` raises `ConfigurationError` with refusal A of
    contracts/configuration.md, word for word;
  - `ENSEMBLE_DEFAULT=true` with `ENSEMBLE_ENABLED` unset, empty or `false` raises refusal B, word
    for word;
  - an invalid `ENSEMBLE_ENABLED` beside an invalid `ENSEMBLE_DEFAULT` is refused with the flag's
    own message, as today;
  - with the flag off and `ENSEMBLE_DEFAULT=false`, `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER`
    are still not read.
- [X] T003 [P] Write tests in `tests/unit/test_ensemble_choices.py` for data-model.md
  `PanelChoices.opens_tabs`:
  - true for `create_panel_choices()` with `EnsembleSettings(True, members, synthesizer,
    default=True)`;
  - false with `default=False`;
  - false for `PanelChoices.off()`.
- [X] T004 Add `default: bool = False` to `EnsembleSettings` (data-model.md
  `EnsembleSettings.default`), and read it in `read_ensemble_settings()` in
  `app/config/settings.py`, as research.md R1 says:
  - the flag is read first; then `ENSEMBLE_DEFAULT`, before the early return;
  - refusals A and B are worded as contracts/configuration.md gives them;
  - the docstrings name the fourth setting.

  T002 passes.
- [X] T005 Add the read-only property `opens_tabs` to `PanelChoices` in
  `app/generation/ensemble.py` (data-model.md `PanelChoices.opens_tabs`), with a docstring citing
  FR-012. T003 passes.
- [X] T006 [P] Pass `ENSEMBLE_DEFAULT: ${ENSEMBLE_DEFAULT:-false}` to the app service after
  `ENSEMBLE_SYNTHESIZER` in `docker-compose.yml`. The comment above says that changing any of the
  four recreates the container, which empties the library (contracts/configuration.md).

**Checkpoint**: `make test` passes. The setting exists, and nothing shows it yet.

---

## Phase 3: User Story 1 - The Chat tab opens on the ensemble (Priority: P1) 🎯 MVP

**Goal**: With both settings on, the Chat tab opens on Ensemble on every page load: the Panel and
the Synthesizer shown with the defaults, the fallbacks hidden, the notice shown. The API's Model
default stays local.

**Independent Test**: Build the interface with the ensemble on and `default=True`. Run the Chat
tab's page-load handler, check what it sets, then ask with those values and check that the ensemble
answered.

### Tests for User Story 1

- [X] T007 [US1] Write tests in `tests/unit/test_interface.py`:
  - **The fixture.** `ensemble_interface()` gains a `default=False` parameter, passed to its
    `EnsembleSettings`.
  - **With `default=True`:**
    - exactly one page-load event has the Chat tab's Model, "If it fails, then", notice, Panel and
      Synthesizer as its outputs;
    - its handler returns the update that contracts/interface.md gives (data-model.md, "A tab's
      opening state"): Model `<ensemble>`; fallbacks hidden, with no choices and no value; Panel
      and Synthesizer shown; the notice shown, with the question's wording, equal to what
      `on_model_pick("<ensemble>", ["fc-a", "fc-b"], "fc-c")` shows;
    - the Model dropdown's own value stays `fake-llm`;
    - its `info` reads `The ensemble unless you pick another for this tab.`;
    - the Synthesizer's choices are every model outside the default panel;
    - `ask_ensemble()` with those values answers through the panel and the synthesizer.
  - **With `default=False`:** no page-load event outputs the Model, and its `info` is as today.
  - **Each load starts over.** Calling the handler again after `on_model_pick("fake-llm", ...)`
    still returns Ensemble.

### Implementation for User Story 1

- [X] T008 [US1] In `app/interface/model_choice.py`, give `ModelChoice` the field `opening`
  (data-model.md `ModelChoice.opening`): the page-load handler and its outputs, or `None`.
  - When `panels.opens_tabs` is true, `build_model_choice()` defines `on_page_load()`. It returns,
    in one update, Model `ENSEMBLE_CHOICE`, the fallbacks empty and hidden, the Panel and the
    Synthesizer shown, and `_notice(ensemble_notice_text(panels, default_members,
    default_synthesizer, subject))` (research.md R3; contracts/interface.md).
  - The Model is still built with `value=offered[0].name`, so that the API's default stays local
    (FR-010).
  - The Model's `info` follows contracts/interface.md.
  - The module's docstring names `specs/015-ensemble-default`.
- [X] T009 [US1] Add `choice: ModelChoice` to `ChatTab` in `app/interface/chat.py` (data-model.md
  `ModelChoice`, `ChatTab.choice`), with its docstring entry, and return the tab's `ModelChoice` in
  it.
- [X] T010 [US1] In `app/interface/gradio_app.py`, wire each tab's opening that isn't `None` with
  `interface.load(handler, outputs=outputs, api_visibility="private")`, starting with the Chat tab's
  (research.md R3: the tab builders don't hold the page). T007 passes.

**Checkpoint**: The Chat tab opens on the ensemble; the Summarization tab doesn't yet.

---

## Phase 4: User Story 2 - The Summarization tab opens on the ensemble and on comprehensive summaries (Priority: P2)

**Goal**: The Summarization tab opens as the Chat tab does, with the notice worded for a chapter,
and its summary type opens on `comprehensive` whatever the ensemble's settings.

**Independent Test**: Build the interface with the ensemble on and `default=True`. Run the
Summarization tab's page-load handler, and check its notice and the summary type's value. Then
build it with the ensemble off and check the summary type again.

### Tests for User Story 2

- [X] T011 [US2] Write tests in `tests/unit/test_interface.py`:
  - **With `default=True`:**
    - a second page-load event has the Summarization tab's Model, fallbacks, notice, Panel and
      Synthesizer as its outputs;
    - its handler sets them as T007's does, with the chapter's notice: the one
      `test_the_summarization_tab_offers_the_ensemble_with_a_notice_about_the_chapter` expects for
      a hand pick;
    - picking the local model in the Chat tab leaves the Summarization tab's opening untouched.
  - **The summary type.** "Summary type" opens on `comprehensive` with the ensemble on, off, and
    on with `default=True`. With `container.summaries.summary_types` patched to leave
    `comprehensive` out before `build_interface()`, it opens with no value.
- [X] T012 [US2] Check `tests/unit/test_interface.py` for assertions on the Summarization tab's
  opening type.
  - When the tasks were written, none asserted it: line 2202 lists the tab's labels, and the
    `"standard"` near lines 2328 and 2356 is a summary's type in test data. Those stay as they are.
  - If one has appeared since, update it to `comprehensive`.

### Implementation for User Story 2

- [X] T013 [US2] In `app/interface/summarization.py`:
  - add `choice: ModelChoice` to `SummarizationTab` (data-model.md `ModelChoice`,
    `SummarizationTab.choice`) and return the tab's `ModelChoice` in it;
  - open "Summary type" on `comprehensive` when `summary_types()` offers it, with no value
    otherwise, through a module constant beside `SAME_AS_BOOK` (research.md R4);
  - update the module's docstring.
- [X] T014 [US2] In `app/interface/gradio_app.py`, add the Summarization tab's opening to the
  wiring of T010. T011 and T012 pass.

**Checkpoint**: Both tabs open on the ensemble with both settings on, and the Summarization tab on
`comprehensive` in every case.

---

## Phase 5: User Story 3 - The default stays the owner's, and only the tabs' (Priority: P3)

**Goal**: The commands and the tabs' HTTP API keep the local model as their default whatever the
setting says, and `doctor` shows whether the tabs open on the ensemble.

**Independent Test**:
- With `default=True`: the API's description gives the local model as both endpoints' Model
  default; `ask` and `summarize` without `--model` or `--ensemble` go to the local model; `doctor`'s
  row says the tabs open on it.
- On the running stack: the integration test reads the same defaults.

### Tests for User Story 3

- [X] T015 [US3] Write tests in `tests/unit/test_interface.py`:
  - with `default=True`, `interface.get_api_info()` gives `fake-llm` as the Model parameter's
    `parameter_default` for `/ask` and `/summarize` (FR-010; research.md R3);
  - no page-load handler is a named endpoint;
  - `/summarize`'s summary type defaults to `comprehensive`.
- [X] T016 [P] [US3] Write tests in `tests/unit/test_commands.py`. With a container whose
  `EnsembleSettings` has `default=True`:
  - `ask` and `summarize` without `--model` or `--ensemble` call the local model only, and no fake
    cloud model;
  - `summarize` writes a `standard` summary (FR-009).
- [X] T017 [P] [US3] Write tests in `tests/unit/test_health_service.py`:
  - with `default=True`, the `ensemble` row ends with `; the Chat and Summarization tabs open on
    it`;
  - with `default=False`, the row is as today (contracts/interface.md, `doctor`).
- [X] T018 [P] [US3] Write an integration test in `tests/integration/test_interface.py`:
  - read the running app's API with `client.view_api(return_format="dict", print_info=False)`;
  - check that the Model parameter of `/ask` and `/summarize` defaults to
    `load_settings(EnvironmentSettings().config_dir).llm.model`, whatever the stack's
    `ENSEMBLE_DEFAULT` (FR-010, SC-004).

### Implementation for User Story 3

- [X] T019 [US3] In `HealthService._ensemble()` in `app/services/health_service.py`, append
  `; the Chat and Summarization tabs open on it` when `self._panels.opens_tabs` is true (research.md
  R6). T017 passes.
- [X] T020 [US3] Run T015's and T016's tests (`tests/unit/test_interface.py`,
  `tests/unit/test_commands.py`). They pass without further code, since the Model is still built
  on the local model (T008) and the commands don't read `opens_tabs`. If either fails, fix the code
  it names, not the test.

**Checkpoint**: Every story works, and nothing that shows no notice defaults to a cloud model.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: The records (Principle VIII), the owner's configuration, and the checks on the
running stack.

- [X] T021 [P] Add `ENSEMBLE_DEFAULT=false` after `ENSEMBLE_SYNTHESIZER` in `devtools/.env.sample`,
  with its comment, and amend the block's opening comment, as contracts/configuration.md gives them
  (FR-003).
- [X] T022 [P] Update `README.md` (FR-014):
  - **Cloud models, What goes where**: "The local model stays the default, on every page load and
    in every command" becomes the default unless `ENSEMBLE_DEFAULT` opens the tabs on the ensemble.
  - **Ensembles**: the `dotenv` sample gains `ENSEMBLE_DEFAULT`. "The settings" says what it does:
    it needs the flag; the commands and the tabs' HTTP API stay local; it is refused at startup
    when wrong; it takes `make up`. "Each request still picks it, and the local model stays the
    default" is corrected. The `doctor` sentence mentions the row's new ending.
  - **Summaries**: the Summarization tab opens on `comprehensive`, and `summarize` defaults to
    `standard`.
  - **Configuration**: "The ensemble's three settings" becomes four, naming `ENSEMBLE_DEFAULT`.
- [X] T023 [P] Update `docs/decisions.md` (FR-015):
  - **Cloud models**: the first paragraph's "That is the user's choice each time, not a setting
    left on" now admits the owner's setting for the tabs, citing constitution 3.2.0.
  - **Ensembles**: the opening's "Opt-in twice" says the second opt-in can be made once, for the
    tabs.
  - **A new bold-led paragraph in Ensembles** on why:
    - the tabs open on the ensemble through a page-load event, so that the API's default stays
      local and the notice shows with the pick (research.md R3);
    - the commands and the API keep the pick on each request: a caller that sees no notice;
    - no benchmark decided it (research.md R5);
    - the Summarization tab opens on `comprehensive` by the owner's choice, while `summarize`
      keeps `standard` (research.md R4).
- [X] T024 Remove the Sync Impact Report comment from the top of
  `.specify/memory/constitution.md` (constitution, Governance: Amendments).
- [X] T025 Run `make lint` and `make test` (`app/`, `tests/unit/`; quickstart.md § 1). Fix what
  fails.
- [X] T026 Set the owner's `.env` lines as contracts/configuration.md, "The owner's `.env`", gives
  them. Edit only those keys, with `sed` on each key's line, and never print the file, which holds
  the providers' API keys. Then show only the changed lines, with
  `grep -E '^(ANTHROPIC|OPENAI|GEMINI)_MODELS|^ENSEMBLE_' .env`.
- [X] T027 Run quickstart.md § 2 against the running stack: the two refusals, `doctor`'s row, and
  `ask` staying local. It recreates nothing.
- [X] T028 **Only with the owner's go-ahead**, since `make up` empties the library: run
  quickstart.md § 3. That covers the originals copied out, `make up`, the books added back, the
  tabs checked by hand, and the API's default read through `gradio_client`. Then run § 4,
  `make test-integration`.
- [X] T029 Record what T025 to T028 showed under a "Results of the implementation" section at the
  end of `specs/015-ensemble-default/spec.md`. Note anything that departed from the plan, as
  `specs/013` and `specs/014` did.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: after Setup. It blocks every story: each reads `opens_tabs`.
- **US1 (Phase 3)**: after Phase 2.
- **US2 (Phase 4)**: after Phase 2. T014 extends T010's wiring in the same file, so it goes after
  T010. T011 and T012 share `tests/unit/test_interface.py` with T007.
- **US3 (Phase 5)**: after Phase 2.
  - T019 needs only T005.
  - T015 and T020 check what T008 built, so they go after US1.
  - T018 can be written any time, but runs only against the stack (T028).
- **Polish (Phase 6)**: T021 to T024 can start after Phase 2. T025 comes after every code task.
  T026 to T028 come after T025, and T029 last.

### Within Each Story

- Tests first, failing; then the implementation that makes them pass.
- `tests/unit/test_interface.py` is shared by T007, T011, T012 and T015: those run one after
  another.

### Parallel Opportunities

- Phase 2: T002, T003 and T006 together; then T004 and T005, which are different files.
- Phase 5: T016, T017 and T018 together, in three different test files; T019 beside them.
- Phase 6: T021, T022, T023 and T024 together, in four different files.

---

## Parallel Example: Phase 5 (User Story 3)

```text
Task: "T016 Commands keep the local model and standard with default=True, in tests/unit/test_commands.py"
Task: "T017 doctor's ensemble row with and without the default, in tests/unit/test_health_service.py"
Task: "T018 The running app's API defaults to the local model, in tests/integration/test_interface.py"
Task: "T019 The ensemble row says the tabs open on it, in app/services/health_service.py"
```

## Parallel Example: Phase 6 (Polish)

```text
Task: "T021 ENSEMBLE_DEFAULT in devtools/.env.sample"
Task: "T022 README.md: Cloud models, Ensembles, Summaries, Configuration"
Task: "T023 docs/decisions.md: Cloud models, Ensembles"
Task: "T024 Remove the Sync Impact Report from .specify/memory/constitution.md"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 and Phase 2: the setting and `opens_tabs`.
2. Phase 3: the Chat tab opens on the ensemble.
3. **Stop and validate**: T007 passes, and the API's Model default is still the local model, which
   T015 checks once written.

### Incremental Delivery

1. Phase 2: the setting, refused when wrong, with nothing shown.
2. Add US1: the Chat tab.
3. Add US2: the Summarization tab and the summary type.
4. Add US3: `doctor`, and the tests that hold the commands and the API local.
5. Polish: the records, the owner's `.env`, and the stack checks. `make up`, which empties the
   library, waits for the owner's go-ahead (T028).

---

## Notes

- No task names a model in `app/`: the panel and synthesizer the tabs open with are
  `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER` (FR-011).
- `specs/013-llm-ensemble` isn't edited: this spec supersedes its FR-006 for this case
  (constitution VIII).
- Commit after each phase, with a conventional message of at most 72 characters. The pull
  request's title is `feat: …`.

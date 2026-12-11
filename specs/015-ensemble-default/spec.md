# Feature Specification: Tabs that open on the ensemble

**Feature Branch**: `feat/ensemble-default`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "Chat and Summarization tabs open on the ensemble, and Summarization
on comprehensive summaries (bead iss-4ug). With ENSEMBLE_ENABLED=true and the new
ENSEMBLE_DEFAULT=true (allowed by Principle I as amended), the Model choice in both tabs opens on
Ensemble instead of the local model. The Panel and Synthesizer show on load with the defaults from
ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER, the fallbacks stay hidden, and the ensemble's notice
shows before anything is sent. ENSEMBLE_DEFAULT is read with the other ensemble settings, takes
true or false, and is refused at startup when true without ENSEMBLE_ENABLED. When it is unset, the
tabs behave as today. The Panel keeps offering every model offered, the local one included. The
Synthesizer stays required and outside the Panel (specs/013-llm-ensemble FR-003), and offers every
other model. The owner's .env sets ENSEMBLE_MEMBERS=gemini-4-neon,gpt-6.2-sol,claude-opus-5-5 and
ENSEMBLE_SYNTHESIZER=claude-fable-5-2, and adds claude-fable-5-2, gpt-6.2-astra and
gemini-4-carbon to the allow-lists. No model name enters the code. The Summarization tab's Summary
type opens on comprehensive instead of standard. The commands keep their defaults: the local model
and --type standard. README and docs/decisions.md are updated: Cloud models ("the user's choice
each time, not a setting left on") and Ensembles ("Opt-in twice")."

## Context

Today, both tabs open on the local model on every page load (`specs/013-llm-ensemble` FR-006), and
the ensemble answers only a request that picks it: "Opt-in twice: `ENSEMBLE_ENABLED` offers it, and
each request picks it" (`docs/decisions.md`, Ensembles). The owner uses the ensemble for most
questions and summaries, and picks it again after every page load. The Summarization tab opens on
the `standard` type, which no recorded decision chose (`app/interface/summarization.py:41`), and
the owner wants `comprehensive`.

Constitution 3.2.0 amended Principle I to allow this: with `ENSEMBLE_DEFAULT=true`, beside
`ENSEMBLE_ENABLED=true`, the two tabs open on the ensemble, its notice shown from page load, and
the commands stay local unless a request names a cloud model or the ensemble. The reason the
commands keep the pick on each request applies to every caller that sees no notice: a script
calling the tabs' HTTP API (`ask` and `summarize`, which the tabs expose) reads no notice either.

The panel and the synthesizer the tabs open with are already settings: `ENSEMBLE_MEMBERS` and
`ENSEMBLE_SYNTHESIZER`, checked at startup against the models offered (`specs/013` FR-003). This
feature adds no rule to a panel: a panel of two or more models offered, the local one included,
and a synthesizer, required, among the models offered outside the panel.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The Chat tab opens on the ensemble (Priority: P1)

The owner has set `ENSEMBLE_ENABLED=true` and `ENSEMBLE_DEFAULT=true`, with the default panel
`gemini-4-neon`, `gpt-6.2-sol` and `claude-opus-5-5`, and the default synthesizer
`claude-fable-5-2`. They open the app and ask a question in the Chat tab without touching the model
choice: the ensemble answers it, and before they asked, the tab already said which provider would
get what.

**Why this priority**: It is the change the owner asked for: the ensemble without picking it on
every page load.

**Independent Test**: With both settings on, load the page, check what the Chat tab shows before
any request, then ask a question and check that the ensemble answered it.

**Acceptance Scenarios**:

1. **Given** both settings on and the owner's panel and synthesizer, **When** the page loads,
   **Then** the Chat tab's Model shows Ensemble; Panel shows `gemini-4-neon`, `gpt-6.2-sol` and
   `claude-opus-5-5`; Synthesizer shows `claude-fable-5-2`; the fallbacks are hidden; and the
   ensemble's notice names each member and the synthesizer with their providers, and what each
   gets.
2. **Given** the page just loaded, **When** the owner opens the Synthesizer list, **Then** it
   offers every model offered outside the panel: `claude-fable-5-2`, `gpt-6.2-astra`,
   `gemini-4-carbon` and the local model. The Panel list offers every model offered, the local one
   included.
3. **Given** the page just loaded, **When** the owner asks a question without changing anything,
   **Then** the panel answers it and the synthesizer writes the final answer, exactly as when
   Ensemble is picked by hand.
4. **Given** the page just loaded, **When** the owner picks the local model, or a cloud model with
   its fallbacks, and asks, **Then** the request goes to that model, as today, and the panel and the
   synthesizer are hidden.
5. **Given** the owner changed the model, the panel or the synthesizer, **When** the page is loaded
   again, **Then** the tab opens on the ensemble with the default panel and synthesizer.
6. **Given** the owner added the synthesizer to the panel, **When** they look at the Synthesizer,
   **Then** it is empty, and a question asked then is refused, saying to name the model that writes
   the final answer, until they pick one outside the panel, as today.

---

### User Story 2 - The Summarization tab opens on the ensemble and on comprehensive summaries (Priority: P2)

With the same settings, the owner opens the Summarization tab, picks a book and a chapter, and
generates the summary without touching the model or the type: the ensemble writes a comprehensive
summary.

**Why this priority**: The same need as the Chat tab's, for the other tab that asks a model; the
summary type is the owner's preferred length.

**Independent Test**: With both settings on, load the page, check the Summarization tab's model
choice, notice and summary type before any request, then generate a summary and check its type and
that the ensemble wrote it.

**Acceptance Scenarios**:

1. **Given** both settings on, **When** the page loads, **Then** the Summarization tab shows what
   the Chat tab shows (Story 1, scenario 1), its notice worded for a chapter, and Summary type shows
   `comprehensive`.
2. **Given** the page just loaded, **When** the owner generates a summary without changing the
   model or the type, **Then** the ensemble writes a comprehensive summary.
3. **Given** `ENSEMBLE_DEFAULT` unset, or the ensemble not enabled, **When** the page loads,
   **Then** Summary type shows `comprehensive` and Model shows the local model.
4. **Given** the owner picked the local model in the Chat tab, **When** they look at the
   Summarization tab, **Then** it still shows Ensemble: each tab keeps its own choice.

---

### User Story 3 - The default stays the owner's, and only the tabs' (Priority: P3)

The owner turns the default on and off in `.env`, and a mistake in it stops the app instead of
being ignored. Whatever it says, nothing that shows no notice sends to a cloud model unasked: the
commands and the tabs' HTTP API keep the local model as their default.

**Why this priority**: It keeps Principle I as amended: the ensemble is a default only where its
notice shows first, and only when the owner set it.

**Independent Test**: Start the app with each value of the setting, valid and not; with the
setting on, run `ask` and `summarize` without a model, call the tabs' `ask` and `summarize`
endpoints without a model, and check which model answered.

**Acceptance Scenarios**:

1. **Given** `ENSEMBLE_DEFAULT` unset, empty or `false`, **When** the page loads, **Then** both
   tabs open on the local model, as before this feature.
2. **Given** `ENSEMBLE_DEFAULT=true` and `ENSEMBLE_ENABLED` unset, empty or `false`, **When** the
   app starts, **Then** it stops, saying that `ENSEMBLE_DEFAULT` needs `ENSEMBLE_ENABLED=true`.
3. **Given** `ENSEMBLE_DEFAULT=yes`, **When** the app starts, **Then** it stops, saying that the
   setting takes `true` or `false`.
4. **Given** both settings on, **When** `ask` or `summarize` runs without `--model` or
   `--ensemble`, **Then** the local model answers, and `summarize` writes a `standard` summary.
5. **Given** both settings on, **When** a call to the tabs' `ask` or `summarize` endpoint names no
   model, **Then** the local model answers.
6. **Given** both settings on, **When** the owner runs `doctor`, **Then** its `ensemble` row says,
   beside the default panel and synthesizer, that the tabs open on the ensemble.

---

### Edge Cases

- `ENSEMBLE_DEFAULT=TRUE` or ` true `: read as `true`, as `ENSEMBLE_ENABLED` is (FR-001).
- `ENSEMBLE_DEFAULT=true` with a default panel or synthesizer that breaks `specs/013` FR-003: the
  app stops at startup on that fault, as today, before any tab opens.
- A request sent from a tab before its notice has shown, while the page is still loading: it MUST
  NOT go to the ensemble (FR-004).
- The owner picks Ensemble again after picking another model: the panel and the synthesizer show
  what they held, and the notice follows them, as today.
- The configuration offers no `comprehensive` summary type: the tab opens with no type picked, as it
  does today when `standard` is missing, and generating asks for one.
- A page loaded before a restart that changed the setting: it keeps what it showed until it is
  loaded again; the next request is checked against the running app's settings, as today.
- Every member fails, the synthesizer fails, every member abstains: as today (`specs/013`
  FR-023 to FR-025), whether the ensemble was picked by hand or opened on.

## Requirements *(mandatory)*

### Functional Requirements

#### The setting

- **FR-001**: The app MUST read a fourth ensemble setting from `.env`, `ENSEMBLE_DEFAULT`, which
  MUST take `true` or `false`, in any case and with spaces around it ignored, an unset or empty
  value reading as `false`, and any other value stopping the app at startup, naming the setting and
  the value. It MUST be read apart from the rest of the configuration, as the other three are, so
  that a benchmark's result and its configuration stay as they are.
- **FR-002**: `ENSEMBLE_DEFAULT=true` without `ENSEMBLE_ENABLED=true` MUST stop the app at startup,
  saying that `ENSEMBLE_DEFAULT` needs `ENSEMBLE_ENABLED=true`. This is the only setting read with
  the flag off: `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER` still aren't (`specs/013` FR-002).
- **FR-003**: `devtools/.env.sample` MUST list `ENSEMBLE_DEFAULT=false` beside the other three, with
  a comment saying that `true` makes the Chat and Summarization tabs open on the ensemble, that it
  needs `ENSEMBLE_ENABLED=true`, that the commands and the tabs' HTTP API stay local, and that
  setting or changing it takes `make up`, which recreates the app container and empties the
  library.

#### The tabs

- **FR-004**: With both settings `true`, the Chat and Summarization tabs MUST open on every page
  load with Ensemble picked, the panel and the synthesizer shown and filled in with the defaults,
  the fallbacks hidden, and the ensemble's notice for that panel and synthesizer shown, worded for
  the tab, as when Ensemble is picked by hand (`specs/013` FR-009). No request from a tab MUST go to
  the ensemble before its notice has shown. This replaces `specs/013` FR-006's "the local model
  MUST stay preselected on every page load" for this case only.
- **FR-005**: Everything else about the choice MUST stay as `specs/013` FR-007 has it: the user MAY
  pick another model, with its fallbacks, or change the panel or the synthesizer, before asking; a
  change holds for that tab's requests until the page is loaded again, doesn't change the other
  tab, and nothing keeps it across page loads, restarts or commands.
- **FR-006**: The panel MUST offer every model offered, the local one included, and the synthesizer
  every model offered outside the panel; a synthesizer MUST be named for a request to go to the
  ensemble. These are `specs/013` FR-003's and FR-007's rules, unchanged.
- **FR-007**: With `ENSEMBLE_DEFAULT` `false` or unset, both tabs MUST open on the local model, and
  look and work as before this feature, the summary type aside (FR-008).
- **FR-008**: The Summarization tab's summary type MUST open on `comprehensive` on every page load,
  whatever the ensemble's settings, when the configuration offers it, and with no type picked when
  it doesn't.

#### What stays local

- **FR-009**: The `ask` and `summarize` commands MUST keep their defaults whatever `ENSEMBLE_DEFAULT`
  says: the local model, unless a run names `--model` or `--ensemble`, and `summarize`'s
  `--type standard`.
- **FR-010**: A call to the tabs' HTTP API, `ask` or `summarize`, that names no model MUST go to the
  local model whatever `ENSEMBLE_DEFAULT` says: only the page opens on the ensemble, since a caller
  of the API sees no notice. A call that names the ensemble, a panel and a synthesizer MUST work as
  it does today.

#### Configuration, services and records

- **FR-011**: No model name MUST enter the code for this feature: the panel and the synthesizer the
  tabs open with are `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER` (Principle I).
- **FR-012**: Which choice a tab opens on, the ensemble or the local model, MUST come from the
  services, as every rule of a choice does; the tabs MUST only show it (Principle IV).
- **FR-013**: `doctor`'s `ensemble` row MUST say, beside the default panel and synthesizer, whether
  the tabs open on the ensemble.
- **FR-014**: `README.md` MUST say how the setting works where it explains the ensemble's settings,
  and correct what it says today about the default: "The local model stays the default, on every
  page load and in every command" (Cloud models, What goes where), "Each request still picks it,
  and the local model stays the default" (Ensembles, The settings), and "The ensemble's three
  settings" (Configuration). It MUST name the Summarization tab's opening type.
- **FR-015**: `docs/decisions.md` MUST record the departure and its reasons: in Cloud models, where
  the pick is "the user's choice each time, not a setting left on"; in Ensembles, where it is "Opt-in
  twice"; why the commands and the tabs' HTTP API stay local; and that the Summarization tab opens
  on `comprehensive` by the owner's choice, while `summarize` keeps `standard`.

### Key Entities

- **`ENSEMBLE_DEFAULT`**: the owner's choice, made once in `.env`, that the Chat and Summarization
  tabs open on the ensemble. `true` or `false`; `false` when unset; valid only beside
  `ENSEMBLE_ENABLED=true`.
- **A tab's opening choice**: what a tab shows on page load: the model, the panel and synthesizer
  when the model is the ensemble, the notice, and in the Summarization tab the summary type. It
  holds until the user changes it or the page is loaded again.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With both settings on, asking a question or generating a summary with the ensemble
  takes no pick after a page load, where it took one before; on every page load, both tabs show the
  configured panel and synthesizer, and the notice, before the first request.
- **SC-002**: With `ENSEMBLE_DEFAULT` unset or `false`, every check of the tabs' opening state
  that passed before this feature still passes, the summary type aside.
- **SC-003**: Every invalid configuration of the setting, an unknown value or `true` without the
  ensemble enabled, stops the app at startup with a message naming the setting: none is ignored.
- **SC-004**: With both settings on, no request reaches a cloud provider from a command run or an
  API call that names no model: zero, in every case tested.
- **SC-005**: On every page load, the Summarization tab's summary type is `comprehensive`.
- **SC-006**: Changing the panel or the synthesizer the tabs open with takes an edit of the settings
  alone, with no change to the application.

## Assumptions

- The owner's `.env`, outside the repository, sets `ENSEMBLE_ENABLED=true`,
  `ENSEMBLE_DEFAULT=true`, `ENSEMBLE_MEMBERS=gemini-4-neon,gpt-6.2-sol,claude-opus-5-5` and
  `ENSEMBLE_SYNTHESIZER=claude-fable-5-2`, and adds `claude-fable-5-2` to `ANTHROPIC_MODELS`,
  `gpt-6.2-astra` to `OPENAI_MODELS` and `gemini-4-carbon` to `GEMINI_MODELS`. Each of those models
  is offered once allowed: a provider's single profile covers every model in its allow-list.
- Changing `.env` takes `make up`, which recreates the app container and empties the library
  (Principle II): the owner adds the books again afterwards. The owner accepts the larger models'
  token cost.
- No benchmark decides these defaults (Principle VI): they choose which option a tab opens on, not
  how any option works, and an ensemble of cloud models can't be benchmarked, since benchmarks run
  on local models only (Principle I). Each option keeps the measurements it has.
- A call to the `summarize` endpoint that names no summary type takes what the tab opens on,
  `comprehensive`, as every input of the endpoint takes the tab's opening value; only the model is
  kept local (FR-010), since only it decides what leaves the machine.
- The Research tab, the Library tab and the benchmarks don't change.
- The constitution's 3.2.0 amendment lands in the same pull request as this feature.

## Results of the implementation, 2026-12-11

- **Unit tests and lint** (quickstart.md § 1): `make lint-check` passed, and `make test` ran 1,884
  tests, 33 more than on `main`'s code (1,851), all passing. With Gradio's warnings made errors,
  the tabs' tests still pass.
- **The commands, on the running stack** (§ 2): the branch's code ran in the app container beside
  `book_001`.
  - Both refusals stopped the command word for word as contracts/configuration.md gives them, with
    status 1.
  - `doctor`'s `ensemble` row ended with "the Chat and Summarization tabs open on it" only with
    `ENSEMBLE_DEFAULT=true`.
  - With it, `ask` without `--model` or `--ensemble` was answered by `gpt-oss:20b`, with nothing on
    standard error, where a cloud request says where it goes.
- **The owner's `.env`** gained the three models, the panel `gemini-4-neon`, `gpt-6.2-sol` and
  `claude-opus-5-5`, the synthesizer `claude-fable-5-2`, and `ENSEMBLE_DEFAULT=true`. Only those
  lines were edited, and the file was never printed.
- **The stack, rebuilt** (§ 3):
  - Before `make up`, the owner removed every container and image, so the library and Ollama's
    models went too, and the book's original couldn't be copied out first. The owner rebuilt the
    stack from the branch.
  - The app started with the new panel, which passed startup's checks, and `doctor` showed every
    allowed model answering.
  - `book_001` was added again from the owner's copy, `~/Documents/livros/02_a_era_das_revolucoes.md`:
    31 chapters and 831 chunks, as before.
- **The tabs, in headless Chrome:**
  - Both tabs opened on Ensemble, with the panel, the synthesizer, the notice worded for each tab,
    and no fallbacks; the Summarization tab on `comprehensive`.
  - The synthesizer offered `gpt-oss:20b`, `claude-fable-5-2`, `gpt-6.2-astra` and
    `gemini-4-carbon`. After a pick of the local model the panel hid, and a reload opened on
    Ensemble again.
  - A question asked without touching the model was synthesized by `claude-fable-5-2` from the
    three members' answers in 22.9 s.
  - A summary of chapter 1, "Front matter", was synthesized from three comprehensive summaries in
    13 s. It had 8 statements resembling no passage, which a chapter of title and copyright pages
    explains; the summary's path didn't change.
- **The API, on the running server:** `/ask` and `/summarize` give `gpt-oss:20b` as the Model's
    default, the owner's panel and synthesizer as theirs, and `comprehensive` as the summary type.
    No page-load event is an endpoint.
- **Integration tests** (§ 4), with the providers' settings exported: 128 passed, the new one on
  the API's defaults included, and 5 skipped because `bge-m3` isn't pulled. So the three models
  allowed for this feature passed the tests that a newly allowed model needs before it is trusted
  (README, Cloud models). No key was in their output.

### Corrections during implementation

- **The Model's update carries its choices.** `gr.Dropdown(value="<ensemble>")` alone made Gradio
  warn, on every page load, that the value isn't among the choices of the update. The opening
  passes the tab's choices with it.
- **One existing test changed with FR-002.** `test_with_the_flag_off_the_panel_and_the_synthesizer_are_never_read`
  expected only `ENSEMBLE_ENABLED` to be read with the flag off. It now expects `ENSEMBLE_DEFAULT`
  too, and still checks that the panel's two settings aren't read.
- **T012 found nothing to change.** No test asserted the opening summary type. The `"standard"`
  values the tasks pointed at are a summary's type in test data.
- **quickstart.md § 2 restarts the app**, to run the branch's code, though its opening said that
  sections 1 and 2 touch nothing that runs. The opening now says so; the library is kept.

# Implementation Plan: Tabs that open on the ensemble

**Branch**: `feat/ensemble-default` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/015-ensemble-default/spec.md`

## Summary

With `ENSEMBLE_DEFAULT=true` beside `ENSEMBLE_ENABLED=true`, the Chat and Summarization tabs open on
the ensemble. The Panel, the Synthesizer and the notice show from page load, and the commands and
the tabs' HTTP API stay on the local model. The Summarization tab opens on `comprehensive`. The
owner's panel and synthesizer are `.env` values; no model name enters the code.

- **The setting.** It is read with the ensemble's other three, and refused at startup when it isn't
  `true` or `false`, or is `true` with the flag off (R1). `PanelChoices.opens_tabs` says whether
  the tabs open on the ensemble (R2).
- **The tabs.** The Model is built on the local model, so the API's default stays local. A
  page-load event then picks the ensemble, shows the Panel and the Synthesizer, and shows the
  notice, all in one update (R3).
- **The summary type** opens on `comprehensive`, a constant of the tab; `summarize` keeps `standard`
  (R4).
- **`doctor`** says the tabs open on the ensemble (R6).
- **Records.**
  - `README.md` and `docs/decisions.md` say how it works, and why.
  - `devtools/.env.sample` and `docker-compose.yml` carry the setting.
  - The constitution's 3.2.0 amendment ships in the same pull request.

`research.md` holds the 8 decisions behind this.

## Technical Context

**Language/Version**: Python 3.13 (asdf), managed with uv.

**Primary Dependencies**: none added. Gradio 6.33.0, whose API publishes a component's value at
build as the default of an input a call leaves out (research.md R3).

**Storage**: none. Nothing in the catalog, the index or the files changes.

**Testing**: pytest through `make test` (unit, fake models) and `make test-integration` (the
running stack, through `gradio_client`).

**Target Platform**: the Docker Compose stack on Linux: the app, ChromaDB and Ollama containers.

**Project Type**: a single Python application, with a Gradio interface and a command line over the
same services.

**Performance Goals**: no new work on a request. A page load adds one event per tab, which contacts
no provider.

**Constraints**: no model name in `app/` (Principle I). The API's defaults stay local (FR-010).
Nothing reaches the ensemble before its notice shows (FR-004).

**Scale/Scope**:
- Code: about 8 files in `app/` and `docker-compose.yml`.
- Tests: 5 test files.
- Records: `README.md`, `docs/decisions.md`, `devtools/.env.sample`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Against constitution 3.2.0.

| Principle | Check | Status |
| --- | --- | --- |
| **I. Local-first** | A cloud provider gets a request only from a tab that `ENSEMBLE_DEFAULT` opened on the ensemble, with its notice shown in the same update (R3), or from a request that picks a cloud model or the ensemble, as today. Embeddings, reranking, benchmarks and judges are untouched. Without `ENSEMBLE_DEFAULT`, both tabs open on the local model. No command defaults to a cloud model. The API's Model default stays local (FR-010, R3). The setting is validated at startup (R1). No model is named in code: the panel and synthesizer are `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER`. No key is read or written by this change. | Pass |
| **II. The library** | No change to books, the catalog or the index, so no operation to journal. No volume or host folder. `quickstart.md` says that `make up` recreates the app container and empties the library, and copies the originals out before (R8). | Pass |
| **III. Index integrity** | No embedding, template, tokenizer or chunking change. The fingerprint is untouched. | N/A |
| **IV. One service layer** | `PanelChoices.opens_tabs` decides the opening (R2). The tabs and `doctor` show it. Every refusal stays in `PanelChoices` and `read_ensemble_settings()`. The summary type's opening value is a list's starting value, not a rule; the service still checks the type (R4). | Pass |
| **V. Real models and books** | No prompt, parser of model output, judge or ingestion change. FR-010 is checked on the running Gradio server by an integration test, and the tabs by hand on the stack (R7, quickstart § 3). | Pass |
| **VI. Measured** | No option changes what it produces, only which one a tab opens on, chosen by the owner in `.env`. An ensemble of cloud models can't be benchmarked (Principle I). No quality or speed claim is made (R5). | Pass |
| **VII. Traceable** | How answers and summaries are made, cited and abstained is unchanged: the ensemble opened on runs the same path as one picked by hand. Its citation accuracy and abstention behave as in `specs/013`. | Pass |
| **VIII. Recorded** | Tasks update `README.md` (Cloud models, Ensembles, Configuration, Summaries) and `docs/decisions.md` (Cloud models, Ensembles), from what they say today (FR-014, FR-015). `specs/013` isn't edited: this spec supersedes its FR-006 for this case. | Pass |

**Gate**: passes. No violation, so Complexity Tracking is empty.

**After Phase 1 design**:
- **I and IV, re-checked against the contracts.** The tab's opening update sets the Model, the
  Panel, the Synthesizer and the notice at once (contracts/interface.md). The API table keeps the
  Model's default local, and `opens_tabs` is the service's.
- **No new dependency, file format or stored data**: data-model.md lists none. The gate still
  passes.

## Project Structure

### Documentation (this feature)

```text
specs/015-ensemble-default/
├── spec.md
├── plan.md              # This file
├── research.md          # R1–R8
├── data-model.md        # the setting, opens_tabs, a tab's opening state
├── quickstart.md        # unit, commands, tabs after make up, integration
├── contracts/
│   ├── configuration.md # ENSEMBLE_DEFAULT, its refusals, compose, .env.sample, the owner's .env
│   └── interface.md     # the tabs' opening, the API's defaults, doctor's row
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── config/settings.py          # EnsembleSettings.default; read_ensemble_settings() reads and refuses it
├── generation/ensemble.py      # PanelChoices.opens_tabs
├── interface/
│   ├── model_choice.py         # the Model's info; ModelChoice.opening, the page-load handler
│   ├── chat.py                 # ChatTab.choice
│   ├── summarization.py        # SummarizationTab.choice; the summary type opens on comprehensive
│   └── gradio_app.py           # interface.load for each tab's opening
└── services/health_service.py  # doctor's ensemble row
docker-compose.yml              # ENSEMBLE_DEFAULT passed to the app container
devtools/.env.sample            # ENSEMBLE_DEFAULT=false, with its comment
README.md                       # Cloud models, Ensembles, Summaries, Configuration
docs/decisions.md               # Cloud models, Ensembles

tests/
├── unit/
│   ├── test_config.py          # the setting's values and refusals
│   ├── test_ensemble_choices.py
│   ├── test_interface.py       # the opening, the API's defaults, the summary type
│   └── test_health_service.py
└── integration/test_interface.py   # the running app's API defaults
```

**Structure Decision**: the existing single-project layout. The change follows the ensemble's own
seams from `specs/013`: settings, then `PanelChoices`, then the tabs and `doctor`.

## Complexity Tracking

No violation to justify.

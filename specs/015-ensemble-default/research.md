# Research: Tabs that open on the ensemble

Each decision below answers a question the spec left to the plan. None was left open.

## R1. The setting is read with the ensemble's other three, before the flag

**Decision.** `read_ensemble_settings()` (`app/config/settings.py`) reads `ENSEMBLE_DEFAULT` as it
reads `ENSEMBLE_ENABLED`: stripped, compared without case, unset or empty as `false`, anything but
`true` or `false` refused. The flag is read first, so a bad flag is still the first fault named.
Then `ENSEMBLE_DEFAULT=true` with the flag off is refused there, before the early return that skips
the panel's two settings. `EnsembleSettings` gains `default: bool = False`. `docker-compose.yml`
passes it to the app container as `${ENSEMBLE_DEFAULT:-false}`, beside the other three.

**Rationale.** The refusal belongs where the flag's own refusal is, at startup, contacting nothing
(FR-001, FR-002). The other two settings stay unread with the flag off (`specs/013` FR-002): only
this one has to be read then, to refuse it. Read apart from `Settings`, like the other three, it
changes neither a benchmark's result nor its configuration's hash.

**Alternatives considered.** Ignoring `ENSEMBLE_DEFAULT` with the flag off: a setting that does
nothing without saying so is what Principle I's "an unknown key is an error" exists to prevent.
Checking it in `create_panel_choices()`: that runs only with the flag on.

## R2. The service says whether the tabs open on the ensemble

**Decision.** `PanelChoices` gains `opens_tabs`, true when the ensemble is enabled and
`ENSEMBLE_DEFAULT` is on. The tabs read it, and `doctor` reads it (R6).

**Rationale.** Which choice a tab opens on decides what may leave the machine, so it comes from the
service that holds every other rule of a choice, as FR-012 and Principle IV ask. `off()` builds
default settings, so a deployment without the ensemble can't open on it.

## R3. The tabs open on the ensemble through a page-load event, not their components' values

**Decision.** The Model dropdown keeps the local model as its value when it is built. When
`opens_tabs` is true, `build_model_choice()` also returns an opening handler. `build_interface()`
runs that handler on every page load (`interface.load`, private to the API), and in one update it
sets:

- the Model to Ensemble;
- the fallbacks to empty and hidden;
- the Panel and the Synthesizer to shown, keeping the defaults they were built with;
- the notice to the ensemble's, for those defaults, worded for the tab.

The Model's `info` says what the tab opens on.

**Rationale.** Gradio publishes a component's value at build as the API's default for that input:
a call that leaves the input out gets it (`gradio/blocks.py`, `get_api_info`, "if a component has
an initial value, then that parameter is optional in the client and the initial value from the
config is used as default"). A Model built on Ensemble would send every API call that names no
model to the cloud, and FR-010 forbids that. The handler can't tell such a call from a pick: the
client fills the default in before sending. Built on the local model, with the page switched to the
ensemble when it loads, the API's default stays local and the page still opens on the ensemble.

The one update also keeps FR-004's promise. The notice shows in the same update that picks the
ensemble, so no request reaches the ensemble before its notice shows. A request sent before the
page has finished loading goes to the local model.

Setting the Model's value fires its `change` event, as a pick does. `on_model_pick` then returns
the same state the opening set. That costs one round trip and changes nothing.

**Alternatives considered.**
- **The Model built on Ensemble**: the API's default becomes the ensemble (FR-010).
- **A callable value** (`value=lambda: ...`): Gradio calls it once at build to fill the config
  (`components/base.py`, `get_load_fn_and_initial_value`). The API's default is the ensemble
  again.
- **Setting only the Model at load**, and leaving the rest to its `change` event: between the two
  updates, the Model shows Ensemble without its notice, and a request sent then would break
  FR-004.
- **Wiring the load inside `build_model_choice()`**: the tab builders don't hold the page, and
  Gradio offers no public way to reach it from inside a tab. Each tab's dataclass returns its
  `ModelChoice` instead, and `build_interface()`, which holds the page, wires both.

## R4. The summary type's opening value stays in the tab

**Decision.** The Summarization tab opens on `comprehensive` when `summary_types()` offers it, and
with no type picked when it doesn't, as it treats `standard` today. The value is a constant of the
tab. The `summarize` command keeps `--type standard` (FR-009). The `summarize` endpoint's default
type follows the tab, as the spec's Assumptions say.

**Rationale.** It is the value a list opens on, not a rule. The service still checks the type
asked for (`ChapterSummarizer`, "There is no summary type ..."), and the type decides nothing about
what leaves the machine. A setting in `config/generation.yaml` would add a key, validated at
startup, for a value the owner set once, and the command's default would then follow it or
contradict it.

## R5. No benchmark decides these defaults

**Decision.** No benchmark is run.

**Rationale.** Principle VI asks for a benchmark when a change alters what a request produces for
the same choice. Here every option works as it did: a question asked of the ensemble, of a cloud
model or of the local model gets the answer it got before. What changes is the option a tab opens
on, which the owner picks in `.env`. An ensemble of cloud models can't be benchmarked anyway:
benchmarks run on local models only (Principle I). The gain claimed is one pick fewer per page
load, which SC-001 counts.

## R6. `doctor` says the tabs open on the ensemble

**Decision.** `HealthService._ensemble()` (`app/services/health_service.py`) appends `; the Chat
and Summarization tabs open on it` to its row when `opens_tabs` is true. The row is unchanged
otherwise.

**Rationale.** It is where the owner already checks the ensemble's defaults without opening the
page (FR-013).

## R7. Tests, and the check on the running stack

**Decision.**

- **Unit tests (`make test`):**
  - `test_config.py`: every value of `ENSEMBLE_DEFAULT`, and the refusal without the flag.
  - `test_ensemble_choices.py`: `opens_tabs` with the ensemble on, off, and set by `off()`.
  - `test_interface.py`:
    - with `opens_tabs`, one page-load handler per tab, which picks the ensemble and shows the
      Panel, the Synthesizer and the notice, worded for each tab;
    - the `ask` and `summarize` endpoints' Model default stays the local model
      (`Blocks.get_api_info()`);
    - without `opens_tabs`, no such handler exists and the tabs are as before;
    - the summary type opens on `comprehensive`.
  - `test_health_service.py`: the row with and without the default.
- **Integration (`make test-integration`):** `tests/integration/test_interface.py` reads the running
  app's API description through `gradio_client`. Neither endpoint's Model may default to anything
  but the local model, whatever the stack's settings.
- **The running stack** is checked by hand, through `quickstart.md`.

**Rationale.** No prompt, parser of model output, judge or ingestion step changes, so Principle V
asks for no run on real models. The integration test proves FR-010 on the real Gradio server, which
the unit tests only approximate.

## R8. The library around `make up`

**Decision.** `quickstart.md` follows `specs/013` R15:

- **The commands' checks** run with `docker compose exec -e`, which builds the app from that
  environment alone and recreates nothing. That covers the startup refusals and `doctor`.
- **The tabs' checks** need the setting in the app's own environment, which takes `make up`. It
  recreates the app container and empties the library (Principle II). The quickstart says so first,
  copies the originals out, and adds them again after.
- **The owner's `.env`.** Only its non-secret lines change, edited without being printed, since the
  file holds the providers' keys: `ENSEMBLE_DEFAULT`, the two defaults, and the three allow-lists.

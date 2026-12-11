# Data model: Tabs that open on the ensemble

Nothing is stored: no catalog table, index, record or file changes. The entities are a setting
and the state a page opens in.

## `EnsembleSettings` (`app/config/settings.py`)

| Field         | Type              | Source                 | Meaning                                                  |
| ------------- | ----------------- | ---------------------- | -------------------------------------------------------- |
| `enabled`     | `bool`            | `ENSEMBLE_ENABLED`     | unchanged                                                |
| `members`     | `tuple[str, ...]` | `ENSEMBLE_MEMBERS`     | unchanged: the default panel, which the tabs open with   |
| `synthesizer` | `str \| None`     | `ENSEMBLE_SYNTHESIZER` | unchanged: the default synthesizer, likewise             |
| `default`     | `bool`, new       | `ENSEMBLE_DEFAULT`     | the tabs open on the ensemble; `False` when unset        |

**Validation** (startup, `read_ensemble_settings()`; messages in
[contracts/configuration.md](contracts/configuration.md)):

1. `ENSEMBLE_ENABLED` is `true`, `false`, empty or unset, in any case: as today.
2. `ENSEMBLE_DEFAULT` is `true`, `false`, empty or unset, in any case.
3. `ENSEMBLE_DEFAULT` true requires `ENSEMBLE_ENABLED` true.
4. With the flag on, `create_panel_choices()` checks the panel and synthesizer: as today
   (`specs/013` FR-003).

## `PanelChoices.opens_tabs` (`app/generation/ensemble.py`)

A read-only property: `enabled and settings.default`. It is false for `PanelChoices.off()`.

## A tab's opening state

What a tab shows on page load, built from `ModelChoices`, `PanelChoices` and the summary types:

| Component      | `opens_tabs` false (as today)  | `opens_tabs` true                                          |
| -------------- | ------------------------------ | ---------------------------------------------------------- |
| Model          | the local model                | Ensemble, set by the page-load event                       |
| If it fails    | hidden, empty                  | hidden, empty                                              |
| Panel          | hidden, the default panel      | shown, the default panel                                   |
| Synthesizer    | hidden, the default            | shown, the default; choices: every model outside the panel |
| Notice         | hidden                         | the ensemble's, for the defaults, worded for the tab       |
| Summary type   | `comprehensive` when offered   | `comprehensive` when offered                               |

**Transitions.** From the opening state, every pick works as it does today (`specs/013` FR-007).
A page load returns to the opening state. The API sees only the values the components were built
with, never the opening event's (research.md R3).

## `ModelChoice` (`app/interface/model_choice.py`)

Gains `opening`: the page-load handler and its outputs when `opens_tabs` is true, `None`
otherwise. `ChatTab` and `SummarizationTab` gain `choice: ModelChoice`, so that
`build_interface()` can wire each tab's opening to the page.

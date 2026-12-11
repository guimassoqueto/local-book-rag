# Contract: the tabs, the API and `doctor`

## The service

`PanelChoices.opens_tabs -> bool`: whether the Chat and Summarization tabs open on the ensemble.
True only when the ensemble is enabled and `ENSEMBLE_DEFAULT` is true. The tabs and `doctor` read
it; nothing in `app/interface` decides it.

## The tabs, with `opens_tabs` true

On every page load, each tab gets one update from its own page-load event, private to the API.
The update sets:

- **Model**: `<ensemble>`, shown as "Ensemble".
- **If it fails, then**: no choices, no value, hidden.
- **Panel**: shown; its value stays the default it was built with.
- **Synthesizer**: shown; its value stays the default, and its choices are every model offered
  outside the default panel.
- **Notice**: shown, with `ensemble_notice_text(panels, default members, default synthesizer,
  subject)`, the same text a hand pick of Ensemble shows. In the Chat tab it is worded for a
  question, in the Summarization tab for a chapter.

The Model's `info` reads `The ensemble unless you pick another for this tab.`, and, without
`opens_tabs`, as today: `The local model unless you pick another for this tab.`

From then on, every event works as today (`specs/013`, contracts/interface.md): picking another
model hides the panel and synthesizer, and picking Ensemble again shows what they held. Changing
the panel clears a synthesizer that has joined it. Asking with no synthesizer is refused.

## The tabs, with `opens_tabs` false

No page-load event is added. The tabs are exactly as before this feature, the summary type aside.

## The summary type

The Summarization tab's "Summary type" is built with `comprehensive` when `summary_types()` offers
it, and with no value otherwise, whatever `opens_tabs` is.

## The API

The `ask` and `summarize` endpoints keep their inputs, in their order. Their published defaults
are the components' values at build:

| Input       | Default, whatever `ENSEMBLE_DEFAULT` says                          |
| ----------- | ------------------------------------------------------------------ |
| Model       | the local model's name                                             |
| Panel       | the default panel (used only when the call names the ensemble)     |
| Synthesizer | the default synthesizer (likewise)                                 |
| Summary type (`summarize`) | `comprehensive` when offered                        |

A call that names `<ensemble>` works as today.

## The commands

`ask` and `summarize` are unchanged: the local model unless `--model` or `--ensemble`, and
`summarize --type standard`.

## `doctor`

The `ensemble` row, with `opens_tabs` true:

```text
ensemble  ok  members gemini-4-neon (Google), gpt-6.2-sol (OpenAI), claude-opus-5-5 (Anthropic); synthesizer claude-fable-5-2 (Anthropic); the Chat and Summarization tabs open on it
```

Without it, the row is as today. Providers are written with their labels, as today.

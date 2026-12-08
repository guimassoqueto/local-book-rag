# Implementation Plan: An ensemble of models for chat and summaries, opt-in

**Branch**: `feat/llm-ensemble` | **Date**: 2026-12-06 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/013-llm-ensemble/spec.md`

## Summary

A panel of models answers a question, or summarizes a chapter, each on its own and at the same
time. Then a synthesizer outside the panel writes the final answer or summary from theirs, checked
against the same passages or the same chapter. It is offered when a flag in `.env` is on, and picked
per request; without the flag, nothing changes.

- **Configuration.** `ENSEMBLE_ENABLED`, `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER` in `.env`,
  passed to the app container. They are read as the providers' settings are, and checked at startup
  against the models offered: a fault stops the app, naming the setting (R1). The owner's setup:
  `claude-opus-5-5` and `gpt-6.2-sol`, synthesized by `gemini-4-neon`.
- **The rules in one place.** `PanelChoices` holds the defaults, the panel's rules, the refusals and
  the notice, as `ModelChoices` holds a sequence's (R2).
- **Answers.**
  - One search, and one list of passages fitted for everyone (R4).
  - The members at the same time, in threads, their text streamed through the same filters, each
    reply read as a single model's (R3, R7).
  - The answers to the synthesizer under letters, shuffled, without names (R5).
  - Four outcomes beside `nothing retrieved`: synthesized, all abstained, local alone, synthesizer
    failed (R6).
- **Summaries.** Each member's whole summary at the same time; a synthesis with the chapter when it
  fits; the result cited by lookup (R8).
- **Surfaces.**
  - The Chat tab streams each member into a box of its own, then the synthesis (Clarifications Q4).
  - The Summarization tab shows the members' summaries.
  - The Research tab names the synthesizer and the members.
  - `ask` and `summarize` take `--ensemble`, `--member` and `--synthesizer`.
  - `doctor` shows the defaults (R7, R10).
- **Records.** A saved ensemble summary's record names every model, and `reindex-all` keeps it (R9).
  The README and `docs/decisions.md` gain a section each (R14).
- **Measurement.** Ensemble variants of local models in the benchmark, run phase by phase. The run
  compares `gemma4:12b` and `qwen3.5:9b`, synthesized by `gpt-oss:20b`, with each of the three
  alone, under a rule fixed before it runs (FR-032, R11).

**How.**
- **The single model's path doesn't move.** The ensemble reuses each model's steps through methods
  that the two services gain, and the existing tests pass unchanged (R13).
- **The real models first.** Each allowed model, and `gpt-oss:20b`, synthesizes cases written for
  the test, from the host, before the stack is touched. Two models of one provider run at once, to
  prove that they can share its client (R3, R12).
- **The library is kept** until the one `make up` that the tabs need, with the original copied out
  first (R15).

`research.md` holds the 15 decisions behind this.

## Technical Context

**Language/Version**: Python 3.13 (asdf), managed with uv.

**Primary Dependencies**:
- **None added.** The members' threads and their queue come from the standard library
  (`threading`, `queue`), as does the letters' order (`random`).
- **Unchanged**: Gradio 6.32.0, `anthropic` 2.14.0, `openai` 3.60.0, `google-genai` 3.6.1, Ollama's
  client with LlamaIndex, RAGAS, pydantic and pydantic-settings, tiktoken.

**Storage**:
- **A saved ensemble summary** gains an `ensemble` key in its JSON file (contracts/records.md).
  Every other record stays as it is, and no catalog, index or fingerprint changes.
- **Benchmark rows** of an ensemble variant gain the members' answers or summaries.
- No volume and no mount.

**Testing**: pytest.
- **`make test`.**
  - New: `tests/unit/test_ensemble_choices.py` (settings, the panel's rules, the notice),
    `tests/unit/test_ensemble_answers.py` (outcomes, events, parallelism, the prompt, failures) and
    `tests/unit/test_ensemble_summaries.py`.
  - `tests/fakes.py` gains a fake model that takes a set time, and one that fails after part of its
    text.
  - Extended: `test_config.py`, `test_container.py`, `test_question_answering.py`,
    `test_summarization.py`, `test_interface.py`, `test_commands.py`, `test_library_rebuild.py`,
    `test_health_service.py`, `test_benchmark.py`, `test_provider_kinds.py` (SC-009).
- **`make test-integration`.** New: `tests/integration/test_ensemble.py`, with its cases in
  `ensemble_cases.yaml` (R12). It runs every allowed model and `gpt-oss:20b` as the synthesizer,
  the default panel end to end, and two models of one provider at once.
- **On the stack**: `quickstart.md`.

**Target Platform**: The Docker Compose stack on the owner's Linux machine, an RTX 5060 Ti with
16 GB. An ensemble request reaches the panel's and the synthesizer's providers over HTTPS, and
Ollama for a local member or synthesizer; nothing at any other time. The stack runs v0.12.0, with
`book_001`, *A Era das Revoluções*.

**Project Type**: A single Python application: a Gradio interface and the `book-rag` commands, over
one service layer.

**Performance Goals**:
- **The flag off, or a single model picked**: no added work, and no request that `main` wouldn't
  make (SC-001).
- **A panel takes as long as its slowest member**, not as long as all of them (FR-011, SC-003).
  Each member's text streams from its first delta, and the synthesis from its own.
- **With the owner's setup**, about a minute per answer: Opus's answer, then Neon's synthesis
  (spec, Assumptions).

**Constraints**:
- **Nothing goes to a provider** unless the request picked the ensemble, after a notice that names
  every model and what each receives (FR-009, Principle I).
- **The ensemble names no model and no provider in code**, and a provider added later joins it
  unchanged (FR-005, SC-009).
- **One list of passages for everyone, and no prompt is ever cut** (FR-010, FR-013, Principle V).
- **No score or ranking** of the answers (FR-017).
- **Single-model requests, prompts and records unchanged** (FR-033).
- **Benchmarks stay local-only** (FR-030).
- **`devtools/.env.sample`** holds the owner's uncommitted edits, which the change keeps; the
  comment cut by #27 is iss-7ky's, not this feature's.
- **The history stays untouched**: `specs/001` to `specs/012` (FR-037).
- **The release**: a `feat:` title, so v0.13.0 unless another release comes first.

**Scale/Scope**:
- **New modules**: `app/generation/ensemble.py`, `ensemble_answers.py`, `ensemble_summaries.py`,
  `downloads.py`.
- **Changed modules**:
  - `app/config/settings.py`, `app/container.py`, `app/errors.py`;
  - `app/generation/base.py`, `choices.py`, `prompts.py`, `question_answering.py`,
    `summarization.py`;
  - `app/interface/model_choice.py`, `chat.py`, `summarization.py`, `diagnostics.py`,
    `formatting.py`, `common.py`;
  - `app/main.py`;
  - `app/services/health_service.py`, `library_service.py`;
  - `app/utils/logging.py`;
  - `app/evaluation/benchmark.py`.
- **Deployment**: `docker-compose.yml`, `devtools/.env.sample`.
- **Experiments**: `specs/013-llm-ensemble/benchmarks/experiments/`.
- **Records**: `README.md`, `docs/decisions.md`, `docs/benchmark-results.md`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Before research | After design |
| --------- | ----- | --------------- | ------------ |
| I. Local-first and model-independent | Nothing goes to a provider unless the request picked the ensemble: the flag only offers it, and the local model stays preselected (FR-006). The notice, before anything is sent, names each member and the synthesizer, and says that the synthesizer also gets the members' answers (FR-009). What is sent is what the request needs: the question and its passages, or the chapter, and to the synthesizer the members' answers, never their reasoning (R5). Embeddings, reranking, benchmarks and judges stay local: an ensemble variant naming a cloud model is refused before the run (FR-030, R11). The settings name models that an allow-list or `config/models.yaml` already offers, so a cloud model is still allowed only by its provider's allow-list (R1). They are validated at startup, and a fault stops the app (FR-003). No key is read or written by this feature. No code names or branches on a model or a provider; a unit test holds it (FR-005, SC-009). | Pass | Pass: contracts/configuration.md, contracts/services.md, contracts/prompts.md; R1, R2, R5, R11. |
| II. The library is never at risk | No operation on the books, the catalog or the index changes. Saving a summary writes where and how it does today, with one key more. `reindex-all`'s regeneration, under the library lock once the rebuild's journal entry has closed, as on `main` (whether it should be journaled is bead iss-0w9's), keeps a synthesized summary instead of rewriting it, so what the owner paid for is never replaced behind their back, and writes again with the local model one that the local model wrote alone, as it writes again a local summary after failed fallbacks (R9). The stack checks keep `book_001` until the one `make up` the tabs need, which `quickstart.md` § 0 and § 6 say deletes the library, `book_001` named, after copying its original out (R15). No volume or mount. Benchmark code reaches only `benchmarks/workspace` and the `bench_*` collections, as today. | Pass | Pass: contracts/records.md, quickstart.md § 0, § 6; R9, R15. |
| III. Index integrity | No embedding or chunking setting, template, tokenizer or metadata field changes; no reindex (FR-033). | Pass | Pass: data-model.md, Unchanged. |
| IV. One service layer | The panel's rules, the refusals, the notice, asking the members, the synthesis, the outcomes and the records live in `app/generation`, beside the two services they extend (FR-038, R2). The tabs and the commands read the choice, the panel and the synthesizer, and show the events and results. Even the commands' option combinations are the service's: `PanelChoices.choose()` refuses a panel or a synthesizer without the ensemble, and the ensemble with a model or fallbacks, as `ModelChoices.describe()` refuses fallbacks for the local model (`specs/008`); `argparse` only parses. | Pass | Pass: contracts/services.md, contracts/interface.md; R2, R7. |
| V. Verified on real models and real books | Two new prompts, whose replies the existing reader reads, run on the real models through `make test-integration` (FR-039, SC-005, R12): every allowed model of the owner's lists and `gpt-oss:20b`, as the synthesizer, on cases with a known outcome. Expected: citations that resolve, the invented claim dropped, the supported answer kept beside an abstention, the language asked for, sections without citations, contradictions left out without the chapter, no mention of the answers. Then the default panel end to end, and two models of one provider at once. On the real book, `book_001`, questions and a summary through the stack (quickstart.md §§ 5 to 7). Every prompt is fitted before it is sent, and one too long fails instead of being cut (R4). Every call goes through the providers in `app/generation`. No ingestion change. | Pass | Pass: contracts/prompts.md, quickstart.md § 2, §§ 5 to 7; R4, R12. |
| VI. Measured, not assumed | The feature is made for quality, so the plan names the measurement (FR-032, R11). The experiments are `ensemble_generation` and `ensemble_summarization`. The baseline is `gpt_oss_20b`, the synthesizer alone. The metrics are each benchmark's own, every difference read through its paired bootstrap interval, one that includes zero read as no difference. The rows are read before anything is concluded. What the README may claim follows a rule fixed in FR-032 before the run: at least one metric better and none worse, or no claim. No judge or metric changes, so none has to prove itself. A result records every member's and the synthesizer's digest, the letters' order and the seed it was drawn from, the answers shared with a member's own variant, and every model's tokens, so that a run can be repeated and its gain weighed against its cost (FR-031). No ingestion change, so no workspace needs deleting. | Pass | Pass: contracts/benchmark.md, quickstart.md § 9; R11. |
| VII. Every answer traceable to its passages | Every member and the synthesizer get the same numbered passages, so a citation means one passage everywhere (FR-010, R4). The synthesis is read by the same reader: citations resolved, invented numbers counted, the marker shown as an abstention, the reply check when its profile asks (FR-014). When every member abstains, no model writes an answer (FR-012). A summary's synthesis is cited by lookup, and its unsourced statements counted (FR-020). A regression shows in the generation benchmark's citation accuracy and abstention quality, and in the summaries' citation traceability, on the local ensemble (R11). | Pass | Pass: contracts/services.md, contracts/prompts.md; R4, R6, R11. |
| VIII. Decisions are recorded | Tasks update `README.md` ("Ensembles", and lines in "Questions", "Summaries", "Configuration", "Deployment notes", "Layout", "Benchmarks"), `docs/decisions.md` ("Ensembles", with the departure from `specs/008` FR-019), and `docs/benchmark-results.md` (R14). `docs/decisions.md` was read first. Its entries keep their reasons here: on fitting prompts and Ollama's cuts, the marker and the reply check, summary citations by lookup, one model per summary, the local model ending every sequence, `reindex-all` keeping a cloud summary, the judges' biases, and the benchmarks staying local. The delivered specs aren't edited. | Pass | Pass: R14. |

No violation: Complexity Tracking stays empty.

## Project Structure

### Documentation (this feature)

```text
specs/013-llm-ensemble/
├── spec.md
├── plan.md                 # this file
├── research.md             # R1–R15
├── data-model.md           # settings, panels, outcomes, events, answers, summaries, the variant
├── quickstart.md           # tests, the real models, the stack, every story, the measurement
├── contracts/
│   ├── configuration.md    # .env, Compose, .env.sample, startup refusals, doctor's row
│   ├── services.md         # PanelChoices, in_parallel, the two ensemble services, refactors, log events
│   ├── prompts.md          # the two synthesis prompts, and what they leave out
│   ├── interface.md        # the tabs, the Research tab and the commands, word for word
│   ├── records.md          # the saved record, reindex-all, the download's note
│   └── benchmark.md        # ensemble variants, phases, rows, and the run of FR-032
├── benchmarks/
│   └── experiments/        # ensemble_generation.yaml, ensemble_summarization.yaml (tasks)
├── checklists/
│   └── requirements.md
└── tasks.md                # /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── config/settings.py              # EnsembleSettings, read_ensemble_settings() (R1)
├── container.py                    # reads them; builds PanelChoices and the two ensemble services
├── errors.py                       # PromptTooLongError; GenerationError.stats, a reply's without text
├── generation/
│   ├── ensemble.py                 # new: PanelOptions, Panel, PanelChoices, outcomes, in_parallel (R2, R3, R6)
│   ├── ensemble_answers.py         # new: events, MemberAnswer, EnsembleAnswer, EnsembleAnswering (R4–R7)
│   ├── ensemble_summaries.py       # new: MemberSummary, EnsembleSummary, EnsembleSummarizer (R8, R9)
│   ├── downloads.py                # new: the downloaded files' names, a summary's, an answer's and each member's
│   ├── base.py                     # FailureReason.TOO_LONG, a synthesis that doesn't fit
│   ├── choices.py                  # ModelChoices.provider_of()
│   ├── prompts.py                  # synthesis_messages(), summary_synthesis_messages() (R5)
│   ├── question_answering.py       # fit_passages, reply_stream, parameters, stream_from: public (R13)
│   └── summarization.py            # chapter, write, summarize_with, cite, kept (R9, R13)
├── interface/
│   ├── model_choice.py             # Ensemble in the choice; the panel and the synthesizer (R7)
│   ├── chat.py                     # the members' boxes, the events (R7)
│   ├── summarization.py            # the panel's summaries; download only with a final summary
│   ├── diagnostics.py              # the Research tab for an ensemble answer (FR-026)
│   ├── formatting.py               # statuses, boxes, reports, the Research tab's rows
│   └── common.py                   # Download and MemberView, a member's accordion and its file
├── main.py                         # --ensemble, --member, --synthesizer (contracts/interface.md)
├── services/
│   ├── health_service.py           # the ensemble row (R10)
│   └── library_service.py          # regeneration asks kept() (R9)
├── utils/logging.py                # tagged(), a logging context: the local model's events under the request's ID
└── evaluation/benchmark.py         # EnsembleVariant; checks, phases, rows, environment; _cell (R11)

docker-compose.yml                  # the three settings
devtools/.env.sample                # the three settings, explained

tests/
├── fakes.py                        # a timed fake model; one that fails after part of its text
├── unit/
│   ├── test_ensemble_choices.py    # new: settings read, defaults checked, per-request rules, notices
│   ├── test_ensemble_answers.py    # new: outcomes, events, parallelism (SC-003), the prompt, failures
│   ├── test_ensemble_summaries.py  # new: members, synthesis with and without the chapter, records, file
│   ├── test_config.py              # read_ensemble_settings
│   ├── test_container.py           # startup refusals; the flag off builds nothing that shows
│   ├── test_question_answering.py  # unchanged results through the new public steps
│   ├── test_summarization.py       # likewise; kept()
│   ├── test_interface.py           # the choice, the boxes, the statuses, the Research tab; nothing with the flag off
│   ├── test_commands.py            # the options, their refusals by the service, the output, the exit status
│   ├── test_library_rebuild.py     # reindex-all keeps a synthesized summary, writes a local-alone one again
│   ├── test_health_service.py      # the ensemble row, and none with the flag off
│   ├── test_benchmark.py           # ensemble variants, refusals, phases, reuse, rows, environment
│   └── test_provider_kinds.py      # a fake provider kind as a member and as the synthesizer (SC-009)
└── integration/
    ├── test_ensemble.py            # new: each model as the synthesizer; the panel end to end; two of one provider
    └── ensemble_cases.yaml         # new: excerpt, members' answers and summaries written for the test

README.md, docs/decisions.md, docs/benchmark-results.md
```

**Structure Decision**: The existing application. The ensemble lives in `app/generation`, beside the
two services it extends and the sequences whose pattern it follows. The single-model services
expose the steps they already run, without changing them. The tabs, the commands, `doctor`,
`reindex-all` and the benchmark gain what they show or run; nothing above `app/generation` decides
a rule.

## Complexity Tracking

None.

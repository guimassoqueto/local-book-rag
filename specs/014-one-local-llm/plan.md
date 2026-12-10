# Implementation Plan: One local LLM

**Branch**: `feat/remove-gemma-qwen` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/014-one-local-llm/spec.md`

## Summary

`gemma4:12b`, `qwen3.5:9b` and `qwen3:14b` go from every live file, and `gpt-oss:20b` stays the
only local LLM:
- **Configuration.** Their three profiles go. A configuration or a variant that names one stops as
  any model without a profile does, and `pull-models --all` pulls no other LLM. No code is added
  for either.
- **Code and tests.** Comments keep their reasons without the names. Tests that used one as a
  second model use a made-up one. The devtool of `specs/002` goes with its test.
- **The reply check's proof.** It goes with its known replies. The check stays, on for the
  Anthropic profile.
- **The benchmark.** Its ensemble variants go, since one local LLM can't form a panel. A file that
  still sets `ensemble` is refused as an unknown field. What the single variants share with them
  stays as on `main`.
- **The host.** Three experiments lose the removed variants and are recorded in this spec's
  folder. The devtool's two experiments are deleted. Every result folder stays.
- **The records.** `README.md` and `docs/benchmark-results.md` stop naming the models. The
  constitution's pointer to the experiments names this spec's folder. `docs/decisions.md`
  deletes the decisions that explain only what went, rewords the lessons that stay, and records
  the removal.

**How.**
- **Removal by exact parts.** One module, one test file and one test data file are deleted. One
  module, `benchmark.py`, loses its ensemble's parts and keeps everything else (R1, R6, R7).
- **No new code.** Every refusal already exists (R8).
- **The same prompts and index.** Comments change and no prompt does; a dump on both trees proves
  it (R14).

`research.md` holds the 16 decisions behind this.

## Technical Context

**Language/Version**: Python 3.13 (asdf), managed with uv.

**Primary Dependencies**: Unchanged. No package is added or removed: the devtool and the
ensemble's benchmark code import nothing the rest of the application doesn't.

**Storage**:
- **The catalog, ChromaDB and the library's files**: unchanged (FR-010).
- **`config/models.yaml`**: three LLM profiles fewer.
- **The host's `benchmarks/`**: three experiments edited, two deleted, results kept (R9).

**Testing**: pytest.
- **`make test`**: one test file deleted, and seven changed. `test_benchmark.py` loses its
  ensemble tests and keeps the single variants' (R7). The refusals are tested with made-up names
  (R4, R8).
- **`make test-integration`**, on the real models, without the reply check's proof (R15).
- **A throwaway script** compares the prompts and the fingerprint's inputs on `main` and on the
  branch (R14).
- **`quickstart.md`** for the stack, the refusals, the host's files and the restore steps.

**Target Platform**: The Docker Compose stack on the owner's Linux machine, with an RTX 5060 Ti
with 16 GB, `gpt-oss:20b`, `qwen3-embedding:0.6b` and `Qwen3-Reranker-0.6B`. The stack has no
containers today.

**Project Type**: A single Python application: Gradio interface, command line, services.

**Performance Goals**: None new. Nothing on a request's path changes.

**Constraints**:
- **The same prompts**, byte for byte, for answers and their checks, summaries, the ensemble's
  syntheses and the judges (FR-009, SC-002).
- **The same library**: catalog, journal, lock, index and fingerprint untouched, and no reindex
  (FR-010, SC-006).
- **The same single variants**: an experiment without an ensemble variant runs and records as on
  `main`, but the variants' `ensemble: null` (FR-013, `data-model.md`).
- **The history untouched**: `specs/` but this folder, and `.specify/`'s records (FR-017).
- **The release**: `feat:` without `!`, v0.14.0 (FR-018, R16).

**Scale/Scope**:
- **The application**: one module changed in depth (`benchmark.py`), four in comments and
  docstrings, and `config/models.yaml`.
- **The tests**: two files deleted, eight changed.
- **The devtools**: one file deleted.
- **The records**: `README.md`, `docs/decisions.md`, `docs/benchmark-results.md`, and the
  constitution's amendment: its pointer, its version and its amendment date.
- **The host**: five experiment files.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Before research | After design |
| --------- | --------- | --------------- | ------------ |
| I. Local-first and model-independent | No inference call is added, and nothing goes to a cloud provider that didn't. Embeddings, reranking, benchmarks and judges stay on local models. The removed models were named only in configuration, comments and tests; the code in `app/` names a model only in comments that explain a workaround, and those lose the removed names (R3). Three profiles go and none is added, so a configuration naming a removed model stops at startup, as any model without a profile does (R2, R8). No setting is added. | Pass | Pass: `contracts/configuration.md`. |
| II. The library is never at risk | No operation on the books, the catalog or the index is added or changed. No volume or mount. `make up` recreates the containers, and quickstart § 5 says what that deletes: the library, the vectors and the models, all empty today. `make down` at the end removes the stack, and says so. The benchmark reaches only `benchmarks/workspace` and the `bench_*` collections, as before. The host's experiments are edited by hand, outside the application, and no result folder is deleted (R9). | Pass | Pass: quickstart § 5 and § 6. |
| III. Index integrity | No embedding or chunking setting, template, tokenizer or metadata field changes. `config/models.yaml` holds the embedding profiles, so the diff is read to touch only the LLM profiles and a cloud comment, and a dump of the fingerprint's inputs matches on both trees (R14). No reindex. | Pass | Pass: `data-model.md`, Stored, and unchanged. |
| IV. One service layer | No operation is added or moved. The refusals stay where they live: configuration in `Settings`, experiments in `load_experiment()` and `apply_overrides()` (R8). `app/main.py` and `app/interface` don't change. | Pass | Pass: `contracts/benchmark.md`. |
| V. Verified on real models and real books | No prompt, parser or judge changes: comments and docstrings do, and a dump of every prompt matches `main`'s (R14). `make test-integration` runs on `gpt-oss:20b`, `qwen3-embedding:0.6b` and `Qwen3-Reranker-0.6B`. The reply check's proof goes with the models it ran on. The check stays exercised on the Claude models by the cloud integration tests, as Cloud models records (R5). SC-004 reads an answer and a summary on *On Liberty*. Ingestion doesn't change. | Pass | Pass: quickstart § 5 and § 8. |
| VI. Measured, not assumed | No improvement is claimed and no default changes, so no comparison is needed. No judge or metric changes. The remaining experiments record the same fields as on `main`, but the variants' `ensemble: null`: `shared` and `ensemble_order` were written only for ensemble variants (R7, `data-model.md`). No variant's configuration changes, except that the removed ones go. | Pass | Pass: `contracts/benchmark.md`, What a run records. |
| VII. Every answer traceable | Answers, citations, the no-evidence path, the reply check and summaries' citations don't change: their code changes only in comments, and their prompts match `main`'s. A regression would show in `make test-integration` and in SC-004's reading of an answer's citations. The generation benchmark's citation accuracy and abstention quality, and the summary's uncited count, come from code this feature doesn't touch. | Pass | Pass. |
| VIII. Decisions are recorded | Tasks update `README.md` (R11), `docs/decisions.md`, which deletes, rewords and records the removal (R12), and `docs/benchmark-results.md` (R13). `docs/decisions.md` was read first for each behavior that stays and looks odd: the translated marker, the marker rule, the reply check, the translated headings and the reasoning switch (R3). The delivered specs aren't edited. The constitution's pointer is amended through `/speckit-constitution`, as Governance requires (R10). | Pass | Pass: `contracts/records.md`. |

No violation: Complexity Tracking stays empty.

## Project Structure

### Documentation (this feature)

```text
specs/014-one-local-llm/
├── spec.md
├── plan.md              # this file
├── research.md          # R1–R16
├── data-model.md        # what goes, what changes shape, what stays
├── quickstart.md        # tests, the search, the same as main, host files, stack, refusals, restore, records
├── contracts/
│   ├── configuration.md # models.yaml, a removed model, pull-models, the reply check
│   ├── benchmark.md     # the experiment file, refusals, what a run records, host files, restoring
│   └── records.md       # the search, README, decisions, benchmark results, constitution
├── benchmarks/
│   └── experiments/     # generation.yaml, summarization.yaml, performance.yaml (R9)
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── evaluation/benchmark.py            # the ensemble variants' parts go (R6); the rest stays (R7)
└── generation/
    ├── prompts.py                     # two comments (R3)
    ├── question_answering.py          # a comment and a docstring (R3)
    ├── ensemble_answers.py            # synthesize()'s docstring (R3)
    └── ensemble_summaries.py          # synthesis_prompt()'s docstring (R3)

config/models.yaml                     # three LLM profiles; the Gemini tokenizer comment (R2)

devtools/default_llm.py                # deleted (R1)

tests/
├── integration/
│   ├── abstention_cases.yaml          # deleted (R1)
│   └── test_generation.py             # the reply check's proof goes (R1)
└── unit/
    ├── test_default_llm_devtool.py    # deleted (R1)
    ├── test_benchmark.py              # ensemble tests go; single-variant ones stay; made-up model (R4, R7)
    ├── test_commands.py               # pull-models --all pulls one LLM (FR-003)
    ├── test_config.py                 # a local llm.model without a profile stops the app (R8)
    ├── test_llm_provider.py           # a made-up second model (R4)
    ├── test_provider_kinds.py         # the guard's names lose "gemma" (R4)
    ├── test_question_answering.py     # a comment (R3)
    └── test_summarization.py          # two comments (R3)

README.md, docs/decisions.md, docs/benchmark-results.md
.specify/memory/constitution.md        # the pointer, the version and the date, by /speckit-constitution (R10)
```

Outside the repository, on the host: `benchmarks/experiments/generation.yaml`,
`summarization.yaml` and `performance.yaml` edited, and `default_llm_generation.yaml` and
`default_llm_summarization.yaml` deleted (R9).

**Structure Decision**: The existing single application. The feature removes code and adds none:
no module, no development tool, no test helper beyond a made-up profile. The comparisons with
`main` use a throwaway script (R14).

## Complexity Tracking

None.

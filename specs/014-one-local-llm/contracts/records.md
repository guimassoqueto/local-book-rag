# Contract: the records

What each record says after the removal. Research R10 to R13 give the passages, with `main`'s line
numbers.

## The search (SC-001)

A case-insensitive search of the tracked files outside `specs/` and `.specify/`:

| Pattern | Found |
| ------- | ----- |
| `gemma`, `qwen3.5`, `qwen3_5`, `qwen3:14b`, `qwen3_14b`, `qwen3-14b` | only in `docs/decisions.md`, in the section "Removed: gemma4 and the qwen LLMs (v0.14.0)" |
| `default_llm`, `abstention_cases` | only in the same removal section, as what went, and in the restore steps' line that deletes the two `default_llm` experiments, in `README.md` and `docs/benchmark-results.md` |
| `EnsembleVariant`, `_check_variants`, `_model_settings`, `_run_ensemble_`, `_FinalSummary`, `_panel_answer`, `_member_reply_row`, `_member_summary_row`, `ensemble_order`, `ensemble_experiment`, `answering_calls`, `summarization_with`, `synthesis_seconds` | nothing |
| `qwen` | `qwen3-embedding`, `Qwen3-Reranker` and the guard test's `"qwen"`, which are other models |

What has no name to search for, the ensemble-only branch, property and imports that research R6
lists, is shown gone by reading `benchmark.py`'s diff against R6. An import left unused fails
`make lint-check`.

Nor can the search find a passage that describes the removed models without naming them: "the
four LLMs", the size `pull-models --all` downloads, "the candidates", "the default LLM's
confirmation". The records are read for these (quickstart § 9).

## `README.md`

- **gpt-oss:20b is the only local LLM.** Every passage that named a removed model says the same
  without it.
- **The reply check** is on for the Claude models.
- **Ensembles** describes the ensemble in the application as it works. It says that no ensemble is
  measured: benchmarks run local models only, and one local LLM can't form a panel.
- **Benchmarks** restores the experiments as `contracts/benchmark.md` does, lists `generation`,
  `summarization` and `performance` as measuring `gpt-oss:20b`, and no longer describes ensemble
  experiments.

## `docs/decisions.md`

- **Deleted**: the Default LLM entry, and the four entries on the benchmark's ensemble variants
  (research R12).
- **Reworded**: the lessons that still explain code: the translated marker, the marker rule, the
  reply check and its proof's findings, the summary headings, and the failure tokens of a single
  variant.
- **Added**: "Removed: gemma4 and the qwen LLMs (v0.14.0)", after "Removed: the chapter quiz
  (v0.6.0)". It names:
  - the three models and the benchmark's ensemble variants;
  - the owner's decision;
  - what went, and what stayed and why;
  - where the rest is: `specs/002-gemma4-default-llm`, `specs/013-llm-ensemble`,
    `.specify/bugs/unmarked-abstentions`, and the tag `v0.13.7`.

## `docs/benchmark-results.md`

- **Deleted**: Generation, Summarization, Performance, Default LLM, The marker rule reworded, The
  abstention check, Ensembles.
- **Reworded**: the opening, How far to trust these numbers, The quiz, Recommendations, Changes
  these benchmarks led to, Reproducing.
- **Recorded**: one line in the opening, naming no model. It says that the runs comparing
  `gpt-oss:20b` with other local LLMs, and the local ensemble's, were deleted in v0.14.0, and can be
  read at the tag `v0.13.7`.

## `.specify/memory/constitution.md`

Version 3.1.1, amended by the owner through `/speckit-constitution` before the pull request opens
(research R10). The Development Workflow names `specs/014-one-local-llm/benchmarks/` as the place
of `generation`'s, `summarization`'s and `performance`'s last versions. Only that sentence, the
version and the amendment date change, and the Sync Impact Report is removed before the commit.

## The release

- **The pull request's title**: `feat: remove gemma4 and the qwen LLMs, keeping gpt-oss:20b`.
  The pull request, its title and the branch's commits may name the models (FR-018).
- **Before the merge**: the release, v0.14.0, and the tag of the last release with the models,
  `v0.13.7`, are checked against the latest tag. Both are corrected together if it moved.

## Unchanged

- `AGENTS.md`.
- Everything under `specs/`, except this spec's folder.
- The bug and assessment records under `.specify/` (FR-017).

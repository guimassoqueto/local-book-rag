# Contract: the benchmark without ensemble variants

## An experiment file

```yaml
name: generation
kind: generation            # retrieval | generation | summarization | performance
description: …
judge: {model: gpt-oss:20b, embedding_model: qwen3-embedding:0.6b, max_tokens: 6000, reasoning: low}
variants:
  - name: gpt_oss_20b
    overrides:
      llm: {model: "gpt-oss:20b"}
```

A variant has `name` and `overrides`, and nothing else. `judge`, `runs`, `max_tokens` and
`prompt_book` are as on `main`.

## Refusals

Each happens after the dataset is read, and before any result folder is made, any workspace is
opened or any model is called. The `ensemble` refusal comes when the experiment loads. The
others come when the run checks the books, then describes the environment.

| Experiment | Stops in | Message |
| ---------- | -------- | ------- |
| A variant sets `ensemble` | `load_experiment()` | `error: Invalid experiment <path>: 1 validation error for Experiment variants.<n>.ensemble Extra inputs are not permitted …` (Pydantic's wording after the path) |
| A variant's `llm.model` has no profile: a removed model, a cloud model, any other | `BenchmarkRunner.run()`, describing the environment | `llm_profiles has no entry for llm.model '<model>'`, as the last line of the traceback, as on `main` |
| The judge's model has no profile, or isn't pulled | as on `main` | as on `main` |

`specs/013-llm-ensemble/benchmarks/experiments/ensemble_generation.yaml` and
`ensemble_summarization.yaml` are refused by the first rule (SC-005). The rule that refused an
ensemble in a retrieval or performance experiment goes with the ensemble.

**What a test matches.** The `ensemble` refusal is matched on the field's name. A model without
a profile is matched on the application's own sentence,
`llm_profiles has no entry for llm.model '<name>'`. Pydantic's wording around them isn't
matched.

**Accepted.** An experiment is accepted when its file loads and every variant's configuration
validates with its overrides (`apply_overrides()`). Loading alone doesn't check a variant's
profile.

## What a run records

For every kind, the same keys as on `main` for an experiment without an ensemble variant, but
one (`data-model.md`). The values that describe the configuration, `environment.configuration` and
its checksum, differ by the removed profiles, as they would for any experiment.
- `results.json` has no `shared` entry, and its `environment` has no `ensemble_order`.
- Each variant recorded under `experiment` has `name` and `overrides` only. `main` also wrote
  `ensemble: null`, the one key a single variant's result loses.
- A generation or summarization row has no `members`, `order`, `outcome`, `read_chapter` or
  `synthesis_*` field.
- A failed row keeps the tokens it spent, its reply check's included.

A model's replies, or summaries, are computed once per configuration in a run. Two variants with
the same configuration share them, as on `main`.

## `benchmark-report`

Unchanged. It renders a result from its own `results.json`, with or without `--baseline`, so the
host's four ensemble results render as before (FR-012).

## The host's files

| File | After |
| ---- | ----- |
| `benchmarks/experiments/generation.yaml` | variant `gpt_oss_20b` only; the description reworded |
| `benchmarks/experiments/summarization.yaml` | the same |
| `benchmarks/experiments/performance.yaml` | variants `gpt_oss_20b_8k` and `gpt_oss_20b_16k` only; the description reworded |
| `benchmarks/experiments/default_llm_generation.yaml`, `default_llm_summarization.yaml` | deleted |
| The other experiments | unchanged |
| `benchmarks/results/*` | unchanged: the 15 result folders and `compare_originals_markdown.md`, 16 entries (FR-012) |

The host's files are edited first, and the three are copied to
`specs/014-one-local-llm/benchmarks/experiments/`. The two copies stay identical (FR-011).

## Restoring the experiments

From an empty `benchmarks/`, at the repository's root:

```bash
git archive c7bb785 benchmarks/experiments | tar -x
rm benchmarks/experiments/extraction.yaml
rm benchmarks/experiments/default_llm_*.yaml
cp -r specs/005-markdown-only/benchmarks/. benchmarks/
cp -r specs/007-retrieval-rows/benchmarks/. benchmarks/
cp -r specs/014-one-local-llm/benchmarks/. benchmarks/
```

The result: `generation`, `historical_spelling`, `markdown_books`, `no_reranking`,
`performance`, `retrieval` and `summarization`. Every one is accepted, and none names a removed
model or sets `ensemble` (US3, scenario 6).

# Bug Fix: a generation benchmark whose RAGAS judge can't be built crashes after answering

- **Slug**: judge-build-failure
- **Fixed**: 2026-12-08
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

A generation run now builds its RAGAS judge right after opening its workspace, before retrieval and
before any model answers. A judge that can't be built raises a `BenchmarkJudgeError` naming the
cause, which the command prints as `error: …`, instead of a traceback after the first variant's
answers.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `app/evaluation/generation_metrics.py` | modified | `RagasJudge.prepare()` builds the metrics. `_built()` returns them, turning any exception while building into `BenchmarkJudgeError("The RAGAS judge can't be built: <type>: <message>")`, chained to it. `score()` gets its metrics through `_built()`. |
| `app/evaluation/benchmark.py` | modified | `_run_generation` builds the judge after opening the workspace and calls `prepare()` first thing in the `try` that closes it. Retrieval and the variants' answers follow, unchanged but for their indentation. |
| `tests/unit/test_benchmark.py` | added tests | `FakeJudge.prepare()`, a no-op. A run with the real judge and ragas unimportable stops before any model is called, single model and ensemble, and closes its judge. A run prepares its judge before any model call. |
| `tests/unit/test_generation_metrics.py` | added tests | `prepare()` says why; `score()` on such a judge raises rather than scoring None; a prepared judge scores with what it built. |
| `docs/decisions.md` | modified | Evaluation: the judge is built before any model answers. |
| `README.md` | modified | Benchmarks: a judge that can't be built stops the command before anything is generated. |

## Diff Highlights

```python
# app/evaluation/generation_metrics.py
def _built(self) -> dict[str, Any]:
    try:
        return self._metrics
    except Exception as exc:  # an import, embedding_factory, AsyncOpenAI: the environment, not a sample
        raise BenchmarkJudgeError(f"The RAGAS judge can't be built: {type(exc).__name__}: {exc}") from exc
```

```python
# app/evaluation/benchmark.py, _run_generation
workspace = self._open(self._settings)
judge = RagasJudge(...)
try:
    # Before any model answers: a run that can't judge stops here (.specify/bugs/judge-build-failure).
    judge.prepare()
    questions = self._questions(limit)
    ...
finally:
    judge.close()
```

## Tests Added or Updated

- `tests/unit/test_benchmark.py::test_a_generation_run_whose_judge_cant_be_built_stops_before_any_model_answers`,
  `[single model]` and `[ensemble]`: the real `RagasJudge`, with `ragas.metrics.collections`
  unimportable, raises `BenchmarkJudgeError` starting "The RAGAS judge can't be built:
  ModuleNotFoundError:", no model (answering, member, synthesizer or judge) is called, and the judge
  is closed.
- `::test_a_generation_run_builds_its_judge_before_any_model_answers`: no model call has been made
  when `prepare()` runs.
- `tests/unit/test_generation_metrics.py::test_a_judge_that_cant_be_built_says_why_when_prepared`:
  the message, the chained `ModuleNotFoundError`, and `close()` with nothing to close.
- `::test_a_judge_that_cant_be_built_raises_rather_than_scoring_none`
- `::test_a_prepared_judge_scores_with_the_metrics_it_built`
- Unchanged and passing: every per-metric failure test (`judge failed`, None, `<metric>_samples`).

## Local Verification

- The assessment's reproduction (`test_judge_build_repro.py`, in the session's scratchpad), on the
  fixed code: `app.errors.BenchmarkJudgeError: The RAGAS judge can't be built:
  ModuleNotFoundError: import of ragas.metrics.collections halted; None in sys.modules`, with 0
  answers generated before it, against 2 on `main`.
- `make lint`, `make lint-check` → all checks passed, 164 files formatted.
- `make test` → 1913 passed, 126 deselected (integration).
- Not run: a benchmark on the stack. The judge's prompts, reasoning and model are unchanged, and it
  builds the same objects, earlier.

## Deviations from Assessment

- **`score()` raises the same `BenchmarkJudgeError`** when it builds the judge itself, through
  `_built()`, so the error is the same whichever builds it. The assessment had only `prepare()`
  turning the error into one. The benchmark always prepares first, so `score()` never builds there.

## Follow-ups

- None.

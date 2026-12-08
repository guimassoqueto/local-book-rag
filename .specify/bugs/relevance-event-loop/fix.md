# Bug Fix: the RAGAS judge's answer relevance fails with "Event loop is closed"

- **Slug**: relevance-event-loop
- **Fixed**: 2026-12-08
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

`RagasJudge` now runs every metric in one event loop, an `asyncio.Runner` it keeps from its first
score until `close()`, instead of a new `asyncio.run` per metric. The embeddings' client keeps its
pooled connection in the loop that opened it, so relevance no longer reuses one from a closed
loop. `close()` closes the client in that loop, then the loop, and the generation benchmark calls
it in a `finally`.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `app/evaluation/generation_metrics.py` | modified | `_runner` (a cached `asyncio.Runner`), `score()` runs each metric through it with a copy of the current context, `_client` kept when the metrics are built, `close()` added. The class docstring says why. |
| `app/evaluation/benchmark.py` | modified | `_run_generation` closes its judge in a `finally` around the variants' loop. The loop's body is only indented. |
| `tests/unit/test_generation_metrics.py` | added tests | A fake pooled connection, bound to the loop that opened it, and four tests. |
| `tests/unit/test_benchmark.py` | added tests | `FakeJudge.close()`, a `ClosingJudge` that records it, and two tests. |
| `docs/decisions.md` | modified | Evaluation: "The RAGAS judge keeps one event loop, and the benchmark closes it." |

## Diff Highlights

```python
    @cached_property
    def _runner(self) -> asyncio.Runner:
        return asyncio.Runner()
...
                coroutine = metrics[name].ascore(**inputs)
                value = float(self._runner.run(coroutine, context=contextvars.copy_context()).value)
...
    def close(self) -> None:
        runner = self.__dict__.pop("_runner", None)
        if runner is None:
            return
        try:
            if self._client is not None:
                runner.run(self._client.close())
        finally:
            runner.close()
```

```python
        try:
            ...  # every variant answers, and the judge scores each answer
        finally:
            judge.close()
```

## Tests Added or Updated

- `tests/unit/test_generation_metrics.py::test_the_metrics_that_share_the_embeddings_client_score_answer_after_answer`
  — correctness and relevance embed through one connection that fails outside the loop that
  opened it, as openai's does. Three answers in a row get all three scores. On `main`'s code
  the same fakes give the report's pattern: `0.5 0.25 None`, three times.
- `…::test_closing_the_judge_closes_its_client_in_the_metrics_loop_then_the_loop` — the three
  metrics and the client's `close()` run in one loop, which is closed afterwards.
- `…::test_a_judge_that_never_scored_closes_without_building_anything` — `close()` in the
  benchmark's `finally` is safe on a judge that never scored: it builds neither the metrics nor
  a loop.
- `…::test_the_lines_logged_inside_a_metric_carry_the_running_operations_fields` — two answers
  scored under different `tagged()` fields each see their own. Without the context copy, the
  runner keeps its first run's: the test fails with `q1` twice.
- `tests/unit/test_benchmark.py::test_a_generation_run_closes_its_judge` — one judge, closed when
  the run ends.
- `…::test_a_generation_run_that_fails_still_closes_its_judge` — a run whose judge raises
  `KeyboardInterrupt` still closes it.

## Local Verification

- `uv run pytest tests/unit/test_generation_metrics.py tests/unit/test_benchmark.py tests/unit/test_ragas_llm.py tests/unit/test_ragas_analytics.py -W error::ResourceWarning`
  → 106 passed, and no warning about an event loop.
- The same files against `main`'s `app/` (stashed) → the six new tests fail. Each calls
  `close()`, which `main` lacks, so the scores were also checked without it: relevance `None` on
  every answer, as reported.
- `make lint`, `make lint-check` → all checks passed, 161 files already formatted.
- `make test` → 1838 passed, 126 deselected.
- Not yet run: the real judge on the stack's models. That is the verification's job
  (`/speckit-bug-test`), from the host against `127.0.0.1:11434`, as the assessment proposes.

## Deviations from Assessment

- **Each run gets a copy of the current context.** The assessment didn't cover it. `asyncio.run`
  copies the current context on each call, but a `Runner` copies it once, on its first run, and
  reuses that copy. The lines the judge's model logs inside a metric would then carry the first
  answer's operation fields (`app/utils/logging.py`, `tagged` and `operation`). Passing
  `context=contextvars.copy_context()` keeps what `asyncio.run` did, and a test pins it.
- **`docs/decisions.md`** wasn't among the files likely to change. A judge that holds a loop and
  has to be closed looks odd without its reason (Principle VIII), so Evaluation records it.
  `README.md` doesn't describe the judge at this depth and didn't change.

## Follow-ups

- **iss-peq**, "A benchmark workspace's catalog leaves its SQLite connection open". It was found
  while checking that the fix leaves no event loop open. `BookCatalog` never disposes its engine,
  so each workspace keeps a SQLite connection until the process exits: 47
  `ResourceWarning`s in `tests/unit/test_benchmark.py` on `main`. It isn't caused by this bug or
  this fix.
- **iss-bv6**, "The Ollama provider opens a new HTTP client for every call". It was found by the
  verification (`test.md`, Residual Risks): the judge's model, through `ProviderLLM`, left 33
  unclosed sockets to Ollama in five answers. `app/generation/ollama_provider.py`'s `_llm()`
  builds a new client per call, for every answer and summary in the app. It isn't caused by this
  bug or this fix.
- Already beads, and unchanged: iss-voa (an error building the judge ends a run) and iss-hdq
  (results don't record openai's version, which is the package that changed here).

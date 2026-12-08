# Bug Assessment: the RAGAS judge's answer relevance fails with "Event loop is closed"

- **Slug**: relevance-event-loop
- **Created**: 2026-12-08
- **Source**: pasted text (bead iss-9bq)
- **Verdict**: valid
- **Severity**: medium

## Report (verbatim or summarized)

> The RAGAS judge's answer relevance fails with 'Event loop is closed'. Seen on 2026-12-06 in the
> sample run of specs/013-llm-ensemble's ensemble_generation experiment
> (benchmarks/results/ensemble_generation_20261206T194903663095Z, in the stack's app container:
> ragas 0.4.4, llama-index-core 0.14.26, ollama 0.6.3, openai's client as installed). Every
> answer's answer_relevance is None, for all four variants, the three single-model ones included,
> while faithfulness and answer_correctness score. The app's log has one event per answer: logger
> book_rag.evaluation.generation, message 'judge failed', metric 'relevance', error 'Event loop is
> closed'. docs/benchmark-results.md's earlier generation runs have relevance values, so this came
> later, perhaps with a dependency update. specs/013 doesn't touch
> app/evaluation/generation_metrics.py. Effect: a generation run can't compare answer relevance;
> the summary reports answer_relevance None with 0 samples, as a metric the judge can't produce.

The full run, `ensemble_generation_20261206T204648933383Z`, failed the same way: `docs/benchmark-
results.md`, Ensembles, says relevance was left out and the other five metrics decided. That run's
result files are gone with the container it ran in. The failure is reproduced below without them.

## Symptom

In a generation benchmark, every answer's `answer_relevance` is None, and the log has one
"judge failed" event per answer, with metric `relevance` and error "Event loop is closed".
Faithfulness and answer correctness score. Relevance should score like them: it did in every
generation run up to 2026-11-09.

## Reproduction

The judge's pattern alone, with no RAGAS: one `AsyncOpenAI` client, built once, called from a new
`asyncio.run` each time. Run in the app container (`docker exec book-rag-app python /tmp/loops.py`),
on the stack's Ollama and the judge's embedding model:

```python
import asyncio
from openai import AsyncOpenAI

client = AsyncOpenAI(base_url="http://ollama:11434/v1", api_key="local", timeout=120)

async def embed(text):
    r = await client.embeddings.create(model="qwen3-embedding:0.6b", input=text)
    return len(r.data[0].embedding)

for i in range(4):
    try:
        print(i, "ok", asyncio.run(embed(f"call {i}")))
    except Exception as exc:
        print(i, "FAILED", type(exc).__name__, str(exc)[:120])
```

```text
httpx 0.29.0 openai 3.60.0
0 ok 1024
1 FAILED RuntimeError Event loop is closed
2 ok 1024
3 FAILED RuntimeError Event loop is closed
```

The same script on the host, against the stack's Ollama on `127.0.0.1:11434`, in throwaway uv
environments (`uv run --no-project --with httpx==… --with openai==…`):

| httpx | openai | Calls 1 and 3 |
| --- | --- | --- |
| 0.29.0 | 3.60.0 | fail |
| 0.28.1 | 3.60.0 | fail |
| 0.29.0 | 3.3.0 | pass |
| 0.28.1 | 3.3.0 | pass |
| 0.28.1 | 2.54.0 | pass |

httpx's version doesn't matter: openai 3 depends on `httpx2`, not `httpx`. A bisection over
openai's 69 releases from 3.3.0 to 3.60.0, under the same `httpx2`, found **3.14.0 the last that
passes and 3.14.1 the first that fails**.

## Suspected Code Paths

- `app/evaluation/generation_metrics.py:89` — `_metrics` builds one `AsyncOpenAI` client for the
  judge's whole life, and gives it to RAGAS's embeddings, which answer relevance and answer
  correctness use.
- `app/evaluation/generation_metrics.py:106` — `score()` runs each metric in its own
  `asyncio.run`, which creates an event loop and closes it when the metric ends. The client's
  connection pool keeps the connection it opened, bound to that loop.
- `app/evaluation/generation_metrics.py:112-116` — the order inside one `score()`: faithfulness
  (no embeddings), then correctness (the first embedding call in its loop), then relevance (the
  second, in a new loop).
- `app/evaluation/benchmark.py:460-498` — `_run_generation` builds one `RagasJudge` and calls
  `score()` for every answer of every variant, ensembles included (line 588).

Nothing else in `app/` runs an event loop: `asyncio.run` and `AsyncOpenAI` appear only in this
module. `ProviderLLM.agenerate` (`app/evaluation/ragas_llm.py:43`) calls the synchronous
`generate`, and holds nothing bound to a loop. `SummaryJudge` doesn't use asyncio.

## Root Cause Hypothesis

**Confidence: high.** An async HTTP client's pooled connections belong to the event loop that
opened them, and the judge reuses one client across a new loop for each metric. Relevance's
embedding call takes the connection that correctness's call left in the pool, whose loop
`asyncio.run` has already closed, and gets `RuntimeError: Event loop is closed`. The failure
drops that connection, so the next answer's correctness opens a new one and scores, and its
relevance fails again: the alternation in the reproduction, and the report's pattern.

The fault is as old as the judge (`bce8124`, 2026-11-07: the module hasn't changed since
`4fcd1cb` the same day). openai hid it until 3.14.1, whose retry loop narrowed
`except Exception` to `except request_exceptions()` (`httpx2.RequestError`), in both the
synchronous and async request paths of `openai/_base_client.py`. Before that, the
`RuntimeError` counted as a connection error and was retried on a new connection. With openai
3.14.0 and the client's debug log on, the reproduction's calls 1 to 3 all succeed, and each
logs first:

```text
openai._base_client Encountered exception: RuntimeError
openai._base_client Retrying request in 0.442985 seconds
```

openai 3.14.1 or later entered the lock with #27 (`27780d3`, 3.57.0) and #28 (3.60.0), on
2026-11-22. The first generation run on that lock with ragas 0.4.4 was specs/013's, which found
the bug. `.specify/bugs/ragas-downgrade/test.md`, Residual Risks, had flagged that combination as
never run, and said the next generation run would show any failure.

## Proposed Remediation

**Preferred**: give the judge one event loop for its whole life. `RagasJudge` keeps an
`asyncio.Runner` (standard library since Python 3.11), made with the metrics in `_metrics`, and
`score()` runs each metric with `self._runner.run(…)` instead of `asyncio.run(…)`. The client's
connections then stay in the loop that opened them, and each metric keeps its own `try`, so one
that fails still gives None without stopping the others. `RagasJudge` gets a `close()` that
closes the client inside its loop and then the runner. It does nothing when `_metrics` was never
built, so a judge that scored nothing opens no loop. `_run_generation` closes the judge in a
`finally` around its use (lines 467-498), so an interrupted run closes it too.

**Alternatives**:

- *A new client for each call*: build the client and the metrics inside each `asyncio.run`.
  Nothing outlives a loop and nothing needs closing, but every metric rebuilds RAGAS's metrics,
  and every discarded client is left for the garbage collector, whose `__del__` can't close it
  outside a loop.
- *No keep-alive*: a client whose pool keeps no idle connection
  (`max_keepalive_connections=0`). It's the smallest change, but it relies on nothing else in
  `httpx2`'s pool being bound to a loop, and it opens a connection per call.
- *Pin `openai<3.14.1`*: brings back the retry that hid the fault, keeps the fault, and costs a
  retry with up to half a second of backoff on almost every embedding call. Rejected.

**Files likely to change**:

- `app/evaluation/generation_metrics.py`
- `app/evaluation/benchmark.py`
- `tests/unit/test_generation_metrics.py`
- `tests/unit/test_benchmark.py`, if its fake judges need a `close()`

**Tests to add or update**:

- A fake metric that remembers the first loop it ran in and raises
  `RuntimeError("Event loop is closed")` in any other, as the client does. Through `judge_with`,
  two `score()` calls with two such metrics score all four times. Against the current code, the
  second metric fails in the first call.
- `close()` closes the judge's loop and client, and on a judge that never scored opens nothing.
- `_run_generation` closes its judge when the run ends, and when a variant raises.
- The existing test that the judge builds its client with the base URL, key and timeout
  (`tests/unit/test_generation_metrics.py`, around line 100) keeps passing.

## Risks & Considerations

- **Principle V, real models.** The unit test proves one loop, not that the metrics score on the
  real judge. The fix's verification should score answers with the real judge on the stack's
  Ollama and see all three metrics produce values, with no "judge failed". It can run from the
  host's `.venv`, against `127.0.0.1:11434`, which recreates no container. Running a sampled
  benchmark in the container needs `make up`, which recreates the app container and empties the
  library (Principle II).
- **Principle VI, the judge.** The judge's prompts, reasoning and model don't change, so it needn't
  prove itself again. But no relevance score has been made on ragas 0.4.4 with openai 3.60.0, so
  the verification should also give relevance a case whose answer is known: an answer to the
  question should score clearly above an answer to a different question.
- **Earlier timings.** On openai before 3.14.1, almost every embedding call paid one retry, with up
  to half a second of backoff: about a second of judge time per answer. That affects the judge's
  time only, not the generation speed that results report.
- **Shutdown.** A loop left open warns at exit, and pytest shows the warning. `close()` in a
  `finally` keeps the judge from leaking it, including when a run is interrupted.
- **Related, not in scope.**
  - iss-voa: `score()` reads `_metrics` outside the `try`, so an error building the judge ends a
    run. The fix moves that line's neighbors but shouldn't change that behavior.
  - iss-hdq: results don't record openai's version, which is what changed here. A result from
    before and one from after would record the same packages.

## Open Questions

- Whether to also run a sampled generation benchmark (`--limit 1`) in the container once the fix
  is in. It needs `make up`, which recreates the app container and empties the library.
  Recommended: no. The host-side check on the real judge covers this fix, and the next real
  benchmark run, which needs `make up` anyway, shows relevance in its `rows.csv`.

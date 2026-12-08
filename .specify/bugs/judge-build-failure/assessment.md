# Bug Assessment: a generation benchmark whose RAGAS judge can't be built crashes after answering

- **Slug**: judge-build-failure
- **Created**: 2026-12-08
- **Source**: pasted text (bead iss-voa)
- **Verdict**: valid
- **Severity**: low

## Report (verbatim or summarized)

iss-voa, "A generation benchmark crashes if the RAGAS judge can't be built", discovered from iss-30k:

> app/evaluation/generation_metrics.py:102: RagasJudge.score() reads self._metrics, the cached
> property that imports ragas and builds the three metrics (lines 79-98), outside the try in run()
> that turns a failing metric into None. An error building the judge, such as iss-30k's ImportError
> or one from embedding_factory or AsyncOpenAI, propagates and ends book-rag benchmark at the first
> answered question, after generation time is spent, with no result file. The constitution (VI) wants
> a metric the judge can't produce left out and counted; failing before any answer is generated
> would also do. Found in .specify/bugs/ragas-downgrade/assessment.md (Reproduction) and the review
> of fix/ragas-downgrade.

The lines have moved since: `_metrics` is at `generation_metrics.py:93-115`, `score()` at line 117.

## Symptom

When the RAGAS judge can't be built, `book-rag benchmark` with a generation experiment answers the
first variant's questions, then stops at the first one it scores, with a traceback and an empty
results directory. Expected: a run that can't judge stops before it spends any generation time,
with an error that says why, as the command reports any other error (`error: …`).

## Reproduction

On `main` (`aa5b96b`), with the benchmark tests' one-book lab (`tests/unit/test_benchmark.py`: one
question, fake models, embedded library), the real `RagasJudge`, and an import of ragas that fails
as iss-30k's did (`sys.modules["ragas.metrics.collections"] = None`). The test is
`/tmp/claude-1000/s/540200843979/scratchpad/test_judge_build_repro.py`.

1. `runner.run(experiment_of("generation", judge=JUDGE))`.

```text
raised: builtins.ModuleNotFoundError: import of ragas.metrics.collections halted; None in sys.modules
answers generated before it: 2
results directory: []
```

The two calls are the answer and its reply check (`check_abstentions` is on for gemma4:12b). In a
full run, `_replies` answers all of a variant's questions before the first is judged
(`benchmark.py:478-483`): with the 75-question dataset, that is the whole first variant, minutes to
an hour of generation. `book-rag benchmark` catches only `BookRagError` (`app/main.py:41-44`), so the
`ModuleNotFoundError` reaches the terminal as a traceback.

## Suspected Code Paths

- `app/evaluation/generation_metrics.py:93-115` — `_metrics`, a cached property that imports ragas,
  `openai`, `embedding_factory` and `ProviderLLM`, and builds the client and the three metrics, on
  first use.
- `app/evaluation/generation_metrics.py:117-119` — `score()` reads `self._metrics` before its
  `run()` helper and its `try`, so an error building the judge isn't the per-metric failure that
  `run()` turns into None.
- `app/evaluation/benchmark.py:440-505` — `_run_generation` opens the workspace, retrieves every
  question's passages, builds `RagasJudge` (line 460), then for each variant answers every question
  (`_replies`) before judging the first (`_judge_answer`, line 495). Nothing touches `_metrics`
  before then.
- `app/evaluation/benchmark.py:545+` — `_run_ensemble_generation` judges with the same judge, after
  the members' and the synthesizer's replies.
- `app/main.py:41-44` — the command reports `BookRagError` as `error: …` and exits 1, and lets any
  other exception through.
- `app/errors.py:153` — `BenchmarkJudgeError`, "A benchmark's judge can't give a verdict it could be
  trusted on", which `ragas_llm.py` already raises.

## Root Cause Hypothesis

**Confidence: high.** The judge is built lazily, so that only generation benchmarks import ragas and
LangChain, and the first use is the first score, after the answers. `score()` guards each metric's
call but not the build, which was assumed never to fail.

## Proposed Remediation

**Preferred**: build the judge before any answer is generated, and say why it can't be.

1. `RagasJudge.prepare()` builds the metrics, which `score()` then reuses. Any exception while
   building, an `ImportError` or one from `embedding_factory` or `AsyncOpenAI`, becomes a
   `BenchmarkJudgeError` that names it: "The RAGAS judge can't be built: ModuleNotFoundError: …".
2. `_run_generation` builds the judge and calls `prepare()` right after opening the workspace,
   before retrieving the passages and before any model answers, inside the `try` whose `finally`
   closes it. The command then prints `error: The RAGAS judge can't be built: …` and exits 1, with no
   model called. Ensemble variants share the judge, so they're covered too.

`score()` keeps its per-metric `try`: a metric that fails on one answer is still left out and counted
(`<metric>_samples`), as Principle VI asks. A judge that can't be built at all is a fault of the
environment, not of a sample, and the run can't measure what it's for.

**Alternatives**:

- *Score None for all three metrics when the judge can't be built.* Principle VI's "left out and
  counted" would hold, and the run would keep its other metrics (abstention, language, citations).
  But a run of hours would end with no faithfulness, correctness or relevance, and one "judge
  failed" line per answer. Rerunning after the environment is fixed costs the same generation again.
- *Check the judge in `run()`, before the results directory is made.* It would also leave no empty
  directory behind. But the judge's model is built from a workspace's runtime, and `run()` opens none:
  it would take building a runtime and a provider of its own. Opening the workspace first costs
  indexing only for a new workspace, which the next run reuses.

**Files likely to change**:

- `app/evaluation/generation_metrics.py` — `prepare()`, and the build's errors as
  `BenchmarkJudgeError`.
- `app/evaluation/benchmark.py` — the judge built and prepared before retrieval and generation.
- `tests/unit/test_generation_metrics.py`, `tests/unit/test_benchmark.py` (and its `FakeJudge`).
- `docs/decisions.md` (Evaluation), `README.md` if it says when a run fails.

**Tests to add or update**:

- `prepare()` with an import of ragas that fails raises `BenchmarkJudgeError` naming the
  `ModuleNotFoundError`; on a judge that builds, `score()` reuses what `prepare()` built.
- A generation run whose judge can't be built raises `BenchmarkJudgeError` before any model is
  called, and still closes the judge. So does an ensemble variant's.
- `FakeJudge` gains a no-op `prepare()`, so the existing runs keep passing.

## Risks & Considerations

- **Principle VI.** A metric the judge can't produce on one answer stays left out and counted. The
  change only moves a failure that already ended the run to before the answers.
- **Principle II.** Benchmark code only: `benchmarks/workspace` and the `bench_*` collections, as
  today.
- **Principle V.** No judge prompt, reasoning or model changes, so no judge needs proving again.
  `prepare()` builds the same objects `_metrics` built.
- **An empty results directory** stays behind, as it does for any run that fails after `run()`
  makes it, such as one whose Ollama is down. That isn't this bug.
- **Building the judge earlier** imports ragas and LangChain a few seconds sooner, in the same run.
  `AsyncOpenAI` opens no connection until the first embedding.

## Open Questions

- None.

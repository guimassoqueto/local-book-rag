# Bug Verification: the RAGAS judge's answer relevance fails with "Event loop is closed"

- **Slug**: relevance-event-loop
- **Tested**: 2026-12-08
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

The bug reproduces on the real judge with `main`'s code: answer relevance is None for every answer,
with one "Event loop is closed" per answer. With the fix, the same judge scores relevance for
every answer, logs no failure, and gives an off-topic answer a far lower relevance than the right
ones. Faithfulness and correctness are identical before and after, to the last digit. The unit
suite and lint pass.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction on the real judge, before | the script below, on `main`'s `app/` (`2a6c24d`, fix stashed) | fail, as reported | relevance None on all 5 answers, 5 "judge failed" events, each `Event loop is closed` |
| Reproduction on the real judge, after | the same script on this branch | pass | relevance scored on all 5 answers, 0 "judge failed" events |
| Relevance on a known case (Principle VI) | the same run: an *On Liberty* question answered with *Think Python*'s answer | pass | 0.115, against 0.69 to 0.84 for the four right answers |
| Nothing else changed | faithfulness and correctness, before and after | pass | identical on all 5 answers |
| New tests | `uv run pytest tests/unit/test_generation_metrics.py -k '…' -W error::ResourceWarning`, `uv run pytest tests/unit/test_benchmark.py -k closes_its_judge` | pass | 4 passed, 2 passed |
| Regression suite | `make test` | pass | 1838 passed, 126 deselected |
| Lint | `make lint-check` | pass | all checks passed, 161 files already formatted |
| Sampled benchmark in the container | `book-rag benchmark … --limit 1` after `make up` | skipped | `make up` recreates the app container and empties the library. The assessment recommended against it (Open Questions). The next real run shows relevance in its `rows.csv`. |

The real judge is the one of `specs/013-llm-ensemble/benchmarks/experiments/ensemble_generation.yaml`:
`gpt-oss:20b` (`f38aa0c53da5`) at reasoning `low` and `max_tokens` 6000, with `qwen3-embedding:0.6b`
(`ac6da0dfba84`) for the embeddings. It ran on the stack's Ollama, from the host through
`127.0.0.1:11434`, with ragas 0.4.4, openai 3.60.0 and instructor 1.18.0 from the lock, on the RTX
5060 Ti. No container was recreated. Each answer is a question of the benchmark dataset
(`specs/005-markdown-only/benchmarks/datasets/questions.jsonl`), answered with its expected
answer, with its evidence quotes as the contexts.

The script, run from the repository as `PYTHONPATH=. uv run python real_judge.py [count]`. It
builds the judge as `Runner._judge_llm` and `_judge_parameters` do, and scores the answers one
after another, as a run does:

```python
import ast, json, logging, sys, time
from pathlib import Path

from app.config.loader import load_settings
from app.config.settings import JudgeConfig
from app.evaluation.benchmark import _judge_parameters, apply_overrides
from app.evaluation.generation_metrics import RagasJudge
from app.generation.factory import create_llm_provider
from app.utils.ollama_runtime import OllamaRuntime

OLLAMA = "http://127.0.0.1:11434"
JUDGE = JudgeConfig(model="gpt-oss:20b", embedding_model="qwen3-embedding:0.6b", max_tokens=6000, reasoning="low")
QUESTIONS = ["on_liberty_factual_01", "think_python_factual_01", "quincas_borba_factual_01", "quincas_borba_factual_02"]

failures = []

class Failures(logging.Handler):
    def emit(self, record):
        if record.getMessage() == "judge failed":
            failures.append(getattr(record, "fields", {}))

logging.getLogger("book_rag").addHandler(Failures())
logging.getLogger("book_rag").setLevel(logging.INFO)

count = int(sys.argv[1]) if len(sys.argv) > 1 else len(QUESTIONS)
rows = {row["id"]: row for row in map(json.loads, Path("specs/005-markdown-only/benchmarks/datasets/questions.jsonl").open())}
settings = load_settings(Path("config"))
runtime = OllamaRuntime(OLLAMA, settings.ollama.request_timeout_seconds)
overrides = {
    "llm": {"model": JUDGE.model, "context_size": settings.generation.context.max_size},
    "llm_profiles": {JUDGE.model: {"reasoning": JUDGE.reasoning}},
}
llm = create_llm_provider(apply_overrides(settings, overrides), runtime)
judge = RagasJudge(llm, _judge_parameters(JUDGE), JUDGE, OLLAMA, settings.ollama.request_timeout_seconds)

def evidence(row):
    quotes = row["evidence"]
    return [str(quote) for quote in (quotes if isinstance(quotes, list) else ast.literal_eval(quotes))]

def show(label, scores, started):
    print(f"{label:44} faithfulness={scores.faithfulness} correctness={scores.answer_correctness} "
          f"relevance={scores.answer_relevance}  ({time.perf_counter() - started:.0f} s)", flush=True)

try:
    for question_id in QUESTIONS[:count]:
        row = rows[question_id]
        started = time.perf_counter()
        show(question_id, judge.score(row["question"], row["expected_answer"], evidence(row), row["expected_answer"]), started)
    if count == len(QUESTIONS):  # relevance's known case: the same question, another book's answer
        asked, other = rows["on_liberty_factual_01"], rows["think_python_factual_01"]
        started = time.perf_counter()
        show("on_liberty_factual_01, think_python's answer",
             judge.score(asked["question"], other["expected_answer"], evidence(asked), asked["expected_answer"]), started)
finally:
    if getattr(judge, "close", None):  # main's judge has none
        judge.close()

print(f"judge failed events: {len(failures)} {failures}")
```

## Output Excerpts

`main`'s judge:

```text
on_liberty_factual_01                        faithfulness=1.0 correctness=1.0 relevance=None  (13 s)
think_python_factual_01                      faithfulness=1.0 correctness=1.0 relevance=None  (16 s)
quincas_borba_factual_01                     faithfulness=0.0 correctness=1.0 relevance=None  (17 s)
quincas_borba_factual_02                     faithfulness=0.0 correctness=1.0 relevance=None  (16 s)
on_liberty_factual_01, think_python's answer faithfulness=0.0 correctness=0.027267881502108553 relevance=None  (18 s)
judge failed events: 5 [{'metric': 'relevance', 'error': 'Event loop is closed'}, …]
```

The fix:

```text
on_liberty_factual_01                        faithfulness=1.0 correctness=1.0 relevance=0.6961678262351916  (38 s)
think_python_factual_01                      faithfulness=1.0 correctness=1.0 relevance=0.8419199379759561  (16 s)
quincas_borba_factual_01                     faithfulness=0.0 correctness=1.0 relevance=0.6931661192913008  (17 s)
quincas_borba_factual_02                     faithfulness=0.0 correctness=1.0 relevance=0.7069699545254822  (18 s)
on_liberty_factual_01, think_python's answer faithfulness=0.0 correctness=0.027267881502108553 relevance=0.11504797165589886  (18 s)
judge failed events: 0 []
```

The first answer's 38 s includes loading `gpt-oss:20b`.

## Residual Risks

- **Five answers, not a run.** The check scored five answers on one judge. A full generation run
  scores hundreds, across variants, with the same judge and the same loop. The unit test covers
  the sequence, and nothing in the fix depends on the count, but the first real run should be
  read for relevance in `rows.csv` and for "judge failed" in its log.
- **Faithfulness 0.0 on the two Portuguese answers** is the judge's own behavior, the same on
  `main`. The expected answers use modern spelling and names ("Brás Cubas", "relógio"), and the
  evidence the book's ("Braz Cubas", "relogio"). That is iss-3zk's ground, not this bug's.
- **Relevance has no earlier value on these versions to compare with.** The last generation runs
  that scored it were on ragas 0.4.3 and openai 2.54.0 (2026-11-09). The known case shows that it
  separates a right answer from a wrong one. Whether its values moved with ragas 0.4.4 isn't
  measured here.
- **Unclosed sockets from the judge's model.** Under `-W always::ResourceWarning`, the fixed run
  reported 34 unclosed sockets to Ollama, 33 traced to `app/generation/ollama_provider.py:67/93`
  through `ProviderLLM`. That provider builds a new HTTP client for every call (`_llm()`). It is
  untouched by this fix, and is used by every answer and summary in the app. The embeddings'
  client, which `close()` now closes, is not among them. Recorded as **iss-bv6**, "The Ollama
  provider opens a new HTTP client for every call".

## Recommendation

Merge the fix: on the real judge, relevance scores again and separates a right answer from a wrong
one, and nothing else moves. iss-9bq closes when the pull request merges. The next generation run
is the first full one with relevance since 2026-11-09, so its `rows.csv` and log should be read
for it. The ensemble run's comparison (`docs/benchmark-results.md`, Ensembles) left relevance out,
and stays as it was: it's a record of that run.

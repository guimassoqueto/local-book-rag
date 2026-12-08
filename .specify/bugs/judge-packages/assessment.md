# Bug Assessment: benchmark results don't record the packages their numbers depend on

- **Slug**: judge-packages
- **Created**: 2026-12-08
- **Source**: pasted text (bead iss-hdq)
- **Verdict**: valid
- **Severity**: low

## Report (verbatim or summarized)

iss-hdq, "Benchmark results don't record the judge's instructor and openai versions", discovered
from iss-30k, found by the review of fix/ragas-downgrade (#31):

> app/evaluation/benchmark.py:68: _TRACKED_PACKAGES, which a result's packages come from (line 585),
> lists chromadb, llama-index-core, ollama, ragas, sentence-transformers, torch and transformers. It
> leaves out instructor, which ragas 0.4.4 requires, and openai, which serves the judge's embeddings
> for answer relevance and correctness through Ollama's OpenAI-compatible endpoint and is also the
> OpenAI provider's SDK. Two generation results on ragas 0.4.4 made with instructor 1.17.0/openai
> 3.3.0 and with 1.18.0/3.60.0 record the same packages. The constitution (VI) wants a result to
> record the package versions it means nothing without.

The lines have moved: `_TRACKED_PACKAGES` is at `benchmark.py:74-82`, and the environment records
it at line 982.

## Symptom

A benchmark's `results.json` records the versions of seven packages (`environment.packages`), and
not those of other packages its numbers pass through, the judge's `instructor` and `openai` among
them. Two runs that differ in those versions record the same packages, so a difference in their
scores can't be traced to them. Expected, by Principle VI: a result records the package versions it
means nothing without.

## Reproduction

Read from the 11 results kept locally in `benchmarks/results/*/results.json`, on `main`
(`635879c`):

1. Every one records exactly the seven packages. None records `instructor` or `openai`.
2. The two generation runs of 2026-12-06 (`ensemble_generation_20261206T194903663095Z` and
   `…T204648933383Z`) record `ragas 0.4.4`, `llama-index-core 0.14.26`, `ollama 0.6.3`. They ran
   on openai 3.14.1 or later, which no longer retried the judge's reused connection, so every
   answer's relevance went unscored (`.specify/bugs/relevance-event-loop`, #38). Nothing in those
   results says which openai they ran: had relevance gone missing in one run and not in another,
   their results would have recorded the same packages.

`book-rag benchmark` records `{name: _package_version(name) for name in _TRACKED_PACKAGES}`, so any
run reproduces it.

## Suspected Code Paths

- `app/evaluation/benchmark.py:74-82` — `_TRACKED_PACKAGES`, a list kept by hand, written in
  milestone 8 (`bce8124`) and unchanged since. Its lock already held every package below: among
  them `instructor` 1.17.0 and `openai` 2.54.0 (with ragas 0.4.3), `bm25s` 0.3.16 (milestone 4),
  `py3langid` 0.4.0 (milestone 2), `llama-index-llms-ollama` 0.11.0.
- `app/evaluation/benchmark.py:982` — `"packages": {name: _package_version(name) for name in
  _TRACKED_PACKAGES}` in `_describe_environment`.
- `app/evaluation/benchmark.py:1256-1261` — `_package_version`: None for a package not installed.
- What a result's numbers pass through, and the package each is in, untracked:
  - `app/evaluation/ragas_llm.py:11` — the judge subclasses ragas's `InstructorBaseRagasLLM`, and
    ragas 0.4 requires `instructor`.
  - `app/evaluation/generation_metrics.py:99` — the judge's embeddings, for relevance and
    correctness, go through `openai`'s `AsyncOpenAI`.
  - `app/generation/ollama_provider.py:10` — every local model call, answers, summaries and judges,
    goes through `llama-index-llms-ollama`'s `Ollama`.
  - `app/embeddings/ollama_provider.py:6` — every embedding, through `llama-index-embeddings-ollama`.
  - `app/retrieval/bm25.py:13-14` — the lexical half of hybrid retrieval, `bm25s` and `pystemmer`.
  - `app/ingestion/language.py:5-6` — `py3langid`: the question's language named in the prompt, and
    `language_consistency` (`generation_metrics.language_matches` → `reply_language`).
  - `app/ingestion/markdown_loader.py:10` — `markdown`: every book's text, hence every chunk.
  - `app/utils/tokenization.py:6,9` — `tiktoken` and `tokenizers`: token counts, which cut the
    chunks and fit the prompts.

## Root Cause Hypothesis

**Confidence: high.** The list was written by hand in milestone 8 with the packages that came to
mind as the heavy ones: the vector store, LlamaIndex's core, the Ollama client, ragas and the
reranker's stack. The packages the numbers pass through on their way, already installed then, were
left out, and nothing checks the list against what a result depends on. The bead's case, the
judge's own dependencies, is the one where it showed: openai 3.14.1 changed the judge's relevance
from scored to unscored without any trace in the results.

## Proposed Remediation

**Preferred**: record every installed package, and keep the readable list complete.

1. **Every installed distribution**, under a new `environment.installed`: name to version, sorted,
   names normalized as PEP 503 does (`PyYAML` → `pyyaml`). The app container installs the lock and
   nothing else (`uv sync --frozen --no-dev --all-extras`), so this is the run's full set, about 250
   entries. Whatever the list below misses, a
   later difference between two runs can still be found by comparing their `installed`.
2. **`environment.packages` keeps its shape**, the packages whose version is read first when
   comparing runs, now with the ones a result's numbers pass through: the seven, plus `instructor`
   and `openai` (the judge), `llama-index-llms-ollama` and `llama-index-embeddings-ollama` (every
   model and embedding call), `bm25s` and `pystemmer` (lexical retrieval), `py3langid` (the language
   metric and the prompts' language), `markdown` (ingestion), `tiktoken` and `tokenizers` (token
   counts). A package that isn't installed stays None, as `ragas` is without its extra.

**Alternatives**:

- *Add only `instructor` and `openai`.* Fixes the case reported, and leaves the others the list
  equally misses, which shape retrieval, ingestion and every model call. The next dependency would
  be missed the same way.
- *Record only every installed distribution, and drop the list.* Complete, but the versions that
  matter are buried among 250, and `packages`, which `docs/benchmark-results.md` quotes, would change
  shape.
- *Record the lock's checksum.* One value, but it says that two runs differ, not where, and the
  container's environment isn't guaranteed to match the lock if it was changed by hand.

**Files likely to change**:

- `app/evaluation/benchmark.py` — the list, and `installed` in `_describe_environment`.
- `tests/unit/test_benchmark.py` — the environment's packages and installed distributions.
- `README.md` (Benchmarks, what a result records), `docs/decisions.md` (Evaluation).

**Tests to add or update**:

- A run's `packages` include `instructor` and `openai`, at the versions installed, and every other
  package added.
- A run's `installed` holds every installed distribution at its version, under its normalized name,
  sorted.
- A package not installed is still None in `packages` (the existing `ragas` test), and absent from
  `installed`.

## Risks & Considerations

- **Principle VI.** This is the record it asks for. No metric, judge or result changes, only what
  `results.json` records about the environment.
- **Results made before** keep their seven packages. Nothing reads `packages` back: it is for whoever
  compares runs. `benchmark-report` (`app/evaluation/report.py:79`) reads the environment's date,
  Ollama's version and the GPU, and `devtools/compare_runs.py:94` copies the environment whole, so
  an added key passes through both.
- **Size.** About 250 entries, some 7 KB, in a `results.json` that already holds every summary row.
- **Distributions found twice** (a package installed in two places on the path): the first one
  found, which is the one Python imports.

## Open Questions

- None.

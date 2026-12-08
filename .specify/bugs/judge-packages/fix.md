# Bug Fix: benchmark results don't record the packages their numbers depend on

- **Slug**: judge-packages
- **Fixed**: 2026-12-08
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

A result's `packages` now holds the seventeen packages its numbers pass through, the judge's
`instructor` and `openai` among them. A new `environment.installed` records every installed
distribution, so a version no one thought to list can still be found.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `app/evaluation/benchmark.py` | modified | `_TRACKED_PACKAGES` adds `bm25s`, `instructor`, `llama-index-embeddings-ollama`, `llama-index-llms-ollama`, `markdown`, `openai`, `py3langid`, `pystemmer`, `tiktoken` and `tokenizers`, sorted, each with a comment saying what it carries. `_installed_packages()` gives every distribution's version under its PEP 503 name, sorted. A name found twice keeps the first, and a distribution without a name is skipped. `_describe_environment` records it as `installed`, after `packages`. |
| `tests/unit/test_benchmark.py` | added tests, updated one | The packages passed through, `installed` with fake distributions, `installed` against the real environment. The missing-`ragas` test now also checks that it is absent from `installed`. |
| `README.md` | modified | Benchmarks: what `packages` and `installed` hold. |
| `docs/decisions.md` | modified | Evaluation: a result records every installed package, and why. |

## Diff Highlights

```python
def _installed_packages() -> dict[str, str]:
    """Every installed distribution's version, under its normalized name (PEP 503), sorted.

    A name found twice on the path keeps its first version, the one Python imports.
    """
    installed: dict[str, str] = {}
    for distribution in metadata.distributions():
        if name := distribution.metadata["Name"]:
            installed.setdefault(re.sub(r"[-_.]+", "-", name).lower(), distribution.version)
    return dict(sorted(installed.items()))
```

## Tests Added or Updated

- `tests/unit/test_benchmark.py::test_a_result_records_the_packages_its_numbers_pass_through`: the
  ten added packages are in `packages`, at the versions installed.
- `::test_a_result_records_every_installed_distribution_under_its_normalized_name`: with fake
  distributions, `PyYAML`, `pydantic_core`, `zope.interface` and `Markdown` are recorded as `pyyaml`,
  `pydantic-core`, `zope-interface` and `markdown`, sorted. A later `markdown` doesn't replace the
  first, and a distribution without a name is skipped.
- `::test_a_result_records_the_judges_packages_among_those_installed`: against the real environment,
  `installed` is sorted and holds `instructor`, `openai` and `pyyaml` at their versions.
- `::test_a_package_left_out_with_its_extra_is_recorded_as_missing` (updated): `ragas` not installed
  is None in `packages` and absent from `installed`.

## Local Verification

- `make lint`, `make lint-check` → all checks passed, 164 files formatted.
- `make test` → 1916 passed, 126 deselected (integration).
- `packages` in this environment: `bm25s 0.3.16`, `chromadb 1.5.9`, `instructor 1.18.0`,
  `llama-index-core 0.14.26`, `llama-index-embeddings-ollama 0.11.0`,
  `llama-index-llms-ollama 0.12.0`, `markdown 3.11.4`, `ollama 0.6.3`, `openai 3.60.0`,
  `py3langid 0.4.0`, `pystemmer 3.1.0`, `ragas 0.4.4`, `sentence-transformers 6.3.0`,
  `tiktoken 0.14.0`, `tokenizers 0.23.3`, `torch 2.15.0+cu134`, `transformers 5.24.1`.
- `installed`: 251 entries, 6,420 bytes at `results.json`'s indentation, against 768,094 for
  `ensemble_generation_20261206T204648933383Z`'s `results.json`.
- Not run: a benchmark on the stack. Deploying the branch takes `make up`, which empties the library,
  and the environment is described the same way on the stack as in the tests.

## Deviations from Assessment

- None.

## Follow-ups

- None.

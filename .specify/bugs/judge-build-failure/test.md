# Bug Verification: a generation benchmark whose RAGAS judge can't be built crashes after answering

- **Slug**: judge-build-failure
- **Tested**: 2026-12-08
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

The bug no longer reproduces. A generation run whose judge can't be built now stops before any
model is called, and `book-rag benchmark` prints one `error:` line rather than a traceback. The new
tests fail on `main` and pass here, and the suite and lint pass.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction (post-fix) | `test_judge_build_repro.py` (the assessment's, in the session's scratchpad): the benchmark tests' lab, the real `RagasJudge`, `ragas.metrics.collections` unimportable | pass | `BenchmarkJudgeError` naming the `ModuleNotFoundError`, 0 model calls before it, against 2 on `main`. |
| The command | `test_judge_build_command.py`: `main.main(["benchmark", …])`, its handler running the same lab | pass | Exits with `error: The RAGAS judge can't be built: ModuleNotFoundError: …`, 0 model calls. On `main` the `ModuleNotFoundError` escapes `main()`, which catches only `BookRagError`: a traceback. |
| New tests against `main` | a worktree of `main` (`aa5b96b`) with this branch's two test files | fail, as they should | All 6: the two runs raise `ModuleNotFoundError` after answering, the run never prepares its judge, and `RagasJudge` has no `prepare()`. |
| New and updated tests | `make test` | pass | Included below. |
| Regression suite | `make test` | pass | 1913 passed, 126 deselected (integration). The per-metric failure tests (`judge failed`, None, `<metric>_samples`) are unchanged and pass. |
| Lint | `make lint-check` | pass | All checks passed, 164 files formatted. |
| On the stack | `book-rag benchmark` in the app container | skipped | It needs a broken ragas to show anything, and deploying the branch takes `make up`, which empties the library. The judge's prompts, reasoning and model are unchanged. |

## Output Excerpts

```text
# this branch
exit: "error: The RAGAS judge can't be built: ModuleNotFoundError: import of ragas.metrics.collections halted; None in sys.modules"
model calls: 0
raised: app.errors.BenchmarkJudgeError: The RAGAS judge can't be built: ModuleNotFoundError: …
answers generated before it: 0

# main
raised: builtins.ModuleNotFoundError: import of ragas.metrics.collections halted; None in sys.modules
answers generated before it: 2
E           ModuleNotFoundError: import of ragas.metrics.collections halted; None in sys.modules   (the command)
6 failed, 96 deselected                                                                           (the new tests)

==================== 1913 passed, 126 deselected in 51.29s =====================
```

## Residual Risks

- **An empty results directory** is still left behind, as by any run that fails after `run()` makes
  it. The assessment set it aside as not this bug.
- **A judge that builds but fails at its first call**, such as an embedding model missing from
  Ollama, still fails per metric, as before: left out and counted on every answer. Building the
  metrics doesn't reach the embeddings.

## Recommendation

Close iss-voa once the pull request merges. Verified with the assessment's reproduction, through the
command's error handling, and by tests that fail on `main`.

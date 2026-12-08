# Bug Verification: benchmark results don't record the packages their numbers depend on

- **Slug**: judge-packages
- **Tested**: 2026-12-08
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

The bug no longer reproduces. Two runs that differ only in `instructor`'s and `openai`'s versions
recorded the same packages on `main`. Here, both `packages` and `installed` show the difference. The
new tests fail on `main` and pass here, and the suite and lint pass.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction (post-fix) | `test_judge_packages_repro.py`, in the session's scratchpad: the benchmark tests' lab runs the same retrieval experiment twice, the second time with `importlib.metadata` reporting the bead's earlier `instructor 1.17.0` and `openai 3.3.0` | pass | Both differ between the runs, in `packages` (17 recorded) and in `installed` (251), and nothing else does. |
| Reproduction on `main` | the same file, in a worktree of `main` (`635879c`) | the symptom, as expected | `packages`: 7 recorded, nothing differs between the runs. `installed` isn't recorded. |
| New tests against `main` | the same worktree with this branch's `tests/unit/test_benchmark.py` | fail, as they should | All 4: the packages passed through aren't in `packages`, and `installed` is missing. |
| New and updated tests | `make test` | pass | Included below. |
| Regression suite | `make test` | pass | 1916 passed, 126 deselected (integration). |
| Lint | `make lint-check` | pass | All checks passed, 164 files formatted. |
| On the stack | `book-rag benchmark` in the app container | skipped | Deploying the branch takes `make up`, which empties the library. The environment is described by the same code on the stack: only the installed set differs, and the container installs the lock with every extra. |

## Output Excerpts

```text
# this branch
packages: 17 recorded; differ between the runs: {'instructor': ('1.17.0', '1.18.0'), 'openai': ('3.3.0', '3.60.0')}
installed: 251 recorded; differ between the runs: {'instructor': ('1.17.0', '1.18.0'), 'openai': ('3.3.0', '3.60.0')}

# main
packages: 7 recorded; differ between the runs: nothing
installed: not recorded
4 failed, 76 deselected          (the new and updated tests)

==================== 1916 passed, 126 deselected in 54.75s =====================
```

## Residual Risks

- **Results made before** keep their seven packages. Which `openai` specs/013's two generation runs
  ran can't be recovered from them.
- **`packages` is still a list kept by hand.** A package that comes to shape a result has to be added
  to it, but `installed` records it whether it is listed or not.

## Recommendation

Close iss-hdq once the pull request merges. Verified with the assessment's symptom reproduced on
`main` and gone here, and with tests that fail on `main`.

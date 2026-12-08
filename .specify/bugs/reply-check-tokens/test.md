# Bug Verification: a request's logged tokens leave out its reply check

- **Slug**: reply-check-tokens
- **Tested**: 2026-12-08
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

The bug no longer reproduces. On `main`, each of the three events logs only the reply's tokens of a
model that checks its reply. Here, each logs the reply's and the check's together. The new tests
fail on `main` and pass here, and the suite and lint pass.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction (post-fix) | `test_reply_check_tokens_repro.py` (the assessment's, in the session's scratchpad): one model, then an ensemble, every model with the check on, each call 100/20 | pass | Every model makes 2 calls, and each event logs 200/40: `question answered`, both `ensemble member finished`, `question answered by ensemble`. |
| Reproduction on `main` | the same file, in a worktree of `main` (`e0aff79`) | the symptom, as expected | The same 2 calls each, and each event logs 100/20. |
| New tests against `main` | the same worktree with this branch's two test files and `tests/fakes.py` | fail, as they should | All 9. The 4 that pin the symptom log 100/20 for 130/22: one model, the members, the synthesizer, the local model alone. The others need what the fix adds: `Answer.check` (4), `Answer.tokens` (1), and `reply_stream()`'s third value (1). |
| New and updated tests | `make test` | pass | Included below. |
| Regression suite | `make test` | pass | 1924 passed, 126 deselected (integration). The existing check tests (a failed, unreadable, or too long check; a marked reply; a profile without the check) pass unchanged. |
| Lint | `make lint-check` | pass | All checks passed, 164 files formatted. |
| Integration | `make test-integration` | skipped | It needs the stack and real models. `tests/integration/test_ensemble.py` only unpacks a third value, which lint checks. No prompt or reading of model output changes (Principle V). |

## Output Excerpts

```text
# this branch
one model: 2 calls; logged (model, read, generated): [('fake-llm', 200, 40)]
  members logged: [('fc-a', 200, 40), ('fc-b', 200, 40)]
  synthesizer logged: [('fc-c', 200, 40)]

# main
one model: 2 calls; logged (model, read, generated): [('fake-llm', 100, 20)]
  members logged: [('fc-a', 100, 20), ('fc-b', 100, 20)]
  synthesizer logged: [('fc-c', 100, 20)]
AssertionError: assert ('gpt-oss:20b', 100, 20) == ('gpt-oss:20b', 130, 22)   (the local model alone)
9 failed                                                                    (the new tests)

==================== 1924 passed, 126 deselected in 55.07s =====================
```

## Residual Risks

- **A check whose call failed after its provider billed a reply without text** still logs nothing of
  that reply, as the benchmark's rows don't. The assessment left it out: the check's own failure
  isn't this bug.
- **Logs written before** count the reply alone for the models that check: gemma4:12b, qwen3.5:9b
  and the Claude models. `docs/decisions.md` says so.

## Recommendation

Close iss-4yr once the pull request merges. Verified with the assessment's reproduction, which shows
the symptom on `main` and not here, and with tests that fail on `main`.

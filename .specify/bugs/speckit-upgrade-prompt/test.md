# Bug Verification: make speckit-upgrade stops at the extension update prompt without a terminal

- **Slug**: speckit-upgrade-prompt
- **Tested**: 2026-12-10
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

With an extension update available and no terminal, `main`'s target aborts at the question
(exit 2); the fixed target updates the extension and runs to `Integration status: OK` (exit 0). It
does the same under a terminal, and with nothing to update it behaves as `main` does.

## Checks Performed

Every run used a scratch copy of `HEAD` (`git archive HEAD`) in a throwaway git repository, this
repository's `.venv` (`UV_PROJECT_ENVIRONMENT`, `UV_NO_SYNC=1`), and the default catalog, where
`assess` is at 1.0.3. "Update available" means the copy's `.specify/extensions/.registry` says
`assess` is 1.0.2. The real repository's Spec Kit files weren't touched.

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction (pre-fix) | `main`'s Makefile, update available, `make speckit-upgrade </dev/null` | fail, as reported | `Aborted.`, `Makefile:44`, exit 2 (fix.md, Local Verification) |
| Reproduction (post-fix), no terminal | fixed Makefile, update available, `make speckit-upgrade </dev/null` | pass | exit 0; `assess` 1.0.2 → 1.0.3; codex, then claude, made the default; `Integration status: OK`; all six `.specify/scripts/bash/*.sh` executable; the diff is the registry's version and the manifests' `installed_at` |
| Post-fix, with a terminal | fixed Makefile, update available, `script -qec "make speckit-upgrade" /dev/null` | pass | same result as without a terminal: the piped `y` answers, nothing waits on the person |
| Post-fix, nothing to update | fixed Makefile, unmodified copy, `make speckit-upgrade </dev/null` | pass | exit 0, `All extensions are up to date!`, no question asked; same diff as `main`'s Makefile on the same copy (below) |
| `main`, nothing to update | `main`'s Makefile, unmodified copy, `make speckit-upgrade </dev/null` | pass | exit 0; the baseline for the row above |
| Target syntax | `make -n speckit-upgrade` | pass | third line: `printf 'y\n' \| uv run specify extension update` |
| New / updated tests | none | not-run | the Makefile has no automated tests (assessment, Tests to add or update) |
| Regression suite | `make test` | skipped | no Python code changed; nothing it covers is touched |
| Lint | `make lint-check` | pass | `All checks passed!`, `164 files already formatted` |

## Output Excerpts

Post-fix, no terminal, update available:

```text
  • assess: 1.0.2 → 1.0.3

Update these extensions? [y/N]:
📦 Updating Idea Assessment Pipeline...
   ✓ Updated to v1.0.3

✓ Successfully updated 1 extension(s)
✓ Default integration set to codex.
✓ Default integration set to claude.
Integration status: OK
```

Nothing to update, with the fixed Makefile and with `main`'s alike:

```text
 M .specify/extensions/.registry          (assess: "registered_skills": [] → the five speckit-assess-* skills)
 M .specify/integrations/claude.manifest.json   (installed_at)
 M .specify/integrations/codex.manifest.json    (installed_at)
```

## Residual Risks

- The run with nothing to update still changes three files, on `main` as with the fix: the
  manifests' `installed_at` (iss-4yg, the target isn't idempotent) and `assess`'s
  `registered_skills`, which an update empties and a later run fills in again (iss-336, Spec Kit
  1.5.0 empties the assess extension's registered_skills). Both were already recorded; this fix
  neither causes nor changes them. This replaces the assessment's expectation that the target
  "change no file" (fix.md, Deviations from Assessment).
- A person running the target is no longer asked before an extension update: the update lands in
  the working tree and is kept or discarded in the diff review, as the target's comment says.
- An agent's shell was stood in for by `</dev/null`, the end of input the report describes. Run by
  an agent, its standard input doesn't reach the piped command anyway, since the pipe replaces it.

## Recommendation

Close the bug once its pull request merges: verified end-to-end, with the reported failure
reproduced on `main` and gone with the fix, under a terminal or without one.

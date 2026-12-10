# Bug Fix: make speckit-upgrade stops at the extension update prompt without a terminal

- **Slug**: speckit-upgrade-prompt
- **Fixed**: 2026-12-10
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

`make speckit-upgrade` now answers `specify extension update`'s question itself, with one `y` on
its standard input, so a run without a terminal updates the extension and goes on to the integration
switch, the chmod and the status, instead of aborting at the question. The target's comment and
`docs/decisions.md` say why.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `Makefile` | modified | `speckit-upgrade`: `printf 'y\n' \| uv run specify extension update`; the comment above the target says why |
| `docs/decisions.md` | modified | Process, "Extension skills reach Codex by making it the default for a moment": why the target answers the question, and why only once |

## Diff Highlights (optional)

```make
# skills need: the chmod puts it back. `extension update` asks before it updates and has no
# --yes; without a terminal, as when an agent runs it, the question reads end of input and
# stops the target. So the target answers yes once, for whoever runs it, and nobody is asked:
# an unwanted update is undone afterwards, by restoring the files it changed and deleting
# the ones it added (`git restore`, then `git clean` on the new paths).
speckit-upgrade:
	@uv run specify integration upgrade claude
	@uv run specify integration upgrade codex
	@printf 'y\n' | uv run specify extension update
```

## Tests Added or Updated

- None in `tests/`, as the assessment planned: the Makefile has no automated tests. The target was
  run instead, below.

## Local Verification

Both runs were on a scratch copy of `HEAD` (`git archive HEAD`), committed in a throwaway git
repository so its diff could be read, whose `.specify/extensions/.registry` says `assess` is 1.0.2,
so that the default catalog's 1.0.3 is an update. Each ran with standard input closed, as an
agent's shell has it, using this repository's `.venv` (`UV_PROJECT_ENVIRONMENT`, `UV_NO_SYNC=1`):

- **Commands run, `main`'s Makefile**: `make speckit-upgrade </dev/null` → the update is listed,
  `Update these extensions? [y/N]: Aborted.`, `make: *** [Makefile:44: speckit-upgrade] Error 1`,
  exit 2. Besides the manifests' `installed_at`, the run left 8 extension skills in
  `.claude/skills/` (the bug and assessment ones) as `integration upgrade` renders them
  (`source: extension:bug` instead of `bug:commands/…`, an extra heading) and the registry's
  `assess` with five `registered_skills` instead of none: the state the skipped `integration use`
  steps normally put back. So the abort leaves more than the scripts' executable bit to repair.
- **Commands run, the fixed Makefile**: `make speckit-upgrade </dev/null` → `Update these
  extensions? [y/N]:`, `✓ Updated to v1.0.3`, `Default integration set to codex.`, `… to claude.`,
  `Integration status: OK`, exit 0. The diff: `assess` 1.0.2 → 1.0.3 in the registry, and each
  manifest's `installed_at`, which every run of the target rewrites. No skill changed, and all six
  `.specify/scripts/bash/*.sh` are executable.
- **Manual checks**: `typer.confirm` at end of input raises `Abort` (exit 1), and with `y` piped
  in returns True (assessment, Reproduction). `make test` wasn't run: nothing it covers changed.

## Deviations from Assessment

- The assessment's test plan says that on the real repository, with every extension up to date,
  the target must "change no file". It always changes two: `integration upgrade` rewrites each
  integration manifest's `installed_at`, on `main` as with the fix. The test phase checks instead
  that nothing else changes.
- The assessment says an unwanted update is declined "by discarding it" in the diff. The code
  review of this branch noted that an update which adds a command leaves new, untracked skill
  directories that `git restore` doesn't remove, so the Makefile's comment and
  `docs/decisions.md` say the added files are deleted too. They also say plainly that the target
  answers for a person in a terminal as well, which the assessment chose over asking only people
  (Alternatives).

## Follow-ups

- iss-vpe, "make speckit-upgrade stops halfway when extension update fails": found by the code
  review of this branch, and on `main` too. When `extension update` itself fails (exit 1), the
  target still stops before the integration switch and the chmod, and a failed rollback keeps its
  backup in `.specify/extensions/.backup/`, which `.gitignore` doesn't cover.

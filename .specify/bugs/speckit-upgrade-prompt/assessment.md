# Bug Assessment: make speckit-upgrade stops at the extension update prompt without a terminal

- **Slug**: speckit-upgrade-prompt
- **Created**: 2026-12-10
- **Source**: pasted text (bead iss-27w)
- **Verdict**: valid
- **Severity**: low

## Report (verbatim or summarized)

iss-27w, "make speckit-upgrade stops at the extension update prompt without a terminal", discovered
from iss-s5r (the dependency update merged in #46):

> Makefile:44, speckit-upgrade: 'uv run specify extension update' asks 'Update these extensions?
> [y/N]' when an extension has an update (specify-cli 1.5.0, assess 1.0.2 -> 1.0.3) and has no
> --yes option. Run by an agent, without a terminal, the prompt reads EOF, prints 'Aborted.' and
> make exits 2, before 'integration use codex/claude' and the chmod of .specify/scripts/bash/*.sh
> run. 'yes y | make speckit-upgrade' finished it. AGENTS.md tells agents to run the target after
> make update.

## Symptom

When an installed extension has an update in its catalog, `make speckit-upgrade` run without a
terminal on its standard input stops at the third of its seven commands: `specify extension update`
asks for a confirmation, reads end of input, prints "Aborted." and exits 1, and make exits 2. The
four commands after it never run, so Codex doesn't get the updated extension's skills, Claude isn't
made the default again, and the shared scripts keep whatever executable bit the integration
upgrades left them. Expected: the target runs to the end, as it does in a terminal when the
question is answered, and leaves its result to be reviewed in the diff.

## Reproduction

1. Have an extension installed whose catalog holds a newer version: on 2026-12-10, `assess` 1.0.2
   with 1.0.3 in the default catalog. (With every extension up to date there's no prompt, and the
   target finishes: on this branch, `uv run specify extension update </dev/null` prints "All
   extensions are up to date!" and exits 0.)
2. Run `make speckit-upgrade </dev/null`, or have an agent run it, whose shell has no terminal.
3. The update is listed, then `Update these extensions? [y/N]:`, then "Aborted.", and
   `make: *** [Makefile:44: speckit-upgrade] Error 1`, exit 2. Lines 45-48 don't run.

The abort itself reproduces on its own, with the call the command makes:

```text
$ uv run python -c "import typer; typer.confirm('Update these extensions?')" </dev/null
Update these extensions? [y/N]: Traceback (most recent call last):
  ...
typer.exceptions.Abort
exit=1
$ printf 'y\n' | uv run python -c "import typer; print(typer.confirm('Update these extensions?'))"
Update these extensions? [y/N]: True
```

The target as a whole is reproduced on a copy of the repository whose registry says `assess` is
1.0.2, in the test report.

## Suspected Code Paths

- `Makefile:41-48`, `speckit-upgrade`, line 44: `@uv run specify extension update`, with nothing on
  its standard input but make's own.
- `.venv/.../specify_cli/extensions/_command_update_transaction.py:70` (specify-cli 1.5.0):
  `confirm = typer.confirm("Update these extensions?")`, asked whenever `discover_updates` finds an
  update. Answered no, it prints "Cancelled" and exits 0; at end of input, click's `confirm` raises
  `Abort`, which the CLI turns into "Aborted." and exit 1.
- `specify extension update --help`: one argument, the extension, and no option but `--help`. No
  `--yes`, no environment variable: the prompt can only be answered on standard input.
- The other commands of the target don't ask. In specify-cli 1.5.0 the prompts are in `init`,
  `extension add`, `remove` and `update`, `workflow add` and `update`, and the installer's trust
  question for an external integration package (`integrations/installer.py:917`), which the
  target's built-in `claude` and `codex` integrations don't reach.
- `AGENTS.md:52-53` and `README.md:81` send whoever brings a new `specify-cli` to the target, and
  agents run it without a terminal.

## Root Cause Hypothesis

The target was written when `extension update` found nothing to update, and so asked nothing: the
confirmation only appears when an update exists, which first happened with `assess` 1.0.3. A
terminal shows it as a question; an agent's shell, whose standard input is empty or closed, makes
it an abort, and make's rule stops at the first failing command. Confidence: high. The confirmation
is in the source, end of input aborts it, and piping `y` into the target finished it.

## Proposed Remediation

**Preferred**: answer the question in the target. Line 44 becomes
`@printf 'y\n' | uv run specify extension update`, and the comment above the target says why:
`extension update` asks before it updates and has no `--yes`, and without a terminal its question
reads end of input and aborts the target. Answering yes matches what the target already does: the
integration upgrades before it rewrite files without asking, and what the target regenerates is
reviewed in the diff before it is committed, which is where an unwanted extension update is
declined (by discarding it). `printf 'y\n'` answers exactly one question: should a later
specify-cli ask a second one, it reads end of input and aborts loudly, instead of being accepted
unseen as `yes |` would.

`docs/decisions.md`, Process, the paragraph on extension skills reaching Codex, which already
explains the target's other oddity (the chmod), gets a sentence on why it answers the question.

**Alternatives**:

- Answer only without a terminal (`if [ -t 0 ]; then …; else printf 'y\n' | …; fi`): a person still
  gets the question. It makes the target behave differently for an agent and a person, for a choice
  the diff review already covers, and adds a branch to a target whose point is to be repeatable.
- Leave the target and tell agents to run `yes y | make speckit-upgrade` (AGENTS.md): the fix would
  live in a document every agent has to remember, and `yes` would also accept any future question.
- Ask Spec Kit for a `--yes` on `extension update` (as `init` has): the right fix upstream, but it
  doesn't help 1.5.0, and the pipe can be dropped when it lands.

**Files likely to change**:

- `Makefile`
- `docs/decisions.md`

**Tests to add or update**:

- None in `tests/`: the Makefile has no automated tests, and `make test` doesn't reach it. The test
  phase runs the target with standard input closed (`</dev/null`) on a scratch copy of the
  repository whose registry has `assess` at 1.0.2, so an update exists: on `main` it must stop at
  line 44 with exit 2, and with the fix it must update `assess`, run through the chmod and
  `integration status`, and exit 0. On the real repository, with every extension up to date, the
  target must still exit 0 and change no file.

## Risks & Considerations

- An extension update is accepted without a person seeing the question. The update comes from the
  catalog the extension was installed from, as `extension add` did, and its files land in the
  working tree, not in a commit: the diff review that the target's comment and `AGENTS.md` ask for
  is where it is kept or discarded.
- `extension update` reaches the network (the catalog). That is unchanged by the fix.

## Open Questions

- None.

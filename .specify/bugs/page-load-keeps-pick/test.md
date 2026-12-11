# Bug Verification: a model picked before the page loads is switched back to Ensemble

- **Slug**: page-load-keeps-pick
- **Tested**: 2026-12-11
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

The bug reproduces in headless Chrome on `main` (`98f1a9f`), and not with the fix. On `main`, a model
picked by keyboard before the opening arrived was replaced by Ensemble. With the fix, the Model
can't take the focus until the opening has run, and then a pick stays. The API is unchanged:
its default is still the local model, and a call naming a model gets it. No regression: 1885 unit
tests pass. Two findings correct the assessment. A mouse pick was never possible in the window,
because Gradio covers the Model with its progress overlay. And what the page shows is that overlay,
not the greyed-out Model that the fix's README sentence describes.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction, before the fix (control) | `page_load_race.py <worktree of main> control 4` (below) | fail, as expected | A keyboard pick of fc-a at 3.7 s, then the opening at 4 s: the Model shows `Ensemble`. The pick is lost. |
| Reproduction, with the fix | `page_load_race.py <repo> fixed 4` | pass | The Model is disabled from the first draw. Neither the mouse nor the keyboard can pick. After the opening it shows `Ensemble`, enabled, and a pick of fc-a is still there 6 s later. |
| The API, with the fix | the same run, through `gradio_client` | pass | `/ask`'s Model defaults to `fake-llm`. A call naming `fc-a` reached fc-a only, and a call naming no model reached the local model only. |
| New and updated tests | `uv run pytest tests/unit/test_interface.py` | pass | 181 passed, `test_with_the_default_on_the_model_is_locked_until_the_opening_picks_the_ensemble` included. The fix report shows it failing without the fix. |
| Regression suite | `make test` | pass | 1885 passed, 84 deselected, in 52 s. |
| Lint | `make lint-check` | pass | All checks passed, 163 files already formatted. |
| Integration tests | `make test-integration` | skipped | The running stack serves `main`'s code. Running the branch there takes `make up`, which empties the library (constitution, Principle II), and the change reaches no model. |

**The harness.** `page_load_race.py`, in the session's scratchpad, not committed. It builds the whole
interface the unit tests build (`tests/unit/test_interface.py::ensemble_interface`, with
`default=True`): the fake local model and FakeCloud's fc-a, fc-b and fc-c, on a temporary library
holding one book. Its opening is wrapped to answer 4 s late, as a slow network or a busy queue would
make it. It serves the interface on `127.0.0.1` and drives it in Google Chrome, headless, through
Playwright (`uv run --with playwright`, nothing added to the project). It opens the Chat tab, waits a
second, and tries a mouse pick of fc-a, then a keyboard pick: focus, select all, type `fc-a`, Enter.
It reads the Model after the opening, picks fc-a again, and reads it once more after 6 s. Then it
calls `/ask` through `gradio_client`. The control ran the same script on a detached worktree of
`main`, removed afterwards.

## Output Excerpts

Control, on `main`:

```json
"at_draw": {"value": "fake-llm · local", "disabled": false},
"on_top_of_model_center": "svg.[object SVGAnimatedString]",
"early_mouse_pick_made": "no: TimeoutError; options shown: []",
"early_keyboard_pick_made": true,
"after_early_keyboard_pick": {"value": "fc-a · FakeCloud", "disabled": false},
"after_opening": {"value": "Ensemble", "disabled": false},
```

With the fix:

```json
"at_draw": {"value": "fake-llm · local", "disabled": true},
"early_mouse_pick_made": "no: TimeoutError; options shown: []",
"early_keyboard_pick_made": "no: the Model can't take the focus",
"after_opening": {"value": "Ensemble", "disabled": false},
"late_pick_made": true,
"after_late_pick": {"value": "fc-a · FakeCloud", "disabled": false},
"model_default": "fake-llm",
"calls_naming_fc_a": {"fc-a": 1, "fc-b": 0, "fc-c": 0, "local": 0},
"calls_naming_no_model": {"fc-a": 0, "fc-b": 0, "fc-c": 0, "local": 1}
```

## Findings

- **The mouse couldn't pick in the window, even on `main`.** The Model is an output of the opening.
  So, while the opening is pending, Gradio covers it with its progress overlay ("processing | 1.1s",
  the load event's default `show_progress`). The overlay hides its value and takes the clicks: the
  element at the Model's centre is the overlay's spinner, and a click opened no options. The path
  that reached the bug was the keyboard. Tab reaches the input under the overlay, and typed text
  opens an options list drawn above it, so a pick lands and the opening then overwrites it. The
  assessment's reproduction (a mouse pick on a slowed network) wouldn't have shown the bug.
  The fix doesn't rely on the overlay, which a later `show_progress="hidden"` on the opening, set
  to stop it flickering, would remove.
- **The fix's README sentence describes what the page doesn't show.** It says "Model" stays
  "greyed out until the tab has opened on Ensemble". During the opening the page shows Gradio's
  overlay over the Model, and the lock is underneath it, so nothing greyed out is seen. The same
  goes for the assessment's risk "A greyed Model on first draw". `docs/decisions.md` doesn't say
  "greyed". The README sentence should say instead that the Model can't be picked until the tab
  has opened: Gradio covers it while the opening runs, and it is locked underneath. This command
  writes only inside `.specify/bugs/page-load-keeps-pick/`, so the owner had the sentence corrected
  after it, to say that.

## Residual Risks

- **Not on the running stack, nor with real cloud models.** The race is between the page and an event
  that calls no model, so the fakes take nothing out of it. The 4 s delay is injected on the server,
  where a real one would come from the network or the queue.
- **The browser drove the Chat tab only.** The Summarization tab's Model is built by the same
  `build_model_choice()`, and the unit test checks its lock and its unlock.
- **One browser.** Google Chrome, headless. Firefox wasn't tried. The lock is the input's `disabled`
  attribute, which every browser honours.
- **An opening that never arrives leaves the Model locked**, as the assessment says. It wasn't
  exercised. Questions then go to the local model.

## Recommendation

Close the bug: the README sentence has been corrected since (Findings). The behavior is verified end to end
in a real browser: the bug reproduces on `main` and not with the fix, the API is unchanged, and the
unit suite passes. The wording is a fix to this branch's own documentation, not new work, so it
belongs in this pull request, not in a bead.

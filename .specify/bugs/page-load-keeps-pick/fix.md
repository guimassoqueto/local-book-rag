# Bug Fix: a model picked before the page loads is switched back to Ensemble

- **Slug**: page-load-keeps-pick
- **Fixed**: 2026-12-11
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

When the tabs open on the ensemble, the Model is built locked, and the opening unlocks it in the same
update that picks the ensemble. No model can be picked before the opening arrives, so the opening
has no pick to overwrite. With `ENSEMBLE_DEFAULT` off, the Model isn't locked, as before.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `app/interface/model_choice.py` | modified | The Model gets `interactive=False if opens else None` at build, and `on_page_load`'s update of it `interactive=True`. The module's and `ModelChoice`'s docstrings say why. |
| `tests/unit/test_interface.py` | added test, updated test | The lock and the unlock with the default on, and no lock with it off. |
| `README.md` | modified | Ensembles, "Tabs that open on the ensemble": "Model" can't be picked until the tab has opened on Ensemble; Gradio covers it while the tab opens, and it stays locked underneath. First written as "stays greyed out", which `test.md` found isn't what the page shows. |
| `docs/decisions.md` | modified | "Tabs that open on the ensemble" gains "The Model is locked until the tab opens": the race, why the opening can't skip a pick, and that the lock is the browser's alone. |

## Diff Highlights

```python
model = gr.Dropdown(
    ...
    info=_MODEL_INFO[opens],
    interactive=False if opens else None,
)
...
def on_page_load(...):
    return (
        gr.Dropdown(choices=choices, value=ENSEMBLE_CHOICE, interactive=True),
        ...
    )
```

`interactive` stays unset (`None`) without the opening, so Gradio infers it from the Model being an
input, as it did before.

## Tests Added or Updated

- `tests/unit/test_interface.py::test_with_the_default_on_the_model_is_locked_until_the_opening_picks_the_ensemble`
  — both tabs' Model is built with `interactive=False`, and each tab's opening returns the Model
  on `<ensemble>` with `interactive=True`. It fails on the code before the fix:
  `assert [None, None] == [False, False]`.
- `tests/unit/test_interface.py::test_with_the_default_off_no_tab_opens_on_the_ensemble` — now also
  asserts that the Model isn't locked, with the ensemble enabled and with cloud models alone.
- Unchanged and still passing:
  `test_with_the_default_on_a_call_that_names_no_model_still_goes_to_the_local_model`, so the
  lock changes neither the API's default for the Model, still the local model, nor whether `/ask` and
  `/summarize` take it. `test_with_the_default_on_the_chat_tab_opens_on_the_ensemble_with_its_notice_in_one_update`
  still finds the opening reading nothing from the page.

## Local Verification

- Commands run:
  - `uv run pytest tests/unit/test_interface.py -k "locked or default_off"` with
    `model_choice.py` stashed → 1 failed (the new test), 1 passed: the test catches the bug.
  - The same tests with the fix → passed.
  - `make lint-check` → "All checks passed!", 163 files already formatted.
  - `make test` → 1885 passed, 84 deselected, in 52 s.
- Manual checks: none in a browser yet. Gradio 6.33 checks `interactive` nowhere outside the
  browser (`blocks.py`, `components/dropdown.py`, `components/base.py`), which the unchanged API
  test confirms for the defaults.

## Deviations from Assessment

None.

## Follow-ups

- None found. `/speckit-bug-test` should load the page on the running stack with
  `ENSEMBLE_ENABLED` and `ENSEMBLE_DEFAULT` on, and check that the Model is greyed out until both
  tabs show Ensemble, that it can be picked after, and that `/ask` still gives the local model as
  its default (assessment, Risks & Considerations).

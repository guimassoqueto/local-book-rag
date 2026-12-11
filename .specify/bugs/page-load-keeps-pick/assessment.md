# Bug Assessment: a model picked before the page loads is switched back to Ensemble

- **Slug**: page-load-keeps-pick
- **Created**: 2026-12-11
- **Source**: pasted text (bead iss-m3y)
- **Verdict**: valid
- **Severity**: low

## Report (verbatim or summarized)

iss-m3y, "A model picked before the page loads is switched back to Ensemble", discovered from
iss-4ug, found by the code review of PR #49 (`specs/015-ensemble-default`) and left there as a
design change:

> With ENSEMBLE_ENABLED and ENSEMBLE_DEFAULT true, each tab's page-load event
> (app/interface/model_choice.py, on_page_load, about line 172) sets the Model to the ensemble
> without reading what is picked. A pick made after the page draws but before that event's update
> arrives, the local model or a cloud model, is overwritten with Ensemble; the notice does show with
> it, so nothing is sent unannounced, but the user's pick is lost. A fix could lock the Model until
> the opening has run, or have the opening skip a Model already changed; the local model, being the
> built value, can't be told apart from no pick.

## Symptom

With both settings on, the Chat and Summarization tabs draw with the Model on the local model, its
value at build, and the Model can be picked at once. Each tab's opening, a page-load event, then
sets the Model to Ensemble whatever it holds. A model picked between the page drawing and that
update arriving is replaced by Ensemble. Expected: either the pick survives, or the Model can't be
picked until the tab has opened, so there is nothing to lose. The README promises "You can still
pick another model before asking".

## Reproduction

Not reproduced in a browser in this assessment: the window is one round trip on the queue, too
short to hit by hand on localhost. It follows from the code and from Gradio's protocol:

1. Start the app with `ENSEMBLE_ENABLED=true`, `ENSEMBLE_DEFAULT=true` and a cloud provider's key
   and allowed models, so the Model shows.
2. Open the page with the network slowed (the browser's developer tools, "Slow 3G"), so the
   opening's update arrives late.
3. As soon as the Chat tab draws, pick a cloud model in Model. Its fallbacks and notice show.
4. The opening's update arrives: Model shows Ensemble, the fallbacks hide, the Panel, the
   Synthesizer and the ensemble's notice show. The pick is gone, and a question asked now goes to
   the panel and the synthesizer.

## Suspected Code Paths

- `app/interface/model_choice.py:86` — the Model is built with `value=offered[0].name` and no
  `interactive`, so it can be picked from the first draw, before the tab has opened.
- `app/interface/model_choice.py:172` (`on_page_load`) — takes no inputs and returns
  `gr.Dropdown(choices=choices, value=ENSEMBLE_CHOICE)` unconditionally. Reading nothing is by
  design (`tests/unit/test_interface.py:1723`: "It reads nothing from the page, so that every load
  starts over, whatever was picked before").
- `app/interface/gradio_app.py:52` — wires each tab's opening with `interface.load(...)`, private to
  the API.

## Root Cause Hypothesis

High confidence. The opening's update is applied whenever it arrives, and nothing stops a pick
before it: the Model is interactive from the first draw. The bead's second fix, letting the opening
skip a Model already changed, can't work from the server. Gradio 6.33's client sends an event's
inputs when it joins the queue (`routes.py`, `queue_join` takes a `PredictBody` with the data), and
the load event is dispatched as the page mounts, before any pick. Reading the Model there always
sees its built value. And the local model is that value, so a pick of it couldn't be told apart
from no pick anyway.

## Proposed Remediation

**Preferred**: lock the Model until the tab has opened. When `panels.opens_tabs` is true,
`build_model_choice()` builds the Model with `interactive=False`, and `on_page_load()`'s update of
the Model adds `interactive=True` beside `value=ENSEMBLE_CHOICE`, in the same single update as the
notice, the panel and the synthesizer. Until the update arrives, the Model shows the local model
greyed out and can't be picked. Once it arrives, the tab is on Ensemble and every pick from then on
is the user's and stays. With `opens_tabs` false, nothing changes: no lock, no page-load event.

This keeps every promise of `specs/015-ensemble-default`. The API's default for the Model stays
its value at build, the local model (FR-010): Gradio 6.33 checks `interactive` nowhere outside
the browser, so neither `get_api_info()` nor an input's preprocessing changes. A question asked
before the page has loaded still goes to the local model (FR-004), since the Model's value is sent
whether it is locked or not. The opening still reads nothing from the page.

**Alternatives**:
- **Skip a Model already changed**: can't work, as the root cause says.
- **Hide the Model until the tab has opened** (`visible=False` at build, shown by the opening): no
  pick is possible either, but the layout jumps when the controls appear, and the info text that
  says what the tab opens on can't be read before it does.
- **Lock Ask and Summarize as well**: not needed. A request sent before the page has loaded goes
  to the local model, which FR-004 allows and the README says.

**Files likely to change**:
- `app/interface/model_choice.py` — the lock at build and the unlock in `on_page_load`, and the
  module and `ModelChoice` docstrings that describe the opening.
- `tests/unit/test_interface.py` — the tests below.
- `README.md` (Ensembles, "Tabs that open on the ensemble") — the Model can be picked once the
  page has loaded.
- `docs/decisions.md` ("Tabs that open on the ensemble", "A page-load event, not the dropdown's
  value") — why the Model is locked until the opening, and why the opening can't skip a pick.

**Tests to add or update**:
- With the default on, both tabs' Model is built with `interactive=False`, and the opening's
  update of the Model sets `interactive=True` with the ensemble.
- With the default off, with or without the ensemble enabled, the Model isn't locked
  (`interactive` left unset, as today).
- The existing `test_with_the_default_on_a_call_that_names_no_model_still_goes_to_the_local_model`
  keeps passing unchanged: the lock doesn't change the API's defaults. It could also check that the
  Model is still a parameter of `/ask` and `/summarize`.
- `test_with_the_default_on_the_chat_tab_opens_on_the_ensemble_with_its_notice_in_one_update`
  keeps `chat.inputs == []`.

## Risks & Considerations

- **An opening that never arrives leaves the Model locked.** `on_page_load` can't fail on the
  service's refusal (`ensemble_notice_text` returns the reason as text), so only a server that
  can't be reached would leave it so, and then nothing on the page works anyway. Questions still go
  to the local model.
- **A greyed Model on first draw.** For the length of one round trip, the Model shows the local
  model, disabled, under the info "The ensemble unless you pick another for this tab." That is what
  the tab is about to do, and the update follows at once.
- **Gradio's interactivity is the browser's only.** A call to the API, which the lock can't
  reach, keeps naming any offered model, as it does today.
- **Real browser check.** Unit tests call the handlers, not the page. `/speckit-bug-test` should
  load the page on the running stack with the settings on and confirm the Model is locked, then
  opens on Ensemble and can be picked (Principle V's spirit, though no prompt or parser changes).
- **`specs/015-ensemble-default` is history** (Principle VIII): its research R3 and contract stay
  as they are, and the change is recorded in `docs/decisions.md` and the README.

## Open Questions

None.

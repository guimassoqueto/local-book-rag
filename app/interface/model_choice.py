"""The models a tab's request goes to, chosen in that tab (specs/008-cloud-llm-providers, R13).

The Chat and Summarization tabs each build their own, so each keeps its own choice (FR-009). Without
a cloud model offered, nothing shows, and every request goes to the local model (FR-006). With the
ensemble on, the Model choice ends with it, and its panel and synthesizer show while it is picked
(specs/013-llm-ensemble, contracts/interface.md); with it off, none of that is built.

When the service says the tabs open on the ensemble (ENSEMBLE_DEFAULT), each tab's choice comes
with an opening: an event for every page load that picks the ensemble and shows its notice in one
update. The Model itself is still built on the local model, since Gradio's API takes a component's
value at build as the default of an input a call leaves out: the page opens on the ensemble, and a
call that names no model stays local (specs/015-ensemble-default, research.md R3). It is built locked,
and the opening unlocks it: a pick made before the opening arrived would be lost to it, and the
opening can't tell one apart, since Gradio sends an event's inputs as the page mounts
(.specify/bugs/page-load-keeps-pick).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import gradio as gr

from app.errors import ModelChoiceError
from app.generation.choices import ModelChoices
from app.generation.ensemble import PanelChoices
from app.interface.formatting import Subject, model_notice, option_label

# The Model choice's value for the ensemble, which no model's name can be: names hold no angle brackets.
ENSEMBLE_CHOICE = "<ensemble>"

_PANEL_INFO = {
    "question": "Two or more models, each answering on its own.",
    "chapter": "Two or more models, each summarizing on its own.",
}
_SYNTHESIZER_INFO = {
    "question": "Writes the final answer from the panel's, checked against the passages.",
    "chapter": "Writes the final summary from the panel's.",
}
_MODEL_INFO = {
    False: "The local model unless you pick another for this tab.",
    True: "The ensemble unless you pick another for this tab.",
}


@dataclass(frozen=True)
class Opening:
    """How a tab opens on the ensemble: a handler for every page load, which reads nothing from the
    page, and the components it updates (specs/015-ensemble-default, contracts/interface.md)."""

    handler: Callable[[], tuple[Any, ...]]
    outputs: list[Any]


@dataclass(frozen=True)
class ModelChoice:
    """One tab's components.

    Attributes:
        model: the model picked; the local one on every page load, unless the tab opens on the
            ensemble, when it is locked until the opening picks the ensemble. With the ensemble on,
            it may be the ensemble, ENSEMBLE_CHOICE.
        fallbacks: the cloud models to ask, in the order chosen, if it fails; shown while a cloud
            model is picked.
        notice: what goes where, shown while a cloud model or the ensemble is picked.
        members: the ensemble's panel, shown while it is picked; None with the ensemble off.
        synthesizer: the ensemble's synthesizer, likewise.
        opening: the page-load event that opens the tab on the ensemble, for the page to wire; None
            unless the service says the tabs open on it.
    """

    model: gr.Dropdown
    fallbacks: gr.Dropdown
    notice: gr.Markdown
    members: gr.Dropdown | None = None
    synthesizer: gr.Dropdown | None = None
    opening: Opening | None = None


def build_model_choice(models: ModelChoices, subject: Subject, panels: PanelChoices | None = None) -> ModelChoice:
    """The Model dropdown, its fallbacks and its notice, in the tab being built, and the ensemble's
    panel and synthesizer when it is on."""
    offered = models.offered()
    ensemble = panels is not None and panels.enabled
    opens = panels is not None and panels.opens_tabs
    choices = [(option_label(option), option.name) for option in offered]
    if ensemble:
        choices.append(("Ensemble", ENSEMBLE_CHOICE))
    # Built on the local model even when the tab opens on the ensemble: the API's default (FR-010).
    # Locked then until the opening, which would overwrite a pick; the lock is the page's alone.
    model = gr.Dropdown(
        label="Model",
        choices=choices,
        value=offered[0].name,
        visible=models.has_cloud(),
        info=_MODEL_INFO[opens],
        interactive=False if opens else None,
    )
    fallbacks = gr.Dropdown(
        label="If it fails, then",
        choices=[],
        value=[],
        multiselect=True,
        visible=False,
        info="Asked in the order chosen. The local model answers last.",
    )
    notice = gr.Markdown(visible=False)
    if panels is None or not ensemble:
        _wire_sequence(models, subject, model, fallbacks, notice)
        return ModelChoice(model, fallbacks, notice)

    default_members, default_synthesizer = panels.defaults() or ((), None)
    members = gr.Dropdown(
        label="Panel",
        choices=[(option_label(option), option.name) for option in panels.offered()],
        value=list(default_members),
        multiselect=True,
        visible=False,
        info=_PANEL_INFO[subject],
    )
    synthesizer = gr.Dropdown(
        label="Synthesizer",
        choices=synthesizer_choices(panels, default_members),
        value=default_synthesizer,
        visible=False,
        info=_SYNTHESIZER_INFO[subject],
    )

    def text(name: str, chosen: Sequence[str] | None, panel: list[str] | None, writer: str | None) -> str:
        if name == ENSEMBLE_CHOICE:
            return ensemble_notice_text(panels, panel, writer, subject)
        return notice_text(models, name, chosen or (), subject)

    def on_model_pick(
        name: str, panel: list[str] | None, writer: str | None
    ) -> tuple[gr.Dropdown, gr.Markdown, gr.Dropdown, gr.Dropdown]:
        picked = name == ENSEMBLE_CHOICE
        others = [] if picked else [(option_label(option), option.name) for option in models.fallback_options(name)]
        offered_after = gr.Dropdown(choices=others, value=[], multiselect=True, visible=picks_cloud(models, name))
        return (
            offered_after,
            _notice(text(name, (), panel, writer)),
            gr.Dropdown(visible=picked),
            gr.Dropdown(visible=picked),
        )

    def on_fallbacks_pick(
        name: str, chosen: list[str] | None, panel: list[str] | None, writer: str | None
    ) -> gr.Markdown:
        return _notice(text(name, chosen, panel, writer))

    def on_members_pick(name: str, panel: list[str] | None, writer: str | None) -> tuple[gr.Dropdown, gr.Markdown]:
        # A synthesizer the service no longer offers beside this panel is cleared, and has to be named again.
        left = synthesizer_choices(panels, panel or ())
        kept = writer if writer in [value for _, value in left] else None
        return gr.Dropdown(choices=left, value=kept), _notice(text(name, (), panel, kept))

    def on_synthesizer_pick(name: str, panel: list[str] | None, writer: str | None) -> gr.Markdown:
        return _notice(text(name, (), panel, writer))

    ensemble_inputs = [members, synthesizer]
    model.change(
        on_model_pick,
        inputs=[model, *ensemble_inputs],
        outputs=[fallbacks, notice, members, synthesizer],
        api_visibility="private",
    )
    fallbacks.change(
        on_fallbacks_pick, inputs=[model, fallbacks, *ensemble_inputs], outputs=notice, api_visibility="private"
    )
    members.change(
        on_members_pick, inputs=[model, *ensemble_inputs], outputs=[synthesizer, notice], api_visibility="private"
    )
    synthesizer.change(on_synthesizer_pick, inputs=[model, *ensemble_inputs], outputs=notice, api_visibility="private")
    if not opens:
        return ModelChoice(model, fallbacks, notice, members, synthesizer)

    def on_page_load() -> tuple[gr.Dropdown, gr.Dropdown, gr.Markdown, gr.Dropdown, gr.Dropdown]:
        # The pick and its notice in one update: no request reaches the ensemble before its notice
        # shows, and one sent before the page has loaded goes to the local model (FR-004).
        return (
            # Its own choices again, so that Gradio finds the value among them, and unlocked: from
            # now on a pick is the user's, and stays.
            gr.Dropdown(choices=choices, value=ENSEMBLE_CHOICE, interactive=True),
            gr.Dropdown(choices=[], value=[], multiselect=True, visible=False),
            _notice(ensemble_notice_text(panels, default_members, default_synthesizer, subject)),
            gr.Dropdown(visible=True),
            gr.Dropdown(visible=True),
        )

    opening = Opening(on_page_load, [model, fallbacks, notice, members, synthesizer])
    return ModelChoice(model, fallbacks, notice, members, synthesizer, opening)


def _wire_sequence(
    models: ModelChoices, subject: Subject, model: gr.Dropdown, fallbacks: gr.Dropdown, notice: gr.Markdown
) -> None:
    """The events of a choice without the ensemble, as before it existed."""

    def on_model_change(name: str) -> tuple[gr.Dropdown, gr.Markdown]:
        others = [(option_label(option), option.name) for option in models.fallback_options(name)]
        text = notice_text(models, name, (), subject)
        offered_after = gr.Dropdown(choices=others, value=[], multiselect=True, visible=picks_cloud(models, name))
        return offered_after, _notice(text)

    def on_fallbacks_change(name: str, chosen: list[str] | None) -> gr.Markdown:
        return _notice(notice_text(models, name, chosen or (), subject))

    model.change(on_model_change, inputs=model, outputs=[fallbacks, notice], api_visibility="private")
    fallbacks.change(on_fallbacks_change, inputs=[model, fallbacks], outputs=notice, api_visibility="private")


def notice_text(models: ModelChoices, model: str | None, fallbacks: Sequence[str], subject: Subject) -> str:
    """The notice for a sequence, or why it is refused, as the service would refuse it (FR-010)."""
    try:
        return model_notice(models.describe(model, fallbacks), subject)
    except ModelChoiceError as exc:
        return str(exc)


def ensemble_notice_text(
    panels: PanelChoices, members: Sequence[str] | None, synthesizer: str | None, subject: Subject
) -> str:
    """The ensemble's notice for the tab's panel and synthesizer, or why the service refuses them
    (FR-009): a request goes only to the models this names."""
    panel, writer = tab_panel(members, synthesizer)
    try:
        return panels.notice(panels.describe(panel, writer), subject)
    except ModelChoiceError as exc:
        return str(exc)


def tab_panel(members: Sequence[str] | None, synthesizer: str | None) -> tuple[list[str], str]:
    """The panel and the synthesizer as a tab's controls hold them. An emptied control names no model,
    where None would ask the service for the default."""
    return list(members or ()), synthesizer or ""


def synthesizer_choices(panels: PanelChoices, members: Sequence[str]) -> list[tuple[str, str]]:
    """The models the service offers to write the final answer beside these members."""
    return [(option_label(option), option.name) for option in panels.synthesizers(members)]


def picks_cloud(models: ModelChoices, model: str | None) -> bool:
    """Whether the model picked is a cloud model, which can have fallbacks."""
    try:
        return not models.describe(model, ())[0].local
    except ModelChoiceError:
        return False


def _notice(text: str) -> gr.Markdown:
    return gr.Markdown(text, visible=bool(text))

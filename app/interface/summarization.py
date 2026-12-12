"""The Summarization tab: comprehensive summaries of whole chapters.

The tab opens on the comprehensive type, the owner's choice, while the `summarize` command keeps
standard (specs/015-ensemble-default, research.md R4).
"""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain
from typing import Any

import gradio as gr

from app.container import Container
from app.generation.ensemble import EnsembleChoice
from app.generation.ensemble_summaries import EnsembleSummary
from app.generation.summarization import ChapterSummary, SummaryFile
from app.interface.common import Keeper, build_keeper, build_member_views, reports_errors
from app.interface.formatting import (
    chapter_choices,
    ensemble_summary_report,
    member_summary_box,
    member_summary_title,
    summary_report,
)
from app.interface.model_choice import ENSEMBLE_CHOICE, ModelChoice, build_model_choice, tab_panel

SAME_AS_BOOK = "Same as the book"
# The type the tab opens on when the configuration offers it; none is picked when it doesn't.
OPENING_TYPE = "comprehensive"


@dataclass(frozen=True)
class SummarizationTab:
    """What the rest of the interface needs from this tab.

    Attributes:
        book: the book picked, which the page keeps in step with the library.
        choice: the tab's model choice, whose opening the page wires to every load
            (specs/015-ensemble-default).
    """

    book: gr.Dropdown
    choice: ModelChoice


def build_summarization_tab(container: Container) -> SummarizationTab:
    types = container.summaries.summary_types()
    languages = [SAME_AS_BOOK, *container.settings.generation.response_languages]

    with gr.Tab("Summarization"):
        with gr.Row():
            book = gr.Dropdown(label="Book", choices=[])
            chapter = gr.Dropdown(label="Chapter", choices=[])
        with gr.Row():
            opening_type = OPENING_TYPE if OPENING_TYPE in types else None
            summary_type = gr.Radio(label="Summary type", choices=types, value=opening_type)
            language = gr.Dropdown(label="Write in", choices=languages, value=SAME_AS_BOOK)
        choice = build_model_choice(container.models, "chapter", container.panels)
        generate = gr.Button("Generate the summary", variant="primary")

        report = gr.Markdown()
        summary_text = gr.Markdown(container=True, min_height=120)
        # "Save to vault" with the vault set, "Download the summary" without (specs/016-obsidian-vault).
        keeper = build_keeper(
            container.vault,
            "Download the summary",
            lambda summary: _summary_file(container, summary),
            container.vault.save_summary,
        )
        # A closed accordion for each model offered, which a request fills in its panel's order, each
        # with its member's report line, its whole summary and its download (specs/013-llm-ensemble,
        # contracts/interface.md). Built only with the ensemble on.
        views = build_member_views(len(container.panels.offered()), "summary") if container.panels.enabled else []

    @reports_errors
    def on_book_change(book_id: str | None) -> gr.Dropdown:
        if not book_id:
            return gr.Dropdown(choices=[], value=None)
        return gr.Dropdown(choices=chapter_choices(container.books.chapters(book_id), include_all=False), value=None)

    @reports_errors
    def on_generate(
        book_id: str | None,
        number: int | None,
        chosen_type: str,
        target: str,
        model: str | None = None,
        fallbacks: list[str] | None = None,
        progress: gr.Progress = gr.Progress(),  # noqa: B008
    ) -> tuple[Any, ...]:
        if not book_id or number is None:
            raise gr.Error("Choose a book and a chapter first.")
        # The progress shows what the service says, a model's failure and the next one included.
        summary = container.summaries.summarize(
            book_id,
            number,
            chosen_type,
            None if target == SAME_AS_BOOK else target,
            on_progress=lambda message: progress(0, desc=message),
            model=model,
            fallbacks=tuple(fallbacks or ()),
        )
        report_text = summary_report(summary, container.models)
        return report_text, summary.text, *keeper.offer(summary)

    @reports_errors
    def on_generate_with_ensemble(
        book_id: str | None,
        number: int | None,
        chosen_type: str,
        target: str,
        model: str | None = None,
        fallbacks: list[str] | None = None,
        members: list[str] | None = None,
        synthesizer: str | None = None,
        progress: gr.Progress = gr.Progress(),  # noqa: B008
    ) -> Iterator[tuple[Any, ...]]:
        if not book_id or number is None:
            raise gr.Error("Choose a book and a chapter first.")
        picked = model == ENSEMBLE_CHOICE
        panel, writer = tab_panel(members, synthesizer) if picked else (None, None)
        choice = container.panels.choose(picked, None if picked else model, fallbacks or (), panel, writer)
        language = None if target == SAME_AS_BOOK else target
        if not isinstance(choice, EnsembleChoice):
            single = on_generate(book_id, number, chosen_type, target, choice.model, list(choice.fallbacks), progress)
            yield (*single, *chain.from_iterable(view.hide() for view in views))
            return

        def say(message: str) -> None:
            progress(0, desc=message)

        stream = container.ensemble_summaries.stream(  # type: ignore[union-attr]
            book_id, number, chosen_type, language, say, choice.members, choice.synthesizer
        )
        summary: EnsembleSummary | None = None
        for event in stream:
            if isinstance(event, EnsembleSummary):
                summary = event
            else:
                say(event)
                # Gradio stops a generator whose page closed at its next yield, and a plain handler
                # never: so a request no one waits for asks no synthesizer (Edge Cases; FR-011).
                yield unchanged
        assert summary is not None  # stream() always ends with one
        shown = [
            view.show(
                member_summary_title(member, container.models),
                member_summary_box(member, container.models),
                container.ensemble_summaries.member_file(member),
                close=True,
            )
            for member, view in zip(summary.members, views, strict=False)
        ]
        hidden = [view.hide() for view in views[len(shown) :]]
        written = ensemble_summary_report(summary, container.models), *_final_view(keeper, summary)
        yield (*written, *chain.from_iterable([*shown, *hidden]))

    book.change(on_book_change, inputs=book, outputs=chapter, api_visibility="private")
    inputs = [book, chapter, summary_type, language, choice.model, choice.fallbacks]
    outputs = [report, summary_text, *keeper.components]
    # What the ensemble's handler yields while it waits: no output changes.
    unchanged = (gr.skip(),) * (len(outputs) + sum(len(view.components) for view in views))
    if not container.panels.enabled:
        generate.click(on_generate, inputs=inputs, outputs=outputs, api_name="summarize")
    else:
        generate.click(
            on_generate_with_ensemble,
            inputs=[*inputs, choice.members, choice.synthesizer],
            outputs=[*outputs, *(component for view in views for component in view.components)],
            api_name="summarize",
        )
    return SummarizationTab(book, choice)


def _final_view(keeper: Keeper, summary: EnsembleSummary) -> tuple[Any, ...]:
    """The final summary, offered to the download or the save only when there is one (FR-025)."""
    if summary.final is None:
        return "", *keeper.offer(None)
    return summary.final.text, *keeper.offer(summary)


def _summary_file(container: Container, summary: ChapterSummary | EnsembleSummary) -> SummaryFile:
    """The file a download holds: a single model's summary, or an ensemble's final one."""
    if isinstance(summary, EnsembleSummary):
        return container.ensemble_summaries.summary_file(summary)  # type: ignore[union-attr]
    return container.summaries.summary_file(summary)

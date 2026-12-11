"""The Chat tab: questions about one book, a chapter, or several books."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import chain
from typing import Any

import gradio as gr

from app.container import Container
from app.errors import AllModelsFailedError
from app.generation.base import AttemptFailed, TextDelta
from app.generation.ensemble import EnsembleChoice, SingleChoice
from app.generation.ensemble_answers import EnsembleAnswer, FinalStarted, MemberDelta, MemberDone, MembersAsked
from app.generation.question_answering import Answer
from app.interface.common import Download, MemberView, build_download, build_member_views, reports_errors
from app.interface.formatting import (
    ALL_CHAPTERS,
    WRITING,
    chapter_choices,
    ensemble_found_status,
    ensemble_passages_markdown,
    ensemble_sources_markdown,
    ensemble_status,
    every_model_failed_status,
    failure_status,
    final_started_status,
    found_status,
    member_box,
    member_end_status,
    member_title,
    member_writing_title,
    passages_markdown,
    sources_markdown,
    timing_markdown,
)
from app.interface.model_choice import ENSEMBLE_CHOICE, ModelChoice, build_model_choice, tab_panel
from app.retrieval.base import RetrievalFilters
from app.retrieval.pipeline import RetrievalResult

SAME_AS_QUESTION = "Same as the question"


@dataclass(frozen=True)
class ChatTab:
    """What the rest of the interface needs from this tab.

    Attributes:
        books: the books selected for questions.
        last_answer: the latest answer, in full, for the diagnostics: an Answer, or an
            EnsembleAnswer.
        answered: the event that ends with a new answer.
        choice: the tab's model choice, whose opening the page wires to every load
            (specs/015-ensemble-default).
    """

    books: gr.Dropdown
    last_answer: gr.State
    answered: Any
    choice: ModelChoice


def build_chat_tab(container: Container) -> ChatTab:
    languages = [SAME_AS_QUESTION, *container.settings.generation.response_languages]

    with gr.Tab("Chat"):
        with gr.Row():
            books = gr.Dropdown(
                label="Books", choices=[], multiselect=True, info="Leave it empty to search the whole library."
            )
            chapter = gr.Dropdown(
                label="Chapter",
                choices=chapter_choices([]),
                value=ALL_CHAPTERS,
                info="Select a single book to choose one of its chapters.",
            )
            language = gr.Dropdown(label="Answer in", choices=languages, value=SAME_AS_QUESTION)
        choice = build_model_choice(container.models, "question", container.panels)
        question = gr.Textbox(label="Question", lines=2, placeholder="What does the author mean by…")
        ask = gr.Button("Ask", variant="primary")

        status = gr.Markdown()
        answer = gr.Markdown(label="Answer", container=True, min_height=120)
        sources = gr.Markdown(label="Sources")
        # The final answer's download, then a closed accordion for each model offered, which a
        # request fills in its panel's order (specs/013-llm-ensemble, contracts/interface.md). Built
        # only with the ensemble on: without it, the tab is as it was.
        download = build_download("Download the answer") if container.panels.enabled else None
        views = build_member_views(len(container.panels.offered()), "answer") if container.panels.enabled else []
        with gr.Accordion("Retrieved passages", open=False):
            passages = gr.Markdown()
        last_answer = gr.State()

    @reports_errors
    def on_books_change(selected: list[str]) -> gr.Dropdown:
        if len(selected) != 1:
            return gr.Dropdown(choices=chapter_choices([]), value=ALL_CHAPTERS, interactive=False)
        chapters = container.books.chapters(selected[0])
        return gr.Dropdown(choices=chapter_choices(chapters), value=ALL_CHAPTERS, interactive=True)

    def request(text: str, selected: list[str], number: int, target: str) -> tuple[RetrievalFilters, str | None]:
        if not text.strip():
            raise gr.Error("Write a question first.")
        filters = RetrievalFilters(
            book_ids=tuple(selected),
            chapter_numbers=() if number == ALL_CHAPTERS else (number,),
        )
        return filters, None if target == SAME_AS_QUESTION else target

    @reports_errors
    def on_ask(
        text: str,
        selected: list[str],
        number: int,
        target: str,
        model: str | None = None,
        fallbacks: list[str] | None = None,
    ) -> Iterator[tuple[Any, ...]]:
        filters, language = request(text, selected, number, target)
        yield from _single(container, text, filters, language, SingleChoice(model, tuple(fallbacks or ())))

    @reports_errors
    def on_ask_with_ensemble(
        text: str,
        selected: list[str],
        number: int,
        target: str,
        model: str | None = None,
        fallbacks: list[str] | None = None,
        members: list[str] | None = None,
        synthesizer: str | None = None,
    ) -> Iterator[tuple[Any, ...]]:
        filters, language = request(text, selected, number, target)
        picked = model == ENSEMBLE_CHOICE
        panel, writer = tab_panel(members, synthesizer) if picked else (None, None)
        choice = container.panels.choose(picked, None if picked else model, fallbacks or (), panel, writer)
        assert download is not None
        if isinstance(choice, EnsembleChoice):
            yield from _ensemble(container, text, filters, language, choice, download, views)
            return
        for position, update in enumerate(_single(container, text, filters, language, choice)):
            # A request to one model offers its answer's file, and hides the members a request to
            # the ensemble showed.
            full = update[-1]
            if isinstance(full, Answer):
                file = download.offer(container.questions.answer_file(full))
            else:
                file = download.offer(None) if position == 0 else (gr.skip(),) * 3
            places = (view.hide() if position == 0 else MemberView.skip() for view in views)
            yield (*update, *file, *chain.from_iterable(places))

    books.change(on_books_change, inputs=books, outputs=chapter, api_visibility="private")
    outputs = [status, answer, sources, passages, last_answer]
    inputs = [question, books, chapter, language, choice.model, choice.fallbacks]
    if download is not None:
        inputs += [choice.members, choice.synthesizer]
        places = [component for view in views for component in view.components]
        answered = ask.click(
            on_ask_with_ensemble, inputs=inputs, outputs=[*outputs, *download.components, *places], api_name="ask"
        )
    else:
        answered = ask.click(on_ask, inputs=inputs, outputs=outputs, api_name="ask")
    return ChatTab(books, last_answer, answered, choice)


def _single(
    container: Container, text: str, filters: RetrievalFilters, language: str | None, choice: SingleChoice
) -> Iterator[tuple[Any, ...]]:
    """A question to one model and its fallbacks: the status, the answer, its sources and passages,
    and the full answer."""
    sequence = choice.fallbacks
    first = container.models.describe(choice.model, sequence)[0]
    written = ""
    yield "Searching the books…", "", "", "", None
    try:
        for event in container.questions.stream(text, filters, language, model=choice.model, fallbacks=sequence):
            if isinstance(event, RetrievalResult):
                yield found_status(len(event.passages), first), "", "", "", None
            elif isinstance(event, TextDelta):
                written += event.text
                yield gr.skip(), written, "", "", None
            elif isinstance(event, AttemptFailed):
                # What the failed model wrote is withdrawn: the next one starts from nothing.
                written = ""
                yield failure_status(event, container.models), "", "", "", None
            elif isinstance(event, Answer):
                yield (
                    timing_markdown(event, container.models),
                    event.text,
                    sources_markdown(event),
                    passages_markdown(event.passages, event.citations),
                    event,
                )
    except AllModelsFailedError as exc:
        # The last model's text is withdrawn too, before the error shows: no model answered.
        yield every_model_failed_status(exc), "", "", "", None
        raise


def _ensemble(
    container: Container,
    text: str,
    filters: RetrievalFilters,
    language: str | None,
    choice: EnsembleChoice,
    download: Download,
    views: Sequence[MemberView],
) -> Iterator[tuple[Any, ...]]:
    """A question to the ensemble: each update names what it changes, and skips the rest (research.md
    R7). The members stream into their accordions, in the panel's order, and the final answer into
    the main box. Each file is offered once its text is final."""
    members = container.panels.describe(choice.members, choice.synthesizer).members
    skip = gr.skip()

    def update(
        status: Any = skip,
        answer: Any = skip,
        sources: Any = skip,
        passages: Any = skip,
        last: Any = skip,
        file: tuple[Any, ...] = (skip,) * 3,
        changed: dict[int, tuple[Any, ...]] | None = None,
    ) -> tuple[Any, ...]:
        changed = changed or {}
        places = (changed.get(index, MemberView.skip()) for index in range(len(views)))
        return (status, answer, sources, passages, last, *file, *chain.from_iterable(places))

    hidden = {index: view.hide() for index, view in enumerate(views)}
    yield update("Searching the books…", "", "", "", None, download.offer(None), hidden)
    texts = [""] * len(members)
    waiting = list(range(len(members)))
    found = 0
    written = ""
    try:
        for event in container.ensemble_answers.stream(text, filters, language, choice.members, choice.synthesizer):
            if isinstance(event, RetrievalResult):
                found = len(event.passages)
            elif isinstance(event, MembersAsked):
                # Only once the members are asked: a search that found nothing asks none (Edge Cases).
                shown = {
                    index: views[index].show(member_writing_title(option), WRITING, close=True)
                    for index, option in enumerate(members)
                }
                yield update(ensemble_found_status(found, members), changed=shown)
            elif isinstance(event, MemberDelta):
                texts[event.index] += event.text
                yield update(changed={event.index: views[event.index].write(texts[event.index])})
            elif isinstance(event, MemberDone):
                ended = event.member
                waiting.remove(ended.index)
                status = member_end_status(ended, [members[index] for index in waiting], container.models)
                title = member_title(ended, container.models)
                place = views[ended.index].show(title, member_box(ended), container.ensemble_answers.member_file(ended))
                yield update(status, changed={ended.index: place})
            elif isinstance(event, FinalStarted):
                label = container.models.label_of(event.provider)
                yield update(final_started_status(event.model, label, event.synthesis, event.answers))
            elif isinstance(event, TextDelta):
                written += event.text
                yield update(answer=written)
            elif isinstance(event, EnsembleAnswer):
                final = event.final
                yield update(
                    ensemble_status(event, container.models),
                    final.text if final is not None else "",
                    ensemble_sources_markdown(event),
                    ensemble_passages_markdown(event),
                    event,
                    download.offer(container.ensemble_answers.answer_file(event)),
                    # Nothing retrieved asked no member: none shows.
                    {} if event.members else hidden,
                )
    except AllModelsFailedError as exc:
        # The local model's text is withdrawn too, before the error shows: no model answered.
        yield update(every_model_failed_status(exc), "")
        raise

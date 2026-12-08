"""The Research tab: what happened inside the latest question, and the state of the system."""

from typing import Any

import gradio as gr

from app.container import Container
from app.generation.ensemble_answers import EnsembleAnswer
from app.generation.question_answering import Answer
from app.interface.common import reports_errors
from app.interface.formatting import (
    SCORE_COLUMNS,
    ensemble_context,
    ensemble_run_markdown,
    ensemble_score_rows,
    gpu_markdown,
    members_prompt,
    prompt_text,
    reasoning_label,
    reasoning_text,
    run_markdown,
    score_rows,
)
from app.utils.gpu import query_gpu

_CHECK_COLUMNS = ["Check", "OK", "Detail"]
_NO_QUESTION = "Ask a question in the Chat tab to see what happened inside it."


def build_diagnostics_tab(container: Container, last_answer: gr.State, answered: object) -> None:
    settings = container.settings

    with gr.Tab("Research"):
        gr.Markdown("### Latest question")
        run = gr.Markdown(_NO_QUESTION)
        scores = gr.Dataframe(headers=SCORE_COLUMNS, interactive=False, wrap=True, label="Retrieved chunks")
        with gr.Accordion("Final context, as sent to the model", open=False):
            context = gr.Code(language=None, wrap_lines=True, interactive=False)
        with gr.Accordion("The model's reasoning", open=False):
            thinking = gr.Textbox(show_label=False, lines=6, interactive=False)
        # The prompt every member of an ensemble got (specs/013-llm-ensemble, FR-026). Built only
        # with the ensemble on, and shown only after an ensemble's answer: a single model's has no
        # members (FR-033).
        members = None
        members_shown = None
        if container.panels.enabled:
            with gr.Accordion("The members' prompt, as sent to each", open=False, visible=False) as members_shown:
                members = gr.Code(language=None, wrap_lines=True, interactive=False)

        gr.Markdown("### System")
        gpu = gr.Markdown()
        checks = gr.Dataframe(headers=_CHECK_COLUMNS, interactive=False, wrap=True, label="Health checks")
        refresh = gr.Button("Check again")

    def models_used() -> tuple[str, str]:
        reranker = settings.reranker.model if settings.retrieval.reranker.enabled else "disabled"
        index = container.indexes.active()
        return index.embedding_model if index else settings.embedding.model, reranker

    def on_answer(answer: Answer | None) -> tuple[str, list[list[object]], str, gr.Textbox]:
        if answer is None:
            return _NO_QUESTION, [], "", gr.Textbox("", show_label=False)
        embedding, reranker = models_used()
        label = reasoning_label(answer, container.models)
        return (
            run_markdown(answer, embedding, reranker, container.models),
            score_rows(answer),
            prompt_text(answer.messages),
            gr.Textbox(reasoning_text(answer, container.models), label=label or None, show_label=bool(label)),
        )

    def on_any_answer(answer: Answer | EnsembleAnswer | None) -> tuple[Any, ...]:
        """With the ensemble on: a single model's answer as before, without the members' prompt, or
        an ensemble's from the inside, with it."""
        if not isinstance(answer, EnsembleAnswer):
            return (*on_answer(answer), "", gr.Accordion(visible=False))
        embedding, reranker = models_used()
        final = answer.final
        label = reasoning_label(final, container.models) if final is not None else ""
        reasoning = reasoning_text(final, container.models) if final is not None else ""
        return (
            ensemble_run_markdown(answer, embedding, reranker, container.models),
            ensemble_score_rows(answer),
            prompt_text(ensemble_context(answer)),
            gr.Textbox(reasoning, label=label or None, show_label=bool(label)),
            prompt_text(members_prompt(answer)),
            gr.Accordion(visible=True),
        )

    def system(providers: bool) -> tuple[str, list[list[str]]]:
        loaded = container.runtime.loaded_models()
        results = container.health.run(providers=providers)
        rows = [[check.name, "yes" if check.ok else "no", check.detail] for check in results]
        return gpu_markdown(query_gpu(), loaded), rows

    @reports_errors
    def on_answer_checks() -> tuple[str, list[list[str]]]:
        """After each answer: no provider is contacted (FR-021)."""
        return system(providers=False)

    @reports_errors
    def on_check_again() -> tuple[str, list[list[str]]]:
        """Asked for: each cloud provider's key and models are checked too."""
        return system(providers=True)

    if members is None:
        shown = answered.then(  # type: ignore[attr-defined]
            on_answer, inputs=last_answer, outputs=[run, scores, context, thinking], api_visibility="private"
        )
    else:
        shown = answered.then(  # type: ignore[attr-defined]
            on_any_answer,
            inputs=last_answer,
            outputs=[run, scores, context, thinking, members, members_shown],
            api_visibility="private",
        )
    shown.then(on_answer_checks, outputs=[gpu, checks], api_visibility="private")
    refresh.click(on_check_again, outputs=[gpu, checks], api_name="system_status")

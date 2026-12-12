"""An ensemble's answer to a question (specs/013-llm-ensemble, contracts/services.md; research.md R4 to R7,
R10)."""

import json
import logging
import threading
import time
from random import Random

import pytest

from app.config.settings import EnsembleSettings
from app.errors import AllModelsFailedError, ModelChoiceError, ModelFailedError, ServiceUnavailableError
from app.evaluation.generation_metrics import language_matches
from app.generation.base import FINISHED_BY_LENGTH, Attempt, FailureReason, TextDelta
from app.generation.choices import ModelChoices
from app.generation.ensemble import EnsembleOutcome, MemberOutcome, create_panel_choices
from app.generation.ensemble_answers import (
    ALL_ABSTAINED,
    EnsembleAnswer,
    EnsembleAnswering,
    FinalStarted,
    MemberDelta,
    MemberDone,
    MembersAsked,
    all_abstained,
)
from app.generation.factory import CloudSetup
from app.generation.prompts import NO_EVIDENCE_MARKER
from app.generation.question_answering import NOTHING_RETRIEVED, QuestionAnsweringService
from app.retrieval.base import Passage, RetrievalFilters
from app.retrieval.pipeline import RetrievalResult
from app.utils.logging import INFERENCE_LOGGER, configure_logging
from tests.fakes import FakeCloud, FakeLLM, make_chunk, spending

QUESTION = "What is opportunity cost?"
FOUND = ("Opportunity cost is what you give up.", "Every choice has a cost.")
LOCAL = "gpt-oss:20b"
WORDS = " ".join(["word"] * 500)
LONG = (f"first {WORDS}", f"second {WORDS}", f"third {WORDS}")


class FakeRetrieval:
    def __init__(self, texts):
        self.passages = tuple(
            Passage(make_chunk(text, index=index, chapter=4, section="Costs"), rerank_score=0.9)
            for index, text in enumerate(texts)
        )
        self.calls = 0

    def search(self, query, filters, config=None):
        self.calls += 1
        return RetrievalResult(query, self.passages, self.passages, 0.1, 0.2)


def cloud(name, replies=("An answer [1].",), **options):
    return FakeLLM(list(replies), model=name, provider="fakecloud", cloud=True, **options)


def local(replies=("A local answer [1].",), **options):
    return FakeLLM(list(replies), model=LOCAL, **options)


def failure(reason, model, detail=""):
    return ModelFailedError(model, "fakecloud", reason, detail, label="FakeCloud")


def ensemble(settings, members, synthesizer, local_llm=None, found=FOUND, random=None):
    """The service, FakeCloud offering every cloud model given, the panel and the synthesizer given
    being the defaults. Returns it with its search."""
    local_llm = local_llm or local()
    clouds = [llm for llm in (*members, synthesizer) if llm is not local_llm]
    provider = FakeCloud(models={llm.model: llm for llm in clouds})
    setup = CloudSetup(providers=((provider, tuple(llm.model for llm in clouds)),), kinds={"fakecloud": "FakeCloud"})
    models = ModelChoices(local_llm, setup)
    defaults = EnsembleSettings(True, tuple(llm.model for llm in members), synthesizer.model)
    retrieval = FakeRetrieval(found)
    questions = QuestionAnsweringService(settings, retrieval, models)
    service = EnsembleAnswering(
        settings, questions, create_panel_choices(models, defaults), random or (lambda: Random(0))
    )
    return service, retrieval


def events_of(service, question=QUESTION, **options):
    return list(service.stream(question, RetrievalFilters(), **options))


def prompt_of(llm):
    """The user message of the first request a model got."""
    return llm.calls[0][0][-1].content


def seed_drawing(first):
    """A seed whose generator draws member `first` first, of two."""
    for seed in range(100):
        order = [0, 1]
        Random(seed).shuffle(order)
        if order[0] == first:
            return seed
    raise AssertionError("no seed found")


@pytest.fixture
def logs(tmp_path):
    """The application's log events, as a function that reads them."""
    directory = tmp_path / "logs"
    configure_logging("INFO", "INFO", directory, console=False)

    def read():
        return [json.loads(line) for line in (directory / "app.jsonl").read_text(encoding="utf-8").splitlines()]

    yield read
    for name in ("book_rag", INFERENCE_LOGGER):
        for handler in logging.getLogger(name).handlers:
            handler.close()
        logging.getLogger(name).handlers.clear()


# The events (data-model.md, "Events of EnsembleAnswering.stream()")


def test_the_events_come_in_order_and_end_with_the_synthesis(settings):
    a, b = cloud("fc-a", ["Alpha says it [1]."]), cloud("fc-b", ["Beta says it [2]."])
    synthesizer = cloud("fc-c", ["The final answer [1][2]."])
    service, _ = ensemble(settings, [a, b], synthesizer)

    events = events_of(service)

    kinds = [type(event).__name__ for event in events]
    started = kinds.index("FinalStarted")
    assert kinds[0] == "RetrievalResult" and events[1] == MembersAsked() and kinds[-1] == "EnsembleAnswer"
    assert set(kinds[2:started]) == {"MemberDelta", "MemberDone"} and kinds[2:started].count("MemberDone") == 2
    assert set(kinds[started + 1 : -1]) == {"TextDelta"}
    for index in (0, 1):
        deltas = [i for i, event in enumerate(events) if isinstance(event, MemberDelta) and event.index == index]
        [done] = [i for i, event in enumerate(events) if isinstance(event, MemberDone) and event.member.index == index]
        assert deltas and max(deltas) < done
    # How many answers it gets is the service's to say, not the tab's (Principle IV).
    assert events[started] == FinalStarted("fc-c", "fakecloud", True, 2)
    assert "".join(event.text for event in events if isinstance(event, TextDelta)).strip() == "The final answer [1][2]."
    answer = events[-1]
    assert answer.outcome is EnsembleOutcome.SYNTHESIZED
    assert answer.final.text == "The final answer [1][2]."
    assert [citation.number for citation in answer.final.citations] == [1, 2]
    assert [(member.model, member.outcome) for member in answer.members] == [
        ("fc-a", MemberOutcome.ANSWERED),
        ("fc-b", MemberOutcome.ANSWERED),
    ]
    assert [member.answer.text for member in answer.members] == ["Alpha says it [1].", "Beta says it [2]."]
    assert (answer.synthesizer, answer.synthesizer_provider) == ("fc-c", "fakecloud")
    assert answer.synthesis_messages == answer.final.messages


def test_a_panel_that_breaks_a_rule_is_refused_before_anything_is_searched(settings):
    a, b, synthesizer = cloud("fc-a"), cloud("fc-b"), cloud("fc-c")
    service, retrieval = ensemble(settings, [a, b], synthesizer)

    with pytest.raises(ModelChoiceError, match="A panel needs two or more models"):
        events_of(service, members=["fc-a"])

    assert retrieval.calls == 0
    assert a.calls == b.calls == synthesizer.calls == []


def test_the_members_are_asked_at_the_same_time(settings):
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [cloud("fc-a", delay=2), cloud("fc-b", delay=3)], synthesizer)

    started = time.perf_counter()
    service.answer(QUESTION, RetrievalFilters())

    assert synthesizer.started[0] - started < 3.5


# One list of passages (research.md R4, FR-010)


def test_the_members_and_the_synthesizer_get_the_same_numbered_passages_from_one_search(settings):
    a, b, synthesizer = cloud("fc-a"), cloud("fc-b"), cloud("fc-c")
    service, retrieval = ensemble(settings, [a, b], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    block = (
        "[1] Book: Title | Chapter: Chapter 4 | Section: Costs\nOpportunity cost is what you give up.\n\n"
        "[2] Book: Title | Chapter: Chapter 4 | Section: Costs\nEvery choice has a cost."
    )
    assert all(block in prompt_of(llm) for llm in (a, b, synthesizer))
    assert a.calls[0][0] == b.calls[0][0]
    assert retrieval.calls == 1
    assert [passage.chunk.text for passage in answer.passages] == list(FOUND)


def test_a_local_member_narrows_the_list_for_everyone(settings):
    small = local(context_size=3000)
    b, synthesizer = cloud("fc-b"), cloud("fc-c")
    service, _ = ensemble(settings, [small, b], synthesizer, local_llm=small, found=LONG)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert len(answer.passages) == 2
    assert all("[2] Book" in prompt_of(llm) and "[3] Book" not in prompt_of(llm) for llm in (small, b, synthesizer))


def test_the_synthesizer_sets_the_members_answers_aside_at_their_limit(settings):
    # Alone, a 6,000-token window holds the three passages; with two answers of 1,500 tokens set aside, one.
    a, b, synthesizer = cloud("fc-a"), cloud("fc-b"), cloud("fc-c", context_size=6000)
    service, _ = ensemble(settings, [a, b], synthesizer, found=LONG)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert len(answer.passages) == 1
    assert "[2] Book" not in prompt_of(a)
    assert answer.outcome is EnsembleOutcome.SYNTHESIZED


@pytest.mark.parametrize("found", [(), (WORDS,)], ids=["nothing found", "nothing fits"])
def test_when_no_passage_fits_no_model_is_asked_and_the_answer_names_the_synthesizer(settings, found):
    a, b, synthesizer = cloud("fc-a"), cloud("fc-b"), cloud("fc-c", context_size=4000)
    service, _ = ensemble(settings, [a, b], synthesizer, found=found)

    events = events_of(service)

    assert [type(event) for event in events] == [RetrievalResult, EnsembleAnswer]
    answer = events[-1]
    assert answer.outcome is EnsembleOutcome.NOTHING_RETRIEVED
    assert answer.final.text == NOTHING_RETRIEVED
    assert (answer.final.model, answer.final.provider) == ("fc-c", "fakecloud")
    assert answer.members == () and answer.order == ()


@pytest.mark.parametrize(
    ("question", "language"),
    [("Por que Rubião enlouquece no fim do romance?", None), (QUESTION, "pt")],
    ids=["asked in Portuguese", "Portuguese chosen"],
)
def test_when_nothing_is_retrieved_the_answer_is_in_the_language_the_members_would_have_answered_in(
    settings, question, language
):
    # .specify/bugs/english-only-strings: as the abstention of every member is (FR-012).
    a, b, synthesizer = cloud("fc-a"), cloud("fc-b"), cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer, found=())

    answer = events_of(service, question, language=language)[-1]

    assert answer.outcome is EnsembleOutcome.NOTHING_RETRIEVED
    assert answer.final.text == "As fontes selecionadas não têm nenhum trecho que possa responder a esta pergunta."
    assert all(llm.calls == [] for llm in (a, b, synthesizer))
    assert a.calls == b.calls == synthesizer.calls == []


# The outcomes (research.md R6; FR-012, FR-022 to FR-024)


def test_one_answer_is_enough_for_a_synthesis(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b, synthesizer = cloud("fc-b", ["Beta says it [1]."]), cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer)

    events = events_of(service)

    answer = events[-1]
    assert FinalStarted("fc-c", "fakecloud", True, 1) in events
    assert answer.outcome is EnsembleOutcome.SYNTHESIZED
    assert answer.order == (1,)
    assert answer.letter_of(1) == "A" and answer.letter_of(0) is None
    assert answer.members[0].outcome is MemberOutcome.FAILED
    assert answer.members[0].failure.reason is FailureReason.RATE_LIMITED
    assert "Answer A:\nBeta says it [1]." in prompt_of(synthesizer)
    assert "Answer B" not in prompt_of(synthesizer)


@pytest.mark.parametrize("second", ["abstains", "fails"])
def test_when_every_member_that_answered_abstained_the_synthesizer_isnt_asked(settings, second):
    a = cloud("fc-a", [f"{NO_EVIDENCE_MARKER} The passages don't say."])
    if second == "abstains":
        b = cloud("fc-b", [f"{NO_EVIDENCE_MARKER} Nothing about it."])
    else:
        b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer)

    events = events_of(service)

    answer = events[-1]
    assert answer.outcome is EnsembleOutcome.ALL_ABSTAINED
    assert answer.final.text == ALL_ABSTAINED
    assert answer.final.insufficient_evidence
    assert answer.order == ()
    assert synthesizer.calls == []
    assert not any(isinstance(event, FinalStarted | TextDelta) for event in events)


@pytest.mark.parametrize(
    ("question", "language", "expected"),
    [
        (
            "Quem apresentou a denúncia contra o testamento de Quincas Borba?",
            None,
            "Nenhum membro do painel encontrou a resposta nos trechos.",
        ),
        (QUESTION, "Italian", "Nessun membro del panel ha trovato la risposta nei passaggi."),
        ("?", None, ALL_ABSTAINED),
        (QUESTION, "Dutch", ALL_ABSTAINED),
    ],
    ids=["the question's language", "the language chosen", "no language told", "a language it isn't in"],
)
def test_the_abstention_of_every_member_is_in_the_language_they_were_asked_to_answer_in(
    settings, question, language, expected
):
    a = cloud("fc-a", [f"{NO_EVIDENCE_MARKER} Os trechos não dizem."])
    b = cloud("fc-b", [f"{NO_EVIDENCE_MARKER} Nada sobre isso."])
    service, _ = ensemble(settings, [a, b], cloud("fc-c"))

    answer = events_of(service, question, language=language)[-1]

    assert answer.outcome is EnsembleOutcome.ALL_ABSTAINED
    assert answer.final.text == expected


@pytest.mark.parametrize(
    ("language", "code"),
    [("English", "en"), ("Portuguese", "pt"), ("Spanish", "es"), ("French", "fr"), ("German", "de"), ("Italian", "it")],
)
def test_each_abstention_of_every_member_reads_as_its_language(language, code):
    assert language_matches(all_abstained(QUESTION, language), code)


@pytest.mark.parametrize("language", ["portuguese", " PORTUGUESE ", "pt", "pt-BR"])
def test_the_abstention_of_every_member_reads_as_a_language_given_in_any_case_or_by_code(language):
    # `ask --language portuguese` tells the members to write in it as given (FR-012).
    assert all_abstained(QUESTION, language) == "Nenhum membro do painel encontrou a resposta nos trechos."


def test_the_abstention_of_every_member_is_in_english_for_a_language_it_has_no_sentence_for():
    assert all_abstained(QUESTION, "Klingon") == "No member of the panel found the answer in the passages."


def test_when_every_member_fails_the_local_model_answers_alone_from_the_same_search(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    alone, synthesizer = local(context_size=3000), cloud("fc-c")
    service, retrieval = ensemble(settings, [a, b], synthesizer, local_llm=alone, found=LONG)

    events = events_of(service)

    answer = events[-1]
    assert answer.outcome is EnsembleOutcome.LOCAL_ALONE
    assert FinalStarted(LOCAL, "ollama", False) in events
    assert answer.final.model == LOCAL
    assert answer.final.text == "A local answer [1]."
    assert len(answer.passages) == 3 and len(answer.final.passages) == 2
    assert retrieval.calls == 1
    assert synthesizer.calls == []


def test_when_the_local_model_fails_too_every_failure_is_listed_in_order(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    alone = local(fail=ServiceUnavailableError("Ollama is not reachable"))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"), local_llm=alone)

    with pytest.raises(AllModelsFailedError) as raised:
        events_of(service)

    assert [attempt.model for attempt in raised.value.attempts] == ["fc-a", "fc-b", LOCAL]
    assert str(raised.value).endswith(f"{LOCAL} (local) failed: Ollama is not reachable")


def test_the_local_models_failure_after_the_panels_is_logged(settings, logs):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    alone = local(fail=ServiceUnavailableError("Ollama is not reachable"))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"), local_llm=alone)

    with pytest.raises(AllModelsFailedError):
        events_of(service)

    entries = logs()
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    [failed] = [entry for entry in entries if entry["message"] == "model failed"]
    # As a sequence logs its last model's failure (FR-024, FR-034).
    assert (failed["model"], failed["provider"], failed["operation"]) == (LOCAL, "ollama", "answer_question")
    assert failed["reason"] and failed["execution_id"] == members[0]["execution_id"]


def test_the_request_logs_no_tokens_for_a_synthesizer_that_wasnt_asked(settings, logs):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"), local_llm=local())

    service.answer(QUESTION, RetrievalFilters())

    entries = logs()
    [request] = [entry for entry in entries if entry["message"] == "question answered by ensemble"]
    [alone] = [entry for entry in entries if entry["message"] == "question answered"]
    assert (request["outcome"], request["synthesizer"]) == ("local alone", "fc-c")
    # The local model's tokens are in its own event, never under the synthesizer's name (FR-034).
    assert (request["prompt_tokens"], request["completion_tokens"]) == (None, None)
    assert (alone["model"], alone["prompt_tokens"]) == (LOCAL, 100)


def test_when_the_local_model_was_a_member_it_doesnt_answer_again(settings):
    alone = local(fail=ServiceUnavailableError("Ollama is not reachable"))
    b = cloud("fc-b", fail=failure(FailureReason.RATE_LIMITED, "fc-b"))
    service, _ = ensemble(settings, [alone, b], cloud("fc-c"), local_llm=alone)

    with pytest.raises(AllModelsFailedError) as raised:
        events_of(service)

    assert [attempt.model for attempt in raised.value.attempts] == [LOCAL, "fc-b"]
    assert len(alone.calls) == 1


# The synthesizer failing (FR-025)


@pytest.mark.parametrize("reason", [FailureReason.RATE_LIMITED, FailureReason.DECLINED])
def test_a_failed_synthesizer_leaves_the_members_answers_without_a_final_one(settings, reason):
    a, b = cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])
    synthesizer = cloud("fc-c", fail=failure(reason, "fc-c", "cyber"), text_before_failure="The final")
    service, _ = ensemble(settings, [a, b], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert answer.outcome is EnsembleOutcome.SYNTHESIZER_FAILED
    assert answer.final is None
    assert (answer.synthesizer_failure.model, answer.synthesizer_failure.reason) == ("fc-c", reason)
    assert [member.answer.text for member in answer.members] == ["Alpha [1].", "Beta [2]."]
    assert answer.synthesis_messages == tuple(synthesizer.calls[0][0])


def test_a_synthesis_that_came_back_without_text_keeps_and_logs_its_tokens(settings, logs):
    synthesizer = cloud("fc-c", [""], finish_reasons=[FINISHED_BY_LENGTH])
    service, _ = ensemble(settings, [cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    failure = answer.synthesizer_failure
    assert (answer.outcome, failure.reason) == (EnsembleOutcome.SYNTHESIZER_FAILED, FailureReason.NO_ANSWER)
    # It came back to its end, its limit spent on reasoning, and was billed (FR-034).
    assert (failure.prompt_tokens, failure.completion_tokens) == (100, 20)
    [request] = [entry for entry in logs() if entry["message"] == "question answered by ensemble"]
    assert (request["outcome"], request["reason"]) == ("synthesizer failed", "no answer")
    assert (request["prompt_tokens"], request["completion_tokens"]) == (100, 20)


def test_a_synthesis_that_broke_logs_no_tokens(settings, logs):
    synthesizer = cloud("fc-c", fail=failure(FailureReason.OUTAGE, "fc-c"), text_before_failure="The final")
    service, _ = ensemble(settings, [cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert (answer.synthesizer_failure.prompt_tokens, answer.synthesizer_failure.completion_tokens) == (None, None)
    [request] = [entry for entry in logs() if entry["message"] == "question answered by ensemble"]
    assert (request["prompt_tokens"], request["completion_tokens"]) == (None, None)


def test_a_synthesis_too_long_for_its_window_is_never_sent(settings):
    long_answer = " ".join(["claim"] * 4000) + " [1]."
    a, b, synthesizer = cloud("fc-a", [long_answer]), cloud("fc-b", [long_answer]), cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer)

    events = events_of(service)

    answer = events[-1]
    assert answer.outcome is EnsembleOutcome.SYNTHESIZER_FAILED
    assert answer.synthesizer_failure == Attempt(
        "fc-c", "fakecloud", FailureReason.TOO_LONG, "the answers don't fit its context"
    )
    # Never worded as the provider's rejection of a request it never saw (FR-025).
    assert answer.synthesizer_failure.describe("FakeCloud") == (
        "fc-c (FakeCloud) failed: the answers don't fit its context, so nothing was sent."
    )
    assert synthesizer.calls == []
    assert answer.synthesis_messages == ()
    assert not any(isinstance(event, FinalStarted) for event in events)
    # Nothing was sent, so no member stands for a letter (data-model.md, letter_of).
    assert answer.order == () and answer.letter_of(0) is None and answer.letter_of(1) is None


def test_the_members_have_no_letter_in_the_log_when_the_synthesis_was_never_sent(settings, logs):
    long_answer = " ".join(["claim"] * 4000) + " [1]."
    service, _ = ensemble(settings, [cloud("fc-a", [long_answer]), cloud("fc-b", [long_answer])], cloud("fc-c"))

    assert events_of(service)[-1].outcome is EnsembleOutcome.SYNTHESIZER_FAILED

    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]


# The prompt (contracts/prompts.md; FR-013, FR-017)


def test_the_synthesizer_gets_the_question_the_passages_and_the_answers_and_nothing_else(settings):
    a, b = cloud("fc-a", ["Alpha says it [1]."]), cloud("fc-b", ["Beta says it [2]."])
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer)

    service.answer(QUESTION, RetrievalFilters())

    sent = "\n".join(message.content for message in synthesizer.calls[0][0])
    assert f"Question: {QUESTION}" in sent
    assert "Alpha says it [1]." in sent and "Beta says it [2]." in sent
    for absent in ("fc-a", "fc-b", "fakecloud", "FakeCloud", "some reasoning", "You answer questions about books"):
        assert absent not in sent
    for word in ("score", "rank", "note", "seconds", "tokens"):
        assert word not in sent.casefold()


@pytest.mark.parametrize("first", [0, 1])
def test_the_order_is_drawn_and_recorded(settings, first):
    a, b = cloud("fc-a", ["Alpha says it [1]."]), cloud("fc-b", ["Beta says it [2]."])
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer, random=lambda: Random(seed_drawing(first)))

    answer = service.answer(QUESTION, RetrievalFilters())

    texts = ["Alpha says it [1].", "Beta says it [2]."]
    assert answer.order == (first, 1 - first)
    assert answer.letter_of(first) == "A" and answer.letter_of(1 - first) == "B"
    assert f"Answer A:\n{texts[first]}\n\nAnswer B:\n{texts[1 - first]}" in prompt_of(synthesizer)


def test_an_abstention_and_an_answer_cut_off_are_labelled_and_citations_go_as_written(settings):
    a = cloud("fc-a", [f"{NO_EVIDENCE_MARKER} The passages only say what it costs [1]."])
    b = cloud("fc-b", ["It is what you give up [1][7], and"], finish_reasons=[FINISHED_BY_LENGTH])
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer, random=lambda: Random(seed_drawing(0)))

    answer = service.answer(QUESTION, RetrievalFilters())

    sent = prompt_of(synthesizer)
    assert "Answer A, which found no answer in the passages:\nThe passages only say what it costs [1]." in sent
    assert "Answer B, which stopped at its token limit:\nIt is what you give up [1][7], and" in sent
    assert NO_EVIDENCE_MARKER not in sent.split("Answers written from these passages:")[1]
    assert answer.members[1].answer.invented_citations == (7,)


# The synthesis (FR-011, FR-014)


def test_the_synthesizer_gets_the_question_answering_limits(settings):
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [cloud("fc-a"), cloud("fc-b")], synthesizer)

    service.answer(QUESTION, RetrievalFilters())

    parameters = synthesizer.calls[0][1]
    assert parameters.max_tokens == settings.generation.question_answering.max_tokens
    assert parameters.temperature == settings.generation.question_answering.temperature


def test_a_synthesis_cut_off_with_text_is_the_final_answer_and_says_so(settings):
    synthesizer = cloud("fc-c", ["It is what you give up [1], and"], finish_reasons=[FINISHED_BY_LENGTH])
    service, _ = ensemble(settings, [cloud("fc-a"), cloud("fc-b")], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert answer.outcome is EnsembleOutcome.SYNTHESIZED
    assert answer.final.text == "It is what you give up [1], and"
    assert answer.final.generation.stats.finish_reason == FINISHED_BY_LENGTH


def test_a_synthesis_that_abstains_is_an_abstention_and_the_members_answers_stay(settings):
    synthesizer = cloud("fc-c", [f"{NO_EVIDENCE_MARKER} The source doesn't contain enough information."])
    service, _ = ensemble(settings, [cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert answer.outcome is EnsembleOutcome.SYNTHESIZED
    assert answer.final.insufficient_evidence
    assert [member.answer.text for member in answer.members] == ["Alpha [1].", "Beta [2]."]


def test_a_members_reply_is_checked_by_its_own_model(settings):
    a = cloud("fc-a", ["The passages say someone did it.", "NO"], check_abstentions=True)
    b, synthesizer = cloud("fc-b", ["Beta [1]."]), cloud("fc-c")
    service, _ = ensemble(settings, [a, b], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    assert answer.members[0].outcome is MemberOutcome.ABSTAINED
    assert len(a.calls) == 2 and "You read replies" in a.calls[1][0][0].content
    assert len(synthesizer.calls) == 1


def test_each_event_logs_its_reply_checks_tokens_with_its_replys(settings, logs):
    # .specify/bugs/reply-check-tokens: a member's and the synthesizer's checks are billed too.
    a = spending(cloud("fc-a", ["Alpha [1].", "YES"], check_abstentions=True), (100, 20), (30, 2))
    b = spending(cloud("fc-b", ["Beta [1]."]), (200, 40))
    synthesizer = spending(cloud("fc-c", ["Both [1].", "YES"], check_abstentions=True), (300, 60), (50, 5))
    service, _ = ensemble(settings, [a, b], synthesizer)

    answer = service.answer(QUESTION, RetrievalFilters())

    entries = logs()
    members = {
        entry["model"]: (entry["prompt_tokens"], entry["completion_tokens"])
        for entry in entries
        if entry["message"] == "ensemble member finished"
    }
    [request] = [entry for entry in entries if entry["message"] == "question answered by ensemble"]
    assert (len(a.calls), len(b.calls), len(synthesizer.calls)) == (2, 1, 2)
    assert members == {"fc-a": (130, 22), "fc-b": (200, 40)}
    assert (request["prompt_tokens"], request["completion_tokens"]) == (350, 65)
    assert answer.final.tokens == (350, 65) and answer.final.check.text == "YES"
    assert answer.members[0].answer.check.text == "YES" and answer.members[1].answer.check is None


def test_the_local_model_alone_logs_its_reply_checks_tokens(settings, logs):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    alone = spending(local(["The passages say someone did it.", "YES"], check_abstentions=True), (100, 20), (30, 2))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"), local_llm=alone)

    service.answer(QUESTION, RetrievalFilters())

    [event] = [entry for entry in logs() if entry["message"] == "question answered"]
    assert (event["model"], event["prompt_tokens"], event["completion_tokens"]) == (LOCAL, 130, 22)


def test_a_member_that_fails_after_its_text_ends_failed(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"), text_before_failure="Opportunity cost is")
    service, _ = ensemble(settings, [a, cloud("fc-b")], cloud("fc-c"))

    events = events_of(service)

    assert "".join(event.text for event in events if isinstance(event, MemberDelta) and event.index == 0)
    [done] = [event for event in events if isinstance(event, MemberDone) and event.member.index == 0]
    assert done.member.outcome is MemberOutcome.FAILED
    assert done.member.answer is None
    assert done.member.failure.reason is FailureReason.RATE_LIMITED
    # Its reply broke before its end, so no tokens were reported (FR-034).
    assert (done.member.failure.prompt_tokens, done.member.failure.completion_tokens) == (None, None)


def test_a_member_whose_reply_came_back_without_text_keeps_and_logs_its_tokens(settings, logs):
    # Its whole limit spent on reasoning: the reply came back to its end, and was billed (FR-034).
    a = cloud("fc-a", [""], finish_reasons=[FINISHED_BY_LENGTH])
    service, _ = ensemble(settings, [a, cloud("fc-b", ["Beta [1]."])], cloud("fc-c", ["The final answer [1]."]))

    answer = service.answer(QUESTION, RetrievalFilters())

    failed = answer.members[0]
    assert (failed.outcome, failed.failure.reason) == (MemberOutcome.FAILED, FailureReason.NO_ANSWER)
    assert (failed.failure.prompt_tokens, failed.failure.completion_tokens) == (100, 20)
    members = {entry["model"]: entry for entry in logs() if entry["message"] == "ensemble member finished"}
    event = members["fc-a"]
    assert (event["outcome"], event["reason"], event["letter"]) == ("failed", "no answer", None)
    assert (event["prompt_tokens"], event["completion_tokens"]) == (100, 20)


# Abandoned and simultaneous requests (research.md R3; FR-011, Edge Cases)


def test_an_abandoned_request_never_asks_the_synthesizer_and_still_logs_its_members(settings, logs):
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [cloud("fc-a"), cloud("fc-b")], synthesizer)

    stream = service.stream(QUESTION, RetrievalFilters())
    ended = 0
    for event in stream:
        ended += isinstance(event, MemberDone)
        if ended == 2:
            break
    stream.close()

    assert synthesizer.calls == []
    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]
    assert not [entry for entry in logs() if entry["message"] == "question answered by ensemble"]


def test_a_synthesis_abandoned_once_the_synthesizer_was_asked_is_logged(settings, logs):
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [cloud("fc-a"), cloud("fc-b")], synthesizer)

    stream = service.stream(QUESTION, RetrievalFilters())
    next(event for event in stream if isinstance(event, TextDelta) and synthesizer.calls)
    stream.close()

    entries = logs()
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    # Their answers were sent, under their letters (data-model.md, letter_of).
    assert sorted(entry["letter"] for entry in members) == ["A", "B"]
    [abandoned] = [entry for entry in entries if entry["message"] == "ensemble synthesis abandoned"]
    # It was sent, and billed: the request's end names it, with no outcome (FR-034).
    assert (abandoned["synthesizer"], abandoned["provider"], abandoned["operation"]) == (
        "fc-c",
        "fakecloud",
        "answer_question",
    )
    assert abandoned["execution_id"] == members[0]["execution_id"]
    assert not [entry for entry in entries if entry["message"] == "question answered by ensemble"]


def test_a_request_abandoned_before_the_synthesizer_was_asked_logs_no_synthesis(settings, logs):
    synthesizer = cloud("fc-c")
    service, _ = ensemble(settings, [cloud("fc-a"), cloud("fc-b")], synthesizer)

    stream = service.stream(QUESTION, RetrievalFilters())
    next(event for event in stream if isinstance(event, FinalStarted))
    stream.close()

    assert synthesizer.calls == []
    entries = logs()
    assert not [entry for entry in entries if entry["message"] == "ensemble synthesis abandoned"]
    # No answer was sent, so none has a letter, and each member's event is written still (FR-034).
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]


class BrokenTokenizer(FakeLLM):
    """A synthesizer whose tokenizer breaks on a text that holds `word`, as a bug would."""

    def __init__(self, word, *args, **options):
        super().__init__(*args, **options)
        self.word = word

    def count_tokens(self, text):
        if self.word in text:
            raise RuntimeError("the tokenizer broke")
        return super().count_tokens(text)


def test_an_unexpected_error_before_the_synthesis_still_logs_every_member(settings, logs):
    # The answers are counted for the synthesis prompt, after the panel ended (research.md R4).
    synthesizer = BrokenTokenizer("Alpha", ["The final answer [1]."], model="fc-c", provider="fakecloud", cloud=True)
    service, _ = ensemble(settings, [cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])], synthesizer)

    with pytest.raises(RuntimeError, match="the tokenizer broke"):
        events_of(service)

    assert synthesizer.calls == []
    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    # Their models answered and were billed, whatever ended the request (FR-034).
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]


def test_a_member_whose_own_task_breaks_is_logged_before_the_error_reaches_the_request(settings, logs):
    # Its request was sent, and may have been billed, when the bug broke its task (FR-034).
    broken = cloud("fc-a", fail=RuntimeError("the parser broke on Alpha"))
    synthesizer = cloud("fc-c", ["The final answer [1]."])
    service, _ = ensemble(settings, [broken, cloud("fc-b", ["Beta [2]."])], synthesizer)

    with pytest.raises(RuntimeError, match="the parser broke"):
        events_of(service)

    assert synthesizer.calls == []
    members = {entry["model"]: entry for entry in logs() if entry["message"] == "ensemble member finished"}
    event = members["fc-a"]
    # A bug is no model's failure: its reason says only that the error was unexpected, never its text.
    assert (event["outcome"], event["reason"], event["letter"]) == ("failed", "unexpected error", None)
    assert (event["prompt_tokens"], event["completion_tokens"], event["step"]) == (None, None, None)
    assert not any("the parser broke" in json.dumps(entry) for entry in logs())
    assert (members["fc-b"]["outcome"], members["fc-b"]["letter"]) == ("answered", None)


def test_a_member_that_breaks_after_the_request_was_abandoned_writes_its_own_event(settings, logs):
    broken = cloud("fc-a", fail=RuntimeError("the parser broke"), delay=0.3)
    service, _ = ensemble(settings, [broken, cloud("fc-b", ["Beta [2]."])], cloud("fc-c"))

    stream = service.stream(QUESTION, RetrievalFilters())
    for event in stream:
        if isinstance(event, MemberDone):
            break
    stream.close()  # its page closed once fc-b ended, while fc-a still runs

    def written():
        return {entry["model"]: entry for entry in logs() if entry["message"] == "ensemble member finished"}

    deadline = time.monotonic() + 5
    while "fc-a" not in written() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert (written()["fc-a"]["reason"], written()["fc-a"]["letter"]) == ("unexpected error", None)


@pytest.mark.parametrize(
    ("reply", "fail", "reason"),
    [
        ("An answer [1].", failure(FailureReason.RATE_LIMITED, "fc-c"), "rate limited"),
        (" ".join(["claim"] * 4000) + " [1].", None, "too long"),
    ],
)
def test_the_request_logs_why_the_synthesizer_failed(settings, logs, reply, fail, reason):
    a, b = cloud("fc-a", [reply]), cloud("fc-b", [reply])
    service, _ = ensemble(settings, [a, b], cloud("fc-c", fail=fail))

    service.answer(QUESTION, RetrievalFilters())

    [request] = [entry for entry in logs() if entry["message"] == "question answered by ensemble"]
    # As a failed member's event gives its reason (FR-034).
    assert (request["outcome"], request["reason"]) == ("synthesizer failed", reason)


def test_the_local_model_alone_logs_under_the_requests_execution_id(settings, logs):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"), local_llm=local())

    service.answer(QUESTION, RetrievalFilters())

    entries = logs()
    ids = {entry["execution_id"] for entry in entries if entry["message"] == "ensemble member finished"}
    [request] = [entry for entry in entries if entry["message"] == "question answered by ensemble"]
    [alone] = [entry for entry in entries if entry["message"] == "question answered"]
    # One request, one ID: the local model's answer joins the members' and the request's (FR-034).
    assert {request["execution_id"], alone["execution_id"]} == ids
    assert "reason" not in request


def test_a_member_still_running_when_the_request_is_abandoned_logs_its_own_end(settings, logs):
    slow = cloud("fc-b", delay=0.5)
    service, _ = ensemble(settings, [cloud("fc-a"), slow], cloud("fc-c"))

    stream = service.stream(QUESTION, RetrievalFilters())
    next(event for event in stream if isinstance(event, MemberDone))
    stream.close()

    deadline = time.perf_counter() + 5
    while time.perf_counter() < deadline:
        if len([entry for entry in logs() if entry["message"] == "ensemble member finished"]) == 2:
            break
        time.sleep(0.05)
    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    assert sorted(entry["model"] for entry in members) == ["fc-a", "fc-b"]


def test_two_requests_at_once_share_nothing(settings):
    def echo(name):
        def respond(messages, parameters):
            question = messages[-1].content.rsplit("Question: ", 1)[1].splitlines()[0]
            return f"{name} on {question} [1]."

        return respond

    def model(name, delay):
        return FakeLLM(respond=echo(name), model=name, provider="fakecloud", cloud=True, delay=delay)

    service, _ = ensemble(settings, [model("fc-a", 0.2), model("fc-b", 0.3)], model("fc-c", 0.1))
    answers = {}

    def ask(question):
        answers[question] = service.answer(question, RetrievalFilters())

    threads = [threading.Thread(target=ask, args=(question,)) for question in ("First?", "Second?")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    for question, answer in answers.items():
        assert answer.question == question
        assert [member.answer.text for member in answer.members] == [
            f"fc-a on {question} [1].",
            f"fc-b on {question} [1].",
        ]
        assert answer.final.text == f"fc-c on {question} [1]."
        assert sorted(answer.order) == [0, 1]


# The log events (contracts/services.md; FR-034)


def test_the_log_events_carry_the_numbers_and_never_a_text(settings, logs):
    a = cloud("fc-a", ["Alpha's private answer [1]."])
    b = cloud("fc-b", fail=failure(FailureReason.RATE_LIMITED, "fc-b"))
    synthesizer = cloud("fc-c", ["The private synthesis [1]."])
    service, _ = ensemble(settings, [a, b], synthesizer, found=("A private passage of the book.",))
    question = "A question whose text must stay out of the logs?"

    service.answer(question, RetrievalFilters())

    entries = logs()
    members = {entry["model"]: entry for entry in entries if entry["message"] == "ensemble member finished"}
    [request] = [entry for entry in entries if entry["message"] == "question answered by ensemble"]
    assert (members["fc-a"]["outcome"], members["fc-a"]["letter"], members["fc-a"]["prompt_tokens"]) == (
        "answered",
        "A",
        100,
    )
    assert (members["fc-b"]["outcome"], members["fc-b"]["letter"], members["fc-b"]["reason"]) == (
        "failed",
        None,
        "rate limited",
    )
    assert {entry["execution_id"] for entry in members.values()} == {request["execution_id"]}
    assert {entry["operation"] for entry in members.values()} == {"answer_question"}
    assert request["outcome"] == "synthesized"
    assert (request["synthesizer"], request["provider"], request["members"]) == ("fc-c", "fakecloud", ["fc-a", "fc-b"])
    assert (request["answered"], request["abstained"], request["failed"]) == (1, 0, 1)
    assert (request["context_passages"], request["prompt_tokens"], request["completion_tokens"]) == (1, 100, 20)
    logged = "\n".join(json.dumps(entry) for entry in entries)
    for text in (question, "private answer", "private synthesis", "A private passage"):
        assert text not in logged


# The files the Chat tab downloads (contracts/interface.md)


@pytest.mark.parametrize("first", [0, 1])
def test_the_final_answers_file_names_the_synthesizer_and_the_members_in_the_panels_order(settings, first):
    a, b = cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])
    seed = seed_drawing(first)
    service, _ = ensemble(settings, [a, b], cloud("fc-c", ["The final [1]."]), random=lambda: Random(seed))

    file = service.answer_file(service.answer(QUESTION, RetrievalFilters()))

    assert file.name == "answer_what-is-opportunity-cost.md"
    assert file.text.startswith("# What is opportunity cost?\n\nThe final [1].\n\n## Sources\n\n- [1] ")
    assert file.text.endswith(
        "\n\n---\n\nSynthesized by `fc-c`, a cloud model from FakeCloud, from answers by `fc-a` (FakeCloud) and "
        "`fc-b` (FakeCloud).\n"
    )


def test_the_final_answers_file_says_which_numbers_it_cites_no_passage_has(settings):
    a, b = cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])
    service, _ = ensemble(settings, [a, b], cloud("fc-c", ["The final [1][9]."]))

    file = service.answer_file(service.answer(QUESTION, RetrievalFilters()))

    assert "\n\n⚠️ The model cited sources that don't exist: 9.\n\n---\n\nSynthesized by `fc-c`" in file.text


def test_the_local_models_file_names_the_members_that_failed(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"))

    file = service.answer_file(service.answer(QUESTION, RetrievalFilters()))

    assert file.text.endswith(
        f"\n\n---\n\nWritten by `{LOCAL}`, a local model, after every member of the panel failed: `fc-a` "
        "(FakeCloud) and `fc-b` (FakeCloud).\n"
    )


def test_without_a_final_answer_a_model_wrote_there_is_no_final_file_and_the_members_have_theirs(settings):
    failed = cloud("fc-c", fail=failure(FailureReason.RATE_LIMITED, "fc-c"))
    abstaining = [cloud("fc-a", [f"{NO_EVIDENCE_MARKER} No."]), cloud("fc-b", [f"{NO_EVIDENCE_MARKER} Nor."])]

    for members, synthesizer in (([cloud("fc-a"), cloud("fc-b")], failed), (abstaining, cloud("fc-c"))):
        service, _ = ensemble(settings, members, synthesizer)
        answer = service.answer(QUESTION, RetrievalFilters())

        assert service.answer_file(answer) is None
        files = [service.member_file(member) for member in answer.members]
        assert [file.name for file in files] == [
            "answer_what-is-opportunity-cost_fc-a.md",
            "answer_what-is-opportunity-cost_fc-b.md",
        ]


def test_a_members_file_names_its_model_and_a_failed_member_has_none(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    service, _ = ensemble(settings, [a, cloud("fc-b", ["Beta [2]."])], cloud("fc-c"))

    answer = service.answer(QUESTION, RetrievalFilters())
    failed, answered = (service.member_file(member) for member in answer.members)

    assert failed is None
    assert answered.text.startswith("# What is opportunity cost?\n\nBeta [2].\n\n## Sources\n\n- [2] ")
    assert answered.text.endswith(
        "\n\n---\n\nWritten by `fc-b`, a cloud model from FakeCloud, as a member of the ensemble's panel.\n"
    )


# The final answer's parts, which its file and a vault's entry are made of (specs/016-obsidian-vault,
# research.md R13)


def test_the_final_answers_parts_carry_the_ensembles_note_and_make_its_file(settings):
    a, b = cloud("fc-a", ["Alpha [1]."]), cloud("fc-b", ["Beta [2]."])
    seed = seed_drawing(1)
    service, _ = ensemble(settings, [a, b], cloud("fc-c", ["The final [1][9]."]), random=lambda: Random(seed))
    answer = service.answer(QUESTION, RetrievalFilters())

    parts = service.answer_parts(answer)

    assert (parts.question, parts.text, parts.invented) == (
        "What is opportunity cost?",
        "The final [1][9].",
        "⚠️ The model cited sources that don't exist: 9.",
    )
    assert parts.sources == (f"[1] {answer.final.citations[0].reference}",)
    assert parts.note == (
        "Synthesized by `fc-c`, a cloud model from FakeCloud, from answers by `fc-a` (FakeCloud) and "
        "`fc-b` (FakeCloud)."
    )
    assert service.answer_file(answer).text.endswith(f"\n\n{parts.invented}\n\n---\n\n{parts.note}\n")


def test_the_local_models_parts_name_the_members_that_failed(settings):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    service, _ = ensemble(settings, [a, b], cloud("fc-c"))

    parts = service.answer_parts(service.answer(QUESTION, RetrievalFilters()))

    assert parts.note == (
        f"Written by `{LOCAL}`, a local model, after every member of the panel failed: `fc-a` (FakeCloud) and "
        "`fc-b` (FakeCloud)."
    )


def test_without_a_final_answer_there_are_no_parts(settings):
    failed = cloud("fc-c", fail=failure(FailureReason.RATE_LIMITED, "fc-c"))
    service, _ = ensemble(settings, [cloud("fc-a"), cloud("fc-b")], failed)

    assert service.answer_parts(service.answer(QUESTION, RetrievalFilters())) is None

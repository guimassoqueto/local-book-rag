"""An ensemble's summary of a chapter (specs/013-llm-ensemble, contracts/services.md, contracts/prompts.md,
contracts/records.md; research.md R8, R9)."""

import json
import logging
import threading
import time
from random import Random

import pytest

from app.config.settings import EnsembleSettings
from app.errors import AllModelsFailedError, ChapterNotFoundError, GenerationError, ModelChoiceError, ModelFailedError
from app.generation.base import FINISHED_BY_LENGTH, Attempt, FailureReason
from app.generation.choices import ModelChoices
from app.generation.ensemble import EnsembleOutcome, MemberOutcome, create_panel_choices
from app.generation.ensemble_summaries import EnsembleSummarizer
from app.generation.factory import CloudSetup
from app.generation.summarization import ChapterSummarizer
from app.storage.catalog import Book, BookCatalog, BookStatus
from app.storage.repositories import SummaryDocuments
from app.utils.logging import INFERENCE_LOGGER, configure_logging
from tests.fakes import FakeChunks, FakeCloud, FakeLLM, make_chunk

ALPHA = """## Chapter overview
Alpha says the chapter explains how costs work in practice.

## Main thesis
Alpha says every choice has a cost that is easy to overlook."""
BETA = """## Chapter overview
Beta says the chapter shows the hidden costs of a choice.

## Main thesis
Beta says the main point is about the things you give up."""
SYNTHESIS = """## Chapter overview
The chapter explains how costs work in practice.

## Main thesis
Every choice has a cost, and the main point is about the things you give up."""
LOCAL = "gpt-oss:20b"


def book():
    return Book(
        book_id="book_001",
        title="The Book",
        author=None,
        original_filename="b.md",
        original_path="x",
        checksum="c",
        format="markdown",
        language="en",
        chapter_count=1,
        chunk_count=1,
        embedding_model="m",
        index_version=1,
        status=BookStatus.INDEXED,
        status_detail=None,
        revision=1,
        created_at="now",
        indexed_at="now",
    )


def chapter(count, words=100):
    return [
        make_chunk(f"passage{index} " + " ".join(["word"] * words), index=index + 10, chapter=4, section="Costs")
        for index in range(count)
    ]


class PointLocator:
    """A statement mentioning a point cites the second chunk; one that says it is unsupported, none."""

    def __init__(self, chunks):
        self.chunks = chunks

    def closest_chunk(self, statement, book_id, chapter_number):
        if "unsupported" in statement:
            return None
        return self.chunks[1 if "point" in statement else 0]


def cloud(name, replies=(), **options):
    options.setdefault("context_size", 65536 - 4000)
    return FakeLLM(list(replies) or [ALPHA], model=name, provider="fakecloud", cloud=True, **options)


def failure(reason, model):
    return ModelFailedError(model, "fakecloud", reason, label="FakeCloud")


def ensemble(settings, tmp_path, members, synthesizer, local_llm=None, chunks=None, random=None):
    """The service, FakeCloud offering every cloud model given, the panel and the synthesizer given
    being the defaults. Returns it with the single model's summarizer."""
    local_llm = local_llm or FakeLLM([SYNTHESIS], model=LOCAL)
    chunks = chunks if chunks is not None else chapter(2)
    clouds = [llm for llm in (*members, synthesizer) if llm is not local_llm]
    provider = FakeCloud(models={llm.model: llm for llm in clouds})
    setup = CloudSetup(((provider, tuple(llm.model for llm in clouds)),), (), {"fakecloud": "FakeCloud"})
    models = ModelChoices(local_llm, setup)
    catalog = BookCatalog(tmp_path / "catalog.db")
    catalog.add(book())
    summaries = ChapterSummarizer(
        settings, models, catalog, FakeChunks(chunks), SummaryDocuments(tmp_path / "summaries"), PointLocator(chunks)
    )
    panels = create_panel_choices(
        models, EnsembleSettings(True, tuple(llm.model for llm in members), synthesizer.model)
    )
    return EnsembleSummarizer(settings, summaries, panels, random or (lambda: Random(0))), summaries


def prompt_of(llm, call=0):
    return llm.calls[call][0][-1].content


def checking(settings):
    config = settings.generation.summarization.model_copy(update={"verify_claims": True})
    return settings.model_copy(update={"generation": settings.generation.model_copy(update={"summarization": config})})


@pytest.fixture
def logs(tmp_path):
    directory = tmp_path / "logs"
    configure_logging("INFO", "INFO", directory, console=False)

    def read():
        return [json.loads(line) for line in (directory / "app.jsonl").read_text(encoding="utf-8").splitlines()]

    yield read
    for name in ("book_rag", INFERENCE_LOGGER):
        for handler in logging.getLogger(name).handlers:
            handler.close()
        logging.getLogger(name).handlers.clear()


# The members (research.md R8)


def test_the_members_write_at_the_same_time_and_their_progress_is_reported_from_the_calling_thread(settings, tmp_path):
    a, b = cloud("fc-a", [ALPHA], delay=0.3), cloud("fc-b", [BETA], delay=0.3)
    service, _ = ensemble(settings, tmp_path, [a, b], cloud("fc-c", [SYNTHESIS]))
    progress = []

    summary = service.summarize(
        "book_001", 4, "standard", on_progress=lambda message: progress.append((message, threading.current_thread()))
    )

    assert a.started[0] < b.ended[0] and b.started[0] < a.ended[0]
    messages = [message for message, _ in progress]
    assert "fc-a: Writing the final summary" in messages and "fc-b: Writing the final summary" in messages
    assert "fc-c: Writing the final summary from 2 summaries" in messages
    assert {thread for _, thread in progress} == {threading.current_thread()}
    assert summary.outcome is EnsembleOutcome.SYNTHESIZED
    assert [(member.model, member.outcome) for member in summary.members] == [
        ("fc-a", MemberOutcome.ANSWERED),
        ("fc-b", MemberOutcome.ANSWERED),
    ]


def test_a_panel_that_breaks_a_rule_is_refused_before_the_chapter_is_read(settings, tmp_path):
    a, b, synthesizer = cloud("fc-a"), cloud("fc-b"), cloud("fc-c")
    service, _ = ensemble(settings, tmp_path, [a, b], synthesizer)

    with pytest.raises(ModelChoiceError, match="A panel needs two or more models"):
        service.summarize("book_001", 4, "standard", members=["fc-a"])
    with pytest.raises(ChapterNotFoundError):
        service.summarize("book_001", 9, "standard")

    assert a.calls == b.calls == synthesizer.calls == []


# The synthesis prompt (contracts/prompts.md, FR-019)


def test_the_synthesizer_gets_the_summaries_as_written_under_the_drawn_letters_with_the_chapter(settings, tmp_path):
    a, b, synthesizer = cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA]), cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [a, b], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    sent = prompt_of(synthesizer)
    first, second = (ALPHA, BETA) if summary.order == (0, 1) else (BETA, ALPHA)
    assert f"Summary A:\n{first}\n\nSummary B:\n{second}" in sent
    assert "## References" not in sent and " [1]" not in sent and " [2]" not in sent
    assert "fc-a" not in sent and "fc-b" not in sent and "FakeCloud" not in sent
    assert "The chapter's text:\n\npassage0 " in sent
    assert summary.read_chapter
    assert summary.final.chunks_covered == summary.final.chunks_total == 2


def test_a_chapter_that_doesnt_fit_is_left_out_before_the_summaries(settings, tmp_path):
    # 40 passages of 100 words fill most of a 5,000-token window: the two summaries fit without them.
    a, b = cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])
    synthesizer = cloud("fc-c", [SYNTHESIS], context_size=6000)
    service, _ = ensemble(settings, tmp_path, [a, b], synthesizer, chunks=chapter(40))

    summary = service.summarize("book_001", 4, "standard")

    sent = prompt_of(synthesizer)
    assert "The chapter's text:" not in sent
    assert "Where the summaries contradict each other" in sent
    assert not summary.read_chapter
    assert summary.final.chunks_covered == max(member.summary.chunks_covered for member in summary.members)


def test_summaries_that_dont_fit_without_the_chapter_are_never_cut(settings, tmp_path):
    long = "## Chapter overview\n" + " ".join(["claim"] * 3000)
    a, b = cloud("fc-a", [long]), cloud("fc-b", [long])
    synthesizer = cloud("fc-c", [SYNTHESIS], context_size=6000)
    service, _ = ensemble(settings, tmp_path, [a, b], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    assert summary.outcome is EnsembleOutcome.SYNTHESIZER_FAILED
    assert summary.synthesizer_failure == Attempt(
        "fc-c", "fakecloud", FailureReason.TOO_LONG, "the summaries don't fit its context"
    )
    assert not summary.synthesizer_asked
    assert synthesizer.calls == []
    assert summary.final is None
    # Nothing was sent, so no member stands for a letter (data-model.md, letter_of).
    assert summary.order == () and summary.letter_of(0) is None


def test_the_members_have_no_letter_in_the_log_when_the_synthesis_was_never_sent(settings, tmp_path, logs):
    long = "## Chapter overview\n" + " ".join(["claim"] * 3000)
    synthesizer = cloud("fc-c", [SYNTHESIS], context_size=6000)
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [long]), cloud("fc-b", [long])], synthesizer)

    service.summarize("book_001", 4, "standard")

    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]


def test_an_abandoned_request_never_asks_the_synthesizer_and_still_logs_its_members(settings, tmp_path, logs):
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    # The Summarization tab reads the stream; Gradio stops reading once its page closes (FR-011).
    stream = service.stream("book_001", 4, "standard")
    next(stream)
    stream.close()

    deadline = time.perf_counter() + 5
    while time.perf_counter() < deadline:
        if len([entry for entry in logs() if entry["message"] == "ensemble member finished"]) == 2:
            break
        time.sleep(0.05)
    assert synthesizer.calls == []
    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]
    assert not [entry for entry in logs() if entry["message"] == "chapter summarized by ensemble"]


def test_the_stream_says_who_writes_the_final_summary_before_it_is_asked(settings, tmp_path, logs):
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    stream = service.stream("book_001", 4, "standard")
    for line in stream:
        if line == "fc-c: Writing the final summary from 2 summaries":
            break
    # The last line before the synthesis: a caller gone by then never resumes it.
    assert synthesizer.calls == []
    stream.close()

    assert synthesizer.calls == []
    # No summary was sent, so none has a letter, and each member's event is written still (FR-034).
    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]
    assert not [entry for entry in logs() if entry["message"] == "chapter summarized by ensemble"]


def test_the_members_get_their_letters_in_the_log_once_the_synthesizer_is_asked(settings, tmp_path, logs):
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    members = {entry["model"]: entry["letter"] for entry in logs() if entry["message"] == "ensemble member finished"}
    assert members == {"fc-a": summary.letter_of(0), "fc-b": summary.letter_of(1)}
    assert sorted(members.values()) == ["A", "B"]


def test_a_synthesis_interrupted_once_the_synthesizer_was_asked_is_logged_with_what_it_spent(settings, tmp_path, logs):
    # `summarize --ensemble` stopped with Ctrl-C during the synthesis's claim check, its first step
    # written and billed: the synthesis yields nothing meanwhile, so only the command can stop it.
    synthesizer = cloud("fc-c", [SYNTHESIS], fail=KeyboardInterrupt(), fail_after_calls=1)
    members = [cloud("fc-a", [ALPHA, "The claims hold."]), cloud("fc-b", [BETA, "The claims hold."])]
    service, _ = ensemble(checking(settings), tmp_path, members, synthesizer)

    with pytest.raises(KeyboardInterrupt):
        service.summarize("book_001", 4, "standard")

    entries = logs()
    ended = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    # Their summaries were sent, under their letters (data-model.md, letter_of).
    assert sorted(entry["letter"] for entry in ended) == ["A", "B"]
    [abandoned] = [entry for entry in entries if entry["message"] == "ensemble synthesis abandoned"]
    # The request's end names it, with the tokens and the step its run had reached (FR-034).
    assert (abandoned["synthesizer"], abandoned["provider"], abandoned["operation"]) == (
        "fc-c",
        "fakecloud",
        "summarize_chapter",
    )
    assert (abandoned["prompt_tokens"], abandoned["completion_tokens"], abandoned["step"]) == (100, 20, 2)
    assert abandoned["execution_id"] == ended[0]["execution_id"]
    assert not [entry for entry in entries if entry["message"] == "chapter summarized by ensemble"]


class BrokenTokenizer(FakeLLM):
    """A synthesizer whose tokenizer breaks on a text that holds `words`, as a bug would."""

    def __init__(self, words, *args, **options):
        super().__init__(*args, **options)
        self.words = words

    def count_tokens(self, text):
        if self.words in text:
            raise RuntimeError("the tokenizer broke")
        return super().count_tokens(text)


def test_an_unexpected_error_before_the_synthesis_still_logs_every_member(settings, tmp_path, logs):
    # The summaries are counted for the synthesis prompt, after the panel ended (research.md R8).
    synthesizer = BrokenTokenizer(
        "Alpha says", [SYNTHESIS], model="fc-c", provider="fakecloud", cloud=True, context_size=65536 - 4000
    )
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    with pytest.raises(RuntimeError, match="the tokenizer broke"):
        service.summarize("book_001", 4, "standard")

    assert synthesizer.calls == []
    members = [entry for entry in logs() if entry["message"] == "ensemble member finished"]
    # Their models wrote and were billed, whatever ended the request (FR-034).
    assert sorted((entry["model"], entry["letter"]) for entry in members) == [("fc-a", None), ("fc-b", None)]


def test_a_member_whose_own_task_breaks_is_logged_with_what_its_finished_steps_spent(settings, tmp_path, logs):
    # Its summary written and billed, its claim check breaks, as a bug would (FR-034).
    broken = cloud("fc-a", [ALPHA], fail=RuntimeError("the check broke on Alpha says"), fail_after_calls=1)
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(checking(settings), tmp_path, [broken, cloud("fc-b", [BETA])], synthesizer)

    with pytest.raises(RuntimeError, match="the check broke"):
        service.summarize("book_001", 4, "standard")

    assert synthesizer.calls == []
    members = {entry["model"]: entry for entry in logs() if entry["message"] == "ensemble member finished"}
    event = members["fc-a"]
    # A bug is no model's failure: its reason says only that the error was unexpected, never its text.
    assert (event["outcome"], event["reason"], event["letter"]) == ("failed", "unexpected error", None)
    assert (event["prompt_tokens"], event["completion_tokens"], event["step"]) == (100, 20, 2)
    assert not any("Alpha says" in json.dumps(entry) for entry in logs())
    assert members["fc-b"]["letter"] is None


def test_a_member_whose_step_stopped_at_its_limit_is_labelled(settings, tmp_path):
    a = cloud("fc-a", [ALPHA], finish_reasons=[FINISHED_BY_LENGTH])
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [a, cloud("fc-b", [BETA])], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    letter = summary.letter_of(0)
    assert f"Summary {letter}, which stopped at its token limit:\n{ALPHA}" in prompt_of(synthesizer)


def test_a_member_whose_claim_check_alone_stopped_at_its_limit_isnt_labelled(settings, tmp_path):
    a = cloud("fc-a", [ALPHA, "The claims hold."], finish_reasons=["stop", FINISHED_BY_LENGTH])
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(checking(settings), tmp_path, [a, cloud("fc-b", [BETA])], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    member = summary.members[0].summary
    assert (member.incomplete_steps, member.verification_cut_off) == (1, True)
    assert f"Summary {summary.letter_of(0)}:\n{ALPHA}" in prompt_of(synthesizer)
    assert "which stopped at its token limit" not in prompt_of(synthesizer)


# The synthesis (research.md R8; FR-019)


def test_the_synthesis_has_the_types_final_limit_and_one_at_it_counts_as_a_step_at_its_limit(settings, tmp_path):
    synthesizer = cloud("fc-c", [SYNTHESIS], finish_reasons=[FINISHED_BY_LENGTH])
    service, summaries = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    assert synthesizer.calls[0][1].max_tokens == summaries.final_limit("standard")
    assert summary.final.incomplete_steps == 1
    assert summary.outcome is EnsembleOutcome.SYNTHESIZED


def test_the_final_summary_is_a_synthesis_cited_by_lookup_with_the_synthesizers_counts(settings, tmp_path):
    synthesizer = cloud("fc-c", [SYNTHESIS + "\nAn unsupported claim, with nothing behind it at all."])
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    final = service.summarize("book_001", 4, "standard").final

    assert final.strategy == "synthesis"
    assert (final.model, final.provider, final.steps) == ("fc-c", "fakecloud", 1)
    assert (final.prompt_tokens, final.completion_tokens) == (100, 20)
    assert "the things you give up. [2]" in final.text and "## References" in final.text
    assert final.statements_without_source == 1


def test_with_the_claim_check_on_each_model_checks_its_own_summary(settings, tmp_path):
    checked = "All claims are supported."
    a, b = cloud("fc-a", [ALPHA, checked]), cloud("fc-b", [BETA, checked])
    synthesizer = cloud("fc-c", [SYNTHESIS, "The synthesizer's check."])
    service, _ = ensemble(checking(settings), tmp_path, [a, b], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    assert [len(llm.calls) for llm in (a, b, synthesizer)] == [2, 2, 2]
    assert [member.summary.verification for member in summary.members] == [checked, checked]
    assert summary.final.verification == "The synthesizer's check."


# Failures (FR-022 to FR-025)


def test_a_member_failing_midway_through_map_reduce_is_said_with_its_step_and_tokens(settings, tmp_path):
    failing = cloud(
        "fc-a",
        context_size=8192,
        fail=failure(FailureReason.RATE_LIMITED, "fc-a"),
        fail_after_calls=1,
        respond=lambda messages, parameters: ALPHA,
    )
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [failing, cloud("fc-b", [BETA])], synthesizer, chunks=chapter(30, 500))
    progress = []

    summary = service.summarize("book_001", 4, "standard", on_progress=progress.append)

    said = f"⚠️ fc-a (FakeCloud) failed: {FailureReason.RATE_LIMITED.describe('')}."
    assert said in progress
    assert progress.index(said) < next(i for i, line in enumerate(progress) if line.startswith("fc-c: "))
    [failed, answered] = summary.members
    assert failed.outcome is MemberOutcome.FAILED
    assert failed.failure == Attempt("fc-a", "fakecloud", FailureReason.RATE_LIMITED, "", 100, 20, step=2)
    assert answered.outcome is MemberOutcome.ANSWERED
    assert summary.order == (1,)
    assert "Summary B" not in prompt_of(synthesizer)


def test_a_member_whose_step_came_back_without_text_keeps_and_logs_that_steps_tokens(settings, tmp_path, logs):
    # Its whole limit spent on reasoning: the step came back to its end, and was billed (FR-034).
    a = cloud("fc-a", [""], finish_reasons=[FINISHED_BY_LENGTH])
    service, _ = ensemble(settings, tmp_path, [a, cloud("fc-b", [BETA])], cloud("fc-c", [SYNTHESIS]))

    summary = service.summarize("book_001", 4, "standard")

    failed = summary.members[0]
    assert (failed.failure.reason, failed.failure.step) == (FailureReason.NO_ANSWER, 1)
    assert (failed.failure.prompt_tokens, failed.failure.completion_tokens) == (100, 20)
    members = {entry["model"]: entry for entry in logs() if entry["message"] == "ensemble member finished"}
    event = members["fc-a"]
    assert (event["outcome"], event["reason"], event["step"]) == ("failed", "no answer", 1)
    assert (event["prompt_tokens"], event["completion_tokens"]) == (100, 20)


def test_when_every_member_fails_the_local_model_summarizes_alone(settings, tmp_path):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    synthesizer = cloud("fc-c", [SYNTHESIS])
    service, _ = ensemble(settings, tmp_path, [a, b], synthesizer)
    progress = []

    summary = service.summarize("book_001", 4, "standard", on_progress=progress.append)

    assert summary.outcome is EnsembleOutcome.LOCAL_ALONE
    assert (summary.final.model, summary.final.provider) == (LOCAL, "ollama")
    assert summary.final.strategy == "direct"
    assert not summary.read_chapter
    assert synthesizer.calls == []
    assert f"Every member failed: {LOCAL} summarizes it alone, locally." in progress


def test_the_request_logs_no_tokens_for_a_synthesizer_that_wasnt_asked(settings, tmp_path, logs):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    service, _ = ensemble(settings, tmp_path, [a, b], cloud("fc-c", [SYNTHESIS]))

    service.summarize("book_001", 4, "standard")

    entries = logs()
    [request] = [entry for entry in entries if entry["message"] == "chapter summarized by ensemble"]
    [alone] = [entry for entry in entries if entry["message"] == "chapter summarized"]
    assert (request["outcome"], request["synthesizer"]) == ("local alone", "fc-c")
    # Never the local model's under the synthesizer's name (FR-034).
    assert (request["prompt_tokens"], request["completion_tokens"]) == (None, None)
    assert "reason" not in request
    # Its own event is under the request's execution ID, as the members' are.
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    assert {entry["execution_id"] for entry in members} == {request["execution_id"], alone["execution_id"]}
    assert (alone["model"], alone["operation"]) == (LOCAL, "summarize_chapter")


def test_the_local_models_failure_after_the_panels_is_logged(settings, tmp_path, logs):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    failing_local = FakeLLM(model=LOCAL, fail=GenerationError("no text"))
    service, _ = ensemble(settings, tmp_path, [a, b], cloud("fc-c"), local_llm=failing_local)

    with pytest.raises(AllModelsFailedError):
        service.summarize("book_001", 4, "standard")

    entries = logs()
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    [failed] = [entry for entry in entries if entry["message"] == "model failed"]
    # As a sequence logs its last model's failure (FR-024, FR-034).
    assert (failed["model"], failed["provider"], failed["operation"]) == (LOCAL, "ollama", "summarize_chapter")
    assert failed["reason"] and failed["execution_id"] == members[0]["execution_id"]


def test_when_the_local_model_fails_too_or_was_a_member_every_failure_is_listed(settings, tmp_path):
    a = cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a"))
    b = cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))
    failing_local = FakeLLM(model=LOCAL, fail=GenerationError("no text"))
    service, _ = ensemble(settings, tmp_path, [a, b], cloud("fc-c"), local_llm=failing_local)

    with pytest.raises(AllModelsFailedError) as raised:
        service.summarize("book_001", 4, "standard")
    assert [attempt.model for attempt in raised.value.attempts] == ["fc-a", "fc-b", LOCAL]

    member = FakeLLM(model=LOCAL, fail=GenerationError("no text"))
    (tmp_path / "member").mkdir()
    service, _ = ensemble(
        settings,
        tmp_path / "member",
        [member, cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b"))],
        cloud("fc-c"),
        local_llm=member,
    )
    with pytest.raises(AllModelsFailedError) as raised:
        service.summarize("book_001", 4, "standard")
    assert [attempt.model for attempt in raised.value.attempts] == [LOCAL, "fc-b"]
    assert len(member.calls) == 1


def test_a_failed_synthesis_keeps_and_logs_the_tokens_it_spent(settings, tmp_path, logs):
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], cloud("fc-c", [""]))

    summary = service.summarize("book_001", 4, "standard")

    assert summary.outcome is EnsembleOutcome.SYNTHESIZER_FAILED
    failure = summary.synthesizer_failure
    assert (failure.prompt_tokens, failure.completion_tokens) == (100, 20)
    entries = logs()
    [event] = [entry for entry in entries if entry["message"] == "chapter summarized by ensemble"]
    assert (event["outcome"], event["prompt_tokens"], event["completion_tokens"]) == ("synthesizer failed", 100, 20)
    # Why and where it failed, as a failed member's event says, under the members' execution ID (FR-034).
    assert (event["reason"], event["step"]) == ("no answer", failure.step)
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    assert {entry["execution_id"] for entry in members} == {event["execution_id"]}


def test_when_the_synthesizer_fails_there_is_nothing_to_save_or_download(settings, tmp_path):
    synthesizer = cloud("fc-c", fail=failure(FailureReason.RATE_LIMITED, "fc-c"))
    service, _ = ensemble(settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], synthesizer)

    summary = service.summarize("book_001", 4, "standard")

    assert summary.outcome is EnsembleOutcome.SYNTHESIZER_FAILED
    assert summary.synthesizer_failure.reason is FailureReason.RATE_LIMITED
    assert [
        member.summary.text.startswith(text.splitlines()[0])
        for member, text in zip(summary.members, (ALPHA, BETA), strict=True)
    ] == [True, True]
    with pytest.raises(GenerationError):
        service.save(summary)
    with pytest.raises(GenerationError):
        service.summary_file(summary)
    assert not (tmp_path / "summaries").exists() or not list((tmp_path / "summaries").rglob("*.json"))


# The record and the file (contracts/records.md; FR-021, FR-028)


def test_a_saved_synthesis_records_todays_keys_and_the_ensemble(settings, tmp_path):
    a = cloud("fc-a", [ALPHA])
    b = cloud("fc-b", fail=failure(FailureReason.RATE_LIMITED, "fc-b"))
    service, _ = ensemble(settings, tmp_path, [a, b], cloud("fc-c", [SYNTHESIS]))
    summary = service.summarize("book_001", 4, "standard")

    path = service.save(summary)

    assert path.endswith("summaries/book_001/chapter_04_standard.md")
    record = json.loads((tmp_path / "summaries/book_001/chapter_04_standard.json").read_text(encoding="utf-8"))
    assert (record["model"], record["provider"], record["strategy"]) == ("fc-c", "fakecloud", "synthesis")
    assert record["tokens"] == {"read": 100, "generated": 20}
    assert record["ensemble"] == {
        "outcome": "synthesized",
        "synthesizer": {"model": "fc-c", "provider": "fakecloud", "read_chapter": True},
        "members": [
            {
                "letter": "A",
                "model": "fc-a",
                "provider": "fakecloud",
                "outcome": "answered",
                "steps": 1,
                "tokens": {"read": 100, "generated": 20},
            },
            {
                "letter": None,
                "model": "fc-b",
                "provider": "fakecloud",
                "outcome": "failed",
                "reason": "rate limited",
                "detail": "",
                "step": 1,
                "tokens": {"read": 0, "generated": 0},
            },
        ],
    }


def test_a_saved_summary_written_alone_records_the_synthesizer_that_wasnt_asked(settings, tmp_path):
    local_member_failures = [
        cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a")),
        cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b")),
    ]
    service, _ = ensemble(settings, tmp_path, local_member_failures, cloud("fc-c"))
    summary = service.summarize("book_001", 4, "standard")

    service.save(summary)

    record = json.loads((tmp_path / "summaries/book_001/chapter_04_standard.json").read_text(encoding="utf-8"))
    assert (record["model"], record["provider"]) == (LOCAL, "ollama")
    assert "tokens" not in record
    assert record["ensemble"]["outcome"] == "local alone"
    assert record["ensemble"]["synthesizer"] == {"model": "fc-c", "provider": "fakecloud", "read_chapter": False}
    assert [member["outcome"] for member in record["ensemble"]["members"]] == ["failed", "failed"]


def test_a_single_models_record_is_as_before(settings, tmp_path):
    _, summaries = ensemble(settings, tmp_path, [cloud("fc-a"), cloud("fc-b")], cloud("fc-c"))
    summary = summaries.summarize("book_001", 4, "standard")

    summaries.save(summary)

    record = json.loads((tmp_path / "summaries/book_001/chapter_04_standard.json").read_text(encoding="utf-8"))
    assert "ensemble" not in record


def test_the_download_names_the_synthesizer_and_the_summaries_it_drew_on(settings, tmp_path):
    a = cloud("fc-a", [ALPHA])
    b = cloud("fc-b", fail=failure(FailureReason.RATE_LIMITED, "fc-b"))
    local_member = FakeLLM([BETA], model=LOCAL)
    service, _ = ensemble(settings, tmp_path, [a, local_member, b], cloud("fc-c", [SYNTHESIS]), local_llm=local_member)

    file = service.summary_file(service.summarize("book_001", 4, "standard"))

    assert file.text.endswith(
        "\n\n---\n\nSynthesized by `fc-c`, a cloud model from FakeCloud, from summaries by `fc-a` (FakeCloud) and "
        f"`{LOCAL}` (local).\n"
    )
    assert file.name == "the-book_chapter_04_standard.md"


def test_each_members_summary_downloads_under_its_models_name_even_without_a_synthesis(settings, tmp_path):
    a = cloud("fc-a", [ALPHA])
    b = cloud("fc-b", fail=failure(FailureReason.RATE_LIMITED, "fc-b"))
    synthesizer = cloud("fc-c", fail=failure(FailureReason.RATE_LIMITED, "fc-c"))
    service, _ = ensemble(settings, tmp_path, [a, cloud("fc-d", [BETA]), b], synthesizer)

    summary = service.summarize("book_001", 4, "standard", "Portuguese")
    files = [service.member_file(member) for member in summary.members]

    assert summary.outcome is EnsembleOutcome.SYNTHESIZER_FAILED
    assert [file.name if file else None for file in files] == [
        "the-book_chapter_04_standard_portuguese_fc-a.md",
        "the-book_chapter_04_standard_portuguese_fc-d.md",
        None,
    ]
    assert files[0].text.startswith("# The Book, chapter 4")
    assert ALPHA.splitlines()[0] in files[0].text
    assert files[0].text.endswith(
        "\n\n---\n\nWritten by `fc-a`, a cloud model from FakeCloud, as a member of the ensemble's panel.\n"
    )
    assert not (tmp_path / "summaries").exists() or not list((tmp_path / "summaries").rglob("*.json"))


def test_the_download_of_a_summary_written_alone_names_the_members_that_failed(settings, tmp_path):
    members = [
        cloud("fc-a", fail=failure(FailureReason.RATE_LIMITED, "fc-a")),
        cloud("fc-b", fail=failure(FailureReason.OUTAGE, "fc-b")),
    ]
    service, _ = ensemble(settings, tmp_path, members, cloud("fc-c"))

    file = service.summary_file(service.summarize("book_001", 4, "standard"))

    assert file.text.endswith(
        f"\n\n---\n\nWritten by `{LOCAL}`, a local model, after every member of the panel failed: `fc-a` (FakeCloud) "
        "and `fc-b` (FakeCloud).\n"
    )


def test_the_summary_is_logged_with_its_numbers_and_never_its_text(settings, tmp_path, logs):
    service, _ = ensemble(
        settings, tmp_path, [cloud("fc-a", [ALPHA]), cloud("fc-b", [BETA])], cloud("fc-c", [SYNTHESIS])
    )

    service.summarize("book_001", 4, "standard")

    entries = logs()
    members = [entry for entry in entries if entry["message"] == "ensemble member finished"]
    assert sorted((entry["model"], entry["operation"], entry["letter"] is not None) for entry in members) == [
        ("fc-a", "summarize_chapter", True),
        ("fc-b", "summarize_chapter", True),
    ]
    [event] = [entry for entry in entries if entry["message"] == "chapter summarized by ensemble"]
    assert (event["book_id"], event["chapter"], event["outcome"]) == ("book_001", 4, "synthesized")
    assert (event["synthesizer"], event["provider"], event["members"]) == ("fc-c", "fakecloud", ["fc-a", "fc-b"])
    assert (event["answered"], event["failed"], event["read_chapter"]) == (2, 0, True)
    assert (event["prompt_tokens"], event["completion_tokens"]) == (100, 20)
    logged = json.dumps(entries)
    assert "Alpha says" not in logged and "passage0" not in logged

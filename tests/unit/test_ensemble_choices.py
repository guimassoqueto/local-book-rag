"""The ensemble's choices: its settings checked at startup, a panel's rules per request, the notice,
and the runner that asks the members at the same time (specs/013-llm-ensemble, research.md R1 to R3).
"""

import threading
import time

import pytest

from app.config.settings import CloudProfile, EnsembleSettings, TokenizerConfig
from app.errors import ConfigurationError, GenerationError, ModelChoiceError
from app.generation.choices import ModelChoices
from app.generation.ensemble import (
    Emitted,
    EnsembleChoice,
    Finished,
    PanelChoices,
    SingleChoice,
    create_panel_choices,
    in_parallel,
)
from app.generation.factory import create_cloud_providers
from tests.fakes import FakeCloud, FakeLLM

PROFILE = CloudProfile(
    tokenizer=TokenizerConfig(kind="tiktoken", name="o200k_base"),
    context_size=65536,
    reasoning="low",
    reasoning_tokens=4000,
    request_timeout_seconds=120,
)
OFFERED = "Offered: gpt-oss:20b (local), fc-a (FakeCloud), fc-b (FakeCloud), oc-a (OtherCloud)."
ON = EnsembleSettings(True, ("fc-a", "oc-a"), "fc-b")


class OtherCloud(FakeCloud):
    """A second provider kind, so that the notice names two providers."""

    name = "othercloud"
    label = "OtherCloud"


def make_models(settings):
    """The local model, FakeCloud offering fc-a and fc-b, and OtherCloud offering oc-a."""
    profiled = settings.model_copy(update={"cloud_profiles": {"fakecloud": PROFILE, "othercloud": PROFILE}})
    environ = {
        "FAKECLOUD_API_KEY": "fake-key",
        "FAKECLOUD_MODELS": "fc-a,fc-b",
        "OTHERCLOUD_API_KEY": "other-key",
        "OTHERCLOUD_MODELS": "oc-a",
    }
    setup = create_cloud_providers(profiled, environ, {"fakecloud": FakeCloud, "othercloud": OtherCloud})
    return ModelChoices(FakeLLM(["A local answer [1]."], model="gpt-oss:20b"), setup)


def requests(models):
    """What reached the cloud providers: their checks, and their models' calls."""
    return sum(provider.requests for provider, _ in models.cloud_setup.providers)


# At startup (FR-003, contracts/configuration.md)


@pytest.mark.parametrize(
    ("members", "synthesizer", "message"),
    [
        ((), "fc-b", f"ENSEMBLE_ENABLED is true, but ENSEMBLE_MEMBERS names no model. {OFFERED}"),
        (("fc-a",), "fc-b", f"ENSEMBLE_MEMBERS names one model, and a panel needs two or more. {OFFERED}"),
        (("fc-a", "fc-a"), "fc-b", f"ENSEMBLE_MEMBERS names fc-a twice. {OFFERED}"),
        (("fc-a", "fc-x"), "fc-b", f"ENSEMBLE_MEMBERS names fc-x, which isn't offered. {OFFERED}"),
        (("fc-a", "oc-a"), None, f"ENSEMBLE_ENABLED is true, but ENSEMBLE_SYNTHESIZER names no model. {OFFERED}"),
        (
            ("fc-a", "oc-a"),
            "fc-b,fc-x",
            f"ENSEMBLE_SYNTHESIZER names more than one model, fc-b and fc-x; it takes one. {OFFERED}",
        ),
        (("fc-a", "oc-a"), "fc-x", f"ENSEMBLE_SYNTHESIZER names fc-x, which isn't offered. {OFFERED}"),
        (
            ("fc-a", "oc-a"),
            "oc-a",
            "ENSEMBLE_SYNTHESIZER names oc-a, which ENSEMBLE_MEMBERS names too: "
            f"the synthesizer has to be outside the panel. {OFFERED}",
        ),
    ],
)
def test_a_fault_in_the_defaults_stops_the_app_naming_the_setting(settings, members, synthesizer, message):
    models = make_models(settings)

    with pytest.raises(ConfigurationError) as raised:
        create_panel_choices(models, EnsembleSettings(True, members, synthesizer))

    assert str(raised.value) == message
    assert requests(models) == 0


def test_the_synthesizers_offered_are_the_models_outside_the_panel(settings):
    panels = create_panel_choices(make_models(settings), ON)

    assert [option.name for option in panels.synthesizers(("fc-a", "oc-a"))] == ["gpt-oss:20b", "fc-b"]
    assert [option.name for option in panels.synthesizers(())] == ["gpt-oss:20b", "fc-a", "fc-b", "oc-a"]
    assert create_panel_choices(make_models(settings), EnsembleSettings()).synthesizers(()) == []


def test_valid_defaults_are_kept_and_nothing_is_contacted(settings):
    models = make_models(settings)

    panels = create_panel_choices(models, ON)

    assert panels.enabled
    assert panels.defaults() == (("fc-a", "oc-a"), "fc-b")
    assert requests(models) == 0


def test_with_the_flag_off_nothing_is_checked(settings):
    panels = create_panel_choices(make_models(settings), EnsembleSettings(False, ("nonsense",), None))

    assert not panels.enabled
    assert panels.defaults() is None


def test_the_tabs_open_on_the_ensemble_only_when_it_is_on_and_the_owner_asked(settings):
    """specs/015-ensemble-default FR-012: the service decides what the tabs open on."""
    models = make_models(settings)
    opening = EnsembleSettings(True, ("fc-a", "oc-a"), "fc-b", default=True)

    assert create_panel_choices(models, opening).opens_tabs
    assert not create_panel_choices(models, ON).opens_tabs
    assert not PanelChoices.off().opens_tabs
    assert requests(models) == 0


# Per request (FR-007, FR-008, contracts/services.md)


@pytest.mark.parametrize(
    ("members", "synthesizer", "message"),
    [
        ([], None, f"A panel needs two or more models. {OFFERED}"),
        (["fc-a"], None, f"A panel needs two or more models. {OFFERED}"),
        (["fc-a", "fc-a"], None, f"fc-a is in the panel twice. {OFFERED}"),
        (["fc-a", "fc-x"], None, f"fc-x isn't offered. {OFFERED}"),
        (["fc-x", "fc-a", "fc-a"], None, f"fc-a is in the panel twice. {OFFERED}"),
        (None, "", f"Name the model that writes the final answer. {OFFERED}"),
        (None, "fc-x", f"fc-x isn't offered. {OFFERED}"),
        (
            None,
            "oc-a",
            f"oc-a is in the panel, so it can't write the final answer: pick a model outside the panel. {OFFERED}",
        ),
    ],
)
def test_a_panel_that_breaks_a_rule_is_refused(settings, members, synthesizer, message):
    models = make_models(settings)
    panels = create_panel_choices(models, ON)

    for refused in (panels.describe, panels.resolve):
        with pytest.raises(ModelChoiceError) as raised:
            refused(members, synthesizer)

        assert str(raised.value) == message
    assert requests(models) == 0


DISABLED = (
    "The ensemble isn't enabled: set ENSEMBLE_ENABLED, ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER in .env, "
    "then run make up, which empties the library."
)


@pytest.mark.parametrize("panels", ["off", "built"])
def test_with_the_flag_off_a_panel_is_refused_before_anything_else(settings, panels):
    """As a container built by hand gets them, or as the container builds them with the flag off."""
    choices = PanelChoices.off() if panels == "off" else create_panel_choices(make_models(settings), EnsembleSettings())

    for refused in (choices.describe, choices.resolve):
        with pytest.raises(ModelChoiceError) as raised:
            refused(["fc-a", "oc-a"], "fc-b")

        assert str(raised.value) == DISABLED
    with pytest.raises(ModelChoiceError) as raised:
        choices.choose(True, None, [], None, None)
    assert str(raised.value) == DISABLED
    assert choices.choose(False, "fc-a", [], None, None) == SingleChoice("fc-a", ())
    assert not choices.enabled
    assert choices.defaults() is None
    assert choices.offered() == []


def test_none_takes_the_default_and_each_given_one_replaces_its_own(settings):
    panels = create_panel_choices(make_models(settings), ON)

    defaults = panels.describe(None, None)
    other_panel = panels.describe(["gpt-oss:20b", "fc-a"], None)
    other_synthesizer = panels.describe(None, "gpt-oss:20b")

    assert [option.name for option in defaults.members] == ["fc-a", "oc-a"]
    assert defaults.synthesizer.name == "fc-b"
    assert defaults.local.name == "gpt-oss:20b"
    assert [option.name for option in other_panel.members] == ["gpt-oss:20b", "fc-a"]
    assert other_panel.synthesizer.name == "fc-b"
    assert [option.name for option in other_synthesizer.members] == ["fc-a", "oc-a"]
    assert other_synthesizer.synthesizer.name == "gpt-oss:20b"


def test_resolve_builds_the_providers_of_the_panel_and_contacts_nothing(settings):
    models = make_models(settings)
    panels = create_panel_choices(models, ON)

    panel = panels.resolve(None, None)

    assert [llm.model for llm in panel.members] == ["fc-a", "oc-a"]
    assert [llm.provider for llm in panel.members] == ["fakecloud", "othercloud"]
    assert panel.synthesizer.model == "fc-b"
    assert panel.local is models.local
    assert requests(models) == 0


def test_provider_of_gives_the_local_models_provider_or_a_cloud_models(settings):
    models = make_models(settings)

    assert models.provider_of("gpt-oss:20b") is models.local
    assert models.provider_of("oc-a").provider == "othercloud"
    assert [llm.model for llm in models.sequence("fc-a", ["oc-a"])] == ["fc-a", "oc-a", "gpt-oss:20b"]


# What a request asks for (FR-008, FR-038)


def test_choose_says_whether_a_request_goes_to_one_model_or_to_the_ensemble(settings):
    panels = create_panel_choices(make_models(settings), ON)

    assert panels.choose(False, "fc-a", ["oc-a"], None, None) == SingleChoice("fc-a", ("oc-a",))
    assert panels.choose(False, None, [], None, None) == SingleChoice(None, ())
    assert panels.choose(True, None, [], None, None) == EnsembleChoice(None, None)
    assert panels.choose(True, None, [], ["gpt-oss:20b", "fc-a"], "oc-a") == EnsembleChoice(
        ("gpt-oss:20b", "fc-a"), "oc-a"
    )


WITHOUT_ENSEMBLE = "A panel and a synthesizer belong to the ensemble: ask for it to name them."
WITH_A_MODEL = "The ensemble's models are its panel and its synthesizer: it takes no model or fallbacks of its own."


@pytest.mark.parametrize(
    ("ensemble", "model", "fallbacks", "members", "synthesizer", "message"),
    [
        (False, None, [], ["fc-a", "oc-a"], None, WITHOUT_ENSEMBLE),
        (False, None, [], [], None, WITHOUT_ENSEMBLE),
        (False, "fc-a", [], None, "fc-b", WITHOUT_ENSEMBLE),
        (True, "fc-a", [], None, None, WITH_A_MODEL),
        (True, None, ["oc-a"], None, None, WITH_A_MODEL),
        (True, None, [], ["fc-a"], None, f"A panel needs two or more models. {OFFERED}"),
    ],
)
def test_choose_refuses_what_cant_go_together(settings, ensemble, model, fallbacks, members, synthesizer, message):
    panels = create_panel_choices(make_models(settings), ON)

    with pytest.raises(ModelChoiceError) as raised:
        panels.choose(ensemble, model, fallbacks, members, synthesizer)

    assert str(raised.value) == message


# The notice (FR-009, contracts/interface.md)


def test_the_notice_of_a_question_names_every_model_and_what_each_receives(settings):
    panels = create_panel_choices(make_models(settings), ON)

    assert panels.notice(panels.describe(None, None), "question") == (
        "The question and the passages found go to FakeCloud: fc-a and OtherCloud: oc-a, which answer it each "
        "on their own. Their answers, with the question and the passages, then go to FakeCloud: fc-b, which writes "
        "the final answer. If a member fails, the final answer is written from the others'. If every member fails, "
        "gpt-oss:20b answers alone, locally. If fc-b fails, you get the members' answers, without a final one."
    )


def test_the_notice_of_a_chapter_says_that_the_chapter_may_go_to_the_synthesizer(settings):
    panels = create_panel_choices(make_models(settings), ON)

    assert panels.notice(panels.describe(None, None), "chapter") == (
        "The chapter's text goes to FakeCloud: fc-a and OtherCloud: oc-a, which summarize it each on their own. "
        "Their summaries, with the chapter's text when it fits, then go to FakeCloud: fc-b, which writes the final "
        "summary. If a member fails, the final summary is written from the others'. If every member fails, "
        "gpt-oss:20b summarizes it alone, locally. If fc-b fails, you get the members' summaries, without a final one."
    )


def test_the_notice_says_where_the_local_model_runs_and_what_ends_the_request(settings):
    panels = create_panel_choices(make_models(settings), ON)

    with_local_member = panels.notice(panels.describe(["fc-a", "fc-b", "gpt-oss:20b"], "oc-a"), "question")
    with_local_synthesizer = panels.notice(panels.describe(None, "gpt-oss:20b"), "question")

    assert with_local_member.startswith(
        "The question and the passages found go to FakeCloud: fc-a and fc-b, and to gpt-oss:20b, locally,"
    )
    assert "If every member fails, the request ends with an error." in with_local_member
    assert "then go to gpt-oss:20b, locally, which writes the final answer." in with_local_synthesizer
    assert "If every member fails, gpt-oss:20b answers alone, locally." in with_local_synthesizer


def test_the_notice_names_the_local_member_last_whatever_its_place(settings):
    panels = create_panel_choices(make_models(settings), ON)

    text = panels.notice(panels.describe(["gpt-oss:20b", "fc-a", "oc-a"], "fc-b"), "chapter")

    assert text.startswith(
        "The chapter's text goes to FakeCloud: fc-a and OtherCloud: oc-a, and to gpt-oss:20b, locally, "
        "which summarize it each on their own."
    )


def test_the_notice_labels_a_provider_again_when_another_came_between(settings):
    panels = create_panel_choices(make_models(settings), ON)

    text = panels.notice(panels.describe(["fc-a", "oc-a", "fc-b"], "gpt-oss:20b"), "question")

    assert text.startswith(
        "The question and the passages found go to FakeCloud: fc-a, OtherCloud: oc-a and FakeCloud: fc-b, "
        "which answer it each on their own."
    )


# Asking the members at the same time (research.md R3)


def sleeper(seconds, steps=3):
    """A task that emits its steps in order, sleeping between them, and returns how long it slept."""

    def task(emit):
        for step in range(steps):
            emit(step)
            time.sleep(seconds / steps)
        return seconds

    return task


def test_the_tasks_run_at_the_same_time_and_each_emits_in_its_own_order():
    started = time.perf_counter()

    events = list(in_parallel([sleeper(2), sleeper(3)]))

    assert time.perf_counter() - started < 3.5
    for index in (0, 1):
        emitted = [event.item for event in events if isinstance(event, Emitted) and event.index == index]
        assert emitted == [0, 1, 2]
        finished = [i for i, event in enumerate(events) if isinstance(event, Finished) and event.index == index]
        assert finished == [max(i for i, event in enumerate(events) if event.index == index)]
    assert [(event.index, event.result) for event in events if isinstance(event, Finished)] == [(0, 2), (1, 3)]


def test_a_domain_failure_is_a_tasks_failure():
    def failing(emit):
        raise GenerationError("no text")

    events = list(in_parallel([failing, sleeper(0)]))

    [failed] = [event for event in events if isinstance(event, Finished) and event.index == 0]
    assert isinstance(failed.failure, GenerationError)
    assert failed.result is None


def test_any_other_exception_is_raised_once_every_task_has_stopped():
    done = threading.Event()

    def broken(emit):
        raise ValueError("a bug")

    def slow(emit):
        time.sleep(0.2)
        done.set()
        return "late"

    with pytest.raises(ValueError, match="a bug"):
        list(in_parallel([broken, slow]))
    assert done.is_set()


def test_the_tasks_run_in_daemon_threads():
    [event] = list(in_parallel([lambda emit: threading.current_thread().daemon]))

    assert event.result is True


def test_a_caller_that_stops_reading_leaves_the_tasks_to_their_end():
    done = threading.Event()

    def slow(emit):
        emit("begun")
        time.sleep(0.2)
        done.set()
        return "late"

    events = in_parallel([slow])
    next(events)
    events.close()

    assert done.wait(2)

from pathlib import Path

import pytest

from app.config.loader import load_settings
from app.config.settings import (
    EnsembleSettings,
    EnvironmentSettings,
    VaultSettings,
    read_ensemble_settings,
    read_provider_credentials,
    read_vault_settings,
)
from app.errors import ConfigurationError


def test_the_project_configuration_is_valid(settings):
    assert settings.llm.context_size == 8192
    assert settings.chunking.target_size == 500
    assert "{text}" in settings.embedding_profile.query_template


def test_unknown_key_is_rejected(config_dir, edit_config):
    edit_config("retrieval.yaml", lambda c: c["retrieval"].update(stratgy="dense"))

    with pytest.raises(ConfigurationError, match="stratgy"):
        load_settings(config_dir)


def test_missing_file_is_reported(config_dir):
    (config_dir / "models.yaml").unlink()

    with pytest.raises(ConfigurationError, match="models.yaml"):
        load_settings(config_dir)


def test_invalid_yaml_is_reported(config_dir):
    (config_dir / "ingestion.yaml").write_text("chunking: [unclosed", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="not valid YAML"):
        load_settings(config_dir)


def test_a_key_defined_in_two_files_is_rejected(config_dir, edit_config):
    edit_config("ingestion.yaml", lambda c: c.update(llm={}))

    with pytest.raises(ConfigurationError, match="repeats keys"):
        load_settings(config_dir)


def test_overlap_must_be_smaller_than_the_chunk(config_dir, edit_config):
    edit_config("ingestion.yaml", lambda c: c["chunking"].update(overlap=500))

    with pytest.raises(ConfigurationError, match="overlap"):
        load_settings(config_dir)


def test_context_size_is_capped(config_dir, edit_config):
    edit_config("models.yaml", lambda c: c["llm"].update(context_size=32768))

    with pytest.raises(ConfigurationError, match="max_size"):
        load_settings(config_dir)


def test_max_tokens_must_leave_room_for_the_prompt(config_dir, edit_config):
    edit_config("generation.yaml", lambda c: c["generation"]["summarization"].update(max_tokens=8192))

    with pytest.raises(ConfigurationError, match="max_tokens"):
        load_settings(config_dir)


def test_embedding_model_needs_a_profile(config_dir, edit_config):
    edit_config("models.yaml", lambda c: c["embedding"].update(model="unknown-model"))

    with pytest.raises(ConfigurationError, match="embedding_profiles"):
        load_settings(config_dir)


def test_a_local_llm_without_a_profile_stops_the_app_naming_it(config_dir, edit_config):
    # As one of the models whose profiles went would (specs/014-one-local-llm, FR-002).
    edit_config("models.yaml", lambda c: c["llm"].update(model="fake-local:1b"))

    with pytest.raises(ConfigurationError, match="llm_profiles has no entry for llm.model 'fake-local:1b'"):
        load_settings(config_dir)


def test_the_abstention_check_takes_only_a_boolean(config_dir, edit_config):
    edit_config("models.yaml", lambda c: c["llm_profiles"]["gpt-oss:20b"].update(check_abstentions="sometimes"))

    with pytest.raises(ConfigurationError, match="check_abstentions"):
        load_settings(config_dir)


def test_the_abstention_check_is_off_unless_a_profile_asks(config_dir, edit_config):
    edit_config("models.yaml", lambda c: c["llm_profiles"]["gpt-oss:20b"].pop("check_abstentions", None))

    assert load_settings(config_dir).llm_profiles["gpt-oss:20b"].check_abstentions is False


def test_template_needs_a_placeholder(config_dir, edit_config):
    edit_config("models.yaml", lambda c: c["embedding_profiles"]["bge-m3"].update(query_template="no placeholder"))

    with pytest.raises(ConfigurationError, match="placeholder"):
        load_settings(config_dir)


def test_historical_spelling_ships_switched_off(settings):
    # The benchmark showed no gain beyond noise (specs/001-historical-spelling, SC-001).
    assert not settings.retrieval.bm25.historical_spelling


def test_historical_spelling_must_be_set(config_dir, edit_config):
    edit_config("retrieval.yaml", lambda c: c["retrieval"]["bm25"].pop("historical_spelling"))

    with pytest.raises(ConfigurationError, match="historical_spelling"):
        load_settings(config_dir)


def test_historical_spelling_needs_stemming(config_dir, edit_config):
    edit_config("retrieval.yaml", lambda c: c["retrieval"]["bm25"].update(stemming=False, historical_spelling=True))

    with pytest.raises(ConfigurationError, match="bm25.stemming"):
        load_settings(config_dir)


def test_environment_defaults_use_the_compose_network(monkeypatch):
    for name in ("OLLAMA_BASE_URL", "CHROMA_HOST", "CHROMA_PORT"):
        monkeypatch.delenv(name, raising=False)

    environment = EnvironmentSettings()

    assert environment.ollama_base_url == "http://ollama:11434"
    assert environment.chroma_host == "chromadb"
    assert environment.chroma_port == 8000


def test_environment_variables_override_the_defaults(monkeypatch):
    monkeypatch.setenv("CHROMA_HOST", "elsewhere")
    monkeypatch.setenv("DATA_DIR", "/tmp/library")

    environment = EnvironmentSettings()

    assert environment.chroma_host == "elsewhere"
    assert environment.data_dir == Path("/tmp/library")


def test_an_unknown_section_under_generation_is_rejected(config_dir, edit_config):
    edit_config("generation.yaml", lambda c: c["generation"].update(retired={}))

    with pytest.raises(ConfigurationError, match="generation.retired"):
        load_settings(config_dir)


def test_the_shipped_generation_settings_hold_the_tasks_the_context_and_the_languages(settings):
    assert set(settings.generation.model_dump()) == {
        "question_answering",
        "summarization",
        "context",
        "response_languages",
    }


# Settings removed when books became Markdown only (specs/005-markdown-only, FR-008, FR-014): any left in a
# configuration stops the app, naming it, as any unknown key does.


@pytest.mark.parametrize(
    ("change", "key"),
    [
        (lambda c: c.update(pdf={"extractor": "pymupdf"}), "pdf"),
        (lambda c: c.update(normalization={"remove_repeated_margins": True}), "normalization"),
        (lambda c: c["chunking"]["preserve"].update(page_numbers=True), "page_numbers"),
    ],
    ids=["pdf", "normalization", "page_numbers"],
)
def test_a_removed_setting_stops_the_app_naming_it(config_dir, edit_config, change, key):
    edit_config("ingestion.yaml", change)

    with pytest.raises(ConfigurationError, match=key):
        load_settings(config_dir)


def test_the_shipped_ingestion_settings_hold_only_languages_and_chunking(settings):
    assert not hasattr(settings, "pdf") and not hasattr(settings, "normalization")
    assert set(settings.chunking.preserve.model_dump()) == {"chapters", "sections", "paragraphs"}


# Cloud providers (specs/008-cloud-llm-providers): one profile per provider, and two settings in the
# environment, read apart from the rest (research.md R1, R2).

ANTHROPIC_PROFILE = {
    "tokenizer": {"kind": "tiktoken", "name": "o200k_base"},
    "context_size": 65536,
    "reasoning": "low",
    "reasoning_tokens": 4000,
    "check_abstentions": False,
    "request_timeout_seconds": 120,
}


def with_profile(**changes):
    """Anthropic's profile, with some fields changed or, given None, removed."""
    profile = {**ANTHROPIC_PROFILE, **changes}
    return {key: value for key, value in profile.items() if value is not None}


def test_the_shipped_configuration_holds_anthropics_profile(settings):
    profile = settings.cloud_profiles["anthropic"]

    assert profile.tokenizer.kind == "tiktoken" and profile.tokenizer.name == "o200k_base"
    assert profile.context_size == 65536
    assert profile.reasoning == "low"
    assert profile.reasoning_tokens == 4000
    assert profile.check_abstentions is True
    assert profile.request_timeout_seconds == 120


def test_without_cloud_profiles_no_provider_has_one(config_dir, edit_config):
    edit_config("models.yaml", lambda c: c.pop("cloud_profiles", None))

    assert load_settings(config_dir).cloud_profiles == {}


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"temperature": 0.2}, "temperature"),
        ({"reasoning": "extreme"}, "reasoning"),
        ({"reasoning_tokens": -1}, "reasoning_tokens"),
        ({"context_size": 0}, "context_size"),
        ({"request_timeout_seconds": 0}, "request_timeout_seconds"),
    ],
)
def test_a_profile_out_of_bounds_stops_the_app_naming_the_field(config_dir, edit_config, change, field):
    edit_config("models.yaml", lambda c: c.update(cloud_profiles={"anthropic": with_profile(**change)}))

    with pytest.raises(ConfigurationError, match=field):
        load_settings(config_dir)


@pytest.mark.parametrize("reasoning", ["low", "medium", "high", "xhigh", "max", None])
def test_a_profile_takes_each_effort_or_none(config_dir, edit_config, reasoning):
    profile = {**ANTHROPIC_PROFILE, "reasoning": reasoning}
    edit_config("models.yaml", lambda c: c.update(cloud_profiles={"anthropic": profile}))

    assert load_settings(config_dir).cloud_profiles["anthropic"].reasoning == reasoning


@pytest.mark.parametrize("reasoning", ["none", "minimal", "low", "medium", "high", "xhigh", "max"])
def test_a_profile_takes_every_providers_effort_names(config_dir, edit_config, reasoning):
    """The names of every provider load; which a provider takes is its kind's rule (specs/009, R6)."""
    profile = {**ANTHROPIC_PROFILE, "reasoning": reasoning}
    edit_config("models.yaml", lambda c: c.update(cloud_profiles={"openai": profile}))

    assert load_settings(config_dir).cloud_profiles["openai"].reasoning == reasoning


def test_the_shipped_configuration_holds_openais_profile(settings):
    profile = settings.cloud_profiles["openai"]

    assert profile.tokenizer.kind == "tiktoken" and profile.tokenizer.name == "o200k_base"
    assert profile.context_size == 65536
    assert profile.reasoning == "low"
    assert profile.reasoning_tokens >= 4000
    assert profile.request_timeout_seconds == 120


def test_a_profile_must_leave_room_for_the_prompt(config_dir, edit_config):
    profile = with_profile(context_size=6000)  # the summaries' 3000 plus 4000 for reasoning don't fit
    edit_config("models.yaml", lambda c: c.update(cloud_profiles={"anthropic": profile}))

    with pytest.raises(
        ConfigurationError,
        match="max_tokens and reasoning_tokens leave no room for the prompt in cloud_profiles.anthropic.context_size",
    ):
        load_settings(config_dir)


def credentials(**environ):
    return read_provider_credentials("anthropic", environ)


def test_both_settings_are_read_by_the_providers_name():
    read = credentials(ANTHROPIC_API_KEY="sk-ant-test", ANTHROPIC_MODELS="claude-a,claude-b")

    assert read.name == "anthropic"
    assert read.api_key.get_secret_value() == "sk-ant-test"
    assert read.models == ("claude-a", "claude-b")


def test_settings_left_out_or_empty_read_as_missing():
    assert credentials().api_key is None and credentials().models == ()
    assert credentials(ANTHROPIC_API_KEY="", ANTHROPIC_MODELS=" , ").api_key is None
    assert credentials(ANTHROPIC_API_KEY="", ANTHROPIC_MODELS=" , ").models == ()
    assert credentials(ANTHROPIC_MODELS="claude-a").api_key is None


def test_model_names_are_stripped_kept_once_in_order_and_compared_as_written():
    read = credentials(ANTHROPIC_MODELS=" claude-b , claude-a,,claude-b, Claude-A ")

    assert read.models == ("claude-b", "claude-a", "Claude-A")


def test_the_keys_representation_hides_it():
    read = credentials(ANTHROPIC_API_KEY="sk-ant-secret-value")

    assert "sk-ant-secret-value" not in repr(read)
    assert "sk-ant-secret-value" not in str(read)


# OpenAI's two settings, read as Anthropic's are (specs/009, FR-001, FR-002)


def test_openais_settings_are_read_by_its_name():
    read = read_provider_credentials("openai", {"OPENAI_API_KEY": "sk-test", "OPENAI_MODELS": "gpt-a,gpt-b"})

    assert read.name == "openai"
    assert read.api_key.get_secret_value() == "sk-test"
    assert read.models == ("gpt-a", "gpt-b")


def test_openais_settings_left_out_or_empty_read_as_missing():
    assert read_provider_credentials("openai", {}).api_key is None
    assert read_provider_credentials("openai", {"OPENAI_API_KEY": "", "OPENAI_MODELS": " , "}).models == ()
    assert read_provider_credentials("openai", {"OPENAI_MODELS": "gpt-a"}).api_key is None


def test_openais_model_names_are_stripped_kept_once_in_order_and_compared_as_written():
    read = read_provider_credentials("openai", {"OPENAI_MODELS": " gpt-b , gpt-a,,gpt-b, GPT-A "})

    assert read.models == ("gpt-b", "gpt-a", "GPT-A")


def test_openais_settings_ignore_anthropics():
    read = read_provider_credentials("openai", {"ANTHROPIC_API_KEY": "sk-ant", "ANTHROPIC_MODELS": "claude-a"})

    assert read.api_key is None and read.models == ()


# Gemini's two settings, read as the others' are (specs/012, FR-001, FR-002)


def test_geminis_settings_are_read_by_its_name():
    read = read_provider_credentials("gemini", {"GEMINI_API_KEY": "AIza-test", "GEMINI_MODELS": "gemini-a,gemini-b"})

    assert read.name == "gemini"
    assert read.api_key.get_secret_value() == "AIza-test"
    assert read.models == ("gemini-a", "gemini-b")


def test_geminis_settings_left_out_or_empty_read_as_missing():
    assert read_provider_credentials("gemini", {}).api_key is None
    assert read_provider_credentials("gemini", {"GEMINI_API_KEY": "", "GEMINI_MODELS": " , "}).models == ()
    assert read_provider_credentials("gemini", {"GEMINI_MODELS": "gemini-a"}).api_key is None


def test_geminis_model_names_are_stripped_kept_once_in_order_and_compared_as_written():
    read = read_provider_credentials("gemini", {"GEMINI_MODELS": " gemini-b , models/gemini-b,,gemini-b, Gemini-B "})

    assert read.models == ("gemini-b", "models/gemini-b", "Gemini-B")


def test_geminis_settings_ignore_googles_and_the_other_providers():
    environ = {"GOOGLE_API_KEY": "AIza-google", "OPENAI_API_KEY": "sk-test", "OPENAI_MODELS": "gpt-a"}

    read = read_provider_credentials("gemini", environ)

    assert read.api_key is None and read.models == ()


def test_the_shipped_configuration_holds_geminis_profile(settings):
    profile = settings.cloud_profiles["gemini"]

    assert profile.tokenizer.kind == "tiktoken" and profile.tokenizer.name == "o200k_base"
    assert profile.context_size == 65536
    assert profile.reasoning == "low"
    assert profile.reasoning_tokens >= 4000
    assert profile.request_timeout_seconds == 120


# The ensemble's settings (specs/013-llm-ensemble, research.md R1)


class RecordingEnviron(dict):
    """An environment that records which settings were read."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.read = []

    def get(self, key, default=None):
        self.read.append(key)
        return super().get(key, default)


@pytest.mark.parametrize("value", ["true", "TRUE", " True "])
def test_the_ensemble_flag_turns_it_on_in_any_case(value):
    environ = {"ENSEMBLE_ENABLED": value, "ENSEMBLE_MEMBERS": "a,b", "ENSEMBLE_SYNTHESIZER": "c"}

    assert read_ensemble_settings(environ) == EnsembleSettings(True, ("a", "b"), "c")


@pytest.mark.parametrize(
    "environ", [{}, {"ENSEMBLE_ENABLED": ""}, {"ENSEMBLE_ENABLED": "false"}, {"ENSEMBLE_ENABLED": " FALSE "}]
)
def test_the_ensemble_is_off_unless_its_flag_is_true(environ):
    assert read_ensemble_settings(environ) == EnsembleSettings()


@pytest.mark.parametrize("value", ["yes", "1", "on"])
def test_a_flag_that_is_neither_true_nor_false_stops_the_app(value):
    with pytest.raises(ConfigurationError, match=rf"^ENSEMBLE_ENABLED is '{value}': it takes true or false\.$"):
        read_ensemble_settings({"ENSEMBLE_ENABLED": value})


def test_with_the_flag_off_the_panel_and_the_synthesizer_are_never_read():
    """ENSEMBLE_DEFAULT is the one setting read beside the flag when it is off, to refuse it when it
    is true (specs/015-ensemble-default FR-002)."""
    environ = RecordingEnviron({"ENSEMBLE_ENABLED": "false", "ENSEMBLE_MEMBERS": "a", "ENSEMBLE_SYNTHESIZER": "b,c"})

    assert read_ensemble_settings(environ) == EnsembleSettings()
    assert environ.read == ["ENSEMBLE_ENABLED", "ENSEMBLE_DEFAULT"]


def test_the_members_are_split_stripped_and_kept_in_order_with_their_repeats():
    environ = {"ENSEMBLE_ENABLED": "true", "ENSEMBLE_MEMBERS": " b , a,, b ,", "ENSEMBLE_SYNTHESIZER": " c "}

    read = read_ensemble_settings(environ)

    assert read.members == ("b", "a", "b")
    assert read.synthesizer == "c"


def test_an_empty_synthesizer_reads_as_none():
    assert read_ensemble_settings({"ENSEMBLE_ENABLED": "true", "ENSEMBLE_SYNTHESIZER": "  "}).synthesizer is None


def test_a_synthesizer_setting_that_names_two_models_is_kept_for_the_startup_check_to_refuse():
    read = read_ensemble_settings({"ENSEMBLE_ENABLED": "true", "ENSEMBLE_SYNTHESIZER": " a , ,b "})

    assert read.synthesizer == "a,b"


# The tabs opening on the ensemble (specs/015-ensemble-default, research.md R1)

PANEL = {"ENSEMBLE_MEMBERS": "a,b", "ENSEMBLE_SYNTHESIZER": "c"}
NEEDS_THE_FLAG = (
    "^ENSEMBLE_DEFAULT is true, but ENSEMBLE_ENABLED isn't: the tabs can open on the ensemble only when it is "
    r"offered\. Set ENSEMBLE_ENABLED to true, or ENSEMBLE_DEFAULT to false\.$"
)


@pytest.mark.parametrize("value", ["true", "TRUE", " true "])
def test_the_default_turns_on_in_any_case_beside_the_flag(value):
    environ = {"ENSEMBLE_ENABLED": "true", "ENSEMBLE_DEFAULT": value, **PANEL}

    assert read_ensemble_settings(environ) == EnsembleSettings(True, ("a", "b"), "c", default=True)


@pytest.mark.parametrize("flag", ["true", "false"])
@pytest.mark.parametrize("value", [None, "", "false", " FALSE "])
def test_the_default_is_off_unless_it_is_true(flag, value):
    environ = {"ENSEMBLE_ENABLED": flag, **PANEL}
    if value is not None:
        environ["ENSEMBLE_DEFAULT"] = value

    assert read_ensemble_settings(environ).default is False


@pytest.mark.parametrize("value", ["yes", "1", "on"])
def test_a_default_that_is_neither_true_nor_false_stops_the_app(value):
    with pytest.raises(ConfigurationError, match=rf"^ENSEMBLE_DEFAULT is '{value}': it takes true or false\.$"):
        read_ensemble_settings({"ENSEMBLE_ENABLED": "true", "ENSEMBLE_DEFAULT": value, **PANEL})


@pytest.mark.parametrize("flag", [None, "", "false", " FALSE "])
def test_the_default_without_the_flag_stops_the_app(flag):
    environ = {"ENSEMBLE_DEFAULT": "true", **PANEL}
    if flag is not None:
        environ["ENSEMBLE_ENABLED"] = flag

    with pytest.raises(ConfigurationError, match=NEEDS_THE_FLAG):
        read_ensemble_settings(environ)


def test_a_bad_flag_is_named_before_a_bad_default():
    with pytest.raises(ConfigurationError, match=r"^ENSEMBLE_ENABLED is 'yes'"):
        read_ensemble_settings({"ENSEMBLE_ENABLED": "yes", "ENSEMBLE_DEFAULT": "maybe"})


def test_with_the_flag_off_the_default_off_leaves_the_panel_unread():
    environ = RecordingEnviron({"ENSEMBLE_ENABLED": "false", "ENSEMBLE_DEFAULT": "false", **PANEL})

    assert read_ensemble_settings(environ) == EnsembleSettings()
    assert "ENSEMBLE_MEMBERS" not in environ.read and "ENSEMBLE_SYNTHESIZER" not in environ.read


# The Obsidian vault's settings (specs/016-obsidian-vault, contracts/configuration.md, Startup).


@pytest.mark.parametrize("environ", [{}, {"VAULT_DIR": ""}, {"VAULT_DIR": "   "}, {"TZ": ""}])
def test_a_vault_left_out_empty_or_blank_is_no_vault_and_no_zone_is_utc(environ):
    assert read_vault_settings(environ) == VaultSettings()


def test_the_vault_and_the_zone_are_read_stripped():
    settings = read_vault_settings({"VAULT_DIR": " /app/vault ", "TZ": " America/Sao_Paulo "})

    assert settings == VaultSettings(Path("/app/vault"), "America/Sao_Paulo")


@pytest.mark.parametrize("zone", ["Mars/Olympus_Mons", "../etc/passwd", "America/"])
def test_a_zone_the_container_doesnt_know_stops_the_app_naming_it(zone):
    with pytest.raises(ConfigurationError) as raised:
        read_vault_settings({"TZ": zone})

    assert str(raised.value) == (
        f"TZ={zone} names no time zone. Use a name such as America/Sao_Paulo, or leave it empty for UTC."
    )

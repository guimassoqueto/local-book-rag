import json
import logging
import os

import pytest

from app.config.settings import CloudProfile, EnvironmentSettings, TokenizerConfig
from app.container import CLOUD_PROVIDERS, assemble, build_container
from app.errors import ConfigurationError
from app.generation import anthropic_provider
from app.utils.logging import INFERENCE_LOGGER, configure_logging
from tests.fakes import FakeAnthropicClient

KEY = "sk-ant-sentinel-0123456789"
BOTH = {"ANTHROPIC_API_KEY": KEY, "ANTHROPIC_MODELS": "claude-a,claude-b"}


@pytest.fixture
def client(monkeypatch):
    """Anthropic's client, as the container builds it: a fake that counts every call."""
    fake = FakeAnthropicClient()
    monkeypatch.setattr(anthropic_provider.anthropic, "Anthropic", fake.factory)
    return fake


@pytest.fixture
def logs_dir(tmp_path):
    directory = tmp_path / "logs"
    configure_logging("INFO", "INFO", directory, console=False)
    yield directory
    for name in ("book_rag", INFERENCE_LOGGER):
        for handler in logging.getLogger(name).handlers:
            handler.close()
        logging.getLogger(name).handlers.clear()


def test_the_container_builds_one_provider_for_the_configured_model(settings, tmp_path):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path))

    llm = container.models.local
    assert container.questions._models is container.models
    assert container.summaries._models is container.models
    assert llm.model == settings.llm.model
    assert llm._profile == settings.llm_profile


# Cloud providers (specs/008-cloud-llm-providers, research.md R1 and R15)


def test_anthropic_openai_and_gemini_are_the_cloud_provider_kinds_in_the_order_offered():
    """OpenAI joined Anthropic in specs/009-openai-provider, and Gemini both in specs/012-gemini-provider;
    the order is the tabs' (research.md R7)."""
    assert list(CLOUD_PROVIDERS) == ["anthropic", "openai", "gemini"]


def test_without_an_environment_no_cloud_model_is_offered(settings, tmp_path, client):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path))

    assert [option.name for option in container.models.offered()] == [settings.llm.model]
    assert container.models.local.model == settings.llm.model
    assert client.options is None


def test_with_both_settings_the_allowed_models_are_offered_and_nothing_is_contacted(settings, tmp_path, client):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ=BOTH)

    assert [option.name for option in container.models.offered()] == [settings.llm.model, "claude-a", "claude-b"]
    assert client.options["api_key"] == KEY
    assert client.calls == 0


def test_a_profile_for_a_provider_the_app_doesnt_implement_stops_it(settings, tmp_path, client):
    profile = settings.cloud_profiles.get("anthropic") or CloudProfile(
        tokenizer=TokenizerConfig(kind="tiktoken", name="o200k_base"),
        context_size=65536,
        reasoning="low",
        reasoning_tokens=4000,
        request_timeout_seconds=120,
    )
    unknown = settings.model_copy(update={"cloud_profiles": {"anthropic": profile, "mistral": profile}})

    with pytest.raises(ConfigurationError) as stopped:
        assemble(unknown, EnvironmentSettings(data_dir=tmp_path))

    assert str(stopped.value) == (
        "cloud_profiles in config/models.yaml names a provider the app doesn't implement: mistral "
        "(implemented: anthropic, openai, gemini)"
    )


def test_allowed_models_without_a_profile_stop_it(settings, tmp_path, client):
    without = settings.model_copy(update={"cloud_profiles": {}})

    with pytest.raises(ConfigurationError) as stopped:
        assemble(without, EnvironmentSettings(data_dir=tmp_path), environ={"ANTHROPIC_MODELS": "claude-a,claude-b"})

    assert str(stopped.value) == (
        "ANTHROPIC_MODELS allows claude-a, claude-b, but cloud_profiles in config/models.yaml has no profile for "
        "anthropic"
    )


@pytest.mark.parametrize(
    ("environ", "missing"),
    [({"ANTHROPIC_API_KEY": KEY}, "ANTHROPIC_MODELS"), ({"ANTHROPIC_MODELS": "claude-a"}, "ANTHROPIC_API_KEY")],
)
def test_one_setting_alone_offers_nothing_and_logs_what_is_missing(
    settings, tmp_path, client, logs_dir, environ, missing
):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ=environ)

    assert not container.models.has_cloud()
    logged = (logs_dir / "app.jsonl").read_text(encoding="utf-8")
    events = [json.loads(line) for line in logged.splitlines()]
    [event] = [entry for entry in events if entry["message"] == "cloud provider not offered"]
    assert (event["provider"], event["missing"]) == ("anthropic", missing)
    assert KEY not in logged
    assert client.options is None


def test_build_container_reads_the_processs_environment(settings, tmp_path, client, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOGS_DIR", str(tmp_path / "logs"))
    for name, value in BOTH.items():
        monkeypatch.setenv(name, value)

    try:
        container = build_container()
    finally:
        for name in ("book_rag", INFERENCE_LOGGER):
            for handler in logging.getLogger(name).handlers:
                handler.close()
            logging.getLogger(name).handlers.clear()

    assert container.models.has_cloud()
    assert client.calls == 0


# The ensemble (specs/013-llm-ensemble, research.md R1)


def ensemble_environ(settings, **changes):
    """Anthropic offering claude-a and claude-b, and the ensemble on, both answering and the local model
    synthesizing, unless changed."""
    environ = {
        **BOTH,
        "ENSEMBLE_ENABLED": "true",
        "ENSEMBLE_MEMBERS": "claude-a,claude-b",
        "ENSEMBLE_SYNTHESIZER": settings.llm.model,
    }
    environ.update(changes)
    return environ


def test_assemble_reads_the_ensembles_settings_from_its_environment(settings, tmp_path, client):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ=ensemble_environ(settings))

    assert container.panels.enabled
    assert container.panels.defaults() == (("claude-a", "claude-b"), settings.llm.model)
    assert client.calls == 0


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"ENSEMBLE_ENABLED": "yes"}, "ENSEMBLE_ENABLED is 'yes': it takes true or false."),
        (
            {"ENSEMBLE_SYNTHESIZER": "claude-a,claude-b"},
            "ENSEMBLE_SYNTHESIZER names more than one model, claude-a and claude-b; it takes one. Offered: {offered}.",
        ),
        (
            {"ENSEMBLE_MEMBERS": "claude-a"},
            "ENSEMBLE_MEMBERS names one model, and a panel needs two or more. Offered: {offered}.",
        ),
        (
            {"ENSEMBLE_SYNTHESIZER": "claude-b"},
            "ENSEMBLE_SYNTHESIZER names claude-b, which ENSEMBLE_MEMBERS names too: "
            "the synthesizer has to be outside the panel. Offered: {offered}.",
        ),
    ],
)
def test_a_fault_in_the_ensembles_settings_stops_it_with_its_message(settings, tmp_path, client, changes, message):
    offered = f"{settings.llm.model} (local), claude-a (Anthropic), claude-b (Anthropic)"

    with pytest.raises(ConfigurationError) as stopped:
        assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ=ensemble_environ(settings, **changes))

    assert str(stopped.value) == message.format(offered=offered)
    assert client.calls == 0


def test_a_member_whose_provider_has_one_setting_is_refused_after_the_warning_that_says_why(
    settings, tmp_path, client, logs_dir
):
    environ = ensemble_environ(settings, ANTHROPIC_API_KEY="")

    with pytest.raises(ConfigurationError) as stopped:
        assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ=environ)

    assert str(stopped.value) == (
        f"ENSEMBLE_MEMBERS names claude-a, which isn't offered. Offered: {settings.llm.model} (local)."
    )
    logged = (logs_dir / "app.jsonl").read_text(encoding="utf-8")
    assert "cloud provider not offered" in logged


def test_without_an_environment_as_a_benchmark_builds_it_the_ensemble_is_off(settings, tmp_path, client):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path))

    assert not container.panels.enabled
    assert container.panels.defaults() is None


def test_with_the_flag_off_the_ensemble_is_off_and_everything_else_is_built_as_today(settings, tmp_path, client):
    off = ensemble_environ(settings, ENSEMBLE_ENABLED="false", ENSEMBLE_MEMBERS="nonsense", ENSEMBLE_SYNTHESIZER="")

    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ=off)
    today = assemble(settings, EnvironmentSettings(data_dir=tmp_path / "today"), environ=BOTH)

    assert not container.panels.enabled
    assert container.models.offered() == today.models.offered()
    assert container.questions._models is container.models
    assert container.summaries._models is container.models
    assert client.calls == 0


# The Obsidian vault (specs/016-obsidian-vault, contracts/configuration.md, Startup).


def test_without_an_environment_as_a_benchmark_builds_it_there_is_no_vault(settings, tmp_path, client):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path))

    assert not container.vault.enabled


def test_a_folder_the_app_can_write_to_is_the_vault_and_startup_writes_nothing_into_it(settings, tmp_path, client):
    vault = tmp_path / "vault"
    vault.mkdir()

    container = assemble(
        settings, EnvironmentSettings(data_dir=tmp_path / "data"), environ={"VAULT_DIR": str(vault), "TZ": "UTC"}
    )

    assert container.vault.enabled and container.vault.root == str(vault) and container.vault.zone == "UTC"
    assert list(vault.iterdir()) == []


def test_an_empty_vault_setting_is_no_vault(settings, tmp_path, client):
    container = assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ={"VAULT_DIR": "  "})

    assert not container.vault.enabled


def test_a_vault_that_isnt_a_folder_stops_startup(settings, tmp_path, client):
    (tmp_path / "file").write_text("")
    for path in (tmp_path / "missing", tmp_path / "file"):
        with pytest.raises(ConfigurationError) as raised:
            assemble(settings, EnvironmentSettings(data_dir=tmp_path / "data"), environ={"VAULT_DIR": str(path)})

        assert str(raised.value) == (
            f"The vault, VAULT_DIR={path}, isn't a folder. Set OBSIDIAN_VAULT in .env to an existing folder, and run "
            "make up."
        )


@pytest.mark.skipif(os.getuid() == 0, reason="root writes whatever the mode says")
def test_a_vault_the_app_cant_write_to_stops_startup_naming_its_user(settings, tmp_path, client):
    vault = tmp_path / "vault"
    vault.mkdir(mode=0o555)
    try:
        with pytest.raises(ConfigurationError) as raised:
            assemble(settings, EnvironmentSettings(data_dir=tmp_path / "data"), environ={"VAULT_DIR": str(vault)})
    finally:
        vault.chmod(0o755)

    assert str(raised.value) == (
        f"The vault, VAULT_DIR={vault}, can't be written to by the app's user (uid {os.getuid()}). Give that user "
        "the folder on the host (chown), or set APP_UID and APP_GID in .env to its owner's, and run make up."
    )
    assert list(vault.iterdir()) == []


def test_a_zone_the_container_doesnt_know_stops_startup(settings, tmp_path, client):
    with pytest.raises(ConfigurationError, match="TZ=Nowhere/Land names no time zone"):
        assemble(settings, EnvironmentSettings(data_dir=tmp_path), environ={"TZ": "Nowhere/Land"})

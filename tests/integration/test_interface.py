"""Talks to the running interface, the way a browser does."""

import pytest
from gradio_client import Client

from app.config.loader import load_settings
from app.config.settings import EnvironmentSettings

pytestmark = pytest.mark.integration

ADDRESS = "http://localhost:7860"


@pytest.fixture(scope="module")
def client():
    return Client(ADDRESS, verbose=False)


def test_the_interface_reports_on_the_system(client):
    gpu, checks = client.predict(api_name="/system_status")

    assert "RTX" in gpu
    rows = {row[0]: row[1] for row in checks["data"]}
    assert rows["ollama"] == rows["chromadb"] == "yes"


def test_destructive_actions_are_refused_without_their_confirmation(client):
    with pytest.raises(Exception, match="exact confirmation"):
        client.predict("yes", api_name="/reset_everything")


def test_a_call_that_names_no_model_goes_to_the_local_model_whatever_the_tabs_open_on(client):
    """specs/015-ensemble-default FR-010: the API's defaults are the components' values at build,
    and the tabs open on the ensemble, when ENSEMBLE_DEFAULT says so, through a private page-load event."""
    local = load_settings(EnvironmentSettings().config_dir).llm.model
    endpoints = client.view_api(return_format="dict", print_info=False)["named_endpoints"]

    for name in ("/ask", "/summarize"):
        [model] = [parameter for parameter in endpoints[name]["parameters"] if parameter["label"] == "Model"]
        assert model["parameter_default"] == local
    assert not [name for name in endpoints if "page_load" in name]


def test_no_endpoint_saves_to_the_vault(client):
    """specs/016-obsidian-vault FR-029: the save's click is private, set or not, and a script saves
    through the commands' --vault, which print where the note went."""
    endpoints = client.view_api(return_format="dict", print_info=False)["named_endpoints"]

    assert not [name for name in endpoints if "vault" in name or "save" in name]

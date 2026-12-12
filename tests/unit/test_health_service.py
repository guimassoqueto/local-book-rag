from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.config.settings import EnsembleSettings
from app.errors import ModelNotFoundError, ServiceUnavailableError
from app.generation.choices import ModelChoices
from app.generation.cloud import ProviderCheck
from app.generation.ensemble import create_panel_choices
from app.generation.factory import CloudSetup, MissingSetting
from app.services.health_service import HealthService
from app.services.vault_service import VaultService
from app.storage.vault import VaultFolder
from app.utils.gpu import GpuStatus
from app.utils.ollama_runtime import LoadedModel, ModelInfo
from tests.fakes import FakeCloud, FakeLLM


def model_info(name, embedding_length=None, capabilities=("completion", "thinking"), context_length=131072):
    return ModelInfo(name, "digest", "family", "20B", "Q4", context_length, embedding_length, capabilities)


class FakeRuntime:
    base_url = "http://ollama.test"

    def __init__(self, settings, **overrides):
        self.models = {
            settings.llm.model: model_info(settings.llm.model),
            settings.embedding.model: model_info(settings.embedding.model, embedding_length=1024),
        }
        self.models.update(overrides)
        self.client = SimpleNamespace(
            embed=lambda **kwargs: SimpleNamespace(embeddings=[[0.0] * 1024]),
            chat=lambda **kwargs: SimpleNamespace(message=SimpleNamespace(content="ready")),
        )

    def version(self):
        return "0.40.15"

    def model_info(self, name):
        if self.models[name] is None:
            raise ModelNotFoundError(f"{name} is missing")
        return self.models[name]

    def loaded_models(self):
        return [LoadedModel("gpt-oss:20b", 100, 100, 8192)]

    def translate_errors(self, model=None):
        return nullcontext()


class FakeChroma:
    address = "chroma.test:8000"

    def __init__(self, available=True):
        self.available = available

    def version(self):
        if not self.available:
            raise ServiceUnavailableError("ChromaDB is not reachable")
        return "1.5.9"


GPU = GpuStatus("NVIDIA GeForce RTX 5060 Ti", 500, 16311)


class FakeIndexes:
    def __init__(self, record=None, stale=False):
        self.record = record
        self.stale = stale

    def active(self):
        return self.record

    def needs_reindex(self):
        return self.stale


def run_checks(settings, runtime=None, chroma=None, gpu=GPU, inference=False, indexes=None):
    service = HealthService(
        settings, runtime or FakeRuntime(settings), chroma or FakeChroma(), indexes or FakeIndexes(), lambda: gpu
    )
    return {result.name: result for result in service.run(inference=inference)}


def check_list(settings, models, providers):
    service = HealthService(settings, FakeRuntime(settings), FakeChroma(), FakeIndexes(), lambda: GPU, models=models)
    return service.run(providers=providers)


@pytest.mark.parametrize("inference", [False, True])
def test_a_healthy_deployment_passes_everything(settings, inference):
    results = run_checks(settings, inference=inference)

    assert all(result.ok for result in results.values())
    assert ("llm inference" in results) is inference


def test_inference_reports_the_gpu_placement(settings):
    results = run_checks(settings, inference=True)

    assert "100% of 0.0 GB on GPU" in results["llm inference"].detail


def test_a_failed_service_does_not_stop_the_other_checks(settings):
    results = run_checks(settings, chroma=FakeChroma(available=False))

    assert not results["chromadb"].ok
    assert results["ollama"].ok
    assert results["gpu"].ok


def test_a_missing_model_is_a_failed_check(settings):
    results = run_checks(settings, runtime=FakeRuntime(settings, **{settings.llm.model: None}))

    assert not results["llm model"].ok


def test_reasoning_needs_a_model_that_supports_it(settings):
    plain = model_info(settings.llm.model, capabilities=("completion",))

    results = run_checks(settings, runtime=FakeRuntime(settings, **{settings.llm.model: plain}))

    assert not results["llm model"].ok
    assert "reasoning" in results["llm model"].detail


def test_context_size_cannot_exceed_the_model(settings):
    small = model_info(settings.llm.model, context_length=4096)

    results = run_checks(settings, runtime=FakeRuntime(settings, **{settings.llm.model: small}))

    assert not results["llm model"].ok
    assert "4096" in results["llm model"].detail


def test_embedding_dimensions_are_verified_against_the_model(settings):
    wrong = model_info(settings.embedding.model, embedding_length=768)

    results = run_checks(settings, runtime=FakeRuntime(settings, **{settings.embedding.model: wrong}))

    assert not results["embedding model"].ok
    assert "768" in results["embedding model"].detail


def test_a_library_without_an_index_is_fine(settings):
    assert run_checks(settings)["index"].ok


def test_a_stale_index_is_reported(settings):
    record = SimpleNamespace(version=3, collection="book_chunks_v3", embedding_model="old-model")

    result = run_checks(settings, indexes=FakeIndexes(record, stale=True))["index"]

    assert not result.ok
    assert "reindex-all" in result.detail


def test_a_missing_gpu_is_reported(settings):
    results = run_checks(settings, gpu=None)

    assert not results["gpu"].ok
    assert results["gpu"].detail == "no GPU visible to the application: the reranker stays on the CPU"


# Cloud providers (specs/008-cloud-llm-providers, research.md R12)

ROWS = [ProviderCheck("fakecloud fc-a", True, "a fake model"), ProviderCheck("fakecloud fc-b", False, "unknown")]


def cloud_choices(settings, checks=ROWS, problems=()):
    provider = FakeCloud(checks=checks)
    setup = CloudSetup(
        providers=((provider, ("fc-a", "fc-b")),), problems=tuple(problems), kinds={"fakecloud": "FakeCloud"}
    )
    return ModelChoices(FakeLLM(["ready"], model=settings.llm.model), setup), provider


def test_the_checks_after_an_answer_contact_no_provider(settings):
    models, provider = cloud_choices(settings)

    results = check_list(settings, models, providers=False)

    assert [result.name for result in results] == [result.name for result in check_list(settings, None, False)]
    assert provider.check_calls == []


def test_a_check_asked_for_adds_each_providers_rows_and_the_setting_problems(settings):
    missing = MissingSetting("othercloud", "OtherCloud", present="OTHERCLOUD_MODELS", missing="OTHERCLOUD_API_KEY")
    models, provider = cloud_choices(settings, problems=[missing])

    results = check_list(settings, models, providers=True)

    added = [(result.name, result.ok, result.detail) for result in results[-3:]]
    assert added == [
        (
            "othercloud",
            False,
            "OTHERCLOUD_MODELS is set and OTHERCLOUD_API_KEY isn't: no model of OtherCloud's is offered",
        ),
        ("fakecloud fc-a", True, "a fake model"),
        ("fakecloud fc-b", False, "unknown"),
    ]
    assert provider.check_calls == [["fc-a", "fc-b"]]


def test_without_any_provider_set_a_check_asked_for_has_todays_rows(settings):
    local_only = ModelChoices.local_only(FakeLLM(["ready"], model=settings.llm.model))

    asked = check_list(settings, local_only, providers=True)

    assert asked == check_list(settings, None, providers=False)


# The ensemble (specs/013-llm-ensemble, FR-027)


def ensemble_checks(settings, models, ensemble, providers=False):
    service = HealthService(
        settings,
        FakeRuntime(settings),
        FakeChroma(),
        FakeIndexes(),
        lambda: GPU,
        models=models,
        panels=create_panel_choices(models, ensemble),
    )
    return service.run(providers=providers)


def test_with_the_ensemble_on_its_row_names_the_panel_and_the_synthesizer_and_contacts_nothing(settings):
    models, provider = cloud_choices(settings)
    local = settings.llm.model

    results = ensemble_checks(settings, models, EnsembleSettings(True, ("fc-a", local), "fc-b"))

    assert [(result.name, result.ok, result.detail) for result in results if result.name == "ensemble"] == [
        ("ensemble", True, f"members fc-a (FakeCloud), {local} (local); synthesizer fc-b (FakeCloud)")
    ]
    assert provider.requests == 0
    assert models.local.calls == []


def test_when_the_tabs_open_on_the_ensemble_its_row_says_so(settings):
    """specs/015-ensemble-default FR-013; without ENSEMBLE_DEFAULT, the row is the one above."""
    models, provider = cloud_choices(settings)
    local = settings.llm.model
    opening = EnsembleSettings(True, ("fc-a", local), "fc-b", default=True)

    [row] = [result for result in ensemble_checks(settings, models, opening) if result.name == "ensemble"]

    assert (row.ok, row.detail) == (
        True,
        f"members fc-a (FakeCloud), {local} (local); synthesizer fc-b (FakeCloud); "
        "the Chat and Summarization tabs open on it",
    )
    assert provider.requests == 0


def test_the_ensembles_row_comes_after_todays_and_before_the_providers(settings):
    models, _ = cloud_choices(settings)
    ensemble = EnsembleSettings(True, ("fc-a", "fc-b"), settings.llm.model)

    names = [result.name for result in ensemble_checks(settings, models, ensemble, providers=True)]

    assert names == [
        *(result.name for result in check_list(settings, None, providers=False)),
        "ensemble",
        "fakecloud fc-a",
        "fakecloud fc-b",
    ]


@pytest.mark.parametrize("providers", [False, True])
def test_with_the_ensemble_off_the_rows_are_todays(settings, providers):
    models, _ = cloud_choices(settings)

    off = ensemble_checks(settings, models, EnsembleSettings(False, ("nonsense",), None), providers)

    assert off == check_list(settings, models, providers)
    assert "ensemble" not in [result.name for result in off]


# The Obsidian vault (specs/016-obsidian-vault, contracts/configuration.md, doctor).


def vault_checks(settings, vault, ensemble=None):
    models, _ = cloud_choices(settings)
    service = HealthService(
        settings,
        FakeRuntime(settings),
        FakeChroma(),
        FakeIndexes(),
        lambda: GPU,
        models=models,
        panels=create_panel_choices(models, ensemble or EnsembleSettings()),
        vault=vault,
    )
    return service.run()


def test_without_a_vault_its_row_says_the_tabs_offer_downloads(settings):
    [row] = [result for result in vault_checks(settings, VaultService.off()) if result.name == "vault"]

    assert (row.ok, row.detail) == (True, "not set: the Chat and Summarization tabs offer downloads")


def test_with_a_vault_its_row_names_it_and_the_zone_of_its_times_and_writes_nothing(settings, tmp_path):
    for zone, shown in ((None, "UTC"), ("America/Sao_Paulo", "America/Sao_Paulo")):
        [row] = [
            result
            for result in vault_checks(settings, VaultService(VaultFolder(tmp_path), timezone=zone))
            if result.name == "vault"
        ]

        assert (row.ok, row.detail) == (
            True,
            f"writable at {tmp_path} (OBSIDIAN_VAULT on the host); times in {shown}",
        )
    assert list(tmp_path.iterdir()) == []


def test_the_vaults_row_comes_after_the_ensembles(settings):
    ensemble = EnsembleSettings(True, ("fc-a", "fc-b"), settings.llm.model)

    names = [result.name for result in vault_checks(settings, VaultService.off(), ensemble)]

    assert names[-2:] == ["ensemble", "vault"]

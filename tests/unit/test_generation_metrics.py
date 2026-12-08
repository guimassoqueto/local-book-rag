import asyncio
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config.settings import JudgeConfig
from app.errors import BenchmarkJudgeError
from app.evaluation.generation_metrics import RagasJudge, abstention_is_correct, citation_accuracy, language_matches
from app.generation.base import GenerationParameters
from tests.fakes import FakeLLM

PARAMETERS = GenerationParameters(temperature=0.0, max_tokens=100, seed=0)


class FakeMetric:
    def __init__(self, value=None, failure=None):
        self.value = value
        self.failure = failure

    async def ascore(self, **inputs):
        if self.failure:
            raise self.failure
        return SimpleNamespace(value=self.value)


def judge_with(**metrics):
    judge = RagasJudge(
        FakeLLM(["{}"]), PARAMETERS, JudgeConfig(model="m", embedding_model="e", max_tokens=100), "", 1.0
    )
    judge.__dict__["_metrics"] = metrics  # replaces the cached property, which would load RAGAS
    return judge


def test_citations_that_reach_the_evidence_count():
    assert citation_accuracy(["a", "x"], [{"a"}, {"b"}]) == 1.0


def test_citations_that_miss_the_evidence_dont():
    assert citation_accuracy(["x"], [{"a"}]) == 0.0
    assert citation_accuracy([], [{"a"}]) == 0.0


@pytest.mark.parametrize(
    ("text", "language", "expected"),
    [
        ("The harm principle says that power may only be used to prevent harm to others.", "en", True),
        ("O princípio do dano diz que o poder só pode ser usado para evitar danos a terceiros.", "pt", True),
        ("The harm principle says that power may only be used to prevent harm to others.", "pt", False),
        ("Sim.", "en", True),
        ("Quincas Borba diz: “Ao vencedor, as batatas” [1]. A frase resume o Humanitismo.", "pt", True),
    ],
)
def test_the_answer_language_is_checked(text, language, expected):
    assert language_matches(text, language) is expected


@pytest.mark.parametrize(
    ("answerable", "abstained", "expected"),
    [(True, False, True), (False, True, True), (True, True, False), (False, False, False)],
)
def test_a_model_should_abstain_exactly_when_it_cant_answer(answerable, abstained, expected):
    assert abstention_is_correct(answerable, abstained) is expected


def test_the_judges_scores_are_passed_on():
    judge = judge_with(faithfulness=FakeMetric(0.5), correctness=FakeMetric(0.25), relevance=FakeMetric(1.0))

    scores = judge.score("Question?", "An answer.", ["A passage."], "A reference.")

    assert (scores.faithfulness, scores.answer_correctness, scores.answer_relevance) == (0.5, 0.25, 1.0)


def test_a_metric_that_fails_or_finds_nothing_to_score_gives_no_value():
    judge = judge_with(
        faithfulness=FakeMetric(float("nan")),
        correctness=FakeMetric(failure=ValueError("malformed")),
        relevance=FakeMetric(1.0),
    )

    scores = judge.score("Question?", "An answer.", ["A passage."], "A reference.")

    assert scores.faithfulness is None
    assert scores.answer_correctness is None
    assert scores.answer_relevance == 1.0


# One event loop for the judge's life (.specify/bugs/relevance-event-loop)


class PooledConnection:
    """As openai's client keeps one: it belongs to the event loop that opened it, fails in any
    other, and the failure drops it, so the next call opens a new one."""

    def __init__(self):
        self.loop = None

    def use(self):
        loop = asyncio.get_running_loop()
        if self.loop not in (None, loop):
            self.loop = None
            raise RuntimeError("Event loop is closed")
        self.loop = loop


class EmbeddingMetric(FakeMetric):
    """A metric that embeds through the judge's one client, as correctness and relevance do."""

    def __init__(self, value, connection):
        super().__init__(value)
        self.connection = connection

    async def ascore(self, **inputs):
        self.connection.use()
        return await super().ascore(**inputs)


def test_the_metrics_that_share_the_embeddings_client_score_answer_after_answer():
    connection = PooledConnection()
    judge = judge_with(
        faithfulness=FakeMetric(0.5),
        correctness=EmbeddingMetric(0.25, connection),
        relevance=EmbeddingMetric(1.0, connection),
    )

    try:
        scores = [judge.score("Question?", "An answer.", ["A passage."], "A reference.") for _ in range(3)]
    finally:
        judge.close()

    assert [(s.faithfulness, s.answer_correctness, s.answer_relevance) for s in scores] == [(0.5, 0.25, 1.0)] * 3


def test_closing_the_judge_closes_its_client_in_the_metrics_loop_then_the_loop():
    loops = []

    class LoopRecording(FakeMetric):
        async def ascore(self, **inputs):
            loops.append(asyncio.get_running_loop())
            return await super().ascore(**inputs)

    class Client:
        async def close(self):
            loops.append(asyncio.get_running_loop())

    judge = judge_with(faithfulness=LoopRecording(0.5), correctness=LoopRecording(0.5), relevance=LoopRecording(0.5))
    judge._client = Client()  # built with the metrics, which judge_with replaces

    judge.score("Question?", "An answer.", ["A passage."], "A reference.")
    judge.close()

    assert len(loops) == 4
    assert all(loop is loops[0] for loop in loops)
    assert loops[0].is_closed()


def test_a_judge_that_never_scored_closes_without_building_anything():
    judge = RagasJudge(
        FakeLLM(["{}"]), PARAMETERS, JudgeConfig(model="m", embedding_model="e", max_tokens=100), "", 1.0
    )

    judge.close()

    assert "_runner" not in judge.__dict__ and "_metrics" not in judge.__dict__


def test_the_lines_logged_inside_a_metric_carry_the_running_operations_fields():
    from app.utils.logging import _operation_fields, tagged

    seen = []

    class FieldRecording(FakeMetric):
        async def ascore(self, **inputs):
            seen.append(_operation_fields.get())
            return await super().ascore(**inputs)

    judge = judge_with(faithfulness=FieldRecording(0.5), correctness=FakeMetric(0.5), relevance=FakeMetric(0.5))
    try:
        for question in ("q1", "q2"):
            with tagged(question=question):
                judge.score("Question?", "An answer.", ["A passage."], "A reference.")
    finally:
        judge.close()

    assert seen == [{"question": "q1"}, {"question": "q2"}]


# The key stays with OpenAI's provider (specs/009-openai-provider, FR-020, SC-008)


def test_the_judges_client_reaches_ollama_with_its_own_key_whatever_the_environment_says(monkeypatch):
    import openai

    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-never-be-read")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    built = []
    real = openai.AsyncOpenAI

    def recording(**options):
        built.append(options)
        return real(**options)

    monkeypatch.setattr(openai, "AsyncOpenAI", recording)
    config = JudgeConfig(model="m", embedding_model="e", max_tokens=100)
    judge = RagasJudge(FakeLLM(["{}"]), PARAMETERS, config, "http://ollama:11434", 1.0)

    assert judge._metrics  # building the metrics builds the judges' client with them

    assert built == [{"base_url": "http://ollama:11434/v1", "api_key": "local", "timeout": 1.0}]


def openai_clients_built_in(source):
    """Each construction of a client of OpenAI's library in a module's source, with its arguments."""
    calls = []
    for match in re.finditer(r"\b(?:Async)?OpenAI\)?\(", source):
        opening, depth = match.end() - 1, 0
        for position in range(opening, len(source)):
            depth += {"(": 1, ")": -1}.get(source[position], 0)
            if depth == 0:
                calls.append(source[opening : position + 1])
                break
    return calls


def test_every_client_of_openais_library_in_the_app_is_given_its_key_and_its_address():
    application = Path(__file__).resolve().parents[2] / "app"

    calls = [
        (str(path.relative_to(application)), call)
        for path in application.rglob("*.py")
        for call in openai_clients_built_in(path.read_text(encoding="utf-8"))
    ]

    assert {path for path, _ in calls} == {"evaluation/generation_metrics.py", "generation/openai_provider.py"}
    assert all("api_key=" in call and "base_url=" in call for _, call in calls)


# Google's key stays with Gemini's provider (specs/012-gemini-provider, FR-017, SC-009)

GOOGLE_VARIABLES = {
    "GEMINI_API_KEY": "AIza-should-never-be-read",
    "GOOGLE_API_KEY": "AIza-google-should-never-be-read",
    "GOOGLE_GENAI_USE_VERTEXAI": "true",
    "GOOGLE_GEMINI_BASE_URL": "http://elsewhere.example/",
}


def test_the_judges_client_reaches_ollama_whatever_googles_variables_say(monkeypatch):
    import openai

    for name, value in GOOGLE_VARIABLES.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-never-be-read")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    built = []
    real = openai.AsyncOpenAI

    def recording(**options):
        built.append(options)
        return real(**options)

    monkeypatch.setattr(openai, "AsyncOpenAI", recording)
    config = JudgeConfig(model="m", embedding_model="e", max_tokens=100)
    judge = RagasJudge(FakeLLM(["{}"]), PARAMETERS, config, "http://ollama:11434", 1.0)

    assert judge._metrics

    assert built == [{"base_url": "http://ollama:11434/v1", "api_key": "local", "timeout": 1.0}]


def test_every_client_of_googles_library_in_the_app_is_pinned():
    application = Path(__file__).resolve().parents[2] / "app"

    calls = []
    for path in application.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\bgenai\.Client\)?\(", source):
            opening, depth = match.end() - 1, 0
            for position in range(opening, len(source)):
                depth += {"(": 1, ")": -1}.get(source[position], 0)
                if depth == 0:
                    calls.append((str(path.relative_to(application)), source[opening : position + 1]))
                    break

    assert {path for path, _ in calls} == {"generation/gemini_provider.py"}
    for _, call in calls:
        assert all(f"{argument}=" in call for argument in ("vertexai", "api_key", "debug_config", "http_options"))


def test_chromadb_is_never_given_an_embedding_function_of_its_own():
    """ChromaDB's Google embedding function reads GEMINI_API_KEY: the collections keep the app's
    own embeddings (specs/012, FR-017)."""
    source = (Path(__file__).resolve().parents[2] / "app" / "storage" / "chroma.py").read_text(encoding="utf-8")

    calls = re.findall(r"\.(?:create_collection|get_collection|get_or_create_collection)\(", source)
    assert calls
    assert source.count("embedding_function=None") == len(calls)
    assert "embedding_function=" not in source.replace("embedding_function=None", "")


# A judge that can't be built (.specify/bugs/judge-build-failure)


def unbuildable(monkeypatch):
    """A judge whose import of ragas fails, as iss-30k's did."""
    monkeypatch.setitem(sys.modules, "ragas.metrics.collections", None)
    config = JudgeConfig(model="m", embedding_model="e", max_tokens=100)
    return RagasJudge(FakeLLM(["{}"]), PARAMETERS, config, "http://ollama:11434", 1.0)


def test_a_judge_that_cant_be_built_says_why_when_prepared(monkeypatch):
    judge = unbuildable(monkeypatch)

    with pytest.raises(BenchmarkJudgeError) as raised:
        judge.prepare()

    assert str(raised.value).startswith(
        "The RAGAS judge can't be built: ModuleNotFoundError: import of ragas.metrics.collections halted"
    )
    assert isinstance(raised.value.__cause__, ModuleNotFoundError)
    judge.close()  # nothing to close: it never scored


def test_a_judge_that_cant_be_built_raises_rather_than_scoring_none(monkeypatch):
    # The per-metric None is for a sample the judge fails on; this is the environment.
    with pytest.raises(BenchmarkJudgeError):
        unbuildable(monkeypatch).score("Q?", "A.", ["A passage."], "A.")


def test_a_prepared_judge_scores_with_the_metrics_it_built():
    judge = judge_with(faithfulness=FakeMetric(1.0), correctness=FakeMetric(0.5), relevance=FakeMetric(0.25))

    judge.prepare()
    scores = judge.score("Q?", "A.", ["A passage."], "A.")

    assert (scores.faithfulness, scores.answer_correctness, scores.answer_relevance) == (1.0, 0.5, 0.25)
    judge.close()

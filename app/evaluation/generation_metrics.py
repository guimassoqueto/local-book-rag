"""Answer quality: what can be checked exactly, and RAGAS for what takes judgment.

RAGAS needs a model as a judge. The same one judges every candidate, so that the scores compare
candidates with each other. They are a first signal, not a verdict.
"""

import asyncio
import contextvars
import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from app.config.settings import JudgeConfig
from app.errors import BenchmarkJudgeError
from app.evaluation.retrieval_metrics import Evidence
from app.generation.base import GenerationParameters, LLMProvider
from app.ingestion.language import reply_language
from app.utils.logging import get_logger, log_event

if TYPE_CHECKING:
    from openai import AsyncOpenAI

logger = get_logger("evaluation.generation")

_MIN_CHARACTERS_FOR_LANGUAGE = 20


def citation_accuracy(cited: Sequence[str], evidence: Evidence) -> float:
    """1 if the answer cites a passage holding the evidence, and 0 if it cites none that does.

    A passage without the gold quote can still support a claim, so a share of "correct" citations
    would punish correct answers. Reaching the evidence at all is what can be verified.
    """
    return 1.0 if set(cited) & (set().union(*evidence) if evidence else set()) else 0.0


def language_matches(text: str, expected: str) -> bool:
    """Whether an answer is in the expected language. Very short texts can't be told, so they pass."""
    return len(text) < _MIN_CHARACTERS_FOR_LANGUAGE or reply_language(text) == expected


def abstention_is_correct(answerable: bool, abstained: bool) -> bool:
    """A model should abstain exactly when the source can't answer."""
    return abstained is not answerable


@dataclass(frozen=True)
class JudgeScores:
    faithfulness: float | None
    answer_correctness: float | None
    answer_relevance: float | None


class RagasJudge:
    """Runs the RAGAS metrics locally. Only the embeddings go through Ollama's OpenAI-compatible endpoint.

    Every metric runs in the judge's own event loop, from its first score to close(): the
    embeddings' client keeps its connections between calls, and a connection belongs to the loop
    that opened it. A new loop per metric reused one from a closed loop, which openai 3.14.1 on
    no longer retries, and left answer relevance unscored (.specify/bugs/relevance-event-loop).
    """

    def __init__(
        self,
        llm: LLMProvider,
        parameters: GenerationParameters,
        config: JudgeConfig,
        ollama_base_url: str,
        timeout: float,
    ) -> None:
        """Create a judge.

        Args:
            llm: the model that judges.
            parameters: how it generates.
            config: the experiment's judge, for its embedding model.
            ollama_base_url: where the embeddings are.
            timeout: how long to wait for them, in seconds.
        """
        self._llm = llm
        self._parameters = parameters
        self._config = config
        self._base_url = f"{ollama_base_url}/v1"
        self._timeout = timeout
        self._client: AsyncOpenAI | None = None

    @cached_property
    def _runner(self) -> asyncio.Runner:
        return asyncio.Runner()

    @cached_property
    def _metrics(self) -> dict[str, Any]:
        # Imported here: ragas pulls in LangChain, which only benchmarks need.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from openai import AsyncOpenAI
            from ragas.embeddings.base import embedding_factory
            from ragas.metrics.collections import AnswerCorrectness, AnswerRelevancy, Faithfulness

            from app.evaluation.ragas_llm import ProviderLLM

            client = AsyncOpenAI(base_url=self._base_url, api_key="local", timeout=self._timeout)
            self._client = client
            llm = ProviderLLM(self._llm, self._parameters)
            embeddings = embedding_factory("openai", model=self._config.embedding_model, client=client)
            return {
                "faithfulness": Faithfulness(llm=llm),
                # Its default asks for three questions with one prompt, which a judge decoding
                # greedily answers three times the same: one ask gives the same score.
                "relevance": AnswerRelevancy(llm=llm, embeddings=embeddings, strictness=1),
                "correctness": AnswerCorrectness(llm=llm, embeddings=embeddings),
            }

    def prepare(self) -> None:
        """Build the metrics now, before anything they will judge is generated: a judge that can't be
        built stops a run before it spends any generation time (.specify/bugs/judge-build-failure).

        Raises:
            BenchmarkJudgeError: ragas, or something its metrics need, can't be loaded or built.
        """
        self._built()

    def _built(self) -> dict[str, Any]:
        try:
            return self._metrics
        except Exception as exc:  # an import, embedding_factory, AsyncOpenAI: the environment, not a sample
            raise BenchmarkJudgeError(f"The RAGAS judge can't be built: {type(exc).__name__}: {exc}") from exc

    def score(self, question: str, answer: str, contexts: Sequence[str], reference: str) -> JudgeScores:
        """Judge one answer. A metric that fails gives None instead of stopping a long run.

        Raises:
            BenchmarkJudgeError: the judge can't be built, which prepare() tells before a run.
        """
        metrics = self._built()

        def run(name: str, **inputs: Any) -> float | None:
            try:
                # The current context, as asyncio.run would give it, so the lines logged inside carry
                # the running operation's fields: the runner would otherwise keep those of its first run.
                coroutine = metrics[name].ascore(**inputs)
                value = float(self._runner.run(coroutine, context=contextvars.copy_context()).value)
            except Exception as exc:  # judges fail on malformed replies: one sample must not end the run
                log_event(logger, "judge failed", metric=name, error=str(exc)[:200])
                return None
            return None if math.isnan(value) else value  # RAGAS's way of finding nothing to score

        return JudgeScores(
            faithfulness=run("faithfulness", user_input=question, response=answer, retrieved_contexts=list(contexts)),
            answer_correctness=run("correctness", user_input=question, response=answer, reference=reference),
            answer_relevance=run("relevance", user_input=question, response=answer),
        )

    def close(self) -> None:
        """Close the embeddings' client, in the loop its connections belong to, then the loop.
        A judge that never scored opened neither."""
        runner = self.__dict__.pop("_runner", None)
        if runner is None:
            return
        try:
            if self._client is not None:
                runner.run(self._client.close())
        finally:
            runner.close()

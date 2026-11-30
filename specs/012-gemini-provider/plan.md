# Implementation Plan: Gemini models for chat and summaries, opt-in

**Branch**: `feat/gemini-provider` | **Date**: 2026-11-28 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/012-gemini-provider/spec.md`

## Summary

Google's Gemini 4 models join Claude's and OpenAI's as cloud models that the user picks per
request, through the structure that `specs/008` built and `specs/009` followed. Without the two new
settings, nothing changes:
- **Configuration.** `GEMINI_API_KEY` and `GEMINI_MODELS` in `.env`, passed to the app container,
  read as the others' are. One profile, `cloud_profiles.gemini`: `o200k_base`, a 64K window,
  thinking level `low`, 4,000 tokens of reasoning room, 120 s of silence (R6, R7).
- **The provider.** `GeminiCloud` and `GeminiLLMProvider` in `app/generation/gemini_provider.py`,
  registered in `CLOUD_PROVIDERS` after OpenAI, labelled "Google". Each request goes to the Gemini
  API's Interactions API, streamed, with the prompt's system instruction and turns, a token limit,
  the thinking level and a reasoning summary, and nothing else: `store: false`, no tools, no
  sampling or safety settings, no automatic continuation (R1, R2). The stream is read into the
  same text, reasoning and stats as the other providers' (R3), and every failure maps to 008's
  reasons by Google's error code, a recitation said in words (R4).
- **No shared change at all** (FR-022): the profile's reasoning names, the startup rules, the
  failure reasons and the retry waits already serve a third provider (R5).
- **Nothing above `app/generation` changes**: the services, the tabs and the commands reach Google
  through 008's interfaces, its label and its reasons (SC-012).
- **Records.** `README.md` and `docs/decisions.md` (R11).

**How.**
- **The real models first.** The integration tests run the four allowed models from the host,
  before the stack is touched, and record the token ratio, the thought tokens and what each model's
  description lists (R6, R10).
- **The key stays with the provider**: the client is given the key, the Gemini API (never Vertex
  AI), Google's address and version, one attempt and no replay mode, so nothing in the environment
  can redirect it; ChromaDB and RAGAS's `instructor`, which read Google's key variables, are kept
  from using them (R8).
- **The library is kept** through the stack checks, and its original saved before the one
  `make up` that the browser check needs (R12).

`research.md` holds the 12 decisions behind this.

## Technical Context

**Language/Version**: Python 3.13 (asdf), managed with uv.

**Primary Dependencies**:
- **Added as a direct dependency**: `google-genai`, Google's official SDK for Python, 3.6.1 today,
  with `uv add --raw google-genai`. It reaches the Interactions API, streamed, the Models API and
  typed errors. It runs on `httpx2`, which `uv.lock` already holds for Anthropic's SDK, and which
  becomes a direct dependency too, since the provider imports its errors (the review), and brings
  `google-auth`, unused with an API key.
- **Unchanged**: `anthropic`, `openai`, Gradio, pydantic and pydantic-settings, tiktoken, Ollama's
  client with LlamaIndex, RAGAS.

**Storage**: Unchanged. A saved summary from a Gemini model records `provider: gemini`, in 008's
layout, and its download names "Google" as 011's does for the other providers. No volume and no
mount.

**Testing**: pytest.
- `make test`: one new test file, `tests/unit/test_gemini_provider.py`. `tests/fakes.py` gains
  Google's SDK as the provider reads it, and `tests/conftest.py` a fixture that gives the
  container a fake client. Eleven test files gain cases (R10). `test_anthropic_provider.py` and
  `test_openai_provider.py` pass unchanged.
- `make test-integration`: `tests/integration/test_cloud_generation.py` already runs every kind in
  `CLOUD_PROVIDERS` whose settings are exported; Gemini's four models join it, a few cents each. It
  runs first alone from the host, before the stack is touched, then with the whole suite on the
  stack (`quickstart.md` § 2, § 10).
- On the stack: `quickstart.md`.

**Target Platform**: The Docker Compose stack on the owner's Linux machine: the app container
reaches `generativelanguage.googleapis.com` over HTTPS for a request that picked a Gemini model or
a check the owner asked for, and at no other time. It runs v0.11.0 now, with `book_001`, *A Era
das Revoluções*.

**Project Type**: A single Python application: a Gradio interface and the `book-rag` commands, over
one service layer.

**Performance Goals**:
- **The local model, Claude and OpenAI**: no added work, and no request to Google.
- **A Gemini answer** streams from the first text delta.
- **A failure** costs at most the profile's 120 s of silence, waited once, or the retries' 2 and 6
  seconds; a refused key, an exhausted quota or a recitation fails at once.

**Constraints**:
- **Local by default**, and nothing goes to Google without a choice; a check sends the key and the
  allowed models' names (FR-012, FR-018).
- **A request is not stored at Google, enables no tool, sends no safety or sampling setting, and is
  one request** (FR-012, FR-014).
- **The key is never written** anywhere, and only Gemini's provider holds it (FR-004, FR-017).
- **The same search and prompts** for every model (FR-008, FR-021).
- **No change to the services, the tabs or the commands**, nor to the shared generation code
  (FR-022, SC-012).
- **Claude and OpenAI unchanged** (FR-021).
- **The history stays untouched**: `specs/001` to `specs/011` (FR-026).
- **The release**: a `feat:` title, so v0.12.0 unless another release comes first.

**Scale/Scope**:
- **New modules**: `app/generation/gemini_provider.py`.
- **Changed modules**: `app/container.py` (registration), only.
- **Configuration and deployment**: `config/models.yaml`, `docker-compose.yml`,
  `devtools/.env.sample`, `pyproject.toml` and `uv.lock`.
- **Records**: `README.md` and `docs/decisions.md`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Before research | After design |
| --------- | ----- | --------------- | ------------ |
| I. Local-first and model-independent | Nothing goes to Google unless the user put one of its models in the request's sequence, and then only the prompt: the question and its passages, or the chapter and what was made from it (FR-012). The request asks Google not to store it (`store: false`), enables no tool, and sends no identifier, label, sampling or safety setting (R2). The one other contact is a check the user asks for, which sends the key and the names (FR-018, R9). Embeddings, reranking, benchmarks and judges stay local: the benchmarks build Ollama providers only and refuse a Gemini name before they run (FR-020); ChromaDB's collections keep `embedding_function=None`, and the judges keep their client to Ollama, with Google's variables set (FR-017, R8). Without the settings, the app works as on `main` (FR-002, SC-001). The key lives in a `SecretStr`, reaches only the SDK's client, whose backend, address, version, retries and replay mode are pinned, and no error carries the SDK's body or Google's message (R4, R8). The models are named only in `GEMINI_MODELS`; Google has one profile, validated at startup, whose level must be one Google names (R6). What differs between Gemini's models is nothing: the profile serves Gemini 3 and later, set by one thinking level that all four allowed models take (Clarifications). The class is named only in `app/container.py`. No code names or branches on a model. | Pass | Pass: `contracts/configuration.md`, `contracts/providers.md`; R2, R4, R6, R8, R9. |
| II. The library is never at risk | No operation on the books, the catalog or the index changes. The stack checks keep `book_001`: the dependency and the code are put into the running container, which keeps its library (R12). The browser check's `make up` recreates the app container, which deletes the library: `quickstart.md` § 0 and § 9 say so before the command, `book_001` named, and its original is copied out first. No volume or mount. No benchmark code changes. | Pass | Pass: `quickstart.md` § 0, § 3, § 9; R12. |
| III. Index integrity | No embedding or chunking setting, template, index tokenizer or metadata field changes; the profile's tokenizer counts prompts only. No reindex (FR-021). | Pass | Pass: `data-model.md`, Unchanged. |
| IV. One service layer | No rule moves into a tab or a command; none of them changes (SC-012). The new rules live in the provider (the request, the stream, failures, retries, the check); the services keep the sequences' rules (FR-027). | Pass | Pass: `contracts/providers.md`; R3, R4, R9. |
| V. Verified on real models and real books | A new reader of model output, the provider's reading of Google's event stream, final statuses and error codes, runs on the four real models through the integration tests, from the host, before the stack is touched: `gemini-4-carbon`, `gemini-4-argon`, `gemini-4-neon` and `gemini-4-hydrogen` (FR-025, SC-003). Expected: citations that resolve, in `[n]` or a form the app already normalizes; the marker, or abstentions in words caught by the reply check once turned on; a summary cited by lookup; a reasoning summary or none; and the recitation stops, if any, said as such. On the real book, `book_001`, each model answers three questions and summarizes a chapter, and every recitation is counted (SC-004). Prompts, judges and ingestion don't change. Every long call goes through a provider in `app/generation`, fitted to the profile's window first; Google refuses what doesn't fit instead of cutting it (R2). Neither Ollama's nor Google's OpenAI-compatible endpoint is used (FR-016). | Pass | Pass: `quickstart.md` § 2, § 5 to § 7; R1 to R4, R10. |
| VI. Measured, not assumed | No gain in quality or speed is claimed, and no default changes: the local model stays the default. No benchmark has anything to decide, and none runs. No judge or metric changes. The token estimate is measured on the real models and recorded (SC-010); the recitation rate is measured, not assumed (SC-004). | Pass | Pass: R6, R10. |
| VII. Every answer traceable to its passages | A Gemini answer is read by the same code as every other: citations resolved, invented ones reported, the marker shown as an abstention, the reply check when the profile asks (FR-008). A summary cites by lookup (FR-009). No tool is enabled, so the reply can come from the passages only, and Google attaches no grounding (FR-012). Every answer and summary records the model Google reported and the failures before it (FR-013). For Gemini, the integration tests and the quickstart check the citations and the abstentions (SC-003); the generation benchmark still watches the local model. | Pass | Pass: `contracts/providers.md`; R2, R3, R10. |
| VIII. Decisions are recorded | Tasks update `README.md` (its opening, "Cloud models", Deployment notes, Configuration) and `docs/decisions.md` ("Cloud models": FR-024's decisions and the measurements). `docs/decisions.md` was read first: its entries on Ollama's OpenAI-compatible endpoint, on Claude (no server-side fallbacks, no temperature, 120 s once, the approximate tokenizer) and on OpenAI (the newer API, not stored, no tools, out of credit told from a rate limit, every client given its key and address) are kept for Google. The delivered specs aren't edited. | Pass | Pass: R11. |

No violation: Complexity Tracking stays empty.

## Project Structure

### Documentation (this feature)

```text
specs/012-gemini-provider/
├── spec.md
├── plan.md                 # this file
├── research.md             # R1–R12
├── data-model.md           # settings, profile, the kind, the request and stream, failures, records
├── quickstart.md           # tests, the real models before the stack, the stack, every story, the key
├── contracts/
│   ├── configuration.md    # .env, Compose, cloud_profiles.gemini, what startup does
│   └── providers.md        # the Gemini provider: client, request, stream, failures, check; what the user sees
├── checklists/
│   └── requirements.md
└── tasks.md                # /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── container.py                # CLOUD_PROVIDERS gains "gemini": GeminiCloud (R7)
└── generation/
    └── gemini_provider.py      # new: GeminiCloud and GeminiLLMProvider (R1 to R4, R8, R9)

config/models.yaml              # cloud_profiles.gemini (R6)
docker-compose.yml              # GEMINI_API_KEY, GEMINI_MODELS
devtools/.env.sample            # the two settings, empty, explained
pyproject.toml, uv.lock         # google-genai, direct

tests/
├── fakes.py                    # Google's SDK as the provider reads it: events, interactions, a model, errors
├── conftest.py                 # the gemini_client fixture: the container's provider gets a fake client
├── unit/
│   ├── test_gemini_provider.py      # new: client, request, stream, stats, statuses, failures, retries, check, the key
│   ├── test_config.py               # Gemini's settings read
│   ├── test_model_choices.py        # order after OpenAI; names clashing across three providers; efforts
│   ├── test_generation_metrics.py   # judges with Google's variables set; ChromaDB without an embedding function
│   ├── test_benchmark.py            # an experiment or a judge naming a Gemini model refused (FR-020)
│   ├── test_provider_kinds.py       # no service, tab or command names Google or Gemini; no Gemini model in app/
│   ├── test_container.py            # the unimplemented provider's example renamed (R7)
│   ├── test_commands.py             # ask --model and doctor with Gemini
│   ├── test_question_answering.py   # answers, a recitation after text, mixed fallbacks
│   ├── test_summarization.py        # summaries from Gemini, and a step stopped for recitation
│   ├── test_library_rebuild.py      # reindex-all keeps a Gemini summary
│   ├── test_interface.py            # three-provider notices; the Research tab for a Gemini answer
│   ├── test_anthropic_provider.py   # unchanged
│   └── test_openai_provider.py      # unchanged
└── integration/
    └── test_cloud_generation.py     # Gemini joins through CLOUD_PROVIDERS; prints thought tokens and actions

README.md, docs/decisions.md
```

**Structure Decision**: The existing application. The provider goes beside Anthropic's and
OpenAI's, in `app/generation`, behind 008's interfaces. No new service, tab or command, and no
shared module changes: the change stops at one new module, the container's registration, the
configuration and the deployment.

## Complexity Tracking

None.

# Contract: the configuration with one local LLM

## `config/models.yaml`

| Section | After |
| ------- | ----- |
| `llm` | unchanged: `model: gpt-oss:20b` |
| `embedding`, `reranker` | unchanged |
| `llm_profiles` | `gpt-oss:20b` only, unchanged. The `gemma4:12b`, `qwen3.5:9b` and `qwen3:14b` entries go, with their comments (FR-001) |
| `embedding_profiles` | unchanged: `qwen3-embedding:0.6b`, `bge-m3` |
| `cloud_profiles` | unchanged settings. The Gemini profile's tokenizer comment is reworded without Gemma (FR-007) |

No other file in `config/` changes, and the schema of a profile doesn't change (`data-model.md`).

## A configuration that names a removed model

| Configuration | Outcome |
| ------------- | ------- |
| `llm.model: gemma4:12b`, `qwen3.5:9b` or `qwen3:14b` | every command, `serve` and `doctor` included, stops at startup: `error: Invalid configuration in <dir>: … llm_profiles has no entry for llm.model '<model>'` |
| any other model without a profile | the same, naming it, as on `main` |

The check is `Settings`' own (`app/config/settings.py:268–269`). No code names the removed models
(FR-002). The unit test of the refusal uses a made-up name; the stack's check uses `gemma4:12b`
(quickstart § 6).

## `pull-models`

| Command | Pulls |
| ------- | ----- |
| `pull-models` | `llm.model` and `embedding.model`: `gpt-oss:20b`, `qwen3-embedding:0.6b` |
| `pull-models --all` | those, and every model with a profile: `gpt-oss:20b`, `qwen3-embedding:0.6b`, `bge-m3`. No other LLM (FR-003) |

`app/main.py` doesn't change. The list comes from the profiles.

## The reply check

| Profile | `check_abstentions` |
| ------- | ------------------- |
| `gpt-oss:20b` | not set: `false` |
| `anthropic` | `true` |
| `openai`, `gemini` | `false` |

`check_abstention()`, its prompt and its place in answering don't change (FR-008, research R5).

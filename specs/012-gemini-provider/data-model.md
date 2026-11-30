# Data model: Gemini models for chat and summaries, opt-in

What the feature adds to what the app reads, sends and records. Nothing in the catalog, the index
or the library's files changes shape: a Gemini model's answers and summaries are recorded in the
fields that `specs/008` defined for every cloud provider.

## Gemini's settings

Read from the app container's environment by 008's `read_provider_credentials("gemini", …)`, into
a `ProviderCredentials`, apart from `Settings` and `EnvironmentSettings`:

| Setting | Holds | Read as |
| ------- | ----- | ------- |
| `GEMINI_API_KEY` | a Gemini API key from Google AI Studio | a `SecretStr`; empty or unset is `None` |
| `GEMINI_MODELS` | the allowed models, comma-separated, in the order the tabs list them | spaces around a name and empty entries ignored; a name listed twice kept once; compared as written, case included |

Gemini's models are offered when both are set; with one, the startup log and `doctor` name the
missing one (FR-002). The owner will set
`gemini-4-carbon,gemini-4-argon,gemini-4-neon,gemini-4-hydrogen` (Clarifications).

## The profile

`cloud_profiles.gemini` in `config/models.yaml`, a `CloudProfile` as 008 and 009 defined it,
validated at startup (research.md R6):

| Field | Value | Rule |
| ----- | ----- | ---- |
| `tokenizer` | `tiktoken`, `o200k_base` | an approximation; the ratio to Google's count is measured (SC-010) |
| `context_size` | `65536` | caps every request |
| `reasoning` | `low` | one of Gemini's levels; not empty |
| `reasoning_tokens` | `4000` | added to every request's token limit, set aside from the window |
| `check_abstentions` | `false` | turned on if a model abstains in words |
| `request_timeout_seconds` | `120` | the longest silence; never tried again |

## The provider kind

| Attribute | Value |
| --------- | ----- |
| `name` | `gemini`: the profile's key, the settings' prefix, and `provider` in every record |
| `label` | `Google`: what the interface and the messages show |
| `efforts` | `minimal`, `low`, `medium`, `high`, `xhigh`; not `None` |
| registered | in `CLOUD_PROVIDERS`, after `openai` |

`CloudProfile.reasoning` already takes these names; the factory's startup rules apply to it as
written (research.md R5).

## A request

What one Gemini request carries (research.md R2), and nothing more:

| Part | From |
| ---- | ---- |
| `model` | the allowed name |
| `system_instruction` | the prompt's system messages, joined by a blank line |
| `input` | the prompt's other messages, in order: `user_input` and `model_output` steps of text |
| `generation_config` | `max_output_tokens` (task limit + `reasoning_tokens`), `thinking_level` (the profile's), `thinking_summaries: "auto"` |
| `store` | `false` |
| `stream` | `true` |

The SDK's `automatic_continuation` is `False`, and the client makes one attempt.

## What the stream becomes

Read into 008's types (research.md R3):

| Google's | The app's |
| -------- | --------- |
| text deltas of a `model_output` step | `TextDelta`s, then the answer's text |
| thought summary deltas | the reasoning, `thinking_summarized=True` |
| thought signature deltas | nothing: dropped |
| the interaction's `model` | `GenerationStats.model`, the reported model |
| `usage.total_input_tokens` | `prompt_tokens` |
| `usage.total_tokens − total_input_tokens − total_tool_use_tokens`, or, without `total_tokens`, `total_output_tokens + total_thought_tokens` | `completion_tokens`, the reply's and the reasoning's, each counted once |
| text annotation deltas | nothing: ignored |
| the app's clock | time to first token, generation and total time; loading and prompt processing `None` |
| `completed` / `incomplete` with text | `finish_reason` `stop` / by length |

## Failure reasons

No new reason. Google's codes map onto 008's and 009's (research.md R4):

| Reason | From Google |
| ------ | ----------- |
| `KEY_REFUSED` | `authentication` (401), as documented; a 400 with the reason `API_KEY_INVALID`, which both APIs send for a bad key |
| `OUT_OF_CREDIT` | `payment_required` (402), `quota_exceeded` (429) |
| `RATE_LIMITED` | `rate_limit_exceeded`, `too_many_requests`, any other 429 |
| `UNKNOWN_MODEL` | `model_not_found`, `not_found` (404) |
| `OUTAGE` | 5xx: `api_error`, `service_unavailable`, `deadline_exceeded` |
| `UNREACHABLE` | a connection error, or a stream with no final event |
| `TIMED_OUT` | nothing for the profile's seconds |
| `DECLINED` | `recitation`, said "its reply repeated its source too closely"; `safety`, `prohibited_content`, `spii`, `blocklist`, `language`, `content_blocked` |
| `REJECTED` | `permission_denied` (403), as OpenAI's 403 is; `failed_precondition`, `invalid_request`, `parameter_unknown`, any other code or status; `requires_continuation`, `budget_exceeded`, `cancelled` |
| `NO_ANSWER` | `completed` or `incomplete` without text |

## What a Gemini model's work records

As for every cloud provider (`specs/008`, data-model.md):
- **An answer**: the reported model, `provider: gemini`, the failures before it (each with its
  model, provider, reason and detail), and its stats.
- **A saved summary**: the same, with the tokens of each cloud attempt, summed over its steps, the
  failed attempts' included. `reindex-all --regenerate-summaries` keeps it as it was, and lists it
  as "(<model>, Google)".
- **A downloaded summary**: its closing note names the model and Google, as 011's does for the
  other providers.
- **The logs**: each attempt with its provider, its model and its outcome; never the key, a book's
  text, a question, the reasoning or a thought signature.

## Unchanged

The catalog's tables, the index and its fingerprint, the chunk metadata, the books' files, the
journal, `Settings` apart from `cloud_profiles.gemini`, the other providers' profiles and settings,
the benchmarks' records. A benchmark run records the new profile with the rest of the
configuration, so its `configuration_sha256` differs from one made before, as 009's did.

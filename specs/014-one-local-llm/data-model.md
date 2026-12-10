# Data model: One local LLM

What the removal takes out, what changes shape, and what stays. Nothing stored by the application
changes: the catalog, the journal, the index and the library's files are as on `main` (FR-010).

## What goes

| Entity | Where | Why |
| ------ | ----- | --- |
| The `gemma4:12b`, `qwen3.5:9b` and `qwen3:14b` LLM profiles | `config/models.yaml`, `llm_profiles` | FR-001 |
| `EnsembleVariant` (`members`, `synthesizer`) | `app/evaluation/benchmark.py` | FR-013 |
| An ensemble row's fields: `outcome`, `order`, `members`, `read_chapter`, `synthesis_prompt_tokens`, `synthesis_completion_tokens`, `synthesis_seconds` | the rows of a generation or summarization result | FR-013: no variant writes them |
| A member's fields within `members`: `letter`, `model`, `outcome`, `answer` or `summary`, `abstained`, `invented_citations`, `steps`, `statements_without_source`, `prompt_tokens`, `completion_tokens`, `seconds`, `shared` | the same | FR-013 |
| A result's `shared` entry | `results.json` | FR-013 |
| `environment.ensemble_order` | `results.json` | FR-013 |
| `experiment.variants[].ensemble`, which `main` wrote as `null` for a single variant | `results.json` | FR-013: the field it dumps goes |
| A known reply (`model`, `source`, `question`, `reply`, `label`) | `tests/integration/abstention_cases.yaml` | FR-006 |
| The devtool's records: probe and reading results, `ReadingEntry`, the verdict | `devtools/default_llm.py` | FR-004. The ones it wrote stay in `specs/002-gemma4-default-llm` |

## What changes shape

### Experiment variant (`VariantConfig`)

| Field | `main` | Here |
| ----- | ------ | ---- |
| `name` | text, unique in the experiment | unchanged |
| `overrides` | a partial configuration, validated as `config/` is | unchanged |
| `ensemble` | `EnsembleVariant` or none | gone. Unknown fields are refused (`extra="forbid"`), so a file that still sets it is refused at load, naming `variants.<n>.ensemble` |

Validation that stays: a variant's `overrides` are merged into the configuration and validated as
`config/` is, before any result folder, workspace or model call. So a variant whose
`llm.model` has no profile is refused, as on `main` (`contracts/benchmark.md`).

### Benchmark result (`results.json`)

What an experiment without an ensemble variant writes changes by one key: `main` wrote `shared`
and `ensemble_order` only when an ensemble variant existed, but it recorded every variant with
`ensemble: null`. So the keys are `main`'s for every kind, but that one:
- **Top level**: `experiment`, `complete`, `sample_limit`, `environment`, `summary`,
  `by_category`, `by_book`, `rows`.
- **`experiment`**: as on `main`, but each variant has `name` and `overrides` only.
- **`environment`**: as on `main`. `models` lists the configured models, each variant's LLM and
  embedding model, and the judge's models.
- **A single variant's row**: as on `main`, with every token field, a failed row's included.

The keys are the same, not every value: `environment.configuration` and
`environment.configuration_sha256` describe a configuration without the removed profiles, as they
would after any change to `config/`.

Results kept from before, the four ensemble runs' included, keep their keys:
`benchmark-report` renders a result from its own file (FR-012).

### `rows.csv`

`_cell` writes a list as its items joined with `; `, as before `specs/013`. The branch that wrote
a list of mappings, an ensemble's members, as JSON goes, since no row has one.

## What stays

### LLM profile (`LLMProfile`, `llm_profiles`)

One entry, `gpt-oss:20b`, unchanged:

| Field | Value |
| ----- | ----- |
| `tokenizer` | `tiktoken`, `o200k_harmony` |
| `reasoning` | `low` |
| `check_abstentions` | not set, so `false` |

The schema doesn't change. `reasoning` still takes `true` or `false` for a model that can switch
it off, and `check_abstentions` stays a profile setting (FR-008).

### Cloud profiles

`anthropic`, `openai` and `gemini`, unchanged. Anthropic's `check_abstentions: true` is the only
one on.

### Stored, and unchanged

- **The catalog** (`app/storage/catalog.py`): its schema, the journal and the books.
- **The index fingerprint** (`IndexService.current_configuration`): the embedding model and its
  digest, its dimensions, the document template, the tokenizer, the chunking settings and
  `METADATA_SCHEMA_VERSION`. No LLM setting is among them, so removing LLM profiles changes none
  of them (research R14).
- **The host's result folders**, all of them (FR-012).

## State transitions

None. The removal adds no state, and the app has no stored state that names an LLM profile.

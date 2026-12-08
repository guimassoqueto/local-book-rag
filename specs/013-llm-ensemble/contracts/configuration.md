# Contract: Configuration

The three settings, how the app reads and checks them, and where they appear (FR-001 to FR-005,
FR-027; research.md R1, R2, R10).

## `.env`

| Setting                | Owner's value                 | Meaning                                                                                    |
| ---------------------- | ----------------------------- | ------------------------------------------------------------------------------------------ |
| `ENSEMBLE_ENABLED`     | `true`                        | Offers the ensemble beside the single models. `false`, empty or unset: nothing changes.    |
| `ENSEMBLE_MEMBERS`     | `claude-opus-5-5,gpt-6.2-sol` | The default panel: two or more models offered, comma-separated, in the order to show them. |
| `ENSEMBLE_SYNTHESIZER` | `gemini-4-neon`               | The default synthesizer: one model offered, outside the panel.                             |

A model offered is the local model, `llm.model` in `config/models.yaml`, or a model in the
allow-list of a provider whose two settings are both set. Names are compared as written, case
included.

## `docker-compose.yml`

The app service's `environment` gains the three, after the providers' six, under the comment that
already says that changing them recreates the container and empties the library:

```yaml
      ENSEMBLE_ENABLED: ${ENSEMBLE_ENABLED:-false}
      ENSEMBLE_MEMBERS: ${ENSEMBLE_MEMBERS:-}
      ENSEMBLE_SYNTHESIZER: ${ENSEMBLE_SYNTHESIZER:-}
```

## `devtools/.env.sample`

Appended after the providers' settings, whose lines stay as they are:

```dotenv
## The ensemble: a panel of models answers, each on its own, and a synthesizer writes the final
## answer or summary from theirs. Offered beside the single models only when ENSEMBLE_ENABLED is
## true, and each request still picks it. Setting or changing these takes `make up`, which recreates
## the app container and empties the library.
ENSEMBLE_ENABLED=false
# Comma-separated: two or more of the models offered, the local one or allowed cloud ones.
ENSEMBLE_MEMBERS="" # claude-opus-5-5,gpt-6.2-sol
# One model offered, outside the panel.
ENSEMBLE_SYNTHESIZER="" # gemini-4-neon
```

## At startup

With the flag off, `ENSEMBLE_MEMBERS` and `ENSEMBLE_SYNTHESIZER` aren't read, and the app starts as
on `main` (FR-002).

With the flag on, the checks run in this order, contacting no provider. The first that fails stops
the app with a `ConfigurationError`, which the commands print as `error: <message>` and exit with
status 1, and the server writes to its log before it stops (FR-003):

| Case                                   | Message                                                                                                                      |
| -------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| The flag is neither `true` nor `false` | `ENSEMBLE_ENABLED is 'yes': it takes true or false.`                                                                         |
| No member                              | `ENSEMBLE_ENABLED is true, but ENSEMBLE_MEMBERS names no model. Offered: <offered>.`                                         |
| One member                             | `ENSEMBLE_MEMBERS names one model, and a panel needs two or more. Offered: <offered>.`                                       |
| A name given twice                     | `ENSEMBLE_MEMBERS names gpt-6.2-sol twice. Offered: <offered>.`                                                              |
| A member not offered                   | `ENSEMBLE_MEMBERS names claude-opus-5.5, which isn't offered. Offered: <offered>.`                                           |
| No synthesizer                         | `ENSEMBLE_ENABLED is true, but ENSEMBLE_SYNTHESIZER names no model. Offered: <offered>.`                                     |
| More than one synthesizer              | `ENSEMBLE_SYNTHESIZER names more than one model, gemini-4-neon and gpt-6.2-sol; it takes one. Offered: <offered>.`           |
| A synthesizer not offered              | `ENSEMBLE_SYNTHESIZER names gemini-4-neo, which isn't offered. Offered: <offered>.`                                          |
| The synthesizer among the members      | `ENSEMBLE_SYNTHESIZER names gpt-6.2-sol, which ENSEMBLE_MEMBERS names too: the synthesizer has to be outside the panel. Offered: <offered>.` |

`<offered>` lists the models as the refusals of a sequence list them today:
`gpt-oss:20b (local), claude-opus-5-5 (Anthropic), gpt-6.2-sol (OpenAI), gemini-4-neon (Google)`.

A name that isn't offered because its provider has one setting only is refused the same way; the
startup log's warning about that provider, which exists today, says why.

## `doctor` and the Research tab's checks

With the flag on, one row more, built from the settings, which contacts nothing (FR-027):

| Check      | OK  | Detail                                                                                          |
| ---------- | --- | ----------------------------------------------------------------------------------------------- |
| `ensemble` | yes | `members claude-opus-5-5 (Anthropic), gpt-6.2-sol (OpenAI); synthesizer gemini-4-neon (Google)` |

With the flag off, no row, so `doctor` prints what it prints on `main` (SC-001). The providers' own
rows, with "Check again" or `doctor`, are as today: they already check each allowed model.

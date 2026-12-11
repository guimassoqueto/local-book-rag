# Contract: configuration

## `ENSEMBLE_DEFAULT`

| Value in `.env`                     | `ENSEMBLE_ENABLED`         | Result                                       |
| ----------------------------------- | -------------------------- | -------------------------------------------- |
| unset, empty, `false` (any case)    | any valid value            | the tabs open on the local model (as today)  |
| `true` (any case, spaces stripped)  | `true`                     | the tabs open on the ensemble                |
| `true`                              | unset, empty or `false`    | startup stops: refusal B                     |
| anything else                       | any                        | startup stops: refusal A                     |

An invalid `ENSEMBLE_ENABLED` is refused first, with its message as today. With the flag on, the
panel's checks (`specs/013` FR-003) run after these, as today.

**Refusal A**: `ENSEMBLE_DEFAULT is '<value as written>': it takes true or false.`

**Refusal B**: `ENSEMBLE_DEFAULT is true, but ENSEMBLE_ENABLED isn't: the tabs can open on the
ensemble only when it is offered. Set ENSEMBLE_ENABLED to true, or ENSEMBLE_DEFAULT to false.`

Both stop the app, and every command, at startup, and contact nothing.

## `docker-compose.yml`

The app service's environment gains, after `ENSEMBLE_SYNTHESIZER`:

```yaml
ENSEMBLE_DEFAULT: ${ENSEMBLE_DEFAULT:-false}
```

The comment above the ensemble's settings says that changing any of the four recreates the
container, which empties the library.

## `devtools/.env.sample`

After `ENSEMBLE_SYNTHESIZER`:

```dotenv
# true: the Chat and Summarization tabs open on the ensemble, its notice shown from page load. Needs
# ENSEMBLE_ENABLED=true. The commands and the tabs' HTTP API stay on the local model unless a
# request names another.
ENSEMBLE_DEFAULT=false
```

The block's opening comment, "each request still picks it", gains: "unless ENSEMBLE_DEFAULT opens
the tabs on it". Its last sentence already says that setting or changing these takes `make up`,
which empties the library.

## The owner's `.env` (outside the repository)

```dotenv
ANTHROPIC_MODELS="claude-opus-5-5,claude-fable-5-2"
OPENAI_MODELS="gpt-6.2-sol,gpt-6.2-astra"
GEMINI_MODELS="gemini-4-neon,gemini-4-carbon"
ENSEMBLE_ENABLED=true
ENSEMBLE_DEFAULT=true
ENSEMBLE_MEMBERS="gemini-4-neon,gpt-6.2-sol,claude-opus-5-5"
ENSEMBLE_SYNTHESIZER="claude-fable-5-2"
```

The keys don't change. The panel passes `specs/013` FR-003: three models offered, none twice,
and the synthesizer outside the panel.

# Contract: configuration

What the owner sets, what Compose passes, what the profile holds, and what startup does with them.

## `.env`

`devtools/.env.sample` gains, after OpenAI's, both empty:

```bash
# Google's Gemini models, offered beside the local one only when both are set, after OpenAI's.
# Nothing goes to Google unless a request picks one of its models, and the app asks Google not to
# store it. The key is a Gemini API key from Google AI Studio (aistudio.google.com), from a project
# with billing enabled: on the free tier, Google may use what it is sent to improve its products,
# and people may read it. A Google One or Gemini app subscription isn't a key. Setting or changing
# these takes `make up`, which recreates the app container and empties the library.
GEMINI_API_KEY=""
# Comma-separated plain names, without "models/", in the order the tabs list them. Gemini 3 and
# later only: cloud_profiles.gemini sends each request a thinking level.
# Find them at: https://ai.google.dev/gemini-api/docs/models
GEMINI_MODELS="" # gemini-4-carbon,gemini-4-argon,gemini-4-neon,gemini-4-hydrogen
```

## `docker-compose.yml`

The app service's `environment` passes both, empty when `.env` doesn't set them, after OpenAI's:

```yaml
      GEMINI_API_KEY: ${GEMINI_API_KEY:-}
      GEMINI_MODELS: ${GEMINI_MODELS:-}
```

No other service gets them, and no other Google variable is passed: `GOOGLE_API_KEY`,
`GOOGLE_GENAI_USE_VERTEXAI` and the rest stay out of the container, and the client ignores them
anyway (`contracts/providers.md`, The client). Docker Compose recreates the app container when
either changes, which deletes the library (Principle II): the README says so (FR-023).

## `config/models.yaml`

`cloud_profiles` gains `gemini`, after `openai`:

```yaml
  gemini:
    # Gemini's tokenizer, the SentencePiece vocabulary that Gemma's models share, isn't shipped:
    # Gemma's needs a Hugging Face login, so this is an approximation. On the real models, Google
    # counted <ratio> times the app's estimate (<date>). <What that means for context_size.>
    tokenizer:
      kind: tiktoken
      name: o200k_base

    # The window the app works with, far below the models' own (1,048,576 tokens, input and output
    # together): it caps what one request sends, and so what it costs.
    context_size: 65536

    # Sent as the request's thinking level, with a summary of the thinking asked for. It can't be
    # empty: each model would think at its own default, medium or high. Every allowed model must
    # take it: the Gemini 4 models take low, medium and high, and none takes minimal. No sampling
    # setting is sent, so generation.yaml's temperature doesn't apply to them.
    reasoning: low

    # Added to every request's max_output_tokens, since thinking counts against it, and set aside
    # from context_size.
    reasoning_tokens: 4000

    # <Set from the integration run: true if a model abstained in words without the marker.>
    check_abstentions: false

    # Seconds that Google may send nothing, not even an event of its stream, before the request
    # counts as timed out and the next model of the sequence starts. A timeout is never tried
    # again, so this is the longest wait.
    request_timeout_seconds: 120
```

The comments in angle brackets are filled in from the integration run (research.md R6, SC-010),
and `check_abstentions` set by 008 R2's rule.

## What startup does

Nothing new: 008's and 009's rules, in their order, contacting nothing, now with three kinds.

1. `config/` is validated. `cloud_profiles.gemini.reasoning` must be one of the names
   `CloudProfile` takes, which include all of Gemini's.
2. A profile under a name that isn't in `CLOUD_PROVIDERS` stops the app (008 FR-003).
3. A profile whose level its kind doesn't take stops the app, whether the provider is configured or
   not:

   ```text
   cloud_profiles.gemini.reasoning in config/models.yaml is 'max', which Google doesn't take (it
   takes: high, low, medium, minimal, xhigh)
   ```

   ```text
   cloud_profiles.gemini.reasoning in config/models.yaml is empty, but Google's profile must name
   an effort (it takes: high, low, medium, minimal, xhigh)
   ```

4. Each kind's settings are read. `GEMINI_MODELS` without a profile stops the app; one setting
   without the other is logged as "cloud provider not offered", with the missing setting, and
   `doctor` fails a row for it.
5. A name offered by two of the configured providers, or offered and equal to `llm.model`, stops
   the app, naming it and the settings that offer it (009 FR-006).

The app starts without a network: building the Gemini provider builds its client, which contacts
nothing.

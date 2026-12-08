# Contract: The benchmark

Ensemble variants, how they run, what they record, and the run that measures the feature (FR-030
to FR-032; research.md R11).

## An ensemble variant

An experiment's variant may hold an `ensemble` block. Its `overrides` apply to every model of the
ensemble, as they apply to a single variant's model:

```yaml
  - name: ensemble
    overrides:
      llm: {context_size: 16384}
    ensemble:
      members: ["gemma4:12b", "qwen3.5:9b"]
      synthesizer: "gpt-oss:20b"
```

### Checked before the run

Before the environment is described, so before any model is asked, each ensemble variant is
checked. The first fault stops the run with a `ConfigurationError`:

| Case                                    | Message                                                                                                          |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| An ensemble in another kind of experiment | `Variant ensemble: an ensemble answers or summarizes, so a retrieval experiment can't hold one.`               |
| A name without a profile                | `Variant ensemble: claude-opus-5-5 has no profile in llm_profiles. Benchmarks run local models only.`            |
| Fewer than two members                  | `Variant ensemble: a panel needs two or more models.`                                                            |
| A member given twice                    | `Variant ensemble: qwen3.5:9b is in the panel twice.`                                                            |
| The synthesizer among the members       | `Variant ensemble: gpt-oss:20b is in the panel, so it can't write the final answer.`                             |

A retrieval or performance experiment asks no model to answer or summarize, so an ensemble variant
there would run as a single model, or not at all, and its rows would carry a name that measures
something else: it is refused, as a fault in the experiment, rather than ignored. A cloud model has
no profile in `llm_profiles`, so it is refused by the profile rule, with no request to any provider
(FR-030).

## How it runs

### Generation

Retrieval runs once for every question, before any variant answers, as today; an ensemble's members
and synthesizer get those contexts, numbered as a single variant's model gets them.

1. **Each member answers every question**, one member at a time. The same prompt, parameters, seed
   and reading as a single variant's: `generate`, `read_reply`, `check_abstention`.
2. **Within a run, a model's reply to a question is computed once.** A member reuses the reply of
   the single variant that runs it with the same overrides, and the reverse, whichever comes first
   in the experiment.
3. **The synthesizer writes every final answer**: the outcomes and the prompt of
   `contracts/services.md`, through `generate` rather than a stream. The order is drawn from
   `Random(f"{seed}:{question.id}")`, so a run can be repeated.
4. **The judge scores the final answers**, as a single variant's.

**A failed row.** A question whose members all failed, or whose synthesizer failed, is a failed row,
as a single variant's failure is: a variant measures the ensemble, so no local fallback runs. It
keeps its tokens, the members' and a failed synthesis's, as a scored row does. A synthesis prompt
too long for the synthesizer is never sent, as in the app: its row has no `order`, no member a
letter, and no `synthesis_*` tokens. A chapter's summary likewise.

### Summarization

The same phases, chapter by chapter:

1. **Each member summarizes every chapter**: `ChapterSummarizer.write()`, type `standard`. A
   member's summary is reused across variants as above.
2. **The synthesizer writes every final summary**, its order drawn from
   `Random(f"{seed}:{book}:{chapter}")`.
3. **The judge scores the final summaries.**

## What it records

- **`results.json`**:
  - the experiment's dump holds each `ensemble` block;
  - `environment.models` gains every member and synthesizer, with its digest and quantization, as
    every model's is recorded today;
  - `environment.ensemble_order` records how the letters' order was drawn: the run's seed, and
    `Random(f"{seed}:{question.id}")` or `Random(f"{seed}:{book}:{chapter}")`;
  - each ensemble variant names the members whose answers or summaries it shared with their own
    variant (FR-031).
- **A generation row** of an ensemble variant has a single variant's keys, its `model` being the
  synthesizer and its `answer` the final answer, plus:
  - `outcome`: `synthesized`, `all abstained`, or failed;
  - `order`: the members' models in the letters' order;
  - `members`: one object per member, in the panel's order, with `letter`, `model`, `outcome`,
    `answer`, `abstained`, `invented_citations`, `prompt_tokens`, `completion_tokens`, `seconds`
    and `shared`;
  - `synthesis_prompt_tokens`, `synthesis_completion_tokens` and `synthesis_seconds`.
- **Every generation row**, a single variant's too, gains `prompt_tokens` and `completion_tokens`:
  for an ensemble, its members' and its synthesizer's together. The costs then compare across
  variants (FR-031).
- **A reply check counts.** A model whose profile checks its replies makes a second call for each
  answer that isn't an abstention, which its provider bills. A member's `prompt_tokens`,
  `completion_tokens` and `seconds`, the synthesizer's `synthesis_*` fields, and a single
  variant's tokens are its answer's and its check's together. A single variant's `total_seconds`
  and `tokens_per_second` stay its answer's own, as earlier runs recorded them.
- **A summarization row** likewise has a single variant's keys, its `summary` being the final one,
  plus `outcome`, `order` and `read_chapter`, and `members`: `letter`, `model`, `outcome`,
  `summary` as its model wrote it, `steps`, `statements_without_source`, `prompt_tokens`,
  `completion_tokens`, `seconds` and `shared`; and, when the synthesis was written,
  `synthesis_prompt_tokens`, `synthesis_completion_tokens` and `synthesis_seconds`, the
  synthesizer's own, as a generation row has them. Every summarization row gains `prompt_tokens` and
  `completion_tokens` too.
- **An ensemble row's time is its synthesis's.** The keys a single variant has for its answer's or
  summary's time and steps hold the synthesis's alone in an ensemble row: a generation row's
  `total_seconds` and `tokens_per_second` are the final answer's generation's, without its reply
  check, which `synthesis_seconds` adds; a summarization row's `total_seconds`, `steps` and
  `incomplete_steps` are the synthesis's own, and its `total_seconds` equals `synthesis_seconds`.
  The members' times are each member's `seconds`, since a member's run may be shared with the
  variant that runs its model alone. The row's `prompt_tokens` and `completion_tokens`, by contrast,
  add up the members' and the synthesizer's. So `total_seconds` read across variants in `rows.csv`
  sets a synthesis beside a whole answer or summary: an ensemble's request takes its slowest
  member's `seconds`, the members being asked at the same time, then its `synthesis_seconds`.
- **A failed row has its tokens too.** What a model spent before it failed was billed, so it
  counts: a reply's own tokens when it came back without text, such as one whose whole limit went
  on reasoning, and a summary's finished steps', the failing one's included when it came back. A
  failed member keeps them in its `prompt_tokens` and `completion_tokens`, a failed synthesis in
  `synthesis_prompt_tokens` and `synthesis_completion_tokens` when it was sent, and a failed
  ensemble row, an answer or a summary, adds them up with the other members'. A single variant's
  failed row counts its model's failure alike, so that the ensemble and its baselines compare; its
  fields are null only for a reply that spent none that were counted, such as one that broke off.
- **`rows.csv`** writes `members` as JSON in its cell. `_cell` joins a list of strings with `; `,
  as a retrieval row's ranking is written today, and would write a list of objects as Python's
  repr; it gains a case that writes a list of mappings, which only ensemble rows hold, as JSON.
  `order`, a list of names, is joined as today. `results.json` holds both as JSON already.

`benchmark-report --baseline` compares variants by name, so it reads an ensemble variant as any
other.

## The run (FR-032)

Two experiments, kept in `specs/013-llm-ensemble/benchmarks/experiments/`, since `benchmarks/` is
ignored by git:

**`ensemble_generation.yaml`**

```yaml
name: ensemble_generation
kind: generation
description: >-
  Whether a panel of two local models and a synthesizer outside it answer better than each of the
  three alone (specs/013-llm-ensemble, FR-032), on identical retrieved contexts, every variant at a
  16K window, with gpt-oss:20b judging as in generation.yaml. The baseline is gpt_oss_20b, the
  synthesizer alone.

judge:
  model: gpt-oss:20b
  embedding_model: qwen3-embedding:0.6b
  max_tokens: 6000
  reasoning: low

variants:
  - name: gpt_oss_20b
    overrides:
      llm: {model: "gpt-oss:20b", context_size: 16384}

  - name: gemma4_12b
    overrides:
      llm: {model: "gemma4:12b", context_size: 16384}

  - name: qwen3_5_9b
    overrides:
      llm: {model: "qwen3.5:9b", context_size: 16384}

  - name: ensemble
    overrides:
      llm: {context_size: 16384}
    ensemble:
      members: ["gemma4:12b", "qwen3.5:9b"]
      synthesizer: "gpt-oss:20b"
```

**`ensemble_summarization.yaml`**: the same variants, `kind: summarization`, and the judge of
`summarization.yaml`, at reasoning `medium`.

**How it is read.**
- `benchmark-report --baseline gpt_oss_20b`, on every metric each kind reports.
- A difference counts only when its paired bootstrap interval, 4,000 resamples at 95%, excludes
  zero (Principle VI).
- **The rule, fixed before the run (FR-032, an owner default).** The README may say that the
  ensemble answers or summarizes better than `gpt_oss_20b` only when at least one of the kind's
  metrics is better and none is worse. For answers, the metrics are `faithfulness`,
  `answer_correctness`, `answer_relevance`, `citation_accuracy`, `language_consistency` and
  `abstention_quality`. For summaries, `argument_coverage`, `concept_preservation`,
  `factual_consistency`, `coherence`, `completeness` and `citation_traceability`;
  `chunks_covered_share` is left out, since a synthesis covers the chapter differently. Otherwise
  the README says what moved, and claims nothing.
- The tokens beside each difference: what the ensemble's answers cost, against its synthesizer's
  alone.
- The comparisons with `gemma4_12b` and `qwen3_5_9b` favor the ensemble through the judge's own
  model (research.md R11), and are read so.
- The rows are read before anything is concluded: what each synthesis kept, dropped or added from
  its members, and its length beside theirs.
- The result goes into `docs/benchmark-results.md`, whatever it shows.

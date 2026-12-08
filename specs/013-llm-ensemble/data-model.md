# Data Model: An ensemble of models for chat and summaries, opt-in

What the feature adds, in the app's own terms. Nothing here is stored in the catalog or the index;
the only thing written to disk is a saved summary's record (contracts/records.md) and a benchmark
result's rows (contracts/benchmark.md).

## Settings

### `EnsembleSettings` (`app/config/settings.py`)

Read from the environment by `read_ensemble_settings(environ)`, apart from `Settings`, as
`ProviderCredentials` are (research.md R1).

| Field         | Type              | From                   | Rules                                                                                             |
| ------------- | ----------------- | ---------------------- | ------------------------------------------------------------------------------------------------- |
| `enabled`     | `bool`            | `ENSEMBLE_ENABLED`     | `true` or `false`, in any case; unset or empty is `false`; anything else stops the app at startup |
| `members`     | `tuple[str, ...]` | `ENSEMBLE_MEMBERS`     | Read only when enabled. Split on commas, stripped, empty entries dropped, order kept, repeats kept |
| `synthesizer` | `str \| None`     | `ENSEMBLE_SYNTHESIZER` | Read only when enabled. Split on commas, stripped, empty entries dropped (FR-001); `None` when none is left; two names stop the app at startup |

The checks against the models offered (FR-003) are `create_panel_choices()`'s, at startup
(contracts/configuration.md).

## Choosing a panel

### `PanelOptions` (`app/generation/ensemble.py`)

A panel described, as the notice and the refusals need it, building no provider.

| Field         | Type                      | Meaning                                                          |
| ------------- | ------------------------- | ---------------------------------------------------------------- |
| `members`     | `tuple[ModelOption, ...]` | Each member, in the order given, with its provider and its label |
| `synthesizer` | `ModelOption`             | The synthesizer                                                  |
| `local`       | `ModelOption`             | The local model, which answers alone when every member fails     |

Rules, in `PanelChoices.describe()`; each refusal is a `ModelChoiceError`. With the ensemble off,
it says how to turn it on (`DISABLED`), listing no model; otherwise it names the models offered:
two or more members; no name twice; every name offered; a synthesizer named, and not among the
members.

### `SingleChoice` and `EnsembleChoice` (`app/generation/ensemble.py`)

What `PanelChoices.choose()` says a request asks for, from everything a tab or a command was given:
`SingleChoice(model, fallbacks)`, today's sequence, or `EnsembleChoice(members, synthesizer)`,
`None` standing for a default. A panel or a synthesizer without the ensemble, and the ensemble with
a model or fallbacks, are refused with a `ModelChoiceError` (contracts/services.md).

### `Panel` (`app/generation/ensemble.py`)

A panel resolved into providers: what the services run.

| Field         | Type                      | Meaning                                                                               |
| ------------- | ------------------------- | ------------------------------------------------------------------------------------- |
| `members`     | `tuple[LLMProvider, ...]` | In the panel's order                                                                  |
| `synthesizer` | `LLMProvider`             |                                                                                       |
| `local`       | `LLMProvider`             | The app's local model, which answers alone when every member fails, unless it was one |

## Outcomes

### `MemberOutcome` (`StrEnum`)

`answered`, `abstained`, `failed`. A summary's member is `answered` or `failed`.

### `EnsembleOutcome` (`StrEnum`)

| Value                | When                                                                    | Final answer or summary              |
| -------------------- | ----------------------------------------------------------------------- | ------------------------------------ |
| `nothing retrieved`  | The search found nothing to send, so no model was asked (answers only)  | Today's answer saying so             |
| `synthesized`        | At least one member's answer isn't an abstention                        | The synthesizer's                    |
| `all abstained`      | At least one member answered, and every one that did abstained          | An abstention, no model called       |
| `local alone`        | Every member failed, and the local model wasn't one of them             | The local model's, alone             |
| `synthesizer failed` | The synthesizer failed, a prompt too long for it or a decline included | None: the members' answers stand     |

When every member fails and the local model fails too, or was a member, the request raises
`AllModelsFailedError`, as a sequence does when its last model fails; that is no outcome.

### Lifecycle

```text
member:   asked ──► writing ──► answered
                          ├──► abstained
                          └──► failed            (text withdrawn, when some had arrived)

request:  searching ──► nothing found ──────────────────────────────► nothing retrieved (as today)
               └──► panel ──► every member failed ──► local alone ──► answered
                       │                                    └──────► AllModelsFailedError
                       ├──► every answering member abstained ──────► all abstained
                       └──► synthesizing ──► synthesized
                                       └──► synthesizer failed
```

## Answers

### Events of `EnsembleAnswering.stream()`

| Event                                    | Carries                                                   | The Chat tab                                   |
| ---------------------------------------- | --------------------------------------------------------- | ---------------------------------------------- |
| `RetrievalResult`                        | The search, as today                                      | Keeps how many passages it found               |
| `MembersAsked()`                         | The members are asked: never when nothing fits            | Shows the accordions; the status: passages found, members asked |
| `MemberDelta(index, text)`               | A member's next text, filtered as a single model's        | Appends it to that member's accordion          |
| `MemberDone(member: MemberAnswer)`       | A member's end                                            | Fills or withdraws its accordion; the status   |
| `FinalStarted(model, provider, synthesis, answers)` | Who writes the final answer: the synthesizer, from how many answers, or the local model alone | The status |
| `TextDelta`                              | The final answer's next text                              | Appends it to the main box                     |
| `EnsembleAnswer`                         | Everything, at the end                                    | The final status, sources, Research tab        |

### `MemberAnswer`

| Field      | Type               | Meaning                                                                                    |
| ---------- | ------------------ | ------------------------------------------------------------------------------------------ |
| `index`    | `int`              | Its position in the panel                                                                  |
| `model`    | `str`              | As asked; `answer.model` holds the name its provider reported                              |
| `provider` | `str`              |                                                                                            |
| `outcome`  | `MemberOutcome`    |                                                                                            |
| `answer`   | `Answer \| None`   | Its whole answer, as a single model's: citations, invented numbers, prompt, reasoning, stats |
| `failure`  | `Attempt \| None`  | Why it failed, with its reply's tokens when the reply came back without text               |
| `seconds`  | `float`            | From its request to its end                                                                |

### `EnsembleAnswer`

| Field                  | Type                       | Meaning                                                                      |
| ---------------------- | -------------------------- | ---------------------------------------------------------------------------- |
| `question`             | `str`                      |                                                                              |
| `retrieval`            | `RetrievalResult`          | The one search                                                               |
| `passages`             | `tuple[Passage, ...]`      | The passages everyone got, numbered from 1 in this order                     |
| `members`              | `tuple[MemberAnswer, ...]` | In the panel's order                                                         |
| `order`                | `tuple[int, ...]`          | The members whose answers the synthesizer got, in its order: A, B and on     |
| `synthesizer`          | `str`                      |                                                                              |
| `synthesizer_provider` | `str`                      |                                                                              |
| `outcome`              | `EnsembleOutcome`          |                                                                              |
| `final`                | `Answer \| None`           | The final answer: the synthesizer's, the abstention, or the local model's    |
| `synthesizer_failure`  | `Attempt \| None`          | When it failed, with its reply's tokens when the reply came back without text |
| `total_seconds`        | `float`                    |                                                                              |
| `synthesis_messages`   | `tuple[Message, ...]`      | The synthesis prompt, when one was sent, whether its reply came or not, for the Research tab |
| `member_messages`      | `tuple[Message, ...]`      | The prompt every member was sent, one and the same, kept even when every member failed; empty when nothing was retrieved |

`letter_of(index)` gives a member's letter, or none when its answer wasn't sent: when the synthesis
prompt didn't fit, no member has one. A member's reply, or the synthesis, stopped at its token limit
when its `Answer`'s generation ended `length`: its box, the synthesis prompt and the final status
say so (FR-013 to FR-015). The members' prompt, one for all, is `member_messages`, which the
Research tab shows even when every member failed (FR-026). The single-model `Answer` doesn't change
(FR-033).

## Summaries

### `MemberSummary`

| Field      | Type                     | Meaning                                                             |
| ---------- | ------------------------ | ------------------------------------------------------------------- |
| `index`    | `int`                    |                                                                     |
| `model`    | `str`                    |                                                                     |
| `provider` | `str`                    |                                                                     |
| `outcome`  | `MemberOutcome`          | `answered` or `failed`                                              |
| `summary`  | `ChapterSummary \| None` | Its whole summary, as a single model's, with its report's figures    |
| `failure`  | `Attempt \| None`        | Why it failed, with the step and the tokens of the steps it finished |
| `seconds`  | `float`                  |                                                                     |

### `EnsembleSummary`

| Field                  | Type                        | Meaning                                                                     |
| ---------------------- | --------------------------- | --------------------------------------------------------------------------- |
| `book_id`, `book_title`, `chapter_number`, `chapter_title`, `summary_type`, `language` | as `ChapterSummary`'s | |
| `members`              | `tuple[MemberSummary, ...]` | In the panel's order                                                        |
| `order`                | `tuple[int, ...]`           | The members whose summaries the synthesizer got, in its order               |
| `synthesizer`          | `str`                       |                                                                             |
| `synthesizer_provider` | `str`                       |                                                                             |
| `outcome`              | `EnsembleOutcome`           | Never `all abstained`                                                       |
| `final`                | `ChapterSummary \| None`    | The synthesis, strategy `synthesis`; or the local model's; or none          |
| `read_chapter`         | `bool`                      | Whether the synthesizer was given the chapter's text                        |
| `synthesizer_failure`  | `Attempt \| None`           |                                                                             |
| `total_seconds`        | `float`                     |                                                                             |

`synthesizer_asked` says whether the synthesis prompt was sent: it was when any member has a
letter. With `read_chapter`, it lets a failed synthesis's report say whether the chapter's text went
(FR-009, FR-021). A prompt too long for the synthesizer fails as `FailureReason.TOO_LONG`, which no
provider raises: nothing was sent (FR-025).

The synthesis's `ChapterSummary` has the synthesizer's model, provider, steps and tokens. Its
`chunks_covered` is the whole chapter when the synthesizer read it, and otherwise the most that any
member covered. `ChapterSummary` gains `verification_cut_off`, whether the claim check's step
stopped at its token limit, so that a member's summary is labelled as cut off only when a step that
wrote it was (T080). No record saves it, and a single model's summary is as before.

## The saved record

A saved ensemble summary's JSON file has today's keys, from the final summary, plus `ensemble`,
its outcome among them (contracts/records.md). A single model's keeps exactly today's.
`reindex-all` keeps a summary whose outcome is `synthesized`, and writes again, as a local summary,
one whose outcome is `local alone` (FR-029).

## The benchmark

### `EnsembleVariant` (`app/evaluation/benchmark.py`)

| Field         | Type              | Rules                                                                      |
| ------------- | ----------------- | -------------------------------------------------------------------------- |
| `members`     | `tuple[str, ...]` | Two or more, none twice, each with a profile in `llm_profiles`             |
| `synthesizer` | `str`             | A profile in `llm_profiles`, not a member                                  |

`VariantConfig` gains `ensemble: EnsembleVariant | None`. The variant's `overrides` apply to every
model of the ensemble, `llm.context_size` included (contracts/benchmark.md):
- **An ensemble variant's rows** gain `members`, `outcome`, `order`, and each model's tokens and
  seconds.
- **Every row**, a single variant's too, gains its tokens, so that costs compare.
- **The result** records how the order was drawn, its seed, and the answers shared with a member's
  own variant.

## Unchanged

`Settings` and `EnvironmentSettings`, so a result's configuration hash; `config/`; `Answer`,
`ModelOption` and `Attempt`; the catalog, the index and its fingerprint; the single-model prompts
and sequences. `ChapterSummary` gains only `verification_cut_off`, the failure reasons only
`too long`, which an ensemble's synthesis alone gives (Summaries, above), and `GenerationError`
only `stats`, a reply's that came back without text, whose tokens an ensemble's attempt keeps.

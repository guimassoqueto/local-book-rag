# Research: One local LLM

The decisions behind `plan.md`, each with what was chosen, why, and what else was considered. The
code they rest on was read on `main` at `2ff223b` on 2026-12-10, and the host's `benchmarks/` the
same day. Line numbers are `main`'s, for orientation; names are what the tasks follow.

## R1. What goes whole

**Decision.** Three files are deleted, and one integration test loses its proof:

| Deleted | What it holds |
| ------- | ------------- |
| `devtools/default_llm.py` | `specs/002`'s confirmation: `preflight`, `summarize`, `probe`, `packets`, `verdict`, and the recording provider they share |
| `tests/unit/test_default_llm_devtool.py` | its unit tests |
| `tests/integration/abstention_cases.yaml` | the reply check's known replies, written by the removed models and by `gpt-oss:20b` |
| In `tests/integration/test_generation.py` | the block from the comment "The abstention check's proof" (line 56) to the end of the file: `CHECKED`, `CASES`, the `runtime` fixture, which only the proof uses, `_KNOWN_MISREADS` and `test_the_check_reads_known_replies_as_they_were_labeled` |

The imports that only the proof used go with it: `Path`, `yaml`, `ModelNotFoundError`,
`apply_overrides`, `Reply` and `check_abstention`. The two tests of the configured model stay, with
the `settings` and `llm` fixtures. The module's docstring, "Runs the configured LLM for real, and
every model whose profile checks for abstentions", loses its second half. `make lint-check`
(ruff's F401) catches any import left unused.

**Rationale.** FR-004 and FR-006. The devtool exists only to compare `gemma4:12b` with
`gpt-oss:20b`. The proof reads only local profiles that set `check_abstentions`, and none will.
Its record stays in `.specify/bugs/unmarked-abstentions`, and `specs/002-gemma4-default-llm`
keeps the devtool's contract.

**Alternatives considered.** *Keep the proof with `gpt-oss:20b`'s replies only*: rejected in the
spec's Clarifications. `gpt-oss:20b` doesn't check its replies, so the proof would test a setting
no profile uses.

## R2. The configuration

**Decision.** `config/models.yaml` loses lines 55–85: the profiles of `gemma4:12b`, `qwen3.5:9b`
and `qwen3:14b`, with their comments. `gpt-oss:20b`'s profile, `llm.model`, the embedding
profiles, the reranker and the cloud profiles don't change.

Two comments of the Gemini profile (lines 176–177) are reworded without Gemma. They keep what
they say: Gemini's SentencePiece tokenizer isn't shipped, and the open copy of it needs a Hugging
Face login, so `o200k_base` is an approximation that runs low. No setting changes.

`gpt-oss:20b`'s comment on `reasoning` stays as it is. It says that models that can switch
reasoning off take `true` or `false`, which the profile's schema still allows (FR-008).

**Rationale.** FR-001, FR-002 and FR-007. With the profiles gone, a configuration that names one
of the models stops at startup through `Settings`' existing check ("llm_profiles has no entry for
llm.model '…'"), so no code is added. `pull-models --all` takes its list from the profiles
(`app/main.py`, `_pull_models`), so it then pulls `gpt-oss:20b`, `qwen3-embedding:0.6b` and
`bge-m3`, and no code changes there either (FR-003).

**Alternatives considered.** *Keep the profiles, unused*: the owner asked for the models to go,
and a profile is what makes a model usable in one line (Principle I).

## R3. Comments and docstrings

**Decision.** Each comment that names a removed model keeps its reason, without the name:

| Where | Today | After |
| ----- | ----- | ----- |
| `app/generation/prompts.py:44–47` | "gemma4 and qwen3.5 took partial answers … for abstentions" | "local models took partial answers …": the reason the check asks whether the reply informs its reader |
| `app/generation/prompts.py:153–154` | "qwen3.5 copied the English headings" | "a local model copied the English headings" |
| `app/generation/question_answering.py:70–71` | "gemma4 translated the marker itself" | "another local model translated the marker itself" |
| `app/generation/question_answering.py:178–179` | "gemma4 and qwen3.5 sometimes abstain …" | "Some models sometimes abstain …", as the README says it |
| `config/models.yaml:176–177` | Gemma's tokenizer | R2 |

Two docstrings that describe the benchmark's ensemble become wrong once it goes, and are
reworded:
- **`synthesize()`** (`app/generation/ensemble_answers.py:229–231`) says it writes a final answer
  "as a benchmark does". It stays, since the integration test of the synthesis calls it
  (`tests/integration/test_ensemble.py:160`), and its docstring says that instead.
- **`EnsembleSummarizer.synthesis_prompt()`** (`app/generation/ensemble_summaries.py:324–325`)
  loses "A benchmark builds its syntheses here too."

The comment above `_ALL_ABSTAINED` (`ensemble_answers.py:58–60`) stays. It gives a past run as
the reason the sentence is translated, and names no model.

The tests' comments that name a removed model are reworded the same way:
- `tests/unit/test_question_answering.py:208`;
- `tests/unit/test_summarization.py:547` and `:560`;
- the ones in `tests/unit/test_benchmark.py` that stay (R6).

**Rationale.** FR-007 and FR-008. What these models showed is still the reason for code that
stays, and it is recorded, with the models' names, in `.specify/bugs/` and `specs/`. A comment
that names a model the project no longer has sends its reader looking for it.

**Alternatives considered.** *Delete the comments*: the code they explain would look arbitrary,
which is what `docs/decisions.md` exists to prevent (Principle VIII).

## R4. Tests that used a removed model as a second model

**Decision.** Each test keeps its behavior, with a model made up for the test:
- **`tests/unit/test_llm_provider.py:215–221`** checks that a profile's reasoning and tokenizer
  follow `llm.model`. It used `gemma4:12b`'s real profile, so it now adds a made-up one with
  overrides: `fake-local:1b`, with `reasoning: false` and the `o200k_base` tokenizer, both of which
  differ from `gpt-oss:20b`'s.
- **`tests/unit/test_benchmark.py`** uses `gemma4:12b` as a second model in tests that stay (lines
  85, 560, 594, 700–729, 764), and gives it a profile through the variant's overrides where one is
  needed (line 713). These take `fake-local:1b` with a whole profile in the overrides, since the
  real configuration no longer has one to merge into. The `models` fixture (line 569) reads
  `check_abstentions` from the merged profile, so nothing else changes.
- **The guard test** (`tests/unit/test_provider_kinds.py:250`) lists the names the ensemble's
  code, the tabs and the commands must not contain. It loses `"gemma"` and keeps `"qwen"`, which
  still names models: the embedding model and the reranker. It still fails on any model name in
  that code.

`fake-local:1b` follows the made-up names the tests already use (`fakecloud`, `gpt-a`,
`gemini-a`). It names no real model, so a search for the removed models finds nothing in the
tests (SC-001).

**Rationale.** FR-005. The behavior these tests check doesn't depend on which second model it is,
only on its profile differing from `gpt-oss:20b`'s.

**Alternatives considered.** *Use `gpt-oss:20b` twice*: the tests show that settings follow the
model, which needs two models whose profiles differ.

## R5. The reply check after the proof

**Decision.** What stays:
- `check_abstention()` and `abstention_checked()`, unchanged;
- the check's prompt, byte for byte (R14);
- `LLMProfile.check_abstentions` and the cloud profiles' setting;
- Anthropic's `check_abstentions: true`.

The check stays exercised in two places:
- **The unit tests** (`test_question_answering.py`, `test_ensemble_answers.py` and the providers'
  tests) use fake models with `check_abstentions=True`.
- **The cloud integration tests** (`tests/integration/test_cloud_generation.py`) exercise it on
  the Claude models when a key is set.

**Rationale.** FR-006 and FR-008. The check proved itself on the local models it was made for,
and the Anthropic profile turned it on afterwards, on its own measurement (`docs/decisions.md`,
Cloud models). A local model whose profile turns it on later would be proved on its own replies,
as each was (spec, Clarifications).

**Alternatives considered.** *Remove the setting from the local profiles' schema, keeping it only
for cloud profiles*: that changes the configuration's schema for a setting that still works, and
FR-008 keeps it.

## R6. The benchmark's ensemble variants: what goes

**Decision.** In `app/evaluation/benchmark.py`:

| Goes | Lines |
| ---- | ----- |
| `EnsembleVariant`, and `VariantConfig.ensemble` with its comment | 129–149 |
| `BenchmarkRunner._check_variants`, and its call in `run()` | 244, 291–320 |
| `_model_settings`, `_shared` | 322–339 |
| In `_run_generation`: `shared`, the ensemble branch, and "or an ensemble it is a member of" in its docstring | 457, 483–490 |
| `_run_ensemble_generation`, `_synthesis` | 553–664 |
| In `_run_summarization`: the same | 707–720 |
| `_run_ensemble_summarization` | 793–915 |
| In `_write`: the `shared` entry | 961–963 |
| In `_describe_environment`: the members and synthesizer among the models, and `ensemble_order` | 976–977, 1003–1009 |
| `_Final`, `_FinalSummary`, `_panel_answer`, `_member_reply_row`, `_member_summary_row`, `_total` | module helpers |
| `_Answered.seconds`, which only a member's row reads | 1053–1055 |
| `_cell`'s branch for a list of mappings | back to `main`'s line before `2a6c24d` |
| Imports: `Random`, `PanelChoices`, `all_abstained`, `synthesize`, `EnsembleSummarizer`, `PanelAnswer`, `answer_letter`, `uncited`, `PromptTooLongError`, `FINISHED_BY_LENGTH` | as ruff finds them unused |

In `tests/unit/test_benchmark.py`, the ensemble's tests and helpers go, lines 941–1321:
- `PANEL`, `VERDICT` (if only they use it), `ensemble_experiment`, `answering_calls`, `drawn`,
  `summarization_with`, `without_text` (if only they use it);
- every `test_*` from `test_an_ensemble_variant_that_breaks_a_rule_…` to
  `test_a_failed_summary_keeps_the_tokens_…`, except what R7 keeps.

These names, with `synthesis_seconds`, are what SC-001 searches for: `EnsembleVariant`,
`_check_variants`, `_model_settings`, `_run_ensemble_`, `_FinalSummary`, `_panel_answer`,
`_member_reply_row`, `_member_summary_row`, `ensemble_order`, `ensemble_experiment`,
`answering_calls`, `summarization_with`, `synthesis_seconds`. Each is found today only in
`benchmark.py`, `test_benchmark.py` and, for `synthesis_seconds`, the README.

**Rationale.** FR-013. An ensemble variant needs two or more local models, and one remains. The
spec's Clarifications chose removal over code no experiment can run.

**Alternatives considered.** *Revert `benchmark.py` to its state before `2a6c24d`*: later fixes
changed the single variants' runs (the judge built first, every installed package recorded, the
failed rows' tokens), and FR-013 keeps them as they are on `main`. So the removal takes out the
ensemble's parts, and leaves the rest as it is.

## R7. The benchmark: what stays

**Decision.** What the ensemble's feature added that the single variants also use stays as it is
on `main`, so an experiment without an ensemble variant runs as before and records the same
fields, but the variants' `ensemble: null` (FR-013, `data-model.md`):
- **The caches.** `_replies()` and `_summaries()` compute a model's replies or summaries once per
  configuration (`_settings_key`). Two variants with the same configuration share them, as on
  `main`. Their docstrings lose "or an ensemble it is a member of".
- **The failure tokens** (`_Failed`, `_Failed.of`, `_spent`). A failed single row keeps the tokens
  it spent, its reply check's included (FR-031 of `specs/013`). The comments that say "as an
  ensemble's member counts them" say instead why: the provider billed them.
- **`_SEED`.** The answers' and the judges' seed predates the ensemble, and stays.
- **The summaries' path.** A single variant's summary is written through
  `ChapterSummarizer.write()` with a run of its own, as on `main`.

Four tests in the ensemble's block also check the single variants, and stay, rewritten without a
panel:
- `test_a_failed_single_row_has_its_token_fields` (line 1246), as it is;
- from `test_a_reply_that_came_back_without_text_keeps_its_tokens_…` (line 1276) and
  `test_a_failed_summary_keeps_the_tokens_its_steps_spent_…` (line 1306), the single row's half,
  as two tests of a single variant;
- `test_a_single_variants_results_hold_nothing_of_the_ensemble` (line 1153) becomes a test that a
  single variant's result holds exactly `main`'s keys, but one: no `shared`, no `ensemble_order`,
  the rows' fields of today, and a variant recorded under `experiment` with `name` and
  `overrides` only, where `main` also wrote `ensemble: null`;
- `test_a_list_of_mappings_is_written_as_json_…` (line 1162) keeps its half on a list of names,
  joined.

**Rationale.** FR-013's "what doesn't move" and SC-003. The caches are a single variant's
behavior today: removing them would make two identical variants run twice, which `main` doesn't
do.

**Alternatives considered.** *Remove the caches as the ensemble's*: that changes what a
single-variant experiment does, so FR-013 rules it out.

## R8. The refusals

**Decision.** No refusal is written for this feature. Each comes from a check that exists:

| What | Where it stops | What it says |
| ---- | -------------- | ------------ |
| `llm.model` set to a removed model | `load_settings()`, at the start of the app and of every command | `llm_profiles has no entry for llm.model 'gemma4:12b'`, through `ConfigurationError`, as `error: …` |
| An experiment variant naming a removed model | `BenchmarkRunner.run()` → `_describe_environment()` → `apply_overrides()`, before any result folder, workspace or call to Ollama | the same sentence, through Pydantic's `ValidationError`, which the command doesn't catch (below) |
| An experiment whose variant sets `ensemble` | `load_experiment()`, since `VariantConfig` forbids unknown fields | `Invalid experiment …: … variants.0.ensemble Extra inputs are not permitted`, as `error: …` |

The second is how a cloud model's variant is refused today
(`test_a_variant_naming_a_cloud_model_is_refused_before_the_run_starts`). The command
doesn't catch a `ValidationError`, so the refusal prints as a traceback whose last line names the
model. That is `main`'s behavior for any model without a profile, which FR-002 keeps. Turning it
into an `error:` line is a separate change, recorded as `iss-684`.

`_check_variants()` goes with the ensemble (R6). Its first rule also refused a cloud model, but
only inside an ensemble block: a single variant was always refused by `apply_overrides()`.

**When each happens.** `book-rag benchmark` builds the runner first, which reads the dataset. It
then loads the experiment, which refuses an `ensemble` field. Last, `run()` checks the books and
describes the environment, which refuses a model without a profile. All three come before any
result folder, workspace or model call.

**What a test matches.** For the `ensemble` refusal, the field's name, `ensemble`. For the
others, the application's own sentence, `llm_profiles has no entry for llm.model '<name>'`.
Pydantic's wording around them isn't matched.

**Rationale.** FR-002 asks for the refusal "as any local model without a profile is today", and
FR-013 for the `ensemble` field to be refused "as any unknown field is". Unit tests prove both with
made-up names (`fake-local:1b`, and an `ensemble` block in a variant), and quickstart § 6 shows
them on the stack with the real names (SC-005).

**Alternatives considered.** *A message for a removed model, naming the release that removed it*:
it would name the removed models in the code, which FR-007 rules out, and the missing-profile
message already says what to do.

## R9. The host's experiments and their record

**Decision.**
- **On the host.** `benchmarks/experiments/generation.yaml`, `summarization.yaml` and
  `performance.yaml` keep only their `gpt-oss:20b` variants, as they are, names included:
  `gpt_oss_20b` in the first two, and `gpt_oss_20b_8k` and `gpt_oss_20b_16k` in the third. Each
  `description` stops saying "the candidate LLMs": the first two measure `gpt-oss:20b` against the
  dataset, and the third measures it at two windows. `default_llm_generation.yaml` and
  `default_llm_summarization.yaml` are deleted. The host's three files match `c7bb785`'s today,
  so the edit starts from that commit.
- **The record.** The host's files are edited first. The three are then copied to
  `specs/014-one-local-llm/benchmarks/experiments/`, and the two copies stay identical
  (quickstart § 4).
- **The restore steps** in the README (Benchmarks) and in `docs/benchmark-results.md`
  (Reproducing) become:

  ```bash
  git archive c7bb785 benchmarks/experiments | tar -x           # the experiments
  rm benchmarks/experiments/extraction.yaml                     # a kind that no longer exists
  rm benchmarks/experiments/default_llm_*.yaml                  # a comparison that no longer exists
  cp -r specs/005-markdown-only/benchmarks/. benchmarks/        # the dataset, and markdown_books.yaml
  cp -r specs/007-retrieval-rows/benchmarks/. benchmarks/       # no_reranking.yaml
  cp -r specs/014-one-local-llm/benchmarks/. benchmarks/        # generation, summarization, performance
  ```

  The line that copied `specs/013-llm-ensemble/benchmarks/` goes, since the benchmark refuses its
  two experiments.
- **The result folders** stay, all of them (FR-012).

Quickstart § 7 runs these steps into an empty folder and loads every experiment they restore.

**Rationale.** FR-011, as the spec's Clarifications settled it. `specs/005` and `specs/007` set
the pattern: an experiment's last version lives with the feature that last changed it.

**Alternatives considered.** *Delete the removed variants after restoring `c7bb785`, with `sed`
or `yq` in the README*: a YAML edit in a shell step is fragile, and it would leave the recorded
experiments out of the repository's history.

## R10. The constitution's pointer

**Decision.** The constitution's Development Workflow, under "The benchmark dataset and
experiments", says "The other experiments' last versions are at `c7bb785`." It is amended to name
this record, as it names `specs/005` and `specs/007`:

> … `no_reranking`'s is in `specs/007-retrieval-rows/benchmarks/`, and `generation`'s,
> `summarization`'s and `performance`'s are in `specs/014-one-local-llm/benchmarks/`. The other
> experiments' last versions are at `c7bb785`.

This is a PATCH, 3.1.0 to 3.1.1: it rewords a pointer and requires nothing new. Its version line
and amendment date change with it.
- **Who runs it.** The owner, on this branch, with `/speckit-constitution`, whose input is the
  sentence above. The constitution skill is one the owner starts (`AGENTS.md`), so the tasks hold
  a step for it, which the agent doesn't run.
- **When.** Before the pull request opens. The feature isn't done until it has run.
- **Afterwards.** Its Sync Impact Report is removed before the commit (Governance).

**Rationale.** FR-011. The constitution is where an agent looks for the experiments, and it would
point at a commit whose three experiments the benchmark refuses.

**Alternatives considered.** *Leave the constitution as it is*: rejected in the spec's
Clarifications.

## R11. The README

**Decision.** Each passage that names a removed model, or describes what goes, changes:

| Where | Change |
| ----- | ------ |
| Answers, the reply check (line 398) | "It is on for the Claude models (see Cloud models)", without the local models' timing |
| Summaries (line 440) | "asked to translate them, a local model kept the English ones" |
| Cloud models, Google (line 523) | "and some of Google's open models refuse": what the profile's thinking level does to a model that takes none |
| Cloud models, tokenizers (line 612) | "Google's tokenizer, a SentencePiece vocabulary, isn't shipped" |
| Ensembles, "Measured" (lines 751–764) | goes, with the paragraph after it on tokens and the cloud panel. A sentence says that no ensemble is measured: benchmarks run local models only, and one local LLM can't form a panel |
| Benchmarks (lines 769–790) | the restore steps of R9; `specs/013` no longer listed; `pull-models --all`'s comment, "every candidate model, about 40 GB", gives the size of `gpt-oss:20b` and the two embedding models, read on the stack with `ollama list` after the pull (quickstart § 5) |
| Benchmarks, the experiments' table (lines 807–811) | `generation` and `summarization` measure `gpt-oss:20b`, and `performance` measures it at 8K and 16K, instead of "the four LLMs" |
| Benchmarks, the ensemble experiments (lines 813–828) | goes |

Elsewhere, "candidate" stays where it means any model an experiment compares, such as the
judge's line (892).

**Rationale.** FR-014, and Principle VIII: the README says how the system works, and it would
describe a benchmark that no longer exists.

**Alternatives considered.** *Keep the ensemble's measurement as history in the README*: that is
`docs/benchmark-results.md`'s role, and FR-016 deletes it there too, pointing to the tag (R13).

## R12. `docs/decisions.md`

**Decision.**
- **Deleted.**
  - **Generation**: "The default LLM is chosen by a rule fixed before its runs" (lines 375–415),
    with its conditions.
  - **Ensembles**:
    - "Benchmarks measure local ensembles only" (868–886);
    - "A retrieval or performance experiment refuses an ensemble variant" (957–959);
    - "The benchmark counts the reply check" (968–972);
    - "An ensemble row's time is its synthesis's" (1062–1065).
- **Reworded without the models.** Each keeps its lesson:
  - "Summaries name their language" (257–260);
  - "The no-evidence marker is matched with any dash" (296–302);
  - "The marker rule keeps its wording" (304–321);
  - "Some models read their replies again for an abstention" (323–373). It is on for the
    Anthropic profile. Its proof's findings stay, worded for "the two local models it was first
    proved on":
    - a verdict on a partial answer depended on how the model was loaded;
    - a model reads its own replies best;
    - the benchmark's abstention quality didn't move.

    A sentence says the proof went with those models, and where it is recorded:
    `.specify/bugs/unmarked-abstentions`, and the tag.
  - "The benchmark counts what a failure spent" (1033–1040), kept for single variants;
  - the Evaluation entry on the removed tests (1251–1253), which loses "and that the default LLM's
    confirmation kept the variants and the judge".
- **Added.** A section, "Removed: gemma4 and the qwen LLMs (v0.14.0)", after the quiz's, in its
  form. It names the three models and the benchmark's ensemble variants, the owner's decision of
  2026-12-10, and what went: the profiles, the devtool, the reply check's proof, the ensemble
  variants. It says what stayed and why: the five lessons of FR-008, and the ensemble in the
  application, which runs on cloud members. It says where the deleted decisions and runs can be
  read:
  - `specs/002-gemma4-default-llm`;
  - `specs/013-llm-ensemble`;
  - `.specify/bugs/unmarked-abstentions`;
  - the tag `v0.13.7`, the last release with the models, as checked before the merge (FR-018).

  It is the only place outside `specs/` and `.specify/` that names the models, and the only place
  that cites a path containing their names (SC-001).

**Rationale.** FR-015, with the spec's Clarifications. The quiz's removal set the form: delete
what explains only what went, keep what still explains code, and record the removal with its
pointers.

**Alternatives considered.** *Shorten the deleted entries instead of deleting them*: the quiz's
removal deleted rather than shortened, and the reasoning stays in the specs.

## R13. `docs/benchmark-results.md`

**Decision.**
- **Deleted whole**, as FR-016 lists them:
  - Generation (150–187), Summarization (188–222), Performance (223–248);
  - Default LLM (249–343);
  - The marker rule, reworded (344–375);
  - The abstention check (376–401);
  - Ensembles (606–739).
- **Reworded.**
  - **The opening** (1–22): the dates, the experiments' sources (R9) and the commits. The deleted
    runs' commits and quantizations go, and it says "Models ran at the quantizations Ollama
    serves: MXFP4 for gpt-oss:20b".
  - **How far to trust these numbers** (23–40).
  - **The quiz** (402–467), where it compares the removed models.
  - **Recommendations** (740–763).
  - **Changes these benchmarks led to** (793–826).
  - **Reproducing** (827–end): the restore steps of R9, without the devtool's commands.
- **The deletion is recorded.** One line, in the opening, says that the runs comparing
  `gpt-oss:20b` with other local LLMs, and the local ensemble's, were deleted with those models in
  v0.14.0, and can be read at the tag `v0.13.7` (`docs/decisions.md`, Removed). It names no
  model.

A sentence of a kept section that compares with a removed model goes. What holds for the rest
stays.

**Rationale.** FR-016, as the spec's Clarifications chose.

**Alternatives considered.** *Keep `gpt-oss:20b`'s rows of the deleted runs*: rejected in the
spec's Clarifications.

## R14. Proving the prompts, the index and the catalog unchanged

**Decision.** Three checks, before the pull request:
1. **The diff.** In `git diff main...HEAD`:
   - `app/generation/prompts.py` changes only comment lines;
   - `question_answering.py`, `ensemble_answers.py` and `ensemble_summaries.py` change only
     comments and docstrings;
   - `summarization.py`, `citations.py`, `summary_metrics.py` and `ragas_llm.py` aren't in it.
   - `config/models.yaml` loses only the three profiles and rewords two comments.
2. **The prompts (SC-002).** A throwaway script builds every prompt from fixed inputs, an English
   and a Portuguese question and passage, as `specs/006`'s did:
   - `question_answering_messages` and `abstention_check_messages`, with no language and a named
     one;
   - `synthesis_messages`, with two answers, one an abstention, and
     `summary_synthesis_messages`, with two summaries, with and without the chapter;
   - `map_messages`, `collapse_messages`, `final_summary_messages` and `verification_messages`,
     for each summary type in `config/generation.yaml`, in the book's language and in a named one;
   - the summary judge's two prompts in `summary_metrics.py`, formatted with fixed values.

   It prints one SHA-256 per prompt, on a `git worktree` of `main` and on the branch, with the
   same `.venv`, and the outputs are identical. It stays in the session's scratchpad. Its result
   is recorded in the spec, under "Results of the implementation": the number of prompts compared,
   and whether every hash matched.

   RAGAS's judges aren't in the list: the package writes their prompts, and neither its version
   nor its adapter, `app/evaluation/ragas_llm.py`, changes.
3. **The index and the catalog (SC-006).** The same script prints the fingerprint's inputs from
   `load_settings()`: the embedding model, its profile, the chunking settings and
   `METADATA_SCHEMA_VERSION`. They match on both trees. The weights' digest, the fingerprint's
   other input, comes from Ollama, which this feature doesn't touch. `git diff main...HEAD
   --name-only` lists only:
   - the files in `plan.md`'s Project Structure;
   - the records and this spec's folder;
   - the constitution, whose diff is its amendment: the pointer, the version and the date.

   None of them is `app/services/index_service.py`, `app/storage/catalog.py`, the embedding
   providers or `config/ingestion.yaml`. The result is recorded with SC-002's.

**Rationale.** SC-002 and SC-006. `models.yaml` holds the embedding profiles, which are inputs of
the fingerprint, so the diff alone isn't enough there: the dump shows the parsed profiles are
equal.

**Alternatives considered.** *Golden-file tests of the prompts*: they would fail on every prompt
change, which the benchmark is meant to judge, as `specs/006` found.

## R15. The tests on the stack

**Decision.**
- **`make test`** runs everything in `tests/unit`, with R4's and R7's changes.
- **`make test-integration`** runs on `gpt-oss:20b`, `qwen3-embedding:0.6b` and
  `Qwen3-Reranker-0.6B`, after `make up` and `make pull-models`, without the proof. The cloud
  tests run when their keys are in `.env`, and are skipped otherwise.
- **Real models (Principle V).** No prompt, parser or judge changes (R14), so no benchmark run is
  needed.

The stack has no containers today. `make up` builds this branch's image, which empties the
library: there is nothing in it to lose (Principle II).

**Rationale.** SC-003, SC-004 and SC-005.

**Alternatives considered.** *A generation benchmark run to show nothing moved*: the prompts and
the code of a single variant don't change, which R14 proves, so a run would measure only the
judge's noise.

## R16. The release

**Decision.**
- **The title** is `feat: remove gemma4 and the qwen LLMs, keeping gpt-oss:20b`, 58 characters,
  without `!`.
- **The commits.** None on the branch has `!` or a `BREAKING CHANGE` footer.
- **The version.** The records say v0.14.0.
- **Before the merge.** `git tag --sort=-v:refname | head -1` is checked. If it isn't `v0.13.7`,
  both the release and the tag of the last release with the models are corrected first, in
  `docs/decisions.md` and `docs/benchmark-results.md`.

The title names the removed models. The squash commit's title is the release note, which should
say what went, and the pull request and the commits are history outside the tracked files, as
`specs/` is (FR-018).

**Rationale.** FR-018, and the precedent of `specs/006-remove-chapter-quiz`, a `feat:` that
removed a feature. The owner is the only user.

**Alternatives considered.**
- *`feat!:`*: a configuration that names a removed model stops at startup, which is a break for
  that configuration. But the repository's configuration has named `gpt-oss:20b` since its first
  commit, so only a copy changed by hand is affected, as with the quiz's `generation.quiz`
  section.
- *A title without the removed models, `feat: keep gpt-oss:20b as the only local LLM`*: the
  release note wouldn't say what went. The owner chose to name them (checklist CHK020).

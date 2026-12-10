---

description: "Task list for removing gemma4 and the qwen LLMs"
---

# Tasks: One local LLM

**Input**: Design documents from `specs/014-one-local-llm/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md),
[checklists/removal-and-records.md](checklists/removal-and-records.md)

**Tests**: Included. The constitution's Development Workflow asks for automated tests of every
significant component. FR-005 asks that what the tests checked with a removed model stays
checked, and research R4, R7 and R8 list the tests rewritten, kept and added. Two kinds of test
task:
- **Coverage tests** (Phase 2) check behaviors that stay, but that are tested today only through a
  removed model's profile or through the ensemble's tests. They pass on `main`'s code and keep
  passing.
- **New-behavior tests** (in each story) check what changes: the `ensemble` field refused, a
  result without it, `pull-models --all` without the removed LLMs. They are written first, and
  fail until their story's implementation.

**Organization**: By user story, in the order the code allows, which isn't the priority order:
- **US3** (P3) comes first. The benchmark's ensemble tests and the devtool's tests read the removed
  models' profiles, so they must go before the profiles do. US3 is complete on its own: the
  benchmark without ensemble variants, the devtool gone, and the host's experiments with one LLM.
  Its scenario 2 with a real removed name needs US1's profiles gone, and is shown on the stack
  (T032). Its unit tests use made-up names.
- **US1** (P1) removes the three profiles. After it, the application has one local LLM, which is
  what the owner asked for.
- **US2** (P2) removes the names left: comments, the guard test, the reply check's proof, and the
  records.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, and no dependency on an unfinished task.
- **[Story]**: the user story the task belongs to (US1 to US3).

## Path Conventions

A single Python project, with `app/`, `config/`, `devtools/` and `tests/` at the repository root
(plan.md, Project Structure). Line numbers are `main`'s at `2ff223b`, for orientation: names
decide.

- **In the Bash tool**, run
  `export ASDF_DATA_DIR="$HOME/.asdf" PATH="$HOME/.asdf/shims:$HOME/.asdf:$PATH"` before `make` or
  `uv`.
- **`$SCRATCH`** is the session's scratchpad. The comparison script and its outputs stay there,
  out of the repository (research R14).
- **`fake-local:1b`** is the local model made up for the tests (research R4). With a profile, it
  is given one in full in a variant's overrides or a copy of the settings, since the real
  configuration has none to merge into. Without one, it is a model without a profile.
- **`make up` recreates the containers**, which deletes what they hold: the library, the vectors
  and the models. The stack has no containers today (principle II, research R15). Only T031 runs
  it, and only T034 runs `make down`.
- **The host's `benchmarks/`** is ignored by git. Only T011 changes anything there, and no task
  deletes a result folder (FR-012).
- **Commits** happen only when the owner asks. Their messages use `feat:`, `test:`, `refactor:`
  or `docs:`, never `!` and never a `BREAKING CHANGE` footer (FR-018).

---

## Phase 1: Setup

**Purpose**: A known starting point, and `main`'s side of SC-002's and SC-006's comparison, taken
from `main`'s code before anything changes.

- [X] T001 Check the starting point. The branch is `feat/remove-gemma-qwen`, at `main`'s
  `2ff223b`. `git status --short` lists only `specs/014-one-local-llm/`, untracked, and `uv.lock`
  is `main`'s. With asdf's paths, `make lint-check` and `make test` pass. Note the number of unit
  tests, for the results (T035).
- [X] T002 Write the throwaway script `$SCRATCH/same_as_main.py`, outside the repository
  (research R14, quickstart § 3). It reads the settings with `load_settings(Path("config"))` from
  the tree it runs in, labels each line with what it hashed, and prints, one per line:
  - `app.__file__`, so the output shows which tree it loaded;
  - one SHA-256 per prompt of `app/generation/prompts.py`, built from fixed inputs: an English and
    a Portuguese question, and two `Chunk`s with a chapter and a section:
    - `question_answering_messages` with `language=None` and with `"Portuguese"`, and
      `abstention_check_messages` with a fixed reply;
    - `synthesis_messages`, with two answers, one of them an abstention;
    - `summary_synthesis_messages`, with two summaries, with the chapter and without it;
    - `map_messages`, `collapse_messages`, `final_summary_messages` and `verification_messages`,
      for each summary type in `config/generation.yaml`, with the book's language and with a
      named one;
  - the SHA-256 of `_COVERAGE_PROMPT` and `_RATING_PROMPT` from
    `app/evaluation/summary_metrics.py`, formatted with fixed values;
  - the fingerprint's inputs (SC-006): `settings.embedding` and its profile from
    `settings.embedding_profiles`, `settings.chunking`, each as JSON with sorted keys, and
    `METADATA_SCHEMA_VERSION` from `app/services/index_service.py`.

  Each builder's arguments are read from its signature on `main`. The script calls nothing that
  this feature changes the signature of.
- [X] T003 Run T002's script on `main`'s code and keep its output. From the repository's root:
  `REPO="$PWD"`, `git worktree add "$SCRATCH/main-tree" "$(git merge-base main HEAD)"`, then
  `cd "$SCRATCH/main-tree" && PYTHONPATH="$SCRATCH/main-tree" "$REPO/.venv/bin/python" "$SCRATCH/same_as_main.py" > "$SCRATCH/main.txt"`.
  `PYTHONPATH` puts the worktree's `app` ahead of the editable install. Check that the first line
  names the worktree, then go back to `$REPO` and `git worktree remove "$SCRATCH/main-tree"`.

**Checkpoint**: `$SCRATCH/main.txt` holds `main`'s hashes and fingerprint inputs.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The tests that stay stop depending on a removed model's profile, and what the single
variants share with the ensemble gets tests of its own (research R4, R7). Every story removes
something these tests relied on: US3 the ensemble's tests, US1 the profiles. Each task passes on
`main`'s code.

**⚠️ CRITICAL**: No story starts until this phase is done.

- [X] T004 [P] In `tests/unit/test_llm_provider.py`, rewrite
  `test_the_factory_builds_a_named_model_from_its_own_profile` (lines 210–221) with `fake-local:1b`
  and a made-up profile, added to a copy of the settings next to the `llm.model` that
  `with_llm_model` changes. The profile has `reasoning: false` and the tiktoken `o200k_base`
  tokenizer, which both differ from `gpt-oss:20b`'s (data-model.md, `LLMProfile.reasoning` and
  `LLMProfile.tokenizer`). The assertions stay: the reasoning sent is `False` and the counter's
  name is `o200k_base`. The comments say "the made-up profile's", not gemma4's.
  `test_a_model_without_a_profile_is_refused` doesn't change.
- [X] T005 In `tests/unit/test_benchmark.py`, give the tests that stay a made-up local model
  (research R4). Near the top, add the overrides of `fake-local:1b` with its whole profile, as
  T004's: `{"llm": {"model": "fake-local:1b"}, "llm_profiles": {"fake-local:1b": {...}}}`, with a
  comment that says why the profile is whole. Then use it, in place of `gemma4:12b`, in:
  - `test_variants_that_index_the_same_way_share_a_workspace` (line 85);
  - `experiment_of` (line 560), and so every test that calls it;
  - the tests that read `models["gemma4:12b"]` or name it (lines 594, 700, 712–713, 729, 764).
    The test at 712–713 sets `check_abstentions: True` in its own copy of the made-up profile
    (data-model.md, `LLMProfile.check_abstentions`), since nothing in the real configuration
    turns it on for a local model.

  Leave the ensemble's block (lines 941–1321) and `ensemble_experiment`'s call at line 674 as they
  are: US3 removes them. `make test` passes.
- [X] T006 In `tests/unit/test_benchmark.py`, after T005, add the coverage tests that the ensemble's
  block holds today, as tests of single variants (research R7, R8):
  - **Computed once per configuration.** A generation experiment with two variants, different
    names and the same overrides: the model answers each question once, and both rows have the
    answer. The same for a summarization experiment: each chapter is summarized once, for both
    variants.
  - **A reply that came back without text** keeps its tokens in a single row: failed, with the
    prompt and completion tokens the provider billed (the single half of
    `test_a_reply_that_came_back_without_text_keeps_its_tokens_…`, line 1276). Move
    `without_text()` above the ensemble's block, since this test uses it.
  - **A failed summary** keeps the tokens its steps spent, in a single row (the single half of
    `test_a_failed_summary_keeps_the_tokens_its_steps_spent_…`, line 1306).
  - **A failed single row has its token fields.** Move
    `test_a_failed_single_row_has_its_token_fields` (line 1246), which tests a single variant, out
    of the ensemble's block as it is, but for T005's made-up model in place of `gemma4:12b`.
  - **A local model without a profile.** A generation variant naming `fake-local:1b`, without a
    profile, is refused with `ValueError` matching
    `llm_profiles has no entry for llm.model 'fake-local:1b'`. No library is opened, no model is
    created, and the runner's results folder holds nothing: the same checks as
    `test_a_variant_naming_a_cloud_model_is_refused_before_the_run_starts`, and the folder's
    (contracts/benchmark.md, Refusals).

  Each passes on `main`'s code.

**Checkpoint**: `make lint-check` and `make test` pass, and no test outside the ensemble's block
and the devtool's tests reads a removed model's profile.

---

## Phase 3: User Story 3 - Benchmarks with one local LLM (Priority: P3)

**Goal**: The benchmark has no ensemble variants, and refuses a file that asks for one. A single
variant runs and records as on `main`, but the variants' `ensemble: null`. The devtool and its two
experiments are gone, and the host's three experiments have only `gpt-oss:20b`'s variants,
recorded in this spec's folder.

**Independent Test**: `make test`. The quickstart § 7 check on the host's experiments, and on a
restore into an empty folder, accepts every one and lists only `gpt-oss:20b`'s variants among the
LLM experiments.

### Tests for User Story 3

> Write these first: T007's first two tests fail until T010. The third keeps assertions that pass
> on `main`.

- [X] T007 [US3] In `tests/unit/test_benchmark.py`, the new-behavior tests (research R7, R8):
  - **The `ensemble` field is refused.** `Experiment.model_validate` with a variant that sets
    `ensemble` raises a `ValueError` that names the field. The block is one that `main` accepts
    when it loads an experiment, such as `{"members": ["a", "b"], "synthesizer": "c"}`, so that
    the test fails on `main`: `main` refuses a malformed block too, naming `ensemble`. `load_experiment` on such a file,
    written to `tmp_path`, raises `ConfigurationError` naming `ensemble`. Match the field's name
    only, not Pydantic's wording (contracts/benchmark.md, What a test matches;
    data-model.md, `VariantConfig.ensemble`).
  - **A single variant's result holds `main`'s keys, but one.** Rewrite
    `test_a_single_variants_results_hold_nothing_of_the_ensemble` (line 1153): the top-level keys
    are exactly those data-model.md lists for a benchmark result, without `shared`; `environment`
    has no `ensemble_order`; and each variant under `experiment` has exactly `name` and
    `overrides` (data-model.md, Benchmark result: `experiment`, `shared`,
    `environment.ensemble_order`). Read the top-level keys a generation run writes on `main`
    before writing the set.
  - **A list is joined.** Rewrite
    `test_a_list_of_mappings_is_written_as_json_and_a_list_of_names_is_joined` (line 1162) to
    keep its half on lists of names: `_cell(["a", "b"]) == "a; b"` and `_cell([]) == ""`
    (data-model.md, `rows.csv`).

  Move the three tests out of the ensemble's block, so that T008 leaves them.
- [X] T008 [US3] In `tests/unit/test_benchmark.py`, after T006 and T007, delete the ensemble's tests
  and helpers (research R6):
  - from `PANEL` (line 941) to the end of the file: `PANEL`, `ensemble_experiment`,
    `answering_calls`, `drawn`, `summarization_with`, and every test there. `VERDICT` goes too,
    unless T006's summarization tests use it as their judge's reply: then it moves above the
    block with them;
  - the `ensemble` parametrization of
    `test_a_generation_run_whose_judge_cant_be_built_stops_before_any_model_answers`
    (lines 668–680), which keeps its single case and loses the parameter;
  - the imports left unused, as `make lint` finds them.

  Check before each deletion that T006 and T007 moved what they use. Then `make test` fails only
  on T007's tests.

### Implementation for User Story 3

- [X] T009 [P] [US3] Delete `devtools/default_llm.py` and `tests/unit/test_default_llm_devtool.py`
  with `git rm` (FR-004, research R1). `git grep -n default_llm -- . ':!specs' ':!.specify'` then
  finds lines only in `README.md` and `docs/`, which US2 rewrites. `make test` still collects.
- [X] T010 [US3] In `app/evaluation/benchmark.py`, remove the ensemble variants' parts, as research
  R6's table lists them, and keep what R7 lists (FR-013):
  - **Goes**: `EnsembleVariant` and `VariantConfig.ensemble` with its comment (data-model.md,
    `VariantConfig.ensemble`); `_check_variants` and its call in `run()`; `_model_settings` and
    `_shared`; the ensemble branches of `_run_generation` and `_run_summarization`, with `shared`;
    `_run_ensemble_generation`, `_synthesis` and `_run_ensemble_summarization`; the `shared` entry
    in `_write` and, in `_describe_environment`, the members and synthesizer among the models and
    `ensemble_order` (data-model.md, Benchmark result: `shared`, `environment.ensemble_order`);
    `_Final`, `_FinalSummary`, `_panel_answer`, `_member_reply_row`, `_member_summary_row` and
    `_total`; `_Answered.seconds`; `_cell`'s branch for a list of mappings (data-model.md,
    `rows.csv`); and the imports left unused.
  - **Stays**: `_replies()` and `_summaries()` with their per-configuration caches, whose
    docstrings lose "or an ensemble it is a member of"; `_Failed`, `_Failed.of` and `_spent`,
    whose comments say the tokens are kept because the provider billed them; `_SEED`; and the
    validation of a variant's overrides by `apply_overrides()`, unchanged (data-model.md,
    `VariantConfig.overrides`).

  Run `make lint` to drop the unused imports, then `make lint-check` and `make test`: T007's
  tests now pass, with the rest.
- [X] T011 [US3] On the host, outside git, edit the experiments (FR-011, research R9,
  contracts/benchmark.md, The host's files):
  - **`benchmarks/experiments/generation.yaml` and `summarization.yaml`** keep only the
    `gpt_oss_20b` variant, and **`performance.yaml`** only `gpt_oss_20b_8k` and
    `gpt_oss_20b_16k`. Each kept variant stays as it is, its name included (data-model.md,
    `VariantConfig.name`). Every other key of each file doesn't change.
  - **Each `description`** stops comparing "the candidate LLMs": the first two measure
    `gpt-oss:20b` against the dataset, and `performance` measures it at the 8K and 16K windows.
  - **Delete** `benchmarks/experiments/default_llm_generation.yaml` and
    `default_llm_summarization.yaml`. Their last versions stay at `c7bb785`.
  - **Leave** every other experiment and everything in `benchmarks/results/` as it is (FR-012).
- [X] T012 [US3] Copy the three edited files to `specs/014-one-local-llm/benchmarks/experiments/`,
  after T011, and check that each is identical to the host's with `diff` (quickstart § 4).
- [X] T013 [US3] Checkpoint. `make lint-check` and `make test` pass. Quickstart § 4 holds, and
  § 7's check accepts every file in the host's `benchmarks/experiments/` and every file a restore
  into an empty folder gives, with only `gpt-oss:20b`'s variants in `generation`,
  `summarization` and `performance`. Until US1, the removed profiles still exist, so the check
  can't yet refuse their variants: what it shows here is the list of variants. T017 runs it again
  once the profiles are gone.

**Checkpoint**: The benchmark is complete without ensemble variants, and the host's experiments
have one LLM.

---

## Phase 4: User Story 1 - The application with one local LLM (Priority: P1) 🎯 MVP

**Goal**: `config/models.yaml` has one local LLM profile, `gpt-oss:20b`'s. A configuration that
names a removed model stops at startup, and `pull-models --all` pulls no other LLM.

**Independent Test**: `make test`. A copy of `config/` that sets `llm.model: gemma4:12b`, read
through `CONFIG_DIR`, stops `book-rag doctor` with an `error:` line that names the model. The
stack's half is T031.

### Tests for User Story 1

- [X] T014 [P] [US1] In `tests/unit/test_config.py`, add a test that a configured `llm.model`
  without a profile stops `load_settings`, with a `ConfigurationError` matching
  `llm_profiles has no entry for llm.model 'fake-local:1b'` (FR-002, research R8). Use
  `edit_config`, as `test_embedding_model_needs_a_profile` does. It passes before and after T016:
  the rule exists, and nothing tested it with a local model.
- [X] T015 [P] [US1] In `tests/unit/test_commands.py`, add a test that `pull-models --all`, with
  the shipped configuration, pulls exactly `gpt-oss:20b`, `qwen3-embedding:0.6b` and `bge-m3`,
  then readies the reranker (FR-003, contracts/configuration.md, `pull-models`). Build it on the
  `pull` helper (line 205) with `all=True`, and check that the `container` fixture's settings are
  the shipped ones. It fails until T016.

### Implementation for User Story 1

- [X] T016 [US1] In `config/models.yaml`, delete the profiles of `gemma4:12b`, `qwen3.5:9b` and
  `qwen3:14b`, with their comments (lines 55–85; FR-001, research R2,
  contracts/configuration.md). `llm.model`, `gpt-oss:20b`'s profile with its comment on
  `reasoning`, the embedding profiles, the reranker and the cloud profiles don't change
  (data-model.md, LLM profile: `LLMProfile.tokenizer`, `LLMProfile.reasoning`,
  `LLMProfile.check_abstentions`; Cloud profiles: Anthropic's `check_abstentions: true`). The
  Gemini profile's comment is T023's.
- [X] T017 [US1] Checkpoint. `make lint-check` and `make test` pass, T015 included. Then the refusal,
  without the stack: `cp -r config "$SCRATCH/c"`, set `llm.model: gemma4:12b` in
  `$SCRATCH/c/models.yaml`, and `CONFIG_DIR="$SCRATCH/c" uv run book-rag doctor` stops with
  `error: Invalid configuration in …: … llm_profiles has no entry for llm.model 'gemma4:12b'`
  (contracts/configuration.md). Delete `$SCRATCH/c`. Last, quickstart § 7's check again, now that
  the removed profiles are gone: it accepts every file in the host's `benchmarks/experiments/`
  and every file a fresh restore into an empty folder gives (US3, scenarios 1 and 6).

**Checkpoint**: The application has one local LLM. This is the MVP: the owner's request holds,
though names remain in comments, tests and records.

---

## Phase 5: User Story 2 - Nothing left of them in the live files (Priority: P2)

**Goal**: No live file names the removed models, except `docs/decisions.md`'s removal entry. Each
comment keeps its reason without the name, the reply check's proof is gone, and the records
describe one local LLM.

**Independent Test**: Quickstart § 2's searches find only what SC-001 allows. `make test` passes.
The README's sections on the reply check, summaries, ensembles and benchmarks read right
(quickstart § 9).

### Tests for User Story 2

- [X] T018 [P] [US2] In `tests/unit/test_provider_kinds.py`, the guard test
  `test_the_ensemble_its_tabs_and_its_commands_name_no_provider_and_no_model` (line 250) loses
  `"gemma"` from its names and keeps `"qwen"`, which still names the embedding model and the
  reranker (FR-005, research R4). It passes.
- [X] T019 [P] [US2] Reword the tests' comments that name a removed model, keeping their reason
  (FR-007, research R3):
  - `tests/unit/test_question_answering.py:208`: "a local model wrote [NO-EVIDÊNCIA] in a
    Portuguese answer, …";
  - `tests/unit/test_summarization.py:547`: "asked to translate them, a local model didn't";
  - `tests/unit/test_summarization.py:560`: "gpt-oss and another local model summarized
    Portuguese chapters in English".

### Implementation for User Story 2

- [X] T020 [P] [US2] In `app/generation/prompts.py`, reword the two comments (lines 44–47 and
  153–154) as research R3's table says. Only comment lines change, and no string (FR-009).
- [X] T021 [P] [US2] In `app/generation/question_answering.py`, reword the comment at lines 70–71
  ("another local model translated the marker itself") and the docstring at 178–179 ("Some
  models sometimes abstain …"), as research R3's table says.
- [X] T022 [P] [US2] Reword two docstrings that describe the benchmark's ensemble (research R3):
  - `synthesize()` in `app/generation/ensemble_answers.py` (lines 229–231) says the integration
    test of the synthesis calls it, `tests/integration/test_ensemble.py`, instead of "as a
    benchmark does". The function stays (FR-013, What stays).
  - `EnsembleSummarizer.synthesis_prompt()` in `app/generation/ensemble_summaries.py`
    (lines 324–325) loses "A benchmark builds its syntheses here too."

  The comment above `_ALL_ABSTAINED` stays.
- [X] T023 [US2] In `config/models.yaml`, after T016, reword the Gemini profile's comment on its
  tokenizer (lines 176–177) without Gemma: Gemini's SentencePiece tokenizer isn't shipped, and
  its open copy needs a Hugging Face login, so `o200k_base` is an approximation that runs low
  (FR-007, research R2). No setting changes.
- [X] T024 [P] [US2] Remove the reply check's proof (FR-006, research R1):
  - in `tests/integration/test_generation.py`, the block from the comment "The abstention check's
    proof" (line 56) to the end: `CHECKED`, `CASES`, the `runtime` fixture, `_KNOWN_MISREADS` and
    `test_the_check_reads_known_replies_as_they_were_labeled`. The imports only it used go:
    `Path`, `yaml`, `ModelNotFoundError`, `apply_overrides`, `Reply` and `check_abstention`. The
    module's docstring keeps "Runs the configured LLM for real.";
  - `git rm tests/integration/abstention_cases.yaml`.

  `make lint-check` passes. `uv run pytest tests/integration --collect-only -q` collects the two
  tests of the configured model, and no test of the proof.
- [X] T025 [US2] Rewrite `README.md` as research R11's table says (FR-014, FR-011's restore steps,
  contracts/records.md, README):
  - the reply check (line 398) is on for the Claude models;
  - Summaries (line 440): "asked to translate them, a local model kept the English ones";
  - Cloud models: Google's models that take no thinking level (line 523), and Google's tokenizer
    (line 612). "What stays local" (line 641) stays as it is;
  - Ensembles: "Measured" (lines 751–764) and the paragraph after it go, and a sentence says that
    no ensemble is measured: benchmarks run local models only, and one local LLM can't form a
    panel. `synthesis_seconds` goes with it;
  - Benchmarks: research R9's restore steps, word for word as contracts/benchmark.md gives them,
    without `specs/013`; `pull-models --all`'s comment gives the size of `gpt-oss:20b`,
    `qwen3-embedding:0.6b` and `bge-m3` together, as Ollama's library lists them (T031 checks it
    on the stack); the experiments' table says `gpt-oss:20b` where it said "the four LLMs"; the
    ensemble experiments (lines 813–828) go.

  Then read the whole README for passages that describe the removed models without naming them,
  such as a count of LLMs or "the candidates", and say what holds with one local LLM. "Candidate"
  stays where it means any model an experiment compares, such as the judge's line (892).
- [X] T026 [US2] Rewrite `docs/decisions.md` as research R12 says (FR-015, contracts/records.md):
  - **Delete** "The default LLM is chosen by a rule fixed before its runs" (lines 375–415), and the
    four entries on the benchmark's ensemble variants (868–886, 957–959, 968–972, 1062–1065).
  - **Reword without the models**, keeping each lesson: "Summaries name their language", "The
    no-evidence marker is matched with any dash", "The marker rule keeps its wording", "Some models
    read their replies again for an abstention" (with its proof's findings, worded for "the two
    local models it was first proved on", and where the proof is recorded), "The benchmark counts
    what a failure spent" (for single variants), and the Evaluation entry on the removed tests
    (1251–1253), which loses "and that the default LLM's confirmation kept the variants and the
    judge". A kept lesson that cited a deleted section, or a path that names a removed model,
    points to the new section instead.
  - **Add** "Removed: gemma4 and the qwen LLMs (v0.14.0)" after "Removed: the chapter quiz
    (v0.6.0)", in its form. It names the three models and the benchmark's ensemble variants, the
    owner's decision of 2026-12-10, what went (the profiles, the devtool `default_llm`, the reply
    check's proof with `abstention_cases`, the ensemble variants), what stayed and why (the five
    lessons of FR-008, and the ensemble in the application on cloud members), and where the rest
    is: `specs/002-gemma4-default-llm`, `specs/013-llm-ensemble`,
    `.specify/bugs/unmarked-abstentions`, and the tag `v0.13.7`.

  Then read the document for passages that describe the removed models without naming them.
- [X] T027 [US2] Rewrite `docs/benchmark-results.md` as research R13 says (FR-016,
  contracts/records.md):
  - **Delete whole**: Generation, Summarization, Performance, Default LLM, The marker rule
    reworded, The abstention check, and Ensembles.
  - **Reword**: the opening (dates, sources, commits, "Models ran at the quantizations Ollama
    serves: MXFP4 for gpt-oss:20b"), How far to trust these numbers, The quiz, Recommendations,
    Changes these benchmarks led to, and Reproducing, with research R9's restore steps and without
    the devtool's commands.
  - **Record the deletion**: one line in the opening, naming no model, says that the runs
    comparing `gpt-oss:20b` with other local LLMs, and the local ensemble's, were deleted with
    those models in v0.14.0, and can be read at the tag `v0.13.7` (`docs/decisions.md`, Removed).

  Then read the document for passages that describe the removed models without naming them.
- [X] T028 [US2] Checkpoint. Quickstart § 2's three searches find only what SC-001 allows, and
  `make lint-check` and `make test` pass. Read `README.md`, `docs/decisions.md` and
  `docs/benchmark-results.md` as quickstart § 9 lists them; the constitution waits for T029.

**Checkpoint**: No live file names the removed models outside the removal entry.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: The constitution's pointer, the comparison with `main`, the checks on the stack, and
the results.

- [X] T029 **The owner's step.** The owner runs `/speckit-constitution` on this branch, with
  research R10's sentence as its input: the experiments' pointer names
  `specs/014-one-local-llm/benchmarks/`, as a PATCH from 3.1.0 to 3.1.1 (FR-011). The agent
  doesn't run it, and reminds the owner of it before the pull request opens: the feature isn't
  done until it has run. Its Sync Impact Report is removed before the commit. Only the pointer's
  sentence, the version line and the amendment date of `.specify/memory/constitution.md` change
  (contracts/records.md, constitution).
- [X] T030 Run T002's script on the branch, with the same `.venv`:
  `PYTHONPATH="$PWD" .venv/bin/python "$SCRATCH/same_as_main.py" > "$SCRATCH/branch.txt"`, then
  `diff "$SCRATCH/main.txt" "$SCRATCH/branch.txt"`. Only the first line, the tree's path, differs
  (SC-002, SC-006). Then quickstart § 3's diffs: `git diff main...HEAD --name-only` lists only
  what SC-006 allows; `prompts.py` changes only comment lines; `models.yaml` loses the three
  profiles and rewords the Gemini comment; `question_answering.py`, `ensemble_answers.py` and
  `ensemble_summaries.py` change only comments and docstrings; and `summarization.py`,
  `citations.py`, `summary_metrics.py` and `ragas_llm.py` aren't in the list (research R14).
- [X] T031 The stack (SC-004, quickstart § 5). `make up` builds this branch's image and creates
  every container; the library, the vectors and the models start empty, since the stack has no
  containers today. Then:
  - `./scripts/pull_models.sh --all` prints `gpt-oss:20b`, `qwen3-embedding:0.6b` and `bge-m3`,
    and no other LLM;
  - `docker compose exec ollama ollama list` gives the sizes: correct the README's
    `pull-models --all` comment (T025) if its total differs;
  - add `benchmarks/books/on-liberty.md`, ask quickstart § 5's question, and see citations that
    resolve to *On Liberty*'s chapters;
  - summarize a chapter with `--save`, and see it saved with its references.
- [X] T032 The refusals on the stack (SC-005, quickstart § 6). `doctor` on a copy of `config/` that
  sets `llm.model: gemma4:12b`, through `CONFIG_DIR`; the host's `benchmarks/` copied into the
  container; the `qwen3.5:9b` experiment from the heredoc; and `specs/013-llm-ensemble`'s
  `ensemble_generation.yaml`. Each stops as quickstart § 6 says, and `benchmarks` in the
  container has no `workspace` and the same 16 entries in `results` afterwards. Then delete the two
  experiment files from the container.
- [X] T033 Quickstart § 8: `make test-integration` (`tests/integration/`) passes on `gpt-oss:20b`, `qwen3-embedding:0.6b`
  and `Qwen3-Reranker-0.6B`, with the cloud tests run or skipped by their keys, and `make doctor`
  reports no failure (SC-003).
- [X] T034 `make down`, after T031 to T033. It removes the containers and everything they hold: the
  library with *On Liberty* and its summary, the vectors, the pulled models and the copy of
  `benchmarks/`. The host's `benchmarks/` isn't touched.
- [X] T035 Add a section "Results of the implementation, <date>" under the Clarifications of
  `specs/014-one-local-llm/spec.md`, as `specs/006-remove-chapter-quiz/spec.md` has one:
  - SC-001: the three searches, and the reading of `benchmark.py`'s diff against research R6;
  - SC-002 and SC-006: how many prompts were hashed, whether every hash matched, whether the
    fingerprint's inputs matched, and the diff's list of files;
  - SC-003: the unit test counts before (T001) and after, `make test-integration`, `doctor`, and
    what covered US1's scenario 5: the ensemble's unit tests, T030's diff of the ensemble's
    modules, and the cloud integration tests if their keys were set;
  - SC-004: the models `pull-models --all` pulled, the answer's citations, the saved summary;
  - SC-005: the three refusals, with the messages seen;
  - FR-011 and FR-012: the host's experiments, the record, and the 16 result entries kept.

  Mark the tasks done in `specs/014-one-local-llm/tasks.md`.
- [X] T036 Final pass: quickstart § 2's searches, § 7's check, and § 9's reading of `README.md`,
  `docs/` and `.specify/memory/constitution.md` once more, then `make lint-check` and
  `make test`.
- [X] T037 When the owner asks for the pull request (quickstart § 9, FR-018, research R16):
  - T029 has run;
  - no commit of the branch has `!` after its type or a `BREAKING CHANGE` footer;
  - after `git fetch --tags`, `git tag --sort=-v:refname | head -1` prints `v0.13.7`. Otherwise
    v0.14.0 and `v0.13.7` are corrected together in `docs/decisions.md` and
    `docs/benchmark-results.md`, to the release this merge produces and the last one with the
    models.

  The title is `feat: remove gemma4 and the qwen LLMs, keeping gpt-oss:20b`, and the description
  ends without a `BREAKING CHANGE` footer. Once it opens, `bd update iss-416 --external-ref gh-<n>`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: first. T003 needs T002. Both read `main`'s code through a worktree.
- **Foundational (Phase 2)**: after Setup. It blocks every story: US3 deletes the tests that T006
  replaces, and US1 deletes the profiles that T004 and T005 stop reading.
- **US3 (Phase 3)**: after Foundational. It comes before US1, because the ensemble's tests and the
  devtool's tests read the removed profiles.
- **US1 (Phase 4)**: after US3.
- **US2 (Phase 5)**: after Foundational. T023 needs T016, and T025 to T027 describe what US1 and
  US3 left, so they come after both. T018 to T022 and T024 can run any time after Phase 2.
- **Polish (Phase 6)**: after US2. T030 needs T003. T031 comes before T032 and T033, and T034
  after all three. T029 is the owner's, any time before T037.

### Within Each User Story

- New-behavior tests first, and they fail: T007 until T010, and T015 until T016. T014 passes
  before and after, since the rule it checks already exists.
- US3: the tests move (T007) before the block goes (T008); the tests go (T008, T009) before the
  code (T010); the host's files (T011) before their record (T012).
- US1: the profiles go (T016) only after US3, and before the Gemini comment in the same file
  (T023).
- Each story ends with its checkpoint (T013, T017, T028).

### Parallel Opportunities

- T004 with T005 and T006: two test files. T005 and T006 share one.
- T009 with T007, T008 and T010: other files.
- T014 and T015: two test files.
- T018 to T022 and T024: six groups of files, none shared.
- T025, T026 and T027: three documents, once US1 and US3 are done.

---

## Parallel Example: User Story 2

```bash
# The names in code and tests, together:
Task: "T018 In tests/unit/test_provider_kinds.py, the guard loses gemma and keeps qwen"
Task: "T019 In test_question_answering.py and test_summarization.py, three comments"
Task: "T020 In app/generation/prompts.py, two comments"
Task: "T021 In app/generation/question_answering.py, a comment and a docstring"
Task: "T022 In ensemble_answers.py and ensemble_summaries.py, two docstrings"
Task: "T024 In tests/integration, the reply check's proof"

# Then the records, together:
Task: "T025 README.md"
Task: "T026 docs/decisions.md"
Task: "T027 docs/benchmark-results.md"
```

## Parallel Example: User Story 3

```bash
# While the benchmark's tests are rewritten (T007, T008):
Task: "T009 Delete devtools/default_llm.py and its test"
```

## Parallel Example: User Story 1

```bash
Task: "T014 In tests/unit/test_config.py, a local llm.model without a profile stops load_settings"
Task: "T015 In tests/unit/test_commands.py, pull-models --all pulls one LLM"
```

---

## Implementation Strategy

### Baseline First

T002 and T003 hash `main`'s prompts and read its fingerprint's inputs before any change, from a
worktree, so that T030 has something to compare with.

### MVP (User Story 1)

After T017, the application has one local LLM, which is what the owner asked for. It needs
Foundational and US3 first, since the code it removes from is read by their tests. Names would
remain in comments, tests and records: a valid state, but an incomplete one.

### Incremental Delivery

1. Setup and Foundational: the baseline, and every behavior that stays tested without a removed
   model or the ensemble.
2. US3: the benchmark without ensemble variants, the devtool gone, the host's experiments.
3. US1: the profiles go.
4. US2: the names and the records.
5. Polish: the constitution, the comparison, the stack, the refusals and the results.

Each checkpoint leaves `make lint-check` and `make test` passing.

---

## Notes

- [P] tasks touch different files and don't depend on an unfinished task.
- The line numbers are `main`'s at `2ff223b`. After earlier tasks, find the code by its names.
- Never edit `specs/` outside this folder, or the bug and assessment records under `.specify/`
  (FR-017).
- An import left unused by a removal is `make lint-check`'s to find (ruff F401). `make lint`
  removes it.
- If a test or a check finds something the plan didn't foresee, the plan or the spec is corrected
  first, under a "Corrections during implementation" subsection of the spec's Clarifications.

## Phase 7: Convergence

- [X] T038 In `tests/unit/test_benchmark.py`, extend `test_a_single_variants_result_holds_the_keys_it_held_on_main_but_the_ensemble` so that it also checks a single variant's rows: a generation row and a summarization row have exactly the fields `main` writes for them, and none of `members`, `order`, `outcome`, `read_chapter` or `synthesis_*` per research R7 and contracts/benchmark.md, What a run records (partial)

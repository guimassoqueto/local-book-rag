# Feature Specification: Removing gemma4 and the qwen LLMs

**Feature Branch**: `feat/remove-gemma-qwen`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "iss-416. By the owner's decision on 2026-12-10, gemma4:12b isn't used,
and gpt-oss:20b is to be the only local LLM. gemma4:12b, qwen3.5:9b and qwen3:14b go from the
live files; qwen3-embedding:0.6b and Qwen/Qwen3-Reranker-0.6B stay, since only the qwen LLMs go.
Delivered specs (specs/002-gemma4-default-llm and others) and the .specify/ bug and assessment
records stay as history (constitution VIII). git grep -i gemma lists 612 lines in about 70 files,
most of them history. What names them in live files: their llm_profiles in config/models.yaml
(55-85); code comments in app/generation/prompts.py:46, 153 and
app/generation/question_answering.py:71, 178, whose reasons still explain code that stays and
should be kept without the model's name; tests and test data: tests/unit/test_llm_provider.py:217-221
(gemma4's profile), tests/unit/test_benchmark.py (gemma4:12b as a stand-in model, 39 lines),
tests/unit/test_question_answering.py:208, tests/unit/test_provider_kinds.py:250 (gemma and qwen
in the names app code must not contain), tests/integration/abstention_cases.yaml (their replies)
and test_generation.py (CHECKED, _KNOWN_MISREADS); devtools/default_llm.py, the
gemma4-against-gpt-oss comparison of specs/002, with tests/unit/test_default_llm_devtool.py;
README.md:398, 440, 523, 612, 751-760, 814; docs/decisions.md (25 lines) and
docs/benchmark-results.md (63). Two of them aren't about the local model: config/models.yaml:176-177
and README.md:612 name Gemma as the family whose tokenizer Gemini shares, and README.md:523 says
Google's Gemma models refuse a thinking level; reword them without the name. To settle in the
spec: check_abstentions is then on only for the Anthropic profile, and the integration proof
reads only local profiles, so it would have no model; the ensemble benchmark's local panel
(specs/013-llm-ensemble, members gemma4:12b and qwen3.5:9b) can't be formed with one local LLM;
the experiments in benchmarks/experiments, outside git, that name these models; whether
docs/benchmark-results.md keeps runs that compared them, as the record of those runs, or drops
them."

## Context

`config/models.yaml` has four local LLM profiles: `gpt-oss:20b`, the configured model since the
first version, and `gemma4:12b`, `qwen3.5:9b` and `qwen3:14b`. A profile holds what differs
between models: the tokenizer, the reasoning setting, and whether the model checks its own replies
for abstentions (constitution, Principle I). The three that aren't configured are there for two
reasons: switching to one takes a single line, and the benchmark's variants compare them.

`specs/002-gemma4-default-llm` measured whether `gemma4:12b` should replace `gpt-oss:20b` as the
default, and kept `gpt-oss:20b` (`docs/decisions.md`, Default LLM). The owner doesn't use
`gemma4:12b`. On 2026-12-10 they decided that `gpt-oss:20b` is the only local LLM, so all three
go. Their open beads were closed the same day:
- `iss-dh4`, which would have reopened `gemma4:12b` as the default;
- `iss-voo`, on its verdicts changing between loads;
- `iss-cvk`, on their misread partial answers;
- `iss-18d`, on their replies in the question's language when another one was chosen.

Where the three appear in the live files:

- **Configuration.** Their three profiles. `pull-models --all` pulls every model with a profile,
  for benchmarks, so it pulls all three today.
- **The reply check.** `check_abstentions` is on for `gemma4:12b` and `qwen3.5:9b`, and for the
  Anthropic profile. Once the two go, only the Anthropic profile uses it.
- **The reply check's proof.** An integration test has each local model whose profile sets
  `check_abstentions` read its own known replies, kept in `tests/integration/abstention_cases.yaml`
  and labeled by reading them (`.specify/bugs/unmarked-abstentions`). Those replies were written
  by `gemma4:12b`, `qwen3.5:9b`, `gpt-oss:20b` and `qwen3:14b`. The test reads only local profiles,
  so after the removal it has no model to run on. The Anthropic profile's check is exercised by
  the cloud integration tests, when a key is set.
- **Tests.** Some unit tests use `gemma4:12b` as a second model with a profile of its own, to show
  that a profile's settings follow the model. A guard test lists model names that the
  application's code must not contain, `gemma` among them.
- **A devtool.** `devtools/default_llm.py` ran `specs/002`'s confirmation: its runs, its probe,
  its reading packets and its verdict. It exists only to compare `gemma4:12b` with `gpt-oss:20b`.
- **Benchmarks.** The host's `benchmarks/experiments/` lies outside the repository. There,
  `default_llm_generation.yaml` and `default_llm_summarization.yaml` are the devtool's.
  `generation.yaml`, `summarization.yaml` and `performance.yaml` have one variant per model. The
  benchmark runs local models only, and refuses a variant whose model has no profile. So the
  ensemble benchmark (`specs/013-llm-ensemble`), whose panel was `gemma4:12b` and `qwen3.5:9b` with
  `gpt-oss:20b` synthesizing, can't form a panel with one local LLM.
- **Comments.** Several give one of these models as the reason for code that stays (see below).
- **Records.** The README, `docs/decisions.md` and `docs/benchmark-results.md`.

Some of what these models taught stays, because it still explains code that stays:
- **The parser reads a translated marker.** `gemma4` wrote `[NO-EVIDÊNCIA]`, and gpt-oss can write
  the hyphen as another dash.
- **The reply check exists.** `gemma4` and `qwen3.5` abstained in words, without the marker.
  Claude Haiku 5.5 did too, which is why the check is on for the Anthropic profile.
- **The check asks whether the reply informs its reader**, not whether it is an answer or an
  abstention. That wording came from their misreads of partial answers.
- **Summary headings are given already translated.** `qwen3.5` copied the English ones it was asked
  to translate.
- **A profile can switch reasoning off** (`reasoning: false`). Left to themselves, these models
  reasoned at length, and reasoning counts against the token limit.

Each of these stays, worded without the model that showed it.

Two mentions of Gemma aren't about these models. Google's Gemma family is named:
- in the Gemini profile's note on its tokenizer (`config/models.yaml`, README);
- in the README's warning that Gemma models refuse a thinking level, through Google's API.

They are reworded without the name, keeping what they warn of. The other qwen models, the
embedding model `qwen3-embedding:0.6b` and the reranker `Qwen/Qwen3-Reranker-0.6B`, aren't LLMs,
and stay.

What the removal doesn't touch:
- the catalog, the journal, the library lock and the index;
- the index fingerprint, which no LLM setting enters (Principle III);
- every prompt;
- the cloud models;
- the ensemble in the application. It runs on cloud members, with the local model answering alone
  when every member fails, so it never used these profiles.

The benchmark's ensemble variants are another matter. They need a panel of local models, which
one local LLM can't form, so they go too (Clarifications).

As with any change to the code, the first `make up` recreates the app container and empties the
library (Principle II).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The application with one local LLM (Priority: P1)

The owner starts the stack and works as before: questions, summaries, the library, cloud models
and ensembles all behave as on `main`, with `gpt-oss:20b` as the local model. `pull-models --all`
downloads `gpt-oss:20b` and the embedding models, and no other LLM. If a configuration names one
of the removed models as the local LLM, it stops the app at startup, naming the model that has no
profile, as any local model without a profile does today.

**Why this priority**: This is what the owner asked for: one local LLM, and nothing else moves.

**Independent Test**: Start the stack on this branch's image and run `pull-models --all`. Ask a
question, make a summary, and run `doctor`. Then run `doctor` with `llm.model` set to
`gemma4:12b` in a copy of the configuration, and see it refused.

**Acceptance Scenarios**:

1. **Given** the shipped configuration, **When** the app starts, **Then** its local LLM is
   `gpt-oss:20b`, with the same profile as on `main`.
2. **Given** `pull-models --all`, **When** it runs, **Then** it pulls `gpt-oss:20b` and the
   models with an embedding profile, and no other LLM.
3. **Given** a question in the Chat tab or with `ask`, or a chapter summary, **When** it runs,
   **Then** it works as on `main`, and the prompts the model receives are the same, byte for byte
   (SC-002).
4. **Given** a configuration whose `llm.model` is `gemma4:12b`, `qwen3.5:9b` or `qwen3:14b`,
   **When** the app or a command starts, **Then** it stops with an error that names the model as
   having no profile.
5. **Given** a cloud model or an ensemble chosen in the Chat or Summarization tab, **When** it
   runs, **Then** it behaves as on `main`. The Anthropic models still check their replies for
   abstentions.

---

### User Story 2 - Nothing left of them in the live files (Priority: P2)

The configuration, the code, the tests, the devtools and the README no longer name the three
models, and `docs/decisions.md` names them only where it records their removal. A comment that
gave one of them as the reason for code that stays gives the same reason without the name. A test
that used one of them as a second model uses a model made up for the test.

**Why this priority**: The owner asked for gemma to be removed completely from the live files,
and for the qwen LLMs to go the same way. A name left in a comment or a test sends the next reader
looking for a model the project no longer has.

**Independent Test**: Search the repository's tracked files for the three models (SC-001). Read
the README's sections on the reply check, summaries and ensembles. Run the unit tests.

**Acceptance Scenarios**:

1. **Given** the repository, **When** its tracked files are searched for the three models' names,
   **Then** nothing is found outside the records that SC-001 lists.
2. **Given** a test that showed a profile's settings following its model with `gemma4:12b`,
   **When** it runs, **Then** it shows the same with a model and profile made up for the test.
3. **Given** the guard test on model names in the application's code, **When** it runs, **Then**
   it still fails on a model name in that code, without listing the removed models.
4. **Given** the README, **When** the owner reads it, **Then** it describes `gpt-oss:20b` as the
   only local LLM, says the reply check is on for the Anthropic models, and explains the
   translated summary headings and the reply check without naming the removed models.
5. **Given** the integration tests, **When** they are listed, **Then** the reply check's proof
   and its known cases are gone, and the cloud tests that exercise the Anthropic models' check
   remain (FR-006).

---

### User Story 3 - Benchmarks with one local LLM (Priority: P3)

The generation, summarization and performance experiments run on the host as before, with
`gpt-oss:20b` as their only LLM variant. The judges still run on `gpt-oss:20b`. An experiment
variant that names a removed model is refused before anything runs, as any variant without a
profile is today. The benchmark no longer runs ensembles, which need a panel of local models, and
an experiment that asks for one is refused. The devtool of `specs/002` and its two experiments are
gone.

**Why this priority**: The benchmark decides every later comparison (Principle VI), so the kinds
that remain must run as before. The variants of the removed models come after the application:
without their profiles they can't run, and with one local LLM, neither can a panel.

**Independent Test**: Load each of the host's remaining experiments, and see it accepted. Load a
copy of `generation.yaml` with a `qwen3.5:9b` variant, and one of `specs/013-llm-ensemble`'s
ensemble experiments, and see both refused before any result folder is made, any workspace is
opened or any model is called. Run the benchmark's unit tests.

An experiment is **accepted** when its file loads and every variant's configuration validates
with its overrides. Loading alone doesn't check that a variant's model has a profile: the
validation does, and a run does it before it makes a result folder.

**Acceptance Scenarios**:

1. **Given** the host's `generation.yaml`, `summarization.yaml` and `performance.yaml`, **When**
   they are loaded, **Then** they are accepted, and each has only `gpt-oss:20b` variants.
2. **Given** an experiment with a variant whose LLM is a removed model, **When** `benchmark`
   runs it, **Then** it is refused after the dataset is read and the books are checked, and before
   any result folder is made, any workspace is opened or any model is called. The refusal is a
   traceback whose last line names the model as having no profile, as on `main` (FR-002).
3. **Given** the host's `benchmarks/experiments/`, **When** it is listed, **Then**
   `default_llm_generation.yaml` and `default_llm_summarization.yaml` are gone.
4. **Given** an experiment with a variant that sets `ensemble`, **When** `benchmark` loads it,
   **Then** it is refused as any unknown field is, with an `error:` line naming the field. That
   happens after the dataset is read, and before any result folder is made, any workspace is
   opened or any model is called (FR-013).
5. **Given** an experiment without an ensemble variant, **When** it runs, **Then** it runs as on
   `main`, and its results have the same keys, but for the variants' `ensemble`, which `main`
   wrote as `null` (FR-013).
6. **Given** an empty `benchmarks/`, **When** the README's restore steps run, **Then** every
   experiment they restore is accepted, none has a variant for a removed model or an `ensemble`
   field, and neither `default_llm` experiment is among them (FR-011).

---

### Edge Cases

- **A model already pulled into Ollama's container** stays there until the container is
  recreated or the model is removed. Without a profile, the app and the benchmark refuse to use it.
  The stack has no containers today, so nothing is left behind.
- **A configuration kept from before**, with `llm.model` set to a removed model, stops the app at
  startup, naming the model (FR-002). The repository's configuration has named `gpt-oss:20b`
  since its first commit, so only a copy changed by hand can hold one.
- **An experiment kept from before**, with a variant for a removed model, is refused before any
  result folder is made, any workspace is opened or any model is called (FR-002).
- **A cloud model in a variant** is refused as on `main`, since it has no profile in
  `llm_profiles` (FR-002). The message that said "Benchmarks run local models only" belonged to
  the ensemble's rules, and goes with them. The README still says it, in Cloud models, under
  "What stays local".
- **A result kept from before** records the full configuration it ran with, the removed profiles
  included. Eleven of the host's result folders name these models, most of them only there.
  `benchmark-report` renders a result from its own file, not from the current configuration, so
  they render as before.
- **The names that stay.** `qwen3-embedding:0.6b`, `Qwen/Qwen3-Reranker-0.6B` and `bge-m3` stay,
  with their profiles. A search for "qwen" alone still finds them, which SC-001 allows.
- **Google's Gemma family** appears only in two notes on the Gemini profile. Reworded, they keep
  their meaning: the Gemini tokenizer isn't shipped, and a model that takes no thinking level fails
  every request (FR-007).
- **A cloud model that checks its replies.** The Anthropic profile's `check_abstentions` doesn't
  change, and neither does the check's prompt.
- **An experiment kept from before with an ensemble variant** is refused, naming the `ensemble`
  field, as any unknown field is (FR-013). No such experiment is on the host. The two that
  `specs/013-llm-ensemble` records stay there, as history.
- **An ensemble result kept from before.** The host has four, from `specs/013`'s runs. They aren't
  removed (FR-012), and `benchmark-report` still renders them from their own files. The document
  that cited them no longer does (FR-016).

## Clarifications

### Session 2026-12-10 (specify)

- Q: Once no local profile sets `check_abstentions`, is the reply check's integration proof
  removed with its known cases, or kept with only `gpt-oss:20b`'s replies for a checked local
  model added later? → A: Removed, the test and `tests/integration/abstention_cases.yaml` both
  (FR-006). The proof's record stays in `.specify/bugs/unmarked-abstentions`. A checked local model
  added later would be proved on its own replies, as each model is.
- Q: With one local LLM, no ensemble experiment can run. Does the ensemble benchmark stay in the
  code, unusable until another local model gets a profile, or is it removed? → A: Removed
  (FR-013). An experiment with an ensemble variant is then refused, naming the field. The ensemble
  in the application stays.
- Q: Are the runs in `docs/benchmark-results.md` that compared the removed models deleted, kept
  with only `gpt-oss:20b`'s results, or kept whole as history? → A: Deleted, all seven sections,
  with `gpt-oss:20b`'s numbers in them (FR-016). The document names none of the removed models,
  and a line says where the deleted runs can still be read.

### Session 2026-12-10 (clarify)

- Q: Once the removed models' variants are gone, where should the last versions of the
  `generation`, `summarization` and `performance` experiments be recorded? → A: In this spec's
  `benchmarks/experiments/`, as `specs/005` and `specs/007` recorded
  theirs. The restore steps copy them over `c7bb785`'s, delete the two `default_llm` experiments,
  and no longer copy `specs/013`'s ensemble experiments. The constitution's pointer to the
  experiments gets a patch amendment, made through `/speckit-constitution` on this branch (FR-011).
- Q: Should the four ensemble result folders on the host be deleted, or kept as they are? → A:
  Kept, as are the seven retrieval runs whose recorded configuration names the removed models
  (FR-012). Result files are history outside the repository, and `benchmark-report` still renders
  them.
- Q: May `docs/decisions.md`'s removal entry name the removed models and cite the history's paths,
  or must nothing outside `specs/` and `.specify/` name them? → A: The removal entry is the one
  exception. It names the models and cites the history's paths that name them, such as
  `specs/002-gemma4-default-llm`. Everything else names none of them (SC-001, FR-015).
- Q: Should this feature's spec folder be renamed before its first commit, so that its path names
  no removed model, or should SC-001 also allow its path where the restore steps and the
  constitution cite it? → A: Renamed, from `specs/014-remove-gemma-qwen` to
  `specs/014-one-local-llm`, before any commit. The branch keeps its name, which no tracked file
  records (FR-011, SC-001).

### Corrections from the requirements checklist, 2026-12-10

The owner approved every fix that `checklists/removal-and-records.md` proposed:
- **What goes and what stays.**
  - FR-013 says outright that what the single variants share with the removed code stays
    (CHK002).
  - It also keeps code whose only remaining caller is a test of the application on the real models
    (CHK003).
  - SC-001 covers the ensemble-only code that has no name to search for (CHK001).
- **The refusals.**
  - They share one wording for when they happen (CHK007).
  - The benchmark's refusal of a model without a profile is said to be a traceback, as on `main`
    (CHK006).
  - A new edge case says what refuses a cloud model in a variant (CHK008).
  - SC-005's `doctor` reads a copy of the configuration (CHK010).
- **What is measured.**
  - "Accepted" is defined (CHK015), and "the same fields" means the same keys (CHK011).
  - SC-002 says why RAGAS's prompts count as unchanged (CHK012).
  - SC-006 says how the fingerprint is compared (CHK013).
  - Both say where their results are recorded (CHK014).
- **The records.**
  - SC-001's exception also covers `default_llm` and `abstention_cases` in the removal entry
    (CHK016).
  - FR-014 to FR-016 cover passages that describe the models without naming them (CHK017).
  - FR-016 rewords the opening too (CHK018).
  - FR-018 corrects the release and the tag together (CHK019), and lets the pull request and the
    commits name the models (CHK020).
  - FR-011 says when the constitution is amended, and SC-006 allows the whole amendment (CHK021).
- **The host.** FR-011 keeps `gpt-oss:20b`'s variants as they are, rewords the descriptions
  (CHK022), and makes the record a copy of the host's files (CHK023).

### Corrections while generating the tasks, 2026-12-10

- **One key goes from every result.** On `main`, `results.json` records each variant under
  `experiment` with `ensemble: null`, even in an experiment without an ensemble variant
  (`test_a_single_variants_results_hold_nothing_of_the_ensemble`). With the field gone, so is that
  key. FR-013, US3's scenario 5, `data-model.md` and `contracts/benchmark.md` say so.
  `benchmark-report` reads no ensemble field, so results kept from before render as they did.
- **The host's results are 16 entries**: the 15 result folders and
  `compare_originals_markdown.md`. Quickstart § 4 and § 6 and `contracts/benchmark.md` counted 15.
- **Two rules had no test with a local model.** Nothing tested that a configured `llm.model`
  without a profile stops the app, nor what `pull-models --all` pulls. `tests/unit/test_config.py`
  and `tests/unit/test_commands.py` get one test each, and `plan.md`'s Project Structure lists
  them, so SC-006's diff allows them.

### Corrections from the analysis, 2026-12-10

`/speckit-analyze` found no conflict with the constitution. The owner approved its nine fixes,
none of which changes a requirement:
- **The acceptance check runs without the profiles.** "Accepted" (US3) means something only once
  the removed profiles are gone, so quickstart § 7's check runs again after them (T017, T036).
- **The tests prove what changed.** The test of the refused `ensemble` field uses a block that
  `main` accepts, so it fails on `main`. `VERDICT` stays if a kept test uses it.
- **The documents agree.** `data-model.md` names `LLMProfile`, which the tasks cite. The plan and
  research R7 say the variants' `ensemble: null` goes. The plan says the constitution changes its
  pointer, its version and its date. Quickstart § 3 compares from the second line, after each
  tree's path, as T030 does.
- **US1's scenario 5** is recorded with what covered it (T035).

### Corrections during the implementation, 2026-12-10

- **The restore steps name the devtool's experiments.** FR-011 has them delete the two
  `default_llm` experiments that `c7bb785` holds, which takes their name, while SC-001 allowed
  `default_llm` only in the removal entry. SC-001 now also allows the one line of the restore steps
  that deletes them, `rm benchmarks/experiments/default_llm_*.yaml`, in `README.md` (Benchmarks)
  and `docs/benchmark-results.md` (Reproducing). The steps stay as research R9 gives them.

### Results of the implementation, 2026-12-10

All on the owner's machine, with gpt-oss:20b, qwen3-embedding:0.6b and Qwen3-Reranker-0.6B.
- **SC-001.** Outside `specs/` and `.specify/`:
  - **The models' names** are only in `docs/decisions.md`, in "Removed: gemma4 and the qwen LLMs
    (v0.14.0)".
  - **`default_llm` and `abstention_cases`** are in the same section, and in the restore steps'
    `rm` line, once in `README.md` and once in `docs/benchmark-results.md`.
  - **The ensemble variants' names** are nowhere: the result test checks the environment's whole
    key set instead of naming the drawing order's key.
  - **`benchmark.py`'s diff** against research R6 shows the ensemble-only branch, the property
    `_Answered.seconds` and the ten imports gone, and `_cell` back to `main`'s before the ensemble.
- **SC-002 and SC-006.**
  - **Prompts.** 93 hashes, the same on `main` (`2ff223b`) and on the branch, with the same `.venv`:
    - 4 for answers, 4 for an ensemble's synthesis and 2 for the abstention check;
    - 80 for the summary's steps, over the 4 summary types and 4 pairs of languages, and its
      synthesis;
    - 1 for the summary's check against its sources, and 2 for the judges' prompts.
  - **The fingerprint's inputs**, the embedding model, its profile, the chunking settings and
    `METADATA_SCHEMA_VERSION`, are the same.
  - **The diff.** 20 files changed, every one in `plan.md`'s Project Structure or the records, and
    this spec's folder. With docstrings left out, the syntax trees of `prompts.py`,
    `question_answering.py`, `ensemble_answers.py` and `ensemble_summaries.py` are `main`'s.
    `models.yaml` parses as `main`'s without the three profiles. `summarization.py`,
    `citations.py`, `summary_metrics.py` and `ragas_llm.py` didn't change.
- **SC-003.**
  - **Unit tests.** 1,924 before the change and 1,851 after. The devtool's 45 and the ensemble
    variants' tests went. New tests cover what single variants share with that code, the refused
    `ensemble` field, a profile missing at startup, and `pull-models --all`.
  - **Integration tests.** `make test-integration`: 29 passed and 54 skipped, every skip a cloud
    or ensemble test whose keys weren't exported. 83 collected, 43 fewer than on `main`, all of
    them the reply check's proof.
  - **Doctor** reported no failure, the ensemble's row and its three cloud models included.
  - **US1's scenario 5**, the ensemble in the application, was covered by its unit tests and by
    the code comparison above. Its cloud integration tests were skipped.
- **SC-004.** `make up` recreated only the app container, whose library was empty, as was the
  copy of `benchmarks/` in it. Ollama and ChromaDB weren't recreated.
  - **`pull-models --all`** pulled `bge-m3`, `gpt-oss:20b` and `qwen3-embedding:0.6b`, and no
    other LLM. `ollama list`: 13 GB, 1.2 GB and 639 MB, about 15 GB, which the README now says.
  - **The answer** to "What does Mill say about the tyranny of the majority?" cited two passages,
    both resolving to *On Liberty*'s "CHAPTER I. INTRODUCTORY.", in 52.2 s.
  - **The summary** of chapter 1 was saved with its references: 3 of 3 chunks, 3 cited, 1
    statement without a source.
  - **Afterwards** the owner removed every container, and with them the library, the vectors and
    the pulled models: no container of the stack is left, and no volume.
- **SC-005.** Each exited with status 1:
  - **`doctor`** with `llm.model: gemma4:12b`: "Invalid configuration in /tmp/c: Value error,
    llm_profiles has no entry for llm.model 'gemma4:12b'".
  - **The `qwen3.5:9b` experiment**: a traceback ending "llm_profiles has no entry for llm.model
    'qwen3.5:9b'", as on `main` (`iss-684`).
  - **`ensemble_generation.yaml`**: "Invalid experiment …: variants.3.ensemble Extra inputs are
    not permitted".

  `benchmarks` in the container had no `workspace` afterwards, and `results` the same 16 entries.
- **FR-011 and FR-012.** The host's `generation`, `summarization` and `performance` keep only
  their `gpt-oss:20b` variants, with reworded descriptions, and are identical to their copies in
  `benchmarks/experiments/` here. The two `default_llm` experiments are deleted, and the 16 result
  entries remain. Restored into an empty folder, and on the host, every experiment loads and its
  variants apply, without the removed profiles.

## Requirements *(mandatory)*

### Functional Requirements

#### Removing the models

- **FR-001**: `config/models.yaml` MUST have one local LLM profile, `gpt-oss:20b`'s, unchanged.
  The profiles of `gemma4:12b`, `qwen3.5:9b` and `qwen3:14b` MUST be removed. `llm.model` stays
  `gpt-oss:20b`. The embedding profiles, the reranker and the cloud profiles don't change.
- **FR-002**: A configuration or a benchmark variant that names a removed model as its LLM MUST be
  refused as any local model without a profile is today:
  - **The app and the commands** stop at startup, with an `error:` line that names the model.
  - **The benchmark** refuses after it reads the dataset and checks the books, and before any
    result folder is made, any workspace is opened or any model is called. Its refusal is a
    traceback whose last line names the model, with exit status 1, as on `main` for any model
    without a profile. Making it an `error:` line is a separate change, `iss-684`.

  No code is added for this: the removed profiles are what makes it so.
- **FR-003**: `pull-models --all` MUST pull `gpt-oss:20b` and the models with an embedding
  profile, and no other LLM. Without `--all`, it pulls the configured models, as today.
- **FR-004**: `devtools/default_llm.py` and its unit test MUST be removed. Its contract and its
  records stay in `specs/002-gemma4-default-llm`, as history.
- **FR-005**: A unit test that used a removed model as a second model with its own profile MUST
  check the same behavior with a model and profile made up for the test. The guard test on model
  names in the application's code MUST keep failing on a model name there, without listing the
  removed models.
- **FR-006**: The reply check's integration proof MUST be removed, with its known cases,
  `tests/integration/abstention_cases.yaml`, and what only the proof uses: the set of checked local
  models and the known misread. The check itself, its prompt and the Anthropic profile's
  `check_abstentions` stay, and the cloud integration tests keep exercising it when a key is set.
  The proof's record stays in `.specify/bugs/unmarked-abstentions`.
- **FR-007**: Comments, docstrings, the configuration's comments, the commands' help and log
  messages MUST NOT name the removed models. A comment that gives one of them as the reason for
  code that stays MUST give the same reason without the name, such as "a local model translated
  the marker". The notes that name Google's Gemma family MUST be reworded without the name,
  keeping what they warn of.
- **FR-008**: What these models' failures led to MUST stay as it is:
  - the marker parser's reading of a translated marker;
  - the reply check, and its wording;
  - the summary headings given already translated;
  - a profile's reasoning switch;
  - the language named in the answering prompt.

#### Keeping everything else

- **FR-009**: Questions, summaries, the library, retrieval, the commands, the cloud models and
  the ensemble in the application MUST work as on `main`. For the same input, the prompts sent for
  answers and their checks, for summaries, and by the benchmark's judges MUST be identical to
  `main`'s, byte for byte.
- **FR-010**: The catalog, the journal, the library lock and the index MUST NOT change: no schema,
  no index fingerprint and no index version changes, and no reindex is needed.

#### Benchmarks

- **FR-011**: The experiments MUST lose the removed models, on the host and in their records:
  - **On the host.** `generation.yaml`, `summarization.yaml` and `performance.yaml` lose their
    variants for the removed models. `gpt-oss:20b`'s variants stay as they are, their names
    included. Each experiment's description says what it measures with one LLM, instead of
    comparing "the candidate LLMs". `default_llm_generation.yaml` and
    `default_llm_summarization.yaml` are deleted with the devtool.
  - **Their record.** The host's files are edited first, then the three are copied to
    `specs/014-one-local-llm/benchmarks/experiments/`, as `specs/005-markdown-only` and
    `specs/007-retrieval-rows` recorded theirs. The two copies stay identical. `c7bb785` stays the
    source of the others.
  - **The restore steps**, in the README and in `docs/benchmark-results.md`'s Reproducing, copy
    this record over `c7bb785`'s experiments, delete the two `default_llm` experiments, and no
    longer copy `specs/013-llm-ensemble`'s ensemble experiments, which the benchmark refuses
    (FR-013). Every experiment they restore is accepted.
  - **The constitution's pointer.** Its Development Workflow, which says where the experiments'
    last versions are, names this record too. That is a patch amendment (3.1.0 to 3.1.1), made
    through `/speckit-constitution`. The owner runs it on this branch before the pull request
    opens, and the feature isn't done until it has run.
- **FR-012**: The host's result folders MUST stay as they are: the four ensemble runs, and the
  seven retrieval runs whose recorded configuration names the removed models, included. No result
  folder is deleted or edited. They record the configurations the runs used, and
  `benchmark-report` renders them from their own files.
- **FR-013**: The benchmark's ensemble variants MUST be removed:
  - **What goes.** A variant's `ensemble` field and its rules; the runs that have a panel answer
    or summarize and a synthesizer finish; the members' rows; the results' `shared` entry; and the
    unit tests of all of these.
  - **What is refused.** An experiment whose variant sets `ensemble` is refused as any unknown
    field is, with an `error:` line naming it. That happens when the file is loaded, after the
    dataset is read, and before any result folder is made, any workspace is opened or any model is
    called.
  - **What doesn't move.**
    - An experiment without an ensemble variant runs as on `main`.
    - Its results have the same keys but one: each variant that the result records under
      `experiment` no longer has `ensemble`, which `main` wrote as `null`. The other parts that go
      were written only for ensemble variants. The values that describe the configuration,
      `environment.configuration` and its checksum, differ by the removed profiles, as they would
      for any experiment.
    - What the single variants share with the removed code stays: a model's replies and summaries
      are computed once per configuration, and shared by variants with the same one, and a failed
      row keeps its tokens (research R7).
  - **What stays.**
    - The ensemble in the application, and its prompts.
    - The code it shares with the benchmark.
    - Code whose only remaining caller is a test of the application on the real models: the
      synthesis without streaming, which the integration test of the synthesis runs (research
      R3).

#### Records

- **FR-014**: `README.md` MUST describe `gpt-oss:20b` as the only local LLM, and name none of the
  removed models.
  - **The reply check.** It is on for the Anthropic models. Its reason is given without naming a
    removed model, and so is the reason for the translated summary headings.
  - **Ensembles.** The account of the ensemble's measurement and of its experiments goes
    (FR-013, FR-016). The Ensembles section describes the ensemble in the application, as it
    works.
  - **Without naming them.** A passage that describes the removed models without naming them
    says what holds with one local LLM. Examples are a count of LLMs ("the four LLMs"), the size
    that `pull-models --all` downloads, or "the candidates". SC-001's search can't find these, so
    the records are read for them.
- **FR-015**: `docs/decisions.md` MUST record the removal: what was removed, in which release
  (FR-018), and why (the owner's decision of the Context). It names the tag of the last release
  with the models, where the deleted decisions and runs can still be read.
  - **Deleted.** The decisions that explain only what goes:
    - the choice among these models: the Default LLM entry and its conditions, whose reasoning
      stays in `specs/002-gemma4-default-llm`;
    - the benchmark's ensemble variants and the measurement of their local panel, whose reasoning
      stays in `specs/013-llm-ensemble`.
  - **Kept, worded without the models.** The lessons that still explain code that stays (FR-008):
    the translated marker, the reply check and its proof's findings, the summary headings, and
    what the ensemble in the application rests on. A lesson that cited a section FR-016 deletes
    cites its record under `specs/` or `.specify/` instead. A record whose path names a removed
    model is cited only from the removal entry, so a kept lesson that needs one points to that
    entry. A passage that describes the removed models without naming them, such as "the default
    LLM's confirmation", is reworded too, as in FR-014.
- **FR-016**: `docs/benchmark-results.md` MUST name none of the removed models.
  - **Deleted whole**, with `gpt-oss:20b`'s numbers in them: the seven sections that compared
    them, Generation, Summarization, Performance, Default LLM, The marker rule reworded, The
    abstention check, and Ensembles.
  - **Reworded.** The opening, and the other sections that mention them: How far to trust these
    numbers, The quiz, Recommendations, Changes these benchmarks led to, and Reproducing, whose
    commands for the devtool go. A comparison with a removed model goes, and what holds for the
    rest stays. A passage that describes them without naming them is reworded too, as in FR-014.
  - **The deletion is recorded.** A line in the opening says that the runs comparing
    `gpt-oss:20b` with other local LLMs were deleted with those models, without naming them, and
    where they can still be read (FR-015's tag).
- **FR-017**: The history MUST NOT be edited (Principle VIII):
  - `specs/`, including `specs/002-gemma4-default-llm` and the benchmark files recorded there;
  - the bug and assessment records under `.specify/`.
- **FR-018**: The pull request's title MUST be a `feat:`, without `!`, and its description MUST
  have no `BREAKING CHANGE` footer, so that the release is a minor one: v0.14.0 if `main`'s latest
  tag is still `v0.13.7`. No commit on the branch may have a `!` after its type or a
  `BREAKING CHANGE` footer either, since a squash merge copies their messages into its body.
  - **Checked before the merge.** Right before the merge, the latest tag is checked. The records
    are corrected together: the release the merge produces, and the tag of the last release with
    the models, in `docs/decisions.md` and `docs/benchmark-results.md`.
  - **The pull request may name the models.** So may its title and the branch's commits. They are
    history outside the tracked files, as `specs/` is, and the squash commit's title becomes the
    release note, which should say what was removed.

### Key Entities

- **LLM profile**: the settings that differ between local models, keyed by model name. One
  remains, `gpt-oss:20b`'s.
- **Experiment variant**: a benchmark variant: its name and the overrides that name its LLM. Only
  `gpt-oss:20b` can be named among local models, and a variant has no `ensemble` field (FR-013).
- **Benchmark result**: a folder with `results.json`, rendered by `benchmark-report` from that
  file alone. Results kept from before, the ensemble runs' included, render as before (FR-012).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A case-insensitive search of the repository's tracked files outside `specs/` and
  `.specify/` finds:
  - **The models' names** (`gemma`, `qwen3.5`, `qwen3_5`, `qwen3:14b`, `qwen3_14b`, `qwen3-14b`):
    only in `docs/decisions.md`'s entry that records the removal (FR-015), which may also name
    the history's paths, such as `specs/002-gemma4-default-llm`. A search for `qwen` alone still
    finds `qwen3-embedding` and `Qwen3-Reranker`, which are other models.
  - **What served only the removed parts**: nothing, but in the same removal entry, which may
    name `default_llm` and `abstention_cases` as what went, and in the restore steps' line that
    deletes the two `default_llm` experiments (FR-011), in `README.md` and
    `docs/benchmark-results.md`. That is `default_llm`,
    `abstention_cases`, and the names that only the benchmark's ensemble variants used, as
    `research.md` lists them, such as `EnsembleVariant`. The ensemble in the application keeps its
    own names.
  - **What has no name to search for** is gone too: the ensemble-only branch, property and imports
    that `research.md` R6 lists. Reading `benchmark.py`'s diff against R6 shows it, and an import
    left unused fails `make lint-check`.
- **SC-002**: For the same inputs, the prompts that the application builds are identical, byte
  for byte, on `main` and on this branch:
  - an answer and its abstention check, in the question's language and in a named one;
  - an ensemble's synthesis of answers and of summaries;
  - each step of a chapter summary, for each summary type, in the book's language and in a named
    one;
  - the summary judge's two prompts.

  RAGAS's judges aren't in the list: the package writes their prompts, and neither its version
  nor its adapter, `app/evaluation/ragas_llm.py`, changes. The result is recorded in this spec,
  under "Results of the implementation": the number of prompts compared, and whether every hash
  matched.
- **SC-003**: `make test` and `make test-integration` pass, and `doctor` reports no failure on the
  running stack.
- **SC-004**: On the running stack, with this branch's image:
  - `pull-models --all` lists `gpt-oss:20b` as its only LLM;
  - a question is answered with its citations;
  - a chapter summary is saved.
- **SC-005**: Each refusal holds on the running stack, and none makes a result folder, opens a
  workspace or calls a model:
  - `doctor` stops and names the model when it reads a copy of `config/` that sets
    `llm.model: gemma4:12b`, passed through `CONFIG_DIR`. The configuration in the image doesn't
    change, and the copy goes with the container;
  - an experiment with a `qwen3.5:9b` variant is refused, naming the model;
  - `specs/013-llm-ensemble`'s ensemble generation experiment is refused, naming the `ensemble`
    field.

  The unit tests check the same rules with made-up names, so that no test names a removed model
  (SC-001).
- **SC-006**: For the same configuration, the index fingerprint and the catalog's schema are the
  same as `main`'s.
  - **The fingerprint** is compared through its inputs, parsed from `config/` on both trees: the
    embedding model, its profile, the chunking settings and `METADATA_SCHEMA_VERSION`. The weights'
    digest comes from Ollama, which this feature doesn't touch. The result is recorded with
    SC-002's.
  - **The diff.** Since the branch left `main` (`git diff main...HEAD`), it changes only:
    - the files that `plan.md`'s Project Structure lists;
    - the records: `README.md`, `docs/` and this spec's folder;
    - the constitution's amendment: its pointer to the experiments, its version and its
      amendment date.

## Assumptions

- **No data migrates.** No LLM setting enters the index fingerprint, and the catalog stores none.
  The first `make up` recreates the app container and empties the library, as any change to the
  code does (Principle II).
- **No benchmark measures this change.** It claims no gain in quality or speed, and the default
  model doesn't change (Principle VI). No prompt or parser changes, which SC-002 checks, so no run
  on the real models is needed beyond `make test-integration` (Principle V). The judges and the
  metrics of the remaining experiments don't change either. The benchmark loses only its ensemble
  variants, whose rows no other variant writes.
- **The host's ensemble results stay** (FR-012). They are the owner's files, outside the
  repository, and `benchmark-report` still renders them. Unlike the chapter quiz's removal, which
  deleted its results, this one keeps them, as the owner chose (Clarifications).
- **The closed beads are dropped**, not done: `iss-dh4`, `iss-voo`, `iss-cvk` and `iss-18d`.
- **The release is a minor one**, `feat:` without `!`, as the chapter quiz's removal was
  (`specs/006-remove-chapter-quiz`). The owner is the only user, and the repository's
  configuration has named `gpt-oss:20b` as `llm.model` since its first commit.
- **`AGENTS.md` doesn't change, and the constitution changes only its pointer to the
  experiments**, with its version and amendment date (FR-011). Neither names the removed models.
- **The cloud integration tests** stay as they are. With a key set, they exercise the Anthropic
  profile's reply check.

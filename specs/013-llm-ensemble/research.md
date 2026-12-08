# Research: An ensemble of models for chat and summaries, opt-in

The decisions behind `plan.md`. Each says what was chosen, why, and what was set aside. The spec
left no `[NEEDS CLARIFICATION]`; these resolve the questions of method that the Technical Context
raised: where the settings are read, how members run at the same time and on what, how one list of
passages serves everyone, what the synthesizer is sent, how the tabs stream, what is recorded, and
how the feature is measured and checked.

## R1. The settings are read like the providers', apart from `Settings`

**Decision.** `read_ensemble_settings(environ)` in `app/config/settings.py` returns
`EnsembleSettings(enabled, members, synthesizer)`, beside `read_provider_credentials`:

- `ENSEMBLE_ENABLED` is read stripped and in any case: `true` turns the ensemble on, `false`, empty
  or unset leaves it off, and any other value raises `ConfigurationError` (FR-001).
- With the flag off, the other two settings aren't read at all (FR-002).
- `ENSEMBLE_MEMBERS` is split on commas, each name stripped and empty entries dropped, in the order
  written. Unlike an allow-list, a name given twice is kept twice, for the check to refuse.
- `ENSEMBLE_SYNTHESIZER` is split and stripped the same way, empty entries dropped, so a stray
  comma is ignored as FR-001 asks; two names left are refused, since it names one model
  (contracts/configuration.md, "More than one synthesizer").

`assemble()` reads them from the same `environ` it gives the providers, so a benchmark, which
passes none, never gets the app's ensemble (R11). `create_panel_choices(models, ensemble)` then
checks the defaults against the models offered, at startup, contacting no provider: a panel with
fewer than two names, a name given twice, a name not offered, an empty or unoffered synthesizer, or
a synthesizer among the members raises `ConfigurationError`, naming the setting, the name and the
models offered (FR-003, Clarifications Q5).

**Rationale.** The owner asked for the settings in `.env`, beside the providers', and they are read
the same way, by the same code path. `Settings` and `EnvironmentSettings` stay as they are, so the
configuration hash that every benchmark result records doesn't move. The names refer to models that
an allow-list already permits, or to the local model: a cloud model is still allowed only by its
provider's allow-list (Principle I), and a startup error for a name not offered is what
`_check_names` already does for a name two providers offer.

**Alternatives.** A section in `config/generation.yaml`, which a restart applies without emptying
the library: rejected, since it would name cloud models outside their allow-lists, and the owner
chose `.env`. Fields of `EnvironmentSettings`: rejected, as the providers' settings were (008, R1),
so that one reading serves every setting that names models in the environment.

## R2. The rules of a panel live in one place, beside the sequences'

**Decision.** `PanelChoices`, in the new `app/generation/ensemble.py`, holds the defaults and every
rule of FR-003, as `ModelChoices` holds a sequence's:

- `enabled` and `defaults()`, for the tabs and the commands to fill their controls.
- `describe(members, synthesizer)` returns the panel's options, with providers and labels, or
  raises `ModelChoiceError`: the ensemble not enabled, which says how to enable it and lists no
  model; or, with the models offered, fewer than two members; a name given twice; a name not
  offered; no synthesizer; a synthesizer among the members.
- `resolve(members, synthesizer)` returns the providers (`Panel`), through a new
  `ModelChoices.provider_of(name)`, which builds the local model's or a cloud model's provider as
  `sequence()` does today.
- `notice(options, subject)`, the text of FR-009 (contracts/interface.md).
- `choose(ensemble, model, fallbacks, members, synthesizer)`, which says what a request asks for,
  one model with its fallbacks or the ensemble. It refuses what can't go together: a panel or a
  synthesizer without the ensemble, the ensemble with a model or fallbacks. The tabs and the
  commands call it first, so `argparse` only parses, as `ModelChoices.describe()`, not the
  command, refuses fallbacks for the local model (Principle IV).

The tabs and the commands pass names, and the services resolve them before anything is searched
or sent (FR-008, FR-038). Names that aren't given take the defaults.

**Rationale.** The same pattern as 008's sequences, whose `describe` serves both the notice and the
refusal, so a tab and a command can't differ on a rule (Principle IV). The notice is built in the
service layer, as FR-038 asks: the tabs and `ask` print what it returns.

**Alternatives.** Folding the rules into `ModelChoices`: rejected, since a sequence and a panel
share no rule, and `choices.py` would mix two kinds of request.

## R3. Members run at the same time, in threads, and share their provider's client

**Decision.** `in_parallel(tasks)`, in `app/generation/ensemble.py`, runs each member's task in a
daemon thread of its own, as `follow()` runs a library operation, and hands everything they produce
to the request through a `queue.Queue`: the text as it arrives, then the result or the failure. The
request reads the queue until every member has finished.

- **A domain failure** (`BookRagError`) becomes the member's failure, as `failed_attempt()` reads
  one today. **Any other exception** is raised in the request once every thread has stopped: a bug
  must not pass for a failed member. Its member's event is written all the same, its reason
  `unexpected error`, never the error's text, since its request was sent (R10).
- **A page closed midway** stops only the request's generator, which is then never resumed: a
  synthesizer not yet asked never is (FR-011), and one already asked, whose request was sent, has
  its stream left unread and its request logged as abandoned (R10). The members' threads run to
  their end, and each logs its own outcome (R10), so that what was billed is recorded.
- **An interrupted command** exits at once: daemon threads don't hold the process, where an
  executor's are joined at exit, which would make Ctrl-C wait for every member. Their requests end
  with the process; what the providers bill for them is theirs to say. A synthesizer already asked
  has its request logged as abandoned, as a closed page's is, a summary's with what its finished
  steps spent (R10).
- **Gradio may resume a generator in a different thread at each step** (`app/interface/common.py`),
  so nothing ties a request to a thread: the queue is the only thing shared, and the log events are
  written at the end, as `question_answering.py` does.

**Members of one provider share its client.** A cloud provider builds one SDK client and gives it
to each of its models (`AnthropicCloud.model()`, `OpenAICloud.model()`, `GeminiCloud.model()`). None
of the installed SDKs, `anthropic` 2.14.0, `openai` 3.60.0 and `google-genai` 3.6.1, says in its
package description whether a client may be shared across threads. Each builds on `httpx2`'s client,
whose connection pool locks its own state, and opens each streamed request as a context of its own;
Google's guards its credentials with locks. The Ollama provider builds a client for each call. The
client is shared, then, and the integration tests prove it: when a provider allows two models, a
case runs them as two members at once (R12).

**Alternatives.** `asyncio`: rejected, since every provider is synchronous, and making them
asynchronous would change all of them. A `ThreadPoolExecutor`: rejected, since its threads are
joined at exit, so an interrupted command would wait for every member. Members one after the other:
rejected by FR-011, and the wait would be the sum. A client for each member: kept as the fallback
if the integration case fails, since it changes how every provider is built, which 008 keeps in one
place.

## R4. One list of passages, fitted once for everyone

**Decision.** The search runs once (FR-010). The passages are then fitted once, for the members and
the synthesizer together:

- **Each member** fits as many passages as it would alone, through the same code
  (`QuestionAnsweringService.fit_passages`, today's `_fit_in_context`).
- **The synthesizer** fits as many as its window holds once its own reply, its prompt's frame and
  every member's answer, at that member's token limit, are set aside.
- **Everyone gets the first `k`**, `k` being the smallest of those counts, numbered from 1 in the
  search's order. With `k` = 0, no model is called, as today.

The synthesis prompt is counted again, exactly, once the answers are in, before it is sent. One over
its budget isn't sent and isn't cut: the synthesizer fails (FR-013, FR-025).

**What it means in practice.** With the owner's setup, every window is the cloud profiles' 64K, and
the five passages that reranking keeps fit everyone. The local model as a member narrows the list
to its 8K window. As the synthesizer, at 8K, with two members at 1,500 tokens each, it keeps about
four of the five passages; benchmarks run it at 16K (R11).

**Rationale.** A number has to mean the same passage in every answer and in the synthesis (FR-010),
and Ollama cuts what doesn't fit without a word (Principle V). Setting the members' answers aside at
their limit makes the exact count after the panel a formality on a cloud model, and a guard on a
local one.

**Alternatives.** Fitting each member to its own window: rejected, as `[5]` could then mean a
passage that a member or the synthesizer never saw. Cutting the answers to fit: rejected, as it
would lose text without a word.

## R5. What the synthesizer is sent

**Decision.** Two new prompts in `app/generation/prompts.py`, `synthesis_messages()` and
`summary_synthesis_messages()`, whose text is in `contracts/prompts.md`.

- **A closed list** (FR-013, FR-019). For an answer: the question, the passages and the members'
  answers. For a summary: the members' summaries and, when it fits, the chapter. Nothing else from a
  member: no name, provider, prompt, time or token count. **Never a member's reasoning**: it isn't
  part of the answer, and would multiply what is sent.
- **The answering prompt's rules, in its words** (FR-013): numbered citations in square brackets;
  the no-evidence marker opening a reply that the passages can't support; partial answers that say
  what is missing; inferences said as such; and the language named as it is today. The same reader
  then reads the synthesis (FR-014), and the same filters stream it.
- **The members' answers under letters**, A, B and on, in an order drawn for each request from a
  random generator that the service is given. The app's is seeded by the system; a benchmark's is
  seeded by the question or the chapter, so that a run can be repeated (R11). The order is recorded
  (FR-013, FR-028, FR-031).
- **Each answer as it was read**: its citations kept, so the synthesizer can check each claim
  against the passage cited; the marker removed; an abstention labelled as one; one that stopped at
  its token limit labelled as such, so that its end isn't read as all it had to say.
- **A number that matches no passage supports nothing.** The members' invented numbers go as
  written, and the prompt says that they support nothing; one that the synthesizer copies is counted
  as invented in its own answer (FR-014), where the reader sees it.
- **Mentions and contradictions are defined in the prompts' own words**, so that SC-005 can check
  them by string. A mention is any reference to the drafts as such, which a fixed list in each
  case's language catches ("Answer A", "both answers", "the drafts"). A contradiction is
  incompatible facts about one thing, such as two years for one event, which the test's two
  summaries give.
- **The summaries as their models wrote them**: without the citations and the references that
  lookup added afterwards, which quote the book (FR-019). The chapter's text when it fits.
- **The limits are the task's** (FR-014, FR-019): an answer's synthesis has the question-answering
  limits, and a summary's has the type's final limit, each with a cloud profile's room for
  reasoning. A synthesis that stops at its limit is shown with a warning. SC-005 requires that none
  of the test's cases stops there, which is how these limits are checked on the real models, as
  `reasoning_tokens` was for each provider.
- **No verdict is asked for**: no score, no ranking, no notes on the answers (FR-017).

**Rationale.** Models that judge text are known to favor their own, the one shown first, and the
longest ("Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena", 2023; "LLM Evaluators Recognize
and Favor Their Own Generations", 2024). The synthesizer sits outside the panel, and the answers
reach it without names and in a shuffled order. Their lengths can't be hidden: the benchmark's rows
are read for it (R11). The summary judge already reads only what the model wrote
(`docs/decisions.md`, Evaluation), for the same reason the synthesizer does.

**Alternatives.** Asking for notes on the disagreements: rejected by FR-017, and model output would
have to be split into an answer and notes, which Principle V warns against. Sending the reasoning:
rejected above. The panel's order: rejected for position bias.

## R6. Four outcomes, three for a member

**Decision.** A member's request ends `answered`, `abstained` or `failed`. The ensemble's ends in
one of four outcomes, besides today's when the search finds nothing (`nothing retrieved`):

- **`synthesized`**: at least one member's answer isn't an abstention. The synthesizer writes the
  final answer or summary, even from one member's (Clarifications Q3).
- **`all abstained`**: at least one member answered, and every one that did abstained. The final
  answer is an abstention, with a fixed sentence (contracts/interface.md), and the synthesizer isn't
  called (FR-012). Summaries can't abstain, so they never end so.
- **`local alone`**: every member failed. The local model answers from the same search through the
  single-model path, with the passages it would get alone, fitted to its own window, or summarizes
  through it (FR-024, Clarifications Q2). When it fails too, or was a member, the request raises
  `AllModelsFailedError`, listing every failure: the members' in the panel's order, then its own.
- **`synthesizer failed`**: the members' answers or summaries stand, and there is no final one
  (FR-025, Clarifications Q1). The service returns the result; it doesn't raise, so that the tab can
  show the members and the Research tab can report them (FR-026).

**Rationale.** These are the spec's rules, with the owner's answers. `synthesizer failed` is a
result, not an error, because what it carries, the members' answers, is what the user paid for.

## R7. Streaming: events from the service, boxes in the tab, whole answers in a terminal

**Decision.** `EnsembleAnswering.stream()` yields, in order:

1. the `RetrievalResult`;
2. `MembersAsked()`, once a passage fits, as the members are asked; a request that asks no member
   never yields it;
3. `MemberDelta(index, text)` events, the members' text as it arrives;
4. a `MemberDone(member)` for each member as it finishes;
5. `FinalStarted(model, provider, synthesis, answers)`, `answers` being how many answers the
   synthesizer gets, which the Chat tab's status names, and 0 for the local model alone;
6. `TextDelta` events, the final answer's text;
7. the `EnsembleAnswer`.

Each member's text goes through the same marker and citation filters as a single model's, through
`QuestionAnsweringService.reply_stream()`, today's `_reply`. A member that fails after text arrived
ends with a failed `MemberDone`, and the tab withdraws its text (FR-016). Until a member's first
`MemberDelta`, its box says that the member is writing; a reply that stopped at its limit says so
in its box, and a synthesis that did adds a warning to the final status (FR-014, FR-015).

- **The Chat tab** builds one box for each model offered, hidden, since Gradio needs its components
  when the page is built; a request shows its members' boxes, in the panel's order. Each update
  names only the components it changes. Since 2026-12-07, each box is an accordion titled with its
  model, closed until opened, with a download of its own: a Markdown component's label doesn't
  show in Gradio 6, so the boxes named no model on screen (spec.md, Corrections during
  implementation).
- **With the flag off**, the tabs build none of the ensemble's components, so the page and its API
  are `main`'s (SC-001).
- **`ask`** says each member's end on standard error, streams the final answer on standard output,
  then prints each member's answer whole, after the sources (FR-015, FR-016). When the synthesizer
  failed, it prints the members' answers, says so, and exits with status 1.

**Alternatives.** Gradio's dynamic rendering (`gr.render`), which builds components per request:
rejected, as streaming into components rebuilt on each change is less dependable than updating
fixed ones. Interleaving the members' text in a terminal: unreadable.

## R8. Summaries: whole summaries at the same time, then one synthesis

**Decision.**

- **The members.** Each writes its whole summary at the same time, through
  `ChapterSummarizer.write()`, today's `_write()` with a run of its own, in a thread (R3). Their
  progress is passed through the queue and reported from the request's thread: Gradio ties a
  progress bar to its request's context, which a worker thread doesn't carry.
- **The synthesis.** `summary_synthesis_messages()`, with the members' texts and the chapter when it
  fits (R5). Its budget is the synthesizer's window less the type's final token limit and a margin,
  as a final step's is today. The chapter is left out first, and the members' summaries are never
  cut: when they don't fit without it, the synthesizer fails.
- **Its reply goes through today's last steps**: `_clean_headings`, citation by lookup,
  `_with_references`, and the claim check when `verify_claims` is on, run by the synthesizer.
- **The final `ChapterSummary`** has the strategy `synthesis`, and the synthesizer's steps and
  tokens. Its `chunks_covered` counts the whole chapter when the synthesizer read it, and otherwise
  the most that any member covered.
- **Parameters.** The synthesis uses the type's final token limit and the summaries' temperature,
  as a final step does; an answer's synthesis uses the question-answering limits. A cloud profile's
  reasoning room is added as usual. The integration tests show whether these limits hold (R12).

## R9. Records, regeneration and the download

**Decision.**

- **A saved ensemble summary's JSON file** keeps every key a summary has today, from the final
  summary: its `model` and `provider` are the synthesizer's, its `strategy` is `synthesis`. It gains
  one key, `ensemble`, with the outcome, the synthesizer and whether it read the chapter, each
  member with its letter, outcome, reason and steps, and every cloud model's tokens, failed attempts
  included (contracts/records.md).
- **A single model's summary** keeps exactly today's keys (SC-001).
- **`reindex-all --regenerate-summaries`** asks `ChapterSummarizer.kept(metadata)`, which replaces
  `cloud_written(provider)`. A summary is kept when its provider is a cloud provider, as today, or
  when its record's `ensemble` outcome is `synthesized` (FR-029). The first rule alone would
  rewrite, with the local model alone, a summary whose synthesizer was the local model and whose
  members were cloud models.
- **A summary that the local model wrote alone**, after every member failed, is written again with
  the local model, as today's regeneration writes again a local summary whose cloud fallbacks
  failed first: it was the local model's, and stays so.
- **The listing** of a kept ensemble summary names the synthesizer and the members.
- **The downloaded file's note** names them too (contracts/records.md).

## R10. Log events and `doctor`

**Decision.**

- **Each member's end** is logged once: `ensemble member finished`, with the request's execution
  ID, the member's letter, provider and model, its outcome and reason, its tokens and its time.
- **The request's end** is logged once: `question answered by ensemble` or `chapter summarized by
  ensemble`, with the outcome, the synthesizer and its tokens, and how many members answered,
  abstained or failed.
- **No event carries a key**, or the text of a book, a question or an answer (FR-034). Events are
  written when a step ends, never through a context manager that would have to span a generator.
- **`doctor` and the Research tab's checks** show one row, `ensemble`, while the flag is on: the
  default panel and synthesizer, with their providers. It is built from the settings and contacts
  nothing (FR-027). With the flag off, there is no row, so `doctor` prints what it prints on `main`
  (SC-001).

## R11. The benchmark: ensemble variants of local models, phase by phase

**Decision.**

- **The experiment's schema.** A variant may hold an `ensemble` block: `members` and a
  `synthesizer`. Before the run starts, each name has to be a model with a profile in
  `llm_profiles`, under FR-003's rules. A cloud name has no profile, so it is refused there, with no
  request to any provider (FR-030).
- **Phases, by model.** The generation benchmark already answers every question with one variant,
  then judges them all. An ensemble variant does the same:
  1. each member answers every question, on the contexts that retrieval found once for all;
  2. the synthesizer writes every final answer;
  3. the judge scores the final answers.

  Each model is then loaded once per phase, not three times per question. Within a run, a model's
  answer to a question is computed once, and serves both its own variant and an ensemble it is a
  member of: same contexts, same seed, same parameters. The ensemble then differs from its members
  by the synthesis alone. Summaries follow the same phases, chapter by chapter.
- **Failures.** A question whose members all failed, or whose synthesizer failed, is a failed row:
  a variant measures the ensemble, so no local fallback runs.
- **What is recorded** (FR-031):
  - each member's and the synthesizer's digest and quantization, in the result's environment;
  - the letters' order, and the seed it came from: the run's seed and the question's ID, or the
    book and chapter, from which `Random(f"{seed}:{question.id}")` drew it;
  - which members' answers or summaries were shared with their own variant;
  - in each row, every member's answer or summary beside the final one, with the tokens that each
    member and the synthesizer read and generated, and their seconds, so that the gain can be
    weighed against the cost.
- **The run** (FR-032), in two experiments kept in `specs/013-llm-ensemble/benchmarks/experiments/`:
  `ensemble_generation.yaml` and `ensemble_summarization.yaml`.
  - The panel: members `gemma4:12b` and `qwen3.5:9b`, and the synthesizer `gpt-oss:20b`, outside
    the panel, as the owner's is.
  - The variants: the ensemble, and each of the three models alone. The baseline is `gpt_oss_20b`,
    the app's default and the synthesizer alone.
  - Every variant at `llm.context_size: 16384`, so that only the ensemble differs.
  - The judge is the one the earlier experiments used: `gpt-oss:20b`, at `low` for generation and
    `medium` for summaries.
- **The decisive comparison is the ensemble against `gpt_oss_20b`**, on every metric each benchmark
  reports but `chunks_covered_share`, whose meaning differs for a synthesis (R8). For answers:
  `faithfulness`, `answer_correctness`, `answer_relevance`, `citation_accuracy`,
  `language_consistency` and `abstention_quality`. For summaries: `argument_coverage`,
  `concept_preservation`, `factual_consistency`, `coherence`, `completeness` and
  `citation_traceability`. A difference counts only when its interval excludes zero (Principle VI).
- **The rule, fixed before the run** (FR-032, an owner default). The README may say that the
  ensemble answers or summarizes better than its synthesizer alone only when at least one of those
  metrics is better and none is worse. Otherwise it says what moved, and claims nothing. `specs/002`
  fixed its conditions before its runs for the same reason: a rule chosen after the numbers would
  fit them.

**Rationale.** The judge may favor text written by its own model. Both sides of the decisive
comparison were written by `gpt-oss:20b`, so that bias cancels there. Against `gemma4:12b` or
`qwen3.5:9b` alone it favors the ensemble, and those comparisons are read with that in mind. The
16K window lets the local synthesizer hold the passages and two answers. The performance benchmark
already ran `gpt-oss:20b` at 16K on this GPU.

**Time.** About two hours for the 90 questions: two members' answers, 90 syntheses, then judging.
About half an hour for the six chapters. Reusing the members' answers saves their single variants'
generations.

**Alternatives.** Running a cloud panel in the benchmark: rejected by Principle I, without an
amendment, which the owner didn't ask for. Answering question by question with the panel: rejected,
since it would swap three models on a 16 GB GPU for every question.

## R12. The real-model checks

**Decision.** `tests/integration/test_ensemble.py`, with its cases in
`tests/integration/ensemble_cases.yaml`, beside `test_cloud_generation.py`, whose way of finding
models it reuses: each provider whose two settings are exported, each of its allowed models, and
the local model through the stack's Ollama, published on `127.0.0.1:11434`.

- **Each model as the synthesizer**, on an excerpt and members' answers written for the test, so
  that only the synthesis is paid for (SC-005):
  - two answers that agree;
  - an answer with a claim that the passages lack, beside one without it, the claim made of a name
    the test can look for;
  - an abstention beside a supported answer;
  - a question asked in Portuguese;
  - two summaries, the type's sections expected and no citation;
  - two summaries that give different years for one event, without the chapter, neither year
    expected in the synthesis.
- **The checks**:
  - every citation resolves to a passage given;
  - no synthesis holds a phrase of the cases' list of mentions, in each case's language ("Answer
    A", "both answers", "the drafts"; "Resposta A", "ambas as respostas", "os rascunhos");
  - the marker and the language are what each case expects;
  - no synthesis stops at its token limit (R5).
- **End to end, when `ENSEMBLE_*` are exported too**: one question and one summary through the
  default panel and synthesizer.
- **Two members of one provider at once** (R3), when a provider allows two models.
- **The tokens** of each synthesis prompt are printed beside the provider's count, as
  `test_cloud_generation.py` prints them.

**Cost.** Six syntheses per model: a few cents per model, the Opus models the most. Each provider's
cases are skipped without its settings.

## R13. The single model's path doesn't move

**Decision.** The ensemble reuses each model's steps, through methods that the single-model services
gain, with no change in behavior:

- **`QuestionAnsweringService`**: `fit_passages()`, `reply_stream()` and `parameters()`, today's
  private `_fit_in_context`, `_reply` and `_parameters`; and `stream_from(result, sequence, ...)`,
  the part of `stream()` after the search, which `stream()` calls, and the ensemble calls for the
  local model alone.
- **`ChapterSummarizer`**: `chapter()`, which loads a chapter's chunks; `write()`, one model's
  whole summary, today's `_write()` with its run; `summarize_with(sequence, ...)`, the part of
  `summarize()` after the chapter is loaded; `cite()`; and `kept()` (R9).

The existing tests of both services pass unchanged, and SC-001 compares the commands' output with
`main`'s line for line.

**Alternatives.** Branching inside `stream()` and `summarize()`: rejected, as it would thread the
ensemble through the single model's code, which FR-033 keeps as it is. Copying the steps into the
ensemble: rejected, as the two paths would drift.

## R14. Records

**Decision.**

- **`README.md`.** A section of its own, "Ensembles", after "Cloud models", says FR-035's points.
  "Questions", "Summaries", "Configuration", "Deployment notes" and "Layout" each gain a line or
  two, and "Benchmarks" names the two experiments.
- **`docs/decisions.md`.** A section of its own, "Ensembles", after "Cloud models", records
  FR-036's points, departures included. The departure from `specs/008` FR-019, "a summary is
  written by one model", is also noted where that rule is recorded.
- **`docs/benchmark-results.md`.** The run of FR-032 and its reading.

## R15. The stack checks keep the library where they can

**Decision.** The stack checks follow 012's (its `quickstart.md`, § 3):

- **The code.** The branch's `app/` is copied into the running app container, which is restarted
  and keeps its library. No dependency changes, so nothing is installed.
- **The commands.** Each command that needs the ensemble gets the three settings for itself alone,
  with `docker compose exec -e`. That also checks the startup refusals (FR-003, SC-008): the command
  builds the app's container from its own environment and stops, without recreating anything.
- **The tabs.** Only the tabs need the settings in the app's own environment, which takes
  `make up`. It recreates the app container and empties the library (Principle II), so
  `quickstart.md` says so first, copies the book's original out, and adds it again after.
- **The benchmark** copies `benchmarks/` into the container and its results out, as the README's
  Benchmarks section does.

**Alternatives.** A `book-rag` run from the host: rejected, since it would write a catalog under
`./data` before it reached the check.

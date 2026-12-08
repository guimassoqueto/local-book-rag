# Feature Specification: An ensemble of models for chat and summaries, opt-in

**Feature Branch**: `feat/llm-ensemble`

**Created**: 2026-12-06

**Status**: Draft

**Bead**: `iss-n0f`

**Input**: User description, bead `iss-n0f`'s description, read from the file the owner named:

> The owner asked (2026-12-06) for an ensemble mode for chat answers and chapter summaries. A panel
> of models answers the same request, each on its own, in one round, with no debate. Then a
> synthesizer, a model outside the panel, reads their answers against the same passages, keeps
> what the passages support, and writes the final answer or summary. No score or ranking of the
> answers is shown: a verdict would first have to prove itself on cases with a known answer
> (Principle VI).
>
> Settings: .env holds a feature flag, ENSEMBLE_ENABLED, and the default panel and synthesizer,
> ENSEMBLE_MEMBERS (comma-separated) and ENSEMBLE_SYNTHESIZER. They name models that the provider
> allow-lists already offer, and are validated at startup; devtools/.env.sample lists them, and
> docker-compose.yml passes them to the app container. The owner's first setup: members
> claude-opus-5-5 and gpt-6.2-sol, synthesizer gemini-4-neon. Any offered model can take either
> role by editing .env, and a provider added later (Qwen, Grok, Muse...) joins through
> CLOUD_PROVIDERS (app/container.py:47) with no change to the ensemble. With the flag off, nothing
> changes.
>
> Choosing it: with the flag on, the Chat and Summarization tabs offer "Ensemble" beside the
> single models, each tab keeping its own choice, with the default panel and synthesizer filled in
> and changeable for one request. ask and summarize take --ensemble, with --member (repeated) and
> --synthesizer to override. The local model stays the default on every page load. Before anything
> is sent, a notice names every model the request goes to, and says that the synthesizer also
> receives the members' answers (Principle I; specs/008 FR-010, FR-015).
>
> Chat: one search, and one numbered list of passages for the members and the synthesizer, so that
> [n] means the same passage in every answer. The members answer in parallel, and each reply is
> read as today: the no-evidence marker, the citations, the abstention check. Their answers go to
> the synthesizer without their models' names and in a shuffled order; its reply streams, and the
> same parser reads it. When every member abstains, the answer is an abstention, and the
> synthesizer isn't called. The tab also shows each member's answer, with its citations, time and
> tokens.
>
> Summaries: each member writes its whole summary as today, in one step or by map-reduce. The
> synthesizer gets those summaries without their references, plus the chapter's text when it fits,
> and its summary is cited by lookup, as every summary is. A saved ensemble summary records the
> panel and the synthesizer, the downloaded file's note names them, and reindex-all
> --regenerate-summaries keeps it as it is (specs/008 FR-019, FR-022, FR-023; cloud_written in
> app/services/library_service.py).
>
> Checks and measurement: the synthesis prompts are checked on the real models, through the
> integration tests (Principle V). The benchmark runner gains ensemble variants of local models. A
> run compares a local panel shaped like the owner's, two members and a synthesizer outside the
> panel, with each of its models alone, on the generation and summary benchmarks (Principle VI);
> the local synthesizer likely needs the 16K window that benchmarks can set. Benchmarks stay
> local-only, with no constitution amendment, so the cloud panel is checked but not measured.
>
> Left for clarify: what answers when a member or the synthesizer fails, Gemini being able to
> decline a reply that repeats its source too closely, and when every model fails, since the
> owner's ensemble has no local model; a deadline for slow members; and what a member name that
> isn't offered does at startup. It touches prompts and citation parsing, so clarify, checklist and
> analyze apply.

**The owner's request, before the input above**: "Ok Claude, now we need to implement a new complex
feature (with a feature flag in .env thats enables and disables it): LLM Ensembling, Multi-LLM
Evaluation, or Multi-Agent Debate for chapter summarization and chat. Basically, all three models
will give answers and we will implement a third one to judge the answers and generate a final
synthesis (for chat and summarizations). First and foremost, we must iterate and think the best way
possible to implement this, before starting any code change. (consider in future we will add other
llm models: qwen, grok, muse, etc. , but for now only the current ones, gemini, chatgpt, claude and
the local model)"

## Context

One model writes each answer and each summary today.

- **The model is picked per request.** The local model, `gpt-oss:20b` in `config/models.yaml`, is
  preselected on every page load, and answers every command run without `--model`. With a cloud
  provider's two settings in `.env`, the Chat and Summarization tabs, and `--model` in `ask` and
  `summarize`, offer its allowed models too: Anthropic's, OpenAI's and Google's (`specs/008`,
  `specs/009`, `specs/012`). A request picks one model and may list fallbacks, and the local model
  ends every sequence: when a model fails, the next one starts the request over, and the tab says
  which model failed and why.
- **An answer** comes from one search, whose passages are numbered and fitted to the model's
  context. The reply streams; its citations are normalized and resolved to book, chapter and
  section; a reply that opens with the no-evidence marker, or that the model's own abstention check
  reads as one, is shown as an abstention. The Research tab shows the final context as sent, the
  model's reasoning, and the measures of its inference.
- **A summary** reads the whole chapter, in one step or by map-reduce, and is written by one model:
  a model that fails at a step is replaced from the first step (`specs/008` FR-019). Its statements
  are cited by lookup against the chapter's chunks. The tab downloads it as a Markdown file whose
  closing note names the model (`specs/011`); `summarize --save` keeps it in the library, and
  `reindex-all --regenerate-summaries` writes the saved summaries again with the local model,
  leaving those that a cloud model wrote as they were (`specs/008` FR-023).
- **Benchmarks** run local models only, judged by local models, in `benchmarks/workspace`. Each
  variant of an experiment overrides the configuration, with one local model answering.

The owner asked for "LLM Ensembling, Multi-LLM Evaluation, or Multi-Agent Debate" for chat and
summaries: several models answer, and another judges their answers and writes a final synthesis,
behind a flag in `.env`. The design was discussed before this spec, and the owner chose
(Clarifications):

- **A panel and a synthesizer, in one round.** Each member answers on its own. The synthesizer, a
  model outside the panel, writes the final answer from their answers and from the same numbered
  passages, so that it settles a disagreement by checking the passages rather than by vote or by
  taste. Rounds of debate cost a whole panel each, and published comparisons ("Should we be going
  MAD?", 2024; "If Multi-Agent Debate is the Answer, What is the Question?", 2025) found them often
  no better than simpler ensembling at the same cost. A judge that picks one answer discards what
  the others got right, and its pick is a verdict.
- **No score or ranking** of the answers is shown: a verdict would first have to prove itself on
  cases with a known answer (Principle VI). The members' answers are shown, unscored, instead.
- **The owner's setup**: members `claude-opus-5-5` and `gpt-6.2-sol`, synthesizer `gemini-4-neon`,
  in `.env`, where any offered model can take either role.
- **Measured on local models.** "Rethinking Mixture-of-Agents" (2025) found that mixing different
  models often scored below asking the best of them alone, so whether a panel beats its best member
  is unknown. Benchmarks run local models only (Principle I), so a local panel shaped like the
  owner's is measured against each of its models alone (Principle VI). The cloud panel is checked
  on the real models, not measured.

Settings in `.env` reach the app's container when it is created, and nothing is kept in a volume
(Principle II): setting or changing them takes `make up`, which recreates the container and empties
the library. The flag is set once; picking the ensemble for a request is what sends anything.

What stays as it is: the search and the passages it returns, in their order; ingestion, the index,
its fingerprint and the catalog; single-model requests, their prompts and their sequences; the local
model and its settings; and the benchmarks' judges.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A question answered by the ensemble (Priority: P1)

The owner sets the flag, the panel and the synthesizer in `.env`, with `claude-opus-5-5` and
`gpt-6.2-sol` answering and `gemini-4-neon` synthesizing, the three providers being configured, and
recreates the app. The Chat tab's model choice now ends with Ensemble, and the local model is still
preselected. The owner picks Ensemble: the tab shows the panel and the synthesizer, and says that
the question and the passages found go to Anthropic and to OpenAI, and that their answers, with the
question and the passages, go to Google, which writes the final answer. The owner asks. Each
member's answer streams into an accordion of its own as it is written, titled with its model and
closed until the owner opens it, ending with its sources, time and tokens, and the status says when
each member has finished and when the synthesis starts; the synthesis then streams into the main
box, the only one open, cites the passages, and lists its sources. The final answer and each
member's download as Markdown files, the final one's button the main one. When both
members find no answer in the passages, the tab shows an abstention, and Google is never asked.
`ask --ensemble` does the same in a terminal, printing the members' answers whole. With the flag
off, the Chat tab and `ask` look and work as today.

**Why this priority**: It is the feature: one answer drawn from several models, as traceable as a
single model's, with each model's answer in view. The other stories extend it to summaries, to
choosing the models for a request, and to measuring it.

**Independent Test**: With the flag off, compare the Chat tab and `ask` with `main`. Then set the
owner's settings, recreate the app, and ask about one book and chapter, in a chosen language, with
Ensemble picked, in the tab and with `ask --ensemble`: check the notice, that both members got the
same numbered passages, that every citation of the synthesis resolves to one of them, and that both
members' answers are shown. Ask one question that the passages can't answer, and check that the
answer is an abstention and that the synthesizer received no request.

**Acceptance Scenarios**:

1. **Given** the flag off or unset, **When** the owner opens the Chat tab or runs `ask`, **Then**
   there is no Ensemble option, `ask --ensemble` is refused, saying that the ensemble isn't enabled,
   and the tab and the command are as on `main`.
2. **Given** the flag on and a valid panel, **When** the owner opens the Chat tab, **Then** its
   model choice offers the single models, as today, then Ensemble, and the local model is
   preselected.
3. **Given** Ensemble picked, **When** the owner looks before asking, **Then** the tab names each
   member and the synthesizer with their providers, says that the members receive the question and
   the passages found, and that the synthesizer receives them too, with the members' answers, and
   says what happens when a model fails.
4. **Given** Ensemble picked, and books, a chapter and a language chosen, **When** the owner asks,
   **Then** the search runs once, both members get the same passages, numbered the same way, each
   member's answer streams into its own accordion as it is written, the synthesis then streams in the
   chosen language, and each of its citations resolves to the book, chapter and section of one of
   those passages.
5. **Given** a question that the passages don't answer, **When** both members abstain, **Then** the
   answer is shown as an abstention, and the synthesizer receives no request.
6. **Given** one member abstaining and the other answering from the passages, **When** the synthesis
   is written, **Then** the synthesizer was given both answers, and keeps what the passages support.
7. **Given** an ensemble answer, **When** the owner opens the members' accordions, **Then** each is
   titled with its model, its provider and how it ended, and shows its text and sources, whether it
   abstained or failed and why, its time and its tokens, and nothing scores or ranks them; and the
   final answer and each member's answer download as Markdown files, each file's note naming the
   model that wrote it.
8. **Given** an ensemble answer, **When** the owner opens the Research tab, **Then** it names the
   synthesizer as the model that wrote the answer, lists each member with its outcome, and shows the
   synthesizer's final context exactly as sent, with which member each answer's letter stood for,
   and the synthesizer's reasoning.
9. **Given** `ask --ensemble`, **When** it runs, **Then** it says on standard error, before sending
   anything, what goes to which providers, and each member that finishes, as it does; it streams
   the synthesis, prints its sources, then prints each member's answer whole, with its sources and
   outcome.
10. **Given** an ensemble answer, **When** the page is loaded again, **Then** the local model is
    preselected again.

---

### User Story 2 - A chapter summarized by the ensemble (Priority: P2)

In the Summarization tab, the owner picks a chapter, a type and a language, then Ensemble. The tab
says that the chapter's text goes to each member, and that their summaries, with the chapter's text
when it fits, go to the synthesizer. The progress names the member each step belongs to. Each member
writes its whole summary, as it would alone; then the synthesizer writes the final summary, whose
statements are cited by lookup, as every summary's are. The report names the synthesizer and each
member, with their steps and tokens, and says whether the synthesizer read the chapter; each member's
summary is shown too, with its own report, in an accordion titled with its model and closed until the
owner opens it. The downloaded file's note names the synthesizer and the members, and each member's
summary downloads on its own, its file's name and note naming its model. `summarize --ensemble --save` keeps the summary in the library, and `reindex-all
--regenerate-summaries` leaves it as it was.

**Why this priority**: Summaries are the app's other use of an LLM, and its longest: several whole
summaries and a synthesis, whose record has to stay true about which model wrote what.

**Independent Test**: With the owner's settings, summarize one chapter with Ensemble in the tab, and
with `summarize --ensemble --save`: check the notice, the report's models, steps and tokens, that
every statement is cited by lookup or counted as without a source, that the sections are the type's,
in the chosen language, and the download's note. Then run `reindex-all --regenerate-summaries`, and
check that the saved summary is unchanged and listed, and that no model was asked.

**Acceptance Scenarios**:

1. **Given** Ensemble picked in the Summarization tab, **When** the owner looks before generating,
   **Then** the tab names each member and the synthesizer with their providers, and says that the
   chapter's text goes to each member, and that their summaries, with the chapter's text when it
   fits, go to the synthesizer.
2. **Given** a chapter long enough for map-reduce, **When** the ensemble summarizes it, **Then**
   each member writes its whole summary as it would alone, and the progress names the member of each
   step.
3. **Given** the members' summaries, **When** the synthesizer is asked, **Then** it receives them
   as their models wrote them, without the citations and references that lookup added and without
   their models' names, with the chapter's text when it fits, and the report says whether it read
   the chapter.
4. **Given** the synthesis, **When** it is shown, **Then** it has the type's sections, in the chosen
   language, no citation that the model wrote, its statements cited by lookup, and those close to no
   passage counted in the report.
5. **Given** an ensemble summary, **When** the owner reads the report, **Then** it names the
   synthesizer and each member with its provider, its steps, and, for a cloud model, its tokens, and
   each member's summary is shown, with its own report, in an accordion titled with its model.
6. **Given** an ensemble summary, **When** the owner downloads it, **Then** the file's closing note
   names the synthesizer and the members; and each member's summary downloads on its own, even when
   the synthesizer failed, its file's name and closing note naming its model.
7. **Given** `summarize --ensemble --save`, **When** `reindex-all --regenerate-summaries` runs,
   **Then** the saved summary is left as it was, byte for byte, no model is asked for it, and the
   report lists it, with its synthesizer and members.

---

### User Story 3 - Another panel or synthesizer for a request (Priority: P3)

The settings in `.env` are defaults. With Ensemble picked, the owner adds the local model to the
panel, or picks another synthesizer, for the next questions in the Chat tab, and the notice follows;
the Summarization tab keeps its own. A page load brings the defaults back. `ask` and `summarize`
take `--member`, repeated, and `--synthesizer` for one run. Editing `.env` and recreating the app
changes the defaults, and a provider added later is offered as a member or a synthesizer like the
others.

**Why this priority**: The owner compares models: changing the panel through `.env` alone would
empty the library each time. It extends Stories 1 and 2, which work with the defaults.

**Independent Test**: With the owner's settings, change the panel and the synthesizer in the Chat
tab, check the notice and that a question goes to the models chosen, check the Summarization tab and
a page load; then run `ask --ensemble` with `--member` and `--synthesizer`, and with each refused
combination.

**Acceptance Scenarios**:

1. **Given** Ensemble picked, **When** the tab shows the panel and the synthesizer, **Then** they
   are the defaults of `.env`.
2. **Given** a member added or a synthesizer changed in the Chat tab, **When** the owner asks,
   **Then** the notice named those models before the request, the request goes to them, the
   Summarization tab keeps its own, and a page load brings back the local model and the defaults.
3. **Given** `ask` or `summarize` with `--ensemble`, `--member` and `--synthesizer`, **When** it
   runs, **Then** those models answer and synthesize; and a panel of one model, a name given
   twice, a synthesizer among the members, or a name not offered is refused before anything is
   searched or sent, with the models offered.
4. **Given** `.env` edited and the app recreated, **When** the owner picks Ensemble, **Then** the
   new defaults are filled in; the same faults in `.env` stop the app at startup, naming the
   setting, the name and the models offered.
5. **Given** the local model as a member or as the synthesizer, **When** the request runs, **Then**
   the notice says that it runs locally, its prompts are fitted to its window, and a synthesis too
   long for that window isn't sent, said as the synthesizer failing.
6. **Given** a provider kind added later and configured, **When** the owner opens a tab, **Then**
   its models can be members and the synthesizer, with no change to the ensemble.

---

### User Story 4 - The ensemble measured on local models (Priority: P4)

An experiment defines an ensemble variant of local models, two members and a synthesizer outside the
panel, as the owner's setup has, beside a variant for each of those models alone. The generation and
summary benchmarks run in `benchmarks/workspace`; `benchmark-report --baseline` shows each
difference with its interval; the rows hold each member's answer or summary beside the synthesis,
and are read; and `docs/benchmark-results.md` records the result, whatever it shows. A variant that
names a cloud model is refused before the run.

**Why this priority**: The ensemble is made for quality, and multiplies the cost and the time of a
request: Principle VI asks a benchmark to show whether it helps. It doesn't block using the
ensemble, but nothing may claim that it answers better until this run says so.

**Independent Test**: Run the experiment on a small sample, check the result's records and rows,
and that a variant naming a cloud model is refused; then run it whole, and read the report and the
rows.

**Acceptance Scenarios**:

1. **Given** an experiment with an ensemble variant of local models, **When** it runs on the
   generation and summary benchmarks, **Then** it runs in `benchmarks/workspace`, and its result
   records each member's and the synthesizer's model, digest and quantization, as a single model's
   result does.
2. **Given** the result, **When** `benchmark-report --baseline` compares the ensemble with each of
   its models alone, **Then** each difference has its paired bootstrap interval, and one that
   includes zero is read as no difference.
3. **Given** the result's rows, **When** they are read, **Then** each holds every member's answer or
   summary beside the synthesis, with which letter each was.
4. **Given** a variant that names a cloud model as a member or as the synthesizer, **When** the run
   starts, **Then** it is refused, and no request reaches any provider.
5. **Given** the run read, **When** the records are written, **Then** `docs/benchmark-results.md`
   holds the result and its reading, and the README claims only what the run shows.

---

### Edge Cases

- **A flag that is neither `true` nor `false`** stops the app at startup, naming the setting
  (FR-001).
- **The flag on, with an empty panel or no synthesizer**, stops the app at startup, naming the
  setting (FR-003).
- **A name that isn't offered**, misspelled, or of a provider whose settings were removed, stops the
  app at startup, naming the setting, the name and the models offered (FR-003). Removing a
  provider's key therefore takes editing the ensemble's settings too, in the same `.env`.
- **A panel of one model, a name given twice, or a synthesizer among the members** stops the app at
  startup when it comes from `.env`, and is refused before anything is sent when a tab or a command
  asks for it (FR-003, FR-007, FR-008).
- **A page left open across a restart that changed the settings or the allow-lists**: a request that
  names a model no longer offered is refused, with the models offered, and loading the page again
  shows the new defaults.
- **A search that finds nothing, or no passage that fits**, calls no model, as today: nothing is
  sent; the answer says that the sources hold nothing and names the synthesizer as the model picked,
  as today's names the model picked; no member's accordion shows; and the Research tab says that no model
  was asked (FR-026).
- **Two ensemble requests at once**, one from each tab, or from a tab and a command, are
  independent: each sends what its own notice says, and each is billed.
- **A request abandoned midway**, its page closed or its command interrupted: the synthesizer isn't
  asked if it hadn't been; the members already asked are billed for what they did, and in the tab
  they run to their end, their outcomes logged (FR-011).
- **Every member abstains**: the answer is an abstention, and the synthesizer isn't asked (FR-012).
- **One member abstains and the other answers**: the synthesizer gets both, and the passages decide
  (FR-013); its reply may be an answer or an abstention.
- **The synthesizer abstains although the members answered**: the answer is shown as an abstention,
  and the members' answers stay in view, so that the reader sees what they said (FR-015).
- **A member cites a number that matches no passage**: it is counted as invented in that member's
  answer, and the synthesizer's own invented numbers in the final answer (FR-011, FR-014).
- **A member's reply cut off by its token limit, with text in it**, is an answer, as today (FR-022).
- **A member that fails after part of its answer arrived**: its accordion withdraws that text and says why
  it failed, and the synthesis is written from the other answers (FR-016, FR-023).
- **A member fails**, as a model of a sequence can: it is said, and the synthesis is written from
  the other answers (FR-023). **Every member fails**: the local model answers alone, unless it was a
  member (FR-024). **The synthesizer fails**: the members' answers stand (FR-025).
- **Google declines a synthesis that repeats its source too closely**: the synthesizer reads the
  book's passages, so this can happen, and it is the synthesizer failing (FR-025).
- **A synthesis too long for the synthesizer's context** isn't sent, and is never cut: the
  synthesizer fails (FR-013, FR-019, FR-025). It is likeliest with the local model as the
  synthesizer.
- **A chapter too long to send to the synthesizer with the members' summaries**: the synthesizer
  works from the summaries alone, and the report says so (FR-019, FR-021).
- **The local model as a member or as the synthesizer** sends nothing anywhere: the notice says that
  it runs locally, and its prompts are fitted to its window (FR-009, FR-010).
- **Two members from one provider** are asked at the same time, as any two members are (FR-011).
- **A slow member**: the panel waits for it, and a silent one is given up on after its profile's
  time (FR-022).
- **Ensemble picked in one tab** leaves the other tab as it was (FR-007).
- **The same chapter and type summarized again and saved** replace the saved summary, whichever way
  either was written, as saving does today.
- **A saved ensemble summary kept by `reindex-all`** was made from the chunks before the rebuild, so
  its references may name sections that changed, as a kept cloud summary's may (FR-029).
- **The interface published on the network** (`GRADIO_BIND_ADDRESS`): anyone who can open it, or
  call its API, can spend every key that an ensemble request uses, several per request (FR-035).
- **An experiment variant that names a cloud model** as a member or as the synthesizer is refused
  before the run starts, with no request to any provider (FR-030).
- **A synthesis that names the answers or their letters**, such as "Answer A says", is what the
  prompt forbids; the integration tests check that the real models don't write it (FR-013, FR-039).

## Clarifications

### Session 2026-12-06 (before specify)

The design was discussed before this command, and the owner answered five questions:

- Q: Rounds of debate, a judge that picks one answer, or a panel and a synthesizer? → A: A panel and
  a synthesizer, in one round.
- Q: Where are the panel and the synthesizer chosen? → A: `.env` holds the flag, and a default panel
  and synthesizer, which a tab or a command can change for a request. The owner answered "`.env`
  holds the flag plus a default panel and synthesizer"; changing them for a request was part of the
  option that answer took, and of the description passed to this command.
- Q: Which models? → A: `claude-opus-5-5` and `gpt-6.2-sol` answer, and `gemini-4-neon` synthesizes,
  writing no answers or summaries of its own for now; editing `.env` swaps them.
- Q: Should the synthesizer score or rank the members' answers? → A: Not yet.
- Q: How is the ensemble measured? → A: In this feature, on local models: an ensemble variant
  against each of its models alone. Benchmarks stay local-only, with no amendment to the
  constitution.

The smaller questions were left for `/speckit-clarify`: what answers when a member, every member or
the synthesizer fails; a deadline for slow members; and what a name that isn't offered does at
startup. The session below answers all of them but the deadline, which stays the spec's default
(Assumptions).

### Session 2026-12-06

- Q: When the synthesizer fails, for example when Google declines a synthesis that repeats the book
  too closely, what should the user get? → A: The members' answers or summaries stand, shown side
  by side with the failure; there is no final one, and a summary is neither saved nor offered for
  download (FR-025).
- Q: When every member of the panel fails, should the local model answer or summarize alone? → A:
  Yes: the local model answers or summarizes alone, and every member's failure is listed; when it
  was a member itself, the request ends with an error that lists every failure (FR-024).
- Q: When one member fails and only the other's answer is left, should the synthesizer still write
  the final answer from it? → A: Yes: it writes the final answer or summary from the one left,
  checking it against the passages or the chapter (FR-023).
- Q: While the members are writing, should their answers stream live into the Chat tab, each in
  its own box? → A: Yes: each member's answer streams into its own box as it is written, then the
  synthesis streams into the main one; `ask` prints the members' answers whole (FR-016).
- Q: With the flag on, when `.env` names a model the app doesn't offer, should the app refuse to
  start? → A: Yes: it refuses to start, naming the setting, the name and the models offered, as it
  does for a name that two providers offer (FR-003).

### Session 2026-12-07 (after the owner checked the tabs)

- Q: How should the tabs show the members' answers and summaries? → A: The owner found that the
  Chat tab didn't say which model wrote each member's answer, and that the Summarization tab didn't
  show who wrote the summaries or the members' summaries. Each member's answer or summary goes in an
  accordion of its own, titled with its model, closed until opened; only the final one is open; and
  each member's answer or summary downloads beside the final one's download, which stays the main
  button (FR-015, FR-016, FR-021, FR-025).

### Corrections from the requirements checklist, 2026-12-06

The owner asked for the checklist to be resolved
(`checklists/data-sharing-synthesis-and-measurement.md`), as 012's was. Two of its items were the
owner's to decide; the agent took the defaults below, which stand unless the owner says otherwise:
- **No deadline for slow members** (CHK023). The panel waits for every member. A silent one is
  given up on after its profile's time, and one that keeps writing is bounded by its token limit
  (Assumptions).
- **What the measurement must show** (CHK027). The README may say that the ensemble answers or
  summarizes better than its synthesizer alone only when at least one metric is better, by an
  interval that excludes zero, and none is worse. Otherwise it says what moved, and claims nothing
  (FR-032). This fixes the rule before the run, as `specs/002` fixed its own.

The rest the agent settled, each with a change here or in the plan's documents, which the
checklist's items name:
- **What is sent** (FR-008, FR-009, FR-011, FR-013, FR-019, FR-035):
  - the synthesizer's input is a closed list, for answers and for summaries, never a member's
    reasoning;
  - the notice names what may be sent as the most that can go, and the models actually used;
  - a reply check stays with its member's own provider;
  - one provider's output going to another, and each provider's terms on its outputs, are in the
    README.
- **The synthesis** (FR-012 to FR-016, FR-019, FR-020):
  - it gets the answering prompt's rules, partial answers included;
  - a number matching no passage supports nothing;
  - "mentioning the drafts" and "contradicting each other" are defined;
  - its limits are its task's, and a reply that stopped at its limit, a member's or the synthesis's,
    is said as such;
  - the abstention speaks for no member;
  - the claim check runs on the final summary, by the synthesizer.
- **Waiting and failing** (FR-011, FR-016, FR-024, Edge Cases, Assumptions):
  - a box says that its member is writing until its first words;
  - an abandoned request asks no synthesizer, and an interrupted command stops at once;
  - the local model alone gets its own passages;
  - two requests at once are independent;
  - the members of one provider share its client, which the integration tests prove.
- **The measurement** (FR-031, FR-032):
  - the panel, the window, the baseline and the judge are fixed before the run;
  - the comparison that decides is the ensemble against its synthesizer alone;
  - the rows are read for what was kept, dropped or added;
  - costs, the seed and shared answers are recorded.
- **Records** (FR-026, FR-028, FR-029, FR-035, FR-036, FR-039):
  - the Research tab shows the members' prompt;
  - a saved record holds its outcome;
  - `reindex-all` keeps a synthesized summary, and writes again one that the local model wrote
    alone, as it does after failed fallbacks;
  - the README tells what a startup refusal costs, and to check a model before picking it;
  - prompt changes are recorded with the reply that caused them.
- **Criteria** (SC-001, SC-002, SC-004, SC-005, SC-007, SC-012):
  - the commands' output is compared but for the model's own words;
  - the members' prompt is where SC-002 is checked;
  - the order is drawn per request, and tested with seeds;
  - SC-005's cases are fixed;
  - the summaries' failure paths are covered.

## Requirements *(mandatory)*

### Functional Requirements

#### Configuration

- **FR-001**: The ensemble MUST be configured by three settings in `.env`, passed to the app's
  container: `ENSEMBLE_ENABLED`, the flag, which MUST take `true` or `false`, in any case, an unset
  or empty value reading as `false` and any other value stopping the app at startup;
  `ENSEMBLE_MEMBERS`, the default panel, a comma-separated list of model names; and
  `ENSEMBLE_SYNTHESIZER`, the default synthesizer, one model name. Spaces around a name and empty
  entries MUST be ignored, and names MUST be compared as written, case included, as the providers'
  allow-lists compare them (`specs/008` FR-001).
- **FR-002**: With the flag off, the app MUST look and work as it does without this feature, and
  MUST NOT read the other two settings, so that a panel left in `.env` changes nothing.
- **FR-003**: With the flag on, the app MUST check at startup, contacting no provider, that every
  member and the synthesizer is a model the app offers: the local model, or an allowed model of a
  configured provider; that the panel holds at least two models, none of them twice; and that the
  synthesizer isn't a member. When a check fails, the app MUST stop at startup, naming the setting,
  the name at fault, and the models offered (Principle I).
- **FR-004**: The sample environment file, `devtools/.env.sample`, MUST list the three settings, the
  flag `false` and the others empty, with comments saying what each holds, that the flag only offers
  the ensemble, which each request picks, and that setting or changing any of them takes `make up`,
  which recreates the app container and empties the library.
- **FR-005**: The ensemble MUST name models only through these settings and a request's choice:
  nothing in the code MUST name a model or a provider for it, or depend on which provider a member
  or the synthesizer belongs to (Principle I). A provider kind added later MUST be usable as a
  member and as the synthesizer as soon as its models are offered, with no change to the ensemble.

#### Choosing the ensemble, its panel and its synthesizer

- **FR-006**: With the flag on, the Chat and Summarization tabs' model choice MUST offer Ensemble
  after the single models, which it offers as today. The local model MUST stay preselected on every
  page load.
- **FR-007**: With Ensemble picked, the tab MUST show the panel and the synthesizer, filled in with
  the defaults, and MUST let the user change them under FR-003's rules: the members among the
  offered models, and the synthesizer among the offered models that aren't members. There MUST be no
  fallbacks to define: a member that fails isn't replaced (FR-023). A change MUST hold for the
  requests made from that tab until the page is loaded again, MUST NOT change the other tab, and
  nothing MUST keep it across page loads, restarts or commands (`specs/008` FR-009).
- **FR-008**: The `ask` and `summarize` commands MUST take `--ensemble`, which asks the ensemble
  with the defaults, and `--member`, repeated, and `--synthesizer`, which replace the defaults for
  that run, each its own only: members given without a synthesizer keep the default synthesizer,
  and the reverse. `--member` and `--synthesizer` MUST need `--ensemble`, and `--ensemble` MUST NOT
  be combined with `--model` or `--fallback`. With the flag off, `--ensemble` MUST be refused,
  saying that the ensemble isn't enabled. A panel or a synthesizer that breaks FR-003's rules MUST
  be refused before anything is searched or sent, with the models offered. Each of these refusals,
  a combination of options included, MUST be the service's, as every rule of a choice is (FR-038).
- **FR-009**: Before a request, the tab MUST say what will go to which providers, naming the models
  that the request will use: the question and the passages found, in the Chat tab, or the chapter's
  text, in the Summarization tab, to each member, named with its provider; then the members'
  answers or summaries, with the question and the passages or with the chapter's text, to the
  synthesizer, named with its provider; and what happens when a member, every member or the
  synthesizer fails (FR-023 to FR-025). What a request may or may not send, such as the chapter's
  text to a summary's synthesizer, which goes only when it fits beside the summaries, MUST be named
  as what may be sent: the notice gives the most that can go, and the report says afterwards
  whether it went (FR-021). A local model in either role sends nothing anywhere, and the notice
  MUST say that it runs locally. The commands MUST say the same on standard error before anything
  is sent.

#### Answers from the ensemble

- **FR-010**: A question asked of the ensemble MUST go through one search, the same as for a single
  model, for the same books, chapter and language. The passages MUST be fitted once, for the members
  and the synthesizer together: each of them MUST get the same passages, numbered the same way, and
  none of their prompts MUST be cut (Principle V). A local model in either role narrows that list
  to what its window holds, a local synthesizer's once the members' answers are set aside, so
  adding the local model can cost the cloud members passages: the Research tab's count of passages
  in the context shows it, and the README says so (FR-035).
- **FR-011**: Each member MUST answer as a single model does: through the same prompt, its reply
  read the same way, with its citations normalized and resolved, the numbers that match no passage
  counted as invented, the no-evidence marker, and its profile's abstention check. That check, when
  the profile asks for one, goes to the member's own provider, with the question and the member's
  reply, and needs no line of its own in the notice: it sends that provider only what the provider
  was sent or wrote. The members MUST be asked at the same time, so that the panel takes as long as
  its slowest member, not as long as all of them together. A request abandoned midway, its page
  closed or its command interrupted, MUST NOT ask the synthesizer if it hadn't yet. The members
  already asked are billed for what they did: in the tab, they run to their end, and their outcomes
  are logged (FR-034); an interrupted command MUST stop at once, without waiting for them.
- **FR-012**: When at least one member answered, and every member that answered abstained, the
  answer MUST be an abstention, shown as one, and the synthesizer MUST NOT be called. The
  abstention MUST say only that no member found the answer in the passages, in the language the
  members were asked to answer in: what each member's
  abstention says the passages do hold stays in its accordion, under its own name (FR-015). When no
  member answered, FR-024 applies.
- **FR-013**: When at least one member's answer isn't an abstention, the synthesizer MUST be given
  the question, the members' passages, numbered as they got them, and the members' answers, and
  nothing else. Each answer goes as its text was read, its citations included and its marker
  removed, an abstention marked as one, and one that stopped at its token limit marked as such,
  under a letter, in an order drawn for each request and recorded with the answer. No member's
  name, provider, prompt, reasoning, time or token count goes with it. The synthesizer MUST be told
  the answering prompt's rules, in the same words where they apply (contracts/prompts.md): to base
  every statement on the passages and keep only what they support, to settle a disagreement by
  them, to keep what the author states apart from what it infers, to preserve the author's meaning,
  to answer the part of the question that the passages answer and say what is missing, to cite the
  passages by their numbers, to write in the language asked for, and to open with the no-evidence
  marker when the passages don't answer the question. It MUST also be told that a number matching
  no passage supports nothing, and not to mention the answers, their letters or who wrote them: the
  synthesis reads as one answer to the question, and any reference to the drafts as such, such as
  "Answer A", "both answers" or "the drafts", is a mention. Its prompt MUST be fitted to its context
  before it is sent; one that doesn't fit MUST NOT be cut, and counts as the synthesizer failing
  (FR-025).
- **FR-014**: The synthesizer's reply MUST stream as it is written, in the Chat tab and in `ask`,
  and MUST be read as any answer is: its citations normalized and resolved to the passages it was
  given, the numbers that match none counted as invented, the no-evidence marker, and its profile's
  abstention check. It MUST have the question-answering task's limits, with its profile's room for
  reasoning when it is a cloud model, as a member has. A synthesis that stops at its limit with
  text in it is the final answer, shown with a warning that it stopped at its token limit.
- **FR-015**: Beside the final answer and its sources, the Chat tab MUST show each member's answer:
  its model and provider, its text and its sources, whether it abstained, failed and why, or
  stopped at its token limit, its time, and its tokens. `ask` MUST print the same after the final
  answer and its sources. In the tab, each member's answer MUST be in an accordion of its own, in
  the panel's order, titled with its model, its provider and how it ended, and closed until the
  reader opens it, so that only the final answer is open. Under the final answer, a button MUST
  download it as a Markdown file, the question its title, its sources listed, and a closing note
  naming the synthesizer and the members whose answers it drew on, or the local model and the
  members that failed; each member's accordion MUST have a button that downloads that member's
  answer the same way, its file's name and note naming its model. A file is offered only for an
  answer a model wrote: not for an abstention of every member, not when nothing was retrieved, and
  not for a member that failed. The download is built only with the flag on, and also offers a
  single model's answer then, so that the button never sits disabled after an answer.
- **FR-016**: In the Chat tab, each member's answer MUST stream into its accordion as it is
  written, as a single model's answer streams today, and the synthesis MUST then stream into the
  main box. Until a member's first words arrive, its accordion's title and its text MUST say that
  the member is writing, so that waiting can be told from failing. A member that fails after part of
  its answer arrived MUST have that text withdrawn from its accordion, which says why it failed
  (`specs/008` FR-018). The tab's
  status MUST say, as it happens, each member that answered, abstained or failed, and when the
  synthesizer starts. `ask` MUST say the same on standard error, and doesn't stream the members: a
  terminal can't show two streams side by side, so it prints them where FR-015 says.
- **FR-017**: Nothing that is shown or recorded MUST score, rank or judge the members' answers: a
  verdict would first have to prove itself on cases with a known answer (Principle VI).

#### Summaries from the ensemble

- **FR-018**: Each member MUST write its whole summary as a single model does (`specs/008` FR-012):
  the same types, languages, steps and limits, its statements cited by lookup. The members MUST work
  at the same time, and the progress, in the tab and in `summarize`, MUST name the member each step
  belongs to.
- **FR-019**: The synthesizer MUST be given the members' summaries and, when it fits its context
  with them, the chapter's text, and nothing else. Each summary goes as its model wrote it, without
  the citations and the references that lookup added, under a letter, in an order drawn for each
  request and recorded; no member's name, provider, prompt, reasoning, time or token count goes
  with it. It MUST be told to write a summary of the type asked for, with its sections, about its
  target length, in the language asked for, without citations; to keep only what the chapter
  supports; not to mention the summaries, their letters or who wrote them; and, when it doesn't
  have the chapter, to leave out what the summaries contradict each other on: incompatible facts
  about the same thing, such as two dates, names or figures, not a difference of emphasis. It MUST
  have the type's final limit, with its profile's room for reasoning when it is a cloud model, and
  a synthesis that stops at its limit is the final summary, reported as a step at its limit is
  today (FR-021). Its prompt MUST be fitted to its context before it is sent: the chapter's text is
  left out first, and the members' summaries are never cut; when they don't fit without it, that
  counts as the synthesizer failing (FR-025).
- **FR-020**: The final summary MUST be cited by lookup, as every summary is: each statement
  matched against the chapter's chunks, and one close to no passage left uncited and counted
  (Principle VII). With `verify_claims` on, the synthesizer MUST check the final summary against the
  passages it cites, as a single model checks its own, and each member's summary gets its own
  check, as a single model's does (FR-018).
- **FR-021**: The Summarization tab's report and `summarize`'s MUST name the synthesizer and each
  member with its provider, its outcome and its steps, and, for each cloud model, the tokens read
  and generated, failed attempts included (`specs/008` FR-022); and MUST say whether the synthesizer
  read the chapter. The tab MUST show each member's summary, with its own report, in an accordion of
  its own, in the panel's order, titled with its model, its provider and how it ended, and closed
  until the reader opens it; `summarize` MUST print them after the final summary. The downloaded
  file's closing note MUST name the synthesizer and the members. Each member's accordion MUST have a
  button that downloads its summary as a single model's downloads, its file's name ending with its
  model's name, and its closing note naming its model as a member of the panel; a member that failed
  has no file.

#### Failures

- **FR-022**: A member and the synthesizer MUST fail as a model of a sequence does (`specs/008`
  FR-017), with the same retries, a model silent for its profile's time being given up on. A reply
  cut off by its token limit with text in it, and an abstention, MUST be answers, not failures. The
  panel MUST wait for every member, with no deadline of its own.
- **FR-023**: A member that fails MUST be said as it happens and in the reports, with its provider
  and why, and MUST NOT be replaced. The panel MUST go on without it: the synthesizer writes from
  the answers or summaries there are, even one.
- **FR-024**: When every member fails, the local model MUST answer or summarize alone, as it ends
  every sequence, unless it was a member, and the tab and the command MUST say that every member
  failed, each with why, and that the local model answered. It answers from the same search, with
  the passages it would get alone, fitted to its own window as a single request's are, since no
  member or synthesizer shares them any more. When the local model fails too, or was a member, the
  request MUST end with an error that lists every failure: the members' in the panel's order, then
  the local model's.
- **FR-025**: When the synthesizer fails, a synthesis too long for its context and one that its
  provider declines included, the members' answers or summaries MUST stand, shown and printed as
  FR-015 and FR-021 have them, and the tab and the command MUST say that the synthesizer failed,
  with its provider and why, and that no final answer or summary was synthesized. Nothing MUST
  replace the synthesizer, and no final answer or summary MUST be offered for download, nor a
  summary saved. Each member's answer or summary stays downloadable from its accordion: it is that
  model's own, named as such (FR-015, FR-021).

#### The Research tab and the checks

- **FR-026**: For an ensemble answer, the Research tab MUST name the synthesizer as the model that
  wrote it, with its provider, and list each member with its provider, its outcome, its time and its
  tokens. Its final context MUST be exactly what was sent to the synthesizer, with which member each
  letter stood for, and its reasoning the synthesizer's, as its provider returned it. It MUST also
  show the members' prompt, as it was sent: one prompt, the same for every member (FR-010, FR-011).
  The retrieved passages and their scores MUST be the search's, as today. When the synthesizer
  wasn't called (FR-012) or failed (FR-025), the tab MUST say so, and list the members; when no
  passage was found, or none fitted, it MUST say that no model was asked, as today.
- **FR-027**: With the flag on, `doctor` and the Research tab's checks MUST show the default panel
  and synthesizer, and MUST contact no provider for them beyond the checks they make today.

#### Saved and regenerated summaries

- **FR-028**: A saved ensemble summary MUST record the ensemble's outcome, synthesized or the local
  model alone; the synthesizer and each member, with its provider and outcome; the failures, with
  why; which member each letter stood for; whether the synthesizer read the chapter; and, for each
  cloud model, the tokens read and generated, failed attempts included (`specs/008` FR-022). The
  members' summaries MUST NOT be saved: they are shown and printed (FR-021), and saving keeps the
  final summary and its record.
- **FR-029**: Regenerating the saved summaries in `reindex-all` MUST leave a summary that a
  synthesizer wrote as it was, byte for byte, whichever model the synthesizer was, MUST call no
  model for it, and MUST list it as not written again, with its synthesizer and members, as a cloud
  summary is listed (`specs/008` FR-023). A summary that the local model wrote alone, after every
  member failed (FR-024), MUST be written again with the local model, as a local summary written
  after failed fallbacks is today. Summaries saved before this feature MUST read as before.

#### Measurement

- **FR-030**: An experiment MUST be able to define an ensemble variant, whose members and
  synthesizer are local models with a profile in `config/models.yaml`, under FR-003's rules, and run
  it on the generation and summary benchmarks like any variant, in `benchmarks/workspace`
  (Principle II). A variant that names a cloud model as a member or as the synthesizer MUST be
  refused before the run starts, with no request to any provider (Principle I).
- **FR-031**: An ensemble variant's result MUST record, for each member and for the synthesizer,
  what a single model's result records, its digest and quantization included; the seed that the
  letters' order was drawn from, and how it was drawn; and whether a member's answers or summaries
  were shared with the variant that runs that model alone in the same run. Its rows MUST hold each
  member's answer or summary beside the synthesis, with which letter each was, so that their reading
  can tell what the synthesis kept, dropped or added; and the tokens that each member and the
  synthesizer read and generated, and their time, so that a difference in quality can be weighed
  against what it cost (Principle VI).
- **FR-032**: The feature MUST be measured, before its pull request, by one run of two experiments
  fixed before they run (research.md R11): the members `gemma4:12b` and `qwen3.5:9b`, the
  synthesizer `gpt-oss:20b`, outside the panel as the owner's is, and each of the three alone, every
  variant at a 16K window, on the generation and summary benchmarks, judged by the earlier
  experiments' judge, `gpt-oss:20b`, through `benchmark-report --baseline`.
  - **The comparison that decides** is the ensemble against its synthesizer alone, `gpt_oss_20b`.
    Both are written by the judge's own model, so its preference for that model's text cancels
    there. The comparisons against each member alone are reported, and read as favoring the
    ensemble.
  - **The rows MUST be read** for the claims each synthesis kept, dropped or added from its
    members, for the right answers it lost that a member had, and for its length beside theirs. The
    reading is recorded with the run in `docs/benchmark-results.md`, whatever it shows.
  - **What the README and the interface may claim.** They MAY say that the ensemble answers or
    summarizes better than its synthesizer alone only when that run shows at least one metric
    better, by an interval that excludes zero, and none worse. For answers, the metrics are
    faithfulness, answer correctness, answer relevance, citation accuracy, language consistency and
    abstention quality; for summaries, argument coverage, concept preservation, factual
    consistency, coherence, completeness and citation traceability. Otherwise they say what the run
    found, naming the metrics that moved, and claim nothing (Principle VI).

#### What stays as it is

- **FR-033**: With the flag off, or with a single model picked, the app MUST work as on `main`: the
  search, the single-model prompts, requests and sequences, ingestion, the index, its fingerprint
  and the catalog. No reindex MUST be needed (Principles II and III).

#### Records

- **FR-034**: Each member's and the synthesizer's attempt MUST be logged with its provider, its
  model, its outcome and its tokens, and never with a key or the text of a book, a question or an
  answer (`specs/008` FR-020).
- **FR-035**: `README.md` MUST say:
  - what the ensemble is, and how it answers and summarizes;
  - its three settings; that the flag only offers it and each request picks it; that changing any
    of them takes `make up`, which empties the library; and that a fault in them stops the app at
    startup, so that fixing it takes another `make up`, which empties the library again;
  - how to change the panel and the synthesizer in a tab and with `--member` and `--synthesizer`,
    and which models may take each role, a model being trusted in either only once it has passed
    the integration tests (FR-039);
  - what each request sends to which providers. The synthesizer receives the members' answers or
    summaries, so one provider's output goes to another, and each provider's terms, which the README
    already links, govern its outputs as well as what it is sent;
  - that a local model in the panel or as the synthesizer can narrow every member's passages
    (FR-010);
  - what happens when a member, every member or the synthesizer fails;
  - what it costs and how long it takes, and that the members already asked are billed even when
    the request is abandoned (FR-011);
  - that each of the panel's answers is shown in its own accordion, closed under the final answer,
    unscored;
  - what the measurement found, and that the cloud panel isn't measured;
  - that anyone who can open the interface, or call its API, can spend every key that a request
    uses.
- **FR-036**: `docs/decisions.md` MUST record:
  - why a panel and a synthesizer, in one round, and not debate or a judge's pick;
  - why the synthesizer reads the passages, sits outside the panel, and gets the answers anonymous
    and shuffled;
  - why no score is shown;
  - why an abstention of every member skips the synthesizer;
  - how failures are handled, and why;
  - why a summary may come from a synthesizer and several members, departing from `specs/008`
    FR-019, and why its record stays true;
  - why benchmarks measure local ensembles only, the rule fixed for reading the run, and what the
    run found;
  - which real models the synthesis was checked on, with what they write, and each change to the
    synthesis prompts made after those checks, with the reply that caused it (Principle V);
  - the plan's own choices.
- **FR-037**: The history MUST NOT be edited: the delivered specs, `specs/001` to `specs/012`
  (Principle VIII).

#### Constraints from the constitution

- **FR-038**: The tabs and the commands MUST only read the choice, the panel and the synthesizer,
  and show what the services return. Which models may take each role, FR-003's rules, the notices,
  asking the members, the synthesis, the failure rules and every other rule above MUST live in the
  services (Principle IV).
- **FR-039**: The synthesis prompts, and how the synthesizer's replies are read, MUST be checked on
  the real models through `make test-integration`: each allowed cloud model, and the stack's local
  model, as the synthesizer, and the default panel and synthesizer end to end, a provider's cases
  being skipped when its settings aren't set (Principle V). A model allowed later is trusted as a
  synthesizer once it has passed them. The app doesn't record which models have, and lets any
  offered model take either role, so the README says to run a model through the integration tests
  before picking it (FR-035).

### Key Entities

- **Ensemble**: the way of answering that this feature adds: a panel and a synthesizer, offered when
  the flag is on, and picked per request.
- **Ensemble settings**: the flag, the default panel and the default synthesizer, in `.env`.
- **Panel**: two or more offered models, the members, which answer the same request on their own, at
  the same time.
- **Member**: one model of the panel, with its provider, and, for each request, its answer or
  summary and its outcome, answered, abstained or failed with why, with its time and, for a cloud
  model, its tokens.
- **Synthesizer**: an offered model outside the panel, which writes the final answer or summary from
  the members' and from the passages or the chapter.
- **Ensemble answer**: each member's answer, which member each letter stood for, the outcome, and
  the final answer. The final answer is the synthesizer's; an abstention when every member that
  answered abstained; the local model's when every member failed; today's answer saying so when
  nothing was retrieved; and none when the synthesizer failed, the members' answers then standing
  alone (data-model.md, `EnsembleAnswer.final`).
- **Ensemble summary**: a summary as today, the synthesizer's, with each member's summary and
  report, and whether the synthesizer read the chapter; saved, it keeps FR-028's record.
- **Ensemble variant**: an experiment's variant whose members and synthesizer are local models.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With the flag off or unset, the Chat, Summarization and Research tabs look and work as
  on `main`. `doctor` and `reindex-all` print, line for line, what they print on `main`, and `ask`
  and `summarize` print the same lines but for the model's own words, which vary from one run to
  the next on `main` too. In the unit tests, with fake models whose words are fixed and which count
  their calls, a session of single-model questions and summaries makes the same calls, with the
  same prompts, and prints the same lines, as on `main`.
- **SC-002**: With the owner's settings, a question about one chapter, asked with Ensemble in the
  Chat tab and with `ask --ensemble`, gets one synthesized answer, every citation of which resolves
  to a passage that both members were given, with both members' answers shown or printed beside it.
  What reaches each member's provider is the Research tab's members' prompt, and what reaches the
  synthesizer's is its final context: nothing else from the library.
- **SC-003**: In the unit tests, with fake members that take 2 s and 3 s to answer, the synthesizer
  is asked less than 3.5 s after the search, not after 5 s: the panel waits for its slowest member,
  not for all of them in turn.
- **SC-004**: In the unit tests: when every member abstains, the answer is an abstention and the
  synthesizer receives no request; when one abstains and the other answers, the synthesizer receives
  both answers; the synthesizer's prompt holds the question, the passages numbered as the members
  got them, and the members' answers without any model's or provider's name, in the order drawn for
  that request and recorded with it: with a generator seeded to draw B before A, the prompt and the
  record put B first, and with one seeded the other way, A first; and a synthesis too long for its
  model's context is never sent.
- **SC-005**: With the providers' settings exported, `make test-integration` runs each allowed cloud
  model, and the stack's local model, as the synthesizer, on an excerpt and answers written for the
  test:
  - two answers that agree, whose synthesis cites the passages that hold them;
  - an answer with a claim that the passages lack, a name the test looks for, beside one without
    it, whose synthesis leaves the name out;
  - an abstention beside a supported answer, whose synthesis keeps the answer;
  - a case asked in Portuguese, synthesized in Portuguese;
  - two summaries, whose synthesis keeps the type's sections and writes no citation;
  - two summaries that give different years for one event, without the chapter, whose synthesis
    gives neither year.

  No synthesis holds a mention of the drafts that the cases' list names ("Answer A", "both
  answers", "the drafts", and their Portuguese); every citation resolves to a passage given; and
  none stops at its token limit. The tests also run one question and one summary through the default
  panel and synthesizer, and, when a provider allows two models, those two as members at once. All
  pass; without a provider's settings, its cases are skipped. What a synthesis keeps beyond these
  cases, such as an inference stated as fact or a claim made stronger, is what the benchmark's
  faithfulness measures, on the local ensemble (FR-032).
- **SC-006**: A chapter summarized with Ensemble in the tab and with `summarize --ensemble --save`:
  the report names the synthesizer and both members, with their steps and, for cloud models, their
  tokens, and says whether the synthesizer read the chapter; every statement of the synthesis is
  cited by lookup or counted as without a source; and the downloaded file's note names all three.
  `reindex-all --regenerate-summaries` then asks no model for it, leaves it byte for byte, and lists
  it with its models.
- **SC-007**: In the unit tests: a member that fails is said, with its provider and why, and the
  synthesis is written from the other member's answer; when every member fails, the local model
  answers alone, and every failure is named; and when the synthesizer fails, both members' answers
  are shown with its failure, and no final answer is synthesized. For summaries: a member that fails
  midway through map-reduce is said with its step and the tokens it spent, and the synthesis is
  written from the other's; a synthesis without the chapter is reported as such; when every member
  fails, the local model summarizes alone; and when the synthesizer failed, no final summary is
  saved or offered for download, and each member's summary is still offered under its model's name.
- **SC-008**: In the unit tests and in the tabs: a panel or synthesizer changed in one tab is used
  by that tab's requests only, and a page load brings back the local model and the defaults;
  `--member` and `--synthesizer` replace the defaults for one run; a panel of one model, a name
  given twice, a synthesizer among the members, or a name not offered is refused before anything is
  searched or sent, with the models offered; and the same faults in `.env`, or a flag that is
  neither `true` nor `false`, stop the app at startup, naming the setting.
- **SC-009**: In the unit tests, a fake provider kind, registered only in the container's list of
  provider kinds, serves as a member and as the synthesizer, in both tabs and both commands, with no
  change to the ensemble.
- **SC-010**: The measurement run of FR-032 is recorded in `docs/benchmark-results.md`, each
  interval read as Principle VI reads it, and the rows read; and an ensemble variant that names a
  cloud model is refused before the run starts, with no request to any provider.
- **SC-011**: After a session with the ensemble, failures included, a search of the logs, the saved
  summaries, the benchmark results and the page finds no API key, and the logs hold no text of a
  book, a question or an answer.
- **SC-012**: `make lint-check` is clean, and `make test` passes, with unit tests for: the settings,
  with the flag on, off, unset and invalid, and every refusal of FR-003; the choice, its changes in
  each tab, and the commands' options; the notices; members asked at the same time, each streaming
  into its own accordion, titled with its model, which says that it is writing until its first
  words, and a failed member's text withdrawn; the files the tabs download, the final one's and each
  member's, and when there is none; a reply that stopped at its token limit, a member's or the synthesis's, said as such; a
  request abandoned midway, which asks no synthesizer; the abstention rule; the synthesis prompts,
  for answers and for summaries, with and without the chapter; the reading of the synthesis; every
  failure of FR-022 to FR-025; the Research tab, the members' prompt included; `doctor`'s rows of
  FR-027; the log events of FR-034; the saved record, and the regeneration, which keeps a
  synthesized summary and writes a local one again; and ensemble variants, their costs, seed and
  shared answers recorded, and their refusal of cloud models.

## Assumptions

- **One person, on this machine.** As today, the owner uses the app alone, published on loopback by
  default. Anyone who can open the interface, or call its API, can spend every key, and an ensemble
  request spends several: the README says so where it explains `GRADIO_BIND_ADDRESS`.
- **The settings take a new container.** A change to `.env` reaches the app only when `make up`
  recreates its container, which empties the library. So the flag is set once, and picking Ensemble
  for a request is the switch that sends anything.
- **The app needs no network to start.** The settings are checked against the allow-lists at
  startup, and no provider is contacted then.
- **No deadline for slow members**, an owner default (Corrections from the requirements
  checklist). The panel waits for every member, with no deadline of its own (FR-022). A member
  silent for its profile's time is given up on, and one that keeps writing is bounded by its token
  limit: the longest wait is the slowest member's time to reach its limit, then the synthesis's.
  With the owner's members, the wait is Opus's, and a deadline would drop an answer already billed.
  A measured wait can bring the question back.
- **Members of one provider share its client.** Each provider builds one client for its models, so
  two members of one provider use it at the same time. No SDK documents whether that is safe; each
  looks built for it (research.md R3). The integration tests run two of one provider's models as
  members at once (SC-005); if that fails, each member gets a client of its own, a change to the
  providers that `docs/decisions.md` records.
- **The synthesizer follows the answering prompt's conventions**, numbered citations and the
  no-evidence marker, since it gets the same passages. SC-005 checks it on the real models. A prompt
  that has to change for one model is a decision of its own (Principles V and VI).
- **Judges' biases.** Models that judge text are known to favor their own, the first one shown, and
  the longest. The synthesizer is outside the panel, and the answers reach it anonymous and
  shuffled; their lengths can't be hidden, which the reading of the benchmark's rows watches for
  (FR-032). The benchmark's own judge, `gpt-oss:20b`, may likewise favor a synthesis written by its
  own model: FR-032 decides on the ensemble against its synthesizer alone, both written by that
  model, and reads the other comparisons as favoring the ensemble.
- **A summary can now come from several models.** `specs/008` FR-019 keeps a summary to one model so
  that its record stays true. An ensemble summary's record names the synthesizer and every member,
  so it stays true, and `docs/decisions.md` records the departure (FR-036).
- **Cost and time.** An ensemble request bills each cloud member, the synthesizer, and the
  abstention checks of members whose provider's profile asks for one, Anthropic's; and a summary's
  synthesizer reads the chapter again. The owner's setup waits for Opus's answer, then for Neon's
  synthesis, which took 18 to 32 s on plain answers in its checks, once 83 s: about a minute per
  answer. The app shows tokens where it shows them today, and estimates no cost.
- **Google may decline a synthesis** that repeats its source too closely, since the synthesizer
  reads the book's passages: that is the synthesizer failing (FR-025).
- **One local model is offered.** The app offers `llm.model` only, so a panel in the app holds at
  most one local model, while benchmarks build every local model that their variants name. Offering
  several local models in the app, such as a local Qwen, is a feature of its own.
- **The cloud panel isn't measured.** Benchmarks run local models only (Principle I), so whether the
  owner's panel beats `claude-opus-5-5` alone stays unknown: the integration tests check how the app
  reads the real models, not the quality of what they write.
- **The local synthesizer's window.** The local model's 8K window holds the synthesis of two short
  answers, and not much more. The benchmark's local synthesizer runs at the 16K window that
  benchmarks can set, up to `generation.context.max_size` (FR-032).
- **Summaries still appear whole**, as today: only answers stream.
- **The members' summaries are shown, not saved**: saving keeps the final summary and its record
  (FR-028).
- **The tabs' wording is in the contracts**, which the plan writes; the spec says what the labels
  and the notices must convey.
- **The steps that `AGENTS.md` adds apply**: the feature adds prompts and reads a new kind of model
  output, so it runs clarify, checklist and analyze.
- **The release**: a feature, so the pull request is titled `feat:`, and its merge makes a minor
  release, v0.13.0 unless another release comes first. Nothing that a user relies on breaks:
  single-model requests, their records and the commands stay as they are.

## Results of the implementation, 2026-12-06

The implementation is on `feat/llm-ensemble`, from `main` at `25bc1d8` (v0.12.0). `.env` allows
one model per provider: `claude-opus-5-5`, `gpt-6.2-sol` and `gemini-4-neon`. The integration tests
of the synthesis ran first, from the host (`quickstart.md` § 2), with the providers' settings and
the owner's ensemble exported: `ENSEMBLE_MEMBERS=claude-opus-5-5,gpt-6.2-sol` and
`ENSEMBLE_SYNTHESIZER=gemini-4-neon`. The checks on the stack then ran on the running stack, which
kept the owner's *A Era das Revoluções* as `book_001`. `main`'s `doctor` output was saved, the
branch's `app/` and `config/` were copied in, and the app was restarted. The ensemble's settings
were passed to each command (`docker compose exec -e`). The measurement ran on the same stack, with
`gemma4:12b` and `qwen3.5:9b` pulled into its Ollama. On 2026-12-07 the stack was rebuilt from
the branch, which emptied the library: the owner set the three settings in `.env`, recreated the
app, added `book_001` back, 831 chunks, and checked the tabs in the browser (T056, T057). After the
accordions and the downloads (T060 to T066), the image was built again, `book_001` added back again,
and the owner checked the tabs again (T067). By then the owner had swapped the panel in `.env`,
without a change to the code: `gemini-4-neon` and `gpt-6.2-sol` as the members, and
`claude-opus-5-5` as the synthesizer.

- **SC-001: pass.** The flag was unset in the container. `doctor` printed what `main`'s had printed,
  line for line, except the GPU's memory in use, which moves between runs on `main` too.
  `ask --ensemble` was refused with "The ensemble isn't enabled: …" and status 1. In the unit tests,
  the existing tests of both services, the tabs, the commands and `doctor` pass unchanged: the
  files that gained tests gained only tests and their imports, and `test_model_choices.py` has no
  diff. With the flag off, the Chat and Summarization tabs, the `ask` endpoint and `doctor`'s rows
  are as before (`test_with_the_ensemble_off_…`). The tabs with the flag off weren't compared with
  `main`'s in the browser: the unit tests and `doctor` stand for them.
- **SC-002: pass with the commands.** A question on the app's chapter 9 was answered by Sol in
  4.5 s and by Opus in 8.8 s, both members asked at once, and Neon synthesized it in Portuguese in
  38.8 s from the start. Its citations resolved to the passages that both members were given, and
  both answers were printed beside it, under their letters: Sol's A, Opus's B. In the unit tests,
  the Research tab shows the members' prompt, as sent, apart from the synthesizer's final context,
  and the synthesizer gets the question, the passages and the answers, and nothing else. In the
  Chat tab, the owner's first check, on 2026-12-07, found the ensemble working, but the members'
  answers named no model: the correction "The members' answers and summaries are in accordions"
  says why. The second check, on the rebuilt image, passed: each member's answer in an accordion
  titled with its model, closed, the synthesis open, the Research tab, and the downloads; in the
  owner's words, "Everything works as defined."
- **SC-003: pass, in the unit tests.** With fake members that take 2 s and 3 s, the synthesizer is
  asked less than 3.5 s after the request starts (`test_the_members_are_asked_at_the_same_time`).
- **SC-004: pass, in the unit tests**, each part with its own test: every member abstaining asks no
  synthesizer; an abstention beside an answer reaches the synthesizer, labelled; the prompt holds
  the question, the numbered passages and the anonymous answers, in the order drawn and recorded,
  B first or A first with the generator's seed; and a synthesis too long for its window is never
  sent.
- **SC-005: pass, with one case not run.** The answer cases: 17 passed and 3 skipped, in 53.9 s. Each
  of the four synthesizers, `claude-opus-5-5`, `gpt-6.2-sol`, `gemini-4-neon` and `gpt-oss:20b`,
  passed the four answer cases, and the owner's panel passed the question end to end. The summary
  cases: 9 passed, in 81 s, both cases on each synthesizer and the summary end to end. No synthesis
  mentioned the drafts, every citation resolved, and none stopped at its token limit. The 3 skipped
  are the case of two members of one provider, for each provider, since each allow-list holds one
  model: whether members of one provider can share its client stays unproven on the real models.
  On 2026-12-07, on the rebuilt stack, with the providers' settings and the owner's swapped panel
  exported, the whole integration suite passed: 75 passed, 51 skipped, none failed, in 9 min. The
  skips are the same 3 cases of two members of one provider; 43 cases of `test_generation.py` for
  `gemma4:12b` and `qwen3.5:9b`, which the rebuilt stack's Ollama doesn't hold, as the measurement
  had pulled them by hand; and 5 of `test_embedding.py` for `bge-m3`, not pulled either.
- **SC-006: pass with the commands.** `summarize --ensemble --save` on chapter 9 reported each
  member's progress, and the synthesis: "27 cited, 1 statements without a source, 51.9s,
  gemini-4-neon (Google), from 2 summaries with the chapter's text, 22970 tokens read and 3470
  generated". Its record holds the strategy `synthesis`, 62 of 62 chunks, `read_chapter: true`, and
  each member with its letter and tokens: Opus A, 34,463 read and 1,937 generated, and Sol B, 19,736
  and 798. `reindex-all --regenerate-summaries` then listed it as kept, "synthesized by
  gemini-4-neon, Google, from claude-opus-5-5 and gpt-6.2-sol", and wrote 0 of 0. Both of its
  files' checksums were unchanged. In the unit tests, the downloaded file's note names the
  synthesizer and both members. In the Summarization tab, the owner's first check found the members'
  summaries out of sight and no member named; the second, after the accordions, passed: the final
  summary, each member's in an accordion titled with its model, and the downloads, the final one's
  and each member's.
- **SC-007: pass.** On the stack, with `claude-no-such-model` as a member, it failed with "it doesn't
  know this model", and Neon synthesized Sol's answer alone, "from 1 answer". With it as the
  synthesizer, both members answered, both answers were printed with its failure, "…; no final
  answer was written.", and the command ended with status 1. Each of the criterion's cases, the
  summaries' included, has its unit test.
- **SC-008: pass with the commands and in the unit tests.** Each refusal ended the command with
  status 1: one member, a member twice, the synthesizer in the panel, `claude-opus-5.5`, which isn't
  offered, and `--member` without `--ensemble`. All but the last listed the models offered; that
  one said the panel belongs to the ensemble. Each startup fault
  stopped the command, naming its setting, with the running app untouched: `ENSEMBLE_ENABLED=maybe`,
  one member, and the synthesizer in the panel. Another panel, `gpt-oss:20b` and Sol with Opus
  synthesizing, replaced the defaults for one run. Its notice set the local model apart, said that
  every member failing ends the request, and the answer was synthesized from both answers. In the
  tabs, the owner reported the choice, the notice, the panel and the synthesizer working as
  `quickstart.md` § 6 gives them, in both checks of 2026-12-07.
- **SC-009: pass, in the unit tests.** A fake provider kind, registered only in the container's
  list, serves as a member and as the synthesizer in both tabs and both commands
  (`tests/unit/test_provider_kinds.py`).
- **SC-010: pass.** The run is recorded in `docs/benchmark-results.md`, Ensembles, after a sample of
  each experiment. Generation was `ensemble_generation_20261206T204648933383Z`, 3 h 19 min, and
  summarization `ensemble_summarization_20261207T000531154524Z`, 42 min. Each interval was read as
  Principle VI reads it, and the rows were read as FR-032 asks. By FR-032's rule:
  - **Answers were no better than `gpt_oss_20b`.** No metric was better, and language consistency
    was worse, −0.056 (−0.111 to −0.011), from FR-012's sentence in English (Corrections below).
    Answer relevance wasn't produced for any row (`iss-9bq`), so it was left out.
  - **Summaries were better.** Argument coverage was +0.147 (+0.042 to +0.256) and citation
    traceability +0.104 (+0.011 to +0.208), and no metric was worse. They were no different from
    `gemma4:12b` alone, on six chapters.

  A copy of the generation experiment whose panel named `claude-opus-5-5` was refused before
  anything ran, with status 1: "error: Variant ensemble: claude-opus-5-5 has no profile in
  llm_profiles. Benchmarks run local models only."
- **SC-011: pass on the stack.** After the checks, the failures included, a search found no key in
  the container's logs and library, and neither question's text in the logs. After the
  measurement, none of the three keys was in the benchmark results either, nor in the logs and the
  library. On 2026-12-07, on the rebuilt stack, the check was completed (T083): one question went to
  a panel of `gpt-oss:20b` and `claude-no-such-model`, which failed with "it doesn't know this
  model", and `gemini-4-neon` synthesized the answer. Both members' events and the request's were in
  the app's logs. A search inside the container then found none of the three keys in the logs, the
  library or the page, as `/`, `/config` and `/gradio_api/info` serve it, 347,347 bytes; and none
  of the question's text, the final answer's, the member's answer's, or the first 60 characters of
  200 lines of *A Era das Revoluções*, in the logs.
- **SC-012: pass.** `make lint-check` is clean, and `make test` ran 1,756 unit tests, all passing;
  1,772 after the accordions and the downloads of 2026-12-07, 1,778 after the convergence's
  tasks, T068 to T085, 1,789 after the second convergence's, T086 to T097, 1,808 after the
  third's, T098 to T108, 1,815 after the fourth's, T109 to T113, 1,825 after the fifth's,
  T114 to T117, 1,832 after the sixth's, T118 to T120, and still 1,832 after the seventh's, T121
  and T122, which added no test.

What the real models showed beside the criteria:
- **The token estimate.** Each provider counted the synthesis prompts as it counts a single
  prompt: Claude 1.53 to 1.63 times the app's `o200k_base` estimate, Google 1.12 to 1.18, OpenAI
  1.01 to 1.03, and `gpt-oss:20b`, against its own tokenizer, 1.09 to 1.19.
- **What each synthesis generated.** Every reply ended with `stop`. For an answer, reasoning
  included, Opus generated 102 to 185 tokens, Neon 128 to 363, Sol 30 to 53, and `gpt-oss` 59 to
  141. For a brief summary, Opus generated 510 and 476, Neon 2,226 and 1,109, mostly thinking, Sol
  278 and 222, and `gpt-oss` 528 and 357.
- **The wait is the synthesizer's.** On the stack, Neon's synthesis of the chapter 9 question took
  longer than both members together: 1,892 tokens generated, against Opus's 982 and Sol's 191.
- **No prompt changed** after the real models: `contracts/prompts.md`'s first wording passed every
  case, so no fallback was applied.

### Corrections during implementation

- **More of the services' steps became public** than the contracts first listed, with no change in
  behavior. Question answering made `search`, `stream_from`, `reply_stream`, `parameters`, `budget`
  and `fit_passages` public. Summarization made `style_of`, `chapter`, `summarize_with`, `write`,
  `write_from`, `save`, `attempt_record`, `tokens_record`, `summary_file`, `origin_of`,
  `final_limit`, `final_budget`, `cite` and `kept` public, and `SummaryRun` keeps the old `_Run` as
  an alias. The ensemble's summarizer gained public `synthesis_prompt()` and `write_synthesis()`,
  which the benchmark calls. `contracts/services.md` and `data-model.md` were brought in line.
- **`EnsembleAnswer.synthesis_messages`** keeps the synthesis prompt sent, whether its reply came or
  not, so the Research tab shows the synthesizer's final context even when it failed.
- **`PromptTooLongError`**, a new error in `app/errors.py`, is raised by the exact count of a
  synthesis prompt that doesn't fit, and ends the request as a synthesizer's failure.
- **The members' log events wait for their letters**, which are known only once every member has
  ended. `MemberLog` writes each event once: with its letter after the order is drawn, or, for a
  request abandoned before then, without one, from whichever thread ends last.
- **`PanelChoices.choose()`** takes the members as optional, so that `None` takes the default
  panel, as the synthesizer did.
- **A kept summary is listed with its models**: "synthesized by M, Provider, from a and b", in the
  library's listing and in `reindex-all`'s output.
- **The tests' fakes.** `tests/fakes.py`'s `FakeLLM` gained `delay`, `started` and `ended`. The new
  tests in `tests/unit/test_commands.py` name their models `ENSEMBLE_OFFERED`, since an `OFFERED`
  appended after the existing one shadowed it and broke 10 existing tests. The benchmark's tests
  count the abstention checks that the `gemma4` and `qwen3.5` profiles make.
- **An ensemble row's `total_seconds`** is the synthesis's own time; each member's time is in its own
  fields, and its replies are shared with the single variant of the same model.
- **A panel that abstains answers in its members' language.** The measurement found the
  ensemble's language consistency below `gpt_oss_20b`'s, −0.056 (−0.111 to −0.011). Its only
  losses were the five Portuguese questions on which both members abstained in Portuguese, and
  which FR-012's sentence then answered in English. The sentence is now written in the language
  the members were asked to answer in, in each of six languages, as the summaries' headings are,
  and in English for any other. FR-012, the interface contract, the README and
  `docs/decisions.md` say so, and 10 unit tests cover it, each sentence read by the benchmark's
  own language check. Replayed over the run's 16 rows where every member abstained, which no
  model wrote, language consistency is 1.000, no different from `gpt_oss_20b`'s.
- **The judge's answer relevance was produced for no row**, in any variant: RAGAS's relevance
  failed with "Event loop is closed". It is older than this feature, so the reading left relevance
  out, as Principle VI says. It is recorded as bead `iss-9bq`.
- **The single model's answer when nothing is retrieved is in English too**, whatever the
  question's language: `NOTHING_RETRIEVED`, older than this feature, which the ensemble's
  `nothing retrieved` outcome reuses as today. The benchmark never meets it, since every question
  retrieves passages. It is recorded as bead `iss-jxm`.
- **The members' answers and summaries are in accordions, and each downloads.** The owner checked
  the tabs on the stack: the Chat tab showed the members' answers without saying which model wrote
  each, and the Summarization tab didn't show who wrote the summaries or the members' summaries.
  Each member's box was a Markdown component labelled with its model, and Gradio 6's Markdown
  draws no label: its frontend never reads `show_label`, so the label reached nothing on screen,
  and the unit tests, which read the label from the component, passed. The members' summaries
  were in one accordion, "The panel's summaries", closed and named for no model. At the owner's
  request, each member's answer or summary is now in an accordion of its own, titled with its
  model, its provider and how it ended, closed until opened, so that only the final one is open.
  Each has a button that downloads that member's answer or summary as a Markdown file, named and
  signed for its model, beside the final one's download, which stays the main button. The Chat tab
  had no download: it gains one for the final answer, built with the flag on only, so that the tab
  is as it was with the flag off, and offering a single model's answer too, since a disabled button
  after an answer would look broken. FR-025 no longer withholds the members' summaries from
  download when the synthesizer fails: a member's summary is that model's own, and its file says
  so. FR-015, FR-016, FR-021, FR-025, SC-007, SC-012, stories 1 and 2 and the interface contract
  say so. The accordions, their titles and the four downloads were checked in Chrome, on fake
  models, before the owner's check on the stack.

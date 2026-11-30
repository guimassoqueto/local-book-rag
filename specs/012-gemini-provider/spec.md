# Feature Specification: Gemini models for chat and summaries, opt-in

**Feature Branch**: `feat/gemini-provider`

**Created**: 2026-11-28

**Status**: Draft

**Bead**: `iss-6ca`

**Input**: User description: "Gemini, from Google, as a third cloud provider for chat and summaries,
built on the structure specs/008-cloud-llm-providers delivered and specs/009-openai-provider
followed: a provider class of its own behind the same cloud provider interface, registered in
app/container.py's CLOUD_PROVIDERS next to Anthropic and OpenAI, a cloud_profiles.gemini profile in
config/models.yaml, and the same two settings the other providers have: GEMINI_API_KEY and
GEMINI_MODELS (comma-separated allow-list) in .env, passed to the app container. If either is
missing, no Gemini model is offered and the app works as if the provider didn't exist. Gemini's
models join the model choice and the fallback sequence exactly as Claude's and OpenAI's do: the
Chat and Summarization tabs, the ask and summarize commands (--model, --fallback), doctor and the
Research tab. Nothing else changes: the local model stays the default; embeddings, reranking,
benchmarks and judges stay local; prompts, retrieval, ingestion and the index stay as they are. The
provider uses Google's own SDK (google-genai) against the Gemini API, never Ollama's
OpenAI-compatible endpoint nor Gemini's OpenAI-compatible one. Its reading of the replies (stream,
stop reasons, citations, the no-evidence marker, reasoning) is checked on real Gemini models with
the owner's key, as Claude's and OpenAI's were."

**The owner's request, before the input above**: "now we will implement a third cloud model:
gemini from Google. We will have the same interfaces and functionality from the other models. The
.env variables will hold the same 2 variables (1 defining the model, and another defining the api
token)."

## Context

`specs/008-cloud-llm-providers` (v0.8.0) let answers and chapter summaries come from a cloud model,
picked per request, with the local model as the default and the last model of every sequence, and
built the structure for more providers than its first, Anthropic. `specs/009-openai-provider`
(v0.9.0) added the second, OpenAI, through that structure alone:

- **A provider kind** is a class of its own, registered under its name in `CLOUD_PROVIDERS` in
  `app/container.py`. Its name keys its profile, `cloud_profiles.<name>` in `config/models.yaml`,
  and prefixes its two settings, `<NAME>_API_KEY` and `<NAME>_MODELS`, read from the app
  container's environment. Its label is what the interface shows ("Anthropic", "OpenAI"). It names
  the reasoning efforts its profile may hold, builds one model's provider, which streams and
  generates as the local one does, and runs the check that `doctor` and "Check again" ask for.
  Building it contacts nothing.
- **Everything else reaches providers through that interface**: the model choice and fallbacks of
  the Chat and Summarization tabs, `--model` and `--fallback`, the notices that say what goes to
  which provider, the move to the next model, the records of answers and saved summaries,
  `reindex-all`'s handling of cloud summaries, `doctor`, and the Research tab. OpenAI was added
  without a change to `app/services/`, `app/interface/` or `app/main.py`, and a unit test keeps any
  of them from naming OpenAI.
- **What 009 made shared**: the efforts each kind takes, the startup refusal of a name that two
  providers offer or that is also the local model's, the "out of credit" failure reason, and the
  retry waits in `app/generation/cloud.py`.
- **What the real models showed** shaped each profile: Claude Haiku abstained in words, so
  Anthropic's profile checks a reply without the marker; OpenAI's models wrote the marker every
  time, so OpenAI's doesn't; Claude's tokens run about half again the app's estimate, OpenAI's
  within 2% (`docs/decisions.md`, "Cloud models").

Gemini differs from both in ways that matter to this app, which this spec adds to their rules:

- **Google stops a reply that recites its source too closely.** The app's prompts give a model a
  book's own passages and ask it to answer from them, or a chapter's text to summarize, and the
  owner's library holds a book under copyright: `book_001`, *A Era das Revoluções*. A reply that
  Google stops this way is a failure that the app has to say in words the owner understands, and
  the real models have to show how often it happens.
- **What Google does with what it is sent depends on the key's project**, and the app can't tell
  which: on the Gemini API's free tier, Google may use prompts and replies to improve its products,
  and people may read them; on a project with billing enabled, it doesn't (Clarifications).
- **Google's errors are told apart by their code, not by their HTTP status alone**: a rate limit
  and an exhausted quota share one status, and an invalid key comes as an authentication error from
  one of Google's APIs and as a rejected request from another.
- **Google's library reads more of the environment** than OpenAI's: the key under two names, and
  settings that would send requests to Google Cloud's Vertex AI instead of the Gemini API. Three
  libraries the app already ships, ChromaDB, `instructor` (through RAGAS) and LangChain's
  community package, also read Google's key variables on their own.

Constitution 3.1.0 already covers any cloud provider: a cloud model only when the user picks it for
a request, and then only what the request needs; the provider's key and allowed models in the
environment, and a single profile per provider in `config/models.yaml`; the key never written to
the logs, the library or a result; embeddings, reranking, benchmarks and judges always local. No
amendment is needed.

The owner will create a Gemini API key and allow Gemini's models in the environment, as Claude's
and OpenAI's are. Settings in `.env` reach the app's container when it is created, so setting them
takes `make up`, which recreates the container and empties the library, which holds `book_001`
now.

What stays as it is: the search, from embeddings to reranking, and the passages it returns, in
their order; the prompts; ingestion, the index, its fingerprint and the catalog; the local model,
Claude and OpenAI, with their settings; the rules of a sequence; the benchmarks and their judges.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A question answered by a Gemini model (Priority: P1)

The owner puts a Gemini API key and the Gemini models to offer in `.env`, and recreates the app.
The Chat tab's model choice now lists the local model, preselected, then Claude's models, then
OpenAI's, then each allowed Gemini model, named with its provider, Google. The owner selects a
book, a chapter and "Portuguese", picks a Gemini model, and the tab says that the question and the
passages found will be sent to Google, and that the local model answers if it fails. The answer
streams in Portuguese, cites the passages it was given, and lists its sources as a local answer
does. When the Gemini model fails, the local model answers instead, and the tab says which model
failed, and why. `ask --model` does the same from the command line. Without the two settings, the
Chat tab and `ask` look and work as they do on `main`.

**Why this priority**: It is the feature: a third cloud provider, chosen per question, whose answers
keep the traceability of local, Claude and OpenAI ones. The other stories extend it to summaries,
to sequences across providers, and to the Research tab and the checks.

**Independent Test**: With neither setting, compare the Chat tab and `ask` with `main`. Then set
both, with a valid key, one Gemini model and one name that Google doesn't know, recreate the app,
and ask the same question about one book and chapter, in a chosen language, with the local model
and with the Gemini model, in the tab and with `ask`: compare the passages each was given, check
that every citation resolves, and ask one question that the passages can't answer. Then ask with
the unknown name, and check that the local model answers and that the failure is said.

**Acceptance Scenarios**:

1. **Given** neither Gemini setting, **When** the owner opens the Chat tab or runs `ask`, **Then**
   no Gemini model is offered, and the tab and the command are as on `main`, whatever Claude's and
   OpenAI's settings are.
2. **Given** both Gemini settings, **When** the owner opens the Chat tab, **Then** it offers the
   local model, marked local and preselected, then Claude's models and OpenAI's when they are
   configured, then each allowed Gemini model, named with its provider, Google, in the order of
   `GEMINI_MODELS`.
3. **Given** a Gemini model picked, **When** the owner looks before asking, **Then** the tab says
   that the question and the passages found will be sent to Google, and that the local model
   answers if it fails.
4. **Given** a Gemini model picked, and books, a chapter and a language chosen, **When** the owner
   asks, **Then** the search returns the same passages, in the same order, as for the local model,
   the answer streams in the chosen language, and each citation resolves to the book, chapter and
   section of a passage it was given.
5. **Given** a question that the passages don't answer, **When** the Gemini model replies with the
   no-evidence marker, or abstains in words and the profile asks for a reply check, **Then** the
   reply is shown as an abstention, as a local one is.
6. **Given** a Gemini model picked and no fallback defined, **When** it fails, **Then** the local
   model answers the same question from the start, and the tab says which model failed, its
   provider and why, and which model answered.
7. **Given** a Gemini reply that Google stops for reciting its source, **When** the request ends,
   **Then** the text that had arrived is withdrawn, the next model answers, and the tab says that
   Google declined the request because its reply repeated its source too closely.
8. **Given** `ask --model` with an allowed Gemini model, **When** it runs, **Then** it says on
   standard error, before sending anything, that the question and the passages found go to Google,
   and answers as the tab does.

---

### User Story 2 - A chapter summarized by a Gemini model (Priority: P2)

The owner picks a Gemini model in the Summarization tab, which says that the chapter's text will be
sent to Google, and that the local model summarizes it if the Gemini model fails. The summary is
made as a local one is, in the type and language chosen, and its report names the provider, the
model and the tokens it used. Saved, it records them, and its download names them as a saved
Claude or OpenAI summary's does. Later, `reindex-all` with the summaries regenerated leaves it as
it was, as it leaves the other cloud summaries, and lists it as not written again.
`summarize --model` does the same from the command line.

**Why this priority**: Summaries are the app's other use of an LLM, and the one that sends the most:
a chapter's whole text goes to the model, which is also where a recitation stop is likeliest. It
builds on User Story 1's settings and choice.

**Independent Test**: With both settings, summarize one chapter with a Gemini model in the tab, and
another with `summarize --model`, saving both. Check each report, saved record and download. Then
run `reindex-all --regenerate-summaries`, and check that it made no request to Google, and left
both summaries as they were, listed as not written again.

**Acceptance Scenarios**:

1. **Given** a Gemini model picked in the Summarization tab, **When** the owner looks before
   generating, **Then** the tab says that the chapter's text will be sent to Google, and that the
   local model summarizes it if the Gemini model fails.
2. **Given** a chapter, a type and a language, **When** a Gemini model summarizes it, **Then** the
   summary follows the same steps as a local one: one step when the chapter fits the profile's
   window and several otherwise, its statements cited by lookup, and those close to no passage
   counted.
3. **Given** a summary written by a Gemini model, **When** it is shown, saved, downloaded, or
   printed by `summarize`, **Then** its report and its saved record name Google and the model, and
   give the tokens it read and generated, summed over its steps.
4. **Given** a step of a summary that Google stops for reciting its source, **When** the summary
   moves on, **Then** it starts again from its first step with the next model, as for any failed
   step, and the report says why the Gemini model failed.
5. **Given** a saved summary written by a Gemini model, **When** `reindex-all` runs with the
   summaries regenerated, **Then** no request reaches a provider, and the summary is left as it
   was and listed, with its model, as not written again.

---

### User Story 3 - Sequences across three providers (Priority: P3)

With Claude, OpenAI and Gemini configured, the owner picks a Gemini model in the Chat tab, then a
Claude model and an OpenAI model as its fallbacks. The tab says that the question and the passages
go to Google, then to Anthropic if Gemini fails, then to OpenAI, and that the local model answers
last. When the Gemini model fails, the Claude model gets the same question, and so on. The same
works in any order, in the Summarization tab, and with `--fallback` in the commands.

**Why this priority**: A third provider pays off most when one provider's outage, quota or stop can
fall back on another before the local model. It needs User Story 1, and changes none of the rules
of a sequence.

**Independent Test**: With the three providers configured, put an allowed name that Google doesn't
know first and a real Claude model second: Claude answers, and the local model isn't called. Then
put an allowed name that Anthropic doesn't know first and a real Gemini model second: Gemini
answers. Then put three unknown names in a row, one per provider: the local model answers, and the
three failures are listed, in order.

**Acceptance Scenarios**:

1. **Given** the providers configured and a cloud model picked, **When** the owner defines its
   fallbacks, **Then** the tab offers every other offered cloud model, from every provider, each at
   most once, in the order chosen, and shows the local model at the end of the sequence.
2. **Given** a sequence of a Gemini model then a Claude model, **When** the owner looks before
   asking, **Then** the tab names both providers, in the sequence's order, and what each would be
   sent.
3. **Given** a sequence whose Gemini model fails, **When** the next cloud model answers, **Then**
   the local model isn't called, and the tab names the failure and the model that answered.
4. **Given** a sequence whose models all fail, the local one included, **When** the request ends,
   **Then** it ends with an error that lists every failure, in order, each with its provider.

---

### User Story 4 - The Research tab and the checks see Gemini (Priority: P4)

After a question answered by a Gemini model, the Research tab names Google and the model as Google
reported it. It shows the tokens read and generated, the time to first token and the total time,
and the model's reasoning as Google returned it, saying that it is a summary, or that none came
back. What Google doesn't report and the app can't measure is shown as unavailable, not as zero.
`doctor` and "Check again" report whether Google accepts the key and whether each allowed model
exists and can serve the profile, as far as Google's description of it says, without running a
model.

**Why this priority**: It lets the owner see what a Gemini answer was given and what it cost, and
find a wrong key or model name before asking. It reads the other stories' answers, and changes
nothing about them.

**Independent Test**: Ask one question with a Gemini model and one with the local model, and read
the Research tab after each. Run `doctor` with a valid key and every allowed model real, then with
a wrong key, and then with a name that Google doesn't know in the list.

**Acceptance Scenarios**:

1. **Given** an answer from a Gemini model, **When** the Research tab updates, **Then** it names
   Google and the model that Google reported, and shows the tokens read and generated, the time to
   first token and the total time, with model loading and prompt processing as unavailable.
2. **Given** an answer from a Gemini model, **When** the owner opens "The model's reasoning",
   **Then** it shows the reasoning that Google returned and says that it is a summary, or says that
   none came back.
3. **Given** both settings and a valid key, **When** the owner runs `doctor` or clicks "Check
   again", **Then** the checks report the key accepted and each allowed Gemini model found, next to
   Claude's and OpenAI's rows when they are configured.
4. **Given** an allowed model that Google describes as not generating text, or not reasoning,
   **When** the owner runs `doctor`, **Then** that model's row fails, saying what Google's
   description shows, and the check goes on to the next model.
5. **Given** a key that Google refuses, **When** the owner runs `doctor`, **Then** it reports one
   failing row for Google, saying that it refused the key, and the other providers' rows are
   unchanged.
6. **Given** both settings, **When** the Research tab runs its checks on its own after an answer,
   **Then** Google isn't contacted.

---

### Edge Cases

- **One Gemini setting without the other**: no Gemini model is offered, and the startup log and
  `doctor` say which setting is missing. The other providers' models are offered as before.
- **Gemini configured, the others not**: the choice lists the local model and Gemini's models only.
- **A name that two providers allow, or that is also the local model's name**: the app refuses to
  start, naming the name and where it appears, by the rule that 009 made for every provider. The
  Gemini API also serves some open-weight Gemma models, and the local model may be a Gemma model in
  Ollama: their names differ (`gemma4:e4b` against `gemma-…`), so they don't clash, and a Gemma
  model allowed in `GEMINI_MODELS` is a cloud model like any other.
- **A model name with Google's `models/` prefix**: names are compared and offered as written, as
  every provider's are, so `models/gemini-x` and `gemini-x` in `GEMINI_MODELS` are two entries for
  one model, both of which work. No other provider serves Gemini's models, so neither form can
  clash with another provider's list. The README says to list the plain name, as Google's model
  pages give it.
- **The model that Google reports may differ from the name allowed**, such as a dated or preview
  version of it. The records and the Research tab's "answered by" name the model reported, as they
  do for every provider; when Google reports none, they name the allowed one. Everything that
  compares a name with the allow-list uses the allowed name.
- **A model in the list that Google doesn't know** is offered, since the app doesn't ask Google
  until a request or a check. `doctor` and "Check again" report it, and a request with it fails like
  any other failure, moving on to the next model.
- **A model that the profile can't serve**, one that doesn't take the profile's reasoning setting,
  or doesn't reason at all, such as a Gemma model, or Gemini 2.5, which takes a thinking budget,
  not a level (Clarifications): it fails every request it gets, as rejected, saying what Google
  refused, and the next model gets the request. Unlike OpenAI's, Google's description of a model
  says whether it reasons, so `doctor` and "Check again" fail that model's row before a request
  finds out. **A level that an allowed model doesn't take**, such as `minimal`, which Gemini's kind
  takes since the Gemini 3 Flash models do, but none of the Gemini 4 models takes: it passes
  startup, since Google's description of a model doesn't list its levels, and every request to
  that model fails as rejected. The integration tests catch it, and the README says which levels
  the allowed models take, as 009's did for OpenAI's efforts.
- **A reply that Google stops for reciting its source** is a decline, wherever Google reports it:
  as an error of the stream, of the reply, or of one of its parts. It fails even when part of the
  answer had already arrived, which is withdrawn; the next model gets the request, and the tab
  says, in the words every provider's declines take, that Google declined the request because its
  reply repeated its source too closely: "gemini-4-neon (Google) failed: it declined the request
  (its reply repeated its source too closely)." No request setting turns this off. A summary step
  stopped this way starts the summary again with the next model.
- **A prompt or a reply that Google blocks for its safety rules**, or for any other reason Google
  gives for blocking it, is a decline, said with Google's reason, its text withdrawn, and the next
  model gets it. The request sends no safety setting of its own, so Google's defaults apply, which
  are off, for Gemini 2.5 and later, in every category a request can set (Google's safety page,
  2026-11-28), and the README says so. The filters that no setting turns off still apply.
- **A reply with no usable answer**, with no text, such as one that spent its whole token limit on
  reasoning, is a failure, and the next model gets the request. **A reply cut off by its token
  limit, with text in it**, is an answer, and **an abstention** is an answer: neither moves on.
  **A reply that Google ends for any other reason** than finishing, its token limit, a recitation or
  a block is a failure, said with Google's reason. Among them, **a reply that Google leaves
  unfinished**, asking for another request to continue it: it fails, said with Google's status, its
  text withdrawn, and the app never sends the continuation, which would bill the input again.
- **A failure after part of the answer arrived**: the text that arrived is withdrawn, as for the
  other providers: the tab removes it, and a command says on standard error that it is discarded.
  The reasoning of the attempt that failed is dropped with it: the Research tab shows the
  reasoning of the model that answered.
- **A key that Google refuses** comes as an authentication error, as Google's error page
  documents, or as a rejected request with the reason that the key is invalid, which both the API
  that answers and the API that describes models sent for a bad key on 2026-11-30: the app reads
  Google's code and reason, and says either in the same words, "Google refused the API key".
  **A key or a project that Google denies permission to**
  (403), such as a key restricted to other APIs, a key blocked as leaked, the API not enabled on
  the project, or a project that needs verification or billing changes, is a rejection with
  Google's code, as OpenAI's 403 is: only an authentication error, or Google's invalid-key reason,
  is a refused key. `doctor` and "Check again" fail each model's row with it, and go on; the
  README says what Google's code means and where in Google AI Studio to look.
- **A rate limit and an exhausted quota** come with the same status, told apart by Google's code.
  A per-minute limit is a rate limit, tried again as for the other providers. A quota that a few
  seconds' wait can't restore is said as out of credit or over a limit, and isn't tried again: a
  daily quota, a prepaid balance used up, or the spend limit that Google sets per usage tier over
  a rolling ten minutes, when Google's code names it. Any other, Google's spend limit included
  when its code doesn't say so, is a rate limit, which costs two short waits before the next
  model.
- **A country or region that the Gemini API doesn't serve**, or a free tier unavailable there:
  Google refuses the request, which fails as rejected, with Google's code; `doctor` fails each
  model's row with it, and goes on.
- **A rate limit, an overload, a lost connection or a timeout** behave as they do for the other
  providers: the first three are tried again twice, a few seconds apart, before anything has
  streamed, or after a shorter `retry-after` that Google sends, by the shared rule; a model silent
  for its profile's time is given up on at once. Silent means that nothing at all arrives from
  Google: a model that reasons longer than the profile's time without sending anything times out,
  while one whose stream keeps arriving doesn't.
- **The key in the app's environment**: Google's own library reads `GEMINI_API_KEY`, and
  `GOOGLE_API_KEY` before it, when it isn't given a key, other variables that would send its
  requests to Vertex AI or to another address, and others that would make it write its requests
  and replies to files. Of the libraries the app ships on 2026-11-28, ChromaDB's Google embedding
  function reads `GEMINI_API_KEY`, and `instructor`, which RAGAS uses, and LangChain's community
  package read `GOOGLE_API_KEY`. With the setting set, only the Gemini provider uses the key, and
  no library sends anything to Google on its own. `docs/decisions.md` records how the libraries
  that read them were found, so that `make update` can be followed by the same search.
- **The key and the address**: the key travels in a request header, never in a request's address,
  which an HTTP library's log could print.
- **What Google keeps**: Google's newer API for generating text, the Interactions API, stores each
  request and its reply by default, for 55 days on a project with billing and one day on the free
  tier, so that a later request can continue it, unless the request asks not to be stored; the
  older one, `generateContent`, keeps nothing for later requests. The plan picks the Interactions
  API (research.md R1), so every request asks Google not to store it. What Google keeps under its
  own terms besides the README says, with where to read them and the date it was read: on a
  project with billing, prompts and replies logged for a limited time to detect abuse, and not
  used to improve its products; on the free tier, used to improve its products and readable by
  people (Clarifications); the start of a prompt of at least 4,096 tokens on the Gemini 4 models,
  which Google caches on its own to bill a repeat less, for a time its page doesn't give, and
  which no request argument turns off; and the logs that the owner may turn on for the project in
  Google AI Studio, a setting of the project that a request's storage choice doesn't control,
  which the owner checks is off. The encrypted record of the
  reasoning that comes back with a reply, Google's thought signatures, is dropped: neither shown,
  logged nor recorded.
- **A Google One or Gemini app subscription** isn't the key: the key is a Gemini API key from Google
  AI Studio, whose project pays per token, or uses the free tier. The README says so.
- **Vertex AI**, Google Cloud's route to the same models, with its own credentials and terms, isn't
  supported: a Gemini API key only.
- **An experiment or a judge that names a Gemini model** is refused before the run starts, with no
  request to any provider.
- **Google unreachable when the app starts**: the app starts as usual, since it contacts no
  provider then, and a request with one of its models moves on to the next model.

## Clarifications

### Session 2026-11-28 (specify)

- Q: Which kind of Gemini models will `GEMINI_MODELS` hold, given that one profile serves them all
  (Principle I)? → A: Gemini 3 and later only, whose reasoning is set by a thinking level. The
  profile sends one level to every model and asks for a summary of the reasoning; a model that
  doesn't take a thinking level, such as Gemini 2.5, which takes a thinking budget instead, or a
  Gemma model, fails every request, said, and the next model gets it, and `doctor` fails its row
  first when Google's description shows it. The alternatives were Gemini 2.5 too, through a
  thinking budget, which Gemini 3 takes only for compatibility, against Google's advice, and whose
  range differs between models; or any model with no setting sent, each reasoning at its own
  default, Gemini 3's being high (FR-003).
- Q: The app can't tell whether the key's project is on the Gemini API's free tier, where Google
  may use what it is sent to improve its products and people may read it. What does the app do
  about it? → A: The README says it plainly, and advises a key from a project with billing
  enabled. The notice before each request says what goes to Google, as it does for the other
  providers, and nothing more, so the shared notices stay as they are (FR-023, SC-012).

### Session 2026-11-28

- Q: Which Gemini model names will `GEMINI_MODELS` hold, in order? → A:
  `gemini-4-carbon,gemini-4-argon,gemini-4-neon,gemini-4-hydrogen`, the Gemini 4 line that Google's
  model pages list as current on 2026-11-28. Each takes the thinking levels `low`, `medium` and
  `high`, and none takes `minimal`, so the profile's level is one of the three. The integration
  tests and the stack checks run on the four, and the plan checks the names with `doctor` before
  relying on them. Gemini 4 Hydrogen has no free tier, so the owner's key needs a project with
  billing for it (FR-003, FR-025, SC-003).
- Q: Will the owner's key come from a project with billing enabled, or from the free tier? → A:
  A project with billing enabled. Google then doesn't use what it is sent to improve its products,
  all four models are served, and the integration tests run unpaced, at a few cents per model. The
  free tier stays something the README warns about (FR-023), not a setup the tests are built for:
  they don't space their requests for its per-minute limits (FR-025, SC-003).

### Session 2026-11-30

- Q: The integration tests have run once, on `GEMINI_MODELS=gemini-4-neon` alone: should the other
  three Gemini 4 models be allowed and run too? → A: No: Gemini 4 Neon alone, the owner's choice.
  It replaces the four models of the session above: the integration tests and the stack checks run
  on Neon, and the profile's level is one it takes, `low`. A Gemini 4 model allowed later is trusted
  once it has passed the integration tests (FR-003, FR-025, SC-003, SC-004).

### Corrections from the requirements checklist, 2026-11-28

The owner asked for the checklist to be resolved (`checklists/data-sharing-and-model-output.md`),
following, where possible, the pattern of the other providers. Three of its items were the
owner's to decide; the agent took the defaults below, which stand unless the owner says
otherwise:
- **A 403** (CHK021, CHK022): a rejection with Google's code, as OpenAI's 403 is, not a refused
  key; only an authentication error, or Google's invalid-key reason, is a refused key. `doctor`
  fails each model's row with it and goes on, so a per-model 403 can't end the check early (Edge
  Cases, FR-014, FR-018).
- **When recitation is too frequent** (CHK031): more than a quarter of SC-004's requests, or every
  model's summary, and the owner is told before the pull request opens, and decides (SC-004). With
  Neon alone (Session 2026-11-30), that is more than one of its four requests, or its summary.
- **The stack checks keep the library** (CHK036): as 009's did by the owner's choice, the change
  goes into the running container, which then differs from its image until the next `make up`
  (Assumptions).

The rest the agent settled, each with a change here or in the plan's documents, which the
checklist's items name:
- **What a request carries** (FR-008, FR-012, SC-005): every request asks not to be stored, the
  reply check's included; the library's own headers are accepted; the system messages are joined
  as Claude's are.
- **The key and the environment** (FR-004, FR-016, FR-017, SC-009): what of an error may be shown;
  the library's record mode; the closed list of libraries that read Google's variables, and the
  search that found it.
- **Failures** (Edge Cases, FR-014, SC-008): one wording for a recitation, a decline's; a spend
  limit is out of credit only when Google's code says so; `retry-after` by the shared rule; an
  unfinished reply fails, with no continuation; a failed attempt's reasoning is dropped.
- **The profile and the check** (FR-003, FR-018): a level that an allowed model doesn't take is
  caught by the integration tests; the input limit is compared with the whole window; the check
  waits the profile's time once at most.
- **What is read** (FR-019, Edge Cases, Assumptions): the reasoning's tokens counted once; the
  allowed name when Google reports none; annotations ignored; the undocumented behaviors named,
  and settled on the real models.
- **Records and criteria** (FR-023, FR-024, SC-004, SC-011, SC-012, SC-013, Assumptions): Google's
  figures quoted with their page and date; the tier and the 403 codes in the README; the
  undocumented behaviors recorded; SC-004's requests fixed and argued; SC-012 covering the shared
  modules; the book saved before `make up`; what the checks print kept out of the repository.

## Requirements *(mandatory)*

The rules that `specs/008-cloud-llm-providers` set for every cloud provider, and that
`specs/009-openai-provider` extended, hold for Gemini as they are: the model choice and its
fallbacks, answers and summaries, failures and fallbacks, saved and regenerated summaries, the
Research tab, the efforts a kind takes, the refusal of a name offered twice, and the retry waits.
The requirements below say what Gemini adds to them, and what a reader of this spec alone needs to
check.

### Functional Requirements

#### Configuration

- **FR-001**: Gemini MUST be configured by two settings in `.env`, passed to the app's container:
  `GEMINI_API_KEY`, its API key, and `GEMINI_MODELS`, its allowed models as a comma-separated list
  of model names, read as the other providers' are: spaces around a name and empty entries ignored,
  a name listed twice offered once, names compared as written, case included. Its provider kind is
  named `gemini`, which keys its profile and prefixes its settings, and labelled "Google", which the
  interface shows.
- **FR-002**: Gemini's models MUST be offered only when both its settings are set and not empty.
  With neither set, the app MUST look and work as it does on `main`, whatever the other providers'
  settings are. With one set and not the other, its models MUST NOT be offered, the startup log MUST
  say which setting is missing, and `doctor` MUST report it as a failing check. Each provider's
  settings MUST decide its own models alone.
- **FR-003**: What all of Gemini's models share MUST be in one profile, `cloud_profiles.gemini` in
  `config/models.yaml`, validated at startup like the rest of `config/`: the tokenizer that fits
  prompts, the window the app works with, the reasoning setting sent with each request, the room set
  aside for reasoning, whether a reply without the marker is checked, and how long Google may send
  nothing. A setting's value MUST be one that the Gemini kind takes, so that a value Google doesn't
  name stops the app at startup. Gemini's profile MUST name a reasoning setting: with none, each
  model would reason at its own default. The profile MUST serve Gemini 3 and later, whose reasoning
  is set by a thinking level, and at least the model the owner allows, Gemini 4 Neon
  (Clarifications): it sets the level, one that the Gemini 4 models take, `low`, `medium` or
  `high`, since none of them takes `minimal`, sent with each request, and the request asks for a
  summary of the reasoning, which the Research tab shows. A model that doesn't take a thinking
  level, such as Gemini 2.5 or a Gemma model, fails every request it gets, as rejected, saying what
  Google refused, and the next model of the sequence gets the request (Edge Cases). A level that
  the kind takes but an allowed model doesn't passes startup, since Google's description of a
  model doesn't list its levels; the integration tests catch it (FR-025), and the README says
  which levels the allowed models take.
- **FR-004**: The key MUST be read from the environment only, and the interface MUST neither ask
  for it nor show it. It belongs in `.env`, in the app container's environment and in the shell
  that runs `make test-integration`, and nowhere else. Nothing MUST write it to the logs, the
  library, a saved summary, a download or a benchmark result, and no error or message MUST show it,
  nor any part of it. Google's error messages MUST be neither shown nor logged: of an error, only
  its HTTP status and Google's code or reason, such as `quota_exceeded` or `API_KEY_INVALID`, may
  be, never its message, its body, or the text of the library's error, which holds the body
  (Principle I).
- **FR-005**: `devtools/.env.sample` MUST list both settings, empty, each with a comment that says
  what it holds and where to find the model names, and the app container MUST receive both from
  `.env`, as it receives the other providers'.
- **FR-006**: The startup rule that 009 made for every provider MUST hold with three: a model name
  that two providers offer, or that a provider offers and is also the local model's name, stops the
  app, naming it and where it appears.

#### Choosing a model and its fallbacks

- **FR-007**: Gemini's models MUST join the model choice of both tabs, the fallbacks, `--model` and
  `--fallback`, and the notices that say what goes to which provider, exactly as the other
  providers' do: the local model first and preselected, then each configured provider's models,
  Anthropic's, then OpenAI's, then Google's, each in the order of its list, each named with its
  provider. A sequence MAY mix models of every provider, in any order, and the local model MUST end
  it.

#### Answers and summaries from a Gemini model

- **FR-008**: A question answered by a Gemini model MUST go through the same search and the same
  prompt as with the local model: the prompt's system messages sent as the request's system
  instruction, joined by a blank line as Claude's provider joins them, and its other messages with
  their own roles and text, so that the prompt is the local model's, byte for byte, for every
  prompt with one system message, which today's all are. Its reply MUST be read as a local one is:
  citations normalized and resolved to book, chapter and section, invented ones reported, the
  no-evidence marker shown as an abstention, and the reply check run when the profile asks for it
  (Principle VII). The reply check is a request like any other, made by the same model, under
  FR-012.
- **FR-009**: A summary written by a Gemini model MUST be made as a local one is: the same types and
  languages, one step when the chapter fits the profile's window and several otherwise, statements
  cited by lookup, those close to no passage counted, and the claims verified when the
  configuration asks.
- **FR-010**: An answer from a Gemini model MUST stream as it is written, in the Chat tab and in
  `ask`, as a local one does.
- **FR-011**: What is sent to a Gemini model MUST be fitted to the profile's window before it is
  sent, as it is for every model, so that nothing is cut, and the window MUST cap what one request
  sends.
- **FR-012**: A request to Google MUST carry what `specs/008`'s FR-015 lists for a question or a
  summary, with the model, the token limit, the reasoning setting and the request for a summary of
  the reasoning, and nothing more: no identifier of the user, the machine or the library; no tool,
  such as Google Search grounding, URL context or code execution, so that the reply can come from
  the passages only; no sampling setting; no safety setting, so that Google's defaults apply; and
  no reference to cached content, an earlier reply or a conversation, and no background
  execution. The headers that Google's library adds on its own, which name its version and
  Python's, identify neither the user, the machine nor the library, and are accepted. Every
  request MUST ask Google not to store it and its reply for later requests. Google's own caching
  of a prompt's start, which no argument turns off, is accepted, and the README says so. The one
  other contact is a check that the user asks for (FR-018).
- **FR-013**: Each answer and summary from a Gemini model MUST record the model as Google reported
  it, with Google as its provider, and the models that failed before it, as for every provider. A
  saved summary MUST record them, and the tokens of each cloud attempt; its download MUST name them
  as the other cloud summaries' downloads do; and `reindex-all` MUST leave it as it was when it
  regenerates the summaries, listing it, as it does the other cloud summaries.

#### Failures

- **FR-014**: A Gemini model MUST fail, and the request move on to the next model of its sequence,
  for each failure that `specs/008`'s FR-017 and `specs/009`'s FR-014 list, said with the same
  reasons, read from Google's error code and reason and not from its HTTP status alone:
  - the key refused, which only an invalid key is: Google sends it as an authentication error, or
    as a rejected request with its invalid-key reason, which both its APIs send;
  - a model Google doesn't know;
  - a rate limit, an outage or an overload, or Google unreachable;
  - an account that can't pay, or a quota that a short wait can't restore, when Google's code says
    so, said as out of credit or over a limit, never tried again;
  - a request rejected, with Google's code, for a setting the model doesn't take, a region Google
    doesn't serve, a key or a project that Google denies permission to (403), or any other refusal;
  - a request declined: a prompt that Google blocks, or a reply it stops for its safety rules, for
    reciting its source, or for any other block it names, with Google's code, wherever Google
    reports it (an error of the stream, of the reply, or of one of its parts), even when part of
    the answer had already arrived, which is withdrawn;
  - a model that sends nothing at all for the profile's time;
  - a reply with no text, and a reply that Google ends for a reason other than finishing, its token
    limit, a recitation or a block, such as one it leaves unfinished for another request to
    continue.

  A reply stopped for reciting its source MUST be said in words that name it, in the words of a
  decline: "it declined the request (its reply repeated its source too closely)", not only as a
  code. A rate limit, an overload or a lost connection MAY be tried again twice, a few seconds
  apart, before anything has streamed, a `retry-after` header that Google sends counting by the
  shared rule; a timeout never; a quota or rate limit that Google's code doesn't tell apart is a
  rate limit. Google's library MUST NOT try a request again on its own, nor continue an unfinished
  reply with another request. A reply cut off by its token limit with text in it, and an
  abstention, MUST count as answers. The reasoning of an attempt that fails MUST be dropped with
  its text.
- **FR-015**: Each attempt MUST be logged with its provider, its model and its outcome, and never
  with the key, a book's text, a question, or the reasoning that the model returned. Google's
  thought signatures MUST be dropped: neither shown, logged nor recorded.

#### Google's library and the environment

- **FR-016**: The provider MUST reach Google through Google's own library, against the Gemini API,
  never Vertex AI, at Google's address and API version given to the client, with the key given to
  it, so that no setting in the environment can send the key or a book's text elsewhere, nor have
  Google's library write requests or replies to files, and never through Ollama's
  OpenAI-compatible endpoint nor the Gemini API's OpenAI-compatible one (Principle V). The key MUST
  travel in a request header, never in a request's address.
- **FR-017**: With Gemini's settings set, only Gemini's provider MUST use the key. No other library
  that the app uses MUST send anything to Google on its own: ChromaDB's collections MUST keep the
  app's own embeddings, never an embedding function that reads `GEMINI_API_KEY`, and the
  benchmarks' judges MUST keep reaching Ollama, whatever `GEMINI_API_KEY` and `GOOGLE_API_KEY` hold
  (Principle I). The libraries that read either variable are a closed list, found on 2026-11-28
  (Edge Cases), and `docs/decisions.md` records how, so that the search can be repeated after
  `make update`. Only `GEMINI_API_KEY` and `GEMINI_MODELS` reach the app container.

#### Checks

- **FR-018**: `doctor` and "Check again" MUST report, for Google, whether its key is accepted and
  whether each allowed model exists, running no model and sending the key and the allowed models'
  names, nothing else, beside the other providers' rows when they are configured. A model's row
  MUST fail when Google's description of it says that it can't serve the profile: that it doesn't
  generate text, or doesn't reason, where the description says so, or that its input limit, as
  Google describes it, is below the profile's whole window, which holds the prompt, the reply and
  the reasoning. A refused key, Google unreachable, or a description that doesn't arrive within
  the profile's time MUST end Google's check with one row, in the same words whichever form
  Google's refusal takes, so that the check waits the profile's time once at most; a model that
  Google doesn't know, can't serve, or rejects, for a permission or a region, fails its own row,
  and the check goes on. Nothing MUST contact Google at startup, and the checks that the Research
  tab runs on its own after each answer MUST leave it out.

#### The Research tab

- **FR-019**: For an answer from a Gemini model, the Research tab MUST name Google and the model as
  Google reported it, list the models that failed before it, and show the tokens read and
  generated, the generated ones being the reply's and the reasoning's, each counted once, as
  Google's usage reports them, the time to first token and the total
  time, and the reasoning as Google returned it, in whatever language Google wrote it, saying when
  that is a summary of the reasoning and when none came back. A measure that the app takes itself
  MUST say so, and one that Google doesn't report and the app can't measure MUST be shown as
  unavailable, never as zero. Its final context MUST be exactly what was sent to the model that
  answered.

#### What stays as it is

- **FR-020**: An experiment or a judge that names a Gemini model MUST be refused before the run
  starts, as one that names a Claude or an OpenAI model is, with no request to any provider.
- **FR-021**: Retrieval, the prompts, ingestion, the index, its fingerprint and the catalog MUST NOT
  change, and no reindex MUST be needed (Principles II and III). The local model, Claude and OpenAI
  MUST answer and summarize with their settings as today.
- **FR-022**: Gemini MUST be added as `specs/008`'s FR-026 promised and `specs/009` did: a provider
  kind of its own, registered after OpenAI, its profile and its two settings, with no change to the
  services, the tabs or the commands. A change that it needs anywhere else, such as in the
  validation of `config/`, the reasoning settings a profile may hold, or the reasons a failure can
  have, MUST serve every provider, not name Google, and the plan MUST say why it was needed.

#### Records

- **FR-023**: `README.md` MUST say that Gemini is supported beside Anthropic and OpenAI, and how to
  configure it; that setting or changing either setting recreates the app container at `make up`,
  which empties the library (Principle II); what each request sends to Google, and that the app
  asks it not to store them; what Google does with it under its terms, and where to read them,
  each of Google's figures quoted with the page it comes from and the date it was read: that on
  the free tier Google may use what it is sent, the book's passages and the questions or a whole
  chapter, to improve its products, and people may read it, while on a project with billing it
  doesn't, with the advice to use a key from a project with billing, where in Google AI Studio the
  project's tier shows, and that the free tier doesn't serve some models, such as Gemini 4
  Hydrogen, which then fail as rejected (Clarifications); how long Google stores an interaction
  that isn't asked not to be stored; its abuse-monitoring logs, for the time its terms give; its
  own caching of a prompt's start, the prompts it applies to, and that its page gives no time; and
  the logs that the owner may turn on in Google AI Studio, which a request's storage choice
  doesn't control, and which the owner checks are off. It MUST also say what Google's 403 codes
  mean and where to look for them; that Google stops
  a reply that recites its source too closely, which a book's own text can cause, and that the
  next model then answers; the safety defaults that apply, with the date they were read; that the
  reasoning may come back in
  another language than the answer; that the key is a Gemini API key from Google AI Studio, not a
  Google One or Gemini app subscription, and that Vertex AI isn't supported; to list plain model
  names, without `models/`; which settings of `config/generation.yaml` don't apply to a Gemini
  model, and where its own settings are; which kind of Gemini model the profile serves, and which
  thinking levels the allowed models take; and that a model allowed later is trusted once it has
  passed the integration tests (FR-025). Its opening
  MUST name Google beside Anthropic and OpenAI.
- **FR-024**: `docs/decisions.md` MUST record why Gemini was added through the structure of
  `specs/008`, and what that structure needed, if anything (FR-022); which of Google's APIs and
  library the provider uses and why, the Interactions API or `generateContent`, and why not the
  OpenAI-compatible endpoint; that requests aren't stored, and carry no tool; how the key is
  kept from the other libraries that read it, and the search that found them (FR-017); how
  Google's errors are told apart, an invalid key, a quota from a rate limit; which of Google's
  undocumented behaviors the real models settled, and how: where a recitation arrives, what a
  reply cut by its limit reports, how the reasoning's tokens are counted, what a 403 covers, and
  which actions a model's description lists; how close the app's token estimate is to Google's
  count, as measured; the profile's values and what kept each; and which real Gemini models the
  feature was checked on, with what they write differently from the local models, Claude and
  OpenAI, how
  often Google stopped a reply for recitation, on the integration tests' excerpt and on the
  library's book, as the entries on `gpt-oss`, Claude and OpenAI do (Principle V), and any model
  dropped from `GEMINI_MODELS` because the owner's project can't use it, with Google's reason.
- **FR-025**: How Google's output is read MUST be checked against the real Gemini models through
  `make test-integration`, on each model in `GEMINI_MODELS`, with the cases that Claude's and
  OpenAI's models pass; those checks MUST be skipped when Gemini's settings aren't set, and the
  other providers' MUST still run on their own settings alone (Principle V). A model allowed later
  is trusted once it has passed them.
- **FR-026**: The history MUST NOT be edited: the delivered specs, `specs/001` to `specs/011`
  (Principle VIII).

#### Constraints from the constitution

- **FR-027**: The tabs and the commands MUST only read the choice and its fallbacks, and show what
  the services return. Every rule above MUST live in the services or below them (Principle IV).

### Key Entities

- **Gemini**: a cloud provider kind named `gemini`, configured by `GEMINI_API_KEY` and
  `GEMINI_MODELS`, with one profile, `cloud_profiles.gemini`. Shown as "Google".
- **Allowed Gemini model**: a model name in `GEMINI_MODELS`, offered only with the key.
- **Reported model**: the model that Google says answered, which the records and the Research tab
  name, and which may be a dated or preview version of the allowed name.
- **Recitation stop**: Google ending a reply because it repeats its source too closely; a decline,
  said in words of its own.
- **Thought signature**: the encrypted record of a model's reasoning that Google returns with a
  reply, for later turns; dropped.
- **Sequence, attempt, answer, saved summary**: as `specs/008` defines them; a sequence may now
  hold models of three providers.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With neither Gemini setting, the Chat, Summarization and Research tabs look and work
  as on `main`, and `ask`, `summarize`, `reindex-all` and `doctor` print, line for line, what they
  print on `main`, with the other providers' settings set and without them; the new startup rules
  print nothing when they pass. In the unit tests, with clients that count their requests, a
  session of questions and summaries makes none to Google.
- **SC-002**: With both settings and a valid key, `doctor` and "Check again" report the key
  accepted and each allowed Gemini model found. In the unit tests, with a client that counts its
  requests, building the app, and answering and summarizing with the local model, Claude or OpenAI,
  make no request to Google. With a refused key, `doctor` reports it refused in one row, and a
  question asked with a Gemini model and no fallback is answered by the local model, the tab naming
  Google, the refused key as the reason and the local model as the one that answered, with the key
  nowhere in the page or the logs.
- **SC-003**: With Gemini's settings exported, `make test-integration` runs each allowed Gemini
  model on the excerpt that the other providers' models are tested on. Five questions that its
  passages answer each get an answer that cites them in a form the app recognizes, every citation
  resolving to a passage it was given; three that they don't are each read as an abstention, as the
  application reads them, the reply check included; and a short chapter is summarized, its
  statements cited by lookup. All of them pass, on each model that stays in `GEMINI_MODELS`. A model
  that the owner's project can't use, because Google doesn't know it for the key or won't serve it
  to the project, is dropped from the list and recorded (FR-024), not counted as a failure, as long
  as one model remains. Without Gemini's settings, those tests are skipped, and the others pass.
- **SC-004**: On the library's book, `book_001`, each allowed Gemini model answers three questions
  about the book's own subject, in Portuguese, and summarizes one chapter, the same four requests
  for every model, which `quickstart.md` § 7 writes out: with Neon alone (Clarifications), four
  requests. Every reply that Google stops for recitation is counted, with the request it stopped,
  and recorded in `docs/decisions.md`; each one is said as a recitation and answered by the next
  model. These requests show whether recitation happens on this book, not a rate, and the record
  says so. The criterion measures, and passes whatever the count. When more than a quarter of them
  stop for recitation, more than one of Neon's four, or every model's summary does, the owner is
  told, with the count per model and per kind of request, before the pull request opens, and
  decides whether Gemini stays offered as it is.
- **SC-005**: For a question asked with a Gemini model, what reaches Google is the Research tab's
  final context, and nothing else from the library; the search returned the same passages, in the
  same order, as for the local model; and every request, the reply check's included, asks Google
  not to store it, enables no tool, and carries no safety or sampling setting.
- **SC-006**: After a chapter summarized by a Gemini model and saved,
  `reindex-all --regenerate-summaries` makes no request to any provider, leaves the summary as it
  was, byte for byte, and lists it, with its model, as not written again.
- **SC-007**: With the three providers configured: an allowed name that Google doesn't know, picked
  first, with a real Claude or OpenAI model as its fallback, is followed by that model's answer, and
  the local model isn't called; an allowed name that Anthropic or OpenAI doesn't know, with a real
  Gemini model as its fallback, is followed by Gemini's answer; three unknown names in a row, one
  per provider, are followed by the local model's answer. In each case, the tab, the command and the
  Research tab name every failure, in order, with its provider, and the model that answered.
- **SC-008**: In the unit tests, every failure of FR-014 is said with its reason and moves on to the
  next model; an invalid key, sent as an authentication error or as a rejected request with
  Google's invalid-key reason, is a refused key, and a 403 a rejection with its code; an exhausted
  daily quota and a used-up prepaid balance are said as out of credit or over a limit and tried
  once; a per-minute rate limit is tried three times in all; a quota that Google's code doesn't
  tell apart is tried as a rate limit; a silent model is given up on once; a recitation stop and a
  safety block after text are declines, wherever Google reports them, their text and reasoning
  withdrawn, the recitation said in words; a reply left unfinished for a continuation fails, with
  one request; a reply cut off with text is kept as an answer; and a reply with no text fails.
- **SC-009**: In the unit tests, with `GEMINI_API_KEY`, `GOOGLE_API_KEY` and the variables that
  would send Google's library to Vertex AI or another address, change its API version, or put it
  in its record mode set in the environment, the Gemini provider's client is built for the Gemini
  API at Google's address and version, with the key from the settings, one attempt and no record
  mode; the judges' client still reaches Ollama; no ChromaDB collection is given an embedding
  function of its own; and an experiment variant and a judge that name a Gemini model are each
  refused before the run starts, with no request to a provider.
- **SC-010**: On the real models, for each allowed model, the integration tests compare the app's
  estimate of the eight questions' prompts and of the short summary's prompt with the input tokens
  that Google reports for each, and print the largest ratio. It is recorded in `docs/decisions.md`
  and in the profile's comments. When it exceeds what `generation.context.safety_margin` absorbs,
  1 / (1 − `safety_margin`), about 1.11 with today's 0.1, the README and the profile say what the
  window caps in Google's own tokens, as they do for Claude.
- **SC-011**: After a session with a Gemini model, failures and a refused key included, a search of
  the container's logs and library, the saved summaries and the downloads among them, finds no
  trace of the key. The page holds none, since the interface neither asks for the key nor shows it
  (FR-004), which the unit tests of the tabs show, as 009's did.
- **SC-012**: The change leaves `app/services/`, `app/interface/` and `app/main.py` as they are on
  `main` (FR-022), and, since the plan found that the structure needs no change for a third
  provider, `app/config/`, `app/generation/base.py`, `app/generation/cloud.py` and
  `app/generation/factory.py` too: `git diff main --stat` lists none of them when the pull request
  opens, and a unit test keeps the services, the tabs and the commands from naming Google or Gemini
  afterwards. If the implementation finds that it can't, the spec and the plan are corrected
  first, with why.
- **SC-013**: `make lint-check` is clean, and `make test` passes, with unit tests for: Gemini's
  settings read, with both, one or neither set, spaces, a name listed twice and a name in another
  case; a name allowed by two of the three providers, or equal to the local model's, stopping the
  app; the profile's values refused when Gemini doesn't take them; Gemini's models offered after
  OpenAI's, in the choice, the fallbacks and the notices; what a request carries and what it
  doesn't (FR-012); the client's arguments (FR-016, SC-009); each failure of FR-014; the reading
  of Google's stream into text, reasoning, tokens and timings, thought signatures and annotations
  dropped, and the reasoning's tokens counted once; the check's rows, a model that can't serve the
  profile, a rejected model and a timeout included; and the records of an answer and a saved
  summary.
  `tests/unit/test_anthropic_provider.py` and `tests/unit/test_openai_provider.py` pass without a
  change to them, which shows that whatever the feature made shared left both providers as they
  were (FR-021).

## Assumptions

- **One person, on this machine.** The owner uses the app alone, and the interface is published on
  loopback by default. Anyone who can open the interface, or call its API, can spend any of the
  keys, which the README already says.
- **The settings take a new container.** A change to `.env` reaches the app only when `make up`
  recreates the container, which empties the library: `book_001`, and every summary saved from it,
  whichever model wrote it. The owner decides when; the integration tests need only the settings
  exported in the shell that runs them. As 009's checks on the stack did, by the owner's choice,
  the stack checks keep the library: the new code, `config/` and Google's library are put into the
  running container and applied by a restart, and the settings passed to each command. The
  container then differs from its image until the next `make up`, which rebuilds it.
- **The book is saved before the one `make up`.** The browser check needs the settings in the
  app's own environment, so it recreates the container. Before it, the book's original is copied
  out of the container, outside the repository, and added back afterwards, as a new `book_001`;
  what was derived from it, saved summaries included, is made again, not kept.
- **What the checks print stays out of the repository.** The answers and summaries that the
  quickstart's checks print hold the book's text. They are read on the terminal, and a file
  written to count them is kept outside the repository and deleted once counted.
- **Gemini's models follow the prompts written for the local models**, the citation format and the
  no-evidence marker included, or write them in a form that the app already normalizes. SC-003
  checks it. Without tools, Google attaches no grounding to the text, which is read as written; an
  annotation that Google attaches anyway is ignored, neither shown nor recorded. If a prompt has
  to change, that is a decision of its own, measured on the local models too (Principles V and
  VI).
- **Some of what Google's stream reports isn't documented**: the status of a reply cut by its
  token limit, where a recitation arrives, and whether the output tokens already count the
  reasoning's. The plan reads each as research.md R3 and R4 say, the real models settle it
  (`quickstart.md` § 2), and `docs/decisions.md` records the outcome (FR-024).
- **Recitation is Google's to decide.** No request setting turns it off, and changing the prompts
  to avoid it is out of scope (FR-021). The app says it and moves on; SC-004 measures how often.
- **The profile serves models that reason** (Clarifications). Settings that the requests don't send,
  such as a sampling temperature, are left out, and the README says which. The profile holds what
  they do take, such as their reasoning setting and their token limits. The plan sets the values,
  and checks them on the real models, as it did for
  Claude and OpenAI.
- **The owner allows** `gemini-4-neon` alone (Clarifications, Session 2026-11-30), so the level is
  one it takes, and the integration tests and the stack checks run on it. The key comes from a
  project with billing enabled, paid from prepaid credit (Clarifications).
- **The token estimate is unknown.** Gemini's tokenizer is the one Gemma's models share, which the
  app can't load without a Hugging Face login (`config/models.yaml`, Gemma's profile), so the
  profile counts with an approximation, as Claude's does, and SC-010 measures it. If it runs low,
  nothing is lost, since Google refuses a prompt that doesn't fit instead of cutting it: the
  window then caps more of Google's tokens than it says, and the README and the profile say how
  many.
- **The reasoning that Google returns is a summary** of the model's reasoning, when it returns one
  at all, as Anthropic's and OpenAI's are.
- **Google's terms are read when the README is written**, from Google's own pages, and quoted with
  their date: how long abuse-monitoring logs keep prompts, what the free tier allows Google, how
  long a prompt's start stays cached, and the safety defaults. The spec names what the README
  covers, not Google's figures, which change.
- **No prices.** The app shows tokens where it shows them for the other providers, and estimates no
  cost. With Gemini's settings exported, `make test-integration` spends a few cents per allowed
  model, on the owner's project with billing (Clarifications). Google's prices for Gemini 4
  Hydrogen double on 2026-12-01, which changes no setting.
- **Benchmarks don't compare cloud models**: a cloud model has no digest or seed, so a run couldn't
  be reproduced (Principle I). The feature claims no gain in quality or speed and changes no
  default, so no benchmark run is needed (Principle VI).
- **No constitution amendment.** Principle I already covers any cloud provider, with a single
  profile per provider.
- **The steps that `AGENTS.md` adds** apply: the feature reads a new model family's output, so it
  runs clarify, checklist and analyze.
- **A guard test changes**: `tests/unit/test_container.py` takes `gemini` as its example of a
  provider the app doesn't implement; it needs another name.
- **The release**: a feature, so the pull request is titled `feat:`, and its merge makes a minor
  release, v0.12.0 unless another release comes first. Nothing that a user relies on breaks.

## Results of the implementation, 2026-11-30

The implementation is on `feat/gemini-provider`, from `main` at `0dbc20d` (v0.11.0). The owner put
a Gemini API key from a project with billing in `.env`, and `GEMINI_MODELS=gemini-4-neon` alone
(Clarifications, Session 2026-11-30), beside Claude's `claude-opus-5-5` and OpenAI's `gpt-6.2-sol`.
The checks on the real model ran from the host first (`quickstart.md` § 2): the first run met an
empty prepaid balance, and the second, after the owner added credit, passed. The checks on the
stack then ran on the running stack, with the owner's *A Era das Revoluções* as `book_001`: the
locked SDK installed into the app container, `app/` and `config/` copied in, the app restarted,
which kept the library, and Gemini's settings passed to each command (`docker compose exec -e`).
The owner then recreated the stack with `make up`, added the book again, and checked the tabs in
the browser (T037): it passed.

- **The tabs, in the browser (T037): pass.** The model choice listed the local model, Claude's,
  OpenAI's, then `gemini-4-neon (Google)`; a Gemini model with a Claude fallback gave a notice
  naming both providers in order; an answer streamed; the Research tab named Google with its
  tokens, timings and reasoning, and "Check again" checked Google; the Summarization tab's notice
  named Google, and a saved summary's download named `gemini-4-neon` and Google.

- **SC-001: pass.** In the container without Gemini's settings, `doctor` printed Claude's and
  OpenAI's rows as before, and no Gemini row. The unit tests show `ask` printing as before with no
  provider's settings, Claude's alone and OpenAI's alone, and no request reaching Google's client.
- **SC-002: pass.** `doctor` reported `gemini-4-neon` found ("Gemini 4 Neon, 1048576 tokens in").
  With a wrong key, it printed one row, "Google refused the API key", the other rows as before;
  with the key alone, a row naming the missing `GEMINI_MODELS`; with `gemini-no-such-model` in the
  list, that row failing and Neon's passing. A question asked with a wrong key was answered by the
  local model, saying "gemini-4-neon (Google) failed: it refused the API key", once the provider
  read Google's older error form (Corrections below).
- **SC-003: pass.** The integration tests ran Neon on the excerpt: the key check, the five
  answerable cases, the three unanswerable ones and the short summary passed, on 2026-11-30 from the
  host, and again in the whole suite on the rebuilt stack (`make test-integration`: 49 passed, 48
  skipped for local models that aren't pulled, as on `main`; the cloud cases passed on all three
  providers' models). No model was dropped; the other three Gemini 4 models weren't allowed, by
  the owner's choice.
- **SC-004: pass, no recitation.** Neon answered three questions about *A Era das Revoluções*, in
  Portuguese, citing 2, 3 and 4 passages, and summarized the app's chapter 9, the book's
  "Capítulo 2: A revolução industrial", in one step: 62 of 62 chunks, 21 statements cited, none
  without a source, 20,764 tokens read and 3,415 generated, in 38.6 s. None of the four stopped
  for recitation, far below the threshold of more than one. The excerpt's cases met none either.
- **SC-005: pass.** On `book_001`, Neon was given the same two passages, in the same order, as
  `gpt-oss:20b`; the unit tests show the request's system instruction and input equal to the local
  model's prompt and to the answer's final context, not stored, with no tool and no safety or
  sampling setting, the reply check's included.
- **SC-006: pass, in the unit tests.** A saved Gemini summary is left byte for byte by
  `reindex-all --regenerate-summaries`, listed as "(gemini-a-001, Google)", with no request to
  Google, with its settings set or not. On the stack, `reindex-all` didn't run, since it would
  rebuild the owner's library.
- **SC-007: pass.** On the stack: `gemini-no-such-model` then `claude-opus-5-5`, Opus answered;
  `claude-no-such-model` then `gemini-4-neon`, Neon answered, and the local model made no
  generation; an unknown name for each provider, `gpt-oss:20b` answered, the three failures listed
  in order, each with its provider. Each notice named the providers in the sequence's order.
- **SC-008: pass**, in the unit tests, as the criterion asks, the older error form included.
- **SC-009: pass.** The unit tests show Google's client built for the Gemini API at Google's
  address and `v1beta`, with the key from the settings, one attempt and no record mode, with every
  Google variable set, the SDK's real client included; the judges' client reaching Ollama; and no
  ChromaDB collection given an embedding function. On the stack, an experiment whose variant names
  `gemini-4-neon` was refused before it ran ("llm_profiles has no entry for llm.model
  'gemini-4-neon'", still as a traceback, the 008 follow-up), and one whose judge names it ("not on
  the Ollama server"); the inference log held no Gemini request.
- **SC-010: pass.** Google counted 1.133 to 1.146 times the app's estimate on the eight question
  prompts and the summary's: above 1.11, so the README and the profile say the window caps about
  75K of Google's own tokens. Recorded in `docs/decisions.md`.
- **SC-011: pass.** After the checks, the wrong key and the failures included, `grep` found the key
  in none of the container's logs and library, nor in any output of the runs. The page wasn't
  saved and searched; the interface neither asks for a key nor shows one (FR-004), which the unit
  tests of the tabs cover.
- **SC-012: pass.** `git diff main --stat` lists none of `app/services/`, `app/interface/`,
  `app/main.py`, `app/config/`, `app/generation/base.py`, `cloud.py` or `factory.py`.
- **SC-013: pass.** `make lint-check` is clean, and `make test` ran 1,511 unit tests, all passing;
  `tests/unit/test_anthropic_provider.py` and `tests/unit/test_openai_provider.py` are unchanged.

What the real model showed beside the criteria: Neon cites as the app asks and abstains with the
marker every time; it thinks at level `low`, its replies generating 237 to 646 tokens with the
thinking, against OpenAI's 31 to 67 on the same questions; Google's output count leaves the
thinking out (745 read, 32 of output, 81 of thinking, 858 in all), which the provider's count from
the total holds once; it reports the name it was asked for, and its replies ended `completed`; its
description lists `generateContent`, `countTokens` and `batchGenerateContent`. Its speed varies: on
the stack its answers took 18 to 32 s, once 83 s, the eleven integration cases 11 minutes on
2026-11-30, and the whole suite 3.6 minutes on the rebuilt stack. Still unseen, since no request
met them: where a recitation arrives, how a reply cut by its limit is marked, and whether a 403 can
be one model's.

### Corrections during implementation

- **A bad key comes in Google's older error form.** The Interactions API answered a wrong key with
  a 400 holding a list with `{"error": {"code": 400, "status": "INVALID_ARGUMENT", "details":
  [{"reason": "API_KEY_INVALID"}]}}`, not the documented 401 `authentication`, which the provider's
  first version read as "rejected: 400". The stack check with a wrong key found it; the provider now
  reads both forms, and a unit test holds the real body's shape. The Edge Cases, FR-014, research.md
  R4, the data model and the contract say so.
- **An empty prepaid balance** came back as a 402 `payment_required` on every request, said as out
  of credit, tried once: the owner's project had no credit until 2026-11-30.
- **Neon alone** (Clarifications, Session 2026-11-30): the integration tests and the stack checks
  ran on it; SC-004 made four requests, not sixteen.
- **§ 7's chapter is the app's chapter 9**: the app's chapter 2, which the quickstart named, is the
  title page, one chunk.
- **The fallback checks used the models `.env` allows**: `claude-opus-5-5` where the quickstart
  says `claude-haiku-5-5`.
- **Gemini's settings are read in `tests/unit/test_config.py`**, beside the others', where T006
  said `test_model_choices.py`, with a test of the shipped profile; the key's absence is checked in
  the commands' output and the app's log records; a failed attempt's reasoning is checked through
  the service.
- **`tenacity` moved down**, from 9.2.1 to 9.1.4, which `google-genai` 3.6.1 requires.
- **The Interactions API's errors** are imported from `google.genai._interactions`, the only place
  the SDK exports them.
- **The review's fixes** (the owner's `/ship` review, after convergence): a failed interaction's
  error read from the completed interaction's steps; a step error's gRPC number read by its name,
  13 and 14 outages tried again; a stream closing after a status update that ended it, or after an
  `interaction.cancelled` event the SDK can't parse, never sent again; Google's older names read
  without an HTTP status; a reply that isn't Google's JSON one failing check row, not a crash; and
  `httpx2` a direct dependency. 1,529 unit tests pass. None of these cases met the real API during
  the checks, so the stack checks above weren't repeated; the stack runs the code before these
  fixes until the next `make up`.
- **The benchmark checks needed `benchmarks/` in the container**, which the rebuild had removed: its
  datasets and books were copied in, the library untouched.

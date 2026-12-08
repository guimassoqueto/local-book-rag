# Contract: Services

What the tabs, the commands and the benchmark call, and what they get back. Every rule lives here
(FR-038, Principle IV); the types are in `data-model.md`.

## `PanelChoices` (`app/generation/ensemble.py`)

```python
def create_panel_choices(models: ModelChoices, settings: EnsembleSettings) -> PanelChoices
    # Raises ConfigurationError on a fault of the defaults (contracts/configuration.md). Contacts nothing.

class PanelChoices:
    @classmethod
    def off(cls) -> PanelChoices                                   # a deployment's whose flag is off: every panel refused
    enabled: bool
    def defaults(self) -> tuple[tuple[str, ...], str | None] | None  # the panel and the synthesizer; None when off
    def offered(self) -> list[ModelOption]                         # what may take either role: models.offered()
    def synthesizers(self, members: Sequence[str]) -> list[ModelOption]  # those offered, outside the panel
    def describe(self, members: Sequence[str] | None, synthesizer: str | None) -> PanelOptions
    def resolve(self, members: Sequence[str] | None, synthesizer: str | None) -> Panel
    def notice(self, options: PanelOptions, subject: Subject) -> str   # contracts/interface.md
    def choose(self, ensemble: bool, model: str | None, fallbacks: Sequence[str],
               members: Sequence[str] | None, synthesizer: str | None) -> SingleChoice | EnsembleChoice
    def all_failed(self, attempts: Sequence[Attempt], last_error: BookRagError) -> AllModelsFailedError
```

A container built by hand, as a test builds one, gets `PanelChoices.off()`, as a deployment whose
flag is off has.

`choose()` takes everything a tab or a command was given, and says what the request is. It is one
model with its fallbacks, which `ModelChoices.describe()` checks as today, or the ensemble, which
`describe()` above checks. The tabs and the commands call it first and route by what it returns,
so that every rule of a choice, a combination of options included, is the service's (FR-008,
FR-038). `argparse` only parses, as `ModelChoices.describe()`, not the command, refuses fallbacks
for the local model (`specs/008`).

`None` for `members` or `synthesizer` takes the default. `describe()` and `resolve()` refuse with a
`ModelChoiceError`, whose message ends with `Offered: <offered>.` as a sequence's refusals do:

| Case                              | Message, before `Offered: …`                                                                                                  |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| The flag off                      | `The ensemble isn't enabled: set ENSEMBLE_ENABLED, ENSEMBLE_MEMBERS and ENSEMBLE_SYNTHESIZER in .env, then run make up, which empties the library.` (no list) |
| Fewer than two members            | `A panel needs two or more models.`                                                                                            |
| A name given twice                | `gpt-6.2-sol is in the panel twice.`                                                                                           |
| A name not offered                | `claude-opus-5.5 isn't offered.`                                                                                               |
| No synthesizer                    | `Name the model that writes the final answer.`                                                                                 |
| The synthesizer among the members | `gpt-6.2-sol is in the panel, so it can't write the final answer: pick a model outside the panel.`                             |
| A panel or a synthesizer named without the ensemble (`choose()`) | `A panel and a synthesizer belong to the ensemble: ask for it to name them.` (no list) |
| The ensemble with a model or fallbacks (`choose()`) | `The ensemble's models are its panel and its synthesizer: it takes no model or fallbacks of its own.` (no list) |

`synthesizers()` lists the models the tabs offer as the synthesizer beside a panel: those offered,
outside it (FR-003), so that the tabs decide nothing (Principle IV).

`ModelChoices` gains `provider_of(name) -> LLMProvider`, which `sequence()` uses too: the local
model's provider, or a cloud model's from its provider kind; and `offered_list() -> str`, the models
offered as a refusal lists them, `name (where it runs)`, separated by commas
(contracts/configuration.md).

## `in_parallel` (`app/generation/ensemble.py`)

```python
def in_parallel[T](tasks: Sequence[Callable[[Callable[[object], None]], T]]) -> Iterator[Emitted | Finished[T]]
```

Runs each task in a daemon thread of its own, at once, each given an `emit` that queues what it
produces; yields `Emitted(index, item)` as the tasks emit, and `Finished(index, result | failure)`
as each ends. (`Progress`, the library's, keeps its name.) A `BookRagError` is the task's failure;
any other exception is raised once every task has stopped. If the caller stops reading, the tasks
run to their end, and, being daemons, don't keep an interrupted command from exiting (research.md
R3).

## `EnsembleAnswering` (`app/generation/ensemble_answers.py`)

```python
class EnsembleAnswering:
    def __init__(self, settings: Settings, questions: QuestionAnsweringService, choices: PanelChoices,
                 random: Callable[[], Random] = Random) -> None
    def stream(self, question: str, filters: RetrievalFilters, language: str | None = None,
               members: Sequence[str] | None = None, synthesizer: str | None = None,
               ) -> Iterator[RetrievalResult | MembersAsked | MemberDelta | MemberDone | FinalStarted | TextDelta
                             | EnsembleAnswer]
    def answer(self, ...same arguments...) -> EnsembleAnswer
    def answer_file(self, answer: EnsembleAnswer) -> AnswerFile | None     # None: no model wrote a final answer
    def member_file(self, member: MemberAnswer) -> AnswerFile | None       # None: the member failed
```

`answer_file()` and `member_file()` build the Chat tab's downloads, through
`QuestionAnsweringService.answer_file()`, with the notes of `contracts/interface.md`; neither reads a
book or a model, nor writes anything.

`stream()`:

1. **Resolves the panel**, refusing as above before anything is searched or sent.
2. **Searches once**, as a single model's request does, and yields the `RetrievalResult`.
3. **Fits the passages once** (research.md R4). None fit: no model is asked, and the result's
   outcome is `nothing retrieved`, its final answer today's.
4. **Asks the members at the same time**, after a `MembersAsked`, each through
   `question_answering_messages()` and `QuestionAnsweringService.reply_stream()`, so each reply is
   filtered, read and checked as a single model's is. It yields `MemberDelta` as their text arrives,
   and `MemberDone` as each ends. A request that asks no member never yields `MembersAsked`, so the
   Chat tab shows no member's accordion, even for a moment (Edge Cases).
5. **Applies the outcomes** (data-model.md):
   - **Every member failed.** The local model answers alone through `stream_from()`, on the same
     search, with the passages it fits to its own window, after a
     `FinalStarted(..., synthesis=False)`. When it was a member, or fails too, the request raises
     `AllModelsFailedError`, listing every failure in the panel's order, then the local model's.
   - **Every member that answered abstained.** The final answer is an abstention, with no model
     asked (contracts/interface.md, its sentence).
   - **Otherwise, the synthesis.**
6. **The synthesis.**
   - The order is drawn from `random()`, and the answers are sent under letters, an abstention or
     a reply that stopped at its token limit labelled as such (contracts/prompts.md).
   - A caller that stopped reading before this step never resumes the generator, so no
     synthesizer is asked for an abandoned request (FR-011).
   - The prompt is counted exactly. Over the synthesizer's budget, it isn't sent: the synthesizer
     fails with a reason of its own, `too long` (`FailureReason.TOO_LONG`, which no provider
     raises), shown as `the answers don't fit its context, so nothing was sent`, never as the
     provider's rejection of a request it didn't see (FR-025). No member gets a letter, in the
     answer or in its log event, since none stood for one.
   - Otherwise: `FinalStarted(synthesizer, provider, synthesis=True, answers=N)`, N being the
     answers it gets, which the Chat tab's status names rather than counts (Principle IV). Only once
     the caller reads on do the letters go to the members' log events, and the synthesizer is
     asked: a caller that stops at `FinalStarted` sent no answer anywhere, so the members' events
     are written without a letter. The reply streams through `reply_stream()` as `TextDelta`, read
     and checked as any answer.
   - A failure of the synthesizer, as `failed_attempt()` reads it, ends the request with the outcome
     `synthesizer failed`, and no final answer.
   - Whatever ends the request, an unexpected error included, each member's event is written: with
     its letter once the synthesizer was asked, and without otherwise (`MemberLog.write_all()` or
     `abandon()`, FR-034). The same holds for a summary.
7. **Logs** the events of R10, then yields the `EnsembleAnswer`.

The synthesizer gets the question-answering task's parameters, as a member does. A reply that
stopped at its limit with text is the final answer, and the result says so: its final `Answer`'s
generation ends `length` (FR-014).

## `EnsembleSummarizer` (`app/generation/ensemble_summaries.py`)

```python
class EnsembleSummarizer:
    def __init__(self, settings: Settings, summaries: ChapterSummarizer, choices: PanelChoices,
                 random: Callable[[], Random] = Random) -> None
    def summarize(self, book_id: str, chapter_number: int, summary_type: str, language: str | None = None,
                  on_progress: Callable[[str], None] | None = None,
                  members: Sequence[str] | None = None, synthesizer: str | None = None) -> EnsembleSummary
    def stream(self, ...same arguments...) -> Iterator[str | EnsembleSummary]   # the progress, then the summary
    def save(self, summary: EnsembleSummary) -> str          # GenerationError when there is no final summary
    def summary_file(self, summary: EnsembleSummary) -> SummaryFile   # likewise
    def member_file(self, member: MemberSummary) -> SummaryFile | None   # None: the member failed; saves nothing
    # The synthesis's two steps, which summarize() and the benchmark both run:
    def synthesis_prompt(self, synthesizer: LLMProvider, book: Book, chunks: list[Chunk], summary_type: str,
                         language: str | None, summaries: Sequence[ChapterSummary]) -> tuple[list[Message], bool]
    def write_synthesis(self, run: SummaryRun, book: Book, chunks: list[Chunk], summary_type: str,
                        messages: Sequence[Message], read_chapter: bool, summaries: Sequence[ChapterSummary],
                        report: Callable[[str], None]) -> ChapterSummary
```

An answer's synthesis has its counterparts in `app/generation/ensemble_answers.py`:
`synthesis_prompt()`, which counts the prompt exactly and raises `PromptTooLongError` over the
budget, and `synthesize()`, which writes it without streaming, for the benchmark.

`stream()` does the work, and `summarize()` reads it to its end, telling `on_progress` each line.
The Summarization tab reads `stream()`, and yields at each line: Gradio stops a generator whose page
closed at its next yield, but runs a plain handler to its end (measured on Gradio 6.32, T089), so a
summary whose page closed asks no synthesizer (Edge Cases; FR-011). The members already asked run
to their end, and are logged without a letter. An interrupted command stops at once, as before;
once its synthesizer was asked, the request's end is logged as `ensemble synthesis abandoned`, with
what the synthesis's finished steps spent (FR-034).

`stream()`:

1. **Resolves the panel**, then loads the chapter (`ChapterSummarizer.chapter()`), refusing an
   unknown type or chapter as today.
2. **Has each member write its whole summary at the same time**, through
   `ChapterSummarizer.write()`. Their progress is yielded from the calling thread, each line
   prefixed with the member's model: `claude-opus-5-5: Writing the final summary`.
3. **Every member failed.** The local model summarizes alone through `summarize_with()`, after the
   line `Every member failed: <local> summarizes it alone, locally.`, and the outcome is
   `local alone`; when it was a member, or fails too, `AllModelsFailedError`.
4. **The synthesis**, otherwise.
   - The prompt (contracts/prompts.md), fitted as research.md R8 says. Only once it fits, the line
     `<synthesizer>: Writing the final summary from 2 summaries` is yielded: the last before the
     synthesizer is asked. Once the caller reads on, the letters go to the members' log events, and
     the synthesizer is asked. A prompt that doesn't fit sends nothing, and a caller that stops at
     that line never resumes the generator: either way no member gets a letter, and their events
     are written without one.
   - The type's final limit, with a cloud profile's room for reasoning. A reply that stopped
     there counts as a step at its limit, as a final step's does today (FR-019).
   - The reply goes through `_clean_headings`, `cite()` and the references.
   - Then the claim check when `verify_claims` is on.
   - A failure of the synthesizer, a prompt that doesn't fit without the chapter included, ends with
     `synthesizer failed`. A prompt that doesn't fit fails as `too long`, shown as `the summaries
     don't fit its context, so nothing was sent`. `EnsembleSummary.synthesizer_asked` says whether
     the prompt was sent, and `read_chapter` whether the chapter's text was in it, for the report to
     say whether it went (FR-009, FR-021).
5. **Logs**, and yields the `EnsembleSummary`. The synthesis's own steps, and the local model's
   alone, report through `on_progress`.

`save()` writes the final summary with the record of `contracts/records.md`. `summary_file()` builds
the download, whose note names the synthesizer and the members (`contracts/records.md`).

## What the single-model services gain (research.md R13)

No behavior changes: `stream()`, `answer()`, `summarize()` and `save()` call these themselves.

| Service                    | Method                                                               | Was                          |
| -------------------------- | -------------------------------------------------------------------- | ---------------------------- |
| `QuestionAnsweringService` | `search(question, filters, retrieval_config=None) -> RetrievalResult` | inside `stream()`            |
|                            | `budget(llm) -> int`: the window, less the margin and the reply's limit | inside `_fit_in_context`  |
|                            | `fit_passages(llm, passages, frame, reserve=0) -> list[Passage]`     | `_fit_in_context`            |
|                            | `reply_stream(llm, question, messages, chunks)`                      | `_reply`                     |
|                            | `parameters() -> GenerationParameters`                               | `_parameters`                |
|                            | `stream_from(result, sequence, question, language, started, execution_id=None)` | the part of `stream()` after the search; an ensemble passes its request's ID |
|                            | `answer_file(answer, note=None, author=None) -> AnswerFile \| None`, `label_of(provider)`, `origin_of(provider)`: the Chat tab's download, new on 2026-12-07 | new |
| `ChapterSummarizer`        | `chapter(book_id, chapter_number) -> tuple[Book, list[Chunk]]`       | inside `_summarize`          |
|                            | `write(run, book, chunks, summary_type, report) -> ChapterSummary`: the run, a `SummaryRun`, holds the model and the language, and keeps its counts when a step fails | `_write`, with its run |
|                            | `summarize_with(sequence, book, chunks, summary_type, language, report)` | the rest of `_summarize` |
|                            | `cite(text, book_id, chapter_number, chunks)`                        | `_cite`                      |
|                            | `kept(metadata) -> bool`: a cloud provider's, or a synthesis's       | `cloud_written(provider)` (R9) |
|                            | `write_from(run, book, chunks, summary_type, messages, strategy, report)`: the last steps from a final prompt | the end of `_write` |
|                            | `style_of(summary_type)`, `final_limit(summary_type)`, `final_budget(llm, summary_type)` | inside `_summarize` and `_write` |
|                            | `save(summary, extra=None)`, `summary_file(summary, note=None, author=None)`: an ensemble's key and note, and a member's model in the file's name | `save()`, `summary_file()` |
|                            | `origin_of(provider)`, `attempt_record(attempt)`, `tokens_record(provider, read, generated)` | inside `save()` and `summary_file()`; `origin_of()` now `ModelChoices.origin_of()`'s |
| `app/generation/downloads.py` | `file_name(head, parts)`, `name_part(text)`: a downloaded file's name, a summary's or an answer's | `_file_name`, `_safe_name_part` |
| `app/generation/summarization.py` | `SummaryRun`, `chapter_text(chunks)`, `uncited(text)`         | `_Run` (kept as an alias), and new |

`fit_passages()` sets aside the reply's limit, the safety margin, the frame's tokens and `reserve`,
as `_fit_in_context` does with the frame of a question's prompt; the ensemble passes the synthesis
prompt's frame, and the members' answers' limits as `reserve`.

## Log events (FR-034, research.md R10)

| Event                              | Fields                                                                                                                   |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `ensemble member finished`         | `execution_id`, `operation` (`answer_question` or `summarize_chapter`), `letter`, `provider`, `model`, `outcome`, `reason` and `step` when it failed, `prompt_tokens`, `completion_tokens`, `duration_seconds` |
| `question answered by ensemble`    | `execution_id`, `books`, `outcome`, `synthesizer`, `provider`, `members`, `answered`, `abstained`, `failed`, `retrieved_passages`, `context_passages`, `prompt_tokens`, `completion_tokens`, `insufficient_evidence`, `duration_seconds`, and the synthesizer's `reason` when it failed |
| `chapter summarized by ensemble`   | `execution_id`, `book_id`, `chapter`, `outcome`, `synthesizer`, `provider`, `members`, `answered`, `failed`, `read_chapter`, `citations`, `prompt_tokens`, `completion_tokens`, `duration_seconds`, and the synthesizer's `reason` and `step` when it failed |
| `ensemble synthesis abandoned`     | A request stopped once its synthesizer was asked: an answer whose caller stopped reading, its page closed or its command interrupted, or a summary whose command was interrupted, since its synthesis yields nothing a page could stop at: `execution_id`, `operation`, `synthesizer`, `provider`, `duration_seconds`, no outcome; for a summary, the `prompt_tokens` and `completion_tokens` its finished steps spent and the `step` it was in, and for an answer no tokens, which its stream never gave. It replaces `question answered by ensemble` or `chapter summarized by ensemble` |
| `model failed`                     | The local model, alone after every member failed, failing too, as a sequence logs its last model: `execution_id` (the members'), `operation`, `provider`, `model`, `reason` |

A member whose own task ends with an unexpected error, a bug rather than a model's failure, is
logged too, since its request was sent: `outcome` `failed`, `reason` `unexpected error`, which no
`FailureReason` names, never the error's text, and for a summary the tokens and the step its run
had reached. Its event is kept before the error leaves its thread, and written as any other as the
request ends, without a letter.

Every event of a request carries one `execution_id`: the members', the request's, and the local
model's when it works alone, whose `question answered` or `chapter summarized` comes from the
single model's code, given the request's ID (`stream_from(..., execution_id)` for an answer, a
logging context for a summary, which yields nothing meanwhile). A summary closed while its members
wrote asks no synthesizer, so it needs no event of the kind; one whose command is interrupted once
its synthesizer was asked logs `ensemble synthesis abandoned`.

A request event's `prompt_tokens` and `completion_tokens` are the synthesizer's alone, and null
when it wasn't asked: in `local alone`, the local model's own event, `question answered` or
`chapter summarized`, says what it did, as a single model's does, never under the synthesizer's
name. When a summary's synthesis fails, `chapter summarized by ensemble` carries the tokens its
steps spent, the failing one's included when it came back without text, which were billed. An
answer's failed synthesis carries its reply's tokens when the reply came back to its end without
usable text, its whole limit spent on reasoning, say, which its provider billed all the same:
`GenerationError.stats` holds them. A stream that broke before its end reports none, and its `prompt_tokens`
and `completion_tokens` are null. A member's event follows the same rule. A single model's
failed answer records no tokens, as before (FR-033).

No event carries a key, or the text of a book, a question, an answer or a summary.

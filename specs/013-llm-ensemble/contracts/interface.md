# Contract: The tabs and the commands

What the user sees and types (FR-006 to FR-009, FR-015, FR-016, FR-021, FR-025, FR-026; research.md
R7). The examples use the owner's setup: members `claude-opus-5-5` and `gpt-6.2-sol`, synthesizer
`gemini-4-neon`, local model `gpt-oss:20b`. The tabs and the commands print what the services
return; every rule behind these words is in `contracts/services.md`.

With the flag off, the tabs build none of the components below, and the commands refuse
`--ensemble`: everything else is as on `main` (SC-001).

## The choice, in the Chat and Summarization tabs

- **Model**: the single models as today, `<model> · <provider label>`, then `Ensemble`. The local
  model is preselected on every page load. `Ensemble`'s value is `<ensemble>`, which no model's name
  can be: names hold no angle brackets.
- **With `Ensemble` picked**, "If it fails, then" hides, and two controls show, filled in with the
  defaults on every page load:
  - **Panel**: a multiselect of every model offered, its info "Two or more models, each answering
    on its own." (Summarization: "…each summarizing on its own.")
  - **Synthesizer**: a dropdown of the models offered that aren't in the panel, its info "Writes
    the final answer from the panel's, checked against the passages." (Summarization: "Writes the
    final summary from the panel's.")
- **A change to either** updates the notice, or shows the refusal in its place, at once, so that a
  request goes only to the models the notice named (FR-009).
- **Each tab keeps its own** panel and synthesizer until the page is loaded again (FR-007).
- **A choice that the rules refuse** shows the refusal in place of the notice, as a refused sequence
  does today, and a request made with it is refused, before anything is searched or sent.

## The notice (FR-009)

**Chat**:

> The question and the passages found go to Anthropic: claude-opus-5-5 and OpenAI: gpt-6.2-sol,
> which answer it each on their own. Their answers, with the question and the passages, then go to
> Google: gemini-4-neon, which writes the final answer. If a member fails, the final answer is
> written from the others'. If every member fails, gpt-oss:20b answers alone, locally. If
> gemini-4-neon fails, you get the members' answers, without a final one.

**Summarization**:

> The chapter's text goes to Anthropic: claude-opus-5-5 and OpenAI: gpt-6.2-sol, which summarize
> it each on their own. Their summaries, with the chapter's text when it fits, then go to Google:
> gemini-4-neon, which writes the final summary. If a member fails, the final summary is written
> from the others'. If every member fails, gpt-oss:20b summarizes it alone, locally. If
> gemini-4-neon fails, you get the members' summaries, without a final one.

**How the names are written.**
- A cloud model is written `<provider label>: <model>`; models of one provider in a row share its
  label, as a sequence's notice does.
- The local model, in either role, is written `gpt-oss:20b, locally`.
- With the local model among the members, the third sentence from the end reads "If every member
  fails, the request ends with an error."

## The Chat tab, while it works

**The status line**:

| When                                     | Status                                                                                       |
| ---------------------------------------- | -------------------------------------------------------------------------------------------- |
| Searching                                | `Searching the books…` (as today)                                                            |
| The members are asked (`MembersAsked`)   | `Found 5 passages. Asking claude-opus-5-5 (Anthropic) and gpt-6.2-sol (OpenAI)…`             |
| A member answered                        | `gpt-6.2-sol (OpenAI) answered in 1.4 s. Waiting for claude-opus-5-5 (Anthropic)…`           |
| A member abstained                       | `gpt-6.2-sol (OpenAI) found no answer in the passages. Waiting for claude-opus-5-5 (Anthropic)…` |
| A member failed                          | `⚠️ gpt-6.2-sol (OpenAI) failed: it limited the rate. Waiting for claude-opus-5-5 (Anthropic)…` |
| The synthesis starts                     | `gemini-4-neon (Google) is writing the final answer from 2 answers…`                         |
| Every member failed                      | `⚠️ Every member failed. gpt-oss:20b is answering alone, locally…`                           |

**"Download the answer"**, under the final answer's sources, disabled until a final answer that a
model wrote is shown (FR-015).

**The panel's accordions**, under the download and above "Retrieved passages", one per member, in
the panel's order. A Markdown component's label doesn't show in Gradio 6, so the model is named in
the accordion's title. Each accordion:
- **Shows** once the members are asked, which a search that found nothing, or nothing that fits,
  never does: then no accordion shows, even for a moment.
- **Is closed** when the request starts, and stays as the reader leaves it: only the final answer
  is open.
- **Its title** is `claude-opus-5-5 · Anthropic: writing…` until the member ends, then
  `claude-opus-5-5 · Anthropic: answered in 23.4 s`, `…: found no answer`, or
  `⚠️ claude-opus-5-5 · Anthropic: failed`.
- **Until its first words**, its text reads `Writing…`, so that waiting can be told from failing.
- **Its text streams** as the member writes, through the marker and citation filters.
- **When the member answers**, its sources follow, as `sources_markdown()` lists them, then
  `23.4 s · 3,401 tokens read, 802 generated`.
- **When it abstains**, the line `Found no answer in the passages.` follows its text, then its
  sources, if it cited any, the warning `⚠️ The model cited sources that don't exist: 7.` if it
  invented any, and its time and tokens, as an answer's and as `ask` prints them (FR-015).
- **When its reply stopped at its token limit**, the line `⚠️ Stopped at its token limit.` follows
  its text, as the synthesizer is told too.
- **When it fails**, its text is withdrawn and reads `⚠️ Failed after 12.3 s: <reason>.`, the time
  it was waited on (FR-015). When its reply came back without text, such as one whose whole limit
  went on reasoning, its tokens were spent all the same, and follow as an answer's do:
  `3,401 tokens read, 802 generated`.
- **"Download this answer"**, under its text, is offered once the member answered or abstained, and
  stays disabled for a member that failed.

No accordion scores or ranks anything (FR-017).

**The files**, made by the service from the answer alone, and by the browser from the name and text
the service built, as a summary's is (`specs/011-summary-download`):

```text
answer_where-is-the-dog.md              the final answer
answer_where-is-the-dog_claude-opus-5-5.md   a member's

# Where is the dog?

The dog jumps, then rests [1].

## Sources

- [1] The Book, Chapter 2, The garden

---

Synthesized by `gemini-4-neon`, a cloud model from Google, from answers by `claude-opus-5-5`
(Anthropic) and `gpt-6.2-sol` (OpenAI).
```

- **The name** is `answer_`, the question's words as a summary's name writes a title's, and, for a
  member's file, its model's name, within the 100 characters a summary's name keeps to; the
  question's words are what the limit cuts. A question with no word is `answer.md`.
- **The note** of a member's file reads ``Written by `gpt-6.2-sol`, a cloud model from OpenAI, as a
  member of the ensemble's panel.``; of the local model's, after every member failed, ``Written by
  `gpt-oss:20b`, a local model, after every member of the panel failed: <the members>.``; of a single
  model's answer, ``Written by `<model>`, <where it runs>.``
- **No file** for an answer no model wrote: the `all abstained` sentence, and `nothing retrieved`'s.

## The Chat tab, at the end

| Outcome              | Main box                                                       | Status                                                                                                                        |
| -------------------- | -------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `synthesized`        | The synthesis, streamed                                        | `Synthesized by gemini-4-neon (Google) from 2 answers in **52.3 s** · 640 tokens at 41 tokens/s`, then a `⚠️` line per failed member |
| `all abstained`      | `No member of the panel found the answer in the passages.`     | `No member found the answer in the passages, so gemini-4-neon (Google) wasn't asked. In **12.0 s**`, then a `⚠️` line per failed member |
| `local alone`        | The local model's answer, streamed                             | `Answered by gpt-oss:20b (local) in **18.0 s** · …`, then a `⚠️` line per failed member                                     |
| `synthesizer failed` | Empty                                                          | `⚠️ gemini-4-neon (Google) failed: <reason>. The members' answers are below; no final answer was written.`, then a `⚠️` line per failed member |
| `nothing retrieved`  | Today's sentence                                               | As today                                                                                                                      |

A failed member's `⚠️` line reads `⚠️ claude-opus-5-5 (Anthropic) failed: <reason>.`. When its reply
came back without text, the reason is followed by `, after reading 3,401 tokens and generating 802`,
the tokens it spent, as a summary's failed member's line gives them; so is the synthesizer's for
`synthesizer failed`.

The `all abstained` sentence is written in the language the members were asked to answer in, the
one chosen or the question's: `Nenhum membro do painel encontrou a resposta nos trechos.` for a
question in Portuguese. A language given to `ask` is matched whatever its case, `portuguese`, or
by its code, `pt`, as the members were told to write in it. It is in English when that language
isn't English, Portuguese, Spanish, French, German or Italian, or can't be told (FR-012).

The sources under the main box are the final answer's, as today. For `all abstained`, the note
reads `No member of the panel found an answer in the selected books.` When every member and the
local model fail, the tab shows the error that lists every failure, as today. For
`nothing retrieved`, the answer names the synthesizer as the model picked, as today's names the
model picked, and no member's accordion shows.

When the synthesis stopped at its token limit, the status adds a line:
`⚠️ The final answer stopped at its token limit: raise max_tokens in config/generation.yaml.`

## The Research tab (FR-026)

**The latest question's table**:
- **The LLM row** reads `` `gemini-4-neon` (Google), from the panel's answers ``.
- **A row for each member** follows, such as
  `` Member A | `gpt-6.2-sol` (OpenAI): answered, 1.4 s, 812 + 45 tokens ``; a failed member's
  reads `` Member | `claude-opus-5-5` (Anthropic): failed after 1.2 s: it limited the rate ``, and
  ends `` …: it gave no answer, 812 + 45 tokens `` when its reply came back without text.
- **The other rows** are as today, with the final answer's measures.

**The accordions**: "Final context, as sent to the model" shows the synthesis prompt; "The model's
reasoning" shows the synthesizer's; and a third, "The members' prompt, as sent to each", shows the
prompt every member got, one and the same (FR-026), which is what SC-002 compares with what reached
each member's provider. That third accordion exists only with the ensemble on, and shows only after
an ensemble's answer: before the first question, and after a single model's answer, which had no
members, it is hidden, and the tab is as today (FR-033). When nothing was retrieved, the tab says
that no model was asked, in the LLM row: `none: nothing was retrieved, so no model was asked`, or
`none: no passage fitted, so no model was asked`, rather than the synthesizer's name, which would
read as the model that answered.

**The other outcomes** say so in the LLM row, and keep the members' rows:
- `all abstained`: `` none: every member found no answer, so `gemini-4-neon` wasn't asked ``, no
  final context.
- `synthesizer failed`: `` `gemini-4-neon` (Google) failed: <reason> ``, ending `, 812 + 45 tokens`
  when its reply came back without text, with the prompt that was sent, if one was.
- `local alone`: `` `gpt-oss:20b`, alone, after every member failed ``.

## The Summarization tab

**The report**, for `synthesized`:

```text
Synthesized by gemini-4-neon (Google) from 2 summaries, with the chapter's text, in 1 step and 41 s.
Cites 21 passages. Read 20,764 tokens and generated 3,415.
```

- **Without the chapter**: "…from 2 summaries, without the chapter's text, which didn't fit…".
- **Then the usual `⚠️` lines**: statements resembling no passage, steps at their limit, and a line
  per failed member, with the tokens it spent.

**The panel's accordions**, under "Download the summary", one per member, in the panel's order,
closed when the summary is shown. Each is titled `claude-opus-5-5 · Anthropic: summarized in 41 s`,
or `⚠️ claude-opus-5-5 · Anthropic: failed`, and shows the member's report line, as a single model's
summary report reads today, and its whole summary, with its own citations; or why it failed. Its
"Download this summary" downloads the member's summary as a single model's downloads, named
`the-book_chapter_04_standard_claude-opus-5-5.md`, its closing note reading ``Written by
`claude-opus-5-5`, a cloud model from Anthropic, as a member of the ensemble's panel.``; it stays
disabled for a member that failed. Downloading saves nothing (FR-028).

**For `synthesizer failed`**: the report reads `⚠️ gemini-4-neon (Google) failed at step 2: <reason>,
after reading 21,040 tokens and generating 3,120. It was asked with the members' summaries and the
chapter's text. The members' summaries are below; no final summary was written, so there is nothing
to download.`, its step and tokens as a failed member's line gives them (FR-021). The second sentence
says whether the chapter's text went, which the notice could only say it may (FR-009): `It was asked
with the members' summaries, without the chapter's text, which didn't fit.` when it didn't, and
nothing when the prompt didn't fit at all, whose failure reads `failed: the summaries don't fit its
context, so nothing was sent`. `summarize` adds the same sentence to its error, before `Nothing was
saved.` "Download the summary" stays disabled. Each member's summary is still offered from its
accordion.

**For `local alone`**: the report reads `⚠️ Every member failed, so `gpt-oss:20b` summarized the
chapter alone, locally.`, then the local summary's, as today, then a line per failed member (FR-024).

**The progress**, while the members write, is each member's, prefixed by its model, as the commands
print it; a member that fails is said at once, `⚠️ claude-opus-5-5 (Anthropic) failed: <reason>.`
(FR-023).

## The commands

`ask` and `summarize` gain three options:

| Option          | Help                                                                         |
| --------------- | ---------------------------------------------------------------------------- |
| `--ensemble`    | `answer with the ensemble: a panel of models, then a synthesizer` (`summarize`: `summarize with…`) |
| `--member`      | `a model of the ensemble's panel, in place of ENSEMBLE_MEMBERS; repeat for each` |
| `--synthesizer` | `the model that writes the final answer, in place of ENSEMBLE_SYNTHESIZER` (`summarize`: `…the final summary…`) |

`argparse` only parses the options; the service decides what they ask for
(`PanelChoices.choose()`, contracts/services.md). It refuses each of these before anything is
searched or sent, as `error: <refusal>` with status 1:
- `--member` or `--synthesizer` without `--ensemble`;
- `--ensemble` with `--model` or `--fallback`;
- a panel that breaks the rules.

### `ask --ensemble`

- **Standard error**: the notice before anything is sent; a line as each member ends:
  - `gpt-6.2-sol (OpenAI) answered in 1.4 s.`
  - `… found no answer in the passages.`
  - `… failed: <reason>.`

  Then `gemini-4-neon (Google) writes the final answer.`, or
  `Every member failed: gpt-oss:20b answers alone, locally.`
- **Standard output**: the final answer as it streams, then its sources and the closing line, as
  today, the closing line reading `Synthesized by gemini-4-neon (Google) from 2 answers`. A synthesis
  that stopped at its token limit adds, under its sources, `  The final answer stopped at its token
  limit: raise max_tokens in config/generation.yaml.` (FR-014). Then each member, in the panel's
  order:

```text

--- claude-opus-5-5 (Anthropic), answer B ---
<its answer>

Sources:
  [1] <reference>
23.4s, 3401 + 802 tokens
```

- **A failed member** prints `--- claude-opus-5-5 (Anthropic): failed after 1.2 s: <reason> ---`,
  the reason followed by `, 3401 + 802 tokens` when its reply came back without text.
- **When the synthesizer fails**: the members, then on standard error
  `gemini-4-neon (Google) failed: <reason>; no final answer was written.`, status 1. When its reply
  came back without text, the reason is followed by `, after reading 3401 tokens and generating 802`.

### `summarize --ensemble`

- **Standard error**: the notice before anything is sent; the progress, each line prefixed by its
  model (`claude-opus-5-5: Reading part 2 of 5`), and a member's failure as it happens,
  `⚠️ claude-opus-5-5 (Anthropic) failed: <reason>.`; the synthesis's line; the report line,
  `synthesis: 1 steps, 21 cited, 0 statements without a source, 41.0s, gemini-4-neon (Google), from
  2 summaries with the chapter's text, 20764 tokens read and 3415 generated`; then a line per failed
  member.
- **Standard output**: the final summary, then each member's, in the panel's order, under
  `--- claude-opus-5-5 (Anthropic), summary B ---`, followed by its report line as a single model's
  reads, `map_reduce: 62/62 chunks in 9 steps, 30 cited, 2 statements without a source, 41.3s,
  claude-opus-5-5 (Anthropic), 34463 tokens read and 1937 generated` (FR-021).
- **`--save`** saves only a final summary (`Saved to …`). When the synthesizer fails, the members'
  summaries are printed, nothing is saved, and the command says so on standard error, with
  status 1.

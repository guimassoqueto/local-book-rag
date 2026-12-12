# Local Book RAG

A locally hosted RAG system for indexing, searching and summarizing books with
open-weight models. It is a research environment: LLMs, embedding models and retrieval
strategies can be compared under controlled conditions without touching the application
code.

Everything runs on local infrastructure through Docker Compose, and the local model answers by
default. Answers and chapter summaries can also come from a cloud model, Claude, one of OpenAI's
GPT models or one of Google's Gemini models, once its provider's API key is set and when you pick
it for a request (see Cloud models). Nothing else leaves the machine.

## Requirements

- [asdf](https://asdf-vm.com) with the `python` and `uv` plugins. `.tool-versions` pins
  Python 3.13 and uv; `asdf install` installs both.
- Docker Engine with the Compose plugin
- NVIDIA drivers and the NVIDIA Container Toolkit
- For development, [beads](https://beads.gascity.com) (`bd`) 1.3.4 or later, which tracks the
  issues found while working on the project (How changes are made). The application, its tests and
  CI don't need it.

Check that containers can reach the GPU before starting anything:

```bash
docker run --rm --gpus all nvidia/cuda:12.8.0-base-ubuntu24.04 nvidia-smi
```

## Setup

```bash
make env        # copy devtools/.env.sample to .env (won't overwrite an existing one)
make install    # create .venv with the locked dependencies, Spec Kit's CLI among them, and install the git hooks
make beads      # connect this clone to the issue tracker (development only)
```

`make beads` connects the clone to the owner's private issue tracker, `guimassoqueto/issues`, one
beads database for all of the owner's projects. If the tracker isn't cloned beside this repository
(`../issues`), it clones it and runs `bd bootstrap`. Then it writes `.beads/redirect`, a file git
ignores, pointing at the tracker: this repository keeps no issue data of its own. `bd where` shows
the tracker a clone reaches. `BEADS_TRACKER_URL` and `BEADS_TRACKER_DIR` change where the tracker
comes from and where it is cloned, as in `make beads BEADS_TRACKER_DIR=~/src/issues`. Without
beads, or without access to the tracker, everything else works as before, and an agent session
says that beads isn't available. Beads sends anonymous usage metrics (command names, its version,
the platform, never issues); `bd metrics off` turns them off.

Set `APP_UID` and `APP_GID` in `.env` if your user isn't 1000. Files copied into the app container
with `docker compose cp` keep your IDs, and the app can write only to what its own user owns.

To keep answers and summaries in an Obsidian vault, set `OBSIDIAN_VAULT` in `.env` to an existing
folder that your user, `APP_UID`, owns, and `TZ` to your time zone, then run `make up` (see Obsidian
vault). Left empty, the tabs offer downloads instead.

On commit, the pre-commit hook fixes the staged files (trailing whitespace, final
newline, `ruff check --fix`, `ruff format`) and re-stages the fixes, so the commit only
fails on issues that cannot be fixed automatically. The commit message must be a
conventional commit (`feat: ...`, `chore: ...`) with a header of at most 72 characters.

`main` takes no direct or force pushes, admins included, for as long as the repository is public:
GitHub Free enforces its ruleset on public repositories only. Changes land through pull requests,
whose title must be a conventional commit too (`pr-title` workflow), since a squash merge
commits it. Each merge into `main` runs the `release` workflow: commitizen reads the commits
since the last `v*` tag and picks the bump (`fix`/`perf` patch, `feat` minor, `feat!` or a
`BREAKING CHANGE` footer major), then the workflow pushes the tag and publishes a GitHub
release with the changes grouped by type. A merge of only `docs`, `chore`, `ci`, `test` or
`refactor` commits releases nothing. The version lives in the tags: `pyproject.toml`'s
`version` is not bumped, since nothing can push the commit that would bump it.

## How changes are made

Since v0.1.0, every change that isn't trivial goes through [Spec Kit](https://github.com/github/spec-kit),
which keeps what was asked for, and why, next to the code that does it:

| Change                 | Flow                                                                  | Its record                     |
| ---------------------- | --------------------------------------------------------------------- | ------------------------------ |
| A feature              | `/speckit-specify`, `-plan`, `-tasks`, `-implement`, `-converge`      | `specs/NNN-<name>/`            |
| A bug                  | `/speckit-bug-assess`, `-fix`, `-test`                                | `.specify/bugs/<name>/`        |
| An idea to weigh first | `/speckit-assess-intake`, `-research`, `-define`, `-shape`, `-decide` | `.specify/assessments/<name>/` |

These are skills that run inside a coding agent, not terminal commands. They are generated for
Claude Code in `.claude/skills/`, and in `.agents/skills/` for Codex, Cursor, Gemini CLI, Copilot,
OpenCode and the other agents that read it, where Codex calls them as `$speckit-specify`. The rules
every change has to respect are in `.specify/memory/constitution.md`, and `AGENTS.md` says which
flow fits which change. The generated files are never edited by hand: after `make update` brings a
new `specify-cli`, `make speckit-upgrade` regenerates them.

What is still to be handled is tracked in [beads](https://beads.gascity.com), in the owner's
private tracker (Setup). Anything found while working on something else, by an agent or by hand,
becomes a bead instead of a change on the spot: a bug, a vulnerability, a feature, an idea to weigh
first, or a trivial change. Picked up, a bead goes through its kind's flow above, links to the
record and the pull request, and closes when the pull request merges. A feature's tasks stay in
its `tasks.md`. The beads of this repository carry the label `repo:local-book-rag`, and
`AGENTS.md`, Issues, has the rules. Claude Code and Codex sessions start with the commands, from
`.beads/PRIME.md`, through the hooks in `.claude/settings.json` and `.codex/`. From the terminal:

```bash
bd dolt pull                                    # get what other machines recorded
bd ready --label repo:local-book-rag            # what nothing blocks, highest priority first
bd create "<title>" -t bug -p 2 -l repo:local-book-rag -d "<what was seen, and where>"
bd show <id>
bd close <id> --reason "Merged in #<n>"
bd dolt push                                    # send what was recorded here
```

A vulnerability is never described in public before its fix lands. While the repository is
public, it is fixed in a security advisory's temporary private fork (`AGENTS.md`, Issues).

## Running

```bash
make up            # build the app image, start Ollama, ChromaDB and the app, and wait until they're healthy
make pull-models   # first run only: download the models named in config/models.yaml
make doctor        # check the services, the models and the GPU
```

The interface is at <http://localhost:7860>. `docker compose exec app book-rag doctor
--inference` also runs both models, and reports how much of the LLM is on the GPU.

| Command                 | Does                                                        |
| ----------------------- | ----------------------------------------------------------- |
| `make up`               | Build the image, start the stack, wait until it's healthy   |
| `make down`             | Remove the containers, with the library and the models      |
| `make logs`             | Follow the app's logs                                       |
| `make pull-models`      | Download the configured models into Ollama                  |
| `make doctor`           | Check the services, models and GPU, and any cloud provider  |
| `make test`             | Run the unit tests                                          |
| `make test-integration` | Run the tests that need the running stack                   |
| `make lint`             | Lint and format, applying fixes                             |
| `make lint-check`       | Lint and format checks only, no writes                      |
| `make commit`           | Commit through commitizen (conventional commit messages)    |
| `make hooks`            | (Re)install the pre-commit and commit-msg hooks             |
| `make update-hooks`     | Bump the pinned hook revisions in `.pre-commit-config.yaml` |
| `make check-updates`    | List what `make update` would change, naming downgrades     |
| `make update`           | Upgrade all dependencies, naming any that went down         |
| `make speckit-upgrade`  | Regenerate Spec Kit's skills and scripts for a new version  |
| `make reinstall`        | Delete `.venv` and run `make install` again                 |

Nothing is kept in a volume or a host folder, except the Obsidian vault when `OBSIDIAN_VAULT` is set:
it holds your saved notes, not the library, and `make up` and `make down` leave it as it is (see
Obsidian vault). Each container holds its own data: the app has the library and its logs, ChromaDB
the vectors, and Ollama the models. `docker compose stop`, `start`
and `restart` keep all of it. Removing a container deletes what it held, whether `make down` removes
it or `make up` recreates it after a rebuild:

- **The app** is recreated by `make up` after any change to the code or to `config/`, and comes back
  with an empty library. ChromaDB still has the old library's vectors, and the new catalog numbers
  its indexes from 1 again, so the next book would go into the old `book_chunks_v1`, among the
  previous books' passages. Run `docker compose exec app book-rag reset-everything` before adding
  one: it deletes every `book_chunks_v*` collection.
- **Ollama** needs `make pull-models` again: about 14 GB for the configured models.

## Interface

The Gradio interface at <http://localhost:7860> has four tabs:

| Tab           | What it does                                                                        |
| ------------- | ----------------------------------------------------------------------------------- |
| Library       | Upload, replace, remove and reindex books, and reset. Shows each book's status, and the progress of each operation |
| Chat          | Ask about one book, one chapter or several books, and inspect the retrieved passages. With a cloud model set up, pick the model and its fallbacks for the tab. Download the final answer as a Markdown file, or save it to the Obsidian vault when one is set |
| Summarization | Summarize a chapter in any of the types, and download the result as a Markdown file, or save it to the Obsidian vault when one is set. Its own model choice, as in Chat |
| Research      | The latest question from the inside: the model that answered and any that failed first, each stage's scores, final context, reasoning, tokens, timings, and GPU memory |

Everything in it goes through the same services as the commands. Destructive actions need
the same confirmation in both, and errors appear as notifications that stay until dismissed,
because most of them say what to do next. A book that fails while indexing stays in the list
with its reason, and uploading it again retries it.

## Library

The library reads Markdown books, `.md` or `.markdown`. Books are converted to Markdown outside
the application, with Microsoft MarkItDown and whatever plugins suit them, and added as files:

```bash
docker compose cp "01_historia_economica_global.md" app:/tmp/   # the container sees no folder of the host
docker compose exec app book-rag add-book "/tmp/01_historia_economica_global.md"
docker compose exec app book-rag list-books
```

A book's title is its file's name without the extension, as it is, so a book copied into the
container keeps its name on the way: copied to `/tmp/book.md`, it would be titled `book`. A
book has no author. An upload in the interface needs no copy. Books go through extraction,
normalization, structure detection and chunking. The library lives in the app container, under `/app/data`. Each stage's
output stays in `data/processed/<book_id>/r<revision>/` for debugging, and the original file
in `data/original_books/<book_id>/`, from which everything else can be rebuilt. The catalog
in `data/metadata/catalog.db` is the source of truth for what the library holds. A file is
identified by its checksum, so uploading it twice under different names is detected.

Preparing a book:

- **Headings mark chapters and sections.** The outermost level used more than once holds the
  chapters, and the levels below it their sections. A single outermost heading is taken for the
  book's own title line, so its children are the chapters, and its text shows nowhere. A
  heading that says "Chapter N" or "Capítulo N" outranks its depth when depth clearly got it
  wrong, and "Part" headings are seen through. A book without headings is one chapter, titled
  with the book's title.
- **Front matter is optional**, a YAML block between `---` lines at the top. It is removed from
  the text, and only its `language` (or `lang`) is read: the language is detected from the text
  otherwise. Front matter that doesn't parse, or isn't closed, stays in the text.
- **What isn't the book's text is left out** before the language is detected and the chapters are
  found:
  - **Project Gutenberg's header and license.** A book that holds both of Gutenberg's own markers,
    "\*\*\* START OF THE PROJECT GUTENBERG EBOOK … \*\*\*" and the matching END line, keeps only
    what lies between them.
  - **A table of contents or a printed index.** A heading that reads, in full and in any case,
    "Table of Contents", "Contents", "Sumário", "Index" or "Índice remissivo" goes with everything
    under it, down to the next heading at its level or above. A heading that only contains one of
    these words stays.

  A publisher's pages without a heading, such as a catalog record or a copyright notice, stay in
  the chapter they end up in: remove them when converting the book.
- **The file is checked** before anything is stored: it must be UTF-8, hold no binary data, and
  be at most 512 MB.
- **A PDF or an EPUB is refused**, with a message to convert it to Markdown first. In the
  Library tab, the file pickers offer only Markdown, and a PDF or EPUB dropped on them anyway is
  refused by Gradio before the application sees it.

A chapter's `number` is its position in the book, which is unique where printed numbers are
not (a preface has none). The printed number stays in its title. Text before the first
chapter goes to chapter 0, "Front matter". The cleaning that follows extraction applies to any
text: Unicode composition, ligatures, invisible characters and whitespace.

Chunk sizes are measured with the embedding model's own tokenizer, set in
`embedding_profiles` in `config/models.yaml`. Tokenizers are downloaded on first use and
never reach the network again.

### Changing the library

```bash
docker compose exec app book-rag replace-book book_001 /tmp/new_name.md
docker compose exec app book-rag remove-book book_001 [--archive]
docker compose exec app book-rag reindex-book book_001
docker compose exec app book-rag reindex-all [--regenerate-summaries]
docker compose exec app book-rag reset-index
docker compose exec app book-rag reset-everything
```

| Operation          | Effect                                                                  |
| ------------------ | ----------------------------------------------------------------------- |
| `add-book`         | Adds one book. Others aren't touched. The same file twice is refused    |
| `replace-book`     | Swaps a book for a new document, keeping its ID                         |
| `remove-book`      | Deletes one book and what is derived from it. `--archive` keeps the original in `data/archive` |
| `reindex-book`     | Processes a book again from its original. This retries a failed book    |
| `reindex-all`      | Rebuilds the index from the originals with the current configuration    |
| `reset-index`      | Empties the library, keeping the originals, which `reindex-all` brings back |
| `reset-everything` | Deletes the whole library, originals included                           |

`scripts/reset_library.sh` and `scripts/reindex_library.sh` do the same from the host. None of
this touches the models in Ollama. The destructive operations ask for
confirmation in the service layer, so Gradio and the commands can't differ: a book's ID to
remove it, `RESET INDEX`, or `DELETE EVERYTHING`.

How changes stay safe:

- A book's chunks carry a revision. A replacement is indexed next to the live one, and stays
  out of searches until it is verified, when one SQLite transaction moves the book over. So
  a failure leaves the book as it was, and at no moment does a search find a mix of both.
- `reindex-all` does the same at the scale of the library. A staging collection fills up while
  the old index keeps answering, and every book moves in one transaction.
- Each change is journaled in the catalog while it runs. After a crash, the next start or the
  next change reads the journal, and either finishes the change or undoes it, depending on
  whether the swap had happened.
- Saving a summary is a change too, and so is each summary that `reindex-all
  --regenerate-summaries` writes again. Its two files are written in full beside their places,
  then moved in, so a crash leaves the summary saved before it or the new one, never half of each.
- A lock file lets one change happen at a time across the interface and the commands.
  Searches don't wait for it. The operating system releases it when a process dies.
- Each original has a `source.json` next to it, because `reset-index` clears the catalog: it
  is what lets `reindex-all` bring the books back with their IDs.

Index versions are never reused, even after `reset-everything`, because a running server
identifies an index by its version and must not mistake a new one for the one it has cached.
The catalog keeps the count, so a new app container starts it over (see Running).

### Following an operation

The Library tab shows the progress of its seven operations in an area under the index status:

- **The operation**, its book, and the time since it began, as 0:38.
- **The stage it is in**, with its position: "Embedding the chunks — stage 4 of 5". A bar fills where
  the stage is counted: the chunks as they are embedded, and, in a reindex, the books and the saved
  summaries. Where it isn't counted, the bar moves without filling: extracting the text, which
  takes a tenth of a second or less, preparing the chunks, saving them, the steps of a removal and
  of the resets.
- **The time left** in a stage of chunks, once it has run 3 seconds and done a tenth of its
  items: "about 15 s left", or "about 2 min left". Books and summaries are counted without one,
  since they differ too much in size for those done to say much about those left.
- **For a reindex**, the book being indexed, with its own step, and a line saying that questions
  keep working on the current index meanwhile.

From the click until its first stage, the area says the operation is starting, and the seven
buttons stay disabled until it ends. Then the area keeps one line: what the operation did, or the
stage it failed in and why, with the book and its step for a reindex. An operation refused before
it began, such as a duplicate, a wrong confirmation or a busy library, shows no stage. The
progress belongs to the page that started the operation: another page, or the same one reloaded,
doesn't see it, and has a new operation refused as busy until it ends. An operation can't be
stopped midway.

The commands print the same stages to the error stream: a line as each stage starts, a count line
at most every 2 seconds, and `done` or `failed while …` at the end. Standard output keeps their
result, so `reindex-all` prints only its report there.

Each stage also leaves a line in the app's log, `logs/app.jsonl`, when it ends: `stage finished`
or `stage failed`, with `stage`, `done`, `total` and `unit` when it was counted,
`duration_seconds`, and `within` and `item` (the book's ID)
for a step of a reindex. Every line carries the operation's execution ID, and none carries a
title, a file name or text from a book.

## Index

Chunks go into one ChromaDB collection per index version, `book_chunks_v1` to begin with,
where every record carries its book, chapter, section, language, embedding model and
index version. Which index is active is recorded in the catalog, along with everything that
shaped it: the embedding model and the digest of its weights, its dimensions, as read from
the model, and the chunking settings.

Vectors from different models never meet. When any of that changes, even when a tag is
pulled again and brings new weights, `doctor` reports it, new books are refused, and the
index stays as it is until an explicit `reindex-all`. Questions keep working meanwhile,
because they are embedded with the model that built the index, not the configured one. The
query template is the exception: it changes how questions are embedded, not what is stored,
so it can be tuned freely.

Embedding runs on different devices depending on the work, set in `config/models.yaml`:

| Work                  | On the GPU                 | On the CPU                 |
| --------------------- | -------------------------- | -------------------------- |
| Indexing              | 59 chunks/s, batches of 64 | 5 chunks/s                 |
| A query, model loaded | 6 ms                       | 16 ms                      |
| A query, cold start   | 9.2 s                      | 0.5 s                      |

So indexing uses the GPU, unloading the LLM first, and queries use the CPU, which leaves the
LLM alone in VRAM. `embedding.batch_size` is 16, which gives 32 chunks/s; 64 is nearly twice
as fast.

Each request names its device. Left unset, Ollama keeps whatever runner is already loaded,
so a model that a query placed on the CPU would stay there for a whole book.

Both models return unit vectors, and input longer than the model's context is refused rather
than truncated, which is what Ollama would do silently by default.

## Retrieval

```bash
docker compose exec app book-rag search "What is opportunity cost?" --book book_001 --chapter 4
```

`search` shows what the system retrieves, with each stage's score. It accepts filters by
book, chapter, section and language. `config/retrieval.yaml` picks the strategy:

| `strategy` | Finds passages through                                                            |
| ---------- | --------------------------------------------------------------------------------- |
| `dense`    | Nearest neighbors in ChromaDB                                                     |
| `bm25`     | Term matching, stemmed in the book's language, ignoring accents and old spellings |
| `hybrid`   | Both, merged by `fusion.method`: `rrf` on ranks, `weighted` on scores             |

Reranking is a separate stage on top of any of them, in `retrieval.reranker.enabled`. It runs
inside the app through sentence-transformers, since Ollama has no reranking API. Both
candidates load the same way, so switching is a matter of `reranker.model` in
`config/models.yaml`. On the CPU, the default, it takes 4 s for the 24 passages of a typical
search, and 0.6 s with `device: cuda`.

Every book is searched on its own and the results are taken in turns. With one global
top-k, a question comparing two books could come back with passages from only one of them.

The BM25 index is built in memory over exactly the chunks a search may return, about 60 ms
for a 1,300-chunk book. So there is no second index on disk to keep in step with ChromaDB, and
term rarity reflects the part of the book being searched.

Portuguese books printed before the spelling reforms spell many words differently from today:
*Quincas Borba* has Sophia, elle and facto where a reader types Sofia, ele and fato. With
`bm25.historical_spelling` on, lexical search treats both spellings as one word, in either
direction. It is off by default: on the benchmark, it didn't improve lexical search by more than
noise, and the default configuration came out the same (`docs/benchmark-results.md`).
- **Only the words it compares are folded.** Passages are shown as the book prints them, nothing
  stored changes, and switching the setting needs a restart (see Deployment notes), not a reindex.
- **It needs `stemming`**, and applies only to books in Portuguese.
- **A few modern words are left as they are**, where a pattern would merge them with another, as
  pacto with pato. `docs/decisions.md` has the measurement behind this.

## Questions

```bash
docker compose exec app book-rag ask "What is opportunity cost?" --book book_001
docker compose exec app book-rag ask "Quais são os argumentos?" --book book_001 --chapter 4
docker compose exec app book-rag ask "Compare how they treat trade." --book book_001 --book book_002
docker compose exec app book-rag ask "What is the harm principle?" --language Portuguese
docker compose exec app book-rag ask "What is the harm principle?" --model claude-sonnet-5-5
docker compose exec app book-rag ask "What is the harm principle?" --model gpt-6.2-sol --fallback claude-sonnet-5-5
docker compose exec app book-rag ask "What is the harm principle?" --ensemble
docker compose exec app book-rag ask "What is the harm principle?" --book book_001 --vault
```

With the ensemble on, `--ensemble` sends a question to a panel of models and a synthesizer (see
Ensembles). `--vault` saves the answer to the Obsidian vault (see Obsidian vault).

Under the final answer, the Chat tab offers "Download the answer", a Markdown file named
`answer_<the question's words>.md`, for every answer a model wrote, a single model's included: the
question as its title, the answer, its sources, and a note naming the model. When the model cited a
number that matches no passage it was given, the file says so under the sources, as the tab does:
`⚠️ The model cited sources that don't exist: 6.` With the Obsidian vault set, "Save to vault" takes
its place, and adds the answer at the end of its book's questions file (see Obsidian vault).

Answers come from the retrieved passages, with numbered citations that resolve to the book,
chapter and section. When the passages don't hold the answer, the model is told to say so
instead of answering from general knowledge. It opens such a reply with a marker, and the
application shows the reply as an abstention: "The model found no answer in the selected books".

Some models sometimes abstain in words, without the marker: asked who did something, they reply
that the passages say only "someone". With `check_abstentions: true` in a model's profile in
`config/models.yaml`, the model reads each reply without the marker again, in one short call,
and an abstention it finds is shown as one. The request's log counts that call's tokens with the
reply's. It is on for the Claude models (see Cloud models). A check that fails, or can't be
read, leaves the reply an answer. It can still take a partial answer for an
abstention: `docs/decisions.md` has its measurements.

Passages are fitted to the context window before anything is sent, reserving room for the
reply and `generation.context.safety_margin`. This matters: Ollama doesn't refuse a prompt
that is too long, it silently cuts it and answers from what is left. Token counts come from
each model's own tokenizer, set in `llm_profiles` in `config/models.yaml`, and for `gpt-oss`
they match Ollama's count exactly.

Models differ in more than quality, and none of the code above the provider depends on it:

- Reasoning is set per model in `llm_profiles`, and checked against what the model supports.
  `gpt-oss` reasons whatever it is told, so its setting is `low`.
- Reasoning counts against `max_tokens`. If it uses all of it, the result is an error, not
  an empty answer.
- `gpt-oss` cites as `【3】`, however the prompt shows it. Citations are normalized, and text
  in code is skipped: `t = [1, 2, 3]` is a list, not three sources.
- Told to answer "in the language of the question", `gpt-oss` answered some English questions
  in Spanish. The question's language is identified and named in the prompt instead, unless
  the question is too short to tell, and `--language` overrides it.
- When the search leaves no passage to give a model, no model is asked, and the answer is an
  abstention the application writes, in the language a model would have answered in: one of the
  six the Chat tab offers, given by name or code, or else English.

## Summaries

```bash
docker compose exec app book-rag summarize book_001 4 --type comprehensive --save
docker compose exec app book-rag summarize book_001 4 --model claude-sonnet-5-5 --fallback claude-opus-5-5
docker compose exec app book-rag summarize book_001 4 --ensemble --save
```

The types (`brief`, `standard`, `comprehensive`, `analytical`) and their lengths are in
`config/generation.yaml`. The Summarization tab opens on `comprehensive`, and so does a call to its
HTTP API that names no type; `summarize` writes `standard` unless `--type` says otherwise. A saved
summary goes to `data/summaries/<book_id>/`, with a JSON
file saying how it was made. Saving one changes the library, so `--save` holds the library from
before the model starts until both files are in: meanwhile no book can be added, replaced or
removed, and with another change already running, the command is refused before any model is
called. Questions and summaries that aren't saved go on as usual. A save cut short is finished or
undone at the next start. A summary is in the book's language unless `--language` names another,
and its section headings are given to the model already in that language: asked to translate
them, a local model kept the English ones.

Summaries don't use retrieval to pick their material: the top passages for "summarize this"
would leave out most of a chapter. Every chunk goes through map-reduce instead:

1. A chapter that fits in the context is summarized directly.
2. Otherwise, consecutive chunks are grouped in batches that a reply can do justice to, far
   smaller than what the context would hold, and each batch gets a partial summary.
3. A reply cut off by its token limit has lost the end of its batch, so the batch is redone
   in two halves. This is what makes the coverage figure mean something: `chunks_covered`
   counts chunks in steps that finished.
4. Partial summaries are sized to fit the final prompt together. Very long chapters merge
   them first, a few at a time. Models overrun the length they are given, `gpt-oss` by twice,
   so a round of merges that barely condenses asks the next one for half as much.

Citations in a summary are computed, not claimed. Models don't carry source tags through
several rounds of summarizing: `gpt-oss` was seen numbering them upward, `[S1] [S2] [S3]`,
whatever they pointed at. So the model writes no citations, and each finished statement is
looked up among the chapter's chunks through the vector index, citing the passage it
resembles. It costs milliseconds per statement, and works the same for every model.
Statements close to no passage stay uncited and are counted, as the first place to look
for something the model added. The references give each passage's section and quote its
opening words, because that is how to find it: books have no pages. They go under a heading in
the summary's language, as its sections are, or in English for a language outside the six.

A saved summary's JSON file also records its model's provider, the models that failed before it,
and, for a cloud model, the tokens it read and generated. `reindex-all --regenerate-summaries`
writes the saved summaries again with the local model, except those a cloud model wrote: it leaves
them as they were, lists them, and calls no cloud model (see Cloud models). It keeps an ensemble's
synthesis too, whichever model the synthesizer was, and its record names the synthesizer and the
members (see Ensembles).

The Summarization tab doesn't save into the library. Without the Obsidian vault, its "Download the
summary" saves a Markdown file on your machine, such as `02-a-era-das-revolucoes_chapter_06_brief.md`, named after the book,
the chapter, the type and the language asked for. The file opens with a title naming the book and
the chapter, and a line naming the type. Then comes the summary as the tab shows it, with its
citations and references, and, after a rule, a note naming the model that wrote it: ``Written by
`gpt-oss:20b`, a local model.``, or which cloud provider's model it was. The browser makes the file
from the page, so a download works however long after the summary was made, and reaches no
server. With the vault set, "Save to vault" takes its place, and keeps the summary as its chapter's
one summary, in the book's `Summaries`, in place of the last one whatever its type (see Obsidian
vault). Keeping a summary in the library,
where `reindex-all --regenerate-summaries` finds it, is `summarize --save`'s.

## Cloud models

Answers and chapter summaries can come from Claude, through Anthropic's API, from OpenAI's
models, through OpenAI's API, or from Google's Gemini models, through the Gemini API, beside the
local model. Each provider takes two settings in `.env`, and both are needed:

```dotenv
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODELS=claude-sonnet-5-5,claude-opus-5-5
OPENAI_API_KEY=sk-...
OPENAI_MODELS=gpt-6-luna,gpt-6.1-terra,gpt-6.2-sol
GEMINI_API_KEY=AIza...
GEMINI_MODELS=gemini-4-carbon,gemini-4-argon,gemini-4-neon,gemini-4-hydrogen
```

Each `*_MODELS` is the list of models the tabs and the commands offer, in that order, Claude's
first, then OpenAI's, then Google's. With one setting of a provider alone, none of its models is
offered, the log says which one is missing, and so does `doctor`; each provider's settings decide
its own models alone. A name that two providers offer, or that is also the local model's, stops
the app at startup, since a request naming it couldn't say where it goes. **Setting or changing any of them takes `make up`,
which recreates the app container and empties the library** (see Running): add the books again
afterwards, after `reset-everything`.

**OpenAI's key and models.** The key is an API key from platform.openai.com, whose organization
pays per token. A ChatGPT subscription isn't one, although ChatGPT Pro and Business plans can
claim monthly API credits for an API organization their owner also owns, which its key then
spends. `OPENAI_MODELS` holds models that reason, GPT-5 and later: OpenAI's profile sends each
request a reasoning effort, which a model that doesn't reason refuses, failing every request it
gets. OpenAI streams some models only to a verified organization (Settings, Organization, General,
on platform.openai.com); such a model fails at once, saying so, and is never asked again without
streaming.

**Google's key and models.** The key is a Gemini API key from Google AI Studio
(aistudio.google.com), not a Google One or Gemini app subscription, and Vertex AI, Google Cloud's
route to the same models, isn't supported. Use a key from a project with billing enabled: on the
free tier, Google may use what it is sent, a book's passages and your questions or a whole
chapter, to improve its products, and people may read it, and the free tier doesn't serve some
models at all, such as Gemini 4 Hydrogen, which then fail as rejected. AI Studio's Projects page,
<https://aistudio.google.com/projects>, shows each project's tier. `GEMINI_MODELS` holds plain
names, as Google's model pages give them, without `models/`, of Gemini 3 and later: Google's
profile sends each request a thinking level, which Gemini 2.5, which takes a thinking budget
instead, and some of Google's open models refuse, failing every request they get. The level must
be one that every allowed model takes: the Gemini 4 models take `low`, `medium` and `high`, and
none takes `minimal`, which passes startup, since Google's description of a model doesn't list its
levels, and fails every request; the integration tests catch it.

**What goes where.** The local model stays the default, on every page load and in every command,
unless `ENSEMBLE_DEFAULT` opens the Chat and Summarization tabs on the ensemble (see Ensembles).
A cloud model answers only a request that picks it, or that a tab opened on the ensemble sends: the
Model dropdown in the Chat or the Summarization tab, each tab keeping its own choice, or `--model`
in `ask` and `summarize`. Before
anything is sent, a notice says what goes to which provider: for a question, the question and the
passages found, which are the Research tab's final context; for a summary, the chapter's text, in
one step or several. Nothing else from the library is sent, and the app contacts a provider at no
other time, except when you ask for a check: `doctor`, or "Check again" in the Research tab, which
send the key and the allowed models' names and run no inference. Each provider handles what it is
sent under its own terms for API data; read them before setting a key:
- **Anthropic**: its commercial terms, <https://www.anthropic.com/legal/commercial-terms>, and its
  privacy policy, <https://www.anthropic.com/legal/privacy>.
- **OpenAI**: its policies, <https://openai.com/policies/>, and its data controls,
  <https://developers.openai.com/api/docs/guides/your-data>. Each request asks OpenAI not to store
  it for later retrieval, enables no tool, such as web search, and carries no identifier of you or
  the library. OpenAI still keeps abuse-monitoring logs for up to 30 days, and caches the start of
  a prompt for about 30 minutes to bill a repeat less, which no request can turn off. It trains on
  API data only if the organization has opted in to share it: check that setting in OpenAI's
  dashboard, since the app can't change it.
- **Google**: the Gemini API's additional terms, <https://ai.google.dev/gemini-api/terms>, and its
  Interactions API's storage, <https://ai.google.dev/gemini-api/docs/interactions>, as read on
  2026-11-28. Each request asks Google not to store it (`store: false`): unasked, the Interactions
  API keeps a request and its reply for 55 days on a project with billing, and one day on the free
  tier, so that a later request can continue it. It enables no tool, such as Google Search, carries
  no identifier of you or the library, and sends no safety setting, so Google's defaults apply,
  which are off for Gemini 2.5 and later in every category a request can set
  (<https://ai.google.dev/gemini-api/docs/safety-settings>); the filters no setting turns off still
  apply. On a project with billing, Google doesn't use what it is sent to improve its products, and
  logs prompts and replies for "a limited period of time", which the terms don't quantify, solely
  to detect abuse. It caches the start of a prompt of at least 4,096 tokens on the Gemini 4 models
  on its own, to bill a repeat less, for a time its page doesn't give
  (<https://ai.google.dev/gemini-api/docs/caching>), and no request can turn that off. AI Studio can
  also log a project's requests, 55 days by default, a setting of the project that a request's
  storage choice doesn't control: check that both of its toggles, for the Interactions API and for
  `generateContent`, are off in the Settings of the Logs dashboard,
  <https://aistudio.google.com/logs>.

**Fallbacks.** "If it fails, then" in a tab, or `--fallback`, repeated, in a command, lists other
cloud models to ask in order, from any provider: a Gemini model, then Claude Sonnet, then an
OpenAI model, for example. The local model ends every sequence, so a request always gets an answer
unless the local model fails too. A model fails when its provider refuses the key, doesn't know the
model, limits the rate, is down or overloaded, can't be reached, rejects or declines the request,
sends nothing at all for 120 seconds, or when the model replies with no text; and, for OpenAI and
Google, when the account is out of credit or over a spending or usage limit, which both send with
the status of a rate limit but the app tells apart by their code. A rate limit, an overload or a
lost connection is tried again twice first, a few seconds apart; a silent model, or an account that
can't pay, never is. For Google:
- **A reply that repeats its source too closely** is stopped by Google, which a book's own text can
  cause: it is said as "it declined the request (its reply repeated its source too closely)", and
  the next model answers. No request setting turns this off.
- **A 403**, Google's `permission_denied`, is a rejection with its code, as OpenAI's is: the key
  restricted to other APIs, blocked as leaked, the API not enabled on the project, or the project
  needing verification or billing changes. Google's troubleshooting page says what to check for
  each, <https://ai.google.dev/gemini-api/docs/troubleshooting>.
- **A reply that Google leaves unfinished**, asking for another request to continue it, fails, and
  is never continued, which would bill its input again. The next model
starts from the beginning: the Chat tab removes the text the failed one wrote, and `ask` says on
standard error that the text above is discarded. Each failure is said as it happens, and again
with the answer or the summary. A reply cut off by its token limit, and an abstention, are
answers, not failures.

**The Research tab** names the model that answered, as its provider reported it, with that
provider, and each that failed first. For a cloud model, model loading and prompt processing are
unavailable, the generation's speed and time are measured by the app, network included, and the
reasoning is the summary the provider returns, or "None came back". OpenAI's models, at the effort
`low` that their profile sets, often don't reason at all on these tasks, so none comes back; a
summary that does may be written in another language than the answer. If OpenAI refuses to
summarize a model's reasoning, the request is sent once more without asking for it, and the answer
stands. Google's models return a summary of their thinking, which may also come in another
language; its generated tokens count the reply's and the thinking's, each once.

**Settings.** What every model of a provider shares is its profile in `config/models.yaml`,
`cloud_profiles.anthropic`, `cloud_profiles.openai` and `cloud_profiles.gemini`: the window the app
works with (64K tokens, far below the models' own, to cap what one request sends), the reasoning
effort, Google's thinking level, the room set aside for reasoning, whether a reply without the
marker is read again, and the timeout. An effort that a provider doesn't take stops the app at
startup, and OpenAI's and Google's profiles must name one. The task limits in
`config/generation.yaml` apply, with the reasoning room added; their temperature doesn't, since the
current Claude and GPT-6 models take no sampling setting, and no request to Google sends one.
Tokens are counted with `o200k_base`:
- **Claude's** tokenizer isn't public, and Claude counts about one and a half times as many tokens
  for the same prompt, more than the safety margin absorbs: the 64K cap is about 100K of Claude's
  own tokens.
- **OpenAI's** models counted 1.015 to 1.018 times the app's estimate on the integration tests'
  prompts, the messages' formatting, so the cap is about 64K of OpenAI's own tokens.
- **Google's** tokenizer, a SentencePiece vocabulary, isn't shipped: Gemini 4 Neon counted 1.133
  to 1.146 times the app's estimate, more than the safety margin absorbs, so the 64K cap is about
  75K of Google's own tokens.

Nothing is lost to a miscount, since every provider's API refuses a prompt that doesn't fit instead
of cutting it, and the models' own windows are far larger. `doctor` checks that OpenAI knows each
allowed model, but OpenAI's description of a model holds no window and no settings, so it can't
tell whether a model takes the profile's effort: the first request finds out. Google's description
says more: `doctor` fails a model's row when Google describes it as not thinking, as not
generating text, or with an input limit below the profile's window, but not when it doesn't take
the profile's level, which the description doesn't list.

**Costs and the key.** Each provider bills each request, a failed one included. An answer from
Claude without the no-evidence marker costs one more short call, since Claude Haiku 5.5 sometimes
abstains in words and Anthropic's profile has `check_abstentions` on; OpenAI's and Google's are
off, since their models wrote the marker every time. Google bills a reply's thinking as output, and
the generated tokens shown count it. A Gemini API project pays from prepaid credit: when it runs
out, every request fails, said as the account being out of credit (`payment_required`), and the next
model answers; add credit in AI Studio's Billing. A cloud summary's report shows the tokens it read and
generated, and those of each attempt that failed. The keys are in the app container's
environment: anyone who can open the interface, or call its API, can spend them (see Deployment
notes).

**Before trusting a model,** run the integration tests on it: with a provider's settings exported
in the shell, `make test-integration` runs each model of its list on an excerpt written for the
test, five questions it answers, three it doesn't, and a summary, and checks how the app reads
what the model writes. They cost a few cents per model, and each provider's are skipped without
its settings. A model allowed later is trusted once it has passed them.

**What stays local:** embeddings, reranking, benchmarks and their judges. A cloud model has no
digest and no seed, so its results can't be reproduced, and the index, every search and every
comparison rest on those. An experiment or a judge that names a cloud model is refused before the
run starts.

## Ensembles

A question or a chapter can also go to an ensemble: a panel of two or more models answers it, each
on its own, and a synthesizer, a model outside the panel, writes the final answer from the
question, the same passages and the panel's answers. For a chapter, each member writes its whole
summary, as a single model would, and the synthesizer writes the final one from theirs, with the
chapter's text when it fits beside them. It is one round: no member sees another's answer, and
nothing is scored or ranked. Three settings in `.env` offer it, and a fourth opens the tabs on it:

```dotenv
ENSEMBLE_ENABLED=true
ENSEMBLE_MEMBERS=claude-opus-5-5,gpt-6.2-sol
ENSEMBLE_SYNTHESIZER=gemini-4-neon
ENSEMBLE_DEFAULT=false
```

**The settings.** The flag only offers the ensemble: the Model choice of the Chat and Summarization
tabs ends with "Ensemble", and `ask` and `summarize` take `--ensemble`. Each request still picks
it, and the local model stays the default, unless `ENSEMBLE_DEFAULT` is `true` (below).
`ENSEMBLE_MEMBERS` is the default panel, two or more of the models offered, comma-separated, and
`ENSEMBLE_SYNTHESIZER` the default synthesizer, one model offered outside the panel: the local
model, or a model allowed in a provider's `*_MODELS`. With the flag `false`, empty or unset, nothing
changes, `doctor` included. **Setting or changing any of them takes `make up`, which empties the
library** (see Running). A fault in them, such as a name that isn't offered, a panel of one, or the
synthesizer in the panel, stops the app at startup, naming the setting and the models offered:
fixing it takes another `make up`, which empties the library again. `doctor` shows the defaults in a
row of their own, `ensemble`.

**Tabs that open on the ensemble.** With `ENSEMBLE_DEFAULT=true` beside the flag, the Chat and
Summarization tabs open on Ensemble on every page load, "Panel" and "Synthesizer" showing the
defaults, and the notice showing what goes to which provider before anything is sent. "Model" can't
be picked until the tab has opened on Ensemble, a moment after the page draws: Gradio covers it
while the tab opens, and it stays locked underneath. You can then pick another model before asking,
and the next page load opens on the ensemble again. Only the page does: `ask` and `summarize` keep
the local model unless they name another, and so does a call to the tabs' HTTP API that names no
model, since neither shows a notice. `ENSEMBLE_DEFAULT` takes `true` or `false`, `false` when empty
or unset; any other value, or `true` without `ENSEMBLE_ENABLED=true`, stops the app at startup.
`doctor`'s `ensemble` row then ends with "the Chat and Summarization tabs open on it".

**Another panel for a request.** In a tab, with Ensemble picked, "Panel" and "Synthesizer" start at
the defaults; a change applies to that tab's requests until the page is loaded again, and the notice
follows it at once. In a command, `--member`, repeated, replaces the default panel, and
`--synthesizer` the default synthesizer, each alone:

```bash
docker compose exec app book-rag ask "What is the harm principle?" --book book_001 --ensemble
docker compose exec app book-rag ask "What is the harm principle?" --ensemble --member gpt-oss:20b --member gpt-6.2-sol --synthesizer claude-opus-5-5
docker compose exec app book-rag summarize book_001 4 --ensemble --save
```

Any model offered takes either role, from any provider, the local one included. Trust a model in
either only once it has passed the integration tests (see Cloud models), which also run each
allowed model, and the local one, as the synthesizer, on answers and summaries written for the test.

**What goes where.** Before anything is sent, the notice names every model, and what each one gets.
The members get what a single model would: the question and the passages found, or the chapter's
text. The synthesizer gets the question, the same passages, and the members' answers under letters,
in an order drawn for each request, without their models' names; or the members' summaries, as
their models wrote them, and the chapter's text when it fits. A member's reasoning is never sent.
So one provider's output goes to another, and each provider's terms, linked above, govern its
outputs as well as what it is sent.

**The passages.** The search runs once, and its passages are fitted once, for every model of the
request, numbered the same way for all: `[3]` means one passage in every answer and in the
synthesis. The synthesizer's window has to hold them beside every member's answer at its token
limit. So the local model, with its 8K window, narrows every member's passages, in the panel or as
the synthesizer: the Research tab's count of passages in the context shows it.

**When a model fails.** A member that fails is said as it happens: in the Chat tab's status and in
its accordion, which loses the text it had written and says how long it was waited on, in the
Summarization tab's progress, and on the commands' standard error. The final answer is written from the other members'. When every member
fails, the local model answers alone, from the same search, unless it was a member, and the report
says so: then the request ends with an error listing every failure. When every member that answered found nothing in
the passages, the answer says so, in the language they were asked to answer in, and the
synthesizer isn't asked. When the synthesizer fails, or
the answers don't fit its window, which they are never cut to, the members' answers stand, without
a final one, and without letters when nothing was sent: `ask` prints them and exits with status 1, and no final answer or summary is saved or
offered for download, though each member's still is. A failed summary synthesis is reported with
the step it failed at, the tokens it had spent, which were billed, and whether the chapter's text
went with the summaries; a synthesis that didn't fit says that nothing was sent. A member or a
synthesizer whose reply came back without text, its whole limit spent on reasoning, was billed for
it too, and its failure gives the tokens that reply spent.

**What it shows.** The Chat tab streams each member into an accordion of its own, in the panel's
order, under the final answer. Each is titled with its model, such as
`claude-opus-5-5 · Anthropic: writing…`, then `answered in 23.4 s`, and is closed until you open it,
so that only the final answer, streamed into the main box, is open. Inside, the member's answer ends
with its sources, time and tokens: unscored. "Download the answer", under the final answer's
sources, saves it as a Markdown file, `answer_<the question's words>.md`: the question as its
title, the answer, its sources, any number it cites that no passage has, and a note naming the
synthesizer and the members it drew on. Each
member's "Download this answer" saves that member's the same way, its model's name ending the
file's. The final answer's download is offered whatever the model, and with the Obsidian vault set,
"Save to vault" takes its place; the members keep their downloads (see Obsidian vault). The
Summarization tab shows each member's summary, with its report line, in an
accordion of its own titled with its model, closed until you open it, and its "Download this
summary" saves it with the model's name ending the file's, even when the synthesizer failed. The
Research tab shows the synthesis
prompt, the members' prompt, one for all, even when every member failed, and a row per member; after
a single model's answer, it shows no members' prompt. `ask`
says each member's end on standard error, streams the final answer, then prints each member's
whole, under its letter; `summarize` prints each member's summary followed by its report line: its
steps, its time and, for a cloud model, its tokens. A
saved summary's JSON file holds an `ensemble` record naming the synthesizer, whether it read the
chapter, and each member with its letter, outcome and tokens; the members' summaries aren't saved.
`reindex-all --regenerate-summaries` keeps a synthesized summary as it is, whichever model the
synthesizer was, and writes again with the local model one that the local model wrote alone after
the panel failed. A downloaded summary's note names the synthesizer and the members.

**Costs and time.** An ensemble's answer bills every member and the synthesizer, and each one's
reply check where its profile asks for one: about three requests where a single model makes one,
the synthesizer's the longest, since it reads every answer. A summary reads the chapter once per
member, and again for the synthesis when it fits. The members are asked at the same time, so the
panel takes as long as its slowest member; the synthesis then adds its own time. With the owner's
panel, a question on one chapter took 38.8 s, its members 4.5 s and 8.8 s, and the synthesizer's
thinking the rest; a chapter's summary took 51.9 s. A request abandoned midway, its page closed,
never asks the synthesizer if it hadn't been asked yet, but the members already asked run to their
end, and are billed; an interrupted command stops at once. Anyone who can open the interface, or
call its API, can spend every key that a request uses (see Deployment notes).

**Not measured.** No benchmark measures an ensemble: benchmarks run local models only, and one
local LLM can't form a panel. So whether a cloud panel beats one cloud model alone is unknown.

## Obsidian vault

With `OBSIDIAN_VAULT` set in `.env` to a folder on this machine, the Chat and Summarization tabs
put "Save to vault" under the final answer or summary, in place of its download, and `ask --vault`
and `summarize --vault` save the same way from the commands. The folder is a vault for the free
Obsidian app: open it there as a vault, and the notes show with their properties and links, without
any community plugin.

```bash
docker compose exec app book-rag ask "What is the dual revolution?" --book book_001 --vault
docker compose exec app book-rag summarize book_001 2 --type brief --vault
docker compose exec app book-rag summarize book_001 2 --ensemble --save --vault
```

**Setting it up.** The folder must exist, and belong to the app's user, `APP_UID` (1000 unless
`.env` says otherwise). `make up` mounts it at `/app/vault` through `docker-compose.vault.yml`,
which it adds only when the setting holds a path. A path that doesn't exist stops `make up` with
Compose's `bind source path does not exist`, and a folder the app can't write to stops the app at
startup, naming its user: a setting is never ignored. Empty, nothing is mounted, and the tabs offer
their downloads. `TZ`, such as `America/Sao_Paulo`, sets the zone of the dates the notes carry;
empty is UTC, and logs and the catalog stay in UTC. Setting or changing either takes
`make up`, which recreates the app container and empties the library (see Running); the vault is
never emptied. `make doctor` has a `vault` row, saying where it is and its zone, or that it isn't
set.

**Syncing it.** The app doesn't sync the vault; Obsidian does. With an Obsidian Sync plan, open the
folder as a vault in the Obsidian desktop app on this machine and turn Sync on for it. Obsidian
syncs every file written into the folder, the app's notes included, so a note saved with "Save to
vault" syncs as if you had written it in Obsidian: right away while Obsidian is open, and otherwise
when it next starts. Without a plan, or once it expires, Sync stops and the notes stay in the folder. A save
never depends on Sync and never fails because of it. An edit that Sync brings from another device to
a questions file while an answer is being added to it counts as a change to that file: the save
tries again, and refuses if the file keeps changing. Don't also run Obsidian Headless (`ob sync`) on
this folder: Obsidian's help says not to use it and the desktop app's Sync on the same device.

**The layout.** Each book has a folder, named after its title, holding its card, its questions file
and its summaries, one per chapter. Questions about several books, or about the whole library
without a single book in their sources, go to a questions file at the vault's top:

```text
<vault>/
├── Questions and answers.md                        # questions about several books, or none
└── A era das revoluções/
    ├── A era das revoluções.md                     # the book's card
    ├── Questions and answers.md                    # every question saved about the book
    └── Summaries/
        ├── 01 Front matter.md
        └── 02 A revolução dupla.md                 # one summary per chapter
```

A book's first save makes its folder and its card, and nothing else: `Summaries` comes with its
first summary, its questions file with its first answer. No name carries a date. A name drops what a
file system or an Obsidian link refuses, `/ \ : * ? " < > | # ^ [ ] %`, and stops at 100 characters;
a summary's starts with the chapter's number, padded so that the notes sort in the book's order.

**The notes.** Each note the app writes has a `book-rag` property saying which kind it is: `book`,
`summary` or `questions`. A book's card holds its title, author, language and checksum, and a
heading. It lists no chapters, and the app never changes it, so it is the place for your own
writing about the book. A summary note holds exactly what "Download the summary" would have, under
properties linking its book's card, with the chapter's number and title, the summary's type, the
language asked for, the models that wrote it (an ensemble's members it drew on, and its
synthesizer), when it was saved, and how many statements were looked up and left uncited. A
questions file has a property linking its book's card, which the vault's lacks, opens with a line
saying whose questions it holds, and then holds one entry per saved answer, oldest first. Links are
paths from the vault's root, so two books' `Questions and answers` never mix.

**An entry.** Each saved answer is added at the end of its questions file: the question as a `##`
heading, so that Obsidian's outline lists every question; a line saying what it was asked of; the
answer as "Download the answer" holds it, its own headings moved two levels down; its sources; any
number it cites that no passage has; and, after a rule, the note naming the model, or the
ensemble's synthesizer and members, followed by the date and time it was saved:

```markdown
## What is the dual revolution?

Asked of [[A era das revoluções/Summaries/02 A revolução dupla|chapter 2, A revolução dupla]], in Portuguese.

A revolução dupla é … [1].

### Sources

- [1] A era das revoluções › 2. A revolução dupla › …

---

Written by `gpt-oss:20b`, a local model. Saved on 2026-12-11 at 22:01.
```

The `Asked of` line names a chapter, linked to its summary when the vault holds one, or several,
each so; `the whole book`; the books asked of, each linked to its card, after the chapters picked;
or `the whole library`. It ends with the language asked for, when one was. An entry's models,
language and abstention are in its text, not in properties.

**Filing an answer.** The first rule that applies decides which questions file takes it:

1. It was asked of one book, or of chapters of one book: that book's.
2. It was asked of two or more books: the vault's, even when the answer cites only one of them.
3. It was asked of the whole library, and every citation is in one book: that book's.
4. It was asked of the whole library, and cites several books or none, as an abstention does: the
   vault's.

The books and the chapter are those chosen when "Ask" was clicked, kept with the answer: changing
the dropdowns before saving changes nothing. A save makes the card of the book whose file takes the
answer, and of each book its entry links, where missing; a whole-library answer filed in the
vault's file makes none. The same question saved twice makes two entries.

**Adding an answer.** Everything a questions file held stays byte for byte, your own writing
included, wherever it is in the file. The app reads the file, writes it whole, with the entry at its
end, into a hidden temporary file, checks that the file hasn't changed meanwhile, and only then puts
the new one in its place; a file that keeps changing refuses the save. Obsidian saves an open note
about two seconds after you stop typing, and merges a change made on disk into the note you are
editing, not always well: don't type in a questions file while an answer is being saved to it.
Saves wait for each other, from the tabs and the commands alike, through a lock on the vault's
folder, which writes no file.

**Replacing a summary.** A chapter has one summary note. A newer summary of the chapter replaces it,
whatever its type, language or model, even after you renamed it or moved it elsewhere in the
book's folder: the app finds it by its `chapter` property. The replacement takes your edits to that
note with it, so write your own thoughts in the book's card, or in a note of your own, which the app
never changes. Every other note stays byte for byte as it was.

**Finding a book again.** A book's folder is found by the checksum in its card, wherever you moved
it in the vault and whatever you renamed it to. So a book removed and added again, or a library
emptied by `make up` and rebuilt from the same files, keeps its folder, its summaries and its
questions file. A note belongs to the nearest folder above it that holds a card: inside a book's
folder, a summary is found by its chapter's number, and the questions file by its `book-rag`
property, wherever you moved or renamed them. A questions file moved out of every book's folder is
the vault's, and one you deleted is started again at the next answer filed there. Folders whose name
starts with a dot, such as `.obsidian` and `.trash`, are skipped. Two books with the same title get
two folders, the second with ` (2)`.

**What it never does.** The app deletes nothing in the vault, and changes a file there in two ways
only: a summary note replaced by a newer summary of its chapter, and an entry added at the end of a
questions file. A note is written whole or not at all, through a hidden temporary file in its
folder, `.book-rag-….tmp`, renamed into place: a crash, a full disk or a refused permission leaves
the old note or the new one, never part of one, and a questions file with the new entry whole, or
without it. Nothing in the library reads the vault, and a save writes nothing into the library:
removing or replacing a book, `reindex-all`, `reset-index` and `reset-everything` leave the vault
as it is. No HTTP endpoint saves to it: a script saves through `--vault`, which says on standard
error where the summary or the entry went.

**Refusals.** A save writes nothing, and says why, when:

- its book is no longer in the library: removed, or added again under a new ID since the answer was
  made. Ask again once it's back.
- the vault holds two cards with the book's checksum, two summaries of the chapter in the book's
  folder, or two questions files where the answer goes: the message names both, so that you keep
  one.
- the questions file kept changing while the answer was added, as it does while you type in it in
  Obsidian: save again once Obsidian has saved it.
- no model wrote the answer or the summary: nothing was retrieved, every member of an ensemble found
  nothing, or its synthesizer failed. The tab's button stays disabled, and `--vault` ends with
  `Nothing was saved to the vault`, and status 1.
- the vault isn't set: `--vault` stops before any notice or model call.

In a tab, a refusal shows as an error that stays until dismissed, and the button stays enabled, to
save again once its cause is fixed.

## Benchmarks

Comparing configurations under controlled conditions is the point of this project, so the
benchmarks are a first-class part of it. The runner, the metrics and the report are in
`app/evaluation`. `benchmarks/` itself is ignored by git: the dataset's last version is in
`specs/005-markdown-only/benchmarks/`, with the experiment that feature added, `no_reranking` is
in `specs/007-retrieval-rows/benchmarks/`, `generation`, `summarization` and `performance` are in
`specs/014-one-local-llm/benchmarks/`, the other experiments' last versions are in commit
`c7bb785`, and `docs/benchmark-results.md` records what the runs found. The books are never in the
repository (see the dataset, below). Neither the image nor a mount brings `benchmarks/` into the
app container, so a run starts by copying it in, and ends by copying the results out before the
container goes:

```bash
git archive c7bb785 benchmarks/experiments | tar -x           # the experiments
rm benchmarks/experiments/extraction.yaml                     # a kind that no longer exists
rm benchmarks/experiments/default_llm_*.yaml                  # a comparison that no longer exists
cp -r specs/005-markdown-only/benchmarks/. benchmarks/        # the dataset, and markdown_books.yaml
cp -r specs/007-retrieval-rows/benchmarks/. benchmarks/       # no_reranking.yaml
cp -r specs/014-one-local-llm/benchmarks/. benchmarks/        # generation, summarization, performance
# the three Markdown books go into benchmarks/books (see the dataset, below)
docker compose cp -a benchmarks app:/app/                     # into the app container
docker compose exec app book-rag pull-models --all            # gpt-oss:20b and both embedding models, about 15 GB
docker compose exec app book-rag validate-benchmark           # the books' checksums, then every question

make benchmark EXPERIMENT=retrieval                         # the whole dataset
make benchmark EXPERIMENT=generation LIMIT=2                # a sample, per book and category

docker compose cp app:/app/benchmarks/results benchmarks/   # the results, out of the container
```

The container holds no `.git`, so a result records the code's commit only when it is passed with
`--commit`, which `make benchmark` doesn't do:

```bash
docker compose exec app book-rag benchmark benchmarks/experiments/retrieval.yaml --commit "$(git describe --always --dirty)"
```

The main experiments:

| Experiment      | Variants                                                               | Measures                                                                                  |
| --------------- | ---------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `retrieval`     | Embedding models, strategies, fusion, rerankers, chunk sizes           | Recall@5, Recall@10, MRR, nDCG@10, context precision and recall                           |
| `generation`    | `gpt-oss:20b`'s answers, on the contexts retrieval gives them          | Faithfulness, correctness, relevance, citation accuracy, language, abstention             |
| `summarization` | `gpt-oss:20b`'s summaries, of chapters with known key points           | Argument coverage, concepts, consistency, coherence, completeness, citation traceability  |
| `performance`   | `gpt-oss:20b`, at 8K and 16K of context                                | Load time, time to first token, speeds, peak memory: the median of 3 runs after a warm-up |

`markdown_books`, in `specs/005-markdown-only/benchmarks/experiments/`, is a `retrieval`
experiment with one variant, the default configuration. It ran on two versions of the code and of
the books, and `devtools/compare_runs.py` pairs two such runs question by question, which
`benchmark-report --baseline` can't do across runs. For each question whose Recall@5, MRR or
nDCG@10 moved, it shows what each run retrieved: the ranks its evidence took, and the chunks that
ranked above it, down to the lowest-ranked evidence among the first ten. A run written before the
rows recorded their rankings says that it didn't record one. `no_reranking`, in
`specs/007-retrieval-rows/benchmarks/experiments/`, is the default configuration with reranking
off, the second run that checked this comparison.

Results go to `benchmarks/results/<experiment>_<time>/`: `summary.csv`, `rows.csv` with every
question, answer and summary, and `results.json`, which also records what a result means nothing
without: the digest and quantization of each model, the Ollama version, the hardware, the full
configuration and the checksum of the dataset. Its `packages` are the versions of the packages its
numbers pass through, the judge's `instructor` and `openai` among them, and `installed` lists every
installed package, so that two runs can be compared down to their last dependency. A sampled run
says so in `complete: false`.
`rows.jsonl` grows as rows complete, so a run that dies after hours keeps what it did. A generation
or summarization row records the tokens its model read and wrote, a failed one's too: what a reply
that came back without text, or a summary's finished steps, spent before the failure counts.

```bash
docker compose exec app book-rag benchmark-report benchmarks/results/<run> --baseline <variant>
```

shows a run as Markdown tables, with each variant compared to the baseline, question by question
or chapter by chapter. The dataset is small, and this paired bootstrap tells which differences are
more than noise. A result of a kind the benchmark doesn't run, such as an old `extraction` run, is
refused rather than rendered in part. The full runs, and what they suggest, are in
`docs/benchmark-results.md`.

An experiment is a YAML file: variants that are the normal configuration plus overrides, checked
by the same validation as `config/`. It runs in `benchmarks/workspace`, on separate files and
`bench_*` collections, so it can't touch the real library. Variants that index the same way
share a workspace. A workspace whose index no longer matches the configuration is rebuilt, but a
change to the ingestion code can't be seen: delete `benchmarks/workspace` after one.

Its dataset is three books: *Quincas Borba* in Portuguese, *Think Python* in English, and *On
Liberty* for its complex arguments. Each has 30 questions: 10 factual, 5 conceptual, 5 across
sections, 5 about one chapter, and 5 that the book can't answer, some of them traps that name a
detail the text leaves out.

The books are Markdown files, converted the way the owner converts their own books. For each,
`books.yaml` records the Markdown file's name and sha256, the original it came from (*Think
Python*'s PDF, and the two EPUBs from Project Gutenberg, with their URLs and checksums), and the
conversion: MarkItDown's version and commit, each plugin's version and commit, Python's version,
and the command. A run and `validate-benchmark` check each file's sha256 first, and stop on a
missing or different file. All three books can be redistributed, so anyone can rebuild them: the
same conversion of the same originals gives the same files.

A newer MarkItDown, or another plugin, gives other files, and makes a new version of the dataset:
convert the three books again, record their new checksums and the conversion in `books.yaml`, run
`validate-benchmark`, and correct each quote it lists to the new text, holding the same evidence,
without dropping a question. A result records the dataset's checksum, so results on two versions
are never mixed up. Compare them as two runs, with `devtools/compare_runs.py`.

Relevance is stored as verbatim evidence quotes, not chunk IDs. IDs change with every chunk size,
and comparing chunk sizes is one of the experiments, while a quote finds its chunks under any
configuration. Each result row lists the chapters and chunks the evidence resolved to. A retrieval
row also lists, by chunk ID, its ranking, every passage the search considered in the order that
its scores read, and its context, the passages kept after reranking. So what ranked above the
evidence can be read from the results. An ID holds within its run only: another chunk size, or
another ingestion, numbers the chunks differently.

Automated scores are a first signal, not a verdict. RAGAS and the summary rubric rely on a model
as judge, the same one for every candidate, so they compare candidates with each other rather
than measure anything absolute. Read the answers in `rows.csv` before concluding anything: in one
reviewed chapter the rubric gave full marks to a summary that misattributed who said what, and
that only coverage and a human reader caught.

The judge runs at the widest context window (`generation.context.max_size`), with each experiment
setting its reasoning. A metric the judge can't produce is left out and counted, in the
`<metric>_samples` columns, instead of being scored as zero. A generation run builds its RAGAS
judge before any model answers, and one that can't be built, say because ragas can't be imported,
stops the command with an error before anything is generated. If you change a judge, its prompts or
its reasoning, check first that it can still separate cases whose answer is known: see "A judge has
to prove itself" in `docs/decisions.md`.

Scoring is slow: about 35 s per answer for the three RAGAS metrics, and about a minute per
chapter for the rubric and key points. A full `generation` run takes hours, so `LIMIT` exists for a
first look.

## Deployment notes

- Ollama and ChromaDB are published on `127.0.0.1` only: neither has authentication, and
  Docker's published ports bypass host firewalls. The app reaches them over the internal
  network. Gradio is on loopback too, unless `GRADIO_BIND_ADDRESS` in `.env` says otherwise.
- The images are pinned by digest. `ollama/ollama:latest` would make benchmark results
  depend on the day the image was pulled.
- The `chromadb/chroma` image runs the Rust server, which has no Python and ignores the
  `IS_PERSISTENT` family of settings. Its `/config.yaml` already persists to `/data`, and
  the healthcheck talks to the heartbeat endpoint through bash.
- The app container gets the GPU too, for the reranker when it is configured
  to use it. torch comes from the CUDA 13.4 index: the RTX 5060 Ti is a Blackwell GPU, which
  builds for older CUDA versions cannot drive.
- `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `GEMINI_API_KEY`, when set, are in the app container's
  environment: `docker inspect` and `docker compose config` show them to anyone who can run
  Docker, and anyone who can open the interface, or call its API, can spend them. Keep
  `GRADIO_BIND_ADDRESS` on loopback unless everyone who can reach it may. The app writes the keys
  nowhere: not in a log, a saved summary or a result, and no message shows any part of one. Only
  OpenAI's provider uses `OPENAI_API_KEY`: every client of OpenAI's library in the app is given its
  key and its address, so the benchmarks' judges, which reach Ollama through one, never read it.
  Only Google's provider uses `GEMINI_API_KEY`: its client is given the key, the Gemini API (never
  Vertex AI), Google's address and API version, one attempt and no record mode, so none of the
  variables Google's library reads on its own, such as `GOOGLE_API_KEY`, can change it, and no
  other Google variable is passed to the container. ChromaDB's collections never take an embedding
  function, so its Google one, which reads `GEMINI_API_KEY`, never runs.
- With the ensemble on, one request spends the keys of every provider in its panel and of its
  synthesizer's: a page left open to others lets them spend all of them (see Ensembles).
- The Obsidian vault is the one host folder the stack mounts, and only when `OBSIDIAN_VAULT` is set,
  through `docker-compose.vault.yml`, which `make up` adds. The app writes into it only when you
  save, as `APP_UID`, and deletes nothing there. `make up` and `make down` leave it as it is. A
  plain `docker compose up`, without the second file, starts the app without the vault.
- `config/` is copied into the image, and nothing mounts it. `make up` applies a change by
  rebuilding, which empties the library (see Running). To keep the library, copy the change in
  and restart: `docker compose cp config/. app:/app/config`, then `docker compose restart app`.
  The app validates all of it at startup.

## Configuration

| File                      | Holds                                                   |
| ------------------------- | ------------------------------------------------------- |
| `config/application.yaml` | Server, upload limits, timeouts and logging             |
| `config/models.yaml`      | The LLM, embedding model and reranker, and each cloud provider's profile |
| `config/ingestion.yaml`   | Languages and chunking                                  |
| `config/retrieval.yaml`   | Retrieval strategy and its parameters                   |
| `config/generation.yaml`  | Temperature and token limits per task                   |

Unknown keys are errors, so a typo stops the app at startup instead of being ignored.
Addresses and directories come from the environment; their defaults are the Compose
service names. So do a cloud provider's key and allowed models, `ANTHROPIC_API_KEY` and
`ANTHROPIC_MODELS` for Claude, `OPENAI_API_KEY` and `OPENAI_MODELS` for OpenAI, `GEMINI_API_KEY`
and `GEMINI_MODELS` for Google, read apart from the rest, so that nothing that records the
configuration, such as a benchmark's result, holds a key. A cloud model takes `config/generation.yaml`'s token limits but not its temperature; the rest
of its settings are its provider's profile. The ensemble's four settings, `ENSEMBLE_ENABLED`,
`ENSEMBLE_MEMBERS`, `ENSEMBLE_SYNTHESIZER` and `ENSEMBLE_DEFAULT`, are read apart from the rest too,
and checked at startup, the panel against the models offered (see Ensembles). So are the vault's,
`OBSIDIAN_VAULT`, which Compose mounts as `VAULT_DIR`, and `TZ`: a vault the app can't write to, or
a zone that doesn't exist, stops it at startup (see Obsidian vault).

## Layout

```
app/
  main.py          # the commands, and the entry point
  container.py     # builds the object graph: the only place that knows what is concrete
  config/          # typed settings, validated at startup
  ingestion/       # from a file to chunks: loaders, normalization, structure, chunking
  embeddings/      # the embedding provider interface and Ollama behind it
  retrieval/       # dense, BM25, fusion, reranking and the pipeline around them
  generation/      # the LLM providers, local and cloud, the model choices, questions, summaries, prompts and citations,
                   # and the ensemble: its panels, its answers and its summaries
  storage/         # the catalog in SQLite, ChromaDB, the library's files, and the Obsidian vault's folder
  services/        # the operations: what both Gradio and the commands call
  interface/       # the Gradio tabs, as thin as they can be
  evaluation/      # the dataset, the metrics and the experiment runner
config/            # everything that can change without touching code
scripts/           # the app's commands, run from the host: pull the models, reindex or reset the library
docs/              # what was decided and why, and what the benchmarks found
tests/unit/        # no services needed: real files, real SQLite, embedded ChromaDB, fake models
tests/integration/ # against the running stack and the real models
specs/             # one directory per feature since v0.1.0: its spec, plan and tasks
.specify/          # Spec Kit: the constitution, templates and scripts, and the bug and idea records
.claude/skills/    # Spec Kit's skills for Claude Code, generated
.agents/skills/    # the same skills for the agents that read .agents/skills, generated
.claude/settings.json, .codex/  # the agents' session hook, which gives them beads' commands
.beads/PRIME.md    # those commands; the rest of .beads/ (the redirect to the tracker) stays local
devtools/          # development scripts, the hook's beads-hook.sh among them
```

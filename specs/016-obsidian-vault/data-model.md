# Data Model: Save answers and summaries to an Obsidian vault

Nothing in the library changes: no table, column or file of the catalog, the index or
`data/`. What follows is the vault's content, which the app writes and reads, and the few types in
code that carry it.

## The settings

**`VaultSettings`** (`app/config/settings.py`), read by `read_vault_settings(environ)`:

| Field | From | Meaning |
| --- | --- | --- |
| `directory: Path \| None` | `VAULT_DIR` | The vault inside the container, `/app/vault` when Compose mounts it. None when unset, empty or blank. |
| `timezone: str \| None` | `TZ` | The zone for names and `saved`; None (UTC) when unset or empty. Refused when it names no zone. |

On the host, `OBSIDIAN_VAULT` in `.env` names the folder. Only Compose reads it (R1).

## The notes

Every note the app writes has a `book-rag` property saying which kind it is. Links are path links
from the vault's root, quoted in properties (R5). The names are built as R7 says.

### Book note

`<book folder>/<book folder name>.md`, where the book's folder is at the vault's top when the app
makes it.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `book` |
| `title` | text | the book's title, from the catalog |
| `author` | text | the author; left out when unknown |
| `language` | text | the book's language; left out when unknown |
| `checksum` | text | the book's checksum, as the catalog keeps it: the key it's found by |

Body: `# <title>`, a line `By <author>.` when the author is known, then `## Chapters`, one link
per chapter to its chapter note, labeled `<number>. <title>`.

Created once (`create()`), never changed. Found by `checksum`.

### Chapter note

`<book folder>/<chapter folder>/<chapter folder name>.md`.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `chapter` |
| `book` | link | to the book note, labeled with the title |
| `number` | number | the chapter's number, its position in the book |
| `title` | text | the chapter's title; left out when it has none |

Body: `# <number>. <title>` and a line linking the book note.

Created once, never changed. Found inside its book's folder by `number`.

### Summary note

`<chapter folder>/<chapter folder name> - <type> summary.md`.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `summary` |
| `book` | link | the book note |
| `chapter` | link | the chapter note |
| `summary-type` | text | `brief`, `standard`, or any type in the configuration |
| `language` | text | the language asked for; left out when none was |
| `models` | list | the model that wrote it; for an ensemble, the members whose summaries it drew on |
| `synthesizer` | text | an ensemble's synthesizer, or its local model when every member failed; left out otherwise |
| `saved` | date & time | `YYYY-MM-DDTHH:MM:SS`, local time (R6) |
| `statements` | number | statements looked up |
| `uncited` | number | statements close to no passage (`statements_without_source`) |

Body: exactly the downloaded file's text, from `ChapterSummarizer.summary_file()` or
`EnsembleSummarizer.summary_file()`.

Found inside its chapter's folder by `summary-type`, and replaced (`replace()`) by the next summary
of that type.

### Answer note

In the folder `filing` gives (below), named `YYYY-MM-DD HHMM <question's first words>.md`.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `answer` |
| `question` | text | the question, its whitespace collapsed |
| `books` | list | links to the book note of each book cited, or of the one book asked when it cites none |
| `chapters` | list | links to the chapter note of each chapter cited, in citation order; empty when none |
| `models` | list | the model that wrote it; for an ensemble, the members whose answers it drew on |
| `synthesizer` | text | an ensemble's synthesizer; left out otherwise |
| `language` | text | the language asked for; left out when none was |
| `saved` | date & time | as for a summary |
| `abstained` | checkbox | whether the answer says the books don't hold it |

Body: exactly the downloaded file's text, from `QuestionAnsweringService.answer_file()` or
`EnsembleAnswering.answer_file()`.

Created (`create()`) under a free name, never replaced, never looked up again.

### Questions folders

`Questions/` at the vault's top, and `Questions/` in each book's folder. They are plain folders,
made when an answer is first filed there, and hold no note of their own.

## Filing an answer

`file_answer(filters, citations) -> Place`: the first rule that applies decides (FR-014).

| # | When | Place |
| --- | --- | --- |
| 1 | `filters.book_ids` has one book and `filters.chapter_numbers` one chapter | that chapter's folder |
| 2 | the citations all point to one chapter of one book | that chapter's folder |
| 3 | the citations all point to one book | that book's `Questions/` |
| 4 | the citations point to several books | the vault's `Questions/` |
| 5 | no citation, and `filters.book_ids` has one book | that book's `Questions/` |
| 5 | no citation, otherwise | the vault's `Questions/` |

Only resolved citations count. An ensemble's answer counts its final answer's.

## Types in code

- **`VaultService`** (`app/services/vault_service.py`):
  - `enabled: bool`;
  - `require()`, which raises `VaultError` when the vault isn't set;
  - `save_summary(summary: ChapterSummary | EnsembleSummary) -> SavedNote`;
  - `save_answer(answer: Answer | EnsembleAnswer, filters: RetrievalFilters) -> SavedNote`.

  `VaultService.off()` is the disabled one, the default of a container built by hand.
- **`SavedNote`**:
  - `path`: the note's path in the vault, with `/` separators;
  - `replaced: bool`: whether it took an earlier summary's place;
  - `message: str`: what the tab and the command show (contracts/interface.md).
- **`VaultFolder`** (`app/storage/vault.py`):
  - `root`;
  - `scan()`, which returns `VaultNote(path, properties)` for every note with a `book-rag`
    property;
  - `create(path, text)`, which raises `FileExistsError` when the name is taken;
  - `replace(path, text)`;
  - `folder(path)`, which makes a folder and its parents if missing;
  - `inside(path)`, which refuses a path that resolves outside the root.
- **`VaultError(BookRagError)`** (`app/errors.py`): a refused save, or a vault that isn't set. Its
  message is the owner's.

## What can't happen

- A note is deleted: no method of `VaultFolder` deletes a note.
- An answer note, book note or chapter note is overwritten: they are written only by `create()`.
- A summary note of one type replaces another type's: `replace()` targets only the note found by
  `summary-type` in the chapter's folder.
- A note is written outside the vault: every path passes `inside()` before it's used.

# Data Model: Save answers and summaries to an Obsidian vault

Nothing in the library changes: no table, column or file of the catalog, the index or
`data/`. What follows is the vault's content, which the app writes and reads, and the few types in
code that carry it.

## The settings

**`VaultSettings`** (`app/config/settings.py`), read by `read_vault_settings(environ)`:

| Field | From | Meaning |
| --- | --- | --- |
| `directory: Path \| None` | `VAULT_DIR` | The vault inside the container, `/app/vault` when Compose mounts it. None when unset, empty or blank. |
| `timezone: str \| None` | `TZ` | The zone of `saved` and of an entry's date; None (UTC) when unset or empty. Refused when it names no zone. |

On the host, `OBSIDIAN_VAULT` in `.env` names the folder. Only Compose reads it (R1).

## The notes

Every note the app writes has a `book-rag` property saying which kind it is: `book`, `summary` or
`questions`. Links are path links from the vault's root, quoted in properties (R5). The names are
built as R7 says. A note belongs to the book whose card is in the nearest folder above it (R4).

### Book card

`<book folder>/<book folder name>.md`, where the book's folder is at the vault's top when the app
makes it.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `book` |
| `title` | text | the book's title, from the catalog |
| `author` | text | the author; left out when unknown |
| `language` | text | the book's language; left out when unknown |
| `checksum` | text | the book's checksum, as the catalog keeps it: the key it's found by |

Body: `# <title>`, and a line `By <author>.` when the author is known. No chapter list.

Created once (`create()`), at the book's first save, never changed. Found by `checksum`, anywhere
in the vault.

### Summary note

`<book folder>/Summaries/<NN> <chapter title>.md` when the app creates it.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `summary` |
| `book` | link | the book card, labeled with the title |
| `chapter` | number | the chapter's number, its position in the book: the key it's found by |
| `chapter-title` | text | the chapter's title; left out when it has none |
| `summary-type` | text | `brief`, `standard`, or any type in the configuration |
| `language` | text | the language asked for; left out when none was |
| `models` | list | the model that wrote it; for an ensemble, the members whose summaries it drew on |
| `synthesizer` | text | an ensemble's synthesizer; left out otherwise |
| `saved` | date & time | `YYYY-MM-DDTHH:MM:SS`, local time (R6) |
| `statements` | number | statements looked up |
| `uncited` | number | statements close to no passage (`statements_without_source`) |

Body: exactly the downloaded file's text, from `ChapterSummarizer.summary_file()` or
`EnsembleSummarizer.summary_file()`.

At most one per chapter. Found among its book's notes by `chapter`, wherever the owner moved or
renamed it inside the book's folder, and replaced (`replace()`) by the next summary of that
chapter, whatever its type.

### Questions file

`<book folder>/Questions and answers.md` for a book, `<vault>/Questions and answers.md` for the
vault, when the app creates it.

| Property | Type | Value |
| --- | --- | --- |
| `book-rag` | text | `questions` |
| `book` | link | the book card, labeled with the title; left out of the vault's |

Body, when it's created:
- a book's: `The questions saved about [[<card>|<title>]], oldest first.`
- the vault's: `The questions saved about several books, or about the whole library without a
  single book in their sources, oldest first.`

Then its entries, each added at the end (`append()`), never changed afterwards. The properties and
the opening line are written once, with the file.

At most one per book, and one for the vault. A book's is found among its book's notes, the vault's
among the notes that belong to no book (R4). A missing one is created again at the next answer
filed there.

### Entry

One saved answer, at the end of a questions file (research.md R13):

| Part | Value |
| --- | --- |
| heading | `## <question>`, its whitespace collapsed |
| asked of | `Asked of <what>[, in <language>].`: a chapter, linked to its summary when the vault holds one; the whole book; each book's card; or the whole library |
| answer | the answer's text, its headings moved two levels down |
| sources | `### Sources` and a line per citation, `- [<n>] <reference>`, when it cites any |
| invented | the warning naming the numbers that match no passage, when there are any |
| closing | `---`, then the download's closing note, followed by `Saved on <YYYY-MM-DD> at <HH:MM>.` |

## Filing an answer

`file_answer(filters, citations) -> str | None`: the book whose questions file takes the answer, or
None for the vault's. The first rule that applies decides (FR-014).

| # | When | Questions file |
| --- | --- | --- |
| 1 | `filters.book_ids` has one book, whatever its chapters | that book's |
| 2 | `filters.book_ids` has several books | the vault's, whatever the answer cites |
| 3 | no book in the filters, and the citations all point to one book | that book's |
| 4 | no book in the filters, and the citations point to several books or none | the vault's |

Only resolved citations count. An ensemble's answer counts its final answer's.

## Types in code

- **`VaultService`** (`app/services/vault_service.py`):
  - `enabled: bool`;
  - `require()`, which raises `VaultError` when the vault isn't set;
  - `save_summary(summary: ChapterSummary | EnsembleSummary) -> SavedNote`;
  - `save_answer(answer: Answer | EnsembleAnswer, filters: RetrievalFilters, language: str | None)
    -> SavedNote`.

  `VaultService.off()` is the disabled one, the default of a container built by hand.
- **`SavedNote`**:
  - `path`: the note's path in the vault, with `/` separators: the summary note, or the questions
    file the answer was added to;
  - `replaced: bool`: whether a summary took an earlier summary's place;
  - `message: str`: what the tab and the command show (contracts/interface.md).
- **`VaultFolder`** (`app/storage/vault.py`):
  - `root`;
  - `scan()`, which returns `VaultNote(path, properties)` for every note with a `book-rag`
    property;
  - `create(path, text)`, which raises `FileExistsError` when the name is taken;
  - `replace(path, text)`;
  - `append(path, text)`, which raises `FileNotFoundError` when the file is gone, and `VaultError`
    when it kept changing (R12);
  - `lock()`, a context manager holding the vault's lock across threads and processes (R12);
  - `folder(path)`, `new_folder(path)`, `exists(path)`;
  - `inside(path)`, which refuses a path that resolves outside the root.
- **`AnswerParts`** (`app/generation/question_answering.py`): `question`, `text`, `sources` (the
  lines `[n] reference`), `invented` (the warning, or None) and `note`, the closing note. From
  `QuestionAnsweringService.answer_parts()` and `EnsembleAnswering.answer_parts()`, which the
  downloads join and the vault's entries are written from.
- **`VaultError(BookRagError)`** (`app/errors.py`): a refused save, or a vault that isn't set. Its
  message is the owner's.

## What can't happen

- A note is deleted: no method of `VaultFolder` deletes a note.
- A card is overwritten: cards are written only by `create()`.
- Text before an entry changes: `append()` writes the bytes it read, unchanged, before the entry,
  and renames only if the file is as it read it.
- A summary of one chapter replaces another chapter's: `replace()` targets only the note found by
  `chapter` among the book's notes.
- A note is written outside the vault: every path passes `inside()` before it's used.

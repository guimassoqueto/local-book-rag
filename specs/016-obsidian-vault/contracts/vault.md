# Contract: the vault's content

How the app lays out, names, writes and finds its notes. The properties of each kind of note are in
data-model.md.

## Layout

```text
<vault>/
├── Questions and answers.md                  # questions asked of several books, or of the whole
│                                             #   library without a single book in their sources
├── A era das revoluções/                      # found by its card's checksum
│   ├── A era das revoluções.md               # the book card
│   ├── Questions and answers.md              # every question about the book, oldest first
│   └── Summaries/
│       ├── 02 A revolução dupla.md           # one summary per chapter, whatever its type
│       └── 13 Capítulo 6 As revoluções.md
└── <the owner's own notes and folders, which the app ignores>
```

Nothing exists for a chapter until its summary is saved. No name holds a date.

## Names (research.md R7)

`note_name(text, fallback)`:
1. Normalize to NFC.
2. Replace each of `/ \ : * ? " < > | # ^ [ ] %`, and each control character, with a space.
3. Collapse spaces, then strip spaces and dots from both ends.
4. Use `fallback` if nothing is left. Append ` _` to a Windows device name (`CON`, `PRN`, `AUX`,
   `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
5. Cut to `FILE_NAME_LIMIT` (100) characters and 240 bytes, less the room a suffix needs, at the
   last space within the final 20 characters when there is one.

| Name | Built from | Fallback | On a collision |
| --- | --- | --- | --- |
| Book folder, book card | title | `Untitled` | ` (2)`, ` (3)`, … at the vault's top |
| Summaries folder | — | — | none: made when missing, kept when there |
| Summary note | `NN` + ` ` + chapter title, with `NN` zero-padded to the digits of the chapter count, at least 2 | `NN` alone | ` (2)`, … when a note of the owner's has the name |
| Questions file | `Questions and answers` | — | ` (2)`, … when a note of the owner's has the name |

## Writing (research.md R3, R12)

- `create(path, text)`: a temporary `.book-rag-<random>.tmp` in the same folder, `fsync`, then
  `os.link` to `path`, which raises `FileExistsError` if `path` exists, then removal of the
  temporary file. If hard links are refused (`EPERM`, `ENOTSUP`, `EXDEV`): a check that `path`
  doesn't exist, then `os.replace`.
- `replace(path, text)`: a temporary file, `fsync`, `os.replace` onto `path`, then `fsync` of the
  folder.
- `append(path, text)`: the file's bytes and identity (inode, size, modification time) read; a
  temporary file holding those bytes, a separator and the text, with the file's mode, `fsync`ed;
  the identity read again, and the whole started over, up to three times, if it changed; then
  `os.replace` onto `path` and `fsync` of the folder. The separator is `\n` after a file ending in
  a line break, `\n\n` otherwise. The bytes are never decoded.
- `lock()`: `fcntl.flock(LOCK_EX)` on a descriptor of the vault's folder, held for a whole save,
  and released when the save ends, refused or not. It writes nothing.
- A failure removes the temporary file and raises. Nothing else is removed.
- Folders are made with `mkdir(parents=True, exist_ok=True)`, and never removed.
- Text the app writes is UTF-8, with `\n` line ends, and ends with a newline.

## The text of a questions file

When created:

```markdown
---
book-rag: "questions"
book: "[[A era das revoluções/A era das revoluções|A era das revoluções]]"
---
The questions saved about [[A era das revoluções/A era das revoluções|A era das revoluções]],
oldest first.
```

(One line in the file; wrapped here.) The vault's has no `book` property, and opens with `The
questions saved about several books, or about the whole library without a single book in their
sources, oldest first.`

Each entry, added at the end (research.md R13):

```markdown
## What is the dual revolution?

Asked of [[A era das revoluções/Summaries/02 A revolução dupla|chapter 2, A revolução dupla]], in Portuguese.

A revolução dupla é … [1] … [2].

### Sources

- [1] A era das revoluções › 2. A revolução dupla › …
- [2] A era das revoluções › 2. A revolução dupla › …

---

Written by `gpt-oss:20b`, a local model. Saved on 2026-12-11 at 22:01.
```

| Asked of | The line |
| --- | --- |
| one book, one chapter, its summary in the vault | `Asked of [[<summary path>\|chapter 2, <title>]].` |
| one book, one chapter, no summary | `Asked of chapter 2, <title>.` |
| one book, several chapters | each as above, joined by `and`: `Asked of [[<summary path>\|chapter 2, <title>]] and chapter 5, <title>.` |
| one book, no chapter | `Asked of the whole book.` |
| several books | `Asked of [[<card>\|<title>]] and [[<card>\|<title>]].`, after `chapter 2 of ` when one was picked |
| no book | `Asked of the whole library.` |
| no book, chapters picked (the commands' `--chapter`) | `Asked of chapter 2 of the whole library.` |

`, in <language>` comes before the period when a language was asked for. A chapter without a title
is `chapter 2` alone. The answer's own headings move two levels down, to at most `######`, outside
fenced code blocks; nothing else of its text changes.

## A save, step by step

All of it under `lock()`.

`save_summary(summary)`:
1. Refuse a summary no model wrote. Read the book from the catalog by `summary.book_id`. If it's
   gone: `VaultError`.
2. Scan the vault (R4).
3. Find the book's card by its checksum. Without one, make the book's folder at the vault's top and
   create its card.
4. Among the book's notes, find the summary with this `chapter`. Replace it if there is one;
   otherwise create it in `Summaries`, made if missing.

`save_answer(answer, filters, language)`:
1. Refuse an answer no model wrote: `answer.generation is None`, or, for an ensemble, a missing
   final answer.
2. File it (data-model.md, Filing): the book whose questions file takes it, or the vault's.
3. Read from the catalog that book, and each book the entry links. If one is gone: `VaultError`.
4. Scan the vault, then find or create each of those books' cards.
5. Write the entry, linking the summaries the scan found for the chapters asked of.
6. Find the questions file. Append the entry to it if there is one; otherwise create it with its
   properties, its opening line and the entry.

## Refusals (`VaultError`, nothing written by the step that refuses)

| Case | Message |
| --- | --- |
| vault not set (commands) | `The vault isn't set: set OBSIDIAN_VAULT in .env and run make up.` |
| no model wrote the answer | `There is no answer to save: no model wrote one.` |
| no model wrote the summary | `There is no summary to save: no model wrote one.` |
| book no longer in the library | `<title> is no longer in the library, so its notes can't be filed. Ask again once it's added back.` |
| two book cards with one checksum | `Two book cards in the vault are the same book: <path> and <path>. Keep one, and save again.` |
| two summaries of one chapter | `Two summaries of chapter <n> of <title> are in the vault: <path> and <path>. Keep one, and save again.` |
| two questions files of one book, or of the vault | `Two questions files of <title, or the vault> are in the vault: <path> and <path>. Keep one, and save again.` |
| a questions file that kept changing | `<path> kept changing while the answer was added: save again once it's saved in Obsidian.` |
| a path resolving outside the vault | `<path> leads outside the vault: the note wasn't saved.` |
| a write failing (`OSError`) | `The note couldn't be written to the vault: <the system's reason>.` |

A card that the same save had already created whole stays (FR-026).

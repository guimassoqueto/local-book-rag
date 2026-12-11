# Contract: the vault's content

How the app lays out, names, writes and finds its notes. The properties of each kind of note are in
data-model.md.

## Layout

```text
<vault>/
├── Questions/                                        # answers citing several books
│   └── 2026-12-11 2214 Compare the two authors.md
├── A era das revoluções/                              # found by its book note's checksum
│   ├── A era das revoluções.md                       # book note
│   ├── Questions/                                    # answers citing several of its chapters
│   │   └── 2026-12-11 2230 How do chapters 2 and 7 differ.md
│   ├── 01 Front matter/
│   │   └── 01 Front matter.md                        # chapter note
│   ├── 02 A revolução dupla/
│   │   ├── 02 A revolução dupla.md                   # chapter note
│   │   ├── 02 A revolução dupla - standard summary.md
│   │   ├── 02 A revolução dupla - brief summary.md
│   │   └── 2026-12-11 2201 What is the dual revolution.md
│   └── …                                             # every chapter, from the book's first save
└── <the owner's own notes and folders, which the app ignores>
```

## Names (research.md R7)

`note_name(text, fallback)`:
1. Normalize to NFC.
2. Replace each of `/ \ : * ? " < > | # ^ [ ] %`, and each control character, with a space.
3. Collapse spaces, then strip spaces and dots from both ends.
4. Use `fallback` if nothing is left. Append ` _` to a Windows device name (`CON`, `PRN`, `AUX`,
   `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
5. Cut to `FILE_NAME_LIMIT` (100), less the room a suffix needs, at the last space within the final
   20 characters when there is one.

| Name | Built from | Fallback | On a collision |
| --- | --- | --- | --- |
| Book folder, book note | title | `Untitled` | ` (2)`, ` (3)`, … also when the name is `Questions` at the top |
| Chapter folder, chapter note | `NN` + ` ` + title, with `NN` zero-padded to the digits of the chapter count, at least 2 | `NN` alone | none: chapters are unique by number |
| Summary note | chapter folder name + ` - ` + type + ` summary` | — | none: replaced |
| Answer note | `YYYY-MM-DD HHMM` + ` ` + the question's first 8 words | `Question` | ` (2)`, ` (3)`, … |

## Writing (research.md R3)

- `create(path, text)`: a temporary `.book-rag-<random>.tmp` in the same folder, `fsync`, then
  `os.link` to `path`, which raises `FileExistsError` if `path` exists, then removal of the
  temporary file. If hard links are refused (`EPERM`, `ENOTSUP`, `EXDEV`): a check that `path`
  doesn't exist, then `os.replace`, under the process lock.
- `replace(path, text)`: a temporary file, `fsync`, `os.replace` onto `path`, then `fsync` of the
  folder.
- A failure removes the temporary file and raises. Nothing else is removed.
- Folders are made with `mkdir(parents=True, exist_ok=True)`, and never removed.
- Text is UTF-8, with `\n` line ends, and ends with a newline.

## A save, step by step

`save_summary(summary)`:
1. Read the book from the catalog by `summary.book_id`. If it's gone: `VaultError`.
2. Scan the vault (R4).
3. Find or make the book's folder, and create whatever is missing of the skeleton: the book note,
   and each chapter's folder and note.
4. In the chapter's folder, find the summary note with this `summary-type`. Replace it if there is
   one; otherwise create it under its name.

`save_answer(answer, filters)`:
1. Refuse an answer no model wrote: `answer.generation is None`, or, for an ensemble, a missing
   final answer.
2. Read from the catalog each book that the citations, or the filters, name. If one is gone:
   `VaultError`.
3. Scan the vault, then, for each book involved, find or make its folder and its skeleton.
4. File the answer (data-model.md, Filing), and create its note under a free name.

## Refusals (`VaultError`, nothing written by the step that refuses)

| Case | Message |
| --- | --- |
| vault not set (commands) | `The vault isn't set: set OBSIDIAN_VAULT in .env and run make up.` |
| no model wrote the answer | `There is no answer to save: no model wrote one.` |
| book no longer in the library | `<title> is no longer in the library, so its notes can't be filed. Ask again once it's added back.` |
| two book notes with one checksum | `Two book notes in the vault are the same book: <path> and <path>. Keep one, and save again.` |
| two summary notes of one type in a chapter | `Two <type> summaries of chapter <n> are in the vault: <path> and <path>. Keep one, and save again.` |
| a path resolving outside the vault | `<path> leads outside the vault: the note wasn't saved.` |
| a write failing (`OSError`) | `The note couldn't be written to the vault: <the system's reason>.` |

Notes that the same save had already created whole, such as chapter notes, stay (FR-026).

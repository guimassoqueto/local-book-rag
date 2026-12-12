# Implementation Plan: Save answers and summaries to an Obsidian vault

**Branch**: `feat/obsidian-vault` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/016-obsidian-vault/spec.md`, as revised by its
clarifications of 2026-12-11.

## Summary

With `OBSIDIAN_VAULT` set in `.env`, the Chat and Summarization tabs save the final answer or
summary into an Obsidian vault on the owner's machine, and `ask --vault` and `summarize --vault` do
the same from the command line. Without it, nothing is mounted and the tabs offer downloads,
every Chat answer included.

Each book has a folder, found by the checksum in its card. In it, `Summaries/` holds one summary per
chapter, which the next summary of the chapter replaces, whatever its type. `Questions and
answers.md` takes every answer about the book at its end. Answers asked of several books, or of the
whole library without a single book in their sources, go into a `Questions and answers.md` at the
vault's top.

This revision follows a first implementation, on this branch, of a layout by chapter folder with a
note per answer, which the owner replaced after reading it in Obsidian (spec, Clarifications). The
mount, the settings, the startup check, the tabs' buttons, the commands' `--vault` and the way a
note is written whole carry over (R1, R2, R3, R9, R10). The rules over them change (R14).

- **The mount.** `docker-compose.vault.yml` bind-mounts the vault at `/app/vault`, refusing a
  missing folder, and sets `VAULT_DIR` for the app. `make up` adds that file only when
  `OBSIDIAN_VAULT` is set (R1). Unchanged.
- **The setting in the app.** `VAULT_DIR` is read apart from the configuration, as the ensemble's
  settings are. Startup refuses a vault the app can't write to, without writing anything there.
  `doctor` shows it (R2). Unchanged.
- **Writing.** `VaultFolder` in `app/storage/vault.py` writes every note through a temporary file
  in the same folder. A summary replaces its note with `os.replace`; a card or a new questions file
  is created without ever overwriting (R3). New: `append()` adds an entry by writing the bytes it
  read and the entry to a temporary file, then renaming it, after checking that the file hasn't
  changed since it was read (R12).
- **The lock.** New: `VaultFolder.lock()` holds `flock` on the vault's folder for a whole save, so
  the tabs and a command can't lose each other's entries. It writes nothing (R12).
- **Finding.** Each save scans the vault for notes carrying a `book-rag` property. A book is found
  by its checksum, a summary by its chapter's number, a questions file by its kind, each among the
  notes of its book's folder (R4, R8).
- **Filing.** `file_answer()` picks the questions file by FR-014's four rules: what was asked
  decides, and what the answer cites decides only for a whole-library question (R8).
- **The entry.** New: `QuestionAnsweringService.answer_parts()` and
  `EnsembleAnswering.answer_parts()` give the parts the downloads are made of, which the downloads
  join as today and the vault writes as an entry: the question as a heading, what it was asked of,
  the answer, its sources, and the closing note with the date (R13).
- **Names.** Book folders and cards by title, `Summaries/<NN> <chapter title>.md`, `Questions and
  answers.md`, in English and without dates (R7).
- **The tabs and the commands** keep their calls to `VaultService`. Only the message after a
  summary's replacement changes (contracts/interface.md).
- **Records.** `README.md` and `docs/decisions.md` describe the new layout, and why the first one
  was replaced (FR-030).

`research.md` holds the 14 decisions behind this.

## Technical Context

**Language/Version**: Python 3.13 (asdf), managed with uv.

**Primary Dependencies**: none added. PyYAML, already a dependency, reads the notes' properties.
`fcntl`, from the standard library, takes the vault's lock. Gradio 6.33.0 for the tabs. Docker
Compose v5.8.1, whose `bind.create_host_path: false` refuses a missing folder, and whose `config
--environment` prints the values it resolved from `.env` (R1).

**Storage**: Markdown files in the vault folder, written only on a save. Nothing in the catalog,
the index or the library's files changes.

**Testing**: pytest through `make test`: unit tests on a temporary folder as the vault, the fake
models and the real catalog. Two processes, for the lock. `make test-integration` on the running
stack.

**Target Platform**: the Docker Compose stack on Linux, with the vault bind-mounted into the app
container. The owner reads it with the free Obsidian app on the host.

**Project Type**: a single Python application, with a Gradio interface and a command line over the
same services.

**Performance Goals**: a save within 2 seconds (SC-001). It reads the head of each `.md` file in the
vault once, rewrites one questions file whole, and calls no model. A questions file of a few
megabytes rewrites in milliseconds.

**Constraints**:
- The app writes into the vault only on a save (FR-008). Even the startup check and the lock write
  nothing.
- No note is ever half written (FR-023), and the app deletes no note (FR-024).
- A file changes only when a summary of its chapter replaces it, or an entry is added at its end,
  every byte before it kept (FR-012, FR-013).
- No name leads outside the vault (FR-025).
- With `OBSIDIAN_VAULT` unset, nothing is mounted (Principle II).

**Scale/Scope**:
- Code: `app/storage/vault.py` gains `append()` and `lock()`. `app/services/vault_service.py`
  changes its layout, filing and entries, and loses chapter notes and answer notes.
  `app/generation/question_answering.py` and `ensemble_answers.py` split their answer file into
  parts. The tabs' and the commands' code doesn't change.
- Tests: `tests/unit/test_vault_service.py` rewritten for the new layout,
  `tests/unit/test_vault_folder.py` extended, and the answer files' tests extended. The interface's
  and the commands' tests change only in the messages they expect.
- Records: `README.md`, `docs/decisions.md`, `devtools/.env.sample`'s `TZ` comment.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Against constitution 3.4.0.

| Principle | Check | Status |
| --- | --- | --- |
| **I. Local-first** | Nothing is sent to any provider: a save reads the answer or summary already made, and the catalog. A note's text is the downloads' text, and its properties are model names, titles and dates. No key reaches a note (FR-019). `VAULT_DIR` and `TZ` are validated at startup, like every other setting (R2, R6). No model is named in code. | Pass |
| **II. The library** | The vault is the one host folder, mounted only when `OBSIDIAN_VAULT` is set, through `docker-compose.vault.yml` (R1). Only `VaultService` writes there, only on a save. Nothing in the library reads it, and the library's operations don't touch it (FR-008, FR-026). No file is deleted, and a file changes in the two ways 3.4.0 allows only: a summary note replaced by a newer summary of the same book and chapter, whatever its type (R8), and an entry added at the end of a questions file, every byte before it written back unchanged and the rename made only if the file is as it was read (R12). Every note, a questions file included, is written whole or not at all: a temporary file, then a rename or a hard link (R3, R12). The lock is `flock` on the vault's folder, which writes no file. Books, the catalog and the index are only read, so no operation needs the journal. `quickstart.md` says that `make up` recreates the app container and empties the library, and copies the originals out first. | Pass |
| **III. Index integrity** | No embedding, template, tokenizer or chunking change. The fingerprint is untouched. | N/A |
| **IV. One service layer** | `VaultService` holds every rule: layout, filing, replacing, identity, entries and refusals. The tabs and the commands call it, and only show its result (FR-028). `answer_parts()` lives in the generation services that make the downloads. The check that a command can save runs in the service, `VaultService.require()`, before any model is called (R10). | Pass |
| **V. Real models and books** | No prompt, no parser of citations, no judge and no ingestion change. Two changes touch model output's form, not its parsing: the answer file is split into parts, which the unit tests prove byte for byte the same, and an entry moves the answer's headings down. Both are checked on real answers from `gpt-oss:20b` on the stack, with the owner's book `book_001` (`quickstart.md`, sections 4 and 6). The owner opens the vault in the free Obsidian app. | Pass |
| **VI. Measured** | No quality or speed claim, and no default changes what a model produces. Nothing to benchmark (R11). | N/A |
| **VII. Traceable** | Summaries carry the downloads' text unchanged, and entries the download's parts: numbered citations, their sources, and the numbers that match no passage (FR-016, FR-017). A summary's uncited statements are counted in its properties. An abstention is saved, its text the no-evidence message. SC-008 checks that every citation number resolves. | Pass |
| **VIII. Recorded** | Tasks update `README.md` (the "Obsidian vault" section's layout, Questions, Summaries) and `docs/decisions.md` (the "Obsidian vault" section: one summary per chapter, the questions files, filing by what was asked, the entry's form, the lock, and why the first layout was replaced), as FR-030 asks. `specs/011` and `specs/013` aren't edited: this spec supersedes the download buttons they defined, for a deployment with a vault. | Pass |

**Gate**: passes. No violation, so Complexity Tracking is empty.

`AGENTS.md`'s extra steps (clarify, checklist, analyze) apply to features touching the library's
lifecycle or journal, the fingerprint, prompts, citation parsing, a judge or a metric. This one
touches none: citations are carried as the services resolved them. The owner ran clarify anyway,
for the layout.

**After Phase 1 design**:
- **II, re-checked against the contracts.** `contracts/vault.md` writes through `VaultFolder`
  alone. A summary's `replace()` targets only the note found by its chapter among its book's notes.
  `append()` writes back the bytes it read, never decoded, and renames only after reading the
  file's identity again. `create()` never clobbers. A failed write removes only the app's own
  temporary file, which is not a note. `lock()` writes nothing.
- **IV, re-checked.** `contracts/interface.md` gives the tabs and the commands one call each to the
  service, and only display around it.
- **VII, re-checked.** `contracts/vault.md`'s entry keeps every citation, source line and invented
  number of the download.
- **No new dependency or stored data in the library.** `data-model.md` lists the vault's notes
  only. The gate still passes.

## Project Structure

### Documentation (this feature)

```text
specs/016-obsidian-vault/
├── spec.md
├── plan.md              # This file
├── research.md          # R1–R14
├── data-model.md        # the setting, the card, summary, questions file and entry, filing
├── quickstart.md        # unit, the stack, tabs, filing, lifetime, commands, no vault, bad path
├── contracts/
│   ├── configuration.md # OBSIDIAN_VAULT, VAULT_DIR, TZ, the override file, make up, refusals, doctor
│   ├── vault.md         # layout, names, writing, the questions file and entry, steps, refusals
│   └── interface.md     # the tabs' buttons, status lines, the API, the commands' --vault
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── config/settings.py          # VaultSettings; read_vault_settings(): VAULT_DIR and TZ
├── errors.py                   # VaultError
├── storage/vault.py            # VaultFolder: scan, create, replace, append, lock, containment
├── services/
│   ├── vault_service.py        # VaultService: names, cards, filing, replacing, entries
│   └── health_service.py       # doctor's vault row
├── generation/
│   ├── question_answering.py   # AnswerParts; answer_parts(), which answer_file() joins
│   └── ensemble_answers.py     # answer_parts() with the ensemble's closing note
├── container.py                # Container.vault; the startup check
├── interface/
│   ├── common.py               # Keeper: a download or a save; build_keeper()
│   ├── chat.py                 # one keeper under the final answer, in both handlers
│   └── summarization.py        # a keeper in place of the download
└── main.py                     # ask --vault, summarize --vault
docker-compose.yml              # TZ passed to the app
docker-compose.vault.yml        # new: the vault's bind mount and VAULT_DIR
Makefile                        # up adds docker-compose.vault.yml when OBSIDIAN_VAULT is set
devtools/.env.sample            # OBSIDIAN_VAULT and TZ, with their comments
README.md                       # see Constitution Check, VIII
docs/decisions.md               # see Constitution Check, VIII

tests/unit/
├── test_vault_folder.py        # new: create, replace, append, lock, temporary files, scan
├── test_vault_service.py       # new: layout, filing, replacing, entries, identity, refusals
├── test_question_answering.py  # answer_parts(), and the download byte for byte
├── test_ensemble_answers.py    # the same, for the ensemble's
├── test_config.py              # VAULT_DIR and TZ
├── test_container.py           # the startup check
├── test_health_service.py      # the vault row
├── test_interface.py           # the keepers, the API's privacy, Chat's download without a vault
└── test_commands.py            # --vault
```

The first implementation made every file above. This revision changes `storage/vault.py`,
`services/vault_service.py`, the two generation modules, their tests, `README.md`,
`docs/decisions.md` and `devtools/.env.sample`; the rest stays as it is.

**Structure Decision**: the existing single-project layout. File I/O sits in `app/storage`, beside
the catalog and the repositories, and the rules in a service, as `SummaryService` and
`IndexService` do. The vault is read apart from `Settings` and `EnvironmentSettings`, as the
ensemble's and the providers' settings are, so a benchmark's recorded configuration stays as it is
(R2).

## Complexity Tracking

None: the Constitution Check passes without exceptions.

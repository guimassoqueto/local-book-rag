# Implementation Plan: Save answers and summaries to an Obsidian vault

**Branch**: `feat/obsidian-vault` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/016-obsidian-vault/spec.md`

## Summary

With `OBSIDIAN_VAULT` set in `.env`, the Chat and Summarization tabs save the final answer or
summary into an Obsidian vault on the owner's machine, and `ask --vault` and `summarize --vault` do
the same from the command line. Without it, nothing is mounted and the tabs offer downloads,
every Chat answer included.

- **The mount.** `docker-compose.vault.yml` bind-mounts the vault at `/app/vault`, refusing a
  missing folder, and sets `VAULT_DIR` for the app. `make up` adds that file only when
  `OBSIDIAN_VAULT` is set (R1).
- **The setting in the app.** `VAULT_DIR` is read apart from the configuration, as the ensemble's
  settings are. Startup refuses a vault the app can't write to, without writing anything there.
  `doctor` shows it (R2).
- **Writing.** `VaultFolder` in `app/storage/vault.py` writes every note through a temporary file
  in the same folder. A summary replaces its note with `os.replace`. Any other note is created
  without ever overwriting: a hard link that fails when the name is taken (R3).
- **Finding.** Each save scans the vault for notes carrying a `book-rag` property, skipping
  `.obsidian`, `.trash` and every other hidden folder. A book is found by its checksum, a chapter
  by its number, a summary by its type (R4, R8).
- **The notes.** Their bodies are the downloads' text, unchanged. Their properties use Obsidian's
  own formats: links in quotes, and date-times without an offset, in the zone `TZ` sets (R5, R6).
- **Names.** Every name is cleaned of what file systems and Obsidian links refuse, kept to 100
  characters, and given a suffix on a collision (R7).
- **The rules.** `VaultService` in `app/services/vault_service.py` holds them all: the skeleton of
  folders, where an answer is filed, what a summary replaces, and the refusals (R8).
- **The tabs.** A `Keeper` puts one button under the final answer or summary: "Save to vault"
  with a vault, a download without one. The save isn't in the HTTP API (R9).
- **The commands.** `--vault` is checked before any model is called, and the note's path is
  printed on standard error (R10).
- **Records.** `README.md`, `docs/decisions.md`, `devtools/.env.sample` and Compose carry the two
  settings.

`research.md` holds the 11 decisions behind this.

## Technical Context

**Language/Version**: Python 3.13 (asdf), managed with uv.

**Primary Dependencies**: none added. PyYAML, already a dependency, reads and writes the notes'
properties. Gradio 6.33.0 for the tabs. Docker Compose v5.8.1, whose `bind.create_host_path:
false` refuses a missing folder, and whose `config --environment` prints the values it resolved
from `.env` (R1).

**Storage**: Markdown files in the vault folder, written only on a save. Nothing in the catalog,
the index or the library's files changes.

**Testing**: pytest through `make test`: unit tests on a temporary folder as the vault, the fake
models and the real catalog. `make test-integration` on the running stack.

**Target Platform**: the Docker Compose stack on Linux, with the vault bind-mounted into the app
container. The owner reads it with the free Obsidian app on the host.

**Project Type**: a single Python application, with a Gradio interface and a command line over the
same services.

**Performance Goals**: a save within 2 seconds (SC-001). It reads the head of each `.md` file in the
vault once and calls no model.

**Constraints**:
- The app writes into the vault only on a save (FR-008). Even the startup check writes nothing.
- No note is ever half written (FR-023), and the app deletes no note (FR-024).
- No name leads outside the vault (FR-025).
- With `OBSIDIAN_VAULT` unset, nothing is mounted (Principle II).

**Scale/Scope**:
- Code: two new modules, `app/storage/vault.py` and `app/services/vault_service.py`, and changes
  in about 8 files: settings, errors, the container, doctor, the tabs' common parts, Chat,
  Summarization, and the commands.
- Infrastructure: `docker-compose.vault.yml` (new), `docker-compose.yml` and the `Makefile`.
- Tests: two new test files, and five changed.
- Records: `README.md`, `docs/decisions.md`, `devtools/.env.sample`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Against constitution 3.3.0.

| Principle | Check | Status |
| --- | --- | --- |
| **I. Local-first** | Nothing is sent to any provider: a save reads the answer or summary already made, and the catalog. A note's text is the downloads' text, and its properties are model names, titles and dates. No key reaches a note (FR-019). `VAULT_DIR` and `TZ` are validated at startup, like every other setting (R2, R6). No model is named in code. | Pass |
| **II. The library** | The vault is the one host folder, mounted only when `OBSIDIAN_VAULT` is set, through `docker-compose.vault.yml` (R1). Only `VaultService` writes there, only on a save. Nothing in the library reads it, and the library's operations don't touch it (FR-008, FR-026). No note is deleted, and the only overwrite is a summary note of the same book, chapter and type (R3, R8). Every note is written whole or not at all: a temporary file, then a rename or a hard link (R3). Books, the catalog and the index are only read, so no operation needs the journal. `quickstart.md` says that `make up` recreates the app container and empties the library, and copies the originals out first. | Pass |
| **III. Index integrity** | No embedding, template, tokenizer or chunking change. The fingerprint is untouched. | N/A |
| **IV. One service layer** | `VaultService` holds every rule: layout, filing, replacing, identity and refusals. The tabs and the commands call it, and only show its result (FR-028). The check that a command can save runs in the service, `VaultService.require()`, before any model is called (R10). | Pass |
| **V. Real models and books** | No prompt, no parser of model output, no judge and no ingestion change. The save is checked on the running stack, with the owner's real book `book_001` and the real models: the tabs, the commands, the bad path and the vault's lifetime (`quickstart.md`). The owner opens the vault in the free Obsidian app. | Pass |
| **VI. Measured** | No quality or speed claim, and no default changes what a model produces. Nothing to benchmark (R11). | N/A |
| **VII. Traceable** | Notes carry the downloads' text unchanged, with numbered citations and their sources or references (FR-016, FR-017). A summary's uncited statements are counted in its properties. An abstention is saved as one, and says so in its properties. SC-008 checks that every citation number in a note resolves. | Pass |
| **VIII. Recorded** | Tasks update `README.md` (Setup, Questions, Summaries, a new "Obsidian vault" section, Configuration, Deployment notes, Layout) and `docs/decisions.md` (Infrastructure: the vault's departure from "Nothing is kept in a volume"; a new "Obsidian vault" section), as FR-030 asks. `specs/011` and `specs/013` aren't edited: this spec supersedes the download buttons they defined, for a deployment with a vault. | Pass |

**Gate**: passes. No violation, so Complexity Tracking is empty.

**After Phase 1 design**:
- **II, re-checked against the contracts.** `contracts/configuration.md` mounts the vault only
  from the override file, with `create_host_path: false`. `contracts/vault.md` writes through
  `VaultFolder` alone. Its only overwrite is `replace()`, which only a summary note reaches. Its
  `create()` never clobbers. A failed write removes only the app's own temporary file, which is
  not a note.
- **IV, re-checked.** `contracts/interface.md` gives the tabs and the commands one call each to the
  service, and only display around it.
- **No new dependency or stored data in the library.** `data-model.md` lists the vault's notes
  only. The gate still passes.

## Project Structure

### Documentation (this feature)

```text
specs/016-obsidian-vault/
├── spec.md
├── plan.md              # This file
├── research.md          # R1–R11
├── data-model.md        # the setting, the vault's notes and properties, filing, SavedNote
├── quickstart.md        # unit, the stack with a vault, tabs, lifetime, commands, no vault, bad path
├── contracts/
│   ├── configuration.md # OBSIDIAN_VAULT, VAULT_DIR, TZ, the override file, make up, refusals, doctor
│   ├── vault.md         # layout, names, properties, bodies, filing, replacing, finding, refusals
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
├── storage/vault.py            # VaultFolder: scan properties, create, replace, folders, containment
├── services/
│   ├── vault_service.py        # VaultService: names, skeleton, filing, replacing, properties
│   └── health_service.py       # doctor's vault row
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
├── test_vault_folder.py        # new: create, replace, temporary files, containment, scan
├── test_vault_service.py       # new: layout, filing, replacing, identity, refusals, properties
├── test_config.py              # VAULT_DIR and TZ
├── test_container.py           # the startup check
├── test_health_service.py      # the vault row
├── test_interface.py           # the keepers, the API's privacy, Chat's download without a vault
└── test_commands.py            # --vault
```

**Structure Decision**: the existing single-project layout. File I/O sits in `app/storage`, beside
the catalog and the repositories, and the rules in a service, as `SummaryService` and
`IndexService` do. The vault is read apart from `Settings` and `EnvironmentSettings`, as the
ensemble's and the providers' settings are, so a benchmark's recorded configuration stays as it is
(R2).

## Complexity Tracking

None: the Constitution Check passes without exceptions.

---

description: "Task list for saving answers and summaries to an Obsidian vault"
---

# Tasks: Save answers and summaries to an Obsidian vault

**Input**: Design documents from `specs/016-obsidian-vault/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. The constitution's Development Workflow asks for automated tests of every
significant component, and research.md R11 lists them. Each story's tests are written first, and
fail until its implementation lands.

Existing tests keep their expectations except one:
`test_with_the_ensemble_off_the_chat_tab_offers_no_download` becomes its opposite (T021, FR-005,
SC-007).

**Organization**: By user story, in priority order. Phase 2 comes first, since every story needs
it:
- the setting, read and checked at startup;
- `VaultFolder`;
- the names;
- the book's folder and its skeleton;
- the `Keeper`;
- the mount.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, and no dependency on an unfinished task.
- **[Story]**: the user story the task belongs to (US1 to US4).

---

## Phase 1: Setup

**Purpose**: A known starting point.

- [X] T001 Run `make lint-check` and `make test` (`app/`, `tests/unit/`) on `feat/obsidian-vault`
  before any change, and note any failure already there, so that later runs aren't blamed for it.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The vault as a setting the app checks at startup, a folder it writes safely, names it
can trust, and a book's folder it can find again. Plus the tabs' `Keeper` and the mount.

**⚠️ CRITICAL**: Every story saves through `VaultService`, which writes through `VaultFolder`, and
both tabs build a `Keeper`.

### Tests for the foundation

- [X] T002 [P] In `tests/unit/test_config.py`, test `read_vault_settings()` against the rules in
  contracts/configuration.md, Startup:
  - `VAULT_DIR` unset, empty or blank gives no directory;
  - a path gives it;
  - `TZ` empty gives UTC, and a known zone is kept;
  - an unknown `TZ` raises `ConfigurationError` with the contract's message.
- [X] T003 [P] Write `tests/unit/test_vault_folder.py` for `VaultFolder` (research.md R3, R4;
  contracts/vault.md, Writing):
  - **`create()`**: makes a new note; on a taken name, raises `FileExistsError` and leaves the
    existing file byte for byte. When `os.link` raises `EPERM`, it falls back and still refuses a
    taken name.
  - **`replace()`**: swaps the content. When the write fails part-way (a monkeypatched `fsync` or
    `os.replace` raising), the old note is intact.
  - **Temporary files**: they are `.book-rag-*.tmp` in the note's folder. After a failure, only the
    app's own temporary file is gone, and every other file stays.
  - **`folder()`**: makes the parents it needs.
  - **`inside()`**: refuses `..` and a symlinked folder leading outside the root.
  - **`scan()`**:
    - returns the properties of notes with `book-rag`;
    - skips `.obsidian`, `.trash` and other dot-folders;
    - ignores notes without frontmatter, or whose frontmatter doesn't parse;
    - reads at most 16 KB of each file.
- [X] T004 [P] In a new `tests/unit/test_vault_service.py`, test `note_name()` (research.md R7,
  contracts/vault.md, Names):
  - each refused character is replaced;
  - NFC is applied;
  - spaces collapse, and dots and spaces are stripped from both ends;
  - the fallback is used when nothing is left;
  - Windows device names get ` _`;
  - names are cut at 100 characters, at a word, leaving room for a suffix;
  - SC-009's inputs (`..`, `/`, `\`, `:`, `#`, `|`, `[`, `]`, 300 characters) all give a single
    path part.
- [X] T005 [P] In `tests/unit/test_container.py`, test the startup check (contracts/configuration.md,
  Startup):
  - no environment gives `container.vault.enabled` false, as for a benchmark;
  - a writable folder enables the vault;
  - a missing path, a file, and a folder with mode `0o555` raise `ConfigurationError` with the
    contract's messages. Skip the mode case when the tests run as root.
  - after startup, the vault folder is still empty (FR-008).
- [X] T006 [P] In `tests/unit/test_health_service.py`, test `doctor`'s `vault` row, with and without
  a vault, as contracts/configuration.md, `doctor`, words it.

### Implementation of the foundation

- [X] T007 Add `VaultError(BookRagError)` to `app/errors.py`, with a docstring saying it is a
  refused save, or a vault that isn't set.
- [X] T008 [P] Add `VaultSettings` and `read_vault_settings(environ)` to `app/config/settings.py`
  for data-model.md `VaultSettings.directory` (from `VAULT_DIR`) and `VaultSettings.timezone`
  (from `TZ`, checked against `zoneinfo`). Read them apart from `Settings` and
  `EnvironmentSettings`, as `read_ensemble_settings()` does (research.md R2, R6).
- [X] T009 [P] Create `app/storage/vault.py` with `VaultNote(path, properties)` and `VaultFolder`:
  `scan()`, `create()`, `replace()`, `folder()` and `inside()`, as data-model.md, Types in code,
  and contracts/vault.md, Writing, give them.
  - Temporary files sit in the note's folder, and are `fsync`ed before `os.link` or `os.replace`.
    The folder is `fsync`ed after a replace.
  - When hard links are refused, the fallback runs under a module-level lock.
  - Nothing is deleted but the app's own temporary file.
  - The module docstring cites research.md R3 and R4.
- [X] T010 Create `app/services/vault_service.py` with `note_name(text, fallback)`, and the helpers
  for the book's, chapter's, summary's and answer's names, as contracts/vault.md, Names, gives them.
  Reuse `FILE_NAME_LIMIT` from `app/generation/downloads.py`.
- [X] T011 In `app/services/vault_service.py`, add `SavedNote` and `VaultService`.
  - **`SavedNote`**: data-model.md `SavedNote.path`, `SavedNote.replaced` and `SavedNote.message`.
  - **`VaultService`**: `off()`, `enabled` and `require()`, which raises `VaultError` with
    contracts/vault.md's "vault not set" message. It holds a lock for every save.
  - **The book's folder**, found by `checksum` across `scan()`. Two book notes refuse the save
    with the contract's message (FR-022). A new folder sits at the vault's top. A taken name, and
    `Questions`, get ` (2)` and on (FR-015, FR-021).
  - **The skeleton**, which creates whatever is missing, from the catalog's chapters.
    - The book note carries data-model.md `Book note.book-rag`, `Book note.title`,
      `Book note.author`, `Book note.language` and `Book note.checksum`, and its body.
    - Each chapter note carries `Chapter note.book-rag`, `Chapter note.book`,
      `Chapter note.number` and `Chapter note.title`, and its body.
    - A chapter's folder is found by `number`, or else by its expected name (research.md R8).
  - **Properties and links**, as research.md R5 gives them, and the `saved` time in the
    `VaultSettings.timezone` zone, without an offset (R6).
- [X] T012 In `app/container.py`:
  - add `vault: VaultService = field(default_factory=VaultService.off)` to `Container`;
  - in `assemble()`, read `read_vault_settings(environ or {})`. When a directory is set, check it
    as contracts/configuration.md, Startup, says, raising `ConfigurationError` with its messages,
    and build `VaultService(VaultFolder(directory), catalog, …)`;
  - pass the vault to `HealthService`.
- [X] T013 Add the `vault` row to `HealthService` in `app/services/health_service.py`, after
  `ensemble`, as contracts/configuration.md, `doctor`, words it. It contacts nothing.
- [X] T014 [P] Add `Keeper` and `build_keeper()` to `app/interface/common.py` (research.md R9):
  - **Without a vault**: a download, the existing `Download` with a function that makes the
    item's file.
  - **With a vault**: a `gr.State` holding the item, a "Save to vault" button disabled until
    `offer()` gives an item, and a status `gr.Markdown`.
  - **The click** calls the given save function through `reports_errors`, with
    `api_visibility="private"`. It shows `SavedNote.message`, and disables the button. A
    refusal leaves the button enabled.
  - **`offer(item)`** returns the updates for either kind, and `components` lists the outputs.
- [X] T015 [P] Add the mount, as contracts/configuration.md gives each piece:
  - create `docker-compose.vault.yml`;
  - add `TZ: ${TZ:-}` to the app's environment in `docker-compose.yml`;
  - change `up` in `Makefile`;
  - add `OBSIDIAN_VAULT=` and `TZ=`, with their comments, to `devtools/.env.sample`.

**Checkpoint**: `make test` passes. The vault can be set and is checked at startup, and `doctor`
shows it. Nothing saves yet.

---

## Phase 3: User Story 1 - Save a chapter's summary, replacing the last one of its type (Priority: P1) 🎯 MVP

**Goal**: The Summarization tab saves the final summary into its chapter's folder, creating the
book's skeleton on its first save. A new summary of the same type replaces the old note, and
leaves every other note alone.

**Independent Test**: Build the interface with a temporary vault, generate and save a standard
summary, a brief one, then another standard one, and compare the chapter's folder after each save
(spec, US1).

### Tests for User Story 1

- [X] T016 [P] [US1] In `tests/unit/test_vault_service.py`, test `save_summary()`:
  - **The first save** creates the book note, every chapter's folder and note, and the summary
    note, with data-model.md's properties.
  - **The body** equals `summary_file().text`, or the ensemble's `summary_file()` for an
    ensemble's summary.
  - **A second save of the same type** replaces the note: `replaced` is true and the message
    matches. Every other note stays byte for byte, a brief summary and the chapter note with the
    owner's added text included (SC-002).
  - **Another language or model** still replaces.
  - **A summary note the owner renamed** is still the one replaced.
  - **An ensemble's summary** carries `synthesizer` and its members' `models`.
  - **Refusals**: a book gone from the catalog, and two summary notes of one type, with the
    contract's messages, writing nothing.
  - **Every citation** `[n]` in the note has its reference (SC-008).
- [X] T017 [P] [US1] In `tests/unit/test_interface.py`, test the Summarization tab:
  - **With a vault**:
    - "Save to vault" is disabled before a summary and enabled after one;
    - a click saves and shows `Saved to the vault: …`;
    - the button is then disabled until the next summary;
    - a refusal shows as an error, and leaves it enabled;
    - for an ensemble, the final summary is saved, the members keep their downloads, and a failed
      synthesis leaves the button disabled.
  - **Without a vault**: no "Save to vault" component exists, and "Download the summary" works as
    before.
  - **The API**: no endpoint saves to the vault (FR-029).
- [X] T018 [P] [US1] In `tests/integration/test_interface.py`, assert that `view_api()`'s
  `named_endpoints` hold no endpoint whose name contains `vault` or `save` (FR-029).

### Implementation for User Story 1

- [X] T019 [US1] Implement `VaultService.save_summary()` in `app/services/vault_service.py`, as
  contracts/vault.md, "A save, step by step", gives it.
  - **Properties**: data-model.md `Summary note.book-rag`, `Summary note.book`,
    `Summary note.chapter`, `Summary note.summary-type`, `Summary note.language`,
    `Summary note.models`, `Summary note.synthesizer`, `Summary note.saved`,
    `Summary note.statements` and `Summary note.uncited`.
  - **Body**: the summary's existing file text.
  - **Finding**: the note is found in the chapter's folder by `summary-type`. It is replaced when
    found, and created otherwise.
  - **Message**: `Saved to the vault: <path>`, or `Replaced the <type> summary in the vault:
    <path>`.
- [X] T020 [US1] In `app/interface/summarization.py`, replace `build_download("Download the
  summary")` with a `Keeper` from `build_keeper()`, its save calling
  `container.vault.save_summary`.
  - `on_generate` and the ensemble's handler offer the final summary, or nothing.
  - `_final_view` returns the keeper's updates.
  - The members' views stay as they are.

**Checkpoint**: Summaries save, and replace their type's note. Chat still downloads, or offers
nothing.

---

## Phase 4: User Story 2 - Save an answer where its chapter is (Priority: P1)

**Goal**: The Chat tab saves the final answer, single model or ensemble, filed by FR-014's rules
under the filters it was asked with. Without a vault, every answer can be downloaded.

**Independent Test**: With a temporary vault, save an answer for each of the five filing rules and
an abstention, and check each note's folder and links (spec, US2).

### Tests for User Story 2

- [X] T021 [P] [US2] In `tests/unit/test_interface.py`, test the Chat tab:
  - **Without a vault**:
    - with the ensemble off, a single model's answer gets "Download the answer", whose file is
      `answer_file()`'s. This replaces `test_with_the_ensemble_off_the_chat_tab_offers_no_download`
      with its opposite (FR-005).
    - with the ensemble on, it works as before.
  - **With a vault**:
    - "Save to vault" works for a single model and for the ensemble;
    - it's disabled while a question runs, when nothing was retrieved, and when the synthesizer
      failed;
    - an answer saved after the book or chapter dropdown changed is filed by the filters it was
      asked with;
    - the members keep their downloads.
- [X] T022 [P] [US2] In `tests/unit/test_vault_service.py`, test `file_answer()` against each row
  of data-model.md, Filing an answer, invented citations ignored. Then test `save_answer()`:
  - **Properties**: data-model.md's, `abstained` true for an abstention.
  - **Body**: equals `answer_file().text`, or the ensemble's.
  - **Notes**: never replaced; a second save in the same minute is named with ` (2)`, under a
    frozen clock.
  - **Skeletons**: an answer citing two books creates each book's skeleton.
  - **Questions folders**: a book titled `Questions` gets `Questions (2)`.
  - **Refusals**: an answer no model wrote, and a book gone from the catalog.
  - **Citations**: every `[n]` in the note has its source (SC-008).

### Implementation for User Story 2

- [X] T023 [US2] In `app/services/vault_service.py`, implement `file_answer(filters, citations)` as
  data-model.md, Filing an answer, gives it. Then implement
  `VaultService.save_answer(answer, filters)`:
  - **Refusals**: the ones contracts/vault.md lists for an answer.
  - **Skeletons**: those of every book involved.
  - **Properties**: data-model.md `Answer note.book-rag`, `Answer note.question`,
    `Answer note.books`, `Answer note.chapters`, `Answer note.models`,
    `Answer note.synthesizer`, `Answer note.language`, `Answer note.saved` and
    `Answer note.abstained`.
  - **Body**: the answer's existing file text, created under a free name.
- [X] T024 [US2] In `app/interface/chat.py`, build the keeper whatever the ensemble's setting, its
  save calling `container.vault.save_answer` with the answer and the filters the request was asked
  with.
  - **`on_ask`**: yields the keeper's offers too, from `_single`'s final `Answer`.
  - **`on_ask_with_ensemble`**: offers through the keeper where it offered the download.
  - **Both** list the keeper's components in their outputs. The API's name stays `ask`.
  - **The members' views** stay as they are.

**Checkpoint**: Both tabs save with a vault, and download without one. US1 still passes.

---

## Phase 5: User Story 3 - The vault outlives the library (Priority: P2)

**Goal**: A book's notes keep going into its folder after the library is emptied, after the owner
renames or moves the folder, and through every library operation. The library's operations write
nothing to the vault.

**Independent Test**: Save notes, empty and rebuild the library, rename the book's folder, and save
again. Compare the vault's files by checksum around each library operation (spec, US3).

### Tests for User Story 3

- [X] T025 [P] [US3] In `tests/unit/test_vault_service.py`, test finding a book again:
  - after its folder was renamed, and after it was moved into a subfolder;
  - after the library was rebuilt with the same file under a new ID;
  - a book note in `.trash` doesn't count;
  - a deleted book note leads to a new folder with a suffix;
  - two books with one title get separate folders;
  - a chapter note the owner deleted is created again in its existing folder;
  - a book note created by another process between the scan and the create is found on the scan
    that follows.
- [X] T026 [P] [US3] In `tests/unit/test_book_lifecycle.py`, with a container whose vault is a
  temporary folder holding saved notes, run `remove_book`, `replace_book`, `reindex_all`,
  `reset_index` and `reset_everything`. Assert the vault's files and their checksums are unchanged
  (FR-026, SC-004).

### Implementation for User Story 3

- [X] T027 [US3] In `app/services/vault_service.py`, make a save scan once more when `create()` of a
  book note or chapter note raises `FileExistsError` (research.md R8, Concurrency). Make anything
  T025 and T026 show missing from T011's finding rules follow research.md R8.

**Checkpoint**: The vault's identity rules hold, and the library's operations leave it alone.

---

## Phase 6: User Story 4 - Save from the commands (Priority: P3)

**Goal**: `ask --vault` and `summarize --vault` save as the tabs do, and refuse before any model is
called when there's no vault.

**Independent Test**: Run both commands with and without a vault on the fake models, and compare
their notes with the tabs' (spec, US4).

### Tests for User Story 4

- [X] T028 [P] [US4] In `tests/unit/test_commands.py`, test `--vault`, against contracts/interface.md,
  The commands:
  - without a vault, it exits with the contract's error and status 1, and the fake model is never
    called;
  - `ask --vault` prints the answer on standard output and `Saved to the vault: <path>` on standard
    error;
  - the same for the ensemble, and for `summarize --vault`;
  - `summarize --vault --save` saves to the library and to the vault;
  - a failed synthesis prints `Nothing was saved to the vault: …` with status 1;
  - the help lines.

### Implementation for User Story 4

- [X] T029 [US4] In `app/main.py`:
  - **The flag**: add `--vault` to `ask` and `summarize`, with the contract's help lines.
  - **The check**: in `_ask` and `_summarize`, when it's given, call `container.vault.require()`
    before `_choice()` and any notice.
  - **The save**: after the final `Answer` or summary, in `_ask`, `_ask_ensemble`, `_summarize` and
    `_summarize_ensemble`, call `save_answer()` or `save_summary()`, and print `SavedNote.message`
    on standard error. `summarize` does it after `--save`.
  - **No final answer or summary**: print the contract's line, and exit with status 1.

**Checkpoint**: Every story works.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: The records (Principle VIII), and the checks on the running stack.

- [X] T030 [P] Update `README.md` (FR-030):
  - **Setup**: `OBSIDIAN_VAULT` and `TZ`, with the folder owned by `APP_UID`, and `make up`.
  - **Questions**: "Download the answer" under every answer, or "Save to vault".
  - **Summaries**: "Save to vault" in place of "Download the summary", with a vault.
  - **A new "Obsidian vault" section**:
    - the layout;
    - the note kinds and their properties;
    - filing;
    - replacement, which takes the owner's edits to a summary note with it, so they should write
      in the chapter note or a note of their own;
    - finding a book by its checksum;
    - that the app deletes nothing;
    - `--vault`;
    - the refusals.
  - **Configuration**: the two settings, and `docker-compose.vault.yml`.
  - **Deployment notes**: the vault's mount is the one host folder, and survives `make up` and
    `make down`.
  - **Layout**: the new files.
- [X] T031 [P] Update `docs/decisions.md` (FR-030):
  - **Infrastructure, "Nothing is kept in a volume"**: add the vault as the one exception, citing
    constitution 3.3.0.
  - **A new "Obsidian vault" section**, a paragraph led in bold for each choice and its reason:
    - saves on request, not automatically;
    - a summary replaced by chapter and type, whatever its language;
    - answers filed by their citations;
    - identity by checksum;
    - nothing deleted, and notes written whole (research.md R3);
    - the mount through `make up` only (R1);
    - `TZ`, and no offset in the properties (R6);
    - the save kept out of the HTTP API (R9);
    - a single model's answer gaining a download.
- [X] T032 Run `make lint` and `make test` (quickstart.md § 1). Fix what fails.
- [X] T033 **Only with the owner's go-ahead**, since `make up` empties the library: run
  quickstart.md §§ 2 to 7 on the running stack, with the owner's book. Copy the originals out first.
  - Set only `OBSIDIAN_VAULT` and `TZ` in `.env`, with `sed` on each key's line. Never print the
    file, which holds the providers' API keys.
  - Restore the owner's choice of vault at the end.
- [ ] T034 Ask the owner to open the vault in the free Obsidian app, quickstart.md § 8, and to
  report what SC-006 checks: every link resolves, and the properties show.
- [X] T035 Run `make test-integration` (quickstart.md § 9).
- [X] T036 Record what T032 to T035 showed under a "Results of the implementation" section at the
  end of `specs/016-obsidian-vault/spec.md`, noting anything that departed from the plan.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependency.
- **Foundational (Phase 2)**: after Setup. It blocks every story.
- **US1 (Phase 3)**: after Phase 2.
- **US2 (Phase 4)**: after Phase 2. It is independent of US1, but shares `vault_service.py` and
  `test_vault_service.py` with it, so the two run one after the other.
- **US3 (Phase 5)**: after US1, whose `save_summary()` its tests save through.
- **US4 (Phase 6)**: after US1 and US2, whose service methods the commands call.
- **Polish (Phase 7)**: after every story.

### User Story Dependencies

- **US1**: needs only the foundation. The MVP.
- **US2**: needs only the foundation.
- **US3**: verifies, and hardens, the finding rules T011 lays down, through US1's save.
- **US4**: reuses US1's and US2's service methods.

### Within Each Story

- Tests first, failing, then the service, then the interface or the commands.
- A story's checkpoint passes `make test` before the next story starts.

### Parallel Opportunities

- **Phase 2**: tests T002 to T006, each in its own file. Then T008, T009, T014 and T015, once T007
  is done.
- **Phase 3**: T016, T017 and T018. **Phase 4**: T021 and T022. **Phase 5**: T025 and T026.
- **Phase 7**: T030 and T031.

---

## Parallel Example: Phase 2 (Foundational)

```text
Task: "T002 read_vault_settings() tests in tests/unit/test_config.py"
Task: "T003 VaultFolder tests in tests/unit/test_vault_folder.py"
Task: "T004 note_name() tests in tests/unit/test_vault_service.py"
Task: "T005 startup check tests in tests/unit/test_container.py"
Task: "T006 doctor's vault row tests in tests/unit/test_health_service.py"
```

## Parallel Example: User Story 1

```text
Task: "T016 save_summary() tests in tests/unit/test_vault_service.py"
Task: "T017 Summarization tab tests in tests/unit/test_interface.py"
Task: "T018 no vault endpoint in tests/integration/test_interface.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1, then Phase 2.
2. Phase 3: summaries save into the vault, and replace their type's note.
3. **Stop and validate**: quickstart.md §§ 1 and 3, on a temporary vault, with the owner's
   go-ahead for the stack.

### Incremental Delivery

1. The foundation: the vault is a checked setting, and nothing saves.
2. US1: summaries.
3. US2: answers, and Chat's download without a vault.
4. US3: identity and lifetime, hardened.
5. US4: the commands.
6. Polish: the records, the stack, Obsidian.

The feature ships as one pull request, `feat: save answers and summaries to an Obsidian vault`,
once every phase is done.

---

## Notes

- `[P]` tasks touch different files, with no unfinished dependency.
- No task writes into the library, or calls a model, to save.
- No task prints `.env`.
- `make up` empties the library, so T033 waits for the owner's go-ahead, and copies the
  originals out first (Principle II).
- Commit after each checkpoint, with conventional messages (`make commit`).

## Phase 8: Convergence

- [X] T037 In `read_properties()` in `app/storage/vault.py`, stop a note longer than `HEAD_LIMIT` from
  being skipped when the 16 KiB cut falls inside a multi-byte character: drop only an incomplete
  UTF-8 sequence at the head's end before decoding, and keep refusing a note whose bytes aren't
  UTF-8 elsewhere. In `tests/unit/test_vault_folder.py`, test `scan()` on a note over `HEAD_LIMIT`
  whose cut falls on each byte of a two- and a three-byte character. In
  `tests/unit/test_vault_service.py`, test that a summary note over 16 KiB is replaced, not joined
  by a second note of its type, and that a book note over 16 KiB keeps its folder, per FR-020,
  FR-011 and FR-012 (partial)
- [X] T038 In `QuestionAnsweringService.answer_file()` in `app/generation/question_answering.py`,
  add the line the Chat tab shows under the sources when the model cited numbers that match no
  passage, `⚠️ The model cited sources that don't exist: N.`, so that the download and the vault
  note both carry it, a member's and an ensemble's final answer included. Test it in the unit tests
  of the answer's file, and in `tests/unit/test_vault_service.py` for an answer note. Say so in
  `README.md` where the answer's file is described (Questions, Ensembles). This closes bead iss-xjp,
  per SC-008 (partial)
- [X] T039 In `VaultService.save_summary()` in `app/services/vault_service.py`, when no summary note
  of the type was found and the summary's own name is taken by the time it's created, scan the
  vault once more, and replace the note of that type found in the chapter's folder, as `_new_chapter`
  does for chapter notes (T027). Only a note of the owner's under that name leads to a suffixed
  name. Test it in `tests/unit/test_vault_service.py` with a note of the type written between the
  scan and the create, per FR-011 and research.md R8 (partial)

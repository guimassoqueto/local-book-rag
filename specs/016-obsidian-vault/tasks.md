---

description: "Task list for the Obsidian vault, revised for the new layout"
---

# Tasks: Save answers and summaries to an Obsidian vault

**Input**: Design documents from `specs/016-obsidian-vault/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**This list revises a first implementation.** Its tasks, T001 to T039, are in this file as of
commit `e983de7`, and the spec's Results cite them. Their code is on `feat/obsidian-vault`: the
mount, the settings, the startup check, `doctor`, the tabs' keepers, the commands' `--vault`, and
`VaultFolder`'s scan and writes carry over unchanged (plan.md, research.md R14). The tasks below
start at T040 and change only what the new layout changes.

**Tests**: Included. The constitution's Development Workflow asks for automated tests of every
significant component, and research.md R11 lists them. Each story's tests are written first, and
fail until its implementation lands. Tests of the first layout are deleted in the story that
replaces what they test.

**Organization**: By user story, in priority order. Phase 2 adds what the stories share, without
changing what the first layout's tests expect:
- the vault's lock, and adding at the end of a file, in `VaultFolder`;
- the answer's parts, which the downloads join as today;
- the new names, the card's text, the ownership of notes, and headings moved down, in
  `VaultService`.

US1 then gives summaries the new layout beside the old answer path, and US2 moves answers to it and
deletes what is left of the first layout, so every checkpoint passes `make test`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, and no dependency on an unfinished task.
- **[Story]**: the user story the task belongs to (US1 to US4).

---

## Phase 1: Setup

**Purpose**: A known starting point.

- [X] T040 Run `make lint-check` and `make test` (`app/`, `tests/unit/`) on `feat/obsidian-vault`
  before any change, and note any failure already there. The first implementation ended at 2,039
  passing tests.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The lock and the append the stories write through, the parts an entry is written
from, and the service's new building blocks.

**⚠️ CRITICAL**: US1 needs the lock, the names, the card and the ownership of notes. US2 needs all
of Phase 2.

### Tests for the foundation

- [X] T041 [P] In `tests/unit/test_vault_folder.py`, test `lock()` and `append()` against
  contracts/vault.md, Writing, and research.md R12:
  - `lock()`: a second process blocks until the first releases it (`multiprocessing`, with a
    timeout, so a failure can't hang the suite); two threads wait for each other too; it is
    released when the block raises; the vault's listing, hidden files included, is the same before
    and after (it writes nothing);
  - `append()`: the file's bytes before the text are unchanged, byte for byte, bytes that aren't
    UTF-8 included; the separator is `\n` after a file ending in a line break, `\n\n` otherwise;
    the file keeps its mode; a file changed between the read and the rename is read again, and the
    text follows the change; a file that changes every time is refused with `VaultError` after
    three tries, unchanged; a missing file raises `FileNotFoundError`; a path outside the vault is
    refused; no temporary file is left after a success or a failure.
- [X] T042 [P] In `tests/unit/test_question_answering.py`, test `answer_parts()` (data-model.md,
  `AnswerParts`): its question, text, source lines, invented-number warning and closing note, a
  custom note in place of the model's, and None when no model wrote the answer. Pin `answer_file()`
  byte for byte, as it is before T046, for an answer with sources, one with invented numbers, one
  citing nothing, and one with a custom note.
- [X] T043 [P] In `tests/unit/test_ensemble_answers.py`, test `EnsembleAnswering.answer_parts()`:
  the synthesizer's note naming the members in the panel's order, the local model's after every
  member failed, and None without a final answer. Pin `answer_file()` and `member_file()` byte for
  byte, as they are before T047.
- [X] T044 [P] In `tests/unit/test_vault_service.py`, test the new building blocks:
  - `summary_name(number, title, width)`, per contracts/vault.md, Names: the padded number and the
    title, the bare number without a title, hostile and long titles (SC-009);
  - `QUESTIONS_FILE` is `Questions and answers`, and no name function returns a date (SC-010);
  - the card's text, per data-model.md, Book card: its properties, `# <title>`, `By <author>.`
    when known, and no chapter list;
  - the ownership of notes (research.md R4): a note belongs to the nearest folder above it holding
    a card; a book's folder moved inside another's keeps its notes apart; a note under no card
    belongs to none;
  - `nest_headings()` (research.md R13): `#` to `######` move two levels down, capped at `######`;
    lines in fenced code blocks, and `#tag` without a space, stay as they are.

### Implementation for the foundation

- [X] T045 [P] In `app/storage/vault.py`, add `VaultFolder.lock()` and `VaultFolder.append()`, per
  contracts/vault.md, Writing, and research.md R12: `fcntl.flock(LOCK_EX)` on a descriptor of the
  vault's folder, released and closed however the block ends; the append reads the bytes and the
  identity (inode, size, `st_mtime_ns`), writes them, the separator and the text through
  `_write_temporary()`, gives the temporary file the original's mode, reads the identity again,
  retries up to three times, then `os.replace`s and syncs the folder. Update the module's
  docstring.
- [X] T046 [P] In `app/generation/question_answering.py`, add `AnswerParts` (data-model.md,
  `AnswerParts`) and `QuestionAnsweringService.answer_parts(answer, note=None)`, and make
  `answer_file()` join the parts, byte for byte as before (T042).
- [X] T047 In `app/generation/ensemble_answers.py`, add `EnsembleAnswering.answer_parts(answer)`,
  giving the final answer's parts with the ensemble's closing note, and make `answer_file()` join
  them, byte for byte as before (T043). Depends on T046.
- [X] T048 In `app/services/vault_service.py`, add the building blocks T044 tests, beside the first
  layout's code, which still runs: `summary_name()` and `QUESTIONS_FILE` (contracts/vault.md,
  Names), `_card()` (data-model.md, Book card), `_belongs()`, generalized from `_chapter_notes()`
  to any kind, and `nest_headings()`. Make both saves hold `self._folder.lock()` in place of the
  service's thread lock (research.md R12).
  - The lock makes a save's rescans after another process's write needless, and the three tests
    that ran a second save inside the first would now wait on it forever. Remove the rescans: a
    name taken meanwhile is the owner's, and the next free one is taken. Replace those tests with
    two saves of one chapter at once, from two threads, and a folder the owner makes meanwhile.

**Checkpoint**: `make test` passes, the first layout's tests included.

---

## Phase 3: User Story 1 - Save a chapter's summary, replacing the last one (Priority: P1) 🎯 MVP

**Goal**: A saved summary lands in its book's `Summaries` folder, beside the book's card, and
replaces the chapter's earlier summary, whatever its type. Nothing else is created for a chapter.

**Independent Test**: with a temporary vault, save a standard summary of a chapter, one of another
chapter, then a brief one of the first chapter, and compare the book's folder after each save
(spec, US1).

### Tests for User Story 1

- [X] T049 [US1] In `tests/unit/test_vault_service.py`, test `save_summary()` in the new layout,
  and delete the first layout's summary tests
  (`test_the_first_save_of_a_summary_makes_the_books_folder_its_notes_and_the_summary`,
  `test_the_book_and_chapter_notes_carry_their_properties_and_link_each_other`,
  `test_a_summary_replaces_only_the_note_of_its_type_and_leaves_every_other_note_as_it_was`,
  `test_two_summaries_of_one_type_refuse_the_save_naming_both_and_writing_nothing`, and the
  summary cases of `test_every_link_points_to_a_note_the_app_wrote`):
  - the first save makes the book's folder, its card and `Summaries/<NN> <title>.md`, and nothing
    else: no chapter folder, no chapter note, no questions file (FR-010);
  - the summary's properties, per data-model.md, Summary note: `book`, `chapter`,
    `chapter-title`, `summary-type`, `language`, `models`, `synthesizer`, `saved`, `statements`,
    `uncited`, reading back as written; its body is the download's text;
  - a summary of another type of the same chapter replaces it, at its path, and every other file
    in the vault is byte for byte as it was (FR-012, SC-002);
  - a summary the owner renamed, or moved out of `Summaries` elsewhere in the book's folder, is
    still the one replaced; one moved into another book's folder is not;
  - a note of the owner's with the summary's name is left alone, and the summary takes ` (2)`;
  - two summaries of one chapter refuse the save, naming both, and nothing is written;
  - a deleted `Summaries` folder is made again;
  - the messages, per contracts/interface.md: `Saved to the vault: <path>`, and `Replaced chapter
    <n>'s summary in the vault: <path>`;
  - keep, adapted to the new paths: the ensemble's summaries, the failed synthesis, the book no
    longer in the library, the failed write, the long summary note, and the summary another
    process saves first.
- [X] T050 [P] [US1] In `tests/unit/test_interface.py` and `tests/unit/test_commands.py`, change
  the summary saves' expected paths to `one/Summaries/01 One.md`, and the replaced line to
  `Replaced chapter 1's summary in the vault: one/Summaries/01 One.md`.

### Implementation for User Story 1

- [X] T051 [US1] In `app/services/vault_service.py`, give summaries the new layout:
  - `_place(book, notes)`: the book's folder and card, found by checksum or made with `_card()`, and
    nothing else (research.md R8). `save_answer()` keeps the first layout's `_shelve()` until T054;
  - `save_summary()` finds the chapter's summary among the book's notes by `chapter`
    (data-model.md, Summary note.chapter), replaces it whatever its type, or creates it in
    `Summaries` through `_new_summary()`, and writes the properties data-model.md, Summary note,
    lists;
  - the replaced message names the chapter (contracts/interface.md);
  - the refusal for two summaries names the chapter and the book (contracts/vault.md, Refusals).

**Checkpoint**: `make test` passes, and US1's independent test holds.

---

## Phase 4: User Story 2 - Keep every answer about a book in one file (Priority: P1)

**Goal**: Each saved answer is an entry at the end of its book's `Questions and answers.md`, or of
the vault's, filed by what was asked, and nothing before it changes. The first layout's remaining
code goes.

**Independent Test**: with a temporary vault, save an answer asked of a chapter, one of the whole
book, one of two books, one of the whole library citing one book, and an abstention. Check which
file each went into, in what order, and what each entry says it was asked of (spec, US2).

### Tests for User Story 2

- [X] T052 [US2] In `tests/unit/test_vault_service.py`, test `file_answer()` and `save_answer()`
  in the new layout, and delete the first layout's answer tests
  (`test_an_answers_name_is_the_minute_it_was_saved_and_the_questions_first_words`,
  `test_a_chapters_name_is_its_padded_number_and_its_title`,
  `test_a_summarys_name_is_its_chapter_and_its_type_even_when_the_chapter_is_long`,
  `test_an_answer_becomes_a_new_note_with_its_properties_and_the_downloads_text`,
  `test_answers_are_filed_by_their_filters_and_citations`,
  `test_an_answer_citing_two_books_makes_both_books_folders`,
  `test_two_answers_saved_in_one_minute_get_two_notes`,
  `test_a_book_titled_questions_never_takes_the_vaults_questions_folder`,
  `test_a_chapter_note_the_owner_deleted_is_made_again_in_its_folder`,
  `test_a_chapter_folder_the_owner_renamed_is_found_by_its_notes_number`,
  `test_a_chapter_note_another_process_writes_first_is_found_on_the_scan_that_follows`,
  `test_a_note_of_the_owners_with_a_chapter_notes_name_is_left_alone`, and the first layout's
  cases in `test_an_answer_is_filed_by_the_first_rule_that_applies`):
  - `file_answer()` by data-model.md, Filing an answer: each of the four rules, a book with
    several chapters, and two books asked of with an answer citing one (the vault's file);
  - the first answer creates the questions file, per contracts/vault.md, The text of a questions
    file: its properties, its opening line, then the entry; a second answer follows it, and every
    byte before it is unchanged (FR-013, SC-003);
  - the entry, per data-model.md, Entry: the heading, each row of contracts/vault.md's `Asked of`
    table, a chapter without a title, `, in <language>`, the answer's headings moved down, the
    sources, the invented-number warning, and the closing note with `Saved on <date> at <time>.`;
  - an entry links a chapter's summary only when the vault holds one, and every link in the vault
    resolves to a note the app wrote (FR-018, SC-006);
  - every citation number in an entry has its source line, or is named as invented (SC-008);
  - the owner's text in the middle and at the end of a questions file stays, byte for byte, and so
    do bytes that aren't UTF-8;
  - the same question saved twice makes two entries; an abstention is saved, filed by what it was
    asked of;
  - cards are made for the book whose file takes the answer and for the books the entry links, and
    a whole-library answer filed in the vault's file makes none (research.md R8);
  - two processes saving answers to one questions file at once both end up in it, each whole;
  - two questions files of one book, or of the vault, refuse the save naming both; a file that
    keeps changing is refused with contracts/vault.md's message;
  - no file or folder the saves made has a date in its name (SC-010);
  - keep, adapted to the new layout: the ensemble's answers, the answer no model wrote, the book
    no longer in the library, and the vault not set.
- [X] T053 [P] [US2] In `tests/unit/test_interface.py` and `tests/unit/test_commands.py`, change
  the answer saves' expected paths to the questions file the filing gives, such as
  `one/Questions and answers.md`, and check that a second save from the Chat tab adds a second
  entry to it.

### Implementation for User Story 2

- [X] T054 [US2] In `app/services/vault_service.py`, move answers to the new layout:
  - `file_answer(filters, citations) -> str | None` by data-model.md, Filing an answer;
  - `save_answer()`: the parts from `answer_parts()` (T046, T047), the cards research.md R8 lists,
    one scan, the `Asked of` line with links to the summaries the scan found, the entry
    (data-model.md, Entry), then `append()` to the questions file found among the book's notes, or
    among the notes of no book, or `create()` of a new one, under a free name, when there is none
    (contracts/vault.md, A save, step by step); a questions file gone between the scan and the
    append is created again;
  - the refusals for two questions files and for a file that kept changing (contracts/vault.md,
    Refusals);
  - delete the first layout: `_shelve()`, `_Shelf.chapters`, `_Chapter`, `_new_chapter()`,
    `_chapter_note()`, `_book_note()`, `_chapter_notes()`, `chapter_name()`, `answer_name()`,
    `Place`, `QUESTIONS`, and whatever else nothing calls;
  - rewrite the module's and the methods' docstrings for the new layout.

**Checkpoint**: `make test` passes, and US2's independent test holds.

---

## Phase 5: User Story 3 - The vault outlives the library (Priority: P2)

**Goal**: The owner's renames, moves, deletions and writing survive, and a book rebuilt in the
library finds its folder, summaries and questions file again.

**Independent Test**: save notes, rename and move them, empty the library and add the book again,
and save once more: everything lands where it was (spec, US3).

### Tests for User Story 3

- [X] T055 [US3] In `tests/unit/test_vault_service.py`, test the vault's lifetime in the new layout,
  keeping and adapting the first layout's tests of it
  (`test_a_book_whose_folder_was_renamed_or_moved_is_found_by_its_checksum`,
  `test_a_book_added_again_under_a_new_id_keeps_its_folder`,
  `test_a_book_note_longer_than_a_scan_reads_keeps_its_folder`,
  `test_a_book_note_in_obsidians_trash_doesnt_count`,
  `test_a_deleted_book_note_leads_to_a_new_folder_and_leaves_the_old_one`,
  `test_two_books_with_one_title_get_their_own_folders`,
  `test_two_book_notes_of_one_book_refuse_the_save_naming_both`,
  `test_a_books_folder_another_process_claims_first_is_found_on_the_scan_that_follows`), and add:
  - a questions file the owner renamed, or moved elsewhere in the book's folder, still takes the
    book's answers (FR-015);
  - a deleted questions file is started again at the next answer; a book's questions file moved to
    the vault's top becomes the vault's, and a second one there refuses the save;
  - a card the owner wrote in is byte for byte the same after later saves of its book;
  - a vault holding the first layout's notes (a book note with its chapter list, chapter notes,
    summaries by type, answer notes): its book note is the card, the save works, and the old notes
    are left as they were (research.md R14).

### Implementation for User Story 3

- [X] T056 [US3] Make T055 pass in `app/services/vault_service.py`, renaming "book note" to "book
  card" in the refusals (contracts/vault.md, Refusals). Expect no other change: the rules were laid
  down in T051 and T054.

**Checkpoint**: `make test` passes, and US3's independent test holds.

---

## Phase 6: User Story 4 - Save from the commands (Priority: P3)

**Goal**: `summarize --vault` and `ask --vault` save as the tabs do.

**Independent Test**: run both with `--vault` on a temporary vault, and compare what they save
with what the service saves for the same request (spec, US4).

### Tests for User Story 4

- [X] T057 [US4] In `tests/unit/test_commands.py`, check that `ask --vault` adds an entry to the
  questions file the filing gives, with the same text the service writes for the same answer, and
  prints `Saved to the vault: <path>` on standard error; and that `summarize --vault --save` keeps
  the summary in the library and in `Summaries`.

### Implementation for User Story 4

- [X] T058 [US4] Confirm that `app/main.py` needs no change: its `--vault` calls the service, whose
  messages carry the new paths (contracts/interface.md). Change it only where T057 fails.

**Checkpoint**: `make test` passes.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: The records (Principle VIII), and the checks on the running stack.

- [X] T059 [P] Update `README.md` (FR-030):
  - **"Obsidian vault"**: the new layout, as contracts/vault.md draws it; the card, the summary
    note and the questions file, and their properties; an entry and its `Asked of` line; the four
    filing rules; a summary replacing its chapter's, whatever its type, edits included, so long
    writing belongs in the card or a note of the owner's; answers added at the end, the owner's
    text kept, and not to type in a questions file while an answer is saved to it (research.md
    R12); finding a book, a summary and a questions file again; the refusals, the two new ones
    included.
  - **Summaries** and **Questions**: where "Save to vault" puts a summary and an answer now.
  - **Layout**: unchanged files, but check its lines on the vault.
- [X] T060 [P] Update `docs/decisions.md`, section "Obsidian vault (`specs/016-obsidian-vault`)"
  (FR-030):
  - cite constitution 3.4.0 alongside 3.3.0;
  - replace "A summary replaces the one of its chapter and type" with one summary per chapter,
    replaced whatever its type, and why: the owner reads a chapter through one summary;
  - replace "Answers are filed by what they cite" with one questions file per book and one for the
    vault, filed by what was asked, and what's cited only for a whole-library question, with the
    owner's choice for two books asked and one cited;
  - add: an entry made from the download's parts, its headings moved down (R13); adding an
    answer by writing the file whole after checking it hasn't changed, and why not `O_APPEND`
    (R12); the lock on the vault's folder, and why not a lock file (R12);
  - add: why the first layout was replaced, from the owner's reading of it in Obsidian (spec,
    Context);
  - update "`TZ` sets the time in the notes" (no name carries a date now) and "Links are paths
    from the vault's root" (two books' `Questions and answers`).
- [X] T061 [P] In `devtools/.env.sample`, reword the `TZ` comment as contracts/configuration.md
  gives it: the dates the vault's notes carry, not their names.
- [X] T062 Run `make lint` and `make test` (quickstart.md § 1). Fix what fails.
- [X] T063 **Only with the owner's go-ahead**, since `make up` rebuilds the app container and
  empties the library: run quickstart.md §§ 2 to 7 on the running stack, with the owner's book.
  Copy the originals out first, and add them back after.
  - `.env` already holds `OBSIDIAN_VAULT` and `TZ`: change nothing in it, and never print it.
  - Move both tabs off the ensemble before asking, so no cloud model is called without the
    owner's say.
  - Use a vault the owner agrees to, and leave the owner's vault as they chose at the end.
- [X] T064 Ask the owner to open the vault in the free Obsidian app, quickstart.md § 8, and to
  report what SC-006 checks: every link resolves, the properties show, and an entry added while
  the questions file is open appears at its end.
- [X] T065 Run `make test-integration` (quickstart.md § 9).
- [X] T066 Record what T062 to T065 showed in `specs/016-obsidian-vault/spec.md`, under a new
  "Results of the revision" section after "Results of the implementation, 2026-12-11", noting
  anything that departed from the plan.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependency.
- **Foundational (Phase 2)**: after Setup. It blocks every story.
- **US1 (Phase 3)**: after Phase 2.
- **US2 (Phase 4)**: after US1, since both change `vault_service.py` and its tests, and T054
  deletes the first layout's code that US1 leaves for answers.
- **US3 (Phase 5)**: after US2: its tests save summaries and answers in the new layout.
- **US4 (Phase 6)**: after US1 and US2, whose service methods the commands call.
- **Polish (Phase 7)**: after every story.

### User Story Dependencies

- **US1**: needs only the foundation. The MVP.
- **US2**: needs the foundation, and follows US1 in the same file.
- **US3**: verifies the finding rules T051 and T054 lay down.
- **US4**: reuses US1's and US2's service methods.

### Within Each Story

- Tests first, failing, then the service.
- A story's checkpoint passes `make test` before the next story starts.

### Parallel Opportunities

- **Phase 2**: tests T041 to T044, each in its own file. Then T045, T046 and T048 in their own
  files; T047 after T046.
- **Phase 3**: T050 beside T049. **Phase 4**: T053 beside T052.
- **Phase 7**: T059, T060 and T061.

---

## Parallel Example: Phase 2 (Foundational)

```text
Task: "T041 lock() and append() tests in tests/unit/test_vault_folder.py"
Task: "T042 answer_parts() tests in tests/unit/test_question_answering.py"
Task: "T043 EnsembleAnswering.answer_parts() tests in tests/unit/test_ensemble_answers.py"
Task: "T044 building blocks tests in tests/unit/test_vault_service.py"
```

## Parallel Example: User Story 1

```text
Task: "T049 save_summary() tests in tests/unit/test_vault_service.py"
Task: "T050 summary paths in tests/unit/test_interface.py and tests/unit/test_commands.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1, then Phase 2.
2. Phase 3: summaries go into `Summaries`, one per chapter.
3. **Stop and validate**: quickstart.md §§ 1 and 3, on a temporary vault, with the owner's
   go-ahead for the stack.

### Incremental Delivery

1. The foundation: the lock, the append, the parts and the building blocks; nothing saves
   differently yet.
2. US1: summaries in the new layout.
3. US2: answers in questions files, and the first layout gone.
4. US3: identity and lifetime, hardened.
5. US4: the commands.
6. Polish: the records, the stack, Obsidian.

The feature ships as one pull request, `feat: save answers and summaries to an Obsidian vault`,
once every phase is done.

---

## Notes

- `[P]` tasks touch different files, with no unfinished dependency.
- No task writes into the library, or calls a model, to save.
- No task prints `.env`, or the output of `docker compose config --environment`.
- `make up` empties the library, so T063 waits for the owner's go-ahead, and copies the originals
  out first (Principle II).
- Commit after each checkpoint, with conventional messages (`make commit`).

## Phase 8: Convergence

- [X] T067 In `tests/unit/test_vault_folder.py`, test two processes adding entries to one questions file at once, each under the vault's `lock()`, and check that every entry ends up in it whole, per T052 and research.md R11 (partial)
- [X] T068 Reword the `TZ` docstring of `VaultSettings.timezone` in `app/config/settings.py` and the `TZ` comment in `docker-compose.yml` as contracts/configuration.md gives it: the dates the vault's notes carry, not their names, per SC-010 (partial)

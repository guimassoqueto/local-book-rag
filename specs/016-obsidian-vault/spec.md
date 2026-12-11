# Feature Specification: Save answers and summaries to an Obsidian vault

**Feature Branch**: `feat/obsidian-vault`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "Save Chat answers and chapter summaries into an Obsidian vault on the
owner's machine, where they outlast `make up` and open in the free Obsidian app, with no plugin
needed. Where: the vault is a host folder named by OBSIDIAN_VAULT in .env, mounted into the app
container. Only the vault export writes into it, and nothing in the library reads from it or
depends on it. Principle II forbids host folders, so the constitution is amended first, through
/speckit-constitution in a pull request of its own. With OBSIDIAN_VAULT unset, the app works as it
does today. When: nothing is written until the owner asks. With the vault set, the final answer's
download button in Chat and the final summary's in Summarization become "Save to vault". A panel
member's answer or summary keeps its download. `book-rag ask` and `book-rag summarize` get a
`--vault` flag that calls the same service method (Principle IV). The vault is written on export
only, not when a book is indexed, which keeps the library's lifecycle and journal out of it. A
book's folder appears with its first saved note. Layout: the vault holds one folder per book, named
after its title, and inside it one folder per chapter, named by its number and title. Summaries:
one note per chapter and summary type. A new summary of the same book, chapter and type replaces
the old note, along with any edits made to it in Obsidian, while summaries of the other types stay.
The new note is written to a temporary file and renamed, so Obsidian never sees half a note.
Answers: each is a note of its own and is never replaced. It goes in the chapter's folder when Chat
had that chapter selected, or when all its citations point to that chapter. When it cites several
chapters of one book, it goes in that book's Questions folder, with a link to each cited chapter.
When it cites several books, it goes in a Questions folder at the top of the vault. Notes: plain
Markdown that the free Obsidian reads as is. Frontmatter properties hold the book, the chapter, the
summary type, the language, the model, the date and the book's checksum. Wikilinks connect answers
to their chapters. The numbered citations and references are kept as the downloads carry them today
(Principle VII). Identity and lifetime: a book is recognized by its checksum, not its ID, because
the ID changes when the library is emptied and the book is added again. So the same book finds its
own folder again, and two books with the same title get separate folders. The app never deletes
anything in the vault: removing a book, reset-everything and reindex-all leave it as it is. The
only file it ever overwrites is a summary note, when a new summary of the same chapter and type
replaces it. Bead: iss-xss."

## Context

Answers and summaries don't last today. The app keeps everything inside its containers
(Principle II), and `make up` recreates the app container, emptying the library, after any change
to the code or to `config/`. The Summarization tab's "Download the summary"
(`specs/011-summary-download`) puts one summary at a time on the owner's machine, as a loose file.
The Chat tab offers "Download the answer" only with the ensemble on (`specs/013-llm-ensemble`), and
a single model's answer can't be kept at all, except by copying it from the page.

The owner reads with the free Obsidian app, which opens a local folder as a vault: Markdown notes,
properties at the top of each note, links between notes, and a graph and backlinks built from those
links. A vault that collects what the owner chose to keep, by book and by chapter, linked to each
other, makes the answers and summaries something to come back to instead of a one-off.

Constitution 3.3.0 allows this. Principle II now permits one host folder, the vault named by
`OBSIDIAN_VAULT`, mounted only when it is set. Only the vault export writes into it, nothing in the
library reads it or depends on it, and the app deletes nothing in it. The one file the app may
overwrite is a summary note, when the owner saves a newer summary of the same book, chapter and
summary type. A note is written whole or not at all. Principle I adds the vault to the places an
API key is never written.

What changes: with the vault set, the tabs save the final answer or summary into the vault instead
of downloading it, and the `ask` and `summarize` commands can do the same. Without it, the tabs
offer no save at all, only downloads, and the Chat tab offers "Download the answer" for every
answer a model wrote, a single model's included. What stays as it is: how answers and summaries are
made, their citations, the members' downloads, and `book-rag summarize --save`.

## Clarifications

### Session 2026-12-11

- Q: What happens when `OBSIDIAN_VAULT` is set to a path that doesn't exist or can't be written
  to? → A: The stack refuses to start, saying so (FR-002). Only an unset or empty setting means no
  vault: then no save is shown, and the tabs offer downloads only (FR-001).
- Q: Without a vault, should every Chat answer have a download, now offered only with the
  ensemble? → A: Yes: "Download the answer" under every answer a model wrote, a single model's
  included (FR-005).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Save a chapter's summary, replacing the last one of its type (Priority: P1)

The owner generates a standard summary of chapter 3 of a book in the Summarization tab, and clicks
"Save to vault". In Obsidian, the book's folder appears, with a folder for each of its chapters;
chapter 3's folder holds the standard summary. A week later they generate a better standard summary
of the same chapter, and save it: it takes the old one's place. A brief summary of chapter 3, saved
in between, is still there.

**Why this priority**: It is the half of the request with a rule of its own, replacement, and the
tab that already has a download to turn into a save.

**Independent Test**: With a vault set and a real book indexed, generate and save a standard
summary of a chapter, then a brief one, then another standard one. Compare the chapter's folder
after each save.

**Acceptance Scenarios**:

1. **Given** `OBSIDIAN_VAULT` set and no summary generated yet, **When** the owner looks under the
   summary, **Then** "Save to vault" shows where "Download the summary" was, and it is disabled.
2. **Given** a summary just generated, **When** the owner clicks "Save to vault", **Then** the tab
   says the note was saved and where, as a path inside the vault, and the button is disabled until
   the next summary.
3. **Given** the book's first save, **When** the owner opens the vault in Obsidian, **Then** it
   holds a folder named after the book, with a book note and one folder per chapter, each with its
   chapter note, and the summary note in its chapter's folder.
4. **Given** a standard summary of the chapter already in the vault, **When** the owner saves a new
   standard summary of the same chapter, **Then** the chapter's folder holds one standard summary
   note, with the new text, and the tab says it replaced the earlier one.
5. **Given** a brief summary and answer notes in the same chapter's folder, **When** a new standard
   summary is saved there, **Then** they are unchanged, byte for byte.
6. **Given** the ensemble wrote the summary, **When** the owner saves it, **Then** the final summary
   is saved, and each member's summary keeps its own "Download this summary".
7. **Given** `OBSIDIAN_VAULT` unset or empty, **When** the owner generates a summary, **Then** no
   "Save to vault" is shown anywhere in the tab, and "Download the summary" works as it does
   today.

---

### User Story 2 - Save an answer where its chapter is (Priority: P1)

The owner asks a question in the Chat tab about chapter 5 of a book and saves the answer: the note
goes into chapter 5's folder, next to its summaries. Then they ask about the whole book; the answer
cites chapters 2 and 7, and its note goes into the book's Questions folder, linked to both
chapters. A question asked of two books goes into the Questions folder at the top of the vault.

**Why this priority**: It is the other half of the request: questions kept beside the chapter they
are about.

**Independent Test**: With a vault set, save an answer asked with a chapter selected, one asked of
the whole book that cites one chapter, one that cites several chapters, one that cites two books,
and an abstention. Check where each note is and what each links to.

**Acceptance Scenarios**:

1. **Given** `OBSIDIAN_VAULT` set, **When** the Chat tab shows an answer that a model wrote, single
   model or ensemble, **Then** "Save to vault" under it is enabled. With the ensemble, it replaces
   "Download the answer".
2. **Given** a question asked with one book and one of its chapters selected, **When** the owner
   saves the answer, **Then** its note is in that chapter's folder.
3. **Given** a question asked without a chapter, whose citations all point to one chapter, **When**
   the owner saves it, **Then** its note is in that chapter's folder.
4. **Given** an answer citing several chapters of one book, **When** the owner saves it, **Then**
   its note is in that book's Questions folder, and links to each chapter it cites.
5. **Given** an answer citing passages from two books, **When** the owner saves it, **Then** its
   note is in the Questions folder at the top of the vault, and links to each book and chapter it
   cites.
6. **Given** the same question asked and saved twice, **When** the owner looks in the vault,
   **Then** there are two answer notes: an answer note is never replaced.
7. **Given** an answer saved, **When** the owner looks at the button, **Then** it is disabled until
   the next answer, so one answer makes one note.
8. **Given** nothing was retrieved, so no model wrote an answer, **When** the owner looks at the
   button, **Then** it is disabled, as the download is today.
9. **Given** `OBSIDIAN_VAULT` unset or empty, **When** a model's answer is shown, single model or
   ensemble, **Then** no "Save to vault" is shown, and "Download the answer" under it downloads the
   answer's Markdown file, the one the ensemble's download makes today.

---

### User Story 3 - The vault outlives the library (Priority: P2)

The owner changes the code, and `make up` empties the library. They add the same book again, which
gets a new ID, generate a summary of a chapter they had summarized before, and save it: it replaces
the old note in the book's existing folder. The other notes, the folder they renamed, and the notes
they wrote themselves inside the chapter notes are all still there.

**Why this priority**: The vault exists to outlast the container. Without this the notes would
scatter into new folders each time the library is rebuilt.

**Independent Test**: Save notes, record every file in the vault and its checksum, then run
`remove-book`, `reindex-all`, `reset-everything` and `make up`, and record them again. Add the same
book back, save a summary, and check which folder it went into.

**Acceptance Scenarios**:

1. **Given** a vault with notes, **When** the owner removes a book, reindexes, resets the library or
   recreates the container, **Then** every file in the vault is unchanged.
2. **Given** the library emptied and the same file added again under a new ID, **When** the owner
   saves a note of that book, **Then** it goes into the book's existing folder, and no new book
   folder appears.
3. **Given** the owner renamed the book's folder or moved it elsewhere in the vault, **When** they
   save a note of that book, **Then** it goes into that folder.
4. **Given** two different books with the same title, **When** a note of each is saved, **Then**
   each has its own folder.
5. **Given** the owner wrote their own text in a book note or a chapter note, **When** later notes
   of that book are saved, **Then** the book note and the chapter note are unchanged.

---

### User Story 4 - Save from the commands (Priority: P3)

The owner runs `book-rag summarize book_001 3 --type brief --vault` from a script, and the brief
summary lands in the vault as if saved from the tab. `book-rag ask "..." --book book_001 --vault`
does the same for an answer.

**Why this priority**: The commands and the tabs call the same services (Principle IV); a script
that summarizes every chapter is the quickest way to fill a book's folder.

**Independent Test**: With a vault set, run both commands with `--vault` on a real book and compare
their notes with the ones the tabs save for the same request. Run them again with `OBSIDIAN_VAULT`
unset.

**Acceptance Scenarios**:

1. **Given** `OBSIDIAN_VAULT` set, **When** `summarize --vault` or `ask --vault` finishes, **Then**
   the note is saved exactly as the tab would save it, and the command prints its path in the
   vault.
2. **Given** `OBSIDIAN_VAULT` unset, **When** a command is run with `--vault`, **Then** it stops
   before any model is called, saying the vault isn't set, with a non-zero status.
3. **Given** `summarize --vault --save`, **When** it finishes, **Then** the summary is both saved in
   the library, as `--save` does today, and in the vault.

### Edge Cases

- `OBSIDIAN_VAULT` names a folder that doesn't exist, or one the app can't write to: the stack
  doesn't start and says so, instead of creating an empty folder the owner can't write to, or
  silently falling back to downloads. Only an unset, empty or blank value means no vault.
- The vault becomes unwritable while the app runs, or the disk fills: the save fails, the tab or
  command says why, and no note is left half written.
- The owner edited a summary note in Obsidian: the next summary of the same chapter and type
  replaces it, edits included. The README says so, and says to write their own notes in the chapter
  note or a note of their own, which the app never changes.
- The owner deleted a book note: its folder is no longer recognized, and the next save of that book
  creates a new folder, whose name gets a suffix if the old folder still holds the name.
- Two book notes in the vault carry the same checksum, because the owner copied a folder: the save
  is refused, naming both notes, and nothing is written.
- A book is replaced with `replace-book`: the new file has a new checksum, so its notes go into a
  new folder, and the old book's folder stays as it was.
- A book removed between the answer and the click: the save is refused, saying the book is no
  longer in the library.
- The same file, processed again by changed ingestion code, has a chapter whose title changed: its
  chapter is found by its number, so its notes keep going into the folder named after the old
  title.
- A chapter without a title, or a title, a book title or a question made only of characters that
  file names or Obsidian links can't hold: the name falls back to the chapter's number, "Untitled"
  or "Question".
- A book titled "Questions": its folder doesn't share the name of the vault's Questions folder.
- A very long question or title: the note's name is cut to a length every file system takes, and
  two answers saved in the same minute to the same question still get different names.
- Two saves of the same chapter and type at once, from two browser tabs: the last to finish is the
  note left, whole.
- The answer is an abstention: it can be saved; its note says the books don't hold the answer, and
  it is filed by the filter, since it cites nothing (FR-014).

## Requirements *(mandatory)*

### Functional Requirements

#### The setting

- **FR-001**: `OBSIDIAN_VAULT` in `.env` MUST name the vault, a folder on the owner's machine. When
  it is set, the folder MUST be mounted into the app container and the tabs MUST offer "Save to
  vault". When it is unset, empty or blank, nothing MUST be mounted, no "Save to vault" MUST be
  shown in either tab, and the tabs MUST offer their downloads instead (FR-004, FR-005).
- **FR-002**: With `OBSIDIAN_VAULT` set, the app MUST check at startup that the vault exists and
  that it can write there, and stop with a message naming the problem otherwise. The stack MUST NOT
  create a missing vault folder. `doctor` MUST report the vault: set and writable, set and not
  writable, or not set.
- **FR-003**: The folders and notes the app writes MUST belong to the owner's user on the host, so
  that Obsidian and the owner can edit, move and delete them.

#### Saving

- **FR-004**: With the vault set, the Summarization tab MUST offer "Save to vault" in place of
  "Download the summary", disabled until a summary is generated, which saves the final summary the
  tab shows. Without the vault, it MUST offer "Download the summary", as today.
- **FR-005**: The Chat tab MUST offer one button under the final answer, with a single model and
  with the ensemble: "Save to vault" with the vault set, "Download the answer" without it. The
  download MUST give the answer's Markdown file that the ensemble's download gives today. Either
  button MUST be disabled until a model's answer is shown, and stay disabled when no model wrote
  one because nothing was retrieved.
- **FR-006**: A panel member's answer and summary MUST keep their downloads.
- **FR-007**: After a save, the tab MUST say where the note went, as a path inside the vault, and
  whether a summary note was replaced. The button MUST stay disabled until the next answer or
  summary.
- **FR-008**: The app MUST write into the vault only when the owner saves, from a tab or a
  command. Asking, summarizing, adding, removing, replacing and reindexing books, and resetting the
  library MUST write nothing there.

#### Layout

- **FR-009**: Each book MUST have one folder, named after its title. It MUST hold a book note
  (title, author, language, checksum) and one folder per chapter, named by the chapter's number,
  padded so that they sort in order, and its title. Each chapter's folder MUST hold a chapter note
  (book, number, title).
- **FR-010**: The book's folder, its book note, and every chapter's folder and chapter note MUST be
  created at the book's first save. A book note or chapter note that is missing MUST be created
  again at the next save of that book. One that exists MUST never be changed.
- **FR-011**: A summary note MUST be in its chapter's folder, named after the chapter and the
  summary type. Each chapter MUST have at most one summary note per summary type.
- **FR-012**: Saving a summary MUST replace the summary note of the same book, chapter and summary
  type, whatever its language or model, and MUST leave every other note unchanged.
- **FR-013**: Each saved answer MUST be a new note, named by the date and time of the save and the
  question's first words. An answer note MUST never be replaced, and two saves MUST never get the
  same name.
- **FR-014**: An answer note MUST be filed as follows, the first rule that applies deciding:
  1. The request named one book and one of its chapters: that chapter's folder.
  2. All its citations point to one chapter: that chapter's folder.
  3. All its citations point to one book: that book's Questions folder.
  4. Its citations point to several books: the Questions folder at the top of the vault.
  5. It cites nothing, as an abstention or an answer without citations: its book's Questions
     folder when the request named one book, otherwise the Questions folder at the top of the
     vault.
- **FR-015**: The Questions folder at the top of the vault MUST NOT be mistaken for a book's folder,
  whatever a book is titled.

#### The notes

- **FR-016**: A summary note MUST hold what a downloaded summary holds today: the title naming the
  book and the chapter, the type line, the summary with its numbered citations and references
  section, and the closing note naming the model, or the ensemble's members and synthesizer. Its
  properties MUST give the kind of note, links to the book note and the chapter note, the summary
  type, the language asked for, the models, the date and time it was saved, and the number of
  statements left uncited.
- **FR-017**: An answer note MUST hold what a downloaded answer holds today: the question as its
  title, the answer with its numbered citations, the sources they point to, and the closing note
  naming the model, or the ensemble's members and synthesizer. Its properties MUST give the kind of
  note, the question, links to each book and chapter it cites, the models, the language asked for,
  the date and time it was saved, and whether it is an abstention.
- **FR-018**: Notes MUST be plain Markdown with Obsidian properties and Obsidian's own links, read
  by the free Obsidian app without community plugins. Every link the app writes MUST point to a
  note the app wrote.
- **FR-019**: A note MUST never hold an API key or any other setting's secret value.

#### Finding a book again

- **FR-020**: A book's folder MUST be found by the checksum in its book note, anywhere in the vault,
  not by its name or the book's ID. The same file added again after the library was emptied MUST
  save into its existing folder, even one the owner renamed or moved. Inside it, a chapter's folder
  MUST be found by its chapter note's number, and a summary note by its chapter and summary type.
- **FR-021**: Books with the same title and different checksums MUST get separate folders, the
  later one's name followed by a suffix that tells them apart.
- **FR-022**: When two book notes carry the same checksum, a save of that book MUST be refused,
  naming both notes, and write nothing.

#### Safety

- **FR-023**: Every note MUST be written whole or not at all: a crash, a full disk or a refused
  write MUST leave the old note or the new one, never part of one.
- **FR-024**: The app MUST delete nothing in the vault. The only file it overwrites is the summary
  note of FR-012.
- **FR-025**: Every folder and note MUST be written inside the vault: names made from titles and
  questions MUST NOT lead outside it, MUST NOT hold characters that file systems or Obsidian links
  refuse, and MUST be short enough for every file system.
- **FR-026**: A save that fails MUST say why, in the tab or the command, and leave the vault as it
  was, apart from whole notes that save had already created, such as a book's chapter notes. A
  save of an answer or summary whose book has left the library since MUST be refused, saying so.

#### The commands

- **FR-027**: `book-rag ask` and `book-rag summarize` MUST take `--vault`, which saves the final
  answer or summary as the tab's button does and prints the note's path in the vault. Without
  `OBSIDIAN_VAULT`, a command given `--vault` MUST stop before any model is called, saying the vault
  isn't set, with a non-zero status. `summarize --vault --save` MUST do both.

#### Services and records

- **FR-028**: Saving MUST be a service operation, which the tabs and the commands call. Neither MAY
  hold any rule of naming, filing or replacing notes (Principle IV).
- **FR-029**: The save MUST NOT be offered through the tabs' HTTP API: a script saves through the
  commands.
- **FR-030**: `README.md` MUST describe `OBSIDIAN_VAULT`, the vault's layout, the tabs' buttons
  with and without it, the commands' `--vault`, and that a saved summary replaces the earlier one
  of its type, edits included. `docs/decisions.md` MUST record the vault as a departure from
  "Nothing is kept in a volume", and why: saves on request, replacement by chapter and type,
  filing by citations, identity by checksum, and nothing deleted. It MUST also record why a single
  model's answer gained a download.

### Key Entities

- **Vault**: the host folder `OBSIDIAN_VAULT` names. It may hold the owner's own notes, which the
  app ignores.
- **Book folder and book note**: one per book, found by the checksum in the book note's properties.
  The book note also gives the title, the author and the language.
- **Chapter folder and chapter note**: one per chapter of a book, found by the number in the
  chapter note's properties. The owner may write in the chapter note; the app never changes it.
- **Summary note**: one per chapter and summary type, replaced by the next summary of that type.
- **Answer note**: one per save, never replaced, in a chapter's folder or a Questions folder.
- **Questions folders**: one in each book's folder, for answers citing several of its chapters, and
  one at the top of the vault, for answers citing several books.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Saving a generated answer or summary takes one click or one flag, and the note is in
  the vault within 2 seconds, with no model called.
- **SC-002**: After three saves of standard summaries of the same chapter, the chapter's folder
  holds exactly one standard summary note, with the third one's text. Every other note in the vault
  is byte for byte as before.
- **SC-003**: N answers saved make N answer notes, in the folder FR-014 gives for each, in every one
  of its five cases.
- **SC-004**: After `remove-book`, `reindex-all`, `reset-everything` and a recreated app container,
  the vault holds the same files, with the same checksums, as before.
- **SC-005**: After the library is emptied and the same book is added again, its next save goes
  into its existing folder: no book folder is added.
- **SC-006**: Opened in the free Obsidian app with no community plugin, every link the app wrote
  resolves, and every note's properties show.
- **SC-007**: With `OBSIDIAN_VAULT` unset or empty, neither tab shows "Save to vault", every
  answer a model wrote and every summary can be downloaded, and the commands behave as before.
  The existing tests pass, except those that assert a single model's answer has no download.
- **SC-008**: Every citation number in a saved note points to an entry of its sources or references
  section, as in the tab.
- **SC-009**: Book titles, chapter titles and questions holding `..`, `/`, `\`, `:`, `#`, `|`, `[`,
  `]` and over 300 characters produce notes inside the vault, with names every file system takes.

## Assumptions

- One owner, one vault, read with the free Obsidian app. Nothing depends on Obsidian Sync,
  Obsidian Publish or a community plugin.
- The app writes into the vault whether or not Obsidian is open, and Obsidian picks the changes up
  as it does any file written outside it.
- A summary replaces the earlier one of its chapter and type whatever the language it was written
  in, as constitution 3.3.0 words the rule: by book, chapter and summary type.
- Dates and times in names and properties are in the app container's time zone, which the owner
  can set. The properties use Obsidian's date-time format, which carries no offset (plan,
  research.md R6).
- The chapter skeleton (every chapter's folder and note at a book's first save) gives Obsidian a
  complete map of the book from the start, and keeps every link resolvable, at the cost of empty
  chapter folders until something is saved in them.
- `book-rag summarize --save` and the summaries kept in `data/summaries/` stay as they are, and are
  independent of the vault.
- The feature changes no prompt, no parser of model output, no judge, no metric and no ingestion
  (Principles V and VI): it is checked on the running stack with a real book, not by a benchmark.
  It touches neither the library's lifecycle nor its journal, the index fingerprint, prompts,
  citation parsing, a judge or a metric, so `AGENTS.md` asks for no clarify, checklist or analyze
  step.

## Results of the implementation, 2026-12-11

- **Unit tests and lint** (T032): `make lint-check` passed, and `make test` ran 2,027 tests, 142
  more than on `main`'s code (1,885), all passing.
- **The stack, with a vault** (T033, quickstart.md §§ 2 to 7), at the owner's go-ahead:
  - The library was empty, so there were no originals to copy out. The checks ran on `on-liberty`
    (9 chapters, 0 to 8) and `quincas-borba` (202 chapters), from `benchmarks/books`.
  - `.env` gained `OBSIDIAN_VAULT=/home/guilherme/Obsidian/Books` and `TZ=America/Sao_Paulo`,
    appended since neither key was there, and later changed with `sed` on the key's line. The file
    was never printed.
  - `doctor`'s `vault` row read as contracts/configuration.md gives it, and the vault was still
    empty after startup (FR-008).
- **Summaries** (§§ 3 and 6), through `summarize --vault`:
  - The first save made the book's folder and note, and a folder and note for each of the 9
    chapters, `00 Front matter` to `08 CHAPTER V. APPLICATIONS`, before the summary note.
  - A brief summary of the same chapter went beside the standard one.
  - A standard summary in Portuguese replaced the standard note ("Replaced the standard summary
    …"), whatever its language. The brief note's checksum didn't change (SC-002).
- **Answers** (§§ 4 and 6), through `ask --vault`, one for each filing rule:
  - asked of chapter 2: its folder;
  - asked of the book, answered from chapter 6: that chapter's folder;
  - spanning chapters: `on-liberty/Questions`;
  - spanning both books: the vault's `Questions`, linking both books and one chapter of each;
  - an abstention: `on-liberty/Questions`, with `abstained: true` and `chapters: []`.
  - The same question asked twice in one minute gave a second note named with ` (2)`.
- **The tabs, in headless Chrome:**
  - The owner's tabs open on the ensemble. The script moved each to `gpt-oss:20b` first, and would
    have stopped had the Model box shown anything else, so no cloud model was called.
  - The Summarization tab saved a brief summary of chapter 3, and the Chat tab an answer.
  - Neither offered its own download. Each status line named the note's path, and each button was
    disabled after its save.
  - The notes from the tabs have the same properties as the commands'.
- **The vault outlives the library** (§ 5, SC-004 and SC-005):
  - The vault's 220 files kept their checksums through `remove-book`, `reindex-all`,
    `reset-everything` and `make up`, and again through the three `make up` runs of § 7.
  - With the book's folder renamed `Mill - On Liberty` and the book added to the emptied library
    again, a standard summary replaced the note in the renamed folder, and no new folder appeared.
  - After another `make up` had emptied the library, the book added again found its folder.
- **Without a vault, and with a bad one** (§ 7):
  - With `OBSIDIAN_VAULT` empty, nothing was mounted, and `doctor` said the tabs offer downloads.
    The page had "Download the answer" and "Download the summary", and no "Save to vault".
  - `ask --vault` stopped before any model call with `error: The vault isn't set: …`, and status 1.
  - A missing folder stopped `make up` with status 2 and Compose's
    `bind source path does not exist`. The previous app container, without the vault, kept
    running: Compose fails before it replaces it.
  - The unwritable folder was one of the owner's with its write bits removed, since a root-owned
    one needs `sudo`. The app didn't become healthy, `make up` exited with status 2, and the log
    gave the refusal naming uid 1000.
  - `OBSIDIAN_VAULT` was set back to the vault, as the owner chose, and `make up` ran again.
- **The vault's notes**, read back by a script:
  - The vault ended with 2 book notes, 211 chapter notes, 3 summaries and 8 answers. Every link
    resolves to a note, and no temporary file was left.
  - SC-008 holds for every resolved citation. It fails for one number a model invented.
    `gpt-oss:20b` ended a Chat answer with `[1][6]`, and passage 6 doesn't exist. The tab warned
    "The model cited sources that don't exist: 6.", but the note has `[6]` with no entry and no
    warning.
  - The note's body is the download's text, and the download never carried that warning
    (`answer_file`, unchanged here). Recorded as bead iss-xjp, "Answer files drop the
    invented-citation warning".
- **Integration tests** (T035): 26 passed, `test_no_endpoint_saves_to_the_vault` included, and 59
  skipped: the cloud cases, whose settings weren't exported in the shell.
- **In Obsidian** (T034): left to the owner, quickstart.md § 8.
- **Departures from the plan:**
  - The frontmatter is written by the app, not by `yaml.safe_dump`. PyYAML writes a date-time with
    a space, and quotes the `T` form as text, where Obsidian expects `2026-12-11T22:14:05`.
    research.md expected PyYAML.
  - `save_answer` also takes the language asked for, which the `language` property needs, and the
    Chat tab keeps it with the answer and its filters.
  - An ensemble that fell back to the local model alone records `models: [<local model>]` and no
    synthesizer. data-model.md made the local model its synthesizer, which it wasn't: nothing was
    synthesized.
  - Two refusals were added, both writing nothing:
    - two notes of one chapter in a book's folder, named in the message, like two book notes;
    - no free name left after ` (99)`.
  - A summary's refusal in the commands says "no model wrote a summary", as an answer's does.
  - `NothingToSaveError`, a `VaultError`, is what the commands catch to say that nothing was saved.
    Their other refusals keep their messages.
  - `docker-compose.vault.yml`'s source line is quoted. Compose refused the unquoted
    `${OBSIDIAN_VAULT:?…: …}` as YAML, and contracts/configuration.md was corrected to match.
  - Names are also cut to 240 bytes, past the 100 characters: a title in a script of several bytes
    a character would otherwise exceed some file systems' 255.
  - A chapter note whose name is already taken by a note of the owner's leads to one more scan, in
    case another save just made it, and then to a suffixed name.
- **Convergence** (T037 to T039), from the first `/speckit-converge`:
  - **T037:** a note longer than the 16 KiB a scan reads was skipped when the cut fell inside a
    multi-byte character. A long Portuguese summary would have gained a second note of its type, and
    a long book note a second folder. The scan now drops only that character's first bytes, and still
    ignores a note with bytes that aren't UTF-8 anywhere else.
  - **T038:** an answer's file, and so its vault note, now carries the line the tab shows when the
    model cited a number that matches no passage: `⚠️ The model cited sources that don't exist: 6.`
    One function writes it for the tab, the download and the note. SC-008 then holds: every number
    in a note has its source or is named as having none. This fixes bead iss-xjp.
  - **T039:** a summary saved by another process between a save's scan and its write, such as
    `summarize --vault` beside the tab, is found by a second scan and replaced. Before, it led to a
    second note of its type.
  - `make lint-check` passed, and `make test` ran 2,039 tests, 12 of them new, all passing. The
    stack wasn't run again for these: none touches a prompt, a parser of model output or ingestion.

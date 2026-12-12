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
links. A vault that collects what the owner chose to keep, by book, with each chapter's summary and
every question asked about the book, makes them something to come back to instead of a one-off.

Constitution 3.4.0 allows this. Principle II permits one host folder, the vault named by
`OBSIDIAN_VAULT`, mounted only when it is set. Only the vault export writes into it, nothing in the
library reads it or depends on it, and the app deletes nothing in it. It changes a file there in
two ways only: a summary note is replaced by a newer summary of the same book and chapter, whatever
its type, and a questions file takes each new answer at its end, keeping everything it held. A note
is written whole or not at all. Principle I adds the vault to the places an API key is never
written.

What changes: with the vault set, the tabs save the final answer or summary into the vault instead
of downloading it, and the `ask` and `summarize` commands can do the same. Without it, the tabs
offer no save at all, only downloads, and the Chat tab offers "Download the answer" for every
answer a model wrote, a single model's included. What stays as it is: how answers and summaries are
made, their citations, the members' downloads, and `book-rag summarize --save`.

A first implementation laid the vault out by chapter: at a book's first save, a folder and a note
for every chapter, then a note for each summary type and one for each answer, named by its date.
Read in Obsidian, a chapter's summary was hard to find among them, and a book's answers were
scattered across its chapters' folders. The owner chose the layout this spec now describes
(Clarifications): a book's folder holds its card, a Summaries folder with one summary per chapter,
and one file with every question asked about the book.

## Clarifications

### Session 2026-12-11

- Q: What happens when `OBSIDIAN_VAULT` is set to a path that doesn't exist or can't be written
  to? → A: The stack refuses to start, saying so (FR-002). Only an unset or empty setting means no
  vault: then no save is shown, and the tabs offer downloads only (FR-001).
- Q: Without a vault, should every Chat answer have a download, now offered only with the
  ensemble? → A: Yes: "Download the answer" under every answer a model wrote, a single model's
  included (FR-005).
- Q: How should a book's folder be laid out, so that its summaries come first and its answers
  second? → A: The book's card, a Summaries folder with one note per chapter summarized, and one
  "Questions and answers" file. No chapter folders or chapter notes, and nothing for a chapter
  until its summary is saved (FR-009, FR-010, FR-011).
- Q: How many summaries does a chapter keep? → A: One: a newer summary of the chapter replaces it,
  whatever its type (FR-012).
- Q: Where do answers go? → A: Every answer about one book is added at the end of that book's
  questions file, whatever chapter it was asked of. Answers spanning several books, or asked of the
  whole library and citing none, go into a questions file at the top of the vault (FR-013,
  FR-014).
- Q: When a question is asked of two or more books, but its answer cites passages from only one of
  them, which questions file does it go into? → A: The one at the top of the vault: when several
  books were asked of, filing follows what was asked (FR-014).
- Q: In which language are the vault's folder and file names, and do they carry dates? → A:
  English, and no name holds a date (FR-009, SC-010).
- Q: What closes each answer in a questions file? → A: The download's line naming the models,
  followed by the date and time it was saved (FR-017).
- Q: Does each book keep its card? → A: Yes: title, author, language and checksum, never changed
  by the app, with no chapter list (FR-009, FR-010).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Save a chapter's summary, replacing the last one (Priority: P1)

The owner generates a standard summary of chapter 3 of a book in the Summarization tab, and clicks
"Save to vault". In Obsidian, the book's folder appears, holding the book's card and a Summaries
folder with chapter 3's summary. A week later they generate a comprehensive summary of the same
chapter, and save it: it takes the old one's place. Chapter 5's summary, saved in between, is still
there.

**Why this priority**: It is the half of the request with a rule of its own, replacement, and the
tab that already has a download to turn into a save. The summary is what the owner reads first.

**Independent Test**: With a vault set and a real book indexed, generate and save a standard summary
of a chapter, then one of another chapter, then a comprehensive one of the first chapter. Compare
the book's folder after each save.

**Acceptance Scenarios**:

1. **Given** `OBSIDIAN_VAULT` set and no summary generated yet, **When** the owner looks under the
   summary, **Then** "Save to vault" shows where "Download the summary" was, and it is disabled.
2. **Given** a summary just generated, **When** the owner clicks "Save to vault", **Then** the tab
   says the note was saved and where, as a path inside the vault, and the button is disabled until
   the next summary.
3. **Given** the book's first save, **When** the owner opens the vault in Obsidian, **Then** it
   holds a folder named after the book, with the book's card and a Summaries folder holding the
   summary, and nothing for the chapters not summarized.
4. **Given** a summary of the chapter already in the vault, **When** the owner saves a new summary
   of the same chapter, of any type, **Then** Summaries holds one note for that chapter, with the
   new text, and the tab says it replaced the earlier one.
5. **Given** other chapters' summaries and the book's questions file, **When** a new summary of the
   chapter is saved, **Then** they are unchanged, byte for byte.
6. **Given** the ensemble wrote the summary, **When** the owner saves it, **Then** the final summary
   is saved, and each member's summary keeps its own "Download this summary".
7. **Given** `OBSIDIAN_VAULT` unset or empty, **When** the owner generates a summary, **Then** no
   "Save to vault" is shown anywhere in the tab, and "Download the summary" works as it does
   today.

---

### User Story 2 - Keep every answer about a book in one file (Priority: P1)

The owner asks a question in the Chat tab about chapter 5 of a book and saves the answer: it is
added at the end of the book's "Questions and answers" file, under a line saying it was asked of
chapter 5, linked to that chapter's summary. Then they ask about the whole book and save that answer
too: it follows the first in the same file. A question asked of two books goes into the
"Questions and answers" file at the top of the vault.

**Why this priority**: It is the other half of the request: the questions kept together, one
running record per book, beside its summaries.

**Independent Test**: With a vault set, save an answer asked of a chapter, one asked of the whole
book, one asked of two books, one asked of the whole library that cites one book, and an
abstention. Check which file each went into, in what order, and what each entry says it was asked
of.

**Acceptance Scenarios**:

1. **Given** `OBSIDIAN_VAULT` set, **When** the Chat tab shows an answer that a model wrote, single
   model or ensemble, **Then** "Save to vault" under it is enabled. With the ensemble, it replaces
   "Download the answer".
2. **Given** a question asked of one book, or of one of its chapters, **When** the owner saves the
   answer, **Then** it is added at the end of that book's questions file, under a line naming the
   chapter, linked to its summary when one is in the vault, or saying it was asked of the whole
   book.
3. **Given** a question asked of two or more books, **When** the owner saves the answer, **Then** it
   is added to the questions file at the top of the vault, linking each book's card, even when it
   cites only one of them.
4. **Given** a question asked of the whole library, **When** the owner saves the answer, **Then** it
   goes into the questions file of the one book it cites, or into the vault's when it cites several
   books or none.
5. **Given** a questions file the owner has written in, **When** another answer is saved to it,
   **Then** the answer is added at its end, and everything above it is unchanged, the owner's text
   included.
6. **Given** the same question asked and saved twice, **When** the owner opens the file, **Then** it
   holds two entries.
7. **Given** an answer saved, **When** the owner looks at the button, **Then** it is disabled until
   the next answer, so one answer makes one entry.
8. **Given** nothing was retrieved, so no model wrote an answer, **When** the owner looks at the
   button, **Then** it is disabled, as the download is today.
9. **Given** `OBSIDIAN_VAULT` unset or empty, **When** a model's answer is shown, single model or
   ensemble, **Then** no "Save to vault" is shown, and "Download the answer" under it downloads the
   answer's Markdown file, the one the ensemble's download makes today.

---

### User Story 3 - The vault outlives the library (Priority: P2)

The owner changes the code, and `make up` empties the library. They add the same book again, which
gets a new ID, generate a summary of a chapter they had summarized before, and save it: it replaces
the old note in the book's existing folder. Their next answer about the book joins the same
questions file. The other notes, the folder they renamed, and what they wrote in the book's card and
in the questions file are all still there.

**Why this priority**: The vault exists to outlast the container. Without this the notes would
scatter into new folders each time the library is rebuilt.

**Independent Test**: Save notes, record every file in the vault and its checksum, then run
`remove-book`, `reindex-all`, `reset-everything` and `make up`, and record them again. Add the same
book back, save a summary and an answer, and check which folder and file they went into.

**Acceptance Scenarios**:

1. **Given** a vault with notes, **When** the owner removes a book, reindexes, resets the library or
   recreates the container, **Then** every file in the vault is unchanged.
2. **Given** the library emptied and the same file added again under a new ID, **When** the owner
   saves a summary or an answer of that book, **Then** it goes into the book's existing folder and
   questions file, and no new book folder appears.
3. **Given** the owner renamed the book's folder or moved it elsewhere in the vault, or renamed one
   of its summaries or its questions file, **When** they save a note of that book, **Then** it goes
   into that folder, replacing the renamed summary or adding to the renamed questions file.
4. **Given** two different books with the same title, **When** a note of each is saved, **Then**
   each has its own folder.
5. **Given** the owner wrote their own text in a book's card, **When** later notes of that book are
   saved, **Then** the card is unchanged.

---

### User Story 4 - Save from the commands (Priority: P3)

The owner runs `book-rag summarize book_001 3 --type brief --vault` from a script, and the brief
summary lands in the vault as if saved from the tab. `book-rag ask "..." --book book_001 --vault`
does the same for an answer.

**Why this priority**: The commands and the tabs call the same services (Principle IV); a script
that summarizes every chapter is the quickest way to fill a book's folder.

**Independent Test**: With a vault set, run both commands with `--vault` on a real book and compare
the summary note and the questions file's entry with what the tabs save for the same request. Run
them again with `OBSIDIAN_VAULT` unset.

**Acceptance Scenarios**:

1. **Given** `OBSIDIAN_VAULT` set, **When** `summarize --vault` or `ask --vault` finishes, **Then**
   the summary note, or the answer's entry in its questions file, is saved exactly as the tab would
   save it, and the command prints the note's path in the vault.
2. **Given** `OBSIDIAN_VAULT` unset, **When** a command is run with `--vault`, **Then** it stops
   before any model is called, saying the vault isn't set, with a non-zero status.
3. **Given** `summarize --vault --save`, **When** it finishes, **Then** the summary is both saved in
   the library, as `--save` does today, and in the vault.

### Edge Cases

- `OBSIDIAN_VAULT` names a folder that doesn't exist, or one the app can't write to: the stack
  doesn't start and says so, instead of creating an empty folder the owner can't write to, or
  silently falling back to downloads. Only an unset, empty or blank value means no vault.
- The vault becomes unwritable while the app runs, or the disk fills: the save fails, the tab or
  command says why, and no note is left half written. A questions file keeps what it held.
- The owner edited a summary note in Obsidian: the next summary of the same chapter replaces it,
  edits included. The README says so, and says to write their own notes in the book's card, in the
  questions file or in a note of their own, which a summary never replaces.
- The owner is writing in a questions file in Obsidian when an answer is saved to it: the answer is
  added to the file as it is on disk at that moment, so what Obsidian has saved of the owner's text
  stays.
- The owner deleted a book's card: its folder is no longer recognized, and the next save of that
  book creates a new folder, whose name gets a suffix if the old folder still holds the name.
- The owner deleted a questions file: the next answer filed there starts a new one.
- Two book cards in the vault carry the same checksum, because the owner copied a folder, or a
  book's folder holds two summaries of one chapter or two questions files: the save is refused,
  naming both notes, and nothing is written.
- A book is replaced with `replace-book`: the new file has a new checksum, so its notes go into a
  new folder, and the old book's folder stays as it was.
- A book removed between the answer and the click: the save is refused, saying the book is no
  longer in the library.
- The same file, processed again by changed ingestion code, has a chapter whose title changed: its
  summary is found by the chapter's number, so the next summary replaces the note named after the
  old title.
- A chapter without a title, or a chapter or book title made only of characters that file names or
  Obsidian links can't hold: the name falls back to the chapter's number, or "Untitled".
- A very long title: the note's name is cut to a length every file system takes.
- Two saves of the same chapter's summary at once, from two browser tabs or a tab and a command:
  the last to finish is the note left, whole.
- Two answers saved to the same questions file at once: both end up in it, each whole.
- The answer is an abstention: it can be saved. Its entry says the books don't hold the answer, and
  it is filed by what it was asked of, since it cites nothing (FR-014).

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

- **FR-009**: Each book MUST have one folder, named after its title. It MUST hold the book's card
  (title, author, language, checksum), a Summaries folder, and a questions file named "Questions
  and answers". Folder and file names MUST be in English, and MUST NOT hold a date.
- **FR-010**: A book's folder and card MUST be created at the book's first save, of a summary or of
  an answer; its Summaries folder at its first summary, and its questions file at its first answer.
  The app MUST NOT create anything for a chapter before its summary is saved. A book's card that
  exists MUST never be changed.
- **FR-011**: A summary note MUST be in its book's Summaries folder, named by the chapter's number,
  padded so that the notes sort in order, and the chapter's title. Each chapter MUST have at most
  one summary note.
- **FR-012**: Saving a summary MUST replace the summary note of the same book and chapter, whatever
  its type, language or model, and MUST leave every other note unchanged.
- **FR-013**: Each saved answer MUST be added as a new entry at the end of a questions file.
  Everything the file held MUST stay as it was, the owner's text included, and an entry MUST never
  be changed once written. The entry MUST be added to the file as it is on disk when the answer is
  written, so that text saved there in the meantime, by Obsidian or by another save, stays.
- **FR-014**: An answer MUST be filed as follows, the first rule that applies deciding:
  1. The question was asked of one book, or of one of its chapters: that book's questions file.
  2. It was asked of two or more books: the questions file at the top of the vault, whatever it
     cites.
  3. It was asked of the whole library, and its citations all point to one book: that book's
     questions file.
  4. It was asked of the whole library, and cites several books or none: the questions file at the
     top of the vault.
- **FR-015**: A questions file MUST be found by its properties, not its name: a book's within its
  book's folder, the vault's outside every book's folder. One the owner renamed or moved there MUST
  still receive the answers filed to it, and a missing one MUST be started again at the next answer
  filed there.

#### The notes

- **FR-016**: A summary note MUST hold what a downloaded summary holds today: the title naming the
  book and the chapter, the type line, the summary with its numbered citations and references
  section, and the closing note naming the model, or the ensemble's members and synthesizer. Its
  properties MUST give the kind of note, a link to the book's card, the chapter's number and title,
  the summary type, the language asked for, the models, the date and time it was saved, and the
  number of statements left uncited.
- **FR-017**: Each entry in a questions file MUST hold what a downloaded answer holds today, with
  the question as its heading: the answer with its numbered citations, the sources they point to,
  any number that matches no passage, and the closing note naming the model, or the ensemble's
  members and synthesizer, followed by the date and time it was saved. A line under the heading
  MUST say what the question was asked of: a chapter, linked to its summary when one is in the
  vault; the whole book; the books asked of, each linked to its card; or the whole library. A
  questions file's properties MUST give the kind of note and, for a book's, a link to the book's
  card. An entry's models, language and abstention are part of its text, not properties.
- **FR-018**: Notes MUST be plain Markdown with Obsidian properties and Obsidian's own links, read
  by the free Obsidian app without community plugins. Every link the app writes MUST point to a
  note the app wrote: an entry links to a chapter's summary only when one is in the vault.
- **FR-019**: A note MUST never hold an API key or any other setting's secret value.

#### Finding a book again

- **FR-020**: A book's folder MUST be found by the checksum in its card, anywhere in the vault, not
  by its name or the book's ID. The same file added again after the library was emptied MUST save
  into its existing folder, even one the owner renamed or moved. Inside it, a chapter's summary MUST
  be found by its chapter's number, wherever in the book's folder the owner renamed or moved it, and
  its questions file as FR-015 says.
- **FR-021**: Books with the same title and different checksums MUST get separate folders, the
  later one's name followed by a suffix that tells them apart.
- **FR-022**: When two book cards carry the same checksum, or a book's folder holds two summaries
  of one chapter or two questions files, a save that would write there MUST be refused, naming both
  notes, and write nothing.

#### Safety

- **FR-023**: Every note MUST be written whole or not at all: a crash, a full disk or a refused
  write MUST leave the old note or the new one, never part of one. For a questions file, the old
  one is the file without the new entry.
- **FR-024**: The app MUST delete nothing in the vault. It MUST change a file there only by
  replacing the summary note of FR-012, or by adding an entry at the end of a questions file
  (FR-013).
- **FR-025**: Every folder and note MUST be written inside the vault: names made from titles MUST
  NOT lead outside it, MUST NOT hold characters that file systems or Obsidian links refuse, and MUST
  be short enough for every file system.
- **FR-026**: A save that fails MUST say why, in the tab or the command, and leave the vault as it
  was, apart from whole notes that save had already created, such as a book's card. A save of an
  answer or summary whose book has left the library since MUST be refused, saying so.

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
  with and without it, the commands' `--vault`, that a saved summary replaces the earlier one of
  its chapter, edits included, and that answers are added to a book's questions file.
  `docs/decisions.md` MUST record the vault as a departure from "Nothing is kept in a volume", and
  why: saves on request, one summary per chapter replaced whatever its type, one running questions
  file per book and one for the vault, filing by what was asked and cited, identity by checksum,
  and nothing deleted. It MUST also record why a single model's answer gained a download, and why
  the first layout, by chapter folder with a note per answer, was replaced.

### Key Entities

- **Vault**: the host folder `OBSIDIAN_VAULT` names. It may hold the owner's own notes, which the
  app ignores.
- **Book folder and book's card**: one per book, found by the checksum in the card's properties.
  The card also gives the title, the author and the language. The owner may write in it; the app
  never changes it.
- **Summaries folder and summary note**: one summary note per chapter summarized, in its book's
  Summaries folder, found by its chapter's number and replaced by the next summary of that chapter.
- **Questions file**: one in each book's folder, for the answers about that book, and one at the
  top of the vault, for answers asked of several books, or of the whole library citing several
  books or none. Found by its properties.
- **Entry**: one saved answer in a questions file: the question, what it was asked of, the answer,
  its sources and its closing line. Added at the file's end, and never changed afterwards.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Saving a generated answer or summary takes one click or one flag, and the note is in
  the vault within 2 seconds, with no model called.
- **SC-002**: After three saves of summaries of the same chapter, of different types, the book's
  Summaries folder holds exactly one note for that chapter, with the third one's text. Every other
  note in the vault is byte for byte as before.
- **SC-003**: N answers saved make N entries, each in the questions file FR-014 gives, in every one
  of its four cases, in the order they were saved, and each file's earlier content is unchanged,
  byte for byte.
- **SC-004**: After `remove-book`, `reindex-all`, `reset-everything` and a recreated app container,
  the vault holds the same files, with the same checksums, as before.
- **SC-005**: After the library is emptied and the same book is added again, its next save goes
  into its existing folder: no book folder is added.
- **SC-006**: Opened in the free Obsidian app with no community plugin, every link the app wrote
  resolves, and every note's properties show.
- **SC-007**: With `OBSIDIAN_VAULT` unset or empty, neither tab shows "Save to vault", every
  answer a model wrote and every summary can be downloaded, and the commands behave as before.
  The existing tests pass, except those that assert a single model's answer has no download.
- **SC-008**: Every citation number in a saved summary or entry points to an entry of its sources
  or references section, or is named as matching no passage, as in the tab.
- **SC-009**: Book titles and chapter titles holding `..`, `/`, `\`, `:`, `#`, `|`, `[`, `]` and
  over 300 characters produce notes inside the vault, with names every file system takes.
- **SC-010**: No file or folder name the app writes holds a date.

## Assumptions

- One owner, one vault, read with the free Obsidian app. Nothing depends on Obsidian Sync,
  Obsidian Publish or a community plugin.
- The app writes into the vault whether or not Obsidian is open, and Obsidian picks the changes up
  as it does any file written outside it. Obsidian saves what the owner types as they go, so a save
  that adds an entry to a questions file finds the owner's text on disk.
- A summary replaces the earlier one of its chapter whatever its type or language, as constitution
  3.4.0 words the rule: by book and chapter. The owner reads a chapter through one summary.
- Dates and times in entries and properties are in the app container's time zone, which the owner
  can set. The properties use Obsidian's date-time format, which carries no offset (plan,
  research.md R6).
- Nothing is created for a chapter before its summary is saved, so a book's folder holds only what
  the owner kept. The book's card lists no chapters: the app never changes it, and a list would go
  stale as summaries are saved.
- Names are in English whatever the book's language, as the app's interface is.
- An entry's models, language and abstention are text, not properties, since one note holds many
  answers: Obsidian can't filter answers by model. Each question is a heading, so the outline of a
  questions file lists them all.
- `book-rag summarize --save` and the summaries kept in `data/summaries/` stay as they are, and are
  independent of the vault.
- The feature changes no prompt, no parser of model output, no judge, no metric and no ingestion
  (Principles V and VI): it is checked on the running stack with a real book, not by a benchmark.
  It touches neither the library's lifecycle nor its journal, the index fingerprint, prompts,
  citation parsing, a judge or a metric, so `AGENTS.md` asks for no clarify, checklist or analyze
  step.

## Results of the implementation, 2026-12-11

These results are the first layout's, by chapter folder with a note per answer, which the
clarifications of 2026-12-11 replaced. What they show of writing notes whole, finding a book by its
checksum, the refusals, the tabs, the commands and the mount carries over to the new layout.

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

## Results of the revision, 2026-12-11

The layout this spec now describes, implemented by T040 to T062 on the first layout's code.

- **Unit tests and lint** (T062): `make lint-check` passed, and `make test` ran 2,098 tests, all
  passing, 59 more than after the first layout's convergence (2,039).
- **The stack, with the vault** (T063, quickstart.md §§ 2 to 6), at the owner's go-ahead:
  - The library held the owner's book, `book_001`, `02_a_era_das_revolucoes.md`. Its original was
    copied to `~/obsidian-vault-originals` first, its checksum the catalog's, and added back after
    each step that emptied the library. The second book was `on-liberty`, from `benchmarks/books`,
    removed again in § 5: the library ended as it began.
  - `.env` already held `OBSIDIAN_VAULT=/home/guilherme/Obsidian/Books` and
    `TZ=America/Sao_Paulo`. Nothing in it changed, and it was never printed. The vault held only
    `.obsidian`.
  - `make up` rebuilt the app. `doctor`'s `vault` row read as contracts/configuration.md gives it,
    and the vault was still empty after startup (FR-008).
  - The book has no title of its own, so its catalog title, its folder and its card are its file's
    name, `02_a_era_das_revolucoes`. Its chapter 2 is the title page, so the checks used chapters
    7, 9 and 10.
- **Summaries** (§§ 3 and 6):
  - The Summarization tab, in headless Chrome, moved to `gpt-oss:20b` first, saved a standard
    summary of chapter 9: `Saved to the vault: 02_a_era_das_revolucoes/Summaries/09 Capítulo 2 A
    revolução industrial.md`. It offered no download, and its button was disabled after the save.
  - The first save made the book's folder, its card, with no chapter list, and the summary, and
    nothing else (FR-010). Its properties are data-model.md's.
  - `summarize --vault` saved a standard summary of chapter 7. A brief one, with `--save`, then
    said `Replaced chapter 7's summary in the vault: …`, and was kept in the library too. The note
    now reads `summary-type: "brief"`. Chapter 9's note and the card kept their checksums
    (SC-002).
- **Answers** (§§ 4 and 6), one per filing case, all from the local model:

  | Asked of | File | `Asked of` line |
  | --- | --- | --- |
  | the book, chapter 9, from the Chat tab | the book's | chapter 9, linked to its summary |
  | the book, chapter 10, which has no summary | the book's | `chapter 10, Capítulo 3: A Revolução Francesa`, not linked |
  | the book, chapters 7 and 10 | the book's | chapter 7 linked, `and chapter 10, …` |
  | the book, chapter 7, `--language English` | the book's | linked, `, in English.` |
  | the book, no chapter, asked twice | the book's | `the whole book`, two entries |
  | the book, an abstention | the book's | `the whole book`, with no sources section |
  | both books | the vault's | each book's card |
  | the whole library, citing only `on-liberty` | `on-liberty`'s | `the whole library` |
  | the whole library, an abstention | the vault's | `the whole library` |
  | the whole library, `--chapter 7` | the vault's | `chapter 7 of the whole library` |

  - The Chat tab, too, offered no download, named the questions file in its status line, and
    disabled its button after the save.
  - A first whole-library question about Mill abstained, so it cited nothing and went to the
    vault's file (rule 4). A second, which only `on-liberty` answers, cited it alone and went to
    that book's file, made with it (rule 3).
  - Lines written in the middle and at the end of the book's questions file stayed byte for byte,
    and two `ask --vault` run at once both added their entries after them, each whole (FR-013).
    The two generations queued in Ollama, so the saves may not have overlapped. The unit tests
    hold the lock across processes.
- **The vault outlives the library** (§ 5):
  - The vault's 7 files kept their checksums through `remove-book`, `reindex-all`,
    `reset-everything` and `make up` (SC-004).
  - The book was added again, with the folder renamed `Hobsbawm - Revolutions`, its questions file
    `Perguntas.md`, and chapter 7's summary moved out of `Summaries`. A standard summary of chapter
    7 replaced the moved note where it was, an answer was added to `Perguntas.md`, and no folder
    appeared (SC-005).
  - With `Perguntas.md` moved to the vault's `.trash`, as Obsidian deletes a note, the next answer
    started a new `Questions and answers.md`. With a copy put back beside it, the save was refused,
    naming both, and wrote nothing. The copy was then removed, and the original is still in
    `.trash`.
- **The vault's notes**, read back by a script: 2 cards, 2 summaries, 3 questions files. Every cited
  number has its source line, no temporary file was left, and no name holds a date (SC-008,
  SC-010). The shell's `mv` of the book's folder had left two links on the old path, which
  Obsidian updates when it renames a folder itself: they were updated as Obsidian would, and
  every link resolves.
- **Not run:**
  - § 3's ensemble summary: its members are cloud models. Its note's properties are unit-tested.
  - § 7, without a vault and with a bad one. The revision didn't touch the settings, the mount or
    the startup check, and the first layout's results stand.
- **Integration tests** (T065): 20 passed, `test_no_endpoint_saves_to_the_vault` included, and 5
  skipped, because `bge-m3` isn't pulled. `test_cloud_generation.py` and `test_ensemble.py` were left
  out: every cloud case is a paid request, and the revision touches no prompt, parser or judge.
- **In Obsidian** (T064): the owner opened the vault in the free Obsidian app, as quickstart.md § 8
  asks, and everything worked as defined (SC-006).
- **Departures from the plan:**
  - The `Asked of` line for several chapters of one book writes each as one chapter is written,
    joined by `and`. contracts/vault.md's row had asked for both that and `chapters 2 and 5,
    <title>, <title>`. A chapter picked without a book, which only `--chapter` allows, reads
    `chapter 2 of the whole library`. The contract and research.md R13 were corrected to match.
  - The vault's lock made the rescans after another process's write needless. Three tests that ran
    a save inside a save would have waited on it forever. They gave way to two saves from two
    threads, and the rescans to the next free name (T048).
  - A questions file with a byte that isn't UTF-8 in its first 16 KiB reads as the owner's, under
    the scan's rule from T037. The next answer then starts `Questions and answers (2).md`, and
    nothing is lost. Bytes past that limit stay, and a test checks them.

# Research: Save answers and summaries to an Obsidian vault

Each decision below resolves a question the spec left to the plan. Sources: the code on `main` at
`217643d`, Obsidian's help (its source, `github.com/obsidianmd/obsidian-help`, pages "Properties",
"Internal links", "How Obsidian stores data" and "Manage notes"), Obsidian's forum on files changed
outside the app, and the running stack (Docker Compose v5.8.1).

Revised after the clarifications of 2026-12-11, which replaced the first layout, by chapter folder
with a note per answer, with a card, a `Summaries` folder and a questions file per book. R3 to R8
and R11 changed, and R12 to R14 are new. R1, R2, R9 and R10 hold as the first implementation built
and checked them.

## R1: The mount, only when the vault is set

**Decision**: a second Compose file, `docker-compose.vault.yml`, holds the vault's mount. It
bind-mounts `${OBSIDIAN_VAULT}` at `/app/vault`, with `bind.create_host_path: false`, and sets
`VAULT_DIR: /app/vault` for the app. `make up` includes it only when `OBSIDIAN_VAULT` holds more
than blanks, as `docker compose config --environment` resolves it from the shell and `.env`. The
source is written `${OBSIDIAN_VAULT:?…}`, so the file used without the setting stops with a
message.

**Rationale**:
- Compose can't drop one entry from a service's `volumes` by interpolation. A second file merged
  over the first is its own way of adding a mount.
- `create_host_path: false` makes Compose refuse a missing folder, where the short syntax would
  create an empty one, owned by root, that the app can't write to. That is the edge case the spec
  names (FR-002).
- `config --environment` resolves the value exactly as Compose does: `.env`'s quoting, and a shell
  variable taking precedence. A `grep` of `.env` would get both wrong. The Makefile only tests
  whether the line it extracts holds anything, and prints none of the output, which holds the keys
  too.
- `down`, `restart`, `logs` and `exec` need no change: they act on the containers that exist.

**Alternatives considered**:
- **`COMPOSE_FILE` in `.env`.** It works for a bare `docker compose up` too, but the owner would
  set two things to turn on one feature.
- **Always mounting, with a placeholder folder when unset.** Principle II mounts nothing unless the
  vault is set.
- **The browser writing into a folder it picked.** The owner chose a host folder before the
  amendment: it works in Firefox too, and for the commands.

## R2: The setting inside the app, and the startup check

**Decision**: `read_vault_settings(environ)` in `app/config/settings.py` reads `VAULT_DIR` and `TZ`
into a `VaultSettings`, apart from `Settings` and `EnvironmentSettings`, as
`read_ensemble_settings()` does. An unset, empty or blank `VAULT_DIR` means no vault.
`assemble()` builds `VaultService` from it. When the vault is set, it checks that the path is a
directory and that `os.access(path, W_OK | X_OK)` holds, and otherwise raises
`ConfigurationError`. The message names the path and the problem, and how to fix it: the owner and
mode on the host, or `APP_UID`. Benchmarks call `assemble()` without an environment, so they get no
vault.

`doctor` gets a `vault` row: `writable at /app/vault (OBSIDIAN_VAULT on the host)`, or `not set:
the tabs offer downloads`. A vault that can't be written to never reaches `doctor`, because startup
refuses it first, and `doctor` prints that refusal like every command does. That refusal is how
FR-002's "set and not writable" is reported.

**Rationale**: `os.access` honors the user, the group, the mode and a read-only mount (`EROFS`)
without writing anything. A probe file would be a write at startup, which FR-008 forbids. Keeping
the setting out of `Settings` keeps a benchmark's recorded configuration, and its hash, as they are.

**Alternatives considered**:
- **A probe file, written and removed at startup.** That writes, and deletes, in the vault outside
  a save.
- **A field in `EnvironmentSettings`.** It would be recorded wherever that is recorded.
- **Checking at the first save only.** A typo would then go unnoticed until something was lost.
  The owner chose to refuse at startup (spec, Clarifications).

## R3: Writing a note whole, and never deleting one

**Decision**: `VaultFolder` writes every note's bytes to a temporary file in the note's own folder,
named `.book-rag-<random>.tmp`, then `fsync`s it.
- **`replace(path, text)`**, for a summary note: `os.replace` onto the note, then `fsync` of the
  folder.
- **`append(path, text)`**, for a questions file: R12.
- **`create(path, text)`**, for every other note, and for a questions file's first version:
  `os.link` of the temporary file to the note's name, which fails with `FileExistsError` if the
  name is taken, then removal of the temporary file. When the file system refuses hard links
  (`EPERM`, `ENOTSUP` or `EXDEV`), it checks that the target doesn't exist, then `os.replace`s.
  That fallback is the only path with a window, between the check and the rename, and the vault's
  lock closes it (R12).

A failed write removes the temporary file it made, and nothing else.

**Rationale**:
- A rename within one folder is atomic on POSIX file systems, so Obsidian and a crash see the old
  note or the new one (FR-023).
- A hard link is the atomic way to create a name only if it's free, so a note the owner wrote,
  under the name the app would take, is never replaced.
- Obsidian hides dot-files, so it never shows the temporary file.
- Removing the app's own temporary file deletes no note, which is what Principle II protects.

**Alternatives considered**:
- **Writing in place.** A crash leaves half a note.
- **`O_EXCL` on the final name.** Atomic for the name, but the note is visible while it's written.
- **A temporary folder elsewhere.** A rename across file systems isn't atomic, and the bind mount
  is its own file system.

## R4: Finding the app's notes in the vault

**Decision**: each save scans the vault once with `os.walk`, skipping every folder whose name
starts with a dot (`.obsidian`, `.trash`, `.git`), and every folder and file that is a link. From
each `*.md` file it reads at most 16 KiB, and parses the frontmatter, between the opening and
closing `---`, with `yaml.safe_load`. It keeps the notes whose `book-rag` property is `book`,
`summary` or `questions`. A note without frontmatter, or with frontmatter that doesn't parse, is
ignored: it's the owner's.

A note belongs to the book whose folder is the nearest one above it holding a book card. So a
summary or a questions file moved anywhere inside its book's folder is still the book's, and a
book's folder moved inside another's keeps its notes apart. A questions file that belongs to no
book is the vault's.

**Rationale**:
- The owner may rename and move a book's folder, its summaries and its questions file (FR-015,
  FR-020), so names can't be trusted, and the properties can.
- Obsidian keeps its settings in `.obsidian`, and the deleted files it keeps in `.trash`, if the
  owner asks it to. A card sent to that trash must not count as the book's.
- A vault of several thousand notes reads in well under a second, which keeps SC-001's 2 seconds.
  On the stack, the first implementation scanned 224 notes in 33 ms.
- A questions file grows past 16 KiB, but its properties come first, and the head is all a scan
  reads.

**Alternatives considered**:
- **An index file of the app's notes in the vault.** It's another file that could fall out of
  step with what the owner moves and deletes, and Principle II keeps the vault to the owner's
  notes.
- **Finding by name.** A renamed folder or file would then be lost.

## R5: Properties and links in Obsidian's own formats

**Decision**:
- **Properties.** YAML frontmatter, written by `frontmatter()` rather than by `yaml.safe_dump`:
  text in double quotes, numbers and checkboxes plain, a list one item a line. A value read back by
  `yaml.safe_load` equals the one written.
- **Links.** Every link is a path from the vault's root, written `[[<path without .md>|<label>]]`.
  In a property it's a quoted string.
- **Date-times** are `YYYY-MM-DDTHH:MM:SS` (R6).
- **Property names**: `book-rag`, `title`, `author`, `language`, `checksum`, `book`, `chapter`,
  `chapter-title`, `summary-type`, `models`, `synthesizer`, `saved`, `statements`, `uncited`
  (data-model.md). None is one of Obsidian's own: `tags`, `aliases` or `cssclasses`.
- **A questions file has no per-answer property.** Its properties are written once, with the file,
  and never changed: an answer is added at the end (R12), so nothing above it can change, a
  property included. An entry's models, language and date are in its text (R13).

**Rationale**:
- Obsidian's help: "Internal links in text properties must be surrounded with quotes", and "When
  using internal links in list properties, surround them with quotes".
- "Folder paths start at the vault root and use forward slashes (`/`)". So a path link resolves
  even when two notes share a name, such as two books' `Questions and answers` or `01
  Introduction`.
- The help gives Date & time as `2020-08-21T10:30:00`, without an offset, so a value with one would
  show as text (R6).
- Quoting every text by hand keeps a title such as `yes`, `1984` or `null` a text: `safe_dump`
  quotes only what YAML would misread, and which is that is easy to get wrong.

**Alternatives considered**:
- **Links by name alone.** These are ambiguous once two books each have a `Questions and answers`.
- **Markdown links.** Obsidian takes them, but a path with spaces has to be percent-encoded, and the
  properties' link type is the wikilink.
- **A `saved` or `answers` property on the questions file, updated with each answer.** It would
  change the file above its end, which the constitution forbids.

## R6: The time in entries and properties

**Decision**: the `saved` property of a summary, and the date and time that close an entry, use the
local time of the app container, without an offset. Compose passes `TZ: ${TZ:-}` to the app.
`read_vault_settings()` refuses a `TZ` that names no zone in the container's `zoneinfo`; an empty
`TZ` is UTC. `devtools/.env.sample` suggests the owner's zone, such as `TZ=America/Sao_Paulo`. No
name carries a date (SC-010).

**Rationale**: an entry ends with the date and time it was saved. In UTC, an answer saved at 22:00
in São Paulo would carry the next day's date. The container's image has `tzdata`:
`/usr/share/zoneinfo` holds the zones. Logs, the catalog and benchmarks already write UTC
explicitly (`datetime.now(UTC)`), so `TZ` changes nothing else.

**Alternatives considered**:
- **UTC with a `Z`.** Obsidian wouldn't take it as a date-time, and an entry would carry UTC dates.
- **The browser's time.** The commands have no browser.
- **Mounting `/etc/localtime`.** That's a second host path, which Principle II doesn't allow.

## R7: Names that every file system and Obsidian take

**Decision**: `note_name(text, fallback)` builds every name made from a title:
1. Normalize to NFC.
2. Replace with a space every character that a file system or an Obsidian link refuses: `/ \ : * ?
   " < > |`, Obsidian's `# ^ [ ] %`, and control characters.
3. Collapse runs of spaces, and strip spaces and dots from both ends.
4. Fall back to `fallback` when nothing is left, and append ` _` to a Windows device name, such as
   `CON` or `NUL`.
5. Cut to `FILE_NAME_LIMIT`, 100 characters, and 240 bytes, at a word when one ends within the
   last 20 characters, with room kept for a collision suffix.

The names, all in English, none with a date:
- **Book folder and book card**: the book's title. A folder name that's taken at the vault's top
  gets ` (2)`, ` (3)` and on (FR-021).
- **Summaries folder**: `Summaries`, in the book's folder.
- **Summary note**: the chapter's number, zero-padded to the digits of the book's chapter count, at
  least two, then a space and the chapter's title. Fallback: the bare number.
- **Questions file**: `Questions and answers`, in the book's folder or at the vault's top.

A summary note or questions file whose name is taken by a note of the owner's gets ` (2)` and on.

**Rationale**:
- Obsidian's help: "A string which contains the following characters may not work as a link: `# |
  ^ : %% [[ ]]`." The rest is what Windows, macOS and Linux refuse, so a vault synced to another
  system still opens.
- The padded number sorts the summaries in the book's order in Obsidian's file list.
- Every path is built from cleaned parts and checked to resolve inside the vault (FR-025).

**Alternatives considered**:
- **`name_part()` from the downloads**, lowercase words joined by hyphens. Those names read badly
  as Obsidian titles, where the name is the note's title.
- **The summary's type in its name.** A chapter keeps one summary whatever its type, so the type
  would make the name change at each save of another type. It's a property instead.

## R8: Filing, replacing and finding a book again

**Decision**: `VaultService` holds the rules.
- **The book's folder**: the folder of the book card whose `checksum` is the book's, wherever it is
  in the vault. Two such cards refuse the save, naming both (FR-022). Without one, a new folder is
  made at the vault's top, and the card in it. Nothing else is made until it's needed: the
  `Summaries` folder at the first summary, the questions file at the first answer (FR-010).
- **Replacing a summary.** Among the book's notes (R4), the one with `book-rag: summary` and the
  chapter's number in `chapter` is replaced, whatever its type, its name or its place in the book's
  folder (FR-012). Two such notes refuse the save, naming both. Without one, a note is created in
  `Summaries`.
- **Filing an answer** follows FR-014's four rules, in order, by a pure function of the request's
  filters and the answer's citations, `file_answer()`.
  - The filters come from the request: the Chat tab keeps them beside the answer, since a
    `RetrievalResult` doesn't carry them.
  - Only resolved citations count, not invented ones. An ensemble's answer counts its final
    answer's.
- **The cards an answer needs.** A card is created, where missing, for the book whose questions
  file takes the answer, and for each book the entry links: the books asked of, when several were.
  A whole-library answer filed in the vault's questions file links no card, and creates none.
- **The book's facts** come from the catalog, by the IDs the filters, the citations or the summary
  carry. A book no longer in the catalog refuses the save (FR-026).

**Rationale**:
- The checksum is the book's identity (Principle II). Its ID changes when the library is emptied.
- Finding a summary by its chapter's number, not its name, makes a renamed note, or one named after
  a chapter title that ingestion has since changed, still the one replaced.
- Refusing duplicates, instead of picking one, never overwrites a note the owner may have meant to
  keep.
- Creating only what a save needs keeps the book's folder to what the owner kept.

**Alternatives considered**:
- **Finding a book by its folder's name.** That breaks on a rename (FR-020).
- **Picking the first duplicate.** It could replace the wrong note.
- **Cards for every book a whole-library answer cites.** That makes folders for books the owner
  never saved anything about; the entry's sources already name them.

## R9: The tabs: a Keeper under the final answer or summary

**Decision**: `app/interface/common.py` gets a `Keeper`, which owns the controls under the final
answer or summary and has one method, `offer(item)`. `build_keeper(container, kind, …)` returns
one of two.
- **No vault: a download.** The `Download` of `specs/011`, whose file comes from the service's
  existing `answer_file()` or `summary_file()`.
- **A vault: a save.** A `gr.State` holding the item, the "Save to vault" button and a status line.
  The button's click calls `container.vault.save_answer()` or `save_summary()`, through
  `reports_errors`, with `api_visibility="private"` (FR-029). It shows the service's message, and
  disables the button until the next `offer()`.

The Chat tab builds its keeper whatever the ensemble's setting, so `on_ask`, the handler without
the ensemble, offers its answer too (FR-005). Its item is the answer with the request's filters.
The members' downloads stay as they are (FR-006).

**Rationale**:
- One method keeps the handlers' code the same for both cases. The case is fixed when the page is
  built, since the setting is read at startup.
- A `gr.State` holds what the save needs, and isn't part of the API's outputs.
- The click is private, so the save can't be driven over HTTP, where nobody sees the status line
  (FR-029).

**Alternatives considered**:
- **Both buttons, side by side.** The owner asked for the save in place of the download, and only
  downloads without a vault.
- **Reading the dropdowns when the button is clicked.** The owner may have changed the book or the
  chapter since asking, which would file the answer by the wrong filter.

## R10: The commands' `--vault`

**Decision**: `ask` and `summarize` take `--vault`. The handler calls `container.vault.require()`
first, which raises `VaultError` when the vault isn't set: "The vault isn't set: set
`OBSIDIAN_VAULT` in `.env` and run `make up`." That happens before any notice is printed or any
model is called. Once the final answer or summary exists, the handler calls the same service method
as the tab, and prints its message, such as `Saved to the vault: <path>`, on standard error. The
answer and summary keep standard output. `summarize --vault --save` does both, `--save` first,
under the library lock as today. A synthesizer that failed leaves nothing to save: the command ends
as today, with the save's failure named.

**Rationale**:
- Checking in the service keeps the rule out of `app/main.py` (Principle IV). Checking first
  spends no cloud call on an answer that can't be kept (FR-027).
- Standard error is where the commands already say what happened around the answer.

**Alternatives considered**:
- **A separate command that saves the last answer.** The commands keep no state between runs.

## R11: How it is verified

**Decision**:
- **Unit tests on a temporary folder as the vault**, with the fake models and the real catalog:
  - FR-014's four filing rules, an abstention among them;
  - a summary replaced whatever its type, and no other note touched;
  - entries added at the end, the bytes before them unchanged, the owner's own text and a file
    that isn't UTF-8 included;
  - a file changed between the read and the rename, which is read again (R12);
  - two saves to one questions file at once, from two processes, which both end up in it;
  - finding a book, a summary and a questions file after a rename, a move and a library rebuilt
    from empty;
  - a deleted questions file started again, and a deleted `Summaries` folder made again;
  - duplicates refused;
  - names from hostile titles (SC-009), and no date in any name (SC-010);
  - a write interrupted, and a hard link refused, which falls back;
  - the properties, which must parse back;
  - every citation in a summary or an entry resolving (SC-008);
  - the downloads byte for byte as before the split into parts (R13).
- **On the running stack, by `quickstart.md`**: the owner's book, the tabs and the commands, a bad
  path, and the vault's files compared by checksum before and after `remove-book`, `reindex-all`,
  `reset-everything` and `make up`.
- **The owner opens the vault in the free Obsidian app** (SC-006), and adds an answer to a
  questions file that is open there.

There is no benchmark: nothing a model produces changes (Principle VI).

**Rationale**: the failures this feature can have are in files and names, which a temporary folder
reproduces exactly. Only the mount and Obsidian need the real stack.

## R12: Adding an answer at the end of a questions file

**Decision**: `VaultFolder.append(path, text)` adds the entry under the vault's lock:
1. Read the file's bytes, and its identity: inode, size and modification time.
2. Write the bytes read, a separator, and the entry to a temporary file in the same folder, with
   the file's mode, and `fsync` it. The separator is one blank line, or two line breaks when the
   file doesn't end with one.
3. Read the file's identity again. If it changed, Obsidian or the owner saved it meanwhile: remove
   the temporary file and start again from step 1, up to three times, then refuse the save, saying
   the file kept changing.
4. `os.replace` the temporary file onto the file, then `fsync` the folder.

The bytes are never decoded, so a file the owner wrote in, in any encoding, keeps every byte before
the entry. A questions file the scan didn't find, or that is gone by step 1, is created whole
instead (R3), with its properties and opening line, then the entry.

**The vault's lock** is `fcntl.flock` on the vault's folder itself, held for a whole save: the scan,
the cards, and the write. It serializes saves across processes, the tabs' server and a command run
beside it, as well as across threads. It writes nothing: no lock file is left in the vault.

**Rationale**:
- Principle II asks for a questions file that is written whole or not at all. Appending in place,
  with `O_APPEND`, isn't: a crash during the write leaves part of an entry. The rename is atomic.
- Reading again just before the rename narrows the window in which an edit saved by Obsidian could
  be lost to the microseconds between the check and the rename. Obsidian saves what the owner types
  about two seconds after they stop.
- Obsidian merges a change made outside it into a note that is open with unsaved edits, "merging
  changes automatically", and users report that the merge can go wrong. So the README tells the
  owner not to type in a questions file while an answer is being saved to it, and to keep long
  writing in the book's card or a note of their own.
- Without a lock across processes, two saves to one questions file could each read it before the
  other's rename, and one entry would be lost (spec, Edge Cases). A lock file would be a file in the
  vault that isn't a note, which Principle II rules out. Linux takes `flock` on a folder, and the
  app's processes share one kernel.

**Alternatives considered**:
- **`O_APPEND` with one `write()`.** It can't lose an edit, but a crash can leave part of an entry.
- **A lock file such as `.book-rag.lock`.** A file in the vault the owner didn't save.
- **Comparing the bytes instead of the identity.** It catches the same changes, at the cost of
  reading the file twice. The modification time in nanoseconds and the size change with every
  write that matters here.

## R13: An entry, built from the download's parts

**Decision**: `QuestionAnsweringService.answer_parts(answer, note=None)` returns the parts a
downloaded answer is made of, `AnswerParts`: the question, the answer's text, the source lines, the
note on invented numbers, and the closing note. `answer_file()` joins them as it does today, byte
for byte. `EnsembleAnswering.answer_parts(answer)` gives the final answer's parts with the
ensemble's closing note, and its `answer_file()` joins them too.

`VaultService` writes an entry from the same parts:

```markdown
## <the question, its whitespace collapsed>

Asked of <what it was asked of>[, in <language>].

<the answer's text, its own headings moved two levels down>

### Sources

- [1] <reference>

<the note on invented numbers, when there is one>

---

<the closing note> Saved on <YYYY-MM-DD> at <HH:MM>.
```

What it was asked of:
- **one chapter**: `chapter 3, <title>`, linked to the chapter's summary when the vault holds one;
- **several chapters**: each, as above, joined by `and`;
- **the whole book**: `the whole book`;
- **several books**: a link to each book's card, with their chapters before them when some were
  picked;
- **the whole library**: `the whole library`, after `chapter 2 of ` when a command picked one.

**Rationale**:
- The parts are the download's, so an entry holds what a downloaded answer holds (FR-017), and the
  two can't drift apart. Building from the file's text instead would mean finding its title and its
  `## Sources` in a model's output.
- The question as a level-two heading puts every question in Obsidian's outline of the file. A
  model's own `#` or `##` heading inside an answer would sit beside the questions there, so the
  answer's headings move two levels down, to `###` and below, outside code blocks. No other
  character of the answer changes, and no citation.
- The rule before the closing note ends each entry visibly, as it ends a download.
- Abstentions need nothing of their own: the answer's text is the no-evidence marker's message.

**Alternatives considered**:
- **The download's text as it is.** Its `#` title and `## Sources` would break the outline.
- **A callout or a table per entry.** Obsidian renders them, but the outline wouldn't list the
  questions, and the text would no longer be plain Markdown.

## R14: From the first implementation to this layout

**Decision**: the code on `feat/obsidian-vault` changes in place, and nothing migrates notes. The
storage layer keeps `scan()`, `create()`, `replace()`, `inside()` and the temporary files, and gains
`append()` and the lock. The service loses chapter notes, chapter folders, answer notes, answer
names and the `Questions` folders. Its card loses the chapter list, its summaries move to
`Summaries` under a name without the type, and its answers go to questions files. The tabs and
the commands keep their calls, and only the messages they show change.

A vault holding notes of the first layout still works: a book note of it is a card, found by its
checksum, and its chapter, summary and answer notes are ignored, since they carry no chapter number
of the kind the new layout reads. The owner emptied their vault before the revision, and the first
layout was never released.

**Rationale**: the writing, finding and refusing parts were checked on the stack and in a converge,
and hold for the new layout. Only the rules over them change.

**Alternatives considered**:
- **Rewriting the feature from the start.** That would throw away code the stack has checked.
- **Migrating first-layout vaults.** None exists outside the owner's, which they emptied.

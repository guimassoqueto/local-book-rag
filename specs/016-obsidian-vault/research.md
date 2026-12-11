# Research: Save answers and summaries to an Obsidian vault

Each decision below resolves a question the spec left to the plan. Sources: the code on `main` at
`217643d`, Obsidian's help (its source, `github.com/obsidianmd/obsidian-help`, pages "Properties",
"Internal links", "How Obsidian stores data" and "Manage notes"), and the running stack (Docker
Compose v5.8.1).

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
- **`create(path, text)`**, for every other note: `os.link` of the temporary file to the note's
  name, which fails with `FileExistsError` if the name is taken, then removal of the temporary file.
  When the file system refuses hard links (`EPERM`, `ENOTSUP` or `EXDEV`), it falls back to
  `os.open(…, O_CREAT | O_EXCL)` on a second temporary name, then `os.replace`, after checking
  that the target doesn't exist. That fallback is the only path with a window, between the check
  and the rename, and a process-wide lock closes it within the app.

A failed write removes the temporary file it made, and nothing else.

**Rationale**:
- A rename within one folder is atomic on POSIX file systems, so Obsidian and a crash see the old
  note or the new one (FR-023).
- A hard link is the atomic way to create a name only if it's free, so two saves can never take the
  same name (FR-013), and a chapter note the owner wrote in is never replaced (FR-010).
- Obsidian hides dot-files, so it never shows the temporary file.
- Removing the app's own temporary file deletes no note, which is what Principle II protects.

**Alternatives considered**:
- **Writing in place.** A crash leaves half a note.
- **`O_EXCL` on the final name.** Atomic for the name, but the note is visible while it's written.
- **A temporary folder elsewhere.** A rename across file systems isn't atomic, and the bind mount
  is its own file system.

## R4: Finding the app's notes in the vault

**Decision**: each save scans the vault once with `os.walk`, skipping every folder whose name
starts with a dot (`.obsidian`, `.trash`, `.git`), and any folder that resolves outside the vault.
From each `*.md` file it reads at most 16 KB, and parses the frontmatter, between the opening and
closing `---`, with `yaml.safe_load`. It keeps only the notes whose `book-rag` property is `book`,
`chapter` or `summary`. A note without frontmatter, or with frontmatter that doesn't parse, is
ignored: it's the owner's. Answer notes are never looked up, since nothing replaces them.

**Rationale**:
- The owner may rename and move a book's folder (FR-020), so names can't be trusted, and the
  properties can.
- Obsidian keeps its settings in `.obsidian`, and the deleted files it keeps in `.trash`, if the
  owner asks it to. A book note sent to that trash must not count as the book's.
- A vault of several thousand notes reads in well under a second, which keeps SC-001's 2 seconds.

**Alternatives considered**:
- **An index file of the app's notes in the vault.** It's another file that could fall out of
  step with what the owner moves and deletes.
- **Finding by name.** A renamed folder would then be lost.

## R5: Properties and links in Obsidian's own formats

**Decision**:
- **Properties.** YAML frontmatter, written by `yaml.safe_dump` with `sort_keys=False` and
  `allow_unicode=True`.
- **Links.** Every link is a path from the vault's root, written `[[<path without .md>|<label>]]`.
  In a property it's a quoted string; a list of links is a YAML list of them.
- **Booleans and numbers** are written plainly. Date-times are `YYYY-MM-DDTHH:MM:SS`.
- **Property names**: `book-rag`, `title`, `author`, `language`, `checksum`, `book`, `chapter`,
  `number`, `summary-type`, `question`, `books`, `chapters`, `models`, `synthesizer`, `saved`,
  `statements`, `uncited`, `abstained` (data-model.md). None is one of Obsidian's own: `tags`,
  `aliases` or `cssclasses`.

**Rationale**:
- Obsidian's help: "Internal links in text properties must be surrounded with quotes", and "When
  using internal links in list properties, surround them with quotes".
- "Folder paths start at the vault root and use forward slashes (`/`)". So a path link resolves
  even when two notes share a name, such as two books' chapter notes.
- The help gives Date & time as `2020-08-21T10:30:00`, without an offset, so a value with one would
  show as text (R6).
- The label keeps the link readable in the note and in the graph.

**Alternatives considered**:
- **Links by name alone.** These are ambiguous once two books both have, say, a "01 Introduction".
- **Markdown links.** Obsidian takes them, but a path with spaces has to be percent-encoded, and the
  properties' link type is the wikilink.

## R6: The time in names and properties

**Decision**: names and the `saved` property use the local time of the app container, without an
offset. Compose passes `TZ: ${TZ:-}` to the app. `read_vault_settings()` refuses a `TZ` that names
no zone in the container's `zoneinfo`; an empty `TZ` is UTC. `devtools/.env.sample` suggests the
owner's zone, such as `TZ=America/Sao_Paulo`.

**Rationale**: an answer note's name begins with the date and time it was saved. In UTC, an answer
saved at 22:00 in São Paulo would carry the next day's date. The container's image has `tzdata`:
`/usr/share/zoneinfo` holds the zones. Logs, the catalog and benchmarks already write UTC
explicitly (`datetime.now(UTC)`), so `TZ` changes nothing else. This revises one assumption of the
spec, which expected the offset in the properties. Obsidian's format has no place for it.

**Alternatives considered**:
- **UTC with a `Z`.** Obsidian wouldn't take it as a date-time, and names would carry UTC dates.
- **The browser's time.** The commands have no browser.
- **Mounting `/etc/localtime`.** That's a second host path, which Principle II doesn't allow.

## R7: Names that every file system and Obsidian take

**Decision**: `note_name(text, fallback)` builds every name:
1. Normalize to NFC.
2. Replace with a space every character that a file system or an Obsidian link refuses: `/ \ : * ?
   " < > |`, Obsidian's `# ^ [ ] %`, and control characters.
3. Collapse runs of spaces, and strip spaces and dots from both ends.
4. Fall back to `fallback` when nothing is left, and append ` _` to a Windows device name, such as
   `CON` or `NUL`.
5. Cut to `FILE_NAME_LIMIT`, 100 characters, which `app/generation/downloads.py` already uses, at a
   word when one ends within the last 20 characters, with room kept for a collision suffix.

The names:
- **Book folder and book note**: the book's title. A taken name, or `Questions` at the top, gets
  ` (2)`, ` (3)` and on (FR-015, FR-021).
- **Chapter folder and chapter note**: the number, zero-padded to the digits of the book's chapter
  count, at least two, then a space and the title.
- **Summary note**: the chapter's folder name, ` - `, the type, ` summary`.
- **Answer note**: `YYYY-MM-DD HHMM`, a space, then the question's first words. A taken name gets
  ` (2)` and on.

The fallbacks are `Untitled` for a book, the bare number for a chapter, and `Question` for a
question.

**Rationale**:
- Obsidian's help: "A string which contains the following characters may not work as a link: `# |
  ^ : %% [[ ]]`." The rest is what Windows, macOS and Linux refuse, so a vault synced to another
  system still opens.
- Every path is built from cleaned parts and checked to resolve inside the vault (FR-025).

**Alternatives considered**:
- **`name_part()` from the downloads**, lowercase words joined by hyphens. Those names read badly
  as Obsidian titles, where the name is the note's title.

## R8: Filing, replacing and finding a book again

**Decision**: `VaultService` holds the rules.
- **The book's folder**: the folder of the book note whose `checksum` is the book's, wherever it is
  in the vault. Two such notes refuse the save, naming both (FR-022). Without one, a new folder is
  made at the vault's top.
- **The skeleton.** Every save of a book creates whatever is missing of its book note, and of each
  chapter's folder and note, from the catalog's chapters (FR-010). A chapter's folder is the one
  whose chapter note has its `number`. Without one, it's the folder with the chapter's name, if
  there is one, and the chapter note is created in it; otherwise a new folder.
- **Filing an answer** follows FR-014's five rules, in order, by a pure function of the request's
  filters and the answer's citations.
  - The filters come from the request: the Chat tab keeps them beside the answer, since a
    `RetrievalResult` doesn't carry them.
  - Only resolved citations count, not invented ones.
  - An ensemble's answer counts its final answer's citations.
- **Replacing a summary.** In the chapter's folder, the note with `book-rag: summary` and its
  `summary-type` is replaced, whatever its name. Two such notes refuse the save, naming both.
  Without one, a note is created under the summary's name (FR-012).
- **The book's facts** come from the catalog, by the IDs the answer's citations or the summary
  carry. A book no longer in the catalog refuses the save (FR-026).
- **Concurrency.** A lock in `VaultService` serializes saves within the app. Across processes, a
  command beside the tabs, `create()` never clobbers: a book note another process just made fails
  with `FileExistsError`, and the save scans once more.

**Rationale**:
- The checksum is the book's identity (Principle II). Its ID changes when the library is emptied.
- Creating only what's missing makes the skeleton safe to redo, and leaves the owner's writing in
  the book and chapter notes alone.
- Refusing duplicates, instead of picking one, never overwrites a note the owner may have meant to
  keep.

**Alternatives considered**:
- **Finding a book by its folder's name.** That breaks on a rename (FR-020).
- **Picking the first duplicate.** It could replace the wrong note.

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
  - every filing rule;
  - replacing and never replacing;
  - the skeleton;
  - finding a book after a rename, a move and a library rebuilt from empty;
  - duplicate notes refused;
  - names from hostile titles (SC-009);
  - a write interrupted, and a link refused, which falls back;
  - the properties, which must parse back;
  - every citation in a note resolving (SC-008).
- **On the running stack, by `quickstart.md`**: the owner's book, the tabs and the commands, a bad
  path, and the vault's files compared by checksum before and after `remove-book`, `reindex-all`,
  `reset-everything` and `make up`.
- **The owner opens the vault in the free Obsidian app** (SC-006).

There is no benchmark: nothing a model produces changes (Principle VI).

**Rationale**: the failures this feature can have are in files and names, which a temporary folder
reproduces exactly. Only the mount and Obsidian need the real stack.

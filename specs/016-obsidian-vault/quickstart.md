# Quickstart: validating the Obsidian vault

How to check that the feature works, from the unit tests to the free Obsidian app.

Sections 1 and 8 need no stack. Sections 2 to 7 run on the stack, and **section 2 recreates the app
container, which empties the library**. The vault is never emptied.

## 1. Unit tests and lint

```bash
make lint-check
make test
```

Expected:
- everything passes;
- the new tests in `tests/unit/test_vault_folder.py` and `tests/unit/test_vault_service.py` cover
  research.md R11's list;
- `test_with_the_ensemble_off_the_chat_tab_offers_no_download` is replaced by its opposite: without
  the ensemble, the Chat tab now offers a download (FR-005). It is the only expectation of the
  existing tests that changes (SC-007);
- the downloads are byte for byte as before (research.md R13).

## 2. The stack, with a vault

**`make up` recreates the app container and deletes the library**: the books, their index and
their summaries (Principle II). First, copy each original out:

```bash
docker compose cp app:/app/data/original_books ~/obsidian-vault-originals   # book_NNN/original.md each
```

Make the vault, owned by your user, and set both settings in `.env`, editing only these lines:

```bash
mkdir -p ~/Obsidian/Books
# in .env:
#   OBSIDIAN_VAULT=/home/<you>/Obsidian/Books
#   TZ=America/Sao_Paulo
make up
make doctor
```

Expected:
- `doctor`'s `vault` row reads `writable at /app/vault (OBSIDIAN_VAULT on the host); times in
  America/Sao_Paulo`;
- the vault is still empty: startup wrote nothing (FR-008).

Add the books back from `~/obsidian-vault-originals`, `book_001` included, the owner's
`02_a_era_das_revolucoes.md` (README, Library).

## 3. The Summarization tab

1. Generate a `standard` summary of chapter 2 of `book_001`. "Save to vault" is enabled. Click it.
   - The status line reads `Saved to the vault: A era das revoluções/Summaries/02 ….md`.
   - The vault holds the book's folder, with its card, which lists no chapter, and `Summaries/`
     with the one note. Nothing exists for the other chapters (FR-010).
2. Generate a summary of chapter 5 and save it. Then generate a `brief` summary of chapter 2 and
   save it:
   - the status line says `Replaced chapter 2's summary in the vault: …`;
   - `Summaries/` holds exactly two notes, chapter 2's with the brief text and `summary-type:
     "brief"`;
   - chapter 5's note and the card are byte for byte as before (SC-002).
3. With the ensemble, generate a summary and save it. The note's `synthesizer` property names the
   synthesizer, and each member's accordion still downloads.

## 4. The Chat tab: the four filing rules

Save one answer in each case, and check which questions file it was added to, and its `Asked of`
line (SC-003):

| Ask | Expected file | `Asked of` |
| --- | --- | --- |
| `book_001`, chapter 2 selected | `A era das revoluções/Questions and answers.md` | chapter 2, linked to its summary |
| `book_001`, chapter 7 selected, which has no summary | the same file | chapter 7, not linked |
| `book_001`, no chapter | the same file | the whole book |
| `book_001`, a question the book can't answer (an abstention) | the same file | the whole book |
| two books (add a second one), whatever the answer cites | `Questions and answers.md` at the top | each book's card |
| no book, a question one book answers | that book's file | the whole library |
| no book, a question both books answer | `Questions and answers.md` at the top | the whole library |

Then:
- each file holds its entries in the order they were saved, each under its question's heading;
  Obsidian's outline lists the questions;
- each entry ends with the model's line and `Saved on <date> at <time>.`;
- save the same question twice: two entries;
- after a save, the button stays disabled until the next answer;
- every `[n]` in an entry has its line under its sources (SC-008);
- no file or folder name in the vault holds a date (SC-010).

**The owner's text stays.** In Obsidian, write a line at the end of the book's questions file and
somewhere in its middle, wait for Obsidian to save, then save another answer. Both lines are still
there, and the new entry follows the last one (FR-013).

## 5. The vault outlives the library

```bash
find ~/Obsidian/Books -type f -exec sha256sum {} + | sort > /tmp/vault-before.txt
docker compose exec app book-rag remove-book book_002 --confirm book_002
docker compose exec app book-rag reindex-all
docker compose exec app book-rag reset-everything --confirm "DELETE EVERYTHING"
make up
find ~/Obsidian/Books -type f -exec sha256sum {} + | sort > /tmp/vault-after.txt
diff /tmp/vault-before.txt /tmp/vault-after.txt && echo unchanged
```

Expected: `unchanged` (SC-004).

Rename `A era das revoluções/` in the vault to `Hobsbawm - Revolutions/`, rename its questions file
to `Perguntas.md`, and move chapter 2's summary out of `Summaries/` into the book's folder. Add
`book_001`'s original again, which gets a new ID. Then:
- save a `standard` summary of chapter 2: it replaces the moved note, where it is;
- save an answer about the book: it is added to `Perguntas.md`;
- no new book folder appears (SC-005).

Delete `Perguntas.md` and save another answer: a new `Questions and answers.md` starts in the book's
folder.

## 6. The commands

```bash
docker compose exec app book-rag summarize book_001 3 --type brief --vault
docker compose exec app book-rag ask "What is the dual revolution?" --book book_001 --vault
```

Expected:
- each prints its answer or summary on standard output, then `Saved to the vault: <path>` on
  standard error;
- the summary note and the entry are as the tab writes them.

Run an `ask --vault` from the command line while the tab saves an answer about the same book: both
entries are in the file, each whole.

## 7. Without a vault, and with a bad one

1. Empty `OBSIDIAN_VAULT` in `.env`, run `make up`, and add the books back from
   `~/obsidian-vault-originals`. Then:
   - neither tab shows "Save to vault";
   - "Download the summary" works;
   - every Chat answer, with a single model too, has "Download the answer" (FR-001, FR-005).
2. Run `docker compose exec app book-rag ask "…" --vault`. It stops at once, before any model is
   called, with `error: The vault isn't set: …` and status 1.
3. Set `OBSIDIAN_VAULT=/home/<you>/no-such-folder` and run `make up`. Compose stops before the app
   starts: `bind source path does not exist`.
4. Set it to a folder owned by root (`sudo mkdir /srv/rootvault`) and run `make up`. The app
   doesn't become healthy, and `make logs` shows the refusal naming the uid.
5. Set `OBSIDIAN_VAULT` back to the real vault, and run `make up` again.

## 8. In the free Obsidian app

Open `~/Obsidian/Books` as a vault, with no community plugin. Then:
- every link the app wrote resolves: no link shows as unresolved in the notes, the graph or the
  outgoing links (SC-006);
- each note's properties show with their types;
- each book card's backlinks list its summaries and its questions file;
- with a book's questions file open, and not being typed in, saving an answer shows the new entry
  at its end.

## 9. Integration tests

```bash
make test-integration
```

Expected: everything passes. `view_api()` lists no vault endpoint.

Restore the owner's `.env` to the vault they want to keep, and run `make up` once more if it
changed.

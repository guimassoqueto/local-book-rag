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
  the ensemble, the Chat tab now offers a download (FR-005). It is the only expectation that changes
  (SC-007).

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
   - The status line reads `Saved to the vault: A era das revoluções/02 …/02 … - standard
     summary.md`.
   - The vault holds the book's folder, its book note, a folder and a chapter note for each of its
     31 chapters, and the summary note.
2. Generate a `brief` summary of the same chapter and save it. Generate another `standard` one and
   save it. Then:
   - the status line says `Replaced the standard summary …`;
   - chapter 2's folder holds exactly one standard and one brief summary note;
   - the brief note's checksum hasn't changed (SC-002).
3. With the ensemble, generate a summary and save it. The note's `synthesizer` property names the
   synthesizer, and each member's accordion still downloads.

## 4. The Chat tab: the five filing rules

Save one answer in each case, and check where its note is and what its `chapters` property links to
(SC-003):

| Ask | Expected folder |
| --- | --- |
| book `book_001`, chapter 2 selected | `02 …/` |
| book `book_001`, no chapter, a question one chapter answers | that chapter's folder |
| book `book_001`, no chapter, a question spanning chapters | `A era das revoluções/Questions/` |
| two books (add a second one), a question both answer | `Questions/` at the top |
| book `book_001`, a question the book can't answer (an abstention) | `A era das revoluções/Questions/`, `abstained: true` |

Save the same question twice: two notes, the second named with ` (2)` if in the same minute. After a
save, the button stays disabled until the next answer. Check that every `[n]` in a note has its
entry under its sources (SC-008).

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

Rename `A era das revoluções/` in the vault to `Hobsbawm - Revolutions/`. Add `book_001`'s original
again, which gets a new ID, and save a `standard` summary of chapter 2. It replaces the note in
`Hobsbawm - Revolutions/02 …/`, and no new book folder appears (SC-005).

## 6. The commands

```bash
docker compose exec app book-rag summarize book_001 3 --type brief --vault
docker compose exec app book-rag ask "What is the dual revolution?" --book book_001 --vault
```

Expected:
- each prints its answer or summary on standard output, then `Saved to the vault: <path>` on
  standard error;
- the notes have the same properties and body as the tab's.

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
- each chapter note's backlinks list the answers and summaries that link to it.

## 9. Integration tests

```bash
make test-integration
```

Expected: everything passes. `view_api()` lists no vault endpoint.

Restore the owner's `.env` to the vault they want to keep, and run `make up` once more if it
changed.

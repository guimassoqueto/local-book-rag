# Bug Assessment: saved summaries are written outside the library's lock and journal

- **Slug**: summaries-journal
- **Created**: 2026-12-08
- **Source**: pasted text (bead iss-ukl, with its duplicate iss-0w9 folded in)
- **Verdict**: valid
- **Severity**: medium

## Report (verbatim or summarized)

iss-ukl, "Saved summaries are written outside the library's journal":

> Found by /speckit-converge on feat/llm-ensemble (specs/013-llm-ensemble); pre-existing on main. A
> summary saved with --save (single model and ensemble) goes ChapterSummarizer.save
> (app/generation/summarization.py:435) -> app/storage/repositories.py:140-146, which writes the .md
> and .json with no library lock and no journal entry. In reindex-all, _regenerate_summaries runs
> after self._catalog.end_operation(journal) (app/services/library_service.py:165-168, the same lines
> on main), so regenerated summaries are outside the journaled operation. Constitution II says every
> change to the library runs under the lock and is journaled; specs/013's plan.md:134 assumed
> regeneration ran 'inside its journaled operation as today'. docs/decisions.md records no reason for
> it. A crash mid-write could leave a .md without its .json, or the reverse.

iss-0w9, "reindex-all regenerates saved summaries after its journal entry closes", closed as its
duplicate, adds:

> A crash midway through --regenerate-summaries would leave some saved summaries written from the
> new chunks and others from the old, with nothing to finish the job at the next start. Whether saved
> summaries count as a library change that needs the journal is the open question.

## Symptom

A summary saved with `summarize --save` is written with no library lock and no journal entry, and
`reindex-all --regenerate-summaries` writes them after its journal entry has closed. Expected, by
Principle II: every change to the library runs under the lock and is journaled. Saved summaries are
library data: removing, replacing or resetting a book deletes them, inside those operations' journal
entries (`app/services/library_data.py:107,128`, `app/services/book_service.py:195`). So a write of
one is a change to the library.

## Reproduction

On `main` (`57c5aff`), with the unit tests' `Library` harness: real files, SQLite and embedded
ChromaDB, fake models. The script is in the fix's record once kept. Each step does in sequence what
two processes do at once on the stack: the summary is made, which takes about 104 s with gpt-oss
(`docs/decisions.md`, Library lifecycle), something else changes the library meanwhile, and then
the save writes.

1. **A save ignores the lock.** Inside `library.guard.exclusive()`, as another change would hold it,
   `summarizer.save(summary)` writes both files.
2. **Removing the book meanwhile.** Summarize `book_001` chapter 1, remove the book, then save: the
   catalog holds no book, and `summaries/book_001/chapter_01_brief.{md,json}` are there.
3. **Replacing the book meanwhile.** Summarize, replace the book with another text (revision 2),
   then save: the summary of the text that went away is there, although a replacement deletes the
   book's summaries "because they describe the text that just went away".
4. **Reset everything meanwhile.** Summarize `book_001` ("first"), reset everything, add another
   book, then save. `reset-everything` resets the book counter (`catalog.clear(keep_counters=False)`),
   so the new book ("second") is `book_001` again, and its saved summary's `book_title` is "first":
   one book's summary, filed under another.
5. **Regeneration's journal.** `reindex_all(regenerate_summaries=True)`, with the journal traced:
   `begin reindex_all`, `end`, then the summary is written.
6. **A save cut between its two files.** Save a summary, then delete its `.json`, as a process that
   died between the two writes leaves it. `reindex_all(regenerate_summaries=True)` raises
   `FileNotFoundError` for the `.json`, after the switch: the new index is live (v2), no journal entry
   is open, and the command reports a failure. A second run does the same, and goes live again (v3).
   Every later run fails the same way until the file is fixed by hand.

```text
== 1. A save ignores the library lock
written while the lock was held: ['summaries/book_001/chapter_01_brief.json', 'summaries/book_001/chapter_01_brief.md']
== 2. Removing the book while its summary is being made
books in the catalog: []
summaries: ['summaries/book_001/chapter_01_brief.json', 'summaries/book_001/chapter_01_brief.md']
== 3. Replacing the book while its summary is being made
book's revision now: 2 | summaries: ['summaries/book_001/chapter_01_brief.json', 'summaries/book_001/chapter_01_brief.md']
== 4. Reset everything, then a new book takes the ID back
new book: book_001 'second', its saved summary's book_title: 'first'
== 5. reindex-all's journal, with --regenerate-summaries
[('begin', 'reindex_all'), ('end',), ('summary written',)]
== 6. A save cut between its two files, then reindex-all --regenerate-summaries
attempt 1: FileNotFoundError: [Errno 2] No such file or directory: '…/data/summaries/book_001/chapter_01_brief.json'
  active index after it: v2, open journal entries: []
attempt 2: FileNotFoundError: [Errno 2] No such file or directory: '…/data/summaries/book_001/chapter_01_brief.json'
  active index after it: v3, open journal entries: []
```

On the stack, 2 to 4 need `summarize --save` running in one process while the Library tab, or
another command, changes the book. 6 needs a process stopped in the moment between two file
writes, or a record removed by hand. None has been seen on the stack: these are the code's behavior,
shown in sequence, not an observed failure.

## Suspected Code Paths

- `app/main.py:445,489` — `summarize --save` calls `ChapterSummarizer.save` and
  `EnsembleSummarizer.save` itself, after the summary is made. No service, lock or journal is
  involved. Principle IV wants every write to go through a service, and nothing in `app/main.py` to
  write on its own.
- `app/generation/summarization.py:414-445` — `ChapterSummarizer.save` builds the record and calls
  `SummaryDocuments.save`. `app/generation/ensemble_summaries.py:479-487` adds the ensemble's record
  and calls it in turn.
- `app/storage/repositories.py:140-146` — `SummaryDocuments.save` writes the `.md`, then the `.json`,
  each in place. `OriginalDocuments.store` (line 41) writes to a `.partial` and renames it, so the
  file is "complete or not at all".
- `app/services/library_service.py:165-174` — `_rebuild` closes the rebuild's entry (line 170), then
  regenerates (line 172) under the lock that `reindex_all` holds (line 110), in no journal entry.
- `app/services/library_service.py:270-282` — `_regenerate_summaries` reads every saved summary's
  record outside any `try`. Line 289 catches only `BookRagError`, so one unreadable record ends the
  command after the switch.
- `app/services/recovery_service.py:82-95` — recovery knows no summary operation, so nothing could
  finish or undo a save.
- `app/storage/catalog.py:312-326` — `clear(keep_counters=False)` resets the book counter, which
  turns a summary left behind into another book's.

## Root Cause Hypothesis

**Confidence: high.** Saving a summary was never treated as a change to the library. It is a
generation-layer call the command makes after the model has finished: no lock, so it interleaves with
removals, replacements and resets, and no journal or atomic write, so a process that stops between
its two files leaves a pair that nothing repairs and that regeneration can't read. Regeneration
writes through the same call, after the rebuild's entry closes. Holding the lock there keeps other
changes out, but leaves the same two-file write unprotected.

## Proposed Remediation

**Preferred**: make every save of a summary a journaled change under the lock, in three parts.

1. **A save that recovery can finish or undo.** `SummaryDocuments.save` writes `<name>.json.partial`
   and then `<name>.md.partial` in full, then renames the `.json` into place, then the `.md`. A
   journal entry of a new kind, `save_summary`, with the book and the summary's name, is open from
   before the first partial until after the second rename. Recovery reads the files that are left:
   - A `.md.partial` with no `.json.partial` means the renames had begun, and both files had been
     written in full: it renames the `.md.partial` and finishes the save.
   - Anything else means no rename had happened: it deletes the partials, and the summary that was
     there before, if any, is untouched.

   `saved()` lists `*/*.md`, so a partial is never taken for a summary.
2. **`summarize --save` is a service operation that holds the lock while the summary is made.** A
   service method, for the single model and for the ensemble, takes the lock, makes the summary,
   saves it through the journaled save, and returns the summary and where it went. `app/main.py`
   prints what it returns, as now. A save that meets a busy library is refused before any model is
   called, not after the work is done. No removal, replacement or reset can run while a summary
   that will be saved is being made, so cases 2 to 4 can't happen, and the book needs no identity
   check at save time. Without `--save`, nothing changes: a summary that isn't saved takes no lock.
3. **Regeneration saves through the same journaled save.** It keeps running after the rebuild's
   entry closes, which `docs/decisions.md` then explains. The index is live at the switch. A
   regeneration cut short leaves each summary whole, the old or the new, like one whose regeneration
   failed. Recovery won't call a model at startup to finish it, and the next run with
   `--regenerate-summaries` writes them again. A summary whose record can't be read is reported among
   the summaries that failed, as a failed regeneration is, instead of ending the command after the
   switch.

**Alternatives**:

- *Lock only the write, and check the book.* The service takes the lock only to save, and refuses if
  the book is gone or its checksum isn't the one summarized. The library stays free while the model
  works. But a save refused for a busy library loses minutes of work, and a cloud model's billed
  tokens, and every summary has to carry the checksum it was made from.
- *Keep the rebuild's entry open until regeneration ends.* Meets the report's letter for
  regeneration only. It protects no single save, and recovery would have nothing to finish.
- *Atomic files without a journal.* Partials and renames make each file whole, but a stop between
  the two renames still pairs a new record with an old text, and nothing repairs it. The journal is
  what lets recovery finish the save.

**Files likely to change**:

- `app/storage/repositories.py` — the two-phase save, and finishing or undoing one.
- `app/services/recovery_service.py` — the `save_summary` kind and its repair.
- `app/services/library_data.py` — the journaled save, shared by both services, if it lives there.
- A summary service (`app/services/`), and `app/container.py` to build it.
- `app/services/library_service.py` — regeneration through the journaled save, and unreadable
  records reported.
- `app/main.py` — `summarize --save` through the service.
- `README.md`, `docs/decisions.md`.
- Tests: `tests/unit/test_recovery.py`, `tests/unit/test_library_rebuild.py`,
  `tests/unit/test_commands.py`, and a test module for the new service.

**Tests to add or update**:

- A save is journaled: `trace_journal` shows `begin save_summary` and `end` around it, from the
  command's path and from regeneration.
- A stop at each step of a save, after the `.json.partial`, after the `.md.partial`, and after the
  `.json`'s rename, then recovery: the old pair or the new one, never a mix, and no partial left.
- While a summary that will be saved is being made, removing, replacing or resetting the book raises
  `LibraryBusyError` (the fake model's call tries it). A save that finds the library busy calls no
  model and writes nothing.
- `summarize --save` (single and ensemble) saves through the service, and prints as before.
  Without `--save`, it takes no lock.
- Regeneration with an unreadable record: the rebuild's report comes back, with that summary among
  the failed ones, and the others regenerated.
- The six cases above, as regression tests where they apply: 1 to 4 now raise `LibraryBusyError`,
  5 shows a `save_summary` entry for each summary, and 6 returns a report.

## Risks & Considerations

- **The lock is held while a saved summary is made**: about 104 s with gpt-oss, more for an ensemble
  or a long chapter. Meanwhile the Library tab's additions, replacements and removals, and the
  commands that change the library, are refused with "Another operation is changing the library".
  Questions and summaries that aren't saved are unaffected. That is how `reindex-all
  --regenerate-summaries` already behaves for all of its summaries.
- **Principle II.** The plan says what a crash at each step leaves, and how recovery finishes or
  undoes it. The recovery rule depends on the order: both partials are written in full before any
  rename, and the `.json` is renamed before the `.md`.
- **Principle IV.** The write moves out of `app/main.py` into a service. The ensemble's synthesizer
  failure ("Nothing was saved") stays a result the command reports, not a rule it checks.
- **Principle V.** No prompt, parser of model output, judge or ingestion code changes. The unit tests
  use fakes, which is enough for files, the journal and the lock. A check of `summarize --save` on
  the stack needs `make up` to deploy the code, which empties the library.
- **Principle VIII.** `README.md` should say that `summarize --save` holds the library while it
  works. `docs/decisions.md` should answer iss-0w9's question: a saved summary is library data, each
  write of one is journaled, and regeneration isn't part of the rebuild's entry, with the reason.
- **Libraries made before the fix** can hold a torn pair only from a stop in the instant between two
  writes. Part 3 reports one instead of failing on it. The container keeps no library across
  `make up`, so few exist.
- **Tests that save through the summarizer directly**, to set up a library, keep working, since
  `ChapterSummarizer.save` stays the write itself. The journal and the lock belong to the services.

## Open Questions

- Whether `summarize --save` should hold the lock for the whole summary (preferred, refused before
  any model is called) or only for the write, with a check that the book didn't change (alternative,
  which can lose a finished summary). Recommended: the whole summary, as regeneration does. It
  changes what the owner sees in the Library tab while a command saves one, which is why it's named
  here.

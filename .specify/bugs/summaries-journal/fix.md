# Bug Fix: saved summaries are written outside the library's lock and journal

- **Slug**: summaries-journal
- **Fixed**: 2026-12-08
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

Every save of a summary is now a journaled change to the library: its two files are written beside
their places and moved in, the record first, inside a `save_summary` journal entry that recovery
finishes or undoes. `summarize --save` (single model and ensemble) goes through a new service that
holds the library lock from before the model starts until both files are in, and regeneration
reports a summary whose record can't be read instead of ending the command after the switch.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `app/storage/repositories.py` | modified | `SummaryDocuments.save` writes `<name>.json.partial` and `<name>.md.partial`, then moves the record in, then the text. `repair(book_id, name)` finishes a save whose text alone is still waiting, and otherwise deletes what waits. |
| `app/services/recovery_service.py` | modified | The `save_summary` kind, repaired with `SummaryDocuments.repair`. |
| `app/services/summary_service.py` | added | `JournaledSummaries`, the store the summarizer saves through, one journal entry per save, closed only once both files are in. `SummaryService`, whose `summarize_and_save` and `summarize_ensemble_and_save` hold the library lock while the summary is made and saved. |
| `app/generation/summarization.py` | modified | The summarizer's store is a `SummaryStore` protocol, so it takes the journaled store without the generation layer depending on the services. |
| `app/container.py` | modified | The summarizer saves through `JournaledSummaries`. The container gains `saved_summaries`, the service, defaulting to `None` for the containers tests build by hand. |
| `app/main.py` | modified | `summarize --save` and `summarize --ensemble --save` call the service and print what it returns. Without `--save`, nothing changed. |
| `app/services/library_service.py` | modified | `_regenerate_summaries` reports an unreadable record among the failed summaries, and reads each record once. Its docstring says why it runs after the rebuild's entry closes. |
| `tests/library.py` | modified | The harness builds the summarizer with the journaled store, and the service, as the container does. |
| `tests/unit/test_commands.py` | modified, added tests | The container helpers carry the service. Three tests for `summarize --save`. |
| `tests/unit/test_summary_saving.py` | added | Eleven tests: the save cut short at each step, the lock, the journal, regeneration. |
| `README.md` | modified | Summaries: what `--save` holds and refuses. How changes stay safe: a save is a change too. |
| `docs/decisions.md` | modified | Library lifecycle: three entries, answering iss-0w9's question. |

## Diff Highlights

```python
# app/storage/repositories.py
_partial(record).write_text(json.dumps(metadata, ensure_ascii=False, indent=1), encoding="utf-8")
_partial(path).write_text(text, encoding="utf-8")
_partial(record).replace(record)
_partial(path).replace(path)

def repair(self, book_id, name):
    ...
    if text.exists() and not record.exists():
        text.replace(path)  # its record is in, and both were written in full before either moved
        return
    text.unlink(missing_ok=True)
    record.unlink(missing_ok=True)
```

```python
# app/services/summary_service.py
with self._guard.exclusive(), operation(logger, SAVE_SUMMARY, book_id=book_id):
    summary = self._summarizer.summarize(book_id, chapter_number, summary_type, language, ...)
    return summary, self._summarizer.save(summary)
```

## Tests Added or Updated

- `tests/unit/test_summary_saving.py::test_a_save_cut_short_is_finished_or_undone_never_mixed`, four
  cases, a stop after each of the save's four file operations: recovery reports the entry, and leaves
  the old pair after the first two, the new pair after the last two, and no partial.
- `::test_a_first_save_cut_short_before_its_files_moved_in_leaves_nothing`: the book's folder is
  empty, and nothing is listed as saved.
- `::test_a_save_is_journaled`: `begin save_summary` with the summary's name, then `end`.
- `::test_no_book_can_be_removed_replaced_or_reset_while_a_summary_to_save_is_made`: from another
  `Library` on the same data, the three raise `LibraryBusyError` while the model works, and the
  record saved names the book in the catalog, at its revision (cases 2 to 4).
- `::test_a_busy_library_refuses_a_save_before_any_model_is_called`: no model call, nothing saved
  (case 1).
- `::test_a_summary_that_fails_saves_nothing_and_leaves_the_journal_closed`: and the lock is free
  again.
- `::test_regeneration_journals_each_save_of_its_own`: `reindex_all`, `end`, then one
  `save_summary` entry per summary (case 5).
- `::test_a_summary_whose_record_cant_be_read_is_reported_and_the_others_written_again`: the report
  comes back, the index at v2, one summary regenerated and the other among the failed (case 6).
- `tests/unit/test_commands.py::test_summarize_save_saves_through_the_library_and_says_where`
- `::test_summarize_save_is_refused_before_any_model_is_called_while_the_library_changes`
- `::test_summarize_without_save_takes_no_lock`
- The existing ensemble tests, `test_summarize_with_the_ensemble_saves_only_the_final_summary` and
  `test_when_the_synthesizer_fails_summarize_prints_the_members_saves_nothing_and_ends_with_status_1`,
  now go through the service, unchanged.

## Local Verification

- `uv run pytest tests/unit/test_summary_saving.py` → 11 passed.
- `uv run pytest tests/unit/test_commands.py -k summarize` → 27 passed.
- `make lint`, `make lint-check` → all checks passed, 164 files formatted.
- `make test` → 1863 passed, 126 deselected (the integration tests).
- Not run: `summarize --save` on the stack. Deploying the branch's code takes `make up`, which
  recreates the app container and empties the library. No prompt, parser of model output, judge or
  ingestion code changed (Principle V), and the unit tests use the real files, SQLite, lock and
  journal.

## Deviations from Assessment

- **The journaled save lives in `app/services/summary_service.py`, not in `library_data.py`.**
  `JournaledSummaries` is the store the summarizer is built with, so `ChapterSummarizer.save`, and
  `EnsembleSummarizer.save` through it, are journaled wherever they're called from: the service, and
  regeneration, which needed no change to its save call. The assessment expected the journal to
  belong to the services, with `ChapterSummarizer.save` staying the bare write. Tests that save
  through the summarizer to set up a library now open and close a journal entry; none of them traces
  the journal around such a save.
- **The tests are in a new module, `tests/unit/test_summary_saving.py`**, rather than spread over
  `test_recovery.py` and `test_library_rebuild.py`, with the command-level ones in
  `test_commands.py`. They use `test_recovery.py`'s convention: a `BaseException` for the process
  dying, and a new `Library` on the same data for the restarted process.

## Follow-ups

- None found. `ruff check devtools` reports a long line in `devtools/compare_runs.py`, but
  `pyproject.toml` excludes `devtools` from ruff on purpose, so `make lint` doesn't check it.
